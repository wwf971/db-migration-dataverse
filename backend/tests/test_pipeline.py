"""The whole of it on the example: plan, execution (paused, killed, resumed), verification, the driver
webapi against the mock, the apis over http."""
from __future__ import annotations

import collections
import json
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
import urllib.request

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.execution.execution import Execution, execution_create
from dmt.execution.runner import execution_run
from dmt.local.mock_webapi import MockServer
from dmt.local.store import LocalDataverse
from dmt.plan.derive import plan_derive
from dmt.plan.store import plan_save
from dmt.run.instance import STATUS_COMPLETED, STATUS_INTERRUPTED, STATUS_PAUSED
from dmt.verification.verification import Verification, verification_create

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEAD_LETTER_EXPECTED = {'load.new_memberbasic--new_member': 1, 'load.new_property--new_estate': 1, 'load.new_unit--new_room': 2,
                        'load.new_systemuser_new_area--new_systemuser_new_area': 3}


def plan_make(example: ExampleProject, option=None, source: str = 'legacy', target: str = 'cloud') -> dict:
    plan = plan_derive(example.project, source, target, option=option)
    return plan_save(example.project, plan)


class TestPlan(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=30)

    def tearDown(self):
        self.example.close()

    def test_plan_resolves_the_example(self):
        plan = plan_make(self.example)
        self.assertTrue(plan['isExecutable'], [p for p in plan['problemList'] if p['level'] == 'error'])
        by_pair = {table['pair']: table for table in plan['tableList']}
        self.assertEqual(by_pair['systemuser--systemuser']['write'], 'none')
        self.assertEqual(by_pair['new_propertymaster--new_propertymaster']['write'], 'create-missing')
        self.assertEqual(by_pair['new_unit--new_room']['rank'], 3)
        room = {column['target']: column for column in by_pair['new_unit--new_room']['columnList']}
        self.assertEqual(room['new_estateid']['lookup']['strategy'], 'same-id')
        estate = {column['target']: column for column in by_pair['new_property--new_estate']['columnList']}
        self.assertEqual(estate['new_propertymasterid']['lookup']['strategy'], 'idmap')
        self.assertIn('overriddencreatedon', estate)
        self.assertEqual(estate['new_source']['value'], 'Legacy')

    def test_illustration_type_warns_and_errors(self):
        """the illustration's items, unchanged, are not executable: a default without a value, a table found by columns naming none"""
        from dmt.example.build import illustration_item_list
        from tests.fixture import object_write
        object_id = object_write(self.example.project.doc_dir, illustration_item_list(), type_id='db-migration.project')
        self.example.project.update({'schema': {'object': f'frontend:{object_id}', 'category': 'example'}})
        plan = plan_derive(self.example.project, 'legacy', 'cloud')
        self.assertFalse(plan['isExecutable'])
        message = ' '.join(p['message'] for p in plan['problemList'])
        self.assertIn('made for illustration', message)
        self.assertIn('names them: matchColumnList', message)
        self.assertIn('a default names its value', message)


class TestExecution(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=60)

    def tearDown(self):
        self.example.close()

    def _dead_letter_by_step(self, execution: Execution) -> dict:
        return dict(collections.Counter(row['stepId'] for row in execution.dlq()))

    def test_scope_pause_and_resume(self):
        plan = plan_make(self.example)
        execution = Execution(self.example.project, execution_create(self.example.project, plan['id'])['id'])
        result = execution_run(execution, {'untilPhase': 'extract'})
        self.assertEqual(result['reason'], 'scope')
        self.assertEqual(execution.state().status, STATUS_PAUSED)
        state = execution.state()
        self.assertTrue(all(state.step(s['id'])['status'] == 'done' for s in execution.step_list() if s['phase'] in ('prepare', 'extract')))
        self.assertTrue(all(state.step(s['id'])['status'] == 'pending' for s in execution.step_list() if s['phase'] == 'load'))
        # a pause asked while it runs: the tasks in flight finish, the run ends paused
        event_seen = []

        def on_event(event):
            event_seen.append(event['type'])
            if event['type'] == 'step-start' and event['stepId'].startswith('load.'):
                execution.instance.control_request('pause', 'test')
        result = execution_run(execution, {}, on_event=on_event)
        self.assertEqual(result['reason'], 'paused')
        self.assertIn('run-pause-request', event_seen)
        result = execution_run(execution, {})
        self.assertEqual(result['reason'], 'completed')
        self.assertEqual(execution.state().status, STATUS_COMPLETED)
        self.assertEqual(self._dead_letter_by_step(execution), DEAD_LETTER_EXPECTED)
        self.assertTrue(os.path.isfile(os.path.join(execution.dir, 'report.yaml')))

    def test_plan_copy_is_locked(self):
        plan = plan_make(self.example)
        execution = Execution(self.example.project, execution_create(self.example.project, plan['id'])['id'])
        os.chmod(execution.plan_file, 0o644)
        with open(execution.plan_file, 'a') as f:
            f.write('\nnote: changed by hand\n')
        with self.assertRaises(Exception) as caught:
            execution.plan()
        self.assertIn('changed since it was made', str(caught.exception))

    def test_killed_run_resumes_without_duplicates(self):
        """the target behind the mock web api, slowed down so a kill lands in the middle of the loads"""
        target = LocalDataverse(self.example.project.path('local-db', 'cloud'))
        source = LocalDataverse(self.example.project.path('local-db', 'legacy'))
        server_target = MockServer(target, option={'latencyMs': 30, 'throttleEvery': 13, 'retryAfterSec': 0.2}).start()
        server_source = MockServer(source, option={'latencyMs': 5}).start()
        try:
            api = ApiContext(self.example.root)
            for side, server in (('legacy', server_source), ('cloud', server_target)):
                answer = api_call('connection/create', {'id': f'{side}-mock', 'method': 'webapi', 'url': server.url,
                                                        'option': {'requestPerBatch': 5, 'maxConcurrency': 4}}, api)
                self.assertEqual(answer['code'], 0, answer)
                # a database speaks one API system for good: the same data behind the Web API is a database of its own
                answer = api_call('database/create', {'id': f'{side}-web', 'api': 'webapi', 'schemaDb': side, 'connection': f'{side}-mock'}, api)
                self.assertEqual(answer['code'], 0, answer)
                self.assertEqual(api_call('database/action/run', {'id': f'{side}-web', 'action': 'scan-all'}, api)['code'], 0)
            plan = plan_make(self.example, option={'batchSize': 10, 'maxConcurrency': 3}, source='legacy-web', target='cloud-web')
            self.assertTrue(plan['isExecutable'], plan['problemList'])
            execution = Execution(self.example.project, execution_create(self.example.project, plan['id'])['id'])
            env = dict(os.environ, PYTHONPATH=BACKEND)
            process = subprocess.Popen([sys.executable, '-m', 'dmt', '--project', self.example.root, 'execution', 'run', execution.id],
                                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.time() + 60
            while time.time() < deadline:
                done = [e for e in execution.instance.event_list() if e.get('type') == 'task-done' and str(e.get('stepId')).startswith('load.')]
                if len(done) >= 6:
                    break
                time.sleep(0.05)
            process.send_signal(signal.SIGKILL)
            process.wait()
            self.assertEqual(execution.state().status, STATUS_INTERRUPTED)
            result = execution_run(execution, {})
            self.assertEqual(result['reason'], 'completed', result)
            event_list = execution.instance.event_list()
            self.assertIn('run-interrupted', [e['type'] for e in event_list])
            self.assertEqual(self._dead_letter_by_step(execution), DEAD_LETTER_EXPECTED)
            code_count = collections.Counter(row['new_code'] for row in target.row_all('new_propertymaster'))
            self.assertEqual(len(code_count), 20)
            self.assertEqual(max(code_count.values()), 1)
            self.assertEqual(target.count('new_estate'), 59)
            # and the verification agrees, row by row
            verification = Verification(execution, verification_create(execution)['id'])
            self.assertEqual(verification.run()['reason'], 'completed')
            report = verification.report()
            self.assertEqual(report['stat']['total'], report['stat']['matched'])
            throttled = sum(stat.get('throttled', 0) for e in event_list if e['type'] == 'run-end' for stat in (e.get('stat') or {}).values())
            self.assertGreater(throttled, 0)
        finally:
            server_target.stop()
            server_source.stop()


class TestHttp(unittest.TestCase):
    def test_api_over_http(self):
        from dmt.api.transport import _HttpHandler
        from http.server import ThreadingHTTPServer
        example = ExampleProject(row_count=10, is_snapshot=False)
        handler = type('Handler', (_HttpHandler,), {'token': 'secret-token', 'project_root': example.root})
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f'http://127.0.0.1:{server.server_address[1]}/api/database/list'

            def post(token):
                request = urllib.request.Request(url, data=b'{}', headers={'Content-Type': 'application/json', 'X-Dmt-Token': token})
                try:
                    with urllib.request.urlopen(request) as answer:
                        return json.loads(answer.read())
                except urllib.error.HTTPError as error:
                    return json.loads(error.read())
            self.assertEqual(post('wrong')['code'], -4)
            answer = post('secret-token')
            self.assertEqual(answer['code'], 0)
            self.assertEqual(sorted(one['id'] for one in answer['data']['databaseList']), ['cloud', 'legacy'])
        finally:
            server.shutdown()
            example.close()


if __name__ == '__main__':
    unittest.main()
