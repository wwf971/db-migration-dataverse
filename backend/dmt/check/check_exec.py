"""The check execution (doc/chk_impl.md#the-execution): a check plan run, as it was when the execution
was made. Its items (in the partition of its plan) say what it is; its run folder what happened:

    {id}           check-exec          { name, plan: { key, name, hash }, note }
    {id}.frozen    check-plan-frozen   the plan as frozen: its parameters, every action compiled (its spec)
    {id}.report    check-report        its report: the receipt of every action. There once it is complete

    run/{partition}/{id}/    journal.jsonl, run.lock, control.json, run.log   the engine's (dmt/run)
                             prepare/{action}.json   what was decided when the table was about to be
                                                     checked: its batches (ranges of ids)
                             key/{action}.json       for rows found by a key, the keys of the target
                             outcome/{action}/{batch}.jsonl   the outcome of every row of a batch

It is run by the engine of the migration executions (dmt/run/engine.py), so its state is the replay
of its journal: before, ongoing, paused (why), complete. A run killed at any instant goes on from
where it was: a batch is done whole or done again, and reads only.

    step connect.{param}     the database of a parameter answers, as whom
    step prepare.{action}    the batches of the action cut (and the keys of the target read)
    step batch.{action}      one task per batch: the rows of its range judged, their outcomes written

Start reading at CheckExec.run and at the three handlers under it.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional

import yaml

from dmt.check.check_action import (ACTION_KIND_BY_ID, COUNT_KEY_LIST, OUTCOME_LIST, OUTCOME_PROBLEM_LIST, count_add, count_empty, receipt_build)
from dmt.check.check_plan import ROOT_PATH, CheckPlan, plan_freeze
from dmt.core.error import conflict, invalid, not_found
from dmt.core.resource import folder_describe
from dmt.driver.base import DriverError
from dmt.run.engine import Engine, StepHandler, TaskContext, TaskFatal
from dmt.run.instance import (RUN_LOG_FILE, STATUS_COMPLETED, STATUS_CREATED, STATUS_FAILED, STATUS_INTERRUPTED, STATUS_RUNNING, Instance)
from dmt.util.fileio import Journal, hash_data, json_read, json_write_atomic, jsonl_iter, jsonl_write_atomic, text_write_atomic
from dmt.util.ids import id_new, name_default, slug_from, time_now, time_stamp
from dmt.util.process import detached_kwargs

KIND_EXEC = 'check-exec'
KIND_FROZEN = 'check-plan-frozen'
KIND_REPORT = 'check-report'
REPORT_FORMAT = 'dmt.check-report/1'
EXPORT_FORMAT_LIST = ['json', 'yaml']
# a text of a report larger than this is written to its file and not answered with it
EXPORT_TEXT_MAX = 4_000_000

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

def _driver_of(ctx, param_id: str):
    run = ctx.run if isinstance(ctx, TaskContext) else ctx
    return run.shared['driverByParam'][param_id]


def _spec_of(ctx, step: dict) -> dict:
    run = ctx.run if isinstance(ctx, TaskContext) else ctx
    return run.shared['specById'][step['param']['action']]


def prepare_file(folder: str, action_id: str) -> str:
    return os.path.join(folder, 'prepare', f'{action_id}.json')


def key_file(folder: str, action_id: str) -> str:
    return os.path.join(folder, 'key', f'{action_id}.json')


def outcome_file(folder: str, action_id: str, index: Any) -> str:
    return os.path.join(folder, 'outcome', action_id, f'{index}.jsonl')


class OneTaskHandler(StepHandler):
    def task_list(self, step, ctx):
        return [{'id': 'run'}]

    def step_finish(self, step, ctx, result_by_task):
        return dict(next(iter(result_by_task.values()), None) or {})


class ConnectHandler(OneTaskHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        param = step['param']['param']
        try:
            who = _driver_of(ctx, param).who_am_i()
        except DriverError as error:
            raise TaskFatal(f'the database of the parameter {param} does not answer: {error.message}')
        return {'param': param, 'user': str(who.get('userId') or who.get('UserId') or ''), 'version': who.get('version')}


class PrepareHandler(OneTaskHandler):
    """what is decided when a table is about to be checked: its batches, the keys of the target"""

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        spec = _spec_of(ctx, step)
        folder = ctx.run.dir
        env = {'source': _driver_of(ctx, spec['source']['param']), 'target': _driver_of(ctx, spec['target']['param']), 'cancel_check': ctx.cancel_check}
        prepared = ACTION_KIND_BY_ID[spec['kind']].prepare(spec, env)
        key_index = prepared.pop('keyIndex', None)
        if key_index is not None:
            json_write_atomic(key_file(folder, spec['id']), key_index)
            prepared['keyIndex'] = {key: key_index.get(key) for key in ('rowCount', 'emptyCount', 'duplicateCount')}
        prepared['time'] = time_now()
        json_write_atomic(prepare_file(folder, spec['id']), prepared)
        return {'rowCount': prepared.get('rowCount'), 'batchCount': len(prepared['batchList']), **({'keyIndex': prepared['keyIndex']} if key_index is not None else {})}


class BatchHandler(StepHandler):
    """the batches of an action, a task each, as they were cut by its prepare step"""

    def task_list(self, step, ctx):
        prepared = json_read(prepare_file(ctx.dir, step['param']['action']), None) or {}
        return [{'id': str(batch['index']), **batch} for batch in prepared.get('batchList') or []]

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        spec = _spec_of(ctx, step)
        folder = ctx.run.dir
        prepared = {}
        if (spec.get('identify') or {}).get('by') == 'key':
            prepared = {'keyIndex': ctx.run.shared_get(f'keyIndex:{spec["id"]}', lambda: json_read(key_file(folder, spec['id']), {}) or {})}
        env = {'source': _driver_of(ctx, spec['source']['param']), 'target': _driver_of(ctx, spec['target']['param']), 'pageSize': ctx.run.shared['option'].get('pageSize'),
               'cancel_check': ctx.cancel_check, 'prepared': prepared}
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


def step_list_of(frozen: dict) -> List[dict]:
    """the steps of a frozen plan: a connect per database parameter an action names, then a prepare
    and its batches per action"""
    param_used = list(dict.fromkeys(spec[side]['param'] for spec in frozen['actionList'] for side in ('source', 'target')))
    out = [{'id': f'connect.{param}', 'kind': 'check-connect', 'dependsOn': [], 'param': {'param': param}} for param in param_used]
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
        if not frozen:
            raise not_found(f'the check execution {self.id} lost the plan it froze')
        if hash_data({key: value for key, value in frozen.items() if key not in ('time', 'hash')}) != (self.data.get('plan') or {}).get('hash'):
            raise conflict(f'the plan the execution {self.id} froze changed since: an execution never runs another plan')
        return frozen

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
            state = 'preparing' if prepare['status'] == 'running' and is_ongoing else 'pending'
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

    def describe(self, is_detailed: bool = False) -> dict:
        st = self.state()
        state = self.state_of(st)
        is_ongoing = state['state'] == STATE_ONGOING
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'note': self.data.get('note') or '', 'plan': self.data.get('plan') or {}, **folder_describe(self.partition),
               'timeCreated': self.data.get('timeCreated'), **state, 'runCount': len(st.run_list),
               'hasReport': self.project.workspace.has(key_report(self.id))}
        try:
            frozen = self.frozen()
        except Exception as error:
            return {**out, 'problem': str(getattr(error, 'message', error)), 'count': count_empty(), 'progress': {'actionDone': 0, 'actionTotal': 0, 'batchDone': 0, 'batchTotal': 0}, 'actionList': []}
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
        out['connectList'] = [{'param': step_id[len('connect.'):], 'status': step['status'], 'error': step.get('error'), **(((st.task_by_key.get(f'{step_id}\trun') or {}).get('result')) or {})}
                              for step_id, step in st.step_by_id.items() if step_id.startswith('connect.')]
        out['runList'] = st.run_list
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
        from dmt.driver.registry import driver_of_connection, driver_of_pool
        self._check_runnable()
        frozen = self.frozen()
        param_used = {spec[side]['param'] for spec in frozen['actionList'] for side in ('source', 'target')}
        driver_by_param, close_list = {}, []
        for param in frozen['paramList']:
            if param['id'] not in param_used:
                continue
            driver_by_param[param['id']] = driver_of_pool(self.project, param['pool']) if param.get('pool') else driver_of_connection(self.project, param['connection'])
            close_list.append(driver_by_param[param['id']].close)
        option = frozen.get('option') or {}
        engine = Engine(self.instance, step_list_of(frozen), HANDLER_BY_KIND,
                        option={'maxConcurrency': option.get('maxConcurrency') or 4, 'taskRetryMax': option.get('retryMax') or 3},
                        shared={'specById': {spec['id']: spec for spec in frozen['actionList']}, 'driverByParam': driver_by_param, 'driverBySide': driver_by_param, 'option': option,
                                'closeList': close_list},
                        on_event=on_event)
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

    def outcome_list(self, action: str, outcome: Optional[str] = None, batch: Optional[int] = None, limit: int = 500, offset: int = 0) -> dict:
        """the outcomes of the rows of an action: of one outcome, of one batch"""
        spec = self._spec(action)
        prepared = json_read(prepare_file(self.dir, spec['id']), None) or {}
        out, total = [], 0
        for one in prepared.get('batchList') or []:
            if batch is not None and one['index'] != int(batch):
                continue
            for row in jsonl_iter(outcome_file(self.dir, spec['id'], one['index'])):
                if outcome and row.get('outcome') != outcome:
                    continue
                total += 1
                if total > offset and len(out) < limit:
                    out.append({**row, 'batch': one['index']})
        return {'outcomeList': out, 'total': total, 'offset': offset}

    def report_build(self) -> dict:
        """The report (doc/chk_impl.md#the-report): the receipt of every action, and their counts
        summed. Built from what the runs left, at any moment: of an execution not complete, it says so"""
        st = self.state()
        state = self.state_of(st)
        frozen = self.frozen()
        receipt_list = [self.receipt(spec['id'], st) for spec in frozen['actionList']]
        count = count_empty()
        for receipt in receipt_list:
            if receipt['kind'] == 'row-compare':
                count_add(count, receipt['count'])
        time_list = [one.get('timeStart') for one in st.run_list if one.get('timeStart')]
        return {'format': REPORT_FORMAT, 'exec': {'key': self.id, 'name': self.data.get('name') or self.id}, 'plan': {**(frozen.get('plan') or {}), 'hash': frozen.get('hash')},
                'time': time_now(), 'timeStart': min(time_list) if time_list else None, 'timeEnd': st.run_list[-1].get('timeEnd') if st.run_list else None,
                'state': state['state'], 'isComplete': state['state'] == STATE_COMPLETE,
                'isClean': state['state'] == STATE_COMPLETE and all(receipt['isClean'] for receipt in receipt_list),
                'actionCount': len(receipt_list), 'actionCleanCount': sum(1 for receipt in receipt_list if receipt['isClean']),
                'batchCount': sum(len(receipt['batchList']) for receipt in receipt_list), 'count': count, 'option': frozen.get('option') or {},
                'paramList': [{key: one.get(key) for key in ('id', 'type', 'database', 'schema', 'name', 'throughName', 'connection', 'pool', 'reading', 'versionByKey') if one.get(key) is not None}
                              for one in frozen.get('paramList') or []],
                'actionList': receipt_list}

    def report_write(self) -> dict:
        report = self.report_build()
        self.project.workspace.put(KIND_REPORT, key_report(self.id), report, partition=self.partition, lang='json', name=f'{self.data.get("name") or self.id}: report',
                                   path_list=[exec_path(self.id, 'report')], note='complete')
        return report

    def report(self) -> dict:
        """the report: the item written when it completed, else as it is now (isLive)"""
        found = self.project.workspace.data(key_report(self.id))
        if found:
            return {**found, 'isLive': False, 'versionId': self.project.workspace.version_head(key_report(self.id))}
        return {**self.report_build(), 'isLive': True}

    def export(self, export_format: str = 'json') -> dict:
        """the report as a file of the workspace (export/check-report/): json or yaml"""
        if export_format not in EXPORT_FORMAT_LIST:
            raise invalid(f'a report is exported as one of {EXPORT_FORMAT_LIST}')
        report = {key: value for key, value in self.report().items() if key not in ('isLive', 'versionId')}
        text = (json.dumps(report, ensure_ascii=False, indent=1) + '\n') if export_format == 'json' else yaml.safe_dump(report, allow_unicode=True, sort_keys=False, default_flow_style=False, width=160)
        name = f'check-report-{slug_from(self.data.get("name") or self.id, "report")}-{time_stamp()}.{export_format}'
        file = self.project.path('export', 'check-report', name)
        os.makedirs(os.path.dirname(file), exist_ok=True)
        text_write_atomic(file, text)
        size = os.path.getsize(file)
        return {'file': file, 'fileName': name, 'dir': os.path.relpath(os.path.dirname(file), self.project.root), 'format': export_format, 'size': size,
                'isComplete': report.get('isComplete'), **({'text': text} if size <= EXPORT_TEXT_MAX else {})}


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
    """an execution of a plan as it is now: the plan resolved and frozen into it (refused while the
    plan has an error)"""
    plan = CheckPlan(project, plan_id)
    frozen = plan_freeze(project, plan_id)
    eid = id_new()
    name = (name or '').strip() or name_default('Check execution', [one.get('name') for one in exec_list(project)])
    data = {'name': name, 'plan': {'key': plan_id, 'name': plan.data.get('name') or plan_id, 'hash': frozen['hash']}, 'note': '', 'timeCreated': time_now()}
    project.workspace.put(KIND_EXEC, eid, data, partition=plan.partition, name=name, path_list=[exec_path(eid)], note='made')
    project.workspace.put(KIND_FROZEN, key_frozen(eid), frozen, partition=plan.partition, lang='json', name=f'{name}: the plan as frozen', path_list=[exec_path(eid, 'frozen')], note='frozen')
    folder = project.run_dir(plan.partition, eid)
    os.makedirs(folder, exist_ok=True)
    journal = Journal(os.path.join(folder, 'journal.jsonl'))
    journal.open_for_append()
    journal.append({'type': 'instance-create', 'time': time_now(), 'plan': data['plan']})
    journal.close()
    return CheckExec(project, eid).describe(is_detailed=True)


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


def exec_list_of_plan(project, plan_id: str) -> List[dict]:
    return [one for one in exec_list(project) if (one.get('plan') or {}).get('key') == plan_id]
