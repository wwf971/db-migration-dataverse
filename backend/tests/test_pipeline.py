"""The migration on the example (doc/dmt_core_mig_plan.md, dmt_core_mig_exec.md): a migration plan made
from two databases (its tables copied into it, its maps proposed), compiled whenever it is read, executions
freezing it and run, paused, killed and resumed, a record never overwritten; the driver webapi against the
mock; the apis over http. What a plan depends on and its versions: tests/test_mig_plan.py; a report as a
file: tests/test_mig_report.py."""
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
from dmt.mig.mig_exec import MigExec, exec_create, key_frozen
from dmt.mig.mig_plan import MigPlan, plan_create, plan_get, plan_map_add, plan_save, plan_update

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
    return {row['key']: {key: row[key] for key in ('created', 'same', 'conflict', 'failed')} for row in one.report()['tableList']
            if any(row[key] for key in ('created', 'same', 'conflict', 'failed'))}


class TestMade(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=30)

    def tearDown(self):
        self.example.close()

    def test_made_from_two_databases_its_tables_copied_and_its_maps_proposed(self):
        made = plan_create(self.example.project, 'legacy', 'cloud', table_list=['new_area', 'new_memberbasic'])
        self.assertEqual([(one['id'], one['database']) for one in made['paramList']], [('source', 'legacy'), ('target', 'cloud')])
        self.assertEqual(made['version']['number'], 1)
        # the tables it works on are its own, copied once from the databases as read, said where from
        table = {(one['param'], one['logical']): one for one in made['tableList']}
        self.assertEqual(sorted(table), [('source', 'new_area'), ('source', 'new_memberbasic'), ('target', 'new_area')])
        self.assertEqual(table[('source', 'new_area')]['from']['kind'], 'reading')
        self.assertEqual(table[('source', 'new_area')]['from']['database'], 'legacy')
        by = {one['id']: one for one in made['tableMapList']}
        # proposed from the names: same name and type is copied, the platform's columns skipped, the rest undecided
        process = {entry.get('source'): entry['process'] for entry in by['new_memberbasic']['columnList']}
        self.assertEqual(process['createdby'], 'skip')
        self.assertEqual(process['new_town'], 'undecided')
        # new_member has another name in Cloud: no target yet, said, not migrated
        self.assertNotIn('target', by['new_memberbasic'])
        self.assertEqual(by['new_memberbasic']['state'], 'undecided')
        self.assertTrue(any(one['level'] == 'warning' and 'no target table' in one['message'] for one in made['problemList']))
        area = {entry.get('source'): entry for entry in by['new_area']['columnList']}
        self.assertEqual((area['new_name']['process'], area['new_name']['target']), ('copy', 'new_name'))
        self.assertEqual(by['new_area']['state'], 'ready')
        # what it compiles to is computed when it is read: the area is migrated
        self.assertIn('migrate.new_area', {one['id'] for one in made['compiled']['groupList']})
        # a database is no source and no target: the same one is both of another plan
        other = plan_create(self.example.project, 'cloud', 'cloud', table_list=['new_area'])
        self.assertEqual(other['source']['database'], other['target']['database'])

    def test_maps_added_for_tables_of_the_source(self):
        pid = plan_create(self.example.project, 'legacy', 'cloud', table_list=['new_area'])['id']
        added = plan_map_add(self.example.project, pid, {'tableList': ['new_unit']})
        self.assertEqual(added['addedList'], ['new_unit'])
        self.assertEqual(sorted(one['id'] for one in added['tableMapList']), ['new_area', 'new_unit'])
        self.assertTrue(added['version']['isDirty'])

    def test_the_example_resolves_clean(self):
        plan = plan_get(self.example.project, self.example.plan_make())
        self.assertEqual([one for one in plan['problemList'] if one['level'] == 'error'], [])
        self.assertTrue(plan['isRunnable'], plan['runnableWhy'])
        self.assertEqual(plan['version']['number'], 2)


class TestCompiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = ExampleProject(row_count=30)
        cls.pid = cls.example.plan_make({'rangeCount': 4})

    @classmethod
    def tearDownClass(cls):
        cls.example.close()

    def test_operator_nodes_actions_groups_and_dependencies(self):
        plan = plan_update(self.example.project, self.pid, {'option': {'rangeCount': 4}, 'manualList': [{'id': 'tell', 'label': 'Tell the users', 'place': 'before'}]})
        self.assertTrue(plan['isRunnable'], plan['problemList'])
        compiled = plan['compiled']
        group = {one['id']: one for one in compiled['groupList']}
        self.assertEqual(len(group['migrate.new_memberbasic']['actionIdList']), 4)
        action = {one['id']: one for one in compiled['actionList']}
        member = action['migrate.new_memberbasic.0']
        self.assertEqual(member['operatorList'], ['read.new_memberbasic', 'convert.new_memberbasic', 'write.new_memberbasic'])
        # a master found by key is looked up through its id map, made after its own records
        self.assertIn('idmap-build.new_propertymaster', member['dependsOn'])
        self.assertIn('migrate.new_propertymaster', action['idmap-build.new_propertymaster']['dependsOn'])
        # the rooms after the properties they belong to; everything after the preflight and the manual step
        self.assertIn('migrate.new_property', action['migrate.new_unit.0']['dependsOn'])
        self.assertIn('manual-before', member['dependsOn'])
        self.assertIn('preflight', member['dependsOn'])
        self.assertTrue(action['preflight-account.target']['isPerRun'])
        operator = {one['id']: one for one in compiled['operatorList']}
        estate = {column['target']: column for column in operator['convert.new_property']['columnList']}
        self.assertEqual(estate['new_status']['stepList'][-1]['op'], 'map')
        self.assertEqual(estate['new_source']['stepList'], [{'op': 'const', 'value': 'Legacy'}])
        self.assertEqual(estate['new_propertymasterid']['lookup']['strategy'], 'idmap')
        self.assertEqual(estate['new_thirdareaid']['lookup']['strategy'], 'same-id')
        self.assertIn('overriddencreatedon', estate)
        # the N:N relationship the intersect table was copied with: written as associations
        self.assertEqual(len(group['associate.new_systemuser_new_area']['actionIdList']), 4)

    def test_an_option_changed_compiles_again_nothing_derived(self):
        plan = plan_update(self.example.project, self.pid, {'option': {'rangeCount': 2}})
        self.assertEqual(len(next(one for one in plan['compiled']['groupList'] if one['id'] == 'migrate.new_area')['actionIdList']), 2)
        self.assertTrue(plan['version']['isDirty'])


class TestExec(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=50)
        self.plan = {'id': self.example.plan_make({'rangeCount': 4, 'pageSize': 7})}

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

    def test_the_plan_of_an_execution_is_frozen_into_a_resource_of_its_own(self):
        project = self.example.project
        one = MigExec(project, exec_create(project, self.plan['id'])['id'])
        # it says where it came from, and the version it came from is kept as it was
        self.assertEqual((one.data['from']['plan'], one.data['from']['versionNumber'], one.data['from']['isUnsaved']), (self.plan['id'], 2, False))
        self.assertTrue(MigPlan(project, self.plan['id']).version_info()['isLocked'])
        # the plan changed after: nothing of the execution changes; saving into the locked version is refused
        plan_update(project, self.plan['id'], {'option': {'pageSize': 3}})
        with self.assertRaises(Exception):
            plan_save(project, self.plan['id'])
        self.assertEqual(one.compiled()['option']['pageSize'], 7)
        # the graph has no edge from an execution to its plan
        graph = api_call('project/graph', {}, ApiContext(project.root))['data']
        self.assertFalse([edge for edge in graph['edgeList'] if edge['source'] == f'/mig-exec/{one.id}' and edge['target'].startswith('/mig-plan/')])
        # what it froze is never another plan
        frozen = project.workspace.data(key_frozen(one.id))
        frozen['compiled']['option']['pageSize'] = 1
        project.workspace.put('mig-plan-frozen', key_frozen(one.id), frozen, lang='json')
        with self.assertRaises(Exception) as caught:
            one.compiled()
        self.assertIn('changed since', str(caught.exception))

    def test_an_execution_made_by_an_earlier_version_is_said_so_and_never_run(self):
        project = self.example.project
        ctx = ApiContext(project.root)
        made = exec_create(project, self.plan['id'], 'before')
        # as an earlier version of the tool left it: it ran a version of a plan of the model before, and froze no {id}.frozen
        project.workspace.remove(key_frozen(made['id']))
        project.workspace.put('mig-exec', made['id'], {'name': 'before', 'note': '', 'binding': {}, 'plan': {'key': self.plan['id'], 'name': 'the plan', 'versionId': 'v1', 'hash': 'h'},
                                                      'timeCreated': made['timeCreated']}, note='made')
        answer = api_call('mig-exec/run', {'id': made['id'], 'isDetached': False}, ctx)
        self.assertEqual(answer['code'], -3, answer)
        self.assertIn('earlier version', answer['message'])
        self.assertNotIn('lost the plan', answer['message'])
        got = api_call('mig-exec/get', {'id': made['id']}, ctx)['data']
        self.assertEqual((got['name'], got['state'], got['isEarlierVersion']), ('before', 'before', True))
        self.assertIn('earlier version', got['problem'])
        listed = next(one for one in api_call('mig-exec/list', {}, ctx)['data']['execList'] if one['id'] == made['id'])
        self.assertTrue(listed['isEarlierVersion'])
        node = next(one for one in api_call('project/graph', {}, ctx)['data']['nodeList'] if one['path'] == f'/mig-exec/{made["id"]}')
        self.assertEqual(node['text'], 'made by an earlier version')
        # one of the current shape whose plan as frozen is gone has lost it, said so
        later = exec_create(project, self.plan['id'], 'later')
        project.workspace.remove(key_frozen(later['id']))
        answer = api_call('mig-exec/run', {'id': later['id'], 'isDetached': False}, ctx)
        self.assertIn('lost the plan it froze', answer['message'])
        self.assertNotIn('isEarlierVersion', api_call('mig-exec/get', {'id': later['id']}, ctx)['data'])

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
        done = [event for event in event_list if event['type'] == 'step-done' and event['stepId'] == 'preflight-account.target']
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
            pid = example.plan_make({'rangeCount': 2, 'pageSize': 4, 'maxConcurrency': 3}, source='legacy-web', target='cloud-web')
            plan = plan_get(example.project, pid)
            self.assertTrue(plan['isRunnable'], plan['problemList'])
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
