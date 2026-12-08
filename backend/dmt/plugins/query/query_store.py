"""What the plugin Query keeps in an instance (doc/dmt_impl_plugin_query.md#what-it-keeps):

    {instance}/query/{id}.yaml        a query: its name, its text, what it is written in, the database it
                                      is asked of (a reference), how many rows a run reads at most
    {instance}/result/{id}/           what a run answered (plugin_result.py): the query as it was,
                                      frozen, the FetchXML sent, the columns, the rows

    format   dmt.plugin-query/1, dmt.plugin-query-result/1
"""
from __future__ import annotations

from typing import List, Tuple

from dmt.core.error import invalid
from dmt.plugins.plugin_instance import PluginInstance, YamlFolder
from dmt.plugins.plugin_resource import ref_check, resource_resolve
from dmt.plugins.plugin_result import ResultStore

QUERY_FORMAT = 'dmt.plugin-query/1'
RESULT_FORMAT = 'dmt.plugin-query-result/1'
LANGUAGE_LIST = ['sql', 'fetchxml']
ROW_MAX_DEFAULT = 1000
ROW_MAX_LIMIT = 1000000
TEXT_MAX = 200000
QUERY_HEADER = ('A query of the plugin Query (doc/dmt_impl_plugin_query.md).\n'
                'language: sql (written as FetchXML when it runs) or fetchxml; database: the database it is asked of, by id with the name it had.')
# what a new query holds, so its page shows something to run at once
TEXT_DEFAULT = {'sql': 'SELECT TOP 50 *\nFROM account', 'fetchxml': '<fetch top="50">\n  <entity name="account">\n    <all-attributes />\n  </entity>\n</fetch>'}


def row_max_check(value) -> int:
    """the rows a run reads at most; 0: every row the query answers"""
    if value in (None, ''):
        return ROW_MAX_DEFAULT
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > ROW_MAX_LIMIT:
        raise invalid(f'the rows a run reads at most is a whole number from 0 (every row) to {ROW_MAX_LIMIT}')
    return value


def query_check(data: dict) -> dict:
    """a query in its form; refused where it says what a query does not"""
    language = str(data.get('language') or 'sql')
    if language not in LANGUAGE_LIST:
        raise invalid(f'a query is written in {" or ".join(LANGUAGE_LIST)}, not {language!r}')
    text = data.get('text')
    if text is None:
        text = ''
    if not isinstance(text, str) or len(text) > TEXT_MAX:
        raise invalid(f'the text of a query is a text of at most {TEXT_MAX} characters')
    out = {'format': QUERY_FORMAT, 'id': str(data['id']), 'name': str(data.get('name') or '').strip(), 'description': str(data.get('description') or ''),
           'language': language, 'text': text, 'rowMax': row_max_check(data.get('rowMax'))}
    database = ref_check(data.get('database'), 'the database of a query')
    if database:
        out['database'] = database
    for key in ('timeCreated', 'timeUpdated'):
        if data.get(key):
            out[key] = str(data[key])
    return out


class QueryStore:
    def __init__(self, instance: PluginInstance):
        self.instance = instance
        self.query = YamlFolder(instance, 'query', QUERY_FORMAT, 'Query', query_check, QUERY_HEADER)
        self.result = ResultStore(instance, RESULT_FORMAT, 'Result')

    def query_described(self, query: dict) -> dict:
        """a query with its database held against what the host has now, and its results"""
        result_list = [result_summary(one) for one in self.result.all() if one.get('owner') == query['id']]
        return {**query, 'databaseFound': resource_resolve(self.instance.project, query.get('database')),
                'resultLatest': next((one for one in result_list if not one['isKept']), None), 'resultKeptList': [one for one in result_list if one['isKept']]}


def result_summary(result: dict) -> dict:
    """a result without what it froze: what a list shows"""
    return {**{key: result.get(key) for key in ('id', 'name', 'state', 'owner', 'timeStart', 'timeEnd', 'timeKept', 'rowCount', 'isMore', 'error', 'progress') if result.get(key) is not None},
            'isKept': bool(result.get('isKept')), 'queryName': (result.get('query') or {}).get('name') or '', 'databaseName': (result.get('database') or {}).get('name') or '',
            'columnCount': len(result.get('columnList') or [])}


# ---------- what the mechanism asks of the plugin

def _count(number: int, word: str, plural: str = '') -> str:
    return f'{number} {word if number == 1 else plural or word + "s"}'


def query_summary(instance: PluginInstance) -> str:
    store = QueryStore(instance)
    kept = sum(1 for one in store.result.all() if one.get('isKept'))
    return _count(len(store.query.id_list()), 'query', 'queries') + (f' · {_count(kept, "result")} kept' if kept else '')


def query_graph(instance: PluginInstance, path: str) -> Tuple[List[dict], List[dict]]:
    """its queries under it, then its results kept, in a folder of their own"""
    store = QueryStore(instance)
    node_list: List[dict] = []
    edge_list: List[dict] = []
    for query in store.query.all():
        node_path = f'{path}/query/{query["id"]}'
        found = resource_resolve(instance.project, query.get('database'))
        node_list.append({'path': node_path, 'parent': path, 'kind': 'plugin.query.query', 'label': query.get('name') or query['id'], 'text': 'SQL' if query.get('language') == 'sql' else 'FetchXML',
                          **({'status': 'failed'} if query.get('problem') else {'status': 'warning'} if found and not found['isFound'] else {})})
        if found and found['isFound']:
            edge_list.append({'source': node_path, 'target': f'/database/{found["id"]}', 'label': 'asks'})
    kept_list = [one for one in store.result.all() if one.get('isKept')]
    folder = f'{path}/result'
    node_list.append({'path': folder, 'parent': path, 'kind': 'plugin.query.result', 'label': 'Results kept', 'text': _count(len(kept_list), 'result'), 'isCollection': True})
    for result in kept_list:
        node_list.append({'path': f'{folder}/{result["id"]}', 'parent': folder, 'kind': 'plugin.query.result', 'label': result.get('name') or result['id'],
                          'text': _count(int(result.get('rowCount') or 0), 'row'), **({'status': 'failed'} if result.get('state') == 'failed' else {})})
    return node_list, edge_list


# ---------- a query as a thing the host lists, removes and carries as a file (plugin_core.PluginItemKind)

def query_folder(instance: PluginInstance):
    return QueryStore(instance).query


def query_remove(instance: PluginInstance, rid: str) -> dict:
    """a query removed, with the result of its last run nobody kept; the results kept stay"""
    store = QueryStore(instance)
    out = store.query.remove(rid)
    store.result.prune(rid)
    return out


def query_item_summary(query: dict) -> str:
    return 'SQL' if query.get('language') == 'sql' else 'FetchXML'


def query_item_need(query: dict) -> List[dict]:
    return [query['database']] if query.get('database') else []


def query_rename(instance: PluginInstance, part_list: List[str], name: str) -> None:
    store = QueryStore(instance)
    if len(part_list) == 2 and part_list[0] == 'query':
        store.query.update(part_list[1], {'name': name})
    elif len(part_list) == 2 and part_list[0] == 'result':
        store.result.update(part_list[1], {'name': name})
    else:
        raise invalid('nothing there can be renamed')
