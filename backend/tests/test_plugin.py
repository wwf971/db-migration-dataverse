"""The plugin mechanism (doc/dmt_core_plugin.md): plugins declared, hosts holding them, instances each a
folder of its own, what a plugin asks of its host named and tolerated when gone, results kept with their
rows read by page, the plugins in the graph of their host. And a FetchXML query read by the drivers
(doc/dmt_impl_connection.md#fetchxml): the local database, the Web API through its mock."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from tests.backend_http import in_process
from dmt.api.registry import api_call
from dmt.check_input.input_home import input_project
from dmt.core.error import DmtError
from dmt.core.project import project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt.driver.base import DriverError
from dmt.driver.registry import driver_of_database
from dmt_example.migration_small import example_schema_read, local_database_create, seed_rows
from dmt.plugins.plugin_core import HOST_BY_ID, PLUGIN_BY_ID, PluginDeclare, host_declare, host_of_path, plugin_register
from dmt.plugins.plugin_graph import plugin_graph
from dmt.plugins.plugin_instance import INSTANCE_FILE, YamlFolder, instance_create, instance_find, instance_get, instance_list, instance_remove
from dmt.plugins.plugin_resource import database_driver, database_table, resource_list, resource_ref, resource_resolve
from dmt.plugins.plugin_result import CHUNK, JobCancelled, ResultStore, RowSet

TEST_PLUGIN = 'test-notes'
TEST_HOST_MANY = 'test-host-many'
TEST_HOST_ONE = 'test-host-one'


def local_databases_add(project, row_count: int = 20) -> None:
    """the two local databases of the small example, a connection and a database each (legacy, cloud)"""
    row = seed_rows(row_count)
    for db in ('legacy', 'cloud'):
        local_database_create(project.path('local-db', db), example_schema_read(db), row.get(db, {}))
        ConnectionStore(project).create({'id': f'{db}-local', 'method': 'local', 'url': f'./local-db/{db}'})
        DatabaseStore(project).create({'id': db, 'connection': f'{db}-local'})


def local_databases_forget(project) -> None:
    from dmt.driver.local import local_store_forget
    for db in ('legacy', 'cloud'):
        local_store_forget(project.path('local-db', db))


# a plugin and hosts of the test are declared in this process: its calls are answered here, whatever
# DMT_TEST_BACKEND says (tests/backend_http.py)
@in_process
class PluginCase(unittest.TestCase):
    """a temporary workspace, a plugin of the test and two hosts of it: one holding several instances, one a single one"""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='dmt-plugin-test-')
        self.project = project_init(self.root, 'test')
        api_call('api/list', {})  # the plugins of the build are loaded with the apis
        plugin_register(PluginDeclare(TEST_PLUGIN, 'Notes', 'Notes kept in a folder.', need_list=[{'type': 'database', 'what': 'a database'}],
                                      summary=lambda instance: f'{len(YamlFolder(instance, "note", "test/1", "Note").id_list())} notes',
                                      graph=lambda instance, path: ([{'path': f'{path}/note/{one["id"]}', 'parent': path, 'kind': 'plugin.test-notes.note', 'label': one['name'], 'text': ''}
                                                                     for one in YamlFolder(instance, 'note', 'test/1', 'Note').all()], []),
                                      rename=lambda instance, part, name: YamlFolder(instance, 'note', 'test/1', 'Note').update(part[1], {'name': name})))
        host_declare(TEST_HOST_MANY, '/test-many', [TEST_PLUGIN], is_single=False)
        host_declare(TEST_HOST_ONE, '/test-one', [TEST_PLUGIN, 'not-of-this-build'], is_single=True)

    def tearDown(self):
        PLUGIN_BY_ID.pop(TEST_PLUGIN, None)
        HOST_BY_ID.pop(TEST_HOST_MANY, None)
        HOST_BY_ID.pop(TEST_HOST_ONE, None)
        local_databases_forget(self.project)
        shutil.rmtree(self.root, ignore_errors=True)


class TestInstance(PluginCase):
    def test_a_host_of_one_instance_has_it_without_writing(self):
        found = instance_list(self.project, TEST_HOST_ONE)
        # the plugins the host offers that this build has: one instance each, named as the plugin
        self.assertEqual([(one.id, one.plugin_id, one.is_written, one.name) for one in found], [(TEST_PLUGIN, TEST_PLUGIN, False, 'Notes')])
        self.assertFalse(os.path.isdir(self.project.path('plugin')))
        # its folder is made by its first write, and holds everything of it
        notes = YamlFolder(found[0], 'note', 'test/1', 'Note')
        note = notes.create({'text': 'a'})
        self.assertEqual(note['name'], 'Note 1')
        folder = self.project.path('plugin', TEST_HOST_ONE, TEST_PLUGIN)
        self.assertTrue(os.path.isfile(os.path.join(folder, INSTANCE_FILE)))
        self.assertTrue(os.path.isfile(os.path.join(folder, 'note', f'{note["id"]}.yaml')))
        self.assertTrue(instance_get(self.project, TEST_HOST_ONE, TEST_PLUGIN).is_written)
        # one instance of each: another is refused, and the instance of another plugin is not this one's
        with self.assertRaises(DmtError):
            instance_create(self.project, TEST_HOST_ONE, TEST_PLUGIN)
        with self.assertRaises(DmtError):
            instance_get(self.project, TEST_HOST_ONE, TEST_PLUGIN, plugin_id='query')
        self.assertIsNone(instance_find(self.project, TEST_HOST_ONE, 'not-of-this-build'))

    def test_two_instances_of_one_plugin_never_meet(self):
        first = instance_create(self.project, TEST_HOST_MANY, TEST_PLUGIN)
        second = instance_create(self.project, TEST_HOST_MANY, TEST_PLUGIN, 'Second')
        self.assertEqual([(one.id, one.name) for one in instance_list(self.project, TEST_HOST_MANY)], [(f'{TEST_PLUGIN}-1', 'Notes 1'), (f'{TEST_PLUGIN}-2', 'Second')])
        note = YamlFolder(first, 'note', 'test/1', 'Note').create({'text': 'of the first'}, 'Mine')
        self.assertEqual(YamlFolder(second, 'note', 'test/1', 'Note').all(), [])
        self.assertNotEqual(first.dir, second.dir)
        # the host of one instance in the same workspace is another folder again
        self.assertEqual(YamlFolder(instance_get(self.project, TEST_HOST_ONE, TEST_PLUGIN), 'note', 'test/1', 'Note').all(), [])
        # removed: its folder, whole; the other as it was
        YamlFolder(second, 'note', 'test/1', 'Note').create({}, 'Theirs')
        instance_remove(self.project, TEST_HOST_MANY, first.id)
        self.assertFalse(os.path.isdir(first.dir))
        self.assertEqual([one.id for one in instance_list(self.project, TEST_HOST_MANY)], [second.id])
        self.assertEqual([one['name'] for one in YamlFolder(second, 'note', 'test/1', 'Note').all()], ['Theirs'])
        self.assertIsNone(YamlFolder(first, 'note', 'test/1', 'Note').find(note['id']))

    def test_things_of_a_kind_are_files(self):
        notes = YamlFolder(instance_create(self.project, TEST_HOST_MANY, TEST_PLUGIN), 'note', 'test/1', 'Note')
        one = notes.create({'text': 'a'})
        changed = notes.update(one['id'], {'text': 'b', 'id': 'other', 'extra': 1})
        self.assertEqual((changed['id'], changed['text'], changed['timeCreated']), (one['id'], 'b', one['timeCreated']))
        self.assertNotIn('extra', notes.update(one['id'], {'extra': None}))
        copy = notes.duplicate(one['id'])
        self.assertEqual((copy['name'], copy['text']), ('Note 1 (copy)', 'b'))
        # a file written wrongly by hand is said, never lost
        with open(notes.file('broken'), 'w', encoding='utf-8') as stream:
            stream.write('{ not: [yaml')
        self.assertIn('its file is not read', notes.get('broken')['problem'])
        self.assertEqual(len(notes.all()), 3)
        notes.remove(one['id'])
        with self.assertRaises(DmtError):
            notes.get(one['id'])

    def test_the_plugins_in_the_graph_of_their_host(self):
        instance = instance_get(self.project, TEST_HOST_ONE, TEST_PLUGIN)
        note = YamlFolder(instance, 'note', 'test/1', 'Note').create({}, 'First')
        node_list, _ = plugin_graph(self.project, TEST_HOST_ONE)
        by_path = {node['path']: node for node in node_list}
        self.assertEqual((by_path['/test-one/plugin']['kind'], by_path['/test-one/plugin']['parent'], by_path['/test-one/plugin']['text']), ('plugin-list', '/test-one', '1 plugin'))
        self.assertEqual((by_path['/test-one/plugin/test-notes']['kind'], by_path['/test-one/plugin/test-notes']['text'], by_path['/test-one/plugin/test-notes']['plugin']),
                         ('plugin.test-notes', '1 notes', TEST_PLUGIN))
        self.assertEqual(by_path[f'/test-one/plugin/test-notes/note/{note["id"]}']['label'], 'First')
        self.assertEqual(host_of_path(f'/test-one/plugin/test-notes/note/{note["id"]}').id, TEST_HOST_ONE)
        self.assertIsNone(host_of_path('/test-one/plan/x'))
        # renamed by its path, as every resource is
        out = api_call('resource/rename', {'project': self.root, 'path': f'/test-one/plugin/test-notes/note/{note["id"]}', 'name': 'Renamed'})
        self.assertEqual(out['code'], 0, out)
        self.assertEqual(YamlFolder(instance, 'note', 'test/1', 'Note').get(note['id'])['name'], 'Renamed')
        # the plugin of a host of one instance keeps its name
        self.assertNotEqual(api_call('resource/rename', {'project': self.root, 'path': '/test-one/plugin/test-notes', 'name': 'x'})['code'], 0)

    def test_the_apis_of_the_mechanism(self):
        listed = api_call('plugin/list', {'project': self.root, 'host': TEST_HOST_MANY})['data']
        self.assertEqual(([one['id'] for one in listed['pluginList']], listed['instanceList'], listed['host']['isSingle']), ([TEST_PLUGIN], [], False))
        made = api_call('plugin/instance/create', {'project': self.root, 'host': TEST_HOST_MANY, 'plugin': TEST_PLUGIN})['data']
        self.assertEqual((made['id'], made['path']), (f'{TEST_PLUGIN}-1', f'/test-many/plugin/{TEST_PLUGIN}-1'))
        renamed = api_call('plugin/instance/rename', {'project': self.root, 'host': TEST_HOST_MANY, 'instance': made['id'], 'name': 'Field notes'})['data']
        self.assertEqual(renamed['name'], 'Field notes')
        self.assertEqual(api_call('plugin/instance/remove', {'project': self.root, 'host': TEST_HOST_MANY, 'instance': made['id']})['code'], 0)
        self.assertNotEqual(api_call('plugin/list', {'project': self.root, 'host': 'no-such-tool'})['code'], 0)
        # the input tool holds its plugins in its own workspace alone
        self.assertNotEqual(api_call('plugin/list', {'project': self.root, 'host': 'check-input'})['code'], 0)


class TestResource(PluginCase):
    def test_a_reference_is_named_and_tolerated_when_gone(self):
        local_databases_add(self.project)
        self.assertEqual([(one['id'], one['name'], one['isReachable']) for one in resource_list(self.project, 'database')], [('legacy', 'legacy', True), ('cloud', 'cloud', True)])
        ref = resource_ref(self.project, 'database', 'legacy')
        self.assertEqual(ref, {'type': 'database', 'id': 'legacy', 'name': 'legacy'})
        self.assertTrue(resource_resolve(self.project, ref)['isFound'])
        self.assertEqual(database_driver(self.project, ref).who_am_i()['method'], 'local')
        # never read: no table known, and nothing is read by asking
        self.assertIsNone(database_table(self.project, ref, 'new_unit'))
        from dmt.schema.database_object import DatabaseObject
        DatabaseObject(self.project, 'legacy').scan_run('scan-all')
        self.assertEqual(database_table(self.project, ref, 'new_unit')['primaryId'], 'new_unitid')
        # renamed: found by its id, under its name of now
        DatabaseStore(self.project).update('legacy', {'name': 'Old system'})
        self.assertEqual(resource_resolve(self.project, ref)['name'], 'Old system')
        # gone: said, never an error; what needs it is refused in words
        gone = {'type': 'database', 'id': 'nowhere', 'name': 'Test bed'}
        solved = resource_resolve(self.project, gone)
        self.assertEqual((solved['isFound'], solved['name']), (False, 'Test bed'))
        self.assertIn('Test bed is not here any more', solved['why'])
        with self.assertRaisesRegex(DmtError, 'not here any more'):
            database_driver(self.project, gone)
        self.assertEqual(database_table(self.project, gone, 'new_unit'), None)
        self.assertIsNone(resource_resolve(self.project, None))
        out = api_call('plugin/resource/resolve', {'project': self.root, 'host': TEST_HOST_ONE, 'refList': [ref, gone]})['data']
        self.assertEqual([one['isFound'] for one in out['resourceList']], [True, False])


class TestResult(PluginCase):
    def test_rows_are_read_by_page(self):
        folder = os.path.join(self.root, 'rows')
        written = RowSet(folder)
        total = CHUNK * 2 + 7
        for index in range(total):
            written.append({'n': index, 'text': '値'})
            if index == 3:
                written.flush()  # a flush in the middle of a chunk loses and repeats nothing
        written.flush()
        read = RowSet(folder)
        self.assertEqual(read.count_read(), total)
        self.assertEqual([row['n'] for row in read.page(0, 5)], [0, 1, 2, 3, 4])
        self.assertEqual([row['n'] for row in read.page(CHUNK - 2, 5)], list(range(CHUNK - 2, CHUNK + 3)))
        self.assertEqual([row['n'] for row in read.page(total - 3, 50)], [total - 3, total - 2, total - 1])
        self.assertEqual(read.page(total, 10), [])
        self.assertEqual(sum(1 for _ in read.iterate()), total)

    def test_a_run_leaves_a_result_and_a_person_keeps_it(self):
        instance = instance_get(self.project, TEST_HOST_ONE, TEST_PLUGIN)
        results = ResultStore(instance, 'test-result/1')

        def work(job):
            rows = job.row_set('row')
            for index in range(5):
                job.cancel_check()
                rows.append({'n': index})
            job.progress({'text': 'reading', 'done': 5}, is_forced=True)
            return {'rowCount': rows.count}

        first = results.job_start(results.create({'owner': 'q1', 'name': 'Q', 'frozen': {'text': 'as it was'}})['id'], work, is_wait=True)
        self.assertEqual((first['state'], first['rowCount'], first['isKept'], first['frozen']), ('done', 5, False, {'text': 'as it was'}))
        self.assertNotIn('progress', first)
        self.assertEqual([row['n'] for row in results.row_set(first['id'], 'row').page(1, 2)], [1, 2])
        # the next run of the same owner replaces the one nobody kept; one kept stays
        results.keep(first['id'], 'Kept on Monday')
        second = results.job_start(results.create({'owner': 'q1', 'name': 'Q'})['id'], work, is_wait=True)
        third = results.create({'owner': 'q1', 'name': 'Q'})
        self.assertEqual(results.prune('q1', keep_id=third['id']), 1)
        self.assertIsNone(results.find(second['id']))
        self.assertEqual([(one['id'], one['isKept']) for one in results.all() if one['isKept']], [(first['id'], True)])
        self.assertEqual(results.get(first['id'])['name'], 'Kept on Monday')
        # a result running in no process is said interrupted, never running for ever
        self.assertEqual(results.get(third['id'])['state'], 'interrupted')
        # what a run meets is the state of its result, never an exception of the caller
        def failing(job):
            raise ValueError('the database said no')
        failed = results.job_start(results.create({'owner': 'q2'})['id'], failing, is_wait=True)
        self.assertEqual((failed['state'], failed['error']), ('failed', 'the database said no'))

        def stopped(job):
            raise JobCancelled()
        self.assertEqual(results.job_start(results.create({'owner': 'q2'})['id'], stopped, is_wait=True)['state'], 'cancelled')
        results.remove(first['id'])
        self.assertIsNone(results.find(first['id']))


class TestFetchXml(unittest.TestCase):
    """a FetchXML query answered by the local database, and by the Web API through its mock"""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-fetch-test-')
        cls.project = project_init(cls.root, 'test')
        local_databases_add(cls.project, 30)
        cls.driver = driver_of_database(cls.project, 'legacy')

    @classmethod
    def tearDownClass(cls):
        local_databases_forget(cls.project)
        shutil.rmtree(cls.root, ignore_errors=True)

    def rows(self, xml: str, page: int = 1, size: int = 5000) -> dict:
        return self.driver.fetch_page(xml, page, size)

    def test_attributes_filters_and_order(self):
        found = self.rows('<fetch><entity name="new_unit"><attribute name="new_number"/><attribute name="new_layout"/><attribute name="new_propertyid"/>'
                          '<filter><condition attribute="new_layout" operator="eq" value="1"/><condition attribute="new_number" operator="like" value="1%"/></filter>'
                          '<order attribute="new_number" descending="true"/></entity></fetch>')
        number_list = [row['value']['new_number'] for row in found['rowList']]
        self.assertTrue(number_list and all(one.startswith('1') for one in number_list))
        self.assertEqual(number_list, sorted(number_list, reverse=True))
        first = found['rowList'][0]
        # the id of the row is always answered; what is shown of a value: the label of an option, the name of what a lookup refers to
        self.assertIn('new_unitid', first['value'])
        self.assertEqual(first['text']['new_layout'], '1K')
        self.assertTrue(first['text']['new_propertyid'].startswith('物件'))
        either = self.rows('<fetch><entity name="new_unit"><attribute name="new_layout"/><filter type="or"><condition attribute="new_layout" operator="eq" value="2"/>'
                           '<filter type="and"><condition attribute="new_layout" operator="in"><value>3</value><value>9</value></condition><condition attribute="new_number" operator="not-null"/></filter></filter></entity></fetch>')
        self.assertEqual({row['value']['new_layout'] for row in either['rowList']}, {2, 3})

    def test_links_aggregates_and_pages(self):
        linked = self.rows('<fetch><entity name="new_unit"><attribute name="new_number"/><link-entity name="new_property" from="new_propertyid" to="new_propertyid" alias="p">'
                           '<attribute name="new_name"/><attribute name="new_name" alias="property"/></link-entity></entity></fetch>')
        self.assertTrue(all(row['value']['p.new_name'] == row['value']['property'] for row in linked['rowList']))
        total = len(linked['rowList'])
        counted = self.rows('<fetch aggregate="true"><entity name="new_unit"><attribute name="new_layout" groupby="true" alias="layout"/><attribute name="new_unitid" aggregate="count" alias="n"/>'
                            '<order alias="n" descending="true"/></entity></fetch>')
        self.assertEqual(sum(row['value']['n'] for row in counted['rowList']), total)
        self.assertEqual([row['value']['n'] for row in counted['rowList']], sorted((row['value']['n'] for row in counted['rowList']), reverse=True))
        self.assertEqual({row['text']['layout'] for row in counted['rowList']}, {'1K', '1LDK', '2LDK'})
        # a page at a time, saying whether more follow; a query with top answers its rows at once
        plain = '<fetch><entity name="new_unit"><attribute name="new_number"/><order attribute="new_number"/></entity></fetch>'
        seen, page = [], 1
        while True:
            found = self.rows(plain, page, 7)
            seen.extend(row['value']['new_number'] for row in found['rowList'])
            if not found['isMore']:
                break
            page += 1
        self.assertEqual((len(seen), seen), (total, sorted(seen)))
        self.assertEqual((len(self.rows(plain.replace('<fetch>', '<fetch top="3">'), 2, 7)['rowList']), self.rows(plain.replace('<fetch>', '<fetch top="3">'))['isMore']), (3, False))
        # a link that only keeps rows answers no column of its table
        kept = self.rows('<fetch><entity name="new_property"><attribute name="new_name"/><link-entity name="new_unit" from="new_propertyid" to="new_propertyid" link-type="any">'
                         '<filter><condition attribute="new_layout" operator="eq" value="3"/></filter></link-entity></entity></fetch>')
        self.assertTrue(kept['rowList'] and all(set(row['value']) == {'new_propertyid', 'new_name'} for row in kept['rowList']))

    def test_what_it_has_no_rule_for_is_refused_in_words(self):
        for xml, said in (('<fetch><entity name="new_unit"><attribute name="nothing"/></entity></fetch>', "doesn't contain attribute"),
                          ('<fetch><entity name="new_unit"><filter><condition attribute="new_number" operator="under" value="1"/></filter></entity></fetch>', 'no rule for the operator under'),
                          ('<fetch><entity name="no_such_table"/></fetch>', 'no_such_table'), ('<fetch><entity', 'not well formed'), ('<select/>', 'starts with <fetch>')):
            with self.assertRaisesRegex(DriverError, said):
                self.rows(xml)

    def test_the_web_api_answers_the_same_rows(self):
        from dmt.driver.local import local_store_open
        from dmt.driver.webapi import WebApiDriver
        from dmt.local.mock_webapi import MockServer
        server = MockServer(local_store_open(self.project.path('local-db', 'legacy'))).start()
        try:
            web = WebApiDriver({'id': 'mock', 'url': server.url, 'auth': {'kind': 'none'}, 'option': {}}, lambda key: None)
            xml = ('<fetch><entity name="new_unit"><attribute name="new_number"/><attribute name="new_layout"/><attribute name="new_propertyid"/>'
                   '<link-entity name="new_property" from="new_propertyid" to="new_propertyid" alias="p"><attribute name="new_name"/></link-entity><order attribute="new_number"/></entity></fetch>')
            local_rows, web_rows, page, cookie = self.rows(xml)['rowList'], [], 1, None
            while True:
                found = web.fetch_page(xml, page, 11, cookie)
                web_rows.extend(found['rowList'])
                if not found['isMore']:
                    break
                # the cookie of a page is given back as it was answered
                self.assertEqual(found['cookie'], f'<cookie page="{page}" />')
                page, cookie = page + 1, found['cookie']
            self.assertEqual(web_rows, local_rows)
            self.assertEqual(web_rows[0]['text']['new_layout'], local_rows[0]['text']['new_layout'])
            with self.assertRaisesRegex(DriverError, "doesn't contain attribute"):
                web.fetch_page('<fetch><entity name="new_unit"><attribute name="nothing"/></entity></fetch>')
        finally:
            server.stop()


class TestInputHost(unittest.TestCase):
    def test_migration_check_input_holds_one_of_each_plugin(self):
        base = tempfile.mkdtemp(prefix='dmt-plugin-input-test-')
        kept = {key: os.environ.get(key) for key in ('DMT_DATA_DIR', 'DMT_INPUT_DATA_DIR')}
        os.environ['DMT_DATA_DIR'] = os.path.join(base, 'data')
        os.environ.pop('DMT_INPUT_DATA_DIR', None)
        try:
            project = input_project()
            listed = api_call('plugin/list', {'project': project.root, 'host': 'check-input'})
            self.assertEqual(listed['code'], 0, listed)
            self.assertEqual(([one['id'] for one in listed['data']['pluginList']], [(one['id'], one['isWritten']) for one in listed['data']['instanceList']], listed['data']['host']['isSingle']),
                             (['query', 'table-compare'], [('query', False), ('table-compare', False)], True))
            graph = api_call('check-input/graph', {'project': project.root})['data']
            by_path = {node['path']: node for node in graph['nodeList']}
            self.assertEqual((by_path['/check-input/plugin']['label'], by_path['/check-input/plugin']['parent']), ('Plugins', '/check-input'))
            self.assertEqual((by_path['/check-input/plugin/query']['kind'], by_path['/check-input/plugin/table-compare']['kind']), ('plugin.query', 'plugin.table-compare'))
            # reading them wrote nothing
            self.assertFalse(os.path.isdir(project.path('plugin')))
        finally:
            for key, value in kept.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            shutil.rmtree(base, ignore_errors=True)


class TestCheckHost(unittest.TestCase):
    def test_the_migration_check_holds_one_of_each_plugin_of_its_own(self):
        """the tool Migration check holds Query and Table comparison too (dmt/check/check_plugin.py), in the workspace of
        the tools, apart from those of Migration check input; the input workspace is refused it"""
        base = tempfile.mkdtemp(prefix='dmt-plugin-check-test-')
        kept = {key: os.environ.get(key) for key in ('DMT_DATA_DIR', 'DMT_INPUT_DATA_DIR')}
        os.environ['DMT_DATA_DIR'] = os.path.join(base, 'data')
        os.environ.pop('DMT_INPUT_DATA_DIR', None)
        try:
            project = project_init(os.path.join(base, 'ws'), 'plugins of the check')
            listed = api_call('plugin/list', {'project': project.root, 'host': 'check'})
            self.assertEqual(listed['code'], 0, listed)
            self.assertEqual(([one['id'] for one in listed['data']['pluginList']], [one['id'] for one in listed['data']['instanceList']], listed['data']['host']['pluginRoot']),
                             (['query', 'table-compare'], ['query', 'table-compare'], '/check/plugin'))
            graph = api_call('check/graph', {'project': project.root})['data']
            by_path = {node['path']: node for node in graph['nodeList']}
            self.assertEqual((by_path['/check/plugin']['label'], by_path['/check/plugin']['parent']), ('Plugins', '/check'))
            self.assertEqual((by_path['/check/plugin/query']['kind'], by_path['/check/plugin/table-compare']['kind']), ('plugin.query', 'plugin.table-compare'))
            # the plugins of the framework under the same node, once
            self.assertEqual(sum(1 for node in graph['nodeList'] if node['path'] == '/check/plugin'), 1)
            # the input workspace holds its own, never these
            self.assertNotEqual(api_call('plugin/list', {'project': input_project().root, 'host': 'check'})['code'], 0)
        finally:
            for key, value in kept.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            shutil.rmtree(base, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
