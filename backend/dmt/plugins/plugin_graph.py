"""The plugins of a host as nodes of its graph (doc/dmt_core_plugin.md#in-the-graph-of-its-host), so the
path bar and the side panel of the app draw them with no code of their own:

    {root}/plugin                      Plugins: the plugins the host holds
    {root}/plugin/{instance}           an instance (in a host of one instance a plugin: the plugin)
    {root}/plugin/{instance}/…         what the plugin holds, as its own graph function says

    kinds   plugin-list (Plugins), plugin.{plugin} (an instance of it; plugin: of a plugin this build lacks),
            plugin.{plugin}.{what} (what a plugin holds: its own to name)

    plugin_graph(project, host)        (nodeList, edgeList), added by the host to its graph
    plugin_rename(project, path, name) a thing of a plugin given another name, by its path
"""
from __future__ import annotations

from typing import List, Tuple

from dmt.core.error import invalid
from dmt.plugins.plugin_core import host_of, host_of_path
from dmt.plugins.plugin_instance import instance_get, instance_list

KIND_LIST = 'plugin-list'
KIND_PLUGIN = 'plugin'


def plugin_graph(project, host_id: str) -> Tuple[List[dict], List[dict]]:
    host = host_of(host_id)
    found = instance_list(project, host_id)
    count = len(found)
    node_list: List[dict] = [{'path': host.plugin_root, 'parent': host.root, 'kind': KIND_LIST, 'label': 'Plugins', 'text': f'{count} plugin{"" if count == 1 else "s"}', 'isCollection': True}]
    edge_list: List[dict] = []
    for instance in found:
        plugin = instance.plugin
        text = ''
        held_node_list: List[dict] = []
        held_edge_list: List[dict] = []
        if plugin is None:
            text = 'not of this build'
        else:
            # what a plugin says of itself never keeps the rest of the tool from being drawn
            try:
                text = plugin.summary(instance) if plugin.summary else ''
                if plugin.graph:
                    held_node_list, held_edge_list = plugin.graph(instance, instance.app_path)
            except Exception as error:
                text = f'not read: {getattr(error, "message", None) or error}'
        # its kind says which plugin it is of (plugin.query), so the app draws each with its own mark
        node_list.append({'path': instance.app_path, 'parent': host.plugin_root, 'kind': f'{KIND_PLUGIN}.{plugin.id}' if plugin else KIND_PLUGIN, 'label': instance.name, 'text': text, 'plugin': instance.plugin_id, 'instance': instance.id,
                          **({'icon': plugin.icon} if plugin else {'status': 'warning'})})
        node_list.extend(held_node_list)
        edge_list.extend(held_edge_list)
    return node_list, edge_list


def plugin_rename(project, path: str, name: str) -> None:
    """{root}/plugin/{instance}: the instance (in a host of several of a plugin); below it: the plugin's"""
    host = host_of_path(path)
    part = [one for one in str(path or '').split('/') if one][len([one for one in host.plugin_root.split('/') if one]):] if host else []
    if not host or not part:
        raise invalid(f'nothing at {path} can be renamed')
    instance = instance_get(project, host.id, part[0])
    if len(part) == 1:
        if host.is_single:
            raise invalid('a plugin keeps its name')
        instance.rename(name)
        return
    if not instance.plugin or not instance.plugin.rename:
        raise invalid(f'nothing at {path} can be renamed')
    instance.plugin.rename(instance, part[1:], name)
