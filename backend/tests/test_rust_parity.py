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
        return {key: ('<time>' if TIME_KEY.match(key) and value[key] else '<version>' if key == 'versionId' and value[key]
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

    def setUp(self):
        self.exe = skip_unless_built(self)
        self.example = ExampleProject(row_count=1, is_snapshot=self.IS_SNAPSHOT)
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
        self.assertEqual(normalized(self.said(one, self.alias_python, self.example.root)), normalized(self.said(two, self.alias_rust, self.rust_root)), f'{name} {param}')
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
