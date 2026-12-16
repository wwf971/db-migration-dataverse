"""Resources and plugins, the framework (doc/dmt_core_resource.md): a kind declared and refused, the instance of a
plugin as a folder, an item loaded from a file saying its file and removed, an action run on what is found by type
(another plugin's item, a part of one), its execution naming what it took and gave, a reference held against what
is there (found, changed, gone), an item whose origin is gone, a special export written and never held, the one api."""
from __future__ import annotations

import base64
import json
import os
import shutil
import tempfile
import unittest

from tests.backend_http import in_process
from dmt.api.registry import api_call
from dmt.core.project import project_init
from dmt.kind.kind_declare import KindDeclareError, KindSet, kind_read, kind_set, kind_set_reset
from dmt.kind.kind_find import item_find, ref_state
from dmt.kind.kind_resource import resource_list, resource_open

PLUGIN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kind_plugin')
COUNT = {'kind': 'note-count', 'id': 'note-count'}
BOOK = {'kind': 'note-book', 'id': 'note-book'}


class KindCase(unittest.TestCase):
    # the plugins run through their hosts (kind_host.py), by the ids named; none: in the process of the test
    HOSTED = ''

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='dmt-kind-')
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.before = {name: os.environ.get(name) for name in ('DMT_PLUGIN_DIR', 'DMT_KIND_HOSTED')}
        os.environ['DMT_PLUGIN_DIR'] = PLUGIN_DIR
        os.environ['DMT_KIND_HOSTED'] = self.HOSTED
        kind_set_reset()
        self.addCleanup(self._restore)
        self.project = project_init(os.path.join(self.dir, 'ws'), 'kinds')

    def _restore(self):
        from dmt.kind.kind_host import host_stop_all
        host_stop_all()
        for name, value in self.before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        kind_set_reset()

    def call(self, api_name, **param):
        answer = api_call(api_name, {'project': self.project.root, **param})
        self.assertEqual(answer['code'], 0, f'{api_name}: {answer["message"]}')
        return answer['data']

    def refused(self, api_name, **param):
        answer = api_call(api_name, {'project': self.project.root, **param})
        self.assertNotEqual(answer['code'], 0, f'{api_name} was not refused')
        return answer['message']

    def note_file(self, name, line_list, **extra):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as file:
            json.dump({'format': 'test.note/1', 'lineList': line_list, **extra}, file)
        return path


class TestDeclare(unittest.TestCase):
    def test_refused(self):
        base = {'format': 'dmt.kind/1', 'id': 'my-kind'}
        self.assertEqual(kind_read(base, 'here')['label'], 'my-kind')
        for patch, word in (({'id': 'My Kind'}, 'lowercase'), ({'format': 'other'}, 'no declaration'), ({'color': 1}, 'color'),
                            ({'holdList': [{'type': 'nothing'}]}, 'names a type'),
                            ({'actionList': [{'id': 'a', 'inputList': [{'name': 'x', 'type': 't.a/1'}, {'name': 'x', 'type': 't.a/1'}]}]}, 'each name once'),
                            ({'actionList': [{'id': 'a', 'paramSchema': {'type': 'thing'}}]}, 'type is one of'),
                            ({'actionList': [{'id': 'a'}, {'id': 'a'}]}, 'two actions'),
                            ({'exportList': [{'id': 'e', 'of': 't.a/1'}]}, 'what it gives'),
                            ({'implement': {'cobol': {}}}, 'by language')):
            with self.assertRaises(KindDeclareError) as raised:
                kind_read({**base, **patch}, 'here')
            self.assertIn(word, str(raised.exception))

    def test_core_and_plugins(self):
        before = os.environ.get('DMT_PLUGIN_DIR')
        os.environ['DMT_PLUGIN_DIR'] = PLUGIN_DIR
        kind_set_reset()
        try:
            kinds = kind_set()
            self.assertIn('note-count', [kind['id'] for kind in kinds.list()])
            self.assertTrue(kinds.types.get('test.note/1'))
            self.assertEqual(kinds.types.get('test.count/1')['by'], 'note-count')
            # a kind naming a type nobody declares is said, never refused
            lone = KindSet()
            lone.load_folder(os.path.join(PLUGIN_DIR, 'note-book'))
            self.assertEqual([one['code'] for one in lone.problems()], ['type-unknown', 'type-unknown'][:len(lone.problems())])
            self.assertTrue(lone.problems())
            with self.assertRaises(KindDeclareError):
                lone.load_folder(os.path.join(PLUGIN_DIR, 'note-book'))
        finally:
            if before is None:
                os.environ.pop('DMT_PLUGIN_DIR', None)
            else:
                os.environ['DMT_PLUGIN_DIR'] = before
            kind_set_reset()


class TestPlugin(KindCase):
    def test_instance_is_a_folder(self):
        listed = self.call('kind/list')
        said = {kind['id']: kind for kind in listed['kindList']}
        self.assertTrue(said['note-count']['isRunnable'])
        self.assertEqual(said['note-count']['languageList'], ['python'])
        self.assertIn(COUNT, [{key: one[key] for key in ('kind', 'id')} for one in self.call('resource/list')['resourceList']])
        # there without anything written: its folder is made by its first write
        folder = self.project.path('plugin', 'note-count')
        self.assertEqual(self.call('item/list', resource=COUNT)['itemList'], [])
        self.assertFalse(os.path.exists(folder))
        loaded = self.call('item/load', resource=COUNT, file=self.note_file('first.json', ['a', 'b']))['item']
        self.assertTrue(os.path.isfile(os.path.join(folder, 'plugin-instance.yaml')))
        self.assertTrue(os.path.isfile(os.path.join(folder, 'item', loaded['id'], 'item.yaml')))
        self.assertEqual(loaded['type'], 'test.note/1')
        self.assertEqual(loaded['name'], 'first')
        self.assertEqual(loaded['origin']['by'], 'file')
        self.assertEqual(loaded['origin']['file']['name'], 'first.json')
        self.assertTrue(loaded['isOriginThere'])
        self.assertEqual(self.call('item/read', resource=COUNT, item=loaded['id'])['data']['lineList'], ['a', 'b'])
        self.assertEqual(self.call('item/read', resource=COUNT, item=loaded['id'], part='/lineList/1')['data'], 'b')
        # removed whenever asked; removing the folder removes the instance whole
        self.call('item/remove', resource=COUNT, item=loaded['id'])
        self.assertEqual(self.call('item/list', resource=COUNT)['itemList'], [])
        shutil.rmtree(folder)
        self.assertEqual(self.call('item/list', resource=COUNT)['itemList'], [])

    def test_load_refused(self):
        bad = os.path.join(self.dir, 'bad.json')
        with open(bad, 'w', encoding='utf-8') as file:
            json.dump({'format': 'test.note/1', 'lineList': [1]}, file)
        self.assertIn('/lineList/0', self.refused('item/load', resource=COUNT, file=bad))
        other = os.path.join(self.dir, 'other.json')
        with open(other, 'w', encoding='utf-8') as file:
            json.dump({'format': 'test.book/1'}, file)
        self.assertIn('loads', self.refused('item/load', resource=COUNT, file=other))
        self.assertIn('no file', self.refused('item/load', resource=COUNT, file=os.path.join(self.dir, 'none.json')))
        self.assertEqual(self.call('item/list', resource=COUNT)['itemList'], [])

    def test_action_execution_reference(self):
        note = self.call('item/load', resource=COUNT, file=self.note_file('n.json', ['a', 'b', 'c']))['item']
        found = self.call('item/find', type='test.note/1')['itemList']
        self.assertEqual([one['ref']['item'] for one in found], [note['id']])
        self.assertEqual(found[0]['serves']['how'], 'same')
        self.assertEqual(found[0]['origin']['by'], 'file')
        run = self.call('action/run', resource=COUNT, action='count', param={'factor': 2}, input={'note': found[0]['ref']})['execution']
        self.assertEqual(run['state'], 'done')
        self.assertEqual(run['summary'], {'count': 6})
        self.assertEqual([one['state'] for one in run['stateList']], ['running', 'done'])
        self.assertEqual(run['inputList'][0]['ref']['item'], note['id'])
        self.assertEqual(run['inputList'][0]['state'], 'found')
        made = run['outputList'][0]['ref']
        self.assertEqual(self.call('item/read', resource=COUNT, item=made['item'])['data'], {'format': 'test.count/1', 'count': 6})
        item = self.call('item/get', resource=COUNT, item=made['item'])['item']
        self.assertEqual(item['origin'], {'by': 'execution', 'execution': run['id'], 'output': 'count'})
        self.assertEqual(item['name'], '6 lines')
        self.assertTrue(item['isOriginThere'])
        # the execution names, never copies: what it took removed, it says it is gone, and stays
        self.call('item/remove', resource=COUNT, item=note['id'])
        again = self.call('execution/get', resource=COUNT, execution=run['id'])['execution']
        self.assertEqual(again['inputList'][0]['state'], 'gone')
        self.assertIn('not in', again['inputList'][0]['why'])
        self.assertEqual(again['outputList'][0]['state'], 'found')
        # the execution removed: the item it gave stays, and says its origin is gone
        self.call('execution/remove', resource=COUNT, execution=run['id'])
        item = self.call('item/get', resource=COUNT, item=made['item'])['item']
        self.assertFalse(item['isOriginThere'])
        self.assertEqual(self.call('execution/list', resource=COUNT)['executionList'], [])

    def test_action_refused_and_failed(self):
        note = self.call('item/load', resource=COUNT, file=self.note_file('n.json', ['a']))['item']
        ref = note['ref']
        self.assertIn('needs', self.refused('action/run', resource=COUNT, action='count'))
        self.assertIn('factor', self.refused('action/run', resource=COUNT, action='count', param={'factor': 0}, input={'note': ref}))
        self.assertIn('takes no', self.refused('action/run', resource=COUNT, action='count', input={'note': ref, 'other': ref}))
        self.assertIn('no action', self.refused('action/run', resource=COUNT, action='none'))
        self.assertIn('not in', self.refused('action/run', resource=COUNT, action='count', input={'note': {**ref, 'item': 'gone0000'}}))
        # nothing refused before it ran left an execution; what a run meets is the state of its execution
        self.assertEqual(self.call('execution/list', resource=COUNT)['executionList'], [])
        run = self.call('action/run', resource=COUNT, action='count', param={'isBroken': True}, input={'note': ref})['execution']
        self.assertEqual(run['state'], 'failed')
        self.assertIn('told to break', run['error'])
        self.assertEqual(run['outputList'], [])
        # a plugin whose action has no code says so
        self.assertIn('no code', self.refused('action/run', resource=BOOK, action='bind'))

    def test_found_by_type_in_another_plugin_and_parts(self):
        book = os.path.join(self.dir, 'book.json')
        with open(book, 'w', encoding='utf-8') as file:
            json.dump({'format': 'test.book/1', 'cover': {'lineList': ['title'], 'isLong': True}, 'noteList': [{'lineList': ['a', 'b']}, {'lineList': ['c'], 'isLong': True}]}, file)
        held = self.call('item/load', resource=BOOK, file=book)['item']
        found = self.call('item/find', type='test.note/1')['itemList']
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['ref']['resource']['kind'], 'note-book')
        self.assertEqual(found[0]['serves']['how'], 'part')
        self.assertEqual([part['at'] for part in found[0]['serves']['partList']], ['/cover', '/noteList/*'])
        # a part named is handed over; several parts and none named is refused in words
        self.assertIn('say which', self.refused('action/run', resource=COUNT, action='count', input={'note': found[0]['ref']}))
        run = self.call('action/run', resource=COUNT, action='count', input={'note': {**found[0]['ref'], 'part': '/noteList/0'},
                                                                              'moreList': [{**found[0]['ref'], 'part': '/cover'}, {**found[0]['ref'], 'part': '/noteList/1'}]})['execution']
        self.assertEqual(run['summary'], {'count': 4})
        self.assertEqual([(one['name'], one['ref']['part']) for one in run['inputList']], [('note', '/noteList/0'), ('moreList', '/cover'), ('moreList', '/noteList/1')])
        # a narrowed type asked for: what does not meet its condition is refused; an action not recorded keeps no execution
        count_before = len(self.call('execution/list', resource=COUNT)['executionList'])
        self.assertIn('no long note', self.refused('action/run', resource=COUNT, action='peek', input={'note': {**found[0]['ref'], 'part': '/noteList/0'}}))
        peek = self.call('action/run', resource=COUNT, action='peek', input={'note': {**found[0]['ref'], 'part': '/noteList/1'}})
        self.assertEqual(peek, {'answer': {'first': 'c'}})
        self.assertEqual(len(self.call('execution/list', resource=COUNT)['executionList']), count_before)
        # the item written again: the reference says it changed
        from dmt.kind.kind_store import ItemFolder
        ItemFolder(self.project.path('plugin', 'note-book', 'item'), kind_set().types).put('test.book/1', {'format': 'test.book/1', 'noteList': []}, 'book', {'by': 'person'}, item_id=held['id'])
        self.assertEqual(ref_state(self.project, found[0]['ref'])['state'], 'changed')
        self.assertEqual(ref_state(self.project, {**found[0]['ref'], 'resource': {'kind': 'nothing', 'id': 'x'}})['state'], 'unreached')

    def test_item_copied_from_another_resource(self):
        book = os.path.join(self.dir, 'book.json')
        with open(book, 'w', encoding='utf-8') as file:
            json.dump({'format': 'test.book/1', 'noteList': [{'lineList': ['a', 'b']}, {'lineList': ['c'], 'isLong': True}]}, file)
        held = self.call('item/load', resource=BOOK, file=book)['item']
        # a part of an item of another plugin copied in: held as what it serves for, saying what it was copied from
        copied = self.call('item/copy', resource=COUNT, item={**held['ref'], 'part': '/noteList/1'})['item']
        self.assertEqual((copied['type'], copied['name'], copied['origin']['by']), ('test.note/1', 'book', 'copy'))
        self.assertEqual(copied['origin']['from']['part'], '/noteList/1')
        self.assertEqual(copied['origin']['from']['resource']['kind'], 'note-book')
        self.assertTrue(copied['isOriginThere'])
        # a part says nothing of its type: an item of its own says it
        self.assertEqual(self.call('item/read', resource=COUNT, item=copied['id'])['data'], {'format': 'test.note/1', 'lineList': ['c'], 'isLong': True})
        named = self.call('item/copy', resource=COUNT, item={**held['ref'], 'part': '/noteList/0'}, name='First note', type='test.note/1')['item']
        self.assertEqual(named['name'], 'First note')
        # what it holds itself, copied again: a duplicate of its own
        run = self.call('action/run', resource=COUNT, action='count', input={'note': copied['ref']})['execution']
        again = self.call('item/copy', resource=COUNT, item=run['outputList'][0]['ref'])['item']
        self.assertEqual((again['type'], again['origin']['from']['item']), ('test.count/1', run['outputList'][0]['ref']['item']))
        # refused in words: a whole book is no note; a type it keeps no copy of; what is not there; what names nothing
        self.assertIn('keeps copies of test.count/1, test.note/1', self.refused('item/copy', resource=COUNT, item=held['ref']))
        self.assertIn('keeps no copy of test.book/1', self.refused('item/copy', resource=COUNT, item=held['ref'], type='test.book/1'))
        self.assertIn('any more', self.refused('item/copy', resource=COUNT, item={**held['ref'], 'item': 'nothing'}))
        self.assertIn('names an item', self.refused('item/copy', resource=COUNT, item='x'))
        self.assertIn('holds nothing at', self.refused('item/copy', resource=COUNT, item={**held['ref'], 'part': '/noteList/5'}))
        # the original removed: the copy stays, saying what it came from is gone
        self.call('item/remove', resource=BOOK, item=held['id'])
        kept = self.call('item/get', resource=COUNT, item=copied['id'])['item']
        self.assertFalse(kept['isOriginThere'])
        self.assertIn('not in', kept['why'])
        self.assertEqual(self.call('item/read', resource=COUNT, item=copied['id'])['data']['lineList'], ['c'])

    def test_special_export_never_held(self):
        note = self.call('item/load', resource=COUNT, file=self.note_file('n.json', ['a', 'b']))['item']
        run = self.call('action/run', resource=COUNT, action='count', input={'note': note['ref']})['execution']
        made = run['outputList'][0]['ref']
        listed = self.call('export/list', type='test.count/1')['exportList']
        self.assertEqual([(one['kind'], one['id'], one['gives']['extension']) for one in listed], [('note-count', 'text', '.txt')])
        self.assertEqual(self.call('export/list', type='test.note/1')['exportList'], [])
        count_before = len(self.call('item/list', resource=COUNT)['itemList'])
        answer = self.call('export/run', resource=COUNT, export='text', item=made, param={'word': 'lines'})
        self.assertEqual(base64.b64decode(answer['base64']).decode(), 'lines: 2\n')
        self.assertEqual(answer['fileName'], '2 lines.txt')
        to = os.path.join(self.dir, 'out')
        os.makedirs(to)
        written = self.call('export/run', resource=COUNT, export='text', item=made, to=to)
        with open(written['path'], encoding='utf-8') as file:
            self.assertEqual(file.read(), 'count: 2\n')
        # never held: a record of it is kept, naming the item
        self.assertEqual(len(self.call('item/list', resource=COUNT)['itemList']), count_before)
        records = self.call('export/record/list', resource=COUNT)['recordList']
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]['item']['item'], made['item'])
        self.assertEqual(records[0]['state'], 'found')
        self.assertIn('note', self.refused('export/run', resource=COUNT, export='text', item=note['ref']))

    def test_item_file_round_trip(self):
        note = self.call('item/load', resource=COUNT, file=self.note_file('n.json', ['a', 'b']))['item']
        to = os.path.join(self.dir, 'kept.json')
        self.call('item/file', resource=COUNT, item=note['id'], to=to)
        self.call('item/remove', resource=COUNT, item=note['id'])
        again = self.call('item/load', resource=COUNT, file=to)['item']
        self.assertEqual(again['type'], 'test.note/1')
        self.assertEqual(again['name'], 'n')
        self.assertEqual(again['origin']['file']['name'], 'kept.json')
        self.assertEqual(self.call('item/read', resource=COUNT, item=again['id'])['data']['lineList'], ['a', 'b'])
        self.assertEqual([one['ref']['item'] for one in item_find(self.project, 'test.note/1')], [again['id']])
        self.assertEqual(resource_list(self.project, 'note-count'), [{'kind': 'note-count', 'id': 'note-count', 'name': 'Note counting'}])


class TestHosted(TestPlugin):
    """the same, the two plugins run through their hosts (doc/dmt_core_resource.md#either-main-program-runs-any-plugin):
    a child process each, keeping the folder of its instance, handed what it takes and never asking back"""
    HOSTED = 'note-count,note-book'

    def test_instance_is_a_folder(self):
        self.assertTrue(next(kind for kind in self.call('kind/list')['kindList'] if kind['id'] == 'note-count')['isHosted'])
        super().test_instance_is_a_folder()

    def test_the_host_started_again_keeps_what_it_held(self):
        from dmt.kind.kind_host import host_stop_all
        note = self.call('item/load', resource=COUNT, file=self.note_file('n.json', ['a', 'b']))['item']
        run = self.call('action/run', resource=COUNT, action='count', input={'note': note['ref']})['execution']
        host_stop_all()
        # what it kept is its folder: another host of it reads the same
        self.assertEqual([one['id'] for one in self.call('execution/list', resource=COUNT)['executionList']], [run['id']])
        self.assertEqual(self.call('item/read', resource=COUNT, item=run['outputList'][0]['ref']['item'])['data']['count'], 2)

    def test_the_protocol(self):
        """the host asked as another program asks it: a line in, a line out"""
        import subprocess
        import sys
        from dmt.kind.kind_host import BACKEND_DIR
        env = {**os.environ, 'PYTHONPATH': BACKEND_DIR, 'DMT_KIND_HOSTED': ''}
        child = subprocess.Popen([sys.executable, '-m', 'dmt.kind.kind_host', '--workspace', self.project.root, '--kind', 'note-count'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, env=env, cwd=BACKEND_DIR, text=True, encoding='utf-8')
        try:
            self.assertEqual(json.loads(child.stdout.readline()), {'event': 'ready', 'kind': 'note-count'})

            def ask(name, **param):
                child.stdin.write(json.dumps({'id': name, 'name': name, 'param': param}) + '\n')
                child.stdin.flush()
                said = json.loads(child.stdout.readline())
                self.assertEqual(said['id'], name)
                return said['answer']

            described = ask('describe')['data']
            self.assertEqual((described['kind']['id'], described['actionList'], described['exportList']), ('note-count', ['count', 'peek'], ['text']))
            handed = {'name': 'note', 'ref': {'resource': {'kind': 'elsewhere', 'id': 'x', 'name': 'Elsewhere'}, 'item': 'n1', 'type': 'test.note/1', 'name': 'a note'},
                      'record': {'id': 'n1', 'type': 'test.note/1', 'name': 'a note'}, 'data': {'format': 'test.note/1', 'lineList': ['a', 'b', 'c']}}
            run = ask('action/run', action='count', param={'factor': 3}, inputList=[handed])
            self.assertEqual((run['code'], run['data']['execution']['summary']), (0, {'count': 9}))
            # the execution names what it was handed, as the main program named it
            self.assertEqual(run['data']['execution']['inputList'], [{'name': 'note', 'ref': handed['ref']}])
            made = run['data']['execution']['outputList'][0]['ref']['item']
            self.assertEqual(ask('item/read', item=made)['data']['data'], {'format': 'test.count/1', 'count': 9})
            self.assertEqual([one['id'] for one in ask('item/list', type='test.count/1')['data']['itemList']], [made])
            written = ask('export/run', export='text', param={}, item={'ref': {'resource': COUNT, 'item': made, 'type': 'test.count/1'}, 'record': {'id': made, 'name': '9 lines'}, 'data': {'count': 9}})
            self.assertEqual(base64.b64decode(written['data']['base64']).decode(), 'count: 9\n')
            for name, param, word in (('action/run', {'action': 'count'}, 'needs'), ('action/run', {'action': 'none'}, 'no action'), ('nothing/at-all', {}, 'answers no'),
                                      ('item/read', {'item': 'gone0000'}, 'no item')):
                refused = ask(name, **param)
                self.assertNotEqual(refused['code'], 0, name)
                self.assertIn(word, refused['message'])
            child.stdin.write('not json\n')
            child.stdin.flush()
            self.assertEqual(json.loads(child.stdout.readline())['answer']['code'], -1)
            self.assertEqual(ask('execution/list')['code'], 0)
        finally:
            child.stdin.close()
            child.wait(timeout=5)
            child.stdout.close()



class TestCoreActivity(unittest.TestCase):
    """What was done on a resource of the core is what Activity keeps of it (dmt/kind/core_activity.py): a request
    sent to a database, a connection or a pool is an execution of it, with what it gave"""

    def setUp(self):
        from tests.fixture import ExampleProject
        kind_set_reset()
        self.example = ExampleProject(row_count=1)
        self.addCleanup(self.example.close)
        self.root = self.example.project.root

    def call(self, api_name, **param):
        answer = api_call(api_name, {'project': self.root, **param})
        self.assertEqual(answer['code'], 0, f'{api_name}: {answer["message"]}')
        return answer['data']

    def test_the_scans_of_a_database_are_its_executions_and_its_scan_results_say_them(self):
        database = {'kind': 'database', 'id': 'legacy'}
        self.assertEqual(self.call('execution/list', resource=database)['executionList'], [])
        # nothing of Activity names the scan results the example made: nothing more is known of them
        before = {one['id']: one for one in self.call('item/list', resource=database)['itemList']}
        self.assertEqual({one['origin']['by'] for one in before.values() if one['type'] == 'dmt.table-scan/1'}, {'before'})
        for action in ('scan-all', 'scan-table-list', 'nothing'):
            self.call('message/send', kind='database.scan', target='/database/legacy', param={'action': action})
        self.call('message/send', kind='connection.test', target='/connection/legacy-local', param={})
        done = self.call('execution/list', resource=database)['executionList']
        self.assertEqual([(one['label'], one['state'], one['keptBy'], [(out['ref']['type'], out['state']) for out in one['outputList']]) for one in done], [
            ('Scan the database', 'failed', 'activity', []),
            ('Scan: table names', 'done', 'activity', [('dmt.table-name-list/1', 'found')]),
            ('Scan: every table', 'done', 'activity', [('dmt.table-scan/1', 'found')])])
        self.assertIn('a scan is one of', done[0]['error'])
        # what a scan made says the run that last made it; the run is there as long as Activity keeps it
        scan = next(one for one in self.call('item/list', resource=database)['itemList'] if one['type'] == 'dmt.table-scan/1')
        self.assertEqual((scan['origin'], scan['isOriginThere']), ({'by': 'execution', 'execution': done[2]['id'], 'output': 'result'}, True))
        self.assertEqual(self.call('execution/get', resource=database, execution=done[2]['id'])['execution']['action'], 'database.scan')
        answer = api_call('execution/remove', {'project': self.root, 'resource': database, 'execution': done[2]['id']})
        self.assertIn('kept by Activity', answer['message'])
        # a connection and a pool hold nothing; what was done on them is listed the same way
        connection = {'kind': 'connection', 'id': 'legacy-local'}
        self.assertEqual([(one['label'], one['state']) for one in self.call('execution/list', resource=connection)['executionList']], [('Test the connection', 'done')])
        self.assertEqual(self.call('item/list', resource=connection)['itemList'], [])
        self.assertIn('pool', [one['id'] for one in self.call('kind/list')['kindList']])
        self.call('message/clear')
        self.assertEqual(self.call('execution/list', resource=database)['executionList'], [])
        scan = next(one for one in self.call('item/list', resource=database)['itemList'] if one['type'] == 'dmt.table-scan/1')
        self.assertEqual(scan['origin']['by'], 'before')

if __name__ == '__main__':
    unittest.main()
