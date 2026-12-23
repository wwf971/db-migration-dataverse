"""A folder for the Migration check execution tool (doc/chk_impl_run_folder.md): what it holds, what keeps it from
being written. That the tool runs it as the Migration check does: rust-check-exec/tests/run_folder_test.py."""
from __future__ import annotations

import base64
import os
import stat
import tempfile
import zipfile

import yaml

from dmt.api.registry import api_call
from dmt.check.check_exec import exec_create
from dmt.check.check_plan import plan_create, plan_get, plan_param_set, plan_update
from dmt.check_input.input_format import resource_check, version_plan_of
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore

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

    def test_the_folder_is_what_the_tool_works_in(self):
        out = self.write(description='本番: "確認" #1')
        # a folder of its own, named by its plan: its config file, its three folders, plain YAML files in them
        self.assertEqual(out['path'], os.path.join(os.path.realpath(self.out), 'Rehearsal'))
        self.assertEqual(sorted(os.listdir(out['path'])), ['01.コネクション', '02.検証計画', '03.アウトプット', 'config.yaml'])
        self.assertEqual(os.listdir(os.path.join(out['path'], '03.アウトプット')), [])
        config = yaml.safe_load(read(out['path'], 'config.yaml'))
        self.assertEqual(config, {'format': 'dmt.check-exec-config/2', 'description': '本番: "確認" #1', 'connectionFolder': '01.コネクション', 'planFolder': '02.検証計画', 'outputFolder': '03.アウトプット',
                                  'outputFolderField': 'shown', 'excelSameCell': 'value', 'autoExcel': True})
        # a pool is each of its connections, a file each under the name of the connection, working as many times at
        # once as the pool says
        self.assertEqual([(one['file'], one['sideList']) for one in out['connectionFileList']], [('legacy-web.yaml', ['source']), ('cloud-a.yaml', ['target']), ('cloud-b.yaml', ['target'])])
        self.assertEqual(out['fileList'], ['config.yaml', '02.検証計画/Rehearsal.yaml', '01.コネクション/legacy-web.yaml', '01.コネクション/cloud-a.yaml', '01.コネクション/cloud-b.yaml'])
        file_by = {one['file']: yaml.safe_load(read(out['path'], '01.コネクション', one['file'])) for one in out['connectionFileList']}
        self.assertEqual(file_by['legacy-web.yaml']['secret'], {'password': 'p4ss: "#1"'})
        self.assertEqual(file_by['cloud-a.yaml']['secret'], {'clientSecret': 's-a'})
        self.assertNotIn('secret', file_by['cloud-b.yaml'])
        self.assertEqual([one['itemList'][0]['data'].get('option', {}).get('workerPerConnection') for one in file_by.values()], [None, 3, 3])
        self.assertEqual((out['isSecretIn'], out['secretLackList']), (True, [{'side': 'target', 'name': 'cloud-b', 'secret': 'lacking'}]))
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(out['path'], '01.コネクション', 'legacy-web.yaml')).st_mode), 0o600)
        # the plan: one versioned plan of the fixed format as a YAML file (no pack), every action whole
        self.assertEqual(out['planFile'], 'Rehearsal.yaml')
        resource = resource_check(yaml.safe_load(read(out['path'], '02.検証計画', 'Rehearsal.yaml')))
        self.assertEqual((resource['kind'], resource['name'], len(resource['versionList']), 'outputFolder' in resource), ('versioned-plan', 'Rehearsal', 1, False))
        plan = version_plan_of(resource)
        self.assertEqual([one['id'] for one in plan['actionList']], [one['id'] for one in self.plan['actionList']])
        member = next(one for one in plan['actionList'] if one['source']['table']['logical'] == 'new_memberbasic')
        rule = {one.get('source'): one for one in member['columnList']}
        # what the table map of the migration plan means is written into the action
        self.assertEqual(rule['new_contactmethod']['choice'], {'by': 'map', 'map': {'optionList': [{'source': 1, 'target': 10}, {'source': 2, 'target': 20}, {'source': 3, 'target': 30}], 'onMissing': 'fail'}})
        self.assertEqual([step['op'] for step in rule['new_phone']['stepList']], ['digits', 'check-length'])
        self.assertEqual(rule['new_webjoin']['compare'], 'ignore')

    def test_the_files_and_the_folders_are_named_as_a_person_says(self):
        out = self.write(folderName='移行検証 本番', planFileName='01_マスタ比較', connectionFileName={'legacy-web': '移行元-本番.yaml', 'cloud-b': '移行先 B'},
                         folder={'connection': 'conn', 'plan': 'plans/2026', 'output': 'out'}, outputFolder='01.マスタ比較/郵便番号', outputFolderField='fixed', excelSameCell='equal')
        self.assertEqual(os.path.basename(out['path']), '移行検証 本番')
        self.assertEqual(out['fileList'], ['config.yaml', 'plans/2026/01_マスタ比較.yaml', 'conn/移行元-本番.yaml', 'conn/cloud-a.yaml', 'conn/移行先 B.yaml'])
        self.assertTrue(all(os.path.isfile(os.path.join(out['path'], *name.split('/'))) for name in out['fileList']))
        config = yaml.safe_load(read(out['path'], 'config.yaml'))
        self.assertEqual([config[key] for key in ('connectionFolder', 'planFolder', 'outputFolder', 'outputFolderField', 'excelSameCell')], ['conn', 'plans/2026', 'out', 'fixed', 'equal'])
        # where the results of this plan go under the output folder is said by its plan file
        self.assertEqual(yaml.safe_load(read(out['path'], 'plans', '2026', '01_マスタ比較.yaml'))['outputFolder'], '01.マスタ比較/郵便番号')
        # and where the workbook of a check item goes, by the check item itself, beside its name; whether they are
        # written at all, by the config file
        first, second = [one['id'] for one in self.plan['actionList'][:2]]
        said = self.write(folderName='per item', actionOutputFolder={first: '項目別/一つ目', second: ' '}, autoExcel=False)
        written = yaml.safe_load(read(said['path'], '02.検証計画', 'Rehearsal.yaml'))
        action_list = written['versionList'][0]['plan']['actionList']
        self.assertEqual([one.get('outputFolder') for one in action_list[:3]], ['項目別/一つ目', None, None])
        self.assertEqual(list(action_list[0])[:3], ['id', 'name', 'outputFolder'])
        self.assertFalse(yaml.safe_load(read(said['path'], 'config.yaml'))['autoExcel'])
        # placeholders the tool fills in when a run starts: of the plan, of a check item, of every check item at once
        said = self.write(folderName='placeholders', outputFolder='${index:02}.${name}', actionOutputFolderDefault='${plan}/${run}/${index%2d}.${name}', actionOutputFolder={first: '${index:02d}_${targetTable}'})
        placed = yaml.safe_load(read(said['path'], '02.検証計画', 'Rehearsal.yaml'))
        self.assertEqual((list(placed)[:6], placed['outputFolder'], placed['actionOutputFolder']), (['format', 'kind', 'id', 'name', 'outputFolder', 'actionOutputFolder'], '${index:02}.${name}', '${plan}/${run}/${index%2d}.${name}'))
        self.assertEqual(placed['versionList'][0]['plan']['actionList'][0]['outputFolder'], '${index:02d}_${targetTable}')
        # one the tool would not fill in is refused, in its words
        for param, word in (({'outputFolder': '${run}/x'}, '${run} is no placeholder here'), ({'actionOutputFolderDefault': '${order}'}, '${order} is no placeholder here'),
                            ({'actionOutputFolder': {first: '${name:02}'}}, 'asks digits of a text'), ({'outputFolder': '${index:x}'}, 'does not say a number of digits'), ({'outputFolder': '${index'}, 'closed by }')):
            answer = api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(), 'path': self.out, 'folderName': 'refused', **param}, self.ctx)
            self.assertIn(word, answer['message'], param)
        # the format itself does not hold the key: read as a resource of the format, the action is without it
        self.assertNotIn('outputFolder', resource_check(written)['versionList'][0]['plan']['actionList'][0])
        # a connection of both sides is one file
        both = self.call('check/run-folder/write', plan=self.plan['id'], through={'source': {'kind': 'connection', 'id': 'cloud-a'}, 'target': {'kind': 'connection', 'id': 'cloud-a'}}, path=self.out, folderName='both')
        self.assertEqual([(one['file'], one['sideList']) for one in both['connectionFileList']], [('cloud-a.yaml', ['source', 'target'])])
        # what a file system would not take is refused, never changed unsaid
        for param, word in (({'planFileName': 'a/b'}, 'the name of the file of the plan'), ({'connectionFileName': {'legacy-web': 'x?'}}, 'the connection legacy-web'), ({'connectionFileName': {'legacy-web': 'same', 'cloud-a': 'SAME.yaml'}}, 'two connection files'),
                            ({'folder': {'plan': '../elsewhere'}}, 'planFolder'), ({'folder': {'plan': 'x', 'output': 'X'}}, 'three folders'), ({'outputFolderField': 'gone'}, 'outputFolderField'), ({'excelSameCell': 'both'}, 'excelSameCell'),
                            ({'actionOutputFolder': {'no-such-action': 'x'}}, 'which is not written'), ({'actionOutputFolder': {self.plan['actionList'][0]['id']: 'a?b'}}, 'cannot contain')):
            answer = api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(), 'path': self.out, 'folderName': 'refused', **param}, self.ctx)
            self.assertNotEqual(answer['code'], 0, param)
            self.assertIn(word, answer['message'])
        self.assertFalse(os.path.exists(os.path.join(self.out, 'refused')))

    def test_a_plan_is_added_to_a_folder_of_the_tool_there_is(self):
        first = self.write()
        before = {name: read(first['path'], *name.split('/')) for name in first['fileList']}
        # its plan under another name; the connections there already (the same ones) are kept as they are
        added = self.write(container='into', path=first['path'], planFileName='Rehearsal second')
        self.assertEqual((added['fileList'], len(added['keptList']), added['path']), (['02.検証計画/Rehearsal second.yaml'], 3, first['path']))
        # a file of a name wanted that holds something else is never replaced, and nothing is written
        for param, word in (({}, 'Rehearsal.yaml is there already'), ({'planFileName': 'third', 'isSecretTaken': False}, 'legacy-web.yaml is there already')):
            answer = api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(), 'container': 'into', 'path': first['path'], **param}, self.ctx)
            self.assertNotEqual(answer['code'], 0)
            self.assertIn(word, answer['message'])
        self.assertEqual(sorted(os.listdir(os.path.join(first['path'], '02.検証計画'))), ['Rehearsal second.yaml', 'Rehearsal.yaml'])
        self.assertEqual({name: read(first['path'], *name.split('/')) for name in first['fileList']}, before)
        # the plan alone: no connection is asked for
        alone = self.call('check/run-folder/write', plan=self.plan['id'], container='into', path=first['path'], planFileName='alone', isConnectionTaken=False)
        self.assertEqual((alone['fileList'], alone['connectionCount'], alone['keptList']), (['02.検証計画/alone.yaml'], 0, []))
        # into the folders its config file names, wherever they are
        with open(os.path.join(first['path'], 'config.yaml'), 'w', encoding='utf-8') as stream:
            stream.write('format: dmt.check-exec-config/2\nconnectionFolder: c\nplanFolder: ../plans of all\noutputFolder: o\n')
        moved = self.write(container='into', path=first['path'])
        self.assertEqual(sorted(moved['fileList']), ['../plans of all/Rehearsal.yaml', 'c/cloud-a.yaml', 'c/cloud-b.yaml', 'c/legacy-web.yaml'])
        # a folder that is none of the tool, or of its earlier format, is said so
        for text, word in ((None, 'holds no config.yaml'), ('format: dmt.check-exec-config/1\nmode: fixed-run\n', 'is not a config file of the format')):
            folder = os.path.join(self.out, 'other')
            os.makedirs(folder, exist_ok=True)
            if text:
                with open(os.path.join(folder, 'config.yaml'), 'w', encoding='utf-8') as stream:
                    stream.write(text)
            answer = api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(), 'container': 'into', 'path': folder}, self.ctx)
            self.assertIn(word, answer['message'])

    def test_without_the_secrets_none_is_anywhere(self):
        out = self.write(isSecretTaken=False)
        self.assertEqual((out['isSecretIn'], [one['name'] for one in out['secretLackList']]), (False, ['legacy-web', 'cloud-a', 'cloud-b']))
        for folder, _dirs, names in os.walk(out['path']):
            for name in names:
                data = read(folder, name)
                self.assertFalse(b'p4ss' in data or b's-a"' in data or b'secret:' in data, name)

    def test_a_folder_that_holds_anything_is_never_written_over(self):
        target = os.path.join(self.out, 'Rehearsal')
        os.makedirs(os.path.join(target, '03.アウトプット', 'Rehearsal', '20261222_20152300+09'))
        answer = api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(), 'path': self.out}, self.ctx)
        self.assertNotEqual(answer['code'], 0)
        self.assertIn('is not empty', answer['message'])
        self.assertEqual((os.listdir(self.out), os.listdir(target)), (['Rehearsal'], ['03.アウトプット']))
        self.assertEqual(os.path.basename(self.write(folderName='Rehearsal second')['path']), 'Rehearsal second')
        for name in ('a/b', '..', 'x.'):
            self.assertNotEqual(api_call('check/run-folder/write', {'plan': self.plan['id'], 'through': self.through(), 'path': self.out, 'folderName': name}, self.ctx)['code'], 0, name)

    def test_as_a_zip_the_folder_is_in_it_whole(self):
        path = os.path.join(self.out, 'handed on')
        out = self.write(container='zip', path=path)
        self.assertEqual(out['path'], os.path.realpath(path) + '.zip')
        self.assertEqual(sorted(zip_files(out['path'])), ['Rehearsal/01.コネクション/cloud-a.yaml', 'Rehearsal/01.コネクション/cloud-b.yaml', 'Rehearsal/01.コネクション/legacy-web.yaml', 'Rehearsal/02.検証計画/Rehearsal.yaml',
                                                          'Rehearsal/config.yaml'])
        # its folder of results is in it, empty
        with zipfile.ZipFile(out['path']) as archive:
            self.assertIn('Rehearsal/03.アウトプット/', archive.namelist())
        # for a browser: downloaded once, then kept nowhere
        made = self.write(container='zip', path='')
        got = self.call('check/run-folder/download', exportId=made['exportId'])
        self.assertEqual((got['fileName'], len(zip_files(base64.b64decode(got['base64'])))), ('Rehearsal (execution tool).zip', 5))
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
