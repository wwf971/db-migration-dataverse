"""The plugins of a workspace as nodes of the graph of a tool (doc/dmt_core_resource.md#in-the-app), so the path bar
and the side panel of the app draw them with no code of their own. A plugin has one instance a workspace, and every
tool working on databases shows it under its own root:

    {root}/plugin                          Plugins: the plugins there are
    {root}/plugin/{plugin}                 a plugin (its instance: there whether it wrote something yet or not)
    {root}/plugin/{plugin}/{node}/{item}   an item it holds, of a type whose hold says its word in paths (node)

    kinds   plugin-list, plugin.{plugin}, plugin.{plugin}.{node}

    kind_graph(project, root, has_list)    (nodeList, edgeList) of the plugins of the framework
    kind_path_parse(path)                  { root, plugin, node, item } of such a path, else None
    kind_rename(project, path, name)       an item of a plugin given another name, by its path

What a node says of an item is what the record of the item says (its name, text, status: Resource.item_digest), so a
plugin run through its host is drawn the same.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from dmt.core.error import invalid
from dmt.kind.kind_declare import kind_set
from dmt.kind.kind_resource import resource_class_of, resource_open

SEGMENT = 'plugin'
KIND_LIST = 'plugin-list'
KIND_PLUGIN = 'plugin'
# the roots of the tools showing the plugins of a workspace (app/frontend/src/tool.js: those working on databases)
ROOT_LIST = ['/', '/check', '/check-input']


def _count(number: int, word: str, plural: str) -> str:
    return f'{number} {word if number == 1 else plural}'


def plugin_kind_list() -> List[dict]:
    return [kind for kind in kind_set().list() if kind['isPlugin']]


def kind_graph(project, root: str = '/', has_list: bool = True) -> Tuple[List[dict], List[dict]]:
    """has_list: the node Plugins itself is given (a tool whose plugins of the mechanism before give it: False)"""
    base = f'{root.rstrip("/")}/{SEGMENT}'
    found = plugin_kind_list()
    node_list: List[dict] = []
    if has_list:
        node_list.append({'path': base, 'parent': root, 'kind': KIND_LIST, 'label': 'Plugins', 'text': _count(len(found), 'plugin', 'plugins'), 'isCollection': True})
    for kind in found:
        path = f'{base}/{kind["id"]}'
        held_list: List[dict] = []
        text, status = '', ''
        # what a plugin says of itself never keeps the rest of the tool from being drawn
        try:
            cls = resource_class_of(kind)
            if not cls:
                text, status = 'not of this build', 'warning'
            else:
                resource = cls(project, kind['id'])
                said = []
                for hold in kind['holdList']:
                    if not hold['node']:
                        continue
                    record_list = resource.item_list(hold['type'])
                    said.append(_count(len(record_list), hold['label'].lower(), hold['labelMany'].lower()))
                    for record in record_list:
                        held_list.append({'path': f'{path}/{hold["node"]}/{record["id"]}', 'parent': path, 'kind': f'{KIND_PLUGIN}.{kind["id"]}.{hold["node"]}', 'label': record.get('name') or record['id'],
                                          'text': str(record.get('text') or ''), **({'status': record['status']} if record.get('status') else {})})
                text = ' · '.join(said)
        except Exception as error:  # noqa: BLE001
            text, status = f'not read: {getattr(error, "message", None) or error}', 'warning'
        node_list.append({'path': path, 'parent': base, 'kind': f'{KIND_PLUGIN}.{kind["id"]}', 'label': kind['label'], 'text': text, 'plugin': kind['id'], 'instance': kind['id'],
                          **({'icon': kind['icon']} if kind['icon'] else {}), **({'status': status} if status else {})})
        node_list.extend(held_list)
    return node_list, []


def kind_path_parse(path: str) -> Optional[dict]:
    part = [one for one in str(path or '').split('/') if one]
    for root in sorted(ROOT_LIST, key=len, reverse=True):
        head = [one for one in root.split('/') if one]
        if part[:len(head)] != head or len(part) <= len(head) + 1 or part[len(head)] != SEGMENT:
            continue
        kind = kind_set().find(part[len(head) + 1])
        if not kind or not kind['isPlugin']:
            return None
        rest = part[len(head) + 2:]
        return {'root': root, 'plugin': kind['id'], 'node': rest[0] if rest else '', 'item': rest[1] if len(rest) > 1 else '', 'rest': rest[2:]}
    return None


def kind_rename(project, path: str, name: str) -> None:
    found = kind_path_parse(path)
    kind = kind_set().get(found['plugin']) if found else None
    if not found or not found['item'] or found['rest'] or not any(hold['node'] == found['node'] for hold in kind['holdList']):
        raise invalid(f'nothing at {path} can be renamed')
    resource_open(project, {'kind': kind['id'], 'id': kind['id']}).item_rename(found['item'], name)
