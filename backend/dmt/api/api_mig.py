"""The apis of the migration (doc/dmt_core_mig_schema.md, dmt_core_mig_plan.md, dmt_core_mig_exec.md),
of the diagrams (dmt_core_diagram.md) and of the config (dmt_core_config.md)."""
from __future__ import annotations

from typing import Any, List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid


# ---------- migration schemas

@api('mig-schema/list', 'the migration schemas of the workspace')
def api_schema_list(ctx):
    from dmt.mig.mig_schema import schema_list
    return {'schemaList': schema_list(ctx.project)}


@api('mig-schema/get', 'a migration schema with its maps, its frozen sides and its problems')
def api_schema_get(ctx, id: str):
    from dmt.mig.mig_schema import MigSchema
    return MigSchema(ctx.project, id).describe(is_detailed=True)


@api('mig-schema/create', 'a migration schema made from two databases (the same one may be both), on what was read of them: tables of concern frozen, maps proposed from the names')
def api_schema_create(ctx, source: str, target: str, name: str = '', description: str = '', reading: Optional[dict] = None, tableList: Optional[List[str]] = None):
    from dmt.mig.mig_schema import schema_create
    return schema_create(ctx.project, source, target, name, description, reading, tableList)


@api('mig-schema/reading/list', 'what can be frozen of a database: the canvases made by a scan with their versions, the versions of its option-set list, and the tables read')
def api_schema_reading_list(ctx, database: str):
    from dmt.mig.mig_schema import Reading, _canvas_reading_list
    from dmt.schema.database_object import KIND_CHOICE_LIST, DatabaseObject
    known = DatabaseObject(ctx.project, database)
    canvas_list = [{**one, 'versionList': known.item_version_list(f'canvas.{one["id"]}')} for one in _canvas_reading_list(known)]
    choice = known.item_version_list(KIND_CHOICE_LIST) if known._record(KIND_CHOICE_LIST) else []
    reading = Reading(ctx.project, database)
    table_list = [{'logical': logical, 'name': table.get('name') or logical, 'isCustom': bool(table.get('isCustom')), 'isIntersect': bool(table.get('isIntersect')),
                   'columnCount': len(table.get('columnList') or []), 'timeRead': from_.get('timeRead')}
                  for logical, (table, from_) in sorted(reading.table_by.items())]
    return {'canvasList': canvas_list, 'choiceVersionList': choice, 'tableList': table_list}


@api('mig-schema/update', 'the name, description, note of a migration schema')
def api_schema_update(ctx, id: str, name: Optional[str] = None, description: Optional[str] = None, note: Optional[str] = None):
    from dmt.mig.mig_schema import schema_update
    return schema_update(ctx.project, id, {'name': name, 'description': description, 'note': note})


@api('mig-schema/remove', 'a migration schema and its maps taken out (their files stay, as the asset layer deletes)')
def api_schema_remove(ctx, id: str):
    from dmt.mig.mig_schema import schema_remove
    return {'removedList': schema_remove(ctx.project, id)}


@api('mig-schema/table/add', 'tables of concern added: frozen on both sides, their maps proposed')
def api_schema_table_add(ctx, id: str, tableList: List[str]):
    from dmt.mig.mig_schema import schema_table_add
    return schema_table_add(ctx.project, id, tableList)


@api('mig-schema/table/set', 'the map of one source table, whole: target, isSkipped, match, matchColumnList, write, columnList')
def api_schema_table_set(ctx, id: str, source: str, map: dict):
    from dmt.mig.mig_schema import schema_table_set
    return schema_table_set(ctx.project, id, source, map)


@api('mig-schema/table/column/set', 'one entry of the columns of a table map: { source?, target?, process, stepList?, choiceMap?, choiceMapInline?, value?, reason?, note? }')
def api_schema_column_set(ctx, id: str, source: str, entry: dict, index: Optional[int] = None):
    from dmt.mig.mig_schema import schema_column_set
    return schema_column_set(ctx.project, id, source, entry, index)


@api('mig-schema/table/remove', 'a source table no longer of concern')
def api_schema_table_remove(ctx, id: str, source: str):
    from dmt.mig.mig_schema import schema_table_remove
    return schema_table_remove(ctx.project, id, source)


@api('mig-schema/choice/set', 'an option set map of the schema, made or replaced: { name, source: { choice }, target: { choice }, optionList, onMissing }')
def api_schema_choice_set(ctx, id: str, map: dict, key: str = ''):
    from dmt.mig.mig_schema import schema_choice_set
    return schema_choice_set(ctx.project, id, map, key)


@api('mig-schema/choice/propose', 'an option set map proposed for two frozen option sets: options paired by value, then by label')
def api_schema_choice_propose(ctx, id: str, source: str, target: str):
    from dmt.mig.mig_schema import schema_choice_propose
    return schema_choice_propose(ctx.project, id, source, target)


@api('mig-schema/choice/remove', 'an option set map no column uses taken out')
def api_schema_choice_remove(ctx, id: str, key: str):
    from dmt.mig.mig_schema import schema_choice_remove
    return schema_choice_remove(ctx.project, id, key)


@api('mig-schema/freeze', 'one side frozen again from newer readings (the heads by default): what changed is answered, the maps left as they are')
def api_schema_freeze(ctx, id: str, side: str, reading: Optional[dict] = None):
    from dmt.mig.mig_schema import schema_freeze
    return schema_freeze(ctx.project, id, side, reading)


@api('mig-schema/check', 'what is wrong or undecided in a migration schema: [{ level, where, message }]')
def api_schema_check(ctx, id: str):
    from dmt.mig.mig_schema import MigSchema, schema_check
    return {'problemList': schema_check(MigSchema(ctx.project, id))}


# ---------- migration plans

@api('mig-plan/list', 'the migration plans of the workspace')
def api_plan_list(ctx):
    from dmt.mig.mig_plan import plan_list
    return {'planList': plan_list(ctx.project)}


@api('mig-plan/get', 'a migration plan: its operator nodes, actions, groups, tables, problems (a version with version)')
def api_plan_get(ctx, id: str, version: Optional[str] = None):
    from dmt.mig.mig_plan import plan_get
    return plan_get(ctx.project, id, version)


@api('mig-plan/derive', 'a plan derived from a migration schema; with id, derived again into that plan (a new version). isSaved false: answered, not kept')
def api_plan_derive(ctx, schema: str, name: str = '', option: Optional[dict] = None, id: Optional[str] = None, isSaved: bool = True):
    from dmt.mig.mig_plan import plan_derive
    return plan_derive(ctx.project, schema, name, option, id, isSaved)


@api('mig-plan/update', 'the name or the note of a plan; manualList: its manual actions (the plan derived again with them)')
def api_plan_update(ctx, id: str, name: Optional[str] = None, note: Optional[str] = None, manualList: Optional[List[dict]] = None):
    from dmt.mig.mig_plan import plan_update
    patch = {'name': name, 'note': note}
    if manualList is not None:
        patch['manualList'] = manualList
    return plan_update(ctx.project, id, patch)


@api('mig-plan/remove', 'a plan taken out; the executions made from it keep their copies')
def api_plan_remove(ctx, id: str):
    from dmt.mig.mig_plan import plan_remove
    plan_remove(ctx.project, id)
    return {'id': id}


# ---------- migration executions

@api('mig-exec/list', 'the migration executions of the workspace, with their states')
def api_exec_list(ctx):
    from dmt.mig.mig_exec import exec_list
    return {'execList': exec_list(ctx.project)}


@api('mig-exec/get', 'an execution: its state and why, its actions with their states and counts, its runs and the accounts each ran with')
def api_exec_get(ctx, id: str):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).describe(is_detailed=True)


@api('mig-exec/plan', 'the plan an execution runs, as frozen')
def api_exec_plan(ctx, id: str):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).plan()


@api('mig-exec/create', 'an execution of the head of a plan: its copy frozen in the run folder')
def api_exec_create(ctx, plan: str, name: str = '', binding: Optional[dict] = None, maxConcurrency: Optional[int] = None):
    from dmt.mig.mig_exec import exec_create
    return exec_create(ctx.project, plan, name, binding, maxConcurrency)


@api('mig-exec/bind', 'what works each side from the next run on: { source?: { pool | connection }, target?: ... }; refused while a run goes')
def api_exec_bind(ctx, id: str, binding: Optional[dict] = None, maxConcurrency: Optional[int] = None, abnormal: Optional[dict] = None):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).bind(binding, maxConcurrency, abnormal)


@api('mig-exec/run', 'a run of an execution: detached by default (a process of its own); goes on from where the last run was')
def api_exec_run(ctx, id: str, isDetached: bool = True, untilAction: Optional[str] = None, actionLimit: Optional[int] = None):
    from dmt.mig.mig_exec import MigExec
    scope = {}
    if untilAction:
        scope['untilStep'] = untilAction
    if actionLimit is not None:
        scope['stepLimit'] = actionLimit
    one = MigExec(ctx.project, id)
    if isDetached:
        return one.run_detached({'untilAction': untilAction, 'actionLimit': actionLimit})
    return one.run(scope)


@api('mig-exec/pause', 'the run pauses: the actions going end at their next page, with their checkpoint')
def api_exec_pause(ctx, id: str):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).pause(ctx.caller)


@api('mig-exec/exit', 'an execution ended by a person: no run after it; what was not done stays listed')
def api_exec_exit(ctx, id: str, note: str = ''):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).exit(note)


@api('mig-exec/manual/done', 'a manual action said done: the actions after it go on')
def api_exec_manual_done(ctx, id: str, action: str, note: str = ''):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).manual_done(action, note, ctx.caller)


@api('mig-exec/event/list', 'the journal of an execution, from an index')
def api_exec_event_list(ctx, id: str, since: int = 0, limit: int = 500):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).event_list(since, limit)


@api('mig-exec/outcome/list', 'the outcomes of records: of an action, a table, an outcome (created, same, conflict, failed)')
def api_exec_outcome_list(ctx, id: str, action: Optional[str] = None, outcome: Optional[str] = None, table: Optional[str] = None, limit: int = 500):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).outcome_list(action, outcome, table, limit)


@api('mig-exec/report', 'the counts of an execution by table')
def api_exec_report(ctx, id: str):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).report()


@api('mig-exec/remove', 'an execution taken out, with its run folder')
def api_exec_remove(ctx, id: str):
    from dmt.mig.mig_exec import exec_remove
    exec_remove(ctx.project, id)
    return {'id': id}


# ---------- diagrams

@api('diagram/list', 'the diagrams of the workspace; with path, those attached to that resource')
def api_diagram_list(ctx, path: Optional[str] = None):
    from dmt.mig.diagram import diagram_list
    return {'diagramList': diagram_list(ctx.project, path)}


@api('diagram/get', 'a diagram with its data, and the state of its import checked now')
def api_diagram_get(ctx, id: str):
    from dmt.mig.diagram import Diagram
    return Diagram(ctx.project, id).describe(is_detailed=True, is_checked=True)


@api('diagram/create', 'a diagram held by the workspace: { name, format, data, attachList }')
def api_diagram_create(ctx, name: str = '', format: str = 'card-diagram', data: Any = None, attachList: Optional[List[str]] = None, description: str = ''):
    from dmt.mig.diagram import diagram_create
    return diagram_create(ctx.project, name, format, data, attachList, description)


@api('diagram/update', 'the name, the description, or the data of a held diagram')
def api_diagram_update(ctx, id: str, name: Optional[str] = None, description: Optional[str] = None, data: Any = None, format: Optional[str] = None):
    from dmt.mig.diagram import diagram_update
    return diagram_update(ctx.project, id, {'name': name, 'description': description, 'data': data, 'format': format})


@api('diagram/remove', 'a diagram taken out')
def api_diagram_remove(ctx, id: str):
    from dmt.mig.diagram import diagram_remove
    diagram_remove(ctx.project, id)
    return {'id': id}


@api('diagram/attach', 'a diagram attached to a resource it explains (by its path)')
def api_diagram_attach(ctx, id: str, path: str):
    from dmt.mig.diagram import diagram_attach
    return diagram_attach(ctx.project, id, path, True)


@api('diagram/detach', 'a diagram no longer attached to a resource')
def api_diagram_detach(ctx, id: str, path: str):
    from dmt.mig.diagram import diagram_attach
    return diagram_attach(ctx.project, id, path, False)


@api('diagram/source/list', 'the places diagrams are imported from, each found or missing')
def api_diagram_source_list(ctx):
    from dmt.mig.diagram import source_list
    return {'sourceList': source_list(ctx.project)}


@api('diagram/source/create', 'a place diagrams are imported from: a doc page (a folder) or a file, by a path relative to the workspace or absolute')
def api_diagram_source_create(ctx, path: str, name: str = ''):
    from dmt.mig.diagram import source_create
    if not str(path or '').strip():
        raise invalid('a source names its path')
    return source_create(ctx.project, path, name)


@api('diagram/source/update', 'a source relinked to another path, or renamed: every diagram of it follows')
def api_diagram_source_update(ctx, id: str, path: Optional[str] = None, name: Optional[str] = None):
    from dmt.mig.diagram import source_update
    return source_update(ctx.project, id, path, name)


@api('diagram/source/scan', 'what a source offers: the diagram blocks of its documents, its migration objects')
def api_diagram_source_scan(ctx, id: str):
    from dmt.mig.diagram import source_scan
    return source_scan(ctx.project, id)


@api('diagram/import', 'diagrams made from what a source offers, one per locator')
def api_diagram_import(ctx, source: str, locatorList: List[dict], attachList: Optional[List[str]] = None):
    from dmt.mig.diagram import diagram_import
    return {'diagramList': diagram_import(ctx.project, source, locatorList, attachList)}


@api('diagram/import/refresh', 'an imported diagram takes its source again (a new version when it changed)')
def api_diagram_import_refresh(ctx, id: str):
    from dmt.mig.diagram import diagram_import_refresh
    return diagram_import_refresh(ctx.project, id)


@api('diagram/import/locate', 'an imported diagram pointed at another place of its source, or of another source')
def api_diagram_import_locate(ctx, id: str, locator: dict, source: Optional[str] = None):
    from dmt.mig.diagram import diagram_import_locate
    return diagram_import_locate(ctx.project, id, locator, source)


@api('diagram/import/drop', 'an imported diagram kept as held: what it took last is its own')
def api_diagram_import_drop(ctx, id: str):
    from dmt.mig.diagram import diagram_import_drop
    return diagram_import_drop(ctx.project, id)


# ---------- the config

@api('app-config/get', 'the config of the workspace: the final value of every key, where it came from, the layers in the order of the stack, their problems')
def api_app_config_get(ctx):
    from dmt.core.app_config import AppConfig
    return AppConfig(ctx.project).get()


@api('app-config/set', 'a value of the config set in a layer (the top layer of the partition local by default, made when there is none); null removes it from that layer')
def api_app_config_set(ctx, key: str, value: Any = None, layer: Optional[str] = None):
    from dmt.core.app_config import AppConfig
    return AppConfig(ctx.project).set(key, value, layer)


@api('app-config/layer/create', 'a config layer in a partition (shared: kept by git; local: this checkout\'s)')
def api_app_config_layer_create(ctx, partition: str, label: str = '', order: float = 0, name: str = ''):
    from dmt.core.app_config import AppConfig
    return AppConfig(ctx.project).layer_create(partition, label, order, name)


@api('app-config/layer/update', 'a config layer renamed, put elsewhere in its partition, disabled or enabled')
def api_app_config_layer_update(ctx, layer: str, label: Optional[str] = None, order: Optional[float] = None, isDisabled: Optional[bool] = None):
    from dmt.core.app_config import AppConfig
    return AppConfig(ctx.project).layer_update(layer, label, order, isDisabled)
