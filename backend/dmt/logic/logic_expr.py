"""Logic expressions (doc/dmt_impl_logic.md): AND, OR and NOT over leaves of any kind, nested as deep
as needed. The one implementation of such a tree in the tool: whatever joins conditions by and / or /
not (a row filter, how the records a lookup refers to are held together) is a logic expression whose
leaves are its own, and gives what a leaf means as a function.

    group    { op: and | or, itemList: [node, ...] }   every one, or any one, of its items holds
             { op: not, itemList: [node, ...] }        none of its items holds (one item: it does not)
    leaf     any dict whose op is not one of LOGIC_OP_LIST: what it says is its owner's
    nothing  None, {} or a group of no items: holds (a filter of no condition keeps every row)

    logic_eval(node, leaf_eval)              whether it holds, leaf_eval(leaf) -> bool
    logic_trace(node, leaf_eval)             the same, with the result of every node, for saying why
    logic_leaf_list(node)                    its leaves, in the order they are met
    logic_check(node, leaf_check)            what is wrong with it: [{ level, message }]
    logic_text(node, leaf_text)              it in words: a and (b or c), not (d)
    logic_map(node, leaf_map)                the same tree, each leaf replaced

Nothing here knows a leaf: an owner (dmt/etl/etl_filter.py, dmt/check/check_rule.py) holds the meaning.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

LOGIC_OP_LIST = ['and', 'or', 'not']
LOGIC_DEPTH_MAX = 12


def logic_is_group(node: Any) -> bool:
    return isinstance(node, dict) and node.get('op') in LOGIC_OP_LIST


def logic_is_empty(node: Any) -> bool:
    """nothing said: None, {}, or a group of no items"""
    return not node or (logic_is_group(node) and not node.get('itemList'))


def logic_eval(node: Any, leaf_eval: Callable[[dict], bool]) -> bool:
    """whether it holds. A group of no items holds; not over several items holds when none does"""
    if logic_is_empty(node):
        return True
    if not logic_is_group(node):
        return bool(leaf_eval(node))
    result_iter = (logic_eval(item, leaf_eval) for item in node.get('itemList') or [])
    op = node['op']
    if op == 'and':
        return all(result_iter)
    if op == 'or':
        return any(result_iter)
    return not any(result_iter)


def logic_trace(node: Any, leaf_eval: Callable[[dict], bool]) -> dict:
    """whether it holds, with the result of every node: { result, op?, itemList? } for a group,
    { result, leaf } for a leaf. Every leaf is evaluated (no short cut), so the trace says each"""
    if logic_is_empty(node):
        return {'result': True, 'op': (node or {}).get('op') or 'and', 'itemList': []}
    if not logic_is_group(node):
        return {'result': bool(leaf_eval(node)), 'leaf': node}
    item_list = [logic_trace(item, leaf_eval) for item in node.get('itemList') or []]
    result_list = [one['result'] for one in item_list]
    op = node['op']
    result = all(result_list) if op == 'and' else any(result_list) if op == 'or' else not any(result_list)
    return {'result': result, 'op': op, 'itemList': item_list}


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
    """it in words: the leaves as leaf_text says them, joined by and / or, not (...) around what
    none of holds; a nested group in parentheses. word: the words of and, or, not in another wording"""
    said = {'and': 'and', 'or': 'or', 'not': 'not', **(word or {})}
    if logic_is_empty(node):
        return ''
    if not logic_is_group(node):
        return leaf_text(node)
    part_list = [text for text in (logic_text(item, leaf_text, word, False) for item in node.get('itemList') or []) if text]
    if not part_list:
        return ''
    if node['op'] == 'not':
        inner = part_list[0] if len(part_list) == 1 else f' {said["or"]} '.join(part_list)
        return f'{said["not"]} ({inner})'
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
