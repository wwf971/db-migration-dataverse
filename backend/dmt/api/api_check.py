"""The apis of the tool Migration check (doc/chk_impl.md#the-apis): the check plans, the check executions
with their reports, an action run alone; and the ETL operators every pipeline is made of
(doc/dmt_impl_etl_ops.md)."""
from __future__ import annotations

from typing import Any, List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid
from dmt.check import check_plugin  # noqa: F401 (declares the tool as a host of plugins: doc/dmt_core_plugin.md)


# ---------- the operators

@api('etl/op/list', 'the ETL operators as declared: those of a value (a step of a pipeline) and the conditions of a row filter', is_project=False)
def api_etl_op_list(ctx):
    from dmt.etl.etl_op import FILTER_OP_DECLARE_LIST, OP_GROUP_DECLARE_LIST, TYPE_CLASS_DECLARE_LIST, op_declare_list
    return {'opList': op_declare_list(), 'groupList': OP_GROUP_DECLARE_LIST, 'filterOpList': FILTER_OP_DECLARE_LIST, 'typeClassList': TYPE_CLASS_DECLARE_LIST}


@api('etl/step/apply', 'a pipeline tried on a value: the value after every step, or the step that refused it', is_project=False)
def api_etl_step_apply(ctx, stepList: List[dict], value: Any = None, row: Optional[dict] = None):
    from dmt.etl import RowError, step_check, step_list_apply
    for step in stepList:
        problem = step_check(step)
        if problem:
            raise invalid(problem)
    try:
        return {'value': step_list_apply(value, stepList, row or {}), 'isRefused': False}
    except RowError as error:
        return {'value': None, 'isRefused': True, 'reason': str(error)}


# ---------- the graph of the tool

@api('check/graph', 'the resources of the tool Migration check as a graph of the root /check: the databases and what reaches them, the check plans, the check executions with their reports')
def api_check_graph(ctx):
    from dmt.check.check_graph import check_graph
    return check_graph(ctx.project)


@api('check/action/kind/list', 'the kinds of check actions', is_project=False)
def api_check_action_kind_list(ctx):
    from dmt.check.check_action import OUTCOME_LIST, action_kind_list
    from dmt.check.check_rule import CHOICE_BY_LIST, COMPARE_LIST, IDENTIFY_BY_LIST, LOOKUP_BY_LIST
    return {'kindList': action_kind_list(), 'outcomeList': OUTCOME_LIST, 'compareList': COMPARE_LIST, 'identifyByList': IDENTIFY_BY_LIST, 'lookupByList': LOOKUP_BY_LIST, 'choiceByList': CHOICE_BY_LIST}


# ---------- check plans

@api('check/plan/list', 'the check plans of the workspace')
def api_check_plan_list(ctx):
    from dmt.check.check_plan import plan_list
    return {'planList': plan_list(ctx.project)}


@api('check/plan/get', 'a check plan as a person works on it (its changes not saved included): its parameters with what each stands for, its actions as written and as resolved, its own option set maps, its problems and what is not found as expected (dependList); version: a version of it, read alone')
def api_check_plan_get(ctx, id: str, version: str = ''):
    from dmt.check.check_plan import plan_get
    return plan_get(ctx.project, id, version)


@api('check/plan/save', 'the changes of a check plan saved: into the version checked out (refused when it is kept as it was: an execution was made from it), or with isNewVersion as a new version, the head from then on')
def api_check_plan_save(ctx, id: str, isNewVersion: bool = False, note: str = ''):
    from dmt.check.check_plan import plan_save
    return plan_save(ctx.project, id, isNewVersion, note)


@api('check/plan/discard', 'the changes of a check plan not saved yet thrown away: the version checked out, as it was saved')
def api_check_plan_discard(ctx, id: str):
    from dmt.check.check_plan import plan_discard
    return plan_discard(ctx.project, id)


@api('check/plan/version/list', 'the versions of a check plan, the latest first, each numbered: when it was saved, its note, whether it is checked out, whether it is kept as it was')
def api_check_plan_version_list(ctx, id: str):
    from dmt.check.check_plan import plan_version_list
    return plan_version_list(ctx.project, id)


@api('check/plan/version/checkout', 'a version of a check plan checked out: what is read and changed from then on (by its id, or v{number}); refused with changes not saved unless isDiscarded')
def api_check_plan_version_checkout(ctx, id: str, version: str, isDiscarded: bool = False):
    from dmt.check.check_plan import plan_version_checkout
    return plan_version_checkout(ctx.project, id, version, isDiscarded)


@api('check/plan/version/alias/set', 'a version of a check plan given a name for people (alias: 1 to 64 characters, one version each, as a tag names a commit), renamed, or its name taken away (empty); it changes nothing of the version. version: its id, v{number} or its alias')
def api_check_plan_version_alias_set(ctx, id: str, version: str, alias: str = ''):
    from dmt.check.check_plan import CheckPlan
    plan = CheckPlan(ctx.project, id)
    return {'version': plan.version_alias_set(version, alias), 'versionList': list(reversed(plan.version_list()))}


@api('check/plan/version/remove', 'a version of a check plan removed (never the one read now, never a locked one, never the only one)')
def api_check_plan_version_remove(ctx, id: str, version: str):
    from dmt.check.check_plan import CheckPlan
    plan = CheckPlan(ctx.project, id)
    removed = plan.version_remove(version)
    return {'removed': removed, 'versionList': list(reversed(plan.version_list())), 'version': plan.version_info()}


@api('check/plan/version/compare', 'two versions of a check plan compared: as lines of their text (git style), and its actions matched one to one (the same id, else the same kind of two tables, else alike), each pair compared key by key; a difference of spacing alone said apart (isSpacing). before, after: an id, v{number}, an alias, or unsaved (the plan as read now); after not said: the version read (its changes not saved, when it has some), before: the version before it. context: lines kept around a change (null: every line)')
def api_check_plan_version_compare(ctx, id: str, before: str = '', after: str = '', context: Optional[int] = 3):
    from dmt.check.check_plan import CheckPlan
    from dmt.plan.plan_compare import plan_compare
    return plan_compare(CheckPlan, ctx.project, id, before, after, None if context is None or context < 0 else int(context))


@api('check/plan/localize', 'what a check plan takes from a parameter copied into it: of a database (whose tables are the plan\'s already), the option sets their columns use (choiceList; none named: all) and the scopes of the database it is narrowed by; of a migration plan, the rules and mappings its actions take from it. No action changes')
def api_check_plan_localize(ctx, id: str, param: str, tableList: Optional[List[str]] = None, choiceList: Optional[List[str]] = None, isScopeTaken: bool = True):
    from dmt.check.check_plan import plan_localize
    return plan_localize(ctx.project, id, param, tableList, choiceList, isScopeTaken)


@api('check/plan/depend/rebind', 'what the actions of a check plan depend on pointed at another: the actions reading a table of the plan (table: its id) read another (to: a table of the plan; version: one of its versions, else the latest) or another version of it (version alone); with column, a column of it named instead (to: the column), on the side said or on either')
def api_check_plan_depend_rebind(ctx, id: str, table: str, to: str = '', column: str = '', side: str = '', version: Any = None):
    from dmt.check.check_plan import plan_depend_rebind
    return plan_depend_rebind(ctx.project, id, table, to, column, side, version)


@api('check/plan/depend/accept', 'what is found now taken as what the actions of a check plan expect (of one action, of the actions reading a table of the plan, or of all): a column changed, a table of another name, are no longer said')
def api_check_plan_depend_accept(ctx, id: str, action: str = '', table: str = ''):
    from dmt.check.check_plan import plan_depend_accept
    return plan_depend_accept(ctx.project, id, action, table)


@api('check/plan/depend/drop', 'the rules naming a column of a table of the plan taken out of every action reading it (a column that is gone); a key or a condition naming it is not')
def api_check_plan_depend_drop(ctx, id: str, table: str, column: str, side: str = ''):
    from dmt.check.check_plan import plan_depend_drop
    return plan_depend_drop(ctx.project, id, table, column, side)


@api('check/plan/create', 'a migration check plan made at once: empty, with paramList, or from a migration plan (migPlan: its two databases and itself as parameters, an action per table map)')
def api_check_plan_create(ctx, name: str = '', description: str = '', migPlan: str = '', paramList: Optional[List[dict]] = None):
    from dmt.check.check_plan import plan_create
    return plan_create(ctx.project, name, description, migPlan, paramList)


@api('check/plan/compose/source', 'what a migration check plan may be made of: every check plan with its actions in short (their names, the tables they read and of which databases), nothing resolved')
def api_check_plan_compose_source(ctx):
    from dmt.check.check_plan_compose import compose_source
    return compose_source(ctx.project)


@api('check/plan/compose', 'a migration check plan made of actions of others, in the order given, each under a name of its own: actionList [{ plan, action, name? }]. It holds everything they read (databases, tables, option sets, mappings) and follows none of the plans. bindingList [{ slot, database }]: what they read pointed at another database, slot as the preview says it. isPreview: what would be made (its databases, what is to be known), nothing made')
def api_check_plan_compose(ctx, actionList: List[dict], name: str = '', description: str = '', bindingList: Optional[List[dict]] = None, isPreview: bool = False):
    from dmt.check.check_plan_compose import plan_compose
    return plan_compose(ctx.project, actionList, name, description, bindingList, isPreview)


@api('check/run-folder/preview', 'what a folder for the Migration check execution tool would hold, of a check plan as it is now (plan) or of the plan an execution froze (exec): its actions (why: one that tool cannot run), what each side may be reached through (pools, connections; why: one that tool cannot use; fileName: the name its file gets), the names its plan file, its folders and the folder itself get when none is said. pair: the two databases, of a plan reading several. Nothing written')
def api_check_run_folder_preview(ctx, plan: str = '', exec: str = '', pair: str = ''):
    from dmt.check.check_run_folder import run_folder_preview
    return run_folder_preview(ctx.project, plan, exec, pair)


@api('check/run-folder/write', 'a folder for the Migration check execution tool written, as plain YAML files (no pack): its config.yaml, the check plan as one plan file in its folder of plans, the connections of both sides (a pool: each of its connections) as a file each in its folder of connections, its folder of results. through { source: { kind: pool | connection, id }, target }; actionList: the ids of the actions (none: all that can be run); isSecretTaken: the passwords and keys of the connections written into their files, in clear. planFileName, connectionFileName { connection id: name }: the names of the files (none: the names of the plan and of the connections); folder { connection, plan, output }: the names of its folders; outputFolder: the folder of the results of this plan under the output folder (none: its name); actionOutputFolder { action id: folder }: the folder the Excel workbook of a check item is written into as the item ends, under the output folder (none: export/ of the run); actionOutputFolderDefault: that folder for every check item naming none of its own; a folder of results may hold placeholders the tool fills in when a run starts (${index:02}.${name}; one it would not fill in is refused); outputFolderField (shown | fixed | hidden), excelSameCell (value | equal), autoExcel (true: those workbooks are written): as its config.yaml says them. container folder: a folder of its own made in the folder path, under folderName, never over one that holds anything; container into: the plan and the connections added to a folder of the tool there is (path; isConnectionTaken false: the plan alone), no file of it replaced; container zip: the folder as a zip, to the file path, or for a browser to download (check/run-folder/download)')
def api_check_run_folder_write(ctx, plan: str = '', exec: str = '', pair: str = '', through: Optional[dict] = None, actionList: Optional[List[str]] = None, description: str = '',
                               isSecretTaken: bool = True, container: str = 'folder', path: str = '', folderName: str = '', planFileName: str = '', connectionFileName: Optional[dict] = None,
                               folder: Optional[dict] = None, outputFolder: str = '', outputFolderField: str = 'shown', excelSameCell: str = 'value', isConnectionTaken: bool = True,
                               actionOutputFolder: Optional[dict] = None, autoExcel: bool = True, actionOutputFolderDefault: str = ''):
    import os
    from dmt.check.check_run_folder import CONTAINER_LIST, FOLDER_NAME, RUN_FOLDER_EXPORT, file_list_of, file_name_safe, run_folder_build, run_folder_write_folder, run_folder_write_into, run_folder_zip, zip_file_name
    if container not in CONTAINER_LIST:
        raise invalid(f'a folder is written as one of {", ".join(CONTAINER_LIST)}')
    if container in ('folder', 'into') and not path:
        raise invalid('say the folder it is written into (path)')
    built = run_folder_build(ctx.project, plan, exec, pair, through, actionList, description, isSecretTaken, folder, planFileName, connectionFileName, outputFolder, outputFolderField, excelSameCell,
                             isConnectionTaken or container != 'into', actionOutputFolder, autoExcel, actionOutputFolderDefault)
    said = {key: built[key] for key in ('actionCount', 'connectionCount', 'secretLackList', 'isSecretIn', 'folder')}
    said.update({'container': container, 'planFile': next(one['name'] for one in built['entryList'] if one['kind'] == 'plan'),
                 'connectionFileList': [{'id': one['id'], 'name': one['label'], 'file': one['name'], 'sideList': one['sideList']} for one in built['entryList'] if one['kind'] == 'connection']})
    if container == 'into':
        written = run_folder_write_into(built, path)
        return {**said, **written, 'fileList': [os.path.relpath(one, written['path']).replace(os.sep, '/') for one in written['writtenList']]}
    said['fileList'] = [name for name, _data in file_list_of(built)]
    # the folder named by a person, else by its plan
    folder_name = folderName or file_name_safe(built['name'], FOLDER_NAME)
    if container == 'folder':
        return {**said, 'path': run_folder_write_folder(built, path, folder_name)}
    data = run_folder_zip(built, folder_name)
    if path:
        from dmt.file.file_pack import file_write_whole
        target = os.path.realpath(os.path.expanduser(path if path.lower().endswith('.zip') else f'{path}.zip'))
        file_write_whole(target, data)
        if built['isSecretIn']:
            os.chmod(target, 0o600)
        return {**said, 'path': target}
    from dmt.util.export_file import export_write
    file_name = zip_file_name(built['name'])
    return {**said, 'fileName': file_name, 'exportId': export_write(ctx.project, RUN_FOLDER_EXPORT, data, '.zip', {'fileName': file_name})}


@api('check/run-folder/download', 'a zip check/run-folder/write made, to download once: { fileName, mimeType, base64 }. It may hold passwords, so it is not kept')
def api_check_run_folder_download(ctx, exportId: str):
    import os
    from dmt.check.check_run_folder import RUN_FOLDER_EXPORT
    from dmt.util.export_file import export_read
    out = export_read(ctx.project, RUN_FOLDER_EXPORT, exportId, '.zip', 'execution tool.zip', 'the zip was downloaded already: prepare it again')
    for extension in ('.zip', '.json'):
        file = os.path.join(ctx.project.path(*RUN_FOLDER_EXPORT), exportId + extension)
        if os.path.exists(file):
            os.remove(file)
    return {**out, 'mimeType': 'application/zip'}


@api('check/plan/move', 'a check plan put in another place among the check plans of its data folder: right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the plans it passes), kept beside its versions: no version and no change of it')
def api_check_plan_move(ctx, id: str, before: str = '', after: str = ''):
    from dmt.check.check_plan import plan_move
    return plan_move(ctx.project, id, before, after)


@api('check/plan/update', 'the name, description, note of a check plan; its options (batchSize, pageSize, maxConcurrency, sampleMax, retryMax); the order of its actions')
def api_check_plan_update(ctx, id: str, name: Optional[str] = None, description: Optional[str] = None, note: Optional[str] = None, option: Optional[dict] = None,
                          actionIdList: Optional[List[str]] = None):
    from dmt.check.check_plan import plan_update
    return plan_update(ctx.project, id, {'name': name, 'description': description, 'note': note, 'option': option, 'actionIdList': actionIdList})


@api('check/plan/remove', 'a check plan taken out with its versions and its scopes; the executions made from it keep what they froze, and depend on nothing of it')
def api_check_plan_remove(ctx, id: str):
    from dmt.check.check_plan import plan_remove
    return {'removedList': plan_remove(ctx.project, id)}


@api('check/plan/param/set', 'a parameter of a check plan added, or the one of its id bound anew (to another instance of its type, or to none): { id?, type: database, database?, connection? | pool? } or { id?, type: mig-plan, plan? }')
def api_check_plan_param_set(ctx, id: str, param: dict):
    from dmt.check.check_plan import plan_param_set
    return plan_param_set(ctx.project, id, param)


@api('check/plan/param/remove', 'a parameter nothing of the plan uses taken out')
def api_check_plan_param_remove(ctx, id: str, param: str):
    from dmt.check.check_plan import plan_param_remove
    return plan_param_remove(ctx.project, id, param)


@api('check/plan/table/list', 'without param, the tables of a check plan (each a table of its own, assumed to be in a database parameter, kept in versions, with the actions reading it and what it is against its database as read); with a database parameter, what a form offers of it: its tables and option sets of concern, the plan\'s own there over its database as read')
def api_check_plan_table_list(ctx, id: str, param: str = ''):
    from dmt.check.check_plan import plan_table_list
    return plan_table_list(ctx.project, id, param)


@api('check/plan/table/get', 'a table of a check plan (table: its id) with its versions, the definition of one (version; not said: the latest), the actions reading it, what differs from its database as read; or with param and a logical name, that table among the definitions of the parameter (the plan\'s first, then its database as read): the table a lookup refers to')
def api_check_plan_table_get(ctx, id: str, table: str, param: str = '', version: Any = None):
    from dmt.check.check_plan import plan_table_get
    return plan_table_get(ctx.project, id, table, param, version)


@api('check/plan/table/add', 'a table taken into a check plan, assumed to be in a database parameter (param), copied once and following none of it: copyFrom { param | database, table } (a database as read), { table, version? } (another table of the plan), { definition, file? } (written whole: a table of a file); none: written new with its logical name')
def api_check_plan_table_add(ctx, id: str, param: str, copyFrom: Optional[dict] = None, logical: str = '', name: str = '', note: str = ''):
    from dmt.check.check_plan import plan_table_add
    return plan_table_add(ctx.project, id, param, copyFrom, logical, name, note)


@api('check/plan/table/set', 'a table of a check plan changed: patch { param? (another database parameter it is assumed to be in), note?, logical?, name?, entitySet?, primaryId?, primaryName? } (of its latest version; the versions before are kept as they were)')
def api_check_plan_table_set(ctx, id: str, table: str, patch: dict):
    from dmt.check.check_plan import plan_table_set
    return plan_table_set(ctx.project, id, table, patch)


@api('check/plan/table/column/set', 'a column of the latest version of a table of a check plan written: data { logical, name, type, choice?, targetList? }; column: its logical name before (none: a new column)')
def api_check_plan_table_column_set(ctx, id: str, table: str, data: dict, column: str = ''):
    from dmt.check.check_plan import plan_table_column_set
    return plan_table_column_set(ctx.project, id, table, data, column)


@api('check/plan/table/column/remove', 'a column taken out of the latest version of a table of a check plan')
def api_check_plan_table_column_remove(ctx, id: str, table: str, column: str):
    from dmt.check.check_plan import plan_table_column_remove
    return plan_table_column_remove(ctx.project, id, table, column)


@api('check/plan/table/version/add', 'a new version of a table of a check plan, the latest from then on: the latest copied, or (isRead) copied again from its database as read; isMoved: every action reading the table reads it')
def api_check_plan_table_version_add(ctx, id: str, table: str, note: str = '', isRead: bool = False, isMoved: bool = False):
    from dmt.check.check_plan import plan_table_version_add
    return plan_table_version_add(ctx.project, id, table, note, isRead, isMoved)


@api('check/plan/table/use', 'the actions reading a table of a check plan (actionList: those alone; side: on that side) moved to one of its versions: what each expects is held against it')
def api_check_plan_table_use(ctx, id: str, table: str, version: Any, actionList: Optional[List[str]] = None, side: str = ''):
    from dmt.check.check_plan import plan_table_use
    return plan_table_use(ctx.project, id, table, version, actionList, side)


@api('check/plan/table/remove', 'a table taken out of a check plan; refused while an action reads it')
def api_check_plan_table_remove(ctx, id: str, table: str):
    from dmt.check.check_plan import plan_table_remove
    return plan_table_remove(ctx.project, id, table)


@api('check/plan/choice/copy', 'option sets copied into a check plan from the database a parameter is bound to, as read (choiceList: their names), assumed to be in that parameter')
def api_check_plan_choice_copy(ctx, id: str, param: str, choiceList: List[str]):
    from dmt.check.check_plan import plan_choice_copy
    return plan_choice_copy(ctx.project, id, param, choiceList)


@api('check/plan/table-map/list', 'the table maps and option set mappings of a migration plan parameter: what an action may take its rules from')
def api_check_plan_table_map_list(ctx, id: str, param: str):
    from dmt.check.check_plan import plan_table_map_list
    return plan_table_map_list(ctx.project, id, param)


@api('check/plan/action/add', 'actions added: { from: table-map, param, mapList } one per table map of a migration plan parameter; { source: { param, table }, target: { param, table }, kind? } one for a pair of tables, its rules proposed from the names; { action } one written whole')
def api_check_plan_action_add(ctx, id: str, add: dict):
    from dmt.check.check_plan import plan_action_add
    return plan_action_add(ctx.project, id, add)


@api('check/plan/action/get', 'one action as written and as resolved, its problems, its two tables with the option sets their columns use')
def api_check_plan_action_get(ctx, id: str, action: str):
    from dmt.check.check_plan import plan_action_get
    return plan_action_get(ctx.project, id, action)


@api('check/plan/action/set', 'an action written whole: { kind, name?, source, target, filter?, identify, column, batchSize?, isDisabled?, note? }')
def api_check_plan_action_set(ctx, id: str, action: str, data: dict):
    from dmt.check.check_plan import plan_action_set
    return plan_action_set(ctx.project, id, action, data)


@api('check/plan/action/inline', 'what an action takes from a table map written into it (its rules, how rows are found), so it can be changed')
def api_check_plan_action_inline(ctx, id: str, action: str):
    from dmt.check.check_plan import plan_action_inline
    return plan_action_inline(ctx.project, id, action)


@api('check/plan/action/remove', 'an action taken out of its plan')
def api_check_plan_action_remove(ctx, id: str, action: str):
    from dmt.check.check_plan import plan_action_remove
    return plan_action_remove(ctx.project, id, action)


@api('check/plan/action/run', 'an action of a plan run now as the function it is, nothing kept: its receipt. rowMax: the first rows alone, as one batch (a trial)')
def api_check_plan_action_run(ctx, id: str, action: str, rowMax: Optional[int] = None):
    from dmt.check.check_plan import CheckPlan
    plan = CheckPlan(ctx.project, id)
    found = plan.action_find(action)
    if found is None:
        raise invalid(f'the plan has no action {action}')
    said = {'paramList': plan.param_list, 'choiceMapList': [{'key': key, **one} for key, one in plan.choice_map_list()], 'option': plan.data.get('option') or {},
            'tableList': plan.table_list, 'choiceList': plan.data.get('choiceList') or [], 'action': {key: value for key, value in found.items() if key != 'id'}}
    return _action_run(ctx.project, said, rowMax)


@api('check/action/run', 'a check action run with everything it needs given, nothing kept: spec { paramList, tableList?, choiceList?, choiceMapList?, option?, action } → its receipt (a side { param, table } is taken from its database as read)')
def api_check_action_run(ctx, spec: dict, rowMax: Optional[int] = None):
    return _action_run(ctx.project, spec, rowMax)


def _action_run(project, said: dict, row_max: Optional[int]) -> dict:
    from dmt.check.check_action import action_run_once
    from dmt.check.check_plan import spec_of_anonymous
    from dmt.driver.registry import driver_of_connection, driver_of_pool
    spec, param_list, resolver = spec_of_anonymous(project, said)
    param_by = {one['id']: one for one in param_list}
    driver_by, env = {}, {}
    try:
        for side in ('source', 'target'):
            param = param_by[spec[side]['param']]
            if param['id'] not in driver_by:
                driver_by[param['id']] = driver_of_pool(project, param['pool']) if param.get('pool') else driver_of_connection(project, param['connection'])
            env[side] = driver_by[param['id']]
        env.update({'pageSize': resolver.option.get('pageSize'), 'rowMax': row_max})
        receipt = action_run_once(spec, env, int(resolver.option.get('sampleMax', 100)))
    finally:
        for driver in driver_by.values():
            driver.close()
    return {'receipt': receipt, 'problemList': resolver.problem_list}


@api('check/plan/choice/get', 'an option set of a database parameter with its options, as the active reading of the database has it')
def api_check_plan_choice_get(ctx, id: str, param: str, choice: str):
    from dmt.check.check_plan import plan_choice_get
    return plan_choice_get(ctx.project, id, param, choice)


@api('check/plan/choice/propose', 'an option set map proposed for two option sets of database parameters: options paired by value, then by label')
def api_check_plan_choice_propose(ctx, id: str, source: dict, target: dict):
    from dmt.check.check_plan import plan_choice_propose
    return plan_choice_propose(ctx.project, id, source, target)


@api('check/plan/choice/set', 'an option set map of the plan made or replaced: { name, source: { param, choice }, target: { param, choice }, optionList, onMissing }')
def api_check_plan_choice_set(ctx, id: str, map: dict, key: str = ''):
    from dmt.check.check_plan import plan_choice_set
    return plan_choice_set(ctx.project, id, map, key)


@api('check/plan/choice/import', 'an option set mapping of a migration plan parameter copied into the plan under a name of its own (name: an alias): its option sets those of the database parameters standing for the migration plan\'s databases')
def api_check_plan_choice_import(ctx, id: str, param: str, key: str, name: str = ''):
    from dmt.check.check_plan import plan_choice_import
    return plan_choice_import(ctx.project, id, param, key, name)


@api('check/plan/choice/remove', 'an option set map of the plan no action uses taken out')
def api_check_plan_choice_remove(ctx, id: str, key: str):
    from dmt.check.check_plan import plan_choice_remove
    return plan_choice_remove(ctx.project, id, key)


# ---------- check executions

@api('check/exec/list', 'the check executions of the workspace, with their states and counts')
def api_check_exec_list(ctx):
    from dmt.check.check_exec import exec_list
    return {'execList': exec_list(ctx.project)}


@api('check/exec/get', 'a check execution: its state and why, its actions each with its batches and counts, its runs')
def api_check_exec_get(ctx, id: str):
    from dmt.check.check_exec import CheckExec
    return CheckExec(ctx.project, id).describe(is_detailed=True)


@api('check/exec/create', 'an execution of a check plan as it is now: the plan resolved and frozen into a resource of its own, which says where it came from (the plan, its version) and depends on nothing of it; the version is kept as it was from then on; refused while the plan has an error')
def api_check_exec_create(ctx, plan: str, name: str = ''):
    from dmt.check.check_exec import exec_create
    return exec_create(ctx.project, plan, name)


@api('check/exec/derive', 'an execution derived from another: the rows of some outcomes it found (outcomeList; none: those that are a problem) gathered across its batches into a set of rows per action, checked again by the actions chosen (actionList; none: every one holding such rows, and a row count that differed), in the plan it froze narrowed to them. It says where it came from and follows none of it. isPreview: what would be made, nothing made. Refused for an execution holding no plan as frozen, or going')
def api_check_exec_derive(ctx, id: str, outcomeList: Optional[List[str]] = None, actionList: Optional[List[str]] = None, name: str = '', isPreview: bool = False):
    from dmt.check.check_derive import derive_preview, exec_derive
    if isPreview:
        return derive_preview(ctx.project, id, outcomeList, actionList)
    return exec_derive(ctx.project, id, outcomeList, actionList, name)


@api('check/exec/update', 'the name or the note of a check execution')
def api_check_exec_update(ctx, id: str, name: Optional[str] = None, note: Optional[str] = None):
    from dmt.check.check_exec import exec_update
    return exec_update(ctx.project, id, {'name': name, 'note': note})


@api('check/exec/run', 'a run of a check execution: detached by default (a process of its own); goes on from where the last run was')
def api_check_exec_run(ctx, id: str, isDetached: bool = True):
    from dmt.check.check_exec import CheckExec
    one = CheckExec(ctx.project, id)
    return one.run_detached() if isDetached else one.run()


@api('check/exec/pause', 'the run pauses: the batches going end at their next page, and are done again by the next run')
def api_check_exec_pause(ctx, id: str):
    from dmt.check.check_exec import CheckExec
    return CheckExec(ctx.project, id).pause(ctx.caller)


@api('check/exec/frozen', 'the plan a check execution froze, a resource of its own: where it came from, its document with every definition it used, its parameters, the spec of every action, what was left out and why, the plan as its page draws it (view)')
def api_check_exec_frozen(ctx, id: str):
    from dmt.check.check_exec import CheckExec
    return CheckExec(ctx.project, id).frozen()


@api('check/exec/receipt', 'the receipt of one action of a check execution: its batches, its counts, the first rows of each outcome that is a problem')
def api_check_exec_receipt(ctx, id: str, action: str):
    from dmt.check.check_exec import CheckExec
    return CheckExec(ctx.project, id).receipt(action)


@api('check/exec/outcome/list', 'the outcomes of the rows of an action: of an outcome (same, different, missing, ambiguous, failed) or of several (outcomeList), of a batch; with how many rows of each outcome the action or the batch holds (countByOutcome); isSideBySide: with the rows that are not the same side by side (sideBySide)')
def api_check_exec_outcome_list(ctx, id: str, action: str, outcome: Optional[str] = None, batch: Optional[int] = None, limit: int = 500, offset: int = 0, outcomeList: Optional[List[str]] = None,
                                isSideBySide: bool = False):
    from dmt.check.check_exec import CheckExec
    return CheckExec(ctx.project, id).outcome_list(action, outcomeList if outcomeList is not None else outcome, batch, limit, offset, bool(isSideBySide))


@api('check/exec/row', 'one row of an action whole (row: the id of its row of the source): what its run recorded of it (row), and the row of the source and the rows of the target it was held against read again now through what the parameters of the execution are bound to, every column of each table as the plan\'s tables describe it, each pair of columns judged again as a batch judges it (same, differs, not judged, not compared; how a row is found first); now: how it judges now, isChanged: otherwise than when it was checked. A database that cannot be reached is said (readWhy), never an error')
def api_check_exec_row(ctx, id: str, action: str, row: str):
    from dmt.check.check_exec import CheckExec
    return CheckExec(ctx.project, id).row(action, row)


@api('check/exec/report', 'the report of a check execution: the item written when it completed, else as it is now (isLive)')
def api_check_exec_report(ctx, id: str):
    from dmt.check.check_exec import CheckExec
    return CheckExec(ctx.project, id).report()


@api('check/exec/export', 'the report of a check execution written as a pack of one, at any moment (complete or not): to a path, or for a browser to download (pack/download); with the plan as frozen (isPlan) and the execution as it was with every row (isExec), each as asked; isLocked: the pack locked (the hash of every file kept in it)')
def api_check_exec_export(ctx, id: str, isPlan: bool = False, isExec: bool = False, container: Optional[str] = None, path: Optional[str] = None, fileName: Optional[str] = None,
                          isLocked: bool = False):
    from dmt.check.check_report import report_export
    return report_export(ctx.project, id, bool(isPlan), bool(isExec), container, path, fileName, bool(isLocked))


@api('check/exec/excel/export', 'the selected actions of a check execution exported to an Excel workbook (.xlsx), one sheet per action in a side-by-side layout')
def api_check_exec_excel_export(ctx, id: str, actionList: List[dict], language: str = 'en', includeSummary: bool = True, sameCell: Optional[str] = None, path: Optional[str] = None, fileName: Optional[str] = None):
    from dmt.check.check_excel_export import exec_excel_export
    return exec_excel_export(ctx.project, id, actionList, language, bool(includeSummary), path, fileName, sameCell)


@api('check/report/excel/export', 'the selected actions of a check report exported to an Excel workbook (.xlsx), one sheet per action in a side-by-side layout')
def api_check_report_excel_export(ctx, key: str, actionList: List[dict], language: str = 'en', includeSummary: bool = True, sameCell: Optional[str] = None, path: Optional[str] = None, fileName: Optional[str] = None):
    from dmt.check.check_excel_export import report_excel_export
    return report_excel_export(ctx.project, key, actionList, language, bool(includeSummary), path, fileName, sameCell)


@api('check/excel/download', 'an exported check Excel workbook downloaded by exportId')
def api_check_excel_download(ctx, exportId: str):
    from dmt.check.check_excel_export import excel_download
    return excel_download(ctx.project, exportId)


@api('check/exec/export/size', 'what the execution as it was adds to a report file: its run folder (how many files, how large, how many rows)')
def api_check_exec_export_size(ctx, id: str):
    from dmt.check.check_report import export_size
    return export_size(ctx.project, id)


@api('check/report/list', 'the check reports read from files here (opened as External, or imported): what each says of itself, and what its file holds with it')
def api_check_report_list(ctx):
    from dmt.check.check_report import report_list
    return {'reportList': report_list(ctx.project)}


@api('check/report/get', 'a check report read from a file: the report as it was written (its receipts, runs, log, errors), and whether its file holds the plan and the execution')
def api_check_report_get(ctx, key: str):
    from dmt.check.check_report import report_get
    return report_get(ctx.project, key)


@api('check/report/plan', 'the plan the execution of a report froze, as its file holds it (refused when it was written without it)')
def api_check_report_plan(ctx, key: str):
    from dmt.check.check_report import report_plan
    return report_plan(ctx.project, key)


@api('check/report/exec', 'the execution of a report as it was when the report was written: what its page drew then (refused when it was written without it)')
def api_check_report_exec(ctx, key: str):
    from dmt.check.check_report import report_exec
    return report_exec(ctx.project, key)


@api('check/report/receipt', 'the receipt of one action of a check report read from a file; isRowRead: whether every row of it can be read (its file holds the execution)')
def api_check_report_receipt(ctx, key: str, action: str):
    from dmt.check.check_report import report_receipt
    return report_receipt(ctx.project, key, action)


@api('check/report/outcome/list', 'the outcomes of the rows of an action of a report, from the run folder its file carries (written with the execution): of an outcome or of several (outcomeList), of a batch; with countByOutcome; isSideBySide: with the rows that are not the same side by side (sideBySide)')
def api_check_report_outcome_list(ctx, key: str, action: str, outcome: Optional[str] = None, batch: Optional[int] = None, limit: int = 500, offset: int = 0, outcomeList: Optional[List[str]] = None,
                                  isSideBySide: bool = False):
    from dmt.check.check_report import report_outcome_list
    return report_outcome_list(ctx.project, key, action, outcomeList if outcomeList is not None else outcome, batch, limit, offset, bool(isSideBySide))


@api('check/report/row', 'one row of an action of a check report read from a file whole (row: the id of its row of the source): a report reaches no database, so what its run recorded of the row (row: from the run folder its file carries, else the first rows of each outcome its receipt carries), its pairs of columns as recorded, the columns of each table of the plan as frozen when the file holds it, and why the rest cannot be read (readWhy)')
def api_check_report_row(ctx, key: str, action: str, row: str):
    from dmt.check.check_report import report_row
    return report_row(ctx.project, key, action, row)


@api('check/report/remove', 'a check report imported taken out, with its run folder (one opened from its file is closed instead)')
def api_check_report_remove(ctx, key: str):
    from dmt.check.check_report import report_remove
    return report_remove(ctx.project, key)


@api('check/exec/remove', 'a check execution taken out, with its run folder')
def api_check_exec_remove(ctx, id: str):
    from dmt.check.check_exec import exec_remove
    exec_remove(ctx.project, id)
    return {'id': id}


# ---------- a pack of Migration check input (doc/chk_impl_input.md#read-by-the-migration-check)

@api('check/input/inspect', 'what a pack of Migration check input holds, nothing written: its resources with their problems counted, what its format refused, what it names and lacks, its plans, the actions no plan of it names, and the base resources it carries (a connection, a pool, a database: entryList, each with what it is to this workspace)')
def api_check_input_inspect(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None):
    from dmt.check.check_input_import import input_inspect, pack_source_read
    data, file_name = pack_source_read(path, content, name)
    return input_inspect(data, file_name, ctx.project)


@api('check/input/import', 'a pack of Migration check input made resources of the Migration check: mode plan, a new migration check plan per plan of the pack (its two databases bound to nothing yet); mode into, its actions added to the plan named (into), with the option set mappings they go through; mode base, the base resources it carries alone. pickList: only these of the pack ([{ kind, id }]: plans, or actions); paramBySide: the database parameter of the plan each side of the actions is assumed to be in. carriedList: the base resources of the pack taken into this workspace first (their ids as entries, [resource:{kind}:{key}]: a connection, a pool, a database with what was read of it), each a copy as Import of its file makes one')
def api_check_input_import(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None, mode: str = 'plan', into: str = '', pickList: Optional[List[dict]] = None,
                           paramBySide: Optional[dict] = None, carriedList: Optional[List[str]] = None):
    from dmt.check.check_input_import import input_import, pack_source_read
    data, file_name = pack_source_read(path, content, name)
    return input_import(ctx.project, data, file_name, mode, into, pickList, paramBySide, carriedList)
