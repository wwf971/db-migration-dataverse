"""The plugin ER diagram visualization (plugins/er-diagram-visualization/README.md): a diagram drawn from a table scan
result found by type, with an option set scan result and a table scope, kept as an item; the page a special export,
never held, holding the viewer and the diagram; an option set of the list in the place of the one the scan read, a
global one no column uses standing apart; a scan result named at a version; only a scan result is drawn; nothing is
read from a database."""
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

from dmt.api.registry import api_call
from dmt.kind.kind_declare import kind_set_reset
from dmt.schema.database_object import DatabaseObject
from tests.backend_http import in_process
from tests.fixture import ExampleProject

PLUGIN = {'kind': 'er-diagram-visualization', 'id': 'er-diagram-visualization'}
TYPE_SCAN, TYPE_DIAGRAM = 'dmt.table-scan/1', 'dmt.diagram-data/1'


def page_data(html: str) -> dict:
    found = re.search(r'<script type="application/json" id="dmt-diagram-data">(.*?)</script>', html, re.S)
    return json.loads(found.group(1))


class TestErDiagramVisualization(unittest.TestCase):
    def setUp(self):
        kind_set_reset()
        self.example = ExampleProject(row_count=10)
        self.addCleanup(self.example.close)
        self.project = self.example.project
        DatabaseObject(self.project, 'legacy').scan_run('scan-choice-list', param={'scope': 'all', 'columns': True})

    def call(self, api_name, **param):
        answer = api_call(api_name, {'project': self.project.root, **param})
        self.assertEqual(answer['code'], 0, f'{api_name}: {answer["message"]}')
        return answer['data']

    def refused(self, api_name, **param):
        answer = api_call(api_name, {'project': self.project.root, **param})
        self.assertNotEqual(answer['code'], 0, f'{api_name} was not refused')
        return answer['message']

    def found(self, type_ref, database='legacy'):
        return next(one['ref'] for one in self.call('item/find', type=type_ref)['itemList'] if one['ref']['resource']['id'] == database)

    def test_draw_and_page(self):
        scan, option_sets = self.found(TYPE_SCAN), self.found('dmt.option-set-scan/1')
        run = self.call('action/run', resource=PLUGIN, action='draw', input={'scan': scan, 'optionSets': option_sets}, param={'name': 'Legacy as read'})['execution']
        self.assertEqual(run['state'], 'done', run.get('error'))
        self.assertEqual([(one['name'], one['state']) for one in run['inputList']], [('scan', 'found'), ('optionSets', 'found')])
        ref = run['outputList'][0]['ref']
        diagram = self.call('item/read', resource=PLUGIN, item=ref['item'])['data']
        self.assertEqual(diagram['database']['name'], 'legacy')
        self.assertEqual(diagram['source']['scan']['heldBy']['id'], 'legacy')
        self.assertEqual(diagram['source']['optionSets']['scan'], {'scope': 'all', 'columns': True})
        self.assertEqual(run['summary']['tableCount'], 7)
        answer = self.call('export/run', resource=PLUGIN, export='page', item=ref, param={'language': 'ja'})
        self.assertEqual(answer['fileName'], 'Legacy as read.html')
        html = base64.b64decode(answer['base64']).decode('utf-8')
        data = page_data(html)
        # the page holds the diagram as it is kept: its tables as cards, the option sets they use
        self.assertEqual((data['kind'], data['itemList'], data['choiceAsideList']), ('database-er', diagram['itemList'], diagram['choiceAsideList']))
        self.assertEqual(sum(1 for one in data['itemList'] if one['kind'] == 'schema-table'), 7)
        self.assertEqual(data['language'], 'ja')
        self.assertEqual(data['source']['canvas']['key'], scan['item'])
        self.assertEqual(answer['summary']['tableCount'], 7)
        self.assertIn('<div id="dmt-viewer-root">', html)
        # never held: a record of the export, the diagram alone among the items
        self.assertEqual([one['type'] for one in self.call('item/list', resource=PLUGIN)['itemList']], [TYPE_DIAGRAM])
        self.assertEqual([one['export'] for one in self.call('export/record/list', resource=PLUGIN)['recordList']], ['page'])

    def test_scope_and_what_is_no_scan_result(self):
        scan = self.found(TYPE_SCAN)
        made = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area'])['scope']
        scope = next(one['ref'] for one in self.call('item/find', type='dmt.table-scope/1')['itemList'] if one['ref']['item'] == f'scope.{made["id"]}')
        run = self.call('action/run', resource=PLUGIN, action='draw', input={'scan': scan, 'scope': scope})['execution']
        self.assertEqual(run['state'], 'done', run.get('error'))
        diagram = self.call('item/read', resource=PLUGIN, item=run['outputList'][0]['ref']['item'])['data']
        self.assertEqual(sorted(one['key'].rsplit('.', 1)[-1] for one in diagram['itemList'] if one['kind'] == 'schema-table'), ['new_area', 'new_memberbasic'])
        self.assertEqual(run['summary']['tableCount'], 2)
        self.assertEqual(diagram['source']['scope']['name'], 'Members')
        self.assertIn('Members', diagram['canvas']['name'])
        self.assertEqual(diagram['choiceAsideList'], [])
        # a canvas a person drew, and the canvas of a scan of option sets, are no table scan results: never offered, refused when named
        canvas = self.call('canvas/create', database='legacy', name='Mine', tableList=['new_area'])
        canvas_id = canvas['id']
        offered = [one['ref']['item'] for one in self.call('item/find', type=TYPE_SCAN)['itemList']]
        self.assertNotIn(f'canvas.{canvas_id}', offered)
        self.assertIn('is no table scan result', self.refused('action/run', resource=PLUGIN, action='draw', input={'scan': {**scan, 'item': f'canvas.{canvas_id}'}}))
        choice_canvas = next(one['ref']['item'] for one in self.call('item/find', type='dmt.canvas/1')['itemList'] if one['ref']['type'] == 'dmt.canvas/1' and one['ref']['resource']['id'] == 'legacy' and one['ref']['item'] != f'canvas.{canvas_id}')
        self.assertIn('is no table scan result', self.refused('action/run', resource=PLUGIN, action='draw', input={'scan': {**scan, 'item': choice_canvas}}))

    def test_from_files(self):
        scan = self.found(TYPE_SCAN)
        path = os.path.join(self.project.root, 'scan.json')
        self.call('item/file', resource=scan['resource'], item=scan['item'], to=path)
        loaded = self.call('item/load', resource=PLUGIN, file=path)['item']
        self.assertEqual((loaded['type'], loaded['origin']['by']), (TYPE_SCAN, 'file'))
        choice = self.found('dmt.option-set-scan/1')
        choice_path = os.path.join(self.project.root, 'choices.json')
        self.call('item/file', resource=choice['resource'], item=choice['item'], to=choice_path)
        loaded_choice = self.call('item/load', resource=PLUGIN, file=choice_path)['item']
        self.assertEqual(loaded_choice['type'], 'dmt.option-set-scan/1')
        run = self.call('action/run', resource=PLUGIN, action='draw', input={'scan': loaded['ref'], 'optionSets': loaded_choice['ref']})['execution']
        self.assertEqual(run['state'], 'done', run.get('error'))
        from_database = self.call('action/run', resource=PLUGIN, action='draw', input={'scan': scan, 'optionSets': choice})['execution']
        read = lambda one: self.call('item/read', resource=PLUGIN, item=one['outputList'][0]['ref']['item'])['data']  # noqa: E731
        strip = lambda items: json.loads(re.sub(r'canvas\.[A-Za-z0-9_-]+\.', 'canvas.DB.', re.sub(r'/canvas/schema/[A-Za-z0-9_-]+/', '/canvas/schema/DB/', json.dumps(items))))  # noqa: E731
        self.assertEqual(len(read(run)['itemList']), len(read(from_database)['itemList']))
        self.assertEqual(read(run)['source']['scan']['heldBy']['kind'], 'er-diagram-visualization')
        self.assertEqual(sorted(one['kind'] for one in strip(read(run)['itemList'])), sorted(one['kind'] for one in strip(read(from_database)['itemList'])))


VIEWER_JS = 'console.log("viewer"); var closing = "</script>";'
VIEWER_CSS = 'body { color: red; }'
# a set the scan result holds (new_layout), with other labels; a global set no column uses; a local one
CHOICES = [
    {'name': 'new_layout', 'isGlobal': True, 'displayName': 'Layout (list)', 'optionList': [{'value': 1, 'label': 'One room'}, {'value': 2, 'label': 'Two rooms'}]},
    {'name': 'new_unused', 'isGlobal': True, 'displayName': 'Nobody uses me', 'optionList': [{'value': 7, 'label': 'Seven'}]},
    {'name': 'new_unit_local', 'isGlobal': False, 'displayName': 'Local', 'optionList': [{'value': 0, 'label': 'Zero'}]},
]


# its viewer and the driver of its scan are patched here: answered in this process whatever DMT_TEST_BACKEND says
@in_process
class TestErDiagramPage(unittest.TestCase):
    def setUp(self):
        kind_set_reset()
        self.viewer = tempfile.mkdtemp(prefix='dmt-viewer-')
        self.addCleanup(shutil.rmtree, self.viewer, True)
        for name, text in (('diagram-viewer.js', VIEWER_JS), ('diagram-viewer.css', VIEWER_CSS)):
            with open(os.path.join(self.viewer, name), 'w', encoding='utf-8') as f:
                f.write(text)
        patcher = patch.dict(os.environ, {'DMT_VIEWER_DIR': self.viewer})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.example = ExampleProject(row_count=1, is_snapshot=True)
        self.addCleanup(self.example.close)
        self.project = self.example.project

    call = TestErDiagramVisualization.call
    refused = TestErDiagramVisualization.refused
    found = TestErDiagramVisualization.found

    def choice_scan(self):
        driver = SimpleNamespace(method='local', connection={}, who_am_i=lambda: {}, close=Mock(), choice_all_list=Mock(return_value=CHOICES))
        with patch.object(DatabaseObject, '_driver', return_value=driver):
            return self.call('database/action/run', id='legacy', action='scan-choice-list', param={'scope': 'all', 'columns': False})

    def page(self, run, **param):
        answer = self.call('export/run', resource=PLUGIN, export='page', item=run['outputList'][0]['ref'], param=param)
        return answer, base64.b64decode(answer['base64']).decode('utf-8')

    def test_the_page_holds_the_viewer_and_the_option_sets_of_the_list_take_their_place(self):
        self.choice_scan()
        with patch.object(DatabaseObject, '_driver', side_effect=AssertionError('a diagram reads nothing from the database')):
            scan, option_sets = self.found(TYPE_SCAN), self.found('dmt.option-set-scan/1')
            run = self.call('action/run', resource=PLUGIN, action='draw', input={'scan': scan, 'optionSets': option_sets})['execution']
            self.assertEqual(run['state'], 'done', run.get('error'))
            answer, html = self.page(run, fileName='legacy-er')
        self.assertEqual((answer['fileName'], answer['mediaType'], answer['summary']['tableCount'], answer['summary']['choiceAsideCount']), ('legacy-er.html', 'text/html', 7, 1))
        data = page_data(html)
        source = data['source']
        self.assertEqual((source['canvas']['key'], source['canvas']['action'], source['choiceList']['key'], source['choiceList']['scan']), (scan['item'], 'scan-all', 'choice-list', {'scope': 'all', 'columns': False}))
        # what it was drawn from is said in the head of the page
        said = re.search(r'<meta name="dmt-source" content="([^"]*)"', html).group(1)
        self.assertIn(f'version={source["canvas"]["versionId"]}', said)
        self.assertIn(f'choiceVersion={source["choiceList"]["versionId"]}', html)
        # the list takes the place of a set of the same name; a global set no column uses stands apart
        layout = next(item for item in data['itemList'] if item['kind'] == 'schema-choice' and item['data']['logical'] == 'new_layout')
        self.assertEqual([one['label'] for one in layout['data']['optionList']], ['One room', 'Two rooms'])
        self.assertEqual([item['data']['logical'] for item in data['choiceAsideList']], ['new_unused'])
        # the viewer and its style are in the page, the closing tag of the script made harmless
        self.assertIn('console.log("viewer")', html)
        self.assertIn('<\\/script>', html)
        self.assertIn(VIEWER_CSS, html)
        # nothing of the page is kept: a record of it
        self.assertFalse(os.path.isdir(self.project.path('export')))
        self.assertEqual([one['fileName'] for one in self.call('export/record/list', resource=PLUGIN)['recordList']], ['legacy-er.html'])

    def test_an_earlier_version_of_the_scan_result_without_the_option_sets(self):
        self.choice_scan()
        scan = self.found(TYPE_SCAN)
        known = DatabaseObject(self.project, 'legacy')
        first = known.item_version_list(scan['item'])[0]['versionId']
        first_time = known.item_data_of(scan['item'], first)['time']
        DatabaseObject(self.project, 'legacy').scan_run('scan-all')
        # what is found says its versions: the newest first, the head marked
        found = next(one for one in self.call('item/find', type=TYPE_SCAN)['itemList'] if one['ref']['item'] == scan['item'])
        self.assertEqual([(one['version'] == first, one['isHead']) for one in found['versionList']], [(False, True), (True, False)])
        run = self.call('action/run', resource=PLUGIN, action='draw', input={'scan': {**scan, 'version': first}})['execution']
        self.assertEqual(run['state'], 'done', run.get('error'))
        _, html = self.page(run)
        data = page_data(html)
        self.assertEqual((data['source']['canvas']['versionId'], data['source']['canvas']['time'], data['canvas']['time']), (first, first_time, first_time))
        self.assertIsNone(data['source']['choiceList'])
        self.assertEqual(data['choiceAsideList'], [])
        self.assertNotIn('choiceVersion=', html)
        # the versions of the option sets say what each was scanned with
        choice = next(one for one in self.call('item/find', type='dmt.option-set-scan/1')['itemList'] if one['ref']['resource']['id'] == 'legacy')
        self.assertEqual([(one['isHead'], one['scan']['scope']) for one in choice['versionList']], [(True, 'global'), (False, 'all'), (False, 'global')])

    def test_a_missing_viewer_says_how_to_build_it(self):
        run = self.call('action/run', resource=PLUGIN, action='draw', input={'scan': self.found(TYPE_SCAN)})['execution']
        os.remove(os.path.join(self.viewer, 'diagram-viewer.js'))
        ref = run['outputList'][0]['ref']
        self.assertIn('build:viewer', self.refused('export/run', resource=PLUGIN, export='page', item=ref))
        self.assertIn('file name', self.refused('export/run', resource=PLUGIN, export='page', item=ref, param={'fileName': 'a/b'}).lower())


if __name__ == '__main__':
    unittest.main()
