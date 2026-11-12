"""The configuration of the app (doc/dmt_impl_config.md): settings declared once with their types
and defaults, and where react-doc is looked for. The trust of Windows certificates is tested in
test_signin.py."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from dmt.api.registry import api_call
from dmt.core.config import SETTING_BY_SECTION, config_file, config_get
from dmt.docpage import bridge


class TestConfig(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='dmt-config-test-')
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.data_dir = os.path.join(self.root, 'data')
        env = patch.dict(os.environ, {'DMT_DATA_DIR': self.data_dir})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('DMT_REACT_DOC', None)

    def test_every_declared_setting_has_its_default(self):
        out = api_call('config/get')['data']
        self.assertEqual(out, {'network': {'trustWindowsCertificates': False}, 'reactDoc': {'pathCandidateList': ['../react-doc', '../../react-doc']}})
        self.assertEqual(set(out), set(SETTING_BY_SECTION))
        self.assertFalse(os.path.exists(config_file()))

    def test_an_update_keeps_the_other_settings_and_wrong_values_are_refused(self):
        self.assertEqual(api_call('config/update', {'patch': {'network': {'trustWindowsCertificates': True}}})['code'], 0)
        answer = api_call('config/update', {'patch': {'reactDoc': {'pathCandidateList': ['~/react-doc']}}})
        self.assertEqual(answer['code'], 0, answer['message'])
        self.assertEqual(answer['data'], {'network': {'trustWindowsCertificates': True}, 'reactDoc': {'pathCandidateList': ['~/react-doc']}})
        for value in ('../react-doc', [''], [1], None, {}):
            with self.subTest(value=value):
                answer = api_call('config/update', {'patch': {'reactDoc': {'pathCandidateList': value}}})
                self.assertEqual(answer['code'], -1)
                self.assertIn('list of folder paths', answer['message'])
        self.assertIn('unknown config key: reactDoc.pathCandidates', api_call('config/update', {'patch': {'reactDoc': {'pathCandidates': []}}})['message'])
        self.assertEqual(config_get()['reactDoc']['pathCandidateList'], ['~/react-doc'])

    def test_react_doc_is_looked_for_in_the_configured_folders_after_its_variable(self):
        def checkout(*part):
            dir = os.path.join(self.root, *part)
            os.makedirs(os.path.join(dir, 'main', 'frontend', 'cli'))
            open(os.path.join(dir, 'main', 'frontend', 'cli', 'doc-cli.js'), 'w').close()
            return dir
        repository = os.path.join(self.root, 'tool', 'main')
        with patch.object(bridge, 'TOOL_MAIN_DIR', repository), patch('dmt.docpage.bridge.shutil.which', side_effect=lambda name: f'/bin/{name}' if name == 'node' else None):
            # by default: beside the repository, then beside the folder holding it
            self.assertEqual(bridge.react_doc_folder_list(), [os.path.join(self.root, 'tool', 'react-doc'), os.path.join(self.root, 'react-doc')])
            outer = checkout('react-doc')
            self.assertEqual(bridge.react_doc_cli()[1], os.path.join(outer, 'main', 'frontend', 'cli', 'doc-cli.js'))
            elsewhere = checkout('elsewhere')
            api_call('config/update', {'patch': {'reactDoc': {'pathCandidateList': ['../missing', elsewhere]}}})
            self.assertEqual(bridge.react_doc_folder_list(), [os.path.join(self.root, 'tool', 'missing'), elsewhere])
            self.assertTrue(bridge.react_doc_cli()[1].startswith(elsewhere))
            with patch.dict(os.environ, {'DMT_REACT_DOC': outer}):
                self.assertEqual(bridge.react_doc_folder_list()[0], outer)
                self.assertTrue(bridge.react_doc_cli()[1].startswith(outer))
            shutil.rmtree(elsewhere)
            with self.assertRaises(Exception) as caught:
                bridge.react_doc_cli()
            self.assertIn('pathCandidateList', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
