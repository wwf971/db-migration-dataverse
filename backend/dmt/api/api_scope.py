"""The apis of the scopes (doc/dmt_core_scope.md), of the suggestions (doc/dmt_impl_suggest.md) and
of the migration order of tables (doc/dmt_core_database.md#the-migration-order-of-tables).

A scope is named by its holder (the id of the database or of the plan (of a check, of a migration) it is kept under) and its
id. A suggestion is given the tables it works on as **a set of tables**:

    { plan, param }                        the tables and option sets of concern of a database parameter
                                           of a check plan
    { database, tableScope?, choiceScope? }   what was read of a database (its active reading), narrowed
                                           by scopes ({ holder?, scope, groupList? }; holder: the database
                                           unless said; groupList: the groups of the scope alone)
"""
from __future__ import annotations

from typing import Any, List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid, not_found
from dmt.scope import scope_store
from dmt.schema.snapshot_format import SchemaIndex
from dmt.schema.mig_table_order import TableOrderStore
from dmt.suggest import MATCH_SCORE_MIN, PAIR_SCORE_MIN, SUGGEST_LIST, column_match, column_rank, table_pair, table_rank


# ---------- scopes

@api('scope/list', 'the scopes of a holder (a database, a plan of a check or of a migration), each with what it matches of the database they are held against (database: one of the holder, by its id or its parameter; else its first)')
def api_scope_list(ctx, holder: str, database: str = ''):
    return scope_store.scope_list(ctx.project, holder, database)


@api('scope/get', 'one scope: every item with what it finds in the database it is held against (matched, ambiguous, missing), and what uses it')
def api_scope_get(ctx, holder: str, id: str, database: str = ''):
    return scope_store.scope_get(ctx.project, holder, id, database)


@api('scope/candidate/list', 'the names a scope of a holder may take: the tables (type table) or the option sets (type choice) of the database it is held against')
def api_scope_candidate_list(ctx, holder: str, type: str, database: str = ''):
    return scope_store.scope_candidate_list(ctx.project, holder, type, database)


@api('scope/create', 'a scope made at once under a holder: type table or choice, empty or with items [{ logical?, name? }]; without a name it is given one')
def api_scope_create(ctx, holder: str, type: str, name: str = '', itemList: Optional[List[Any]] = None, description: str = ''):
    return {'scope': scope_store.scope_create(ctx.project, holder, type, name, itemList, description)}


@api('scope/update', 'a scope changed: its name, its description, its items (replaced whole)')
def api_scope_update(ctx, holder: str, id: str, name: Optional[str] = None, description: Optional[str] = None, itemList: Optional[List[Any]] = None):
    return {'scope': scope_store.scope_update(ctx.project, holder, id, {'name': name, 'description': description, 'itemList': itemList})}


@api('scope/item/add', 'items added to a scope: [{ logical?, name? }], or texts taken as logical names; one it holds already is kept once. groupList: the groups of the scope (ids or names) they are put into')
def api_scope_item_add(ctx, holder: str, id: str, itemList: List[Any], groupList: Optional[List[str]] = None):
    return {'scope': scope_store.scope_item_add(ctx.project, holder, id, itemList, groupList)}


@api('scope/item/remove', 'items taken out of a scope, named as it keeps them')
def api_scope_item_remove(ctx, holder: str, id: str, itemList: List[Any]):
    return {'scope': scope_store.scope_item_remove(ctx.project, holder, id, itemList)}


@api('scope/move', 'a scope put in another place among the scopes of its holder of its type (tables, or option sets): right before one (before), right after one (after), or last; '
     'its rank changes (and, the first time, those of the scopes it passes), in place: no version of it')
def api_scope_move(ctx, holder: str, id: str, before: str = '', after: str = ''):
    return scope_store.scope_move(ctx.project, holder, id, before, after)


@api('scope/item/move', 'an item of a scope put in another place of its order: right before another (before), right after one (after), or last with neither; '
     'its rank changes, nothing else. The order is the scope\'s, one for all its groups')
def api_scope_item_move(ctx, holder: str, id: str, item: Any, before: Any = None, after: Any = None):
    return {'scope': scope_store.scope_item_move(ctx.project, holder, id, item, before, after)}


@api('scope/missing/remove', 'the items of a scope that find nothing in the database it is held against, taken out')
def api_scope_missing_remove(ctx, holder: str, id: str, database: str = ''):
    return {'scope': scope_store.scope_missing_remove(ctx.project, holder, id, database)}


@api('scope/duplicate', 'a copy of a scope under the same holder')
def api_scope_duplicate(ctx, holder: str, id: str, name: str = ''):
    return {'scope': scope_store.scope_duplicate(ctx.project, holder, id, name)}


@api('scope/import', 'a scope copied into this holder, saying where it came from: of another holder (source: { holder, scope }: a database\'s into a plan given it, a plan\'s into a database), or of a pack holding scopes (source: { path } | { content (base64), name }, and entry: the scope of several it holds; whatever held it where it was written)')
def api_scope_import(ctx, holder: str, source: dict, name: str = ''):
    source = source or {}
    if source.get('path') or source.get('content') is not None:
        return {'scope': scope_store.scope_import_file(ctx.project, holder, source.get('path'), source.get('content'), source.get('name'), name, str(source.get('entry') or ''))['scope']}
    return {'scope': scope_store.scope_import(ctx.project, holder, str(source.get('holder') or ''), str(source.get('scope') or ''), name)}


@api('scope/holder/list', 'every resource that may hold a scope (a database, a plan of a check or of a migration), of the tool named: where a scope file is imported into')
def api_scope_holder_list(ctx, tool: str = ''):
    return {'holderList': scope_store.holder_list(ctx.project, tool)}


@api('scope/import/candidate/list', 'the scopes a holder may import: those of the databases of a plan, those of the plans given a database')
def api_scope_import_candidate_list(ctx, holder: str):
    return scope_store.scope_import_candidate_list(ctx.project, holder)


@api('scope/derive', 'an option set scope derived from a table scope of the same holder (groupList: of those groups of it alone): the option sets the columns of its tables use (kind: both, local, global), as the database was read; into: an existing scope derived again')
def api_scope_derive(ctx, holder: str, id: str, kind: str = '', database: str = '', name: str = '', into: str = '', groupList: Optional[List[str]] = None):
    return {'scope': scope_store.scope_derive(ctx.project, holder, id, kind, database, name, into, groupList)}


# ---------- the groups of a scope

@api('scope/group/create', 'a group made at once in a scope: a subset of its items with a name (given one when none is said), empty or holding the items given')
def api_scope_group_create(ctx, holder: str, id: str, name: str = '', description: str = '', itemList: Optional[List[Any]] = None):
    return {'scope': scope_store.scope_group_create(ctx.project, holder, id, name, description, itemList)}


@api('scope/group/update', 'a group of a scope renamed or described (group: its id or its name): what names it keeps naming it')
def api_scope_group_update(ctx, holder: str, id: str, group: str, name: Optional[str] = None, description: Optional[str] = None):
    return {'scope': scope_store.scope_group_update(ctx.project, holder, id, group, {'name': name, 'description': description})}


@api('scope/group/item/set', 'items put into a group of a scope (isIn, the default; added to the scope when it lacks them) or taken out of it (they stay in the scope and in their other groups)')
def api_scope_group_item_set(ctx, holder: str, id: str, group: str, itemList: List[Any], isIn: bool = True):
    return {'scope': scope_store.scope_group_item_set(ctx.project, holder, id, group, itemList, isIn)}


@api('scope/group/remove', 'a group of a scope removed: its items stay in the scope; a group something names (the tables of concern of a plan) is not removed')
def api_scope_group_remove(ctx, holder: str, id: str, group: str):
    return {'scope': scope_store.scope_group_remove(ctx.project, holder, id, group)}


@api('scope/ref/resolve', 'a scope named as a text resolved: scope, scope:group, scope:{group1,group2}, scope:all (names or ids): the reference as it is kept, and what it selects of the database it is held against')
def api_scope_ref_resolve(ctx, holder: str, text: str, database: str = ''):
    return scope_store.scope_ref_resolve(ctx.project, holder, text, database)


@api('scope/select', 'what a scope named by its reference ({ holder, scope, groupList? }) selects of the database it is held against (database: one of the holder, by its id or its parameter; else its first): the logical names it finds, how many of its items find nothing, its text; what a view narrows its drawing by')
def api_scope_select(ctx, ref: dict, database: str = ''):
    return scope_store.scope_ref_select(ctx.project, ref, database)


@api('scope/remove', 'a scope removed; one a plan (of a check, of a migration) takes its tables or option sets of concern from is not')
def api_scope_remove(ctx, holder: str, id: str):
    return scope_store.scope_remove(ctx.project, holder, id)


# ---------- suggestions

def _table_set(project, said: Any) -> dict:
    """a set of tables as a suggestion is given it: { schema, index, concern, problemList }"""
    if not isinstance(said, dict):
        raise invalid('a set of tables is { plan, param } or { database, tableScope?, choiceScope? }')
    if said.get('plan'):
        # a plan of a check or of a migration: its parameter's tables of concern (the plan's own over its database as read)
        record = project.workspace.record(str(said['plan'])) or {}
        if record.get('kind') == 'mig-plan':
            from dmt.mig.mig_plan import MigPlan as Plan
        else:
            from dmt.check.check_plan import CheckPlan as Plan
        found = Plan(project, str(said['plan'])).resolver().reading(str(said.get('param') or ''))
        if not found:
            raise invalid(f'the plan has no database parameter {said.get("param")}, or nothing was read of its database')
        return found
    if not said.get('database'):
        raise invalid('a set of tables names a plan (of a check, of a migration) and its parameter, or a database')
    from dmt.schema.database_object import DatabaseObject
    from dmt.scope.scope_set import reading_scoped, scope_ref_check
    known = DatabaseObject(project, str(said['database']))
    ref_by = {}
    for scope_type, key in (('table', 'tableScope'), ('choice', 'choiceScope')):
        ref = scope_ref_check(said.get(key), scope_type)
        if ref and ref.get('scope'):
            ref = {**ref, 'holder': ref.get('holder') or known.id}
        ref_by[key] = ref
    found = reading_scoped(project, known.reading_active(), ref_by['tableScope'], ref_by['choiceScope'])
    error = next((one for one in found['problemList'] if one['level'] == 'error'), None)
    if error:
        raise invalid(error['message'])
    found['index'] = SchemaIndex(found['schema'])
    return found


def _table_of(table_set: dict, logical: str, side: str) -> dict:
    table = table_set['index'].table(str(logical or ''))
    if not table:
        raise not_found(f'the {side} has no table {logical} among its tables of concern')
    return table


@api('suggest/list', 'the suggestions the tool can make, each with what it tells from and what a caller may say (its options and their defaults)')
def api_suggest_list(ctx):
    from dmt.check.check_plan import column_exclude_list
    return {'suggestList': SUGGEST_LIST, 'columnExcludeList': column_exclude_list(ctx.project), 'columnExcludeDefault': list(SUGGEST_LIST[1]['optionList'][0]['default'])}


@api('suggest/table/match', 'given a source table, the tables of a target it most likely corresponds to, the likeliest first: source, target: sets of tables ({ plan, param } or { database, … }); table: the source table')
def api_suggest_table_match(ctx, source: dict, table: str, target: dict, limit: int = 8):
    source_set, target_set = _table_set(ctx.project, source), _table_set(ctx.project, target)
    return {'table': table, 'candidateList': table_rank(_table_of(source_set, table, 'source'), target_set['schema']['tableList'], limit=limit)}


@api('suggest/table/pair', 'a target table for every source table of a set (tableList: those alone), one to one: [{ source, target | null, score, reasonList, candidateList }]')
def api_suggest_table_pair(ctx, source: dict, target: dict, tableList: Optional[List[str]] = None, scoreMin: Optional[float] = None):
    source_set, target_set = _table_set(ctx.project, source), _table_set(ctx.project, target)
    wanted = set(tableList) if tableList is not None else None
    source_list = [one for one in source_set['schema']['tableList'] if wanted is None or one['logical'] in wanted]
    return {'pairList': table_pair(source_list, target_set['schema']['tableList'], score_min=PAIR_SCORE_MIN if scoreMin is None else float(scoreMin)),
            'sourceCount': len(source_list), 'targetCount': len(target_set['schema']['tableList'])}


@api('suggest/column/match', 'the columns of a pair of tables matched one to one: { pairList, excludeList, unmatchedSourceList, unmatchedTargetList }; excludeList: the columns left out (logical or display names; not said: the config check.columnMatchExcludeList)')
def api_suggest_column_match(ctx, source: dict, sourceTable: str, target: dict, targetTable: str, excludeList: Optional[List[str]] = None, scoreMin: Optional[float] = None):
    from dmt.check.check_plan import column_exclude_list
    source_set, target_set = _table_set(ctx.project, source), _table_set(ctx.project, target)
    exclude = column_exclude_list(ctx.project, excludeList)
    found = column_match(_table_of(source_set, sourceTable, 'source'), _table_of(target_set, targetTable, 'target'), exclude, MATCH_SCORE_MIN if scoreMin is None else float(scoreMin))
    return {**found, 'excludeSaid': exclude}


@api('suggest/column/rank', 'given a column of a source table, the columns of a target table it most likely corresponds to, the likeliest first; takenList: target columns held against another column already')
def api_suggest_column_rank(ctx, source: dict, sourceTable: str, column: str, target: dict, targetTable: str, limit: int = 12, takenList: Optional[List[str]] = None):
    source_set, target_set = _table_set(ctx.project, source), _table_set(ctx.project, target)
    source_table = _table_of(source_set, sourceTable, 'source')
    found = next((one for one in source_table.get('columnList') or [] if one['logical'] == column), None)
    if not found:
        raise not_found(f'{sourceTable} has no column {column}')
    return {'column': column, 'candidateList': column_rank(found, _table_of(target_set, targetTable, 'target'), limit=limit, taken=takenList)}


# ---------- the migration order of tables

@api('database/order/list', 'the migration orders computed for a database, the latest first: each with what it was computed from and its counts')
def api_database_order_list(ctx, id: str):
    from dmt.schema.database_object import DatabaseObject
    store = TableOrderStore(ctx.project, id)
    # what an order may be computed from: the active reading, or a canvas holding tables (a scan result)
    canvas_list = [{'id': one['id'], 'name': one['name'], 'origin': one.get('origin'), 'action': one.get('action'), 'time': one.get('time'), 'tableCount': one.get('tableCount')}
                   for one in DatabaseObject(ctx.project, id).canvas_summary_list() if one.get('tableCount')]
    return {'orderList': store.list(), 'canvasList': canvas_list}


@api('database/order/run', 'a migration order of tables computed and kept: from a scan result (canvas, at its head or a version) or the active reading, of every table or of those of a table scope ({ holder?, scope, groupList? })')
def api_database_order_run(ctx, id: str, canvas: str = '', version: str = '', scope: Optional[dict] = None, name: str = ''):
    one = TableOrderStore(ctx.project, id).run(canvas, version, scope, name)
    return {'order': TableOrderStore.summary_of({**one, 'count': one['result']['count'], 'isOrdered': one['result']['isOrdered']})}


@api('database/order/get', 'one migration order: what it was computed from, its tables in order, its groups (cycles with the lookups deferred), its levels, the lookups between its tables')
def api_database_order_get(ctx, id: str, order: str):
    store = TableOrderStore(ctx.project, id)
    return {'order': store.get(order), 'database': {'id': store.id, 'name': store.known.database.get('name') or store.id, 'isExample': store.known.is_example}}


@api('database/order/remove', 'a migration order removed')
def api_database_order_remove(ctx, id: str, order: str):
    TableOrderStore(ctx.project, id).remove(order)
    return {'removed': order}
