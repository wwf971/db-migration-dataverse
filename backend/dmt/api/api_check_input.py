"""The apis of the tool Migration check input (doc/chk_impl_input.md#the-apis): the input workspace, its
resources, packs, the tables found for an action, a resource as an Excel workbook.

    check-input/workspace               the input workspace (made the first time): its folder, what it is
    check-input/format                  what the format says: its kinds and the values each list holds
    check-input/graph                   the resources of the tool as a graph of the root /check-input
    check-input/resource/list|get|create|update|duplicate|remove|move
    check-input/entry/tree              everything the workspace holds that is handed on, as one tree: the
                                        resources of the tool, the base resources, the things of its plugins
    check-input/pack/select|export|download|inspect|import
    check-input/table/search|take|referred, check-input/rule/propose, check-input/choice/take
    check-input/excel/export|download

Every api but the first two works on the input workspace alone (InputStore refuses another project): the
tools that run something hold no input resource, and take them as a pack (check/input/*: api_check.py).
"""
from __future__ import annotations

import base64
import binascii
import os
from typing import List, Optional

from dmt.api.registry import api
from dmt.check_input import input_plugin  # noqa: F401 (declares the tool as a host of plugins: doc/dmt_core_plugin.md)
from dmt.core.error import invalid, not_found
from dmt.util.export_file import export_read, export_write, file_name_check

EXPORT_FOLDER_PACK = ('export', 'check-input-pack')
EXPORT_FOLDER_EXCEL = ('export', 'check-input-excel')


def _store(ctx):
    from dmt.check_input.input_store import InputStore
    return InputStore(ctx.project)


@api('check-input/workspace', 'the input workspace: the folder Migration check input keeps everything in, apart from every other workspace; made the first time it is asked for', is_project=False)
def api_workspace(ctx):
    from dmt.check_input.input_home import input_dir, input_project
    from dmt.check_input.input_store import FOLDER
    project = input_project()
    return {**project.describe(), 'role': project.data.get('role'), 'dataDir': input_dir(), 'resourceDir': project.path(FOLDER)}


@api('check-input/format', 'the format of the resources of the input tool: its name, its kinds, and the values each of its lists holds', is_project=False)
def api_format(ctx):
    from dmt.check_input import input_format as f
    from dmt.check_input.input_pack import CONFLICT_LIST, PACK_FORMAT
    return {'format': f.FORMAT, 'packFormat': PACK_FORMAT, 'kindList': [{'id': kind, 'label': f.KIND_LABEL[kind], 'labelMany': f.KIND_LABEL_MANY[kind]} for kind in f.KIND_LIST],
            'checkList': f.CHECK_LIST, 'identifyByList': f.IDENTIFY_BY_LIST, 'compareList': f.COMPARE_LIST, 'lookupByList': f.LOOKUP_BY_LIST, 'choiceByList': f.CHOICE_BY_LIST,
            'onMissingList': f.ON_MISSING_LIST, 'filterOpList': f.FILTER_OP_LIST, 'stepOpList': f.STEP_OP_LIST, 'columnTypeList': f.COLUMN_TYPE_LIST, 'scopeTypeList': f.SCOPE_TYPE_LIST,
            'planOptionLimit': {key: {'min': low, 'max': high} for key, (low, high) in f.PLAN_OPTION_LIMIT.items()}, 'conflictList': CONFLICT_LIST}


@api('check-input/graph', 'the resources of the tool Migration check input as a graph of the root /check-input: the plans, actions, scopes and option set mappings written, and the base resources tables are found through')
def api_graph(ctx):
    from dmt.check_input.input_graph import input_graph
    return input_graph(ctx.project)


# ---------- resources

def _summary(store, resource: dict, everything: dict) -> dict:
    from dmt.check_input.input_format import name_shown
    from dmt.check_input.input_pack import summary_text
    from dmt.check_input.input_problem import problem_count_of, problem_list_of
    count = problem_count_of(problem_list_of(resource, store.find))
    out = {'kind': resource['kind'], 'id': resource['id'], 'name': resource.get('name') or '', 'nameShown': name_shown(resource) or '', 'description': resource.get('description') or '',
           'summary': summary_text(resource), 'timeCreated': resource.get('timeCreated'), 'timeUpdated': resource.get('timeUpdated'), 'errorCount': count['error'], 'warningCount': count['warning'],
           'usedByList': store.used_by(resource['kind'], resource['id'], everything)}
    if resource.get('problem'):
        out['problem'] = resource['problem']
    if resource['kind'] == 'action':
        out['check'] = resource.get('check')
        out['tableBySide'] = {side: {key: ((resource.get(side) or {}).get('table') or {}).get(key) or '' for key in ('logical', 'name')} for side in ('source', 'target')}
        out['columnCount'] = len(resource.get('columnList') or [])
        out['comparedCount'] = sum(1 for rule in resource.get('columnList') or [] if rule.get('compare') != 'ignore')
        out['identifyBy'] = (resource.get('identify') or {}).get('by')
        out['isDisabled'] = bool(resource.get('isDisabled'))
    if resource['kind'] == 'plan':
        out['actionCount'] = len(resource.get('actionList') or [])
        out['sideName'] = {side: (resource.get(side) or {}).get('name') or '' for side in ('source', 'target')}
    if resource['kind'] == 'scope':
        out['type'] = resource.get('type')
        out['itemCount'] = len(resource.get('itemList') or [])
        out['groupCount'] = len(resource.get('groupList') or [])
    if resource['kind'] == 'choice-map':
        out['pairCount'] = len(resource.get('optionList') or [])
        out['choiceBySide'] = {side: (resource.get(side) or {}).get('choice') or '' for side in ('source', 'target')}
    return out


@api('check-input/resource/list', 'the resources of the input workspace, of one kind or of every kind: each with what it holds in short, its problems counted, what names it')
def api_resource_list(ctx, kind: Optional[str] = None):
    from dmt.check_input.input_format import KIND_LIST, kind_check
    store = _store(ctx)
    everything = store.everything()
    kind_list = [kind_check(kind)] if kind else KIND_LIST
    return {'resourceList': [_summary(store, one, everything) for one_kind in kind_list for one in everything[one_kind]], 'countByKind': {one_kind: len(everything[one_kind]) for one_kind in KIND_LIST}}


def _detail(store, resource: dict) -> dict:
    from dmt.check_input.input_format import name_shown, reference_list
    from dmt.check_input.input_problem import problem_list_of
    named = []
    ref_list = [] if resource.get('problem') else reference_list(resource)
    # what every resource named is to the others is told from one reading of the workspace
    everything = store.everything() if ref_list else {}
    for ref_kind, ref_id, ref_name, where in ref_list:
        found = store.find(ref_kind, ref_id)
        named.append({'kind': ref_kind, 'id': ref_id, 'name': (name_shown(found) or ref_id) if found else (ref_name or ref_id), 'where': where, 'isFound': bool(found),
                      **({'summary': _summary(store, found, everything)} if found else {})})
    return {'resource': resource, 'nameShown': name_shown(resource) or '', 'problemList': problem_list_of(resource, store.find), 'usedByList': store.used_by(resource['kind'], resource['id']), 'namedList': named}


@api('check-input/resource/get', 'one resource as its file says it, with what it lacks (problemList), what names it and what it names (found here or not)')
def api_resource_get(ctx, kind: str, id: str):
    store = _store(ctx)
    return _detail(store, store.get(kind, id))


@api('check-input/resource/create', 'a resource made at once: an id of its own, a name (given, else one of its own; an action may stay without one), what is given of its kind')
def api_resource_create(ctx, kind: str, name: str = '', data: Optional[dict] = None):
    store = _store(ctx)
    return _detail(store, store.create(kind, data, name))


@api('check-input/resource/update', 'keys of a resource replaced (null takes one away); what it becomes is put in the form of the format, and refused whole when the format does not say it. A name changed follows where others name it')
def api_resource_update(ctx, kind: str, id: str, patch: dict):
    from dmt.check_input.input_format import name_shown
    store = _store(ctx)
    before = name_shown(store.get(kind, id))
    resource = store.update(kind, id, patch)
    if name_shown(resource) != before:
        store.name_follow(kind, id, name_shown(resource))
    return _detail(store, resource)


@api('check-input/resource/duplicate', 'a copy of a resource under an id of its own; what it names stays named')
def api_resource_duplicate(ctx, kind: str, id: str, name: str = ''):
    store = _store(ctx)
    return _detail(store, store.duplicate(kind, id, name))


@api('check-input/resource/remove', 'a resource removed: its file gone. What named it says so from then on; answers what named it')
def api_resource_remove(ctx, kind: str, id: str):
    return _store(ctx).remove(kind, id)


@api('check-input/resource/move', 'a resource put in another place among those of its kind: right before one (before), right after one (after), or last; its rank is written beside the files (and, the first time, those of the resources it passes), nothing of any resource')
def api_resource_move(ctx, kind: str, id: str, before: str = '', after: str = ''):
    return _store(ctx).move(kind, id, before, after)


# ---------- packs

def _bytes_of(path: Optional[str], content: Optional[str], name: Optional[str]):
    """(bytes, file name) of a file named by its path, or given as its bytes (base64: a browser has no path)"""
    if path:
        real = os.path.realpath(os.path.expanduser(str(path)))
        if not os.path.isfile(real):
            raise not_found(f'no file {real}')
        with open(real, 'rb') as stream:
            return stream.read(), os.path.basename(real)
    if content is None:
        raise invalid('a file is named by its path, or given as its content (base64)')
    try:
        return base64.b64decode(str(content), validate=True), str(name or '')
    except (binascii.Error, ValueError):
        raise invalid('the content of a file is given as base64')


@api('check-input/pack/select', 'what a pack of the resources chosen would hold: those chosen, what they name (with isNamedTaken), what is named and not here; each with its problems counted. Nothing written')
def api_pack_select(ctx, refList: List[dict], isNamedTaken: bool = True):
    from dmt.check_input.input_pack import pack_select
    store = _store(ctx)
    selected = pack_select(store, refList, bool(isNamedTaken))
    everything = store.everything()
    return {'resourceList': [_summary(store, one, everything) for one in selected['resourceList']], 'addedList': selected['addedList'], 'missingList': selected['missingList']}


@api('check-input/pack/export', 'what was chosen written as one pack (a zip): to a path, or into the export folder for a browser to download (check-input/pack/download). entryList: exactly these, in this order, each under the name given for the pack ([{ type?, kind, id, name? }]: a resource of the tool, a base resource, a thing of a plugin); or refList: resources of the tool ([{ kind, id }]), with what they name (isNamedTaken)')
def api_pack_export(ctx, refList: Optional[List[dict]] = None, name: str = '', description: str = '', isNamedTaken: bool = True, path: Optional[str] = None, fileName: Optional[str] = None,
                    entryList: Optional[List[dict]] = None):
    from dmt.check_input.input_pack import EXTENSION, pack_build, pack_build_entries, pack_file_name
    from dmt.file.file_pack import file_write_whole
    store = _store(ctx)
    built = pack_build_entries(store, entryList, name, description) if entryList is not None else pack_build(store, refList or [], name, description, bool(isNamedTaken))
    listed = built['manifest'].get('entryList') or []
    said = {'manifest': built['manifest'], 'addedList': built['addedList'], 'missingList': built['missingList'], 'problemList': built['problemList'], 'resourceCount': len(listed)}
    if path:
        target = os.path.realpath(os.path.expanduser(str(path)))
        if not os.path.splitext(target)[1]:
            target += EXTENSION
        file_write_whole(target, built['data'])
        return {**said, 'path': target, 'fileName': os.path.basename(target)}
    file_name = file_name_check(fileName, EXTENSION, 'the file name') or pack_file_name(name, listed)
    export_id = export_write(ctx.project, EXPORT_FOLDER_PACK, built['data'], EXTENSION, {'fileName': file_name, 'name': name, 'resourceCount': said['resourceCount']})
    return {**said, 'exportId': export_id, 'fileName': file_name}


@api('check-input/pack/download', 'a pack the export wrote, to download: { fileName, mimeType, base64 }')
def api_pack_download(ctx, exportId: str):
    from dmt.check_input.input_pack import EXTENSION
    out = export_read(ctx.project, EXPORT_FOLDER_PACK, exportId, EXTENSION, f'migration-check-input{EXTENSION}', 'the file of that export is gone: export it again')
    return {**out, 'mimeType': 'application/zip'}


@api('check-input/pack/inspect', 'what a pack holds, nothing written: each resource with its problems and what it is to the workspace (new, the same, differing), what the format refused, what it names and lacks')
def api_pack_inspect(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None):
    from dmt.check_input.input_pack import pack_describe, pack_read
    data, file_name = _bytes_of(path, content, name)
    return pack_describe(pack_read(data, file_name), _store(ctx))


@api('check-input/pack/import', 'what is picked of a pack taken into the input workspace: one whose id is free added, one here holding the same left, one here holding something else taken as chosen (onConflict: copy beside it, replace it, skip it; a base resource is never replaced). pickList: only these of the pack ([{ type?, kind, id }]); nameBy: { entry id: the name it gets here }')
def api_pack_import(ctx, path: Optional[str] = None, content: Optional[str] = None, name: Optional[str] = None, onConflict: str = 'copy', pickList: Optional[List[dict]] = None,
                    nameBy: Optional[dict] = None):
    from dmt.check_input.input_pack import pack_import, pack_read
    data, file_name = _bytes_of(path, content, name)
    return {**pack_import(_store(ctx), pack_read(data, file_name), onConflict, pickList, nameBy), 'fileName': file_name}


# ---------- everything the workspace holds, as entries

@api('check-input/entry/tree', 'everything the input workspace holds that a person makes, names, removes and hands on, as one tree: the kinds as folders (the resources of the tool, the base resources tables are found through, the things of its plugins), each entry with what goes with it into a pack and what it names otherwise')
def api_entry_tree(ctx):
    from dmt.check_input.input_entry import source_tree
    _store(ctx)
    return source_tree(ctx.project)


# ---------- tables from a database

@api('check-input/table/search', 'the tables of a database of the input workspace whose names hold the words typed, as its names were listed last: what an action offers while a table is typed (nothing kept of it)')
def api_table_search(ctx, database: str, text: str = '', limit: int = 40):
    from dmt.check_input.input_table import table_search
    _store(ctx)
    return table_search(ctx.project, database, text, limit)


@api('check-input/table/take', 'one table of a database with its columns and the option sets they use, as a side of an action keeps it: copied once (read from the database when never read, or with isLive), following nothing afterwards')
def api_table_take(ctx, database: str, table: str, isLive: bool = False):
    from dmt.check_input.input_table import side_take
    _store(ctx)
    return side_take(ctx.project, database, table, bool(isLive))


@api('check-input/table/referred', 'a table a lookup refers to, in the form of the format: the columns of its records, to pair them')
def api_table_referred(ctx, database: str, table: str):
    from dmt.check_input.input_table import table_referred
    _store(ctx)
    return table_referred(ctx.project, database, table)


@api('check-input/rule/propose', 'the rules of a pair of tables proposed from their columns (matched by names and types, each pair compared the way its types call for), in the form of the format', is_project=False)
def api_rule_propose(ctx, source: dict, target: dict, excludeList: Optional[List[str]] = None):
    from dmt.check_input.input_table import rule_propose
    return rule_propose(source, target, excludeList)


@api('check-input/choice/take', 'the option set of a column of a table of a database, as a side of an option set mapping keeps it')
def api_choice_take(ctx, database: str, table: str, column: str):
    from dmt.check_input.input_table import choice_take
    _store(ctx)
    return choice_take(ctx.project, database, table, column)


# ---------- Excel

@api('check-input/excel/export', 'a resource written as an Excel workbook, in the sheets of the design document of the migration check (a plan: its basic information, its actions, a sheet an action, its option set mappings): to a path, or into the export folder to download')
def api_excel_export(ctx, kind: str, id: str, language: str = 'ja', path: Optional[str] = None, fileName: Optional[str] = None):
    from dmt.check_input.input_excel import EXTENSION, workbook_bytes_of, workbook_file_name
    from dmt.file.file_pack import file_write_whole
    store = _store(ctx)
    resource = store.get(kind, id)
    if resource.get('problem'):
        raise invalid(f'{resource["problem"]}: put its file right first')
    data = workbook_bytes_of(resource, store.find, language)
    if path:
        target = os.path.realpath(os.path.expanduser(str(path)))
        if not os.path.splitext(target)[1]:
            target += EXTENSION
        file_write_whole(target, data)
        return {'path': target, 'fileName': os.path.basename(target)}
    file_name = file_name_check(fileName, EXTENSION, 'the file name') or workbook_file_name(resource, language)
    export_id = export_write(ctx.project, EXPORT_FOLDER_EXCEL, data, EXTENSION, {'fileName': file_name, 'kind': kind, 'id': id, 'language': language})
    return {'exportId': export_id, 'fileName': file_name}


@api('check-input/excel/download', 'a workbook the export wrote, to download: { fileName, mimeType, base64 }')
def api_excel_download(ctx, exportId: str):
    from dmt.check_input.input_excel import EXTENSION
    return export_read(ctx.project, EXPORT_FOLDER_EXCEL, exportId, EXTENSION, f'migration-check-input{EXTENSION}', 'the file of that export is gone: export it again')
