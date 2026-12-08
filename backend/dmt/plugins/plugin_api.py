"""The apis of the plugin mechanism (doc/dmt_core_plugin.md#the-apis): what a host holds, its instances,
what a host answers a plugin. The apis of each plugin are its own (dmt/plugins/{plugin}/), named
plugin/{plugin}/… and taking `host` and `instance` as these do.

    plugin/list { host }                         the plugins a host offers and its instances
    plugin/instance/create { host, plugin, name? }   another instance (a host holding several of one)
    plugin/instance/rename { host, instance, name }
    plugin/instance/remove { host, instance }        its folder, whole
    plugin/resource/list { host, type }          what the host has of a type, for a plugin to name
    plugin/resource/resolve { host, refList }    references held against what is there
    plugin/item/list { host }                    the things of every instance a person makes and names (a query, a comparison)
    plugin/item/remove { host, instance, what, id }   one removed, with what its plugin says goes with it
"""
from __future__ import annotations

from typing import List, Optional

from dmt.api.registry import api


@api('plugin/list', 'the plugins a tool holds: those it offers (each with its words and what it asks of its host) and its instances, each a folder of its own')
def api_plugin_list(ctx, host: str):
    from dmt.plugins.plugin_core import host_plugin_list
    from dmt.plugins.plugin_instance import host_checked, instance_summary_list
    found = host_checked(ctx.project, host)
    return {'host': found.describe(), 'pluginList': [one.describe() for one in host_plugin_list(found)], 'instanceList': instance_summary_list(ctx.project, host)}


@api('plugin/instance/create', 'another instance of a plugin, in a tool holding several of one: a folder of its own, working apart from every other')
def api_instance_create(ctx, host: str, plugin: str, name: str = ''):
    from dmt.plugins.plugin_instance import instance_create
    return instance_create(ctx.project, host, plugin, name).describe()


@api('plugin/instance/rename', 'an instance given another name (a tool holding one instance of each plugin names none)')
def api_instance_rename(ctx, host: str, instance: str, name: str):
    from dmt.plugins.plugin_graph import plugin_rename
    from dmt.plugins.plugin_instance import host_checked, instance_get
    found = host_checked(ctx.project, host)
    plugin_rename(ctx.project, f'{found.plugin_root}/{instance}', name)
    return instance_get(ctx.project, host, instance).describe()


@api('plugin/instance/remove', 'an instance removed: its folder, whole, with everything the plugin kept in it. Nothing outside it is touched')
def api_instance_remove(ctx, host: str, instance: str):
    from dmt.plugins.plugin_instance import instance_remove
    return instance_remove(ctx.project, host, instance)


@api('plugin/resource/list', 'what a tool has of a type (database), for a plugin to name: each with its id and its name')
def api_resource_list(ctx, host: str, type: str = 'database'):
    from dmt.plugins.plugin_instance import host_checked
    from dmt.plugins.plugin_resource import resource_list
    host_checked(ctx.project, host)
    return {'type': type, 'resourceList': resource_list(ctx.project, type)}


@api('plugin/resource/resolve', 'references a plugin keeps ({ type, id, name }) held against what the tool has now: each found, or not found and said')
def api_resource_resolve(ctx, host: str, refList: Optional[List[dict]] = None):
    from dmt.plugins.plugin_instance import host_checked
    from dmt.plugins.plugin_resource import ref_check, resource_resolve
    host_checked(ctx.project, host)
    return {'resourceList': [resource_resolve(ctx.project, ref_check(ref)) for ref in refList or []]}


@api('plugin/item/list', 'the things of the plugins of a tool a person makes, names and hands on as files (a query, a comparison): every one of every instance, each with what it names of the tool')
def api_item_list(ctx, host: str):
    from dmt.plugins.plugin_item import host_item_list
    return {'itemList': host_item_list(ctx.project, host)}


@api('plugin/item/remove', 'a thing of a plugin removed (a query, a comparison), with what its plugin says goes with it: the result of its last run nobody kept')
def api_item_remove(ctx, host: str, instance: str, what: str, id: str):
    from dmt.plugins.plugin_instance import instance_get
    from dmt.plugins.plugin_item import item_remove
    return item_remove(instance_get(ctx.project, host, instance), what, id)
