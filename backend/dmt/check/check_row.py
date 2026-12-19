"""One row of an action whole (doc/chk_impl_ui.md#a-row-whole): the row of the source and the rows of the
target it was held against, every column of each table, each pair of columns judged again as a batch
judges it. A row line (dmt/check/check_action.py: what becomes of a row) keeps only what differs and the
values of its key, never every column; so the rows are read again now, from the two databases, through
what the execution is bound to. The Migration check execution tool and the Rust version of the app answer
the same from Rust (rust-common/check/src/row.rs), key for key.

    pair_list_of(spec)                       the pairs of columns of an action: how its rows are found, then
                                             every rule as compiled, then the rules left out
    row_read(spec, source, target, line, read_source, read_target)
                                             the row of the source and the rows of the target now: by the
                                             same id, or those the run found (rows found through an index)
    row_whole(spec, column_by, line, read?, why?)   the answer: read (judged now), or not (what the line
                                             holds, and why the rest cannot be read)

What it answers:

    { action: { id, name }, by: guid | key | expression, isIndexed,
      source, target: { table, tableName, primaryId, columnList: [{ logical, name, type, readWhy? }] },
      pairList: [{ id, kind: identify | compare, source, target, by?, compare?, judge: equal | ignore |
                   left-out, label?, lookup?: { by, isNameChecked? }, isStepped?, match?, reason? }],
      row: the line as the run recorded it,
      isRead, readWhy?, readNote?,
      sourceRow: { id, valueBy: { logical: value }, judgeBy: { pair: judged }, isGone? },
      targetList: [{ id, valueBy, judgeBy, outcome?, reason?, cause?, outcomeBefore?, isChanged?,
                     isFilteredTarget?, isGone? }],
      targetCount?,                  of an ambiguous row: how many rows its key found
      now: { outcome, reason?, cause?, ... } | null,    how the row judges now (null: not read, or it cannot
                                     be said: rows found through an index are not looked for again)
      isChanged }                    it judges otherwise now than when it was checked

    judged (a pair of a row of the target; of the row of the source, a pair of its key alone):
      { state: same }
      { state: differ, source, target, expected?, actual?, part? }   as column_judge says it (part name: the
                                     primary names compared; record: the records referred to)
      { state: not-judged, reason, cause, column?, side?, value?, step?, record?, table? }   as a batch says it
      { state: unknown }             not read, and the line does not say
    A pair not compared (judge ignore, left-out) is judged nowhere. One compared through steps (match: its
    comparisons, dmt/check/check_pipeline.py) says, judged now, every value on its way: trace { isSame,
    leafList: [{ isSame, source: [value, after each step...], target, why?, reason? }] }.

Rows found by the same id are found again as a batch finds them. Rows found by a key or an expression are
found through an index of the whole target, read by a run alone: the rows of the target read again are
those the run found (its row, or the first rows an ambiguous row found), and whether its key finds
another now is not looked for (isIndexed; now null where that decides it).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from dmt.check.check_action import (CAUSE_KEY_EMPTY, CAUSE_KEY_NOT_MADE, CAUSE_ROW_GONE, CAUSE_STEP_REFUSED, IDENTIFY_BY_INDEX, RowNotJudged, _row_get_many,
                                   _shown_value, column_judge, record_by_read, steps_apply, value_text_of)
from dmt.check.check_pipeline import match_drawn, trace_of
from dmt.etl import RowError, filter_eval, is_empty
from dmt.logic import logic_leaf_list
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET, column_unreadable_reason

# why a row cannot be read, as each place says it
WHY_REPORT = 'a report read from a file reaches no database: what its run recorded of the row is shown'
WHY_NOT_IN_READING = 'not in its database as read'
REASON_SOURCE_GONE = 'not in the source any more'


def _noop() -> None:
    return None


# ---------- the pairs of columns

def pair_list_of(spec: dict) -> List[dict]:
    """the pairs of columns of an action, in the order they are drawn: how its rows are found (the same id: the
    primary ids; a key: its columns; an expression: its pairs, in the order they are met), every rule as
    compiled (its id), the rules left out (l{index})"""
    identify = spec.get('identify') or {}
    by = identify.get('by') or 'guid'
    out: List[dict] = []
    if by == 'guid':
        out.append({'id': 'id', 'kind': 'identify', 'by': by, 'source': spec['source']['table'].get('primaryId'), 'target': spec['target']['table'].get('primaryId')})
    else:
        leaf_list = identify.get('columnList') or [] if by == 'key' else logic_leaf_list(identify.get('expression'))
        for index, leaf in enumerate(leaf_list):
            out.append({'id': f'k{index}', 'kind': 'identify', 'by': by, 'source': leaf.get('source'), 'target': leaf.get('target'), **({'isStepped': True} if leaf.get('stepList') else {})})
    for column in spec.get('columnList') or []:
        judge = column.get('judge') or 'equal'
        pair = {'id': column['id'], 'kind': 'compare', 'source': column.get('source'), 'target': column.get('target'), 'compare': column.get('compare') or 'same', 'judge': judge, 'label': column.get('label') or ''}
        # how an option set is compared is said by its label (the same option value, the same label, through the
        # option set map …), as the Rust spec keeps it
        lookup = column.get('lookup') or {}
        if lookup.get('by'):
            pair['lookup'] = {'by': lookup['by'], **({'isNameChecked': True} if lookup.get('isNameChecked') else {})}
        if judge == 'equal' and (column.get('stepList') or column.get('targetStepList') or column.get('match')):
            pair['isStepped'] = True
        # through steps: the comparisons of its expression, drawn with the values of the row (trace)
        if judge == 'equal' and pair['compare'] == 'pipeline':
            pair['match'] = match_drawn(column)
        if column.get('reason'):
            pair['reason'] = column['reason']
        out.append(pair)
    for one in spec.get('leftOutList') or []:
        out.append({'id': f'l{one.get("index")}', 'kind': 'compare', 'source': one.get('source'), 'target': one.get('target'), 'compare': one.get('compare') or 'same', 'judge': 'left-out', 'label': '',
                    'reason': one.get('why') or ''})
    return out


def _pair_name(pair: dict) -> str:
    """the column a difference of a rule is said of (check_action.column_judge): its target, else its source"""
    return pair.get('target') or pair.get('source') or ''


# ---------- the rows of the target a row was held against

def target_id_list_of(spec: dict, line: dict) -> List[str]:
    """the rows of the target a row is read again with: by the same id, the row of its id; through an index,
    those the run found (its row, or the first rows an ambiguous row found)"""
    by = (spec.get('identify') or {}).get('by') or 'guid'
    rid = str(line.get('id') or '').lower()
    if by not in IDENTIFY_BY_INDEX:
        return [str(line.get('targetId') or rid).lower()] if rid else []
    if line.get('outcome') == 'ambiguous':
        listed = [one.get('targetId') for one in line.get('candidateList') or []] if line.get('candidateList') is not None else list(line.get('targetIdList') or [])
        return [str(one).lower() for one in listed if one]
    return [str(line['targetId']).lower()] if line.get('targetId') and line.get('outcome') != 'missing' else []


def row_read(spec: dict, source, target, line: dict, read_source: List[dict], read_target: List[dict], cancel_check: Callable[[], None] = _noop) -> dict:
    """the row of the source and the rows of the target now, with the records their lookups compared by record
    refer to: { source: row | None, targetBy: { id: row }, recordBy }. A database refusing raises (DriverError)"""
    rid = str(line.get('id') or '').lower()
    source_row = _row_get_many(source, spec['source']['table'], [rid], read_source, cancel_check).get(rid)
    id_list = target_id_list_of(spec, line)
    target_by = _row_get_many(target, spec['target']['table'], id_list, read_target, cancel_check) if id_list else {}
    pair_list = [(source_row, one) for one in target_by.values()] if source_row is not None else []
    record_by = record_by_read(spec, source, target, pair_list, cancel_check) if pair_list else {}
    return {'source': source_row, 'targetBy': target_by, 'recordBy': record_by}


# ---------- judging

def _not_judged(error: RowNotJudged) -> dict:
    return {'state': 'not-judged', 'reason': str(error), **error.detail}


def _identify_judge(pair: dict, leaf: dict, source_row: dict, target_row: dict) -> dict:
    """a pair of how rows are found, held as a key holds it: the source value through its steps, the two as
    texts trimmed and without case"""
    if pair['by'] == 'guid':
        return {'state': 'same'}
    raw = source_row.get(leaf['source'])
    try:
        value = steps_apply(raw, leaf.get('stepList') or [], source_row, leaf['source'])
    except RowNotJudged as error:
        return _not_judged(error)
    text = value_text_of(value)
    target_value = target_row.get(leaf['target'])
    if text is not None and text == value_text_of(target_value):
        return {'state': 'same'}
    return {'state': 'differ', 'source': _shown_value(raw), 'target': _shown_value(target_value), **({'expected': _shown_value(value)} if leaf.get('stepList') else {})}


def _leaf_list(spec: dict) -> List[dict]:
    identify = spec.get('identify') or {}
    if identify.get('by') == 'key':
        return identify.get('columnList') or []
    if identify.get('by') == 'expression':
        return logic_leaf_list(identify.get('expression'))
    return [{}]


def pair_judge(spec: dict, pair_list: List[dict], source_row: dict, target_row: dict, record_by: dict) -> Dict[str, dict]:
    """every pair of a row of the source and a row of the target judged, as a batch judges them (column_judge
    for each rule compared, each on its own: a refusal of one says nothing of the others)"""
    out: Dict[str, dict] = {}
    leaf_list = _leaf_list(spec)
    column_by = {column['id']: column for column in spec.get('columnList') or []}
    for pair in pair_list:
        if pair['kind'] == 'identify':
            index = 0 if pair['id'] == 'id' else int(pair['id'][1:])
            out[pair['id']] = _identify_judge(pair, leaf_list[index], source_row, target_row)
            continue
        if pair['judge'] != 'equal':
            continue
        column = column_by[pair['id']]
        # every value on its way, for a column compared through steps: how the pair was judged, drawn
        traced = {'trace': trace_of(column, source_row, target_row, record_by)} if pair.get('match') else {}
        try:
            found = column_judge(column, source_row, target_row, record_by)
        except RowNotJudged as error:
            out[pair['id']] = {**_not_judged(error), **traced}
            continue
        except RowError as error:
            out[pair['id']] = {'state': 'not-judged', 'reason': str(error), 'cause': CAUSE_STEP_REFUSED, 'column': _pair_name(pair), 'side': 'source', 'value': _shown_value(source_row.get(column.get('source')))}
            continue
        out[pair['id']] = {**({'state': 'differ', **{key: value for key, value in found.items() if key != 'column'}} if found else {'state': 'same'}), **traced}
    return out


def _outcome_of_judge(pair_list: List[dict], judge_by: Dict[str, dict]) -> dict:
    """what a row would be by its pairs judged: not judged at the first rule that could not be (as row_judge
    stops there), else different, else the same"""
    compared = [pair for pair in pair_list if pair['kind'] == 'compare' and pair['judge'] == 'equal']
    for pair in compared:
        said = judge_by.get(pair['id']) or {}
        if said.get('state') == 'not-judged':
            # as a batch says it: the column the refusal says (a step of the source: its source column)
            column = said.get('column') or _pair_name(pair)
            detail = {key: value for key, value in said.items() if key not in ('state', 'reason', 'trace')}
            return {'outcome': 'failed', 'reason': f'{column}: {said.get("reason") or ""}', **detail, 'column': column}
    if any((judge_by.get(pair['id']) or {}).get('state') == 'differ' for pair in compared):
        return {'outcome': 'different'}
    return {'outcome': 'same'}


def _source_key_judge(spec: dict, pair_list: List[dict], source_row: dict) -> Optional[dict]:
    """the key of a row of the source made again (rows found through an index): None when it is made, else
    the row not judged ({ outcome: failed, cause, ... }) and its pairs said on the row of the source"""
    by = (spec.get('identify') or {}).get('by')
    if by not in IDENTIFY_BY_INDEX:
        return None
    leaf_list = _leaf_list(spec)
    judge_by: Dict[str, dict] = {}
    value_list = []
    for pair, leaf in zip([one for one in pair_list if one['kind'] == 'identify'], leaf_list):
        try:
            value_list.append(steps_apply(source_row.get(leaf['source']), leaf.get('stepList') or [], source_row, leaf['source']))
        except RowNotJudged as error:
            detail = {key: value for key, value in error.detail.items() if key != 'side'}
            judge_by[pair['id']] = {'state': 'not-judged', 'reason': str(error), **detail, 'cause': CAUSE_KEY_NOT_MADE}
            return {'outcome': 'failed', 'reason': f'its key could not be made: {error}', **detail, 'cause': CAUSE_KEY_NOT_MADE, 'judgeBy': judge_by}
    text_list = [value_text_of(value) for value in value_list]
    # as identify_by_key and identify_by_expression say a key empty: of a key, any part; of an expression, every one
    column_list = None
    if by == 'key' and any(text is None for text in text_list):
        column_list = [leaf['source'] for leaf, value in zip(leaf_list, value_list) if is_empty(value)]
    elif by == 'expression' and all(text is None for text in text_list):
        column_list = list(dict.fromkeys(leaf['source'] for leaf in leaf_list))
    if column_list is not None:
        for pair, text in zip([one for one in pair_list if one['kind'] == 'identify'], text_list):
            if text is None:
                judge_by[pair['id']] = {'state': 'not-judged', 'reason': f'its key is empty: {", ".join(column_list)}', 'cause': CAUSE_KEY_EMPTY}
        return {'outcome': 'failed', 'reason': f'its key is empty: {", ".join(column_list)}', 'cause': CAUSE_KEY_EMPTY, 'columnList': column_list, 'judgeBy': judge_by}
    return None


# ---------- what the line holds alone

def _recorded_judge(spec: dict, pair_list: List[dict], said: dict) -> Dict[str, dict]:
    """the pairs of a row of the target as the line recorded them: what differs, the rest of what was compared
    the same (a row judged whole); not judged, the rule that refused and nothing of the others"""
    out: Dict[str, dict] = {}
    by = (spec.get('identify') or {}).get('by') or 'guid'
    outcome = said.get('outcome')
    if outcome == 'missing':
        return out
    for pair in pair_list:
        if pair['kind'] == 'identify':
            out[pair['id']] = {'state': 'same'} if by in ('guid', 'key') else {'state': 'unknown'}
    compared = [pair for pair in pair_list if pair['kind'] == 'compare' and pair['judge'] == 'equal']
    if outcome in ('same', 'different'):
        diff_by = {}
        for one in said.get('diff') or []:
            diff_by.setdefault(one.get('rule') or one.get('column'), one)
        for pair in compared:
            # by its rule when the line says it (several rules of one column), else by its column
            found = diff_by.get(pair['id']) or diff_by.get(_pair_name(pair))
            out[pair['id']] = {'state': 'differ', **{key: value for key, value in found.items() if key not in ('column', 'rule')}} if found else {'state': 'same'}
    elif outcome == 'failed':
        for pair in compared:
            out[pair['id']] = {'state': 'unknown'}
        if said.get('cause') in (CAUSE_STEP_REFUSED, 'record-not-found'):
            # the column a refusal says: the target, else the source of its rule; a step of a side, that side's column
            column, side = said.get('column'), said.get('side')
            pair = next((one for one in compared if _pair_name(one) == column), None) or next((one for one in compared if one.get(side or 'source') == column), None)
            if pair:
                out[pair['id']] = {'state': 'not-judged', 'reason': str(said.get('reason') or ''),
                                   **{key: said[key] for key in ('cause', 'column', 'side', 'value', 'step', 'record', 'table') if key in said}}
    return out


def _recorded_source_judge(pair_list: List[dict], line: dict) -> Dict[str, dict]:
    """the pairs of the key of a row of the source a line says could not be made, or were empty"""
    out: Dict[str, dict] = {}
    identify = [pair for pair in pair_list if pair['kind'] == 'identify']
    if line.get('outcome') != 'failed':
        return out
    if line.get('cause') == CAUSE_KEY_NOT_MADE:
        pair = next((one for one in identify if one['source'] == line.get('column')), None)
        if pair:
            out[pair['id']] = {'state': 'not-judged', 'reason': str(line.get('reason') or ''), 'cause': CAUSE_KEY_NOT_MADE, **{key: line[key] for key in ('column', 'value', 'step') if key in line}}
    elif line.get('cause') == CAUSE_KEY_EMPTY:
        for pair in identify:
            if pair['source'] in (line.get('columnList') or []):
                out[pair['id']] = {'state': 'not-judged', 'reason': str(line.get('reason') or ''), 'cause': CAUSE_KEY_EMPTY}
    return out


def _value_by_of(table: dict, rid: str, more: Optional[dict] = None) -> dict:
    return {table.get('primaryId') or '': rid, **(more or {})}


def _target_said(said: dict) -> dict:
    """what a row of the target says of itself, as a line or a candidate keeps it"""
    out = {}
    for key in ('reason', 'cause'):
        if said.get(key):
            out[key] = said[key]
    if said.get('isFilteredTarget'):
        out['isFilteredTarget'] = True
    return out


def _diff_name_set(judge_by: Dict[str, dict], pair_list: List[dict]) -> List[str]:
    return sorted(_pair_name(pair) for pair in pair_list if pair['kind'] == 'compare' and (judge_by.get(pair['id']) or {}).get('state') == 'differ')


def _is_otherwise(now: dict, before: dict, now_diff: List[str], before_diff: List[str]) -> bool:
    """whether a row judges otherwise now than its line says: another outcome, other columns differing,
    another cause of not being judged"""
    if now.get('outcome') != before.get('outcome'):
        return True
    if now.get('outcome') == 'different':
        return now_diff != before_diff
    if now.get('outcome') == 'failed':
        return now.get('cause') != before.get('cause')
    return False


# ---------- the answer

def side_of(spec: dict, side: str, column_list: List[dict]) -> dict:
    table = spec[side]['table']
    return {'table': table.get('logical') or '', 'tableName': table.get('name') or table.get('logical') or '', 'primaryId': table.get('primaryId') or '', 'columnList': column_list}


def row_whole(spec: dict, column_by: Dict[str, List[dict]], line: dict, read: Optional[dict] = None, why: str = '', note: str = '') -> dict:
    """one row of an action whole: read (read: what row_read answered, judged now), or as the line holds it
    (why: what keeps the rest from being read)"""
    by = (spec.get('identify') or {}).get('by') or 'guid'
    pair_list = pair_list_of(spec)
    rid = str(line.get('id') or '').lower()
    outcome = line.get('outcome')
    source_table, target_table = spec['source']['table'], spec['target']['table']
    out: Dict[str, Any] = {'action': {'id': spec.get('id'), 'name': spec.get('name') or ''}, 'by': by, 'isIndexed': by in IDENTIFY_BY_INDEX,
                           'source': side_of(spec, 'source', column_by.get('source') or []), 'target': side_of(spec, 'target', column_by.get('target') or []),
                           'pairList': pair_list, 'row': line, 'isRead': read is not None}
    if outcome == 'ambiguous':
        out['targetCount'] = line.get('targetCount') or len(line.get('targetIdList') or [])
    # what the line says of each row of the target: the row, or each row an ambiguous row found
    said_by: Dict[str, dict] = {}
    if outcome == 'ambiguous':
        for one in line.get('candidateList') if line.get('candidateList') is not None else [{'targetId': tid} for tid in line.get('targetIdList') or []]:
            if one.get('targetId'):
                said_by[str(one['targetId']).lower()] = one
    elif outcome in ('different', 'same') or (outcome == 'failed' and line.get('targetId')):
        said_by[str(line.get('targetId') or rid).lower()] = line
    id_list = target_id_list_of(spec, line)
    if read is None:
        out['readWhy'] = why
        out['sourceRow'] = {'id': rid, 'valueBy': _value_by_of(source_table, rid, line.get('keyValue')), 'judgeBy': _recorded_source_judge(pair_list, line),
                            **({'isGone': True} if line.get('cause') == CAUSE_ROW_GONE else {})}
        target_list = []
        for tid in id_list:
            said = said_by.get(tid)
            if said is None:
                continue
            one = {'id': tid, 'valueBy': _value_by_of(target_table, tid), 'judgeBy': _recorded_judge(spec, pair_list, said), **({'outcome': said['outcome']} if said.get('outcome') else {}), **_target_said(said)}
            if said.get('outcome') == 'missing':
                one['isGone'] = True
            target_list.append(one)
        out['targetList'] = target_list
        out['now'] = None
        out['isChanged'] = False
        return out
    if note:
        out['readNote'] = note
    source_row = read.get('source')
    target_by = read.get('targetBy') or {}
    record_by = read.get('recordBy') or {}
    now: Optional[dict] = None
    source_judge: Dict[str, dict] = {}
    if source_row is None:
        now = {'outcome': 'failed', 'reason': REASON_SOURCE_GONE, 'cause': CAUSE_ROW_GONE}
    else:
        if not filter_eval(spec.get('filter'), source_row, spec.get('filterTypeByColumn')):
            now = {'outcome': 'filtered'}
        key_failed = _source_key_judge(spec, pair_list, source_row)
        if key_failed:
            source_judge = key_failed.pop('judgeBy')
            now = now or key_failed
    out['sourceRow'] = {'id': rid, 'valueBy': source_row if source_row is not None else _value_by_of(source_table, rid), 'judgeBy': source_judge,
                        **({'isGone': True} if source_row is None else {})}
    target_list = []
    for tid in id_list:
        target_row = target_by.get(tid)
        said = said_by.get(tid)
        if target_row is None and by not in IDENTIFY_BY_INDEX:
            # by the same id: no row of the target has it (now missing)
            continue
        if target_row is None:
            one: Dict[str, Any] = {'id': tid, 'valueBy': _value_by_of(target_table, tid), 'judgeBy': {}, 'outcome': 'missing', 'isGone': True}
        elif source_row is None:
            one = {'id': tid, 'valueBy': target_row, 'judgeBy': {}}
        else:
            judge_by = pair_judge(spec, pair_list, source_row, target_row, record_by)
            one = {'id': tid, 'valueBy': target_row, 'judgeBy': judge_by, **_outcome_of_judge(pair_list, judge_by)}
            if not filter_eval(spec.get('targetFilter'), target_row, spec.get('targetFilterTypeByColumn')):
                one['isFilteredTarget'] = True
        if outcome == 'ambiguous' and said is not None and said.get('outcome'):
            one['outcomeBefore'] = said['outcome']
            if source_row is not None and one.get('outcome'):
                one['isChanged'] = _is_otherwise(one, said, _diff_name_set(one['judgeBy'], pair_list), sorted(str(diff.get('column')) for diff in said.get('diff') or []))
        target_list.append(one)
    out['targetList'] = target_list
    if now is None:
        if by not in IDENTIFY_BY_INDEX:
            one = target_list[0] if target_list else None
            if one is None or one.get('isGone'):
                now = {'outcome': 'missing'}
            elif one.get('isFilteredTarget'):
                now = {'outcome': 'filtered-target'}
            else:
                now = {key: value for key, value in one.items() if key not in ('id', 'valueBy', 'judgeBy', 'isFilteredTarget')}
        elif outcome == 'ambiguous':
            now = {'outcome': 'ambiguous'}
        elif len(target_list) == 1 and not target_list[0].get('isGone'):
            one = target_list[0]
            now = {'outcome': 'filtered-target'} if one.get('isFilteredTarget') else {key: value for key, value in one.items() if key not in ('id', 'valueBy', 'judgeBy', 'isFilteredTarget')}
    out['now'] = now
    if now is None:
        is_changed = False
    elif outcome == 'ambiguous' and now.get('outcome') == 'ambiguous':
        is_changed = any(one.get('isChanged') for one in target_list)
    else:
        now_diff = _diff_name_set(target_list[0]['judgeBy'], pair_list) if now.get('outcome') == 'different' and target_list else []
        is_changed = _is_otherwise(now, line, now_diff, sorted(str(diff.get('column')) for diff in line.get('diff') or []))
    out['isChanged'] = is_changed
    return out


# ---------- the columns of each table

def column_list_of(definition: Optional[dict], primary_id: str, read_table: Optional[dict]) -> List[dict]:
    """the columns of a table as the plan describes it, each { logical, name, type, readWhy? }: why it is not
    read (what no row answers: column_unreadable_reason, with what its database as read says is not valid for
    read; a column its database as read does not hold). Its primary id first, when the plan does not say it"""
    read_by = {one.get('logical'): one for one in (read_table or {}).get('columnList') or []}
    out: List[dict] = []
    for column in (definition or {}).get('columnList') or []:
        logical = column.get('logical')
        if not logical:
            continue
        found = read_by.get(logical)
        marked = {**column, 'isValidForRead': False} if found is not None and found.get('isValidForRead') is False else column
        why = column_unreadable_reason(marked) or (WHY_NOT_IN_READING if read_table is not None and found is None else '')
        out.append({'logical': logical, 'name': column.get('name') or logical, 'type': column.get('type') or '', **({'readWhy': why} if why else {})})
    if primary_id and not any(one['logical'] == primary_id for one in out):
        out.insert(0, {'logical': primary_id, 'name': primary_id, 'type': 'Uniqueidentifier'})
    return out


def read_list_of(column_list: List[dict], spec_read: List[dict], primary_id: str) -> List[dict]:
    """the columns read of a side: every column that can be read (its primary id is read with every row), a
    lookup as a lookup, its primary name where a rule of the action wants it; and whatever the action reads,
    as its runs read it (a column said not to be read since it was frozen is read as a batch would read it: a
    database refusing it is said)"""
    wanted = {one.get('logical'): one for one in spec_read or []}
    out = []
    for column in column_list:
        said = wanted.get(column['logical'])
        if (column.get('readWhy') and said is None) or column['logical'] == primary_id:
            continue
        said = said or {}
        is_lookup = column.get('type') in LOOKUP_TYPE_SET or bool(said.get('isLookup'))
        out.append({'logical': column['logical'], 'isLookup': is_lookup, **({'isNameWanted': True} if said.get('isNameWanted') and is_lookup else {})})
    # what the action reads and the table does not say (a plan of tables by name): read as the action reads it
    named = {one['logical'] for one in out}
    out.extend(one for one in spec_read or [] if one.get('logical') not in named and one.get('logical') != primary_id)
    return out


def definition_of_side(document: Optional[dict], spec: dict, side: str) -> Optional[dict]:
    """the table a side of an action reads, as the plan's own tables keep it: the version the spec says of the
    table it says (a plan frozen before its tables: None)"""
    from dmt.plan.plan_table import version_get
    said = spec.get(side) or {}
    table = next((one for one in (document or {}).get('tableList') or [] if one.get('id') == said.get('tableId')), None)
    found = version_get(table, said.get('version')) if table and table.get('versionList') else None
    return (found or {}).get('definition')


def reading_table_of(project, param: Optional[dict], logical: str) -> Optional[dict]:
    """a table as the active reading of the database a parameter is bound to has it; None when nothing of it
    was read (what no row answers is then said by the plan's table alone)"""
    from dmt.core.resource import DatabaseStore
    from dmt.schema.database_object import DatabaseObject
    from dmt.schema.snapshot_format import SchemaIndex
    database_id = str((param or {}).get('database') or '') if (param or {}).get('type', 'database') == 'database' else ''
    if not database_id or not DatabaseStore(project).folder.find(database_id):
        return None
    try:
        reading = DatabaseObject(project, database_id).reading_active()
    except Exception:
        return None
    return SchemaIndex((reading or {}).get('schema') or {}).table(logical) if reading else None


def outcome_find(folder: str, action_id: str, row_id: str) -> Optional[dict]:
    """the line of a row among the outcomes of an action (a run folder: an execution's, or the one a report file
    carries), with its batch; None when no batch holds it"""
    from dmt.check.check_exec import outcome_file, prepare_file
    from dmt.util.fileio import json_read, jsonl_iter
    wanted = str(row_id or '').lower()
    for one in (json_read(prepare_file(folder, action_id), None) or {}).get('batchList') or []:
        for row in jsonl_iter(outcome_file(folder, action_id, one['index'])):
            if str(row.get('id') or '').lower() == wanted:
                return {**row, 'batch': one['index']}
    return None


def row_whole_read(spec: dict, column_by: Dict[str, List[dict]], line: dict, open_side: Callable[[str], Any]) -> dict:
    """one row of an action whole, read now through what open_side(side) answers (a driver), and judged:
    every column a table reads, else (a database refusing so wide a read) the columns the action reads, said
    so; nothing read, the line alone and why. Never an error for what a database does"""
    from dmt.driver.base import DriverError
    from dmt.core.error import DmtError
    said = lambda error: getattr(error, 'message', None) or str(error)  # noqa: E731
    driver_by: Dict[str, Any] = {}
    try:
        for side in ('source', 'target'):
            try:
                driver_by[side] = open_side(side)
            except Exception as error:  # a connection gone, a sign-in missing: said, never an error
                return row_whole(spec, column_by, line, why=f'the {side} database cannot be reached now: {said(error)}')
        full = {side: read_list_of(column_by.get(side) or [], spec.get('readSource' if side == 'source' else 'readTarget') or [], spec[side]['table'].get('primaryId') or '') for side in ('source', 'target')}
        try:
            read = row_read(spec, driver_by['source'], driver_by['target'], line, full['source'], full['target'])
            return row_whole(spec, column_by, line, read)
        except (DriverError, DmtError, OSError) as error:
            # a database not reached (asked again already) is not asked once more; one refusing the read, more narrowly
            if not isinstance(error, DriverError) or error.is_transient:
                return row_whole(spec, column_by, line, why=f'the row could not be read now: {said(error)}')
            first = said(error)
        try:
            read = row_read(spec, driver_by['source'], driver_by['target'], line, spec.get('readSource') or [], spec.get('readTarget') or [])
        except (DriverError, DmtError, OSError) as error:
            return row_whole(spec, column_by, line, why=f'the row could not be read now: {said(error)}')
        return row_whole(spec, column_by, line, read, note=f'only the columns the action reads could be read now: {first}')
    finally:
        for driver in driver_by.values():
            try:
                driver.close()
            except Exception:
                pass
