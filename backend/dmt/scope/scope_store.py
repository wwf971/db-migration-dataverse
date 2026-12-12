"""The scopes of a resource (doc/dmt_core_scope.md): a scope is a set of tables, or a set of option
sets, kept under the resource that holds it. Items of the workspace object, in the data folder of
their holder:

    {holder}.scope.{id}   scope   { format, type: table | choice, name, description, itemList,
                                    groupList?, from?, derive?, timeCreated, rank? }

    holder    a resource that may hold scopes (HOLDER_BY_KIND): a database, a check plan
    itemList  [{ logical?, name?, groupList?, rank? }]: what the scope names, by logical name, display
              name, or both (scope_match.py), in the order of the scope (rank: one order for the whole
              scope, given on demand to items kept before they had one); held against a reading, each
              finds what it names, or is said missing
    groupList [{ id, name, description? }]: its groups, subsets of its items with a name
              (scope_group.py); an item says the groups it is in, so it leaves them when it goes
    from      { holder, scope }: the scope of another holder it was imported from (a key of this
              workspace: isolation_check holds it); { file, holderName?, holderKind? }: a scope file it
              was imported from, and what held it where the file was written, by name alone (a key
              there names nothing here). A copy either way: it follows nothing afterwards
    derive    { scope, kind, database }: for a scope of option sets, the table scope of its holder
              it was derived from and which option sets were taken (suggest_choice.py), so it is
              derived again when the tables change
    rank      where it stands among the scopes of its holder of its type, as a person put them in order
              (scope_move, dmt/core/resource_order.py); none until it is first moved, written in place

A scope is also a file of its own (doc/dmt_core_scope.md#a-scope-as-a-file): exported as every resource is
(file/export of its key), imported into a holder a person chooses (scope_import_pack, the held import of
the kind scope: FILE_KIND of dmt/file/file_kind.py).

A scope says what is of concern, never what there is: whoever uses one holds it against a reading
(scope_set.py). ScopeStore is the scopes of one holder; the functions under it are the calls of the
apis (dmt/api/api_scope.py).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from dmt.core.error import DmtError, conflict, invalid, not_found
from dmt.core.resource import folder_describe
from dmt.core.resource_order import order_move, order_sorted
from dmt.scope.scope_group import (GROUP_MAX, group_count_by, group_find, group_id_list_resolve, group_list_of, group_name_check, scope_item_list_of, scope_ref_text,
                                   scope_ref_text_parse)
from dmt.scope.scope_match import (SCOPE_TYPE_LIST, EntryIndex, entry_of, item_check, item_key, item_list_check, item_list_ranked, item_of_entry, scope_match,
                                   scope_type_check)
from dmt.suggest import choice_kind_check, choice_list_of_tables
from dmt.util.ids import id_new, name_default, time_now
from dmt.util.rank import rank_between

KIND_SCOPE = 'scope'
SCOPE_FORMAT = 'dmt.scope/1'
TYPE_LABEL = {'table': 'Table scope', 'choice': 'Option set scope'}
TYPE_WORD = {'table': 'tables', 'choice': 'option sets'}

# the kinds of resource that may hold scopes: where one stands in the path system, and the databases
# its scopes are held against (database_list(project, holder id) -> [{ id, name, param? }])
HOLDER_BY_KIND: Dict[str, dict] = {}


def holder_register(kind: str, path_of: Callable[[str], str], database_list: Callable, label: str) -> None:
    """a kind of resource that may hold scopes (a database, a check plan, a migration plan); another one is
    one more call"""
    HOLDER_BY_KIND[kind] = {'kind': kind, 'pathOf': path_of, 'databaseList': database_list, 'label': label}


def _database_holder_list(project, holder_id: str) -> List[dict]:
    from dmt.core.resource import DatabaseStore
    one = DatabaseStore(project).get(holder_id)
    return [{'id': one['id'], 'name': one.get('name') or one['id']}]


def _plan_holder_list(project, holder_id: str, document_of) -> List[dict]:
    """the databases of a plan (of a check, of a migration): those its database parameters stand for"""
    from dmt.core.resource import DatabaseStore
    data = document_of(project, holder_id)
    databases = DatabaseStore(project)
    out = []
    for param in data.get('paramList') or []:
        if param.get('type') != 'database':
            continue
        found = databases.folder.find(str(param.get('database') or ''))
        if found:
            out.append({'id': found['id'], 'name': found.get('name') or found['id'], 'param': param['id']})
    return out


def _check_plan_holder_list(project, holder_id: str) -> List[dict]:
    from dmt.check.check_plan import plan_document_of
    return _plan_holder_list(project, holder_id, plan_document_of)


def _mig_plan_holder_list(project, holder_id: str) -> List[dict]:
    from dmt.mig.mig_plan import plan_document_of
    return _plan_holder_list(project, holder_id, plan_document_of)


holder_register('database', lambda rid: f'/database/{rid}', _database_holder_list, 'database')
holder_register('check-plan', lambda rid: f'/check/plan/{rid}', _check_plan_holder_list, 'migration check plan')
holder_register('mig-plan', lambda rid: f'/mig-plan/{rid}', _mig_plan_holder_list, 'migration plan')


def _plan_record_list(project):
    """every plan of the workspace, of a check and of a migration: (kind, record, its document now)"""
    from dmt.check.check_plan import plan_document_of as check_document_of
    from dmt.mig.mig_plan import plan_document_of as mig_document_of
    for kind, document_of in (('check-plan', check_document_of), ('mig-plan', mig_document_of)):
        for record in project.workspace.records(kind):
            yield kind, record, document_of(project, record['key'])


def key_scope(holder_id: str, scope_id: str) -> str:
    return f'{holder_id}.scope.{scope_id}'


def holder_of(project, holder_id: str) -> dict:
    """a resource holding scopes: { kind, id, name, path, partition }; refused when it is none"""
    record = project.workspace.record(str(holder_id or ''))
    declared = HOLDER_BY_KIND.get((record or {}).get('kind') or '')
    if not record or not declared:
        raise not_found(f'nothing holding scopes at {holder_id}: a scope is held by one of {sorted(HOLDER_BY_KIND)}')
    data = project.workspace.data(record['key']) or {}
    return {'kind': declared['kind'], 'id': record['key'], 'name': data.get('name') or record.get('name') or record['key'], 'path': declared['pathOf'](record['key']),
            'partition': record.get('partition') or 'real', 'label': declared['label']}


def scope_path(holder: dict, scope_id: str) -> str:
    return f'{holder["path"]}/scope/{scope_id}'


# ---------- what a scope is held against

def entry_list_of_database(project, database_id: str, scope_type: str) -> List[dict]:
    """The names a scope of a database is held against, each with what is known of it:

        tables        every table of the name list (scan-table-list) and every table read with its
                      columns (the active reading): { logical, name, isRead, isCustom, isIntersect, columnCount? }
        option sets   every option set read (the active reading: the list of the option-set scan and
                      those of the tables read): { logical, name, isGlobal, optionCount }
    """
    from dmt.schema.database_object import KIND_TABLE_LIST, DatabaseObject
    known = DatabaseObject(project, database_id)
    reading = known.reading_active()
    if scope_type_check(scope_type) == 'choice':
        return [{**entry_of('choice', choice), 'isGlobal': bool(choice.get('isGlobal')), 'optionCount': len(choice.get('optionList') or [])} for choice in reading['schema']['choiceList']]
    out: Dict[str, dict] = {}
    for one in (known.name_list_get(KIND_TABLE_LIST) or {}).get('itemList') or []:
        out[one['logical']] = {'logical': one['logical'], 'name': one.get('name') or '', 'isRead': False, 'isCustom': bool(one.get('isCustom')), 'isIntersect': bool(one.get('isIntersect'))}
    for table in reading['schema']['tableList']:
        out[table['logical']] = {**out.get(table['logical'], {}), 'logical': table['logical'], 'name': table.get('name') or (out.get(table['logical']) or {}).get('name') or '', 'isRead': True,
                                 'isCustom': bool(table.get('isCustom')), 'isIntersect': bool(table.get('isIntersect')), 'columnCount': len(table.get('columnList') or [])}
    return sorted(out.values(), key=lambda one: one['logical'])


# ---------- the scopes of one holder

class ScopeStore:
    def __init__(self, project, holder_id: str):
        self.project = project
        self.workspace = project.workspace
        self.holder = holder_of(project, holder_id)

    def id_list(self) -> List[str]:
        prefix = f'{self.holder["id"]}.scope.'
        return [one['key'][len(prefix):] for one in self.workspace.records(KIND_SCOPE) if one['key'].startswith(prefix)]

    def find(self, scope_id: str) -> Optional[dict]:
        """a scope, its items in its order with their ranks (given on demand to those kept without)"""
        data = self.workspace.data(key_scope(self.holder['id'], str(scope_id or '')))
        if not isinstance(data, dict):
            return None
        return {'id': scope_id, **data, 'itemList': item_list_ranked(data.get('itemList') or [])}

    def get(self, scope_id: str, scope_type: Optional[str] = None) -> dict:
        found = self.find(scope_id)
        if not found:
            raise not_found(f'{self.holder["name"]} has no scope {scope_id}')
        if scope_type and found.get('type') != scope_type:
            raise invalid(f'{found.get("name") or scope_id} is a scope of {TYPE_WORD.get(found.get("type"), found.get("type"))}, not of {TYPE_WORD[scope_type]}')
        return found

    def list(self, scope_type: Optional[str] = None) -> List[dict]:
        """the scopes by type (those of tables, then those of option sets), of a type in the order a person
        gave them (scope_move): by rank, those never moved after them in the order they were made"""
        out = [self.find(scope_id) for scope_id in self.id_list()]
        out = [one for one in out if one and (not scope_type or one.get('type') == scope_type)]
        out = sorted(out, key=lambda one: (SCOPE_TYPE_LIST.index(one.get('type')) if one.get('type') in SCOPE_TYPE_LIST else 9, one.get('timeCreated') or '', one['id']))
        # a type is a folder of its own: its scopes are put in order among themselves
        return order_sorted(out, folder_of=lambda one: str(one.get('type') or ''))

    def describe(self, scope: dict, index: Optional[EntryIndex] = None, is_detailed: bool = False) -> dict:
        """a scope as a list shows it; with an index of the names it is held against, what it matches
        there (counts, and with is_detailed every item with what it found)"""
        item_list = scope.get('itemList') or []
        count_by = group_count_by(scope)
        out = {'id': scope['id'], 'holder': self.holder['id'], 'holderKind': self.holder['kind'], 'path': scope_path(self.holder, scope['id']), 'type': scope.get('type'),
               'name': scope.get('name') or scope['id'], 'description': scope.get('description') or '', 'itemCount': len(item_list), 'timeCreated': scope.get('timeCreated'),
               'rank': scope.get('rank') or '',
               # its groups, each with how many items it holds, and how many items are in none
               'groupList': [{**one, 'itemCount': count_by.get(one['id'], 0)} for one in group_list_of(scope)],
               'ungroupedCount': sum(1 for item in item_list if not item.get('groupList')),
               **folder_describe(self.holder['partition']), **({'from': scope['from']} if scope.get('from') else {}), **({'derive': scope['derive']} if scope.get('derive') else {})}
        if index is not None:
            found = scope_match(item_list, [], index)
            out.update({key: found[key] for key in ('matchedCount', 'missingCount', 'ambiguousCount', 'warningList', 'isEmpty')})
            out['matchCount'] = len(found['logicalList'])
            if is_detailed:
                out['itemList'] = found['itemList']
                out['logicalList'] = found['logicalList']
        elif is_detailed:
            out['itemList'] = [dict(item) for item in item_list]
        return out

    def write(self, scope_id: str, data: dict, note: str = 'changed', mode: str = 'version') -> None:
        body = {key: value for key, value in data.items() if key != 'id' and value is not None}
        # an item is only in groups its scope has: a group gone, or one of another scope, is dropped
        known = {one['id'] for one in group_list_of(body)}
        body['itemList'] = item_list_ranked(({**{key: value for key, value in item.items() if key != 'groupList'},
                                              **({'groupList': kept} if kept else {})}) for item in body.get('itemList') or []
                                            for kept in [[one for one in item.get('groupList') or [] if one in known]])
        if not body.get('groupList'):
            body.pop('groupList', None)
        self.workspace.put(KIND_SCOPE, key_scope(self.holder['id'], scope_id), body, partition=self.holder['partition'], name=body.get('name') or scope_id,
                           path_list=[scope_path(self.holder, scope_id)], note=note, mode=mode)

    def name_default(self, scope_type: str) -> str:
        return name_default(TYPE_LABEL[scope_type], [one.get('name') for one in self.list()])


# ---------- the calls of the apis

def _database_of(project, store: ScopeStore, database: str = '') -> Optional[dict]:
    """the database the scopes of a holder are held against: the one asked for among those the holder
    has (a parameter id or a database id), else its first; None when it has none"""
    offered = HOLDER_BY_KIND[store.holder['kind']]['databaseList'](project, store.holder['id'])
    if database:
        found = next((one for one in offered if database in (one['id'], one.get('param'))), None)
        if not found:
            raise invalid(f'{store.holder["name"]} has no database {database}: {", ".join(one.get("param") or one["id"] for one in offered) or "none"}')
        return found
    return offered[0] if offered else None


def scope_list(project, holder_id: str, database: str = '') -> dict:
    """the scopes of a holder, each with what it matches of the database they are held against:
    { holder, databaseList, database, scopeList }"""
    store = ScopeStore(project, holder_id)
    offered = HOLDER_BY_KIND[store.holder['kind']]['databaseList'](project, store.holder['id'])
    against = _database_of(project, store, database)
    index_by: Dict[str, EntryIndex] = {}
    out = []
    for scope in store.list():
        scope_type = scope.get('type')
        if against and scope_type in SCOPE_TYPE_LIST and scope_type not in index_by:
            index_by[scope_type] = EntryIndex(entry_list_of_database(project, against['id'], scope_type))
        out.append(store.describe(scope, index_by.get(scope_type)))
    return {'holder': store.holder, 'databaseList': offered, 'database': against, 'scopeList': out}


def scope_get(project, holder_id: str, scope_id: str, database: str = '') -> dict:
    """one scope with every item and what it finds in the database it is held against, and what uses it"""
    store = ScopeStore(project, holder_id)
    scope = store.get(scope_id)
    against = _database_of(project, store, database)
    entry_list = entry_list_of_database(project, against['id'], scope['type']) if against else []
    described = store.describe(scope, EntryIndex(entry_list) if against else None, is_detailed=True)
    # what the items found, by logical name: the names and what is known of each, for the page of the scope
    found = set(described.get('logicalList') or [])
    if scope.get('from') and not scope['from'].get('file'):
        # where it was imported from, while that is still there (a file is said as it is: it is no resource here)
        try:
            other = ScopeStore(project, scope['from'].get('holder') or '')
            source = other.find(scope['from'].get('scope') or '')
            described['fromInfo'] = {'holderPath': other.holder['path'], 'holderName': other.holder['name'], 'path': scope_path(other.holder, source['id']) if source else ''}
        except DmtError:
            described['fromInfo'] = None
    return {'holder': store.holder, 'databaseList': HOLDER_BY_KIND[store.holder['kind']]['databaseList'](project, store.holder['id']), 'database': against,
            'scope': described, 'entryCount': len(entry_list), 'entryByLogical': {entry['logical']: entry for entry in entry_list if entry['logical'] in found},
            'scopeList': [{'id': one['id'], 'name': one.get('name') or one['id'], 'type': one.get('type')} for one in store.list()],
            'useList': scope_use_list(project, store, scope_id)}


def scope_candidate_list(project, holder_id: str, scope_type: str, database: str = '') -> dict:
    """the names a scope of this holder may take: those of the database it is held against"""
    store = ScopeStore(project, holder_id)
    against = _database_of(project, store, database)
    if not against:
        return {'database': None, 'entryList': []}
    return {'database': against, 'entryList': entry_list_of_database(project, against['id'], scope_type_check(scope_type))}


def scope_create(project, holder_id: str, scope_type: str, name: str = '', item_list: Optional[List[Any]] = None, description: str = '', extra: Optional[dict] = None) -> dict:
    """a scope made at once: empty, or with the items given; its name its own when none is said"""
    store = ScopeStore(project, holder_id)
    scope_type = scope_type_check(scope_type)
    scope_id = id_new()
    name = (name or '').strip() or store.name_default(scope_type)
    data = {'format': SCOPE_FORMAT, 'type': scope_type, 'name': name, 'description': description or '', 'itemList': item_list_check(item_list), 'timeCreated': time_now(), **(extra or {})}
    store.write(scope_id, data, 'made')
    return store.describe(store.get(scope_id), is_detailed=True)


def scope_update(project, holder_id: str, scope_id: str, patch: dict) -> dict:
    """its name, its description, its items (replaced whole, in the order given)"""
    store = ScopeStore(project, holder_id)
    scope = dict(store.get(scope_id))
    for key in ('name', 'description'):
        if patch.get(key) is not None:
            scope[key] = str(patch[key])
    if not str(scope.get('name') or '').strip():
        raise invalid('a scope has a name')
    if patch.get('itemList') is not None:
        # the order is the one given: ranks said with the items would sort them back
        scope['itemList'] = [{key: value for key, value in one.items() if key != 'rank'} for one in item_list_check(patch['itemList'])]
    store.write(scope_id, scope)
    return store.describe(store.get(scope_id), is_detailed=True)


def scope_item_add(project, holder_id: str, scope_id: str, item_list: List[Any], group_list: Any = None) -> dict:
    """items added to a scope: one it holds already is kept once. group_list: the groups of the scope
    (ids or names) every item given is put into, those it holds already too"""
    store = ScopeStore(project, holder_id)
    scope = dict(store.get(scope_id))
    before = len(scope.get('itemList') or [])
    group_id_list = group_id_list_resolve(scope, group_list)
    added = [{**one, 'groupList': [*((one.get('groupList') or []) if isinstance(one, dict) else []), *group_id_list]} if group_id_list else one
             for one in ([{'logical': one} if isinstance(one, str) else one for one in item_list or []])]
    scope['itemList'] = item_list_check([*(scope.get('itemList') or []), *added])
    store.write(scope_id, scope, 'items added')
    return {**store.describe(store.get(scope_id), is_detailed=True), 'addedCount': len(scope['itemList']) - before}


def scope_item_remove(project, holder_id: str, scope_id: str, item_list: List[Any]) -> dict:
    """items taken out of a scope: named as the scope keeps them, or by the logical name they match"""
    store = ScopeStore(project, holder_id)
    scope = dict(store.get(scope_id))
    gone = {item_key(one) for one in item_list_check(item_list)}
    kept = [item for item in scope.get('itemList') or [] if item_key(item) not in gone]
    removed = len(scope.get('itemList') or []) - len(kept)
    scope['itemList'] = kept
    store.write(scope_id, scope, 'items removed')
    return {**store.describe(store.get(scope_id), is_detailed=True), 'removedCount': removed}


def scope_item_move(project, holder_id: str, scope_id: str, item: Any, before: Any = None, after: Any = None) -> dict:
    """an item put in another place of the scope's order: right before one (before), right after one
    (after), or last. Its rank changes, nothing else: the order is the scope's, whichever group is shown"""
    store = ScopeStore(project, holder_id)
    scope = dict(store.get(scope_id))
    item_list = scope.get('itemList') or []
    key_list = [item_key(one) for one in item_list]

    def index_of(said, what):
        key = item_key(item_check(said))
        if key not in key_list:
            raise not_found(f'the scope {scope.get("name") or scope_id} has no item {said.get("logical") or said.get("name") if isinstance(said, dict) else said} ({what})')
        return key_list.index(key)

    if before is not None and after is not None:
        raise invalid('an item is moved before one item, or after one, not both')
    moved = item_list[index_of(item, 'to move')]
    others = [one for one in item_list if one is not moved]
    near = before if before is not None else after
    if near is not None:
        index = index_of(near, 'to move it beside')
        if item_list[index] is moved:
            raise invalid('an item is moved beside another item, not beside itself')
        at = others.index(item_list[index]) + (1 if after is not None else 0)
    else:
        at = len(others)
    rank = rank_between(others[at - 1]['rank'] if at > 0 else '', others[at]['rank'] if at < len(others) else '')
    scope['itemList'] = [*others[:at], {**moved, 'rank': rank}, *others[at:]]
    store.write(scope_id, scope, 'item moved')
    return {**store.describe(store.get(scope_id), is_detailed=True), 'moved': {'item': item_key(moved), 'rank': rank, 'index': at}}


def scope_move(project, holder_id: str, scope_id: str, before: str = '', after: str = '') -> dict:
    """a scope put right before one (before), right after one (after), or last, among the scopes of its
    holder of its type (a scope of tables among those of tables): its rank changes (and, the first time,
    those of the scopes it passes), in place: no version of it. -> { id, rank, rankById }"""
    store = ScopeStore(project, holder_id)
    scope_list_ = store.list()
    by_id = {one['id']: one for one in scope_list_}
    for said in (scope_id, before, after):
        if said and said not in by_id:
            raise not_found(f'{store.holder["name"]} has no scope {said}')
    beside = by_id.get(before or after)
    if beside and beside.get('type') != by_id[scope_id].get('type'):
        raise invalid(f'{beside.get("name") or beside["id"]} is a scope of {TYPE_WORD.get(beside.get("type"), beside.get("type"))} and {by_id[scope_id].get("name") or scope_id} '
                      f'one of {TYPE_WORD.get(by_id[scope_id].get("type"), by_id[scope_id].get("type"))}: a scope is put in order among the scopes of its own type')
    written = order_move(scope_list_, scope_id, before, after, 'scope', folder_of=lambda one: str(one.get('type') or ''))
    for one, rank in written.items():
        store.write(one, {**by_id[one], 'rank': rank}, 'put in order', mode='in-place')
    return {'id': scope_id, 'rank': (store.find(scope_id) or {}).get('rank') or '', 'rankById': written}


def scope_missing_remove(project, holder_id: str, scope_id: str, database: str = '') -> dict:
    """the items that find nothing in the database the scope is held against, taken out"""
    store = ScopeStore(project, holder_id)
    scope = store.get(scope_id)
    against = _database_of(project, store, database)
    if not against:
        raise invalid(f'{store.holder["name"]} has no database to hold the scope against')
    found = scope_match(scope.get('itemList') or [], entry_list_of_database(project, against['id'], scope['type']))
    return scope_item_remove(project, holder_id, scope_id, found['missingList']) if found['missingList'] else {**store.describe(scope, is_detailed=True), 'removedCount': 0}


def scope_duplicate(project, holder_id: str, scope_id: str, name: str = '') -> dict:
    store = ScopeStore(project, holder_id)
    scope = store.get(scope_id)
    return scope_create(project, holder_id, scope['type'], (name or '').strip() or f'{scope.get("name") or scope_id} (copy)', scope.get('itemList') or [], scope.get('description') or '',
                        extra={'groupList': group_list_of(scope)})


def scope_import(project, holder_id: str, from_holder: str, from_scope: str, name: str = '') -> dict:
    """a scope of another holder copied into this one (a database's into a check plan given that
    database, a plan's into a database): its items as they are, and where it came from. A copy: what
    becomes of the scope it was taken from changes nothing of it"""
    source_store = ScopeStore(project, from_holder)
    source = source_store.get(from_scope)
    if source_store.holder['id'] == str(holder_id):
        raise invalid('a scope is imported from another holder: duplicate it to copy it where it is')
    return scope_create(project, holder_id, source['type'], (name or '').strip() or source.get('name') or from_scope, source.get('itemList') or [], source.get('description') or '',
                        extra={'groupList': group_list_of(source), 'from': {'holder': source_store.holder['id'], 'scope': from_scope, 'time': time_now()}})


def scope_import_pack(project, holder_id: str, pack: dict, file_name: str = '', name: str = '') -> dict:
    """A scope read from a file (a pack of kind scope) copied into a holder a person chose (a database,
    a plan of a check or of a migration), whatever held it where the file was written: its items in
    their order, its groups, its description, and where it came from (the file, and what held it
    there). A copy: the file, or what held it, changes nothing of it afterwards. What it was derived
    from (a table scope of its holder there) is not carried: it is a scope of its own here"""
    if pack.get('kind') != KIND_SCOPE:
        raise invalid(f'{file_name or "the file"} holds a {pack.get("kind") or "thing"}, not a scope')
    main = pack['itemList'][0].get('data')
    if not isinstance(main, dict):
        raise invalid(f'{file_name or "the file"}: its scope is {{ type, name, itemList, groupList? }}')
    scope_type = scope_type_check(main.get('type'))
    group_list: List[dict] = []
    for one in group_list_of(main):
        group_list.append({'id': str(one['id']), 'name': group_name_check(one.get('name'), {'groupList': group_list}), **({'description': str(one['description'])} if one.get('description') else {})})
    held = pack.get('heldBy') or {}
    origin = {'file': file_name or pack.get('name') or 'a file', 'holderName': held.get('name'), 'holderKind': held.get('kind'), 'time': time_now()}
    made = scope_create(project, holder_id, scope_type, (name or '').strip() or str(main.get('name') or pack.get('name') or ''), main.get('itemList') or [], str(main.get('description') or ''),
                        extra={'groupList': group_list, 'from': {key: value for key, value in origin.items() if value}})
    store = ScopeStore(project, holder_id)
    return {'key': key_scope(store.holder['id'], made['id']), 'kind': KIND_SCOPE, 'name': made['name'], 'path': made['path'], 'folder': store.holder['partition'],
            'holder': store.holder['id'], 'scope': made}


def scope_import_file(project, holder_id: str, path: Optional[str] = None, content: Optional[str] = None, file_name: Optional[str] = None, name: str = '',
                      entry: str = '') -> dict:
    """a scope of a pack (by its path, or its bytes as base64: a browser has no path) imported into a holder: the
    one it holds, or of several the entry named (resource:scope:{key}); a scope file of a version before packs
    is read as a pack of one"""
    from dmt.api.api_pack import _bytes_of
    from dmt.check_input.input_pack import pack_read
    data, said_name, _real = _bytes_of(path, content, file_name)
    read = pack_read(data, said_name)
    scope_list = [one for one in read['carriedList'] if one['type'] == 'resource' and one['kind'] == KIND_SCOPE]
    if entry:
        scope_list = [one for one in scope_list if one['id'] == entry]
    if not scope_list:
        raise invalid(f'{said_name or "the file"} holds no scope' + (f' {entry}' if entry else ''))
    if len(scope_list) > 1:
        raise invalid(f'{said_name or "the file"} holds {len(scope_list)} scopes: name the one taken in (entry), or import the pack (Import…)')
    return scope_import_pack(project, holder_id, scope_list[0]['pack'], said_name, name)


def holder_list(project, tool: str = '') -> List[dict]:
    """every resource that may hold a scope (a scope file is imported into one), of the tool named (its
    kinds taken by it: FILE_KIND): { kind, id, name, path, label, partition, isExample, isExternal }"""
    from dmt.file.file_kind import tool_takes
    out = []
    for kind in HOLDER_BY_KIND:
        if tool and not tool_takes(kind, tool):
            continue
        for record in project.workspace.records(kind):
            if '.' in record['key']:
                continue
            try:
                one = holder_of(project, record['key'])
            except DmtError:
                continue
            out.append({**one, **folder_describe(one['partition'])})
    return sorted(out, key=lambda one: (list(HOLDER_BY_KIND).index(one['kind']), one['name'].lower()))


def scope_import_candidate_list(project, holder_id: str) -> dict:
    """the scopes a holder may import: those of the other holders of its data folder it has to do with
    (a plan: of the databases of its parameters; a database: of the plans given it)"""
    store = ScopeStore(project, holder_id)
    related: List[str] = []
    if store.holder['kind'] == 'database':
        for kind, record, data in _plan_record_list(project):
            if any(param.get('type') == 'database' and param.get('database') == store.holder['id'] for param in data.get('paramList') or []):
                related.append(record['key'])
    else:
        related = [one['id'] for one in HOLDER_BY_KIND[store.holder['kind']]['databaseList'](project, store.holder['id'])]
    out = []
    for other in dict.fromkeys(related):
        other_store = ScopeStore(project, other)
        for scope in other_store.list():
            out.append({**other_store.describe(scope), 'holderName': other_store.holder['name'], 'holderPath': other_store.holder['path']})
    return {'scopeList': out}


def scope_derive(project, holder_id: str, scope_id: str, kind: str = '', database: str = '', name: str = '', into: str = '', group_list: Any = None) -> dict:
    """An option set scope derived from a table scope of the same holder: the option sets the columns
    of its tables use, as the database it is held against was read (kind: local, global, both). A new
    scope, or with `into` the items of an existing one made anew; it remembers what it was derived
    from (derive: { scope, kind, database }), so it is derived again when the tables change"""
    from dmt.schema.database_object import DatabaseObject
    store = ScopeStore(project, holder_id)
    table_scope = store.get(scope_id, 'table')
    kind = choice_kind_check(kind)
    # of the whole table scope, or of the groups of it named
    group_id_list = group_id_list_resolve(table_scope, group_list)
    against = _database_of(project, store, database)
    if not against:
        raise invalid(f'{store.holder["name"]} has no database to read the option sets of its tables from')
    reading = DatabaseObject(project, against['id']).reading_active()
    schema = reading['schema']
    found = scope_match(scope_item_list_of(table_scope, group_id_list), [entry_of('table', table) for table in schema['tableList']])
    if found['isEmpty']:
        raise invalid(f'none of the tables of {table_scope.get("name") or scope_id} was read with its columns in {against["name"]}: scan its tables first')
    wanted = set(found['logicalList'])
    derived = choice_list_of_tables([table for table in schema['tableList'] if table['logical'] in wanted], {choice['name']: choice for choice in schema['choiceList']}, kind)
    item_list = [item_of_entry(entry_of('choice', choice)) for choice in derived['choiceList']]
    derive = {'scope': scope_id, 'kind': kind, 'database': against['id'], 'time': time_now(), **({'groupList': group_id_list} if group_id_list else {})}
    if into:
        scope = dict(store.get(into, 'choice'))
        scope.update({'itemList': item_list_check(item_list), 'derive': derive})
        store.write(into, scope, 'derived again')
        out = store.describe(store.get(into), is_detailed=True)
    else:
        label = {'both': 'option sets', 'local': 'local option sets', 'global': 'global option sets'}[kind]
        name_by = {one['id']: one.get('name') or one['id'] for one in group_list_of(table_scope)}
        said = scope_ref_text(table_scope.get('name') or scope_id, [name_by[one] for one in group_id_list])
        out = scope_create(project, holder_id, 'choice', (name or '').strip() or f'{said}: {label}', item_list, extra={'derive': derive})
    return {**out, 'tableCount': len(wanted), 'tableMissingCount': found['missingCount'], 'unknownList': derived['unknownList']}


def scope_use_list(project, store: ScopeStore, scope_id: str) -> List[dict]:
    """what names a scope: [{ kind, path, name, how }]: the parameters of plans (of a check, of a migration)
    it gives their tables or option sets of concern, the option set scopes derived from it"""
    out = []
    holder = store.holder
    for kind, record, data in _plan_record_list(project):
        for param in data.get('paramList') or []:
            for key, word in (('tableScope', 'tables of concern'), ('choiceScope', 'option sets of concern')):
                said = param.get(key) or {}
                if said.get('scope') != scope_id:
                    continue
                if said.get('holder') == holder['id']:
                    out.append({'kind': kind, 'path': HOLDER_BY_KIND[kind]['pathOf'](record['key']), 'name': data.get('name') or record['key'], 'how': f'{word} of {param.get("id")}',
                                'groupList': list(said.get('groupList') or [])})
    for other in store.list('choice'):
        if (other.get('derive') or {}).get('scope') == scope_id:
            out.append({'kind': 'scope', 'path': scope_path(holder, other['id']), 'name': other.get('name') or other['id'], 'how': 'derived from it',
                        'groupList': list((other.get('derive') or {}).get('groupList') or [])})
    return out


# ---------- the groups of a scope (doc/dmt_core_scope.md#groups)

def scope_group_create(project, holder_id: str, scope_id: str, name: str = '', description: str = '', item_list: Optional[List[Any]] = None) -> dict:
    """a group made at once in a scope: empty, or holding the items given (added to the scope when it
    lacks them); without a name it is given one (Group 2)"""
    store = ScopeStore(project, holder_id)
    scope = dict(store.get(scope_id))
    group_list = group_list_of(scope)
    if len(group_list) >= GROUP_MAX:
        raise invalid(f'a scope holds {GROUP_MAX} groups at most')
    name = group_name_check((name or '').strip() or name_default('Group', [one.get('name') for one in group_list]), scope)
    group = {'id': id_new(), 'name': name, **({'description': str(description)} if description else {})}
    scope['groupList'] = [*group_list, group]
    if item_list:
        scope['itemList'] = item_list_check([*(scope.get('itemList') or []), *[{**item_list_check([one])[0], 'groupList': [group['id']]} for one in item_list]])
    store.write(scope_id, scope, f'group {name}')
    return {**store.describe(store.get(scope_id), is_detailed=True), 'group': group}


def scope_group_update(project, holder_id: str, scope_id: str, group: str, patch: dict) -> dict:
    """a group renamed or described: what names it keeps naming it (by its id)"""
    store = ScopeStore(project, holder_id)
    scope = dict(store.get(scope_id))
    found = group_find(scope, group)
    if not found:
        raise not_found(f'{scope.get("name") or scope_id} has no group {group}')
    if patch.get('name') is not None:
        found['name'] = group_name_check(patch['name'], scope, found['id'])
    if patch.get('description') is not None:
        found['description'] = str(patch['description'])
    scope['groupList'] = [found if one['id'] == found['id'] else one for one in group_list_of(scope)]
    store.write(scope_id, scope, f'group {found["name"]}')
    return {**store.describe(store.get(scope_id), is_detailed=True), 'group': found}


def scope_group_item_set(project, holder_id: str, scope_id: str, group: str, item_list: List[Any], is_in: bool = True) -> dict:
    """items put into a group of a scope, or taken out of it. An item put into a group that the scope
    lacks is added to the scope; one taken out of a group stays in the scope, and in its other groups"""
    store = ScopeStore(project, holder_id)
    scope = dict(store.get(scope_id))
    found = group_find(scope, group)
    if not found:
        raise not_found(f'{scope.get("name") or scope_id} has no group {group}')
    wanted = item_list_check(item_list)
    if is_in:
        scope['itemList'] = item_list_check([*(scope.get('itemList') or []), *[{**one, 'groupList': [found['id']]} for one in wanted]])
        changed = len(wanted)
    else:
        gone = {item_key(one) for one in wanted}
        changed = 0
        kept = []
        for item in scope.get('itemList') or []:
            if item_key(item) in gone and found['id'] in (item.get('groupList') or []):
                changed += 1
                item = {**item, 'groupList': [one for one in item['groupList'] if one != found['id']]}
            kept.append(item)
        scope['itemList'] = kept
    store.write(scope_id, scope, f'group {found["name"]}: items {"added" if is_in else "taken out"}')
    return {**store.describe(store.get(scope_id), is_detailed=True), 'group': found, 'changedCount': changed}


def scope_group_remove(project, holder_id: str, scope_id: str, group: str) -> dict:
    """a group removed: its items stay in the scope, and in their other groups. One something names
    (the tables of concern of a check plan) is not removed"""
    store = ScopeStore(project, holder_id)
    scope = dict(store.get(scope_id))
    found = group_find(scope, group)
    if not found:
        raise not_found(f'{scope.get("name") or scope_id} has no group {group}')
    used = [one for one in scope_use_list(project, store, scope_id) if found['id'] in (one.get('groupList') or [])]
    if used:
        said = ', '.join('{} ({})'.format(one['name'], one['how']) for one in used[:4])
        raise conflict(f'the group {found["name"]} is named by {said}: choose another there first')
    scope['groupList'] = [one for one in group_list_of(scope) if one['id'] != found['id']]
    store.write(scope_id, scope, f'group {found["name"]} removed')
    return {**store.describe(store.get(scope_id), is_detailed=True), 'removed': found['id']}


def scope_ref_resolve(project, holder_id: str, text: str, database: str = '') -> dict:
    """A scope named as a text, resolved (doc/dmt_core_scope.md#groups): scope, scope:group,
    scope:{group1,group2}, scope:all, the scope and its groups by their names or their ids. Answers
    the reference as it is kept ({ holder, scope, groupList? }), its text with the names, and what it
    selects of the database it is held against"""
    store = ScopeStore(project, holder_id)
    scope_word, group_word = scope_ref_text_parse(text)
    scope = store.find(scope_word) or next((one for one in store.list() if (one.get('name') or '').strip().lower() == scope_word.lower()), None)
    if not scope:
        raise not_found(f'{store.holder["name"]} has no scope {scope_word}')
    group_id_list = group_id_list_resolve(scope, group_word)
    item_list = scope_item_list_of(scope, group_id_list)
    name_by = {one['id']: one.get('name') or one['id'] for one in group_list_of(scope)}
    out = {'ref': {'holder': store.holder['id'], 'scope': scope['id'], **({'groupList': group_id_list} if group_id_list else {})},
           'text': scope_ref_text(scope.get('name') or scope['id'], [name_by[one] for one in group_id_list]), 'type': scope.get('type'), 'itemCount': len(item_list)}
    against = _database_of(project, store, database)
    if against:
        found = scope_match(item_list, entry_list_of_database(project, against['id'], scope['type']))
        out.update({'database': against, 'logicalList': found['logicalList'], 'missingCount': found['missingCount'], 'warningList': found['warningList']})
    return out


def scope_ref_select(project, ref: dict, database: str = '') -> dict:
    """What a scope named by its reference ({ holder, scope, groupList? }, as a view keeps it) selects of
    the database it is held against (doc/dmt_core_scope.md#narrowing-a-view): the logical names it
    finds, how many of its items find nothing, its text with the names. A view narrowing what it draws
    by a scope asks this, and keeps nothing of the answer"""
    if not isinstance(ref, dict) or not ref.get('holder') or not ref.get('scope'):
        raise invalid('a scope is named { holder, scope, groupList? }')
    store = ScopeStore(project, str(ref['holder']))
    scope = store.get(str(ref['scope']))
    group_id_list = group_id_list_resolve(scope, [str(one) for one in ref.get('groupList') or []] or None)
    item_list = scope_item_list_of(scope, group_id_list)
    name_by = {one['id']: one.get('name') or one['id'] for one in group_list_of(scope)}
    out = {'ref': {'holder': store.holder['id'], 'scope': scope['id'], **({'groupList': group_id_list} if group_id_list else {})},
           'text': scope_ref_text(scope.get('name') or scope['id'], [name_by[one] for one in group_id_list]), 'type': scope.get('type'), 'itemCount': len(item_list),
           'logicalList': [], 'missingCount': 0, 'warningList': []}
    against = _database_of(project, store, database)
    if against:
        found = scope_match(item_list, entry_list_of_database(project, against['id'], scope['type']))
        out.update({'database': against, 'logicalList': found['logicalList'], 'missingCount': found['missingCount'], 'warningList': found['warningList']})
    return out


def scope_remove(project, holder_id: str, scope_id: str) -> dict:
    """a scope removed; one a plan takes its tables or option sets of concern from is not"""
    store = ScopeStore(project, holder_id)
    scope = store.get(scope_id)
    used = [one for one in scope_use_list(project, store, scope_id) if one['kind'] in ('check-plan', 'mig-plan')]
    if used:
        said = ', '.join('{} its {}'.format(one['name'], one['how']) for one in used[:4])
        raise conflict(f'{scope.get("name") or scope_id} gives {said}: choose another scope there first')
    project.workspace.remove(key_scope(store.holder['id'], scope_id))
    return {'removed': scope_id, 'holder': store.holder['id']}


def scope_remove_of_holder(project, holder_id: str) -> List[str]:
    """the scopes of a holder that goes: removed with it"""
    return project.workspace.remove_prefix(f'{holder_id}.scope.')


def _held_import_register() -> None:
    from dmt.file.file_kind import held_import_register
    held_import_register(KIND_SCOPE, scope_import_pack)


_held_import_register()
