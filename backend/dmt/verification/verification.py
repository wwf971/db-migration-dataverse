"""Verifications of an execution (doc/dmt_impl_verification.md): checking what an execution did, from
what it wrote down and from the target read back. A verification is an instance of its own, in the
folder of its execution, run by the same engine, so it is paused, resumed and survives a crash alike.

    execution/{id}/verification/{vid}--{name}/
      verification.yaml   { id, name, execution, option: { sampleRate }, timeCreated }
      journal.jsonl
      result/{step}/      one file per batch: each row compared
      report.yaml         the report, in the shape of the item report-verify of the migration schema

Its steps are derived from the locked plan of the execution, by parsing what the execution journaled:

    verify-set.{pair}     every row read from the source has a result: loaded, or a dead letter;
                          a table found by columns: every row has a counterpart in the id map
    verify-value.{pair}   one task per batch: each loaded row (a sample, sampleRate) read back from the
                          target by how its table finds rows (the same id, the id map, both ids of an
                          intersect row) and every column compared with the value the plan computes
                          again from the source row (dmt/execution/rowop.py)
"""
from __future__ import annotations

import datetime
import os
import random
from typing import Any, Dict, List, Optional

from dmt.core.error import conflict, invalid, not_found
from dmt.driver.registry import driver_of_database
from dmt.execution.execution import Execution, task_brief_list
from dmt.execution.rowop import Resolver, batch_row_iter, column_value, idmap_file, result_file, result_row_list
from dmt.plan.derive import plan_table
from dmt.plan.transform import RowError
from dmt.run.engine import Engine, StepHandler, TaskContext
from dmt.run.instance import STATUS_COMPLETED, STATUS_RUNNING, Instance
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET
from dmt.util.process import detached_kwargs
from dmt.util.fileio import Journal, json_read, jsonl_iter, jsonl_write_atomic, yaml_read, yaml_write_atomic
from dmt.util.ids import id_new, slug_from, time_now

VERIFICATION_FOLDER = 'verification'
READ_COLUMN = {'overriddencreatedon': 'createdon'}


def _done_task_list(execution: Execution, step_id: str) -> List[dict]:
    return [task for task in execution.state().task_list_of(step_id) if task['status'] == 'done']


class VerifySetHandler(StepHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        execution: Execution = ctx.run.shared['execution']
        plan = ctx.run.shared['plan']
        table = plan_table(plan, step['table'])
        extracted = {}
        for extract_task in _done_task_list(execution, table['extractStep']):
            for batch in (extract_task['result'] or {}).get('batchList') or []:
                for row in batch_row_iter(execution.dir, table['extractStep'], batch['name']):
                    extracted[str(row[table['source']['primaryId']]).lower()] = batch['name']
        exception = []
        loaded = dlq = 0
        if table['write'] != 'none':
            seen = set()
            for load_task in _done_task_list(execution, table['loadStep']):
                for row in result_row_list(execution.dir, table['loadStep'], load_task['taskId']):
                    source_id = str(row.get('sourceId')).lower()
                    seen.add(source_id)
                    if row['ok']:
                        loaded += 1
                    else:
                        dlq += 1
                        exception.append({'key': source_id, 'check': 'set', 'reason': f'dead letter: {row.get("error")}', 'batch': load_task['taskId']})
            for source_id, batch in extracted.items():
                if source_id not in seen:
                    exception.append({'key': source_id, 'check': 'set', 'reason': 'read from the source, but no result of the load', 'batch': batch})
        mapped = missing = 0
        if table['match'] == 'key':
            data = json_read(idmap_file(execution.dir, table['key']), {}) or {}
            mapped = len(data.get('map') or {})
            for one in data.get('missing') or []:
                missing += 1
                exception.append({'key': one.get('sourceId'), 'check': 'idmap', 'reason': one.get('reason') or 'no counterpart'})
            for one in data.get('duplicate') or []:
                exception.append({'key': one.get('id'), 'check': 'idmap', 'reason': f'the key {one.get("key")} is held by more than one row of the target'})
        jsonl_write_atomic(ctx.path('result', step['id'], 'all.jsonl'), exception)
        return {'total': len(extracted), 'loaded': loaded, 'dlq': dlq, 'mapped': mapped, 'missing': missing, 'exception': len(exception)}

    def step_finish(self, step, ctx, result_by_task):
        return dict(next(iter(result_by_task.values()), {}))


def _equal(expected: Any, actual: Any, kind: Optional[str]) -> bool:
    if expected is None or expected == '':
        return actual is None or actual == ''
    if kind == 'DateTime' and isinstance(expected, str) and isinstance(actual, str):
        try:
            a = datetime.datetime.fromisoformat(expected.replace('Z', '+00:00'))
            b = datetime.datetime.fromisoformat(actual.replace('Z', '+00:00'))
            if a.tzinfo is None or b.tzinfo is None:
                return a.replace(tzinfo=None) == b.replace(tzinfo=None)
            return a == b
        except ValueError:
            return expected == actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)) and not isinstance(expected, bool):
        return abs(float(expected) - float(actual)) < 1e-9
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.lower() == actual.lower() if kind in ({'Uniqueidentifier'} | LOOKUP_TYPE_SET) else expected == actual
    return expected == actual


class VerifyValueHandler(StepHandler):
    def task_list(self, step, ctx):
        execution: Execution = ctx.shared['execution']
        table = plan_table(ctx.shared['plan'], step['table'])
        return [{'id': task['taskId']} for task in _done_task_list(execution, table['loadStep'])]

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        execution: Execution = ctx.run.shared['execution']
        plan = ctx.run.shared['plan']
        table = plan_table(plan, step['table'])
        driver = ctx.run.shared['driverBySide']['target']
        resolver = ctx.run.shared_get('resolver', lambda: Resolver(execution.dir))
        rate = float(ctx.run.shared['option'].get('sampleRate', 1.0))
        rng = random.Random(f'{step["id"]}/{task["id"]}')
        target_by_source = {str(one['sourceId']).lower(): one.get('targetId') for one in result_row_list(execution.dir, table['loadStep'], task['id']) if one['ok']}
        column_list = [column for column in table['columnList'] if column['target'] != table['target']['primaryId']]
        read_list = [{'logical': READ_COLUMN.get(column['target'], column['target']), 'isLookup': column['type'] in LOOKUP_TYPE_SET} for column in column_list]
        out = []
        todo = []
        for row in batch_row_iter(execution.dir, table['extractStep'], task['id']):
            source_id = str(row.get(table['source']['primaryId'])).lower()
            target_id = target_by_source.get(source_id)
            if not target_id or (rate < 1.0 and rng.random() >= rate):
                continue
            todo.append((row, source_id, str(target_id).lower()))
        ctx.cancel_check()
        found_by_id = {} if table['match'] == 'pair' else driver.row_get_many(table['target'], [one[2] for one in todo], read_list)
        for row, source_id, target_id in todo:
            if table['match'] == 'pair':
                out.append(self._pair_check(driver, table, row, resolver, source_id))
                continue
            found = found_by_id.get(target_id)
            if not found:
                out.append({'key': source_id, 'targetId': target_id, 'ok': False, 'reason': 'loaded, but not found in the target'})
                continue
            diff = []
            for column, read in zip(column_list, read_list):
                try:
                    expected = column_value(column, row)
                    if column.get('lookup'):
                        expected = resolver.lookup(column, expected)
                except RowError as error:
                    expected = f'(refused: {error})'
                actual = found.get(read['logical'])
                if not _equal(expected, actual, column.get('type')):
                    diff.append({'column': column['target'], 'source': row.get(column.get('source')) if column.get('source') else None,
                                 'expected': expected, 'actual': actual})
            out.append({'key': source_id, 'targetId': target_id, 'ok': not diff, 'diff': diff} if diff else {'key': source_id, 'targetId': target_id, 'ok': True})
        jsonl_write_atomic(ctx.path('result', step['id'], f'{task["id"]}.jsonl'), out)
        matched = sum(1 for one in out if one['ok'])
        return {'batch': task['id'], 'checked': len(out), 'matched': matched, 'exception': len(out) - matched}

    @staticmethod
    def _pair_check(driver, table, row, resolver, source_id) -> dict:
        rel = table['relationship']
        id_by_column = {column['target']: resolver.lookup(column, column_value(column, row)) for column in table['columnList'] if column.get('lookup')}
        where = {rel['column1']: id_by_column.get(rel['column1']), rel['column2']: id_by_column.get(rel['column2'])}
        found = driver.row_find(table['target'], where, [{'logical': name} for name in where])
        if not found:
            return {'key': source_id, 'ok': False, 'reason': f'no row of {table["target"]["logical"]} holds both ids {where}'}
        return {'key': source_id, 'ok': True, 'targetId': found[0].get(table['target']['primaryId'])}

    def step_finish(self, step, ctx, result_by_task):
        return {key: sum(result.get(key, 0) for result in result_by_task.values()) for key in ('checked', 'matched', 'exception')}


HANDLER_BY_KIND = {'verify-set': VerifySetHandler(), 'verify-value': VerifyValueHandler()}


def verification_step_list(plan: dict) -> List[dict]:
    out = []
    for table in plan['tableList']:
        out.append({'id': f'verify-set.{table["pair"]}', 'kind': 'verify-set', 'phase': 'set', 'table': table['key'], 'dependsOn': []})
    for table in plan['tableList']:
        if table['write'] != 'none':
            out.append({'id': f'verify-value.{table["pair"]}', 'kind': 'verify-value', 'phase': 'value', 'table': table['key'], 'dependsOn': []})
    return out


class Verification:
    def __init__(self, execution: Execution, verification_id: str):
        self.execution = execution
        root = os.path.join(execution.dir, VERIFICATION_FOLDER)
        folder = None
        if os.path.isdir(root):
            for name in os.listdir(root):
                if name == verification_id or name.startswith(f'{verification_id}--'):
                    folder = os.path.join(root, name)
        if not folder:
            raise not_found(f'the execution {execution.id} has no verification {verification_id}')
        self.dir = folder
        self.meta = yaml_read(os.path.join(folder, 'verification.yaml'), {}) or {}
        self.id = self.meta.get('id') or verification_id
        self.instance = Instance(folder)

    def step_list(self) -> List[dict]:
        return verification_step_list(self.execution.plan())

    def describe(self, is_detailed: bool = False) -> dict:
        state = self.instance.state()
        out = {'id': self.id, 'name': self.meta.get('name'), 'execution': self.execution.id, 'dir': self.dir,
               'option': self.meta.get('option') or {}, 'timeCreated': self.meta.get('timeCreated'), 'status': state.status,
               'runLast': state.run_list[-1] if state.run_list else None}
        step_list = self.step_list()
        out['progress'] = {'stepDone': sum(1 for step in step_list if state.step(step['id'])['status'] == 'done'), 'stepTotal': len(step_list)}
        if is_detailed:
            out['stepList'] = [{'id': step['id'], 'kind': step['kind'], 'phase': step['phase'], 'status': state.step(step['id'])['status'],
                                'taskTotal': len(state.step(step['id'])['taskIdList']), 'taskDone': state.step(step['id'])['taskDone'],
                                'stat': state.step(step['id']).get('stat') or {}, 'error': state.step(step['id']).get('error'),
                                'taskList': task_brief_list(state, step['id'])} for step in step_list]
        return out

    def run(self, scope: Optional[dict] = None, on_event=None, signal_handler=None) -> dict:
        state = self.instance.state()
        if state.status == STATUS_RUNNING:
            raise conflict(f'the verification {self.id} runs already')
        if state.status == STATUS_COMPLETED:
            raise conflict(f'the verification {self.id} is completed')
        plan = self.execution.plan()
        project = self.execution.project
        driver = driver_of_database(project, plan['target']['database'])
        option = {'maxConcurrency': plan['option'].get('maxConcurrency'), 'taskRetryMax': plan['option'].get('taskRetryMax')}
        engine = Engine(self.instance, self.step_list(), HANDLER_BY_KIND, option=option, scope=scope or {},
                        shared={'plan': plan, 'execution': self.execution, 'driverBySide': {'target': driver},
                                'option': {**plan['option'], **(self.meta.get('option') or {})}, 'closeList': [driver.close]},
                        on_event=on_event)
        if signal_handler:
            signal_handler(engine)
        result = engine.run()
        if self.instance.state().status == STATUS_COMPLETED:
            yaml_write_atomic(os.path.join(self.dir, 'report.yaml'), self.report(), header='The verification report, written when it completed.')
        return result

    def run_detached(self, scope: Optional[dict] = None) -> dict:
        import subprocess
        import sys
        from dmt.run.instance import RUN_LOG_FILE
        argv = [sys.executable, '-m', 'dmt', '--project', self.execution.project.root, 'verification', 'run', self.execution.id, self.id]
        env = dict(os.environ)
        backend = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        env['PYTHONPATH'] = backend + os.pathsep + env.get('PYTHONPATH', '')
        env.setdefault('PYTHONUTF8', '1')
        log = open(os.path.join(self.dir, RUN_LOG_FILE), 'a', encoding='utf-8')
        process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=self.execution.project.root,
                                   env=env, **detached_kwargs())
        log.close()
        return {'pid': process.pid, 'isDetached': True}

    def report(self) -> dict:
        """in the shape of the item report-verify (stat, checkList, exceptionList)"""
        state = self.instance.state()
        plan = self.execution.plan()
        check_list, exception_list = [], []
        total = matched = 0
        for step in self.step_list():
            stat = state.step(step['id']).get('stat') or {}
            table = plan_table(plan, step['table'])
            if step['kind'] == 'verify-set':
                set_exception = list(jsonl_iter(os.path.join(self.dir, 'result', step['id'], 'all.jsonl')))
                text = f'{stat.get("loaded", 0)} loaded, {stat.get("dlq", 0)} dead letters of {stat.get("total", 0)} read' if table['write'] != 'none' \
                    else f'{stat.get("mapped", 0)} of {stat.get("total", 0)} found in the target'
                check_list.append({'check': 'set', 'table': table['label'], 'target': table['target']['logical'], 'result': text,
                                   'isException': bool(set_exception)})
                exception_list.extend({**one, 'table': table['label']} for one in set_exception[:200])
            else:
                total += int(stat.get('checked', 0))
                matched += int(stat.get('matched', 0))
                check_list.append({'check': 'value', 'table': table['label'], 'target': table['target']['logical'],
                                   'result': f'{stat.get("matched", 0)} / {stat.get("checked", 0)} match', 'isException': bool(stat.get('exception'))})
                folder = os.path.join(self.dir, 'result', step['id'])
                if os.path.isdir(folder):
                    for name in sorted(os.listdir(folder)):
                        for row in jsonl_iter(os.path.join(folder, name)):
                            if not row['ok'] and len(exception_list) < 500:
                                reason = row.get('reason') or '; '.join(f'{d["column"]}: {d["expected"]!r} expected, {d["actual"]!r} found' for d in row.get('diff') or [])
                                exception_list.append({'key': row['key'], 'check': 'value', 'table': table['label'], 'reason': reason})
        return {'verification': self.id, 'execution': self.execution.id, 'status': state.status, 'time': time_now(),
                'stat': {'total': total, 'matched': matched, 'exception': len(exception_list)},
                'checkList': check_list, 'exceptionList': exception_list}


def verification_list(execution: Execution) -> List[dict]:
    root = os.path.join(execution.dir, VERIFICATION_FOLDER)
    if not os.path.isdir(root):
        return []
    out = []
    for name in sorted(os.listdir(root), reverse=True):
        if os.path.isfile(os.path.join(root, name, 'verification.yaml')):
            out.append(Verification(execution, name.split('--')[0]).describe())
    return out


def verification_create(execution: Execution, name: str = '', option: Optional[dict] = None) -> dict:
    status = execution.state().status
    if status == STATUS_RUNNING:
        raise conflict(f'the execution {execution.id} is running: verify it once it paused or completed')
    option = dict(option or {})
    for key in option:
        if key not in ('sampleRate',):
            raise invalid(f'a verification has no option {key}: sampleRate')
    if 'sampleRate' in option and not 0 < float(option['sampleRate']) <= 1:
        raise invalid('sampleRate is above 0 and at most 1')
    verification_id = id_new()
    name = name or f'verification of {execution.meta.get("name")}'
    folder = os.path.join(execution.dir, VERIFICATION_FOLDER, f'{verification_id}--{slug_from(name, "verification")}')
    os.makedirs(folder)
    meta = {'id': verification_id, 'name': name, 'execution': execution.id, 'executionStatus': status, 'option': option, 'timeCreated': time_now()}
    yaml_write_atomic(os.path.join(folder, 'verification.yaml'), meta, header='A verification of an execution (doc/dmt_impl_verification.md).')
    journal = Journal(os.path.join(folder, 'journal.jsonl'))
    journal.open_for_append()
    journal.append({'type': 'instance-create', 'kind': 'verification', 'time': time_now(), 'execution': execution.id})
    journal.close()
    return Verification(execution, verification_id).describe()
