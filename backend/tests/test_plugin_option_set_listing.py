"""The plugin Option set listing (plugins/option-set-listing/README.md): an option set scan result held by a database
written as an Excel workbook (a special export, never held), its rows, narrowed by an option set scope, of a scan
result named at a version, of one loaded from a file; what a scan result does not hold is refused; the workbook itself
(its language, its columns and their order, the Yes/No sets left out, where each set is used, long cells)."""
from __future__ import annotations

import base64
import importlib
import io
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from openpyxl import load_workbook

from dmt.api.registry import api_call
from dmt.kind.kind_declare import kind_set, kind_set_reset
from dmt.schema.database_object import DatabaseObject
from tests.backend_http import in_process
from tests.fixture import ExampleProject

PLUGIN = {'kind': 'option-set-listing', 'id': 'option-set-listing'}
TYPE_SCAN = 'dmt.option-set-scan/1'


CHOICES = [
    {'name': 'local_status', 'isGlobal': False, 'displayName': 'Local status', 'optionList': [{'value': 0, 'label': 'New'}]},
    {'name': '=global', 'isGlobal': True, 'displayName': 'Global status', 'displayNameByLanguage': {'1041': '\u72b6\u614b'},
     'optionList': [{'value': -1, 'label': 'Unknown', 'labelByLanguage': {'1041': '\u4e0d\u660e'}}]},
]
USE = {'table': 'account', 'tableDisplayName': 'Account', 'column': 'status', 'columnDisplayName': 'Status'}
ALL = {'scope': 'all', 'columns': False}


def plugin_module(name: str):
    """a module of the plugin's own folder (the folder its declaration names: where a host of it would find it)"""
    kind = kind_set().get(PLUGIN['kind'])
    folder = os.path.join(kind['dir'], kind['implement']['python']['path'])
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return importlib.import_module(name)


def workbook_bytes(*given, **more):
    return plugin_module('option_set_workbook').workbook_bytes(*given, **more)


def rows_of(data: bytes):
    import openpyxl
    sheet = openpyxl.load_workbook(io.BytesIO(data)).active
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


class TestOptionSetListing(unittest.TestCase):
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

    def scan(self, **param):
        DatabaseObject(self.project, 'legacy').scan_run('scan-choice-list', param=param or None)
        return next(one['ref'] for one in self.call('item/find', type=TYPE_SCAN)['itemList'] if one['ref']['resource']['id'] == 'legacy')

    def test_workbook_of_what_a_database_holds(self):
        ref = self.scan(scope='all', columns=True)
        listed = self.call('export/list', type=TYPE_SCAN)['exportList']
        self.assertEqual([(one['kind'], one['id']) for one in listed], [('option-set-listing', 'workbook')])
        param = {'language': 'ja', 'columns': ['displayName', 'name', 'type', 'values', 'usageTable', 'usageColumn']}
        answer = self.call('export/run', resource=PLUGIN, export='workbook', item=ref, param=param)
        self.assertEqual(answer['fileName'], 'option-sets-legacy.xlsx')
        rows = rows_of(base64.b64decode(answer['base64']))
        listed = self.call('item/read', resource=ref['resource'], item=ref['item'])['data']['itemList']
        self.assertEqual(rows[0], ['表示名', '論理名', '種類', '整数値とラベル', '使用箇所：テーブル', '使用箇所：列'])
        self.assertEqual(sorted(dict.fromkeys(row[1] for row in rows[1:] if row[1])), sorted(one['name'] for one in listed))
        self.assertEqual(answer['summary']['optionSetCount'], len(listed))
        self.assertEqual(answer['summary']['scan'], {'scope': 'all', 'columns': True})
        # it makes no item of its own: nothing held, a record of what it wrote
        self.assertEqual(self.call('item/list', resource=PLUGIN)['itemList'], [])
        record = self.call('export/record/list', resource=PLUGIN)['recordList'][0]
        self.assertEqual((record['item']['resource']['kind'], record['item']['item'], record['state']), ('database', 'choice-list', 'found'))

    def test_scope_and_refusals(self):
        ref = self.scan(scope='all', columns=True)
        name_list = [one['name'] for one in self.call('item/read', resource=ref['resource'], item=ref['item'])['data']['itemList']]
        made = self.call('scope/create', holder='legacy', type='choice', name='Two', itemList=name_list[:2])['scope']
        scope = next(one['ref'] for one in self.call('item/find', type='dmt.option-set-scope/1')['itemList'] if one['ref']['item'] == f'scope.{made["id"]}')
        answer = self.call('export/run', resource=PLUGIN, export='workbook', item=ref, input={'scope': scope})
        self.assertEqual(answer['summary']['optionSetCount'], 2)
        self.assertEqual(answer['summary']['choiceScope']['name'], 'Two')
        self.assertEqual(answer['record']['inputList'][0]['name'], 'scope')
        self.assertIn('groups are of a scope', self.refused('export/run', resource=PLUGIN, export='workbook', item=ref, param={'groupList': ['x']}))
        self.assertIn('is no option set scope', self.refused('export/run', resource=PLUGIN, export='workbook', item=ref, input={'scope': {**scope, 'item': 'choice-list'}}))
        self.assertIn('is no option set scan result', self.refused('export/run', resource=PLUGIN, export='workbook', item={**ref, 'item': 'table-list'}))
        # what the scan result does not hold is refused, never written empty
        ref = self.scan()
        self.assertIn('global option sets only', self.refused('export/run', resource=PLUGIN, export='workbook', item=ref, param={'kinds': ['global', 'local']}))
        self.assertIn('did not record', self.refused('export/run', resource=PLUGIN, export='workbook', item=ref, param={'columns': ['name', 'usageTable']}))

    def test_of_a_scan_result_loaded_from_a_file(self):
        ref = self.scan(scope='all', columns=True)
        path = os.path.join(self.project.root, 'option-sets.json')
        self.call('item/file', resource=ref['resource'], item=ref['item'], to=path)
        loaded = self.call('item/load', resource=PLUGIN, file=path)['item']
        self.assertEqual((loaded['type'], loaded['origin']['by']), (TYPE_SCAN, 'file'))
        from_file = self.call('export/run', resource=PLUGIN, export='workbook', item=loaded['ref'])
        from_database = self.call('export/run', resource=PLUGIN, export='workbook', item=ref)
        self.assertEqual(rows_of(base64.b64decode(from_file['base64'])), rows_of(base64.b64decode(from_database['base64'])))
        self.call('item/remove', resource=PLUGIN, item=loaded['id'])
        records = self.call('export/record/list', resource=PLUGIN)['recordList']
        self.assertEqual(sorted(one['state'] for one in records), ['found', 'gone'])


# the driver of its scans is patched here: answered in this process whatever DMT_TEST_BACKEND says
@in_process
class TestOptionSetWorkbook(unittest.TestCase):
    def setUp(self):
        kind_set_reset()
        self.example = ExampleProject(row_count=1, is_snapshot=False)
        self.addCleanup(self.example.close)
        self.project = self.example.project

    call = TestOptionSetListing.call
    refused = TestOptionSetListing.refused

    def scan(self, choices, param=ALL):
        driver = SimpleNamespace(method='local', connection={}, who_am_i=lambda: {}, close=Mock(), choice_all_list=Mock(return_value=choices))
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            return self.call('database/action/run', id='legacy', action='scan-choice-list', param=param)

    def ref(self, version=''):
        found = next(one['ref'] for one in self.call('item/find', type=TYPE_SCAN)['itemList'] if one['ref']['resource']['id'] == 'legacy')
        return {**found, **({'version': version} if version else {})}

    def export(self, ref, **param):
        return self.call('export/run', resource=PLUGIN, export='workbook', item=ref, param=param)

    def test_a_scan_result_named_at_a_version_is_written_as_it_was_scanned_and_nothing_is_read_from_the_database(self):
        first = self.scan(CHOICES)
        self.scan([dict(CHOICES[0], displayName='Changed')])
        with_columns = self.scan([dict(one, usageList=[USE]) for one in CHOICES], {'scope': 'all', 'columns': True})
        global_only = self.scan([dict(one, usageList=[USE]) for one in CHOICES], {'scope': 'global', 'columns': True})
        with patch.object(DatabaseObject, '_driver', side_effect=AssertionError('a workbook reads nothing from the database')):
            answer = self.export(self.ref(first['version']))
            # what a version does not hold is refused: its columns, the local sets of a global scan
            self.assertIn('did not record', self.refused('export/run', resource=PLUGIN, export='workbook', item=self.ref(first['version']), param={'columns': ['name', 'usageColumn']}))
            self.assertIn('global option sets only', self.refused('export/run', resource=PLUGIN, export='workbook', item=self.ref(global_only['version']), param={'kinds': ['global', 'local']}))
            used = self.export(self.ref(with_columns['version']), columns=['name', 'usageTable', 'usageColumn'])
        self.assertEqual((answer['summary']['scan'], answer['record']['item']['version']), (ALL, first['version']))
        book = load_workbook(io.BytesIO(base64.b64decode(answer['base64'])))
        sheet = book.active
        self.assertEqual(list(sheet.values), [
            ('Display name', 'Logical name', 'Type', 'Values and labels'),
            ('Global status', '=global', 'Global', '-1: Unknown'),
            ('Local status', 'local_status', 'Local', '0: New'),
        ])
        self.assertEqual(sheet['A2'].data_type, 's')
        self.assertIn('item=choice-list', book.properties.description)
        self.assertEqual(sheet.freeze_panes, 'A2')
        self.assertEqual(sheet.auto_filter.ref, 'A1:D3')
        self.assertEqual(rows_of(base64.b64decode(used['base64']))[1], ['=global', 'Account(account)', 'Status(status)'])
        self.assertIn('keeps no version', self.refused('export/run', resource=PLUGIN, export='workbook', item=self.ref('gone')))

    def test_language_filter_column_order_and_invalid_input(self):
        data, count, _ = workbook_bytes(CHOICES, 'ja', ['values', 'displayName', 'type'], ['global'])
        self.assertEqual(count, 1)
        sheet = load_workbook(io.BytesIO(data)).active
        self.assertEqual(tuple(sheet.values)[1], ('-1: \u4e0d\u660e', '\u72b6\u614b', '\u30b0\u30ed\u30fc\u30d0\u30eb'))
        self.assertEqual(sheet['A1'].value, '\u6574\u6570\u5024\u3068\u30e9\u30d9\u30eb')
        self.scan(CHOICES)
        for param in ({'columns': []}, {'columns': ['name', 'name']}, {'kinds': []}, {'language': 'xx'}, {'refresh': True}, {'excludeBoolean': 'yes'}):
            self.refused('export/run', resource=PLUGIN, export='workbook', item=self.ref(), param=param)

    def test_the_name_chosen_for_the_file_is_kept_and_unsafe_names_are_refused(self):
        self.scan(CHOICES)
        for name, expected in (('Option sets 2026', 'Option sets 2026.xlsx'), ('\u9078\u629e\u80a2.XLSX', '\u9078\u629e\u80a2.XLSX')):
            self.assertEqual(self.export(self.ref(), fileName=name)['fileName'], expected)
        self.assertEqual([one['fileName'] for one in self.call('export/record/list', resource=PLUGIN)['recordList']][::-1], ['Option sets 2026.xlsx', '\u9078\u629e\u80a2.XLSX'])
        for name in ('', '   ', 'a/b', 'a\\b', 'a:b', 'what?', 'CON', 'con.xlsx', 'trailing.', 'x' * 200, 3):
            self.refused('export/run', resource=PLUGIN, export='workbook', item=self.ref(), param={'fileName': name})

    def test_yes_no_sets_are_excluded_on_request_by_recorded_type_or_legacy_values(self):
        two = [{'value': 0, 'label': 'No'}, {'value': 1, 'label': 'Yes'}]
        choices = [
            {'name': 'account_flag', 'isGlobal': False, 'isBoolean': True, 'optionList': two},
            {'name': 'account_pick01', 'isGlobal': False, 'isBoolean': False, 'optionList': two},
            {'name': 'legacy_flag', 'isGlobal': False, 'optionList': two},
            {'name': 'account_statecode', 'isGlobal': False, 'optionList': [{'value': 1, 'label': 'Inactive'}, {'value': 0, 'label': 'Active'}]},
            {'name': 'legacy_pick', 'isGlobal': False, 'optionList': [{'value': 0, 'label': 'A'}, {'value': 1, 'label': 'B'}, {'value': 2, 'label': 'C'}]},
        ]
        names = lambda data: [row[1] for row in list(load_workbook(io.BytesIO(data)).active.values)[1:]]  # noqa: E731
        kept = ['account_flag', 'account_pick01', 'account_statecode', 'legacy_flag', 'legacy_pick']
        self.assertEqual(names(workbook_bytes(choices)[0]), kept)
        data, count, _ = workbook_bytes(choices, exclude_boolean=True)
        self.assertEqual(names(data), ['account_pick01', 'account_statecode', 'legacy_pick'])
        self.assertEqual(count, 3)
        self.scan(choices)
        self.assertEqual(self.export(self.ref(), excludeBoolean=True)['summary']['optionSetCount'], 3)
        self.assertEqual(self.export(self.ref())['summary']['optionSetCount'], 5)

    def test_used_in_lists_each_table_and_column_in_the_chosen_language(self):
        use = lambda table, table_name, column, column_name, ja=None: {
            'table': table, 'tableDisplayName': table_name, 'column': column, 'columnDisplayName': column_name,
            **({'columnDisplayNameByLanguage': {'1041': ja}} if ja else {})}
        choices = [
            {'name': 'g_status', 'isGlobal': True, 'optionList': [{'value': 1, 'label': 'A'}],
             'usageList': [use('account', 'Account', 'status', 'Status', '\u72b6\u614b'), use('contact', '', 'state', 'State')]},
            {'name': 'account_kind', 'isGlobal': False, 'optionList': [{'value': 1, 'label': 'A'}],
             'usageList': [use('account', 'Account', 'kind', 'Kind')]},
            {'name': 'unused', 'isGlobal': True, 'optionList': [{'value': 1, 'label': 'A'}], 'usageList': []},
        ]
        rows = list(load_workbook(io.BytesIO(workbook_bytes(choices, 'en', ['name', 'usageTable', 'usageColumn'])[0])).active.values)
        self.assertEqual(rows[1:], [('g_status', 'Account(account)\ncontact', 'Status(status)\nState(state)'),
                                    ('unused', None, None), ('account_kind', 'Account(account)', 'Kind(kind)')])
        rows = list(load_workbook(io.BytesIO(workbook_bytes(choices[:1], 'ja', ['usageColumn'])[0])).active.values)
        self.assertEqual(rows[1][0].split('\n')[0], '\u72b6\u614b(status)')
        # a long name is never broken: the column is as wide as the longest use, and each use is one line
        long_table = '\u62db\u5f85\u72b6\u306e\u5f15\u304d\u63db\u3048' * 3
        wide = [dict(choices[0], usageList=[use('adx_inviteredemption', long_table, 'deliveryprioritycode', '\u914d\u4fe1\u306e\u512a\u5148\u5ea6')])]
        sheet = load_workbook(io.BytesIO(workbook_bytes(wide, 'en', ['usageTable', 'usageColumn'])[0])).active
        self.assertEqual(sheet['A2'].value, f'{long_table}(adx_inviteredemption)')
        self.assertGreaterEqual(sheet.column_dimensions['A'].width, 2 * len(long_table) + len('(adx_inviteredemption)'))
        self.assertEqual(sheet.row_dimensions[2].height, 20)
        # a set used by more columns than a row holds continues on the next rows, table and column lines in step
        many = [dict(choices[0], usageList=[use(f't{n:03}', '', f'c{n:03}', '') for n in range(60)])]
        rows = list(load_workbook(io.BytesIO(workbook_bytes(many, 'en', ['name', 'usageTable', 'usageColumn', 'values'])[0])).active.values)[1:]
        self.assertEqual(len(rows), 3)
        self.assertEqual([row[0] for row in rows], ['g_status'] * 3)
        self.assertEqual(sum(len(row[1].split('\n')) for row in rows), 60)
        self.assertTrue(all([line[1:] for line in row[1].split('\n')] == [line[1:] for line in row[2].split('\n')] for row in rows))
        self.assertEqual([row[3] for row in rows], ['1: A', None, None])

    def test_long_multilingual_cells_continue_without_truncation_and_fit_excel_height_limit(self):
        label = '\u9078\u629eWM' * 10000
        choices = [dict(CHOICES[0], optionList=[{'value': 0, 'label': label}])]
        data, count, rows = workbook_bytes(choices)
        sheet = load_workbook(io.BytesIO(data)).active
        self.assertEqual(count, 1)
        self.assertGreater(rows, 1)
        combined = ''.join((row[3].value or '').replace('\n', '') for row in list(sheet.rows)[1:])
        self.assertEqual(combined, '0: ' + label)
        for row in list(sheet.rows)[1:]:
            lines = max(len((cell.value or '').split('\n')) for cell in row)
            height = sheet.row_dimensions[row[0].row].height
            self.assertEqual(height, lines * 16 + 4)
            self.assertLessEqual(height, 409)
            self.assertTrue(all(cell.alignment.wrap_text and len(cell.value or '') <= 32767 for cell in row))

    def test_normal_wrapping_preserves_copyable_logical_names_and_labels(self):
        name = 'organization_table_' + 'option_field_' * 5
        label = 'A label that wraps over multiple lines. ' * 4
        data, _, rows = workbook_bytes([dict(CHOICES[0], name=name, optionList=[{'value': 0, 'label': label}])])
        sheet = load_workbook(io.BytesIO(data)).active
        self.assertEqual(rows, 1)
        self.assertEqual(sheet['B2'].value, name)
        self.assertEqual(sheet['D2'].value, '0: ' + label)
        self.assertGreater(sheet.row_dimensions[2].height, 20)


if __name__ == '__main__':
    unittest.main()
