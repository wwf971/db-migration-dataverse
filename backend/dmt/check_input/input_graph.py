"""The resources of the tool Migration check input as a graph of their own root, in the form of the graph
of the project (dmt/core/graph.py; doc/chk_impl_input.md#as-resources):

    /check-input                         the tool: its landing page
    /connection, /pool, /database        the base resources of the input workspace (base_graph, but the API
                                         systems), their kinds standing under /check-input: what tables are
                                         found through
    /check-input/plan, /plan/{id}        the migration check plans written here
    /check-input/action, /action/{id}    the check actions, each a resource of its own
    /check-input/scope, /scope/{id}      the scopes
    /check-input/choice-map, /…/{id}     the option set mappings
    /check-input/plugin, /plugin/{id}    the plugins the tool holds, and what each holds (input_plugin.py,
                                         dmt/plugins/plugin_graph.py)

    plan    -> an action          runs           in the order of the plan
    plan    -> a scope            narrowed by
    action  -> an option set mapping   through

A reference that finds nothing has no edge: the page of the resource naming it says so.
"""
from __future__ import annotations

from typing import List

from dmt.check_input.input_format import KIND_ACTION, KIND_CHOICE_MAP, KIND_LABEL_MANY, KIND_LIST, KIND_PLAN, KIND_SCOPE, name_shown, reference_list
from dmt.check_input.input_pack import summary_text
from dmt.check_input.input_problem import problem_count_of, problem_list_of
from dmt.check_input.input_plugin import HOST_ID
from dmt.check_input.input_store import InputStore
from dmt.core.graph import _count, base_graph

ROOT_PATH = '/check-input'
NODE_KIND = {KIND_PLAN: 'input-plan', KIND_ACTION: 'input-action', KIND_SCOPE: 'input-scope', KIND_CHOICE_MAP: 'input-choice-map'}
COUNT_WORD = {KIND_PLAN: 'plan', KIND_ACTION: 'action', KIND_SCOPE: 'scope', KIND_CHOICE_MAP: 'mapping'}
EDGE_LABEL = {KIND_ACTION: 'runs', KIND_SCOPE: 'narrowed by', KIND_CHOICE_MAP: 'through'}


def resource_path(kind: str, rid: str) -> str:
    return f'{ROOT_PATH}/{kind}/{rid}'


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
    node_list.extend(plugin_node_list)
    edge_list.extend(plugin_edge_list)
    seen = set()
    edge_list = [edge for edge in edge_list if (edge['source'], edge['target'], edge['label']) not in seen and not seen.add((edge['source'], edge['target'], edge['label']))]
    return {'nodeList': node_list, 'edgeList': edge_list}
