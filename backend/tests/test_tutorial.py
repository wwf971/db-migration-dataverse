"""The tutorial of the tool (doc/dmt_impl_tutorial.md): a doc page outside it, found at the first place of
tutorial.sourceList that answers, a static build served at /tutorial/; when none answers, said with what
was tried, never an error."""
from __future__ import annotations

import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from dmt.api.registry import api_call
from dmt.api.transport import _HttpHandler
from dmt.core.config import config_update


class TestTutorial(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='dmt-tutorial-test-')
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        env = patch.dict(os.environ, {'DMT_DATA_DIR': os.path.join(self.root, 'data')})
        env.start()
        self.addCleanup(env.stop)
        # a static build: its index.html and a module beside it, and a file outside it
        self.build = os.path.join(self.root, 'build')
        os.makedirs(os.path.join(self.build, 'assets'))
        with open(os.path.join(self.build, 'index.html'), 'w', encoding='utf-8') as stream:
            stream.write('<!doctype html><title>tutorial</title>')
        with open(os.path.join(self.build, 'assets', 'page.js'), 'w', encoding='utf-8') as stream:
            stream.write('export const a = 1;')
        with open(os.path.join(self.root, 'secret.txt'), 'w', encoding='utf-8') as stream:
            stream.write('not served')
        # a port nothing listens on: refused at once
        probe = ThreadingHTTPServer(('127.0.0.1', 0), _HttpHandler)
        self.url_dead = f'http://127.0.0.1:{probe.server_address[1]}'
        probe.server_close()

    def sources_set(self, source_list, portal='tutorial'):
        answer = api_call('config/update', {'patch': {'tutorial': {'sourceList': source_list, 'portal': portal}}})
        self.assertEqual(answer['code'], 0, answer['message'])

    def test_the_first_place_that_answers_and_what_was_tried_before_it(self):
        self.sources_set([self.url_dead, os.path.join(self.root, 'missing'), self.build])
        out = api_call('tutorial/find')
        self.assertEqual(out['code'], 0, out['message'])
        data = out['data']
        self.assertTrue(data['isFound'])
        self.assertEqual(data['found']['kind'], 'build')
        self.assertEqual(data['found']['path'], '/tutorial/index.html')
        self.assertEqual(data['portal'], 'tutorial')
        self.assertEqual([one['kind'] for one in data['triedList']], ['url', 'build'])
        self.assertIn('nothing answers', data['triedList'][0]['why'])
        self.assertEqual(data['triedList'][1]['why'], 'no such folder')

    def test_none_answers_is_said_not_an_error(self):
        self.sources_set([self.url_dead, os.path.join(self.root, 'secret.txt').replace('.txt', '.html')])
        out = api_call('tutorial/find')
        self.assertEqual(out['code'], 0)
        self.assertFalse(out['data']['isFound'])
        self.assertIsNone(out['data']['found'])
        self.assertEqual(len(out['data']['triedList']), 2)
        self.assertEqual(out['data']['triedList'][1]['kind'], 'file')

    def test_wrong_settings_are_refused(self):
        for patch_value in ({'sourceList': [''],}, {'sourceList': 'x'}, {'portal': 3}):
            with self.subTest(patch_value=patch_value):
                self.assertEqual(api_call('config/update', {'patch': {'tutorial': patch_value}})['code'], -1)

    def test_the_static_build_is_served_and_nothing_outside_it(self):
        self.sources_set([self.build])
        handler = type('Handler', (_HttpHandler,), {'token': 'a-token', 'project_root': None})
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def get(path):
            connection = http.client.HTTPConnection('127.0.0.1', server.server_address[1], timeout=10)
            try:
                connection.request('GET', path)
                answer = connection.getresponse()
                return answer.status, answer.getheader('Content-Type'), answer.read()
            finally:
                connection.close()

        # no token is asked: a frame opens it
        status, media, body = get('/tutorial/index.html?portal=tutorial')
        self.assertEqual((status, media), (200, 'text/html; charset=utf-8'))
        self.assertIn(b'tutorial', body)
        self.assertEqual(get('/tutorial/')[0], 200)
        self.assertEqual(get('/tutorial/assets/page.js')[1], 'text/javascript; charset=utf-8')
        for path in ('/tutorial/../secret.txt', '/tutorial/%2e%2e/secret.txt', '/tutorial/assets/../../secret.txt', '/tutorial/nothing.js'):
            with self.subTest(path=path):
                status, media, body = get(path)
                self.assertEqual(status, 404)
                self.assertEqual(json.loads(body)['code'], -2)


if __name__ == '__main__':
    unittest.main()
