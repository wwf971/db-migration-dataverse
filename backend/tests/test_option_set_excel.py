from __future__ import annotations

import base64
import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from openpyxl import load_workbook

from tests.backend_http import in_process
from dmt.api.registry import ApiContext, api_call
from dmt.core.error import DmtError
from dmt.driver.base import DriverError
from dmt.driver.webapi import WebApiDriver
from dmt.plugins.option_set_excel import KIND_EARLIER, SCAN, workbook_bytes
from dmt.schema.database_object import DatabaseObject, KIND_CHOICE_LIST
from tests.fixture import ExampleProject


CHOICES = [
    {'name': 'local_status', 'isGlobal': False, 'displayName': 'Local status', 'optionList': [{'value': 0, 'label': 'New'}]},
    {'name': '=global', 'isGlobal': True, 'displayName': 'Global status', 'displayNameByLanguage': {'1041': '\u72b6\u614b'},
     'optionList': [{'value': -1, 'label': 'Unknown', 'labelByLanguage': {'1041': '\u4e0d\u660e'}}]},
]
USE = {'table': 'account', 'tableDisplayName': 'Account', 'column': 'status', 'columnDisplayName': 'Status'}
ALL = {'scope': 'all', 'columns': False}


class TestOptionSetExcel(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=1, is_snapshot=False)
        self.addCleanup(self.example.close)
        self.project = self.example.project

    def call(self, name, **param):
        out = api_call(name, param, ApiContext(self.project.root))
        self.assertEqual(out['code'], 0, out)
        return out['data']

    # its driver is patched here: answered in this process whatever DMT_TEST_BACKEND says (tests/backend_http.py)
    @in_process
    def scan(self, choices, param=ALL):
        driver = SimpleNamespace(method='local', connection={}, who_am_i=lambda: {}, close=Mock(),
                                 choice_all_list=Mock(return_value=choices))
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            result = self.call('database/action/run', id='legacy', action=SCAN, param=param)
        driver.close.assert_called_once()
        return result

    def test_one_scan_with_parameters_tags_each_version_and_only_versions_with_columns_export_used_in(self):
        first = self.scan(CHOICES)
        self.scan([dict(CHOICES[0], displayName='Changed')])
        with_columns = self.scan([dict(one, usageList=[USE]) for one in CHOICES], {'scope': 'all', 'columns': True})
        global_only = self.scan([dict(one, usageList=[USE]) for one in CHOICES], {'scope': 'global', 'columns': True})
        setup = self.call('option-set-excel/input', id='legacy')
        self.assertEqual([(one['scope'], one['columns'], one['note'].split(' ')[-1]) for one in setup['versionList']], [
            ('global', True, '-global-cols'), ('all', True, '-all-cols'), ('all', False, '-all-nocols'), ('all', False, '-all-nocols')])
        self.assertEqual(setup['versionList'][0]['versionId'], global_only['version'])
        stored = DatabaseObject(self.project, 'legacy').name_list_get(KIND_CHOICE_LIST)
        self.assertEqual([one['name'] for one in stored['itemList']], ['=global'])
        self.assertEqual(stored['scan'], {'scope': 'global', 'columns': True})
        with patch.object(DatabaseObject, '_driver', side_effect=AssertionError('offline export must not connect')):
            reply = self.call('message/send', kind='database.option-sets.export', target='/database/legacy',
                              param={'version': first['version']})['reply']
            for param in ({'version': first['version'], 'columns': ['name', 'usageColumn']},
                          {'version': global_only['version'], 'kinds': ['global', 'local']}):
                out = api_call('option-set-excel/export', {'id': 'legacy', **param}, ApiContext(self.project.root))
                self.assertNotEqual(out['code'], 0, param)
            used = self.call('option-set-excel/export', id='legacy', version=with_columns['version'], columns=['name', 'usageTable', 'usageColumn'])
        self.assertEqual(reply['status'], 'ok', reply)
        result = reply['content'][0]['data']
        self.assertEqual((result['version'], result['scan']), (first['version'], ALL))
        self.assertNotIn('base64', result)
        download = self.call('option-set-excel/download', exportId=result['exportId'])
        book = load_workbook(io.BytesIO(base64.b64decode(download['base64'])))
        sheet = book.active
        self.assertEqual(list(sheet.values), [
            ('Display name', 'Logical name', 'Type', 'Values and labels'),
            ('Global status', '=global', 'Global', '-1: Unknown'),
            ('Local status', 'local_status', 'Local', '0: New'),
        ])
        self.assertEqual(result['fileName'], download['fileName'])
        self.assertEqual(sheet['A2'].data_type, 's')
        self.assertIn(first['version'], book.properties.description)
        self.assertEqual(sheet.freeze_panes, 'A2')
        self.assertEqual(sheet.auto_filter.ref, 'A1:D3')
        rows = list(load_workbook(io.BytesIO(base64.b64decode(self.call('option-set-excel/download', exportId=used['exportId'])['base64']))).active.values)
        self.assertEqual(rows[1], ('=global', 'Account(account)', 'Status(status)'))

    def test_scan_parameters_are_checked_and_said_in_the_reply(self):
        for action, param in (('scan-choice-list', {'scope': 'local'}), ('scan-choice-list', {'columns': 'yes'}),
                              ('scan-choice-list', {'other': 1}), ('scan-table-list', {'scope': 'all'})):
            with patch.object(DatabaseObject, '_driver', side_effect=AssertionError('validate before connecting')):
                out = api_call('database/action/run', {'id': 'legacy', 'action': action, 'param': param}, ApiContext(self.project.root))
            self.assertNotEqual(out['code'], 0, param)
        driver = SimpleNamespace(method='local', connection={}, who_am_i=lambda: {}, close=Mock(),
                                 choice_all_list=Mock(return_value=CHOICES))
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            reply = self.call('message/send', kind='database.scan', target='/database/legacy',
                              param={'action': SCAN, 'param': {'scope': 'all', 'columns': True}})['reply']
        fields = {one['label']: one['value'] for one in reply['content'][0]['itemList']}
        self.assertEqual(fields['Parameters'], 'Global and local, with table columns (-all-cols)')

    @in_process
    def test_explicit_refresh_exports_new_version_and_failures_do_not_export_stale_data(self):
        first = self.scan(CHOICES)
        driver = SimpleNamespace(method='local', connection={}, who_am_i=lambda: {}, close=Mock())

        def read(progress):
            with self.assertRaises(DmtError):
                DatabaseObject(self.project, 'legacy').scan_run(SCAN)
            progress('table')
            return [CHOICES[0]]

        driver.choice_all_list = Mock(side_effect=read)
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            result = self.call('option-set-excel/export', id='legacy', version=first['version'], refresh=True)
        self.assertNotEqual(result['version'], first['version'])
        self.assertEqual((result['optionSetCount'], result['scan']), (1, ALL))
        driver.choice_all_list.assert_called_once()
        driver.choice_all_list.side_effect = DriverError('scan failed')
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            failed = self.call('message/send', kind='database.option-sets.export', target='/database/legacy', param={'refresh': True})['reply']
        self.assertEqual(failed['status'], 'error')
        self.assertIn('scan failed', failed['content'][0]['text'])
        self.assertEqual(len(self.call('option-set-excel/input', id='legacy')['versionList']), 2)
        self.assertIsNone(self.call('database/action/progress', id='legacy')['progress'])

    @in_process
    def test_versions_saved_before_scans_had_parameters_are_read_as_what_they_were(self):
        known = DatabaseObject(self.project, 'legacy')
        legacy = {key: value for key, value in CHOICES[1].items() if key != 'isGlobal'}
        with patch('dmt.schema.database_object.choice_scan_tag', return_value=''):
            known.name_list_write(KIND_CHOICE_LIST, [legacy], {'method': 'local'})
        known.name_list_write(KIND_EARLIER, CHOICES, {'method': 'local'})
        known.name_list_write(KIND_EARLIER, [dict(one, usageList=[USE]) for one in CHOICES], {'method': 'local'})
        setup = self.call('option-set-excel/input', id='legacy')
        self.assertEqual([(one['itemKey'], one['scope'], one['columns']) for one in setup['versionList']], [
            (KIND_EARLIER, 'all', True), (KIND_EARLIER, 'all', False), (KIND_CHOICE_LIST, 'global', False)])
        old_global = setup['versionList'][2]['versionId']
        with patch.object(DatabaseObject, '_driver', side_effect=AssertionError('saved export must be offline')):
            result = self.call('option-set-excel/export', id='legacy', version=old_global)
            earlier = self.call('option-set-excel/export', id='legacy', itemKey=KIND_EARLIER, version=setup['versionList'][0]['versionId'],
                                columns=['name', 'type', 'usageTable'])
            for params in ({'version': old_global, 'kinds': ['global', 'local']}, {'version': old_global, 'columns': ['usageTable']},
                           {'itemKey': KIND_EARLIER, 'version': old_global}, {'itemKey': 'table-list'}):
                out = api_call('option-set-excel/export', {'id': 'legacy', **params}, ApiContext(self.project.root))
                self.assertNotEqual(out['code'], 0, params)
        self.assertEqual((result['itemKey'], result['optionSetCount'], result['scan']), (KIND_CHOICE_LIST, 1, {'scope': 'global', 'columns': False}))
        sheet = load_workbook(io.BytesIO(base64.b64decode(self.call('option-set-excel/download', exportId=result['exportId'])['base64']))).active
        self.assertEqual(list(sheet.values)[1], ('Global status', '=global', 'Global', '-1: Unknown'))
        self.assertEqual(earlier['optionSetCount'], 2)

    @in_process
    def test_refresh_scans_only_what_the_export_needs(self):
        driver = SimpleNamespace(method='local', connection={}, who_am_i=lambda: {}, close=Mock(),
                                 choice_global_list=Mock(return_value=[CHOICES[1]]),
                                 choice_all_list=Mock(return_value=[dict(one, usageList=[USE]) for one in CHOICES]))
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            result = self.call('option-set-excel/export', id='legacy', kinds=['global'], refresh=True)
        driver.choice_global_list.assert_called_once()
        driver.choice_all_list.assert_not_called()
        known = DatabaseObject(self.project, 'legacy')
        self.assertEqual(result['version'], known.item_version_list(KIND_CHOICE_LIST)[0]['versionId'])
        self.assertEqual(result['scan'], {'scope': 'global', 'columns': False})
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            result = self.call('option-set-excel/export', id='legacy', kinds=['global'], columns=['name', 'usageTable', 'usageColumn'], refresh=True)
        driver.choice_all_list.assert_called_once()
        self.assertEqual((result['scan'], result['optionSetCount']), ({'scope': 'global', 'columns': True}, 1))

    def test_language_filter_column_order_and_invalid_input(self):
        data, count, _ = workbook_bytes(CHOICES, 'ja', ['values', 'displayName', 'type'], ['global'])
        self.assertEqual(count, 1)
        sheet = load_workbook(io.BytesIO(data)).active
        self.assertEqual(tuple(sheet.values)[1], ('-1: \u4e0d\u660e', '\u72b6\u614b', '\u30b0\u30ed\u30fc\u30d0\u30eb'))
        self.assertEqual(sheet['A1'].value, '\u6574\u6570\u5024\u3068\u30e9\u30d9\u30eb')
        for params in ({'columns': []}, {'columns': ['name', 'name']}, {'kinds': []}, {'language': 'xx'}, {'refresh': 'false'}):
            with patch.object(DatabaseObject, '_driver', side_effect=AssertionError('validate before connecting')):
                out = api_call('option-set-excel/export', {'id': 'legacy', **params}, ApiContext(self.project.root))
            self.assertNotEqual(out['code'], 0)
        self.scan(CHOICES)
        for name, param in [('option-set-excel/export', {'id': 'legacy', 'version': '..\\item'}),
                            ('option-set-excel/download', {'exportId': '..\\item'})]:
            self.assertNotEqual(api_call(name, param, ApiContext(self.project.root))['code'], 0)

    def test_chosen_file_name_is_kept_for_repeat_downloads_and_unsafe_names_are_rejected(self):
        self.scan(CHOICES)
        for name, expected in (('Option sets 2026', 'Option sets 2026.xlsx'), ('\u9078\u629e\u80a2.XLSX', '\u9078\u629e\u80a2.XLSX')):
            result = self.call('option-set-excel/export', id='legacy', fileName=name)
            self.assertEqual(result['fileName'], expected)
            self.assertEqual(self.call('option-set-excel/download', exportId=result['exportId'])['fileName'], expected)
        for name in ('', '   ', 'a/b', 'a\\b', 'a:b', 'what?', 'CON', 'con.xlsx', 'trailing.', 'x' * 200, 3):
            with patch.object(DatabaseObject, '_driver', side_effect=AssertionError('validate before connecting')):
                out = api_call('option-set-excel/export', {'id': 'legacy', 'fileName': name, 'refresh': True}, ApiContext(self.project.root))
            self.assertNotEqual(out['code'], 0, name)

    def test_yes_no_sets_are_excluded_on_request_by_recorded_type_or_legacy_values(self):
        two = [{'value': 0, 'label': 'No'}, {'value': 1, 'label': 'Yes'}]
        choices = [
            {'name': 'account_flag', 'isGlobal': False, 'isBoolean': True, 'optionList': two},
            {'name': 'account_pick01', 'isGlobal': False, 'isBoolean': False, 'optionList': two},
            {'name': 'legacy_flag', 'isGlobal': False, 'optionList': two},
            {'name': 'account_statecode', 'isGlobal': False, 'optionList': [{'value': 1, 'label': 'Inactive'}, {'value': 0, 'label': 'Active'}]},
            {'name': 'legacy_pick', 'isGlobal': False, 'optionList': [{'value': 0, 'label': 'A'}, {'value': 1, 'label': 'B'}, {'value': 2, 'label': 'C'}]},
        ]
        names = lambda data: [row[1] for row in list(load_workbook(io.BytesIO(data)).active.values)[1:]]
        kept = ['account_flag', 'account_pick01', 'account_statecode', 'legacy_flag', 'legacy_pick']
        self.assertEqual(names(workbook_bytes(choices)[0]), kept)
        data, count, _ = workbook_bytes(choices, exclude_boolean=True)
        self.assertEqual(names(data), ['account_pick01', 'account_statecode', 'legacy_pick'])
        self.assertEqual(count, 3)
        self.scan(choices)
        result = self.call('option-set-excel/export', id='legacy', excludeBoolean=True)
        self.assertEqual(result['optionSetCount'], 3)
        self.assertEqual(self.call('option-set-excel/export', id='legacy')['optionSetCount'], 5)
        out = api_call('option-set-excel/export', {'id': 'legacy', 'excludeBoolean': 'yes'}, ApiContext(self.project.root))
        self.assertNotEqual(out['code'], 0)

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

    def test_local_driver_scans_with_each_parameter(self):
        full = self.call('database/action/run', id='legacy', action=SCAN, param={'scope': 'all', 'columns': True})
        self.assertEqual(full['kind'], KIND_CHOICE_LIST)
        self.assertGreater(full['count'], 0)
        self.assertTrue(self.call('database/choice/list', id='legacy')['choiceList'])
        detail = self.call('database/item/get', id='legacy', key=KIND_CHOICE_LIST, version=full['version'])
        self.assertEqual(detail['version'], full['version'])
        items = DatabaseObject(self.project, 'legacy').name_list_get(KIND_CHOICE_LIST)['itemList']
        self.assertTrue(all('usageList' in one for one in items))
        self.assertTrue(any(one['usageList'] for one in items))
        quick = self.call('database/action/run', id='legacy', action=SCAN)
        items = DatabaseObject(self.project, 'legacy').name_list_get(KIND_CHOICE_LIST)['itemList']
        self.assertEqual(quick['param'], {'scope': 'global', 'columns': False})
        self.assertTrue(all(one['isGlobal'] and 'usageList' not in one for one in items))


class TestCompleteWebApiChoices(unittest.TestCase):
    def test_unused_globals_local_boolean_and_all_saved_label_languages(self):
        driver = WebApiDriver({'url': 'https://example.invalid', 'auth': {'kind': 'none'}}, lambda _: None)
        self.addCleanup(driver.close)
        labels = {'LocalizedLabels': [{'LanguageCode': 1033, 'Label': 'No'}, {'LanguageCode': 1041, 'Label': '\u3044\u3044\u3048'}]}

        def get_all(query):
            if query == 'GlobalOptionSetDefinitions':
                return [{'Name': 'unused_global', 'Options': [{'Value': 0, 'Label': labels}]},
                        {'Name': 'shared_global', 'IsGlobal': True, 'Options': [{'Value': 1, 'Label': labels}]}]
            if 'BooleanAttributeMetadata?' in query:
                return [{'LogicalName': 'flag', 'DisplayName': labels, 'OptionSet': {
                    'FalseOption': {'Value': 0, 'Label': labels}, 'TrueOption': {'Value': 1, 'Label': labels}}}]
            if 'PicklistAttributeMetadata?' in query and 'MultiSelect' not in query:
                return [{'LogicalName': 'category', 'OptionSet': {'Name': 'local_category', 'Options': [{'Value': 5, 'Label': labels}]}},
                        {'LogicalName': 'shared', 'DisplayName': labels, 'OptionSet': {'Name': 'shared_global', 'IsGlobal': True, 'Options': []}}]
            return []

        progress = Mock()
        with patch.object(driver, '_definition_list', return_value=[{'LogicalName': 'account', 'DisplayName': labels}]), \
                patch.object(driver, 'get_all', side_effect=get_all) as requests:
            choices = driver.choice_all_list(progress)
        self.assertEqual([one['name'] for one in choices], ['shared_global', 'unused_global', 'account_flag', 'local_category'])
        self.assertEqual([one['value'] for one in choices[2]['optionList']], [0, 1])
        self.assertEqual(choices[2]['optionList'][0]['labelByLanguage']['1041'], '\u3044\u3044\u3048')
        self.assertEqual(choices[2]['displayName'], 'No')
        self.assertEqual([one['isBoolean'] for one in choices], [False, False, True, False])
        usage = {one['name']: [(use['table'], use['column']) for use in one['usageList']] for one in choices}
        self.assertEqual(usage, {'shared_global': [('account', 'shared')], 'unused_global': [],
                                 'account_flag': [('account', 'flag')], 'local_category': [('account', 'category')]})
        self.assertEqual(choices[0]['usageList'][0]['tableDisplayNameByLanguage']['1041'], '\u3044\u3044\u3048')
        self.assertEqual(choices[0]['usageList'][0]['columnDisplayName'], 'No')
        self.assertEqual(requests.call_count, 6)
        progress.assert_called_once_with('account')

    def test_default_complete_scan_records_usage_from_the_schema(self):
        from dmt.driver.base import Driver
        schema = {'tableList': [{'logical': 'account', 'name': 'Account', 'columnList': [
            {'logical': 'kind', 'name': 'Kind', 'choice': 'g_kind'}, {'logical': 'other', 'name': 'Other'}]},
            {'logical': 'contact', 'name': 'Contact', 'columnList': [{'logical': 'kind', 'name': 'Kind', 'choice': 'g_kind'}]}],
            'choiceList': [{'name': 'g_kind', 'isGlobal': True, 'optionList': []}]}
        driver = SimpleNamespace(schema_read=lambda progress=None: schema, choice_global_list=lambda: schema['choiceList'])
        choices = Driver.choice_all_list(driver)
        self.assertEqual([(one['table'], one['column'], one['tableDisplayName']) for one in choices[0]['usageList']],
                         [('account', 'kind', 'Account'), ('contact', 'kind', 'Contact')])
