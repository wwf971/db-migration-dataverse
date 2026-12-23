"""The format of the resources of Migration check input (doc/chk_impl_input_format.md): `dmt.check-input/1`.

**This module is the format, and it is fixed.** What a resource of each kind may say is declared here,
in lists of its own: nothing is imported from the Migration check (dmt/check), from the ETL operators
(dmt/etl) or from the plans (dmt/plan), so a change of the tool behind it changes nothing a file may
hold. What the tool of today names otherwise is translated in one place, where a pack is read by it
(dmt/check/check_input_import.py); tests/test_check_input.py holds the two together.

    a resource   { format, kind, id, name, description?, note?, timeCreated, timeUpdated, ...its kind }
    kinds        versioned-plan · plan · action · scope · choice-map

A versioned plan (an addition of /1) is a migration check plan holding its history: { versionList:
[{ time?, alias?, note?, isLocked?, plan }] }, linear, every version but the last kept as it is; a version
holds the plan whole as it was then, its actions in it (each an action of the format with an id of its
own). A plan of the kind `plan` (the plan of /1, called a single plan) names actions kept as resources.

A change of the format keeps every file written before readable:

    a key added      optional, with the meaning its absence had before: still /1
    anything else    a new number (dmt.check-input/2), and resource_upgrade reading /1 into it

resource_check puts a resource in its form and refuses what no version of the format says (a kind, a way
of comparing, a type no list holds); what a resource still lacks before it can be used (a table, a column
of a key) is no refusal: it is a problem said on its page (input_problem.py), so a person saves what is
half written.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from dmt.core.error import invalid

FORMAT_PREFIX = 'dmt.check-input/'
FORMAT_NUMBER = 1
FORMAT = f'{FORMAT_PREFIX}{FORMAT_NUMBER}'

KIND_VERSIONED_PLAN = 'versioned-plan'
KIND_PLAN = 'plan'
KIND_ACTION = 'action'
KIND_SCOPE = 'scope'
KIND_CHOICE_MAP = 'choice-map'
# in the order a person meets them: what is run (a plan kept in versions first: the plan a person makes
# unless they ask for a single one), what it is made of, what narrows it, what its values go through
KIND_LIST = [KIND_VERSIONED_PLAN, KIND_PLAN, KIND_ACTION, KIND_SCOPE, KIND_CHOICE_MAP]
# the kinds that are plans: what the Migration check makes a plan of
PLAN_KIND_SET = {KIND_VERSIONED_PLAN, KIND_PLAN}
KIND_LABEL = {KIND_VERSIONED_PLAN: 'Migration check plan', KIND_PLAN: 'Migration check plan (single)', KIND_ACTION: 'Check action', KIND_SCOPE: 'Scope',
              KIND_CHOICE_MAP: 'Option set mapping'}
KIND_LABEL_MANY = {KIND_VERSIONED_PLAN: 'Migration check plans', KIND_PLAN: 'Migration check plans (single)', KIND_ACTION: 'Check actions', KIND_SCOPE: 'Scopes',
                   KIND_CHOICE_MAP: 'Option set mappings'}

ID_REGEX = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')
SIDE_LIST = ['source', 'target']

# ---------- what the format names, each list fixed with /1

# what an action checks
CHECK_ROW_COMPARE = 'row-compare'
CHECK_ROW_COUNT = 'row-count'
CHECK_LIST = [CHECK_ROW_COMPARE, CHECK_ROW_COUNT]
# how a row of the source finds its row of the target (expression: an addition of /1, read as nothing else)
IDENTIFY_BY_LIST = ['guid', 'key', 'expression']
# how a column of the pair is judged the same
COMPARE_LIST = ['same', 'pipeline', 'lookup', 'choice', 'ignore']
LOOKUP_BY_LIST = ['id', 'name', 'record']
CHOICE_BY_LIST = ['value', 'label', 'map']
# a value an option set mapping has no pair for
ON_MISSING_LIST = ['fail', 'null', 'keep']
# the conditions of a row filter: { column, op, value? }
FILTER_OP_LIST = ['eq', 'ne', 'gt', 'ge', 'lt', 'le', 'contains', 'starts-with', 'ends-with', 'in', 'is-empty', 'is-not-empty']
FILTER_OP_UNVALUED = {'is-empty', 'is-not-empty'}
FILTER_OP_LISTED = {'in'}
LOGIC_OP_LIST = ['and', 'or', 'not']
LOGIC_DEPTH_MAX = 12
# the steps of a pipeline: { op, ...its parameters }; each with the parameters it may carry (! one it needs)
STEP_PARAM_BY_OP: Dict[str, List[str]] = {
    'trim': [], 'collapse-space': [], 'lower': [], 'upper': [], 'half-width': ['isKana'], 'full-width': ['isAscii'], 'nfkc': [], 'digits': [],
    'replace': ['pattern!', 'with', 'isRegex'], 'truncate': ['length!'], 'format': ['template'], 'upn': ['domain', 'domainMap'],
    'round': ['digits'], 'date-only': ['zone'], 'string': [], 'number': [], 'integer': [], 'null-if-empty': [], 'default': ['value!'], 'const': ['value!'],
    'check-length': ['max!'], 'check-required': [],
    'lookup': ['column!', 'table'], 'option-label': [],
}
# the steps only a column compared through steps goes through (an addition of /1): they read the records a lookup
# refers to and the option sets, which nothing else of an action does
STEP_OF_COMPARISON = {'lookup', 'option-label'}
# one comparison of a column compared through steps: how its two values are held together, how they are read first
TEST_LIST = ['same', 'contains', 'contained']
AS_LIST = ['text', 'number', 'time', 'boolean', 'id']
STEP_OP_LIST = list(STEP_PARAM_BY_OP)
# the types of a column, as Dataverse names its attribute types
COLUMN_TYPE_LIST = ['Uniqueidentifier', 'String', 'Memo', 'Integer', 'BigInt', 'Decimal', 'Double', 'Money', 'Boolean', 'DateTime', 'Picklist', 'MultiSelectPicklist',
                    'State', 'Status', 'Lookup', 'Customer', 'Owner', 'EntityName', 'Virtual', 'PartyList', 'CalendarRules', 'ManagedProperty']
LOOKUP_TYPE_SET = {'Lookup', 'Customer', 'Owner'}
CHOICE_TYPE_SET = {'Picklist', 'State', 'Status', 'MultiSelectPicklist'}
SCOPE_TYPE_LIST = ['table', 'choice']
# the options of a plan, each a whole number within its bounds; absent: the tool running it decides
PLAN_OPTION_LIMIT = {'batchSize': (1, 100000), 'pageSize': (1, 5000), 'maxConcurrency': (1, 64), 'sampleMax': (0, 5000), 'retryMax': (1, 10)}
# where a table of an action was copied from: said, never followed
TABLE_FROM_KIND_LIST = ['database', 'typed', 'file']
# a name a person gives a version of a versioned plan (as react-doc's asset layer takes one)
VERSION_ALIAS_MAX = 64

LOGICAL_REGEX = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,127}$')
TYPE_REGEX = re.compile(r'^[A-Za-z][A-Za-z0-9]{0,63}$')
ROW_ID_REGEX = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
TEXT_MAX = 4000


# ---------- small pieces

def _text(value: Any, what: str, most: int = TEXT_MAX) -> str:
    if value is None:
        return ''
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise invalid(f'{what} is a text')
    text = str(value)
    if len(text) > most:
        raise invalid(f'{what} is at most {most} characters')
    return text


def _mapping(value: Any, what: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise invalid(f'{what} is a mapping')
    return value


def _list(value: Any, what: str) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        raise invalid(f'{what} is a list')
    return value


def _one_of(value: Any, allowed: List[str], what: str, default: str) -> str:
    said = default if value in (None, '') else value
    if said not in allowed:
        raise invalid(f'{what} is one of {", ".join(allowed)}, not {said}')
    return said


def _scalar(value: Any, what: str) -> Any:
    """a value a file may hold as it is: a text, a number, a yes or no, or nothing"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise invalid(f'{what} is a text, a number, yes or no, or nothing')


def id_check(value: Any, what: str = 'an id') -> str:
    if not isinstance(value, str) or not ID_REGEX.match(value):
        raise invalid(f'{what} is lowercase letters, digits and "-", starting with a letter or a digit')
    return value


def format_number_of(value: Any) -> Optional[int]:
    """the number of the format a file says, None when it says another format (or none)"""
    text = str(value or '')
    if not text.startswith(FORMAT_PREFIX):
        return None
    try:
        return int(text[len(FORMAT_PREFIX):])
    except ValueError:
        return None


# ---------- a table, as a resource describes it

def column_check(column: Any) -> dict:
    """a column of a table: { logical, name?, type?, choice?, targetList?, isRequired?, maxLength?, isValidForRead? }"""
    column = _mapping(column, 'a column')
    logical = _text(column.get('logical'), 'the logical name of a column', 128).strip()
    if not LOGICAL_REGEX.match(logical):
        raise invalid(f'the logical name of a column is letters, digits and "_", starting with a letter: {logical or "(empty)"}')
    out: Dict[str, Any] = {'logical': logical, 'name': _text(column.get('name'), f'the display name of {logical}', 400)}
    kind = column.get('type')
    if kind not in (None, ''):
        # an attribute type as Dataverse names it: those the tools know are COLUMN_TYPE_LIST; another one is
        # kept as it is said (a type the platform adds is no reason to refuse a table)
        if not isinstance(kind, str) or not TYPE_REGEX.match(kind):
            raise invalid(f'the type of {logical} is an attribute type of Dataverse (one of {", ".join(COLUMN_TYPE_LIST[:6])}, …), not {kind}')
        out['type'] = kind
    if column.get('choice'):
        out['choice'] = _text(column['choice'], f'the option set of {logical}', 200)
    target_list = [_text(one, f'a table {logical} refers to', 128) for one in _list(column.get('targetList'), f'the tables {logical} refers to') if one]
    if target_list:
        out['targetList'] = target_list
    if column.get('isRequired'):
        out['isRequired'] = True
    if column.get('maxLength') not in (None, ''):
        if not isinstance(column['maxLength'], int) or isinstance(column['maxLength'], bool) or column['maxLength'] < 0:
            raise invalid(f'the longest text of {logical} is a whole number')
        out['maxLength'] = column['maxLength']
    # kept only when the database says no row answers it
    if column.get('isValidForRead') is False:
        out['isValidForRead'] = False
    return out


def table_check(table: Any, what: str = 'a table') -> dict:
    """a table as a resource describes it: { logical, name?, entitySet?, primaryId?, primaryName?, columnList }"""
    table = _mapping(table, what)
    logical = _text(table.get('logical'), f'the logical name of {what}', 128).strip()
    if not LOGICAL_REGEX.match(logical):
        raise invalid(f'the logical name of {what} is letters, digits and "_", starting with a letter: {logical or "(empty)"}')
    out: Dict[str, Any] = {'logical': logical, 'name': _text(table.get('name'), f'the display name of {logical}', 400)}
    for key in ('entitySet', 'primaryId', 'primaryName'):
        if table.get(key):
            out[key] = _text(table[key], f'{key} of {logical}', 128)
    seen = set()
    column_list = []
    for one in _list(table.get('columnList'), f'the columns of {logical}'):
        column = column_check(one)
        if column['logical'] in seen:
            raise invalid(f'{logical} names its column {column["logical"]} twice')
        seen.add(column['logical'])
        column_list.append(column)
    out['columnList'] = column_list
    return out


def choice_check(choice: Any) -> dict:
    """an option set as a table was read with it: { name, displayName?, isGlobal?, optionList: [{ value, label }] }"""
    choice = _mapping(choice, 'an option set')
    name = _text(choice.get('name'), 'the name of an option set', 200).strip()
    if not name:
        raise invalid('an option set has a name')
    out: Dict[str, Any] = {'name': name}
    if choice.get('displayName'):
        out['displayName'] = _text(choice['displayName'], f'the display name of {name}', 400)
    if choice.get('isGlobal') is not None:
        out['isGlobal'] = bool(choice['isGlobal'])
    out['optionList'] = option_list_check(choice.get('optionList'), f'the options of {name}')
    return out


def option_list_check(option_list: Any, what: str) -> List[dict]:
    out = []
    for one in _list(option_list, what):
        one = _mapping(one, f'an option of {what}')
        out.append({'value': _scalar(one.get('value'), f'the value of an option of {what}'), 'label': _text(one.get('label'), f'the label of an option of {what}', 400)})
    return out


def side_check(side: Any, name: str) -> dict:
    """a side of an action: the table it reads (none yet: {}), the tables its lookups compared by their
    records refer to, the option sets their columns use, where it was copied from"""
    side = _mapping(side, f'the {name} of an action')
    out: Dict[str, Any] = {}
    if side.get('table'):
        out['table'] = table_check(side['table'], f'the {name} table')
    referred_list = [table_check(one, f'a table the {name} refers to') for one in _list(side.get('referredList'), f'the tables the {name} refers to')]
    if referred_list:
        out['referredList'] = referred_list
    choice_list = [choice_check(one) for one in _list(side.get('choiceList'), f'the option sets of the {name}')]
    if choice_list:
        out['choiceList'] = choice_list
    said = _mapping(side.get('from'), f'where the {name} table came from')
    if said:
        kind = _one_of(said.get('kind'), TABLE_FROM_KIND_LIST, f'where the {name} table came from', 'typed')
        out['from'] = {'kind': kind, **{key: _text(said[key], key, 400) for key in ('databaseName', 'file', 'time') if said.get(key)}}
    return out


# ---------- a filter, steps, rules

def step_check(step: Any, is_comparison: bool = False) -> dict:
    """a step of a pipeline: { op, ...the parameters of its operator }"""
    step = _mapping(step, 'a step')
    op = step.get('op')
    if op not in STEP_PARAM_BY_OP:
        raise invalid(f'a step is one of {", ".join(STEP_OP_LIST)}, not {op}')
    if op in STEP_OF_COMPARISON and not is_comparison:
        raise invalid(f'the step {op} is of a column compared through steps, and of nothing else')
    out: Dict[str, Any] = {'op': op}
    for said in STEP_PARAM_BY_OP[op]:
        key = said.rstrip('!')
        if key in step and step[key] is not None:
            value = step[key]
            if key == 'domainMap':
                value = {str(domain): _text(to, 'a domain of upn', 400) for domain, to in _mapping(value, 'the domains of upn').items()}
            elif key in ('isKana', 'isAscii', 'isRegex'):
                value = bool(value)
            elif key in ('length', 'max', 'digits'):
                if not isinstance(value, int) or isinstance(value, bool):
                    raise invalid(f'{key} of the step {op} is a whole number')
            else:
                value = _scalar(value, f'{key} of the step {op}')
            out[key] = value
    return out


def step_list_check(step_list: Any, what: str, is_comparison: bool = False) -> List[dict]:
    return [step_check(one, is_comparison) for one in _list(step_list, what)]


def _not_check(op: Any, item_list: list, what: str, is_none_wrong: bool = True) -> None:
    """a not takes exactly one item (dmt/logic): several would read as NOR to one and NAND to another,
    so they are negated as a group inside it. is_none_wrong: False where a group of nothing is dropped"""
    if op == 'not' and (len(item_list) > 1 or (is_none_wrong and not item_list)):
        raise invalid(f'NOT in {what} takes exactly one item: put a group inside it to negate several')


def filter_check(node: Any, what: str = 'a filter', depth: int = 0) -> Optional[dict]:
    """conditions joined by and / or / not: a group { op: and | or, itemList } or { op: not, itemList: [one] },
    or a condition { column, op, value? }. Nothing said (None, {}, a group of no items) is None: every row"""
    if node in (None, {}, ''):
        return None
    node = _mapping(node, what)
    op = node.get('op')
    if op in LOGIC_OP_LIST:
        if depth >= LOGIC_DEPTH_MAX:
            raise invalid(f'{what} is nested no deeper than {LOGIC_DEPTH_MAX} groups')
        item_list = [one for one in (filter_check(item, what, depth + 1) for item in _list(node.get('itemList'), f'the items of a group of {what}')) if one]
        _not_check(op, item_list, what, is_none_wrong=False)
        if not item_list:
            return None
        return {'op': op, 'itemList': item_list, **({'note': _text(node['note'], 'a note')} if node.get('note') else {})}
    if op not in FILTER_OP_LIST:
        raise invalid(f'a condition of {what} is one of {", ".join(FILTER_OP_LIST)}, not {op}')
    out: Dict[str, Any] = {'column': _text(node.get('column'), f'the column of a condition of {what}', 128), 'op': op}
    if op in FILTER_OP_LISTED:
        out['value'] = [_scalar(one, 'a value of a condition') for one in _list(node.get('value'), f'the values of a condition ({op})')]
    elif op not in FILTER_OP_UNVALUED:
        out['value'] = _scalar(node.get('value'), 'the value of a condition')
    if node.get('note'):
        out['note'] = _text(node['note'], 'a note')
    return out


def filter_leaf_list(node: Optional[dict]) -> List[dict]:
    if not node:
        return []
    if node.get('op') in LOGIC_OP_LIST:
        return [leaf for item in node.get('itemList') or [] for leaf in filter_leaf_list(item)]
    return [node]


def _match_check(node: Any, depth: int = 0) -> Optional[dict]:
    """the pairs of columns of the records two lookups refer to, joined by and / or / not: a leaf is { source, target }"""
    if node in (None, {}, ''):
        return None
    node = _mapping(node, 'the columns of the records referred to')
    if node.get('op') in LOGIC_OP_LIST:
        if depth >= LOGIC_DEPTH_MAX:
            raise invalid(f'the columns of the records referred to are nested no deeper than {LOGIC_DEPTH_MAX} groups')
        item_list = [one for one in (_match_check(item, depth + 1) for item in _list(node.get('itemList'), 'the items of a group')) if one]
        _not_check(node['op'], item_list, 'the columns of the records referred to')
        return {'op': node['op'], 'itemList': item_list}
    return {'source': _text(node.get('source'), 'a column of the source record', 128), 'target': _text(node.get('target'), 'a column of the target record', 128)}


def choice_map_ref_check(ref: Any) -> dict:
    """the option set mapping a rule goes through: one kept as a resource, named by its id with the name it
    had ({ ref, name }), or its own ({ optionList, onMissing })"""
    ref = _mapping(ref, 'the option set mapping of a rule')
    if ref.get('ref'):
        return {'ref': id_check(ref['ref'], 'the id of an option set mapping'), 'name': _text(ref.get('name'), 'the name of an option set mapping', 400)}
    return {'optionList': option_pair_list_check(ref.get('optionList')), 'onMissing': _one_of(ref.get('onMissing'), ON_MISSING_LIST, 'onMissing', 'fail')}


def option_pair_list_check(pair_list: Any) -> List[dict]:
    out = []
    for one in _list(pair_list, 'the pairs of an option set mapping'):
        one = _mapping(one, 'a pair of an option set mapping')
        out.append({'source': _scalar(one.get('source'), 'the source value of a pair'), 'target': _scalar(one.get('target'), 'the target value of a pair')})
    return out


def _comparison_check(said: dict) -> dict:
    """one comparison of a column compared through steps, beside its columns: { stepList?, test?, as?, targetStepList? }"""
    out: Dict[str, Any] = {}
    for key in ('stepList', 'targetStepList'):
        step_list = step_list_check(said.get(key), f'{key} of a rule', is_comparison=True)
        if step_list:
            out[key] = step_list
    test = _one_of(said.get('test'), TEST_LIST, 'the way two values are held together', 'same')
    if test != 'same':
        out['test'] = test
    if said.get('as') not in (None, ''):
        out['as'] = _one_of(said['as'], AS_LIST, 'what two values are read as', 'text')
    return out


def _comparison_tree_check(node: Any, depth: int = 0) -> Optional[dict]:
    """the comparisons of a column, joined by and / or / not: a leaf is { source?, target, stepList?, test?, as?, targetStepList? }"""
    what = 'the comparisons of a column'
    if node in (None, {}, ''):
        return None
    node = _mapping(node, what)
    if node.get('op') in LOGIC_OP_LIST:
        if depth >= LOGIC_DEPTH_MAX:
            raise invalid(f'{what} are nested no deeper than {LOGIC_DEPTH_MAX} groups')
        item_list = [one for one in (_comparison_tree_check(item, depth + 1) for item in _list(node.get('itemList'), 'the items of a group')) if one]
        _not_check(node['op'], item_list, what)
        return {'op': node['op'], 'itemList': item_list} if item_list else None
    if not node.get('target'):
        raise invalid('a comparison names the column of the target it holds its value against')
    return {**({'source': _text(node['source'], 'the source column of a comparison', 128)} if node.get('source') else {}),
            'target': _text(node['target'], 'the target column of a comparison', 128), **_comparison_check(node)}


def rule_check(rule: Any) -> dict:
    """how one column of the pair is judged the same: { source?, target?, compare, ... }"""
    rule = _mapping(rule, 'a column rule')
    compare = _one_of(rule.get('compare'), COMPARE_LIST, 'the way a column is compared', 'same')
    out: Dict[str, Any] = {}
    for key in ('source', 'target'):
        if rule.get(key):
            out[key] = _text(rule[key], f'the {key} column of a rule', 128)
    if not out:
        raise invalid('a column rule names a source column, a target column, or both')
    out['compare'] = compare
    if compare == 'pipeline':
        match = _comparison_tree_check(rule.get('match'))
        out.update({'match': match} if match else _comparison_check(rule))
    if compare == 'lookup':
        lookup = _mapping(rule.get('lookup'), 'the lookup of a rule')
        by = _one_of(lookup.get('by'), LOOKUP_BY_LIST, 'the way a lookup is compared', 'id')
        out['lookup'] = {'by': by}
        if by == 'id' and lookup.get('isNameChecked'):
            out['lookup']['isNameChecked'] = True
        if by == 'record':
            table = _mapping(lookup.get('table'), 'the tables of the records a lookup refers to')
            named = {side: _text(table[side], f'the table of the {side} record', 128) for side in SIDE_LIST if table.get(side)}
            if named:
                out['lookup']['table'] = named
            out['lookup']['match'] = _match_check(lookup.get('match')) or {'op': 'and', 'itemList': []}
    if compare == 'choice':
        choice = _mapping(rule.get('choice'), 'the option set of a rule')
        by = _one_of(choice.get('by'), CHOICE_BY_LIST, 'the way an option set is compared', 'value')
        out['choice'] = {'by': by}
        if by == 'map':
            out['choice']['map'] = choice_map_ref_check(choice.get('map'))
    if compare == 'ignore' and rule.get('reason'):
        out['reason'] = _text(rule['reason'], 'why a column is not compared')
    if rule.get('note'):
        out['note'] = _text(rule['note'], 'the note of a rule')
    return out


def _identify_pair_check(one: Any, what: str, owner: str) -> dict:
    """a pair of columns a row is found by (a column of a key, a leaf of an expression): { source, target, stepList? }"""
    one = _mapping(one, what)
    step_list = step_list_check(one.get('stepList'), f'the steps of {what}')
    return {'source': _text(one.get('source'), f'the source column of {owner}', 128), 'target': _text(one.get('target'), f'the target column of {owner}', 128),
            **({'stepList': step_list} if step_list else {})}


def _identify_expression_check(node: Any, depth: int = 0) -> Optional[dict]:
    """the pairs of columns a row is found by, joined by and / or / not: a leaf is { source, target, stepList? }"""
    if node in (None, {}, ''):
        return None
    node = _mapping(node, 'the expression a row is found by')
    if node.get('op') in LOGIC_OP_LIST:
        if depth >= LOGIC_DEPTH_MAX:
            raise invalid(f'the expression a row is found by is nested no deeper than {LOGIC_DEPTH_MAX} groups')
        item_list = [one for one in (_identify_expression_check(item, depth + 1) for item in _list(node.get('itemList'), 'the items of a group')) if one]
        _not_check(node['op'], item_list, 'the expression a row is found by')
        return {'op': node['op'], 'itemList': item_list}
    return _identify_pair_check(node, 'a pair of the expression', 'a pair of the expression')


def identify_check(identify: Any) -> dict:
    """how a row of the source finds its row of the target: { by: guid } | { by: key, columnList: [{ source, target, stepList? }] }
    | { by: expression, expression }: pairs of columns { source, target, stepList? } joined by and / or / not.
    A key of no column and an expression of no pair are kept (half written): a problem, said on its page"""
    identify = _mapping(identify, 'how a row is found')
    by = _one_of(identify.get('by'), IDENTIFY_BY_LIST, 'how a row is found', 'guid')
    if by == 'guid':
        return {'by': 'guid'}
    if by == 'expression':
        return {'by': 'expression', 'expression': _identify_expression_check(identify.get('expression')) or {'op': 'and', 'itemList': []}}
    column_list = [_identify_pair_check(one, 'a column of the key', 'the key') for one in _list(identify.get('columnList'), 'the columns of the key')]
    return {'by': 'key', 'columnList': column_list}


def row_set_check(row_set: Any) -> Optional[dict]:
    """the rows a row comparison reads, given by their ids: { idList }; None: every row of the table"""
    if row_set in (None, {}, ''):
        return None
    row_set = _mapping(row_set, 'a set of rows')
    id_list = []
    for one in _list(row_set.get('idList'), 'the ids of a set of rows'):
        text = str(one or '').strip().strip('{}').lower()
        if not ROW_ID_REGEX.match(text):
            raise invalid(f'a set of rows names the ids of rows: {one} is none')
        if text not in id_list:
            id_list.append(text)
    return {'idList': id_list} if id_list else None


# ---------- the kinds

def _action_check(data: dict) -> dict:
    check = _one_of(data.get('check'), CHECK_LIST, 'what an action checks', CHECK_ROW_COMPARE)
    out: Dict[str, Any] = {'check': check}
    for side in SIDE_LIST:
        out[side] = side_check(data.get(side), side)
    for key in ('filter', 'targetFilter'):
        node = filter_check(data.get(key), 'the conditions of the rows checked')
        if node:
            out[key] = node
    if check == CHECK_ROW_COMPARE:
        row_set = row_set_check(data.get('rowSet'))
        if row_set:
            out['rowSet'] = row_set
        out['identify'] = identify_check(data.get('identify'))
        out['columnList'] = [rule_check(rule) for rule in _list(data.get('columnList'), 'the column rules of an action')]
        size = data.get('batchSize')
        if size not in (None, ''):
            low, high = PLAN_OPTION_LIMIT['batchSize']
            if not isinstance(size, int) or isinstance(size, bool) or not low <= size <= high:
                raise invalid(f'the batch size of an action is a whole number from {low} to {high}')
            out['batchSize'] = size
    elif data.get('rowSet') not in (None, {}, ''):
        raise invalid('a set of rows is of a row comparison: a row count counts its two tables whole')
    if data.get('isDisabled'):
        out['isDisabled'] = True
    return out


def _ref_check(ref: Any, what: str) -> Optional[dict]:
    """another resource named: by its id, with the name it had when it was named ({ id, name })"""
    if not ref:
        return None
    ref = _mapping(ref, what)
    if not ref.get('id'):
        return None
    return {'id': id_check(ref['id'], f'the id of {what}'), 'name': _text(ref.get('name'), f'the name of {what}', 400)}


def _plan_check(data: dict) -> dict:
    out = _plan_part_check(data)
    seen = set()
    action_list = []
    for one in _list(data.get('actionList'), 'the actions of a plan'):
        ref = _ref_check(one, 'an action of a plan')
        if not ref:
            raise invalid('an action of a plan is named by its id: { id, name }')
        if ref['id'] in seen:
            raise invalid(f'a plan names the action {ref["name"] or ref["id"]} twice')
        seen.add(ref['id'])
        action_list.append(ref)
    out['actionList'] = action_list
    return _plan_scope_last(out)


def _plan_scope_last(out: dict) -> dict:
    """the keys of a plan in the order the format writes them: its scopes after its actions"""
    if 'scope' in out:
        out['scope'] = out.pop('scope')
    return out


def _plan_part_check(data: dict) -> Dict[str, Any]:
    """what every plan says beside its actions: the names of its two sides, its options, its scopes"""
    out: Dict[str, Any] = {}
    for side in SIDE_LIST:
        said = _mapping(data.get(side), f'the {side} of a plan')
        out[side] = {'name': _text(said.get('name'), f'the name of the {side} database', 400), **({'note': _text(said['note'], 'a note')} if said.get('note') else {})}
    option = {}
    for key, value in _mapping(data.get('option'), 'the options of a plan').items():
        if key not in PLAN_OPTION_LIMIT:
            raise invalid(f'a plan has no option {key}: {", ".join(PLAN_OPTION_LIMIT)}')
        if value in (None, ''):
            continue
        low, high = PLAN_OPTION_LIMIT[key]
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            raise invalid(f'{key} is a whole number from {low} to {high}')
        option[key] = value
    if option:
        out['option'] = option
    scope = {}
    for side, said in _mapping(data.get('scope'), 'the scopes of a plan').items():
        if side not in SIDE_LIST:
            raise invalid(f'the scopes of a plan are of its source and of its target, not of {side}')
        named = {kind: ref for kind, ref in ((kind, _ref_check(_mapping(said, f'the scopes of the {side}').get(kind), f'the {kind} scope of the {side}')) for kind in SCOPE_TYPE_LIST) if ref}
        if named:
            scope[side] = named
    if scope:
        out['scope'] = scope
    return out


def inline_action_check(data: Any) -> dict:
    """an action a versioned plan holds in a version: { id, name, description?, note?, ...the keys of an
    action }, its id its own within the plan (given by the tool)"""
    data = _mapping(data, 'an action of a plan')
    out: Dict[str, Any] = {'id': id_check(data.get('id'), 'the id of an action of a plan'), 'name': _text(data.get('name'), 'the name of an action', 400).strip()}
    for key in ('description', 'note'):
        if data.get(key):
            out[key] = _text(data[key], f'the {key} of an action')
    out.update(_action_check(data))
    return out


def version_plan_check(data: Any) -> dict:
    """a plan as a version of a versioned plan holds it: { name, description?, note?, source, target, option?,
    actionList: [action whole], scope? }"""
    data = _mapping(data, 'the plan of a version')
    out: Dict[str, Any] = {'name': _text(data.get('name'), 'the name of a plan', 400).strip()}
    for key in ('description', 'note'):
        if data.get(key):
            out[key] = _text(data[key], f'the {key} of a plan')
    out.update(_plan_part_check(data))
    seen = set()
    action_list = []
    for one in _list(data.get('actionList'), 'the actions of a plan'):
        action = inline_action_check(one)
        if action['id'] in seen:
            raise invalid(f'a plan holds two actions of the id {action["id"]}')
        seen.add(action['id'])
        action_list.append(action)
    out['actionList'] = action_list
    return _plan_scope_last(out)


def version_alias_check(value: Any, what: str = 'the alias of a version') -> str:
    """an alias as a version takes it: a text of 1 to 64 characters, trimmed, never "head" ('' : none)"""
    alias = _text(value, what, 400).strip()
    if len(alias) > VERSION_ALIAS_MAX:
        raise invalid(f'{what} is at most {VERSION_ALIAS_MAX} characters')
    if alias == 'head':
        raise invalid('"head" names the latest version: it is no alias')
    return alias


def _versioned_plan_check(data: dict) -> dict:
    """a plan with its history: versionList, the first first, linear; every version but the last kept as it is
    (put so when a file says otherwise); an alias names one version alone"""
    version_list = []
    alias_seen: Dict[str, int] = {}
    said = _list(data.get('versionList'), 'the versions of a plan')
    if not said:
        raise invalid('a versioned plan holds one version at least')
    for number, one in enumerate(said, 1):
        one = _mapping(one, f'version {number} of a plan')
        version: Dict[str, Any] = {}
        if one.get('time'):
            version['time'] = _text(one['time'], f'when version {number} was written', 64)
        alias = version_alias_check(one.get('alias'), f'the alias of version {number}')
        if alias:
            if alias in alias_seen:
                raise invalid(f'the alias "{alias}" names version {alias_seen[alias]} and version {number}: an alias names one version')
            alias_seen[alias] = number
            version['alias'] = alias
        if one.get('note'):
            version['note'] = _text(one['note'], f'the note of version {number}')
        # the history is linear: only the last version is ever changed, the others are kept as they are
        if number < len(said) or one.get('isLocked'):
            version['isLocked'] = True
        version['plan'] = version_plan_check(one.get('plan'))
        version_list.append(version)
    return {'versionList': version_list}


def _scope_check(data: dict) -> dict:
    out: Dict[str, Any] = {'type': _one_of(data.get('type'), SCOPE_TYPE_LIST, 'what a scope is a set of', 'table')}
    group_list, seen = [], set()
    for one in _list(data.get('groupList'), 'the groups of a scope'):
        one = _mapping(one, 'a group of a scope')
        gid = id_check(one.get('id'), 'the id of a group')
        name = _text(one.get('name'), 'the name of a group', 200).strip()
        if gid in seen:
            raise invalid(f'a scope names its group {gid} twice')
        if not name or name.lower() == 'all' or re.search(r'[:{},]', name):
            raise invalid('the name of a group is its own in its scope, is never "all", and holds none of : { } ,')
        seen.add(gid)
        group_list.append({'id': gid, 'name': name, **({'description': _text(one['description'], 'a description')} if one.get('description') else {})})
    item_list = []
    for one in _list(data.get('itemList'), 'the items of a scope'):
        one = _mapping(one, 'an item of a scope')
        item: Dict[str, Any] = {}
        for key in ('logical', 'name'):
            if one.get(key):
                item[key] = _text(one[key], f'the {key} of an item of a scope', 400).strip()
        if not item:
            raise invalid('an item of a scope names a logical name, a display name, or both')
        member = [gid for gid in _list(one.get('groupList'), 'the groups of an item') if gid in seen]
        if member:
            item['groupList'] = member
        item_list.append(item)
    out['itemList'] = item_list
    out['groupList'] = group_list
    return out


def _choice_map_check(data: dict) -> dict:
    out: Dict[str, Any] = {}
    for side in SIDE_LIST:
        said = _mapping(data.get(side), f'the {side} option set of a mapping')
        one: Dict[str, Any] = {'choice': _text(said.get('choice'), f'the name of the {side} option set', 200).strip()}
        for key in ('displayName', 'table', 'column'):
            if said.get(key):
                one[key] = _text(said[key], f'{key} of the {side} option set', 400)
        option_list = option_list_check(said.get('optionList'), f'the options of the {side} option set')
        if option_list:
            one['optionList'] = option_list
        out[side] = one
    out['optionList'] = option_pair_list_check(data.get('optionList'))
    out['onMissing'] = _one_of(data.get('onMissing'), ON_MISSING_LIST, 'onMissing', 'fail')
    return out


_CHECK_BY_KIND = {KIND_ACTION: _action_check, KIND_PLAN: _plan_check, KIND_SCOPE: _scope_check, KIND_CHOICE_MAP: _choice_map_check, KIND_VERSIONED_PLAN: _versioned_plan_check}
# the keys every resource has, then those of each kind: what /1 says. Anything else in a file is not of the format
ENVELOPE_KEY_LIST = ['format', 'kind', 'id', 'name', 'description', 'note', 'timeCreated', 'timeUpdated']
KEY_BY_KIND = {
    # outputFolder: of a plan file alone, read by the Migration check execution tool (the folder its runs are written into)
    KIND_VERSIONED_PLAN: ['versionList', 'outputFolder', 'actionOutputFolder'],
    KIND_PLAN: ['source', 'target', 'option', 'actionList', 'scope'],
    KIND_ACTION: ['check', 'source', 'target', 'rowSet', 'filter', 'targetFilter', 'identify', 'columnList', 'batchSize', 'isDisabled'],
    KIND_SCOPE: ['type', 'itemList', 'groupList'],
    KIND_CHOICE_MAP: ['source', 'target', 'optionList', 'onMissing'],
}


def kind_check(kind: Any) -> str:
    if kind not in KIND_LIST:
        raise invalid(f'a resource of the input tool is one of {", ".join(KIND_LIST)}, not {kind}')
    return kind


def resource_upgrade(data: dict) -> dict:
    """a resource of a format before, read as one of this format. /1 is the first: nothing to do yet;
    a later format adds its step here, so a file written by any version before is still read"""
    return data


def resource_check(data: Any, kind: str = '') -> dict:
    """A resource in its form: the keys every kind has, then those of its kind, in a fixed order, with
    nothing a version of the format does not say. Refused: no mapping, another format, a kind or a value
    no list of the format holds. kind: the kind it must be (where a file stands says it)"""
    if not isinstance(data, dict):
        raise invalid('a resource is a mapping: { format, kind, id, name, ... }')
    number = format_number_of(data.get('format') or FORMAT)
    if number is None:
        raise invalid(f'a resource of the input tool says its format ({FORMAT}), not {data.get("format")}')
    if number > FORMAT_NUMBER:
        raise invalid(f'written in the format {data.get("format")}, which this version of the tool does not read yet (it reads up to {FORMAT}): update the tool')
    data = resource_upgrade(copy.deepcopy(data))
    said_kind = kind_check(data.get('kind') or kind)
    if kind and said_kind != kind:
        raise invalid(f'a {KIND_LABEL[kind].lower()} is expected here, not a {KIND_LABEL[said_kind].lower()}')
    out: Dict[str, Any] = {'format': FORMAT, 'kind': said_kind, 'id': id_check(data.get('id'), 'the id of a resource'), 'name': _text(data.get('name'), 'the name of a resource', 400).strip()}
    for key in ('description', 'note'):
        if data.get(key):
            out[key] = _text(data[key], f'the {key} of a resource')
    for key in ('timeCreated', 'timeUpdated'):
        if data.get(key):
            out[key] = _text(data[key], key, 64)
    out.update(_CHECK_BY_KIND[said_kind](data))
    if said_kind == KIND_VERSIONED_PLAN:
        # what the plan is called and said to be now is what its latest version says
        latest = out['versionList'][-1]['plan']
        out['name'] = latest['name'] or out['name']
        for key in ('description', 'note'):
            if latest.get(key):
                out[key] = latest[key]
            else:
                out.pop(key, None)
        out = {key: out[key] for key in [*ENVELOPE_KEY_LIST, 'versionList'] if key in out}
    return out


def resource_unknown_key_list(data: Any) -> List[str]:
    """the keys of a resource as it was written that this version of the format does not say: left out
    when it is read, and said (a file of a later tool, or a slip of the hand)"""
    if not isinstance(data, dict) or data.get('kind') not in KEY_BY_KIND:
        return []
    known = set(ENVELOPE_KEY_LIST) | set(KEY_BY_KIND[data['kind']])
    return sorted(key for key in data if key not in known and data[key] not in (None, '', [], {}))


def _plan_body_reference_list(plan: dict, prefix: str = '') -> List[Tuple[str, str, str, str]]:
    """what the plan of a version names: its scopes, the option set mappings its actions go through"""
    out: List[Tuple[str, str, str, str]] = []
    for side, said in (plan.get('scope') or {}).items():
        for scope_type, ref in said.items():
            out.append((KIND_SCOPE, ref['id'], ref.get('name') or '', f'{prefix}{side} {scope_type} scope'))
    for action in plan.get('actionList') or []:
        for rule in action.get('columnList') or []:
            ref = ((rule.get('choice') or {}).get('map') or {}).get('ref')
            if ref:
                out.append((KIND_CHOICE_MAP, ref, (rule['choice']['map'].get('name') or ''), f'{prefix}the rule of {rule.get("source") or rule.get("target")} ({action_name_default(action) or action["id"]})'))
    return out


def version_plan_of(resource: dict, number: Optional[int] = None) -> dict:
    """the plan a version of a versioned plan holds (number: 1, 2, …; None: the latest)"""
    version_list = resource.get('versionList') or []
    if not version_list:
        return {}
    return (version_list[-1] if number is None else version_list[number - 1]).get('plan') or {}


def reference_list(resource: dict) -> List[Tuple[str, str, str, str]]:
    """what a resource names of other resources: [(kind, id, the name it had, where it names it)]. A versioned
    plan names what any of its versions names, each once, as the latest version naming it says it"""
    out: List[Tuple[str, str, str, str]] = []
    if resource.get('kind') == KIND_VERSIONED_PLAN:
        seen = set()
        version_list = resource.get('versionList') or []
        for number in range(len(version_list), 0, -1):
            prefix = '' if number == len(version_list) else f'version {number}: '
            for one in _plan_body_reference_list(version_list[number - 1].get('plan') or {}, prefix):
                if (one[0], one[1]) not in seen:
                    seen.add((one[0], one[1]))
                    out.append(one)
        return out
    if resource.get('kind') == KIND_PLAN:
        for one in resource.get('actionList') or []:
            out.append((KIND_ACTION, one['id'], one.get('name') or '', 'action'))
        for side, said in (resource.get('scope') or {}).items():
            for scope_type, ref in said.items():
                out.append((KIND_SCOPE, ref['id'], ref.get('name') or '', f'{side} {scope_type} scope'))
    if resource.get('kind') == KIND_ACTION:
        for rule in resource.get('columnList') or []:
            ref = ((rule.get('choice') or {}).get('map') or {}).get('ref')
            if ref:
                out.append((KIND_CHOICE_MAP, ref, (rule['choice']['map'].get('name') or ''), f'the rule of {rule.get("source") or rule.get("target")}'))
    return out


def action_name_default(action: dict) -> str:
    """the name an action shows while it has none: its two tables"""
    def side_name(side: str) -> str:
        table = (action.get(side) or {}).get('table') or {}
        return table.get('name') or table.get('logical') or ''
    source, target = side_name('source'), side_name('target')
    return f'{source} → {target}' if source or target else ''


def name_shown(resource: dict) -> str:
    """the name a resource is shown by: its own, else what its kind makes of what it holds"""
    if resource.get('name'):
        return resource['name']
    if resource.get('kind') == KIND_ACTION:
        return action_name_default(resource)
    return ''
