"""The resources of the tool SQL to FetchXML as a graph of their own root, in the form of the graph of
the project (dmt/core/graph.py; doc/s2f_impl_query.md#as-resources):

    /sql2fetchxml                         the tool: its landing page draws this graph
    /sql2fetchxml/playground              the overview of the playgrounds: it holds none, and points at
                                          each (an edge "lists it", drawn when one is shown)
    /sql2fetchxml/tsql                    the T-SQL texts kept on their own (hasTree)
    /sql2fetchxml/tsql/{id}               a text: under its group, or under the T-SQL texts (isTree)
    /sql2fetchxml/tsql/{id}/v{number}     a version of it (isTree): what a query is bound to
    /sql2fetchxml/{target}                a conversion: fetchxml, csharp, javascript (hasTree)
    /sql2fetchxml/{target}/playground     its playground, first under it: a text tried, nothing kept
    /sql2fetchxml/group/{id}              a group: under the conversion it is of, or under the T-SQL texts (isTree)
    /sql2fetchxml/query/{id}              a query: under its group, or under the conversion it is written as (isTree)
    /sql2fetchxml/runtime                 the runtimes: what a conversion runs on (runtime.py)
    /sql2fetchxml/runtime/{id}            one of them, built in

The things kept are the trees of their place (isTree): the side panel draws each as a tree of
folders and files, in the order a person gave them, which is the order they stand in here. The uses:

    query   -> a version of a T-SQL text    text from      the query is bound to it
    query   -> a runtime                    runs on        of its target and options
    query   -> a database                   names from     its names are looked up in what was read of it
"""
from __future__ import annotations

from dmt.core.project import Project
from dmt.sql2fetchxml.query_store import FEATURE_LIST, PLAYGROUND_OVERVIEW_PATH, ROOT_PATH, TSQL, TSQL_PATH
from dmt.sql2fetchxml.runtime import ROOT as RUNTIME_PATH, RUNTIME_LIST, runtime_path
from dmt.sql2fetchxml.tsql_store import TsqlStore


def _count(number: int, word: str, plural: str = '') -> str:
    return f'{number} {word if number == 1 else plural or word + "s"}'


def _tree_add(node_list: list, place_path: str, group_list: list, item_list: list, item_node) -> None:
    """the tree of a place: at the top the groups and the things in no group in the order of their
    ranks, in a group the things of it"""
    top_list = [(group['rank'] or '~', group['timeCreated'] or '', 'group', group) for group in group_list] + \
               [(item['rank'] or '~', item['timeCreated'] or '', 'item', item) for item in item_list if not item['group']]
    for _, _, kind, one in sorted(top_list, key=lambda part: part[:3]):
        if kind == 'item':
            node_list.extend(item_node(one, place_path))
            continue
        node_list.append({'path': one['path'], 'parent': place_path, 'kind': 'sql-group', 'label': one['name'],
                          'text': _count(one['count'], 'text') if one['target'] == TSQL else _count(one['count'], 'query', 'queries'),
                          'isCollection': True, 'isGroup': True, 'isTree': True, 'treeKey': f'group:{one["id"]}', 'target': one['target']})
        for item in item_list:
            if item['group'] == one['id']:
                node_list.extend(item_node(item, one['path']))


def sql2fetchxml_graph(project: Project) -> dict:
    store = TsqlStore(project)
    query_list, group_list = store.query_list(), store.group_list()
    tsql_list = store.tsql_list() if store.obj else []
    node_list = [{'path': ROOT_PATH, 'parent': None, 'kind': 'sql2fetchxml', 'label': 'SQL to FetchXML', 'text': ''},
                 {'path': PLAYGROUND_OVERVIEW_PATH, 'parent': ROOT_PATH, 'kind': 'playground-list', 'label': 'Playgrounds', 'text': _count(len(FEATURE_LIST), 'playground'), 'isCollection': True}]
    edge_list = []

    # the T-SQL texts, each with its versions, the latest first
    node_list.append({'path': TSQL_PATH, 'parent': ROOT_PATH, 'kind': 'tsql-list', 'label': 'T-SQL texts', 'text': _count(len(tsql_list), 'text'), 'isCollection': True, 'hasTree': True,
                      'target': TSQL})

    def tsql_node(tsql: dict, parent: str) -> list:
        out = [{'path': tsql['path'], 'parent': parent, 'kind': 'tsql-text', 'label': tsql['name'], 'isTree': True, 'treeKey': f'tsql:{tsql["id"]}',
                'text': _count(tsql['versionCount'], 'version') + (f' · {_count(tsql["useCount"], "use")}' if tsql['useCount'] else ''), 'isFolder': True}]
        for version in store.version_view_list(tsql['id']):
            word = ['current'] if version['isHead'] else []
            if version['useList']:
                word.append(_count(len(version['useList']), 'use'))
            out.append({'path': version['path'], 'parent': tsql['path'], 'kind': 'tsql-version', 'label': f'v{version["number"]}', 'text': ' · '.join(word), 'isTree': True,
                        'treeKey': f'tsqlv:{tsql["id"]}:{version["versionId"]}', 'isHead': version['isHead'], 'isFrozen': version['isFrozen'], 'number': version['number'],
                        'time': version['time']})
        return out
    _tree_add(node_list, TSQL_PATH, [one for one in group_list if one['target'] == TSQL], tsql_list, tsql_node)

    # each conversion with its playground first under it, then its queries and their groups
    for target, kind, label, text in FEATURE_LIST:
        feature_path = f'{ROOT_PATH}/{target}'
        node_list.append({'path': feature_path, 'parent': ROOT_PATH, 'kind': kind, 'label': label, 'text': text, 'isCollection': True, 'hasTree': True, 'target': target})
        node_list.append({'path': f'{feature_path}/playground', 'parent': feature_path, 'kind': 'playground', 'label': 'Playground', 'text': text, 'target': target})
        edge_list.append({'source': PLAYGROUND_OVERVIEW_PATH, 'target': f'{feature_path}/playground', 'label': 'lists it'})

        def query_node(query: dict, parent: str) -> list:
            return [{'path': query['path'], 'parent': parent, 'kind': 'sql-query', 'label': query['name'], 'target': query['target'], 'isTree': True, 'treeKey': f'query:{query["id"]}',
                     'text': (f'v{query["source"]["number"]} of {query["source"]["name"]}' if query['source'] else _count(query['versionCount'], 'version')),
                     'isBound': bool(query['source'])}]
        _tree_add(node_list, feature_path, [one for one in group_list if one['target'] == target], [one for one in query_list if one['target'] == target], query_node)

    # the runtimes, built in
    node_list.append({'path': RUNTIME_PATH, 'parent': ROOT_PATH, 'kind': 'runtime-list', 'label': 'Runtimes', 'text': _count(len(RUNTIME_LIST), 'runtime'), 'isCollection': True})
    for runtime in RUNTIME_LIST:
        node_list.append({'path': runtime_path(runtime['id']), 'parent': RUNTIME_PATH, 'kind': 'runtime', 'label': runtime['label'], 'text': runtime['text'], 'target': runtime['target']})

    for query in query_list:
        if query['source'] and query['source']['versionPath']:
            edge_list.append({'source': query['path'], 'target': query['source']['versionPath'], 'label': 'text from'})
        edge_list.append({'source': query['path'], 'target': runtime_path(query['runtime']), 'label': 'runs on'})
        if query['database']:
            edge_list.append({'source': query['path'], 'target': f'/database/{query["database"]}', 'label': 'names from'})
    return {'nodeList': node_list, 'edgeList': edge_list}
