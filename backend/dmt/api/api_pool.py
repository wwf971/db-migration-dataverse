"""The apis of connection pools (doc/dmt_impl_connection.md#connection-pools)."""
from __future__ import annotations

from typing import List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.util.ids import name_default


@api('pool/list', 'the connection pools of the project')
def api_pool_list(ctx):
    return {'poolList': PoolStore(ctx.project).list()}


@api('pool/get', 'one pool, with its connections described (without their secrets)')
def api_pool_get(ctx, id: str):
    pool = PoolStore(ctx.project).get(id)
    connections = ConnectionStore(ctx.project)
    return {**pool, 'connectionDetailList': [connections.get(one) for one in pool['connectionList']]}


@api('pool/create', 'a pool of a database: { database, name?, connectionList?, workerPerConnection? }')
def api_pool_create(ctx, database: str, name: str = '', description: str = '', connectionList: Optional[List[str]] = None, workerPerConnection: int = 1, id: str = ''):
    return PoolStore(ctx.project).create({'id': id, 'name': name, 'description': description, 'database': database,
                                          'connectionList': connectionList or [], 'workerPerConnection': workerPerConnection})


@api('pool/update', 'the name, the description, the connections, the workers per connection of a pool')
def api_pool_update(ctx, id: str, name: Optional[str] = None, description: Optional[str] = None, connectionList: Optional[List[str]] = None,
                    workerPerConnection: Optional[int] = None):
    return PoolStore(ctx.project).update(id, {'name': name, 'description': description, 'connectionList': connectionList, 'workerPerConnection': workerPerConnection})


@api('pool/remove', 'a pool removed; its connections stay')
def api_pool_remove(ctx, id: str):
    PoolStore(ctx.project).remove(id)
    return {}


@api('pool/account/add', 'accounts added to a pool at once: a connection made for each, like a connection the pool or its database already has (template), with its own user and password')
def api_pool_account_add(ctx, id: str, accountList: List[dict], template: str = ''):
    """accountList: [{ user, password?, name? }]. template: the connection each is made like (its
    method, url, authentication, options); empty: the first of the pool, else of its database. A user
    the pool already has a connection of is passed over. Answers { pool, createdList, skippedList }"""
    pools = PoolStore(ctx.project)
    connections = ConnectionStore(ctx.project)
    pool = pools.get(id)
    template_id = template or (pool['connectionList'] or DatabaseStore(ctx.project).get(pool['database'])['connectionList'] or [''])[0]
    if not template_id:
        raise invalid('the pool and its database have no connection yet to make the others like: add one first')
    base = connections.raw(template_id)
    have = {str(connections.raw(one)['auth'].get('user') or '').lower() for one in pool['connectionList']}
    created, skipped = [], []
    for account in accountList or []:
        user = str(account.get('user') or '').strip()
        if not user:
            raise invalid('an account names its user')
        if user.lower() in have:
            skipped.append(user)
            continue
        have.add(user.lower())
        record = {key: base[key] for key in ('method', 'url', 'apiVersion', 'description') if base.get(key) is not None}
        record['auth'] = {**{key: value for key, value in base['auth'].items() if key not in ('password', 'clientSecret', 'token', 'refreshToken')}, 'user': user}
        record['option'] = dict(base.get('option') or {})
        record['name'] = account.get('name') or user
        # an account of a pool lies in the data folder of the pool: an example pool takes accounts of its instance
        record['partition'] = pool.get('partition') or 'real'
        made = connections.create(record)
        if account.get('password'):
            connections.secret_set(made['id'], {'password': account['password']})
        created.append(made['id'])
    pool = pools.update(id, {'connectionList': pool['connectionList'] + created})
    return {'pool': pool, 'createdList': created, 'skippedList': skipped}
