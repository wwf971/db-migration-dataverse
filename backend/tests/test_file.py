"""Resource files (doc/dmt_impl_file.md, dmt/file/): every kind written as a file and read back through
both containers, imported with its key taken, never holding a secret; a scope, held by a database or a
plan, written alone and imported into a holder chosen; a file opened as External worked
on where it is (its temp, Save with its back, Save As, Discard, Close), a file changed on the disk never
written over, a temp taken up when the file is opened again; what is made from an External resource
lying in your data, and an example never relating to one."""
from __future__ import annotations

import base64
import os
import shutil
import tempfile
import unittest

from dmt.api.registry import ApiContext, api_call
from dmt.core.error import DmtError
from dmt.core.isolation import isolation_check
from dmt.core.project import project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt.example.build import example_add
from dmt.file.file_kind import FILE_KIND, kind_of_path, path_of
from dmt.file.file_import import pack_rank_dropped
from dmt.file.file_pack import pack_build, pack_hash, pack_read, pack_rekey
from dmt.util.yaml_text import runner_call


def _runner_works() -> bool:
    return runner_call({'op': 'update', 'text': 'a: 1\n', 'value': {'a': 2}}).get('code') == 0


class Base(unittest.TestCase):
    root = ''

    def call(self, api_name: str, root: str = '', **arg):
        out = api_call(api_name, arg, ApiContext(root or self.root))
        assert out['code'] == 0, (api_name, out.get('message'))
        return out['data']

    def refused(self, api_name: str, root: str = '', **arg) -> str:
        out = api_call(api_name, arg, ApiContext(root or self.root))
        self.assertNotEqual(out['code'], 0, f'{api_name} was allowed')
        return out['message']


class RoundTripCase(Base):
    """every kind of a small example, through both containers, into another workspace and back"""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-test-file-')
        cls.other = tempfile.mkdtemp(prefix='dmt-test-file-other-')
        cls.out = tempfile.mkdtemp(prefix='dmt-test-file-out-')
        cls.project = project_init(cls.root, 'test')
        project_init(cls.other, 'other')
        example_add(cls.project, 'small')
        # a connection of the example reaches a local database, a folder of its own workspace: one of
        # the Web API is what a file carries to another workspace
        ConnectionStore(cls.project).create({'id': 'c-web', 'name': 'Cloud account', 'method': 'webapi', 'url': 'https://org.example.com', 'auth': {'kind': 'none'}})

    @classmethod
    def tearDownClass(cls):
        from dmt.driver.local import local_store_forget
        for side in ('source', 'target'):
            local_store_forget(cls.project.path('example', 'small-1', 'local-db', side))
        for one in (cls.root, cls.other, cls.out):
            shutil.rmtree(one, ignore_errors=True)

    def key_of(self, kind: str) -> str:
        if kind == 'connection':
            return 'c-web'
        if kind in ('check-report', 'mig-report'):
            # a report is a resource of its own once read from a file (doc/dmt_impl_execution.md#a-report-as-a-file):
            # the report of the example's execution with its plan, imported (the execution's own is {exec}.report)
            found = next((one['key'] for one in self.project.workspace.records(kind) if '.' not in one['key']), None)
            if found:
                return found
            exec_kind, api = ('check-exec', 'check/exec/export') if kind == 'check-report' else ('mig-exec', 'mig-exec/export')
            execution = next(one['key'] for one in self.project.workspace.records(exec_kind) if '.' not in one['key'])
            out = self.call(api, id=execution, isPlan=True, container='yaml')
            return self.call('file/import', path=self.project.path('export', 'resource', out['exportId'] + '.yaml'))['key']
        if kind == 'scope':
            return self.scope_key()
        return next(one['key'] for one in self.project.workspace.records(kind))

    def scope_key(self) -> str:
        """a scope of the example's source database, with a group: made once"""
        found = next((one['key'] for one in self.project.workspace.records('scope')), None)
        if found:
            return found
        database = next(one['key'] for one in self.project.workspace.records('database') if '.' not in one['key'])
        made = self.call('scope/create', holder=database, type='table', name='Members first', description='what moves first',
                         itemList=['new_memberbasic', {'logical': 'new_area', 'name': 'エリア'}, 'new_unit'])['scope']
        self.call('scope/group/create', holder=database, id=made['id'], name='Core', itemList=['new_area'])
        return f'{database}.scope.{made["id"]}'

    def test_every_kind_both_containers(self):
        for kind in FILE_KIND:
            key = self.key_of(kind)
            for container in ('yaml', 'zip'):
                with self.subTest(kind=kind, container=container):
                    path = os.path.join(self.out, f'{kind}.{container}')
                    written = self.call('file/export', key=key, path=path, container=container)
                    self.assertEqual(written['container'], container)
                    pack, read_container, _data = pack_read(path)
                    self.assertEqual(read_container, container)
                    self.assertEqual(pack['kind'], kind)
                    self.assertEqual(pack_hash(pack), pack_hash(pack_build(self.project, key)), 'the file holds the resource as it is')
                    # the parts its kind declares, never another version, an execution, a draft
                    for one in pack['itemList'][1:]:
                        self.assertTrue(one['part'].startswith('.'), one['part'])
                        self.assertNotEqual(one['part'], '.draft')
                    seen = self.call('file/inspect', path=path)
                    self.assertEqual(seen['kind'], kind)
                    self.assertEqual(len(seen['itemList']), len(pack['itemList']))
                    if FILE_KIND[kind].get('heldUnder'):
                        # held by another resource: imported into a holder chosen there (test_a_scope_file_is_imported_into_a_holder_chosen)
                        holder = self.call('database/create', root=self.other, name='Holder')['id']
                        made = self.call('file/import', root=self.other, path=path, holder=holder)
                        self.assertEqual(kind_of_path(made['path']), (kind, made['key']))
                        continue
                    # into a workspace that has none of what it names: written still, what it names said not found
                    made = self.call('file/import', root=self.other, path=path)
                    self.assertEqual(made['folder'], 'real')
                    from dmt.core.project import Project
                    other = Project(self.other)
                    again = pack_build(other, made['key'])
                    # as it was written, but for its rank: a copy has no place in this workspace's lists yet
                    self.assertEqual(pack_hash(again), pack_hash(pack_rekey(pack_rank_dropped(pack), made['key'])), 'imported as it was written, unranked')
                    self.assertEqual(kind_of_path(made['path']), (kind, made['key']))

    def test_a_scope_file_is_imported_into_a_holder_chosen(self):
        """a scope is a part of what holds it: written alone, saying what held it; imported into a database
        or a plan a person chooses (never under the key it had, never opened where it is), its items, groups
        and description as they were, saying the file it came from"""
        key = self.scope_key()
        database = key.split('.scope.')[0]
        before = self.call('scope/get', holder=database, id=key.split('.scope.')[1])['scope']
        path = os.path.join(self.out, 'members.yaml')
        self.call('file/export', key=key, path=path)
        with open(path, encoding='utf-8') as stream:
            text = stream.read()
        self.assertTrue(text.startswith('# A scope of db-migration-tool'), text[:120])
        seen = self.call('file/inspect', path=path, tool='check')
        self.assertEqual((seen['kind'], seen['isHeld'], seen['isTaken'], seen['heldBy']['key'], seen['summary']), ('scope', True, True, database, {'type': 'table', 'itemCount': 3, 'groupCount': 1}))
        # the page of a scope exports the scope, never its database
        self.assertEqual(kind_of_path(f'/database/{database}/scope/{key.split(".scope.")[1]}'), ('scope', key))
        self.assertEqual(path_of('scope', key, 'database'), f'/database/{database}/scope/{key.split(".scope.")[1]}')
        # where it goes is a person's choice: said, else refused; never opened as External
        self.assertIn('imported into what holds it', self.refused('file/import', path=path))
        self.assertIn('not opened as External', self.refused('file/open', path=path))
        self.assertIn('nothing holding scopes', self.refused('file/import', path=path, holder='c-web'))
        # into a plan of the workspace: a copy of its own, saying where it came from
        plan = self.call('check/plan/create', name='Takes a scope')['id']
        made = self.call('file/import', path=path, holder=plan, tool='check')
        self.assertEqual((made['kind'], made['path']), ('scope', f'/check/plan/{plan}/scope/{made["scope"]["id"]}'))
        got = self.call('scope/get', holder=plan, id=made['scope']['id'])['scope']
        self.assertEqual([(one.get('logical'), one.get('name')) for one in got['itemList']], [(one.get('logical'), one.get('name')) for one in before['itemList']])
        self.assertEqual([(one['name'], one['itemCount']) for one in got['groupList']], [('Core', 1)])
        self.assertEqual((got['name'], got['description']), (before['name'], before['description']))
        # where it came from, by name alone: a key of where the file was written names nothing here (an example's database, from your data)
        self.assertEqual({key_said: got['from'].get(key_said) for key_said in ('file', 'holderName', 'holderKind', 'holder')},
                         {'file': 'members.yaml', 'holderName': seen['heldBy']['name'], 'holderKind': 'database', 'holder': None})
        self.assertIn(plan, [one['id'] for one in self.call('scope/holder/list', tool='check')['holderList']])
        self.assertNotIn(plan, [one['id'] for one in self.call('scope/holder/list', tool='migration')['holderList']])
        # its bytes, as a browser gives them, into the database it came from: another scope, of its own name
        with open(path, 'rb') as stream:
            content = base64.b64encode(stream.read()).decode()
        again = self.call('scope/import', holder=database, source={'content': content, 'name': 'members.yaml'}, name='Members again')['scope']
        self.assertEqual((again['name'], again['itemCount']), ('Members again', 3))
        self.assertNotEqual(again['id'], key.split('.scope.')[1])
        # a file of another kind is no scope
        other = os.path.join(self.out, 'connection.yaml')
        self.call('file/export', key='c-web', path=other)
        self.assertIn('not a scope', self.refused('scope/import', holder=database, source={'path': other}))

    def test_database_carries_its_active_reading(self):
        key = self.key_of('database')
        path = os.path.join(self.out, 'db-reading.zip')
        self.call('file/export', key=key, path=path)
        pack, container, _ = pack_read(path)
        self.assertEqual(container, 'zip', 'a database is a zip by its kind')
        part_set = {one['part'] for one in pack['itemList']}
        self.assertIn('.table-list', part_set)
        self.assertTrue(any(one.startswith('.canvas.') for one in part_set))
        made = self.call('file/import', root=self.other, path=path)
        listed = self.call('database/get', root=self.other, id=made['key'])
        self.assertTrue(listed.get('canvasList'), 'its canvases are said by the database it is imported as')

    def test_import_with_its_key_taken(self):
        key = self.key_of('check-plan')
        path = os.path.join(self.out, 'plan-again.yaml')
        self.call('file/export', key=key, path=path)
        made = self.call('file/import', path=path)
        self.assertNotEqual(made['key'], key)
        self.assertEqual(made['keyBefore'], key)
        # it names the databases of the example only: it joins that example again
        self.assertEqual(made['folder'], 'example/small-1')
        self.assertTrue(all(one['isFound'] for one in made['needList']))
        self.assertEqual(self.project.workspace.record(made['key'])['pathList'], [f'/check/plan/{made["key"]}'])

    def test_tool_says_what_it_takes(self):
        path = os.path.join(self.out, 'plan.yaml')
        self.call('file/export', key=self.key_of('mig-plan'), path=path)
        seen = self.call('file/inspect', path=path, tool='check')
        self.assertFalse(seen['isTaken'])
        self.assertIn('Migration', seen['takenWhy'])
        self.assertIn('Migration check does not take', self.refused('file/open', path=path, tool='check'))


class SecretCase(Base):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-test-file-secret-')
        cls.project = project_init(cls.root, 'test')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_a_connection_file_never_holds_a_secret(self):
        store = ConnectionStore(self.project)
        store.create({'id': 'c-basic', 'name': 'Basic', 'method': 'webapi', 'url': 'https://org.example.com', 'auth': {'kind': 'basic', 'user': 'someone', 'password': 'env:DMT_TEST_PW'}})
        store.secret_set('c-basic', {'token': 'very-secret-token'})
        for container in ('yaml', 'zip'):
            path = os.path.join(self.root, f'connection.{container}')
            self.call('file/export', key='c-basic', path=path, container=container)
            with open(path, 'rb') as stream:
                data = stream.read()
            pack, _container, _ = pack_read(path)
            text = repr(pack)
            self.assertNotIn('very-secret-token', text)
            self.assertNotIn(b'very-secret-token', data)
            self.assertNotIn('DMT_TEST_PW', text, 'where a secret is read on this machine stays here too')
            self.assertEqual(pack['itemList'][0]['data']['auth'].get('user'), 'someone')


class ExternalCase(Base):
    """a check plan of your data, its file opened as External"""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='dmt-test-file-ext-')
        self.out = tempfile.mkdtemp(prefix='dmt-test-file-ext-out-')
        self.project = project_init(self.root, 'test')
        ConnectionStore(self.project).create({'id': 'c1', 'name': 'Legacy account', 'method': 'webapi', 'url': 'https://org.example.com', 'auth': {'kind': 'none'}})
        DatabaseStore(self.project).create({'id': 'd1', 'name': 'Legacy', 'connection': 'c1'})
        DatabaseStore(self.project).create({'id': 'd2', 'name': 'Cloud', 'connection': 'c1'})
        plan = self.call('check/plan/create', name='Legacy against Cloud',
                         paramList=[{'id': 'source', 'type': 'database', 'database': 'd1'}, {'id': 'target', 'type': 'database', 'database': 'd2'}])
        self.plan = plan['id']
        self.path = os.path.join(self.out, 'plan.yaml')
        self.call('file/export', key=self.plan, path=self.path)
        # a person's own words in the file
        with open(self.path, 'r', encoding='utf-8') as stream:
            text = stream.read()
        with open(self.path, 'w', encoding='utf-8') as stream:
            stream.write(text.replace('kind: check-plan', 'kind: check-plan  # kept in git', 1))
        # the plan of the workspace goes: the file is opened under its own key
        self.call('check/plan/remove', id=self.plan)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.out, ignore_errors=True)

    def temp(self) -> str:
        return os.path.join(self.out, 'plan-temp.yaml')

    def back(self) -> str:
        return os.path.join(self.out, 'plan-back.yaml')

    def test_open_edit_save_discard_close(self):
        opened = self.call('file/open', path=self.path, tool='check')
        key = opened['key']
        self.assertEqual(key, self.plan, 'its own key, free here')
        self.assertTrue(opened['folder'].startswith('external/'))
        self.assertFalse(opened['isUnsaved'])
        workspace = self.project.workspace
        self.assertTrue(workspace.is_external(key))
        self.assertTrue(workspace.is_external(f'{key}.draft'), 'a part not written yet is of its file too')
        node = next(one for one in self.call('check/graph')['nodeList'] if one['path'] == f'/check/plan/{key}')
        self.assertTrue(node['isExternal'])
        self.assertEqual(node['externalId'], opened['id'])
        # a change: into the temp beside the file, the file as it was
        self.call('check/plan/update', id=key, name='Renamed in the app')
        self.assertTrue(os.path.isfile(self.temp()))
        self.assertTrue(workspace.external_of(key)['isUnsaved'])
        self.assertEqual(pack_read(self.path)[0]['name'], 'Legacy against Cloud')
        # Save: the plan's changes folded in, the file before kept as its back, the temp gone
        saved = self.call('file/save', key=key)
        self.assertFalse(saved['isUnsaved'])
        self.assertFalse(os.path.isfile(self.temp()))
        self.assertTrue(os.path.isfile(self.back()))
        document = pack_read(self.path)[0]['itemList'][0]['data']
        self.assertEqual(document['name'], 'Renamed in the app')
        if _runner_works():
            with open(self.path, encoding='utf-8') as stream:
                self.assertIn('# kept in git', stream.read(), 'what a person wrote around the values stays')
        # changed on the disk: never written over unless asked, read again by discard
        with open(self.path, 'a', encoding='utf-8') as stream:
            stream.write('# touched by someone else\n')
        self.assertTrue(self.call('file/get', key=key)['isChangedOnDisk'])
        self.call('check/plan/update', id=key, name='Another name')
        self.assertIn('changed on the disk', self.refused('file/save', key=key))
        discarded = self.call('file/discard', key=key)
        self.assertFalse(discarded['isUnsaved'])
        self.assertFalse(discarded['isChangedOnDisk'])
        self.assertEqual(discarded['name'], 'Renamed in the app')
        # Close: refused with changes not saved, unless they are thrown away
        self.call('check/plan/update', id=key, name='Not to keep')
        self.assertIn('changes not saved', self.refused('file/close', key=key))
        self.call('file/close', key=key, isDiscarded=True)
        self.assertFalse(workspace.has(key))
        self.assertFalse(os.path.isfile(self.temp()))
        self.assertEqual(self.call('file/list')['fileList'], [])

    def test_a_temp_is_taken_up_when_opened_again(self):
        key = self.call('file/open', path=self.path)['key']
        self.call('check/plan/update', id=key, name='Changed, not saved')
        # the window goes away without saving: the temp stays beside the file
        from dmt.file.file_external import registry_list, _folder_clear, _registry_remove
        entry = registry_list(self.project)[0]
        _folder_clear(self.project, entry)
        _registry_remove(self.project, entry['id'])
        self.assertTrue(os.path.isfile(self.temp()))
        again = self.call('file/open', path=self.path)
        self.assertTrue(again['isRecovered'])
        self.assertTrue(again['isUnsaved'])
        self.assertEqual(self.call('check/plan/get', id=again['key'])['name'], 'Changed, not saved', 'the plan as it was left')
        # a temp made on another version of the file is put aside, never taken up
        self.call('file/close', key=again['key'], isDiscarded=True)
        with open(self.path, encoding='utf-8') as stream:
            text = stream.read()
        with open(self.temp(), 'w', encoding='utf-8') as stream:
            stream.write(text.replace('Legacy against Cloud', 'From another version'))
        third = self.call('file/open', path=self.path)
        self.assertFalse(third['isRecovered'])
        self.assertTrue(os.path.isfile(third['staleTempPath']))

    def test_save_as_follows_the_new_file(self):
        key = self.call('file/open', path=self.path)['key']
        self.call('check/plan/update', id=key, name='Saved elsewhere')
        other = os.path.join(self.out, 'other-plan')
        saved = self.call('file/save', key=key, path=other, container='zip')
        self.assertEqual(saved['path'], os.path.realpath(other + '.zip'))
        self.assertEqual(saved['container'], 'zip')
        self.assertFalse(os.path.isfile(self.temp()), 'the temp of the file it was is gone')
        self.assertEqual(pack_read(self.path)[0]['name'], 'Legacy against Cloud', 'the file it was is left as it was')
        self.call('check/plan/update', id=key, name='Again')
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'other-plan-temp.zip')))

    def test_what_is_made_from_it_lies_in_your_data(self):
        key = self.call('file/open', path=self.path)['key']
        folder = self.project.workspace.record(key)['partition']
        # an item that is no part of the file, written into its folder, goes into your data
        self.project.workspace.put('check-exec', 'made-from-it', {'name': 'run', 'from': {'plan': key}}, partition=folder)
        self.assertEqual(self.project.workspace.record('made-from-it')['partition'], 'real')
        # a scope of the plan is of its file
        scope = self.call('scope/create', holder=key, type='table', name='Of concern')['scope']
        self.assertEqual(self.project.workspace.record(f'{key}.scope.{scope["id"]}')['partition'], folder)
        path = os.path.join(self.out, 'with-scope.yaml')
        self.call('file/save', key=key)
        self.assertTrue(any(one['part'].startswith('.scope.') for one in pack_read(self.path)[0]['itemList']))
        self.assertFalse(os.path.exists(path))

    def test_an_example_never_relates_to_it(self):
        key = self.call('file/open', path=self.path)['key']
        with self.assertRaises(DmtError):
            isolation_check(self.project, 'pool', 'p-example', {'database': key}, 'example/small-1')


class ExternalExampleCase(Base):
    def test_a_file_naming_an_example_is_imported_not_opened(self):
        root = tempfile.mkdtemp(prefix='dmt-test-file-exex-')
        try:
            project = project_init(root, 'test')
            example_add(project, 'small')
            key = next(one['key'] for one in project.workspace.records('check-plan'))
            path = os.path.join(root, 'example-plan.yaml')
            self.call('file/export', root=root, key=key, path=path)
            message = self.refused('file/open', root=root, path=path)
            self.assertIn('import it instead', message)
            self.assertEqual(self.call('file/list', root=root)['fileList'], [])
            self.assertFalse(any(one['partition'].startswith('external/') for one in project.workspace.records()))
        finally:
            from dmt.driver.local import local_store_forget
            for side in ('source', 'target'):
                local_store_forget(os.path.join(root, 'example', 'small-1', 'local-db', side))
            shutil.rmtree(root, ignore_errors=True)


class ExternalDatabaseCase(Base):
    def test_a_database_file_with_its_readings(self):
        root = tempfile.mkdtemp(prefix='dmt-test-file-db-')
        try:
            project = project_init(root, 'test')
            example_add(project, 'small')
            key = next(one['key'] for one in project.workspace.records('database'))
            path = os.path.join(root, 'legacy.zip')
            self.call('file/export', root=root, key=key, path=path)
            fresh = tempfile.mkdtemp(prefix='dmt-test-file-db-fresh-')
            try:
                project_init(fresh, 'fresh')
                opened = self.call('file/open', root=fresh, path=path, tool='migration')
                graph = self.call('project/graph', root=fresh)
                held = [one for one in graph['nodeList'] if one['path'].startswith(f'/database/{opened["key"]}/canvas/')]
                self.assertTrue(held, 'its canvases are in the graph')
                self.assertTrue(all(one.get('isExternal') for one in held))
                folder_list = self.call('data/folder/list', root=fresh)['folderList']
                self.assertTrue(any(one.get('isExternal') for one in folder_list))
                self.call('file/close', root=fresh, key=opened['key'])
                from dmt.core.project import Project
                self.assertNotIn(opened['key'], Project(fresh).workspace.metadata.get('databaseById') or {})
            finally:
                shutil.rmtree(fresh, ignore_errors=True)
        finally:
            from dmt.driver.local import local_store_forget
            for side in ('source', 'target'):
                local_store_forget(os.path.join(root, 'example', 'small-1', 'local-db', side))
            shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
