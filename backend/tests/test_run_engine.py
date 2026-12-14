"""The engine of runs (dmt/run/engine.py): a run in a scope (up to a step, a number of steps) ends once its
scope is reached, a step of every run it will not start holding nothing back."""
from __future__ import annotations

import shutil
import tempfile
import threading
import unittest

from dmt.run.engine import Engine, StepHandler
from dmt.run.instance import Instance

STEP_LIST = [{'id': 'connect', 'kind': 'count', 'dependsOn': []}, {'id': 'account', 'kind': 'count', 'dependsOn': ['connect'], 'isPerRun': True},
             {'id': 'table', 'kind': 'count', 'dependsOn': ['connect']}, {'id': 'record', 'kind': 'count', 'dependsOn': ['table', 'account']}]


class Count(StepHandler):
    def task_run(self, step, task, ctx):
        return {'step': step['id']}


class TestScope(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='dmt-engine-')

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def run_with(self, scope: dict) -> dict:
        engine = Engine(Instance(self.folder), STEP_LIST, {'count': Count()}, option={'maxConcurrency': 1}, scope=scope, reopen_list=['account'])
        out = {}
        thread = threading.Thread(target=lambda: out.update(engine.run()), daemon=True)
        thread.start()
        thread.join(20)
        self.assertFalse(thread.is_alive(), f'the run in the scope {scope} never ended')
        return out

    def done_list(self) -> list:
        return sorted(step_id for step_id, step in Instance(self.folder).state().step_by_id.items() if step['status'] == 'done')

    def test_up_to_a_step_the_step_of_every_run_out_of_it(self):
        self.assertEqual(self.run_with({'untilStep': 'table'})['reason'], 'scope')
        self.assertEqual(self.done_list(), ['connect', 'table'])
        # the next run, whole: the step of every run, and what is left
        self.assertEqual(self.run_with({})['reason'], 'completed')
        self.assertEqual(self.done_list(), ['account', 'connect', 'record', 'table'])

    def test_a_number_of_steps_the_step_of_every_run_past_it(self):
        self.assertEqual(self.run_with({'stepLimit': 2})['reason'], 'scope')
        self.assertEqual(self.done_list(), ['account', 'connect'])
        # the next run does the step of every run again first: it is one of its two
        self.assertEqual(self.run_with({'stepLimit': 2})['reason'], 'scope')
        self.assertEqual(self.done_list(), ['account', 'connect', 'table'])


if __name__ == '__main__':
    unittest.main()
