"""The tables of a plan (doc/dmt_core_plan.md#the-tables-of-a-plan), whatever kind of plan it is: **what a
plan works on is a table of its own**, never a table of a database. A check plan checks its tables, a
migration plan migrates from its source tables into its target tables. A table is copied into the plan
once, from wherever it was (a reading of a database: a scan; a table of another plan; another table of
the plan; a file; or written new), says where it came from and follows none of it. It is **assumed to be
in a database parameter of the plan**: the database the parameter is bound to is where its rows are read
(or written) when the plan runs, whether that database has it yet or not (a table a migration will make
is checked by a plan written before it is made). It is changed in the plan, and kept in versions.

    table        { id, param, note?, from, versionList: [version] }
    version      { number, time, note?, definition }          numbered by its place: 1, 2, ...
    definition   a table in the neutral form of a reading (dmt/schema/snapshot_format.py):
                 { logical, name, entitySet?, primaryId?, primaryName?, isCustom?, isIntersect?,
                   columnList: [{ logical, name, type, choice?, targetList?, ... }], keyList? }
    from         where it came from, said and never followed:
                 { kind: reading, database, databaseName, param?, table, item?, versionId?, timeRead?, time }
                 { kind: mig-plan, plan, planName, table, tableName, version, time }   a table of a
                                                          migration plan, as its head version holds it
                 { kind: table, table, tableName, version, time }   another table of the plan
                 { kind: file, file?, time } | { kind: new, time }

**Only the latest version of a table is changed**; the others are kept as they were, so whoever reads
one (an action of a check, a table map of a migration) reads what it was written against. A user names a
table and a version of it ({ table, version }); moved to another version or another table, what it
expects of its columns is held against what it reads then (dmt/plan/plan_depend.py), and what differs is
an abnormality a person processes. **A table is held against its database as read**, each time the plan
is resolved, as an expectation by its logical name: not there (not made yet, or not read since), or
there with other columns, is said (table_difference), and nothing is left out for it.

Start reading at table_new and table_difference; PlanTableSet is what a resolver looks tables up in.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, Iterable, List, Optional

from dmt.plan.plan_depend import column_change_list, column_expect_of
from dmt.core.error import invalid, not_found
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, TYPE_LABEL_BY_TYPE
from dmt.util.ids import id_new, time_now

FROM_KIND_LIST = ['reading', 'mig-plan', 'table', 'file', 'new']
LOGICAL_REGEX = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,127}$')
# what a table says of itself besides its columns, and what of it is held against the database as read
TABLE_KEY_LIST = ('logical', 'name', 'entitySet', 'primaryId', 'primaryName', 'isCustom', 'isIntersect')
TABLE_KEY_COMPARED = ('entitySet', 'primaryId')
# what a column says of itself: the keys a person changes in the plan
COLUMN_KEY_LIST = ('logical', 'name', 'type', 'choice', 'targetList', 'isRequired', 'maxLength', 'isValidForCreate', 'isValidForUpdate', 'navigation')
TYPE_LIST = list(TYPE_LABEL_BY_TYPE)


# ---------- a definition

def definition_of(table: dict) -> dict:
    """a table as a plan keeps it: a copy of a table in the neutral form, its keys in their places"""
    table = copy.deepcopy(table or {})
    out: Dict[str, Any] = {key: table[key] for key in TABLE_KEY_LIST if table.get(key) not in (None, '')}
    out['columnList'] = [column_of(one) for one in table.get('columnList') or [] if isinstance(one, dict) and one.get('logical')]
    if table.get('keyList'):
        out['keyList'] = copy.deepcopy(table['keyList'])
    # whatever else a reading says of the table (its relationships, its counts) stays with it
    for key, value in table.items():
        if key not in out and key not in ('columnList', 'keyList', 'localFrom') and value is not None:
            out[key] = value
    return out


def column_of(column: dict) -> dict:
    out = {key: copy.deepcopy(column[key]) for key in COLUMN_KEY_LIST if column.get(key) not in (None, '', [])}
    for key, value in column.items():
        if key not in out and value is not None and key not in COLUMN_KEY_LIST:
            out[key] = copy.deepcopy(value)
    return out


def column_check(column: Any) -> dict:
    """a column as a person may write it into a table of the plan: refused otherwise"""
    if not isinstance(column, dict):
        raise invalid('a column is { logical, name, type, choice?, targetList? }')
    logical = str(column.get('logical') or '').strip()
    if not LOGICAL_REGEX.match(logical):
        raise invalid('the logical name of a column is letters, digits and "_", starting with a letter or "_"')
    kind = str(column.get('type') or '')
    if kind not in TYPE_LIST:
        raise invalid(f'the type of a column is one of {", ".join(TYPE_LIST)}')
    out = column_of({**column, 'logical': logical, 'type': kind, 'name': str(column.get('name') or '').strip()})
    if kind not in CHOICE_TYPE_SET:
        out.pop('choice', None)
    elif out.get('choice'):
        out['choice'] = str(out['choice'])
    if kind not in LOOKUP_TYPE_SET:
        out.pop('targetList', None)
    elif out.get('targetList') is not None:
        if not isinstance(out['targetList'], list) or not all(isinstance(one, str) and one for one in out['targetList']):
            raise invalid('the tables a lookup refers to are a list of logical names')
    return out


def definition_check(definition: Any) -> dict:
    """a definition as it may be written: a logical name, columns of names of their own"""
    if not isinstance(definition, dict):
        raise invalid('a table is { logical, name, columnList, entitySet?, primaryId?, primaryName? }')
    logical = str(definition.get('logical') or '').strip()
    if not LOGICAL_REGEX.match(logical):
        raise invalid('the logical name of a table is letters, digits and "_", starting with a letter or "_"')
    out = definition_of({**definition, 'logical': logical})
    out['columnList'] = [column_check(one) for one in definition.get('columnList') or []]
    seen = set()
    for one in out['columnList']:
        if one['logical'] in seen:
            raise invalid(f'the table {logical} names the column {one["logical"]} twice')
        seen.add(one['logical'])
    return out


def choice_used_of(definition: Optional[dict]) -> List[str]:
    """the option sets the columns of a table use"""
    return sorted({str(one['choice']) for one in (definition or {}).get('columnList') or [] if one.get('choice')})


def referred_of(definition: Optional[dict]) -> List[str]:
    """the tables the lookups of a table refer to"""
    return sorted({name for one in (definition or {}).get('columnList') or [] for name in one.get('targetList') or []})


# ---------- a table and its versions

def table_new(param: str, definition: dict, from_said: Optional[dict] = None, note: str = '', table_id: str = '') -> dict:
    """a table of the plan made: its first version the definition given, assumed to be in a database
    parameter of the plan"""
    said = dict(from_said or {'kind': 'new'})
    if said.get('kind') not in FROM_KIND_LIST:
        raise invalid(f'where a table came from is one of {FROM_KIND_LIST}')
    said.setdefault('time', time_now())
    return {'id': table_id or id_new(), 'param': str(param), **({'note': note} if note else {}), 'from': said,
            'versionList': [{'number': 1, 'time': said['time'], 'note': 'copied' if said['kind'] != 'new' else 'made', 'definition': definition_of(definition)}]}


def table_clean(table: Any) -> Optional[dict]:
    """a table as a document keeps it (None for what is no table): its versions numbered in order"""
    if not isinstance(table, dict) or not table.get('id'):
        return None
    out = {key: copy.deepcopy(value) for key, value in table.items() if value is not None and key != 'versionList'}
    out['param'] = str(table.get('param') or '')
    version_list = []
    for number, one in enumerate([one for one in table.get('versionList') or [] if isinstance(one, dict)], 1):
        version_list.append({**{key: value for key, value in one.items() if value is not None}, 'number': number, 'definition': definition_of(one.get('definition') or {})})
    out['versionList'] = version_list or [{'number': 1, 'time': time_now(), 'definition': {'logical': '', 'columnList': []}}]
    return out


def version_latest(table: dict) -> dict:
    return table['versionList'][-1]


def version_get(table: dict, number: Any) -> Optional[dict]:
    """a version of a table by its number (None: the latest)"""
    if number in (None, ''):
        return version_latest(table)
    try:
        wanted = int(str(number).lstrip('v'))
    except ValueError:
        return None
    return next((one for one in table['versionList'] if one['number'] == wanted), None)


def version_add(table: dict, definition: Optional[dict] = None, note: str = '', time: str = '') -> dict:
    """a new version of a table, the latest from then on: the definition given, or the latest one copied"""
    number = len(table['versionList']) + 1
    one = {'number': number, 'time': time or time_now(), **({'note': note} if note else {}), 'definition': definition_of(definition if definition is not None else version_latest(table)['definition'])}
    table['versionList'].append(one)
    return one


def table_label(table: dict, version: Optional[dict] = None) -> str:
    definition = (version or version_latest(table))['definition']
    return str(definition.get('name') or definition.get('logical') or table['id'])


# ---------- what a table is against its database as read

def table_difference(definition: dict, read: Optional[dict]) -> dict:
    """How a table of the plan differs from the table of its name in its database as read:

        { state: as-read | differs | not-read, columnAdded, columnRemoved, columnChanged, keyChanged }

    columnAdded: what the database has that the plan's table lacks; columnRemoved: what the plan's
    table has that the database lacks; columnChanged: [{ logical, changeList }] (its type, option set,
    tables referred to, as an expectation is held: plan_depend.column_change_list); keyChanged: the
    keys of the table that differ (its entity set, its id). A display name is renamed freely: never a
    difference"""
    if read is None:
        return {'state': 'not-read', 'columnAdded': [], 'columnRemoved': [], 'columnChanged': [], 'keyChanged': []}
    mine = {one['logical']: one for one in definition.get('columnList') or []}
    theirs = {one['logical']: one for one in read.get('columnList') or []}
    changed = []
    for logical in sorted(set(mine) & set(theirs)):
        change_list = column_change_list(column_expect_of(mine[logical]), theirs[logical])
        if change_list:
            changed.append({'logical': logical, 'changeList': change_list})
    key_changed = [{'key': key, 'expected': definition.get(key), 'found': read.get(key)} for key in TABLE_KEY_COMPARED
                   if definition.get(key) and read.get(key) and definition.get(key) != read.get(key)]
    out = {'columnAdded': sorted(set(theirs) - set(mine)), 'columnRemoved': sorted(set(mine) - set(theirs)), 'columnChanged': changed, 'keyChanged': key_changed}
    out['state'] = 'differs' if any(out.values()) else 'as-read'
    return out


def difference_text(found: dict) -> str:
    """a difference in a few words"""
    part = []
    if found.get('columnAdded'):
        part.append(f'{len(found["columnAdded"])} columns more there ({", ".join(found["columnAdded"][:3])}{"…" if len(found["columnAdded"]) > 3 else ""})')
    if found.get('columnRemoved'):
        part.append(f'{len(found["columnRemoved"])} columns it lacks ({", ".join(found["columnRemoved"][:3])}{"…" if len(found["columnRemoved"]) > 3 else ""})')
    if found.get('columnChanged'):
        part.append(f'{len(found["columnChanged"])} columns of another type ({", ".join(one["logical"] for one in found["columnChanged"][:3])}{"…" if len(found["columnChanged"]) > 3 else ""})')
    for one in found.get('keyChanged') or []:
        part.append(f'its {one["key"]} {one["found"]}, not {one["expected"]}')
    return '; '.join(part)


# ---------- the tables of a plan, looked up

class PlanTableSet:
    """the tables of a plan, by id, and the latest version of each by the parameter it is assumed to be in
    and its logical name (what a lookup referring to a table finds)"""

    def __init__(self, table_list: Iterable[dict]):
        self.table_list = [one for one in (table_clean(table) for table in table_list or []) if one]
        self.by_id = {one['id']: one for one in self.table_list}

    def get(self, table_id: str) -> Optional[dict]:
        return self.by_id.get(str(table_id or ''))

    def must(self, table_id: str) -> dict:
        found = self.get(table_id)
        if not found:
            raise not_found(f'the plan has no table {table_id}')
        return found

    def of_param(self, param: str) -> List[dict]:
        return [one for one in self.table_list if one['param'] == param]

    def find(self, param: str, logical: str) -> Optional[dict]:
        """the table of a parameter whose latest version has the logical name (the first made, when two do)"""
        return next((one for one in self.table_list if one['param'] == param and version_latest(one)['definition'].get('logical') == logical), None)

    def definition_list(self, param: str) -> List[dict]:
        """the latest definitions of the tables of a parameter, each saying which table of the plan it is"""
        return [{**version_latest(one)['definition'], 'tableId': one['id'], 'version': version_latest(one)['number']} for one in self.of_param(param)]
