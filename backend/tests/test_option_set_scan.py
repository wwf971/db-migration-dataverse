"""The scans of the option sets of a database (doc/dmt_core_database.md): the parameters of a scan checked and said,
each version of the list tagged with what it was scanned with (so whatever takes an option set scan result knows what
it holds), the local driver and the Web API read with each parameter. (An option set scan result written as an Excel
workbook is a plugin's: tests/test_plugin_option_set_listing.py)"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests.backend_http import in_process
from dmt.api.registry import ApiContext, api_call
from dmt.driver.webapi import WebApiDriver
from dmt.schema.database_object import DatabaseObject, KIND_CHOICE_LIST
from tests.fixture import ExampleProject

SCAN = 'scan-choice-list'

CHOICES = [
    {'name': 'local_status', 'isGlobal': False, 'displayName': 'Local status', 'optionList': [{'value': 0, 'label': 'New'}]},
    {'name': '=global', 'isGlobal': True, 'displayName': 'Global status', 'displayNameByLanguage': {'1041': '\u72b6\u614b'},
     'optionList': [{'value': -1, 'label': 'Unknown', 'labelByLanguage': {'1041': '\u4e0d\u660e'}}]},
]
USE = {'table': 'account', 'tableDisplayName': 'Account', 'column': 'status', 'columnDisplayName': 'Status'}
ALL = {'scope': 'all', 'columns': False}


class TestOptionSetScan(unittest.TestCase):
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

    def test_one_scan_with_parameters_tags_each_version_and_what_is_found_says_them(self):
        first = self.scan(CHOICES)
        self.scan([dict(CHOICES[0], displayName='Changed')])
        self.scan([dict(one, usageList=[USE]) for one in CHOICES], {'scope': 'all', 'columns': True})
        self.scan([dict(one, usageList=[USE]) for one in CHOICES], {'scope': 'global', 'columns': True})
        stored = DatabaseObject(self.project, 'legacy').name_list_get(KIND_CHOICE_LIST)
        self.assertEqual([one['name'] for one in stored['itemList']], ['=global'])
        self.assertEqual(stored['scan'], {'scope': 'global', 'columns': True})
        # the option set scan result of the database, found by type: its versions, the newest first, each with what
        # it was scanned with
        found = next(one for one in self.call('item/find', type='dmt.option-set-scan/1')['itemList'] if one['ref']['resource']['id'] == 'legacy')
        self.assertEqual([(one['isHead'], one['scan']) for one in found['versionList']], [
            (True, {'scope': 'global', 'columns': True}), (False, {'scope': 'all', 'columns': True}), (False, ALL), (False, ALL)])
        self.assertEqual(found['versionList'][-1]['version'], first['version'])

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
