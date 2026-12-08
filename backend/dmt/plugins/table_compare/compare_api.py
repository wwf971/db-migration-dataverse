"""The apis of the plugin Table comparison (doc/dmt_impl_plugin_table_compare.md#the-apis). Each takes
`host` (the tool the instance is shown in) and `instance`, as every api of a plugin does
(doc/dmt_core_plugin.md#the-apis).

    plugin/table-compare/home                    what the instance holds: its comparisons, its results, the databases
    plugin/table-compare/get|create|update|duplicate|remove
    plugin/table-compare/table/search|take|referred, /rule/propose, /format
                                                 a table found by words in a database of the host and copied in once,
                                                 the rules proposed from the columns: the conveniences of the input tool
                                                 (dmt/check_input/input_table.py), asked of the host's databases
    plugin/table-compare/run { id?, comparison?, isWait? }   a run begun: its result (running; read again until it is not)
    plugin/table-compare/result/list|get|rows|keep|remove|cancel
    plugin/table-compare/result/excel { id, language, path? | fileName? }, /result/excel/download { exportId }
"""
from __future__ import annotations

import copy
from typing import List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid
from dmt.util.export_file import export_read, export_write, file_name_check

PLUGIN_ID = 'table-compare'
EXPORT_FOLDER = ('export', 'plugin-table-compare')


def _store(ctx, host: str, instance: str):
    from dmt.plugins.plugin_instance import instance_get
    from dmt.plugins.table_compare.compare_store import CompareStore
    return CompareStore(instance_get(ctx.project, host, instance, PLUGIN_ID))


def _database_patch(ctx, said) -> dict:
    """the databases of a comparison as they are written: each a reference (the id, the name it has now); null: none"""
    from dmt.check_input.input_format import SIDE_LIST
    from dmt.plugins.plugin_resource import ref_check, resource_ref
    if not isinstance(said, dict):
        raise invalid('the databases of a comparison are { source?, target? }')
    out = {}
    for side in SIDE_LIST:
        ref = ref_check(said.get(side), f'the {side} database')
        if ref:
            out[side] = resource_ref(ctx.project, 'database', ref['id'])
    return out


@api('plugin/table-compare/home', 'what an instance of the plugin Table comparison holds: its comparisons (each with its databases held against what is here, and what it lacks), its results, and the databases a table can be read from')
def api_home(ctx, host: str, instance: str):
    from dmt.plugins.plugin_resource import resource_list
    from dmt.plugins.table_compare.compare_store import SET_LIST, result_summary
    store = _store(ctx, host, instance)
    result_list = store.result.all()
    return {'instance': store.instance.describe(), 'comparisonList': [store.described(one, result_list) for one in store.comparison.all()], 'resultList': [result_summary(one) for one in result_list],
            'databaseList': resource_list(ctx.project, 'database'), 'setList': SET_LIST}


@api('plugin/table-compare/get', 'one comparison, with its databases held against what is here, what it still lacks (problemList) and its results')
def api_get(ctx, host: str, instance: str, id: str):
    store = _store(ctx, host, instance)
    return store.described(store.comparison.get(id))


@api('plugin/table-compare/create', 'a comparison made at once: an id of its own, a name of its own when none is given; data: { database?, action? } (an action of the format dmt.check-input/1: a row comparison '
     'written elsewhere is taken in as it is, the option set mappings it names copied into it)')
def api_create(ctx, host: str, instance: str, name: str = '', data: Optional[dict] = None):
    from dmt.plugins.table_compare.compare_store import action_check, mapping_localize
    store = _store(ctx, host, instance)
    body = {key: copy.deepcopy(value) for key, value in (data or {}).items() if key in ('description', 'database', 'action')}
    if body.get('database'):
        body['database'] = _database_patch(ctx, body['database'])
    body['action'], _copied = mapping_localize(ctx.project, action_check(body.get('action')))
    return store.described(store.comparison.create(body, name))


@api('plugin/table-compare/update', 'keys of a comparison replaced: name, description, database ({ source?, target? }: each written as a reference, null takes one away), action (its keys replaced one by one, '
     'null takes one away: source, target, filter, targetFilter, identify, columnList, batchSize). What it becomes is put in the form of the format, and refused whole when the format does not say it')
def api_update(ctx, host: str, instance: str, id: str, patch: dict):
    from dmt.check_input.input_format import SIDE_LIST
    from dmt.plugins.table_compare.compare_store import action_check, mapping_localize
    store = _store(ctx, host, instance)
    current = store.comparison.get(id)
    if current.get('problem'):
        raise invalid(f'{current["problem"]}: put its file right, or remove it')
    if not isinstance(patch, dict):
        raise invalid('a change is a mapping of keys')
    out = {key: patch[key] for key in ('name', 'description') if key in patch}
    if 'database' in patch:
        said = patch['database'] or {}
        database = dict(current.get('database') or {})
        written = _database_patch(ctx, said)
        for side in SIDE_LIST:
            if side in said:
                database.pop(side, None)
                if side in written:
                    database[side] = written[side]
        out['database'] = database
    copied: List[str] = []
    if 'action' in patch:
        if not isinstance(patch['action'], dict):
            raise invalid('a change of what is compared is a mapping of its keys')
        action = dict(current.get('action') or {})
        for key, value in patch['action'].items():
            if value is None:
                action.pop(key, None)
            else:
                action[key] = copy.deepcopy(value)
        out['action'], copied = mapping_localize(ctx.project, action_check(action))
    return {**store.described(store.comparison.update(id, out)), 'mappingCopiedList': copied}


@api('plugin/table-compare/duplicate', 'a copy of a comparison under an id of its own')
def api_duplicate(ctx, host: str, instance: str, id: str, name: str = ''):
    store = _store(ctx, host, instance)
    return store.described(store.comparison.duplicate(id, name))


@api('plugin/table-compare/remove', 'a comparison removed, with the result of its last run nobody kept; the results kept stay: each holds the comparison as it was')
def api_remove(ctx, host: str, instance: str, id: str):
    from dmt.plugins.table_compare.compare_store import comparison_remove
    return comparison_remove(_store(ctx, host, instance).instance, id)


# ---------- tables found in a database of the host (the conveniences of the input tool, on the host's databases)

def _database_id(ctx, host: str, database: str) -> str:
    from dmt.plugins.plugin_instance import host_checked
    from dmt.plugins.plugin_resource import resource_ref
    host_checked(ctx.project, host)
    return resource_ref(ctx.project, 'database', database)['id']


@api('plugin/table-compare/table/search', 'the tables of a database of the host whose names hold the words typed: an autocomplete')
def api_table_search(ctx, host: str, instance: str, database: str, text: str = '', limit: int = 40):
    from dmt.check_input.input_table import table_search
    return table_search(ctx.project, _database_id(ctx, host, database), text, limit)


@api('plugin/table-compare/table/take', 'one table of a database of the host with its columns and the option sets they use, as a side of a comparison keeps it: copied once, saying where it came from and following none of it')
def api_table_take(ctx, host: str, instance: str, database: str, table: str, isLive: bool = False):
    from dmt.check_input.input_table import side_take
    return side_take(ctx.project, _database_id(ctx, host, database), table, isLive)


@api('plugin/table-compare/table/referred', 'a table a lookup refers to, for the columns of its records')
def api_table_referred(ctx, host: str, instance: str, database: str, table: str):
    from dmt.check_input.input_table import table_referred
    return table_referred(ctx.project, _database_id(ctx, host, database), table)


@api('plugin/table-compare/rule/propose', 'the column rules of two tables proposed from their columns: what the Migration check proposes, in the form of the format', is_project=False)
def api_rule_propose(ctx, source: dict, target: dict, host: str = '', instance: str = ''):
    from dmt.check_input.input_table import rule_propose
    return rule_propose(source, target)


@api('plugin/table-compare/format', 'the lists of the format an action of a comparison is written in: the types of a column', is_project=False)
def api_format(ctx, host: str = '', instance: str = ''):
    from dmt.check_input import input_format as f
    from dmt.plugins.table_compare.compare_store import SET_LIST
    return {'format': f.FORMAT, 'columnTypeList': f.COLUMN_TYPE_LIST, 'setList': SET_LIST}


# ---------- a run and its results

def _comparison_of(store, id: Optional[str], comparison: Optional[dict]) -> dict:
    """the comparison a call works on: the one given as it is being written (put in its form), else the one kept"""
    from dmt.plugins.table_compare.compare_store import comparison_check
    if comparison is not None:
        if not isinstance(comparison, dict):
            raise invalid('a comparison is a mapping of its keys')
        return comparison_check({**comparison, 'id': id or 'draft'})
    if not id:
        raise invalid('name a comparison (id), or give one (comparison)')
    return store.comparison.get(id)


@api('plugin/table-compare/spec', 'a comparison compiled, nothing run: how its rows are found, the columns compared and those left out with why, what the resolver says; refused in words when it cannot run')
def api_spec(ctx, host: str, instance: str, id: Optional[str] = None, comparison: Optional[dict] = None):
    from dmt.plugins.table_compare.compare_run import compare_spec, spec_said
    store = _store(ctx, host, instance)
    spec, problem_list, note_list = compare_spec(ctx.project, _comparison_of(store, id, comparison))
    return {'spec': spec_said(spec), 'problemList': problem_list, 'noteList': note_list}


@api('plugin/table-compare/run', 'a comparison run on its two databases: the comparison kept (id), or one given (comparison, with id naming the one it is a draft of). Answers its result, running: read it again '
     '(plugin/table-compare/result/get) until its state is done, failed or cancelled; isWait: answered when it is over. The result of the run before of the same comparison that nobody kept is replaced')
def api_run(ctx, host: str, instance: str, id: Optional[str] = None, comparison: Optional[dict] = None, isWait: bool = False):
    from dmt.plugins.table_compare.compare_run import compare_run
    store = _store(ctx, host, instance)
    return compare_run(store, _comparison_of(store, id, comparison), owner=id or '', is_wait=bool(isWait))


@api('plugin/table-compare/result/list', 'the results of an instance, the latest first: of one comparison (owner) or of all; isKept: those a person kept alone')
def api_result_list(ctx, host: str, instance: str, owner: Optional[str] = None, isKept: Optional[bool] = None):
    from dmt.plugins.table_compare.compare_store import result_summary
    store = _store(ctx, host, instance)
    found = [one for one in store.result.all() if (owner is None or one.get('owner') == owner) and (isKept is None or bool(one.get('isKept')) == bool(isKept))]
    return {'resultList': [result_summary(one) for one in found]}


@api('plugin/table-compare/result/get', 'one result: the comparison as it was when it ran, the two databases and tables, how rows were found and columns compared, its state, its counts')
def api_result_get(ctx, host: str, instance: str, id: str):
    return _store(ctx, host, instance).result.get(id)


@api('plugin/table-compare/result/rows', 'rows of one set of a result (same, different, source-only, target-only, ambiguous, failed), a page of them: { set, rowList, offset, total }')
def api_result_rows(ctx, host: str, instance: str, id: str, set: str = 'different', offset: int = 0, limit: int = 100):
    from dmt.plugins.table_compare.compare_store import COUNT_KEY_BY_SET, SET_LIST
    store = _store(ctx, host, instance)
    if set not in SET_LIST:
        raise invalid(f'the rows of a result are of one of {", ".join(SET_LIST)}')
    result = store.result.get(id)
    row_set = store.result.row_set(id, set)
    is_running = result.get('state') == 'running'
    total = row_set.count_read() if is_running or COUNT_KEY_BY_SET[set] not in (result.get('count') or {}) else int(result['count'][COUNT_KEY_BY_SET[set]] or 0)
    return {'set': set, 'rowList': row_set.page(offset, limit), 'offset': max(0, int(offset)), 'total': total}


@api('plugin/table-compare/result/keep', 'a result kept under a name: it stays, with the comparison as it was, until a person removes it')
def api_result_keep(ctx, host: str, instance: str, id: str, name: str = ''):
    return _store(ctx, host, instance).result.keep(id, name)


@api('plugin/table-compare/result/remove', 'a result removed: its rows and what it froze')
def api_result_remove(ctx, host: str, instance: str, id: str):
    return _store(ctx, host, instance).result.remove(id)


@api('plugin/table-compare/result/cancel', 'a running result stopped: what it found so far stays')
def api_result_cancel(ctx, host: str, instance: str, id: str):
    return _store(ctx, host, instance).result.job_cancel(id)


@api('plugin/table-compare/result/excel', 'a result as an Excel workbook: what was compared and found, the rows of each outcome, and the comparison as it was. path: written there (the app); else into the export folder, downloaded by its id')
def api_result_excel(ctx, host: str, instance: str, id: str, language: str = 'ja', path: Optional[str] = None, fileName: Optional[str] = None):
    import os
    from dmt.plugins.table_compare.compare_excel import EXTENSION, workbook_bytes_of, workbook_file_name
    from dmt.util.fileio import bytes_write_atomic
    store = _store(ctx, host, instance)
    result = store.result.get(id)
    if result.get('state') == 'running':
        raise invalid('it is still running: export it when it is done')
    data = workbook_bytes_of(result, lambda name: store.result.row_set(id, name).iterate(), language)
    name = file_name_check(fileName, EXTENSION, 'Excel file name') or workbook_file_name(result, language)
    if path:
        target = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(os.path.dirname(target)):
            raise invalid(f'no folder {os.path.dirname(target)}')
        bytes_write_atomic(target, data)
        return {'path': target, 'fileName': os.path.basename(target), 'count': result.get('count')}
    export_id = export_write(ctx.project, EXPORT_FOLDER, data, EXTENSION, {'fileName': name, 'result': id, 'language': language})
    return {'exportId': export_id, 'fileName': name, 'count': result.get('count')}


@api('plugin/table-compare/result/excel/download', 'a workbook exported before, to download: { fileName, mimeType, base64 }')
def api_result_excel_download(ctx, host: str, instance: str, exportId: str):
    return export_read(ctx.project, EXPORT_FOLDER, exportId, '.xlsx', 'table-comparison.xlsx', 'that export is gone: export it again')
