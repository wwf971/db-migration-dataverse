"""Packs of the tools' resources (doc/dmt_impl_pack.md, doc/dmt_impl_file.md, dmt/pack/, dmt/file/): every kind
written alone as a pack, its entry its resource file in the kind's own container, and read back into another
workspace; several kinds in one pack, in a person's order and under the names given; a resource here never
replaced (one different taken in beside it under a new key, what the others name of it following), never a
secret carried; a scope, held by a database or a plan, written alone and imported into a holder chosen; a
pack opened as External worked on where it is (its temp, Save with its back, Save As, Discard, Close), a file
changed on the disk never written over, a temp taken up when the file is opened again; what is made from an
External resource lying in your data, and an example never relating to one. Locked packs and the files of a
version before packs: tests/test_pack.py."""
from __future__ import annotations

import base64
import os
import shutil
import tempfile
import unittest

from tests.fixture import entry_read, zip_files, zip_write

from dmt.api.registry import ApiContext, api_call
from dmt.core.error import DmtError
from dmt.core.isolation import isolation_check
from dmt.core.project import Project, project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt_example.build import example_add
from dmt.file.file_kind import FILE_KIND, kind_of_path, path_of
from dmt.file.file_import import pack_rank_dropped
from dmt.file.file_pack import pack_build, pack_hash, pack_rekey
from dmt.pack.pack_container import manifest_of
from dmt.util.yaml_text import runner_call


def _runner_works() -> bool:
    return runner_call({'op': 'update', 'text': 'a: 1\n', 'value': {'a': 2}}).get('code') == 0


def _manifest(path: str) -> dict:
    with open(path, 'rb') as stream:
        return manifest_of(stream.read())['manifest']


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

    def pack_write(self, path: str, *ref, root: str = '', **arg) -> dict:
        """the resources named ((kind, key), or (kind, key, name for the pack)) written as one pack to path"""
        entry_list = [{'type': 'resource', 'kind': one[0], 'id': one[1], **({'name': one[2]} if len(one) > 2 else {})} for one in ref]
        return self.call('pack/export', root=root, entryList=entry_list, path=path, **arg)


class RoundTripCase(Base):
    """every kind of a small example as a pack, into another workspace and back"""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-test-file-')
        cls.other = tempfile.mkdtemp(prefix='dmt-test-file-other-')
        cls.out = tempfile.mkdtemp(prefix='dmt-test-file-out-')
        cls.project = project_init(cls.root, 'test')
        project_init(cls.other, 'other')
        example_add(cls.project, 'small')
        # a connection of the example reaches a local database, a folder of its own workspace: one of
        # the Web API is what a pack carries to another workspace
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
            # a report is a resource of its own once read from a pack (doc/dmt_impl_execution.md#a-report-as-a-file):
            # the report of the example's execution with its plan, imported (the execution's own is {exec}.report)
            found = next((one['key'] for one in self.project.workspace.records(kind) if '.' not in one['key']), None)
            if found:
                return found
            exec_kind, api = ('check-exec', 'check/exec/export') if kind == 'check-report' else ('mig-exec', 'mig-exec/export')
            execution = next(one['key'] for one in self.project.workspace.records(exec_kind) if '.' not in one['key'])
            out = self.call(api, id=execution, isPlan=True)
            made = self.call('pack/import', path=self.project.path('export', 'pack', out['exportId'] + '.zip'))
            return made['importedList'][0]['id']
        if kind == 'scope':
            return self.scope_key()
        return next(one['key'] for one in self.project.workspace.records(kind) if '.' not in one['key'])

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

    def plan_databases(self, plan: str) -> dict:
        return {one['id']: one.get('database') for one in self.call('check/plan/get', id=plan)['paramList'] if one.get('type') == 'database'}

    def test_every_kind_as_a_pack(self):
        """each kind written alone as a pack: its entry is its resource file, in the kind's own container (a zip
        when it carries files), holding the resource as it is, its parts and nothing else; said new in a
        workspace that has none of it, taken in there as it was written, and the same when taken in again"""
        root = tempfile.mkdtemp(prefix='dmt-test-file-each-')
        try:
            project_init(root, 'each')
            for kind in FILE_KIND:
                key = self.key_of(kind)
                with self.subTest(kind=kind):
                    path = os.path.join(self.out, f'{kind}.zip')
                    written = self.pack_write(path, (kind, key))
                    self.assertEqual((written['entryCount'], written['integrity']['isLocked']), (1, False))
                    pack, container, name = entry_read(path)
                    expected = 'zip' if pack.get('fileList') else FILE_KIND[kind]['container']
                    self.assertEqual((pack['kind'], container, name), (kind, expected, f'resource/{kind}/{key}.{expected}'))
                    self.assertEqual([one['file'] for one in _manifest(path)['entryList']], [name])
                    self.assertEqual(pack_hash(pack), pack_hash(pack_build(self.project, key)), 'the entry holds the resource as it is')
                    # the parts its kind declares, never another version, an execution, a draft
                    for one in pack['itemList'][1:]:
                        self.assertTrue(one['part'].startswith('.'), one['part'])
                        self.assertNotEqual(one['part'], '.draft')
                    holder = self.call('database/create', root=root, name='Holder')['id'] if FILE_KIND[kind].get('heldUnder') else ''
                    seen = self.call('pack/inspect', root=root, path=path, holder=holder)
                    self.assertEqual(len(seen['entryList']), 1)
                    entry = seen['entryList'][0]
                    self.assertEqual((entry['kind'], entry['key'], entry['itemCount']), (kind, key, len(pack['itemList'])))
                    if holder:
                        # held by another resource: into a holder chosen (test_a_scope_pack_is_imported_into_a_holder_chosen)
                        self.assertEqual((entry['state'], entry['holder']), ('new', holder))
                        made = self.call('pack/import', root=root, path=path, holder=holder)['importedList'][0]
                        self.assertEqual(made['state'], 'added')
                        self.assertEqual(kind_of_path(made['path']), (kind, made['id']))
                        continue
                    # into a workspace that has none of what it names: under its own key, what it names said not found
                    self.assertEqual(entry['state'], 'new')
                    made = self.call('pack/import', root=root, path=path)['importedList'][0]
                    self.assertEqual((made['state'], made['id']), ('added', key))
                    other = Project(root)
                    self.assertEqual(other.workspace.record(key)['partition'], 'real')
                    # as it was written, but for its rank: a copy has no place in this workspace's lists yet
                    self.assertEqual(pack_hash(pack_build(other, key)), pack_hash(pack_rekey(pack_rank_dropped(pack), key)), 'taken in as it was written, unranked')
                    self.assertEqual(kind_of_path(made['path']), (kind, key))
                    again = self.call('pack/import', root=root, path=path)['importedList'][0]
                    self.assertEqual((again['state'], again['id']), ('same', key), 'what is here already is left')
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_several_kinds_in_one_pack(self):
        """one pack of several kinds, in the order a person put them, each under the name given for the pack and in
        its kind's own container; what they name and the pack lacks is said. Taken into another workspace, each is
        there under the name given; a scope comes with the database holding it (the database's own file carries
        it: never twice); a local connection of the example is refused there, said, and the rest taken"""
        plan = self.key_of('check-plan')
        database = self.plan_databases(plan)['source']
        local = self.call('database/get', id=database)['connection']
        scope = self.scope_key()
        scope_held = scope.split('.scope.')[0]
        order = [('check-plan', plan, 'Legacy against Cloud, for review'), ('diagram', self.key_of('diagram')), ('database', scope_held),
                 ('scope', scope), ('connection', 'c-web', 'The cloud'), ('connection', local)]
        scope_name_list = [one['name'] for one in self.call('scope/list', holder=scope_held)['scopeList']]
        path = os.path.join(self.out, 'several.zip')
        written = self.pack_write(path, *order, name='For the review', description='what we look at on 12-18')
        listed = _manifest(path)['entryList']
        self.assertEqual([(one['kind'], one['id']) for one in listed], [(one[0], one[1]) for one in order], 'in the order it was put')
        self.assertEqual((listed[0]['name'], listed[4]['name']), ('Legacy against Cloud, for review', 'The cloud'))
        self.assertEqual({one['file'] for one in listed}, {name for name in zip_files(path) if name != 'pack.yaml'})
        for one in listed:
            self.assertEqual(one['file'], f'resource/{one["kind"]}/{one["id"]}.{FILE_KIND[one["kind"]]["container"]}')
        self.assertEqual(entry_read(path, 'database')[1], 'zip')
        self.assertEqual(entry_read(path, 'check-plan')[0]['name'], 'Legacy against Cloud, for review', 'its resource file says the name given too')
        # the plan names the target database, which the pack lacks: said, the pack written all the same
        target = self.plan_databases(plan)['target']
        self.assertIn(f'resource:database:{target}', [one['id'] for one in written['missingList'] if one['isHere']])
        root = tempfile.mkdtemp(prefix='dmt-test-file-several-')
        try:
            project_init(root, 'several')
            seen = {one['id']: one for one in self.call('pack/inspect', root=root, path=path)['entryList']}
            self.assertEqual(list(seen), [f'resource:{one[0]}:{one[1]}' for one in order], 'said in the order of the pack')
            self.assertIn('its scopes come with it', seen[f'resource:scope:{scope}']['why'])
            made = self.call('pack/import', root=root, path=path)
            by_id = {one['entryId']: one for one in made['importedList']}
            self.assertEqual([one['entryId'] for one in made['importedList']], [f'resource:{one[0]}:{one[1]}' for one in order], 'answered in the order of the pack')
            for kind, key in [('check-plan', plan), ('diagram', self.key_of('diagram')), ('database', scope_held), ('connection', 'c-web')]:
                self.assertEqual((by_id[f'resource:{kind}:{key}']['state'], by_id[f'resource:{kind}:{key}']['id']), ('added', key), kind)
            other = Project(root)
            self.assertEqual(other.workspace.record(plan)['name'], 'Legacy against Cloud, for review')
            self.assertEqual(other.workspace.record('c-web')['name'], 'The cloud')
            # the scope: once, as the database's own file carried it
            self.assertEqual(by_id[f'resource:scope:{scope}']['state'], 'skipped')
            self.assertEqual([one['name'] for one in self.call('scope/list', root=root, holder=scope_held)['scopeList']], scope_name_list)
            # the local connection of the example reaches a folder of the workspace it was written in: refused, said
            self.assertEqual(by_id[f'resource:connection:{local}']['state'], 'skipped')
            self.assertFalse(other.workspace.has(local))
            self.assertTrue(any(one.startswith(f'{self.call("connection/get", id=local)["name"]} (connection) is not taken') for one in made['noteList']), made['noteList'])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_a_scope_pack_is_imported_into_a_holder_chosen(self):
        """a scope is a part of what holds it: written alone as a pack, saying what held it; imported into a
        database or a plan a person chooses (never under the key it had, never opened where it is), else into
        the one that held it when it is here, its items, groups and description as they were, saying where it
        came from"""
        key = self.scope_key()
        database = key.split('.scope.')[0]
        before = self.call('scope/get', holder=database, id=key.split('.scope.')[1])['scope']
        path = os.path.join(self.out, 'members.zip')
        self.pack_write(path, ('scope', key))
        _pack, container, name = entry_read(path)
        self.assertEqual((container, name), ('yaml', f'resource/scope/{key}.yaml'))
        self.assertTrue(zip_files(path)[name].decode('utf-8').startswith('# A scope of db-migration-tool'))
        seen = self.call('pack/inspect', path=path, toolList=['check'])['entryList'][0]
        self.assertEqual((seen['kind'], seen['heldBy']['key'], seen['scope'], seen['holder']), ('scope', database, {'type': 'table', 'itemCount': 3, 'groupCount': 1}, database))
        # the page of a scope exports the scope, never its database
        self.assertEqual(kind_of_path(f'/database/{database}/scope/{key.split(".scope.")[1]}'), ('scope', key))
        self.assertEqual(path_of('scope', key, 'database'), f'/database/{database}/scope/{key.split(".scope.")[1]}')
        # where it goes: what held it, when it is not here, is said and nothing taken; a holder named that holds
        # no scope, the same; never opened as External
        self.assertIn('is not here', self.call('pack/inspect', root=self.other, path=path)['entryList'][0]['why'])
        made = self.call('pack/import', root=self.other, path=path)
        self.assertEqual((made['importedList'][0]['state'], made['count']['added']), ('skipped', 0))
        self.assertIn('a scope is taken into the database or plan holding it', made['noteList'][0])
        made = self.call('pack/import', path=path, holder='c-web')
        self.assertEqual(made['importedList'][0]['state'], 'skipped')
        self.assertIn('c-web is no database', made['noteList'][0])
        self.assertIn('not opened as External', self.refused('file/open', path=path))
        # into a plan of the workspace: a copy of its own, saying where it came from
        plan = self.call('check/plan/create', name='Takes a scope')['id']
        self.assertEqual(self.call('pack/inspect', path=path, holder=plan, toolList=['check'])['entryList'][0]['holder'], plan)
        made = self.call('pack/import', path=path, holder=plan, toolList=['check'])['importedList'][0]
        scope_id = made['id'].split('.scope.')[1]
        self.assertEqual((made['kind'], made['state'], made['id'], made['path']), ('scope', 'added', f'{plan}.scope.{scope_id}', f'/check/plan/{plan}/scope/{scope_id}'))
        got = self.call('scope/get', holder=plan, id=scope_id)['scope']
        self.assertEqual([(one.get('logical'), one.get('name')) for one in got['itemList']], [(one.get('logical'), one.get('name')) for one in before['itemList']])
        self.assertEqual([(one['name'], one['itemCount']) for one in got['groupList']], [('Core', 1)])
        self.assertEqual((got['name'], got['description']), (before['name'], before['description']))
        # where it came from, by name alone: a key of where the pack was written names nothing here (an example's database, from your data)
        self.assertTrue(got['from'].get('file'))
        self.assertEqual({key_said: got['from'].get(key_said) for key_said in ('holderName', 'holderKind', 'holder')},
                         {'holderName': seen['heldBy']['name'], 'holderKind': 'database', 'holder': None})
        self.assertIn(plan, [one['id'] for one in self.call('scope/holder/list', tool='check')['holderList']])
        self.assertNotIn(plan, [one['id'] for one in self.call('scope/holder/list', tool='migration')['holderList']])
        # its bytes, as a browser gives them, into the database it came from (Import a scope… of its page): another
        # scope, of its own name, saying the pack it came from
        with open(path, 'rb') as stream:
            content = base64.b64encode(stream.read()).decode()
        again = self.call('scope/import', holder=database, source={'content': content, 'name': 'members.zip'}, name='Members again')['scope']
        self.assertEqual((again['name'], again['itemCount'], again['from']['file']), ('Members again', 3, 'members.zip'))
        self.assertNotEqual(again['id'], key.split('.scope.')[1])
        # a pack of another kind holds no scope
        other = os.path.join(self.out, 'connection.zip')
        self.pack_write(other, ('connection', 'c-web'))
        self.assertIn('holds no scope', self.refused('scope/import', holder=database, source={'path': other}))

    def test_database_carries_its_active_reading(self):
        key = self.key_of('database')
        path = os.path.join(self.out, 'db-reading.zip')
        self.pack_write(path, ('database', key))
        pack, container, _name = entry_read(path)
        self.assertEqual(container, 'zip', 'a database is a zip by its kind')
        part_set = {one['part'] for one in pack['itemList']}
        self.assertIn('.table-list', part_set)
        self.assertTrue(any(one.startswith('.canvas.') for one in part_set))
        made = self.call('pack/import', root=self.other, path=path)['importedList'][0]
        listed = self.call('database/get', root=self.other, id=made['id'])
        self.assertTrue(listed.get('canvasList'), 'its canvases are said by the database it is imported as')

    def test_import_with_its_key_taken(self):
        """a resource here is never replaced by a pack: one here and different is taken in beside it under a key
        of its own, its paths following, and what the pack's others name of it names the copy; a plan naming
        the example's databases joins that example again"""
        plan = self.key_of('check-plan')
        database = self.plan_databases(plan)['source']
        path = os.path.join(self.out, 'plan-again.zip')
        self.pack_write(path, ('check-plan', plan), ('database', database))
        # both changed here since
        self.call('database/update', id=database, patch={'name': 'Legacy, renamed here'})
        self.call('check/plan/update', id=plan, name='Renamed here')
        seen = {one['kind']: one for one in self.call('pack/inspect', path=path)['entryList']}
        self.assertEqual((seen['check-plan']['state'], seen['database']['state'], seen['database']['nameHere']), ('differs', 'differs', 'Legacy, renamed here'))
        made = {one['kind']: one for one in self.call('pack/import', path=path)['importedList']}
        for kind, key in (('check-plan', plan), ('database', database)):
            self.assertEqual((made[kind]['state'], made[kind]['idBefore']), ('copied', key), kind)
            self.assertNotEqual(made[kind]['id'], key)
        copy_plan, copy_database = made['check-plan']['id'], made['database']['id']
        self.assertEqual(self.plan_databases(copy_plan)['source'], copy_database, 'what it names of the database follows the copy')
        self.assertEqual(self.plan_databases(plan)['source'], database, 'the one here as it was')
        self.assertEqual(self.call('check/plan/get', id=plan)['name'], 'Renamed here')
        # it names the databases of the example only: it joins that example again
        record = self.project.workspace.record(copy_plan)
        self.assertEqual((record['partition'], record['pathList']), ('example/small-1', [f'/check/plan/{copy_plan}']))

    def test_tool_says_what_it_takes(self):
        path = os.path.join(self.out, 'plan.zip')
        self.pack_write(path, ('mig-plan', self.key_of('mig-plan')))
        seen = self.call('pack/inspect', path=path, toolList=['check'])['entryList'][0]
        self.assertIn('Migration check does not take a migration plan', seen['why'])
        made = self.call('pack/import', path=path, toolList=['check'])
        self.assertEqual(made['importedList'][0]['state'], 'skipped')
        self.assertIn('Migration check does not take', made['noteList'][0])
        self.assertIn('Migration check does not take', self.refused('file/open', path=path, tool='check'))


class SecretCase(Base):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-test-file-secret-')
        cls.project = project_init(cls.root, 'test')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_a_connection_pack_holds_a_secret_only_when_exported_with_them(self):
        """the items of a connection never hold a secret, nor where one is read on this machine; a pack exported with
        the secrets of its connections carries them beside its items (doc/dmt_impl_pack.md#the-secrets-of-a-connection)"""
        store = ConnectionStore(self.project)
        store.create({'id': 'c-basic', 'name': 'Basic', 'method': 'webapi', 'url': 'https://org.example.com', 'auth': {'kind': 'basic', 'user': 'someone', 'password': 'env:DMT_TEST_PW'}})
        store.secret_set('c-basic', {'token': 'very-secret-token'})
        for is_locked in (False, True):
            path = os.path.join(self.root, f'connection-{is_locked}.zip')
            self.pack_write(path, ('connection', 'c-basic'), isLocked=is_locked, includeSecret=False)
            # every file of the zip, as it is unpacked
            for name, data in zip_files(path).items():
                self.assertNotIn(b'very-secret-token', data, name)
                self.assertNotIn(b'DMT_TEST_PW', data, f'{name}: where a secret is read on this machine stays here too')
            pack, _container, _name = entry_read(path)
            self.assertNotIn('very-secret-token', repr(pack))
            self.assertEqual(pack['itemList'][0]['data']['auth'].get('user'), 'someone')
            # with them (as a pack is exported unless said): beside the items, never among them
            path = os.path.join(self.root, f'connection-secret-{is_locked}.zip')
            self.pack_write(path, ('connection', 'c-basic'), isLocked=is_locked)
            pack, _container, _name = entry_read(path)
            self.assertEqual(pack['secret'], {'token': 'very-secret-token'})
            self.assertNotIn('very-secret-token', repr(pack['itemList']))
            for name, data in zip_files(path).items():
                self.assertNotIn(b'DMT_TEST_PW', data, f'{name}: where a secret is read on this machine stays here too')


class ExternalCase(Base):
    """a check plan of your data, its pack opened as External"""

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
        self.path = os.path.join(self.out, 'plan.zip')
        self.pack_write(self.path, ('check-plan', self.plan), name='The plan of the review', description='kept in git')
        # a person's own words in the plan's file of the pack
        self.entry = entry_read(self.path)[2]
        self.entry_edit(lambda text: text.replace('kind: check-plan', 'kind: check-plan  # kept in git', 1))
        # the plan of the workspace goes: the pack is opened under its own key
        self.call('check/plan/remove', id=self.plan)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.out, ignore_errors=True)

    def entry_edit(self, change) -> None:
        """the text of the plan's file in the pack changed by hand, the pack written again"""
        file_by = zip_files(self.path)
        file_by[self.entry] = change(file_by[self.entry].decode('utf-8')).encode('utf-8')
        zip_write(self.path, file_by)

    def temp(self) -> str:
        return os.path.join(self.out, 'plan-temp.zip')

    def back(self) -> str:
        return os.path.join(self.out, 'plan-back.zip')

    def test_open_edit_save_discard_close(self):
        opened = self.call('file/open', path=self.path, tool='check')
        key = opened['key']
        self.assertEqual(key, self.plan, 'its own key, free here')
        self.assertTrue(opened['folder'].startswith('external/'))
        self.assertEqual((opened['format'], opened['packName'], opened['isUnsaved'], opened['isReadOnly']), ('pack', 'The plan of the review', False, False))
        self.assertEqual([(one['kind'], one['key']) for one in opened['resourceList']], [('check-plan', key)])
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
        self.assertEqual(entry_read(self.path)[0]['name'], 'Legacy against Cloud')
        # Save: the plan's changes folded in, the file before kept as its back, the temp gone; the pack's name,
        # description and order kept
        saved = self.call('file/save', key=key)
        self.assertFalse(saved['isUnsaved'])
        self.assertFalse(os.path.isfile(self.temp()))
        self.assertTrue(os.path.isfile(self.back()))
        document = entry_read(self.path)[0]['itemList'][0]['data']
        self.assertEqual(document['name'], 'Renamed in the app')
        manifest = _manifest(self.path)
        self.assertEqual((manifest['name'], manifest['description'], [one['file'] for one in manifest['entryList']]), ('The plan of the review', 'kept in git', [self.entry]))
        if _runner_works():
            self.assertIn('# kept in git', zip_files(self.path)[self.entry].decode('utf-8'), 'what a person wrote around the values stays')
        # changed on the disk: never written over unless asked, read again by discard
        self.entry_edit(lambda text: text + '# touched by someone else\n')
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

    def window_gone(self) -> None:
        """the window goes away without saving: the temp stays beside the file"""
        from dmt.file.file_external import registry_list, _folder_clear, _registry_remove
        entry = registry_list(self.project)[0]
        _folder_clear(self.project, entry)
        _registry_remove(self.project, entry['id'])

    def test_a_temp_is_taken_up_when_opened_again(self):
        key = self.call('file/open', path=self.path)['key']
        self.call('check/plan/update', id=key, name='Changed, not saved')
        self.window_gone()
        self.assertTrue(os.path.isfile(self.temp()))
        again = self.call('file/open', path=self.path)
        self.assertTrue(again['isRecovered'])
        self.assertTrue(again['isUnsaved'])
        self.assertEqual(self.call('check/plan/get', id=again['key'])['name'], 'Changed, not saved', 'the plan as it was left')
        # a temp made on another version of the file is put aside, never taken up
        self.call('check/plan/update', id=again['key'], name='Changed on the version before')
        self.window_gone()
        self.entry_edit(lambda text: text + '# another version\n')
        third = self.call('file/open', path=self.path)
        self.assertFalse(third['isRecovered'])
        self.assertTrue(os.path.isfile(third['staleTempPath']))
        self.assertFalse(os.path.isfile(self.temp()))
        self.assertEqual(self.call('check/plan/get', id=third['key'])['name'], 'Legacy against Cloud', 'the plan as the file says')

    def test_save_as_follows_the_new_file(self):
        key = self.call('file/open', path=self.path)['key']
        self.call('check/plan/update', id=key, name='Saved elsewhere')
        other = os.path.join(self.out, 'other-plan')
        saved = self.call('file/save', key=key, path=other)
        self.assertEqual(saved['path'], os.path.realpath(other + '.zip'))
        self.assertEqual((saved['format'], saved['packName']), ('pack', 'The plan of the review'))
        self.assertEqual(entry_read(saved['path'])[0]['name'], 'Saved elsewhere')
        self.assertFalse(os.path.isfile(self.temp()), 'the temp of the file it was is gone')
        self.assertEqual(entry_read(self.path)[0]['name'], 'Legacy against Cloud', 'the file it was is left as it was')
        self.call('check/plan/update', id=key, name='Again')
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'other-plan-temp.zip')))

    def test_what_is_made_from_it_lies_in_your_data(self):
        key = self.call('file/open', path=self.path)['key']
        folder = self.project.workspace.record(key)['partition']
        # an item that is no part of the file, written into its folder, goes into your data
        self.project.workspace.put('check-exec', 'made-from-it', {'name': 'run', 'from': {'plan': key}}, partition=folder)
        self.assertEqual(self.project.workspace.record('made-from-it')['partition'], 'real')
        # a scope of the plan is of its file, and saved into it
        scope = self.call('scope/create', holder=key, type='table', name='Of concern')['scope']
        self.assertEqual(self.project.workspace.record(f'{key}.scope.{scope["id"]}')['partition'], folder)
        self.call('file/save', key=key)
        part_list = [one['part'] for one in entry_read(self.path)[0]['itemList']]
        self.assertIn(f'.scope.{scope["id"]}', part_list)
        self.assertNotIn('made-from-it', repr(entry_read(self.path)[0]))

    def test_an_example_never_relates_to_it(self):
        key = self.call('file/open', path=self.path)['key']
        with self.assertRaises(DmtError):
            isolation_check(self.project, 'pool', 'p-example', {'database': key}, 'example/small-1')


class ExternalExampleCase(Base):
    def test_a_pack_naming_an_example_is_imported_not_opened(self):
        root = tempfile.mkdtemp(prefix='dmt-test-file-exex-')
        try:
            project = project_init(root, 'test')
            example_add(project, 'small')
            key = next(one['key'] for one in project.workspace.records('check-plan'))
            path = os.path.join(root, 'example-plan.zip')
            self.pack_write(path, ('check-plan', key), root=root)
            message = self.refused('file/open', root=root, path=path)
            self.assertIn('import it instead', message)
            self.assertEqual(self.call('file/list', root=root)['fileList'], [])
            self.assertFalse(any(one['partition'].startswith('external/') for one in project.workspace.records()))
            # imported: the same as the plan of the example here, left
            self.assertEqual(self.call('pack/import', root=root, path=path)['importedList'][0]['state'], 'same')
        finally:
            from dmt.driver.local import local_store_forget
            for side in ('source', 'target'):
                local_store_forget(os.path.join(root, 'example', 'small-1', 'local-db', side))
            shutil.rmtree(root, ignore_errors=True)


class ExternalDatabaseCase(Base):
    def test_a_database_pack_with_its_readings(self):
        root = tempfile.mkdtemp(prefix='dmt-test-file-db-')
        try:
            project = project_init(root, 'test')
            example_add(project, 'small')
            key = next(one['key'] for one in project.workspace.records('database'))
            path = os.path.join(root, 'legacy.zip')
            self.pack_write(path, ('database', key), root=root)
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
