"""The check actions (doc/chk_impl_action.md): each a function of its parameters, with nothing kept
between two runs of it. An action is given what to check and how; it reads the two databases and
answers a receipt.

    row-compare   every row of a source table has its row in a target table, and the two are the same
    row-count     a source table and a target table hold as many rows

A kind is three functions of its compiled parameters (the spec: every name resolved, every rule a
pipeline; doc/chk_impl_action.md#the-spec):

    prepare(spec, env)           what is decided when the table is about to be checked: its batches
                                 (ranges of ids, cut by scanning the ids; or, of a set of rows, groups
                                 of its ids: dmt/run/id_range.py), and, for rows found by a key or by
                                 an expression, the index of the target (identify_index_of)
    batch_run(spec, batch, env)  one batch: its result (counts) and the outcome of every row
    receipt_finish(receipt)      what the counts mean: clean or not, in a sentence

    env   { source, target: drivers; pageSize; cancel_check(); prepared: what prepare answered; rowMax? }

Which rows of the source are read (source_pages): every row of the table, a range of ids a batch, or
the rows of a set given by their ids (dmt/check/check_row_set.py), a group of ids a batch; the
conditions of the filter then keep or leave out each row read, whichever way it was read.

Start reading at RowCompare.batch_run: a page of source rows filtered, their target rows found
(by id, by key or by an expression) and filtered, the records lookups refer to read, each pair judged
column by column (column_judge).

How a row is found is a query answering exactly one row of the target for each source row: none is
missing, several are ambiguous, a source row whose values it is asked with are empty cannot be judged.
A row found through an index (by key, by an expression) that is not the same keeps the values it was
looked for with, as the source holds them (keyValue); an ambiguous row has each of the first rows it
found judged against it as if it were its row (candidateList), so a person tells which one it should be
(doc/chk_impl_action.md#what-becomes-of-a-row). A row judged that is not the same keeps, beside what
differs, what its other compared columns hold on each side (same: row_same_list), so whoever reads it
sees its values and not only that they were equal; a row wholly the same keeps its ids alone.
By the same id it is the row of that id; by a key, the one row of the index of keys (key_index_build);
by an expression, the set its pairs of columns and their groups make of the index of each column
(identify_index_build, identify_by_expression, identify_set_eval).
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from dmt.driver.base import lookup_name_key
from dmt.etl import RowError, filter_eval, filter_is_empty, is_empty, step_list_apply, step_list_column_list, value_equal  # noqa: F401 (step_list_column_list: what others import of here)
from dmt.logic import logic_is_empty, logic_is_group, logic_leaf_list, logic_set_eval, logic_trace
from dmt.check.check_pipeline import pipeline_judge, pipeline_record_read
from dmt.check.check_row_set import row_set_count, row_set_text
from dmt.run.id_range import SCAN_PAGE_SIZE, id_list_cut, range_list_scan
from dmt.util.ids import time_now

RECEIPT_FORMAT = 'dmt.check-receipt/1'
# what became of a source row
OUTCOME_LIST = ['same', 'different', 'missing', 'ambiguous', 'failed']
# the outcomes that make a check not clean
OUTCOME_PROBLEM_LIST = ['different', 'missing', 'ambiguous', 'failed']
# read: the source rows read (of a set of rows: asked for, the source having them or not); filtered:
# those the conditions of the source leave out; filteredTarget: those whose row of the target the
# conditions of the target leave out; checked: the rest
COUNT_KEY_LIST = ['read', 'filtered', 'filteredTarget', 'checked', *OUTCOME_LIST]
KEY_SEPARATOR = '\u0001'
ID_GROUP_SIZE = 200
# how many of the rows an ambiguous row finds are kept by id and judged against it (targetIdList, candidateList)
CANDIDATE_MAX = 20
# why a row of a set is not judged when the source has it no more
REASON_ROW_GONE = 'not in the source any more: a row of the set it was given'
# why a row is not judged (`failed`), written into its outcome as `cause` beside `reason` and what the
# cause concerns (doc/chk_impl_action.md#a-row-not-judged)
CAUSE_KEY_NOT_MADE = 'key-not-made'          # a step of its key (or of a pair of its expression) refused the value: column, value, step
CAUSE_KEY_EMPTY = 'key-empty'                # a column of its key is empty (every source column of its expression): columnList
CAUSE_STEP_REFUSED = 'step-refused'          # a step of a compared column refused the value: column, side, value, step
CAUSE_RECORD_NOT_FOUND = 'record-not-found'  # a lookup compared by record refers to a record not there: column, side, record, table
CAUSE_ROW_GONE = 'row-gone'                  # a row of a set the source has no more
# the ways of finding a row that read the target first, when its table is about to be checked: an index
# of the values of its columns, kept beside the batches (the file key/{action}.json of an execution)
IDENTIFY_BY_INDEX = ('key', 'expression')


class RowNotJudged(RowError):
    """a row that cannot be judged, with what says why: written into its outcome (cause, column, ...)"""

    def __init__(self, message: str, **detail):
        super().__init__(message)
        self.detail = detail


def _shown_value(value: Any) -> Any:
    """a value as an outcome keeps it: as it is, a long text cut"""
    return value[:300] + '…' if isinstance(value, str) and len(value) > 300 else value


def steps_apply(value: Any, step_list: List[dict], row: dict, column: str, side: str = 'source', record_get: Optional[Callable[[dict, Any], Any]] = None, trace: Optional[list] = None) -> Any:
    """step_list_apply, saying which step refused which value (RowNotJudged: column, side, the value the
    step was given, the step). record_get(step, value): what the record a lookup refers to holds (a step of a
    comparison, dmt/check/check_pipeline.py); trace: the value after each step is added to it"""
    for index, step in enumerate(step_list or []):
        try:
            if step.get('op') == 'lookup' and record_get:
                value = None if is_empty(value) else record_get(step, value)
            else:
                value = step_list_apply(value, [step], row)
            if trace is not None:
                trace.append(value)
        except RowNotJudged:
            raise
        except RowError as error:
            raise RowNotJudged(str(error), cause=CAUSE_STEP_REFUSED, column=column, side=side, value=_shown_value(value),
                               step={'index': index, 'op': step.get('op'), **({'name': step['name']} if step.get('name') else {})}) from error
    return value


def count_empty() -> Dict[str, int]:
    return {key: 0 for key in COUNT_KEY_LIST}


def count_add(total: Dict[str, int], more: Optional[Dict[str, int]]) -> Dict[str, int]:
    for key, value in (more or {}).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total[key] = total.get(key, 0) + value
    return total


# ---------- judging a pair of rows

def column_judge(column: dict, source_row: dict, target_row: dict, record_by: Optional[Dict[Tuple[str, str], Dict[str, dict]]] = None) -> Optional[dict]:
    """one column of a pair of rows: None when it is the same (or not compared), else what differs:
    { column, source, expected?, target, actual?, part?, why?, as?, testList? } (the last three of a column
    compared by an expression: dmt/check/check_pipeline.py). A step refusing a value, or a record a lookup
    refers to not there, raises RowNotJudged (what says why).
    record_by: for a lookup compared by the records it refers to, those records read, by (column id,
    side) and id"""
    if column.get('judge') == 'ignore':
        return None
    if column.get('match'):
        return pipeline_judge(column, source_row, target_row, record_by or {})
    lookup = column.get('lookup') or {}
    name = column.get('target') or column.get('source')
    if lookup.get('by') == 'record':
        return _record_judge(column, lookup, name, source_row, target_row, record_by or {})
    if lookup.get('by') == 'name':
        expected = source_row.get(lookup_name_key(column['source']))
        actual = target_row.get(lookup_name_key(column['target']))
        return None if value_equal(expected, actual) else {'column': name, 'part': 'name', 'source': expected, 'target': actual}
    raw = source_row.get(column['source']) if column.get('source') else None
    expected = steps_apply(raw, column.get('stepList') or [], source_row, column.get('source') or name)
    actual_raw = target_row.get(column['target'])
    actual = steps_apply(actual_raw, column['targetStepList'], target_row, column['target'], 'target') if column.get('targetStepList') else actual_raw
    if not value_equal(expected, actual, column.get('kind') or ''):
        out = {'column': name, 'source': raw, 'target': actual_raw}
        if column.get('stepList'):
            out['expected'] = expected
        if column.get('targetStepList'):
            out['actual'] = actual
        return out
    if lookup.get('isNameChecked'):
        expected_name, actual_name = source_row.get(lookup_name_key(column['source'])), target_row.get(lookup_name_key(column['target']))
        if not value_equal(expected_name, actual_name):
            return {'column': name, 'part': 'name', 'source': expected_name, 'target': actual_name}
    return None


def _record_judge(column: dict, lookup: dict, name: str, source_row: dict, target_row: dict, record_by: Dict[Tuple[str, str], Dict[str, dict]]) -> Optional[dict]:
    """two lookups held together by the records they refer to: none on both sides is the same, one
    side alone is a difference, a record that is not where its lookup says cannot be judged"""
    source_id, target_id = source_row.get(column['source']), target_row.get(column['target'])
    if is_empty(source_id) and is_empty(target_id):
        return None
    if is_empty(source_id) or is_empty(target_id):
        return {'column': name, 'part': 'record', 'source': source_id, 'target': target_id}
    record = {}
    for side, rid in (('source', source_id), ('target', target_id)):
        record[side] = (record_by.get((column['id'], side)) or {}).get(str(rid).lower())
        if record[side] is None:
            table = lookup[f'{side}Table']['logical']
            raise RowNotJudged(f'the record {rid} the {side} refers to is not in {table}', cause=CAUSE_RECORD_NOT_FOUND, column=name, side=side, record=rid, table=table)
    trace = logic_trace(lookup['match'], lambda leaf: value_equal(record['source'].get(leaf['source']), record['target'].get(leaf['target']), leaf.get('kind') or ''))
    if trace['result']:
        return None
    # what differs: every pair of columns that is not the same, in the words of each side
    differ = [leaf for leaf in logic_leaf_list(lookup['match']) if not value_equal(record['source'].get(leaf['source']), record['target'].get(leaf['target']), leaf.get('kind') or '')]
    shown = differ or logic_leaf_list(lookup['match'])
    return {'column': name, 'part': 'record', 'source': source_id, 'target': target_id,
            'expected': ', '.join(f'{leaf["source"]}: {_shown(record["source"].get(leaf["source"]))}' for leaf in shown),
            'actual': ', '.join(f'{leaf["target"]}: {_shown(record["target"].get(leaf["target"]))}' for leaf in shown)}


def _shown(value: Any) -> str:
    return '—' if is_empty(value) else str(value)


def record_by_read(spec: dict, source, target, pair_list: List[Tuple[dict, dict]], cancel_check: Callable[[], None]) -> Dict[Tuple[str, str], Dict[str, dict]]:
    """the records the lookups of a page refer to, for the columns compared by them: read in groups,
    each side in the table its lookup refers to, only the columns the expression holds together"""
    out: Dict[Tuple[str, str], Dict[str, dict]] = {}
    for column in spec['columnList']:
        lookup = column.get('lookup') or {}
        if column.get('judge') != 'ignore' and column.get('recordRead'):
            pipeline_record_read(column, pair_list, out, lambda side, table, id_list, column_list: _row_get_many(source if side == 'source' else target, table, id_list, column_list, cancel_check))
            continue
        if column.get('judge') == 'ignore' or lookup.get('by') != 'record':
            continue
        for side, driver, at in (('source', source, 0), ('target', target, 1)):
            id_list = [str(pair[at].get(column[side])).lower() for pair in pair_list if not is_empty(pair[at].get(column[side]))]
            out[(column['id'], side)] = _row_get_many(driver, lookup[f'{side}Table'], id_list, lookup[f'{side}Read'], cancel_check)
    return out


def row_judge(spec: dict, source_row: dict, target_row: dict, record_by: Optional[Dict[Tuple[str, str], Dict[str, dict]]] = None) -> List[dict]:
    """every column of a pair of rows that differs"""
    out = []
    for column in spec['columnList']:
        try:
            found = column_judge(column, source_row, target_row, record_by)
        except RowNotJudged:
            raise
        except RowError as error:
            name = column.get('target') or column.get('source')
            raise RowNotJudged(str(error), cause=CAUSE_STEP_REFUSED, column=name, side='source', value=_shown_value(source_row.get(column.get('source')))) from error
        if found:
            # two rules of one column of the target: which of them it is
            if sum(1 for one in spec['columnList'] if (one.get('target') or one.get('source')) == found['column']) > 1:
                found['rule'] = column['id']
            out.append(found)
    return out


def row_same_list(spec: dict, source_row: dict, target_row: dict, diff: List[dict]) -> List[dict]:
    """what the compared columns of a pair of rows hold where they do not differ, as the rows hold it:
    [{ column, source, target, part?, rule? }] (part: name, of a lookup held by the name of its record;
    rule, as in a difference: which of two rules of one column). Kept beside the differences of a row
    that is not the same; a long text is cut as every value an outcome keeps"""
    out = []
    for column in spec['columnList']:
        if column.get('judge') == 'ignore':
            continue
        name = column.get('target') or column.get('source')
        is_twice = sum(1 for one in spec['columnList'] if (one.get('target') or one.get('source')) == name) > 1
        if any(one.get('column') == name and (not is_twice or one.get('rule') == column['id']) for one in diff):
            continue
        is_by_name = not column.get('match') and (column.get('lookup') or {}).get('by') == 'name'
        key_of = lookup_name_key if is_by_name else (lambda logical: logical)
        said = {'column': name,
                'source': _shown_value(source_row.get(key_of(column['source']))) if column.get('source') else None,
                'target': _shown_value(target_row.get(key_of(column['target']))) if column.get('target') else None}
        if is_by_name:
            said['part'] = 'name'
        if is_twice:
            said['rule'] = column['id']
        out.append(said)
    return out


def key_text_of(value_list: List[Any]) -> Optional[str]:
    """the key of a row as one text: each value as a text, trimmed, without case (as the database
    itself compares texts); None when a part of it is empty"""
    part_list = [str(value).strip().lower() for value in value_list if not is_empty(value)]
    if len(part_list) != len(value_list) or not all(part_list):
        return None
    return KEY_SEPARATOR.join(part_list)


def key_shown(key_text: Optional[str]) -> str:
    return ' · '.join(str(key_text or '').split(KEY_SEPARATOR))


# ---------- the kinds

class ActionKind:
    id = ''
    label = ''
    description = ''

    def prepare(self, spec: dict, env: dict) -> dict:
        return {'rowCount': None, 'batchList': [{'index': 0, 'count': 1, 'lo': None, 'hi': None}]}

    def batch_run(self, spec: dict, batch: dict, env: dict) -> Tuple[dict, List[dict]]:
        raise NotImplementedError

    def receipt_finish(self, receipt: dict) -> None:
        raise NotImplementedError


class RowCompare(ActionKind):
    id = 'row-compare'
    label = 'Rows compared'
    description = 'Every row of the source table has its row in the target table, and the two are the same, column by column.'

    def prepare(self, spec: dict, env: dict) -> dict:
        """the batches of the source table, cut by scanning its ids; for rows found by a key or by an
        expression, the index of every row of the target"""
        cut = source_cut(spec, env)
        out = {'rowCount': cut['rowCount'], 'batchList': cut['rangeList']}
        if identify_reads_target(spec):
            out['keyIndex'] = identify_index_of(spec, env['target'], env.get('cancel_check'))
        return out

    def batch_run(self, spec: dict, batch: dict, env: dict) -> Tuple[dict, List[dict]]:
        source, target = env['source'], env['target']
        cancel_check: Callable[[], None] = env.get('cancel_check') or (lambda: None)
        target_table = spec['target']['table']
        pid_source = spec['source']['table']['primaryId']
        page_size = max(1, int(env.get('pageSize') or 500))
        row_max = env.get('rowMax')
        by = spec['identify']['by']
        is_by_index = identify_reads_target(spec)
        key_column = key_column_list(spec)
        key_index = (env.get('prepared') or {}).get('keyIndex') or {}
        count, column_diff = count_empty(), {}
        outcome_list: List[dict] = []
        time_start = time_now()
        for row_list, gone_list in source_pages(spec, batch, source, page_size, row_max, cancel_check):
            # a row of a set the source has no more: asked for, and not judged
            count['read'] += len(row_list) + len(gone_list)
            outcome_list.extend({'id': rid, 'outcome': 'failed', 'reason': REASON_ROW_GONE, 'cause': CAUSE_ROW_GONE} for rid in gone_list)
            kept_list = [row for row in row_list if filter_eval(spec.get('filter'), row, spec.get('filterTypeByColumn'))]
            count['filtered'] += len(row_list) - len(kept_list)
            # the target row of each: by its id, or through the index of the target (by key, by an expression)
            pending: List[Tuple[dict, str, Optional[str]]] = []
            ambiguous: List[Tuple[dict, dict]] = []
            for row in kept_list:
                rid = str(row[pid_source]).lower()
                if not is_by_index:
                    pending.append((row, rid, rid))
                    continue
                found = identify_by_key(spec, row, key_index.get('idListByKey') or {}) if by == 'key' else identify_by_expression(spec, row, key_index)
                if found.get('outcome'):
                    said = {'id': rid, **found, 'keyValue': key_value_of(key_column, row)}
                    outcome_list.append(said)
                    if said['outcome'] == 'ambiguous':
                        ambiguous.append((row, said))
                else:
                    pending.append((row, rid, found['targetId']))
            # the rows found, and those an ambiguous row found (read with them)
            target_by = _row_get_many(target, target_table, [tid for _, _, tid in pending] + [tid for _, said in ambiguous for tid in said['targetIdList']], spec['readTarget'], cancel_check)
            # the conditions of the target: a row found that they leave out is not checked (a row not
            # found at all is still missing: nothing of it is there to leave out)
            judged: List[Tuple[dict, str, Optional[str], dict]] = []
            for row, rid, tid in pending:
                target_row = target_by.get(tid)
                if target_row is None:
                    outcome_list.append({'id': rid, 'outcome': 'missing', **({'targetId': tid, 'keyValue': key_value_of(key_column, row)} if is_by_index else {})})
                elif not filter_eval(spec.get('targetFilter'), target_row, spec.get('targetFilterTypeByColumn')):
                    count['filteredTarget'] += 1
                else:
                    judged.append((row, rid, tid, target_row))
            candidate_pair = [(row, target_by[tid]) for row, said in ambiguous for tid in said['targetIdList'] if tid in target_by]
            record_by = record_by_read(spec, source, target, [(row, target_row) for row, _, _, target_row in judged] + candidate_pair, cancel_check)
            for row, said in ambiguous:
                said['candidateList'] = [candidate_judge(spec, row, tid, target_by.get(tid), record_by) for tid in said['targetIdList']]
            for row, rid, tid, target_row in judged:
                key_said = {'keyValue': key_value_of(key_column, row)} if is_by_index else {}
                try:
                    diff = row_judge(spec, row, target_row, record_by)
                except RowNotJudged as error:
                    outcome_list.append({'id': rid, 'outcome': 'failed', 'targetId': tid, 'reason': f'{error.detail.get("column")}: {error}', **error.detail, **key_said})
                    continue
                if diff:
                    same = row_same_list(spec, row, target_row, diff)
                    outcome_list.append({'id': rid, 'outcome': 'different', 'targetId': tid, 'diff': diff, **({'same': same} if same else {}), **key_said})
                    for one in diff:
                        column_diff[one['column']] = column_diff.get(one['column'], 0) + 1
                else:
                    outcome_list.append({'id': rid, 'outcome': 'same', **({'targetId': tid} if is_by_index else {})})
        for one in outcome_list:
            count[one['outcome']] += 1
        count['checked'] = count['read'] - count['filtered'] - count['filteredTarget']
        return {'index': batch.get('index', 0), 'count': count, 'columnDiff': column_diff, 'timeStart': time_start, 'timeEnd': time_now()}, outcome_list

    def receipt_finish(self, receipt: dict) -> None:
        count = receipt['count']
        problem = sum(int(count.get(key) or 0) for key in OUTCOME_PROBLEM_LIST)
        receipt['isClean'] = receipt['state'] == 'done' and problem == 0
        part = [f'{count.get(key) or 0} {key}' for key in OUTCOME_LIST if count.get(key)]
        receipt['summary'] = (f'{count.get("checked") or 0} rows checked: ' + (', '.join(part) or 'none')) if receipt['state'] == 'done' else ''


# ---------- which rows of the source are read (doc/chk_impl_action.md#which-rows-are-checked)

def source_cut(spec: dict, env: dict) -> dict:
    """the batches of the rows of the source read, { rowCount, rangeList }: of every row of the table,
    ranges of ids cut by scanning its ids; of a set of rows, groups of its ids, nothing read"""
    batch_size = int(spec.get('batchSize') or 1000)
    if spec.get('rowSet'):
        return id_list_cut(spec['rowSet']['idList'], batch_size)
    table = spec['source']['table']
    return range_list_scan(lambda after, size: env['source'].row_page(table, [], after, size), table['primaryId'], batch_size, env.get('cancel_check'))


def source_pages(spec: dict, batch: dict, source, page_size: int, row_max: Optional[int], cancel_check: Callable[[], None]) -> Iterator[Tuple[List[dict], List[str]]]:
    """the rows of the source a batch reads, a page at a time: (the rows read, the ids of a set the source
    has no more). Of a range: the rows whose id lies in it, by a keyset scan in the order of the ids. Of
    a group of a set: the rows of its ids, asked by their ids. row_max: the first rows alone (a trial)"""
    table = spec['source']['table']
    if batch.get('idList') is not None:
        id_list = batch['idList'][:int(row_max)] if row_max else batch['idList']
        for start in range(0, len(id_list), page_size):
            cancel_check()
            wanted = id_list[start:start + page_size]
            found = _row_get_many(source, table, wanted, spec['readSource'], cancel_check)
            yield [found[rid] for rid in wanted if rid in found], [rid for rid in wanted if rid not in found]
        return
    last_id, read = None, 0
    while True:
        cancel_check()
        size = page_size if not row_max else max(1, min(page_size, int(row_max) - read))
        row_list = source.row_page(table, spec['readSource'], last_id, size, batch.get('lo'), batch.get('hi'))
        if not row_list:
            return
        read += len(row_list)
        yield row_list, []
        last_id = row_list[-1][table['primaryId']]
        if len(row_list) < size or (row_max and read >= int(row_max)):
            return


def identify_by_key(spec: dict, row: dict, key_index: Dict[str, List[str]]) -> dict:
    """the row of the target a source row is, by its key: { targetId }, or { outcome: missing |
    ambiguous | failed, ... } when it has none, several, or no key"""
    try:
        value_list = [steps_apply(row.get(one['source']), one.get('stepList') or [], row, one['source']) for one in spec['identify']['columnList']]
    except RowNotJudged as error:
        detail = {key: value for key, value in error.detail.items() if key != 'side'}
        return {'outcome': 'failed', 'reason': f'its key could not be made: {error}', **detail, 'cause': CAUSE_KEY_NOT_MADE}
    key = key_text_of(value_list)
    if key is None:
        empty = [one['source'] for one, value in zip(spec['identify']['columnList'], value_list) if is_empty(value)]
        return {'outcome': 'failed', 'reason': f'its key is empty: {", ".join(empty)}', 'cause': CAUSE_KEY_EMPTY, 'columnList': empty}
    id_list = key_index.get(key) or []
    if not id_list:
        return {'outcome': 'missing', 'key': key_shown(key)}
    if len(id_list) > 1:
        return {'outcome': 'ambiguous', 'key': key_shown(key), 'targetIdList': id_list[:CANDIDATE_MAX], 'targetCount': len(id_list)}
    return {'targetId': id_list[0]}


def key_index_build(spec: dict, target, cancel_check: Optional[Callable[[], None]] = None) -> dict:
    """the keys of every row of the target: { idListByKey: { key: [id, ...] }, rowCount, emptyCount,
    duplicateCount }. A key several rows have is the abnormality a source row of that key meets"""
    table = spec['target']['table']
    column_list = spec['identify']['columnList']
    read = [{'logical': one['target'], 'isLookup': bool(one.get('isTargetLookup'))} for one in column_list]
    id_list_by: Dict[str, List[str]] = {}
    row_count = empty_count = 0
    after = None
    while True:
        if cancel_check:
            cancel_check()
        page = target.row_page(table, read, after, SCAN_PAGE_SIZE)
        for row in page:
            row_count += 1
            key = key_text_of([row.get(one['target']) for one in column_list])
            if key is None:
                empty_count += 1
                continue
            id_list_by.setdefault(key, []).append(str(row[table['primaryId']]).lower())
        if len(page) < SCAN_PAGE_SIZE:
            break
        after = page[-1][table['primaryId']]
    return {'idListByKey': id_list_by, 'rowCount': row_count, 'emptyCount': empty_count,
            'duplicateCount': sum(1 for id_list in id_list_by.values() if len(id_list) > 1)}


def identify_reads_target(spec: dict) -> bool:
    """whether the rows of an action are found through an index of the target, read when its table is
    about to be checked (by key, by an expression), rather than by their ids"""
    return (spec.get('identify') or {}).get('by') in IDENTIFY_BY_INDEX


def identify_index_of(spec: dict, target, cancel_check: Optional[Callable[[], None]] = None) -> Optional[dict]:
    """the index of the target the rows of an action are found through: of its keys, or of the columns of its
    expression; None when they are found by their ids"""
    by = (spec.get('identify') or {}).get('by')
    if by == 'key':
        return key_index_build(spec, target, cancel_check)
    if by == 'expression':
        return identify_index_build(spec, target, cancel_check)
    return None


# ---------- rows found by an expression

def value_text_of(value: Any) -> Optional[str]:
    """one value as a key compares it: a text, trimmed, without case (an id of a lookup the same); None when empty"""
    return key_text_of([value])


def identify_index_build(spec: dict, target, cancel_check: Optional[Callable[[], None]] = None) -> dict:
    """For rows found by an expression: the values of every row of the target in each column its pairs name
    (compared as a key compares them, value_text_of), and the ids of every row (what a not holds of):

        { idListByValue: { column: { value: [id, ...] } }, idList, rowCount, emptyCount, duplicateCount }

    emptyCount: the rows with no value in any of the columns (found only under a not); duplicateCount: the
    values of all the columns together that several rows hold, which no expression of them tells apart.
    Lists, so it is written as it is (key/{action}.json); a batch reads it as sets (identify_index_sets)"""
    table = spec['target']['table']
    lookup_by: Dict[str, bool] = {}
    for one in spec['identify']['columnList']:
        lookup_by[one['target']] = lookup_by.get(one['target'], False) or bool(one.get('isTargetLookup'))
    column_list = list(lookup_by)
    read = [{'logical': column, 'isLookup': is_lookup} for column, is_lookup in lookup_by.items()]
    by_value: Dict[str, Dict[str, List[str]]] = {column: {} for column in column_list}
    id_list: List[str] = []
    seen: Dict[int, int] = {}
    row_count = empty_count = 0
    after = None
    while True:
        if cancel_check:
            cancel_check()
        page = target.row_page(table, read, after, SCAN_PAGE_SIZE)
        for row in page:
            row_count += 1
            tid = str(row[table['primaryId']]).lower()
            id_list.append(tid)
            text_list = [value_text_of(row.get(column)) for column in column_list]
            if all(text is None for text in text_list):
                empty_count += 1
                continue
            for column, text in zip(column_list, text_list):
                if text is not None:
                    by_value[column].setdefault(text, []).append(tid)
            whole = hash(tuple(text_list))
            seen[whole] = seen.get(whole, 0) + 1
        if len(page) < SCAN_PAGE_SIZE:
            break
        after = page[-1][table['primaryId']]
    return {'idListByValue': by_value, 'idList': id_list, 'rowCount': row_count, 'emptyCount': empty_count,
            'duplicateCount': sum(1 for count in seen.values() if count > 1)}


# the index of an expression as sets, made once from the lists it is written as and kept on it in their place
# (never written again: the prepare step writes the index before any batch reads it)
INDEX_SETS_KEY = '_setOf'


def identify_index_sets(index: dict) -> dict:
    """the index of an expression as sets: { byValue: { column: { value: {id} } }, all: {id} }. Made the first
    time it is asked for, the lists then let go of (what a batch reads alone is kept)"""
    found = index.get(INDEX_SETS_KEY)
    if found is None:
        found = {'byValue': {column: {value: set(id_list) for value, id_list in by.items()} for column, by in (index.pop('idListByValue', None) or {}).items()},
                 'all': set(index.pop('idList', None) or [])}
        index[INDEX_SETS_KEY] = found
    return found


def identify_index_ready(index: dict) -> dict:
    """an index as the batches read it: of an expression with its sets made, once (an execution makes them as
    it reads the index for its batches, under the lock of what they share)"""
    if 'idListByValue' in index:
        identify_index_sets(index)
    return index


def identify_set_eval(node: Any, leaf_set: Callable[[dict], set], universe: set) -> set:
    """the rows of the target an expression holds of: the logic module's evaluation over sets
    (dmt/logic logic_set_eval), never a second evaluator of and / or / not"""
    return logic_set_eval(node, leaf_set, universe)


def identify_by_expression(spec: dict, row: dict, index: dict) -> dict:
    """the row of the target a source row is, by the expression its rows are found by: { targetId }, or
    { outcome: missing | ambiguous | failed, ... } when it finds none, several, or its values are all empty.
    Each pair of columns holds of the target rows holding the source value, through its steps, in its target
    column; a pair whose source value is empty holds of none. index: identify_index_build"""
    expression = spec['identify']['expression']
    leaf_list = logic_leaf_list(expression)
    try:
        value_list = [steps_apply(row.get(one['source']), one.get('stepList') or [], row, one['source']) for one in leaf_list]
    except RowNotJudged as error:
        detail = {key: value for key, value in error.detail.items() if key != 'side'}
        return {'outcome': 'failed', 'reason': f'its key could not be made: {error}', **detail, 'cause': CAUSE_KEY_NOT_MADE}
    text_list = [value_text_of(value) for value in value_list]
    if all(text is None for text in text_list):
        empty = list(dict.fromkeys(one['source'] for one in leaf_list))
        return {'outcome': 'failed', 'reason': f'its key is empty: {", ".join(empty)}', 'cause': CAUSE_KEY_EMPTY, 'columnList': empty}
    sets = identify_index_sets(index)
    text_by = {id(leaf): text for leaf, text in zip(leaf_list, text_list)}
    nothing: set = set()

    def leaf_set(leaf: dict) -> set:
        text = text_by.get(id(leaf))
        return nothing if text is None else (sets['byValue'].get(leaf['target']) or {}).get(text, nothing)
    found = identify_set_eval(expression, leaf_set, sets['all'])
    key = ' · '.join('—' if text is None else text for text in text_list)
    if not found:
        return {'outcome': 'missing', 'key': key}
    if len(found) > 1:
        id_list = sorted(found)
        return {'outcome': 'ambiguous', 'key': key, 'targetIdList': id_list[:CANDIDATE_MAX], 'targetCount': len(id_list)}
    return {'targetId': next(iter(found))}


def key_column_list(spec: dict) -> List[str]:
    """the columns of the source a row is looked for with: of a key, its columns; of an expression, the
    source column of each pair, once, in the order they are met; none when rows are found by their ids"""
    identify = spec.get('identify') or {}
    if identify.get('by') == 'key':
        return [one['source'] for one in identify.get('columnList') or []]
    if identify.get('by') == 'expression':
        return list(dict.fromkeys(one['source'] for one in logic_leaf_list(identify['expression'])))
    return []


def key_value_of(column_list: List[str], row: dict) -> dict:
    """the values a row was looked for with, as the source holds them (before their steps): { column: value }"""
    return {column: _shown_value(row.get(column)) for column in column_list}


def candidate_judge(spec: dict, row: dict, target_id: str, target_row: Optional[dict], record_by: Dict[Tuple[str, str], Dict[str, dict]]) -> dict:
    """one of the rows an ambiguous row found, judged against it as if it were its row: { targetId, outcome:
    same | different | failed | missing (not there when read), diff? same? (row_same_list) reason? (and what
    a row not judged says), isFilteredTarget? (the conditions of the target leave it out) }. Counted nowhere"""
    if target_row is None:
        return {'targetId': target_id, 'outcome': 'missing'}
    try:
        diff = row_judge(spec, row, target_row, record_by)
        out = {'targetId': target_id, 'outcome': 'different', 'diff': diff} if diff else {'targetId': target_id, 'outcome': 'same'}
        # what its other columns hold: beside the row it is held against, it is read whole
        same = row_same_list(spec, row, target_row, diff)
        if same:
            out['same'] = same
    except RowNotJudged as error:
        out = {'targetId': target_id, 'outcome': 'failed', 'reason': f'{error.detail.get("column")}: {error}', **error.detail}
    if not filter_eval(spec.get('targetFilter'), target_row, spec.get('targetFilterTypeByColumn')):
        out['isFilteredTarget'] = True
    return out


def _row_get_many(driver, table: dict, id_list: List[str], column_list: List[dict], cancel_check: Callable[[], None]) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    wanted = list(dict.fromkeys(one for one in id_list if one))
    for start in range(0, len(wanted), ID_GROUP_SIZE):
        cancel_check()
        out.update(driver.row_get_many(table, wanted[start:start + ID_GROUP_SIZE], column_list))
    return out


class RowCount(ActionKind):
    id = 'row-count'
    label = 'Rows counted'
    description = 'The source table and the target table hold as many rows (of each, those its filter keeps).'

    def batch_run(self, spec: dict, batch: dict, env: dict) -> Tuple[dict, List[dict]]:
        cancel_check: Callable[[], None] = env.get('cancel_check') or (lambda: None)
        time_start = time_now()
        counted = {}
        for side, filter_key, read_key, type_key in (('source', 'filter', 'readSource', 'filterTypeByColumn'), ('target', 'targetFilter', 'readTarget', 'targetFilterTypeByColumn')):
            table = spec[side]['table']
            total = kept = 0
            after = None
            while True:
                cancel_check()
                page = env[side].row_page(table, spec.get(read_key) or [], after, SCAN_PAGE_SIZE)
                total += len(page)
                kept += len(page) if filter_is_empty(spec.get(filter_key)) else sum(1 for row in page if filter_eval(spec.get(filter_key), row, spec.get(type_key)))
                if len(page) < SCAN_PAGE_SIZE:
                    break
                after = page[-1][table['primaryId']]
            counted[side] = (total, kept)
        count = {'sourceRead': counted['source'][0], 'sourceCount': counted['source'][1], 'targetRead': counted['target'][0], 'targetCount': counted['target'][1]}
        return {'index': batch.get('index', 0), 'count': count, 'columnDiff': {}, 'timeStart': time_start, 'timeEnd': time_now()}, []

    def receipt_finish(self, receipt: dict) -> None:
        count = receipt['count']
        source, target = int(count.get('sourceCount') or 0), int(count.get('targetCount') or 0)
        receipt['isClean'] = receipt['state'] == 'done' and source == target
        receipt['summary'] = (f'{source} rows in the source, {target} in the target' + ('' if source == target else f': {abs(source - target)} {"fewer" if target < source else "more"} in the target')) \
            if receipt['state'] == 'done' else ''


ACTION_KIND_LIST: List[ActionKind] = [RowCompare(), RowCount()]
ACTION_KIND_BY_ID: Dict[str, ActionKind] = {one.id: one for one in ACTION_KIND_LIST}


def action_kind_list() -> List[dict]:
    return [{'id': one.id, 'label': one.label, 'description': one.description} for one in ACTION_KIND_LIST]


# ---------- the receipt

def receipt_build(spec: dict, prepared: Optional[dict], batch_state_list: List[dict], outcome_of: Callable[[int], List[dict]], sample_max: int = 100,
                  state: Optional[str] = None, error: Optional[str] = None) -> dict:
    """What an action did, as data (doc/chk_impl_action.md#the-receipt): what it was asked (its spec,
    in words too), its batches each with its state and counts, the counts summed, how many rows differ
    in each column, and the first rows of each outcome that is a problem.

    batch_state_list: [{ index, state: pending | running | done | failed, result?, error? }], in the
    order of the batches; outcome_of(index): the outcomes of a batch that is done"""
    kind = ACTION_KIND_BY_ID[spec['kind']]
    batch_by = {one['index']: one for one in batch_state_list}
    count: Dict[str, int] = count_empty() if spec['kind'] == RowCompare.id else {}
    column_diff: Dict[str, int] = {}
    batch_list = []
    time_start = time_end = None
    for batch in (prepared or {}).get('batchList') or []:
        found = batch_by.get(batch['index']) or {'state': 'pending'}
        result = found.get('result') or {}
        if found['state'] == 'done':
            count_add(count, result.get('count'))
            for column, number in (result.get('columnDiff') or {}).items():
                column_diff[column] = column_diff.get(column, 0) + number
            time_start = min(filter(None, [time_start, result.get('timeStart')]), default=None)
            time_end = max(filter(None, [time_end, result.get('timeEnd')]), default=None)
        batch_list.append({'index': batch['index'], 'lo': batch.get('lo'), 'hi': batch.get('hi'), 'rowCount': batch.get('rowCount'), 'state': found['state'],
                           **({'isSet': True} if batch.get('idList') is not None else {}),
                           **({'count': result.get('count'), 'timeStart': result.get('timeStart'), 'timeEnd': result.get('timeEnd')} if found['state'] == 'done' else {}),
                           **({'error': found['error']} if found.get('error') else {})})
    if state is None:
        state_set = {one['state'] for one in batch_list}
        state = 'pending' if not batch_list or state_set == {'pending'} else 'done' if state_set == {'done'} else 'failed' if 'failed' in state_set else 'running'
    sample: Dict[str, List[dict]] = {key: [] for key in OUTCOME_PROBLEM_LIST}
    for batch in batch_list:
        if batch['state'] != 'done' or all(len(sample[key]) >= sample_max for key in sample):
            continue
        for one in outcome_of(batch['index']):
            bucket = sample.get(one.get('outcome'))
            if bucket is not None and len(bucket) < sample_max:
                bucket.append({**one, 'batch': batch['index']})
    key_index = (prepared or {}).get('keyIndex') or {}
    receipt = {
        'format': RECEIPT_FORMAT, 'kind': spec['kind'], 'action': {'id': spec['id'], 'name': spec.get('name') or ''},
        'source': _side_said(spec['source']), 'target': _side_said(spec['target']),
        'state': state, 'isClean': False, 'summary': '', 'timeStart': time_start, 'timeEnd': time_end,
        'rowCount': (prepared or {}).get('rowCount'), 'count': count,
        'columnDiffList': sorted(({'column': column, 'count': number} for column, number in column_diff.items()), key=lambda one: -one['count']),
        'batchList': batch_list, 'sampleList': sample, 'sampleMax': sample_max,
        **({'error': error} if error else {}),
        **({'identify': spec.get('identify'), 'filter': spec.get('filter'), 'filterText': spec.get('filterText') or '',
            **({'rowSet': {'count': row_set_count(spec['rowSet']), **({'from': spec['rowSet']['from']} if spec['rowSet'].get('from') else {})},
                'rowSetText': row_set_text(spec['rowSet'])} if spec.get('rowSet') else {}),
            'targetFilter': spec.get('targetFilter'), 'targetFilterText': spec.get('targetFilterText') or '',
            'columnList': [{key: column.get(key) for key in ('id', 'source', 'target', 'compare', 'judge', 'label') if column.get(key) is not None} for column in spec.get('columnList') or []]}
           if spec['kind'] == RowCompare.id else {'filter': spec.get('filter'), 'filterText': spec.get('filterText') or '',
                                                 'targetFilter': spec.get('targetFilter'), 'targetFilterText': spec.get('targetFilterText') or ''}),
        **({'keyIndex': {key: key_index.get(key) for key in ('rowCount', 'emptyCount', 'duplicateCount')}} if key_index else {}),
    }
    kind.receipt_finish(receipt)
    return receipt


def _side_said(side: dict) -> dict:
    return {'param': side.get('param'), 'database': side.get('database'), 'databaseName': side.get('databaseName'),
            'table': side['table']['logical'], 'tableName': side['table'].get('name') or side['table']['logical']}


def action_run_once(spec: dict, env: dict, sample_max: int = 100) -> dict:
    """An action run as the function it is: prepared, every batch done one after the other, its
    receipt answered, nothing kept. With env.rowMax, the first rows alone, as one batch (a trial)"""
    kind = ACTION_KIND_BY_ID[spec['kind']]
    if env.get('rowMax') and spec['kind'] == RowCompare.id:
        # the first rows of the table, or of the set, as one batch
        prepared = {'rowCount': None, 'batchList': [{'index': 0, 'count': 1, 'lo': None, 'hi': None, **({'idList': id_list_cut(spec['rowSet']['idList'], len(spec['rowSet']['idList']))['rangeList'][0]['idList']} if spec.get('rowSet') else {})}]}
        if identify_reads_target(spec):
            prepared['keyIndex'] = identify_index_of(spec, env['target'], env.get('cancel_check'))
    else:
        prepared = kind.prepare(spec, env)
    env = {**env, 'prepared': prepared}
    outcome_by: Dict[int, List[dict]] = {}
    state_list = []
    for batch in prepared['batchList']:
        result, outcome_list = kind.batch_run(spec, batch, env)
        outcome_by[batch['index']] = outcome_list
        state_list.append({'index': batch['index'], 'state': 'done', 'result': result})
    return receipt_build(spec, prepared, state_list, lambda index: outcome_by.get(index) or [], sample_max)
