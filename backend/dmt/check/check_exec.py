"""The check execution (doc/chk_impl.md#the-execution): a check plan run, as it was when the execution
was made. Its items (in the partition of its plan) say what it is; its run folder what happened:

    {id}           check-exec          { name, from: { plan, planName, versionId, versionNumber, isUnsaved },
                                       derivedFrom?, hash, note }: where its plan came from is said, never
                                       followed; derivedFrom: the execution it was derived from, likewise
                                       (dmt/check/check_derive.py)
    {id}.frozen    check-plan-frozen   the plan as frozen, a resource of its own depending on nothing: its
                                       document with every definition it used, its parameters, every
                                       action compiled (its spec), what was left out, the plan drawn
    {id}.report    check-report        its report: the receipt of every action. There once it is complete
                                       (before, built from what the runs left whenever it is asked for;
                                       written as a file of its own at any moment: dmt/check/check_report.py)

    run/{partition}/{id}/    journal.jsonl, run.lock, control.json, run.log   the engine's (dmt/run)
                             prepare/{action}.json   what was decided when the table was about to be
                                                     checked: its batches (ranges of ids)
                             key/{action}.json       for rows found by a key or by an expression, the
                                                     index of the target (its keys, the values of its columns)
                             outcome/{action}/{batch}.jsonl   the outcome of every row of a batch

It is run by the engine of the migration executions (dmt/run/engine.py), so its state is the replay
of its journal: before, ongoing, paused (why), complete. A run killed at any instant goes on from
where it was: a batch is done whole or done again, and reads only.

    step connect.{param}     every worker of a parameter asked whether it answers, by every run
    step prepare.{action}    the batches of the action cut (and the index of the target read)
    step batch.{action}      one task per batch: the rows of its range judged, their outcomes written

**Workers** (dmt/run/worker.py, doc/chk_impl.md#workers): the accounts a run works through, by
database parameter: the connection of the parameter (or of its database), or the members of its pool,
each `workerPerConnection` times. A prepare or a batch starts only once it has hired a worker of each
database it reads (worker_need), so with one connection on each side one batch goes at a time;
maxConcurrency is only an upper bound. A worker that stops answering while it works gives its batch
back (TaskRequeue: not checked at all, done again by another), and is asked again later, waiting
longer each time, until it answers.

What the runs did (when each started and stopped, the log of what they did, every error met) is told
from its journal by dmt/check/check_log.py, said by describe and carried by the report.

Start reading at CheckExec.run and at the three handlers under it.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from typing import Any, Dict, List, Optional, Union

from dmt.check.check_action import (ACTION_KIND_BY_ID, COUNT_KEY_LIST, OUTCOME_LIST, OUTCOME_PROBLEM_LIST, count_add, count_empty, identify_index_ready, identify_reads_target,
                                   receipt_build)
from dmt.check.check_log import journal_log, process_log_of, row_error_list
from dmt.check.check_plan import FROZEN_FORMAT, ROOT_PATH, CheckPlan, plan_freeze
from dmt.core.error import DmtError, conflict, invalid, not_found
from dmt.core.resource import folder_describe
from dmt.driver.base import DriverError
from dmt.run.engine import LEASE_NONE, Engine, StepHandler, TaskContext, TaskFatal
from dmt.run.worker import Worker, WorkerPool
from dmt.run.instance import (RUN_LOG_FILE, STATUS_COMPLETED, STATUS_CREATED, STATUS_FAILED, STATUS_INTERRUPTED, STATUS_RUNNING, Instance, exec_version_problem)
from dmt.util.fileio import Journal, hash_data, json_read, json_write_atomic, jsonl_iter, jsonl_write_atomic
from dmt.util.ids import id_new, name_default, time_now
from dmt.util.process import detached_kwargs

KIND_EXEC = 'check-exec'
KIND_FROZEN = 'check-plan-frozen'
KIND_REPORT = 'check-report'
# the report (doc/chk_impl.md#the-report); /1 (a version before: no runs, no log, no errors) is still read
REPORT_FORMAT = 'dmt.check-report/2'
REPORT_FORMAT_PREFIX = 'dmt.check-report/'

STATE_BEFORE = 'before'
STATE_ONGOING = 'ongoing'
STATE_PAUSED = 'paused'
STATE_COMPLETE = 'complete'


def exec_path(eid: str, *part: str) -> str:
    return '/'.join([f'{ROOT_PATH}/exec/{eid}', *part])


def key_frozen(eid: str) -> str:
    return f'{eid}.frozen'


def key_report(eid: str) -> str:
    return f'{eid}.report'


# ---------- the steps

def _worker_pool(ctx) -> WorkerPool:
    run = ctx.run if isinstance(ctx, TaskContext) else ctx
    return run.shared['workerPool']


def worker_need(spec: dict, purpose: str) -> List[str]:
    """the sides of an action a task of it reads, each a worker of its parameter to hire: a batch reads
    both tables; cutting the batches reads the ids of the source, and the keys of the target when its
    rows are found by key or by an expression; a kind may say otherwise (worker_side_list(spec, purpose))"""
    kind = ACTION_KIND_BY_ID[spec['kind']]
    said = getattr(kind, 'worker_side_list', None)
    if said:
        return list(said(spec, purpose))
    if purpose == 'batch':
        return ['source', 'target']
    if spec['kind'] != 'row-compare':
        return []
    return ['source', 'target'] if identify_reads_target(spec) else ['source']


class _Hire:
    """the lease of a task: the workers it hired, by side"""

    def __init__(self, side_list: List[str], worker_list: List[Worker]):
        self.side_list = side_list
        self.worker_list = worker_list

    def env_of(self, pool: WorkerPool) -> dict:
        return {side: pool.guard(worker) for side, worker in zip(self.side_list, self.worker_list)}


class HireHandler(StepHandler):
    """a step whose tasks read the databases of an action: each task hires a worker per side it reads"""
    purpose = 'batch'

    def task_acquire(self, step, task, ctx):
        spec = _spec_of(ctx, step)
        side_list = worker_need(spec, self.purpose)
        if not side_list:
            return LEASE_NONE
        worker_list = _worker_pool(ctx).hire([spec[side]['param'] for side in side_list], f'{step["id"]}\t{task["id"]}')
        return _Hire(side_list, worker_list) if worker_list else None

    def task_release(self, step, task, ctx, lease):
        if isinstance(lease, _Hire):
            _worker_pool(ctx).release(lease.worker_list)

    def lease_describe(self, lease):
        return list(dict.fromkeys(one.id for one in lease.worker_list)) if isinstance(lease, _Hire) else None


def _env_drivers(ctx: TaskContext) -> dict:
    """the drivers of the workers a task hired, by side"""
    return ctx.lease.env_of(_worker_pool(ctx)) if isinstance(ctx.lease, _Hire) else {}


def _spec_of(ctx, step: dict) -> dict:
    run = ctx.run if isinstance(ctx, TaskContext) else ctx
    return run.shared['specById'][step['param']['action']]


def prepare_file(folder: str, action_id: str) -> str:
    return os.path.join(folder, 'prepare', f'{action_id}.json')


def key_file(folder: str, action_id: str) -> str:
    return os.path.join(folder, 'key', f'{action_id}.json')


def outcome_file(folder: str, action_id: str, index: Any) -> str:
    return os.path.join(folder, 'outcome', action_id, f'{index}.jsonl')


# the order the rows of several outcomes are listed in: what differs first, then what is missing, ambiguous,
# not judged, the same
ROW_ORDER = ['different', 'missing', 'ambiguous', 'failed', 'same']


def outcome_list_of(folder: str, action_id: str, outcome: Union[str, List[str], None] = None, batch: Optional[int] = None, limit: int = 500, offset: int = 0) -> dict:
    """the outcomes of the rows of an action, from a run folder (an execution's, or the one a report file
    carries): of one outcome or of several (a list: none, every outcome), of one batch. Answers the rows
    asked for (outcomeList, total of them, offset) and how many rows of each outcome the action, or the
    batch, holds (countByOutcome: what the filters of its rows say)"""
    wanted = set([outcome] if isinstance(outcome, str) else outcome or []) - {''}
    prepared = json_read(prepare_file(folder, action_id), None) or {}
    # the rows of each outcome, in the order of the batches; listed outcome by outcome (ROW_ORDER: what
    # says most first), so the rows that differ are not lost behind thousands that are missing
    bucket: Dict[str, List[dict]] = {}
    count_by: Dict[str, int] = {}
    total = 0
    for one in prepared.get('batchList') or []:
        if batch is not None and one['index'] != int(batch):
            continue
        for row in jsonl_iter(outcome_file(folder, action_id, one['index'])):
            said = row.get('outcome') or ''
            count_by[said] = count_by.get(said, 0) + 1
            if wanted and said not in wanted:
                continue
            total += 1
            kept = bucket.setdefault(said, [])
            if len(kept) < offset + limit:
                kept.append({**row, 'batch': one['index']})
    order = ROW_ORDER + sorted(key for key in bucket if key not in ROW_ORDER)
    out = [row for key in order for row in bucket.get(key, [])][offset:offset + limit]
    return {'outcomeList': out, 'total': total, 'offset': offset, 'countByOutcome': count_by}


class OneTaskHandler(StepHandler):
    def task_list(self, step, ctx):
        return [{'id': 'run'}]

    def step_finish(self, step, ctx, result_by_task):
        return dict(next(iter(result_by_task.values()), None) or {})


class ConnectHandler(OneTaskHandler):
    """every worker of a parameter asked whether it answers, at the start of every run: those that do
    not are asked again later, and the run goes on with the others; none answering ends the run"""

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        param = step['param']['param']
        pool = _worker_pool(ctx)
        worker_list = pool.of_type(param)
        answering = pool.probe_type(param)
        if not answering:
            said = '; '.join(f'{one.info.get("label") or one.id}: {one.last_error}' for one in worker_list) or 'it has no worker'
            raise TaskFatal(f'the database of the parameter {param} does not answer through any of its {len(worker_list)} workers: {said}')
        try:
            who = answering[0].driver.who_am_i()
        except DriverError:
            who = {}
        return {'param': param, 'user': str(who.get('userId') or who.get('UserId') or ''), 'version': who.get('version'),
                'workerCount': len(worker_list), 'workerHealthy': len(answering)}


class PrepareHandler(HireHandler, OneTaskHandler):
    """what is decided when a table is about to be checked: its batches, the index of the target (its keys, or
    the values of the columns of an expression)"""
    purpose = 'prepare'

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        spec = _spec_of(ctx, step)
        folder = ctx.run.dir
        env = {**_env_drivers(ctx), 'cancel_check': ctx.cancel_check}
        prepared = ACTION_KIND_BY_ID[spec['kind']].prepare(spec, env)
        key_index = prepared.pop('keyIndex', None)
        if key_index is not None:
            json_write_atomic(key_file(folder, spec['id']), key_index)
            prepared['keyIndex'] = {key: key_index.get(key) for key in ('rowCount', 'emptyCount', 'duplicateCount')}
        prepared['time'] = time_now()
        json_write_atomic(prepare_file(folder, spec['id']), prepared)
        return {'rowCount': prepared.get('rowCount'), 'batchCount': len(prepared['batchList']), **({'keyIndex': prepared['keyIndex']} if key_index is not None else {})}


class BatchHandler(HireHandler):
    """the batches of an action, a task each, as they were cut by its prepare step"""

    def task_list(self, step, ctx):
        prepared = json_read(prepare_file(ctx.dir, step['param']['action']), None) or {}
        return [{'id': str(batch['index']), **batch} for batch in prepared.get('batchList') or []]

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        spec = _spec_of(ctx, step)
        folder = ctx.run.dir
        prepared = {}
        if identify_reads_target(spec):
            prepared = {'keyIndex': ctx.run.shared_get(f'keyIndex:{spec["id"]}', lambda: identify_index_ready(json_read(key_file(folder, spec['id']), {}) or {}))}
        env = {**_env_drivers(ctx), 'pageSize': ctx.run.shared['option'].get('pageSize'), 'cancel_check': ctx.cancel_check, 'prepared': prepared}
        result, outcome_list = ACTION_KIND_BY_ID[spec['kind']].batch_run(spec, task, env)
        file = outcome_file(folder, spec['id'], task['index'])
        os.makedirs(os.path.dirname(file), exist_ok=True)
        jsonl_write_atomic(file, outcome_list)
        return result

    def step_finish(self, step, ctx, result_by_task):
        count: Dict[str, int] = {}
        for result in result_by_task.values():
            count_add(count, (result or {}).get('count'))
        return {'count': count, 'batchCount': len(result_by_task)}


HANDLER_BY_KIND = {'check-connect': ConnectHandler(), 'check-prepare': PrepareHandler(), 'check-batch': BatchHandler()}

# at most how long an unhealthy worker waits before it is asked again (the plan option workerCheckMaxSec)
WORKER_CHECK_MAX_SEC = 120


def worker_count_of(param: dict, pool: Optional[dict] = None) -> dict:
    """how many workers a database parameter has: { connectionCount, perConnection, count }. A
    connection works perConnection times at once (the parameter's workerPerConnection, else 1); a pool,
    each of its connections as the parameter says, else as the pool says"""
    if param.get('pool'):
        connection_count = len((pool or {}).get('connectionList') or [])
        per = int(param.get('workerPerConnection') or (pool or {}).get('workerPerConnection') or 1)
    else:
        connection_count = 1 if param.get('connection') else 0
        per = int(param.get('workerPerConnection') or 1)
    return {'connectionCount': connection_count, 'perConnection': per, 'count': connection_count * per}


class _DriverUnopened:
    """the driver of a connection that could not be opened when the run started (its folder or its
    sign-in missing a moment): every call tries to open it again, and fails as a database failing
    would, so its workers are not answering, asked again later, until it opens"""
    # what is asked of a driver without calling it (the stat of a run: getattr with a default)
    driver_list = None
    worker_count = 1

    def __init__(self, connection_id: str, open_fn, error: Exception):
        from dmt.driver.base import DriverStat
        self.connection = {'id': connection_id}
        self.method = ''
        self.stat = DriverStat()
        self._open = open_fn
        self._error = error
        self._driver = None
        self._lock = threading.Lock()

    def _opened(self):
        with self._lock:
            if self._driver is None:
                try:
                    self._driver = self._open()
                except Exception as error:
                    self._error = error
                    said = str(getattr(error, 'message', None) or error)
                    raise DriverError(said if 'cannot be opened' in said else f'the connection cannot be opened: {said}')
            return self._driver

    def __getattr__(self, name: str):
        if name.startswith('_'):
            raise AttributeError(name)
        return getattr(self._opened(), name)

    def close(self) -> None:
        if self._driver is not None:
            self._driver.close()


def worker_list_of(project, param_list: List[dict]):
    """the workers of a run, by database parameter, and the driver of each connection they work
    through (one per connection, shared by its workers and by parameters naming it alike)"""
    from dmt.core.resource import ConnectionStore, PoolStore
    from dmt.driver.registry import driver_of_connection
    connections = ConnectionStore(project)
    driver_by: Dict[str, Any] = {}
    out: List[Worker] = []
    try:
        for param in param_list:
            pool = PoolStore(project).get(param['pool']) if param.get('pool') else None
            connection_list = list((pool or {}).get('connectionList') or []) if pool else [param['connection']] if param.get('connection') else []
            if not connection_list:
                raise invalid(f'the parameter {param["id"]} is reached through no connection')
            per = worker_count_of(param, pool)['perConnection']
            for connection_id in connection_list:
                if connection_id not in driver_by:
                    try:
                        driver_by[connection_id] = driver_of_connection(project, connection_id)
                    except DriverError:
                        raise
                    except Exception as error:  # not to be opened now: its workers do not answer, and are asked again
                        if not connections.folder.find(connection_id):
                            raise
                        driver_by[connection_id] = _DriverUnopened(connection_id, lambda one=connection_id: driver_of_connection(project, one), error)
                connection = connections.folder.find(connection_id) or {}
                name = connection.get('name') or connection_id
                for index in range(per):
                    out.append(Worker(f'{param["id"]}:{connection_id}:{index + 1}', param['id'], driver_by[connection_id],
                                      {'param': param['id'], 'database': param.get('database'), 'connection': connection_id, 'connectionName': name,
                                       'user': ((connection.get('auth') or {}).get('user') or ''), 'pool': (pool or {}).get('id'),
                                       'label': name if per == 1 else f'{name} #{index + 1}'}))
    except Exception:
        for driver in driver_by.values():
            try:
                driver.close()
            except Exception:
                pass
        raise
    return out, driver_by


def param_driver_open(project, param: dict):
    """a driver of a database parameter as its runs reach it: its connection, else the first of its pool"""
    from dmt.core.resource import PoolStore
    from dmt.driver.registry import driver_of_connection
    if param.get('pool'):
        connection_list = list(PoolStore(project).get(param['pool']).get('connectionList') or [])
    else:
        connection_list = [param['connection']] if param.get('connection') else []
    if not connection_list:
        raise invalid(f'the parameter {param.get("id")} is reached through no connection')
    return driver_of_connection(project, connection_list[0])


def step_list_of(frozen: dict) -> List[dict]:
    """the steps of a frozen plan: a connect per database parameter an action names, then a prepare
    and its batches per action"""
    param_used = list(dict.fromkeys(spec[side]['param'] for spec in frozen['actionList'] for side in ('source', 'target')))
    # asked by every run: the accounts may have changed, and a worker that did not answer may now
    out = [{'id': f'connect.{param}', 'kind': 'check-connect', 'dependsOn': [], 'param': {'param': param}, 'isPerRun': True} for param in param_used]
    for spec in frozen['actionList']:
        need = list(dict.fromkeys(f'connect.{spec[side]["param"]}' for side in ('source', 'target')))
        out.append({'id': f'prepare.{spec["id"]}', 'kind': 'check-prepare', 'dependsOn': need, 'param': {'action': spec['id']}})
        out.append({'id': f'batch.{spec["id"]}', 'kind': 'check-batch', 'dependsOn': [f'prepare.{spec["id"]}'], 'param': {'action': spec['id']}})
    return out


# ---------- the execution

class CheckExec:
    def __init__(self, project, eid: str):
        self.project = project
        self.id = eid
        record = project.workspace.record(eid)
        if not record or record.get('kind') != KIND_EXEC:
            raise not_found(f'no check execution {eid}')
        self.partition = record.get('partition') or 'real'
        self.data = dict(project.workspace.data(eid) or {})
        self.dir = project.run_dir(self.partition, eid)
        self.instance = Instance(self.dir)

    # ----- what it runs
    def frozen(self) -> dict:
        frozen = self.project.workspace.data(key_frozen(self.id))
        why = self.version_problem(frozen)
        if why:
            raise conflict(why)
        if not frozen:
            raise not_found(f'the check execution {self.id} lost the plan it froze')
        if hash_data({key: value for key, value in frozen.items() if key not in ('time', 'hash')}) != self.data.get('hash'):
            raise conflict(f'the plan the execution {self.id} froze changed since: an execution never runs another plan')
        return frozen

    def version_problem(self, frozen: Optional[dict] = None) -> str:
        """'' for an execution of the current shape; else why it cannot be run: made by an earlier version of
        the tool (dmt/run/instance.py exec_version_problem). frozen: its plan as frozen, when read already"""
        if frozen is None:
            frozen = self.project.workspace.data(key_frozen(self.id))
        return exec_version_problem(self.data.get('name') or self.id, self.data, frozen, FROZEN_FORMAT)

    # ----- its state
    def state(self):
        return self.instance.state()

    def state_of(self, instance_state=None) -> dict:
        """{ state, reason, detail }: before | ongoing | paused (why) | complete"""
        st = instance_state or self.state()
        if st.status == STATUS_COMPLETED:
            return {'state': STATE_COMPLETE, 'reason': '', 'detail': ''}
        if st.status == STATUS_CREATED:
            return {'state': STATE_BEFORE, 'reason': '', 'detail': ''}
        if st.status == STATUS_RUNNING:
            return {'state': STATE_ONGOING, 'reason': '', 'detail': ''}
        if st.status == STATUS_INTERRUPTED:
            return {'state': STATE_PAUSED, 'reason': 'crash', 'detail': 'the run ended without saying: it goes on from where it was'}
        if st.status == STATUS_FAILED:
            failed = [step for step in st.step_by_id.values() if step['status'] == 'failed']
            last = st.run_list[-1] if st.run_list else {}
            return {'state': STATE_PAUSED, 'reason': 'failed', 'detail': '; '.join(f'{step["id"]}: {step.get("error") or ""}' for step in failed[:3]) or (last.get('error') or '')}
        return {'state': STATE_PAUSED, 'reason': 'paused', 'detail': ''}

    def _action_state(self, spec: dict, st, is_ongoing: bool) -> dict:
        """one action as the journal says it: its state, its batches each with its state and counts,
        the counts summed"""
        aid = spec['id']
        prepare = st.step_by_id.get(f'prepare.{aid}') or {'status': 'pending'}
        prepare_task = st.task_by_key.get(f'prepare.{aid}\trun') or {}
        batch_step = st.step_by_id.get(f'batch.{aid}') or {'status': 'pending'}
        prepared = json_read(prepare_file(self.dir, aid), None) if prepare['status'] == 'done' else None
        batch_list = []
        count: Dict[str, int] = count_empty() if spec['kind'] == 'row-compare' else {}
        for batch in (prepared or {}).get('batchList') or []:
            task = st.task_by_key.get(f'batch.{aid}\t{batch["index"]}') or {}
            status = task.get('status') or 'pending'
            state = 'done' if status == 'done' else 'failed' if status == 'failed' else 'running' if status == 'running' and is_ongoing else 'pending'
            result = task.get('result') or {}
            if state == 'done':
                count_add(count, result.get('count'))
            batch_list.append({'index': batch['index'], 'state': state, 'result': result if state == 'done' else None, 'rowCount': batch.get('rowCount'),
                               **({'error': task.get('error')} if task.get('error') and state != 'done' else {})})
        done = sum(1 for one in batch_list if one['state'] == 'done')
        failed = sum(1 for one in batch_list if one['state'] == 'failed')
        error = prepare.get('error') or prepare_task.get('error') if prepare['status'] != 'done' else batch_step.get('error')
        if prepare['status'] == 'failed':
            state = 'failed'
        elif prepare['status'] != 'done':
            # cutting its batches only while its task runs: a step started whose task waits for a worker is waiting
            state = 'preparing' if prepare_task.get('status') == 'running' and is_ongoing else 'pending'
        elif batch_list and done == len(batch_list):
            state = 'done'
        elif failed:
            state = 'failed'
        elif any(one['state'] == 'running' for one in batch_list):
            state = 'running'
        else:
            state = 'pending' if done == 0 else 'paused' if not is_ongoing else 'running'
        mini = {'state': 'done' if state == 'done' else state, 'count': count, 'isClean': False, 'summary': ''}
        ACTION_KIND_BY_ID[spec['kind']].receipt_finish(mini)
        return {'id': aid, 'kind': spec['kind'], 'name': spec.get('name') or aid, 'source': _side_word(spec['source']), 'target': _side_word(spec['target']), 'state': state,
                'isClean': mini['isClean'], 'summary': mini['summary'], 'rowCount': (prepared or {}).get('rowCount'), 'batchTotal': len(batch_list), 'batchDone': done, 'batchFailed': failed,
                'count': count, 'error': error, 'batchList': batch_list, 'prepared': prepared}

    def journal_log(self, frozen: Optional[dict] = None) -> dict:
        """what its runs did, from its journal: { runList, logList, errorList } (dmt/check/check_log.py)"""
        name_by = {spec['id']: spec.get('name') or spec['id'] for spec in (frozen or {}).get('actionList') or []}
        return journal_log(self.instance.event_list(), name_by)

    def describe(self, is_detailed: bool = False) -> dict:
        st = self.state()
        state = self.state_of(st)
        is_ongoing = state['state'] == STATE_ONGOING
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'note': self.data.get('note') or '', 'from': self.data.get('from') or {},
               **({'derivedFrom': self.data['derivedFrom']} if self.data.get('derivedFrom') else {}), **folder_describe(self.partition),
               'timeCreated': self.data.get('timeCreated'), **state, 'runCount': len(st.run_list),
               'hasReport': self.project.workspace.has(key_report(self.id))}
        try:
            frozen = self.frozen()
        except Exception as error:
            out = {**out, 'problem': str(getattr(error, 'message', error)), 'count': count_empty(), 'progress': {'actionDone': 0, 'actionTotal': 0, 'batchDone': 0, 'batchTotal': 0}, 'actionList': []}
            # made by an earlier version of the tool: a state, looked at and never run, not an error
            if self.version_problem():
                out['isEarlierVersion'] = True
            # what its runs did is told by its journal, whatever became of its plan
            return {**out, **self.journal_log(None)} if is_detailed else out
        action_list = [self._action_state(spec, st, is_ongoing) for spec in frozen['actionList']]
        count = count_empty()
        for one in action_list:
            if one['kind'] == 'row-compare':
                count_add(count, one['count'])
        out['count'] = count
        out['progress'] = {'actionDone': sum(1 for one in action_list if one['state'] == 'done'), 'actionTotal': len(action_list),
                           'batchDone': sum(one['batchDone'] for one in action_list), 'batchTotal': sum(one['batchTotal'] for one in action_list)}
        out['actionCleanCount'] = sum(1 for one in action_list if one['isClean'])
        out['isClean'] = state['state'] == STATE_COMPLETE and out['actionCleanCount'] == len(action_list)
        out['databaseList'] = [{'param': one['id'], 'database': one.get('database')} for one in frozen.get('paramList') or [] if one.get('type') == 'database']
        if not is_detailed:
            return out
        out['actionList'] = [{key: value for key, value in one.items() if key != 'prepared'} for one in action_list]
        out['paramList'] = frozen.get('paramList') or []
        out['option'] = frozen.get('option') or {}
        out['timeFrozen'] = frozen.get('time')
        out['leftOutList'] = frozen.get('leftOutList') or []
        out['dependCount'] = len(frozen.get('dependList') or [])
        out['connectList'] = [{'param': step_id[len('connect.'):], 'status': step['status'], 'error': step.get('error'), **(((st.task_by_key.get(f'{step_id}\trun') or {}).get('result')) or {})}
                              for step_id, step in st.step_by_id.items() if step_id.startswith('connect.')]
        out['workerList'] = _worker_list_described(st, frozen)
        said = self.journal_log(frozen)
        out['runList'] = said['runList']
        out['logList'] = said['logList']
        out['errorList'] = said['errorList'] + row_error_list(out['actionList'])
        out['dir'] = os.path.relpath(self.dir, self.project.root)
        return out

    # ----- running
    def _check_runnable(self) -> None:
        state = self.state_of()
        if state['state'] == STATE_ONGOING:
            raise conflict(f'the check execution {self.data.get("name") or self.id} is going already')
        if state['state'] == STATE_COMPLETE:
            raise conflict(f'the check execution {self.data.get("name") or self.id} is complete: make a new one to check again')

    def run(self, on_event=None, signal_handler=None) -> dict:
        """a run: every step not done yet, until all are done, a pause or a failure. Complete, its
        report is written as its item"""
        self._check_runnable()
        frozen = self.frozen()
        param_used = {spec[side]['param'] for spec in frozen['actionList'] for side in ('source', 'target')}
        worker_list, driver_by_connection = worker_list_of(self.project, [param for param in frozen['paramList'] if param['id'] in param_used])
        option = frozen.get('option') or {}
        step_list = step_list_of(frozen)
        engine = Engine(self.instance, step_list, HANDLER_BY_KIND,
                        option={'maxConcurrency': option.get('maxConcurrency') or 4, 'taskRetryMax': option.get('retryMax') or 3},
                        shared={'specById': {spec['id']: spec for spec in frozen['actionList']}, 'driverBySide': driver_by_connection, 'option': option,
                                'closeList': [driver.close for driver in driver_by_connection.values()]},
                        on_event=on_event, reopen_list=[step['id'] for step in step_list if step.get('isPerRun')])
        pool = WorkerPool(worker_list, check_max_sec=option.get('workerCheckMaxSec') or WORKER_CHECK_MAX_SEC, on_event=engine.event)
        engine.ctx.shared['workerPool'] = pool
        engine.ctx.shared.setdefault('closeList', []).insert(0, pool.stop)
        # the workers said in the journal of the run, once it has started
        engine.run_start_hook = pool.start
        if signal_handler:
            signal_handler(engine)
        result = engine.run()
        if self.state().status == STATUS_COMPLETED:
            try:
                self.report_write()
            except Exception as error:
                result['reportError'] = str(error)
        return result

    def run_detached(self) -> dict:
        self._check_runnable()
        self.frozen()
        argv = [sys.executable, '-m', 'dmt', '--project', self.project.root, 'check-exec', 'run', self.id]
        env = dict(os.environ)
        backend = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        env['PYTHONPATH'] = backend + os.pathsep + env.get('PYTHONPATH', '')
        env.setdefault('PYTHONUTF8', '1')
        os.makedirs(self.dir, exist_ok=True)
        log = open(os.path.join(self.dir, RUN_LOG_FILE), 'a', encoding='utf-8')
        log.write(f'\n--- {time_now()} {" ".join(argv[2:])}\n')
        log.flush()
        process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=self.project.root, env=env, **detached_kwargs())
        log.close()
        return {'pid': process.pid, 'isDetached': True}

    def pause(self, by: str = '') -> dict:
        """the batches going end at their next page and are done again by the next run"""
        if self.state().status != STATUS_RUNNING:
            raise conflict(f'the check execution {self.data.get("name") or self.id} is not going')
        self.instance.control_request('stop', by)
        return {'requested': 'pause'}

    # ----- what it found
    def _spec(self, action_id: str) -> dict:
        spec = next((one for one in self.frozen()['actionList'] if one['id'] == action_id), None)
        if not spec:
            raise not_found(f'the execution has no action {action_id}')
        return spec

    def outcome_of(self, action_id: str, index: Any) -> List[dict]:
        return list(jsonl_iter(outcome_file(self.dir, action_id, index)))

    def receipt(self, action_id: str, st=None, sample_max: Optional[int] = None) -> dict:
        """the receipt of one action, from what its batches left (doc/chk_impl_action.md#the-receipt)"""
        spec = self._spec(action_id)
        st = st or self.state()
        found = self._action_state(spec, st, self.state_of(st)['state'] == STATE_ONGOING)
        sample = int((self.frozen().get('option') or {}).get('sampleMax', 100)) if sample_max is None else sample_max
        is_unprepared = found['prepared'] is None
        return receipt_build(spec, found['prepared'], found['batchList'], lambda index: self.outcome_of(action_id, index), sample,
                             state=('failed' if found['state'] == 'failed' else 'pending') if is_unprepared else None, error=found.get('error'))

    def outcome_list(self, action: str, outcome: Union[str, List[str], None] = None, batch: Optional[int] = None, limit: int = 500, offset: int = 0,
                     is_side_by_side: bool = False) -> dict:
        """the outcomes of the rows of an action: of one outcome or of several, of one batch; is_side_by_side:
        with those that are not the same side by side (sideBySide: dmt/check/check_sides.py)"""
        spec = self._spec(action)
        out = outcome_list_of(self.dir, spec['id'], outcome, batch, limit, offset)
        if is_side_by_side:
            from dmt.check.check_sides import shape_of_spec, side_by_side
            out['sideBySide'] = side_by_side(shape_of_spec(spec), out['outcomeList'])
        return out

    def row(self, action: str, row: str) -> dict:
        """one row of an action whole (dmt/check/check_row.py): its line, and the rows read again now through what
        the parameters of the plan as frozen are bound to, as its runs reach them; every column of each table
        as the plan's tables describe it, each pair judged again. A database not reached is said (readWhy)"""
        from dmt.check.check_row import column_list_of, definition_of_side, outcome_find, reading_table_of, row_whole_read
        spec = self._spec(action)
        if spec['kind'] != 'row-compare':
            raise invalid(f'the action {spec.get("name") or action} counts rows: it has no row of its own')
        line = outcome_find(self.dir, spec['id'], row)
        if line is None:
            raise not_found(f'the action {spec.get("name") or action} has no row {row}')
        frozen = self.frozen()
        param_by = {param['id']: param for param in frozen.get('paramList') or []}
        column_by = {side: column_list_of(definition_of_side(frozen.get('document'), spec, side), spec[side]['table'].get('primaryId') or '',
                                          reading_table_of(self.project, param_by.get(spec[side]['param']), spec[side]['table'].get('logical') or ''))
                     for side in ('source', 'target')}
        return row_whole_read(spec, column_by, line, lambda side: param_driver_open(self.project, param_by.get(spec[side]['param']) or {'id': spec[side]['param']}))

    def report_build(self) -> dict:
        """The report (doc/chk_impl.md#the-report): the receipt of every action and their counts summed,
        the runs (when each started and stopped, how it ended), the log of what they did, every error met,
        what a detached run printed. Built from what the runs left, at any moment, whatever its state (not
        run yet, going, paused, failed, complete), said so; a plan it lost is said too (problem), what its
        runs did still told"""
        st = self.state()
        state = self.state_of(st)
        time_list = [one.get('timeStart') for one in st.run_list if one.get('timeStart')]
        out = {'format': REPORT_FORMAT, 'exec': {'key': self.id, 'name': self.data.get('name') or self.id, 'note': self.data.get('note') or '', 'timeCreated': self.data.get('timeCreated'),
                                                 **({'derivedFrom': self.data['derivedFrom']} if self.data.get('derivedFrom') else {})},
               'from': dict(self.data.get('from') or {}), 'time': time_now(), 'timeStart': min(time_list) if time_list else None,
               'timeEnd': st.run_list[-1].get('timeEnd') if st.run_list else None, **state, 'isComplete': state['state'] == STATE_COMPLETE}
        try:
            frozen = self.frozen()
        except DmtError as error:
            said = self.journal_log(None)
            return {**out, 'problem': error.message, 'isClean': False, 'actionCount': 0, 'actionCleanCount': 0, 'batchCount': 0, 'count': count_empty(),
                    'progress': {'actionDone': 0, 'actionTotal': 0, 'batchDone': 0, 'batchTotal': 0}, 'option': {}, 'paramList': [], 'leftOutList': [],
                    **said, 'processLog': process_log_of(self.dir), 'actionList': []}
        receipt_list = [self.receipt(spec['id'], st) for spec in frozen['actionList']]
        count = count_empty()
        for receipt in receipt_list:
            if receipt['kind'] == 'row-compare':
                count_add(count, receipt['count'])
        said = self.journal_log(frozen)
        batch_list = [batch for receipt in receipt_list for batch in receipt['batchList']]
        return {**out, 'from': {**(frozen.get('from') or {}), 'hash': frozen.get('hash')},
                'isClean': state['state'] == STATE_COMPLETE and all(receipt['isClean'] for receipt in receipt_list),
                'actionCount': len(receipt_list), 'actionCleanCount': sum(1 for receipt in receipt_list if receipt['isClean']),
                'batchCount': len(batch_list), 'count': count,
                'progress': {'actionDone': sum(1 for receipt in receipt_list if receipt.get('state') == 'done'), 'actionTotal': len(receipt_list),
                             'batchDone': sum(1 for batch in batch_list if batch.get('state') == 'done'), 'batchTotal': len(batch_list)},
                'option': frozen.get('option') or {},
                'paramList': [{key: one.get(key) for key in ('id', 'type', 'database', 'plan', 'name', 'throughName', 'connection', 'pool', 'reading', 'planTable', 'versionByKey') if one.get(key) is not None}
                              for one in frozen.get('paramList') or []],
                'leftOutList': frozen.get('leftOutList') or [],
                'runList': said['runList'], 'logList': said['logList'], 'errorList': said['errorList'] + row_error_list(receipt_list),
                'processLog': process_log_of(self.dir),
                'actionList': receipt_list}

    def report_write(self) -> dict:
        report = self.report_build()
        self.project.workspace.put(KIND_REPORT, key_report(self.id), report, partition=self.partition, lang='json', name=f'{self.data.get("name") or self.id}: report',
                                   path_list=[exec_path(self.id, 'report')], note='complete')
        return report

    def report(self) -> dict:
        """the report: the item written when it completed, else as it is now (isLive). An item a version
        before wrote (format /1: no runs, no log) is built again: what the runs left says the same, and more"""
        found = self.project.workspace.data(key_report(self.id))
        if found and found.get('format') == REPORT_FORMAT:
            return {**found, 'isLive': False, 'versionId': self.project.workspace.version_head(key_report(self.id))}
        return {**self.report_build(), 'isLive': not found}


def _worker_list_described(st, frozen: dict) -> List[dict]:
    """the workers of the last run as the journal says them: their health, and what each works on now
    ({ kind: batch | prepare, action, actionName, index? })"""
    name_by = {spec['id']: spec.get('name') or spec['id'] for spec in frozen.get('actionList') or []}
    out = []
    for one in st.worker_list():
        task = one.get('task')
        doing = None
        if task:
            kind, _, action = str(task['stepId']).partition('.')
            doing = {'kind': kind, 'action': action, 'actionName': name_by.get(action, action), **({'index': int(task['taskId'])} if kind == 'batch' and str(task['taskId']).isdigit() else {})}
        out.append({**{key: one.get(key) for key in WORKER_KEY_LIST}, 'doing': doing})
    return out


WORKER_KEY_LIST = ['id', 'param', 'database', 'connection', 'connectionName', 'user', 'pool', 'label', 'state', 'failCount', 'error', 'timeChecked', 'timeNextCheck', 'taskDone', 'requeueCount']


def _side_word(side: dict) -> dict:
    return {'param': side.get('param'), 'database': side.get('database'), 'databaseName': side.get('databaseName'), 'table': side['table']['logical'],
            'tableName': side['table'].get('name') or side['table']['logical']}


# ---------- the store

def exec_list(project) -> List[dict]:
    out = []
    for record in project.workspace.records(KIND_EXEC):
        try:
            out.append(CheckExec(project, record['key']).describe())
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error)})
    return out


def exec_create(project, plan_id: str, name: str = '') -> dict:
    """An execution of a plan as it is now (its changes not saved included, said so): the plan resolved
    and frozen into a resource of its own (refused while the plan has an error). It says where it came
    from, and follows none of it: the plan changed, checked out at another version or removed changes
    nothing of it. The version it was made from is kept as it was from then on (locked), so what it
    says it came from stays what it came from"""
    plan = CheckPlan(project, plan_id)
    frozen = plan_freeze(project, plan_id)
    name = (name or '').strip() or name_default('Check execution', [one.get('name') for one in exec_list(project)])
    eid = exec_put(project, frozen, name, plan.partition)
    if not frozen['from']['isUnsaved'] and frozen['from'].get('versionId'):
        plan.version_lock(frozen['from']['versionId'])
    return CheckExec(project, eid).describe(is_detailed=True)


def exec_put(project, frozen: dict, name: str, partition: str, extra: Optional[dict] = None) -> str:
    """An execution made of a plan as frozen, in a partition: its item (saying where its plan came from,
    and what else extra says: derivedFrom), the plan as frozen beside it, its run folder with its journal
    begun. Answers its id. Whatever made the frozen plan (a plan frozen now: exec_create; another
    execution's narrowed: dmt/check/check_derive.py), the execution is the same"""
    eid = id_new()
    data = {'name': name, 'from': frozen['from'], **(extra or {}), 'hash': frozen['hash'], 'note': '', 'timeCreated': time_now()}
    project.workspace.put(KIND_EXEC, eid, data, partition=partition, name=name, path_list=[exec_path(eid)], note='made')
    project.workspace.put(KIND_FROZEN, key_frozen(eid), frozen, partition=partition, lang='json', name=f'{name}: the plan as frozen', path_list=[exec_path(eid, 'frozen')], note='frozen')
    # its run data beside the folder it lies in: the plan's, or your data for a plan kept in a file
    folder = project.run_dir(project.workspace.folder_of(eid), eid)
    os.makedirs(folder, exist_ok=True)
    journal = Journal(os.path.join(folder, 'journal.jsonl'))
    journal.open_for_append()
    journal.append({'type': 'instance-create', 'time': time_now(), 'from': data['from'], **({'derivedFrom': data['derivedFrom']} if data.get('derivedFrom') else {})})
    journal.close()
    return eid


def exec_update(project, eid: str, patch: dict) -> dict:
    one = CheckExec(project, eid)
    for key in ('name', 'note'):
        if patch.get(key) is not None:
            one.data[key] = str(patch[key])
    if not str(one.data.get('name') or '').strip():
        raise invalid('a check execution has a name')
    project.workspace.put(KIND_EXEC, eid, one.data, name=one.data['name'], path_list=[exec_path(eid)], note='named')
    return CheckExec(project, eid).describe()


def exec_remove(project, eid: str) -> None:
    one = CheckExec(project, eid)
    if one.state_of()['state'] == STATE_ONGOING:
        raise conflict('a check execution going is paused first')
    project.workspace.remove_prefix(eid + '.')
    project.workspace.remove(eid)
    shutil.rmtree(one.dir, ignore_errors=True)
