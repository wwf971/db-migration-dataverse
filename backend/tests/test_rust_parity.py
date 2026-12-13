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

    # the ids each side makes: python's (id_new)
    MADE_PATTERN = MADE_ID

    def setUp(self):
        super().setUp()
        self.known = set(self.MADE_PATTERN.findall(json.dumps(workspace_files(self.example.root))))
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
        for found in self.MADE_PATTERN.findall(text):
            if found not in self.known and found not in made:
                made[found] = f'<made-{len(made)}>'
        text = self.MADE_PATTERN.sub(lambda found: made.get(found.group(1), found.group(1)), text)
        return json.loads(text)

    def rust_param(self, param):
        """a call to Rust naming what python made: the ids Rust made in their places"""
        rust_by_name = {name: made for made, name in self.made_rust.items()}
        return json.loads(self.MADE_PATTERN.sub(lambda found: rust_by_name.get(self.made_python.get(found.group(1), ''), found.group(1)), json.dumps(param)))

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


def sql_corpus(limit: int = 3000) -> list:
    """SQL texts to hold the two translations to each other: those the tests of the tool translate and
    convert, the examples, and each of them cut short and with a word taken out (what is not SQL, read
    as far as it goes)"""
    import ast
    import random
    from dmt.sql2fetchxml.example import example_list
    found = []
    for name in ('test_sql2fetchxml.py', 'test_sql2fetchxml_tsql.py', 'test_tsql2csharp.py', 'test_tsql2javascript.py'):
        with open(os.path.join(os.path.dirname(__file__), name), encoding='utf-8') as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(r'\b(SELECT|select|DECLARE|WITH)\b', node.value) and len(node.value) < 4000:
                found.append(node.value)
    found.extend(one['sql'] for one in example_list())
    base = list(dict.fromkeys(found))
    rng = random.Random(7)
    more = []
    for text in base:
        cut_list = [match.start() for match in re.finditer(r'\s+|[(),.=<>]', text)]
        for at in rng.sample(cut_list, min(6, len(cut_list))):
            more.append(text[:at])
        word_list = re.split(r'(\s+)', text)
        for _ in range(3):
            if len(word_list) > 2:
                index = rng.randrange(0, len(word_list), 2)
                more.append(''.join(word_list[:index] + word_list[index + 1:]))
        more.append(text.replace("'", '', 1))
        more.append(text + ' )')
    out = list(dict.fromkeys(base + more + ['', '   ', '/* never ends', "SELECT 'x", 'SELECT [a FROM b', 'SELECT $ FROM t', 'SELECT a FROM t WHERE a = N\'日本\'', 'SELECT 0x1F, 1.5e3, .5 FROM t']))
    return out[:limit]


class TestSql2FetchXmlTranslate(TestConnectionsAndPools):
    """the translation of SQL to FetchXML by each: every text the tests of the tool hold, the examples, and
    each cut short or with a word taken out, the same answer (the query, every problem where it stands);
    with a database whose names were read, the same names looked up"""
    IS_SNAPSHOT = True

    def test_a_story_of_connections_and_pools_leaves_the_same_answers_and_files(self):
        pass

    def test_texts_translated_alike(self):
        self.both('sql2fetchxml/example/list', {})
        self.both('sql2fetchxml/example/list', {'target': 'javascript'})
        self.both('sql2fetchxml/runtime/list', {})
        corpus = sql_corpus()
        self.assertGreater(len(corpus), 500)
        for text in corpus:
            self.both('sql2fetchxml/translate', {'sql': text})
        for text in corpus[:200]:
            self.both('sql2fetchxml/translate', {'sql': text, 'database': 'cloud'})
        self.both('sql2fetchxml/translate', {'sql': 'SELECT name FROM new_area', 'database': 'nobody'})


def folder_bytes(root: str) -> dict:
    """every file under a folder, by its path there: its bytes"""
    out = {}
    for base, _, name_list in os.walk(root):
        for name in name_list:
            with open(os.path.join(base, name), 'rb') as stream:
                out[os.path.relpath(os.path.join(base, name), root)] = stream.read()
    return out


class TestSql2FetchXmlConvert(TestSql2FetchXmlTranslate):
    """T-SQL converted to programs by each, C# and JavaScript: the plan, every file of the program, every
    problem where it stands; the program written as a folder and as a zip, the same files in both"""

    def test_texts_translated_alike(self):
        pass

    def zip_files(self, answer: dict) -> dict:
        import base64
        import io
        import zipfile
        data = (answer.get('data') or {}).get('base64')
        if not data:
            return answer
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(data))) as archive:
            return {**answer, 'data': {**answer['data'], 'base64': {name: archive.read(name).decode('utf-8-sig') for name in archive.namelist()}}}

    def test_texts_converted_alike(self):
        corpus = sql_corpus()
        option_list = [None, {'isKeyedRead': False}, {'isLinkMany': True, 'linkEntityMax': 2}, {'inputList': ['@from', 'to']}, {'bogus': 1}]
        for index, text in enumerate(corpus[:600]):
            for language, extra in (('csharp', {'sdk': 'xrm-tooling'}), ('javascript', {'runtime': 'node-webapi'})):
                option = option_list[index % len(option_list)] or (extra if index % 7 == 0 else None)
                self.both(f'sql2fetchxml/tsql2{language}/convert', {'sql': text, 'name': ['', 'Survey by question', '9lives'][index % 3], 'option': option})
        example = next(one for one in corpus if 'DECLARE' in one.upper())
        for language in ('csharp', 'javascript'):
            self.both(f'sql2fetchxml/tsql2{language}/convert', {'sql': example, 'database': 'cloud'})
            python, rust = self.python(f'sql2fetchxml/tsql2{language}/zip', {'sql': example, 'name': 'Zipped'}), self.rust(f'sql2fetchxml/tsql2{language}/zip', {'sql': example, 'name': 'Zipped'})
            self.assertEqual(self.zip_files(python), self.zip_files(rust))
            self.both(f'sql2fetchxml/tsql2{language}/zip', {'sql': 'select 1 +'})
            folder = {}
            for side, call in (('python', self.python), ('rust', self.rust)):
                folder[side] = tempfile.mkdtemp(prefix=f'dmt-export-{side}-')
                self.addCleanup(shutil.rmtree, folder[side], True)
                answer = call(f'sql2fetchxml/tsql2{language}/export', {'sql': example, 'name': 'Exported', 'dir': folder[side]})
                self.assertEqual(answer['data']['fileCount'], len([1 for _, _, name_list in os.walk(folder[side]) for _ in name_list]))
            self.assertEqual(folder_bytes(folder['python']), folder_bytes(folder['rust']))
            self.both(f'sql2fetchxml/tsql2{language}/export', {'sql': example, 'dir': os.path.join(folder['python'], 'nowhere')})


def s2f_object_files(root: str) -> dict:
    """what the queries kept leave in their frontend object, read by python: its name, type and entry, and
    of each item its kind, place and versions (each its note, its text, whether it is the head), the ids of
    folders left out; the file of the project naming the object"""
    from dmt.core.project import Project
    from dmt.sql2fetchxml.query_store import QueryStore
    from dmt.util.fileio import yaml_read
    obj = QueryStore(Project(root)).obj
    if not obj:
        return {}
    with open(os.path.join(root, 'dmt-project.yaml'), encoding='utf-8') as f:
        project_text = f.read()
    out = {'name': obj.name, 'type': obj.type_id, 'metadata': obj.entry.get('metadata') or {}, 'projectFile': project_text}
    for record in obj.asset_list:
        folder = obj.item_dir_of(record['itemId'])
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}
        version_list = []
        for one in meta.get('versionList') or []:
            file = os.path.join(folder, f'{one["versionId"]}.{meta.get("fileExt") or "sql"}')
            with open(file, encoding='utf-8') as f:
                version_list.append({'versionId': one['versionId'], 'note': one.get('note') or '', 'text': f.read(), 'size': one.get('size'),
                                     'isHead': one['versionId'] == meta.get('versionIdHead'), 'prev': one.get('versionIdPrevList') or []})
        out[record['key']] = {'kind': record.get('kind'), 'partition': record.get('partition'), 'name': record.get('name'), 'pathList': record.get('pathList'),
                              'place': os.path.basename(os.path.dirname(folder)), 'fileExt': meta.get('fileExt'), 'isDeleted': bool(meta.get('isDeleted')),
                              'versionList': version_list}
    return out


class TestSql2FetchXmlStore(MadeIdCase):
    """the queries kept, the T-SQL texts, their groups and their tree, and the graph of them, by each: every
    answer the same and the same frontend object left (its entry, every item, every version's text and note)"""
    # the ids of the frontend object, its items and their versions are react-doc's in Rust (ms_48: eleven
    # characters of base 36), python's id_new in python
    MADE_PATTERN = re.compile(r'(?<![0-9a-z])(h[0-9a-z]{9}|[w-z][0-9a-z]{10})(?![0-9a-z])')

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def object_same(self):
        python = self.made_aliased(normalized(self.said(s2f_object_files(self.example.root), {}, self.example.root)), self.made_python)
        rust = self.made_aliased(normalized(self.said(s2f_object_files(self.rust_root), {}, self.rust_root)), self.made_rust)
        if python != rust and os.environ.get('DMT_PARITY_DUMP'):
            for side, said in (('python', python), ('rust', rust)):
                with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}-object.json'), 'w', encoding='utf-8') as f:
                    json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
        self.assertEqual(python, rust)

    def test_queries_texts_groups_and_the_graph(self):
        # nothing kept yet: no object
        self.both('sql2fetchxml/query/list', {})
        self.both('sql2fetchxml/tsql/list', {})
        self.both('sql2fetchxml/graph', {})
        self.both('sql2fetchxml/query/get', {'id': 'nobody'})
        self.both('sql2fetchxml/query/create', {'target': 'cobol'})
        self.both('sql2fetchxml/query/create', {'target': None})
        self.assertEqual(s2f_object_files(self.rust_root), {})
        # queries of each target, with and without a text, a name, options, metadata, a database
        one = self.both('sql2fetchxml/query/create', {'sql': 'SELECT name FROM account', 'name': 'Accounts'})['data']
        two = self.both('sql2fetchxml/query/create', {})['data']
        three = self.both('sql2fetchxml/query/create', {'target': 'csharp', 'csharpOption': {'sdk': 'xrm-tooling', 'isKeyedRead': True}, 'description': 'a program'})['data']
        four = self.both('sql2fetchxml/query/create', {'target': 'javascript', 'javascriptOption': {'isLinkMany': True}, 'metadata': {'owner': 'me', 'n': [1, 2]}, 'database': 'cloud'})['data']
        self.both('sql2fetchxml/query/create', {'metadata': {' ': 1}})
        self.both('sql2fetchxml/query/create', {'metadata': [1]})
        self.both('sql2fetchxml/query/create', {'group': 'nobody'})
        self.both('sql2fetchxml/query/create', {'database': 'nobody'})
        self.both('sql2fetchxml/query/create', {'target': 'csharp', 'csharpOption': {'bogus': 1}})
        self.both('sql2fetchxml/query/create', {'sql': 12})
        self.both('sql2fetchxml/query/create', {'source': {'tsql': 'nobody', 'version': 'v1'}})
        self.both('sql2fetchxml/query/list', {})
        # their texts changed: a version each time it differs, with a note
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'sql': 'SELECT name, accountnumber FROM account', 'note': 'more'})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'sql': 'SELECT name, accountnumber FROM account', 'note': 'same'})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'sql': 'SELECT accountnumber FROM account WHERE name = \'x\''})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'name': 'Accounts again', 'description': 'all of them', 'metadata': {'k': 'v'}, 'database': 'legacy'})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'database': None})
        self.both('sql2fetchxml/query/update', {'id': two['id'], 'target': 'csharp', 'csharpOption': {'sdk': 'dataverse-client'}})
        self.both('sql2fetchxml/query/update', {'id': three['id'], 'csharpOption': {'isKeyedRead': False, 'linkEntityMax': 3}})
        self.both('sql2fetchxml/query/update', {'id': four['id'], 'javascriptOption': None})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'bogus': 1})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'target': 'nothing'})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'sql': None})
        self.both('sql2fetchxml/query/update', {'id': 'nobody', 'name': 'x'})
        # the versions of a query
        version_list = self.both('sql2fetchxml/query/version/list', {'id': one['id']})['data']['versionList']
        self.assertEqual(len(version_list), 3)
        self.both('sql2fetchxml/query/get', {'id': one['id'], 'version': version_list[-1]['versionId']})
        self.both('sql2fetchxml/query/get', {'id': one['id'], 'version': 'nothing'})
        self.both('sql2fetchxml/query/head/set', {'id': one['id'], 'version': version_list[1]['versionId']})
        self.both('sql2fetchxml/query/head/set', {'id': one['id'], 'version': 'nothing'})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'sql': 'SELECT name FROM account ORDER BY name', 'note': 'from the second'})
        self.both('sql2fetchxml/query/version/remove', {'id': one['id'], 'version': version_list[1]['versionId']})
        self.both('sql2fetchxml/query/version/remove', {'id': one['id'], 'version': version_list[0]['versionId']})
        head = self.both('sql2fetchxml/query/get', {'id': one['id']})['data']['versionIdHead']
        self.both('sql2fetchxml/query/version/remove', {'id': one['id'], 'version': head})
        self.both('sql2fetchxml/query/version/remove', {'id': two['id'], 'version': two['versionIdHead']})
        self.both('sql2fetchxml/query/version/list', {'id': one['id']})
        self.both('sql2fetchxml/query/version/list', {'id': 'nobody'})
        # groups of each place, and the trees put in order
        group_one = self.both('sql2fetchxml/group/create', {'name': 'Reports', 'description': 'monthly'})['data']
        group_two = self.both('sql2fetchxml/group/create', {'target': 'csharp'})['data']
        group_three = self.both('sql2fetchxml/group/create', {'target': 'tsql', 'name': 'Texts'})['data']
        self.both('sql2fetchxml/group/create', {})
        self.both('sql2fetchxml/group/create', {'target': 'cobol'})
        self.both('sql2fetchxml/group/update', {'id': group_one['id'], 'name': 'Reports again', 'description': ''})
        self.both('sql2fetchxml/group/update', {'id': group_one['id'], 'target': 'csharp'})
        self.both('sql2fetchxml/group/update', {'id': 'nobody', 'name': 'x'})
        self.both('sql2fetchxml/query/update', {'id': one['id'], 'group': group_one['id']})
        self.both('sql2fetchxml/query/update', {'id': two['id'], 'group': group_one['id']})
        self.both('sql2fetchxml/query/update', {'id': three['id'], 'group': group_two['id']})
        self.both('sql2fetchxml/query/create', {'name': 'In a group', 'group': group_one['id']})
        self.both('sql2fetchxml/tree/move', {'key': f'query:{one["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'group:{group_one["id"]}', 'before': f'query:{one["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'query:{one["id"]}', 'parent': f'group:{group_one["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'query:{one["id"]}', 'parent': f'group:{group_two["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'query:{three["id"]}', 'after': f'group:{group_two["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'query:{two["id"]}', 'before': f'query:{three["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'query:{two["id"]}', 'before': f'query:{two["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'query:{one["id"]}', 'before': 'query:nobody'})
        self.both('sql2fetchxml/tree/move', {'key': 'bogus'})
        self.both('sql2fetchxml/tree/move', {'key': 'query:nobody'})
        self.both('sql2fetchxml/query/list', {})
        self.both('sql2fetchxml/graph', {})
        # the T-SQL texts: made, said, saved in place and as versions, bound to queries
        text_one = self.both('sql2fetchxml/tsql/create', {'sql': 'SELECT name FROM contact', 'name': 'Contacts'})['data']
        text_two = self.both('sql2fetchxml/tsql/create', {'group': group_three['id']})['data']
        self.both('sql2fetchxml/tsql/create', {'group': group_one['id']})
        self.both('sql2fetchxml/tsql/create', {'sql': 5})
        self.both('sql2fetchxml/tsql/update', {'id': text_one['id'], 'description': 'the contacts', 'group': group_three['id']})
        self.both('sql2fetchxml/tsql/update', {'id': text_one['id'], 'sql': 'nope'})
        self.both('sql2fetchxml/tsql/update', {'id': text_one['id'], 'group': None})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': 'SELECT name, email FROM contact'})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': 'SELECT name, email FROM contact'})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': 'SELECT name, email, phone FROM contact', 'note': 'in place'})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': 'SELECT name, email, phone FROM contact', 'isNewVersion': True})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': 'SELECT email FROM contact', 'isNewVersion': True, 'note': 'the second'})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': None})
        version_of = {one['number']: one['versionId'] for one in self.python('sql2fetchxml/tsql/get', {'id': text_one['id']})['data']['versionList']}
        bound = self.both('sql2fetchxml/query/create', {'target': 'csharp', 'source': {'tsql': text_one['id'], 'version': version_of[1]}, 'name': 'Bound'})['data']
        self.both('sql2fetchxml/query/create', {'source': {'tsql': text_one['id'], 'version': 'v1'}})
        self.both('sql2fetchxml/query/create', {'source': {'tsql': text_one['id']}})
        self.both('sql2fetchxml/query/create', {'source': 'text'})
        self.both('sql2fetchxml/query/update', {'id': four['id'], 'source': {'tsql': text_one['id'], 'version': version_of[2]}})
        self.both('sql2fetchxml/query/update', {'id': bound['id'], 'sql': 'SELECT 1'})
        self.both('sql2fetchxml/tsql/get', {'id': text_one['id']})
        self.both('sql2fetchxml/tsql/get', {'id': text_one['id'], 'version': 'v1'})
        self.both('sql2fetchxml/tsql/get', {'id': text_one['id'], 'version': 'v7'})
        self.both('sql2fetchxml/tsql/get', {'id': 'nobody'})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': 'SELECT 2'})
        self.both('sql2fetchxml/tsql/head/set', {'id': text_one['id'], 'version': 'v1'})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': 'SELECT 3'})
        self.both('sql2fetchxml/tsql/save', {'id': text_one['id'], 'sql': 'SELECT 3', 'isNewVersion': True, 'note': 'from v1'})
        self.both('sql2fetchxml/tsql/head/set', {'id': text_one['id'], 'version': 'v9'})
        self.both('sql2fetchxml/tsql/version/remove', {'id': text_one['id'], 'version': 'v1'})
        self.both('sql2fetchxml/tsql/version/remove', {'id': text_one['id'], 'version': 'v3'})
        self.both('sql2fetchxml/tsql/version/remove', {'id': text_two['id'], 'version': 'v1'})
        self.both('sql2fetchxml/tsql/remove', {'id': text_one['id']})
        made = self.both('sql2fetchxml/tsql/from-query', {'query': one['id'], 'name': 'From a query'})['data']
        self.both('sql2fetchxml/tsql/from-query', {'query': one['id']})
        self.both('sql2fetchxml/tsql/from-query', {'query': three['id']})
        self.both('sql2fetchxml/tsql/from-query', {'query': 'nobody'})
        self.both('sql2fetchxml/tsql/list', {})
        self.both('sql2fetchxml/tree/move', {'key': f'tsql:{made["id"]}', 'parent': f'group:{group_three["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'tsql:{text_two["id"]}', 'after': f'tsql:{made["id"]}'})
        self.both('sql2fetchxml/tree/move', {'key': f'group:{group_three["id"]}', 'after': f'tsql:{text_one["id"]}'})
        self.both('sql2fetchxml/query/list', {})
        self.both('sql2fetchxml/graph', {})
        self.object_same()
        # let go, removed
        self.both('sql2fetchxml/query/update', {'id': bound['id'], 'source': None})
        self.both('sql2fetchxml/query/update', {'id': four['id'], 'source': None, 'sql': 'SELECT 4'})
        self.both('sql2fetchxml/tsql/remove', {'id': text_one['id']})
        self.both('sql2fetchxml/tsql/remove', {'id': text_one['id']})
        self.both('sql2fetchxml/group/remove', {'id': group_one['id']})
        self.both('sql2fetchxml/group/remove', {'id': group_three['id']})
        self.both('sql2fetchxml/group/remove', {'id': 'nobody'})
        self.both('sql2fetchxml/query/remove', {'id': two['id']})
        self.both('sql2fetchxml/query/remove', {'id': two['id']})
        self.both('sql2fetchxml/query/list', {})
        self.both('sql2fetchxml/graph', {})
        self.object_same()
        self.files_same()


class TestSql2FetchXmlStoreKept(TestSql2FetchXmlStore):
    """the queries and T-SQL texts python kept before (a group of before groups said their place among them),
    read and changed by each"""

    def prepare(self) -> None:
        super().prepare()
        from dmt.sql2fetchxml.tsql_store import TsqlStore
        store = TsqlStore(self.example.project)
        old = store.group_create('Old', '', 'fetchxml')
        other = store.group_create('', 'of C#', 'csharp')
        texts = store.group_create('Texts', '', 'tsql')
        self.one = store.query_create('SELECT name FROM account', 'One', '', None, old['id'], None, 'fetchxml', None, None, None)['id']
        self.two = store.query_create(None, '', '', {'a': 1}, other['id'], 'cloud', 'csharp', {'sdk': 'xrm-tooling'}, None, None)['id']
        store.query_update(self.one, {'sql': 'SELECT name, accountnumber FROM account', 'note': 'second'})
        self.text = store.tsql_create('SELECT 1', 'A text', '', texts['id'])['id']
        store.tsql_save(self.text, 'SELECT 2', True, 'v2')
        version = store.tsql_get(self.text)['versionHead']
        self.three = store.query_create(None, 'Bound', '', None, None, None, 'javascript', None, {'runtime': 'node-webapi'}, {'tsql': self.text, 'version': version})['id']
        # the group of before: no place said
        group_by_id = store._group_by_id()
        group_by_id[old['id']] = {key: value for key, value in group_by_id[old['id']].items() if key != 'target'}
        store._entry_write(store.writer(), group_by_id=group_by_id)
        self.old, self.other, self.texts = old['id'], other['id'], texts['id']

    def test_queries_texts_groups_and_the_graph(self):
        pass

    def test_what_python_kept(self):
        self.both('sql2fetchxml/query/list', {})
        self.both('sql2fetchxml/graph', {})
        self.both('sql2fetchxml/tsql/list', {})
        self.both('sql2fetchxml/query/get', {'id': self.one})
        self.both('sql2fetchxml/query/get', {'id': self.three})
        self.both('sql2fetchxml/tsql/get', {'id': self.text, 'version': 'v1'})
        self.both('sql2fetchxml/query/version/list', {'id': self.one})
        self.both('sql2fetchxml/query/update', {'id': self.one, 'sql': 'SELECT accountnumber FROM account', 'note': 'third'})
        self.both('sql2fetchxml/query/update', {'id': self.two, 'target': 'fetchxml', 'group': self.old})
        self.both('sql2fetchxml/tree/move', {'key': f'query:{self.two}', 'before': f'query:{self.one}'})
        self.both('sql2fetchxml/tree/move', {'key': f'group:{self.other}', 'after': f'group:{self.old}'})
        self.both('sql2fetchxml/tree/move', {'key': f'tsql:{self.text}', 'parent': f'group:{self.old}'})
        self.both('sql2fetchxml/tree/move', {'key': f'tsql:{self.text}'})
        self.both('sql2fetchxml/tsql/update', {'id': self.text, 'group': self.other})
        self.both('sql2fetchxml/tsql/save', {'id': self.text, 'sql': 'SELECT 3'})
        self.both('sql2fetchxml/tsql/save', {'id': self.text, 'sql': 'SELECT 3', 'isNewVersion': True})
        self.both('sql2fetchxml/tsql/remove', {'id': self.text})
        self.both('sql2fetchxml/query/remove', {'id': self.three})
        self.both('sql2fetchxml/tsql/version/remove', {'id': self.text, 'version': 'v2'})
        self.both('sql2fetchxml/tsql/head/set', {'id': self.text, 'version': 'v2'})
        self.both('sql2fetchxml/tsql/version/remove', {'id': self.text, 'version': 'v3'})
        self.both('sql2fetchxml/group/remove', {'id': self.old})
        self.both('sql2fetchxml/query/list', {})
        self.both('sql2fetchxml/graph', {})
        self.object_same()


def input_files(root: str) -> dict:
    """the files of the resources of Migration check input (input/{kind}/{id}.yaml, rank.yaml): the comment at
    their head, and their data"""
    import yaml
    out = {}
    folder = os.path.join(root, 'input')
    for base, _, name_list in os.walk(folder):
        for name in name_list:
            path = os.path.join(base, name)
            with open(path, encoding='utf-8') as f:
                text = f.read()
            out[os.path.relpath(path, folder)] = {'header': [line for line in text.splitlines() if line.startswith('#')], 'data': normalized(yaml.safe_load(text))}
    return out


def versioned_files(root: str) -> dict:
    """the versioned plans of the input workspace as the version system keeps them: each version's note, lock,
    alias and data, in the order they were made"""
    from dmt.check_input.input_version import KIND_ITEM
    from dmt.core.project import Project
    workspace = Project(root).workspace
    out = {}
    for record in workspace.records(KIND_ITEM):
        key = record['key']
        out[key] = {'name': record.get('name'), 'pathList': record.get('pathList'), 'folder': record.get('partition'),
                    'versionList': [{'note': one['note'], 'isLocked': one['isLocked'], 'isHead': one['isHead'], 'alias': one.get('alias'),
                                     'data': normalized(workspace.data_of_version(key, one['versionId']))} for one in reversed(workspace.version_list(key))]}
    return out


class TestCheckInput(MadeIdCase):
    """the resources of Migration check input made, changed, copied, ordered and removed by each; versioned plans,
    their actions and versions; packs written, read and taken in; tables taken from the databases as read: every
    answer the same and the same files left (every resource file, every version of every versioned plan)"""
    MADE_PATTERN = TestSql2FetchXmlStore.MADE_PATTERN
    PACK_KEY = ('packHash', 'packHashLocked', 'lockTime', 'size')

    def prepare(self) -> None:
        super().prepare()
        # the example workspace taken as the input workspace: its databases are what tables are found through
        self.example.project.update({'role': 'check-input'})

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def pack_said(self, value):
        if isinstance(value, dict):
            return {key: '<pack>' if key in self.PACK_KEY and value[key] else self.pack_said(one) for key, one in value.items()}
        if isinstance(value, list):
            return [self.pack_said(one) for one in value]
        return value

    @staticmethod
    def pieces_put_aside(value):
        """the pieces of a line of two versions compared that names an id each side made: they are of the
        characters of those ids"""
        if isinstance(value, dict):
            if isinstance(value.get('pieceList'), list) and '<made-' in str(value.get('text') or ''):
                value = {**value, 'pieceList': '<pieces>'}
            return {key: TestCheckInput.pieces_put_aside(one) for key, one in value.items()}
        if isinstance(value, list):
            return [TestCheckInput.pieces_put_aside(one) for one in value]
        return value

    def made_aliased(self, value, made: dict):
        return self.pieces_put_aside(super().made_aliased(self.pack_said(value), made))

    def both_pair(self, name: str, python_param: dict, rust_param: dict) -> dict:
        """a call given to each with what it made itself (a pack it wrote)"""
        one, two = self.python(name, python_param), self.rust(name, rust_param)
        python_said = self.made_aliased(normalized(self.said(one, {}, self.example.root)), self.made_python)
        rust_said = self.made_aliased(normalized(self.said(two, {}, self.rust_root)), self.made_rust)
        if python_said != rust_said and os.environ.get('DMT_PARITY_DUMP'):
            for side, said in (('python', python_said), ('rust', rust_said)):
                with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}.json'), 'w', encoding='utf-8') as f:
                    json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
        self.assertEqual(python_said, rust_said, f'{name} {python_param}')
        return one

    def input_same(self):
        for reader in (input_files, versioned_files):
            python = self.made_aliased(normalized(self.said(reader(self.example.root), {}, self.example.root)), self.made_python)
            rust = self.made_aliased(normalized(self.said(reader(self.rust_root), {}, self.rust_root)), self.made_rust)
            if python != rust and os.environ.get('DMT_PARITY_DUMP'):
                for side, said in (('python', python), ('rust', rust)):
                    with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}-input.json'), 'w', encoding='utf-8') as f:
                        json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
            self.assertEqual(python, rust, reader.__name__)

    def test_resources_versions_and_packs(self):
        both = self.both
        both('check-input/format', {})
        both('check-input/resource/list', {})
        both('check-input/resource/list', {'kind': 'action'})
        both('check-input/resource/list', {'kind': 'nothing'})
        # tables from the databases as read
        both('check-input/table/search', {'database': 'cloud'})
        both('check-input/table/search', {'database': 'cloud', 'text': 'MEMBER', 'limit': 2})
        both('check-input/table/search', {'database': 'legacy', 'text': 'new unit'})
        both('check-input/table/search', {'database': 'nobody'})
        source = both('check-input/table/take', {'database': 'legacy', 'table': 'new_memberbasic'})['data']['side']
        target = both('check-input/table/take', {'database': 'cloud', 'table': 'new_member'})['data']['side']
        both('check-input/table/referred', {'database': 'cloud', 'table': 'new_propertymaster'})
        both('check-input/choice/take', {'database': 'cloud', 'table': 'new_member', 'column': 'new_preferredcontact'})
        both('check-input/choice/take', {'database': 'cloud', 'table': 'new_member', 'column': 'new_name'})
        both('check-input/choice/take', {'database': 'cloud', 'table': 'new_member', 'column': 'nothing'})
        rule = both('check-input/rule/propose', {'source': source['table'], 'target': target['table']})['data']['ruleList']
        both('check-input/rule/propose', {'source': source['table'], 'target': target['table'], 'excludeList': ['new_name']})
        both('check-input/rule/propose', {'source': source['table'], 'target': {'logical': 'bad name'}})
        # resources of each kind
        choice = both('check-input/resource/create', {'kind': 'choice-map', 'data': {'source': {'choice': 'contact'}, 'target': {'choice': 'preferred'}, 'optionList': [{'source': 1, 'target': 10}, {'source': 1, 'target': 11}, {'source': '1', 'target': 12}]}})['data']['resource']
        scope = both('check-input/resource/create', {'kind': 'scope', 'name': 'Members', 'data': {'type': 'table', 'groupList': [{'id': 'g1', 'name': 'Main'}], 'itemList': [{'logical': 'new_member', 'groupList': ['g1', 'gone']}, {'name': 'Rooms'}]}})['data']['resource']
        both('check-input/resource/create', {'kind': 'scope', 'data': {'groupList': [{'id': 'g1', 'name': 'all'}]}})
        both('check-input/resource/create', {'kind': 'scope', 'data': {'type': 'choice'}})
        action = both('check-input/resource/create', {'kind': 'action', 'data': {'source': source, 'target': target, 'columnList': rule + [{'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': choice['id'], 'name': 'old'}}}],
                                                                                      'identify': {'by': 'key', 'columnList': [{'source': 'new_code', 'target': 'nothing'}]}, 'filter': {'column': 'gone', 'op': 'eq', 'value': 1}}})['data']['resource']
        count = both('check-input/resource/create', {'kind': 'action', 'name': 'Counted', 'data': {'check': 'row-count'}})['data']['resource']
        both('check-input/resource/create', {'kind': 'action', 'data': {'check': 'row-count', 'rowSet': {'idList': ['3f2a0000-0000-0000-0000-000000000001']}}})
        both('check-input/resource/create', {'kind': 'action', 'data': {'columnList': [{'compare': 'roughly', 'source': 'a'}]}})
        both('check-input/resource/create', {'kind': 'nothing'})
        single = both('check-input/resource/create', {'kind': 'plan', 'data': {'actionList': [{'id': action['id'], 'name': ''}, {'id': count['id'], 'name': 'Counted'}, {'id': 'gone-one', 'name': 'Gone'}], 'scope': {'source': {'table': {'id': scope['id'], 'name': 'Members'}, 'choice': {'id': scope['id'], 'name': 'x'}}}}})['data']['resource']
        plan = both('check-input/resource/create', {'kind': 'versioned-plan'})['data']['resource']
        both('check-input/resource/create', {'kind': 'versioned-plan', 'name': 'Given', 'data': {'source': {'name': 'Legacy'}, 'description': 'made with data', 'option': {'batchSize': 50}}})
        both('check-input/resource/create', {'kind': 'plan'})
        both('check-input/resource/list', {})
        for kind, rid in (('choice-map', choice['id']), ('scope', scope['id']), ('action', action['id']), ('action', count['id']), ('plan', single['id']), ('versioned-plan', plan['id']), ('action', 'nobody'), ('versioned-plan', 'nobody')):
            both('check-input/resource/get', {'kind': kind, 'id': rid})
        # changes, and names following where others name them
        both('check-input/resource/update', {'kind': 'versioned-plan', 'id': plan['id'], 'patch': {'name': 'The plan', 'source': {'name': 'Legacy'}, 'target': {'name': 'Cloud'}, 'scope': {'target': {'table': {'id': scope['id'], 'name': 'Members'}}}, 'nothing': 1}})
        a1 = both('check-input/versioned-plan/action/create', {'id': plan['id'], 'data': {'source': source, 'target': target, 'columnList': [{'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': choice['id'], 'name': 'old'}}}]}})['data']['action']
        a2 = both('check-input/versioned-plan/action/create', {'id': plan['id'], 'data': {'check': 'row-count', 'name': 'Rows'}, 'after': 'nobody'})['data']['action']
        a3 = both('check-input/versioned-plan/action/create', {'id': plan['id'], 'data': {'id': a1['id'], 'name': 'Third'}, 'after': a1['id']})['data']['action']
        both('check-input/resource/update', {'kind': 'choice-map', 'id': choice['id'], 'patch': {'name': 'Contact methods', 'onMissing': 'keep'}})
        both('check-input/resource/update', {'kind': 'scope', 'id': scope['id'], 'patch': {'name': 'Member tables', 'description': 'what is checked'}})
        both('check-input/resource/update', {'kind': 'action', 'id': action['id'], 'patch': {'name': 'Members compared', 'filter': None, 'identify': {'by': 'guid'}}})
        both('check-input/resource/update', {'kind': 'action', 'id': action['id'], 'patch': {'check': 'nothing'}})
        both('check-input/resource/update', {'kind': 'action', 'id': action['id'], 'patch': [1]})
        both('check-input/resource/update', {'kind': 'action', 'id': 'nobody', 'patch': {}})
        both('check-input/versioned-plan/version/save', {'id': plan['id'], 'note': ' first kept ', 'alias': 'first'})
        both('check-input/versioned-plan/version/save', {'id': plan['id']})
        both('check-input/versioned-plan/action/update', {'id': plan['id'], 'action': a2['id'], 'patch': {'name': 'Rows counted', 'filter': {'column': 'new_name', 'op': 'is-empty'}, 'id': 'ignored'}})
        both('check-input/versioned-plan/action/update', {'id': plan['id'], 'action': 'nobody', 'patch': {'name': 'x'}})
        both('check-input/versioned-plan/action/update', {'id': plan['id'], 'action': a2['id'], 'patch': {'check': 'nothing'}})
        both('check-input/versioned-plan/action/order', {'id': plan['id'], 'idList': [a3['id'], a2['id'], a1['id']]})
        both('check-input/versioned-plan/action/order', {'id': plan['id'], 'idList': [a3['id'], a2['id']]})
        both('check-input/versioned-plan/action/take', {'id': plan['id'], 'actionList': [count['id'], action['id']]})
        both('check-input/versioned-plan/action/take', {'id': plan['id'], 'actionList': ['nobody']})
        both('check-input/versioned-plan/action/copy-out', {'id': plan['id'], 'action': a1['id']})
        both('check-input/versioned-plan/action/copy-out', {'id': plan['id'], 'action': a2['id'], 'name': 'Copied out'})
        both('check-input/versioned-plan/action/get', {'id': plan['id'], 'action': a3['id']})
        both('check-input/versioned-plan/action/get', {'id': plan['id'], 'action': 'nobody'})
        both('check-input/resource/update', {'kind': 'choice-map', 'id': choice['id'], 'patch': {'name': 'Contacts'}})
        both('check-input/versioned-plan/version/save', {'id': plan['id'], 'note': 'second', 'alias': 'first'})
        both('check-input/versioned-plan/version/save', {'id': plan['id'], 'note': 'second', 'alias': 'x' * 65})
        both('check-input/versioned-plan/version/save', {'id': plan['id'], 'note': 'second', 'alias': 'review'})
        both('check-input/versioned-plan/action/remove', {'id': plan['id'], 'action': a3['id']})
        both('check-input/versioned-plan/version/alias/set', {'id': plan['id'], 'version': 'v2', 'alias': 'checked'})
        both('check-input/versioned-plan/version/alias/set', {'id': plan['id'], 'version': '1', 'alias': ''})
        both('check-input/versioned-plan/version/alias/set', {'id': plan['id'], 'version': 'v9', 'alias': 'none'})
        both('check-input/versioned-plan/version/alias/set', {'id': plan['id'], 'version': 'checked', 'alias': 'head'})
        both('check-input/versioned-plan/version/list', {'id': plan['id']})
        both('check-input/versioned-plan/version/list', {'id': 'nobody'})
        for version in ('', 'v1', '2', 'checked', 'latest', 'v7'):
            both('check-input/versioned-plan/version/get', {'id': plan['id'], 'version': version})
        both('check-input/versioned-plan/version/compare', {'id': plan['id']})
        both('check-input/versioned-plan/version/compare', {'id': plan['id'], 'before': 'v1', 'after': 'v3'})
        both('check-input/versioned-plan/version/compare', {'id': plan['id'], 'before': 'v1', 'context': None})
        both('check-input/versioned-plan/version/compare', {'id': plan['id'], 'after': 'v2', 'context': 0})
        both('check-input/resource/get', {'kind': 'versioned-plan', 'id': plan['id']})
        # copies, order, removal
        both('check-input/resource/duplicate', {'kind': 'versioned-plan', 'id': plan['id']})
        both('check-input/resource/duplicate', {'kind': 'action', 'id': action['id']})
        both('check-input/resource/duplicate', {'kind': 'action', 'id': action['id']})
        both('check-input/resource/duplicate', {'kind': 'scope', 'id': scope['id'], 'name': 'Given'})
        both('check-input/resource/duplicate', {'kind': 'plan', 'id': single['id']})
        both('check-input/resource/move', {'kind': 'action', 'id': count['id'], 'before': action['id']})
        both('check-input/resource/move', {'kind': 'action', 'id': action['id']})
        both('check-input/resource/move', {'kind': 'action', 'id': action['id'], 'before': 'nobody'})
        both('check-input/resource/move', {'kind': 'versioned-plan', 'id': plan['id'], 'before': plan['id']})
        both('check-input/resource/list', {})
        # packs: chosen, written, read, taken in
        both('check-input/pack/select', {'refList': [{'kind': 'plan', 'id': single['id']}]})
        both('check-input/pack/select', {'refList': [{'kind': 'plan', 'id': single['id']}], 'isNamedTaken': False})
        both('check-input/pack/select', {'refList': [{'kind': 'nothing', 'id': 'x'}]})
        written = {}
        for label, param in (('named', {'refList': [{'kind': 'versioned-plan', 'id': plan['id']}, {'kind': 'plan', 'id': single['id']}], 'name': 'Checked', 'isLocked': True}),
                             ('entries', {'entryList': [{'kind': 'action', 'id': count['id'], 'name': 'In the pack'}, f'input:plan:{single["id"]}', {'kind': 'scope', 'id': scope['id']}], 'description': 'by hand'}),
                             ('browser', {'refList': [{'kind': 'scope', 'id': scope['id']}]}),
                             ('nothing', {'refList': []}),
                             ('bad', {'entryList': ['nothing']})):
            path = {}
            for side, root in (('python', self.example.root), ('rust', self.rust_root)):
                path[side] = os.path.join(root, 'out', f'{label}.zip') if label in ('named', 'entries') else None
            python_param = {**param, **({'path': path['python']} if path['python'] else {})}
            answer = self.both_pair('check-input/pack/export', python_param, {**self.rust_param(param), **({'path': path['rust']} if path['rust'] else {})})
            written[label] = path if path['python'] else answer.get('data')
            if path['python']:
                python_pack = self.made_aliased(normalized(pack_contents(path['python'])), self.made_python)
                rust_pack = self.made_aliased(normalized(pack_contents(path['rust'])), self.made_rust)
                self.assertEqual(python_pack, rust_pack, label)
        export_id = self.both('check-input/pack/export', {'refList': [{'kind': 'scope', 'id': scope['id']}], 'fileName': 'scopes'})['data']['exportId']
        downloaded = {}
        for side, call, param, made in (('python', self.python, {'exportId': export_id}, self.made_python), ('rust', self.rust, self.rust_param({'exportId': export_id}), self.made_rust)):
            import base64
            import io
            answer = call('check-input/pack/download', param)
            pack = pack_contents(io.BytesIO(base64.b64decode(answer['data'].pop('base64'))))
            downloaded[side] = self.made_aliased(normalized({**answer, 'pack': pack}), made)
        self.assertEqual(downloaded['python'], downloaded['rust'])
        both('check-input/pack/download', {'exportId': 'nothing'})
        for label in ('named', 'entries'):
            self.both_pair('check-input/pack/inspect', {'path': written[label]['python']}, {'path': written[label]['rust']})
            import base64
            content = {}
            for side in ('python', 'rust'):
                with open(written[label][side], 'rb') as stream:
                    content[side] = base64.b64encode(stream.read()).decode('ascii')
            self.both_pair('check-input/pack/inspect', {'content': content['python'], 'name': 'given.zip'}, {'content': content['rust'], 'name': 'given.zip'})
        both('check-input/pack/inspect', {'content': 'not base64!'})
        both('check-input/pack/inspect', {})
        both('check-input/pack/inspect', {'path': '/nowhere/at/all.zip'})
        both('check-input/resource/update', {'kind': 'scope', 'id': scope['id'], 'patch': {'itemList': [{'logical': 'new_room'}]}})
        both('check-input/resource/remove', {'kind': 'action', 'id': count['id']})
        for conflict, more in (('copy', {}), ('skip', {}), ('replace', {'pickList': [f'input:scope:{scope["id"]}', {'kind': 'action', 'id': count['id']}]}), ('copy', {'nameBy': {f'input:scope:{scope["id"]}': 'Renamed'}}), ('nothing', {})):
            self.both_pair('check-input/pack/import', {'path': written['entries']['python'], 'onConflict': conflict, **more}, {'path': written['entries']['rust'], 'onConflict': conflict, **self.rust_param(more)})
        self.both_pair('check-input/pack/import', {'path': written['named']['python']}, {'path': written['named']['rust']})
        both('check-input/resource/remove', {'kind': 'scope', 'id': scope['id']})
        both('check-input/resource/remove', {'kind': 'versioned-plan', 'id': plan['id']})
        both('check-input/resource/remove', {'kind': 'scope', 'id': 'nobody'})
        both('check-input/resource/list', {})
        both('check-input/resource/get', {'kind': 'plan', 'id': single['id']})
        self.input_same()
        self.files_same()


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
