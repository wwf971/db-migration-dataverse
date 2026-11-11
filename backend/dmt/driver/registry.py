"""The drivers by method, and opening one for a database or a connection of a project."""
from __future__ import annotations

import os
from typing import Dict, Type

from dmt.core.error import external, invalid
from dmt.core.project import Project
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt.driver.api_system import api_system_list
from dmt.driver.base import Driver, DriverError
from dmt.driver.local import LocalDriver
from dmt.driver.webapi import WebApiDriver

DRIVER_BY_METHOD: Dict[str, Type[Driver]] = {
    'webapi': WebApiDriver,
    'local': LocalDriver,
}


def driver_register(method: str, cls: Type[Driver]) -> None:
    """a new method of reaching a database: a driver, by its name (doc/dmt_impl_connection.md#drivers)"""
    DRIVER_BY_METHOD[method] = cls


def api_system_available_list() -> list:
    """the API systems (dmt/driver/api_system.py), each available when a driver speaks it"""
    return api_system_list(DRIVER_BY_METHOD)


def driver_of_connection(project: Project, connection_id: str) -> Driver:
    store = ConnectionStore(project)
    connection = store.raw(connection_id)
    url = str(connection.get('url') or '')
    if connection.get('method') == 'local' and url and not url.startswith('file://') and not os.path.isabs(os.path.expanduser(url)):
        # a local database named relative to the project travels with it
        connection['url'] = os.path.normpath(os.path.join(project.root, url))
    cls = DRIVER_BY_METHOD.get(connection.get('method', 'webapi'))
    if not cls:
        raise invalid(f'no driver for the method {connection.get("method")}')
    try:
        return cls(connection, lambda key: store.secret_get(connection_id, key), lambda key, value: store.secret_set(connection_id, {key: value}))
    except DriverError as error:
        raise external(f'the connection {connection_id} cannot be opened: {error.message}')


def driver_of_pool(project: Project, pool_id: str) -> Driver:
    """the connections of a pool as one driver, each worker of an engine working through one of them"""
    from dmt.core.resource import PoolStore
    from dmt.driver.pool import DriverPool
    pool = PoolStore(project).get(pool_id)
    if not pool['connectionList']:
        raise invalid(f'the pool {pool["name"]} holds no connection')
    return DriverPool([driver_of_connection(project, connection_id) for connection_id in pool['connectionList']], pool['workerPerConnection'], pool)


def driver_of_database(project: Project, database_id: str) -> Driver:
    database = DatabaseStore(project).get(database_id)
    connection_id = database.get('connection')
    if not connection_id:
        raise invalid(f'the database {database.get("name") or database_id} is reached by no connection yet')
    return driver_of_connection(project, connection_id)
