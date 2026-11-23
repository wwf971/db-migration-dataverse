"""The migration schema (doc/dmt_core_mig_schema.md): what should happen between a source and a target
database, on frozen readings of both. Items of the workspace object, in the partition of the source:

    {id}                    mig-schema          { name, description, source: { database }, target: { database }, note }
    {id}.frozen.{side}      mig-schema-frozen   what was read of one side, copied with where it came from
    {id}.table.{table}      mig-table-map       one source table of concern: its target, match, columns
    {id}.choice.{map}       mig-choice-map      one option set of the source mapped to one of the target

Nothing here reads a database: what a schema is built on is what was read before (the readings of
dmt/schema/database_object.py), at the versions chosen.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from dmt.core.error import invalid, not_found
from dmt.core.isolation import folder_for_keys
from dmt.core.resource import DatabaseStore, folder_describe
from dmt.schema.database_object import KIND_CANVAS, KIND_CHOICE_LIST, DatabaseObject
from dmt.schema.schema_check import schema_diff, schema_diff_count
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, SCHEMA_FORMAT, SchemaIndex
from dmt.etl import step_check
from dmt.util.ids import id_new, name_default, slug_from, time_now

KIND_SCHEMA = 'mig-schema'
KIND_FROZEN = 'mig-schema-frozen'
KIND_TABLE_MAP = 'mig-table-map'
KIND_CHOICE_MAP = 'mig-choice-map'
FROZEN_FORMAT = 'dmt.mig-frozen/1'
SIDE_LIST = ['source', 'target']
PROCESS_LIST = ['copy', 'choice', 'const', 'skip', 'undecided']
MATCH_LIST = ['guid', 'key', 'pair']
WRITE_BY_MATCH = {'guid': 'create', 'key': 'none', 'pair': 'associate'}
ON_MISSING_LIST = ['fail', 'null', 'keep']

# the columns the platform writes itself: proposed as skip, with why
SYSTEM_COLUMN_REASON = {
    'createdby': 'written by the platform: the user creating the record (restored after the migration if needed)',
    'modifiedby': 'written by the platform', 'modifiedon': 'written by the platform', 'versionnumber': 'written by the platform',
    'createdonbehalfby': 'written by the platform', 'modifiedonbehalfby': 'written by the platform',
    'timezoneruleversionnumber': 'written by the platform', 'utcconversiontimezonecode': 'written by the platform',
    'overriddencreatedon': 'the plan writes createdon into it', 'importsequencenumber': 'a number of an import of the source',
    'owningbusinessunit': 'follows the owner', 'owninguser': 'follows the owner', 'owningteam': 'follows the owner',
}
# types that may carry each other's values, beyond the same type
TYPE_COMPATIBLE = {('String', 'Memo'), ('Memo', 'String'), ('Integer', 'BigInt'), ('Integer', 'Decimal'), ('Integer', 'Double'),
                   ('Decimal', 'Double'), ('Double', 'Decimal'), ('Picklist', 'State'), ('Picklist', 'Status'),
                   ('Lookup', 'Owner'), ('Lookup', 'Customer'), ('Owner', 'Lookup'), ('Customer', 'Lookup')}


def key_schema(sid: str) -> str:
    return sid


def key_frozen(sid: str, side: str) -> str:
    return f'{sid}.frozen.{side}'


def key_table(sid: str, table: str) -> str:
    return f'{sid}.table.{table}'


def key_choice(sid: str, map_id: str) -> str:
    return f'{sid}.choice.{map_id}'


def _path(sid: str, *part: str) -> str:
    return '/'.join([f'/mig-schema/{sid}', *part])


def type_compatible(source_type: Optional[str], target_type: Optional[str]) -> bool:
    if not source_type or not target_type:
        return True
    return source_type == target_type or (source_type, target_type) in TYPE_COMPATIBLE


# ---------- the readings a side is frozen from

def _canvas_reading_list(known: DatabaseObject) -> List[dict]:
    """the canvases made by a scan of a database, newest reading first: what a side freezes by default"""
    out = [one for one in known.canvas_summary_list() if one.get('origin') == 'action' and one.get('tableCount')]
    return sorted(out, key=lambda one: one.get('time') or '', reverse=True)


class Reading:
    """what was read of one database, at the versions chosen: tables and option sets with where each
    came from. Several canvases join: the newest reading of a table wins"""

    def __init__(self, project, database_id: str, reading: Optional[dict] = None):
        self.known = DatabaseObject(project, database_id)
        self.database = database_id
        reading = reading or {}
        canvas_list = reading.get('canvasList')
        if canvas_list is None:
            canvas_list = [{'canvas': one['id']} for one in _canvas_reading_list(self.known)]
        self.reading_list: List[dict] = []
        self.table_by: Dict[str, Tuple[dict, dict]] = {}
        self.choice_by: Dict[str, Tuple[dict, dict]] = {}
        self.many_by: Dict[str, dict] = {}
        loaded = []
        for one in canvas_list:
            key = f'canvas.{one["canvas"]}'
            version = one.get('version') or self._head(key)
            doc = self.known.item_data_of(key, version)
            from_ = {'item': f'{database_id}.{key}', 'kind': KIND_CANVAS, 'versionId': version, 'timeRead': doc.get('time'), 'action': doc.get('action')}
            loaded.append((doc, from_))
        # the older first: a newer reading of the same table replaces it
        for doc, from_ in sorted(loaded, key=lambda pair: pair[1]['timeRead'] or ''):
            self.reading_list.append(from_)
            schema = doc.get('schema') or {}
            table_time = doc.get('tableTime') or {}
            for table in schema.get('tableList') or []:
                self.table_by[table['logical']] = (table, {**from_, 'timeRead': table_time.get(table['logical']) or from_['timeRead']})
            for choice in schema.get('choiceList') or []:
                self.choice_by[choice['name']] = (choice, from_)
            for rel in schema.get('relationshipManyToManyList') or []:
                self.many_by[rel['schema']] = rel
        choice_version = reading.get('choiceVersion', 'head')
        if choice_version and self.known.obj and self.known._record(KIND_CHOICE_LIST):
            version = self._head(KIND_CHOICE_LIST) if choice_version == 'head' else choice_version
            doc = self.known.item_data_of(KIND_CHOICE_LIST, version)
            from_ = {'item': f'{database_id}.{KIND_CHOICE_LIST}', 'kind': KIND_CHOICE_LIST, 'versionId': version, 'timeRead': doc.get('time'), 'scan': doc.get('scan')}
            self.reading_list.append(from_)
            for choice in doc.get('itemList') or []:
                old = self.choice_by.get(choice['name'])
                if not old or (from_['timeRead'] or '') >= (old[1].get('timeRead') or ''):
                    self.choice_by[choice['name']] = (choice, from_)

    def _head(self, key: str) -> Optional[str]:
        return next((one['versionId'] for one in self.known.item_version_list(key) if one.get('isHead')), None)

    def table(self, logical: str) -> Optional[dict]:
        found = self.table_by.get(logical)
        return found[0] if found else None

    def frozen_table(self, logical: str, role: str) -> Optional[dict]:
        found = self.table_by.get(logical)
        if not found:
            return None
        return {**found[0], 'from': {key: value for key, value in found[1].items() if key in ('item', 'versionId', 'timeRead')}, 'role': role}

    def frozen_choice(self, name: str) -> Optional[dict]:
        found = self.choice_by.get(name)
        if not found:
            return None
        return {**found[0], 'from': {key: value for key, value in found[1].items() if key in ('item', 'versionId', 'timeRead')}}


def _lookup_target_list(table: dict) -> List[str]:
    out = []
    for column in table.get('columnList') or []:
        if column.get('type') in LOOKUP_TYPE_SET:
            out.extend(column.get('targetList') or [])
    return list(dict.fromkeys(out))


def frozen_build(reading: Reading, side: str, table_list: List[str], choice_name_list: List[str] = (), keep: Optional[dict] = None) -> dict:
    """a frozen side: the tables named (role concern), those they look up (role reference), the option
    sets their columns use and those named; keep: a frozen side to add to (its tables stay as frozen)"""
    keep = keep or {}
    table_by = {table['logical']: table for table in keep.get('tableList') or []}
    choice_by = {choice['name']: choice for choice in keep.get('choiceList') or []}
    missing = []
    for logical in table_list:
        old = table_by.get(logical)
        if old and old.get('role') == 'concern':
            continue
        found = reading.frozen_table(logical, 'concern')
        if not found:
            missing.append(logical)
            continue
        table_by[logical] = found
    for table in list(table_by.values()):
        for logical in _lookup_target_list(table):
            if logical not in table_by:
                found = reading.frozen_table(logical, 'reference')
                if found:
                    table_by[logical] = found
    used = {column.get('choice') for table in table_by.values() for column in table.get('columnList') or [] if column.get('choice')}
    for name in sorted(used | set(choice_name_list or [])):
        if name and name not in choice_by:
            found = reading.frozen_choice(name)
            if found:
                choice_by[name] = found
    logical_set = set(table_by)
    many = [rel for rel in reading.many_by.values() if rel.get('intersect') in logical_set or {rel.get('table1'), rel.get('table2')} <= logical_set]
    reading_list = list(keep.get('readingList') or [])
    for one in reading.reading_list:
        if not any(old.get('item') == one['item'] and old.get('versionId') == one['versionId'] for old in reading_list):
            reading_list.append(one)
    return {'format': FROZEN_FORMAT, 'side': side, 'database': reading.database, 'time': time_now(), 'readingList': reading_list,
            'tableList': sorted(table_by.values(), key=lambda one: one['logical']), 'choiceList': sorted(choice_by.values(), key=lambda one: one['name']),
            'relationshipManyToManyList': sorted(many, key=lambda one: one['schema']), 'missingList': missing}


# ---------- proposals

def _option_pair(source_choice: dict, target_choice: dict) -> List[dict]:
    """options of the source paired with those of the target: the same value, else the same label"""
    target_value = {option.get('value') for option in target_choice.get('optionList') or []}
    target_by_label = {str(option.get('label') or '').strip().lower(): option.get('value') for option in target_choice.get('optionList') or []}
    out = []
    for option in source_choice.get('optionList') or []:
        value = option.get('value')
        if value in target_value:
            out.append({'source': value, 'target': value})
        else:
            label = str(option.get('label') or '').strip().lower()
            out.append({'source': value, 'target': target_by_label.get(label) if label in target_by_label else None})
    return out


def choice_map_build(name: str, source_choice: dict, target_choice: dict) -> dict:
    return {'name': name, 'source': {'choice': source_choice['name']}, 'target': {'choice': target_choice['name']},
            'optionList': _option_pair(source_choice, target_choice), 'onMissing': 'fail'}


def map_id_of(name: str) -> str:
    return slug_from(name.replace('_', '-'), 'map')


def table_map_propose(source: dict, target: Optional[dict], source_frozen: SchemaIndex, target_frozen: SchemaIndex, choice_map_by_source: Dict[str, str],
                      choice_map_new: Dict[str, dict]) -> dict:
    """what can be told from the names: the target table, how rows are found, each column"""
    entry_list: List[dict] = []
    out = {'source': source['logical'], 'match': 'guid', 'matchColumnList': [], 'columnList': entry_list, 'note': ''}
    if target:
        out['target'] = target['logical']
    if source.get('isIntersect'):
        out['match'] = 'pair'
    elif source['logical'] == 'systemuser':
        out['match'] = 'key'
        out['matchColumnList'] = [{'source': 'domainname', 'target': 'domainname', 'stepList': [{'op': 'lower'}]}]
    out['write'] = WRITE_BY_MATCH[out['match']]
    target_column = {column['logical']: column for column in (target or {}).get('columnList') or []}
    for column in source.get('columnList') or []:
        logical = column['logical']
        entry: Dict[str, Any] = {'source': logical}
        if logical in SYSTEM_COLUMN_REASON:
            entry.update({'process': 'skip', 'reason': SYSTEM_COLUMN_REASON[logical]})
        elif logical == source.get('primaryId') and target:
            entry.update({'target': target.get('primaryId'), 'process': 'copy'})
        elif logical in target_column and type_compatible(column.get('type'), target_column[logical].get('type')):
            tcol = target_column[logical]
            entry['target'] = logical
            if column.get('type') in CHOICE_TYPE_SET and column.get('choice') and tcol.get('choice'):
                schoice = source_frozen.choice_by_name.get(column['choice'])
                tchoice = target_frozen.choice_by_name.get(tcol['choice'])
                entry['process'] = 'choice'
                if schoice and tchoice and schoice.get('isGlobal') and tchoice.get('isGlobal'):
                    map_id = choice_map_by_source.get(schoice['name'])
                    if not map_id:
                        map_id = map_id_of(schoice['name'])
                        choice_map_by_source[schoice['name']] = map_id
                        choice_map_new[map_id] = choice_map_build(schoice.get('displayName') or schoice['name'], schoice, tchoice)
                    entry['choiceMap'] = map_id
                elif schoice and tchoice:
                    entry['choiceMapInline'] = {'optionList': _option_pair(schoice, tchoice), 'onMissing': 'fail'}
            else:
                entry['process'] = 'copy'
        else:
            entry['process'] = 'undecided'
        entry_list.append(entry)
    return out


# ---------- the schema as a whole

class MigSchema:
    def __init__(self, project, sid: str):
        self.project = project
        self.workspace = project.workspace
        self.id = sid
        record = self.workspace.record(sid)
        if not record or record.get('kind') != KIND_SCHEMA:
            raise not_found(f'no migration schema {sid}')
        self.partition = record.get('partition') or 'real'
        self.data = dict(self.workspace.data(sid) or {})

    def frozen(self, side: str) -> dict:
        return self.workspace.data(key_frozen(self.id, side)) or {'tableList': [], 'choiceList': [], 'readingList': [], 'relationshipManyToManyList': []}

    def index(self, side: str) -> SchemaIndex:
        frozen = self.frozen(side)
        return SchemaIndex({'format': SCHEMA_FORMAT, 'tableList': frozen.get('tableList') or [], 'choiceList': frozen.get('choiceList') or [],
                            'relationshipManyToManyList': frozen.get('relationshipManyToManyList') or []})

    def table_map_list(self) -> List[Tuple[str, dict]]:
        prefix = f'{self.id}.table.'
        return [(one['key'][len(prefix):], self.workspace.data(one['key']) or {}) for one in self.workspace.records(KIND_TABLE_MAP) if one['key'].startswith(prefix)]

    def table_map(self, source: str) -> Optional[dict]:
        return self.workspace.data(key_table(self.id, source))

    def choice_map_list(self) -> List[Tuple[str, dict]]:
        prefix = f'{self.id}.choice.'
        return [(one['key'][len(prefix):], self.workspace.data(one['key']) or {}) for one in self.workspace.records(KIND_CHOICE_MAP) if one['key'].startswith(prefix)]

    def database_of(self, side: str) -> str:
        return str((self.data.get(side) or {}).get('database') or '')

    def item_key_list(self) -> List[str]:
        return [one['key'] for one in self.workspace.records() if one['key'] == self.id or one['key'].startswith(f'{self.id}.')]

    def version_by_key(self) -> Dict[str, str]:
        return {key: self.workspace.version_head(key) for key in self.item_key_list()}

    def describe(self, is_detailed: bool = False) -> dict:
        table_list = self.table_map_list()
        count = {process: 0 for process in PROCESS_LIST}
        for _, one in table_list:
            for entry in one.get('columnList') or []:
                count[entry.get('process') or 'undecided'] = count.get(entry.get('process') or 'undecided', 0) + 1
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'description': self.data.get('description') or '', 'note': self.data.get('note') or '',
               'source': self.data.get('source') or {}, 'target': self.data.get('target') or {}, **folder_describe(self.partition), 'timeCreated': self.data.get('timeCreated'),
               'tableMapCount': len(table_list), 'tableSkippedCount': sum(1 for _, one in table_list if one.get('isSkipped')),
               'choiceMapCount': len(self.choice_map_list()), 'columnCountByProcess': count}
        for side in SIDE_LIST:
            frozen = self.frozen(side)
            out[side] = {**out[side], 'frozen': {'time': frozen.get('time'), 'readingList': frozen.get('readingList') or [],
                                                 'tableCount': len(frozen.get('tableList') or []), 'choiceCount': len(frozen.get('choiceList') or [])}}
            database = DatabaseStore(self.project).folder.find(out[side].get('database') or '')
            out[side]['name'] = (database or {}).get('name') or out[side].get('database')
        if is_detailed:
            out['tableMapList'] = [{'key': key, **one} for key, one in sorted(table_list, key=lambda pair: pair[0])]
            out['choiceMapList'] = [{'key': key, **one} for key, one in sorted(self.choice_map_list(), key=lambda pair: pair[0])]
            out['frozen'] = {side: self.frozen(side) for side in SIDE_LIST}
            out['problemList'] = schema_check(self)
            out['versionByKey'] = self.version_by_key()
        return out

    # ---------- writes
    def _put(self, kind: str, key: str, data: dict, name: str, path: str, note: str = '') -> dict:
        return self.workspace.put(kind, key, data, partition=self.partition, lang='json' if kind == KIND_FROZEN else 'yaml', name=name, path_list=[path], note=note)

    def write_record(self, note: str = 'changed') -> None:
        self._put(KIND_SCHEMA, self.id, self.data, self.data.get('name') or self.id, _path(self.id), note)

    def write_frozen(self, side: str, frozen: dict, note: str) -> None:
        frozen = {key: value for key, value in frozen.items() if key != 'missingList'}
        self._put(KIND_FROZEN, key_frozen(self.id, side), frozen, f'{self.data.get("name") or self.id}: frozen {side}', _path(self.id, 'frozen', side), note)

    def write_table(self, source: str, data: dict, note: str = 'changed') -> None:
        self._put(KIND_TABLE_MAP, key_table(self.id, source), data, f'{source} → {data.get("target") or "?"}', _path(self.id, 'table', source), note)

    def write_choice(self, map_id: str, data: dict, note: str = 'changed') -> None:
        self._put(KIND_CHOICE_MAP, key_choice(self.id, map_id), data, data.get('name') or map_id, _path(self.id, 'choice', map_id), note)


def schema_list(project) -> List[dict]:
    out = []
    for record in project.workspace.records(KIND_SCHEMA):
        try:
            out.append(MigSchema(project, record['key']).describe())
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error)})
    return out


def _table_list_default(source: Reading, target: Reading) -> List[str]:
    """the custom tables of the source found by name in the target; else every custom table"""
    custom = [logical for logical, (table, _) in source.table_by.items() if table.get('isCustom') and not table.get('isIntersect')]
    both = [logical for logical in custom if logical in target.table_by]
    return sorted(both or custom)


def schema_create(project, source: str, target: str, name: str = '', description: str = '', reading: Optional[dict] = None,
                  table_list: Optional[List[str]] = None) -> dict:
    """a schema of two databases, in their data folder: both of one example instance, or both your data
    (example data is isolated: doc/dmt_core.md#example-data-is-isolated)"""
    databases = DatabaseStore(project)
    source_db, target_db = databases.get(source), databases.get(target)
    partition = folder_for_keys(project, source, target, what=f'a schema of {source_db.get("name") or source} and {target_db.get("name") or target}')
    reading = reading or {}
    read_source = Reading(project, source, reading.get('source'))
    read_target = Reading(project, target, reading.get('target')) if target != source or reading.get('target') else read_source
    if not read_source.table_by:
        raise invalid(f'nothing was read of the tables of {source_db.get("name") or source}: run a scan of tables on it first')
    tables = list(dict.fromkeys(table_list or _table_list_default(read_source, read_target)))
    missing = [logical for logical in tables if logical not in read_source.table_by]
    if missing:
        raise invalid(f'not among the tables read of {source_db.get("name") or source}: {", ".join(missing)}')
    sid = id_new()
    name = (name or '').strip() or name_default('Migration schema', [one.get('name') for one in schema_list(project)])
    data = {'name': name, 'description': description, 'source': {'database': source}, 'target': {'database': target}, 'note': '', 'timeCreated': time_now()}
    project.workspace.put(KIND_SCHEMA, sid, data, partition=partition, name=name, path_list=[_path(sid)], note='made')
    schema = MigSchema(project, sid)
    _tables_add(schema, read_source, read_target, tables, note='frozen when the schema was made')
    return schema.describe(is_detailed=True)


def _tables_add(schema: MigSchema, read_source: Reading, read_target: Reading, tables: List[str], note: str) -> List[str]:
    """tables of concern added: frozen on both sides, their maps proposed. Answers the tables added"""
    frozen_source = frozen_build(read_source, 'source', tables, keep=schema.frozen('source'))
    added = [logical for logical in tables if logical not in frozen_source['missingList'] and not schema.table_map(logical)]
    target_wanted = [logical for logical in added if logical in read_target.table_by]
    frozen_target = frozen_build(read_target, 'target', target_wanted, keep=schema.frozen('target'))
    schema.write_frozen('source', frozen_source, note)
    schema.write_frozen('target', frozen_target, note)
    source_index, target_index = schema.index('source'), schema.index('target')
    map_by_source = {(one.get('source') or {}).get('choice'): key for key, one in schema.choice_map_list()}
    choice_new: Dict[str, dict] = {}
    for logical in added:
        table = source_index.table(logical)
        proposed = table_map_propose(table, target_index.table(logical), source_index, target_index, map_by_source, choice_new)
        schema.write_table(logical, proposed, 'proposed from the names')
    for map_id, data in choice_new.items():
        schema.write_choice(map_id, data, 'proposed from the names')
    return added


def schema_table_add(project, sid: str, table_list: List[str]) -> dict:
    """tables of concern added, read from the readings the schema froze while their versions exist,
    else from the heads (their from says which)"""
    schema = MigSchema(project, sid)
    readings = {}
    for side in SIDE_LIST:
        frozen = schema.frozen(side)
        canvas_list, choice_version = [], None
        known = DatabaseObject(project, schema.database_of(side))
        for one in frozen.get('readingList') or []:
            local = one['item'][len(schema.database_of(side)) + 1:]
            exists = any(version['versionId'] == one['versionId'] for version in (known.item_version_list(local) if known._record(local) else []))
            if one.get('kind') == KIND_CANVAS:
                canvas_list.append({'canvas': local[len('canvas.'):], **({'version': one['versionId']} if exists else {})})
            elif one.get('kind') == KIND_CHOICE_LIST:
                choice_version = one['versionId'] if exists else 'head'
        # a table no frozen reading holds is looked for in every reading of the database, at its head
        for extra in _canvas_reading_list(known):
            if not any(one['canvas'] == extra['id'] for one in canvas_list):
                canvas_list.append({'canvas': extra['id']})
        readings[side] = Reading(project, schema.database_of(side), {'canvasList': canvas_list, 'choiceVersion': choice_version or 'head'})
    missing = [logical for logical in table_list if logical not in readings['source'].table_by]
    if missing:
        raise invalid(f'not among the tables read of the source: {", ".join(missing)}')
    added = _tables_add(schema, readings['source'], readings['target'], list(dict.fromkeys(table_list)), note=f'added {", ".join(table_list)}')
    return {**schema.describe(is_detailed=True), 'addedList': added}


def schema_freeze(project, sid: str, side: str, reading: Optional[dict] = None) -> dict:
    """a side frozen again from newer readings (the heads by default): its tables of concern read
    again, what changed answered. The maps are left as they are: check says what no longer fits"""
    if side not in SIDE_LIST:
        raise invalid(f'a side is one of {SIDE_LIST}')
    schema = MigSchema(project, sid)
    before = schema.frozen(side)
    read = Reading(project, schema.database_of(side), reading)
    concern = [one['logical'] for one in before.get('tableList') or [] if one.get('role') == 'concern']
    after = frozen_build(read, side, concern, [one['name'] for one in before.get('choiceList') or []])
    diff = schema_diff({'tableList': before.get('tableList') or [], 'choiceList': before.get('choiceList') or []},
                       {'tableList': after['tableList'], 'choiceList': after['choiceList']})
    schema.write_frozen(side, after, 'frozen again')
    return {'schema': schema.describe(is_detailed=True), 'diff': diff, 'changeCount': schema_diff_count(diff), 'missingList': after['missingList']}


def schema_update(project, sid: str, patch: dict) -> dict:
    schema = MigSchema(project, sid)
    for key in ('name', 'description', 'note'):
        if patch.get(key) is not None:
            schema.data[key] = str(patch[key])
    if not str(schema.data.get('name') or '').strip():
        raise invalid('a migration schema has a name')
    schema.write_record()
    return schema.describe()


def schema_remove(project, sid: str) -> List[str]:
    MigSchema(project, sid)
    return project.workspace.remove_prefix(sid + '.') + [project.workspace.remove(sid) or sid]


def _entry_check(entry: dict) -> None:
    if entry.get('process') not in PROCESS_LIST:
        raise invalid(f'the process of a column is one of {PROCESS_LIST}')
    if not entry.get('source') and not entry.get('target'):
        raise invalid('a column entry names a source column, a target column, or both')
    if entry['process'] == 'const' and 'value' not in entry:
        raise invalid('a column of process const has a value')
    for step in entry.get('stepList') or []:
        problem = step_check(step)
        if problem:
            raise invalid(problem)
    if entry.get('choiceMapInline') is not None and not isinstance(entry['choiceMapInline'], dict):
        raise invalid('choiceMapInline is { optionList, onMissing }')


def table_map_check(data: dict) -> dict:
    if not data.get('source'):
        raise invalid('a table map names its source table')
    if data.get('match', 'guid') not in MATCH_LIST:
        raise invalid(f'match is one of {MATCH_LIST}')
    data = dict(data)
    data.setdefault('match', 'guid')
    data.setdefault('write', WRITE_BY_MATCH[data['match']])
    if data['match'] == 'key' and not data.get('matchColumnList'):
        raise invalid('a table found by key names its matchColumnList')
    for entry in data.get('columnList') or []:
        _entry_check(entry)
    return data


def schema_table_set(project, sid: str, source: str, data: dict) -> dict:
    schema = MigSchema(project, sid)
    if not schema.table_map(source):
        raise not_found(f'the schema has no table map of {source}: add the table first')
    data = table_map_check({**data, 'source': source})
    if data.get('target') and data['target'] not in {one['logical'] for one in schema.frozen('target').get('tableList') or []}:
        # a target table not frozen yet: frozen now from the heads of the target
        read = Reading(project, schema.database_of('target'))
        if not read.table(data['target']):
            raise invalid(f'{data["target"]} is not among the tables read of the target')
        schema.write_frozen('target', frozen_build(read, 'target', [data['target']], keep=schema.frozen('target')), f'added {data["target"]}')
    schema.write_table(source, data)
    return {'tableMap': {'key': source, **data}, 'problemList': [one for one in schema_check(schema) if one['where'].startswith(f'table {source}')]}


def schema_column_set(project, sid: str, source: str, entry: dict, index: Optional[int] = None) -> dict:
    """one entry of the columns of a table map: the one of the same source column (or, with no source,
    of the same target column) replaced, else added; index names it when given"""
    schema = MigSchema(project, sid)
    data = dict(schema.table_map(source) or {})
    if not data:
        raise not_found(f'the schema has no table map of {source}')
    _entry_check(entry)
    entry_list = list(data.get('columnList') or [])
    if index is not None and 0 <= int(index) < len(entry_list):
        entry_list[int(index)] = entry
    else:
        found = next((i for i, one in enumerate(entry_list) if (entry.get('source') and one.get('source') == entry['source'])
                      or (not entry.get('source') and not one.get('source') and one.get('target') == entry.get('target'))), None)
        if found is None:
            entry_list.append(entry)
        else:
            entry_list[found] = entry
    data['columnList'] = entry_list
    schema.write_table(source, data)
    return {'tableMap': {'key': source, **data}, 'problemList': [one for one in schema_check(schema) if one['where'].startswith(f'table {source}')]}


def schema_table_remove(project, sid: str, source: str) -> dict:
    schema = MigSchema(project, sid)
    project.workspace.remove(key_table(sid, source))
    return schema.describe()


def schema_choice_set(project, sid: str, data: dict, map_id: str = '') -> dict:
    schema = MigSchema(project, sid)
    if not (data.get('source') or {}).get('choice') or not (data.get('target') or {}).get('choice'):
        raise invalid('an option set map names the option set of the source and of the target: { source: { choice }, target: { choice } }')
    if data.get('onMissing', 'fail') not in ON_MISSING_LIST:
        raise invalid(f'onMissing is one of {ON_MISSING_LIST}')
    map_id = map_id or map_id_of(data['source']['choice'])
    if not re.match(r'^[a-z0-9][a-z0-9-]*$', map_id):
        raise invalid('the key of an option set map is lowercase letters, digits and "-"')
    for side in SIDE_LIST:
        name = data[side]['choice']
        if not schema.index(side).choice_by_name.get(name):
            read = Reading(project, schema.database_of(side))
            if not read.frozen_choice(name):
                raise invalid(f'{name} is not among the option sets read of the {side}')
            schema.write_frozen(side, frozen_build(read, side, [], [name], keep=schema.frozen(side)), f'added the option set {name}')
    data = {'name': data.get('name') or data['source']['choice'], 'source': data['source'], 'target': data['target'],
            'optionList': list(data.get('optionList') or []), 'onMissing': data.get('onMissing') or 'fail'}
    schema.write_choice(map_id, data)
    return {'choiceMap': {'key': map_id, **data}, 'problemList': [one for one in schema_check(schema) if one['where'].startswith(f'option set map {map_id}')]}


def schema_choice_propose(project, sid: str, source_choice: str, target_choice: str) -> dict:
    """a map of two option sets proposed: as frozen, else as read last (setting it freezes them)"""
    schema = MigSchema(project, sid)
    found = {}
    for side, name in (('source', source_choice), ('target', target_choice)):
        found[side] = schema.index(side).choice_by_name.get(name) or Reading(project, schema.database_of(side)).frozen_choice(name)
        if not found[side]:
            raise not_found(f'{name} is not among the option sets read of the {side}')
    return choice_map_build(found['source'].get('displayName') or found['source']['name'], found['source'], found['target'])


def schema_choice_remove(project, sid: str, map_id: str) -> dict:
    schema = MigSchema(project, sid)
    used = [source for source, one in schema.table_map_list() for entry in one.get('columnList') or [] if entry.get('choiceMap') == map_id]
    if used:
        raise invalid(f'the option set map {map_id} is used by columns of {", ".join(sorted(set(used)))}: give them another map first')
    project.workspace.remove(key_choice(sid, map_id))
    return schema.describe()


# ---------- the check

def schema_check(schema: MigSchema) -> List[dict]:
    """what is wrong or undecided, each { level, where, message }: from the schema alone"""
    out: List[dict] = []

    def add(level, where, message):
        out.append({'level': level, 'where': where, 'message': message})
    source_index, target_index = schema.index('source'), schema.index('target')
    choice_map = dict(schema.choice_map_list())
    table_map_list = schema.table_map_list()
    mapped_by_target = {one.get('target'): one for _, one in table_map_list if one.get('target') and not one.get('isSkipped')}
    for map_id, one in sorted(choice_map.items()):
        where = f'option set map {map_id}'
        source = source_index.choice_by_name.get((one.get('source') or {}).get('choice'))
        target = target_index.choice_by_name.get((one.get('target') or {}).get('choice'))
        if not source:
            add('error', where, f'the source has no option set {(one.get("source") or {}).get("choice")} (frozen)')
        if not target:
            add('error', where, f'the target has no option set {(one.get("target") or {}).get("choice")} (frozen)')
        _option_check(add, where, one, source, target)
    for source_logical, one in sorted(table_map_list, key=lambda pair: pair[0]):
        where = f'table {source_logical}'
        source = source_index.table(source_logical)
        if not source:
            add('error', where, f'the source has no table {source_logical} (frozen)')
            continue
        if one.get('isSkipped'):
            continue
        target = target_index.table(one.get('target') or '')
        if not one.get('target'):
            add('warning', where, 'no target table chosen yet: the table is not migrated')
            continue
        if not target:
            add('error', where, f'the target has no table {one["target"]} (frozen)')
            continue
        fed = set()
        for index, entry in enumerate(one.get('columnList') or []):
            col_where = f'{where} · {entry.get("source") or entry.get("target")}'
            process = entry.get('process') or 'undecided'
            scol = source_index.column(source_logical, entry['source']) if entry.get('source') else None
            tcol = target_index.column(target['logical'], entry['target']) if entry.get('target') else None
            if entry.get('source') and not scol:
                add('error', col_where, f'the source table has no column {entry["source"]}')
            if process == 'undecided':
                add('warning', col_where, 'not decided: left out of plans until a process is chosen')
                continue
            if process == 'skip':
                continue
            if not entry.get('target'):
                add('error', col_where, f'a column of process {process} names its target column')
                continue
            if not tcol:
                add('error', col_where, f'the target table has no column {entry["target"]}')
                continue
            fed.add(entry['target'])
            if scol and process == 'copy' and not entry.get('stepList') and not type_compatible(scol.get('type'), tcol.get('type')):
                add('warning', col_where, f'{scol.get("type")} into {tcol.get("type")}: check the value fits')
            if scol and process == 'copy' and scol.get('maxLength') and tcol.get('maxLength') and scol['maxLength'] > tcol['maxLength'] \
                    and not any(step.get('op') in ('truncate', 'check-length') for step in entry.get('stepList') or []):
                add('warning', col_where, f'the source holds up to {scol["maxLength"]} characters, the target {tcol["maxLength"]}: add truncate or check-length')
            if process == 'choice':
                if entry.get('choiceMap'):
                    if entry['choiceMap'] not in choice_map:
                        add('error', col_where, f'no option set map {entry["choiceMap"]}')
                elif entry.get('choiceMapInline') is not None:
                    _option_check(add, col_where, entry['choiceMapInline'], source_index.choice_by_name.get((scol or {}).get('choice')),
                                  target_index.choice_by_name.get(tcol.get('choice')))
                else:
                    add('error', col_where, 'a column of process choice names an option set map, or has one of its own')
            if tcol.get('type') in LOOKUP_TYPE_SET and process == 'copy':
                for logical in tcol.get('targetList') or []:
                    if logical not in mapped_by_target and logical != target['logical']:
                        add('warning', col_where, f'refers to {logical}, which no table map migrates: its records must exist in the target with the same ids')
        is_written = not (one.get('match') == 'key' and (one.get('write') or 'none') == 'none') and one.get('match') != 'pair'
        for column in target.get('columnList') or []:
            if is_written and column.get('isRequired') and column['logical'] not in fed and column['logical'] != target.get('primaryId') \
                    and column.get('isValidForCreate', True) and column['logical'] not in SYSTEM_COLUMN_REASON and column['logical'] not in ('ownerid', 'statecode', 'statuscode'):
                add('warning', where, f'the target column {column["logical"]} is required and fed by nothing')
        if one.get('match') == 'key':
            for match in one.get('matchColumnList') or []:
                if not source_index.column(source_logical, match.get('source') or ''):
                    add('error', where, f'match column {match.get("source")} is not a column of the source table')
                if not target_index.column(target['logical'], match.get('target') or ''):
                    add('error', where, f'match column {match.get("target")} is not a column of the target table')
    return out


def _option_check(add, where: str, one: dict, source: Optional[dict], target: Optional[dict]) -> None:
    target_value = {option.get('value') for option in (target or {}).get('optionList') or []}
    mapped = set()
    for pair in one.get('optionList') or []:
        mapped.add(pair.get('source'))
        if target and pair.get('target') is not None and pair.get('target') not in target_value:
            add('error', where, f'{pair.get("source")} maps to {pair.get("target")}, which the target option set lacks')
    if source:
        lacking = [option.get('value') for option in source.get('optionList') or [] if option.get('value') not in mapped]
        if lacking and (one.get('onMissing') or 'fail') == 'fail':
            add('warning', where, f'values of the source not mapped (a record holding one fails): {", ".join(str(value) for value in lacking[:8])}')


def schema_table_list_of_database(project, database_id: str) -> set:
    """the tables the schemas of the workspace freeze of a database, of concern or looked up"""
    out = set()
    for record in project.workspace.records(KIND_SCHEMA):
        try:
            schema = MigSchema(project, record['key'])
        except Exception:
            continue
        for side in SIDE_LIST:
            if schema.database_of(side) == database_id:
                out |= {one['logical'] for one in schema.frozen(side).get('tableList') or []}
    return out
