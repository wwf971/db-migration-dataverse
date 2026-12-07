"""The plugin mechanism (doc/dmt_core_plugin.md): **a plugin is a template of a small tool of its own, an
instance of it a folder of data of its own, and a host the tool an instance is shown in.**

    plugin     what is declared here once (PluginDeclare): its id, its words, what it asks of its host
               (needList), the functions the mechanism calls of it (its nodes in the graph of the host,
               a name changed by its path). Its code is a folder of its own, dmt/plugins/{plugin}/
    instance   one copy of a plugin, working on a folder of its own and nothing else
               (plugin_instance.py): two instances of one plugin never meet
    host       a tool holding instances (host_declare): its root in the path system, the plugins it
               offers, whether it holds one instance of each (isSingle: the instance is then never
               named to a person, only the plugin)

A plugin depends on nothing of its host but what it asks for by type (plugin_resource.py: a database),
named by id with the name it had, and tolerated when it is not found any more. So one plugin is loaded
by any tool, and one tool by any number of them.

The exports registered beside this module (option_set_excel.py, er_diagram_html.py,
mig_table_order_excel.py) are the earlier, lighter thing called a plugin: an action added to a menu of
a page (a slot), keeping nothing. They are not instances and have no folder.

    plugin_register(declare)             a plugin made known (by its own package, when the apis load)
    host_declare(host, root, pluginList) a tool saying it holds plugins
    plugin_of(id), host_of(id)           found, or refused
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional

from dmt.core.error import invalid, not_found
from dmt.util.ids import slug_check

# what a plugin may ask of its host, by type (plugin_resource.py holds who answers each)
NEED_TYPE_LIST = ['database']


class PluginDeclare:
    """A plugin as it is declared (doc/dmt_core_plugin.md#a-plugin).

        id            lowercase letters, digits, "-": the folder of its instances is named by it
        label, what   how a person names it, and a sentence saying what it is for
        icon          a word of the icon nodes of the app
        version       of what its instances keep (a number): an instance says the version that wrote it
        needList      what it asks of its host: [{ type, what }], type one of NEED_TYPE_LIST. Asked, never
                      required: an instance works on with a reference that finds nothing
        graph         graph(instance, path) -> (nodeList, edgeList): what it holds, as nodes under its own
                      node (path), in the form of the graph of a tool
        rename        rename(instance, partList, name): a thing of it given another name, by the rest of
                      its path
        summary       summary(instance) -> a few words under its name ("3 queries")
    """

    def __init__(self, id: str, label: str, what: str = '', icon: str = 'package', version: int = 1, need_list: Optional[List[dict]] = None,
                 graph: Optional[Callable] = None, rename: Optional[Callable] = None, summary: Optional[Callable] = None):
        self.id = slug_check(id, 'the id of a plugin')
        self.label = label
        self.what = what
        self.icon = icon
        self.version = int(version)
        self.need_list = [dict(one) for one in need_list or []]
        for need in self.need_list:
            if need.get('type') not in NEED_TYPE_LIST:
                raise invalid(f'the plugin {id} asks for {need.get("type")!r}: a host answers {", ".join(NEED_TYPE_LIST)}')
        self.graph = graph
        self.rename = rename
        self.summary = summary

    def describe(self) -> dict:
        return {'id': self.id, 'label': self.label, 'what': self.what, 'icon': self.icon, 'version': self.version, 'needList': self.need_list}


class PluginHost:
    """A tool holding plugins (doc/dmt_core_plugin.md#a-host).

        id            the id of the tool (check-input)
        root          its root in the path system: its plugins stand at {root}/plugin/{instance}
        plugin_list   the plugins it offers, in the order they are listed
        is_single     it holds one instance of each plugin, made for it: its id is the id of the plugin,
                      and a person only ever sees the plugin
        project_check project_check(project): refuses a workspace that is not this tool's
    """

    def __init__(self, id: str, root: str, plugin_list: List[str], is_single: bool = True, project_check: Optional[Callable] = None):
        self.id = slug_check(id, 'the id of a host')
        self.root = '/' + root.strip('/')
        self.plugin_list = list(plugin_list)
        self.is_single = bool(is_single)
        self.project_check = project_check

    @property
    def plugin_root(self) -> str:
        return f'{self.root.rstrip("/")}/plugin'

    def describe(self) -> dict:
        return {'id': self.id, 'root': self.root, 'pluginRoot': self.plugin_root, 'isSingle': self.is_single, 'pluginList': list(self.plugin_list)}


PLUGIN_BY_ID: Dict[str, PluginDeclare] = {}
HOST_BY_ID: Dict[str, PluginHost] = {}


def plugin_register(declare: PluginDeclare) -> PluginDeclare:
    PLUGIN_BY_ID[declare.id] = declare
    return declare


def host_declare(host: str, root: str, plugin_list: List[str], is_single: bool = True, project_check: Optional[Callable] = None) -> PluginHost:
    HOST_BY_ID[host] = PluginHost(host, root, plugin_list, is_single, project_check)
    return HOST_BY_ID[host]


def plugin_find(plugin_id: str) -> Optional[PluginDeclare]:
    return PLUGIN_BY_ID.get(str(plugin_id or ''))


def plugin_of(plugin_id: str) -> PluginDeclare:
    found = plugin_find(plugin_id)
    if not found:
        raise not_found(f'no plugin {plugin_id}: this build has {", ".join(sorted(PLUGIN_BY_ID)) or "none"}')
    return found


def host_of(host: str) -> PluginHost:
    found = HOST_BY_ID.get(str(host or ''))
    if not found:
        raise not_found(f'{host or "nothing"} holds no plugin: the tools that do are {", ".join(sorted(HOST_BY_ID)) or "none"}')
    return found


def host_of_path(path: str) -> Optional[PluginHost]:
    """the host a path of the app lies in, when it is a path of a plugin: {root}/plugin/..."""
    said = '/' + '/'.join(part for part in str(path or '').split('/') if part)
    for host in HOST_BY_ID.values():
        if said == host.plugin_root or said.startswith(host.plugin_root + '/'):
            return host
    return None


def host_plugin_list(host: PluginHost) -> List[PluginDeclare]:
    """the plugins a host offers that this build has, in its order"""
    return [PLUGIN_BY_ID[plugin_id] for plugin_id in host.plugin_list if plugin_id in PLUGIN_BY_ID]
