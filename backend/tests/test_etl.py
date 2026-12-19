"""The ETL operators (doc/dmt_impl_etl_ops.md): the operators of a value as they are declared, a
pipeline of them, values compared as their type means it, row filters."""
from __future__ import annotations

import unittest

from dmt.etl import (FILTER_OP_BY_ID, OP_BY_NAME, OP_DECLARE_LIST, RowError, filter_check, filter_column_list, filter_eval, filter_text, step_check,
                     step_list_apply, step_list_is_abandoned, step_list_text, step_type_problem, type_class_of, value_equal)
from dmt.etl.etl_filter import FILTER_FN
from dmt.etl.etl_op import FILTER_OP_DECLARE_LIST, OP_GROUP_DECLARE_LIST, TYPE_CLASS_DECLARE_LIST


class TestOperator(unittest.TestCase):
    def test_every_operator_declared_has_its_function_and_the_reverse(self):
        self.assertEqual({one['id'] for one in OP_DECLARE_LIST}, set(OP_BY_NAME))
        self.assertEqual(set(FILTER_OP_BY_ID), set(FILTER_FN))
        for one in OP_DECLARE_LIST:
            self.assertTrue(one.get('label') and one.get('group') and one.get('does'), one['id'])

    def test_a_declaration_holds_only_the_keys_it_may(self):
        # a flow mapping of the yaml file cuts a text at a comma into keys of its own: a key that is
        # not one of these is a text that was not quoted
        group = {one['id'] for one in OP_GROUP_DECLARE_LIST}
        type_class = {one['id'] for one in TYPE_CLASS_DECLARE_LIST}
        for one in OP_DECLARE_LIST:
            self.assertLessEqual(set(one), {'id', 'label', 'group', 'typeList', 'paramList', 'does', 'example', 'isOffered', 'isComparison'}, one['id'])
            self.assertIn(one['group'], group, one['id'])
            self.assertLessEqual(set(one.get('typeList') or []), type_class, one['id'])
            for param in one.get('paramList') or []:
                self.assertLessEqual(set(param), {'key', 'label', 'type', 'isRequired'}, one['id'])
                self.assertIn(param['type'], {'text', 'number', 'boolean', 'map', 'value'}, one['id'])
        for one in FILTER_OP_DECLARE_LIST:
            self.assertLessEqual(set(one), {'id', 'label', 'typeList', 'isValued', 'isList', 'does'}, one['id'])
            self.assertLessEqual(set(one.get('typeList') or []), type_class, one['id'])
        for one in TYPE_CLASS_DECLARE_LIST:
            self.assertEqual(set(one), {'id', 'label', 'typeList'}, one['id'])

    def test_the_example_of_every_operator_holds(self):
        for one in OP_DECLARE_LIST:
            example = one.get('example')
            if not example:
                continue
            got = step_list_apply(example['in'], [{'op': one['id'], **(example.get('step') or {})}], example.get('row') or {})
            self.assertEqual(got, example['out'], one['id'])

    def test_width_of_characters(self):
        self.assertEqual(step_list_apply('ＡＢＣ　１２３－４５', [{'op': 'half-width'}]), 'ABC 123-45')
        # katakana is left alone unless asked for; with it, a sound mark becomes a character of its own
        self.assertEqual(step_list_apply('ガイド１', [{'op': 'half-width'}]), 'ガイド1')
        self.assertEqual(step_list_apply('ガイド１', [{'op': 'half-width', 'isKana': True}]), 'ｶﾞｲﾄﾞ1')
        self.assertEqual(step_list_apply('ｶﾞｲﾄﾞ A1', [{'op': 'full-width'}]), 'ガイド A1')
        self.assertEqual(step_list_apply('ｶﾞｲﾄﾞ A1', [{'op': 'full-width', 'isAscii': True}]), 'ガイド　Ａ１')
        self.assertEqual(step_list_apply('ＡＢ ｶﾞ', [{'op': 'nfkc'}]), 'AB ガ')
        self.assertIsNone(step_list_apply(None, [{'op': 'half-width'}, {'op': 'nfkc'}, {'op': 'collapse-space'}]))

    def test_a_time_as_its_date_in_a_zone(self):
        self.assertEqual(step_list_apply('2026-01-01T15:30:00Z', [{'op': 'date-only'}]), '2026-01-01')
        self.assertEqual(step_list_apply('2026-01-01T15:30:00Z', [{'op': 'date-only', 'zone': '+09'}]), '2026-01-02')
        self.assertEqual(step_list_apply('2026-01-01T00:30:00.1234567+09:00', [{'op': 'date-only', 'zone': 'UTC'}]), '2025-12-31')
        with self.assertRaises(RowError):
            step_list_apply('soon', [{'op': 'date-only'}])
        self.assertIn('zone', step_check({'op': 'date-only', 'zone': 'Tokyo'}))

    def test_a_step_as_it_is_written(self):
        self.assertIsNone(step_check({'op': 'trim'}))
        self.assertEqual(step_check({'op': 'replace'}), 'replace names no pattern')
        self.assertEqual(step_check({'op': 'truncate'}), 'truncate names no length')
        self.assertEqual(step_check({'op': 'const'}), 'const names no value')
        self.assertIsNone(step_check({'op': 'const', 'value': None}))
        self.assertIn('regular expression', step_check({'op': 'replace', 'pattern': '(', 'isRegex': True}))
        self.assertEqual(step_check({'op': 'sideways'}), 'unknown operator sideways')
        # an operator on a value it is not for is a warning of whoever compiles the pipeline
        self.assertIn('text', step_type_problem({'op': 'half-width'}, 'number'))
        self.assertIsNone(step_type_problem({'op': 'half-width'}, 'text'))
        self.assertIsNone(step_type_problem({'op': 'default', 'value': 1}, 'number'))

    def test_a_pipeline_holding_abandon_carries_nothing_over(self):
        self.assertTrue(step_list_is_abandoned([{'op': 'trim'}, {'op': 'abandon'}]))
        self.assertFalse(step_list_is_abandoned([{'op': 'trim'}]))
        self.assertEqual(step_list_text([{'op': 'half-width'}, {'op': 'replace', 'pattern': 'a', 'with': 'b'}, {'op': 'trim', 'name': '前後の空白'}]),
                         'Full-width to half-width → Replace (a, b) → 前後の空白')


class TestCompare(unittest.TestCase):
    def test_the_same_value_as_its_type_means_it(self):
        self.assertTrue(value_equal(None, ''))
        self.assertTrue(value_equal('2026-01-01T09:00:00+09:00', '2026-01-01T00:00:00Z', 'DateTime'))
        self.assertFalse(value_equal('2026-01-01T09:00:00+09:00', '2026-01-01T00:00:01Z', 'DateTime'))
        self.assertTrue(value_equal('ABCDEF00-0000-0000-0000-000000000001', 'abcdef00-0000-0000-0000-000000000001', 'Lookup'))
        self.assertFalse(value_equal('Abc', 'abc', 'String'))
        self.assertTrue(value_equal(1, 1.0, 'Decimal'))
        self.assertFalse(value_equal(True, False))
        self.assertEqual([type_class_of(kind) for kind in ('String', 'Money', 'DateTime', 'Picklist', 'Customer', 'Virtual')], ['text', 'number', 'time', 'choice', 'id', ''])


class TestFilter(unittest.TestCase):
    TYPE = {'count': 'Integer', 'name': 'String', 'day': 'DateTime', 'state': 'Picklist', 'isOpen': 'Boolean', 'owner': 'Lookup'}
    ROW = {'count': 5, 'name': 'Alpha Beta', 'day': '2026-03-01T00:00:00Z', 'state': 2, 'isOpen': True, 'owner': 'ABCDEF00-0000-0000-0000-000000000001', 'empty': ''}

    def passes(self, node) -> bool:
        return filter_eval(node, self.ROW, self.TYPE)

    def test_a_condition_reads_its_value_as_the_type_of_its_column(self):
        self.assertTrue(self.passes({'column': 'count', 'op': 'gt', 'value': '4'}))
        self.assertFalse(self.passes({'column': 'count', 'op': 'lt', 'value': 5}))
        self.assertTrue(self.passes({'column': 'day', 'op': 'ge', 'value': '2026-03-01'}))
        self.assertTrue(self.passes({'column': 'day', 'op': 'lt', 'value': '2026-03-01T09:00:01+09:00'}))
        self.assertTrue(self.passes({'column': 'state', 'op': 'in', 'value': [1, '2']}))
        self.assertTrue(self.passes({'column': 'isOpen', 'op': 'eq', 'value': 'true'}))
        self.assertTrue(self.passes({'column': 'owner', 'op': 'eq', 'value': 'abcdef00-0000-0000-0000-000000000001'}))
        self.assertTrue(self.passes({'column': 'name', 'op': 'contains', 'value': 'ha B'}))
        self.assertFalse(self.passes({'column': 'name', 'op': 'starts-with', 'value': 'alpha'}))
        self.assertTrue(self.passes({'column': 'name', 'op': 'starts-with', 'value': 'alpha', 'isCaseIgnored': True}))
        self.assertTrue(self.passes({'column': 'empty', 'op': 'is-empty'}))
        self.assertTrue(self.passes({'column': 'missing', 'op': 'is-empty'}))
        self.assertTrue(self.passes({'column': 'name', 'op': 'is-not-empty'}))
        self.assertTrue(self.passes({'column': 'name', 'op': 'ne', 'value': 'x'}))

    def test_conditions_joined_by_and_or_not_nested(self):
        node = {'op': 'and', 'itemList': [
            {'column': 'count', 'op': 'ge', 'value': 5},
            {'op': 'or', 'itemList': [{'column': 'name', 'op': 'eq', 'value': 'nobody'}, {'op': 'not', 'itemList': [{'column': 'state', 'op': 'eq', 'value': 1}]}]}]}
        self.assertTrue(self.passes(node))
        self.assertFalse(filter_eval(node, {**self.ROW, 'state': 1}, self.TYPE))
        self.assertEqual(filter_column_list(node), ['count', 'name', 'state'])
        self.assertEqual(filter_text(node), 'count is at least 5 and (name is "nobody" or not (state is 1))')
        # nothing, and a group of nothing, keep every row
        for empty in (None, {}, {'op': 'and', 'itemList': []}):
            self.assertTrue(self.passes(empty))
            self.assertEqual(filter_text(empty), '')

    def test_what_is_wrong_with_a_filter_is_said(self):
        self.assertEqual(filter_check({'column': 'count', 'op': 'gt', 'value': 1}, self.TYPE), [])
        message = lambda node: [one['message'] for one in filter_check(node, self.TYPE)]  # noqa: E731
        self.assertIn('the table has no column nope', message({'column': 'nope', 'op': 'eq', 'value': 1}))
        self.assertTrue(any('not a number' in one for one in message({'column': 'count', 'op': 'gt', 'value': 'many'})))
        self.assertTrue(any('takes a value' in one for one in message({'column': 'name', 'op': 'eq'})))
        self.assertTrue(any('list' in one for one in message({'column': 'state', 'op': 'in', 'value': 2})))
        self.assertTrue(any('one of' in one for one in message({'column': 'name', 'op': 'like', 'value': 'x'})))
        self.assertEqual([one['level'] for one in filter_check({'column': 'count', 'op': 'contains', 'value': '1'}, self.TYPE)], ['warning'])
        self.assertEqual(len(message({'op': 'not', 'itemList': [{'op': 'or', 'itemList': [{'column': 'nope', 'op': 'eq', 'value': 1}, {'column': 'name', 'op': 'eq'}]}]})), 2)


if __name__ == '__main__':
    unittest.main()
