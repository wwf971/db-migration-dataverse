"""The T-SQL texts kept on their own (doc/s2f_impl_tsql.md): a text with versions, which conversions
(the queries kept: a FetchXML query, a C# or a JavaScript program) take their text from instead of
writing it themselves.

    a T-SQL text   one data item of the kind tsql-text of the object of the queries, key tsql.{id}; its
                   versions are the versions of the item, each given a number when it is made (1, 2,
                   3 ...: never given again, whatever is removed). What is said of it as a whole is in
                   the entry (tsqlById: name, description, group, rank, numberByVersion, versionHead)
    bound          a query whose source is { tsql, version }: its text is that version, frozen there

The rules, all of them kept here and refused with the reason (the app only shows them):

    saving         the text of the head is saved in place while no query is bound to it; once one is,
                   the head is frozen and a save is a new version, the next number, the head from then
                   on. A new version can always be asked for
    a version      is removed only when no query is bound to it (and, by the asset layer, never the
                   head, never the only one)
    a text         is removed only when no query is bound to any of its versions
"""
from __future__ import annotations

import os
from typing import List, Optional

from dmt.core.error import invalid, not_found
from dmt.schema.frontend_object_write import _event_add, _hash_of, _item_meta, _lock
from dmt.sql2fetchxml.query_store import KIND_TSQL, PARTITION, TSQL, TSQL_PATH, QueryStore, _tsql_key, tsql_version_path
from dmt.util.fileio import text_write_atomic, yaml_write_atomic
from dmt.util.ids import id_new, name_default, time_now, time_stamp

NAME_WORD = 'T-SQL'


class TsqlStore(QueryStore):
    # ---------- reading
    def _use_by_version(self) -> dict:
        """the queries bound to each version: {(tsql, version): [binding]}"""
        out: dict = {}
        for one in self.binding_list():
            out.setdefault((one['tsql'], one['version']), []).append(one)
        return out

    def tsql_list(self) -> List[dict]:
        """the T-SQL texts, in the order of their tree read top to bottom (the groups and the texts in no
        group by rank, a group's texts where it stands)"""
        use_by_version = self._use_by_version()
        group_target_by_id = self._group_target_by_id()
        tsql_by_id = self._tsql_by_id()
        index = self._tree_index(TSQL, tsql_by_id=tsql_by_id)
        out = [self._tsql_view(tsql_id, info, use_by_version, group_target_by_id) for tsql_id, info in tsql_by_id.items()]
        return sorted(out, key=lambda one: (index.get(f'tsql:{one["id"]}', len(out)), one['id']))

    def _tsql_view(self, tsql_id: str, info: dict, use_by_version: Optional[dict] = None, group_target_by_id: Optional[dict] = None) -> dict:
        use_by_version = self._use_by_version() if use_by_version is None else use_by_version
        group_target_by_id = self._group_target_by_id() if group_target_by_id is None else group_target_by_id
        number_by_version = info.get('numberByVersion') or {}
        head = info.get('versionHead') or ''
        use_count = sum(len(use) for (one, _), use in use_by_version.items() if one == tsql_id)
        return {'id': tsql_id, 'name': info.get('name') or tsql_id, 'description': info.get('description') or '', 'group': self._group_of(info, group_target_by_id, TSQL),
                'rank': info.get('rank') or '', 'timeCreated': info.get('timeCreated'), 'time': info.get('time'), 'versionCount': len(number_by_version),
                'versionHead': head, 'headNumber': int(number_by_version.get(head) or 0), 'useCount': use_count, 'path': f'{TSQL_PATH}/{tsql_id}'}

    def version_view_list(self, tsql_id: str) -> List[dict]:
        """the versions of a text, the latest first: [{ versionId, number, time, note, isHead, path, useList }]"""
        info = self._tsql_info(tsql_id)
        number_by_version = info.get('numberByVersion') or {}
        use_by_version = self._use_by_version()
        out = []
        for one in self.obj.version_list_of(_tsql_key(tsql_id)):
            number = int(number_by_version.get(one['versionId']) or 0)
            use_list = use_by_version.get((tsql_id, one['versionId'])) or []
            out.append({**one, 'number': number, 'path': tsql_version_path(tsql_id, number), 'useList': use_list, 'isFrozen': bool(use_list)})
        return sorted(out, key=lambda one: -one['number'])

    def tsql_get(self, tsql_id: str, version: Optional[str] = None) -> dict:
        """a text with the text of its head, or of the version named (by its id, or v{number}); its versions and who is bound to each"""
        info = self._tsql_info(tsql_id)
        version_list = self.version_view_list(tsql_id)
        head = info.get('versionHead')
        chosen = self._version_find(tsql_id, version) if version else head
        found = next((one for one in version_list if one['versionId'] == chosen), None)
        if not found:
            raise not_found(f'the T-SQL text {info.get("name") or tsql_id} has no version {version}')
        return {**self._tsql_view(tsql_id, info), 'sql': self._tsql_version_text(tsql_id, chosen), 'version': chosen, 'number': found['number'],
                'isFrozen': found['isFrozen'], 'versionList': version_list, 'object': self.obj.ref}

    def _version_find(self, tsql_id: str, version: str) -> str:
        """a version by its id, or by v{number}"""
        info = self._tsql_info(tsql_id)
        number_by_version = info.get('numberByVersion') or {}
        if version in number_by_version:
            return version
        text = str(version)
        number = int(text[1:]) if text[:1] == 'v' and text[1:].isdigit() else None
        found = next((one for one, value in number_by_version.items() if number is not None and int(value) == number), None)
        if not found:
            raise not_found(f'the T-SQL text {info.get("name") or tsql_id} has no version {version}')
        return found

    def _users_said(self, use_list: List[dict]) -> str:
        names = [one['name'] for one in use_list]
        return ', '.join(names[:3]) + (f' and {len(names) - 3} more' if len(names) > 3 else '')

    # ---------- writing
    def tsql_create(self, sql: Optional[str] = None, name: str = '', description: str = '', group: Optional[str] = None) -> dict:
        """a T-SQL text, made at once: without a text it holds the first example of a program, without a
        name the next free one (T-SQL 1, T-SQL 2 ...). Its first version is version 1, its head"""
        if sql is None:
            from dmt.sql2fetchxml.example import example_list
            sql = (example_list('csharp') or [{'sql': ''}])[0]['sql']
        if not isinstance(sql, str):
            raise invalid('a T-SQL text is a text')
        self._group_check(group)
        writer = self.writer()
        tsql_by_id = self._tsql_by_id()
        name = (name or '').strip() or name_default(NAME_WORD, [one.get('name') for one in tsql_by_id.values()])
        tsql_id = id_new()
        writer.asset_create(KIND_TSQL, _tsql_key(tsql_id), sql, lang='sql', name=name, path_list=[f'/tsql/{tsql_id}'], partition=PARTITION, group_path='tsql', note='made')
        self._reload()
        head = self.obj.version_list_of(_tsql_key(tsql_id))[0]['versionId']
        now = time_now()
        tsql_by_id[tsql_id] = {'name': name, 'description': description or '', 'group': group or None, 'timeCreated': now, 'time': now,
                               'numberByVersion': {head: 1}, 'numberNext': 2, 'versionHead': head,
                               'rank': self._rank_last(TSQL, group or None, self._query_by_id(), self._group_by_id(), tsql_by_id=tsql_by_id)}
        self._entry_write(writer, tsql_by_id=tsql_by_id)
        return self.tsql_get(tsql_id)

    def _group_check(self, group: Optional[str]) -> None:
        if not group:
            return
        if group not in self._group_by_id():
            raise not_found(f'no group {group}')
        if self._group_target_by_id()[group] != TSQL:
            raise invalid(f'the group {self._group_by_id()[group].get("name") or group} holds queries: a T-SQL text stands in a group of the T-SQL texts')

    def tsql_update(self, tsql_id: str, patch: dict) -> dict:
        """what is said of a text as a whole: name, description, group. Its text is saved with tsql_save"""
        info = dict(self._tsql_info(tsql_id))
        unknown = set(patch) - {'name', 'description', 'group'}
        if unknown:
            raise invalid(f'a T-SQL text has no {", ".join(sorted(unknown))}' + (': its text is saved as a version (tsql/save)' if 'sql' in unknown else ''))
        writer = self.writer()
        if 'name' in patch:
            name = str(patch['name'] or '').strip()
            if not name:
                raise invalid('a name is not empty')
            info['name'] = name
            writer.asset_meta_set(_tsql_key(tsql_id), name=name)
        if 'description' in patch:
            info['description'] = str(patch['description'] or '')
        if 'group' in patch:
            self._group_check(patch['group'])
            if (patch['group'] or None) != self._group_of(info, self._group_target_by_id(), TSQL):
                info['group'] = patch['group'] or None
                info['rank'] = self._rank_last(TSQL, info['group'], self._query_by_id(), self._group_by_id(), f'tsql:{tsql_id}')
        tsql_by_id = self._tsql_by_id()
        tsql_by_id[tsql_id] = info
        self._entry_write(writer, tsql_by_id=tsql_by_id)
        return self.tsql_get(tsql_id)

    def tsql_save(self, tsql_id: str, sql: str, is_new_version: bool = False, note: str = '') -> dict:
        """the text saved. In place, on the head, while no query is bound to it; as a new version (the next
        number, the head from then on) when one asks for it, and only so once the head is frozen.
        Answers the text with saved: 'in-place' | 'version' | 'unchanged'"""
        if not isinstance(sql, str):
            raise invalid('a T-SQL text is a text')
        info = dict(self._tsql_info(tsql_id))
        head = info.get('versionHead')
        use_list = self._use_by_version().get((tsql_id, head)) or []
        if not is_new_version and use_list:
            raise invalid(f'version {self._version_number_of(info, head)} of {info.get("name") or tsql_id} is used by {self._users_said(use_list)}: it is frozen. '
                          f'Save the text as version {info.get("numberNext") or 2}')
        writer = self.writer()
        if sql == self._tsql_version_text(tsql_id, head):
            return {**self.tsql_get(tsql_id), 'saved': 'unchanged'}
        if is_new_version:
            version = writer.asset_update(_tsql_key(tsql_id), sql, str(note or ''))
            number = int(info.get('numberNext') or 2)
            info['numberByVersion'] = {**(info.get('numberByVersion') or {}), version['versionId']: number}
            info['numberNext'] = number + 1
            info['versionHead'] = version['versionId']
            saved = 'version'
        else:
            self._head_write_in_place(tsql_id, sql, note)
            saved = 'in-place'
        info['time'] = time_now()
        tsql_by_id = self._tsql_by_id()
        tsql_by_id[tsql_id] = info
        self._entry_write(writer, tsql_by_id=tsql_by_id)
        return {**self.tsql_get(tsql_id), 'saved': saved}

    def _head_write_in_place(self, tsql_id: str, sql: str, note: str) -> None:
        """the head rewritten where it is, as the asset layer rewrites an item in place (updateInPlace):
        its hash, size and time follow; a note given replaces its note"""
        folder = self._tsql_meta(tsql_id)['dir']
        with _lock:
            meta = _item_meta(folder)
            head = meta.get('versionIdHead')
            text_write_atomic(os.path.join(folder, f'{head}.{meta.get("fileExt") or "sql"}'), sql)
            for version in meta.get('versionList') or []:
                if version.get('versionId') == head:
                    version.update({'size': len(sql.encode('utf-8')), 'hash': _hash_of(sql), 'time': time_stamp(), **({'note': note} if note else {})})
            _event_add(meta, {'eventType': 'updateInPlace', 'time': time_stamp(), 'versionId': head})
            yaml_write_atomic(os.path.join(folder, 'item.yaml'), meta)
        self._reload()

    def tsql_head_set(self, tsql_id: str, version: str) -> dict:
        """the head moved to one of the versions: the text a new save starts from (a frozen one is saved as a new version)"""
        info = dict(self._tsql_info(tsql_id))
        chosen = self._version_find(tsql_id, version)
        writer = self.writer()
        writer.asset_head_set(_tsql_key(tsql_id), chosen)
        info['versionHead'] = chosen
        tsql_by_id = self._tsql_by_id()
        tsql_by_id[tsql_id] = info
        self._entry_write(writer, tsql_by_id=tsql_by_id)
        return self.tsql_get(tsql_id)

    def tsql_version_remove(self, tsql_id: str, version: str) -> dict:
        """a version removed for good, only when no query is bound to it; never the head, never the only one"""
        info = dict(self._tsql_info(tsql_id))
        chosen = self._version_find(tsql_id, version)
        use_list = self._use_by_version().get((tsql_id, chosen)) or []
        if use_list:
            raise invalid(f'version {self._version_number_of(info, chosen)} of {info.get("name") or tsql_id} is used by {self._users_said(use_list)}: '
                          'a version is removed only when no conversion is bound to it')
        writer = self.writer()
        writer.asset_version_remove(_tsql_key(tsql_id), chosen)
        info['numberByVersion'] = {key: value for key, value in (info.get('numberByVersion') or {}).items() if key != chosen}
        tsql_by_id = self._tsql_by_id()
        tsql_by_id[tsql_id] = info
        self._entry_write(writer, tsql_by_id=tsql_by_id)
        return self.tsql_get(tsql_id)

    def tsql_remove(self, tsql_id: str) -> None:
        """a text removed, only when no query is bound to any of its versions"""
        info = self._tsql_info(tsql_id)
        use_list = [one for one in self.binding_list() if one['tsql'] == tsql_id]
        if use_list:
            raise invalid(f'{info.get("name") or tsql_id} is used by {self._users_said(use_list)}: a T-SQL text is removed only when no conversion is bound to any of its versions')
        writer = self.writer()
        if self.obj.record_of(_tsql_key(tsql_id)):
            writer.asset_remove(_tsql_key(tsql_id))
        tsql_by_id = self._tsql_by_id()
        tsql_by_id.pop(tsql_id, None)
        self._entry_write(writer, tsql_by_id=tsql_by_id)

    def tsql_from_query(self, query_id: str, name: str = '') -> dict:
        """the text of a query kept as a T-SQL text of its own (version 1), the query bound to it: made at once"""
        query = self.query_get(query_id)
        if query['source']:
            raise invalid(f'the query {query["name"]} takes its text from {query["source"]["name"]} already')
        made = self.tsql_create(query['sql'], name=name or '')
        self.query_update(query_id, {'source': {'tsql': made['id'], 'version': made['versionHead']}})
        return self.tsql_get(made['id'])
