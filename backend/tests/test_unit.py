"""The parts alone: files that survive a crash, the operators, ids, the readings of the example."""
from __future__ import annotations

import os
import tempfile
import unittest

from dmt.mig.transform import RowError, step_list_apply
from dmt.util.fileio import Journal, jsonl_read, tail_cut
from dmt.util.ids import guid_partition_bound_list, guid_sort_key


class TestJournal(unittest.TestCase):
    def test_torn_line_is_skipped_then_cut(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, 'journal.jsonl')
        journal = Journal(path)
        journal.open_for_append()
        journal.append({'type': 'a'})
        journal.append({'type': 'b'})
        journal.close()
        with open(path, 'a') as f:
            f.write('{"type": "c", "half')  # the process died while writing
        event_list, bad = jsonl_read(path)
        self.assertEqual([one['type'] for one in event_list], ['a', 'b'])
        self.assertEqual(bad, 1)
        journal = Journal(path)
        journal.open_for_append()  # cuts the torn line before appending
        journal.append({'type': 'd'})
        journal.close()
        self.assertEqual([one['type'] for one in jsonl_read(path)[0]], ['a', 'b', 'd'])
        self.assertEqual(tail_cut(path), 0)


class TestTransform(unittest.TestCase):
    def test_ops(self):
        row = {'code': 'B-1'}
        self.assertEqual(step_list_apply('090-1234-5678', [{'op': 'digits'}], row), '09012345678')
        self.assertEqual(step_list_apply('CORP\\Taro.Yamada', [{'op': 'upn', 'domainMap': {'CORP': 'example.com'}}], row), 'taro.yamada@example.com')
        self.assertEqual(step_list_apply(2, [{'op': 'choice', 'map': {'1': 10, '2': 20}}], row), 20)
        self.assertEqual(step_list_apply('x', [{'op': 'format', 'template': '{code}/{value}'}], row), 'B-1/x')
        self.assertEqual(step_list_apply(None, [{'op': 'default', 'value': 'Legacy'}], row), 'Legacy')
        self.assertEqual(step_list_apply('abc', [{'op': 'text', 'name': 'only described'}], row), 'abc')
        with self.assertRaises(RowError):
            step_list_apply('x' * 60, [{'op': 'check-length', 'max': 50}], row)
        with self.assertRaises(RowError):
            step_list_apply(9, [{'op': 'choice', 'map': {'1': 10}}], row)
        self.assertIsNone(step_list_apply(9, [{'op': 'choice', 'map': {'1': 10}, 'onMissing': 'null'}], row))


class TestGuidOrder(unittest.TestCase):
    def test_partitions_cover_every_id_once(self):
        import uuid
        id_list = [str(uuid.uuid4()) for _ in range(2000)]
        bound = guid_partition_bound_list(8)
        seen = 0
        for index in range(8):
            lo = guid_sort_key(bound[index]) if bound[index] else None
            hi = guid_sort_key(bound[index + 1]) if bound[index + 1] else None
            seen += sum(1 for one in id_list if (lo is None or guid_sort_key(one) >= lo) and (hi is None or guid_sort_key(one) < hi))
        self.assertEqual(seen, 2000)

    def test_last_group_first(self):
        self.assertLess(guid_sort_key('ffffffff-ffff-ffff-ffff-000000000001'), guid_sort_key('00000000-0000-0000-0000-000000000002'))


class TestExampleModel(unittest.TestCase):
    def test_the_tables_of_the_example_read_as_a_schema(self):
        from dmt.example.build import example_schema_read
        from dmt.schema.snapshot_format import SchemaIndex
        for db, table in (('legacy', 'new_memberbasic'), ('cloud', 'new_member')):
            index = SchemaIndex(example_schema_read(db))
            self.assertEqual(len(index.table_list()), 7)
            self.assertTrue(index.table(table)['entitySet'])
            self.assertIn('new_systemuser_new_area', index.many_to_many_by_intersect)

    def test_range_bounds_up_to_256(self):
        from dmt.util.ids import range_count_fit
        self.assertEqual(len(guid_partition_bound_list(256)), 257)
        self.assertEqual(guid_partition_bound_list(16), guid_partition_bound_list(16))
        self.assertEqual(guid_partition_bound_list(2)[1], '00000000-0000-0000-0000-800000000000')
        self.assertEqual((range_count_fit(12), range_count_fit(300), range_count_fit(0)), (8, 256, 1))


if __name__ == '__main__':
    unittest.main()


class TestRegistryLoad(unittest.TestCase):
    def test_a_call_arriving_while_the_apis_load_waits_for_them(self):
        """the server loads the apis in the background as it starts: the first call of a client
        must not be answered from a registry that is only partly filled"""
        import os
        import subprocess
        import sys
        code = ("import threading\n"
                "from dmt.api import registry\n"
                "threading.Thread(target=registry._load, daemon=True).start()\n"
                "print(registry.api_call('api/list')['code'], registry.api_call('home/get')['code'])\n")
        out = subprocess.run([sys.executable, '-c', code], cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), '0 0', out.stderr)
