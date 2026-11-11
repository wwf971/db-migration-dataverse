"""What is read from a database (name lists, scans, canvases), API systems, renaming, the resources as a graph, the data folder."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.plan.derive import plan_derive
from dmt.plan.store import plan_save


def call(project, api_name, **param):
    answer = api_call(api_name, param, ApiContext(project.root))
    if answer['code'] != 0:
        raise AssertionError(f"{api_name}: {answer['message']}")
    return answer['data']


class TestCanvas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = ExampleProject(row_count=10)
        cls.project = cls.example.project

    @classmethod
    def tearDownClass(cls):
        cls.example.close()

    def test_canvas_draws_tables_and_what_they_look_up_outside(self):
        canvas = call(self.project, 'canvas/create', database='legacy', name='Members 会員', tableList=['new_memberbasic'])
        # its id is the tool's, saying nothing of its name
        cid = canvas['id']
        self.assertRegex(cid, r'^[0-9a-z]{8,}$')
        data = call(self.project, 'canvas/get', database='legacy', id=cid)
        self.assertEqual(data['canvas']['origin'], 'user')
        self.assertEqual([one['logical'] for one in data['tableList']], ['new_memberbasic'])
        self.assertTrue(data['tableList'][0]['isInSchema'])
        self.assertTrue(data['tableList'][0]['timeRead'])
        table = next(item for item in data['itemList'] if item['kind'] == 'schema-table')['data']
        external = {column['lookupTable']: column.get('lookupTableName') for column in table['columnList'] if column.get('lookupTable')}
        self.assertIn('new_propertymaster', external)
        self.assertEqual(sorted(one['logical'] for one in data['externalList']), sorted(external))
        self.assertTrue(all(external.values()))
        # a table added is read from the database now: the lookup to it is a lookup inside the canvas
        data = call(self.project, 'canvas/table/add', database='legacy', id=cid, tableList=['new_propertymaster'])
        table = next(item for item in data['itemList'] if item['data']['logical'] == 'new_memberbasic')['data']
        self.assertTrue(any(column.get('lookup') == 'canvas.legacy.table.new_propertymaster' for column in table['columnList']))
        self.assertNotIn('new_propertymaster', [one['logical'] for one in data['externalList']])
        # a table the database does not have (any more) is refused, whatever a list of names says
        self.assertEqual(api_call('canvas/table/add', {'database': 'legacy', 'id': cid, 'tableList': ['nothing']}, ApiContext(self.project.root))['code'], -2)
        # how it is drawn is saved with it, and a table taken off the drawing leaves the canvas
        diagram = {'nodes': [{'id': 'table:legacy:new_memberbasic', 'position': {'x': 10, 'y': 20}}], 'connections': []}
        data = call(self.project, 'canvas/save', database='legacy', id=cid, diagram=diagram, tableList=['new_memberbasic'])
        self.assertEqual(data['diagram'], diagram)
        self.assertEqual([one['logical'] for one in data['tableList']], ['new_memberbasic'])
        self.assertGreaterEqual(len(data['versionList']), 3)
        call(self.project, 'canvas/table/add', database='legacy', id=cid, tableList=['new_propertymaster'])
        # a copy is a canvas of its own; taking a table off one leaves the other
        copy = call(self.project, 'canvas/duplicate', database='legacy', id=cid)
        self.assertNotEqual(copy['id'], cid)
        call(self.project, 'canvas/table/remove', database='legacy', id=copy['id'], tableList=['new_memberbasic'])
        self.assertEqual(len(call(self.project, 'canvas/get', database='legacy', id=cid)['tableList']), 2)
        call(self.project, 'canvas/remove', database='legacy', id=copy['id'])
        self.assertEqual([one['id'] for one in call(self.project, 'canvas/list', database='legacy')['canvasList'] if one['origin'] == 'user'], [cid])

    def test_scans_make_name_lists_and_canvases_with_versions(self):
        action_by = {one['id']: one for one in call(self.project, 'database/action/list', id='cloud')['actionList']}
        self.assertEqual(sorted(action_by), ['scan-all', 'scan-choice-list', 'scan-custom', 'scan-intersect', 'scan-migration', 'scan-system', 'scan-table-list'])
        self.assertTrue(all(one['label'].startswith('Scan: ') for one in action_by.values()))
        # the fixture ran scan-all: its canvas, and the names every scan of tables lists on its way
        self.assertEqual(action_by['scan-all']['product']['kind'], 'canvas')
        self.assertIsNotNone(action_by['scan-table-list']['product'])
        self.assertIsNone(action_by['scan-intersect']['product'])
        listed = call(self.project, 'database/table/list', id='cloud')
        self.assertTrue(listed['time'].endswith(('+09:00', 'Z')) or '+' in listed['time'] or '-' in listed['time'][10:])
        self.assertTrue(all(one['timeRead'] for one in listed['tableList']))
        # a second listing is a second version, and says what changed (nothing)
        out = call(self.project, 'database/action/run', id='cloud', action='scan-table-list')
        self.assertEqual(out['nameList']['change'], {'added': [], 'removed': []})
        self.assertEqual(call(self.project, 'database/table/list', id='cloud')['versionCount'], listed['versionCount'] + 1)
        # a scan of some tables makes its own canvas, read-only
        out = call(self.project, 'database/action/run', id='cloud', action='scan-intersect')
        canvas = call(self.project, 'canvas/get', database='cloud', id=out['canvas']['id'])
        self.assertEqual(canvas['canvas']['origin'], 'action')
        self.assertTrue(canvas['tableList'])
        self.assertNotEqual(api_call('canvas/table/remove', {'database': 'cloud', 'id': out['canvas']['id'], 'tableList': [canvas['tableList'][0]['logical']]},
                                     ApiContext(self.project.root))['code'], 0)
        # run again: the same canvas, a new version, with what changed since
        again = call(self.project, 'database/action/run', id='cloud', action='scan-intersect')
        self.assertEqual(again['canvas']['id'], out['canvas']['id'])
        canvas = call(self.project, 'canvas/get', database='cloud', id=out['canvas']['id'])
        self.assertEqual(len(canvas['versionList']), 2)
        self.assertEqual(canvas['changeList'][0]['count'], 0)
        # the option sets: the global ones listed, every one a card of its own on a canvas
        call(self.project, 'database/action/run', id='cloud', action='scan-choice-list')
        choice_list = call(self.project, 'database/choice/list', id='cloud')['choiceList']
        self.assertTrue(choice_list and all('optionCount' in one for one in choice_list))
        detail = call(self.project, 'database/choice/get', id='cloud', name=choice_list[0]['name'])
        self.assertTrue(detail['choice']['optionList'])

    def test_versions_of_a_data_item_are_listed_removed_and_made_the_head(self):
        call(self.project, 'database/action/run', id='legacy', action='scan-table-list')
        call(self.project, 'database/action/run', id='legacy', action='scan-table-list')
        version_list = call(self.project, 'database/item/version/list', id='legacy', key='table-list')['versionList']
        self.assertGreaterEqual(len(version_list), 3)
        self.assertEqual([one['isHead'] for one in version_list][:2], [True, False])
        head, older, oldest = version_list[0], version_list[1], version_list[-1]
        bad = ApiContext(self.project.root)
        # the head is never removed; an older one is, and what was made from it names what it was made from
        self.assertNotEqual(api_call('database/item/version/remove', {'id': 'legacy', 'key': 'table-list', 'version': head['versionId']}, bad)['code'], 0)
        left = call(self.project, 'database/item/version/remove', id='legacy', key='table-list', version=older['versionId'])['versionList']
        self.assertEqual(len(left), len(version_list) - 1)
        self.assertNotIn(older['versionId'], [one['versionId'] for one in left])
        # the head moved to the oldest: the list read from now on is that one, and the entry says so
        left = call(self.project, 'database/item/head/set', id='legacy', key='table-list', version=oldest['versionId'])['versionList']
        self.assertEqual([one['versionId'] for one in left if one['isHead']], [oldest['versionId']])
        self.assertEqual(call(self.project, 'database/table/list', id='legacy')['versionCount'], len(left))
        self.assertNotEqual(api_call('database/item/head/set', {'id': 'legacy', 'key': 'table-list', 'version': 'nothing'}, bad)['code'], 0)
        self.assertNotEqual(api_call('database/item/version/list', {'id': 'legacy', 'key': 'canvas.nothing'}, bad)['code'], 0)

    def test_a_canvas_read_again_keeps_what_changed(self):
        from dmt.driver.local import local_store_open
        cid = call(self.project, 'canvas/create', database='cloud', name='drift', tableList=['new_member'])['id']
        store = local_store_open(self.project.path('local-db', 'cloud'))
        table = next(one for one in store.schema['tableList'] if one['logical'] == 'new_member')
        column = next(one for one in table['columnList'] if one.get('type') == 'String')
        old = (column.get('name'), column.get('maxLength'))
        column['name'], column['maxLength'] = 'Renamed', 999
        try:
            data = call(self.project, 'canvas/refresh', database='cloud', id=cid)
        finally:
            column['name'], column['maxLength'] = old
        change = data['changeList'][0]
        self.assertEqual(change['count'], 1)
        self.assertEqual(change['columnChange'][0]['column'], column['logical'])
        self.assertEqual(change['columnChange'][0]['diff']['maxLength'][1], 999)
        self.assertEqual(change['columnChange'][0]['diff']['name'][1], 'Renamed')

    def test_the_object_of_a_database_is_a_frontend_object(self):
        from dmt.schema.frontend_object import FrontendObject
        database = call(self.project, 'database/get', id='legacy')
        obj = FrontendObject(self.project.doc_dir, database['object'])
        self.assertEqual(obj.type_id, 'db-migration.database')
        kind_set = {record['kind'] for record in obj.asset_list}
        self.assertTrue({'table-list', 'canvas'} <= kind_set)
        # every asset declares its object and lies in its partition, recorded in the list of that partition
        for record in obj.asset_list:
            self.assertEqual(record['partition'], 'main')
            self.assertEqual(obj.asset_head(record['itemId'])['status'], 'found')
        # a new name renames it, and its folder follows
        call(self.project, 'resource/rename', path='/database/legacy', name='Legacy system')
        database = call(self.project, 'database/get', id='legacy')
        self.assertEqual(database['name'], 'Legacy system')
        renamed = FrontendObject(self.project.doc_dir, database['object'])
        self.assertEqual(renamed.name, 'Legacy system')
        self.assertTrue(renamed.dir.endswith('--Legacy system'))
        self.assertEqual(len(renamed.asset_list), len(obj.asset_list))
        call(self.project, 'resource/rename', path='/database/legacy', name='legacy')

    def test_every_resource_is_renamed_by_its_path(self):
        plan = plan_save(self.project, plan_derive(self.project, 'legacy', 'cloud', name='p'))
        cid = call(self.project, 'canvas/create', database='legacy', name='c')['id']
        for path, kind in ((f'/plan/{plan["id"]}', 'plan'), ('/connection/legacy-local', 'connection'), (f'/database/legacy/canvas/{cid}', 'canvas')):
            call(self.project, 'resource/rename', path=path, name=f'renamed {kind}')
            node = next(one for one in call(self.project, 'project/graph')['nodeList'] if one['path'] == path)
            self.assertEqual(node['label'], f'renamed {kind}')
        self.assertNotEqual(api_call('resource/rename', {'path': '/api/webapi', 'name': 'x'}, ApiContext(self.project.root))['code'], 0)
        self.assertNotEqual(api_call('resource/rename', {'path': '/connection/legacy-local', 'name': ' '}, ApiContext(self.project.root))['code'], 0)
        call(self.project, 'canvas/remove', database='legacy', id=cid)

    def test_a_database_keeps_its_api_system(self):
        database = call(self.project, 'database/get', id='legacy')
        self.assertEqual(database['api'], 'local')
        api_by = {one['id']: one for one in call(self.project, 'api/system/list')['apiList']}
        self.assertTrue(api_by['webapi']['isAvailable'] and api_by['local']['isAvailable'])
        self.assertFalse(api_by['sdk-dotnet']['isAvailable'])
        # it cannot be changed, and a connection of another method does not reach it
        self.assertNotEqual(api_call('database/update', {'id': 'legacy', 'patch': {'api': 'webapi'}}, ApiContext(self.project.root))['code'], 0)
        call(self.project, 'connection/create', id='other', method='webapi', url='http://127.0.0.1:1')
        self.assertNotEqual(api_call('database/connection/add', {'id': 'legacy', 'connectionList': ['other']}, ApiContext(self.project.root))['code'], 0)
        self.assertNotEqual(api_call('database/create', {'name': 'x', 'api': 'sdk-dotnet'}, ApiContext(self.project.root))['code'], 0)
        made = call(self.project, 'database/create', name='web', api='webapi', connection='other')
        self.assertEqual(made['api'], 'webapi')
        call(self.project, 'database/remove', id=made['id'])
        call(self.project, 'connection/remove', id='other')

    def test_a_plan_freezes_the_table_names_of_its_databases(self):
        plan = plan_derive(self.project, 'legacy', 'cloud', name='p')
        for side in ('source', 'target'):
            read = plan[side]['schemaRead']
            self.assertTrue(read['time'] and read['hash'])
            self.assertTrue(read['tableNameList']['itemList'])
            self.assertEqual(set(read['tableNameList']['itemList'][0]), {'logical', 'name'})

    def test_graph_names_every_resource_by_its_path(self):
        plan = plan_save(self.project, plan_derive(self.project, 'legacy', 'cloud', name='p'))
        side = call(self.project, 'canvas/create', database='cloud', name='target side')['id']
        graph = call(self.project, 'project/graph')
        by_path = {node['path']: node for node in graph['nodeList']}
        for path in ('/', '/database/legacy', '/connection/legacy-local', '/schema', f'/plan/{plan["id"]}', f'/database/cloud/canvas/{side}', '/api', '/api/local'):
            self.assertIn(path, by_path)
        self.assertEqual(by_path['/database/legacy']['parent'], '/database')
        self.assertEqual(by_path['/database']['parent'], '/')
        self.assertEqual(by_path['/pool']['parent'], '/connection')
        # a canvas is held by its database; an API system is built in
        self.assertEqual(by_path[f'/database/cloud/canvas/{side}']['parent'], '/database/cloud')
        self.assertTrue(by_path['/api/local']['isBuiltIn'])
        edge_set = {(edge['source'], edge['target'], edge['label']) for edge in graph['edgeList']}
        self.assertIn(('/database/legacy', '/connection/legacy-local', 'reached through'), edge_set)
        self.assertIn(('/database/legacy', '/api/local', 'speaks'), edge_set)
        self.assertIn((f'/plan/{plan["id"]}', '/database/cloud', 'target'), edge_set)
        # an execution owns its plan, frozen; the plan it was made from is where it came from
        from dmt.execution.execution import execution_create
        execution = execution_create(self.project, plan['id'])
        graph = call(self.project, 'project/graph')
        owned = next(node for node in graph['nodeList'] if node['path'] == f'/execution/{execution["id"]}/plan')
        self.assertEqual(owned['parent'], f'/execution/{execution["id"]}')
        self.assertIn((f'/execution/{execution["id"]}', f'/plan/{plan["id"]}', 'made from'), {(e['source'], e['target'], e['label']) for e in graph['edgeList']})


class TestHome(unittest.TestCase):
    def test_projects_without_a_folder_go_to_the_data_folder(self):
        home = tempfile.mkdtemp(prefix='dmt-home-')
        old = os.environ.get('DMT_DATA_DIR')
        os.environ['DMT_DATA_DIR'] = home
        try:
            made = api_call('project/init', {'name': 'Legacy → Cloud', 'isDocPage': False})
            self.assertEqual(made['code'], 0, made['message'])
            root = made['data']['project']['root']
            self.assertEqual(root, os.path.join(os.path.realpath(home) if root.startswith(os.path.realpath(home)) else home, 'project', 'legacy-cloud'))
            self.assertNotEqual(api_call('project/init', {'name': 'Legacy → Cloud', 'isDocPage': False})['code'], 0)
            data = api_call('home/get')['data']
            self.assertEqual([one['root'] for one in data['projectList']], [root])
            self.assertTrue(data['projectList'][0]['isInDataDir'])
            self.assertEqual(api_call('home/workspace')['data']['root'], root)
            # forgotten, it is still found: it stands in the data folder
            api_call('project/forget', {'dir': root})
            data = api_call('home/get')['data']
            self.assertEqual([(one['root'], one['timeOpened']) for one in data['projectList']], [(root, None)])
            # nothing there: a workspace is made, so the app never starts by asking for one
            shutil.rmtree(os.path.join(home, 'project'))
            made = api_call('home/workspace')
            self.assertEqual(made['code'], 0, made['message'])
            self.assertEqual(os.path.basename(made['data']['root']), 'workspace')
            self.assertEqual(api_call('home/workspace')['data']['root'], made['data']['root'])
        finally:
            if old is None:
                del os.environ['DMT_DATA_DIR']
            else:
                os.environ['DMT_DATA_DIR'] = old
            shutil.rmtree(home, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
