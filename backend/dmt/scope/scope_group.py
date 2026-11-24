"""The groups of a scope, and how a scope is named with them (doc/dmt_core_scope.md#groups).

**A group is one more subset of the items of its scope**, with a name: a way of sorting what is of
concern (masters, transactions; what is checked first). An item may be in several groups, or in none;
what an item is in is kept on the item (groupList: the ids of its groups), so an item taken out of the
scope leaves every group with it, and a group that goes takes nothing out of the scope.

    scope    { ..., groupList: [{ id, name, description? }], itemList: [{ logical?, name?, groupList?: [group id] }] }

**Whatever names a scope may name groups of it**: the scope whole, one group, or several together
(the items in any of them). Written as a text, with the names a person gave:

    Members                     the whole scope
    Members:all                 the same, said outright
    Members:Masters             one group
    Members:{Masters,Ledgers}   several groups: the items in any of them

and kept, by whoever uses it, as { holder, scope, groupList? } with the ids of the groups (a name may
change; an id does not). No group named is the whole scope.

Nothing here writes: the calls changing groups are in scope_store.py.
"""
from __future__ import annotations

import re
from typing import Any, List, Optional, Tuple

from dmt.core.error import invalid
from dmt.suggest.suggest_name import name_norm

GROUP_ALL = 'all'
GROUP_MAX = 200
# a name of a group stands in a text naming its scope: it holds none of the marks of that text
_NAME_FORBIDDEN = re.compile(r'[:{},]')
_REF_TEXT = re.compile(r'^(?P<scope>[^:]+?)\s*(?::\s*(?P<group>\{[^{}]*\}|[^{}:,]+))?$')


def group_list_of(scope: dict) -> List[dict]:
    return [dict(one) for one in scope.get('groupList') or [] if isinstance(one, dict) and one.get('id')]


def group_name_check(name: Any, scope: dict, group_id: str = '') -> str:
    """the name of a group: its own in its scope (whatever the case), never "all", and without the
    marks of a text naming a scope (: { } ,)"""
    text = str(name or '').strip()
    if not text:
        raise invalid('a group has a name')
    if _NAME_FORBIDDEN.search(text):
        raise invalid('the name of a group holds none of : { } , (they are the marks of a text naming a scope with its groups)')
    if name_norm(text) == GROUP_ALL:
        raise invalid('"all" names the whole scope: a group has another name')
    for one in group_list_of(scope):
        if one['id'] != group_id and name_norm(one.get('name') or '') == name_norm(text):
            raise invalid(f'the scope has a group {one.get("name")} already')
    return text


def group_find(scope: dict, word: Any) -> Optional[dict]:
    """a group of a scope by its id, else by its name (whatever the case)"""
    text = str(word or '').strip()
    found = next((one for one in group_list_of(scope) if one['id'] == text), None)
    return found or next((one for one in group_list_of(scope) if name_norm(one.get('name') or '') == name_norm(text)), None)


def group_id_list_resolve(scope: dict, said: Any) -> List[str]:
    """The groups something names, as their ids: [] for the whole scope. said: nothing, "all", one
    group, "{a,b}", or a list of groups, each by its id or its name. A group the scope lacks is refused"""
    if said is None or said == '' or said == []:
        return []
    if isinstance(said, str):
        text = said.strip()
        word_list = [one.strip() for one in text[1:-1].split(',')] if text.startswith('{') and text.endswith('}') else [text]
    elif isinstance(said, list):
        word_list = [str(one).strip() for one in said]
    else:
        raise invalid('the groups of a scope are named by a list of their ids or names, or as a text: group, {group1,group2}, all')
    word_list = [one for one in word_list if one]
    if not word_list or any(name_norm(one) == GROUP_ALL for one in word_list):
        return []
    out: List[str] = []
    for word in word_list:
        found = group_find(scope, word)
        if not found:
            raise invalid(f'the scope {scope.get("name") or scope.get("id") or ""} has no group {word}')
        if found['id'] not in out:
            out.append(found['id'])
    return out


def scope_item_list_of(scope: dict, group_id_list: Optional[List[str]] = None) -> List[dict]:
    """the items of a scope something names: all of them, or those in any of the groups named"""
    item_list = list(scope.get('itemList') or [])
    if not group_id_list:
        return item_list
    wanted = set(group_id_list)
    return [item for item in item_list if wanted & set(item.get('groupList') or [])]


def group_count_by(scope: dict) -> dict:
    """how many items each group of a scope holds, by its id"""
    out = {one['id']: 0 for one in group_list_of(scope)}
    for item in scope.get('itemList') or []:
        for group_id in item.get('groupList') or []:
            if group_id in out:
                out[group_id] += 1
    return out


def scope_ref_text(scope_name: str, group_name_list: Optional[List[str]] = None) -> str:
    """a scope named with its groups, as a text: Members, Members:Masters, Members:{Masters,Ledgers}"""
    group_name_list = [one for one in group_name_list or [] if one]
    if not group_name_list:
        return scope_name
    return f'{scope_name}:{group_name_list[0]}' if len(group_name_list) == 1 else f'{scope_name}:{{{",".join(group_name_list)}}}'


def scope_ref_text_parse(text: Any) -> Tuple[str, str]:
    """a text naming a scope with its groups read apart: (the scope, its groups as written: '', a
    name, "{a,b}" or "all")"""
    found = _REF_TEXT.match(str(text or '').strip())
    if not found:
        raise invalid('a scope is named scope, scope:group, scope:{group1,group2} or scope:all')
    return found.group('scope').strip(), (found.group('group') or '').strip()
