"""A database reached by several connections, connection pools, an execution working through one."""
from __future__ import annotations

import threading
import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.core.resource import DatabaseStore
from dmt.driver.pool import DriverPool
from dmt.execution.execution import Execution
from dmt.plan.derive import plan_derive
from dmt.plan.store import plan_save


class Member:
    method = 'fake'
    option = {}

    def __init__(self, name):
        self.connection = {'id': name}
        self.seen = []

    def who_am_i(self):
        self.seen.append(threading.current_thread().name)
        return {'userId': self.connection['id']}


class TestPool(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = ExampleProject(row_count=40)
        cls.project = cls.example.project

    @classmethod
    def tearDownClass(cls):
        cls.example.close()

    def call(self, api_name, **param):
        answer = api_call(api_name, param, ApiContext(self.project.root))
        self.assertEqual(answer['code'], 0, answer['message'])
        return answer['data']

    def test_each_thread_works_through_one_connection_of_the_pool(self):
        member_list = [Member('a'), Member('b'), Member('c')]
        pool = DriverPool(member_list, 2)
        self.assertEqual(pool.worker_count, 6)
        answer = {}

        def work(index):
            answer[index] = [pool.who_am_i()['userId'] for _ in range(5)]

        thread_list = [threading.Thread(target=work, args=(index,)) for index in range(6)]
        for thread in thread_list:
            thread.start()
        for thread in thread_list:
            thread.join()
        # a thread keeps its connection; the threads are spread over all of them, two to each
        self.assertTrue(all(len(set(seen)) == 1 for seen in answer.values()))
        self.assertEqual(sorted(seen[0] for seen in answer.values()), ['a', 'a', 'b', 'b', 'c', 'c'])

    def test_a_database_is_reached_by_several_connections_the_first_by_default(self):
        made = [self.call('connection/create', method='local', url='./local-db/cloud', name=f'account {index}')['id'] for index in (1, 2)]
        database = self.call('database/connection/add', id='cloud', connectionList=made)
        self.assertEqual(database['connectionList'], ['cloud-local', *made])
        self.assertEqual(database['connection'], 'cloud-local')
        # binding names the first; the others stay
        self.assertEqual(self.call('database/bind', id='cloud', connection=made[1])['connectionList'], [made[1], 'cloud-local', made[0]])
        self.assertEqual(self.call('database/connection/remove', id='cloud', connection=made[1])['connection'], 'cloud-local')
        self.assertEqual(self.call('connection/get', id=made[0])['databaseList'], ['cloud'])
        # a file written before a database had several is read as it was
        store = DatabaseStore(self.project)
        store.folder.write({'id': 'old', 'name': 'old', 'connection': 'legacy-local'})
        self.assertEqual(store.get('old')['connectionList'], ['legacy-local'])

    def test_an_execution_works_through_the_pool_bound_to_it(self):
        pool = self.call('pool/create', database='cloud', name='accounts')
        self.assertRegex(pool['id'], r'^[0-9a-z]{8,}$')
        # accounts added at once, each a connection like the one the database has
        added = self.call('pool/account/add', id=pool['id'], accountList=[{'user': f'worker{index}@example.com', 'password': 'x'} for index in range(4)] + [{'user': 'WORKER0@example.com'}])
        self.assertEqual((len(added['createdList']), added['skippedList'], added['pool']['workerCount']), (4, ['WORKER0@example.com'], 4))
        self.assertTrue(set(added['createdList']) <= set(self.call('database/get', id='cloud')['connectionList']))
        self.assertNotEqual(api_call('database/connection/remove', {'id': 'cloud', 'connection': added['createdList'][0]}, ApiContext(self.project.root))['code'], 0)
        tested = self.call('message/send', kind='pool.test', target=f'/pool/{pool["id"]}')['reply']
        self.assertEqual((tested['status'], len(tested['content'][0]['data']['rowList'])), ('ok', 4))
        plan = plan_save(self.project, plan_derive(self.project, 'legacy', 'cloud', name='p'))
        # a pool of the other database is refused
        self.assertNotEqual(api_call('execution/create', {'plan': plan['id'], 'pool': {'source': pool['id']}}, ApiContext(self.project.root))['code'], 0)
        execution = self.call('execution/create', plan=plan['id'], pool={'target': pool['id']})
        self.assertEqual(execution['poolBySide'], {'target': pool['id']})
        self.assertIn((f'/execution/{execution["id"]}', f'/pool/{pool["id"]}', 'target through'), {(e['source'], e['target'], e['label']) for e in self.call('project/graph')['edgeList']})
        result = Execution(self.project, execution['id']).run()
        self.assertEqual(result['reason'], 'completed', result)
        run_end = [event for event in Execution(self.project, execution['id']).instance.event_list() if event['type'] == 'run-end'][-1]
        # every connection of the pool did some of the work
        self.assertTrue(all(run_end['stat'][one]['request'] > 0 for one in added['createdList']), run_end['stat'])
        # the tasks of a step are listed one by one, for what draws them
        detail = self.call('execution/get', id=execution['id'])
        load = next(step for phase in detail['phaseList'] for step in phase['stepList'] if step['kind'] == 'load')
        self.assertTrue(load['taskList'] and all(task['status'] == 'done' and 'rowCount' in task for task in load['taskList']))
        # between runs the pool and the options change; the plan never does
        self.assertEqual(self.call('execution/update', id=execution['id'], pool={'target': None}, option={'maxConcurrency': 3})['poolBySide'], {})
