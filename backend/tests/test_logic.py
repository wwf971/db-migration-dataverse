"""Logic expressions (doc/dmt_impl_logic.md): AND, OR, NOT over leaves an owner gives the meaning of."""
from __future__ import annotations

import unittest

from dmt.logic import logic_check, logic_eval, logic_is_empty, logic_leaf_list, logic_map, logic_text, logic_trace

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
        self.assertTrue(logic_eval({'op': 'not', 'itemList': [FALSE, FALSE]}, holds))  # none of them holds
        self.assertFalse(logic_eval({'op': 'not', 'itemList': [FALSE, TRUE]}, holds))
        nested = {'op': 'and', 'itemList': [TRUE, {'op': 'or', 'itemList': [FALSE, {'op': 'not', 'itemList': [FALSE]}]}]}
        self.assertTrue(logic_eval(nested, holds))
        trace = logic_trace(nested, holds)
        self.assertEqual((trace['result'], trace['itemList'][1]['itemList'][0]['result']), (True, False))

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
