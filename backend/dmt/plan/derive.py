"""Deriving a plan (doc/dmt_impl_plan.md): the migration schema (what should happen, as the doc page
draws it) joined with what was read of the two databases (what their schemas really are) into a plan
that says exactly what an execution does, and nothing it has to look up again.

    the migration schema   tables, column mappings, option set mappings, how rows are found (match)
    the two schemas read   entity sets, primary ids, navigation properties, what may be written
    the options            batch size, partitions, concurrency (the plan item of the schema, then the call)
            │ plan_derive
            ▼
    plan.yaml   tableList   per table mapping: names resolved, the columns with their operators
                            (option set mappings inlined), each lookup with how its target id is found
                phaseList   prepare → extract → map → load → fixup, each a list of steps with
                            dependsOn, so steps of one rank run side by side
                problemList what could not be resolved (errors: not executable), what is only described
                            (notes), what is left out (warnings)
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from dmt.core.error import invalid, not_found
from dmt.core.project import Project
from dmt.core.resource import DatabaseStore
from dmt.plan.transform import OP_DESCRIPTIVE, step_check
from dmt.schema.frontend_object import FrontendObject
from dmt.schema.migration_model import TYPE_REAL, MigrationModel, model_build, rank_build
from dmt.schema.database_object import KIND_TABLE_LIST, DatabaseObject
from dmt.schema.schema_check import schema_hash, schema_of_model
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, SchemaIndex
from dmt.util.fileio import hash_data
from dmt.util.ids import time_now

PLAN_FORMAT = 'dmt.plan/1'

PLAN_OPTION_DEFAULT = {
    'batchSize': 500,                # rows per batch file (one task of a load)
    'extractPartitionCount': 4,      # ranges of ids read side by side per table: 1, 2, 4, 8, 16
    'maxConcurrency': 8,             # tasks in flight at once in an execution
    'taskRetryMax': 3,               # attempts of a task failing as a whole
    'onLookupMissing': 'fail',       # a lookup whose target is not found: fail (dead letter) | null
    'stateSeparate': True,           # statecode / statuscode written after the load, by update
    'sampleRate': 1.0,               # the share of the rows a verification reads back
}

WRITE_BY_MATCH = {'guid': 'upsert', 'key': 'none', 'pair': 'associate'}
WRITE_LIST = ['upsert', 'create-missing', 'none', 'associate']
STATE_COLUMN_SET = {'statecode', 'statuscode'}
AUDIT_COLUMN_SET = {'createdby', 'modifiedby', 'modifiedon'}
SYSTEM_COLUMN_SET = AUDIT_COLUMN_SET | {'createdon', 'overriddencreatedon', 'importsequencenumber', 'versionnumber'}


class Problem:
    def __init__(self):
        self.list: List[dict] = []

    def add(self, level: str, where: str, message: str) -> None:
        self.list.append({'level': level, 'where': where, 'message': message})

    def error(self, where, message):
        self.add('error', where, message)

    def warning(self, where, message):
        self.add('warning', where, message)

    def note(self, where, message):
        self.add('note', where, message)

    @property
    def error_count(self) -> int:
        return sum(1 for one in self.list if one['level'] == 'error')


def schema_model_read(project: Project, category: Optional[str] = None, object_ref: Optional[str] = None) -> Tuple[FrontendObject, MigrationModel]:
    schema = project.schema
    ref = object_ref or schema.get('object')
    if not ref:
        raise invalid('the project names no migration schema: set schema.object in dmt-project.yaml (schema/bind)')
    obj = FrontendObject(project.doc_dir, ref)
    model = model_build(category or schema.get('category') or 'real', obj.item_list())
    return obj, model


def _schema_of(project: Project, database: dict, model: MigrationModel, problem: Problem) -> Tuple[dict, dict]:
    """the schema a side is planned against: what was read of the database (every canvas joined, each
    table as it was read last), else what the items say (a warning). With it, the names of every table
    of the database as they were listed last: copied into the plan, where they stay as they are"""
    known = DatabaseObject(project, database['id'])
    name_doc = known.name_list_get(KIND_TABLE_LIST) or {}
    name_list = {'time': name_doc.get('time'), 'itemList': [{'logical': one['logical'], 'name': one.get('name') or ''} for one in name_doc.get('itemList') or []]}
    found = known.schema_known()
    wanted = {table['logical'] for table in model.table_list_of(database['schemaDb'])}
    read = {table['logical'] for table in found['schema']['tableList']}
    if wanted and wanted <= read:
        return found['schema'], {'hash': found['meta']['hash'], 'time': found['meta']['time'], 'tableCount': found['meta']['tableCount'], 'tableNameList': name_list}
    schema = schema_of_model(model, database['schemaDb'])
    missing = sorted(wanted - read)
    problem.warning(database['id'], ('the tables of the migration schema were not read from the database' if not read else f'not read from the database: {", ".join(missing[:8])}')
                    + ': planned against what the migration schema says (names of entity sets and navigation properties guessed). Run "Scan: tables of the migration schema" on the database first.')
    return schema, {'hash': schema_hash(schema), 'time': None, 'isFromSchema': True, 'tableNameList': name_list}


def _table_ref(index: SchemaIndex, logical: str) -> Optional[dict]:
    table = index.table(logical)
    if not table:
        return None
    return {'logical': logical, 'entitySet': table.get('entitySet'), 'primaryId': table.get('primaryId')}


def _column_logical(table_item: dict, column_id: Optional[str]) -> Optional[str]:
    if column_id is None:
        return None
    for column in table_item.get('columnList') or []:
        if column['id'] == column_id or column.get('logical') == column_id:
            return column.get('logical') or column['id']
    return column_id


def _column_item(table_item: dict, logical: str) -> dict:
    return next((column for column in table_item.get('columnList') or [] if (column.get('logical') or column['id']) == logical), {})


def plan_derive(project: Project, source_id: str, target_id: str, category: Optional[str] = None, option: Optional[dict] = None,
                name: str = '') -> dict:
    database_store = DatabaseStore(project)
    source_db = database_store.get(source_id)
    target_db = database_store.get(target_id)
    obj, model = schema_model_read(project, category)
    problem = Problem()
    for text in model.problem_list:
        problem.error('schema', text)
    if obj.type_id != TYPE_REAL:
        problem.warning('schema', f'the object is of the type {obj.type_id}, made for illustration: only {TYPE_REAL} carries what an execution needs (values of defaults, operators that do something, how rows are found)')
    side_db = {'source': source_db['schemaDb'], 'target': target_db['schemaDb']}
    for side, db in side_db.items():
        if not model.table_list_of(db):
            problem.error(side, f'the migration schema has no table of the database {db} (schemaDb of {source_id if side == "source" else target_id})')
    source_schema, source_read = _schema_of(project, source_db, model, problem)
    target_schema, target_read = _schema_of(project, target_db, model, problem)
    source_index, target_index = SchemaIndex(source_schema), SchemaIndex(target_schema)
    plan_option = {**PLAN_OPTION_DEFAULT, **(((model.plan or {}).get('option')) or {}), **(option or {})}
    for key in plan_option:
        if key not in PLAN_OPTION_DEFAULT:
            problem.warning('option', f'unknown option {key}')

    table_list: List[dict] = []
    for mapping in model.mapping_table_by_key.values():
        if mapping.get('isSkipped'):
            problem.note(mapping['key'], 'skipped (isSkipped)')
            continue
        table = _table_plan(model, mapping, source_index, target_index, side_db, plan_option, problem)
        if table:
            table_list.append(table)
    _lookup_resolve(table_list, model, target_index, problem)
    rank = rank_build([table['key'] for table in table_list], lambda key: _refer_of(table_list, key))
    for table in table_list:
        table['rank'] = rank['rankByKey'].get(table['key'], 1)
        for column in table['columnList']:
            lookup = column.get('lookup')
            if lookup and (table['key'], lookup.get('table')) in rank['cycleSet']:
                column['phase'] = 'fixup'
                problem.note(column['where'], 'the lookup closes a cycle of lookups: written after the load (fixup)')
    table_list.sort(key=lambda one: (one['rank'], one['pair']))
    phase_list = _phase_build(table_list, problem)

    plan = {
        'format': PLAN_FORMAT,
        'schema': {'object': obj.ref, 'objectName': obj.name, 'type': obj.type_id, 'category': model.category,
                   'itemList': model.item_head_list},
        'source': {'database': source_id, 'name': source_db.get('name'), 'schemaDb': side_db['source'], 'schemaRead': source_read},
        'target': {'database': target_id, 'name': target_db.get('name'), 'schemaDb': side_db['target'], 'schemaRead': target_read},
        'option': plan_option,
        'tableList': table_list,
        'phaseList': phase_list,
        'problemList': problem.list,
        'isExecutable': problem.error_count == 0,
    }
    plan['hash'] = hash_data(plan)
    plan['name'] = name or f'{model.category}: {source_db.get("name")} → {target_db.get("name")}'
    plan['timeCreated'] = time_now()
    return plan


def _table_plan(model: MigrationModel, mapping: dict, source_index: SchemaIndex, target_index: SchemaIndex, side_db: dict,
                option: dict, problem: Problem) -> Optional[dict]:
    where = mapping['key']
    source_item = model.table_by_key.get(mapping.get('source'))
    target_item = model.table_by_key.get(mapping.get('target'))
    if not source_item or not target_item:
        problem.error(where, 'the tables of the mapping are not both found')
        return None
    if source_item.get('db') != side_db['source'] or target_item.get('db') != side_db['target']:
        problem.error(where, f'the mapping is from {source_item.get("db")} to {target_item.get("db")}, the plan from {side_db["source"]} to {side_db["target"]}')
        return None
    source = _table_ref(source_index, source_item['logical'])
    target = _table_ref(target_index, target_item['logical'])
    if not source:
        problem.error(where, f'the source table {source_item["logical"]} is not in the source database')
    if not target:
        problem.error(where, f'the target table {target_item["logical"]} is not in the target database')
    if not source or not target:
        return None
    match = mapping.get('match') or 'guid'
    if match not in WRITE_BY_MATCH:
        problem.error(where, f'match is guid, key or pair, not {match}')
        return None
    write = mapping.get('write') or WRITE_BY_MATCH[match]
    if write not in WRITE_LIST:
        problem.error(where, f'write is one of {WRITE_LIST}, not {write}')
        return None
    if match == 'pair' and write != 'associate':
        problem.error(where, 'the rows of an intersect table (match pair) are written by associating')
    pair = model.pair_of(mapping)
    table = {'key': mapping['key'], 'pair': pair, 'label': mapping.get('label') or f'{source_item.get("name") or source["logical"]} → {target_item.get("name") or target["logical"]}',
             'match': match, 'write': write, 'source': {**source, 'key': source_item['key']}, 'target': {**target, 'key': target_item['key']},
             'columnList': [], 'abandonList': [], 'matchColumnList': []}
    if match == 'key':
        match_list = mapping.get('matchColumnList') or []
        if not match_list:
            problem.error(where, 'a table found by certain columns (match key) names them: matchColumnList [{ source, target, stepList? }]')
        for one in match_list:
            src = _column_logical(source_item, one.get('source'))
            dst = _column_logical(target_item, one.get('target'))
            if not source_index.column(source['logical'], src):
                problem.error(where, f'the match column {src} is not in the source table')
            if not target_index.column(target['logical'], dst):
                problem.error(where, f'the match column {dst} is not in the target table')
            step_list = _step_list_resolve(model, one.get('stepList') or [], f'{where}.match.{src}', problem, target_index, target['logical'], dst)
            table['matchColumnList'].append({'source': src, 'target': dst, 'stepList': step_list})
    if match == 'pair':
        rel = target_index.many_to_many_by_intersect.get(target['logical'])
        if not rel:
            problem.error(where, f'no many-to-many relationship of the target has the intersect table {target["logical"]}')
        else:
            table['relationship'] = {'schema': rel['schema'], 'table1': _table_ref(target_index, rel['table1']), 'column1': rel['column1'],
                                     'navigation1': rel.get('navigation1'), 'table2': _table_ref(target_index, rel['table2']), 'column2': rel['column2']}
    if write == 'none':
        return table
    column_mapping_list = model.mapping_column_list_of(mapping)
    if mapping.get('isTableLevel') and not column_mapping_list:
        column_mapping_list = _table_level_column_list(source_index, target_index, source['logical'], target['logical'])
        problem.note(where, f'mapped as a whole table: {len(column_mapping_list)} columns of the same names copied')
    for column_mapping in column_mapping_list:
        column = _column_plan(model, table, source_item, target_item, column_mapping, source_index, target_index, option, problem)
        if column:
            table['columnList'].append(column)
    if write in ('upsert',) and not any(column['target'] == target['primaryId'] for column in table['columnList']):
        problem.error(where, f'a table loaded with the ids of the source (match guid) maps its primary id {target["primaryId"]}')
    mapped = {column['target'] for column in table['columnList']} | {one['target'] for one in table['matchColumnList']}
    if match != 'pair':
        for real in target_index.table(target['logical']).get('columnList') or []:
            if real.get('isRequired') and real['logical'] not in mapped and real['logical'] != target['primaryId'] and real.get('isValidForCreate', True):
                problem.warning(where, f'the required column {real["logical"]} of the target is mapped by nothing: a new row is refused unless it has a default')
    return table


def _table_level_column_list(source_index, target_index, source_logical, target_logical) -> List[dict]:
    out = []
    target_column = target_index.column_by_table.get(target_logical, {})
    source_table = source_index.table(source_logical)
    for column in source_index.table(source_logical).get('columnList') or []:
        logical = column['logical']
        real = target_column.get(logical)
        if not real or logical == source_table.get('primaryId') or real.get('isValidForCreate') is False or logical in SYSTEM_COLUMN_SET:
            continue
        if column.get('type') in LOOKUP_TYPE_SET:
            continue
        out.append({'key': f'table-level.{logical}', 'id': logical, 'source': logical, 'target': logical, 'kind': 'copy', 'stepList': []})
    return out


def _step_list_resolve(model: MigrationModel, step_list: List[dict], where: str, problem: Problem,
                       target_index: SchemaIndex, target_table: str, target_column: Optional[str]) -> List[dict]:
    out = []
    for step in step_list:
        step = dict(step)
        op = step.get('op')
        if op in OP_DESCRIPTIVE:
            text = ': '.join(filter(None, [step.get('name'), step.get('description')]))
            problem.note(where, f'described, not executed: {text}' if text else 'a step only described')
        elif op == 'choice':
            mapping = model.mapping_choice_by_key.get(step.get('mapping'))
            if not mapping:
                problem.error(where, f'the option set mapping {step.get("mapping")} is not found')
            else:
                step['map'] = {str(one.get('from')): one.get('to') for one in mapping.get('optionList') or []}
                step.setdefault('name', mapping.get('label'))
                real = target_index.column(target_table, target_column) if target_column else None
                real_choice = target_index.choice_by_name.get((real or {}).get('choice') or '') if real else None
                if real_choice:
                    value_set = {option.get('value') for option in real_choice.get('optionList') or []}
                    for value in step['map'].values():
                        if value is not None and value not in value_set:
                            problem.error(where, f'{mapping["key"]} maps to {value}, which the option set {real_choice["name"]} of the target does not have')
        else:
            message = step_check(step)
            if message:
                problem.error(where, message)
        out.append(step)
    return out


def _column_plan(model, table, source_item, target_item, column_mapping, source_index, target_index, option, problem) -> Optional[dict]:
    where = column_mapping.get('key') or f'{table["key"]}.{column_mapping.get("id")}'
    kind = column_mapping.get('kind') or 'copy'
    step_list_raw = column_mapping.get('stepList') or []
    source_logical = _column_logical(source_item, column_mapping.get('source'))
    target_logical = _column_logical(target_item, column_mapping.get('target'))
    if kind == 'abandon' or target_logical is None or any(step.get('op') == 'abandon' for step in step_list_raw):
        table['abandonList'].append({'source': source_logical, 'key': where, 'note': column_mapping.get('note') or column_mapping.get('label') or ''})
        return None
    real_target = target_index.column(table['target']['logical'], target_logical)
    if not real_target:
        problem.error(where, f'the target column {target_logical} is not in {table["target"]["logical"]}')
        return None
    if kind != 'default' and source_logical is None:
        problem.error(where, 'the column mapping names no source column (only a default has none)')
        return None
    real_source = source_index.column(table['source']['logical'], source_logical) if source_logical else None
    if source_logical and not real_source:
        problem.error(where, f'the source column {source_logical} is not in {table["source"]["logical"]}')
        return None
    phase = 'load'
    note = ''
    if target_logical == 'createdon':
        if target_index.column(table['target']['logical'], 'overriddencreatedon'):
            target_logical = 'overriddencreatedon'
            real_target = target_index.column(table['target']['logical'], target_logical)
            note = 'createdon is written as overriddencreatedon, the only way to keep it'
            problem.note(where, note)
        else:
            problem.warning(where, 'createdon cannot be set and the target has no overriddencreatedon: left out')
            return None
    elif real_target.get('isValidForCreate') is False and table['write'] in ('upsert', 'create-missing'):
        is_audit = target_logical in AUDIT_COLUMN_SET
        (problem.note if is_audit else problem.warning)(where, f'{target_logical} is set by the system and cannot be written'
                                                         + ('; restore it after the migration (plan-post: audit)' if is_audit else '') + ': left out')
        return None
    if target_logical in STATE_COLUMN_SET and option.get('stateSeparate'):
        phase = 'fixup'
    step_list = _step_list_resolve(model, step_list_raw, where, problem, target_index, table['target']['logical'], target_logical)
    column = {'key': where, 'name': column_mapping.get('name') or target_logical, 'source': source_logical, 'target': target_logical,
              'kind': kind, 'type': real_target.get('type'), 'stepList': [step for step in step_list if step.get('op') not in OP_DESCRIPTIVE],
              'phase': phase, 'where': where}
    if note:
        column['note'] = note
    if kind == 'default':
        if 'value' not in column_mapping:
            problem.error(where, 'a default names its value (value)')
        column['value'] = column_mapping.get('value')
        column['source'] = None
    for step in column['stepList']:
        for name in re.findall(r'\{([A-Za-z0-9_]+)\}', str(step.get('template') or '')):
            if name != 'value':
                column.setdefault('readList', []).append(name)
    item_column = _column_item(target_item, target_logical) or _column_item(target_item, column_mapping.get('target') or '')
    is_lookup = real_target.get('type') in LOOKUP_TYPE_SET or kind == 'lookup' or bool(item_column.get('lookup'))
    if is_lookup:
        column['lookup'] = {'refer': item_column.get('lookup'), 'targetList': real_target.get('targetList') or [],
                            'navigation': real_target.get('navigation'), 'navigationByTarget': real_target.get('navigationByTarget'),
                            'onMissing': column_mapping.get('onMissing') or option.get('onLookupMissing')}
        column['sourceIsLookup'] = bool(real_source and real_source.get('type') in LOOKUP_TYPE_SET)
    max_length = real_target.get('maxLength')
    if max_length and real_source and real_source.get('maxLength') and int(real_source['maxLength']) > int(max_length) \
            and not any(step.get('op') in ('truncate', 'check-length') for step in column['stepList']):
        problem.warning(where, f'the source holds {real_source["maxLength"]} characters, the target {max_length}: a longer value is refused by the target (add check-length or truncate)')
    return column


def _lookup_resolve(table_list: List[dict], model: MigrationModel, target_index: SchemaIndex, problem: Problem) -> None:
    """how the target id of each lookup is found: the table it refers to, and how that table's rows are
    carried over (the same ids: same-id; found by columns: idmap)"""
    by_target_logical: Dict[str, dict] = {table['target']['logical']: table for table in table_list}
    for table in table_list:
        for column in table['columnList']:
            lookup = column.get('lookup')
            if not lookup:
                continue
            refer_item = model.table_by_key.get(lookup.pop('refer', None) or '')
            logical = (refer_item or {}).get('logical') or (lookup['targetList'][0] if lookup['targetList'] else None)
            refer = by_target_logical.get(logical)
            lookup['targetTable'] = logical
            target_ref = _table_ref(target_index, logical) if logical else None
            if not target_ref:
                problem.error(column['where'], f'the lookup refers to {logical}, which the target does not have')
                lookup['strategy'] = 'error'
                continue
            lookup['entitySet'] = target_ref['entitySet']
            nav_by = lookup.pop('navigationByTarget', None) or {}
            if nav_by.get(logical):
                lookup['navigation'] = nav_by[logical]
            if table['match'] != 'pair' and not lookup.get('navigation'):
                problem.error(column['where'], f'no navigation property of {table["target"]["logical"]}.{column["target"]} is known (read the tables of the target: Scan: tables of the migration schema)')
            if not refer:
                lookup['strategy'] = 'same-id'
                problem.warning(column['where'], f'the lookup refers to {logical}, which no table mapping carries over: its ids are written as they are, so the rows must exist in the target with the same ids')
                continue
            lookup['table'] = refer['key']
            lookup['strategy'] = 'idmap' if refer['match'] == 'key' else 'same-id'


def _refer_of(table_list: List[dict], key: str) -> List[str]:
    table = next(one for one in table_list if one['key'] == key)
    return [column['lookup']['table'] for column in table['columnList'] if column.get('lookup', {}).get('table')]


def _step_id(kind: str, table: dict) -> str:
    return f'{kind}.{table["pair"]}'


def _phase_build(table_list: List[dict], problem: Problem) -> List[dict]:
    prepare = [{'id': 'check.source', 'kind': 'check-connection', 'side': 'source', 'dependsOn': []},
               {'id': 'check.target', 'kind': 'check-connection', 'side': 'target', 'dependsOn': []},
               {'id': 'check.schema', 'kind': 'check-schema', 'dependsOn': ['check.source', 'check.target']}]
    extract_by_source: Dict[str, dict] = {}
    for table in table_list:
        logical = table['source']['logical']
        step = extract_by_source.get(logical)
        if not step:
            step = {'id': f'extract.{logical}', 'kind': 'extract', 'source': table['source'], 'columnList': [], 'tableList': [], 'dependsOn': ['check.schema']}
            extract_by_source[logical] = step
        step['tableList'].append(table['key'])
        name_list = [c['source'] for c in table['columnList'] if c.get('source')] + [one['source'] for one in table['matchColumnList']]
        name_list += [name for c in table['columnList'] for name in c.get('readList') or []]
        lookup_set = {c['source'] for c in table['columnList'] if c.get('sourceIsLookup')}
        for name in name_list:
            if name and name != table['source']['primaryId'] and not any(one['logical'] == name for one in step['columnList']):
                step['columnList'].append({'logical': name, 'isLookup': name in lookup_set})
        table['extractStep'] = step['id']
    map_list, load_list, fixup_list = [], [], []
    by_key = {table['key']: table for table in table_list}
    for table in table_list:
        if table['write'] != 'none':
            depend = [table['extractStep']]
            for column in table['columnList']:
                lookup = column.get('lookup') or {}
                refer = by_key.get(lookup.get('table'))
                if not refer or column['phase'] != 'load' or refer['key'] == table['key']:
                    continue
                depend.append(_step_id('map' if lookup['strategy'] == 'idmap' else 'load', refer))
            load_list.append({'id': _step_id('load', table), 'kind': 'load', 'table': table['key'], 'write': table['write'], 'rank': table['rank'], 'dependsOn': _unique(depend)})
            table['loadStep'] = _step_id('load', table)
        if table['match'] == 'key':
            depend = [table['loadStep']] if table['write'] != 'none' else [table['extractStep']]
            map_list.append({'id': _step_id('map', table), 'kind': 'idmap', 'table': table['key'], 'dependsOn': depend})
            table['mapStep'] = _step_id('map', table)
        deferred = [column for column in table['columnList'] if column['phase'] == 'fixup']
        if deferred and table['write'] != 'none':
            depend = [table['loadStep']]
            for column in deferred:
                refer = by_key.get((column.get('lookup') or {}).get('table'))
                if refer:
                    depend.append(_step_id('map' if column['lookup']['strategy'] == 'idmap' else 'load', refer))
            if table['match'] == 'key':
                depend.append(table['mapStep'])
            fixup_list.append({'id': _step_id('fixup', table), 'kind': 'fixup', 'table': table['key'], 'dependsOn': _unique(depend)})
    step_id_set = {step['id'] for step in prepare} | {step['id'] for step in extract_by_source.values()} | \
        {step['id'] for step in map_list + load_list + fixup_list}
    for step in map_list + load_list + fixup_list:
        for depend in step['dependsOn']:
            if depend not in step_id_set:
                problem.error(step['id'], f'the step depends on {depend}, which the plan does not have')
    return [
        {'id': 'prepare', 'name': 'Prepare', 'stepList': prepare},
        {'id': 'extract', 'name': 'Extract', 'stepList': list(extract_by_source.values())},
        {'id': 'map', 'name': 'Map ids', 'stepList': map_list},
        {'id': 'load', 'name': 'Load', 'stepList': load_list},
        {'id': 'fixup', 'name': 'Fix up', 'stepList': fixup_list},
    ]


def _unique(item_list: List[str]) -> List[str]:
    out = []
    for item in item_list:
        if item not in out:
            out.append(item)
    return out


def plan_step_list(plan: dict) -> List[dict]:
    return [{**step, 'phase': phase['id']} for phase in plan.get('phaseList') or [] for step in phase.get('stepList') or []]


def plan_table(plan: dict, key: str) -> dict:
    table = next((one for one in plan.get('tableList') or [] if one['key'] == key), None)
    if not table:
        raise not_found(f'the plan has no table {key}')
    return table
