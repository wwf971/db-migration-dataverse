"""Migration check input (doc/chk_impl_input.md): the format of its resources, its workspace apart from
every other, its resources as files, what a resource lacks, packs, tables found in a database of the
input workspace, its graph and its apis. What the Migration check makes of a pack: test_check_input_import.py;
a resource as an Excel workbook: test_check_input_excel.py."""
from __future__ import annotations

import base64
import io
import os
import shutil
import tempfile
import unittest
import zipfile

from dmt.api.registry import api_call
from dmt.check_input import input_format as fmt
from dmt.check_input.input_home import INPUT_ROLE, input_dir, input_project
from dmt.check_input.input_pack import MANIFEST_NAME, PACK_FORMAT, pack_build, pack_describe, pack_import, pack_read, pack_select
from dmt.check_input.input_problem import problem_list_of
from dmt.check_input.input_store import InputStore
from dmt.core.error import DmtError
from dmt.core.project import project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt_example.migration_small import example_schema_read, local_database_create, seed_rows
from dmt.schema.database_object import DatabaseObject
from dmt.util.fileio import yaml_dump, yaml_read


def table(logical: str, name: str, more=()) -> dict:
    return {'logical': logical, 'name': name, 'primaryId': f'{logical}id', 'columnList': [
        {'logical': f'{logical}id', 'name': 'ID', 'type': 'Uniqueidentifier'}, {'logical': 'new_name', 'name': '名前', 'type': 'String'},
        {'logical': 'new_kind', 'name': '種別', 'type': 'Picklist', 'choice': 'new_kind'}, *more]}


class InputCase(unittest.TestCase):
    """a temporary data folder and, beside it, the input workspace it gets"""

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix='dmt-input-test-')
        self.kept = {key: os.environ.get(key) for key in ('DMT_DATA_DIR', 'DMT_INPUT_DATA_DIR')}
        os.environ['DMT_DATA_DIR'] = os.path.join(self.base, 'data')
        os.environ.pop('DMT_INPUT_DATA_DIR', None)
        self.project = input_project()
        self.store = InputStore(self.project)

    def tearDown(self):
        for key, value in self.kept.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.base, ignore_errors=True)

    def call(self, api_name: str, **param) -> dict:
        out = api_call(api_name, {'project': self.project.root, **param})
        self.assertEqual(out['code'], 0, out)
        return out['data']

    def action_make(self, source='new_member', target='new_member2', **more) -> dict:
        return self.store.create('action', {'source': {'table': table(source, '会員')}, 'target': {'table': table(target, '会員情報')},
                                            'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}], **more})


class TestFormat(unittest.TestCase):
    def test_a_resource_is_put_in_its_form_and_stays_so(self):
        said = {'kind': 'action', 'id': 'a1', 'name': ' Members ', 'check': 'row-compare', 'source': {'table': table('new_member', '会員')}, 'target': {'table': table('new_member2', '会員情報')},
                'filter': {'op': 'and', 'itemList': [{'column': 'statecode', 'op': 'eq', 'value': 0}, {'op': 'not', 'itemList': [{'column': 'new_name', 'op': 'is-empty'}]}, {'op': 'or', 'itemList': []}]},
                'rowSet': {'idList': ['{3F2A0000-0000-0000-0000-000000000001}', '3f2a0000-0000-0000-0000-000000000001']},
                'identify': {'by': 'key', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'stepList': [{'op': 'trim'}, {'op': 'replace', 'pattern': 'a', 'with': 'b', 'junk': 1}]}]},
                'columnList': [{'source': 'new_name', 'target': 'new_name'}, {'source': 'new_kind', 'target': 'new_kind', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': 'm1', 'name': 'Kind'}}},
                               {'target': 'new_name', 'compare': 'pipeline', 'stepList': [{'op': 'const', 'value': 'x'}]},
                               {'source': 'new_owner', 'target': 'new_owner', 'compare': 'lookup', 'lookup': {'by': 'record', 'match': {'op': 'and', 'itemList': [{'source': 'fullname', 'target': 'fullname'}]}}},
                               {'source': 'createdon', 'compare': 'ignore', 'reason': 'written by the platform'}], 'batchSize': 500, 'isDisabled': False, 'somethingElse': 1}
        checked = fmt.resource_check(said)
        self.assertEqual(checked['format'], fmt.FORMAT)
        self.assertEqual(checked['name'], 'Members')
        self.assertEqual(list(checked)[:4], ['format', 'kind', 'id', 'name'])
        self.assertEqual(checked['rowSet'], {'idList': ['3f2a0000-0000-0000-0000-000000000001']})
        self.assertEqual(checked['columnList'][0]['compare'], 'same')
        # what the format does not say is left out, and said: an empty group, a key of no step, a key of the resource
        self.assertEqual(len(checked['filter']['itemList']), 2)
        self.assertEqual(checked['identify']['columnList'][0]['stepList'][1], {'op': 'replace', 'pattern': 'a', 'with': 'b'})
        self.assertNotIn('isDisabled', checked)
        self.assertEqual(fmt.resource_unknown_key_list(said), ['somethingElse'])
        # put in its form twice, it is the same: a file read and written again does not move
        self.assertEqual(fmt.resource_check(checked), checked)
        self.assertEqual(fmt.resource_check(yaml_read_text(yaml_dump(checked))), checked)
        self.assertEqual(sorted((kind, rid) for kind, rid, _name, _where in fmt.reference_list(checked)), [('choice-map', 'm1')])

    def test_what_no_list_of_the_format_holds_is_refused(self):
        base = {'kind': 'action', 'id': 'a1'}
        for wrong in ({'kind': 'thing'}, {'check': 'row-sum'}, {'columnList': [{'source': 'a', 'compare': 'alike'}]}, {'columnList': [{'compare': 'same'}]},
                      {'identify': {'by': 'name'}}, {'filter': {'column': 'a', 'op': 'like', 'value': 1}}, {'columnList': [{'source': 'a', 'target': 'a', 'compare': 'pipeline', 'stepList': [{'op': 'map'}]}]},
                      {'check': 'row-count', 'rowSet': {'idList': ['3f2a0000-0000-0000-0000-000000000001']}}, {'rowSet': {'idList': ['not an id']}},
                      {'source': {'table': {'logical': 'bad name', 'columnList': []}}}, {'id': 'Bad Id'}, {'batchSize': 0},
                      # a NOT takes exactly one item: several are put in a group inside it
                      {'filter': {'op': 'not', 'itemList': [{'column': 'a', 'op': 'is-empty'}, {'column': 'b', 'op': 'is-empty'}]}},
                      {'columnList': [{'source': 'a', 'target': 'a', 'compare': 'lookup', 'lookup': {'by': 'record', 'match': {'op': 'not', 'itemList': [{'source': 'x', 'target': 'x'}, {'source': 'y', 'target': 'y'}]}}}]}):
            with self.assertRaises(DmtError, msg=str(wrong)):
                fmt.resource_check({**base, **wrong})
        with self.assertRaises(DmtError):
            fmt.resource_check({'kind': 'plan', 'id': 'p1', 'option': {'batchSize': 'many'}})
        with self.assertRaises(DmtError):
            fmt.resource_check({'kind': 'scope', 'id': 's1', 'groupList': [{'id': 'g1', 'name': 'all'}]})

    def test_a_later_format_is_said_and_another_refused(self):
        with self.assertRaises(DmtError) as raised:
            fmt.resource_check({'format': 'dmt.check-input/2', 'kind': 'scope', 'id': 's1'})
        self.assertIn('update the tool', raised.exception.message)
        with self.assertRaises(DmtError):
            fmt.resource_check({'format': 'dmt.check-plan/3', 'kind': 'scope', 'id': 's1'})
        # a file saying no format is of this one: written by hand from the document
        self.assertEqual(fmt.resource_check({'kind': 'scope', 'id': 's1'})['format'], fmt.FORMAT)

    def test_the_other_kinds(self):
        plan = fmt.resource_check({'kind': 'plan', 'id': 'p1', 'name': 'P', 'source': {'name': 'Legacy'}, 'actionList': [{'id': 'a1', 'name': 'A'}], 'option': {'batchSize': 500, 'pageSize': None},
                                   'scope': {'source': {'table': {'id': 's1', 'name': 'S'}}}})
        self.assertEqual(plan['option'], {'batchSize': 500})
        self.assertEqual(plan['target'], {'name': ''})
        self.assertEqual({(kind, rid) for kind, rid, _n, _w in fmt.reference_list(plan)}, {('action', 'a1'), ('scope', 's1')})
        with self.assertRaises(DmtError):
            fmt.resource_check({'kind': 'plan', 'id': 'p1', 'actionList': [{'id': 'a1'}, {'id': 'a1'}]})
        scope = fmt.resource_check({'kind': 'scope', 'id': 's1', 'type': 'choice', 'groupList': [{'id': 'g1', 'name': 'Masters'}], 'itemList': [{'logical': 'new_kind', 'groupList': ['g1', 'gone']}, {'name': '種別'}]})
        self.assertEqual(scope['itemList'][0]['groupList'], ['g1'])
        mapping = fmt.resource_check({'kind': 'choice-map', 'id': 'm1', 'name': 'Kind', 'source': {'choice': 'new_kind', 'optionList': [{'value': 1, 'label': 'A'}]}, 'optionList': [{'source': 1, 'target': None}]})
        self.assertEqual(mapping['onMissing'], 'fail')
        self.assertEqual(mapping['optionList'], [{'source': 1, 'target': None}])


def yaml_read_text(text: str) -> dict:
    from dmt.util.fileio import yaml_parse
    return yaml_parse(text)


class TestWorkspace(InputCase):
    def test_the_input_workspace_is_a_folder_of_its_own_no_other_tool_opens(self):
        self.assertEqual(input_dir(), os.path.join(self.base, 'data-input'))
        self.assertEqual(self.project.data.get('role'), INPUT_ROLE)
        said = api_call('check-input/workspace', {})['data']
        self.assertEqual(os.path.realpath(said['root']), os.path.realpath(self.project.root))
        # the workspace of the tools is another folder, and never this one
        main = api_call('home/workspace', {})['data']
        self.assertNotEqual(os.path.realpath(main['root']), os.path.realpath(self.project.root))
        self.assertTrue(os.path.realpath(main['root']).startswith(os.path.realpath(os.path.join(self.base, 'data'))))
        self.assertEqual(api_call('project/open', {'dir': self.project.root})['code'], -4)
        # nor does a workspace of the tools hold an input resource
        self.assertEqual(api_call('check-input/resource/list', {'project': main['root']})['code'], -4)
        with self.assertRaises(DmtError):
            InputStore(project_init(os.path.join(self.base, 'other'), 'other'))

    def test_a_folder_named_for_it_is_taken_and_one_of_another_tool_refused(self):
        os.environ['DMT_INPUT_DATA_DIR'] = os.path.join(self.base, 'elsewhere')
        self.assertEqual(input_project().root, os.path.join(self.base, 'elsewhere'))
        os.environ['DMT_INPUT_DATA_DIR'] = project_init(os.path.join(self.base, 'main-project'), 'main').root
        with self.assertRaises(DmtError):
            input_project()


class TestStore(InputCase):
    def test_a_resource_is_a_file_of_the_format(self):
        action = self.action_make()
        path = self.store.file('action', action['id'])
        self.assertEqual(path, os.path.join(self.project.root, 'input', 'action', f'{action["id"]}.yaml'))
        on_disk = yaml_read(path)
        self.assertEqual(on_disk, action)
        self.assertEqual(on_disk['format'], fmt.FORMAT)
        with open(path, encoding='utf-8') as stream:
            self.assertTrue(stream.read().startswith('# A resource of Migration check input'))
        self.assertEqual(fmt.name_shown(action), '会員 → 会員情報')
        # a plan, a scope and a mapping are named when made; an action may stay without a name
        self.assertEqual(self.store.create('plan')['name'], 'Migration check plan 1')
        self.assertEqual(self.store.create('plan')['name'], 'Migration check plan 2')
        self.assertEqual(self.store.create('action')['name'], '')

    def test_changed_copied_removed(self):
        action = self.action_make()
        changed = self.store.update('action', action['id'], {'note': 'looked at', 'id': 'another', 'kind': 'plan', 'columnList': []})
        self.assertEqual((changed['id'], changed['kind'], changed['note'], changed['columnList']), (action['id'], 'action', 'looked at', []))
        self.assertEqual(self.store.update('action', action['id'], {'note': None}).get('note'), None)
        # what the format does not say is refused whole: the file stays as it was
        with self.assertRaises(DmtError):
            self.store.update('action', action['id'], {'check': 'row-sum'})
        self.assertEqual(self.store.get('action', action['id'])['check'], 'row-compare')
        named = self.store.update('action', action['id'], {'name': 'Members'})
        copy = self.store.duplicate('action', action['id'])
        self.assertNotEqual(copy['id'], action['id'])
        self.assertEqual((copy['name'], copy['source']), ('Members (copy)', named['source']))
        self.assertEqual(self.store.duplicate('action', action['id'])['name'], 'Members (copy) 2')
        self.store.remove('action', copy['id'])
        self.assertIsNone(self.store.find('action', copy['id']))
        with self.assertRaises(DmtError):
            self.store.get('action', copy['id'])

    def test_what_names_a_resource_and_a_name_that_follows(self):
        action = self.action_make()
        mapping = self.store.create('choice-map', {'optionList': [{'source': 1, 'target': 10}]}, 'Kind')
        self.store.update('action', action['id'], {'columnList': [{'source': 'new_kind', 'target': 'new_kind', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': 'Kind'}}}]})
        plan = self.store.create('plan', {'actionList': [{'id': action['id'], 'name': ''}]}, 'P')
        self.assertEqual([one['id'] for one in self.store.used_by('action', action['id'])], [plan['id']])
        self.assertEqual([one['id'] for one in self.store.used_by('choice-map', mapping['id'])], [action['id']])
        # renamed by its path, as every resource is: the name follows where others name it
        said = self.call('resource/rename', path=f'/check-input/choice-map/{mapping["id"]}', name='Kind of member')
        self.assertEqual(said['name'], 'Kind of member')
        self.assertEqual(self.store.get('action', action['id'])['columnList'][0]['choice']['map'], {'ref': mapping['id'], 'name': 'Kind of member'})
        self.call('resource/rename', path=f'/check-input/action/{action["id"]}', name='Members')
        self.assertEqual(self.store.get('plan', plan['id'])['actionList'], [{'id': action['id'], 'name': 'Members'}])
        # removed whatever names it: what named it says so, and goes on
        gone = self.store.remove('action', action['id'])
        self.assertEqual([one['id'] for one in gone['usedByList']], [plan['id']])
        problem = problem_list_of(self.store.get('plan', plan['id']), self.store.find)
        self.assertEqual([(one['level'], one['code'], one['name']) for one in problem], [('warning', 'reference-missing', 'Members')])

    def test_a_file_written_wrongly_by_hand_is_said_not_lost(self):
        action = self.action_make()
        with open(self.store.file('action', action['id']), 'a', encoding='utf-8') as stream:
            stream.write('check: row-sum\n')
        found = self.store.find('action', action['id'])
        self.assertIn('its file is not read', found['problem'])
        self.assertEqual([one['code'] for one in problem_list_of(found)], ['unread'])
        listed = self.call('check-input/resource/list', kind='action')['resourceList']
        self.assertEqual((listed[0]['id'], listed[0]['errorCount']), (action['id'], 1))
        with self.assertRaises(DmtError):
            self.store.update('action', action['id'], {'note': 'x'})


class TestProblem(InputCase):
    def test_what_an_action_lacks_is_said_never_refused(self):
        empty = self.store.create('action')
        self.assertEqual([(one['code'], one['side']) for one in problem_list_of(empty)], [('table-none', 'source'), ('table-none', 'target')])
        action = self.action_make(filter={'column': 'statecode', 'op': 'eq', 'value': 0}, identify={'by': 'key', 'columnList': [{'source': 'new_code', 'target': ''}]},
                                  columnList=[{'source': 'new_name', 'compare': 'same'}, {'source': 'new_name', 'target': 'new_gone', 'compare': 'same'},
                                              {'source': 'new_kind', 'target': 'new_kind', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': 'nowhere', 'name': 'Kind'}}},
                                              {'source': 'new_kind', 'target': 'new_name', 'compare': 'lookup', 'lookup': {'by': 'record'}}])
        code_list = [one['code'] for one in problem_list_of(action, self.store.find)]
        for code in ('filter-column-missing', 'key-column-missing', 'key-column-none', 'rule-target-none', 'rule-twice', 'rule-column-missing', 'reference-missing', 'rule-lookup-type', 'rule-record-none'):
            self.assertIn(code, code_list)
        count = self.store.create('action', {'check': 'row-count', 'source': {'table': table('a', 'A')}, 'target': {'table': table('b', 'B')}})
        self.assertEqual(problem_list_of(count), [])
        ok = self.action_make()
        self.assertEqual(problem_list_of(ok, self.store.find), [])
        self.store.update('action', ok['id'], {'columnList': []})
        self.assertEqual([one['code'] for one in problem_list_of(self.store.get('action', ok['id']))], ['rule-none'])

    def test_a_plan_says_its_actions_and_scopes(self):
        action = self.store.create('action')
        scope = self.store.create('scope', {'type': 'choice'}, 'S')
        plan = self.store.create('plan', {'actionList': [{'id': action['id'], 'name': ''}], 'scope': {'source': {'table': {'id': scope['id'], 'name': 'S'}}, 'target': {'table': {'id': 'gone', 'name': 'Gone'}}}}, 'P')
        found = {(one['code'], one.get('kind')) for one in problem_list_of(plan, self.store.find)}
        self.assertEqual(found, {('action-problem', 'action'), ('scope-type', 'scope'), ('reference-missing', 'scope')})
        self.assertEqual([one['code'] for one in problem_list_of(self.store.create('plan'), self.store.find)], ['action-none'])
        self.assertEqual([one['code'] for one in problem_list_of(self.store.get('scope', scope['id']))], ['item-none'])


class TestPack(InputCase):
    def plan_make(self):
        mapping = self.store.create('choice-map', {'source': {'choice': 'new_kind'}, 'target': {'choice': 'new_kind'}, 'optionList': [{'source': 1, 'target': 10}]}, 'Kind')
        action = self.action_make(columnList=[{'source': 'new_kind', 'target': 'new_kind', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': 'Kind'}}}])
        scope = self.store.create('scope', {'itemList': [{'logical': 'new_member'}]}, 'Members')
        plan = self.store.create('plan', {'actionList': [{'id': action['id'], 'name': ''}, {'id': 'gone', 'name': 'Gone'}], 'scope': {'source': {'table': {'id': scope['id'], 'name': 'Members'}}}}, 'P')
        return plan, action, mapping, scope

    def test_what_a_resource_names_goes_with_it(self):
        plan, action, mapping, scope = self.plan_make()
        selected = pack_select(self.store, [{'kind': 'plan', 'id': plan['id']}])
        self.assertEqual([(one['kind'], one['id']) for one in selected['resourceList']], [('plan', plan['id']), ('action', action['id']), ('scope', scope['id']), ('choice-map', mapping['id'])])
        self.assertEqual({one['kind'] for one in selected['addedList']}, {'action', 'scope', 'choice-map'})
        self.assertEqual([(one['kind'], one['id']) for one in selected['missingList']], [('action', 'gone')])
        alone = pack_select(self.store, [{'kind': 'plan', 'id': plan['id']}], is_named_taken=False)
        self.assertEqual(len(alone['resourceList']), 1)
        with self.assertRaises(DmtError):
            pack_select(self.store, [{'kind': 'plan', 'id': 'nowhere'}])
        with self.assertRaises(DmtError):
            pack_build(self.store, [])

    def test_a_pack_holds_the_files_as_they_are_and_is_read_again(self):
        plan, action, mapping, scope = self.plan_make()
        built = pack_build(self.store, [{'kind': 'plan', 'id': plan['id']}], name='First', description='to try')
        with zipfile.ZipFile(io.BytesIO(built['data'])) as archive:
            self.assertEqual(sorted(archive.namelist()), sorted([MANIFEST_NAME, f'plan/{plan["id"]}.yaml', f'action/{action["id"]}.yaml', f'scope/{scope["id"]}.yaml', f'choice-map/{mapping["id"]}.yaml']))
            with open(self.store.file('action', action['id']), 'rb') as stream:
                self.assertEqual(archive.read(f'action/{action["id"]}.yaml'), stream.read())
        pack = pack_read(built['data'], 'first.zip')
        self.assertEqual((pack['manifest']['format'], pack['manifest']['name']), (PACK_FORMAT, 'First'))
        self.assertEqual({(one['kind'], one['id']): one for one in pack['resourceList']}[('action', action['id'])], self.store.get('action', action['id']))
        said = pack_describe(pack, self.store)
        self.assertEqual({one['state'] for one in said['resourceList']}, {'same'})
        self.assertEqual([(one['id'], one['isHere']) for one in said['missingList']], [('gone', False)])
        self.assertEqual(said['countByKind'], {'versioned-plan': 0, 'plan': 1, 'action': 1, 'scope': 1, 'choice-map': 1})

    def test_what_a_pack_may_not_be(self):
        with self.assertRaises(DmtError):
            pack_read(b'not a zip', 'x.zip')

        def zipped(entry_by_name: dict) -> bytes:
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, 'w') as archive:
                for name, text in entry_by_name.items():
                    archive.writestr(name, text)
            return stream.getvalue()
        manifest = yaml_dump({'format': PACK_FORMAT, 'name': 'x'})
        with self.assertRaises(DmtError):
            pack_read(zipped({'action/a1.yaml': 'kind: action\nid: a1\n'}))
        with self.assertRaises(DmtError):
            pack_read(zipped({MANIFEST_NAME: yaml_dump({'format': 'dmt.resource/1'})}))
        with self.assertRaises(DmtError) as raised:
            pack_read(zipped({MANIFEST_NAME: yaml_dump({'format': 'dmt.pack/9'})}))
        self.assertIn('update the tool', raised.exception.message)
        with self.assertRaises(DmtError):
            pack_read(zipped({MANIFEST_NAME: manifest, '../outside.yaml': 'x: 1\n'}))
        # a file the format refuses is said with why, the others are read; what is no resource is a note
        pack = pack_read(zipped({MANIFEST_NAME: manifest, 'action/a1.yaml': 'kind: action\nid: a1\ncheck: row-sum\n', 'scope/s1.yaml': 'kind: scope\nid: s1\nname: S\nlater: 1\n',
                                 'scope/s2.yaml': 'kind: scope\nid: other\n', 'readme.txt': 'hello'}))
        self.assertEqual([one['id'] for one in pack['resourceList']], ['s1'])
        self.assertEqual(sorted(one['file'] for one in pack['refusedList']), ['action/a1.yaml', 'scope/s2.yaml'])
        self.assertTrue(any('readme.txt' in note for note in pack['noteList']))
        self.assertTrue(any('later' in note for note in pack['noteList']))

    def test_taken_into_a_workspace_by_what_each_is_to_it(self):
        plan, action, mapping, scope = self.plan_make()
        data = pack_build(self.store, [{'kind': 'plan', 'id': plan['id']}])['data']
        # the same as here: left
        self.assertEqual(pack_import(self.store, pack_read(data), 'copy')['count'], {'added': 0, 'replaced': 0, 'copied': 0, 'same': 4, 'skipped': 0, 'extended': 0})
        # one changed here since: kept beside (what the pack names of it follows), replaced, or left
        self.store.update('action', action['id'], {'note': 'changed here'})
        self.store.remove('scope', scope['id'])
        kept = pack_import(self.store, pack_read(data), 'copy')
        self.assertEqual(kept['count'], {'added': 1, 'replaced': 0, 'copied': 1, 'same': 2, 'skipped': 0, 'extended': 0})
        copied = next(one for one in kept['importedList'] if one['state'] == 'copied')
        self.assertEqual((copied['kind'], copied['idBefore']), ('action', action['id']))
        self.assertEqual(self.store.get('action', action['id'])['note'], 'changed here')
        self.assertNotIn('note', self.store.get('action', copied['id']))
        self.assertEqual(pack_import(self.store, pack_read(data), 'skip')['count']['skipped'], 1)
        self.assertEqual(self.store.get('action', action['id'])['note'], 'changed here')
        self.assertEqual(pack_import(self.store, pack_read(data), 'replace')['count']['replaced'], 1)
        self.assertNotIn('note', self.store.get('action', action['id']))
        # some of it alone
        self.store.remove('choice-map', mapping['id'])
        only = pack_import(self.store, pack_read(data), 'copy', [{'kind': 'choice-map', 'id': mapping['id']}])
        self.assertEqual([(one['kind'], one['state']) for one in only['importedList']], [('choice-map', 'added')])
        with self.assertRaises(DmtError):
            pack_import(self.store, pack_read(data), 'merge')

    def test_a_plan_taken_in_beside_names_the_actions_taken_in_with_it(self):
        plan, action, _mapping, _scope = self.plan_make()
        data = pack_build(self.store, [{'kind': 'plan', 'id': plan['id']}])['data']
        self.store.update('action', action['id'], {'note': 'changed here'})
        self.store.update('plan', plan['id'], {'note': 'changed here'})
        out = pack_import(self.store, pack_read(data), 'copy')
        by_kind = {one['kind']: one for one in out['importedList'] if one['state'] == 'copied'}
        self.assertEqual(self.store.get('plan', by_kind['plan']['id'])['actionList'][0]['id'], by_kind['action']['id'])
        self.assertEqual(self.store.get('plan', plan['id'])['actionList'][0]['id'], action['id'])


class TestTable(InputCase):
    """tables found in a database of the input workspace: here, the local databases of the small example"""

    def setUp(self):
        super().setUp()
        row = seed_rows(20)
        for db in ('legacy', 'cloud'):
            local_database_create(self.project.path('local-db', db), example_schema_read(db), row.get(db, {}))
            ConnectionStore(self.project).create({'id': f'{db}-local', 'method': 'local', 'url': f'./local-db/{db}'})
            DatabaseStore(self.project).create({'id': db, 'connection': f'{db}-local'})

    def tearDown(self):
        from dmt.driver.local import local_store_forget
        for db in ('legacy', 'cloud'):
            local_store_forget(self.project.path('local-db', db))
        super().tearDown()

    def test_a_table_is_found_by_words_and_copied_in_once(self):
        # never listed: said, so a person scans the names (or writes the table by hand)
        self.assertFalse(self.call('check-input/table/search', database='legacy', text='member')['isListed'])
        DatabaseObject(self.project, 'legacy').scan_run('scan-table-list')
        found = self.call('check-input/table/search', database='legacy', text='MEMBER basic')
        self.assertEqual([one['logical'] for one in found['tableList']], ['new_memberbasic'])
        self.assertFalse(found['tableList'][0]['isRead'])
        self.assertEqual(self.call('check-input/table/search', database='legacy', text='会員')['tableList'][0]['logical'], 'new_memberbasic')
        self.assertGreater(self.call('check-input/table/search', database='legacy')['count'], 3)
        # never read: read from the database then; copied in the form of the format, saying where it came from
        taken = self.call('check-input/table/take', database='legacy', table='new_memberbasic')
        side = taken['side']
        self.assertTrue(taken['isLive'])
        self.assertEqual((side['table']['logical'], side['from']['kind'], side['from']['databaseName']), ('new_memberbasic', 'database', 'legacy'))
        self.assertTrue(any(column.get('choice') for column in side['table']['columnList']))
        self.assertTrue(side['choiceList'])
        self.assertEqual(fmt.side_check(side, 'source'), side)
        # it follows nothing: the database gone, the action is as it was
        action = self.store.create('action', {'source': side})
        target = self.call('check-input/table/take', database='cloud', table='new_member')['side']
        proposed = api_call('check-input/rule/propose', {'source': side['table'], 'target': target['table']})['data']
        self.assertGreater(proposed['comparedCount'], 3)
        self.assertEqual([fmt.rule_check(rule) for rule in proposed['ruleList']], proposed['ruleList'])
        self.store.update('action', action['id'], {'target': target, 'columnList': proposed['ruleList']})
        DatabaseStore(self.project).remove('legacy')
        self.assertEqual(self.store.get('action', action['id'])['source'], side)
        self.assertEqual([one for one in problem_list_of(self.store.get('action', action['id']), self.store.find) if one['level'] == 'error'], [])

    def test_the_option_set_of_a_column_and_a_table_a_lookup_refers_to(self):
        taken = self.call('check-input/table/take', database='legacy', table='new_memberbasic')['side']
        column = next(one for one in taken['table']['columnList'] if one.get('choice'))
        choice = self.call('check-input/choice/take', database='legacy', table='new_memberbasic', column=column['logical'])
        self.assertEqual(choice['choice'], column['choice'])
        self.assertTrue(choice['optionList'])
        self.assertEqual(api_call('check-input/choice/take', {'project': self.project.root, 'database': 'legacy', 'table': 'new_memberbasic', 'column': taken['table']['primaryId']})['code'], -1)
        self.assertEqual(api_call('check-input/choice/take', {'project': self.project.root, 'database': 'legacy', 'table': 'new_memberbasic', 'column': 'nowhere'})['code'], -2)
        referred = self.call('check-input/table/referred', database='legacy', table='systemuser')
        self.assertEqual(referred['table']['logical'], 'systemuser')


class TestApi(InputCase):
    def test_the_graph_of_the_tool(self):
        mapping = self.store.create('choice-map', {'optionList': [{'source': 1, 'target': 10}]}, 'Kind')
        action = self.action_make(columnList=[{'source': 'new_kind', 'target': 'new_kind', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': 'Kind'}}}])
        unnamed = self.store.create('action')
        plan = self.store.create('plan', {'actionList': [{'id': action['id'], 'name': ''}, {'id': 'gone', 'name': 'Gone'}]}, 'P')
        graph = self.call('check-input/graph')
        by_path = {node['path']: node for node in graph['nodeList']}
        self.assertEqual(by_path['/check-input']['kind'], 'check-input')
        for kind in fmt.KIND_LIST:
            self.assertTrue(by_path[f'/check-input/{kind}']['isCollection'])
        self.assertEqual(by_path[f'/check-input/action/{action["id"]}']['label'], '会員 → 会員情報')
        self.assertEqual((by_path[f'/check-input/action/{unnamed["id"]}']['label'], by_path[f'/check-input/action/{unnamed["id"]}']['status']), ('Not named yet', 'failed'))
        # the base resources tables are found through stand under the tool, but the API systems
        self.assertIn('/database', by_path)
        self.assertIn('/connection', by_path)
        self.assertFalse(any(node['kind'] == 'api' for node in graph['nodeList']))
        edge_set = {(edge['source'], edge['target'], edge['label']) for edge in graph['edgeList']}
        self.assertIn((f'/check-input/plan/{plan["id"]}', f'/check-input/action/{action["id"]}', 'runs'), edge_set)
        self.assertIn((f'/check-input/action/{action["id"]}', f'/check-input/choice-map/{mapping["id"]}', 'through'), edge_set)
        # a reference that finds nothing has no edge
        self.assertFalse(any(target.endswith('/gone') for _source, target, _label in edge_set))

    def test_resources_packs_and_excel_through_the_apis(self):
        said = api_call('check-input/format', {})['data']
        self.assertEqual((said['format'], [one['id'] for one in said['kindList']]), (fmt.FORMAT, fmt.KIND_LIST))
        action = self.call('check-input/resource/create', kind='action', data={'source': {'table': table('new_member', '会員')}, 'target': {'table': table('new_member2', '会員情報')}})
        self.assertEqual((action['nameShown'], [one['code'] for one in action['problemList']]), ('会員 → 会員情報', ['rule-none']))
        plan = self.call('check-input/resource/create', kind='plan', name='P', data={'actionList': [{'id': action['resource']['id'], 'name': ''}]})
        detail = self.call('check-input/resource/get', kind='plan', id=plan['resource']['id'])
        self.assertEqual([(one['kind'], one['isFound'], one['summary']['tableBySide']['source']['logical']) for one in detail['namedList']], [('action', True, 'new_member')])
        listed = self.call('check-input/resource/list')
        self.assertEqual(listed['countByKind'], {'versioned-plan': 0, 'plan': 1, 'action': 1, 'scope': 0, 'choice-map': 0})
        self.assertEqual(next(one for one in listed['resourceList'] if one['kind'] == 'action')['usedByList'][0]['id'], plan['resource']['id'])
        self.assertEqual(api_call('check-input/resource/update', {'project': self.project.root, 'kind': 'action', 'id': action['resource']['id'], 'patch': {'check': 'row-sum'}})['code'], -1)
        # a pack: written for a browser to download, looked at, taken in
        exported = self.call('check-input/pack/export', refList=[{'kind': 'plan', 'id': plan['resource']['id']}], name='P')
        self.assertEqual((exported['fileName'], exported['resourceCount'], [one['kind'] for one in exported['addedList']]), ('P.zip', 2, ['action']))
        file = self.call('check-input/pack/download', exportId=exported['exportId'])
        self.assertEqual(file['mimeType'], 'application/zip')
        seen = self.call('check-input/pack/inspect', content=file['base64'], name=file['fileName'])
        self.assertEqual([one['state'] for one in seen['resourceList']], ['same', 'same'])
        target = os.path.join(self.base, 'out', 'pack')
        self.assertEqual(self.call('check-input/pack/export', refList=[{'kind': 'action', 'id': action['resource']['id']}], path=target)['path'], os.path.realpath(target + '.zip'))
        self.call('check-input/resource/remove', kind='action', id=action['resource']['id'])
        taken = self.call('check-input/pack/import', path=target + '.zip')
        self.assertEqual(taken['count']['added'], 1)
        self.assertEqual(api_call('check-input/pack/import', {'project': self.project.root, 'content': base64.b64encode(b'no zip').decode(), 'name': 'x.zip'})['code'], -1)
        # a resource as an Excel workbook
        workbook = self.call('check-input/excel/export', kind='plan', id=plan['resource']['id'], language='ja')
        self.assertTrue(workbook['fileName'].endswith('.xlsx'))
        data = base64.b64decode(self.call('check-input/excel/download', exportId=workbook['exportId'])['base64'])
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(data)))


if __name__ == '__main__':
    unittest.main()


class TestOrder(InputCase):
    def test_a_resource_is_put_in_order_beside_its_file(self):
        first, second, third = (self.store.create('plan', name=name) for name in ('One', 'Two', 'Three'))
        self.assertEqual([one['name'] for one in self.store.all('plan')], ['One', 'Two', 'Three'])
        with open(self.store.file('plan', third['id']), encoding='utf-8') as stream:
            text_before = stream.read()
        self.call('check-input/resource/move', kind='plan', id=third['id'], before=first['id'])
        self.assertEqual([one['name'] for one in self.store.all('plan')], ['Three', 'One', 'Two'])
        # a place in a list is no change of the thing: its file is as it was, the ranks lie beside the kinds
        with open(self.store.file('plan', third['id']), encoding='utf-8') as stream:
            self.assertEqual(stream.read(), text_before)
        self.assertTrue(os.path.isfile(os.path.join(self.store.root, 'rank.yaml')))
        self.call('check-input/resource/move', kind='plan', id=first['id'])
        self.assertEqual([one['name'] for one in self.call('check-input/resource/list', kind='plan')['resourceList']], ['Three', 'Two', 'One'])
        # one made afterwards comes after the ranked; a pack carries no rank
        self.store.create('plan', name='Four')
        self.assertEqual([one['name'] for one in self.store.all('plan')], ['Three', 'Two', 'One', 'Four'])
        self.assertNotIn('rank', yaml_read(self.store.file('plan', third['id'])))
        # another kind is not touched, and a kind beside itself is refused
        self.assertEqual(self.store.rank_map('action'), {})
        out = api_call('check-input/resource/move', {'project': self.project.root, 'kind': 'plan', 'id': first['id'], 'before': first['id']})
        self.assertNotEqual(out['code'], 0)


class TestEntry(InputCase):
    """everything the workspace holds said as entries: the resources of the tool, the base resources, the
    things of its plugins; a pack of any of them together, in a person's order and under the names given"""

    def setUp(self):
        super().setUp()
        row = seed_rows(20)
        for db in ('legacy', 'cloud'):
            local_database_create(self.project.path('local-db', db), example_schema_read(db), row.get(db, {}))
            ConnectionStore(self.project).create({'id': f'{db}-local', 'name': f'{db} local', 'method': 'local', 'url': f'./local-db/{db}'})
            DatabaseStore(self.project).create({'id': db, 'name': db.capitalize(), 'connection': f'{db}-local'})
        DatabaseObject(self.project, 'legacy').scan_run('scan-table-list')
        self.action = self.action_make()
        self.plan = self.store.create('plan', {'actionList': [{'id': self.action['id'], 'name': ''}]}, 'Plan A')
        self.query = self.call('plugin/query/create', host='check-input', instance='query', name='Members', data={'language': 'sql', 'text': 'SELECT new_name FROM new_memberbasic', 'database': {'id': 'legacy'}})

    def tearDown(self):
        from dmt.driver.local import local_store_forget
        for db in ('legacy', 'cloud'):
            local_store_forget(self.project.path('local-db', db))
        super().tearDown()

    def other_workspace(self):
        """another input workspace, as another machine has one"""
        os.environ['DMT_INPUT_DATA_DIR'] = os.path.join(self.base, 'other-input')
        project = input_project()
        return project, InputStore(project)

    def test_the_tree_of_what_there_is(self):
        tree = self.call('check-input/entry/tree')['itemList']
        by_id = {one['id']: one for one in tree}
        folder_list = [one['id'] for one in tree if one.get('isFolder') and one['parentId'] is None]
        self.assertEqual(folder_list, ['input:versioned-plan', 'input:plan', 'input:action', 'input:scope', 'input:choice-map', 'resource:connection', 'resource:pool', 'resource:database', 'resource:scope', 'plugin'])
        plan = by_id[f'input:plan:{self.plan["id"]}']
        self.assertEqual((plan['parentId'], plan['name'], plan['namedList']), ('input:plan', 'Plan A', [f'input:action:{self.action["id"]}']))
        self.assertEqual(by_id['resource:database:legacy']['needList'], [])
        query = by_id[f'plugin:query.query:{self.query["id"]}']
        self.assertEqual((query['parentId'], query['name'], query['needList'], query['text']), ('plugin:query', 'Members', ['resource:database:legacy'], 'SQL'))
        self.assertEqual(by_id['plugin:query']['make']['kind'], 'query.query')
        self.assertTrue(by_id['resource:connection:legacy-local']['isOrdered'])

    def test_a_pack_of_anything_in_a_persons_order_under_the_names_given(self):
        entry_list = [{'type': 'plugin', 'kind': 'query.query', 'id': self.query['id'], 'name': 'Members (sent)'},
                      {'type': 'resource', 'kind': 'database', 'id': 'legacy', 'name': 'Legacy as read'},
                      {'kind': 'plan', 'id': self.plan['id']},
                      {'type': 'input', 'kind': 'action', 'id': self.action['id'], 'name': 'Members compared'},
                      {'type': 'resource', 'kind': 'connection', 'id': 'legacy-local'}]
        path = os.path.join(self.base, 'mixed.zip')
        out = self.call('check-input/pack/export', entryList=entry_list, name='Mixed', path=path)
        self.assertEqual(out['resourceCount'], 5)
        self.assertEqual([(one['type'], one['name']) for one in out['manifest']['entryList']],
                         [('plugin', 'Members (sent)'), ('resource', 'Legacy as read'), ('input', 'Plan A'), ('input', 'Members compared'), ('resource', 'legacy local')])
        with zipfile.ZipFile(path) as archive:
            name_set = set(archive.namelist())
            self.assertTrue({'pack.yaml', f'plan/{self.plan["id"]}.yaml', f'action/{self.action["id"]}.yaml', 'resource/database/legacy.zip', 'resource/connection/legacy-local.yaml',
                             f'plugin/query/query/{self.query["id"]}.yaml'} <= name_set, name_set)
            # the name given for the pack is the name the plan of the pack names its action by; the workspace keeps its own
            plan = yaml_of_bytes(archive.read(f'plan/{self.plan["id"]}.yaml'))
            self.assertEqual(plan['actionList'][0]['name'], 'Members compared')
            # a connection file never holds a secret, in a pack either
            self.assertNotIn('password', archive.read('resource/connection/legacy-local.yaml').decode('utf-8'))
        self.assertEqual(self.store.get('action', self.action['id'])['name'], '')
        self.assertEqual(DatabaseStore(self.project).get('legacy')['name'], 'Legacy')
        # read again: everything, in the order it was put, each said against this workspace
        seen = self.call('check-input/pack/inspect', path=path)
        self.assertEqual([one['id'] for one in seen['entryList']], [f'plugin:query.query:{self.query["id"]}', 'resource:database:legacy', f'input:plan:{self.plan["id"]}',
                                                                      f'input:action:{self.action["id"]}', 'resource:connection:legacy-local'])
        state = {one['id']: one['state'] for one in seen['entryList']}
        self.assertEqual(state['resource:connection:legacy-local'], 'same')
        self.assertEqual(state['resource:database:legacy'], 'differs')   # under another name
        self.assertEqual(state[f'input:action:{self.action["id"]}'], 'differs')
        self.assertEqual(state[f'input:plan:{self.plan["id"]}'], 'differs')   # it names its action by the name given
        # what a plan names and the pack lacks is said, and the pack written all the same
        lone = self.call('check-input/pack/export', entryList=[{'kind': 'plan', 'id': self.plan['id']}], path=os.path.join(self.base, 'lone.zip'))
        self.assertEqual([(one['kind'], one['isHere']) for one in lone['missingList']], [('action', True)])

    def test_only_what_is_picked_is_taken_into_another_workspace(self):
        path = os.path.join(self.base, 'all.zip')
        self.call('check-input/pack/export', path=path, entryList=[
            {'kind': 'plan', 'id': self.plan['id']}, {'kind': 'action', 'id': self.action['id']}, {'type': 'resource', 'kind': 'connection', 'id': 'legacy-local'},
            {'type': 'resource', 'kind': 'database', 'id': 'legacy'}, {'type': 'resource', 'kind': 'database', 'id': 'cloud'}, {'type': 'plugin', 'kind': 'query.query', 'id': self.query['id']}])
        project, store = self.other_workspace()
        call = lambda name, **param: self.assertEqual((out := api_call(name, {'project': project.root, **param}))['code'], 0, out) or out['data']  # noqa: E731
        seen = call('check-input/pack/inspect', path=path)
        self.assertEqual({one['state'] for one in seen['entryList']}, {'new'})
        picked = [f'input:action:{self.action["id"]}', 'resource:database:legacy', 'resource:connection:legacy-local', f'plugin:query.query:{self.query["id"]}']
        out = call('check-input/pack/import', path=path, pickList=picked, nameBy={f'input:action:{self.action["id"]}': 'Members here', 'resource:database:legacy': 'Legacy here'})
        self.assertEqual([(one['entryId'], one['state']) for one in out['importedList']], [(one, 'added') for one in picked])
        self.assertEqual(store.all('plan'), [])
        self.assertEqual(store.get('action', self.action['id'])['name'], 'Members here')
        self.assertEqual([one['id'] for one in DatabaseStore(project).list()], ['legacy'])
        self.assertEqual(DatabaseStore(project).get('legacy')['name'], 'Legacy here')
        # the database came with what was read of it: its table names are found with no account
        self.assertEqual(call('check-input/table/search', database='legacy', text='member basic')['tableList'][0]['logical'], 'new_memberbasic')
        self.assertEqual([one['id'] for one in ConnectionStore(project).list()], ['legacy-local'])
        query = call('plugin/query/get', host='check-input', instance='query', id=self.query['id'])
        self.assertEqual((query['name'], query['database']['id'], query['databaseFound']['isFound']), ('Members', 'legacy', True))
        # taken in again: what is here the same is left; a base resource here and different is taken in beside,
        # never replaced, and a query naming it follows the key it got
        again = call('check-input/pack/import', path=path, pickList=picked, onConflict='replace')
        state = {one['entryId']: one for one in again['importedList']}
        self.assertEqual(state['resource:connection:legacy-local']['state'], 'same')
        self.assertEqual(state[f'input:action:{self.action["id"]}']['state'], 'replaced')
        self.assertEqual(state['resource:database:legacy']['state'], 'copied')
        self.assertEqual(len(DatabaseStore(project).list()), 2)
        self.assertTrue(any('never replaced' in note for note in again['noteList']))
        self.assertEqual(state[f'plugin:query.query:{self.query["id"]}']['state'], 'replaced')
        self.assertEqual(call('plugin/query/get', host='check-input', instance='query', id=self.query['id'])['database']['id'], state['resource:database:legacy']['id'])

    def test_yaml_files_instead_of_a_pack_each_read_again_alone(self):
        """isYaml: each entry written as a YAML file of its own in a folder (a resource of the tool: its file of the
        fixed format; a base resource: its resource file, items inline; a thing of a plugin: its file), under the
        file names given; no zip; each file inspected and imported alone, as a pack of one"""
        versioned = self.call('check-input/resource/create', kind='versioned-plan', name='Plan in versions')['resource']
        entry_list = [{'type': 'plugin', 'kind': 'query.query', 'id': self.query['id'], 'fileName': 'members-query'},
                      {'type': 'resource', 'kind': 'database', 'id': 'legacy'},
                      {'kind': 'plan', 'id': self.plan['id']},
                      {'type': 'input', 'kind': 'action', 'id': self.action['id'], 'name': 'Members compared', 'fileName': 'members.yaml'},
                      {'kind': 'versioned-plan', 'id': versioned['id'], 'fileName': 'check-plan'},
                      {'type': 'resource', 'kind': 'connection', 'id': 'legacy-local', 'fileName': 'source-legacy'}]
        folder = os.path.join(self.base, 'yaml')
        out = self.call('check-input/pack/export', entryList=entry_list, isYaml=True, path=folder, name='not used')
        self.assertEqual((out['isYaml'], out['path'], out['resourceCount'], out['overwrittenList']), (True, os.path.realpath(folder), 6, []))
        self.assertNotIn('manifest', out)
        name_list = ['members-query.yaml', 'Legacy.yaml', 'Plan A.yaml', 'members.yaml', 'check-plan.yaml', 'source-legacy.yaml']
        self.assertEqual([one['fileName'] for one in out['fileList']], name_list)
        self.assertEqual(sorted(os.listdir(folder)), sorted(name_list))
        file_by = {}
        for one in out['fileList']:
            with open(one['path'], 'rb') as stream:
                file_by[one['fileName']] = stream.read()
            self.assertNotEqual(file_by[one['fileName']][:2], b'PK', 'no zip, whatever the kind')
        # a resource of the tool: the file of the input workspace, under the name given; a versioned plan: its history
        # in it, which is what the execution tool reads as a plan file
        action = yaml_of_bytes(file_by['members.yaml'])
        self.assertEqual((action['format'], action['kind'], action['id'], action['name']), (fmt.FORMAT, 'action', self.action['id'], 'Members compared'))
        self.assertEqual(yaml_of_bytes(file_by['Plan A.yaml'])['actionList'][0]['name'], 'Members compared')
        plan = yaml_of_bytes(file_by['check-plan.yaml'])
        self.assertEqual((plan['kind'], len(plan['versionList'])), ('versioned-plan', 1))
        self.assertEqual((yaml_of_bytes(file_by['Legacy.yaml'])['format'], yaml_of_bytes(file_by['source-legacy.yaml'])['kind']), ('dmt.resource/1', 'connection'))
        self.assertNotIn('secret', yaml_of_bytes(file_by['source-legacy.yaml']), 'a file of Migration check input never carries a secret')
        self.assertEqual(yaml_of_bytes(file_by['members-query.yaml'])['format'], 'dmt.plugin-query/1')
        # each read again alone: said against this workspace, then taken into another
        entry_id_list = [f'plugin:query.query:{self.query["id"]}', 'resource:database:legacy', f'input:plan:{self.plan["id"]}', f'input:action:{self.action["id"]}',
                         f'input:versioned-plan:{versioned["id"]}', 'resource:connection:legacy-local']
        state_here = ['same', 'same', 'differs', 'differs', 'same', 'same']
        project, store = self.other_workspace()
        call = lambda name, **param: self.assertEqual((out := api_call(name, {'project': project.root, **param}))['code'], 0, out) or out['data']  # noqa: E731
        for one, entry_id, state in zip(out['fileList'], entry_id_list, state_here):
            with self.subTest(file=one['fileName']):
                seen = self.call('check-input/pack/inspect', path=one['path'])
                self.assertEqual((seen['isResourceFile'], [(each['id'], each['state']) for each in seen['entryList']]), (True, [(entry_id, state)]))
                self.assertIn('a resource file on its own', seen['noteList'][-1])
                made = call('check-input/pack/import', path=one['path'])
                self.assertEqual([(each['entryId'], each['state']) for each in made['importedList']], [(entry_id, 'added')])
        self.assertEqual(store.get('action', self.action['id'])['name'], 'Members compared')
        self.assertEqual(len(store.get('versioned-plan', versioned['id'])['versionList']), 1)
        self.assertEqual(call('plugin/query/get', host='check-input', instance='query', id=self.query['id'])['name'], 'Members')
        # the main mode says a resource of the input tool alone as a pack says it: taken in there
        tools = project_init(os.path.join(self.base, 'tools'))
        seen = api_call('pack/inspect', {'project': tools.root, 'path': out['fileList'][3]['path']})['data']
        self.assertEqual([(one['id'], 'Migration check input' in one['why']) for one in seen['entryList']], [(f'input:action:{self.action["id"]}', True)])
        # refused: a file there already (written over when asked), a lock, no folder, a file of the format that does not read
        refused = lambda **param: api_call('check-input/pack/export', {'project': self.project.root, 'isYaml': True, **param})  # noqa: E731
        self.assertIn('holds Plan A.yaml already: nothing was written', refused(entryList=[{'kind': 'plan', 'id': self.plan['id']}], path=folder)['message'])
        self.assertEqual(self.call('check-input/pack/export', entryList=[{'kind': 'plan', 'id': self.plan['id']}], isYaml=True, path=folder, isOverwrite=True)['overwrittenList'], ['Plan A.yaml'])
        self.assertIn('YAML files are not locked', refused(entryList=entry_list, path=folder, isLocked=True)['message'])
        self.assertIn('written into a folder', refused(entryList=entry_list)['message'])
        # the resources chosen with what they name (refList): each a file named after it
        named = self.call('check-input/pack/export', refList=[{'kind': 'plan', 'id': self.plan['id']}], isYaml=True, path=os.path.join(self.base, 'named'))
        self.assertEqual([(one['kind'], one['fileName']) for one in named['fileList']], [('plan', 'Plan A.yaml'), ('action', '会員 → 会員情報.yaml')], 'an action without a name: named as it is shown')
        broken = os.path.join(self.base, 'broken.yaml')
        with open(broken, 'w', encoding='utf-8') as stream:
            stream.write(f'format: {fmt.FORMAT}\nkind: nothing\nid: x\n')
        self.assertIn('broken.yaml is not read', api_call('check-input/pack/inspect', {'project': self.project.root, 'path': broken})['message'])

    def test_a_thing_of_a_plugin_is_listed_and_removed_through_the_mechanism(self):
        listed = self.call('plugin/item/list', host='check-input')['itemList']
        self.assertEqual([(one['plugin'], one['what'], one['name']) for one in listed], [('query', 'query', 'Members')])
        self.call('plugin/item/remove', host='check-input', instance='query', what='query', id=self.query['id'])
        self.assertEqual(self.call('plugin/item/list', host='check-input')['itemList'], [])

    def test_the_migration_check_takes_the_base_resources_of_a_pack(self):
        path = os.path.join(self.base, 'for-check.zip')
        self.call('check-input/pack/export', path=path, entryList=[{'kind': 'plan', 'id': self.plan['id']}, {'kind': 'action', 'id': self.action['id']},
                                                                    {'type': 'resource', 'kind': 'database', 'id': 'legacy'}, {'type': 'plugin', 'kind': 'query.query', 'id': self.query['id']}])
        tools = project_init(os.path.join(self.base, 'tools'))
        call = lambda name, **param: self.assertEqual((out := api_call(name, {'project': tools.root, **param}))['code'], 0, out) or out['data']  # noqa: E731
        seen = call('check/input/inspect', path=path)
        carried = {one['id']: one for one in seen['carriedList']}
        self.assertEqual(carried['resource:database:legacy']['state'], 'new')
        # the Migration check holds the plugins too (dmt/check/check_plugin.py): a query is taken into its own
        query_entry = f'plugin:query.query:{self.query["id"]}'
        self.assertEqual((carried[query_entry]['state'], carried[query_entry].get('why')), ('new', None))
        out = call('check/input/import', path=path, mode='plan', carriedList=['resource:database:legacy', query_entry])
        self.assertEqual(len(out['planList']), 1)
        self.assertEqual([(one['id'], one['state']) for one in out['carriedList']], [('legacy', 'added'), (self.query['id'], 'added')])
        self.assertEqual([one['id'] for one in DatabaseStore(tools).list()], ['legacy'])
        self.assertEqual(call('plugin/query/get', host='check', instance='query', id=self.query['id'])['database']['id'], 'legacy')
        # the base resources alone
        again = call('check/input/import', path=path, mode='base', carriedList=['resource:database:legacy'])
        self.assertEqual((again['planList'], again['carriedList'][0]['state']), ([], 'same'))


def yaml_of_bytes(data: bytes):
    from dmt.util.fileio import yaml_parse
    return yaml_parse(data.decode('utf-8'))
