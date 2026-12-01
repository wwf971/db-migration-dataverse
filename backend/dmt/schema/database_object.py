"""The readings of a database (doc/dmt_core_database.md#readings): everything the tool read from a
database, kept as data items of the workspace object (dmt/core/workspace_object.py), under the key of
the database ({db}.table-list, {db}.choice-list, {db}.canvas.{id}), in the partition of the database.
The methods here take the keys without the database ({db}. is added): table-list, canvas.{id}.

    table-list     one item: the names of every table (logical, display, entity set ...), no columns.
                   Every reading is a new version, the head the one searched
    choice-list    one item: the option sets with their options; versions likewise, each made with the
                   parameters of its scan (global only or with local ones, with the table columns
                   using each set or not), said at the end of its note: -global-nocols, -all-cols
    canvas         one item per canvas: tables of the database with their columns, option sets and
                   relationships as they were read (a schema in the neutral form), and how they are
                   drawn. A canvas is made by an action (a scan: read-only, made again by running the
                   action again) or by a person (tables added one by one, cards placed by hand).
                   Every reading is a new version, with what changed since the one before

Everything here is what the database was when it was read; the database may have drifted since. So
whatever reads for a canvas reads the database, never another canvas, and a table whose name the
name list still holds may be gone when it is read.

What the tool takes a database to be while nothing names a version is its active reading
(reading_active): every canvas joined at its head, each table as it was read last, the option sets
with those of the head of the option-set list. A plan copies its tables from it
(dmt/plan/plan_table.py): a migration plan and a migration check plan alike.
"""
from __future__ import annotations

import json
import re
import threading
from typing import Callable, Dict, List, Optional

from dmt.core.error import external, invalid, not_found
from dmt.core.project import Project
from dmt.core.resource import DatabaseStore
from dmt.driver.base import DriverError
from dmt.schema.frontend_object import FrontendObject
from dmt.schema.frontend_object_write import ObjectWriter
from dmt.schema.schema_check import schema_diff, schema_diff_count, schema_hash
from dmt.schema.schema_item import SYSTEM_COLUMN_SKIP, choice_item_build, table_item_build
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, SCHEMA_FORMAT, SchemaIndex
from dmt.util.ids import id_new, name_default, time_now

KIND_TABLE_LIST = 'table-list'
KIND_CHOICE_LIST = 'choice-list'
KIND_CANVAS = 'canvas'
NAME_LIST_FORMAT = 'dmt.name-list/1'
CANVAS_FORMAT = 'dmt.canvas/1'
ORIGIN_LIST = ['action', 'user']
CHANGE_KEEP = 30

# what a scan reads, and what it makes: a name list (one item, a new version), or a canvas (one per
# action, a new version each time it is run); productAlso: what it makes besides, every time (the
# option sets are a canvas too), said before it is run. Their names share a prefix, as the actions do
SCAN_ACTION_LIST = [
    {'id': 'scan-table-list', 'label': 'Scan: table names', 'product': KIND_TABLE_LIST,
     'description': 'The names of every table, without their columns: one request. What the search of tables reads.'},
    {'id': 'scan-choice-list', 'label': 'Scan: option sets', 'product': KIND_CHOICE_LIST, 'productAlso': KIND_CANVAS,
     'description': 'Option sets with their values and labels. By default the global ones only, in one request; '
                    'with local ones, or with the table columns using each set, every table is read (may take several minutes).',
     'paramChoiceList': [
         {'param': {'scope': 'global', 'columns': False}, 'label': 'Global only, without table columns'},
         {'param': {'scope': 'global', 'columns': True}, 'label': 'Global only, with table columns'},
         {'param': {'scope': 'all', 'columns': False}, 'label': 'Global and local, without table columns'},
         {'param': {'scope': 'all', 'columns': True}, 'label': 'Global and local, with table columns'},
     ]},
    {'id': 'scan-all', 'label': 'Scan: every table', 'product': KIND_CANVAS,
     'description': 'The whole schema: every table with its columns, its local option sets, the global ones, the N:N relationships. Takes long on a real database.'},
    {'id': 'scan-custom', 'label': 'Scan: custom tables', 'product': KIND_CANVAS,
     'description': 'The tables made for this organization (not the system\'s, not the intersect tables).'},
    {'id': 'scan-system', 'label': 'Scan: system tables', 'product': KIND_CANVAS,
     'description': 'The tables the platform brings (systemuser, team, businessunit ...).'},
    {'id': 'scan-intersect', 'label': 'Scan: N:N relationship tables', 'product': KIND_CANVAS,
     'description': 'The intersect tables of the many-to-many relationships.'},
    {'id': 'scan-plan', 'label': 'Scan: tables of the migration plans', 'product': KIND_CANVAS,
     'description': 'The tables the migration plans of the workspace hold of this database, and those their lookups refer to.'},
]
SCAN_ACTION_BY_ID = {one['id']: one for one in SCAN_ACTION_LIST}
NAME_LIST_LABEL_BY_KIND = {KIND_TABLE_LIST: 'Table names', KIND_CHOICE_LIST: 'Option sets'}
CHOICE_LIST_KIND_SET = {KIND_CHOICE_LIST}
LIST_SCAN_READER: Dict[str, Callable] = {}
# the canvases that hold every option set read, used by a column of theirs or not
CHOICE_ALL_ACTION_SET = {'scan-all', 'scan-choice-list'}


CHOICE_SCAN_DEFAULT = {'scope': 'global', 'columns': False}
_CHOICE_SCAN_TAG = re.compile(r'-(global|all)-(cols|nocols)$')


def choice_scan_param(param: Optional[dict]) -> dict:
    """the parameters of an option-set scan: { scope: global | all, columns: whether the table columns
    using each set are recorded }, checked, the defaults for what is not given"""
    if param is None:
        param = {}
    if not isinstance(param, dict) or set(param) - set(CHOICE_SCAN_DEFAULT):
        raise invalid('the parameters of an option-set scan are scope (global, all) and columns (true, false)')
    out = {**CHOICE_SCAN_DEFAULT, **param}
    if out['scope'] not in ('global', 'all') or not isinstance(out['columns'], bool):
        raise invalid('the parameters of an option-set scan are scope (global, all) and columns (true, false)')
    return out


def choice_scan_tag(param: dict) -> str:
    """the parameters of an option-set scan at the end of the note of its version: -all-cols"""
    return f'-{param["scope"]}-{"cols" if param["columns"] else "nocols"}'


def choice_scan_param_of_note(note: str) -> Optional[dict]:
    found = _CHOICE_SCAN_TAG.search(str(note or '').strip())
    return {'scope': found.group(1), 'columns': found.group(2) == 'cols'} if found else None


def register_list_kind(kind: str, item_label: str, is_choice: bool = False) -> None:
    """a list kind a plugin reads, with no scan of its own (versions saved by an earlier scan)"""
    if kind in NAME_LIST_LABEL_BY_KIND:
        raise ValueError(f'duplicate list kind: {kind}')
    NAME_LIST_LABEL_BY_KIND[kind] = item_label
    if is_choice:
        CHOICE_LIST_KIND_SET.add(kind)


def register_list_scan(action: dict, item_label: str, reader: Callable, is_choice: bool = False) -> None:
    """A plugin's list scan uses the same version store and per-database scan lock."""
    if action['id'] in SCAN_ACTION_BY_ID or action['product'] in NAME_LIST_LABEL_BY_KIND:
        raise ValueError(f'duplicate list scan: {action["id"]}')
    SCAN_ACTION_LIST.append(action)
    SCAN_ACTION_BY_ID[action['id']] = action
    NAME_LIST_LABEL_BY_KIND[action['product']] = item_label
    LIST_SCAN_READER[action['id']] = reader
    if is_choice:
        CHOICE_LIST_KIND_SET.add(action['product'])

# what a scan in progress is at, for whoever watches it: { (project root, database id): { action, done, total, table } }
_progress: Dict[tuple, dict] = {}
_progress_lock = threading.Lock()


def scan_progress_get(project: Project, database_id: str) -> Optional[dict]:
    with _progress_lock:
        found = _progress.get((project.root, database_id))
        return dict(found) if found else None


def _canvas_key(canvas_id: str) -> str:
    return f'canvas.{canvas_id}'


def _json_text(doc: dict) -> str:
    # a large reading (the whole schema of a database, every option set) is written compact
    schema = doc.get('schema') or {}
    is_large = max(len(schema.get('tableList') or doc.get('tableList') or []), len(schema.get('choiceList') or doc.get('choiceList') or [])) > 60
    return json.dumps(doc, ensure_ascii=False, indent=None if is_large else 1, separators=(',', ':') if is_large else None) + '\n'


def _schema_empty() -> dict:
    return {'format': SCHEMA_FORMAT, 'tableList': [], 'choiceList': [], 'relationshipManyToManyList': []}


def _choice_used_set(table_list: List[dict]) -> set:
    return {column['choice'] for table in table_list for column in table.get('columnList') or [] if column.get('choice')}


class DatabaseObject:
    def __init__(self, project: Project, database_id: str):
        self.project = project
        self.database = DatabaseStore(project).get(database_id)
        self.id = self.database['id']
        self.workspace = project.workspace
        # what is read from a database lies in its data folder (real, or the folder of its example instance)
        self.partition = self.database.get('partition') or 'real'
        self.is_example = bool(self.database.get('isExample'))

    # ---------- the workspace object, the keys of this database in it
    @property
    def obj(self) -> Optional[FrontendObject]:
        """the workspace object, or None while nothing was written"""
        return self.workspace.obj

    def writer(self) -> ObjectWriter:
        return self.workspace.writer()

    def _written(self, writer: ObjectWriter) -> None:
        self.workspace.reread(writer)

    def _k(self, key: str) -> str:
        """the key in the workspace object of a key of this database (table-list, canvas.{id})"""
        return f'{self.id}.{key}'

    def _record(self, key: str) -> Optional[dict]:
        return self.obj.record_of(self._k(key)) if self.obj else None

    @property
    def metadata(self) -> dict:
        """what the entry of the workspace object keeps of this database (summaries of its readings)"""
        return dict(((self.workspace.metadata.get('databaseById') or {}).get(self.id)) or {})

    def _meta_set(self, writer: ObjectWriter, patch: dict) -> None:
        mine = self.metadata
        for key, value in patch.items():
            if value is None:
                mine.pop(key, None)
            else:
                mine[key] = value
        by_id = dict(self.workspace.metadata.get('databaseById') or {})
        by_id[self.id] = mine
        writer.entry_set(metadata={'databaseById': by_id})
        self._written(writer)

    def rename(self, name: str) -> None:
        """the readings are named by the key of the database: nothing follows a new name"""
        return None

    def remove(self) -> None:
        """the readings of a database that goes: off the lists, their files stay"""
        self.workspace.remove_prefix(f'{self.id}.')
        by_id = dict(self.workspace.metadata.get('databaseById') or {})
        if by_id.pop(self.id, None) is not None:
            self.workspace.metadata_set({'databaseById': by_id})

    # ---------- reading the database
    def _driver(self):
        from dmt.driver.registry import driver_of_database
        return driver_of_database(self.project, self.id)

    def _source_of(self, driver, who: Optional[dict] = None) -> dict:
        return {'connection': self.database.get('connection'), 'method': driver.method, 'url': driver.connection.get('url'), 'version': (who or {}).get('version')}

    def _live(self, read: Callable):
        """something read from the database now: read(driver) -> value; answers (value, source)"""
        driver = self._driver()
        try:
            who = {}
            try:
                who = driver.who_am_i()
            except DriverError:
                pass
            return read(driver), self._source_of(driver, who)
        except DriverError as error:
            raise external(f'the database {self.database.get("name") or self.id} could not be read: {error.message}')
        finally:
            driver.close()

    # ---------- the name lists
    def _name_list_key(self, kind: str) -> str:
        if kind not in NAME_LIST_LABEL_BY_KIND:
            raise invalid(f'unknown name-list kind: {kind}')
        return kind

    def name_list_get(self, kind: str) -> Optional[dict]:
        """the head of a name list: { time, source, itemList, change }, or None when it was never read"""
        return self.obj.data_of(self._k(self._name_list_key(kind))) if self.obj else None

    def name_list_write(self, kind: str, item_list: List[dict], source: dict, scan: Optional[dict] = None) -> dict:
        """a new version of a name list; an option-set list says with which parameters it was scanned
        (`scan` in the data, its tag at the end of the note of the version)"""
        key = self._name_list_key(kind)
        name_key = 'logical' if kind == KIND_TABLE_LIST else 'name'
        before = self.name_list_get(kind)
        before_set = {one[name_key] for one in (before or {}).get('itemList') or []}
        after_set = {one[name_key] for one in item_list}
        doc = {'format': NAME_LIST_FORMAT, 'kind': kind, 'time': time_now(), 'source': source, 'itemList': item_list,
               'change': {'added': sorted(after_set - before_set), 'removed': sorted(before_set - after_set)} if before else None}
        note = f'read from the database: {len(item_list)}'
        if kind == KIND_CHOICE_LIST:
            scan = choice_scan_param(scan)
            doc['scan'] = scan
            note += f' {choice_scan_tag(scan)}'
        writer = self.writer()
        label = NAME_LIST_LABEL_BY_KIND[kind]
        if writer.obj.record_of(self._k(key)):
            writer.asset_update(self._k(key), _json_text(doc), note=note)
        else:
            writer.asset_create(kind, self._k(key), _json_text(doc), lang='json', name=f'{self.database.get("name") or self.id}: {label}',
                                path_list=[f'/database/{self.id}/{kind}'], partition=self.partition, note=note)
            self._written(writer)
        self._meta_set(writer, {kind: {'time': doc['time'], 'count': len(item_list)}})
        return doc

    def name_list_summary(self, kind: str) -> dict:
        """{ time, count, versionCount } of a name list; time None when it was never read"""
        meta = self.metadata.get(kind) or {}
        version_count = len(self.obj.version_list_of(self._k(kind))) if self.obj and meta else 0
        return {'time': meta.get('time'), 'count': meta.get('count') or 0, 'versionCount': version_count}

    def table_name_by_logical(self) -> Dict[str, str]:
        return {one['logical']: one.get('name') or '' for one in (self.name_list_get(KIND_TABLE_LIST) or {}).get('itemList') or []}

    # ---------- canvases
    def canvas_summary_list(self) -> List[dict]:
        """the canvases as a list shows them, without reading what they hold"""
        by_id = self.metadata.get('canvasById') or {}
        # an example because its database lies in the partition example
        out = [{'id': canvas_id, 'database': self.id, **summary, 'isExample': self.is_example} for canvas_id, summary in by_id.items()]
        return sorted(out, key=lambda one: (one.get('origin') != 'action', one.get('timeCreated') or ''))

    def canvas_doc(self, canvas_id: str) -> dict:
        doc = self.obj.data_of(self._k(_canvas_key(canvas_id))) if self.obj else None
        if not doc:
            raise not_found(f'the database {self.database.get("name") or self.id} has no canvas {canvas_id}')
        return doc

    def _canvas_write(self, doc: dict, note: str) -> dict:
        """a canvas written: a new version of its item (the item, for a new one), its line in the entry"""
        doc = {**doc, 'format': CANVAS_FORMAT}
        key = self._k(_canvas_key(doc['id']))
        writer = self.writer()
        text = _json_text(doc)
        if writer.obj.record_of(key):
            writer.asset_update(key, text, note=note)
            if (writer.obj.record_of(key) or {}).get('name') != doc['name']:
                writer.asset_meta_set(key, name=doc['name'])
        else:
            writer.asset_create(KIND_CANVAS, key, text, lang='json', name=doc['name'], path_list=[f'/database/{self.id}/canvas/{doc["id"]}'], partition=self.partition, note=note)
        self._written(writer)
        by_id = dict(self.metadata.get('canvasById') or {})
        by_id[doc['id']] = self._canvas_summary(doc, len(writer.obj.version_list_of(key)))
        self._meta_set(writer, {'canvasById': by_id})
        return doc

    @staticmethod
    def _canvas_summary(doc: dict, version_count: int) -> dict:
        """what the entry of the object keeps of a canvas, for a list of them"""
        schema = doc.get('schema') or {}
        return {'name': doc['name'], 'description': doc.get('description') or '', 'origin': doc['origin'], 'action': doc.get('action'),
                'time': doc.get('time'), 'timeCreated': doc.get('timeCreated'), 'tableCount': len(schema.get('tableList') or []),
                'choiceCount': len(schema.get('choiceList') or []), 'versionCount': version_count}

    # ---------- the versions of a data item: the table names, the option sets, a canvas
    def _item_key(self, key: str) -> str:
        if not self._record(key):
            raise not_found(f'the database {self.database.get("name") or self.id} has no data item {key}')
        return key

    def item_version_list(self, key: str) -> List[dict]:
        """the versions of a data item, the head first in time order: [{ versionId, time, note, size, hash, isHead }]"""
        return self.obj.version_list_of(self._k(self._item_key(key)))

    def item_detail(self, key: str, version_id: Optional[str] = None, preview_max: int = 6000) -> dict:
        """a data item as the asset layer keeps it: its record, its item file (language, times, head,
        events), its versions, and the start of the data of one version (the head without one)"""
        import os
        from dmt.util.fileio import text_read, yaml_read
        record = self._record(self._item_key(key))
        folder = self.obj.item_dir_of(record['itemId'])
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}
        chosen = version_id or meta.get('versionIdHead')
        file = os.path.join(folder, f'{chosen}.{meta.get("fileExt") or "yaml"}')
        if not os.path.isfile(file):
            raise not_found(f'the data item {key} has no version {chosen}')
        size = os.path.getsize(file)
        with open(file, 'r', encoding='utf-8') as f:
            preview = f.read(preview_max)
        return {'key': key, 'kind': record.get('kind'), 'name': record.get('name') or '', 'pathList': record.get('pathList') or [], 'itemId': record['itemId'],
                'object': self.obj.ref, 'objectName': self.obj.name, 'partition': record.get('partition') or '', 'dir': os.path.relpath(folder, self.project.root),
                'lang': meta.get('lang'), 'timeCreated': meta.get('timeCreated'), 'versionIdHead': meta.get('versionIdHead'), 'isLocked': bool(meta.get('isLocked')),
                'versionList': self.obj.version_list_of(self._k(key)), 'eventList': list(reversed(meta.get('eventList') or []))[:30],
                'version': chosen, 'dataSize': size, 'dataPreview': preview, 'isDataCut': size > len(preview.encode('utf-8'))}

    def item_data_of(self, key: str, version_id: Optional[str] = None):
        """the data of one version of a data item, parsed (the head without one): what an export or a
        freeze reads, naming the version it read"""
        import os
        from dmt.util.fileio import yaml_read
        record = self._record(self._item_key(key))
        folder = self.obj.item_dir_of(record['itemId'])
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) or {}
        chosen = version_id or meta.get('versionIdHead')
        file = os.path.join(folder, f'{chosen}.{meta.get("fileExt") or "yaml"}')
        if not os.path.isfile(file):
            raise not_found(f'the data item {key} has no version {chosen}')
        with open(file, 'r', encoding='utf-8') as f:
            text = f.read()
        return json.loads(text) if file.endswith('.json') else yaml_read(file, None)

    def _item_summary_refresh(self, writer: ObjectWriter, key: str) -> None:
        """what the entry keeps of an item, read again from its head: after the head moved or a version left"""
        self._written(writer)
        doc = self.obj.data_of(self._k(key)) or {}
        count = len(self.obj.version_list_of(self._k(key)))
        if key in NAME_LIST_LABEL_BY_KIND:
            self._meta_set(writer, {key: {'time': doc.get('time'), 'count': len(doc.get('itemList') or [])}})
        else:
            by_id = dict(self.metadata.get('canvasById') or {})
            by_id[doc['id']] = self._canvas_summary(doc, count)
            if (writer.obj.record_of(self._k(key)) or {}).get('name') != doc['name']:
                writer.asset_meta_set(self._k(key), name=doc['name'])
            self._meta_set(writer, {'canvasById': by_id})

    def summary_rebuild(self) -> None:
        """what the entry keeps of this database (its name lists, its canvases) made again from the heads
        of its items: after its items were written by something else than a reading (a file imported or
        opened as External, dmt/file/file_import.py)"""
        writer = self.writer()
        self._meta_set(writer, {KIND_TABLE_LIST: None, KIND_CHOICE_LIST: None, 'canvasById': None})
        for kind in (KIND_TABLE_LIST, KIND_CHOICE_LIST):
            if self._record(kind):
                self._item_summary_refresh(writer, kind)
        prefix = self._k('canvas.')
        for record in list(self.workspace.records(KIND_CANVAS)):
            if record['key'].startswith(prefix):
                self._item_summary_refresh(writer, record['key'][len(self.id) + 1:])

    def item_head_set(self, key: str, version_id: str) -> List[dict]:
        """the head of a data item moved to one of its versions: what is searched, drawn and planned
        against from now on. A later reading is a version made from it"""
        writer = self.writer()
        writer.asset_head_set(self._k(self._item_key(key)), version_id)
        self._item_summary_refresh(writer, key)
        return self.item_version_list(key)

    def item_version_remove(self, key: str, version_id: str) -> List[dict]:
        """a version of a data item removed for good (never its head, never its only one)"""
        writer = self.writer()
        writer.asset_version_remove(self._k(self._item_key(key)), version_id)
        self._item_summary_refresh(writer, key)
        return self.item_version_list(key)

    def canvas_create(self, name: str = '', description: str = '', table_list: Optional[List[str]] = None) -> dict:
        """a canvas of a person: empty, or with tables read now; in the data folder of its database"""
        name = (name or '').strip() or name_default('Canvas', [one.get('name') for one in self.canvas_summary_list()])
        now = time_now()
        doc = {'id': id_new(), 'name': name, 'description': description, 'origin': 'user', 'action': None, 'time': None, 'timeCreated': now, 'source': None,
               'schema': _schema_empty(), 'tableTime': {}, 'diagram': None, 'isSystemColumnShown': False, 'changeList': []}
        if table_list:
            doc = self._table_merge(doc, list(dict.fromkeys(table_list)))
        return {**self._canvas_write(doc, 'made'), 'isExample': self.is_example}

    def canvas_update(self, canvas_id: str, patch: dict) -> dict:
        doc = dict(self.canvas_doc(canvas_id))
        for key in ('name', 'description', 'isSystemColumnShown'):
            if patch.get(key) is not None:
                doc[key] = patch[key]
        if not str(doc.get('name') or '').strip():
            raise invalid('a canvas has a name')
        return self._canvas_write(doc, 'named')

    def canvas_remove(self, canvas_id: str) -> None:
        self.canvas_doc(canvas_id)
        writer = self.writer()
        writer.asset_remove(self._k(_canvas_key(canvas_id)))
        self._written(writer)
        by_id = dict(self.metadata.get('canvasById') or {})
        by_id.pop(canvas_id, None)
        self._meta_set(writer, {'canvasById': by_id})

    def canvas_duplicate(self, canvas_id: str, name: str = '') -> dict:
        """a copy a person may change: of a canvas of their own, or of what a scan made"""
        doc = self.canvas_doc(canvas_id)
        name = (name or '').strip() or f'{doc.get("name") or canvas_id} (copy)'
        copy = {**doc, 'id': id_new(), 'name': name, 'origin': 'user', 'action': None, 'timeCreated': time_now(), 'changeList': []}
        copy.pop('isExample', None)
        return self._canvas_write(copy, f'copied from {doc.get("name") or canvas_id}')

    def canvas_user_require(self, canvas_id: str) -> dict:
        doc = self.canvas_doc(canvas_id)
        if doc.get('origin') != 'user':
            raise invalid(f'{doc.get("name")} was made by the action {doc.get("action")} and is not changed by hand: run the action again, or duplicate it')
        return dict(doc)

    def _table_merge(self, doc: dict, logical_list: List[str]) -> dict:
        """tables read from the database now and put into a canvas, with the option sets their columns
        use and the relationships naming them; a table the database no longer has is refused"""
        if not logical_list:
            return doc
        schema, source = self._live(lambda driver: driver.schema_read(table_filter=logical_list))
        found = {table['logical'] for table in schema.get('tableList') or []}
        gone = [logical for logical in logical_list if logical not in found]
        if gone:
            raise not_found(f'the database has no table {", ".join(gone)} (any more): read the table names again')
        now = time_now()
        old = doc.get('schema') or _schema_empty()
        table_by = {table['logical']: table for table in old.get('tableList') or []}
        table_by.update({table['logical']: table for table in schema['tableList']})
        choice_by = {choice['name']: choice for choice in old.get('choiceList') or []}
        choice_by.update({choice['name']: choice for choice in schema.get('choiceList') or []})
        many_by = {rel['schema']: rel for rel in old.get('relationshipManyToManyList') or []}
        many_by.update({rel['schema']: rel for rel in schema.get('relationshipManyToManyList') or []})
        return {**doc, 'time': now, 'source': source, 'schema': self._schema_tidy(list(table_by.values()), choice_by, many_by),
                'tableTime': {**(doc.get('tableTime') or {}), **{logical: now for logical in found}}}

    @staticmethod
    def _schema_tidy(table_list: List[dict], choice_by: Dict[str, dict], many_by: Dict[str, dict], is_choice_all: bool = False) -> dict:
        """a schema of these tables: the option sets they use (every one given, for a whole scan), the
        relationships between them"""
        used = _choice_used_set(table_list)
        logical_set = {table['logical'] for table in table_list}
        return {'format': SCHEMA_FORMAT, 'tableList': sorted(table_list, key=lambda one: one['logical']),
                'choiceList': sorted((choice for name, choice in choice_by.items() if is_choice_all or name in used), key=lambda one: one['name']),
                'relationshipManyToManyList': sorted((rel for rel in many_by.values() if rel.get('intersect') in logical_set or {rel.get('table1'), rel.get('table2')} <= logical_set),
                                                     key=lambda one: one['schema'])}

    def canvas_table_add(self, canvas_id: str, logical_list: List[str]) -> dict:
        doc = self.canvas_user_require(canvas_id)
        logical_list = list(dict.fromkeys(logical_list))
        return self._canvas_write(self._table_merge(doc, logical_list), f'added {", ".join(logical_list)}')

    def canvas_table_remove(self, canvas_id: str, logical_list: List[str]) -> dict:
        doc = self.canvas_user_require(canvas_id)
        return self._canvas_write(self._table_keep(doc, [table['logical'] for table in doc['schema'].get('tableList') or [] if table['logical'] not in set(logical_list)]),
                                  f'took off {", ".join(logical_list)}')

    def _table_keep(self, doc: dict, keep_list: List[str]) -> dict:
        keep = set(keep_list)
        schema = doc.get('schema') or _schema_empty()
        table_list = [table for table in schema.get('tableList') or [] if table['logical'] in keep]
        return {**doc, 'schema': self._schema_tidy(table_list, {choice['name']: choice for choice in schema.get('choiceList') or []},
                                                   {rel['schema']: rel for rel in schema.get('relationshipManyToManyList') or []}),
                'tableTime': {logical: time for logical, time in (doc.get('tableTime') or {}).items() if logical in keep}}

    def canvas_save(self, canvas_id: str, diagram: Optional[dict], table_list: Optional[List[str]] = None) -> dict:
        """how a canvas of a person is drawn (its cards where they were put, what was added by hand),
        and, with table_list, the tables it still holds: one taken off the drawing leaves the canvas"""
        doc = self.canvas_user_require(canvas_id)
        if diagram is not None and not isinstance(diagram, dict):
            raise invalid('the drawing of a canvas is a diagram: { nodes, connections }')
        if table_list is not None:
            doc = self._table_keep(doc, table_list)
        return self._canvas_write({**doc, 'diagram': diagram}, 'drawing saved')

    def canvas_refresh(self, canvas_id: str, progress: Optional[Callable] = None) -> dict:
        """a canvas read again from the database: a new version, with what changed since the last"""
        doc = dict(self.canvas_doc(canvas_id))
        if doc.get('origin') == 'action':
            # the option sets are read again as they were read (global or all, with the columns or not)
            param = doc.get('scanParam') if doc['action'] == 'scan-choice-list' else None
            return self.scan_run(doc['action'], progress, param=param)['canvas']
        logical_list = [table['logical'] for table in doc['schema'].get('tableList') or []]
        if not logical_list:
            return doc
        schema, source = self._live(lambda driver: driver.schema_read(table_filter=logical_list, progress=progress))
        return self._canvas_reading_write(doc, schema, source, 'read again')

    def _canvas_reading_write(self, doc: dict, schema: dict, source: dict, note: str, is_choice_all: bool = False, time_read: Optional[str] = None) -> dict:
        """a canvas given a new reading of its tables: what changed is kept at the head of its changes.
        time_read: when what it holds was read, when that was before now (a list read earlier)"""
        now = time_read or time_now()
        old = doc.get('schema') or _schema_empty()
        tidy = self._schema_tidy(schema.get('tableList') or [], {choice['name']: choice for choice in schema.get('choiceList') or []},
                                 {rel['schema']: rel for rel in schema.get('relationshipManyToManyList') or []}, is_choice_all)
        change_list = list(doc.get('changeList') or [])
        if doc.get('time'):
            diff = schema_diff(old, tidy)
            change_list.insert(0, {'time': now, 'timeFrom': doc.get('time'), 'count': schema_diff_count(diff), **diff})
        return self._canvas_write({**doc, 'time': now, 'source': source, 'schema': tidy, 'tableTime': {table['logical']: now for table in tidy['tableList']},
                                   'changeList': change_list[:CHANGE_KEEP]}, note)

    # ---------- scans
    def action_list(self) -> List[dict]:
        """the scans, each with what it made last: [{ id, label, description, productKind, product: { kind, id?,
        name, time, count, versionCount } | None }]"""
        canvas_by_action = {one.get('action'): one for one in self.canvas_summary_list() if one.get('origin') == 'action'}
        out = []
        for action in SCAN_ACTION_LIST:
            product = None
            if action['product'] == KIND_CANVAS:
                found = canvas_by_action.get(action['id'])
                if found:
                    product = {'kind': KIND_CANVAS, 'id': found['id'], 'name': found['name'], 'time': found.get('time'), 'count': found.get('tableCount'),
                               'versionCount': found.get('versionCount')}
            else:
                summary = self.name_list_summary(action['product'])
                if summary['time']:
                    product = {'kind': action['product'], 'name': action['label'], **summary}
            # a scan into a list may make a canvas too (the option sets): opened from its row
            found = canvas_by_action.get(action['id']) if action['product'] != KIND_CANVAS else None
            canvas = {'id': found['id'], 'name': found['name'], 'time': found.get('time'), 'versionCount': found.get('versionCount')} if found else None
            out.append({**action, 'productKind': action['product'], 'product': product, **({'canvas': canvas} if canvas else {})})
        return out

    def _schema_table_list(self) -> List[str]:
        """the tables the migration plans of the workspace hold of this database (as source or as target),
        and those their lookups refer to"""
        from dmt.mig.mig_plan import tables_of_database
        out = tables_of_database(self.project, self.id)
        if not out:
            raise invalid('no migration plan of the workspace holds a table of this database')
        return sorted(out)

    def scan_run(self, action_id: str, progress: Optional[Callable] = None, param: Optional[dict] = None) -> dict:
        """a scan run: { action, kind, count, nameList? | canvas? }. The names of the tables are read by
        every scan (a scan of tables needs them to know which), and kept as a new version of the list.
        Only the option-set scan has parameters (choice_scan_param)"""
        action = SCAN_ACTION_BY_ID.get(action_id)
        if not action:
            raise invalid(f'no action {action_id}: {sorted(SCAN_ACTION_BY_ID)}')
        if action['product'] == KIND_CHOICE_LIST:
            choice_param = choice_scan_param(param)
        elif param:
            raise invalid(f'{action_id} has no parameters')
        key = (self.project.root, self.id)
        state = {'action': action_id, 'done': 0, 'total': 0, 'table': ''}
        with _progress_lock:
            if key in _progress:
                raise invalid(f'{_progress[key]["action"]} is running on this database: wait for it')
            _progress[key] = state

        def step(logical: str) -> None:
            state['done'] += 1
            state['table'] = logical
            if progress:
                progress(logical)
        try:
            if action_id in LIST_SCAN_READER:
                item_list, source = self._live(lambda driver: LIST_SCAN_READER[action_id](driver, step))
                doc = self.name_list_write(action['product'], item_list, source)
                version = next(one['versionId'] for one in self.item_version_list(action['product']) if one['isHead'])
                return {'action': action_id, 'kind': action['product'], 'count': len(item_list), 'version': version,
                        'nameList': {'time': doc['time'], 'change': doc['change']}}
            if action['product'] == KIND_CHOICE_LIST:
                def read_choices(driver):
                    # global ones without their columns are one request; anything more reads every table
                    if choice_param == CHOICE_SCAN_DEFAULT:
                        return [{**one, 'isGlobal': True} for one in driver.choice_global_list()]
                    out = driver.choice_all_list(progress=step)
                    if choice_param['scope'] == 'global':
                        out = [one for one in out if one.get('isGlobal')]
                    if not choice_param['columns']:
                        out = [{key: value for key, value in one.items() if key != 'usageList'} for one in out]
                    return out
                choice_list, source = self._live(read_choices)
                doc = self.name_list_write(KIND_CHOICE_LIST, choice_list, source, scan=choice_param)
                version = next(one['versionId'] for one in self.item_version_list(KIND_CHOICE_LIST) if one['isHead'])
                # the option sets read are a canvas too: each a card of its own, and where it is used when the columns were read
                canvas = self._canvas_action_write(action, {**_schema_empty(), 'choiceList': choice_list}, source, f'{action_id}{choice_scan_tag(choice_param)}: {len(choice_list)} option sets',
                                                   extra={'scanParam': choice_param})
                return {'action': action_id, 'kind': KIND_CHOICE_LIST, 'count': len(choice_list), 'version': version, 'param': choice_param,
                        'nameList': {'time': doc['time'], 'change': doc['change']}, 'canvas': canvas}
            name_list, source = self._live(lambda driver: driver.table_name_list())
            name_doc = self.name_list_write(KIND_TABLE_LIST, name_list, source)
            if action['product'] == KIND_TABLE_LIST:
                return {'action': action_id, 'kind': KIND_TABLE_LIST, 'count': len(name_list), 'nameList': {'time': name_doc['time'], 'change': name_doc['change']}}
            if action_id == 'scan-plan':
                existing = {one['logical'] for one in name_list}
                wanted = [logical for logical in self._schema_table_list() if logical in existing]
            else:
                keep = {'scan-all': lambda one: True, 'scan-custom': lambda one: one.get('isCustom') and not one.get('isIntersect'),
                        'scan-system': lambda one: not one.get('isCustom') and not one.get('isIntersect'), 'scan-intersect': lambda one: one.get('isIntersect')}[action_id]
                wanted = [one['logical'] for one in name_list if keep(one)]
            state['total'] = len(wanted)

            def read(driver):
                schema = driver.schema_read(table_filter=wanted, progress=step) if wanted else _schema_empty()
                if action_id == 'scan-all':
                    # the whole schema holds every global option set, used by a column or not
                    choice_by = {choice['name']: choice for choice in driver.choice_global_list()}
                    choice_by.update({choice['name']: choice for choice in schema.get('choiceList') or []})
                    schema = {**schema, 'choiceList': list(choice_by.values())}
                return schema
            schema, source = self._live(read)
            if action_id == 'scan-all':
                self.name_list_write(KIND_CHOICE_LIST, [choice for choice in schema['choiceList'] if choice.get('isGlobal')], source)
            canvas = self._canvas_action_write(action, schema, source, f'{action_id}: {len(schema.get("tableList") or [])} tables')
            return {'action': action_id, 'kind': KIND_CANVAS, 'count': len(canvas['schema']['tableList']), 'canvas': canvas}
        finally:
            with _progress_lock:
                _progress.pop(key, None)

    def _canvas_action_write(self, action: dict, schema: dict, source: dict, note: str, extra: Optional[dict] = None, time_read: Optional[str] = None) -> dict:
        """the canvas an action makes, read anew: the one it made before as a new version, else a new
        one. A scan of everything, or of option sets, keeps every option set it read, used or not"""
        found = next((one for one in self.canvas_summary_list() if one.get('origin') == 'action' and one.get('action') == action['id']), None)
        if found:
            doc = dict(self.canvas_doc(found['id']))
        else:
            doc = {'id': id_new(), 'name': action['label'], 'description': action['description'], 'origin': 'action', 'action': action['id'], 'time': None,
                   'timeCreated': time_now(), 'source': None, 'schema': _schema_empty(), 'tableTime': {}, 'diagram': None, 'isSystemColumnShown': False, 'changeList': []}
        return self._canvas_reading_write({**doc, **(extra or {})}, schema, source, note, is_choice_all=action['id'] in CHOICE_ALL_ACTION_SET, time_read=time_read)

    def choice_canvas_adopt(self) -> Optional[dict]:
        """the canvas of the option sets, made once from the head of their list when that list was
        scanned before a scan of option sets made a canvas: nothing is read from the database, and
        the canvas says when the list was read. None when there is one already, or no list"""
        if not self.obj or any(one.get('action') == 'scan-choice-list' for one in (self.metadata.get('canvasById') or {}).values()):
            return None
        listed = self.name_list_get(KIND_CHOICE_LIST)
        if not listed or not listed.get('itemList'):
            return None
        scan = choice_scan_param(listed.get('scan'))
        return self._canvas_action_write(SCAN_ACTION_BY_ID['scan-choice-list'], {**_schema_empty(), 'choiceList': listed['itemList']}, listed.get('source') or {},
                                         f'made from the option sets listed {listed.get("time")}{choice_scan_tag(scan)}', extra={'scanParam': scan}, time_read=listed.get('time'))

    # ---------- the active reading: what the database is taken to be
    def reading_active(self) -> dict:
        """The active reading of the database (doc/dmt_core_database.md#the-active-reading): what the
        tool takes the database to be while nothing names a version. Every canvas joined, each at its
        head: a table as it was read last, whichever canvas read it; the option sets likewise, with
        those of the head of the option-set list.

            { schema, tableTime: { logical: time }, tableFrom: { logical: { item, versionId, timeRead } },
              choiceFrom: { name: { item, versionId, timeRead } },
              meta: { hash, time, tableCount, choiceCount, canvasCount } }

        tableFrom, choiceFrom: the item and the version each was taken from, so whatever is built on
        the active reading can freeze it and say what it froze. An empty schema (meta.time None) when
        nothing was read. A person changes it by moving the head of an item (item_head_set), or by
        reading again"""
        table_by: Dict[str, dict] = {}
        time_by: Dict[str, str] = {}
        table_from: Dict[str, dict] = {}
        choice_by: Dict[str, tuple] = {}
        choice_from: Dict[str, dict] = {}
        many_by: Dict[str, dict] = {}
        canvas_count = 0
        for summary in self.canvas_summary_list():
            doc = self.canvas_doc(summary['id'])
            schema = doc.get('schema') or {}
            if not schema.get('tableList'):
                continue
            canvas_count += 1
            item = self._k(_canvas_key(summary['id']))
            version = self.workspace.version_head(item)
            table_time = doc.get('tableTime') or {}
            for table in schema.get('tableList') or []:
                read = table_time.get(table['logical']) or doc.get('time') or ''
                if table['logical'] not in table_by or read > time_by[table['logical']]:
                    table_by[table['logical']] = table
                    time_by[table['logical']] = read
                    table_from[table['logical']] = {'item': item, 'versionId': version, 'timeRead': read}
            for choice in schema.get('choiceList') or []:
                if choice['name'] not in choice_by or (doc.get('time') or '') > choice_by[choice['name']][0]:
                    choice_by[choice['name']] = (doc.get('time') or '', choice)
                    choice_from[choice['name']] = {'item': item, 'versionId': version, 'timeRead': doc.get('time')}
            for rel in schema.get('relationshipManyToManyList') or []:
                many_by[rel['schema']] = rel
        for kind in sorted(CHOICE_LIST_KIND_SET):
            listed = self.name_list_get(kind) or {}
            version = self.workspace.version_head(self._k(kind)) if listed else None
            for choice in listed.get('itemList') or []:
                if choice['name'] not in choice_by or (listed.get('time') or '') >= choice_by[choice['name']][0]:
                    choice_by[choice['name']] = (listed.get('time') or '', choice)
                    choice_from[choice['name']] = {'item': self._k(kind), 'versionId': version, 'timeRead': listed.get('time')}
        schema = {'format': SCHEMA_FORMAT, 'tableList': sorted(table_by.values(), key=lambda one: one['logical']),
                  'choiceList': sorted((choice for _, choice in choice_by.values()), key=lambda one: one['name']),
                  'relationshipManyToManyList': sorted(many_by.values(), key=lambda one: one['schema'])}
        return {'schema': schema, 'tableTime': time_by, 'tableFrom': table_from, 'choiceFrom': choice_from,
                'meta': {'hash': schema_hash(schema), 'time': max(time_by.values()) if time_by else None, 'tableCount': len(table_by),
                         'choiceCount': len(choice_by), 'canvasCount': canvas_count}}

    def table_read(self, logical: str, is_live: bool = False) -> dict:
        """one table with its columns, its option sets and its relationships: as it was read last, or,
        when it never was (or is_live), read from the database now and kept nowhere:
        { table, choiceList, relationshipList, timeRead, isLive }"""
        known = None if is_live else self.reading_active()
        table = SchemaIndex(known['schema']).table(logical) if known else None
        if table:
            schema, time_read, live = known['schema'], known['tableTime'].get(logical), False
        else:
            schema, _ = self._live(lambda driver: driver.schema_read(table_filter=[logical]))
            table = SchemaIndex(schema).table(logical)
            if not table:
                raise not_found(f'the database has no table {logical} (any more): read the table names again')
            time_read, live = time_now(), True
        choice_by = {choice['name']: choice for choice in schema.get('choiceList') or []}
        return {'table': table, 'choiceList': [choice_by[name] for name in dict.fromkeys(column.get('choice') for column in table.get('columnList') or []) if name in choice_by],
                'relationshipList': [rel for rel in schema.get('relationshipManyToManyList') or [] if logical in (rel['table1'], rel['table2'], rel['intersect'])],
                'timeRead': time_read, 'isLive': live}

    # ---------- what a canvas draws
    def canvas_view(self, canvas_id: str, schema_table_set: Optional[set] = None, version: Optional[str] = None,
                    table_scope: Optional[dict] = None, choice_scope: Optional[dict] = None) -> dict:
        """a canvas with what it draws: { canvas, database, itemList, tableList, externalList, diagram,
        changeList, versionList, reading, concern?, problemList }. itemList: its tables and the option
        sets their columns use (every one: local and global, state and status too) as items { key, kind,
        path, data } of the shape of the migration model of cloud-dev-vis, so its views draw a canvas
        with the code drawing the tables of a migration plan; externalList: the tables looked up from the canvas and not on it.

        version: one of its versions (its head without one); reading says which was read. table_scope,
        choice_scope: scopes of the database ({ scope, groupList? }, held by the database unless a
        holder is said) narrowing what is drawn to what is of concern (dmt_core_scope.md#of-concern);
        a table scope alone draws the option sets of the tables it keeps, not every one a scan read"""
        version_list = self.obj.version_list_of(self._k(_canvas_key(canvas_id))) if self.obj else []
        if version and not any(one['versionId'] == version for one in version_list):
            raise not_found(f'the canvas {canvas_id} has no version {version}')
        doc = self.item_data_of(_canvas_key(canvas_id), version) if version else self.canvas_doc(canvas_id)
        head = next((one for one in version_list if one.get('isHead')), None)
        shown = next((one for one in version_list if one['versionId'] == version), None) if version else head
        concern, problem_list = None, []
        if table_scope or choice_scope:
            from dmt.scope.scope_set import reading_scoped, scope_ref_check
            table_ref = scope_ref_check(table_scope, 'table')
            choice_ref = scope_ref_check(choice_scope, 'choice')
            held = lambda ref: ({**ref, 'holder': ref.get('holder') or self.id} if ref and ref.get('scope') else ref)  # noqa: E731
            scoped = reading_scoped(self.project, {'schema': doc.get('schema') or _schema_empty(), 'tableTime': doc.get('tableTime') or {}}, held(table_ref), held(choice_ref))
            doc = {**doc, 'schema': scoped['schema'], 'tableTime': scoped['tableTime']}
            concern, problem_list = scoped['concern'], scoped['problemList']
        is_choice_all = doc.get('action') in CHOICE_ALL_ACTION_SET and (not table_scope or bool(choice_scope))
        db = self.id
        index = SchemaIndex(doc.get('schema') or {})
        name_by = self.table_name_by_logical()
        present = [table['logical'] for table in index.table_list()]
        key_by_logical = {logical: f'canvas.{db}.table.{logical}' for logical in present}
        choice_needed: Dict[str, dict] = {}
        skip = set() if doc.get('isSystemColumnShown') else SYSTEM_COLUMN_SKIP
        table_time = doc.get('tableTime') or {}
        item_list, table_list, external = [], [], {}
        for logical in present:
            data = table_item_build(index, logical, db, key_by_logical, lambda choice: f'canvas.{db}.choice.{choice["name"]}', choice_needed,
                                    column_skip=skip, is_external_named=True, choice_type_set=CHOICE_TYPE_SET, table_name_of=name_by.get)
            item_list.append({'key': key_by_logical[logical], 'kind': 'schema-table', 'name': data['name'], 'path': f'/canvas/schema/{db}/table/{logical}', 'data': data})
            table_list.append({'logical': logical, 'name': data['name'], 'columnCount': len(data['columnList']), 'timeRead': table_time.get(logical),
                               'isInPlan': bool(schema_table_set and logical in schema_table_set)})
            for column in data['columnList']:
                if column.get('lookupTable'):
                    external.setdefault(column['lookupTable'], {'logical': column['lookupTable'], 'name': column.get('lookupTableName') or column['lookupTable'],
                                                                'isInDatabase': column['lookupTable'] in name_by if name_by else True})
        # a whole scan, or a scan of option sets, holds option sets no column of its tables uses: they are drawn too
        if is_choice_all:
            for choice in index.choice_by_name.values():
                choice_needed.setdefault(f'canvas.{db}.choice.{choice["name"]}', choice)
        for key, choice in choice_needed.items():
            item_list.append({'key': key, 'kind': 'schema-choice', 'name': choice.get('displayName') or choice['name'], 'path': f'/canvas/schema/{db}/choice/{choice["name"]}',
                              'data': choice_item_build(choice, db)})
        meta = {key: doc.get(key) for key in ('id', 'name', 'description', 'origin', 'action', 'time', 'timeCreated', 'source', 'isSystemColumnShown')}
        meta.update({'isExample': self.is_example, 'database': self.id, 'tableCount': len(present), 'choiceCount': len(choice_needed)})
        reading = {'versionId': (shown or {}).get('versionId'), 'isHead': not version or bool((shown or {}).get('isHead')), 'time': doc.get('time'),
                   'versionTime': (shown or {}).get('time'), 'note': (shown or {}).get('note') or ''}
        return {'canvas': meta, 'database': self.database, 'itemList': item_list, 'tableList': table_list,
                'externalList': sorted(external.values(), key=lambda one: one['logical']), 'diagram': doc.get('diagram'),
                'changeList': doc.get('changeList') or [], 'versionList': version_list, 'reading': reading,
                **({'concern': concern} if concern else {}), 'problemList': problem_list}


def canvas_list_all(project: Project) -> List[dict]:
    """the canvases of every database of a project"""
    out = []
    for database in DatabaseStore(project).list():
        out.extend(DatabaseObject(project, database['id']).canvas_summary_list())
    return out
