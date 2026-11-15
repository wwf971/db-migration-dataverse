"""The stack of config layers (dmt/core/app_config.py) against the cases of react-doc's package
app-config (comp-mdx/app-config/app-config-case.json): the page and the tool stack alike."""
import json
import os
import unittest

from dmt.core.app_config import config_stack, value_set


def _case_file():
    here = os.path.dirname(os.path.abspath(__file__))
    for root in (os.environ.get('DMT_REACT_DOC') or '', os.path.join(here, '..', '..', '..', 'react-doc'), os.path.join(here, '..', '..', '..', '..', 'react-doc')):
        file = os.path.join(root, 'package', 'app-config', 'comp-mdx', 'app-config', 'app-config-case.json')
        if root and os.path.isfile(file):
            return file
    return None


class TestAppConfigCase(unittest.TestCase):
    def test_cases_of_the_package(self):
        file = _case_file()
        if not file:
            self.skipTest('react-doc with the package app-config not found')
        with open(file, 'r', encoding='utf-8') as f:
            case_list = json.load(f)['caseList']
        self.assertGreaterEqual(len(case_list), 10)
        for case in case_list:
            with self.subTest(case['name']):
                given, expect = case['input'], case['expect']
                got = config_stack(given.get('declareList') or [], given.get('layerList') or [], given.get('partitionOrder'), given.get('partitionDeclaredList') or [])
                self.assertEqual(got['value'], expect['value'])
                self.assertEqual(got['sourceByKey'], expect['sourceByKey'])
                self.assertEqual(got['layerOrder'], expect['layerOrder'])
                self.assertEqual([(one['layer'], one['key'], one['kind']) for one in got['problemList']],
                                 [(one['layer'], one['key'], one['kind']) for one in expect['problemList']])

    def test_value_set(self):
        self.assertEqual(value_set({}, 'example.isHidden', True), {'example': {'isHidden': True}})
        self.assertEqual(value_set({'example': {'isHidden': True}}, 'example.isHidden', None), {})
        self.assertEqual(value_set({'a': {'b': 1, 'c': 2}}, 'a.b', None), {'a': {'c': 2}})


if __name__ == '__main__':
    unittest.main()
