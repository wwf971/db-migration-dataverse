"""The rules of a row-compare action (doc/chk_impl_action.md#column-rules): how a source row finds its
row in the target (identify), and how each column of the pair is judged the same (a column rule).

    identify   how a source row finds its row in the target: a query answering exactly one row of the
               target for each source row (none: missing, several: ambiguous, its values empty: failed)
               { by: guid }                                   the same id (the default)
               { by: key, columnList: [{ source, target, stepList? }] }   the same values in these columns
                                                              (one column, or several all the same)
               { by: expression, expression }                 pairs of columns joined by a logic expression
                                                              (dmt/logic): a leaf { source, target, stepList? }
                                                              holds of the target rows holding the source
                                                              value (through its steps) in their target column

    rule       { source?, target?, compare, stepList?, targetStepList?, lookup?, choice?, reason?, note? }
      same       the same value, as the type of the column means it (the default)
      pipeline   the target holds what the source value becomes through stepList (dmt/etl); with
                 targetStepList, the value of the target goes through steps too before the two are held
                 together. With no source column, a pipeline starts from nothing (a constant)
      lookup     lookup { by: id, isNameChecked? } the same record: the same id, and with isNameChecked
                 the same primary name; { by: name } the same primary name, the ids left alone;
                 { by: record, table?: { source?, target? }, match } the records the two refer to,
                 each in the table its lookup refers to (table: which one, for a lookup of several),
                 hold the same values: match is a logic expression (dmt/logic) whose leaves are pairs
                 of columns of the two records, { source, target }, each the same as its type means
      choice     choice { by: value } the same option value; { by: label } the same label; { by: map,
                 map } through an option set map: { from: mig-plan, param, key } one of a migration plan
                 given to the plan, { from: plan, key } one of the plan, { from: inline, optionList, onMissing }
      ignore     not compared: the same as a pipeline ending in the operator abandon (廃棄)

Rules are written in an action (inline), or taken from the table map of a migration plan
(rule_list_of_table_map: what the migration wrote is what the check expects), or proposed from the
names of the columns (rule_list_propose). rule_compile turns one into what a batch runs: every name
resolved against the tables as read, every way of comparing a pipeline.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from dmt.core.error import invalid
from dmt.logic import logic_check, logic_is_empty, logic_leaf_list, logic_map, logic_text
from dmt.etl import OP_DESCRIPTIVE, step_check, step_list_is_abandoned, step_list_text, step_type_class_after, step_type_problem, type_class_of
from dmt.plan.plan_choice import ON_MISSING_LIST
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, SYSTEM_COLUMN_REASON, column_unreadable_reason, type_compatible
from dmt.suggest import EXCLUDE_DEFAULT, column_match

COMPARE_LIST = ['same', 'pipeline', 'lookup', 'choice', 'ignore']
IDENTIFY_BY_LIST = ['guid', 'key', 'expression']
LOOKUP_BY_LIST = ['id', 'name', 'record']
CHOICE_BY_LIST = ['value', 'label', 'map']
CHOICE_MAP_FROM_LIST = ['mig-plan', 'plan', 'inline']


# ---------- rules as they are written

def rule_check(rule: dict) -> dict:
    """a rule as it may be written: refused otherwise. Answers it without what its way of comparing does not use"""
    if not isinstance(rule, dict):
        raise invalid('a column rule is { source?, target?, compare, ... }')
    compare = rule.get('compare') or 'same'
    if compare not in COMPARE_LIST:
        raise invalid(f'a column is compared one of these ways: {", ".join(COMPARE_LIST)}')
    if not rule.get('source') and not rule.get('target'):
        raise invalid('a column rule names a source column, a target column, or both')
    out: Dict[str, Any] = {'compare': compare}
    for key in ('source', 'target', 'reason', 'note'):
        if rule.get(key):
            out[key] = str(rule[key])
    if compare == 'pipeline':
        for key in ('stepList', 'targetStepList'):
            step_list = rule.get(key) or []
            if not isinstance(step_list, list):
                raise invalid(f'{key} is a list of steps')
            for step in step_list:
                problem = step_check(step)
                if problem:
                    raise invalid(problem)
            if step_list:
                out[key] = step_list
    if compare == 'lookup':
        lookup = rule.get('lookup') or {}
        if lookup.get('by', 'id') not in LOOKUP_BY_LIST:
            raise invalid(f'a lookup is compared by one of {LOOKUP_BY_LIST}')
        by = lookup.get('by') or 'id'
        out['lookup'] = {'by': by, **({'isNameChecked': True} if lookup.get('isNameChecked') and by == 'id' else {})}
        if by == 'record':
            out['lookup'].update(lookup_record_check(lookup))
    if compare == 'choice':
        choice = rule.get('choice') or {}
        by = choice.get('by') or 'value'
        if by not in CHOICE_BY_LIST:
            raise invalid(f'an option set column is compared by one of {CHOICE_BY_LIST}')
        out['choice'] = {'by': by}
        if by == 'map':
            out['choice']['map'] = choice_map_ref_check(choice.get('map'))
    return out


def lookup_record_check(lookup: dict) -> dict:
    """what a lookup compared by the records it refers to says: the tables (for a lookup of several)
    and the expression of pairs of their columns. Its form is checked here; a pair not complete yet
    is kept, and is a problem of the plan when it is resolved (a rule is drawn while it is made)"""
    out: Dict[str, Any] = {}
    table = lookup.get('table') or {}
    if not isinstance(table, dict):
        raise invalid('the tables of the records a lookup refers to are { source?, target? }')
    if table.get('source') or table.get('target'):
        out['table'] = {side: str(table[side]) for side in ('source', 'target') if table.get(side)}
    match = lookup.get('match')
    problem = next((one for one in logic_check(match, lambda leaf: [], what='the columns of the records referred to') if one['level'] == 'error'), None)
    if problem:
        raise invalid(problem['message'])
    out['match'] = logic_map(match, lambda leaf: {'source': str(leaf.get('source') or ''), 'target': str(leaf.get('target') or '')}) if not logic_is_empty(match) else {'op': 'and', 'itemList': []}
    return out


def choice_map_ref_check(ref: Any) -> dict:
    if not isinstance(ref, dict) or ref.get('from') not in CHOICE_MAP_FROM_LIST:
        raise invalid(f'an option set map is named { {"from": " | ".join(CHOICE_MAP_FROM_LIST)} }: one of a migration plan given to the plan (param, key), one of the plan (key), or its own (optionList)')
    if ref['from'] == 'mig-plan':
        if not ref.get('param') or not ref.get('key'):
            raise invalid('an option set mapping of a migration plan names the parameter of the migration plan and the key of the mapping')
        return {'from': 'mig-plan', 'param': str(ref['param']), 'key': str(ref['key'])}
    if ref['from'] == 'plan':
        if not ref.get('key'):
            raise invalid('an option set map of the plan names its key')
        return {'from': 'plan', 'key': str(ref['key'])}
    if ref.get('onMissing', 'fail') not in ON_MISSING_LIST:
        raise invalid(f'onMissing is one of {ON_MISSING_LIST}')
    return {'from': 'inline', 'optionList': [{'source': pair.get('source'), 'target': pair.get('target')} for pair in ref.get('optionList') or []], 'onMissing': ref.get('onMissing') or 'fail'}


IDENTIFY_EXPRESSION_EMPTY = 'rows found by an expression name at least one pair of columns'


def _identify_pair_check(one: Any, what: str) -> dict:
    """a pair of columns a row is found by (a column of a key, a leaf of an expression): { source, target, stepList? }"""
    if not isinstance(one, dict) or not one.get('source') or not one.get('target'):
        raise invalid(f'{what} names a source column and a target column')
    for step in one.get('stepList') or []:
        problem = step_check(step)
        if problem:
            raise invalid(problem)
    return {'source': str(one['source']), 'target': str(one['target']), **({'stepList': one['stepList']} if one.get('stepList') else {})}


def identify_check(identify: Any) -> dict:
    """how a row of the source finds its row of the target, as it may be written: refused otherwise"""
    identify = identify or {}
    by = identify.get('by') or 'guid'
    if by not in IDENTIFY_BY_LIST:
        raise invalid(f'the row of the target is found by one of {IDENTIFY_BY_LIST}')
    if by == 'guid':
        return {'by': 'guid'}
    if by == 'expression':
        expression = identify.get('expression')
        problem = next((one for one in logic_check(expression, lambda leaf: [], what='the expression a row is found by') if one['level'] == 'error'), None)
        if problem:
            raise invalid(problem['message'])
        if not logic_leaf_list(expression):
            raise invalid(IDENTIFY_EXPRESSION_EMPTY)
        return {'by': 'expression', 'expression': logic_map(expression, lambda leaf: _identify_pair_check(leaf, 'a pair of columns of the expression'))}
    column_list = [_identify_pair_check(one, 'a column of the key') for one in identify.get('columnList') or []]
    if not column_list:
        raise invalid('rows found by a key name the columns of the key')
    return {'by': 'key', 'columnList': column_list}


def identify_pair_list(identify: Optional[dict]) -> List[dict]:
    """the pairs of columns a way of finding a row names, as written or compiled: the columns of its key,
    the leaves of its expression in the order they are met; none of the same id"""
    identify = identify or {}
    if identify.get('by') == 'key':
        return list(identify.get('columnList') or [])
    if identify.get('by') == 'expression':
        return logic_leaf_list(identify.get('expression'))
    return []


# ---------- rules proposed from the names, and taken from a table map

# the columns the platform writes itself, beyond those a person leaves out (suggest EXCLUDE_DEFAULT:
# who made and changed a row, and when): never compared, with why
COLUMN_PLATFORM_REASON = {logical: reason for logical, reason in SYSTEM_COLUMN_REASON.items() if logical not in EXCLUDE_DEFAULT}
REASON_EXCLUDED = 'left out when the columns were matched'


def rule_list_propose(source_table: dict, target_table: dict, exclude_list: Optional[List[str]] = None) -> List[dict]:
    """The rules of a pair of tables proposed from their columns (doc/chk_impl_action.md#rules-proposed):
    the columns of the two tables are matched by their names and types (dmt/suggest column_match: the
    same logical name, the same but for its prefix, the same display name, names alike), and each
    pair compared the way its types call for: a lookup by its id, an option set by its value, anything
    else as the same value. Not compared, with why: a column left out (exclude_list: logical or display
    names; None: the default, who made and changed a row and when), a column the platform writes
    itself, a column no column of the target was matched to"""
    found = column_match(source_table, target_table, exclude_list)
    pair_by = {pair['source']: pair for pair in found['pairList']}
    excluded = set(found['excludeList'])
    target_by = {column['logical']: column for column in target_table.get('columnList') or []}
    out = []
    for column in source_table.get('columnList') or []:
        logical = column['logical']
        if logical == source_table.get('primaryId'):
            continue
        pair = pair_by.get(logical)
        target = target_by.get(pair['target']) if pair else None
        if logical in excluded:
            out.append({'source': logical, **({'target': logical} if logical in target_by else {}), 'compare': 'ignore', 'reason': REASON_EXCLUDED})
        elif logical in COLUMN_PLATFORM_REASON:
            out.append({'source': logical, **({'target': logical} if logical in target_by else {}), 'compare': 'ignore', 'reason': COLUMN_PLATFORM_REASON[logical]})
        elif column_unreadable_reason(column) or column_unreadable_reason(target or target_by.get(logical)):
            # a column a row never answers, on either side (the target matched, or of the same name though its
            # type kept it from being matched): never read, so never compared
            other = target or target_by.get(logical)
            out.append({'source': logical, **({'target': other['logical']} if other else {}), 'compare': 'ignore',
                        'reason': column_unreadable_reason(column) or column_unreadable_reason(other)})
        elif not target:
            # a column of the same name whose type cannot carry its values is said so: a person chooses how
            same = target_by.get(logical)
            if same and not type_compatible(column.get('type'), same.get('type')):
                out.append({'source': logical, 'target': logical, 'compare': 'ignore', 'reason': f'{column.get("type")} against {same.get("type")}: choose how they are compared'})
            else:
                out.append({'source': logical, 'compare': 'ignore', 'reason': 'no column of the target was matched to it'})
        else:
            # a pair found by more than the same logical name says how it was found
            note = {} if target['logical'] == logical else {'note': f'matched to {target["logical"]}: {", ".join(pair["reasonList"])}'}
            if not type_compatible(column.get('type'), target.get('type')):
                out.append({'source': logical, 'target': target['logical'], 'compare': 'ignore', 'reason': f'{column.get("type")} against {target.get("type")}: choose how they are compared'})
            elif target.get('type') in LOOKUP_TYPE_SET:
                out.append({'source': logical, 'target': target['logical'], 'compare': 'lookup', 'lookup': {'by': 'id'}, **note})
            elif column.get('type') in CHOICE_TYPE_SET and column.get('choice') and target.get('choice'):
                out.append({'source': logical, 'target': target['logical'], 'compare': 'choice', 'choice': {'by': 'value'}, **note})
            else:
                out.append({'source': logical, 'target': target['logical'], 'compare': 'same', **note})
    return out


def rule_list_of_table_map(table_map: dict, source_table: dict, target_table: dict, table_map_by_target: Dict[str, dict], schema_param: str) -> Tuple[List[dict], List[str]]:
    """The rules a table map of a migration plan means (its view by the logical names of its tables:
    dmt/mig/mig_plan.py map_view_of): what the migration writes into a column is what the check expects
    to find there. Answers the rules and what was left out, in words. schema_param: the parameter of the
    migration plan its option set mappings are of.

        copy        the same value; through its steps, a pipeline; a lookup, the same record: by its id,
                    or by its name when the table it refers to is found by key (its ids differ)
        choice      through the option set mapping it names (of the migration plan, or its own)
        const       the constant
        skip, undecided   not compared
    """
    target_by = {column['logical']: column for column in target_table.get('columnList') or []}
    rule_list: List[dict] = []
    note_list: List[str] = []
    for entry in table_map.get('columnList') or []:
        process = entry.get('process') or 'undecided'
        source, target = entry.get('source'), entry.get('target')
        if process in ('skip', 'undecided'):
            if source:
                rule_list.append({'source': source, 'compare': 'ignore', 'reason': entry.get('reason') or ('not migrated' if process == 'skip' else 'undecided in the migration plan')})
            continue
        if (source and source == source_table.get('primaryId')) or (target and target == target_table.get('primaryId')):
            continue  # the id: what a row is found by, not a column compared
        if process == 'const':
            rule_list.append({'target': target, 'compare': 'pipeline', 'stepList': [{'op': 'const', 'value': entry.get('value')}]})
            continue
        if process == 'choice':
            if entry.get('choiceMap'):
                ref: Optional[dict] = {'from': 'mig-plan', 'param': schema_param, 'key': entry['choiceMap']}
            elif entry.get('choiceMapInline') is not None:
                ref = {'from': 'inline', 'optionList': list(entry['choiceMapInline'].get('optionList') or []), 'onMissing': entry.get('onMissing') or entry['choiceMapInline'].get('onMissing') or 'fail'}
            else:
                ref = None
            rule_list.append({'source': source, 'target': target, 'compare': 'choice', 'choice': {'by': 'map', 'map': ref} if ref else {'by': 'value'}})
            continue
        step_list = [dict(step) for step in entry.get('stepList') or [] if step.get('op') not in OP_DESCRIPTIVE]
        described = [step for step in entry.get('stepList') or [] if step.get('op') in OP_DESCRIPTIVE]
        if described:
            note_list.append(f'{source or target}: {len(described)} steps only described in the migration plan are not checked')
        tcol = target_by.get(target or '')
        if step_list:
            rule_list.append({'source': source, 'target': target, 'compare': 'pipeline', 'stepList': step_list})
        elif tcol and tcol.get('type') in LOOKUP_TYPE_SET:
            referred = next((logical for logical in tcol.get('targetList') or [] if logical in table_map_by_target), None)
            is_by_key = bool(referred) and (table_map_by_target[referred].get('match') or 'guid') == 'key'
            rule_list.append({'source': source, 'target': target, 'compare': 'lookup', 'lookup': {'by': 'name' if is_by_key else 'id'},
                              **({'note': f'{referred} is found by key in the migration: its ids differ, the names are compared'} if is_by_key else {})})
        else:
            rule_list.append({'source': source, 'target': target, 'compare': 'same'})
    return rule_list, note_list


def identify_of_table_map(table_map: dict) -> dict:
    match = table_map.get('match') or 'guid'
    if match == 'guid':
        return {'by': 'guid'}
    if match == 'key':
        return {'by': 'key', 'columnList': [{'source': one.get('source'), 'target': one.get('target'), **({'stepList': one['stepList']} if one.get('stepList') else {})}
                                            for one in table_map.get('matchColumnList') or []]}
    raise invalid('the rows of an N:N relationship (an intersect table) are not checked yet')


# ---------- compiling

class RuleContext:
    """what a rule is compiled against: the two tables as read, their option sets, the option set maps
    it may name, and where the problems go"""

    def __init__(self, source_table: dict, target_table: dict, source_choice_by: Dict[str, dict], target_choice_by: Dict[str, dict],
                 choice_map_get: Callable[[dict], Tuple[Optional[dict], str]], problem_add: Callable[[str, str, str], None],
                 table_get: Optional[Callable[[str, str], Optional[dict]]] = None, missing_add: Optional[Callable[..., None]] = None):
        self.source_table, self.target_table = source_table, target_table
        # another table of a side, as read (the table a lookup refers to): table_get(side, logical)
        self.table_get = table_get or (lambda side, logical: None)
        self.source_column_by = {column['logical']: column for column in source_table.get('columnList') or []}
        self.target_column_by = {column['logical']: column for column in target_table.get('columnList') or []}
        self.source_choice_by, self.target_choice_by = source_choice_by, target_choice_by
        self.choice_map_get = choice_map_get
        self.problem_add = problem_add
        # a dependency not as expected (doc/chk_impl.md#dependencies): a column, an option set, a table a
        # lookup refers to, a mapping of a migration plan that is not there. missing_add(kind, where, message,
        # **detail): an abnormality, and what needs it is left out; not given, it is an error
        self.missing_add = missing_add or (lambda kind, where, message, **detail: problem_add('error', where, message))


def _step_list_compile(step_list: List[dict], column_type: Optional[str], where: str, ctx: RuleContext) -> List[dict]:
    out = []
    type_class = type_class_of(column_type)
    for step in step_list or []:
        if step.get('op') in OP_DESCRIPTIVE:
            ctx.problem_add('note', where, f'described, not checked: {step.get("description") or step.get("name") or step.get("op")}')
            continue
        problem = step_check(step)
        if problem:
            ctx.problem_add('error', where, problem)
        warning = step_type_problem(step, type_class)
        if warning:
            ctx.problem_add('warning', where, warning)
        type_class = step_type_class_after(step, type_class)
        out.append(dict(step))
    return out


def _label_map(choice: dict) -> Dict[str, Any]:
    return {str(option.get('value')): option.get('label') for option in choice.get('optionList') or []}


def rule_compile(rule: dict, index: int, ctx: RuleContext) -> Optional[dict]:
    """a rule as a batch runs it: { id, source, target, sourceType, targetType, compare, judge: equal |
    ignore, stepList, targetStepList, kind (how the two values are held together), lookup?, label }.
    None when it cannot be compiled (the problem is said)"""
    compare = rule.get('compare') or 'same'
    source, target = rule.get('source'), rule.get('target')
    where = str(source or target)
    scol = ctx.source_column_by.get(source) if source else None
    tcol = ctx.target_column_by.get(target) if target else None
    out: Dict[str, Any] = {'id': f'c{index}', 'source': source, 'target': target, 'sourceName': (scol or {}).get('name') or source, 'targetName': (tcol or {}).get('name') or target,
                           'sourceType': (scol or {}).get('type'), 'targetType': (tcol or {}).get('type'), 'compare': compare, 'judge': 'equal', 'stepList': [], 'targetStepList': [],
                           'kind': (tcol or {}).get('type') or '', 'isSourceLookup': (scol or {}).get('type') in LOOKUP_TYPE_SET, 'isTargetLookup': (tcol or {}).get('type') in LOOKUP_TYPE_SET}
    for key in ('reason', 'note'):
        if rule.get(key):
            out[key] = rule[key]
    if source and not scol:
        ctx.missing_add('column-missing', where, f'the source table has no column {source}', side='source', column=source, isIgnored=compare == 'ignore')
        if compare != 'ignore':
            return None
    if compare == 'ignore':
        return {**out, 'judge': 'ignore', 'stepList': [{'op': 'abandon'}], 'label': 'not compared' + (f': {rule["reason"]}' if rule.get('reason') else '')}
    if not target:
        ctx.problem_add('error', where, f'compared ({compare}), the column names its target column')
        return None
    if not tcol:
        ctx.missing_add('column-missing', where, f'the target table has no column {target}', side='target', column=target)
        return None
    # a column a row never answers cannot be compared (a $select naming it is refused whole): the rule is
    # compiled as not compared and said, the rest of the action still is (doc/chk_impl_action.md#column-rules)
    for side, column in (('source', scol), ('target', tcol)):
        unreadable = column_unreadable_reason(column)
        if unreadable:
            ctx.problem_add('warning', where, f'the {side} column {column["logical"]} cannot be read ({unreadable}): not compared')
            return {**out, 'judge': 'ignore', 'stepList': [{'op': 'abandon'}], 'reason': unreadable, 'label': f'not compared: {unreadable}'}
    if compare == 'same':
        if not scol:
            ctx.problem_add('error', where, 'the same value of which column? The rule names no source column')
            return None
        if not type_compatible(scol.get('type'), tcol.get('type')):
            ctx.problem_add('warning', where, f'{scol.get("type")} against {tcol.get("type")}: the values may never be the same')
        return {**out, 'label': 'the same value'}
    if compare == 'pipeline':
        out['stepList'] = _step_list_compile(rule.get('stepList') or [], (scol or {}).get('type'), where, ctx)
        out['targetStepList'] = _step_list_compile(rule.get('targetStepList') or [], tcol.get('type'), where, ctx)
        if step_list_is_abandoned(out['stepList']):
            return {**out, 'judge': 'ignore', 'label': 'not compared'}
        if not scol and not any(step.get('op') == 'const' for step in out['stepList']):
            ctx.problem_add('error', where, 'a pipeline with no source column starts with a constant')
            return None
        label = step_list_text(out['stepList']) or 'the same value'
        if out['targetStepList']:
            label += f' = {step_list_text(out["targetStepList"])} of the target'
        return {**out, 'label': label}
    if not scol:
        ctx.problem_add('error', where, f'compared ({compare}), the column names its source column')
        return None
    if compare == 'lookup':
        lookup = {'by': (rule.get('lookup') or {}).get('by') or 'id', 'isNameChecked': bool((rule.get('lookup') or {}).get('isNameChecked'))}
        if not (out['isSourceLookup'] and out['isTargetLookup']):
            ctx.problem_add('error' if lookup['by'] == 'name' or lookup['isNameChecked'] else 'warning', where,
                            'not a lookup on both sides: ' + ('a name is only known of a lookup' if lookup['by'] == 'name' or lookup['isNameChecked'] else 'compared as a value'))
            if lookup['by'] == 'name' or lookup['isNameChecked']:
                return None
        if lookup['by'] == 'record':
            return _lookup_record_compile(rule.get('lookup') or {}, out, scol, tcol, where, ctx)
        if lookup['by'] == 'name':
            lookup['isNameChecked'] = False
        return {**out, 'kind': 'Lookup', 'lookup': lookup,
                'label': 'the same name' if lookup['by'] == 'name' else 'the same record (id and name)' if lookup['isNameChecked'] else 'the same record (id)'}
    # an option set column
    choice = rule.get('choice') or {}
    by = choice.get('by') or 'value'
    if by == 'value':
        return {**out, 'choice': {'by': 'value'}, 'label': 'the same option value'}
    source_choice = ctx.source_choice_by.get(scol.get('choice') or '')
    target_choice = ctx.target_choice_by.get(tcol.get('choice') or '')
    if by == 'label':
        for side, column, found in (('source', scol, source_choice), ('target', tcol, target_choice)):
            if not found:
                if column.get('choice'):
                    ctx.missing_add('choice-missing', where, f'the option set {column["choice"]} of the {side} column is not defined: its labels are not known', side=side, choice=column['choice'])
                else:
                    ctx.problem_add('error', where, f'the {side} column {column.get("logical")} uses no option set: it has no labels')
        if not source_choice or not target_choice:
            return None
        return {**out, 'kind': '', 'choice': {'by': 'label'}, 'label': 'the same label',
                'stepList': [{'op': 'map', 'name': 'label', 'map': _label_map(source_choice), 'onMissing': 'keep'}],
                'targetStepList': [{'op': 'map', 'name': 'label', 'map': _label_map(target_choice), 'onMissing': 'keep'}]}
    map_ref = choice.get('map') or {}
    found, problem = ctx.choice_map_get(map_ref)
    if not found:
        if map_ref.get('from') == 'mig-plan' and map_ref.get('key'):
            # a mapping of a migration plan parameter: a dependency, gone or of a migration plan not bound
            ctx.missing_add('choice-map-missing', where, problem, param=map_ref.get('param'), choiceMap=map_ref.get('key'))
        else:
            ctx.problem_add('error', where, problem or 'an option set column compared through a map names the map')
        return None
    for side, column, named in (('source', scol, (found.get('source') or {}).get('choice')), ('target', tcol, (found.get('target') or {}).get('choice'))):
        if named and column.get('choice') and named != column['choice']:
            ctx.problem_add('warning', where, f'the map {found.get("name") or ""} is of the option set {named}, the {side} column uses {column["choice"]}')
    if target_choice:
        value_set = {option.get('value') for option in target_choice.get('optionList') or []}
        lacking = [pair.get('target') for pair in found.get('optionList') or [] if pair.get('target') is not None and pair.get('target') not in value_set]
        if lacking:
            ctx.problem_add('warning', where, f'the map writes values the option set of the target lacks: {", ".join(str(value) for value in lacking[:6])}')
    table = {str(pair.get('source')): pair.get('target') for pair in found.get('optionList') or []}
    name = found.get('name') or 'option set map'
    return {**out, 'choice': {'by': 'map', 'name': name}, 'label': f'through the option set map {name}',
            'stepList': [{'op': 'map', 'name': name, 'map': table, 'onMissing': found.get('onMissing') or 'fail'}]}


TABLE_KEY_LIST = ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')


def _lookup_record_compile(said: dict, out: dict, scol: dict, tcol: dict, where: str, ctx: RuleContext) -> Optional[dict]:
    """a lookup compared by the records it refers to: the table of each side (the one its lookup refers
    to, or the one said of a lookup of several), the expression with every leaf a column of each, what
    is read of each record"""
    table_by: Dict[str, dict] = {}
    for side, column in (('source', scol), ('target', tcol)):
        target_list = list(column.get('targetList') or [])
        named = ((said.get('table') or {}).get(side)) or (target_list[0] if target_list else '')
        if not named:
            ctx.problem_add('error', where, f'the {side} column does not say which table it refers to (no targetList in the reading): name it (lookup.table.{side})')
            return None
        if target_list and named not in target_list:
            ctx.problem_add('warning', where, f'the {side} column refers to {", ".join(target_list)}, and its records are looked for in {named}')
        elif len(target_list) > 1:
            ctx.problem_add('note', where, f'the {side} column refers to several tables ({", ".join(target_list)}): its records are looked for in {named} alone')
        table = ctx.table_get(side, named)
        if not table:
            ctx.missing_add('table-missing', where, f'the table {named} the {side} column refers to is not a table of the plan: copy it into the plan from its database', side=side, table=named, isReferred=True)
            return None
        table_by[side] = table
    column_by = {side: {one['logical']: one for one in table_by[side].get('columnList') or []} for side in table_by}
    is_ok = True

    def leaf_compile(leaf: dict) -> dict:
        nonlocal is_ok
        if not leaf.get('source') or not leaf.get('target'):
            ctx.problem_add('error', where, 'a pair of columns of the records referred to names a column of each')
            is_ok = False
            return dict(leaf)
        found = {side: column_by[side].get(leaf.get(side) or '') for side in ('source', 'target')}
        for side in ('source', 'target'):
            if not found[side]:
                ctx.missing_add('column-missing', where, f'the {side} record\'s table {table_by[side]["logical"]} has no column {leaf.get(side)}', side=side,
                                table=table_by[side]['logical'], column=leaf.get(side), isReferred=True)
                is_ok = False
            elif column_unreadable_reason(found[side]):
                # read of every record referred to, as a key is: the records cannot be held together without it
                ctx.problem_add('error', where, f'the column {leaf.get(side)} of the {side} record\'s table {table_by[side]["logical"]} is read to hold the records together '
                                                f'and cannot be: {column_unreadable_reason(found[side])}')
                is_ok = False
        if found['source'] and found['target'] and not type_compatible(found['source'].get('type'), found['target'].get('type')):
            ctx.problem_add('warning', where, f'{leaf["source"]} ({found["source"].get("type")}) against {leaf["target"]} ({found["target"].get("type")}): the values may never be the same')
        return {'source': leaf.get('source'), 'target': leaf.get('target'), 'kind': (found['target'] or {}).get('type') or ''}
    match = said.get('match')
    if logic_is_empty(match):
        ctx.problem_add('error', where, 'a lookup compared by the records it refers to says which of their columns hold the same values')
        return None
    match = logic_map(match, leaf_compile)
    if not is_ok:
        return None
    read_of = {side: [{'logical': logical} for logical in dict.fromkeys(leaf[side] for leaf in logic_leaf_list(match))] for side in ('source', 'target')}
    text = logic_text(match, lambda leaf: leaf['source'] if leaf['source'] == leaf['target'] else f'{leaf["source"]} = {leaf["target"]}')
    return {**out, 'kind': 'Lookup', 'label': f'the same values in the records referred to: {text}',
            'lookup': {'by': 'record', 'isNameChecked': False, 'match': match, 'matchText': text,
                       'sourceTable': {key: table_by['source'].get(key) for key in TABLE_KEY_LIST}, 'targetTable': {key: table_by['target'].get(key) for key in TABLE_KEY_LIST},
                       'sourceRead': read_of['source'], 'targetRead': read_of['target']}}


def _identify_pair_compile(one: dict, ctx: RuleContext) -> Optional[dict]:
    """a pair of columns a row is found by, as a batch reads it; None when a column is not there (said:
    an abnormality leaving the action out, as a column of a key)"""
    scol, tcol = ctx.source_column_by.get(one.get('source')), ctx.target_column_by.get(one.get('target'))
    if not scol:
        ctx.missing_add('column-missing', 'key', f'the source table has no column {one.get("source")}', side='source', column=one.get('source'), use='key')
    if not tcol:
        ctx.missing_add('column-missing', 'key', f'the target table has no column {one.get("target")}', side='target', column=one.get('target'), use='key')
    if not scol or not tcol:
        return None
    return {'source': one['source'], 'target': one['target'], 'stepList': _step_list_compile(one.get('stepList') or [], scol.get('type'), 'key', ctx),
            'isSourceLookup': scol.get('type') in LOOKUP_TYPE_SET, 'isTargetLookup': tcol.get('type') in LOOKUP_TYPE_SET}


def identify_compile(identify: dict, ctx: RuleContext) -> Optional[dict]:
    """how a row finds its row, as a batch runs it: { by: guid } | { by: key, columnList } | { by: expression,
    expression, columnList }, every pair compiled (columnList of an expression: its leaves in the order they
    are met, so what reads the columns a row is found by reads them alike). None when a column is missing"""
    by = (identify or {}).get('by') or 'guid'
    if by == 'guid':
        return {'by': 'guid'}
    is_ok = True

    def pair_compile(one: dict) -> dict:
        nonlocal is_ok
        found = _identify_pair_compile(one, ctx)
        if found is None:
            is_ok = False
            return dict(one)
        return found
    if by == 'expression':
        # its form as a logic expression first (a plan read from a file was never written through identify_check)
        form_list = logic_check((identify or {}).get('expression'), lambda leaf: [], what='the expression a row is found by')
        for one in form_list:
            ctx.problem_add(one['level'], 'key', one['message'])
        if any(one['level'] == 'error' for one in form_list):
            return None
        expression = logic_map((identify or {}).get('expression'), pair_compile)
        column_list = logic_leaf_list(expression)
        if not column_list:
            ctx.problem_add('error', 'key', IDENTIFY_EXPRESSION_EMPTY)
            return None
        return {'by': 'expression', 'expression': expression, 'columnList': column_list} if is_ok else None
    column_list = [pair_compile(one) for one in (identify or {}).get('columnList') or []]
    if not column_list:
        ctx.problem_add('error', 'key', 'rows found by a key name the columns of the key')
        return None
    return {'by': 'key', 'columnList': column_list} if is_ok else None


def compare_count_of(column_list: List[dict]) -> Dict[str, int]:
    """how many columns are compared each way, for a list of actions"""
    out = {compare: 0 for compare in COMPARE_LIST}
    for column in column_list or []:
        key = 'ignore' if column.get('judge') == 'ignore' else column.get('compare') or 'same'
        out[key] = out.get(key, 0) + 1
    return out
