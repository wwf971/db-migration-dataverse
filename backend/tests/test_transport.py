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


class TestRustServe(unittest.TestCase):
    """the Rust dmt serve (rust-backend, doc/dmt_impl_rust.md#passing-on) answers as python's does, passing
    what it does not answer to a python dmt serve it started, which is one window with it in the data folder"""

    def setUp(self):
        import os
        import secrets
        import subprocess
        import tempfile
        from tests.backend_http import BACKEND_DIR, skip_unless_built
        exe = skip_unless_built(self)
        self.data_dir = tempfile.mkdtemp(prefix='dmt-rust-serve-')
        self.token = secrets.token_hex(8)
        env = dict(os.environ, DMT_DATA_DIR=self.data_dir, DMT_PYTHON=sys.executable, DMT_BACKEND_DIR=BACKEND_DIR)
        self.process = subprocess.Popen([exe, 'serve', '--port', '0', '--token', self.token], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.event_list = []
        for line in self.process.stdout:
            self.event_list.append(json.loads(line))
            if self.event_list[-1]['event'] == 'ready':
                break
        self.port = self.event_list[-1]['port']

    def tearDown(self):
        import shutil
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        self.process.stdout.close()
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def request(self, method, path, body=None, header_map=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        try:
            connection.request(method, path, body=body, headers=header_map or {})
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def test_it_says_what_the_start_does_then_that_it_is_ready(self):
        self.assertEqual([event['event'] for event in self.event_list][-1], 'ready')
        self.assertIn('status', [event['event'] for event in self.event_list])
        self.assertTrue(self.event_list[-1]['url'].startswith('http://127.0.0.1:'))

    def test_every_answer_is_the_envelope_as_python_answers_it(self):
        token = {'X-Dmt-Token': self.token}
        case_list = [
            ('GET', '/health', None, {}, 200),
            ('GET', '/nowhere', None, {}, 404),
            ('POST', '/nowhere', b'{}', token, 404),
            ('POST', '/api/api/list', b'{}', {}, 401),
            ('POST', '/api/no/such/api', b'{}', token, 200),
            ('POST', '/api/api/list', b'{not json', token, 400),
            ('POST', '/api/api/list', b'[1, 2]', token, 400),
            ('POST', '/api/api/list', b'{}', token, 200),
            ('PUT', '/api/api/list', b'{}', token, 405),
            ('DELETE', '/api/api/list', None, token, 405),
            ('PATCH', '/health', b'{}', token, 405),
            ('BREW', '/health', None, token, 501),
        ]
        for method, path, body, header_map, status_expected in case_list:
            status, raw = self.request(method, path, body, dict(header_map, **({'Content-Type': 'application/json'} if body else {})))
            self.assertEqual(status, status_expected, f'{method} {path}')
            envelope_check(self, json.loads(raw))
        status, raw = self.request('POST', '/api/api/list', b'{}', token)
        self.assertEqual(json.loads(raw)['data'], api_call('api/list', {})['data'])
        self.assertEqual(self.request('OPTIONS', '/api/api/list'), (204, b''))

    def test_the_two_processes_are_one_window_and_python_ends_with_it(self):
        import os
        import subprocess
        import time
        from dmt.util.process import pid_alive
        token = {'X-Dmt-Token': self.token}
        status, raw = self.request('POST', '/api/instance/state', json.dumps({'target': 't', 'name': 'T'}).encode(), token)
        state = json.loads(raw)['data']
        # the Rust backend registers the window and holds the lease; python takes its id, so a write of either asks the one lease
        self.assertTrue(state['isHolder'])
        self.assertEqual(state['id'].split('-')[0], str(self.process.pid))
        with open(os.path.join(self.data_dir, 'instance', state['id'] + '.json'), encoding='utf-8') as f:
            self.assertEqual({key: value for key, value in json.load(f).items() if key in ('pid', 'target', 'name', 'area')}, {'pid': self.process.pid, 'target': 't', 'name': 'T', 'area': 'data'})
        with open(os.path.join(self.data_dir, 'instance', 'lease.json'), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['id'], state['id'])
        self.assertEqual(sorted(os.listdir(os.path.join(self.data_dir, 'instance'))), sorted([state['id'] + '.json', 'lease.json']))
        python_pid = None
        if sys.platform != 'win32':
            line_list = subprocess.run(['ps', '-A', '-o', 'pid=,ppid=,command='], capture_output=True, text=True).stdout.splitlines()
            python_pid = next(int(line.split()[0]) for line in line_list if line.split()[1] == str(self.process.pid) and 'dmt serve' in line)
        self.process.kill()
        self.process.wait()
        # python sees it gone and ends
        deadline = time.time() + 10
        while python_pid and time.time() < deadline and pid_alive(python_pid):
            time.sleep(0.2)
        self.assertFalse(python_pid and pid_alive(python_pid))
        # its window turned stale: another taking the data folder takes the lease, and finds no other window
        from dmt.core.app_instance import AppInstance
        other = AppInstance(self.data_dir)
        other.start()
        try:
            again = other.state('data')
            self.assertEqual((again['isHolder'], again['otherList']), (True, []))
            self.assertFalse(os.path.exists(os.path.join(self.data_dir, 'instance', state['id'] + '.json')))
        finally:
            other.stop()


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
