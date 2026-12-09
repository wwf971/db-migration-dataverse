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
        self.assertEqual(out, {'network': {'trustWindowsCertificates': False}, 'reactDoc': {'pathCandidateList': ['../react-doc', '../../react-doc']},
                               'tutorial': {'sourceList': ['http://localhost:45182', '../db-migration-doc-build'], 'portal': 'tutorial'},
                               'app': {'modeDefault': 'main'}})
        self.assertEqual(set(out), set(SETTING_BY_SECTION))
        self.assertFalse(os.path.exists(config_file()))

    def test_an_update_keeps_the_other_settings_and_wrong_values_are_refused(self):
        self.assertEqual(api_call('config/update', {'patch': {'network': {'trustWindowsCertificates': True}}})['code'], 0)
        answer = api_call('config/update', {'patch': {'reactDoc': {'pathCandidateList': ['~/react-doc']}}})
        self.assertEqual(answer['code'], 0, answer['message'])
        self.assertEqual(answer['data'], {'network': {'trustWindowsCertificates': True}, 'reactDoc': {'pathCandidateList': ['~/react-doc']}, 'tutorial': {'sourceList': ['http://localhost:45182', '../db-migration-doc-build'], 'portal': 'tutorial'},
                                          'app': {'modeDefault': 'main'}})
        # the mode an executable holding both opens in (doc/dmt_impl_ui.md#modes)
        self.assertEqual(api_call('config/update', {'patch': {'app': {'modeDefault': 'input'}}})['data']['app'], {'modeDefault': 'input'})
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


class TestUiState(unittest.TestCase):
    """The shape the app was left in (doc/dmt_impl_config.md#remembered-state): valid entries kept,
    stale ones said and removed on purpose."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='dmt-ui-state-test-')
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {'DMT_DATA_DIR': folder.name})
        env.start()
        self.addCleanup(env.stop)

    def call(self, name, **param):
        answer = api_call(name, param)
        self.assertEqual(answer['code'], 0, answer['message'])
        return answer['data']

    def test_entries_are_kept_per_target_and_checked(self):
        self.assertEqual(self.call('ui-state/get', target='db-migration-tool')['state'], {})
        window = {'x': 10, 'y': -20, 'width': 1300, 'height': 800, 'isMaximized': False}
        known = {'/database': ['/database/a', '/database/b']}
        self.call('ui-state/update', target='db-migration-tool', patch={'side.width': 300, 'window': window, 'table.width.plan': {'name': 180}, 'side.file.knownList': known})
        self.call('ui-state/update', target='sql2fetchxml', patch={'s2f.textRatio': 0.4, 's2f.translateMode': 'manual'})
        out = self.call('ui-state/get', target='db-migration-tool')
        self.assertEqual(out['state'], {'side.width': 300, 'window': window, 'table.width.plan': {'name': 180}, 'side.file.knownList': known})
        self.assertEqual(out['staleList'], [])
        # a value null forgets an entry
        self.call('ui-state/update', target='db-migration-tool', patch={'side.width': None})
        self.assertNotIn('side.width', self.call('ui-state/get', target='db-migration-tool')['state'])
        # what is not a valid entry of its type is refused, and nothing of the patch is written
        for patch_bad in ({'side.width': 5000}, {'s2f.translateMode': 'sometimes'}, {'nothing.here': 1}, {'table.width.gone': {'a': 1}}, {'window': {'width': 50}},
                          {'side.file.knownList': {'/database': '/database/a'}}, {'side.file.knownList': {'/database': [1]}}):
            answer = api_call('ui-state/update', {'target': 'sql2fetchxml', 'patch': {'s2f.problemHeight': 200, **patch_bad}})
            self.assertEqual(answer['code'], -1, patch_bad)
        self.assertNotIn('s2f.problemHeight', self.call('ui-state/get', target='sql2fetchxml')['state'])

    def test_stale_entries_are_said_never_served_and_removed_on_purpose(self):
        import json
        from dmt.core.ui_state import state_file
        self.call('ui-state/update', target='db-migration-tool', patch={'side.width': 300})
        # what an older design of the app left: a key it no longer has, a value no longer of its
        # type, a table that is gone, a target that is gone
        with open(state_file(), 'r', encoding='utf-8') as f:
            data = json.load(f)
        data['targetById']['db-migration-tool'].update({'layout.side': 300, 'overview.view': 'tiles', 'table.width.old-table': {'a': 1}})
        data['targetById']['sql-fetchxml'] = {'s2f.textRatio': 0.5}
        with open(state_file(), 'w', encoding='utf-8') as f:
            json.dump(data, f)
        out = self.call('ui-state/get', target='db-migration-tool', targetIdList=['db-migration-tool', 'sql2fetchxml'])
        self.assertEqual(out['state'], {'side.width': 300})
        self.assertEqual(sorted((one['target'], one['key']) for one in out['staleList']),
                         [('db-migration-tool', 'layout.side'), ('db-migration-tool', 'overview.view'), ('db-migration-tool', 'table.width.old-table'), ('sql-fetchxml', None)])
        # a write leaves what it does not know: another build sharing the data folder may know it
        self.call('ui-state/update', target='db-migration-tool', patch={'side.isShown': False})
        self.assertEqual(len(self.call('ui-state/get', target='db-migration-tool', targetIdList=['db-migration-tool', 'sql2fetchxml'])['staleList']), 4)
        # removed on purpose
        removed = self.call('ui-state/prune', targetIdList=['db-migration-tool', 'sql2fetchxml'])['removedList']
        self.assertEqual(len(removed), 4)
        out = self.call('ui-state/get', target='db-migration-tool', targetIdList=['db-migration-tool', 'sql2fetchxml'])
        self.assertEqual((out['state'], out['staleList']), ({'side.width': 300, 'side.isShown': False}, []))
        # forgetting a target
        self.assertEqual(self.call('ui-state/reset', target='db-migration-tool')['removedCount'], 2)
        self.assertEqual(self.call('ui-state/get', target='db-migration-tool')['state'], {})

    def test_a_file_that_is_not_ours_reads_as_empty(self):
        from dmt.core.ui_state import state_file
        os.makedirs(os.path.dirname(state_file()), exist_ok=True)
        with open(state_file(), 'w', encoding='utf-8') as f:
            f.write('{ broken')
        self.assertEqual(self.call('ui-state/get', target='db-migration-tool')['state'], {})
        self.call('ui-state/update', target='db-migration-tool', patch={'side.width': 320})
        self.assertEqual(self.call('ui-state/get', target='db-migration-tool')['state'], {'side.width': 320})

    def test_every_default_is_a_valid_value(self):
        from dmt.core.ui_state import ENTRY_LIST, TYPE_CHECK
        for entry in ENTRY_LIST:
            if entry.get('default') is not None:
                self.assertIsNone(TYPE_CHECK[entry['type']](entry['default'], entry), entry['key'])
