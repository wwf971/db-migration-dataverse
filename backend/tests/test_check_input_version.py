"""A versioned migration check plan of Migration check input (doc/chk_impl_input.md#a-versioned-plan,
dmt/check_input/input_version.py): its history kept by the general version system, linear, a version changed
only while it is the latest; aliases; two versions compared as lines and as actions matched one to one, a
difference of spacing alone told apart (dmt/util/doc_diff.py); its history carried by a pack and continued by
another; the Migration check making a plan of it in as many versions; the example; the apis. The comparison
of the versions of a migration check plan (dmt/plan/plan_compare.py) is held here too."""
from __future__ import annotations

import base64
import os
import shutil
import tempfile
import unittest

from tests.test_check_input import InputCase, table
from tests.test_check_input_import import InputImportCase

from dmt.check_input import input_format as fmt
from dmt.check_input.input_excel import sheet_spec_list
from dmt.check_input.input_pack import pack_build_entries, pack_describe, pack_import, pack_read
from dmt.check_input.input_problem import problem_list_of
from dmt.check_input.input_version import history_relation, version_compare
from dmt.core.error import DmtError
from dmt.util.doc_diff import is_spacing_only, items_match, text_diff, value_diff


def action(aid: str, source='new_member', target='new_member2', **more) -> dict:
    return {'id': aid, 'check': 'row-compare', 'source': {'table': table(source, '会員')}, 'target': {'table': table(target, '会員情報')}, 'identify': {'by': 'guid'},
            'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}], **more}


class TestDiff(unittest.TestCase):
    def test_lines_compared_as_git_shows_them_spacing_told_apart(self):
        before = 'name: Members\nnote: kept as it is\nlist:\n- a\n- b\nend: 1\n'
        after = 'name: Members\nnote: kept as  it is\nlist:\n- a\n\n- c\nend: 2\n'
        said = text_diff(before, after)
        self.assertFalse(said['isSame'])
        self.assertEqual(said['count'], {'added': 2, 'removed': 2, 'spacing': 3})
        line_list = [one for hunk in said['hunkList'] for one in hunk['lineList']]
        # a line put in again with a space more: a pair of spacing, the space said as a piece of its own
        spaced = [one for one in line_list if one['text'].startswith('note') and one['kind'] == 'added'][0]
        self.assertTrue(spaced['isSpacing'])
        self.assertIn({'text': ' ', 'kind': 'added', 'isSpacing': True}, spaced['pieceList'])
        # an empty line put in: spacing alone; a line whose words changed: its pieces
        self.assertTrue(next(one for one in line_list if one['kind'] == 'added' and one['text'] == '')['isSpacing'])
        self.assertTrue(next(one for one in line_list if one['kind'] == 'added' and one['text'] == '- c').get('pieceList'))
        self.assertEqual(said['hunkList'][0]['fromStart'], 1)
        self.assertTrue(text_diff('a\nb\n', 'a\n\nb\n')['isSpacingOnly'])
        self.assertTrue(text_diff('x', 'x')['isSame'])

    def test_values_compared_key_by_key_and_lists_by_their_keys(self):
        self.assertTrue(is_spacing_only('a b', 'a  b'))
        self.assertTrue(is_spacing_only('a\nb', 'a\n\nb'))
        self.assertFalse(is_spacing_only('a b', 'a c'))
        key_of = lambda path: (lambda one: one.get('source')) if path[-1:] == ('columnList',) else None  # noqa: E731
        change_list = value_diff({'note': 'x y', 'columnList': [{'source': 'a', 'compare': 'same'}, {'source': 'b'}]},
                                 {'note': 'x  y', 'columnList': [{'source': 'b'}, {'source': 'a', 'compare': 'pipeline'}, {'source': 'c'}]}, key_of)
        by_kind = {(str(one['path']), one['kind']): one for one in change_list}
        self.assertTrue(by_kind[("['note']", 'changed')]['isSpacing'])
        self.assertEqual(by_kind[("['columnList', {'item': 'a'}, 'compare']", 'changed')]['after'], 'pipeline')
        self.assertIn(("['columnList', {'item': 'c'}]", 'added'), by_kind)
        self.assertEqual(by_kind[("['columnList']", 'order')]['after'], ['b', 'a'])

    def test_items_matched_by_id_then_by_what_they_are_about_then_alike(self):
        before = [{'id': 'a1', 'key': ('s1', 't1'), 'x': 1}, {'id': 'a2', 'key': ('s2', 't2'), 'x': 1}, {'id': 'a3', 'key': ('s3', 't3'), 'x': 5, 'y': 'long words here'},
                  {'id': 'a5', 'key': ('s5', 't5'), 'x': 0, 'y': 'long words here'}]
        after = [{'id': 'b9', 'key': ('s2', 't2'), 'x': 2}, {'id': 'a1', 'key': ('s1', 't1'), 'x': 1}, {'id': 'a4', 'key': ('s3', 't4'), 'x': 5, 'y': 'long words here'},
                 {'id': 'a6', 'key': ('s6', 't6'), 'x': 0, 'y': 'long words here'}]
        pair_list = items_match(before, after, lambda one: one['id'], lambda one: one['key'])
        how = {(one['before'], one['after']): one.get('how') for one in pair_list}
        self.assertEqual(how[(0, 1)], 'id')
        self.assertEqual(how[(1, 0)], 'key')
        # alike, and about a table in common: the same item; alike and about nothing in common: two items
        self.assertEqual(how[(2, 2)], 'alike')
        self.assertIn((3, None), how)
        self.assertIn((None, 3), how)


class TestHistory(InputCase):
    def test_the_format_puts_a_history_in_its_form(self):
        said = fmt.resource_check({'kind': 'versioned-plan', 'id': 'p1', 'name': 'old name', 'versionList': [
            {'alias': 'one', 'plan': {'name': 'A', 'actionList': [action('a1')]}}, {'plan': {'name': 'B', 'description': 'now', 'actionList': []}}]})
        # every version but the last kept as it is; the plan is called what its latest version says
        self.assertTrue(said['versionList'][0]['isLocked'])
        self.assertNotIn('isLocked', said['versionList'][1])
        self.assertEqual((said['name'], said['description']), ('B', 'now'))
        with self.assertRaises(DmtError):
            fmt.resource_check({'kind': 'versioned-plan', 'id': 'p1', 'versionList': [{'alias': 'x', 'plan': {}}, {'alias': 'x', 'plan': {}}]})
        with self.assertRaises(DmtError):
            fmt.resource_check({'kind': 'versioned-plan', 'id': 'p1', 'versionList': [{'plan': {'actionList': [action('a1'), action('a1')]}}]})
        with self.assertRaises(DmtError):
            fmt.resource_check({'kind': 'versioned-plan', 'id': 'p1', 'versionList': []})

    def test_a_change_goes_into_the_latest_and_a_kept_version_stays_as_it_was(self):
        made = self.store.create('versioned-plan', {'actionList': [action('a1')]}, 'Members')
        pid = made['id']
        self.assertEqual(len(made['versionList']), 1)
        # kept by the general version system: an item of the workspace object of the input workspace
        self.assertEqual(self.project.workspace.record(pid)['kind'], 'input-versioned-plan')
        # a change is written into the open latest version, in place
        self.store.update('versioned-plan', pid, {'source': {'name': 'Legacy'}})
        self.assertEqual(len(self.store.get('versioned-plan', pid)['versionList']), 1)
        kept = self.store.versioned.keep(pid, note='sent for review', alias='as sent')
        self.assertTrue(kept['isLocked'])
        self.assertEqual((kept['note'], kept['alias']), ('sent for review', 'as sent'))
        with self.assertRaises(DmtError):
            self.store.versioned.keep(pid)
        # the next change makes version 2, from version 1, which stays as it was
        self.store.update('versioned-plan', pid, {'target': {'name': 'Cloud'}})
        now = self.store.get('versioned-plan', pid)
        self.assertEqual(len(now['versionList']), 2)
        self.assertEqual(now['versionList'][0]['plan']['target'], {'name': ''})
        self.assertEqual(now['versionList'][1]['plan']['target'], {'name': 'Cloud'})
        record_list = self.store.versioned.version_record_list(pid)
        self.assertEqual(record_list[1]['number'], 2)
        self.assertTrue(record_list[1]['isHead'])
        # an alias names one version alone; a kept version takes one; a version is named by it
        self.store.versioned.alias_set(pid, 'v2', 'next')
        with self.assertRaises(DmtError):
            self.store.versioned.alias_set(pid, '2', 'as sent')
        self.assertEqual(self.store.versioned.version_id_of(pid, 'as sent'), record_list[0]['versionId'])
        self.store.versioned.alias_set(pid, 1, 'first')
        self.assertEqual(self.store.get('versioned-plan', pid)['versionList'][0]['alias'], 'first')
        # a history whose head was moved back by another tool is refused before anything is written
        self.project.workspace.head_set(pid, record_list[0]['versionId'])
        with self.assertRaises(DmtError):
            self.store.update('versioned-plan', pid, {'note': 'x'})
        self.project.workspace.head_set(pid, record_list[1]['versionId'])
        # a version before the latest found open again is locked again, never written
        self.project.workspace.version_lock_set(pid, record_list[0]['versionId'], False)
        self.store.update('versioned-plan', pid, {'note': 'x'})
        self.assertTrue(self.store.versioned.version_record_list(pid)[0]['isLocked'])

    def test_what_it_lacks_names_and_is_named_by(self):
        scope = self.store.create('scope', {'type': 'table', 'itemList': [{'logical': 'new_member'}]}, 'Members')
        mapping = self.store.create('choice-map', {'source': {'choice': 'new_kind'}, 'target': {'choice': 'new_kind'}, 'optionList': [{'source': 1, 'target': 1}]}, 'Kind')
        rule = {'source': 'new_kind', 'target': 'new_kind', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': 'Kind'}}}
        made = self.store.create('versioned-plan', {'actionList': [action('a1', columnList=[rule]), action('a2', columnList=[{'source': 'new_x', 'target': 'new_x'}])],
                                                    'scope': {'source': {'table': {'id': scope['id'], 'name': 'Members'}}}}, 'Plan')
        problem_list = problem_list_of(made, self.store.find)
        self.assertEqual([(one['code'], one.get('id')) for one in problem_list], [('action-problem', 'a2')])
        self.assertEqual([one['kind'] for one in self.store.used_by('scope', scope['id'])], ['versioned-plan'])
        self.assertEqual([one['kind'] for one in self.store.used_by('choice-map', mapping['id'])], ['versioned-plan'])
        # a name changed follows into its latest version while it is open; a kept version keeps the name it said
        self.store.versioned.keep(made['id'])
        self.store.name_follow('choice-map', mapping['id'], 'Kind of member')
        self.assertEqual(len(self.store.get('versioned-plan', made['id'])['versionList']), 1)
        self.store.update('versioned-plan', made['id'], {'note': 'next'})
        self.store.name_follow('choice-map', mapping['id'], 'Kind of member')
        latest = self.store.get('versioned-plan', made['id'])['versionList'][-1]['plan']
        self.assertEqual(latest['actionList'][0]['columnList'][0]['choice']['map']['name'], 'Kind of member')

    def test_a_copy_is_a_copy_of_its_history(self):
        made = self.store.create('versioned-plan', {'actionList': [action('a1')]}, 'Plan')
        self.store.versioned.keep(made['id'], alias='one')
        self.store.update('versioned-plan', made['id'], {'note': 'more'})
        copy = self.store.duplicate('versioned-plan', made['id'])
        self.assertNotEqual(copy['id'], made['id'])
        self.assertEqual([one.get('alias') for one in copy['versionList']], ['one', None])
        self.assertEqual(copy['name'], 'Plan (copy)')
        self.assertEqual(copy['versionList'][0]['plan']['name'], 'Plan')


class TestCompare(InputCase):
    def test_two_versions_compared_as_lines_and_as_actions(self):
        made = self.store.create('versioned-plan', {'description': 'one\ntwo', 'actionList': [action('a1', note='hello world'), action('a2', 'new_area', 'new_area'),
                                                                                              action('a3', 'new_room', 'new_room')]}, 'Plan')
        pid = made['id']
        self.store.versioned.keep(pid)
        plan = self.store.versioned.latest(pid)
        first, second, third = plan['actionList']
        # a1: a space more in its note (spacing alone); a2: made again under another id, its rule changed;
        # a3 taken out; a4 added; the description an empty line more
        plan['actionList'] = [{**second, 'id': 'b2', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'ignore'}]}, {**first, 'note': 'hello  world'},
                              action('a4', 'new_unit', 'new_unit')]
        plan['description'] = 'one\n\ntwo'
        self.store.versioned.write_latest(pid, plan)
        said = version_compare(self.store.versioned, pid)
        self.assertEqual((said['before']['number'], said['after']['number']), (1, 2))
        by = {(one.get('before') or {}).get('id') or (one.get('after') or {}).get('id'): one for one in said['itemList']}
        self.assertEqual(by['a1']['status'], 'spacing')
        self.assertTrue(by['a1'].get('isMoved') or by['a2'].get('isMoved'))
        self.assertEqual((by['a2']['status'], by['a2']['how'], by['a2']['after']['id']), ('changed', 'key', 'b2'))
        self.assertEqual(by['a3']['status'], 'removed')
        self.assertEqual(by['a4']['status'], 'added')
        self.assertEqual(said['count']['partSpacing'], 1)
        self.assertEqual(said['count']['spacing'], 1)
        self.assertTrue(said['text']['hunkList'])
        # any two, by number or alias; every line of them when asked
        self.store.versioned.alias_set(pid, 1, 'first')
        whole = version_compare(self.store.versioned, pid, 'first', '2', None)
        self.assertEqual(len(whole['text']['hunkList']), 1)
        self.assertEqual(version_compare(self.store.versioned, pid, '2', '2')['count']['same'], 3)


class TestPackOfHistory(InputCase):
    def plan_made(self) -> dict:
        made = self.store.create('versioned-plan', {'actionList': [action('a1')]}, 'Plan')
        self.store.versioned.keep(made['id'], note='first', alias='one')
        self.store.update('versioned-plan', made['id'], {'note': 'second'})
        return self.store.get('versioned-plan', made['id'])

    def other_store(self):
        """another input workspace, as another person's"""
        from dmt.check_input.input_home import input_project
        from dmt.check_input.input_store import InputStore
        other = tempfile.mkdtemp(prefix='dmt-input-other-')
        self.addCleanup(shutil.rmtree, other, True)
        before = os.environ.get('DMT_INPUT_DATA_DIR')
        os.environ['DMT_INPUT_DATA_DIR'] = other
        self.addCleanup(lambda: os.environ.pop('DMT_INPUT_DATA_DIR', None) if before is None else os.environ.__setitem__('DMT_INPUT_DATA_DIR', before))
        return InputStore(input_project())

    def test_a_pack_carries_the_history_and_another_tool_takes_it_whole_then_its_later_versions(self):
        plan = self.plan_made()
        built = pack_build_entries(self.store, [{'type': 'input', 'kind': 'versioned-plan', 'id': plan['id']}], 'pack')
        pack = pack_read(built['data'])
        self.assertEqual(pack['resourceList'][0]['versionList'], plan['versionList'])
        other = self.other_store()
        self.assertEqual(pack_describe(pack, other)['resourceList'][0]['state'], 'new')
        pack_import(other, pack)
        taken = other.get('versioned-plan', plan['id'])
        self.assertEqual([(one.get('alias'), one.get('note'), one.get('isLocked')) for one in taken['versionList']], [('one', 'first', True), (None, None, None)])
        self.assertEqual(taken['versionList'][1]['plan'], plan['versionList'][1]['plan'])
        # the history goes on here: the pack written now continues the one there, which takes its later versions
        self.store.versioned.keep(plan['id'], alias='two')
        self.store.update('versioned-plan', plan['id'], {'note': 'third'})
        pack = pack_read(pack_build_entries(self.store, [{'type': 'input', 'kind': 'versioned-plan', 'id': plan['id']}], 'pack')['data'])
        self.assertEqual(history_relation(other.get('versioned-plan', plan['id']), pack['resourceList'][0]), 'continues')
        self.assertEqual(pack_describe(pack, other)['resourceList'][0]['state'], 'continues')
        out = pack_import(other, pack)
        self.assertEqual(out['count']['extended'], 1)
        taken = other.get('versioned-plan', plan['id'])
        self.assertEqual([one.get('alias') for one in taken['versionList']], ['one', 'two', None])
        self.assertEqual(len(other.versioned.version_record_list(plan['id'])), 3)
        # a pack of an earlier history is nothing to take
        self.assertEqual(pack_describe(pack_read(built['data']), other)['resourceList'][0]['state'], 'earlier')

    def test_a_history_that_differs_is_kept_beside_or_replaces(self):
        plan = self.plan_made()
        pack = pack_read(pack_build_entries(self.store, [{'type': 'input', 'kind': 'versioned-plan', 'id': plan['id']}], 'pack')['data'])
        self.store.update('versioned-plan', plan['id'], {'note': 'changed here'})
        self.assertEqual(pack_describe(pack, self.store)['resourceList'][0]['state'], 'differs')
        out = pack_import(self.store, pack, 'copy')
        self.assertEqual(out['count']['copied'], 1)
        self.assertEqual(len(self.store.all('versioned-plan')), 2)
        out = pack_import(self.store, pack, 'replace')
        self.assertEqual(out['count']['replaced'], 1)
        self.assertEqual(self.store.get('versioned-plan', plan['id'])['versionList'][-1]['plan'].get('note'), 'second')

    def test_written_as_excel_with_its_versions(self):
        plan = self.plan_made()
        name_list = [one['name'] for one in sheet_spec_list(plan, self.store.find, 'ja')]
        self.assertEqual(name_list[:3], ['基本情報', '改版履歴', 'アクション'])


class TestApi(InputCase):
    def test_a_versioned_plan_and_its_actions_through_the_apis(self):
        source = self.action_make()
        plan = self.call('check-input/resource/create', kind='versioned-plan', name='Plan')['resource']
        pid = plan['id']
        made = self.call('check-input/versioned-plan/action/create', id=pid, data={'check': 'row-count'})
        aid = made['action']['id']
        self.call('check-input/versioned-plan/action/update', id=pid, action=aid, patch={'name': 'Counted', 'note': 'n'})
        taken = self.call('check-input/versioned-plan/action/take', id=pid, actionList=[source['id']])['takenList']
        self.assertEqual(len(taken), 1)
        self.call('check-input/versioned-plan/action/order', id=pid, idList=[taken[0], aid])
        detail = self.call('check-input/resource/get', kind='versioned-plan', id=pid)
        self.assertEqual([one['id'] for one in detail['resource']['actionList']], [taken[0], aid])
        self.assertEqual(detail['version']['number'], 1)
        self.assertEqual(detail['actionList'][1]['nameShown'], 'Counted')
        # renamed by its path, like every resource
        self.call('resource/rename', path=f'/check-input/versioned-plan/{pid}/action/{aid}', name='Rows counted')
        self.assertEqual(self.call('check-input/versioned-plan/action/get', id=pid, action=aid)['action']['name'], 'Rows counted')
        self.call('check-input/versioned-plan/version/save', id=pid, note='sent', alias='as sent')
        self.call('check-input/versioned-plan/action/remove', id=pid, action=aid)
        listed = self.call('check-input/versioned-plan/version/list', id=pid)
        self.assertEqual([(one['number'], one['actionCount'], one.get('alias')) for one in listed['versionList']], [(1, 2, 'as sent'), (2, 1, None)])
        self.call('check-input/versioned-plan/version/alias/set', id=pid, version='2', alias='next')
        got = self.call('check-input/versioned-plan/version/get', id=pid, version='as sent')
        self.assertEqual(len(got['plan']['actionList']), 2)
        self.assertIn('actionList:', got['text'])
        compared = self.call('check-input/versioned-plan/version/compare', id=pid)
        self.assertEqual(compared['count']['removed'], 1)
        out = self.call('check-input/versioned-plan/action/copy-out', id=pid, action=taken[0], name='Out')
        self.assertEqual(out['resource']['kind'], 'action')
        graph = self.call('check-input/graph')
        self.assertIn(f'/check-input/versioned-plan/{pid}/action/{taken[0]}', [one['path'] for one in graph['nodeList']])
        self.call('check-input/resource/remove', kind='versioned-plan', id=pid)
        self.assertEqual(self.call('check-input/resource/list', kind='versioned-plan')['resourceList'], [])


class TestReadByTheCheck(InputImportCase):
    def test_a_versioned_plan_becomes_a_check_plan_in_as_many_versions(self):
        member = self.action('new_memberbasic', 'new_member', 'Members')
        area = self.action('new_area', 'new_area', 'Areas', check='row-count')
        body = {k: v for k, v in member.items() if k not in ('format', 'kind', 'timeCreated', 'timeUpdated')}
        area_body = {k: v for k, v in area.items() if k not in ('format', 'kind', 'timeCreated', 'timeUpdated')}
        plan = self.store.create('versioned-plan', {'source': {'name': 'Legacy'}, 'target': {'name': 'Cloud'}, 'actionList': [body]}, 'Versioned')
        self.store.versioned.keep(plan['id'], note='first', alias='first draft')
        latest = self.store.versioned.latest(plan['id'])
        latest['actionList'][0]['columnList'] = latest['actionList'][0]['columnList'][:-1]
        latest['actionList'].append(area_body)
        self.store.versioned.write_latest(plan['id'], latest)
        data = pack_build_entries(self.store, [{'type': 'input', 'kind': 'versioned-plan', 'id': plan['id']}], 'pack')['data']
        source = {'content': base64.b64encode(data).decode('ascii'), 'name': 'pack.zip'}
        seen = self.call('check/input/inspect', **source)
        self.assertEqual(seen['planList'][0]['versionCount'], 2)
        out = self.call('check/input/import', **source, mode='plan')
        made = out['planList'][0]
        self.assertEqual((made['versionCount'], made['actionCount']), (2, 2))
        version_list = self.call('check/plan/version/list', id=made['id'])['versionList']
        self.assertEqual([one.get('alias') for one in reversed(version_list)], ['first draft', None])
        # its versions differ where the input's do: an action added, the one there changed, matched by its id
        compared = self.call('check/plan/version/compare', id=made['id'], before='first draft')
        self.assertEqual((compared['count']['added'], compared['count']['changed']), (1, 1))
        self.assertEqual(next(one for one in compared['itemList'] if one['status'] == 'changed')['how'], 'id')
        # its actions into a plan there is: those of its latest version
        into = self.call('check/plan/create', name='Into', paramList=[{'id': 'source', 'type': 'database', 'database': 'legacy'}, {'id': 'target', 'type': 'database', 'database': 'cloud'}])
        added = self.call('check/input/import', **source, mode='into', into=into['id'], pickList=[{'kind': 'versioned-plan', 'id': plan['id']}])
        self.assertEqual(len(added['into']['addedList']), 2)
        # and its versions named, as any check plan's are
        self.call('check/plan/version/alias/set', id=made['id'], version='v2', alias='latest one')
        self.assertEqual(self.call('check/plan/version/list', id=made['id'])['versionList'][0]['alias'], 'latest one')


class TestExample(InputCase):
    def test_an_example_added_to_the_input_workspace_writes_a_versioned_plan(self):
        from dmt.example.build import example_add, example_remove
        out = example_add(self.project, 'small')
        pid = out['inputPlan']
        plan = self.store.get('versioned-plan', pid)
        self.assertEqual([one.get('alias') for one in plan['versionList']], ['first draft', 'after review', None])
        self.assertEqual(problem_list_of(plan, self.store.find), [])
        self.assertEqual(version_compare(self.store.versioned, pid, '1', '2')['count']['added'], 1)
        later = version_compare(self.store.versioned, pid, '2', '3')
        self.assertEqual((later['count']['moved'] >= 1, later['count']['partSpacing']), (True, 1))
        self.assertIn('key', [one.get('how') for one in later['itemList']])
        self.assertIn('spacing', [change.get('isSpacing') and 'spacing' for one in version_compare(self.store.versioned, pid, '1', '2')['itemList'] for change in one['changeList']])
        # isolated: it goes with its instance
        example_remove(self.project, out['instance'])
        self.assertEqual(self.store.all('versioned-plan'), [])


if __name__ == '__main__':
    unittest.main()
