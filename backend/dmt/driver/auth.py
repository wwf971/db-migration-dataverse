"""How a connection of the method webapi authenticates (doc/dmt_impl_connection.md#authentication).

    none                       nothing: a mock, a proxy that authenticates for us
    bearer                     a token given as a secret (token): a token got elsewhere
    basic                      user + password (a mock, a reverse proxy)
    ntlm                       domain\\user + password (on-premises AD); needs the package requests_ntlm
    oauth-client-credentials   an app of Entra ID: tenant, clientId, clientSecret, scope ({url}/.default);
                               the online database (D365). The token is asked again before it expires.
    entra-user                 a person's Microsoft account, the online database (D365): signed in once on
                               Microsoft's own page (the device code flow: connection/signin/start, /poll),
                               which leaves a refresh token; or, where the account has no second factor, its
                               user and password given directly (the password flow)

AD FS (an internet-facing on-premises database) is later (dmt_impl_TODO.md).
"""
from __future__ import annotations

import re
import threading
import time
from typing import Callable, Optional

import requests

from dmt.driver.base import DriverError
from dmt.driver.http import session_create


class Auth:
    def __init__(self, auth: dict, url: str, secret_get: Callable[[str], Optional[str]], secret_set: Optional[Callable[[str, str], None]] = None):
        self.auth = auth
        self.url = url
        self.secret_get = secret_get
        # writes a secret the authentication itself got (a refresh token); None where nothing is kept
        self.secret_set = secret_set

    def apply(self, session: requests.Session) -> None:
        """set what never changes on the session"""

    def header(self) -> dict:
        """the headers of one request"""
        return {}

    def refresh(self) -> bool:
        """after a 401: whether asking again may help"""
        return False


class AuthNone(Auth):
    pass


class AuthBearer(Auth):
    def header(self) -> dict:
        token = self.secret_get('token')
        if not token:
            raise DriverError('the connection has no token (auth bearer): store it with connection/secret/set', status=401)
        return {'Authorization': f'Bearer {token}'}


class AuthBasic(Auth):
    def apply(self, session) -> None:
        password = self.secret_get('password')
        if password is None:
            raise DriverError('the connection has no password (auth basic)', status=401)
        session.auth = (str(self.auth.get('user') or ''), password)


class AuthNtlm(Auth):
    def apply(self, session) -> None:
        try:
            from requests_ntlm import HttpNtlmAuth
        except ImportError:
            raise DriverError('auth ntlm needs the python package requests_ntlm (pip install requests_ntlm)', status=401)
        password = self.secret_get('password')
        if password is None:
            raise DriverError('the connection has no password (auth ntlm)', status=401)
        user = str(self.auth.get('user') or '')
        domain = str(self.auth.get('domain') or '')
        session.auth = HttpNtlmAuth(f'{domain}\\{user}' if domain and '\\' not in user else user, password)


class AuthOauthClientCredentials(Auth):
    """the client credentials flow of Entra ID: POST {authority}/{tenant}/oauth2/v2.0/token"""

    def __init__(self, auth, url, secret_get, secret_set=None):
        super().__init__(auth, url, secret_get, secret_set)
        self._lock = threading.Lock()
        self._token = None
        self._expire = 0.0

    def _token_get(self, is_forced: bool = False) -> str:
        with self._lock:
            if self._token and not is_forced and time.time() < self._expire - 120:
                return self._token
            tenant = self.auth.get('tenant')
            client_id = self.auth.get('clientId')
            secret = self.secret_get('clientSecret')
            if not tenant or not client_id or not secret:
                raise DriverError('auth oauth-client-credentials needs tenant, clientId and the secret clientSecret', status=401)
            authority = str(self.auth.get('authority') or 'https://login.microsoftonline.com').rstrip('/')
            scope = self.auth.get('scope') or f'{self.url.rstrip("/")}/.default'
            try:
                with session_create() as session:
                    answer = session.post(f'{authority}/{tenant}/oauth2/v2.0/token', data={
                        'grant_type': 'client_credentials', 'client_id': client_id, 'client_secret': secret, 'scope': scope,
                    }, timeout=30)
            except requests.RequestException as error:
                raise DriverError(f'the token request failed: {error}', is_transient=True)
            if answer.status_code != 200:
                raise DriverError(f'the token request was refused ({answer.status_code}): {answer.text[:300]}', status=401)
            data = answer.json()
            self._token = data['access_token']
            self._expire = time.time() + float(data.get('expires_in', 3600))
            return self._token

    def header(self) -> dict:
        return {'Authorization': f'Bearer {self._token_get()}'}

    def refresh(self) -> bool:
        self._token_get(is_forced=True)
        return True


# ---------- a person's Microsoft account

# the app the sign-in is made as, when the connection names none: the public client Microsoft
# publishes for developing against Dataverse. An organization that does not allow it registers its
# own (a public client, with the permission Dynamics CRM user_impersonation) and names it in clientId
ENTRA_CLIENT_ID_DEFAULT = '51f81489-12ee-4a9e-aaae-a2591f45987d'
ENTRA_AUTHORITY_DEFAULT = 'https://login.microsoftonline.com'
DISCOVERY_DEFAULT = 'https://globaldisco.crm.dynamics.com'
_GUID = r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'


def environment_hint_of(url: str) -> str:
    """the id of an environment (or of an organization) where a connection names one instead of the
    url of its database: the id alone, or the address of the environment in the maker portal
    (https://make.powerapps.com/environments/{id}/…, the admin center's the same). '' for the url of a database"""
    text = str(url or '').strip()
    # the default environment of a tenant has the id Default-{tenant id}
    if re.fullmatch('(?:Default-)?' + _GUID, text, re.IGNORECASE):
        return text.lower()
    found = re.search(r'/environments?/((?:Default-)?' + _GUID + ')', text, re.IGNORECASE)
    return found.group(1).lower() if found else ''


def _entra_post(auth: dict, endpoint: str, data: dict) -> dict:
    authority = str(auth.get('authority') or ENTRA_AUTHORITY_DEFAULT).rstrip('/')
    tenant = auth.get('tenant') or 'organizations'
    try:
        with session_create() as session:
            answer = session.post(f'{authority}/{tenant}/oauth2/v2.0/{endpoint}', data={'client_id': auth.get('clientId') or ENTRA_CLIENT_ID_DEFAULT, **data}, timeout=30)
    except requests.RequestException as error:
        raise DriverError(f'Microsoft sign-in could not be reached: {error}', is_transient=True)
    try:
        body = answer.json()
    except ValueError:
        body = {'error': 'invalid_answer', 'error_description': answer.text[:300]}
    if answer.status_code != 200 and 'error' not in body:
        body['error'] = f'http_{answer.status_code}'
    return body


def _entra_error(body: dict, what: str) -> DriverError:
    text = str(body.get('error_description') or body.get('error') or '').split('Trace ID')[0].strip()
    hint = ''
    if 'AADSTS50076' in text or 'AADSTS50079' in text or 'AADSTS50158' in text:
        hint = ' The account asks for a second factor, which a password alone cannot give: sign in instead (connection/signin).'
    return DriverError(f'{what}: {text}{hint}', status=401, code=str(body.get('error') or ''))


def entra_scope(resource: str) -> str:
    return f'{resource.rstrip("/")}/.default offline_access'


def entra_signin_start(auth: dict, resource: str) -> dict:
    """the device code flow, started: a code the person types on Microsoft's page"""
    body = _entra_post(auth, 'devicecode', {'scope': entra_scope(resource)})
    if 'device_code' not in body:
        raise _entra_error(body, 'the sign-in could not be started')
    return {'deviceCode': body['device_code'], 'userCode': body.get('user_code'), 'verificationUri': body.get('verification_uri') or body.get('verification_url'),
            'expiresIn': int(body.get('expires_in', 900)), 'interval': int(body.get('interval', 5)), 'message': body.get('message') or ''}


def entra_signin_poll(auth: dict, device_code: str) -> Optional[dict]:
    """None while the person has not finished; the tokens once they have"""
    body = _entra_post(auth, 'token', {'grant_type': 'urn:ietf:params:oauth:grant-type:device_code', 'device_code': device_code})
    if body.get('error') in ('authorization_pending', 'slow_down'):
        return None
    if 'access_token' not in body:
        raise _entra_error(body, 'the sign-in did not finish')
    return body


def entra_token_refresh(auth: dict, refresh_token: str, resource: str) -> dict:
    body = _entra_post(auth, 'token', {'grant_type': 'refresh_token', 'refresh_token': refresh_token, 'scope': entra_scope(resource)})
    if 'access_token' not in body:
        raise _entra_error(body, 'the sign-in is no longer valid, sign in again')
    return body


def entra_token(auth: dict, resource: str, secret_get, secret_set=None) -> dict:
    """a token of the person for a resource (a database, the discovery service): from the refresh
    token a sign-in left, else from user and password. The newest refresh token is kept"""
    refresh_token = secret_get('refreshToken')
    password = secret_get('password')
    if refresh_token:
        body = entra_token_refresh(auth, refresh_token, resource)
    elif password and auth.get('user'):
        body = _entra_post(auth, 'token', {'grant_type': 'password', 'username': auth['user'], 'password': password, 'scope': entra_scope(resource)})
        if 'access_token' not in body:
            raise _entra_error(body, 'the user and password were refused')
    else:
        raise DriverError('the connection is not signed in: sign in (connection/signin), or give its user and its password', status=401)
    # Entra gives a new refresh token with each token
    if body.get('refresh_token') and body['refresh_token'] != refresh_token and secret_set:
        secret_set('refreshToken', body['refresh_token'])
    return body


def entra_environment_list(auth: dict, secret_get, secret_set=None) -> list:
    """the environments the account sees, asked of the discovery service of Dataverse:
    [{ id, organizationId, name, uniqueName, url, region, version }]"""
    discovery = str(auth.get('discovery') or DISCOVERY_DEFAULT).rstrip('/')
    token = entra_token(auth, discovery, secret_get, secret_set)['access_token']
    try:
        with session_create() as session:
            answer = session.get(f'{discovery}/api/discovery/v2.0/Instances', headers={'Authorization': f'Bearer {token}', 'Accept': 'application/json'}, timeout=30)
    except requests.RequestException as error:
        raise DriverError(f'the discovery service could not be reached: {error}', is_transient=True)
    if answer.status_code != 200:
        raise DriverError(f'the discovery service refused ({answer.status_code}): {answer.text[:300]}', status=answer.status_code)
    out = [{'id': str(one.get('EnvironmentId') or ''), 'organizationId': str(one.get('Id') or ''), 'name': one.get('FriendlyName') or one.get('UniqueName') or '',
            'uniqueName': one.get('UniqueName') or '', 'url': str(one.get('ApiUrl') or one.get('Url') or '').rstrip('/'), 'region': one.get('Region') or '', 'version': one.get('Version') or ''}
           for one in answer.json().get('value') or []]
    return sorted(out, key=lambda one: str(one['name']).lower())


def entra_environment_find(environment_list: list, hint: str) -> dict:
    """the environment of an id: of the environment, or of its organization"""
    for one in environment_list:
        if hint.lower() in (one['id'].lower(), one['organizationId'].lower()):
            return one
    name_list = ', '.join(f'{one["name"]} ({one["id"]})' for one in environment_list[:12])
    raise DriverError(f'the account sees no environment {hint}. It sees: {name_list or "none"}', status=404)


class AuthEntraUser(Auth):
    """the token of a person for the database of the connection"""

    def __init__(self, auth, url, secret_get, secret_set=None):
        super().__init__(auth, url, secret_get, secret_set)
        self._lock = threading.Lock()
        self._token = None
        self._expire = 0.0

    def _token_get(self, is_forced: bool = False) -> str:
        with self._lock:
            if self._token and not is_forced and time.time() < self._expire - 120:
                return self._token
            body = entra_token(self.auth, self.url, self.secret_get, self.secret_set)
            self._token = body['access_token']
            self._expire = time.time() + float(body.get('expires_in', 3600))
            return self._token

    def header(self) -> dict:
        return {'Authorization': f'Bearer {self._token_get()}'}

    def refresh(self) -> bool:
        self._token_get(is_forced=True)
        return True


AUTH_BY_KIND = {
    'none': AuthNone,
    'bearer': AuthBearer,
    'basic': AuthBasic,
    'ntlm': AuthNtlm,
    'oauth-client-credentials': AuthOauthClientCredentials,
    'entra-user': AuthEntraUser,
}


def auth_create(auth: dict, url: str, secret_get, secret_set=None) -> Auth:
    kind = (auth or {}).get('kind', 'none')
    cls = AUTH_BY_KIND.get(kind)
    if not cls:
        raise DriverError(f'unknown auth kind {kind}', status=400)
    return cls(auth or {}, url, secret_get, secret_set)
