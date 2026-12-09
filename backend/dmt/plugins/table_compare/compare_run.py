"""A comparison run (doc/dmt_impl_plugin_table_compare.md#a-run): the row comparison of the Migration
check, on the two tables of a comparison, and beside it the one thing a check does not ask: which rows
of the target no row of the source found.

    compare_spec(project, comparison)        -> (spec, problemList, noteList): the comparison compiled into
        what a batch runs (doc/chk_impl_action.md#the-spec). The action of the format is translated by
        the module that translates the format (check_input_import.py) and compiled by the resolver of the
        Migration check (check_plan.spec_of_anonymous: two database parameters, source and target, the
        tables the action carries as the tables of a plan). What cannot be compiled is refused in words
    compare_run(store, comparison, owner, is_wait)   -> the result begun (plugin_result.py)

**A row is judged by RowCompare** (dmt/check/check_action.py: prepare, then batch_run a batch at a time):
found by its id or by its key, held column by column through the rules. The two drivers are wrapped
(RecordingDriver) to remember the rows a batch read, so every outcome is kept with the values of both
its rows: a result is read later with no database at hand.

    set          a row of it                                            the check's outcome
    same         { id, targetId?, source, target }                       same
    different    { id, targetId, source, target, diff: [{ column, source, target, expected?, actual?, part? }] }   different
    source-only  { id, key?, source }                                    missing
    target-only  { id, key?, target, reason? }                           (none: found here)
    ambiguous    { id, key, source, targetIdList, targetCount }          ambiguous
    failed       { id, targetId?, source, target?, reason, cause, … }    failed (not judged)

**Only in the target** = the rows of the target (those its conditions keep) that no row of the source
read is the row of: by id, no source row has its id; by key, no source row has its key (a row of the
target whose key is empty is found by nobody, and says so). A source row its own conditions leave out
still has its row: the target row of a row not checked is not said to be alone. A comparison reading a
set of source rows (rowSet) asks nothing of the rest of the target: no row is said to be only there.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from dmt.check.check_action import ACTION_KIND_BY_ID, RowNotJudged, count_add, count_empty, key_shown, key_text_of, steps_apply
from dmt.check_input.input_format import SIDE_LIST
from dmt.core.error import DmtError, invalid
from dmt.etl import filter_eval
from dmt.plugins.plugin_resource import database_driver, database_table, resource_resolve
from dmt.plugins.plugin_result import Job
from dmt.plugins.table_compare.compare_store import CompareStore, action_resource, comparison_problem_list, name_shown
from dmt.run.id_range import SCAN_PAGE_SIZE

# the outcome of the check a row had, as the set of rows of a result it goes into
SET_BY_OUTCOME = {'same': 'same', 'different': 'different', 'missing': 'source-only', 'ambiguous': 'ambiguous', 'failed': 'failed'}
REASON_KEY_EMPTY = 'its key is empty: no row of the source can be its row'
TABLE_FILL_KEY_LIST = ('entitySet', 'primaryId', 'primaryName')


class RecordingDriver:
    """A driver that remembers the rows of one table it answered with the columns a batch reads (watch),
    by id, until they are taken (rows_take): what a batch read, kept with what became of each row.
    Anything else read through it (the ids scanned to cut batches, the keys of the target, the records
    lookups refer to) is not a row of the comparison and is not remembered. Everything else is the driver's own"""

    def __init__(self, driver, table: dict, read_list: List[dict]):
        self._driver = driver
        self._logical = table['logical']
        self._primary = table['primaryId']
        self._read_list = read_list
        self._row_by: Dict[str, dict] = {}

    def __getattr__(self, name: str):
        return getattr(self._driver, name)

    def _keep(self, table: dict, row_list, column_list) -> None:
        if table.get('logical') != self._logical or column_list != self._read_list:
            return
        for row in row_list:
            if row.get(self._primary) is not None:
                self._row_by[str(row[self._primary]).lower()] = row

    def row_page(self, table, column_list, after, page_size, lo=None, hi=None):
        row_list = self._driver.row_page(table, column_list, after, page_size, lo, hi)
        self._keep(table, row_list, column_list)
        return row_list

    def row_get_many(self, table, rid_list, column_list):
        found = self._driver.row_get_many(table, rid_list, column_list)
        self._keep(table, found.values(), column_list)
        return found

    def rows_take(self) -> Dict[str, dict]:
        """the rows remembered, and forgotten"""
        out, self._row_by = self._row_by, {}
        return out


def compare_spec(project, comparison: dict) -> Tuple[dict, List[dict], List[str]]:
    """the comparison compiled: (its spec, the problems the resolver said, what the translation left out).
    Refused in words when a side has no database here or no table, or the comparison says something wrongly"""
    from dmt.check.check_input_import import action_translate, table_definition_of
    from dmt.check.check_plan import spec_of_anonymous
    from dmt.plan.plan_table import table_new
    blocking = next((one for one in comparison_problem_list(project, comparison) if one['level'] == 'error' and one['code'].startswith(('database-', 'table-none'))), None)
    if blocking:
        raise invalid(f'the comparison cannot be run: {blocking["message"]}')
    action = action_resource(comparison)
    database = {side: resource_resolve(project, comparison['database'][side]) for side in SIDE_LIST}
    table_list: List[dict] = []
    choice_list: List[dict] = []
    table_id: Dict[Tuple[str, str], str] = {}
    for side in SIDE_LIST:
        said = action.get(side) or {}
        for index, table in enumerate([said['table'], *(said.get('referredList') or [])]):
            if (side, table['logical']) in table_id:
                continue
            definition = table_definition_of(table)
            # what a table written by hand does not say of how it is read, taken from the database as read
            read = database_table(project, comparison['database'][side], table['logical']) if any(not definition.get(key) for key in TABLE_FILL_KEY_LIST) else None
            for key in TABLE_FILL_KEY_LIST:
                if not definition.get(key) and (read or {}).get(key):
                    definition[key] = read[key]
            made = table_new(side, definition, {'kind': 'new'})
            table_id[(side, table['logical'])] = made['id']
            table_list.append(made)
        choice_list.extend({**copy.deepcopy(choice), 'param': side} for choice in said.get('choiceList') or [])
    note_list: List[str] = []
    tool_action = action_translate(action, table_id, note_list)
    if not tool_action:
        raise invalid('the comparison cannot be run: ' + (note_list[-1] if note_list else 'its tables are not chosen'))
    tool_action['name'] = name_shown(comparison)
    # the rows of the target only, found from the ids or keys the source rows read (_target_only): a row found by an
    # expression (doc/chk_impl_action.md#how-a-row-finds-its-row) is not offered here yet, said rather than judged wrongly
    if ((tool_action.get('identify') or {}).get('by')) == 'expression':
        raise invalid('the comparison cannot be run: a table comparison finds a row by its id or by a key of columns; an expression of pairs of columns is the migration check\'s alone for now')
    spec, _param_list, resolver = spec_of_anonymous(project, {
        'paramList': [{'id': side, 'type': 'database', 'database': database[side]['id'], 'label': database[side]['name']} for side in SIDE_LIST],
        'tableList': table_list, 'choiceList': choice_list, 'action': tool_action})
    for side, read_key in (('source', 'readSource'), ('target', 'readTarget')):
        table = spec[side]['table']
        if not table.get('primaryId'):
            raise invalid(f'the comparison cannot be run: the {side} table {table["logical"]} says no primary id, and its database was not read to say it (read the table on the page of its database)')
        # the primary name of a row is read with it, compared or not: what a person knows a row by
        name = table.get('primaryName')
        definition = next((one for one in table_list if one['id'] == table_id[(side, table['logical'])]), None)
        column_by = {column['logical']: column for column in (definition['versionList'][-1]['definition'].get('columnList') or [])} if definition else {}
        if name and name in column_by and column_by[name].get('isValidForRead') is not False and all(one['logical'] != name for one in spec[read_key]):
            spec[read_key].append({'logical': name, 'isLookup': False})
    return spec, list(resolver.problem_list), note_list


def spec_said(spec: dict) -> dict:
    """what a result keeps of the spec it ran: how rows were found, the columns compared and left out"""
    return {'identify': {'by': spec['identify']['by'], **({'columnList': [{key: one.get(key) for key in ('source', 'target') if one.get(key)} for one in spec['identify'].get('columnList') or []]}
                                                           if spec['identify']['by'] == 'key' else {})},
            'filterText': spec.get('filterText') or '', 'targetFilterText': spec.get('targetFilterText') or '',
            **({'rowSetText': spec['rowSetText']} if spec.get('rowSetText') else {}),
            'columnList': [{key: column.get(key) for key in ('id', 'source', 'target', 'compare', 'judge', 'label') if column.get(key) is not None} for column in spec.get('columnList') or []],
            'leftOutList': list(spec.get('leftOutList') or []), 'noteList': list(spec.get('noteList') or []),
            'readSource': [one['logical'] for one in spec.get('readSource') or []], 'readTarget': [one['logical'] for one in spec.get('readTarget') or []]}


def _source_key(spec: dict, row: dict) -> Optional[str]:
    """the key of a source row, as it is looked for among the keys of the target; None when it has none"""
    try:
        return key_text_of([steps_apply(row.get(one['source']), one.get('stepList') or [], row, one['source']) for one in spec['identify']['columnList']])
    except RowNotJudged:
        return None


def compare_work(project, comparison: dict, spec: dict, job: Job) -> dict:
    """the run itself: every batch of the source judged, then the rows of the target nobody found"""
    kind = ACTION_KIND_BY_ID[spec['kind']]
    is_by_key = spec['identify']['by'] == 'key'
    source_table, target_table = spec['source']['table'], spec['target']['table']
    source = RecordingDriver(database_driver(project, comparison['database']['source']), source_table, spec['readSource'])
    try:
        target = RecordingDriver(database_driver(project, comparison['database']['target']), target_table, spec['readTarget'])
    except Exception:
        source.close()
        raise
    count = {**count_empty(), 'sourceOnly': 0, 'targetOnly': 0, 'targetRead': 0, 'targetFiltered': 0}
    column_diff: Dict[str, int] = {}
    # what of the source was read, whatever became of it: the ids (rows found by id) or the keys (by key)
    seen_source: set = set()
    try:
        env = {'source': source, 'target': target, 'pageSize': 500, 'cancel_check': job.cancel_check}
        job.progress({'text': 'cutting the source table into batches'}, is_forced=True)
        prepared = kind.prepare(spec, env)
        env['prepared'] = prepared
        source.rows_take()
        target.rows_take()
        batch_list = prepared['batchList']
        for index, batch in enumerate(batch_list):
            job.cancel_check()
            result, outcome_list = kind.batch_run(spec, batch, env)
            source_by, target_by = source.rows_take(), target.rows_take()
            for rid, row in source_by.items():
                seen_source.add(_source_key(spec, row) if is_by_key else rid)
            for one in outcome_list:
                target_id = str(one.get('targetId') or ('' if is_by_key or one['outcome'] == 'missing' else one['id'])).lower()
                line = {**one, 'source': source_by.get(str(one['id']).lower())}
                if target_id and one['outcome'] in ('same', 'different', 'failed'):
                    line['targetId'] = target_id
                    line['target'] = target_by.get(target_id)
                del line['outcome']
                job.row_set(SET_BY_OUTCOME[one['outcome']]).append({key: value for key, value in line.items() if value is not None})
            count_add(count, result.get('count'))
            for column, number in (result.get('columnDiff') or {}).items():
                column_diff[column] = column_diff.get(column, 0) + number
            job.progress({'text': 'comparing rows', 'done': index + 1, 'total': len(batch_list), 'count': _count_said(count)})
        count['sourceOnly'] = count.pop('missing', 0)
        if not spec.get('rowSet'):
            _target_only(spec, target, is_by_key, seen_source, count, job)
        return {'count': _count_said(count), 'rowCount': prepared.get('rowCount'), 'columnDiffList': sorted(({'column': column, 'count': number} for column, number in column_diff.items()), key=lambda one: -one['count']),
                **({'keyIndex': {key: prepared['keyIndex'].get(key) for key in ('rowCount', 'emptyCount', 'duplicateCount')}} if prepared.get('keyIndex') else {}),
                'isClean': not any(count.get(key) for key in ('different', 'sourceOnly', 'targetOnly', 'ambiguous', 'failed'))}
    finally:
        for driver in (source, target):
            try:
                driver.close()
            except Exception:
                pass


def _count_said(count: dict) -> dict:
    out = dict(count)
    if 'missing' in out:
        out['sourceOnly'] = out.pop('missing')
    return out


def _target_only(spec: dict, target: RecordingDriver, is_by_key: bool, seen_source: set, count: dict, job: Job) -> None:
    """the rows of the target, read whole in the order of their ids: those its conditions keep that no
    source row read is the row of go into the set target-only"""
    table = spec['target']['table']
    primary = table['primaryId']
    key_list = spec['identify'].get('columnList') or [] if is_by_key else []
    read = list(spec.get('readTarget') or [])
    named = {one['logical'] for one in read}
    read += [{'logical': one['target'], 'isLookup': bool(one.get('isTargetLookup'))} for one in key_list if one['target'] not in named]
    row_set = job.row_set('target-only')
    after = None
    while True:
        job.cancel_check()
        page = target._driver.row_page(table, read, after, SCAN_PAGE_SIZE)
        for row in page:
            count['targetRead'] += 1
            rid = str(row[primary]).lower()
            if not filter_eval(spec.get('targetFilter'), row, spec.get('targetFilterTypeByColumn')):
                count['targetFiltered'] += 1
                continue
            if is_by_key:
                key = key_text_of([row.get(one['target']) for one in key_list])
                if key is not None and key in seen_source:
                    continue
                row_set.append({'id': rid, 'target': row, **({'key': key_shown(key)} if key is not None else {'reason': REASON_KEY_EMPTY})})
            elif rid not in seen_source:
                row_set.append({'id': rid, 'target': row})
            else:
                continue
            count['targetOnly'] += 1
        job.progress({'text': 'reading the target table', 'done': count['targetRead'], 'count': _count_said(count)})
        if len(page) < SCAN_PAGE_SIZE:
            return
        after = page[-1][primary]


def compare_run(store: CompareStore, comparison: dict, owner: str = '', is_wait: bool = False) -> dict:
    """a run begun: the comparison frozen into a result, its rows judged beside the call"""
    project = store.instance.project
    if comparison.get('problem'):
        raise invalid(f'{comparison["problem"]}: put its file right first')
    try:
        spec, problem_list, note_list = compare_spec(project, comparison)
    except DmtError as error:
        raise invalid(error.message if error.message.startswith('the comparison cannot be run') else f'the comparison cannot be run: {error.message}')
    database = {side: resource_resolve(project, comparison['database'][side]) for side in SIDE_LIST}
    frozen = {key: copy.deepcopy(comparison[key]) for key in ('name', 'description', 'database', 'action') if comparison.get(key) is not None}
    result = store.result.create({
        'owner': owner, 'name': name_shown(comparison) or 'Comparison', 'comparison': frozen,
        'database': {side: {'type': 'database', 'id': database[side]['id'], 'name': database[side]['name']} for side in SIDE_LIST},
        'table': {side: {'logical': spec[side]['table']['logical'], 'name': spec[side]['table'].get('name') or '', 'primaryId': spec[side]['table']['primaryId'],
                         **({'primaryName': spec[side]['table']['primaryName']} if spec[side]['table'].get('primaryName') else {})} for side in SIDE_LIST},
        'spec': spec_said(spec), 'problemList': [one for one in problem_list if one.get('level') != 'error'], 'noteList': note_list, 'count': {}})
    if owner:
        store.result.prune(owner, keep_id=result['id'])
    return store.result.job_start(result['id'], lambda job: compare_work(project, comparison, spec, job), is_wait)
