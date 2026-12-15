"""The plugin Migration order planning (plugins/mig-order-planning/README.md): the order itself (a function of table
definitions: lookups, cycles, levels), an order planned from table scan results found by type in a database (one, or
several joined: a table as it was read last), the same from one loaded from a file, narrowed by a table scope and its
groups, a scan result named at a version, what its execution names, an order in the graph of every tool and renamed by
its path, an order written as an Excel workbook (a special export, never held), an order as a file loaded again, and
the orders a file of a database carried before they were the plugin's."""
from __future__ import annotations

import base64
import importlib
import io
import os
import re
import sys
import unittest
import zipfile

from dmt.api.registry import api_call
from dmt.kind.kind_declare import kind_set, kind_set_reset
from tests.backend_http import in_process
from tests.fixture import ExampleProject

PLUGIN = {'kind': 'mig-order-planning', 'id': 'mig-order-planning'}
TYPE_SCAN, TYPE_ORDER, TYPE_SCOPE = 'dmt.table-scan/1', 'dmt.table-order/1', 'dmt.table-scope/1'


def plugin_module(name: str):
    """a module of the plugin's own folder (the folder its declaration names: where a host of it would find it)"""
    kind = kind_set().get(PLUGIN['kind'])
    folder = os.path.join(kind['dir'], kind['implement']['python']['path'])
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return importlib.import_module(name)


def table(logical: str, name: str = '', column_list=None, **more) -> dict:
    """a table of the neutral form: its id column, then the columns given as (logical, name, type, extra?)"""
    out = [{'logical': f'{logical}id', 'name': '', 'type': 'Uniqueidentifier'}]
    for one in column_list or []:
        out.append({'logical': one[0], 'name': one[1], 'type': one[2], **(one[3] if len(one) > 3 else {})})
    return {'logical': logical, 'name': name, 'primaryId': f'{logical}id', 'columnList': out, **more}


def lookup(logical: str, target: str, is_required: bool = False) -> tuple:
    return (logical, '', 'Lookup', {'targetList': [target], 'isRequired': is_required})


class TestTableOrderCompute(unittest.TestCase):
    def setUp(self):
        kind_set_reset()
        self.compute = plugin_module('mig_order_compute').table_order_compute

    def test_tables_are_ordered_by_their_lookups(self):
        schema = {'tableList': [table('new_c', 'C', [lookup('new_b', 'new_b')]), table('new_b', 'B', [lookup('new_a', 'new_a'), lookup('new_owner', 'systemuser')]),
                                table('new_a', 'A', [lookup('new_parent', 'new_a'), lookup('createdby', 'new_c'), lookup('modifiedby', 'systemuser')]),
                                table('new_alone', '')], 'relationshipManyToManyList': []}
        found = self.compute(schema)
        self.assertEqual([(one['logical'], one['level']) for one in found['tableList']], [('new_a', 0), ('new_alone', 0), ('new_b', 1), ('new_c', 2)])
        self.assertTrue(found['isOrdered'])
        # a table looking itself up orders nothing between tables: its own lookup is deferred
        self.assertEqual((found['count']['self'], found['groupList'][0]['deferList']), (1, [{'table': 'new_a', 'column': 'new_parent', 'columnName': '', 'target': 'new_a', 'isRequired': False}]))
        # a table looked up that is not among those ordered is taken to be there; a lookup the platform writes
        # itself (who made a row, who changed it) orders nothing, so it closes no cycle and names nothing outside
        self.assertEqual(found['externalList'], [{'logical': 'systemuser', 'byList': ['new_b'], 'columnList': [{'table': 'new_b', 'logical': 'new_owner', 'name': '', 'isRequired': False}]}])
        self.assertEqual(found['count']['cycle'], 0)
        self.assertEqual([(one['level'], one['tableCount']) for one in found['levelList']], [(0, 2), (1, 1), (2, 1)])
        # only the tables asked for: a lookup to one left out orders nothing
        narrowed = self.compute(schema, ['new_c', 'new_b'])
        self.assertEqual(([one['logical'] for one in narrowed['tableList']], [one['logical'] for one in narrowed['externalList']]), (['new_b', 'new_c'], ['new_a', 'systemuser']))

    def test_a_cycle_is_a_group_written_with_some_lookups_deferred(self):
        schema = {'tableList': [table('new_order', '', [lookup('new_customer', 'new_customer', True), lookup('new_lastline', 'new_line')]), table('new_line', '', [lookup('new_order', 'new_order', True)]),
                                table('new_customer', '', [lookup('new_lastorder', 'new_order')]), table('new_after', '', [lookup('new_line', 'new_line')]), table('new_before', '')],
                  'relationshipManyToManyList': []}
        found = self.compute(schema)
        group = next(one for one in found['groupList'] if one['isCycle'])
        self.assertFalse(found['isOrdered'])
        self.assertEqual(sorted(group['tableList']), ['new_customer', 'new_line', 'new_order'])
        # the lookups that may be empty are deferred rather than those that must be filled
        self.assertEqual(sorted((one['table'], one['column']) for one in group['deferList']), [('new_customer', 'new_lastorder'), ('new_order', 'new_lastline')])
        self.assertTrue(all(not one['isRequired'] for one in group['deferList']))
        self.assertEqual(group['tableList'], ['new_customer', 'new_order', 'new_line'])
        # what waits for the cycle stands one level after it; what waits for nothing stands with it
        level_of = {one['logical']: one['level'] for one in found['tableList']}
        self.assertEqual((level_of['new_before'], level_of['new_order'], level_of['new_after']), (0, 0, 1))
        self.assertEqual((found['count']['cycle'], found['count']['cycleTable'], found['count']['deferred']), (1, 3, 2))
        deferred = {(one['source'], one['target']) for one in found['edgeList'] if one['isDeferred']}
        self.assertEqual(deferred, {('new_customer', 'new_order'), ('new_order', 'new_line')})

    def test_the_table_of_a_many_to_many_relationship_comes_after_the_two_it_joins_and_many_tables_are_no_trouble(self):
        schema = {'tableList': [table('new_a_b', '', isIntersect=True), table('new_a', ''), table('new_b', '')],
                  'relationshipManyToManyList': [{'schema': 'new_a_b', 'intersect': 'new_a_b', 'table1': 'new_a', 'column1': 'new_aid', 'table2': 'new_b', 'column2': 'new_bid'}]}
        self.assertEqual([(one['logical'], one['level']) for one in self.compute(schema)['tableList']], [('new_a', 0), ('new_b', 0), ('new_a_b', 1)])
        # a chain of thousands of tables: no recursion to run out of
        chain = {'tableList': [table(f'new_t{index}', '', [lookup('new_up', f'new_t{index - 1}')] if index else []) for index in range(3000)], 'relationshipManyToManyList': []}
        found = self.compute(chain)
        self.assertEqual((found['count']['level'], found['tableList'][-1]['logical']), (3000, 'new_t2999'))


class TestMigOrderPlanning(unittest.TestCase):
    def setUp(self):
        kind_set_reset()
        self.example = ExampleProject(row_count=10)
        self.addCleanup(self.example.close)
        self.project = self.example.project

    def call(self, api_name, **param):
        answer = api_call(api_name, {'project': self.project.root, **param})
        self.assertEqual(answer['code'], 0, f'{api_name}: {answer["message"]}')
        return answer['data']

    def refused(self, api_name, **param):
        answer = api_call(api_name, {'project': self.project.root, **param})
        self.assertNotEqual(answer['code'], 0, f'{api_name} was not refused')
        return answer['message']

    def scan_list_of(self, database):
        return [one['ref'] for one in self.call('item/find', type=TYPE_SCAN)['itemList'] if one['ref']['resource']['kind'] == 'database' and one['ref']['resource']['id'] == database]

    def scan_of(self, database):
        return self.scan_list_of(database)[0]

    def plan(self, scan, scope=None, **param):
        return self.call('action/run', resource=PLUGIN, action='plan', input={'scan': scan, **({'scope': scope} if scope else {})}, param=param)['execution']

    def read(self, run):
        return self.call('item/read', resource=PLUGIN, item=run['outputList'][0]['ref']['item'])['data']

    def scope_ref(self, scope_id):
        return next(one['ref'] for one in self.call('item/find', type=TYPE_SCOPE)['itemList'] if one['ref']['item'] == f'scope.{scope_id}')

    def test_plan_from_a_database(self):
        declared = next(one for one in self.call('kind/list')['kindList'] if one['id'] == 'mig-order-planning')
        self.assertTrue(declared['isRunnable'], declared.get('why'))
        scan = self.scan_of('legacy')
        run = self.plan(scan)
        self.assertEqual(run['state'], 'done', run.get('error'))
        self.assertEqual(run['inputList'][0]['ref']['resource']['kind'], 'database')
        self.assertEqual(run['inputList'][0]['state'], 'found')
        order_ref = run['outputList'][0]['ref']
        order = self.read(run)
        self.assertEqual(order['name'], 'Migration order 1')
        self.assertEqual((order['source']['heldBy']['id'], [one['item'] for one in order['source']['scanList']]), ('legacy', [scan['item']]))
        self.assertIsNone(order['scope'])
        # every table of the example in the order they can be migrated in: who made and changed a row is written by
        # the platform, so those lookups order nothing and the users look nothing up
        self.assertEqual([(one['logical'], one['level']) for one in order['result']['tableList']],
                         [('new_area', 0), ('new_propertymaster', 0), ('systemuser', 0), ('new_memberbasic', 1), ('new_property', 1), ('new_systemuser_new_area', 1), ('new_unit', 2)])
        self.assertEqual((order['result']['count']['self'], order['result']['count']['cycle']), (0, 0))
        self.assertEqual(run['summary']['table'], 7)
        item = self.call('item/get', resource=PLUGIN, item=order_ref['item'])['item']
        self.assertEqual(item['origin'], {'by': 'execution', 'execution': run['id'], 'output': 'order'})
        # what a list says of it without reading it: its figures, what it was planned from, a few words
        self.assertEqual((item['summary']['count']['table'], item['summary']['source']['scanList'][0]['heldBy']['id'], item['text']), (7, 'legacy', '7 tables'))
        # a second one is named after the first; its folder is the plugin's own, of the workspace
        second = self.plan(scan)
        self.assertEqual(self.call('item/get', resource=PLUGIN, item=second['outputList'][0]['ref']['item'])['item']['name'], 'Migration order 2')
        self.assertTrue(os.path.isdir(self.project.path('plugin', 'mig-order-planning', 'item', order_ref['item'])))

    def test_several_scan_results_are_joined_a_table_as_it_was_read_last(self):
        # a second scan result of the database, of two of its tables: joined with the first, the tables are those of
        # the active reading of the database
        self.call('message/send', kind='database.scan', target='/database/legacy', param={'action': 'scan-custom'})
        scan_list = self.scan_list_of('legacy')
        self.assertGreater(len(scan_list), 1)
        run = self.plan(scan_list)
        self.assertEqual(run['state'], 'done', run.get('error'))
        self.assertEqual([one['name'] for one in run['inputList']], ['scan'] * len(scan_list))
        order = self.read(run)
        from dmt.schema.database_object import DatabaseObject
        active = DatabaseObject(self.project, 'legacy').reading_active()['schema']
        self.assertEqual(sorted(one['logical'] for one in order['result']['tableList']), sorted(one['logical'] for one in active['tableList']))
        self.assertEqual(order['result'], plugin_module('mig_order_compute').table_order_compute(active))
        self.assertEqual((len(order['source']['scanList']), order['source']['heldBy']['id']), (len(scan_list), 'legacy'))
        # of two databases: each scan result says who held it, the order none
        mixed = self.read(self.plan([scan_list[0], self.scan_of('cloud')]))
        self.assertNotIn('heldBy', mixed['source'])
        self.assertEqual({one['heldBy']['id'] for one in mixed['source']['scanList']}, {'legacy', 'cloud'})
        self.assertIn('needs table scan results', self.refused('action/run', resource=PLUGIN, action='plan', input={'scan': []}))

    def test_a_scan_result_is_named_at_a_version(self):
        scan = self.scan_of('legacy')
        canvas = scan['item'][len('canvas.'):]
        self.call('canvas/refresh', database='legacy', id=canvas)
        older = next(one for one in self.call('canvas/get', database='legacy', id=canvas)['versionList'] if not one.get('isHead'))
        run = self.plan({**scan, 'version': older['versionId']})
        self.assertEqual(run['state'], 'done', run.get('error'))
        said = run['inputList'][0]
        self.assertEqual((said['ref']['version'], said['state'], 'hash' in said['ref']), (older['versionId'], 'found', False))
        self.assertEqual(self.read(run)['source']['scanList'][0]['version'], older['versionId'])
        self.assertIn('keeps no version', self.refused('action/run', resource=PLUGIN, action='plan', input={'scan': {**scan, 'version': 'gone'}}))

    def test_plan_from_a_file_and_a_scope(self):
        scan = self.scan_of('legacy')
        path = os.path.join(self.project.root, 'legacy-scan.json')
        self.call('item/file', resource=scan['resource'], item=scan['item'], to=path)
        loaded = self.call('item/load', resource=PLUGIN, file=path)['item']
        self.assertEqual(loaded['type'], TYPE_SCAN)
        self.assertEqual(loaded['origin']['by'], 'file')
        found = self.call('item/find', type=TYPE_SCAN)['itemList']
        self.assertIn('mig-order-planning', [one['ref']['resource']['kind'] for one in found])
        from_file = self.plan(loaded['ref'])
        from_database = self.plan(scan)
        self.assertEqual(self.read(from_file)['result'], self.read(from_database)['result'])
        self.assertEqual(self.read(from_file)['source']['heldBy']['kind'], 'mig-order-planning')
        # the file says who held the scan result when it was written: said by what is loaded, and by the order
        self.assertEqual((loaded['origin']['file']['heldBy']['id'], self.read(from_file)['source']['scanList'][0]['fileOf']['id']), ('legacy', 'legacy'))
        import openpyxl
        book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(self.call('export/run', resource=PLUGIN, export='workbook', item=from_file['outputList'][0]['ref'])['base64'])))
        self.assertEqual(book['Summary']['B2'].value, 'legacy')
        # narrowed by a table scope of the database, found by type as the scan result is; what is not found is a warning
        made = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area', 'new_unit', 'new_gone'])['scope']
        group = self.call('scope/group/create', holder='legacy', id=made['id'], name='Core', itemList=['new_area', 'new_memberbasic'])['scope']['groupList'][0]
        scope = self.scope_ref(made['id'])
        narrowed = self.plan(loaded['ref'], scope, name='Members first')
        self.assertEqual(narrowed['state'], 'done', narrowed.get('error'))
        order = self.read(narrowed)
        self.assertEqual(sorted(one['logical'] for one in order['result']['tableList']), ['new_area', 'new_memberbasic', 'new_unit'])
        self.assertEqual((order['scope']['name'], order['scope']['matchCount'], order['scope']['missingList'], order['scope']['item']), ('Members', 3, ['new_gone'], f'scope.{made["id"]}'))
        self.assertEqual(len(order['warningList']), 1)
        self.assertEqual([one['name'] for one in narrowed['inputList']], ['scan', 'scope'])
        # a table the scope leaves out and a table kept looks up is listed as looked up from outside, named as read,
        # with the tables and the columns looking it up
        external = {one['logical']: one for one in order['result']['externalList']}
        self.assertEqual(sorted(external), ['new_property', 'new_propertymaster'])
        self.assertTrue(all(one.get('name') and one['columnList'] and {column['table'] for column in one['columnList']} == set(one['byList']) for one in external.values()))
        # the groups of the scope alone
        grouped = self.read(self.plan(scan, scope, groupList=[group['id']]))
        self.assertEqual((grouped['scope']['text'], grouped['result']['count']['table']), ('Members:Core', 2))
        # the scan result loaded is removed whenever asked: the order stays, its execution says what it took is gone
        self.call('item/remove', resource=PLUGIN, item=loaded['id'])
        again = self.call('execution/get', resource=PLUGIN, execution=narrowed['id'])['execution']
        self.assertEqual([one['state'] for one in again['inputList']], ['gone', 'found'])
        self.assertEqual(self.read(narrowed)['name'], 'Members first')
        # what cannot be planned is the state of the execution, in words
        empty = self.call('scope/create', holder='legacy', type='table', name='None')['scope']
        failed = self.plan(scan, {**scope, 'item': f'scope.{empty["id"]}'})
        self.assertEqual(failed['state'], 'failed')
        self.assertIn('empty', failed['error'])
        self.assertIn('is no table scan result', self.refused('action/run', resource=PLUGIN, action='plan', input={'scan': {**scan, 'item': 'choice-list'}}))

    # the graphs of python are asked here, and an item of a plugin is renamed by its path by python alone until the
    # Rust backend follows (doc/dmt_impl_rust.md#what-python-is-ahead-by): answered in this process whatever
    # DMT_TEST_BACKEND says
    @in_process
    def test_an_order_is_a_node_of_every_tool_renamed_by_its_path_and_removed(self):
        from dmt.check.check_graph import check_graph
        from dmt.core.graph import project_graph
        run = self.plan(self.scan_of('legacy'))
        item = run['outputList'][0]['ref']['item']
        for graph, root in ((project_graph(self.project), ''), (check_graph(self.project), '/check')):
            by_path = {one['path']: one for one in graph['nodeList']}
            self.assertEqual((by_path[f'{root}/plugin']['kind'], by_path[f'{root}/plugin']['parent']), ('plugin-list', root or '/'))
            plugin = by_path[f'{root}/plugin/mig-order-planning']
            self.assertEqual((plugin['kind'], plugin['label'], plugin['text'], plugin['plugin']), ('plugin.mig-order-planning', 'Migration order planning', '1 migration order', 'mig-order-planning'))
            node = by_path[f'{root}/plugin/mig-order-planning/order/{item}']
            self.assertEqual((node['kind'], node['parent'], node['label'], node['text']), ('plugin.mig-order-planning.order', plugin['path'], 'Migration order 1', '7 tables'))
        # no order stands under a database any more
        self.assertFalse([one for one in project_graph(self.project)['nodeList'] if one['kind'] == 'table-order'])
        self.call('resource/rename', path=f'/check/plugin/mig-order-planning/order/{item}', name='Everything')
        self.assertEqual(self.call('item/get', resource=PLUGIN, item=item)['item']['name'], 'Everything')
        self.assertIn('can be renamed', self.refused('resource/rename', path='/plugin/mig-order-planning', name='Mine'))
        self.assertIn('no item', self.refused('resource/rename', path='/plugin/mig-order-planning/order/nothing', name='Mine'))
        self.call('item/remove', resource=PLUGIN, item=item)
        self.assertEqual(next(one for one in project_graph(self.project)['nodeList'] if one['path'] == '/plugin/mig-order-planning')['text'], '0 migration orders')

    def test_workbook_is_a_special_export(self):
        import openpyxl
        scan = self.scan_of('legacy')
        run = self.plan(scan, name='Legacy')
        order_ref = run['outputList'][0]['ref']
        full = self.read(run)
        self.assertEqual([(one['kind'], one['id']) for one in self.call('export/list', type=TYPE_ORDER)['exportList']], [('mig-order-planning', 'workbook')])
        count_before = len(self.call('item/list', resource=PLUGIN)['itemList'])
        answer = self.call('export/run', resource=PLUGIN, export='workbook', item=order_ref, param={'language': 'ja'})
        self.assertEqual((answer['fileName'], answer['summary']['tableCount']), ('Legacy.xlsx', 7))
        book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(answer['base64'])))
        self.assertEqual(book.sheetnames, ['概要', '可視化', '移行順序', '循環', '順序外の参照先'])
        # what the order is of: the database that held the scan result, and the scan result
        said = {row[0].value: row[1].value for row in book['概要'].iter_rows(min_row=1, max_row=5)}
        self.assertEqual((said['データベース'], said['算出元']), ('legacy', scan['name']))
        sheet = book['移行順序']
        rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=2)]
        # every table in order, both its names; a row per lookup, the table's cells merged down its block
        self.assertEqual([row[4] for row in rows if row[4]], [one['logical'] for one in full['result']['tableList']])
        unit = next(index for index, row in enumerate(rows) if row[4] == 'new_unit')
        self.assertTrue(any(row[8] == 'new_property' and row[9] == '前のレベル：レベル 2' and row[10] == '行と一緒に' for row in rows[unit:]))
        start_list = [index for index, row in enumerate(rows) if row[4]] + [len(rows)]
        block_list = [(start + 2, end + 1) for start, end in zip(start_list, start_list[1:]) if end - start > 1]
        self.assertTrue(block_list)
        merged = {str(one) for one in sheet.merged_cells.ranges}
        self.assertTrue(all(f'A{first}:A{last}' in merged and f'E{first}:E{last}' in merged for first, last in block_list))
        # in Japanese, in a font made for it
        self.assertEqual((sheet['A2'].font.name, book['概要']['A1'].font.name), ('Yu Gothic UI', 'Yu Gothic UI'))
        # never held: a record of it is kept, with what it was of and its parameters
        self.assertEqual(len(self.call('item/list', resource=PLUGIN)['itemList']), count_before)
        records = self.call('export/record/list', resource=PLUGIN)['recordList']
        self.assertEqual([(one['export'], one['item']['item'], one['state'], one['param']) for one in records], [('workbook', order_ref['item'], 'found', {'language': 'ja'})])
        self.assertIn('language', self.refused('export/run', resource=PLUGIN, export='workbook', item=order_ref, param={'language': 'fr'}))
        # written where it is said: the file there, nothing answered of its bytes
        path = os.path.join(self.project.root, 'out', 'order.xlsx')
        os.makedirs(os.path.dirname(path))
        written = self.call('export/run', resource=PLUGIN, export='workbook', item=order_ref, to=path)
        self.assertEqual((written['path'], 'base64' in written, os.path.getsize(path) > 0), (path, False, True))
        # the name a person gave the order since is the name its workbook says
        self.call('item/rename', resource=PLUGIN, item=order_ref['item'], name='Renamed')
        renamed = self.call('export/run', resource=PLUGIN, export='workbook', item=order_ref)
        self.assertEqual((renamed['fileName'], openpyxl.load_workbook(io.BytesIO(base64.b64decode(renamed['base64'])))['Summary']['B1'].value), ('Renamed.xlsx', 'Renamed'))
        # an order as a file is loaded again as an order: a file, unlike the workbook, comes back
        path = os.path.join(self.project.root, 'order.json')
        self.call('item/file', resource=PLUGIN, item=order_ref['item'], to=path)
        self.call('item/remove', resource=PLUGIN, item=order_ref['item'])
        again = self.call('item/load', resource=PLUGIN, file=path)['item']
        self.assertEqual((again['type'], again['name'], again['origin']['by'], again['summary']['count']['table']), (TYPE_ORDER, 'Renamed', 'file', 7))

    def test_the_views_of_an_order_are_drawn_on_a_sheet_and_its_lookups_are_a_matrix(self):
        from openpyxl import load_workbook
        workbook = plugin_module('mig_order_workbook')
        run = self.plan(self.scan_of('legacy'))
        full = self.read(run)
        picture = {'width': 300, 'height': 90, 'itemList': [{'type': 'box', 'shape': 'roundRect', 'x': 0, 'y': 0, 'width': 120, 'height': 40, 'fill': 'FFFFFF', 'line': '3B82F6',
                                                              'paragraphList': [[{'text': 'Area', 'size': 12, 'isBold': True}]]},
                                                             {'type': 'line', 'pointList': [[60, 40], [60, 80], [200, 80]], 'isArrow': True}]}
        answer = self.call('export/run', resource=PLUGIN, export='workbook', item=run['outputList'][0]['ref'],
                           param={'language': 'en', 'pictureList': [{'id': 'lane', 'picture': picture}, {'id': 'level', 'picture': picture}]})
        data = base64.b64decode(answer['base64'])
        book = load_workbook(io.BytesIO(data))
        self.assertEqual(book.sheetnames, ['Summary', 'Visualization', 'Order', 'Cycles', 'Looked up from outside'])
        # each view a group of shapes of Excel, in the order of the views, under its caption
        drawing = zipfile.ZipFile(io.BytesIO(data)).read('xl/drawings/drawing1.xml').decode('utf-8')
        self.assertEqual(re.findall(r'<xdr:nvGrpSpPr><xdr:cNvPr id="\d+" name="([^"]+)"', drawing), ['Levels', 'Swimlanes'])
        self.assertIn('<a:t>Area</a:t>', drawing)
        self.assertIn('<a:tailEnd type="triangle"', drawing)
        sheet = book['Visualization']
        # the matrix at the top, the views under it
        caption = [sheet.cell(row, 1).value for row in range(1, sheet.max_row + 1)]
        self.assertEqual(caption[2], 'Matrix of the lookups')
        self.assertLess(caption.index('Levels'), caption.index('Swimlanes'))
        # the record keeps the language, not the pictures
        self.assertEqual(self.call('export/record/list', resource=PLUGIN)['recordList'][0]['param'], {'language': 'en'})
        # the matrix: a row and a column per table in order, a dot where the row looks the column up, its columns in a comment
        table_list = full['result']['tableList']
        head = next(row for row in range(1, sheet.max_row + 1) if sheet.cell(row, 4).value == table_list[0]['logical']) - 1
        place = {one['logical']: index for index, one in enumerate(table_list)}
        cell = sheet.cell(head + 1 + place['new_unit'], 5 + place['new_property'])
        self.assertEqual(cell.value, '●')
        name_of = {one['logical']: one.get('name') or one['logical'] for one in table_list}
        self.assertTrue(cell.comment.text.startswith(f'{name_of["new_unit"]} → {name_of["new_property"]}\n'))
        self.assertIsNone(sheet.cell(head + 1 + place['new_property'], 5 + place['new_unit']).value)
        # the levels divided by thick lines
        first_of_level_2 = next(index for index, one in enumerate(table_list) if one['level'] == 1)
        self.assertEqual(sheet.cell(head + 1 + first_of_level_2, 1).border.top.style, 'thick')
        self.assertEqual(sheet.cell(head + 1, 5 + first_of_level_2).border.left.style, 'thick')
        # a cycle is a cross: its rows and its columns bright, lighter where they cross
        cycle = {'result': {'tableList': [{'logical': 'a', 'name': 'A', 'level': 0, 'order': 1, 'group': 'a'}, {'logical': 'b', 'name': 'B', 'level': 1, 'order': 2, 'group': 'g'},
                                          {'logical': 'c', 'name': 'C', 'level': 1, 'order': 3, 'group': 'g'}],
                            'groupList': [{'id': 'a', 'level': 0, 'tableList': ['a']}, {'id': 'g', 'level': 1, 'isCycle': True, 'tableList': ['b', 'c'], 'deferList': []}],
                            'edgeList': [{'source': 'b', 'target': 'c', 'columnList': [], 'isInGroup': True}, {'source': 'c', 'target': 'b', 'columnList': [], 'isInGroup': True, 'isDeferred': True},
                                         {'source': 'b', 'target': 'a', 'columnList': []}], 'levelList': [], 'externalList': [], 'count': {}}}
        matrix = load_workbook(io.BytesIO(workbook.workbook_bytes(cycle)[0]))['Visualization']
        top = next(row for row in range(1, matrix.max_row + 1) if matrix.cell(row, 4).value == 'a')
        fill = lambda row, column: matrix.cell(top + row, 5 + column).fill.fgColor.rgb[-6:]  # noqa: E731
        self.assertEqual((fill(1, 1), fill(2, 2), fill(1, 0), fill(0, 1)), (workbook.CROSS_CENTER_FILL, workbook.CROSS_CENTER_FILL, workbook.CROSS_FILL, workbook.CROSS_FILL))
        self.assertEqual(matrix.cell(top + 2, 6).font.color.rgb[-6:], 'DC2626')

    def test_the_orders_a_file_of_a_database_carried_before_are_loaded_as_orders_of_the_plugin(self):
        from dmt.file.file_import import pack_import
        from dmt.file.file_pack import pack_build
        full = self.read(self.plan(self.scan_of('legacy')))
        pack = pack_build(self.project, 'legacy')
        # as a file written before the orders were the plugin's held one: a part of the database, saying `from`
        before = {'format': TYPE_ORDER, 'name': 'Of before', 'time': full['time'], 'from': {'kind': 'canvas', 'canvas': 'c1', 'item': 'legacy.canvas.c1', 'versionId': 'v1', 'name': 'Scan: every table', 'timeRead': full['time']},
                  'scope': {'holder': 'legacy', 'scope': 's1', 'name': 'Members', 'text': 'Members', 'path': '/database/legacy/scope/s1'}, 'warningList': [], 'result': full['result']}
        pack['itemList'].append({'part': '.table-order.o1', 'kind': 'table-order', 'name': 'Of before', 'lang': 'json', 'pathList': ['/database/legacy/order/o1'], 'data': before})
        pack['itemList'].append({'part': '.table-order.o2', 'kind': 'table-order', 'name': 'Broken', 'lang': 'json', 'pathList': [], 'data': {'format': TYPE_ORDER, 'name': 'Broken'}})
        placed = pack_import(self.project, pack)
        self.assertNotEqual(placed['key'], 'legacy')
        # nothing of it under the database: an item of the plugin, saying the file; one that does not read is said
        self.assertFalse([one for one in self.project.workspace.records() if '.table-order.' in one['key']])
        loaded, broken = placed['beforeList']
        self.assertEqual((loaded['part'], loaded['kind'], loaded['name']), ('.table-order.o1', 'mig-order-planning', 'Of before'))
        self.assertIn('Broken is not loaded into Migration order planning', broken['problem'])
        item = self.call('item/get', resource=PLUGIN, item=loaded['item'])['item']
        self.assertEqual((item['type'], item['origin']['by'], item['origin']['file']['of']['id'], item['summary']['count']['table']), (TYPE_ORDER, 'file', placed['key'], 7))
        order = self.call('item/read', resource=PLUGIN, item=loaded['item'])['data']
        self.assertNotIn('from', order)
        self.assertEqual((order['source']['name'], order['source']['heldBy']['id'], order['source']['scanList'][0]['item'], order['scope']['item']), ('Scan: every table', placed['key'], 'canvas.c1', 'scope.s1'))
        # what a database is written as now carries no order
        self.assertFalse([one for one in pack_build(self.project, 'legacy')['itemList'] if one['part'].startswith('.table-order.')])
        # a file opened as External is placed again each time it is read: such a part is left out there, never loaded twice
        from dmt.file.file_import import pack_place
        count = len(self.call('item/list', resource=PLUGIN, type=TYPE_ORDER)['itemList'])
        placed = pack_place(self.project, {**pack, 'key': 'elsewhere'}, 'real', key='elsewhere')
        self.assertNotIn('beforeList', placed)
        self.assertEqual(len(self.call('item/list', resource=PLUGIN, type=TYPE_ORDER)['itemList']), count)
        self.assertFalse([one for one in self.project.workspace.records() if '.table-order.' in one['key']])


if __name__ == '__main__':
    unittest.main()
