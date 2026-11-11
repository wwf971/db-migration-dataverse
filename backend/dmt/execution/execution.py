"""Executions of a plan (doc/dmt_impl_execution.md): one folder each, its plan a locked copy.

    execution/{id}--{name}/
      execution.yaml     { id, name, plan: { id, hash, name }, option, timeCreated }
      plan.yaml          the plan as it was when the execution was made: read-only, its hash checked
                         at every run, so what an execution does never changes under it
      journal.jsonl      every event (dmt/run/instance.py); the state is its replay
      data/{step}/       the rows read from the source, a file per batch
      result/{step}/     what became of each row, a file per batch
      idmap/             source id -> target id of the tables found by columns
      dlq/{step}.jsonl   the dead letters of a step: refused rows with the reason
      report.yaml        the run report, written when it completes (and computed on demand)
      verification/      its verifications (dmt/verification)

A run is a process: started in a terminal (the tool's cli) it runs in the foreground; started from the
ui or the api it is a process of its own (detached), so closing the ui does not stop it. Either way
any client pauses or stops it through the control file, and anything resumes it.
"""
from __future__ import annotations

import os
import stat
import subprocess
import sys
from typing import List, Optional

from dmt.core.error import conflict, invalid, not_found, refused
from dmt.core.project import FOLDER_EXECUTION, Project
from dmt.execution.rowop import DLQ_FOLDER
from dmt.plan.derive import plan_step_list
from dmt.plan.store import plan_get
from dmt.run.instance import (RUN_LOG_FILE, STATUS_COMPLETED, STATUS_CREATED, STATUS_INTERRUPTED, STATUS_PAUSED,
                              STATUS_RUNNING, Instance)
import yaml

from dmt.util.process import detached_kwargs
from dmt.util.fileio import Journal, hash_data, hash_text, jsonl_iter, text_read, yaml_read, yaml_write_atomic
from dmt.util.ids import id_new, slug_from, time_now

EXECUTION_HEADER = 'An execution of a plan (doc/dmt_impl_execution.md). plan.yaml beside it is its locked copy of the plan.'
PLAN_KEY_UNHASHED = ('id', 'name', 'note', 'timeCreated', 'hash')


# what an execution may say of how it runs; the rest is its plan's
EXECUTION_OPTION_LIST = ('maxConcurrency', 'taskRetryMax', 'breakpointList')


def plan_hash_of(plan: dict) -> str:
    return hash_data({key: value for key, value in plan.items() if key not in PLAN_KEY_UNHASHED})


def execution_root(project: Project) -> str:
    return project.path(FOLDER_EXECUTION)


def execution_dir_of(project: Project, execution_id: str) -> str:
    root = execution_root(project)
    if os.path.isdir(root):
        for name in os.listdir(root):
            if name == execution_id or name.startswith(f'{execution_id}--'):
                return os.path.join(root, name)
    raise not_found(f'no execution {execution_id}')


class Execution:
    def __init__(self, project: Project, execution_id: str):
        self.project = project
        self.dir = execution_dir_of(project, execution_id)
        self.meta = yaml_read(os.path.join(self.dir, 'execution.yaml'), {}) or {}
        self.id = self.meta.get('id') or execution_id
        self.instance = Instance(self.dir)

    @property
    def plan_file(self) -> str:
        return os.path.join(self.dir, 'plan.yaml')

    def plan(self) -> dict:
        """the locked plan; refused when it is not what the execution was made with"""
        text = text_read(self.plan_file)
        expect = (self.meta.get('plan') or {}).get('hash')
        file_hash = (self.meta.get('plan') or {}).get('fileHash')
        plan = yaml.safe_load(text) or {}
        if plan_hash_of(plan) != expect or (file_hash and hash_text(text) != file_hash):
            raise refused(f'the plan of the execution {self.id} changed since it was made (its hash is not {expect}): an execution never runs another plan')
        return plan

    def step_list(self) -> List[dict]:
        return plan_step_list(self.plan())

    def state(self):
        return self.instance.state()

    def describe(self, is_detailed: bool = False) -> dict:
        state = self.state()
        plan_meta = self.meta.get('plan') or {}
        out = {'id': self.id, 'name': self.meta.get('name'), 'dir': self.dir, 'plan': plan_meta, 'option': self.meta.get('option') or {},
               'poolBySide': self.meta.get('poolBySide') or {},
               'timeCreated': self.meta.get('timeCreated'), 'status': state.status, 'runCount': len(state.run_list),
               'runLast': state.run_list[-1] if state.run_list else None}
        try:
            step_list = self.step_list()
        except Exception as error:
            out['problem'] = str(error)
            return out
        done = sum(1 for step in step_list if state.step(step['id'])['status'] == 'done')
        out['progress'] = {'stepDone': done, 'stepTotal': len(step_list)}
        if is_detailed:
            phase_list = []
            for step in step_list:
                one = state.step(step['id'])
                task_total = len(one['taskIdList'])
                running = sum(1 for task in state.task_list_of(step['id']) if task['status'] == 'running')
                entry = {'id': step['id'], 'kind': step['kind'], 'phase': step['phase'], 'dependsOn': step.get('dependsOn') or [],
                         'status': one['status'], 'taskTotal': task_total, 'taskDone': one['taskDone'], 'taskRunning': running,
                         'stat': one.get('stat') or {}, 'error': one.get('error'), 'rowDone': self._row_done(state, step),
                         'taskList': task_brief_list(state, step['id'])}
                if not phase_list or phase_list[-1]['id'] != step['phase']:
                    phase_list.append({'id': step['phase'], 'stepList': []})
                phase_list[-1]['stepList'].append(entry)
            out['phaseList'] = phase_list
            out['parallel'] = self.parallel()
            out['runList'] = state.run_list
        return out

    def parallel(self) -> dict:
        """how the execution works side by side, as it would run now: per side the database and what it
        is reached through (a pool with its connections and workers, else the one connection of the
        database), and how many tasks run at once (what it says, else the workers of its pools, else
        the plan's)"""
        from dmt.core.resource import DatabaseStore, PoolStore
        plan = self.plan()
        pool_by_side = self.meta.get('poolBySide') or {}
        side_by = {}
        worker_count = 0
        for side in ('source', 'target'):
            entry = {'database': plan[side]['database'], 'pool': None, 'connectionCount': 1, 'workerCount': 0}
            try:
                if pool_by_side.get(side):
                    pool = PoolStore(self.project).get(pool_by_side[side])
                    entry.update({'pool': pool['id'], 'poolName': pool['name'], 'connectionCount': len(pool['connectionList']), 'workerCount': pool['workerCount']})
                else:
                    entry['connection'] = DatabaseStore(self.project).get(plan[side]['database']).get('connection') or ''
            except Exception as error:  # a pool or a database removed since: said, not raised
                entry['problem'] = str(error)
            worker_count = max(worker_count, entry['workerCount'])
            side_by[side] = entry
        said = (self.meta.get('option') or {}).get('maxConcurrency')
        return {'sideBy': side_by, 'taskAtOnce': int(said or worker_count or plan['option'].get('maxConcurrency') or 8),
                'taskAtOnceFrom': 'execution' if said else 'pool' if worker_count else 'plan'}

    @staticmethod
    def _row_done(state, step: dict) -> int:
        total = 0
        for task in state.task_list_of(step['id']):
            result = task.get('result') or {}
            if task['status'] == 'done':
                total += int(result.get('rowCount') or 0)
            elif step['kind'] == 'extract' and task.get('checkpoint'):
                total += sum(batch.get('rowCount', 0) for batch in task['checkpoint'].get('batchList') or [])
        return total

    # ---------- running
    def run(self, scope: Optional[dict] = None, is_foreground: bool = True, on_event=None) -> dict:
        from dmt.execution.runner import execution_run
        if not is_foreground:
            return self.run_detached(scope)
        return execution_run(self, scope or {}, on_event=on_event)

    def run_detached(self, scope: Optional[dict] = None) -> dict:
        state = self.state()
        if state.status == STATUS_RUNNING:
            raise conflict(f'the execution {self.id} runs already')
        if state.status == STATUS_COMPLETED:
            raise conflict(f'the execution {self.id} is completed')
        argv = [sys.executable, '-m', 'dmt', '--project', self.project.root, 'execution', 'run', self.id]
        for key, flag in (('untilStep', '--until-step'), ('untilPhase', '--until-phase'), ('stepLimit', '--step-limit')):
            if (scope or {}).get(key) is not None:
                argv += [flag, str(scope[key])]
        for one in (scope or {}).get('breakpointList') or []:
            argv += ['--breakpoint', one]
        env = dict(os.environ)
        backend = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        env['PYTHONPATH'] = backend + os.pathsep + env.get('PYTHONPATH', '')
        env.setdefault('PYTHONUTF8', '1')
        log = open(os.path.join(self.dir, RUN_LOG_FILE), 'a', encoding='utf-8')
        log.write(f'\n--- {time_now()} {" ".join(argv[2:])}\n')
        log.flush()
        process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   cwd=self.project.root, env=env, **detached_kwargs())
        log.close()
        return {'pid': process.pid, 'isDetached': True}

    def pause(self, by: str = '') -> dict:
        if self.state().status != STATUS_RUNNING:
            raise conflict(f'the execution {self.id} is not running')
        self.instance.control_request('pause', by)
        return {'requested': 'pause'}

    def stop(self, by: str = '') -> dict:
        if self.state().status != STATUS_RUNNING:
            raise conflict(f'the execution {self.id} is not running')
        self.instance.control_request('stop', by)
        return {'requested': 'stop'}

    def note(self, text: str) -> None:
        journal = Journal(self.instance.journal_file)
        if self.state().status == STATUS_RUNNING:
            raise conflict('a note is written while nothing runs (the run owns the journal)')
        journal.open_for_append()
        journal.append({'type': 'note', 'time': time_now(), 'text': text})
        journal.close()

    # ---------- reading
    def event_list(self, since: int = 0, limit: int = 500) -> dict:
        event_list = self.instance.event_list()
        return {'eventList': event_list[since:since + limit], 'next': min(len(event_list), since + limit), 'total': len(event_list)}

    def dlq(self, step_id: Optional[str] = None, limit: int = 1000) -> List[dict]:
        folder = os.path.join(self.dir, DLQ_FOLDER)
        out = []
        if not os.path.isdir(folder):
            return out
        for name in sorted(os.listdir(folder)):
            if step_id and name != f'{step_id}.jsonl':
                continue
            for row in jsonl_iter(os.path.join(folder, name)):
                out.append({**row, 'stepId': name[:-6]})
                if len(out) >= limit:
                    return out
        return out

    def report(self) -> dict:
        """the run report, in the shape of the item report-run of the migration schema (stat, batchList,
        dlqList), so the doc page draws it as it draws the example"""
        state = self.state()
        plan = self.plan()
        table_by_key = {table['key']: table for table in plan['tableList']}
        batch_list, table_list = [], []
        total = success = 0
        for step in self.step_list():
            if step['kind'] != 'load':
                continue
            table = table_by_key[step['table']]
            one = {'table': table['key'], 'label': table['label'], 'step': step['id'], 'status': state.step(step['id'])['status'],
                   'rowCount': 0, 'success': 0, 'dlq': 0}
            for task in state.task_list_of(step['id']):
                result = task.get('result') or {}
                if task['status'] != 'done':
                    continue
                batch_list.append({'file': f'{task["taskId"]}.jsonl', 'table': table['source']['logical'], 'rowCount': result.get('rowCount', 0),
                                   'success': result.get('success', 0), 'dlq': result.get('dlq', 0)})
                one['rowCount'] += result.get('rowCount', 0)
                one['success'] += result.get('success', 0)
                one['dlq'] += result.get('dlq', 0)
            total += one['rowCount']
            success += one['success']
            table_list.append(one)
        dlq_list = [{'key': row.get('sourceId'), 'reason': row.get('error'), 'file': f'{row.get("batch")}.jsonl', 'step': row['stepId'],
                     'tryCount': 1} for row in self.dlq(limit=200)]
        return {'execution': self.id, 'plan': self.meta.get('plan'), 'status': state.status, 'time': time_now(),
                'stat': {'total': total, 'success': success, 'dlq': total - success}, 'tableList': table_list,
                'batchList': batch_list, 'dlqList': dlq_list}


def execution_list(project: Project) -> List[dict]:
    root = execution_root(project)
    if not os.path.isdir(root):
        return []
    out = []
    for name in sorted(os.listdir(root), reverse=True):
        if os.path.isfile(os.path.join(root, name, 'execution.yaml')):
            try:
                out.append(Execution(project, name.split('--')[0]).describe())
            except Exception as error:
                out.append({'id': name.split('--')[0], 'dir': os.path.join(root, name), 'problem': str(error)})
    return out


def execution_create(project: Project, plan_id: str, name: str = '', option: Optional[dict] = None, pool: Optional[dict] = None) -> dict:
    plan = plan_get(project, plan_id)
    if not plan.get('isExecutable'):
        error_list = [one['message'] for one in plan.get('problemList') or [] if one['level'] == 'error']
        raise invalid(f'the plan {plan_id} is not executable: ' + '; '.join(error_list[:5]))
    option = dict(option or {})
    for key in option:
        if key not in EXECUTION_OPTION_LIST:
            raise invalid(f'an execution has no option {key}: {", ".join(EXECUTION_OPTION_LIST)}')
    execution_id = id_new()
    name = name or f'{plan.get("name")}'
    folder = os.path.join(execution_root(project), f'{execution_id}--{slug_from(name, "execution")}')
    os.makedirs(folder)
    plan_hash = plan_hash_of(plan)
    yaml_write_atomic(os.path.join(folder, 'plan.yaml'), plan, header=f'The locked copy of the plan {plan_id} (hash {plan_hash}): never edited.')
    os.chmod(os.path.join(folder, 'plan.yaml'), stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    file_hash = hash_text(text_read(os.path.join(folder, 'plan.yaml')))
    meta = {'id': execution_id, 'name': name, 'plan': {'id': plan_id, 'hash': plan_hash, 'fileHash': file_hash, 'name': plan.get('name')},
            'option': option, 'poolBySide': pool_by_side_check(project, plan, pool or {}), 'timeCreated': time_now()}
    yaml_write_atomic(os.path.join(folder, 'execution.yaml'), meta, header=EXECUTION_HEADER)
    journal = Journal(os.path.join(folder, 'journal.jsonl'))
    journal.open_for_append()
    journal.append({'type': 'instance-create', 'kind': 'execution', 'time': time_now(), 'plan': meta['plan']})
    journal.close()
    return Execution(project, execution_id).describe()


def task_brief_list(state, step_id: str) -> List[dict]:
    """the tasks of a step, each in a few words, for what draws them one by one (a batch as a block):
    { id, status, attempt, rowCount?, dlq?, error? }. status: pending | running | done | failed"""
    out = []
    for task in state.task_list_of(step_id):
        result = task.get('result') or {}
        brief = {'id': task['taskId'], 'status': task['status'], 'attempt': task.get('attempt') or 0}
        for key in ('rowCount', 'dlq', 'success', 'checked', 'matched', 'exception'):
            if isinstance(result, dict) and result.get(key) is not None:
                brief[key] = result[key]
        if task.get('error'):
            brief['error'] = str(task['error'])[:300]
        out.append(brief)
    return out


def execution_update(project: Project, execution_id: str, option: Optional[dict] = None, pool: Optional[dict] = None, name: Optional[str] = None) -> dict:
    """how an execution runs, changed between its runs: its options (null takes one back to the plan's),
    the pools it works through (pool: { source?, target? }, null unbinds a side). What it runs, its
    plan, never changes"""
    from dmt.core.resource import PoolStore
    execution = Execution(project, execution_id)
    if execution.state().status == STATUS_RUNNING:
        raise conflict(f'the execution {execution_id} runs: pause or stop it first')
    meta = dict(execution.meta)
    if option:
        merged = dict(meta.get('option') or {})
        for key, value in option.items():
            if key not in EXECUTION_OPTION_LIST:
                raise invalid(f'an execution has no option {key}: {", ".join(EXECUTION_OPTION_LIST)}')
            if value is None or value == '':
                merged.pop(key, None)
            else:
                merged[key] = value
        meta['option'] = merged
    if pool is not None:
        meta['poolBySide'] = pool_by_side_check(project, execution.plan(), {**(meta.get('poolBySide') or {}), **pool})
    if name:
        meta['name'] = name
    yaml_write_atomic(os.path.join(execution.dir, 'execution.yaml'), meta, header=EXECUTION_HEADER)
    return Execution(project, execution_id).describe()


def pool_by_side_check(project: Project, plan: dict, pool_by_side: dict) -> dict:
    """the pools of an execution by side: each must be a pool of the database of that side"""
    from dmt.core.resource import PoolStore
    out = {}
    for side, pool_id in pool_by_side.items():
        if side not in ('source', 'target'):
            raise invalid('a pool is bound to the source or the target of an execution')
        if not pool_id:
            continue
        found = PoolStore(project).get(pool_id)
        if found['database'] != plan[side]['database']:
            raise invalid(f'the pool {found["name"]} is of another database than the {side} of the plan')
        out[side] = pool_id
    return out


def execution_status_resumable(status: str) -> bool:
    return status in (STATUS_CREATED, STATUS_PAUSED, STATUS_INTERRUPTED, 'stopped', 'failed')
