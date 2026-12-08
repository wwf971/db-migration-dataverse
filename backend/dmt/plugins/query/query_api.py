"""The apis of the plugin Query (doc/dmt_impl_plugin_query.md#the-apis). Each takes `host` (the tool the
instance is shown in) and `instance`, as every api of a plugin does (doc/dmt_core_plugin.md#the-apis).

    plugin/query/home                         what the instance holds: its queries, its results, the databases to ask
    plugin/query/get|create|update|duplicate|remove
    plugin/query/translate { query }          the FetchXML a query is, with the problems of making it
    plugin/query/run { id?, query?, isWait? } a run begun: its result (running; read again until it is not)
    plugin/query/result/list|get|rows|keep|remove|cancel
    plugin/query/result/excel { id, language, path? | fileName? }, /result/excel/download { exportId }
"""
from __future__ import annotations

from typing import Optional

from dmt.api.registry import api
from dmt.core.error import invalid
from dmt.util.export_file import export_read, export_write, file_name_check

PLUGIN_ID = 'query'
EXPORT_FOLDER = ('export', 'plugin-query')


def _store(ctx, host: str, instance: str):
    from dmt.plugins.plugin_instance import instance_get
    from dmt.plugins.query.query_store import QueryStore
    return QueryStore(instance_get(ctx.project, host, instance, PLUGIN_ID))


@api('plugin/query/home', 'what an instance of the plugin Query holds: its queries (each with its database held against what is here), its results, and the databases a query can be asked of')
def api_home(ctx, host: str, instance: str):
    from dmt.plugins.plugin_resource import resource_list
    from dmt.plugins.query.query_store import LANGUAGE_LIST, ROW_MAX_DEFAULT, TEXT_DEFAULT, result_summary
    store = _store(ctx, host, instance)
    return {'instance': store.instance.describe(), 'queryList': [store.query_described(one) for one in store.query.all()], 'resultList': [result_summary(one) for one in store.result.all()],
            'databaseList': resource_list(ctx.project, 'database'), 'languageList': LANGUAGE_LIST, 'rowMaxDefault': ROW_MAX_DEFAULT, 'textDefault': TEXT_DEFAULT}


@api('plugin/query/get', 'one query, with its database held against what is here and its results')
def api_get(ctx, host: str, instance: str, id: str):
    store = _store(ctx, host, instance)
    return store.query_described(store.query.get(id))


@api('plugin/query/create', 'a query made at once: an id of its own, a name of its own when none is given, a text to start from')
def api_create(ctx, host: str, instance: str, name: str = '', data: Optional[dict] = None):
    from dmt.plugins.plugin_resource import ref_check, resource_ref
    from dmt.plugins.query.query_store import TEXT_DEFAULT
    store = _store(ctx, host, instance)
    body = dict(data or {})
    body.setdefault('language', 'sql')
    body.setdefault('text', TEXT_DEFAULT.get(body['language'], ''))
    if body.get('database'):
        body['database'] = resource_ref(ctx.project, 'database', ref_check(body['database'])['id'])
    return store.query_described(store.query.create(body, name))


@api('plugin/query/update', 'keys of a query replaced (null takes one away): its name, its text, what it is written in, its database (written as a reference: the id with the name it has now), the rows a run reads at most')
def api_update(ctx, host: str, instance: str, id: str, patch: dict):
    from dmt.plugins.plugin_resource import ref_check, resource_ref
    store = _store(ctx, host, instance)
    patch = dict(patch or {})
    if patch.get('database'):
        patch['database'] = resource_ref(ctx.project, 'database', ref_check(patch['database'])['id'])
    return store.query_described(store.query.update(id, patch))


@api('plugin/query/duplicate', 'a copy of a query under an id of its own')
def api_duplicate(ctx, host: str, instance: str, id: str, name: str = ''):
    store = _store(ctx, host, instance)
    return store.query_described(store.query.duplicate(id, name))


@api('plugin/query/remove', 'a query removed, with the result of its last run nobody kept; the results kept stay: each holds the query as it was')
def api_remove(ctx, host: str, instance: str, id: str):
    from dmt.plugins.query.query_store import query_remove
    return query_remove(_store(ctx, host, instance).instance, id)


def _query_of(store, id: Optional[str], query: Optional[dict]) -> dict:
    """the query a call works on: the one given as it is being written (put in its form), else the one kept"""
    from dmt.plugins.query.query_store import query_check
    if query is not None:
        if not isinstance(query, dict):
            raise invalid('a query is a mapping of its keys')
        return query_check({**query, 'id': id or 'draft'})
    if not id:
        raise invalid('name a query (id), or give one (query)')
    return store.query.get(id)


@api('plugin/query/translate', 'the FetchXML query a query is: of SQL its translation with the problems met (each with its place in the text), of FetchXML itself once it is well formed. Nothing is run')
def api_translate(ctx, host: str, instance: str, id: Optional[str] = None, query: Optional[dict] = None):
    from dmt.plugins.query.query_run import query_fetch
    store = _store(ctx, host, instance)
    return query_fetch(ctx.project, _query_of(store, id, query))


@api('plugin/query/run', 'a query run on its database: the query kept (id), or as it is being written (query, with id naming the one it is a draft of). Answers its result, running: read it again '
     '(plugin/query/result/get) until its state is done, failed or cancelled; isWait: answered when it is over. The result of the run before of the same query that nobody kept is replaced')
def api_run(ctx, host: str, instance: str, id: Optional[str] = None, query: Optional[dict] = None, isWait: bool = False):
    from dmt.plugins.query.query_run import query_run
    store = _store(ctx, host, instance)
    return query_run(store, _query_of(store, id, query), owner=id or '', is_wait=bool(isWait))


@api('plugin/query/result/list', 'the results of an instance, the latest first: of one query (owner) or of all; isKept: those a person kept alone')
def api_result_list(ctx, host: str, instance: str, owner: Optional[str] = None, isKept: Optional[bool] = None):
    from dmt.plugins.query.query_store import result_summary
    store = _store(ctx, host, instance)
    found = [one for one in store.result.all() if (owner is None or one.get('owner') == owner) and (isKept is None or bool(one.get('isKept')) == bool(isKept))]
    return {'resultList': [result_summary(one) for one in found]}


@api('plugin/query/result/get', 'one result: the query as it was when it ran, the database, the FetchXML sent, its state, its columns, how many rows')
def api_result_get(ctx, host: str, instance: str, id: str):
    return _store(ctx, host, instance).result.get(id)


@api('plugin/query/result/rows', 'rows of a result, a page of them: { rowList: [{ v: values, t: what is shown }], offset, total }')
def api_result_rows(ctx, host: str, instance: str, id: str, offset: int = 0, limit: int = 100):
    store = _store(ctx, host, instance)
    result = store.result.get(id)
    row_set = store.result.row_set(id, 'row')
    return {'rowList': row_set.page(offset, limit), 'offset': max(0, int(offset)), 'total': int(result.get('rowCount') or 0) if result.get('state') != 'running' else row_set.count_read()}


@api('plugin/query/result/keep', 'a result kept under a name: it stays, with the query as it was, until a person removes it')
def api_result_keep(ctx, host: str, instance: str, id: str, name: str = ''):
    return _store(ctx, host, instance).result.keep(id, name)


@api('plugin/query/result/remove', 'a result removed: its rows and what it froze')
def api_result_remove(ctx, host: str, instance: str, id: str):
    return _store(ctx, host, instance).result.remove(id)


@api('plugin/query/result/cancel', 'a running result stopped: what it read so far stays')
def api_result_cancel(ctx, host: str, instance: str, id: str):
    return _store(ctx, host, instance).result.job_cancel(id)


@api('plugin/query/result/excel', 'a result as an Excel workbook: what was asked, its rows as shown, and as held. path: written there (the app); else into the export folder, downloaded by its id')
def api_result_excel(ctx, host: str, instance: str, id: str, language: str = 'ja', path: Optional[str] = None, fileName: Optional[str] = None):
    import os
    from dmt.plugins.query.query_excel import EXTENSION, workbook_bytes_of, workbook_file_name
    from dmt.util.fileio import bytes_write_atomic
    store = _store(ctx, host, instance)
    result = store.result.get(id)
    if result.get('state') == 'running':
        raise invalid('it is still running: export it when it is done')
    data = workbook_bytes_of(result, lambda: store.result.row_set(id, 'row').iterate(), language)
    name = file_name_check(fileName, EXTENSION, 'Excel file name') or workbook_file_name(result, language)
    if path:
        target = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(os.path.dirname(target)):
            raise invalid(f'no folder {os.path.dirname(target)}')
        bytes_write_atomic(target, data)
        return {'path': target, 'fileName': os.path.basename(target), 'rowCount': result.get('rowCount')}
    export_id = export_write(ctx.project, EXPORT_FOLDER, data, EXTENSION, {'fileName': name, 'result': id, 'language': language})
    return {'exportId': export_id, 'fileName': name, 'rowCount': result.get('rowCount')}


@api('plugin/query/result/excel/download', 'a workbook exported before, to download: { fileName, mimeType, base64 }')
def api_result_excel_download(ctx, host: str, instance: str, exportId: str):
    return export_read(ctx.project, EXPORT_FOLDER, exportId, '.xlsx', 'query-result.xlsx', 'that export is gone: export it again')
