"""The apis of SQL to FetchXML (doc/s2f_impl.md#the-apis): the translation, and the
queries a person keeps with their groups and versions."""
from __future__ import annotations

from typing import Optional

from dmt.api.registry import api
from dmt.sql2fetchxml.query_store import QueryStore, sql2fetchxml_graph
from dmt.sql2fetchxml.sql_translate import TableLookup, sql_translate


class DatabaseLookup(TableLookup):
    """what was read of a database of the project, for the translation: the primary key of a table
    from the list of its names, its columns from the canvases that read it. Nothing is read from the
    database itself"""

    def __init__(self, project, database_id: str):
        from dmt.schema.database_object import KIND_TABLE_LIST, DatabaseObject
        known = DatabaseObject(project, database_id)
        self.label = f'the database {known.database.get("name") or database_id}'
        self._name_by_logical = {one['logical']: one for one in (known.name_list_get(KIND_TABLE_LIST) or {}).get('itemList') or []}
        self._table_by_logical = {one['logical']: one for one in (known.schema_known().get('schema') or {}).get('tableList') or []}

    @property
    def is_known(self) -> bool:
        return bool(self._name_by_logical)

    def table(self, logical: str) -> Optional[dict]:
        name, table = self._name_by_logical.get(logical), self._table_by_logical.get(logical)
        if not name and not table:
            return None
        column_list = (table or {}).get('columnList')
        return {'primaryId': (table or {}).get('primaryId') or (name or {}).get('primaryId') or '',
                'columnSet': {one['logical'] for one in column_list} if column_list else None}


@api('sql2fetchxml/translate', 'a SELECT statement as the FetchXML query asking for the same rows, with the problems of the translation; database: a database of the project whose names, as read last, are looked up',
     is_project=False)
def api_sql2fetchxml_translate(ctx, sql: str, database: Optional[str] = None):
    lookup = DatabaseLookup(ctx.project, database) if database else None
    return sql_translate(sql, lookup)


@api('sql2fetchxml/graph', 'the queries kept and their groups as a graph of their own root (/sql2fetchxml), in the form of project/graph')
def api_sql2fetchxml_graph(ctx):
    return sql2fetchxml_graph(ctx.project)


@api('sql2fetchxml/query/list', 'the queries kept, and their groups')
def api_query_list(ctx):
    store = QueryStore(ctx.project)
    return {'queryList': store.query_list(), 'groupList': store.group_list()}


@api('sql2fetchxml/query/get', 'a query with its text and its versions; version: the text of that version instead of the head')
def api_query_get(ctx, id: str, version: Optional[str] = None):
    return QueryStore(ctx.project).query_get(id, version)


@api('sql2fetchxml/query/create', 'a query kept: its text, and what is said of it (name, description, metadata: any JSON object, group, database)')
def api_query_create(ctx, sql: str, name: str = '', description: str = '', metadata: Optional[dict] = None, group: Optional[str] = None, database: Optional[str] = None):
    return QueryStore(ctx.project).query_create(sql, name, description, metadata, group, database)


@api('sql2fetchxml/query/update', 'a query changed: sql (a new version when it differs from the head, with note), name, description, metadata, group, database; only what is given')
def api_query_update(ctx, id: str, **patch):
    return QueryStore(ctx.project).query_update(id, patch)


@api('sql2fetchxml/query/remove', 'a query removed')
def api_query_remove(ctx, id: str):
    QueryStore(ctx.project).query_remove(id)
    return {'id': id}


@api('sql2fetchxml/query/version/list', 'the versions of the text of a query, the latest first, the head marked')
def api_query_version_list(ctx, id: str):
    return {'id': id, 'versionList': QueryStore(ctx.project).version_list(id)}


@api('sql2fetchxml/query/head/set', 'the head of a query moved to one of its versions: its text from now on')
def api_query_head_set(ctx, id: str, version: str):
    return QueryStore(ctx.project).head_set(id, version)


@api('sql2fetchxml/query/version/remove', 'a version of a query removed for good: never its head, never its only one')
def api_query_version_remove(ctx, id: str, version: str):
    return QueryStore(ctx.project).version_remove(id, version)


@api('sql2fetchxml/group/create', 'a group of queries: a name, a description')
def api_group_create(ctx, name: str = '', description: str = ''):
    return QueryStore(ctx.project).group_create(name, description)


@api('sql2fetchxml/group/update', 'a group changed: name, description')
def api_group_update(ctx, id: str, **patch):
    return QueryStore(ctx.project).group_update(id, patch)


@api('sql2fetchxml/group/remove', 'a group removed: its queries stay, in no group')
def api_group_remove(ctx, id: str):
    QueryStore(ctx.project).group_remove(id)
    return {'id': id}
