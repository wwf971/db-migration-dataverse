"""The database as a resource of the framework (doc/dmt_core_resource.md#one-api): what was read of it answered as
items, each of a type, so whatever takes a table scan result, an option set scan result or a scope finds it by type.
It keeps its data its own way (dmt/schema/database_object.py, dmt/scope/scope_store.py): this is what it answers.
What was done on it (its scans) is what Activity keeps of it (core_activity.py).

    item id                    type
    canvas.{id}                dmt.table-scan/1 (the canvas of a scan of tables) | dmt.canvas/1 (any other canvas)
    table-list                 dmt.table-name-list/1
    choice-list                dmt.option-set-scan/1
    scope.{id}                 dmt.table-scope/1 | dmt.option-set-scope/1
"""
from __future__ import annotations

from typing import Any, List, Optional

from dmt.core.error import not_found
from dmt.kind.kind_resource import Resource, kind_implement
from dmt.util.fileio import hash_data

TABLE_SCAN_ACTION_LIST = ['scan-all', 'scan-custom', 'scan-system', 'scan-intersect', 'scan-plan']
TYPE_TABLE_SCAN, TYPE_CANVAS = 'dmt.table-scan/1', 'dmt.canvas/1'
TYPE_TABLE_NAME_LIST, TYPE_OPTION_SET_SCAN = 'dmt.table-name-list/1', 'dmt.option-set-scan/1'
TYPE_TABLE_SCOPE, TYPE_OPTION_SET_SCOPE = 'dmt.table-scope/1', 'dmt.option-set-scope/1'
# an item made before the framework kept how items came to be
ORIGIN_BEFORE = {'by': 'before'}


@kind_implement('database')
class DatabaseResource(Resource):
    def __init__(self, project, resource_id: str):
        super().__init__(project, resource_id)
        from dmt.schema.database_object import DatabaseObject
        self.known = DatabaseObject(project, resource_id)
        self._made = None

    @classmethod
    def resource_list(cls, project, kind: dict) -> List[dict]:
        from dmt.core.resource import DatabaseStore
        return [{'kind': kind['id'], 'id': one['id'], 'name': one.get('name') or one['id']} for one in DatabaseStore(project).list()]

    @property
    def name(self) -> str:
        return self.known.database.get('name') or self.id

    def _hash_of(self, key: str) -> str:
        try:
            return next((one.get('hash') or '' for one in self.known.item_version_list(key) if one.get('isHead')), '')
        except Exception:  # noqa: BLE001
            return ''

    def _scope_list(self) -> List[dict]:
        from dmt.scope.scope_store import ScopeStore
        try:
            return ScopeStore(self.project, self.id).list()
        except Exception:  # noqa: BLE001
            return []

    def item_list(self, type_ref: Optional[str] = None) -> List[dict]:
        out: List[dict] = []
        if not type_ref or type_ref in (TYPE_TABLE_SCAN, TYPE_CANVAS):
            for one in self.known.canvas_summary_list():
                is_scan = one.get('origin') == 'action' and one.get('action') in TABLE_SCAN_ACTION_LIST
                said = TYPE_TABLE_SCAN if is_scan else TYPE_CANVAS
                if type_ref and said != type_ref:
                    continue
                key = f'canvas.{one["id"]}'
                # what a scan made says the run that last made it (as long as Activity keeps it); a canvas of a person, a person
                out.append({'id': key, 'type': said, 'name': one.get('name') or one['id'], 'time': one.get('time') or one.get('timeCreated') or '', 'origin': self._origin_of(key, one.get('origin') == 'action'),
                            'hash': self._hash_of(key), 'summary': {'tableCount': one.get('tableCount'), 'choiceCount': one.get('choiceCount')}})
        for kind, said, label in (('table-list', TYPE_TABLE_NAME_LIST, 'Table names'), ('choice-list', TYPE_OPTION_SET_SCAN, 'Option sets')):
            if type_ref and type_ref != said:
                continue
            summary = self.known.name_list_summary(kind)
            if summary.get('time'):
                # of the option sets, what the head was scanned with (global only or with the local ones, with their columns or not)
                scan = next((one.get('scan') for one in self.item_version_list(kind) if one['isHead']), None) if kind == 'choice-list' else None
                out.append({'id': kind, 'type': said, 'name': label, 'time': summary['time'], 'origin': self._origin_of(kind, True), 'hash': self._hash_of(kind),
                            'summary': {'count': summary.get('count'), **({'scan': scan} if scan else {})}})
        if not type_ref or type_ref in (TYPE_TABLE_SCOPE, TYPE_OPTION_SET_SCOPE):
            for one in self._scope_list():
                said = TYPE_TABLE_SCOPE if one.get('type') == 'table' else TYPE_OPTION_SET_SCOPE
                if type_ref and said != type_ref:
                    continue
                out.append({'id': f'scope.{one["id"]}', 'type': said, 'name': one.get('name') or one['id'], 'time': one.get('timeCreated') or '',
                            'origin': {'by': 'copy', 'from': one['from']} if isinstance(one.get('from'), dict) and one['from'].get('holder') else {'by': 'person'},
                            'summary': {'itemCount': one.get('itemCount')}})
        return out

    def item_version_list(self, item_id: str) -> List[dict]:
        """a scan result is still a version of the item of its scan: each version, the newest first; of the option
        sets, with what each was scanned with (scan: { scope, columns })"""
        if not (item_id.startswith('canvas.') or item_id in ('table-list', 'choice-list')):
            return []
        try:
            found = self.known.item_version_list(item_id)
        except Exception:  # noqa: BLE001
            return []
        out = []
        for one in found:
            said = {'version': one['versionId'], 'time': one.get('time') or '', 'isHead': bool(one.get('isHead'))}
            if item_id == 'choice-list':
                from dmt.schema.database_object import choice_scan_param_of_note
                # a version saved before a scan said its parameters: the global sets, without their columns
                said['scan'] = choice_scan_param_of_note(one.get('note') or '') or {'scope': 'global', 'columns': False}
            out.append(said)
        # a time is written to the hundredth of a second: two versions saved within one are told apart by their ids
        return sorted(out, key=lambda one: (one['time'], one['version']), reverse=True)

    def item_read(self, item_id: str, version: str = '') -> Any:
        if item_id.startswith('scope.'):
            from dmt.scope.scope_store import ScopeStore
            return ScopeStore(self.project, self.id).get(item_id[len('scope.'):])
        if item_id.startswith('canvas.') or item_id in ('table-list', 'choice-list'):
            # a scan result is still a version of the canvas of its scan: a reference may name one
            if version and not self.item_version_has(item_id, version):
                raise not_found(f'{self.name} keeps no version {version} of {item_id} any more')
            data = self.known.item_data_of(item_id, version or None)
            if data is None:
                raise not_found(f'{self.name} holds no {item_id}')
            return data
        raise not_found(f'{self.name} holds no item {item_id}')

    def item_find(self, item_id: str) -> Optional[dict]:
        found = next((one for one in self.item_list() if one['id'] == item_id), None)
        if found and not found.get('hash'):
            # an item without versions of its own: its content says whether it changed
            found = {**found, 'hash': hash_data(self.item_read(item_id))}
        return found

    # ---------- what was done: the requests of Activity sent to it

    @staticmethod
    def _item_made(request: dict, reply: dict) -> List[str]:
        """the item a scan gave: the canvas its reply links to, else the name list of its action"""
        out = []
        for block in reply.get('content') or []:
            path = str(((block or {}).get('data') or {}).get('path') or '') if isinstance(block, dict) and block.get('name') == 'resource-link' else ''
            part = path.split('/')
            if len(part) == 5 and part[1] == 'database' and part[3] == 'canvas':
                out.append(f'canvas.{part[4]}')
        action = str((request.get('param') or {}).get('action') or '')
        if not out and request.get('kind') == 'database.scan' and action in ('scan-table-list', 'scan-choice-list'):
            out.append('table-list' if action == 'scan-table-list' else 'choice-list')
        return out

    @staticmethod
    def _label_of(request: dict) -> str:
        """a scan is named as its own menu names it (Scan: every table)"""
        from dmt.schema.database_object import SCAN_ACTION_BY_ID
        action = SCAN_ACTION_BY_ID.get(str((request.get('param') or {}).get('action') or '')) if request.get('kind') == 'database.scan' else None
        return str((action or {}).get('label') or '')

    def _made_by(self) -> dict:
        """the run that last gave each item of the database, as Activity keeps it: { item id: execution id }"""
        if self._made is None:
            from dmt.kind.core_activity import activity_made_by
            try:
                self._made = activity_made_by(self.project, f'/database/{self.id}', self._item_made)
            except Exception:  # noqa: BLE001
                self._made = {}
        return self._made

    def _origin_of(self, item_id: str, is_scan: bool) -> dict:
        made = self._made_by().get(item_id) if is_scan else None
        return {'by': 'execution', 'execution': made, 'output': 'result'} if made else (ORIGIN_BEFORE if is_scan else {'by': 'person'})

    def execution_list(self) -> List[dict]:
        from dmt.kind.core_activity import activity_execution_list
        return activity_execution_list(self.project, self, f'/database/{self.id}', self._item_made, self._label_of)

    def execution_find(self, execution_id: str) -> Optional[dict]:
        return next((one for one in self.execution_list() if one['id'] == execution_id), None)

    def execution_remove(self, execution_id: str) -> dict:
        from dmt.core.error import refused
        raise refused('what was done on a database is kept by Activity: it goes when the log of Activity is cleared')
