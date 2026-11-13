"""The SQL queries a person keeps (doc/s2f_impl_query.md): the data items of
one frontend object of the doc page of the project, of the type db-migration.sql2fetchxml
(react-doc-package/db-migration-tool/type.yaml), written by the tool itself in the files of the
asset layer as the object of a database is (dmt/schema/frontend_object_write.py).

    a query    one data item of the kind sql-query, key query.{id}: its text is the SQL, and every
               saved change of the text is a version of the item, as the asset layer keeps versions
    the entry  what is said of a query as a whole, which has no versions: its name, description,
               metadata (any JSON object), its group, the database its names are looked up in; and
               the groups, each a name and a description

    {project}/dmt-project.yaml   sql2fetchxml: { object: frontend:{id} }   made by the first query kept

A query is in one group or in none. A group holds no files: it is a line of the entry that queries name.
"""
from __future__ import annotations

import json
import os
from typing import List, Optional

from dmt.core.error import invalid, not_found
from dmt.core.project import Project
from dmt.schema.frontend_object import FrontendObject
from dmt.schema.frontend_object_write import ObjectWriter, object_create, partition_ensure
from dmt.util.fileio import text_read, yaml_read
from dmt.util.ids import id_new, name_default, time_now

TYPE_SQL2FETCHXML = 'db-migration.sql2fetchxml'
PARTITION = 'main'
KIND_QUERY = 'sql-query'
PROJECT_KEY = 'sql2fetchxml'
ROOT_PATH = '/sql2fetchxml'
OBJECT_NAME = 'SQL queries'


def _query_key(query_id: str) -> str:
    return f'query.{query_id}'


def metadata_check(metadata) -> dict:
    """the metadata of a query: any JSON object"""
    if metadata is None:
        return {}
    if not isinstance(metadata, dict) or any(not isinstance(key, str) or not key.strip() for key in metadata):
        raise invalid('the metadata of a query is a JSON object: names with their values')
    try:
        json.dumps(metadata)
    except (TypeError, ValueError):
        raise invalid('the metadata of a query is a JSON object: a value that JSON cannot write is in it')
    return metadata


class QueryStore:
    def __init__(self, project: Project):
        self.project = project
        self._obj: Optional[FrontendObject] = None
        self._is_obj_read = False

    # ---------- the object
    @property
    def obj(self) -> Optional[FrontendObject]:
        """the frontend object, or None while no query was kept"""
        if not self._is_obj_read:
            self._is_obj_read = True
            ref = (self.project.data.get(PROJECT_KEY) or {}).get('object')
            if ref:
                try:
                    self._obj = FrontendObject(self.project.doc_dir, ref)
                except Exception:
                    self._obj = None
        return self._obj

    def writer(self) -> ObjectWriter:
        """the writes of the object, which is made by its first one"""
        if not self.obj:
            created = object_create(self.project.doc_dir, TYPE_SQL2FETCHXML, OBJECT_NAME, 'The SQL queries kept by the SQL to FetchXML tool, each with the versions of its text')
            partition_ensure(created, PARTITION)
            self.project.update({PROJECT_KEY: {'object': created.ref}})
            self._obj = created
        return ObjectWriter(self.project.doc_dir, self._obj.id)

    def _reload(self) -> None:
        self._obj = FrontendObject(self.project.doc_dir, self._obj.id)

    @property
    def metadata(self) -> dict:
        return dict((self.obj.entry.get('metadata') or {}) if self.obj else {})

    def _query_by_id(self) -> dict:
        return dict(self.metadata.get('queryById') or {})

    def _group_by_id(self) -> dict:
        return dict(self.metadata.get('groupById') or {})

    def _entry_write(self, writer: ObjectWriter, query_by_id: Optional[dict] = None, group_by_id: Optional[dict] = None) -> None:
        patch = {}
        if query_by_id is not None:
            patch['queryById'] = query_by_id
        if group_by_id is not None:
            patch['groupById'] = group_by_id
        writer.entry_set(metadata=patch)
        self._reload()

    # ---------- queries
    def query_list(self) -> List[dict]:
        return [self._query_view(query_id, info) for query_id, info in self._query_by_id().items()]

    @staticmethod
    def _query_view(query_id: str, info: dict) -> dict:
        return {'id': query_id, 'name': info.get('name') or query_id, 'description': info.get('description') or '', 'metadata': info.get('metadata') or {},
                'group': info.get('group') or None, 'database': info.get('database') or None, 'timeCreated': info.get('timeCreated'), 'time': info.get('time'),
                'versionCount': info.get('versionCount') or 1, 'path': f'{ROOT_PATH}/query/{query_id}'}

    def _query_info(self, query_id: str) -> dict:
        info = self._query_by_id().get(query_id)
        if not info:
            raise not_found(f'no query {query_id}')
        return info

    def _item_dir(self, query_id: str) -> str:
        record = self.obj.record_of(_query_key(query_id)) if self.obj else None
        folder = self.obj.item_dir_of(record['itemId']) if record else None
        if not folder:
            raise not_found(f'the text of the query {query_id} is missing')
        return folder

    def query_get(self, query_id: str, version: Optional[str] = None) -> dict:
        """a query with its text: of its head, or of the version named"""
        view = self._query_view(query_id, self._query_info(query_id))
        folder = self._item_dir(query_id)
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}
        chosen = version or meta.get('versionIdHead')
        file = os.path.join(folder, f'{chosen}.{meta.get("fileExt") or "sql"}')
        if not os.path.isfile(file):
            raise not_found(f'the query {view["name"]} has no version {chosen}')
        return {**view, 'sql': text_read(file), 'version': chosen, 'versionIdHead': meta.get('versionIdHead'), 'versionList': self.version_list(query_id),
                'dir': os.path.relpath(folder, self.project.root), 'object': self.obj.ref}

    def _refer_check(self, group: Optional[str], database: Optional[str]) -> None:
        if group and group not in self._group_by_id():
            raise not_found(f'no group {group}')
        if database:
            from dmt.core.resource import DatabaseStore
            DatabaseStore(self.project).get(database)

    def query_create(self, sql: str, name: str = '', description: str = '', metadata: Optional[dict] = None, group: Optional[str] = None,
                     database: Optional[str] = None) -> dict:
        if not isinstance(sql, str):
            raise invalid('the text of a query is SQL')
        metadata = metadata_check(metadata)
        self._refer_check(group, database)
        writer = self.writer()
        query_by_id = self._query_by_id()
        name = (name or '').strip() or name_default('Query', [one.get('name') for one in query_by_id.values()])
        query_id = id_new()
        writer.asset_create(KIND_QUERY, _query_key(query_id), sql, lang='sql', name=name, path_list=[f'/query/{query_id}'], partition=PARTITION, group_path='query', note='made')
        now = time_now()
        query_by_id[query_id] = {'name': name, 'description': description or '', 'metadata': metadata, 'group': group or None, 'database': database or None,
                                 'timeCreated': now, 'time': now, 'versionCount': 1}
        self._entry_write(writer, query_by_id=query_by_id)
        return self.query_get(query_id)

    def query_update(self, query_id: str, patch: dict) -> dict:
        """what is said of a query changed (name, description, metadata, group, database), and with
        sql its text: a new version when the text differs from the head, with the note given"""
        info = dict(self._query_info(query_id))
        unknown = set(patch) - {'sql', 'note', 'name', 'description', 'metadata', 'group', 'database'}
        if unknown:
            raise invalid(f'a query has no {", ".join(sorted(unknown))}')
        writer = self.writer()
        if 'name' in patch:
            name = str(patch['name'] or '').strip()
            if not name:
                raise invalid('a name is not empty')
            info['name'] = name
            writer.asset_meta_set(_query_key(query_id), name=name)
        if 'description' in patch:
            info['description'] = str(patch['description'] or '')
        if 'metadata' in patch:
            info['metadata'] = metadata_check(patch['metadata'])
        if 'group' in patch or 'database' in patch:
            self._refer_check(patch.get('group'), patch.get('database'))
            for key in ('group', 'database'):
                if key in patch:
                    info[key] = patch[key] or None
        if 'sql' in patch:
            if not isinstance(patch['sql'], str):
                raise invalid('the text of a query is SQL')
            writer.asset_update(_query_key(query_id), patch['sql'], str(patch.get('note') or ''))
            self._reload()
            info['time'] = time_now()
            info['versionCount'] = len(self.obj.version_list_of(_query_key(query_id)))
        query_by_id = self._query_by_id()
        query_by_id[query_id] = info
        self._entry_write(writer, query_by_id=query_by_id)
        return self.query_get(query_id)

    def query_remove(self, query_id: str) -> None:
        self._query_info(query_id)
        writer = self.writer()
        if self.obj.record_of(_query_key(query_id)):
            writer.asset_remove(_query_key(query_id))
        query_by_id = self._query_by_id()
        query_by_id.pop(query_id, None)
        self._entry_write(writer, query_by_id=query_by_id)

    # ---------- the versions of the text of a query, by the rules of the asset layer
    def version_list(self, query_id: str) -> List[dict]:
        self._query_info(query_id)
        return self.obj.version_list_of(_query_key(query_id))

    def _version_count_refresh(self, writer: ObjectWriter, query_id: str) -> None:
        self._reload()
        query_by_id = self._query_by_id()
        query_by_id[query_id] = {**query_by_id[query_id], 'versionCount': len(self.obj.version_list_of(_query_key(query_id)))}
        self._entry_write(writer, query_by_id=query_by_id)

    def head_set(self, query_id: str, version: str) -> dict:
        """the head moved to one of the versions: the text of the query from now on; a later save is a version made from it"""
        self._query_info(query_id)
        writer = self.writer()
        writer.asset_head_set(_query_key(query_id), version)
        self._version_count_refresh(writer, query_id)
        return self.query_get(query_id)

    def version_remove(self, query_id: str, version: str) -> dict:
        """a version removed for good: never the head, never the only one"""
        self._query_info(query_id)
        writer = self.writer()
        writer.asset_version_remove(_query_key(query_id), version)
        self._version_count_refresh(writer, query_id)
        return self.query_get(query_id)

    # ---------- groups
    def group_list(self) -> List[dict]:
        count_by = {}
        for info in self._query_by_id().values():
            if info.get('group'):
                count_by[info['group']] = count_by.get(info['group'], 0) + 1
        return [{'id': group_id, 'name': info.get('name') or group_id, 'description': info.get('description') or '', 'timeCreated': info.get('timeCreated'),
                 'queryCount': count_by.get(group_id, 0), 'path': f'{ROOT_PATH}/group/{group_id}'} for group_id, info in self._group_by_id().items()]

    def group_get(self, group_id: str) -> dict:
        found = next((one for one in self.group_list() if one['id'] == group_id), None)
        if not found:
            raise not_found(f'no group {group_id}')
        return found

    def group_create(self, name: str = '', description: str = '') -> dict:
        writer = self.writer()
        group_by_id = self._group_by_id()
        name = (name or '').strip() or name_default('Group', [one.get('name') for one in group_by_id.values()])
        group_id = id_new()
        group_by_id[group_id] = {'name': name, 'description': description or '', 'timeCreated': time_now()}
        self._entry_write(writer, group_by_id=group_by_id)
        return self.group_get(group_id)

    def group_update(self, group_id: str, patch: dict) -> dict:
        self.group_get(group_id)
        unknown = set(patch) - {'name', 'description'}
        if unknown:
            raise invalid(f'a group has no {", ".join(sorted(unknown))}')
        group_by_id = self._group_by_id()
        info = dict(group_by_id[group_id])
        if 'name' in patch:
            name = str(patch['name'] or '').strip()
            if not name:
                raise invalid('a name is not empty')
            info['name'] = name
        if 'description' in patch:
            info['description'] = str(patch['description'] or '')
        group_by_id[group_id] = info
        self._entry_write(self.writer(), group_by_id=group_by_id)
        return self.group_get(group_id)

    def group_remove(self, group_id: str) -> None:
        """a group removed: its queries stay, in no group"""
        self.group_get(group_id)
        group_by_id = self._group_by_id()
        group_by_id.pop(group_id)
        query_by_id = {query_id: ({**info, 'group': None} if info.get('group') == group_id else info) for query_id, info in self._query_by_id().items()}
        self._entry_write(self.writer(), query_by_id=query_by_id, group_by_id=group_by_id)


def _count(number: int, word: str, plural: str = '') -> str:
    return f'{number} {word if number == 1 else plural or word + "s"}'


def sql2fetchxml_graph(project: Project) -> dict:
    """the resources of the SQL to FetchXML tool as a graph of their own root, in the form of the
    graph of the project (dmt/core/graph.py):

        /sql2fetchxml                 the tool: SQL typed, FetchXML answered
        /sql2fetchxml/query           the queries kept
        /sql2fetchxml/group/{id}      a group: it stands under the queries and holds its own
        /sql2fetchxml/query/{id}      a query: under its group, or under the queries when in none

    A query uses the database its names are looked up in.
    """
    store = QueryStore(project)
    query_list, group_list = store.query_list(), store.group_list()
    node_list = [{'path': ROOT_PATH, 'parent': None, 'kind': 'sql2fetchxml', 'label': 'SQL to FetchXML', 'text': ''},
                 {'path': f'{ROOT_PATH}/query', 'parent': ROOT_PATH, 'kind': 'sql-query', 'label': 'Queries', 'text': _count(len(query_list), 'query', 'queries'),
                  'isCollection': True, 'labelOwn': 'In no group'}]
    edge_list = []
    for group in group_list:
        node_list.append({'path': group['path'], 'parent': f'{ROOT_PATH}/query', 'kind': 'sql-group', 'label': group['name'], 'text': _count(group['queryCount'], 'query', 'queries'),
                          'isCollection': True, 'isGroup': True})
    group_set = {one['id'] for one in group_list}
    for query in query_list:
        parent = f'{ROOT_PATH}/group/{query["group"]}' if query['group'] in group_set else f'{ROOT_PATH}/query'
        node_list.append({'path': query['path'], 'parent': parent, 'kind': 'sql-query', 'label': query['name'], 'text': _count(query['versionCount'], 'version')})
        if query['database']:
            edge_list.append({'source': query['path'], 'target': f'/database/{query["database"]}', 'label': 'names from'})
    return {'nodeList': node_list, 'edgeList': edge_list}
