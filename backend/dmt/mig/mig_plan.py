"""The migration plan (doc/dmt_core_mig_plan.md): **what should happen between a source and a target
database, and how it happens, as one document kept in versions** (dmt/plan/plan_document.py). It took the
place of the migration schema and of the plan derived from it: what a person writes (the tables, the
table maps, the option set mappings, the manual steps, the options) is the plan; what an execution runs
(operator nodes and actions with dependencies: dmt/mig/mig_compile.py) is computed from it whenever it is
read, and frozen by the execution made from it.

    {id}             mig-plan          the plan as saved, a version per save as a new version
    {id}.draft       mig-plan-draft    what is changed and not saved yet
    {id}.scope.{s}   scope             a scope of the plan's own (dmt/scope), kept beside its versions

    { format, name, description, note, timeCreated,
      paramList:    [{ id: source | target, type: database, database | None, tableScope?, choiceScope? }]
      tableList:    the plan's own tables (dmt/plan/plan_table.py), each assumed to be in source or target
      choiceList:   the option sets their columns use, copied with them
      tableMapList: [table map] (dmt/mig/mig_map.py): a table of the source written into one of the target
      choiceMapList:[{ key, name, source: { param, choice }, target: { param, choice }, optionList, onMissing }]
      manualList:   [{ id, label, text, place: before | after }]: steps done by hand
      option:       { rangeCount, pageSize, maxConcurrency, retryMax, abnormal, stateSeparate, bypassPlugin } }

**It depends on what it names, by name** (doc/dmt_core_principle.md#the-model): its two parameters are
bound to databases and rebound at any time; a table map names tables of the plan and the versions it
reads, and expects what it names of them (expect). **What is not found as expected is an abnormality**: a
map whose table is gone is left out, an entry whose column is gone is left out, the rest compiled; what
the plan says wrongly itself is an error and keeps it from running.

Start reading at MapResolver.map_resolve; MigPlan (the document) and the calls of the apis follow.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Set, Tuple

from dmt.core.error import conflict, invalid, not_found
from dmt.core.isolation import folder_for, references_of
from dmt.core.resource import DatabaseStore, folder_describe
from dmt.etl import step_list_column_list
from dmt.mig.mig_compile import manual_check, option_resolve, plan_compile
from dmt.mig.mig_map import (PROCESS_LIST, map_check, map_column_drop, map_column_rename, map_key_of, map_names, map_propose, process_count_of)
from dmt.plan.plan_choice import ON_MISSING_LIST, choice_map_build, map_id_of, option_problem_list
from dmt.plan.plan_depend import SIDE_LIST, abnormal, abnormality_group_list, expect_update_of
from dmt.plan.plan_document import PlanDocument, plan_record_sorted
from dmt.plan.plan_document import plan_move as plan_document_move
from dmt.plan.plan_resolve import TableResolver
from dmt.plan.plan_table import choice_used_of, table_clean, table_label, version_get, version_latest
from dmt.plan.plan_take import (choice_copy, depend_accept, depend_drop, depend_rebind, localize_database, side_definition, sides_take, table_add, table_by_id_of,
                                table_by_side_of, table_column_remove, table_column_set, table_describe_list, table_detail, table_remove, table_set, table_use,
                                table_version_add, tables_offered)
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, SYSTEM_COLUMN_REASON, SchemaIndex, type_compatible
from dmt.scope.scope_group import group_id_list_resolve
from dmt.scope.scope_set import scope_ref_check
from dmt.scope.scope_store import ScopeStore
from dmt.util.fileio import hash_data
from dmt.util.ids import id_new, name_default, time_now

KIND_PLAN = 'mig-plan'
KIND_DRAFT = 'mig-plan-draft'
PLAN_FORMAT = 'dmt.mig-plan/2'
DRAFT_FORMAT = 'dmt.mig-plan-draft/1'
FROZEN_FORMAT = 'dmt.mig-plan-frozen/1'
ROOT_PATH = '/mig-plan'
SCOPE_KEY_BY_TYPE = {'table': 'tableScope', 'choice': 'choiceScope'}


def plan_path(pid: str, *part: str) -> str:
    return '/'.join([f'{ROOT_PATH}/{pid}', *part])


def document_of(data: Any) -> dict:
    """a plan as one document, its parts in their places (what is compared to say whether it changed)"""
    data = data if isinstance(data, dict) else {}
    return {'format': PLAN_FORMAT, 'name': str(data.get('name') or ''), 'description': str(data.get('description') or ''), 'note': str(data.get('note') or ''),
            'paramList': [dict(one) for one in data.get('paramList') or [] if isinstance(one, dict) and one.get('id') in SIDE_LIST],
            'tableList': [one for one in (table_clean(table) for table in data.get('tableList') or []) if one],
            'choiceList': sorted((dict(one) for one in data.get('choiceList') or [] if isinstance(one, dict) and one.get('name')), key=lambda one: (str(one.get('param') or ''), one['name'])),
            'tableMapList': [{key: value for key, value in one.items() if value is not None} for one in data.get('tableMapList') or [] if isinstance(one, dict) and one.get('id')],
            'choiceMapList': sorted((dict(one) for one in data.get('choiceMapList') or [] if isinstance(one, dict) and one.get('key')), key=lambda one: one['key']),
            'manualList': [dict(one) for one in data.get('manualList') or [] if isinstance(one, dict)],
            'option': dict(data.get('option') or {}), 'timeCreated': data.get('timeCreated')}


# ---------- resolving: every name followed, every map held against what it reads

class MapResolver(TableResolver):
    """a migration plan against what it is given (dmt/plan/plan_resolve.py): its two database parameters,
    its own tables, what each table map expects of them; then compiled (mig_compile.plan_compile)"""

    WHO = 'map'
    WHO_WORD = 'table map'

    def __init__(self, project, param_list: List[dict], table_list: Optional[List[dict]] = None, choice_list: Optional[List[dict]] = None,
                 choice_map_by_key: Optional[Dict[str, dict]] = None, option: Optional[dict] = None):
        super().__init__(project, param_list, table_list, choice_list)
        self.choice_map_by_key = dict(choice_map_by_key or {})
        self.option = option or {}

    def map_label(self, table_map: dict) -> str:
        """a map without a name of its own, as it is called: its two tables"""
        def side_name(side: str) -> str:
            ref = table_map.get(side) or {}
            table = self.tables.get(str(ref.get('table') or ''))
            if table:
                return table_label(table, version_get(table, ref.get('version')))
            expected = ((table_map.get('expect') or {}).get(side) or {}).get('table') or {}
            return str(expected.get('name') or expected.get('logical') or ref.get('table') or '?')
        return f'{side_name("source")} → {side_name("target")}' if table_map.get('target') else side_name('source')

    def target_index(self) -> SchemaIndex:
        """the tables of the target parameter (the plan's over its database as read) with the N:N
        relationships known of them: what a lookup and an association refer to"""
        found = self.definition('target')
        schema = dict((found or {}).get('schema') or {})
        rel_by = {rel['intersect']: rel for rel in schema.get('relationshipManyToManyList') or [] if rel.get('intersect')}
        for table in self.tables.of_param('target'):
            definition = version_latest(table)['definition']
            if definition.get('relationship'):
                rel_by[definition['logical']] = {**definition['relationship'], 'intersect': definition['logical']}
        return SchemaIndex({'tableList': schema.get('tableList') or [], 'choiceList': schema.get('choiceList') or [], 'relationshipManyToManyList': list(rel_by.values())})

    def map_resolve(self, mid: str, table_map: dict) -> Tuple[str, Optional[dict]]:
        """A map held against what it reads: (its state, what is compiled of it). State: ready (compiled),
        skipped (not migrated, a person said so), undecided (no target table chosen yet), left-out (what it
        needs is not there: self.left_out_why). Its entries whose columns are gone are left out, the rest
        compiled; what it says wrongly is an error of the plan"""
        name = table_map.get('name') or ''
        self.left_out_why = ''
        abnormal_before = len(self.abnormal_list)
        self._now = {'id': mid, 'name': name or self.map_label(table_map), 'expect': table_map.get('expect') or {}, 'effect': 'action'}
        where = f'table map {self._now["name"]}'
        found_source = self.table_side(table_map.get('source'), 'source', where)
        if not found_source:
            self._left_out(abnormal_before)
            return 'left-out', None
        source, source_table = found_source
        if table_map.get('isSkipped'):
            self.problem('note', where, 'not migrated (移管対象外)' + (f': {table_map["reason"]}' if table_map.get('reason') else ''))
            return 'skipped', None
        if not table_map.get('target'):
            self.problem('warning', where, 'no target table chosen yet: the table is not migrated')
            return 'undecided', None
        found_target = self.table_side(table_map['target'], 'target', where)
        if not found_target:
            self._left_out(abnormal_before)
            return 'left-out', None
        target, target_table = found_target
        param_of = {'source': source['param'], 'target': target['param']}
        table_of = {'source': source_table, 'target': target_table}
        self._now['logical'] = {'source': source_table.get('logical'), 'target': target_table.get('logical')}
        self._now['tableId'] = {'source': source['tableId'], 'target': target['tableId']}
        self._expect_check(table_map, table_of, param_of, where)
        source_column = {one['logical']: one for one in source_table.get('columnList') or []}
        target_column = {one['logical']: one for one in target_table.get('columnList') or []}
        source_choice, target_choice = self.choice_by(source['param']), self.choice_by(target['param'])
        kept: List[dict] = []
        left: List[dict] = []
        fed: Set[str] = set()
        self._now['effect'] = 'rule'
        for entry in table_map.get('columnList') or []:
            process = entry.get('process') or 'undecided'
            label = entry.get('source') or entry.get('target')
            at = f'{where} · {label}'
            if process in ('skip', 'undecided'):
                if entry.get('source') and entry['source'] not in source_column:
                    self._missing('column-missing', label, f'the source table has no column {entry["source"]}', side='source', column=entry['source'], isIgnored=True)
                if process == 'undecided':
                    self.problem('warning', at, 'not decided: left out until a process is chosen')
                kept.append(entry)
                continue
            if not entry.get('target'):
                self.problem('error', at, f'a column of process {process} names its target column')
                continue
            missing = []
            for name in ([entry['source']] if entry.get('source') else []) + step_list_column_list(entry.get('stepList')):
                if name not in source_column:
                    missing.append(name)
                    self._missing('column-missing', label, f'the source table has no column {name}: the column is not migrated', side='source', column=name)
            if entry['target'] not in target_column:
                missing.append(entry['target'])
                self._missing('column-missing', label, f'the target table has no column {entry["target"]}: the column is not migrated', side='target', column=entry['target'])
            if missing:
                left.append({'column': label, 'process': process, 'reason': self.abnormal_list[-1]['message']})
                continue
            scol, tcol = source_column.get(entry.get('source') or ''), target_column[entry['target']]
            fed.add(entry['target'])
            if scol and process == 'copy' and not entry.get('stepList') and not type_compatible(scol.get('type'), tcol.get('type')):
                self.problem('warning', at, f'{scol.get("type")} into {tcol.get("type")}: check the value fits')
            if scol and process == 'copy' and scol.get('maxLength') and tcol.get('maxLength') and scol['maxLength'] > tcol['maxLength'] \
                    and not any(step.get('op') in ('truncate', 'check-length') for step in entry.get('stepList') or []):
                self.problem('warning', at, f'the source holds up to {scol["maxLength"]} characters, the target {tcol["maxLength"]}: add truncate or check-length')
            if process == 'choice':
                if entry.get('choiceMap'):
                    if entry['choiceMap'] not in self.choice_map_by_key:
                        self.problem('error', at, f'the plan has no option set mapping {entry["choiceMap"]}')
                        continue
                elif entry.get('choiceMapInline') is not None:
                    for one in option_problem_list(entry['choiceMapInline'], source_choice.get((scol or {}).get('choice') or ''), target_choice.get(tcol.get('choice') or '')):
                        self.problem(one['level'], at, one['message'])
                else:
                    self.problem('error', at, 'a column of process choice names an option set mapping, or has one of its own')
                    continue
            kept.append(entry)
        self._now['effect'] = 'action'
        match = table_map.get('match') or 'guid'
        if match == 'key':
            if not table_map.get('matchColumnList'):
                self.problem('error', where, 'a table found by key names its match columns')
            for one in table_map.get('matchColumnList') or []:
                if one.get('source') not in source_column:
                    self._missing('column-missing', 'match key', f'the match column {one.get("source")} is not a column of the source table: rows cannot be found', side='source', column=one.get('source'), use='key')
                if one.get('target') not in target_column:
                    self._missing('column-missing', 'match key', f'the match column {one.get("target")} is not a column of the target table: rows cannot be found', side='target', column=one.get('target'), use='key')
        is_written = not (match == 'key' and (table_map.get('write') or 'none') == 'none') and match != 'pair'
        for column in target_table.get('columnList') or []:
            if is_written and column.get('isRequired') and column['logical'] not in fed and column['logical'] != target_table.get('primaryId') \
                    and column.get('isValidForCreate', True) and column['logical'] not in SYSTEM_COLUMN_REASON and column['logical'] not in ('ownerid', 'statecode', 'statuscode'):
                self.problem('warning', where, f'the target column {column["logical"]} is required and fed by nothing')
        if self._is_action_left_out(abnormal_before):
            self._left_out(abnormal_before)
            return 'left-out', None
        return 'ready', {'key': mid, 'name': self._now['name'], 'source': source_table, 'target': target_table, 'sourceInfo': source, 'targetInfo': target,
                         'match': match, 'write': table_map.get('write'), 'matchColumnList': list(table_map.get('matchColumnList') or []), 'columnList': kept, 'leftList': left}

    def choice_map_check(self, choice_map_list: List[Tuple[str, dict]]) -> None:
        """the plan's own option set mappings against the option sets they name: a mapping is value to
        value, so an option set not defined is said and the mapping still works"""
        for key, one in choice_map_list:
            where = f'option set mapping {one.get("name") or key}'
            found = {}
            for side in SIDE_LIST:
                said = one.get(side) or {}
                found[side] = self.choice_by(str(said.get('param') or side)).get(str(said.get('choice') or ''))
                if not found[side]:
                    self.abnormal_add(abnormal('choice-missing', 'none', f'the option set {said.get("choice")} of the {side} is not defined in the plan: the mapping {one.get("name") or key} still maps its values',
                                               param=said.get('param') or side, choice=said.get('choice'), choiceMap=key), where)
            for problem in option_problem_list(one, found['source'], found['target']):
                self.problem(problem['level'], where, problem['message'])


# ---------- the plan as a document

class MigPlan(PlanDocument):
    """A migration plan, read as a person works on it (dmt/plan/plan_document.py): its changes not saved yet
    over the version checked out; with version, that version alone. What reads its tables are its table
    maps"""

    KIND = KIND_PLAN
    KIND_DRAFT = KIND_DRAFT
    DRAFT_FORMAT = DRAFT_FORMAT
    WORD = 'migration plan'
    USER_KEY = 'tableMapList'
    WHO = 'map'
    WHO_WORD = 'table map'
    # a map need not name its target yet: not decided
    TARGET_OPTIONAL = True

    def document_of(self, data: Any) -> dict:
        return document_of(data)

    def path(self, *part: str) -> str:
        return plan_path(self.id, *part)

    # ----- what it is made of
    def map_list(self) -> List[dict]:
        return self.user_list()

    def choice_map_list(self) -> List[Tuple[str, dict]]:
        return [(one['key'], {key: value for key, value in one.items() if key != 'key'}) for one in self.data.get('choiceMapList') or []]

    def option(self) -> dict:
        return option_resolve(self.project, self.data.get('option'))

    def manual_list(self) -> List[dict]:
        return manual_check(self.data.get('manualList'))

    def database_of(self, side: str) -> str:
        return str((next((one for one in self.param_list if one.get('id') == side), None) or {}).get('database') or '')

    def resolver(self) -> MapResolver:
        return MapResolver(self.project, self.param_list, self.table_list, self.data.get('choiceList') or [], dict(self.choice_map_list()), self.option())

    # ----- what reads its tables: its table maps (dmt/plan/plan_document.py)
    def user_names(self, user: dict) -> Dict[str, Dict[str, Set[str]]]:
        return map_names(user)

    def user_column_rename(self, user: dict, side: str, before: str, after: str) -> dict:
        return map_column_rename(user, side, before, after)

    def user_column_drop(self, user: dict, side: str, column: str) -> dict:
        return map_column_drop(user, side, column)

    def user_write(self, uid: str, user: dict, resolver=None, is_accepted: bool = False) -> dict:
        return map_write(self, uid, user, resolver, is_accepted)

    def user_label(self, user: dict, resolver) -> str:
        return user.get('name') or resolver.map_label(user)

    # ----- resolved, compiled
    def resolve(self) -> dict:
        """every map resolved once and the plan compiled: { resolver, paramList, mapList (as the page
        reads them), userList, tableState, compiled }"""
        resolver = self.resolver()
        param_list = resolver.param_describe_list()
        map_out, ready = [], []
        for one in self.map_list():
            before, abnormal_before = len(resolver.problem_list), len(resolver.abnormal_list)
            state, resolved = resolver.map_resolve(one['id'], one)
            unreachable = next((resolver.param_unrunnable[side] for side in SIDE_LIST if side in resolver.param_unrunnable), '') if state == 'ready' else ''
            if resolved:
                ready.append(resolved)
            map_out.append({**one, 'tableBySide': table_by_side_of(resolver, one), 'state': state, 'isLeftOut': state == 'left-out', 'leftOutWhy': resolver.left_out_why if state == 'left-out' else '',
                            'isRunnable': state == 'ready' and not unreachable, 'unreachableWhy': unreachable, 'count': process_count_of(one),
                            'leftColumnList': (resolved or {}).get('leftList') or [], 'problemList': resolver.problem_list[before:], 'dependCount': len(resolver.abnormal_list) - abnormal_before})
        resolver.choice_map_check(self.choice_map_list())
        map_by_table: Dict[str, List[Tuple[str, str]]] = {}
        for one in map_out:
            for side in SIDE_LIST:
                table_id = str((one.get(side) or {}).get('table') or '')
                if table_id:
                    map_by_table.setdefault(table_id, []).append((one['id'], self.user_label(one, resolver)))
        table_state = resolver.table_state_check(map_by_table)
        compiled = plan_compile(ready, resolver.target_index(), dict(self.choice_map_list()), resolver.option, self.manual_list(),
                                lambda level, where, message: resolver.problem(level, where, message))
        compiled['source'] = {'database': self.database_of('source')}
        compiled['target'] = {'database': self.database_of('target')}
        return {'resolver': resolver, 'paramList': param_list, 'mapList': map_out, 'userList': map_out, 'tableState': table_state, 'compiled': compiled}

    def describe(self, is_detailed: bool = False, resolved: Optional[dict] = None) -> dict:
        map_list = self.map_list()
        count = {process: 0 for process in PROCESS_LIST}
        for one in map_list:
            for process, value in process_count_of(one).items():
                count[process] += value
        side = {}
        databases = DatabaseStore(self.project)
        for one in SIDE_LIST:
            database_id = self.database_of(one)
            side[one] = {'database': database_id or None, 'name': ((databases.folder.find(database_id) or {}).get('name') or database_id) if database_id else ''}
        out = {'id': self.id, 'name': self.data.get('name') or self.id, 'description': self.data.get('description') or '', 'note': self.data.get('note') or '',
               **folder_describe(self.partition), 'timeCreated': self.data.get('timeCreated'), 'paramList': self.param_list, **side,
               'tableMapCount': len(map_list), 'tableSkippedCount': sum(1 for one in map_list if one.get('isSkipped')), 'choiceMapCount': len(self.data.get('choiceMapList') or []),
               'tableCount': len(self.table_list), 'manualCount': len(self.data.get('manualList') or []), 'columnCountByProcess': count, 'version': self.version_info()}
        if not is_detailed:
            return out
        found = resolved or self.resolve()
        resolver = found['resolver']
        compiled = found['compiled']
        out['paramList'] = found['paramList']
        out['option'] = compiled['option']
        out['optionSaid'] = dict(self.data.get('option') or {})
        out['manualList'] = self.manual_list()
        out['tableMapList'] = found['mapList']
        out['choiceMapList'] = [{'key': key, **one} for key, one in self.choice_map_list()]
        store = ScopeStore(self.project, self.id)
        out['scopeList'] = [store.describe(scope) for scope in store.list()]
        out['problemList'] = resolver.problem_list
        out['dependList'] = abnormality_group_list(resolver.abnormal_list, who='map')
        out['compiled'] = compiled
        out['actionCount'] = len(compiled['actionList'])
        out['isRunnable'] = resolver.error_count == 0 and bool(compiled['actionList']) and any(one['isRunnable'] for one in found['mapList'])
        out['runnableWhy'] = _runnable_why(resolver, found['mapList'], compiled)
        out['revision'] = hash_data([document_of(self.data), [one.get('reading', {}).get('hash') for one in found['paramList']]])
        out['tableList'] = table_describe_list(self, resolver, found['mapList'], found['tableState'])
        out['tableById'] = table_by_id_of(resolver)
        out['sideView'] = _side_view(self, resolver, found['mapList'])
        used_by_param: Dict[str, set] = {}
        for table in self.table_list:
            for number in set(resolver.table_used.get(table['id']) or {}) | {version_latest(table)['number']}:
                version = version_get(table, number)
                used_by_param.setdefault(table['param'], set()).update(choice_used_of(version['definition'] if version else None))
        out['choiceByParam'] = {param_id: {name: choice for name, choice in resolver.choice_by(param_id).items() if name in used} for param_id, used in used_by_param.items()}
        for one in out['choiceMapList']:
            for side_id in SIDE_LIST:
                param_id, name = str((one.get(side_id) or {}).get('param') or side_id), str((one.get(side_id) or {}).get('choice') or '')
                choice = resolver.choice_by(param_id).get(name) if name else None
                if choice:
                    out['choiceByParam'].setdefault(param_id, {})[name] = choice
        return out


def _runnable_why(resolver: MapResolver, map_list: List[dict], compiled: dict) -> str:
    """why the plan cannot be executed, in a sentence; '' when it can"""
    if resolver.error_count:
        first = next(one for one in resolver.problem_list if one['level'] == 'error')
        return f'{first["where"]}: {first["message"]}' + (f' (and {resolver.error_count - 1} more errors)' if resolver.error_count > 1 else '')
    if not compiled['actionList'] or not any(one['isRunnable'] for one in map_list):
        unreachable = next((one['unreachableWhy'] for one in map_list if one.get('unreachableWhy')), '')
        return unreachable or 'no table map of the plan is migrated: add a table map with its target table'
    return ''


def _side_view(plan: MigPlan, resolver: MapResolver, map_list: List[dict]) -> dict:
    """each side as its scenes draw it: { database, name, tableList (the version each map reads, the
    latest of the rest), choiceList, relationshipManyToManyList }"""
    out = {}
    for side in SIDE_LIST:
        wanted: Dict[str, int] = {}
        for one in map_list:
            ref = one.get(side) or {}
            table = resolver.tables.get(str(ref.get('table') or ''))
            if table and table['param'] == side:
                wanted[table['id']] = int(ref.get('version') or 1)
        table_list, rel_list = [], []
        for table in resolver.tables.of_param(side):
            version = version_get(table, wanted.get(table['id'])) or version_latest(table)
            definition = {**version['definition'], 'tableId': table['id'], 'version': version['number']}
            table_list.append(definition)
            if definition.get('relationship'):
                rel_list.append({**definition['relationship'], 'intersect': definition['logical']})
        database_id = plan.database_of(side)
        out[side] = {'database': database_id or None, 'name': (DatabaseStore(plan.project).folder.find(database_id) or {}).get('name') if database_id else '',
                     'tableList': table_list, 'choiceList': resolver.choice_list_of(side), 'relationshipManyToManyList': rel_list}
    return out


def _relationship_keep(plan: MigPlan, resolver: MapResolver) -> None:
    """an intersect table taken into the plan keeps the N:N relationship its database as read says of it
    (what an association is written by), as a reading says it: once, on the version that lacks it"""
    for table in plan.data.get('tableList') or []:
        definition = version_latest(table)['definition']
        if not definition.get('isIntersect') or definition.get('relationship'):
            continue
        external = resolver.external(table['param'])
        rel = next((one for one in ((external or {}).get('schema') or {}).get('relationshipManyToManyList') or [] if one.get('intersect') == definition.get('logical')), None)
        if rel:
            definition['relationship'] = {key: value for key, value in rel.items() if key != 'intersect'}


# ---------- the plan as the apis answer it

def plan_list(project) -> List[dict]:
    """the plans in the order a person gave them (plan_move): by data folder, by rank, those never moved
    after them in the order they were made"""
    out = []
    for record in plan_record_sorted(project.workspace, KIND_PLAN):
        try:
            out.append({**MigPlan(project, record['key']).describe(), 'rank': record['rank']})
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error), 'rank': record['rank'], **folder_describe(record.get('partition'))})
    return out


def plan_move(project, pid: str, before: str = '', after: str = '') -> dict:
    """a plan put right before one (before), right after one (after), or last, among the plans of its
    data folder (doc/dmt_core.md#the-order-of-a-list): its rank, kept beside its versions"""
    return plan_document_move(project, MigPlan, pid, before, after)


def plan_get(project, pid: str, version: str = '') -> dict:
    return MigPlan(project, pid, version).describe(is_detailed=True)


def plan_document_of(project, pid: str) -> dict:
    """the plan as a person works on it now: for another module reading what it names (dmt/scope)"""
    try:
        return MigPlan(project, pid).data
    except Exception:
        return {}


def plan_saved(project, pid: str) -> MigPlan:
    """the plan as saved (its head version), whatever is changed and not saved: what another resource
    depending on it reads (a check plan taking its rules from its table maps)"""
    plan = MigPlan(project, pid)
    return MigPlan(project, pid, plan.head) if plan.is_dirty and plan.head else plan


def plan_save(project, pid: str, is_new_version: bool = False, note: str = '') -> dict:
    MigPlan(project, pid).save(is_new_version, note)
    return plan_get(project, pid)


def plan_discard(project, pid: str) -> dict:
    MigPlan(project, pid).discard()
    return plan_get(project, pid)


def plan_version_list(project, pid: str) -> dict:
    plan = MigPlan(project, pid)
    return {'versionList': list(reversed(plan.version_list())), 'version': plan.version_info()}


def plan_version_checkout(project, pid: str, version: str, is_discarded: bool = False) -> dict:
    MigPlan(project, pid).checkout(version, is_discarded)
    return plan_get(project, pid)


# ----- parameters

def param_check(project, param: dict, plan_id: str = '') -> dict:
    """a parameter as it may be written: source or target, a database it is bound to (or none), the
    scopes of its tables and option sets of concern"""
    pid = str((param or {}).get('id') or '')
    if pid not in SIDE_LIST:
        raise invalid(f'a parameter of a migration plan is one of {list(SIDE_LIST)}')
    database = DatabaseStore(project).get(str(param['database'])) if param.get('database') else None
    out: Dict[str, Any] = {'id': pid, 'type': 'database', 'database': database['id'] if database else None}
    for scope_type, key in SCOPE_KEY_BY_TYPE.items():
        ref = scope_ref_check(param.get(key), scope_type)
        if ref and ref.get('scope'):
            holder = ref.get('holder') or (database or {}).get('id') or plan_id
            if not holder:
                raise invalid(f'the {key} of a parameter names the holder of its scope')
            scope = ScopeStore(project, holder).get(ref['scope'], scope_type)
            group_list = group_id_list_resolve(scope, ref.get('groupList'))
            ref = {'holder': holder, 'scope': ref['scope'], **({'groupList': group_list} if group_list else {})}
        if ref:
            out[key] = ref
    return out


def plan_param_set(project, pid: str, param: dict) -> dict:
    """a parameter bound anew: to another database (or none), its scopes of concern; the plan's tables
    assumed to be in it stay as they are, held against the database bound now"""
    plan = MigPlan(project, pid)
    checked = param_check(project, param, pid)
    plan.data['paramList'] = [one for one in plan.param_list if one['id'] != checked['id']] + [checked]
    plan.data['paramList'].sort(key=lambda one: SIDE_LIST.index(one['id']))
    plan.write(f'parameter {checked["id"]}')
    return plan_get(project, pid)


# ----- made, changed, removed

def _table_list_default(resolver: MapResolver) -> List[str]:
    """the source tables a plan made without a list starts with: those of concern of the source when a
    scope says which; else the custom tables of the source found by name in the target; else every
    custom table"""
    reading = resolver.reading('source')
    if not reading:
        return []
    concern = reading.get('concern') or {}
    table_list = [one for one in reading['schema'].get('tableList') or []]
    if concern.get('tableScope') and not concern['tableScope'].get('isMissing'):
        return sorted(one['logical'] for one in table_list)
    custom = [one['logical'] for one in table_list if one.get('isCustom') and not one.get('isIntersect')]
    target = resolver.index('target')
    both = [logical for logical in custom if target and target.table(logical)]
    return sorted(both or custom)


def plan_create(project, source: str = '', target: str = '', name: str = '', description: str = '', table_list: Optional[List[str]] = None,
                param_list: Optional[List[dict]] = None, is_proposed: bool = True) -> dict:
    """A migration plan made at once, its first version: its two databases as parameters (source, target;
    the same one may be both, or none yet), and a table map for each table of the source named (none
    named: those of concern of the source, else its custom tables found by name in the target), each
    proposed from the names (is_proposed) and its tables copied into the plan. It lies in the data folder
    of what it names (doc/dmt_core.md#example-data-is-isolated)"""
    said = {one.get('id'): one for one in param_list or []}
    checked = [param_check(project, {**(said.get(side) or {}), 'id': side, 'database': (said.get(side) or {}).get('database') or (source if side == 'source' else target) or None})
               for side in SIDE_LIST]
    name = (name or '').strip() or name_default('Migration plan', [one.get('name') for one in plan_list(project)])
    partition = folder_for(project, references_of(KIND_PLAN, {'paramList': checked}), f'the migration plan {name}')
    pid = id_new()
    data = document_of({'name': name, 'description': description or '', 'paramList': checked, 'timeCreated': time_now()})
    plan = MigPlan.of_new(project, pid, partition, data)
    resolver = plan.resolver()
    wanted = list(dict.fromkeys(table_list)) if table_list is not None else _table_list_default(resolver)
    if wanted:
        _map_add(plan, {'tableList': wanted, 'isProposed': is_proposed}, resolver)
    project.workspace.put(KIND_PLAN, pid, document_of(plan.data), partition=partition, lang='json', name=name, path_list=[plan_path(pid)], note='made')
    return plan_get(project, pid)


def plan_update(project, pid: str, patch: dict) -> dict:
    """its name, description, note; its options (option); its manual steps (manualList); the order of its
    table maps (mapIdList)"""
    plan = MigPlan(project, pid)
    for key in ('name', 'description', 'note'):
        if patch.get(key) is not None:
            plan.data[key] = str(patch[key])
    if not str(plan.data.get('name') or '').strip():
        raise invalid('a migration plan has a name')
    if patch.get('option') is not None:
        option_resolve(project, patch['option'])
        plan.data['option'] = {key: value for key, value in patch['option'].items() if value not in (None, '')}
    if patch.get('manualList') is not None:
        plan.data['manualList'] = manual_check(patch['manualList'])
    if patch.get('mapIdList') is not None:
        by_id = {one['id']: one for one in plan.data['tableMapList']}
        order = [mid for mid in patch['mapIdList'] if mid in by_id]
        plan.data['tableMapList'] = [by_id[mid] for mid in order] + [one for one in plan.data['tableMapList'] if one['id'] not in set(order)]
    plan.write()
    return plan_get(project, pid)


def plan_remove(project, pid: str) -> List[str]:
    MigPlan(project, pid)
    return project.workspace.remove_prefix(pid + '.') + [project.workspace.remove(pid) or pid]


# ----- the tables of the plan (dmt/plan/plan_take.py)

def plan_table_list(project, pid: str, param: str = '') -> dict:
    plan = MigPlan(project, pid)
    if not param:
        resolved = plan.resolve()
        return {'tableList': table_describe_list(plan, resolved['resolver'], resolved['mapList'], resolved['tableState'])}
    return tables_offered(plan, param)


def plan_table_get(project, pid: str, table: str, param: str = '', version: Any = None) -> dict:
    return table_detail(MigPlan(project, pid), table, param, version)


def plan_table_add(project, pid: str, param: str, from_said: Optional[dict] = None, logical: str = '', name: str = '', note: str = '') -> dict:
    plan = MigPlan(project, pid)
    table = table_add(plan, param, from_said, logical, name, note)
    _relationship_keep(plan, plan.resolver())
    plan.write('relationships kept')
    return {**plan_table_get(project, pid, table['id']), 'plan': plan_get(project, pid)}


def plan_table_set(project, pid: str, table: str, patch: dict) -> dict:
    table_set(MigPlan(project, pid), table, patch)
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_column_set(project, pid: str, table: str, data: dict, column: str = '') -> dict:
    table_column_set(MigPlan(project, pid), table, data, column)
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_column_remove(project, pid: str, table: str, column: str) -> dict:
    table_column_remove(MigPlan(project, pid), table, column)
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_version_add(project, pid: str, table: str, note: str = '', is_read: bool = False, is_moved: bool = False) -> dict:
    table_version_add(MigPlan(project, pid), table, note, is_read, is_moved)
    return {**plan_table_get(project, pid, table), 'plan': plan_get(project, pid)}


def plan_table_use(project, pid: str, table: str, version: Any, map_list: Optional[List[str]] = None, side: str = '') -> dict:
    changed = table_use(MigPlan(project, pid), table, version, map_list, side)
    return {**plan_get(project, pid), 'changedList': changed}


def plan_table_remove(project, pid: str, table: str) -> dict:
    table_remove(MigPlan(project, pid), table)
    return plan_get(project, pid)


def plan_choice_copy(project, pid: str, param: str, choice_list: List[str]) -> dict:
    out = choice_copy(MigPlan(project, pid), param, choice_list)
    return {**plan_get(project, pid), 'copiedList': out['made'], 'notFoundList': out['missing']}


# ----- table maps

def map_write(plan: MigPlan, mid: str, table_map: dict, resolver: Optional[MapResolver] = None, is_accepted: bool = False) -> dict:
    """a table map put into the plan (replacing the one of its id, else last): its sides tables of the
    plan (what it names to take taken into it), and what it expects of what it reads written by the plan:
    what it named before keeps what was expected of it, whatever table or version it reads now"""
    resolver = resolver or plan.resolver()
    before = plan.user_find(mid)
    table_map = sides_take(plan, resolver, table_map)
    _relationship_keep(plan, resolver)
    table_by = {side: side_definition(resolver, table_map.get(side)) if table_map.get(side) else None for side in SIDE_LIST}
    written = {'id': mid, **{key: value for key, value in table_map.items() if key not in ('id', 'expect', 'tableBySide') and value is not None}}
    written['expect'] = expect_update_of((before or table_map).get('expect'), map_names(written), table_by, is_accepted)
    if before:
        plan.data['tableMapList'] = [written if one['id'] == mid else one for one in plan.data['tableMapList']]
    else:
        plan.data['tableMapList'] = [*plan.data.get('tableMapList', []), written]
    return written


def _target_of(resolver: MapResolver, logical: str) -> Optional[dict]:
    """the side of a map reading the table of a logical name in the target: one of the plan, else one of
    the target as read to take; None when the target has none of that name"""
    own = resolver.tables.find('target', logical)
    if own:
        return {'table': own['id']}
    index = resolver.index('target')
    return {'param': 'target', 'table': logical} if index and index.table(logical) else None


def _map_propose_into(plan: MigPlan, resolver: MapResolver, table_map: dict) -> dict:
    """a map whose sides are tables of the plan, its columns proposed from the names (map_propose): the
    mappings of option sets it needs made in the plan"""
    source = side_definition(resolver, table_map.get('source'))
    target = side_definition(resolver, table_map.get('target')) if table_map.get('target') else None
    if not source:
        return table_map
    by_source = {(one.get('source') or {}).get('choice'): key for key, one in plan.choice_map_list()}
    made: Dict[str, dict] = {}
    proposed = map_propose(source, target, resolver.choice_by('source'), resolver.choice_by('target'), by_source, made, {'source': 'source', 'target': 'target'})
    for key, one in made.items():
        if not any(each.get('key') == key for each in plan.data.get('choiceMapList') or []):
            plan.data.setdefault('choiceMapList', []).append({'key': key, **one})
    resolver.choice_map_by_key = dict(plan.choice_map_list())
    return {**table_map, **proposed}


def _map_add(plan: MigPlan, add: dict, resolver: Optional[MapResolver] = None) -> List[str]:
    resolver = resolver or plan.resolver()
    taken = {one['id'] for one in plan.map_list()}
    made: List[str] = []
    is_proposed = add.get('isProposed', True) is not False
    if add.get('map'):
        one = map_check(add['map'])
        mid = map_key_of(str(one['source'].get('table') or 'map'), taken)
        made.append(map_write(plan, mid, one, resolver)['id'])
        return made
    if add.get('tableList') is not None:
        pair_list = []
        for logical in add['tableList']:
            target = _target_of(resolver, str(logical))
            pair_list.append({'source': {'param': 'source', 'table': str(logical)}, **({'target': target} if target else {})})
    else:
        pair_list = add.get('pairList') if add.get('pairList') is not None else [{'source': add.get('source'), 'target': add.get('target')}]
    if not isinstance(pair_list, list) or not pair_list:
        raise invalid('table maps are added for tables of the source (tableList: [logical]), or for pairs of tables (pairList: [{ source, target? }])')
    for pair in pair_list:
        one = map_check({'source': (pair or {}).get('source'), **({'target': pair['target']} if (pair or {}).get('target') else {})})
        one = sides_take(plan, resolver, one)
        if is_proposed:
            one = _map_propose_into(plan, resolver, one)
        logical = (side_definition(resolver, one['source']) or {}).get('logical') or 'map'
        mid = map_key_of(logical, taken)
        taken.add(mid)
        made.append(map_write(plan, mid, one, resolver)['id'])
    return made


def plan_map_add(project, pid: str, add: dict) -> dict:
    """Table maps added, one of three ways:

        { tableList: [logical], isProposed? }   one per table of the source (taken into the plan), its
                                                target the table of the same name in the target when
                                                there is one, its columns proposed from the names
        { pairList: [{ source, target? }], isProposed? }   one per pair, each side a table of the plan or
                                                what is taken into it (plan_take.side_check)
        { map }                                 one, written whole

    Every table a map reads is the plan's: one named to take is copied into it once"""
    plan = MigPlan(project, pid)
    made = _map_add(plan, add)
    plan.write('table maps added')
    return {**plan_get(project, pid), 'addedList': made}


def plan_map_get(project, pid: str, mid: str) -> dict:
    """one table map as its form reads it: as written, resolved (its state, why it is left out, its
    entries left out), its problems, what it expects, and the two tables it reads with their option sets"""
    plan = MigPlan(project, pid)
    found = plan.user_find(mid)
    if found is None:
        raise not_found(f'the plan has no table map {mid}')
    resolver = plan.resolver()
    resolver.param_describe_list()
    before, abnormal_before = len(resolver.problem_list), len(resolver.abnormal_list)
    state, resolved = resolver.map_resolve(mid, found)
    out = {'id': mid, 'plan': pid, 'map': {key: value for key, value in found.items() if key != 'id'}, 'tableBySide': table_by_side_of(resolver, found), 'state': state,
           'isLeftOut': state == 'left-out', 'leftOutWhy': resolver.left_out_why, 'leftColumnList': (resolved or {}).get('leftList') or [],
           'problemList': resolver.problem_list[before:], 'dependList': abnormality_group_list(resolver.abnormal_list[abnormal_before:], who='map'), 'table': {}, 'choice': {},
           'choiceMapList': [{'key': key, **one} for key, one in plan.choice_map_list()], 'count': process_count_of(found)}
    for side in SIDE_LIST:
        table = side_definition(resolver, found.get(side)) if found.get(side) else None
        out['table'][side] = table
        param_id = str((resolver.tables.get(str((found.get(side) or {}).get('table') or '')) or {}).get('param') or side)
        used = set(choice_used_of(table))
        out['choice'][side] = [choice for name, choice in resolver.choice_by(param_id).items() if name in used]
    return out


def plan_map_set(project, pid: str, mid: str, data: dict) -> dict:
    """a table map written whole (its target, whether it is migrated, how a row is found, its columns)"""
    plan = MigPlan(project, pid)
    before = plan.user_find(mid)
    if before is None:
        raise not_found(f'the plan has no table map {mid}')
    written = map_check({**before, **data, 'source': data.get('source') or before.get('source')})
    if 'target' in data and not data['target']:
        written.pop('target', None)
    map_write(plan, mid, written)
    plan.write(f'table map {mid}')
    return plan_map_get(project, pid, mid)


def plan_map_column_set(project, pid: str, mid: str, entry: dict, index: Optional[int] = None) -> dict:
    """one entry of the columns of a table map: the one of the same source column (or, with no source, of
    the same target column) replaced, else added; index names it when given"""
    plan = MigPlan(project, pid)
    before = plan.user_find(mid)
    if before is None:
        raise not_found(f'the plan has no table map {mid}')
    data = copy.deepcopy(before)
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
    map_write(plan, mid, map_check(data))
    plan.write(f'a column of the table map {mid}')
    return plan_map_get(project, pid, mid)


def plan_map_propose(project, pid: str, mid: str) -> dict:
    """the columns of a table map proposed again from the names of its two tables (what a person decided
    is replaced): its match key and its entries"""
    plan = MigPlan(project, pid)
    before = plan.user_find(mid)
    if before is None:
        raise not_found(f'the plan has no table map {mid}')
    resolver = plan.resolver()
    proposed = _map_propose_into(plan, resolver, copy.deepcopy(before))
    map_write(plan, mid, map_check(proposed), resolver)
    plan.write(f'the columns of the table map {mid} proposed again')
    return plan_map_get(project, pid, mid)


def plan_map_remove(project, pid: str, mid: str) -> dict:
    plan = MigPlan(project, pid)
    if plan.user_find(mid) is None:
        raise not_found(f'the plan has no table map {mid}')
    plan.data['tableMapList'] = [one for one in plan.data['tableMapList'] if one['id'] != mid]
    plan.write('table map removed')
    return plan_get(project, pid)


# ----- option set mappings

def _choice_of(resolver: MapResolver, side: str, name: str) -> dict:
    found = resolver.choice_by(side).get(name) or ((resolver.index(side).choice_by_name.get(name)) if resolver.index(side) else None)
    if not found:
        raise not_found(f'{name} is not among the option sets of the {side}: copy it into the plan, or scan the option sets of its database')
    return found


def plan_choice_propose(project, pid: str, source: str, target: str) -> dict:
    """a mapping of two option sets proposed (pairs by value, then by label), of the plan's own, else of the
    databases as read (setting it copies them into the plan)"""
    resolver = MigPlan(project, pid).resolver()
    found_source, found_target = _choice_of(resolver, 'source', source), _choice_of(resolver, 'target', target)
    return choice_map_build(found_source.get('displayName') or found_source['name'], found_source, found_target, 'source', 'target')


def plan_choice_set(project, pid: str, data: dict, map_id: str = '') -> dict:
    """an option set mapping of the plan, made or replaced: { name, source: { choice }, target: { choice },
    optionList, onMissing }; the option sets it names copied into the plan when it lacks them"""
    plan = MigPlan(project, pid)
    resolver = plan.resolver()
    if not (data.get('source') or {}).get('choice') or not (data.get('target') or {}).get('choice'):
        raise invalid('an option set mapping names the option set of the source and of the target: { source: { choice }, target: { choice } }')
    if data.get('onMissing', 'fail') not in ON_MISSING_LIST:
        raise invalid(f'onMissing is one of {ON_MISSING_LIST}')
    from dmt.plan.plan_take import choice_take
    for side in SIDE_LIST:
        if data[side]['choice'] not in resolver.choice_by(side):
            choice_take(plan, resolver, side, [data[side]['choice']])
    map_id = map_id or map_id_of(data['source']['choice'])
    body = {'key': map_id, 'name': data.get('name') or data['source']['choice'], 'source': {'param': 'source', 'choice': data['source']['choice']},
            'target': {'param': 'target', 'choice': data['target']['choice']}, 'optionList': list(data.get('optionList') or []), 'onMissing': data.get('onMissing') or 'fail'}
    plan.data['choiceMapList'] = [one for one in plan.data.get('choiceMapList') or [] if one.get('key') != map_id] + [body]
    plan.write(f'option set mapping {map_id}')
    return {**plan_get(project, pid), 'choiceMap': body}


def plan_choice_remove(project, pid: str, map_id: str) -> dict:
    plan = MigPlan(project, pid)
    used = sorted({one.get('name') or one['id'] for one in plan.map_list() for entry in one.get('columnList') or [] if entry.get('choiceMap') == map_id})
    if used:
        raise conflict(f'the option set mapping {map_id} is used by columns of {", ".join(used)}: give them another mapping first')
    plan.data['choiceMapList'] = [one for one in plan.data.get('choiceMapList') or [] if one.get('key') != map_id]
    plan.write(f'option set mapping {map_id} removed')
    return plan_get(project, pid)


# ----- dependencies: localized, pointed at another name, accepted, dropped

def plan_localize(project, pid: str, param: str, choice_list: Optional[List[str]] = None, is_scope_taken: bool = True) -> dict:
    """what the plan still takes from a database parameter copied into it (plan_take.localize_database)"""
    out = localize_database(MigPlan(project, pid), param, choice_list, is_scope_taken, tuple(SCOPE_KEY_BY_TYPE.values()))
    return {**plan_get(project, pid), 'localized': out}


def plan_depend_rebind(project, pid: str, table: str, to: str = '', column: str = '', side: str = '', version: Any = None) -> dict:
    changed = depend_rebind(MigPlan(project, pid), table, to, column, side, version)
    return {**plan_get(project, pid), 'changedList': changed}


def plan_depend_accept(project, pid: str, map_id: str = '', table: str = '') -> dict:
    changed = depend_accept(MigPlan(project, pid), map_id, table)
    return {**plan_get(project, pid), 'changedList': changed}


def plan_depend_drop(project, pid: str, table: str, column: str, side: str = '') -> dict:
    changed = depend_drop(MigPlan(project, pid), table, column, side)
    return {**plan_get(project, pid), 'changedList': changed}


# ---------- frozen: what an execution runs

def plan_freeze(project, pid: str) -> dict:
    """The plan as an execution runs it (doc/dmt_core_mig_exec.md#its-plan-frozen), **a resource of its
    own**, depending on nothing: the plan as it is read now (its changes not saved included), with its
    own tables and option sets, compiled (compiled: what the engine runs), the parameters with what each
    stands for, what is left out and why, and the plan drawn as its page draws it. It says where it came
    from (from: the plan, its name, the version), and nothing follows that. Refused while the plan has an
    error, or nothing to run"""
    plan = MigPlan(project, pid)
    resolved = plan.resolve()
    resolver = resolved['resolver']
    view = plan.describe(is_detailed=True, resolved=resolved)
    if not view['isRunnable']:
        raise invalid(f'the plan cannot run yet: {view["runnableWhy"]}')
    left_out = [{'map': one['id'], 'name': plan.user_label(one, resolver), 'why': one.get('leftOutWhy') or one.get('unreachableWhy') or one['state'], 'state': one['state']}
                for one in resolved['mapList'] if not one['isRunnable']]
    frozen = {'format': FROZEN_FORMAT, 'from': plan.from_said(), 'time': time_now(), 'paramList': resolved['paramList'], 'compiled': resolved['compiled'],
              'leftOutList': left_out, 'problemList': resolver.problem_list, 'dependList': view['dependList'], 'view': {**view, 'isFrozen': True},
              'document': document_of(copy.deepcopy(plan.data))}
    frozen['hash'] = hash_data({key: value for key, value in frozen.items() if key not in ('time', 'hash')})
    return frozen


# ---------- what other modules read of the plans

def _map_view_by_id(plan: MigPlan) -> Dict[str, dict]:
    """every table map as another resource reads it, by its id: one resolver for all of them, computed once
    while the plan is not changed (a check plan reads them for each of its actions)"""
    def compute() -> Dict[str, dict]:
        resolver = plan.resolver()
        out: Dict[str, dict] = {}
        for found in plan.map_list():
            source = side_definition(resolver, found.get('source'))
            target = side_definition(resolver, found.get('target')) if found.get('target') else None
            out[found['id']] = {**{key: value for key, value in found.items() if key not in ('source', 'target', 'expect')}, 'source': (source or {}).get('logical'),
                                'target': (target or {}).get('logical'), 'sourceTable': source, 'targetTable': target}
        return out
    return plan.derived('mapView', compute)


def map_view_of(plan: MigPlan, mid: str) -> Optional[dict]:
    """a table map as another resource reads it, by the logical names of its tables (a check taking its
    rules from it: dmt/check/check_rule.py rule_list_of_table_map): { id, source, target (logical names),
    match, matchColumnList, write, columnList, isSkipped, sourceTable, targetTable (definitions) }"""
    return _map_view_by_id(plan).get(str(mid))


def map_view_list(plan: MigPlan) -> List[dict]:
    return list(_map_view_by_id(plan).values())


def tables_of_database(project, database_id: str) -> Set[str]:
    """the logical names of the tables the migration plans of the workspace hold, assumed to be in a
    parameter bound to a database, and those their lookups refer to"""
    out: Set[str] = set()
    for record in project.workspace.records(KIND_PLAN):
        try:
            plan = MigPlan(project, record['key'])
        except Exception:
            continue
        for side in SIDE_LIST:
            if plan.database_of(side) != database_id:
                continue
            for table in plan.table_list:
                if table.get('param') == side:
                    definition = version_latest(table)['definition']
                    out.add(definition.get('logical'))
                    out.update(name for column in definition.get('columnList') or [] if column.get('type') in LOOKUP_TYPE_SET for name in column.get('targetList') or [])
    return {one for one in out if one}
