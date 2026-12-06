"""The migration execution (doc/dmt_core_mig_exec.md): a migration plan frozen into a resource of its own
and run. What it is are its items (in the partition of its plan); what happened, its run folder:

    {id}           mig-exec          { name, from, hash, binding, maxConcurrency?, abnormal?, exited?, note, timeCreated }
    {id}.frozen    mig-plan-frozen   the plan as frozen (dmt/mig/mig_plan.py plan_freeze): a resource of its own,
                                     depending on nothing (its document, its view, what the engine runs:
                                     compiled), saying which version of which plan it came from
    {id}.report    mig-report        its report (dmt/mig/mig_report.py), once it is over
    run/{partition}/{id}/            journal.jsonl, run.lock, control.json, run.log,
                                     outcome/{action}.jsonl, idmap/{table}.json, manual/{action}.json, exit.json

**It follows none of where its plan came from** (from: the plan, its name, the version; said, never
followed: no edge in the graph): the plan changed, checked out at another version or removed changes
nothing of it, and the version it was made from is kept as it was (locked). Its state is replayed from
the journal (dmt/run/instance.py): before, ongoing, paused (why), exited (finished, or ended by a person).
A pause is a stop of the engine: the actions running end at the next page, with their checkpoint, and go
on from it in the next run.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from typing import Dict, List, Optional

from dmt.core.error import conflict, invalid, not_found
from dmt.core.resource import folder_describe
from dmt.mig.mig_compile import action_expand
from dmt.mig.mig_exec_handler import HANDLER_BY_KIND, OUTCOME_LIST, manual_file, outcome_read
from dmt.mig.mig_plan import FROZEN_FORMAT, MigPlan, plan_freeze
from dmt.run.instance import (RUN_LOG_FILE, STATUS_COMPLETED, STATUS_CREATED, STATUS_FAILED, STATUS_INTERRUPTED, STATUS_RUNNING, Instance, exec_version_problem)
from dmt.util.fileio import Journal, hash_data, json_read, json_write_atomic
from dmt.util.ids import id_new, name_default, time_now
from dmt.util.process import detached_kwargs

KIND_EXEC = 'mig-exec'
KIND_FROZEN = 'mig-plan-frozen'
KIND_REPORT = 'mig-report'
EXIT_FILE = 'exit.json'
SIDE_LIST = ['source', 'target']

STATE_BEFORE = 'before'
STATE_ONGOING = 'ongoing'
STATE_PAUSED = 'paused'
STATE_EXITED = 'exited'


def exec_path(eid: str, *part: str) -> str:
    return '/'.join([f'/mig-exec/{eid}', *part])


def key_frozen(eid: str) -> str:
    return f'{eid}.frozen'


def key_report(eid: str) -> str:
    return f'{eid}.report'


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

    # ---------- the plan it runs: frozen into a resource of its own
    def frozen(self) -> dict:
        found = self.project.workspace.data(key_frozen(self.id)) if self.project.workspace.has(key_frozen(self.id)) else None
        why = self.version_problem(found)
        if why:
            raise conflict(why)
        if not found:
            raise not_found(f'the execution {self.data.get("name") or self.id} lost the plan it froze ({key_frozen(self.id)})')
        if hash_data({key: value for key, value in found.items() if key not in ('time', 'hash')}) != self.data.get('hash'):
            raise conflict(f'the plan the execution {self.data.get("name") or self.id} froze changed since: an execution never runs another plan')
        return found

    def version_problem(self, found: Optional[dict] = None) -> str:
        """'' for an execution of the current shape; else why it cannot be run: made by an earlier version of
        the tool, which ran a version of a plan of the model before and froze no {id}.frozen (dmt/run/instance.py
        exec_version_problem). found: its plan as frozen, when read already"""
        if found is None and self.project.workspace.has(key_frozen(self.id)):
            found = self.project.workspace.data(key_frozen(self.id))
        return exec_version_problem(self.data.get('name') or self.id, self.data, found, FROZEN_FORMAT)

    def compiled(self) -> dict:
        """what the engine runs: the operator nodes, actions, groups, tables of the plan as frozen"""
        return self.frozen()['compiled']

    def step_list(self) -> List[dict]:
        return action_expand(self.compiled())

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

    def database_of(self, side: str) -> str:
        try:
            return str((self.compiled().get(side) or {}).get('database') or '')
        except Exception:
            return ''

    def binding_describe(self) -> dict:
        """per side what works it: a pool with its accounts, a connection, else the first connection of
        the database of the side"""
        from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
        out = {}
        worker = 0
        for side in SIDE_LIST:
            one = (self.binding().get(side) or {})
            entry = {'database': self.database_of(side), **one, 'workerCount': 1}
            try:
                if one.get('pool'):
                    pool = PoolStore(self.project).get(one['pool'])
                    entry.update({'name': pool['name'], 'workerCount': pool['workerCount'], 'connectionCount': len(pool['connectionList'])})
                elif one.get('connection'):
                    entry['name'] = ConnectionStore(self.project).get(one['connection']).get('name')
                else:
                    database = DatabaseStore(self.project).get(self.database_of(side))
                    entry.update({'connection': database.get('connection') or '', 'isDefault': True})
                    if database.get('connection'):
                        entry['name'] = ConnectionStore(self.project).get(database['connection']).get('name')
            except Exception as error:
                entry['problem'] = str(getattr(error, 'message', error))
            worker = max(worker, entry['workerCount'])
            out[side] = entry
        said = self.data.get('maxConcurrency')
        try:
            plan_max = self.compiled()['option'].get('maxConcurrency')
        except Exception:
            plan_max = 8
        has_pool = any((self.binding().get(side) or {}).get('pool') for side in SIDE_LIST)
        out['actionAtOnce'] = int(said or (worker if has_pool else plan_max) or 8)
        out['actionAtOnceFrom'] = 'execution' if said else ('pool' if has_pool else 'plan')
        return out

    def action_state(self, st=None, state: Optional[dict] = None) -> Dict[str, dict]:
        """every action of the plan as frozen with its state as the journal says it: { status, count,
        attempt, error, result?, timeStart, timeEnd }; the counts of its records summed"""
        st = st or self.state()
        state = state or self.state_of(st)
        out: Dict[str, dict] = {}
        for step in self.step_list():
            one = st.step_by_id.get(step['id']) or {'status': 'pending'}
            task = st.task_by_key.get(f'{step["id"]}\trun') or {}
            result = task.get('result') or {}
            checkpoint = task.get('checkpoint') or {}
            got = result.get('count') or checkpoint.get('count') or {}
            status = one['status']
            if status == 'running' and task.get('status') != 'running' and state['state'] != STATE_ONGOING:
                status = 'paused'
            out[step['id']] = {'status': status, 'count': got or None, 'attempt': task.get('attempt') or 0, 'error': one.get('error') or task.get('error'),
                               'result': result if status == 'done' else None, 'timeStart': one.get('timeStart'), 'timeEnd': one.get('timeEnd')}
        return out

    def describe(self, is_detailed: bool = False) -> dict:
        st = self.state()
        state = self.state_of(st)
        count = {one: 0 for one in OUTCOME_LIST}
        action_by_id: Dict[str, dict] = {}
        try:
            action_by_id = self.action_state(st, state)
            kind_by = {step['id']: step['kind'] for step in self.step_list()}
        except Exception as error:
            kind_by = {}
            state['problem'] = str(getattr(error, 'message', error))
            # made by an earlier version of the tool: a state, looked at and never run, not an error
            if self.version_problem():
                state['isEarlierVersion'] = True
        for action_id, one in action_by_id.items():
            if kind_by.get(action_id) in ('batch-migrate', 'batch-associate'):
                for key in OUTCOME_LIST:
                    count[key] += int((one.get('count') or {}).get(key) or 0)
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'note': self.data.get('note') or '', 'from': self.data.get('from') or {},
               **folder_describe(self.partition), 'timeCreated': self.data.get('timeCreated'),
               **state, 'binding': self.binding(), 'count': count,
               'progress': {'actionDone': sum(1 for one in action_by_id.values() if one['status'] == 'done'), 'actionTotal': len(action_by_id)},
               'runCount': len(st.run_list), 'maxConcurrency': self.data.get('maxConcurrency'), 'abnormal': self.data.get('abnormal'),
               'source': {'database': self.database_of('source')}, 'target': {'database': self.database_of('target')},
               'hasReport': self.project.workspace.has(key_report(self.id))}
        if is_detailed:
            from dmt.mig.mig_report import journal_log_of
            out['actionById'] = action_by_id
            out['bindingDescribe'] = self.binding_describe()
            told = journal_log_of(self)
            out['runList'] = told['runList']
            started = {event.get('runId'): event for event in self.instance.event_list() if event.get('type') == 'run-start'}
            for run in out['runList']:
                run['binding'] = (started.get(run['runId']) or {}).get('binding')
            out['logList'] = told['logList']
            out['errorList'] = told['errorList']
            out['manualWaitingList'] = [step_id for step_id, info in action_by_id.items() if step_id.startswith('manual.') and info['status'] in ('running', 'paused')
                                        and not os.path.isfile(manual_file(self.dir, step_id))]
            out['dir'] = os.path.relpath(self.dir, self.project.root)
        return out

    # ---------- running
    def _check_runnable(self) -> None:
        state = self.state_of()
        if state['state'] == STATE_ONGOING:
            raise conflict(f'the execution {self.data.get("name") or self.id} is going already')
        if state['state'] == STATE_EXITED:
            raise conflict(f'the execution {self.data.get("name") or self.id} is over ({state["reason"]}): make a new one to go on')

    def run(self, scope: Optional[dict] = None, on_event=None, signal_handler=None) -> dict:
        from dmt.driver.registry import driver_of_connection, driver_of_database, driver_of_pool
        from dmt.run.engine import Engine
        self._check_runnable()
        compiled = self.compiled()
        binding = self.binding()
        driver_by_side, first_by_side = {}, {}
        close_list = []
        for side in SIDE_LIST:
            one = binding.get(side) or {}
            database = compiled[side]['database']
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
        option = {'maxConcurrency': self.data.get('maxConcurrency') or (worker if has_pool else compiled['option'].get('maxConcurrency')) or 8,
                  'taskRetryMax': compiled['option'].get('retryMax') or 3}
        step_list = action_expand(compiled)
        reopen = [step['id'] for step in step_list if step.get('isPerRun')]
        engine = Engine(self.instance, step_list, HANDLER_BY_KIND, option=option, scope=scope or {},
                        shared={'plan': compiled, 'driverBySide': driver_by_side, 'firstDriverBySide': first_by_side, 'bindingBySide': binding,
                                'abnormal': self.data.get('abnormal') or {}, 'closeList': close_list},
                        on_event=on_event, reopen_list=reopen, run_start={'binding': binding})
        if signal_handler:
            signal_handler(engine)
        result = engine.run()
        if self.state().status == STATUS_COMPLETED:
            result['reportError'] = self.report_keep()
        return result

    def run_detached(self, scope: Optional[dict] = None) -> dict:
        self._check_runnable()
        self.frozen()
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
        self.report_keep()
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
        if binding is not None:
            out = {}
            for side, one in (binding or {}).items():
                if side not in SIDE_LIST:
                    raise invalid(f'a side is one of {SIDE_LIST}')
                one = {key: value for key, value in (one or {}).items() if value}
                if one.get('pool'):
                    pool = PoolStore(self.project).get(one['pool'])
                    if pool['database'] != self.database_of(side):
                        raise invalid(f'the pool {pool["name"]} is of another database than the {side}')
                    out[side] = {'pool': one['pool']}
                elif one.get('connection'):
                    connection = ConnectionStore(self.project).get(one['connection'])
                    if self.database_of(side) not in connection.get('databaseList') or []:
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
        self.project.workspace.put(KIND_EXEC, self.id, body, name=body.get('name') or self.id, path_list=[exec_path(self.id)], note=note)

    # ---------- reading
    def event_list(self, since: int = 0, limit: int = 500) -> dict:
        event_list = self.instance.event_list()
        return {'eventList': event_list[since:since + limit], 'next': min(len(event_list), since + limit), 'total': len(event_list)}

    def outcome_list(self, action: Optional[str] = None, outcome: Optional[str] = None, table: Optional[str] = None, limit: int = 500) -> dict:
        return outcome_list_of(self.dir, action, outcome, table, limit)

    def report_build(self) -> dict:
        """its report at any moment, whatever its state (dmt/mig/mig_report.py)"""
        from dmt.mig.mig_report import report_build
        return report_build(self)

    def report(self) -> dict:
        """its report: the one kept once it is over, else built now (live)"""
        if self.project.workspace.has(key_report(self.id)):
            return self.project.workspace.data(key_report(self.id)) or {}
        return {**self.report_build(), 'isLive': True}

    def report_keep(self) -> str:
        """its report kept as an item of its own under it, once it is over; answers an error in words ('' when none)"""
        try:
            report = self.report_build()
            self.project.workspace.put(KIND_REPORT, key_report(self.id), report, partition=self.partition, lang='json',
                                       name=f'{self.data.get("name") or self.id}: report', path_list=[exec_path(self.id, 'report')], note='the execution is over')
            return ''
        except Exception as error:
            return str(getattr(error, 'message', error))


def outcome_list_of(folder: str, action: Optional[str] = None, outcome: Optional[str] = None, table: Optional[str] = None, limit: int = 500,
                    offset: int = 0, batch=None) -> dict:
    """the outcomes of records, from a run folder: of an action, of a table, of an outcome"""
    base = os.path.join(folder, 'outcome')
    out, total = [], 0
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            action_id = name[:-len('.jsonl')]
            if action and action_id != action:
                continue
            if table and not (action_id.startswith(f'migrate.{table}.') or action_id.startswith(f'fixup.{table}.') or action_id.startswith(f'associate.{table}.')):
                continue
            for one in outcome_read(folder, action_id):
                if outcome and one.get('outcome') != outcome:
                    continue
                total += 1
                if total > offset and len(out) < limit:
                    out.append({**one, 'action': action_id})
    return {'outcomeList': out, 'total': total}


# ---------- the store

def exec_list(project) -> List[dict]:
    out = []
    for record in project.workspace.records(KIND_EXEC):
        try:
            out.append(MigExec(project, record['key']).describe())
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(getattr(error, 'message', error))})
    return out


def exec_create(project, plan_id: str, name: str = '', binding: Optional[dict] = None, max_concurrency=None) -> dict:
    """An execution of a plan as it is read now: **the plan frozen into a resource of its own** (the item
    {id}.frozen), saying which version of which plan it came from and following none of it; the version it
    came from kept as it was from then on (locked), so what the execution says stays true. Made with
    changes not saved, it says so (isUnsaved) and locks nothing. In the data folder of the plan"""
    plan = MigPlan(project, plan_id)
    frozen = plan_freeze(project, plan_id)
    eid = id_new()
    partition = plan.partition
    name = (name or '').strip() or name_default('Execution', [one.get('name') for one in exec_list(project)])
    came = frozen['from']
    data = {'name': name, 'from': came, 'hash': frozen['hash'], 'binding': {}, 'note': '', 'timeCreated': time_now()}
    project.workspace.put(KIND_FROZEN, key_frozen(eid), frozen, partition=partition, lang='json', name=f'{name}: the plan as frozen', path_list=[], note='frozen')
    project.workspace.put(KIND_EXEC, eid, data, partition=partition, name=name, path_list=[exec_path(eid)], note='made')
    if not came.get('isUnsaved') and came.get('versionId'):
        plan.version_lock(came['versionId'])
    folder = project.run_dir(partition, eid)
    os.makedirs(folder, exist_ok=True)
    journal = Journal(os.path.join(folder, 'journal.jsonl'))
    journal.open_for_append()
    journal.append({'type': 'instance-create', 'time': time_now(), 'from': came})
    journal.close()
    one = MigExec(project, eid)
    if binding or max_concurrency:
        return one.bind(binding, max_concurrency)
    return one.describe(is_detailed=True)


def exec_update(project, eid: str, patch: dict) -> dict:
    one = MigExec(project, eid)
    for key in ('name', 'note'):
        if patch.get(key) is not None:
            one.data[key] = str(patch[key])
    if not str(one.data.get('name') or '').strip():
        raise invalid('a migration execution has a name')
    one._write('changed')
    return one.describe()


def exec_remove(project, eid: str) -> None:
    one = MigExec(project, eid)
    if one.state_of()['state'] == STATE_ONGOING:
        raise conflict('an execution going is paused first')
    project.workspace.remove_prefix(eid + '.')
    project.workspace.remove(eid)
    if os.path.isdir(one.dir):
        for root, _dirs, files in os.walk(one.dir):
            for name in files:
                try:
                    os.chmod(os.path.join(root, name), stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
        shutil.rmtree(one.dir, ignore_errors=True)
