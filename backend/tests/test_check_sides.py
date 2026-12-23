"""The rows of an action that are not the same, side by side (dmt/check/check_sides.py). The case is the one
of rust-common/check/src/sides.rs (its tests): both answer it key for key."""
import unittest

from dmt.check.check_sides import shape_of_spec, side_by_side


def shape() -> dict:
    return shape_of_spec({
        'source': {'table': 'new_lease', 'tableName': '賃貸契約'}, 'target': {'table': 'new_contract', 'tableName': '契約'},
        'identify': {'by': 'key', 'columnList': [{'source': 'new_number', 'target': 'new_contractnumber'}]},
        'columnList': [
            {'id': 'c0', 'source': 'new_number', 'target': 'new_contractnumber', 'sourceName': '契約番号', 'targetName': '契約番号', 'judge': 'equal'},
            {'id': 'c1', 'source': 'new_rent', 'target': 'new_rent', 'sourceName': '賃料', 'targetName': '賃料', 'judge': 'equal'},
            {'id': 'c2', 'source': 'new_memo', 'target': 'new_memo', 'judge': 'ignore'},
            {'id': 'c3', 'source': 'new_name', 'target': 'new_name', 'judge': 'equal'},
        ],
    })


class TestSideBySide(unittest.TestCase):
    def test_the_shape_names_the_key_and_the_columns_compared(self):
        said = shape()
        self.assertEqual(said['by'], 'key')
        self.assertEqual(said['keyList'], [{'source': 'new_number', 'target': 'new_contractnumber', 'sourceName': '契約番号', 'targetName': '契約番号'}])
        self.assertEqual([one['id'] for one in said['columnList']], ['c0', 'c1', 'c3'])
        self.assertEqual(said['columnList'][2]['sourceName'], 'new_name')
        # of a spec of the Migration check: its tables are objects
        self.assertEqual(shape_of_spec({'source': {'table': {'logical': 'account', 'name': '取引先'}}})['source'], {'table': 'account', 'tableName': '取引先'})

    def test_rows_are_groups_with_only_the_columns_something_is_wrong_in(self):
        row_list = [
            {'id': 's1', 'outcome': 'different', 'targetId': 't1', 'keyValue': {'new_number': 'C-1'}, 'diff': [{'column': 'new_rent', 'source': 80000, 'target': 88000, 'expected': 80000}]},
            {'id': 's2', 'outcome': 'missing', 'key': 'c-2', 'keyValue': {'new_number': 'C-2'}},
            {'id': 's3', 'outcome': 'ambiguous', 'key': 'c-3', 'targetIdList': ['t3', 't4'], 'targetCount': 3, 'keyValue': {'new_number': 'C-3'},
             'candidateList': [{'targetId': 't3', 'outcome': 'same'}, {'targetId': 't4', 'outcome': 'different', 'diff': [{'column': 'new_rent', 'source': 1, 'target': 2}], 'isFilteredTarget': True}]},
            {'id': 's4', 'outcome': 'failed', 'cause': 'key-empty', 'reason': 'its key is empty: new_number', 'columnList': ['new_number'], 'keyValue': {'new_number': None}},
            {'id': 's5', 'outcome': 'failed', 'cause': 'step-refused', 'reason': 'new_name: too long', 'column': 'new_name', 'side': 'source', 'value': 'x',
             'step': {'index': 0, 'op': 'check-length'}, 'targetId': 't5'},
            {'id': 's6', 'outcome': 'same'},
        ]
        out = side_by_side(shape(), row_list)
        self.assertEqual(out['columnList'], [
            {'id': 'c1', 'source': 'new_rent', 'target': 'new_rent', 'sourceName': '賃料', 'targetName': '賃料', 'count': 2},
            {'id': 'c3', 'source': 'new_name', 'target': 'new_name', 'sourceName': 'new_name', 'targetName': 'new_name', 'count': 1},
        ])
        group = out['groupList']
        self.assertEqual(len(group), 5)
        self.assertEqual(group[0]['source']['keyBy']['k0'], {'state': 'value', 'value': 'C-1'})
        self.assertEqual(group[0]['source']['cellBy']['c1'], {'state': 'differ', 'value': 80000, 'after': 80000})
        self.assertEqual(group[0]['targetList'][0]['cellBy'], {'c1': {'state': 'differ', 'value': 88000}, 'c3': {'state': 'same'}})
        self.assertEqual(group[1]['targetList'], [])
        self.assertEqual((group[2]['targetCount'], group[2]['source']['cellBy']['c1']), (3, {'state': 'value', 'value': 1}))
        self.assertEqual(group[2]['targetList'][0]['cellBy'], {'c1': {'state': 'same'}, 'c3': {'state': 'same'}})
        self.assertEqual(group[2]['source']['cellBy']['c3'], {'state': 'same'})
        self.assertTrue(group[2]['targetList'][1]['isFilteredTarget'])
        self.assertEqual(group[3]['source']['keyBy']['k0'], {'state': 'empty'})
        self.assertEqual(group[4]['source']['cellBy']['c3'], {'state': 'refused', 'value': 'x', 'step': {'index': 0, 'op': 'check-length'}})
        self.assertEqual(group[4]['targetList'][0]['id'], 't5')


    def test_a_column_the_same_says_its_value_when_the_run_kept_it(self):
        row_list = [
            {'id': 's1', 'outcome': 'different', 'targetId': 't1', 'diff': [{'column': 'new_rent', 'source': 80000, 'target': 88000}],
             'same': [{'column': 'new_contractnumber', 'source': 'C-1', 'target': 'c-1'}, {'column': 'new_name', 'source': '本町', 'target': None}, {'column': 'no_such', 'source': 1, 'target': 1}]},
            {'id': 's2', 'outcome': 'different', 'targetId': 't2', 'diff': [{'column': 'new_name', 'source': 'a', 'target': 'b', 'part': 'name'}]},
            {'id': 's3', 'outcome': 'ambiguous', 'targetIdList': ['t3', 't4'],
             'candidateList': [{'targetId': 't3', 'outcome': 'same', 'same': [{'column': 'new_rent', 'source': 5, 'target': 5}, {'column': 'new_name', 'source': 'x', 'target': 'X', 'part': 'name'}]},
                               {'targetId': 't4', 'outcome': 'different', 'diff': [{'column': 'new_rent', 'source': 5, 'target': 6}]}]},
        ]
        out = side_by_side(shape(), row_list)
        group = out['groupList']
        # kept by the run: its value on each side (null: empty there); a name the action does not say is no column
        self.assertEqual(group[0]['source']['cellBy']['c3'], {'state': 'same', 'value': '本町'})
        self.assertEqual(group[0]['targetList'][0]['cellBy']['c3'], {'state': 'same', 'value': None})
        self.assertEqual(len(out['columnList']), 2)
        self.assertNotIn('sameBy', group[0]['targetList'][0])
        # a run made before kept none: the same, and no more
        self.assertEqual(group[1]['source']['cellBy']['c1'], {'state': 'same'})
        # of an ambiguous row: each row it found says its own, the source what the first of them kept
        self.assertEqual(group[2]['targetList'][0]['cellBy'], {'c1': {'state': 'same', 'value': 5}, 'c3': {'state': 'same', 'value': 'X', 'part': 'name'}})
        self.assertEqual(group[2]['targetList'][1]['cellBy']['c3'], {'state': 'same'})
        self.assertEqual(group[2]['source']['cellBy']['c3'], {'state': 'same', 'value': 'x', 'part': 'name'})


if __name__ == '__main__':
    unittest.main()
