"""The SQL queries a person keeps (doc/s2f_impl_query.md): the data items of
one frontend object of the doc page of the project, of the type db-migration.sql2fetchxml
(react-doc-package/db-migration-tool/type.yaml), written by the tool itself in the files of the
asset layer as the object of a database is (dmt/schema/frontend_object_write.py).

    a query    one data item of the kind sql-query, key query.{id}: its text is the SQL, and every
               saved change of the text is a version of the item, as the asset layer keeps versions
    the entry  what is said of a query as a whole, which has no versions: its name, description,
               metadata (any JSON object), its group, the database its names are looked up in, what
               it is written as (target: a FetchXML query, or a C# program with its options:
               doc/s2f_impl_tsql2csharp.md), its rank; and the groups, each a name, a description,
               the conversion it is of (target) and a rank

    {project}/dmt-project.yaml   sql2fetchxml: { object: frontend:{id} }   made by the first query kept

A query is in one group or in none. A group holds no files: it is a line of the entry that queries name.

The queries and the groups stand under the conversion they are written as, as a tree a person puts
in order (doc/s2f_impl_query.md#the-tree-of-a-conversion): a group is of one conversion and holds
queries of it; what stands at one place (the groups and the queries in no group of a conversion,
the queries of a group) is ordered by the rank of each (dmt/util/rank.py), so moving one thing
changes one line. A thing in the tree is named by its key: query:{id}, group:{id}.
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
from dmt.util.rank import rank_between, rank_list_fill

TYPE_SQL2FETCHXML = 'db-migration.sql2fetchxml'
PARTITION = 'main'
KIND_QUERY = 'sql-query'
PROJECT_KEY = 'sql2fetchxml'
ROOT_PATH = '/sql2fetchxml'
# what a query is written as: one FetchXML query (sql_translate), or a C# program running several (tsql2csharp)
TARGET_LIST = ('fetchxml', 'csharp')
# the conversions, one per target, each a node of the graph holding its playground first, where a text is
# tried before it is saved as a query: (target, kind, label, text)
FEATURE_LIST = (('fetchxml', 'sql2fetchxml', 'SQL to FetchXML', 'a FetchXML query'), ('csharp', 'tsql2csharp', 'T-SQL to C#', 'a C# program'))
# the overview of the playgrounds: holds none of them, and points at each
PLAYGROUND_OVERVIEW_PATH = f'{ROOT_PATH}/playground'
OBJECT_NAME = 'SQL queries'


def _query_key(query_id: str) -> str:
    return f'query.{query_id}'


def target_check(target) -> str:
    if target not in TARGET_LIST:
        raise invalid(f'a query is written as one of {", ".join(TARGET_LIST)}')
    return target


def csharp_option_check(option) -> dict:
    """the options of the conversion of a query to a C# program: only what differs from the defaults is kept"""
    from dmt.sql2fetchxml.tsql2csharp import OPTION_DEFAULT, option_check
    return {key: value for key, value in option_check(option).items() if value != OPTION_DEFAULT[key]}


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

    # ---------- the tree: what stands where, in which order
    def _group_target_by_id(self) -> dict:
        """the conversion each group is of. One made before groups said so is of the conversion its
        first query is written as (fetchxml when it holds none)"""
        query_by_id = self._query_by_id()
        out = {}
        for group_id, info in self._group_by_id().items():
            target = info.get('target')
            if target not in TARGET_LIST:
                target = next((query.get('target') or TARGET_LIST[0] for query in query_by_id.values() if query.get('group') == group_id), TARGET_LIST[0])
            out[group_id] = target
        return out

    def _group_of(self, info: dict, group_target_by_id: dict) -> Optional[str]:
        """the group a query stands in: the one it names, when that is a group of its conversion"""
        group = info.get('group') or None
        return group if group and group_target_by_id.get(group) == (info.get('target') or TARGET_LIST[0]) else None

    def _sibling_list(self, target: str, group: Optional[str], query_by_id: Optional[dict] = None, group_by_id: Optional[dict] = None) -> List[tuple]:
        """what stands at one place, in its order: the groups and the queries in no group of a
        conversion (group None), or the queries of a group. [(key, info)]; a thing given no rank
        yet stands after those that have one, in the order it was made"""
        query_by_id = self._query_by_id() if query_by_id is None else query_by_id
        group_by_id = self._group_by_id() if group_by_id is None else group_by_id
        group_target_by_id = self._group_target_by_id()
        out = [(f'query:{query_id}', info) for query_id, info in query_by_id.items()
               if (info.get('target') or TARGET_LIST[0]) == target and self._group_of(info, group_target_by_id) == group]
        if group is None:
            out.extend((f'group:{group_id}', info) for group_id, info in group_by_id.items() if group_target_by_id.get(group_id) == target)
        return sorted(out, key=lambda one: (one[1].get('rank') or '~', one[1].get('timeCreated') or '', one[0]))

    def _rank_last(self, target: str, group: Optional[str], query_by_id: dict, group_by_id: dict, key: str = '') -> str:
        """a rank after everything standing at a place (but the thing itself)"""
        rank_list = rank_list_fill(info.get('rank') for one, info in self._sibling_list(target, group, query_by_id, group_by_id) if one != key)
        return rank_between(rank_list[-1] if rank_list else '', '')

    # ---------- queries
    def query_list(self) -> List[dict]:
        """the queries, in the order of the tree: of each conversion, those in no group and those of each group"""
        group_target_by_id = self._group_target_by_id()
        view_list = [self._query_view(query_id, info, group_target_by_id) for query_id, info in self._query_by_id().items()]
        return sorted(view_list, key=lambda one: (TARGET_LIST.index(one['target']), one['group'] or '', one['rank'] or '~', one['timeCreated'] or '', one['id']))

    def _query_view(self, query_id: str, info: dict, group_target_by_id: Optional[dict] = None) -> dict:
        group_target_by_id = self._group_target_by_id() if group_target_by_id is None else group_target_by_id
        return {'id': query_id, 'name': info.get('name') or query_id, 'description': info.get('description') or '', 'metadata': info.get('metadata') or {},
                'group': self._group_of(info, group_target_by_id), 'database': info.get('database') or None, 'target': info.get('target') or TARGET_LIST[0],
                'csharpOption': info.get('csharpOption') or {}, 'timeCreated': info.get('timeCreated'), 'time': info.get('time'), 'rank': info.get('rank') or '',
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

    def _refer_check(self, group: Optional[str], database: Optional[str], target: Optional[str] = None) -> None:
        if group and group not in self._group_by_id():
            raise not_found(f'no group {group}')
        if group and target and self._group_target_by_id()[group] != target:
            raise invalid(f'the group {self._group_by_id()[group].get("name") or group} holds queries written as {self._group_target_by_id()[group]}: a query written as {target} stands in a group of its own conversion')
        if database:
            from dmt.core.resource import DatabaseStore
            DatabaseStore(self.project).get(database)

    def query_create(self, sql: Optional[str] = None, name: str = '', description: str = '', metadata: Optional[dict] = None, group: Optional[str] = None,
                     database: Optional[str] = None, target: str = TARGET_LIST[0], csharp_option: Optional[dict] = None) -> dict:
        """a query kept. Without a text it starts with the first example of its target, and without a
        name it is given the next free one (Query 1, Query 2 ...): a new query is made at once, and
        changed on its own page"""
        if sql is None:
            from dmt.sql2fetchxml.example import example_list
            sql = (example_list(target_check(target)) or [{'sql': ''}])[0]['sql']
        if not isinstance(sql, str):
            raise invalid('the text of a query is SQL')
        metadata = metadata_check(metadata)
        target, csharp_option = target_check(target), csharp_option_check(csharp_option)
        self._refer_check(group, database, target)
        writer = self.writer()
        query_by_id = self._query_by_id()
        name = (name or '').strip() or name_default('Query', [one.get('name') for one in query_by_id.values()])
        query_id = id_new()
        writer.asset_create(KIND_QUERY, _query_key(query_id), sql, lang='sql', name=name, path_list=[f'/query/{query_id}'], partition=PARTITION, group_path='query', note='made')
        now = time_now()
        query_by_id[query_id] = {'name': name, 'description': description or '', 'metadata': metadata, 'group': group or None, 'database': database or None,
                                 'target': target, 'csharpOption': csharp_option, 'timeCreated': now, 'time': now, 'versionCount': 1,
                                 'rank': self._rank_last(target, group or None, query_by_id, self._group_by_id())}
        self._entry_write(writer, query_by_id=query_by_id)
        return self.query_get(query_id)

    def query_update(self, query_id: str, patch: dict) -> dict:
        """what is said of a query changed (name, description, metadata, group, database, target,
        csharpOption), and with sql its text: a new version when the text differs from the head, with the note given"""
        info = dict(self._query_info(query_id))
        unknown = set(patch) - {'sql', 'note', 'name', 'description', 'metadata', 'group', 'database', 'target', 'csharpOption'}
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
        group_target_by_id = self._group_target_by_id()
        place_before = (info.get('target') or TARGET_LIST[0], self._group_of(info, group_target_by_id))
        if 'target' in patch:
            info['target'] = target_check(patch['target'])
        if 'csharpOption' in patch:
            info['csharpOption'] = csharp_option_check(patch['csharpOption'])
        if 'group' in patch or 'database' in patch:
            self._refer_check(patch.get('group'), patch.get('database'), info.get('target') or TARGET_LIST[0] if patch.get('group') else None)
            for key in ('group', 'database'):
                if key in patch:
                    info[key] = patch[key] or None
        # written as something else, a query leaves the group it was in, which is of the other conversion;
        # standing at another place, it is the last there
        info['group'] = self._group_of(info, group_target_by_id)
        if (info.get('target') or TARGET_LIST[0], info['group']) != place_before:
            info['rank'] = self._rank_last(info.get('target') or TARGET_LIST[0], info['group'], self._query_by_id(), self._group_by_id(), f'query:{query_id}')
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
        """the groups, in the order of the tree"""
        group_target_by_id = self._group_target_by_id()
        count_by = {}
        for info in self._query_by_id().values():
            group = self._group_of(info, group_target_by_id)
            if group:
                count_by[group] = count_by.get(group, 0) + 1
        view_list = [{'id': group_id, 'name': info.get('name') or group_id, 'description': info.get('description') or '', 'timeCreated': info.get('timeCreated'),
                      'target': group_target_by_id[group_id], 'rank': info.get('rank') or '', 'queryCount': count_by.get(group_id, 0), 'path': f'{ROOT_PATH}/group/{group_id}'}
                     for group_id, info in self._group_by_id().items()]
        return sorted(view_list, key=lambda one: (TARGET_LIST.index(one['target']), one['rank'] or '~', one['timeCreated'] or '', one['id']))

    def group_get(self, group_id: str) -> dict:
        found = next((one for one in self.group_list() if one['id'] == group_id), None)
        if not found:
            raise not_found(f'no group {group_id}')
        return found

    def group_create(self, name: str = '', description: str = '', target: str = TARGET_LIST[0]) -> dict:
        """a group of the queries written as target: the last of its conversion"""
        target = target_check(target)
        writer = self.writer()
        group_by_id = self._group_by_id()
        name = (name or '').strip() or name_default('Group', [one.get('name') for one in group_by_id.values()])
        group_id = id_new()
        group_by_id[group_id] = {'name': name, 'description': description or '', 'timeCreated': time_now(), 'target': target,
                                 'rank': self._rank_last(target, None, self._query_by_id(), group_by_id)}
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
        """a group removed: its queries stay, in no group, the last of their conversion in the order they had"""
        group = self.group_get(group_id)
        group_by_id = self._group_by_id()
        query_by_id = self._query_by_id()
        inside_list = [key.split(':', 1)[1] for key, _ in self._sibling_list(group['target'], group_id, query_by_id, group_by_id)]
        group_by_id.pop(group_id)
        for query_id in inside_list:
            query_by_id[query_id] = {**query_by_id[query_id], 'group': None}
        for query_id in inside_list:
            query_by_id[query_id] = {**query_by_id[query_id], 'rank': ''}
        rank = self._rank_last(group['target'], None, query_by_id, group_by_id)
        for query_id in inside_list:
            query_by_id[query_id] = {**query_by_id[query_id], 'rank': rank}
            rank = rank_between(rank, '')
        self._entry_write(self.writer(), query_by_id=query_by_id, group_by_id=group_by_id)

    # ---------- the order of the tree
    def tree_move(self, key: str, parent: Optional[str] = None, before: Optional[str] = None, after: Optional[str] = None) -> dict:
        """a query or a group put at a place of the tree of its conversion (doc/s2f_impl_query.md#the-tree-of-a-conversion).

            key      query:{id} | group:{id}: what is moved
            parent   group:{id}: the group a query is put in; None: among the groups and the queries in no group
            before   the key of what it then stands right before, at that place
            after    the key of what it then stands right after (when no before is given)
                     neither: it is the last there

        Only its own rank changes (and, of a query, its group). A group stands among the groups of
        its conversion only, a query in a group of its conversion"""
        kind, _, item_id = str(key or '').partition(':')
        query_by_id, group_by_id = self._query_by_id(), self._group_by_id()
        group_target_by_id = self._group_target_by_id()
        if kind == 'query' and item_id in query_by_id:
            target = query_by_id[item_id].get('target') or TARGET_LIST[0]
        elif kind == 'group' and item_id in group_by_id:
            target = group_target_by_id[item_id]
        else:
            raise not_found(f'nothing in the tree is called {key}')
        group = None
        if parent:
            parent_kind, _, group = str(parent).partition(':')
            if parent_kind != 'group' or group not in group_by_id:
                raise not_found(f'no group {parent}')
            if kind == 'group':
                raise invalid('a group stands among the groups of its conversion, not in another group')
            if group_target_by_id[group] != target:
                raise invalid(f'the group {group_by_id[group].get("name") or group} holds queries written as {group_target_by_id[group]}: a query stands in a group of its own conversion')
        # the things at that place without the one moved, each with a rank: those that had none are given theirs now
        sibling_list = [one for one in self._sibling_list(target, group, query_by_id, group_by_id) if one[0] != key]
        rank_list = rank_list_fill(info.get('rank') for _, info in sibling_list)
        key_list = [one for one, _ in sibling_list]
        for one, rank in zip(key_list, rank_list):
            one_kind, _, one_id = one.partition(':')
            holder = query_by_id if one_kind == 'query' else group_by_id
            if holder[one_id].get('rank') != rank:
                holder[one_id] = {**holder[one_id], 'rank': rank}
        if before:
            if before not in key_list:
                raise invalid(f'{before} does not stand at that place')
            at = key_list.index(before)
        elif after:
            if after not in key_list:
                raise invalid(f'{after} does not stand at that place')
            at = key_list.index(after) + 1
        else:
            at = len(key_list)
        rank = rank_between(rank_list[at - 1] if at > 0 else '', rank_list[at] if at < len(rank_list) else '')
        if kind == 'query':
            query_by_id[item_id] = {**query_by_id[item_id], 'group': group, 'rank': rank}
        else:
            group_by_id[item_id] = {**group_by_id[item_id], 'target': target, 'rank': rank}
        self._entry_write(self.writer(), query_by_id=query_by_id, group_by_id=group_by_id)
        return {'key': key, 'parent': f'group:{group}' if group else None, 'rank': rank}


def _count(number: int, word: str, plural: str = '') -> str:
    return f'{number} {word if number == 1 else plural or word + "s"}'


def sql2fetchxml_graph(project: Project) -> dict:
    """the resources of the SQL to FetchXML tool as a graph of their own root, in the form of the
    graph of the project (dmt/core/graph.py):

        /sql2fetchxml                       the tool
        /sql2fetchxml/playground            the overview of the playgrounds: it holds none, and points at
                                            each (an edge "lists it", drawn when one is shown)
        /sql2fetchxml/fetchxml              the conversion SQL to FetchXML
        /sql2fetchxml/fetchxml/playground   its playground, first under it: SQL typed, one FetchXML query answered
        /sql2fetchxml/csharp                the conversion T-SQL to C#
        /sql2fetchxml/csharp/playground     its playground: T-SQL typed, a C# program answered (doc/s2f_impl_tsql2csharp.md)
        /sql2fetchxml/group/{id}      a group: under the conversion it is of, after its playground
        /sql2fetchxml/query/{id}      a query: under its group, or under the conversion it is written as

    The queries and the groups are the tree of their conversion (isTree): the side panel draws them
    as a tree of folders and files under the playground, in the order a person gave them, which is
    the order they stand in here. A query uses the database its names are looked up in.
    """
    store = QueryStore(project)
    query_list, group_list = store.query_list(), store.group_list()
    # the overview of the playgrounds, then each conversion with its playground first under it
    node_list = [{'path': ROOT_PATH, 'parent': None, 'kind': 'sql2fetchxml', 'label': 'SQL to FetchXML', 'text': ''},
                 {'path': PLAYGROUND_OVERVIEW_PATH, 'parent': ROOT_PATH, 'kind': 'playground-list', 'label': 'Playgrounds', 'text': _count(len(FEATURE_LIST), 'playground'), 'isCollection': True}]
    edge_list = []
    for target, kind, label, text in FEATURE_LIST:
        feature_path = f'{ROOT_PATH}/{target}'
        node_list.append({'path': feature_path, 'parent': ROOT_PATH, 'kind': kind, 'label': label, 'text': text, 'isCollection': True, 'hasTree': True, 'target': target})
        node_list.append({'path': f'{feature_path}/playground', 'parent': feature_path, 'kind': 'playground', 'label': 'Playground', 'text': text})
        edge_list.append({'source': PLAYGROUND_OVERVIEW_PATH, 'target': f'{feature_path}/playground', 'label': 'lists it'})
        # the tree of the conversion: at each place, the groups and the queries in the order of their ranks
        group_by_id = {group['id']: group for group in group_list if group['target'] == target}
        top_list = [(group['rank'] or '~', group['timeCreated'] or '', 'group', group) for group in group_by_id.values()] + \
                   [(query['rank'] or '~', query['timeCreated'] or '', 'query', query) for query in query_list if query['target'] == target and not query['group']]
        for _, _, item_kind, item in sorted(top_list, key=lambda one: one[:3]):
            if item_kind == 'query':
                node_list.append(_query_node(item, feature_path))
                continue
            node_list.append({'path': item['path'], 'parent': feature_path, 'kind': 'sql-group', 'label': item['name'], 'text': _count(item['queryCount'], 'query', 'queries'),
                              'isCollection': True, 'isGroup': True, 'isTree': True, 'treeKey': f'group:{item["id"]}'})
            node_list.extend(_query_node(query, item['path']) for query in query_list if query['target'] == target and query['group'] == item['id'])
    for query in query_list:
        if query['database']:
            edge_list.append({'source': query['path'], 'target': f'/database/{query["database"]}', 'label': 'names from'})
    return {'nodeList': node_list, 'edgeList': edge_list}


def _query_node(query: dict, parent: str) -> dict:
    return {'path': query['path'], 'parent': parent, 'kind': 'sql-query', 'label': query['name'], 'text': _count(query['versionCount'], 'version'),
            'isTree': True, 'treeKey': f'query:{query["id"]}'}
