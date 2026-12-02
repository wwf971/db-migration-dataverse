"""Databases and connections: the resources of a project (doc/dmt_impl_connection.md).

A database is what is migrated from or to; a connection is how it is reached and as whom (method,
url, authentication). They are separate resources: a database is reached by one or several
connections, so a rehearsal and the production run are the same database reached otherwise, and one
connection's credentials can change without touching a plan. A database names the API system the
tool speaks to it (dmt/driver/api_system.py) when it is made, and keeps it: its connections are of
that method.

A secret never lies in the file of a connection: it lies in secret/{connectionId}.yaml (out of git,
mode 600), or the connection names where to read it, `env:NAME` or `file:/path`.
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional

from dmt.core.error import conflict, invalid, not_found
from dmt.core.project import FOLDER_SECRET, Project
from dmt.core.resource_order import order_move, order_sorted
from dmt.core.workspace_object import example_of_folder, folder_check, folder_is_example, folder_is_external
from dmt.driver.api_system import API_SYSTEM_DEFAULT, API_SYSTEM_ID_LIST
from dmt.util.fileio import yaml_read, yaml_write_atomic
from dmt.util.ids import id_new, name_default, slug_check, time_now

DATABASE_KIND_LIST = ['dataverse']

# the ways a database is reached (doc/dmt_impl_connection.md#methods); the drivers are in dmt/driver
CONNECTION_METHOD_LIST = ['webapi', 'local']
# the ways a connection authenticates (doc/dmt_impl_connection.md#authentication)
AUTH_KIND_LIST = ['none', 'entra-user', 'oauth-client-credentials', 'ntlm', 'basic', 'bearer']
# the keys of auth that are secrets: never in the connection file, never in an answer
SECRET_KEY_LIST = ['password', 'clientSecret', 'token', 'refreshToken']

CONNECTION_OPTION_DEFAULT = {
    'timeoutSec': 60,
    'maxConcurrency': 8,           # requests in flight at once through this connection
    'pageSize': 500,               # rows per read
    'retryMax': 4,                 # attempts of a request failing for a reason that passes (429, 5xx, network)
    'useBatchRequest': True,       # writes grouped into $batch requests (webapi)
    'requestPerBatch': 50,         # operations per $batch request (at most 1000)
    'bypassPlugin': False,         # MSCRM.BypassCustomPluginExecution on writes
}



class ResourceItems:
    """the resources of one kind: items of the workspace object, keyed by their ids
    (dmt/core/workspace_object.py). A resource is an example because it lies in the data folder of an
    example instance (example/{instance}); what it says of itself is its data, its id the key"""

    def __init__(self, project: Project, kind: str, path_root: str = ''):
        self.project = project
        self.kind = kind
        self.path_root = path_root or f'/{kind}'

    @property
    def workspace(self):
        return self.project.workspace

    def id_list(self) -> List[str]:
        return [one['key'] for one in self.workspace.records(self.kind)]

    def read(self, rid: str) -> dict:
        record = self.workspace.record(rid)
        if not record or record.get('kind') != self.kind:
            raise not_found(f'no {self.kind} {rid}')
        data = dict(self.workspace.data(rid) or {})
        data['id'] = rid
        data.update(folder_describe(record.get('partition')))
        return data

    def find(self, rid: str) -> Optional[dict]:
        try:
            return self.read(rid)
        except Exception:
            return None

    def write(self, data: dict, partition: Optional[str] = None, note: str = '', mode: str = 'version') -> None:
        """written; a new one into the data folder given (the example builds its own), else the one of
        what it names (dmt/core/isolation.py folder_for: real when it names nothing). mode in-place: its
        head rewritten where it is (its place in a list: no change of the resource, no version of it)"""
        rid = slug_check(str(data.get('id') or ''), f'the id of a {self.kind}')
        body = {key: value for key, value in data.items() if key not in FOLDER_KEY_LIST and value is not None}
        if not self.workspace.has(rid):
            from dmt.core.isolation import folder_for, references_of
            partition = folder_check(partition or data.get('partition')) if (partition or data.get('partition')) else \
                folder_for(self.project, references_of(self.kind, body), f'the {self.kind} {data.get("name") or rid}')
        self.workspace.put(self.kind, rid, body, partition=partition, name=str(data.get('name') or rid), path_list=[f'{self.path_root}/{rid}'], note=note, mode=mode)

    def remove(self, rid: str) -> None:
        self.read(rid)
        self.workspace.remove(rid)


# what a resource says of where it lies, read from its record and never written into its data
FOLDER_KEY_LIST = ('id', 'partition', 'isExample', 'example', 'isExternal', 'external')


def folder_describe(folder) -> dict:
    """{ partition, isExample, example?, isExternal?, external? }: the data folder of a resource as every
    answer says it (the partition: real, example/{instance}, or external/{id} of a file opened as
    External; example: { instance, type, number } of its instance; external: { id } of its file)"""
    folder = folder or 'real'
    out = {'partition': folder, 'isExample': folder_is_example(folder)}
    found = example_of_folder(folder)
    if found:
        out['example'] = {key: found[key] for key in ('instance', 'type', 'number')}
    if folder_is_external(folder):
        out['isExternal'] = True
        out['external'] = {'id': folder.split('/', 1)[1]}
    return out


def _clean(data: dict, key_list: List[str]) -> dict:
    return {key: data[key] for key in key_list if key in data and data[key] is not None}


# ---------- databases

# a database is neither source nor target: a migration plan says which it is (doc/dmt_core_database.md)
# connectionList: the connections reaching it, the first the one it is reached through when nothing
# says otherwise (connection names that one too). partition: the data folder a new one is made in
# (the example builds its own; else that of its connections), never written into it. api: the API system the tool speaks to it, chosen when the database is made and kept.
# rank: where it stands among the databases of its data folder, as a person put them in order (database/move,
# dmt/core/resource_order.py); none until it is first moved, the order of every list of them
DATABASE_KEY_LIST = ['id', 'name', 'description', 'kind', 'api', 'connection', 'connectionList', 'note', 'rank', 'partition', 'timeCreated', 'timeUpdated']
# what a database said of itself before (side, its id in a migration schema of before, its own object): dropped
DATABASE_KEY_GONE = {'side': 'a database is neither source nor target: a migration plan says which it is',
                     'schemaDb': 'a migration plan names its databases by their parameters', 'object': 'what is read from a database lies in the workspace object'}


class DatabaseStore:
    def __init__(self, project: Project):
        self.folder = ResourceItems(project, 'database')
        self.project = project

    def list(self) -> List[dict]:
        """the databases in the order a person gave them (dmt/core/resource_order.py): by data folder, by
        rank, those never moved after them in the order they were made"""
        return [self.describe(one) for one in order_sorted([self.folder.read(rid) for rid in self.folder.id_list()])]

    def move(self, rid: str, before: str = '', after: str = '') -> dict:
        """a database put right before one (before), right after one (after), or last, among the databases
        of its data folder: its rank changes (and, the first time, those of the databases it passes), in
        place. -> { id, rank, rankById }: what was written"""
        written = order_move([self.folder.read(one) for one in self.folder.id_list()], rid, before, after, 'database')
        for one, rank in written.items():
            self.folder.write({**self.folder.read(one), 'rank': rank}, note='put in order', mode='in-place')
        return {'id': rid, 'rank': self.folder.read(rid).get('rank') or '', 'rankById': written}

    def get(self, rid: str) -> dict:
        return self.describe(self.folder.read(rid))

    def describe(self, data: dict) -> dict:
        out = {'kind': 'dataverse', 'connection': '', 'name': data.get('id'), 'description': ''}
        out.update({key: value for key, value in data.items() if key not in DATABASE_KEY_GONE})
        out['connectionList'] = connection_list_of(data)
        out['connection'] = out['connectionList'][0] if out['connectionList'] else ''
        out['api'] = self.api_of(data)
        return out

    def api_of(self, data: dict) -> str:
        """the API system of a database: the one it names; a database made before it named one speaks
        what its first connection does"""
        if data.get('api'):
            return str(data['api'])
        for connection in connection_list_of(data):
            found = ConnectionStore(self.project).folder.find(connection)
            if found:
                return str(found.get('method') or API_SYSTEM_DEFAULT)
        return API_SYSTEM_DEFAULT

    def check(self, data: dict) -> None:
        if data.get('kind', 'dataverse') not in DATABASE_KIND_LIST:
            raise invalid(f'a database kind is one of {DATABASE_KIND_LIST}')
        api = self.api_of(data)
        if api not in API_SYSTEM_ID_LIST:
            raise invalid(f'the API system of a database is one of {API_SYSTEM_ID_LIST}')
        for connection in connection_list_of(data):
            found = ConnectionStore(self.project).folder.find(connection)
            if not found:
                raise not_found(f'no connection {connection} to bind')
            method = found.get('method') or API_SYSTEM_DEFAULT
            if method != api:
                raise invalid(f'the database speaks {api} and the connection {found.get("name") or connection} is of the method {method}: '
                              'a database is reached by connections of its own API system')

    def create(self, data: dict) -> dict:
        # an id is given by the tool (id_new); one named by the caller is kept (a script, the example)
        rid = slug_check(str(data.get('id') or id_new()), 'the id of a database')
        if self.folder.find(rid):
            raise conflict(f'the database {rid} exists already')
        for key in DATABASE_KEY_GONE:
            if data.get(key):
                raise invalid(f'a database has no {key} any more: {DATABASE_KEY_GONE[key]}')
        # a new one is the last of its data folder: it has no rank until it is moved
        record = {**_clean(data, [key for key in DATABASE_KEY_LIST if key != 'rank']), 'id': rid}
        if not record.get('name'):
            # an id named by the caller is its name too; one given here says nothing, so the name is made
            record['name'] = rid if data.get('id') else name_default('Database', [one.get('name') for one in self.list()])
        record.setdefault('kind', 'dataverse')
        # the API system is settled now, and for good: the one named, else what its first connection speaks
        record['api'] = self.api_of(record)
        record['timeCreated'] = time_now()
        self.check(record)
        self.folder.write(_connection_list_set(record, connection_list_of(record)))
        return self.get(rid)

    def update(self, rid: str, patch: dict) -> dict:
        record = self.folder.read(rid)
        before = connection_list_of(record)
        for key, value in patch.items():
            # its place among the databases is changed by database/move alone
            if key in ('id', 'timeCreated', 'rank', *FOLDER_KEY_LIST):
                continue
            if key in DATABASE_KEY_GONE:
                if value:
                    raise invalid(f'a database has no {key} any more: {DATABASE_KEY_GONE[key]}')
                continue
            if key == 'api':
                if value != self.api_of(record):
                    raise invalid('the API system of a database is chosen when it is made and cannot be changed: make another database')
                continue
            if key not in DATABASE_KEY_LIST:
                raise invalid(f'a database has no key {key}')
            if value is None:
                record.pop(key, None)
            else:
                record[key] = value
        if 'connectionList' in patch:
            after = list(dict.fromkeys(str(one) for one in patch['connectionList'] or [] if one))
        elif 'connection' in patch:
            # connection alone names the first of them: the others stay
            first = patch['connection']
            after = ([str(first)] if first else []) + [one for one in before if one != first]
        else:
            after = before
        record['timeUpdated'] = time_now()
        record = _connection_list_set(record, after)
        if record.get('api') or after:
            # a database made before it named one settles it with its first connection
            record['api'] = self.api_of(record)
        self.check(record)
        self.folder.write(_clean(record, DATABASE_KEY_LIST))
        return self.get(rid)

    def bind(self, rid: str, connection_id: str) -> dict:
        """the connection the database is reached through first; none: the database reached by nothing"""
        if not connection_id:
            return self.update(rid, {'connectionList': []})
        return self.update(rid, {'connection': connection_id})

    def connection_add(self, rid: str, connection_id_list: List[str]) -> dict:
        """more connections reaching the database (other accounts, another method): the first stays first"""
        current = connection_list_of(self.folder.read(rid))
        return self.update(rid, {'connectionList': current + [one for one in connection_id_list if one not in current]})

    def connection_remove(self, rid: str, connection_id: str) -> dict:
        used = [pool['name'] for pool in PoolStore(self.project).list() if pool['database'] == rid and connection_id in pool['connectionList']]
        if used:
            raise conflict(f'the connection {connection_id} is in the pool {", ".join(used)} of this database: take it out of the pool first')
        return self.update(rid, {'connectionList': [one for one in connection_list_of(self.folder.read(rid)) if one != connection_id]})

    def remove(self, rid: str) -> None:
        self.folder.remove(rid)


def connection_list_of(data: dict) -> List[str]:
    """the connections of a database as it is written: connectionList, with connection (the form before
    a database had several) first when it is not in it"""
    out = [str(one) for one in data.get('connectionList') or [] if one]
    first = data.get('connection')
    if first and first not in out:
        out.insert(0, str(first))
    return list(dict.fromkeys(out))


def _connection_list_set(record: dict, connection_list: List[str]) -> dict:
    record = dict(record)
    record.pop('connection', None)
    record.pop('connectionList', None)
    if connection_list:
        record['connectionList'] = list(connection_list)
        record['connection'] = connection_list[0]
    return record


# ---------- connections

# rank: where it stands among the connections, as a person put them in order (dmt/util/rank.py): the order
# of the folder of the accounts in the side panel and of every list of them
CONNECTION_KEY_LIST = ['id', 'name', 'description', 'method', 'url', 'apiVersion', 'auth', 'option', 'rank', 'partition', 'timeCreated', 'timeUpdated']


class ConnectionStore:
    def __init__(self, project: Project):
        self.project = project
        self.folder = ResourceItems(project, 'connection')
        self.secret_dir = project.path(FOLDER_SECRET)

    def list(self) -> List[dict]:
        return [self.describe(record) for record in self._record_list()]

    def _record_list(self) -> List[dict]:
        """the records in the order a person gave them: by rank; those without one (made before ranks)
        after them, in the order they were made"""
        from dmt.util.rank import rank_is
        record_list = [self.folder.read(rid) for rid in self.folder.id_list()]
        return sorted(record_list, key=lambda one: (0, one['rank'], '') if rank_is(one.get('rank')) else (1, str(one.get('timeCreated') or ''), one['id']))

    def move(self, rid: str, before: str = '', after: str = '') -> dict:
        """a connection put right before one (before), right after one (after), or last: its rank is a
        text between those of its neighbours, so it alone changes (and, once, those that had none)"""
        from dmt.util.rank import rank_between, rank_list_fill
        self.folder.read(rid)
        sibling_list = [one for one in self._record_list() if one['id'] != rid]
        rank_list = rank_list_fill(one.get('rank') for one in sibling_list)
        for one, rank in zip(sibling_list, rank_list):
            if one.get('rank') != rank:
                self.folder.write({**one, 'rank': rank})
        id_list = [one['id'] for one in sibling_list]
        if before:
            if before not in id_list:
                raise not_found(f'no connection {before}')
            at = id_list.index(before)
        elif after:
            if after not in id_list:
                raise not_found(f'no connection {after}')
            at = id_list.index(after) + 1
        else:
            at = len(id_list)
        rank = rank_between(rank_list[at - 1] if at > 0 else '', rank_list[at] if at < len(rank_list) else '')
        self.folder.write({**self.folder.read(rid), 'rank': rank})
        return {'id': rid, 'rank': rank}

    def get(self, rid: str) -> dict:
        return self.describe(self.folder.read(rid))

    def raw(self, rid: str) -> dict:
        """the record with its option defaults: for the drivers, never for an answer"""
        record = self.folder.read(rid)
        record['option'] = {**CONNECTION_OPTION_DEFAULT, **(record.get('option') or {})}
        record['auth'] = dict(record.get('auth') or {'kind': 'none'})
        return record

    def describe(self, record: dict) -> dict:
        out = {'name': record.get('id'), 'description': '', 'method': 'webapi', 'url': '', 'apiVersion': '9.2'}
        out.update({key: value for key, value in record.items() if key != 'auth'})
        auth = dict(record.get('auth') or {'kind': 'none'})
        secret = self.secret_read(record['id'])
        state = {}
        for key in SECRET_KEY_LIST:
            value = auth.pop(key, None)
            if isinstance(value, str) and (value.startswith('env:') or value.startswith('file:')):
                state[key] = value
            elif key in secret:
                state[key] = 'stored'
        out['auth'] = auth
        out['secretState'] = state
        out['option'] = {**CONNECTION_OPTION_DEFAULT, **(record.get('option') or {})}
        out['databaseList'] = [db['id'] for db in DatabaseStore(self.project).list() if record['id'] in db['connectionList']]
        return out

    def check(self, record: dict) -> None:
        if record.get('method', 'webapi') not in CONNECTION_METHOD_LIST:
            raise invalid(f'a connection method is one of {CONNECTION_METHOD_LIST}')
        auth = record.get('auth') or {}
        if not isinstance(auth, dict) or auth.get('kind', 'none') not in AUTH_KIND_LIST:
            raise invalid(f'auth.kind is one of {AUTH_KIND_LIST}')
        for key in SECRET_KEY_LIST:
            value = auth.get(key)
            if value is not None and not (isinstance(value, str) and (value.startswith('env:') or value.startswith('file:'))):
                raise invalid(f'auth.{key} is a secret: store it with connection/secret/set, or name env:NAME / file:/path')
        option = record.get('option') or {}
        if not isinstance(option, dict):
            raise invalid('option is a mapping')
        for key in option:
            if key not in CONNECTION_OPTION_DEFAULT:
                raise invalid(f'a connection has no option {key}: {list(CONNECTION_OPTION_DEFAULT)}')
        if int(option.get('requestPerBatch', 50)) > 1000:
            raise invalid('a $batch request holds at most 1000 operations')

    def create(self, data: dict) -> dict:
        rid = slug_check(str(data.get('id') or id_new()), 'the id of a connection')
        if self.folder.find(rid):
            raise conflict(f'the connection {rid} exists already')
        record = {**_clean(data, CONNECTION_KEY_LIST), 'id': rid}
        if not record.get('name'):
            # an id named by the caller is its name too; one given here says nothing, so the name is made
            record['name'] = rid if data.get('id') else name_default('Connection', [one.get('name') for one in self.list()])
        record.setdefault('method', 'webapi')
        record.setdefault('auth', {'kind': 'none'})
        record['timeCreated'] = time_now()
        # the last of the connections, whatever ranks the others have
        from dmt.util.rank import rank_between, rank_is
        rank_list = sorted(one['rank'] for one in (self.folder.read(other) for other in self.folder.id_list()) if rank_is(one.get('rank')))
        record['rank'] = rank_between(rank_list[-1] if rank_list else '', '')
        self.check(record)
        self.folder.write(record)
        return self.get(rid)

    def update(self, rid: str, patch: dict) -> dict:
        record = self.folder.read(rid)
        for key, value in patch.items():
            if key in ('id', 'timeCreated', *FOLDER_KEY_LIST):
                continue
            if key not in CONNECTION_KEY_LIST:
                raise invalid(f'a connection has no key {key}')
            if value is None:
                record.pop(key, None)
            elif key in ('auth', 'option') and isinstance(value, dict):
                merged = dict(record.get(key) or {})
                for sub, sub_value in value.items():
                    if sub_value is None:
                        merged.pop(sub, None)
                    else:
                        merged[sub] = sub_value
                record[key] = merged
            else:
                record[key] = value
        record['timeUpdated'] = time_now()
        self.check(record)
        self.folder.write(_clean(record, CONNECTION_KEY_LIST))
        return self.get(rid)

    def remove(self, rid: str) -> None:
        bound = [db['id'] for db in DatabaseStore(self.project).list() if rid in db['connectionList']]
        if bound:
            raise conflict(f'the connection {rid} is bound to {", ".join(bound)}: unbind first')
        self.folder.remove(rid)
        secret = self.secret_file(rid)
        if os.path.exists(secret):
            os.remove(secret)

    # secrets
    def secret_file(self, rid: str) -> str:
        return os.path.join(self.secret_dir, f'{rid}.yaml')

    def secret_read(self, rid: str) -> Dict[str, str]:
        data = yaml_read(self.secret_file(rid), {}) or {}
        return {key: str(value) for key, value in data.items() if key in SECRET_KEY_LIST and value is not None}

    def secret_set(self, rid: str, secret: dict) -> dict:
        self.folder.read(rid)
        data = self.secret_read(rid)
        for key, value in (secret or {}).items():
            if key not in SECRET_KEY_LIST:
                raise invalid(f'a secret is one of {SECRET_KEY_LIST}')
            if value is None or value == '':
                data.pop(key, None)
            else:
                data[key] = str(value)
        yaml_write_atomic(self.secret_file(rid), data, header='secrets of a connection: never in git', mode=0o600)
        return self.get(rid)

    def secret_get(self, rid: str, key: str) -> Optional[str]:
        """a secret as the driver needs it: from env:, file:, or the secret file"""
        auth = (self.folder.read(rid).get('auth') or {})
        ref = auth.get(key)
        if isinstance(ref, str) and ref.startswith('env:'):
            return os.environ.get(ref[4:])
        if isinstance(ref, str) and ref.startswith('file:'):
            path = os.path.expanduser(ref[5:])
            if not os.path.isfile(path):
                return None
            with open(path, 'r', encoding='utf-8') as f:
                return f.read().strip()
        return self.secret_read(rid).get(key)


# ---------- connection pools

POOL_KEY_LIST = ['id', 'name', 'description', 'database', 'connectionList', 'workerPerConnection', 'partition', 'timeCreated', 'timeUpdated']
POOL_WORKER_MAX = 16


class PoolStore:
    def __init__(self, project: Project):
        self.project = project
        self.folder = ResourceItems(project, 'pool')

    def list(self) -> List[dict]:
        return [self.describe(self.folder.read(rid)) for rid in self.folder.id_list()]

    def get(self, rid: str) -> dict:
        return self.describe(self.folder.read(rid))

    def describe(self, record: dict) -> dict:
        out = {'name': record.get('id'), 'description': '', 'connectionList': [], 'workerPerConnection': 1}
        out.update(record)
        # how many tasks it can carry at once: a worker is a task in flight through one connection
        out['workerCount'] = len(out['connectionList']) * int(out['workerPerConnection'])
        return out

    def check(self, record: dict) -> None:
        if not DatabaseStore(self.project).folder.find(str(record.get('database') or '')):
            raise not_found(f'a pool is of a database: no database {record.get("database")}')
        connections = ConnectionStore(self.project)
        for connection in record.get('connectionList') or []:
            if not connections.folder.find(connection):
                raise not_found(f'no connection {connection}')
        if len(set(record.get('connectionList') or [])) != len(record.get('connectionList') or []):
            raise invalid('a connection is in a pool once')
        worker = record.get('workerPerConnection', 1)
        if not isinstance(worker, int) or isinstance(worker, bool) or not 1 <= worker <= POOL_WORKER_MAX:
            raise invalid(f'workerPerConnection is a whole number from 1 to {POOL_WORKER_MAX}')

    def _write(self, record: dict) -> dict:
        self.check(record)
        self.folder.write(_clean(record, POOL_KEY_LIST))
        # what is in a pool of a database reaches that database
        DatabaseStore(self.project).connection_add(record['database'], record.get('connectionList') or [])
        return self.get(record['id'])

    def create(self, data: dict) -> dict:
        rid = slug_check(str(data.get('id') or id_new()), 'the id of a pool')
        if self.folder.find(rid):
            raise conflict(f'the pool {rid} exists already')
        record = {**_clean(data, POOL_KEY_LIST), 'id': rid}
        if not record.get('name'):
            record['name'] = rid if data.get('id') else name_default('Pool', [one.get('name') for one in self.list()])
        record['connectionList'] = list(record.get('connectionList') or [])
        record.setdefault('workerPerConnection', 1)
        record['timeCreated'] = time_now()
        # what is made from a resource goes into its data folder: a pool of an example database is of its
        # instance (ResourceItems.write, dmt/core/isolation.py folder_for)
        return self._write(record)

    def update(self, rid: str, patch: dict) -> dict:
        record = self.folder.read(rid)
        for key, value in patch.items():
            if key in ('id', 'timeCreated', 'database', *FOLDER_KEY_LIST) or value is None:
                continue
            if key not in POOL_KEY_LIST:
                raise invalid(f'a pool has no key {key}')
            record[key] = value
        record['timeUpdated'] = time_now()
        return self._write(record)

    def remove(self, rid: str) -> None:
        self.folder.remove(rid)
