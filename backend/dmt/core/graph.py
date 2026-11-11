"""The resources of a project as a graph (doc/dmt_impl_project.md#the-resources-as-a-graph): every
resource has a path, the path of what holds it is its parent, and it may use other resources.
The path system of the ui and of the command line is this one.

    /                                   everything: the overview (the workspace is not a resource)
    /api, /api/{id}                     the API systems: built in, not made by anyone
    /connection, /connection/{id}       the connections
    /database, /database/{id}           the databases
    /database/{id}/canvas/{id}          the canvases of a database: what a scan made, what a person made
    /pool, /pool/{id}                   the connection pools
    /schema                             the migration schema
    /plan, /plan/{id}                   the plans
    /execution, /execution/{id}         the executions
    /execution/{id}/plan                the plan an execution owns: its copy, frozen
    /execution/{id}/verification/{id}   the verifications of an execution

    node   { path, parent, kind, label, text, status?, isCollection? }
    edge   { source, target, label }: source uses target (a database its API system and its connections,
           a plan its databases and the migration schema; an execution was made from a plan)
"""
from __future__ import annotations

from typing import List

from dmt.core.project import Project
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.execution.execution import Execution, execution_list
from dmt.plan.store import plan_list
from dmt.driver.registry import api_system_available_list
from dmt.schema.database_object import KIND_TABLE_LIST, DatabaseObject
from dmt.verification.verification import verification_list

COLLECTION_LIST = [('api', 'API systems'), ('connection', 'Connections'), ('database', 'Databases'), ('pool', 'Connection pools'), ('schema', 'Migration schema'),
                   ('plan', 'Plans'), ('execution', 'Executions')]
# what a resource holds one level down: /execution/{id}/verification/{id}, /database/{id}/canvas/{id}
HELD_KIND_LIST = ['verification', 'canvas']


def _count(number: int, word: str, plural: str = '') -> str:
    return f'{number} {word if number == 1 else plural or word + "s"}'


def project_graph(project: Project) -> dict:
    node_list: List[dict] = [{'path': '/', 'parent': None, 'kind': 'home', 'label': 'Overview', 'text': ''}]
    edge_list: List[dict] = []

    def node(path: str, kind: str, label: str, text: str = '', **more) -> None:
        parent = path.rsplit('/', 1)[0] or '/'
        if kind in HELD_KIND_LIST:
            parent = path.rsplit('/', 2)[0]
        node_list.append({'path': path, 'parent': parent, 'kind': kind, 'label': label or path.rsplit('/', 1)[1], 'text': text, **more})

    api_list = api_system_available_list()
    node('/api', 'api', 'API systems', _count(len(api_list), 'API system'), isCollection=True)
    for one in api_list:
        node(f'/api/{one["id"]}', 'api', one['name'], 'built in' if one['isAvailable'] else 'built in · not available yet', isBuiltIn=True, isAvailable=one['isAvailable'])
    connection_list = ConnectionStore(project).list()
    node('/connection', 'connection', 'Connections', _count(len(connection_list), 'connection'), isCollection=True)
    for one in connection_list:
        node(f'/connection/{one["id"]}', 'connection', one.get('name') or one['id'], one.get('method') or '', isExample=bool(one.get('isExample')))
    database_list = DatabaseStore(project).list()
    node('/database', 'database', 'Databases', _count(len(database_list), 'database'), isCollection=True)
    for one in database_list:
        known = DatabaseObject(project, one['id'])
        name_list = known.name_list_summary(KIND_TABLE_LIST)
        canvas_list = known.canvas_summary_list()
        is_read = bool(name_list['time'] or canvas_list)
        text = ' · '.join(part for part in (one.get('side'), _count(name_list['count'], 'table') if name_list['time'] else ('nothing read yet' if not is_read else '')) if part)
        node(f'/database/{one["id"]}', 'database', one.get('name') or one['id'], text, status='' if is_read else 'pending', side=one.get('side') or '', isExample=bool(one.get('isExample')))
        edge_list.append({'source': f'/database/{one["id"]}', 'target': f'/api/{one["api"]}', 'label': 'speaks'})
        for index, connection in enumerate(one['connectionList']):
            # isMany: one of many of a kind (the accounts of a pool), which a drawing of everything leaves out
            edge_list.append({'source': f'/database/{one["id"]}', 'target': f'/connection/{connection}', 'label': 'reached through' if index == 0 else 'also reached through', 'isMany': index > 0})
        for canvas in canvas_list:
            text = ' · '.join(part for part in ('scan' if canvas.get('origin') == 'action' else '', _count(canvas.get('tableCount') or 0, 'table'), 'main' if canvas.get('isMain') else '') if part)
            node(f'/database/{one["id"]}/canvas/{canvas["id"]}', 'canvas', canvas.get('name') or canvas['id'], text, isExample=bool(canvas.get('isExample') or one.get('isExample')),
                 origin=canvas.get('origin'), isMain=bool(canvas.get('isMain')))
    pool_list = PoolStore(project).list()
    # a pool is made of connections: its kind stands under theirs
    node('/pool', 'pool', 'Connection pools', _count(len(pool_list), 'pool'), isCollection=True)
    node_list[-1]['parent'] = '/connection'
    for one in pool_list:
        node(f'/pool/{one["id"]}', 'pool', one.get('name') or one['id'], f'{_count(len(one["connectionList"]), "connection")} · {_count(one["workerCount"], "worker")}', isExample=bool(one.get('isExample')))
        edge_list.append({'source': f'/pool/{one["id"]}', 'target': f'/database/{one["database"]}', 'label': 'connections to'})
        for connection in one['connectionList']:
            edge_list.append({'source': f'/pool/{one["id"]}', 'target': f'/connection/{connection}', 'label': 'account', 'isMany': True})
    schema = project.schema
    node('/schema', 'schema', 'Migration schema', f'/{schema.get("category") or "real"}' if schema.get('object') else 'not bound', status='' if schema.get('object') else 'pending')
    plans = plan_list(project)
    node('/plan', 'plan', 'Plans', _count(len(plans), 'plan'), isCollection=True)
    for one in plans:
        problem = one.get('problemCount') or {}
        status = 'failed' if problem.get('error') else 'warning' if problem.get('warning') else 'done'
        node(f'/plan/{one["id"]}', 'plan', one.get('name') or one['id'], _count(one.get('tableCount') or 0, 'table'), status=status)
        for side in ('source', 'target'):
            database = (one.get(side) or {}).get('database')
            if database:
                edge_list.append({'source': f'/plan/{one["id"]}', 'target': f'/database/{database}', 'label': side})
        edge_list.append({'source': f'/plan/{one["id"]}', 'target': '/schema', 'label': 'derived from'})
    executions = execution_list(project)
    node('/execution', 'execution', 'Executions', _count(len(executions), 'execution'), isCollection=True)
    for one in executions:
        progress = one.get('progress') or {}
        text = f'{progress.get("stepDone", 0)} of {progress.get("stepTotal", 0)} steps' if progress else (one.get('problem') or '')
        node(f'/execution/{one["id"]}', 'execution', one.get('name') or one['id'], text, status=one.get('status') or '')
        # an execution owns the plan it runs: a copy made when it was made, and frozen. The plan it
        # was copied from is only where it came from
        plan_meta = one.get('plan') or {}
        if plan_meta:
            node(f'/execution/{one["id"]}/plan', 'plan', plan_meta.get('name') or 'plan', 'its plan, frozen', isFrozen=True)
        if plan_meta.get('id'):
            edge_list.append({'source': f'/execution/{one["id"]}', 'target': f'/plan/{plan_meta["id"]}', 'label': 'made from'})
        for side, pool_id in (one.get('poolBySide') or {}).items():
            edge_list.append({'source': f'/execution/{one["id"]}', 'target': f'/pool/{pool_id}', 'label': f'{side} through'})
        try:
            for verification in verification_list(Execution(project, one['id'])):
                node(f'/execution/{one["id"]}/verification/{verification["id"]}', 'verification', verification.get('name') or verification['id'],
                     verification.get('status') or '', status=verification.get('status') or '')
        except Exception:
            continue
    path_set = {one['path'] for one in node_list}
    return {'nodeList': node_list, 'edgeList': [edge for edge in edge_list if edge['source'] in path_set and edge['target'] in path_set]}
