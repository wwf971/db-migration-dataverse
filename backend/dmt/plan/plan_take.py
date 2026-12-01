"""The tables of a plan worked on (doc/dmt_core_plan.md#the-tables-of-a-plan), whatever kind of plan it is:
a table taken into the plan (copied once from wherever it was, following none of it), changed in its
latest version, given a new version, moved to another parameter, removed; what its users (the actions of
a check plan, the table maps of a migration plan) read moved to another table or version; what is not
found as expected processed (another table, version or column pointed at, the expectation accepted, the
parts naming a column dropped). Every operation takes the plan (a PlanDocument of
dmt/plan/plan_document.py), writes it as changed (into what is not saved yet), and answers what it did;
the apis of each kind of plan answer the plan with it.

A side of a user, as it may be written:

    { table, version? }           a table of the plan and the version it reads (none said: the latest)
    { param, table }              the table of that logical name the plan has in the parameter, else
                                  copied from the database the parameter is bound to, as read
    { param, copyOf: source }     a copy of the table the other side reads, assumed to be in the parameter
                                  (a table the migration will make in it)
    { param, from: { param | database, table } }   copied from another database as read
    { param, definition }         written whole
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from dmt.core.error import conflict, invalid, not_found
from dmt.core.resource import DatabaseStore
from dmt.plan.plan_depend import SIDE_LIST
from dmt.plan.plan_table import (choice_used_of, column_check, definition_check, difference_text, table_difference, table_label, table_new, version_add, version_get,
                                 version_latest)
from dmt.schema.database_object import DatabaseObject
from dmt.schema.snapshot_format import SchemaIndex
from dmt.util.ids import time_now

SIDE_TAKE_WORD = ('a table of the plan { table, version? }; or one taken into it, assumed to be in a database parameter: { param, table } (of its database as read), '
                  '{ param, copyOf: source } (a copy of the table of the other side), { param, from: { param | database, table } } (of another database as read), '
                  '{ param, definition } (written whole)')
TABLE_PATCH_KEY_LIST = ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')


# ---------- a side, as it is written

def side_check(ref: Any, side: str, who_word: str = 'action') -> dict:
    """a side of a user as it may be written: a table of the plan and the version it reads, or what is
    taken into the plan for it when the user is written (side_take)"""
    ref = ref if isinstance(ref, dict) else {}
    if ref.get('param'):
        out: Dict[str, Any] = {'param': str(ref['param'])}
        if ref.get('definition') is not None:
            out['definition'] = definition_check(ref['definition'])
        elif ref.get('copyOf'):
            if ref['copyOf'] not in SIDE_LIST or ref['copyOf'] == side:
                raise invalid(f'the {side} table is a copy of the table of the other side: copyOf names it ({[one for one in SIDE_LIST if one != side][0]})')
            out['copyOf'] = str(ref['copyOf'])
        elif isinstance(ref.get('from'), dict) and ref['from'].get('table') and (ref['from'].get('param') or ref['from'].get('database')):
            out['from'] = {key: str(ref['from'][key]) for key in ('param', 'database', 'table') if ref['from'].get(key)}
        elif ref.get('table'):
            out['table'] = str(ref['table'])
        else:
            raise invalid(f'the {side} table of an {who_word} is {SIDE_TAKE_WORD}')
        for key in ('logical', 'name'):
            if ref.get(key):
                out[key] = str(ref[key])
        return out
    if not ref.get('table'):
        raise invalid(f'the {side} table of an {who_word} is {SIDE_TAKE_WORD}')
    out = {'table': str(ref['table'])}
    if ref.get('version') not in (None, ''):
        try:
            out['version'] = int(str(ref['version']).lstrip('v'))
        except ValueError:
            raise invalid(f'the version of the {side} table is its number')
    return out


def side_is_taken(ref: dict) -> bool:
    """a side naming what is taken into the plan, not a table of it yet"""
    return bool((ref or {}).get('param'))


def side_definition(resolver, ref: Optional[dict]) -> Optional[dict]:
    """the definition a side reads: of the table of the plan it names, at the version it names"""
    table = resolver.tables.get(str((ref or {}).get('table') or ''))
    version = version_get(table, (ref or {}).get('version')) if table else None
    return version['definition'] if version else None


# ---------- what is taken into the plan

def _database_of_param(resolver, param_id: str) -> dict:
    param = resolver.param_by_id.get(param_id) or {}
    return DatabaseStore(resolver.project).folder.find(str(param.get('database') or '')) or {}


def read_table(resolver, param_id: str = '', database_id: str = '', logical: str = '') -> Tuple[dict, dict]:
    """a table as its database was read last, and where it was read: (the table, from). Of the database a
    parameter is bound to, or of a database named; failing that, as the kind of plan knows it otherwise
    (resolver.table_elsewhere). Refused when it was read nowhere"""
    if database_id:
        database = DatabaseStore(resolver.project).get(database_id)
        try:
            external = DatabaseObject(resolver.project, database['id']).reading_active()
        except Exception:
            external = None
    else:
        param = resolver.param_by_id.get(param_id)
        if not param or param.get('type') != 'database':
            raise invalid(f'the plan has no database parameter {param_id}')
        database = _database_of_param(resolver, param_id)
        external = resolver.external(param_id)
    found = SchemaIndex(external['schema']).table(logical) if external else None
    if found:
        read_from = (external.get('tableFrom') or {}).get(logical) or {}
        return found, {'kind': 'reading', 'database': database.get('id'), 'databaseName': database.get('name') or database.get('id'), **({'param': param_id} if param_id else {}), 'table': logical,
                       'item': read_from.get('item'), 'versionId': read_from.get('versionId'), 'timeRead': read_from.get('timeRead'), 'time': time_now()}
    elsewhere = resolver.table_elsewhere(str(database.get('id') or ''), logical) if database.get('id') else None
    if elsewhere:
        return elsewhere
    raise invalid(f'{logical} is not in {database.get("name") or param_id or database_id} as read: scan its tables, or make the table in the plan')


def choice_take(plan, resolver, into_param: str, name_list: List[str], from_param: str = '', database_id: str = '') -> List[str]:
    """the option sets named copied into the plan, assumed to be in a parameter (those it has there
    already stay as they are): from the plan's own of another parameter, else from a database as read.
    Answers those copied; one found nowhere is left (what needs its labels says so)"""
    have = {one['name'] for one in resolver.choice_list_of(into_param)}
    made = []
    now = time_now()
    for name in name_list:
        if not name or name in have:
            continue
        found, said_from = None, None
        if from_param and from_param != into_param:
            found = resolver.choice_by(from_param).get(name)
            said_from = {'kind': 'choice', 'param': from_param, 'time': now} if found else None
        if not found:
            external = None
            database = {}
            if database_id:
                database = DatabaseStore(plan.project).folder.find(database_id) or {}
                try:
                    external = DatabaseObject(plan.project, database_id).reading_active() if database else None
                except Exception:
                    external = None
            else:
                external = resolver.external(from_param or into_param)
                database = _database_of_param(resolver, from_param or into_param)
            found = SchemaIndex(external['schema']).choice_by_name.get(name) if external else None
            read_from = ((external or {}).get('choiceFrom') or {}).get(name) or {}
            said_from = {'kind': 'reading', 'database': database.get('id'), 'databaseName': database.get('name') or database.get('id'), 'item': read_from.get('item'),
                         'versionId': read_from.get('versionId'), 'timeRead': read_from.get('timeRead'), 'time': now} if found else None
        if found:
            plan.data.setdefault('choiceList', []).append({**{key: copy.deepcopy(value) for key, value in found.items() if key not in ('param', 'from', 'localFrom')}, 'param': into_param, 'from': said_from})
            have.add(name)
            made.append(name)
    if made:
        resolver.tables_set(plan.table_list, plan.data.get('choiceList'))
    return made


def choice_put(plan, resolver, param: str, choice: dict, said_from: dict) -> None:
    """an option set copied into the plan as given (one of another plan), unless the parameter has one of
    its name already"""
    if choice.get('name') and choice['name'] not in resolver.choice_by(param):
        plan.data.setdefault('choiceList', []).append({**{key: copy.deepcopy(value) for key, value in choice.items() if key not in ('param', 'from', 'localFrom')}, 'param': param, 'from': said_from})
        resolver.tables_set(plan.table_list, plan.data.get('choiceList'))


def table_put(plan, resolver, table: dict, logical: str = '', name: str = '') -> dict:
    """a table taken into the plan: named as said, refused when the parameter holds a table of its name
    (a lookup finds a table by it)"""
    definition = version_latest(table)['definition']
    if logical:
        definition['logical'] = logical
    if name:
        definition['name'] = name
    if not definition.get('logical'):
        raise invalid('a table has a logical name')
    if resolver.tables.find(table['param'], definition['logical']):
        raise conflict(f'the plan has a table {definition["logical"]} in {table["param"]} already: choose it, or give the new one another logical name')
    plan.data.setdefault('tableList', []).append(table)
    resolver.tables_set(plan.table_list, plan.data.get('choiceList'))
    return table


def side_take(plan, resolver, ref: dict, side: str, user: dict) -> dict:
    """What a side of a user written names, as a table of the plan: { table, version }. A side naming
    what is taken (side_check) takes it into the plan, once, with the option sets its columns use. A side
    naming a table of the plan without a version reads the latest"""
    if not side_is_taken(ref):
        table = resolver.tables.get(str(ref.get('table') or ''))
        if table and ref.get('version') in (None, ''):
            return {'table': table['id'], 'version': version_latest(table)['number']}
        return {'table': str(ref.get('table') or ''), 'version': ref.get('version') or 1}
    param_id = ref['param']
    param = resolver.param_by_id.get(param_id)
    if not param or param.get('type') != 'database':
        raise invalid(f'the {side} table is assumed to be in a database parameter of the plan, not {param_id}')
    if ref.get('table') and not (ref.get('definition') is not None or ref.get('copyOf') or ref.get('from')):
        found = resolver.tables.find(param_id, ref['table'])
        if found:
            return {'table': found['id'], 'version': version_latest(found)['number']}
        read, read_from = read_table(resolver, param_id=param_id, logical=ref['table'])
        table = table_put(plan, resolver, table_new(param_id, read, read_from), ref.get('logical') or '', ref.get('name') or '')
        choice_take(plan, resolver, param_id, choice_used_of(read))
    elif ref.get('definition') is not None:
        table = table_put(plan, resolver, table_new(param_id, ref['definition'], {'kind': 'new'}), ref.get('logical') or '', ref.get('name') or '')
        choice_take(plan, resolver, param_id, choice_used_of(ref['definition']))
    elif ref.get('copyOf'):
        other = user.get(ref['copyOf']) or {}
        other_table = resolver.tables.get(str(other.get('table') or ''))
        other_version = version_get(other_table, other.get('version')) if other_table else None
        if not other_version:
            raise invalid(f'the {side} table is a copy of the {ref["copyOf"]} table, which is not read yet')
        table = table_put(plan, resolver, table_new(param_id, other_version['definition'], {'kind': 'table', 'table': other_table['id'], 'tableName': table_label(other_table, other_version),
                                                                                           'version': other_version['number']}),
                          ref.get('logical') or '', ref.get('name') or '')
        choice_take(plan, resolver, param_id, choice_used_of(other_version['definition']), from_param=other_table['param'])
    else:
        said = ref['from']
        read, read_from = read_table(resolver, param_id=said.get('param') or '', database_id=said.get('database') or '', logical=said['table'])
        table = table_put(plan, resolver, table_new(param_id, read, read_from), ref.get('logical') or '', ref.get('name') or '')
        choice_take(plan, resolver, param_id, choice_used_of(read), from_param=said.get('param') or '', database_id=said.get('database') or '')
    return {'table': table['id'], 'version': 1}


def sides_take(plan, resolver, user: dict) -> dict:
    """a user whose sides name tables of the plan: what a side names to take is taken into it first, the
    source before the target (a target may be a copy of the source)"""
    out = dict(user)
    for side in SIDE_LIST:
        if out.get(side) is None and side == 'target' and getattr(plan, 'TARGET_OPTIONAL', False):
            continue
        out[side] = side_take(plan, resolver, out.get(side) or {}, side, out)
    return out


# ---------- the tables as a page reads them

def table_by_side_of(resolver, user: dict) -> dict:
    """what each side of a user reads, as a page says it: { side: { id, version, param, logical, name,
    versionCount, isLatest, isMissing? } }"""
    out = {}
    for side in SIDE_LIST:
        if user.get(side) is None and side == 'target' and 'target' not in user:
            continue
        ref = user.get(side) or {}
        table = resolver.tables.get(str(ref.get('table') or ''))
        version = version_get(table, ref.get('version')) if table else None
        if not table or not version:
            expected = ((user.get('expect') or {}).get(side) or {}).get('table') or {}
            out[side] = {'id': ref.get('table'), 'version': ref.get('version'), 'param': (table or {}).get('param'), 'logical': expected.get('logical') or '', 'name': expected.get('name') or '', 'isMissing': True}
            continue
        definition = version['definition']
        out[side] = {'id': table['id'], 'version': version['number'], 'param': table['param'], 'logical': definition.get('logical') or '', 'name': definition.get('name') or '',
                     'versionCount': len(table['versionList']), 'isLatest': version['number'] == len(table['versionList'])}
    return out


def table_describe_list(plan, resolver, user_out: List[dict], table_state: Dict[str, dict]) -> List[dict]:
    """the tables of the plan as its page lists them: what each is, where it is assumed to be, where it
    came from, its versions, the users reading each version ({WHO}List), what it is against its database
    as read"""
    database_name = {one['id']: one.get('name') or one['id'] for one in plan.param_list}
    databases = DatabaseStore(plan.project)
    for param in plan.param_list:
        if param.get('type') == 'database' and param.get('database'):
            database_name[param['id']] = (databases.folder.find(str(param['database'])) or {}).get('name') or param['database']
    out = []
    for table in resolver.tables.table_list:
        latest = version_latest(table)
        reader_list = []
        for one in user_out:
            for side in SIDE_LIST:
                ref = one.get(side) or {}
                if ref.get('table') == table['id']:
                    reader_list.append({'id': one['id'], 'name': plan.user_label(one, resolver), 'side': side, 'version': ref.get('version'), 'isLeftOut': bool(one.get('isLeftOut'))})
        definition = latest['definition']
        out.append({'id': table['id'], 'param': table['param'], 'databaseName': database_name.get(table['param']) or table['param'], 'logical': definition.get('logical') or '',
                    'name': definition.get('name') or '', 'note': table.get('note') or '', 'from': table.get('from') or {}, 'columnCount': len(definition.get('columnList') or []),
                    'version': latest['number'], 'versionList': [{'number': one['number'], 'time': one.get('time'), 'note': one.get('note') or '', 'columnCount': len(one['definition'].get('columnList') or []),
                                                                 'logical': one['definition'].get('logical') or '', 'readerCount': sum(1 for each in reader_list if each['version'] == one['number'])}
                                                                for one in table['versionList']],
                    f'{plan.WHO}List': reader_list, 'isReferred': table['id'] in resolver.table_referred, 'state': table_state.get(table['id']) or {'state': 'unused', 'text': ''}})
    return out


def table_by_id_of(resolver) -> Dict[str, dict]:
    """every table of the plan with the definition of each version a user reads and of the latest:
    { id: { id, param, version (the latest), versionCount, definitionByVersion: { number: definition } } }"""
    out = {}
    for table in resolver.tables.table_list:
        wanted = set(resolver.table_used.get(table['id']) or {}) | {version_latest(table)['number']}
        out[table['id']] = {'id': table['id'], 'param': table['param'], 'version': version_latest(table)['number'], 'versionCount': len(table['versionList']),
                            'definitionByVersion': {str(one['number']): one['definition'] for one in table['versionList'] if one['number'] in wanted}}
    return out


def tables_offered(plan, param: str) -> dict:
    """What a form offers of a database parameter: its tables and option sets of concern, the plan's own
    there over its database as read; each table says whether it is the plan's (tableId, version), whether
    it is in the database as read (isRead), and whether a user reads it already (as its source, or as its
    target)"""
    resolver = plan.resolver()
    reading = resolver.reading(param)
    if not reading:
        raise invalid(f'the plan has no database parameter {param}, or nothing is known of its tables: scan the tables of its database, or make a table in the plan')
    used: Dict[str, set] = {'source': set(), 'target': set()}
    for user in plan.user_list():
        for side in SIDE_LIST:
            table = resolver.tables.get(str((user.get(side) or {}).get('table') or ''))
            if table and table['param'] == param:
                used[side].add(table['id'])
    external = resolver.external(param)
    read_set = {one['logical'] for one in ((external or {}).get('schema') or {}).get('tableList') or []}
    out_list = []
    for table in reading['schema']['tableList']:
        said_from = reading['tableFrom'].get(table['logical']) or {}
        table_id = said_from.get('tableId') or ''
        out_list.append({'logical': table['logical'], 'name': table.get('name') or table['logical'], 'isCustom': bool(table.get('isCustom')), 'isIntersect': bool(table.get('isIntersect')),
                         'columnCount': len(table.get('columnList') or []), 'timeRead': said_from.get('timeRead'), 'tableId': table_id or None, 'version': said_from.get('version'),
                         'isPlan': bool(table_id), 'isRead': table['logical'] in read_set, 'isSource': table_id in used['source'], 'isTarget': table_id in used['target']})
    return {'time': reading['meta'].get('time'), 'concern': reading.get('concern'), 'tableList': out_list,
            'choiceList': [{'name': choice['name'], 'displayName': choice.get('displayName') or '', 'isGlobal': bool(choice.get('isGlobal')), 'optionCount': len(choice.get('optionList') or []),
                            'isPlan': bool((reading['choiceFrom'].get(choice['name']) or {}).get('isPlan'))}
                           for choice in reading['schema']['choiceList']]}


def table_detail(plan, table: str, param: str = '', version: Any = None) -> dict:
    """A table of the plan (table: its id): what it is, its versions, the definition of one (version; not
    said: the latest), the users reading it, what it is against its database as read. With param and the
    logical name of a table: that table among the definitions of the parameter (the plan's first, then
    its database as read), of concern or not: the table a lookup refers to"""
    resolver = plan.resolver()
    found = resolver.tables.get(table)
    if not found:
        if not param:
            raise not_found(f'the plan has no table {table}')
        reading = resolver.reading(param)
        index = resolver.index(param)
        definition = index.table(table) if index else None
        if not definition:
            raise not_found(f'nothing defined of the parameter {param} is a table {table}')
        own = resolver.tables.find(param, table)
        return {'param': param, 'table': definition, 'isOfConcern': bool(reading and reading['index'].table(table)), 'tableId': (own or {}).get('id'), 'isPlan': bool(own)}
    chosen = version_get(found, version)
    if not chosen:
        raise not_found(f'the table {table_label(found)} has no version {version}')
    resolved = plan.resolve()
    described = next(one for one in table_describe_list(plan, resolved['resolver'], resolved['userList'], resolved['tableState']) if one['id'] == found['id'])
    external = resolved['resolver'].external(found['param'])
    read = SchemaIndex(external['schema']).table(chosen['definition'].get('logical') or '') if external else None
    difference = table_difference(chosen['definition'], read) if external is not None else {'state': 'unknown'}
    difference['text'] = difference_text(difference) if external is not None else ''
    choice_by = resolved['resolver'].choice_by(found['param'])
    return {**described, 'versionNumber': chosen['number'], 'isLatest': chosen['number'] == len(found['versionList']), 'definition': chosen['definition'],
            'difference': difference, 'readTime': ((external or {}).get('meta') or {}).get('time'),
            'choiceList': [choice_by[name] for name in choice_used_of(chosen['definition']) if name in choice_by], 'choiceMissingList': [name for name in choice_used_of(chosen['definition']) if name not in choice_by],
            'paramOptionList': [{'id': one['id'], 'name': one.get('name') or one['id']} for one in resolved['paramList'] if one.get('type') == 'database']}


# ---------- a table changed

def table_of_plan(plan, table_id: str) -> dict:
    """a table of the plan as its document holds it (changed in place)"""
    found = next((one for one in plan.data.get('tableList') or [] if one.get('id') == table_id), None)
    if not found:
        raise not_found(f'the plan has no table {table_id}')
    return found


def table_add(plan, param: str, from_said: Optional[dict] = None, logical: str = '', name: str = '', note: str = '') -> dict:
    """A table taken into the plan, assumed to be in a database parameter (param), copied once from
    wherever it was and following none of it:

        from: { param | database, table }   a table of a database as read (of the database of a
                                             parameter, or of one named)
        from: { table, version? }           another table of the plan (a version of it; the latest)
        from: { definition }                written whole (a table of a file)
        from: none                           a table written new: its logical name (logical), no column

    logical, name: the names of the new table (a copy: those of its original). Refused when the
    parameter holds a table of that logical name (a lookup finds a table by it). Answers the table"""
    resolver = plan.resolver()
    if (resolver.param_by_id.get(param) or {}).get('type') != 'database':
        raise invalid(f'a table of the plan is assumed to be in a database parameter of the plan, not {param or "nothing"}')
    said = from_said or {}
    if said.get('definition') is not None:
        table = table_put(plan, resolver, table_new(param, definition_check(said['definition']), {'kind': 'file', **({'file': str(said['file'])} if said.get('file') else {})}, note), logical, name)
    elif said.get('table') and resolver.tables.get(str(said['table'])):
        other = resolver.tables.get(str(said['table']))
        other_version = version_get(other, said.get('version'))
        if not other_version:
            raise not_found(f'the table {table_label(other)} has no version {said.get("version")}')
        table = table_put(plan, resolver, table_new(param, other_version['definition'], {'kind': 'table', 'table': other['id'], 'tableName': table_label(other, other_version),
                                                                                         'version': other_version['number']}, note), logical, name)
        choice_take(plan, resolver, param, choice_used_of(other_version['definition']), from_param=other['param'])
    elif said.get('table'):
        read, read_from = read_table(resolver, param_id=str(said.get('param') or ('' if said.get('database') else param)), database_id=str(said.get('database') or ''), logical=str(said['table']))
        table = table_put(plan, resolver, table_new(param, read, read_from, note), logical, name)
        choice_take(plan, resolver, param, choice_used_of(read), from_param=str(said.get('param') or ''), database_id=str(said.get('database') or ''))
    else:
        if not logical:
            raise invalid('a table written new is given its logical name')
        table = table_put(plan, resolver, table_new(param, definition_check({'logical': logical, 'name': name, 'columnList': []}), {'kind': 'new'}, note))
    plan.write(f'table {table_label(table)} taken into the plan')
    return table


def table_set(plan, table: str, patch: dict) -> None:
    """A table of the plan changed: where it is assumed to be (param: another database parameter, its
    users reading it there), its note, and what its latest version says of itself (its logical name,
    display name, entity set, id and name columns; the versions before are kept as they were). A user
    reading a version renamed says so (table-changed) until it is accepted"""
    resolver = plan.resolver()
    found = table_of_plan(plan, table)
    patch = patch or {}
    if patch.get('param') is not None and patch['param'] != found['param']:
        if (resolver.param_by_id.get(str(patch['param'])) or {}).get('type') != 'database':
            raise invalid(f'a table of the plan is assumed to be in a database parameter of the plan, not {patch["param"]}')
        logical = version_latest(found)['definition'].get('logical')
        if resolver.tables.find(str(patch['param']), logical):
            raise conflict(f'the plan has a table {logical} in {patch["param"]} already')
        found['param'] = str(patch['param'])
        choice_take(plan, resolver, found['param'], choice_used_of(version_latest(found)['definition']), from_param=resolver.tables.get(table)['param'])
    if patch.get('note') is not None:
        found['note'] = str(patch['note'])
    definition = version_latest(found)['definition']
    for key in TABLE_PATCH_KEY_LIST:
        if patch.get(key) is not None:
            value = str(patch[key]).strip()
            if key == 'logical':
                definition_check({**definition, 'logical': value, 'columnList': []})
                other = resolver.tables.find(found['param'], value)
                if other and other['id'] != table:
                    raise conflict(f'the plan has a table {value} in {found["param"]} already')
            if value:
                definition[key] = value
            else:
                definition.pop(key, None)
    plan.write(f'table {table_label(found)} changed')


def table_column_set(plan, table: str, data: dict, column: str = '') -> None:
    """A column of the latest version of a table of the plan written (column: its logical name before;
    none: a new column, last). The versions before are kept as they were; a user reading the latest holds
    what it expects of the column against it"""
    found = table_of_plan(plan, table)
    definition = version_latest(found)['definition']
    written = column_check(data)
    column_list = list(definition.get('columnList') or [])
    if any(one['logical'] == written['logical'] and one['logical'] != column for one in column_list):
        raise conflict(f'the table {definition.get("logical")} has a column {written["logical"]} already')
    if column:
        if not any(one['logical'] == column for one in column_list):
            raise not_found(f'the table {definition.get("logical")} has no column {column}')
        definition['columnList'] = [written if one['logical'] == column else one for one in column_list]
    else:
        definition['columnList'] = [*column_list, written]
    if written.get('choice'):
        choice_take(plan, plan.resolver(), found['param'], [written['choice']])
    plan.write(f'column {written["logical"]} of {definition.get("logical")}')


def table_column_remove(plan, table: str, column: str) -> None:
    """a column taken out of the latest version of a table of the plan; a user naming it says so
    (column-missing) until it is pointed elsewhere or what names it dropped"""
    found = table_of_plan(plan, table)
    definition = version_latest(found)['definition']
    if not any(one['logical'] == column for one in definition.get('columnList') or []):
        raise not_found(f'the table {definition.get("logical")} has no column {column}')
    definition['columnList'] = [one for one in definition.get('columnList') or [] if one['logical'] != column]
    plan.write(f'column {column} of {definition.get("logical")} removed')


def table_version_add(plan, table: str, note: str = '', is_read: bool = False, is_moved: bool = False) -> dict:
    """A new version of a table of the plan, the latest from then on, the one before kept as it was: the
    latest copied (to change it while the users read the one before), or (is_read) copied again from its
    database as read, once more following none of it. With is_moved, every user reading the table reads
    the new version: what it expects is held against it. Answers the version made"""
    resolver = plan.resolver()
    found = table_of_plan(plan, table)
    definition = None
    said_note = note
    if is_read:
        latest = version_latest(found)['definition']
        definition, read_from = read_table(resolver, param_id=found['param'], logical=str(latest.get('logical') or ''))
        said_note = note or 'copied again from its database as read'
        found['from'] = read_from
        choice_take(plan, resolver, found['param'], choice_used_of(definition))
    made = version_add(found, definition, said_note or 'a new version')
    if is_moved:
        resolver.tables_set(plan.table_list, plan.data.get('choiceList'))
        plan.users_move(resolver, table, table, made['number'])
    plan.write(f'version {made["number"]} of {table_label(found)}')
    return made


def table_use(plan, table: str, version: Any, id_list: Optional[List[str]] = None, side: str = '') -> List[str]:
    """the users reading a table of the plan (those listed; none listed: all, on the side said or on
    either) moved to one of its versions: what each expects is held against it, and what differs is said"""
    resolver = plan.resolver()
    found = resolver.tables.must(table)
    chosen = version_get(found, version)
    if not chosen:
        raise not_found(f'the table {table_label(found)} has no version {version}')
    changed = plan.users_move(resolver, table, table, chosen['number'], side, id_list)
    plan.write(f'{plan.WHO_WORD}s of {table_label(found)} on version {chosen["number"]}')
    return changed


def table_remove(plan, table: str) -> None:
    """a table taken out of the plan: refused while a user reads it"""
    found = table_of_plan(plan, table)
    used = [one.get('name') or one['id'] for one, _ in plan.users_on(table)]
    if used:
        raise conflict(f'the table {table_label(found)} is read by {", ".join(used[:6])}{" and more" if len(used) > 6 else ""}: point them at another table first')
    plan.data['tableList'] = [one for one in plan.data.get('tableList') or [] if one.get('id') != table]
    plan.write(f'table {table_label(found)} removed')


def choice_copy(plan, param: str, choice_list: List[str]) -> dict:
    """option sets copied into the plan from the database a parameter is bound to, as read: assumed to be
    in that parameter. Answers { made, missing }"""
    resolver = plan.resolver()
    if (resolver.param_by_id.get(param) or {}).get('type') != 'database':
        raise invalid(f'the plan has no database parameter {param}')
    made = choice_take(plan, resolver, param, list(choice_list or []))
    missing = [name for name in choice_list or [] if name not in made and name not in resolver.choice_by(param)]
    plan.write(f'option sets copied into {param}')
    return {'made': made, 'missing': missing}


# ---------- what is not found as expected, processed

def depend_rebind(plan, table: str, to: str = '', column: str = '', side: str = '', version: Any = None) -> List[str]:
    """What a user depends on pointed at another, wherever the plan names it:

        table, to            every user reading that table (by its id; on the side said, or on either)
                             reads the table `to` of the plan (version: one of its versions; not said, the
                             latest): what it expects of its columns is kept, and held against what it
                             reads now
        table, version       the same table, another of its versions (table_use)
        table, column, to    every user on that table naming that column (of the side said, or of either)
                             names the column `to` wherever it names it"""
    if side and side not in SIDE_LIST:
        raise invalid(f'a side is one of {SIDE_LIST}')
    found = plan.users_on(table, side)
    if not found:
        raise not_found(f'no {plan.WHO_WORD} of the plan reads the table {table}' + (f' as its {side}' if side else ''))
    resolver = plan.resolver()
    changed = []
    if column:
        if not to:
            raise invalid('pointed at which column? Say it as to')
        for user, sides in found:
            next_user = user
            for each in sides:
                if column in plan.user_names(next_user).get(each, {}):
                    next_user = plan.user_column_rename(next_user, each, column, to)
            if next_user is not user:
                plan.user_write(user['id'], next_user, resolver)
                changed.append(user['id'])
        if not changed:
            raise not_found(f'no {plan.WHO_WORD} of the plan names the column {column} of the table {table}')
        said = f'{column} pointed at {to}'
    else:
        target = resolver.tables.get(to or table)
        if not target:
            raise not_found(f'the plan has no table {to or table}')
        chosen = version_get(target, version)
        if not chosen:
            raise not_found(f'the table {table_label(target)} has no version {version}')
        changed = plan.users_move(resolver, table, target['id'], chosen['number'], side)
        said = f'pointed at {table_label(target, chosen)} v{chosen["number"]}'
    plan.write(f'the table {table} {said}')
    return changed


def depend_accept(plan, uid: str = '', table: str = '') -> List[str]:
    """what is found now taken as what is expected: of a user, of the users reading a table of the plan, or
    of every user of the plan; a column changed (its type, its option set) or a table of another name is
    no longer said"""
    resolver = plan.resolver()
    changed = []
    for one in plan.user_list():
        if uid and one['id'] != uid:
            continue
        if table and not any(str((one.get(side) or {}).get('table') or '') == table for side in SIDE_LIST):
            continue
        plan.user_write(one['id'], one, resolver, is_accepted=True)
        changed.append(one['id'])
    plan.write('what is found taken as expected')
    return changed


def depend_drop(plan, table: str, column: str, side: str = '') -> List[str]:
    """the parts naming a column of a table of the plan taken out of every user reading it (a column that
    is gone, whose parts were left out anyway); what cannot go without it is changed in its own form
    (user_column_drop refuses it)"""
    resolver = plan.resolver()
    changed = []
    for one, sides in plan.users_on(table, side):
        next_user = one
        for each in sides:
            next_user = plan.user_column_drop(next_user, each, column)
        if next_user is not one:
            plan.user_write(one['id'], next_user, resolver)
            changed.append(one['id'])
    plan.write(f'what names {column} of the table {table} dropped')
    return changed


def localize_database(plan, param: str, choice_list: Optional[List[str]] = None, is_scope_taken: bool = True,
                      scope_key_list: Tuple[str, ...] = ('tableScope', 'choiceScope')) -> dict:
    """What the plan still takes from a database parameter, copied into it, so it no longer depends on it;
    nothing of its users changes. Its tables are the plan's already (copied when a user was made of
    them): the option sets their columns use that the plan lacks are copied from its database as read,
    and (is_scope_taken) the scopes of that database it narrows its tables or option sets by are copied
    into the plan, the parameter naming the copies. A thing named that is not there to copy is said
    (notFoundList)"""
    said = next((one for one in plan.param_list if one['id'] == param), None)
    if not said:
        raise not_found(f'the plan has no parameter {param}')
    resolver = plan.resolver()
    wanted = list(choice_list) if choice_list is not None else sorted({name for table in resolver.tables.of_param(param) for one in table['versionList'] for name in choice_used_of(one['definition'])})
    out = {'tableList': [], 'choiceList': [], 'notFoundList': [], 'scopeList': []}
    if said.get('database') and DatabaseStore(plan.project).folder.find(str(said['database'])):
        out['choiceList'] = choice_take(plan, resolver, param, wanted)
    out['notFoundList'] = [{'kind': 'choice', 'name': name} for name in wanted if name not in resolver.choice_by(param)]
    if is_scope_taken and said.get('database'):
        from dmt.scope.scope_store import scope_import
        for key in scope_key_list:
            ref = said.get(key) or {}
            if ref.get('scope') and ref.get('holder') == said['database']:
                made = scope_import(plan.project, plan.id, said['database'], ref['scope'])
                said[key] = {**ref, 'holder': plan.id, 'scope': made['id']}
                out['scopeList'].append({'key': key, 'scope': made['id'], 'name': made.get('name')})
    plan.data['paramList'] = [said if one['id'] == param else one for one in plan.param_list]
    plan.write(f'what is taken from {param} localized')
    return out
