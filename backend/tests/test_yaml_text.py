"""A YAML file a person may edit, written keeping their comments (doc/dmt_impl_yaml_text.md): the
backend's own dump when the YAML utilities of react-doc cannot be run, and their runner (Node.js, or the
app's Electron run as Node) changing only what differs when they can."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from dmt.util import yaml_text
from dmt.util.yaml_text import yaml_text_read, yaml_text_write

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'app')
ELECTRON = {
    'darwin': os.path.join(APP_DIR, 'node_modules', 'electron', 'dist', 'Electron.app', 'Contents', 'MacOS', 'Electron'),
    'win32': os.path.join(APP_DIR, 'node_modules', 'electron', 'dist', 'electron.exe'),
}.get(sys.platform, os.path.join(APP_DIR, 'node_modules', 'electron', 'dist', 'electron'))

PLAN = """# kept by hand
name: Legacy against Cloud   # what people read
option:
  batchSize: 1000

actionList:
  # the members first
  - id: a1
    name: Members
  - id: a2
    name: Areas
"""

_runner_made = {}


def tearDownModule():
    made = _runner_made.get('path')
    if made:
        shutil.rmtree(os.path.dirname(made), ignore_errors=True)


def runner_find() -> str:
    """the runner: the one built in app/build/, else one bundled now into a folder of the test (react-doc
    and the app's node_modules needed); '' when neither"""
    if os.path.isfile(yaml_text.RUNNER_DEFAULT):
        return yaml_text.RUNNER_DEFAULT
    if 'path' not in _runner_made:
        _runner_made['path'] = ''
        node = shutil.which('node')
        folder = tempfile.mkdtemp(prefix='dmt-yaml-runner-')
        output = os.path.join(folder, yaml_text.RUNNER_FILE_NAME)
        if node:
            script = f"require('./script-build/yaml-runner-build.js').yamlRunnerBuild({{ outputFile: {output!r} }})"
            try:
                done = subprocess.run([node, '-e', script], cwd=APP_DIR, capture_output=True, timeout=120)
            except (OSError, subprocess.TimeoutExpired):
                done = None
            if done is not None and done.returncode == 0 and os.path.isfile(output):
                _runner_made['path'] = output
    return _runner_made['path']


def node_find() -> str:
    node = os.environ.get('DMT_NODE') or shutil.which('node') or ''
    if not node:
        return ''
    try:
        done = subprocess.run([node, '--version'], capture_output=True, text=True, timeout=30)
    except OSError:
        return ''
    version = done.stdout.strip().lstrip('v').split('.')[0]
    return node if version.isdigit() and int(version) >= 18 else ''


class TestWithoutRunner(unittest.TestCase):
    """no runner: the backend's own dump, saying why"""

    def setUp(self):
        patch = mock.patch.dict(os.environ, {'DMT_YAML_RUNNER': os.path.join(tempfile.gettempdir(), 'no-such-runner.cjs')})
        patch.start()
        self.addCleanup(patch.stop)
        self._default = mock.patch.object(yaml_text, 'RUNNER_DEFAULT', os.path.join(tempfile.gettempdir(), 'no-such-runner.cjs'))
        self._default.start()
        self.addCleanup(self._default.stop)

    def test_no_text_before_is_the_dump(self):
        out = yaml_text_write({'name': 'x', 'list': [1, {'a': 'yes'}]})
        self.assertFalse(out['isKept'])
        self.assertIn('no text before', out['why'])
        self.assertEqual(yaml_text_read(out['text']), {'name': 'x', 'list': [1, {'a': 'yes'}]})

    def test_no_runner_is_the_dump_and_says_why(self):
        out = yaml_text_write({'name': 'changed'}, PLAN)
        self.assertFalse(out['isKept'])
        self.assertIn('not built', out['why'])
        self.assertEqual(out['text'], 'name: changed\n')

    def test_no_runtime_says_why(self):
        with tempfile.NamedTemporaryFile(suffix='.cjs', delete=False) as handle:
            runner = handle.name
        self.addCleanup(os.remove, runner)
        with mock.patch.dict(os.environ, {'DMT_YAML_RUNNER': runner, 'DMT_NODE_RUNTIME': '', 'DMT_NODE': '', 'PATH': ''}):
            out = yaml_text_write({'a': 1}, 'a: 2\n')
        self.assertFalse(out['isKept'])
        self.assertIn('no Node runtime', out['why'])

    def test_a_time_is_read_as_text(self):
        self.assertEqual(yaml_text_read('time: 2026-11-30\nat: 2026-11-30T10:00:00+09:00\nflag: yes\n'),
                         {'time': '2026-11-30', 'at': '2026-11-30T10:00:00+09:00', 'flag': True})
        self.assertIsNone(yaml_text_read('  \n'))


class TestRunner(unittest.TestCase):
    """the runner of react-doc's YAML utilities: only what differs rewritten"""

    @classmethod
    def setUpClass(cls):
        cls.node = node_find()
        cls.runner = runner_find() if cls.node else ''

    def setUp(self):
        if not self.node:
            self.skipTest('no Node.js 18 or later on this machine (node on the path, or DMT_NODE)')
        if not self.runner:
            self.skipTest('the runner cannot be bundled here (react-doc or the app\'s node_modules missing)')
        patch = mock.patch.dict(os.environ, {'DMT_YAML_RUNNER': self.runner, 'DMT_NODE_RUNTIME': '', 'DMT_NODE': self.node})
        patch.start()
        self.addCleanup(patch.stop)

    def test_comments_and_layout_are_kept(self):
        value = yaml_text_read(PLAN)
        value['name'] = 'Legacy: Cloud'
        value['actionList'].reverse()
        value['actionList'].append({'id': 'a3', 'name': 'Orders'})
        out = yaml_text_write(value, PLAN)
        self.assertTrue(out['isKept'], out['why'])
        self.assertEqual(out['text'], """# kept by hand
name: "Legacy: Cloud"   # what people read
option:
  batchSize: 1000

actionList:
  - id: a2
    name: Areas
  # the members first
  - id: a1
    name: Members
  - id: a3
    name: Orders
""")

    def test_written_as_pyyaml_reads_it(self):
        out = yaml_text_write({'answer': 'yes', 'time': '2026-11-30', 'count': '12'}, 'answer: no\ntime: 2026-11-30\ncount: 3\n')
        self.assertTrue(out['isKept'], out['why'])
        self.assertEqual(out['text'], 'answer: "yes"\ntime: 2026-11-30\ncount: "12"\n')
        self.assertEqual(yaml_text_read(out['text']), {'answer': 'yes', 'time': '2026-11-30', 'count': '12'})

    def test_the_same_value_keeps_the_text(self):
        out = yaml_text_write(yaml_text_read(PLAN), PLAN)
        self.assertEqual((out['text'], out['isKept']), (PLAN, True))

    def test_a_text_that_does_not_parse_is_the_dump(self):
        out = yaml_text_write({'a': 1}, 'a: [1\n')
        self.assertFalse(out['isKept'])
        self.assertIn('does not parse', out['why'])
        self.assertEqual(out['text'], 'a: 1\n')

    def test_the_apps_runtime_runs_it(self):
        if not os.path.isfile(ELECTRON):
            self.skipTest('the app\'s Electron is not installed (npm install in app/)')
        with mock.patch.dict(os.environ, {'DMT_NODE_RUNTIME': ELECTRON, 'DMT_NODE': '', 'ELECTRON_RUN_AS_NODE': ''}):
            out = yaml_text_write({'a': 2}, 'a: 1 # one\n')
        self.assertEqual((out['text'], out['isKept']), ('a: 2 # one\n', True))


if __name__ == '__main__':
    unittest.main()
