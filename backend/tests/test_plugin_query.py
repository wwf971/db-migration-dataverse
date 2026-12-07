"""The plugin Query (doc/dmt_impl_plugin_query.md): queries kept as files, a query made a FetchXML query
(SQL translated, FetchXML taken as it is), run on a database of the input workspace, its rows read by
page, a result kept with the query as it was, a database that is gone tolerated, a result as Excel."""
from __future__ import annotations

import base64
import io
import os
import shutil
import tempfile
import unittest

from openpyxl import load_workbook

from dmt.api.registry import api_call
from dmt.check_input.input_home import input_project
from dmt.core.resource import DatabaseStore
from dmt.plugins.query.query_run import column_key_list
from dmt.schema.database_object import DatabaseObject
from tests.test_plugin import local_databases_add, local_databases_forget

HOST = {'host': 'check-input', 'instance': 'query'}
SQL = "SELECT u.new_number, u.new_layout, p.new_name AS property FROM new_unit u JOIN new_property p ON u.new_propertyid = p.new_propertyid ORDER BY u.new_number"


class QueryCase(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix='dmt-plugin-query-test-')
        self.kept = {key: os.environ.get(key) for key in ('DMT_DATA_DIR', 'DMT_INPUT_DATA_DIR')}
        os.environ['DMT_DATA_DIR'] = os.path.join(self.base, 'data')
        os.environ.pop('DMT_INPUT_DATA_DIR', None)
        self.project = input_project()
        local_databases_add(self.project, 30)

    def tearDown(self):
        local_databases_forget(self.project)
        for key, value in self.kept.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.base, ignore_errors=True)

    def answer(self, api_name: str, **param) -> dict:
        # an api of the plugin is called for its instance; any other as it is
        return api_call(api_name, {'project': self.project.root, **(HOST if api_name.startswith('plugin/') else {}), **param})

    def call(self, api_name: str, **param) -> dict:
        out = self.answer(api_name, **param)
        self.assertEqual(out['code'], 0, out)
        return out['data']


class TestQuery(QueryCase):
    def test_a_query_is_made_at_once_and_kept_as_a_file(self):
        home = self.call('plugin/query/home')
        self.assertEqual((home['queryList'], [one['id'] for one in home['databaseList']], home['instance']['isWritten']), ([], ['legacy', 'cloud'], False))
        made = self.call('plugin/query/create')
        self.assertEqual((made['name'], made['language'], made['rowMax'], made['text']), ('Query 1', 'sql', 1000, home['textDefault']['sql']))
        self.assertTrue(os.path.isfile(self.project.path('plugin', 'check-input', 'query', 'query', f'{made["id"]}.yaml')))
        changed = self.call('plugin/query/update', id=made['id'], patch={'text': SQL, 'database': {'id': 'legacy'}, 'rowMax': 0, 'name': 'Units'})
        # the database is written as a reference: its id, the name it has now
        self.assertEqual((changed['database'], changed['databaseFound']['isFound'], changed['rowMax']), ({'type': 'database', 'id': 'legacy', 'name': 'legacy'}, True, 0))
        self.assertNotEqual(self.answer('plugin/query/update', id=made['id'], patch={'language': 'odata'})['code'], 0)
        self.assertNotEqual(self.answer('plugin/query/update', id=made['id'], patch={'database': {'id': 'nowhere'}})['code'], 0)
        copy = self.call('plugin/query/duplicate', id=made['id'])
        self.assertEqual((copy['name'], copy['text']), ('Units (copy)', SQL))
        graph = self.call('check-input/graph')
        by_path = {node['path']: node for node in graph['nodeList']}
        self.assertEqual((by_path[f'/check-input/plugin/query/query/{made["id"]}']['label'], by_path['/check-input/plugin/query']['text']), ('Units', '2 queries'))
        self.assertIn((f'/check-input/plugin/query/query/{made["id"]}', '/database/legacy', 'asks'), {(edge['source'], edge['target'], edge['label']) for edge in graph['edgeList']})
        # renamed by its path, as every resource
        self.call('resource/rename', path=f'/check-input/plugin/query/query/{made["id"]}', name='Units of Legacy')
        self.assertEqual(self.call('plugin/query/get', id=made['id'])['name'], 'Units of Legacy')
        self.call('plugin/query/remove', id=copy['id'])
        self.assertEqual(len(self.call('plugin/query/home')['queryList']), 1)

    def test_a_query_made_a_fetchxml_query(self):
        said = self.call('plugin/query/translate', query={'language': 'sql', 'text': SQL})
        self.assertTrue(said['isOk'])
        self.assertEqual([one['key'] for one in column_key_list(said['fetchXml'])], ['new_number', 'new_layout', 'property'])
        wrong = self.call('plugin/query/translate', query={'language': 'sql', 'text': 'SELECT new_number FROM new_unit HAVING COUNT(*) > 1'})
        self.assertFalse(wrong['isOk'])
        self.assertTrue(any(one['level'] == 'error' and one['line'] == 1 for one in wrong['problemList']))
        taken = self.call('plugin/query/translate', query={'language': 'fetchxml', 'text': '<fetch top="2"><entity name="new_unit"><all-attributes/></entity></fetch>'})
        self.assertEqual((taken['isOk'], taken['table']), (True, 'new_unit'))
        for text, why in (('<fetch><entity', 'not well formed'), ('<fetch/>', 'holding an <entity'), ('', 'empty')):
            bad = self.call('plugin/query/translate', query={'language': 'fetchxml', 'text': text})
            self.assertFalse(bad['isOk'])
            self.assertIn(why, bad['problemList'][0]['text'])
        # a query that is no query is not run, and says why
        refused = self.answer('plugin/query/run', query={'language': 'sql', 'text': 'SELECT FROM', 'database': {'id': 'legacy'}}, isWait=True)
        self.assertNotEqual(refused['code'], 0)
        self.assertIn('cannot be run', refused['message'])
        self.assertIn('choose the database', self.answer('plugin/query/run', query={'language': 'sql', 'text': SQL}, isWait=True)['message'])


class TestRun(QueryCase):
    def test_a_run_reads_rows_by_page_and_a_result_kept_freezes_the_query(self):
        DatabaseObject(self.project, 'legacy').scan_run('scan-all')
        query = self.call('plugin/query/create', name='Units', data={'text': SQL, 'database': {'id': 'legacy'}, 'rowMax': 0})
        result = self.call('plugin/query/run', id=query['id'], isWait=True)
        self.assertEqual((result['state'], result['isKept'], result['owner'], result['isMore']), ('done', False, query['id'], False))
        total = result['rowCount']
        self.assertGreater(total, 20)
        # its columns, in the order of the query, with what was read of each; the id of the row last
        self.assertEqual([one['key'] for one in result['columnList']], ['new_number', 'new_layout', 'property', 'new_unitid'])
        by_key = {one['key']: one for one in result['columnList']}
        self.assertEqual((by_key['new_layout']['type'], by_key['property']['table'], by_key['property']['column']), ('Picklist', 'new_property', 'new_name'))
        page = self.call('plugin/query/result/rows', id=result['id'], offset=5, limit=4)
        self.assertEqual((len(page['rowList']), page['offset'], page['total']), (4, 5, total))
        self.assertEqual(set(page['rowList'][0]['v']) >= {'new_number', 'new_layout', 'property', 'new_unitid'}, True)
        self.assertIn(page['rowList'][0]['t']['new_layout'], ('1K', '1LDK', '2LDK'))
        every = self.call('plugin/query/result/rows', id=result['id'], offset=0, limit=5000)['rowList']
        self.assertEqual([row['v']['new_number'] for row in every], sorted(row['v']['new_number'] for row in every))
        # run again: the result nobody kept is replaced
        again = self.call('plugin/query/run', id=query['id'], isWait=True)
        self.assertEqual([one['id'] for one in self.call('plugin/query/result/list', owner=query['id'])['resultList']], [again['id']])
        # kept: it stays, with the query as it was, whatever becomes of the query
        kept = self.call('plugin/query/result/keep', id=again['id'], name='Units on Monday')
        self.assertEqual((kept['isKept'], kept['name']), (True, 'Units on Monday'))
        self.call('plugin/query/update', id=query['id'], patch={'text': 'SELECT TOP 2 new_number FROM new_unit'})
        short = self.call('plugin/query/run', id=query['id'], isWait=True)
        self.assertEqual((short['rowCount'], [one['id'] for one in self.call('plugin/query/result/list', owner=query['id'], isKept=True)['resultList']]), (2, [again['id']]))
        self.call('plugin/query/remove', id=query['id'])
        still = self.call('plugin/query/result/get', id=again['id'])
        self.assertEqual((still['query']['text'], still['query']['name'], still['rowCount'], still['database']['name']), (SQL, 'Units', total, 'legacy'))
        self.assertEqual(self.call('plugin/query/result/rows', id=again['id'], offset=0, limit=3)['total'], total)
        # the result of the last run nobody kept went with the query
        self.assertEqual([one['id'] for one in self.call('plugin/query/result/list')['resultList']], [again['id']])
        graph = self.call('check-input/graph')
        self.assertEqual(next(node for node in graph['nodeList'] if node['path'] == f'/check-input/plugin/query/result/{again["id"]}')['label'], 'Units on Monday')
        self.call('plugin/query/result/remove', id=again['id'])
        self.assertNotEqual(self.answer('plugin/query/result/get', id=again['id'])['code'], 0)

    def test_a_run_reads_at_most_what_it_is_told(self):
        result = self.call('plugin/query/run', query={'language': 'fetchxml', 'text': '<fetch><entity name="new_unit"><attribute name="new_number"/></entity></fetch>', 'database': {'id': 'legacy'}, 'rowMax': 7}, isWait=True)
        self.assertEqual((result['state'], result['rowCount'], result['isMore'], result['owner']), ('done', 7, True, ''))
        # a query that names no column answers what its rows hold
        every = self.call('plugin/query/run', query={'language': 'sql', 'text': 'SELECT TOP 3 * FROM new_area', 'database': {'id': 'legacy'}}, isWait=True)
        self.assertEqual((every['rowCount'], every['isMore']), (3, False))
        self.assertIn('new_name', [one['key'] for one in every['columnList']])
        # what the database refuses is the state of the result, said
        failed = self.call('plugin/query/run', query={'language': 'fetchxml', 'text': '<fetch><entity name="new_unit"><attribute name="nothing"/></entity></fetch>', 'database': {'id': 'legacy'}}, isWait=True)
        self.assertEqual(failed['state'], 'failed')
        self.assertIn("doesn't contain attribute", failed['error'])

    def test_a_database_that_is_gone_is_tolerated(self):
        query = self.call('plugin/query/create', name='Units', data={'text': SQL, 'database': {'id': 'legacy'}})
        DatabaseStore(self.project).remove('legacy')
        read = self.call('plugin/query/get', id=query['id'])
        # the query is as it was, and says its database finds nothing
        self.assertEqual((read['text'], read['database']['name'], read['databaseFound']['isFound']), (SQL, 'legacy', False))
        self.assertEqual(next(node for node in self.call('check-input/graph')['nodeList'] if node['path'] == f'/check-input/plugin/query/query/{query["id"]}')['status'], 'warning')
        refused = self.answer('plugin/query/run', id=query['id'], isWait=True)
        self.assertNotEqual(refused['code'], 0)
        self.assertIn('not here any more', refused['message'])
        # pointed at another, it runs
        self.call('plugin/query/update', id=query['id'], patch={'database': {'id': 'cloud'}, 'text': 'SELECT TOP 1 new_name FROM new_area'})
        self.assertEqual(self.call('plugin/query/run', id=query['id'], isWait=True)['state'], 'done')

    def test_a_result_as_excel(self):
        query = self.call('plugin/query/create', name='=Units', data={'text': SQL, 'database': {'id': 'legacy'}, 'rowMax': 0, 'description': 'every unit with its property'})
        result = self.call('plugin/query/run', id=query['id'], isWait=True)
        exported = self.call('plugin/query/result/excel', id=result['id'], language='ja')
        file = self.call('plugin/query/result/excel/download', exportId=exported['exportId'])
        self.assertTrue(file['fileName'].endswith('.xlsx'))
        book = load_workbook(io.BytesIO(base64.b64decode(file['base64'])))
        self.assertEqual(book.sheetnames, ['クエリ', '結果', '保持値'])
        said = {row[0].value: row[1].value for row in book['クエリ'].iter_rows(min_row=4, max_row=14) if row[0].value}
        self.assertEqual((said['データベース'], said['行数'], said['説明']), ('legacy', str(result['rowCount']), 'every unit with its property'))
        # a name starting with = is a text, never a formula
        self.assertEqual((book['クエリ']['A1'].value, book['クエリ']['A1'].data_type), ('=Units', 's'))
        self.assertTrue(any(cell.value == SQL for row in book['クエリ'].iter_rows() for cell in row))
        sheet = book['結果']
        head_row = next(row[0].row for row in sheet.iter_rows() if row[0].value == 'No.')
        self.assertEqual([cell.value for cell in sheet[head_row]][:4], ['No.', 'new_number', 'new_layout', 'property'])
        first = [cell.value for cell in sheet[head_row + 1]]
        self.assertEqual((first[0], first[2] in ('1K', '1LDK', '2LDK')), ('1', True))
        self.assertEqual(sheet.max_row - head_row, result['rowCount'])
        self.assertEqual(sheet.freeze_panes, f'A{head_row + 1}')
        held = book['保持値']
        self.assertIn([cell.value for cell in held[next(row[0].row for row in held.iter_rows() if row[0].value == 'No.') + 1]][2], ('1', '2', '3'))
        english = self.call('plugin/query/result/excel', id=result['id'], language='en', path=os.path.join(self.base, 'out.xlsx'))
        self.assertEqual(load_workbook(english['path']).sheetnames, ['Query', 'Result', 'Values held'])


if __name__ == '__main__':
    unittest.main()
