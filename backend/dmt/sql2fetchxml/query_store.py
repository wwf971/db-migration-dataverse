"""The SQL queries a person keeps, and the T-SQL texts they are written from (doc/s2f_impl_query.md,
doc/s2f_impl_tsql.md): the data items of one frontend object of the doc page of the project, of the
type db-migration.sql2fetchxml (react-doc-package/db-migration-tool/type.yaml), written by the tool
itself in the files of the asset layer as the object of a database is (dmt/schema/frontend_object_write.py).

    a query        one data item of the kind sql-query, key query.{id}: its own text is the SQL, and
                   every saved change of that text is a version of the item. A query is a conversion:
                   what its text is written as (target: a FetchXML query, a C# program, a JavaScript
                   program, with the options of each)
    a T-SQL text   one data item of the kind tsql-text, key tsql.{id}: a text kept on its own, with
                   versions numbered 1, 2, 3 ... (tsql_store.py). A query may take its text from a
                   version of one instead of its own (source): it is then bound to that version
    the entry      what is said of each as a whole, which has no versions: of a query its name,
                   description, metadata (any JSON object), group, database, target, options, source,
                   rank; of a T-SQL text its name, description, group, rank and the number of each
                   version; the groups, each a name, a description, the place it is of and a rank

    {project}/dmt-project.yaml   sql2fetchxml: { object: frontend:{id} }   made by the first thing kept

Things stand in a tree a person puts in order (doc/s2f_impl_query.md#the-tree-of-a-conversion), one
per place: each conversion (its queries), and the T-SQL texts (tsql). A group is of one place and
holds things of it; what stands at one place (the groups and the things in no group, the things of
a group) is ordered by the rank of each (dmt/util/rank.py), so moving one thing changes one line. A
thing in a tree is named by its key: query:{id}, tsql:{id}, group:{id}.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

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
KIND_TSQL = 'tsql-text'
PROJECT_KEY = 'sql2fetchxml'
ROOT_PATH = '/sql2fetchxml'
# what a query is written as: one FetchXML query (sql_translate), or a program running several, in C#
# (tsql2csharp) or in JavaScript (tsql2javascript)
TARGET_LIST = ('fetchxml', 'csharp', 'javascript')
# the options of a program, by its target, as a query keeps them
OPTION_KEY = {'csharp': 'csharpOption', 'javascript': 'javascriptOption'}
# the T-SQL texts kept on their own: a place of the tree beside the conversions
TSQL = 'tsql'
PLACE_LIST = (*TARGET_LIST, TSQL)
TSQL_PATH = f'{ROOT_PATH}/tsql'
# the conversions, one per target, each a node of the graph holding its playground first, where a text is
# tried before it is saved as a query: (target, kind, label, text)
FEATURE_LIST = (('fetchxml', 'sql2fetchxml', 'SQL to FetchXML', 'a FetchXML query'), ('csharp', 'tsql2csharp', 'T-SQL to C#', 'a C# program'),
                ('javascript', 'tsql2javascript', 'T-SQL to JavaScript', 'a JavaScript program'))
# the overview of the playgrounds: holds none of them, and points at each
PLAYGROUND_OVERVIEW_PATH = f'{ROOT_PATH}/playground'
OBJECT_NAME = 'SQL queries'


def _query_key(query_id: str) -> str:
    return f'query.{query_id}'


def _tsql_key(tsql_id: str) -> str:
    return f'tsql.{tsql_id}'


def target_check(target) -> str:
    if target not in TARGET_LIST:
        raise invalid(f'a query is written as one of {", ".join(TARGET_LIST)}')
    return target


def place_check(place) -> str:
    if place not in PLACE_LIST:
        raise invalid(f'a group is of one of {", ".join(PLACE_LIST)}')
    return place


def csharp_option_check(option) -> dict:
    """the options of the conversion of a query to a C# program: only what differs from the defaults is kept"""
    from dmt.sql2fetchxml.tsql2csharp import OPTION_DEFAULT, option_check
    return {key: value for key, value in option_check(option).items() if value != OPTION_DEFAULT[key]}


def javascript_option_check(option) -> dict:
    """the options of the conversion of a query to a JavaScript program: only what differs from the defaults is kept"""
    from dmt.sql2fetchxml.tsql2javascript import OPTION_DEFAULT, option_check
    return {key: value for key, value in option_check(option).items() if value != OPTION_DEFAULT[key]}


OPTION_CHECK = {'csharp': csharp_option_check, 'javascript': javascript_option_check}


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


def tsql_version_path(tsql_id: str, number: int) -> str:
    """a version of a T-SQL text as a resource: /sql2fetchxml/tsql/{id}/v{number}"""
    return f'{TSQL_PATH}/{tsql_id}/v{number}'


class QueryStore:
    def __init__(self, project: Project):
        self.project = project
        self._obj: Optional[FrontendObject] = None
        self._is_obj_read = False

    # ---------- the object
    @property
    def obj(self) -> Optional[FrontendObject]:
        """the frontend object, or None while nothing was kept"""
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
            created = object_create(self.project.doc_dir, TYPE_SQL2FETCHXML, OBJECT_NAME, 'The SQL queries kept by the SQL to FetchXML tool, each with the versions of its text, and the T-SQL texts they are written from')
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

    def _tsql_by_id(self) -> dict:
        return dict(self.metadata.get('tsqlById') or {})

    def _entry_write(self, writer: ObjectWriter, query_by_id: Optional[dict] = None, group_by_id: Optional[dict] = None, tsql_by_id: Optional[dict] = None) -> None:
        patch = {}
        if query_by_id is not None:
            patch['queryById'] = query_by_id
        if group_by_id is not None:
            patch['groupById'] = group_by_id
        if tsql_by_id is not None:
            patch['tsqlById'] = tsql_by_id
        writer.entry_set(metadata=patch)
        self._reload()

    # ---------- the trees: what stands where, in which order
    def _group_target_by_id(self) -> dict:
        """the place each group is of. One made before groups said so is of the conversion its first
        query is written as (fetchxml when it holds none)"""
        query_by_id = self._query_by_id()
        out = {}
        for group_id, info in self._group_by_id().items():
            target = info.get('target')
            if target not in PLACE_LIST:
                target = next((query.get('target') or TARGET_LIST[0] for query in query_by_id.values() if query.get('group') == group_id), TARGET_LIST[0])
            out[group_id] = target
        return out

    def _group_of(self, info: dict, group_target_by_id: dict, place: Optional[str] = None) -> Optional[str]:
        """the group a thing stands in: the one it names, when that is a group of its place (of a query: its conversion)"""
        group = info.get('group') or None
        return group if group and group_target_by_id.get(group) == (place or info.get('target') or TARGET_LIST[0]) else None

    def _sibling_list(self, place: str, group: Optional[str], query_by_id: Optional[dict] = None, group_by_id: Optional[dict] = None,
                      tsql_by_id: Optional[dict] = None) -> List[tuple]:
        """what stands at one place, in its order: the groups and the things in no group of a place
        (group None), or the things of a group. [(key, info)]; a thing given no rank yet stands after
        those that have one, in the order it was made"""
        query_by_id = self._query_by_id() if query_by_id is None else query_by_id
        group_by_id = self._group_by_id() if group_by_id is None else group_by_id
        tsql_by_id = self._tsql_by_id() if tsql_by_id is None else tsql_by_id
        group_target_by_id = self._group_target_by_id()
        if place == TSQL:
            out = [(f'tsql:{tsql_id}', info) for tsql_id, info in tsql_by_id.items() if self._group_of(info, group_target_by_id, TSQL) == group]
        else:
            out = [(f'query:{query_id}', info) for query_id, info in query_by_id.items()
                   if (info.get('target') or TARGET_LIST[0]) == place and self._group_of(info, group_target_by_id) == group]
        if group is None:
            out.extend((f'group:{group_id}', info) for group_id, info in group_by_id.items() if group_target_by_id.get(group_id) == place)
        return sorted(out, key=lambda one: (one[1].get('rank') or '~', one[1].get('timeCreated') or '', one[0]))

    def _tree_index(self, place: str, query_by_id: Optional[dict] = None, group_by_id: Optional[dict] = None, tsql_by_id: Optional[dict] = None) -> Dict[str, int]:
        """where each thing of a place stands in its tree read top to bottom, a group opened where it
        stands: { query:{id} | tsql:{id} | group:{id}: index }. A flat list of the place follows it, so what
        a person drags there is what the tree shows"""
        out: Dict[str, int] = {}
        for key, _ in self._sibling_list(place, None, query_by_id, group_by_id, tsql_by_id):
            out[key] = len(out)
            kind, _, group_id = key.partition(':')
            if kind == 'group':
                for inside, _ in self._sibling_list(place, group_id, query_by_id, group_by_id, tsql_by_id):
                    out[inside] = len(out)
        return out

    def _rank_last(self, place: str, group: Optional[str], query_by_id: dict, group_by_id: dict, key: str = '', tsql_by_id: Optional[dict] = None) -> str:
        """a rank after everything standing at a place (but the thing itself)"""
        rank_list = rank_list_fill(info.get('rank') for one, info in self._sibling_list(place, group, query_by_id, group_by_id, tsql_by_id) if one != key)
        return rank_between(rank_list[-1] if rank_list else '', '')

    # ---------- the T-SQL texts, as a query reads them (tsql_store.py keeps them)
    def _tsql_info(self, tsql_id: str) -> dict:
        info = self._tsql_by_id().get(tsql_id)
        if not info:
            raise not_found(f'no T-SQL text {tsql_id}')
        return info

    def _tsql_meta(self, tsql_id: str) -> dict:
        """the item.yaml of a T-SQL text: its versions, which one is the head"""
        record = self.obj.record_of(_tsql_key(tsql_id)) if self.obj else None
        folder = self.obj.item_dir_of(record['itemId']) if record else None
        if not folder:
            raise not_found(f'the text of the T-SQL {tsql_id} is missing')
        return {**(yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}), 'dir': folder}

    def _tsql_version_text(self, tsql_id: str, version: str) -> str:
        meta = self._tsql_meta(tsql_id)
        file = os.path.join(meta['dir'], f'{version}.{meta.get("fileExt") or "sql"}')
        if not any(one.get('versionId') == version for one in meta.get('versionList') or []) or not os.path.isfile(file):
            raise not_found(f'the T-SQL text {self._tsql_info(tsql_id).get("name") or tsql_id} has no version {version}')
        return text_read(file)

    def _version_number_of(self, tsql_info: dict, version: str) -> int:
        return int((tsql_info.get('numberByVersion') or {}).get(version) or 0)

    def _source_check(self, source) -> Optional[dict]:
        """what a query is bound to: a version of a T-SQL text there is ({ tsql, version }), or nothing (its own text)"""
        if not source:
            return None
        if not isinstance(source, dict) or not source.get('tsql') or not source.get('version'):
            raise invalid('a query takes its text from { tsql, version }: a T-SQL text and one of its versions')
        self._tsql_version_text(source['tsql'], source['version'])
        return {'tsql': source['tsql'], 'version': source['version']}

    def _source_view(self, source: Optional[dict], tsql_by_id: Optional[dict] = None) -> Optional[dict]:
        """the version a query is bound to, as the app shows it: the text, its number, whether it is still its head"""
        if not source:
            return None
        tsql_by_id = self._tsql_by_id() if tsql_by_id is None else tsql_by_id
        info = tsql_by_id.get(source['tsql']) or {}
        number = self._version_number_of(info, source['version'])
        head = info.get('versionHead') or ''
        head_number = self._version_number_of(info, head)
        return {'tsql': source['tsql'], 'version': source['version'], 'number': number, 'name': info.get('name') or source['tsql'], 'isMissing': not info,
                'path': f'{TSQL_PATH}/{source["tsql"]}', 'versionPath': tsql_version_path(source['tsql'], number) if number else '', 'isHead': source['version'] == head,
                'headNumber': head_number, 'headVersion': head}

    def binding_list(self) -> List[dict]:
        """the queries bound to a version of a T-SQL text: [{ query, name, target, path, tsql, version }]"""
        return [{'query': query_id, 'name': info.get('name') or query_id, 'target': info.get('target') or TARGET_LIST[0], 'path': f'{ROOT_PATH}/query/{query_id}',
                 'tsql': info['source']['tsql'], 'version': info['source']['version']}
                for query_id, info in self._query_by_id().items() if (info.get('source') or {}).get('tsql')]

    # ---------- queries
    def query_list(self) -> List[dict]:
        """the queries, in the order of the trees: of each conversion, as its tree reads top to bottom (the
        groups and the queries in no group by rank, a group's queries where it stands)"""
        group_target_by_id = self._group_target_by_id()
        query_by_id, group_by_id, tsql_by_id = self._query_by_id(), self._group_by_id(), self._tsql_by_id()
        index_by = {place: self._tree_index(place, query_by_id, group_by_id, tsql_by_id) for place in TARGET_LIST}
        view_list = [self._query_view(query_id, info, group_target_by_id, tsql_by_id) for query_id, info in query_by_id.items()]
        return sorted(view_list, key=lambda one: (TARGET_LIST.index(one['target']), index_by[one['target']].get(f'query:{one["id"]}', len(view_list)), one['id']))

    def _query_view(self, query_id: str, info: dict, group_target_by_id: Optional[dict] = None, tsql_by_id: Optional[dict] = None) -> dict:
        from dmt.sql2fetchxml.runtime import runtime_of
        group_target_by_id = self._group_target_by_id() if group_target_by_id is None else group_target_by_id
        target = info.get('target') or TARGET_LIST[0]
        return {'id': query_id, 'name': info.get('name') or query_id, 'description': info.get('description') or '', 'metadata': info.get('metadata') or {},
                'group': self._group_of(info, group_target_by_id), 'database': info.get('database') or None, 'target': target,
                'csharpOption': info.get('csharpOption') or {}, 'javascriptOption': info.get('javascriptOption') or {},
                'runtime': runtime_of(target, info.get(OPTION_KEY.get(target, '')) if target in OPTION_KEY else None),
                'source': self._source_view(info.get('source'), tsql_by_id), 'timeCreated': info.get('timeCreated'), 'time': info.get('time'), 'rank': info.get('rank') or '',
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
        """a query with its text: of its head (or the version of a T-SQL text it is bound to), or of
        the version of its own text named. isFrozen: its text is a version of a T-SQL text, which it
        cannot change"""
        view = self._query_view(query_id, self._query_info(query_id))
        folder = self._item_dir(query_id)
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}
        chosen = version or meta.get('versionIdHead')
        file = os.path.join(folder, f'{chosen}.{meta.get("fileExt") or "sql"}')
        if not os.path.isfile(file):
            raise not_found(f'the query {view["name"]} has no version {chosen}')
        source = view['source']
        sql = text_read(file)
        if source and not version and not source['isMissing']:
            sql = self._tsql_version_text(source['tsql'], source['version'])
        return {**view, 'sql': sql, 'isFrozen': bool(source) and not version, 'version': chosen, 'versionIdHead': meta.get('versionIdHead'), 'versionList': self.version_list(query_id),
                'dir': os.path.relpath(folder, self.project.root), 'object': self.obj.ref}

    def _refer_check(self, group: Optional[str], database: Optional[str], target: Optional[str] = None) -> None:
        if group and group not in self._group_by_id():
            raise not_found(f'no group {group}')
        if group and target and self._group_target_by_id()[group] != target:
            raise invalid(f'the group {self._group_by_id()[group].get("name") or group} holds things of {self._group_target_by_id()[group]}: a query written as {target} stands in a group of its own conversion')
        if database:
            from dmt.core.resource import DatabaseStore
            DatabaseStore(self.project).get(database)

    def query_create(self, sql: Optional[str] = None, name: str = '', description: str = '', metadata: Optional[dict] = None, group: Optional[str] = None,
                     database: Optional[str] = None, target: str = TARGET_LIST[0], csharp_option: Optional[dict] = None, javascript_option: Optional[dict] = None,
                     source: Optional[dict] = None) -> dict:
        """a query kept. Without a text it starts with the first example of its target, and without a
        name it is given the next free one (Query 1, Query 2 ...): a new query is made at once, and
        changed on its own page. source: a version of a T-SQL text it is bound to; its own text is
        then the text of that version, until it is let go"""
        target = target_check(target)
        source = self._source_check(source)
        if source:
            sql = self._tsql_version_text(source['tsql'], source['version'])
        if sql is None:
            from dmt.sql2fetchxml.example import example_list
            sql = (example_list(target) or [{'sql': ''}])[0]['sql']
        if not isinstance(sql, str):
            raise invalid('the text of a query is SQL')
        metadata = metadata_check(metadata)
        option_by_key = {'csharpOption': csharp_option_check(csharp_option), 'javascriptOption': javascript_option_check(javascript_option)}
        self._refer_check(group, database, target)
        writer = self.writer()
        query_by_id = self._query_by_id()
        name = (name or '').strip() or name_default('Query', [one.get('name') for one in query_by_id.values()])
        query_id = id_new()
        writer.asset_create(KIND_QUERY, _query_key(query_id), sql, lang='sql', name=name, path_list=[f'/query/{query_id}'], partition=PARTITION, group_path='query', note='made')
        now = time_now()
        query_by_id[query_id] = {'name': name, 'description': description or '', 'metadata': metadata, 'group': group or None, 'database': database or None,
                                 'target': target, **option_by_key, 'source': source, 'timeCreated': now, 'time': now, 'versionCount': 1,
                                 'rank': self._rank_last(target, group or None, query_by_id, self._group_by_id())}
        self._entry_write(writer, query_by_id=query_by_id)
        return self.query_get(query_id)

    def query_update(self, query_id: str, patch: dict) -> dict:
        """what is said of a query changed (name, description, metadata, group, database, target,
        csharpOption, javascriptOption, source), and with sql its own text: a new version when the
        text differs from the head, with the note given. A query bound to a version of a T-SQL text
        has no text of its own to change: it is let go first (source: null), which makes the text of
        that version its own, a new version of it"""
        info = dict(self._query_info(query_id))
        unknown = set(patch) - {'sql', 'note', 'name', 'description', 'metadata', 'group', 'database', 'target', 'csharpOption', 'javascriptOption', 'source'}
        if unknown:
            raise invalid(f'a query has no {", ".join(sorted(unknown))}')
        writer = self.writer()
        source_before = info.get('source') or None
        if 'source' in patch:
            info['source'] = self._source_check(patch['source'])
        if 'sql' in patch and info.get('source'):
            name = self._tsql_info(info['source']['tsql']).get('name') or info['source']['tsql']
            raise invalid(f'the text of the query is version {self._version_number_of(self._tsql_info(info["source"]["tsql"]), info["source"]["version"])} of the T-SQL text {name}: '
                          'it is frozen. Let it go first to change the text here, or change the T-SQL text as a new version')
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
        for target, key in OPTION_KEY.items():
            if key in patch:
                info[key] = OPTION_CHECK[target](patch[key])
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
        sql, note = patch.get('sql'), str(patch.get('note') or '')
        if source_before and not info.get('source') and sql is None:
            # let go: the text of the version it was bound to becomes its own
            tsql_info = self._tsql_by_id().get(source_before['tsql']) or {}
            try:
                sql = self._tsql_version_text(source_before['tsql'], source_before['version'])
                note = note or f'taken from the T-SQL text {tsql_info.get("name") or source_before["tsql"]}, version {self._version_number_of(tsql_info, source_before["version"])}'
            except Exception:
                sql = None
        elif info.get('source') and info['source'] != source_before:
            # bound to another version: its own text follows, so that letting it go later keeps what is seen
            sql = self._tsql_version_text(info['source']['tsql'], info['source']['version'])
        if sql is not None:
            if not isinstance(sql, str):
                raise invalid('the text of a query is SQL')
            writer.asset_update(_query_key(query_id), sql, note)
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

    # ---------- the versions of the own text of a query, by the rules of the asset layer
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
        if self._query_info(query_id).get('source'):
            raise invalid('the query takes its text from a T-SQL text: let it go first to make one of its own versions its text')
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
        """the groups, in the order of the trees. count: how many things it holds (queryCount, of a conversion)"""
        group_target_by_id = self._group_target_by_id()
        count_by: Dict[str, int] = {}
        for info in self._query_by_id().values():
            group = self._group_of(info, group_target_by_id)
            if group:
                count_by[group] = count_by.get(group, 0) + 1
        for info in self._tsql_by_id().values():
            group = self._group_of(info, group_target_by_id, TSQL)
            if group:
                count_by[group] = count_by.get(group, 0) + 1
        view_list = [{'id': group_id, 'name': info.get('name') or group_id, 'description': info.get('description') or '', 'timeCreated': info.get('timeCreated'),
                      'target': group_target_by_id[group_id], 'rank': info.get('rank') or '', 'queryCount': count_by.get(group_id, 0), 'count': count_by.get(group_id, 0),
                      'path': f'{ROOT_PATH}/group/{group_id}'}
                     for group_id, info in self._group_by_id().items()]
        return sorted(view_list, key=lambda one: (PLACE_LIST.index(one['target']), one['rank'] or '~', one['timeCreated'] or '', one['id']))

    def group_get(self, group_id: str) -> dict:
        found = next((one for one in self.group_list() if one['id'] == group_id), None)
        if not found:
            raise not_found(f'no group {group_id}')
        return found

    def group_create(self, name: str = '', description: str = '', target: str = TARGET_LIST[0]) -> dict:
        """a group of one place (target): the queries written as a conversion, or the T-SQL texts (tsql). The last of its place"""
        place = place_check(target)
        writer = self.writer()
        group_by_id = self._group_by_id()
        name = (name or '').strip() or name_default('Group', [one.get('name') for one in group_by_id.values()])
        group_id = id_new()
        group_by_id[group_id] = {'name': name, 'description': description or '', 'timeCreated': time_now(), 'target': place,
                                 'rank': self._rank_last(place, None, self._query_by_id(), group_by_id)}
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
        """a group removed: what it holds stays, in no group, the last of its place in the order it had"""
        group = self.group_get(group_id)
        group_by_id, query_by_id, tsql_by_id = self._group_by_id(), self._query_by_id(), self._tsql_by_id()
        inside_list = [key for key, _ in self._sibling_list(group['target'], group_id, query_by_id, group_by_id, tsql_by_id)]
        group_by_id.pop(group_id)

        def holder_of(key: str) -> tuple:
            kind, _, item_id = key.partition(':')
            return (tsql_by_id if kind == 'tsql' else query_by_id), item_id
        for key in inside_list:
            holder, item_id = holder_of(key)
            holder[item_id] = {**holder[item_id], 'group': None, 'rank': ''}
        rank = self._rank_last(group['target'], None, query_by_id, group_by_id, tsql_by_id=tsql_by_id)
        for key in inside_list:
            holder, item_id = holder_of(key)
            holder[item_id] = {**holder[item_id], 'rank': rank}
            rank = rank_between(rank, '')
        self._entry_write(self.writer(), query_by_id=query_by_id, group_by_id=group_by_id, tsql_by_id=tsql_by_id)

    # ---------- the order of a tree
    def tree_move(self, key: str, parent: Optional[str] = None, before: Optional[str] = None, after: Optional[str] = None) -> dict:
        """a query, a T-SQL text or a group put at a place of its tree (doc/s2f_impl_query.md#the-tree-of-a-conversion).

            key      query:{id} | tsql:{id} | group:{id}: what is moved
            parent   group:{id}: the group a query or a text is put in; None: among the groups and the things in no group
            before   the key of what it then stands right before, at that place
            after    the key of what it then stands right after (when no before is given)
                     neither: it is the last there

        Only its own rank changes (and, of a query or a text, its group). A group stands among the groups
        of its place only, a query in a group of its conversion, a text in a group of the texts"""
        kind, _, item_id = str(key or '').partition(':')
        query_by_id, group_by_id, tsql_by_id = self._query_by_id(), self._group_by_id(), self._tsql_by_id()
        group_target_by_id = self._group_target_by_id()
        if kind == 'query' and item_id in query_by_id:
            place = query_by_id[item_id].get('target') or TARGET_LIST[0]
        elif kind == 'tsql' and item_id in tsql_by_id:
            place = TSQL
        elif kind == 'group' and item_id in group_by_id:
            place = group_target_by_id[item_id]
        else:
            raise not_found(f'nothing in the tree is called {key}')
        group = None
        if parent:
            parent_kind, _, group = str(parent).partition(':')
            if parent_kind != 'group' or group not in group_by_id:
                raise not_found(f'no group {parent}')
            if kind == 'group':
                raise invalid('a group stands among the groups of its place, not in another group')
            if group_target_by_id[group] != place:
                held = 'the T-SQL texts' if group_target_by_id[group] == TSQL else f'queries written as {group_target_by_id[group]}'
                own = 'a T-SQL text stands in a group of the T-SQL texts' if kind == 'tsql' else 'a query stands in a group of its own conversion'
                raise invalid(f'the group {group_by_id[group].get("name") or group} holds {held}: {own}')
        # the things at that place without the one moved, each with a rank: those that had none are given theirs now
        sibling_list = [one for one in self._sibling_list(place, group, query_by_id, group_by_id, tsql_by_id) if one[0] != key]
        rank_list = rank_list_fill(info.get('rank') for _, info in sibling_list)
        key_list = [one for one, _ in sibling_list]
        holder_of = {'query': query_by_id, 'group': group_by_id, 'tsql': tsql_by_id}
        for one, rank in zip(key_list, rank_list):
            one_kind, _, one_id = one.partition(':')
            holder = holder_of[one_kind]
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
        if kind == 'group':
            group_by_id[item_id] = {**group_by_id[item_id], 'target': place, 'rank': rank}
        else:
            holder_of[kind][item_id] = {**holder_of[kind][item_id], 'group': group, 'rank': rank}
        self._entry_write(self.writer(), query_by_id=query_by_id, group_by_id=group_by_id, tsql_by_id=tsql_by_id)
        return {'key': key, 'parent': f'group:{group}' if group else None, 'rank': rank}
