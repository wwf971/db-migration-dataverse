"""Where the data is, and who changes it: the example data a data folder of the workspace managed by the
tool (added, reset, removed as a whole; doc/dmt_impl_example.md), the data folders of a workspace
(dmt/core/data_folder.py), the connections in the order a person gives them (rank), the graph of the
accounts and the pools, and one window of a data folder writing at a time (dmt/core/app_instance.py)."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from dmt.api.registry import ApiContext, api_call
from dmt.core import app_instance
from dmt.core.app_instance import AppInstance
from dmt.core.data_folder import data_folder_list
from dmt.core.error import DmtError
from dmt.core.graph import base_graph
from dmt.core.project import project_init
from dmt.core.resource import ConnectionStore, PoolStore
from dmt.example.build import EXPLAIN_DOC, example_add, example_remove, example_reset, example_state
from dmt.schema import frontend_object_write
from dmt.util.fileio import text_write_atomic


class ExampleDataCase(unittest.TestCase):
    """one workspace, the example added to it beside a connection of a person's own (row count small: the example is built whole)"""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-test-data-')
        cls.project = project_init(cls.root, 'test')
        ConnectionStore(cls.project).create({'id': 'mine', 'name': 'Mine', 'method': 'webapi', 'url': 'https://org.example.com', 'auth': {'kind': 'none'}})
        cls.made = example_add(cls.project, row_count=20)

    @classmethod
    def tearDownClass(cls):
        from dmt.driver.local import local_store_forget
        for side in ('source', 'target'):
            local_store_forget(cls.project.path('example', 'local-db', side))
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_1_the_example_lies_in_its_partition_and_its_folder_with_a_check_plan_run(self):
        state = example_state(self.project)
        self.assertTrue(state['isPresent'])
        self.assertTrue(state['isComplete'])
        # its resources: databases, connections, a pool, a schema, a plan, an execution, diagrams, a check plan and its execution
        for kind in ('database', 'connection', 'pool', 'mig-schema', 'mig-plan', 'mig-exec', 'diagram', 'check-plan', 'check-exec'):
            self.assertGreaterEqual(state['countByKind'].get(kind, 0), 1, kind)
        self.assertTrue(os.path.isdir(self.project.path('example', 'local-db', 'source')))
        self.assertTrue(os.path.isfile(self.project.path('example', 'doc', 'explain.md')))
        self.assertTrue(os.path.isfile(self.project.path('example', 'example.yaml')))
        # nothing of it in the workspace itself
        self.assertFalse(os.path.exists(self.project.path('local-db')))
        self.assertFalse(os.path.exists(os.path.join(self.project.doc_dir, 'explain.md')))
        # the check execution was run: its report is there
        from dmt.check.check_exec import exec_list
        self.assertTrue(any(one.get('isExample') and one.get('hasReport') for one in exec_list(self.project)))
        # added twice: refused
        with self.assertRaises(DmtError):
            example_add(self.project, row_count=20)

    def test_2_the_data_folders_say_where_each_partition_lies(self):
        folder = data_folder_list(self.project)
        self.assertEqual([one['id'] for one in folder['folderList']], ['example', 'real'])
        example, real = folder['folderList']
        self.assertTrue(example['isManaged'] and not example['isDefault'])
        self.assertTrue(real['isDefault'] and not real['isManaged'])
        self.assertEqual(real['resourceCount'], 1)
        self.assertTrue(example['dir'].endswith(os.path.join('item', 'example')))
        self.assertEqual(example['fileDir'], self.project.path('example'))

    def test_3_reset_makes_it_again_and_leaves_your_data(self):
        ids_before = {one['id'] for one in ConnectionStore(self.project).list() if one.get('isExample')}
        example_reset(self.project)
        connection_list = ConnectionStore(self.project).list()
        self.assertIn('mine', [one['id'] for one in connection_list])
        ids_after = {one['id'] for one in connection_list if one.get('isExample')}
        self.assertEqual(len(ids_after), len(ids_before))
        self.assertFalse(ids_after & ids_before, 'the example is made anew, with new ids')
        self.assertEqual(example_state(self.project)['rowCount'], 20)

    def test_4_remove_takes_its_partition_its_run_data_and_its_folder(self):
        databases_before = dict(self.project.workspace.metadata.get('databaseById') or {})
        self.assertTrue(databases_before)
        out = example_remove(self.project)
        self.assertGreater(out['removedCount'], 0)
        state = example_state(self.project)
        self.assertFalse(state['isPresent'])
        self.assertFalse(os.path.exists(self.project.path('example')))
        self.assertFalse(os.path.exists(self.project.path('run', 'example')))
        self.assertEqual([one['id'] for one in ConnectionStore(self.project).list()], ['mine'])
        # what the entry said of its databases is gone with them
        self.assertEqual(self.project.workspace.metadata.get('databaseById') or {}, {})
        self.assertEqual([one['id'] for one in data_folder_list(self.project)['folderList']], ['real'])
        # added again, it is a data folder again
        example_add(self.project, row_count=20)
        self.assertTrue(example_state(self.project)['isPresent'])


class ExampleLayoutBeforeCase(unittest.TestCase):
    """an example made before it had a folder of its own: its local databases and its document in the workspace"""

    def test_removing_it_takes_what_it_left_in_the_workspace_and_nothing_of_yours(self):
        root = tempfile.mkdtemp(prefix='dmt-test-before-')
        try:
            project = project_init(root, 'test')
            connections = ConnectionStore(project)
            os.makedirs(project.path('local-db', 'source'))
            os.makedirs(project.path('mine-db'))
            connections.create({'id': 'old', 'method': 'local', 'url': './local-db/source', 'isExample': True})
            connections.create({'id': 'mine', 'method': 'local', 'url': './mine-db'})
            text_write_atomic(os.path.join(project.doc_dir, 'explain.md'), EXPLAIN_DOC)
            text_write_atomic(os.path.join(project.doc_dir, 'mine.md'), '# mine\n')
            example_remove(project)
            self.assertFalse(os.path.exists(project.path('local-db')))
            self.assertFalse(os.path.exists(os.path.join(project.doc_dir, 'explain.md')))
            self.assertTrue(os.path.isdir(project.path('mine-db')))
            self.assertTrue(os.path.isfile(os.path.join(project.doc_dir, 'mine.md')))
            self.assertEqual([one['id'] for one in connections.list()], ['mine'])
        finally:
            shutil.rmtree(root, ignore_errors=True)


class ConnectionOrderCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='dmt-test-rank-')
        self.project = project_init(self.root, 'test')
        self.store = ConnectionStore(self.project)
        for one in ('a', 'b', 'c', 'd'):
            self.store.create({'id': one, 'method': 'webapi', 'url': f'https://{one}.example.com', 'auth': {'kind': 'none'}})

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def order(self):
        return [one['id'] for one in self.store.list()]

    def test_a_connection_is_put_before_after_or_last_and_only_its_rank_changes(self):
        self.assertEqual(self.order(), ['a', 'b', 'c', 'd'])
        self.store.move('d', before='b')
        self.assertEqual(self.order(), ['a', 'd', 'b', 'c'])
        rank_before = {one['id']: one['rank'] for one in self.store.list()}
        self.store.move('a', after='c')
        self.assertEqual(self.order(), ['d', 'b', 'c', 'a'])
        rank_after = {one['id']: one['rank'] for one in self.store.list()}
        self.assertEqual({key for key in rank_after if rank_after[key] != rank_before[key]}, {'a'})
        self.store.move('d')
        self.assertEqual(self.order(), ['b', 'c', 'a', 'd'])
        # a new one is last, whatever the others' ranks
        self.store.create({'id': 'e', 'method': 'webapi', 'url': 'https://e.example.com', 'auth': {'kind': 'none'}})
        self.assertEqual(self.order()[-1], 'e')
        answer = api_call('connection/move', {'id': 'e', 'before': 'b'}, ApiContext(self.root))
        self.assertEqual(answer['code'], 0, answer)
        self.assertEqual(self.order()[0], 'e')

    def test_connections_and_pools_are_things_of_trees_in_the_graph(self):
        from dmt.core.resource import DatabaseStore
        DatabaseStore(self.project).create({'id': 'db', 'connection': 'a'})
        DatabaseStore(self.project).update('db', {'connectionList': ['a', 'b']})
        pool = PoolStore(self.project).create({'database': 'db', 'connectionList': ['b', 'a']})
        node_list, _ = base_graph(self.project, '/check')
        by = {one['path']: one for one in node_list}
        self.assertTrue(by['/connection']['hasTree'])
        self.assertEqual(by['/connection/a']['treeKey'], 'connection:a')
        self.assertTrue(by['/pool']['hasTree'] and by['/pool']['isTree'])
        self.assertEqual(by[f'/pool/{pool["id"]}']['connectionList'], ['b', 'a'])
        self.assertEqual(by[f'/pool/{pool["id"]}']['treeKey'], f'pool:{pool["id"]}')


class OneWindowCase(unittest.TestCase):
    """two backends serving windows on one data folder: one writes"""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix='dmt-test-home-')

    def tearDown(self):
        frontend_object_write.WRITE_GUARD = None
        shutil.rmtree(self.home, ignore_errors=True)

    def test_the_first_window_holds_the_lease_and_a_click_takes_it(self):
        first, second = AppInstance(self.home), AppInstance(self.home)
        second.id = f'{second.id}-b'
        first.start()
        second.start()
        try:
            self.assertTrue(first.state()['isHolder'])
            state = second.state()
            self.assertFalse(state['isHolder'])
            self.assertEqual([one['id'] for one in state['otherList']], [first.id])
            first.write_check()
            with self.assertRaises(DmtError) as caught:
                second.write_check()
            self.assertEqual(caught.exception.code, -3)
            # a click on the cover of the second
            second.take()
            self.assertTrue(second.state()['isHolder'])
            with self.assertRaises(DmtError):
                first.write_check()
            # the one holding it ends: the other one takes it at once
            second.stop()
            self.assertTrue(first.state()['isHolder'])
            self.assertEqual(first.state()['otherList'], [])
        finally:
            first.stop()
            second.stop()

    def test_a_write_of_a_frontend_object_asks_for_the_lease(self):
        root = tempfile.mkdtemp(prefix='dmt-test-guard-')
        try:
            project = project_init(root, 'test')
            refused = []

            def guard():
                refused.append(True)
                raise app_instance.conflict('another window works on this data folder now')
            frontend_object_write.WRITE_GUARD = guard
            with self.assertRaises(DmtError):
                ConnectionStore(project).create({'id': 'x', 'method': 'webapi', 'url': 'https://x.example.com', 'auth': {'kind': 'none'}})
            self.assertTrue(refused)
            frontend_object_write.WRITE_GUARD = None
            ConnectionStore(project).create({'id': 'x', 'method': 'webapi', 'url': 'https://x.example.com', 'auth': {'kind': 'none'}})
        finally:
            frontend_object_write.WRITE_GUARD = None
            shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
