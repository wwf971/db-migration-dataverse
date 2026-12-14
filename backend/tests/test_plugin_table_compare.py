"""The plugin Table comparison (doc/dmt_impl_plugin_table_compare.md): a comparison made and run on the two
local databases of the example, its four outcomes with a row only in the target and a row that differs,
rows found by a key, rows read by page, a result kept whatever becomes of its comparison, a database
that is gone tolerated, a mapping localized, the workbook read back, the graph, two instances apart."""
from __future__ import annotations

import io
import os
import shutil
import tempfile
import unittest

from openpyxl import load_workbook

from tests.backend_http import in_process
from dmt.api.registry import api_call
from dmt.check_input.input_home import input_project
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt.driver.local import local_store_forget, local_store_open
from dmt_example.migration_small import example_schema_read, local_database_create, seed_rows
from dmt.plugins.plugin_core import HOST_BY_ID, host_declare
from dmt.schema.database_object import DatabaseObject
from dmt.util.excel import NOTE_FILL
from dmt.util.ids import guid_new

HOST = 'check-input'
INSTANCE = 'table-compare'


class CompareCase(unittest.TestCase):
    """the input workspace of a temporary data folder, holding the two local databases of the small example
    (legacy, cloud: their areas differ as seed_rows says), each reached and read"""

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix='dmt-compare-test-')
        self.kept = {key: os.environ.get(key) for key in ('DMT_DATA_DIR', 'DMT_INPUT_DATA_DIR')}
        os.environ['DMT_DATA_DIR'] = os.path.join(self.base, 'data')
        os.environ.pop('DMT_INPUT_DATA_DIR', None)
        self.project = input_project()
        row = seed_rows(30)
        for db in ('legacy', 'cloud'):
            local_database_create(self.project.path('local-db', db), example_schema_read(db), row.get(db, {}))
            ConnectionStore(self.project).create({'id': f'{db}-local', 'method': 'local', 'url': f'./local-db/{db}'})
            DatabaseStore(self.project).create({'id': db, 'connection': f'{db}-local'})
            DatabaseObject(self.project, db).scan_run('scan-all')
        self.area = row['legacy']['new_area']

    def tearDown(self):
        for db in ('legacy', 'cloud'):
            local_store_forget(self.project.path('local-db', db))
        for key, value in self.kept.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.base, ignore_errors=True)

    def answer(self, api_name: str, host: str = HOST, instance: str = INSTANCE, **param) -> dict:
        return api_call(api_name, {'project': self.project.root, 'host': host, 'instance': instance, **param})

    def call(self, api_name: str, **param) -> dict:
        out = self.answer(api_name, **param)
        self.assertEqual(out['code'], 0, out)
        return out['data']

    def store_of(self, db: str):
        return local_store_open(self.project.path('local-db', db))

    def comparison_make(self, table: str = 'new_area', target_table: str = '', identify=None, **more) -> dict:
        """a comparison of a table of legacy with a table of cloud, its tables copied in and its rules proposed"""
        made = self.call('plugin/table-compare/create', **more)
        side = {name: self.call('plugin/table-compare/table/take', database=db, table=logical)['side'] for name, db, logical in (('source', 'legacy', table), ('target', 'cloud', target_table or table))}
        rule_list = self.call('plugin/table-compare/rule/propose', source=side['source']['table'], target=side['target']['table'])['ruleList']
        return self.call('plugin/table-compare/update', id=made['id'], patch={'database': {'source': {'id': 'legacy'}, 'target': {'id': 'cloud'}},
                                                                             'action': {**side, 'columnList': rule_list, **({'identify': identify} if identify else {})}})

    def rows(self, result_id: str, name: str, **more) -> dict:
        return self.call('plugin/table-compare/result/rows', id=result_id, set=name, **more)


class TestComparison(CompareCase):
    def test_a_comparison_is_made_at_once_and_says_what_it_lacks(self):
        made = self.call('plugin/table-compare/create')
        self.assertEqual((made['name'], made['action']['check'], made['action']['identify']), ('Comparison 1', 'row-compare', {'by': 'guid'}))
        self.assertEqual(sorted(one['code'] for one in made['problemList']), ['database-none', 'database-none', 'table-none', 'table-none'])
        # nothing is refused for what it lacks, but a run is, in words
        refused = self.answer('plugin/table-compare/run', id=made['id'], isWait=True)
        self.assertNotEqual(refused['code'], 0)
        self.assertIn('cannot be run', refused['message'])
        # what the format does not say is refused whole, and the file before stays
        wrong = self.answer('plugin/table-compare/update', id=made['id'], patch={'action': {'identify': {'by': 'nothing'}}})
        self.assertNotEqual(wrong['code'], 0)
        self.assertEqual(self.call('plugin/table-compare/get', id=made['id'])['action']['identify'], {'by': 'guid'})
        # a row count is not a comparison
        self.assertNotEqual(self.answer('plugin/table-compare/create', data={'action': {'check': 'row-count'}})['code'], 0)

    def test_the_four_outcomes_with_a_row_only_in_the_target_and_a_row_that_differs(self):
        # cloud holds two areas of legacy under their ids: one the same, one renamed. A third row is made there alone
        only_id = guid_new()
        self.store_of('cloud').upsert('new_area', only_id, {'new_name': '比較先だけのエリア'})
        comparison = self.comparison_make()
        self.assertEqual(comparison['problemList'], [])
        self.assertTrue(all(found['isFound'] for found in comparison['databaseFound'].values()))
        result = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)
        self.assertEqual((result['state'], result['isKept'], result['isClean']), ('done', False, False))
        count = result['count']
        self.assertEqual((count['read'], count['same'], count['different'], count['sourceOnly'], count['targetOnly'], count['ambiguous'], count['failed']),
                         (len(self.area), 1, 1, len(self.area) - 2, 1, 0, 0))
        self.assertEqual(result['columnDiffList'], [{'column': 'new_name', 'count': 1}])
        self.assertEqual((result['table']['source']['logical'], result['database']['target']['name'], result['spec']['identify']), ('new_area', 'cloud', {'by': 'guid'}))
        # every row is kept with the values of both sides: read with no database at hand
        different = self.rows(result['id'], 'different')
        self.assertEqual(different['total'], 1)
        row = different['rowList'][0]
        self.assertEqual((row['id'], row['source']['new_name'], row['target']['new_name']), (self.area[1]['new_areaid'], self.area[1]['new_name'], f'{self.area[1]["new_name"]}（改称）'))
        self.assertEqual(row['diff'], [{'column': 'new_name', 'source': self.area[1]['new_name'], 'target': f'{self.area[1]["new_name"]}（改称）'}])
        same = self.rows(result['id'], 'same')['rowList']
        self.assertEqual((same[0]['id'], same[0]['target']['new_name']), (self.area[0]['new_areaid'], self.area[0]['new_name']))
        target_only = self.rows(result['id'], 'target-only')['rowList']
        self.assertEqual([(one['id'], one['target']['new_name']) for one in target_only], [(only_id, '比較先だけのエリア')])
        # by page: each page its rows, in one order, none twice
        first, second = self.rows(result['id'], 'source-only', offset=0, limit=3), self.rows(result['id'], 'source-only', offset=3, limit=3)
        self.assertEqual((first['total'], len(first['rowList']), len(second['rowList']), second['offset']), (len(self.area) - 2, 3, 3, 3))
        self.assertEqual(len({one['id'] for one in first['rowList'] + second['rowList']}), 6)
        self.assertTrue(all(one['source']['new_name'] for one in first['rowList']))
        self.assertNotEqual(self.answer('plugin/table-compare/result/rows', id=result['id'], set='nothing')['code'], 0)

    def test_conditions_keep_rows_out_of_both_sides(self):
        only_id = guid_new()
        self.store_of('cloud').upsert('new_area', only_id, {'new_name': '比較先だけのエリア'})
        comparison = self.comparison_make()
        # the renamed area is left out of the source: its row of the target is not said to be alone there
        self.call('plugin/table-compare/update', id=comparison['id'], patch={'action': {'filter': {'column': 'new_name', 'op': 'ne', 'value': self.area[1]['new_name']},
                                                                                         'targetFilter': {'column': 'new_name', 'op': 'ne', 'value': '比較先だけのエリア'}}})
        count = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)['count']
        self.assertEqual((count['filtered'], count['same'], count['different'], count['targetOnly'], count['targetFiltered']), (1, 1, 0, 0, 1))

    def test_rows_found_by_a_key(self):
        # half of the masters of legacy are in cloud under ids of their own: found by their code
        target = self.store_of('cloud')
        master = target.row_all('new_propertymaster')
        target.upsert('new_propertymaster', master[0]['new_propertymasterid'], {'new_name': '名前を変えたマスタ'})
        target.upsert('new_propertymaster', guid_new(), {'new_code': 'Z-999', 'new_name': '比較先だけのマスタ'})
        comparison = self.comparison_make('new_propertymaster', identify={'by': 'key', 'columnList': [{'source': 'new_code', 'target': 'new_code'}]})
        result = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)
        count = result['count']
        self.assertEqual((count['read'], count['same'], count['different'], count['sourceOnly'], count['targetOnly']), (20, 9, 1, 10, 1))
        self.assertEqual(result['keyIndex']['rowCount'], 11)
        row = self.rows(result['id'], 'different')['rowList'][0]
        self.assertEqual((row['targetId'], row['target']['new_name'], row['source']['new_code']), (master[0]['new_propertymasterid'], '名前を変えたマスタ', master[0]['new_code']))
        self.assertNotEqual(row['id'], row['targetId'])
        only = self.rows(result['id'], 'target-only')['rowList']
        self.assertEqual([(one['target']['new_code'], one['key']) for one in only], [('Z-999', 'z-999')])


class TestResult(CompareCase):
    def test_a_result_kept_is_whole_whatever_becomes_of_its_comparison(self):
        comparison = self.comparison_make(name='Areas')
        first = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)
        # the next run of the comparison replaces the result nobody kept
        second = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)
        self.assertNotEqual(self.answer('plugin/table-compare/result/get', id=first['id'])['code'], 0)
        kept = self.call('plugin/table-compare/result/keep', id=second['id'], name='Areas, before the fix')
        self.assertEqual((kept['isKept'], kept['name']), (True, 'Areas, before the fix'))
        third = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)
        described = self.call('plugin/table-compare/get', id=comparison['id'])
        self.assertEqual((described['resultLatest']['id'], [one['id'] for one in described['resultKeptList']]), (third['id'], [second['id']]))
        # the comparison changed, then removed: the result kept holds it as it was, and its rows
        self.call('plugin/table-compare/update', id=comparison['id'], patch={'name': 'Areas 2', 'action': {'columnList': []}})
        self.call('plugin/table-compare/remove', id=comparison['id'])
        frozen = self.call('plugin/table-compare/result/get', id=second['id'])
        self.assertEqual((frozen['comparison']['name'], frozen['comparison']['database']['source']['id'], frozen['comparison']['action']['source']['table']['logical']), ('Areas', 'legacy', 'new_area'))
        self.assertTrue(any(rule['compare'] == 'same' for rule in frozen['comparison']['action']['columnList']))
        self.assertEqual(self.rows(second['id'], 'different')['total'], 1)
        # the result nobody kept went with its comparison; the one kept stays until a person removes it
        self.assertEqual([one['id'] for one in self.call('plugin/table-compare/result/list')['resultList']], [second['id']])
        self.call('plugin/table-compare/result/remove', id=second['id'])
        self.assertEqual(self.call('plugin/table-compare/home')['resultList'], [])

    def test_a_database_that_is_gone_is_tolerated(self):
        comparison = self.comparison_make()
        local_store_forget(self.project.path('local-db', 'cloud'))
        DatabaseStore(self.project).folder.remove('cloud')
        read = self.call('plugin/table-compare/get', id=comparison['id'])
        # the comparison is read as it was, the reference kept with the name it had, and said
        self.assertEqual((read['database']['target'], read['databaseFound']['target']['isFound'], read['action']['target']['table']['logical']), ({'type': 'database', 'id': 'cloud', 'name': 'cloud'}, False, 'new_area'))
        self.assertIn('database-missing', [one['code'] for one in read['problemList']])
        self.assertEqual(len(self.call('plugin/table-compare/home')['comparisonList']), 1)
        refused = self.answer('plugin/table-compare/run', id=comparison['id'], isWait=True)
        self.assertNotEqual(refused['code'], 0)
        self.assertIn('not here any more', refused['message'])
        # another database chosen, it runs again
        self.call('plugin/table-compare/update', id=comparison['id'], patch={'database': {'target': {'id': 'legacy'}}})
        count = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)['count']
        self.assertEqual((count['same'], count['sourceOnly'], count['targetOnly']), (len(self.area), 0, 0))

    def test_a_mapping_named_as_a_resource_is_copied_into_the_rule(self):
        from dmt.check_input.input_store import InputStore
        mapping = InputStore(self.project).create('choice-map', {'optionList': [{'source': 1, 'target': 10}], 'onMissing': 'keep'}, 'Layout')
        made = self.call('plugin/table-compare/create', data={'action': {'columnList': [
            {'source': 'new_layout', 'target': 'new_layout', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': 'Layout'}}},
            {'source': 'new_number', 'target': 'new_number', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': 'gone', 'name': 'Gone'}}}]}})
        rule_list = made['action']['columnList']
        self.assertEqual(rule_list[0]['choice']['map'], {'optionList': [{'source': 1, 'target': 10}], 'onMissing': 'keep'})
        # one that is not found stays named: its rule is not compared when it runs, and said
        self.assertEqual(rule_list[1]['choice']['map'], {'ref': 'gone', 'name': 'Gone'})

    def test_the_workbook_of_a_result(self):
        self.store_of('cloud').upsert('new_area', guid_new(), {'new_name': '比較先だけのエリア'})
        comparison = self.comparison_make(name='エリアの比較')
        result = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)
        path = os.path.join(self.base, 'out.xlsx')
        self.assertEqual(self.call('plugin/table-compare/result/excel', id=result['id'], language='ja', path=path)['path'], path)
        book = load_workbook(path)
        self.assertEqual(book.sheetnames[:5], ['結果', '不一致', '移行元のみ', '移行先のみ', '一致'])
        # the comparison as it was: the sheet of an action of the input tool
        self.assertTrue(book.sheetnames[5].startswith('アクション1_'))
        action_text = [cell for row in book[book.sheetnames[5]].iter_rows(values_only=True) for cell in row if cell]
        self.assertIn('■ 列の対応', action_text)
        summary = {row[0]: row for row in book['結果'].iter_rows(values_only=True) if row[0]}
        self.assertEqual((summary['データベース'][1:3], summary['行の特定方法'][1], summary['不一致'][1], summary['移行先のみ'][1], summary['移行元のみ'][1]),
                         (('legacy', 'cloud'), '同じ ID', '1', '1', str(len(self.area) - 2)))
        # a count leads to the sheet of its rows
        link = next(cell for row in book['結果'].iter_rows() for cell in row if cell.value == '不一致')
        self.assertEqual(link.hyperlink.location, "'不一致'!A1")
        sheet = book['不一致']
        head_row = next(index for index, row in enumerate(sheet.iter_rows(values_only=True), 1) if row[0] == 'No.')
        head = [cell.value for cell in sheet[head_row]]
        self.assertEqual(head, ['No.', '行 ID', '差分のある列', 'new_name\n（移行元）', 'new_name\n（移行先）'])
        row = sheet[head_row + 1]
        self.assertEqual((row[2].value, row[3].value, row[4].value), ('new_name', self.area[1]['new_name'], f'{self.area[1]["new_name"]}（改称）'))
        # the cells that differ are filled; the id beside them is not; every cell is a text
        self.assertEqual((row[3].fill.fgColor.rgb[-6:], row[4].fill.fgColor.rgb[-6:], row[1].fill.fill_type), (NOTE_FILL, NOTE_FILL, None))
        self.assertTrue(all(cell.data_type == 's' for cell in row))
        # into the export folder, downloaded by its id; in English too
        export = self.call('plugin/table-compare/result/excel', id=result['id'], language='en')
        down = self.call('plugin/table-compare/result/excel/download', exportId=export['exportId'])
        self.assertTrue(down['fileName'].startswith('Table comparison_エリアの比較'))
        import base64
        english = load_workbook(io.BytesIO(base64.b64decode(down['base64'])))
        self.assertEqual(english.sheetnames[:5], ['Result', 'Different', 'Only in the source', 'Only in the target', 'The same'])


class TestMechanism(CompareCase):
    def test_its_nodes_in_the_graph_of_its_host(self):
        comparison = self.comparison_make(name='Areas')
        unnamed = self.call('plugin/table-compare/create', name='')
        result = self.call('plugin/table-compare/run', id=comparison['id'], isWait=True)
        self.call('plugin/table-compare/result/keep', id=result['id'], name='Kept')
        graph = api_call('check-input/graph', {'project': self.project.root})['data']
        by_path = {node['path']: node for node in graph['nodeList']}
        base = '/check-input/plugin/table-compare'
        self.assertEqual((by_path[base]['kind'], by_path[base]['parent'], by_path[base]['text']), ('plugin.table-compare', '/check-input/plugin', '2 comparisons · 1 result kept'))
        node = by_path[f'{base}/comparison/{comparison["id"]}']
        self.assertEqual((node['kind'], node['parent'], node['label'], node['text']), ('plugin.table-compare.comparison', base, 'Areas', '1 column compared'))
        self.assertEqual(by_path[f'{base}/comparison/{unnamed["id"]}']['status'], 'failed')
        self.assertEqual((by_path[f'{base}/result']['isCollection'], by_path[f'{base}/result/{result["id"]}']['label'], by_path[f'{base}/result/{result["id"]}']['parent']), (True, 'Kept', f'{base}/result'))
        edge_set = {(edge['source'], edge['target'], edge['label']) for edge in graph['edgeList']}
        self.assertIn((f'{base}/comparison/{comparison["id"]}', '/database/legacy', 'reads'), edge_set)
        self.assertIn((f'{base}/comparison/{comparison["id"]}', '/database/cloud', 'reads'), edge_set)
        # renamed by their paths, as every resource
        for path, name in ((f'{base}/comparison/{comparison["id"]}', 'Areas, renamed'), (f'{base}/result/{result["id"]}', 'Kept, renamed')):
            self.assertEqual(api_call('resource/rename', {'project': self.project.root, 'path': path, 'name': name})['code'], 0)
        self.assertEqual((self.call('plugin/table-compare/get', id=comparison['id'])['name'], self.call('plugin/table-compare/result/get', id=result['id'])['name']), ('Areas, renamed', 'Kept, renamed'))

    # a host of the test is declared in this process (tests/backend_http.py)
    @in_process
    def test_two_instances_do_not_disturb_one_another(self):
        host_declare('compare-test-host', '/compare-test', ['table-compare'], is_single=False)
        try:
            def call(api_name: str, **param) -> dict:
                out = api_call(api_name, {'project': self.project.root, 'host': 'compare-test-host', **param})
                self.assertEqual(out['code'], 0, out)
                return out['data']
            one, two = (call('plugin/instance/create', plugin='table-compare')['id'] for _ in range(2))
            self.assertNotEqual(one, two)
            made = call('plugin/table-compare/create', instance=one, name='In the first')
            self.assertEqual([item['name'] for item in call('plugin/table-compare/home', instance=one)['comparisonList']], ['In the first'])
            self.assertEqual(call('plugin/table-compare/home', instance=two)['comparisonList'], [])
            self.assertNotEqual(api_call('plugin/table-compare/get', {'project': self.project.root, 'host': 'compare-test-host', 'instance': two, 'id': made['id']})['code'], 0)
            # each a folder of its own; one removed, the other is as it was; and the instance of another host knows neither
            self.assertTrue(os.path.isfile(self.project.path('plugin', 'compare-test-host', one, 'comparison', f'{made["id"]}.yaml')))
            call('plugin/table-compare/create', instance=two, name='In the second')
            call('plugin/instance/remove', instance=one)
            self.assertFalse(os.path.exists(self.project.path('plugin', 'compare-test-host', one)))
            self.assertEqual([item['name'] for item in call('plugin/table-compare/home', instance=two)['comparisonList']], ['In the second'])
            self.assertEqual(self.call('plugin/table-compare/home')['comparisonList'], [])
        finally:
            HOST_BY_ID.pop('compare-test-host', None)


if __name__ == '__main__':
    unittest.main()
