"""The resources of the tool Migration check as a graph of their own root, in the form of the graph of the
project (dmt/core/graph.py; doc/chk_impl.md#as-resources):

    /check                          the tool: its landing page draws this graph
    /api, /connection, /pool,       the resources every tool working on databases stands on, as the
    /database …                     migration has them (base_graph), their kinds standing under /check
    /check/plan                     the check plans
    /check/plan/{id}                a plan
    /check/exec                     the check executions
    /check/exec/{id}                an execution
    /check/exec/{id}/report         its report, once it is complete
    /check/report                   the reports read from files (opened as External, or imported)
    /check/report/{id}              one: what an execution found, as it was written (check_report.py)
    /check/report/{id}/exec         the execution as it was, when its file holds it
    /check/plan/{id}/scope/{scope}  a scope of a plan's own (dmt/scope)
    /check/plan/{id}/table          the tables of a plan's own (doc/chk_impl.md#the-tables-of-a-plan)
    /check/plan/{id}/table/{table}  one of them: copied into the plan once, kept in versions, assumed
                                    to be in one of its database parameters

    plan      -> a database           {param}        the id of the parameter the database is (source, target)
    plan      -> a connection, pool   through        what the database of a parameter is reached through
    plan      -> a migration plan     rules from     a migration plan given to the plan (drawn where it is)

An execution has no edge to the plan it was made from: it froze it into a resource of its own and says
where it came from (its text), following none of it (doc/chk_impl.md#the-execution). Nor has an execution
derived from another an edge to it: its node says it (derivedFrom: the execution, its name), and follows
none of it (doc/chk_impl.md#a-derived-execution).
"""
from __future__ import annotations

from typing import List

from dmt.check.check_exec import STATE_COMPLETE, STATE_ONGOING, STATE_PAUSED, exec_list
from dmt.run.instance import EARLIER_VERSION_TEXT
from dmt.check.check_plan import ROOT_PATH, plan_list
from dmt.check.check_report import report_node_list
from dmt.core.graph import _count, base_graph, example_mark, scope_node_list
from dmt.core.project import Project

PLAN_PATH = f'{ROOT_PATH}/plan'
EXEC_PATH = f'{ROOT_PATH}/exec'


def exec_status_of(one: dict) -> str:
    """the state of an execution as the status of its mark"""
    if one.get('state') == STATE_ONGOING:
        return 'running'
    if one.get('state') == STATE_PAUSED:
        return {'crash': 'interrupted', 'failed': 'failed'}.get(one.get('reason') or '', 'paused')
    if one.get('state') == STATE_COMPLETE:
        return 'completed' if one.get('isClean') else 'warning'
    return 'created'


def check_graph(project: Project) -> dict:
    node_list: List[dict] = [{'path': ROOT_PATH, 'parent': None, 'kind': 'check', 'label': 'Migration check', 'text': ''}]
    base_node_list, edge_list = base_graph(project, ROOT_PATH)
    node_list.extend(base_node_list)
    plans = plan_list(project)
    node_list.append({'path': PLAN_PATH, 'parent': ROOT_PATH, 'kind': 'check-plan', 'label': 'Migration check plans', 'text': _count(len(plans), 'plan'), 'isCollection': True})
    for one in plans:
        path = f'{PLAN_PATH}/{one["id"]}'
        version = one.get('version') or {}
        text = one.get('problem') or _count(one.get('actionCount') or 0, 'action') + (f' · v{version["number"]}' if version.get('number') else '') + (' · not saved' if version.get('isDirty') else '')
        node_list.append({'path': path, 'parent': PLAN_PATH, 'kind': 'check-plan', 'label': one.get('name') or one['id'], 'text': text,
                          **example_mark(one), **({'status': 'failed'} if one.get('problem') else {})})
        for param in one.get('paramList') or []:
            if param.get('type') == 'database' and param.get('database'):
                edge_list.append({'source': path, 'target': f'/database/{param.get("database")}', 'label': str(param.get('id'))})
                if param.get('pool'):
                    edge_list.append({'source': path, 'target': f'/pool/{param["pool"]}', 'label': 'through'})
                elif param.get('connection'):
                    edge_list.append({'source': path, 'target': f'/connection/{param["connection"]}', 'label': 'through'})
            elif param.get('type') == 'mig-plan' and param.get('plan'):
                edge_list.append({'source': path, 'target': f'/mig-plan/{param.get("plan")}', 'label': 'rules from'})
        # the tables of the plan's own, under one node of them: a plan holds many
        table_list = one.get('tableSummaryList') or []
        if table_list:
            table_path = f'{path}/table'
            node_list.append({'path': table_path, 'parent': path, 'kind': 'check-table', 'label': 'Tables', 'text': _count(len(table_list), 'table'), 'isCollection': True, **example_mark(one)})
            for table in table_list:
                node_list.append({'path': f'{table_path}/{table["id"]}', 'parent': table_path, 'kind': 'check-table', 'label': table.get('name') or table.get('logical') or table['id'],
                                  'text': ' · '.join(part for part in (table.get('logical') if table.get('name') else '', table.get('param'), f'v{table["version"]}' if table.get('version', 1) > 1 else '') if part),
                                  **example_mark(one)})
        # the scopes of the plan's own: what it holds, as a database holds its own
        if not one.get('problem'):
            for scope in scope_node_list(project, one['id']):
                node_list.append({'path': scope['path'], 'parent': path, 'kind': 'scope', 'label': scope['label'], 'text': scope['text'], 'scopeType': scope['scopeType'], **example_mark(one)})
    executions = exec_list(project)
    node_list.append({'path': EXEC_PATH, 'parent': ROOT_PATH, 'kind': 'check-exec', 'label': 'Migration check executions', 'text': _count(len(executions), 'execution'), 'isCollection': True})
    for one in executions:
        path = f'{EXEC_PATH}/{one["id"]}'
        progress = one.get('progress') or {}
        # made by an earlier version of the tool: said in short, in its state as its journal says (no failure)
        text = EARLIER_VERSION_TEXT if one.get('isEarlierVersion') else one.get('problem') or (('derived · ' if one.get('derivedFrom') else '') + f'{progress.get("actionDone", 0)} of {progress.get("actionTotal", 0)} actions' if progress else '')
        node_list.append({'path': path, 'parent': EXEC_PATH, 'kind': 'check-exec', 'label': one.get('name') or one['id'], 'text': text, 'status': 'failed' if one.get('problem') and not one.get('isEarlierVersion') else exec_status_of(one),
                          'state': one.get('state'), **({'derivedFrom': {key: one['derivedFrom'].get(key) for key in ('exec', 'execName')}} if one.get('derivedFrom') else {}), **example_mark(one)})
        if one.get('hasReport'):
            node_list.append({'path': f'{path}/report', 'parent': path, 'kind': 'check-report', 'label': 'Report', 'text': 'clean' if one.get('isClean') else 'with differences',
                              'status': 'completed' if one.get('isClean') else 'warning', **example_mark(one)})
    # the reports read from files: each says which execution it is of, and relates to nothing (no edge)
    node_list.extend(report_node_list(project))
    # the plugins of the tool (dmt/check/check_plugin.py: Query, Table comparison), each a node with what it holds
    # under it, and the plugins of the framework (doc/dmt_core_resource.md), the workspace's, under the same node
    from dmt.check.check_plugin import HOST_ID
    from dmt.kind.kind_graph import kind_graph
    from dmt.plugins.plugin_graph import KIND_LIST, plugin_graph
    plugin_node_list, plugin_edge_list = plugin_graph(project, HOST_ID)
    kind_node_list, kind_edge_list = kind_graph(project, ROOT_PATH, has_list=False)
    for node in plugin_node_list:
        if node['kind'] == KIND_LIST:
            count = sum(1 for one in plugin_node_list + kind_node_list if one['parent'] == node['path'])
            node['text'] = f'{count} plugin{"" if count == 1 else "s"}'
    node_list.extend(plugin_node_list + kind_node_list)
    edge_list.extend(plugin_edge_list + kind_edge_list)
    # an edge to a resource of another tool (a migration plan) is kept: whoever holds both graphs draws it
    return {'nodeList': node_list, 'edgeList': edge_list}
