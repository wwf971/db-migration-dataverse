"""What a plan depends on, declared by name, whatever kind of plan it is (doc/dmt_core_plan.md#dependencies;
the principle: doc/dmt_core_principle.md#the-model, *Depend by name*). Nothing of a check or of a
migration is in it: a check plan (dmt/check/check_depend.py) and a migration plan (dmt/mig/mig_map.py)
say which columns what they hold names, and hold it here.

A plan never holds a thing of another resource by its identity alone: it says **what it expects** to
find, by name and type, and holds that expectation against what it finds each time it is resolved.

    an expectation     what a user of two tables (an action of a check plan, a table map of a
                       migration plan) expects of them: each table by its logical name with its display
                       name, each column it names by its logical name with its display name, its type,
                       the option set it uses, the tables a lookup refers to. Written by the plan
                       whenever the user is written, never by a person, and kept with the side of the
                       user whatever table or version it is moved to

    { side: { table: { logical, name? }, column: { logical: { name, type, choice?, targetList? } } } }

A dependency not as expected is an **abnormality**, never an error and never an exception: it is said
(kind, where, what was expected, what was found), what needs it is left out and the rest goes on, and a
person processes it. Its effect says what is left out:

    run       the users reading through a parameter cannot run (bound to nothing, or to what is gone)
    action    the user is left out (an action of a check, a table map of a migration)
    rule      one part of it is left out (a rule of a check, a column entry of a table map)
    none      nothing is left out: said

who meets it is named by the kind of plan: an action (action, actionName) or a table map (map,
mapName); abnormality_group_list gathers each thing once with whoever meets it.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set

SIDE_LIST = ('source', 'target')
# what a column is expected to be besides its name: a difference of these is a change; of its display
# name alone, nothing (a name people read is renamed freely)
COLUMN_EXPECT_KEY_LIST = ('type', 'choice', 'targetList')
EFFECT_LIST = ['run', 'action', 'rule', 'none']
ABNORMAL_KIND_LIST = ['binding-none', 'binding-missing', 'through-missing', 'table-missing', 'version-missing', 'table-map-missing', 'column-missing',
                      'table-changed', 'column-changed', 'choice-missing', 'choice-map-missing', 'scope-missing', 'table-not-read', 'table-differs']


def table_expect_of(table: Optional[dict], logical: str = '') -> dict:
    """what is expected of a table: its logical name and its display name"""
    out = {'logical': str((table or {}).get('logical') or logical or '')}
    if table:
        out['name'] = table.get('name') or ''
    return out


def column_expect_of(column: Optional[dict]) -> dict:
    """what a column is expected to be: its display name, its type, its option set, the tables a lookup
    refers to; {} when it was never found"""
    if not column:
        return {}
    out: Dict[str, Any] = {'name': column.get('name') or '', 'type': column.get('type') or ''}
    if column.get('choice'):
        out['choice'] = column['choice']
    if column.get('targetList'):
        out['targetList'] = list(column['targetList'])
    return out


def column_change_list(expected: dict, found: dict) -> List[dict]:
    """how a column found differs from what was expected of it: [{ key, expected, found }]; an
    expectation that says nothing of a key (never found) differs in nothing"""
    if 'type' not in expected:
        return []
    out = []
    for key in COLUMN_EXPECT_KEY_LIST:
        if key == 'targetList':
            before, after = sorted(expected.get(key) or []), sorted(found.get(key) or [])
        else:
            before, after = expected.get(key) or '', found.get(key) or ''
        if before != after:
            out.append({'key': key, 'expected': before or None, 'found': after or None})
    return out


def expect_update_of(expect_before: Optional[dict], names: Dict[str, Dict[str, Set[str]]], table_by_side: Dict[str, Optional[dict]],
                     is_accepted: bool = False) -> dict:
    """What a user of two tables expects of them, as it is written now. names: the columns it names on
    each side ({ side: { column: { where } } }, said by the kind of plan); table_by_side: the definition
    each side reads now (None when it reads none).

    **The expectation belongs to the side of the user, not to the table it reads**: moved to another
    table or another version of it, a column it named keeps what was expected of it, so whatever the
    table read now lacks or has otherwise is said until a person accepts it (is_accepted takes every
    column found, and the table, as they are now). A column named anew is expected as its table has it,
    or by its name alone when its table lacks it; a column no longer named is dropped. A side expected
    of nothing yet expects its table as it is."""
    out: Dict[str, Any] = {}
    for side in SIDE_LIST:
        table = table_by_side.get(side)
        before = (expect_before or {}).get(side) or {}
        table_expect = before['table'] if before.get('table', {}).get('logical') and not (is_accepted and table) else table_expect_of(table)
        column_before = before.get('column') or {}
        column_by = {one['logical']: one for one in (table or {}).get('columnList') or []}
        column: Dict[str, dict] = {}
        for name in sorted((names.get(side) or {})):
            found = column_by.get(name)
            if found and (is_accepted or not column_before.get(name)):
                column[name] = column_expect_of(found)
            else:
                column[name] = dict(column_before.get(name) or {})
        out[side] = {'table': table_expect, 'column': column}
    return out


# ---------- abnormalities, gathered for whoever processes them

def abnormal(kind: str, effect: str, message: str, **detail: Any) -> dict:
    """an abnormality: { kind, effect, message, param?, side?, table?, tableId?, version?, column?, choice?,
    expected?, found?, changeList?, action? | map?, actionName? | mapName?, where? }"""
    return {'kind': kind, 'effect': effect, 'message': message, **{key: value for key, value in detail.items() if value is not None}}


def abnormal_id_of(one: dict) -> str:
    """one thing found not as expected, whoever meets it: its kind and what it names"""
    return ':'.join(str(one.get(key) or '') for key in ('kind', 'param', 'tableId', 'table', 'version', 'column', 'choice', 'choiceMap', 'tableMap'))


def abnormality_group_list(abnormal_list: Iterable[dict], who: str = 'action') -> List[dict]:
    """the abnormalities met, each thing once with every one who meets it ({who}List: [{ id, name, side?,
    effect, where? }]; who: action of a check plan, map of a migration plan): what a person goes through,
    the gravest effect first"""
    by_id: Dict[str, dict] = {}
    list_key, name_key = f'{who}List', f'{who}Name'
    for one in abnormal_list:
        key = abnormal_id_of(one)
        group = by_id.get(key)
        if not group:
            group = {**{k: v for k, v in one.items() if k not in (who, name_key, 'where', 'effect', 'side')}, 'id': key, 'effect': one['effect'], list_key: [], 'sideList': []}
            by_id[key] = group
        if EFFECT_LIST.index(one['effect']) < EFFECT_LIST.index(group['effect']):
            group['effect'] = one['effect']
        if one.get('side') and one['side'] not in group['sideList']:
            group['sideList'].append(one['side'])
        if one.get(who):
            if not any(each['id'] == one[who] and each.get('side') == one.get('side') for each in group[list_key]):
                group[list_key].append({'id': one[who], 'name': one.get(name_key) or one[who], 'effect': one['effect'],
                                        **({'side': one['side']} if one.get('side') else {}), **({'where': one['where']} if one.get('where') else {})})
    return sorted(by_id.values(), key=lambda group: (EFFECT_LIST.index(group['effect']), ABNORMAL_KIND_LIST.index(group['kind']) if group['kind'] in ABNORMAL_KIND_LIST else 99,
                                                     str(group.get('param') or ''), str(group.get('table') or ''), str(group.get('column') or '')))
