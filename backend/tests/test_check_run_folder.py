"""A folder for the Migration check execution tool (doc/chk_impl_run_folder.md): what it holds, what keeps it from
being written. That the tool runs it as the Migration check does: rust-check-exec/tests/run_folder_test.py."""
from __future__ import annotations

import base64
import os
import stat
import tempfile

import yaml

from dmt.api.registry import api_call
from dmt.check.check_exec import exec_create
from dmt.check.check_plan import plan_create, plan_get, plan_param_set, plan_update
from dmt.check_input.input_format import version_plan_of
from dmt.check_input.input_pack import pack_read
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.pack.pack_container import pack_integrity

from tests.fixture import zip_files
from tests.test_check import CheckCase


def read(*part: str) -> bytes:
    with open(os.path.join(*part), 'rb') as stream:
        return stream.read()


class TestRunFolder(CheckCase):
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.out = temporary.name
        store = ConnectionStore(self.project)
        for rid, auth, secret in (('legacy-web', {'kind': 'ntlm', 'user': 'CORP\\reader'}, {'password': 'p4ss: "#1"'}),
                                  ('cloud-a', {'kind': 'oauth-client-credentials', 'tenant': 't', 'clientId': 'a'}, {'clientSecret': 's-a'}),
                                  ('cloud-b', {'kind': 'oauth-client-credentials', 'tenant': 't', 'clientId': 'b'}, {})):
            store.create({'id': rid, 'name': rid, 'method': 'webapi', 'url': f'https://{rid[:-2]}.example/org', 'auth': auth})
            if secret:
                store.secret_set(rid, secret)
        databases = DatabaseStore(self.project)
        databases.create({'id': 'legacy-real', 'name': 'Legacy', 'api': 'webapi', 'connection': 'legacy-web'})
        databases.create({'id': 'cloud-real', 'name': 'Cloud', 'api': 'webapi', 'connection': 'cloud-a', 'connectionList': ['cloud-a', 'cloud-b']})
        PoolStore(self.project).create({'id': 'cloud-pool', 'name': 'Cloud accounts', 'database': 'cloud-real', 'connectionList': ['cloud-a', 'cloud-b'], 'workerPerConnection': 3})
        self.plan = plan_create(self.project, name='Rehearsal', mig_plan=self.example.plan_make())
        plan_param_set(self.project, self.plan['id'], {'id': 'source', 'type': 'database', 'database': 'legacy-real'})
        self.plan = plan_param_set(self.project, self.plan['id'], {'id': 'target', 'type': 'database', 'database': 'cloud-real', 'pool': 'cloud-pool'})

    def through(self, source='legacy-web', target=('pool', 'cloud-pool')):
        return {'source': {'kind': 'connection', 'id': source}, 'target': {'kind': target[0], 'id': target[1]}}

    def write(self, **param):
        return self.call('check/run-folder/write', **{'plan': self.plan['id'], 'through': self.through(), 'path': self.out, **param})

    def test_what_would_be_written_is_said_first(self):
        seen = self.call('check/run-folder/preview', plan=self.plan['id'])
        self.assertEqual((seen['pair'], len(seen['pairList']), len(seen['actionList']), seen['otherCount']), ('source:target', 1, len(self.plan['actionList']), 0))
        self.assertEqual([one['why'] for one in seen['actionList']], [''] * len(seen['actionList']))
        source, target = seen['sideList']
        by = {one['id']: one for one in source['throughList'] + target['throughList']}
        # a local database is no database the tool reaches: said, and another chosen to start with
        self.assertIn('Web API alone', by['legacy-local']['why'])
        self.assertEqual((source['chosen'], target['chosen']), ({'kind': 'connection', 'id': 'legacy-web'}, {'kind': 'pool', 'id': 'cloud-pool'}))
        # what is of another database is offered after them, said so
        self.assertEqual([(one['id'], one['isOther']) for one in source['throughList']][:2], [('legacy-web', False), ('cloud-pool', True)])
        self.assertEqual([(one['id'], one['secret']) for one in by['cloud-pool']['connectionList']], [('cloud-a', 'kept'), ('cloud-b', 'lacking')])

    def test_the_folder_is_what_the_tool_looks_for(self):
        out = self.write(description='本番: "確認" #1')
        self.assertEqual(out['path'], os.path.join(os.path.realpath(self.out), 'config'))
        config = yaml.safe_load(read(out['path'], 'config.yaml'))
        self.assertEqual((config['format'], config['mode'], config['description']), ('dmt.check-exec-config/1', 'fixed-run', '本番: "確認" #1'))
        # a pool is each of its connections, working as many times at once as the pool says
        self.assertEqual(config['connection'], {'source': ['connection/source-1.yaml'], 'target': ['connection/target-1.yaml', 'connection/target-2.yaml']})
        file_by = {name: yaml.safe_load(read(out['path'], name)) for names in config['connection'].values() for name in names}
        self.assertEqual(file_by['connection/source-1.yaml']['secret'], {'password': 'p4ss: "#1"'})
        self.assertEqual(file_by['connection/target-1.yaml']['secret'], {'clientSecret': 's-a'})
        self.assertNotIn('secret', file_by['connection/target-2.yaml'])
        self.assertEqual([one['itemList'][0]['data'].get('option', {}).get('workerPerConnection') for one in file_by.values()], [None, 3, 3])
        self.assertEqual((out['isSecretIn'], out['secretLackList']), (True, [{'side': 'target', 'name': 'cloud-b', 'secret': 'lacking'}]))
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(out['path'], 'connection/source-1.yaml')).st_mode), 0o600)
        # the plan: a pack of one versioned plan, kept as it is and locked, every action whole
        data = read(out['path'], config['plan']['file'])
        self.assertTrue(pack_integrity(data)['isLocked'])
        pack = pack_read(data, 'check-plan.zip')
        self.assertEqual((pack['refusedList'], [(one['kind'], one['id']) for one in pack['resourceList']]), ([], [('versioned-plan', config['plan']['id'])]))
        plan = version_plan_of(pack['resourceList'][0])
        self.assertEqual([one['id'] for one in plan['actionList']], [one['id'] for one in self.plan['actionList']])
        member = next(one for one in plan['actionList'] if one['source']['table']['logical'] == 'new_memberbasic')
        rule = {one.get('source'): one for one in member['columnList']}
        # what the table map of the migration plan means is written into the action
        self.assertEqual(rule['new_contactmethod']['choice'], {'by': 'map', 'map': {'optionList': [{'source': 1, 'target': 10}, {'source': 2, 'target': 20}, {'source': 3, 'target': 30}], 'onMissing': 'fail'}})
        self.assertEqual([step['op'] for step in rule['new_phone']['stepList']], ['digits', 'check-length'])
        self.assertEqual(rule['new_webjoin']['compare'], 'ignore')

    def test_without_the_secrets_none_is_anywhere(self):
        out = self.write(isSecretTaken=False)
        self.assertEqual((out['isSecretIn'], [one['name'] for one in out['secretLackList']]), (False, ['legacy-web', 'cloud-a', 'cloud-b']))
        for folder, _dirs, names in os.walk(out['path']):
            for name in names:
                data = read(folder, name)
                self.assertFalse(b'p4ss' in data or b's-a"' in data or b'secret:' in data, name)

    def test_a_folder_that_holds_anything_is_never_written_into(self):
        target = os.path.join(self.out, 'config')
        os.makedirs(os.path.join(target, '2026-12-16_14-30-05+09'))
        answer = api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(), 'path': self.out}, self.ctx)
        self.assertNotEqual(answer['code'], 0)
        self.assertIn('is not empty', answer['message'])
        self.assertEqual((os.listdir(self.out), os.listdir(target)), (['config'], ['2026-12-16_14-30-05+09']))
        self.assertEqual(os.path.basename(self.write(folderName='config second')['path']), 'config second')
        for name in ('a/b', '..', 'x.'):
            self.assertNotEqual(api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(), 'path': self.out, 'folderName': name}, self.ctx)['code'], 0, name)

    def test_as_a_zip_the_folder_is_named_for_its_place(self):
        path = os.path.join(self.out, 'handed on')
        out = self.write(container='zip', path=path)
        self.assertEqual(out['path'], os.path.realpath(path) + '.zip')
        self.assertEqual(sorted(zip_files(out['path'])), ['config/check-plan.zip', 'config/config.yaml', 'config/connection/source-1.yaml', 'config/connection/target-1.yaml', 'config/connection/target-2.yaml'])
        # for a browser: downloaded once, then kept nowhere
        made = self.write(container='zip', path='')
        got = self.call('check/run-folder/download', exportId=made['exportId'])
        self.assertEqual((got['fileName'], len(zip_files(base64.b64decode(got['base64'])))), ('Rehearsal (config).zip', 5))
        self.assertNotEqual(api_call('check/run-folder/download', {'exportId': made['exportId']}, self.ctx)['code'], 0)
        self.assertEqual(os.listdir(self.project.path('export', 'run-folder')), [])

    def test_the_plan_an_execution_froze_is_written_as_it_was(self):
        execution = exec_create(self.project, self.plan['id'])
        plan_update(self.project, self.plan['id'], {'name': 'Changed since', 'actionIdList': []})
        seen = self.call('check/run-folder/preview', exec=execution['id'])
        self.assertEqual((seen['name'], seen['origin']['exec'], len(seen['actionList'])), ('Rehearsal', execution['id'], len(self.plan['actionList'])))
        out = self.call('check/run-folder/write', exec=execution['id'], through=self.through(), path=self.out)
        self.assertEqual(out['actionCount'], len(self.plan['actionList']))

    def test_what_the_tool_cannot_run_is_said_and_never_written_otherwise(self):
        rule = {'source': 'new_name', 'target': 'new_name', 'compare': 'pipeline', 'stepList': [{'op': 'map', 'name': 'm', 'map': {'a': 'b'}, 'onMissing': 'keep'}, {'op': 'trim'}]}
        pid = self.plan_of_pair('new_area', 'new_area', name='Mapped by a step', column={'from': 'inline', 'columnList': [rule]})
        seen = self.call('check/run-folder/preview', plan=pid)
        self.assertIn('the step map, which the execution tool does not have', seen['actionList'][0]['why'])
        for param, word in (({'actionList': [plan_get(self.project, pid)['actionList'][0]['id']]}, 'cannot be run by the execution tool'), ({}, 'one action at least')):
            answer = api_call('check/run-folder/write', {'plan': pid, 'through': self.through(), 'path': self.out, **param}, self.ctx)
            self.assertNotEqual(answer['code'], 0)
            self.assertIn(word, answer['message'])
        answer = api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(source='legacy-local'), 'path': self.out}, self.ctx)
        self.assertIn('Web API alone', answer['message'])
        self.assertEqual(os.listdir(self.out), [])

    def test_a_plan_tried_on_a_local_database_is_handed_on_with_a_connection_chosen(self):
        for database in ('cloud', None):
            plan = plan_param_set(self.project, self.plan['id'], {'id': 'target', 'type': 'database', 'database': database})
            target = self.call('check/run-folder/preview', plan=self.plan['id'])['sideList'][1]
            # what the plan uses is what is shown, though the tool cannot use it: said, and never another put in its
            # place; bound to nothing, nothing of another database is chosen unasked
            connection = next(one for one in plan['paramList'] if one['id'] == 'target').get('connection')
            self.assertEqual(target['chosen'], {'kind': 'connection', 'id': connection} if database else None)
            if database:
                self.assertIn('Web API alone', next(one for one in target['throughList'] if one['id'] == connection)['why'])
            self.assertTrue(next(one for one in target['throughList'] if one['id'] == 'cloud-pool')['isOther'])
            answer = api_call('check/run-folder/write', {'plan': self.plan['id'], 'path': self.out}, self.ctx)
            self.assertIn('Web API alone' if database else 'choose a connection or a pool', answer['message'])
            # the other side is chosen all the same
            self.assertEqual(self.call('check/run-folder/preview', plan=self.plan['id'])['sideList'][0]['chosen'], {'kind': 'connection', 'id': 'legacy-web'})
        self.assertEqual(self.write()['connectionCount'], 3)
        # the database of a side gone: said so; the connection the plan used, while it is still here, and the other side chosen
        plan_param_set(self.project, self.plan['id'], {'id': 'target', 'type': 'database', 'database': 'cloud-real', 'pool': 'cloud-pool'})
        DatabaseStore(self.project).remove('legacy-real')
        source, target = self.call('check/run-folder/preview', plan=self.plan['id'])['sideList']
        self.assertEqual((source.get('isMissing'), source['chosen'], target.get('isMissing'), target['chosen']), (True, {'kind': 'connection', 'id': 'legacy-web'}, None, {'kind': 'pool', 'id': 'cloud-pool'}))
