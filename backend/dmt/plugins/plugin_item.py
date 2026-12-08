"""The things of a plugin a person makes and names (doc/dmt_core_plugin.md#the-things-of-a-plugin): listed,
removed, and carried as files, for whatever plugin declares them (PluginItemKind of plugin_core.py). The
host has no code for any of them: a tool listing what it holds, writing a pack or taking one in asks here.

    item_list(instance)                     every thing of every kind it declares: [{ what, id, name, … }]
    item_take(instance, what, id)           one as its file says it: what a file of it carries
    item_put(instance, what, data, …)       one read from a file written into the instance: its id kept when
                                            it is free; one here holding the same is left; one here holding
                                            something else is taken in beside it (copy), replaces it (replace)
                                            or is left (skip)
    item_remove(instance, what, id)         one removed, with what its plugin says goes with it

A thing names what it asks of its host by id with the name it had ({ type, id, name }): carried into
another workspace, what it names is found there or said not found, never refused.
"""
from __future__ import annotations

import copy
from typing import Dict, List, Optional

from dmt.core.error import invalid, not_found
from dmt.plugins.plugin_core import PluginItemKind
from dmt.plugins.plugin_instance import PluginInstance
from dmt.util.ids import id_new, time_now

CONFLICT_LIST = ['copy', 'replace', 'skip']
# what two copies of one thing are not compared by: who it is and when it was written
ENVELOPE_KEY_LIST = ('format', 'id', 'timeCreated', 'timeUpdated')


def item_kind_list(instance: PluginInstance) -> List[PluginItemKind]:
    return list(instance.plugin.item_list) if instance.plugin else []


def item_kind_of(instance: PluginInstance, what: str) -> PluginItemKind:
    found = next((one for one in item_kind_list(instance) if one.what == what), None)
    if not found:
        said = ', '.join(one.what for one in item_kind_list(instance)) or 'nothing'
        raise not_found(f'the plugin {instance.plugin_id or instance.id} keeps no {what or "thing"} a person hands on: it keeps {said}')
    return found


def item_path(instance: PluginInstance, what: str, rid: str) -> str:
    return f'{instance.app_path}/{what}/{rid}'


def _described(instance: PluginInstance, kind: PluginItemKind, data: dict) -> dict:
    out = {'what': kind.what, 'label': kind.label, 'id': data['id'], 'name': data.get('name') or data['id'], 'path': item_path(instance, kind.what, data['id']),
           'timeCreated': data.get('timeCreated'), 'timeUpdated': data.get('timeUpdated')}
    if data.get('problem'):
        out['problem'] = data['problem']
        return out
    try:
        out['summary'] = kind.summary(data) if kind.summary else ''
        out['needList'] = [dict(one) for one in (kind.need(data) if kind.need else []) if one]
    except Exception as error:   # what a plugin says of a thing never keeps the list from being read
        out['summary'] = f'not read: {getattr(error, "message", None) or error}'
        out['needList'] = []
    return out


def item_list(instance: PluginInstance) -> List[dict]:
    """every thing of every kind the plugin declares, a kind after the other, each in the order it was made"""
    out: List[dict] = []
    for kind in item_kind_list(instance):
        for data in kind.folder(instance).all():
            out.append(_described(instance, kind, data))
    return out


def item_take(instance: PluginInstance, what: str, rid: str) -> dict:
    """one thing as its file says it: what a file of it carries. One whose file is not read is refused"""
    kind = item_kind_of(instance, what)
    data = kind.folder(instance).get(rid)
    if data.get('problem'):
        raise invalid(f'{data.get("name") or rid}: {data["problem"]}. Put it right or leave it out')
    return copy.deepcopy(data)


def item_body(data: dict) -> Dict:
    return {key: value for key, value in (data or {}).items() if key not in ENVELOPE_KEY_LIST}


def item_state(instance: PluginInstance, what: str, data: dict) -> dict:
    """what a thing read from a file is to the instance: { state: new | same | differs, nameHere? }"""
    kind = item_kind_of(instance, what)
    here = kind.folder(instance).find(str(data.get('id') or ''))
    if not here:
        return {'state': 'new'}
    return {'state': 'same' if not here.get('problem') and item_body(here) == item_body(_checked(kind, instance, data)) else 'differs', 'nameHere': here.get('name') or here['id']}


def _checked(kind: PluginItemKind, instance: PluginInstance, data: dict) -> dict:
    return kind.folder(instance).check(copy.deepcopy(data))


def item_put(instance: PluginInstance, what: str, data: dict, name: str = '', on_conflict: str = 'copy') -> dict:
    """a thing read from a file written into the instance: { what, id, name, state, idBefore? }, state
    added | replaced | copied | same | skipped. name: the name it gets here (its own without one)"""
    if on_conflict not in CONFLICT_LIST:
        raise invalid(f'a thing already here is taken as one of {", ".join(CONFLICT_LIST)}')
    if not isinstance(data, dict) or not data.get('id'):
        raise invalid('a thing of a plugin read from a file says its id')
    kind = item_kind_of(instance, what)
    folder = kind.folder(instance)
    body = copy.deepcopy(data)
    if name:
        body['name'] = str(name)
    before = str(body['id'])
    here = folder.find(before)
    said = lambda written, state: {'what': what, 'id': written['id'], 'name': written.get('name') or written['id'], 'state': state, 'path': item_path(instance, what, written['id']),  # noqa: E731
                                   **({'idBefore': before} if written['id'] != before else {})}
    if not here:
        return said(folder.write({**body, 'timeUpdated': body.get('timeUpdated') or time_now()}), 'added')
    if not here.get('problem') and item_body(here) == item_body(folder.check(copy.deepcopy(body))):
        return said(here, 'same')
    if on_conflict == 'skip':
        return said(here, 'skipped')
    if on_conflict == 'replace':
        return said(folder.write({**body, 'timeUpdated': body.get('timeUpdated') or time_now()}), 'replaced')
    now = time_now()
    return said(folder.write({**body, 'id': id_new(), 'timeCreated': now, 'timeUpdated': now}), 'copied')


def item_remove(instance: PluginInstance, what: str, rid: str) -> dict:
    kind = item_kind_of(instance, what)
    if kind.remove:
        return kind.remove(instance, rid) or {'id': rid}
    return kind.folder(instance).remove(rid)


def host_item_list(project, host_id: str) -> List[dict]:
    """every thing of every instance a host holds: [{ plugin, instance, instanceName, what, id, name, … }]"""
    from dmt.plugins.plugin_instance import instance_list
    out: List[dict] = []
    for instance in instance_list(project, host_id):
        if not instance.plugin:
            continue
        for one in item_list(instance):
            out.append({'plugin': instance.plugin_id, 'instance': instance.id, 'instanceName': instance.name, **one})
    return out


def instance_of_plugin(project, host_id: str, plugin_id: str, instance_id: Optional[str] = None) -> PluginInstance:
    """the instance of a plugin a file of one of its things is taken into: the one named, else the one a
    host of one instance of each has, else the first there is"""
    from dmt.plugins.plugin_instance import instance_get, instance_list
    if instance_id:
        return instance_get(project, host_id, instance_id, plugin_id)
    found = next((one for one in instance_list(project, host_id) if one.plugin_id == plugin_id), None)
    if not found:
        raise not_found(f'this tool holds no instance of the plugin {plugin_id}')
    return found
