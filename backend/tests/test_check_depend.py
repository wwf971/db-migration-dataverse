"""A check plan as a document kept in versions, frozen by an execution into a resource of its own, holding
its own tables (copied in once, kept in versions, assumed to be in a database parameter), and depending on
what it names by name (doc/chk_impl.md#a-document-in-versions, #the-tables-of-a-plan, #dependencies; the
principle: doc/dmt_core_principle.md#the-model, *Depend by name*)."""
from __future__ import annotations

import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.check.check_depend import column_change_list
from dmt.check.check_exec import CheckExec, exec_create
from dmt.check.check_plan import (PLAN_FORMAT_BEFORE, CheckPlan, plan_action_add, plan_action_get, plan_create, plan_depend_accept, plan_depend_drop, plan_depend_rebind, plan_discard,
                                  plan_get, plan_localize, plan_param_set, plan_remove, plan_save, plan_table_add, plan_table_column_remove, plan_table_column_set, plan_table_get,
                                  plan_table_set, plan_table_use, plan_table_version_add, plan_update, plan_version_checkout, plan_version_list)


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

    @staticmethod
    def table_of(plan: dict, param: str, logical: str) -> dict:
        """a table of the plan by where it is assumed to be and its logical name"""
        return next(one for one in plan['tableList'] if one['param'] == param and one['logical'] == logical)

    @staticmethod
    def kinds(plan: dict) -> list:
        return sorted({one['kind'] for one in plan['dependList']})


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
        # the plan as its page draws it, and its document with every table it used: its own copies
        self.assertEqual([action['id'] for action in frozen['view']['actionList']], [action['id'] for action in frozen['document']['actionList']])
        self.assertTrue(frozen['view']['isFrozen'])
        table_list = frozen['document']['tableList']
        self.assertEqual(sorted((table['param'], table['versionList'][-1]['definition']['logical']) for table in table_list), [('source', 'new_area'), ('target', 'new_area')])
        self.assertEqual(table_list[0]['from']['kind'], 'reading')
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

    def test_plans_are_put_in_order_beside_their_versions(self):
        """a check plan's place among the check plans is its rank (doc/dmt_core.md#the-order-of-a-list): a
        move makes no version and no change not saved; a plan with changes not saved keeps them"""
        id_list = [plan_create(self.project, name=name, param_list=[{'type': 'database', 'database': 'legacy'}])['id'] for name in ('One', 'Two', 'Three')]
        name_list = lambda: [one['name'] for one in self.call('check/plan/list')['planList']]  # noqa: E731
        self.assertEqual(name_list(), ['One', 'Two', 'Three'])
        plan_update(self.project, id_list[0], {'note': 'not saved yet'})
        self.call('check/plan/move', id=id_list[0], after=id_list[2])
        self.assertEqual(name_list(), ['Two', 'Three', 'One'])
        got = self.call('check/plan/get', id=id_list[0])
        self.assertEqual((got['note'], got['version']['isDirty'], got['version']['count']), ('not saved yet', True, 1))
        plan_save(self.project, id_list[0])
        self.call('check/plan/move', id=id_list[1], before=id_list[0])
        self.assertEqual(name_list(), ['Three', 'Two', 'One'])
        self.assertFalse(self.call('check/plan/get', id=id_list[1])['version']['isDirty'])
        self.assertIn('no check plan gone', self.refused('check/plan/move', id=id_list[1], before='gone'))


class TestTable(DependCase):
    def test_an_action_made_copies_its_tables_into_the_plan_once(self):
        pid = self.plan_of_area()
        got = plan_get(self.project, pid)
        self.assertEqual(len(got['tableList']), 2)
        source = self.table_of(got, 'source', 'new_area')
        # where it came from is said: the database as read, the reading; followed no more
        self.assertEqual((source['from']['kind'], source['from']['database'], source['version']), ('reading', 'legacy', 1))
        action = got['actionList'][0]
        self.assertEqual(action['source'], {'table': source['id'], 'version': 1})
        self.assertEqual(action['tableBySide']['source']['logical'], 'new_area')
        # a second action on the same table reads the plan's copy: nothing is copied twice
        got = plan_action_add(self.project, pid, {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_area'}})
        self.assertEqual(len(got['tableList']), 2)
        self.assertEqual(len(self.table_of(got, 'source', 'new_area')['actionList']), 2)
        # the plan's tables are as their databases were read: nothing said
        self.assertFalse([one for one in got['dependList'] if one['kind'] in ('table-not-read', 'table-differs')])
        self.assertEqual(self.table_of(got, 'target', 'new_area')['state']['state'], 'as-read')

    def test_a_table_not_in_its_database_yet_is_checked_by_a_copy_assumed_to_be_there(self):
        plan = plan_create(self.project, param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])
        pid = plan['id']
        # Cloud has no new_unit: the target is a copy of the source table, assumed to be in Cloud
        got = plan_action_add(self.project, pid, {'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'copyOf': 'source'}})
        target = self.table_of(got, 'target', 'new_unit')
        self.assertEqual((target['from']['kind'], target['from']['version']), ('table', 1))
        action = got['actionList'][0]
        self.assertFalse(action['isLeftOut'])
        # the columns compared, by their names: the copy has the columns of the source
        self.assertTrue(action['resolved']['columnList'])
        # not in Cloud as read: said, nothing left out, the plan can run (the table is read from Cloud when it runs)
        said = next(one for one in got['dependList'] if one['kind'] == 'table-not-read')
        self.assertEqual((said['param'], said['table'], said['effect']), ('target', 'new_unit', 'none'))
        self.assertTrue(got['isRunnable'])
        # the option set its columns use is the plan's, assumed to be in Cloud too
        self.assertIn('new_layout', got['choiceByParam']['target'])
        # a copy of a name the parameter holds already is refused: a lookup finds a table by its name
        self.assertIn('already', self.refused('check/plan/action/add', id=pid, add={'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'copyOf': 'source'}}))
        # renamed as the target will call it: its actions say they read a table of another name until it is accepted
        got = plan_table_set(self.project, pid, target['id'], {'logical': 'new_room2', 'name': '部屋'})['plan']
        self.assertIn('table-changed', self.kinds(got))
        got = plan_depend_accept(self.project, pid, table=target['id'])
        self.assertNotIn('table-changed', self.kinds(got))

    def test_a_version_of_a_table_keeps_what_its_actions_read(self):
        pid = self.plan_of_area()
        target = self.table_of(plan_get(self.project, pid), 'target', 'new_area')
        # a new version, a column taken out of it: the actions read version 1 still, as it was
        plan_table_version_add(self.project, pid, target['id'], note='without the name')
        got = plan_table_column_remove(self.project, pid, target['id'], 'new_name')
        self.assertEqual((got['version'], got['versionNumber'], got['isLatest']), (2, 2, True))
        self.assertEqual([one['readerCount'] for one in got['versionList']], [1, 0])
        self.assertIn('new_name', [one['logical'] for one in plan_table_get(self.project, pid, target['id'], version=1)['definition']['columnList']])
        plan = got['plan']
        self.assertNotIn('column-missing', self.kinds(plan))
        # the version against its database as read: Cloud has a column more
        self.assertEqual((got['difference']['state'], got['difference']['columnAdded']), ('differs', ['new_name']))
        # the actions moved to version 2: what they expect of new_name is held against it, and said
        got = plan_table_use(self.project, pid, target['id'], 2)
        missing = next(one for one in got['dependList'] if one['kind'] == 'column-missing')
        self.assertEqual((missing['column'], missing['sideList'], missing['tableId']), ('new_name', ['target'], target['id']))
        # its rules dropped, or the column put back into the latest version: compared again
        plan_table_column_set(self.project, pid, target['id'], {'logical': 'new_name', 'name': '名前', 'type': 'String'})
        self.assertNotIn('column-missing', self.kinds(plan_get(self.project, pid)))
        # a column of the latest version of another type: said until accepted, compared still
        got = plan_table_column_set(self.project, pid, target['id'], {'logical': 'new_name', 'name': '名前', 'type': 'Memo'}, column='new_name')['plan']
        changed = next(one for one in got['dependList'] if one['kind'] == 'column-changed')
        self.assertEqual((changed['column'], changed['effect'], changed['changeList'][0]['found']), ('new_name', 'none', 'Memo'))
        self.assertTrue(got['isRunnable'])
        got = plan_depend_accept(self.project, pid)
        self.assertNotIn('column-changed', self.kinds(got))
        self.assertEqual(got['actionList'][0]['expect']['target']['column']['new_name']['type'], 'Memo')
        # copied again from Cloud as read: a third version, as Cloud has it
        got = plan_table_version_add(self.project, pid, target['id'], is_read=True, is_moved=True)
        self.assertEqual((got['version'], got['difference']['state']), (3, 'as-read'))

    def test_an_action_moved_to_another_table_holds_what_it_expects_against_it(self):
        pid = self.plan_of_area()
        aid = plan_get(self.project, pid)['actionList'][0]['id']
        action = plan_action_get(self.project, pid, aid)['action']
        self.call('check/plan/action/set', id=pid, action=aid, data={**action, 'column': {'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}})
        room = plan_table_add(self.project, pid, 'target', {'param': 'target', 'table': 'new_room'})
        target = self.table_of(plan_get(self.project, pid), 'target', 'new_area')
        # pointed at new_room: the action was written for new_area, and new_room has no new_name
        got = plan_depend_rebind(self.project, pid, target['id'], room['id'], side='target')
        self.assertEqual(got['actionList'][0]['target'], {'table': room['id'], 'version': 1})
        self.assertEqual(self.kinds(got), ['column-missing', 'table-changed'])
        self.assertTrue(got['isRunnable'])
        # pointed at another column of it
        got = plan_depend_rebind(self.project, pid, room['id'], 'new_number', column='new_name', side='target')
        self.assertEqual(self.kinds(got), ['table-changed'])
        # back at new_area: what was expected of the table is as it was
        got = plan_depend_rebind(self.project, pid, room['id'], target['id'])
        self.assertNotIn('table-changed', self.kinds(got))

    def test_a_table_not_of_the_plan_leaves_its_action_out(self):
        pid = self.plan_of_area()
        plan = CheckPlan(self.project, pid)
        plan.data['actionList'][0]['target'] = {'table': 'gone', 'version': 1}
        plan.write()
        got = plan_get(self.project, pid)
        self.assertTrue(got['actionList'][0]['isLeftOut'])
        missing = next(one for one in got['dependList'] if one['kind'] == 'table-missing')
        self.assertEqual((missing['tableId'], missing['effect'], missing['expected']['logical']), ('gone', 'action', 'new_area'))
        self.assertFalse(got['isRunnable'])
        # pointed at a table of the plan: it runs again
        target = next(one for one in got['tableList'] if one['param'] == 'target')
        got = plan_depend_rebind(self.project, pid, 'gone', target['id'])
        self.assertFalse(got['actionList'][0]['isLeftOut'])
        # a version it does not have: left out too
        plan = CheckPlan(self.project, pid)
        plan.data['actionList'][0]['target']['version'] = 7
        plan.write()
        self.assertIn('version-missing', self.kinds(plan_get(self.project, pid)))
        # a table an action reads is not removed
        self.assertIn('read by', self.refused('check/plan/table/remove', id=pid, table=target['id']))

    def test_bound_to_nothing_its_actions_read_their_own_tables_and_cannot_run(self):
        pid = self.plan_of_area()
        got = plan_param_set(self.project, pid, {'id': 'source', 'type': 'database'})
        action = got['actionList'][0]
        self.assertTrue(action['resolved'])
        self.assertFalse(action['isRunnable'])
        self.assertIn('binding-none', self.kinds(got))
        self.assertIn('bound to no database', self.refused('check/exec/create', plan=pid))
        # bound to another database: the plan's tables are what they were, held against it
        got = plan_param_set(self.project, pid, {'id': 'source', 'type': 'database', 'database': 'cloud'})
        self.assertTrue(got['isRunnable'])
        self.assertEqual(self.table_of(got, 'source', 'new_area')['state']['state'], 'as-read')

    def test_a_plan_of_the_format_before_its_tables_is_read_as_one_holding_them(self):
        plan = plan_create(self.project, param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])
        pid = plan['id']
        before = {'format': PLAN_FORMAT_BEFORE, 'name': 'Before', 'paramList': plan['paramList'], 'option': {}, 'choiceMapList': [],
                  'local': {'target': {'tableList': [{'logical': 'new_area', 'name': 'エリア', 'columnList': [{'logical': 'new_areaid', 'type': 'Uniqueidentifier'}, {'logical': 'new_name', 'type': 'String'}],
                                                      'primaryId': 'new_areaid', 'localFrom': {'database': 'cloud', 'time': '2026-11-01T00:00:00+09:00'}}]}},
                  'actionList': [{'id': 'a1', 'kind': 'row-compare', 'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_area'},
                                  'identify': {'from': 'inline', 'by': 'guid'}, 'column': {'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}}]}
        self.project.workspace.put('check-plan', pid, before, lang='json', mode='in-place')
        got = plan_get(self.project, pid)
        self.assertEqual(len(got['tableList']), 2)
        # the local copy taken as the table, the other copied from its database as read
        self.assertEqual(self.table_of(got, 'target', 'new_area')['columnCount'], 2)
        self.assertEqual(self.table_of(got, 'source', 'new_area')['from']['kind'], 'reading')
        self.assertTrue(got['actionList'][0]['isRunnable'])


class TestFile(DependCase):
    def test_a_plan_in_a_file_holds_its_tables_and_is_saved_into_it(self):
        """a plan exported (a pack of one) holds its own tables: opened as External elsewhere, it is resolved from
        them, saved into its pack (its one version), and asked for no new version"""
        import os
        import shutil
        import tempfile
        from tests.fixture import entry_read
        pid = self.plan_of_area()
        plan_save(self.project, pid)
        out = tempfile.mkdtemp(prefix='dmt-test-plan-file-')
        self.addCleanup(shutil.rmtree, out, True)
        path = os.path.join(out, 'areas.zip')
        self.call('pack/export', entryList=[{'type': 'resource', 'kind': 'check-plan', 'id': pid}], path=path)
        document = entry_read(path)[0]['itemList'][0]['data']
        self.assertEqual(sorted(table['param'] for table in document['tableList']), ['source', 'target'])
        plan_remove(self.project, pid)
        key = self.call('file/open', path=path, tool='check')['key']
        got = plan_get(self.project, key)
        self.assertTrue(got['isExternal'])
        self.assertTrue(got['isRunnable'])
        self.assertEqual(len(got['tableList']), 2)
        # a table changed in the plan: kept as not saved beside the file, saved into it
        target = self.table_of(got, 'target', 'new_area')
        plan_table_version_add(self.project, key, target['id'], note='for the file')
        self.assertIn('one version', self.refused('check/plan/save', id=key, isNewVersion=True))
        saved = plan_save(self.project, key)
        self.assertFalse(saved['version']['isDirty'])
        self.assertFalse(self.call('file/get', key=key)['isUnsaved'])
        written = entry_read(path)[0]['itemList'][0]['data']
        self.assertEqual(len(next(table for table in written['tableList'] if table['id'] == target['id'])['versionList']), 2)
        # an execution of it locks nothing of the file, and runs
        made = exec_create(self.project, key)
        self.assertEqual(CheckExec(self.project, made['id']).run()['reason'], 'completed')
        self.assertFalse(self.call('file/get', key=key)['isUnsaved'])


class TestDepend(DependCase):
    def test_a_column_gone_leaves_its_rules_out_and_is_pointed_at_another_or_dropped(self):
        pid = self.plan_of_area()
        aid = plan_get(self.project, pid)['actionList'][0]['id']
        action = plan_action_get(self.project, pid, aid)['action']
        target = self.table_of(plan_get(self.project, pid), 'target', 'new_area')['id']
        self.call('check/plan/action/set', id=pid, action=aid, data={**action, 'column': {'from': 'inline', 'columnList': [
            {'source': 'new_name', 'target': 'new_title', 'compare': 'same'}, {'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}})
        got = plan_get(self.project, pid)
        self.assertTrue(got['isRunnable'])
        missing = next(one for one in got['dependList'] if one['kind'] == 'column-missing')
        self.assertEqual((missing['param'], missing['table'], missing['column'], missing['effect'], missing['sideList']), ('target', 'new_area', 'new_title', 'rule', ['target']))
        # pointed at another column wherever the action names it: compared again
        got = plan_depend_rebind(self.project, pid, target, 'new_name', column='new_title', side='target')
        self.assertFalse([one for one in got['dependList'] if one['kind'] == 'column-missing'])
        self.assertEqual(len(got['actionList'][0]['resolved']['columnList']), 2)
        # or its rules dropped
        self.call('check/plan/action/set', id=pid, action=aid, data={**action, 'column': {'from': 'inline', 'columnList': [
            {'source': 'new_name', 'target': 'new_title', 'compare': 'same'}, {'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}})
        got = plan_depend_drop(self.project, pid, target, 'new_title', side='target')
        self.assertEqual([rule['target'] for rule in got['actionList'][0]['column']['columnList']], ['new_name'])
        # a column of a key is not dropped from here: it is changed in its form
        self.call('check/plan/action/set', id=pid, action=aid, data={**action, 'identify': {'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_name', 'target': 'new_title'}]}})
        self.assertTrue(plan_get(self.project, pid)['actionList'][0]['isLeftOut'])
        self.assertIn('the key', self.refused('check/plan/depend/drop', id=pid, table=target, column='new_title'))

    def test_a_column_changed_is_said_until_it_is_accepted(self):
        self.assertEqual(column_change_list({'name': 'A', 'type': 'String'}, {'name': 'B', 'type': 'String'}), [])
        self.assertEqual(column_change_list({'name': 'A', 'type': 'String'}, {'name': 'A', 'type': 'Lookup', 'targetList': ['account']}),
                         [{'key': 'type', 'expected': 'String', 'found': 'Lookup'}, {'key': 'targetList', 'expected': None, 'found': ['account']}])
        self.assertEqual(column_change_list({}, {'type': 'String'}), [])

    def test_what_a_migration_plan_gives_is_localized_into_the_actions(self):
        mid = self.example.plan_make()
        plan = plan_create(self.project, mig_plan=mid)
        pid = plan['id']
        before = {one['tableBySide']['source']['logical']: one['resolved']['columnList'] for one in plan['actionList']}
        got = plan_localize(self.project, pid, 'migration')
        self.assertTrue(got['localized']['actionList'])
        for one in got['actionList']:
            self.assertEqual((one['column']['from'], one['identify']['from']), ('inline', 'inline'))
            # every rule compares as it did, through mappings of the plan's own
            self.assertEqual([(rule['source'], rule['compare']) for rule in one['resolved']['columnList']], [(rule['source'], rule['compare']) for rule in before[one['tableBySide']['source']['logical']]])
        self.assertTrue(got['choiceMapList'])
        # the migration plan is used by nothing now: the parameter can go
        self.assertEqual([one['id'] for one in self.call('check/plan/param/remove', id=pid, param='migration')['paramList']], ['source', 'target'])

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
