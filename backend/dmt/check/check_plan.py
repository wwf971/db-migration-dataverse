"""The check plan (doc/chk_impl.md#the-check-plan): a series of check actions, each fully said, on the
databases the plan is given. Items of the workspace object, in one partition:

    {id}                  check-plan       { name, description, note, paramList, option, actionIdList }
    {id}.action.{action}  check-action     one action: what it checks and how (doc/chk_impl_action.md)
    {id}.choice.{map}     mig-choice-map   an option set map of the plan's own: the kind a migration
                                           schema keeps its maps as, between option sets of two database
                                           parameters

    {id}.scope.{scope}    scope            a scope of the plan's own (dmt/scope): tables, or option sets

    parameter   { id, type: database, database, connection? | pool? }    a database instance, and what it
                  tableScope?, choiceScope?                               is reached through when the plan runs;
                                                                          the scopes saying which of its tables
                                                                          and option sets are of concern
                { id, type: mig-schema, schema }                          a migration schema, whose table
                                                                          maps and option set maps the
                                                                          actions may take their rules from

A plan reads nothing from a database: the tables and option sets it names are those **of concern** of
each database parameter, the active reading of its database (DatabaseObject.reading_active) narrowed
by the scopes the parameter names (dmt/scope/scope_set.py; none: everything read), computed each time
the plan is resolved. Everything of the plan works on them: what an action may name, what a form
offers, what is suggested. What an action takes from a
parameter it names by reference (from: table-map), and what it defines itself is inline; resolving
a plan (PlanResolver) follows every reference and compiles every action into its spec, with the
problems met: what an execution freezes, and what the pages draw.

Start reading at PlanResolver.action_resolve; the store (CheckPlan) and the calls of the apis follow.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from dmt.check.check_action import ACTION_KIND_BY_ID, step_list_column_list
from dmt.check.check_rule import (RuleContext, compare_count_of, identify_check, identify_compile, identify_of_table_map, rule_check, rule_compile,
                                  rule_list_of_table_map, rule_list_propose)
from dmt.core.error import conflict, invalid, not_found
from dmt.core.isolation import folder_for, references_of
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore, folder_describe
from dmt.core.workspace_object import folder_is_example
from dmt.scope.scope_group import group_id_list_resolve
from dmt.scope.scope_set import reading_scoped, scope_ref_check
from dmt.scope.scope_store import ScopeStore
from dmt.etl import filter_check, filter_column_list, filter_is_empty, filter_text
from dmt.mig.mig_schema import KIND_CHOICE_MAP, KIND_SCHEMA, ON_MISSING_LIST, MigSchema, choice_map_build, map_id_of
from dmt.schema.database_object import DatabaseObject
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET, SchemaIndex
from dmt.suggest import EXCLUDE_DEFAULT
from dmt.util.fileio import hash_data
from dmt.util.ids import id_new, name_default, time_now

KIND_PLAN = 'check-plan'
KIND_ACTION = 'check-action'
ROOT_PATH = '/check'
PARAM_TYPE_LIST = ['database', 'mig-schema']
PARAM_ID_REGEX = re.compile(r'^[a-z][a-z0-9-]{0,31}$')
OPTION_DEFAULT = {'batchSize': 1000, 'pageSize': 500, 'maxConcurrency': 4, 'sampleMax': 100, 'retryMax': 3}
OPTION_LIMIT = {'batchSize': (1, 100000), 'pageSize': (1, 5000), 'maxConcurrency': (1, 64), 'sampleMax': (0, 5000), 'retryMax': (1, 10)}
RULE_FROM_LIST = ['inline', 'table-map']
SCOPE_KEY_BY_TYPE = {'table': 'tableScope', 'choice': 'choiceScope'}
CONFIG_COLUMN_EXCLUDE = 'check.columnMatchExcludeList'


def key_action(pid: str, aid: str) -> str:
    return f'{pid}.action.{aid}'


def key_choice(pid: str, map_id: str) -> str:
    return f'{pid}.choice.{map_id}'


def plan_path(pid: str, *part: str) -> str:
    return '/'.join([f'{ROOT_PATH}/plan/{pid}', *part])


def option_resolve(project, option: Optional[dict] = None) -> dict:
    """the defaults, the config of the workspace, what the plan says"""
    out = dict(OPTION_DEFAULT)
    try:
        from dmt.core.app_config import AppConfig
        value = AppConfig(project).get()['value']
        out['batchSize'] = value.get('check.batchSize', out['batchSize'])
        out['maxConcurrency'] = value.get('check.maxConcurrency', out['maxConcurrency'])
    except Exception:
        pass
    for key, value in (option or {}).items():
        if key not in OPTION_DEFAULT:
            raise invalid(f'a check plan has no option {key}: {sorted(OPTION_DEFAULT)}')
        if value is None or value == '':
            continue
        low, high = OPTION_LIMIT[key]
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            raise invalid(f'the option {key} is a whole number from {low} to {high}')
        out[key] = value
    return out


def column_exclude_list(project, said: Optional[List[str]] = None) -> List[str]:
    """the columns left out when the columns of two tables are matched: what is said, else the config
    of the workspace (check.columnMatchExcludeList), else the default"""
    if said is not None:
        if not isinstance(said, list) or any(not isinstance(one, str) for one in said):
            raise invalid('the columns left out are a list of logical or display names')
        return [one.strip() for one in said if one.strip()]
    try:
        from dmt.core.app_config import AppConfig
        value = AppConfig(project).get()['value'].get(CONFIG_COLUMN_EXCLUDE)
        if isinstance(value, list):
            return [str(one) for one in value]
    except Exception:
        pass
    return list(EXCLUDE_DEFAULT)


# ---------- resolving: every reference followed, every action compiled

class PlanResolver:
    """a plan against what it is given: its parameters looked up, its actions compiled. Whatever
    cannot be resolved is a problem ({ level, where, message }), never an exception"""

    def __init__(self, project, param_list: List[dict], choice_map_by_key: Optional[Dict[str, dict]] = None, option: Optional[dict] = None):
        self.project = project
        self.param_list = list(param_list or [])
        self.param_by_id = {str(one.get('id')): one for one in self.param_list}
        self.choice_map_by_key = dict(choice_map_by_key or {})
        self.option = option or dict(OPTION_DEFAULT)
        self.problem_list: List[dict] = []
        self._reading: Dict[str, Optional[dict]] = {}
        self._reading_all: Dict[str, Optional[dict]] = {}
        self._schema: Dict[str, Optional[MigSchema]] = {}
        self.table_used: Dict[str, Dict[str, dict]] = {}

    def problem(self, level: str, where: str, message: str) -> None:
        self.problem_list.append({'level': level, 'where': where, 'message': message})

    @property
    def error_count(self) -> int:
        return sum(1 for one in self.problem_list if one['level'] == 'error')

    # ----- parameters
    def reading_all(self, param_id: str) -> Optional[dict]:
        """everything read of the database of a parameter, its active reading: { schema, tableFrom,
        choiceFrom, meta }; None when it is none"""
        if param_id not in self._reading_all:
            param = self.param_by_id.get(param_id) or {}
            found = None
            if param.get('type') == 'database':
                try:
                    found = DatabaseObject(self.project, str(param.get('database') or '')).reading_active()
                except Exception:
                    found = None
            self._reading_all[param_id] = found
        return self._reading_all[param_id]

    def reading(self, param_id: str) -> Optional[dict]:
        """What is of concern of a database parameter (doc/chk_impl.md#of-concern): its active reading
        narrowed by the scopes the parameter names: { schema, tableFrom, choiceFrom, meta, index,
        concern, problemList }; None when nothing was read. Every table and option set the plan names,
        offers or suggests is taken from here"""
        if param_id not in self._reading:
            param = self.param_by_id.get(param_id) or {}
            read = self.reading_all(param_id)
            found = None
            if read is not None:
                found = reading_scoped(self.project, read, param.get('tableScope'), param.get('choiceScope'))
                found['index'] = SchemaIndex(found['schema'])
            self._reading[param_id] = found
        return self._reading[param_id]

    def schema(self, param_id: str) -> Optional[MigSchema]:
        if param_id not in self._schema:
            param = self.param_by_id.get(param_id) or {}
            found = None
            if param.get('type') == 'mig-schema':
                try:
                    found = MigSchema(self.project, str(param.get('schema') or ''))
                except Exception:
                    found = None
            self._schema[param_id] = found
        return self._schema[param_id]

    def param_describe_list(self) -> List[dict]:
        """the parameters with what each stands for, its problems said: a database with what it is
        reached through and its active reading, a schema with its two databases"""
        out = []
        databases, connections, pools = DatabaseStore(self.project), ConnectionStore(self.project), PoolStore(self.project)
        for param in self.param_list:
            where = f'parameter {param.get("id")}'
            one = dict(param)
            if param.get('type') == 'database':
                database = databases.folder.find(str(param.get('database') or ''))
                if not database:
                    self.problem('error', where, f'no database {param.get("database")}')
                    out.append({**one, 'name': str(param.get('database') or ''), 'isMissing': True})
                    continue
                database = databases.describe(database)
                one.update({'name': database.get('name') or database['id'], 'isExample': bool(database.get('isExample')), 'api': database.get('api')})
                if param.get('pool'):
                    pool = pools.folder.find(param['pool'])
                    if not pool:
                        self.problem('error', where, f'no connection pool {param["pool"]}')
                    elif pool.get('database') != database['id']:
                        self.problem('error', where, f'the pool {pool.get("name")} is of another database')
                    else:
                        one.update({'throughName': pool.get('name') or param['pool'], 'throughPath': f'/pool/{param["pool"]}'})
                else:
                    connection_id = param.get('connection') or database.get('connection')
                    connection = connections.folder.find(connection_id) if connection_id else None
                    if not connection_id:
                        self.problem('error', where, f'the database {one["name"]} is reached through no connection: bind one to it, or name one here')
                    elif not connection:
                        self.problem('error', where, f'no connection {connection_id}')
                    elif connection_id not in database.get('connectionList', []):
                        self.problem('error', where, f'the connection {connection.get("name") or connection_id} does not reach the database {one["name"]}')
                    else:
                        one.update({'connection': connection_id, 'throughName': connection.get('name') or connection_id, 'throughPath': f'/connection/{connection_id}',
                                    'isConnectionDefault': not param.get('connection')})
                reading = self.reading(param['id'])
                meta = (reading or {}).get('meta') or {}
                one['reading'] = {key: meta.get(key) for key in ('time', 'tableCount', 'choiceCount', 'canvasCount', 'hash')}
                # what is of concern of it: everything read, or what its scopes keep of it
                one['concern'] = (reading or {}).get('concern') or {'tableCount': 0, 'tableTotal': 0, 'choiceCount': 0, 'choiceTotal': 0}
                if not ((self.reading_all(param['id']) or {}).get('meta') or {}).get('tableCount'):
                    self.problem('error', where, f'nothing was read of the tables of {one["name"]}: run a scan of tables on it first')
                for said in (reading or {}).get('problemList') or []:
                    self.problem(said['level'], where, said['message'])
            elif param.get('type') == 'mig-schema':
                schema = self.schema(param['id'])
                if not schema:
                    self.problem('error', where, f'no migration schema {param.get("schema")}')
                    out.append({**one, 'name': str(param.get('schema') or ''), 'isMissing': True})
                    continue
                one.update({'name': schema.data.get('name') or schema.id, 'isExample': folder_is_example(schema.partition), 'source': schema.database_of('source'), 'target': schema.database_of('target'),
                            'tableMapCount': len(schema.table_map_list()), 'choiceMapCount': len(schema.choice_map_list()), 'versionByKey': schema.version_by_key()})
            else:
                self.problem('error', where, f'a parameter is one of {PARAM_TYPE_LIST}')
            out.append(one)
        return out

    # ----- what an action names
    def table_side(self, ref: Optional[dict], side: str, where: str) -> Optional[dict]:
        """a table of a database parameter, as its active reading has it: { param, database,
        databaseName, table, from }; None when it cannot be found (said)"""
        param = self.param_by_id.get(str((ref or {}).get('param') or ''))
        if not param or param.get('type') != 'database':
            self.problem('error', where, f'the {side} table names a database parameter of the plan, not {(ref or {}).get("param") or "nothing"}')
            return None
        reading = self.reading(param['id'])
        logical = str((ref or {}).get('table') or '')
        table = reading['index'].table(logical) if reading else None
        if not table:
            read = self.reading_all(param['id'])
            scope = ((reading or {}).get('concern') or {}).get('tableScope') or {}
            if read and any(one['logical'] == logical for one in read['schema']['tableList']):
                self.problem('error', where, f'the table {logical} is not among the tables of concern of the parameter {param["id"]}: its scope {scope.get("text") or scope.get("name") or scope.get("scope") or ""} leaves it out')
            else:
                self.problem('error', where, f'the active reading of the parameter {param["id"]} has no table {logical}' + ('' if reading else ' (nothing was read of it)'))
            return None
        self.table_used.setdefault(param['id'], {})[table['logical']] = table
        database = DatabaseStore(self.project).folder.find(str(param.get('database') or '')) or {}
        return {'param': param['id'], 'database': param.get('database'), 'databaseName': database.get('name') or param.get('database'),
                'table': {key: table.get(key) for key in ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')}, 'from': reading['tableFrom'].get(table['logical'])}

    def choice_by(self, param_id: str) -> Dict[str, dict]:
        reading = self.reading(param_id)
        return reading['index'].choice_by_name if reading else {}

    def choice_map_get(self, ref: dict) -> Tuple[Optional[dict], str]:
        """an option set map by how a rule names it: (the map, '') or (None, why not)"""
        source = (ref or {}).get('from')
        if source == 'inline':
            return {'name': 'its own map', 'optionList': ref.get('optionList') or [], 'onMissing': ref.get('onMissing') or 'fail'}, ''
        if source == 'plan':
            found = self.choice_map_by_key.get(str(ref.get('key') or ''))
            return (found, '') if found else (None, f'the plan has no option set map {ref.get("key")}')
        if source == 'schema':
            schema = self.schema(str(ref.get('param') or ''))
            if not schema:
                return None, f'the plan has no migration schema parameter {ref.get("param")}'
            found = dict(schema.choice_map_list()).get(str(ref.get('key') or ''))
            return (found, '') if found else (None, f'the migration schema {schema.data.get("name") or schema.id} has no option set map {ref.get("key")}')
        return None, ''

    def table_map(self, ref: dict, where: str) -> Optional[Tuple[MigSchema, dict]]:
        """the table map a rule set is taken from: (the schema, the map); None when it is not there (said)"""
        schema = self.schema(str((ref or {}).get('param') or ''))
        if not schema:
            self.problem('error', where, f'its rules come from the parameter {(ref or {}).get("param")}, which is no migration schema of the plan')
            return None
        found = schema.table_map(str((ref or {}).get('table') or ''))
        if not found:
            self.problem('error', where, f'the migration schema {schema.data.get("name") or schema.id} has no table map of {(ref or {}).get("table")}')
            return None
        return schema, found

    # ----- an action
    def action_resolve(self, aid: str, action: dict) -> Optional[dict]:
        """An action compiled into its spec (doc/chk_impl_action.md#the-spec): its two tables as read,
        its filter checked, how a row is found, every column rule a pipeline, what is read of each
        side. None when it cannot run (the problems say why)"""
        kind = action.get('kind') or 'row-compare'
        name = action.get('name') or ''
        where = f'action {name or aid}'
        if kind not in ACTION_KIND_BY_ID:
            self.problem('error', where, f'an action is one of {", ".join(ACTION_KIND_BY_ID)}, not {kind}')
            return None
        error_before = self.error_count
        source = self.table_side(action.get('source'), 'source', where)
        target = self.table_side(action.get('target'), 'target', where)
        if not source or not target:
            return None
        source_table = self.reading(source['param'])['index'].table(source['table']['logical'])
        target_table = self.reading(target['param'])['index'].table(target['table']['logical'])
        if not name:
            name = f'{source["table"]["name"] or source["table"]["logical"]} → {target["table"]["name"] or target["table"]["logical"]}'
            where = f'action {name}'
        spec: Dict[str, Any] = {'id': aid, 'kind': kind, 'name': name, 'source': source, 'target': target, 'noteList': []}
        source_type = {column['logical']: column.get('type') for column in source_table.get('columnList') or []}
        target_type = {column['logical']: column.get('type') for column in target_table.get('columnList') or []}
        spec.update(self._filter_resolve(action.get('filter'), source_type, 'filter', where))
        if kind == 'row-count':
            spec.update(self._filter_resolve(action.get('targetFilter'), target_type, 'targetFilter', where))
            spec['readSource'] = [_read_of(source_table, logical) for logical in filter_column_list(spec.get('filter'))]
            spec['readTarget'] = [_read_of(target_table, logical) for logical in filter_column_list(spec.get('targetFilter'))]
            return spec if self.error_count == error_before else None
        ctx = RuleContext(source_table, target_table, self.choice_by(source['param']), self.choice_by(target['param']), self.choice_map_get,
                          lambda level, column, message: self.problem(level, f'{where} · {column}', message))
        # how a row of the source finds its row of the target, and how each column is judged: as the action says, or as a table map does
        identify_said = action.get('identify') or {'from': 'inline', 'by': 'guid'}
        column_said = action.get('column') or {'from': 'inline', 'columnList': []}
        spec['identifyFrom'], spec['columnFrom'] = identify_said.get('from') or 'inline', column_said.get('from') or 'inline'
        identify = identify_said
        if spec['identifyFrom'] == 'table-map':
            found = self.table_map(identify_said, where)
            try:
                identify = identify_of_table_map(found[1]) if found else None
            except Exception as error:
                self.problem('error', where, str(getattr(error, 'message', error)))
                identify = None
        spec['identify'] = identify_compile(identify, ctx) if identify else None
        rule_list = list(column_said.get('columnList') or [])
        if spec['columnFrom'] == 'table-map':
            found = self.table_map(column_said, where)
            rule_list = []
            if found:
                schema, table_map = found
                by_target = {one.get('target'): one for _, one in schema.table_map_list() if one.get('target') and not one.get('isSkipped')}
                rule_list, note_list = rule_list_of_table_map(table_map, source_table, target_table, by_target, str(column_said.get('param')))
                spec['noteList'].extend(note_list)
                for expected, side in ((table_map.get('source'), source), (table_map.get('target'), target)):
                    if expected and expected != side['table']['logical']:
                        self.problem('warning', where, f'its rules come from the table map {table_map.get("source")} → {table_map.get("target")}, and it checks {source["table"]["logical"]} → {target["table"]["logical"]}')
                        break
        spec['ruleList'] = rule_list
        spec['columnList'] = [compiled for compiled in (rule_compile(rule, index, ctx) for index, rule in enumerate(rule_list)) if compiled]
        if not any(column['judge'] == 'equal' for column in spec['columnList']) and self.error_count == error_before:
            self.problem('warning', where, 'no column is compared: a row is only looked for in the target')
        spec['batchSize'] = int(action.get('batchSize') or self.option['batchSize'])
        if spec['identify']:
            spec['readSource'], spec['readTarget'] = _read_list_of(spec, source_table, target_table)
        return spec if self.error_count == error_before and spec['identify'] else None

    def _filter_resolve(self, node: Optional[dict], type_by: Dict[str, str], key: str, where: str) -> dict:
        if filter_is_empty(node):
            return {key: None, f'{key}Text': '', f'{key}TypeByColumn': {}}
        for one in filter_check(node, type_by):
            self.problem(one['level'], f'{where} · filter', one['message'])
        return {key: node, f'{key}Text': filter_text(node), f'{key}TypeByColumn': {logical: type_by.get(logical) for logical in filter_column_list(node)}}


def _read_of(table: dict, logical: str, is_name_wanted: bool = False) -> dict:
    column = next((one for one in table.get('columnList') or [] if one['logical'] == logical), None) or {}
    is_lookup = column.get('type') in LOOKUP_TYPE_SET
    return {'logical': logical, 'isLookup': is_lookup, **({'isNameWanted': True} if is_name_wanted and is_lookup else {})}


def _read_list_of(spec: dict, source_table: dict, target_table: dict) -> Tuple[List[dict], List[dict]]:
    """the columns read of each side: those a rule compares (a lookup with its name where a rule
    wants it), those a pipeline looks at beside its value, those of the key, those of the filter"""
    wanted: Dict[str, Dict[str, bool]] = {'source': {}, 'target': {}}

    def add(side: str, logical: Optional[str], is_name: bool = False) -> None:
        if logical:
            wanted[side][logical] = wanted[side].get(logical, False) or is_name
    for column in spec['columnList']:
        if column['judge'] == 'ignore':
            continue
        lookup = column.get('lookup') or {}
        is_name = lookup.get('by') == 'name' or bool(lookup.get('isNameChecked'))
        add('source', column.get('source'), is_name)
        add('target', column.get('target'), is_name)
        for logical in step_list_column_list(column.get('stepList')):
            add('source', logical)
        for logical in step_list_column_list(column.get('targetStepList')):
            add('target', logical)
    for one in (spec.get('identify') or {}).get('columnList') or []:
        add('source', one['source'])
        add('target', one['target'])
        for logical in step_list_column_list(one.get('stepList')):
            add('source', logical)
    for logical in filter_column_list(spec.get('filter')):
        add('source', logical)
    source_known = {column['logical'] for column in source_table.get('columnList') or []}
    target_known = {column['logical'] for column in target_table.get('columnList') or []}
    return ([_read_of(source_table, logical, is_name) for logical, is_name in wanted['source'].items() if logical in source_known and logical != source_table.get('primaryId')],
            [_read_of(target_table, logical, is_name) for logical, is_name in wanted['target'].items() if logical in target_known and logical != target_table.get('primaryId')])


# ---------- an action as it is written

def action_check(action: dict) -> dict:
    """an action as it may be written: refused otherwise. Answers it in its full form"""
    if not isinstance(action, dict):
        raise invalid('an action is { kind, source: { param, table }, target: { param, table }, ... }')
    kind = action.get('kind') or 'row-compare'
    if kind not in ACTION_KIND_BY_ID:
        raise invalid(f'an action is one of {", ".join(ACTION_KIND_BY_ID)}')
    out: Dict[str, Any] = {'kind': kind, 'name': str(action.get('name') or '')}
    for side in ('source', 'target'):
        ref = action.get(side) or {}
        if not ref.get('param') or not ref.get('table'):
            raise invalid(f'an action names its {side} table: {{ param, table }}')
        out[side] = {'param': str(ref['param']), 'table': str(ref['table'])}
    for key in ('filter', 'targetFilter') if kind == 'row-count' else ('filter',):
        node = action.get(key)
        if not filter_is_empty(node):
            problem = next((one for one in filter_check(node) if one['level'] == 'error'), None)
            if problem:
                raise invalid(problem['message'])
            out[key] = node
    if kind == 'row-compare':
        for key in ('identify', 'column'):
            said = action.get(key) or {}
            source = said.get('from') or 'inline'
            if source not in RULE_FROM_LIST:
                raise invalid(f'{key}.from is one of {RULE_FROM_LIST}')
            if source == 'table-map':
                if not said.get('param') or not said.get('table'):
                    raise invalid(f'{key} taken from a table map names the parameter of the migration schema and the source table of the map: {{ from: table-map, param, table }}')
                out[key] = {'from': 'table-map', 'param': str(said['param']), 'table': str(said['table'])}
            elif key == 'identify':
                out[key] = {'from': 'inline', **identify_check(said)}
            else:
                out[key] = {'from': 'inline', 'columnList': [rule_check(rule) for rule in said.get('columnList') or []]}
        size = action.get('batchSize')
        if size not in (None, ''):
            low, high = OPTION_LIMIT['batchSize']
            if not isinstance(size, int) or isinstance(size, bool) or not low <= size <= high:
                raise invalid(f'the batch size of an action is a whole number from {low} to {high}')
            out['batchSize'] = size
    if action.get('isDisabled'):
        out['isDisabled'] = True
    if action.get('note'):
        out['note'] = str(action['note'])
    return out


# ---------- the plan as a whole

class CheckPlan:
    def __init__(self, project, pid: str):
        self.project = project
        self.workspace = project.workspace
        self.id = pid
        record = self.workspace.record(pid)
        if not record or record.get('kind') != KIND_PLAN:
            raise not_found(f'no check plan {pid}')
        self.partition = record.get('partition') or 'real'
        self.data = dict(self.workspace.data(pid) or {})

    @property
    def param_list(self) -> List[dict]:
        return list(self.data.get('paramList') or [])

    def action_list(self) -> List[Tuple[str, dict]]:
        """its actions in the order the plan keeps them; one the order forgot stands last"""
        prefix = f'{self.id}.action.'
        found = {one['key'][len(prefix):]: self.workspace.data(one['key']) or {} for one in self.workspace.records(KIND_ACTION) if one['key'].startswith(prefix)}
        order = [aid for aid in self.data.get('actionIdList') or [] if aid in found]
        return [(aid, found[aid]) for aid in order + sorted(aid for aid in found if aid not in order)]

    def choice_map_list(self) -> List[Tuple[str, dict]]:
        prefix = f'{self.id}.choice.'
        return sorted(((one['key'][len(prefix):], self.workspace.data(one['key']) or {}) for one in self.workspace.records(KIND_CHOICE_MAP) if one['key'].startswith(prefix)),
                      key=lambda pair: pair[0])

    def option(self) -> dict:
        return option_resolve(self.project, self.data.get('option'))

    def item_key_list(self) -> List[str]:
        return [one['key'] for one in self.workspace.records() if one['key'] == self.id or one['key'].startswith(f'{self.id}.')]

    def version_by_key(self) -> Dict[str, str]:
        return {key: self.workspace.version_head(key) for key in self.item_key_list()}

    def resolver(self) -> PlanResolver:
        return PlanResolver(self.project, self.param_list, dict(self.choice_map_list()), self.option())

    def describe(self, is_detailed: bool = False) -> dict:
        action_list = self.action_list()
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'description': self.data.get('description') or '', 'note': self.data.get('note') or '',
               **folder_describe(self.partition), 'timeCreated': self.data.get('timeCreated'), 'paramList': self.param_list,
               'actionCount': len(action_list), 'actionDisabledCount': sum(1 for _, one in action_list if one.get('isDisabled')), 'choiceMapCount': len(self.choice_map_list())}
        if not is_detailed:
            return out
        resolver = self.resolver()
        out['paramList'] = resolver.param_describe_list()
        out['option'] = resolver.option
        out['optionSaid'] = dict(self.data.get('option') or {})
        out['actionList'] = []
        for aid, action in action_list:
            before = len(resolver.problem_list)
            spec = resolver.action_resolve(aid, action)
            out['actionList'].append({'id': aid, **action, 'isRunnable': bool(spec) and not action.get('isDisabled'), 'resolved': _spec_summary(spec) if spec else None,
                                      'problemList': resolver.problem_list[before:]})
        out['choiceMapList'] = [{'key': key, **one} for key, one in self.choice_map_list()]
        # the scopes of the plan's own, for whoever chooses one (those of its databases are the databases')
        store = ScopeStore(self.project, self.id)
        out['scopeList'] = [store.describe(scope) for scope in store.list()]
        _choice_map_check(self, resolver)
        out['problemList'] = resolver.problem_list
        out['isRunnable'] = resolver.error_count == 0 and any(one['isRunnable'] for one in out['actionList'])
        out['versionByKey'] = self.version_by_key()
        # the tables the actions name, and the option sets their columns use: what the pages draw
        out['tableByParam'] = resolver.table_used
        out['choiceByParam'] = {param_id: {name: choice for name, choice in resolver.choice_by(param_id).items() if name in _choice_used(table_by)}
                                for param_id, table_by in resolver.table_used.items()}
        # and the option sets of the plan's own mappings: their scenes draw both with their options
        for one in out['choiceMapList']:
            for side in ('source', 'target'):
                param_id, name = str((one.get(side) or {}).get('param') or ''), str((one.get(side) or {}).get('choice') or '')
                found = resolver.choice_by(param_id).get(name) if param_id and name else None
                if found:
                    out['choiceByParam'].setdefault(param_id, {})[name] = found
        return out

    # ----- writes
    def write(self, note: str = 'changed') -> None:
        body = {key: value for key, value in self.data.items() if value is not None}
        self.workspace.put(KIND_PLAN, self.id, body, partition=self.partition, name=body.get('name') or self.id, path_list=[plan_path(self.id)], note=note)

    def action_write(self, aid: str, action: dict, note: str = 'changed') -> None:
        name = action.get('name') or f'{action["source"]["table"]} → {action["target"]["table"]}'
        self.workspace.put(KIND_ACTION, key_action(self.id, aid), action, partition=self.partition, name=name, path_list=[plan_path(self.id, 'action', aid)], note=note)


def _choice_used(table_by: Dict[str, dict]) -> set:
    return {column.get('choice') for table in table_by.values() for column in table.get('columnList') or [] if column.get('choice')}


def _spec_summary(spec: dict) -> dict:
    """a spec as a page reads it: without what only a batch needs"""
    out = {key: spec.get(key) for key in ('name', 'source', 'target', 'filter', 'filterText', 'targetFilter', 'targetFilterText', 'identify', 'identifyFrom', 'columnFrom', 'ruleList', 'columnList', 'batchSize', 'noteList')
           if spec.get(key) is not None}
    if spec.get('columnList') is not None:
        out['compareCount'] = compare_count_of(spec['columnList'])
    return out


def _choice_map_check(plan: CheckPlan, resolver: PlanResolver) -> None:
    """the plan's own option set maps against the option sets they name"""
    for key, one in plan.choice_map_list():
        where = f'option set map {key}'
        found = {}
        for side in ('source', 'target'):
            said = one.get(side) or {}
            found[side] = resolver.choice_by(str(said.get('param') or '')).get(str(said.get('choice') or ''))
            if not found[side]:
                resolver.problem('error', where, f'the active reading of the parameter {said.get("param")} has no option set {said.get("choice")}')
        if found['target']:
            value_set = {option.get('value') for option in found['target'].get('optionList') or []}
            for pair in one.get('optionList') or []:
                if pair.get('target') is not None and pair.get('target') not in value_set:
                    resolver.problem('error', where, f'{pair.get("source")} maps to {pair.get("target")}, which the target option set lacks')


def plan_list(project) -> List[dict]:
    out = []
    for record in project.workspace.records(KIND_PLAN):
        try:
            out.append(CheckPlan(project, record['key']).describe())
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error)})
    return out


def plan_get(project, pid: str) -> dict:
    return CheckPlan(project, pid).describe(is_detailed=True)


# ----- parameters

def _param_check(project, param: dict, taken: List[str], plan_id: str = '') -> dict:
    kind = param.get('type')
    if kind not in PARAM_TYPE_LIST:
        raise invalid(f'a parameter of a check plan is one of {PARAM_TYPE_LIST}')
    out: Dict[str, Any] = {'type': kind}
    if kind == 'database':
        database = DatabaseStore(project).get(str(param.get('database') or ''))
        out['database'] = database['id']
        if param.get('pool'):
            pool = PoolStore(project).get(str(param['pool']))
            if pool['database'] != database['id']:
                raise invalid(f'the pool {pool["name"]} is of another database than {database.get("name") or database["id"]}')
            out['pool'] = pool['id']
        else:
            connection = str(param.get('connection') or database.get('connection') or '')
            if connection:
                found = ConnectionStore(project).get(connection)
                if database['id'] not in (found.get('databaseList') or []):
                    raise invalid(f'the connection {found["name"]} does not reach the database {database.get("name") or database["id"]}')
                out['connection'] = connection
        # the scopes saying which of its tables and option sets are of concern: a scope of the database
        # itself, or one of the plan's own; the option sets may be derived from the tables of concern
        for scope_type, key in SCOPE_KEY_BY_TYPE.items():
            ref = scope_ref_check(param.get(key), scope_type)
            if ref and ref.get('scope'):
                holder = ref.get('holder') or database['id']
                if holder not in (database['id'], plan_id):
                    raise invalid(f'the {key} of a parameter is a scope of its database or of the plan itself')
                scope = ScopeStore(project, holder).get(ref['scope'], scope_type)
                # the groups of it named (doc/dmt_core_scope.md#groups): kept by their ids; none: the whole scope
                group_list = group_id_list_resolve(scope, ref.get('groupList'))
                ref = {'holder': holder, 'scope': ref['scope'], **({'groupList': group_list} if group_list else {})}
            if ref:
                out[key] = ref
        word = 'source' if 'source' not in taken else 'target' if 'target' not in taken else 'database'
    else:
        record = project.workspace.record(str(param.get('schema') or ''))
        if not record or record.get('kind') != KIND_SCHEMA:
            raise not_found(f'no migration schema {param.get("schema")}')
        out['schema'] = record['key']
        word = 'schema'
    pid = str(param.get('id') or '')
    if not pid:
        pid, count = word, 2
        while pid in taken:
            pid, count = f'{word}{count}', count + 1
    if not PARAM_ID_REGEX.match(pid):
        raise invalid('the id of a parameter is lowercase letters, digits and "-", starting with a letter')
    if param.get('label'):
        out['label'] = str(param['label'])
    return {'id': pid, **out}


def plan_create(project, name: str = '', description: str = '', schema: str = '', param_list: Optional[List[dict]] = None) -> dict:
    """A check plan made at once: empty, with the parameters given, or from a migration schema (its
    two databases and itself as parameters, an action for every table map that can be checked, its
    rules taken from the map). It lies in the data folder of what its parameters name (all of one
    example instance, or all your data: doc/dmt_core.md#example-data-is-isolated); with none, your data"""
    workspace = project.workspace
    said: List[dict] = []
    found_schema = None
    if schema:
        found_schema = MigSchema(project, schema)
        said = [{'id': 'source', 'type': 'database', 'database': found_schema.database_of('source')}, {'id': 'target', 'type': 'database', 'database': found_schema.database_of('target')},
                {'id': 'schema', 'type': 'mig-schema', 'schema': found_schema.id}]
    checked: List[dict] = []
    for one in [*said, *(param_list or [])]:
        checked.append(_param_check(project, one, [param['id'] for param in checked]))
    pid = id_new()
    name = (name or '').strip() or name_default('Check plan', [one.get('name') for one in plan_list(project)])
    partition = folder_for(project, references_of(KIND_PLAN, {'paramList': checked}), f'the check plan {name}')
    data = {'format': 'dmt.check-plan/1', 'name': name, 'description': description or '', 'note': '', 'paramList': checked, 'option': {}, 'actionIdList': [], 'timeCreated': time_now()}
    workspace.put(KIND_PLAN, pid, data, partition=partition, name=name, path_list=[plan_path(pid)], note='made')
    if found_schema:
        table_list = [source for source, one in sorted(found_schema.table_map_list()) if not one.get('isSkipped') and one.get('target') and (one.get('match') or 'guid') != 'pair']
        if table_list:
            plan_action_add(project, pid, {'from': 'table-map', 'param': 'schema', 'tableList': table_list})
    return plan_get(project, pid)


def plan_update(project, pid: str, patch: dict) -> dict:
    plan = CheckPlan(project, pid)
    for key in ('name', 'description', 'note'):
        if patch.get(key) is not None:
            plan.data[key] = str(patch[key])
    if not str(plan.data.get('name') or '').strip():
        raise invalid('a check plan has a name')
    if patch.get('option') is not None:
        option_resolve(project, patch['option'])
        plan.data['option'] = {key: value for key, value in patch['option'].items() if value not in (None, '')}
    if patch.get('actionIdList') is not None:
        known = {aid for aid, _ in plan.action_list()}
        plan.data['actionIdList'] = [aid for aid in patch['actionIdList'] if aid in known] + [aid for aid, _ in plan.action_list() if aid not in patch['actionIdList']]
    plan.write()
    return plan_get(project, pid)


def plan_remove(project, pid: str) -> List[str]:
    CheckPlan(project, pid)
    return project.workspace.remove_prefix(pid + '.') + [project.workspace.remove(pid) or pid]


def plan_param_set(project, pid: str, param: dict) -> dict:
    """a parameter added, or the one of its id replaced"""
    plan = CheckPlan(project, pid)
    current = plan.param_list
    existing = next((one for one in current if one['id'] == param.get('id')), None)
    checked = _param_check(project, param, [one['id'] for one in current if one is not existing], pid)
    if existing and existing['type'] != checked['type']:
        raise invalid(f'the parameter {existing["id"]} is a {existing["type"]}: a parameter keeps its type')
    plan.data['paramList'] = [checked if one is existing else one for one in current] if existing else [*current, checked]
    plan.write(f'parameter {checked["id"]}')
    return plan_get(project, pid)


def plan_param_remove(project, pid: str, param_id: str) -> dict:
    plan = CheckPlan(project, pid)
    used = [action.get('name') or aid for aid, action in plan.action_list()
            if param_id in ((action.get('source') or {}).get('param'), (action.get('target') or {}).get('param'), (action.get('identify') or {}).get('param'), (action.get('column') or {}).get('param'))]
    used += [f'option set map {key}' for key, one in plan.choice_map_list() if param_id in ((one.get('source') or {}).get('param'), (one.get('target') or {}).get('param'))]
    if used:
        raise conflict(f'the parameter {param_id} is used by {", ".join(used[:6])}: change or remove them first')
    plan.data['paramList'] = [one for one in plan.param_list if one['id'] != param_id]
    plan.write(f'parameter {param_id} removed')
    return plan_get(project, pid)


# ----- actions

def _database_param_of(plan: CheckPlan, database: str, prefer: str) -> Optional[str]:
    found = [one['id'] for one in plan.param_list if one.get('type') == 'database' and one.get('database') == database]
    return prefer if prefer in found else (found[0] if found else None)


def plan_action_add(project, pid: str, add: dict) -> dict:
    """Actions added, one of three ways:

        { from: table-map, param, tableList }      one per table map of a migration schema parameter: its
                                                   rules and how rows are found are taken from the map
        { source: { param, table }, target: { param, table }, kind?, isColumnMatched?, columnExcludeList? }
        { pairList: [{ source, target }], kind?, isColumnMatched?, columnExcludeList? }
                                                   one for a pair of tables (or one per pair): its rules
                                                   written in it. With isColumnMatched (the default) the
                                                   columns of the two tables are matched and each pair
                                                   compared the way its types call for (rule_list_propose),
                                                   but the columns left out (columnExcludeList; not said:
                                                   the config check.columnMatchExcludeList). Without it
                                                   no column is compared yet: every rule is a person's
        { action }                                 one, written whole
    """
    plan = CheckPlan(project, pid)
    made: List[Tuple[str, dict]] = []
    if add.get('from') == 'table-map':
        param_id = str(add.get('param') or '')
        param = next((one for one in plan.param_list if one['id'] == param_id and one['type'] == 'mig-schema'), None)
        if not param:
            raise invalid(f'the plan has no migration schema parameter {param_id}')
        schema = MigSchema(project, param['schema'])
        side = {'source': _database_param_of(plan, schema.database_of('source'), 'source'), 'target': _database_param_of(plan, schema.database_of('target'), 'target')}
        for key, param_found in side.items():
            if not param_found:
                raise invalid(f'the plan has no database parameter of the {key} of the migration schema {schema.data.get("name") or schema.id}: add it first')
        for table in add.get('tableList') or []:
            table_map = schema.table_map(table)
            if not table_map:
                raise not_found(f'the migration schema has no table map of {table}')
            if not table_map.get('target') or table_map.get('isSkipped'):
                raise invalid(f'{table} is not migrated by the schema: there is nothing to check it against')
            if (table_map.get('match') or 'guid') == 'pair':
                raise invalid(f'{table}: the rows of an N:N relationship are not checked yet')
            ref = {'from': 'table-map', 'param': param_id, 'table': table}
            made.append((id_new(), {'kind': 'row-compare', 'name': '', 'source': {'param': side['source'], 'table': table}, 'target': {'param': side['target'], 'table': table_map['target']},
                                    'identify': dict(ref), 'column': dict(ref)}))
    elif add.get('action'):
        made.append((id_new(), action_check(add['action'])))
    else:
        pair_list = add.get('pairList') if add.get('pairList') is not None else [{'source': add.get('source'), 'target': add.get('target')}]
        if not isinstance(pair_list, list) or not pair_list:
            raise invalid('actions of pairs of tables name their pairs: pairList: [{ source: { param, table }, target: { param, table } }]')
        is_matched = add.get('isColumnMatched', True) is not False
        exclude_list = column_exclude_list(project, add.get('columnExcludeList')) if is_matched else []
        resolver = plan.resolver()
        for pair in pair_list:
            action = action_check({'kind': add.get('kind') or 'row-compare', 'source': (pair or {}).get('source'), 'target': (pair or {}).get('target')})
            if action['kind'] == 'row-compare':
                source, target = resolver.table_side(action['source'], 'source', 'action'), resolver.table_side(action['target'], 'target', 'action')
                if not source or not target:
                    raise invalid(resolver.problem_list[-1]['message'])
                rule_list = rule_list_propose(resolver.reading(source['param'])['index'].table(source['table']['logical']),
                                              resolver.reading(target['param'])['index'].table(target['table']['logical']), exclude_list) if is_matched else []
                action['column'] = {'from': 'inline', 'columnList': rule_list}
            made.append((id_new(), action))
    for aid, action in made:
        plan.action_write(aid, action, 'made')
    plan.data['actionIdList'] = [aid for aid, _ in plan.action_list() if aid not in {one for one, _ in made}] + [aid for aid, _ in made]
    plan.write('actions added')
    return {**plan_get(project, pid), 'addedList': [aid for aid, _ in made]}


def plan_action_get(project, pid: str, aid: str) -> dict:
    """one action as its form reads it: as written, as resolved, its problems, and the two tables with
    the option sets their columns use"""
    plan = CheckPlan(project, pid)
    action = dict(plan.action_list()).get(aid)
    if action is None:
        raise not_found(f'the plan has no action {aid}')
    resolver = plan.resolver()
    resolver.param_describe_list()
    before = len(resolver.problem_list)
    spec = resolver.action_resolve(aid, action)
    out = {'id': aid, 'plan': pid, 'action': action, 'resolved': _spec_summary(spec) if spec else None, 'isRunnable': bool(spec), 'problemList': resolver.problem_list[before:], 'table': {}, 'choice': {}}
    for side in ('source', 'target'):
        ref = action.get(side) or {}
        reading = resolver.reading(str(ref.get('param') or ''))
        table = reading['index'].table(str(ref.get('table') or '')) if reading else None
        out['table'][side] = table
        used = {column.get('choice') for column in (table or {}).get('columnList') or [] if column.get('choice')}
        out['choice'][side] = [choice for name, choice in resolver.choice_by(str(ref.get('param') or '')).items() if name in used]
    return out


def plan_action_set(project, pid: str, aid: str, action: dict) -> dict:
    plan = CheckPlan(project, pid)
    if aid not in dict(plan.action_list()):
        raise not_found(f'the plan has no action {aid}')
    plan.action_write(aid, action_check(action))
    return plan_action_get(project, pid, aid)


def plan_action_inline(project, pid: str, aid: str) -> dict:
    """what an action takes from a table map written into it, so it can be changed: its rules and how
    rows are found, as the map means them now"""
    plan = CheckPlan(project, pid)
    action = dict(plan.action_list()).get(aid)
    if action is None:
        raise not_found(f'the plan has no action {aid}')
    resolver = plan.resolver()
    spec = resolver.action_resolve(aid, action)
    next_action = copy.deepcopy(action)
    for key in ('identify', 'column'):
        said = action.get(key) or {}
        if said.get('from') != 'table-map':
            continue
        found = resolver.table_map(said, 'action')
        if not found:
            raise invalid(resolver.problem_list[-1]['message'])
        if key == 'identify':
            next_action[key] = {'from': 'inline', **identify_of_table_map(found[1])}
        else:
            rule_list = (spec or {}).get('ruleList')
            if rule_list is None:
                raise invalid('the action cannot be resolved as it is: see its problems')
            next_action[key] = {'from': 'inline', 'columnList': rule_list}
    plan.action_write(aid, action_check(next_action), 'rules written into the action')
    return plan_action_get(project, pid, aid)


def plan_action_remove(project, pid: str, aid: str) -> dict:
    plan = CheckPlan(project, pid)
    if aid not in dict(plan.action_list()):
        raise not_found(f'the plan has no action {aid}')
    project.workspace.remove(key_action(pid, aid))
    plan.data['actionIdList'] = [one for one in plan.data.get('actionIdList') or [] if one != aid]
    plan.write('action removed')
    return plan_get(project, pid)


# ----- what a form chooses from

def plan_table_list(project, pid: str, param: str) -> dict:
    """the tables and option sets of concern of a database parameter: what a form of the plan offers.
    Each table says whether an action of the plan reads it already (as its source, or as its target)"""
    plan = CheckPlan(project, pid)
    reading = plan.resolver().reading(param)
    if not reading:
        raise invalid(f'the plan has no database parameter {param}, or nothing was read of its database')
    used = {side: {(action.get(side) or {}).get('table') for _, action in plan.action_list() if (action.get(side) or {}).get('param') == param} for side in ('source', 'target')}
    return {'time': reading['meta'].get('time'), 'concern': reading.get('concern'),
            'tableList': [{'logical': table['logical'], 'name': table.get('name') or table['logical'], 'isCustom': bool(table.get('isCustom')), 'isIntersect': bool(table.get('isIntersect')),
                           'columnCount': len(table.get('columnList') or []), 'timeRead': (reading['tableFrom'].get(table['logical']) or {}).get('timeRead'),
                           'isSource': table['logical'] in used['source'], 'isTarget': table['logical'] in used['target']} for table in reading['schema']['tableList']],
            'choiceList': [{'name': choice['name'], 'displayName': choice.get('displayName') or '', 'isGlobal': bool(choice.get('isGlobal')), 'optionCount': len(choice.get('optionList') or [])}
                           for choice in reading['schema']['choiceList']]}


def plan_table_map_list(project, pid: str, param: str) -> dict:
    """the table maps of a migration schema parameter, each with whether it can be checked"""
    plan = CheckPlan(project, pid)
    schema = plan.resolver().schema(param)
    if not schema:
        raise invalid(f'the plan has no migration schema parameter {param}')
    used = {(action.get('column') or {}).get('table') for _, action in plan.action_list() if (action.get('column') or {}).get('param') == param}
    out = []
    for source, one in sorted(schema.table_map_list()):
        reason = 'not migrated' if one.get('isSkipped') else 'no target table yet' if not one.get('target') else 'an N:N relationship: not checked yet' if (one.get('match') or 'guid') == 'pair' else ''
        out.append({'source': source, 'target': one.get('target') or '', 'match': one.get('match') or 'guid', 'columnCount': len(one.get('columnList') or []), 'isUsed': source in used, 'reason': reason})
    return {'tableMapList': out, 'choiceMapList': [{'key': key, 'name': one.get('name') or key, 'source': (one.get('source') or {}).get('choice'), 'target': (one.get('target') or {}).get('choice')}
                                                   for key, one in schema.choice_map_list()]}


# ----- the option set maps of the plan

def _choice_of(plan: CheckPlan, said: dict, side: str) -> dict:
    found = plan.resolver().choice_by(str((said or {}).get('param') or '')).get(str((said or {}).get('choice') or ''))
    if not found:
        raise invalid(f'the {side} of an option set map names an option set of a database parameter: {{ param, choice }} (as its active reading has it)')
    return found


def plan_choice_get(project, pid: str, param: str, choice: str) -> dict:
    """an option set of a database parameter, with its options, as its active reading has it"""
    return _choice_of(CheckPlan(project, pid), {'param': param, 'choice': choice}, 'side')


def plan_choice_propose(project, pid: str, source: dict, target: dict) -> dict:
    plan = CheckPlan(project, pid)
    source_choice, target_choice = _choice_of(plan, source, 'source'), _choice_of(plan, target, 'target')
    proposed = choice_map_build(source_choice.get('displayName') or source_choice['name'], source_choice, target_choice)
    return {**proposed, 'source': {'param': source['param'], 'choice': source_choice['name']}, 'target': {'param': target['param'], 'choice': target_choice['name']}}


def plan_choice_set(project, pid: str, data: dict, map_id: str = '') -> dict:
    """an option set map of the plan made or replaced: two option sets taken from its database
    parameters, value to value"""
    plan = CheckPlan(project, pid)
    source_choice, target_choice = _choice_of(plan, data.get('source') or {}, 'source'), _choice_of(plan, data.get('target') or {}, 'target')
    if data.get('onMissing', 'fail') not in ON_MISSING_LIST:
        raise invalid(f'onMissing is one of {ON_MISSING_LIST}')
    map_id = map_id or map_id_of(source_choice['name'])
    if not re.match(r'^[a-z0-9][a-z0-9-]*$', map_id):
        raise invalid('the key of an option set map is lowercase letters, digits and "-"')
    body = {'name': data.get('name') or source_choice.get('displayName') or source_choice['name'],
            'source': {'choice': source_choice['name'], 'param': str(data['source']['param'])}, 'target': {'choice': target_choice['name'], 'param': str(data['target']['param'])},
            'optionList': [{'source': pair.get('source'), 'target': pair.get('target')} for pair in data.get('optionList') or []], 'onMissing': data.get('onMissing') or 'fail'}
    # where a mapping imported from a migration schema came from: its name is an alias of its own
    said_from = data.get('from') or {}
    if said_from.get('param') and said_from.get('key'):
        body['from'] = {'param': str(said_from['param']), 'key': str(said_from['key'])}
    project.workspace.put(KIND_CHOICE_MAP, key_choice(pid, map_id), body, partition=plan.partition, name=body['name'], path_list=[plan_path(pid, 'choice', map_id)], note='changed')
    return {'choiceMap': {'key': map_id, **body}}


def plan_choice_import(project, pid: str, param: str, key: str, name: str = '') -> dict:
    """an option set mapping of a migration schema given to the plan, copied into the plan under a name
    of its own (name: its alias; else the schema's name): its two option sets are those of the database
    parameters of the plan standing for the schema's two databases, its pairs and what a value without
    a pair does as the schema has them; it remembers where it came from (from: { param, key })"""
    plan = CheckPlan(project, pid)
    schema = plan.resolver().schema(param)
    if not schema:
        raise invalid(f'the plan has no migration schema parameter {param}')
    found = dict(schema.choice_map_list()).get(key)
    if found is None:
        raise not_found(f'the migration schema has no option set mapping {key}')

    def param_of(side: str) -> str:
        database = schema.database_of(side)
        for one in plan.data.get('paramList') or []:
            if one.get('type') == 'database' and one.get('database') == database:
                return str(one['id'])
        name_of = (DatabaseStore(project).folder.find(database) or {}).get('name') or database
        raise invalid(f'the plan is given no database parameter for {name_of}, the {side} of the migration schema: add it first')
    data = {'name': name or found.get('name') or key,
            'source': {'param': param_of('source'), 'choice': (found.get('source') or {}).get('choice')},
            'target': {'param': param_of('target'), 'choice': (found.get('target') or {}).get('choice')},
            'optionList': [{'source': pair.get('source', pair.get('from')), 'target': pair.get('target', pair.get('to'))} for pair in found.get('optionList') or []],
            'onMissing': found.get('onMissing') or 'fail', 'from': {'param': param, 'key': key}}
    taken = {one_key for one_key, _ in plan.choice_map_list()}
    map_id = map_id_of(data['name'])
    while map_id in taken:
        map_id = f'{map_id}-2' if not re.search(r'-\d+$', map_id) else re.sub(r'-(\d+)$', lambda m: f'-{int(m.group(1)) + 1}', map_id)
    return plan_choice_set(project, pid, data, map_id)


def plan_choice_remove(project, pid: str, map_id: str) -> dict:
    plan = CheckPlan(project, pid)
    used = [action.get('name') or aid for aid, action in plan.action_list()
            for rule in (action.get('column') or {}).get('columnList') or []
            if ((rule.get('choice') or {}).get('map') or {}).get('from') == 'plan' and ((rule.get('choice') or {}).get('map') or {}).get('key') == map_id]
    if used:
        raise conflict(f'the option set map {map_id} is used by {", ".join(sorted(set(used)))}: give their columns another map first')
    project.workspace.remove(key_choice(pid, map_id))
    return plan_get(project, pid)


# ---------- freezing: what an execution runs

def plan_freeze(project, pid: str) -> dict:
    """The plan as an execution runs it (doc/chk_impl.md#the-execution): every action that is not
    disabled compiled, its parameters with what each stands for, where every table came from. Refused
    while the plan has an error"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    param_list = resolver.param_describe_list()
    action_list = []
    for aid, action in plan.action_list():
        if action.get('isDisabled'):
            continue
        spec = resolver.action_resolve(aid, action)
        if spec:
            action_list.append(spec)
    _choice_map_check(plan, resolver)
    if resolver.error_count:
        first = next(one for one in resolver.problem_list if one['level'] == 'error')
        raise invalid(f'the plan cannot run yet: {first["where"]}: {first["message"]}' + (f' (and {resolver.error_count - 1} more)' if resolver.error_count > 1 else ''))
    if not action_list:
        raise invalid('the plan has no action to run')
    version_by_key = plan.version_by_key()
    frozen = {'format': 'dmt.check-plan-frozen/1', 'plan': {'key': pid, 'name': plan.data.get('name') or pid, 'versionByKey': version_by_key}, 'time': time_now(),
              'option': resolver.option, 'paramList': param_list, 'actionList': action_list, 'problemList': resolver.problem_list}
    frozen['hash'] = hash_data({key: value for key, value in frozen.items() if key not in ('time', 'hash')})
    return frozen


def spec_of_anonymous(project, said: dict) -> Tuple[dict, List[dict], PlanResolver]:
    """An action given with everything it needs and kept nowhere (check/action/run): { paramList,
    choiceMapList?, option?, action }. Answers its spec, the parameters described, the resolver"""
    checked: List[dict] = []
    for one in said.get('paramList') or []:
        checked.append(_param_check(project, one, [param['id'] for param in checked]))
    resolver = PlanResolver(project, checked, {str(one.get('key')): one for one in said.get('choiceMapList') or []}, option_resolve(project, said.get('option')))
    param_list = resolver.param_describe_list()
    spec = resolver.action_resolve('action', action_check(said.get('action') or {}))
    if not spec or resolver.error_count:
        first = next((one for one in resolver.problem_list if one['level'] == 'error'), {'where': 'action', 'message': 'it cannot be resolved'})
        raise invalid(f'{first["where"]}: {first["message"]}')
    return spec, param_list, resolver
