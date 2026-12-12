"""The migration execution report (doc/dmt_core_mig_exec.md#its-report): built at any state of its execution
(before any run, paused, over), what the runs did told from the journal (the runs, the log, every error
met, the records that failed or are in conflict), kept as an item once the execution is over; written as
a pack of one (doc/dmt_impl_pack.md) with the plan as frozen and the execution as it was (its run folder),
read again as a resource of its own, read only, naming nothing (doc/dmt_impl_execution.md#a-report-as-a-file)."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from tests.fixture import ExampleProject, entry_read
from tests.test_pipeline import OUTCOME_EXPECTED

from dmt.api.registry import ApiContext, api_call
from dmt.core.isolation import references_of
from dmt.mig.mig_exec import MigExec, exec_create, key_report


class ReportCase(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=50)
        self.project = self.example.project
        self.pid = self.example.plan_make({'rangeCount': 4, 'pageSize': 7})
        self.out = tempfile.mkdtemp(prefix='dmt-test-report-')

    def tearDown(self):
        self.example.close()
        shutil.rmtree(self.out, ignore_errors=True)

    def call(self, name: str, **param):
        answer = api_call(name, param, ApiContext(self.project.root))
        self.assertEqual(answer['code'], 0, answer)
        return answer['data']

    def made(self) -> MigExec:
        one = MigExec(self.project, exec_create(self.project, self.pid)['id'])
        for step in one.step_list():
            if step['kind'] == 'manual':
                one.manual_done(step['id'])
        return one


class TestReport(ReportCase):
    def test_at_any_state_and_kept_once_over(self):
        one = self.made()
        before = self.call('mig-exec/report', id=one.id)
        self.assertEqual((before['state'], before['isLive'], before['runList']), ('before', True, []))
        self.assertEqual([line['kind'] for line in before['logList']], ['made'])
        self.assertEqual(before['from']['versionNumber'], 2)
        one.run({'stepLimit': 16})
        paused = self.call('mig-exec/report', id=one.id)
        self.assertEqual((paused['state'], len(paused['runList']), paused['runList'][0]['reason']), ('paused', 1, 'scope'))
        self.assertIn('action-done', {line['kind'] for line in paused['logList']})
        self.assertFalse(self.project.workspace.has(key_report(one.id)))
        self.assertEqual(one.run({})['reason'], 'completed')
        # over: kept as an item of its own under the execution, its counts by table, what failed said
        self.assertTrue(self.project.workspace.has(key_report(one.id)))
        report = self.call('mig-exec/report', id=one.id)
        self.assertNotIn('isLive', report)
        self.assertTrue(report['isComplete'])
        self.assertFalse(report['isClean'], 'records failed and one is in conflict, on purpose')
        by_table = {row['key']: {key: row[key] for key in ('created', 'same', 'conflict', 'failed')} for row in report['tableList'] if row['key'] in OUTCOME_EXPECTED}
        self.assertEqual(by_table, OUTCOME_EXPECTED)
        record = {(one_error['table'], one_error['outcome']) for one_error in report['errorList'] if one_error['kind'] == 'record'}
        self.assertIn(('new_memberbasic', 'failed'), record)
        self.assertIn(('new_area', 'conflict'), record)
        self.assertEqual([run['reason'] for run in report['runList']], ['scope', 'completed'])
        graph = {node['path'] for node in self.call('project/graph')['nodeList']}
        self.assertIn(f'/mig-exec/{one.id}/report', graph)

    def test_ended_by_a_person_keeps_its_report(self):
        one = self.made()
        one.run({'stepLimit': 5})
        one.exit('not now')
        report = self.call('mig-exec/report', id=one.id)
        self.assertEqual((report['state'], report['reason'], report['isComplete']), ('exited', 'ended', False))
        self.assertIn('exit', {line['kind'] for line in report['logList']})


class TestReportFile(ReportCase):
    def test_written_with_the_plan_and_the_execution_and_read_again_read_only(self):
        one = self.made()
        one.run({'stepLimit': 20})
        size = self.call('mig-exec/export/size', id=one.id)
        self.assertGreater(size['fileCount'], 1)
        # one YAML file carries no files: with the execution, the entry is a zip whatever was asked
        asked = self.call('mig-exec/export', id=one.id, isExec=True, container='yaml', path=os.path.join(self.out, 'r.zip'))
        self.assertEqual((asked['container'], asked['entryContainer']), ('pack', 'zip'))
        path = os.path.join(self.out, 'report.zip')
        written = self.call('mig-exec/export', id=one.id, isPlan=True, isExec=True, path=path)
        self.assertEqual((written['container'], written['entryContainer'], written['state']), ('pack', 'zip', 'paused'))
        pack, container, _name = entry_read(path)
        self.assertEqual((pack['kind'], container, [item['part'] for item in pack['itemList']]), ('mig-report', 'zip', ['', '.plan', '.exec']))
        self.assertEqual(len(pack['fileList']), size['fileCount'])
        opened = self.call('file/open', path=path)
        key = opened['key']
        read = self.call('mig-report/get', key=key)
        self.assertEqual((read['state'], read['hasPlan'], read['hasExec']), ('paused', True, True))
        self.assertEqual(read['exec']['key'], one.id)
        # it names nothing: a resource of its own
        self.assertEqual(references_of('mig-report', self.project.workspace.data(key)), [])
        plan = self.call('mig-report/plan', key=key)
        self.assertEqual(plan['from']['plan'], self.pid)
        held = self.call('mig-report/exec', key=key)
        self.assertTrue(held['hasRunFolder'])
        done = next(action_id for action_id, info in held['view']['actionById'].items() if info['status'] == 'done' and action_id.startswith('migrate.'))
        self.assertGreater(self.call('mig-report/outcome/list', key=key, action=done)['total'], 0)
        # read only: saved, refused; listed under /mig-report
        self.assertTrue(opened['isReadOnly'])
        refused = api_call('file/save', {'key': key}, ApiContext(self.project.root))
        self.assertNotEqual(refused['code'], 0)
        self.assertIn('read only', refused['message'])
        self.assertIn(key, [one_report['key'] for one_report in self.call('mig-report/list')['reportList']])
        self.assertIn(f'/mig-report/{key}/exec', {node['path'] for node in self.call('project/graph')['nodeList']})

    def test_written_alone_and_imported(self):
        one = self.made()
        written = self.call('mig-exec/export', id=one.id, container='yaml')
        self.assertEqual((written['container'], written['entryContainer']), ('pack', 'yaml'))
        path = self.project.path('export', 'pack', written['exportId'] + '.zip')
        self.assertEqual(entry_read(path)[1], 'yaml')
        made = self.call('pack/import', path=path)['importedList'][0]
        self.assertEqual((made['kind'], made['state']), ('mig-report', 'added'))
        key = made['id']
        self.assertEqual(self.call('mig-report/get', key=key)['state'], 'before')
        self.assertNotEqual(api_call('mig-report/plan', {'key': key}, ApiContext(self.project.root))['code'], 0)
        self.call('mig-report/remove', key=key)
        self.assertEqual(self.call('mig-report/list')['reportList'], [])


if __name__ == '__main__':
    unittest.main()
