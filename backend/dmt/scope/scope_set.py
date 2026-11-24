"""A reading narrowed by scopes (doc/dmt_core_scope.md#of-concern): what a tool takes as the tables
and the option sets **of concern** of a database, computed each time from what was read of it and the
scopes it is given, never kept.

    reading           the active reading of a database (DatabaseObject.reading_active), or any reading
                      of that shape: { schema, tableTime, tableFrom, choiceFrom, meta }
    table scope       the tables of concern are the tables of the reading its items name; none given:
                      every table read
    option set scope  the option sets of concern are those its items name; or, derived, those the
                      columns of the tables of concern use (local, global, both); none given: every
                      option set read

    scope ref   { holder, scope, groupList? }        a scope kept under a holder: the whole of it, or
                                                     the groups of it named (the items in any of them:
                                                     scope_group.py)
                { from: tables, kind }               option sets only: derived from the tables of concern

reading_scoped answers a reading of the same shape holding what is of concern alone, with what the
scopes did (concern), and the problems met: a scope that is gone or matches nothing is an error (nothing
can go on with it), an item that finds nothing a warning (the rest goes on).
"""
from __future__ import annotations

from typing import Dict, List, Optional

from dmt.scope.scope_group import group_list_of, scope_item_list_of, scope_ref_text
from dmt.scope.scope_match import entry_of, scope_match
from dmt.suggest import CHOICE_KIND_LIST, choice_list_of_tables


def scope_ref_check(ref, scope_type: str) -> Optional[dict]:
    """a scope named by something using it: { holder, scope }, or for option sets { from: tables, kind };
    None for none"""
    from dmt.core.error import invalid
    if not ref:
        return None
    if not isinstance(ref, dict):
        raise invalid('a scope is named { holder, scope }')
    if ref.get('from') == 'tables':
        if scope_type != 'choice':
            raise invalid('only the option sets of concern are derived from the tables of concern')
        kind = ref.get('kind') or 'both'
        if kind not in CHOICE_KIND_LIST:
            raise invalid(f'the option sets derived from the tables of concern are one of {CHOICE_KIND_LIST}')
        return {'from': 'tables', 'kind': kind}
    if not ref.get('scope'):
        raise invalid('a scope is named by its id: { holder, scope }')
    group_list = ref.get('groupList') or []
    if not isinstance(group_list, list) or any(not isinstance(one, str) for one in group_list):
        raise invalid('the groups of a scope are named by a list of their ids: { holder, scope, groupList }')
    group_list = list(dict.fromkeys(one for one in group_list if one and one != 'all'))
    return {**({'holder': str(ref['holder'])} if ref.get('holder') else {}), 'scope': str(ref['scope']), **({'groupList': group_list} if group_list else {})}


def _scope_read(project, ref: dict, scope_type: str):
    """(the scope, '') or (None, why not)"""
    from dmt.core.error import DmtError
    from dmt.scope.scope_store import TYPE_WORD, ScopeStore
    try:
        store = ScopeStore(project, ref.get('holder') or '')
    except DmtError:
        return None, f'the scope {ref.get("scope")} is of a resource that is gone'
    found = store.find(ref['scope'])
    if not found:
        return None, f'{store.holder["name"]} has no scope {ref["scope"]} (any more)'
    if found.get('type') != scope_type:
        return None, f'{found.get("name") or ref["scope"]} is a scope of {TYPE_WORD.get(found.get("type"), found.get("type"))}, not of {TYPE_WORD[scope_type]}'
    # the groups of it named: the items in any of them; one that is gone cannot be followed
    name_by = {one['id']: one.get('name') or one['id'] for one in group_list_of(found)}
    gone = [one for one in ref.get('groupList') or [] if one not in name_by]
    if gone:
        return None, f'the scope {found.get("name") or ref["scope"]} has no group {", ".join(gone)} (any more)'
    group_name_list = [name_by[one] for one in ref.get('groupList') or []]
    return {**found, 'itemList': scope_item_list_of(found, ref.get('groupList')), 'holderName': store.holder['name'], 'holderKind': store.holder['kind'],
            'path': f'{store.holder["path"]}/scope/{found["id"]}', 'groupNameList': group_name_list,
            'text': scope_ref_text(found.get('name') or found['id'], group_name_list)}, ''


def reading_scoped(project, reading: dict, table_ref: Optional[dict] = None, choice_ref: Optional[dict] = None) -> dict:
    """A reading with what is of concern alone:

        { ...reading (schema, tableTime, tableFrom, choiceFrom narrowed; meta of what is left),
          concern: { tableCount, tableTotal, choiceCount, choiceTotal,
                     tableScope?: { holder, scope, name, path, itemCount, matchCount, missingCount, missingList },
                     choiceScope?: the same, or { from: tables, kind, unknownCount } },
          problemList: [{ level: error | warning, message }] }

    With an error the side it is of is left empty: nothing is taken to be of concern by mistake."""
    schema = reading.get('schema') or {}
    table_all = list(schema.get('tableList') or [])
    choice_all = list(schema.get('choiceList') or [])
    problem_list: List[dict] = []
    concern: Dict[str, object] = {'tableTotal': len(table_all), 'choiceTotal': len(choice_all)}

    def narrow(ref: dict, scope_type: str, thing_list: List[dict], key: str) -> List[dict]:
        scope, why = _scope_read(project, ref, scope_type)
        word = 'tables' if scope_type == 'table' else 'option sets'
        if not scope:
            problem_list.append({'level': 'error', 'message': f'its {word} of concern: {why}'})
            concern[key] = {**ref, 'isMissing': True}
            return []
        found = scope_match(scope.get('itemList') or [], [entry_of(scope_type, thing) for thing in thing_list])
        concern[key] = {**ref, 'name': scope.get('name') or scope['id'], 'text': scope['text'], 'groupNameList': scope['groupNameList'],
                        'holderName': scope['holderName'], 'holderKind': scope['holderKind'], 'path': scope['path'],
                        'itemCount': len(scope.get('itemList') or []), 'matchCount': len(found['logicalList']), 'missingCount': found['missingCount'],
                        'missingList': [(one.get('logical') or one.get('name') or '') for one in found['missingList'][:50]]}
        # named as it is written: the scope, with its groups when some are named
        name = scope['text']
        if found['isEmpty']:
            problem_list.append({'level': 'error', 'message': f'none of the {word} of the scope {name} was read: nothing is of concern' if scope.get('itemList') else f'the scope {name} is empty: nothing is of concern'})
            return []
        for text in found['warningList']:
            problem_list.append({'level': 'warning', 'message': f'the scope {name}: {text}'})
        wanted = set(found['logicalList'])
        name_key = 'logical' if scope_type == 'table' else 'name'
        return [thing for thing in thing_list if thing[name_key] in wanted]

    table_list = narrow(table_ref, 'table', table_all, 'tableScope') if table_ref else table_all
    if choice_ref and choice_ref.get('from') == 'tables':
        derived = choice_list_of_tables(table_list, {choice['name']: choice for choice in choice_all}, choice_ref.get('kind') or 'both')
        choice_list = derived['choiceList']
        concern['choiceScope'] = {**choice_ref, 'unknownCount': len(derived['unknownList'])}
        if derived['unknownList']:
            shown = ', '.join(one['name'] for one in derived['unknownList'][:6])
            problem_list.append({'level': 'warning', 'message': f'{len(derived["unknownList"])} option sets its tables of concern use were not read: {shown}'})
    elif choice_ref:
        choice_list = narrow(choice_ref, 'choice', choice_all, 'choiceScope')
    else:
        choice_list = choice_all
    if not table_ref and not choice_ref:
        return {**reading, 'concern': {**concern, 'tableCount': len(table_all), 'choiceCount': len(choice_all)}, 'problemList': []}
    table_set = {table['logical'] for table in table_list}
    choice_set = {choice['name'] for choice in choice_list}
    from dmt.schema.schema_check import schema_hash
    narrowed = {**schema, 'tableList': sorted(table_list, key=lambda one: one['logical']), 'choiceList': sorted(choice_list, key=lambda one: one['name']),
                'relationshipManyToManyList': [rel for rel in schema.get('relationshipManyToManyList') or [] if rel.get('intersect') in table_set or {rel.get('table1'), rel.get('table2')} <= table_set]}
    table_time = {logical: time for logical, time in (reading.get('tableTime') or {}).items() if logical in table_set}
    meta = {**(reading.get('meta') or {}), 'hash': schema_hash(narrowed), 'tableCount': len(table_list), 'choiceCount': len(choice_list),
            'time': max(table_time.values()) if table_time else (reading.get('meta') or {}).get('time')}
    return {**reading, 'schema': narrowed, 'tableTime': table_time,
            'tableFrom': {logical: one for logical, one in (reading.get('tableFrom') or {}).items() if logical in table_set},
            'choiceFrom': {name: one for name, one in (reading.get('choiceFrom') or {}).items() if name in choice_set},
            'meta': meta, 'concern': {**concern, 'tableCount': len(table_list), 'choiceCount': len(choice_list)}, 'problemList': problem_list}
