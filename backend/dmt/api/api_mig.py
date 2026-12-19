"""The apis of the migration (doc/dmt_core_mig_plan.md, dmt_core_mig_exec.md), of the diagrams
(dmt_core_diagram.md) and of the config (dmt_core_config.md). A migration plan is one document kept in
versions: every change goes into what is not saved yet (mig-plan/save keeps it)."""
from __future__ import annotations

from typing import Any, List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid


# ---------- migration plans: the document and its versions

@api('mig-plan/list', 'the migration plans of the workspace')
def api_plan_list(ctx):
    from dmt.mig.mig_plan import plan_list
    return {'planList': plan_list(ctx.project)}


@api('mig-plan/get', 'a migration plan as written and resolved: its parameters, tables, table maps, option set mappings, manual steps, options; what it compiles to (operator nodes, actions, groups); its problems and what is not found as expected (dependList). version: that version alone, read only')
def api_plan_get(ctx, id: str, version: str = ''):
    from dmt.mig.mig_plan import plan_get
    return plan_get(ctx.project, id, version)


@api('mig-plan/create', 'a migration plan made from two databases (the same one may be both, or none yet): a table map for each table of the source named (none named: its tables of concern, else its custom tables found by name in the target), its tables copied into the plan, its columns proposed from the names')
def api_plan_create(ctx, source: str = '', target: str = '', name: str = '', description: str = '', tableList: Optional[List[str]] = None, paramList: Optional[List[dict]] = None,
                    isProposed: bool = True):
    from dmt.mig.mig_plan import plan_create
    return plan_create(ctx.project, source, target, name, description, tableList, paramList, isProposed)


@api('mig-plan/update', 'what a migration plan says of itself: patch { name?, description?, note?, option?, manualList?, mapIdList? (the order of its table maps) }')
def api_plan_update(ctx, id: str, patch: dict):
    from dmt.mig.mig_plan import plan_update
    return plan_update(ctx.project, id, patch or {})


@api('mig-plan/move', 'a migration plan put in another place among the migration plans of its data folder: right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the plans it passes), kept beside its versions: no version and no change of it')
def api_plan_move(ctx, id: str, before: str = '', after: str = ''):
    from dmt.mig.mig_plan import plan_move
    return plan_move(ctx.project, id, before, after)


@api('mig-plan/remove', 'a migration plan taken out with its scopes; the executions made from it keep the plans they froze')
def api_plan_remove(ctx, id: str):
    from dmt.mig.mig_plan import plan_remove
    return {'removedList': plan_remove(ctx.project, id)}


@api('mig-plan/save', 'the changes of a migration plan saved: into the version read (refused when it is kept as it was: an execution was made from it), or as a new version (isNewVersion)')
def api_plan_save(ctx, id: str, isNewVersion: bool = False, note: str = ''):
    from dmt.mig.mig_plan import plan_save
    return plan_save(ctx.project, id, isNewVersion, note)


@api('mig-plan/discard', 'the changes of a migration plan not saved thrown away')
def api_plan_discard(ctx, id: str):
    from dmt.mig.mig_plan import plan_discard
    return plan_discard(ctx.project, id)


@api('mig-plan/version/list', 'the versions of a migration plan, the latest first: each numbered, when saved, its note, whether it is read now, whether it is kept as it was')
def api_plan_version_list(ctx, id: str):
    from dmt.mig.mig_plan import plan_version_list
    return plan_version_list(ctx.project, id)


@api('mig-plan/version/checkout', 'another version of a migration plan made the head: read and changed from then on (refused with changes not saved, unless isDiscarded)')
def api_plan_version_checkout(ctx, id: str, version: str, isDiscarded: bool = False):
    from dmt.mig.mig_plan import plan_version_checkout
    return plan_version_checkout(ctx.project, id, version, isDiscarded)


@api('mig-plan/version/alias/set', 'a version of a migration plan given a name for people (alias: 1 to 64 characters, one version each), renamed, or its name taken away (empty); it changes nothing of the version')
def api_plan_version_alias_set(ctx, id: str, version: str, alias: str = ''):
    from dmt.mig.mig_plan import MigPlan
    plan = MigPlan(ctx.project, id)
    return {'version': plan.version_alias_set(version, alias), 'versionList': list(reversed(plan.version_list()))}


@api('mig-plan/version/remove', 'a version of a migration plan removed (never the one read now, never a locked one, never the only one)')
def api_plan_version_remove(ctx, id: str, version: str):
    from dmt.mig.mig_plan import MigPlan
    plan = MigPlan(ctx.project, id)
    removed = plan.version_remove(version)
    return {'removed': removed, 'versionList': list(reversed(plan.version_list())), 'version': plan.version_info()}


@api('mig-plan/version/compare', 'two versions of a migration plan compared: as lines of their text (git style), and its table maps matched one to one (the same id, else the same two tables, else alike), each pair compared key by key; a difference of spacing alone said apart. before, after: an id, v{number}, an alias, or unsaved; after not said: the version read, before: the version before it')
def api_plan_version_compare(ctx, id: str, before: str = '', after: str = '', context: Optional[int] = 3):
    from dmt.mig.mig_plan import MigPlan
    from dmt.plan.plan_compare import plan_compare
    return plan_compare(MigPlan, ctx.project, id, before, after, None if context is None or context < 0 else int(context))


@api('mig-plan/param/set', 'a parameter of a migration plan (source, target) bound anew: { id, database?, tableScope?, choiceScope? }; its tables stay the plan\'s, held against the database bound now')
def api_plan_param_set(ctx, id: str, param: dict):
    from dmt.mig.mig_plan import plan_param_set
    return plan_param_set(ctx.project, id, param)


# ---------- its tables

@api('mig-plan/table/list', 'the tables of a migration plan (where each is assumed to be, its versions, the table maps reading it, what it is against its database as read); with param, what is offered of that parameter: its tables and option sets of concern')
def api_plan_table_list(ctx, id: str, param: str = ''):
    from dmt.mig.mig_plan import plan_table_list
    return plan_table_list(ctx.project, id, param)


@api('mig-plan/table/get', 'a table of a migration plan (a version of it); with param, a table by its logical name among the definitions of that parameter')
def api_plan_table_get(ctx, id: str, table: str, param: str = '', version: Any = None):
    from dmt.mig.mig_plan import plan_table_get
    return plan_table_get(ctx.project, id, table, param, version)


@api('mig-plan/table/add', 'a table taken into a migration plan, assumed to be in a parameter (source, target), copied once from wherever it was: copyFrom { param | database, table } (as read), { table, version? } (another of the plan), { definition } (a file); none: written new (logical)')
def api_plan_table_add(ctx, id: str, param: str, copyFrom: Optional[dict] = None, logical: str = '', name: str = '', note: str = ''):
    from dmt.mig.mig_plan import plan_table_add
    return plan_table_add(ctx.project, id, param, copyFrom, logical, name, note)


@api('mig-plan/table/set', 'a table of a migration plan changed: patch { param?, note?, logical?, name?, entitySet?, primaryId?, primaryName? } (of its latest version)')
def api_plan_table_set(ctx, id: str, table: str, patch: dict):
    from dmt.mig.mig_plan import plan_table_set
    return plan_table_set(ctx.project, id, table, patch or {})


@api('mig-plan/table/column/set', 'a column of the latest version of a table of a migration plan written (column: its logical name before; none: a new column)')
def api_plan_table_column_set(ctx, id: str, table: str, data: dict, column: str = ''):
    from dmt.mig.mig_plan import plan_table_column_set
    return plan_table_column_set(ctx.project, id, table, data, column)


@api('mig-plan/table/column/remove', 'a column taken out of the latest version of a table of a migration plan')
def api_plan_table_column_remove(ctx, id: str, table: str, column: str):
    from dmt.mig.mig_plan import plan_table_column_remove
    return plan_table_column_remove(ctx.project, id, table, column)


@api('mig-plan/table/version/add', 'a new version of a table of a migration plan: the latest copied, or copied again from its database as read (isRead); isMoved: its table maps read it')
def api_plan_table_version_add(ctx, id: str, table: str, note: str = '', isRead: bool = False, isMoved: bool = False):
    from dmt.mig.mig_plan import plan_table_version_add
    return plan_table_version_add(ctx.project, id, table, note, isRead, isMoved)


@api('mig-plan/table/use', 'the table maps reading a table of a migration plan (mapList: those alone; side) moved to one of its versions')
def api_plan_table_use(ctx, id: str, table: str, version: Any, mapList: Optional[List[str]] = None, side: str = ''):
    from dmt.mig.mig_plan import plan_table_use
    return plan_table_use(ctx.project, id, table, version, mapList, side)


@api('mig-plan/table/remove', 'a table taken out of a migration plan (refused while a table map reads it)')
def api_plan_table_remove(ctx, id: str, table: str):
    from dmt.mig.mig_plan import plan_table_remove
    return plan_table_remove(ctx.project, id, table)


@api('mig-plan/choice/copy', 'option sets copied into a migration plan from the database a parameter is bound to, as read')
def api_plan_choice_copy(ctx, id: str, param: str, choiceList: List[str]):
    from dmt.mig.mig_plan import plan_choice_copy
    return plan_choice_copy(ctx.project, id, param, choiceList)


# ---------- its table maps

@api('mig-plan/map/add', 'table maps added to a migration plan: { tableList: [logical] } (tables of the source, their targets found by name), { pairList: [{ source, target? }] }, or { map } written whole; isProposed: the columns proposed from the names')
def api_plan_map_add(ctx, id: str, add: dict):
    from dmt.mig.mig_plan import plan_map_add
    return plan_map_add(ctx.project, id, add or {})


@api('mig-plan/map/get', 'one table map as its form reads it: as written, resolved, its problems, what it expects, its two tables with their option sets')
def api_plan_map_get(ctx, id: str, map: str):
    from dmt.mig.mig_plan import plan_map_get
    return plan_map_get(ctx.project, id, map)


@api('mig-plan/map/set', 'a table map written whole: { target?, isSkipped?, reason?, match, matchColumnList?, write?, columnList, name?, note? }')
def api_plan_map_set(ctx, id: str, map: str, data: dict):
    from dmt.mig.mig_plan import plan_map_set
    return plan_map_set(ctx.project, id, map, data or {})


@api('mig-plan/map/column/set', 'one entry of the columns of a table map: { source?, target?, process, stepList?, choiceMap?, choiceMapInline?, value?, reason?, note? }')
def api_plan_map_column_set(ctx, id: str, map: str, entry: dict, index: Optional[int] = None):
    from dmt.mig.mig_plan import plan_map_column_set
    return plan_map_column_set(ctx.project, id, map, entry, index)


@api('mig-plan/map/propose', 'the columns of a table map proposed again from the names of its two tables')
def api_plan_map_propose(ctx, id: str, map: str):
    from dmt.mig.mig_plan import plan_map_propose
    return plan_map_propose(ctx.project, id, map)


@api('mig-plan/map/remove', 'a table map taken out of a migration plan (its tables stay the plan\'s)')
def api_plan_map_remove(ctx, id: str, map: str):
    from dmt.mig.mig_plan import plan_map_remove
    return plan_map_remove(ctx.project, id, map)


# ---------- its option set mappings

@api('mig-plan/choice/propose', 'an option set mapping proposed for two option sets (source, target: their names): pairs by value, then by label')
def api_plan_choice_propose(ctx, id: str, source: str, target: str):
    from dmt.mig.mig_plan import plan_choice_propose
    return plan_choice_propose(ctx.project, id, source, target)


@api('mig-plan/choice/set', 'an option set mapping of a migration plan made or replaced: { name, source: { choice }, target: { choice }, optionList, onMissing }')
def api_plan_choice_set(ctx, id: str, data: dict, key: str = ''):
    from dmt.mig.mig_plan import plan_choice_set
    return plan_choice_set(ctx.project, id, data, key)


@api('mig-plan/choice/remove', 'an option set mapping no column uses taken out')
def api_plan_choice_remove(ctx, id: str, key: str):
    from dmt.mig.mig_plan import plan_choice_remove
    return plan_choice_remove(ctx.project, id, key)


# ---------- what it depends on

@api('mig-plan/localize', 'what a migration plan still takes from a database parameter copied into it: the option sets its tables use, the scopes it is narrowed by (isScopeTaken)')
def api_plan_localize(ctx, id: str, param: str, choiceList: Optional[List[str]] = None, isScopeTaken: bool = True):
    from dmt.mig.mig_plan import plan_localize
    return plan_localize(ctx.project, id, param, choiceList, isScopeTaken)


@api('mig-plan/depend/rebind', 'the table maps reading a table of a migration plan pointed at another table (to) or version, or the column they name pointed at another (column, to)')
def api_plan_depend_rebind(ctx, id: str, table: str, to: str = '', column: str = '', side: str = '', version: Any = None):
    from dmt.mig.mig_plan import plan_depend_rebind
    return plan_depend_rebind(ctx.project, id, table, to, column, side, version)


@api('mig-plan/depend/accept', 'what is found taken as expected: of a table map (map), of the maps reading a table, or of all')
def api_plan_depend_accept(ctx, id: str, map: str = '', table: str = ''):
    from dmt.mig.mig_plan import plan_depend_accept
    return plan_depend_accept(ctx.project, id, map, table)


@api('mig-plan/depend/drop', 'the column entries naming a column of a table of a migration plan taken out of every map reading it (not of a match key)')
def api_plan_depend_drop(ctx, id: str, table: str, column: str, side: str = ''):
    from dmt.mig.mig_plan import plan_depend_drop
    return plan_depend_drop(ctx.project, id, table, column, side)


# ---------- migration executions

@api('mig-exec/list', 'the migration executions of the workspace, with their states')
def api_exec_list(ctx):
    from dmt.mig.mig_exec import exec_list
    return {'execList': exec_list(ctx.project)}


@api('mig-exec/get', 'a migration execution: its state and why, where its plan came from, its actions with their states and counts, its runs with the accounts each ran with, the log of what they did, every error met')
def api_exec_get(ctx, id: str):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).describe(is_detailed=True)


@api('mig-exec/frozen', 'the plan a migration execution froze, a resource of its own: its document, its view (what its page draws), what the engine runs (compiled), where it came from')
def api_exec_frozen(ctx, id: str):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).frozen()


@api('mig-exec/create', 'a migration execution of a plan as it is read now: the plan frozen into a resource of its own, the version it came from kept as it was')
def api_exec_create(ctx, plan: str, name: str = '', binding: Optional[dict] = None, maxConcurrency: Optional[int] = None):
    from dmt.mig.mig_exec import exec_create
    return exec_create(ctx.project, plan, name, binding, maxConcurrency)


@api('mig-exec/update', 'the name or note of a migration execution')
def api_exec_update(ctx, id: str, patch: dict):
    from dmt.mig.mig_exec import exec_update
    return exec_update(ctx.project, id, patch or {})


@api('mig-exec/bind', 'what works each side from the next run on: { source?: { pool | connection }, target?: ... }; refused while a run goes')
def api_exec_bind(ctx, id: str, binding: Optional[dict] = None, maxConcurrency: Optional[int] = None, abnormal: Optional[dict] = None):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).bind(binding, maxConcurrency, abnormal)


@api('mig-exec/run', 'a run of a migration execution: detached by default (a process of its own); goes on from where the last run was')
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


@api('mig-exec/exit', 'a migration execution ended by a person: no run after it; what was not done stays listed, its report kept')
def api_exec_exit(ctx, id: str, note: str = ''):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).exit(note)


@api('mig-exec/manual/done', 'a manual action said done: the actions after it go on')
def api_exec_manual_done(ctx, id: str, action: str, note: str = ''):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).manual_done(action, note, ctx.caller)


@api('mig-exec/event/list', 'the journal of a migration execution, from an index')
def api_exec_event_list(ctx, id: str, since: int = 0, limit: int = 500):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).event_list(since, limit)


@api('mig-exec/outcome/list', 'the outcomes of records: of an action, a table, an outcome (created, same, conflict, failed)')
def api_exec_outcome_list(ctx, id: str, action: Optional[str] = None, outcome: Optional[str] = None, table: Optional[str] = None, limit: int = 500):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).outcome_list(action, outcome, table, limit)


@api('mig-exec/report', 'the migration execution report: kept once the execution is over, else built now (isLive): counts by table, every action, what the runs did, every error')
def api_exec_report(ctx, id: str):
    from dmt.mig.mig_exec import MigExec
    return MigExec(ctx.project, id).report()


@api('mig-exec/export', 'the migration execution report written as a pack of one at any moment: with the plan as frozen (isPlan), with the execution as it was and its run folder (isExec); isLocked: the pack locked; to path, else for a browser to download (pack/download)')
def api_exec_export(ctx, id: str, isPlan: bool = False, isExec: bool = False, container: Optional[str] = None, path: Optional[str] = None, fileName: Optional[str] = None,
                    isLocked: bool = False):
    from dmt.mig.mig_report import report_export
    return report_export(ctx.project, id, isPlan, isExec, container, path, fileName, bool(isLocked))


@api('mig-exec/export/size', 'what the execution as it was would add to a report file: its run folder, { fileCount, size, rowCount }')
def api_exec_export_size(ctx, id: str):
    from dmt.mig.mig_report import export_size
    return export_size(ctx.project, id)


@api('mig-exec/remove', 'a migration execution taken out, with the plan it froze, its report and its run folder')
def api_exec_remove(ctx, id: str):
    from dmt.mig.mig_exec import exec_remove
    exec_remove(ctx.project, id)
    return {'id': id}


# ---------- migration execution reports read from files

@api('mig-report/list', 'the migration execution reports read from files (opened as External, or imported)')
def api_report_list(ctx):
    from dmt.mig.mig_report import report_list
    return {'reportList': report_list(ctx.project)}


@api('mig-report/get', 'a migration execution report read from a file, whole, read only')
def api_report_get(ctx, key: str):
    from dmt.mig.mig_report import report_get
    return report_get(ctx.project, key)


@api('mig-report/plan', 'the plan the execution of a report froze, as its file holds it')
def api_report_plan(ctx, key: str):
    from dmt.mig.mig_report import report_plan
    return report_plan(ctx.project, key)


@api('mig-report/exec', 'the execution of a report as it was when the report was written, as its file holds it')
def api_report_exec(ctx, key: str):
    from dmt.mig.mig_report import report_exec
    return report_exec(ctx.project, key)


@api('mig-report/outcome/list', 'the outcomes of the records of an action of a report, from the run folder its file carries')
def api_report_outcome_list(ctx, key: str, action: str, outcome: Optional[str] = None, limit: int = 500, offset: int = 0):
    from dmt.mig.mig_report import report_outcome_list
    return report_outcome_list(ctx.project, key, action, outcome, limit, offset)


@api('mig-report/remove', 'a migration execution report imported taken away, with its run folder (one opened from its file is closed instead)')
def api_report_remove(ctx, key: str):
    from dmt.mig.mig_report import report_remove
    return report_remove(ctx.project, key)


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


@api('diagram/move', 'a diagram put in another place among the diagrams of its data folder: right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the diagrams it passes), in place: no version of it')
def api_diagram_move(ctx, id: str, before: str = '', after: str = ''):
    from dmt.mig.diagram import diagram_move
    return diagram_move(ctx.project, id, before, after)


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


@api('diagram/source/move', 'a place diagrams are imported from put in another place among those of its data folder: right before one (before), right after one (after), or last; its rank changes, in place')
def api_diagram_source_move(ctx, id: str, before: str = '', after: str = ''):
    from dmt.mig.diagram import source_move
    return source_move(ctx.project, id, before, after)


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
