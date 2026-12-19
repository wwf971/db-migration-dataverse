"""A column compared through steps (doc/chk_impl_pipeline.md): an expression answering whether it is the same. Values
of two types, the records a lookup refers to (and the records those refer to), the label of an option, several
comparisons joined by AND, OR and NOT; what a difference says; what cannot be judged; the tables referred to taken into
the plan; a row whole with every value on its way."""
from __future__ import annotations

import unittest

from tests.test_check import CheckCase, run_to_end

from dmt.api.registry import api_call
from dmt.check.check_pipeline import compare_class_of, pipeline_check
from dmt.check.check_plan import plan_action_get, plan_action_set, plan_freeze, plan_get
from dmt.check_input.input_format import rule_check as input_rule_check
from dmt.core.error import DmtError
from dmt.etl import step_check, value_contains, value_same_as

AREA_NAME = {'op': 'lookup', 'column': 'new_name'}


class TestValue(unittest.TestCase):
    def test_values_of_two_types_are_read_as_one(self):
        for a, b, as_class, is_same in [
            ('10', 10, 'number', True), (' 10.0 ', 10, 'number', True), ('1e3', 1000.0, 'number', True), ('010', 10, 'number', True), ('11', 10, 'number', False), (True, 1, 'number', True),
            ('2026-01-01', '2026-01-01T00:00:00Z', 'time', True), ('2026-01-01T09:00:00+09:00', '2026-01-01T00:00:00Z', 'time', True), ('2026-01-02', '2026-01-01T00:00:00Z', 'time', False),
            ('Yes', True, 'boolean', True), ('0', False, 'boolean', True), ('no', True, 'boolean', False),
            ('{AB01}', 'ab01', 'id', True), (10.0, '10', 'text', True), (10.5, '10.5', 'text', True), (True, 'true', 'text', True), ('A', 'a', 'text', False),
            ('', None, 'number', True), (None, 0, 'number', False), ('a', 'a', '', True), ('1', 1, '', False),
        ]:
            self.assertEqual(value_same_as(a, b, as_class), (is_same, ''), (a, b, as_class))
        # a value that is none of the class: which side it is on is said, unless both say the same
        self.assertEqual(value_same_as('1,000', 1000, 'number'), (False, 'source'))
        self.assertEqual(value_same_as('1_000', 1000, 'number'), (False, 'source'))
        self.assertEqual(value_same_as(1, 'one', 'number'), (False, 'target'))
        self.assertEqual(value_same_as('tomorrow', '2026-01-01', 'time'), (False, 'source'))
        self.assertEqual(value_same_as('n/a', 'n/a', 'number'), (True, ''))
        self.assertTrue(value_contains('A-101', 101) and value_contains('', None))
        self.assertFalse(value_contains('A-101', '') or value_contains(None, 'A'))

    def test_the_reading_two_types_call_for(self):
        for a, b, said in [('text', 'number', 'number'), ('text', 'time', 'time'), ('id', 'text', 'id'), ('choice', 'text', 'number'), ('choice', 'number', 'number'), ('boolean', 'text', 'boolean'),
                           ('number', 'boolean', 'boolean'), ('time', 'number', 'text'), ('', 'time', 'time'), ('', '', ''), ('text', 'text', 'text')]:
            self.assertEqual((compare_class_of(a, b), compare_class_of(b, a)), (said, said), (a, b))

    def test_what_may_be_written(self):
        one = {'stepList': [{'op': 'trim'}], 'test': 'same', 'as': 'number'}
        self.assertEqual(pipeline_check(one), {'stepList': [{'op': 'trim'}], 'as': 'number'})
        leaf = {'source': 'a', 'target': 'b', 'targetStepList': [AREA_NAME], 'test': 'contains'}
        # with an expression, what the rule itself said of one comparison goes
        self.assertEqual(pipeline_check({**one, 'match': {'op': 'or', 'itemList': [leaf, {'target': 'c', 'stepList': [{'op': 'const', 'value': 1}]}]}}),
                         {'match': {'op': 'or', 'itemList': [leaf, {'target': 'c', 'stepList': [{'op': 'const', 'value': 1}]}]}})
        for wrong in ({'test': 'like'}, {'as': 'money'}, {'stepList': [{'op': 'lookup'}]}, {'match': {'op': 'and', 'itemList': [{'source': 'a'}]}}, {'match': {'op': 'not', 'itemList': [leaf, leaf]}}):
            with self.assertRaises(DmtError):
                pipeline_check(wrong)
        # the steps reading records and labels are of a comparison, and of nothing else
        self.assertIn('comparison of a check', step_check(AREA_NAME))
        self.assertIsNone(step_check(AREA_NAME, is_comparison=True))


class TestPipeline(CheckCase):
    def setUp(self):
        super().setUp()
        legacy, cloud = self.store('legacy'), self.store('cloud')
        self.area = cloud.row_all('new_area')[0]
        self.property = legacy.row_all('new_property')[0]
        legacy.upsert('new_property', self.property['new_propertyid'], {'new_areamailcomment1': f' {self.area["new_name"]} ', 'new_address': '3', 'new_name': '20'}, mode='update')
        cloud.bulk_insert('new_estate', [{'new_estateid': self.property['new_propertyid'], 'new_name': '020', 'new_thirdareaid': self.area['new_areaid'], 'new_status': 3, 'new_location': 'X'}])
        self.pid = self.plan_of_pair('new_property', 'new_estate', filter={'column': 'new_propertyid', 'op': 'eq', 'value': self.property['new_propertyid']})
        self.aid = plan_get(self.project, self.pid)['actionList'][0]['id']

    def outcome_of(self, rule: dict, pid: str = '', aid: str = ''):
        """the outcome of the one row a plan checks, under one rule; its row line"""
        pid, aid = pid or self.pid, aid or self.aid
        base = self.call('check/plan/action/get', id=pid, action=aid)['action']
        self.call('check/plan/action/set', id=pid, action=aid, data={**base, 'column': {'from': 'inline', 'columnList': [{'compare': 'pipeline', **rule}]}})
        receipt = self.call('check/plan/action/run', id=pid, action=aid)['receipt']
        self.assertEqual(receipt['count']['checked'], 1, receipt)
        row = (receipt['sampleList']['different'] + receipt['sampleList']['failed'] or [{'outcome': 'same'}])[0]
        return row['outcome'], row

    def test_a_text_against_a_column_of_the_record_a_lookup_refers_to(self):
        rule = {'source': 'new_areamailcomment1', 'target': 'new_thirdareaid', 'stepList': [{'op': 'trim'}], 'targetStepList': [AREA_NAME]}
        self.assertEqual(self.outcome_of(rule)[0], 'same')
        # the table it refers to is a table of the plan now, copied in with the action
        self.assertIn(('target', 'new_area'), [(one['param'], one['logical']) for one in plan_get(self.project, self.pid)['tableList']])
        # not the same: what each side came to, and the kind of the difference
        outcome, row = self.outcome_of({**rule, 'stepList': [{'op': 'trim'}, {'op': 'truncate', 'length': 2}]})
        self.assertEqual((outcome, row['diff']), ('different', [{'column': 'new_thirdareaid', 'source': f' {self.area["new_name"]} ', 'target': self.area['new_areaid'], 'expected': self.area['new_name'][:2],
                                                                'actual': self.area['new_name'], 'why': 'value', 'as': 'text'}]))
        # a lookup of nothing is nothing
        self.store('cloud').upsert('new_estate', self.property['new_propertyid'], {'new_thirdareaid': None}, mode='update')
        self.assertEqual(self.outcome_of(rule)[1]['diff'][0]['why'], 'target-empty')
        self.assertEqual(self.outcome_of({**rule, 'stepList': [{'op': 'const', 'value': ''}]})[0], 'same')
        # a record that is not there: not judged, as a lookup compared by its records
        self.store('cloud').upsert('new_estate', self.property['new_propertyid'], {'new_thirdareaid': self.area['new_areaid']}, mode='update')
        outcome, row = self.outcome_of({**rule, 'targetStepList': [{**AREA_NAME, 'table': 'new_estate'}]})
        self.assertEqual((outcome, row['cause'], row['column'], row['side'], row['table']), ('failed', 'record-not-found', 'new_thirdareaid', 'target', 'new_estate'))

    def test_a_lookup_of_the_source_and_a_lookup_after_a_lookup(self):
        unit = self.store('legacy').row_all('new_unit')[0]
        legacy, cloud = self.store('legacy'), self.store('cloud')
        legacy.upsert('new_unit', unit['new_unitid'], {'new_number': self.area['new_name'], 'new_propertyid': self.property['new_propertyid']}, mode='update')
        cloud.bulk_insert('new_room', [{'new_roomid': unit['new_unitid'], 'new_number': '20', 'new_estateid': self.property['new_propertyid']}])
        pid = self.plan_of_pair('new_unit', 'new_room', filter={'column': 'new_unitid', 'op': 'eq', 'value': unit['new_unitid']})
        aid = plan_get(self.project, pid)['actionList'][0]['id']
        # room → its estate → the area of that estate → its name
        rule = {'source': 'new_number', 'target': 'new_estateid', 'targetStepList': [{'op': 'lookup', 'column': 'new_thirdareaid'}, AREA_NAME]}
        self.assertEqual(self.outcome_of(rule, pid, aid)[0], 'same')
        self.assertEqual({one['logical'] for one in plan_get(self.project, pid)['tableList'] if one['param'] == 'target'}, {'new_room', 'new_estate', 'new_area'})
        # the source the lookup, the target the text
        self.assertEqual(self.outcome_of({'source': 'new_propertyid', 'target': 'new_number', 'stepList': [AREA_NAME]}, pid, aid)[0], 'same')

    def test_values_of_two_types(self):
        # a text against an option: as numbers, or by its label
        by_value = {'source': 'new_address', 'target': 'new_status'}
        self.assertEqual(self.outcome_of(by_value)[0], 'same')
        outcome, row = self.outcome_of({'source': 'new_areamailcomment1', 'target': 'new_status'})
        self.assertEqual((outcome, row['diff'][0]['why'], row['diff'][0]['as']), ('different', 'source-unread', 'number'))
        self.assertNotIn('expected', row['diff'][0])
        choice = next(one for one in self.call('check/plan/action/get', id=self.pid, action=self.aid)['choice']['target'] if one['name'] == 'new_status')
        option = choice['optionList'][0]
        self.store('cloud').upsert('new_estate', self.property['new_propertyid'], {'new_status': option['value']}, mode='update')
        outcome, row = self.outcome_of({'source': 'new_address', 'target': 'new_status', 'targetStepList': [{'op': 'option-label'}]})
        self.assertEqual((outcome, row['diff'][0]), ('different', {'column': 'new_status', 'source': '3', 'target': option['value'], 'actual': option['label'], 'why': 'value', 'as': 'text'}))
        self.assertEqual(self.outcome_of({'source': 'new_address', 'target': 'new_status', 'stepList': [{'op': 'const', 'value': option['label']}], 'targetStepList': [{'op': 'option-label'}]})[0], 'same')
        # read as a person says: 20 and 020 are one number, two texts
        self.assertEqual(self.outcome_of({'source': 'new_name', 'target': 'new_name'})[0], 'different')
        self.assertEqual(self.outcome_of({'source': 'new_name', 'target': 'new_name', 'as': 'number'})[0], 'same')
        # a part of it
        self.assertEqual(self.outcome_of({'source': 'new_name', 'target': 'new_name', 'test': 'contained'})[0], 'same')
        outcome, row = self.outcome_of({'source': 'new_name', 'target': 'new_name', 'test': 'contains'})
        self.assertEqual((outcome, row['diff'][0]['why']), ('different', 'not-contains'))

    def test_several_comparisons_joined(self):
        name = {'source': 'new_areamailcomment1', 'target': 'new_thirdareaid', 'stepList': [{'op': 'trim'}], 'targetStepList': [AREA_NAME]}
        number = {'source': 'new_name', 'target': 'new_name'}
        place = {'source': 'new_address', 'target': 'new_location'}
        rule = {'source': 'new_areamailcomment1', 'target': 'new_thirdareaid'}
        self.assertEqual(self.outcome_of({**rule, 'match': {'op': 'or', 'itemList': [number, name]}})[0], 'same')
        self.assertEqual(self.outcome_of({**rule, 'match': {'op': 'and', 'itemList': [name, {'op': 'not', 'itemList': [number]}]}})[0], 'same')
        outcome, row = self.outcome_of({**rule, 'match': {'op': 'and', 'itemList': [name, {'op': 'or', 'itemList': [number, place]}]}})
        diff = row['diff'][0]
        self.assertEqual((outcome, diff['part'], diff['expected'], diff['actual']), ('different', 'expression', 'new_name: 20, new_address: 3', 'new_name: 020, new_location: X'))
        self.assertEqual([(one['isSame'], one.get('why'), one['sourceText'], one['test'], one['targetText']) for one in diff['testList']],
                         [(True, None, 'new_areamailcomment1 (Trim spaces)', 'same', 'new_thirdareaid.new_name'), (False, 'value', 'new_name', 'same', 'new_name'), (False, 'value', 'new_address', 'same', 'new_location')])
        # one that cannot be judged keeps nothing from being said that is decided without it
        refused = {**name, 'stepList': [{'op': 'check-length', 'max': 1}]}
        self.assertEqual(self.outcome_of({**rule, 'match': {'op': 'or', 'itemList': [refused, name]}})[0], 'same')
        outcome, row = self.outcome_of({**rule, 'match': {'op': 'and', 'itemList': [refused, number]}})
        self.assertEqual((outcome, [one['isSame'] for one in row['diff'][0]['testList']]), ('different', [None, False]))
        outcome, row = self.outcome_of({**rule, 'match': {'op': 'or', 'itemList': [refused, number]}})
        self.assertEqual((outcome, row['cause'], row['step']['index']), ('failed', 'step-refused', 0))

    def test_what_is_written_wrongly_or_not_there(self):
        def got_of(rule: dict) -> dict:
            base = plan_action_get(self.project, self.pid, self.aid)['action']
            plan_action_set(self.project, self.pid, self.aid, {**base, 'column': {'from': 'inline', 'columnList': [{'compare': 'pipeline', **rule}]}})
            return self.call('check/plan/action/get', id=self.pid, action=self.aid)
        # a step for a lookup on what is none: an error; a column the record's table lacks: the rule left out
        got = got_of({'source': 'new_name', 'target': 'new_name', 'targetStepList': [AREA_NAME]})
        self.assertFalse(got['isRunnable'])
        self.assertIn('is for a lookup', got['problemList'][0]['message'])
        got = got_of({'source': 'new_name', 'target': 'new_thirdareaid', 'targetStepList': [{'op': 'lookup', 'column': 'new_nothing'}]})
        self.assertTrue(got['isRunnable'])
        missing = next(one for one in got['dependList'] if one['kind'] == 'column-missing')
        self.assertEqual((missing['table'], missing['column'], missing['isReferred'], missing['effect']), ('new_area', 'new_nothing', True, 'rule'))
        # two types nothing joins: said
        got = got_of({'source': 'createdon', 'target': 'new_status'})
        self.assertIn('may never be the same', got['problemList'][0]['message'])
        # the columns its comparisons name are named by the action: expected, renamed, dropped with the rest
        got = got_of({'source': 'new_name', 'target': 'new_name', 'match': {'op': 'or', 'itemList': [{'source': 'new_name', 'target': 'new_name'}, {'source': 'new_address', 'target': 'new_location'}]}})
        self.assertIn('new_address', got['action']['expect']['source']['column'])
        self.assertIn('new_address', [one['logical'] for one in plan_freeze(self.project, self.pid)['actionList'][0]['readSource']])

    def test_a_row_whole_shows_every_value_on_its_way(self):
        rule = {'source': 'new_areamailcomment1', 'target': 'new_thirdareaid', 'stepList': [{'op': 'trim'}, {'op': 'truncate', 'length': 2}], 'targetStepList': [AREA_NAME]}
        self.outcome_of(rule)
        done = run_to_end(self.project, self.pid)
        got = self.call('check/exec/row', id=done.id, action=self.aid, row=self.property['new_propertyid'])
        pair = next(one for one in got['pairList'] if one['kind'] == 'compare')
        self.assertEqual((pair['isStepped'], pair['match']['targetStepList'][0]['table'], pair['match']['targetStepList'][0]['column']), (True, 'new_area', 'new_name'))
        judge = got['targetList'][0]['judgeBy'][pair['id']]
        name = self.area['new_name']
        self.assertEqual(judge['trace'], {'isSame': False, 'leafList': [{'isSame': False, 'source': [f' {name} ', name, name[:2]], 'target': [self.area['new_areaid'], name], 'why': 'value'}]})
        self.assertFalse(got['isChanged'])
        # two rules of one column of the target: a difference says which it is of, in the line and side by side
        base = plan_action_get(self.project, self.pid, self.aid)['action']
        plan_action_set(self.project, self.pid, self.aid, {**base, 'column': {'from': 'inline', 'columnList': [
            {'compare': 'same', 'source': 'new_thirdareaid', 'target': 'new_thirdareaid'}, {'compare': 'pipeline', **rule}]}})
        self.store('legacy').upsert('new_property', self.property['new_propertyid'], {'new_thirdareaid': self.store('legacy').row_all('new_area')[0]['new_areaid']}, mode='update')
        twice = run_to_end(self.project, self.pid)
        sides = self.call('check/exec/outcome/list', id=twice.id, action=self.aid, outcomeList=['different'], isSideBySide=True)
        self.assertEqual([one.get('rule') for one in sides['outcomeList'][0]['diff']][-1], 'c1')
        self.assertIn('after', sides['sideBySide']['groupList'][0]['targetList'][0]['cellBy']['c1'])
        # side by side: what each side came to under its value
        sides = self.call('check/exec/outcome/list', id=done.id, action=self.aid, outcomeList=['different'], isSideBySide=True)['sideBySide']
        self.assertEqual(sides['groupList'][0]['targetList'][0]['cellBy'][pair['id']], {'state': 'differ', 'value': self.area['new_areaid'], 'after': name, 'why': 'value', 'as': 'text'})

    def test_it_goes_with_a_plan_composed(self):
        rule = {'source': 'new_areamailcomment1', 'target': 'new_thirdareaid', 'match': {'op': 'or', 'itemList': [
            {'source': 'new_areamailcomment1', 'target': 'new_thirdareaid', 'stepList': [{'op': 'trim'}], 'targetStepList': [AREA_NAME]}, {'source': 'new_name', 'target': 'new_name', 'as': 'number'}]}}
        self.outcome_of(rule)
        made = self.call('check/plan/compose', actionList=[{'plan': self.pid, 'action': self.aid}], name='composed')
        self.assertIn('new_area', [one['logical'] for one in self.call('check/plan/get', id=made['id'])['tableList']])
        self.assertTrue(made['isRunnable'], made.get('problemList'))
        # and in the format of the input, as it is
        self.assertEqual(input_rule_check({'compare': 'pipeline', **rule})['match'], rule['match'])
        with self.assertRaises(DmtError):
            input_rule_check({'compare': 'pipeline', **rule, 'match': {'source': 'new_name'}})
        # an identification step reading a record is refused: rows are found by values of their own
        base = plan_action_get(self.project, self.pid, self.aid)['action']
        self.assertNotEqual(api_call('check/plan/action/set', {'id': self.pid, 'action': self.aid, 'data': {**base, 'identify': {'from': 'inline', 'by': 'key', 'columnList': [
            {'source': 'new_thirdareaid', 'target': 'new_name', 'stepList': [AREA_NAME]}]}}}, self.ctx)['code'], 0)


if __name__ == '__main__':
    unittest.main()
