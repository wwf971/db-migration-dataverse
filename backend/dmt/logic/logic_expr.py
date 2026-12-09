"""Logic expressions (doc/dmt_impl_logic.md): AND, OR and NOT over leaves of any kind, nested as deep
as needed. The one implementation of such a tree in the tool: whatever joins conditions by and / or /
not (a row filter, how the records a lookup refers to are held together) is a logic expression whose
leaves are its own, and gives what a leaf means as a function.

    group    { op: and | or, itemList: [node, ...] }   every one, or any one, of its items holds
             { op: not, itemList: [node] }             exactly one item: holds when it does not. Never
                                                       several (read as NOR by one, NAND by another):
                                                       several are negated as a group inside it
    leaf     any dict whose op is not one of LOGIC_OP_LIST: what it says is its owner's
    nothing  None, {} or a group of no items: holds (a filter of no condition keeps every row)

    logic_eval(node, leaf_eval)              whether it holds, leaf_eval(leaf) -> bool (a not of
                                             several raises ValueError: logic_check says so first)
    logic_trace(node, leaf_eval)             the same, with the result of every node, for saying why
    logic_leaf_list(node)                    its leaves, in the order they are met
    logic_check(node, leaf_check)            what is wrong with it: [{ level, message }], a not of no
                                             item or of several among them
    logic_text(node, leaf_text)              it in words: a and (b or c), not (d)
    logic_map(node, leaf_map)                the same tree, each leaf replaced

Nothing here knows a leaf: an owner (dmt/etl/etl_filter.py, dmt/check/check_rule.py) holds the meaning.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

LOGIC_OP_LIST = ['and', 'or', 'not']
LOGIC_DEPTH_MAX = 12
# what is wrong with a not of no item or of several (logic-expr.js of the app says the same)
LOGIC_NOT_PROBLEM = 'NOT takes exactly one item: put a group inside it to negate several'


def logic_is_group(node: Any) -> bool:
    return isinstance(node, dict) and node.get('op') in LOGIC_OP_LIST


def logic_is_empty(node: Any) -> bool:
    """nothing said: None, {}, or a group of no items"""
    return not node or (logic_is_group(node) and not node.get('itemList'))


def _not_is_wrong(node: Any) -> bool:
    """a not holding no item or several: never judged, never read as and or as or (an itemList that is
    no list is logic_check's other problem)"""
    if not isinstance(node, dict) or node.get('op') != 'not':
        return False
    item_list = node.get('itemList')
    return item_list is None or (isinstance(item_list, list) and len(item_list) != 1)


def logic_eval(node: Any, leaf_eval: Callable[[dict], bool]) -> bool:
    """whether it holds. A group of no items holds; a not holds when its one item does not"""
    if logic_is_empty(node):
        return True
    if not logic_is_group(node):
        return bool(leaf_eval(node))
    if _not_is_wrong(node):
        raise ValueError(LOGIC_NOT_PROBLEM)
    result_iter = (logic_eval(item, leaf_eval) for item in node['itemList'])
    op = node['op']
    if op == 'and':
        return all(result_iter)
    if op == 'or':
        return any(result_iter)
    return not next(result_iter)


def logic_trace(node: Any, leaf_eval: Callable[[dict], bool]) -> dict:
    """whether it holds, with the result of every node: { result, op?, itemList? } for a group,
    { result, leaf } for a leaf. Every leaf is evaluated (no short cut), so the trace says each"""
    if logic_is_empty(node):
        return {'result': True, 'op': (node or {}).get('op') or 'and', 'itemList': []}
    if not logic_is_group(node):
        return {'result': bool(leaf_eval(node)), 'leaf': node}
    if _not_is_wrong(node):
        raise ValueError(LOGIC_NOT_PROBLEM)
    item_list = [logic_trace(item, leaf_eval) for item in node['itemList']]
    result_list = [one['result'] for one in item_list]
    op = node['op']
    result = all(result_list) if op == 'and' else any(result_list) if op == 'or' else not result_list[0]
    return {'result': result, 'op': op, 'itemList': item_list}


def logic_set_eval(node: Any, leaf_set: Callable[[dict], set], universe: set) -> set:
    """the things of a universe an expression holds of, as a set (never changed in place: a leaf's own set
    may be answered as it is), for an owner whose leaves answer the things they hold of (the rows of a
    table found by a pair of columns): a leaf the set leaf_set gives; and, what every item holds of (a NOT
    among them taken away from the others, when there are others, so the universe is never walked); or,
    what any item holds of; not, what its one item does not hold of. Nothing holds of everything, as
    logic_eval answers for nothing"""
    if logic_is_empty(node):
        return universe
    if not logic_is_group(node):
        return leaf_set(node)
    if _not_is_wrong(node):
        raise ValueError(LOGIC_NOT_PROBLEM)
    item_list = node.get('itemList') or []
    if node['op'] == 'or':
        out: set = set()
        for item in item_list:
            out |= logic_set_eval(item, leaf_set, universe)
        return out
    if node['op'] == 'not':
        return universe - logic_set_eval(item_list[0], leaf_set, universe)
    positive: List[set] = []
    negative: List[set] = []
    for item in item_list:
        if logic_is_group(item) and item['op'] == 'not' and len(item.get('itemList') or []) == 1:
            negative.append(logic_set_eval(item['itemList'][0], leaf_set, universe))
        else:
            positive.append(logic_set_eval(item, leaf_set, universe))
    if not positive:
        out = set(universe)
    else:
        positive.sort(key=len)
        out = positive[0].intersection(*positive[1:])
    for one in negative:
        out -= one
    return out


def logic_leaf_list(node: Any) -> List[dict]:
    out: List[dict] = []

    def walk(one: Any) -> None:
        if logic_is_empty(one):
            return
        if logic_is_group(one):
            for item in one.get('itemList') or []:
                walk(item)
        else:
            out.append(one)
    walk(node)
    return out


def logic_check(node: Any, leaf_check: Callable[[dict], List[dict]], what: str = 'an expression', depth_max: int = LOGIC_DEPTH_MAX) -> List[dict]:
    """what is wrong with it as it is written: [{ level, message }], its form and each leaf (leaf_check)"""
    out: List[dict] = []

    def walk(one: Any, depth: int) -> None:
        if _not_is_wrong(one):
            out.append({'level': 'error', 'message': f'NOT in {what} takes exactly one item: put a group inside it to negate several'})
        if logic_is_empty(one):
            return
        if not isinstance(one, dict):
            out.append({'level': 'error', 'message': f'{what} is a leaf or a group {{ op: and | or | not, itemList }}'})
            return
        if logic_is_group(one):
            if depth > depth_max:
                out.append({'level': 'error', 'message': f'{what} is nested no deeper than {depth_max} groups'})
                return
            if not isinstance(one.get('itemList'), list):
                out.append({'level': 'error', 'message': f'a group of {what} holds a list of items (itemList)'})
                return
            for item in one['itemList']:
                walk(item, depth + 1)
            return
        out.extend(leaf_check(one))
    walk(node, 0)
    return out


def logic_text(node: Any, leaf_text: Callable[[dict], str], word: Optional[Dict[str, str]] = None, is_top: bool = True) -> str:
    """it in words: the leaves as leaf_text says them, joined by and / or, not (...) around the one
    item of a not; a nested group in parentheses. word: the words of and, or, not in another wording"""
    said = {'and': 'and', 'or': 'or', 'not': 'not', **(word or {})}
    if logic_is_empty(node):
        return ''
    if not logic_is_group(node):
        return leaf_text(node)
    # the item of a not stands in the not's own parentheses: not (a or b)
    part_list = [text for text in (logic_text(item, leaf_text, word, node['op'] == 'not') for item in node.get('itemList') or []) if text]
    if not part_list:
        return ''
    if node['op'] == 'not':
        # its one item; several (a wrong form, logic_check says so) listed as they are, never joined by and or or
        return f'{said["not"]} ({", ".join(part_list)})'
    if len(part_list) == 1:
        return part_list[0]
    joined = f' {said[node["op"]]} '.join(part_list)
    return joined if is_top else f'({joined})'


def logic_map(node: Any, leaf_map: Callable[[dict], Any]) -> Any:
    """the same tree with each leaf replaced by what leaf_map answers"""
    if logic_is_empty(node):
        return node
    if not logic_is_group(node):
        return leaf_map(node)
    return {**node, 'itemList': [logic_map(item, leaf_map) for item in node.get('itemList') or []]}
