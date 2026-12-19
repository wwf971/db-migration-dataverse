"""One row of an action whole (dmt/check/check_row.py, doc/chk_impl_ui.md#a-row-whole): the rows read again now
through what the execution is bound to, every column of each table, each pair of columns judged again; what the
line holds alone when nothing can be read; a report as its file holds it. The Rust backend answers the same
(tests.test_rust_parity: TestCheckExecution, TestCheckReport); the pure part is the case of rust-common/check
row.rs (its tests)."""
from __future__ import annotations

import os
import tempfile
import uuid
from unittest import mock

from tests.backend_http import in_process
from tests.test_check import CheckCase, reading_marked, run_to_end

from dmt.api.registry import api_call
from dmt.check.check_row import WHY_REPORT, column_list_of, pair_list_of, read_list_of, row_whole
from dmt.driver.base import DriverError

SAME_NAME = {'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}


class TestRowWhole(CheckCase):
    def row(self, eid: str, action: str, row: str) -> dict:
        return self.call('check/exec/row', id=eid, action=action, row=row)

    def areas(self) -> list:
        """the areas of the source, every one in the target as it is (the example's own renamed one put back)"""
        legacy, cloud = self.store('legacy'), self.store('cloud')
        had = {row['new_areaid'].lower() for row in cloud.row_all('new_area')}
        source_list = legacy.row_all('new_area')
        cloud.bulk_insert('new_area', [row for row in source_list if row['new_areaid'].lower() not in had])
        for row in source_list:
            cloud.upsert('new_area', row['new_areaid'], {'new_name': row['new_name']}, mode='update')
        return source_list

    def lines(self, one, action: str) -> dict:
        """the first line of each outcome of an action"""
        out = {}
        for line in one.outcome_list(action, [], limit=1000)['outcomeList']:
            out.setdefault(line['outcome'], line)
        return out

    def test_a_row_found_by_its_id_is_read_again_and_judged_now(self):
        cloud = self.store('cloud')
        renamed = self.areas()[0]
        cloud.upsert('new_area', renamed['new_areaid'], {'new_name': renamed['new_name'] + '（改称）'}, mode='update')
        done = run_to_end(self.project, self.plan_of_pair('new_area', 'new_area', column=SAME_NAME))
        action = done.frozen()['actionList'][0]['id']
        got = self.row(done.id, action, renamed['new_areaid'].upper())
        self.assertEqual((got['by'], got['isRead'], got['isIndexed'], got['row']['outcome'], got['now']['outcome'], got['isChanged']), ('guid', True, False, 'different', 'different', False))
        # every column of each table, as the plan's tables describe it; the row of the source read whole
        self.assertIn('new_name', [one['logical'] for one in got['source']['columnList']])
        self.assertEqual(got['source']['columnList'][0]['logical'], 'new_areaid')
        self.assertTrue(set(one['logical'] for one in got['source']['columnList']) <= set(got['sourceRow']['valueBy']))
        # how its rows are found first, then the rule; the pair that differs with its values
        self.assertEqual([(pair['id'], pair['kind']) for pair in got['pairList']], [('id', 'identify'), ('c0', 'compare')])
        target = got['targetList'][0]
        self.assertEqual(target['judgeBy']['id'], {'state': 'same'})
        self.assertEqual(target['judgeBy']['c0'], {'state': 'differ', 'source': renamed['new_name'], 'target': renamed['new_name'] + '（改称）'})
        # changed in the target since it was checked: it judges otherwise now, and says so
        cloud.upsert('new_area', renamed['new_areaid'], {'new_name': renamed['new_name']}, mode='update')
        again = self.row(done.id, action, renamed['new_areaid'])
        self.assertEqual((again['now'], again['isChanged'], again['targetList'][0]['judgeBy']['c0']), ({'outcome': 'same'}, True, {'state': 'same'}))
        # gone from the target since: missing now, no row at the right
        cloud.delete('new_area', renamed['new_areaid'])
        gone = self.row(done.id, action, renamed['new_areaid'])
        self.assertEqual((gone['now'], gone['targetList'], gone['isChanged']), ({'outcome': 'missing'}, [], True))

    def test_rows_found_by_a_key_ambiguous_and_not_judged(self):
        cloud, legacy = self.store('cloud'), self.store('legacy')
        twice = cloud.row_all('new_propertymaster')[0]
        cloud.bulk_insert('new_propertymaster', [{'new_propertymasterid': str(uuid.uuid4()), 'new_code': twice['new_code'].lower(), 'new_name': 'the same code again'}])
        nameless = legacy.row_all('new_propertymaster')[1]
        legacy.bulk_insert('new_propertymaster', [{**nameless, 'new_propertymasterid': str(uuid.uuid4()), 'new_code': ''}])
        pid = self.plan_of_pair('new_propertymaster', 'new_propertymaster', identify={'from': 'inline', 'by': 'key', 'columnList': [{'source': 'new_code', 'target': 'new_code'}]}, column=SAME_NAME)
        done = run_to_end(self.project, pid)
        action = done.frozen()['actionList'][0]['id']
        line = self.lines(done, action)
        # ambiguous: each row it found judged against it, as when it was checked
        got = self.row(done.id, action, line['ambiguous']['id'])
        self.assertEqual((got['by'], got['isIndexed'], got['targetCount'], len(got['targetList']), got['now'], got['isChanged']), ('key', True, 2, 2, {'outcome': 'ambiguous'}, False))
        self.assertEqual([pair['id'] for pair in got['pairList']], ['k0', 'c0'])
        by_id = {one['id']: one for one in got['targetList']}
        self.assertEqual({one['judgeBy']['k0']['state'] for one in by_id.values()}, {'same'})
        again = next(one for tid, one in by_id.items() if tid != twice['new_propertymasterid'].lower())
        self.assertEqual((again['outcome'], again['outcomeBefore'], again['judgeBy']['c0']['target'], again['isChanged']), ('different', 'different', 'the same code again', False))
        # not judged, its key empty: said on the row of the source, nothing at the right
        failed = self.row(done.id, action, line['failed']['id'])
        self.assertEqual((failed['now']['cause'], failed['targetList'], failed['sourceRow']['judgeBy']['k0']['cause'], failed['isChanged']), ('key-empty', [], 'key-empty', False))
        # missing: the index of the whole target is a run's, so whether the key finds a row now is not said
        missing = self.row(done.id, action, line['missing']['id'])
        self.assertEqual((missing['now'], missing['targetList'], missing['isChanged']), (None, [], False))

    @in_process
    def test_what_cannot_be_read_now_is_the_line_and_why(self):
        cloud = self.store('cloud')
        renamed = self.areas()[1]
        cloud.upsert('new_area', renamed['new_areaid'], {'new_name': 'renamed'}, mode='update')
        done = run_to_end(self.project, self.plan_of_pair('new_area', 'new_area', column=SAME_NAME))
        action = done.frozen()['actionList'][0]['id']
        with mock.patch('dmt.check.check_exec.param_driver_open', side_effect=DriverError('the server went away')):
            got = self.row(done.id, action, renamed['new_areaid'])
        self.assertEqual((got['isRead'], got['now'], got['isChanged']), (False, None, False))
        self.assertIn('cannot be reached now: the server went away', got['readWhy'])
        # what the line holds: its pairs as recorded, the ids
        self.assertEqual(got['targetList'][0]['judgeBy'], {'id': {'state': 'same'}, 'c0': {'state': 'differ', 'source': renamed['new_name'], 'target': 'renamed'}})
        self.assertEqual(got['sourceRow']['valueBy'], {'new_areaid': renamed['new_areaid'].lower()})
        # a database refusing so wide a read: the columns the action reads, said so
        from dmt.driver.local import LocalDriver
        real = LocalDriver.row_get_many

        def narrow(driver, table, id_list, column_list):
            if len(column_list) > 2:
                raise DriverError('too many columns')
            return real(driver, table, id_list, column_list)
        with mock.patch.object(LocalDriver, 'row_get_many', narrow):
            narrowed = self.row(done.id, action, renamed['new_areaid'])
        self.assertEqual((narrowed['isRead'], narrowed['now']['outcome']), (True, 'different'))
        self.assertIn('too many columns', narrowed['readNote'])
        # a row the action does not have, a row count: errors of the call
        self.assertNotEqual(api_call('check/exec/row', {'id': done.id, 'action': action, 'row': 'nothing'}, self.ctx)['code'], 0)

    @in_process
    def test_a_column_no_row_answers_is_never_read(self):
        done = run_to_end(self.project, self.plan_of_pair('new_area', 'new_area', column=SAME_NAME))
        action = done.frozen()['actionList'][0]['id']
        row = self.lines(done, action)['same']
        with reading_marked({('new_area', 'createdon'): {'isValidForRead': False}}):
            got = self.row(done.id, action, row['id'])
        column = next(one for one in got['source']['columnList'] if one['logical'] == 'createdon')
        self.assertIn('not valid for read', column['readWhy'])
        self.assertNotIn('createdon', got['sourceRow']['valueBy'])

    def test_a_report_as_its_file_holds_it(self):
        cloud = self.store('cloud')
        renamed = self.areas()[2]
        cloud.upsert('new_area', renamed['new_areaid'], {'new_name': 'renamed'}, mode='update')
        done = run_to_end(self.project, self.plan_of_pair('new_area', 'new_area', column=SAME_NAME))
        action = done.frozen()['actionList'][0]['id']
        for more in ({'isPlan': True, 'isExec': True}, {'container': 'yaml'}):
            path = os.path.join(tempfile.mkdtemp(), 'report.zip')
            self.call('check/exec/export', id=done.id, path=path, **more)
            key = self.call('pack/import', path=path, toolList=['check'])['importedList'][0]['id']
            got = self.call('check/report/row', key=key, action=action, row=renamed['new_areaid'])
            self.assertEqual((got['isRead'], got['readWhy'], got['row']['outcome']), (False, WHY_REPORT, 'different'))
            self.assertEqual(got['targetList'][0]['judgeBy']['c0']['state'], 'differ')
            # the columns of its tables: the plan as frozen when the file holds it, else its primary id alone
            self.assertEqual(len(got['source']['columnList']) > 1, bool(more.get('isPlan')))


class TestRowWholeShape(CheckCase):
    """the pure part, on a spec written here: what rust-common/check row.rs answers of the same case"""

    SPEC = {'id': 'a1', 'name': 'Leases', 'kind': 'row-compare',
            'source': {'param': 'source', 'table': {'logical': 'new_lease', 'name': '賃貸契約', 'primaryId': 'new_leaseid'}},
            'target': {'param': 'target', 'table': {'logical': 'new_contract', 'name': '契約', 'primaryId': 'new_contractid'}},
            'identify': {'by': 'key', 'columnList': [{'source': 'new_number', 'target': 'new_contractnumber', 'stepList': []}]},
            'columnList': [{'id': 'c0', 'source': 'new_rent', 'target': 'new_rent', 'compare': 'same', 'judge': 'equal', 'stepList': [], 'targetStepList': [], 'label': 'the same value'},
                           {'id': 'c1', 'source': 'new_memo', 'target': None, 'compare': 'ignore', 'judge': 'ignore', 'stepList': [{'op': 'abandon'}], 'label': 'not compared'}],
            'leftOutList': [{'index': 2, 'source': 'new_gone', 'target': 'new_gone', 'compare': 'same', 'why': 'the source table has no column new_gone'}],
            'readSource': [{'logical': 'new_number', 'isLookup': False}, {'logical': 'new_rent', 'isLookup': False}], 'readTarget': []}

    def test_the_pairs_of_an_action(self):
        self.assertEqual(pair_list_of(self.SPEC), [
            {'id': 'k0', 'kind': 'identify', 'by': 'key', 'source': 'new_number', 'target': 'new_contractnumber'},
            {'id': 'c0', 'kind': 'compare', 'source': 'new_rent', 'target': 'new_rent', 'compare': 'same', 'judge': 'equal', 'label': 'the same value'},
            {'id': 'c1', 'kind': 'compare', 'source': 'new_memo', 'target': None, 'compare': 'ignore', 'judge': 'ignore', 'label': 'not compared'},
            {'id': 'l2', 'kind': 'compare', 'source': 'new_gone', 'target': 'new_gone', 'compare': 'same', 'judge': 'left-out', 'label': '', 'reason': 'the source table has no column new_gone'}])

    def test_the_columns_of_a_table_and_what_is_read(self):
        column_list = column_list_of({'columnList': [{'logical': 'new_rent', 'name': '賃料', 'type': 'Money'}, {'logical': 'to', 'type': 'PartyList'}, {'logical': 'new_owner', 'type': 'Lookup'},
                                                     {'logical': 'new_old', 'type': 'String'}]}, 'new_leaseid', {'columnList': [{'logical': 'new_rent'}, {'logical': 'to'}, {'logical': 'new_owner'}]})
        self.assertEqual([(one['logical'], one.get('readWhy', '')[:12]) for one in column_list], [('new_leaseid', ''), ('new_rent', ''), ('to', 'a party list'), ('new_owner', ''), ('new_old', 'not in its d')])
        self.assertEqual(read_list_of(column_list, [{'logical': 'new_number', 'isLookup': False}], 'new_leaseid'),
                         [{'logical': 'new_rent', 'isLookup': False}, {'logical': 'new_owner', 'isLookup': True}, {'logical': 'new_number', 'isLookup': False}])

    def test_a_line_alone(self):
        line = {'id': 'S1', 'outcome': 'ambiguous', 'key': 'c-3', 'targetIdList': ['t3', 't4'], 'targetCount': 3, 'keyValue': {'new_number': 'C-3'},
                'candidateList': [{'targetId': 't3', 'outcome': 'same'}, {'targetId': 't4', 'outcome': 'different', 'diff': [{'column': 'new_rent', 'source': 1, 'target': 2}], 'isFilteredTarget': True}]}
        got = row_whole(self.SPEC, {'source': [], 'target': []}, line, why='nothing reached')
        self.assertEqual((got['isRead'], got['readWhy'], got['targetCount'], got['sourceRow']['valueBy']), (False, 'nothing reached', 3, {'new_leaseid': 's1', 'new_number': 'C-3'}))
        self.assertEqual(got['targetList'], [
            {'id': 't3', 'valueBy': {'new_contractid': 't3'}, 'judgeBy': {'k0': {'state': 'same'}, 'c0': {'state': 'same'}}, 'outcome': 'same'},
            {'id': 't4', 'valueBy': {'new_contractid': 't4'}, 'judgeBy': {'k0': {'state': 'same'}, 'c0': {'state': 'differ', 'source': 1, 'target': 2}}, 'outcome': 'different', 'isFilteredTarget': True}])
        refused = row_whole(self.SPEC, {'source': [], 'target': []}, {'id': 's5', 'outcome': 'failed', 'cause': 'step-refused', 'reason': 'new_rent: too long', 'column': 'new_rent', 'side': 'source',
                                                                     'value': 'x', 'step': {'index': 0, 'op': 'check-length'}, 'targetId': 't5'}, why='-')
        self.assertEqual(refused['targetList'][0]['judgeBy']['c0'], {'state': 'not-judged', 'reason': 'new_rent: too long', 'cause': 'step-refused', 'column': 'new_rent', 'side': 'source', 'value': 'x',
                                                                      'step': {'index': 0, 'op': 'check-length'}})
        empty = row_whole(self.SPEC, {'source': [], 'target': []}, {'id': 's4', 'outcome': 'failed', 'cause': 'key-empty', 'reason': 'its key is empty: new_number', 'columnList': ['new_number']}, why='-')
        self.assertEqual((empty['sourceRow']['judgeBy'], empty['targetList']), ({'k0': {'state': 'not-judged', 'reason': 'its key is empty: new_number', 'cause': 'key-empty'}}, []))
