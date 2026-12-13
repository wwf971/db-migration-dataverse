"""The Rust backend and python, held to each other where the Rust one answers itself (doc/dmt_impl_rust.md#tests-held-to-python):
one story told to both, on two copies of one workspace, every answer the same and every file they leave the
same (the data of every item, its versions and their notes, the secrets), times and the ids of versions put
aside. Skipped when the Rust backend is not built (cargo build -p dmt-backend)."""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.request

from tests.backend_http import BACKEND_DIR, in_process, skip_unless_built
from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call

TIME_KEY = re.compile(r'^time[A-Z]|^time$')
# what each side made itself: the ids of messages and threads
MADE_KEY = {'id', 'thread', 'replyTo'}


def normalized(value):
    """an answer without what differs by when it was made: times, the ids of versions"""
    if isinstance(value, dict):
        # the version a plan reads: { id, number, isHead, ... }, its id made by each side
        if 'number' in value and 'isHead' in value and value.get('id'):
            value = {**value, 'id': '<version>'}
        return {key: ('<time>' if TIME_KEY.match(key) and value[key] else '<version>' if key in ('versionId', 'base') and value[key]
                      else '<made>' if key in MADE_KEY and isinstance(value[key], str) and value.get('role') else normalized(one)) for key, one in value.items()}
    if isinstance(value, list):
        return [normalized(one) for one in value]
    # an object each side made itself (the config object of a workspace that had none)
    if isinstance(value, str) and value.startswith('frontend:'):
        return '<object>'
    return value


def workspace_files(root: str) -> dict:
    """what a workspace keeps, read by python: every item's data, its kind, folder and name, its versions'
    notes; the secret files"""
    from dmt.core.project import Project
    project = Project(root)
    workspace = project.workspace
    out = {}
    for record in workspace.records():
        out[record['key']] = {'kind': record.get('kind'), 'folder': record.get('partition'), 'name': record.get('name'), 'pathList': record.get('pathList'),
                              'data': normalized(workspace.data(record['key'])), 'noteList': [one['note'] for one in workspace.version_list(record['key'])]}
    secret_dir = project.path('secret')
    for name in sorted(os.listdir(secret_dir)) if os.path.isdir(secret_dir) else []:
        with open(os.path.join(secret_dir, name), encoding='utf-8') as f:
            out[f'secret/{name}'] = f.read()
    return out


@in_process
class TestConnectionsAndPools(unittest.TestCase):
    # the readings of the databases of the workspace: made before the story (scans are python's)
    IS_SNAPSHOT = False
    # the rows of each table of the example
    ROW_COUNT = 1

    def setUp(self):
        self.exe = skip_unless_built(self)
        self.example = ExampleProject(row_count=self.ROW_COUNT, is_snapshot=self.IS_SNAPSHOT)
        self.addCleanup(self.example.close)
        self.prepare()
        self.copy = tempfile.mkdtemp(prefix='dmt-parity-')
        self.addCleanup(shutil.rmtree, self.copy, True)
        shutil.copytree(self.example.root, os.path.join(self.copy, 'ws'))
        self.rust_root = os.path.join(self.copy, 'ws')
        token = secrets.token_hex(8)
        env = dict(os.environ, DMT_DATA_DIR=os.path.join(self.copy, 'data'), DMT_PYTHON=sys.executable, DMT_BACKEND_DIR=BACKEND_DIR)
        self.process = subprocess.Popen([self.exe, 'serve', '--port', '0', '--token', token], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        for line in self.process.stdout:
            event = json.loads(line)
            if event['event'] == 'ready':
                self.url, self.token = event['url'], token
                break

        def stop():
            self.process.kill()
            self.process.wait()
            self.process.stdout.close()
        self.addCleanup(stop)

    def prepare(self) -> None:
        """what the workspace is made to hold before it is copied"""

    def rust(self, name: str, param: dict) -> dict:
        request = urllib.request.Request(f'{self.url}/api/{name}', data=json.dumps({**param, 'project': self.rust_root}).encode(), headers={'Content-Type': 'application/json', 'X-Dmt-Token': self.token})
        with urllib.request.urlopen(request, timeout=60) as answer:
            return json.loads(answer.read())

    def python(self, name: str, param: dict) -> dict:
        return json.loads(json.dumps(api_call(name, param, ApiContext(self.example.root))))

    # the ids each side made itself (the accounts of a pool), said as one name in both
    alias_python: dict = {}
    alias_rust: dict = {}

    def said(self, value, alias: dict, root: str):
        # the copy holds what was written before it was copied, naming the first workspace
        text = json.dumps(value).replace(root, '<workspace>').replace(self.example.root, '<workspace>')
        for made, name in alias.items():
            text = text.replace(made, name)
        return json.loads(text)

    def both(self, name: str, param: dict) -> dict:
        one, two = self.python(name, param), self.rust(name, param)
        for side, alias in ((one, self.alias_python), (two, self.alias_rust)):
            for index, made in enumerate(((side.get('data') or {}) if isinstance(side.get('data'), dict) else {}).get('createdList') or []):
                alias[made] = f'<made-{len(alias)}>'
        python_said, rust_said = normalized(self.said(one, self.alias_python, self.example.root)), normalized(self.said(two, self.alias_rust, self.rust_root))
        if python_said != rust_said and os.environ.get('DMT_PARITY_DUMP'):
            for side, said in (('python', python_said), ('rust', rust_said)):
                with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}.json'), 'w', encoding='utf-8') as f:
                    json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
        self.assertEqual(python_said, rust_said, f'{name} {param}')
        return one

    def test_a_story_of_connections_and_pools_leaves_the_same_answers_and_files(self):
        self.both('connection/method/list', {})
        self.both('connection/list', {})
        self.both('connection/create', {'id': 'c-one', 'url': 'https://one.example.invalid', 'auth': {'kind': 'basic', 'user': 'me'}, 'secret': {'password': 'p'}})
        self.both('connection/create', {'id': 'c-two', 'name': 'Two', 'url': 'https://two.example.invalid', 'option': {'pageSize': 100}})
        self.both('connection/create', {'id': 'c-bad', 'method': 'ftp'})
        self.both('connection/update', {'id': 'c-one', 'patch': {'description': 'the first', 'auth': {'tenant': 't'}, 'option': {'retryMax': 2}}})
        self.both('connection/update', {'id': 'c-one', 'patch': {'auth': {'password': 'in the clear'}}})
        self.both('connection/move', {'id': 'c-two', 'before': 'legacy-local'})
        self.both('connection/secret/set', {'id': 'c-two', 'secret': {'token': 't', 'password': ''}})
        self.both('connection/get', {'id': 'c-two'})
        self.both('connection/get', {'id': 'nobody'})
        self.both('connection/list', {})
        self.both('pool/create', {'id': 'p-one', 'database': 'cloud', 'connectionList': ['cloud-local'], 'workerPerConnection': 2})
        self.both('pool/create', {'id': 'p-bad', 'database': 'cloud', 'workerPerConnection': 99})
        self.both('pool/update', {'id': 'p-one', 'name': 'The pool'})
        self.both('pool/account/add', {'id': 'p-one', 'accountList': [{'user': 'a1', 'password': 'x'}, {'user': 'a1'}], 'template': 'cloud-local'})
        self.both('pool/get', {'id': 'p-one'})
        self.both('pool/list', {})
        self.both('connection/remove', {'id': 'cloud-local'})
        self.both('pool/remove', {'id': 'p-one'})
        self.both('connection/remove', {'id': 'c-two'})
        self.both('connection/takes-nothing', {})
        self.both('connection/get', {'id': 'c-one', 'nonsense': 1})
        # what each left on the disk, the ids each made itself said as one name
        python_files = self.said(workspace_files(self.example.root), self.alias_python, self.example.root)
        rust_files = self.said(workspace_files(self.rust_root), self.alias_rust, self.rust_root)
        self.assertEqual(python_files, rust_files)



class TestDatabases(TestConnectionsAndPools):
    IS_SNAPSHOT = True

    def prepare(self) -> None:
        # the canvas of the option sets a first database/get makes from their list (python's, with an id
        # of its own): made before the copy, so both copies have it
        for database in ('legacy', 'cloud'):
            self.assertEqual(self.python('database/get', {'id': database})['code'], 0)

    def test_a_story_of_connections_and_pools_leaves_the_same_answers_and_files(self):
        pass

    def test_a_story_of_databases_leaves_the_same_answers_and_files(self):
        self.both('database/list', {})
        self.both('database/get', {'id': 'legacy'})
        self.both('database/get', {'id': 'nobody'})
        self.both('database/create', {'id': 'd-one', 'description': 'a third', 'connection': 'cloud-local'})
        self.both('database/create', {'name': 'Named', 'id': 'd-two'})
        self.both('database/create', {'id': 'd-one'})
        self.both('database/create', {'id': 'Bad Id'})
        self.both('database/update', {'id': 'd-one', 'patch': {'note': 'kept', 'side': None}})
        self.both('database/update', {'id': 'd-one', 'patch': {'side': 'source'}})
        self.both('database/update', {'id': 'd-one', 'patch': {'api': 'tds'}})
        self.both('database/update', {'id': 'd-one', 'patch': {'nonsense': 1}})
        self.both('database/bind', {'id': 'd-two', 'connection': 'legacy-local'})
        self.both('database/connection/add', {'id': 'd-two', 'connectionList': ['legacy-local', 'nobody']})
        self.both('database/bind', {'id': 'd-two'})
        self.both('database/move', {'id': 'd-two', 'before': 'legacy'})
        self.both('database/move', {'id': 'legacy', 'after': 'cloud'})
        self.both('database/move', {'id': 'cloud', 'before': 'cloud'})
        self.both('database/list', {})
        self.both('pool/create', {'id': 'p-db', 'database': 'cloud', 'connectionList': ['cloud-local']})
        self.both('database/connection/remove', {'id': 'cloud', 'connection': 'cloud-local'})
        self.both('database/connection/remove', {'id': 'd-one', 'connection': 'cloud-local'})
        self.both('database/remove', {'id': 'legacy'})
        self.both('database/remove', {'id': 'legacy'})
        self.both('database/list', {})
        python_files = self.said(workspace_files(self.example.root), self.alias_python, self.example.root)
        python_files['message'] = self.message_story()
        rust_files = self.said(workspace_files(self.rust_root), self.alias_rust, self.rust_root)
        rust_files['message'] = self.message_story(is_rust=True)
        self.assertEqual(python_files, rust_files)

    def message_story(self, is_rust: bool = False) -> list:
        """the log of messages written by one side, then read by the other: the same lines"""
        call = self.rust if is_rust else self.python
        for title, param in (('first', {}), ('second', {'target': '/database/cloud', 'status': 'ok', 'content': [{'type': 'text', 'text': '日本'}]}), ('third', {'status': 'no'})):
            call('message/note', {'title': title, **param})
        call('message/note', {'title': 'under', 'thread': call('message/list', {})['data']['messageList'][0]['id']})
        out = [call('message/list', param)['data'] for param in ({}, {'target': '/database'}, {'limit': 1}, {'thread': 'x'})]
        out.append(call('message/stat', {})['data'])
        out.append(call('message/clear', {'keep': 2})['data'])
        out.append(call('message/list', {})['data'])
        return normalized(json.loads(json.dumps(out).replace(self.rust_root, '<workspace>').replace(self.example.root, '<workspace>')))




class TestAppConfig(TestConnectionsAndPools):
    def test_a_story_of_connections_and_pools_leaves_the_same_answers_and_files(self):
        pass

    def test_a_story_of_the_config_leaves_the_same_answers_and_files(self):
        self.both('app-config/get', {})
        self.both('app-config/set', {'key': 'example.isHidden', 'value': True})
        self.both('app-config/set', {'key': 'migPlan.rangeCount', 'value': 999})
        self.both('app-config/set', {'key': 'migPlan.rangeCount', 'value': 'many'})
        self.both('app-config/set', {'key': 'no.such', 'value': 1})
        self.both('app-config/layer/create', {'partition': 'shared', 'label': 'Team', 'name': 'team'})
        self.both('app-config/layer/create', {'partition': 'shared', 'label': 'Team', 'name': 'team'})
        self.both('app-config/layer/create', {'partition': 'nowhere'})
        self.both('app-config/layer/create', {'partition': 'local', 'order': 2})
        self.both('app-config/set', {'key': 'migPlan.rangeCount', 'value': 32, 'layer': 'shared.team'})
        self.both('app-config/set', {'key': 'example.isHidden', 'value': None})
        self.both('app-config/layer/update', {'layer': 'local.main', 'isDisabled': True})
        self.both('app-config/layer/update', {'layer': 'shared.team', 'label': 'The team', 'order': 1.5})
        self.both('app-config/layer/update', {'layer': 'nobody'})
        self.both('app-config/set', {'key': 'example.isHidden', 'value': False})
        self.both('app-config/get', {})
        self.assertEqual(config_files(self.example.root, self.example.root), config_files(self.rust_root, self.example.root))


RUN_KEY = {'runId': '<run>', 'round': '<run>', 'pid': '<pid>', 'requestCount': '<count>', 'stat': '<stat>'}
PROCESS = re.compile(r'\(process \d+\)')


def run_normalized(value):
    """what a run says without what each process makes its own: the id of the run, the process, and what its
    driver asked to read (a local database is read in one request by Rust where python asks a row at a time)"""
    if isinstance(value, dict):
        return {key: (RUN_KEY[key] if key in RUN_KEY and value[key] is not None else run_normalized(one)) for key, one in value.items()}
    if isinstance(value, list):
        return [run_normalized(one) for one in value]
    if isinstance(value, str):
        return PROCESS.sub('(process <pid>)', value)
    return value


def run_files(root: str) -> dict:
    """the run folders of a workspace: the journal (its events without times and ids of runs), what each
    prepare step decided, and, byte for byte, the index of each target and the outcome of every row"""
    out = {}
    base = os.path.join(root, 'run')
    for folder, _, name_list in os.walk(base):
        for name in sorted(name_list):
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, base).replace(os.sep, '/')
            with open(path, encoding='utf-8') as f:
                text = f.read()
            if name == 'journal.jsonl':
                out[relative] = run_normalized(normalized([json.loads(line) for line in text.splitlines() if line.strip()]))
            elif relative.split('/')[2] == 'prepare':
                out[relative] = normalized(json.loads(text))
            else:
                out[relative] = text
    return out


class TestCheckExecution(TestConnectionsAndPools):
    """an execution of the migration check made by python (its plan resolved and frozen), then run by each:
    the same batches, the same index of each target, the same outcome of every row, the same journal, receipts,
    report"""
    IS_SNAPSHOT = True
    ROW_COUNT = 30

    def prepare(self) -> None:
        import uuid
        from dmt.check.check_exec import exec_create
        from dmt.check.check_plan import plan_action_add, plan_create, plan_update
        from dmt.driver.local import local_store_open
        project = self.example.project
        # a code twice in the target (ambiguous), a row of no code in the source (not judged)
        cloud, legacy = local_store_open(project.path('local-db', 'cloud')), local_store_open(project.path('local-db', 'legacy'))
        twice = cloud.row_all('new_propertymaster')[0]
        cloud.bulk_insert('new_propertymaster', [{'new_propertymasterid': str(uuid.UUID(int=7)), 'new_code': twice['new_code'].lower(), 'new_name': 'the same code again'}])
        nameless = next(row for row in legacy.row_all('new_propertymaster') if row['new_code'] != twice['new_code'])
        legacy.bulk_insert('new_propertymaster', [{**nameless, 'new_propertymasterid': str(uuid.UUID(int=9)), 'new_code': '', 'new_name': ''}])
        plan = plan_create(project, mig_plan=self.example.plan_make())
        pid = plan['id']
        # one task at a time: the journal of a run in one order
        plan_update(project, pid, {'option': {'maxConcurrency': 1, 'batchSize': 7}})
        code, name = {'source': 'new_code', 'target': 'new_code'}, {'source': 'new_name', 'target': 'new_name'}
        same_name = {'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}
        pair = lambda source, target, **more: {'action': {'kind': 'row-compare', 'source': {'param': 'source', 'table': source}, 'target': {'param': 'target', 'table': target}, **more}}  # noqa: E731
        unit_list = legacy.row_all('new_unit')
        for add in (pair('new_propertymaster', 'new_propertymaster', identify={'from': 'inline', 'by': 'expression', 'expression': {'op': 'or', 'itemList': [code, {'op': 'not', 'itemList': [name]}]}}, column=same_name),
                    pair('new_propertymaster', 'new_propertymaster', identify={'from': 'inline', 'by': 'expression', 'expression': {'op': 'and', 'itemList': [code, name]}}, column=same_name),
                    pair('new_unit', 'new_room', filter={'column': 'new_layout', 'op': 'in', 'value': [1, 2]}),
                    pair('new_unit', 'new_room', rowSet={'idList': [one['new_unitid'] for one in unit_list[:5]] + ['00000000-0000-0000-0000-0000000000aa']}, batchSize=2),
                    pair('new_area', 'new_area', column=same_name, targetFilter={'column': 'new_name', 'op': 'contains', 'value': '改称'}),
                    {'action': {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'table': 'new_room'}, 'filter': {'column': 'new_layout', 'op': 'eq', 'value': 1}}}):
            plan_action_add(project, pid, add)
        self.exec_id = exec_create(project, pid, 'checked')['id']
        self.other_id = exec_create(project, pid, 'taken out')['id']

    def test_a_story_of_connections_and_pools_leaves_the_same_answers_and_files(self):
        pass

    def both(self, name: str, param: dict) -> dict:
        one, two = self.python(name, param), self.rust(name, param)
        self.assertEqual(run_normalized(normalized(self.said(one, {}, self.example.root))), run_normalized(normalized(self.said(two, {}, self.rust_root))), f'{name} {param}')
        return one

    def test_a_story_of_a_check_execution_leaves_the_same_answers_and_files(self):
        eid = self.exec_id
        self.both('check/action/kind/list', {})
        self.both('check/exec/list', {})
        self.both('check/exec/get', {'id': eid})
        self.both('check/exec/report', {'id': eid})
        self.both('check/exec/pause', {'id': eid})
        ran = self.both('check/exec/run', {'id': eid, 'isDetached': False})
        self.assertEqual(ran['data']['reason'], 'completed')
        # run by Rust itself, not passed on to its python
        journal = os.path.join(self.rust_root, 'run', 'real', eid, 'journal.jsonl')
        with open(journal, encoding='utf-8') as f:
            self.assertEqual([json.loads(line)['pid'] for line in f if '"run-start"' in line], [self.process.pid])
        got = self.both('check/exec/get', {'id': eid})['data']
        self.assertEqual(got['state'], 'complete')
        for action in got['actionList']:
            self.both('check/exec/receipt', {'id': eid, 'action': action['id']})
            self.both('check/exec/outcome/list', {'id': eid, 'action': action['id']})
            self.both('check/exec/outcome/list', {'id': eid, 'action': action['id'], 'outcomeList': ['missing', 'failed'], 'limit': 3, 'offset': 1})
            self.both('check/exec/outcome/list', {'id': eid, 'action': action['id'], 'outcome': 'same', 'batch': 1})
        self.assertTrue(any(action['count']['ambiguous'] for action in got['actionList']))
        self.assertTrue(any(action['count']['failed'] for action in got['actionList']))
        self.both('check/exec/receipt', {'id': eid, 'action': 'nothing'})
        self.both('check/exec/report', {'id': eid})
        self.both('check/exec/frozen', {'id': eid})
        self.both('check/exec/run', {'id': eid, 'isDetached': False})
        self.both('check/exec/update', {'id': eid, 'name': 'checked once', 'note': 'a note'})
        self.both('check/exec/update', {'id': eid, 'name': ' '})
        self.both('check/exec/remove', {'id': self.other_id})
        self.both('check/exec/get', {'id': self.other_id})
        self.both('check/exec/list', {})
        self.assertEqual(run_normalized(workspace_files(self.example.root)), run_normalized(workspace_files(self.rust_root)))
        python_run, rust_run = run_files(self.example.root), run_files(self.rust_root)
        self.assertEqual(sorted(python_run), sorted(rust_run))
        for path in python_run:
            self.assertEqual(python_run[path], rust_run[path], path)


class TestCheckExecutionGoneOn(TestCheckExecution):
    """a run python began that failed half way (a batch refused), gone on with by each: what python did is
    kept, what it did not is done, the journal of both runs told the same"""

    def prepare(self) -> None:
        from dmt.check import check_action
        from dmt.check.check_exec import CheckExec, exec_create
        from dmt.check.check_plan import plan_action_add, plan_create, plan_update
        project = self.example.project
        pid = plan_create(project, param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])['id']
        plan_action_add(project, pid, {'action': {'kind': 'row-compare', 'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'table': 'new_room'}}})
        plan_update(project, pid, {'option': {'batchSize': 20, 'maxConcurrency': 1, 'retryMax': 1}})
        self.exec_id = exec_create(project, pid, 'gone on')['id']
        real = check_action.RowCompare.batch_run

        def flaky(kind, spec, batch, env):
            if batch['index'] == 1:
                raise RuntimeError('the network went away')
            return real(kind, spec, batch, env)
        check_action.RowCompare.batch_run = flaky
        try:
            self.assertEqual(CheckExec(project, self.exec_id).run()['reason'], 'failed')
        finally:
            check_action.RowCompare.batch_run = real

    def test_a_story_of_a_check_execution_leaves_the_same_answers_and_files(self):
        pass

    def test_a_run_python_began_is_gone_on_with_by_both(self):
        eid = self.exec_id
        got = self.both('check/exec/get', {'id': eid})['data']
        self.assertEqual([batch['state'] for batch in got['actionList'][0]['batchList']], ['done', 'failed', 'pending'])
        self.both('check/exec/report', {'id': eid})
        self.assertEqual(self.both('check/exec/run', {'id': eid, 'isDetached': False})['data']['reason'], 'completed')
        self.both('check/exec/get', {'id': eid})
        self.both('check/exec/report', {'id': eid})
        self.assertEqual(run_normalized(workspace_files(self.example.root)), run_normalized(workspace_files(self.rust_root)))
        python_run, rust_run = run_files(self.example.root), run_files(self.rust_root)
        self.assertEqual(sorted(python_run), sorted(rust_run))
        for path in python_run:
            self.assertEqual(python_run[path], rust_run[path], path)

    def test_a_run_of_its_own_process(self):
        """run detached by Rust (its executable started again to run it): the same receipts as a run of python"""
        import time
        eid = self.exec_id
        self.assertEqual(self.python('check/exec/run', {'id': eid, 'isDetached': False})['data']['reason'], 'completed')
        started = self.rust('check/exec/run', {'id': eid})
        self.assertEqual((started['code'], started['data']['isDetached']), (0, True))
        # complete, and its report written (after the end of its run in the journal)
        for _ in range(300):
            if self.rust('check/exec/get', {'id': eid})['data']['hasReport']:
                break
            time.sleep(0.1)
        python_report, rust_report = (normalized(self.said(call('check/exec/report', {'id': eid}), {}, root)) for call, root in ((self.python, self.example.root), (self.rust, self.rust_root)))
        for report in (python_report, rust_report):
            report['data'].pop('processLog')
        self.assertEqual(run_normalized(python_report), run_normalized(rust_report))
        with open(os.path.join(self.rust_root, 'run', 'real', eid, 'run.log'), encoding='utf-8') as f:
            log = f.read()
        self.assertIn(f'check-exec run {eid}', log)
        self.assertIn('ended: completed', log)


class TestCheckExecutionWebApi(TestCheckExecution):
    """the two databases reached through the Web API (the mock of dmt/local/mock_webapi.py, a bearer token
    kept as a secret of the workspace): the same run by both"""

    def prepare(self) -> None:
        from dmt.check.check_exec import exec_create
        from dmt.check.check_plan import plan_create, plan_update
        from dmt.local.mock_webapi import MockServer
        from dmt.local.store import LocalDataverse
        project = self.example.project
        pid = plan_create(project, mig_plan=self.example.plan_make())['id']
        plan_update(project, pid, {'option': {'maxConcurrency': 1, 'batchSize': 9}})
        # the connections of the two databases reach them through the Web API from now on
        for database in ('legacy', 'cloud'):
            server = MockServer(LocalDataverse(project.path('local-db', database)), option={'token': f'token-{database}'}).start()
            self.addCleanup(server.stop)
            self.assertEqual(self.python('connection/update', {'id': f'{database}-local', 'patch': {'method': 'webapi', 'url': server.url, 'auth': {'kind': 'bearer'}}})['code'], 0)
            self.assertEqual(self.python('connection/secret/set', {'id': f'{database}-local', 'secret': {'token': f'token-{database}'}})['code'], 0)
        self.exec_id = exec_create(project, pid, 'through the web api')['id']

    def test_a_story_of_a_check_execution_leaves_the_same_answers_and_files(self):
        pass

    def test_a_run_through_the_web_api(self):
        eid = self.exec_id
        self.assertEqual(self.both('check/exec/run', {'id': eid, 'isDetached': False})['data']['reason'], 'completed')
        journal = os.path.join(self.rust_root, 'run', 'real', eid, 'journal.jsonl')
        with open(journal, encoding='utf-8') as f:
            self.assertEqual([json.loads(line)['pid'] for line in f if '"run-start"' in line], [self.process.pid])
        got = self.both('check/exec/get', {'id': eid})['data']
        self.assertEqual(got['state'], 'complete')
        self.assertEqual([one['connection'] for one in got['workerList']], ['legacy-local', 'cloud-local'])
        for action in got['actionList']:
            self.both('check/exec/receipt', {'id': eid, 'action': action['id']})
        self.both('check/exec/report', {'id': eid})
        python_run, rust_run = run_files(self.example.root), run_files(self.rust_root)
        self.assertEqual(sorted(python_run), sorted(rust_run))
        for path in python_run:
            self.assertEqual(python_run[path], rust_run[path], path)


class TestCheckPlan(TestConnectionsAndPools):
    """check plans made and changed by python, then read, named, put in order and taken out by each"""
    IS_SNAPSHOT = True

    def prepare(self) -> None:
        from dmt.check.check_plan import plan_create, plan_save, plan_update
        project = self.example.project
        database = [{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}]
        self.one = plan_create(project, name='One', param_list=database)['id']
        self.two = plan_create(project, name='Two', mig_plan=self.example.plan_make())['id']
        self.three = plan_create(project, name='Three', param_list=database)['id']
        plan_update(project, self.one, {'description': 'changed'})
        plan_save(project, self.one, is_new_version=True, note='the second')
        plan_update(project, self.one, {'note': 'not saved'})
        from dmt.check.check_plan import plan_action_add
        pair = lambda source, target, **more: {'action': {'kind': 'row-compare', 'source': {'param': 'source', 'table': source}, 'target': {'param': 'target', 'table': target}, **more}}  # noqa: E731
        code, name = {'source': 'new_code', 'target': 'new_code'}, {'source': 'new_name', 'target': 'new_name'}
        for add in (pair('new_propertymaster', 'new_propertymaster', identify={'from': 'inline', 'by': 'key', 'columnList': [code]},
                         column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}, {'source': 'new_gone', 'target': 'new_name'},
                                                                  {'source': 'new_code', 'target': 'new_code', 'compare': 'pipeline', 'stepList': [{'op': 'trim'}, {'op': 'upper'}]}]}),
                    pair('new_propertymaster', 'new_propertymaster', identify={'from': 'inline', 'by': 'expression', 'expression': {'op': 'or', 'itemList': [code, {'op': 'not', 'itemList': [name]}]}}),
                    pair('new_unit', 'new_room', filter={'column': 'new_layout', 'op': 'in', 'value': [1, 2]}, rowSet={'idList': ['00000000-0000-0000-0000-0000000000aa']}, batchSize=5),
                    pair('new_area', 'new_area', targetFilter={'column': 'new_nothing', 'op': 'eq', 'value': 1}),
                    pair('new_memberbasic', 'new_member', column={'from': 'inline', 'columnList': [
                        {'source': 'new_desiredmasterid', 'target': 'new_desiredmasterid', 'compare': 'lookup', 'lookup': {'by': 'name'}},
                        {'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'label'}},
                        {'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'from': 'inline', 'optionList': [{'source': 1, 'target': 10}], 'onMissing': 'keep'}}},
                        {'source': 'new_bonusplan', 'target': 'new_bonusplan', 'compare': 'ignore', 'reason': 'not now'}]}),
                    {'action': {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'table': 'new_room'}, 'filter': {'column': 'new_layout', 'op': 'eq', 'value': 1}}}):
            plan_action_add(project, self.three, add)

    def test_a_story_of_connections_and_pools_leaves_the_same_answers_and_files(self):
        pass

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        self.both('check/plan/list', {})
        self.both('check/plan/get', {'id': self.three})
        self.both('check/plan/get', {'id': self.one})
        self.both('check/plan/get', {'id': self.one, 'version': 'v1'})
        self.both('check/plan/get', {'id': self.one, 'version': 'v7'})
        self.both('check/plan/get', {'id': self.two})
        self.both('check/plan/get', {'id': 'nobody'})
        action_list = self.python('check/plan/get', {'id': self.three})['data']['actionList']
        self.both('check/plan/update', {'id': self.three, 'name': 'Three again', 'option': {'batchSize': 50}, 'actionIdList': [action_list[-1]['id'], 'nobody', action_list[0]['id']]})
        self.both('check/plan/update', {'id': self.three, 'option': {'batchSize': 0}})
        self.both('check/plan/update', {'id': self.three, 'option': {'nothing': 1}})
        self.both('check/plan/update', {'id': self.three, 'name': ' '})
        self.both('check/plan/save', {'id': self.three, 'isNewVersion': True, 'note': 'reordered'})
        self.both('check/plan/save', {'id': self.three, 'isNewVersion': True})
        self.both('check/plan/save', {'id': self.one})
        self.both('check/plan/update', {'id': self.one, 'note': 'again'})
        self.both('check/plan/version/checkout', {'id': self.one, 'version': 'v1'})
        self.both('check/plan/version/checkout', {'id': self.one, 'version': 'v1', 'isDiscarded': True})
        self.both('check/plan/update', {'id': self.one, 'description': 'once more'})
        self.both('check/plan/discard', {'id': self.one})
        self.both('check/plan/version/checkout', {'id': self.one, 'version': 'nothing'})
        self.both('check/plan/save', {'id': self.two})
        self.both('check/plan/version/list', {'id': self.one})
        self.both('check/plan/version/list', {'id': 'nobody'})
        self.both('check/plan/version/alias/set', {'id': self.one, 'version': 'v1', 'alias': 'first'})
        self.both('check/plan/version/alias/set', {'id': self.one, 'version': 'v2', 'alias': 'first'})
        self.both('check/plan/version/alias/set', {'id': self.one, 'version': 'first', 'alias': 'x' * 65})
        self.both('check/plan/version/alias/set', {'id': self.one, 'version': 'v9', 'alias': 'none'})
        self.both('check/plan/version/alias/set', {'id': self.one, 'version': 'first', 'alias': ''})
        self.both('check/plan/version/alias/set', {'id': self.one, 'version': 'v2', 'alias': 'second'})
        self.both('check/plan/version/list', {'id': self.one})
        self.both('check/plan/move', {'id': self.three, 'before': self.one})
        self.both('check/plan/move', {'id': self.one, 'after': self.two})
        self.both('check/plan/move', {'id': self.two})
        self.both('check/plan/move', {'id': self.two, 'before': self.two})
        self.both('check/plan/move', {'id': self.two, 'before': self.one, 'after': self.three})
        self.both('check/plan/move', {'id': 'nobody'})
        self.both('check/plan/list', {})
        self.both('check/plan/remove', {'id': self.three})
        self.both('check/plan/remove', {'id': self.three})
        self.both('check/plan/list', {})
        self.assertEqual(workspace_files(self.example.root), workspace_files(self.rust_root))


MADE_ID = re.compile(r'(?<![0-9a-z])(h[0-9a-z]{9})(?![0-9a-z])')


class MadeIdCase(TestCheckPlan):
    """a story in which each side makes ids of its own (actions, tables): an id neither workspace held before
    is said as one name in both, by the order each side first answers it"""

    def setUp(self):
        super().setUp()
        self.known = set(MADE_ID.findall(json.dumps(workspace_files(self.example.root))))
        self.made_python, self.made_rust = {}, {}

    @staticmethod
    def hash_put_aside(value):
        """what is hashed over the ids each side made itself (the revision of a plan, the hash of what a
        parameter reads with the plan's own tables) differs with them"""
        if isinstance(value, dict):
            return {key: ('<hash>' if key in ('hash', 'revision') and isinstance(one, str) else {each: '<hash>' for each in one} if key == 'versionByKey' and isinstance(one, dict)
                          else MadeIdCase.hash_put_aside(one)) for key, one in value.items()}
        if isinstance(value, list):
            return [MadeIdCase.hash_put_aside(one) for one in value]
        return value

    def made_aliased(self, value, made: dict):
        value = run_normalized(self.hash_put_aside(value))
        text = json.dumps(value)
        for found in MADE_ID.findall(text):
            if found not in self.known and found not in made:
                made[found] = f'<made-{len(made)}>'
        text = MADE_ID.sub(lambda found: made.get(found.group(1), found.group(1)), text)
        return json.loads(text)

    def rust_param(self, param):
        """a call to Rust naming what python made: the ids Rust made in their places"""
        rust_by_name = {name: made for made, name in self.made_rust.items()}
        return json.loads(MADE_ID.sub(lambda found: rust_by_name.get(self.made_python.get(found.group(1), ''), found.group(1)), json.dumps(param)))

    def both(self, name: str, param: dict) -> dict:
        one, two = self.python(name, param), self.rust(name, self.rust_param(param))
        python_said = self.made_aliased(normalized(self.said(one, {}, self.example.root)), self.made_python)
        rust_said = self.made_aliased(normalized(self.said(two, {}, self.rust_root)), self.made_rust)
        if python_said != rust_said and os.environ.get('DMT_PARITY_DUMP'):
            for side, said in (('python', python_said), ('rust', rust_said)):
                with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}.json'), 'w', encoding='utf-8') as f:
                    json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
        self.assertEqual(python_said, rust_said, f'{name} {param}')
        return one

    def files_same(self):
        self.assertEqual(self.made_aliased(normalized(workspace_files(self.example.root)), self.made_python), self.made_aliased(normalized(workspace_files(self.rust_root)), self.made_rust))


class TestCheckPlanAction(MadeIdCase):
    """the actions of a check plan added (pairs of tables with their rules proposed from the names, written whole),
    read, written again and taken out by each"""

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def test_a_story_of_parameters_and_plans_made(self):
        made = self.both('check/plan/create', {'name': 'Made', 'paramList': [{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud', 'workerPerConnection': 2}]})['data']
        self.both('check/plan/create', {})
        self.both('check/plan/create', {'paramList': [{'type': 'database', 'database': 'nobody'}]})
        self.both('check/plan/create', {'paramList': [{'type': 'nothing'}]})
        self.both('check/plan/create', {'paramList': [{'type': 'database', 'id': 'Bad Id'}]})
        self.both('check/plan/create', {'paramList': [{'type': 'database', 'database': 'legacy', 'connection': 'cloud-local'}]})
        self.both('check/plan/param/set', {'id': made['id'], 'param': {'type': 'database', 'database': 'legacy', 'label': 'more'}})
        self.both('check/plan/param/set', {'id': made['id'], 'param': {'id': 'target', 'type': 'database', 'database': None}})
        self.both('check/plan/param/set', {'id': made['id'], 'param': {'id': 'target', 'type': 'database', 'database': 'cloud', 'workerPerConnection': 99}})
        self.both('check/plan/param/set', {'id': made['id'], 'param': {'id': 'source', 'type': 'mig-plan'}})
        self.both('check/plan/param/remove', {'id': made['id'], 'param': 'database'})
        self.both('check/plan/param/remove', {'id': self.three, 'param': 'source'})
        self.both('check/plan/list', {})
        self.files_same()

    def test_a_story_of_actions_leaves_the_same_answers_and_files(self):
        pid = self.one
        source, target = lambda table: {'param': 'source', 'table': table}, lambda table: {'param': 'target', 'table': table}
        added = self.both('check/plan/action/add', {'id': pid, 'add': {'pairList': [{'source': source('new_memberbasic'), 'target': target('new_member')},
                                                                                    {'source': source('new_unit'), 'target': target('new_room')}]}})
        self.both('check/plan/action/add', {'id': pid, 'add': {'source': source('new_area'), 'target': target('new_area'), 'columnExcludeList': ['new_name']}})
        self.both('check/plan/action/add', {'id': pid, 'add': {'source': source('new_property'), 'target': {'param': 'target', 'copyOf': 'source'}, 'isColumnMatched': False}})
        self.both('check/plan/action/add', {'id': pid, 'add': {'source': source('new_nothing'), 'target': target('new_area')}})
        self.both('check/plan/action/add', {'id': pid, 'add': {'action': {'kind': 'row-compare', 'source': source('new_property'), 'target': target('new_estate'),
                                                                          'column': {'from': 'inline', 'columnList': [{'source': 'new_propertymasterid', 'target': 'new_propertymasterid', 'compare': 'lookup',
                                                                                                                       'lookup': {'by': 'record', 'match': {'source': 'new_code', 'target': 'new_code'}}}]}}}})
        self.both('check/plan/action/add', {'id': pid, 'add': {'action': {'kind': 'row-count', 'source': source('new_unit'), 'target': target('new_room'), 'rowSet': {'idList': ['x']}}}})
        self.both('check/plan/action/add', {'id': pid, 'add': {'pairList': []}})
        got = self.both('check/plan/get', {'id': pid})['data']
        aid = added['data']['addedList'][0]
        self.both('check/plan/action/get', {'id': pid, 'action': aid})
        action = self.both('check/plan/action/get', {'id': pid, 'action': aid})['data']['action']
        self.both('check/plan/action/set', {'id': pid, 'action': aid, 'data': {**action, 'name': 'members', 'filter': {'column': 'new_bonusplan', 'op': 'gt', 'value': 1},
                                                                                'identify': {'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_name', 'target': 'new_name'}]}}})
        self.both('check/plan/action/set', {'id': pid, 'action': aid, 'data': {**action, 'kind': 'nothing'}})
        self.both('check/plan/action/set', {'id': pid, 'action': 'nobody', 'data': action})
        self.both('check/plan/action/remove', {'id': pid, 'action': got['actionList'][-1]['id']})
        self.both('check/plan/action/remove', {'id': pid, 'action': 'nobody'})
        self.both('check/plan/action/get', {'id': pid, 'action': 'nobody'})
        self.both('check/plan/get', {'id': pid})
        self.both('check/plan/save', {'id': pid, 'isNewVersion': True})
        self.files_same()


class TestCheckPlanTable(MadeIdCase):
    """the tables of a check plan listed, taken in, changed, given versions, read at a version and taken out by each"""

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def test_a_story_of_tables_leaves_the_same_answers_and_files(self):
        pid = self.three
        self.both('check/plan/table/list', {'id': pid})
        self.both('check/plan/table/list', {'id': pid, 'param': 'source'})
        self.both('check/plan/table/list', {'id': pid, 'param': 'nobody'})
        self.both('check/plan/table/add', {'id': pid, 'param': 'target', 'copyFrom': {'param': 'target', 'table': 'new_unit'}})
        made = self.both('check/plan/table/add', {'id': pid, 'param': 'target', 'copyFrom': {'param': 'target', 'table': 'new_estate'}})['data']
        self.both('check/plan/table/add', {'id': pid, 'param': 'target', 'copyFrom': {'param': 'target', 'table': 'new_unit'}})
        self.both('check/plan/table/add', {'id': pid, 'param': 'target', 'copyFrom': {'table': made['id']}, 'logical': 'new_unit2', 'name': 'Copy', 'note': 'a copy'})
        self.both('check/plan/table/add', {'id': pid, 'param': 'source', 'copyFrom': {'database': 'cloud', 'table': 'new_member'}})
        self.both('check/plan/table/add', {'id': pid, 'param': 'source', 'copyFrom': {'definition': {'logical': 'new_made', 'name': 'Made', 'columnList': [{'logical': 'new_x', 'type': 'Picklist', 'choice': 'new_contactmethod'}]}, 'file': 'a.xlsx'}})
        self.both('check/plan/table/add', {'id': pid, 'param': 'source', 'logical': 'new_empty'})
        self.both('check/plan/table/add', {'id': pid, 'param': 'source'})
        self.both('check/plan/table/add', {'id': pid, 'param': 'nobody', 'logical': 'x'})
        self.both('check/plan/table/add', {'id': pid, 'param': 'source', 'copyFrom': {'param': 'source', 'table': 'new_nothing'}})
        tid = made['id']
        self.both('check/plan/table/get', {'id': pid, 'table': tid})
        self.both('check/plan/table/get', {'id': pid, 'table': tid, 'version': 2})
        self.both('check/plan/table/get', {'id': pid, 'table': 'new_area', 'param': 'source'})
        self.both('check/plan/table/get', {'id': pid, 'table': 'nothing', 'param': 'source'})
        self.both('check/plan/table/get', {'id': pid, 'table': 'nothing'})
        self.both('check/plan/table/set', {'id': pid, 'table': tid, 'patch': {'name': 'Units', 'note': 'renamed', 'entitySet': '', 'logical': 'new_units'}})
        self.both('check/plan/table/set', {'id': pid, 'table': tid, 'patch': {'logical': 'new_unit2'}})
        self.both('check/plan/table/set', {'id': pid, 'table': tid, 'patch': {'logical': '1bad'}})
        self.both('check/plan/table/set', {'id': pid, 'table': tid, 'patch': {'param': 'source'}})
        self.both('check/plan/table/set', {'id': pid, 'table': tid, 'patch': {'param': 'nobody'}})
        self.both('check/plan/table/column/set', {'id': pid, 'table': tid, 'data': {'logical': 'new_extra', 'name': 'Extra', 'type': 'String'}})
        self.both('check/plan/table/column/set', {'id': pid, 'table': tid, 'data': {'logical': 'new_extra2', 'type': 'Picklist', 'choice': 'new_layout'}, 'column': 'new_extra'})
        self.both('check/plan/table/column/set', {'id': pid, 'table': tid, 'data': {'logical': 'new_extra2', 'type': 'String'}})
        self.both('check/plan/table/column/set', {'id': pid, 'table': tid, 'data': {'logical': 'x', 'type': 'Nothing'}})
        self.both('check/plan/table/column/remove', {'id': pid, 'table': tid, 'column': 'new_extra2'})
        self.both('check/plan/table/column/remove', {'id': pid, 'table': tid, 'column': 'new_extra2'})
        used = next(one for one in self.python('check/plan/get', {'id': pid})['data']['tableList'] if one['actionList'])
        self.both('check/plan/table/version/add', {'id': pid, 'table': used['id'], 'note': 'again'})
        self.both('check/plan/table/version/add', {'id': pid, 'table': used['id'], 'isRead': True, 'isMoved': True})
        self.both('check/plan/table/use', {'id': pid, 'table': used['id'], 'version': 1})
        self.both('check/plan/table/use', {'id': pid, 'table': used['id'], 'version': 'v9'})
        self.both('check/plan/table/remove', {'id': pid, 'table': used['id']})
        self.both('check/plan/table/remove', {'id': pid, 'table': tid})
        self.both('check/plan/choice/copy', {'id': pid, 'param': 'target', 'choiceList': ['new_preferredcontact', 'nothing']})
        self.both('check/plan/choice/copy', {'id': pid, 'param': 'nobody', 'choiceList': []})
        self.both('check/plan/get', {'id': pid})
        self.files_same()


class TestCheckPlanDepend(MadeIdCase):
    """what the actions of a check plan depend on pointed elsewhere, accepted and dropped, and the option set maps
    of the plan made and taken out, by each"""

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def test_a_story_of_dependencies_and_maps(self):
        pid = self.three
        plan = self.python('check/plan/get', {'id': pid})['data']
        table = next(one for one in plan['tableList'] if one['actionList'] and one['logical'] == 'new_propertymaster')
        self.both('check/plan/table/column/set', {'id': pid, 'table': table['id'], 'data': {'logical': 'new_code', 'name': 'Code', 'type': 'Memo'}, 'column': 'new_code'})
        self.both('check/plan/get', {'id': pid})
        self.both('check/plan/depend/accept', {'id': pid, 'table': table['id']})
        self.both('check/plan/table/column/set', {'id': pid, 'table': table['id'], 'data': {'logical': 'new_code2', 'type': 'String'}, 'column': 'new_code'})
        self.both('check/plan/depend/rebind', {'id': pid, 'table': table['id'], 'column': 'new_code', 'to': 'new_code2'})
        self.both('check/plan/depend/rebind', {'id': pid, 'table': table['id'], 'column': 'new_nothing', 'to': 'x'})
        self.both('check/plan/depend/rebind', {'id': pid, 'table': table['id'], 'column': 'new_code'})
        self.both('check/plan/depend/rebind', {'id': pid, 'table': table['id'], 'side': 'middle'})
        self.both('check/plan/depend/rebind', {'id': pid, 'table': 'nothing'})
        self.both('check/plan/table/version/add', {'id': pid, 'table': table['id']})
        self.both('check/plan/depend/rebind', {'id': pid, 'table': table['id'], 'version': 2})
        self.both('check/plan/depend/rebind', {'id': pid, 'table': table['id'], 'to': 'nothing'})
        self.both('check/plan/depend/drop', {'id': pid, 'table': table['id'], 'column': 'new_name'})
        self.both('check/plan/depend/drop', {'id': pid, 'table': table['id'], 'column': 'new_code2'})
        self.both('check/plan/depend/accept', {'id': pid})
        self.both('check/plan/choice/get', {'id': pid, 'param': 'source', 'choice': 'new_contactmethod'})
        self.both('check/plan/choice/get', {'id': pid, 'param': 'source', 'choice': 'nothing'})
        proposed = self.both('check/plan/choice/propose', {'id': pid, 'source': {'param': 'source', 'choice': 'new_contactmethod'}, 'target': {'param': 'target', 'choice': 'new_preferredcontact'}})['data']
        self.both('check/plan/choice/set', {'id': pid, 'map': proposed})
        self.both('check/plan/choice/set', {'id': pid, 'map': {**proposed, 'name': 'Contact', 'onMissing': 'keep', 'optionList': [{'source': 1, 'target': 99}]}, 'key': 'contact'})
        self.both('check/plan/choice/set', {'id': pid, 'map': {**proposed, 'onMissing': 'never'}})
        self.both('check/plan/choice/set', {'id': pid, 'map': proposed, 'key': 'Bad Key'})
        self.both('check/plan/get', {'id': pid})
        self.both('check/plan/choice/remove', {'id': pid, 'key': 'contact'})
        self.both('check/plan/choice/remove', {'id': pid, 'key': 'nothing'})
        self.files_same()


class TestCheckExecMade(MadeIdCase):
    """executions made of a check plan by each (the plan frozen, its version kept as it was), then run"""

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def test_a_story_of_executions_made(self):
        self.both('check/plan/save', {'id': self.three, 'isNewVersion': True, 'note': 'to run'})
        made = self.both('check/exec/create', {'plan': self.three, 'name': ''})['data']
        self.both('check/plan/version/list', {'id': self.three})
        self.both('check/plan/update', {'id': self.three, 'note': 'changed since'})
        self.both('check/exec/create', {'plan': self.three, 'name': 'unsaved'})
        self.both('check/exec/create', {'plan': self.one})
        self.both('check/exec/create', {'plan': self.two})
        self.both('check/exec/create', {'plan': 'nobody'})
        self.both('check/exec/list', {})
        self.both('check/exec/frozen', {'id': made['id']})
        self.both('check/exec/run', {'id': made['id'], 'isDetached': False})
        self.both('check/exec/get', {'id': made['id']})
        self.both('check/exec/report', {'id': made['id']})
        self.both('check/plan/save', {'id': self.three})
        self.files_same()


class TestCheckActionRun(MadeIdCase):
    """an action run as the function it is, nothing kept, by each: whole, and its first rows alone"""
    ROW_COUNT = 12

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def test_actions_run_alone(self):
        pid = self.three
        for action in self.python('check/plan/get', {'id': pid})['data']['actionList']:
            self.both('check/plan/action/run', {'id': pid, 'action': action['id']})
            self.both('check/plan/action/run', {'id': pid, 'action': action['id'], 'rowMax': 3})
        self.both('check/plan/action/run', {'id': pid, 'action': 'nobody'})
        param_list = [{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}]
        spec = {'paramList': param_list, 'option': {'sampleMax': 2}, 'action': {'kind': 'row-compare', 'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_area'},
                                                                              'column': {'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name'}]}}}
        self.both('check/action/run', {'spec': spec})
        self.both('check/action/run', {'spec': spec, 'rowMax': 1})
        self.both('check/action/run', {'spec': {**spec, 'action': {**spec['action'], 'kind': 'row-count'}}})
        self.both('check/action/run', {'spec': {**spec, 'action': {**spec['action'], 'target': {'param': 'target', 'table': 'new_nothing'}}}})
        self.both('check/action/run', {'spec': {'paramList': param_list[:1], 'action': spec['action']}})
        self.files_same()


class TestCheckDerive(MadeIdCase):
    """executions derived from one run by each: what would be made, made, run"""
    ROW_COUNT = 30

    def prepare(self) -> None:
        TestCheckExecution.prepare(self)
        self.assertEqual(self.python('check/exec/run', {'id': self.exec_id, 'isDetached': False})['data']['reason'], 'completed')

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def test_executions_derived(self):
        eid = self.exec_id
        action_list = self.python('check/exec/get', {'id': eid})['data']['actionList']
        self.both('check/exec/derive', {'id': eid, 'isPreview': True})
        self.both('check/exec/derive', {'id': eid, 'isPreview': True, 'outcomeList': ['same']})
        self.both('check/exec/derive', {'id': eid, 'isPreview': True, 'outcomeList': []})
        self.both('check/exec/derive', {'id': eid, 'isPreview': True, 'outcomeList': ['nothing']})
        self.both('check/exec/derive', {'id': eid, 'isPreview': True, 'actionList': ['nobody']})
        self.both('check/exec/derive', {'id': eid, 'isPreview': True, 'actionList': [action_list[0]['id']]})
        made = self.both('check/exec/derive', {'id': eid})['data']
        self.both('check/exec/derive', {'id': eid, 'outcomeList': ['missing'], 'name': 'the missing ones'})
        self.both('check/exec/derive', {'id': self.other_id})
        self.both('check/exec/run', {'id': made['id'], 'isDetached': False})
        self.both('check/exec/get', {'id': made['id']})
        self.both('check/exec/report', {'id': made['id']})
        self.both('check/exec/derive', {'id': made['id']})
        self.both('check/exec/list', {})
        self.files_same()


class TestCheckPlanCompare(MadeIdCase):
    """two versions of a check plan compared by each: as lines of their text, its actions matched one to one,
    a change of spacing alone said apart; the versions named by number, alias, unsaved, or left to choose"""

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def test_versions_compared(self):
        pid = self.three
        compare = lambda **more: self.both('check/plan/version/compare', {'id': pid, **more})  # noqa: E731
        compare()
        self.both('check/plan/save', {'id': pid, 'isNewVersion': True, 'note': 'its actions'})
        compare()
        action_list = self.python('check/plan/get', {'id': pid})['data']['actionList']
        first = self.python('check/plan/action/get', {'id': pid, 'action': action_list[0]['id']})['data']['action']
        self.both('check/plan/action/set', {'id': pid, 'action': action_list[0]['id'], 'data': {
            **first, 'name': 'codes and names', 'column': {'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'pipeline', 'stepList': [{'op': 'trim'}]},
                                                                                         {'source': 'new_code', 'target': 'new_code', 'compare': 'same'}]}}})
        self.both('check/plan/action/remove', {'id': pid, 'action': action_list[2]['id']})
        self.both('check/plan/update', {'id': pid, 'description': 'line one\nline two\n', 'actionIdList': [one['id'] for one in reversed(action_list)]})
        compare()
        compare(context=None)
        compare(context=0)
        compare(context=-1)
        self.both('check/plan/save', {'id': pid, 'isNewVersion': True, 'note': 'changed'})
        self.both('check/plan/update', {'id': pid, 'description': 'line one\n  line  two\n\n'})
        compare()
        compare(before='v1', after='v3')
        compare(before='unsaved', after='v2')
        compare(before='v2')
        compare(after='v1')
        compare(after='v9')
        compare(before='nothing')
        self.both('check/plan/version/alias/set', {'id': pid, 'version': 'v2', 'alias': 'with actions'})
        compare(before='with actions', after='unsaved')
        self.both('check/plan/version/compare', {'id': 'nobody'})
        self.both('check/plan/version/compare', {'id': self.one})
        self.both('check/plan/version/compare', {'id': self.one, 'before': 'v1', 'after': 'v2'})
        self.both('check/plan/version/compare', {'id': self.two})
        self.files_same()


def pack_contents(path: str) -> dict:
    """what a pack holds, read: each YAML or JSON file as its data, a zip inside it as what it holds, any
    other file as its text"""
    import io
    import zipfile
    import yaml

    def read(archive) -> dict:
        out = {}
        for name in archive.namelist():
            data = archive.read(name)
            if name.endswith('.zip'):
                out[name] = read(zipfile.ZipFile(io.BytesIO(data)))
            elif name.endswith('.yaml'):
                found = yaml.safe_load(data)
                if name == 'lock.yaml':
                    # the hashes of files holding the times they were written: what each lists, of what
                    found = {**found, 'fileList': [one['path'] for one in found['fileList']], 'packHash': '<hash>'}
                out[name] = {'header': [line for line in data.decode('utf-8').splitlines() if line.startswith('#')], 'data': found}
            else:
                out[name] = data.decode('utf-8')
        return out
    with zipfile.ZipFile(path) as archive:
        return {'order': archive.namelist(), **read(archive)}


class TestCheckReport(MadeIdCase):
    """reports of an execution written by each as packs (to a path, for a browser, locked), the same files in
    them; reports read from files (imported, opened as External) listed, read, their rows read, taken out"""
    ROW_COUNT = 30
    # what differs by the bytes of a zip, and what is hashed over its times
    PACK_KEY = ('size', 'packHash', 'packHashLocked', 'lockTime')

    def prepare(self) -> None:
        TestCheckExecution.prepare(self)
        self.assertEqual(self.python('check/exec/run', {'id': self.exec_id, 'isDetached': False})['data']['reason'], 'completed')
        self.out = tempfile.mkdtemp(prefix='dmt-report-')
        self.addCleanup(shutil.rmtree, self.out, True)
        written = {}
        for name, more in (('whole', {'isPlan': True, 'isExec': True}), ('alone', {'container': 'yaml'}), ('opened', {'isExec': True})):
            written[name] = os.path.join(self.out, f'{name}.zip')
            self.python('check/exec/export', {'id': self.exec_id, 'path': written[name], **more})
        self.whole_key = self.python('pack/import', {'path': written['whole'], 'toolList': ['check']})['data']['importedList'][0]['id']
        self.alone_key = self.python('pack/import', {'path': written['alone'], 'toolList': ['check']})['data']['importedList'][0]['id']
        self.opened = written['opened']
        self.opened_key = self.python('file/open', {'path': self.opened, 'tool': 'check'})['data']['key']

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def pack_said(self, value):
        if isinstance(value, dict):
            return {key: '<pack>' if key in self.PACK_KEY and value[key] else self.pack_said(one) for key, one in value.items()}
        if isinstance(value, list):
            return [self.pack_said(one) for one in value]
        return value

    def export_both(self, param: dict, name: str = '') -> None:
        """a report written by each: to a file of its own (name), or for a browser; the answers, and what the
        packs hold, the same"""
        said, pack = {}, {}
        for side, call, root, made in (('python', self.python, self.example.root, self.made_python), ('rust', self.rust, self.rust_root, self.made_rust)):
            folder = os.path.join(self.out, side)
            os.makedirs(folder, exist_ok=True)
            answer = call('check/exec/export', {**param, **({'path': os.path.join(folder, name)} if name else {})})
            path = (answer.get('data') or {}).get('path') or ((answer.get('data') or {}).get('exportId') and os.path.join(root, 'export', 'pack', answer['data']['exportId'] + '.zip'))
            said[side] = self.made_aliased(self.pack_said(normalized(json.loads(json.dumps(answer).replace(os.path.realpath(folder), '<out>').replace(folder, '<out>')))), made)
            pack[side] = self.made_aliased(normalized(pack_contents(path)), made) if path else None
        self.assertEqual(said['python'], said['rust'], f'check/exec/export {param} {name}')
        self.assertEqual(pack['python'], pack['rust'], f'the pack of {param} {name}')

    def test_reports_written_and_read(self):
        eid = self.exec_id
        self.both('check/exec/export/size', {'id': eid})
        self.both('check/exec/export/size', {'id': 'nobody'})
        self.both('check/report/list', {})
        for key in (self.whole_key, self.alone_key, self.opened_key, 'nobody'):
            self.both('check/report/get', {'key': key})
            self.both('check/report/plan', {'key': key})
            self.both('check/report/exec', {'key': key})
        for action in self.python('check/report/exec', {'key': self.whole_key})['data']['view']['actionList']:
            for key in (self.whole_key, self.alone_key):
                self.both('check/report/receipt', {'key': key, 'action': action['id']})
                self.both('check/report/outcome/list', {'key': key, 'action': action['id']})
            self.both('check/report/outcome/list', {'key': self.whole_key, 'action': action['id'], 'outcomeList': ['missing', 'failed'], 'limit': 3, 'offset': 1})
            self.both('check/report/outcome/list', {'key': self.opened_key, 'action': action['id'], 'outcome': 'same', 'batch': 1})
        self.both('check/report/receipt', {'key': self.whole_key, 'action': 'nothing'})
        self.both('check/report/outcome/list', {'key': self.whole_key, 'action': 'nothing'})
        self.export_both({'id': eid, 'isPlan': True, 'isExec': True}, 'whole.zip')
        self.export_both({'id': eid, 'isPlan': True, 'isExec': True}, 'whole.zip')
        self.export_both({'id': eid, 'container': 'yaml'}, 'alone.yaml')
        self.export_both({'id': eid, 'container': 'yaml', 'isExec': True, 'isLocked': True}, 'locked')
        self.export_both({'id': eid, 'isPlan': True})
        self.export_both({'id': eid, 'fileName': 'checked units'})
        self.export_both({'id': eid, 'fileName': 'a/b'})
        self.export_both({'id': eid, 'container': 'nothing'})
        self.export_both({'id': 'nobody'})
        self.both('check/exec/export', {'id': eid, 'path': self.opened})
        self.both('check/report/remove', {'key': self.alone_key})
        self.both('check/report/remove', {'key': self.opened_key})
        self.both('check/report/remove', {'key': 'nobody'})
        self.both('check/report/list', {})
        self.files_same()
        self.assertEqual(sorted(run_files(self.example.root)), sorted(run_files(self.rust_root)))


def config_files(root: str, said_root: str) -> dict:
    """the items of the config object, read by python: kind, partition, name, data, notes of its versions"""
    from dmt.core.app_config import AppConfig
    from dmt.core.project import Project
    obj = AppConfig(Project(root)).obj
    out = {}
    for record in obj.asset_list:
        out[record['key']] = {'kind': record.get('kind'), 'partition': record.get('partition'), 'name': record.get('name'), 'pathList': record.get('pathList'),
                              'data': obj.data_of(record['key']), 'noteList': [one['note'] for one in obj.version_list_of(record['key'])]}
    return out


if __name__ == '__main__':
    unittest.main()
