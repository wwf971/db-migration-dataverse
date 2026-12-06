"""The resources of a workspace as a graph (doc/dmt_impl_project.md#the-resources-as-a-graph): every
resource has a path, the path of what holds it is its parent, and it may use other resources. The path
system of the ui and of the command line is this one.

    /                                   everything: the overview (the workspace is not a resource)
    /api, /api/{id}                     the API systems: built in, not made by anyone
    /connection, /connection/{id}       the connections
    /pool, /pool/{id}                   the connection pools (their kind stands under the connections)
    /database, /database/{id}           the databases
    /database/{id}/canvas/{id}          the canvases of a database: what a scan made, what a person made
    /mig-plan, /mig-plan/{id}           the migration plans (with their scopes: /mig-plan/{id}/scope/{id})
    /mig-exec, /mig-exec/{id}           the migration executions (a report under each: /mig-exec/{id}/report)
    /mig-report, /mig-report/{key}      the migration execution reports read from files
    /diagram, /diagram/{id}             the diagrams

    node   { path, parent, kind, label, text, status?, isCollection?, isExample?, exampleInstance?, isExternal?, externalId? }
    edge   { source, target, label }: source uses target (a database its API system and its connections,
           a plan the databases of its parameters, an execution the accounts bound to it, a diagram what
           it explains). An execution has no edge to its plan: it froze it into a resource of its own,
           and says where it came from without following it
"""
from __future__ import annotations

from typing import List

from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.driver.registry import api_system_available_list
from dmt.mig.diagram import diagram_list
from dmt.mig.mig_exec import exec_list
from dmt.mig.mig_plan import plan_list
from dmt.mig.mig_report import report_node_list as mig_report_node_list
from dmt.run.instance import EARLIER_VERSION_TEXT
from dmt.schema.database_object import KIND_TABLE_LIST, DatabaseObject
from dmt.schema.mig_table_order import TableOrderStore

COLLECTION_LIST = [('api', 'API systems'), ('connection', 'Connections'), ('pool', 'Connection pools'), ('database', 'Databases'),
                   ('mig-plan', 'Migration plans'), ('mig-exec', 'Migration executions'), ('mig-report', 'Migration execution reports'), ('diagram', 'Diagrams')]
# what a resource holds one level down: /database/{id}/canvas/{id}, /database/{id}/scope/{id}, /database/{id}/order/{id}
HELD_KIND_LIST = ['canvas', 'scope', 'table-order']
# what a held diagram is, in words (the format of its data: dmt_core_diagram.md)
FORMAT_TEXT = {'card-diagram': 'a diagram', 'card-diagram-switch': 'scenes', 'card-diagram-animation': 'an animation', 'migration-scenes': 'migration scenes'}
EXEC_STATUS = {('before', ''): 'created', ('ongoing', ''): 'running', ('ongoing', 'waiting'): 'waiting', ('exited', 'finished'): 'completed',
               ('exited', 'ended'): 'stopped'}


def example_mark(one: dict) -> dict:
    """what a node says of the data folder of its resource: of an example, isExample and the instance it
    is of (exampleInstance: small-1), so a drawing tells two instances apart; of a file opened as
    External, isExternal and the id of the file (externalId: the app reads what the file is by file/list)"""
    if one.get('isExternal'):
        return {'isExternal': True, 'externalId': (one.get('external') or {}).get('id') or ''}
    if not one.get('isExample'):
        return {}
    return {'isExample': True, 'exampleInstance': (one.get('example') or {}).get('instance') or ''}


def _count(number: int, word: str, plural: str = '') -> str:
    return f'{number} {word if number == 1 else plural or word + "s"}'


def base_graph(project, root: str = '/') -> tuple:
    """The resources every tool working on databases stands on (doc/dmt_impl_project.md#the-resources-as-a-graph):
    the API systems, the connections and their pools, the databases with their canvases. Answers
    (nodeList, edgeList); root: the path their kinds stand under, the landing page of the tool that
    draws them (the migration: /, another tool: its own root)"""
    node_list: List[dict] = []
    edge_list: List[dict] = []

    def node(path: str, kind: str, label: str, text: str = '', **more) -> None:
        parent = path.rsplit('/', 1)[0] or root
        if kind in HELD_KIND_LIST:
            parent = path.rsplit('/', 2)[0]
        node_list.append({'path': path, 'parent': parent, 'kind': kind, 'label': label or path.rsplit('/', 1)[1], 'text': text, **more})

    api_list = api_system_available_list()
    node('/api', 'api', 'API systems', _count(len(api_list), 'API system'), isCollection=True)
    for one in api_list:
        node(f'/api/{one["id"]}', 'api', one['name'], 'built in' if one['isAvailable'] else 'built in · not available yet', isBuiltIn=True, isAvailable=one['isAvailable'])
    # the connections are the accounts: in the order a person gave them (rank), a folder of the side panel
    # of their own (hasTree: a tree of folders and files there, doc/dmt_impl_ui_side.md#the-tree-of-a-kind)
    connection_list = ConnectionStore(project).list()
    node('/connection', 'connection', 'Connections', _count(len(connection_list), 'connection'), isCollection=True, hasTree=True)
    for one in connection_list:
        node(f'/connection/{one["id"]}', 'connection', one.get('name') or one['id'], one.get('method') or '', **example_mark(one),
             isTree=True, treeKey=f'connection:{one["id"]}', rank=one.get('rank') or '')
    pool_list = PoolStore(project).list()
    # a pool is made of connections: its kind stands under theirs; in the side panel each pool is a folder
    # of the accounts it holds
    node('/pool', 'pool', 'Connection pools', _count(len(pool_list), 'pool'), isCollection=True, hasTree=True, isTree=True)
    node_list[-1]['parent'] = '/connection'
    for one in pool_list:
        node(f'/pool/{one["id"]}', 'pool', one.get('name') or one['id'], f'{_count(len(one["connectionList"]), "connection")} · {_count(one["workerCount"], "worker")}',
             **example_mark(one), isTree=True, treeKey=f'pool:{one["id"]}', connectionList=list(one['connectionList']), database=one.get('database'))
        edge_list.append({'source': f'/pool/{one["id"]}', 'target': f'/database/{one["database"]}', 'label': 'connections to'})
        for connection in one['connectionList']:
            edge_list.append({'source': f'/pool/{one["id"]}', 'target': f'/connection/{connection}', 'label': 'account', 'isMany': True})
    database_list = DatabaseStore(project).list()
    node('/database', 'database', 'Databases', _count(len(database_list), 'database'), isCollection=True)
    for one in database_list:
        known = DatabaseObject(project, one['id'])
        # a list of option sets scanned before such a scan made a canvas: its canvas, made now, is in the tree
        known.choice_canvas_adopt()
        name_list = known.name_list_summary(KIND_TABLE_LIST)
        canvas_list = known.canvas_summary_list()
        is_read = bool(name_list['time'] or canvas_list)
        text = _count(name_list['count'], 'table') if name_list['time'] else ('nothing read yet' if not is_read else f'{_count(len(canvas_list), "canvas", "canvases")}')
        node(f'/database/{one["id"]}', 'database', one.get('name') or one['id'], text, status='' if is_read else 'pending', **example_mark(one))
        edge_list.append({'source': f'/database/{one["id"]}', 'target': f'/api/{one["api"]}', 'label': 'speaks'})
        for index, connection in enumerate(one['connectionList']):
            # isMany: one of many of a kind (the accounts of a pool), which a drawing of everything leaves out
            edge_list.append({'source': f'/database/{one["id"]}', 'target': f'/connection/{connection}', 'label': 'reached through' if index == 0 else 'also reached through',
                              'isMany': index > 0})
        for canvas in canvas_list:
            # a canvas of option sets alone says how many it holds
            count_text = _count(canvas.get('choiceCount') or 0, 'option set') if not canvas.get('tableCount') and canvas.get('choiceCount') else _count(canvas.get('tableCount') or 0, 'table')
            text = ' · '.join(part for part in ('scan' if canvas.get('origin') == 'action' else '', count_text) if part)
            node(f'/database/{one["id"]}/canvas/{canvas["id"]}', 'canvas', canvas.get('name') or canvas['id'], text, **example_mark(one),
                 origin=canvas.get('origin'))
        # its scopes (sets of tables, sets of option sets) and the migration orders computed for it
        for scope in scope_node_list(project, one['id']):
            node(scope['path'], 'scope', scope['label'], scope['text'], **example_mark(one), scopeType=scope['scopeType'])
        for order in TableOrderStore(project, one['id']).list():
            count = order.get('count') or {}
            text = ' · '.join(part for part in (_count(count.get('table') or 0, 'table'), _count(count.get('cycle') or 0, 'cycle') if count.get('cycle') else '') if part)
            node(order['path'], 'table-order', order.get('name') or order['id'], text, **example_mark(one), status='warning' if count.get('cycle') else '')
    return node_list, edge_list


def scope_node_list(project, holder_id: str) -> List[dict]:
    """the scopes of a holder as nodes of a graph: [{ path, label, text, scopeType }]"""
    from dmt.scope.scope_store import TYPE_WORD, ScopeStore, scope_path
    store = ScopeStore(project, holder_id)
    out = []
    for scope in store.list():
        count = len(scope.get('itemList') or [])
        word = TYPE_WORD.get(scope.get('type'), 'items')
        out.append({'path': scope_path(store.holder, scope['id']), 'label': scope.get('name') or scope['id'], 'scopeType': scope.get('type'),
                    'text': f'{count} {word[:-1] if count == 1 else word}'})
    return out


def project_graph(project) -> dict:
    node_list: List[dict] = [{'path': '/', 'parent': None, 'kind': 'home', 'label': 'Overview', 'text': ''}]
    base_node_list, edge_list = base_graph(project)
    node_list.extend(base_node_list)

    def node(path: str, kind: str, label: str, text: str = '', **more) -> None:
        node_list.append({'path': path, 'parent': path.rsplit('/', 1)[0] or '/', 'kind': kind, 'label': label or path.rsplit('/', 1)[1], 'text': text, **more})

    plans = plan_list(project)
    node('/mig-plan', 'mig-plan', 'Migration plans', _count(len(plans), 'plan'), isCollection=True)
    for one in plans:
        version = one.get('version') or {}
        text = one.get('problem') or _count(one.get('tableMapCount') or 0, 'table map') + (f' · v{version["number"]}' if version.get('number') else '') + (' · not saved' if version.get('isDirty') else '')
        node(f'/mig-plan/{one["id"]}', 'mig-plan', one.get('name') or one['id'], text, **example_mark(one), **({'status': 'failed'} if one.get('problem') else {}))
        for param in one.get('paramList') or []:
            if param.get('type') == 'database' and param.get('database'):
                edge_list.append({'source': f'/mig-plan/{one["id"]}', 'target': f'/database/{param["database"]}', 'label': str(param.get('id'))})
        for scope in scope_node_list(project, one['id']) if not one.get('problem') else []:
            node(scope['path'], 'scope', scope['label'], scope['text'], scopeType=scope.get('scopeType'), **example_mark(one))
    executions = exec_list(project)
    node('/mig-exec', 'mig-exec', 'Migration executions', _count(len(executions), 'execution'), isCollection=True)
    for one in executions:
        progress = one.get('progress') or {}
        text = EARLIER_VERSION_TEXT if one.get('isEarlierVersion') else f'{progress.get("actionDone", 0)} of {progress.get("actionTotal", 0)} actions' if progress else (one.get('problem') or '')
        status = EXEC_STATUS.get((one.get('state'), one.get('reason') or ''), 'paused' if one.get('state') == 'paused' else '')
        if one.get('state') == 'paused' and one.get('reason') in ('failed', 'abnormal', 'crash'):
            status = 'interrupted' if one['reason'] == 'crash' else 'failed'
        node(f'/mig-exec/{one["id"]}', 'mig-exec', one.get('name') or one['id'], text, status=status, state=one.get('state'), **example_mark(one))
        if one.get('hasReport'):
            node(f'/mig-exec/{one["id"]}/report', 'mig-report', 'Report', 'kept', status=status, **example_mark(one))
        # no edge to the plan: the execution froze it, and says where it came from without following it
        for side, bound in (one.get('binding') or {}).items():
            if (bound or {}).get('pool'):
                edge_list.append({'source': f'/mig-exec/{one["id"]}', 'target': f'/pool/{bound["pool"]}', 'label': f'{side} through'})
            elif (bound or {}).get('connection'):
                edge_list.append({'source': f'/mig-exec/{one["id"]}', 'target': f'/connection/{bound["connection"]}', 'label': f'{side} through'})
    for one in mig_report_node_list(project):
        node_list.append(one)
    diagrams = diagram_list(project)
    node('/diagram', 'diagram', 'Diagrams', _count(len(diagrams), 'diagram'), isCollection=True)
    for one in diagrams:
        text = 'imported' if one.get('origin') == 'import' else FORMAT_TEXT.get(one.get('format') or '', one.get('format') or '')
        node(f'/diagram/{one["id"]}', 'diagram', one.get('name') or one['id'], text, **example_mark(one))
        for path in one.get('attachList') or []:
            edge_list.append({'source': f'/diagram/{one["id"]}', 'target': path, 'label': 'explains'})
    path_set = {one['path'] for one in node_list}
    return {'nodeList': node_list, 'edgeList': [edge for edge in edge_list if edge['source'] in path_set and edge['target'] in path_set]}
