"""How a row of the source finds its row of the target (doc/chk_impl_action.md#how-a-row-finds-its-row): a
query answering exactly one row of the target for each source row. By an expression: written and compiled
(a column not there, nothing named), the index of the target, the set its pairs of columns and their groups
make, one row or why not (missing, ambiguous, its values empty, a step refusing one), what an action names by
it and a column renamed in it. Pure: no database, the target a list of rows."""
from __future__ import annotations

import unittest

from dmt.core.error import DmtError
from dmt.check.check_action import (CAUSE_KEY_EMPTY, CAUSE_KEY_NOT_MADE, identify_by_expression, identify_index_build, identify_index_of, identify_index_ready, identify_reads_target,
                                    identify_set_eval)
from dmt.check.check_depend import action_column_rename, action_name_list
from dmt.check.check_rule import RuleContext, identify_check, identify_compile, identify_pair_list
from dmt.check_input.input_format import identify_check as input_identify_check
from dmt.check_input.input_problem import action_problem_list

CODE, NAME = {'source': 'new_code', 'target': 'new_code'}, {'source': 'new_name', 'target': 'new_title'}


def group(op: str, *item_list) -> dict:
    return {'op': op, 'itemList': list(item_list)}


def table(logical: str, *column_list: str) -> dict:
    return {'logical': logical, 'primaryId': f'{logical}id', 'columnList': [{'logical': f'{logical}id', 'type': 'Uniqueidentifier'}, *({'logical': one, 'type': 'String'} for one in column_list),
                                                                          {'logical': 'new_ownerid', 'type': 'Lookup'}]}


class Target:
    """the target as a driver pages it: its rows in the order of their ids"""

    def __init__(self, row_list: list):
        self.row_list = sorted(row_list, key=lambda row: row['tid'])
        self.read_list: list = []

    def row_page(self, table_, read, after, size, lo=None, hi=None):
        self.read_list.append(read)
        return [row for row in self.row_list if after is None or row['tid'] > after][:size]


def context(problem_list: list, missing_list: list) -> RuleContext:
    return RuleContext(table('src', 'new_code', 'new_name'), table('tid', 'new_code', 'new_title'), {}, {}, lambda ref: (None, ''),
                       lambda level, where, message: problem_list.append((level, message)),
                       missing_add=lambda kind, where, message, **detail: missing_list.append((kind, detail)))


class TestWritten(unittest.TestCase):
    def test_an_expression_is_checked_and_compiled_keeping_its_tree(self):
        written = identify_check({'by': 'expression', 'expression': group('or', CODE, group('not', {**NAME, 'stepList': [{'op': 'trim'}]}))})
        self.assertEqual(written, {'by': 'expression', 'expression': group('or', CODE, group('not', {**NAME, 'stepList': [{'op': 'trim'}]}))})
        self.assertEqual([(one['source'], one['target']) for one in identify_pair_list(written)], [('new_code', 'new_code'), ('new_name', 'new_title')])
        problem_list, missing_list = [], []
        compiled = identify_compile(written, context(problem_list, missing_list))
        self.assertEqual((problem_list, missing_list), ([], []))
        # the tree kept, each pair compiled as a column of a key; its leaves as the columns it reads
        self.assertEqual(compiled['by'], 'expression')
        self.assertEqual(compiled['columnList'], [
            {'source': 'new_code', 'target': 'new_code', 'stepList': [], 'isSourceLookup': False, 'isTargetLookup': False},
            {'source': 'new_name', 'target': 'new_title', 'stepList': [{'op': 'trim'}], 'isSourceLookup': False, 'isTargetLookup': False}])
        self.assertEqual(compiled['expression'], group('or', compiled['columnList'][0], group('not', compiled['columnList'][1])))
        self.assertTrue(identify_reads_target({'identify': compiled}))
        self.assertFalse(identify_reads_target({'identify': {'by': 'guid'}}))

    def test_what_an_expression_may_not_be(self):
        for wrong, said in (({'by': 'expression'}, 'at least one pair of columns'), ({'by': 'expression', 'expression': group('and')}, 'at least one pair of columns'),
                            ({'by': 'expression', 'expression': group('and', {'source': 'new_code'})}, 'names a source column and a target column'),
                            ({'by': 'expression', 'expression': group('and', {**CODE, 'stepList': [{'op': 'replace'}]})}, ''),
                            ({'by': 'nearest'}, 'found by one of')):
            with self.assertRaises(DmtError, msg=wrong) as caught:
                identify_check(wrong)
            self.assertIn(said, caught.exception.message)

    def test_a_column_not_there_leaves_it_out_and_nothing_named_is_an_error(self):
        problem_list, missing_list = [], []
        self.assertIsNone(identify_compile({'by': 'expression', 'expression': group('and', CODE, {'source': 'new_nothing', 'target': 'new_title'})}, context(problem_list, missing_list)))
        self.assertEqual(missing_list, [('column-missing', {'side': 'source', 'column': 'new_nothing', 'use': 'key'})])
        self.assertEqual(problem_list, [])
        problem_list, missing_list = [], []
        self.assertIsNone(identify_compile({'by': 'expression', 'expression': group('or')}, context(problem_list, missing_list)))
        self.assertEqual(problem_list, [('error', 'rows found by an expression name at least one pair of columns')])
        # its form is a logic expression's, held as one when compiled too (a plan read from a file): a not holds one item
        problem_list, missing_list = [], []
        self.assertIsNone(identify_compile({'by': 'expression', 'expression': group('and', CODE, group('not', CODE, NAME))}, context(problem_list, missing_list)))
        self.assertEqual([level for level, _ in problem_list], ['error'])

    def test_the_columns_of_an_expression_are_named_by_the_action_and_renamed_in_it(self):
        action = {'identify': {'from': 'inline', 'by': 'expression', 'expression': group('and', CODE, group('not', {**NAME, 'stepList': [{'op': 'format', 'template': '{new_name}!'}]}))}}
        named = action_name_list(action)
        self.assertEqual((named['source'], named['target']), ({'new_code': {'key'}, 'new_name': {'key'}}, {'new_code': {'key'}, 'new_title': {'key'}}))
        renamed = action_column_rename(action, 'target', 'new_title', 'new_heading')
        self.assertEqual(identify_pair_list(renamed['identify'])[1]['target'], 'new_heading')
        renamed = action_column_rename(action, 'source', 'new_name', 'new_label')
        leaf = identify_pair_list(renamed['identify'])[1]
        self.assertEqual((leaf['source'], leaf['stepList'][0]['template']), ('new_label', '{new_label}!'))
        # the action as it was is left alone
        self.assertEqual(identify_pair_list(action['identify'])[1]['source'], 'new_name')

    def test_the_input_format_keeps_an_expression_half_written_and_says_what_it_lacks(self):
        self.assertEqual(input_identify_check({'by': 'expression'}), {'by': 'expression', 'expression': group('and')})
        kept = input_identify_check({'by': 'expression', 'expression': group('or', CODE, {'source': 'new_name'})})
        self.assertEqual(kept['expression']['itemList'][1], {'source': 'new_name', 'target': ''})
        side = {'table': {'logical': 't', 'columnList': [{'logical': 'new_code'}, {'logical': 'new_name'}]}}
        code_list = [one['code'] for one in action_problem_list({'check': 'row-compare', 'source': side, 'target': side, 'identify': kept, 'columnList': []})]
        self.assertIn('key-column-none', code_list)
        code_list = [one['code'] for one in action_problem_list({'check': 'row-compare', 'source': side, 'target': side, 'identify': {'by': 'expression', 'expression': group('and')}, 'columnList': []})]
        self.assertIn('key-none', code_list)


ROW_LIST = [
    {'tid': 'a1', 'new_code': 'A', 'new_title': 'Alpha'},
    {'tid': 'a2', 'new_code': 'a ', 'new_title': 'Another'},   # the same code as a1, as a key compares it
    {'tid': 'b1', 'new_code': 'B', 'new_title': 'Alpha'},
    {'tid': 'c1', 'new_code': 'C', 'new_title': None},
    {'tid': 'e1', 'new_code': '', 'new_title': None},          # nothing in any column of the expression
    {'tid': 'e2', 'new_code': None, 'new_title': ''},          # the same
]


def spec_of(expression: dict) -> dict:
    compiled = identify_compile({'by': 'expression', 'expression': expression}, context([], []))
    return {'target': {'table': {'logical': 'tid', 'primaryId': 'tid'}}, 'identify': compiled}


class TestFound(unittest.TestCase):
    def found(self, expression: dict, row: dict) -> dict:
        spec = spec_of(expression)
        return identify_by_expression(spec, row, identify_index_ready(identify_index_of(spec, Target(ROW_LIST))))

    def test_the_index_of_the_target(self):
        spec = spec_of(group('or', CODE, NAME, {'source': 'new_ownerid', 'target': 'new_code'}))
        target = Target(ROW_LIST)
        index = identify_index_build(spec, target)
        # each column read once, values as a key compares them
        self.assertEqual(target.read_list[0], [{'logical': 'new_code', 'isLookup': False}, {'logical': 'new_title', 'isLookup': False}])
        self.assertEqual(index['idListByValue'], {'new_code': {'a': ['a1', 'a2'], 'b': ['b1'], 'c': ['c1']}, 'new_title': {'alpha': ['a1', 'b1'], 'another': ['a2']}})
        self.assertEqual(index['idList'], ['a1', 'a2', 'b1', 'c1', 'e1', 'e2'])
        # two rows hold nothing in its columns (e1, e2: not counted as the same); no other two the same in all of them
        self.assertEqual({key: index[key] for key in ('rowCount', 'emptyCount', 'duplicateCount')}, {'rowCount': 6, 'emptyCount': 2, 'duplicateCount': 0})
        # read as sets by the batches, once
        ready = identify_index_ready(index)
        self.assertNotIn('idList', ready)
        self.assertIs(identify_index_ready(ready), ready)

    def test_and_or_not_as_sets(self):
        universe = {'a1', 'a2', 'b1', 'c1'}
        leaf_set = {'x': {'a1', 'a2'}, 'y': {'a1', 'b1'}, 'z': set()}
        of = lambda node: identify_set_eval(node, lambda leaf: leaf_set[leaf['v']], universe)
        x, y, z = {'v': 'x'}, {'v': 'y'}, {'v': 'z'}
        self.assertEqual(of(group('and', x, y)), {'a1'})
        self.assertEqual(of(group('or', x, y)), {'a1', 'a2', 'b1'})
        self.assertEqual(of(group('not', x)), {'b1', 'c1'})
        # a not among others of an and is taken away from them
        self.assertEqual(of(group('and', x, group('not', y))), {'a2'})
        self.assertEqual(of(group('and', group('not', x), group('not', y))), {'c1'})
        self.assertEqual(of(group('or', z, group('and', x, group('not', group('or', y, z))))), {'a2'})
        # nothing holds of every row, as a logic expression of nothing holds; a leaf's own set is never changed
        self.assertEqual(of(group('and')), universe)
        of(group('and', x, group('not', y)))
        self.assertEqual(leaf_set['x'], {'a1', 'a2'})

    def test_one_row_or_said_why(self):
        self.assertEqual(self.found(CODE, {'new_code': ' b'}), {'targetId': 'b1'})
        # a and of the two columns tells apart the rows of one code
        self.assertEqual(self.found(group('and', CODE, NAME), {'new_code': 'A', 'new_name': 'another'}), {'targetId': 'a2'})
        self.assertEqual(self.found(group('and', CODE, group('not', NAME)), {'new_code': 'A', 'new_name': 'Alpha'}), {'targetId': 'a2'})
        # several: ambiguous, with them
        ambiguous = self.found(group('or', CODE, NAME), {'new_code': 'C', 'new_name': 'Alpha'})
        self.assertEqual(ambiguous, {'outcome': 'ambiguous', 'key': 'c · alpha', 'targetIdList': ['a1', 'b1', 'c1'], 'targetCount': 3})
        # none: missing
        self.assertEqual(self.found(group('and', CODE, NAME), {'new_code': 'B', 'new_name': 'Another'}), {'outcome': 'missing', 'key': 'b · another'})
        # a pair whose source value is empty holds of no row: the other pairs still find it
        self.assertEqual(self.found(group('or', CODE, NAME), {'new_code': '', 'new_name': 'Another'}), {'targetId': 'a2'})
        self.assertEqual(self.found(group('and', CODE, NAME), {'new_code': None, 'new_name': 'Another'}), {'outcome': 'missing', 'key': '— · another'})
        # under a not, it holds of every row it does not: here every row
        self.assertEqual(self.found(group('and', CODE, group('not', NAME)), {'new_code': 'A', 'new_name': ' '})['targetCount'], 2)

    def test_a_row_whose_values_are_all_empty_or_not_made_is_not_judged(self):
        empty = self.found(group('or', CODE, NAME, {'source': 'new_code', 'target': 'new_title'}), {'new_code': ' ', 'new_name': None})
        self.assertEqual(empty, {'outcome': 'failed', 'reason': 'its key is empty: new_code, new_name', 'cause': CAUSE_KEY_EMPTY, 'columnList': ['new_code', 'new_name']})
        refused = self.found(group('or', {**CODE, 'stepList': [{'op': 'check-length', 'max': 2}]}, NAME), {'new_code': 'ABCD', 'new_name': 'Alpha'})
        self.assertEqual((refused['outcome'], refused['cause'], refused['column'], refused['value'], refused['step']['op']), ('failed', CAUSE_KEY_NOT_MADE, 'new_code', 'ABCD', 'check-length'))
        self.assertTrue(refused['reason'].startswith('its key could not be made: '))


if __name__ == '__main__':
    unittest.main()
