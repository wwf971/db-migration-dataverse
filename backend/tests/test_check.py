"""The tool Migration check on the example (doc/chk_impl.md, chk_impl_action.md): a plan resolved against
the active readings of its databases, its rules taken from a migration plan or written in it, its
batches cut when a table is about to be checked, rows found by id and by key, every way a column is
judged the same, an action run alone, an execution run to its report, a run that failed going on."""
from __future__ import annotations

import copy
import os
import unittest
import uuid
from unittest import mock

import yaml

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.check import check_action
from dmt.check.check_action import RowCompare
from dmt.check.check_derive import derive_preview, exec_derive
from dmt.check.check_exec import KIND_EXEC, KIND_FROZEN, KIND_REPORT, CheckExec, exec_create, exec_list, exec_remove, key_frozen, key_report
from dmt.check.check_graph import check_graph
from dmt.check.check_plan import plan_action_add, plan_action_get, plan_action_set, plan_create, plan_freeze, plan_get, plan_param_set, plan_update
from dmt.driver.local import local_store_open
from dmt_example.migration_small import example_check_create
from dmt.schema.database_object import DatabaseObject
from dmt.schema.snapshot_format import REASON_NOT_VALID_FOR_READ
from dmt.util.fileio import hash_data

HERE = os.path.dirname(os.path.abspath(__file__))


def run_to_end(project, plan_id: str, name: str = '') -> CheckExec:
    one = CheckExec(project, exec_create(project, plan_id, name)['id'])
    result = one.run()
    assert result['reason'] == 'completed', result
    return CheckExec(project, one.id)


def reading_marked(mark: dict):
    """DatabaseObject.reading_active with columns of it changed: { (table, column): { key: value } }, as a
    real database read again says them"""
    original = DatabaseObject.reading_active

    def marked(database):
        found = copy.deepcopy(original(database))
        for table in (found.get('schema') or {}).get('tableList') or []:
            for column in table.get('columnList') or []:
                column.update(mark.get((table['logical'], column['logical'])) or {})
        return found
    return mock.patch.object(DatabaseObject, 'reading_active', marked)


def summary_of(one: CheckExec) -> dict:
    return {item['source']['table'] + ('#count' if item['kind'] == 'row-count' else ''): item['summary'] for item in one.describe(is_detailed=True)['actionList']}


class CheckCase(unittest.TestCase):
    row_count = 30

    def setUp(self):
        self.example = ExampleProject(row_count=self.row_count)
        self.project = self.example.project
        self.ctx = ApiContext(self.example.root)

    def tearDown(self):
        self.example.close()

    def call(self, api_name: str, **param):
        answer = api_call(api_name, param, self.ctx)
        self.assertEqual(answer['code'], 0, answer)
        return answer['data']

    def plan_of_pair(self, source: str, target: str, **action) -> str:
        """a plan of the two example databases with one action written whole"""
        plan = plan_create(self.project, param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])
        plan_action_add(self.project, plan['id'], {'action': {'kind': 'row-compare', 'source': {'param': 'source', 'table': source}, 'target': {'param': 'target', 'table': target}, **action}})
        return plan['id']

    def store(self, db: str):
        return local_store_open(self.project.path('local-db', db))


class TestPlan(CheckCase):
    def test_a_plan_made_from_a_migration_plan_takes_its_rules_from_the_table_maps(self):
        mid = self.example.plan_make()
        plan = plan_create(self.project, mig_plan=mid)
        self.assertEqual([(one['id'], one['type']) for one in plan['paramList']], [('source', 'database'), ('target', 'database'), ('migration', 'mig-plan')])
        # what a database parameter is reached through is said, the first connection of the database when none is named
        self.assertEqual(plan['paramList'][0]['connection'], 'legacy-local')
        self.assertEqual(plan['paramList'][0]['reading']['tableCount'], 7)
        by_table = {one['tableBySide']['source']['logical']: one for one in plan['actionList']}
        # every table an action reads is the plan's own, copied from the database as read
        self.assertEqual(sorted({(one['param'], one['from']['kind']) for one in plan['tableList']}), [('source', 'reading'), ('target', 'reading')])
        # an N:N relationship is not checked yet: the other six table maps each have their action
        self.assertEqual(sorted(by_table), ['new_area', 'new_memberbasic', 'new_property', 'new_propertymaster', 'new_unit', 'systemuser'])
        member = by_table['new_memberbasic']
        self.assertEqual(member['column'], {'from': 'table-map', 'param': 'migration', 'map': 'new_memberbasic'})
        self.assertEqual(member['tableBySide']['target']['logical'], 'new_member')
        rule = {one.get('source') or one.get('target'): one for one in member['resolved']['columnList']}
        # copied: the same value; through steps: a pipeline; skipped: not compared (the operator abandon)
        self.assertEqual(rule['new_bonusplan']['compare'], 'same')
        self.assertEqual([step['op'] for step in rule['new_phone']['stepList']], ['digits', 'check-length'])
        self.assertEqual((rule['new_webjoin']['judge'], rule['new_webjoin']['stepList']), ('ignore', [{'op': 'abandon'}]))
        # an option set column goes through the map of its table map; a lookup to a table found by key is held by name
        self.assertEqual(rule['new_contactmethod']['stepList'][0]['map'], {'1': 10, '2': 20, '3': 30})
        self.assertEqual(rule['new_desiredmasterid']['lookup'], {'by': 'name', 'isNameChecked': False})
        # the id is what a row is found by, never a column compared
        self.assertNotIn('new_memberbasicid', rule)
        self.assertEqual(by_table['new_propertymaster']['resolved']['identify'], {'by': 'key', 'columnList': [
            {'source': 'new_code', 'target': 'new_code', 'stepList': [], 'isSourceLookup': False, 'isTargetLookup': False}]})
        self.assertEqual(by_table['new_area']['resolved']['identify'], {'by': 'guid'})
        property_rule = {one.get('source') or one.get('target'): one for one in by_table['new_property']['resolved']['columnList']}
        self.assertEqual(property_rule['new_source']['stepList'], [{'op': 'const', 'value': 'Legacy'}])
        self.assertEqual(property_rule['new_thirdareaid']['lookup'], {'by': 'id', 'isNameChecked': False})
        self.assertTrue(plan['isRunnable'])

    def test_an_option_set_mapping_of_the_migration_plan_is_imported_under_an_alias(self):
        mid = self.example.plan_make()
        plan = plan_create(self.project, mig_plan=mid)
        key = self.call('check/plan/table-map/list', id=plan['id'], param='migration')['choiceMapList'][0]['key']
        out = self.call('check/plan/choice/import', id=plan['id'], param='migration', key=key, name='連絡方法の別名')
        made = out['choiceMap']
        # its own name, where it came from, the migration plan's pairs on the database parameters standing for its databases
        self.assertEqual(made['name'], '連絡方法の別名')
        # where it came from is said (the parameter, the mapping, the migration plan the parameter was bound to), never followed
        self.assertEqual(made['from'], {'param': 'migration', 'key': key, 'plan': mid})
        self.assertEqual((made['source']['param'], made['target']['param']), ('source', 'target'))
        self.assertTrue(made['optionList'])
        again = plan_get(self.project, plan['id'])
        self.assertIn(made['key'], [one['key'] for one in again['choiceMapList']])
        # the option sets of a mapping of the plan come with it, with their options
        self.assertIn(made['source']['choice'], again['choiceByParam']['source'])
        self.assertTrue(again['choiceByParam']['target'][made['target']['choice']]['optionList'])
        # imported twice: a second mapping, under a key of its own
        second = self.call('check/plan/choice/import', id=plan['id'], param='migration', key=key)['choiceMap']
        self.assertNotEqual(second['key'], made['key'])
        # a plan given no database for a side of the migration plan cannot take it
        bare = plan_create(self.project, param_list=[{'type': 'mig-plan', 'plan': mid}])
        answer = api_call('check/plan/choice/import', {'id': bare['id'], 'param': bare['paramList'][0]['id'], 'key': key}, self.ctx)
        self.assertNotEqual(answer['code'], 0)
        self.assertIn('no database parameter', answer['message'])

    def test_what_cannot_be_resolved_is_a_problem_and_what_is_not_found_is_tolerated(self):
        plan = plan_create(self.project)
        self.assertFalse(plan['isRunnable'])
        plan_param_set(self.project, plan['id'], {'type': 'database', 'database': 'legacy'})
        plan = plan_param_set(self.project, plan['id'], {'type': 'database', 'database': 'cloud'})
        self.assertEqual([one['id'] for one in plan['paramList']], ['source', 'target'])
        added = plan_action_add(self.project, plan['id'], {'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_area'}})
        aid = added['addedList'][0]
        action = dict(added['actionList'][0])
        # proposed from the names: the same name is compared, what the platform writes is not
        compare = {rule.get('source'): rule['compare'] for rule in action['column']['columnList']}
        self.assertEqual((compare['new_name'], compare['createdby']), ('same', 'ignore'))
        # what it expects of its tables is written with it: each column it names, by its name and its type
        self.assertEqual(action['expect']['source']['column']['new_name'], {'name': 'エリア名', 'type': 'String'})
        broken = {key: action[key] for key in ('kind', 'source', 'target', 'identify')}
        broken['column'] = {'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'nope', 'compare': 'same'}, {'source': 'gone', 'target': 'new_name', 'compare': 'pipeline', 'stepList': [{'op': 'upper'}]},
                                                             {'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}
        broken['filter'] = {'column': 'nowhere', 'op': 'eq', 'value': 1}
        got = plan_action_set(self.project, plan['id'], aid, broken)
        # a condition on a column that is not there cannot be judged: the action is left out, said, no error
        self.assertFalse(got['isRunnable'])
        self.assertTrue(got['isLeftOut'])
        self.assertFalse([one for one in got['problemList'] if one['level'] == 'error'])
        found = {(one['kind'], one.get('column')): one for one in got['dependList']}
        self.assertEqual(found[('column-missing', 'nowhere')]['effect'], 'action')
        self.assertEqual((found[('column-missing', 'nope')]['effect'], found[('column-missing', 'gone')]['effect']), ('rule', 'rule'))
        answer = api_call('check/exec/create', {'plan': plan['id']}, self.ctx)
        self.assertNotEqual(answer['code'], 0)
        self.assertIn('no action to run', answer['message'])
        # without it the action runs: the two rules whose columns are not there are left out, the third compared
        got = plan_action_set(self.project, plan['id'], aid, {key: value for key, value in broken.items() if key != 'filter'})
        self.assertTrue(got['isRunnable'])
        self.assertEqual([(one['source'], one['target']) for one in got['resolved']['leftOutList']], [('new_name', 'nope'), ('gone', 'new_name')])
        self.assertEqual([one['target'] for one in got['resolved']['columnList']], ['new_name'])
        made = self.call('check/exec/create', plan=plan['id'])
        frozen = CheckExec(self.project, made['id']).frozen()
        self.assertEqual([(one['source'], one['target']) for one in frozen['actionList'][0]['leftOutList']], [('new_name', 'nope'), ('gone', 'new_name')])
        # what the plan says wrongly is an error, and refused when it is written
        answer = api_call('check/plan/action/set', {'id': plan['id'], 'action': aid, 'data': {**broken, 'column': {'from': 'inline', 'columnList': [{'source': 'a', 'compare': 'roughly'}]}}}, self.ctx)
        self.assertNotEqual(answer['code'], 0)
        # a parameter something uses is not taken out
        self.assertNotEqual(api_call('check/plan/param/remove', {'id': plan['id'], 'param': 'source'}, self.ctx)['code'], 0)

    def test_a_column_a_row_never_answers_is_never_read(self):
        """a column no row answers (not valid for read; a party list): Dataverse refuses a whole $select
        naming one, so every batch of its action would fail. Never read: proposed as not compared, a rule
        comparing it compiled as not compared with a warning, a key or a match needing it an error"""
        legacy_cloud = [{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}]
        with reading_marked({('new_unit', 'new_number'): {'isValidForRead': False}, ('new_room', 'new_layout'): {'type': 'PartyList'}}):
            pid = plan_create(self.project, param_list=legacy_cloud)['id']
            added = plan_action_add(self.project, pid, {'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'table': 'new_room'}})
            aid, action = added['addedList'][0], dict(added['actionList'][0])
            proposed = {rule.get('source'): rule for rule in action['column']['columnList']}
            self.assertEqual((proposed['new_number']['compare'], proposed['new_number']['reason']), ('ignore', REASON_NOT_VALID_FOR_READ))
            self.assertEqual(proposed['new_layout']['compare'], 'ignore')
            self.assertIn('party list', proposed['new_layout']['reason'])
            # written as compared all the same: not compared and said, the plan runs (plans written before need no editing)
            written = {key: action[key] for key in ('kind', 'source', 'target', 'identify')}
            same = [{'source': 'new_number', 'target': 'new_number', 'compare': 'same'}, {'source': 'new_layout', 'target': 'new_layout', 'compare': 'same'}]
            got = plan_action_set(self.project, pid, aid, {**written, 'column': {'from': 'inline', 'columnList': same}})
            self.assertTrue(got['isRunnable'], got['problemList'])
            self.assertEqual([column['judge'] for column in got['resolved']['columnList']], ['ignore', 'ignore'])
            self.assertEqual(len([one for one in got['problemList'] if one['level'] == 'warning' and 'cannot be read' in one['message']]), 2)
            frozen = plan_freeze(self.project, pid)['actionList'][0]
            self.assertNotIn('new_number', [one['logical'] for one in frozen['readSource']])
            self.assertNotIn('new_layout', [one['logical'] for one in frozen['readTarget']])
            # a key needing it: the check cannot do without it, an error
            key = {'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_number', 'target': 'new_number'}]}
            got = plan_action_set(self.project, pid, aid, {**written, 'identify': key, 'column': {'from': 'inline', 'columnList': []}})
            self.assertFalse(got['isRunnable'])
            self.assertTrue(any(one['level'] == 'error' and 'new_number is read' in one['message'] for one in got['problemList']), got['problemList'])
        # the tables copied into a plan before the database was read with the flag: read again, the plan knows it
        # without its tables taken again (it is the platform's, not the plan's), its versions untouched
        pid = plan_create(self.project, param_list=legacy_cloud)['id']
        added = plan_action_add(self.project, pid, {'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'table': 'new_room'}})
        aid, action = added['addedList'][0], dict(added['actionList'][0])
        plan_action_set(self.project, pid, aid, {**{key: action[key] for key in ('kind', 'source', 'target', 'identify')}, 'column': {'from': 'inline', 'columnList': same[:1]}})
        self.assertEqual(plan_action_get(self.project, pid, aid)['resolved']['columnList'][0]['judge'], 'equal')
        with reading_marked({('new_unit', 'new_number'): {'isValidForRead': False}}):
            got = plan_action_get(self.project, pid, aid)
            self.assertEqual(got['resolved']['columnList'][0]['judge'], 'ignore')
            self.assertNotIn('isValidForRead', next(one for one in got['table']['source']['columnList'] if one['logical'] == 'new_number'))
            self.assertNotIn('new_number', [one['logical'] for one in plan_freeze(self.project, pid)['actionList'][0]['readSource']])
            # the records a lookup refers to held together by such a column: read of every record, an error
            match = {'source': 'new_thirdareaid', 'target': 'new_thirdareaid', 'compare': 'lookup', 'lookup': {'by': 'record', 'match': {'source': 'new_name', 'target': 'new_name'}}}
            pid_area = self.plan_of_pair('new_property', 'new_estate', column={'from': 'inline', 'columnList': [match]})
        with reading_marked({('new_area', 'new_name'): {'isValidForRead': False}}):
            got = plan_action_get(self.project, pid_area, plan_get(self.project, pid_area)['actionList'][0]['id'])
            self.assertFalse(got['isRunnable'])
            self.assertTrue(any(one['level'] == 'error' and 'hold the records together' in one['message'] for one in got['problemList']), got['problemList'])

    def test_the_active_reading_follows_the_head_a_person_chose(self):
        known = DatabaseObject(self.project, 'legacy')
        reading = known.reading_active()
        self.assertEqual(reading['meta']['tableCount'], 7)
        canvas = known.canvas_summary_list()[0]['id']
        self.assertEqual(reading['tableFrom']['new_area']['item'], f'legacy.canvas.{canvas}')
        head = reading['tableFrom']['new_area']['versionId']
        known.scan_run('scan-all')
        after = DatabaseObject(self.project, 'legacy').reading_active()['tableFrom']['new_area']['versionId']
        self.assertNotEqual(after, head)
        DatabaseObject(self.project, 'legacy').item_head_set(f'canvas.{canvas}', head)
        self.assertEqual(DatabaseObject(self.project, 'legacy').reading_active()['tableFrom']['new_area']['versionId'], head)


class TestExecution(CheckCase):
    def test_the_example_before_and_after_its_migration(self):
        from tests.test_pipeline import exec_run_to_end
        from dmt.mig.mig_plan import plan_save, plan_update
        mid = self.example.plan_make()
        made = example_check_create(self.project, mid)
        before = CheckExec(self.project, made['exec'])
        self.assertEqual(before.describe()['state'], 'complete')
        self.assertEqual(summary_of(before), {
            'new_area': '10 rows checked: 1 same, 1 different, 8 missing', 'new_memberbasic': '30 rows checked: 30 missing', 'new_property': '30 rows checked: 30 missing',
            'new_propertymaster': '20 rows checked: 10 same, 10 missing', 'new_unit': '60 rows checked: 60 missing', 'systemuser': '6 rows checked: 5 same, 1 missing',
            'new_property#count': '30 rows in the source, 0 in the target: 30 fewer in the target'})
        self.assertFalse(before.describe()['isClean'])
        plan_update(self.project, mid, {'option': {'rangeCount': 4, 'pageSize': 20}})
        plan_save(self.project, mid, is_new_version=True)
        exec_run_to_end(self.project, mid)
        after = run_to_end(self.project, made['plan'], 'after')
        # what the migration left: the area renamed in Cloud (its conflict), the member it refused (a town too long), the user Cloud lacks
        self.assertEqual(summary_of(after), {
            'new_area': '10 rows checked: 9 same, 1 different', 'new_memberbasic': '30 rows checked: 29 same, 1 missing', 'new_property': '30 rows checked: 30 same',
            'new_propertymaster': '20 rows checked: 20 same', 'new_unit': '60 rows checked: 60 same', 'systemuser': '6 rows checked: 5 same, 1 missing',
            'new_property#count': '30 rows in the source, 30 in the target'})
        got = after.describe()
        self.assertEqual(got['count'], {'read': 156, 'filtered': 0, 'filteredTarget': 0, 'checked': 156, 'same': 153, 'different': 1, 'missing': 2, 'ambiguous': 0, 'failed': 0})
        self.assertEqual((got['actionCleanCount'], got['progress']['actionTotal']), (4, 7))
        receipt = after.receipt(next(one['id'] for one in after.frozen()['actionList'] if one['source']['table']['logical'] == 'new_area'))
        self.assertEqual(receipt['columnDiffList'], [{'column': 'new_name', 'count': 1}])
        self.assertEqual(receipt['sampleList']['different'][0]['diff'], [{'column': 'new_name', 'source': '本町エリア', 'target': '本町エリア（改称）'}])
        # a complete execution is not run again: a new one checks again
        self.assertNotEqual(api_call('check/exec/run', {'id': after.id, 'isDetached': False}, self.ctx)['code'], 0)

    def exec_of_shape_before(self) -> str:
        """an execution as an earlier version of the tool left it: its item { name, note, plan: { key, name, hash },
        timeCreated }, its plan frozen as dmt.check-plan-frozen/1, whose hash is the one the item kept"""
        pid = self.plan_of_pair('new_unit', 'new_room')
        made = exec_create(self.project, pid, 'before')
        frozen = {key: value for key, value in self.project.workspace.data(key_frozen(made['id'])).items() if key not in ('time', 'hash')}
        frozen['format'] = 'dmt.check-plan-frozen/1'
        hash_before = hash_data(frozen)
        self.project.workspace.put(KIND_FROZEN, key_frozen(made['id']), {**frozen, 'time': made['timeCreated'], 'hash': hash_before}, lang='json', note='frozen')
        self.project.workspace.put(KIND_EXEC, made['id'], {'name': 'before', 'note': '', 'plan': {'key': pid, 'name': 'the plan', 'hash': hash_before}, 'timeCreated': made['timeCreated']}, note='made')
        return made['id']

    def test_an_execution_made_by_an_earlier_version_is_said_so_and_never_run(self):
        eid = self.exec_of_shape_before()
        answer = api_call('check/exec/run', {'id': eid, 'isDetached': False}, self.ctx)
        self.assertEqual(answer['code'], -3, answer)
        self.assertIn('earlier version', answer['message'])
        self.assertIn('dmt.check-plan-frozen/1', answer['message'])
        self.assertNotIn('changed since', answer['message'])
        # looked at: its name, its state from its journal, the message as a state of its own
        got = self.call('check/exec/get', id=eid)
        self.assertEqual((got['name'], got['state'], got['isEarlierVersion']), ('before', 'before', True))
        self.assertIn('earlier version', got['problem'])
        listed = next(one for one in self.call('check/exec/list')['execList'] if one['id'] == eid)
        self.assertTrue(listed['isEarlierVersion'])
        self.assertIn('earlier version', listed['problem'])
        node = next(one for one in check_graph(self.project)['nodeList'] if one['path'] == f'/check/exec/{eid}')
        self.assertEqual(node['text'], 'made by an earlier version')
        self.assertNotEqual(node['status'], 'failed')
        # its report is written without its plan, which is not said lost
        out = os.path.join(self.example.root, 'report-before.yaml')
        refused = api_call('check/exec/export', {'id': eid, 'isPlan': True, 'path': out}, self.ctx)
        self.assertIn('earlier version', refused['message'])
        self.assertNotIn('lost the plan', refused['message'])
        self.assertEqual(self.call('check/exec/export', id=eid, path=out)['state'], 'before')
        # the same said of an item of the current shape whose plan was frozen in another format
        self.project.workspace.put(KIND_EXEC, eid, {'name': 'before', 'note': '', 'from': {}, 'hash': 'whatever', 'timeCreated': got['timeCreated']}, note='made')
        self.assertIn('frozen as dmt.check-plan-frozen/1', api_call('check/exec/run', {'id': eid, 'isDetached': False}, self.ctx)['message'])

    def test_a_plan_frozen_and_changed_since_is_still_said_changed(self):
        one = CheckExec(self.project, exec_create(self.project, self.plan_of_pair('new_unit', 'new_room'))['id'])
        frozen = dict(self.project.workspace.data(key_frozen(one.id)))
        frozen['option'] = {**(frozen.get('option') or {}), 'batchSize': 7}
        self.project.workspace.put(KIND_FROZEN, key_frozen(one.id), frozen, lang='json', note='changed')
        answer = api_call('check/exec/run', {'id': one.id, 'isDetached': False}, self.ctx)
        self.assertEqual(answer['code'], -3, answer)
        self.assertIn('changed since', answer['message'])
        got = self.call('check/exec/get', id=one.id)
        self.assertIn('changed since', got['problem'])
        self.assertNotIn('isEarlierVersion', got)

    def test_batches_are_cut_when_the_table_is_about_to_be_checked(self):
        pid = self.plan_of_pair('new_unit', 'new_room')
        plan_update(self.project, pid, {'option': {'batchSize': 25, 'pageSize': 10, 'maxConcurrency': 3}})
        one = run_to_end(self.project, pid)
        receipt = one.report()['actionList'][0]
        # 60 rows in batches of 25: every batch but the last holds exactly that many, however the ids are spread
        self.assertEqual(receipt['rowCount'], 60)
        self.assertEqual([batch['rowCount'] for batch in receipt['batchList']], [25, 25, 10])
        self.assertEqual([batch['count']['read'] for batch in receipt['batchList']], [25, 25, 10])
        self.assertEqual((receipt['batchList'][0]['lo'], receipt['batchList'][-1]['hi']), (None, None))
        for left, right in zip(receipt['batchList'], receipt['batchList'][1:]):
            self.assertEqual(left['hi'], right['lo'])
        self.assertEqual(receipt['count']['missing'], 60)
        # the outcomes of one batch alone, and of one outcome
        self.assertEqual(one.outcome_list(receipt['action']['id'], batch=2)['total'], 10)
        self.assertEqual(one.outcome_list(receipt['action']['id'], outcome='missing', limit=5)['total'], 60)
        # of several outcomes at once (the filters of a dialog), with how many rows of each the scope holds
        several = one.outcome_list(receipt['action']['id'], outcome=['missing', 'different'], batch=2)
        self.assertEqual((several['total'], several['countByOutcome']), (10, {'missing': 10}))
        self.assertEqual(one.outcome_list(receipt['action']['id'], outcome=['same', 'different'])['total'], 0)
        self.assertEqual(one.outcome_list(receipt['action']['id'], outcome=[])['total'], 60, 'no outcome chosen: every row')
        self.assertEqual([row['batch'] for row in one.outcome_list(receipt['action']['id'], outcome=['missing'], limit=30, offset=20)['outcomeList']][:6], [0] * 5 + [1],
                         'an offset goes on in the order of the batches')
        # an action may say its own size
        aid = plan_get(self.project, pid)['actionList'][0]['id']
        action = plan_action_get(self.project, pid, aid)['action']
        plan_action_set(self.project, pid, aid, {**action, 'batchSize': 40})
        self.assertEqual([batch['rowCount'] for batch in run_to_end(self.project, pid).report()['actionList'][0]['batchList']], [40, 20])

    def test_a_run_that_failed_goes_on_without_doing_a_batch_twice(self):
        pid = self.plan_of_pair('new_unit', 'new_room')
        plan_update(self.project, pid, {'option': {'batchSize': 20, 'maxConcurrency': 1, 'retryMax': 1}})
        one = CheckExec(self.project, exec_create(self.project, pid)['id'])
        real = RowCompare.batch_run
        seen = []

        def flaky(kind, spec, batch, env):
            seen.append(batch['index'])
            if batch['index'] == 1 and seen.count(1) == 1:
                raise RuntimeError('the network went away')
            return real(kind, spec, batch, env)
        RowCompare.batch_run = flaky
        try:
            self.assertEqual(one.run()['reason'], 'failed')
            got = CheckExec(self.project, one.id).describe(is_detailed=True)
            self.assertEqual((got['state'], got['reason']), ('paused', 'failed'))
            self.assertEqual([batch['state'] for batch in got['actionList'][0]['batchList']], ['done', 'failed', 'pending'])
            self.assertFalse(got['hasReport'])
            self.assertEqual(CheckExec(self.project, one.id).run()['reason'], 'completed')
        finally:
            RowCompare.batch_run = real
        self.assertEqual(seen, [0, 1, 1, 2])
        got = CheckExec(self.project, one.id).describe()
        self.assertEqual((got['state'], got['count']['checked'], got['hasReport']), ('complete', 60, True))

    def test_the_report_is_an_item_under_its_execution_once_complete_and_exported(self):
        pid = self.plan_of_pair('new_area', 'new_area', column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]})
        made = exec_create(self.project, pid)
        self.assertFalse(self.project.workspace.has(key_report(made['id'])))
        live = self.call('check/exec/report', id=made['id'])
        self.assertEqual((live['isLive'], live['isComplete'], live['actionList'][0]['state']), (True, False, 'pending'))
        self.call('check/exec/run', id=made['id'], isDetached=False)
        record = self.project.workspace.record(key_report(made['id']))
        self.assertEqual((record['kind'], record['pathList']), (KIND_REPORT, [f'/check/exec/{made["id"]}/report']))
        report = self.call('check/exec/report', id=made['id'])
        self.assertEqual((report['isLive'], report['isComplete'], report['isClean'], report['format']), (False, True, False, 'dmt.check-report/2'))
        self.assertEqual(report['count']['different'], 1)
        # where its plan came from is said: the plan, its version
        self.assertEqual((report['from']['plan'], report['from']['versionNumber']), (pid, 1))
        self.assertEqual(report['paramList'][0]['reading']['tableCount'], 7)
        # what its runs did: when each started and stopped, the log, no error met
        self.assertEqual([(run['index'], run['reason']) for run in report['runList']], [(1, 'completed')])
        self.assertEqual([line['kind'] for line in report['logList']][:2], ['made', 'run-start'])
        self.assertEqual(report['logList'][-1]['kind'], 'run-end')
        self.assertEqual(report['errorList'], [])
        # written as a pack of its own (tests/test_check_report.py says the rest): for a browser, into the export folder
        from tests.fixture import entry_read
        out = self.call('check/exec/export', id=made['id'], container='yaml')
        pack, container, _name = entry_read(self.project.path('export', 'pack', out['exportId'] + '.zip'))
        self.assertEqual((pack['kind'], container, out['isComplete']), ('check-report', 'yaml', True))
        self.assertEqual(pack['itemList'][0]['data']['actionList'][0]['count'], report['actionList'][0]['count'])
        self.assertEqual(pack['itemList'][0]['data']['exec']['key'], made['id'])
        # its graph: the databases under the root of the tool, the report under its execution
        graph = check_graph(self.project)
        node = {one['path']: one for one in graph['nodeList']}
        self.assertEqual(node['/database']['parent'], '/check')
        self.assertEqual(node[f'/check/exec/{made["id"]}/report']['parent'], f'/check/exec/{made["id"]}')
        self.assertEqual(node[f'/check/exec/{made["id"]}']['status'], 'warning')
        edge = {(one['source'], one['target'], one['label']) for one in graph['edgeList']}
        self.assertIn((f'/check/plan/{pid}', '/database/legacy', 'source'), edge)
        self.assertIn((f'/check/plan/{pid}', '/connection/cloud-local', 'through'), edge)
        # an execution froze its plan into a resource of its own: no edge to the plan it came from
        self.assertFalse([one for one in edge if one[0] == f'/check/exec/{made["id"]}'])
        self.call('resource/rename', path=f'/check/exec/{made["id"]}', name='renamed')
        self.assertEqual(exec_list(self.project)[0]['name'], 'renamed')
        self.call('check/exec/remove', id=made['id'])
        self.assertEqual(exec_list(self.project), [])
        self.assertFalse(self.project.workspace.has(key_report(made['id'])))


class TestDerive(CheckCase):
    def before(self) -> CheckExec:
        """the example checked before its migration: some rows the same, some different, most missing, a
        count that differs"""
        return CheckExec(self.project, example_check_create(self.project, self.example.plan_make())['exec'])

    def test_the_rows_of_some_outcomes_are_checked_again_by_an_execution_of_their_own(self):
        parent = self.before()
        frozen = parent.frozen()
        by_table = {spec['source']['table']['logical'] + ('#count' if spec['kind'] == 'row-count' else ''): spec['id'] for spec in frozen['actionList']}
        missing_area = {row['id'] for row in parent.outcome_list(by_table['new_area'], ['different', 'missing'], limit=100)['outcomeList']}
        made = exec_derive(self.project, parent.id)
        derived = CheckExec(self.project, made['id'])
        # an execution like any other, saying where it came from
        self.assertEqual(made['derivedFrom'], {**made['derivedFrom'], 'exec': parent.id, 'execName': parent.data['name'], 'outcomeList': ['different', 'missing', 'ambiguous', 'failed'],
                                               'actionCount': 7, 'rowCount': 140, 'state': 'complete'})
        self.assertEqual((made['state'], made['name'], made['from']), ('before', f'{parent.data["name"]} (derived)', parent.data['from']))
        # the plan the parent froze, never the plan now: each action reads the set of its rows of concern,
        # gathered across the batches of the parent; the row count counts again as it is
        narrowed = derived.frozen()
        self.assertEqual(narrowed['from'], frozen['from'])
        spec_by = {spec['id']: spec for spec in narrowed['actionList']}
        self.assertEqual(set(spec_by[by_table['new_area']]['rowSet']['idList']), missing_area)
        self.assertEqual(spec_by[by_table['new_area']]['rowSet']['from'], {'kind': 'exec', 'exec': parent.id, 'execName': parent.data['name'], 'outcomeList': ['different', 'missing', 'ambiguous', 'failed'],
                                                                           'time': made['derivedFrom']['time']})
        self.assertNotIn('rowSet', spec_by[by_table['new_property#count']])
        self.assertEqual({action['id'] for action in narrowed['document']['actionList']}, set(spec_by))
        self.assertEqual(narrowed['document']['actionList'][0]['rowSet']['idList'], spec_by[narrowed['document']['actionList'][0]['id']]['rowSet']['idList'])
        # its batches are its own: cut from its sets when it runs
        plan_rows = {key: len(spec_by[aid].get('rowSet', {}).get('idList', [])) for key, aid in by_table.items()}
        self.assertEqual(plan_rows, {'new_area': 9, 'new_memberbasic': 30, 'new_property': 30, 'new_propertymaster': 10, 'new_unit': 60, 'systemuser': 1, 'new_property#count': 0})
        derived.run()
        self.assertEqual(summary_of(CheckExec(self.project, derived.id)), {
            'new_area': '9 rows checked: 1 different, 8 missing', 'new_memberbasic': '30 rows checked: 30 missing', 'new_property': '30 rows checked: 30 missing',
            'new_propertymaster': '10 rows checked: 10 missing', 'new_unit': '60 rows checked: 60 missing', 'systemuser': '1 rows checked: 1 missing',
            'new_property#count': '30 rows in the source, 0 in the target: 30 fewer in the target'})
        report = CheckExec(self.project, derived.id).report()
        self.assertEqual(report['exec']['derivedFrom']['exec'], parent.id)
        # following nothing of the parent: removed, the derived one still is, and is derived from in its turn
        exec_remove(self.project, parent.id)
        again = exec_derive(self.project, derived.id, outcome_list=['different'])
        self.assertEqual((again['name'], again['derivedFrom']['rowCount'], again['derivedFrom']['actionCount']), (f'{parent.data["name"]} (derived) 2', 1, 2))
        self.assertEqual(CheckExec(self.project, again['id']).run()['reason'], 'completed')
        self.assertNotIn(parent.id, [node.get('derivedFrom', {}).get('exec') for node in check_graph(self.project)['nodeList'] if node['path'] == f'/check/exec/{again["id"]}'])

    def test_the_rows_and_the_actions_are_chosen(self):
        parent = self.before()
        # the same rows may be checked again too: not only those that were a problem
        preview = derive_preview(self.project, parent.id, ['same'])
        by_table = {item['source']['table'] + ('#count' if item['kind'] == 'row-count' else ''): item for item in preview['actionList']}
        self.assertEqual({key: item['rowCount'] for key, item in by_table.items() if item['isIncluded']}, {'new_area': 1, 'new_propertymaster': 10, 'systemuser': 5, 'new_property#count': 0})
        self.assertEqual(by_table['new_unit']['why'], 'none of the rows it checked is same')
        self.assertEqual(by_table['new_area']['countByOutcome'], {'same': 1, 'different': 1, 'missing': 8})
        # the actions chosen alone; the others left out of its plan, each said why
        made = exec_derive(self.project, parent.id, ['missing'], [by_table['new_area']['id']], name='The areas again')
        self.assertEqual((made['name'], made['derivedFrom']['actionCount'], made['derivedFrom']['rowCount']), ('The areas again', 1, 8))
        left = [one for one in made['leftOutList'] if one.get('isDerivedOut')]
        self.assertEqual(len(left), 6)
        self.assertEqual(next(one['why'] for one in left if one['action'] == by_table['systemuser']['id']), 'not chosen to check again the missing rows of Example check execution')
        # what cannot be checked again is refused when chosen
        answer = api_call('check/exec/derive', {'id': parent.id, 'outcomeList': ['different'], 'actionList': [by_table['new_unit']['id']]}, self.ctx)
        self.assertIn('nothing to check again', answer['message'])
        self.assertNotEqual(api_call('check/exec/derive', {'id': parent.id, 'outcomeList': ['wrong']}, self.ctx)['code'], 0)
        self.assertNotEqual(api_call('check/exec/derive', {'id': parent.id, 'outcomeList': []}, self.ctx)['code'], 0)

    def test_an_execution_holding_no_plan_as_frozen_cannot_be_derived_from(self):
        parent = self.before()
        # one that checked nothing yet has nothing to check again
        fresh = exec_create(self.project, parent.data['from']['plan'])
        self.assertIn('nothing to check again', api_call('check/exec/derive', {'id': fresh['id']}, self.ctx)['message'])
        self.assertEqual({item['why'] for item in self.call('check/exec/derive', id=fresh['id'], isPreview=True)['actionList']}, {'it checked nothing yet', 'it counted nothing yet'})
        # one that lost the plan it froze holds nothing to derive from
        self.project.workspace.remove(key_frozen(parent.id))
        answer = api_call('check/exec/derive', {'id': parent.id}, self.ctx)
        self.assertNotEqual(answer['code'], 0)
        self.assertIn('holds no plan as frozen', answer['message'])


class TestRule(CheckCase):
    def test_a_filter_says_which_rows_of_the_source_are_checked(self):
        pid = self.plan_of_pair('new_unit', 'new_room', filter={'op': 'and', 'itemList': [
            {'column': 'new_layout', 'op': 'in', 'value': [1, 2]}, {'op': 'not', 'itemList': [{'column': 'new_number', 'op': 'starts-with', 'value': '1'}]}]})
        expected = sum(1 for row in self.store('legacy').row_all('new_unit') if row['new_layout'] in (1, 2) and not str(row['new_number']).startswith('1'))
        receipt = run_to_end(self.project, pid).report()['actionList'][0]
        self.assertTrue(0 < expected < 60)
        self.assertEqual((receipt['count']['read'], receipt['count']['checked'], receipt['count']['filtered']), (60, expected, 60 - expected))
        self.assertEqual(receipt['filterText'], 'new_layout is one of 1, 2 and not (new_number starts with "1")')

    def test_a_set_of_rows_says_which_rows_of_the_source_are_read(self):
        """the rows of a set given by their ids, read by their ids in batches of the set, a condition still
        keeping or leaving out each; a row the source has no more is not judged, and said why"""
        unit_list = self.store('legacy').row_all('new_unit')
        chosen = [row['new_unitid'] for row in unit_list[:5]]
        gone = '00000000-0000-0000-0000-0000000000aa'
        layout_one = sum(1 for row in unit_list[:5] if row['new_layout'] == 1)
        pid = self.plan_of_pair('new_unit', 'new_room', rowSet={'idList': [' {' + chosen[0].upper() + '} ', *chosen, gone]}, batchSize=2)
        aid = plan_get(self.project, pid)['actionList'][0]['id']
        action = plan_action_get(self.project, pid, aid)['action']
        # written each once, lowercased, in the order the database keeps ids
        self.assertEqual(len(action['rowSet']['idList']), 6)
        self.assertEqual(plan_action_get(self.project, pid, aid)['resolved']['rowSetText'], 'a set of 6 rows')
        receipt = run_to_end(self.project, pid).report()['actionList'][0]
        # cut by the set, two ids a batch: nothing of the rest of the table is read
        self.assertEqual(([batch['rowCount'] for batch in receipt['batchList']], receipt['batchList'][0].get('isSet')), ([2, 2, 2], True))
        self.assertEqual((receipt['rowCount'], receipt['count']['read'], receipt['count']['checked']), (6, 6, 6))
        self.assertEqual((receipt['count']['missing'], receipt['count']['failed']), (5, 1))
        self.assertEqual(receipt['sampleList']['failed'][0], {'id': gone, 'outcome': 'failed', 'reason': check_action.REASON_ROW_GONE, 'cause': 'row-gone', 'batch': receipt['sampleList']['failed'][0]['batch']})
        self.assertEqual(receipt['rowSet'], {'count': 6})
        # a condition keeps or leaves out the rows of the set as those of a table
        plan_action_set(self.project, pid, aid, {**action, 'filter': {'column': 'new_layout', 'op': 'eq', 'value': 1}})
        count = run_to_end(self.project, pid).report()['actionList'][0]['count']
        self.assertEqual((count['read'], count['filtered'], count['checked']), (6, 5 - layout_one, 1 + layout_one))
        # tried: its first rows alone
        self.assertEqual(self.call('check/plan/action/run', id=pid, action=aid, rowMax=3)['receipt']['count']['read'], 3)
        # what a set may be: ids of rows, one at least, of a row comparison
        for wrong, said in (({'idList': ['not an id']}, 'not the id of a row'), ({'idList': []}, 'at least one row'), ({'idList': chosen, 'from': {'kind': 'file'}}, 'where a set of rows came from')):
            answer = api_call('check/plan/action/set', {'id': pid, 'action': aid, 'data': {**action, 'rowSet': wrong}}, self.ctx)
            self.assertNotEqual(answer['code'], 0)
            self.assertIn(said, answer['message'])
        answer = api_call('check/plan/action/set', {'id': pid, 'action': aid, 'data': {**{key: action[key] for key in ('source', 'target')}, 'kind': 'row-count', 'rowSet': {'idList': chosen}}}, self.ctx)
        self.assertIn('a set of rows is of a row comparison', answer['message'])

    def test_a_filter_of_the_target_leaves_out_the_rows_found_it_does_not_keep(self):
        # the one area renamed in Cloud is kept; the other area found is not checked; the areas Cloud lacks are still missing
        pid = self.plan_of_pair('new_area', 'new_area', column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]},
                                targetFilter={'column': 'new_name', 'op': 'contains', 'value': '改称'})
        receipt = run_to_end(self.project, pid).report()['actionList'][0]
        self.assertEqual({key: receipt['count'][key] for key in ('read', 'filtered', 'filteredTarget', 'checked', 'same', 'different', 'missing')},
                         {'read': 10, 'filtered': 0, 'filteredTarget': 1, 'checked': 9, 'same': 0, 'different': 1, 'missing': 8})
        self.assertEqual(receipt['targetFilterText'], 'new_name contains "改称"')
        # both sides at once: the source rows of one name, then the target's conditions on what they find
        pid_both = self.plan_of_pair('new_area', 'new_area', filter={'column': 'new_name', 'op': 'eq', 'value': '本町エリア'},
                                     targetFilter={'op': 'not', 'itemList': [{'column': 'new_name', 'op': 'contains', 'value': '改称'}]})
        count = run_to_end(self.project, pid_both).report()['actionList'][0]['count']
        self.assertEqual((count['filtered'], count['filteredTarget'], count['checked']), (9, 1, 0))

    def test_rows_found_by_a_key_are_missing_or_ambiguous_when_it_is_not_one_row(self):
        cloud = self.store('cloud')
        twice = cloud.row_all('new_propertymaster')[0]
        cloud.bulk_insert('new_propertymaster', [{'new_propertymasterid': str(uuid.uuid4()), 'new_code': twice['new_code'].lower(), 'new_name': 'the same code again'}])
        legacy = self.store('legacy')
        nameless = legacy.row_all('new_propertymaster')[1]
        legacy.bulk_insert('new_propertymaster', [{**nameless, 'new_code': ''}])
        pid = self.plan_of_pair('new_propertymaster', 'new_propertymaster', identify={'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_code', 'target': 'new_code'}]},
                                column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]})
        done = run_to_end(self.project, pid)
        receipt = done.report()['actionList'][0]
        count = receipt['count']
        self.assertEqual((count['ambiguous'], count['failed']), (1, 1))
        self.assertEqual(count['same'] + count['missing'], 18)
        ambiguous = receipt['sampleList']['ambiguous'][0]
        self.assertEqual((ambiguous['key'], ambiguous['targetCount'], len(ambiguous['targetIdList'])), (twice['new_code'].lower(), 2, 2))
        self.assertIn('its key is empty: new_code', receipt['sampleList']['failed'][0]['reason'])
        self.assertEqual({key: receipt['sampleList']['failed'][0].get(key) for key in ('cause', 'columnList')}, {'cause': 'key-empty', 'columnList': ['new_code']})
        self.assertEqual(receipt['keyIndex']['duplicateCount'], 1)
        # what it was looked for with, as the source holds it; each row it found judged against it, as if it were its row
        self.assertEqual(ambiguous['keyValue']['new_code'].lower(), twice['new_code'].lower())
        by_id = {one['targetId']: one for one in ambiguous['candidateList']}
        self.assertEqual(sorted(by_id), sorted(ambiguous['targetIdList']))
        again = next(one for tid, one in by_id.items() if tid != twice['new_propertymasterid'].lower())
        self.assertEqual((again['outcome'], [one['column'] for one in again['diff']], again['diff'][0]['target']), ('different', ['new_name'], 'the same code again'))
        self.assertEqual(count['different'] + count['ambiguous'] + count['failed'] + count['same'] + count['missing'], count['checked'])
        # side by side: the row of the source, the rows it found under it at the right, the column they differ in
        sides = done.outcome_list(receipt['action']['id'], ['ambiguous', 'failed'], is_side_by_side=True)['sideBySide']
        self.assertEqual((sides['by'], [(one['source'], one['target']) for one in sides['keyList']]), ('key', [('new_code', 'new_code')]))
        self.assertEqual([(one['source'], one['count']) for one in sides['columnList']], [('new_name', 1)])
        group_by = {one['outcome']: one for one in sides['groupList']}
        found = group_by['ambiguous']
        self.assertEqual((found['targetCount'], len(found['targetList']), found['source']['keyBy']['k0']['state']), (2, 2, 'value'))
        cid = sides['columnList'][0]['id']
        self.assertEqual(sorted(target['cellBy'][cid]['state'] for target in found['targetList']), sorted(['differ', 'same' if by_id[twice['new_propertymasterid'].lower()]['outcome'] == 'same' else 'differ']))
        self.assertEqual((group_by['failed']['cause'], group_by['failed']['source']['keyBy']['k0']['state'], group_by['failed']['targetList']), ('key-empty', 'empty', []))

    def test_rows_found_by_an_expression_are_one_row_or_said_why(self):
        """how a row is found is a query answering one row of the target: pairs of columns joined by and,
        or, not; none is missing, several ambiguous, a row whose values are all empty not judged"""
        cloud = self.store('cloud')
        twice = cloud.row_all('new_propertymaster')[0]
        again_id = str(uuid.uuid4())
        cloud.bulk_insert('new_propertymaster', [{'new_propertymasterid': again_id, 'new_code': twice['new_code'].lower(), 'new_name': 'the same code again'}])
        legacy = self.store('legacy')
        nameless = next(row for row in legacy.row_all('new_propertymaster') if row['new_code'] != twice['new_code'])
        legacy.bulk_insert('new_propertymaster', [{**nameless, 'new_code': '', 'new_name': ''}])
        in_cloud = {(row['new_code'].lower(), row['new_name']) for row in cloud.row_all('new_propertymaster')}
        found_count = sum(1 for row in legacy.row_all('new_propertymaster') if (str(row['new_code']).lower(), row['new_name']) in in_cloud)
        code, name = {'source': 'new_code', 'target': 'new_code'}, {'source': 'new_name', 'target': 'new_name'}
        pid = self.plan_of_pair('new_propertymaster', 'new_propertymaster', identify={'from': 'inline', 'by': 'expression', 'expression': {'op': 'and', 'itemList': [code, name]}},
                                column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]})
        aid = plan_get(self.project, pid)['actionList'][0]['id']
        got = plan_action_get(self.project, pid, aid)
        self.assertEqual((got['resolved']['identify']['by'], [one['target'] for one in got['resolved']['identify']['columnList']]), ('expression', ['new_code', 'new_name']))
        # the code and the name together tell apart the two rows of one code
        receipt = run_to_end(self.project, pid).report()['actionList'][0]
        count = receipt['count']
        self.assertEqual((count['ambiguous'], count['failed'], count['same'], count['missing']), (0, 1, found_count, 20 - 1 - found_count))
        self.assertEqual({key: receipt['sampleList']['failed'][0].get(key) for key in ('cause', 'columnList')}, {'cause': 'key-empty', 'columnList': ['new_code', 'new_name']})
        self.assertEqual(receipt['keyIndex'], {'rowCount': 11, 'emptyCount': 0, 'duplicateCount': 0})
        # the code or the name: the two rows of the code
        action = got['action']
        plan_action_set(self.project, pid, aid, {**action, 'identify': {'from': 'inline', 'by': 'expression', 'expression': {'op': 'or', 'itemList': [code, name]}}})
        receipt = run_to_end(self.project, pid).report()['actionList'][0]
        ambiguous = receipt['sampleList']['ambiguous'][0]
        self.assertEqual((receipt['count']['ambiguous'], ambiguous['targetCount'], sorted(ambiguous['targetIdList'])), (1, 2, sorted([twice['new_propertymasterid'].lower(), again_id.lower()])))
        # the code and not the name: the other row of the code alone, compared and different; no other row of a code found
        plan_action_set(self.project, pid, aid, {**action, 'identify': {'from': 'inline', 'by': 'expression', 'expression': {'op': 'and', 'itemList': [code, {'op': 'not', 'itemList': [name]}]}}})
        receipt = run_to_end(self.project, pid).report()['actionList'][0]
        self.assertEqual({key: receipt['count'][key] for key in ('same', 'different', 'missing', 'ambiguous', 'failed')}, {'same': 0, 'different': 1, 'missing': 18, 'ambiguous': 0, 'failed': 1})
        self.assertEqual(receipt['sampleList']['different'][0]['targetId'], again_id.lower())
        # tried on its first rows: the index of the target read all the same
        self.assertEqual(self.call('check/plan/action/run', id=pid, action=aid, rowMax=3)['receipt']['count']['read'], 3)
        # a column it names that the table does not have leaves the action out
        plan_action_set(self.project, pid, aid, {**action, 'identify': {'from': 'inline', 'by': 'expression', 'expression': {'op': 'or', 'itemList': [code, {'source': 'new_name', 'target': 'new_nothing'}]}}})
        plan = plan_get(self.project, pid)
        self.assertTrue(plan['actionList'][0]['isLeftOut'])
        self.assertIn(('column-missing', 'new_nothing', 'action'), [(one['kind'], one.get('column'), one.get('effect')) for one in plan['dependList']])

    def test_every_way_a_column_is_judged_the_same(self):
        legacy, cloud = self.store('legacy'), self.store('cloud')
        unit = legacy.row_all('new_unit')[0]
        prop = next(row for row in legacy.row_all('new_property') if row['new_propertyid'] == unit['new_propertyid'])
        renamed = next(row for row in legacy.row_all('new_area') if row['new_name'] == '本町エリア')  # the area Cloud holds under another name
        member = legacy.row_all('new_memberbasic')[0]
        legacy.bulk_insert('new_unit', [{**unit, 'new_number': 'Ａ－１０１'}])
        legacy.bulk_insert('new_memberbasic', [{**member, 'new_contactmethod': 2}])
        cloud.bulk_insert('new_estate', [{'new_estateid': prop['new_propertyid'], 'new_name': prop['new_name'], 'new_thirdareaid': renamed['new_areaid']}])
        cloud.bulk_insert('new_room', [{'new_roomid': unit['new_unitid'], 'new_number': 'A-101', 'new_layout': unit['new_layout'], 'new_estateid': prop['new_propertyid']}])
        # the option sets of the contact method have the same labels and other values: 2 メール in Legacy is 20 メール in Cloud
        cloud.bulk_insert('new_member', [{'new_memberid': member['new_memberbasicid'], 'new_preferredcontact': 20}])
        legacy.bulk_insert('new_property', [{**prop, 'new_thirdareaid': renamed['new_areaid']}])

        def judge_of(pid):
            """the outcome of the one row a plan checks, under the rules given"""
            aid = plan_get(self.project, pid)['actionList'][0]['id']
            base = plan_action_get(self.project, pid, aid)['action']

            def outcome_of(rule_list):
                plan_action_set(self.project, pid, aid, {**base, 'column': {'from': 'inline', 'columnList': rule_list}})
                answer = self.call('check/plan/action/run', id=pid, action=aid)
                receipt = answer['receipt']
                self.assertEqual(receipt['count']['checked'], 1, answer)
                row = (receipt['sampleList']['different'] + receipt['sampleList']['failed'] or [{'outcome': 'same'}])[0]
                outcome_of.row = row
                return row['outcome'], row.get('diff') or row.get('reason')
            return outcome_of

        pid = self.plan_of_pair('new_unit', 'new_room', filter={'column': 'new_unitid', 'op': 'eq', 'value': unit['new_unitid']})
        outcome_of = judge_of(pid)

        number = {'source': 'new_number', 'target': 'new_number'}
        self.assertEqual(outcome_of([{**number, 'compare': 'same'}]), ('different', [{'column': 'new_number', 'source': 'Ａ－１０１', 'target': 'A-101'}]))
        self.assertEqual(outcome_of([{**number, 'compare': 'pipeline', 'stepList': [{'op': 'half-width'}]}])[0], 'same')
        # steps on the target too: both sides brought to one form
        self.assertEqual(outcome_of([{**number, 'compare': 'pipeline', 'stepList': [{'op': 'nfkc'}, {'op': 'lower'}], 'targetStepList': [{'op': 'lower'}]}])[0], 'same')
        self.assertEqual(outcome_of([{**number, 'compare': 'pipeline', 'stepList': [{'op': 'half-width'}, {'op': 'upper'}, {'op': 'replace', 'pattern': 'A', 'with': 'B'}]}]),
                         ('different', [{'column': 'new_number', 'source': 'Ａ－１０１', 'target': 'A-101', 'expected': 'B-101'}]))
        # not compared, and a step refusing the value
        self.assertEqual(outcome_of([{**number, 'compare': 'ignore', 'reason': 'not of concern'}])[0], 'same')
        self.assertEqual(outcome_of([{**number, 'compare': 'pipeline', 'stepList': [{'op': 'trim'}, {'op': 'check-length', 'max': 3, 'name': '桁数'}]}]),
                         ('failed', 'new_number: 桁数: 5 characters, more than 3'))
        # what it was written with: the column, the value the step was given, the step
        row = outcome_of.row
        self.assertEqual({key: row.get(key) for key in ('cause', 'column', 'side', 'value', 'step')},
                         {'cause': 'step-refused', 'column': 'new_number', 'side': 'source', 'value': 'Ａ－１０１', 'step': {'index': 1, 'op': 'check-length', 'name': '桁数'}})
        self.assertEqual(outcome_of([{**number, 'compare': 'pipeline', 'targetStepList': [{'op': 'check-length', 'max': 2}]}])[0], 'failed')
        self.assertEqual((outcome_of.row['side'], outcome_of.row['column'], outcome_of.row['value']), ('target', 'new_number', 'A-101'))
        # an option set: by its value, by its label, through a map of its own
        pid_member = self.plan_of_pair('new_memberbasic', 'new_member', filter={'column': 'new_memberbasicid', 'op': 'eq', 'value': member['new_memberbasicid']})
        choice_of = judge_of(pid_member)
        contact = {'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice'}
        self.assertEqual(choice_of([{**contact, 'choice': {'by': 'value'}}]), ('different', [{'column': 'new_preferredcontact', 'source': 2, 'target': 20}]))
        self.assertEqual(choice_of([{**contact, 'choice': {'by': 'label'}}])[0], 'same')
        own = {'from': 'inline', 'optionList': [{'source': 2, 'target': 20}], 'onMissing': 'fail'}
        self.assertEqual(choice_of([{**contact, 'choice': {'by': 'map', 'map': own}}])[0], 'same')
        self.assertEqual(choice_of([{**contact, 'choice': {'by': 'map', 'map': {**own, 'optionList': [{'source': 2, 'target': 30}]}}}]),
                         ('different', [{'column': 'new_preferredcontact', 'source': 2, 'target': 20, 'expected': 30}]))
        self.assertEqual(choice_of([{**contact, 'choice': {'by': 'map', 'map': {**own, 'optionList': [{'source': 1, 'target': 10}]}}}])[0], 'failed')
        self.assertEqual({key: choice_of.row.get(key) for key in ('cause', 'column', 'value')}, {'cause': 'step-refused', 'column': 'new_contactmethod', 'value': 2})
        # a map of the plan's own, between option sets of its two database parameters
        proposed = self.call('check/plan/choice/propose', id=pid_member, source={'param': 'source', 'choice': 'new_contactmethod'}, target={'param': 'target', 'choice': 'new_preferredcontact'})
        self.assertEqual(proposed['optionList'], [{'source': 1, 'target': 10}, {'source': 2, 'target': 20}, {'source': 3, 'target': 30}])  # paired by label: the values differ
        key = self.call('check/plan/choice/set', id=pid_member, map=proposed)['choiceMap']['key']
        # a part of the plan's document, in the shape every plan keeps its option set mappings in
        self.assertIn(key, [one['key'] for one in plan_get(self.project, pid_member)['choiceMapList']])
        self.assertEqual(choice_of([{**contact, 'choice': {'by': 'map', 'map': {'from': 'plan', 'key': key}}}])[0], 'same')
        self.assertNotEqual(api_call('check/plan/choice/remove', {'id': pid_member, 'key': key}, self.ctx)['code'], 0)
        # a lookup: the same record by its id, then its name too (the area is renamed in Cloud), or its name alone
        estate = {'source': 'new_propertyid', 'target': 'new_estateid', 'compare': 'lookup'}
        self.assertEqual(outcome_of([{**estate, 'lookup': {'by': 'id'}}])[0], 'same')
        self.assertEqual(outcome_of([{**estate, 'lookup': {'by': 'id', 'isNameChecked': True}}])[0], 'same')
        pid_area = self.plan_of_pair('new_property', 'new_estate', filter={'column': 'new_propertyid', 'op': 'eq', 'value': prop['new_propertyid']},
                                     column={'from': 'inline', 'columnList': [{'source': 'new_thirdareaid', 'target': 'new_thirdareaid', 'compare': 'lookup', 'lookup': {'by': 'id', 'isNameChecked': True}}]})
        aid_area = plan_get(self.project, pid_area)['actionList'][0]['id']
        receipt = self.call('check/plan/action/run', id=pid_area, action=aid_area)['receipt']
        self.assertEqual(receipt['sampleList']['different'][0]['diff'], [{'column': 'new_thirdareaid', 'part': 'name', 'source': '本町エリア', 'target': '本町エリア（改称）'}])
        # a lookup held together by the records it refers to: a pair of their columns, or AND / OR / NOT of several
        area = {'source': 'new_thirdareaid', 'target': 'new_thirdareaid', 'compare': 'lookup'}
        record_of = judge_of(pid_area)
        name_pair, id_pair = {'source': 'new_name', 'target': 'new_name'}, {'source': 'new_areaid', 'target': 'new_areaid'}
        outcome, diff = record_of([{**area, 'lookup': {'by': 'record', 'match': name_pair}}])
        self.assertEqual(outcome, 'different')
        self.assertEqual({key: diff[0][key] for key in ('column', 'part', 'expected', 'actual')},
                         {'column': 'new_thirdareaid', 'part': 'record', 'expected': 'new_name: 本町エリア', 'actual': 'new_name: 本町エリア（改称）'})
        self.assertEqual(record_of([{**area, 'lookup': {'by': 'record', 'match': id_pair}}])[0], 'same')
        self.assertEqual(record_of([{**area, 'lookup': {'by': 'record', 'match': {'op': 'or', 'itemList': [name_pair, id_pair]}}}])[0], 'same')
        self.assertEqual(record_of([{**area, 'lookup': {'by': 'record', 'match': {'op': 'and', 'itemList': [name_pair, id_pair]}}}])[0], 'different')
        self.assertEqual(record_of([{**area, 'lookup': {'by': 'record', 'match': {'op': 'not', 'itemList': [name_pair]}}}])[0], 'same')
        # the records looked for in a table the lookup does not refer to: not there, the row cannot be judged
        outcome, reason = record_of([{**area, 'lookup': {'by': 'record', 'table': {'target': 'new_estate'}, 'match': name_pair}}])
        self.assertEqual(outcome, 'failed')
        self.assertIn('is not in new_estate', reason)
        self.assertEqual({key: record_of.row.get(key) for key in ('cause', 'column', 'side', 'table')},
                         {'cause': 'record-not-found', 'column': 'new_thirdareaid', 'side': 'target', 'table': 'new_estate'})
        self.assertTrue(record_of.row['record'])
        # a column the record's table lacks is not found as expected: the rule is left out, said, the action runs
        plan_action_set(self.project, pid_area, aid_area, {**plan_action_get(self.project, pid_area, aid_area)['action'],
                                                           'column': {'from': 'inline', 'columnList': [{**area, 'lookup': {'by': 'record', 'match': {'source': 'new_name', 'target': 'new_nothing'}}}]}})
        got = plan_action_get(self.project, pid_area, aid_area)
        self.assertTrue(got['isRunnable'])
        self.assertEqual([one['source'] for one in got['resolved']['leftOutList']], ['new_thirdareaid'])
        missing = next(one for one in got['dependList'] if one['kind'] == 'column-missing')
        self.assertEqual((missing['table'], missing['column'], missing['isReferred'], missing['effect']), ('new_area', 'new_nothing', True, 'rule'))
        # the table a lookup refers to, with its columns, for the form choosing them
        self.assertEqual(self.call('check/plan/table/get', id=pid_area, param='target', table='new_area')['table']['primaryName'], 'new_name')

    def test_an_action_is_a_function_of_what_it_is_given(self):
        spec = {'paramList': [{'id': 'a', 'type': 'database', 'database': 'legacy'}, {'id': 'b', 'type': 'database', 'database': 'cloud'}],
                'action': {'kind': 'row-compare', 'source': {'param': 'a', 'table': 'new_area'}, 'target': {'param': 'b', 'table': 'new_area'},
                           'column': {'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}}}
        first = self.call('check/action/run', spec=spec)['receipt']
        self.assertEqual((first['format'], first['state'], first['isClean']), ('dmt.check-receipt/1', 'done', False))
        self.assertEqual({key: first['count'][key] for key in ('checked', 'same', 'different', 'missing')}, {'checked': 10, 'same': 1, 'different': 1, 'missing': 8})
        again = self.call('check/action/run', spec=spec)['receipt']
        self.assertEqual(again['count'], first['count'])
        # nothing is kept of it
        self.assertEqual(self.call('check/plan/list')['planList'], [])
        self.assertEqual(self.call('check/exec/list')['execList'], [])
        # the first rows alone
        self.assertEqual(self.call('check/action/run', spec=spec, rowMax=4)['receipt']['count']['read'], 4)
        # the two tables counted
        count = self.call('check/action/run', spec={**spec, 'action': {'kind': 'row-count', 'source': {'param': 'a', 'table': 'new_area'}, 'target': {'param': 'b', 'table': 'new_area'},
                                                                        'targetFilter': {'column': 'new_name', 'op': 'contains', 'value': '改称'}}})['receipt']
        self.assertEqual((count['count']['sourceCount'], count['count']['targetRead'], count['count']['targetCount'], count['isClean']), (10, 2, 1, False))


class TestWebApi(unittest.TestCase):
    def test_the_name_of_what_a_lookup_refers_to_is_read_through_the_web_api(self):
        from dmt.driver.webapi import WebApiDriver
        from dmt.local.mock_webapi import MockServer
        example = ExampleProject(row_count=10)
        server = MockServer(local_store_open(example.project.path('local-db', 'legacy'))).start()
        try:
            driver = WebApiDriver({'id': 'mock', 'url': server.url, 'auth': {'kind': 'none'}, 'option': {}}, lambda key: None)
            table = next(one for one in DatabaseObject(example.project, 'legacy').reading_active()['schema']['tableList'] if one['logical'] == 'new_property')
            page = driver.row_page(table, [{'logical': 'new_thirdareaid', 'isLookup': True, 'isNameWanted': True}, {'logical': 'new_name'}], None, 3)
            self.assertEqual(len(page), 3)
            for row in page:
                self.assertTrue(row['new_thirdareaid@name'].endswith('エリア'), row)
            self.assertNotIn('new_thirdareaid@name', driver.row_page(table, [{'logical': 'new_thirdareaid', 'isLookup': True}], None, 1)[0])
        finally:
            server.stop()
            example.close()

    def test_a_column_not_valid_for_read_is_said_so_by_the_scan(self):
        """the scan keeps IsValidForRead (only when false), and Dataverse refuses a $select naming such a column"""
        from dmt.driver.base import DriverError
        from dmt.driver.webapi import WebApiDriver
        from dmt.local.mock_webapi import MockServer
        example = ExampleProject(row_count=10)
        store = local_store_open(example.project.path('local-db', 'legacy'))
        store.index.column('new_property', 'new_name')['isValidForRead'] = False
        server = MockServer(store).start()
        try:
            driver = WebApiDriver({'id': 'mock', 'url': server.url, 'auth': {'kind': 'none'}, 'option': {}}, lambda key: None)
            table = next(one for one in driver.schema_read(['new_property'])['tableList'] if one['logical'] == 'new_property')
            column_by = {column['logical']: column for column in table['columnList']}
            self.assertIs(column_by['new_name']['isValidForRead'], False)
            self.assertNotIn('isValidForRead', column_by['new_thirdareaid'])
            with self.assertRaisesRegex(DriverError, "Could not find a property named 'new_name'"):
                driver.row_page(table, [{'logical': 'new_name'}], None, 1)
            # not asked for, it is not in the answer: the rest of the row is read
            self.assertEqual(len(driver.row_page(table, [{'logical': 'new_thirdareaid', 'isLookup': True}], None, 2)), 2)
        finally:
            server.stop()
            example.close()


class TestKind(CheckCase):
    def test_what_the_tool_writes_fits_the_kinds_its_package_declares(self):
        """the shape of a check plan, of an action, of a report, of an option set map, as type.yaml of
        the package says it (react-doc reads an item against its kind)"""
        with open(os.path.join(HERE, '..', '..', 'react-doc-package', 'db-migration-tool', 'type.yaml'), 'r', encoding='utf-8') as f:
            kind_by = {one['id']: one for one in yaml.safe_load(f)['typeList'][0]['kindList']}
        made = example_check_create(self.project, self.example.plan_make())
        workspace = self.project.workspace
        seen = set()
        for record in workspace.records():
            schema = ((kind_by.get(record['kind']) or {}).get('content') or {}).get('schema')
            if not record['kind'].startswith('check-'):
                continue
            self.assertIn(record['kind'], kind_by)
            prefix = kind_by[record['kind']].get('pathPrefix')
            if prefix:
                self.assertTrue(any(path.startswith(prefix) for path in record['pathList']), record)
            if schema:
                self.assertEqual(schema_problem_list(workspace.data(record['key']), schema, schema), [], record['key'])
                seen.add(record['kind'])
        self.assertEqual(seen, {'check-plan', 'check-report'})
        self.assertEqual(workspace.record(made['exec'])['partition'], 'real')


def schema_problem_list(data, schema: dict, root: dict, where: str = '') -> list:
    """a value against the subset of JSON Schema a kind is written in (react-doc main/doc_page_impl_type.md#the-content-of-a-kind)"""
    import re
    if '$ref' in schema:
        return schema_problem_list(data, root['$defs'][schema['$ref'].rsplit('/', 1)[1]], root, where)
    out = []
    kind = schema.get('type')
    is_type = {'object': isinstance(data, dict), 'array': isinstance(data, list), 'string': isinstance(data, str), 'boolean': isinstance(data, bool),
               'integer': isinstance(data, int) and not isinstance(data, bool), 'number': isinstance(data, (int, float)) and not isinstance(data, bool), 'null': data is None}
    if kind and not any(is_type[one] for one in (kind if isinstance(kind, list) else [kind])):
        return [f'{where}: not a {kind}']
    if 'enum' in schema and data not in schema['enum']:
        out.append(f'{where}: {data!r} is none of {schema["enum"]}')
    if 'const' in schema and data != schema['const']:
        out.append(f'{where}: not {schema["const"]!r}')
    if 'pattern' in schema and isinstance(data, str) and not re.search(schema['pattern'], data):
        out.append(f'{where}: does not match {schema["pattern"]}')
    if 'minimum' in schema and isinstance(data, (int, float)) and data < schema['minimum']:
        out.append(f'{where}: less than {schema["minimum"]}')
    if isinstance(data, dict):
        out.extend(f'{where}/{key}: missing' for key in schema.get('required') or [] if key not in data)
        for key, sub in (schema.get('properties') or {}).items():
            if key in data:
                out.extend(schema_problem_list(data[key], sub, root, f'{where}/{key}'))
    if isinstance(data, list) and schema.get('items'):
        for index, one in enumerate(data):
            out.extend(schema_problem_list(one, schema['items'], root, f'{where}/{index}'))
    return out


if __name__ == '__main__':
    unittest.main()
