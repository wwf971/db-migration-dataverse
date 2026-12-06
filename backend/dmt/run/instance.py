"""An instance: a folder whose state is its journal (doc/dmt_impl_execution.md#the-journal). An
execution and a verification are both instances.

    {instance}/
      journal.jsonl     every event, appended: the truth of what was done
      run.lock          who runs it now: { pid, host, runId, heartbeat }; absent while nothing runs
      control.json      a request to the run: { request: pause | stop }; anyone may write it
      run.log           what a detached run printed

The state is never written: it is the replay of the journal (state_replay). So it is the same after a
pause, a crash, a power cut: what was done is what was journaled; what was started and not journaled
as done is done again (every task is idempotent: dmt_impl_execution.md#idempotent-tasks).

The workers of a run (dmt/run/worker.py) are replayed too: those of the last run (worker-list), with
their health as last said (worker-health), the task each works on now (the workers a running task
hired, journaled with its start) and how many tasks each has done in that run.
"""
from __future__ import annotations

import json
import os
import socket
import time
from typing import Dict, List, Optional

from dmt.util.fileio import Journal, json_read, json_write_atomic, jsonl_read
from dmt.util.process import pid_alive
from dmt.util.ids import time_now

JOURNAL_FILE = 'journal.jsonl'
LOCK_FILE = 'run.lock'
CONTROL_FILE = 'control.json'
RUN_LOG_FILE = 'run.log'

HEARTBEAT_SEC = 2.0
HEARTBEAT_STALE_SEC = 20.0

STATUS_CREATED = 'created'
STATUS_RUNNING = 'running'
STATUS_PAUSED = 'paused'
STATUS_STOPPED = 'stopped'
STATUS_INTERRUPTED = 'interrupted'
STATUS_FAILED = 'failed'
STATUS_COMPLETED = 'completed'


class RunLock:
    """the lock of a run: made with O_EXCL, kept alive by a heartbeat, taken over when its holder is gone"""

    def __init__(self, folder: str):
        self.file = os.path.join(folder, LOCK_FILE)

    def read(self) -> Optional[dict]:
        try:
            return json_read(self.file, None)
        except (ValueError, OSError):
            return {'pid': -1, 'host': '', 'heartbeat': 0}

    def holder_alive(self, holder: Optional[dict] = None) -> bool:
        holder = holder if holder is not None else self.read()
        if not holder:
            return False
        if time.time() - float(holder.get('heartbeat') or 0) > HEARTBEAT_STALE_SEC:
            return False
        if holder.get('host') == socket.gethostname():
            return pid_alive(holder.get('pid'))
        return True

    def acquire(self, run_id: str) -> Optional[dict]:
        """takes the lock; answers the holder that was found gone (a run interrupted), or raises when one is alive"""
        record = {'pid': os.getpid(), 'host': socket.gethostname(), 'runId': run_id, 'heartbeat': time.time(), 'timeStart': time_now()}
        gone = None
        for _ in range(3):
            try:
                fd = os.open(self.file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                holder = self.read()
                if self.holder_alive(holder):
                    raise RuntimeError(f'it runs already: pid {holder.get("pid")} on {holder.get("host")}, run {holder.get("runId")}')
                gone = holder
                try:
                    os.remove(self.file)
                except FileNotFoundError:
                    pass
                continue
            with os.fdopen(fd, 'w') as f:
                json.dump(record, f)
                f.flush()
                os.fsync(f.fileno())
            return gone
        raise RuntimeError('the lock could not be taken')

    def beat(self, run_id: str) -> None:
        holder = self.read() or {}
        if holder.get('runId') != run_id:
            return
        holder['heartbeat'] = time.time()
        json_write_atomic(self.file, holder)

    def release(self, run_id: str) -> None:
        holder = self.read() or {}
        if holder.get('runId') == run_id and os.path.exists(self.file):
            os.remove(self.file)


class Instance:
    def __init__(self, folder: str):
        self.dir = folder
        self.journal_file = os.path.join(folder, JOURNAL_FILE)
        self.lock = RunLock(folder)
        self.control_file = os.path.join(folder, CONTROL_FILE)

    def journal(self) -> Journal:
        return Journal(self.journal_file)

    def event_list(self) -> List[dict]:
        return jsonl_read(self.journal_file)[0]

    def control_request(self, request: str, by: str = '') -> None:
        if request not in ('pause', 'stop'):
            raise ValueError('a request is pause or stop')
        json_write_atomic(self.control_file, {'request': request, 'time': time_now(), 'by': by})

    def control_take(self) -> Optional[dict]:
        found = json_read(self.control_file, None) if os.path.exists(self.control_file) else None
        if found is not None:
            try:
                os.remove(self.control_file)
            except FileNotFoundError:
                pass
        return found

    def state(self) -> 'InstanceState':
        return state_replay(self.event_list(), self.lock)


class InstanceState:
    def __init__(self):
        self.created: Optional[dict] = None
        self.run_list: List[dict] = []
        self.step_by_id: Dict[str, dict] = {}
        self.task_by_key: Dict[str, dict] = {}
        self.status = STATUS_CREATED
        self.event_count = 0
        self.lock_holder: Optional[dict] = None
        # the workers of the last run: { id: { id, type, ..., state, failCount, error, timeChecked, timeNextCheck, taskDone, requeueCount } }
        self.worker_by_id: Dict[str, dict] = {}

    def worker_list(self) -> List[dict]:
        """the workers of the last run, each with the task it works on now (stepId, taskId) or none"""
        busy: Dict[str, dict] = {}
        if self.status == STATUS_RUNNING:
            for task in self.task_by_key.values():
                if task['status'] == 'running':
                    for worker_id in task.get('workerList') or []:
                        busy[worker_id] = {'stepId': task['stepId'], 'taskId': task['taskId']}
        return [{**one, 'task': busy.get(one['id'])} for one in self.worker_by_id.values()]

    def step(self, step_id: str) -> dict:
        found = self.step_by_id.get(step_id)
        if not found:
            found = {'id': step_id, 'status': 'pending', 'taskIdList': [], 'taskDone': 0, 'taskFailed': 0, 'stat': {}, 'error': None}
            self.step_by_id[step_id] = found
        return found

    def task(self, step_id: str, task_id: str) -> dict:
        key = f'{step_id}\t{task_id}'
        found = self.task_by_key.get(key)
        if not found:
            found = {'stepId': step_id, 'taskId': task_id, 'status': 'pending', 'attempt': 0, 'checkpoint': None, 'result': None, 'error': None}
            self.task_by_key[key] = found
        return found

    def task_list_of(self, step_id: str) -> List[dict]:
        step = self.step_by_id.get(step_id)
        if not step:
            return []
        return [self.task(step_id, task_id) for task_id in step['taskIdList']]

    def describe(self) -> dict:
        return {'status': self.status, 'eventCount': self.event_count, 'runCount': len(self.run_list),
                'runLast': self.run_list[-1] if self.run_list else None, 'lockHolder': self.lock_holder,
                'stepList': list(self.step_by_id.values())}


def state_replay(event_list: List[dict], lock: Optional[RunLock] = None) -> InstanceState:
    state = InstanceState()
    state.event_count = len(event_list)
    for event in event_list:
        kind = event.get('type')
        if kind == 'instance-create':
            state.created = event
        elif kind == 'run-start':
            state.worker_by_id = {}
            state.run_list.append({'runId': event.get('runId'), 'timeStart': event.get('time'), 'pid': event.get('pid'),
                                   'host': event.get('host'), 'scope': event.get('scope'), 'reason': None, 'timeEnd': None})
            # a task left running by a run that ended without saying is pending again
            # and a task or a step that failed is tried again by the new run
            for task in state.task_by_key.values():
                if task['status'] in ('running', 'failed'):
                    task['status'] = 'pending'
            for step in state.step_by_id.values():
                step['taskFailed'] = 0
                if step['status'] == 'failed':
                    step['status'] = 'running'
                    step['error'] = None
        elif kind == 'run-interrupted':
            for run in state.run_list:
                if run['runId'] == event.get('runId') and not run['reason']:
                    run['reason'] = 'interrupted'
                    run['timeEnd'] = event.get('time')
        elif kind == 'run-end':
            if state.run_list:
                state.run_list[-1].update({'reason': event.get('reason'), 'timeEnd': event.get('time'), 'error': event.get('error'), 'stat': event.get('stat')})
            for task in state.task_by_key.values():
                if task['status'] == 'running':
                    task['status'] = 'pending'
        elif kind == 'step-start':
            step = state.step(event['stepId'])
            step['status'] = 'running'
            step['taskIdList'] = list(event.get('taskIdList') or [])
            step['timeStart'] = event.get('time')
            for task_id in step['taskIdList']:
                state.task(event['stepId'], task_id)
        elif kind == 'task-start':
            task = state.task(event['stepId'], event['taskId'])
            task['status'] = 'running'
            task['attempt'] = int(event.get('attempt') or task['attempt'] + 1)
            task['workerList'] = list(event.get('workerList') or [])
        elif kind in ('task-cancel', 'task-requeue'):
            # stopped, or given back by a worker that stopped answering: pending again, nothing kept
            task = state.task(event['stepId'], event['taskId'])
            if task['status'] == 'running':
                task['status'] = 'pending'
            if kind == 'task-requeue':
                task['requeueCount'] = task.get('requeueCount', 0) + 1
                task['requeueReason'] = event.get('reason')
                if event.get('worker') in state.worker_by_id:
                    state.worker_by_id[event['worker']]['requeueCount'] += 1
        elif kind == 'worker-list':
            state.worker_by_id = {one['id']: {**one, 'state': 'untested', 'failCount': 0, 'error': None, 'timeChecked': None, 'timeNextCheck': None,
                                              'taskDone': 0, 'requeueCount': 0} for one in event.get('workerList') or [] if one.get('id')}
        elif kind == 'worker-health':
            found = state.worker_by_id.get(event.get('workerId'))
            if found is not None:
                found.update({key: event.get(key) for key in ('state', 'failCount', 'error', 'timeChecked', 'timeNextCheck')})
        elif kind == 'task-checkpoint':
            task = state.task(event['stepId'], event['taskId'])
            task['checkpoint'] = event.get('data')
        elif kind == 'task-done':
            task = state.task(event['stepId'], event['taskId'])
            if task['status'] != 'done':
                state.step(event['stepId'])['taskDone'] += 1
            task['status'] = 'done'
            task['result'] = event.get('result')
            task['error'] = None
            for worker_id in task.get('workerList') or []:
                if worker_id in state.worker_by_id:
                    state.worker_by_id[worker_id]['taskDone'] += 1
        elif kind == 'task-fail':
            task = state.task(event['stepId'], event['taskId'])
            task['error'] = event.get('error')
            if event.get('isFinal'):
                task['status'] = 'failed'
                state.step(event['stepId'])['taskFailed'] += 1
            else:
                task['status'] = 'pending'
        elif kind == 'step-done':
            step = state.step(event['stepId'])
            step['status'] = 'done'
            step['stat'] = event.get('stat') or {}
            step['timeEnd'] = event.get('time')
        elif kind == 'step-fail':
            step = state.step(event['stepId'])
            step['status'] = 'failed'
            step['error'] = event.get('error')
        elif kind == 'step-reopen':
            # done again: the step and its tasks from the start
            step = state.step(event['stepId'])
            for task_id in step['taskIdList']:
                task = state.task(event['stepId'], task_id)
                task.update({'status': 'pending', 'result': None, 'checkpoint': None, 'error': None})
            step.update({'status': 'pending', 'taskDone': 0, 'taskFailed': 0, 'round': event.get('round'), 'error': None})
    holder = lock.read() if lock else None
    state.lock_holder = holder
    if not state.run_list:
        state.status = STATUS_CREATED
    else:
        last = state.run_list[-1]
        if last['reason'] is None:
            if lock and lock.holder_alive(holder) and (holder or {}).get('runId') == last['runId']:
                state.status = STATUS_RUNNING
            else:
                state.status = STATUS_INTERRUPTED
        else:
            state.status = {'completed': STATUS_COMPLETED, 'paused': STATUS_PAUSED, 'scope': STATUS_PAUSED, 'breakpoint': STATUS_PAUSED,
                            'stopped': STATUS_STOPPED, 'failed': STATUS_FAILED, 'interrupted': STATUS_INTERRUPTED}.get(last['reason'], STATUS_PAUSED)
    return state


# what the side panel says of an execution made by an earlier version (dmt/core/graph.py, dmt/check/check_graph.py)
EARLIER_VERSION_TEXT = 'made by an earlier version'


def exec_version_problem(name: str, data: dict, frozen: Optional[dict], format_now: str) -> str:
    """'' for an execution of the shape the engine runs now; else why it cannot be run: it was made by an
    earlier version of the tool (doc/chk_impl.md#the-execution, doc/dmt_core_mig_exec.md#its-plan-frozen).
    Of both kinds of execution: its item `data` (the shape before held `plan`, no `hash`), its plan as frozen
    `frozen` (None when there is none: a migration execution of the shape before had no such item) and the
    format the engine runs (FROZEN_FORMAT of the kind's plan). Asked before the integrity of the frozen plan,
    so such an execution is never said to be a plan changed or lost"""
    is_shape_before = 'hash' not in data and isinstance(data.get('plan'), dict)
    format_said = (frozen or {}).get('format')
    if not is_shape_before and not (format_said and format_said != format_now):
        return ''
    return (f'the execution {name} was made by an earlier version of the tool' + (f' (its plan frozen as {format_said})' if format_said else '')
            + ': it can be looked at, not run. Make a new execution from its plan')
