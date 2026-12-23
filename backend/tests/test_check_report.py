"""A check report as a file (doc/chk_impl.md#a-report-as-a-file, dmt/check/check_report.py): written at
any moment of its execution (not run yet, failed, complete) as a pack of one (doc/dmt_impl_pack.md), its
entry the report's resource file, carrying what its runs did (runs, the log, every error met), with the
plan as frozen and the execution as it was each as asked; read again as a resource of its own (the pack
opened as External, or imported), read only, relating to nothing; a report of the format before read too,
as a pack of one; a zip naming a file outside its folder refused, whether the pack or its entry."""
from __future__ import annotations

import json
import os
import shutil
import tempfile

from tests.fixture import entry_read, zip_bytes, zip_files, zip_write
from tests.test_check import CheckCase

from dmt.check.check_action import RowCompare
from dmt.check.check_exec import CheckExec, exec_create, key_frozen
from dmt.check.check_graph import check_graph
from dmt.check.check_log import journal_log
from dmt.check.check_plan import plan_update
from dmt.util.fileio import Journal


class ReportCase(CheckCase):
    def setUp(self):
        super().setUp()
        self.out = tempfile.mkdtemp(prefix='dmt-test-report-')

    def tearDown(self):
        shutil.rmtree(self.out, ignore_errors=True)
        super().tearDown()

    def refused(self, api_name: str, **param) -> str:
        from dmt.api.registry import api_call
        answer = api_call(api_name, param, self.ctx)
        self.assertNotEqual(answer['code'], 0, f'{api_name} was allowed')
        return answer['message']

    def failed_exec(self) -> str:
        """an execution whose second batch fails for good: paused, failed"""
        pid = self.plan_of_pair('new_unit', 'new_room')
        plan_update(self.project, pid, {'option': {'batchSize': 20, 'maxConcurrency': 1, 'retryMax': 2}})
        one = CheckExec(self.project, exec_create(self.project, pid, 'units')['id'])
        real = RowCompare.batch_run

        def flaky(kind, spec, batch, env):
            if batch['index'] == 1:
                raise RuntimeError('the network went away')
            return real(kind, spec, batch, env)
        RowCompare.batch_run = flaky
        try:
            self.assertEqual(one.run()['reason'], 'failed')
        finally:
            RowCompare.batch_run = real
        return one.id


class TestWhatTheRunsDid(ReportCase):
    def test_a_report_before_any_run(self):
        pid = self.plan_of_pair('new_area', 'new_area')
        eid = exec_create(self.project, pid)['id']
        report = CheckExec(self.project, eid).report_build()
        self.assertEqual((report['state'], report['isComplete'], report['runList']), ('before', False, []))
        self.assertEqual([line['kind'] for line in report['logList']], ['made'])
        self.assertEqual(report['actionList'][0]['state'], 'pending')
        # written all the same: a pack of one, its entry one YAML file as asked (it carries no file of a run)
        out = self.call('check/exec/export', id=eid, container='yaml', path=os.path.join(self.out, 'before.zip'))
        self.assertEqual((out['state'], out['container'], out['entryContainer']), ('before', 'pack', 'yaml'))
        report, container, _name = entry_read(out['path'])
        self.assertEqual((report['kind'], container, report['itemList'][0]['data']['state']), ('check-report', 'yaml', 'before'))

    def test_a_failed_run_says_its_errors_and_its_log(self):
        eid = self.failed_exec()
        report = CheckExec(self.project, eid).report_build()
        self.assertEqual((report['state'], report['reason']), ('paused', 'failed'))
        self.assertEqual([(run['index'], run['reason']) for run in report['runList']], [(1, 'failed')])
        self.assertTrue(report['runList'][0]['timeEnd'])
        kind_list = [line['kind'] for line in report['logList']]
        for kind in ('made', 'run-start', 'worker-list', 'connect-done', 'prepare-done', 'task-fail', 'run-end'):
            self.assertIn(kind, kind_list)
        fail_list = [one for one in report['errorList'] if one['kind'] == 'batch']
        # tried twice: once again, then given up
        self.assertEqual([(one['attempt'], one['isFinal'], one['level']) for one in fail_list], [(1, False, 'warning'), (2, True, 'error')])
        self.assertEqual((fail_list[-1]['batch'], fail_list[-1]['actionName']), (1, report['actionList'][0]['action']['name']))
        self.assertIn('the network went away', fail_list[-1]['message'])
        self.assertIn('Traceback', fail_list[-1]['trace'])
        # a step failing is said once, by its task; the run ending so says no error of its own
        self.assertEqual([one['kind'] for one in report['errorList']], ['batch', 'batch'])
        end = report['logList'][-1]
        self.assertEqual((end['kind'], end['level'], end['reason']), ('run-end', 'error', 'failed'))
        # the page of the execution says the same
        got = self.call('check/exec/get', id=eid)
        self.assertEqual([one['kind'] for one in got['logList']], kind_list)
        self.assertEqual(len(got['errorList']), 2)

    def test_a_run_that_ended_without_saying(self):
        pid = self.plan_of_pair('new_area', 'new_area')
        one = CheckExec(self.project, exec_create(self.project, pid)['id'])
        journal = Journal(os.path.join(one.dir, 'journal.jsonl'))
        journal.open_for_append()
        journal.append({'type': 'run-start', 'time': '2026-11-30T10:00:00+09:00', 'runId': 'gone', 'pid': 1, 'host': 'elsewhere'})
        journal.close()
        self.assertEqual(one.run()['reason'], 'completed')
        report = CheckExec(self.project, one.id).report_build()
        self.assertEqual([run['reason'] for run in report['runList']], ['interrupted', 'completed'])
        line = next(line for line in report['logList'] if line['kind'] == 'run-interrupted')
        self.assertEqual((line['level'], line['run']), ('warning', 1))
        self.assertEqual([one['kind'] for one in report['errorList']], ['crash'])

    def test_workers_stopping_and_answering_again(self):
        said = journal_log([
            {'type': 'run-start', 'runId': 'r', 'time': 't0', 'host': 'h', 'pid': 3},
            {'type': 'worker-list', 'runId': 'r', 'time': 't1', 'workerList': [{'id': 'source:c:1', 'param': 'source', 'label': 'Legacy'}]},
            {'type': 'worker-health', 'runId': 'r', 'time': 't2', 'workerId': 'source:c:1', 'state': 'healthy', 'failCount': 0},
            {'type': 'worker-health', 'runId': 'r', 'time': 't3', 'workerId': 'source:c:1', 'state': 'unhealthy', 'failCount': 1, 'error': 'timed out\ntrace'},
            {'type': 'worker-health', 'runId': 'r', 'time': 't4', 'workerId': 'source:c:1', 'state': 'unhealthy', 'failCount': 2, 'error': 'timed out'},
            {'type': 'task-requeue', 'runId': 'r', 'time': 't5', 'stepId': 'batch.a1', 'taskId': '4', 'worker': 'source:c:1', 'reason': 'it stopped answering'},
            {'type': 'worker-health', 'runId': 'r', 'time': 't6', 'workerId': 'source:c:1', 'state': 'healthy', 'failCount': 0},
            {'type': 'run-pause-request', 'runId': 'r', 'time': 't7', 'by': 'app'},
            {'type': 'run-end', 'runId': 'r', 'time': 't8', 'reason': 'paused', 'stat': {'source': {'request': 7}}},
        ], {'a1': 'Units'})
        self.assertEqual([line['kind'] for line in said['logList']], ['run-start', 'worker-list', 'worker-down', 'task-requeue', 'worker-up', 'pause-request', 'run-end'])
        self.assertEqual(said['logList'][2]['error'], 'timed out', 'its first line')
        self.assertEqual((said['logList'][3]['batch'], said['logList'][3]['actionName'], said['logList'][3]['workerLabel']), (4, 'Units', 'Legacy'))
        self.assertEqual([one['kind'] for one in said['errorList']], ['worker', 'requeue'])
        self.assertEqual(said['errorList'][0]['message'], 'timed out\ntrace', 'whole')
        self.assertEqual(said['runList'][0]['requestCount'], 7)

    def test_a_plan_lost_still_says_what_the_runs_did(self):
        eid = self.failed_exec()
        self.project.workspace.remove(key_frozen(eid))
        report = CheckExec(self.project, eid).report_build()
        self.assertIn('lost the plan', report['problem'])
        self.assertEqual((report['actionList'], [run['reason'] for run in report['runList']]), ([], ['failed']))
        self.assertTrue(report['errorList'])
        self.assertIn('lost the plan', self.refused('check/exec/export', id=eid, isPlan=True, path=os.path.join(self.out, 'x.zip')))
        self.assertEqual(self.call('check/exec/export', id=eid, path=os.path.join(self.out, 'x.zip'))['state'], 'paused')


class TestReportFile(ReportCase):
    def test_written_with_the_plan_and_the_execution_then_opened(self):
        eid = self.failed_exec()
        # the execution as it was carries files: its entry is a zip, never one YAML file, whatever was asked
        asked = self.call('check/exec/export', id=eid, isExec=True, container='yaml', path=os.path.join(self.out, 'r.zip'))
        self.assertEqual((asked['container'], asked['entryContainer']), ('pack', 'zip'))
        self.assertEqual(entry_read(asked['path'])[1], 'zip')
        size = self.call('check/exec/export/size', id=eid)
        self.assertGreater(size['fileCount'], 2)
        path = os.path.join(self.out, 'units.zip')
        out = self.call('check/exec/export', id=eid, isPlan=True, isExec=True, path=path)
        self.assertEqual((out['container'], out['entryContainer'], out['state'], out['reason'], out['fileCount']), ('pack', 'zip', 'paused', 'failed', size['fileCount']))
        self.assertEqual(out['integrity']['isLocked'], False)
        pack, container, _name = entry_read(path)
        self.assertEqual((pack['kind'], container), ('check-report', 'zip'))
        self.assertEqual([one['part'] for one in pack['itemList']], ['', '.plan', '.exec'])
        self.assertEqual(pack['needList'], [], 'a report names nothing: it says')
        path_set = {one['path'] for one in pack['fileList']}
        self.assertIn('journal.jsonl', path_set)
        self.assertTrue(any(one.startswith('outcome/') for one in path_set))
        self.assertFalse(any(one.startswith('key/') or one == 'run.lock' for one in path_set))
        # opened: a resource of its own, under the reports of the tool
        opened = self.call('file/open', path=path, tool='check')
        key = opened['key']
        self.assertEqual((opened['kind'], opened['resourcePath'], opened['isReadOnly'], opened['format']), ('check-report', f'/check/report/{key}', True, 'pack'))
        node = {one['path']: one for one in check_graph(self.project)['nodeList']}
        self.assertEqual(node[f'/check/report/{key}']['parent'], '/check/report')
        self.assertTrue(node[f'/check/report/{key}']['isExternal'])
        self.assertEqual(node[f'/check/report/{key}/exec']['parent'], f'/check/report/{key}')
        self.assertFalse([one for one in check_graph(self.project)['edgeList'] if one['source'].startswith('/check/report')], 'it relates to nothing')
        report = self.call('check/report/get', key=key)
        self.assertEqual((report['state'], report['hasPlan'], report['hasExec'], report['errorCount']), ('paused', True, True, 1))
        self.assertEqual(report['exec']['key'], eid)
        listed = self.call('check/report/list')['reportList']
        self.assertEqual([one['key'] for one in listed], [key])
        # the plan as the execution froze it, as the execution answers it
        self.assertEqual(self.call('check/report/plan', key=key)['view'], self.call('check/exec/frozen', id=eid)['view'])
        # the execution as it was, and every row of it from the run folder the file carries
        held = self.call('check/report/exec', key=key)
        self.assertEqual((held['view']['state'], held['view']['reason'], held['hasRunFolder']), ('paused', 'failed', True))
        action = held['view']['actionList'][0]['id']
        self.assertEqual(self.call('check/report/outcome/list', key=key, action=action, outcome='missing')['total'],
                         self.call('check/exec/outcome/list', id=eid, action=action, outcome='missing')['total'])
        # read only: nothing to save into it; written as another pack, its run folder with it
        self.assertIn('read only', self.refused('file/save', key=key))
        copy = os.path.join(self.out, 'copy.zip')
        self.call('file/save', key=key, path=copy)
        self.assertEqual({one['path'] for one in entry_read(copy)[0]['fileList']}, path_set)
        # closed: its items and its run folder gone; the file stays
        folder = self.project.path('run', *opened['folder'].split('/'))
        self.assertTrue(os.path.isdir(folder))
        self.call('file/close', key=key)
        self.assertFalse(os.path.isdir(folder))
        self.assertEqual(self.call('check/report/list')['reportList'], [])
        self.assertTrue(os.path.isfile(copy))

    def test_written_alone_imported_and_removed(self):
        eid = self.failed_exec()
        # for a browser: into the export folder, downloaded by its id
        out = self.call('check/exec/export', id=eid, container='yaml')
        self.assertEqual((out['container'], out['entryContainer']), ('pack', 'yaml'))
        self.assertTrue(out['fileName'].endswith('.zip'))
        downloaded = self.call('pack/download', exportId=out['exportId'])
        self.assertEqual((downloaded['fileName'], downloaded['mimeType']), (out['fileName'], 'application/zip'))
        path = self.project.path('export', 'pack', out['exportId'] + '.zip')
        seen = self.call('pack/inspect', path=path, toolList=['check'])['entryList']
        self.assertEqual([(one['kind'], one['state']) for one in seen], [('check-report', 'new')])
        made = self.call('pack/import', path=path, toolList=['check'])['importedList'][0]
        key = made['id']
        self.assertEqual((made['state'], made['path']), ('added', f'/check/report/{key}'))
        self.assertEqual(self.project.workspace.record(key)['partition'], 'real')
        report = self.call('check/report/get', key=key)
        self.assertEqual((report['hasPlan'], report['hasExec']), (False, False))
        self.assertIn('without it', self.refused('check/report/plan', key=key))
        self.assertIn('holds no execution', self.refused('check/report/outcome/list', key=key, action='x'))
        # its receipts still carry the first rows of each outcome
        self.assertTrue(report['actionList'][0]['sampleList']['missing'])
        self.call('check/report/remove', key=key)
        self.assertEqual(self.call('check/report/list')['reportList'], [])

    def test_an_execution_of_an_example_written_and_opened(self):
        """a report says where it came from and names nothing: of an example, it opens as External still"""
        from dmt_example.migration_small import example_check_create
        made = example_check_create(self.project, self.example.plan_make())
        path = os.path.join(self.out, 'example.zip')
        self.call('check/exec/export', id=made['exec'], isPlan=True, isExec=True, path=path)
        opened = self.call('file/open', path=path, tool='check')
        self.assertTrue(opened['folder'].startswith('external/'))
        self.assertTrue(self.call('check/report/get', key=opened['key'])['isComplete'])

    def test_a_report_of_the_format_before(self):
        pid = self.plan_of_pair('new_area', 'new_area')
        eid = exec_create(self.project, pid, 'areas')['id']
        CheckExec(self.project, eid).run()
        before = {**CheckExec(self.project, eid).report_build(), 'format': 'dmt.check-report/1'}
        for key in ('runList', 'logList', 'errorList', 'processLog', 'progress'):
            before.pop(key, None)
        path = os.path.join(self.out, 'old.json')
        with open(path, 'w', encoding='utf-8') as stream:
            json.dump(before, stream, ensure_ascii=False, indent=1)
        # read as a pack of one, its entry the file itself
        seen = self.call('pack/inspect', path=path, toolList=['check'])
        self.assertEqual((seen['isResourceFile'], [(one['kind'], one['name']) for one in seen['entryList']]), (True, [('check-report', 'areas')]))
        opened = self.call('file/open', path=path, tool='check')
        self.assertEqual((opened['format'], opened['isReadOnly']), ('resource-file', True))
        report = self.call('check/report/get', key=opened['key'])
        self.assertEqual((report['format'], report['isFormatBefore'], report['isComplete']), ('dmt.check-report/1', True, True))
        self.assertNotIn('runList', report)
        self.call('file/close', key=opened['key'])
        # imported too
        made = self.call('pack/import', path=path, toolList=['check'])['importedList'][0]
        self.assertEqual(made['state'], 'added')
        self.assertTrue(self.call('check/report/get', key=made['id'])['isFormatBefore'])

    def test_a_report_with_its_run_folder_is_no_yaml_file(self):
        """an export written as YAML files (doc/dmt_impl_pack.md#yaml-files-instead-of-a-pack): a report carrying
        the files of its run is refused, in words, before anything is written (no YAML file holds them); the
        report written without the execution is a YAML file, read again alone"""
        pid = self.plan_of_pair('new_area', 'new_area')
        eid = exec_create(self.project, pid, 'areas')['id']
        CheckExec(self.project, eid).run()
        key_by = {}
        for name, more in (('whole', {'isExec': True}), ('alone', {'isPlan': True, 'isExec': False})):
            path = os.path.join(self.out, f'{name}.zip')
            self.call('check/exec/export', id=eid, path=path, **more)
            key_by[name] = self.call('pack/import', path=path, toolList=['check'])['importedList'][0]['id']
        folder = os.path.join(self.out, 'yaml')
        entry = lambda name: [{'type': 'resource', 'kind': 'check-report', 'id': key_by[name], 'fileName': name}]  # noqa: E731
        said = self.refused('pack/export', entryList=entry('alone') + entry('whole'), isYaml=True, path=folder, toolList=['check'])
        self.assertIn('carries the files of its run', said)
        self.assertIn('a YAML file holds none', said)
        self.assertFalse(os.path.exists(folder), 'nothing written, not the one before it either')
        out = self.call('pack/export', entryList=entry('alone'), isYaml=True, path=folder, toolList=['check'])
        self.assertEqual([one['fileName'] for one in out['fileList']], ['alone.yaml'])
        seen = self.call('pack/inspect', path=out['fileList'][0]['path'], toolList=['check'])
        self.assertEqual([(one['kind'], one['key'], one['state']) for one in seen['entryList']], [('check-report', key_by['alone'], 'same')])

    def test_a_zip_naming_a_file_outside_its_folder_is_refused(self):
        """the report's own zip naming a file outside its run folder: refused, read alone (a file of the format
        before) or as the entry of a pack; a pack naming a file outside itself: refused whole; nothing written
        anywhere"""
        eid = self.failed_exec()
        path = os.path.join(self.out, 'r.zip')
        self.call('check/exec/export', id=eid, isExec=True, path=path)
        pack_file_by = zip_files(path)
        _report, _container, name = entry_read(path)
        entry = zip_files(pack_file_by[name])
        manifest = entry['resource.yaml'].decode('utf-8').replace('path: journal.jsonl', 'path: ../../journal.jsonl')
        self.assertIn('../../journal.jsonl', manifest)
        evil_entry = zip_bytes({**entry, 'resource.yaml': manifest.encode('utf-8'), 'run/../../journal.jsonl': b'{}\n'})
        # alone: a resource file as a version before packs wrote it
        alone = os.path.join(self.out, 'evil-alone.zip')
        with open(alone, 'wb') as stream:
            stream.write(evil_entry)
        self.assertIn('no path of a file', self.refused('file/open', path=alone, tool='check'))
        self.assertIn('no path of a file', self.refused('pack/inspect', path=alone, toolList=['check']))
        # the entry of a pack: said, never read
        in_pack = os.path.join(self.out, 'evil-entry.zip')
        zip_write(in_pack, {**pack_file_by, name: evil_entry})
        self.assertIn('no path of a file', self.refused('file/open', path=in_pack, tool='check'))
        refused = self.call('pack/inspect', path=in_pack, toolList=['check'])['refusedList']
        self.assertEqual([one['file'] for one in refused], [name])
        self.assertIn('no path of a file', refused[0]['why'])
        # a pack naming a file outside itself
        outside = os.path.join(self.out, 'evil-pack.zip')
        zip_write(outside, {**pack_file_by, '../../journal.jsonl': b'{}\n'})
        self.assertIn('outside itself', self.refused('file/open', path=outside, tool='check'))
        self.assertIn('outside itself', self.refused('pack/import', path=outside, toolList=['check']))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.project.root), 'journal.jsonl')))
        self.assertEqual(self.call('check/report/list')['reportList'], [])
