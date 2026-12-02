"""The order a person gives a list of things they make and name, whose order means nothing of its own
(doc/dmt_core.md#the-order-of-a-list): the databases, the migration plans, the migration check plans, the
diagrams and the places they are imported from. Each thing may keep a rank (dmt/util/rank.py), absent
until the order it stands in has to be kept. A list stands

    by data folder   the things of one data folder together (your data, an example instance, a file
                     opened as External), the folders in the order their first thing comes: an example
                     instance is put in order among its own things alone, so nothing of another folder
                     is written when one of them moves
    by rank          in a folder, the ranked by rank, the unranked after them in the order given (the
                     order they were made)

A move (order_move) answers the ranks to write, as few as can be (rank_move): the thing moved, and the
unranked things it passes, ordered for the first time. Whoever keeps the things writes them, in place:
a place in a list is no change of the thing, never a version of it."""
from __future__ import annotations

from typing import Callable, Dict, List

from dmt.core.error import invalid, not_found
from dmt.util.rank import rank_is, rank_move


def _id_of(one: dict) -> str:
    return str(one.get('id') or '')


def _rank_of(one: dict) -> str:
    return one.get('rank') or ''


def _folder_of(one: dict) -> str:
    return one.get('partition') or 'real'


def order_sorted(thing_list: List[dict], rank_of: Callable[[dict], str] = _rank_of, folder_of: Callable[[dict], str] = _folder_of) -> List[dict]:
    """the things in the order a person gave them: by data folder (the folders in the order their first
    thing comes), in a folder the ranked by rank, the unranked after them in the order given"""
    folder_index: Dict[str, int] = {}
    for one in thing_list:
        folder_index.setdefault(folder_of(one), len(folder_index))

    def key(one: dict) -> tuple:
        rank = rank_of(one)
        return (folder_index[folder_of(one)], 0, rank) if rank_is(rank) else (folder_index[folder_of(one)], 1, '')
    # the sort keeps the order given among the unranked
    return sorted(thing_list, key=key)


def order_move(thing_list: List[dict], moved: str, before: str = '', after: str = '', word: str = 'thing', id_of: Callable[[dict], str] = _id_of,
               rank_of: Callable[[dict], str] = _rank_of, folder_of: Callable[[dict], str] = _folder_of) -> Dict[str, str]:
    """the ranks to write for a thing put right before one (before), right after one (after), or the
    last (neither), among the things of its data folder. thing_list: every thing of the list, in the
    order they were made. -> { id: rank } of what changes"""
    if before and after:
        raise invalid(f'a {word} is put right before one, or right after one, not both')
    by_id = {id_of(one): one for one in thing_list}
    if moved not in by_id:
        raise not_found(f'no {word} {moved}')
    folder = folder_of(by_id[moved])
    id_list = [id_of(one) for one in order_sorted(thing_list, rank_of, folder_of) if folder_of(one) == folder]
    stay_list = [one for one in id_list if one != moved]
    beside = before or after
    index = None
    if beside:
        if beside == moved:
            raise invalid(f'a {word} is put beside another, not beside itself')
        if beside not in by_id:
            raise not_found(f'no {word} {beside}')
        if folder_of(by_id[beside]) != folder:
            raise invalid(f'{by_id[beside].get("name") or beside} lies in another data folder than {by_id[moved].get("name") or moved}: '
                          f'a {word} is put in order among those of its own data folder (your data, or its example instance)')
        index = stay_list.index(beside) + (1 if after else 0)
    return rank_move(id_list, lambda one: rank_of(by_id[one]), [moved], index)
