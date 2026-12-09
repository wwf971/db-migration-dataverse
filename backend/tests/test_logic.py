"""Logic expressions (doc/dmt_impl_logic.md): AND, OR, NOT over leaves an owner gives the meaning of."""
from __future__ import annotations

import unittest

from dmt.logic import logic_check, logic_eval, logic_is_empty, logic_leaf_list, logic_map, logic_text, logic_trace
from dmt.logic.logic_expr import LOGIC_NOT_PROBLEM

TRUE, FALSE = {'v': True}, {'v': False}


def holds(leaf: dict) -> bool:
    return leaf['v']


class TestLogic(unittest.TestCase):
    def test_groups_and_their_nesting(self):
        self.assertTrue(logic_eval(None, holds))
        self.assertTrue(logic_eval({'op': 'or', 'itemList': []}, holds))  # a group of nothing holds
        self.assertTrue(logic_eval(TRUE, holds))
        self.assertFalse(logic_eval({'op': 'and', 'itemList': [TRUE, FALSE]}, holds))
        self.assertTrue(logic_eval({'op': 'or', 'itemList': [FALSE, TRUE]}, holds))
        nested = {'op': 'and', 'itemList': [TRUE, {'op': 'or', 'itemList': [FALSE, {'op': 'not', 'itemList': [FALSE]}]}]}
        self.assertTrue(logic_eval(nested, holds))
        trace = logic_trace(nested, holds)
        self.assertEqual((trace['result'], trace['itemList'][1]['itemList'][0]['result']), (True, False))

    def test_not_takes_one_item(self):
        self.assertTrue(logic_eval({'op': 'not', 'itemList': [FALSE]}, holds))
        self.assertFalse(logic_eval({'op': 'not', 'itemList': [TRUE]}, holds))
        # several are negated as a group inside it: not (a and b), not (a or b), never a not of both
        self.assertTrue(logic_eval({'op': 'not', 'itemList': [{'op': 'and', 'itemList': [TRUE, FALSE]}]}, holds))
        self.assertFalse(logic_eval({'op': 'not', 'itemList': [{'op': 'or', 'itemList': [TRUE, FALSE]}]}, holds))
        self.assertEqual(logic_trace({'op': 'not', 'itemList': [TRUE]}, holds)['result'], False)
        # a not of several is never judged, as NOR or as NAND
        several = {'op': 'not', 'itemList': [FALSE, TRUE]}
        with self.assertRaisesRegex(ValueError, 'exactly one item'):
            logic_eval(several, holds)
        with self.assertRaisesRegex(ValueError, 'exactly one item'):
            logic_trace({'op': 'and', 'itemList': [TRUE, several]}, holds)
        # its form: a not of no item or of several is a problem, one of one item none
        problem = [{'level': 'error', 'message': 'NOT in a filter takes exactly one item: put a group inside it to negate several'}]
        self.assertEqual(logic_check(several, lambda leaf: [], what='a filter'), problem)
        self.assertEqual(logic_check({'op': 'and', 'itemList': [TRUE, {'op': 'not', 'itemList': []}]}, lambda leaf: [], what='a filter'), problem)
        self.assertEqual(logic_check({'op': 'not'}, lambda leaf: [], what='a filter'), problem)
        self.assertEqual(logic_check({'op': 'not', 'itemList': [TRUE]}, lambda leaf: []), [])
        self.assertIn('exactly one item', LOGIC_NOT_PROBLEM)
        # in words, its one item; several (a wrong form) listed, never joined by and or or
        self.assertEqual(logic_text({'op': 'not', 'itemList': [{'n': 'a'}]}, lambda leaf: leaf['n']), 'not (a)')
        self.assertEqual(logic_text({'op': 'not', 'itemList': [{'op': 'and', 'itemList': [{'n': 'a'}, {'n': 'b'}]}]}, lambda leaf: leaf['n']), 'not (a and b)')
        self.assertEqual(logic_text({'op': 'not', 'itemList': [{'n': 'a'}, {'n': 'b'}]}, lambda leaf: leaf['n']), 'not (a, b)')

    def test_leaves_words_problems_and_a_map(self):
        node = {'op': 'and', 'itemList': [{'n': 'a'}, {'op': 'or', 'itemList': [{'n': 'b'}, {'n': 'c'}]}, {'op': 'not', 'itemList': [{'n': 'd'}]}]}
        self.assertEqual([leaf['n'] for leaf in logic_leaf_list(node)], ['a', 'b', 'c', 'd'])
        self.assertEqual(logic_text(node, lambda leaf: leaf['n']), 'a and (b or c) and not (d)')
        self.assertEqual(logic_text(node, lambda leaf: leaf['n'], {'and': 'かつ', 'or': 'または', 'not': 'でない'}), 'a かつ (b または c) かつ でない (d)')
        self.assertEqual(logic_map(node, lambda leaf: {'n': leaf['n'].upper()})['itemList'][1]['itemList'][1], {'n': 'C'})
        self.assertTrue(logic_is_empty({}))
        self.assertEqual(logic_check(node, lambda leaf: [] if leaf['n'] != 'c' else [{'level': 'error', 'message': 'not c'}]), [{'level': 'error', 'message': 'not c'}])
        deep = {'n': 'x'}
        for _ in range(14):
            deep = {'op': 'and', 'itemList': [deep]}
        self.assertEqual(logic_check(deep, lambda leaf: [])[0]['level'], 'error')


if __name__ == '__main__':
    unittest.main()


class TestLogicSetEval(unittest.TestCase):
    """an expression judged over sets: what each leaf holds of, the groups as intersection, union, difference"""

    def test_groups(self):
        from dmt.logic import logic_set_eval
        universe = {1, 2, 3, 4, 5}
        leaf = {'a': {1, 2, 3}, 'b': {2, 3, 4}, 'c': {3}}
        of = lambda node: leaf[node['name']]
        A, B, C = ({'name': key} for key in 'abc')
        self.assertEqual(logic_set_eval(None, of, universe), universe)
        self.assertEqual(logic_set_eval({'op': 'and', 'itemList': [A, B]}, of, universe), {2, 3})
        self.assertEqual(logic_set_eval({'op': 'or', 'itemList': [A, C]}, of, universe), {1, 2, 3})
        self.assertEqual(logic_set_eval({'op': 'not', 'itemList': [A]}, of, universe), {4, 5})
        # an and with a not among its items: the not taken away from the others
        self.assertEqual(logic_set_eval({'op': 'and', 'itemList': [B, {'op': 'not', 'itemList': [C]}]}, of, universe), {2, 4})
        with self.assertRaises(ValueError):
            logic_set_eval({'op': 'not', 'itemList': [A, B]}, of, universe)

