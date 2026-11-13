"""A resource given another name (doc/dmt_impl_project.md#renaming): one way for every kind, by its
path. A name is for people: the id of a resource and its path never change, so nothing naming it has
to follow, and the folder of an execution keeps the name it was made under."""
from __future__ import annotations

import os

from dmt.core.error import invalid, not_found
from dmt.core.project import Project
from dmt.util.fileio import yaml_read, yaml_write_atomic


def _meta_rename(file: str, name: str) -> None:
    meta = yaml_read(file, None)
    if not isinstance(meta, dict):
        raise not_found(f'nothing to rename at {file}')
    meta['name'] = name
    yaml_write_atomic(file, meta)


def resource_rename(project: Project, path: str, name: str) -> dict:
    """answers { path, name }"""
    name = str(name or '').strip()
    if not name:
        raise invalid('a name is not empty')
    part = [one for one in str(path or '').split('/') if one]
    kind = part[0] if part else ''
    if len(part) == 2 and kind in ('connection', 'database', 'pool'):
        from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
        store = {'connection': ConnectionStore, 'database': DatabaseStore, 'pool': PoolStore}[kind](project)
        store.update(part[1], {'name': name})
        if kind == 'database':
            from dmt.schema.database_object import DatabaseObject
            DatabaseObject(project, part[1]).rename(name)
    elif len(part) == 4 and kind == 'database' and part[2] == 'canvas':
        from dmt.schema.database_object import DatabaseObject
        DatabaseObject(project, part[1]).canvas_update(part[3], {'name': name})
    elif len(part) == 2 and kind == 'plan':
        from dmt.plan.store import plan_update
        plan_update(project, part[1], {'name': name})
    elif len(part) == 2 and kind == 'execution':
        from dmt.execution.execution import Execution
        _meta_rename(os.path.join(Execution(project, part[1]).dir, 'execution.yaml'), name)
    elif len(part) == 4 and kind == 'execution' and part[2] == 'verification':
        from dmt.execution.execution import Execution
        from dmt.verification.verification import Verification
        _meta_rename(os.path.join(Verification(Execution(project, part[1]), part[3]).dir, 'verification.yaml'), name)
    elif len(part) == 3 and kind == 'sql2fetchxml' and part[1] in ('query', 'group'):
        from dmt.sql2fetchxml.query_store import QueryStore
        store = QueryStore(project)
        if part[1] == 'query':
            store.query_update(part[2], {'name': name})
        else:
            store.group_update(part[2], {'name': name})
    elif kind == 'api':
        raise invalid('an API system is built in: it keeps its name')
    elif len(part) == 3 and kind == 'execution' and part[2] == 'plan':
        raise invalid('the plan of an execution is frozen: rename the plan it was made from, or the execution')
    else:
        raise invalid(f'nothing at {path} can be renamed')
    return {'path': '/' + '/'.join(part), 'name': name}
