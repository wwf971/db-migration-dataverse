"""What a migration check found as an Excel workbook (doc/chk_impl.md#the-rows-as-an-excel-workbook,
dmt/check/check_excel_export.py on dmt/util/fast_xlsx.py): of an execution and of a report, a sheet per
action chosen in the order chosen, the rows of the outcomes chosen side by side, a sheet Summary linking
to each; read back with openpyxl, as Excel reads it."""
from __future__ import annotations

import base64
import io
import os
import shutil
import tempfile
import uuid

from tests.test_check import CheckCase, run_to_end

from dmt.check.check_plan import plan_action_add


def book_read(source):
    from openpyxl import load_workbook
    return load_workbook(source if isinstance(source, str) else io.BytesIO(source))


def rows_of(sheet) -> list:
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


class TestCheckExcelExport(CheckCase):
    def setUp(self):
        super().setUp()
        self.out = tempfile.mkdtemp(prefix='dmt-test-check-excel-')
        # a code twice in the target (ambiguous), a row of no code in the source (not judged), a name changed
        # in the target (different), a row gone from the target (missing)
        cloud, legacy = self.store('cloud'), self.store('legacy')
        row_list = cloud.row_all('new_propertymaster')
        cloud.bulk_insert('new_propertymaster', [{'new_propertymasterid': str(uuid.uuid4()), 'new_code': row_list[0]['new_code'].lower(), 'new_name': 'the same code again'}])
        cloud.upsert('new_propertymaster', row_list[2]['new_propertymasterid'], {'new_name': '=1+1'}, mode='update')
        self.changed_code = row_list[2]['new_code']
        legacy.bulk_insert('new_propertymaster', [{**legacy.row_all('new_propertymaster')[1], 'new_propertymasterid': str(uuid.uuid4()), 'new_code': ''}])
        self.pid = self.plan_of_pair('new_propertymaster', 'new_propertymaster', name='Masters "by code" & <name>',
                                     identify={'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_code', 'target': 'new_code'}]},
                                     column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]})
        plan_action_add(self.project, self.pid, {'action': {'kind': 'row-compare', 'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_area'}}})
        plan_action_add(self.project, self.pid, {'action': {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'table': 'new_room'}}})
        self.done = run_to_end(self.project, self.pid, 'checked once')
        self.action_list = self.call('check/exec/get', id=self.done.id)['actionList']
        self.master, self.area = self.action_list[0], self.action_list[1]

    def tearDown(self):
        shutil.rmtree(self.out, ignore_errors=True)
        super().tearDown()

    def refused(self, api_name: str, **param) -> str:
        from dmt.api.registry import api_call
        answer = api_call(api_name, param, self.ctx)
        self.assertNotEqual(answer['code'], 0, f'{api_name} was allowed')
        return answer['message']

    def test_an_execution_is_written_a_sheet_per_action_side_by_side(self):
        count = self.master['count']
        self.assertTrue(count['different'] and count['ambiguous'] and count['failed'], count)
        path = os.path.join(self.out, 'sub', 'result.xlsx')
        out = self.call('check/exec/excel/export', id=self.done.id, path=path, actionList=[
            {'id': self.area['id'], 'outcomeList': ['same']}, {'id': self.master['id'], 'outcomeList': ['different', 'ambiguous', 'failed']}])
        self.assertEqual((out['path'], out['sheetCount'], out['isCut']), (path, 3, False))
        book = book_read(path)
        # the sheets in the order asked, after the summary; a name Excel refuses made one it takes
        self.assertEqual(book.sheetnames[0], 'Summary')
        self.assertEqual(len(book.sheetnames), 3)
        self.assertEqual(book.sheetnames[2], 'Masters "by code" & <name>')
        summary = rows_of(book['Summary'])
        self.assertEqual(summary[0][0], 'Migration check result: checked once')
        self.assertEqual(summary[3], ['No.', 'Check item', 'Sheet', 'Source table', 'Target table', 'Checked', 'Same', 'Different', 'Missing', 'Ambiguous', 'Not judged', 'Exported outcomes', 'Exported rows'])
        self.assertEqual(summary[5][:5], [2, 'Masters "by code" & <name>', book.sheetnames[2], 'new_propertymaster', 'new_propertymaster'])
        self.assertEqual(summary[5][5:11], [count[key] for key in ('checked', 'same', 'different', 'missing', 'ambiguous', 'failed')])
        self.assertEqual(summary[5][11], 'different, ambiguous, failed')
        # a name of a sheet is a link to it; the heading frozen and filtered
        self.assertEqual(book['Summary']['C6'].hyperlink.location, "'Masters \"by code\" & <name>'!A1")
        self.assertEqual((book['Summary'].freeze_panes, book['Summary'].auto_filter.ref), ('A5', 'A4:M6'))
        sheet = book[book.sheetnames[2]]
        rows = rows_of(sheet)
        self.assertEqual(rows[0][0], 'Check item: Masters "by code" & <name>  (new_propertymaster → new_propertymaster)')
        self.assertEqual(rows[1][0], 'Exported outcomes: different, ambiguous, failed')
        # the source at the left, the target at the right: the row, what finds it, the columns something is wrong in
        self.assertTrue(rows[2][1].startswith('Source: ') and rows[2][4].startswith('Target: '), rows[2])
        self.assertEqual([text.split('\n')[0] for text in rows[3]], ['Outcome', 'Source row', rows[3][2].split('\n')[0], rows[3][3].split('\n')[0], 'Target row', rows[3][5].split('\n')[0], rows[3][6].split('\n')[0]])
        self.assertIn('[Finds the row]', rows[3][2])
        self.assertIn('B3:D3', [str(one) for one in sheet.merged_cells.ranges])
        self.assertEqual((sheet.freeze_panes, sheet.auto_filter.ref), ('A5', f'A4:G{len(rows)}'))
        by_outcome = {}
        for row in rows[4:]:
            by_outcome.setdefault(row[0], []).append(row)
        self.assertEqual(sorted(by_outcome), ['ambiguous', 'different', 'failed'])
        # a row that differs: what was expected at the left, what was found at the right, never a formula
        different = by_outcome['different'][0]
        self.assertEqual((different[2], different[6]), (self.changed_code, '=1+1'))
        self.assertEqual(sheet.cell(5 + rows[4:].index(different), 7).data_type, 's')
        # a row that found two: a line each, its own words repeated beside them
        self.assertEqual(len(by_outcome['ambiguous']), 2)
        self.assertEqual(by_outcome['ambiguous'][0][:4], by_outcome['ambiguous'][1][:4])
        self.assertIn('the same code again', [row[6] for row in by_outcome['ambiguous']])
        # a row that was not looked for has no row at the right
        self.assertEqual(by_outcome['failed'][0][4], 'No row of the target')
        # the other sheet holds what was asked of its action alone: a row that is the same is kept as the two
        # ids alone, so it is a line of ＝ between them
        same = rows_of(book[book.sheetnames[1]])
        self.assertEqual({row[0] for row in same[4:]}, {'same'})
        self.assertEqual(len(same) - 4, self.area['count']['same'])
        self.assertEqual(summary[4][12], self.area['count']['same'])
        self.assertTrue(same[4][1] and same[4][2])
        # the lines written, of every sheet
        self.assertEqual(out['rowCount'], len(rows) - 4 + len(same) - 4)

    def test_in_japanese_without_a_summary_and_downloaded(self):
        out = self.call('check/exec/excel/export', id=self.done.id, language='ja', includeSummary=False, fileName='結果.xlsx',
                        actionList=[{'id': self.master['id'], 'outcomeList': ['different']}])
        self.assertEqual((out['fileName'], out['sheetCount']), ('結果.xlsx', 1))
        got = self.call('check/excel/download', exportId=out['exportId'])
        self.assertEqual(got['fileName'], '結果.xlsx')
        book = book_read(base64.b64decode(got['base64']))
        self.assertEqual(len(book.sheetnames), 1)
        rows = rows_of(book.worksheets[0])
        self.assertTrue(rows[0][0].startswith('検証項目: '), rows[0][0])
        self.assertEqual((rows[1][0], rows[3][0], rows[4][0]), ('出力対象: 不一致', '判定', '不一致'))
        self.assertEqual(book.worksheets[0]['A5'].font.name, 'Yu Gothic UI')

    def test_a_report_file_is_written_the_same_when_it_carries_its_rows(self):
        asked = [{'id': self.master['id'], 'outcomeList': ['failed', 'different', 'missing', 'ambiguous', 'same']}]
        from_exec = os.path.join(self.out, 'exec.xlsx')
        self.call('check/exec/excel/export', id=self.done.id, path=from_exec, actionList=asked)
        whole, alone = os.path.join(self.out, 'whole.zip'), os.path.join(self.out, 'alone.zip')
        self.call('check/exec/export', id=self.done.id, isExec=True, path=whole)
        self.call('check/exec/export', id=self.done.id, path=alone)
        key = self.call('file/open', path=whole, tool='check')['key']
        from_report = os.path.join(self.out, 'report.xlsx')
        out = self.call('check/report/excel/export', key=key, path=from_report, actionList=asked)
        one, two = book_read(from_exec), book_read(from_report)
        self.assertEqual(one.sheetnames, two.sheetnames)
        # the same rows, said of a report instead of an execution (a report keeps the columns of an action
        # without their display names: its heads say the logical ones); the outcomes in the order the rows are listed in
        self.assertEqual(rows_of(one[one.sheetnames[1]])[4:], rows_of(two[two.sheetnames[1]])[4:])
        # every row checked is there, a row that found two on two lines
        self.assertEqual(len({row[1] for row in rows_of(one[one.sheetnames[1]])[4:]}), self.master['count']['checked'])
        self.assertEqual(out['rowCount'], self.master['count']['checked'] + 1)
        self.assertEqual(rows_of(two[two.sheetnames[1]])[1][0], 'Exported outcomes: different, missing, ambiguous, failed, same')
        self.assertEqual(rows_of(two['Summary'])[1][0].split(' · ')[0], 'Report')
        # a file written without the execution holds no rows to write
        key = self.call('file/open', path=alone, tool='check')['key']
        self.assertIn('holds no execution', self.refused('check/report/excel/export', key=key, actionList=asked))

    def test_a_cell_with_nothing_wrong_says_its_value_or_an_equal_sign(self):
        # a second column compared, the same in the row whose name differs: the run keeps what it holds
        pid = self.plan_of_pair('new_propertymaster', 'new_propertymaster', identify={'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_code', 'target': 'new_code'}]},
                                column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}, {'source': 'new_code', 'target': 'new_code', 'compare': 'same'}]})
        done = run_to_end(self.project, pid)
        aid = self.call('check/exec/get', id=done.id)['actionList'][0]['id']
        kept = next(row for row in done.outcome_list(aid, ['different'])['outcomeList'] if row['keyValue']['new_code'] == self.changed_code)
        self.assertEqual(kept['same'], [{'column': 'new_code', 'source': self.changed_code, 'target': self.changed_code}])
        said = {}
        for same_cell in (None, 'equal'):
            path = os.path.join(self.out, f'{same_cell}.xlsx')
            self.call('check/exec/excel/export', id=done.id, includeSummary=False, path=path, actionList=[{'id': aid, 'outcomeList': ['different', 'ambiguous']}],
                      **({'sameCell': same_cell} if same_cell else {}))
            rows = rows_of(book_read(path).worksheets[0])
            head = rows[3]
            key_at = [index for index, text in enumerate(head) if '[Finds the row]' in (text or '')]
            code_at = [index for index, text in enumerate(head) if 'new_code' in (text or '') and '[Finds the row]' not in text]
            self.assertEqual((len(key_at), len(code_at)), (2, 2), head)
            row = next(row for row in rows[4:] if row[0] == 'different' and row[key_at[0]] == self.changed_code)
            said[same_cell] = [row[key_at[1]], row[code_at[0]], row[code_at[1]]]
        # its value to begin with: the key the row was found by in the words of the source, the column the same as the run kept it
        self.assertEqual(said[None], [self.changed_code] * 3)
        self.assertEqual(said['equal'], ['＝'] * 3)
        self.assertIn('sameCell is value or equal', self.refused('check/exec/excel/export', id=done.id, sameCell='both', actionList=[{'id': aid}]))

    def test_what_cannot_be_written_is_refused(self):
        eid, aid = self.done.id, self.master['id']
        self.assertIn('choose at least one action', self.refused('check/exec/excel/export', id=eid, actionList=[]))
        self.assertIn('unknown action', self.refused('check/exec/excel/export', id=eid, actionList=[{'id': 'nothing', 'outcomeList': ['different']}]))
        self.assertIn('choose at least one outcome', self.refused('check/exec/excel/export', id=eid, actionList=[{'id': aid, 'outcomeList': []}]))
        self.assertIn('an outcome is one of', self.refused('check/exec/excel/export', id=eid, actionList=[{'id': aid, 'outcomeList': ['wrong']}]))
        self.assertIn('Excel language must be en or ja', self.refused('check/exec/excel/export', id=eid, language='fr', actionList=[{'id': aid}]))
        self.assertTrue(self.refused('check/exec/excel/export', id=eid, fileName='a/b.xlsx', actionList=[{'id': aid}]))
        self.assertTrue(self.refused('check/excel/download', exportId='nothing'))
        # no outcome said: the rows that are a problem
        out = self.call('check/exec/excel/export', id=eid, includeSummary=False, path=os.path.join(self.out, 'default.xlsx'), actionList=[{'id': aid}])
        self.assertEqual(rows_of(book_read(out['path']).worksheets[0])[1][0], 'Exported outcomes: different, missing, ambiguous, failed')
