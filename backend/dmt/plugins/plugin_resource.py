"""What a plugin asks of its host (doc/dmt_core_plugin.md#what-a-plugin-asks-of-its-host): resources that
are not its own, by type. **A plugin never holds one of them**: it keeps a reference, the id with the
name the thing had, and asks for it again each time it works:

    reference   { type: database, id, name }

    resource_list(project, type)       what the host has of a type, to choose among
    resource_ref(project, type, id)    a reference written: the id, the name it has now
    resource_resolve(project, ref)     the reference held against what is there: { ...ref, isFound, name, why? }

What a reference finds no more is an abnormality, never an error (doc/dmt_core_principle.md#the-model,
*Depend by name*): the plugin shows what it keeps, says the reference finds nothing, and what needs it
(a run) is refused with why until another is chosen. Nothing of the instance is lost.

A host is a workspace here, so the databases are those of the workspace the call is made on. Nothing of
a plugin imports the stores of the workspace: it asks through this module, which is all a host of
another kind would have to answer.

    database_driver(project, ref)      the database reached, as a driver (dmt/driver/base.py)
    database_table(project, ref, logical)   a table of it as it was read: its columns, its names
"""
from __future__ import annotations

from typing import Dict, List, Optional

from dmt.core.error import DmtError, invalid

TYPE_DATABASE = 'database'


def _database_list(project) -> List[dict]:
    from dmt.core.resource import DatabaseStore
    return DatabaseStore(project).list()


def _database_find(project, database_id: str) -> Optional[dict]:
    return next((one for one in _database_list(project) if one['id'] == database_id), None)


def _database_summary(one: dict) -> dict:
    return {'type': TYPE_DATABASE, 'id': one['id'], 'name': one.get('name') or one['id'], 'isReachable': bool(one.get('connection')),
            **({'isExample': True, 'exampleInstance': (one.get('example') or {}).get('instance') or ''} if one.get('isExample') else {})}


LIST_BY_TYPE = {TYPE_DATABASE: lambda project: [_database_summary(one) for one in _database_list(project)]}
FIND_BY_TYPE = {TYPE_DATABASE: lambda project, rid: (lambda found: _database_summary(found) if found else None)(_database_find(project, rid))}


def type_check(resource_type: str) -> str:
    if resource_type not in LIST_BY_TYPE:
        raise invalid(f'a host answers no {resource_type!r}: it answers {", ".join(LIST_BY_TYPE)}')
    return resource_type


def resource_list(project, resource_type: str) -> List[dict]:
    return LIST_BY_TYPE[type_check(resource_type)](project)


def resource_ref(project, resource_type: str, resource_id: str) -> dict:
    """a reference as it is written: the id, and the name the thing has now"""
    found = FIND_BY_TYPE[type_check(resource_type)](project, str(resource_id or ''))
    if not found:
        raise invalid(f'no {resource_type} {resource_id} here')
    return {'type': resource_type, 'id': found['id'], 'name': found['name']}


def ref_check(ref, what: str = 'a reference') -> Optional[dict]:
    """a reference in its form, or None for none; refused when it is neither"""
    if ref in (None, '', {}):
        return None
    if not isinstance(ref, dict) or not isinstance(ref.get('id'), str) or not ref['id']:
        raise invalid(f'{what} is {{ type, id, name }}')
    return {'type': type_check(str(ref.get('type') or TYPE_DATABASE)), 'id': ref['id'], 'name': str(ref.get('name') or '')}


def resource_resolve(project, ref: Optional[dict]) -> Optional[dict]:
    """a reference held against what the host has now: found (with its name now), or not found, said"""
    if not ref:
        return None
    found = FIND_BY_TYPE[type_check(ref.get('type') or TYPE_DATABASE)](project, ref['id'])
    if not found:
        return {**ref, 'isFound': False, 'why': f'{ref.get("name") or ref["id"]} is not here any more: choose another'}
    return {**ref, **found, 'isFound': True}


# ---------- a database

def database_driver(project, ref: Optional[dict]):
    """the database a reference names, reached: refused with why when it finds nothing or is not reached"""
    from dmt.driver.registry import driver_of_database
    solved = resource_resolve(project, ref)
    if not solved:
        raise invalid('no database is chosen yet')
    if not solved['isFound']:
        raise invalid(solved['why'])
    return driver_of_database(project, solved['id'])


def database_table_by(project, ref: Optional[dict]) -> Dict[str, dict]:
    """the tables of a database as the tool read them: { logical: table }. What was read with their
    columns (the active reading) first, the names of the others (logical, name, entitySet, primaryId)
    after. Nothing is read from the database here: an empty answer when nothing was"""
    from dmt.schema.database_object import KIND_TABLE_LIST, DatabaseObject
    solved = resource_resolve(project, ref)
    if not solved or not solved['isFound']:
        return {}
    try:
        known = DatabaseObject(project, solved['id'])
        out = {one['logical']: dict(one) for one in (known.name_list_get(KIND_TABLE_LIST) or {}).get('itemList') or []}
        reading = known.reading_active().get('schema') or {}
    except DmtError:
        return {}
    for table in reading.get('tableList') or []:
        out[table['logical']] = {**out.get(table['logical'], {}), **table}
    return out


def database_table(project, ref: Optional[dict], logical: str) -> Optional[dict]:
    return database_table_by(project, ref).get(str(logical or '').lower())


def database_choice_by(project, ref: Optional[dict]) -> Dict[str, dict]:
    """the option sets of a database as the tool read them: { name: { name, displayName, optionList } }"""
    from dmt.schema.database_object import DatabaseObject
    solved = resource_resolve(project, ref)
    if not solved or not solved['isFound']:
        return {}
    try:
        reading = DatabaseObject(project, solved['id']).reading_active().get('schema') or {}
    except DmtError:
        return {}
    return {one['name']: one for one in reading.get('choiceList') or []}
