"""The resources of the tool Migration check input as a graph of their own root, in the form of the graph
of the project (dmt/core/graph.py; doc/chk_impl_input.md#as-resources):

    /check-input                         the tool: its landing page
    /connection, /pool, /database        the base resources of the input workspace (base_graph, but the API
                                         systems), their kinds standing under /check-input: what tables are
                                         found through
    /check-input/versioned-plan, /…/{id} the migration check plans kept in versions, and under each the
      /…/{id}/action/{action}            actions it holds (in its latest version)
    /check-input/plan, /plan/{id}        the single migration check plans (no versions, actions named)
    /check-input/action, /action/{id}    the check actions, each a resource of its own
    /check-input/scope, /scope/{id}      the scopes
    /check-input/choice-map, /…/{id}     the option set mappings
    /check-input/plugin, /plugin/{id}    the plugins the tool holds, and what each holds (input_plugin.py,
                                         dmt/plugins/plugin_graph.py)

    plan    -> an action          runs           in the order of the plan (a single plan)
    plan    -> a scope            narrowed by    (a versioned plan: what its latest version names)
    action  -> an option set mapping   through   (an action a versioned plan holds, too)

A reference that finds nothing has no edge: the page of the resource naming it says so.
"""
from __future__ import annotations

from typing import List

from dmt.check_input.input_format import KIND_ACTION, KIND_CHOICE_MAP, KIND_LABEL_MANY, KIND_LIST, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, name_shown, reference_list
from dmt.check_input.input_pack import summary_text
from dmt.check_input.input_problem import problem_count_of, problem_list_of
from dmt.check_input.input_plugin import HOST_ID
from dmt.check_input.input_store import InputStore
from dmt.core.graph import _count, base_graph

ROOT_PATH = '/check-input'
NODE_KIND = {KIND_VERSIONED_PLAN: 'input-versioned-plan', KIND_PLAN: 'input-plan', KIND_ACTION: 'input-action', KIND_SCOPE: 'input-scope', KIND_CHOICE_MAP: 'input-choice-map'}
# an action a versioned plan holds
NODE_KIND_PLAN_ACTION = 'input-plan-action'
COUNT_WORD = {KIND_VERSIONED_PLAN: 'plan', KIND_PLAN: 'plan', KIND_ACTION: 'action', KIND_SCOPE: 'scope', KIND_CHOICE_MAP: 'mapping'}
EDGE_LABEL = {KIND_ACTION: 'runs', KIND_SCOPE: 'narrowed by', KIND_CHOICE_MAP: 'through'}


def resource_path(kind: str, rid: str) -> str:
    return f'{ROOT_PATH}/{kind}/{rid}'


def plan_action_path(pid: str, aid: str) -> str:
    """an action a versioned plan holds"""
    return f'{ROOT_PATH}/{KIND_VERSIONED_PLAN}/{pid}/action/{aid}'


def input_graph(project) -> dict:
    store = InputStore(project)
    node_list: List[dict] = [{'path': ROOT_PATH, 'parent': None, 'kind': 'check-input', 'label': 'Migration check input', 'text': ''}]
    everything = store.everything()
    edge_list: List[dict] = []
    for kind in KIND_LIST:
        found = everything[kind]
        collection = f'{ROOT_PATH}/{kind}'
        node_list.append({'path': collection, 'parent': ROOT_PATH, 'kind': NODE_KIND[kind], 'label': KIND_LABEL_MANY[kind], 'text': _count(len(found), COUNT_WORD[kind]), 'isCollection': True})
        for one in found:
            path = resource_path(kind, one['id'])
            count = problem_count_of(problem_list_of(one, store.find))
            # one without a name of its own yet (an action without its tables) is said so, never by its id
            node_list.append({'path': path, 'parent': collection, 'kind': NODE_KIND[kind], 'label': name_shown(one) or 'Not named yet', 'text': summary_text(one),
                              **({'status': 'failed'} if count['error'] else {'status': 'warning'} if count['warning'] else {}), **({'isUnnamed': True} if not name_shown(one) else {})})
            if kind == KIND_VERSIONED_PLAN and not one.get('problem'):
                if project.workspace.is_example(one['id']):
                    node_list[-1]['isExample'] = True
                _plan_action_nodes(store, one, path, node_list, edge_list)
                continue
            for ref_kind, ref_id, _name, _where in reference_list(one) if not one.get('problem') else []:
                if store.find(ref_kind, ref_id):
                    edge_list.append({'source': path, 'target': resource_path(ref_kind, ref_id), 'label': EDGE_LABEL[ref_kind]})
    # what tables are found through: the base resources of the input workspace, under the root of the tool.
    # The API systems are left out of this tool's drawing (it is kept simple: a database says its own on its
    # page), and with them the edges naming them
    base_node_list, base_edge_list = base_graph(project, ROOT_PATH)
    node_list.extend(node for node in base_node_list if node['kind'] != 'api')
    edge_list.extend(edge for edge in base_edge_list if not edge['target'].startswith('/api/'))
    # the plugins of the tool (doc/dmt_core_plugin.md): each a node, with what it holds under it
    from dmt.plugins.plugin_graph import plugin_graph
    plugin_node_list, plugin_edge_list = plugin_graph(project, HOST_ID)
    # and the plugins of the framework (doc/dmt_core_resource.md), the workspace's: under the same node Plugins
    from dmt.kind.kind_graph import KIND_LIST as KIND_PLUGIN_LIST, kind_graph
    kind_node_list, kind_edge_list = kind_graph(project, ROOT_PATH, has_list=False)
    for node in plugin_node_list:
        if node['kind'] == KIND_PLUGIN_LIST:
            count = sum(1 for one in plugin_node_list + kind_node_list if one['parent'] == node['path'])
            node['text'] = f'{count} plugin{"" if count == 1 else "s"}'
    node_list.extend(plugin_node_list + kind_node_list)
    edge_list.extend(plugin_edge_list + kind_edge_list)
    seen = set()
    edge_list = [edge for edge in edge_list if (edge['source'], edge['target'], edge['label']) not in seen and not seen.add((edge['source'], edge['target'], edge['label']))]
    return {'nodeList': node_list, 'edgeList': edge_list}


def _plan_action_nodes(store: InputStore, plan: dict, path: str, node_list: List[dict], edge_list: List[dict]) -> None:
    """the actions a versioned plan holds in its latest version, each a node under it, in the order they run;
    its scopes and the mappings its actions go through, edges"""
    from dmt.check_input.input_format import version_plan_of
    from dmt.check_input.input_problem import action_problem_list
    body = version_plan_of(plan)
    for side, said in (body.get('scope') or {}).items():
        for _scope_type, ref in said.items():
            if store.find(KIND_SCOPE, ref['id']):
                edge_list.append({'source': path, 'target': resource_path(KIND_SCOPE, ref['id']), 'label': EDGE_LABEL[KIND_SCOPE]})
    for action in body.get('actionList') or []:
        action_path = plan_action_path(plan['id'], action['id'])
        count = problem_count_of(action_problem_list(action, store.find))
        shown = name_shown({**action, 'kind': KIND_ACTION})
        node_list.append({'path': action_path, 'parent': path, 'kind': NODE_KIND_PLAN_ACTION, 'label': shown or 'Not named yet',
                          'text': summary_text({**action, 'kind': KIND_ACTION}), **({'status': 'failed'} if count['error'] else {'status': 'warning'} if count['warning'] else {}),
                          **({'isUnnamed': True} if not shown else {})})
        for rule in action.get('columnList') or []:
            ref = ((rule.get('choice') or {}).get('map') or {}).get('ref')
            if ref and store.find(KIND_CHOICE_MAP, ref):
                edge_list.append({'source': action_path, 'target': resource_path(KIND_CHOICE_MAP, ref), 'label': EDGE_LABEL[KIND_CHOICE_MAP]})
