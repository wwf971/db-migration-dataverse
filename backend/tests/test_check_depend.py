"""A check plan as a document kept in versions, frozen by an execution into a resource of its own, and
depending on what it names by name (doc/chk_impl.md#a-document-in-versions, #dependencies; the principle:
doc/dmt_core_principle.md#the-model, *Depend by name*)."""
from __future__ import annotations

import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.check.check_depend import column_change_list
from dmt.check.check_exec import CheckExec, exec_create
from dmt.check.check_plan import (CheckPlan, plan_action_add, plan_action_get, plan_create, plan_delocalize, plan_depend_accept, plan_depend_drop, plan_depend_rebind, plan_discard,
                                  plan_get, plan_localize, plan_param_set, plan_remove, plan_save, plan_update, plan_version_checkout, plan_version_list)


class DependCase(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=20)
        self.project = self.example.project
        self.ctx = ApiContext(self.example.root)

    def tearDown(self):
        self.example.close()

    def call(self, api_name: str, **param):
        answer = api_call(api_name, param, self.ctx)
        self.assertEqual(answer['code'], 0, answer)
        return answer['data']

    def refused(self, api_name: str, **param) -> str:
        answer = api_call(api_name, param, self.ctx)
        self.assertNotEqual(answer['code'], 0, answer)
        return answer['message']

    def plan_of_area(self) -> str:
        plan = plan_create(self.project, param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])
        plan_action_add(self.project, plan['id'], {'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_area'}})
        return plan['id']


class TestVersion(DependCase):
    def test_a_plan_is_saved_in_its_version_or_as_a_new_one_and_checked_out(self):
        plan = plan_create(self.project, name='Areas', param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])
        pid = plan['id']
        # made: its first version, nothing changed since
        self.assertEqual({key: plan['version'][key] for key in ('number', 'count', 'isDirty')}, {'number': 1, 'count': 1, 'isDirty': False})
        # a change is kept as not saved: the version stays as it was
        got = plan_action_add(self.project, pid, {'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_area'}})
        self.assertTrue(got['version']['isDirty'])
        self.assertEqual(plan_get(self.project, pid, 'v1')['actionList'], [])
        self.assertEqual(len(plan_get(self.project, pid)['actionList']), 1)
        # saved into its version: still one version, holding the action now
        got = plan_save(self.project, pid)
        self.assertEqual({key: got['version'][key] for key in ('number', 'count', 'isDirty')}, {'number': 1, 'count': 1, 'isDirty': False})
        self.assertEqual(len(plan_get(self.project, pid, 'v1')['actionList']), 1)
        # nothing changed: nothing to save as a new version, and it says so
        self.assertIn('nothing changed', self.refused('check/plan/save', id=pid, isNewVersion=True))
        # changed and saved as a new version: two versions, the second the head
        plan_update(self.project, pid, {'name': 'Areas, renamed'})
        got = plan_save(self.project, pid, is_new_version=True, note='renamed')
        self.assertEqual({key: got['version'][key] for key in ('number', 'count', 'isDirty', 'note')}, {'number': 2, 'count': 2, 'isDirty': False, 'note': 'renamed'})
        self.assertEqual([(one['number'], one['isHead']) for one in plan_version_list(self.project, pid)['versionList']], [(2, True), (1, False)])
        # a change thrown away: the version as it was saved
        plan_update(self.project, pid, {'name': 'not kept'})
        self.assertEqual(plan_discard(self.project, pid)['name'], 'Areas, renamed')
        # another version checked out: read and changed from then on; with changes not saved, refused unless they are thrown away
        plan_update(self.project, pid, {'name': 'not kept either'})
        self.assertIn('changes not saved', self.refused('check/plan/version/checkout', id=pid, version='v1'))
        got = plan_version_checkout(self.project, pid, 'v1', is_discarded=True)
        self.assertEqual((got['name'], got['version']['number'], got['version']['isDirty']), ('Areas', 1, False))
        self.assertEqual(self.project.workspace.record(pid)['name'], 'Areas')
        # a version read alone is never written
        self.assertIn('never changed', str(_raised(lambda: CheckPlan(self.project, pid, 'v2').write())))

    def test_an_execution_freezes_its_plan_into_a_resource_of_its_own(self):
        pid = self.plan_of_area()
        plan_save(self.project, pid, note='areas')
        made = exec_create(self.project, pid)
        one = CheckExec(self.project, made['id'])
        frozen = one.frozen()
        # where it came from is said: the plan, its name, the version, saved
        self.assertEqual({key: frozen['from'][key] for key in ('plan', 'versionNumber', 'isUnsaved')}, {'plan': pid, 'versionNumber': 1, 'isUnsaved': False})
        self.assertEqual(made['from']['planName'], frozen['from']['planName'])
        # the plan as its page draws it, and its document with every definition it used
        self.assertEqual([action['id'] for action in frozen['view']['actionList']], [action['id'] for action in frozen['document']['actionList']])
        self.assertTrue(frozen['view']['isFrozen'])
        local = frozen['document']['local']
        self.assertEqual(sorted(table['logical'] for table in local['source']['tableList']), ['new_area'])
        self.assertTrue(local['source']['tableList'][0]['localFrom']['isFrozen'])
        # the version it was made from is kept as it was: saved into it no more, saved as a new version
        plan_update(self.project, pid, {'name': 'changed afterwards'})
        self.assertIn('kept as it was', self.refused('check/plan/save', id=pid))
        self.assertTrue(plan_version_list(self.project, pid)['versionList'][0]['isLocked'])
        self.assertEqual(plan_save(self.project, pid, is_new_version=True)['version']['number'], 2)
        # the plan removed: the execution runs, and says where it came from
        plan_remove(self.project, pid)
        self.assertEqual(one.run()['reason'], 'completed')
        got = CheckExec(self.project, made['id']).describe(is_detailed=True)
        self.assertEqual((got['state'], got['from']['plan']), ('complete', pid))
        self.assertEqual(self.call('check/exec/report', id=made['id'])['from']['versionNumber'], 1)

    def test_an_execution_of_changes_not_saved_says_so_and_locks_nothing(self):
        pid = self.plan_of_area()
        made = exec_create(self.project, pid)
        self.assertTrue(made['from']['isUnsaved'])
        self.assertFalse(plan_version_list(self.project, pid)['versionList'][0]['isLocked'])


class TestDepend(DependCase):
    def test_a_table_gone_leaves_its_action_out_and_is_pointed_at_another(self):
        pid = self.plan_of_area()
        plan_action_add(self.project, pid, {'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'table': 'new_room'}})
        # the source bound to another database, which has no new_unit: that action is left out, the other runs
        got = plan_param_set(self.project, pid, {'id': 'source', 'type': 'database', 'database': 'cloud'})
        by_table = {one['source']['table']: one for one in got['actionList']}
        self.assertTrue(by_table['new_unit']['isLeftOut'])
        self.assertFalse(by_table['new_area']['isLeftOut'])
        self.assertFalse([one for one in by_table['new_unit']['problemList'] if one['level'] == 'error'])
        self.assertTrue(got['isRunnable'])
        missing = [one for one in got['dependList'] if one['kind'] == 'table-missing']
        self.assertEqual([(one['param'], one['table'], one['effect']) for one in missing], [('source', 'new_unit', 'action')])
        # what it expected of the table is said with it
        self.assertEqual(missing[0]['expected']['logical'], 'new_unit')
        # pointed at a table of the database it is bound to now: the action reads it, its columns held against it by their names
        got = plan_depend_rebind(self.project, pid, 'source', 'new_unit', 'new_room', side='source')
        action = next(one for one in got['actionList'] if one['source']['table'] == 'new_room')
        self.assertFalse(action['isLeftOut'])
        self.assertEqual(action['expect']['source']['table']['logical'], 'new_room')
        # bound back: the action reads new_room, which legacy lacks, until it is pointed back at new_unit
        got = plan_param_set(self.project, pid, {'id': 'source', 'type': 'database', 'database': 'legacy'})
        self.assertEqual([one['source']['table'] for one in got['actionList'] if one['isLeftOut']], ['new_room'])
        got = plan_depend_rebind(self.project, pid, 'source', 'new_room', 'new_unit')
        self.assertFalse(any(one['isLeftOut'] for one in got['actionList']))

    def test_a_column_gone_leaves_its_rules_out_and_is_pointed_at_another_or_dropped(self):
        pid = self.plan_of_area()
        aid = plan_get(self.project, pid)['actionList'][0]['id']
        action = plan_action_get(self.project, pid, aid)['action']
        self.call('check/plan/action/set', id=pid, action=aid, data={**action, 'column': {'from': 'inline', 'columnList': [
            {'source': 'new_name', 'target': 'new_title', 'compare': 'same'}, {'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}})
        got = plan_get(self.project, pid)
        self.assertTrue(got['isRunnable'])
        missing = next(one for one in got['dependList'] if one['kind'] == 'column-missing')
        self.assertEqual((missing['param'], missing['table'], missing['column'], missing['effect'], missing['sideList']), ('target', 'new_area', 'new_title', 'rule', ['target']))
        # pointed at another column wherever the action names it: compared again
        got = plan_depend_rebind(self.project, pid, 'target', 'new_area', 'new_name', column='new_title', side='target')
        self.assertFalse([one for one in got['dependList'] if one['kind'] == 'column-missing'])
        self.assertEqual(len(got['actionList'][0]['resolved']['columnList']), 2)
        # or its rules dropped
        self.call('check/plan/action/set', id=pid, action=aid, data={**action, 'column': {'from': 'inline', 'columnList': [
            {'source': 'new_name', 'target': 'new_title', 'compare': 'same'}, {'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}})
        got = plan_depend_drop(self.project, pid, 'target', 'new_area', 'new_title', side='target')
        self.assertEqual([rule['target'] for rule in got['actionList'][0]['column']['columnList']], ['new_name'])
        # a column of a key is not dropped from here: it is changed in its form
        self.call('check/plan/action/set', id=pid, action=aid, data={**action, 'identify': {'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_name', 'target': 'new_title'}]}})
        self.assertTrue(plan_get(self.project, pid)['actionList'][0]['isLeftOut'])
        self.assertIn('the key', self.refused('check/plan/depend/drop', id=pid, param='target', table='new_area', column='new_title'))

    def test_a_column_changed_is_said_until_it_is_accepted(self):
        self.assertEqual(column_change_list({'name': 'A', 'type': 'String'}, {'name': 'B', 'type': 'String'}), [])
        self.assertEqual(column_change_list({'name': 'A', 'type': 'String'}, {'name': 'A', 'type': 'Lookup', 'targetList': ['account']}),
                         [{'key': 'type', 'expected': 'String', 'found': 'Lookup'}, {'key': 'targetList', 'expected': None, 'found': ['account']}])
        self.assertEqual(column_change_list({}, {'type': 'String'}), [])
        pid = self.plan_of_area()
        plan_localize(self.project, pid, 'target')
        # the definition localized changed as a new reading would have it: the column is said, compared still
        plan = CheckPlan(self.project, pid)
        table = plan.data['local']['target']['tableList'][0]
        column = next(one for one in table['columnList'] if one['logical'] == 'new_name')
        column['type'] = 'Memo'
        plan.write()
        got = plan_get(self.project, pid)
        changed = next(one for one in got['dependList'] if one['kind'] == 'column-changed')
        self.assertEqual((changed['column'], changed['effect'], changed['changeList'][0]['found']), ('new_name', 'none', 'Memo'))
        self.assertTrue(got['isRunnable'])
        got = plan_depend_accept(self.project, pid)
        self.assertFalse([one for one in got['dependList'] if one['kind'] == 'column-changed'])
        self.assertEqual(got['actionList'][0]['expect']['target']['column']['new_name']['type'], 'Memo')

    def test_what_is_localized_needs_its_database_no_more(self):
        pid = self.plan_of_area()
        got = plan_localize(self.project, pid, 'source')
        self.assertEqual(got['localized']['tableList'], ['new_area'])
        param = next(one for one in got['paramList'] if one['id'] == 'source')
        self.assertEqual(param['local']['tableCount'], 1)
        # no action changed: each names what it named
        self.assertEqual(got['actionList'][0]['source'], {'param': 'source', 'table': 'new_area'})
        # bound to nothing: its actions still resolve against what is local, and cannot run
        got = plan_param_set(self.project, pid, {'id': 'source', 'type': 'database'})
        action = got['actionList'][0]
        self.assertTrue(action['resolved'])
        self.assertFalse(action['isRunnable'])
        self.assertIn('binding-none', [one['kind'] for one in got['dependList']])
        self.assertIn('bound to no database', self.refused('check/exec/create', plan=pid))
        # bound again, and its definitions taken from the database again
        plan_param_set(self.project, pid, {'id': 'source', 'type': 'database', 'database': 'legacy'})
        got = plan_delocalize(self.project, pid, 'source')
        self.assertEqual(next(one for one in got['paramList'] if one['id'] == 'source')['local']['tableCount'], 0)
        self.assertTrue(got['isRunnable'])

    def test_what_a_schema_gives_is_localized_into_the_actions(self):
        sid = self.example.schema_make()
        plan = plan_create(self.project, schema=sid)
        pid = plan['id']
        before = {one['source']['table']: one['resolved']['columnList'] for one in plan['actionList']}
        got = plan_localize(self.project, pid, 'schema')
        self.assertTrue(got['localized']['actionList'])
        for one in got['actionList']:
            self.assertEqual((one['column']['from'], one['identify']['from']), ('inline', 'inline'))
            # every rule compares as it did, through mappings of the plan's own
            self.assertEqual([(rule['source'], rule['compare']) for rule in one['resolved']['columnList']], [(rule['source'], rule['compare']) for rule in before[one['source']['table']]])
        self.assertTrue(got['choiceMapList'])
        # the schema is used by nothing now: the parameter can go
        self.assertEqual([one['id'] for one in self.call('check/plan/param/remove', id=pid, param='schema')['paramList']], ['source', 'target'])

    def test_a_scope_gone_narrows_nothing(self):
        from dmt.scope.scope_store import scope_create
        pid = self.plan_of_area()
        scope = scope_create(self.project, 'legacy', 'table', 'Areas', [{'logical': 'new_area'}])
        got = plan_param_set(self.project, pid, {'id': 'source', 'type': 'database', 'database': 'legacy', 'tableScope': {'holder': 'legacy', 'scope': scope['id']}})
        self.assertEqual(next(one for one in got['paramList'] if one['id'] == 'source')['concern']['tableCount'], 1)
        # localized with the plan: the scope of the database is copied, the parameter names the copy
        got = plan_localize(self.project, pid, 'source')
        self.assertEqual(next(one for one in got['paramList'] if one['id'] == 'source')['tableScope']['holder'], pid)
        # a scope gone (its holder took it away, or the plan names one that never was): said, and every table is of concern again
        plan = CheckPlan(self.project, pid)
        plan.data['paramList'][0]['tableScope'] = {'holder': 'legacy', 'scope': 'gone'}
        plan.write()
        got = plan_get(self.project, pid)
        self.assertIn('scope-missing', [one['kind'] for one in got['dependList']])
        self.assertEqual(got['paramList'][0]['concern']['tableCount'], got['paramList'][0]['concern']['tableTotal'])
        self.assertTrue(got['isRunnable'])


def _raised(work):
    try:
        work()
    except Exception as error:
        return getattr(error, 'message', error)
    return None


if __name__ == '__main__':
    unittest.main()
