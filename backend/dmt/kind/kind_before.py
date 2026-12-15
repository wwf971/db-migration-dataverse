"""What a file written before a kind was made carries of it (doc/dmt_core_resource.md#what-was-there-before): a file
is the way a thing lasts while the tool changes, so a part of a file that a kind of today keeps is loaded as an item
of that kind, saying the file. A kind says which parts are its (beforeList: { of, part, type }); its code brings the
data to what the type says now (Resource.item_of_before).

    before_of(kind of the file, part)          the kind and the type a part goes to: { kind, type }, or None
    before_load(project, found, item, said)    the part loaded as an item of that kind; a part that does not read is
                                               said (a problem: { part, message }), never an error of the import
"""
from __future__ import annotations

from typing import Any, Optional

from dmt.core.error import DmtError
from dmt.kind.kind_declare import kind_set
from dmt.kind.kind_resource import resource_open
from dmt.util.ids import time_now


def _part_match(pattern: str, part: str) -> bool:
    return part.startswith(pattern[:-1]) if pattern.endswith('*') else part == pattern


def before_of(file_kind: str, part: str) -> Optional[dict]:
    for kind in kind_set().list():
        for each in kind.get('beforeList') or []:
            if each['of'] == file_kind and _part_match(each['part'], part):
                return {'kind': kind['id'], 'label': kind['label'], 'type': each['type']}
    return None


def before_load(project, found: dict, item: dict, said: dict) -> dict:
    """item: { part, name, data } of the file; said: { file: { name, kind }, of: { kind, id, name } } (the file, and
    the resource it was placed as). Answers { item } or { problem }"""
    name = str(item.get('name') or (item.get('data') or {}).get('name') or '') if isinstance(item.get('data'), dict) else str(item.get('name') or '')
    try:
        resource = resource_open(project, {'kind': found['kind'], 'id': found['kind']})
        data: Any = resource.item_of_before(found['type'], item.get('data'), said)
        record = resource.item_load(found['type'], data, name, {'name': str((said.get('file') or {}).get('name') or 'a file'), 'time': time_now(), 'part': str(item.get('part') or ''),
                                                                  **({'of': said['of']} if said.get('of') else {})})
        return {'item': record}
    except DmtError as error:
        return {'problem': {'part': item.get('part'), 'message': f'{name or item.get("part")} is not loaded into {found["label"]}: {error.message}'}}
    except Exception as error:  # noqa: BLE001
        return {'problem': {'part': item.get('part'), 'message': f'{name or item.get("part")} is not loaded into {found["label"]}: {type(error).__name__}: {error}'}}
