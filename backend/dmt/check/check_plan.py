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
                { id, type: mig-plan, plan | None }                            type (or to none)
    table       { id, param, from, note?, versionList }   a table of the plan's own, assumed to be in a
                                                          database parameter, kept in versions
                                                          (dmt/plan/plan_table.py)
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
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from dmt.check.check_action import ACTION_KIND_BY_ID, step_list_column_list
from dmt.check.check_depend import (SIDE_LIST, abnormal, abnormality_group_list, action_column_drop, action_column_rename, action_name_list, action_table_rename,
                                    column_change_list, expect_update)
from dmt.check.check_pipeline import compiled_column_list, pipeline_table_list
from dmt.check.check_row_set import row_set_check, row_set_shown, row_set_spec, row_set_text
from dmt.check.check_rule import (RuleContext, compare_count_of, identify_check, identify_compile, identify_of_table_map, rule_check, rule_compile,
                                  rule_list_of_table_map, rule_list_propose)
from dmt.core.error import conflict, invalid, not_found
from dmt.core.isolation import folder_for, references_of
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore, folder_describe
from dmt.core.workspace_object import folder_is_example
from dmt.etl import filter_check, filter_column_list, filter_is_empty, filter_text
from dmt.mig.mig_plan import KIND_PLAN as KIND_MIG_PLAN, MigPlan, map_view_list, map_view_of, plan_saved
from dmt.plan.plan_choice import ON_MISSING_LIST, choice_map_build, map_id_of
from dmt.plan.plan_document import LOCK_WHY, PlanDocument, key_draft, plan_record_sorted  # noqa: F401
from dmt.plan.plan_document import plan_move as plan_document_move
from dmt.plan.plan_resolve import TableResolver, definition_merge  # noqa: F401
from dmt.plan.plan_table import (PlanTableSet, choice_used_of, column_check, definition_check, definition_of, difference_text, referred_of, table_clean, table_difference,  # noqa: F401
                                 table_label, table_new, version_add, version_get, version_latest)
from dmt.plan.plan_take import (SIDE_TAKE_WORD, choice_copy, choice_put, choice_take, depend_accept, depend_drop, depend_rebind, localize_database, read_table, side_check,  # noqa: F401
                                side_definition, side_is_taken, side_take, sides_take, table_add, table_by_id_of, table_by_side_of, table_column_remove,
                                table_column_set, table_describe_list, table_detail, table_put, table_remove, table_set, table_use, table_version_add, tables_offered)
from dmt.schema.database_object import DatabaseObject
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET, SchemaIndex, column_unreadable_reason
from dmt.scope.scope_group import group_id_list_resolve
from dmt.scope.scope_set import reading_scoped, scope_ref_check
from dmt.scope.scope_store import ScopeStore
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
PARAM_MIG_PLAN = 'mig-plan'
PARAM_TYPE_LIST = ['database', PARAM_MIG_PLAN]
PARAM_ID_REGEX = re.compile(r'^[a-z][a-z0-9-]{0,31}$')
OPTION_DEFAULT = {'batchSize': 1000, 'pageSize': 500, 'maxConcurrency': 4, 'sampleMax': 100, 'retryMax': 3, 'workerCheckMaxSec': 120}
OPTION_LIMIT = {'batchSize': (1, 100000), 'pageSize': (1, 5000), 'maxConcurrency': (1, 64), 'sampleMax': (0, 5000), 'retryMax': (1, 10), 'workerCheckMaxSec': (5, 3600)}
# how many times a connection of a database parameter works at once (its workers: doc/chk_impl.md#workers)
WORKER_PER_CONNECTION_MAX = 16
RULE_FROM_LIST = ['inline', 'table-map']
SCOPE_KEY_BY_TYPE = {'table': 'tableScope', 'choice': 'choiceScope'}
CONFIG_COLUMN_EXCLUDE = 'check.columnMatchExcludeList'
# the words a version locked by an execution says (doc/chk_impl.md#a-document-in-versions)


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



# ---------- resolving: every name followed, every action compiled

class PlanResolver(TableResolver):
    """a check plan against what it is given (dmt/plan/plan_resolve.py: its database parameters followed,
    its own tables looked up, what an action expects held against them), its actions compiled. Whatever
    the plan says wrongly is a problem ({ level, where, message }); whatever is not found as expected an
    abnormality besides (plan_depend.abnormal), said as a warning; never an exception"""

    WHO = 'action'
    WHO_WORD = 'action'
    PARAM_TYPE_LIST = PARAM_TYPE_LIST

    def __init__(self, project, param_list: List[dict], choice_map_by_key: Optional[Dict[str, dict]] = None, option: Optional[dict] = None,
                 table_list: Optional[List[dict]] = None, choice_list: Optional[List[dict]] = None):
        super().__init__(project, param_list, table_list, choice_list)
        self.choice_map_by_key = dict(choice_map_by_key or {})
        self.option = option or dict(OPTION_DEFAULT)
        self._mig_plan: Dict[str, Optional[MigPlan]] = {}

    def table_elsewhere(self, database_id: str, logical: str) -> Optional[Tuple[dict, dict]]:
        """a table a migration plan of the plan holds, assumed to be in that database (a table the migration
        will make in the target, not read there yet): its latest version, said where it came from"""
        for param in self.param_list:
            mig = self.mig_plan(str(param.get('id'))) if param.get('type') == PARAM_MIG_PLAN else None
            for side in SIDE_LIST if mig else ():
                if mig.database_of(side) != database_id:
                    continue
                found = mig.resolver().tables.find(side, logical)
                if found:
                    latest = version_latest(found)
                    return copy.deepcopy(latest['definition']), {'kind': 'mig-plan', 'plan': mig.id, 'planName': mig.data.get('name') or mig.id, 'table': found['id'],
                                                                 'tableName': table_label(found, latest), 'version': latest['number'], 'time': time_now()}
        return None

    def mig_plan(self, param_id: str) -> Optional[MigPlan]:
        """the migration plan a parameter is bound to, as saved (its head version): what its actions take
        rules from; None when it is bound to none, or to one that is gone"""
        if param_id not in self._mig_plan:
            param = self.param_by_id.get(param_id) or {}
            found = None
            if param.get('type') == PARAM_MIG_PLAN and param.get('plan'):
                try:
                    found = plan_saved(self.project, str(param.get('plan') or ''))
                except Exception:
                    found = None
            self._mig_plan[param_id] = found
        return self._mig_plan[param_id]

    def param_other_describe(self, param: dict, one: dict, where: str) -> bool:
        """a migration plan parameter: the plan with its two databases"""
        if param.get('type') != PARAM_MIG_PLAN:
            return False
        pid = str(param.get('id'))
        mig = self.mig_plan(pid)
        if not mig:
            one.update({'name': str(param.get('plan') or ''), 'isMissing': True, 'binding': 'missing' if param.get('plan') else 'none'})
            self.abnormal_add(abnormal('binding-missing' if param.get('plan') else 'binding-none', 'none',
                                       f'the migration plan {param.get("plan")} the parameter {pid} is bound to is gone: bind it to another, or localize what the actions take from it'
                                       if param.get('plan') else f'the parameter {pid} is bound to no migration plan', param=pid), where)
            return True
        one.update({'name': mig.data.get('name') or mig.id, 'isExample': folder_is_example(mig.partition), 'source': mig.database_of('source'), 'target': mig.database_of('target'),
                    'tableMapCount': len(mig.map_list()), 'choiceMapCount': len(mig.data.get('choiceMapList') or []), 'version': mig.version_info(), 'binding': 'bound'})
        return True

    def _through_describe(self, param: dict, one: dict, database: dict, where: str) -> None:
        """what a bound database parameter is reached through, and its workers"""
        connections, pools = ConnectionStore(self.project), PoolStore(self.project)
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
    def choice_map_get(self, ref: dict) -> Tuple[Optional[dict], str]:
        """an option set map by how a rule names it: (the map, '') or (None, why not)"""
        source = (ref or {}).get('from')
        if source == 'inline':
            return {'name': 'its own map', 'optionList': ref.get('optionList') or [], 'onMissing': ref.get('onMissing') or 'fail'}, ''
        if source == 'plan':
            found = self.choice_map_by_key.get(str(ref.get('key') or ''))
            return (found, '') if found else (None, f'the plan has no option set map {ref.get("key")}')
        if source == PARAM_MIG_PLAN:
            if str(ref.get('param') or '') not in self.param_by_id:
                return None, f'the plan has no migration plan parameter {ref.get("param")}'
            mig = self.mig_plan(str(ref.get('param') or ''))
            if not mig:
                return None, f'the migration plan of the parameter {ref.get("param")} is gone: its option set mapping {ref.get("key")} is not known'
            found = dict(mig.choice_map_list()).get(str(ref.get('key') or ''))
            return (found, '') if found else (None, f'the migration plan {mig.data.get("name") or mig.id} has no option set mapping {ref.get("key")}')
        return None, ''

    def table_map(self, ref: dict, where: str) -> Optional[Tuple[MigPlan, dict]]:
        """the table map a rule set is taken from, by its id in a migration plan parameter: (the migration
        plan as saved, the map by the logical names of its tables: mig_plan.map_view_of); None when it is
        not there (said)"""
        param_id = str((ref or {}).get('param') or '')
        if (self.param_by_id.get(param_id) or {}).get('type') != PARAM_MIG_PLAN:
            self.problem('error', where, f'its rules come from the parameter {param_id}, which is no migration plan of the plan')
            return None
        mig = self.mig_plan(param_id)
        map_id = str((ref or {}).get('map') or '')
        view = map_view_of(mig, map_id) if mig else None
        if not view:
            said = f'the migration plan of the parameter {param_id} is gone' if not mig else f'the migration plan {mig.data.get("name") or mig.id} has no table map {map_id}'
            self.abnormal_add(abnormal('table-map-missing', 'action', f'{said}: write its rules into the action, or bind the parameter to another migration plan', param=param_id, tableMap=map_id or None,
                                       **self.who()), where)
            return None
        return mig, view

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
        # what no row answers, as the databases are read now: never read (rule_compile, _unreadable_check)
        source_table, target_table = self.readable_of(source['param'], source_table), self.readable_of(target['param'], target_table)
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
        # which rows of the source are read: every row of its table, or a set of them given by their ids
        if action.get('rowSet'):
            if kind != 'row-compare':
                self.problem('error', f'{where} · rows', 'a set of rows is of a row comparison: a row count counts its two tables whole')
            else:
                spec['rowSet'] = row_set_spec(action['rowSet'])
                spec['rowSetText'] = row_set_text(spec['rowSet'])
        if kind == 'row-count':
            spec['readSource'] = [_read_of(source_table, logical) for logical in filter_column_list(spec.get('filter')) if logical in source_type]
            spec['readTarget'] = [_read_of(target_table, logical) for logical in filter_column_list(spec.get('targetFilter')) if logical in target_type]
            self._unreadable_check(spec, source_table, target_table, where)
            if self.error_count != error_before:
                return None
            return self._left_out(abnormal_before) if self._is_action_left_out(abnormal_before) else spec
        ctx = RuleContext(source_table, target_table, self.choice_by(source['param']), self.choice_by(target['param']), self.choice_map_get,
                          lambda level, column, message: self.problem(level, f'{where} · {column}', message),
                          table_get=lambda side, logical: self._table_referred_read(param_of[side], logical),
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
                mig, table_map = found
                by_target = {one.get('target'): one for one in map_view_list(mig) if one.get('target') and not one.get('isSkipped')}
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
            self._unreadable_check(spec, source_table, target_table, where)
        if self.error_count != error_before:
            return None
        if self._is_action_left_out(abnormal_before) or not spec['identify']:
            return self._left_out(abnormal_before)
        return spec

    def _table_referred_read(self, param_id: str, logical: str) -> Optional[dict]:
        """a table a lookup refers to, as its records are read"""
        found = self.table_read(param_id, logical)
        return self.readable_of(param_id, found) if found else None

    def _unreadable_check(self, spec: dict, source_table: dict, target_table: dict, where: str) -> None:
        """a column no row answers, still read (by the key, a filter, a step looking at another column;
        a column compared is left out as it is compiled): an error, or every batch of the action fails"""
        for side, table in (('source', source_table), ('target', target_table)):
            column_by = {column['logical']: column for column in table.get('columnList') or []}
            for one in spec.get('readSource' if side == 'source' else 'readTarget') or []:
                unreadable = column_unreadable_reason(column_by.get(one['logical']))
                if unreadable:
                    self.problem('error', f'{where} · {one["logical"]}', f'the {side} column {one["logical"]} is read (by the key, a filter or a step) and cannot be: {unreadable}')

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
        named = compiled_column_list(column) if column.get('match') else {'source': step_list_column_list(column.get('stepList')), 'target': step_list_column_list(column.get('targetStepList'))}
        for side in SIDE_LIST:
            for logical in named[side]:
                add(side, logical)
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
    # which rows of the source are read: a set given by their ids, instead of every row of its table
    if action.get('rowSet') not in (None, {}, ''):
        if kind != 'row-compare':
            raise invalid('a set of rows is of a row comparison: a row count counts its two tables whole')
        out['rowSet'] = row_set_check(action['rowSet'])
    if kind == 'row-compare':
        for key in ('identify', 'column'):
            said = action.get(key) or {}
            source = said.get('from') or 'inline'
            if source not in RULE_FROM_LIST:
                raise invalid(f'{key}.from is one of {RULE_FROM_LIST}')
            if source == 'table-map':
                if not said.get('param') or not said.get('map'):
                    raise invalid(f'{key} taken from a table map names the parameter of the migration plan and the map: {{ from: table-map, param, map }}')
                out[key] = {'from': 'table-map', 'param': str(said['param']), 'map': str(said['map'])}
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



def action_written_of(action: dict) -> dict:
    """an action as the apis answer it: as written, without its id"""
    return {key: value for key, value in action.items() if key != 'id'}


# ---------- the plan as a document

class CheckPlan(PlanDocument):
    """A check plan, read as a person works on it (dmt/plan/plan_document.py): its changes not saved yet
    (the draft) over the version checked out (the head of its item); with version, that version alone,
    read and never written. What reads its tables are its actions"""

    KIND = KIND_PLAN
    KIND_DRAFT = KIND_DRAFT
    DRAFT_FORMAT = DRAFT_FORMAT
    WORD = 'check plan'
    USER_KEY = 'actionList'
    WHO = 'action'
    WHO_WORD = 'action'

    def document_of(self, data: Any) -> dict:
        return document_of(data)

    def path(self, *part: str) -> str:
        return plan_path(self.id, *part)

    def _document_read(self, data: Any) -> dict:
        """a document as the plan works on it: one of the format before its tables made one holding them"""
        document = document_of(copy.deepcopy(data))
        if is_before_tables(document):
            document = document_of(document_upgrade(self.project, document))
        return document

    # ----- what it is made of
    def action_list(self) -> List[Tuple[str, dict]]:
        """its actions in the order they run"""
        return [(one['id'], action_written_of(one)) for one in self.data.get('actionList') or []]

    def action_find(self, aid: str) -> Optional[dict]:
        return self.user_find(aid)

    def choice_map_list(self) -> List[Tuple[str, dict]]:
        return [(one['key'], {key: value for key, value in one.items() if key != 'key'}) for one in self.data.get('choiceMapList') or []]

    def option(self) -> dict:
        return option_resolve(self.project, self.data.get('option'))

    def resolver(self) -> PlanResolver:
        return PlanResolver(self.project, self.param_list, dict(self.choice_map_list()), self.option(), self.table_list, self.data.get('choiceList') or [])

    # ----- what reads its tables: its actions (dmt/plan/plan_document.py)
    def user_names(self, user: dict) -> Dict[str, Dict[str, Set[str]]]:
        return action_name_list(user)

    def user_column_rename(self, user: dict, side: str, before: str, after: str) -> dict:
        return action_column_rename(user, side, before, after)

    def user_column_drop(self, user: dict, side: str, column: str) -> dict:
        where = action_name_list(user).get(side, {}).get(column) or set()
        if where - {'rule'}:
            raise conflict(f'the column {column} is part of {"the key" if "key" in where else "a condition of the rows checked"} of {user.get("name") or user["id"]}: change it in its form')
        return action_column_drop(user, side, column)

    def user_write(self, uid: str, user: dict, resolver=None, is_accepted: bool = False) -> dict:
        return action_write(self, uid, user, resolver, is_accepted)

    def user_label(self, user: dict, resolver) -> str:
        return user.get('name') or resolver.action_label(user)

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
        out['tableById'] = table_by_id_of(resolver)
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
        return {'resolver': resolver, 'paramList': param_list, 'actionList': action_out, 'userList': action_out, 'specById': spec_by, 'tableState': table_state, 'actionByTable': action_by_table}


def _table_summary_of(table: dict) -> dict:
    """a table of the plan in short, read as the document holds it (nothing copied)"""
    version_list = [one for one in table.get('versionList') or [] if isinstance(one, dict)]
    definition = (version_list[-1].get('definition') if version_list else None) or {}
    return {'id': table['id'], 'param': str(table.get('param') or ''), 'logical': definition.get('logical') or '', 'name': definition.get('name') or '', 'version': len(version_list) or 1}


def _spec_summary(spec: dict) -> dict:
    """a spec as a page reads it: without what only a batch needs"""
    out = {key: spec.get(key) for key in ('name', 'source', 'target', 'filter', 'filterText', 'targetFilter', 'targetFilterText', 'rowSetText', 'identify', 'identifyFrom', 'columnFrom', 'ruleList', 'columnList',
                                          'leftOutList', 'batchSize', 'noteList')
           if spec.get(key) is not None}
    if spec.get('rowSet'):
        out['rowSet'] = row_set_shown(spec['rowSet'])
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
                                               param=said.get("param"), choice=said.get("choice"), choiceMap=key), where)
        if found['target']:
            value_set = {option.get('value') for option in found['target'].get('optionList') or []}
            for pair in one.get('optionList') or []:
                if pair.get('target') is not None and pair.get('target') not in value_set:
                    resolver.problem('warning', where, f'{pair.get("source")} maps to {pair.get("target")}, which the target option set lacks')


# ---------- the tables of the plan (doc/dmt_core_plan.md#the-tables-of-a-plan; dmt/plan/plan_take.py)

_read_table = read_table
_choice_take = choice_take
_table_put = table_put
_side_take = side_take
_side_definition = side_definition


def _side_readable(resolver: PlanResolver, ref: Optional[dict]) -> Optional[dict]:
    """the definition a side reads, as rows of it are read (PlanResolver.readable_of): what rules are proposed from"""
    definition = _side_definition(resolver, ref)
    table = resolver.tables.get(str((ref or {}).get('table') or ''))
    return resolver.readable_of(table['param'], definition) if definition and table else definition


def _table_referred_put(plan: 'CheckPlan', resolver: PlanResolver, param: str, named: str) -> None:
    """a table a lookup refers to, copied into the plan from its database as read, when the plan has it not"""
    if resolver.tables.find(param, named):
        return
    try:
        read, read_from = _read_table(resolver, param_id=param, logical=named)
    except Exception:
        return
    _table_put(plan, resolver, table_new(param, read, read_from, note='a lookup refers to it'))
    _choice_take(plan, resolver, param, choice_used_of(read))


def column_getter(resolver: PlanResolver, table: Optional[dict], version: Any, before: Optional[Callable[[str], None]] = None) -> Callable[[Optional[str], str], Optional[dict]]:
    """a column as the plan knows it, for check_pipeline.pipeline_table_list: of the table a side reads (None), or of one
    a lookup refers to by its name among those of its parameter. before(logical): asked first of such a table"""
    def column_get(named: Optional[str], logical: str) -> Optional[dict]:
        if named is None:
            found = (version_get(table, version) or version_latest(table)) if table else None
        else:
            if before:
                before(named)
            other = resolver.tables.find(table['param'], named) if table else None
            found = version_latest(other) if other else None
        return next((one for one in (found or {}).get('definition', {}).get('columnList') or [] if one['logical'] == logical), None)
    return column_get


def _pipeline_referred_take(plan: 'CheckPlan', resolver: PlanResolver, action: dict, rule: dict) -> None:
    """the tables the steps of a rule read records of, copied into the plan one after another: which table the
    second lookup refers to is known once the first is there"""
    for side in SIDE_LIST:
        ref = action.get(side) or {}
        table = resolver.tables.get(str(ref.get('table') or ''))
        if table:
            for named in pipeline_table_list(rule, side, column_getter(resolver, table, ref.get('version'), lambda logical: _table_referred_put(plan, resolver, table['param'], logical))):
                _table_referred_put(plan, resolver, table['param'], named)


def _referred_take(plan: 'CheckPlan', resolver: PlanResolver, action: dict) -> None:
    """the tables the lookups of an action compared by their records refer to, copied into the plan from
    the databases as read when it has them not (a lookup finds its table by name among the plan's)"""
    for rule in (action.get('column') or {}).get('columnList') or []:
        if rule.get('compare') == 'pipeline':
            _pipeline_referred_take(plan, resolver, action, rule)
            continue
        lookup = rule.get('lookup') or {}
        if lookup.get('by') != 'record':
            continue
        for side in SIDE_LIST:
            ref = action.get(side) or {}
            table = resolver.tables.get(str(ref.get('table') or ''))
            version = version_get(table, ref.get('version')) if table else None
            column = next((one for one in (version or {}).get('definition', {}).get('columnList') or [] if one['logical'] == rule.get(side)), None) if version else None
            named = ((lookup.get('table') or {}).get(side)) or ((column or {}).get('targetList') or [''])[0]
            if table and named:
                _table_referred_put(plan, resolver, table['param'], named)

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
    """the plans in the order a person gave them (plan_move): by data folder, by rank, those never moved
    after them in the order they were made"""
    out = []
    for record in plan_record_sorted(project.workspace, KIND_PLAN):
        try:
            out.append({**CheckPlan(project, record['key']).describe(), 'rank': record['rank']})
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error), 'rank': record['rank'], **folder_describe(record.get('partition'))})
    return out


def plan_move(project, pid: str, before: str = '', after: str = '') -> dict:
    """a plan put right before one (before), right after one (after), or last, among the plans of its
    data folder (doc/dmt_core.md#the-order-of-a-list): its rank, kept beside its versions"""
    return plan_document_move(project, CheckPlan, pid, before, after)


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
        if param.get('plan'):
            record = project.workspace.record(str(param['plan']))
            if not record or record.get('kind') != KIND_MIG_PLAN:
                raise not_found(f'no migration plan {param.get("plan")}')
            out['plan'] = record['key']
        else:
            out['plan'] = None
        word = 'migration'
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


def plan_create(project, name: str = '', description: str = '', mig_plan: str = '', param_list: Optional[List[dict]] = None) -> dict:
    """A check plan made at once, its first version: empty, with the parameters given, or from a
    migration plan (its two databases and itself as parameters, an action for every table map that can
    be checked, its rules taken from the map). It lies in the data folder of what its parameters name
    (all of one example instance, or all your data: doc/dmt_core.md#example-data-is-isolated); with
    none, your data"""
    workspace = project.workspace
    said: List[dict] = []
    found_mig = None
    if mig_plan:
        found_mig = plan_saved(project, mig_plan)
        said = [{'id': 'source', 'type': 'database', 'database': found_mig.database_of('source') or None},
                {'id': 'target', 'type': 'database', 'database': found_mig.database_of('target') or None},
                {'id': 'migration', 'type': PARAM_MIG_PLAN, 'plan': found_mig.id}]
    checked: List[dict] = []
    for one in [*said, *(param_list or [])]:
        checked.append(_param_check(project, one, [param['id'] for param in checked]))
    pid = id_new()
    name = (name or '').strip() or name_default('Check plan', [one.get('name') for one in plan_list(project)])
    partition = folder_for(project, references_of(KIND_PLAN, {'paramList': checked}), f'the check plan {name}')
    data = document_of({'name': name, 'description': description or '', 'paramList': checked, 'timeCreated': time_now()})
    if found_mig:
        map_list = [one['id'] for one in map_view_list(found_mig) if not one.get('isSkipped') and one.get('target') and (one.get('match') or 'guid') != 'pair']
        plan = _PlanMade(project, pid, partition, data)
        if map_list:
            _action_add(plan, {'from': 'table-map', 'param': 'migration', 'mapList': map_list})
        data = plan.data
    workspace.put(KIND_PLAN, pid, document_of(data), partition=partition, lang='json', name=name, path_list=[plan_path(pid)], note='made')
    return plan_get(project, pid)


def _PlanMade(project, pid: str, partition: str, data: dict) -> 'CheckPlan':
    """a plan being made, not written yet: what is added to it goes into its first version"""
    return CheckPlan.of_new(project, pid, partition, data)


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
            mig, table_map = found
            by_target = {one.get('target'): one for one in map_view_list(mig) if one.get('target') and not one.get('isSkipped')}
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

        { from: table-map, param, mapList }        one per table map of a migration plan parameter: its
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
        param = next((one for one in plan.param_list if one['id'] == param_id and one['type'] == PARAM_MIG_PLAN), None)
        if not param or not param.get('plan'):
            raise invalid(f'the plan has no migration plan parameter {param_id} bound to a migration plan')
        mig = plan_saved(project, param['plan'])
        side = {'source': _database_param_of(plan, mig.database_of('source'), 'source'), 'target': _database_param_of(plan, mig.database_of('target'), 'target')}
        for key, param_found in side.items():
            if not param_found:
                raise invalid(f'the plan has no database parameter of the {key} of the migration plan {mig.data.get("name") or mig.id}: add it first')
        for map_id in add.get('mapList') or []:
            view = map_view_of(mig, str(map_id))
            if not view:
                raise not_found(f'the migration plan has no table map {map_id}')
            if not view.get('target') or view.get('isSkipped'):
                raise invalid(f'{view.get("name") or map_id} is not migrated by the migration plan: there is nothing to check it against')
            if (view.get('match') or 'guid') == 'pair':
                raise invalid(f'{view.get("name") or map_id}: the rows of an N:N relationship are not checked yet')
            ref = {'from': 'table-map', 'param': param_id, 'map': str(map_id)}
            made.append((id_new(), sides_take(plan, resolver, {'kind': 'row-compare', 'name': '', 'source': {'param': side['source'], 'table': view['source']},
                                                               'target': {'param': side['target'], 'table': view['target']}, 'identify': dict(ref), 'column': dict(ref)})))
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
                source, target = _side_readable(resolver, action['source']), _side_readable(resolver, action['target'])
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
    database parameter, what a form offers of it (plan_take.tables_offered)"""
    plan = CheckPlan(project, pid)
    if not param:
        resolved = plan.resolve()
        return {'tableList': table_describe_list(plan, resolved['resolver'], resolved['actionList'], resolved['tableState'])}
    return tables_offered(plan, param)


def plan_table_get(project, pid: str, table: str, param: str = '', version: Any = None) -> dict:
    """a table of the plan, or one among the definitions of a parameter (plan_take.table_detail)"""
    return table_detail(CheckPlan(project, pid), table, param, version)


def plan_table_add(project, pid: str, param: str, from_said: Optional[dict] = None, logical: str = '', name: str = '', note: str = '') -> dict:
    """a table taken into the plan, assumed to be in a database parameter, copied once from wherever it was
    (plan_take.table_add)"""
    table = table_add(CheckPlan(project, pid), param, from_said, logical, name, note)
    return {**plan_table_get(project, pid, table['id']), 'plan': plan_get(project, pid)}


def plan_table_set(project, pid: str, table: str, patch: dict) -> dict:
    table_set(CheckPlan(project, pid), table, patch)
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_column_set(project, pid: str, table: str, data: dict, column: str = '') -> dict:
    table_column_set(CheckPlan(project, pid), table, data, column)
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_column_remove(project, pid: str, table: str, column: str) -> dict:
    table_column_remove(CheckPlan(project, pid), table, column)
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_version_add(project, pid: str, table: str, note: str = '', is_read: bool = False, is_moved: bool = False) -> dict:
    table_version_add(CheckPlan(project, pid), table, note, is_read, is_moved)
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_use(project, pid: str, table: str, version: Any, action_list: Optional[List[str]] = None, side: str = '') -> dict:
    changed = table_use(CheckPlan(project, pid), table, version, action_list, side)
    return {**plan_get(project, pid), 'changedList': changed}


def plan_table_remove(project, pid: str, table: str) -> dict:
    table_remove(CheckPlan(project, pid), table)
    return plan_get(project, pid)


def plan_choice_copy(project, pid: str, param: str, choice_list: List[str]) -> dict:
    """option sets copied into the plan from the database a parameter is bound to, as read (those a rule
    needs the labels of): assumed to be in that parameter"""
    out = choice_copy(CheckPlan(project, pid), param, choice_list)
    return {**plan_get(project, pid), 'copiedList': out['made'], 'notFoundList': out['missing']}


def plan_table_map_list(project, pid: str, param: str) -> dict:
    """the table maps of a migration plan parameter, each with whether it can be checked"""
    plan = CheckPlan(project, pid)
    mig = plan.resolver().mig_plan(param)
    if not mig:
        raise invalid(f'the plan has no migration plan parameter {param} bound to a migration plan that is there')
    used = {(action.get('column') or {}).get('map') for _, action in plan.action_list() if (action.get('column') or {}).get('param') == param}
    out = []
    for one in map_view_list(mig):
        reason = 'not migrated' if one.get('isSkipped') else 'no target table yet' if not one.get('target') else 'an N:N relationship: not checked yet' if (one.get('match') or 'guid') == 'pair' else ''
        out.append({'id': one['id'], 'name': one.get('name') or '', 'source': one.get('source') or '', 'target': one.get('target') or '', 'match': one.get('match') or 'guid',
                    'columnCount': len(one.get('columnList') or []), 'isUsed': one['id'] in used, 'reason': reason})
    return {'tableMapList': out, 'choiceMapList': [{'key': key, 'name': one.get('name') or key, 'source': (one.get('source') or {}).get('choice'), 'target': (one.get('target') or {}).get('choice')}
                                                   for key, one in mig.choice_map_list()]}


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
    # where a mapping imported from a migration plan came from: its name is an alias of its own
    said_from = data.get('from') or {}
    if said_from.get('param') and said_from.get('key'):
        body['from'] = {'param': str(said_from['param']), 'key': str(said_from['key']), **({'plan': said_from['plan']} if said_from.get('plan') else {})}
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
    mig = resolver.mig_plan(param)
    if not mig:
        raise invalid(f'the plan has no migration plan parameter {param} bound to a migration plan that is there')
    found = dict(mig.choice_map_list()).get(key)
    if found is None:
        raise not_found(f'the migration plan has no option set mapping {key}')
    mig_resolver = mig.resolver()

    def param_of(side: str) -> str:
        database = mig.database_of(side)
        for one in plan.data.get('paramList') or []:
            if one.get('type') == 'database' and one.get('database') == database:
                return str(one['id'])
        name_of = (DatabaseStore(plan.project).folder.find(database) or {}).get('name') or database
        raise invalid(f'the plan is given no database parameter for {name_of}, the {side} of the migration plan: add it first')
    data = {'name': name or found.get('name') or key,
            'source': {'param': param_of('source'), 'choice': (found.get('source') or {}).get('choice')},
            'target': {'param': param_of('target'), 'choice': (found.get('target') or {}).get('choice')},
            'optionList': [{'source': pair.get('source', pair.get('from')), 'target': pair.get('target', pair.get('to'))} for pair in found.get('optionList') or []],
            'onMissing': found.get('onMissing') or 'fail', 'from': {'param': param, 'key': key, 'plan': mig.id}}
    # the two option sets as the migration plan holds them, when this plan has them not
    for side in SIDE_LIST:
        choice = mig_resolver.choice_by(side).get(str(data[side]['choice'] or ''))
        if choice:
            choice_put(plan, resolver, data[side]['param'], choice, {'kind': 'mig-plan', 'plan': mig.id, 'planName': mig.data.get('name') or mig.id, 'time': time_now()})
    taken = {one_key for one_key, _ in plan.choice_map_list()}
    map_id = map_id_of(data['name'])
    while map_id in taken:
        map_id = f'{map_id}-2' if not re.search(r'-\d+$', map_id) else re.sub(r'-(\d+)$', lambda m: f'-{int(m.group(1)) + 1}', map_id)
    return _choice_put(plan, data, map_id, resolver)


def plan_choice_import(project, pid: str, param: str, key: str, name: str = '') -> dict:
    """an option set mapping of a migration plan given to the plan, copied into the plan under a name of
    its own (name: its alias; else the migration plan's name): its two option sets are those of the
    database parameters of the plan standing for the migration plan's two databases, its pairs and what a
    value the mapping lacks does as the migration plan has them; it remembers where it came from (from:
    { param, key, plan })"""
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

        a database parameter     its tables are the plan's already: the option sets their columns use
                                 that the plan lacks, and the scopes of its database it is narrowed by
                                 (plan_take.localize_database)
        a migration plan         every rule and every way rows are found that an action takes from one
                                 of its table maps written into the action, every option set mapping
                                 of it a rule goes through copied into the plan (the rule going through
                                 the copy): the parameter is then used by nothing

    table_list is no longer said (every table is the plan's); a thing named that is not there to copy is
    said (notFoundList)"""
    plan = CheckPlan(project, pid)
    said = next((one for one in plan.param_list if one['id'] == param), None)
    if not said:
        raise not_found(f'the plan has no parameter {param}')
    if said['type'] == PARAM_MIG_PLAN:
        out = _mig_plan_localize(plan, param)
        plan.write(f'what is taken from {param} localized')
        return {**plan_get(project, pid), 'localized': out}
    out = localize_database(plan, param, choice_list, is_scope_taken, tuple(SCOPE_KEY_BY_TYPE.values()))
    return {**plan_get(project, pid), 'localized': out}

def _mig_plan_localize(plan: CheckPlan, param: str) -> dict:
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
            if ref.get('from') == PARAM_MIG_PLAN and ref.get('param') == param and ref.get('key'):
                if ref['key'] not in imported:
                    imported[ref['key']] = _choice_import(plan, resolver, param, ref['key'])['key']
                    out['choiceMapList'].append(imported[ref['key']])
                rule['choice']['map'] = {'from': 'plan', 'key': imported[ref['key']]}
                changed = True
        if changed and one['id'] not in out['actionList']:
            out['actionList'].append(one['id'])
    return out


def _actions_on(plan: CheckPlan, table: str, side: str = '') -> List[Tuple[dict, List[str]]]:
    """the actions reading a table of the plan, each with the sides it is on (PlanDocument.users_on)"""
    return plan.users_on(table, side)


def plan_depend_rebind(project, pid: str, table: str, to: str = '', column: str = '', side: str = '', version: Any = None) -> dict:
    """what an action depends on pointed at another, wherever the plan names it (plan_take.depend_rebind):
    the actions reading a table moved to another table or version of the plan, or every place they name a
    column of it (rules, key, conditions) naming another"""
    changed = depend_rebind(CheckPlan(project, pid), table, to, column, side, version)
    return {**plan_get(project, pid), 'changedList': changed}


def plan_depend_accept(project, pid: str, action: str = '', table: str = '') -> dict:
    """what is found now taken as what is expected: of an action, of the actions reading a table of the
    plan, or of every action of the plan (plan_take.depend_accept)"""
    changed = depend_accept(CheckPlan(project, pid), action, table)
    return {**plan_get(project, pid), 'changedList': changed}


def plan_depend_drop(project, pid: str, table: str, column: str, side: str = '') -> dict:
    """the rules naming a column of a table of the plan taken out of every action reading it; a key or a
    condition naming it is changed in its own form (plan_take.depend_drop)"""
    changed = depend_drop(CheckPlan(project, pid), table, column, side)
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
