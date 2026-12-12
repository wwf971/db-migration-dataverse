"""Everything the input workspace holds that a person makes, names, removes and hands on, said one way
(doc/chk_impl_input.md#entries): an **entry**. What a pack is prepared from, what a pack carries and what
the panel managing the workspace lists are the same entries, in one tree.

    type      kind                              id                  what it is as a file
    input     versioned-plan | plan | action | scope | choice-map
                                                its id              its file of the fixed format (input_format.py; a
                                                                    versioned plan: its history in it, input_version.py)
    resource  connection | pool | database | scope   its key        its resource file (dmt/file: dmt.resource/1)
    plugin    {plugin}.{what} (query.query)     its id              the file its plugin keeps of it (plugin_item.py)

An entry is named `{ type, kind, id }`, or by its id as a text, `{type}:{kind}:{id}`; one saying no type
is a resource of the input tool (input), as a pack named them before it carried anything else.

    source_tree(project)            the tree of what there is: the kinds as folders, the entries under them,
                                    each with what goes with it (namedList) and what it names otherwise (needList)

The entries that are no resource of the input tool (a base resource, a thing of a plugin) are every
tool's: built, read, said against a workspace and taken in by dmt/pack/pack_entry.py, whose names are
answered here too.

The base resources are those the tool takes as files (FILE_KIND, its toolList); a kind of thing of a plugin
is one its plugin declares (PluginItemKind). Nothing here knows a kind by its name.
"""
from __future__ import annotations

from typing import Any, List, Tuple

from dmt.check_input.input_format import KIND_LABEL, KIND_LABEL_MANY, KIND_LIST, id_check, kind_check, name_shown, reference_list
from dmt.core.error import invalid
from dmt.pack.pack_entry import (PLUGIN_FOLDER, RESOURCE_FOLDER, RESOURCE_LABEL_MANY, RESOURCE_ORDER, RESOURCE_ORDERED_SET, RESOURCE_SHOWN_ORDER,  # noqa: F401
                                 TYPE_INPUT, TYPE_LIST, TYPE_PLUGIN, TYPE_RESOURCE, _count, _example, _held_list, _resource_need, _resource_record_list,
                                 _resource_text, entry_id, plugin_entry_import, plugin_entry_read, plugin_entry_state, plugin_file_build, plugin_file_name,
                                 plugin_kind_split, resource_entry_import, resource_entry_read, resource_entry_state, resource_file_build, resource_file_name,
                                 resource_kind_check, resource_kind_list)

TOOL_ID = 'check-input'
NODE_KIND = {'versioned-plan': 'input-versioned-plan', 'plan': 'input-plan', 'action': 'input-action', 'scope': 'input-scope', 'choice-map': 'input-choice-map'}


def ref_check(ref: Any) -> Tuple[str, str, str]:
    """(type, kind, id) of an entry named { type?, kind, id } or '{type}:{kind}:{id}'"""
    if isinstance(ref, str):
        part = ref.split(':', 2)
        if len(part) != 3:
            raise invalid(f'{ref!r} names no entry: an entry is {{type}}:{{kind}}:{{id}}')
        ref = {'type': part[0], 'kind': part[1], 'id': part[2]}
    if not isinstance(ref, dict):
        raise invalid('an entry is named { type, kind, id }')
    entry_type = str(ref.get('type') or TYPE_INPUT)
    if entry_type not in TYPE_LIST:
        raise invalid(f'an entry is one of {", ".join(TYPE_LIST)}, not {entry_type!r}')
    kind, rid = str(ref.get('kind') or ''), str(ref.get('id') or '')
    if entry_type == TYPE_INPUT:
        return entry_type, kind_check(kind), id_check(rid, 'the id of a resource')
    if not kind or not rid or ':' in kind or '/' in rid or '\\' in rid or rid.startswith('.'):
        raise invalid('an entry is named { type, kind, id }')
    if entry_type == TYPE_RESOURCE:
        resource_kind_check(kind, TOOL_ID)
    elif '.' not in kind:
        raise invalid(f'a thing of a plugin is of the kind {{plugin}}.{{what}}, not {kind!r}')
    return entry_type, kind, rid


def source_tree(project) -> dict:
    """What the input workspace holds, as the tree a pack is prepared from and the workspace is managed
    in: { itemList: [{ id, parentId, name, isFolder?, … }] }, a kind a folder, in the order of the side
    panel. A folder says what is made in it (make: { type, kind }); an entry says

        type, kind, key      what names it ({ type, kind, id: key }); id: its id as a text
        name, text           its name (isUnnamed: it has none of its own yet), a few words of what it holds
        nodeKind, path       its kind among the nodes of the app (its mark), its page
        namedList            the entries that go with it into a pack (the actions and scopes of a plan, the
                             mappings of an action): ids of entries here
        needList             what it names otherwise, found here (a pool its connections and its database, a
                             query its database): ids. missingList: what it names and is not here, in words
        errorCount, warningCount, problem   what it still lacks; a file that is not read
        isOrdered            a person puts it in order among those of its folder
        isExample            it is of an example instance
    """
    from dmt.check_input.input_pack import summary_text
    from dmt.check_input.input_problem import problem_count_of, problem_list_of
    from dmt.check_input.input_store import InputStore
    store = InputStore(project)
    item_list: List[dict] = []
    everything = store.everything()
    for kind in KIND_LIST:
        folder = f'{TYPE_INPUT}:{kind}'
        item_list.append({'id': folder, 'parentId': None, 'isFolder': True, 'name': KIND_LABEL_MANY[kind], 'nodeKind': NODE_KIND[kind], 'make': {'type': TYPE_INPUT, 'kind': kind},
                          'path': f'/check-input/{kind}', 'text': str(len(everything[kind]))})
        for one in everything[kind]:
            named, missing = [], []
            for ref_kind, ref_id, ref_name, _where in ([] if one.get('problem') else reference_list(one)):
                if store.find(ref_kind, ref_id):
                    named.append(entry_id(TYPE_INPUT, ref_kind, ref_id))
                else:
                    missing.append({'kind': ref_kind, 'id': ref_id, 'name': ref_name or ref_id})
            count = problem_count_of(problem_list_of(one, store.find))
            item_list.append({'id': entry_id(TYPE_INPUT, kind, one['id']), 'parentId': folder, 'type': TYPE_INPUT, 'kind': kind, 'key': one['id'], 'name': name_shown(one) or '',
                              'isUnnamed': not name_shown(one), 'text': summary_text(one), 'nodeKind': NODE_KIND[kind], 'path': f'/check-input/{kind}/{one["id"]}',
                              'namedList': list(dict.fromkeys(named)), 'needList': [], 'missingList': missing, 'errorCount': count['error'], 'warningCount': count['warning'],
                              'isOrdered': True, 'timeUpdated': one.get('timeUpdated'), **({'problem': one['problem']} if one.get('problem') else {}),
                              **({'isExample': True} if kind == 'versioned-plan' and project.workspace.is_example(one['id']) else {})})
    # in the order of the side panel (a pool stands with the connections it is made of), not the order they are taken in
    kind_list = sorted(resource_kind_list(TOOL_ID), key=lambda kind: RESOURCE_SHOWN_ORDER.index(kind) if kind in RESOURCE_SHOWN_ORDER else len(RESOURCE_SHOWN_ORDER))
    database_list = _resource_record_list(project, 'database')
    for kind in kind_list:
        from dmt.file.file_kind import FILE_KIND
        declared = FILE_KIND[kind]
        folder = f'{TYPE_RESOURCE}:{kind}'
        if declared.get('heldUnder'):
            # held by a database here (a plan holds none in this workspace): a folder a database that has some
            held_list = _held_list(project, kind, database_list)
            item_list.append({'id': folder, 'parentId': None, 'isFolder': True, 'name': RESOURCE_LABEL_MANY.get(kind, declared['label']), 'nodeKind': kind, 'text': str(sum(len(one[1]) for one in held_list))})
            for database, scope_list in held_list:
                holder = f'{folder}@{database["id"]}'
                item_list.append({'id': holder, 'parentId': folder, 'isFolder': True, 'name': database.get('name') or database['id'], 'nodeKind': 'database', 'text': str(len(scope_list)),
                                  'path': f'/database/{database["id"]}', **_example(database)})
                for scope in scope_list:
                    key = f'{database["id"]}{declared["heldUnder"]}{scope["id"]}'
                    item_list.append({'id': entry_id(TYPE_RESOURCE, kind, key), 'parentId': holder, 'type': TYPE_RESOURCE, 'kind': kind, 'key': key, 'name': scope.get('name') or scope['id'],
                                      'text': _count(len(scope.get('itemList') or []), 'table' if scope.get('type') == 'table' else 'option set'), 'nodeKind': kind,
                                      'path': f'/database/{database["id"]}{declared["pathPart"]}{scope["id"]}', 'namedList': [], 'needList': [], 'missingList': [],
                                      'holder': database['id'], 'holderName': database.get('name') or database['id'], **_example(database)})
            continue
        record_list = _resource_record_list(project, kind)
        item_list.append({'id': folder, 'parentId': None, 'isFolder': True, 'name': RESOURCE_LABEL_MANY.get(kind, declared['label']), 'nodeKind': kind, 'make': {'type': TYPE_RESOURCE, 'kind': kind},
                          'path': declared['pathPrefix'].rstrip('/'), 'text': str(len(record_list))})
        for one in record_list:
            need = _resource_need(kind, one)
            item_list.append({'id': entry_id(TYPE_RESOURCE, kind, one['id']), 'parentId': folder, 'type': TYPE_RESOURCE, 'kind': kind, 'key': one['id'], 'name': one.get('name') or one['id'],
                              'text': _resource_text(kind, one), 'nodeKind': kind, 'path': f'{declared["pathPrefix"]}{one["id"]}', 'namedList': [], 'needList': need, 'missingList': [],
                              'isOrdered': kind in RESOURCE_ORDERED_SET, **_example(one)})
    item_list.extend(_plugin_tree(project))
    # what is needed and not here is left out of needList: only entries of the tree are named
    here = {one['id'] for one in item_list}
    for one in item_list:
        if 'needList' in one:
            one['needList'] = [each for each in one['needList'] if each in here and each != one['id']]
    return {'itemList': item_list}


def _plugin_tree(project) -> List[dict]:
    from dmt.plugins.plugin_instance import instance_list
    from dmt.plugins.plugin_item import item_list as plugin_item_list
    out: List[dict] = []
    found = [one for one in instance_list(project, TOOL_ID) if one.plugin and one.plugin.item_list]
    if not found:
        return out
    out.append({'id': TYPE_PLUGIN, 'parentId': None, 'isFolder': True, 'name': 'Plugins', 'nodeKind': 'plugin-list', 'path': '/check-input/plugin', 'text': str(len(found))})
    for instance in found:
        folder = f'{TYPE_PLUGIN}:{instance.plugin_id}'
        thing_list = plugin_item_list(instance)
        kind_one = instance.plugin.item_list[0]
        out.append({'id': folder, 'parentId': TYPE_PLUGIN, 'isFolder': True, 'name': instance.name, 'nodeKind': f'plugin.{instance.plugin_id}', 'path': instance.app_path, 'text': str(len(thing_list)),
                    'make': {'type': TYPE_PLUGIN, 'kind': f'{instance.plugin_id}.{kind_one.what}', 'label': kind_one.label, 'labelNew': kind_one.label_new}, 'plugin': instance.plugin_id, 'instance': instance.id})
        for one in thing_list:
            kind = f'{instance.plugin_id}.{one["what"]}'
            out.append({'id': entry_id(TYPE_PLUGIN, kind, one['id']), 'parentId': folder, 'type': TYPE_PLUGIN, 'kind': kind, 'key': one['id'], 'name': one['name'], 'text': one.get('summary') or '',
                        'nodeKind': f'plugin.{kind}', 'path': one['path'], 'namedList': [], 'missingList': [], 'plugin': instance.plugin_id, 'instance': instance.id, 'what': one['what'],
                        'kindLabel': one['label'], 'needList': [entry_id(TYPE_RESOURCE, need.get('type') or 'database', need['id']) for need in one.get('needList') or []],
                        'timeUpdated': one.get('timeUpdated'), **({'problem': one['problem']} if one.get('problem') else {})})
    return out


def kind_label(entry_type: str, kind: str) -> str:
    """how a person names the kind of an entry (English: the app has its own words)"""
    if entry_type == TYPE_INPUT:
        return KIND_LABEL.get(kind, kind)
    if entry_type == TYPE_RESOURCE:
        from dmt.file.file_kind import FILE_KIND
        return (FILE_KIND.get(kind) or {}).get('label') or kind
    from dmt.plugins.plugin_core import plugin_find
    plugin, what = plugin_kind_split(kind)
    declared = plugin_find(plugin)
    return next((one.label for one in (declared.item_list if declared else []) if one.what == what), what)
