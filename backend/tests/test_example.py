"""The types of example (doc/dmt_impl_example.md#the-types): each builds whole into a fresh workspace, its
plan executable, and its migration meets what it was made to show: the medium example's 36 tables migrate
with only the records meant to fail failing, the records Cloud has found the same or in conflict, and
nothing failing because something else did."""
from __future__ import annotations

import shutil
import tempfile
import unittest

from dmt_example.build import example_add, example_type_list
from dmt_example.migration_medium import INTERSECT_LIST, TABLE_LIST, medium_rows, medium_schema
from dmt.core.project import project_init
from dmt.mig.mig_exec import MigExec
from dmt.mig.mig_plan import plan_get
from dmt.schema.snapshot_format import SchemaIndex


def run_to_end(project, exec_id: str) -> MigExec:
    one = MigExec(project, exec_id)
    for step in one.step_list():
        if step['kind'] == 'manual':
            one.manual_done(step['id'])
    result = one.run({})
    assert result['reason'] == 'completed', result
    return one


class MediumCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-test-medium-')
        cls.project = project_init(cls.root, 'test')
        cls.made = example_add(cls.project, 'medium')

    @classmethod
    def tearDownClass(cls):
        from dmt.driver.local import local_store_forget
        for side in ('source', 'target'):
            local_store_forget(cls.project.path('example', 'medium-1', 'local-db', side))
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_1_its_tables_and_rows_are_of_the_size_said(self):
        self.assertEqual([one['id'] for one in example_type_list()], ['small', 'medium'])
        legacy, cloud = SchemaIndex(medium_schema('legacy')), medium_schema('cloud')
        self.assertEqual(len(TABLE_LIST) + len(INTERSECT_LIST), 36)
        self.assertEqual(sum(1 for one in medium_schema('legacy')['tableList'] if one['isIntersect']), 4)
        self.assertIn('new_contract', {one['logical'] for one in cloud['tableList']})
        self.assertNotIn('new_legacycode', {one['logical'] for one in cloud['tableList']})
        self.assertEqual(legacy.column('new_region', 'new_parentregionid')['targetList'], ['new_region'])
        row = medium_rows()
        self.assertTrue(5000 <= sum(len(v) for v in row['legacy'].values()) <= 9000)
        self.assertEqual(medium_rows()['legacy']['account'][0]['accountid'], row['legacy']['account'][0]['accountid'], 'the same rows every time')

    def test_2_its_plan_is_executable_with_its_cycle_and_hierarchies_written_by_the_fixup(self):
        plan = plan_get(self.project, self.made['plan'])
        self.assertTrue(plan['isRunnable'], plan['runnableWhy'])
        # what it warns of is what a person let fail: the unit type Cloud lacks
        self.assertEqual([one['where'] for one in plan['problemList'] if one['level'] in ('error', 'warning')], ['table map 区画 → 区画 · new_unittype'])
        note = ' '.join(one['message'] for one in plan['problemList'] if one['level'] == 'note')
        self.assertIn('closes a cycle', note)
        self.assertIn('a lookup to itself', note)
        self.assertEqual(sum(1 for one in plan['compiled']['groupList'] if one['id'].startswith('associate.')), 4)

    def test_3_its_migration_fails_only_what_it_was_made_to_fail(self):
        # run when the instance is made, so its check meets Cloud after a migration
        one = MigExec(self.project, self.made['exec'])
        self.assertEqual(one.describe()['state'], 'exited')
        count = one.describe()['count']
        self.assertEqual((count['same'], count['conflict'], count['failed']), (46, 2, 10), count)
        self.assertGreater(count['created'], 6000)

    def test_4_its_check_finds_a_few_rows_of_every_problem_and_a_derived_execution_only_those(self):
        from dmt.check.check_derive import exec_derive
        from dmt.check.check_exec import CheckExec
        one = CheckExec(self.project, self.made['checkExec'])
        got = one.describe()
        self.assertEqual(got['state'], 'complete')
        count = {key: got['count'][key] for key in ('checked', 'same', 'different', 'missing', 'ambiguous', 'failed')}
        # what both sides went through since the migration (AFTER_*), and what the migration failed
        self.assertEqual(count, {'checked': 5773, 'same': 5735, 'different': 13, 'missing': 18, 'ambiguous': 2, 'failed': 5})
        summary = {receipt['source']['table'] + ('#count' if receipt['kind'] == 'row-count' else ''): receipt['summary']
                   for receipt in one.report()['actionList'] if not receipt.get('isClean')}
        self.assertEqual(summary['systemuser'], '24 rows checked: 21 same, 1 missing, 2 failed')
        self.assertEqual(summary['new_facility'], '12 rows checked: 11 same, 1 ambiguous')
        self.assertEqual(summary['new_document'], '250 rows checked: 243 same, 4 missing, 3 failed')
        self.assertTrue(summary['new_meterreading#count'].startswith('480 rows in the source, 478 in the target'), summary)
        # a row not judged says why, and what of it: the key its step could not make, the value a step refused
        failed_by = {receipt['source']['table']: receipt['sampleList']['failed'][0] for receipt in one.report()['actionList'] if (receipt.get('sampleList') or {}).get('failed')}
        user, document = failed_by['systemuser'], failed_by['new_document']
        self.assertEqual({key: user.get(key) for key in ('cause', 'column', 'value')}, {'cause': 'key-not-made', 'column': 'domainname', 'value': 'BRANCH\\user05'})
        self.assertEqual(user['step']['op'], 'upn')
        self.assertEqual({key: document.get(key) for key in ('cause', 'column', 'side')}, {'cause': 'step-refused', 'column': 'new_url', 'side': 'source'})
        self.assertEqual(document['step']['op'], 'check-length')
        self.assertTrue(document['value'].startswith('https://files.example.com/archive/moved-by-hand/'))
        # the rows of a problem checked again: a few dozen, not thousands
        made = exec_derive(self.project, one.id)
        derived = CheckExec(self.project, made['id'])
        derived.run()
        again = derived.describe()
        self.assertEqual(again['count']['checked'], 38)
        self.assertEqual(again['count']['same'], 0, 'nothing was put right in between')
        self.assertEqual(again['progress']['batchTotal'], 14)


class SmallCase(unittest.TestCase):
    def test_an_instance_is_about_a_hundred_rows_and_runs(self):
        root = tempfile.mkdtemp(prefix='dmt-test-small-')
        project = project_init(root, 'test')
        try:
            made = example_add(project, 'small')
            self.assertTrue(plan_get(project, made['plan'])['isRunnable'])
            count = run_to_end(project, made['exec']).describe()['count']
            self.assertTrue(60 <= count['created'] + count['same'] + count['conflict'] + count['failed'] <= 140, count)
            self.assertGreaterEqual(count['failed'], 2, 'a town too long, a property without a name')
        finally:
            from dmt.driver.local import local_store_forget
            for side in ('source', 'target'):
                local_store_forget(project.path('example', 'small-1', 'local-db', side))
            shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
