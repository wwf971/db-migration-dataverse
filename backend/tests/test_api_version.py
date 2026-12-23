"""The version of the Web API a connection asks its database in (doc/dmt_impl_connection.md#the-version-of-the-web-api):
a database that does not answer the one a connection says is asked the others, and the one it answers is said with
the refusal."""
from __future__ import annotations

import json
import re
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dmt.api.registry import ApiContext, api_call

from tests.fixture import ExampleProject


class OnPremises(BaseHTTPRequestHandler):
    """a database on premises: it answers the versions of the Web API up to 9.1, and is no path of a later one"""
    seen = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        found = re.match(r'^/org/api/data/v(\d+\.\d+)/(\w+)', self.path)
        OnPremises.seen.append(self.path)
        if not found or float(found.group(1)) > 9.1:
            status, body = 404, {'error': {'code': '0x8006088a', 'message': 'Resource not found for the segment'}}
        elif found.group(2) == 'WhoAmI':
            status, body = 200, {'UserId': 'u-1', 'OrganizationId': 'o-1', 'BusinessUnitId': 'b-1'}
        else:
            status, body = 200, {'Version': '9.1.0000.21'}
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class TestApiVersion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = ExampleProject(row_count=2)
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), OnPremises)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.server.server_address[1]}/org'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.example.close()

    def call(self, name, **param):
        return api_call(name, param, ApiContext(self.example.project.root))

    def test_a_test_that_fails_says_the_version_the_database_answers(self):
        made = self.call('connection/create', id='onprem', url=self.base, auth={'kind': 'none'})
        self.assertEqual((made['code'], made['data']['apiVersion']), (0, '9.2'), made['message'])
        # 9.2 is no path of this database: the others are asked, the newest first, and the one it answers is said
        refused = self.call('connection/test', id='onprem')
        self.assertNotEqual(refused['code'], 0)
        self.assertIn('Its database answers version 9.1 of the Web API, not 9.2: set the Api version of the connection to 9.1', refused['message'])
        # said in its connection, it answers
        self.assertEqual(self.call('connection/update', id='onprem', patch={'apiVersion': '9.1'})['code'], 0)
        answered = self.call('connection/test', id='onprem')
        self.assertEqual((answered['code'], answered['data']['userId'], answered['data']['version']), (0, 'u-1', '9.1.0000.21'), answered['message'])
        # one made saying its version: nothing else is asked
        OnPremises.seen.clear()
        self.assertEqual(self.call('connection/create', id='earlier', url=self.base, apiVersion='9.0', auth={'kind': 'none'})['code'], 0)
        self.assertEqual(self.call('connection/test', id='earlier')['code'], 0)
        self.assertTrue(all('/v9.0/' in path for path in OnPremises.seen), OnPremises.seen)

    def test_a_database_that_answers_no_version_is_said_as_it_was(self):
        made = self.call('connection/create', id='nowhere', url=self.base.replace('/org', '/other'), auth={'kind': 'none'})
        self.assertEqual(made['code'], 0, made['message'])
        refused = self.call('connection/test', id='nowhere')
        self.assertNotEqual(refused['code'], 0)
        self.assertNotIn('Its database answers version', refused['message'])


if __name__ == '__main__':
    unittest.main()
