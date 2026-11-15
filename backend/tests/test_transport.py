"""The transports answer in one shape: { code, message, data } and nothing else at the top level, also for
what no api answers: a method the server does not take, a request it cannot read, parameters that are
no object (doc/dmt_impl_api.md#transports)."""
from __future__ import annotations

import http.client
import io
import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer

from dmt.api.registry import api_call
from dmt.api.transport import _HttpHandler, stdio_serve

ENVELOPE_KEY_SET = {'code', 'message', 'data'}


def envelope_check(test: unittest.TestCase, answer) -> None:
    test.assertIsInstance(answer, dict)
    test.assertTrue(set(answer) <= ENVELOPE_KEY_SET, f'keys beside code / message / data: {sorted(answer)}')
    test.assertIsInstance(answer['code'], int)
    test.assertNotIsInstance(answer['code'], bool)


class TestRegistryEnvelope(unittest.TestCase):
    def test_every_call_is_answered_in_the_envelope(self):
        for name, param in (('no/such/api', {}), ('api/list', ['not', 'an', 'object']), ('api/list', 'text'),
                            ('api/list', {'project': 7}), ('api/list', {'nonsense': 1}), ('api/list', {})):
            answer = api_call(name, param)
            envelope_check(self, answer)
        self.assertEqual(api_call('api/list', {})['code'], 0)
        self.assertLess(api_call('api/list', ['x'])['code'], 0)
        self.assertLess(api_call('api/list', {'project': 7})['code'], 0)


class TestHttpEnvelope(unittest.TestCase):
    def setUp(self):
        handler = type('Handler', (_HttpHandler,), {'token': None, 'project_root': None})
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, method, path, body=None, header_map=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_address[1], timeout=10)
        try:
            connection.request(method, path, body=body, headers=header_map or {})
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def test_every_answer_is_the_envelope(self):
        case_list = [
            ('GET', '/health', None, 200),
            ('GET', '/nowhere', None, 404),
            ('POST', '/nowhere', b'{}', 404),
            ('POST', '/api/no/such/api', b'{}', 200),
            ('POST', '/api/api/list', b'{not json', 400),
            ('POST', '/api/api/list', b'[1, 2]', 400),
            ('POST', '/api/api/list', b'{}', 200),
            ('PUT', '/api/api/list', b'{}', 405),
            ('DELETE', '/api/api/list', None, 405),
            ('PATCH', '/health', b'{}', 405),
        ]
        for method, path, body, status_expected in case_list:
            status, raw = self.request(method, path, body, {'Content-Type': 'application/json'} if body else None)
            self.assertEqual(status, status_expected, f'{method} {path}')
            envelope_check(self, json.loads(raw))

    def test_a_preflight_has_no_body(self):
        status, raw = self.request('OPTIONS', '/api/api/list')
        self.assertEqual((status, raw), (204, b''))

    def test_a_method_the_server_does_not_know_is_answered_in_the_envelope(self):
        status, raw = self.request('BREW', '/health')
        self.assertEqual(status, 501)
        envelope_check(self, json.loads(raw))


class TestStdioEnvelope(unittest.TestCase):
    def test_a_line_out_names_its_call_and_carries_the_envelope(self):
        stdin, stdout = sys.stdin, sys.stdout
        sys.stdin = io.StringIO('\n'.join([
            json.dumps({'id': 1, 'name': 'api/list', 'param': {}}),
            json.dumps({'id': 2, 'name': 'no/such/api'}),
            json.dumps({'id': 3, 'name': 'api/list', 'param': ['x']}),
            'not json',
            '[1, 2]',
        ]) + '\n')
        sys.stdout = out = io.StringIO()
        try:
            stdio_serve()
            # the calls are answered on threads of their own
            for thread in threading.enumerate():
                if thread is not threading.current_thread() and thread.daemon and thread.name.startswith('Thread'):
                    thread.join(timeout=10)
        finally:
            sys.stdin, sys.stdout = stdin, stdout
        line_list = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(line_list), 5)
        for line in line_list:
            self.assertEqual(set(line), {'id', 'answer'})
            envelope_check(self, line['answer'])
        code_by_id = {line['id']: line['answer']['code'] for line in line_list if line['id'] is not None}
        self.assertEqual(code_by_id[1], 0)
        self.assertLess(code_by_id[2], 0)
        self.assertLess(code_by_id[3], 0)
        self.assertEqual(sum(1 for line in line_list if line['id'] is None), 2)


if __name__ == '__main__':
    unittest.main()
