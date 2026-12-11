"""Example data is isolated (doc/dmt_core.md#example-data-is-isolated): the resources of an example
instance relate only to one another, so the instance can be taken away whole at any time, whatever was
changed, made or removed in it since, and nothing outside it is left naming what is gone.

A resource relates to another by naming it in its data: its key, its path, or a file of the workspace.
**Every write of the workspace object passes here** (WorkspaceObject.put): what the data of the item
names is found by its kind (REFERENCE_BY_KIND), each name resolved to the data folder it lies in, and a
relation crossing the boundary of an example instance is refused:

    real               -> real                 allowed
    example/{instance} -> the same instance    allowed
    real               -> an example           refused   (a schema of your data on an example database)
    an example         -> real                 refused   (an example database reached by your connection)
    an example         -> another instance     refused   (of another type, or another instance of the same)
    external/{id}      -> real, another file   allowed   (a file opened as External is your data while it
    real               -> external/{id}        allowed    is open: what names it meets it gone, by name,
                                                          once it is closed: an abnormality, never an error)
    external/{id}      <-> an example          refused

What lies in no data folder is no side of a relation: a built-in resource (an API system, /api/{id}), a
name that is no item (missing, removed: a problem of whoever reads it, never a relation), a file outside
the workspace. A file of the workspace lies in a data folder too: the files of an example instance
(example/{instance}/: its local databases, its documents) in the instance's, any other file in real.

**A new kind of item declares here what it names** (REFERENCE_BY_KIND, [] when it names nothing outside
itself); tests/test_isolation.py fails for a kind written without a declaration.

The data folder of a new resource follows from what it is made from or with (folder_for): the folder of
everything it names, all in one folder; nothing named, real. So a plan derived from an example schema is
of its instance, a pool of an example database too, and a resource made from scratch is your data.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from dmt.core.error import invalid
from dmt.core.workspace_object import FOLDER_REAL, PARTITION_EXAMPLE, example_folder, example_instance_parse, example_of_folder, folder_is_example, folder_is_external

# a name in the data of an item: ('key', item key) | ('path', path of a resource) | ('file', a path of the workspace)
Ref = Tuple[str, str]


def _key(*value: Any) -> List[Ref]:
    out = []
    for one in value:
        for each in (one if isinstance(one, (list, tuple)) else [one]):
            if isinstance(each, str) and each:
                out.append(('key', each))
    return out


def _of(data: Any, *path: str) -> Any:
    for part in path:
        data = data.get(part) if isinstance(data, dict) else None
    return data


def _binding(binding: Any) -> List[Ref]:
    """the accounts bound to the sides of an execution: { side: { pool } | { connection } }"""
    out: List[Ref] = []
    for one in (binding or {}).values() if isinstance(binding, dict) else []:
        out.extend(_key(_of(one, 'pool'), _of(one, 'connection'), _of(one, 'connectionList') or []))
    return out


def _connection(data: dict) -> List[Ref]:
    # a local database is a folder of the workspace: an example's lies in the files of its instance
    url = str(data.get('url') or '')
    return [('file', url)] if data.get('method') == 'local' and url else []


def _plan(data: dict) -> List[Ref]:
    """a plan (of a check, of a migration) names what its parameters are bound to; what its own tables
    say they were copied from is said, never followed: no relation"""
    out: List[Ref] = []
    for param in data.get('paramList') or []:
        out.extend(_key(param.get('database'), param.get('connection'), param.get('pool'), param.get('plan') if param.get('type') == 'mig-plan' else None))
        # the scopes its tables and option sets of concern come from: of the plan itself, or of the database
        out.extend(_key(_of(param, 'tableScope', 'holder'), _of(param, 'choiceScope', 'holder')))
    return out


def _none(_data: Any) -> List[Ref]:
    return []


# what the data of an item of each kind names (doc/dmt_core.md#example-data-is-isolated). An item held
# under another (a canvas under its database, an action or a table map under its plan) is
# written into its holder's folder and names nothing outside it beyond what is declared
REFERENCE_BY_KIND: Dict[str, Callable[[Any], List[Ref]]] = {
    'connection': _connection,
    'pool': lambda data: _key(data.get('database'), data.get('connectionList') or []),
    'database': lambda data: _key(data.get('connection'), data.get('connectionList') or []),
    'table-list': _none,
    'choice-list': _none,
    'canvas': _none,
    # a plan is one document (its tables, its table maps or actions, its mappings in it); its draft names
    # what it names
    'mig-plan': _plan,
    'mig-plan-draft': lambda data: _plan(data.get('document') or {}),
    # an execution says where its plan came from and follows none of it; it names what its runs are
    # bound to (pools, connections), and what it froze names the databases a run reaches
    'mig-exec': lambda data: _binding(data.get('binding')),
    'mig-plan-frozen': lambda data: _key(_of(data, 'compiled', 'source', 'database'), _of(data, 'compiled', 'target', 'database')),
    'mig-report': _none,
    'mig-report-plan': _none,
    'mig-report-exec': _none,
    'diagram': lambda data: [('path', one) for one in data.get('attachList') or [] if isinstance(one, str)] + _key(_of(data, 'import', 'source')),
    'diagram-source': lambda data: [('file', str(data.get('path') or ''))] if data.get('path') else [],
    # a plan is one document (its actions, mappings and local definitions in it); its draft names what
    # it names. What a local definition says it was copied from is said, never followed: no relation
    'check-plan': _plan,
    'check-plan-draft': lambda data: _plan(data.get('document') or {}),
    # an execution says where its plan came from, and follows none of it; what it froze names what a
    # run reaches (the databases, connections, pools of its parameters)
    'check-exec': _none,
    'check-plan-frozen': lambda data: _plan({'paramList': [{key: one.get(key) for key in ('database', 'connection', 'pool') if one.get(key)} for one in data.get('paramList') or []
                                                                 if isinstance(one, dict) and one.get('type') == 'database']}),
    'check-report': _none,
    # what a report file holds with its report: the plan as the execution froze it, the execution as it
    # was. A report says where it came from and on what it ran, and names nothing (doc/chk_impl.md#a-report-as-a-file)
    'check-report-plan': _none,
    'check-report-exec': _none,
    # a scope is held by a database or a plan and lies in its folder; imported, it says where from
    'scope': lambda data: _key(_of(data, 'from', 'holder')),
    # a migration order of tables is of its database: it says the reading and the scope it was computed from
    'table-order': lambda data: _key(_of(data, 'from', 'item'), _of(data, 'scope', 'holder')),
    # a versioned plan of Migration check input (dmt/check_input/input_version.py): what it names are the
    # resources of the input tool, files of their own and no item, by id with the name they had
    'input-versioned-plan': _none,
}


def references_of(kind: str, data: Any) -> List[Ref]:
    if kind not in REFERENCE_BY_KIND:
        raise invalid(f'the kind {kind} declares nothing of what it names (REFERENCE_BY_KIND of dmt/core/isolation.py): '
                      'every kind of the workspace object says it, so example data stays isolated')
    return REFERENCE_BY_KIND[kind](data if isinstance(data, dict) else {}) if data is not None else []


def file_folder_of(project, path: str) -> Optional[str]:
    """the data folder a file of the workspace lies in: the files of an example instance
    (example/{instance}/…) are of its folder, any other file of the workspace is of real; a path out of
    the workspace (or no path) lies in none"""
    if not path or '://' in path:
        return None
    root = os.path.realpath(project.root)
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(project.root, path))
    if full != root and not full.startswith(root + os.sep):
        return None
    part = os.path.relpath(full, root).split(os.sep)
    if part[0] == PARTITION_EXAMPLE:
        return example_folder(part[1]) if len(part) > 1 and example_instance_parse(part[1]) else PARTITION_EXAMPLE
    return FOLDER_REAL


def folder_of_ref(project, ref: Ref) -> Optional[str]:
    """the data folder of what a name names; None when it lies in none (built in, missing, outside)"""
    kind, value = ref
    workspace = project.workspace
    if kind == 'file':
        return file_folder_of(project, value)
    if kind == 'path':
        if value.startswith('/api/') or value == '/api':
            return None
        record = workspace.record_of_path(value)
    else:
        record = workspace.record(value)
    return (record.get('partition') or FOLDER_REAL) if record else None


def folder_label(folder: str) -> str:
    found = example_of_folder(folder)
    if found:
        return f'the example {found["instance"]}'
    if folder_is_external(folder):
        return 'a file opened as External'
    return 'the example data' if folder_is_example(folder) else 'your data'


def crossing(folder: str, other: str) -> bool:
    """whether a relation between two data folders crosses the boundary of an example"""
    return folder != other and (folder_is_example(folder) or folder_is_example(other))


def _name_of(project, ref: Ref) -> str:
    """what a name names, as a person reads it: the name of the resource and its kind"""
    if ref[0] == 'file':
        return f'the files at {ref[1]}'
    workspace = project.workspace
    record = workspace.record_of_path(ref[1]) if ref[0] == 'path' else workspace.record(ref[1])
    return f'{record.get("name") or ref[1]} ({record.get("kind")})' if record else ref[1]


def isolation_check(project, kind: str, key: str, data: Any, folder: str) -> None:
    """refused (invalid) when the item, written into its folder, would name something of another data
    folder while either is an example"""
    for ref in references_of(kind, data):
        other = folder_of_ref(project, ref)
        if other is None or not crossing(folder, other):
            continue
        name = (data.get('name') if isinstance(data, dict) else None) or (project.workspace.record(key) or {}).get('name') or key
        raise invalid(f'example data is isolated: {name} ({kind}) lies in {folder_label(folder)} and cannot name {_name_of(project, ref)}, '
                      f'which lies in {folder_label(other)}. The resources of an example relate only to one another '
                      '(doc/dmt_core.md#example-data-is-isolated)')


def folder_for(project, ref_list: Iterable[Ref], what: str = 'it') -> str:
    """the data folder of a new resource made from or with what it names: their folder when they all
    lie in one, real when it names nothing; refused when they lie in several and one is an example"""
    # what is made from a file opened as External lies in your data: the folder of a file holds the file alone
    found = {FOLDER_REAL if folder_is_external(folder) else folder for folder in (folder_of_ref(project, ref) for ref in ref_list) if folder is not None}
    if not found:
        return FOLDER_REAL
    if len(found) == 1:
        return next(iter(found))
    if any(folder_is_example(one) for one in found):
        raise invalid(f'example data is isolated: {what} would join {", ".join(sorted(folder_label(one) for one in found))}. '
                      'The resources of an example relate only to one another (doc/dmt_core.md#example-data-is-isolated)')
    return FOLDER_REAL


def folder_for_keys(project, *key: Any, what: str = 'it') -> str:
    return folder_for(project, _key(*key), what)
