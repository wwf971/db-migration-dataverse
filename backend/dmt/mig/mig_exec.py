"""The migration execution (doc/dmt_core_mig_exec.md): a plan run, as it was when the execution was
made. Its item (kind mig-exec, in the partition of its plan) says what it is; its run folder what
happened:

    item {id}                { name, plan: { key, versionId, hash }, binding, maxConcurrency?, abnormal?, exited?, note }
    run/{partition}/{id}/    plan.json (frozen, read-only), journal.jsonl, run.lock, control.json, run.log,
                             outcome/{action}.jsonl, idmap/{table}.json, manual/{action}.json, exit.json

Its state is replayed from the journal (dmt/run/instance.py): before, ongoing, paused (why), exited
(finished, or ended by a person). A pause is a stop of the engine: the actions running end at the
next page, with their checkpoint, and go on from it in the next run.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from typing import Dict, List, Optional

from dmt.core.error import conflict, invalid, not_found
from dmt.mig.mig_exec_handler import HANDLER_BY_KIND, OUTCOME_LIST, manual_file, outcome_read
from dmt.mig.mig_plan import KIND_PLAN, action_expand, plan_get
from dmt.run.instance import (RUN_LOG_FILE, STATUS_COMPLETED, STATUS_CREATED, STATUS_FAILED, STATUS_INTERRUPTED, STATUS_PAUSED,
                              STATUS_RUNNING, STATUS_STOPPED, Instance)
from dmt.util.fileio import Journal, hash_data, json_read, json_write_atomic, text_read
from dmt.util.ids import id_new, name_default, time_now
from dmt.util.process import detached_kwargs

KIND_EXEC = 'mig-exec'
PLAN_FILE = 'plan.json'
EXIT_FILE = 'exit.json'
SIDE_LIST = ['source', 'target']

STATE_BEFORE = 'before'
STATE_ONGOING = 'ongoing'
STATE_PAUSED = 'paused'
STATE_EXITED = 'exited'


class MigExec:
    def __init__(self, project, eid: str):
        self.project = project
        self.id = eid
        record = project.workspace.record(eid)
        if not record or record.get('kind') != KIND_EXEC:
            raise not_found(f'no migration execution {eid}')
        self.partition = record.get('partition') or 'real'
        self.data = dict(project.workspace.data(eid) or {})
        self.dir = project.run_dir(self.partition, eid)
        self.instance = Instance(self.dir)

    # ---------- the plan it runs
    @property
    def plan_file(self) -> str:
        return os.path.join(self.dir, PLAN_FILE)

    def plan(self) -> dict:
        if not os.path.isfile(self.plan_file):
            raise not_found(f'the execution {self.id} lost the plan it runs ({PLAN_FILE})')
        plan = json.loads(text_read(self.plan_file))
        if hash_data({key: value for key, value in plan.items() if key not in ('name', 'note', 'timeDerived', 'hash', 'id', 'partition', 'isExample',
                                                                              'versionId', 'versionList')}) != (self.data.get('plan') or {}).get('hash'):
            raise conflict(f'the plan of the execution {self.id} changed since it was made: an execution never runs another plan')
        return plan

    def step_list(self) -> List[dict]:
        return action_expand(self.plan())

    # ---------- its state
    def state(self):
        return self.instance.state()

    def exited(self) -> Optional[dict]:
        return self.data.get('exited') or json_read(os.path.join(self.dir, EXIT_FILE), None)

    def state_of(self, instance_state=None) -> dict:
        """{ state, reason, detail }: before | ongoing | paused (why) | exited (finished | ended)"""
        st = instance_state or self.state()
        exited = self.exited()
        if st.status == STATUS_COMPLETED:
            return {'state': STATE_EXITED, 'reason': 'finished', 'detail': ''}
        if exited:
            return {'state': STATE_EXITED, 'reason': 'ended', 'detail': exited.get('note') or ''}
        if st.status == STATUS_CREATED:
            return {'state': STATE_BEFORE, 'reason': '', 'detail': ''}
        if st.status == STATUS_RUNNING:
            waiting = [step_id for step_id, step in st.step_by_id.items() if step['status'] == 'running' and step_id.startswith('manual.')]
            return {'state': STATE_ONGOING, 'reason': 'waiting' if waiting else '', 'detail': ', '.join(waiting)}
        last = st.run_list[-1] if st.run_list else {}
        if st.status == STATUS_INTERRUPTED:
            return {'state': STATE_PAUSED, 'reason': 'crash', 'detail': 'the run ended without saying: it goes on from where it was'}
        if st.status == STATUS_FAILED:
            failed = [step for step in st.step_by_id.values() if step['status'] == 'failed']
            text = '; '.join(f'{step["id"]}: {step.get("error") or ""}' for step in failed[:3])
            return {'state': STATE_PAUSED, 'reason': 'abnormal' if 'abnormal' in text else 'failed', 'detail': text or (last.get('error') or '')}
        if last.get('reason') == 'scope':
            return {'state': STATE_PAUSED, 'reason': 'scope', 'detail': ''}
        return {'state': STATE_PAUSED, 'reason': 'paused', 'detail': ''}

    # ---------- what it says
    def binding(self) -> dict:
        return dict(self.data.get('binding') or {})

    def binding_describe(self) -> dict:
        """per side what works it: a pool with its accounts, a connection, else the first connection of
        the database of the side"""
        from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
        out = {}
        plan_side = {}
        try:
            plan = json.loads(text_read(self.plan_file))
            plan_side = {side: (plan.get(side) or {}).get('database') for side in SIDE_LIST}
        except Exception:
            pass
        worker = 0
        for side in SIDE_LIST:
            one = (self.binding().get(side) or {})
            entry = {'database': plan_side.get(side), **one, 'workerCount': 1}
            try:
                if one.get('pool'):
                    pool = PoolStore(self.project).get(one['pool'])
                    entry.update({'name': pool['name'], 'workerCount': pool['workerCount'], 'connectionCount': len(pool['connectionList'])})
                elif one.get('connection'):
                    entry['name'] = ConnectionStore(self.project).get(one['connection']).get('name')
                else:
                    database = DatabaseStore(self.project).get(plan_side.get(side) or '')
                    entry.update({'connection': database.get('connection') or '', 'isDefault': True})
                    if database.get('connection'):
                        entry['name'] = ConnectionStore(self.project).get(database['connection']).get('name')
            except Exception as error:
                entry['problem'] = str(error)
            worker = max(worker, entry['workerCount'])
            out[side] = entry
        said = self.data.get('maxConcurrency')
        try:
            plan_max = json.loads(text_read(self.plan_file))['option'].get('maxConcurrency')
        except Exception:
            plan_max = 8
        has_pool = any((self.binding().get(side) or {}).get('pool') for side in SIDE_LIST)
        out['actionAtOnce'] = int(said or (worker if has_pool else plan_max) or 8)
        out['actionAtOnceFrom'] = 'execution' if said else ('pool' if has_pool else 'plan')
        return out

    def describe(self, is_detailed: bool = False) -> dict:
        st = self.state()
        state = self.state_of(st)
        plan_meta = self.data.get('plan') or {}
        count = {one: 0 for one in OUTCOME_LIST}
        action_done = action_total = 0
        action_by_id: Dict[str, dict] = {}
        try:
            step_list = self.step_list()
        except Exception as error:
            step_list = []
            state['problem'] = str(error)
        for step in step_list:
            action_total += 1
            one = st.step_by_id.get(step['id']) or {'status': 'pending'}
            task = st.task_by_key.get(f'{step["id"]}\trun') or {}
            result = task.get('result') or {}
            checkpoint = task.get('checkpoint') or {}
            got = result.get('count') or checkpoint.get('count') or {}
            if step['kind'] in ('batch-migrate', 'batch-associate'):
                for key in OUTCOME_LIST:
                    count[key] += int(got.get(key) or 0)
            status = one['status']
            if status == 'running' and task.get('status') != 'running' and state['state'] != STATE_ONGOING:
                status = 'paused'
            if status == 'done':
                action_done += 1
            action_by_id[step['id']] = {'status': status, 'count': got or None, 'attempt': task.get('attempt') or 0,
                                        'error': one.get('error') or task.get('error'), 'result': result if status == 'done' else None,
                                        'timeStart': one.get('timeStart'), 'timeEnd': one.get('timeEnd')}
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'note': self.data.get('note') or '', 'plan': plan_meta,
               'partition': self.partition, 'isExample': self.partition == 'example', 'timeCreated': self.data.get('timeCreated'),
               **state, 'binding': self.binding(), 'count': count, 'progress': {'actionDone': action_done, 'actionTotal': action_total},
               'runCount': len(st.run_list), 'maxConcurrency': self.data.get('maxConcurrency'), 'abnormal': self.data.get('abnormal')}
        if is_detailed:
            out['actionById'] = action_by_id
            out['bindingDescribe'] = self.binding_describe()
            out['runList'] = [{**run, 'binding': None} for run in st.run_list]
            started = {event.get('runId'): event for event in self.instance.event_list() if event.get('type') == 'run-start'}
            for run in out['runList']:
                run['binding'] = (started.get(run['runId']) or {}).get('binding')
            out['manualWaitingList'] = [step_id for step_id, info in action_by_id.items() if step_id.startswith('manual.') and info['status'] in ('running', 'paused')
                                        and not os.path.isfile(manual_file(self.dir, step_id))]
            out['dir'] = os.path.relpath(self.dir, self.project.root)
        return out

    # ---------- running
    def _check_runnable(self) -> None:
        st = self.state()
        state = self.state_of(st)
        if state['state'] == STATE_ONGOING:
            raise conflict(f'the execution {self.data.get("name") or self.id} is going already')
        if state['state'] == STATE_EXITED:
            raise conflict(f'the execution {self.data.get("name") or self.id} is over ({state["reason"]}): make a new one to go on')

    def run(self, scope: Optional[dict] = None, on_event=None, signal_handler=None) -> dict:
        from dmt.driver.registry import driver_of_connection, driver_of_database, driver_of_pool
        from dmt.run.engine import Engine
        self._check_runnable()
        plan = self.plan()
        binding = self.binding()
        driver_by_side, first_by_side = {}, {}
        close_list = []
        for side in SIDE_LIST:
            one = binding.get(side) or {}
            database = plan[side]['database']
            if one.get('pool'):
                driver_by_side[side] = driver_of_pool(self.project, one['pool'])
            elif one.get('connection'):
                driver_by_side[side] = driver_of_connection(self.project, one['connection'])
            else:
                driver_by_side[side] = driver_of_database(self.project, database)
            first_by_side[side] = driver_of_database(self.project, database)
            close_list += [driver_by_side[side].close, first_by_side[side].close]
        worker = max([getattr(driver, 'worker_count', 1) for driver in driver_by_side.values()])
        has_pool = any((binding.get(side) or {}).get('pool') for side in SIDE_LIST)
        option = {'maxConcurrency': self.data.get('maxConcurrency') or (worker if has_pool else plan['option'].get('maxConcurrency')) or 8,
                  'taskRetryMax': plan['option'].get('retryMax') or 3}
        step_list = action_expand(plan)
        reopen = [step['id'] for step in step_list if step.get('isPerRun')]
        engine = Engine(self.instance, step_list, HANDLER_BY_KIND, option=option, scope=scope or {},
                        shared={'plan': plan, 'driverBySide': driver_by_side, 'firstDriverBySide': first_by_side, 'bindingBySide': binding,
                                'abnormal': self.data.get('abnormal') or {}, 'closeList': close_list},
                        on_event=on_event, reopen_list=reopen, run_start={'binding': binding})
        if signal_handler:
            signal_handler(engine)
        result = engine.run()
        if self.state().status == STATUS_COMPLETED:
            try:
                json_write_atomic(os.path.join(self.dir, 'report.json'), self.report())
            except Exception as error:
                result['reportError'] = str(error)
        return result

    def run_detached(self, scope: Optional[dict] = None) -> dict:
        self._check_runnable()
        self.plan()
        argv = [sys.executable, '-m', 'dmt', '--project', self.project.root, 'mig-exec', 'run', self.id]
        for key, flag in (('untilAction', '--until-action'), ('actionLimit', '--action-limit')):
            if (scope or {}).get(key) is not None:
                argv += [flag, str(scope[key])]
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
        """the actions running end at their next page, with their checkpoint: the next run goes on"""
        if self.state().status != STATUS_RUNNING:
            raise conflict(f'the execution {self.data.get("name") or self.id} is not going')
        self.instance.control_request('stop', by)
        return {'requested': 'pause'}

    def _journal_note(self, kind: str, **data) -> None:
        journal = Journal(self.instance.journal_file)
        journal.open_for_append()
        journal.append({'type': kind, 'time': time_now(), **data})
        journal.close()

    def exit(self, note: str = '') -> dict:
        state = self.state_of()
        if state['state'] == STATE_ONGOING:
            raise conflict('an execution going is paused first, then ended')
        if state['state'] == STATE_EXITED:
            raise conflict(f'the execution is over already ({state["reason"]})')
        exited = {'time': time_now(), 'note': note or ''}
        json_write_atomic(os.path.join(self.dir, EXIT_FILE), exited)
        self._journal_note('exec-exit', note=note or '')
        self.data['exited'] = exited
        self._write('ended')
        return self.describe()

    def manual_done(self, action_id: str, note: str = '', by: str = '') -> dict:
        step = next((one for one in self.step_list() if one['id'] == action_id), None)
        if not step or step['kind'] != 'manual':
            raise invalid(f'{action_id} is no manual action of the plan')
        json_write_atomic(manual_file(self.dir, action_id), {'time': time_now(), 'note': note, 'by': by})
        return self.describe(is_detailed=True)

    def bind(self, binding: Optional[dict] = None, max_concurrency=None, abnormal: Optional[dict] = None) -> dict:
        """what works each side from the next run on; refused while a run goes"""
        from dmt.core.resource import ConnectionStore, PoolStore
        state = self.state_of()
        if state['state'] == STATE_ONGOING:
            raise conflict('the accounts of an execution are changed while no run goes: pause it first')
        if state['state'] == STATE_EXITED:
            raise conflict('the execution is over')
        plan = self.plan()
        if binding is not None:
            out = {}
            for side, one in (binding or {}).items():
                if side not in SIDE_LIST:
                    raise invalid(f'a side is one of {SIDE_LIST}')
                one = {key: value for key, value in (one or {}).items() if value}
                if one.get('pool'):
                    pool = PoolStore(self.project).get(one['pool'])
                    if pool['database'] != plan[side]['database']:
                        raise invalid(f'the pool {pool["name"]} is of another database than the {side}')
                    out[side] = {'pool': one['pool']}
                elif one.get('connection'):
                    connection = ConnectionStore(self.project).get(one['connection'])
                    if plan[side]['database'] not in connection.get('databaseList') or []:
                        raise invalid(f'the connection {connection["name"]} does not reach the {side}')
                    out[side] = {'connection': one['connection']}
            self.data['binding'] = out
        if max_concurrency is not None:
            self.data['maxConcurrency'] = int(max_concurrency) if max_concurrency else None
        if abnormal is not None:
            self.data['abnormal'] = abnormal or None
        self._write('bound')
        return self.describe(is_detailed=True)

    def _write(self, note: str) -> None:
        body = {key: value for key, value in self.data.items() if value is not None}
        self.project.workspace.put(KIND_EXEC, self.id, body, name=body.get('name') or self.id, path_list=[f'/mig-exec/{self.id}'], note=note)

    # ---------- reading
    def event_list(self, since: int = 0, limit: int = 500) -> dict:
        event_list = self.instance.event_list()
        return {'eventList': event_list[since:since + limit], 'next': min(len(event_list), since + limit), 'total': len(event_list)}

    def outcome_list(self, action: Optional[str] = None, outcome: Optional[str] = None, table: Optional[str] = None, limit: int = 500) -> dict:
        folder = os.path.join(self.dir, 'outcome')
        out, total = [], 0
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                action_id = name[:-len('.jsonl')]
                if action and action_id != action:
                    continue
                if table and not (action_id.startswith(f'migrate.{table}.') or action_id.startswith(f'fixup.{table}.') or action_id.startswith(f'associate.{table}.')):
                    continue
                for one in outcome_read(self.dir, action_id):
                    if outcome and one.get('outcome') != outcome:
                        continue
                    total += 1
                    if len(out) < limit:
                        out.append({**one, 'action': action_id})
        return {'outcomeList': out, 'total': total}

    def report(self) -> dict:
        info = self.describe(is_detailed=True)
        by_table: Dict[str, dict] = {}
        for action_id, one in info['actionById'].items():
            part = action_id.split('.')
            if part[0] not in ('migrate', 'associate', 'fixup') or len(part) < 3:
                continue
            entry = by_table.setdefault(part[1], {'table': part[1], **{key: 0 for key in OUTCOME_LIST}})
            if part[0] != 'fixup':
                for key in OUTCOME_LIST:
                    entry[key] += int((one.get('count') or {}).get(key) or 0)
        return {'execution': self.id, 'name': info['name'], 'plan': info['plan'], 'state': info['state'], 'reason': info['reason'],
                'count': info['count'], 'tableList': sorted(by_table.values(), key=lambda one: one['table']), 'time': time_now()}


# ---------- the store

def exec_list(project) -> List[dict]:
    out = []
    for record in project.workspace.records(KIND_EXEC):
        try:
            out.append(MigExec(project, record['key']).describe())
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error)})
    return out


def exec_create(project, plan_id: str, name: str = '', binding: Optional[dict] = None, max_concurrency=None) -> dict:
    """an execution of the head of a plan: the plan copied into its run folder, read-only, and named
    by its version and hash in the item"""
    plan = plan_get(project, plan_id)
    if not plan.get('isExecutable'):
        raise invalid('the plan is not executable: see its problems')
    eid = id_new()
    partition = plan['partition'] or 'real'
    folder = project.run_dir(partition, eid)
    os.makedirs(folder, exist_ok=True)
    body = {key: value for key, value in plan.items() if key not in ('id', 'partition', 'isExample', 'versionId', 'versionList')}
    file = os.path.join(folder, PLAN_FILE)
    with open(file, 'w', encoding='utf-8') as f:
        json.dump(body, f, ensure_ascii=False, indent=1)
    os.chmod(file, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
    plan_hash = hash_data({key: value for key, value in body.items() if key not in ('name', 'note', 'timeDerived', 'hash')})
    name = (name or '').strip() or name_default('Execution', [one.get('name') for one in exec_list(project)])
    data = {'name': name, 'plan': {'key': plan_id, 'name': plan.get('name'), 'versionId': plan['versionId'], 'hash': plan_hash}, 'binding': {},
            'note': '', 'timeCreated': time_now()}
    project.workspace.put(KIND_EXEC, eid, data, partition=partition, name=name, path_list=[f'/mig-exec/{eid}'], note='made')
    journal = Journal(os.path.join(folder, 'journal.jsonl'))
    journal.open_for_append()
    journal.append({'type': 'instance-create', 'time': time_now(), 'plan': data['plan']})
    journal.close()
    one = MigExec(project, eid)
    if binding or max_concurrency:
        return one.bind(binding, max_concurrency)
    return one.describe(is_detailed=True)


def exec_remove(project, eid: str) -> None:
    one = MigExec(project, eid)
    if one.state_of()['state'] == STATE_ONGOING:
        raise conflict('an execution going is paused first')
    project.workspace.remove(eid)
    if os.path.isdir(one.dir):
        for root, dirs, files in os.walk(one.dir):
            for name in files:
                try:
                    os.chmod(os.path.join(root, name), stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
        shutil.rmtree(one.dir, ignore_errors=True)


def exec_list_of_plan(project, plan_id: str) -> List[dict]:
    return [one for one in exec_list(project) if (one.get('plan') or {}).get('key') == plan_id]
