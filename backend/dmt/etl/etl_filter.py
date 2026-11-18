"""Row filters (doc/dmt_impl_etl_ops.md#row-filters): which rows of a table something is about, as a
tree of conditions. Evaluated by the tool on the rows it read, so a filter means the same whatever
the database is reached through.

    condition   { column, op, value?, isCaseIgnored? }      one column held against a value
                op: eq ne gt ge lt le contains starts-with ends-with in is-empty is-not-empty
    group       { op: and | or, itemList: [filter, ...] }   every one, or any one, of its items
                { op: not, itemList: [filter] }             its item does not hold (several: none holds)
    nothing     None, {} or a group of no items: every row

    filter_eval          whether a row passes
    filter_check         what is wrong with a filter as it is written, against the columns of its table
    filter_column_list   the columns a filter reads
    filter_text          a filter in words

The conditions are declared in etl_op.yaml (filterOpList: label, the type classes each is for,
whether it takes a value); a value is read as the type of its column means it (etl_compare.py).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from dmt.etl.etl_compare import is_empty, type_class_of, value_equal, value_order
from dmt.etl.etl_op import FILTER_OP_DECLARE_LIST

LOGIC_OP_LIST = ['and', 'or', 'not']
FILTER_OP_BY_ID: Dict[str, dict] = {one['id']: one for one in FILTER_OP_DECLARE_LIST}


def filter_is_empty(node: Optional[dict]) -> bool:
    return not node or (node.get('op') in LOGIC_OP_LIST and not node.get('itemList'))


def filter_is_group(node: dict) -> bool:
    return node.get('op') in LOGIC_OP_LIST


def filter_eval(node: Optional[dict], row: dict, type_by_column: Optional[Dict[str, str]] = None) -> bool:
    """whether a row passes a filter. type_by_column: the type of each column (Dataverse's), by which
    a value is read; a column without one is compared as it is"""
    if filter_is_empty(node):
        return True
    op = node.get('op')
    if op in LOGIC_OP_LIST:
        result_list = (filter_eval(item, row, type_by_column) for item in node.get('itemList') or [])
        if op == 'and':
            return all(result_list)
        if op == 'or':
            return any(result_list)
        return not any(result_list)
    column = node.get('column')
    kind = (type_by_column or {}).get(column) or ''
    return FILTER_FN[op](row.get(column), node.get('value'), kind, bool(node.get('isCaseIgnored')))


# ---------- the conditions

def _text_pair(left: Any, right: Any, is_case_ignored: bool):
    a, b = ('' if left is None else str(left)), ('' if right is None else str(right))
    return (a.lower(), b.lower()) if is_case_ignored else (a, b)


def _same(left: Any, right: Any, kind: str, is_case_ignored: bool) -> bool:
    if is_case_ignored and isinstance(left, str) and isinstance(right, str):
        return left.lower() == right.lower()
    type_class = type_class_of(kind)
    if type_class in ('number', 'choice', 'boolean', 'time') and not is_empty(left) and not is_empty(right):
        a, b = value_order(left, type_class), value_order(right, type_class)
        if a is not None and b is not None:
            return a == b
    return value_equal(right, left, kind)


def _ordered(compare: Callable[[Any, Any], bool]) -> Callable:
    def run(left: Any, right: Any, kind: str, is_case_ignored: bool) -> bool:
        type_class = type_class_of(kind) or ('number' if isinstance(left, (int, float)) and not isinstance(left, bool) else 'text')
        a, b = value_order(left, type_class), value_order(right, type_class)
        if a is None or b is None:
            return False
        if is_case_ignored and isinstance(a, str) and isinstance(b, str):
            a, b = a.lower(), b.lower()
        try:
            return compare(a, b)
        except TypeError:
            return False
    return run


def _in(left: Any, right: Any, kind: str, is_case_ignored: bool) -> bool:
    return any(_same(left, one, kind, is_case_ignored) for one in (right if isinstance(right, list) else [right]))


FILTER_FN: Dict[str, Callable[[Any, Any, str, bool], bool]] = {
    'eq': _same,
    'ne': lambda left, right, kind, is_case_ignored: not _same(left, right, kind, is_case_ignored),
    'gt': _ordered(lambda a, b: a > b),
    'ge': _ordered(lambda a, b: a >= b),
    'lt': _ordered(lambda a, b: a < b),
    'le': _ordered(lambda a, b: a <= b),
    'contains': lambda left, right, kind, is_case_ignored: (lambda pair: pair[1] in pair[0])(_text_pair(left, right, is_case_ignored)),
    'starts-with': lambda left, right, kind, is_case_ignored: (lambda pair: pair[0].startswith(pair[1]))(_text_pair(left, right, is_case_ignored)),
    'ends-with': lambda left, right, kind, is_case_ignored: (lambda pair: pair[0].endswith(pair[1]))(_text_pair(left, right, is_case_ignored)),
    'in': _in,
    'is-empty': lambda left, right, kind, is_case_ignored: is_empty(left),
    'is-not-empty': lambda left, right, kind, is_case_ignored: not is_empty(left),
}


# ---------- a filter as it is written

def filter_column_list(node: Optional[dict]) -> List[str]:
    """the columns a filter reads, each once, in the order they are met"""
    out: List[str] = []

    def walk(one: Optional[dict]) -> None:
        if filter_is_empty(one):
            return
        if filter_is_group(one):
            for item in one.get('itemList') or []:
                walk(item)
        elif one.get('column') and one['column'] not in out:
            out.append(one['column'])
    walk(node)
    return out


def filter_check(node: Optional[dict], type_by_column: Optional[Dict[str, str]] = None, depth: int = 0) -> List[dict]:
    """what is wrong with a filter as it is written: [{ level, message }]. type_by_column: the columns
    of its table with their types; without it, the columns are not looked for"""
    out: List[dict] = []

    def add(level: str, message: str) -> None:
        out.append({'level': level, 'message': message})
    if filter_is_empty(node):
        return out
    if not isinstance(node, dict):
        add('error', 'a filter is a condition { column, op, value } or a group { op: and | or | not, itemList }')
        return out
    op = node.get('op')
    if op in LOGIC_OP_LIST:
        if depth > 12:
            add('error', 'a filter is nested no deeper than 12 groups')
            return out
        for item in node.get('itemList') or []:
            out.extend(filter_check(item, type_by_column, depth + 1))
        return out
    declared = FILTER_OP_BY_ID.get(op)
    if not declared:
        add('error', f'a condition is one of {", ".join(FILTER_OP_BY_ID)}, not {op}')
        return out
    column = node.get('column')
    if not column:
        add('error', f'a condition ({op}) names its column')
        return out
    if type_by_column is not None and column not in type_by_column:
        add('error', f'the table has no column {column}')
        return out
    type_class = type_class_of((type_by_column or {}).get(column))
    if declared.get('typeList') and type_class and type_class not in declared['typeList']:
        add('warning', f'{column} {declared["label"]}: the condition is for {" or ".join(declared["typeList"])} values, and the column holds a {type_class}')
    if declared.get('isValued', True):
        value = node.get('value')
        if declared.get('isList'):
            if not isinstance(value, list) or not value:
                add('error', f'{column} {declared["label"]}: the condition takes a list of values')
        elif is_empty(value) and not isinstance(value, bool):
            add('error', f'{column} {declared["label"]}: the condition takes a value (an empty one is asked with is-empty)')
        elif type_class in ('number', 'time') and value_order(value, type_class) is None:
            add('error', f'{column} {declared["label"]} {value}: not a {"number" if type_class == "number" else "time"}')
    return out


def filter_text(node: Optional[dict], is_top: bool = True) -> str:
    """a filter in words: new_state is 0 and not (new_name contains "x")"""
    if filter_is_empty(node):
        return ''
    op = node.get('op')
    if op in LOGIC_OP_LIST:
        part_list = [text for text in (filter_text(item, False) for item in node.get('itemList') or []) if text]
        if not part_list:
            return ''
        if op == 'not':
            inner = part_list[0] if len(part_list) == 1 else ' or '.join(part_list)
            return f'not ({inner})'
        if len(part_list) == 1:
            return part_list[0]
        joined = f' {op} '.join(part_list)
        return joined if is_top else f'({joined})'
    declared = FILTER_OP_BY_ID.get(op) or {'label': op}
    if not declared.get('isValued', True):
        return f'{node.get("column")} {declared["label"]}'
    value = node.get('value')
    shown = ', '.join(_value_text(one) for one in value) if isinstance(value, list) else _value_text(value)
    return f'{node.get("column")} {declared["label"]} {shown}'


def _value_text(value: Any) -> str:
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, bool):
        return 'yes' if value else 'no'
    return str(value)
