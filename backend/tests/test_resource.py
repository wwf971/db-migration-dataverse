"""What is read from a database (name lists, scans, canvases), the workspace object and its partitions, API systems, renaming,
the resources as a graph, the layout before adopted, the config, diagrams, the data folder."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from tests.backend_http import in_process
from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.mig.mig_exec import exec_create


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
        cls.pid = cls.example.plan_make()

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
        self.assertTrue(data['tableList'][0]['isInPlan'])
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

    def test_canvas_draws_the_columns_of_an_intersect_table_as_lookups_of_the_tables_it_joins(self):
        cid = call(self.project, 'canvas/create', database='legacy', name='N:N', tableList=['new_systemuser_new_area'])['id']
        try:
            data = call(self.project, 'canvas/get', database='legacy', id=cid)
            column_by = {column['logical']: column for column in data['itemList'][0]['data']['columnList']}
            self.assertEqual((column_by['systemuserid']['key'], column_by['systemuserid']['lookupTable']), ('FK', 'systemuser'))
            self.assertEqual((column_by['new_areaid']['key'], column_by['new_areaid']['lookupTable']), ('FK', 'new_area'))
            # one end of an N:N relationship, told apart from a lookup; the table says its kind
            self.assertTrue(column_by['new_areaid']['isManyToMany'] and column_by['systemuserid']['isManyToMany'])
            self.assertTrue(data['itemList'][0]['data']['isIntersect'])
            self.assertEqual(column_by['new_areaid']['type'], 'Unique identifier')
            self.assertTrue(column_by['new_areaid']['lookupTableName'])
            self.assertEqual(sorted(one['logical'] for one in data['externalList']), ['new_area', 'systemuser'])
            # a joined table on the canvas: a lookup inside it
            data = call(self.project, 'canvas/table/add', database='legacy', id=cid, tableList=['new_area'])
            table = next(item for item in data['itemList'] if item['data']['logical'] == 'new_systemuser_new_area')['data']
            self.assertEqual(next(column for column in table['columnList'] if column['logical'] == 'new_areaid').get('lookup'), 'canvas.legacy.table.new_area')
        finally:
            call(self.project, 'canvas/remove', database='legacy', id=cid)

    def test_a_scan_of_option_sets_makes_a_canvas_of_them_read_again_as_it_was_read(self):
        action_of = lambda: {one['id']: one for one in call(self.project, 'database/action/list', id='legacy')['actionList']}['scan-choice-list']
        # local ones too, with the columns using each: every one a card, with where it is used
        out = call(self.project, 'database/action/run', id='legacy', action='scan-choice-list', param={'scope': 'all', 'columns': True})
        cid = out['canvas']['id']
        self.assertEqual(action_of()['canvas']['id'], cid)
        data = call(self.project, 'canvas/get', database='legacy', id=cid)
        choice_list = [item for item in data['itemList'] if item['kind'] == 'schema-choice']
        self.assertEqual(data['tableList'], [])
        self.assertEqual(len(choice_list), out['count'])
        self.assertTrue(any(item['data'].get('isGlobal') is False for item in choice_list))
        self.assertTrue(all(item['data'].get('usageList') for item in choice_list))
        # read again: with the parameters it was read with, a new version of the list and of the canvas
        call(self.project, 'canvas/refresh', database='legacy', id=cid)
        self.assertTrue(call(self.project, 'database/item/version/list', id='legacy', key='choice-list')['versionList'][0]['note'].endswith('-all-cols'))
        self.assertGreaterEqual(len(call(self.project, 'canvas/get', database='legacy', id=cid)['versionList']), 2)
        # a list scanned before a scan made a canvas of it: the canvas is made when its database is opened, nothing read
        call(self.project, 'canvas/remove', database='legacy', id=cid)
        self.assertNotIn('canvas', action_of())
        call(self.project, 'database/get', id='legacy')
        made = action_of()['canvas']
        self.assertNotEqual(made['id'], cid)
        self.assertEqual(made['time'], call(self.project, 'database/get', id='legacy')['choiceList']['time'])
        self.assertEqual(len([item for item in call(self.project, 'canvas/get', database='legacy', id=made['id'])['itemList'] if item['kind'] == 'schema-choice']), out['count'])
        call(self.project, 'database/get', id='legacy')
        self.assertEqual(action_of()['canvas']['id'], made['id'], 'made once')

    def test_scans_make_name_lists_and_canvases_with_versions(self):
        action_by = {one['id']: one for one in call(self.project, 'database/action/list', id='cloud')['actionList']}
        self.assertEqual(sorted(action_by), ['scan-all', 'scan-choice-list', 'scan-custom', 'scan-intersect', 'scan-plan', 'scan-system', 'scan-table-list'])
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

    # the local database is changed in this process's memory (tests/backend_http.py)
    @in_process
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

    def test_what_is_read_lies_in_the_workspace_object_in_the_partition_of_its_database(self):
        from dmt.schema.frontend_object import FrontendObject
        ref = self.project.describe()['workspaceObject']
        obj = FrontendObject(self.project.doc_dir, ref)
        self.assertEqual(obj.type_id, 'db-migration.workspace')
        record = {one['key']: one for one in obj.asset_list}
        self.assertEqual(record['legacy']['kind'], 'database')
        self.assertEqual(record['legacy.table-list']['kind'], 'table-list')
        # a person's resources lie in real, kept out of git
        for key in ('legacy', 'legacy.table-list', 'cloud-local'):
            self.assertEqual(record[key]['partition'], 'real')
            self.assertEqual(obj.asset_head(record[key]['itemId'])['status'], 'found')
        self.assertIn('/database/legacy/table-list', record['legacy.table-list']['pathList'])
        # nobody makes a resource an example by hand: only the example data does (tests/test_data_folder.py)
        self.assertNotEqual(api_call('database/create', {'name': 'an example', 'isExample': True}, ApiContext(self.project.root))['code'], 0)
        made = call(self.project, 'database/create', name='of a person')
        self.assertEqual((made['partition'], made['isExample']), ('real', False))
        call(self.project, 'database/remove', id=made['id'])
        # a database is neither source nor target
        self.assertNotEqual(api_call('database/update', {'id': 'legacy', 'patch': {'side': 'source'}}, ApiContext(self.project.root))['code'], 0)

    def test_every_resource_is_renamed_by_its_path(self):
        plan = {'id': self.pid}
        cid = call(self.project, 'canvas/create', database='legacy', name='c')['id']
        execution = exec_create(self.project, plan['id'], 'e')
        for path, kind in ((f'/mig-plan/{plan["id"]}', 'plan'), (f'/mig-exec/{execution["id"]}', 'execution'), ('/connection/legacy-local', 'connection'),
                           (f'/database/legacy/canvas/{cid}', 'canvas'), ('/database/legacy', 'database')):
            call(self.project, 'resource/rename', path=path, name=f'renamed {kind}')
            node = next(one for one in call(self.project, 'project/graph')['nodeList'] if one['path'] == path)
            self.assertEqual(node['label'], f'renamed {kind}')
        self.assertNotEqual(api_call('resource/rename', {'path': '/api/webapi', 'name': 'x'}, ApiContext(self.project.root))['code'], 0)
        self.assertNotEqual(api_call('resource/rename', {'path': '/connection/legacy-local', 'name': ' '}, ApiContext(self.project.root))['code'], 0)
        call(self.project, 'canvas/remove', database='legacy', id=cid)
        call(self.project, 'resource/rename', path='/database/legacy', name='legacy')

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

    def test_graph_names_every_resource_by_its_path(self):
        plan = {'id': self.pid}
        execution = exec_create(self.project, plan['id'])
        side = call(self.project, 'canvas/create', database='cloud', name='target side')['id']
        diagram = call(self.project, 'diagram/create', name='d', format='card-diagram', data={'nodes': [], 'connections': []}, attachList=[f'/mig-plan/{plan["id"]}'])
        graph = call(self.project, 'project/graph')
        by_path = {node['path']: node for node in graph['nodeList']}
        for path in ('/', '/database/legacy', '/connection/legacy-local', f'/mig-plan/{plan["id"]}', f'/mig-exec/{execution["id"]}', '/mig-report',
                     f'/database/cloud/canvas/{side}', f'/diagram/{diagram["id"]}', '/api', '/api/local'):
            self.assertIn(path, by_path)
        self.assertEqual(by_path['/database/legacy']['parent'], '/database')
        self.assertEqual(by_path['/pool']['parent'], '/connection')
        self.assertEqual(by_path[f'/database/cloud/canvas/{side}']['parent'], '/database/cloud')
        self.assertTrue(by_path['/api/local']['isBuiltIn'])
        self.assertEqual(by_path[f'/mig-exec/{execution["id"]}']['state'], 'before')
        edge_set = {(edge['source'], edge['target'], edge['label']) for edge in graph['edgeList']}
        self.assertIn(('/database/legacy', '/connection/legacy-local', 'reached through'), edge_set)
        self.assertIn(('/database/legacy', '/api/local', 'speaks'), edge_set)
        # source and target are what a plan says of its databases: its parameters
        self.assertIn((f'/mig-plan/{plan["id"]}', '/database/legacy', 'source'), edge_set)
        self.assertIn((f'/mig-plan/{plan["id"]}', '/database/cloud', 'target'), edge_set)
        # an execution froze its plan: no edge to it
        self.assertFalse([edge for edge in edge_set if edge[0] == f'/mig-exec/{execution["id"]}' and edge[1].startswith('/mig-plan/')])
        self.assertIn((f'/diagram/{diagram["id"]}', f'/mig-plan/{plan["id"]}', 'explains'), edge_set)


class TestConfig(unittest.TestCase):
    def test_the_config_is_a_stack_of_layers_in_an_object_of_its_own(self):
        example = ExampleProject(row_count=1, is_snapshot=False)
        try:
            got = call(example.project, 'app-config/get')
            self.assertEqual(got['value']['example.isHidden'], False)
            self.assertEqual(got['sourceByKey']['example.isHidden'], {'isDefault': True})
            self.assertEqual(got['layerList'], [])
            # the first value made the local layer
            got = call(example.project, 'app-config/set', key='example.isHidden', value=True)
            self.assertEqual(got['value']['example.isHidden'], True)
            self.assertEqual(got['sourceByKey']['example.isHidden'], {'layer': 'local.main', 'partition': 'local'})
            # a shared layer is below the local one
            call(example.project, 'app-config/layer/create', partition='shared', label='Team', name='team')
            got = call(example.project, 'app-config/set', key='migPlan.rangeCount', value=32, layer='shared.team')
            self.assertEqual(got['layerOrder'], ['shared.team', 'local.main'])
            self.assertEqual(got['value']['migPlan.rangeCount'], 32)
            got = call(example.project, 'app-config/set', key='example.isHidden', value=False, layer='shared.team')
            self.assertEqual(got['value']['example.isHidden'], True)
            self.assertNotEqual(api_call('app-config/set', {'key': 'migPlan.rangeCount', 'value': 999}, ApiContext(example.root))['code'], 0)
            self.assertNotEqual(api_call('app-config/set', {'key': 'no.such', 'value': 1}, ApiContext(example.root))['code'], 0)
            # disabled, a layer gives nothing
            got = call(example.project, 'app-config/layer/update', layer='local.main', isDisabled=True)
            self.assertEqual(got['value']['example.isHidden'], False)
            from dmt.schema.frontend_object import FrontendObject
            obj = FrontendObject(example.project.doc_dir, got['object'])
            self.assertEqual(obj.type_id, 'app-config.config')
            self.assertEqual({one['key']: one['partition'] for one in obj.asset_list},
                             {'local.main': 'local', 'shared.team': 'shared', 'declare.db-migration-tool': 'shared'})
        finally:
            example.close()


class TestDiagram(unittest.TestCase):
    def test_imported_from_a_doc_page_missing_relinked_kept(self):
        example = ExampleProject(row_count=1, is_snapshot=False)
        try:
            folder = example.project.path('other-doc')
            os.makedirs(folder)
            block = '<!--renderComp=CardDiagram,title=One-->\n```yaml\nnodes: [{ id: a, position: { x: 0, y: 0 } }]\nconnections: []\n```\n'
            with open(os.path.join(folder, 'page.md'), 'w') as f:
                f.write('# A page\n\n' + block + '\ntext\n\n<!--renderComp=CardDiagramSwitch-->\n```yaml\nversion: 1\nsceneList: [{ path: /a, label: A, diagram: { nodes: [] } }]\n```\n')
            source = call(example.project, 'diagram/source/create', path='./other-doc')
            offered = call(example.project, 'diagram/source/scan', id=source['id'])['candidateList']
            self.assertEqual([(one['format'], one['locator'].get('title')) for one in offered], [('card-diagram', 'One'), ('card-diagram-switch', None)])
            made = call(example.project, 'diagram/import', source=source['id'], locatorList=[one['locator'] for one in offered], attachList=['/database/legacy'])['diagramList']
            self.assertEqual(len(made), 2)
            self.assertEqual(call(example.project, 'diagram/get', id=made[0]['id'])['import']['status'], 'found')
            self.assertEqual([one['id'] for one in call(example.project, 'diagram/list', path='/database/legacy')['diagramList']], [one['id'] for one in made])
            # the source changed: said, taken on request
            with open(os.path.join(folder, 'page.md'), 'w') as f:
                f.write(block.replace('x: 0', 'x: 40'))
            self.assertEqual(call(example.project, 'diagram/get', id=made[0]['id'])['import']['status'], 'changed')
            self.assertEqual(call(example.project, 'diagram/import/refresh', id=made[0]['id'])['data']['nodes'][0]['position']['x'], 40)
            self.assertEqual(call(example.project, 'diagram/get', id=made[1]['id'])['import']['status'], 'not-found')
            # the doc page moved: missing, drawn from what it took; relinked, found again
            shutil.move(folder, example.project.path('moved-doc'))
            got = call(example.project, 'diagram/get', id=made[0]['id'])
            self.assertEqual(got['import']['status'], 'missing')
            self.assertEqual(got['data']['nodes'][0]['position']['x'], 40)
            call(example.project, 'diagram/source/update', id=source['id'], path=example.project.path('moved-doc'))
            self.assertEqual(call(example.project, 'diagram/get', id=made[0]['id'])['import']['status'], 'found')
            kept = call(example.project, 'diagram/import/drop', id=made[1]['id'])
            self.assertEqual(kept['origin'], 'held')
        finally:
            example.close()

    def test_diagrams_and_their_sources_are_put_in_order(self):
        """a diagram's place among the diagrams is its rank (doc/dmt_core.md#the-order-of-a-list), written in
        place: no version of it; the places they are imported from likewise"""
        example = ExampleProject(row_count=1, is_snapshot=False)
        try:
            id_list = [call(example.project, 'diagram/create', name=name)['id'] for name in ('One', 'Two', 'Three')]
            name_list = lambda: [one['name'] for one in call(example.project, 'diagram/list')['diagramList']]  # noqa: E731
            self.assertEqual(name_list(), ['One', 'Two', 'Three'])
            written = call(example.project, 'diagram/move', id=id_list[1], before=id_list[0])['rankById']
            self.assertEqual(list(written), [id_list[1]])
            self.assertEqual(name_list(), ['Two', 'One', 'Three'])
            self.assertEqual(len(call(example.project, 'diagram/get', id=id_list[1])['versionList']), 1)
            # changed, it keeps its place; moved last, those it passes are ranked
            call(example.project, 'diagram/update', id=id_list[1], description='changed')
            call(example.project, 'diagram/move', id=id_list[0])
            self.assertEqual(name_list(), ['Two', 'Three', 'One'])
            for folder in ('doc-a', 'doc-b'):
                os.makedirs(example.project.path(folder))
            source_list = [call(example.project, 'diagram/source/create', path=f'./{folder}')['id'] for folder in ('doc-a', 'doc-b')]
            call(example.project, 'diagram/source/move', id=source_list[1], before=source_list[0])
            self.assertEqual([one['name'] for one in call(example.project, 'diagram/source/list')['sourceList']], ['doc-b', 'doc-a'])
            call(example.project, 'diagram/source/update', id=source_list[1], name='renamed')
            self.assertEqual([one['name'] for one in call(example.project, 'diagram/source/list')['sourceList']], ['renamed', 'doc-a'])
        finally:
            example.close()


class TestLegacyAdopt(unittest.TestCase):
    def test_a_project_of_the_layout_before_is_adopted(self):
        from dmt.core.project import Project, project_init
        from dmt.util.fileio import yaml_write_atomic
        root = tempfile.mkdtemp(prefix='dmt-old-')
        try:
            project_init(root, 'old')
            yaml_write_atomic(os.path.join(root, 'connection', 'c1.yaml'), {'name': 'old connection', 'method': 'local', 'url': './x'})
            yaml_write_atomic(os.path.join(root, 'database', 'd1.yaml'), {'name': 'old db', 'side': 'source', 'schemaDb': 'legacy', 'connection': 'c1', 'api': 'local'})
            yaml_write_atomic(os.path.join(root, 'database', 'd2.yaml'), {'name': 'old example', 'api': 'local', 'isExample': True})
            os.makedirs(os.path.join(root, 'plan', 'p1'))
            project = Project(root)
            database = call(project, 'database/get', id='d1')
            self.assertEqual((database['name'], database['connection'], database['partition']), ('old db', 'c1', 'real'))
            self.assertNotIn('side', database)
            # what the example of then made is not adopted: an example is added anew, of a type
            self.assertNotEqual(api_call('database/get', {'id': 'd2'}, ApiContext(project.root))['code'], 0)
            self.assertFalse(os.path.exists(os.path.join(root, 'database')))
            self.assertTrue(any(os.path.isdir(os.path.join(root, '.legacy', name, 'plan')) for name in os.listdir(os.path.join(root, '.legacy'))))
        finally:
            shutil.rmtree(root, ignore_errors=True)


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
