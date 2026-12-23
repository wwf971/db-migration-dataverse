"""The apis of API systems, databases and connections (doc/dmt_impl_connection.md)."""
from __future__ import annotations

from typing import List, Optional

from dmt.api.registry import api
from dmt.core.error import external, invalid
from dmt.core.resource import AUTH_KIND_LIST, CONNECTION_METHOD_LIST, CONNECTION_OPTION_DEFAULT, ConnectionStore, DatabaseStore
from dmt.driver.base import DriverError
from dmt.driver.auth import DISCOVERY_DEFAULT, entra_environment_find, entra_environment_list, entra_signin_poll, entra_signin_start, environment_hint_of
from dmt.driver.registry import api_system_available_list, driver_of_connection
from dmt.schema.database_object import KIND_CHOICE_LIST, KIND_TABLE_LIST, DatabaseObject

# what a form of the ui asks for each method and kind of authentication: only what means something
# for that kind. url: how the place is named ({ label, hint, isRequired }); fieldList: the keys of
# auth; secretList: its secrets; advancedList: keys seldom needed, kept out of the way
_URL = {'label': 'Url', 'hint': 'https://<org>.crm5.dynamics.com, or http://<server>:<port>/<org> on premises', 'isRequired': True}
METHOD_INFO = {
    'webapi': {'label': 'Dataverse Web API', 'url': _URL['hint']},
    'local': {'label': 'Local database (rehearsal)', 'url': 'the folder of the local database'},
}
AUTH_INFO = {
    'entra-user': {
        'label': 'Microsoft account (user and password, or sign-in)', 'isSignin': True,
        'url': {'label': 'Environment', 'isRequired': False,
                'hint': 'Empty: chosen from the environments of the account once it is connected. Or its url (https://<org>.crm5.dynamics.com), its environment id, its organization id'},
        'fieldList': [{'id': 'user', 'label': 'User', 'hint': 'name@company.com'}],
        'secretList': [{'id': 'password', 'label': 'Password', 'hint': "Empty: sign in on Microsoft's own page instead, which an account with a second factor needs anyway"}],
        'advancedList': [{'id': 'tenant', 'label': 'Tenant id', 'hint': 'empty: the organization of the account'},
                         {'id': 'clientId', 'label': 'App (client) id', 'hint': 'empty: the app Microsoft publishes for developing against Dataverse'}],
    },
    'oauth-client-credentials': {
        'label': 'Entra ID app (client id and secret)', 'url': _URL,
        'fieldList': [{'id': 'tenant', 'label': 'Tenant id', 'isRequired': True}, {'id': 'clientId', 'label': 'App (client) id', 'isRequired': True}],
        'secretList': [{'id': 'clientSecret', 'label': 'Client secret'}],
        'advancedList': [{'id': 'scope', 'label': 'Scope', 'hint': 'empty: {url}/.default'}, {'id': 'authority', 'label': 'Authority', 'hint': 'empty: https://login.microsoftonline.com'}],
    },
    'ntlm': {
        'label': 'Windows account (NTLM), on premises', 'url': {**_URL, 'hint': 'http://<server>:<port>/<org>'},
        'fieldList': [{'id': 'domain', 'label': 'Domain'}, {'id': 'user', 'label': 'User', 'isRequired': True}], 'secretList': [{'id': 'password', 'label': 'Password'}],
    },
    'basic': {'label': 'HTTP basic (a proxy, a mock; not a Microsoft account)', 'url': _URL, 'fieldList': [{'id': 'user', 'label': 'User', 'isRequired': True}], 'secretList': [{'id': 'password', 'label': 'Password'}]},
    'bearer': {'label': 'Bearer token got elsewhere', 'url': _URL, 'fieldList': [], 'secretList': [{'id': 'token', 'label': 'Token'}]},
    'none': {'label': 'None (a mock, a proxy that authenticates)', 'url': _URL, 'fieldList': [], 'secretList': []},
}


@api('connection/method/list', 'the methods of reaching a database and the kinds of authentication, with what each asks', is_project=False)
def api_connection_method_list(ctx):
    return {'methodList': [{'id': one, **METHOD_INFO.get(one, {})} for one in CONNECTION_METHOD_LIST],
            'authList': [{'id': one, **AUTH_INFO.get(one, {})} for one in AUTH_KIND_LIST],
            'optionDefault': CONNECTION_OPTION_DEFAULT}


# ---------- API systems

@api('api/system/list', 'the API systems the tool can speak to a database: built in, each available when a driver speaks it', is_project=False)
def api_api_system_list(ctx):
    return {'apiList': api_system_available_list()}


# ---------- databases

def _database_view(project, database: dict) -> dict:
    """a database with what was read from it, in short"""
    known = DatabaseObject(project, database['id'])
    canvas_list = known.canvas_summary_list()
    return {**database, 'tableList': known.name_list_summary(KIND_TABLE_LIST), 'choiceList': known.name_list_summary(KIND_CHOICE_LIST),
            'canvasList': canvas_list,
            'timeRead': max([one['time'] for one in canvas_list if one.get('time')] or [None], key=lambda one: one or '')}


@api('database/list')
def api_database_list(ctx):
    """the databases of the project"""
    return {'databaseList': [_database_view(ctx.project, database) for database in DatabaseStore(ctx.project).list()]}


@api('database/get')
def api_database_get(ctx, id: str):
    """one database. A list of option sets scanned before such a scan made a canvas is given its canvas now"""
    from dmt.schema.database_object import DatabaseObject
    database = DatabaseStore(ctx.project).get(id)
    DatabaseObject(ctx.project, id).choice_canvas_adopt()
    return _database_view(ctx.project, database)


@api('database/create')
def api_database_create(ctx, id: str = '', name: str = '', description: str = '', connection: str = '', note: str = '', api: str = ''):
    """a new database; without id it is given one, without name a name of its own (Database 2). api:
    the API system the tool speaks to it, kept for good (absent: what its connection speaks, else webapi).
    A database is neither source nor target: a migration plan says which it is. It lies in the data
    folder of its connection (an example database only takes connections of its own instance), else in
    your data: nobody makes a resource into an example by hand (doc/dmt_core.md#example-data-is-isolated)"""
    data = {'id': id, 'name': name, 'description': description, 'note': note}
    if api:
        if not next((one for one in api_system_available_list() if one['id'] == api and one['isAvailable']), None):
            raise invalid(f'the API system {api} is not available: {[one["id"] for one in api_system_available_list() if one["isAvailable"]]}')
        data['api'] = api
    if connection:
        data['connection'] = connection
    return DatabaseStore(ctx.project).create(data)


@api('database/update')
def api_database_update(ctx, id: str, patch: dict):
    """keys of a database changed (null removes one); its API system is not one of them"""
    out = DatabaseStore(ctx.project).update(id, patch)
    if patch.get('name'):
        DatabaseObject(ctx.project, id).rename(patch['name'])
    return out


@api('database/bind')
def api_database_bind(ctx, id: str, connection: Optional[str] = None):
    """the connection a database is reached through by default: made the first of its connections (none: reached by nothing)"""
    return DatabaseStore(ctx.project).bind(id, connection or '')


@api('database/move', 'a database put in another place among the databases of its data folder: right before one (before), right after one (after), or last; its rank changes (and, the first time, those of the databases it passes), nothing else')
def api_database_move(ctx, id: str, before: str = '', after: str = ''):
    return DatabaseStore(ctx.project).move(id, before, after)


@api('database/remove')
def api_database_remove(ctx, id: str):
    """a database removed with its readings (off the lists of the workspace object, their files kept, marked deleted)"""
    DatabaseObject(ctx.project, id).remove()
    DatabaseStore(ctx.project).remove(id)
    return {}


@api('database/connection/add')
def api_database_connection_add(ctx, id: str, connectionList: List[str]):
    """more connections reaching a database (other accounts, another method); the first stays the one it is reached through by default"""
    return DatabaseStore(ctx.project).connection_add(id, connectionList)


@api('database/connection/remove')
def api_database_connection_remove(ctx, id: str, connection: str):
    """a connection no longer reaching a database; refused while a pool of the database holds it"""
    return DatabaseStore(ctx.project).connection_remove(id, connection)


# ---------- connections

@api('connection/list')
def api_connection_list(ctx):
    """the connections of the project, without their secrets"""
    return {'connectionList': ConnectionStore(ctx.project).list()}


@api('connection/get')
def api_connection_get(ctx, id: str):
    """one connection, without its secrets"""
    return ConnectionStore(ctx.project).get(id)


@api('connection/create')
def api_connection_create(ctx, id: str = '', method: str = 'webapi', url: str = '', name: str = '', description: str = '', apiVersion: str = '9.2',
                          auth: Optional[dict] = None, option: Optional[dict] = None, secret: Optional[dict] = None):
    """a new connection; its secrets, if given, go to the secret file. Without id it is given one,
    without name a name of its own (Connection 2)"""
    store = ConnectionStore(ctx.project)
    data = {'id': id, 'name': name, 'description': description, 'method': method, 'url': url, 'apiVersion': apiVersion,
            'auth': auth or {'kind': 'none'}}
    if option:
        data['option'] = option
    out = store.create(data)
    if secret:
        out = store.secret_set(out['id'], secret)
    return out


@api('connection/move', 'a connection put in another place among the connections: right before one (before), right after one (after), or last; its rank changes, nothing else')
def api_connection_move(ctx, id: str, before: str = '', after: str = ''):
    return ConnectionStore(ctx.project).move(id, before, after)


@api('connection/update')
def api_connection_update(ctx, id: str, patch: dict):
    """keys of a connection changed: auth and option a key at a time (null removes one)"""
    return ConnectionStore(ctx.project).update(id, patch)


@api('connection/secret/set')
def api_connection_secret_set(ctx, id: str, secret: dict):
    """secrets of a connection (password, clientSecret, token; refreshToken, which a sign-in writes) written to the secret file; empty removes one"""
    return ConnectionStore(ctx.project).secret_set(id, secret)


def _entra_connection(store: ConnectionStore, rid: str) -> dict:
    connection = store.raw(rid)
    if connection['auth'].get('kind') != 'entra-user':
        raise invalid('only a connection of a Microsoft account (auth entra-user) signs in and has environments to choose from')
    return connection


def _secret_io(store: ConnectionStore, rid: str):
    return (lambda key: store.secret_get(rid, key)), (lambda key, value: store.secret_set(rid, {key: value}))


def _environment_settle(store: ConnectionStore, rid: str) -> dict:
    """what the account sees, and the url of the connection set from it where that needs no person:
    the environment the connection named by an id, or the only one there is. Answers
    { connection, environmentList }: the url of the connection is still empty when one must be chosen"""
    connection = store.raw(rid)
    environment_list = entra_environment_list(connection['auth'], *_secret_io(store, rid))
    url = str(connection.get('url') or '')
    hint = environment_hint_of(url)
    if hint:
        store.update(rid, {'url': entra_environment_find(environment_list, hint)['url']})
    elif not url and len(environment_list) == 1:
        store.update(rid, {'url': environment_list[0]['url']})
    return {'connection': store.get(rid), 'environmentList': environment_list}


@api('connection/signin/start')
def api_connection_signin_start(ctx, id: str):
    """a sign-in with a Microsoft account, started (auth entra-user): a code to type on Microsoft's page.
    Answers { deviceCode, userCode, verificationUri, interval, expiresIn }; connection/signin/poll ends it"""
    connection = _entra_connection(ConnectionStore(ctx.project), id)
    url = str(connection.get('url') or '')
    # no database named yet: the sign-in is for the discovery service, which says what there is
    resource = url if url and not environment_hint_of(url) else str(connection['auth'].get('discovery') or DISCOVERY_DEFAULT)
    try:
        return entra_signin_start(connection['auth'], resource)
    except DriverError as error:
        raise external(error.message)


@api('connection/signin/poll')
def api_connection_signin_poll(ctx, id: str, deviceCode: str):
    """{ status: pending } until the person has signed in; then the refresh token is stored as a secret
    and the environment settled as connection/environment/list does: { status: done, connection, environmentList }"""
    store = ConnectionStore(ctx.project)
    connection = _entra_connection(store, id)
    try:
        body = entra_signin_poll(connection['auth'], deviceCode)
        if body is None:
            return {'status': 'pending'}
        if not body.get('refresh_token'):
            raise external('Microsoft gave no refresh token: the app signed in as does not allow offline_access')
        store.secret_set(id, {'refreshToken': body['refresh_token']})
        return {'status': 'done', **_environment_settle(store, id)}
    except DriverError as error:
        raise external(error.message)


@api('connection/environment/list')
def api_connection_environment_list(ctx, id: str):
    """the environments the Microsoft account of a connection sees ({ id, organizationId, name, url, … }),
    with its user and password or its sign-in. A connection naming none yet gets the one it named by
    an id, or the only one there is; else its url stays empty until one is chosen (connection/update { url })"""
    store = ConnectionStore(ctx.project)
    _entra_connection(store, id)
    try:
        return _environment_settle(store, id)
    except DriverError as error:
        raise external(error.message)


@api('connection/remove')
def api_connection_remove(ctx, id: str):
    """a connection removed with its secrets; refused while a database is bound to it"""
    ConnectionStore(ctx.project).remove(id)
    return {}


@api('connection/test')
def api_connection_test(ctx, id: str):
    """who the connection is (WhoAmI) and the version of the database"""
    import time
    driver = driver_of_connection(ctx.project, id)
    start = time.monotonic()
    try:
        who = driver.who_am_i()
    except DriverError as error:
        # a database that does not answer the version of the Web API the connection says is asked the others:
        # the one it answers is said with the refusal
        from dmt.driver.registry import api_version_hint, api_version_probe
        found = api_version_probe(ctx.project, id, error)
        said = str(ConnectionStore(ctx.project).raw(id).get('apiVersion') or '9.2')
        raise external(f'the connection {id} failed: {error.message}{api_version_hint(said, found) if found else ""}')
    finally:
        driver.close()
    return {**who, 'elapsedMs': int((time.monotonic() - start) * 1000)}
