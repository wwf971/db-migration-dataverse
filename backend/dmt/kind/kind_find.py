"""References, and what is found by type (doc/dmt_core_resource.md#references, #slots-and-what-is-found-by-type).

    ref_state(project, ref)           a reference held against what is there: { state: found | changed | gone |
                                      unreached, why? }. Never an error: said in words
    item_find(project, type)          every item of the workspace that is of the type asked for, or serves for it,
                                      whoever holds it: [{ ref, time, origin, serves }], the newest first
    input_resolve(project, ref, type) an item handed over where a type is asked for: { ref, data, record }: its
                                      data read, brought to the version asked, the part asked for taken out
    origin_state(project, resource, record)   whether what an item says it came from is still there
    copy_type_of(project, kind, ref)  the type an item is copied into a kind as: the narrowest it loads that holds
"""
from __future__ import annotations

from typing import Any, List, Optional

from dmt.core.error import DmtError, invalid, not_found
from dmt.kind.kind_declare import kind_set
from dmt.kind.kind_resource import item_ref_of, resource_class_of, resource_open

STATE_FOUND, STATE_CHANGED, STATE_GONE, STATE_UNREACHED = 'found', 'changed', 'gone', 'unreached'


def _resource_name(ref: dict) -> str:
    resource = ref.get('resource') if isinstance(ref.get('resource'), dict) else ref
    return str(resource.get('name') or resource.get('id') or 'what it names')


def ref_state(project, ref: Any) -> dict:
    if not isinstance(ref, dict):
        return {'state': STATE_GONE, 'why': 'it names nothing'}
    resource_ref = ref.get('resource') if 'item' in ref else ref
    kind = kind_set().find((resource_ref or {}).get('kind'))
    if not kind:
        return {'state': STATE_UNREACHED, 'why': f'this program has no kind {(resource_ref or {}).get("kind")}'}
    try:
        if not resource_class_of(kind):
            return {'state': STATE_UNREACHED, 'why': f'{kind["label"]} has no code in this program'}
        resource = resource_open(project, resource_ref)
    except DmtError as error:
        return {'state': STATE_GONE, 'why': f'{_resource_name(ref)} is not here any more' if error.code == not_found('').code else error.message}
    except Exception as error:  # noqa: BLE001
        return {'state': STATE_UNREACHED, 'why': f'{kind["label"]} does not answer: {type(error).__name__}: {error}'}
    if 'item' not in ref:
        return {'state': STATE_FOUND, 'name': resource.name}
    try:
        record = resource.item_find(str(ref.get('item') or ''))
    except DmtError as error:
        return {'state': STATE_GONE, 'why': error.message}
    if not record:
        return {'state': STATE_GONE, 'why': f'{ref.get("name") or "the item"} is not in {resource.name} any more'}
    if ref.get('version'):
        # a version named: there or not, and never written again
        if not resource.item_version_has(record['id'], str(ref['version'])):
            return {'state': STATE_GONE, 'name': record.get('name') or '', 'why': f'the version of {record.get("name") or "the item"} it names is not kept any more'}
        return {'state': STATE_FOUND, 'name': record.get('name') or ''}
    if ref.get('hash') and record.get('hash') and ref['hash'] != record['hash']:
        return {'state': STATE_CHANGED, 'name': record.get('name') or '', 'why': f'{record.get("name") or "the item"} was written again since'}
    return {'state': STATE_FOUND, 'name': record.get('name') or ''}


def origin_state(project, resource, record: dict) -> dict:
    """whether what an item says it came from is still there: { isOriginThere, why? }. An execution is asked of its
    own resource; a copy of what it names; a file, a person and what was there before are only said"""
    origin = record.get('origin') or {}
    if origin.get('by') == 'execution':
        found = resource.execution_find(str(origin.get('execution')))
        return {'isOriginThere': bool(found), **({} if found else {'why': 'the execution that made it was removed'})}
    if origin.get('by') == 'copy':
        state = ref_state(project, origin.get('from'))
        return {'isOriginThere': state['state'] in (STATE_FOUND, STATE_CHANGED), **({'why': state['why']} if state.get('why') else {})}
    return {'isOriginThere': True}


def item_find(project, type_ref: str) -> List[dict]:
    kinds = kind_set()
    types = kinds.types
    if not types.get(type_ref):
        raise invalid(f'{type_ref} is not declared here')
    out: List[dict] = []
    for kind in kinds.list():
        serving = {}
        for hold in kind['holdList']:
            answer = types.given_where_asked(hold['type'], type_ref)
            if answer['how'] != 'no':
                serving[hold['type']] = answer
        if not serving:
            continue
        try:
            cls = resource_class_of(kind)
            resource_ref_list = cls.resource_list(project, kind) if cls else []
        except DmtError:
            continue
        for resource_ref in resource_ref_list:
            try:
                resource = resource_open(project, resource_ref)
                for held, answer in serving.items():
                    for record in resource.item_list(held):
                        if answer['how'] == 'narrowed' and not types.is_of(resource.item_read(record['id']), type_ref):
                            continue
                        version_list = resource.item_version_list(record['id'])
                        out.append({'ref': item_ref_of(resource.ref, record), 'time': record.get('time') or '', 'origin': record.get('origin') or {'by': 'before'},
                                    'serves': {key: value for key, value in answer.items() if key in ('how', 'partList', 'isMany', 'isAsItIs')},
                                    **({'summary': record['summary']} if record.get('summary') else {}),
                                    # an item kept in versions: those a reference may name beside its head
                                    **({'versionList': version_list} if len(version_list) > 1 else {})})
            except DmtError:
                # a resource that does not answer hides nothing else
                continue
    return sorted(out, key=lambda one: one['time'], reverse=True)


def ref_record(project, ref: Any, asked: str):
    """the resource holding what a reference names, and its record: (resource, record); refused in words when it names
    nothing, or what it names is not there any more. asked: what it is given for, as the refusal says it"""
    if not isinstance(ref, dict) or not isinstance(ref.get('resource'), dict) or not ref.get('item'):
        raise invalid(f'what is given for {asked} names an item: {{ resource: {{ kind, id }}, item }}')
    try:
        resource = resource_open(project, ref['resource'])
    except DmtError as error:
        raise not_found(f'{_resource_name(ref)} is not here any more') if error.code == not_found('').code else error
    record = resource.item_find(str(ref['item']))
    if not record:
        raise not_found(f'{ref.get("name") or ref["item"]} is not in {resource.name} any more: choose another')
    return resource, record


def input_resolve(project, ref: Any, type_ref: str) -> dict:
    types = kind_set().types
    resource, record = ref_record(project, ref, type_ref)
    answer = types.given_where_asked(record['type'], type_ref)
    if answer['how'] == 'no':
        label = lambda ref: ((types.get(ref) or {}).get('label') or ref).lower()  # noqa: E731
        raise invalid(f'{record.get("name") or "it"} is no {label(type_ref)} ({type_ref}): it is a {label(record["type"])} ({record["type"]})')
    version = str(ref.get('version') or '')
    data = resource.item_read(record['id'], version) if version else resource.item_read(record['id'])
    part = str(ref.get('part') or '')
    if answer['how'] == 'part':
        from type_system import place_value_list
        if not part:
            found = types.part_list(data, type_ref, record['type'])
            if len(found) != 1:
                raise invalid(f'{record.get("name") or "it"} holds {len(found)} {type_ref}: say which (part)')
            part, data = found[0]['at'], found[0]['value']
        else:
            found = place_value_list(data, part)
            if len(found) != 1:
                raise not_found(f'{record.get("name") or "it"} holds nothing at {part}')
            data = found[0]['value']
    elif (answer['how'] == 'upgrade' or answer.get('through') == 'upgrade') and not answer.get('isAsItIs'):
        base = types.base_of(type_ref)
        data, problem_list = types.upgrade(data, base['ref'])
        if problem_list:
            raise invalid(f'{record.get("name") or "it"} is not read as {base["ref"]}: {problem_list[0]["message"]}')
    # a narrowed type asked for: what is handed over meets its conditions, whatever way it was reached
    if not _where_holds_all(types, data, type_ref):
        declared = types.get(type_ref)
        raise invalid(f'{record.get("name") or "it"}{" at " + part if part else ""} is no {declared["label"].lower()}')
    return {'ref': item_ref_of(resource.ref, record, part, version), 'data': data, 'record': record}


def _where_holds_all(types, data: Any, type_ref: str) -> bool:
    """the conditions of a narrowed type held on data that says an older version of the type it narrows"""
    from type_system.type_set import _where_holds
    return all(_where_holds(data, test) for test in types._where_list_of(type_ref))


def copy_type_of(project, kind: dict, ref: Any) -> str:
    """the type an item another resource holds is copied into a kind as (item/copy): one the kind loads that it is
    given where asked (a part of it when the reference names one), the narrowest that holds; refused in words when
    there is none"""
    types = kind_set().types
    _, record = ref_record(project, ref, 'a copy')
    loadable = [hold['type'] for hold in kind['holdList'] if hold['isLoadable']]
    refused_how = ('no',) if ref.get('part') else ('no', 'part')
    candidate = [one for one in loadable if types.given_where_asked(record['type'], one)['how'] not in refused_how]
    if not candidate:
        label = ((types.get(record['type']) or {}).get('label') or record['type']).lower()
        raise invalid(f'{record.get("name") or "it"} is a {label} ({record["type"]}): {kind["label"]} keeps copies of {", ".join(loadable) or "nothing"}')

    def holds(one: str) -> bool:
        try:
            return not types.check(input_resolve(project, ref, one)['data'], one)
        except DmtError:
            return False
    # the narrowest that holds: a type narrowed from another says more of the item
    return next((one for one in candidate if (types.get(one) or {}).get('narrows') and holds(one)), candidate[0])
