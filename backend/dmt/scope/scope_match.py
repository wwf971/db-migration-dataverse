"""A scope held against what was read (doc/dmt_core_scope.md#matching): the items of a scope name
tables, or option sets, by their logical name, their display name, or both; held against the names a
reading has, each item finds what it names there, or does not.

    item     { logical?, name?, groupList?, rank? }   what a scope keeps: one of the two names at least; the
                                       groups of its scope it belongs to (their ids), when it is in some;
                                       where it stands in the scope (a rank, dmt/util/rank.py)
    entry    { logical, name, ... }    a thing of a reading under the two names every kind has: a table
                                       its logical and display names, an option set its name and displayName

    an item with a logical name   is the entry of that logical name; when there is none and the item
                                  says a display name too, the entries of that display name
    an item with a display name   is every entry of that display name: several is said (ambiguous)
    an item naming nothing there  is missing: a warning, and the rest goes on

The items of a scope stand in an order of the scope's own, one order for the whole scope (a group shows
its items in it): each has a rank, so moving one changes its rank alone. A scope kept before items had
ranks is in the order they were added; they are given ranks in it when the scope is read
(item_list_ranked), and keep them when it is next written.

Names are compared without case, width or spaces (suggest_name.name_norm). Nothing here knows where
the entries came from: a name list, an active reading, a frozen side.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from dmt.core.error import invalid
from dmt.suggest.suggest_name import name_norm
from dmt.util.rank import rank_is, rank_list_fill

SCOPE_TYPE_LIST = ['table', 'choice']
STATE_MATCHED = 'matched'
STATE_AMBIGUOUS = 'ambiguous'
STATE_MISSING = 'missing'
ITEM_MAX = 20000


def scope_type_check(scope_type: Any) -> str:
    if scope_type not in SCOPE_TYPE_LIST:
        raise invalid(f'a scope is of one of {SCOPE_TYPE_LIST}: tables, or option sets')
    return scope_type


def item_check(item: Any) -> dict:
    """an item as a scope keeps it: { logical?, name?, groupList?, rank? }, one of the two names at least.
    A text alone is taken as a logical name; a rank that is none is dropped (the item is given one)"""
    if isinstance(item, str):
        item = {'logical': item}
    if not isinstance(item, dict):
        raise invalid('an item of a scope is { logical?, name? }: a logical name, a display name, or both')
    logical, name = str(item.get('logical') or '').strip(), str(item.get('name') or '').strip()
    if not logical and not name:
        raise invalid('an item of a scope says a logical name, a display name, or both')
    group_list = item.get('groupList') or []
    if not isinstance(group_list, list) or any(not isinstance(one, str) for one in group_list):
        raise invalid('the groups of an item are a list of the ids of groups of its scope')
    group_list = list(dict.fromkeys(one for one in group_list if one))
    rank = item.get('rank')
    return {**({'logical': logical} if logical else {}), **({'name': name} if name else {}), **({'groupList': group_list} if group_list else {}),
            **({'rank': rank} if rank_is(rank) else {})}


def item_list_ranked(item_list: Iterable[dict]) -> List[dict]:
    """the items of a scope in its order, each with its rank: by rank when every item has one; else
    (a scope kept before items had ranks, items just added) in the order they are listed, those without
    a rank, or out of that order, given one between their neighbours"""
    items = list(item_list)
    if items and all(rank_is(one.get('rank')) for one in items):
        items.sort(key=lambda one: one['rank'])
    rank_list = rank_list_fill(one.get('rank') for one in items)
    return [one if one.get('rank') == rank else {**one, 'rank': rank} for one, rank in zip(items, rank_list)]


def item_key(item: dict) -> tuple:
    """what makes two items the same item: their names as they are compared"""
    return (name_norm(item.get('logical') or ''), name_norm(item.get('name') or '') if not item.get('logical') else '')


def item_list_check(item_list: Any) -> List[dict]:
    """the items of a scope: checked, the same item said twice kept once, in the order given"""
    if item_list is None:
        return []
    if not isinstance(item_list, list):
        raise invalid('the items of a scope are a list')
    if len(item_list) > ITEM_MAX:
        raise invalid(f'a scope holds {ITEM_MAX} items at most')
    out: Dict[tuple, dict] = {}
    for one in item_list:
        checked = item_check(one)
        key = item_key(checked)
        before = out.get(key, {})
        # the same logical name said again with a display name: the display name is kept; said again
        # with groups: it is in the groups of both
        group_list = list(dict.fromkeys([*(before.get('groupList') or []), *(checked.get('groupList') or [])]))
        # where it stands is where it was said first
        out[key] = {**before, **checked, **({'groupList': group_list} if group_list else {}), **({'rank': before['rank']} if before.get('rank') else {})}
    return list(out.values())


def entry_of(scope_type: str, thing: dict) -> dict:
    """a table or an option set of a reading under the two names every kind has"""
    if scope_type == 'choice':
        return {'logical': thing.get('name') or '', 'name': thing.get('displayName') or ''}
    return {'logical': thing.get('logical') or '', 'name': thing.get('name') or ''}


def item_of_entry(entry: dict) -> dict:
    """the item naming an entry: its logical name, with its display name said beside it"""
    return {'logical': entry['logical'], **({'name': entry['name']} if entry.get('name') else {})}


class EntryIndex:
    """the names of a reading indexed for matching: by logical name (one entry each), by display name
    (several may share one)"""

    def __init__(self, entry_list: Iterable[dict]):
        self.entry_list = list(entry_list)
        self.by_logical: Dict[str, dict] = {}
        self.by_name: Dict[str, List[dict]] = {}
        for entry in self.entry_list:
            self.by_logical.setdefault(name_norm(entry.get('logical') or ''), entry)
            if entry.get('name'):
                self.by_name.setdefault(name_norm(entry['name']), []).append(entry)

    def find(self, item: dict) -> List[dict]:
        """the entries an item names: by its logical name, else by its display name"""
        if item.get('logical'):
            found = self.by_logical.get(name_norm(item['logical']))
            if found:
                return [found]
        if item.get('name'):
            return list(self.by_name.get(name_norm(item['name']), []))
        return []


def scope_match(item_list: Iterable[dict], entry_list: Iterable[dict], index: Optional[EntryIndex] = None) -> dict:
    """The items of a scope held against the names of a reading:

        { itemList: [{ ...item, state: matched | ambiguous | missing, matchList: [logical] }],
          logicalList: [logical],          what the scope keeps of the reading, once each, in the order of the items
          matchedCount, missingCount, ambiguousCount,
          missingList: [item],
          warningList: [text],             what did not match as written: said, and the rest goes on
          isEmpty }                        nothing of the reading is in the scope: nothing can go on
    """
    index = index or EntryIndex(entry_list)
    out_list: List[dict] = []
    logical_list: List[str] = []
    seen: set = set()
    missing: List[dict] = []
    warning_list: List[str] = []
    ambiguous_count = 0
    for item in item_list:
        found = index.find(item)
        said = item.get('logical') or item.get('name') or ''
        if not found:
            state = STATE_MISSING
            missing.append(item)
        elif len(found) > 1:
            state = STATE_AMBIGUOUS
            ambiguous_count += 1
            warning_list.append(f'{len(found)} are named {said}: all of them are taken ({", ".join(one["logical"] for one in found[:6])})')
        else:
            state = STATE_MATCHED
        for entry in found:
            if entry['logical'] not in seen:
                seen.add(entry['logical'])
                logical_list.append(entry['logical'])
        out_list.append({**item, 'state': state, 'matchList': [entry['logical'] for entry in found]})
    if missing:
        shown = ', '.join((one.get('logical') or one.get('name') or '') for one in missing[:8])
        warning_list.insert(0, f'{len(missing)} of its {len(out_list)} items are not found: {shown}' + (f' and {len(missing) - 8} more' if len(missing) > 8 else ''))
    return {'itemList': out_list, 'logicalList': logical_list, 'matchedCount': len(out_list) - len(missing), 'missingCount': len(missing),
            'ambiguousCount': ambiguous_count, 'missingList': missing, 'warningList': warning_list, 'isEmpty': not logical_list}
