"""What keeps a resource of the input tool from being used (doc/chk_impl_input.md#problems): said on its
page and where it is chosen for a pack, never refused. A person saves what is half written; the tool
says what it still lacks.

    problem   { level: error | warning, where, message, ...what it is about }

    error     the Migration check could not run it as it is (an action without a table, a key naming no
              column, a rule comparing a column its table does not have)
    warning   worth a look, and it still goes (no column compared yet, a resource it names not found: left
              out where it is used)

What a resource says wrongly in the eyes of the format itself is not here: the format refuses it when it
is written (input_format.py). Every text is English; the app words it by its `code` and values.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional

from dmt.check_input.input_format import (CHECK_ROW_COMPARE, CHOICE_TYPE_SET, KIND_ACTION, KIND_CHOICE_MAP, KIND_LABEL, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, LOGIC_OP_LIST,
                                          LOOKUP_TYPE_SET, SIDE_LIST, filter_leaf_list, name_shown, version_plan_of)

SIDE_WORD = {'source': 'source', 'target': 'target'}


def _problem(level: str, code: str, message: str, **about) -> dict:
    return {'level': level, 'code': code, 'message': message, **{key: value for key, value in about.items() if value not in (None, '')}}


def _column_by(action: dict, side: str) -> Dict[str, dict]:
    table = (action.get(side) or {}).get('table') or {}
    return {column['logical']: column for column in table.get('columnList') or []}


def _match_leaf_list(node: Optional[dict]) -> List[dict]:
    if not node:
        return []
    if node.get('op') in LOGIC_OP_LIST:
        return [leaf for item in node.get('itemList') or [] for leaf in _match_leaf_list(item)]
    return [node]


def action_problem_list(action: dict, resource_find: Optional[Callable[[str, str], Optional[dict]]] = None) -> List[dict]:
    """what an action lacks. resource_find(kind, id): another resource of the workspace (None: not looked for)"""
    out: List[dict] = []
    column_by = {side: _column_by(action, side) for side in SIDE_LIST}
    has_table = {side: bool((action.get(side) or {}).get('table')) for side in SIDE_LIST}
    for side in SIDE_LIST:
        if not has_table[side]:
            out.append(_problem('error', 'table-none', f'the {SIDE_WORD[side]} table is not chosen yet', side=side))
        elif not column_by[side]:
            out.append(_problem('warning', 'column-none', f'the {SIDE_WORD[side]} table has no column yet: read them from a database, or write them', side=side))
    for key, side in (('filter', 'source'), ('targetFilter', 'target')):
        for leaf in filter_leaf_list(action.get(key)):
            if not leaf.get('column'):
                out.append(_problem('error', 'filter-column-none', f'a condition of the {SIDE_WORD[side]} rows names no column', side=side))
            elif has_table[side] and column_by[side] and leaf['column'] not in column_by[side]:
                out.append(_problem('error', 'filter-column-missing', f'a condition of the {SIDE_WORD[side]} rows names {leaf["column"]}, which its table does not have', side=side, column=leaf['column']))
    if action.get('check') != CHECK_ROW_COMPARE:
        return out
    identify = action.get('identify') or {}
    if identify.get('by') in ('key', 'expression'):
        # the columns of a key, or the pairs of an expression: said alike (their codes are the key's)
        is_key = identify['by'] == 'key'
        pair_list = (identify.get('columnList') or []) if is_key else _match_leaf_list(identify.get('expression'))
        if not pair_list:
            out.append(_problem('error', 'key-none', 'rows found by a key name the columns of the key' if is_key else 'rows found by an expression name at least one pair of columns'))
        for one in pair_list:
            for side in SIDE_LIST:
                if not one.get(side):
                    out.append(_problem('error', 'key-column-none', f'{"a column of the key" if is_key else "a pair of the expression"} names no {SIDE_WORD[side]} column', side=side))
                elif has_table[side] and column_by[side] and one[side] not in column_by[side]:
                    out.append(_problem('error', 'key-column-missing', f'the {"key" if is_key else "expression"} names {one[side]}, which the {SIDE_WORD[side]} table does not have', side=side, column=one[side]))
    rule_list = action.get('columnList') or []
    seen: Dict[str, int] = {}
    compared = 0
    for index, rule in enumerate(rule_list):
        label = rule.get('source') or rule.get('target') or f'rule {index + 1}'
        if rule.get('source'):
            seen[rule['source']] = seen.get(rule['source'], 0) + 1
            if seen[rule['source']] == 2:
                out.append(_problem('error', 'rule-twice', f'{rule["source"]} has two rules: a column of the source has one', column=rule['source'], side='source'))
            if has_table['source'] and column_by['source'] and rule['source'] not in column_by['source']:
                out.append(_problem('error', 'rule-column-missing', f'a rule names {rule["source"]}, which the source table does not have', side='source', column=rule['source']))
        if rule.get('compare') == 'ignore':
            continue
        compared += 1
        if not rule.get('target'):
            out.append(_problem('error', 'rule-target-none', f'the rule of {label} names no column of the target', column=label))
        elif has_table['target'] and column_by['target'] and rule['target'] not in column_by['target']:
            out.append(_problem('error', 'rule-column-missing', f'a rule names {rule["target"]}, which the target table does not have', side='target', column=rule['target']))
        source_column, target_column = column_by['source'].get(rule.get('source') or ''), column_by['target'].get(rule.get('target') or '')
        if rule.get('compare') == 'pipeline' and rule.get('match'):
            for leaf in _match_leaf_list(rule['match']):
                for side in SIDE_LIST:
                    if leaf.get(side) and leaf[side] != rule.get(side) and has_table[side] and column_by[side] and leaf[side] not in column_by[side]:
                        out.append(_problem('error', 'rule-column-missing', f'a comparison of the rule of {label} names {leaf[side]}, which the {SIDE_WORD[side]} table does not have', side=side, column=leaf[side]))
        if rule.get('compare') == 'lookup':
            if source_column and target_column and not (source_column.get('type') in LOOKUP_TYPE_SET and target_column.get('type') in LOOKUP_TYPE_SET):
                out.append(_problem('warning', 'rule-lookup-type', f'{label} is compared as a lookup, and is not a lookup on both sides', column=label))
            lookup = rule.get('lookup') or {}
            if lookup.get('by') == 'record':
                leaf_list = _match_leaf_list(lookup.get('match'))
                if not leaf_list:
                    out.append(_problem('error', 'rule-record-none', f'the lookup {label} is compared by the records it refers to, and names no pair of their columns yet', column=label))
                elif any(not leaf.get('source') or not leaf.get('target') for leaf in leaf_list):
                    out.append(_problem('error', 'rule-record-open', f'a pair of columns of the records {label} refers to is not complete', column=label))
        if rule.get('compare') == 'choice':
            choice = rule.get('choice') or {}
            if choice.get('by') != 'value' and source_column and target_column and not (source_column.get('type') in CHOICE_TYPE_SET and target_column.get('type') in CHOICE_TYPE_SET):
                out.append(_problem('warning', 'rule-choice-type', f'{label} is compared as an option set, and is not one on both sides', column=label))
            ref = (choice.get('map') or {}) if choice.get('by') == 'map' else {}
            if choice.get('by') == 'map' and not ref.get('ref') and not ref.get('optionList'):
                out.append(_problem('warning', 'rule-map-empty', f'the option set mapping of {label} has no pair yet', column=label))
            if ref.get('ref') and resource_find and not resource_find(KIND_CHOICE_MAP, ref['ref']):
                out.append(_problem('error', 'reference-missing', f'the option set mapping {ref.get("name") or ref["ref"]} the rule of {label} goes through is not here',
                                    column=label, kind=KIND_CHOICE_MAP, id=ref['ref'], name=ref.get('name')))
    if has_table['source'] and has_table['target'] and not compared:
        out.append(_problem('warning', 'rule-none', 'no column is compared yet: every row found is the same'))
    return out


def plan_problem_list(plan: dict, resource_find: Optional[Callable[[str, str], Optional[dict]]] = None) -> List[dict]:
    out: List[dict] = []
    if not plan.get('actionList'):
        out.append(_problem('warning', 'action-none', 'the plan has no action yet'))
    if not resource_find:
        return out
    for ref in plan.get('actionList') or []:
        action = resource_find(KIND_ACTION, ref['id'])
        if not action:
            out.append(_problem('warning', 'reference-missing', f'the action {ref.get("name") or ref["id"]} is not here: it is left out', kind=KIND_ACTION, id=ref['id'], name=ref.get('name')))
            continue
        if action.get('problem'):
            out.append(_problem('error', 'action-unread', f'the action {ref.get("name") or ref["id"]}: {action["problem"]}', kind=KIND_ACTION, id=ref['id']))
            continue
        error_count = sum(1 for one in action_problem_list(action, resource_find) if one['level'] == 'error')
        if error_count:
            out.append(_problem('error', 'action-problem', f'the action {name_shown(action) or ref["id"]} is not complete: {error_count} thing{"s" if error_count > 1 else ""} to put right',
                                kind=KIND_ACTION, id=ref['id'], name=name_shown(action), count=error_count))
    for side, said in (plan.get('scope') or {}).items():
        for scope_type, ref in said.items():
            scope = resource_find(KIND_SCOPE, ref['id'])
            if not scope:
                out.append(_problem('warning', 'reference-missing', f'the scope {ref.get("name") or ref["id"]} of the {SIDE_WORD.get(side, side)} is not here: it narrows nothing',
                                    kind=KIND_SCOPE, id=ref['id'], name=ref.get('name'), side=side))
            elif scope.get('type') != scope_type:
                out.append(_problem('error', 'scope-type', f'the scope {name_shown(scope) or ref["id"]} is a set of {"tables" if scope.get("type") == "table" else "option sets"}, named where the other is asked',
                                    kind=KIND_SCOPE, id=ref['id'], side=side))
    return out


def plan_action_find(plan: dict, resource_find: Optional[Callable[[str, str], Optional[dict]]] = None) -> Callable[[str, str], Optional[dict]]:
    """resource_find over a plan holding its actions (a version of a versioned plan): an action is one of
    its own, anything else what resource_find finds (None: not looked for)"""
    by_id = {one['id']: {**one, 'kind': KIND_ACTION} for one in plan.get('actionList') or []}
    # nothing else looked for: what it names is taken as there (nothing is said of it)
    return lambda kind, rid: by_id.get(rid) if kind == KIND_ACTION else (resource_find(kind, rid) if resource_find else {'kind': kind, 'id': rid})


def versioned_plan_problem_list(resource: dict, resource_find: Optional[Callable[[str, str], Optional[dict]]] = None) -> List[dict]:
    """what a versioned plan lacks: what its latest version lacks (a version kept as it is is history, said
    by nothing); its actions are its own, so what each lacks is said with the plan"""
    plan = version_plan_of(resource)
    said = plan_problem_list({**plan, 'actionList': [{'id': one['id'], 'name': one.get('name') or ''} for one in plan.get('actionList') or []]}, plan_action_find(plan, resource_find))
    if resource_find:
        return said
    # nothing of the workspace looked for: what its scopes are is not said
    return [one for one in said if not (one.get('code') == 'reference-missing' and one.get('kind') == KIND_SCOPE) and one.get('code') != 'scope-type']


def scope_problem_list(scope: dict) -> List[dict]:
    return [] if scope.get('itemList') else [_problem('warning', 'item-none', 'the scope names nothing yet: it narrows nothing')]


def choice_map_problem_list(mapping: dict) -> List[dict]:
    out: List[dict] = []
    if not mapping.get('optionList'):
        out.append(_problem('warning', 'pair-none', 'the mapping has no pair yet'))
    seen = set()
    for pair in mapping.get('optionList') or []:
        key = repr(pair.get('source'))
        if key in seen:
            out.append(_problem('error', 'pair-twice', f'the source value {pair.get("source")} is mapped twice', value=pair.get('source')))
        seen.add(key)
    return out


def problem_list_of(resource: dict, resource_find: Optional[Callable[[str, str], Optional[dict]]] = None) -> List[dict]:
    """what a resource lacks, whatever its kind. A file the format refused is one error: why it is not read"""
    if resource.get('problem'):
        return [_problem('error', 'unread', resource['problem'])]
    kind = resource.get('kind')
    if kind == KIND_ACTION:
        return action_problem_list(resource, resource_find)
    if kind == KIND_PLAN:
        return plan_problem_list(resource, resource_find)
    if kind == KIND_VERSIONED_PLAN:
        return versioned_plan_problem_list(resource, resource_find)
    if kind == KIND_SCOPE:
        return scope_problem_list(resource)
    if kind == KIND_CHOICE_MAP:
        return choice_map_problem_list(resource)
    return []


def problem_count_of(problem_list: List[dict]) -> Dict[str, int]:
    return {'error': sum(1 for one in problem_list if one['level'] == 'error'), 'warning': sum(1 for one in problem_list if one['level'] == 'warning')}


def kind_word(kind: str) -> str:
    return KIND_LABEL.get(kind, kind).lower()
