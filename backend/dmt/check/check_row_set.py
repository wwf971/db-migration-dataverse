"""A set of rows (doc/chk_impl_action.md#which-rows-are-checked): **which rows of the source an action
reads, given by their ids**, instead of every row of its table. One of the ways an action says which of
its rows are checked, beside the conditions of its filter: a set says which rows are read, the conditions
then keep or leave out each of them, as they do of the rows of a whole table. Of a row comparison alone
(a row count counts its two tables whole).

    rowSet   { idList: [id, ...],                    the ids of the rows of the source, each once
               from?: { kind: exec, exec, execName,   where it came from, said and never followed: the
                        outcomeList, time } }          rows of those outcomes an execution found
                                                      (dmt/check/check_derive.py), gathered across its batches

Written in an action like any other part of it: by a person (ids given), or by an execution derived from
another. When the table is about to be checked the set is cut into batches of its ids (id_list_cut of
dmt/run/id_range.py), and a batch reads its rows by their ids (Driver.row_get_many); a row the source no
longer has cannot be judged, and says so.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from dmt.core.error import invalid
from dmt.util.ids import guid_sort_key

# where a set came from: the rows of some outcomes of an execution (more kinds may follow: a file, a query)
ROW_SET_FROM_KIND_LIST = ['exec']
# the ids a view that is only read carries of a set (a frozen plan drawn): the set is whole in the document
# and in the spec
ROW_SET_SHOWN_MAX = 50
GUID_REGEX = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')


def row_id_of(text: Any) -> str:
    """an id as a set keeps it: trimmed, lowercased, without braces"""
    return str(text or '').strip().strip('{}').strip().lower()


def row_set_check(said: Any) -> dict:
    """a set of rows as it may be written: refused otherwise. Answers it with each id once, lowercased,
    in the order the database keeps ids"""
    if not isinstance(said, dict) or not isinstance(said.get('idList'), list):
        raise invalid('a set of rows is { idList: [the id of a row, ...], from? }')
    id_list = [row_id_of(one) for one in said['idList'] if row_id_of(one)]
    wrong = [one for one in id_list if not GUID_REGEX.match(one)]
    if wrong:
        raise invalid(f'{len(wrong)} of the ids of the set are not the id of a row (a GUID): {", ".join(wrong[:3])}{"…" if len(wrong) > 3 else ""}')
    if not id_list:
        raise invalid('a set of rows names at least one row, by its id')
    out: Dict[str, Any] = {'idList': sorted(dict.fromkeys(id_list), key=guid_sort_key)}
    origin = said.get('from')
    if origin:
        if not isinstance(origin, dict) or origin.get('kind') not in ROW_SET_FROM_KIND_LIST:
            raise invalid(f'where a set of rows came from is {{ kind: {" | ".join(ROW_SET_FROM_KIND_LIST)}, ... }}')
        out['from'] = {'kind': origin['kind'], **{key: str(origin[key]) for key in ('exec', 'execName', 'time') if origin.get(key)},
                       **({'outcomeList': [str(one) for one in origin['outcomeList']]} if isinstance(origin.get('outcomeList'), list) else {})}
    return out


def row_set_spec(row_set: dict) -> dict:
    """a set as a batch reads it: its ids, how many, where it came from"""
    return {'idList': list(row_set['idList']), 'count': len(row_set['idList']), **({'from': dict(row_set['from'])} if row_set.get('from') else {})}


def row_set_count(row_set: Optional[dict]) -> int:
    if not row_set:
        return 0
    return int(row_set['count']) if row_set.get('count') is not None else len(row_set.get('idList') or [])


def row_set_text(row_set: Optional[dict]) -> str:
    """a set in a few words: 'a set of 7 rows: the different, missing rows of Check execution 1'"""
    if not row_set:
        return ''
    count = row_set_count(row_set)
    text = f'a set of {count} row{"" if count == 1 else "s"}'
    origin = row_set.get('from') or {}
    if origin.get('kind') == 'exec':
        text += f': the {", ".join(origin.get("outcomeList") or []) or "chosen"} rows of {origin.get("execName") or origin.get("exec") or "an execution"}'
    return text


def row_set_shown(row_set: Optional[dict], shown_max: int = ROW_SET_SHOWN_MAX) -> Optional[dict]:
    """a set as a view that is only read carries it: its first ids, how many there are, whether some
    were cut (isCut). Never written back: a plan's own view carries its sets whole"""
    if not row_set:
        return row_set
    id_list = list(row_set.get('idList') or [])
    return {**{key: value for key, value in row_set.items() if key != 'idList'}, 'idList': id_list[:shown_max], 'count': row_set_count(row_set),
            **({'isCut': True} if len(id_list) > shown_max else {})}


def row_id_list_of(spec: dict) -> List[str]:
    return list((spec.get('rowSet') or {}).get('idList') or [])
