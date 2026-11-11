"""Signing in with a Microsoft account (auth entra-user), against a stand-in for Entra ID and the
discovery service: the device code flow, the environment found by its id, tokens from the refresh
token and from a password."""
from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.core.resource import ConnectionStore
from dmt.driver.auth import auth_create, environment_hint_of
from dmt.driver.base import DriverError

ENVIRONMENT_ID = '0b6f2c4e-1d3a-4c5b-9e8f-7a6b5c4d3e2f'


class Entra(BaseHTTPRequestHandler):
    poll_count = 0
    instance_list = None
    seen = []

    def log_message(self, *args):
        pass

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        form = {key: value[0] for key, value in parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode()).items()}
        Entra.seen.append((self.path, form))
        if self.path.endswith('/devicecode'):
            return self.answer(200, {'device_code': 'DEVICE', 'user_code': 'ABCD1234', 'verification_uri': 'https://microsoft.com/devicelogin', 'expires_in': 900, 'interval': 1})
        grant = form.get('grant_type')
        if grant.endswith('device_code'):
            Entra.poll_count += 1
            if Entra.poll_count < 2:
                return self.answer(400, {'error': 'authorization_pending'})
            return self.answer(200, {'access_token': 'A-first', 'refresh_token': 'R1', 'expires_in': 3600})
        if grant == 'refresh_token':
            if form['refresh_token'] not in ('R1', 'R2'):
                return self.answer(400, {'error': 'invalid_grant', 'error_description': 'AADSTS70000: expired'})
            return self.answer(200, {'access_token': f'A:{form["scope"].split("/.default")[0]}', 'refresh_token': 'R2', 'expires_in': 3600})
        if grant == 'password':
            if form['password'] != 'right':
                return self.answer(400, {'error': 'invalid_grant', 'error_description': 'AADSTS50076: a second factor is required. Trace ID: x'})
            return self.answer(200, {'access_token': f'A:{form["scope"].split("/.default")[0]}', 'expires_in': 3600})
        return self.answer(400, {'error': 'unsupported_grant_type'})

    def do_GET(self):
        if not self.headers.get('Authorization', '').startswith('Bearer A:'):
            return self.answer(401, {})
        self.answer(200, {'value': Entra.instance_list or [{'Id': '7e1d9a3c-2b4f-4a6e-8d0c-5f9e8d7c6b5a', 'EnvironmentId': ENVIRONMENT_ID, 'FriendlyName': 'Cloud', 'ApiUrl': 'https://org0a1b2c3d.api.crm5.dynamics.com'}]})


class TestSignin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = ExampleProject(row_count=2)
        cls.project = cls.example.project
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Entra)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_address[1]}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.example.close()

    def call(self, name, **param):
        return api_call(name, param, ApiContext(self.project.root))

    def test_an_environment_is_named_by_its_id_or_its_address_in_the_maker_portal(self):
        self.assertEqual(environment_hint_of(f'https://make.powerapps.com/environment/{ENVIRONMENT_ID}'), ENVIRONMENT_ID)
        self.assertEqual(environment_hint_of(f'https://make.powerapps.com/environments/{ENVIRONMENT_ID}/home'), ENVIRONMENT_ID)
        self.assertEqual(environment_hint_of(ENVIRONMENT_ID.upper()), ENVIRONMENT_ID)
        self.assertEqual(environment_hint_of(f'https://admin.powerplatform.microsoft.com/manage/environments/Default-{ENVIRONMENT_ID}/hub'), f'default-{ENVIRONMENT_ID}')
        self.assertEqual(environment_hint_of('https://org0a1b2c3d.crm5.dynamics.com/'), '')

    def test_sign_in_stores_a_refresh_token_and_finds_the_url_of_the_environment(self):
        auth = {'kind': 'entra-user', 'authority': self.base, 'discovery': self.base}
        made = self.call('connection/create', id='online', url=f'https://make.powerapps.com/environment/{ENVIRONMENT_ID}', auth=auth)
        self.assertEqual(made['code'], 0, made['message'])
        # before the sign-in the connection cannot be used, and says why
        self.assertIn('sign in', self.call('connection/test', id='online')['message'])
        Entra.poll_count = 0
        start = self.call('connection/signin/start', id='online')['data']
        self.assertEqual(start['userCode'], 'ABCD1234')
        self.assertEqual(self.call('connection/signin/poll', id='online', deviceCode=start['deviceCode'])['data'], {'status': 'pending'})
        done = self.call('connection/signin/poll', id='online', deviceCode=start['deviceCode'])['data']
        self.assertEqual(done['status'], 'done')
        self.assertEqual(done['connection']['url'], 'https://org0a1b2c3d.api.crm5.dynamics.com')
        # the discovery asked for a new token, and the newest refresh token is the one kept; no answer carries it
        self.assertEqual(done['connection']['secretState'], {'refreshToken': 'stored'})
        self.assertEqual([one['name'] for one in done['environmentList']], ['Cloud'])
        self.assertNotIn('R1', json.dumps(done))
        store = ConnectionStore(self.project)
        # a driver gets its token from the refresh token, for the database, and keeps the new one
        record = store.raw('online')
        kept = {}
        header = auth_create(record['auth'], record['url'], lambda key: store.secret_get('online', key), kept.__setitem__).header()
        self.assertEqual(header, {'Authorization': 'Bearer A:https://org0a1b2c3d.api.crm5.dynamics.com'})
        # the newest refresh token is the one kept (the discovery already got it)
        self.assertEqual(kept, {})
        self.assertEqual(store.secret_get('online', 'refreshToken'), 'R2')

    def test_user_and_password_are_used_directly_and_a_second_factor_is_explained(self):
        auth = {'kind': 'entra-user', 'authority': self.base, 'user': 'someone@example.com'}
        secret = {'password': 'right'}
        self.assertEqual(auth_create(auth, 'https://org.crm5.dynamics.com', secret.get).header(), {'Authorization': 'Bearer A:https://org.crm5.dynamics.com'})
        self.assertEqual(Entra.seen[-1][1]['username'], 'someone@example.com')
        with self.assertRaises(DriverError) as raised:
            auth_create(auth, 'https://org.crm5.dynamics.com', {'password': 'wrong'}.get).header()
        self.assertIn('second factor', raised.exception.message)
        self.assertNotIn('Trace ID', raised.exception.message)
        with self.assertRaises(DriverError) as raised:
            auth_create({'kind': 'entra-user'}, 'https://org.crm5.dynamics.com', {}.get).header()
        self.assertIn('not signed in', raised.exception.message)

    def test_user_and_password_alone_find_the_environment_or_list_them_to_choose(self):
        auth = {'kind': 'entra-user', 'authority': self.base, 'discovery': self.base, 'user': 'someone@example.com'}
        # made with no id, no name, no url: the tool gives the id and a name
        made = self.call('connection/create', auth=auth, secret={'password': 'right'})['data']
        self.assertRegex(made['id'], r'^[0-9a-z]{8,}$')
        self.assertRegex(made['name'], r'^Connection \d+$')
        self.assertEqual(made['secretState'], {'password': 'stored'})
        self.assertIn('not chosen yet', self.call('connection/test', id=made['id'])['message'])
        # the only environment the account sees is taken
        settled = self.call('connection/environment/list', id=made['id'])['data']
        self.assertEqual(settled['connection']['url'], 'https://org0a1b2c3d.api.crm5.dynamics.com')
        # several: none is taken, they are listed (by name) for a person to choose
        other = self.call('connection/create', auth=auth, secret={'password': 'right'})['data']
        Entra.instance_list = [{'Id': 'o2', 'EnvironmentId': 'e2', 'FriendlyName': 'Sandbox', 'ApiUrl': 'https://sandbox.api.crm5.dynamics.com'},
                               {'Id': 'o1', 'EnvironmentId': 'e1', 'FriendlyName': 'Cloud', 'ApiUrl': 'https://cloud.api.crm5.dynamics.com'}]
        try:
            listed = self.call('connection/environment/list', id=other['id'])['data']
        finally:
            Entra.instance_list = None
        self.assertEqual(listed['connection']['url'], '')
        self.assertEqual([one['name'] for one in listed['environmentList']], ['Cloud', 'Sandbox'])
        self.assertEqual(self.call('connection/update', id=other['id'], patch={'url': listed['environmentList'][0]['url']})['data']['url'], 'https://cloud.api.crm5.dynamics.com')
