"""A pack of Migration check input read by the Migration check (doc/chk_impl_input.md#read-by-the-migration-check,
dmt/check/check_input_import.py): a plan of the pack made a migration check plan whose databases are bound
afterwards and which then runs; tables described twice merged; what a pack lacks or says half said and the
rest imported; actions added to a plan there is; and **the lists of the fixed format held against those of
the tool**, so a change of the tool the format does not say fails here."""
from __future__ import annotations

import base64
import os
import shutil
import tempfile
import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.check.check_exec import CheckExec, exec_create
from dmt.check.check_plan import CheckPlan, plan_action_add, plan_create, plan_get
from dmt.check_input import input_format
from dmt.check_input.input_home import input_project
from dmt.check_input.input_pack import pack_build
from dmt.check_input.input_store import InputStore
from dmt.check_input.input_table import choice_of_reading, rule_propose, table_of_reading
from dmt.schema.database_object import DatabaseObject


class InputImportCase(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=30)
        self.project = self.example.project
        self.ctx = ApiContext(self.example.root)
        # the input workspace: a folder of its own, nothing of the workspace of the tools in it
        self.input_dir = tempfile.mkdtemp(prefix='dmt-test-input-')
        self.env_before = os.environ.get('DMT_INPUT_DATA_DIR')
        os.environ['DMT_INPUT_DATA_DIR'] = self.input_dir
        self.store = InputStore(input_project())

    def tearDown(self):
        if self.env_before is None:
            os.environ.pop('DMT_INPUT_DATA_DIR', None)
        else:
            os.environ['DMT_INPUT_DATA_DIR'] = self.env_before
        shutil.rmtree(self.input_dir, ignore_errors=True)
        self.example.close()

    def call(self, api_name: str, **param):
        answer = api_call(api_name, param, self.ctx)
        self.assertEqual(answer['code'], 0, answer)
        return answer['data']

    def side(self, database: str, table: str) -> dict:
        """a table of the example as a side of an action of the input tool keeps it"""
        found = DatabaseObject(self.project, database).table_read(table)
        choice_list = [choice_of_reading(one) for one in found.get('choiceList') or []]
        return {'table': table_of_reading(found['table']), **({'choiceList': choice_list} if choice_list else {}), 'from': {'kind': 'database', 'databaseName': database}}

    def action(self, source: str, target: str, name: str = '', **more) -> dict:
        """a row comparison of two tables of the example, its rules proposed from their columns unless given"""
        sides = {'source': self.side('legacy', source), 'target': self.side('cloud', target)}
        if 'columnList' not in more and more.get('check') != 'row-count':
            more['columnList'] = rule_propose(sides['source']['table'], sides['target']['table'])['ruleList']
        return self.store.create('action', {**sides, **more}, name)

    def pack(self, ref_list, is_named_taken: bool = True) -> dict:
        data = pack_build(self.store, [{'kind': kind, 'id': rid} for kind, rid in ref_list], 'test pack', '', is_named_taken)['data']
        return {'content': base64.b64encode(data).decode('ascii'), 'name': 'test-pack.zip'}

    def bind(self, pid: str) -> dict:
        """the two parameters of an imported plan bound to the databases of the example, what they named kept"""
        for side, database in (('source', 'legacy'), ('target', 'cloud')):
            param = next(one for one in plan_get(self.project, pid)['paramList'] if one['id'] == side)
            self.call('check/plan/param/set', id=pid, param={'id': side, 'type': 'database', 'database': database, **{key: param[key] for key in ('tableScope', 'choiceScope') if param.get(key)}})
        return plan_get(self.project, pid)

    def run_to_end(self, pid: str) -> dict:
        one = CheckExec(self.project, exec_create(self.project, pid)['id'])
        result = one.run()
        self.assertEqual(result['reason'], 'completed', result)
        return CheckExec(self.project, one.id).describe(is_detailed=True)


class TestPlanOfPack(InputImportCase):
    def test_a_plan_of_a_pack_becomes_a_check_plan_bound_afterwards_and_run(self):
        mapping = self.store.create('choice-map', {'source': {'choice': 'new_contactmethod'}, 'target': {'choice': 'new_preferredcontact'},
                                                   'optionList': [{'source': 1, 'target': 10}, {'source': 2, 'target': 20}, {'source': 3, 'target': 30}], 'onMissing': 'fail'}, '連絡方法')
        member = self.action('new_memberbasic', 'new_member')
        rule_list = [rule for rule in member['columnList'] if rule.get('source') != 'new_contactmethod']
        rule_list.append({'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': mapping['name']}}})
        member = self.store.update('action', member['id'], {'columnList': rule_list})
        count = self.action('new_property', 'new_estate', check='row-count', filter={'column': 'new_name', 'op': 'is-not-empty'})
        scope = self.store.create('scope', {'type': 'table', 'itemList': [{'logical': 'new_memberbasic', 'groupList': ['g1']}, {'logical': 'new_property'}], 'groupList': [{'id': 'g1', 'name': 'Masters'}]}, 'Checked')
        plan = self.store.create('plan', {'source': {'name': 'Legacy'}, 'target': {'name': 'Cloud'}, 'option': {'batchSize': 50},
                                          'actionList': [{'id': member['id'], 'name': ''}, {'id': count['id'], 'name': ''}],
                                          'scope': {'source': {'table': {'id': scope['id'], 'name': 'Checked'}}}}, 'Legacy against Cloud')
        pack = self.pack([('plan', plan['id'])])
        # looked at first: what it holds, its plans, nothing loose
        seen = self.call('check/input/inspect', **pack)
        self.assertEqual(seen['countByKind'], {'versioned-plan': 0, 'plan': 1, 'action': 2, 'scope': 1, 'choice-map': 1})
        self.assertEqual(seen['planList'], [{'id': plan['id'], 'kind': 'plan', 'name': 'Legacy against Cloud', 'actionCount': 2}])
        self.assertEqual((seen['looseActionList'], seen['missingList'], seen['refusedList']), ([], [], []))
        self.assertTrue(all(one['error'] == 0 for one in seen['resourceList']))
        # made a check plan: nothing of the workspace changed but it
        out = self.call('check/input/import', mode='plan', **pack)
        self.assertEqual(len(out['planList']), 1)
        made = out['planList'][0]
        self.assertEqual({key: made[key] for key in ('name', 'actionCount', 'tableCount', 'choiceMapCount', 'scopeCount')},
                         {'name': 'Legacy against Cloud', 'actionCount': 2, 'tableCount': 4, 'choiceMapCount': 1, 'scopeCount': 1})
        self.assertEqual(made['path'], f'/check/plan/{made["id"]}')
        got = plan_get(self.project, made['id'])
        # its two databases bound to nothing: an abnormality (its actions not run), never an error; saved as it was made
        self.assertEqual([(one['id'], one['database'], one.get('label'), one['binding']) for one in got['paramList']], [('source', None, 'Legacy', 'none'), ('target', None, 'Cloud', 'none')])
        self.assertEqual([one for one in got['problemList'] if one['level'] == 'error'], [])
        self.assertIn('binding-none', {one['kind'] for one in got['dependList']})
        self.assertFalse(got['isRunnable'])
        self.assertEqual((got['version']['count'], got['version']['isDirty']), (1, False))
        self.assertEqual(got['optionSaid'], {'batchSize': 50})
        self.assertIn('Legacy', got['description'])
        # its tables are its own, said to come from the file; its mapping one of the plan, named by the rule
        self.assertEqual(sorted((one['param'], one['logical']) for one in got['tableList']),
                         [('source', 'new_memberbasic'), ('source', 'new_property'), ('target', 'new_estate'), ('target', 'new_member')])
        self.assertTrue(all(one['from']['kind'] == 'file' and one['from']['file'] == 'test-pack.zip' for one in CheckPlan(self.project, made['id']).table_list))
        key = got['choiceMapList'][0]['key']
        self.assertEqual((got['choiceMapList'][0]['name'], got['choiceMapList'][0]['source'], got['choiceMapList'][0]['target'], len(got['choiceMapList'][0]['optionList'])),
                         ('連絡方法', {'choice': 'new_contactmethod', 'param': 'source'}, {'choice': 'new_preferredcontact', 'param': 'target'}, 3))
        member_made = next(one for one in got['actionList'] if one['kind'] == 'row-compare')
        self.assertEqual(next(rule for rule in member_made['column']['columnList'] if rule.get('source') == 'new_contactmethod')['choice'], {'by': 'map', 'map': {'from': 'plan', 'key': key}})
        self.assertEqual(member_made['identify'], {'from': 'inline', 'by': 'guid'})
        count_made = next(one for one in got['actionList'] if one['kind'] == 'row-count')
        self.assertEqual(count_made['filter'], {'column': 'new_name', 'op': 'is-not-empty'})
        # its scope a scope of the plan's own, named by the parameter, its group with it
        self.assertEqual([(one['name'], one['type']) for one in got['scopeList']], [('Checked', 'table')])
        self.assertEqual(got['paramList'][0]['tableScope'], {'holder': made['id'], 'scope': got['scopeList'][0]['id']})
        # bound, it has no error, runs, and is checked to its end
        bound = self.bind(made['id'])
        self.assertEqual([one for one in bound['problemList'] if one['level'] == 'error'], [])
        self.assertTrue(bound['isRunnable'])
        self.assertTrue(all(one['isRunnable'] for one in bound['actionList']), [one.get('leftOutWhy') for one in bound['actionList']])
        self.assertEqual(bound['paramList'][0]['concern']['tableScope']['name'], 'Checked')
        done = self.run_to_end(made['id'])
        self.assertEqual((done['state'], len(done['actionList'])), ('complete', 2))

    def test_a_table_two_actions_describe_differently_is_one_table_of_both(self):
        first = self.action('new_area', 'new_area', 'Areas by name')
        short = dict(first['source'])
        short['table'] = {**short['table'], 'columnList': [column for column in short['table']['columnList'] if column['logical'] in ('new_areaid', 'new_name')]}
        first = self.store.update('action', first['id'], {'source': short, 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]})
        second = self.action('new_area', 'new_area', 'Areas whole')
        plan = self.store.create('plan', {'actionList': [{'id': first['id'], 'name': ''}, {'id': second['id'], 'name': ''}]}, 'Areas')
        out = self.call('check/input/import', mode='plan', **self.pack([('plan', plan['id'])]))
        made = out['planList'][0]
        self.assertEqual((made['actionCount'], made['tableCount']), (2, 2))
        self.assertTrue(any('described differently' in note and 'new_area (source)' in note for note in out['noteList']), out['noteList'])
        source = next(one for one in CheckPlan(self.project, made['id']).table_list if one['param'] == 'source')
        column_list = [column['logical'] for column in source['versionList'][0]['definition']['columnList']]
        # the columns the first said first, then what the second adds
        self.assertEqual(column_list[:2], ['new_areaid', 'new_name'])
        self.assertEqual(set(column_list), {column['logical'] for column in second['source']['table']['columnList']})
        self.assertTrue(self.bind(made['id'])['isRunnable'])

    def test_what_a_pack_lacks_or_says_half_is_said_and_the_rest_imported(self):
        mapping = self.store.create('choice-map', {'source': {'choice': 'new_contactmethod'}, 'target': {'choice': 'new_preferredcontact'}, 'optionList': [{'source': 1, 'target': 10}]}, 'Contact')
        member = self.action('new_memberbasic', 'new_member', 'Members', columnList=[
            {'source': 'new_street', 'target': 'new_street', 'compare': 'same'},
            {'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': 'Contact'}}},
            {'source': 'new_town', 'compare': 'same'}])
        half = self.store.create('action', {'source': self.side('legacy', 'new_unit')}, 'Units, no target yet')
        area = self.action('new_area', 'new_area', 'Areas')
        plan = self.store.create('plan', {'actionList': [{'id': member['id'], 'name': 'Members'}, {'id': half['id'], 'name': 'Units, no target yet'}, {'id': area['id'], 'name': 'Areas'}],
                                          'scope': {'target': {'table': {'id': 'gone', 'name': 'Gone'}}}}, 'Half')
        # the plan with two of its actions alone: neither the mapping nor the third action goes with it
        pack = self.pack([('plan', plan['id']), ('action', member['id']), ('action', half['id'])], is_named_taken=False)
        seen = self.call('check/input/inspect', **pack)
        self.assertEqual(sorted((one['kind'], one['name']) for one in seen['missingList']), [('action', 'Areas'), ('choice-map', 'Contact'), ('scope', 'Gone')])
        out = self.call('check/input/import', mode='plan', **pack)
        made = out['planList'][0]
        self.assertEqual((made['actionCount'], made['choiceMapCount'], made['scopeCount']), (1, 0, 0))
        said = '\n'.join(out['noteList'])
        for part in ('the action Areas is not in the pack', 'Units, no target yet was left out: its target table is not chosen', 'the option set mapping Contact, which the pack does not hold',
                     'the rule of new_town names no column of the target', 'the scope Gone of the target is not in the pack'):
            self.assertIn(part, said)
        got = plan_get(self.project, made['id'])
        rule_by = {rule.get('source'): rule for rule in got['actionList'][0]['column']['columnList']}
        self.assertEqual(rule_by['new_street']['compare'], 'same')
        self.assertEqual((rule_by['new_contactmethod']['compare'], rule_by['new_town']['compare']), ('ignore', 'ignore'))
        self.assertIn('Contact', rule_by['new_contactmethod']['reason'])
        self.assertIn('no column of the target', rule_by['new_town']['reason'])
        self.assertEqual([one for one in got['problemList'] if one['level'] == 'error'], [])
        bound = self.bind(made['id'])
        self.assertTrue(bound['isRunnable'])
        self.run_to_end(made['id'])

    def test_the_tables_a_lookup_refers_to_come_with_the_action(self):
        source, target = self.side('legacy', 'new_unit'), self.side('cloud', 'new_room')
        source['referredList'] = [self.side('legacy', 'new_property')['table']]
        target['referredList'] = [self.side('cloud', 'new_estate')['table']]
        unit = self.store.create('action', {'source': source, 'target': target, 'columnList': [
            {'source': 'new_propertyid', 'target': 'new_estateid', 'compare': 'lookup', 'lookup': {'by': 'record', 'match': {'op': 'and', 'itemList': [{'source': 'new_name', 'target': 'new_name'}]}}},
            {'source': 'new_layout', 'target': 'new_layout', 'compare': 'choice', 'choice': {'by': 'label'}},
            {'source': 'new_number', 'target': 'new_number', 'compare': 'lookup', 'lookup': {'by': 'record', 'match': {'op': 'and', 'itemList': []}}}]}, 'Units')
        plan = self.store.create('plan', {'actionList': [{'id': unit['id'], 'name': ''}]}, 'Units by their property')
        out = self.call('check/input/import', mode='plan', **self.pack([('plan', plan['id'])]))
        made = out['planList'][0]
        # the two tables read and the two their lookups refer to, each in its parameter
        self.assertEqual(sorted((one['param'], version['definition']['logical']) for one in CheckPlan(self.project, made['id']).table_list for version in one['versionList']),
                         [('source', 'new_property'), ('source', 'new_unit'), ('target', 'new_estate'), ('target', 'new_room')])
        # a lookup by record naming no pair of columns yet is kept as not compared, said
        self.assertTrue(any('the rule of new_number compares the records' in note for note in out['noteList']), out['noteList'])
        bound = self.bind(made['id'])
        self.assertEqual(([one for one in bound['problemList'] if one['level'] == 'error'], bound['dependList'], bound['isRunnable']), ([], [], True))
        self.assertEqual(self.run_to_end(made['id'])['state'], 'complete')

    def test_a_pack_without_a_plan_makes_none_and_another_file_is_no_pack(self):
        area = self.action('new_area', 'new_area', 'Areas')
        pack = self.pack([('action', area['id'])])
        self.assertEqual(self.call('check/input/inspect', **pack)['looseActionList'], [{'id': area['id'], 'name': 'Areas'}])
        refused = api_call('check/input/import', {'mode': 'plan', **pack}, self.ctx)
        self.assertEqual(refused['code'], -1)
        self.assertIn('holds no plan', refused['message'])
        refused = api_call('check/input/inspect', {'content': base64.b64encode(b'not a zip').decode('ascii'), 'name': 'x.zip'}, self.ctx)
        self.assertEqual(refused['code'], -1)
        self.assertIn('no pack of Migration check input', refused['message'])


class TestActionsIntoPlan(InputImportCase):
    def test_actions_of_a_pack_are_added_to_a_plan_there_is(self):
        there = plan_create(self.project, 'There', param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])
        pid = there['id']
        plan_action_add(self.project, pid, {'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_area'}})
        area = self.action('new_area', 'new_area', 'Areas again')
        unit = self.action('new_unit', 'new_room', 'Units', identify={'by': 'key', 'columnList': [{'source': 'new_number', 'target': 'new_number', 'stepList': [{'op': 'trim'}]}]}, columnList=[
            {'source': 'new_number', 'target': 'new_number', 'compare': 'pipeline', 'stepList': [{'op': 'nfkc'}, {'op': 'collapse-space'}]},
            {'source': 'new_layout', 'target': 'new_layout', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'optionList': [{'source': 1, 'target': 1}, {'source': 2, 'target': 2}], 'onMissing': 'keep'}}},
            {'source': 'createdon', 'compare': 'ignore', 'reason': 'made anew'}], batchSize=20, note='rooms by their number')
        out = self.call('check/input/import', mode='into', into=pid, **self.pack([('action', area['id']), ('action', unit['id'])]))
        into = out['into']
        self.assertEqual((into['id'], into['path'], len(into['addedList']), into['paramBySide']), (pid, f'/check/plan/{pid}', 2, {'source': 'source', 'target': 'target'}))
        # the tables the plan held already are reused, the others taken into it
        self.assertEqual(sorted(into['tableReusedList']), ['new_area', 'new_area'])
        got = plan_get(self.project, pid)
        self.assertEqual((got['actionCount'], got['tableCount'], got['version']['isDirty']), (3, 4, True))
        self.assertEqual([one for one in got['problemList'] if one['level'] == 'error'], [])
        self.assertTrue(got['isRunnable'])
        unit_made = next(one for one in got['actionList'] if one['id'] == into['addedList'][1])
        self.assertEqual((unit_made['name'], unit_made['batchSize'], unit_made['note']), ('Units', 20, 'rooms by their number'))
        self.assertEqual(unit_made['identify'], {'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_number', 'target': 'new_number', 'stepList': [{'op': 'trim'}]}]})
        self.assertEqual(unit_made['column']['columnList'][1]['choice'], {'by': 'map', 'map': {'from': 'inline', 'optionList': [{'source': 1, 'target': 1}, {'source': 2, 'target': 2}], 'onMissing': 'keep'}})
        self.assertTrue(all(one['isRunnable'] for one in got['actionList']), [one.get('leftOutWhy') for one in got['actionList']])
        done = self.run_to_end(pid)
        self.assertEqual((done['state'], len(done['actionList'])), ('complete', 3))
        # a plan of one database parameter cannot take them, and says what it needs
        alone = plan_create(self.project, 'Alone', param_list=[{'type': 'database', 'database': 'legacy'}])
        refused = api_call('check/input/import', {'mode': 'into', 'into': alone['id'], **self.pack([('action', area['id'])])}, self.ctx)
        self.assertEqual(refused['code'], -1)
        self.assertIn('needs two', refused['message'])

    def test_a_mapping_the_actions_go_through_comes_with_them_and_is_made_once(self):
        there = plan_create(self.project, 'There', param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])
        mapping = self.store.create('choice-map', {'source': {'choice': 'new_contactmethod'}, 'target': {'choice': 'new_preferredcontact'},
                                                   'optionList': [{'source': 1, 'target': 10}, {'source': 2, 'target': 20}, {'source': 3, 'target': 30}]}, 'Contact method')
        member = self.action('new_memberbasic', 'new_member', 'Members', columnList=[
            {'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': mapping['id'], 'name': 'Contact method'}}}])
        pack = self.pack([('action', member['id'])])
        self.call('check/input/import', mode='into', into=there['id'], **pack)
        # the same pack again: the mapping there under its key holds the same, so it is used, not made twice
        self.call('check/input/import', mode='into', into=there['id'], **pack)
        got = plan_get(self.project, there['id'])
        self.assertEqual([one['key'] for one in got['choiceMapList']], ['contact-method'])
        self.assertEqual(got['actionCount'], 2)
        self.assertEqual({rule['choice']['map']['key'] for action in got['actionList'] for rule in action['column']['columnList']}, {'contact-method'})
        self.assertTrue(got['isRunnable'])


class TestFormatAgainstTool(unittest.TestCase):
    """The format is fixed in lists of its own (dmt/check_input/input_format.py). What the tool names today
    is held against them here: a name the tool gains, loses or changes fails this test, and is decided
    in dmt/check/check_input_import.py (translated there) or by a new number of the format"""

    def test_the_steps_of_the_format_are_the_operators_offered(self):
        from dmt.etl.etl_op import op_declare_list
        offered = {one['id']: one for one in op_declare_list() if one.get('isOffered', True) is not False}
        self.assertEqual(set(offered), set(input_format.STEP_OP_LIST))
        for op, declared in offered.items():
            said = sorted(param['key'] + ('!' if param.get('isRequired') else '') for param in declared.get('paramList') or [])
            self.assertEqual(said, sorted(input_format.STEP_PARAM_BY_OP[op]), op)

    def test_the_conditions_of_the_format_are_those_of_a_row_filter(self):
        from dmt.etl.etl_op import FILTER_OP_DECLARE_LIST
        self.assertEqual([one['id'] for one in FILTER_OP_DECLARE_LIST], input_format.FILTER_OP_LIST)
        self.assertEqual({one['id'] for one in FILTER_OP_DECLARE_LIST if one.get('isValued', True) is False}, input_format.FILTER_OP_UNVALUED)
        self.assertEqual({one['id'] for one in FILTER_OP_DECLARE_LIST if one.get('isList')}, input_format.FILTER_OP_LISTED)
        from dmt.logic import LOGIC_DEPTH_MAX, LOGIC_OP_LIST
        self.assertEqual((LOGIC_OP_LIST, LOGIC_DEPTH_MAX), (input_format.LOGIC_OP_LIST, input_format.LOGIC_DEPTH_MAX))

    def test_the_ways_of_an_action_are_those_of_the_migration_check(self):
        from dmt.check.check_action import ACTION_KIND_BY_ID
        from dmt.check.check_plan import OPTION_LIMIT
        from dmt.check.check_rule import CHOICE_BY_LIST, COMPARE_LIST, IDENTIFY_BY_LIST, LOOKUP_BY_LIST
        from dmt.plan.plan_choice import ON_MISSING_LIST
        from dmt.scope.scope_match import SCOPE_TYPE_LIST
        self.assertEqual(set(ACTION_KIND_BY_ID), set(input_format.CHECK_LIST))
        self.assertEqual((COMPARE_LIST, IDENTIFY_BY_LIST, LOOKUP_BY_LIST, CHOICE_BY_LIST, ON_MISSING_LIST),
                         (input_format.COMPARE_LIST, input_format.IDENTIFY_BY_LIST, input_format.LOOKUP_BY_LIST, input_format.CHOICE_BY_LIST, input_format.ON_MISSING_LIST))
        self.assertEqual(set(SCOPE_TYPE_LIST), set(input_format.SCOPE_TYPE_LIST))
        # an option the format says is one the tool has (its bounds may differ: brought to the tool's, said)
        self.assertLessEqual(set(input_format.PLAN_OPTION_LIMIT), set(OPTION_LIMIT))

    def test_the_types_the_format_knows_are_types_the_tool_knows(self):
        from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, TYPE_LABEL_BY_TYPE
        self.assertLessEqual(set(input_format.COLUMN_TYPE_LIST), set(TYPE_LABEL_BY_TYPE))
        self.assertEqual((input_format.LOOKUP_TYPE_SET, input_format.CHOICE_TYPE_SET), (LOOKUP_TYPE_SET, CHOICE_TYPE_SET))


if __name__ == '__main__':
    unittest.main()
