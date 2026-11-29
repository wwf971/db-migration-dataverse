"""The workers of a run (dmt/run/worker.py, doc/chk_impl.md#workers): a task starts once it has hired
a worker of each database it reads, so what runs at once is what the workers carry; an unhealthy
worker is hired by nobody and asked again later, waiting longer each time up to a max; a worker that
stops answering while it works gives its batch back, not counted as an attempt, and the batch is
checked once, by whoever is hired next."""
from __future__ import annotations

import threading
import time
import unittest

from tests.fixture import ExampleProject

from dmt.check.check_action import RowCompare
from dmt.check.check_exec import CheckExec, exec_create
from dmt.check.check_plan import plan_action_add, plan_create, plan_get, plan_param_set, plan_update
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.driver import registry
from dmt.driver.base import DriverError
from dmt.run import worker as worker_module
from dmt.run.worker import STATE_HEALTHY, STATE_UNHEALTHY, Worker, WorkerPool, check_delay


class FakeDriver:
    def __init__(self):
        self.is_answering = True

    def who_am_i(self):
        if not self.is_answering:
            raise DriverError('the server went away', is_transient=True)
        return {'userId': 'u'}


class FaultDriver:
    """a real driver, made to fail on purpose: fail(name, args) says whether a call fails"""

    def __init__(self, driver, fail):
        self._driver = driver
        self._fail = fail

    def __getattr__(self, name):
        found = getattr(self._driver, name)
        if not callable(found):
            return found

        def call(*arg, **kw):
            said = self._fail(name, arg)
            if said:
                raise DriverError(said)
            return found(*arg, **kw)
        return call


class TestWorkerPool(unittest.TestCase):
    def pool_of(self, *type_list):
        worker_list = [Worker(f'{one}{index}', one, FakeDriver(), {'label': f'{one}{index}'}) for index, one in enumerate(type_list)]
        pool = WorkerPool(worker_list, check_max_sec=120)
        for one in worker_list:
            pool.probe(one)
        return pool, worker_list

    def test_a_task_is_given_a_worker_of_each_type_it_names_or_nothing(self):
        pool, (a0, a1, b2) = self.pool_of('a', 'a', 'b')
        first = pool.hire(['a', 'b'], 't1')
        self.assertEqual([one.id for one in first], ['a0', 'b2'])
        # the only b works: nothing, and nothing of a taken for it
        self.assertIsNone(pool.hire(['a', 'b'], 't2'))
        self.assertIsNone(a1.holder)
        pool.release(first)
        # a type named twice: two of it when two are healthy, else the one for both
        self.assertEqual([one.id for one in pool.hire(['a', 'a'], 't3')], ['a0', 'a1'])
        pool.release([a0, a1])
        a1.driver.is_answering = False
        pool.probe(a1)
        self.assertEqual(a1.state, STATE_UNHEALTHY)
        self.assertEqual([one.id for one in pool.hire(['a', 'a'], 't4')], ['a0', 'a0'])
        pool.release([a0])
        # an unhealthy worker is hired by nobody
        b2.driver.is_answering = False
        pool.probe(b2)
        self.assertIsNone(pool.hire(['b'], 't5'))
        self.assertFalse(pool.is_any_healthy('b'))

    def test_an_unhealthy_worker_waits_longer_each_time_up_to_a_max(self):
        self.assertEqual([check_delay(count, 120) for count in (1, 2, 3, 4)], [2.0, 4.0, 8.0, 16.0])
        self.assertEqual(check_delay(7, 120), 120.0)
        self.assertEqual(check_delay(30, 120), 120.0)
        self.assertEqual(check_delay(3, 5), 5.0)
        pool, (a0,) = self.pool_of('a')
        a0.driver.is_answering = False
        said = []
        pool.on_event = lambda kind, **data: said.append((kind, data.get('state'), data.get('failCount')))
        for _ in range(3):
            pool.probe(a0)
        self.assertEqual((a0.state, a0.fail_count), (STATE_UNHEALTHY, 3))
        self.assertTrue(a0.time_next_check)
        self.assertEqual(said, [('worker-health', 'unhealthy', 1), ('worker-health', 'unhealthy', 2), ('worker-health', 'unhealthy', 3)])

    def test_the_check_thread_takes_a_worker_back_once_it_answers(self):
        base = worker_module.CHECK_BASE_SEC
        worker_module.CHECK_BASE_SEC = 0.05
        try:
            pool, (a0,) = self.pool_of('a')
            a0.driver.is_answering = False
            pool.probe(a0)
            pool.start()
            time.sleep(0.4)
            self.assertEqual(a0.state, STATE_UNHEALTHY)
            self.assertGreater(a0.fail_count, 1)
            a0.driver.is_answering = True
            deadline = time.time() + 5
            while a0.state != STATE_HEALTHY and time.time() < deadline:
                time.sleep(0.05)
            self.assertEqual((a0.state, a0.fail_count), (STATE_HEALTHY, 0))
        finally:
            pool.stop()
            worker_module.CHECK_BASE_SEC = base


class WorkerCase(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=30)
        self.project = self.example.project
        self.real_batch_run = RowCompare.batch_run
        self.real_driver_of = registry.driver_of_connection
        self.base = worker_module.CHECK_BASE_SEC
        worker_module.CHECK_BASE_SEC = 0.05

    def tearDown(self):
        RowCompare.batch_run = self.real_batch_run
        registry.driver_of_connection = self.real_driver_of
        worker_module.CHECK_BASE_SEC = self.base
        self.example.close()

    def plan_of(self, source='new_unit', target='new_room', param_list=None, source_param='source', target_param='target', option=None):
        plan = plan_create(self.project, param_list=param_list or [{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])
        plan_action_add(self.project, plan['id'], {'action': {'kind': 'row-compare', 'source': {'param': source_param, 'table': source}, 'target': {'param': target_param, 'table': target}}})
        plan_update(self.project, plan['id'], {'option': {'batchSize': 10, 'pageSize': 10, 'maxConcurrency': 4, **(option or {})}})
        return plan['id']

    def concurrency_watch(self, hold_sec=0.08):
        seen = {'now': 0, 'max': 0}
        lock = threading.Lock()
        real = self.real_batch_run

        def watched(kind, spec, batch, env):
            with lock:
                seen['now'] += 1
                seen['max'] = max(seen['max'], seen['now'])
            try:
                time.sleep(hold_sec)
                return real(kind, spec, batch, env)
            finally:
                with lock:
                    seen['now'] -= 1
        RowCompare.batch_run = watched
        return seen

    def run_plan(self, plan_id):
        one = CheckExec(self.project, exec_create(self.project, plan_id)['id'])
        result = one.run()
        return CheckExec(self.project, one.id), result

    def events(self, one, kind):
        return [event for event in one.instance.event_list() if event.get('type') == kind]

    def faults(self, fail_by_connection):
        """drivers of the connections named, failing as told: { connection: fail(name, args) }"""
        def driver_of(project, connection_id):
            driver = self.real_driver_of(project, connection_id)
            fail = fail_by_connection.get(connection_id)
            return FaultDriver(driver, fail) if fail else driver
        registry.driver_of_connection = driver_of


class TestHiring(WorkerCase):
    def test_with_one_connection_on_each_side_one_batch_goes_at_a_time(self):
        pid = self.plan_of()
        seen = self.concurrency_watch()
        one, result = self.run_plan(pid)
        self.assertEqual(result['reason'], 'completed', result)
        self.assertEqual(seen['max'], 1)
        got = one.describe(is_detailed=True)
        self.assertEqual(got['count']['checked'], 60)
        self.assertEqual(sorted((one['id'], one['state']) for one in got['workerList']), [('source:legacy-local:1', 'healthy'), ('target:cloud-local:1', 'healthy')])
        # each worker did the prepare (the source alone: rows found by id) and every batch
        by_id = {one['id']: one for one in got['workerList']}
        self.assertEqual((by_id['source:legacy-local:1']['taskDone'], by_id['target:cloud-local:1']['taskDone']), (7, 6))
        self.assertTrue(all(event.get('workerList') for event in self.events(one, 'task-start') if event['stepId'].startswith('batch.')))
        # maxConcurrency is only the upper bound: two workers a side, two batches at once
        for param in ('source', 'target'):
            said = next(one for one in plan_get(self.project, pid)['paramList'] if one['id'] == param)
            plan_param_set(self.project, pid, {'id': param, 'type': 'database', 'database': said['database'], 'workerPerConnection': 2})
        self.assertEqual(next(one for one in plan_get(self.project, pid)['paramList'] if one['id'] == 'source')['worker'], {'connectionCount': 1, 'perConnection': 2, 'count': 2, 'isOwn': True})
        seen = self.concurrency_watch(hold_sec=0.15)
        one, result = self.run_plan(pid)
        self.assertEqual(result['reason'], 'completed', result)
        self.assertEqual(seen['max'], 2)
        self.assertEqual(len(one.describe(is_detailed=True)['workerList']), 4)
        plan_update(self.project, pid, {'option': {'maxConcurrency': 1}})
        seen = self.concurrency_watch()
        self.assertEqual(self.run_plan(pid)[1]['reason'], 'completed')
        self.assertEqual(seen['max'], 1)

    def test_a_pool_gives_each_of_its_connections_as_workers(self):
        connections = ConnectionStore(self.project)
        connections.create({'id': 'legacy-local-2', 'method': 'local', 'url': './local-db/legacy'})
        DatabaseStore(self.project).connection_add('legacy', ['legacy-local-2'])
        pool = PoolStore(self.project).create({'name': 'two', 'database': 'legacy', 'connectionList': ['legacy-local', 'legacy-local-2'], 'workerPerConnection': 1})
        pid = self.plan_of(param_list=[{'type': 'database', 'database': 'legacy', 'pool': pool['id']}, {'type': 'database', 'database': 'cloud', 'workerPerConnection': 2}])
        said = {one['id']: one['worker'] for one in plan_get(self.project, pid)['paramList'] if one['type'] == 'database'}
        self.assertEqual(said['source'], {'connectionCount': 2, 'perConnection': 1, 'count': 2, 'isOwn': False})
        self.assertEqual(said['target']['count'], 2)
        seen = self.concurrency_watch(hold_sec=0.15)
        one, result = self.run_plan(pid)
        self.assertEqual(result['reason'], 'completed', result)
        self.assertEqual(seen['max'], 2)
        self.assertEqual(sorted(one['id'] for one in one.describe(is_detailed=True)['workerList'] if one['param'] == 'source'), ['source:legacy-local-2:1', 'source:legacy-local:1'])

    def test_one_database_on_both_sides_is_two_workers_when_it_has_two(self):
        pid = self.plan_of('new_unit', 'new_unit', param_list=[{'type': 'database', 'database': 'legacy'}], target_param='source')
        one, result = self.run_plan(pid)
        self.assertEqual(result['reason'], 'completed', result)
        self.assertEqual(one.describe()['count']['same'], 60)
        batch_start = [event for event in self.events(one, 'task-start') if event['stepId'].startswith('batch.')]
        self.assertTrue(batch_start and all(event['workerList'] == ['source:legacy-local:1'] for event in batch_start))
        plan_param_set(self.project, pid, {'id': 'source', 'type': 'database', 'database': 'legacy', 'workerPerConnection': 2})
        plan_update(self.project, pid, {'option': {'maxConcurrency': 1}})
        one, result = self.run_plan(pid)
        self.assertEqual(result['reason'], 'completed', result)
        batch_start = [event for event in self.events(one, 'task-start') if event['stepId'].startswith('batch.')]
        self.assertTrue(all(sorted(event['workerList']) == ['source:legacy-local:1', 'source:legacy-local:2'] for event in batch_start))


class TestHealth(WorkerCase):
    def test_a_worker_that_stops_answering_gives_its_batch_back_and_it_is_checked_once(self):
        state = {'failed': False, 'whoFail': 0}

        def fail(name, arg):
            # the first read of a batch (a range given: lo, hi) fails, and the account answers nothing twice
            if name == 'row_page' and not state['failed'] and len(arg) >= 6 and arg[5] is not None:
                state['failed'] = True
                state['whoFail'] = 2
                return 'the connection was reset'
            if name == 'who_am_i' and state['whoFail'] > 0:
                state['whoFail'] -= 1
                return 'no answer'
            return ''
        self.faults({'legacy-local': fail})
        # one attempt only: a batch given back must not count as one, or the run would fail
        pid = self.plan_of(option={'retryMax': 1})
        one, result = self.run_plan(pid)
        self.assertEqual(result['reason'], 'completed', result)
        requeue = self.events(one, 'task-requeue')
        self.assertEqual([(event['stepId'].split('.')[0], event['taskId'], event['worker']) for event in requeue], [('batch', '0', 'source:legacy-local:1')])
        self.assertFalse(self.events(one, 'task-fail'))
        health = [(event['workerId'], event['state']) for event in self.events(one, 'worker-health')]
        self.assertIn(('source:legacy-local:1', 'unhealthy'), health)
        self.assertEqual(health[-1], ('source:legacy-local:1', 'healthy'))
        # every row checked once: the batch given back kept nothing
        got = one.describe(is_detailed=True)
        self.assertEqual(got['count']['checked'], 60)
        action_id = got['actionList'][0]['id']
        id_list = [row['id'] for row in one.outcome_list(action_id, limit=1000)['outcomeList']]
        self.assertEqual((len(id_list), len(set(id_list))), (60, 60))
        worker = next(one for one in got['workerList'] if one['id'] == 'source:legacy-local:1')
        self.assertEqual((worker['state'], worker['requeueCount']), ('healthy', 1))

    def test_a_failure_of_the_task_itself_is_tried_again_as_before(self):
        state = {'failed': False}

        def fail(name, arg):
            if name == 'row_page' and not state['failed'] and len(arg) >= 6 and arg[5] is not None:
                state['failed'] = True
                return 'a query the database refused'
            return ''
        self.faults({'legacy-local': fail})
        pid = self.plan_of(option={'retryMax': 1})
        one, result = self.run_plan(pid)
        # the worker still answers: the failure was the batch's own, its one attempt spent
        self.assertEqual(result['reason'], 'failed')
        self.assertFalse(self.events(one, 'task-requeue'))
        self.assertTrue(all(worker['state'] == 'healthy' for worker in one.describe(is_detailed=True)['workerList']))
        self.assertEqual(CheckExec(self.project, one.id).run()['reason'], 'completed')

    def test_a_run_waits_while_no_worker_of_a_side_answers_and_goes_on_once_one_does(self):
        state = {'whoFail': 0, 'read': 0}

        def fail(name, arg):
            if name == 'row_page' and len(arg) >= 6 and arg[5] is not None:
                state['read'] += 1
                if state['read'] == 2:
                    state['whoFail'] = 4
                    return 'the connection was reset'
            if name == 'who_am_i' and state['whoFail'] > 0:
                state['whoFail'] -= 1
                return 'no answer'
            return ''
        # the second read of a batch fails, and the account then answers nothing four times in a row
        self.faults({'legacy-local': fail})
        one, result = self.run_plan(self.plan_of())
        self.assertEqual(result['reason'], 'completed', result)
        fail_count = [event['failCount'] for event in self.events(one, 'worker-health') if event['state'] == 'unhealthy']
        self.assertEqual(fail_count, [1, 2, 3, 4])
        self.assertEqual(one.describe()['count']['checked'], 60)

    def test_a_connection_that_cannot_be_opened_is_a_worker_that_does_not_answer(self):
        ConnectionStore(self.project).create({'id': 'legacy-missing', 'method': 'local', 'url': './local-db/missing'})
        DatabaseStore(self.project).connection_add('legacy', ['legacy-missing'])
        pool = PoolStore(self.project).create({'name': 'half', 'database': 'legacy', 'connectionList': ['legacy-local', 'legacy-missing']})
        one, result = self.run_plan(self.plan_of(param_list=[{'type': 'database', 'database': 'legacy', 'pool': pool['id']}, {'type': 'database', 'database': 'cloud'}]))
        self.assertEqual(result['reason'], 'completed', result)
        state = {worker['id']: (worker['state'], worker['taskDone']) for worker in one.describe(is_detailed=True)['workerList']}
        self.assertEqual(state['source:legacy-missing:1'][0], 'unhealthy')
        self.assertEqual(state['source:legacy-local:1'], ('healthy', 7))
        self.assertEqual(one.describe()['count']['checked'], 60)

    def test_a_side_none_of_whose_workers_answer_ends_the_run_at_its_start(self):
        self.faults({'cloud-local': lambda name, arg: 'no answer' if name == 'who_am_i' else ''})
        one, result = self.run_plan(self.plan_of())
        self.assertEqual(result['reason'], 'failed')
        got = one.describe(is_detailed=True)
        self.assertIn('does not answer through any of its 1 workers', got['detail'])
        self.assertEqual({worker['id']: worker['state'] for worker in got['workerList']}, {'source:legacy-local:1': 'healthy', 'target:cloud-local:1': 'unhealthy'})


if __name__ == '__main__':
    unittest.main()
