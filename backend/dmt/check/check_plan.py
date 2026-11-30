"""The check plan (doc/chk_impl.md#the-check-plan): a series of check actions, each fully said, on the
parameters the plan is given and the tables it holds. **A plan is one document, kept in versions**
(doc/chk_impl.md#a-document-in-versions):

    {id}           check-plan        the plan as saved: one version per save as a new version, the head
                                     the version checked out. { format, name, description, note,
                                     paramList, tableList, choiceList, option, actionList,
                                     choiceMapList, timeCreated }
    {id}.draft     check-plan-draft  what is changed and not saved yet: { base, document }, document
                                     None when nothing is; written in place, never in versions
    {id}.scope.{s} scope             a scope of the plan's own (dmt/scope), kept beside its versions

    parameter   { id, type: database, database | None, connection? | pool?,   a name and a type, bound
                  workerPerConnection?, tableScope?, choiceScope? }            to an instance of that
                { id, type: mig-schema, schema | None }                        type (or to none)
    table       { id, param, from, note?, versionList }   a table of the plan's own, assumed to be in a
                                                          database parameter, kept in versions
                                                          (dmt/check/check_table.py)
    option set  { param, name, displayName?, isGlobal?, optionList, from }   copied with the tables
                                                          whose columns use it
    action      { id, kind, name, source: { table, version }, target, filter?, targetFilter?, identify,
                  column, batchSize?, isDisabled?, note?, expect }   (doc/chk_impl_action.md)
    choice map  { key, name, source: { param, choice }, target, optionList, onMissing, from? }

**What an action checks is a table of the plan's own** (doc/chk_impl.md#the-tables-of-a-plan): copied in
once when the action is made (from the active reading of a database: a scan; from another table of the
plan; from a file; or written new), said where it came from and followed no more, assumed to be in a
database parameter (the database bound to it is where its rows are read when the plan runs, whether it
has the table yet or not), and kept in versions. An action names a table and a version of it, and says
what it expects of them (expect); **what is not found as expected is an abnormality** (dmt/check/
check_depend.py): said, tolerated (a rule whose column is gone is left out, an action whose table is gone
is not run), processed by a person (another instance bound, another table, version or column pointed at,
the expectation accepted, the table copied again). A table is held against its database as read, by its
name, and what differs is said (table-not-read, table-differs); nothing is left out for it. What the
plan itself says wrongly (a filter of no operator, a key of no column) is an error, and an error keeps it
from running.

What a form offers of a database parameter is its definitions: the plan's own tables of it over the
active reading of the database it is bound to (DatabaseObject.reading_active), narrowed to what is of
concern by its scopes (doc/dmt_core_scope.md); a table chosen there is copied into the plan when an
action is made of it. An action names its tables itself, so a scope gone narrows nothing and an action
on a table out of concern is said, not refused.

Start reading at PlanResolver.action_resolve; the document (CheckPlan), the tables taken into it
(_side_take) and the calls of the apis follow.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from dmt.check.check_action import ACTION_KIND_BY_ID, step_list_column_list
from dmt.check.check_depend import (SIDE_LIST, abnormal, abnormality_group_list, action_column_drop, action_column_rename, action_name_list, action_table_rename,
                                    column_change_list, expect_update)
from dmt.check.check_table import (PlanTableSet, choice_used_of, column_check, definition_check, definition_of, difference_text, referred_of, table_clean, table_difference,
                                   table_label, table_new, version_add, version_get, version_latest)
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
from dmt.mig.mig_schema import KIND_SCHEMA, ON_MISSING_LIST, MigSchema, choice_map_build, map_id_of
from dmt.schema.database_object import DatabaseObject
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET, SchemaIndex
from dmt.suggest import EXCLUDE_DEFAULT
from dmt.util.fileio import hash_data
from dmt.util.ids import id_new, name_default, time_now

KIND_PLAN = 'check-plan'
KIND_DRAFT = 'check-plan-draft'
PLAN_FORMAT = 'dmt.check-plan/3'
PLAN_FORMAT_BEFORE = 'dmt.check-plan/2'
DRAFT_FORMAT = 'dmt.check-plan-draft/1'
FROZEN_FORMAT = 'dmt.check-plan-frozen/3'
ROOT_PATH = '/check'
PARAM_TYPE_LIST = ['database', 'mig-schema']
PARAM_ID_REGEX = re.compile(r'^[a-z][a-z0-9-]{0,31}$')
OPTION_DEFAULT = {'batchSize': 1000, 'pageSize': 500, 'maxConcurrency': 4, 'sampleMax': 100, 'retryMax': 3, 'workerCheckMaxSec': 120}
OPTION_LIMIT = {'batchSize': (1, 100000), 'pageSize': (1, 5000), 'maxConcurrency': (1, 64), 'sampleMax': (0, 5000), 'retryMax': (1, 10), 'workerCheckMaxSec': (5, 3600)}
# how many times a connection of a database parameter works at once (its workers: doc/chk_impl.md#workers)
WORKER_PER_CONNECTION_MAX = 16
RULE_FROM_LIST = ['inline', 'table-map']
SCOPE_KEY_BY_TYPE = {'table': 'tableScope', 'choice': 'choiceScope'}
CONFIG_COLUMN_EXCLUDE = 'check.columnMatchExcludeList'
# the words a version locked by an execution says (doc/chk_impl.md#a-document-in-versions)
LOCK_WHY = 'an execution was made from it'


def key_draft(pid: str) -> str:
    return f'{pid}.draft'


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


# ---------- the document

def document_of(data: Any) -> dict:
    """a plan as one document, its parts in their places (what is compared to say whether it changed).
    A document of the format before (dmt.check-plan/2: actions naming { param, table } of the
    definitions of a parameter, local copies of them) is taken as it is until document_upgrade makes
    its tables (CheckPlan does on reading it)"""
    data = data if isinstance(data, dict) else {}
    action_list = []
    for one in data.get('actionList') or []:
        if isinstance(one, dict) and one.get('id'):
            action_list.append({key: value for key, value in one.items() if value is not None})
    out = {'format': PLAN_FORMAT, 'name': str(data.get('name') or ''), 'description': str(data.get('description') or ''), 'note': str(data.get('note') or ''),
           'paramList': [dict(one) for one in data.get('paramList') or [] if isinstance(one, dict)],
           'tableList': [one for one in (table_clean(table) for table in data.get('tableList') or []) if one],
           'choiceList': sorted((dict(one) for one in data.get('choiceList') or [] if isinstance(one, dict) and one.get('name')), key=lambda one: (str(one.get('param') or ''), one['name'])),
           'option': dict(data.get('option') or {}), 'actionList': action_list,
           'choiceMapList': sorted((dict(one) for one in data.get('choiceMapList') or [] if isinstance(one, dict) and one.get('key')), key=lambda one: one['key']),
           'timeCreated': data.get('timeCreated')}
    if data.get('local'):
        out['local'] = copy.deepcopy(data['local'])
    return out


def is_before_tables(data: dict) -> bool:
    """a document of the format before the plan held its tables: an action naming { param, table }"""
    return bool(data.get('local')) or any('param' in (one.get(side) or {}) for one in data.get('actionList') or [] for side in SIDE_LIST)


def definition_merge(external: Optional[dict], local: Optional[dict]) -> Optional[dict]:
    """The definitions of a database parameter, what a form offers of it: the plan's own tables and
    option sets assumed to be in it (local), over the active reading of the database it is bound to
    (external): { schema, tableTime, tableFrom, choiceFrom, meta } as a reading is, each table and
    option set saying where it is from (tableFrom[logical].tableId: a table of the plan). None when
    there is neither"""
    local = local or {}
    local_table, local_choice = list(local.get('tableList') or []), list(local.get('choiceList') or [])
    if external is None and not local_table and not local_choice:
        return None
    schema = (external or {}).get('schema') or {}
    table_set, choice_set = {one['logical'] for one in local_table}, {one['name'] for one in local_choice}
    table_list = [one for one in schema.get('tableList') or [] if one['logical'] not in table_set] + local_table
    choice_list = [one for one in schema.get('choiceList') or [] if one['name'] not in choice_set] + local_choice
    read_from = (external or {}).get('tableFrom') or {}
    table_from = {key: value for key, value in read_from.items() if key not in table_set}
    table_from.update({one['logical']: {'isPlan': True, 'tableId': one.get('tableId'), 'version': one.get('version'), 'isRead': one['logical'] in read_from} for one in local_table})
    choice_from = {key: value for key, value in ((external or {}).get('choiceFrom') or {}).items() if key not in choice_set}
    choice_from.update({one['name']: {'isPlan': True, **(one.get('from') or {})} for one in local_choice})
    meta_read = (external or {}).get('meta') or {}
    meta = {'hash': hash_data({'read': meta_read.get('hash'), 'plan': [[one['logical'], one.get('tableId'), one.get('version')] for one in local_table] + [[one['name'], (one.get('from') or {}).get('time')] for one in local_choice]}),
            'time': meta_read.get('time'), 'tableCount': len(table_list), 'choiceCount': len(choice_list), 'canvasCount': meta_read.get('canvasCount') or 0,
            'readTableCount': meta_read.get('tableCount') or 0, 'readChoiceCount': meta_read.get('choiceCount') or 0,
            'planTableCount': len(local_table), 'planChoiceCount': len(local_choice), 'isBound': external is not None}
    table_time = {key: value for key, value in ((external or {}).get('tableTime') or {}).items() if key not in table_set}
    return {'schema': {**schema, 'tableList': table_list, 'choiceList': choice_list}, 'tableTime': table_time, 'tableFrom': table_from, 'choiceFrom': choice_from, 'meta': meta}


# ---------- resolving: every name followed, every action compiled

class PlanResolver:
    """a plan against what it is given: its parameters followed, its actions compiled against its own
    tables. Whatever the plan says wrongly is a problem ({ level, where, message }); whatever is not
    found as expected an abnormality besides (check_depend.abnormal), said as a warning; never an
    exception"""

    def __init__(self, project, param_list: List[dict], choice_map_by_key: Optional[Dict[str, dict]] = None, option: Optional[dict] = None,
                 table_list: Optional[List[dict]] = None, choice_list: Optional[List[dict]] = None):
        self.project = project
        self.param_list = list(param_list or [])
        self.param_by_id = {str(one.get('id')): one for one in self.param_list}
        self.choice_map_by_key = dict(choice_map_by_key or {})
        self.option = option or dict(OPTION_DEFAULT)
        self.problem_list: List[dict] = []
        self.abnormal_list: List[dict] = []
        self._external: Dict[str, Optional[dict]] = {}
        self._schema: Dict[str, Optional[MigSchema]] = {}
        self.tables_set(table_list, choice_list)
        # the tables the actions read (by table, the versions read), and those their lookups refer to:
        # what is drawn, held against the databases as read
        self.table_used: Dict[str, Dict[int, dict]] = {}
        self.table_referred: Dict[str, dict] = {}
        # a parameter its actions cannot run through, and why (an abnormality of effect run)
        self.param_unrunnable: Dict[str, str] = {}
        # the action being resolved (who meets an abnormality), and why the last one resolved is left out
        self._now: Dict[str, Any] = {}
        self.left_out_why = ''

    def tables_set(self, table_list: Optional[List[dict]], choice_list: Optional[List[dict]]) -> None:
        """the plan's own tables and option sets, as they are now (again after one is taken into the plan)"""
        self.tables = PlanTableSet(table_list or [])
        self.choice_list = [dict(one) for one in choice_list or [] if isinstance(one, dict) and one.get('name')]
        self._definition: Dict[str, Optional[dict]] = {}
        self._index: Dict[str, Optional[SchemaIndex]] = {}
        self._reading: Dict[str, Optional[dict]] = {}

    def problem(self, level: str, where: str, message: str, **extra: Any) -> None:
        self.problem_list.append({'level': level, 'where': where, 'message': message, **extra})

    def abnormal_add(self, one: dict, where: str) -> None:
        """an abnormality met: kept, and said as a warning where it is"""
        self.abnormal_list.append({**one, 'where': where})
        self.problem('warning', where, one['message'], abnormal=one['kind'])

    @property
    def error_count(self) -> int:
        return sum(1 for one in self.problem_list if one['level'] == 'error')

    # ----- parameters
    def external(self, param_id: str) -> Optional[dict]:
        """the active reading of the database a parameter is bound to: what a table is copied from and
        held against. None when it is bound to none, or nothing was read of it"""
        if param_id not in self._external:
            param = self.param_by_id.get(param_id) or {}
            found = None
            database_id = str(param.get('database') or '') if param.get('type') == 'database' else ''
            if database_id and DatabaseStore(self.project).folder.find(database_id):
                try:
                    found = DatabaseObject(self.project, database_id).reading_active()
                except Exception:
                    found = None
                if found is not None and not (found.get('schema') or {}).get('tableList') and not (found.get('schema') or {}).get('choiceList'):
                    found = None
            self._external[param_id] = found
        return self._external[param_id]

    def choice_list_of(self, param_id: str) -> List[dict]:
        return [one for one in self.choice_list if str(one.get('param') or '') == param_id]

    def definition(self, param_id: str) -> Optional[dict]:
        """the tables and option sets of a database parameter, what a form offers: the plan's own (the
        latest version of each table) over the active reading of the database it is bound to
        (definition_merge); None when there is neither"""
        if param_id not in self._definition:
            param = self.param_by_id.get(param_id) or {}
            found = None
            if param.get('type') == 'database':
                found = definition_merge(self.external(param_id), {'tableList': self.tables.definition_list(param_id), 'choiceList': self.choice_list_of(param_id)})
            self._definition[param_id] = found
        return self._definition[param_id]

    # the name callers of a reading know it by
    reading_all = definition

    def index(self, param_id: str) -> Optional[SchemaIndex]:
        if param_id not in self._index:
            found = self.definition(param_id)
            self._index[param_id] = SchemaIndex(found['schema']) if found else None
        return self._index[param_id]

    def reading(self, param_id: str) -> Optional[dict]:
        """What is of concern of a database parameter (doc/chk_impl.md#of-concern): its definitions
        narrowed by the scopes it names: { schema, tableFrom, choiceFrom, meta, index, concern,
        problemList }; None when nothing is defined. What a form offers and what is suggested come
        from here. A scope that is gone, or keeps nothing, narrows nothing: said, never an empty side"""
        if param_id not in self._reading:
            param = self.param_by_id.get(param_id) or {}
            read = self.definition(param_id)
            found = None
            if read is not None:
                table_ref, choice_ref = param.get('tableScope'), param.get('choiceScope')
                found = reading_scoped(self.project, read, table_ref, choice_ref)
                lost = []

                def has_error(one: dict) -> bool:
                    return any(each['level'] == 'error' for each in one['problemList'])
                if has_error(found):
                    if table_ref and has_error(reading_scoped(self.project, read, table_ref, None)):
                        lost.append(('tableScope', table_ref))
                        table_ref = None
                        found = reading_scoped(self.project, read, table_ref, choice_ref)
                    if choice_ref and has_error(found):
                        lost.append(('choiceScope', choice_ref))
                        found = reading_scoped(self.project, read, table_ref, None)
                for key, ref in lost:
                    found['concern'][key] = {**ref, 'isMissing': True}
                found['lostList'] = lost
                found['index'] = SchemaIndex(found['schema'])
            self._reading[param_id] = found
        return self._reading[param_id]

    def schema(self, param_id: str) -> Optional[MigSchema]:
        if param_id not in self._schema:
            param = self.param_by_id.get(param_id) or {}
            found = None
            if param.get('type') == 'mig-schema' and param.get('schema'):
                try:
                    found = MigSchema(self.project, str(param.get('schema') or ''))
                except Exception:
                    found = None
            self._schema[param_id] = found
        return self._schema[param_id]

    def param_describe_list(self) -> List[dict]:
        """the parameters with what each stands for, what is not as expected said: a database with what
        it is reached through, its definitions (read and local) and what of them is of concern; a
        schema with its two databases"""
        out = []
        databases, connections, pools = DatabaseStore(self.project), ConnectionStore(self.project), PoolStore(self.project)
        for param in self.param_list:
            pid = str(param.get('id'))
            where = f'parameter {pid}'
            one = dict(param)
            if param.get('type') == 'database':
                database_id = str(param.get('database') or '')
                database = databases.folder.find(database_id) if database_id else None
                if not database_id:
                    one.update({'name': '', 'binding': 'none'})
                    self._unrunnable(pid, abnormal('binding-none', 'run', f'the parameter {pid} is bound to no database: bind it to one to run its actions', param=pid), where)
                elif not database:
                    one.update({'name': database_id, 'binding': 'missing', 'isMissing': True})
                    self._unrunnable(pid, abnormal('binding-missing', 'run', f'the database {database_id} the parameter {pid} is bound to is gone: bind it to another', param=pid, expected={'database': database_id}), where)
                else:
                    database = databases.describe(database)
                    one.update({'name': database.get('name') or database['id'], 'isExample': bool(database.get('isExample')), 'api': database.get('api'), 'binding': 'bound'})
                    self._through_describe(param, one, database, connections, pools, where)
                definition = self.definition(pid)
                meta = (definition or {}).get('meta') or {}
                reading = self.reading(pid)
                # its database as read (what a table is copied from), and the plan's own tables assumed to be in it
                one['reading'] = {key: meta.get(key) for key in ('time', 'tableCount', 'choiceCount', 'canvasCount', 'hash', 'readTableCount', 'readChoiceCount', 'planTableCount', 'planChoiceCount')}
                one['reading']['isRead'] = self.external(pid) is not None
                one['planTable'] = {'tableCount': len(self.tables.of_param(pid)), 'choiceCount': len(self.choice_list_of(pid))}
                # what is of concern of it: everything defined, or what its scopes keep of it
                one['concern'] = (reading or {}).get('concern') or {'tableCount': 0, 'tableTotal': 0, 'choiceCount': 0, 'choiceTotal': 0}
                for key, ref in (reading or {}).get('lostList') or []:
                    self.abnormal_add(abnormal('scope-missing', 'none', f'the scope of its {"tables" if key == "tableScope" else "option sets"} of concern is gone or keeps nothing: it narrows nothing',
                                               param=pid, scope=ref.get('scope'), expected=dict(ref)), where)
                for said in (reading or {}).get('problemList') or []:
                    self.problem('warning' if said['level'] == 'error' else said['level'], where, said['message'])
            elif param.get('type') == 'mig-schema':
                schema = self.schema(pid)
                if not schema:
                    one.update({'name': str(param.get('schema') or ''), 'isMissing': True, 'binding': 'missing' if param.get('schema') else 'none'})
                    self.abnormal_add(abnormal('binding-missing' if param.get('schema') else 'binding-none', 'none',
                                               f'the migration schema {param.get("schema")} the parameter {pid} is bound to is gone: bind it to another, or localize what the actions take from it'
                                               if param.get('schema') else f'the parameter {pid} is bound to no migration schema', param=pid), where)
                    out.append(one)
                    continue
                one.update({'name': schema.data.get('name') or schema.id, 'isExample': folder_is_example(schema.partition), 'source': schema.database_of('source'), 'target': schema.database_of('target'),
                            'tableMapCount': len(schema.table_map_list()), 'choiceMapCount': len(schema.choice_map_list()), 'versionByKey': schema.version_by_key(), 'binding': 'bound'})
            else:
                self.problem('error', where, f'a parameter is one of {PARAM_TYPE_LIST}')
            out.append(one)
        return out

    def _unrunnable(self, pid: str, one: dict, where: str) -> None:
        self.param_unrunnable.setdefault(pid, one['message'])
        self.abnormal_add(one, where)

    def _through_describe(self, param: dict, one: dict, database: dict, connections, pools, where: str) -> None:
        """what a bound database parameter is reached through, and its workers"""
        pid = str(param['id'])
        if param.get('pool'):
            pool = pools.folder.find(param['pool'])
            if not pool or pool.get('database') != database['id']:
                self._unrunnable(pid, abnormal('through-missing', 'run', f'the pool {param["pool"]} the parameter {pid} is reached through is gone, or reaches another database', param=pid), where)
            else:
                one.update({'throughName': pool.get('name') or param['pool'], 'throughPath': f'/pool/{param["pool"]}'})
        else:
            connection_id = param.get('connection') or database.get('connection')
            connection = connections.folder.find(connection_id) if connection_id else None
            if not connection_id:
                self._unrunnable(pid, abnormal('through-missing', 'run', f'the database {one["name"]} is reached through no connection: bind one to it, or name one here', param=pid), where)
            elif not connection or connection_id not in database.get('connectionList', []):
                self._unrunnable(pid, abnormal('through-missing', 'run', f'the connection {connection_id} the parameter {pid} is reached through is gone, or reaches {one["name"]} no more', param=pid), where)
            else:
                one.update({'connection': connection_id, 'throughName': connection.get('name') or connection_id, 'throughPath': f'/connection/{connection_id}',
                            'isConnectionDefault': not param.get('connection')})
        # its workers when the plan runs: each connection it is reached through, so many times at once
        # (doc/chk_impl.md#workers; dmt/check/check_exec.py worker_count_of counts them the same way)
        pool_found = pools.folder.find(param['pool']) if param.get('pool') else None
        per = int(param.get('workerPerConnection') or (pool_found or {}).get('workerPerConnection') or 1)
        connection_count = len((pool_found or {}).get('connectionList') or []) if param.get('pool') else (1 if one.get('connection') else 0)
        one['worker'] = {'connectionCount': connection_count, 'perConnection': per, 'count': connection_count * per, 'isOwn': bool(param.get('workerPerConnection'))}

    # ----- what an action names
    def table_side(self, ref: Optional[dict], side: str, where: str) -> Optional[Tuple[dict, dict]]:
        """A table of the plan an action reads, and the version it reads: ({ param, database,
        databaseName, table, tableId, version, versionCount, from }, the definition of that version).
        None when it cannot be found: an abnormality when the plan has no such table or version (the
        action left out), an error when the table is assumed to be in no database parameter of the plan"""
        expected = ((self._now.get('expect') or {}).get(side) or {}).get('table') or {}
        table_id = str((ref or {}).get('table') or '')
        table = self.tables.get(table_id)
        now = {'action': self._now.get('id'), 'actionName': self._now.get('name')}
        if not table:
            self.abnormal_add(abnormal('table-missing', 'action', f'the {side} table {expected.get("name") or expected.get("logical") or table_id} is not a table of the plan: point the action at one of its tables',
                                       side=side, tableId=table_id or None, table=expected.get('logical') or None, expected=expected or None, **now), where)
            return None
        version = version_get(table, (ref or {}).get('version'))
        if not version:
            self.abnormal_add(abnormal('version-missing', 'action', f'the {side} table {table_label(table)} has no version {(ref or {}).get("version")}: point the action at one of its versions',
                                       side=side, tableId=table['id'], table=version_latest(table)['definition'].get('logical'), version=(ref or {}).get('version'), param=table['param'],
                                       expected=expected or None, **now), where)
            return None
        definition = version['definition']
        pid = table['param']
        param = self.param_by_id.get(pid)
        if not param or param.get('type') != 'database':
            self.problem('error', where, f'the {side} table {table_label(table, version)} is assumed to be in {pid or "nothing"}, which is no database parameter of the plan')
            return None
        self.table_used.setdefault(table['id'], {})[version['number']] = definition
        logical = str(definition.get('logical') or '')
        reading = self.reading(pid)
        if reading and not reading['index'].table(logical):
            scope = (reading.get('concern') or {}).get('tableScope') or {}
            self.problem('warning', where, f'the table {logical} is not among the tables of concern of the parameter {pid}: its scope {scope.get("text") or scope.get("name") or scope.get("scope") or ""} leaves it out')
        database = DatabaseStore(self.project).folder.find(str(param.get('database') or '')) or {}
        info = {'param': pid, 'database': param.get('database'), 'databaseName': database.get('name') or param.get('database') or pid,
                'table': {key: definition.get(key) for key in ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')},
                'tableId': table['id'], 'version': version['number'], 'versionCount': len(table['versionList']), 'from': table.get('from')}
        return info, definition

    def table_read(self, param_id: str, logical: str) -> Optional[dict]:
        """a table of the plan assumed to be in a parameter, found by its logical name, of concern or
        not: the table a lookup refers to, read for its records whatever the scope of the plan says"""
        found = self.tables.find(param_id, logical)
        if not found:
            return None
        definition = version_latest(found)['definition']
        self.table_referred[found['id']] = definition
        return definition

    def choice_by(self, param_id: str) -> Dict[str, dict]:
        """the option sets of the plan's own assumed to be in a parameter, by name"""
        return {one['name']: one for one in self.choice_list_of(param_id)}

    def table_state_check(self, action_by_table: Dict[str, List[Tuple[str, str]]]) -> Dict[str, dict]:
        """every table of the plan an action reads (or a lookup refers to) held against its database as
        read, by its logical name: { tableId: { state, ...difference, text } } (dmt/check/check_table.py
        table_difference; state unknown: bound to nothing, or nothing read of it). Not there, or there
        with other columns, is an abnormality of effect none: said, nothing left out (the table may not
        be made yet: it is read from there when the plan runs)"""
        out: Dict[str, dict] = {}
        for table in self.tables.table_list:
            if table['id'] not in self.table_used and table['id'] not in self.table_referred:
                continue
            external = self.external(table['param'])
            version_number = max(self.table_used.get(table['id']) or {version_latest(table)['number']: None})
            definition = (version_get(table, version_number) or version_latest(table))['definition']
            logical = str(definition.get('logical') or '')
            if external is None:
                out[table['id']] = {'state': 'unknown', 'text': ''}
                continue
            read = SchemaIndex(external['schema']).table(logical)
            found = table_difference(definition, read)
            found['text'] = difference_text(found)
            found['timeRead'] = (external.get('meta') or {}).get('time')
            out[table['id']] = found
            database = (DatabaseStore(self.project).folder.find(str((self.param_by_id.get(table['param']) or {}).get('database') or '')) or {}).get('name') or table['param']
            for aid, name in action_by_table.get(table['id']) or [('', '')]:
                detail = {'param': table['param'], 'tableId': table['id'], 'table': logical, 'version': version_number, 'action': aid or None, 'actionName': name or None}
                if found['state'] == 'not-read':
                    self.abnormal_add(abnormal('table-not-read', 'none', f'the table {logical} is not in {database} as read: not made there yet, or not read since. It is read from there when the plan runs', **detail),
                                      f'table {table_label(table)}')
                elif found['state'] == 'differs':
                    self.abnormal_add(abnormal('table-differs', 'none', f'the table {logical} of the plan differs from {database} as read: {found["text"]}', found=found, **detail), f'table {table_label(table)}')
        return out

    def choice_map_get(self, ref: dict) -> Tuple[Optional[dict], str]:
        """an option set map by how a rule names it: (the map, '') or (None, why not)"""
        source = (ref or {}).get('from')
        if source == 'inline':
            return {'name': 'its own map', 'optionList': ref.get('optionList') or [], 'onMissing': ref.get('onMissing') or 'fail'}, ''
        if source == 'plan':
            found = self.choice_map_by_key.get(str(ref.get('key') or ''))
            return (found, '') if found else (None, f'the plan has no option set map {ref.get("key")}')
        if source == 'schema':
            if str(ref.get('param') or '') not in self.param_by_id:
                return None, f'the plan has no migration schema parameter {ref.get("param")}'
            schema = self.schema(str(ref.get('param') or ''))
            if not schema:
                return None, f'the migration schema of the parameter {ref.get("param")} is gone: its option set map {ref.get("key")} is not known'
            found = dict(schema.choice_map_list()).get(str(ref.get('key') or ''))
            return (found, '') if found else (None, f'the migration schema {schema.data.get("name") or schema.id} has no option set map {ref.get("key")}')
        return None, ''

    def table_map(self, ref: dict, where: str) -> Optional[Tuple[MigSchema, dict]]:
        """the table map a rule set is taken from: (the schema, the map); None when it is not there (said)"""
        param_id = str((ref or {}).get('param') or '')
        if (self.param_by_id.get(param_id) or {}).get('type') != 'mig-schema':
            self.problem('error', where, f'its rules come from the parameter {param_id}, which is no migration schema of the plan')
            return None
        schema = self.schema(param_id)
        table = str((ref or {}).get('table') or '')
        if not schema or not schema.table_map(table):
            said = f'the migration schema of the parameter {param_id} is gone' if not schema else f'the migration schema {schema.data.get("name") or schema.id} has no table map of {table}'
            self.abnormal_add(abnormal('table-map-missing', 'action', f'{said}: write its rules into the action, or bind the parameter to another schema', param=param_id, table=table,
                                       action=self._now.get('id'), actionName=self._now.get('name')), where)
            return None
        return schema, schema.table_map(table)

    # ----- an action
    def action_resolve(self, aid: str, action: dict) -> Optional[dict]:
        """An action compiled into its spec (doc/chk_impl_action.md#the-spec): its two tables as defined,
        its filters checked, how a row is found, every column rule a pipeline, what is read of each side.
        None when it cannot run: an error of the plan, or what it needs is not there (the action left
        out: self.left_out_why). A rule whose column is gone is left out of the spec (leftOutList), the
        rest compared"""
        kind = action.get('kind') or 'row-compare'
        name = action.get('name') or ''
        where = f'action {name or aid}'
        self.left_out_why = ''
        if kind not in ACTION_KIND_BY_ID:
            self.problem('error', where, f'an action is one of {", ".join(ACTION_KIND_BY_ID)}, not {kind}')
            return None
        error_before, abnormal_before = self.error_count, len(self.abnormal_list)
        self._now = {'id': aid, 'name': name or self.action_label(action), 'expect': action.get('expect') or {}, 'effect': 'action'}
        found_source = self.table_side(action.get('source'), 'source', where)
        found_target = self.table_side(action.get('target'), 'target', where)
        if not found_source or not found_target:
            return self._left_out(abnormal_before)
        (source, source_table), (target, target_table) = found_source, found_target
        if not name:
            name = f'{source["table"]["name"] or source["table"]["logical"]} → {target["table"]["name"] or target["table"]["logical"]}'
            where = f'action {name}'
            self._now['name'] = name
        param_of = {'source': source['param'], 'target': target['param']}
        table_of = {'source': source_table, 'target': target_table}
        self._now['logical'] = {'source': source['table']['logical'], 'target': target['table']['logical']}
        self._now['tableId'] = {'source': source['tableId'], 'target': target['tableId']}
        spec: Dict[str, Any] = {'id': aid, 'kind': kind, 'name': name, 'source': source, 'target': target, 'noteList': [], 'leftOutList': []}
        self._expect_check(action, table_of, param_of, where)
        source_type = {column['logical']: column.get('type') for column in source_table.get('columnList') or []}
        target_type = {column['logical']: column.get('type') for column in target_table.get('columnList') or []}
        # which rows are checked: a filter of the source rows, and one of the rows of the target. A
        # condition on a column that is gone cannot be judged: the action is left out
        for key, side, type_by in (('filter', 'source', source_type), ('targetFilter', 'target', target_type)):
            missing = [logical for logical in filter_column_list(action.get(key)) if logical not in type_by]
            for logical in missing:
                self._missing('column-missing', f'{side} filter', f'the {side} table has no column {logical} (a condition of its rows checked)', side=side, column=logical, use='filter')
            spec.update(self._filter_resolve(action.get(key), type_by, key, where, is_column_checked=not missing))
        if kind == 'row-count':
            spec['readSource'] = [_read_of(source_table, logical) for logical in filter_column_list(spec.get('filter')) if logical in source_type]
            spec['readTarget'] = [_read_of(target_table, logical) for logical in filter_column_list(spec.get('targetFilter')) if logical in target_type]
            if self.error_count != error_before:
                return None
            return self._left_out(abnormal_before) if self._is_action_left_out(abnormal_before) else spec
        ctx = RuleContext(source_table, target_table, self.choice_by(source['param']), self.choice_by(target['param']), self.choice_map_get,
                          lambda level, column, message: self.problem(level, f'{where} · {column}', message),
                          table_get=lambda side, logical: self.table_read(param_of[side], logical),
                          missing_add=lambda kind_of, at, message, **detail: self._missing(kind_of, at, message, **detail))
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
        self._now['effect'] = 'action'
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
        spec['columnList'] = []
        self._now['effect'] = 'rule'
        for index, rule in enumerate(rule_list):
            missing_before = len(self.abnormal_list)
            compiled = rule_compile(rule, index, ctx)
            if compiled:
                spec['columnList'].append(compiled)
            elif len(self.abnormal_list) > missing_before:
                # what it needs is not there: the rule is left out, not compared, and said with why
                spec['leftOutList'].append({'index': index, 'source': rule.get('source'), 'target': rule.get('target'), 'compare': rule.get('compare') or 'same',
                                            'why': self.abnormal_list[-1]['message'], 'kind': self.abnormal_list[-1]['kind']})
        self._now['effect'] = 'action'
        if not any(column['judge'] == 'equal' for column in spec['columnList']) and self.error_count == error_before and not self._is_action_left_out(abnormal_before):
            self.problem('warning', where, 'no column is compared: a row is only looked for in the target')
        spec['batchSize'] = int(action.get('batchSize') or self.option['batchSize'])
        if spec['identify']:
            spec['readSource'], spec['readTarget'] = _read_list_of(spec, source_table, target_table)
        if self.error_count != error_before:
            return None
        if self._is_action_left_out(abnormal_before) or not spec['identify']:
            return self._left_out(abnormal_before)
        return spec

    def action_label(self, action: dict) -> str:
        """an action without a name of its own, as it is called: its two tables"""
        def side_name(side: str) -> str:
            ref = action.get(side) or {}
            table = self.tables.get(str(ref.get('table') or ''))
            if table:
                return table_label(table, version_get(table, ref.get('version')))
            expected = ((action.get('expect') or {}).get(side) or {}).get('table') or {}
            return str(expected.get('name') or expected.get('logical') or ref.get('table') or '?')
        return f'{side_name("source")} → {side_name("target")}'

    def _is_action_left_out(self, abnormal_before: int) -> bool:
        return any(one['effect'] == 'action' for one in self.abnormal_list[abnormal_before:])

    def _left_out(self, abnormal_before: int) -> None:
        found = next((one for one in self.abnormal_list[abnormal_before:] if one['effect'] == 'action'), None)
        self.left_out_why = found['message'] if found else ''
        return None

    def _missing(self, kind: str, at: str, message: str, side: Optional[str] = None, param: Optional[str] = None, use: Optional[str] = None,
                 isIgnored: bool = False, isReferred: bool = False, **detail: Any) -> None:
        """a dependency an action needs, not there: of a rule (left out), of its key or of a condition
        of its rows (the action left out), of a rule that compares nothing anyway (nothing left out)"""
        now = self._now
        effect = 'action' if use in ('key', 'filter') else 'none' if isIgnored else now.get('effect') or 'rule'
        side_param = (now.get('param') or {}).get(side) if side else None
        column = detail.pop('column', None)
        table = detail.pop('table', None)
        if not isReferred and side and table is None:
            table = (now.get('logical') or {}).get(side) or ((now.get('expect') or {}).get(side) or {}).get('table', {}).get('logical')
        if not isReferred and side and 'tableId' not in detail:
            detail['tableId'] = (now.get('tableId') or {}).get(side)
        expected = None
        if column and side and not isReferred:
            expected = (((now.get('expect') or {}).get(side) or {}).get('column') or {}).get(column)
        self.abnormal_add(abnormal(kind, effect, message, param=param or side_param, side=side, table=table, column=column, expected=expected or None,
                                   action=now.get('id'), actionName=now.get('name'), use=use, isReferred=isReferred or None, **detail),
                          f'action {now.get("name") or now.get("id")} · {at}')

    def _expect_check(self, action: dict, table_of: Dict[str, dict], param_of: Dict[str, str], where: str) -> None:
        """the columns an action expects, held against its tables as they are defined now: one there but
        not as expected (its type, its option set, the tables it refers to) is said, compared still"""
        self._now['param'] = dict(param_of)
        for side in SIDE_LIST:
            # a table of another name than it was written for: it was moved to another table, or the
            # table renamed in the version it reads. Said; its columns are held against what it reads
            table_expected = ((action.get('expect') or {}).get(side) or {}).get('table') or {}
            logical_now = str(table_of[side].get('logical') or '')
            if table_expected.get('logical') and table_expected['logical'] != logical_now:
                self.abnormal_add(abnormal('table-changed', 'none', f'the {side} table is {logical_now}, and the action was written for {table_expected["logical"]}', param=param_of[side], side=side,
                                           tableId=str((action.get(side) or {}).get('table') or ''), table=logical_now, expected=table_expected, found={'logical': logical_now, 'name': table_of[side].get('name') or ''},
                                           action=self._now.get('id'), actionName=self._now.get('name')), where)
            column_by = {one['logical']: one for one in table_of[side].get('columnList') or []}
            for logical, expected in (((action.get('expect') or {}).get(side) or {}).get('column') or {}).items():
                found = column_by.get(logical)
                change_list = column_change_list(expected or {}, found) if found else []
                if change_list:
                    said = ', '.join(f'its {one["key"]} {one["expected"] or "none"} → {one["found"] or "none"}' for one in change_list)
                    self.abnormal_add(abnormal('column-changed', 'none', f'the {side} column {logical} is not as expected: {said}', param=param_of[side], side=side, table=table_of[side]['logical'],
                                               tableId=(self._now.get('tableId') or {}).get(side),
                                               column=logical, expected=expected, found={key: found.get(key) for key in ('name', 'type', 'choice', 'targetList') if found.get(key)},
                                               changeList=change_list, action=self._now.get('id'), actionName=self._now.get('name')), f'{where} · {logical}')

    def _filter_resolve(self, node: Optional[dict], type_by: Dict[str, str], key: str, where: str, is_column_checked: bool = True) -> dict:
        if filter_is_empty(node):
            return {key: None, f'{key}Text': '', f'{key}TypeByColumn': {}}
        for one in filter_check(node, type_by if is_column_checked else None):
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
    for logical in filter_column_list(spec.get('targetFilter')):
        add('target', logical)
    source_known = {column['logical'] for column in source_table.get('columnList') or []}
    target_known = {column['logical'] for column in target_table.get('columnList') or []}
    return ([_read_of(source_table, logical, is_name) for logical, is_name in wanted['source'].items() if logical in source_known and logical != source_table.get('primaryId')],
            [_read_of(target_table, logical, is_name) for logical, is_name in wanted['target'].items() if logical in target_known and logical != target_table.get('primaryId')])


# ---------- an action as it is written

def action_check(action: dict) -> dict:
    """an action as it may be written: refused otherwise. Answers it in its full form (what it expects
    of its tables is the plan's to write: action_write)"""
    if not isinstance(action, dict):
        raise invalid('an action is { kind, source: { table, version }, target: { table, version }, ... }')
    kind = action.get('kind') or 'row-compare'
    if kind not in ACTION_KIND_BY_ID:
        raise invalid(f'an action is one of {", ".join(ACTION_KIND_BY_ID)}')
    out: Dict[str, Any] = {'kind': kind, 'name': str(action.get('name') or '')}
    for side in ('source', 'target'):
        out[side] = side_check(action.get(side), side)
    for key in ('filter', 'targetFilter'):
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


SIDE_TAKE_WORD = ('a table of the plan { table, version? }; or one taken into it, assumed to be in a database parameter: { param, table } (of its database as read), '
                  '{ param, copyOf: source } (a copy of the table of the other side), { param, from: { param | database, table } } (of another database as read), '
                  '{ param, definition } (written whole)')


def side_check(ref: Any, side: str) -> dict:
    """a side of an action as it may be written: a table of the plan and the version it reads, or what is
    taken into the plan for it when the action is written (_side_take)"""
    ref = ref if isinstance(ref, dict) else {}
    if ref.get('param'):
        out: Dict[str, Any] = {'param': str(ref['param'])}
        if ref.get('definition') is not None:
            out['definition'] = definition_check(ref['definition'])
        elif ref.get('copyOf'):
            if ref['copyOf'] not in SIDE_LIST or ref['copyOf'] == side:
                raise invalid(f'the {side} table is a copy of the table of the other side: copyOf names it ({[one for one in SIDE_LIST if one != side][0]})')
            out['copyOf'] = str(ref['copyOf'])
        elif isinstance(ref.get('from'), dict) and ref['from'].get('table') and (ref['from'].get('param') or ref['from'].get('database')):
            out['from'] = {key: str(ref['from'][key]) for key in ('param', 'database', 'table') if ref['from'].get(key)}
        elif ref.get('table'):
            out['table'] = str(ref['table'])
        else:
            raise invalid(f'the {side} table of an action is {SIDE_TAKE_WORD}')
        for key in ('logical', 'name'):
            if ref.get(key):
                out[key] = str(ref[key])
        return out
    if not ref.get('table'):
        raise invalid(f'the {side} table of an action is {SIDE_TAKE_WORD}')
    out = {'table': str(ref['table'])}
    if ref.get('version') not in (None, ''):
        try:
            out['version'] = int(str(ref['version']).lstrip('v'))
        except ValueError:
            raise invalid(f'the version of the {side} table is its number')
    return out


def side_is_taken(ref: dict) -> bool:
    """a side naming what is taken into the plan, not a table of it yet"""
    return bool((ref or {}).get('param'))


def action_written_of(action: dict) -> dict:
    """an action as the apis answer it: as written, without its id"""
    return {key: value for key, value in action.items() if key != 'id'}


# ---------- the plan as a document

class CheckPlan:
    """A check plan, read as a person works on it: its changes not saved yet (the draft) over the
    version checked out (the head of its item); with version, that version alone, read and never written"""

    def __init__(self, project, pid: str, version: str = ''):
        self.project = project
        self.workspace = project.workspace
        self.id = pid
        record = self.workspace.record(pid)
        if not record or record.get('kind') != KIND_PLAN:
            raise not_found(f'no check plan {pid}')
        self.partition = record.get('partition') or 'real'
        self.head = self.workspace.version_head(pid)
        self.version_view = ''
        self.is_dirty = False
        if version:
            self.version_view = self.version_id_of(version)
            self.data = self._document_read(self.workspace.data_of_version(pid, self.version_view))
            return
        draft = self.workspace.data(key_draft(pid)) if self.workspace.has(key_draft(pid)) else None
        document = (draft or {}).get('document')
        if isinstance(document, dict):
            self.data = self._document_read(document)
            self.is_dirty = True
        else:
            self.data = self._document_read(self.workspace.data(pid) or {})

    def _document_read(self, data: Any) -> dict:
        """a document as the plan works on it: one of the format before its tables made one holding them"""
        document = document_of(copy.deepcopy(data))
        if is_before_tables(document):
            document = document_of(document_upgrade(self.project, document))
        return document

    # ----- what it is made of
    @property
    def param_list(self) -> List[dict]:
        return list(self.data.get('paramList') or [])

    def action_list(self) -> List[Tuple[str, dict]]:
        """its actions in the order they run"""
        return [(one['id'], action_written_of(one)) for one in self.data.get('actionList') or []]

    def action_find(self, aid: str) -> Optional[dict]:
        return next((one for one in self.data.get('actionList') or [] if one.get('id') == aid), None)

    def choice_map_list(self) -> List[Tuple[str, dict]]:
        return [(one['key'], {key: value for key, value in one.items() if key != 'key'}) for one in self.data.get('choiceMapList') or []]

    def option(self) -> dict:
        return option_resolve(self.project, self.data.get('option'))

    @property
    def table_list(self) -> List[dict]:
        return list(self.data.get('tableList') or [])

    def resolver(self) -> PlanResolver:
        return PlanResolver(self.project, self.param_list, dict(self.choice_map_list()), self.option(), self.table_list, self.data.get('choiceList') or [])

    # ----- its versions
    def version_list(self) -> List[dict]:
        """its versions, the first first, each numbered: [{ versionId, number, time, note, isHead, isLocked }]"""
        out = []
        for number, one in enumerate(reversed(self.workspace.version_list(self.id)), 1):
            out.append({'versionId': one['versionId'], 'number': number, 'time': one.get('time'), 'note': one.get('note') or '', 'isHead': bool(one.get('isHead')), 'isLocked': bool(one.get('isLocked'))})
        return out

    def version_id_of(self, said: str) -> str:
        """a version by its id, or by v{number}"""
        found = self.version_list()
        text = str(said or '')
        number = int(text[1:]) if text[:1] == 'v' and text[1:].isdigit() else None
        one = next((one for one in found if one['versionId'] == text or (number is not None and one['number'] == number)), None)
        if not one:
            raise not_found(f'the check plan {self.data.get("name") or self.id} has no version {said}')
        return one['versionId']

    def version_info(self) -> dict:
        """the version read: { id, number, count, time, note, isLocked, isHead, isDirty, isView }"""
        found = self.version_list()
        chosen = self.version_view or self.head
        one = next((one for one in found if one['versionId'] == chosen), found[-1] if found else {})
        return {'id': one.get('versionId'), 'number': one.get('number') or 0, 'count': len(found), 'time': one.get('time'), 'note': one.get('note') or '',
                'isLocked': bool(one.get('isLocked')), 'isHead': chosen == self.head, 'isDirty': self.is_dirty, 'isView': bool(self.version_view)}

    # ----- writes
    def _writable(self) -> None:
        if self.version_view:
            raise invalid('a version of a check plan is read, never changed: check it out to change it')

    def write(self, note: str = 'changed') -> None:
        """the plan as it is now kept as its changes not saved yet (the draft); none when it is as saved"""
        self._writable()
        document = document_of(self.data)
        is_same = hash_data(document) == hash_data(document_of(self.workspace.data(self.id) or {}))
        has_draft = self.workspace.has(key_draft(self.id))
        if is_same and not (has_draft and (self.workspace.data(key_draft(self.id)) or {}).get('document') is not None):
            self.is_dirty = False
            return
        self.workspace.put(KIND_DRAFT, key_draft(self.id), {'format': DRAFT_FORMAT, 'base': self.head, 'time': time_now(), 'document': None if is_same else document},
                           partition=self.partition, lang='json', name=f'{document.get("name") or self.id}: changes not saved', path_list=[], note=note, mode='in-place')
        self.is_dirty = not is_same

    def _draft_clear(self) -> None:
        if self.workspace.has(key_draft(self.id)) and (self.workspace.data(key_draft(self.id)) or {}).get('document') is not None:
            self.workspace.put(KIND_DRAFT, key_draft(self.id), {'format': DRAFT_FORMAT, 'base': self.head, 'time': time_now(), 'document': None},
                               partition=self.partition, lang='json', path_list=[], note='saved', mode='in-place')
        self.is_dirty = False

    def save(self, is_new_version: bool = False, note: str = '') -> None:
        """the changes saved: into the version checked out (unless it is kept as it was: locked, as a
        version an execution was made from is), or as a new version, the head from then on"""
        self._writable()
        info = self.version_info()
        document = document_of(self.data)
        name = document.get('name') or self.id
        # a plan opened from a file (doc/dmt_impl_file.md): the file is its one version, saved where it is
        is_external = self.workspace.is_external(self.id)
        if is_external and is_new_version:
            raise invalid(f'{name} is kept in a file, which holds one version: save it into the file, save it as another file, or import it into the workspace to keep versions')
        if not is_new_version:
            if not self.is_dirty:
                return
            if info['isLocked']:
                raise conflict(f'version {info["number"]} of {name} is kept as it was, {LOCK_WHY}: save the changes as a new version')
            self.workspace.put(KIND_PLAN, self.id, document, partition=self.partition, lang='json', name=name, path_list=[plan_path(self.id)], note=note or 'saved', mode='in-place')
        else:
            if not self.is_dirty:
                raise invalid(f'nothing changed since version {info["number"]}: there is nothing to save as a new version')
            self.workspace.put(KIND_PLAN, self.id, document, partition=self.partition, lang='json', name=name, path_list=[plan_path(self.id)], note=note or 'saved as a new version')
        self.head = self.workspace.version_head(self.id)
        self._draft_clear()
        if is_external:
            self.workspace.external_save(self.id)

    def discard(self) -> None:
        self._writable()
        self._draft_clear()
        self.data = self._document_read(self.workspace.data(self.id) or {})

    def checkout(self, version: str, is_discarded: bool = False) -> None:
        """another version made the head: what is read and changed from now on"""
        self._writable()
        if self.is_dirty and not is_discarded:
            raise conflict('the plan has changes not saved: save them, or discard them, before checking out another version')
        chosen = self.version_id_of(version)
        if chosen != self.head:
            self.workspace.head_set(self.id, chosen)
            self.head = chosen
        self._draft_clear()
        self.data = self._document_read(self.workspace.data(self.id) or {})
        self.workspace.meta_set(self.id, name=self.data.get('name') or self.id)

    def version_lock(self, version_id: str) -> None:
        """a version kept as it was from now on: an execution was made from it, and says so. A plan kept in a
        file has no versions to keep: the execution says the file it came from"""
        if self.workspace.is_external(self.id):
            return
        self.workspace.version_lock_set(self.id, version_id, True)

    # ----- what the apis answer
    def describe(self, is_detailed: bool = False, resolved: Optional[dict] = None) -> dict:
        action_list = self.action_list()
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'description': self.data.get('description') or '', 'note': self.data.get('note') or '',
               **folder_describe(self.partition), 'timeCreated': self.data.get('timeCreated'), 'paramList': self.param_list,
               'actionCount': len(action_list), 'actionDisabledCount': sum(1 for _, one in action_list if one.get('isDisabled')), 'choiceMapCount': len(self.data.get('choiceMapList') or []),
               'tableCount': len(self.table_list), 'choiceCount': len(self.data.get('choiceList') or []), 'version': self.version_info(),
               # its tables in short, without resolving it: what the graph holds of them
               'tableSummaryList': [_table_summary_of(one) for one in self.table_list if isinstance(one, dict) and one.get('id')]}
        if not is_detailed:
            return out
        found = resolved or self.resolve()
        resolver = found['resolver']
        out['paramList'] = found['paramList']
        out['option'] = resolver.option
        out['optionSaid'] = dict(self.data.get('option') or {})
        out['actionList'] = found['actionList']
        out['choiceMapList'] = [{'key': key, **one} for key, one in self.choice_map_list()]
        # the scopes of the plan's own, for whoever chooses one (those of its databases are the databases')
        store = ScopeStore(self.project, self.id)
        out['scopeList'] = [store.describe(scope) for scope in store.list()]
        out['problemList'] = resolver.problem_list
        out['dependList'] = abnormality_group_list(resolver.abnormal_list)
        out['isRunnable'] = resolver.error_count == 0 and any(one['isRunnable'] for one in out['actionList'])
        # what the drawings follow: the plan as it is now, the readings its tables are held against
        out['revision'] = hash_data([document_of(self.data), [one.get('reading', {}).get('hash') for one in found['paramList']]])
        out['versionByKey'] = {self.id: out['revision']}
        # the tables of the plan (what each is, where it is assumed to be, its versions, what reads it,
        # what it is against its database as read), and the definition of every version an action reads
        # and of the latest: what the pages draw (tableOf of view/check-data.js)
        out['tableList'] = table_describe_list(self, resolver, found['actionList'], found['tableState'])
        out['tableById'] = table_by_id_of(self, resolver)
        # the option sets the columns of those use: what the pages draw
        used_by_param: Dict[str, set] = {}
        for table in self.table_list:
            for number in set(resolver.table_used.get(table['id']) or {}) | {version_latest(table)['number']}:
                version = version_get(table, number)
                used_by_param.setdefault(table['param'], set()).update(choice_used_of(version['definition'] if version else None))
        out['choiceByParam'] = {param_id: {name: choice for name, choice in resolver.choice_by(param_id).items() if name in used} for param_id, used in used_by_param.items()}
        # and the option sets of the plan's own mappings: their scenes draw both with their options
        for one in out['choiceMapList']:
            for side in ('source', 'target'):
                param_id, name = str((one.get(side) or {}).get('param') or ''), str((one.get(side) or {}).get('choice') or '')
                choice = resolver.choice_by(param_id).get(name) if param_id and name else None
                if choice:
                    out['choiceByParam'].setdefault(param_id, {})[name] = choice
        return out

    def resolve(self) -> dict:
        """every action resolved once: { resolver, paramList, actionList (as the page reads them), specById }"""
        resolver = self.resolver()
        param_list = resolver.param_describe_list()
        action_out, spec_by = [], {}
        for aid, action in self.action_list():
            before = len(resolver.problem_list)
            abnormal_before = len(resolver.abnormal_list)
            spec = resolver.action_resolve(aid, action)
            if spec:
                spec_by[aid] = spec
            # the parameters its tables are assumed to be in: what it is read through
            param_used = [str((resolver.tables.get(str((action.get(side) or {}).get('table') or '')) or {}).get('param') or '') for side in SIDE_LIST]
            unreachable = next((resolver.param_unrunnable[one] for one in param_used if one in resolver.param_unrunnable), '')
            left_out = resolver.left_out_why or (unreachable if spec else '')
            action_out.append({'id': aid, **action, 'tableBySide': table_by_side_of(resolver, action), 'isRunnable': bool(spec) and not action.get('isDisabled') and not unreachable,
                               'isLeftOut': bool(left_out), 'leftOutWhy': left_out, 'resolved': _spec_summary(spec) if spec else None,
                               'problemList': resolver.problem_list[before:], 'dependCount': len(resolver.abnormal_list) - abnormal_before})
        _choice_map_check(self, resolver)
        # every table read held against its database as read: what differs is said, nothing left out
        action_by_table: Dict[str, List[Tuple[str, str]]] = {}
        for one in action_out:
            for side in SIDE_LIST:
                table_id = str((one.get(side) or {}).get('table') or '')
                if table_id and (one['id'], one.get('name') or resolver.action_label(one)) not in action_by_table.get(table_id, []):
                    action_by_table.setdefault(table_id, []).append((one['id'], one.get('name') or resolver.action_label(one)))
        table_state = resolver.table_state_check(action_by_table)
        return {'resolver': resolver, 'paramList': param_list, 'actionList': action_out, 'specById': spec_by, 'tableState': table_state, 'actionByTable': action_by_table}


def _table_summary_of(table: dict) -> dict:
    """a table of the plan in short, read as the document holds it (nothing copied)"""
    version_list = [one for one in table.get('versionList') or [] if isinstance(one, dict)]
    definition = (version_list[-1].get('definition') if version_list else None) or {}
    return {'id': table['id'], 'param': str(table.get('param') or ''), 'logical': definition.get('logical') or '', 'name': definition.get('name') or '', 'version': len(version_list) or 1}


def _spec_summary(spec: dict) -> dict:
    """a spec as a page reads it: without what only a batch needs"""
    out = {key: spec.get(key) for key in ('name', 'source', 'target', 'filter', 'filterText', 'targetFilter', 'targetFilterText', 'identify', 'identifyFrom', 'columnFrom', 'ruleList', 'columnList',
                                          'leftOutList', 'batchSize', 'noteList')
           if spec.get(key) is not None}
    if spec.get('columnList') is not None:
        out['compareCount'] = compare_count_of(spec['columnList'])
    return out


def _choice_map_check(plan: CheckPlan, resolver: PlanResolver) -> None:
    """the plan's own option set maps against the option sets they name: a map is value to value, so an
    option set not defined is said and the map still works"""
    for key, one in plan.choice_map_list():
        where = f'option set map {key}'
        found = {}
        for side in ('source', 'target'):
            said = one.get(side) or {}
            found[side] = resolver.choice_by(str(said.get('param') or '')).get(str(said.get('choice') or ''))
            if not found[side]:
                resolver.abnormal_add(abnormal('choice-missing', 'none', f'the option set {said.get("choice")} of the parameter {said.get("param")} is not defined: the mapping {one.get("name") or key} still maps its values',
                                               param=said.get('param'), choice=said.get('choice'), map=key), where)
        if found['target']:
            value_set = {option.get('value') for option in found['target'].get('optionList') or []}
            for pair in one.get('optionList') or []:
                if pair.get('target') is not None and pair.get('target') not in value_set:
                    resolver.problem('warning', where, f'{pair.get("source")} maps to {pair.get("target")}, which the target option set lacks')


# ---------- the tables of the plan (doc/chk_impl.md#the-tables-of-a-plan; dmt/check/check_table.py)

def table_by_side_of(resolver: PlanResolver, action: dict) -> dict:
    """what each side of an action reads, as a page says it: { side: { id, version, param, logical, name,
    versionCount, isLatest, isMissing? } }"""
    out = {}
    for side in SIDE_LIST:
        ref = action.get(side) or {}
        table = resolver.tables.get(str(ref.get('table') or ''))
        version = version_get(table, ref.get('version')) if table else None
        if not table or not version:
            expected = ((action.get('expect') or {}).get(side) or {}).get('table') or {}
            out[side] = {'id': ref.get('table'), 'version': ref.get('version'), 'param': (table or {}).get('param'), 'logical': expected.get('logical') or '', 'name': expected.get('name') or '', 'isMissing': True}
            continue
        definition = version['definition']
        out[side] = {'id': table['id'], 'version': version['number'], 'param': table['param'], 'logical': definition.get('logical') or '', 'name': definition.get('name') or '',
                     'versionCount': len(table['versionList']), 'isLatest': version['number'] == len(table['versionList'])}
    return out


def table_describe_list(plan: 'CheckPlan', resolver: PlanResolver, action_out: List[dict], table_state: Dict[str, dict]) -> List[dict]:
    """the tables of the plan as its page lists them: what each is, where it is assumed to be, where it
    came from, its versions, the actions reading each version, what it is against its database as read"""
    database_name = {one['id']: one.get('name') or one['id'] for one in plan.param_list}
    databases = DatabaseStore(plan.project)
    for param in plan.param_list:
        if param.get('type') == 'database' and param.get('database'):
            database_name[param['id']] = (databases.folder.find(str(param['database'])) or {}).get('name') or param['database']
    out = []
    for table in resolver.tables.table_list:
        latest = version_latest(table)
        reader_list = []
        for one in action_out:
            for side in SIDE_LIST:
                ref = one.get(side) or {}
                if ref.get('table') == table['id']:
                    reader_list.append({'id': one['id'], 'name': one.get('name') or resolver.action_label(one), 'side': side, 'version': ref.get('version'), 'isLeftOut': bool(one.get('isLeftOut'))})
        definition = latest['definition']
        out.append({'id': table['id'], 'param': table['param'], 'databaseName': database_name.get(table['param']) or table['param'], 'logical': definition.get('logical') or '',
                    'name': definition.get('name') or '', 'note': table.get('note') or '', 'from': table.get('from') or {}, 'columnCount': len(definition.get('columnList') or []),
                    'version': latest['number'], 'versionList': [{'number': one['number'], 'time': one.get('time'), 'note': one.get('note') or '', 'columnCount': len(one['definition'].get('columnList') or []),
                                                                 'logical': one['definition'].get('logical') or '', 'readerCount': sum(1 for each in reader_list if each['version'] == one['number'])}
                                                                for one in table['versionList']],
                    'actionList': reader_list, 'isReferred': table['id'] in resolver.table_referred, 'state': table_state.get(table['id']) or {'state': 'unused', 'text': ''}})
    return out


def table_by_id_of(plan: 'CheckPlan', resolver: PlanResolver) -> Dict[str, dict]:
    """every table of the plan with the definition of each version an action reads and of the latest:
    { id: { id, param, version (the latest), versionCount, definitionByVersion: { number: definition } } }"""
    out = {}
    for table in resolver.tables.table_list:
        wanted = set(resolver.table_used.get(table['id']) or {}) | {version_latest(table)['number']}
        out[table['id']] = {'id': table['id'], 'param': table['param'], 'version': version_latest(table)['number'], 'versionCount': len(table['versionList']),
                            'definitionByVersion': {str(one['number']): one['definition'] for one in table['versionList'] if one['number'] in wanted}}
    return out


def _database_of_param(resolver: PlanResolver, param_id: str) -> dict:
    param = resolver.param_by_id.get(param_id) or {}
    return DatabaseStore(resolver.project).folder.find(str(param.get('database') or '')) or {}


def _read_table(resolver: PlanResolver, param_id: str = '', database_id: str = '', logical: str = '') -> Tuple[dict, dict]:
    """a table as its database was read last, and where it was read: (the table, from). Of the database a
    parameter is bound to, or of a database named; failing that, as a migration schema of the plan froze
    it of that database. Refused when it was read nowhere"""
    if database_id:
        database = DatabaseStore(resolver.project).get(database_id)
        try:
            external = DatabaseObject(resolver.project, database['id']).reading_active()
        except Exception:
            external = None
    else:
        param = resolver.param_by_id.get(param_id)
        if not param or param.get('type') != 'database':
            raise invalid(f'the plan has no database parameter {param_id}')
        database = _database_of_param(resolver, param_id)
        external = resolver.external(param_id)
    found = SchemaIndex(external['schema']).table(logical) if external else None
    now = time_now()
    if found:
        read_from = (external.get('tableFrom') or {}).get(logical) or {}
        return found, {'kind': 'reading', 'database': database.get('id'), 'databaseName': database.get('name') or database.get('id'), **({'param': param_id} if param_id else {}), 'table': logical,
                       'item': read_from.get('item'), 'versionId': read_from.get('versionId'), 'timeRead': read_from.get('timeRead'), 'time': now}
    # a table a migration schema of the plan froze of that database (a plan made from a schema, its target not read again)
    for param in resolver.param_list:
        schema = resolver.schema(str(param.get('id'))) if param.get('type') == 'mig-schema' else None
        for side in SIDE_LIST if schema else ():
            if database.get('id') and schema.database_of(side) == database.get('id'):
                frozen = schema.frozen_table(logical, side)
                if frozen:
                    return frozen, {'kind': 'schema', 'schema': schema.id, 'schemaName': schema.data.get('name') or schema.id, 'side': side, 'table': logical, 'time': now}
    raise invalid(f'{logical} is not in {database.get("name") or param_id or database_id} as read: scan its tables, or make the table in the plan')


def _choice_take(plan: 'CheckPlan', resolver: PlanResolver, into_param: str, name_list: List[str], from_param: str = '', database_id: str = '') -> List[str]:
    """the option sets named copied into the plan, assumed to be in a parameter (those it has there
    already stay as they are): from the plan's own of another parameter, else from a database as read.
    Answers those copied; one found nowhere is left (a rule needing its labels says so)"""
    have = {one['name'] for one in resolver.choice_list_of(into_param)}
    made = []
    now = time_now()
    for name in name_list:
        if not name or name in have:
            continue
        found, said_from = None, None
        if from_param and from_param != into_param:
            found = resolver.choice_by(from_param).get(name)
            said_from = {'kind': 'choice', 'param': from_param, 'time': now} if found else None
        if not found:
            external = None
            database = {}
            if database_id:
                database = DatabaseStore(plan.project).folder.find(database_id) or {}
                try:
                    external = DatabaseObject(plan.project, database_id).reading_active() if database else None
                except Exception:
                    external = None
            else:
                external = resolver.external(from_param or into_param)
                database = _database_of_param(resolver, from_param or into_param)
            found = SchemaIndex(external['schema']).choice_by_name.get(name) if external else None
            read_from = ((external or {}).get('choiceFrom') or {}).get(name) or {}
            said_from = {'kind': 'reading', 'database': database.get('id'), 'databaseName': database.get('name') or database.get('id'), 'item': read_from.get('item'),
                         'versionId': read_from.get('versionId'), 'timeRead': read_from.get('timeRead'), 'time': now} if found else None
        if found:
            plan.data.setdefault('choiceList', []).append({**{key: copy.deepcopy(value) for key, value in found.items() if key not in ('param', 'from', 'localFrom')}, 'param': into_param, 'from': said_from})
            have.add(name)
            made.append(name)
    if made:
        resolver.tables_set(plan.table_list, plan.data.get('choiceList'))
    return made


def _table_put(plan: 'CheckPlan', resolver: PlanResolver, table: dict, logical: str = '', name: str = '') -> dict:
    """a table taken into the plan: named as said, refused when the parameter holds a table of its name
    (a lookup finds a table by it), with the option sets its columns use"""
    definition = version_latest(table)['definition']
    if logical:
        definition['logical'] = logical
    if name:
        definition['name'] = name
    if not definition.get('logical'):
        raise invalid('a table has a logical name')
    if resolver.tables.find(table['param'], definition['logical']):
        raise conflict(f'the plan has a table {definition["logical"]} in {table["param"]} already: choose it, or give the new one another logical name')
    plan.data.setdefault('tableList', []).append(table)
    resolver.tables_set(plan.table_list, plan.data.get('choiceList'))
    return table


def _side_take(plan: 'CheckPlan', resolver: PlanResolver, ref: dict, side: str, action: dict) -> dict:
    """What a side of an action written names, as a table of the plan: { table, version }. A side naming
    what is taken (side_check) takes it into the plan, once:

        { param, table }        the table of that logical name the plan has in the parameter (none is
                                copied: an action after the first reads the same), else copied from the
                                database the parameter is bound to, as read
        { param, copyOf }       a copy of the table the other side reads, assumed to be in the parameter
                                (a table the migration will make in it)
        { param, from }         copied from another database as read (of a parameter, or named), and
                                assumed to be in the parameter
        { param, definition }   written whole

    with the option sets its columns use. A side naming a table of the plan without a version reads the
    latest"""
    if not side_is_taken(ref):
        table = resolver.tables.get(str(ref.get('table') or ''))
        if table and ref.get('version') in (None, ''):
            return {'table': table['id'], 'version': version_latest(table)['number']}
        return {'table': str(ref.get('table') or ''), 'version': ref.get('version') or 1}
    param_id = ref['param']
    param = resolver.param_by_id.get(param_id)
    if not param or param.get('type') != 'database':
        raise invalid(f'the {side} table is assumed to be in a database parameter of the plan, not {param_id}')
    if ref.get('table') and not (ref.get('definition') is not None or ref.get('copyOf') or ref.get('from')):
        found = resolver.tables.find(param_id, ref['table'])
        if found:
            return {'table': found['id'], 'version': version_latest(found)['number']}
        read, read_from = _read_table(resolver, param_id=param_id, logical=ref['table'])
        table = _table_put(plan, resolver, table_new(param_id, read, read_from), ref.get('logical') or '', ref.get('name') or '')
        _choice_take(plan, resolver, param_id, choice_used_of(read))
    elif ref.get('definition') is not None:
        table = _table_put(plan, resolver, table_new(param_id, ref['definition'], {'kind': 'new'}), ref.get('logical') or '', ref.get('name') or '')
        _choice_take(plan, resolver, param_id, choice_used_of(ref['definition']))
    elif ref.get('copyOf'):
        other = action.get(ref['copyOf']) or {}
        other_table = resolver.tables.get(str(other.get('table') or ''))
        other_version = version_get(other_table, other.get('version')) if other_table else None
        if not other_version:
            raise invalid(f'the {side} table is a copy of the {ref["copyOf"]} table, which the action does not read yet')
        table = _table_put(plan, resolver, table_new(param_id, other_version['definition'], {'kind': 'table', 'table': other_table['id'], 'tableName': table_label(other_table, other_version),
                                                                                            'version': other_version['number']}),
                           ref.get('logical') or '', ref.get('name') or '')
        _choice_take(plan, resolver, param_id, choice_used_of(other_version['definition']), from_param=other_table['param'])
    else:
        said = ref['from']
        read, read_from = _read_table(resolver, param_id=said.get('param') or '', database_id=said.get('database') or '', logical=said['table'])
        table = _table_put(plan, resolver, table_new(param_id, read, read_from), ref.get('logical') or '', ref.get('name') or '')
        _choice_take(plan, resolver, param_id, choice_used_of(read), from_param=said.get('param') or '', database_id=said.get('database') or '')
    return {'table': table['id'], 'version': 1}


def _referred_take(plan: 'CheckPlan', resolver: PlanResolver, action: dict) -> None:
    """the tables the lookups of an action compared by their records refer to, copied into the plan from
    the databases as read when it has them not (a lookup finds its table by name among the plan's)"""
    for rule in (action.get('column') or {}).get('columnList') or []:
        lookup = rule.get('lookup') or {}
        if lookup.get('by') != 'record':
            continue
        for side in SIDE_LIST:
            ref = action.get(side) or {}
            table = resolver.tables.get(str(ref.get('table') or ''))
            version = version_get(table, ref.get('version')) if table else None
            column = next((one for one in (version or {}).get('definition', {}).get('columnList') or [] if one['logical'] == rule.get(side)), None) if version else None
            named = ((lookup.get('table') or {}).get(side)) or ((column or {}).get('targetList') or [''])[0]
            if not table or not named or resolver.tables.find(table['param'], named):
                continue
            try:
                read, read_from = _read_table(resolver, param_id=table['param'], logical=named)
            except Exception:
                continue
            _table_put(plan, resolver, table_new(table['param'], read, read_from, note='a lookup refers to it'))
            _choice_take(plan, resolver, table['param'], choice_used_of(read))


def _side_definition(resolver: PlanResolver, ref: dict) -> Optional[dict]:
    table = resolver.tables.get(str((ref or {}).get('table') or ''))
    version = version_get(table, (ref or {}).get('version')) if table else None
    return version['definition'] if version else None


def document_upgrade(project, data: dict) -> dict:
    """A document of the format before the plan held its tables (dmt.check-plan/2: an action naming a
    table of a parameter's definitions by { param, table }; some of them localized into it) as one
    holding them: every table an action named taken into the plan as it read it then (the copy
    localized into it, else the active reading of the database its parameter is bound to, else what its
    actions expected of it), each saying where from, the actions naming them and their first version;
    the option sets localized, and those the columns of the tables use, copied too"""
    out = copy.deepcopy(data)
    local = out.pop('local', None) or {}
    resolver = PlanResolver(project, out.get('paramList') or [], table_list=out.get('tableList'), choice_list=out.get('choiceList'))
    table_list = list(out.get('tableList') or [])
    choice_list = list(out.get('choiceList') or [])
    by_key: Dict[Tuple[str, str], str] = {}

    def take(param: str, logical: str, expect: dict) -> str:
        if (param, logical) in by_key:
            return by_key[(param, logical)]
        local_one = next((one for one in (local.get(param) or {}).get('tableList') or [] if one.get('logical') == logical), None)
        table = None
        if local_one:
            said = local_one.get('localFrom') or {}
            table = table_new(param, local_one, {'kind': 'reading', 'database': said.get('database'), 'databaseName': said.get('databaseName'), 'param': param, 'table': logical,
                                                 'item': said.get('item'), 'versionId': said.get('versionId'), 'timeRead': said.get('timeRead'), 'time': said.get('time') or time_now()})
        else:
            try:
                read, read_from = _read_table(resolver, param_id=param, logical=logical)
                table = table_new(param, read, read_from)
            except Exception:
                column_list = [{'logical': name, **{key: value for key, value in (said or {}).items() if key in ('name', 'type', 'choice', 'targetList')}} for name, said in (expect.get('column') or {}).items()]
                table = table_new(param, {'logical': logical, 'name': (expect.get('table') or {}).get('name') or '', 'columnList': column_list}, {'kind': 'new'},
                                  note='made from what its actions expected of it: nothing of it was found')
        table_list.append(table)
        by_key[(param, logical)] = table['id']
        return table['id']
    for action in out.get('actionList') or []:
        for side in SIDE_LIST:
            ref = action.get(side) or {}
            if 'param' in ref:
                action[side] = {'table': take(str(ref.get('param') or ''), str(ref.get('table') or ''), ((action.get('expect') or {}).get(side) or {})), 'version': 1}
    for param, said in local.items():
        for one in (said or {}).get('choiceList') or []:
            if not any(each.get('param') == param and each.get('name') == one.get('name') for each in choice_list):
                local_from = one.get('localFrom') or {}
                choice_list.append({**{key: value for key, value in one.items() if key != 'localFrom'}, 'param': param, 'from': {'kind': 'reading', **local_from}})
    out['tableList'], out['choiceList'], out['format'] = table_list, choice_list, PLAN_FORMAT
    plan = _PlanMade(project, '', 'real', document_of(out))
    resolver.tables_set(plan.table_list, plan.data.get('choiceList'))
    for table in table_list:
        _choice_take(plan, resolver, table['param'], choice_used_of(version_latest(table)['definition']))
    return plan.data


def plan_list(project) -> List[dict]:
    out = []
    for record in project.workspace.records(KIND_PLAN):
        try:
            out.append(CheckPlan(project, record['key']).describe())
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error)})
    return out


def plan_get(project, pid: str, version: str = '') -> dict:
    return CheckPlan(project, pid, version).describe(is_detailed=True)


def plan_document_of(project, pid: str) -> dict:
    """the plan as a person works on it now (its changes not saved included): for another module reading
    what it names (dmt/scope)"""
    try:
        return CheckPlan(project, pid).data
    except Exception:
        return {}


# ----- versions

def plan_save(project, pid: str, is_new_version: bool = False, note: str = '') -> dict:
    plan = CheckPlan(project, pid)
    plan.save(is_new_version, note)
    return plan_get(project, pid)


def plan_discard(project, pid: str) -> dict:
    CheckPlan(project, pid).discard()
    return plan_get(project, pid)


def plan_version_list(project, pid: str) -> dict:
    plan = CheckPlan(project, pid)
    return {'versionList': list(reversed(plan.version_list())), 'version': plan.version_info()}


def plan_version_checkout(project, pid: str, version: str, is_discarded: bool = False) -> dict:
    CheckPlan(project, pid).checkout(version, is_discarded)
    return plan_get(project, pid)


# ----- parameters

def _param_check(project, param: dict, taken: List[str], plan_id: str = '') -> dict:
    """a parameter as it may be written: a name, a type, and what it is bound to (an instance of the
    type that is there, or none)"""
    kind = param.get('type')
    if kind not in PARAM_TYPE_LIST:
        raise invalid(f'a parameter of a check plan is one of {PARAM_TYPE_LIST}')
    out: Dict[str, Any] = {'type': kind}
    if kind == 'database':
        database = DatabaseStore(project).get(str(param['database'])) if param.get('database') else None
        out['database'] = database['id'] if database else None
        if database and param.get('pool'):
            pool = PoolStore(project).get(str(param['pool']))
            if pool['database'] != database['id']:
                raise invalid(f'the pool {pool["name"]} is of another database than {database.get("name") or database["id"]}')
            out['pool'] = pool['id']
        elif database:
            connection = str(param.get('connection') or database.get('connection') or '')
            if connection:
                found = ConnectionStore(project).get(connection)
                if database['id'] not in (found.get('databaseList') or []):
                    raise invalid(f'the connection {found["name"]} does not reach the database {database.get("name") or database["id"]}')
                out['connection'] = connection
        # how many times each of its connections works at once: its workers (none said: once, or as its pool says)
        per = param.get('workerPerConnection')
        if per not in (None, ''):
            if not isinstance(per, int) or isinstance(per, bool) or not 1 <= per <= WORKER_PER_CONNECTION_MAX:
                raise invalid(f'workerPerConnection is a whole number from 1 to {WORKER_PER_CONNECTION_MAX}')
            out['workerPerConnection'] = per
        # the scopes saying which of its tables and option sets are of concern: a scope is a set of names,
        # held against the definitions of the parameter whoever holds it (a database, the plan itself)
        for scope_type, key in SCOPE_KEY_BY_TYPE.items():
            ref = scope_ref_check(param.get(key), scope_type)
            if ref and ref.get('scope'):
                holder = ref.get('holder') or (database or {}).get('id') or plan_id
                if not holder:
                    raise invalid(f'the {key} of a parameter names the holder of its scope')
                scope = ScopeStore(project, holder).get(ref['scope'], scope_type)
                # the groups of it named (doc/dmt_core_scope.md#groups): kept by their ids; none: the whole scope
                group_list = group_id_list_resolve(scope, ref.get('groupList'))
                ref = {'holder': holder, 'scope': ref['scope'], **({'groupList': group_list} if group_list else {})}
            if ref:
                out[key] = ref
        word = 'source' if 'source' not in taken else 'target' if 'target' not in taken else 'database'
    else:
        if param.get('schema'):
            record = project.workspace.record(str(param['schema']))
            if not record or record.get('kind') != KIND_SCHEMA:
                raise not_found(f'no migration schema {param.get("schema")}')
            out['schema'] = record['key']
        else:
            out['schema'] = None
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
    """A check plan made at once, its first version: empty, with the parameters given, or from a
    migration schema (its two databases and itself as parameters, an action for every table map that
    can be checked, its rules taken from the map). It lies in the data folder of what its parameters
    name (all of one example instance, or all your data: doc/dmt_core.md#example-data-is-isolated);
    with none, your data"""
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
    data = document_of({'name': name, 'description': description or '', 'paramList': checked, 'timeCreated': time_now()})
    if found_schema:
        table_list = [source for source, one in sorted(found_schema.table_map_list()) if not one.get('isSkipped') and one.get('target') and (one.get('match') or 'guid') != 'pair']
        plan = _PlanMade(project, pid, partition, data)
        if table_list:
            _action_add(plan, {'from': 'table-map', 'param': 'schema', 'tableList': table_list})
        data = plan.data
    workspace.put(KIND_PLAN, pid, document_of(data), partition=partition, lang='json', name=name, path_list=[plan_path(pid)], note='made')
    return plan_get(project, pid)


class _PlanMade(CheckPlan):
    """a plan being made, not written yet: what is added to it goes into its first version"""

    def __init__(self, project, pid: str, partition: str, data: dict):
        self.project, self.workspace, self.id, self.partition = project, project.workspace, pid, partition
        self.head, self.version_view, self.is_dirty = None, '', False
        self.data = data

    def write(self, note: str = 'changed') -> None:
        pass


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
        by_id = {one['id']: one for one in plan.data['actionList']}
        order = [aid for aid in patch['actionIdList'] if aid in by_id]
        plan.data['actionList'] = [by_id[aid] for aid in order] + [one for one in plan.data['actionList'] if one['id'] not in set(order)]
    plan.write()
    return plan_get(project, pid)


def plan_remove(project, pid: str) -> List[str]:
    CheckPlan(project, pid)
    return project.workspace.remove_prefix(pid + '.') + [project.workspace.remove(pid) or pid]


def plan_param_set(project, pid: str, param: dict) -> dict:
    """a parameter added, or the one of its id bound anew (its type is kept: another instance of the
    same type, or none)"""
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
    used = [action.get('name') or aid for aid, action in plan.action_list() if param_id in ((action.get('identify') or {}).get('param'), (action.get('column') or {}).get('param'))]
    used += [f'option set map {key}' for key, one in plan.choice_map_list() if param_id in ((one.get('source') or {}).get('param'), (one.get('target') or {}).get('param'))]
    used += [f'the table {table_label(one)}' for one in plan.resolver().tables.of_param(param_id)]
    if used:
        raise conflict(f'the parameter {param_id} is used by {", ".join(used[:6])}{" and more" if len(used) > 6 else ""}: change or remove them first (a table is moved to another parameter on its page)')
    plan.data['paramList'] = [one for one in plan.param_list if one['id'] != param_id]
    plan.data['choiceList'] = [one for one in plan.data.get('choiceList') or [] if one.get('param') != param_id]
    plan.write(f'parameter {param_id} removed')
    return plan_get(project, pid)


# ----- actions

def _database_param_of(plan: CheckPlan, database: str, prefer: str) -> Optional[str]:
    found = [one['id'] for one in plan.param_list if one.get('type') == 'database' and one.get('database') == database]
    return prefer if prefer in found else (found[0] if found else None)


def sides_take(plan: CheckPlan, resolver: PlanResolver, action: dict) -> dict:
    """an action whose sides name tables of the plan: what a side names to take is taken into it first,
    the source before the target (a target may be a copy of the source)"""
    out = dict(action)
    for side in SIDE_LIST:
        out[side] = _side_take(plan, resolver, out.get(side) or {}, side, out)
    return out


def action_write(plan: CheckPlan, aid: str, action: dict, resolver: Optional[PlanResolver] = None, is_accepted: bool = False) -> dict:
    """an action put into the plan (replacing the one of its id, else last): its sides tables of the plan
    (what it names to take taken into it), the tables its lookups by record refer to copied in, and what
    it expects of what it reads written by the plan: what it named before keeps what was expected of it,
    whatever table or version it reads now"""
    resolver = resolver or plan.resolver()
    before = plan.action_find(aid)
    action = sides_take(plan, resolver, action)
    _referred_take(plan, resolver, action)
    table_by = {side: _side_definition(resolver, action.get(side)) for side in SIDE_LIST}
    rule_list = None
    if (action.get('column') or {}).get('from') == 'table-map':
        found = resolver.table_map(action['column'], 'action') if table_by['source'] and table_by['target'] else None
        if found:
            schema, table_map = found
            by_target = {one.get('target'): one for _, one in schema.table_map_list() if one.get('target') and not one.get('isSkipped')}
            rule_list = rule_list_of_table_map(table_map, table_by['source'], table_by['target'], by_target, str(action['column'].get('param')))[0]
    written = {'id': aid, **{key: value for key, value in action.items() if key not in ('id', 'expect', 'tableBySide')}}
    written['expect'] = expect_update((before or action).get('expect'), written, table_by, rule_list, is_accepted)
    if before:
        plan.data['actionList'] = [written if one['id'] == aid else one for one in plan.data['actionList']]
    else:
        plan.data['actionList'] = [*plan.data['actionList'], written]
    return written


def plan_action_add(project, pid: str, add: dict) -> dict:
    """Actions added, one of three ways:

        { from: table-map, param, tableList }      one per table map of a migration schema parameter: its
                                                   rules and how rows are found are taken from the map
        { source, target, kind?, isColumnMatched?, columnExcludeList? }
        { pairList: [{ source, target }], kind?, isColumnMatched?, columnExcludeList? }
                                                   one for a pair of tables (or one per pair), each side a
                                                   table of the plan or what is taken into it (side_check:
                                                   { param, table } of its database as read, { param,
                                                   copyOf: source }, ...): its rules written in it. With
                                                   isColumnMatched (the default) the columns of the two
                                                   tables are matched and each pair compared the way its
                                                   types call for (rule_list_propose), but the columns left
                                                   out (columnExcludeList; not said: the config
                                                   check.columnMatchExcludeList). Without it no column is
                                                   compared yet: every rule is a person's
        { action }                                 one, written whole

    Every table an action reads is the plan's: one named to take is copied into it once"""
    plan = CheckPlan(project, pid)
    made = _action_add(plan, add)
    plan.write('actions added')
    return {**plan_get(project, pid), 'addedList': made}


def _action_add(plan: CheckPlan, add: dict) -> List[str]:
    project = plan.project
    made: List[Tuple[str, dict]] = []
    resolver = plan.resolver()
    if add.get('from') == 'table-map':
        param_id = str(add.get('param') or '')
        param = next((one for one in plan.param_list if one['id'] == param_id and one['type'] == 'mig-schema'), None)
        if not param or not param.get('schema'):
            raise invalid(f'the plan has no migration schema parameter {param_id} bound to a schema')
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
            made.append((id_new(), sides_take(plan, resolver, {'kind': 'row-compare', 'name': '', 'source': {'param': side['source'], 'table': table},
                                                               'target': {'param': side['target'], 'table': table_map['target']}, 'identify': dict(ref), 'column': dict(ref)})))
    elif add.get('action'):
        made.append((id_new(), sides_take(plan, resolver, action_check(add['action']))))
    else:
        pair_list = add.get('pairList') if add.get('pairList') is not None else [{'source': add.get('source'), 'target': add.get('target')}]
        if not isinstance(pair_list, list) or not pair_list:
            raise invalid('actions of pairs of tables name their pairs: pairList: [{ source, target }], each side a table of the plan { table } or one to take { param, table }')
        is_matched = add.get('isColumnMatched', True) is not False
        exclude_list = column_exclude_list(project, add.get('columnExcludeList')) if is_matched else []
        for pair in pair_list:
            action = sides_take(plan, resolver, action_check({'kind': add.get('kind') or 'row-compare', 'source': (pair or {}).get('source'), 'target': (pair or {}).get('target')}))
            if action['kind'] == 'row-compare':
                source, target = _side_definition(resolver, action['source']), _side_definition(resolver, action['target'])
                if not source or not target:
                    raise invalid('an action of a pair of tables reads two tables of the plan')
                action['column'] = {'from': 'inline', 'columnList': rule_list_propose(source, target, exclude_list) if is_matched else []}
            made.append((id_new(), action))
    for aid, action in made:
        action_write(plan, aid, action, resolver)
    return [aid for aid, _ in made]


def plan_action_get(project, pid: str, aid: str) -> dict:
    """one action as its form reads it: as written, as resolved, its problems, what it expects and the
    two tables it reads (the versions it reads) with the option sets their columns use"""
    plan = CheckPlan(project, pid)
    found = plan.action_find(aid)
    if found is None:
        raise not_found(f'the plan has no action {aid}')
    action = action_written_of(found)
    resolver = plan.resolver()
    resolver.param_describe_list()
    before, abnormal_before = len(resolver.problem_list), len(resolver.abnormal_list)
    spec = resolver.action_resolve(aid, action)
    out = {'id': aid, 'plan': pid, 'action': action, 'tableBySide': table_by_side_of(resolver, action), 'resolved': _spec_summary(spec) if spec else None, 'isRunnable': bool(spec),
           'isLeftOut': bool(resolver.left_out_why), 'leftOutWhy': resolver.left_out_why, 'problemList': resolver.problem_list[before:],
           'dependList': abnormality_group_list(resolver.abnormal_list[abnormal_before:]), 'table': {}, 'choice': {}}
    for side in ('source', 'target'):
        table = _side_definition(resolver, action.get(side))
        out['table'][side] = table
        param_id = str((resolver.tables.get(str((action.get(side) or {}).get('table') or '')) or {}).get('param') or '')
        used = set(choice_used_of(table))
        out['choice'][side] = [choice for name, choice in resolver.choice_by(param_id).items() if name in used]
    return out


def plan_action_set(project, pid: str, aid: str, action: dict) -> dict:
    plan = CheckPlan(project, pid)
    if plan.action_find(aid) is None:
        raise not_found(f'the plan has no action {aid}')
    action_write(plan, aid, action_check(action))
    plan.write(f'action {aid}')
    return plan_action_get(project, pid, aid)


def _action_inline(plan: CheckPlan, resolver: PlanResolver, aid: str) -> None:
    """what an action takes from a table map written into it: its rules and how rows are found, as the
    map means them now"""
    found_action = plan.action_find(aid)
    action = action_written_of(found_action)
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
                raise invalid(f'the action {action.get("name") or aid} cannot be resolved as it is: see its problems')
            next_action[key] = {'from': 'inline', 'columnList': rule_list}
    action_write(plan, aid, action_check(next_action), resolver)


def plan_action_inline(project, pid: str, aid: str) -> dict:
    plan = CheckPlan(project, pid)
    if plan.action_find(aid) is None:
        raise not_found(f'the plan has no action {aid}')
    _action_inline(plan, plan.resolver(), aid)
    plan.write('rules written into the action')
    return plan_action_get(project, pid, aid)


def plan_action_remove(project, pid: str, aid: str) -> dict:
    plan = CheckPlan(project, pid)
    if plan.action_find(aid) is None:
        raise not_found(f'the plan has no action {aid}')
    plan.data['actionList'] = [one for one in plan.data['actionList'] if one['id'] != aid]
    plan.write('action removed')
    return plan_get(project, pid)


# ----- what a form chooses from, and the tables of the plan

def plan_table_list(project, pid: str, param: str = '') -> dict:
    """Without param, **the tables of the plan** as its page lists them (table_describe_list). With a
    database parameter, what a form offers of it: its tables and option sets of concern, the plan's own
    there over its database as read; each table says whether it is the plan's (tableId, version),
    whether it is in the database as read (isRead), and whether an action reads it already (as its
    source, or as its target)"""
    plan = CheckPlan(project, pid)
    if not param:
        resolved = plan.resolve()
        return {'tableList': table_describe_list(plan, resolved['resolver'], resolved['actionList'], resolved['tableState'])}
    resolver = plan.resolver()
    reading = resolver.reading(param)
    if not reading:
        raise invalid(f'the plan has no database parameter {param}, or nothing is known of its tables: scan the tables of its database, or make a table in the plan')
    used: Dict[str, set] = {'source': set(), 'target': set()}
    for _, action in plan.action_list():
        for side in SIDE_LIST:
            table = resolver.tables.get(str((action.get(side) or {}).get('table') or ''))
            if table and table['param'] == param:
                used[side].add(table['id'])
    external = resolver.external(param)
    read_set = {one['logical'] for one in ((external or {}).get('schema') or {}).get('tableList') or []}
    out_list = []
    for table in reading['schema']['tableList']:
        said_from = reading['tableFrom'].get(table['logical']) or {}
        table_id = said_from.get('tableId') or ''
        out_list.append({'logical': table['logical'], 'name': table.get('name') or table['logical'], 'isCustom': bool(table.get('isCustom')), 'isIntersect': bool(table.get('isIntersect')),
                         'columnCount': len(table.get('columnList') or []), 'timeRead': said_from.get('timeRead'), 'tableId': table_id or None, 'version': said_from.get('version'),
                         'isPlan': bool(table_id), 'isRead': table['logical'] in read_set, 'isSource': table_id in used['source'], 'isTarget': table_id in used['target']})
    return {'time': reading['meta'].get('time'), 'concern': reading.get('concern'), 'tableList': out_list,
            'choiceList': [{'name': choice['name'], 'displayName': choice.get('displayName') or '', 'isGlobal': bool(choice.get('isGlobal')), 'optionCount': len(choice.get('optionList') or []),
                            'isPlan': bool((reading['choiceFrom'].get(choice['name']) or {}).get('isPlan'))}
                           for choice in reading['schema']['choiceList']]}


def plan_table_get(project, pid: str, table: str, param: str = '', version: Any = None) -> dict:
    """A table of the plan (table: its id): what it is, its versions, the definition of one (version; not
    said: the latest), the actions reading it, what it is against its database as read. With param and
    the logical name of a table: that table among the definitions of the parameter (the plan's first,
    then its database as read), of concern or not: the table a lookup refers to"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    found = resolver.tables.get(table)
    if not found:
        if not param:
            raise not_found(f'the plan has no table {table}')
        reading = resolver.reading(param)
        index = resolver.index(param)
        definition = index.table(table) if index else None
        if not definition:
            raise not_found(f'nothing defined of the parameter {param} is a table {table}')
        own = resolver.tables.find(param, table)
        return {'param': param, 'table': definition, 'isOfConcern': bool(reading and reading['index'].table(table)), 'tableId': (own or {}).get('id'), 'isPlan': bool(own)}
    chosen = version_get(found, version)
    if not chosen:
        raise not_found(f'the table {table_label(found)} has no version {version}')
    resolved = plan.resolve()
    described = next(one for one in table_describe_list(plan, resolved['resolver'], resolved['actionList'], resolved['tableState']) if one['id'] == found['id'])
    external = resolved['resolver'].external(found['param'])
    read = SchemaIndex(external['schema']).table(chosen['definition'].get('logical') or '') if external else None
    difference = table_difference(chosen['definition'], read) if external is not None else {'state': 'unknown'}
    difference['text'] = difference_text(difference) if external is not None else ''
    choice_by = resolved['resolver'].choice_by(found['param'])
    return {**described, 'versionNumber': chosen['number'], 'isLatest': chosen['number'] == len(found['versionList']), 'definition': chosen['definition'],
            'difference': difference, 'readTime': ((external or {}).get('meta') or {}).get('time'),
            'choiceList': [choice_by[name] for name in choice_used_of(chosen['definition']) if name in choice_by], 'choiceMissingList': [name for name in choice_used_of(chosen['definition']) if name not in choice_by],
            'paramOptionList': [{'id': one['id'], 'name': one.get('name') or one['id']} for one in resolved['paramList'] if one.get('type') == 'database']}


def plan_table_add(project, pid: str, param: str, from_said: Optional[dict] = None, logical: str = '', name: str = '', note: str = '') -> dict:
    """A table taken into the plan, assumed to be in a database parameter (param), copied once from
    wherever it was and following none of it:

        from: { param | database, table }   a table of a database as read (of the database of a
                                             parameter, or of one named)
        from: { table, version? }           another table of the plan (a version of it; the latest)
        from: { definition }                written whole (a table of a file)
        from: none                           a table written new: its logical name (logical), no column

    logical, name: the names of the new table (a copy: those of its original). Refused when the
    parameter holds a table of that logical name (a lookup finds a table by it)"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    if (resolver.param_by_id.get(param) or {}).get('type') != 'database':
        raise invalid(f'a table of the plan is assumed to be in a database parameter of the plan, not {param or "nothing"}')
    said = from_said or {}
    if said.get('definition') is not None:
        table = _table_put(plan, resolver, table_new(param, definition_check(said['definition']), {'kind': 'file', **({'file': str(said['file'])} if said.get('file') else {})}, note), logical, name)
    elif said.get('table') and resolver.tables.get(str(said['table'])):
        other = resolver.tables.get(str(said['table']))
        other_version = version_get(other, said.get('version'))
        if not other_version:
            raise not_found(f'the table {table_label(other)} has no version {said.get("version")}')
        table = _table_put(plan, resolver, table_new(param, other_version['definition'], {'kind': 'table', 'table': other['id'], 'tableName': table_label(other, other_version),
                                                                                          'version': other_version['number']}, note), logical, name)
        _choice_take(plan, resolver, param, choice_used_of(other_version['definition']), from_param=other['param'])
    elif said.get('table'):
        read, read_from = _read_table(resolver, param_id=str(said.get('param') or ('' if said.get('database') else param)), database_id=str(said.get('database') or ''), logical=str(said['table']))
        table = _table_put(plan, resolver, table_new(param, read, read_from, note), logical, name)
        _choice_take(plan, resolver, param, choice_used_of(read), from_param=str(said.get('param') or ''), database_id=str(said.get('database') or ''))
    else:
        if not logical:
            raise invalid('a table written new is given its logical name')
        table = _table_put(plan, resolver, table_new(param, definition_check({'logical': logical, 'name': name, 'columnList': []}), {'kind': 'new'}, note))
    plan.write(f'table {table_label(table)} taken into the plan')
    return {**plan_table_get(project, pid, table['id']), 'plan': plan_get(project, pid)}


def _table_of_plan(plan: CheckPlan, table_id: str) -> dict:
    """a table of the plan as its document holds it (changed in place)"""
    found = next((one for one in plan.data.get('tableList') or [] if one.get('id') == table_id), None)
    if not found:
        raise not_found(f'the plan has no table {table_id}')
    return found


TABLE_PATCH_KEY_LIST = ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')


def plan_table_set(project, pid: str, table: str, patch: dict) -> dict:
    """A table of the plan changed: where it is assumed to be (param: another database parameter, its
    actions reading it there), its note, and what its latest version says of itself (its logical name,
    display name, entity set, id and name columns; the versions before are kept as they were). An action
    reading a version renamed says so (table-changed) until it is accepted"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    found = _table_of_plan(plan, table)
    patch = patch or {}
    if patch.get('param') is not None and patch['param'] != found['param']:
        if (resolver.param_by_id.get(str(patch['param'])) or {}).get('type') != 'database':
            raise invalid(f'a table of the plan is assumed to be in a database parameter of the plan, not {patch["param"]}')
        logical = version_latest(found)['definition'].get('logical')
        if resolver.tables.find(str(patch['param']), logical):
            raise conflict(f'the plan has a table {logical} in {patch["param"]} already')
        found['param'] = str(patch['param'])
        _choice_take(plan, resolver, found['param'], choice_used_of(version_latest(found)['definition']), from_param=resolver.tables.get(table)['param'])
    if patch.get('note') is not None:
        found['note'] = str(patch['note'])
    definition = version_latest(found)['definition']
    for key in TABLE_PATCH_KEY_LIST:
        if patch.get(key) is not None:
            value = str(patch[key]).strip()
            if key == 'logical':
                definition_check({**definition, 'logical': value, 'columnList': []})
                other = resolver.tables.find(found['param'], value)
                if other and other['id'] != table:
                    raise conflict(f'the plan has a table {value} in {found["param"]} already')
            if value:
                definition[key] = value
            else:
                definition.pop(key, None)
    plan.write(f'table {table_label(found)} changed')
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_column_set(project, pid: str, table: str, data: dict, column: str = '') -> dict:
    """A column of the latest version of a table of the plan written (column: its logical name before;
    none: a new column, last). The versions before are kept as they were; an action reading the latest
    holds what it expects of the column against it"""
    plan = CheckPlan(project, pid)
    found = _table_of_plan(plan, table)
    definition = version_latest(found)['definition']
    written = column_check(data)
    column_list = list(definition.get('columnList') or [])
    if any(one['logical'] == written['logical'] and one['logical'] != column for one in column_list):
        raise conflict(f'the table {definition.get("logical")} has a column {written["logical"]} already')
    if column:
        if not any(one['logical'] == column for one in column_list):
            raise not_found(f'the table {definition.get("logical")} has no column {column}')
        definition['columnList'] = [written if one['logical'] == column else one for one in column_list]
    else:
        definition['columnList'] = [*column_list, written]
    if written.get('choice'):
        _choice_take(plan, plan.resolver(), found['param'], [written['choice']])
    plan.write(f'column {written["logical"]} of {definition.get("logical")}')
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_column_remove(project, pid: str, table: str, column: str) -> dict:
    """a column taken out of the latest version of a table of the plan; an action naming it says so
    (column-missing) until it is pointed elsewhere or its rules dropped"""
    plan = CheckPlan(project, pid)
    found = _table_of_plan(plan, table)
    definition = version_latest(found)['definition']
    if not any(one['logical'] == column for one in definition.get('columnList') or []):
        raise not_found(f'the table {definition.get("logical")} has no column {column}')
    definition['columnList'] = [one for one in definition.get('columnList') or [] if one['logical'] != column]
    plan.write(f'column {column} of {definition.get("logical")} removed')
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_version_add(project, pid: str, table: str, note: str = '', is_read: bool = False, is_moved: bool = False) -> dict:
    """A new version of a table of the plan, the latest from then on, the one before kept as it was:
    the latest copied (to change it while the actions read the one before), or (is_read) copied again
    from its database as read, once more following none of it. With is_moved, every action reading the
    table reads the new version: what it expects is held against it"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    found = _table_of_plan(plan, table)
    definition = None
    said_note = note
    if is_read:
        latest = version_latest(found)['definition']
        definition, read_from = _read_table(resolver, param_id=found['param'], logical=str(latest.get('logical') or ''))
        said_note = note or 'copied again from its database as read'
        found['from'] = read_from
        _choice_take(plan, resolver, found['param'], choice_used_of(definition))
    made = version_add(found, definition, said_note or 'a new version')
    if is_moved:
        resolver.tables_set(plan.table_list, plan.data.get('choiceList'))
        _actions_move(plan, resolver, table, table, made['number'])
    plan.write(f'version {made["number"]} of {table_label(found)}')
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def _actions_move(plan: CheckPlan, resolver: PlanResolver, table: str, to: str, version: int, side: str = '', action_list: Optional[List[str]] = None) -> List[str]:
    changed = []
    for one, sides in _actions_on(plan, table, side):
        if action_list is not None and one['id'] not in action_list:
            continue
        next_action = one
        for each in sides:
            next_action = action_table_rename(next_action, each, to, version)
        if next_action != one:
            action_write(plan, one['id'], next_action, resolver)
            changed.append(one['id'])
    return changed


def plan_table_use(project, pid: str, table: str, version: Any, action_list: Optional[List[str]] = None, side: str = '') -> dict:
    """the actions reading a table of the plan (those listed; none listed: all, on the side said or on
    either) moved to one of its versions: what each expects is held against it, and what differs is said"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    found = resolver.tables.must(table)
    chosen = version_get(found, version)
    if not chosen:
        raise not_found(f'the table {table_label(found)} has no version {version}')
    changed = _actions_move(plan, resolver, table, table, chosen['number'], side, action_list)
    plan.write(f'actions of {table_label(found)} on version {chosen["number"]}')
    return {**plan_get(project, pid), 'changedList': changed}


def plan_table_remove(project, pid: str, table: str) -> dict:
    """a table taken out of the plan: refused while an action reads it"""
    plan = CheckPlan(project, pid)
    found = _table_of_plan(plan, table)
    used = [one.get('name') or one['id'] for one, _ in _actions_on(plan, table)]
    if used:
        raise conflict(f'the table {table_label(found)} is read by {", ".join(used[:6])}{" and more" if len(used) > 6 else ""}: point them at another table first')
    plan.data['tableList'] = [one for one in plan.data.get('tableList') or [] if one.get('id') != table]
    plan.write(f'table {table_label(found)} removed')
    return plan_get(project, pid)


def plan_choice_copy(project, pid: str, param: str, choice_list: List[str]) -> dict:
    """option sets copied into the plan from the database a parameter is bound to, as read (those a rule
    needs the labels of): assumed to be in that parameter"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    if (resolver.param_by_id.get(param) or {}).get('type') != 'database':
        raise invalid(f'the plan has no database parameter {param}')
    made = _choice_take(plan, resolver, param, list(choice_list or []))
    missing = [name for name in choice_list or [] if name not in made and name not in resolver.choice_by(param)]
    plan.write(f'option sets of {param} copied')
    return {**plan_get(project, pid), 'copiedList': made, 'notFoundList': missing}


def plan_table_map_list(project, pid: str, param: str) -> dict:
    """the table maps of a migration schema parameter, each with whether it can be checked"""
    plan = CheckPlan(project, pid)
    schema = plan.resolver().schema(param)
    if not schema:
        raise invalid(f'the plan has no migration schema parameter {param} bound to a schema that is there')
    used = {(action.get('column') or {}).get('table') for _, action in plan.action_list() if (action.get('column') or {}).get('param') == param}
    out = []
    for source, one in sorted(schema.table_map_list()):
        reason = 'not migrated' if one.get('isSkipped') else 'no target table yet' if not one.get('target') else 'an N:N relationship: not checked yet' if (one.get('match') or 'guid') == 'pair' else ''
        out.append({'source': source, 'target': one.get('target') or '', 'match': one.get('match') or 'guid', 'columnCount': len(one.get('columnList') or []), 'isUsed': source in used, 'reason': reason})
    return {'tableMapList': out, 'choiceMapList': [{'key': key, 'name': one.get('name') or key, 'source': (one.get('source') or {}).get('choice'), 'target': (one.get('target') or {}).get('choice')}
                                                   for key, one in schema.choice_map_list()]}


# ----- the option set maps of the plan

def _choice_of(resolver: PlanResolver, said: dict, side: str) -> dict:
    """an option set of a database parameter: the plan's own, else its database's as read (what a form
    offers: taken into the plan when a mapping is made of it)"""
    param_id, name = str((said or {}).get('param') or ''), str((said or {}).get('choice') or '')
    found = resolver.choice_by(param_id).get(name)
    if not found:
        index = resolver.index(param_id)
        found = index.choice_by_name.get(name) if index else None
    if not found:
        raise invalid(f'the {side} of an option set map names an option set of a database parameter: {{ param, choice }} (of the plan, or of its database as read)')
    return found


def plan_choice_get(project, pid: str, param: str, choice: str) -> dict:
    """an option set of a database parameter, with its options, as it is defined"""
    return _choice_of(CheckPlan(project, pid).resolver(), {'param': param, 'choice': choice}, 'side')


def plan_choice_propose(project, pid: str, source: dict, target: dict) -> dict:
    resolver = CheckPlan(project, pid).resolver()
    source_choice, target_choice = _choice_of(resolver, source, 'source'), _choice_of(resolver, target, 'target')
    proposed = choice_map_build(source_choice.get('displayName') or source_choice['name'], source_choice, target_choice)
    return {**proposed, 'source': {'param': source['param'], 'choice': source_choice['name']}, 'target': {'param': target['param'], 'choice': target_choice['name']}}


def _choice_put(plan: CheckPlan, data: dict, map_id: str = '', resolver: Optional[PlanResolver] = None) -> dict:
    resolver = resolver or plan.resolver()
    source_choice, target_choice = _choice_of(resolver, data.get('source') or {}, 'source'), _choice_of(resolver, data.get('target') or {}, 'target')
    # the two option sets the plan's own from then on: copied from the databases as read when they are not
    for side, choice in (('source', source_choice), ('target', target_choice)):
        _choice_take(plan, resolver, str(data[side]['param']), [choice['name']])
    if data.get('onMissing', 'fail') not in ON_MISSING_LIST:
        raise invalid(f'onMissing is one of {ON_MISSING_LIST}')
    map_id = map_id or map_id_of(source_choice['name'])
    if not re.match(r'^[a-z0-9][a-z0-9-]*$', map_id):
        raise invalid('the key of an option set map is lowercase letters, digits and "-"')
    body = {'key': map_id, 'name': data.get('name') or source_choice.get('displayName') or source_choice['name'],
            'source': {'choice': source_choice['name'], 'param': str(data['source']['param'])}, 'target': {'choice': target_choice['name'], 'param': str(data['target']['param'])},
            'optionList': [{'source': pair.get('source'), 'target': pair.get('target')} for pair in data.get('optionList') or []], 'onMissing': data.get('onMissing') or 'fail'}
    # where a mapping imported from a migration schema came from: its name is an alias of its own
    said_from = data.get('from') or {}
    if said_from.get('param') and said_from.get('key'):
        body['from'] = {'param': str(said_from['param']), 'key': str(said_from['key']), **({'schema': said_from['schema']} if said_from.get('schema') else {})}
    plan.data['choiceMapList'] = [one for one in plan.data['choiceMapList'] if one['key'] != map_id] + [body]
    return body


def plan_choice_set(project, pid: str, data: dict, map_id: str = '') -> dict:
    """an option set map of the plan made or replaced: two option sets taken from its database
    parameters, value to value"""
    plan = CheckPlan(project, pid)
    body = _choice_put(plan, data, map_id)
    plan.write(f'option set map {body["key"]}')
    return {'choiceMap': body}


def _choice_import(plan: CheckPlan, resolver: PlanResolver, param: str, key: str, name: str = '') -> dict:
    schema = resolver.schema(param)
    if not schema:
        raise invalid(f'the plan has no migration schema parameter {param} bound to a schema that is there')
    found = dict(schema.choice_map_list()).get(key)
    if found is None:
        raise not_found(f'the migration schema has no option set mapping {key}')

    def param_of(side: str) -> str:
        database = schema.database_of(side)
        for one in plan.data.get('paramList') or []:
            if one.get('type') == 'database' and one.get('database') == database:
                return str(one['id'])
        name_of = (DatabaseStore(plan.project).folder.find(database) or {}).get('name') or database
        raise invalid(f'the plan is given no database parameter for {name_of}, the {side} of the migration schema: add it first')
    data = {'name': name or found.get('name') or key,
            'source': {'param': param_of('source'), 'choice': (found.get('source') or {}).get('choice')},
            'target': {'param': param_of('target'), 'choice': (found.get('target') or {}).get('choice')},
            'optionList': [{'source': pair.get('source', pair.get('from')), 'target': pair.get('target', pair.get('to'))} for pair in found.get('optionList') or []],
            'onMissing': found.get('onMissing') or 'fail', 'from': {'param': param, 'key': key, 'schema': schema.id}}
    taken = {one_key for one_key, _ in plan.choice_map_list()}
    map_id = map_id_of(data['name'])
    while map_id in taken:
        map_id = f'{map_id}-2' if not re.search(r'-\d+$', map_id) else re.sub(r'-(\d+)$', lambda m: f'-{int(m.group(1)) + 1}', map_id)
    return _choice_put(plan, data, map_id, resolver)


def plan_choice_import(project, pid: str, param: str, key: str, name: str = '') -> dict:
    """an option set mapping of a migration schema given to the plan, copied into the plan under a name
    of its own (name: its alias; else the schema's name): its two option sets are those of the database
    parameters of the plan standing for the schema's two databases, its pairs and what a value without
    a pair does as the schema has them; it remembers where it came from (from: { param, key, schema })"""
    plan = CheckPlan(project, pid)
    body = _choice_import(plan, plan.resolver(), param, key, name)
    plan.write(f'option set map {body["key"]} imported')
    return {'choiceMap': body}


def plan_choice_remove(project, pid: str, map_id: str) -> dict:
    plan = CheckPlan(project, pid)
    used = [action.get('name') or aid for aid, action in plan.action_list()
            for rule in (action.get('column') or {}).get('columnList') or []
            if ((rule.get('choice') or {}).get('map') or {}).get('from') == 'plan' and ((rule.get('choice') or {}).get('map') or {}).get('key') == map_id]
    if used:
        raise conflict(f'the option set map {map_id} is used by {", ".join(sorted(set(used)))}: give their columns another map first')
    plan.data['choiceMapList'] = [one for one in plan.data['choiceMapList'] if one['key'] != map_id]
    plan.write(f'option set map {map_id} removed')
    return plan_get(project, pid)


# ---------- dependencies: localized, pointed at another name, accepted, dropped

def plan_localize(project, pid: str, param: str, table_list: Optional[List[str]] = None, choice_list: Optional[List[str]] = None, is_scope_taken: bool = True) -> dict:
    """What the plan takes from outside, copied into it, so it no longer depends on it; no action changes,
    each names what it named.

        a database parameter     its tables are the plan's already (copied when an action was made of
                                 them): the option sets their columns use that the plan lacks copied
                                 from its database as read, and (is_scope_taken) the scopes of that
                                 database it narrows its tables or option sets by copied into the plan,
                                 the parameter naming the copies
        a migration schema       every rule and every way rows are found that an action takes from one
                                 of its table maps written into the action, every option set mapping
                                 of it a rule goes through copied into the plan (the rule going through
                                 the copy): the parameter is then used by nothing

    table_list is no longer said (every table is the plan's); a thing named that is not there to copy is
    said (notFoundList)"""
    plan = CheckPlan(project, pid)
    said = next((one for one in plan.param_list if one['id'] == param), None)
    if not said:
        raise not_found(f'the plan has no parameter {param}')
    if said['type'] == 'mig-schema':
        out = _schema_localize(plan, param)
        plan.write(f'what is taken from {param} localized')
        return {**plan_get(project, pid), 'localized': out}
    resolver = plan.resolver()
    wanted = list(choice_list) if choice_list is not None else sorted({name for table in resolver.tables.of_param(param) for one in table['versionList'] for name in choice_used_of(one['definition'])})
    out = {'tableList': [], 'choiceList': [], 'notFoundList': [], 'scopeList': []}
    if said.get('database') and DatabaseStore(project).folder.find(str(said['database'])):
        out['choiceList'] = _choice_take(plan, resolver, param, wanted)
    out['notFoundList'] = [{'kind': 'choice', 'name': name} for name in wanted if name not in resolver.choice_by(param)]
    if is_scope_taken and said.get('database'):
        from dmt.scope.scope_store import scope_import
        for key in SCOPE_KEY_BY_TYPE.values():
            ref = said.get(key) or {}
            if ref.get('scope') and ref.get('holder') == said['database']:
                made = scope_import(project, pid, said['database'], ref['scope'])
                said[key] = {**ref, 'holder': pid, 'scope': made['id']}
                out['scopeList'].append({'key': key, 'scope': made['id'], 'name': made.get('name')})
    plan.data['paramList'] = [said if one['id'] == param else one for one in plan.param_list]
    plan.write(f'what is taken from {param} localized')
    return {**plan_get(project, pid), 'localized': out}


def _schema_localize(plan: CheckPlan, param: str) -> dict:
    resolver = plan.resolver()
    out = {'actionList': [], 'choiceMapList': []}
    imported: Dict[str, str] = {}
    for aid, action in plan.action_list():
        if any((action.get(key) or {}).get('from') == 'table-map' and (action.get(key) or {}).get('param') == param for key in ('identify', 'column')):
            _action_inline(plan, resolver, aid)
            out['actionList'].append(aid)
    for one in plan.data['actionList']:
        changed = False
        for rule in (one.get('column') or {}).get('columnList') or []:
            ref = (rule.get('choice') or {}).get('map') or {}
            if ref.get('from') == 'schema' and ref.get('param') == param and ref.get('key'):
                if ref['key'] not in imported:
                    imported[ref['key']] = _choice_import(plan, resolver, param, ref['key'])['key']
                    out['choiceMapList'].append(imported[ref['key']])
                rule['choice']['map'] = {'from': 'plan', 'key': imported[ref['key']]}
                changed = True
        if changed and one['id'] not in out['actionList']:
            out['actionList'].append(one['id'])
    return out


def _actions_on(plan: CheckPlan, table: str, side: str = '') -> List[Tuple[dict, List[str]]]:
    """the actions reading a table of the plan (by its id: a table gone is named by the id its actions
    keep), each with the sides it is on"""
    out = []
    for one in plan.data['actionList']:
        sides = [each for each in SIDE_LIST if (not side or each == side) and str((one.get(each) or {}).get('table') or '') == table]
        if sides:
            out.append((one, sides))
    return out


def plan_depend_rebind(project, pid: str, table: str, to: str = '', column: str = '', side: str = '', version: Any = None) -> dict:
    """What an action depends on pointed at another, wherever the plan names it:

        table, to            every action reading that table (by its id; on the side said, or on either)
                             reads the table `to` of the plan (version: one of its versions; not said, the
                             latest): what it expects of its columns is kept, and held against what it
                             reads now
        table, version       the same table, another of its versions (plan_table_use)
        table, column, to    every action on that table naming that column (of the side said, or of
                             either) names the column `to`: its rules, its key, its conditions"""
    plan = CheckPlan(project, pid)
    if side and side not in SIDE_LIST:
        raise invalid(f'a side is one of {SIDE_LIST}')
    found = _actions_on(plan, table, side)
    if not found:
        raise not_found(f'no action of the plan reads the table {table}' + (f' as its {side}' if side else ''))
    resolver = plan.resolver()
    changed = []
    if column:
        if not to:
            raise invalid('pointed at which column? Say it as to')
        for action, sides in found:
            next_action = action
            for each in sides:
                if column in action_name_list(next_action)[each]:
                    next_action = action_column_rename(next_action, each, column, to)
            if next_action is not action:
                action_write(plan, action['id'], next_action, resolver)
                changed.append(action['id'])
        if not changed:
            raise not_found(f'no action of the plan names the column {column} of the table {table}')
        said = f'{column} pointed at {to}'
    else:
        target = resolver.tables.get(to or table)
        if not target:
            raise not_found(f'the plan has no table {to or table}')
        chosen = version_get(target, version)
        if not chosen:
            raise not_found(f'the table {table_label(target)} has no version {version}')
        changed = _actions_move(plan, resolver, table, target['id'], chosen['number'], side)
        said = f'pointed at {table_label(target, chosen)} v{chosen["number"]}'
    plan.write(f'the table {table} {said}')
    return {**plan_get(project, pid), 'changedList': changed}


def plan_depend_accept(project, pid: str, action: str = '', table: str = '') -> dict:
    """what is found now taken as what is expected: of an action, of the actions reading a table of the
    plan, or of every action of the plan; a column changed (its type, its option set) or a table of
    another name is no longer said"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    changed = []
    for one in list(plan.data['actionList']):
        if action and one['id'] != action:
            continue
        if table and not any(str((one.get(side) or {}).get('table') or '') == table for side in SIDE_LIST):
            continue
        action_write(plan, one['id'], one, resolver, is_accepted=True)
        changed.append(one['id'])
    plan.write('what is found taken as expected')
    return {**plan_get(project, pid), 'changedList': changed}


def plan_depend_drop(project, pid: str, table: str, column: str, side: str = '') -> dict:
    """the rules naming a column of a table of the plan taken out of every action reading it (a column
    that is gone, whose rules were left out anyway); a key or a condition naming it is changed in its
    own form"""
    plan = CheckPlan(project, pid)
    resolver = plan.resolver()
    changed = []
    for one, sides in _actions_on(plan, table, side):
        next_action = one
        for each in sides:
            where = action_name_list(next_action).get(each, {}).get(column) or set()
            if where - {'rule'}:
                raise conflict(f'the column {column} is part of {"the key" if "key" in where else "a condition of the rows checked"} of {one.get("name") or one["id"]}: change it in its form')
            next_action = action_column_drop(next_action, each, column)
        if next_action is not one:
            action_write(plan, one['id'], next_action, resolver)
            changed.append(one['id'])
    plan.write(f'rules of {column} of the table {table} dropped')
    return {**plan_get(project, pid), 'changedList': changed}


# ---------- freezing: what an execution runs

def plan_freeze(project, pid: str) -> dict:
    """The plan as an execution runs it (doc/chk_impl.md#the-execution), **a resource of its own**,
    depending on nothing: the plan as it is read now (its changes not saved included), with its own
    tables and option sets (every definition it uses), every action that is not switched off compiled, the parameters
    with what each stands for, what is left out and why, and the plan drawn as its page draws it. It
    says where it came from (from: the plan, its name, the version), and nothing follows that. Refused
    while the plan has an error, or nothing to run"""
    plan = CheckPlan(project, pid)
    resolved = plan.resolve()
    resolver = resolved['resolver']
    view = plan.describe(is_detailed=True, resolved=resolved)
    if resolver.error_count:
        first = next(one for one in resolver.problem_list if one['level'] == 'error')
        raise invalid(f'the plan cannot run yet: {first["where"]}: {first["message"]}' + (f' (and {resolver.error_count - 1} more)' if resolver.error_count > 1 else ''))
    action_list, left_out = [], []
    for one in resolved['actionList']:
        if one.get('isDisabled'):
            left_out.append({'action': one['id'], 'name': (one.get('resolved') or {}).get('name') or one.get('name') or one['id'], 'why': 'switched off', 'isDisabled': True})
        elif one['isRunnable']:
            action_list.append(resolved['specById'][one['id']])
        else:
            left_out.append({'action': one['id'], 'name': (one.get('resolved') or {}).get('name') or one.get('name') or one['id'], 'why': one.get('leftOutWhy') or 'it cannot be resolved'})
    if not action_list:
        why = next((one['why'] for one in left_out if not one.get('isDisabled')), '')
        raise invalid('the plan has no action to run' + (f': {why}' if why else ''))
    version = plan.version_info()
    # the plan as a document holds every table and option set it uses already: its own copies
    document = copy.deepcopy(plan.data)
    view.pop('versionByKey', None)
    frozen = {'format': FROZEN_FORMAT,
              'from': {'plan': pid, 'planName': plan.data.get('name') or pid, 'versionId': version['id'], 'versionNumber': version['number'], 'versionCount': version['count'],
                       'isUnsaved': plan.is_dirty, 'timeSaved': version['time']},
              'time': time_now(), 'option': resolver.option, 'paramList': resolved['paramList'], 'actionList': action_list, 'leftOutList': left_out,
              'problemList': resolver.problem_list, 'dependList': view['dependList'], 'view': {**view, 'isFrozen': True}, 'document': document_of(document)}
    frozen['hash'] = hash_data({key: value for key, value in frozen.items() if key not in ('time', 'hash')})
    return frozen


def spec_of_anonymous(project, said: dict) -> Tuple[dict, List[dict], PlanResolver]:
    """An action given with everything it needs and kept nowhere (check/action/run): { paramList,
    tableList?, choiceList?, choiceMapList?, option?, action }; a side of the action naming what to take
    ({ param, table }: of its database as read) is taken into the tables given. Answers its spec, the
    parameters described, the resolver"""
    checked: List[dict] = []
    for one in said.get('paramList') or []:
        checked.append(_param_check(project, one, [param['id'] for param in checked]))
    resolver = PlanResolver(project, checked, {str(one.get('key')): one for one in said.get('choiceMapList') or []}, option_resolve(project, said.get('option')),
                            said.get('tableList') or [], said.get('choiceList') or [])
    param_list = resolver.param_describe_list()
    action = said.get('action') or {}
    holder = _PlanMade(project, '', 'real', document_of({'paramList': checked, 'tableList': said.get('tableList') or [], 'choiceList': said.get('choiceList') or []}))
    taken = sides_take(holder, resolver, action_check(action))
    spec = resolver.action_resolve('action', {**taken, **({'expect': action['expect']} if action.get('expect') else {})})
    if not spec or resolver.error_count:
        first = next((one for one in resolver.problem_list if one['level'] == 'error'), None) or {'where': 'action', 'message': resolver.left_out_why or 'it cannot be resolved'}
        raise invalid(f'{first["where"]}: {first["message"]}')
    unreachable = next((resolver.param_unrunnable[spec[side]['param']] for side in SIDE_LIST if spec[side]['param'] in resolver.param_unrunnable), '')
    if unreachable:
        raise invalid(unreachable)
    return spec, param_list, resolver
