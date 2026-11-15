"""The migration on the example (doc/dmt_core_mig_schema.md, dmt_core_mig_plan.md, dmt_core_mig_exec.md):
a schema made from two databases and frozen, a plan derived from it, executions run, paused, killed and
resumed, a record never overwritten; the driver webapi against the mock; the apis over http."""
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

from tests.fixture import SOURCE_TABLE_LIST, ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.local.mock_webapi import MockServer
from dmt.local.store import LocalDataverse
from dmt.mig.mig_exec import MigExec, exec_create
from dmt.mig.mig_plan import plan_derive
from dmt.mig.mig_schema import MigSchema, schema_check, schema_create, schema_freeze, schema_table_add
from dmt.schema.database_object import DatabaseObject

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# what each table comes to on the example: a town too long, an empty required name and its two rooms,
# the areas of a user Cloud lacks; an area renamed in Cloud is a conflict, one the same
OUTCOME_EXPECTED = {'new_area': {'created': 8, 'same': 1, 'conflict': 1, 'failed': 0},
                    'new_memberbasic': {'created': 49, 'same': 0, 'conflict': 0, 'failed': 1},
                    'new_property': {'created': 49, 'same': 0, 'conflict': 0, 'failed': 1},
                    'new_propertymaster': {'created': 10, 'same': 10, 'conflict': 0, 'failed': 0},
                    'new_unit': {'created': 98, 'same': 0, 'conflict': 0, 'failed': 2},
                    'new_systemuser_new_area': {'created': 15, 'same': 0, 'conflict': 0, 'failed': 3}}


def exec_run_to_end(project, plan_id: str, name: str = '', binding=None) -> MigExec:
    one = MigExec(project, exec_create(project, plan_id, name, binding)['id'])
    for step in one.step_list():
        if step['kind'] == 'manual':
            one.manual_done(step['id'])
    result = one.run({})
    assert result['reason'] == 'completed', result
    return one


def count_by_table(one: MigExec) -> dict:
    return {row['table']: {key: row[key] for key in ('created', 'same', 'conflict', 'failed')} for row in one.report()['tableList']}


class TestSchema(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=30)

    def tearDown(self):
        self.example.close()

    def test_made_from_two_databases_the_readings_frozen_with_their_versions(self):
        made = schema_create(self.example.project, 'legacy', 'cloud', table_list=['new_area', 'new_memberbasic'])
        schema = MigSchema(self.example.project, made['id'])
        self.assertEqual(made['source']['database'], 'legacy')
        self.assertEqual(made['target']['database'], 'cloud')
        frozen = schema.frozen('source')
        canvas = DatabaseObject(self.example.project, 'legacy').canvas_summary_list()[0]
        head = next(one['versionId'] for one in DatabaseObject(self.example.project, 'legacy').item_version_list(f'canvas.{canvas["id"]}') if one['isHead'])
        self.assertIn({'item': f'legacy.canvas.{canvas["id"]}', 'versionId': head}, [{key: one[key] for key in ('item', 'versionId')} for one in frozen['readingList']])
        role = {one['logical']: one['role'] for one in frozen['tableList']}
        # the tables of concern, and what they look up, frozen as references
        self.assertEqual(role['new_memberbasic'], 'concern')
        self.assertEqual(role['new_propertymaster'], 'reference')
        # proposed from the names: same name and type is copied, the platform's columns skipped, the rest undecided
        table = schema.table_map('new_memberbasic')
        process = {entry.get('source'): entry['process'] for entry in table['columnList']}
        self.assertEqual(process['createdby'], 'skip')
        self.assertEqual(process['new_town'], 'undecided')
        self.assertNotIn('target', table)  # new_member has another name: not decided
        area = {entry.get('source'): entry for entry in schema.table_map('new_area')['columnList']}
        self.assertEqual((area['new_name']['process'], area['new_name']['target']), ('copy', 'new_name'))
        self.assertTrue(any(one['level'] == 'warning' and 'no target table' in one['message'] for one in schema_check(schema)))
        # a database is no source and no target: the same one is both of another schema
        other = schema_create(self.example.project, 'cloud', 'cloud', table_list=['new_area'])
        self.assertEqual(other['source']['database'], other['target']['database'])

    def test_tables_added_and_a_side_frozen_again(self):
        sid = schema_create(self.example.project, 'legacy', 'cloud', table_list=['new_area'])['id']
        added = schema_table_add(self.example.project, sid, ['new_unit'])
        self.assertEqual(added['addedList'], ['new_unit'])
        self.assertEqual(sorted(one['key'] for one in added['tableMapList']), ['new_area', 'new_unit'])
        again = schema_freeze(self.example.project, sid, 'source')
        self.assertEqual(again['changeCount'], 0)

    def test_the_maps_of_the_example_check_clean(self):
        sid = self.example.schema_make()
        problem = schema_check(MigSchema(self.example.project, sid))
        self.assertEqual([one for one in problem if one['level'] == 'error'], [])


class TestPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = ExampleProject(row_count=30)
        cls.sid = cls.example.schema_make()

    @classmethod
    def tearDownClass(cls):
        cls.example.close()

    def test_operator_nodes_actions_groups_and_dependencies(self):
        plan = plan_derive(self.example.project, self.sid, option={'rangeCount': 4, 'manualList': [{'id': 'tell', 'label': 'Tell the users', 'place': 'before'}]})
        self.assertTrue(plan['isExecutable'], plan['problemList'])
        group = {one['id']: one for one in plan['groupList']}
        self.assertEqual(len(group['migrate.new_memberbasic']['actionIdList']), 4)
        action = {one['id']: one for one in plan['actionList']}
        member = action['migrate.new_memberbasic.0']
        self.assertEqual(member['operatorList'], ['read.new_memberbasic', 'convert.new_memberbasic', 'write.new_memberbasic'])
        # a master found by key is looked up through its id map, made after its own records
        self.assertIn('idmap-build.new_propertymaster', member['dependsOn'])
        self.assertIn('migrate.new_propertymaster', action['idmap-build.new_propertymaster']['dependsOn'])
        # the rooms after the properties they belong to; everything after the checks and the manual action
        self.assertIn('migrate.new_property', action['migrate.new_unit.0']['dependsOn'])
        self.assertIn('manual-before', member['dependsOn'])
        self.assertTrue(action['check-account.target']['isPerRun'])
        operator = {one['id']: one for one in plan['operatorList']}
        estate = {column['target']: column for column in operator['convert.new_property']['columnList']}
        self.assertEqual(estate['new_status']['stepList'][-1]['op'], 'map')
        self.assertEqual(estate['new_source']['stepList'], [{'op': 'const', 'value': 'Legacy'}])
        self.assertEqual(estate['new_propertymasterid']['lookup']['strategy'], 'idmap')
        self.assertEqual(estate['new_thirdareaid']['lookup']['strategy'], 'same-id')
        self.assertIn('overriddencreatedon', estate)

    def test_derived_again_into_the_same_plan_is_a_new_version(self):
        plan = plan_derive(self.example.project, self.sid, 'versions')
        again = plan_derive(self.example.project, self.sid, option={'rangeCount': 2}, plan_id=plan['id'])
        self.assertEqual(again['id'], plan['id'])
        self.assertEqual(len(again['versionList']), 2)
        self.assertEqual(len(next(one for one in again['groupList'] if one['id'] == 'migrate.new_area')['actionIdList']), 2)


class TestExec(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=50)
        self.sid = self.example.schema_make()
        self.plan = plan_derive(self.example.project, self.sid, option={'rangeCount': 4, 'pageSize': 7})

    def tearDown(self):
        self.example.close()

    def test_every_record_accounted_for_and_a_second_execution_finds_them_the_same(self):
        first = exec_run_to_end(self.example.project, self.plan['id'])
        self.assertEqual(first.state_of()['state'], 'exited')
        self.assertEqual(count_by_table(first), OUTCOME_EXPECTED)
        conflict = first.outcome_list(outcome='conflict')['outcomeList']
        self.assertEqual(conflict[0]['diff'][0]['column'], 'new_name')
        target = LocalDataverse(self.example.project.path('local-db', 'cloud'))
        renamed = next(row for row in target.row_all('new_area') if '改称' in (row.get('new_name') or ''))
        self.assertTrue(renamed)  # never overwritten
        second = exec_run_to_end(self.example.project, self.plan['id'], 'again')
        count = count_by_table(second)
        self.assertEqual(sum(one['created'] for one in count.values()), 0)
        self.assertEqual(count['new_memberbasic']['same'], 49)
        self.assertEqual(count['new_area']['conflict'], 1)

    def test_the_plan_of_an_execution_is_frozen(self):
        one = MigExec(self.example.project, exec_create(self.example.project, self.plan['id'])['id'])
        os.chmod(one.plan_file, 0o644)
        with open(one.plan_file, 'r+') as f:
            data = json.load(f)
            data['option']['pageSize'] = 1
            f.seek(0)
            json.dump(data, f)
            f.truncate()
        with self.assertRaises(Exception) as caught:
            one.plan()
        self.assertIn('changed since it was made', str(caught.exception))

    def test_paused_in_the_middle_goes_on_from_its_checkpoint_and_exits(self):
        one = MigExec(self.example.project, exec_create(self.example.project, self.plan['id'])['id'])
        self.assertEqual(one.state_of()['state'], 'before')
        result = one.run({'stepLimit': 16})
        self.assertEqual(result['reason'], 'scope')
        self.assertEqual(one.state_of()['state'], 'paused')
        self.assertEqual(one.run({})['reason'], 'completed')
        self.assertEqual(count_by_table(one), OUTCOME_EXPECTED)
        with self.assertRaises(Exception):
            one.run({})

    def test_accounts_bound_again_are_checked_again_by_the_next_run(self):
        from dmt.core.resource import PoolStore
        pool = PoolStore(self.example.project).create({'name': 'accounts', 'database': 'cloud', 'connectionList': ['cloud-local']})
        one = MigExec(self.example.project, exec_create(self.example.project, self.plan['id'])['id'])
        one.run({'stepLimit': 12})
        one.bind({'target': {'pool': pool['id']}})
        self.assertEqual(one.run({})['reason'], 'completed')
        event_list = one.instance.event_list()
        self.assertIn('step-reopen', [event['type'] for event in event_list])
        start = [event for event in event_list if event['type'] == 'run-start']
        self.assertEqual(start[-1]['binding'], {'target': {'pool': pool['id']}})
        done = [event for event in event_list if event['type'] == 'step-done' and event['stepId'] == 'check-account.target']
        self.assertEqual(len(done), 2)

    def test_ended_by_a_person(self):
        one = MigExec(self.example.project, exec_create(self.example.project, self.plan['id'])['id'])
        one.run({'stepLimit': 5})
        one.exit('not now')
        self.assertEqual(one.state_of(), {'state': 'exited', 'reason': 'ended', 'detail': 'not now'})
        with self.assertRaises(Exception):
            one.run({})


class TestKilled(unittest.TestCase):
    def test_a_killed_run_resumes_without_duplicates(self):
        """the target behind the mock web api, slowed down so a kill lands in the middle of the records"""
        example = ExampleProject(row_count=50, is_snapshot=False)
        target = LocalDataverse(example.project.path('local-db', 'cloud'))
        source = LocalDataverse(example.project.path('local-db', 'legacy'))
        server_target = MockServer(target, option={'latencyMs': 25, 'throttleEvery': 13, 'retryAfterSec': 0.2}).start()
        server_source = MockServer(source, option={'latencyMs': 5}).start()
        try:
            api = ApiContext(example.root)
            for side, server in (('legacy', server_source), ('cloud', server_target)):
                answer = api_call('connection/create', {'id': f'{side}-mock', 'method': 'webapi', 'url': server.url,
                                                        'option': {'requestPerBatch': 5, 'maxConcurrency': 4}}, api)
                self.assertEqual(answer['code'], 0, answer)
                answer = api_call('database/create', {'id': f'{side}-web', 'api': 'webapi', 'connection': f'{side}-mock'}, api)
                self.assertEqual(answer['code'], 0, answer)
                self.assertEqual(api_call('database/action/run', {'id': f'{side}-web', 'action': 'scan-all'}, api)['code'], 0)
            from dmt.example.build import example_schema_decide
            sid = schema_create(example.project, 'legacy-web', 'cloud-web', table_list=SOURCE_TABLE_LIST)['id']
            example_schema_decide(example.project, sid)
            plan = plan_derive(example.project, sid, option={'rangeCount': 2, 'pageSize': 4, 'maxConcurrency': 3})
            self.assertTrue(plan['isExecutable'], plan['problemList'])
            one = MigExec(example.project, exec_create(example.project, plan['id'])['id'])
            env = dict(os.environ, PYTHONPATH=BACKEND)
            process = subprocess.Popen([sys.executable, '-m', 'dmt', '--project', example.root, 'mig-exec', 'run', one.id],
                                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.time() + 90
            while time.time() < deadline:
                done = [e for e in one.instance.event_list() if e.get('type') == 'task-checkpoint' and str(e.get('stepId')).startswith('migrate.new_memberbasic')]
                if len(done) >= 3:
                    break
                time.sleep(0.05)
            process.send_signal(signal.SIGKILL)
            process.wait()
            self.assertEqual(one.state_of()['reason'], 'crash')
            result = one.run({})
            self.assertEqual(result['reason'], 'completed', result)
            self.assertIn('run-interrupted', [e['type'] for e in one.instance.event_list()])
            count = count_by_table(one)
            for table, expected in (('new_memberbasic', 50), ('new_property', 50), ('new_unit', 100), ('new_propertymaster', 20)):
                self.assertEqual(sum(count[table].values()), expected, (table, count[table]))
            code_count = collections.Counter(row['new_code'] for row in target.row_all('new_propertymaster'))
            self.assertEqual(len(code_count), 20)
            self.assertEqual(max(code_count.values()), 1)
            self.assertEqual(target.count('new_estate'), 49)
            self.assertEqual(target.count('new_member'), 49)
            throttled = sum(stat.get('throttled', 0) for e in one.instance.event_list() if e['type'] == 'run-end' for stat in (e.get('stat') or {}).values())
            self.assertGreater(throttled, 0)
        finally:
            server_target.stop()
            server_source.stop()
            example.close()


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
