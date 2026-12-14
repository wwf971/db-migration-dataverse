"""The engine running the steps of an instance (doc/dmt_impl_execution.md#the-engine).

A plan is a graph of steps (dependsOn); a step is a list of tasks, fixed when the step starts and
journaled with it, so a resumed run works on the same tasks. The engine starts every step whose
dependencies are done, and runs the tasks of all started steps side by side, at most maxConcurrency
at once; a step whose tasks are all done is finished by its handler.

    run            the steps in scope until nothing is left, a pause, a stop, a failure, the scope reached
    pause          no new task; the tasks in flight finish; run-end paused
    stop           the tasks in flight are told to stop (ctx.is_cancelled()); what they did not finish is
                   done again by the next run
    a task fails   tried again (taskRetryMax, waiting longer each time); then its step fails and the run
                   ends failed. A next run tries again
    admission      a task starts only once its handler admits it (task_acquire: the workers it needs
                   hired, dmt/run/worker.py); not admitted, it stays pending and nothing of it is started.
                   What it was given is released however it ends (task_release)
    given back     a task raising TaskRequeue (a worker it hired stopped answering) is pending again,
                   journaled task-requeue, its attempt not counted: done again later, by another worker
    killed         nothing to do now: the next run finds the lock of a dead process, journals
                   run-interrupted, and goes on from the journal
    per run        steps done again by every run (reopenList: an account check, as the accounts may
                   have changed): reopened when the run starts, and until they are done again no
                   task of another step starts (a gate)

A handler (StepHandler) knows a kind of step; the engine knows none.
"""
from __future__ import annotations

import os
import signal
import socket
import threading
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any, Callable, Dict, List, Optional

from dmt.run.instance import HEARTBEAT_SEC, Instance, state_replay
from dmt.util.ids import id_new, time_now

# a task given back (TaskRequeue) waits so long before it may be admitted again
REQUEUE_WAIT_SEC = 0.5


class Cancelled(Exception):
    """a task told to stop: it is done again by the next run"""


class TaskFatal(Exception):
    """a task that trying again cannot help (the schema changed under the plan): its step fails at once"""


class TaskRequeue(Exception):
    """a task that gives its work back, through no fault of its own (a worker it hired stopped
    answering): pending again, its attempt not counted, done again later; nothing it did is kept"""

    def __init__(self, message: str = '', worker: Optional[str] = None):
        super().__init__(message)
        self.worker = worker


# what a handler admits a task with when it needs nothing (task_acquire)
LEASE_NONE = True


class StepHandler:
    def task_list(self, step: dict, ctx: 'RunContext') -> List[dict]:
        """the tasks of a step, when it starts: [{ id, ... }]; deterministic from what is done before it"""
        return [{'id': 'all'}]

    def task_run(self, step: dict, task: dict, ctx: 'TaskContext') -> dict:
        """does a task; writes what it makes atomically before answering; answers its result"""
        raise NotImplementedError

    def step_finish(self, step: dict, ctx: 'RunContext', result_by_task: Dict[str, Any]) -> dict:
        """once every task is done: the stat of the step"""
        return {}

    def task_concurrency(self, step: dict) -> int:
        """at most how many tasks of the step at once; 0: no limit of its own"""
        return 0

    def task_acquire(self, step: dict, task: dict, ctx: 'RunContext') -> Any:
        """what a task needs before it starts (the workers it hires): a lease, given to the task as
        ctx.lease; None: not now, the task stays pending. LEASE_NONE: it needs nothing"""
        return LEASE_NONE

    def task_release(self, step: dict, task: dict, ctx: 'RunContext', lease: Any) -> None:
        """the lease of a task given back, however the task ended"""

    def lease_describe(self, lease: Any) -> Optional[list]:
        """what a lease names, journaled with the start of its task (the workers: [id, ...]); None: nothing"""
        return None


class RunContext:
    """what a handler reaches: the instance, its plan, the drivers, the journal"""

    def __init__(self, engine: 'Engine'):
        self.engine = engine
        self.instance = engine.instance
        self.dir = engine.instance.dir
        self.shared: Dict[str, Any] = {}
        self._lock = threading.Lock()

    def shared_get(self, key: str, make: Callable[[], Any]) -> Any:
        with self._lock:
            if key not in self.shared:
                self.shared[key] = make()
            return self.shared[key]

    def event(self, kind: str, **data) -> None:
        self.engine.event(kind, **data)

    def path(self, *part: str) -> str:
        return os.path.join(self.dir, *part)


class TaskContext:
    def __init__(self, run: RunContext, step: dict, task: dict, checkpoint: Any, attempt: int, lease: Any = LEASE_NONE):
        self.run = run
        self.step = step
        self.task = task
        self.checkpoint_last = checkpoint
        self.attempt = attempt
        self.lease = lease

    def checkpoint(self, data: Any) -> None:
        """what a long task has done so far, journaled: a resumed task starts from it"""
        self.checkpoint_last = data
        self.run.event('task-checkpoint', stepId=self.step['id'], taskId=self.task['id'], data=data)

    def is_cancelled(self) -> bool:
        return self.run.engine.is_stopping

    def cancel_check(self) -> None:
        if self.is_cancelled():
            raise Cancelled()

    def path(self, *part: str) -> str:
        return self.run.path(*part)


class Engine:
    def __init__(self, instance: Instance, step_list: List[dict], handler_by_kind: Dict[str, StepHandler],
                 option: Optional[dict] = None, scope: Optional[dict] = None, shared: Optional[dict] = None,
                 on_event: Optional[Callable[[dict], None]] = None, reopen_list: Optional[List[str]] = None, run_start: Optional[dict] = None):
        self.reopen_list = [one for one in reopen_list or [] if any(step['id'] == one for step in step_list)]
        self.run_start = run_start or {}
        self.instance = instance
        self.step_list = step_list
        self.step_by_id = {step['id']: step for step in step_list}
        self.handler_by_kind = handler_by_kind
        self.option = option or {}
        self.scope = scope or {}
        self.on_event = on_event
        self.run_id = id_new()
        self.journal = instance.journal()
        self.is_pausing = False
        self.is_stopping = False
        self.ctx = RunContext(self)
        self.ctx.shared.update(shared or {})
        self._heart_stop = threading.Event()
        # called once a run has started, after its run-start in the journal (the workers of the run say themselves)
        self.run_start_hook: Optional[Callable[[], None]] = None

    # ---------- journal
    def event(self, kind: str, **data) -> None:
        event = {'type': kind, 'time': time_now(), 'runId': self.run_id, **data}
        self.journal.append(event, is_synced=kind not in ('task-start', 'task-checkpoint'))
        if self.on_event:
            try:
                self.on_event(event)
            except Exception:
                pass

    # ---------- control
    def pause(self) -> None:
        self.is_pausing = True

    def stop(self) -> None:
        self.is_pausing = True
        self.is_stopping = True

    def _control_poll(self) -> None:
        found = self.instance.control_take()
        if not found:
            return
        if found.get('request') == 'stop':
            if not self.is_stopping:
                self.event('run-stop-request', by=found.get('by'))
            self.stop()
        elif found.get('request') == 'pause':
            if not self.is_pausing:
                self.event('run-pause-request', by=found.get('by'))
            self.pause()

    def _heartbeat(self) -> None:
        while not self._heart_stop.wait(HEARTBEAT_SEC):
            try:
                self.instance.lock.beat(self.run_id)
            except Exception:
                pass

    # ---------- scope
    def _scope_step_id_set(self) -> Optional[set]:
        """the steps this run may start: those before and of a phase, a step and what it needs"""
        allowed = None
        until = self.scope.get('untilStep')
        if until:
            if until not in self.step_by_id:
                raise ValueError(f'no step {until}')
            allowed = set()
            todo = [until]
            while todo:
                one = todo.pop()
                if one in allowed:
                    continue
                allowed.add(one)
                todo.extend(self.step_by_id[one].get('dependsOn') or [])
        phase = self.scope.get('untilPhase')
        if phase:
            phase_list = []
            for step in self.step_list:
                if step.get('phase') not in phase_list:
                    phase_list.append(step.get('phase'))
            if phase not in phase_list:
                raise ValueError(f'no phase {phase}')
            keep = set(phase_list[:phase_list.index(phase) + 1])
            by_phase = {step['id'] for step in self.step_list if step.get('phase') in keep}
            allowed = by_phase if allowed is None else allowed & by_phase
        return allowed

    # ---------- run
    def run(self) -> dict:
        gone = self.instance.lock.acquire(self.run_id)
        self.journal.open_for_append()
        old = self.instance.control_take()  # a request older than this run is not its own
        heart = threading.Thread(target=self._heartbeat, daemon=True)
        heart.start()
        reason, error = 'completed', None
        try:
            state = state_replay(self.instance.event_list())
            for run in state.run_list:
                if not run['reason']:
                    self.event('run-interrupted', runId=run['runId'], note='found unfinished by the next run')
            self.event('run-start', pid=os.getpid(), host=socket.gethostname(), scope=self.scope,
                       lockGone=gone, option=self.option, **self.run_start)
            for step_id in self.reopen_list:
                if state.step(step_id)['status'] in ('done', 'running', 'failed'):
                    self.event('step-reopen', stepId=step_id, round=self.run_id)
            if self.run_start_hook:
                self.run_start_hook()
            reason, error = self._loop()
        except Exception as caught:  # the engine itself failed: said, and the next run goes on
            reason, error = 'failed', f'{caught}\n{traceback.format_exc()}'
        finally:
            self.event('run-end', reason=reason, error=error, stat=self._stat())
            self._heart_stop.set()
            self.journal.close()
            self.instance.lock.release(self.run_id)
            for close in self.ctx.shared.get('closeList', []):
                try:
                    close()
                except Exception:
                    pass
        return {'runId': self.run_id, 'reason': reason, 'error': error}

    def _stat(self) -> dict:
        stat = {}
        for driver in (self.ctx.shared.get('driverBySide') or {}).values():
            # a pool: each of its connections apart
            for one in getattr(driver, 'driver_list', None) or [driver]:
                stat[one.connection.get('id', one.method)] = one.stat.snapshot()
        return stat

    def _loop(self):
        state = state_replay(self.instance.event_list())
        allowed = self._scope_step_id_set()
        step_limit = self.scope.get('stepLimit')
        breakpoint_set = set(self.scope.get('breakpointList') or [])
        max_concurrency = max(1, int(self.option.get('maxConcurrency') or 8))
        retry_max = max(1, int(self.option.get('taskRetryMax') or 3))
        step_started_count = 0
        attempt_of: Dict[str, int] = {}
        retry_at: Dict[str, float] = {}
        in_flight: Dict[Future, tuple] = {}
        step_failed: Optional[str] = None
        reason = None
        pool = ThreadPoolExecutor(max_workers=max_concurrency)
        try:
            while True:
                self._control_poll()
                now = time.monotonic()
                # finished tasks
                for future in [one for one in in_flight if one.done()]:
                    step_id, task, task_key, lease = in_flight.pop(future)
                    self._release(step_id, task, lease)
                    task_state = state.task(step_id, task['id'])
                    try:
                        result = future.result()
                        self.event('task-done', stepId=step_id, taskId=task['id'], result=result)
                        task_state.update({'status': 'done', 'result': result})
                        state.step(step_id)['taskDone'] += 1
                    except Cancelled:
                        self.event('task-cancel', stepId=step_id, taskId=task['id'])
                        task_state['status'] = 'pending'
                    except TaskRequeue as caught:
                        # given back: not an attempt of its own; tried again a little later, by whoever is hired then
                        attempt_of[task_key] = max(0, attempt_of.get(task_key, 0) - 1)
                        self.event('task-requeue', stepId=step_id, taskId=task['id'], reason=str(caught), worker=caught.worker)
                        task_state['status'] = 'pending'
                        retry_at[task_key] = now + REQUEUE_WAIT_SEC
                    except Exception as caught:
                        attempt = attempt_of.get(task_key, 0)
                        is_final = attempt >= retry_max or isinstance(caught, TaskFatal)
                        self.event('task-fail', stepId=step_id, taskId=task['id'], attempt=attempt, isFinal=is_final,
                                   error=f'{type(caught).__name__}: {caught}', trace=traceback.format_exc()[-2000:])
                        task_state['status'] = 'failed' if is_final else 'pending'
                        if is_final:
                            step_failed = step_failed or step_id
                            self.event('step-fail', stepId=step_id, error=f'the task {task["id"]} failed {attempt} times: {caught}')
                            state.step(step_id)['status'] = 'failed'
                            self.pause()
                        else:
                            retry_at[task_key] = now + min(30.0, 1.0 * (2 ** (attempt - 1)))
                # steps finished
                for step_id, step_state in list(state.step_by_id.items()):
                    if step_state['status'] != 'running' or step_id not in self.step_by_id:
                        continue
                    task_list = state.task_list_of(step_id)
                    if all(task['status'] == 'done' for task in task_list) and not any(key[0] == step_id for key in in_flight.values()):
                        step = self.step_by_id[step_id]
                        handler = self.handler_by_kind[step['kind']]
                        stat = handler.step_finish(step, self.ctx, {task['taskId']: task['result'] for task in task_list})
                        self.event('step-done', stepId=step_id, stat=stat)
                        step_state.update({'status': 'done', 'stat': stat})
                        if step_id in breakpoint_set or step.get('phase') in breakpoint_set and self._phase_done(state, step.get('phase')):
                            self.event('breakpoint', stepId=step_id)
                            reason = reason or 'breakpoint'
                            self.pause()
                if self.is_pausing:
                    if not in_flight:
                        return reason or ('stopped' if self.is_stopping else ('failed' if step_failed else 'paused')), \
                            (f'the step {step_failed} failed' if step_failed else None)
                    wait(list(in_flight), timeout=0.2, return_when=FIRST_COMPLETED)
                    continue
                # steps to start
                for step in self.step_list:
                    step_state = state.step(step['id'])
                    if step_state['status'] != 'pending':
                        continue
                    if allowed is not None and step['id'] not in allowed:
                        continue
                    if step_limit is not None and step_started_count >= int(step_limit):
                        continue
                    if not all(state.step(depend)['status'] == 'done' for depend in step.get('dependsOn') or []):
                        continue
                    handler = self.handler_by_kind.get(step['kind'])
                    if not handler:
                        raise RuntimeError(f'no handler for the step kind {step["kind"]}')
                    task_list = handler.task_list(step, self.ctx)
                    self.ctx.shared.setdefault('taskByStep', {})[step['id']] = {task['id']: task for task in task_list}
                    self.event('step-start', stepId=step['id'], phase=step.get('phase'), taskIdList=[task['id'] for task in task_list])
                    step_state.update({'status': 'running', 'taskIdList': [task['id'] for task in task_list], 'taskDone': 0})
                    for task in task_list:
                        state.task(step['id'], task['id'])
                    step_started_count += 1
                # tasks to run: while a step of every run is not done again, only its tasks
                gate = self._gate_of(state, allowed, step_limit is None or step_started_count < int(step_limit))
                slot = max_concurrency - len(in_flight)
                if slot > 0:
                    for step in self.step_list:
                        if slot <= 0:
                            break
                        step_state = state.step_by_id.get(step['id'])
                        if not step_state or step_state['status'] != 'running':
                            continue
                        if gate and step['id'] not in gate:
                            continue
                        handler = self.handler_by_kind[step['kind']]
                        limit = handler.task_concurrency(step)
                        running_here = sum(1 for key in in_flight.values() if key[0] == step['id'])
                        task_by_id = self._task_by_id(step, handler)
                        for task_state in state.task_list_of(step['id']):
                            if slot <= 0 or (limit and running_here >= limit):
                                break
                            if task_state['status'] != 'pending':
                                continue
                            task_key = f'{step["id"]}\t{task_state["taskId"]}'
                            if retry_at.get(task_key, 0) > now:
                                continue
                            task = task_by_id.get(task_state['taskId'])
                            if task is None:
                                raise RuntimeError(f'the step {step["id"]} has no task {task_state["taskId"]} any more')
                            # admitted, or not now: the next tasks of the step need the same, so they wait too
                            lease = handler.task_acquire(step, task, self.ctx)
                            if lease is None:
                                break
                            attempt_of[task_key] = attempt_of.get(task_key, 0) + 1
                            worker_list = handler.lease_describe(lease)
                            self.event('task-start', stepId=step['id'], taskId=task['id'], attempt=attempt_of[task_key], **({'workerList': worker_list} if worker_list else {}))
                            task_state['status'] = 'running'
                            ctx = TaskContext(self.ctx, step, task, task_state.get('checkpoint'), attempt_of[task_key], lease)
                            try:
                                future = pool.submit(handler.task_run, step, task, ctx)
                            except Exception:
                                self._release(step['id'], task, lease)
                                raise
                            in_flight[future] = (step['id'], task, task_key, lease)
                            slot -= 1
                            running_here += 1
                # done?
                if not in_flight:
                    if all(state.step(step['id'])['status'] == 'done' for step in self.step_list):
                        return 'completed', None
                    if any(state.step(step['id'])['status'] == 'running' for step in self.step_list):
                        # a step of no task finishes in the next turn; a task waits for its retry
                        time.sleep(0.05)
                        continue
                    # nothing runs and nothing more may start: what is left is out of the scope
                    return 'scope', None
                if in_flight:
                    wait(list(in_flight), timeout=0.2, return_when=FIRST_COMPLETED)
        finally:
            if in_flight:
                self.stop()
                wait(list(in_flight), timeout=30)
                for step_id, task, _key, lease in in_flight.values():
                    self._release(step_id, task, lease)
            pool.shutdown(wait=False)

    def _release(self, step_id: str, task: dict, lease: Any) -> None:
        if lease is LEASE_NONE or lease is None:
            return
        step = self.step_by_id.get(step_id)
        handler = self.handler_by_kind.get(step['kind']) if step else None
        if handler:
            try:
                handler.task_release(step, task, self.ctx, lease)
            except Exception:
                pass

    def _gate_of(self, state, allowed: Optional[set] = None, is_start_left: bool = True) -> set:
        """the steps of every run not done again yet, with what they depend on: only these run. One this run will
        not start (out of its scope: allowed, or past its limit of steps: is_start_left) holds nothing back, else
        a step it started would wait for it for ever"""
        def is_held(step_id: str) -> bool:
            status = state.step(step_id)['status']
            if status == 'running':
                return True
            return status != 'done' and is_start_left and (allowed is None or step_id in allowed)
        out, todo = set(), [step_id for step_id in self.reopen_list if is_held(step_id)]
        while todo:
            one = todo.pop()
            if one in out or one not in self.step_by_id:
                continue
            out.add(one)
            todo.extend(self.step_by_id[one].get('dependsOn') or [])
        return out

    def _task_by_id(self, step: dict, handler: StepHandler) -> Dict[str, dict]:
        """the tasks of a started step: as made in this run, or made again (deterministic) on resume"""
        found = self.ctx.shared.setdefault('taskByStep', {}).get(step['id'])
        if found is None:
            found = {task['id']: task for task in handler.task_list(step, self.ctx)}
            self.ctx.shared['taskByStep'][step['id']] = found
        return found

    def _phase_done(self, state, phase: str) -> bool:
        return all(state.step(step['id'])['status'] == 'done' for step in self.step_list if step.get('phase') == phase)


def signal_install(engine: Engine) -> None:
    """in a terminal: the first ctrl-c pauses (the tasks in flight finish), the second stops"""
    count = {'n': 0}

    def on_int(signum, frame):
        count['n'] += 1
        if count['n'] == 1:
            print('\npausing: the tasks in flight finish (ctrl-c again to stop now)', flush=True)
            engine.pause()
        else:
            print('\nstopping: what is not finished is done again by the next run', flush=True)
            engine.stop()

    def on_term(signum, frame):
        engine.stop()
    signal.signal(signal.SIGINT, on_int)
    signal.signal(signal.SIGTERM, on_term)
