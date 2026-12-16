"""The example data (doc/dmt_impl_example.md): resources made of example data, so the tools working on
databases (the migration, the migration check) can be seen working with no Dataverse at hand.

**There are several types of example** (EXAMPLE_TYPE_LIST), and **each is added as many times as
wanted**: every time makes an **instance** ({type}-{n}: small-1, medium-2), which is

    a data folder of the workspace object   example/{instance} in its partition example: every resource
                                            of the instance, whatever is made from them later too
    a folder of files of the workspace      example/{instance}/: its local databases, its documents,
                                            example.yaml (its type, when it was made, how, whether it
                                            was finished)
    run data                                run/example/{instance}/: the runs of its executions

**An instance is isolated** (dmt/core/isolation.py): its resources relate only to one another, never to
your data nor to another instance, so it is removed whole at any time, whatever was changed, made or
removed in it since: the folder its items lie in says, of each, that it is an example, of which type
and of which instance.

    example_type_list    the types, what each makes
    example_list         the instances the workspace holds: found by their data folders, by the folders of
                         their files and by their records, so an instance half made, or whose files are
                         gone, is listed and can be removed
    example_add          an instance of a type made (its builder beside this file: migration_small.py,
                         migration_medium.py; a file of a type is named by what the type is for, then the
                         type, so a type for something else later stands beside them the same way)
    example_remove       an instance taken away: its data folder, its files, its run data, the secrets of
                         its connections; refused while an execution of it runs
    example_reset        removed and made again as it was made, the same instance
    example_create       a new workspace holding an instance (the command line: dmt example create DIR)
"""
from __future__ import annotations

import importlib
import os
import shutil
from typing import Any, Dict, List, Optional

from dmt.core.error import conflict, invalid, not_found
from dmt.core.project import FOLDER_RUN, Project, project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt.core.workspace_object import EXAMPLE_INSTANCE_REGEX, PARTITION_EXAMPLE, example_folder, example_instance_parse, example_of_folder
from dmt.util.fileio import yaml_read, yaml_write_atomic
from dmt.util.ids import time_now

# the files of an instance in the workspace: example/{instance}/
EXAMPLE_FOLDER = PARTITION_EXAMPLE
EXAMPLE_FILE = 'example.yaml'
EXAMPLE_FORMAT = 'dmt.example/2'
# the kinds of the resources an instance counts, as a person sees them (items under a key are parts)
RESOURCE_KIND_LIST = ['connection', 'pool', 'database', 'canvas', 'mig-plan', 'mig-exec', 'diagram', 'diagram-source', 'check-plan', 'check-exec']
# the ports the mock Web API of an instance is served on: a pair per instance, the first pair free
WEBAPI_PORT_FIRST = 45201

# the types of example (doc/dmt_impl_example.md#the-types): letter: what the names of an instance start
# with (S1 Legacy, M2 plan); build: the function making an instance, given an ExampleBuild
EXAMPLE_TYPE_LIST = [
    {'id': 'small', 'label': 'Small', 'letter': 'S', 'module': 'dmt_example.migration_small',
     'what': 'Seven tables and about a hundred rows: users found by their sign-in name, an N:N relationship, records meant to fail or to meet '
             'what the target has. A migration plan in two versions, an execution of it, a migration check plan in four versions, its second run, diagrams.'},
    {'id': 'medium', 'label': 'Medium', 'letter': 'M', 'module': 'dmt_example.migration_medium',
     'what': 'Thirty-six tables and several thousand rows of a facility and lease business: hierarchies, a cycle between two tables, '
             'chains of lookups, four N:N relationships, tables renamed, option sets mapped, masters found by code, tables left behind. '
             'A migration plan in two versions, an execution of it, a migration check plan in four versions, its second run; a scope of the lease business with its groups.'},
]
EXAMPLE_TYPE_BY_ID = {one['id']: one for one in EXAMPLE_TYPE_LIST}


def example_type_list() -> List[dict]:
    return [{key: one[key] for key in ('id', 'label', 'letter', 'what')} for one in EXAMPLE_TYPE_LIST]


def example_type_get(type_id: str) -> dict:
    found = EXAMPLE_TYPE_BY_ID.get(type_id)
    if not found:
        raise invalid(f'no type of example {type_id}: {[one["id"] for one in EXAMPLE_TYPE_LIST]}')
    return found


def example_dir(project: Project, instance: str, *part: str) -> str:
    return project.path(EXAMPLE_FOLDER, instance, *part)


# ---------- making an instance

class ExampleBuild:
    """what a type makes an instance with: where its resources and its files go, how they are named.
    Every resource is made into the data folder of the instance (partition), or follows from what it is
    made from (a migration plan of its databases, a check plan of its migration plan), which lies there"""

    def __init__(self, project: Project, instance: str, type_id: str, is_webapi: bool = False):
        self.project = project
        self.instance = instance
        self.type = example_type_get(type_id)
        self.number = example_instance_parse(instance)['number']
        self.folder = example_folder(instance)
        self.short = f'{self.type["letter"]}{self.number}'
        self.label = f'{self.type["label"]} {self.number}'
        self.is_webapi = bool(is_webapi)
        self.step_list: List[str] = []
        self.out: Dict[str, Any] = {}
        self._port: Optional[Dict[str, int]] = None

    def name(self, base: str) -> str:
        """the name of a resource of the instance: its short label first (S1 Legacy), so two instances
        are told apart wherever a name is shown, and the resources of one stand together in a list"""
        return f'{self.short} {base}'

    def dir(self, *part: str) -> str:
        return example_dir(self.project, self.instance, *part)

    def rel(self, *part: str) -> str:
        """a path of the files of the instance as a resource names it: relative to the workspace"""
        return './' + '/'.join([EXAMPLE_FOLDER, self.instance, *part])

    def step(self, what: str, text: str) -> None:
        self.step_list.append(f'{what:<13} {text}')

    @property
    def port(self) -> Dict[str, int]:
        """the ports of the mock Web API of its two databases: the first pair no connection of the
        workspace names"""
        if self._port is None:
            used = ' '.join(str(one.get('url') or '') for one in ConnectionStore(self.project).list())
            port = WEBAPI_PORT_FIRST
            while f':{port}' in used or f':{port + 1}' in used:
                port += 2
            self._port = {'source': port, 'target': port + 1}
        return self._port

    def local_database(self, side: str, schema: dict, row_by_table: Dict[str, List[dict]]):
        from dmt.local.store import LocalDataverse
        store = LocalDataverse.create(self.dir('local-db', side), schema)
        for table, row_list in row_by_table.items():
            store.bulk_insert(table, row_list)
        return store

    def connection(self, side: str, name: str, **more) -> str:
        """a connection to the local database of a side: read directly, or through the mock Web API"""
        connections = ConnectionStore(self.project)
        if self.is_webapi:
            port = self.port[side]
            data = {'name': name, 'method': 'webapi', 'url': f'http://127.0.0.1:{port}', 'auth': {'kind': 'none'},
                    'description': f'dmt local serve {EXAMPLE_FOLDER}/{self.instance}/local-db/{side} --port {port}', **more}
        else:
            data = {'name': name, 'method': 'local', 'url': self.rel('local-db', side), **more}
        return connections.create({**data, 'partition': self.folder})['id']

    def database(self, name: str, description: str, connection_list: List[str]) -> str:
        return DatabaseStore(self.project).create({'name': name, 'description': description, 'api': 'webapi' if self.is_webapi else 'local',
                                                    'connectionList': connection_list, 'partition': self.folder})['id']


def _manifest_file(project: Project, instance: str) -> str:
    return example_dir(project, instance, EXAMPLE_FILE)


def _instance_next(project: Project, type_id: str) -> str:
    present = {one['instance'] for one in example_list(project)['instanceList']}
    number = 1
    while f'{type_id}-{number}' in present:
        number += 1
    return f'{type_id}-{number}'


def example_add(project: Project, type_id: str = 'small', is_webapi: bool = False, instance: Optional[str] = None) -> dict:
    """an instance of a type of example made: every resource in its data folder, its files in
    example/{instance}/. Answers { instance, folder, label, type, stepList, ... what the type made }.
    Made half and failing, it is taken away again"""
    example_type_get(type_id)
    instance = instance or _instance_next(project, type_id)
    parsed = example_instance_parse(instance)
    if not parsed or parsed['type'] != type_id:
        raise invalid(f'an instance of the type {type_id} is named {type_id}-{{n}}, not {instance}')
    if any(one['instance'] == instance for one in example_list(project)['instanceList']):
        raise conflict(f'the workspace holds the example {instance} already')
    build = ExampleBuild(project, instance, type_id, is_webapi)
    os.makedirs(build.dir(), exist_ok=True)
    yaml_write_atomic(_manifest_file(project, instance), {'format': EXAMPLE_FORMAT, 'type': type_id, 'instance': instance, 'label': build.label,
                                                          'timeMade': time_now(), 'isWebApi': build.is_webapi, 'isComplete': False})
    try:
        importlib.import_module(build.type['module']).build(build)
        if project.data.get('role') == 'check-input':
            # in the input workspace, what Migration check input writes too: a versioned check plan of the
            # instance's tables (example-data/python/dmt_example/check_input.py)
            from dmt_example.check_input import input_example_build
            input_example_build(build)
    except Exception:
        try:
            example_remove(project, instance)
        except Exception:
            pass
        raise
    file = _manifest_file(project, instance)
    yaml_write_atomic(file, {**(yaml_read(file, {}) or {}), 'isComplete': True, 'timeComplete': time_now()})
    return {'instance': instance, 'folder': build.folder, 'label': build.label, 'type': type_id, 'project': project.describe(), **build.out, 'stepList': build.step_list}


# ---------- the instances

def _running_list(project: Project, folder: Optional[str] = None) -> List[str]:
    """the executions of an example (of one instance, given its folder) a run goes on: what it writes
    would be lost"""
    from dmt.check.check_exec import exec_list as check_exec_list
    from dmt.mig.mig_exec import exec_list as mig_exec_list
    out = []
    for one in [*mig_exec_list(project), *check_exec_list(project)]:
        if one.get('isExample') and one.get('state') == 'ongoing' and (folder is None or one.get('partition') == folder):
            out.append(one.get('name') or one.get('id'))
    return out


def example_list(project: Project) -> dict:
    """{ typeList, instanceList: [{ instance, folder, type, typeLabel, typeWhat, number, label, short,
    timeMade, isWebApi, isComplete, isTypeKnown, resourceCount, countByKind, itemDir, fileDir }] }: every
    instance found by its data folder, its records or the folder of its files"""
    workspace = project.workspace
    found: Dict[str, Dict[str, int]] = {}
    for folder in workspace.example_folder_list():
        found.setdefault(example_of_folder(folder)['instance'], {})
    for record in workspace.records():
        info = example_of_folder(record.get('partition'))
        if info:
            count = found.setdefault(info['instance'], {})
            if record.get('kind') in RESOURCE_KIND_LIST:
                count[record['kind']] = count.get(record['kind'], 0) + 1
    files_root = project.path(EXAMPLE_FOLDER)
    if os.path.isdir(files_root):
        for name in os.listdir(files_root):
            if EXAMPLE_INSTANCE_REGEX.match(name) and os.path.isdir(os.path.join(files_root, name)):
                found.setdefault(name, {})
    out = []
    for instance in sorted(found, key=lambda one: (example_instance_parse(one)['type'], example_instance_parse(one)['number'])):
        parsed = example_instance_parse(instance)
        kind = EXAMPLE_TYPE_BY_ID.get(parsed['type'])
        made = yaml_read(_manifest_file(project, instance), {}) or {}
        label = f'{kind["label"]} {parsed["number"]}' if kind else instance
        out.append({'instance': instance, 'folder': example_folder(instance), 'type': parsed['type'], 'number': parsed['number'],
                    'typeLabel': kind['label'] if kind else parsed['type'], 'typeWhat': kind['what'] if kind else '', 'isTypeKnown': bool(kind),
                    'label': label, 'short': f'{kind["letter"] if kind else parsed["type"][:1].upper()}{parsed["number"]}',
                    'timeMade': made.get('timeMade'), 'isWebApi': bool(made.get('isWebApi')), 'isComplete': bool(made.get('isComplete')),
                    'resourceCount': sum(found[instance].values()), 'countByKind': found[instance],
                    'itemDir': workspace.folder_dir(example_folder(instance)), 'fileDir': example_dir(project, instance)})
    return {'typeList': example_type_list(), 'instanceList': out}


def example_get(project: Project, instance: str) -> dict:
    found = next((one for one in example_list(project)['instanceList'] if one['instance'] == instance), None)
    if not found:
        raise not_found(f'the workspace holds no example {instance}')
    return found


def example_remove(project: Project, instance: str) -> dict:
    """an instance taken away whole: its data folder (whatever was changed, made or removed in it), the
    folder of its files, its run data, the secrets of its connections, what the entry of the object says
    of its databases. Refused while an execution of it runs. Nothing outside it names it (isolation), so
    nothing else changes"""
    if not example_instance_parse(instance):
        raise invalid(f'an example instance is named {{type}}-{{n}} (small-1), not {instance}')
    example_get(project, instance)
    folder = example_folder(instance)
    running = _running_list(project, folder)
    if running:
        raise conflict(f'an execution of the example {instance} runs ({", ".join(running)}): pause it first')
    workspace = project.workspace
    record_list = [one for one in workspace.records() if one.get('partition') == folder]
    connection_list = [one['key'] for one in record_list if one.get('kind') == 'connection']
    database_list = {one['key'] for one in record_list if one.get('kind') == 'database'}
    removed = workspace.folder_clear(folder) if workspace.obj else 0
    connections = ConnectionStore(project)
    for rid in connection_list:
        file = connections.secret_file(rid)
        if os.path.isfile(file):
            os.remove(file)
    by_id = dict(workspace.metadata.get('databaseById') or {})
    kept = {key: value for key, value in by_id.items() if key not in database_list}
    if kept != by_id:
        workspace.metadata_set({'databaseById': kept})
    from dmt.driver.local import local_store_forget
    for side in ('source', 'target'):
        local_store_forget(example_dir(project, instance, 'local-db', side))
    for path in (project.path(FOLDER_RUN, EXAMPLE_FOLDER, instance), example_dir(project, instance)):
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
    for path in (project.path(FOLDER_RUN, EXAMPLE_FOLDER), project.path(EXAMPLE_FOLDER)):
        if os.path.isdir(path) and not os.listdir(path):
            os.rmdir(path)
    return {'instance': instance, 'removedCount': removed}


def example_reset(project: Project, instance: str) -> dict:
    """an instance removed and made again as it was made (its type, its API system): what was changed
    or made in it is gone"""
    before = example_get(project, instance)
    if not before['isTypeKnown']:
        raise invalid(f'the type {before["type"]} of the example {instance} is not one this version makes: remove it')
    example_remove(project, instance)
    return example_add(project, before['type'], is_webapi=before['isWebApi'], instance=instance)


def example_create(folder: str, type_id: str = 'small', is_webapi: bool = False) -> dict:
    """a new workspace in a folder, holding an instance of an example (the command line: dmt example create DIR)"""
    example_type_get(type_id)
    project = project_init(folder, 'Example', 'A workspace holding example data: local databases of example rows, a migration plan, an execution, a migration check plan')
    step = [f'workspace     {project.root}']
    try:
        from dmt.docpage.bridge import doc_page_init
        doc_page_init(project, 'db-migration example')
        step.append(f'doc page      {project.doc_dir} (react-doc init page)')
    except Exception as error:  # no react-doc here: the doc page is a folder the objects lie in
        step.append(f'doc page      {project.doc_dir} (no react-doc: {getattr(error, "message", error)})')
    out = example_add(project, type_id, is_webapi=is_webapi)
    out['stepList'] = step + out['stepList']
    return out
