"""Option sets derived from tables (doc/dmt_impl_suggest.md#option-sets-of-tables): the option sets the
columns of some tables use, the local ones, the global ones, or both. What an option set scope is
derived from a table scope by, and what a check plan takes as the option sets of concern of its
tables of concern.

A table and an option set are those of the neutral form (dmt/schema/snapshot_format.py): a column
names its option set (choice), an option set says whether it is global (isGlobal).
"""
from __future__ import annotations

from typing import Dict, Iterable, List

CHOICE_KIND_LIST = ['both', 'local', 'global']
CHOICE_KIND_DEFAULT = 'both'


def choice_kind_check(kind) -> str:
    from dmt.core.error import invalid
    kind = kind or CHOICE_KIND_DEFAULT
    if kind not in CHOICE_KIND_LIST:
        raise invalid(f'the option sets derived from tables are one of {CHOICE_KIND_LIST}')
    return kind


def choice_list_of_tables(table_list: Iterable[dict], choice_by_name: Dict[str, dict], kind: str = CHOICE_KIND_DEFAULT) -> dict:
    """the option sets the columns of these tables use, in the order they are met:

        { choiceList: [choice], unknownList: [{ name, table, column }] }

    kind: local (of one column), global (shared), both. unknownList: an option set a column names that
    was not read (the tables were read, the option sets not): it cannot be told local from global"""
    kind = choice_kind_check(kind)
    seen: Dict[str, dict] = {}
    unknown: List[dict] = []
    unknown_seen: set = set()
    for table in table_list:
        for column in table.get('columnList') or []:
            name = column.get('choice')
            if not name or name in seen or name in unknown_seen:
                continue
            choice = choice_by_name.get(name)
            if choice is None:
                unknown_seen.add(name)
                unknown.append({'name': name, 'table': table['logical'], 'column': column['logical']})
                continue
            is_global = bool(choice.get('isGlobal'))
            if kind == 'both' or (kind == 'global') == is_global:
                seen[name] = choice
    return {'choiceList': list(seen.values()), 'unknownList': unknown}
