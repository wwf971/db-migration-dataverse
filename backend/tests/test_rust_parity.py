"""The Rust backend and python, held to each other where the Rust one answers itself (doc/dmt_impl_rust.md#tests-held-to-python):
one story told to both, on two copies of one workspace, every answer the same and every file they leave the
same (the data of every item, its versions and their notes, the secrets), times and the ids of versions put
aside. Skipped when the Rust backend is not built (cargo build -p dmt-backend)."""
from __future__ import annotations

import glob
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
from tests.fixture import ExampleProject, zip_files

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


def workbook_said(path: str) -> dict:
    """a workbook as Excel reads it: its sheets in their order, the value of every cell (an empty text is no
    value), what is merged, frozen, filtered and linked. Not its widths nor its styles"""
    from openpyxl import load_workbook
    book = load_workbook(path)
    out = {}
    for sheet in book.worksheets:
        row_list = []
        for row in sheet.iter_rows():
            value_list = [None if cell.value == '' else cell.value for cell in row]
            while value_list and value_list[-1] is None:
                value_list.pop()
            row_list.append(value_list)
        while row_list and not row_list[-1]:
            row_list.pop()
        out[sheet.title] = {'rowList': row_list, 'merged': sorted(str(one) for one in sheet.merged_cells.ranges), 'frozen': sheet.freeze_panes,
                            'filter': sheet.auto_filter.ref,
                            'linkList': sorted((cell.coordinate, cell.hyperlink.location) for row in sheet.iter_rows() for cell in row if cell.hyperlink)}
    return {'sheetList': book.sheetnames, 'sheet': out}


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
                    # compared through steps, as an expression: a lookup after a lookup, two types, a label, several joined
                    pair('new_unit', 'new_room', column={'from': 'inline', 'columnList': [
                        {'source': 'new_number', 'target': 'new_estateid', 'compare': 'pipeline', 'match': {'op': 'or', 'itemList': [
                            {'source': 'new_number', 'target': 'new_estateid', 'targetStepList': [{'op': 'lookup', 'column': 'new_thirdareaid'}, {'op': 'lookup', 'column': 'new_name'}]},
                            {'source': 'new_number', 'target': 'new_number', 'as': 'number'}]}},
                        {'source': 'new_propertyid', 'target': 'new_number', 'compare': 'pipeline', 'stepList': [{'op': 'lookup', 'column': 'new_name'}, {'op': 'digits'}], 'test': 'contains'},
                        {'source': 'new_number', 'target': 'new_layout', 'compare': 'pipeline'},
                        {'source': 'new_layout', 'target': 'new_layout', 'compare': 'pipeline', 'stepList': [{'op': 'option-label'}], 'targetStepList': [{'op': 'option-label'}]},
                        {'source': 'createdon', 'target': 'new_estateid', 'compare': 'pipeline', 'targetStepList': [{'op': 'lookup', 'column': 'new_nothing'}]}]}),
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

    def excel_same(self, name: str, param: dict) -> dict:
        """a workbook of what a check found, written by each to a path of its own (dmt/check/check_excel_export.py,
        rust-check/src/excel_export.rs): the same answer, and the same sheets cell for cell"""
        said = []
        for side, call in (('python', self.python), ('rust', self.rust)):
            path = os.path.join(self.copy, f'{side}.xlsx')
            answer = call(name, {**param, 'path': path})
            self.assertEqual(answer['code'], 0, answer)
            said.append(({**answer['data'], 'path': '<path>'}, workbook_said(path)))
        self.assertEqual(said[0][0], said[1][0], f'{name} {param}')
        for title in said[0][1]['sheetList']:
            self.assertEqual(said[0][1]['sheet'][title], said[1][1]['sheet'].get(title), f'{name} {param}: {title}')
        self.assertEqual(said[0][1]['sheetList'], said[1][1]['sheetList'])
        return said[0][1]

    def rows_whole(self, eid: str, got: dict) -> None:
        """one row of each kind of each action whole, read again now (dmt/check/check_row.py, rust-common/check
        row.rs); then a row of the target changed in both copies of the databases, and the rows read again"""
        from dmt.driver.local import local_store_open
        said_list = []
        for action in got['actionList']:
            if action['kind'] != 'row-compare':
                self.both('check/exec/row', {'id': eid, 'action': action['id'], 'row': 'nothing'})
                continue
            listed = self.python('check/exec/outcome/list', {'id': eid, 'action': action['id'], 'outcomeList': [], 'limit': 400})['data']['outcomeList']
            first_by = {}
            for row in listed:
                first_by.setdefault(row['outcome'], row)
            for row in first_by.values():
                said_list.append((action, row, self.both('check/exec/row', {'id': eid, 'action': action['id'], 'row': row['id']})['data']))
            self.both('check/exec/row', {'id': eid, 'action': action['id'], 'row': '00000000-0000-0000-0000-00000000dead'})
        self.assertTrue({said['row']['outcome'] for _, _, said in said_list} >= {'different', 'missing', 'ambiguous', 'failed', 'same'})
        self.assertTrue(all(said['isRead'] for _, _, said in said_list))
        # a row the run found the same, changed in the target since: it judges otherwise now, said by both
        action, row, said = next((one for one in said_list if one[2]['row']['outcome'] == 'same' and any(pair.get('judge') == 'equal' for pair in one[2]['pairList'])))
        column = next(pair['target'] for pair in said['pairList'] if pair.get('judge') == 'equal')
        table = said['target']['table']
        # one time of the change in both copies: the row whole shows its modifiedon
        from unittest import mock
        from dmt.util.ids import time_now
        with mock.patch('dmt.local.store.time_now', return_value=time_now()):
            for root in (self.example.root, self.rust_root):
                # the store of a folder is shared by whoever opens it (python's driver too): not closed here
                local_store_open(os.path.join(root, 'local-db', 'cloud')).upsert(table, row.get('targetId') or row['id'], {column: 'changed since it was checked'}, mode='update')
        again = self.both('check/exec/row', {'id': eid, 'action': action['id'], 'row': row['id']})['data']
        self.assertEqual((again['now']['outcome'], again['isChanged']), ('different', True))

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
            # the rows that are not the same, side by side (dmt/check/check_sides.py, rust-common/check sides.rs)
            self.both('check/exec/outcome/list', {'id': eid, 'action': action['id'], 'outcomeList': [], 'isSideBySide': True})
        # what it found as an Excel workbook: every action comparing rows a sheet, its rows of every outcome side
        # by side; in Japanese with fewer outcomes and no summary; what is refused, refused in the same words
        compared = [action['id'] for action in got['actionList'] if action['kind'] == 'row-compare']
        book = self.excel_same('check/exec/excel/export', {'id': eid, 'actionList': [{'id': one, 'outcomeList': ['same', 'failed', 'ambiguous', 'missing', 'different']} for one in reversed(compared)]})
        self.assertEqual(len(book['sheetList']), len(compared) + 1)
        self.assertTrue({row[0] for sheet in book['sheet'].values() for row in sheet['rowList'][4:] if row} >= {'different', 'missing', 'ambiguous', 'failed', 'same'})
        self.excel_same('check/exec/excel/export', {'id': eid, 'language': 'ja', 'includeSummary': False, 'actionList': [{'id': compared[0]}, {'id': compared[-1], 'outcomeList': ['missing']}]})
        # a cell with nothing wrong: its value as each run kept it (above), or ＝
        self.excel_same('check/exec/excel/export', {'id': eid, 'sameCell': 'equal', 'actionList': [{'id': one} for one in compared]})
        self.both('check/exec/excel/export', {'id': eid, 'sameCell': 'both', 'actionList': [{'id': compared[0]}]})
        for wrong in ({'actionList': []}, {'actionList': [{'id': 'nothing'}]}, {'actionList': [{'outcomeList': ['same']}]}, {'actionList': [{'id': compared[0], 'outcomeList': []}]},
                      {'actionList': [{'id': compared[0], 'outcomeList': ['wrong']}]}, {'actionList': [{'id': compared[0]}], 'language': 'fr'},
                      {'actionList': [{'id': compared[0]}], 'fileName': 'a/b.xlsx'}):
            self.both('check/exec/excel/export', {'id': eid, **wrong})
        self.both('check/excel/download', {'exportId': 'nothing'})
        self.rows_whole(eid, got)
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
        # a version removed: never the one read now, never the only one, never one not there
        self.both('check/plan/version/remove', {'id': self.one, 'version': 'v1'})
        self.both('check/plan/version/remove', {'id': self.one, 'version': 'v9'})
        self.both('check/plan/version/remove', {'id': self.one, 'version': 'second'})
        self.both('check/plan/version/remove', {'id': self.one, 'version': 'v1'})
        self.both('check/plan/version/remove', {'id': 'nobody', 'version': 'v1'})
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
        python = self.made_aliased(normalized(workspace_files(self.example.root)), self.made_python)
        rust = self.made_aliased(normalized(workspace_files(self.rust_root)), self.made_rust)
        if python != rust and os.environ.get('DMT_PARITY_DUMP'):
            for side, said in (('python', python), ('rust', rust)):
                with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}-files.json'), 'w', encoding='utf-8') as f:
                    json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
        self.assertEqual(python, rust)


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


def yaml_folder_contents(folder: str) -> dict:
    """what a folder of YAML files holds (an export written as YAML files instead of a pack): each file by its name, the
    comment at its head and its data; a file that is no YAML text said as its size"""
    import yaml
    out = {}
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        with open(os.path.join(folder, name), 'rb') as stream:
            data = stream.read()
        if data[:2] == b'PK':
            out[name] = {'zip': len(data)}
            continue
        out[name] = {'header': [line for line in data.decode('utf-8').splitlines() if line.startswith('#')], 'data': yaml.safe_load(data)}
    return out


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
            self.both('check/report/outcome/list', {'key': self.whole_key, 'action': action['id'], 'outcomeList': [], 'isSideBySide': True})
            # one row whole, as the file holds it: from its run folder and its plan (whole), from the first rows its
            # receipt carries and the receipt alone (alone); a row count has none
            sample = self.python('check/report/receipt', {'key': self.alone_key, 'action': action['id']})['data'].get('sampleList') or {}
            for row in [one_list[0] for one_list in sample.values() if one_list][:3] or [{'id': 'nothing'}]:
                for key in (self.whole_key, self.alone_key):
                    self.both('check/report/row', {'key': key, 'action': action['id'], 'row': row['id']})
        # a report carrying its rows as an Excel workbook (TestCheckExecution.excel_same); one without them refused
        compared = [action['id'] for action in self.python('check/report/exec', {'key': self.whole_key})['data']['view']['actionList'] if action['kind'] == 'row-compare']
        asked = [{'id': one, 'outcomeList': ['different', 'missing', 'ambiguous', 'failed', 'same']} for one in compared]
        TestCheckExecution.excel_same(self, 'check/report/excel/export', {'key': self.whole_key, 'language': 'ja', 'actionList': asked})
        self.both('check/report/excel/export', {'key': self.alone_key, 'actionList': asked})
        self.both('check/report/excel/export', {'key': 'nobody', 'actionList': asked})
        self.both('check/report/row', {'key': self.whole_key, 'action': 'nothing', 'row': 'nothing'})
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
                             ('base', {'entryList': [f'input:plan:{single["id"]}', {'type': 'resource', 'kind': 'connection', 'id': 'legacy-local', 'name': 'Legacy in the pack'},
                                                     'resource:database:cloud'], 'name': 'With base resources'}),
                             ('browser', {'refList': [{'kind': 'scope', 'id': scope['id']}]}),
                             ('nothing', {'refList': []}),
                             ('bad', {'entryList': ['nothing']}),
                             ('not taken', {'entryList': ['resource:mig-plan:x']})):
            path = {}
            for side, root in (('python', self.example.root), ('rust', self.rust_root)):
                path[side] = os.path.join(root, 'out', f'{label}.zip') if label in ('named', 'entries', 'base') else None
            python_param = {**param, **({'path': path['python']} if path['python'] else {})}
            answer = self.both_pair('check-input/pack/export', python_param, {**self.rust_param(param), **({'path': path['rust']} if path['rust'] else {})})
            written[label] = path if path['python'] else answer.get('data')
            if path['python']:
                python_pack = self.made_aliased(normalized(pack_contents(path['python'])), self.made_python)
                rust_pack = self.made_aliased(normalized(pack_contents(path['rust'])), self.made_rust)
                self.assertEqual(python_pack, rust_pack, label)
        # the same things as YAML files of their own instead of a pack (isYaml): the same answers and files by each, each
        # file read again alone; what the mode refuses
        folder = {side: os.path.join(root, 'out', 'yaml') for side, root in (('python', self.example.root), ('rust', self.rust_root))}
        yaml_param = {'isYaml': True, 'entryList': [{'kind': 'action', 'id': count['id'], 'name': 'In the folder', 'fileName': 'count'}, {'kind': 'plan', 'id': single['id'], 'fileName': 'single'},
                                                     {'kind': 'versioned-plan', 'id': plan['id'], 'fileName': 'check-plan.yaml'}, {'kind': 'scope', 'id': scope['id']},
                                                     {'type': 'resource', 'kind': 'connection', 'id': 'legacy-local', 'name': 'Legacy in the folder'}, 'resource:database:cloud']}

        def yaml_export(param: dict, name: str = 'yaml') -> None:
            self.both_pair('check-input/pack/export', {**param, **({'path': os.path.join(os.path.dirname(folder['python']), name)} if name else {})},
                           {**self.rust_param(param), **({'path': os.path.join(os.path.dirname(folder['rust']), name)} if name else {})})
        yaml_export(yaml_param)
        held = [self.made_aliased(normalized(self.said(yaml_folder_contents(folder[side]), {}, root)), made)
                for side, root, made in (('python', self.example.root, self.made_python), ('rust', self.rust_root, self.made_rust))]
        self.assertEqual(held[0], held[1])
        self.assertEqual(len(held[0]), 6)
        self.assertFalse([name for name, one in held[0].items() if 'zip' in one], 'no zip, whatever the kind')
        name_list = sorted(os.listdir(folder['python']))
        self.assertEqual(name_list, sorted(os.listdir(folder['rust'])))
        self.assertTrue({'count.yaml', 'single.yaml', 'check-plan.yaml', 'Legacy in the folder.yaml'} <= set(name_list), name_list)
        for name in name_list:
            self.both_pair('check-input/pack/inspect', {'path': os.path.join(folder['python'], name)}, {'path': os.path.join(folder['rust'], name)})
        self.both_pair('check-input/pack/import', {'path': os.path.join(folder['python'], 'count.yaml')}, {'path': os.path.join(folder['rust'], 'count.yaml')})
        yaml_export(yaml_param)
        yaml_export({**yaml_param, 'isOverwrite': True})
        yaml_export({**yaml_param, 'isLocked': True}, 'yaml-locked')
        yaml_export(yaml_param, '')
        yaml_export({'isYaml': True, 'entryList': [{'kind': 'action', 'id': count['id'], 'fileName': 'One'}, {'kind': 'scope', 'id': scope['id'], 'fileName': 'one.yaml'}]}, 'yaml-twice')
        yaml_export({'isYaml': True, 'entryList': []}, 'yaml-none')
        yaml_export({'isYaml': True, 'refList': [{'kind': 'plan', 'id': single['id']}]}, 'yaml-named')
        yaml_export({'isYaml': True, 'refList': []}, 'yaml-none')
        for side in ('python', 'rust'):
            self.assertEqual(sorted(name for name in os.listdir(os.path.dirname(folder[side])) if name.startswith('yaml')), ['yaml', 'yaml-named'], side)
        # a file of the format alone that does not read, and one that is nothing of the tool
        for label, text in (('broken', 'format: dmt.check-input/1\nkind: nothing\nid: x\n'), ('later', 'format: dmt.check-input/9\nkind: scope\nid: x\nname: x\n'), ('other', 'format: nothing\n')):
            lone = {}
            for side, root in (('python', self.example.root), ('rust', self.rust_root)):
                lone[side] = os.path.join(root, 'out', f'{label}.yaml')
                with open(lone[side], 'w', encoding='utf-8') as stream:
                    stream.write(text)
            self.both_pair('check-input/pack/inspect', {'path': lone['python']}, {'path': lone['rust']})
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
        for label in ('named', 'entries', 'base'):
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
        # the base resources it carries: the same here, then different here and taken in beside it
        self.both_pair('check-input/pack/import', {'path': written['base']['python']}, {'path': written['base']['rust']})
        both('connection/update', {'id': 'legacy-local', 'patch': {'description': 'changed here'}})
        self.both_pair('check-input/pack/inspect', {'path': written['base']['python']}, {'path': written['base']['rust']})
        self.both_pair('check-input/pack/import', {'path': written['base']['python'], 'pickList': ['resource:connection:legacy-local'], 'nameBy': {'resource:connection:legacy-local': 'Legacy taken'}},
                       {'path': written['base']['rust'], 'pickList': ['resource:connection:legacy-local'], 'nameBy': {'resource:connection:legacy-local': 'Legacy taken'}})
        both('check-input/resource/remove', {'kind': 'scope', 'id': scope['id']})
        both('check-input/resource/remove', {'kind': 'versioned-plan', 'id': plan['id']})
        both('check-input/resource/remove', {'kind': 'scope', 'id': 'nobody'})
        both('check-input/resource/list', {})
        both('check-input/resource/get', {'kind': 'plan', 'id': single['id']})
        self.input_same()
        self.files_same()


class TestCanvasReading(MadeIdCase):
    """what was read of the databases (their name lists, option sets, the versions of what was read) and their
    canvases made, drawn, copied and removed by each: every answer the same and the same files left"""
    MADE_PATTERN = TestSql2FetchXmlStore.MADE_PATTERN

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    @staticmethod
    def time_put_aside(value):
        """the time of a version as the version system says it (versionTime), the times in the text of a data
        item shown (dataPreview): when each side wrote them. The event of a version made is named by python's
        writer "update", by react-doc's asset layer (its Rust core) "versionCreate": the same event"""
        if isinstance(value, dict):
            out = {}
            for key, one in value.items():
                if key == 'versionTime' and one:
                    one = '<time>'
                elif key == 'dataPreview' and isinstance(one, str):
                    one = re.sub(r'\d{4}-\d{2}-\d{2}T[0-9:.]+[+-]\d{2}:\d{2}', '<time>', one)
                elif key == 'eventType' and one == 'update':
                    one = 'versionCreate'
                out[key] = TestCanvasReading.time_put_aside(one)
            return out
        if isinstance(value, list):
            return [TestCanvasReading.time_put_aside(one) for one in value]
        return value

    def made_aliased(self, value, made: dict):
        return self.time_put_aside(super().made_aliased(value, made))

    def test_readings_and_canvases(self):
        both = self.both
        both('canvas/list', {})
        for database in ('cloud', 'legacy', 'nobody'):
            both('canvas/list', {'database': database})
            both('database/table/list', {'id': database})
            both('database/table/list', {'id': database, 'isRead': False})
            both('database/choice/list', {'id': database})
        scan = {one['database']: one['id'] for one in self.python('canvas/list', {})['data']['canvasList']}
        for table in ('new_member', 'new_area', 'new_unit'):
            both('database/table/get', {'id': 'cloud', 'table': table})
        both('database/choice/get', {'id': 'cloud', 'name': 'new_layout'})
        both('database/choice/get', {'id': 'cloud', 'name': 'nothing'})
        for key in ('table-list', 'choice-list', f'canvas.{scan["cloud"]}', 'nothing'):
            both('database/item/version/list', {'id': 'cloud', 'key': key})
            both('database/item/get', {'id': 'cloud', 'key': key})
        both('database/item/get', {'id': 'cloud', 'key': 'table-list', 'version': 'nothing'})
        for database, canvas in scan.items():
            both('canvas/get', {'database': database, 'id': canvas})
        both('canvas/get', {'database': 'cloud', 'id': 'nothing'})
        both('canvas/get', {'database': 'cloud', 'id': scan['cloud'], 'version': 'nothing'})
        # canvases of a person
        made = both('canvas/create', {'database': 'cloud', 'name': 'Members'})['data']
        both('canvas/create', {'database': 'cloud'})
        both('canvas/create', {'database': 'legacy', 'description': 'by hand'})
        both('canvas/update', {'database': 'cloud', 'id': made['id'], 'name': 'Members again', 'isSystemColumnShown': True})
        both('canvas/update', {'database': 'cloud', 'id': made['id'], 'name': '  '})
        both('canvas/update', {'database': 'cloud', 'id': made['id'], 'description': 'what is drawn'})
        copy = both('canvas/duplicate', {'database': 'cloud', 'id': scan['cloud']})['data']
        both('canvas/duplicate', {'database': 'cloud', 'id': scan['cloud'], 'name': 'Second copy'})
        both('canvas/save', {'database': 'cloud', 'id': copy['id'], 'diagram': {'nodes': [{'id': 'a', 'x': 1}], 'connections': []}})
        both('canvas/save', {'database': 'cloud', 'id': copy['id'], 'diagram': {'nodes': [], 'connections': []}, 'tableList': ['new_member', 'new_area']})
        both('canvas/save', {'database': 'cloud', 'id': copy['id'], 'diagram': [1]})
        both('canvas/save', {'database': 'cloud', 'id': scan['cloud'], 'diagram': {}})
        both('canvas/table/remove', {'database': 'cloud', 'id': copy['id'], 'tableList': ['new_area']})
        both('canvas/table/remove', {'database': 'cloud', 'id': scan['cloud'], 'tableList': ['new_area']})
        both('canvas/get', {'database': 'cloud', 'id': copy['id']})
        version_list = both('database/item/version/list', {'id': 'cloud', 'key': f'canvas.{copy["id"]}'})['data']['versionList']
        oldest = version_list[-1]['versionId']
        rust_list = self.rust('database/item/version/list', {'id': 'cloud', 'key': f'canvas.{self.rust_param({"x": copy["id"]})["x"]}'})['data']['versionList']
        python_version, rust_version = {'oldest': oldest, 'head': version_list[0]['versionId']}, {'oldest': rust_list[-1]['versionId'], 'head': rust_list[0]['versionId']}
        for name, param in (('canvas/get', {'database': 'cloud', 'id': copy['id'], 'version': '{oldest}'}),
                            ('database/item/get', {'id': 'cloud', 'key': f'canvas.{copy["id"]}', 'version': '{oldest}'}),
                            ('database/item/version/remove', {'id': 'cloud', 'key': f'canvas.{copy["id"]}', 'version': '{head}'}),
                            ('database/item/head/set', {'id': 'cloud', 'key': f'canvas.{copy["id"]}', 'version': '{oldest}'}),
                            ('database/item/head/set', {'id': 'cloud', 'key': f'canvas.{copy["id"]}', 'version': 'nothing'}),
                            ('database/item/version/remove', {'id': 'cloud', 'key': f'canvas.{copy["id"]}', 'version': '{head}'}),
                            ('database/item/version/remove', {'id': 'cloud', 'key': f'canvas.{copy["id"]}', 'version': '{oldest}'}),
                            ('database/item/version/remove', {'id': 'cloud', 'key': 'table-list', 'version': 'nothing'})):
            python_param = json.loads(json.dumps(param).replace('{oldest}', python_version['oldest']).replace('{head}', python_version['head']))
            rust_param = json.loads(json.dumps(self.rust_param(param)).replace('{oldest}', rust_version['oldest']).replace('{head}', rust_version['head']))
            one, two = self.python(name, python_param), self.rust(name, rust_param)
            python_said = self.made_aliased(normalized(self.said(one, {}, self.example.root)), self.made_python)
            rust_said = self.made_aliased(normalized(self.said(two, {}, self.rust_root)), self.made_rust)
            if python_said != rust_said and os.environ.get('DMT_PARITY_DUMP'):
                for side, said in (('python', python_said), ('rust', rust_said)):
                    with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}.json'), 'w', encoding='utf-8') as f:
                        json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
            self.assertEqual(python_said, rust_said, f'{name} {param}')
        both('canvas/list', {})
        both('canvas/remove', {'database': 'cloud', 'id': made['id']})
        both('canvas/remove', {'database': 'cloud', 'id': made['id']})
        both('canvas/list', {'database': 'cloud'})
        self.files_same()


class TestScope(TestCanvasReading):
    """scopes of every holder (a database, a check plan, a migration plan) made, filled, grouped, ordered,
    imported, derived, named by text and by reference, and used to narrow a canvas, by each: every answer the
    same and the same files left"""

    def test_readings_and_canvases(self):
        pass

    def test_scopes(self):
        both = self.both
        for tool in ('', 'check', 'migration', 'check-input', 'nothing'):
            both('scope/holder/list', {'tool': tool})
        plan = self.one
        for holder in ('cloud', 'legacy', plan, self.three, 'nobody'):
            both('scope/list', {'holder': holder})
        both('scope/list', {'holder': plan, 'database': 'target'})
        both('scope/list', {'holder': plan, 'database': 'nothing'})
        for scope_type in ('table', 'choice', 'nothing'):
            both('scope/candidate/list', {'holder': 'cloud', 'type': scope_type})
        members = both('scope/create', {'holder': 'cloud', 'type': 'table', 'name': 'Members', 'itemList': ['new_member', {'name': 'エリア'}, 'nothing', {'logical': 'new_room'}, 'new_member'], 'description': 'what is checked'})['data']['scope']
        kinds = both('scope/create', {'holder': 'cloud', 'type': 'choice'})['data']['scope']
        both('scope/create', {'holder': 'cloud', 'type': 'table'})
        both('scope/create', {'holder': 'cloud', 'type': 'nothing'})
        both('scope/create', {'holder': 'cloud', 'type': 'table', 'itemList': [{}]})
        both('scope/create', {'holder': plan, 'type': 'table', 'name': 'Of the plan', 'itemList': ['new_member']})
        mid = members['id']
        both('scope/get', {'holder': 'cloud', 'id': mid})
        both('scope/get', {'holder': 'cloud', 'id': 'nothing'})
        both('scope/update', {'holder': 'cloud', 'id': mid, 'name': 'Members again', 'description': 'changed'})
        both('scope/update', {'holder': 'cloud', 'id': mid, 'name': ' '})
        both('scope/item/add', {'holder': 'cloud', 'id': mid, 'itemList': ['new_area', {'logical': 'new_estate', 'name': '物件基本'}, 'new_member']})
        group = both('scope/group/create', {'holder': 'cloud', 'id': mid, 'name': 'Main', 'itemList': ['new_member', 'new_unit']})['data']['scope']['group']
        both('scope/group/create', {'holder': 'cloud', 'id': mid})
        for bad in ('all', 'a:b', 'main', ''):
            both('scope/group/create', {'holder': 'cloud', 'id': mid, 'name': bad})
        both('scope/group/update', {'holder': 'cloud', 'id': mid, 'group': 'Main', 'name': 'Masters', 'description': 'the masters'})
        both('scope/group/update', {'holder': 'cloud', 'id': mid, 'group': 'nothing', 'name': 'x'})
        both('scope/item/add', {'holder': 'cloud', 'id': mid, 'itemList': ['new_area'], 'groupList': ['Masters', 'Group 2']})
        both('scope/item/add', {'holder': 'cloud', 'id': mid, 'itemList': ['new_area'], 'groupList': ['nothing']})
        both('scope/group/item/set', {'holder': 'cloud', 'id': mid, 'group': 'Masters', 'itemList': ['new_room', 'new_estate']})
        both('scope/group/item/set', {'holder': 'cloud', 'id': mid, 'group': group['id'], 'itemList': ['new_member'], 'isIn': False})
        both('scope/item/move', {'holder': 'cloud', 'id': mid, 'item': 'new_area', 'before': 'new_member'})
        both('scope/item/move', {'holder': 'cloud', 'id': mid, 'item': 'new_member', 'after': 'new_area'})
        both('scope/item/move', {'holder': 'cloud', 'id': mid, 'item': {'name': 'エリア'}})
        both('scope/item/move', {'holder': 'cloud', 'id': mid, 'item': 'new_area', 'before': 'new_area'})
        both('scope/item/move', {'holder': 'cloud', 'id': mid, 'item': 'nothing'})
        both('scope/item/move', {'holder': 'cloud', 'id': mid, 'item': 'new_area', 'before': 'new_room', 'after': 'new_room'})
        both('scope/item/remove', {'holder': 'cloud', 'id': mid, 'itemList': ['new_room', {'name': 'nothing'}]})
        both('scope/get', {'holder': 'cloud', 'id': mid})
        for text in ('Members again', 'members again:Masters', 'Members again:{Masters,Group 2}', 'Members again:all', mid, 'nothing', 'Members again:nothing', ':'):
            both('scope/ref/resolve', {'holder': 'cloud', 'text': text})
        both('scope/select', {'ref': {'holder': 'cloud', 'scope': mid, 'groupList': [group['id']]}})
        both('scope/select', {'ref': {'holder': 'cloud', 'scope': mid}, 'database': 'nothing'})
        both('scope/select', {'ref': {'scope': mid}})
        # derived, copied, imported, ordered
        for kind, more in (('both', {}), ('global', {'groupList': ['Masters']}), ('local', {'name': 'Local ones'}), ('nothing', {})):
            both('scope/derive', {'holder': 'cloud', 'id': mid, 'kind': kind, **more})
        both('scope/derive', {'holder': 'cloud', 'id': mid, 'into': kinds['id']})
        both('scope/derive', {'holder': 'cloud', 'id': kinds['id']})
        copy = both('scope/duplicate', {'holder': 'cloud', 'id': mid})['data']['scope']
        both('scope/duplicate', {'holder': 'cloud', 'id': mid, 'name': 'Given'})
        both('scope/import', {'holder': plan, 'source': {'holder': 'cloud', 'scope': mid}})
        both('scope/import', {'holder': 'cloud', 'source': {'holder': 'cloud', 'scope': mid}})
        both('scope/import', {'holder': 'cloud', 'source': {'holder': 'nobody', 'scope': mid}})
        both('scope/import/candidate/list', {'holder': plan})
        both('scope/import/candidate/list', {'holder': 'cloud'})
        both('scope/move', {'holder': 'cloud', 'id': copy['id'], 'before': mid})
        both('scope/move', {'holder': 'cloud', 'id': mid})
        both('scope/move', {'holder': 'cloud', 'id': mid, 'before': kinds['id']})
        both('scope/move', {'holder': 'cloud', 'id': 'nothing'})
        both('scope/missing/remove', {'holder': 'cloud', 'id': copy['id']})
        both('scope/list', {'holder': 'cloud'})
        # a canvas narrowed by them
        canvas = self.python('canvas/list', {'database': 'cloud'})['data']['canvasList'][0]['id']
        for table_scope, choice_scope in (({'scope': mid}, None), ({'scope': mid, 'groupList': [group['id']]}, {'from': 'tables', 'kind': 'global'}), (None, {'scope': kinds['id']}),
                                          ({'scope': 'nothing'}, None), ({'holder': 'legacy', 'scope': mid}, None), ({'scope': kinds['id']}, None)):
            both('canvas/get', {'database': 'cloud', 'id': canvas, 'tableScope': table_scope, 'choiceScope': choice_scope})
        # what a plan takes from them keeps them
        self.both('check/plan/param/set', {'id': plan, 'param': {'id': 'target', 'type': 'database', 'database': 'cloud', 'tableScope': {'holder': 'cloud', 'scope': mid, 'groupList': [group['id']]}}})
        both('scope/get', {'holder': 'cloud', 'id': mid})
        both('scope/group/remove', {'holder': 'cloud', 'id': mid, 'group': group['id']})
        both('scope/remove', {'holder': 'cloud', 'id': mid})
        both('scope/group/remove', {'holder': 'cloud', 'id': mid, 'group': 'Group 2'})
        both('scope/remove', {'holder': 'cloud', 'id': copy['id']})
        both('scope/remove', {'holder': 'cloud', 'id': copy['id']})
        both('scope/list', {'holder': 'cloud'})
        self.files_same()


class TestSuggestAndOrder(TestCanvasReading):
    """suggestions of tables and columns over what was read of two databases, narrowed by scopes or not, by each:
    every answer the same and the same files"""

    def test_readings_and_canvases(self):
        pass

    def test_suggestions_and_orders(self):
        both = self.both
        both('suggest/list', {})
        legacy, cloud = {'database': 'legacy'}, {'database': 'cloud'}
        source_list = [one['logical'] for one in self.python('database/table/list', {'id': 'legacy'})['data']['tableList']]
        target_list = [one['logical'] for one in self.python('database/table/list', {'id': 'cloud'})['data']['tableList']]
        for table in source_list + ['nothing']:
            both('suggest/table/match', {'source': legacy, 'table': table, 'target': cloud})
        both('suggest/table/match', {'source': legacy, 'table': source_list[0], 'target': cloud, 'limit': 2})
        for more in ({}, {'scoreMin': 0.3}, {'scoreMin': 0.95}, {'tableList': source_list[:2]}):
            both('suggest/table/pair', {'source': legacy, 'target': cloud, **more})
        both('suggest/table/pair', {'source': 'nothing', 'target': cloud})
        both('suggest/table/pair', {'source': {}, 'target': cloud})
        both('suggest/table/pair', {'source': {'database': 'nobody'}, 'target': cloud})
        for source in source_list:
            for target in target_list:
                both('suggest/column/match', {'source': legacy, 'sourceTable': source, 'target': cloud, 'targetTable': target})
        both('suggest/column/match', {'source': legacy, 'sourceTable': 'new_memberbasic', 'target': cloud, 'targetTable': 'new_member', 'excludeList': ['new_name', '作成者'], 'scoreMin': 0.4})
        both('suggest/column/match', {'source': legacy, 'sourceTable': 'new_memberbasic', 'target': cloud, 'targetTable': 'new_member', 'excludeList': 'x'})
        columns = self.python('database/table/get', {'id': 'legacy', 'table': 'new_memberbasic'})['data']['table']['columnList']
        for column in columns:
            both('suggest/column/rank', {'source': legacy, 'sourceTable': 'new_memberbasic', 'column': column['logical'], 'target': cloud, 'targetTable': 'new_member', 'takenList': ['new_name']})
        both('suggest/column/rank', {'source': legacy, 'sourceTable': 'new_memberbasic', 'column': 'nothing', 'target': cloud, 'targetTable': 'new_member'})
        # narrowed by scopes
        scope = both('scope/create', {'holder': 'cloud', 'type': 'table', 'name': 'Some', 'itemList': ['new_member', 'new_area', 'nothing']})['data']['scope']
        narrowed = {'database': 'cloud', 'tableScope': {'scope': scope['id']}, 'choiceScope': {'from': 'tables', 'kind': 'global'}}
        both('suggest/table/pair', {'source': legacy, 'target': narrowed})
        both('suggest/table/match', {'source': legacy, 'table': 'new_memberbasic', 'target': {'database': 'cloud', 'tableScope': {'scope': 'nothing'}}})
        # (the migration orders of tables are a plugin's: tests/test_plugin_mig_order.py, and TestGraphAndRename here)
        self.files_same()



class TestMigPlan(TestCanvasReading):
    """migration plans made, decided (option set mappings, table maps written, proposed, added, taken out), their
    tables worked on, what they depend on processed, their parameters bound, saved in versions, compared, put in
    order and taken out, by each: every answer the same and the same files"""

    def test_readings_and_canvases(self):
        pass

    def decide(self, pid: str) -> None:
        """what a person decides of a plan, as the example decides it, through the apis"""
        from dmt_example.migration_small import _entry, _target
        both = self.both
        choice = {}
        for source, target in (('new_areamailstatus', 'new_areamailstatus'), ('new_listingstatus', 'new_status'), ('new_layout', 'new_layout')):
            proposed = both('mig-plan/choice/propose', {'id': pid, 'source': source, 'target': target})['data']
            choice[source] = both('mig-plan/choice/set', {'id': pid, 'data': proposed, 'key': source.replace('_', '-')})['data']['choiceMap']['key']
        system = [_entry(name, process='skip', reason='written by the platform') for name in ('createdby', 'modifiedby', 'modifiedon')]
        both('mig-plan/map/set', {'id': pid, 'map': 'systemuser', 'data': {
            'target': _target('systemuser'), 'match': 'key', 'write': 'none', 'note': 'found by their sign-in name',
            'matchColumnList': [{'source': 'domainname', 'target': 'domainname', 'stepList': [{'op': 'upn', 'name': 'UPN', 'domainMap': {'CORP': 'example.com'}}]}],
            'columnList': [_entry(name, process='skip', reason='only found') for name in ('systemuserid', 'domainname', 'fullname', 'createdon', 'modifiedon', 'createdby', 'modifiedby')]}})
        both('mig-plan/map/set', {'id': pid, 'map': 'new_propertymaster', 'data': {
            'target': _target('new_propertymaster'), 'match': 'key', 'write': 'create', 'matchColumnList': [{'source': 'new_code', 'target': 'new_code'}],
            'columnList': [_entry('new_propertymasterid', 'new_propertymasterid'), _entry('new_code', 'new_code'), _entry('new_name', 'new_name'),
                           _entry('createdon', 'createdon'), _entry('overriddencreatedon', process='skip', reason='createdon is written into it'), *system]}})
        both('mig-plan/map/set', {'id': pid, 'map': 'new_memberbasic', 'data': {
            'target': _target('new_member'), 'match': 'guid',
            'columnList': [_entry('new_memberbasicid', 'new_memberid'), _entry('createdon', 'createdon'), *system,
                           _entry('new_desiredmasterid', 'new_desiredmasterid'), _entry('new_bonusplan', 'new_bonusplan'),
                           _entry('new_street', 'new_street', stepList=[{'op': 'check-length', 'max': 50, 'name': '桁数の確認'}]),
                           _entry('new_phone', 'new_phone', stepList=[{'op': 'digits', 'name': 'ハイフンを除く'}, {'op': 'check-length', 'max': 15}, {'op': 'text', 'description': 'by hand'}]),
                           _entry('new_phonearea', 'new_phone1'), _entry('new_gone', 'new_phone'), _entry('new_town', 'new_nothing'),
                           _entry('new_contactmethod', 'new_preferredcontact', 'choice', choiceMapInline={'optionList': [{'source': 1, 'target': 10}, {'source': 2, 'target': 99}], 'onMissing': 'fail'}),
                           _entry('new_webjoin', process='undecided'), _entry('new_nowhere', process='skip')]}})
        both('mig-plan/map/set', {'id': pid, 'map': 'new_property', 'data': {
            'target': _target('new_estate'), 'match': 'guid',
            'columnList': [_entry('new_propertyid', 'new_estateid'), _entry('new_name', 'new_name'), _entry('createdon', 'createdon'), *system,
                           _entry('new_propertymasterid', 'new_propertymasterid'), _entry('new_thirdareaid', 'new_thirdareaid'),
                           _entry('new_areamailstatus', 'new_areamailstatus', 'choice', choiceMap=choice['new_areamailstatus']),
                           _entry('new_address', 'new_location', stepList=[{'op': 'check-length', 'max': 100}]),
                           _entry('new_listingstatus', 'new_status', 'choice', choiceMap=choice['new_listingstatus']),
                           _entry('new_name', 'new_source', 'choice', choiceMap='nothing'), _entry('new_name', 'new_source', 'choice'),
                           _entry(target='new_source', process='const', value='Legacy')]}})
        both('mig-plan/map/set', {'id': pid, 'map': 'new_unit', 'data': {
            'target': _target('new_room'), 'match': 'guid',
            'columnList': [_entry('new_unitid', 'new_roomid'), _entry('new_number', 'new_number'), _entry('new_propertyid', 'new_estateid'),
                           _entry('new_layout', 'new_layout', 'choice', choiceMap=choice['new_layout']), _entry('createdon', 'createdon'), *system]}})
        both('mig-plan/map/set', {'id': pid, 'map': 'new_systemuser_new_area', 'data': {
            'target': _target('new_systemuser_new_area'), 'match': 'pair', 'write': 'associate',
            'columnList': [_entry('new_systemuser_new_areaid', 'new_systemuser_new_areaid'), _entry('systemuserid', 'systemuserid'), _entry('new_areaid', 'new_areaid')]}})

    def test_migration_plans(self):
        from tests.fixture import SOURCE_TABLE_LIST
        both = self.both
        both('mig-plan/list', {})
        example = self.python('mig-plan/list', {})['data']['planList'][0]['id']
        both('mig-plan/get', {'id': example})
        for version in ('v1', 'v9'):
            both('mig-plan/get', {'id': example, 'version': version})
        both('mig-plan/get', {'id': 'nobody'})
        both('mig-plan/version/list', {'id': example})
        both('mig-plan/version/compare', {'id': example})
        both('mig-plan/version/compare', {'id': example, 'before': 'v1', 'after': 'v2', 'context': 1})
        # made at once: of the tables named, of those of concern, of none, refused
        one = both('mig-plan/create', {'source': 'legacy', 'target': 'cloud', 'name': 'One', 'tableList': SOURCE_TABLE_LIST})['data']['id']
        both('mig-plan/create', {'source': 'legacy', 'target': 'cloud'})
        both('mig-plan/create', {'name': 'Empty'})
        both('mig-plan/create', {'source': 'nobody'})
        both('mig-plan/create', {'paramList': [{'id': 'other'}]})
        both('mig-plan/create', {'paramList': [{'id': 'source', 'database': 'legacy', 'tableScope': {'scope': 'nothing'}}]})
        three = both('mig-plan/create', {'source': 'legacy', 'target': 'cloud', 'name': 'Three', 'tableList': ['new_area', 'new_unit', 'new_unit'], 'isProposed': False})['data']['id']
        self.decide(one)
        for map_id in SOURCE_TABLE_LIST + ['nothing']:
            both('mig-plan/map/get', {'id': one, 'map': map_id})
        both('mig-plan/get', {'id': one})
        # the option set mappings: proposed, refused, taken out
        both('mig-plan/choice/propose', {'id': one, 'source': 'nothing', 'target': 'new_layout'})
        both('mig-plan/choice/set', {'id': one, 'data': {'source': {}}})
        both('mig-plan/choice/set', {'id': one, 'data': {'source': {'choice': 'new_layout'}, 'target': {'choice': 'new_layout'}, 'onMissing': 'bad'}})
        both('mig-plan/choice/set', {'id': one, 'data': {'name': 'Spare', 'source': {'choice': 'new_layout'}, 'target': {'choice': 'nothing'}, 'optionList': [{'source': 1, 'target': 5}]}, 'key': 'spare'})
        both('mig-plan/choice/remove', {'id': one, 'key': 'new-layout'})
        both('mig-plan/choice/remove', {'id': one, 'key': 'spare'})
        # the columns of a map, one by one; a map proposed again, added three ways, refused, taken out
        both('mig-plan/map/column/set', {'id': one, 'map': 'new_unit', 'entry': {'source': 'new_number', 'process': 'skip', 'reason': 'not needed'}})
        both('mig-plan/map/column/set', {'id': one, 'map': 'new_unit', 'entry': {'target': 'new_note', 'process': 'const', 'value': 'from Legacy'}})
        both('mig-plan/map/column/set', {'id': one, 'map': 'new_unit', 'entry': {'source': 'createdon', 'target': 'createdon', 'process': 'copy'}, 'index': 0})
        both('mig-plan/map/column/set', {'id': one, 'map': 'new_unit', 'entry': {'source': 'createdon', 'process': 'nothing'}})
        both('mig-plan/map/column/set', {'id': one, 'map': 'new_unit', 'entry': {'process': 'copy'}})
        both('mig-plan/map/column/set', {'id': one, 'map': 'new_unit', 'entry': {'target': 'x', 'process': 'const'}})
        both('mig-plan/map/column/set', {'id': one, 'map': 'nothing', 'entry': {'source': 'x', 'process': 'skip'}})
        both('mig-plan/map/propose', {'id': three, 'map': 'new_unit'})
        both('mig-plan/map/set', {'id': three, 'map': 'new_unit', 'data': {'target': {'param': 'target', 'table': 'new_room'}}})
        both('mig-plan/map/propose', {'id': three, 'map': 'new_unit'})
        both('mig-plan/map/set', {'id': three, 'map': 'new_unit', 'data': {'target': None}})
        both('mig-plan/map/set', {'id': three, 'map': 'new_area', 'data': {'isSkipped': 1, 'reason': 'later'}})
        both('mig-plan/map/set', {'id': three, 'map': 'new_area', 'data': {'match': 'nothing'}})
        both('mig-plan/map/set', {'id': three, 'map': 'new_area', 'data': {'write': 'nothing'}})
        both('mig-plan/map/set', {'id': three, 'map': 'new_area', 'data': {'match': 'key', 'matchColumnList': [{'source': 'new_name'}]}})
        both('mig-plan/map/set', {'id': three, 'map': 'nothing', 'data': {}})
        both('mig-plan/map/add', {'id': three, 'add': {'pairList': [{'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'copyOf': 'source', 'logical': 'new_unitnext'}}]}})
        both('mig-plan/map/add', {'id': three, 'add': {'tableList': ['new_property', 'new_systemuser_new_area', 'nothing']}})
        both('mig-plan/map/add', {'id': three, 'add': {'map': {'source': {'param': 'source', 'table': 'new_memberbasic'}, 'target': {'param': 'target', 'table': 'new_member'}, 'columnList': []}}})
        both('mig-plan/map/add', {'id': three, 'add': {'pairList': []}})
        both('mig-plan/map/add', {'id': three, 'add': {}})
        both('mig-plan/map/add', {'id': three, 'add': {'pairList': [{'source': {'param': 'other', 'table': 'x'}}]}})
        both('mig-plan/map/remove', {'id': three, 'map': 'new_area'})
        both('mig-plan/map/remove', {'id': three, 'map': 'new_area'})
        # what a plan says of itself
        map_list = [entry['id'] for entry in self.python('mig-plan/get', {'id': one})['data']['tableMapList']]
        both('mig-plan/update', {'id': one, 'patch': {'note': 'decided', 'option': {'rangeCount': 3, 'abnormal': {'minCount': 10}, 'pageSize': ''},
                                                       'manualList': [{'label': 'Stop the jobs', 'text': 'every night job'}, {'id': 'last', 'label': 'Tell them', 'place': 'after'}],
                                                       'mapIdList': [map_list[-1], 'nothing', map_list[0]]}})
        both('mig-plan/update', {'id': one, 'patch': {'option': {'nothing': 1}}})
        both('mig-plan/update', {'id': one, 'patch': {'manualList': [{'place': 'never'}]}})
        both('mig-plan/update', {'id': one, 'patch': {'manualList': [{'id': 'a'}, {'id': 'a'}]}})
        both('mig-plan/update', {'id': one, 'patch': {'name': ' '}})
        both('mig-plan/update', {'id': one, 'patch': {'option': {'rangeCount': 1, 'stateSeparate': False}}})
        # its tables
        both('mig-plan/table/list', {'id': one})
        for param in ('source', 'target', 'nothing'):
            both('mig-plan/table/list', {'id': one, 'param': param})
        table_list = self.python('mig-plan/table/list', {'id': one})['data']['tableList']
        table_of = {(table['param'], table['logical']): table['id'] for table in table_list}
        estate = table_of[('target', 'new_estate')]
        both('mig-plan/table/get', {'id': one, 'table': estate})
        both('mig-plan/table/get', {'id': one, 'table': estate, 'version': 3})
        both('mig-plan/table/get', {'id': one, 'table': 'new_estate', 'param': 'target'})
        both('mig-plan/table/get', {'id': one, 'table': 'nothing', 'param': 'target'})
        both('mig-plan/table/version/add', {'id': one, 'table': estate, 'note': 'without new_location', 'isMoved': True})
        both('mig-plan/table/column/remove', {'id': one, 'table': estate, 'column': 'new_location'})
        both('mig-plan/table/column/set', {'id': one, 'table': estate, 'data': {'logical': 'new_place', 'name': '所在地', 'type': 'String'}})
        both('mig-plan/depend/rebind', {'id': one, 'table': estate, 'to': 'new_place', 'column': 'new_location', 'side': 'target'})
        both('mig-plan/table/use', {'id': one, 'table': estate, 'version': 1})
        both('mig-plan/depend/drop', {'id': one, 'table': estate, 'column': 'new_place', 'side': 'target'})
        area = table_of[('source', 'new_area')]
        both('mig-plan/table/column/set', {'id': one, 'table': area, 'data': {'logical': 'new_name', 'name': 'エリア名', 'type': 'Memo'}, 'column': 'new_name'})
        both('mig-plan/get', {'id': one})
        both('mig-plan/depend/accept', {'id': one, 'map': 'new_area'})
        master = table_of[('target', 'new_propertymaster')]
        both('mig-plan/table/column/remove', {'id': one, 'table': master, 'column': 'new_code'})
        both('mig-plan/depend/drop', {'id': one, 'table': master, 'column': 'new_code', 'side': 'target'})
        both('mig-plan/depend/rebind', {'id': one, 'table': master, 'to': estate})
        both('mig-plan/depend/accept', {'id': one, 'table': estate})
        both('mig-plan/table/add', {'id': one, 'param': 'target', 'logical': 'new_extra', 'name': 'Extra'})
        both('mig-plan/table/add', {'id': one, 'param': 'source', 'copyFrom': {'table': estate, 'version': 2}})
        both('mig-plan/table/add', {'id': one, 'param': 'nothing', 'logical': 'x'})
        extra = [table['id'] for table in self.python('mig-plan/table/list', {'id': one})['data']['tableList'] if table['logical'] == 'new_extra'][0]
        both('mig-plan/table/set', {'id': one, 'table': extra, 'patch': {'note': 'kept', 'entitySet': 'new_extras', 'primaryId': 'new_extraid'}})
        both('mig-plan/table/remove', {'id': one, 'table': extra})
        both('mig-plan/table/remove', {'id': one, 'table': estate})
        both('mig-plan/choice/copy', {'id': one, 'param': 'target', 'choiceList': ['new_layout', 'nothing']})
        # its parameters
        both('mig-plan/param/set', {'id': one, 'param': {'id': 'target', 'database': None}})
        both('mig-plan/param/set', {'id': one, 'param': {'id': 'target', 'database': 'cloud'}})
        both('mig-plan/param/set', {'id': one, 'param': {'id': 'other'}})
        both('mig-plan/param/set', {'id': one, 'param': {'id': 'source', 'database': 'nobody'}})
        scope = both('scope/create', {'holder': 'legacy', 'type': 'table', 'name': 'Some', 'itemList': ['new_area', 'new_unit']})['data']['scope']
        both('mig-plan/param/set', {'id': one, 'param': {'id': 'source', 'database': 'legacy', 'tableScope': {'scope': scope['id']}, 'choiceScope': {'from': 'tables', 'kind': 'global'}}})
        both('mig-plan/table/list', {'id': one, 'param': 'source'})
        both('mig-plan/create', {'name': 'Scoped', 'paramList': [{'id': 'source', 'database': 'legacy', 'tableScope': {'scope': scope['id']}}], 'target': 'cloud'})
        both('mig-plan/localize', {'id': one, 'param': 'source'})
        both('mig-plan/localize', {'id': one, 'param': 'target', 'choiceList': ['new_layout', 'nothing'], 'isScopeTaken': False})
        both('mig-plan/localize', {'id': one, 'param': 'nothing'})
        both('scope/list', {'holder': one})
        # its versions, its place among the plans
        both('mig-plan/save', {'id': one, 'isNewVersion': True, 'note': 'decided'})
        both('mig-plan/save', {'id': one, 'isNewVersion': True})
        both('mig-plan/update', {'id': one, 'patch': {'description': 'later'}})
        # compared: the text of what each side made differs by its ids and times, so the example's plan is
        # compared whole, the plan made here by what each says of it
        for param in ({'id': one}, {'id': one, 'before': 'v1', 'after': 'unsaved', 'context': None}):
            python_said, rust_said = self.python('mig-plan/version/compare', param), self.rust('mig-plan/version/compare', self.rust_param(param))
            self.assertEqual((python_said['code'], len(python_said['data']['itemList'])), (rust_said['code'], len(rust_said['data']['itemList'])))
        both('mig-plan/update', {'id': example, 'patch': {'description': 'line one\nline two\n', 'mapIdList': ['new_unit', 'new_area']}})
        both('mig-plan/map/remove', {'id': example, 'map': 'new_property'})
        both('mig-plan/version/compare', {'id': example})
        both('mig-plan/version/compare', {'id': example, 'before': 'v1', 'after': 'unsaved', 'context': None})
        both('mig-plan/version/compare', {'id': example, 'before': 'nothing'})
        both('mig-plan/version/checkout', {'id': one, 'version': 'v1'})
        both('mig-plan/version/checkout', {'id': one, 'version': 'v1', 'isDiscarded': True})
        both('mig-plan/update', {'id': one, 'patch': {'description': 'thrown away'}})
        both('mig-plan/discard', {'id': one})
        both('mig-plan/save', {'id': one})
        both('mig-plan/version/alias/set', {'id': one, 'version': 'v2', 'alias': 'decided'})
        both('mig-plan/version/alias/set', {'id': one, 'version': 'v9', 'alias': 'none'})
        both('mig-plan/version/list', {'id': one})
        both('mig-plan/version/remove', {'id': one, 'version': 'v1'})
        both('mig-plan/version/remove', {'id': one, 'version': 'decided'})
        both('mig-plan/version/remove', {'id': one, 'version': 'v1'})
        both('mig-plan/version/list', {'id': one})
        both('mig-plan/move', {'id': three, 'before': example})
        both('mig-plan/move', {'id': one})
        both('mig-plan/move', {'id': one, 'before': one})
        both('mig-plan/list', {})
        both('mig-plan/remove', {'id': three})
        both('mig-plan/remove', {'id': three})
        both('mig-plan/list', {})
        self.files_same()

    def test_check_plans_of_migration_plans(self):
        """a check plan given a migration plan: made of it, its actions taking their rules from its table maps,
        written into the actions, its option set mappings copied, localized; a check plan narrowed by a scope;
        suggestions over a plan's parameter"""
        both = self.both
        example = self.python('mig-plan/list', {})['data']['planList'][0]['id']
        pid = both('check/plan/create', {'name': 'Of the migration', 'migPlan': example})['data']['id']
        both('check/plan/create', {'migPlan': 'nobody'})
        both('check/plan/get', {'id': pid})
        both('check/plan/table-map/list', {'id': pid, 'param': 'migration'})
        both('check/plan/table-map/list', {'id': pid, 'param': 'source'})
        action_list = self.python('check/plan/get', {'id': pid})['data']['actionList']
        for action in action_list:
            both('check/plan/action/get', {'id': pid, 'action': action['id']})
        both('check/plan/action/add', {'id': pid, 'add': {'from': 'table-map', 'param': 'migration', 'mapList': ['new_unit', 'new_systemuser_new_area']}})
        both('check/plan/action/add', {'id': pid, 'add': {'from': 'table-map', 'param': 'migration', 'mapList': ['nothing']}})
        both('check/plan/action/add', {'id': pid, 'add': {'from': 'table-map', 'param': 'migration', 'mapList': ['new_unit']}})
        both('check/plan/action/add', {'id': pid, 'add': {'from': 'table-map', 'param': 'source', 'mapList': ['new_unit']}})
        both('check/plan/choice/import', {'id': pid, 'param': 'migration', 'key': 'new-layout', 'name': 'Layouts'})
        both('check/plan/choice/import', {'id': pid, 'param': 'migration', 'key': 'new-layout'})
        both('check/plan/choice/import', {'id': pid, 'param': 'migration', 'key': 'nothing'})
        both('check/plan/action/inline', {'id': pid, 'action': action_list[0]['id']})
        both('check/plan/action/inline', {'id': pid, 'action': 'nothing'})
        both('check/exec/create', {'plan': pid, 'name': 'Of the migration'})
        both('check/plan/localize', {'id': pid, 'param': 'migration'})
        both('check/plan/localize', {'id': pid, 'param': 'nothing'})
        both('check/plan/param/remove', {'id': pid, 'param': 'migration'})
        both('check/plan/get', {'id': pid})
        # the migration plan changed under a check plan given it: a map gone, the plan gone
        other = both('check/plan/create', {'name': 'Second', 'migPlan': example})['data']['id']
        both('mig-plan/map/remove', {'id': example, 'map': 'new_area'})
        both('mig-plan/save', {'id': example})
        both('check/plan/get', {'id': other})
        both('check/plan/param/set', {'id': other, 'param': {'id': 'migration', 'type': 'mig-plan', 'plan': None}})
        both('check/plan/get', {'id': other})
        both('check/plan/param/set', {'id': other, 'param': {'id': 'migration', 'type': 'mig-plan', 'plan': 'nobody'}})
        both('check/plan/param/set', {'id': other, 'param': {'id': 'migration', 'type': 'mig-plan', 'plan': example}})
        # a check plan narrowed by scopes
        scope = both('scope/create', {'holder': 'legacy', 'type': 'table', 'name': 'Some', 'itemList': ['new_area', 'new_unit']})['data']['scope']
        both('check/plan/param/set', {'id': other, 'param': {'id': 'source', 'type': 'database', 'database': 'legacy', 'tableScope': {'scope': scope['id']}, 'choiceScope': {'from': 'tables', 'kind': 'global'}}})
        both('check/plan/param/set', {'id': other, 'param': {'id': 'target', 'type': 'database', 'database': 'cloud', 'tableScope': {'scope': 'nothing'}}})
        both('check/plan/get', {'id': other})
        both('check/plan/table/list', {'id': other, 'param': 'source'})
        both('scope/create', {'holder': other, 'type': 'table', 'name': 'Its own', 'itemList': ['new_room']})
        both('check/plan/get', {'id': other})
        both('check/plan/localize', {'id': other, 'param': 'source'})
        both('check/plan/localize', {'id': other, 'param': 'target', 'choiceList': ['new_layout', 'nothing'], 'isScopeTaken': False})
        # suggestions over a plan's parameter
        both('suggest/table/pair', {'source': {'plan': example, 'param': 'source'}, 'target': {'plan': example, 'param': 'target'}})
        both('suggest/table/match', {'source': {'plan': other, 'param': 'source'}, 'table': 'new_unit', 'target': {'plan': example, 'param': 'target'}})
        both('suggest/column/match', {'source': {'plan': other, 'param': 'source'}, 'sourceTable': 'new_unit', 'target': {'database': 'cloud'}, 'targetTable': 'new_room'})
        both('suggest/table/pair', {'source': {'plan': 'nobody', 'param': 'source'}, 'target': {'database': 'cloud'}})
        both('suggest/table/pair', {'source': {'plan': example, 'param': 'nothing'}, 'target': {'database': 'cloud'}})
        both('check/plan/list', {})
        self.files_same()


class TestScan(TestCanvasReading):
    """the scans of a database run by each (its names, its option sets, its tables), canvases given tables read
    now and read again, a table read live: every answer the same and the same files, the times each side read
    put aside"""

    def test_readings_and_canvases(self):
        pass

    @staticmethod
    def read_time_put_aside(value):
        """when each side read a table (tableTime: { logical: time }); the size of a file of a reading, which says
        where its local database lies (the workspace of each side)"""
        if isinstance(value, dict):
            return {key: ({logical: '<time>' for logical in one} if key == 'tableTime' and isinstance(one, dict) else '<size>' if key == 'size' and isinstance(one, int)
                          else TestScan.read_time_put_aside(one)) for key, one in value.items()}
        if isinstance(value, list):
            return [TestScan.read_time_put_aside(one) for one in value]
        return value

    def made_aliased(self, value, made: dict):
        return self.read_time_put_aside(super().made_aliased(value, made))

    def files_same(self):
        """the readings say where their local database lies: in the workspace of each side"""
        python = self.said(normalized(workspace_files(self.example.root)), {}, self.example.root)
        rust = self.said(normalized(workspace_files(self.rust_root)), {}, self.rust_root)
        self.assertEqual(self.made_aliased(python, self.made_python), self.made_aliased(rust, self.made_rust))

    def test_scans_and_tables_read_now(self):
        both = self.both
        for database in ('legacy', 'cloud', 'nobody'):
            both('database/action/list', {'id': database})
            both('database/action/progress', {'id': database})
        for action in ('scan-table-list', 'scan-choice-list', 'scan-all', 'scan-custom', 'scan-system', 'scan-intersect', 'scan-plan', 'nothing'):
            both('database/action/run', {'id': 'legacy', 'action': action})
        both('database/action/run', {'id': 'cloud', 'action': 'scan-choice-list', 'param': {'scope': 'all', 'columns': True}})
        both('database/action/run', {'id': 'cloud', 'action': 'scan-choice-list', 'param': {'scope': 'global', 'columns': True}})
        both('database/action/run', {'id': 'cloud', 'action': 'scan-choice-list', 'param': {'scope': 'nothing'}})
        both('database/action/run', {'id': 'cloud', 'action': 'scan-all', 'param': {'scope': 'all'}})
        both('database/action/run', {'id': 'cloud', 'action': 'scan-custom'})
        for database in ('legacy', 'cloud'):
            both('database/action/list', {'id': database})
            both('canvas/list', {'database': database})
            both('database/table/list', {'id': database})
            both('database/choice/list', {'id': database})
        canvas = both('canvas/create', {'database': 'legacy', 'name': 'Two tables', 'tableList': ['new_area', 'new_unit', 'new_area']})['data']['id']
        both('canvas/create', {'database': 'legacy', 'tableList': ['nothing']})
        both('canvas/table/add', {'database': 'legacy', 'id': canvas, 'tableList': ['new_property']})
        both('canvas/table/add', {'database': 'legacy', 'id': canvas, 'tableList': ['nothing']})
        both('canvas/refresh', {'database': 'legacy', 'id': canvas})
        empty = both('canvas/create', {'database': 'cloud', 'name': 'Empty'})['data']['id']
        both('canvas/refresh', {'database': 'cloud', 'id': empty})
        for one in self.python('canvas/list', {'database': 'cloud'})['data']['canvasList']:
            if one.get('origin') == 'action':
                both('canvas/refresh', {'database': 'cloud', 'id': one['id']})
        both('canvas/table/add', {'database': 'cloud', 'id': self.python('canvas/list', {'database': 'cloud'})['data']['canvasList'][0]['id'], 'tableList': ['new_room']})
        for table in ('new_area', 'new_memberbasic', 'nothing'):
            both('database/table/get', {'id': 'legacy', 'table': table, 'isLive': True})
        both('database/item/version/list', {'id': 'legacy', 'key': 'table-list'})
        both('database/item/version/list', {'id': 'cloud', 'key': 'choice-list'})
        self.files_same()


class TestScanWebApi(TestScan):
    """the scans of TestScan, the two databases reached through the Web API (the mock of
    dmt/local/mock_webapi.py): its metadata read by each, a table at a time"""

    def prepare(self) -> None:
        from dmt.local.mock_webapi import MockServer
        from dmt.local.store import LocalDataverse
        super().prepare()
        project = self.example.project
        for database in ('legacy', 'cloud'):
            server = MockServer(LocalDataverse(project.path('local-db', database)), option={'token': f'token-{database}'}).start()
            self.addCleanup(server.stop)
            self.assertEqual(self.python('connection/update', {'id': f'{database}-local', 'patch': {'method': 'webapi', 'url': server.url, 'auth': {'kind': 'bearer'}}})['code'], 0)
            self.assertEqual(self.python('connection/secret/set', {'id': f'{database}-local', 'secret': {'token': f'token-{database}'}})['code'], 0)


class TestMigExec(TestCanvasReading):
    """migration executions made of a plan, bound, run by each in its process (a page of records at a time,
    written into its own copy of the local databases), read, reported, ended and taken out: every answer the same,
    the same files, and the same run folders (their journals, every record's outcome, the id maps)"""

    def test_readings_and_canvases(self):
        pass

    @staticmethod
    def size_put_aside(value):
        """how large the pack of an execution would be: its run folder says the process of each run, whose number has
        as many digits as the system gave it (the files are compared with it put aside)"""
        if isinstance(value, dict):
            return {key: '<size>' if key == 'size' and 'fileCount' in value else TestMigExec.size_put_aside(one) for key, one in value.items()}
        if isinstance(value, list):
            return [TestMigExec.size_put_aside(one) for one in value]
        return value

    def made_aliased(self, value, made: dict):
        return self.size_put_aside(super().made_aliased(value, made))

    def test_executions(self):
        both = self.both
        example = self.python('mig-plan/list', {})['data']['planList'][0]['id']
        both('mig-exec/list', {})
        made = both('mig-exec/create', {'plan': example, 'name': 'First'})['data']['id']
        both('mig-exec/create', {'plan': 'nobody'})
        both('mig-exec/get', {'id': made})
        both('mig-exec/get', {'id': 'nobody'})
        both('mig-exec/frozen', {'id': made})
        # one action at a time: the log of a run in the order its actions end, the same in both
        both('mig-exec/bind', {'id': made, 'maxConcurrency': 1, 'abnormal': {'minCount': 500}})
        both('mig-exec/bind', {'id': made, 'binding': {'source': {'connection': 'nothing'}}})
        both('mig-exec/bind', {'id': made, 'binding': {'other': {}}})
        both('mig-exec/bind', {'id': made, 'binding': {'source': {'connection': 'legacy-local'}, 'target': {}}})
        # runs in a scope: up to an action, then a number of actions (the step of every run done again first)
        both('mig-exec/run', {'id': made, 'isDetached': False, 'untilAction': 'preflight-table.target'})
        both('mig-exec/get', {'id': made})
        both('mig-exec/run', {'id': made, 'isDetached': False, 'actionLimit': 4})
        both('mig-exec/get', {'id': made})
        both('mig-exec/run', {'id': made, 'isDetached': False})
        both('mig-exec/get', {'id': made})
        both('mig-exec/report', {'id': made})
        both('mig-exec/outcome/list', {'id': made})
        both('mig-exec/outcome/list', {'id': made, 'outcome': 'created', 'limit': 3})
        both('mig-exec/outcome/list', {'id': made, 'table': 'new_unit'})
        both('mig-exec/event/list', {'id': made, 'since': 2, 'limit': 5})
        both('mig-exec/export/size', {'id': made})
        both('mig-exec/run', {'id': made, 'isDetached': False})
        both('mig-exec/exit', {'id': made})
        both('mig-exec/pause', {'id': made})
        second = both('mig-exec/create', {'plan': example, 'binding': {'target': {'connection': 'cloud-local'}}, 'maxConcurrency': 3})['data']['id']
        both('mig-exec/update', {'id': second, 'patch': {'name': 'Second', 'note': 'later'}})
        both('mig-exec/update', {'id': second, 'patch': {'name': ' '}})
        both('mig-exec/manual/done', {'id': second, 'action': 'nothing'})
        both('mig-exec/exit', {'id': second, 'note': 'not needed'})
        both('mig-exec/exit', {'id': second})
        both('mig-exec/report', {'id': second})
        both('mig-exec/list', {})
        both('mig-exec/remove', {'id': second})
        both('mig-exec/remove', {'id': second})
        both('mig-exec/list', {})
        self.files_same()
        python_run = self.made_aliased(run_files(self.example.root), self.made_python)
        rust_run = self.made_aliased(run_files(self.rust_root), self.made_rust)
        self.assertEqual(sorted(python_run), sorted(rust_run))
        for path in python_run:
            self.assertEqual(python_run[path], rust_run[path], path)


class TestMigExecWebApi(TestMigExec):
    """the executions of TestMigExec, the two databases reached through the Web API (the mock of
    dmt/local/mock_webapi.py): records written in $batch requests, rows found by their columns"""

    def prepare(self) -> None:
        from dmt.local.mock_webapi import MockServer
        from dmt.local.store import LocalDataverse
        super().prepare()
        project = self.example.project
        for database in ('legacy', 'cloud'):
            server = MockServer(LocalDataverse(project.path('local-db', database)), option={'token': f'token-{database}'}).start()
            self.addCleanup(server.stop)
            self.url_python[database] = server.url
            self.assertEqual(self.python('connection/update', {'id': f'{database}-local', 'patch': {'method': 'webapi', 'url': server.url, 'auth': {'kind': 'bearer'}}})['code'], 0)
            self.assertEqual(self.python('connection/secret/set', {'id': f'{database}-local', 'secret': {'token': f'token-{database}'}})['code'], 0)

    def files_same(self):
        """the connections of each side name the mock of its own databases"""
        python = json.loads(json.dumps(normalized(workspace_files(self.example.root))))
        text = json.dumps(normalized(workspace_files(self.rust_root)))
        for database, url in self.url_rust.items():
            text = text.replace(url, self.url_python[database])
        rust = json.loads(text)
        for database in self.url_rust:
            # the copy's connection pointed at its mock: one version more
            note_list = rust[f'{database}-local']['noteList']
            if len(note_list) == len(python[f'{database}-local']['noteList']) + 1 and 'changed' in note_list:
                note_list.remove('changed')
        self.assertEqual(self.made_aliased(python, self.made_python), self.made_aliased(rust, self.made_rust))

    def setUp(self):
        """each side writes into its own databases: the copy of the workspace is reached through a mock of its own"""
        from dmt.local.mock_webapi import MockServer
        from dmt.local.store import LocalDataverse
        self.url_python, self.url_rust = {}, {}
        super().setUp()
        for database in ('legacy', 'cloud'):
            server = MockServer(LocalDataverse(os.path.join(self.rust_root, 'local-db', database)), option={'token': f'token-{database}'}).start()
            self.addCleanup(server.stop)
            self.url_rust[database] = server.url
            self.assertEqual(self.rust('connection/update', {'id': f'{database}-local', 'patch': {'url': server.url}})['code'], 0)


class TestDiagram(TestCanvasReading):
    """diagrams held and imported (from a file, from the blocks of the documents of a doc page), attached, put in
    order, taken again from their sources, relinked, kept as held and taken out, by each"""

    def test_readings_and_canvases(self):
        pass

    def sources_write(self) -> None:
        """the same sources in the folder of each workspace"""
        page = '<!-- renderComp=CardDiagram,title=Flow -->\n\n```yaml\nnodes:\n  - id: a\nconnections: []\n```\n\nText.\n\n' \
               '<!-- renderComp=CardDiagramSwitch -->\n```yaml\nsceneList:\n  - id: one\n```\n<!-- renderComp=Other -->\n```\nx: 1\n```\n'
        for root in (self.example.root, self.rust_root):
            os.makedirs(os.path.join(root, 'diagram-in', 'page', 'part'), exist_ok=True)
            with open(os.path.join(root, 'diagram-in', 'one.yaml'), 'w', encoding='utf-8') as f:
                f.write('nodes:\n  - id: n1\n    label: One\nconnections: []\n')
            with open(os.path.join(root, 'diagram-in', 'page', 'index.md'), 'w', encoding='utf-8') as f:
                f.write(page)
            with open(os.path.join(root, 'diagram-in', 'page', 'part', 'more.md'), 'w', encoding='utf-8') as f:
                f.write('<!-- renderComp=CardDiagramAnimation -->\n~~~\ndiagram:\n  nodes: []\nstateList: []\n~~~\n')

    def test_diagrams(self):
        both = self.both
        self.sources_write()
        both('diagram/list', {})
        held = both('diagram/create', {'name': 'Held', 'data': {'nodes': [{'id': 'x'}], 'connections': []}, 'attachList': ['/database/legacy', '/database/legacy']})['data']['id']
        both('diagram/create', {})
        both('diagram/create', {'format': 'nothing'})
        both('diagram/create', {'format': 'card-diagram-switch', 'data': {'nodes': []}})
        both('diagram/create', {'data': 'text'})
        both('diagram/get', {'id': held})
        both('diagram/update', {'id': held, 'name': 'Held again', 'data': {'sceneList': []}, 'format': 'card-diagram-switch'})
        both('diagram/update', {'id': held, 'description': 'what it shows'})
        both('diagram/attach', {'id': held, 'path': 'database//cloud/'})
        both('diagram/detach', {'id': held, 'path': '/database/legacy'})
        both('diagram/list', {'path': '/database/cloud'})
        file_source = both('diagram/source/create', {'path': 'diagram-in/one.yaml'})['data']['id']
        page_source = both('diagram/source/create', {'path': 'diagram-in/page', 'name': 'The page'})['data']['id']
        gone = both('diagram/source/create', {'path': 'diagram-in/nothing'})['data']['id']
        both('diagram/source/create', {'path': ' '})
        both('diagram/source/list', {})
        for sid in (file_source, page_source, gone, 'nobody'):
            both('diagram/source/scan', {'id': sid})
        offer = self.python('diagram/source/scan', {'id': page_source})['data']['candidateList']
        imported = both('diagram/import', {'source': page_source, 'locatorList': [one['locator'] for one in offer], 'attachList': ['/database/cloud']})['data']['diagramList']
        from_file = both('diagram/import', {'source': file_source, 'locatorList': [{'file': 'one.yaml'}]})['data']['diagramList'][0]['id']
        both('diagram/import', {'source': file_source, 'locatorList': [{'file': 'nothing.yaml'}]})
        both('diagram/import', {'source': gone, 'locatorList': []})
        both('diagram/source/scan', {'id': page_source})
        for root in (self.example.root, self.rust_root):
            with open(os.path.join(root, 'diagram-in', 'one.yaml'), 'w', encoding='utf-8') as f:
                f.write('nodes:\n  - id: n2\nconnections: []\n')
        both('diagram/get', {'id': from_file})
        both('diagram/import/refresh', {'id': from_file})
        both('diagram/import/refresh', {'id': held})
        both('diagram/update', {'id': from_file, 'data': {'nodes': []}})
        both('diagram/import/locate', {'id': imported[0]['id'], 'locator': {'document': 'index.md', 'block': 1}})
        both('diagram/import/locate', {'id': imported[1]['id'], 'locator': {'document': 'index.md', 'block': 9}})
        both('diagram/source/update', {'id': file_source, 'name': 'Renamed'})
        both('diagram/source/update', {'id': gone, 'path': 'diagram-in/one.yaml'})
        both('diagram/source/update', {'id': 'nobody', 'name': 'x'})
        both('diagram/import/drop', {'id': from_file})
        both('diagram/move', {'id': from_file, 'before': held})
        both('diagram/move', {'id': held})
        both('diagram/move', {'id': held, 'before': held})
        both('diagram/source/move', {'id': gone, 'before': file_source})
        both('diagram/source/list', {})
        both('diagram/list', {})
        both('diagram/remove', {'id': held})
        both('diagram/remove', {'id': held})
        both('diagram/list', {})
        self.files_same()


class TestGraphAndRename(TestCanvasReading):
    """a workspace holding an example instance (made by python before it is copied) drawn as graphs by each, its
    data folders listed, its resources of every kind renamed by their paths, messages sent to its resources, the
    operators of a value tried: every answer the same and the same files left"""

    def prepare(self) -> None:
        super().prepare()
        from dmt_example.build import example_add
        example_add(self.example.project, 'small')

    def test_readings_and_canvases(self):
        pass

    @staticmethod
    def elapsed_put_aside(value):
        """how long a request took: when each side asked"""
        if isinstance(value, dict):
            return {key: '<ms>' if key == 'elapsedMs' else TestGraphAndRename.elapsed_put_aside(one) for key, one in value.items()}
        if isinstance(value, list):
            return [TestGraphAndRename.elapsed_put_aside(one) for one in value]
        return value

    def made_aliased(self, value, made: dict):
        return self.elapsed_put_aside(super().made_aliased(value, made))

    def files_same(self):
        """the readings say where their local database lies: in the workspace of each side"""
        TestScan.files_same(self)

    def graphs(self):
        for name in ('project/graph', 'check/graph', 'data/folder/list', 'example/list'):
            self.both(name, {})

    def test_graphs_renames_and_messages(self):
        both = self.both
        from dmt.core.project import Project
        workspace = Project(self.example.root).workspace
        by_kind = {}
        for record in workspace.records():
            by_kind.setdefault(record.get('kind'), []).append(record['key'])
        example_database = [key for key in by_kind['database'] if key not in ('legacy', 'cloud')]
        # what the example did not make: a scope; a migration order planned by the plugin of the workspace (python runs
        # its code itself, Rust asks the plugin's host: the Rust graph draws what its instance holds, and renames it by its path)
        scope = both('scope/create', {'holder': 'cloud', 'type': 'table', 'name': 'Members', 'itemList': ['new_member', 'new_area']})['data']['scope']
        both('scope/create', {'holder': self.one, 'type': 'table', 'name': 'Of the plan', 'itemList': ['new_member']})
        planning = {'kind': 'mig-order-planning', 'id': 'mig-order-planning'}
        self.graphs()
        scan = next(one['ref'] for one in self.python('item/find', {'type': 'dmt.table-scan/1'})['data']['itemList'] if one['ref']['resource']['id'] == 'cloud')
        order = both('action/run', {'resource': planning, 'action': 'plan', 'input': {'scan': scan}, 'param': {'name': 'All of cloud'}})['data']['execution']['outputList'][0]['ref']['item']
        both('action/run', {'resource': planning, 'action': 'plan', 'input': {'scan': scan, 'scope': {'resource': {'kind': 'database', 'id': 'cloud'}, 'item': f'scope.{scope["id"]}'}}})
        self.graphs()
        both('check-input/graph', {})
        self.one_api(planning, order, scope)
        self.one_api_write(planning, order, scope, scan)
        both('api/system/list', {})
        both('message/action/list', {})
        both('etl/op/list', {})
        for step_list, value in (([{'op': 'trim'}, {'op': 'upper'}], '  ab '), ([{'op': 'nothing'}], 1), ([{'op': 'trim'}], 3),
                                 ([{'op': 'number'}], 'x'), ([{'op': 'format', 'pattern': '{a}-{b}'}], 'v'), ([], None)):
            both('etl/step/apply', {'stepList': step_list, 'value': value, 'row': {'a': 'A', 'b': 2}})
        # renamed by their paths, every kind
        mig_plan = by_kind['mig-plan'][0]
        canvas = next(one for one in by_kind.get('canvas', []) if one.startswith('cloud.'))
        for path in ('/connection/legacy-local', '/database/cloud', f'/pool/{by_kind["pool"][0]}', f'/database/cloud/canvas/{canvas.split(".", 2)[2]}',
                     f'/database/cloud/scope/{scope["id"]}', f'/mig-plan/{mig_plan}', f'/mig-exec/{by_kind["mig-exec"][0]}',
                     f'/diagram/{by_kind["diagram"][0]}', f'/check/plan/{self.one}', f'/check/exec/{by_kind["check-exec"][0]}', f'/check/plan/{self.three}/table/nothing',
                     '/api/local', '/nothing/at/all', '/check-input/plugin/query/x', f'/mig-plan/{mig_plan}/table/nothing', '/database/nobody',
                     f'/plugin/mig-order-planning/order/{order}', f'/check/plugin/mig-order-planning/order/{order}', '/plugin/mig-order-planning/order/nothing',
                     '/plugin/mig-order-planning/order/NO', '/plugin/mig-order-planning', '/plugin/mig-order-planning/nothing/x', '/plugin/nothing/order/x'):
            both('resource/rename', {'path': path, 'name': f' Renamed {path.count("/")} '})
        both('resource/rename', {'path': '/connection/legacy-local', 'name': '  '})
        self.graphs()
        self.plugin_files_same()
        # messages sent to resources
        for kind, target, param in (('connection.test', '/connection/legacy-local', {}), ('connection.test', '/database/cloud', {}), ('nothing', '/connection/legacy-local', {}),
                                    ('pool.test', f'/pool/{by_kind["pool"][0]}', {}), ('database.scan', f'/database/{example_database[0]}', {'action': 'scan-table-list'}),
                                    ('database.scan', '/database/cloud', {'action': 'scan-choice-list', 'param': {'scope': 'all', 'columns': True}}),
                                    ('database.scan', '/database/cloud', {'action': 'nothing'}),
                                    ('connection.test', '/connection/nobody', {})):
            both('message/send', {'kind': kind, 'target': target, 'param': param})
        both('connection/test', {'id': 'cloud-local'})
        both('connection/test', {'id': 'nobody'})
        both('message/list', {})
        self.graphs()
        # what was done on a connection, a pool, a database: the requests of Activity sent to each
        for resource in ({'kind': 'connection', 'id': 'legacy-local'}, {'kind': 'pool', 'id': by_kind['pool'][0]}, {'kind': 'database', 'id': 'cloud'}, {'kind': 'database', 'id': example_database[0]}):
            both('execution/list', {'resource': resource})
        both('item/list', {'resource': {'kind': 'database', 'id': 'cloud'}})
        self.files_same()

    def both_with(self, name: str, param: dict, change=None, rust_param: dict = None):
        """a call to each, what both answer changed alike before they are held equal (a text read as what it says,
        bytes put aside); rust_param: what Rust is given instead, naming what it made itself"""
        change = change or (lambda answer: answer)
        one = self.python(name, param)
        two = self.rust(name, rust_param if rust_param is not None else self.rust_param(param))
        python_said = self.made_aliased(normalized(self.said(change(one), {}, self.example.root)), self.made_python)
        rust_said = self.made_aliased(normalized(self.said(change(two), {}, self.rust_root)), self.made_rust)
        if python_said != rust_said and os.environ.get('DMT_PARITY_DUMP'):
            for side, said in (('python', python_said), ('rust', rust_said)):
                with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}.json'), 'w', encoding='utf-8') as f:
                    json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
        self.assertEqual(python_said, rust_said, f'{name} {param}')
        return one, two

    def one_api_write(self, planning: dict, order: str, scope: dict, scan: dict):
        """the one api, the part that writes: Rust resolves what a plugin takes and asks the plugin's host, python
        runs the plugin's code itself; the answers and what the instance keeps the same"""
        import base64
        import io
        import zipfile
        both, both_with = self.both, self.both_with
        database = {'kind': 'database', 'id': 'cloud'}
        order_ref = {'resource': planning, 'item': order}
        scope_ref = {'resource': database, 'item': f'scope.{scope["id"]}'}
        # an item written as a file: answered as its text, read as what it says
        def text_read(answer):
            data = answer.get('data') or {}
            return {**answer, 'data': {**data, 'text': json.loads(data['text'])}} if 'text' in data else answer
        python_file, rust_file = both_with('item/file', {'resource': planning, 'item': order}, text_read)
        both('item/file', {'resource': planning, 'item': 'nothing'})
        both('item/file', {'resource': database, 'item': 'nothing'})
        out = tempfile.mkdtemp(prefix='dmt-one-api-')
        self.addCleanup(shutil.rmtree, out, True)
        side_dir = {side: os.path.join(out, side) for side in ('python', 'rust')}
        def out_put_aside(answer):
            return json.loads(json.dumps(answer).replace(side_dir['python'], '<out>').replace(side_dir['rust'], '<out>'))
        both_with('item/file', {'resource': planning, 'item': order, 'to': os.path.join(side_dir['python'], 'order.json')}, out_put_aside,
                  rust_param=self.rust_param({'resource': planning, 'item': order, 'to': os.path.join(side_dir['rust'], 'order.json')}))
        with open(os.path.join(side_dir['python'], 'order.json'), encoding='utf-8') as f:
            python_written = json.load(f)
        with open(os.path.join(side_dir['rust'], 'order.json'), encoding='utf-8') as f:
            rust_written = json.load(f)
        self.assertEqual(self.made_aliased(normalized(python_written), self.made_python), self.made_aliased(normalized(rust_written), self.made_rust))
        # loaded again: as the file of an item (by its path, by its text), as its data alone saying its type, as YAML
        python_text, rust_text = python_file['data']['text'], rust_file['data']['text']
        loaded = both_with('item/load', {'resource': planning, 'text': python_text}, rust_param=self.rust_param({'resource': planning, 'text': rust_text}))[0]['data']['item']['id']
        both_with('item/load', {'resource': planning, 'file': os.path.join(side_dir['python'], 'order.json')}, out_put_aside,
                  rust_param=self.rust_param({'resource': planning, 'file': os.path.join(side_dir['rust'], 'order.json')}))
        data = json.loads(python_text)['data']
        both('item/load', {'resource': planning, 'text': json.dumps(data), 'name': 'the order.json'})
        both('item/load', {'resource': planning, 'text': json.dumps(data), 'name': 'typed.yaml', 'type': 'dmt.table-order/1'})
        import yaml
        both('item/load', {'resource': planning, 'text': yaml.safe_dump(data, allow_unicode=True), 'name': '.hidden'})
        # refused: nothing to read, what does not read, what holds no type it loads, what fails its type, a kind loading nothing
        for param in ({}, {'text': '{ not json'}, {'text': 'a: [b'}, {'file': '/nothing/at/all.json'}, {'text': '{"format": "dmt.nothing/1"}', 'name': 'n.json'},
                      {'text': '[1, 2]'}, {'text': json.dumps(data), 'type': 'dmt.nothing/1'}, {'text': json.dumps({**data, 'levelList': 'x'}), 'type': 'dmt.table-order/1'},
                      {'text': json.dumps({'format': 'dmt.table-order/1'})}, {'text': ''}):
            # what a parser says of a text it does not read is its own
            for resource in (planning, database):
                both_with('item/load', {'resource': resource, **param}, lambda answer: {**answer, 'message': re.sub(r'does not read: .*', 'does not read: <why>', answer['message'], flags=re.S)})
        both('item/list', {'resource': planning})
        self.plugin_files_same()
        # copied from another resource (localized): a scan result a database holds, as it is or named, an order of its
        # own again; refused where nothing of the kind is kept, or what it names is not there
        er = {'kind': 'er-diagram-visualization', 'id': 'er-diagram-visualization'}
        both('item/copy', {'resource': planning, 'item': scan})
        both('item/copy', {'resource': planning, 'item': scan, 'name': 'Kept here', 'type': 'dmt.table-scan/1'})
        both('item/copy', {'resource': er, 'item': scan})
        both('item/copy', {'resource': planning, 'item': order_ref})
        for found in self.python('item/find', {'type': 'dmt.option-set-scan/1'})['data']['itemList'][:1]:
            both('item/copy', {'resource': er, 'item': found['ref']})
            both('item/copy', {'resource': planning, 'item': found['ref']})
        for resource, item in ((planning, scope_ref), (database, scan), (planning, {**scan, 'item': 'nothing'}), (planning, 'x'), (planning, {**scan, 'part': '/nothing'}),
                               (planning, {'resource': {'kind': 'database', 'id': 'nobody'}, 'item': 'x'}), ({'kind': 'nothing', 'id': 'x'}, scan)):
            both('item/copy', {'resource': resource, 'item': item})
        both('item/copy', {'resource': planning, 'item': scan, 'type': 'dmt.table-scope/1'})
        both('item/copy', {'resource': planning, 'item': scan, 'type': 'dmt.table-order/1'})
        for resource in (planning, er):
            both('item/list', {'resource': resource})
        both('item/find', {'type': 'dmt.table-scan/1'})
        self.plugin_files_same()
        # renamed, removed
        both('item/rename', {'resource': planning, 'item': loaded, 'name': ' Loaded again '})
        both('item/rename', {'resource': planning, 'item': 'nothing', 'name': 'x'})
        both('item/rename', {'resource': database, 'item': 'table-list', 'name': 'x'})
        both('item/remove', {'resource': planning, 'item': loaded})
        both('item/remove', {'resource': planning, 'item': loaded})
        both('item/remove', {'resource': database, 'item': 'table-list'})
        # an action run as each refuses it: no such action, its parameters, what it takes
        for param in ({'action': 'nothing'}, {'action': 'plan', 'param': {'name': 3}}, {'action': 'plan', 'param': {'other': 1}}, {'action': 'plan'},
                      {'action': 'plan', 'input': {'scan': scan, 'other': scan}}, {'action': 'plan', 'input': {'scan': {**scan, 'item': 'nothing'}}},
                      {'action': 'plan', 'input': {'scan': 'x'}}, {'action': 'plan', 'input': {'scan': scope_ref}},
                      {'action': 'plan', 'input': {'scan': scan, 'scope': [scope_ref, scope_ref]}}, {'action': 'plan', 'input': {'scan': {'resource': {'kind': 'database', 'id': 'nobody'}, 'item': 'x'}}},
                      {'action': 'plan', 'input': {'scan': [scan, scan], 'scope': scope_ref}, 'param': {'name': 'Twice'}}, {'action': 'plan', 'input': {'scan': scan, 'scope': {**scope_ref, 'part': '/nothing'}}}):
            both('action/run', {'resource': planning, **param})
        both('action/run', {'resource': database, 'action': 'scan'})
        # an execution removed: what it gave stays, saying it is gone
        execution = self.python('execution/list', {'resource': planning})['data']['executionList'][0]['id']
        both('execution/remove', {'resource': planning, 'execution': execution})
        both('execution/remove', {'resource': planning, 'execution': execution})
        for resource in (database, {'kind': 'connection', 'id': 'cloud-local'}, {'kind': 'pool', 'id': 'nobody'}):
            both('execution/remove', {'resource': resource, 'execution': 'x'})
        both('execution/list', {'resource': planning})
        both('item/list', {'resource': planning})
        # a special export written: answered as base64, or into a file or a folder; refused as each refuses it
        def bytes_put_aside(answer):
            """the bytes of a workbook, and so its size, differ by when it was written"""
            data = answer.get('data') or {}
            if not isinstance(data, dict):
                return answer
            record = data.get('record')
            return {**answer, 'data': {**{key: ('<bytes>' if key in ('base64', 'size') else one) for key, one in data.items()},
                                       **({'record': {**record, 'size': '<bytes>'}} if isinstance(record, dict) else {})}}
        python_export, rust_export = both_with('export/run', {'resource': planning, 'export': 'workbook', 'item': order_ref, 'param': {'language': 'ja'}}, bytes_put_aside)
        def sheets(answer, made: dict):
            """the sheets of the workbook, the times it says (when the order was planned) put aside"""
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(answer['data']['base64']))) as pack:
                said = {name: re.sub(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?([+-]\d\d:\d\d|Z)?', '<time>', pack.read(name).decode('utf-8', 'replace'))
                        for name in pack.namelist() if not name.startswith('docProps/')}
            return self.made_aliased(said, made)
        self.assertEqual(sheets(python_export, self.made_python), sheets(rust_export, self.made_rust))
        for to in ('', 'named.xlsx'):
            both_with('export/run', {'resource': planning, 'export': 'workbook', 'item': order_ref, 'to': os.path.join(side_dir['python'], to)}, lambda answer: bytes_put_aside(out_put_aside(answer)),
                      rust_param=self.rust_param({'resource': planning, 'export': 'workbook', 'item': order_ref, 'to': os.path.join(side_dir['rust'], to)}))
        self.assertEqual(sorted(os.listdir(side_dir['python'])), sorted(os.listdir(side_dir['rust'])))
        for param in ({'export': 'nothing', 'item': order_ref}, {'export': 'workbook', 'item': scan}, {'export': 'workbook', 'item': order_ref, 'param': {'language': 'fr'}},
                      {'export': 'workbook', 'item': {'resource': planning, 'item': 'nothing'}}, {'export': 'workbook', 'item': 'x'}, {'export': 'workbook', 'item': order_ref, 'input': {'scope': scope_ref}}):
            both('export/run', {'resource': planning, **param})
        both('export/run', {'resource': database, 'export': 'x', 'item': order_ref})
        def size_put_aside(value):
            if isinstance(value, dict):
                return {key: '<bytes>' if key == 'size' and isinstance(one, int) else size_put_aside(one) for key, one in value.items()}
            return [size_put_aside(one) for one in value] if isinstance(value, list) else value
        both_with('export/record/list', {'resource': planning}, size_put_aside)
        self.plugin_files_same()

    def one_api(self, planning: dict, order: str, scope: dict):
        """the one api every kind answers, the part that reads"""
        both = self.both
        both('kind/list', {})
        both('resource/list', {})
        for kind in ('database', 'mig-order-planning', 'nothing'):
            both('resource/list', {'kind': kind})
        for type_ref in ('dmt.table-scan/1', 'dmt.canvas/1', 'dmt.option-set-scan/1', 'dmt.table-scope/1', 'dmt.schema/1', 'dmt.table-order/1', 'dmt.nothing/1'):
            both('item/find', {'type': type_ref})
        database = {'kind': 'database', 'id': 'cloud'}
        for resource in (database, planning, {'kind': 'connection', 'id': 'cloud-local'}, {'kind': 'pool', 'id': 'nobody'}, {'kind': 'nothing', 'id': 'x'}, {'id': 'x'}, {'kind': 'mig-order-planning', 'id': 'other'}):
            both('item/list', {'resource': resource})
            both('action/list', {'resource': resource})
            both('execution/list', {'resource': resource})
            both('export/record/list', {'resource': resource})
        both('item/list', {'resource': database, 'type': 'dmt.table-scope/1'})
        both('item/list', {'resource': planning, 'type': 'dmt.table-order/1'})
        canvas = next(one['id'] for one in self.python('item/list', {'resource': database, 'type': 'dmt.table-scan/1'})['data']['itemList'])
        for item in (canvas, f'scope.{scope["id"]}', 'table-list', 'nothing'):
            both('item/get', {'resource': database, 'item': item})
            both('item/read', {'resource': database, 'item': item})
        both('item/read', {'resource': database, 'item': canvas, 'part': '/schema'})
        both('item/read', {'resource': database, 'item': canvas, 'part': '/nothing'})
        both('item/get', {'resource': planning, 'item': order})
        both('item/read', {'resource': planning, 'item': order, 'part': '/result/count'})
        both('item/get', {'resource': planning, 'item': 'nothing'})
        execution = self.python('execution/list', {'resource': planning})['data']['executionList'][0]['id']
        both('execution/get', {'resource': planning, 'execution': execution})
        both('execution/get', {'resource': planning, 'execution': 'nothing'})
        for type_ref in ('', 'dmt.table-order/1', 'dmt.option-set-scan/1', 'dmt.canvas/1'):
            both('export/list', {'type': type_ref} if type_ref else {})

    def plugin_files_same(self):
        def said(root: str):
            # a special export of a workbook: its size differs by when it was written
            return {path: {**one, 'data': {**one['data'], 'size': '<bytes>'}} if '/export/' in path.replace(os.sep, '/') and isinstance(one.get('data'), dict) and 'size' in one['data'] else one
                    for path, one in plugin_files(root).items()}
        python = self.made_aliased(normalized(self.said(said(self.example.root), {}, self.example.root)), self.made_python)
        rust = self.made_aliased(normalized(self.said(said(self.rust_root), {}, self.rust_root)), self.made_rust)
        self.assertEqual(python, rust)


class TestPack(TestGraphAndRename):
    """packs of the main mode written by each (to a path, for a browser, locked, of chosen names), the same files in
    them; a pack read, inspected and taken in by each (whole, picked, named, a scope into a holder, a resource here and
    different taken in beside it); locked where it lies, copied unlocked; a scope imported from its file; a resource
    file on its own read as a pack of one; the same resources written as YAML files of their own instead of a pack"""
    PACK_KEY = TestCheckReport.PACK_KEY
    pack_said = TestCheckReport.pack_said

    def prepare(self) -> None:
        super().prepare()
        from dmt.scope.scope_store import scope_create
        # made before the copy: a pack of one side read by the other names the same scope
        self.scope_id = scope_create(self.example.project, 'cloud', 'table', 'Members', ['new_member', 'new_area'])['id']
        # a connection with a secret: a pack exported with the secrets of its connections carries it, by each
        from dmt.core.resource import ConnectionStore
        ConnectionStore(self.example.project).secret_set('legacy-local', {'password': 'pw-parity'})

    def test_graphs_renames_and_messages(self):
        pass

    def write_both(self, name: str, param: dict, file: str = '', path_key: str = 'path') -> dict:
        """a pack written by each: into a folder of its own (file), or for a browser; the answers and what the packs
        hold the same. Answers where each side's pack lies"""
        said, pack, where = {}, {}, {}
        for side, call, root, made in (('python', self.python, self.example.root, self.made_python), ('rust', self.rust, self.rust_root, self.made_rust)):
            folder = os.path.join(self.out, side)
            os.makedirs(folder, exist_ok=True)
            answer = call(name, {**(param if side == 'python' else self.rust_param(param)), **({path_key: os.path.join(folder, file)} if file else {})})
            data = answer.get('data') or {}
            path = data.get('path') or (data.get('exportId') and os.path.join(root, 'export', 'pack', data['exportId'] + '.zip'))
            where[side] = path
            said[side] = self.made_aliased(self.pack_said(normalized(json.loads(json.dumps(answer).replace(os.path.realpath(folder), '<out>').replace(folder, '<out>')))), made)
            pack[side] = self.made_aliased(normalized(pack_contents(path)), made) if path else None
        self.assertEqual(said['python'], said['rust'], f'{name} {param} {file}')
        self.assertEqual(pack['python'], pack['rust'], f'the pack of {name} {param} {file}')
        return where

    def yaml_both(self, name: str, param: dict, folder: str = '') -> dict:
        """things written as YAML files instead of a pack by each (isYaml), into a folder of its own: the answers (or
        the refusals) and what the folders hold the same. Answers where each side's folder lies"""
        said, held, where = {}, {}, {}
        for side, call, made in (('python', self.python, self.made_python), ('rust', self.rust, self.made_rust)):
            out = os.path.join(self.out, side)
            os.makedirs(out, exist_ok=True)
            where[side] = os.path.join(out, folder) if folder else ''
            answer = call(name, {**(param if side == 'python' else self.rust_param(param)), 'isYaml': True, **({'path': where[side]} if folder else {})})
            said[side] = self.made_aliased(self.pack_said(normalized(json.loads(json.dumps(answer).replace(os.path.realpath(out), '<out>').replace(out, '<out>')))), made)
            held[side] = self.made_aliased(normalized(yaml_folder_contents(where[side])), made) if folder else None
        self.assertEqual(said['python'], said['rust'], f'{name} {param} {folder}')
        self.assertEqual(held['python'], held['rust'], f'the files of {name} {param} {folder}')
        return where

    def yaml_files_story(self, entry_list: list) -> None:
        """the resources of a pack written as YAML files of their own instead (pack/export isYaml): the same answers and
        the same files by each, no zip among them; each file read again alone by each; what the mode refuses"""
        both = self.both
        named = [dict(entry_list[0], fileName='source-legacy'), entry_list[1], dict(entry_list[2], fileName='accounts.yaml'), *entry_list[3:]]
        where = self.yaml_both('pack/export', {'entryList': named, 'name': 'not used'}, 'yaml')
        for side in ('python', 'rust'):
            name_list = sorted(os.listdir(where[side]))
            self.assertEqual(len(name_list), len(entry_list), side)
            self.assertTrue({'source-legacy.yaml', 'accounts.yaml'} <= set(name_list), name_list)
            for name in name_list:
                with open(os.path.join(where[side], name), 'rb') as f:
                    self.assertNotEqual(f.read(2), b'PK', f'{side}: {name} is a zip')
            with open(os.path.join(where[side], 'source-legacy.yaml'), 'rb') as f:
                self.assertIn(b'pw-parity', f.read(), side)
        # each file read again alone, as a pack of one: the ones python wrote, by both
        for name in sorted(os.listdir(where['python'])):
            both('pack/inspect', {'path': os.path.join(where['python'], name)})
        both('pack/import', {'path': os.path.join(where['python'], 'source-legacy.yaml')})
        # without the secrets when told; named after their things, apart, when no name is given
        bare = self.yaml_both('pack/export', {'entryList': [entry_list[0], dict(entry_list[1], name='Legacy account')], 'includeSecret': False}, 'yaml-bare')
        for side in ('python', 'rust'):
            for name in os.listdir(bare[side]):
                with open(os.path.join(bare[side], name), 'rb') as f:
                    self.assertNotIn(b'pw-parity', f.read(), side)
        # refused alike: the files there already (written over when asked), a name twice, a name no file has, a lock, no
        # folder, nothing chosen, a tool not taking the kind
        self.yaml_both('pack/export', {'entryList': named[:2]}, 'yaml')
        self.yaml_both('pack/export', {'entryList': named[:2], 'isOverwrite': True}, 'yaml')
        self.yaml_both('pack/export', {'entryList': [dict(entry_list[0], fileName='Same'), dict(entry_list[1], fileName='same.yaml')]}, 'yaml-twice')
        self.yaml_both('pack/export', {'entryList': [dict(entry_list[0], fileName='a/b')]}, 'yaml-bad')
        self.yaml_both('pack/export', {'entryList': [dict(entry_list[0], fileName=7)]}, 'yaml-bad')
        self.yaml_both('pack/export', {'entryList': named, 'isLocked': True}, 'yaml-locked')
        self.yaml_both('pack/export', {'entryList': named})
        self.yaml_both('pack/export', {'entryList': named, 'fileName': 'x.zip'})
        self.yaml_both('pack/export', {'entryList': []}, 'yaml-none')
        self.yaml_both('pack/export', {'entryList': entry_list[:1], 'toolList': ['sql2fetchxml']}, 'yaml-none')
        for side in ('python', 'rust'):
            self.assertEqual(sorted(os.listdir(os.path.join(self.out, side))), sorted(['yaml', 'yaml-bare', *self.out_before]), side)

    def test_packs(self):
        import base64
        both = self.both
        self.out = tempfile.mkdtemp(prefix='dmt-pack-')
        self.addCleanup(shutil.rmtree, self.out, True)
        from dmt.core.project import Project
        workspace = Project(self.example.root).workspace
        by_kind = {}
        for record in workspace.records():
            by_kind.setdefault(record.get('kind'), []).append(record['key'])
        scope_key = f'cloud.scope.{self.scope_id}'
        for tool_list in (None, ['migration'], ['check'], ['nothing', 'check']):
            both('pack/tree', {**({'toolList': tool_list} if tool_list else {})})
        both('pack/tree', {'toolList': ['nothing']})
        entry_list = [{'type': 'resource', 'kind': 'connection', 'id': 'legacy-local'}, {'type': 'resource', 'kind': 'database', 'id': 'cloud'},
                      {'kind': 'pool', 'id': by_kind['pool'][0], 'name': 'Accounts named'}, {'type': 'resource', 'kind': 'mig-plan', 'id': by_kind['mig-plan'][0]},
                      {'type': 'resource', 'kind': 'check-plan', 'id': self.one}, f'resource:scope:{scope_key}', {'type': 'resource', 'kind': 'diagram', 'id': by_kind['diagram'][0]}]
        whole = self.write_both('pack/export', {'entryList': entry_list, 'name': 'Whole', 'description': 'every kind'}, 'whole.zip')
        self.write_both('pack/export', {'entryList': entry_list[:2], 'isLocked': True}, 'locked.yaml')
        # the secrets of a connection go with it unless said: carried by both, and by neither when told not to
        for side in ('python', 'rust'):
            self.assertIn(b'pw-parity', b''.join(zip_files(whole[side]).values()), side)
        bare = self.write_both('pack/export', {'entryList': entry_list[:1], 'includeSecret': False}, 'no-secret.zip')
        for side in ('python', 'rust'):
            self.assertNotIn(b'pw-parity', b''.join(zip_files(bare[side]).values()), side)
        self.write_both('pack/export', {'entryList': entry_list[2:4]})
        self.write_both('pack/export', {'entryList': [entry_list[5]], 'fileName': 'scope.zip'})
        scope_file = self.write_both('pack/export', {'entryList': [entry_list[5]]}, 'scope.zip')
        # the same resources as YAML files of their own instead of a pack
        self.out_before = os.listdir(os.path.join(self.out, 'python'))
        self.yaml_files_story([one for one in entry_list if isinstance(one, dict)])
        for bad in ([], [{'type': 'input', 'kind': 'plan', 'id': 'x'}], ['resource:connection'], [{'kind': 'nothing', 'id': 'x'}], [{'kind': 'connection', 'id': 'nobody'}],
                    [{'kind': 'connection', 'id': '../x'}]):
            both('pack/export', {'entryList': bad})
        both('pack/export', {'entryList': entry_list[:1], 'toolList': ['sql2fetchxml']})
        # one pack read by both: the one python wrote
        path = whole['python']
        with open(path, 'rb') as f:
            content = base64.b64encode(f.read()).decode()
        for param in ({'path': path}, {'content': content, 'name': 'whole.zip'}, {'path': path, 'toolList': ['check']}, {'path': path, 'holder': 'legacy'},
                      {'path': os.path.join(self.out, 'nothing.zip')}, {'content': 'not base64!'}, {}):
            both('pack/inspect', param)
        both('pack/integrity', {'path': path})
        both('pack/integrity', {'path': whole['rust']})
        # taken in: the same here, then picked and named, a scope into another holder
        both('pack/import', {'path': path})
        both('pack/import', {'path': path, 'pickList': [f'resource:scope:{scope_key}'], 'holder': 'legacy', 'nameBy': {f'resource:scope:{scope_key}': 'Members of legacy'}})
        both('pack/import', {'path': path, 'pickList': [{'kind': 'connection', 'id': 'legacy-local'}, 'input:plan:nothing']})
        both('pack/import', {'path': path, 'pickList': []})
        # different here: taken in beside it
        both('resource/rename', {'path': '/connection/legacy-local', 'name': 'Legacy here'})
        both('connection/update', {'id': 'legacy-local', 'patch': {'description': 'changed here'}})
        both('pack/inspect', {'path': path})
        both('pack/import', {'path': path, 'pickList': ['resource:connection:legacy-local', 'resource:pool:' + by_kind['pool'][0]], 'nameBy': {'resource:connection:legacy-local': 'Legacy taken in'}})
        both('pack/tree', {})
        # a scope imported from its file, alone or named among several
        both('scope/import', {'holder': 'legacy', 'source': {'path': scope_file['python']}, 'name': 'From the file'})
        both('scope/import', {'holder': self.one, 'source': {'path': path, 'entry': f'resource:scope:{scope_key}'}})
        both('scope/import', {'holder': 'legacy', 'source': {'path': path}})
        both('scope/import', {'holder': 'legacy', 'source': {'path': path, 'entry': 'resource:scope:nothing'}})
        # locked where it lies, then copied unlocked
        for side in ('python', 'rust'):
            shutil.copy(path, os.path.join(self.out, side, 'to-lock.zip'))
        self.write_both('pack/lock', {}, 'to-lock.zip')
        self.write_both('pack/lock', {}, 'to-lock.zip')
        locked = os.path.join(self.out, 'python', 'to-lock.zip')
        self.write_both('pack/unlocked-copy', {'path': locked}, 'unlocked.zip', path_key='targetPath')
        self.write_both('pack/unlocked-copy', {'path': locked, 'fileName': 'copy.zip'})
        self.write_both('pack/unlocked-copy', {'path': path})
        both('pack/unlocked-copy', {'path': locked, 'targetPath': locked})
        both('pack/inspect', {'path': locked})
        # a resource file of a version before packs: a pack of one
        from dmt.file.file_pack import pack_build, pack_bytes_build
        legacy = os.path.join(self.out, 'connection.yaml')
        data, _kept = pack_bytes_build(pack_build(Project(self.example.root), 'cloud-local'), 'yaml')
        with open(legacy, 'wb') as f:
            f.write(data)
        both('pack/inspect', {'path': legacy})
        both('pack/import', {'path': legacy})
        # a file of a database written before the migration orders were a plugin's: its orders loaded by the plugin (Rust
        # passes the import on), a broken one said; opened as External, they are left out
        # (of cloud: what it holds was made before the copy, so the file names the same in both)
        pack = pack_build(Project(self.example.root), 'cloud')
        result = {'tableList': [], 'groupList': [], 'levelList': [], 'edgeList': [], 'externalList': [], 'count': {'table': 0}, 'isOrdered': True}
        pack['itemList'] += [{'part': '.table-order.o1', 'kind': 'table-order', 'name': 'Of before', 'lang': 'json', 'pathList': [],
                              'data': {'format': 'dmt.table-order/1', 'name': 'Of before', 'time': '2026-12-01T10:00:00+09:00', 'from': {'kind': 'active'}, 'scope': None, 'warningList': [], 'result': result}},
                             {'part': '.table-order.o2', 'kind': 'table-order', 'name': 'Broken', 'lang': 'json', 'pathList': [], 'data': {'format': 'dmt.table-order/1'}}]
        before = os.path.join(self.out, 'cloud-before.zip')
        data, _kept = pack_bytes_build(pack, 'zip')
        with open(before, 'wb') as f:
            f.write(data)
        both('pack/inspect', {'path': before})
        both('pack/import', {'path': before})
        both('item/list', {'resource': {'kind': 'mig-order-planning', 'id': 'mig-order-planning'}})
        self.plugin_files_same()
        with open(legacy, 'wb') as f:
            f.write(b'format: nothing\n')
        both('pack/inspect', {'path': legacy})
        both('pack/tree', {})
        self.files_same()


class TestCheckInputImport(TestCanvasReading):
    """packs of Migration check input (made in an input workspace of their own before the story) read by the
    Migration check of each: inspected; their plans made check plans (a versioned one in as many versions, its
    tables kept), what they lack said; their actions added to a plan there is; the base resources they carry taken
    in: every answer the same and the same files left"""

    def test_readings_and_canvases(self):
        pass

    def prepare(self) -> None:
        super().prepare()
        import base64
        from tests.test_check_input_import import InputImportCase
        from dmt.check_input.input_home import input_project
        from dmt.check_input.input_pack import pack_build, pack_build_entries
        from dmt.check_input.input_store import InputStore
        from dmt.core.resource import ConnectionStore, DatabaseStore
        self.input_dir = tempfile.mkdtemp(prefix='dmt-parity-input-')
        self.addCleanup(shutil.rmtree, self.input_dir, True)
        before = os.environ.get('DMT_INPUT_DATA_DIR')
        os.environ['DMT_INPUT_DATA_DIR'] = self.input_dir
        try:
            maker = InputImportCase()
            maker.project = self.example.project
            maker.store = store = InputStore(input_project())
            mapping = store.create('choice-map', {'source': {'choice': 'new_contactmethod'}, 'target': {'choice': 'new_preferredcontact'},
                                                  'optionList': [{'source': 1, 'target': 10}, {'source': 2, 'target': 20}], 'onMissing': 'fail'}, 'Contact method')
            member = maker.action('new_memberbasic', 'new_member', 'Members')
            rule_list = [rule for rule in member['columnList'] if rule.get('source') != 'new_contactmethod']
            rule_list.append({'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': mapping['name']}}})
            rule_list.append({'source': 'new_town', 'compare': 'same'})
            member = store.update('action', member['id'], {'columnList': rule_list})
            count = maker.action('new_property', 'new_estate', 'Estates counted', check='row-count', filter={'column': 'new_name', 'op': 'is-not-empty'})
            area = maker.action('new_area', 'new_area', 'Areas')
            half = store.create('action', {'source': maker.side('legacy', 'new_unit')}, 'Units, no target yet')
            scope = store.create('scope', {'type': 'table', 'itemList': [{'logical': 'new_memberbasic', 'groupList': ['g1']}, {'logical': 'new_property'}],
                                           'groupList': [{'id': 'g1', 'name': 'Masters'}]}, 'Checked')
            plan = store.create('plan', {'source': {'name': 'Legacy', 'note': 'the old one'}, 'target': {'name': 'Cloud'}, 'option': {'batchSize': 50},
                                         'actionList': [{'id': member['id'], 'name': ''}, {'id': count['id'], 'name': ''}, {'id': 'gone', 'name': 'Gone'}],
                                         'scope': {'source': {'table': {'id': scope['id'], 'name': 'Checked'}}, 'target': {'table': {'id': 'nothing', 'name': 'Nothing'}}}},
                                'Legacy against Cloud')
            whole = {key: value for key, value in store.get('action', member['id']).items() if key not in ('kind', 'timeCreated', 'timeUpdated', 'format')}
            versioned = store.versioned.create('Kept in versions', {'source': {'name': 'Legacy'}, 'target': {'name': 'Cloud'}, 'actionList': [whole]})
            store.versioned.keep(versioned['id'], note='the first', alias='first')
            area_whole = {key: value for key, value in store.get('action', area['id']).items() if key not in ('kind', 'timeCreated', 'timeUpdated', 'format')}
            store.versioned.write_latest(versioned['id'], {'source': {'name': 'Legacy'}, 'target': {'name': 'Cloud'}, 'actionList': [whole, area_whole], 'note': 'more'})
            self.input_plan_id, self.versioned_id = plan['id'], versioned['id']
            ConnectionStore(store.project).create({'id': 'carried-local', 'method': 'local', 'url': self.example.project.path('local-db', 'legacy')})
            DatabaseStore(store.project).create({'id': 'carried-db', 'name': 'Carried', 'connection': 'carried-local'})
            self.pack_path = {}
            for label, ref_list, is_named in (('whole', [('plan', plan['id'])], True), ('half', [('plan', plan['id']), ('action', half['id'])], False),
                                              ('versioned', [('versioned-plan', versioned['id'])], True), ('loose', [('action', area['id']), ('action', half['id'])], True)):
                data = pack_build(store, [{'kind': kind, 'id': rid} for kind, rid in ref_list], label, '', is_named)['data']
                self.pack_path[label] = os.path.join(self.input_dir, f'{label}.zip')
                with open(self.pack_path[label], 'wb') as f:
                    f.write(data)
            data = pack_build_entries(store, [f'input:action:{area["id"]}', 'resource:connection:carried-local', 'resource:database:carried-db'], 'carried')['data']
            self.pack_path['carried'] = os.path.join(self.input_dir, 'carried.zip')
            with open(self.pack_path['carried'], 'wb') as f:
                f.write(data)
            with open(self.pack_path['whole'], 'rb') as f:
                self.whole_content = base64.b64encode(f.read()).decode()
        finally:
            if before is None:
                os.environ.pop('DMT_INPUT_DATA_DIR', None)
            else:
                os.environ['DMT_INPUT_DATA_DIR'] = before

    def test_packs_read_by_the_check(self):
        both = self.both
        for label in ('whole', 'half', 'versioned', 'loose', 'carried'):
            both('check/input/inspect', {'path': self.pack_path[label]})
        both('check/input/inspect', {'content': self.whole_content, 'name': 'given.zip'})
        both('check/input/inspect', {'path': os.path.join(self.input_dir, 'nothing.zip')})
        both('check/input/inspect', {})
        for label, param in (('whole', {}), ('half', {}), ('versioned', {}), ('loose', {}), ('whole', {'mode': 'nothing'}), ('whole', {'mode': 'base'}),
                             ('whole', {'mode': 'into'}), ('whole', {'pickList': [{'kind': 'plan'}]}), ('versioned', {'pickList': [{'kind': 'plan', 'id': 'nothing'}]})):
            both('check/input/import', {'path': self.pack_path[label], **param})
        both('check/plan/list', {})
        plan_list = self.python('check/plan/list', {})['data']['planList']
        for one in plan_list:
            both('check/plan/get', {'id': one['id']})
            both('check/plan/version/list', {'id': one['id']})
        # actions added to a plan there is: as the plan's parameters are, or as said
        both('check/input/import', {'path': self.pack_path['loose'], 'mode': 'into', 'into': self.three})
        both('check/input/import', {'path': self.pack_path['whole'], 'mode': 'into', 'into': self.three, 'pickList': [{'kind': 'plan', 'id': self.input_plan_id}]})
        both('check/input/import', {'path': self.pack_path['versioned'], 'mode': 'into', 'into': self.one, 'pickList': [{'kind': 'versioned-plan', 'id': self.versioned_id}],
                                    'paramBySide': {'source': 'source', 'target': 'target'}})
        both('check/input/import', {'path': self.pack_path['versioned'], 'mode': 'into', 'into': self.one})
        both('check/input/import', {'path': self.pack_path['loose'], 'mode': 'into', 'into': self.one, 'paramBySide': {'source': 'nothing'}})
        both('check/input/import', {'path': self.pack_path['loose'], 'mode': 'into', 'into': 'nobody'})
        both('check/plan/get', {'id': self.three})
        # the base resources it carries
        both('check/input/import', {'path': self.pack_path['carried'], 'mode': 'base', 'carriedList': ['resource:connection:carried-local', 'resource:database:carried-db']})
        both('check/input/import', {'path': self.pack_path['carried'], 'mode': 'base', 'carriedList': ['resource:database:carried-db']})
        both('check/input/import', {'path': self.pack_path['carried'], 'mode': 'into', 'into': self.three, 'carriedList': ['resource:connection:nothing']})
        both('database/list', {})
        self.files_same()


class TestExternal(TestPack):
    """a pack opened as External by each (its own copy of one file): listed, changed (the temp file written after the
    call), saved over its text (the file before kept), saved as another file, locked, discarded, closed, opened again
    from a temp left beside it: every answer, every file it wrote and every item the same"""

    def test_packs(self):
        pass

    def made_aliased(self, value, made: dict):
        """what a pack says of its bytes put aside: the times inside its files differ"""
        return self.pack_said(super().made_aliased(value, made))

    def said(self, value, alias: dict, root: str):
        """the folder of each side's own files said as one"""
        text = json.dumps(value)
        for side in ('python', 'rust') if getattr(self, 'out', None) else ():
            folder = os.path.join(self.out, side)
            text = text.replace(os.path.realpath(folder), '<out>').replace(folder, '<out>')
        return super().said(json.loads(text), alias, root)

    def side_path(self, side: str, name: str) -> str:
        return os.path.join(self.out, side, name)

    def both_file(self, name: str, param: dict, file_param: dict = None, compare: tuple = ()) -> dict:
        """a call naming a file of each side's own folder (file_param: { parameter: file name }); the files named in
        compare read by both afterwards, the same. Answers what python answered"""
        said, raw = {}, {}
        for side, call, made in (('python', self.python, self.made_python), ('rust', self.rust, self.made_rust)):
            folder = os.path.join(self.out, side)
            given = {**(param if side == 'python' else self.rust_param(param)), **{key: os.path.join(folder, file) for key, file in (file_param or {}).items()}}
            answer = raw[side] = call(name, given)
            said[side] = self.made_aliased(self.pack_said(normalized(json.loads(json.dumps(answer).replace(os.path.realpath(folder), '<out>').replace(folder, '<out>')))), made)
        self.assertEqual(said['python'], said['rust'], f'{name} {param} {file_param}')
        for file in compare:
            # a reading is a text of JSON in the pack: the times each side wrote into it put aside
            found = {side: (json.loads(re.sub(r'\\"\d{4}-\d{2}-\d{2}T[0-9:.]+[+-]\d{2}:\d{2}\\"', '<time>',
                                              json.dumps(self.made_aliased(normalized(pack_contents(self.side_path(side, file))), made)))) if os.path.isfile(self.side_path(side, file)) else None)
                     for side, made in (('python', self.made_python), ('rust', self.made_rust))}
            if found['python'] != found['rust'] and os.environ.get('DMT_PARITY_DUMP'):
                for side in ('python', 'rust'):
                    with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}.json'), 'w', encoding='utf-8') as f:
                        json.dump(found[side], f, indent=1, ensure_ascii=False, sort_keys=True)
            self.assertEqual(found['python'], found['rust'], f'{file} after {name}')
        return raw['python']

    def test_files_opened(self):
        both = self.both
        self.out = tempfile.mkdtemp(prefix='dmt-external-')
        self.addCleanup(shutil.rmtree, self.out, True)
        from dmt.core.project import Project
        workspace = Project(self.example.root).workspace
        # a plan of your data: a file opened as External relates to your data only
        mig_plan = next(record['key'] for record in workspace.records('mig-plan') if (record.get('partition') or 'real') == 'real')
        entry_list = ['resource:connection:legacy-local', 'resource:database:cloud', f'resource:mig-plan:{mig_plan}', f'resource:check-plan:{self.one}']
        made = self.python('pack/export', {'entryList': entry_list, 'name': 'Opened', 'path': os.path.join(self.out, 'made.zip')})
        self.assertEqual(made['code'], 0, made)
        for side in ('python', 'rust'):
            os.makedirs(os.path.join(self.out, side), exist_ok=True)
            for name in ('work.zip', 'other.zip'):
                shutil.copy(os.path.join(self.out, 'made.zip'), self.side_path(side, name))
        both('file/kind/list', {})
        both('file/list', {})
        # the resources of a file here already: opened beside them under keys of their own
        self.both_file('file/open', {'tool': 'migration'}, {'path': 'work.zip'})
        opened = self.both_file('file/open', {'toolList': ['migration', 'check']}, {'path': 'work.zip'})
        self.both_file('file/open', {'toolList': ['check']}, {'path': 'work.zip'})
        self.both_file('file/open', {'toolList': ['sql2fetchxml']}, {'path': 'other.zip'})
        both('file/open', {'path': ''})
        key = opened['data']['key']
        both('file/list', {})
        both('file/get', {'key': key})
        both('file/get', {'key': 'nobody'})
        both('data/folder/list', {})
        both('project/graph', {})
        both('connection/list', {})
        # changed: the temp file beside it written after the call
        both('connection/update', {'id': key, 'patch': {'description': 'changed in the file'}})
        self.both_file('file/list', {}, compare=('work-temp.zip',))
        self.both_file('pack/inspect', {}, {'path': 'work.zip'})
        self.both_file('file/save', {'key': key}, compare=('work.zip', 'work-back.zip'))
        self.both_file('file/list', {}, compare=('work-temp.zip',))
        both('connection/update', {'id': key, 'patch': {'description': 'changed again'}})
        self.both_file('file/save', {'key': key}, {'path': 'saved-as.yaml'}, compare=('saved-as.zip',))
        self.both_file('file/lock', {'key': key}, compare=('saved-as.zip',))
        both('file/lock', {'key': key})
        both('file/save', {'key': key})
        both('connection/update', {'id': key, 'patch': {'description': 'not to be saved'}})
        self.both_file('file/list', {}, compare=('saved-as-temp.zip',))
        both('file/close', {'key': key})
        self.both_file('file/discard', {'key': key}, compare=('saved-as-temp.zip',))
        both('connection/get', {'id': key})
        # a temp left beside a file: taken up when it is opened again
        both('connection/update', {'id': key, 'patch': {'description': 'left in the temp'}})
        for side in ('python', 'rust'):
            shutil.copy(self.side_path(side, 'saved-as.zip'), self.side_path(side, 'again.zip'))
            shutil.copy(self.side_path(side, 'saved-as-temp.zip'), self.side_path(side, 'again-temp.zip'))
        self.both_file('file/close', {'key': key, 'isDiscarded': True}, compare=('saved-as-temp.zip',))
        again = self.both_file('file/open', {}, {'path': 'again.zip'})
        both('connection/get', {'id': again['data']['key']})
        both('file/list', {})
        for one in self.python('file/list', {})['data']['fileList']:
            both('file/close', {'key': one['key'], 'isDiscarded': True})
        both('file/list', {})
        both('data/folder/list', {})
        self.files_same()

def plugin_files(root: str) -> dict:
    """what the plugins of Migration check input keep (plugin/check-input/…): each YAML file's comment at its
    head and its data, the rows of a result line by line"""
    import yaml
    out = {}
    folder = os.path.join(root, 'plugin')
    for base, _, name_list in os.walk(folder):
        for name in name_list:
            path = os.path.join(base, name)
            with open(path, encoding='utf-8') as f:
                text = f.read()
            if name.endswith('.jsonl'):
                out[os.path.relpath(path, folder)] = [normalized(json.loads(line)) for line in text.splitlines() if line.strip()]
            else:
                out[os.path.relpath(path, folder)] = {'header': [line for line in text.splitlines() if line.startswith('#')], 'data': normalized(yaml.safe_load(text))}
    return out


class TestPlugin(TestCheckInput):
    """the plugins of Migration check input in each: the mechanism (its plugins, the resources they name, their
    things), a table comparison made, compiled, run on the two local databases, its rows read and its result kept
    and removed, renamed by its path; the resource graph and the tree of the input workspace holding them; packs
    carrying a comparison written, read and taken in"""
    ROW_COUNT = 30

    def test_resources_versions_and_packs(self):
        pass

    def plugin_same(self):
        python = self.made_aliased(normalized(self.said(plugin_files(self.example.root), {}, self.example.root)), self.made_python)
        rust = self.made_aliased(normalized(self.said(plugin_files(self.rust_root), {}, self.rust_root)), self.made_rust)
        self.assertEqual(python, rust)

    def test_plugins_and_table_comparison(self):
        both = self.both
        host = {'host': 'check-input'}
        compare = {**host, 'instance': 'table-compare'}
        both('plugin/list', host)
        both('plugin/list', {'host': 'nothing'})
        both('plugin/resource/list', host)
        both('plugin/resource/list', {**host, 'type': 'database'})
        both('plugin/resource/resolve', {**host, 'refList': [{'type': 'database', 'id': 'legacy'}, {'type': 'database', 'id': 'nowhere', 'name': 'Test bed'}, None]})
        both('plugin/item/list', host)
        both('plugin/instance/create', {**host, 'plugin': 'query'})
        both('plugin/instance/rename', {**compare, 'name': 'Comparisons'})
        both('plugin/instance/rename', {**host, 'instance': 'nobody', 'name': 'x'})
        both('check-input/graph', {})
        both('check-input/entry/tree', {})
        # a query of the plugin Query (made by python: its runs are python's), seen by the graph, the tree and the lists
        self.both('plugin/query/create', {**host, 'instance': 'query', 'name': 'Units', 'data': {'text': 'SELECT new_number FROM new_unit', 'database': {'id': 'legacy'}, 'rowMax': 0}})
        # a comparison: made at once, refused to run while it lacks its tables, what the format does not say refused
        both('plugin/table-compare/home', compare)
        both('plugin/table-compare/format', compare)
        made = both('plugin/table-compare/create', compare)['data']
        both('plugin/table-compare/run', {**compare, 'id': made['id'], 'isWait': True})
        both('plugin/table-compare/update', {**compare, 'id': made['id'], 'patch': {'action': {'identify': {'by': 'nothing'}}}})
        both('plugin/table-compare/create', {**compare, 'data': {'action': {'check': 'row-count'}}})
        both('plugin/table-compare/table/search', {**compare, 'database': 'cloud', 'text': 'area'})
        both('plugin/table-compare/table/search', {**compare, 'database': 'nobody'})
        side = {name: both('plugin/table-compare/table/take', {**compare, 'database': db, 'table': 'new_area'})['data']['side'] for name, db in (('source', 'legacy'), ('target', 'cloud'))}
        both('plugin/table-compare/table/take', {**compare, 'database': 'cloud', 'table': 'new_nothing'})
        both('plugin/table-compare/table/referred', {**compare, 'database': 'cloud', 'table': 'new_propertymaster'})
        rule = both('plugin/table-compare/rule/propose', {**compare, 'source': side['source']['table'], 'target': side['target']['table']})['data']['ruleList']
        both('plugin/table-compare/update', {**compare, 'id': made['id'], 'patch': {'name': 'Areas', 'database': {'source': {'id': 'legacy'}, 'target': {'id': 'cloud'}},
                                                                                     'action': {**side, 'columnList': rule}}})
        both('plugin/table-compare/get', {**compare, 'id': made['id']})
        both('plugin/table-compare/spec', {**compare, 'id': made['id']})
        both('plugin/table-compare/spec', {**compare, 'id': 'nobody'})
        # run: its four outcomes, its rows by page, its result kept
        result = both('plugin/table-compare/run', {**compare, 'id': made['id'], 'isWait': True})['data']
        for name in ('same', 'different', 'source-only', 'target-only', 'ambiguous', 'failed', 'nothing'):
            both('plugin/table-compare/result/rows', {**compare, 'id': result['id'], 'set': name, 'limit': 5})
        both('plugin/table-compare/result/rows', {**compare, 'id': result['id'], 'set': 'same', 'offset': 3, 'limit': 2})
        both('plugin/table-compare/result/get', {**compare, 'id': result['id']})
        both('plugin/table-compare/result/keep', {**compare, 'id': result['id'], 'name': 'Kept'})
        both('plugin/table-compare/result/cancel', {**compare, 'id': result['id']})
        keyed = both('plugin/table-compare/duplicate', {**compare, 'id': made['id'], 'name': 'Areas by code'})['data']
        both('plugin/table-compare/update', {**compare, 'id': keyed['id'], 'patch': {'action': {'identify': {'by': 'key', 'columnList': [{'source': 'new_name', 'target': 'new_name'}]}}}})
        again = both('plugin/table-compare/run', {**compare, 'id': keyed['id'], 'isWait': True})['data']
        both('plugin/table-compare/result/rows', {**compare, 'id': again['id'], 'set': 'different'})
        both('plugin/table-compare/result/list', compare)
        both('plugin/table-compare/result/list', {**compare, 'isKept': True})
        both('plugin/table-compare/result/list', {**compare, 'owner': keyed['id']})
        both('plugin/table-compare/home', compare)
        both('plugin/item/list', host)
        # renamed by its path, as every resource is
        both('resource/rename', {'path': f'/check-input/plugin/table-compare/comparison/{keyed["id"]}', 'name': 'Areas by name'})
        both('resource/rename', {'path': f'/check-input/plugin/table-compare/result/{result["id"]}', 'name': 'Kept again'})
        both('resource/rename', {'path': '/check-input/plugin/table-compare', 'name': 'x'})
        both('resource/rename', {'path': '/check-input/plugin/nobody/comparison/x', 'name': 'x'})
        both('check-input/graph', {})
        both('check-input/entry/tree', {})
        # a pack carrying the comparison and the database it reads: written, read, taken in
        param = {'entryList': [{'type': 'plugin', 'kind': 'table-compare.comparison', 'id': made['id'], 'name': 'Areas in the pack'}, 'resource:database:cloud'], 'name': 'Compared'}
        path = {side: os.path.join(root, 'out', 'compared.zip') for side, root in (('python', self.example.root), ('rust', self.rust_root))}
        self.both_pair('check-input/pack/export', {**param, 'path': path['python']}, {**self.rust_param(param), 'path': path['rust']})
        # a canvas each side made in the story holds the times it was made at in its text
        packed = [json.loads(re.sub(r'\d{4}-\d{2}-\d{2}T[0-9:.]+[+-]\d{2}:\d{2}', '<time>', json.dumps(self.made_aliased(normalized(pack_contents(path[side])), made))))
                  for side, made in (('python', self.made_python), ('rust', self.made_rust))]
        if packed[0] != packed[1] and os.environ.get('DMT_PARITY_DUMP'):
            for side, said in zip(('python', 'rust'), packed):
                with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}-pack.json'), 'w', encoding='utf-8') as f:
                    json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
        self.assertEqual(packed[0], packed[1])
        both('check-input/pack/export', {'entryList': ['plugin:table-compare.comparison:nobody']})
        both('check-input/pack/export', {'entryList': ['plugin:nothing.thing:x']})
        # the comparison as a YAML file of its own instead of a pack: its file, read again alone by each
        folder = {side: os.path.join(root, 'out', 'yaml') for side, root in (('python', self.example.root), ('rust', self.rust_root))}
        yaml_param = {'isYaml': True, 'entryList': [{'type': 'plugin', 'kind': 'table-compare.comparison', 'id': made['id'], 'name': 'Areas in the folder', 'fileName': 'areas'}]}
        self.both_pair('check-input/pack/export', {**yaml_param, 'path': folder['python']}, {**self.rust_param(yaml_param), 'path': folder['rust']})
        held = [self.made_aliased(normalized(yaml_folder_contents(folder[side])), side_made) for side, side_made in (('python', self.made_python), ('rust', self.made_rust))]
        self.assertEqual(held[0], held[1])
        self.assertEqual((list(held[0]), held[0]['areas.yaml']['data']['name']), (['areas.yaml'], 'Areas in the folder'))
        lone = {side: os.path.join(folder[side], 'areas.yaml') for side in folder}
        self.both_pair('check-input/pack/inspect', {'path': lone['python']}, {'path': lone['rust']})
        self.both_pair('check-input/pack/import', {'path': lone['python'], 'onConflict': 'skip'}, {'path': lone['rust'], 'onConflict': 'skip'})
        self.both_pair('check-input/pack/inspect', {'path': path['python']}, {'path': path['rust']})
        self.both_pair('check-input/pack/import', {'path': path['python']}, {'path': path['rust']})
        both('plugin/table-compare/update', {**compare, 'id': made['id'], 'patch': {'description': 'changed here'}})
        both('database/update', {'id': 'cloud', 'patch': {'name': 'Cloud here'}})
        self.both_pair('check-input/pack/inspect', {'path': path['python']}, {'path': path['rust']})
        for conflict in ('skip', 'copy', 'replace'):
            self.both_pair('check-input/pack/import', {'path': path['python'], 'onConflict': conflict, 'nameBy': {f'plugin:table-compare.comparison:{made["id"]}': f'Taken {conflict}'}},
                           {'path': path['rust'], 'onConflict': conflict, 'nameBy': {f'plugin:table-compare.comparison:{self.rust_param(made["id"])}': f'Taken {conflict}'}})
        # removed: a thing of a plugin by the mechanism or by its plugin; a result kept stays
        both('plugin/item/remove', {**compare, 'what': 'comparison', 'id': keyed['id']})
        both('plugin/item/remove', {**compare, 'what': 'nothing', 'id': 'x'})
        both('plugin/table-compare/remove', {**compare, 'id': made['id']})
        both('plugin/table-compare/result/get', {**compare, 'id': result['id']})
        both('plugin/table-compare/result/remove', {**compare, 'id': result['id']})
        both('plugin/table-compare/result/list', compare)
        both('plugin/table-compare/home', compare)
        both('check-input/entry/tree', {})
        self.plugin_same()
        self.files_same()


# FetchXML a query asks of the local databases, each meeting another part of what the local database answers
QUERY_FETCH_LIST = [
    '<fetch><entity name="new_unit"><attribute name="new_number"/><attribute name="new_layout"/><attribute name="new_propertyid"/>'
    '<filter><condition attribute="new_layout" operator="eq" value="1"/><condition attribute="new_number" operator="like" value="1%"/></filter><order attribute="new_number" descending="true"/></entity></fetch>',
    '<fetch><entity name="new_unit"><attribute name="new_layout"/><filter type="or"><condition attribute="new_layout" operator="eq" value="2"/>'
    '<filter type="and"><condition attribute="new_layout" operator="in"><value>3</value><value>9</value></condition><condition attribute="new_number" operator="not-null"/></filter></filter></entity></fetch>',
    '<fetch><entity name="new_unit"><attribute name="new_number"/><link-entity name="new_property" from="new_propertyid" to="new_propertyid" alias="p">'
    '<attribute name="new_name"/><attribute name="new_name" alias="property"/><attribute name="new_thirdareaid"/></link-entity><order attribute="new_name" entityname="p"/></entity></fetch>',
    '<fetch aggregate="true"><entity name="new_unit"><attribute name="new_layout" groupby="true" alias="layout"/><attribute name="new_unitid" aggregate="count" alias="n"/>'
    '<attribute name="new_number" aggregate="countcolumn" distinct="true" alias="numbers"/><attribute name="new_number" aggregate="max" alias="last"/><order alias="n" descending="true"/></entity></fetch>',
    '<fetch aggregate="true"><entity name="new_memberbasic"><attribute name="new_contactmethod" groupby="true" alias="method"/><attribute name="new_bonusplan" aggregate="sum" alias="total"/>'
    '<attribute name="new_bonusplan" aggregate="avg" alias="mean"/><attribute name="new_bonusplan" aggregate="min" alias="least"/><attribute name="new_town" aggregate="countcolumn" alias="towns"/></entity></fetch>',
    '<fetch><entity name="new_property"><attribute name="new_name"/><link-entity name="new_unit" from="new_propertyid" to="new_propertyid" link-type="any">'
    '<filter><condition attribute="new_layout" operator="eq" value="3"/></filter></link-entity></entity></fetch>',
    '<fetch><entity name="new_property"><attribute name="new_name"/><link-entity name="new_unit" from="new_propertyid" to="new_propertyid" link-type="not any"/></entity></fetch>',
    '<fetch distinct="true"><entity name="new_unit"><attribute name="new_layout"/><link-entity name="new_property" from="new_propertyid" to="new_propertyid" link-type="outer">'
    '<attribute name="new_listingstatus"/><link-entity name="new_area" from="new_areaid" to="new_thirdareaid"><attribute name="new_name"/></link-entity></link-entity></entity></fetch>',
    '<fetch top="4"><entity name="new_memberbasic"><all-attributes/><filter><condition attribute="new_bonusplan" operator="between"><value>1</value><value>800000</value></condition>'
    '<condition attribute="new_town" operator="not-like" value="%x%"/><condition attribute="new_phone" operator="ne" value="0"/></filter><order attribute="new_bonusplan"/></entity></fetch>',
    '<fetch><entity name="new_area"><attribute name="new_name"/><attribute name="createdon"/><filter type="or"><condition attribute="new_name" operator="begins-with" value="東"/>'
    '<condition attribute="new_name" operator="ends-with" value="区"/><condition attribute="createdon" operator="last-x-days" value="3"/><condition attribute="createdon" operator="this-year"/>'
    '<condition attribute="createdon" operator="on-or-before" value="2000-01-01"/><condition attribute="createdby" operator="eq-userid"/></filter></entity></fetch>',
    '<fetch count="5" page="2"><entity name="new_unit"><attribute name="new_number"/><order attribute="new_number"/></entity></fetch>',
    '<fetch><entity name="new_property"><attribute name="new_name"/><filter><condition attribute="new_name" operator="ne" valueof="new_address"/>'
    '<condition attribute="new_listingstatus" operator="not-in"><value>1</value></condition></filter></entity></fetch>',
    # what it has no rule for, or what is not there: a run that failed, in words
    '<fetch><entity name="new_unit"><attribute name="nothing"/></entity></fetch>',
    '<fetch><entity name="new_unit"><filter><condition attribute="new_number" operator="under" value="1"/></filter></entity></fetch>',
    '<fetch><entity name="no_such_table"/></fetch>',
    '<fetch top="5.0"><entity name="new_unit"><attribute name="new_number"/></entity></fetch>',
    '<fetch aggregate="true"><entity name="new_unit"><attribute name="new_layout" groupby="true"/></entity></fetch>',
    '<fetch><entity name="new_unit"><link-entity name="new_property" from="new_propertyid" to="new_propertyid" link-type="sideways"/></entity></fetch>',
]


class TestQueryPlugin(TestPlugin):
    """the plugin Query in each: queries made in SQL and in FetchXML, translated, run on the local databases (every
    part of FetchXML the local database answers, and what it refuses), their rows read, results kept, renamed and
    removed; carried in a pack"""

    FETCH_LIST = QUERY_FETCH_LIST

    def test_plugins_and_table_comparison(self):
        pass

    def test_queries(self):
        both = self.both
        query = {'host': 'check-input', 'instance': 'query'}
        both('plugin/query/home', query)
        made = both('plugin/query/create', query)['data']
        both('plugin/query/translate', {**query, 'id': made['id']})
        both('plugin/query/run', {**query, 'id': made['id'], 'isWait': True})
        both('plugin/query/create', {**query, 'data': {'language': 'fetchxml'}})
        both('plugin/query/create', {**query, 'data': {'language': 'odata'}})
        both('plugin/query/update', {**query, 'id': made['id'], 'patch': {'database': {'id': 'nowhere'}}})
        both('plugin/query/update', {**query, 'id': made['id'], 'patch': {'text': 'SELECT u.new_number, u.new_layout, p.new_name AS property FROM new_unit u JOIN new_property p '
                                                                                   'ON u.new_propertyid = p.new_propertyid ORDER BY u.new_number', 'database': {'id': 'legacy'}, 'rowMax': 7, 'name': 'Units'}})
        both('plugin/query/translate', {**query, 'id': made['id']})
        first = both('plugin/query/run', {**query, 'id': made['id'], 'isWait': True})['data']
        both('plugin/query/result/rows', {**query, 'id': first['id']})
        both('plugin/query/result/rows', {**query, 'id': first['id'], 'offset': 5, 'limit': 1})
        again = both('plugin/query/run', {**query, 'id': made['id'], 'isWait': True})['data']
        both('plugin/query/result/list', query)
        both('plugin/query/result/keep', {**query, 'id': again['id'], 'name': 'Units kept'})
        both('plugin/query/result/cancel', {**query, 'id': again['id']})
        for text in ('SELECT TOP 3 new_name, new_listingstatus FROM new_property WHERE new_name LIKE N\'%1%\'', 'SELECT COUNT(*) AS n, new_layout FROM new_unit GROUP BY new_layout',
                     'SELECT nothing FROM', 'SELECT * FROM new_area'):
            both('plugin/query/translate', {**query, 'query': {'text': text, 'database': {'id': 'legacy'}}})
            both('plugin/query/run', {**query, 'query': {'text': text, 'database': {'id': 'legacy'}, 'rowMax': 0}, 'isWait': True})
        for text in ('<fetch><entity', '<fetch/>', '', '  <fetch><entity name="new_unit"><attribute name="new_number"/></entity></fetch>\n', '<?xml version="1.0"?>\n<a>\n</b>'):
            both('plugin/query/translate', {**query, 'query': {'language': 'fetchxml', 'text': text}})
        for index, text in enumerate(self.FETCH_LIST):
            written = both('plugin/query/create', {**query, 'name': f'Fetch {index}', 'data': {'language': 'fetchxml', 'text': text, 'database': {'id': 'legacy'}, 'rowMax': 0}})['data']
            result = both('plugin/query/run', {**query, 'id': written['id'], 'isWait': True})['data']
            both('plugin/query/result/rows', {**query, 'id': result['id'], 'limit': 50})
        both('plugin/query/run', {**query, 'query': {'language': 'fetchxml', 'text': QUERY_FETCH_LIST[0], 'database': {'id': 'cloud'}}, 'isWait': True})
        both('plugin/query/home', query)
        copy = both('plugin/query/duplicate', {**query, 'id': made['id'], 'name': 'Units again'})['data']
        both('resource/rename', {'path': f'/check-input/plugin/query/query/{copy["id"]}', 'name': 'Units renamed'})
        both('resource/rename', {'path': f'/check-input/plugin/query/result/{again["id"]}', 'name': 'Kept, renamed'})
        both('check-input/graph', {})
        both('check-input/entry/tree', {})
        # a pack carrying a query and its database: written, read, taken in again
        param = {'entryList': [{'type': 'plugin', 'kind': 'query.query', 'id': made['id']}, 'resource:database:legacy'], 'name': 'Asked'}
        path = {side: os.path.join(root, 'out', 'asked.zip') for side, root in (('python', self.example.root), ('rust', self.rust_root))}
        self.both_pair('check-input/pack/export', {**param, 'path': path['python']}, {**self.rust_param(param), 'path': path['rust']})
        self.both_pair('check-input/pack/inspect', {'path': path['python']}, {'path': path['rust']})
        both('plugin/item/remove', {**query, 'what': 'query', 'id': made['id']})
        self.both_pair('check-input/pack/import', {'path': path['python']}, {'path': path['rust']})
        both('plugin/query/remove', {**query, 'id': copy['id']})
        both('plugin/query/result/remove', {**query, 'id': first['id']})
        both('plugin/query/result/list', {**query, 'isKept': True})
        both('plugin/query/home', query)
        both('plugin/instance/remove', query)
        both('plugin/query/home', query)
        self.plugin_same()
        self.files_same()


class TestQueryPluginWebApi(TestQueryPlugin):
    """the queries of TestQueryPlugin, the two databases reached through the Web API (the mock of
    dmt/local/mock_webapi.py): each FetchXML query asked of it a page at a time"""
    # a top that is no whole number ends the mock's answer (its handler raises): no Dataverse answers so
    FETCH_LIST = [one for one in QUERY_FETCH_LIST if 'top="5.0"' not in one]

    def prepare(self) -> None:
        from dmt.local.mock_webapi import MockServer
        from dmt.local.store import LocalDataverse
        super().prepare()
        project = self.example.project
        for database in ('legacy', 'cloud'):
            server = MockServer(LocalDataverse(project.path('local-db', database)), option={'token': f'token-{database}'}).start()
            self.addCleanup(server.stop)
            self.assertEqual(self.python('connection/update', {'id': f'{database}-local', 'patch': {'method': 'webapi', 'url': server.url, 'auth': {'kind': 'bearer'}}})['code'], 0)
            self.assertEqual(self.python('connection/secret/set', {'id': f'{database}-local', 'secret': {'token': f'token-{database}'}})['code'], 0)


def folder_files(root: str) -> dict:
    """every file under a folder: its text (or its size when it is no text)"""
    out = {}
    for base, _, name_list in os.walk(root):
        for name in name_list:
            path = os.path.join(base, name)
            try:
                with open(path, encoding='utf-8') as f:
                    out[os.path.relpath(path, root)] = f.read()
            except (UnicodeDecodeError, OSError):
                out[os.path.relpath(path, root)] = os.path.getsize(path)
    return out


class TestProjectInit(MadeIdCase):
    """workspaces made by each in an empty data folder of its own (the one the app opens in, one named, one in a
    folder given), their doc pages made by react-doc, react-doc's server of one started and stopped: every answer
    and every file the same"""

    def prepare(self) -> None:
        self.python_data = os.path.join(tempfile.mkdtemp(prefix='dmt-parity-data-'), 'data')
        self.addCleanup(shutil.rmtree, os.path.dirname(self.python_data), True)
        kept = os.environ.get('DMT_DATA_DIR')
        os.environ['DMT_DATA_DIR'] = self.python_data
        self.addCleanup(lambda: os.environ.__setitem__('DMT_DATA_DIR', kept) if kept is not None else os.environ.pop('DMT_DATA_DIR', None))

    def test_a_story_of_check_plans_leaves_the_same_answers_and_files(self):
        pass

    def said(self, value, alias: dict, root: str):
        is_rust = root == self.rust_root
        text = json.dumps(value)
        for path, name in ((os.path.join(self.copy, 'data'), '<data>'), (self.python_data, '<data>'), (self.side_dir(is_rust), '<side>')):
            text = text.replace(path, name)
        out = super().said(json.loads(text), alias, root)
        # react-doc's server of each: a process and a port of its own
        if isinstance(out, dict) and isinstance(out.get('data'), dict) and 'pid' in out['data']:
            out['data'] = {**out['data'], 'pid': '<pid>', 'port': '<port>', 'url': '<url>', 'time': '<time>'}
        return out

    def side_dir(self, is_rust: bool) -> str:
        return os.path.join(self.copy, 'side-rust' if is_rust else 'side-python')

    def both_side(self, name: str, param: dict) -> dict:
        """a call naming a folder of each side's own"""
        python_param = json.loads(json.dumps(param).replace('<side>', self.side_dir(False)))
        rust_param = json.loads(json.dumps(param).replace('<side>', self.side_dir(True)))
        one, two = self.python(name, python_param), self.rust(name, self.rust_param(rust_param))
        python_said = self.made_aliased(normalized(self.said(one, {}, self.example.root)), self.made_python)
        rust_said = self.made_aliased(normalized(self.said(two, {}, self.rust_root)), self.made_rust)
        self.assertEqual(python_said, rust_said, f'{name} {param}')
        return one

    def python(self, name: str, param: dict, root: str = '') -> dict:
        return json.loads(json.dumps(api_call(name, param, ApiContext(root or self.example.root))))

    def rust_at(self, name: str, param: dict, root: str) -> dict:
        request = urllib.request.Request(f'{self.url}/api/{name}', data=json.dumps({**param, 'project': root}).encode(), headers={'Content-Type': 'application/json', 'X-Dmt-Token': self.token})
        with urllib.request.urlopen(request, timeout=120) as answer:
            return json.loads(answer.read())

    def both_at(self, name: str, param: dict, root: dict) -> dict:
        """a call on another workspace of each side"""
        one, two = self.python(name, param, root['python']), self.rust_at(name, param, root['rust'])
        python_said = self.made_aliased(normalized(self.said(one, {}, self.example.root)), self.made_python)
        rust_said = self.made_aliased(normalized(self.said(two, {}, self.rust_root)), self.made_rust)
        self.assertEqual(python_said, rust_said, f'{name} {param}')
        return one

    def tree_same(self, python_root: str, rust_root: str):
        python = self.made_aliased(normalized(self.said(folder_files(python_root), {}, self.example.root)), self.made_python)
        rust = self.made_aliased(normalized(self.said(folder_files(rust_root), {}, self.rust_root)), self.made_rust)
        # the times a file says it was made at
        time_aside = lambda value: json.loads(re.sub(r'\d{4}-\d{2}-\d{2}T[0-9:.]+[+-]\d{2}:\d{2}', '<time>', json.dumps(value)))  # noqa: E731
        self.assertEqual(time_aside(python), time_aside(rust))

    def test_workspaces_and_doc_pages_made(self):
        both = self.both
        both('home/get', {})
        made = both('home/workspace', {})['data']
        both('home/workspace', {})
        both('project/init', {})
        both('project/init', {'name': 'Legacy → Cloud', 'isDocPage': False})
        both('project/init', {'name': 'Legacy → Cloud', 'isDocPage': False})
        self.both_side('project/init', {'dir': '<side>/given', 'name': 'Given', 'description': 'in a folder of its own'})
        self.both_side('project/init', {'dir': '<side>/given', 'name': 'Given'})
        both('project/recent/list', {})
        both('home/get', {})
        self.tree_same(os.path.join(self.python_data, 'project'), os.path.join(self.copy, 'data', 'project'))
        self.tree_same(os.path.join(self.side_dir(False), 'given'), os.path.join(self.side_dir(True), 'given'))
        self.assertTrue(os.path.isfile(os.path.join(made['root'], 'doc', '.doc-page', 'entry.yaml')))
        # the doc page of the workspace of the story, and react-doc's server of it
        both('doc/server/status', {})
        both('doc/server/start', {})
        both('doc/init', {'title': 'The example'})
        both('doc/init', {})
        self.tree_same(os.path.join(self.example.root, 'doc', '.doc-page'), os.path.join(self.rust_root, 'doc', '.doc-page'))
        # react-doc's server of a workspace that has a doc page: started, found again, stopped
        given = {side: os.path.join(self.side_dir(side == 'rust'), 'given') for side in ('python', 'rust')}
        self.addCleanup(lambda: [self.python('doc/server/stop', {}, given['python']), self.rust_at('doc/server/stop', {}, given['rust'])])
        for name in ('doc/server/status', 'doc/server/start', 'doc/server/status', 'doc/server/start', 'doc/server/stop', 'doc/server/status', 'doc/server/stop'):
            self.both_at(name, {}, given)
        self.both_at('doc/init', {}, given)


class TestTutorial(TestProjectInit):
    """the tutorial found by each where the configuration says (pages that answer, that refuse, that nobody
    serves; folders with and without a static build; an html file), and its static build served by each at
    /tutorial/ (nothing outside it): every answer the same"""

    def test_workspaces_and_doc_pages_made(self):
        pass

    def get_both(self, path: str):
        """GET path of the python transport and of the Rust serve: (status, media, body) of each"""
        import http.client
        from http.server import ThreadingHTTPServer
        import threading
        from dmt.api.transport import _HttpHandler
        if not hasattr(self, 'python_server'):
            handler = type('Handler', (_HttpHandler,), {'token': 'a-token', 'project_root': None})
            self.python_server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
            threading.Thread(target=self.python_server.serve_forever, daemon=True).start()
            self.addCleanup(self.python_server.server_close)
            self.addCleanup(self.python_server.shutdown)
        out = []
        for port in (self.python_server.server_address[1], int(self.url.rsplit(':', 1)[1])):
            connection = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
            try:
                connection.request('GET', path)
                answer = connection.getresponse()
                body = answer.read()
                # an answer of JSON read as JSON (python writes it with spaces, Rust without)
                if (answer.getheader('Content-Type') or '').startswith('application/json'):
                    body = json.loads(body)
                out.append((answer.status, answer.getheader('Content-Type'), answer.getheader('Cache-Control'), body))
            finally:
                connection.close()
        return out

    def test_tutorial_found_and_served(self):
        import http.server
        import threading
        base = tempfile.mkdtemp(prefix='dmt-parity-tutorial-')
        self.addCleanup(shutil.rmtree, base, True)
        build = os.path.join(base, 'build')
        os.makedirs(os.path.join(build, 'assets'))
        for name, text in (('index.html', '<!doctype html><title>tutorial</title>'), ('assets/page.js', 'export const a = 1;'), ('assets/style.css', 'a {}'),
                           ('assets/data.json', '{}'), ('assets/font.woff2', 'x'), ('assets/thing.unknown', 'x'), ('one.html', '<p>one</p>')):
            with open(os.path.join(build, name), 'w', encoding='utf-8') as stream:
                stream.write(text)
        with open(os.path.join(base, 'secret.txt'), 'w', encoding='utf-8') as stream:
            stream.write('not served')
        os.makedirs(os.path.join(base, 'empty'))
        # a page that answers, one that refuses, a port nothing listens on
        class Page(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(404 if self.path.startswith('/missing') else 200)
                self.end_headers()

            def log_message(self, *_):
                pass
        page = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Page)
        threading.Thread(target=page.serve_forever, daemon=True).start()
        self.addCleanup(page.server_close)
        self.addCleanup(page.shutdown)
        probe = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Page)
        dead = f'http://127.0.0.1:{probe.server_address[1]}'
        probe.server_close()
        live = f'http://127.0.0.1:{page.server_address[1]}'
        both = self.both
        both('tutorial/find', {})
        for source_list, portal in (([dead, f'{live}/missing', os.path.join(base, 'nothing'), os.path.join(base, 'empty'), os.path.join(base, 'secret.html'), live], 'tutorial'),
                                    ([dead, build], ' Tutorial '), ([os.path.join(build, 'one.html')], ''), ([dead], 'tutorial'), (['../nowhere-at-all', '~/nowhere-either'], 'x')):
            both('config/update', {'patch': {'tutorial': {'sourceList': source_list, 'portal': portal}}})
            both('tutorial/find', {})
        both('config/update', {'patch': {'tutorial': {'sourceList': [dead, build]}}})
        for path in ('/tutorial/index.html?portal=tutorial', '/tutorial/', '/tutorial/assets/page.js', '/tutorial/assets/style.css', '/tutorial/assets/data.json', '/tutorial/assets/font.woff2',
                     '/tutorial/assets/thing.unknown', '/tutorial/one.html#x', '/tutorial/../secret.txt', '/tutorial/%2e%2e/secret.txt', '/tutorial/assets/../../secret.txt', '/tutorial/nothing.js',
                     '/tutorial/assets', '/health'):
            python, rust = self.get_both(path)
            self.assertEqual(python, rust, path)
        both('config/update', {'patch': {'tutorial': {'sourceList': [os.path.join(build, 'one.html')]}}})
        for path in ('/tutorial/', '/tutorial/index.html', '/tutorial/assets/page.js'):
            python, rust = self.get_both(path)
            self.assertEqual(python, rust, path)


WRITE_TIME = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}[+-]\d{2}:\d{2}')
# the tables of a target of an example whose rows get ids of the database's own making
ROW_ID_MADE_TABLE = {'new_unit_new_facility', 'new_contact_new_tag', 'new_systemuser_new_area', 'new_account_new_site', 'new_facility', 'new_chargetype'}


def example_files(root: str) -> dict:
    """the files of the example instances of a workspace (example/{instance}/): example.yaml, the documents, and the
    local databases read: each table's rows (the ids the database gave itself and the times it wrote put aside)"""
    import sqlite3
    import yaml
    out = {}
    base = os.path.join(root, 'example')
    for folder, _, name_list in os.walk(base):
        for name in sorted(name_list):
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, base).replace(os.sep, '/')
            if name == 'data.sqlite':
                connection = sqlite3.connect(path)
                try:
                    for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"):
                        # what a database wrote itself: the time of a write (to the millisecond), and the ids of the
                        # rows it made (associations, a master registered twice): those rows compared whatever their order
                        row_list = [json.loads(WRITE_TIME.sub('<time>', text)) for (text,) in connection.execute(f'SELECT data FROM "{table}" ORDER BY sk')]
                        if table[2:] in ROW_ID_MADE_TABLE and '/target/' in relative:
                            row_list = sorted((json.dumps({key: one for key, one in row.items() if key != f'{table[2:]}id'}, ensure_ascii=False, sort_keys=True) for row in row_list))
                        out[f'{relative}/{table}'] = normalized(row_list)
                finally:
                    connection.close()
            elif name == 'schema.json':
                with open(path, encoding='utf-8') as f:
                    data = json.load(f)
                out[relative] = {**data, 'info': {key: '<guid>' if key in ('organizationId', 'userId') else value for key, value in (data.get('info') or {}).items()}}
            elif name.endswith('.yaml'):
                with open(path, encoding='utf-8') as f:
                    out[relative] = normalized(yaml.safe_load(f))
            elif name.endswith(('.md', '.json')):
                with open(path, encoding='utf-8') as f:
                    out[relative] = f.read()
    return out


class TestExample(TestProjectInit):
    """examples added by each to a workspace of its own and to a new one: the small one read directly and behind the
    mock Web API, the medium one migrated and checked; made again, removed: every answer, every item, every run and
    every file of the instances the same (the rows of the local databases seeded alike)"""
    # the ids a database gives the rows it makes itself, and the times it writes them
    GUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')

    def test_workspaces_and_doc_pages_made(self):
        pass

    @staticmethod
    def row_made_list(root: str) -> list:
        """the ids a target database of an example gave the rows registered there after its migration (a master
        registered twice): its own, made at random"""
        import sqlite3
        out = []
        for folder in glob.glob(os.path.join(root, 'example', '*', 'local-db', 'target', 'data.sqlite')):
            connection = sqlite3.connect(folder)
            try:
                for table in ('new_facility', 'new_chargetype'):
                    try:
                        out.extend(row_id for (row_id, data) in connection.execute(f'SELECT id, data FROM "t_{table}"') if '重複登録' in data)
                    except sqlite3.OperationalError:
                        continue
            finally:
                connection.close()
        return out

    @staticmethod
    def id_list_sorted(value):
        if isinstance(value, dict):
            out = {}
            for key, one in value.items():
                if key == 'targetIdList' and isinstance(one, list):
                    out[key] = sorted(one)
                elif key == 'candidateList' and isinstance(one, list):
                    # the rows an ambiguous row found, each judged against it: in the order of their ids, and those the
                    # database made stand anywhere; what they differ in, the times the database wrote them put aside
                    out[key] = sorted((TestExample.time_written_out(TestExample.id_list_sorted(found)) for found in one), key=lambda found: json.dumps(found, sort_keys=True, ensure_ascii=False))
                else:
                    out[key] = TestExample.id_list_sorted(one)
            return out
        if isinstance(value, list):
            return [TestExample.id_list_sorted(one) for one in value]
        return value

    TIME_WRITTEN = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}[+-]\d{2}:\d{2}$')

    @staticmethod
    def time_written_out(value):
        if isinstance(value, dict):
            return {key: TestExample.time_written_out(one) for key, one in value.items()}
        if isinstance(value, list):
            return [TestExample.time_written_out(one) for one in value]
        return '<time-written>' if isinstance(value, str) and TestExample.TIME_WRITTEN.match(value) else value

    def made_aliased(self, value, made: dict):
        text = json.dumps(value, ensure_ascii=False)
        for row_id in self.row_made_list(self.example.root) + self.row_made_list(self.rust_root):
            text = text.replace(row_id, '<row-made>')
        value = self.id_list_sorted(json.loads(text))
        return run_normalized(TestScan.read_time_put_aside(TestCanvasReading.time_put_aside(super().made_aliased(value, made))))

    def example_run_files(self, root: str) -> dict:
        """the runs of the executions of the instances: their journals as the events they hold, whatever their order
        (the steps asking each database run side by side), who each database said the reader is put aside (the user a
        local database gives itself)"""
        out = run_files(root)
        row_made = self.row_made_list(root)

        def made_out(text: str) -> str:
            for row_id in row_made:
                text = text.replace(row_id, '<row-made>')
            return text
        for key, value in out.items():
            if key.endswith('journal.jsonl'):
                out[key] = self.events_sorted(value)
            elif '/key/' in key and isinstance(value, str):
                # the ids of a target by their key, in the order of its ids: those the database made stand anywhere
                data = json.loads(made_out(value))
                out[key] = {**data, 'idListByKey': {one: sorted(id_list) for one, id_list in sorted((data.get('idListByKey') or {}).items())}}
            elif '/outcome/' in key and isinstance(value, str):
                out[key] = [self.id_list_sorted(json.loads(line)) for line in made_out(value).splitlines() if line.strip()]
            elif '/prepare/' in key and isinstance(value, str):
                # what a prepare step decided, of a run of an example (run/example/{instance}/{id}/prepare)
                out[key] = normalized(json.loads(value))
        return out

    def log_put_aside(self, value):
        """the log of a report of a check execution: its entries whatever their order, the user put aside"""
        if isinstance(value, dict):
            return {key: (self.events_sorted(one) if key == 'logList' and isinstance(one, list) else self.log_put_aside(one)) for key, one in value.items()}
        if isinstance(value, list):
            return [self.log_put_aside(one) for one in value]
        return value

    def events_sorted(self, event_list: list) -> list:
        text_list = [json.dumps(run_normalized({name: '<index>' if name == 'index' else one for name, one in event.items()}), ensure_ascii=False, sort_keys=True) for event in event_list]
        return sorted(self.GUID.sub('<user>', text) if '"user"' in text else text for text in text_list)

    def files_same(self):
        """the readings say where their local database lies: in the workspace of each side; the runs of each"""
        for reader in (lambda root: self.log_put_aside(workspace_files(root)), self.example_run_files):
            python = self.made_aliased(normalized(self.said(reader(self.example.root), {}, self.example.root)), self.made_python)
            rust = self.made_aliased(normalized(self.said(reader(self.rust_root), {}, self.rust_root)), self.made_rust)
            if python != rust and os.environ.get('DMT_PARITY_DUMP'):
                for side, said in (('python', python), ('rust', rust)):
                    with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}-files.json'), 'w', encoding='utf-8') as f:
                        json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
            self.assertEqual(python, rust)

    def instance_same(self):
        python = self.made_aliased(normalized(example_files(self.example.root)), self.made_python)
        rust = self.made_aliased(normalized(example_files(self.rust_root)), self.made_rust)
        if python != rust and os.environ.get('DMT_PARITY_DUMP'):
            for side, said in (('python', python), ('rust', rust)):
                with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}-example.json'), 'w', encoding='utf-8') as f:
                    json.dump(said, f, indent=1, ensure_ascii=False, sort_keys=True)
        self.assertEqual(python, rust)

    # in the text of a version compared line by line: the version of a reading a table was copied from, made by each
    VERSION_LINE = re.compile(r'((?:versionId|base): )[\w-]+')

    def versions_same(self, pid: str) -> None:
        """the versions of the migration check plan of an example, and two of them compared (each way two versions
        differ: doc/dmt_impl_example.md); in the text of the lines, the times and the versions of the readings each
        side made put aside"""
        self.both('check/plan/version/list', {'id': pid})
        for before, after in (('v1', 'v2'), ('reviewed', 'after the first run'), ('v3', 'v4'), ('as derived', '')):
            param = {'id': pid, 'before': before, **({'after': after} if after else {})}
            said = []
            for answer, root, made in ((self.python('check/plan/version/compare', param), self.example.root, self.made_python),
                                       (self.rust('check/plan/version/compare', self.rust_param(param)), self.rust_root, self.made_rust)):
                # what changed inside a line naming an id each side made: its characters differ
                for hunk in ((answer.get('data') or {}).get('text') or {}).get('hunkList') or []:
                    for line in hunk.get('lineList') or []:
                        if 'pieceList' in line and MADE_ID.search(line.get('text') or ''):
                            line['pieceList'] = '<pieces of an id made>'
                text = self.VERSION_LINE.sub(r'\1<version>', WRITE_TIME.sub('<time>', json.dumps(answer, ensure_ascii=False)))
                said.append(self.made_aliased(normalized(self.said(json.loads(text), {}, root)), made))
            if said[0] != said[1] and os.environ.get('DMT_PARITY_DUMP'):
                for side, one in zip(('python', 'rust'), said):
                    with open(os.path.join(os.environ['DMT_PARITY_DUMP'], f'{side}.json'), 'w', encoding='utf-8') as f:
                        json.dump(one, f, indent=1, ensure_ascii=False, sort_keys=True)
            self.assertEqual(said[0], said[1], f'check/plan/version/compare {param}')
            self.assertEqual(said[0]['code'], 0, said[0])

    def test_examples(self):
        both = self.both
        both('example/list', {})
        both('example/add', {'type': 'nothing'})
        made = both('example/add', {})['data']
        self.versions_same(made['checkPlan'])
        self.instance_same()
        both('example/add', {'type': 'small', 'isWebApi': True})
        both('example/list', {})
        both('example/reset', {'instance': 'small-1'})
        both('example/remove', {'instance': 'small-2'})
        both('example/remove', {'instance': 'small-9'})
        both('example/remove', {'instance': 'nothing'})
        both('example/list', {})
        self.instance_same()
        self.files_same()

    def test_medium_example(self):
        made = self.both('example/add', {'type': 'medium'})['data']
        self.versions_same(made['checkPlan'])
        self.both('example/list', {})
        self.instance_same()
        self.files_same()

    def test_example_workspace_made(self):
        self.both_side('example/create', {'dir': '<side>/made', 'type': 'small'})
        self.both_side('example/create', {'dir': '<side>/made'})
        self.both('example/create', {'type': 'small', 'isWebApi': True})
        self.both('project/recent/list', {})


class TestExampleInput(TestExample):
    """an example added by each to the input workspace: beside its resources, the versioned check plan of its tables
    in three versions, compared; every answer and every file of the tool the same"""

    def prepare(self) -> None:
        super().prepare()
        self.example.project.update({'role': 'check-input'})

    def made_aliased(self, value, made: dict):
        # the times the tables were read, in the text of versions compared line by line
        return json.loads(WRITE_TIME.sub('<time>', json.dumps(super().made_aliased(value, made), ensure_ascii=False)))

    def test_examples(self):
        pass

    def test_medium_example(self):
        pass

    def test_example_workspace_made(self):
        pass

    def test_input_example(self):
        both = self.both
        made = both('example/add', {})['data']
        pid = made['inputPlan']
        both('check-input/resource/list', {'kind': 'versioned-plan'})
        both('check-input/versioned-plan/version/list', {'id': pid})
        both('check-input/versioned-plan/version/compare', {'id': pid, 'before': 'v1'})
        both('check-input/versioned-plan/version/compare', {'id': pid, 'before': 'v2', 'after': 'v3'})
        both('check-input/graph', {})
        self.instance_same()
        self.files_same()
        for reader in (input_files, versioned_files):
            python = self.made_aliased(normalized(self.said(reader(self.example.root), {}, self.example.root)), self.made_python)
            rust = self.made_aliased(normalized(self.said(reader(self.rust_root), {}, self.rust_root)), self.made_rust)
            self.assertEqual(python, rust, reader.__name__)
        both('example/remove', {'instance': 'small-1'})
        both('check-input/resource/list', {'kind': 'versioned-plan'})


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
