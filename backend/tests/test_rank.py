"""Ranks (dmt/util/rank.py): the order a person gives things, lexorank, given lazily"""
import random
import unittest

from dmt.util.rank import rank_between, rank_is, rank_list_between, rank_move


def rank_sorted(id_list, rank_by_id):
    """the ranked by rank, the unranked after in the order given"""
    ranked = sorted([one for one in id_list if rank_is(rank_by_id.get(one))], key=lambda one: rank_by_id[one])
    return ranked + [one for one in id_list if not rank_is(rank_by_id.get(one))]


class TestRank(unittest.TestCase):
    def test_between(self):
        self.assertEqual(rank_between('c', 'e'), 'd')
        self.assertEqual(rank_between('c', 'd'), 'ci')
        self.assertEqual(rank_between(), 'i')
        with self.assertRaises(ValueError):
            rank_between('e', 'c')

    def test_list_between_is_even_and_ordered(self):
        self.assertEqual(rank_list_between('', '', 1), ['i'])
        for low, high, count in [('', '', 4), ('c', 'd', 5), ('', '1', 40), ('zz', '', 100)]:
            rank_list = rank_list_between(low, high, count)
            self.assertEqual(len(rank_list), count)
            chain = [one for one in [low, *rank_list, high] if one]
            self.assertEqual(chain, sorted(chain))
            self.assertEqual(len(set(chain)), len(chain))
            self.assertTrue(all(rank_is(rank) for rank in rank_list))

    def test_nothing_ranked_one_to_the_top_writes_one(self):
        written = rank_move(['a', 'b', 'c', 'd'], lambda one: None, ['d'], 0)
        self.assertEqual(list(written), ['d'])
        self.assertEqual(rank_sorted(['a', 'b', 'c', 'd'], written), ['d', 'a', 'b', 'c'])

    def test_what_it_passes_is_ranked_the_rest_not(self):
        written = rank_move(['a', 'b', 'c', 'd', 'e'], lambda one: None, ['a'], 2)
        self.assertEqual(sorted(written), ['a', 'b', 'c'])
        self.assertEqual(rank_sorted(['a', 'b', 'c', 'd', 'e'], written), ['b', 'c', 'a', 'd', 'e'])

    def test_among_the_ranked_the_moved_alone(self):
        rank_by_id = {'a': 'c', 'b': 'h', 'c': 'p', 'd': 'w'}
        written = rank_move(['a', 'b', 'c', 'd'], rank_by_id.get, ['d'], 1)
        self.assertEqual(list(written), ['d'])
        self.assertTrue('c' < written['d'] < 'h')

    def test_same_rank_twice_ranks_anew(self):
        rank_by_id = {'a': 'c', 'b': 'h', 'c': 'h'}
        written = rank_move(['a', 'b', 'c', 'd'], rank_by_id.get, ['d'], 2)
        self.assertEqual(rank_sorted(['a', 'b', 'c', 'd'], {**rank_by_id, **written}), ['a', 'b', 'd', 'c'])

    def test_dragged_again_and_again(self):
        chance = random.Random(11)
        id_list = [f'n{index}' for index in range(12)]
        rank_by_id = {}
        shown = list(id_list)
        for _ in range(400):
            moved = chance.choice(shown)
            stay = [one for one in shown if one != moved]
            index = chance.randrange(len(shown))
            expected = stay[:index] + [moved] + stay[index:]
            rank_by_id.update(rank_move(shown, rank_by_id.get, [moved], index))
            shown = rank_sorted(id_list, rank_by_id)
            self.assertEqual(shown, expected)


class TestImportUnranked(unittest.TestCase):
    def test_a_copy_read_from_a_file_has_no_rank(self):
        from dmt.file.file_import import pack_rank_dropped
        pack = {'kind': 'database', 'itemList': [
            {'part': '', 'data': {'name': 'Alpha', 'rank': 'i'}},
            {'part': '.table-list', 'data': {'rank': 'kept: not the main item'}},
        ]}
        dropped = pack_rank_dropped(pack)
        self.assertEqual(dropped['itemList'][0]['data'], {'name': 'Alpha'})
        self.assertEqual(dropped['itemList'][1]['data'], {'rank': 'kept: not the main item'})
        self.assertEqual(pack['itemList'][0]['data']['rank'], 'i')


if __name__ == '__main__':
    unittest.main()
