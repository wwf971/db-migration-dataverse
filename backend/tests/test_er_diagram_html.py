"""The ER diagram as one HTML file (doc/dmt_impl_plugin_er_diagram_html.md): one saved version of a
canvas made by a scan, and at most one of the option-set list, drawn offline; the source named
exactly in the reply, the page and the sidecar."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dmt.api.registry import ApiContext, api_call
from dmt.core.message import MessageStore
from dmt.schema.database_object import DatabaseObject, KIND_CHOICE_LIST
from tests.backend_http import in_process
from tests.fixture import ExampleProject

VIEWER_JS = 'console.log("viewer"); var closing = "</script>";'
VIEWER_CSS = 'body { color: red; }'
# a set the canvas holds (new_layout), with other labels; a global set no column uses; a local one
CHOICES = [
    {'name': 'new_layout', 'isGlobal': True, 'displayName': 'Layout (list)', 'optionList': [{'value': 1, 'label': 'One room'}, {'value': 2, 'label': 'Two rooms'}]},
    {'name': 'new_unused', 'isGlobal': True, 'displayName': 'Nobody uses me', 'optionList': [{'value': 7, 'label': 'Seven'}]},
    {'name': 'new_unit_local', 'isGlobal': False, 'displayName': 'Local', 'optionList': [{'value': 0, 'label': 'Zero'}]},
]


def data_of(html: str) -> dict:
    found = re.search(r'<script type="application/json" id="dmt-diagram-data">(.*?)</script>', html, re.S)
    return json.loads(found.group(1))


class TestErDiagramHtml(unittest.TestCase):
    def setUp(self):
        self.viewer = tempfile.mkdtemp(prefix='dmt-viewer-')
        self.addCleanup(shutil.rmtree, self.viewer, True)
        with open(os.path.join(self.viewer, 'diagram-viewer.js'), 'w', encoding='utf-8') as f:
            f.write(VIEWER_JS)
        with open(os.path.join(self.viewer, 'diagram-viewer.css'), 'w', encoding='utf-8') as f:
            f.write(VIEWER_CSS)
        patcher = patch.dict(os.environ, {'DMT_VIEWER_DIR': self.viewer})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.example = ExampleProject(row_count=1, is_snapshot=True)
        self.addCleanup(self.example.close)
        self.project = self.example.project
        self.known = DatabaseObject(self.project, 'legacy')
        self.canvas = self.known.canvas_summary_list()[0]['id']

    def call(self, name, **param):
        out = api_call(name, param, ApiContext(self.project.root))
        self.assertEqual(out['code'], 0, out)
        return out['data']

    # its driver is patched here: answered in this process whatever DMT_TEST_BACKEND says (tests/backend_http.py)
    @in_process
    def choice_scan(self):
        driver = SimpleNamespace(method='local', connection={}, who_am_i=lambda: {}, close=Mock(), choice_all_list=Mock(return_value=CHOICES))
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            return self.call('database/action/run', id='legacy', action='scan-choice-list', param={'scope': 'all', 'columns': False})

    def html_of(self, export_id):
        with open(self.project.path('export', 'er-diagram', export_id + '.html'), encoding='utf-8') as f:
            return f.read()

    def test_the_head_of_the_newest_table_scan_with_the_head_of_the_option_set_list(self):
        scanned = self.choice_scan()
        offline = patch.object(DatabaseObject, '_driver', side_effect=AssertionError('an export reads nothing from the database'))
        with offline:
            setup = self.call('er-diagram-html/input', id='legacy')
            result = self.call('er-diagram-html/export', id='legacy', fileName='legacy-er')
        self.assertEqual(setup['canvasDefault'], self.canvas)
        self.assertEqual(setup['choiceDefault'], {'itemKey': KIND_CHOICE_LIST, 'versionId': scanned['version']})
        head = next(one for one in DatabaseObject(self.project, 'legacy').item_version_list(f'canvas.{self.canvas}') if one['isHead'])
        source = result['source']
        self.assertEqual(source['canvas']['key'], f'canvas.{self.canvas}')
        self.assertEqual(source['canvas']['versionId'], head['versionId'])
        self.assertEqual(source['canvas']['action'], 'scan-all')
        self.assertEqual(source['choiceList']['key'], KIND_CHOICE_LIST)
        self.assertEqual(source['choiceList']['versionId'], scanned['version'])
        self.assertEqual(source['choiceList']['scan'], {'scope': 'all', 'columns': False})
        self.assertEqual(source['object'], self.known.obj.ref)
        self.assertEqual(result['fileName'], 'legacy-er.html')
        self.assertEqual(result['tableCount'], 7)
        html = self.html_of(result['exportId'])
        data = data_of(html)
        self.assertEqual(data['kind'], 'database-er')
        self.assertEqual(data['source'], source)
        self.assertIn(f'version={head["versionId"]}', re.search(r'<meta name="dmt-source" content="([^"]*)"', html).group(1))
        self.assertIn(f'choiceVersion={scanned["version"]}', html)
        # the list takes the place of a set of the same name; a global set no column uses stands apart
        layout = next(item for item in data['itemList'] if item['kind'] == 'schema-choice' and item['data']['logical'] == 'new_layout')
        self.assertEqual([one['label'] for one in layout['data']['optionList']], ['One room', 'Two rooms'])
        self.assertEqual([item['data']['logical'] for item in data['choiceAsideList']], ['new_unused'])
        self.assertEqual(result['choiceAsideCount'], 1)
        # the viewer and its style are in the page, the closing tag of the script made harmless
        self.assertIn('console.log("viewer")', html)
        self.assertIn('<\\/script>', html)
        self.assertIn(VIEWER_CSS, html)
        with open(self.project.path('export', 'er-diagram', result['exportId'] + '.json'), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['source'], source)
        download = self.call('er-diagram-html/download', exportId=result['exportId'])
        self.assertEqual(base64.b64decode(download['base64']).decode('utf-8'), html)
        self.assertEqual(download['fileName'], 'legacy-er.html')

    def test_an_earlier_version_of_the_canvas_without_the_option_set_list(self):
        self.choice_scan()
        first = DatabaseObject(self.project, 'legacy').item_version_list(f'canvas.{self.canvas}')[0]['versionId']
        first_time = self.known.item_data_of(f'canvas.{self.canvas}', first)['time']
        DatabaseObject(self.project, 'legacy').scan_run('scan-all')
        versions = DatabaseObject(self.project, 'legacy').item_version_list(f'canvas.{self.canvas}')
        self.assertEqual(len(versions), 2)
        result = self.call('er-diagram-html/export', id='legacy', canvas=self.canvas, canvasVersion=first, isChoiceList=False)
        self.assertEqual(result['source']['canvas']['versionId'], first)
        self.assertEqual(result['source']['canvas']['time'], first_time)
        self.assertIsNone(result['source']['choiceList'])
        data = data_of(self.html_of(result['exportId']))
        self.assertEqual(data['canvas']['time'], first_time)
        self.assertEqual(data['choiceAsideList'], [])
        self.assertNotIn('choiceVersion=', self.html_of(result['exportId']))

    def test_the_action_replies_with_the_source_and_a_canvas_of_a_person_is_refused(self):
        sent = self.call('message/send', kind='database.er.export', target='/database/legacy', param={'isChoiceList': False})
        self.assertEqual(sent['reply']['status'], 'ok', sent['reply'])
        block = sent['reply']['content'][0]
        self.assertEqual(block['name'], 'er-diagram-html')
        self.assertEqual(block['data']['source']['canvas']['key'], f'canvas.{self.canvas}')
        self.assertTrue(any(one.get('kind') == 'database.er.export' for one in MessageStore(self.project).list(target='/database/legacy')))
        person = self.known.canvas_create(name='By hand')
        out = api_call('er-diagram-html/export', {'id': 'legacy', 'canvas': person['id']}, ApiContext(self.project.root))
        self.assertNotEqual(out['code'], 0)
        self.assertIn('made by a scan', out['message'])

    def test_a_missing_viewer_says_how_to_build_it(self):
        os.remove(os.path.join(self.viewer, 'diagram-viewer.js'))
        out = api_call('er-diagram-html/export', {'id': 'legacy'}, ApiContext(self.project.root))
        self.assertNotEqual(out['code'], 0)
        self.assertIn('build:viewer', out['message'])
        bad = api_call('er-diagram-html/export', {'id': 'legacy', 'fileName': 'a/b'}, ApiContext(self.project.root))
        self.assertNotEqual(bad['code'], 0)


if __name__ == '__main__':
    unittest.main()
