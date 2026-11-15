"""The apis of SQL to FetchXML (doc/s2f_impl.md#the-apis): the translation, the conversion of a
T-SQL batch into a C# program (tsql2csharp), and the queries a person keeps with their groups and versions."""
from __future__ import annotations

import base64
import os
from typing import Optional

from dmt.api.registry import api
from dmt.core.error import invalid
from dmt.sql2fetchxml.query_store import QueryStore, sql2fetchxml_graph
from dmt.sql2fetchxml.sql_translate import TableLookup, sql_translate
from dmt.sql2fetchxml.tsql2csharp import file_bytes, folder_zip, tsql2csharp
from dmt.sql2fetchxml.example import example_list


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


def _convert(ctx, sql: str, name: str, option: Optional[dict], database: Optional[str]) -> dict:
    return tsql2csharp(sql, name, option, DatabaseLookup(ctx.project, database) if database else None)


def _converted(ctx, sql: str, name: str, option: Optional[dict], database: Optional[str]) -> dict:
    out = _convert(ctx, sql, name, option, database)
    if not out['isConverted']:
        raise invalid('the T-SQL could not be converted: ' + '; '.join(one['text'] for one in out['problemList'] if one['level'] == 'error')[:600])
    return out


@api('sql2fetchxml/tsql2csharp/convert', 'T-SQL that ran on the SQL Server of the database (a statement, or a batch: variables, a text run by EXEC) as a C# program that reads Dataverse '
     'with FetchXML and computes the rest: the plan (reads and steps in the order they run), the files of the program, the problems of the conversion. '
     'name: what the program is called; option: sdk, isKeyedRead, isLinkMany, linkEntityMax, nameColumn; database: as for translate', is_project=False)
def api_tsql2csharp_convert(ctx, sql: str, name: str = '', option: Optional[dict] = None, database: Optional[str] = None):
    return _convert(ctx, sql, name, option, database)


@api('sql2fetchxml/tsql2csharp/export', 'the program of a conversion written as a folder {dir}/{Name}: dir is a folder there is; files of the same names are replaced, nothing else is touched',
     is_project=False)
def api_tsql2csharp_export(ctx, sql: str, dir: str, name: str = '', option: Optional[dict] = None, database: Optional[str] = None):
    out = _converted(ctx, sql, name, option, database)
    base = os.path.abspath(os.path.expanduser(dir))
    if not os.path.isdir(base):
        raise invalid(f'{dir} is not a folder there is')
    root = os.path.join(base, out['name'])
    for file in out['fileList']:
        path = os.path.join(root, *file['path'].split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(file_bytes(file))
    return {'dir': root, 'name': out['name'], 'fileCount': len(out['fileList'])}


@api('sql2fetchxml/tsql2csharp/zip', 'the program of a conversion as a zip of its folder, in base64', is_project=False)
def api_tsql2csharp_zip(ctx, sql: str, name: str = '', option: Optional[dict] = None, database: Optional[str] = None):
    out = _converted(ctx, sql, name, option, database)
    return {'fileName': f'{out["name"]}.zip', 'mimeType': 'application/zip', 'base64': base64.b64encode(folder_zip(out['name'], out['fileList'])).decode('ascii')}


@api('sql2fetchxml/example/list', 'the examples a text can be filled with: of one target (fetchxml, csharp) or of both; the first of a target is what a new query of it starts with',
     is_project=False)
def api_example_list(ctx, target: Optional[str] = None):
    return {'exampleList': example_list(target)}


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


@api('sql2fetchxml/query/create', 'a query kept: its text (without one, the first example of its target), and what is said of it (name: the next free one when '
     'none is given; description, metadata: any JSON object, group, database; target: what it is written as, fetchxml or csharp; csharpOption: the options of its conversion to a C# program)')
def api_query_create(ctx, sql: Optional[str] = None, name: str = '', description: str = '', metadata: Optional[dict] = None, group: Optional[str] = None, database: Optional[str] = None,
                     target: str = 'fetchxml', csharpOption: Optional[dict] = None):
    return QueryStore(ctx.project).query_create(sql, name, description, metadata, group, database, target, csharpOption)


@api('sql2fetchxml/query/update', 'a query changed: sql (a new version when it differs from the head, with note), name, description, metadata, group, database, target, csharpOption; only what is given')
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


@api('sql2fetchxml/group/create', 'a group of the queries written as target (fetchxml, csharp): a name (the next free one when none is given), a description')
def api_group_create(ctx, name: str = '', description: str = '', target: str = 'fetchxml'):
    return QueryStore(ctx.project).group_create(name, description, target)


@api('sql2fetchxml/tree/move', 'a query or a group (key: query:{id}, group:{id}) put at a place of the tree of its conversion: parent (group:{id}, of a query; none: among the groups), '
     'right before another (before) or right after one (after), the last there with neither. Only its rank and, of a query, its group change')
def api_tree_move(ctx, key: str, parent: Optional[str] = None, before: Optional[str] = None, after: Optional[str] = None):
    return QueryStore(ctx.project).tree_move(key, parent, before, after)


@api('sql2fetchxml/group/update', 'a group changed: name, description')
def api_group_update(ctx, id: str, **patch):
    return QueryStore(ctx.project).group_update(id, patch)


@api('sql2fetchxml/group/remove', 'a group removed: its queries stay, in no group')
def api_group_remove(ctx, id: str):
    QueryStore(ctx.project).group_remove(id)
    return {'id': id}
