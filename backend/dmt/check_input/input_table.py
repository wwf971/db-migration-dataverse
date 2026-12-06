"""Tables found and copied into a resource of the input tool (doc/chk_impl_input.md#tables-from-a-database):
the conveniences of writing an action, read from the databases of the input workspace (imported there
from files the Migration check wrote: a connection, a database with what was read of it).

    table_search     the tables of a database whose names hold the words typed: an autocomplete, nothing
                     kept of where a name came from
    side_take        one table with its columns and the option sets they use, as a side of an action
                     keeps it: copied once, saying where it came from and following none of it
    table_referred   a table a lookup refers to, for the columns of its records
    rule_propose     the columns of two tables matched and each pair compared the way its types call for:
                     the rules the Migration check proposes, in the form of the format
    choice_take      the option set of a column, for a mapping

**Nothing here binds a resource to a database**: what is taken is a copy in the form of the format
(input_format.py), and the database may be removed the moment after. A table never read is read from the
database then (when it is reached); read before, it is taken as it was read last (isLive: read it again).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional

from dmt.check_input.input_format import CHOICE_TYPE_SET, rule_check, table_check
from dmt.core.error import invalid, not_found
from dmt.core.resource import DatabaseStore
from dmt.schema.database_object import KIND_TABLE_LIST, DatabaseObject
from dmt.util.ids import time_now

SEARCH_LIMIT = 40
TABLE_KEY_LIST = ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')
COLUMN_KEY_LIST = ('logical', 'name', 'type', 'choice', 'targetList', 'isRequired', 'maxLength', 'isValidForRead')


def _norm(text: Any) -> str:
    return unicodedata.normalize('NFKC', str(text or '')).lower()


def table_search(project, database: str, text: str = '', limit: int = SEARCH_LIMIT) -> dict:
    """the tables of a database as its names were listed last, narrowed to those holding every word typed
    (in the logical name or the display name), those starting with the first word first:
    { database, databaseName, isListed, time, count, matchCount, tableList: [{ logical, name, isRead }] }.
    isListed false: its names were never read (scan them on the page of the database)"""
    record = DatabaseStore(project).get(database)
    known = DatabaseObject(project, record['id'])
    doc = known.name_list_get(KIND_TABLE_LIST) or {}
    reading = known.reading_active()
    read_time = reading.get('tableTime') or {}
    # the names listed, and the tables read whatever the list says (a database imported with its reading
    # may hold tables and no list of names)
    by_logical: Dict[str, dict] = {one['logical']: {'logical': one['logical'], 'name': one.get('name') or ''} for one in doc.get('itemList') or [] if one.get('logical')}
    for table in (reading.get('schema') or {}).get('tableList') or []:
        by_logical.setdefault(table['logical'], {'logical': table['logical'], 'name': table.get('name') or ''})
    word_list = [word for word in re.split(r'\s+', _norm(text).strip()) if word]
    found = []
    for one in by_logical.values():
        hay_logical, hay_name = _norm(one['logical']), _norm(one['name'])
        if all(word in hay_logical or word in hay_name for word in word_list):
            first = word_list[0] if word_list else ''
            rank = 0 if first and (hay_logical == first or hay_name == first) else 1 if first and (hay_logical.startswith(first) or hay_name.startswith(first)) else 2
            found.append((rank, one['logical'], one))
    found.sort(key=lambda entry: entry[:2])
    limit = max(1, min(int(limit or SEARCH_LIMIT), 500))
    return {'database': record['id'], 'databaseName': record.get('name') or record['id'], 'isListed': bool(doc.get('time')) or bool(by_logical), 'time': doc.get('time'),
            'count': len(by_logical), 'matchCount': len(found),
            'tableList': [{**one, 'isRead': one['logical'] in read_time} for _rank, _logical, one in found[:limit]]}


def table_of_reading(table: dict) -> dict:
    """a table of a reading as the format keeps it: its names and its columns, each with what the format says of a column"""
    out: Dict[str, Any] = {key: table[key] for key in TABLE_KEY_LIST if table.get(key) not in (None, '')}
    out['columnList'] = [{key: column[key] for key in COLUMN_KEY_LIST if column.get(key) not in (None, '', []) and not (key == 'isValidForRead' and column[key] is not False)}
                         for column in table.get('columnList') or [] if column.get('logical')]
    return table_check(out)


def choice_of_reading(choice: dict) -> dict:
    return {'name': choice['name'], **({'displayName': choice['displayName']} if choice.get('displayName') else {}), **({'isGlobal': bool(choice['isGlobal'])} if choice.get('isGlobal') is not None else {}),
            'optionList': [{'value': option.get('value'), 'label': str(option.get('label') or '')} for option in choice.get('optionList') or []]}


def side_take(project, database: str, table: str, is_live: bool = False) -> dict:
    """one table as a side of an action keeps it: { side: { table, choiceList, from }, timeRead, isLive }"""
    record = DatabaseStore(project).get(database)
    found = DatabaseObject(project, record['id']).table_read(str(table), bool(is_live))
    side = {'table': table_of_reading(found['table']),
            'from': {'kind': 'database', 'databaseName': record.get('name') or record['id'], 'time': str(found.get('timeRead') or time_now())}}
    choice_list = [choice_of_reading(one) for one in found.get('choiceList') or []]
    if choice_list:
        side['choiceList'] = choice_list
    return {'side': side, 'timeRead': found.get('timeRead'), 'isLive': bool(found.get('isLive'))}


def table_referred(project, database: str, table: str) -> dict:
    """a table a lookup refers to, in the form of the format: the columns of its records to pair"""
    record = DatabaseStore(project).get(database)
    found = DatabaseObject(project, record['id']).table_read(str(table), False)
    return {'table': table_of_reading(found['table'])}


def rule_propose(source_table: dict, target_table: dict, exclude_list: Optional[List[str]] = None) -> dict:
    """The rules of a pair of tables proposed from their columns: what the Migration check proposes for
    them (dmt/check/check_rule.py rule_list_propose: the columns matched by their names and types, each pair
    compared the way its types call for, what is left out said with why), each put in the form of the
    format. { ruleList, comparedCount, ignoredCount }"""
    from dmt.check.check_rule import rule_list_propose
    source, target = table_check(source_table, 'the source table'), table_check(target_table, 'the target table')
    if exclude_list is not None and (not isinstance(exclude_list, list) or any(not isinstance(one, str) for one in exclude_list)):
        raise invalid('the columns left out are a list of logical or display names')
    proposed = rule_list_propose(source, target, exclude_list)
    rule_list = [rule_check(rule) for rule in proposed]
    compared = sum(1 for rule in rule_list if rule['compare'] != 'ignore')
    return {'ruleList': rule_list, 'comparedCount': compared, 'ignoredCount': len(rule_list) - compared}


def choice_take(project, database: str, table: str, column: str) -> dict:
    """the option set of a column, as a side of a mapping keeps it: { choice, displayName?, table, column, optionList }"""
    record = DatabaseStore(project).get(database)
    found = DatabaseObject(project, record['id']).table_read(str(table), False)
    said = next((one for one in found['table'].get('columnList') or [] if one.get('logical') == column), None)
    if not said:
        raise not_found(f'{table} has no column {column}')
    if said.get('type') not in CHOICE_TYPE_SET or not said.get('choice'):
        raise invalid(f'{column} of {table} holds no option set')
    choice = next((one for one in found.get('choiceList') or [] if one['name'] == said['choice']), None)
    if not choice:
        raise not_found(f'the option set {said["choice"]} of {column} was not read with its table: read the table again')
    out = choice_of_reading(choice)
    return {'choice': out['name'], **({'displayName': out['displayName']} if out.get('displayName') else {}), 'table': str(table), 'column': str(column), 'optionList': out['optionList']}
