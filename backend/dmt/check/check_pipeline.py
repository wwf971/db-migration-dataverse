"""A column compared through steps (doc/chk_impl_pipeline.md): an expression that answers whether the column is
the same. Its leaves are comparisons, each the value of one column of the source through its steps, a test, and the
value of one column of the target through its own; they are joined by AND, OR and NOT (dmt/logic):

    source value ─▶ step ─▶ step ─▶ ┐
                                    ├─ the same? contains? ─▶ ┐
    target value ─▶ step ─▶ step ─▶ ┘                         ├─ AND / OR / NOT ─▶ the same, or different and how
                                    …another comparison ────▶ ┘

    rule       { source?, target, compare: pipeline, stepList?, test?, as?, targetStepList? }      one comparison
               { source?, target, compare: pipeline, match }                                       several: match a
                                    logic expression whose leaves are { source?, stepList?, test?, as?, target,
                                    targetStepList? }, each naming its own columns
      test     same (the default) | contains (the source value contains the target's) | contained
      as       how the two values are read before they are held together: text | number | time | boolean | id;
               absent, as their types call for (compare_class_of): the two sides may be of different types
      steps    the ETL operators (dmt/etl), and the two that only a comparison knows how to run:
               lookup { column, table? }   the value is a lookup: what the record it refers to holds in a column,
                                           itself gone on with (another lookup: the record that one refers to)
               option-label                the value is an option: its label

A rule using none of this (one comparison of two values of one class) is compiled as it always was, and judged by
check_action.column_judge; any other is compiled into `match` (pipeline_compile), with the records its steps read
(`recordRead`). A page of rows is read with the records it needs (pipeline_record_read: lookup after lookup, each
table in groups of ids), then each pair judged (pipeline_judge). The Rust programs do the same:
rust-common/check/src/pipeline.rs, key for key.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from dmt.core.error import invalid
from dmt.etl import (OP_DESCRIPTIVE, is_empty, step_check, step_list_column_list, step_text, step_type_class_after, step_type_problem, type_class_of, value_contains,
                     value_equal, value_same_as)
from dmt.logic import logic_check, logic_is_empty, logic_is_group, logic_leaf_list, logic_map, logic_text
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET, column_unreadable_reason

SIDE_LIST = ('source', 'target')
STEP_KEY = {'source': 'stepList', 'target': 'targetStepList'}
TEST_LIST = ['same', 'contains', 'contained']
TEST_WORD = {'same': '=', 'contains': 'contains', 'contained': 'is contained in'}
# how two values are read before they are held together
AS_LIST = ['text', 'number', 'time', 'boolean', 'id']
# the steps after which a value is still the value of its column, so what is known of the column still holds
KEEP_OP_SET = {'null-if-empty', 'check-required', 'check-length'}
TABLE_KEY_LIST = ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')
MATCH_WHAT = 'the comparisons of a column'
# the kinds of a difference (the `why` of a diff): what a reader is told of it
WHY_VALUE = 'value'


# ---------- as it is written

def match_of(rule: dict) -> dict:
    """the expression of a rule compared through steps, its leaves naming their columns: the one written, or the one
    comparison the rule is"""
    if not logic_is_empty(rule.get('match')):
        return rule['match']
    return {key: rule[key] for key in ('source', 'stepList', 'test', 'as', 'target', 'targetStepList') if rule.get(key)}


def pipeline_leaf_list(rule: dict) -> List[dict]:
    return logic_leaf_list(match_of(rule))


def _step_list_check(step_list: Any, key: str) -> List[dict]:
    step_list = step_list or []
    if not isinstance(step_list, list):
        raise invalid(f'{key} is a list of steps')
    for step in step_list:
        problem = step_check(step, is_comparison=True)
        if problem:
            raise invalid(problem)
    return step_list


def _comparison_check(said: dict) -> dict:
    """what one comparison says beside its columns: its steps, its test, how its values are read"""
    out: Dict[str, Any] = {}
    for key in ('stepList', 'targetStepList'):
        step_list = _step_list_check(said.get(key), key)
        if step_list:
            out[key] = step_list
    if said.get('test') not in (None, '', *TEST_LIST):
        raise invalid(f'two values are held together by one of {TEST_LIST}')
    if said.get('as') not in (None, '', *AS_LIST):
        raise invalid(f'two values are read as one of {AS_LIST}')
    if said.get('test') and said['test'] != 'same':
        out['test'] = said['test']
    if said.get('as'):
        out['as'] = said['as']
    return out


def pipeline_check(rule: dict) -> dict:
    """what a rule compared through steps says, as it may be written: refused otherwise. The steps, the test and the
    reading of one comparison; or, with match, several joined"""
    if logic_is_empty(rule.get('match')):
        return _comparison_check(rule)
    problem = next((one for one in logic_check(rule['match'], lambda leaf: [], what=MATCH_WHAT) if one['level'] == 'error'), None)
    if problem:
        raise invalid(problem['message'])

    def leaf_check(leaf: dict) -> dict:
        if not leaf.get('target'):
            raise invalid('a comparison names the column of the target it holds its value against')
        return {**({'source': str(leaf['source'])} if leaf.get('source') else {}), 'target': str(leaf['target']), **_comparison_check(leaf)}
    return {'match': logic_map(rule['match'], leaf_check)}


def pipeline_column_list(rule: dict) -> Dict[str, List[str]]:
    """the columns of its two tables a rule compared through steps names: the columns compared, those a step reads
    beside its value"""
    out: Dict[str, List[str]] = {'source': [], 'target': []}
    for leaf in pipeline_leaf_list(rule):
        for side in SIDE_LIST:
            if leaf.get(side):
                out[side].append(str(leaf[side]))
            out[side].extend(step_list_column_list(leaf.get(STEP_KEY[side])))
    return out


def pipeline_table_list(rule: dict, side: str, column_get: Callable[[Optional[str], str], Optional[dict]]) -> List[str]:
    """the tables the steps of a side read records of, each once, in the order they are met. column_get(table,
    logical): a column of a table (None: of the table of the side), as whoever asks knows it"""
    out: List[str] = []
    for leaf in pipeline_leaf_list(rule):
        column = column_get(None, str(leaf.get(side) or ''))
        for step in leaf.get(STEP_KEY[side]) or []:
            if step.get('op') == 'lookup':
                named = str(step.get('table') or '') or ((column or {}).get('targetList') or [''])[0]
                if not named:
                    break
                if named not in out:
                    out.append(named)
                column = column_get(named, str(step.get('column') or ''))
            elif step.get('op') not in KEEP_OP_SET:
                column = None
    return out


# ---------- compiling

def compare_class_of(source_class: str, target_class: str) -> str:
    """how two values of two type classes are read before they are held together: as what both can be read as. A number
    or an option beside a text is a number, a time beside a text a moment, an id or a yes-or-no likewise; two that
    nothing joins are texts. '' : nothing is known of either"""
    pair = {'number' if one == 'choice' else one for one in (source_class, target_class) if one}
    if not pair:
        return ''
    if len(pair) == 1:
        return pair.pop()
    if 'text' in pair:
        return next(one for one in pair if one != 'text')
    return 'boolean' if pair == {'number', 'boolean'} else 'text'


def _end_class(side: dict) -> str:
    """the type class of a value after its steps: several options at once are written as a text"""
    if (side.get('column') or {}).get('type') == 'MultiSelectPicklist':
        return 'text'
    return side['typeClass']


def _side_compile(side: str, logical: Optional[str], column: Optional[dict], step_list: List[dict], where: str, ctx) -> Optional[dict]:
    """the steps of a side as a batch runs them: { stepList, typeClass, column (the column the value still is), readList
    [(table, column)] }; None when a step needs what is not there"""
    out: List[dict] = []
    read_list: List[Tuple[dict, dict]] = []
    type_class = type_class_of((column or {}).get('type'))
    is_ok = True
    for step in step_list or []:
        op = step.get('op')
        if op in OP_DESCRIPTIVE:
            ctx.problem_add('note', where, f'described, not checked: {step.get("description") or step.get("name") or op}')
            continue
        problem = step_check(step, is_comparison=True)
        if problem:
            ctx.problem_add('error', where, problem)
            is_ok = False
            continue
        warning = None if op in ('lookup', 'option-label') else step_type_problem(step, type_class)
        if warning:
            ctx.problem_add('warning', where, warning)
        if op == 'lookup':
            target_list = list((column or {}).get('targetList') or [])
            named = str(step.get('table') or '') or (target_list[0] if target_list else '')
            at = (column or {}).get('logical') or logical or ''
            if not named or (column or {}).get('type') not in LOOKUP_TYPE_SET:
                ctx.problem_add('error', where, f'the step reading {step["column"]} of a record referred to is for a lookup, and the {side} value it is given ({at}) is none' if (column or {}).get('type') not in LOOKUP_TYPE_SET
                                else f'the {side} column {at} does not say which table it refers to (no targetList in the reading): name it (table of the step)')
                return None
            if target_list and named not in target_list:
                ctx.problem_add('warning', where, f'the {side} column {at} refers to {", ".join(target_list)}, and its records are looked for in {named}')
            elif len(target_list) > 1:
                ctx.problem_add('note', where, f'the {side} column {at} refers to several tables ({", ".join(target_list)}): its records are looked for in {named} alone')
            table = ctx.table_get(side, named)
            if not table:
                ctx.missing_add('table-missing', where, f'the table {named} the {side} column {at} refers to is not a table of the plan: copy it into the plan from its database', side=side, table=named, isReferred=True)
                return None
            column = next((one for one in table.get('columnList') or [] if one['logical'] == step['column']), None)
            if not column:
                ctx.missing_add('column-missing', where, f'the table {named} the {side} column {at} refers to has no column {step["column"]}', side=side, table=named, column=step['column'], isReferred=True)
                return None
            unreadable = column_unreadable_reason(column)
            if unreadable:
                ctx.problem_add('error', where, f'the column {step["column"]} of {named} is read of the records the {side} column {at} refers to, and cannot be: {unreadable}')
                return None
            type_class = type_class_of(column.get('type'))
            read_list.append((table, column))
            out.append({'op': 'lookup', **({'name': step['name']} if step.get('name') else {}), 'column': step['column'], 'columnName': column.get('name') or step['column'], 'table': named,
                        'tableName': table.get('name') or named})
            continue
        if op == 'option-label':
            choice = (column or {}).get('choice')
            found = (ctx.source_choice_by if side == 'source' else ctx.target_choice_by).get(choice or '')
            if not found:
                if choice:
                    ctx.missing_add('choice-missing', where, f'the option set {choice} of the {side} value is not defined: its labels are not known', side=side, choice=choice)
                else:
                    ctx.problem_add('error', where, f'a label is of an option, and the {side} value the step is given uses no option set')
                return None
            out.append({'op': 'map', 'name': step.get('name') or 'label', 'map': {str(option.get('value')): option.get('label') for option in found.get('optionList') or []}, 'onMissing': 'keep', 'isLabel': True})
            type_class, column = 'text', None
            continue
        type_class = step_type_class_after(step, type_class)
        if op not in KEEP_OP_SET:
            column = None
        out.append(dict(step))
    return {'stepList': out, 'typeClass': type_class, 'column': column, 'readList': read_list} if is_ok else None


def path_text(logical: Optional[str], step_list: List[dict]) -> str:
    """a value of a side in a few words: its column, what it goes on to in the records referred to, its steps"""
    path, said = logical or '', []
    for step in step_list:
        if step.get('op') == 'lookup':
            path += f'.{step["column"]}'
        else:
            said.append('its label' if step.get('isLabel') else step_text(step))
    if not path:
        return ' → '.join(said)
    return path + (f' ({" → ".join(said)})' if said else '')


def _is_plain(rule: dict, leaf: dict, compiled: Dict[str, dict]) -> bool:
    """whether a rule is one comparison of two values of one class, with nothing only an expression does: compiled and
    judged as a pipeline always was"""
    if not logic_is_empty(rule.get('match')) or (leaf.get('test') or 'same') != 'same' or leaf.get('as'):
        return False
    if any(step.get('op') in ('lookup', 'option-label') for side in SIDE_LIST for step in leaf.get(STEP_KEY[side]) or []):
        return False
    a, b = compiled['source']['typeClass'], compiled['target']['typeClass']
    return not a or not b or a == b


def pipeline_compile(rule: dict, where: str, ctx) -> Optional[dict]:
    """what a rule compared through steps adds to itself as a batch runs it: { stepList, targetStepList, label }, and
    unless it is plain { match, recordRead }. A leaf of match: { source, sourceName, stepList, test, as, target,
    targetName, targetStepList, sourceText, targetText }. recordRead: [{ side, key, table, columnList }], the records
    read of each table a side refers to. None when what it needs is not there, or it says something wrongly (said)"""
    compiled_by: Dict[int, Dict[str, dict]] = {}
    read_by: Dict[Tuple[str, str], dict] = {}
    is_ok = True

    def leaf_compile(leaf: dict) -> dict:
        nonlocal is_ok
        out: Dict[str, dict] = {}
        for side, column_by in (('source', ctx.source_column_by), ('target', ctx.target_column_by)):
            logical = leaf.get(side)
            column = column_by.get(logical) if logical else None
            if logical and not column:
                ctx.missing_add('column-missing', where, f'the {side} table has no column {logical}', side=side, column=logical)
                is_ok = False
                return leaf
            unreadable = column_unreadable_reason(column)
            if unreadable:
                ctx.problem_add('error', where, f'the {side} column {logical} is compared and cannot be read: {unreadable}')
                is_ok = False
                return leaf
            step_list = leaf.get(STEP_KEY[side]) or []
            if not logical and not any(step.get('op') == 'const' for step in step_list):
                ctx.problem_add('error', where, 'a pipeline with no source column starts with a constant')
                is_ok = False
                return leaf
            found = _side_compile(side, logical, column, step_list, where, ctx)
            if not found:
                is_ok = False
                return leaf
            out[side] = {**found, 'name': (column or {}).get('name') or logical}
            for table, read in found['readList']:
                key = (side, table['logical'])
                record = read_by.setdefault(key, {'side': side, 'key': table['logical'], 'table': {name: table.get(name) for name in TABLE_KEY_LIST}, 'columnList': []})
                if all(one['logical'] != read['logical'] for one in record['columnList']):
                    record['columnList'].append({'logical': read['logical'], 'isLookup': read.get('type') in LOOKUP_TYPE_SET})
        test = leaf.get('test') or 'same'
        source_class, target_class = _end_class(out['source']), _end_class(out['target'])
        as_class = 'text' if test != 'same' else leaf.get('as') or compare_class_of(source_class, target_class)
        if test == 'same' and not leaf.get('as') and source_class and target_class and as_class == 'text' and source_class != target_class:
            ctx.problem_add('warning', where, f'a {source_class} against a {target_class}: the values may never be the same')
        made = {'source': leaf.get('source'), 'sourceName': out['source']['name'], 'stepList': out['source']['stepList'], 'test': test, 'as': as_class,
                'target': leaf.get('target'), 'targetName': out['target']['name'], 'targetStepList': out['target']['stepList'],
                'sourceText': path_text(leaf.get('source'), out['source']['stepList']), 'targetText': path_text(leaf.get('target'), out['target']['stepList'])}
        compiled_by[id(made)] = out
        return made
    written = match_of(rule)
    match = logic_map(written, leaf_compile)
    if not is_ok:
        return None
    if not logic_is_group(match):
        out = {'stepList': match['stepList'], 'targetStepList': match['targetStepList']}
        if _is_plain(rule, written, compiled_by[id(match)]):
            return out
    else:
        out = {'stepList': [], 'targetStepList': []}
    return {**out, 'match': match, 'recordRead': list(read_by.values()), 'label': logic_text(match, leaf_text)}


def leaf_text(leaf: dict) -> str:
    return f'{leaf["sourceText"]} {TEST_WORD[leaf["test"]]} {leaf["targetText"]}'


def compiled_column_list(column: dict) -> Dict[str, List[str]]:
    """the columns of its two tables a rule compiled into an expression reads of each row"""
    return pipeline_column_list({'match': column['match']})


# ---------- the records its steps read

class _RecordWanted(Exception):
    """a record a step reads that is not read yet"""

    def __init__(self, table: str, rid: str):
        super().__init__(rid)
        self.table, self.rid = table, rid


def record_id_of(value: Any) -> str:
    return str(value).strip().strip('{}').lower()


def record_key(column_id: str, table: str) -> str:
    """the records of a table the steps of a rule read, among those read for a page (record_by)"""
    return f'{column_id}/{table}'


def pipeline_record_read(column: dict, pair_list: List[Tuple[dict, dict]], out: Dict[Tuple[str, str], Dict[str, dict]],
                         row_get_many: Callable[[str, dict, List[str], List[dict]], Dict[str, dict]]) -> None:
    """the records the steps of a rule read for a page of pairs of rows, put into out by (record_key, side): those the
    lookups of the rows refer to, then those the lookups of these refer to, each table in groups. A value a step
    refuses on the way reads nothing (the row says so when it is judged). row_get_many(side, table, ids, columns)"""
    from dmt.check.check_action import RowNotJudged, steps_apply
    read_by = {(one['side'], one['key']): one for one in column.get('recordRead') or []}
    for (side, table) in read_by:
        out[(record_key(column['id'], table), side)] = {}
    asked: Dict[Tuple[str, str], set] = {key: set() for key in read_by}
    leaf_list = logic_leaf_list(column['match'])
    walk_list = [(side, at, leaf) for leaf in leaf_list for at, side in enumerate(SIDE_LIST) if any(step.get('op') == 'lookup' for step in leaf[STEP_KEY[side]])]
    while True:
        wanted: Dict[Tuple[str, str], List[str]] = {}
        for side, at, leaf in walk_list:
            def record_get(step: dict, value: Any) -> Any:
                key = (side, step['table'])
                rid = record_id_of(value)
                found = out[(record_key(column['id'], step['table']), side)].get(rid)
                if found is None:
                    if rid in asked[key]:
                        raise RowNotJudged('not there')
                    raise _RecordWanted(step['table'], rid)
                return found.get(step['column'])
            for pair in pair_list:
                try:
                    steps_apply(pair[at].get(leaf[side]), leaf[STEP_KEY[side]], pair[at], '', side, record_get)
                except _RecordWanted as one:
                    key = (side, one.table)
                    if one.rid not in asked[key]:
                        asked[key].add(one.rid)
                        wanted.setdefault(key, []).append(one.rid)
                except RowNotJudged:
                    pass
        if not wanted:
            return
        for (side, table), id_list in wanted.items():
            read = read_by[(side, table)]
            out[(record_key(column['id'], table), side)].update(row_get_many(side, read['table'], id_list, read['columnList']))


# ---------- judging

def _why_of(leaf: dict, expected: Any, actual: Any, unread: str) -> str:
    """the kind of a difference: value | source-empty | target-empty | source-unread | target-unread (a value that is
    none of what both are read as) | not-contains | not-contained"""
    if unread:
        return f'{unread}-unread'
    if is_empty(expected):
        return 'source-empty'
    if is_empty(actual):
        return 'target-empty'
    return WHY_VALUE if leaf['test'] == 'same' else f'not-{leaf["test"]}'


def leaf_judge(column: dict, leaf: dict, source_row: dict, target_row: dict, record_by: dict, trace: Optional[dict] = None) -> dict:
    """one comparison of a pair of rows: { isSame, source, target, expected, actual, why? }. trace: given, the value
    after each step of each side is put into it ({ source: [...], target: [...] }). A value a step refuses, a record
    not there: RowNotJudged"""
    from dmt.check.check_action import CAUSE_RECORD_NOT_FOUND, RowNotJudged, steps_apply
    name = column.get('target') or column.get('source')
    said: Dict[str, Any] = {}
    for side, row, key in (('source', source_row, 'expected'), ('target', target_row, 'actual')):
        def record_get(step: dict, value: Any) -> Any:
            found = (record_by.get((record_key(column['id'], step['table']), side)) or {}).get(record_id_of(value))
            if found is None:
                raise RowNotJudged(f'the record {value} the {side} refers to is not in {step["table"]}', cause=CAUSE_RECORD_NOT_FOUND, column=name, side=side, record=value, table=step['table'])
            return found.get(step['column'])
        raw = row.get(leaf[side]) if leaf.get(side) else None
        value_list = [raw]
        if trace is not None:
            trace[side] = value_list
        said[side] = raw
        said[key] = steps_apply(raw, leaf[STEP_KEY[side]], row, column.get(side) or name, side, record_get, value_list)
    if leaf['test'] == 'same':
        is_same, unread = value_same_as(said['expected'], said['actual'], leaf['as'])
    else:
        a, b = (said['expected'], said['actual']) if leaf['test'] == 'contains' else (said['actual'], said['expected'])
        is_same, unread = value_contains(a, b), ''
    return {'isSame': is_same, **said, **({} if is_same else {'why': _why_of(leaf, said['expected'], said['actual'], unread)})}


def _decide(node: dict, result_iter) -> Optional[bool]:
    """what an expression says of its leaves when some could not be judged (None): what is decided without them, else
    None. An OR of which one holds is the same whatever the others are; an AND of which one does not, different"""
    if not logic_is_group(node):
        return next(result_iter)
    result_list = [_decide(item, result_iter) for item in node.get('itemList') or [] if not logic_is_empty(item)]
    if node['op'] == 'not':
        return None if result_list[0] is None else not result_list[0]
    decisive = node['op'] == 'or'
    if any(one is decisive for one in result_list):
        return decisive
    return None if any(one is None for one in result_list) else not decisive


def pipeline_verdict(column: dict, source_row: dict, target_row: dict, record_by: dict, is_traced: bool = False) -> dict:
    """the expression of a rule judged on a pair of rows, every comparison of it: { isSame: true | false | None (it
    cannot be said), leafList, error? (the first refusal, when nothing is said without it) }. A leaf as leaf_judge
    answers it, or { isSame: None, reason, ... } of one that could not be judged; traced, with trace"""
    from dmt.check.check_action import RowNotJudged
    leaf_list, error = [], None
    for leaf in logic_leaf_list(column['match']):
        trace: Optional[dict] = {} if is_traced else None
        try:
            one = leaf_judge(column, leaf, source_row, target_row, record_by, trace)
        except RowNotJudged as refused:
            error = error or refused
            one = {'isSame': None, 'reason': str(refused), **refused.detail}
        leaf_list.append({**one, 'trace': trace} if is_traced else one)
    result = _decide(column['match'], iter([one['isSame'] for one in leaf_list]))
    return {'isSame': result, 'leafList': leaf_list, **({'error': error} if result is None else {})}


def _shown(value: Any) -> str:
    return '—' if is_empty(value) else str(value)


def pipeline_judge(column: dict, source_row: dict, target_row: dict, record_by: dict) -> Optional[dict]:
    """a pair of rows held together by the expression of a rule: None when the column is the same, else what differs, as
    any way of comparing says it ({ column, source, expected?, target, actual?, why, as }). Of several comparisons:
    part expression, expected and actual the values of those that do not hold, and each of them in testList
    [{ sourceText, test, targetText, isSame, source?, expected?, target?, actual?, why?, as, reason? }]"""
    verdict = pipeline_verdict(column, source_row, target_row, record_by)
    if verdict['isSame'] is None:
        raise verdict['error']
    if verdict['isSame']:
        return None
    name = column.get('target') or column.get('source')
    leaf_list = logic_leaf_list(column['match'])
    if not logic_is_group(column['match']):
        leaf, one = leaf_list[0], verdict['leafList'][0]
        return {'column': name, 'source': one['source'], 'target': one['target'], **({'expected': one['expected']} if leaf['stepList'] else {}),
                **({'actual': one['actual']} if leaf['targetStepList'] else {}), 'why': one['why'], 'as': leaf['as']}
    test_list = []
    for leaf, one in zip(leaf_list, verdict['leafList']):
        test_list.append({'sourceText': leaf['sourceText'], 'test': leaf['test'], 'targetText': leaf['targetText'], 'isSame': one['isSame'], **({key: one[key] for key in ('source', 'expected', 'target', 'actual')} if one['isSame'] is not None else {'reason': one['reason']}),
                          **({'why': one['why']} if one.get('why') else {}), 'as': leaf['as']})
    judged = [(leaf, one) for leaf, one in zip(leaf_list, verdict['leafList']) if one['isSame'] is not None]
    shown = [pair for pair in judged if not pair[1]['isSame']] or judged
    return {'column': name, 'part': 'expression', 'source': source_row.get(column.get('source')) if column.get('source') else None, 'target': target_row.get(column['target']),
            'expected': ', '.join(f'{leaf["sourceText"] or "constant"}: {_shown(one["expected"])}' for leaf, one in shown),
            'actual': ', '.join(f'{leaf["targetText"]}: {_shown(one["actual"])}' for leaf, one in shown), 'testList': test_list}


# ---------- one pair of rows drawn (doc/chk_impl_ui.md#how-a-pair-was-judged)

def match_drawn(column: dict) -> dict:
    """the expression of a rule compared through steps as it is drawn: its own, or the one comparison a plain one is"""
    if column.get('match'):
        return column['match']
    return {'source': column.get('source'), 'sourceName': column.get('sourceName'), 'stepList': column.get('stepList') or [], 'test': 'same', 'as': '',
            'target': column.get('target'), 'targetName': column.get('targetName'), 'targetStepList': column.get('targetStepList') or []}


def trace_of(column: dict, source_row: dict, target_row: dict, record_by: dict) -> dict:
    """every value on its way through the comparisons of a rule, for one pair of rows: { isSame, leafList: [{ isSame,
    source: [value, after each step...], target: [...], why?, reason?, side? }] }"""
    from dmt.check.check_action import RowNotJudged, _shown_value, steps_apply

    def cut(value_list: Optional[list]) -> list:
        return [_shown_value(value) for value in value_list or []]
    if column.get('match'):
        verdict = pipeline_verdict(column, source_row, target_row, record_by, is_traced=True)
        return {'isSame': verdict['isSame'], 'leafList': [{'isSame': one['isSame'], 'source': cut(one['trace'].get('source')), 'target': cut(one['trace'].get('target')),
                                                           **{key: one[key] for key in ('why', 'reason', 'side') if one.get(key)}} for one in verdict['leafList']]}
    trace: Dict[str, list] = {'source': [source_row.get(column['source']) if column.get('source') else None], 'target': [target_row.get(column['target'])]}
    name = column.get('target') or column.get('source')
    try:
        expected = steps_apply(trace['source'][0], column.get('stepList') or [], source_row, column.get('source') or name, 'source', None, trace['source'])
        actual = steps_apply(trace['target'][0], column.get('targetStepList') or [], target_row, name, 'target', None, trace['target'])
    except RowNotJudged as refused:
        return {'isSame': None, 'leafList': [{'isSame': None, 'source': cut(trace['source']), 'target': cut(trace['target']), 'reason': str(refused), 'side': refused.detail.get('side') or 'source'}]}
    is_same = value_equal(expected, actual, column.get('kind') or '')
    return {'isSame': is_same, 'leafList': [{'isSame': is_same, 'source': cut(trace['source']), 'target': cut(trace['target']), **({} if is_same else {'why': _why_of({'test': 'same'}, expected, actual, '')})}]}
