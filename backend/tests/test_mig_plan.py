"""The migration plan as one document (doc/dmt_core_mig_plan.md): kept in versions (changes not saved,
saved into the version or as a new one, discarded, another version checked out, a version an execution
froze kept as it was); working on tables of its own (copied once, a target table that is not in the target
yet, held against its database as read); depending on what it names by name (a column gone leaves its
entry out and the rest compiled, pointed at another column, accepted, dropped; a parameter bound to
nothing or rebound); what it still takes from a database localized."""
from __future__ import annotations

import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.mig.mig_exec import exec_create
from dmt.mig.mig_plan import (MigPlan, plan_create, plan_depend_accept, plan_depend_drop, plan_depend_rebind, plan_discard, plan_get, plan_localize,
                              plan_map_add, plan_map_get, plan_map_set, plan_param_set, plan_save, plan_table_add, plan_table_column_remove,
                              plan_table_column_set, plan_table_remove, plan_table_use, plan_table_version_add, plan_update, plan_version_checkout,
                              plan_version_list)


def depend_kind_set(plan: dict) -> set:
    return {one['kind'] for one in plan['dependList']}


class PlanCase(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=10)
        self.project = self.example.project

    def tearDown(self):
        self.example.close()

    def call(self, name: str, **param):
        answer = api_call(name, param, ApiContext(self.project.root))
        self.assertEqual(answer['code'], 0, answer)
        return answer['data']


class TestVersions(PlanCase):
    def test_a_document_in_versions(self):
        pid = plan_create(self.project, 'legacy', 'cloud', 'versions', table_list=['new_area'])['id']
        # a change goes into what is not saved: the version read stays as it was
        changed = plan_update(self.project, pid, {'note': 'first thoughts'})
        self.assertTrue(changed['version']['isDirty'])
        self.assertEqual(plan_get(self.project, pid, 'v1')['note'], '')
        plan_save(self.project, pid)
        self.assertEqual((plan_get(self.project, pid)['note'], plan_get(self.project, pid)['version']['number']), ('first thoughts', 1))
        # as a new version: the head from then on; nothing changed, refused
        plan_update(self.project, pid, {'option': {'rangeCount': 2}})
        saved = plan_save(self.project, pid, is_new_version=True, note='two ranges')
        self.assertEqual((saved['version']['number'], saved['version']['count']), (2, 2))
        self.assertNotEqual(api_call('mig-plan/save', {'id': pid, 'isNewVersion': True}, ApiContext(self.project.root))['code'], 0)
        # discarded; another version checked out (refused with changes not saved)
        plan_update(self.project, pid, {'note': 'not kept'})
        self.assertEqual(plan_discard(self.project, pid)['note'], 'first thoughts')
        plan_update(self.project, pid, {'note': 'in the way'})
        self.assertNotEqual(api_call('mig-plan/version/checkout', {'id': pid, 'version': 'v1'}, ApiContext(self.project.root))['code'], 0)
        out = plan_version_checkout(self.project, pid, 'v1', is_discarded=True)
        self.assertEqual(out['compiled']['option']['rangeCount'], 16)
        self.assertEqual([one['number'] for one in plan_version_list(self.project, pid)['versionList']], [2, 1])

    def test_a_version_is_removed_but_the_one_read_now_the_only_one_and_a_locked_one(self):
        pid = plan_create(self.project, 'legacy', 'cloud', 'removed', table_list=['new_area'])['id']
        remove = lambda version: api_call('mig-plan/version/remove', {'id': pid, 'version': version}, ApiContext(self.project.root))
        self.assertIn('the only version', remove('v1')['message'])
        for number in (2, 3):
            plan_update(self.project, pid, {'note': f'number {number}'})
            plan_save(self.project, pid, is_new_version=True, note=f'number {number}')
        self.assertIn('read now', remove('v3')['message'])
        kept = plan_version_list(self.project, pid)['versionList'][-1]['versionId']
        MigPlan(self.project, pid).version_lock(kept)
        self.assertIn('kept as it was', remove('v1')['message'])
        # the versions left are numbered by their place, the one read now stays
        out = remove('v2')
        self.assertEqual(out['code'], 0, out)
        self.assertEqual([(one['number'], one['note'], one['isHead']) for one in out['data']['versionList']], [(2, 'number 3', True), (1, 'made', False)])
        self.assertEqual((out['data']['version']['number'], out['data']['version']['count']), (2, 2))
        self.assertEqual(plan_get(self.project, pid)['note'], 'number 3')

    def test_the_version_an_execution_froze_is_kept_as_it_was(self):
        pid = self.example.plan_make()
        execution = exec_create(self.project, pid)
        self.assertEqual(execution['from']['versionNumber'], 2)
        self.assertTrue(MigPlan(self.project, pid).version_info()['isLocked'])
        plan_update(self.project, pid, {'note': 'later'})
        self.assertNotEqual(api_call('mig-plan/save', {'id': pid}, ApiContext(self.project.root))['code'], 0)
        self.assertEqual(plan_save(self.project, pid, is_new_version=True)['version']['number'], 3)
        # made with changes not saved: it says so, and locks nothing
        plan_update(self.project, pid, {'note': 'not saved'})
        later = exec_create(self.project, pid)
        self.assertTrue(later['from']['isUnsaved'])
        self.assertFalse(MigPlan(self.project, pid).version_info()['isLocked'])


class TestTables(PlanCase):
    def test_a_target_table_not_made_yet_is_a_table_of_the_plan(self):
        """the target table is a copy of the source table, assumed to be in the target: not there yet, said,
        and the plan compiles a migration into it"""
        pid = plan_create(self.project, 'legacy', 'cloud', 'not yet', table_list=[])['id']
        out = plan_map_add(self.project, pid, {'pairList': [{'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'copyOf': 'source', 'logical': 'new_unitnext'}}]})
        made = next(one for one in out['tableMapList'] if one['id'] == out['addedList'][0])
        self.assertEqual(made['state'], 'ready', made['problemList'])
        target = next(one for one in out['tableList'] if one['param'] == 'target')
        self.assertEqual((target['logical'], target['from']['kind']), ('new_unitnext', 'table'))
        self.assertEqual(target['state']['state'], 'not-read')
        self.assertIn('table-not-read', depend_kind_set(out))
        self.assertIn(f'migrate.{made["id"]}', {one['id'] for one in out['compiled']['groupList']})
        # a table read by a map is not removed
        self.assertNotEqual(api_call('mig-plan/table/remove', {'id': pid, 'table': target['id']}, ApiContext(self.project.root))['code'], 0)

    def test_a_column_gone_leaves_its_entry_out_and_is_processed(self):
        pid = self.example.plan_make()
        plan = plan_get(self.project, pid)
        estate = next(one for one in plan['tableList'] if one['param'] == 'target' and one['logical'] == 'new_estate')
        # a new version of the target table without a column, the maps moved to it: the column is missing
        plan_table_version_add(self.project, pid, estate['id'], note='without new_location', is_moved=True)
        after = plan_table_column_remove(self.project, pid, estate['id'], 'new_location')['plan']
        group = [one for one in after['dependList'] if one['kind'] == 'column-missing' and one.get('column') == 'new_location']
        self.assertEqual((len(group), group[0]['effect'], group[0]['mapList'][0]['id']), (1, 'rule', 'new_property'))
        self.assertTrue(after['isRunnable'], after['runnableWhy'])
        columns = {column['target'] for column in after['compiled']['table']['new_property']['columnList']}
        self.assertNotIn('new_location', columns)
        self.assertIn('new_name', columns)
        # pointed at another column of the table: compiled again into it
        plan_table_column_set(self.project, pid, estate['id'], {'logical': 'new_place', 'name': '所在地', 'type': 'String'})
        rebound = plan_depend_rebind(self.project, pid, estate['id'], to='new_place', column='new_location', side='target')
        self.assertEqual(rebound['changedList'], ['new_property'])
        self.assertIn('new_place', {column['target'] for column in rebound['compiled']['table']['new_property']['columnList']})
        self.assertNotIn('column-missing', {one['kind'] for one in rebound['dependList'] if one.get('column') in ('new_location', 'new_place')})
        # the earlier version is kept as it was: moved back to it, its column is there again
        back = plan_table_use(self.project, pid, estate['id'], 1)
        self.assertIn('column-missing', {one['kind'] for one in back['dependList'] if one.get('column') == 'new_place'})
        # dropped: the entries naming it taken out
        dropped = plan_depend_drop(self.project, pid, estate['id'], 'new_place', side='target')
        self.assertFalse([entry for entry in plan_map_get(self.project, pid, 'new_property')['map']['columnList'] if entry.get('target') == 'new_place'])
        self.assertNotIn('column-missing', {one['kind'] for one in dropped['dependList'] if one.get('column') == 'new_place'})

    def test_a_column_of_another_type_is_said_until_accepted(self):
        pid = self.example.plan_make()
        area = next(one for one in plan_get(self.project, pid)['tableList'] if one['param'] == 'source' and one['logical'] == 'new_area')
        plan_table_column_set(self.project, pid, area['id'], {'logical': 'new_name', 'name': 'エリア名', 'type': 'Memo'}, column='new_name')
        changed = plan_get(self.project, pid)
        self.assertIn('column-changed', depend_kind_set(changed))
        accepted = plan_depend_accept(self.project, pid, map_id='new_area')
        self.assertNotIn('column-changed', {one['kind'] for one in accepted['dependList'] if 'new_area' in [each['id'] for each in one.get('mapList') or []]})

    def test_a_key_column_gone_leaves_the_map_out(self):
        pid = self.example.plan_make()
        master = next(one for one in plan_get(self.project, pid)['tableList'] if one['param'] == 'target' and one['logical'] == 'new_propertymaster')
        out = plan_table_column_remove(self.project, pid, master['id'], 'new_code')['plan']
        found = next(one for one in out['tableMapList'] if one['id'] == 'new_propertymaster')
        self.assertTrue(found['isLeftOut'])
        self.assertIn('match column new_code', found['leftOutWhy'])
        self.assertNotIn('migrate.new_propertymaster', {one['id'] for one in out['compiled']['groupList']})
        # a column of a key is not dropped: it is changed in the form of the map
        self.assertNotEqual(api_call('mig-plan/depend/drop', {'id': pid, 'table': master['id'], 'column': 'new_code', 'side': 'target'}, ApiContext(self.project.root))['code'], 0)


class TestParameters(PlanCase):
    def test_bound_to_nothing_resolves_and_does_not_run(self):
        pid = self.example.plan_make()
        out = plan_param_set(self.project, pid, {'id': 'target', 'database': None})
        self.assertIn('binding-none', depend_kind_set(out))
        self.assertFalse(out['isRunnable'])
        self.assertIn('bound to no database', out['runnableWhy'])
        # the maps still resolve against the plan's own tables, and are drawn
        self.assertEqual(sum(1 for one in out['tableMapList'] if one['state'] == 'ready'), 7)
        self.assertNotEqual(api_call('mig-exec/create', {'plan': pid}, ApiContext(self.project.root))['code'], 0)
        back = plan_param_set(self.project, pid, {'id': 'target', 'database': 'cloud'})
        self.assertTrue(back['isRunnable'], back['runnableWhy'])

    def test_option_sets_localized(self):
        pid = self.example.plan_make()
        plan = MigPlan(self.project, pid)
        plan.data['choiceList'] = [one for one in plan.data['choiceList'] if one.get('param') != 'source']
        plan.write('option sets gone')
        out = plan_localize(self.project, pid, 'source')
        self.assertTrue(out['localized']['choiceList'])


class TestApis(PlanCase):
    def test_a_plan_by_its_apis(self):
        made = self.call('mig-plan/create', source='legacy', target='cloud', tableList=['new_area'])
        pid = made['id']
        self.assertEqual(self.call('mig-plan/table/list', id=pid, param='source')['concern']['tableCount'], 7)
        self.call('mig-plan/map/add', id=pid, add={'tableList': ['new_unit']})
        unit = self.call('mig-plan/map/set', id=pid, map='new_unit', data={'target': {'param': 'target', 'table': 'new_room'}})
        self.assertEqual(unit['tableBySide']['target']['logical'], 'new_room')
        proposed = self.call('mig-plan/map/propose', id=pid, map='new_unit')
        self.assertIn('copy', {entry['process'] for entry in proposed['map']['columnList']})
        self.call('mig-plan/map/column/set', id=pid, map='new_unit', entry={'source': 'new_number', 'process': 'skip', 'reason': 'not needed'})
        self.assertEqual(next(entry for entry in self.call('mig-plan/map/get', id=pid, map='new_unit')['map']['columnList'] if entry.get('source') == 'new_number')['process'], 'skip')
        saved = self.call('mig-plan/save', id=pid, isNewVersion=True, note='rooms')
        self.assertEqual(saved['version']['number'], 2)
        self.call('mig-plan/map/remove', id=pid, map='new_unit')
        self.assertEqual([one['id'] for one in self.call('mig-plan/get', id=pid)['tableMapList']], ['new_area'])
        self.call('mig-plan/remove', id=pid)

    def test_plans_are_put_in_order_beside_their_versions(self):
        """a plan's place among the plans is its rank (doc/dmt_core.md#the-order-of-a-list), kept beside its
        versions: a move makes no version and no change not saved, and a save, a discard or a check out
        keeps it"""
        id_list = [plan_create(self.project, 'legacy', 'cloud', name, table_list=['new_area'])['id'] for name in ('One', 'Two', 'Three')]
        name_list = lambda: [one['name'] for one in self.call('mig-plan/list')['planList']]  # noqa: E731
        self.assertEqual(name_list(), ['One', 'Two', 'Three'])
        written = self.call('mig-plan/move', id=id_list[2], before=id_list[0])['rankById']
        self.assertEqual(list(written), [id_list[2]])
        self.assertEqual(name_list(), ['Three', 'One', 'Two'])
        version = self.call('mig-plan/get', id=id_list[2])['version']
        self.assertEqual((version['count'], version['isDirty']), (1, False))
        # a change not saved, saved as a new version, discarded, another version checked out: it stays
        self.call('mig-plan/update', id=id_list[2], patch={'note': 'later'})
        self.call('mig-plan/save', id=id_list[2], isNewVersion=True)
        self.call('mig-plan/update', id=id_list[2], patch={'note': 'thrown away'})
        self.call('mig-plan/discard', id=id_list[2])
        self.call('mig-plan/version/checkout', id=id_list[2], version='v1')
        self.assertEqual(name_list(), ['Three', 'One', 'Two'])
        # last: those it passes are ranked for the first time; the list keeps the order dragged
        self.call('mig-plan/move', id=id_list[2])
        self.assertEqual(name_list(), ['One', 'Two', 'Three'])
        self.call('mig-plan/move', id=id_list[1], after=id_list[2])
        self.assertEqual(name_list(), ['One', 'Three', 'Two'])
        self.assertFalse(self.call('mig-plan/get', id=id_list[1])['version']['isDirty'])
        answer = api_call('mig-plan/move', {'id': id_list[0], 'before': id_list[0]}, ApiContext(self.project.root))
        self.assertIn('not beside itself', answer['message'])


class TestMapView(PlanCase):
    """what a check plan reads of a migration plan: its table maps by the logical names of their tables,
    computed with one resolver for all of them, once while the plan is not changed (a check plan reads them
    for each of its actions: rebuilding the plan each time made the medium example take ten times longer)"""

    def test_the_map_views_are_computed_once_and_again_after_a_write(self):
        from dmt.mig.mig_plan import map_view_list, map_view_of
        pid = self.example.plan_make()
        plan = MigPlan(self.project, pid)
        built = []
        resolver = plan.resolver
        plan.resolver = lambda: built.append(1) or resolver()
        view_list = map_view_list(plan)
        self.assertTrue(view_list)
        for one in view_list:
            self.assertEqual(map_view_of(plan, one['id'])['source'], one['source'])
        self.assertIsNone(map_view_of(plan, 'no-such-map'))
        self.assertEqual(len(built), 1, 'one resolver for every map view')
        plan.data['tableMapList'] = [one for one in plan.data['tableMapList'] if one['id'] != view_list[0]['id']]
        plan.write('a map taken out')
        self.assertIsNone(map_view_of(plan, view_list[0]['id']), 'a write clears what was computed')
        self.assertEqual(len(built), 2)


if __name__ == '__main__':
    unittest.main()
