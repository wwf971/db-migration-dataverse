"""A table map of a migration plan (doc/dmt_core_mig_plan.md#table-maps): one source table of the plan
written into one target table of the plan, how a row is found there, how each column is processed.
Nothing here reads or writes a plan: dmt/mig/mig_plan.py keeps the maps in its document and resolves
them; this says what a map is, what it names, and what can be told of one from names and types.

    { id, name?, source: { table, version }, target?: { table, version },   tables of the plan
      isSkipped?, reason?,                       the whole table not migrated (移管対象外)
      match: guid | key | pair,                  how a row is found in the target
      matchColumnList: [{ source, target, stepList? }],                     its key (match key)
      write: create | none | associate,          what a write does
      columnList: [entry], note?, expect }       expect: written by the plan (dmt/plan/plan_depend.py)

    entry   { source?, target?, process: copy | choice | const | skip | undecided, stepList?,
              choiceMap? (a mapping of the plan, its key) | choiceMapInline? ({ optionList, onMissing }),
              value? (const), reason? (skip), note? }

A map names its tables by the plan's tables (id and version) and its columns by their logical names;
what it expects of them is kept with it (expect), so a map moved to another table or version, or a
column gone, is an abnormality of the plan, never an error.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Set

from dmt.core.error import conflict, invalid
from dmt.etl import step_check, step_list_column_list
from dmt.plan.plan_choice import ON_MISSING_LIST, choice_map_build, map_id_of, option_pair
from dmt.plan.plan_depend import SIDE_LIST
from dmt.plan.plan_take import side_check
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, SYSTEM_COLUMN_REASON, type_compatible
from dmt.util.ids import slug_from

PROCESS_LIST = ['copy', 'choice', 'const', 'skip', 'undecided']
MATCH_LIST = ['guid', 'key', 'pair']
WRITE_LIST = ['create', 'none', 'associate']
WRITE_BY_MATCH = {'guid': 'create', 'key': 'none', 'pair': 'associate'}
MAP_KEY_REGEX = re.compile(r'^[a-z0-9][a-z0-9_-]{0,127}$')


def entry_check(entry: Any) -> dict:
    """a column entry as it may be written: refused otherwise"""
    if not isinstance(entry, dict):
        raise invalid('a column entry is { source?, target?, process, stepList?, choiceMap?, choiceMapInline?, value?, reason?, note? }')
    entry = {key: value for key, value in entry.items() if value is not None}
    if entry.get('process') not in PROCESS_LIST:
        raise invalid(f'the process of a column is one of {PROCESS_LIST}')
    if not entry.get('source') and not entry.get('target'):
        raise invalid('a column entry names a source column, a target column, or both')
    if entry['process'] == 'const' and 'value' not in entry:
        raise invalid('a column of process const has a value')
    for step in entry.get('stepList') or []:
        problem = step_check(step)
        if problem:
            raise invalid(problem)
    if entry.get('choiceMapInline') is not None:
        inline = entry['choiceMapInline']
        if not isinstance(inline, dict):
            raise invalid('choiceMapInline is { optionList, onMissing }')
        if inline.get('onMissing', 'fail') not in ON_MISSING_LIST:
            raise invalid(f'onMissing is one of {ON_MISSING_LIST}')
    return entry


def map_check(data: Any) -> dict:
    """a table map as it may be written (its sides as plan_take.side_check says; the target may be not
    decided yet): refused otherwise"""
    if not isinstance(data, dict):
        raise invalid('a table map is { source, target?, isSkipped?, match, matchColumnList?, write?, columnList, note? }')
    out = {key: copy.deepcopy(value) for key, value in data.items() if value is not None and key not in ('source', 'target', 'expect', 'tableBySide')}
    out['source'] = side_check(data.get('source'), 'source', 'table map')
    if data.get('target'):
        out['target'] = side_check(data['target'], 'target', 'table map')
    match = out.get('match') or 'guid'
    if match not in MATCH_LIST:
        raise invalid(f'match is one of {MATCH_LIST}')
    out['match'] = match
    out['write'] = out.get('write') or WRITE_BY_MATCH[match]
    if out['write'] not in WRITE_LIST:
        raise invalid(f'write is one of {WRITE_LIST}')
    if match == 'key':
        for one in out.get('matchColumnList') or []:
            if not isinstance(one, dict) or not one.get('source') or not one.get('target'):
                raise invalid('a column of a match key names a source column and a target column: { source, target, stepList? }')
            for step in one.get('stepList') or []:
                problem = step_check(step)
                if problem:
                    raise invalid(problem)
    else:
        out.pop('matchColumnList', None)
    out['columnList'] = [entry_check(one) for one in data.get('columnList') or []]
    if 'isSkipped' in out:
        out['isSkipped'] = bool(out['isSkipped'])
    return out


def map_key_of(logical: str, taken: Set[str]) -> str:
    """the key of a map made for a source table: its logical name, made unique"""
    base = slug_from(str(logical or 'map').lower(), 'map')
    key, count = base, 2
    while key in taken:
        key, count = f'{base}-{count}', count + 1
    return key


# ---------- what a map names

def map_names(table_map: dict) -> Dict[str, Dict[str, Set[str]]]:
    """the columns a map names on each side, and where: { side: { column: { column | key } } }. column: an
    entry (left out without it), key: the match key (the map left out without it)"""
    out: Dict[str, Dict[str, Set[str]]] = {'source': {}, 'target': {}}

    def add(side: str, column: Optional[str], where: str) -> None:
        if column:
            out[side].setdefault(column, set()).add(where)
    for entry in table_map.get('columnList') or []:
        if entry.get('process') in ('skip', 'undecided') and not entry.get('target'):
            # a column not migrated is named, and needs nothing of the target
            add('source', entry.get('source'), 'column')
            continue
        add('source', entry.get('source'), 'column')
        add('target', entry.get('target'), 'column')
        for name in step_list_column_list(entry.get('stepList')):
            add('source', name, 'column')
    if (table_map.get('match') or 'guid') == 'key':
        for one in table_map.get('matchColumnList') or []:
            add('source', one.get('source'), 'key')
            add('target', one.get('target'), 'key')
            for name in step_list_column_list(one.get('stepList')):
                add('source', name, 'key')
    return out


def map_column_rename(table_map: dict, side: str, before: str, after: str) -> dict:
    """a map with every place it names a column of one side naming another: its entries (and the columns
    their steps read), its key. What was expected of the column goes with it"""
    out = copy.deepcopy(table_map)
    for entry in out.get('columnList') or []:
        if entry.get(side) == before:
            entry[side] = after
        if side == 'source' and entry.get('stepList'):
            entry['stepList'] = _step_list_rename(entry['stepList'], before, after)
    for one in out.get('matchColumnList') or []:
        if one.get(side) == before:
            one[side] = after
        if side == 'source' and one.get('stepList'):
            one['stepList'] = _step_list_rename(one['stepList'], before, after)
    expect = (out.get('expect') or {}).get(side) or {}
    if before in (expect.get('column') or {}):
        expect['column'].pop(before)
    return out


def _step_list_rename(step_list: List[dict], before: str, after: str) -> List[dict]:
    out = []
    for step in step_list:
        step = dict(step)
        if step.get('op') == 'format' and step.get('template'):
            step['template'] = str(step['template']).replace('{' + before + '}', '{' + after + '}')
        out.append(step)
    return out


def map_column_drop(table_map: dict, side: str, column: str) -> dict:
    """the entries of a map naming a column of one side taken out; a key naming it is not (it says how a
    row is found: changed in its own form)"""
    where = map_names(table_map).get(side, {}).get(column) or set()
    if 'key' in where:
        raise conflict(f'the column {column} is part of the match key of the table map {table_map.get("name") or table_map.get("id")}: change it in its form')
    out = copy.deepcopy(table_map)
    out['columnList'] = [entry for entry in out.get('columnList') or [] if entry.get(side) != column and column not in (step_list_column_list(entry.get('stepList')) if side == 'source' else [])]
    return out


# ---------- what the names tell

def map_propose(source: dict, target: Optional[dict], source_choice_by: Dict[str, dict], target_choice_by: Dict[str, dict],
                choice_map_by_source: Dict[str, str], choice_map_new: Dict[str, dict], param: Dict[str, str]) -> dict:
    """What can be told of a map of two tables from their names (a person decides the rest): how a row is
    found, and for each column of the source, the column of the same name and type of the target
    (copy), an option set column through a mapping (choice: a mapping of the plan for global option sets,
    made once and named by every column using it, choiceMap_new; a map of its own for a local one), the
    columns the platform writes itself skipped with the reason, the rest undecided. source, target: the
    definitions; param: { source, target } the parameters they are in. Answers { match, matchColumnList?,
    write, columnList }"""
    entry_list: List[dict] = []
    out: Dict[str, Any] = {'match': 'guid', 'columnList': entry_list}
    if source.get('isIntersect'):
        out['match'] = 'pair'
    elif source['logical'] == 'systemuser':
        out['match'] = 'key'
        out['matchColumnList'] = [{'source': 'domainname', 'target': 'domainname', 'stepList': [{'op': 'lower'}]}]
    out['write'] = WRITE_BY_MATCH[out['match']]
    target_column = {column['logical']: column for column in (target or {}).get('columnList') or []}
    for column in source.get('columnList') or []:
        logical = column['logical']
        entry: Dict[str, Any] = {'source': logical}
        if logical in SYSTEM_COLUMN_REASON:
            entry.update({'process': 'skip', 'reason': SYSTEM_COLUMN_REASON[logical]})
        elif logical == source.get('primaryId') and target:
            entry.update({'target': target.get('primaryId'), 'process': 'copy'})
        elif logical in target_column and type_compatible(column.get('type'), target_column[logical].get('type')):
            tcol = target_column[logical]
            entry['target'] = logical
            if column.get('type') in CHOICE_TYPE_SET and column.get('choice') and tcol.get('choice'):
                schoice = source_choice_by.get(column['choice'])
                tchoice = target_choice_by.get(tcol['choice'])
                entry['process'] = 'choice'
                if schoice and tchoice and schoice.get('isGlobal') and tchoice.get('isGlobal'):
                    map_id = choice_map_by_source.get(schoice['name'])
                    if not map_id:
                        map_id = map_id_of(schoice['name'])
                        choice_map_by_source[schoice['name']] = map_id
                        choice_map_new[map_id] = choice_map_build(schoice.get('displayName') or schoice['name'], schoice, tchoice, param.get('source', ''), param.get('target', ''))
                    entry['choiceMap'] = map_id
                elif schoice and tchoice:
                    entry['choiceMapInline'] = {'optionList': option_pair(schoice, tchoice), 'onMissing': 'fail'}
            else:
                entry['process'] = 'copy'
        else:
            entry['process'] = 'undecided'
        entry_list.append(entry)
    return out


def process_count_of(table_map: dict) -> Dict[str, int]:
    """how many columns of each process a map has"""
    count = {process: 0 for process in PROCESS_LIST}
    for entry in table_map.get('columnList') or []:
        process = entry.get('process') or 'undecided'
        count[process] = count.get(process, 0) + 1
    return count


def side_param_of(table_map: dict) -> Dict[str, str]:
    """not a table of the plan yet: the parameters its sides are taken from, as written"""
    return {side: str((table_map.get(side) or {}).get('param') or '') for side in SIDE_LIST}
