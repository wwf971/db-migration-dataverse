"""Where the data is, and who changes it: example instances, each a data folder of the workspace managed
by the tool (added, reset, removed whole; doc/dmt_impl_example.md), the data folders of a workspace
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
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.example.build import example_add, example_list, example_remove, example_reset
from dmt.schema import frontend_object_write


class ExampleDataCase(unittest.TestCase):
    """one workspace holding a connection of a person's own and three example instances: small-1, small-2,
    medium-1 (doc/dmt_impl_example.md#instances)"""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-test-data-')
        cls.project = project_init(cls.root, 'test')
        ConnectionStore(cls.project).create({'id': 'mine', 'name': 'Mine', 'method': 'webapi', 'url': 'https://org.example.com', 'auth': {'kind': 'none'}})
        cls.made = {one: example_add(cls.project, type_id) for one, type_id in (('small-1', 'small'), ('small-2', 'small'), ('medium-1', 'medium'))}

    @classmethod
    def tearDownClass(cls):
        from dmt.driver.local import local_store_forget
        for instance in ('small-1', 'small-2', 'medium-1'):
            for side in ('source', 'target'):
                local_store_forget(cls.project.path('example', instance, 'local-db', side))
        shutil.rmtree(cls.root, ignore_errors=True)

    def instance(self, name: str) -> dict:
        return next(one for one in example_list(self.project)['instanceList'] if one['instance'] == name)

    def test_1_each_instance_lies_in_a_folder_of_its_own_with_a_check_plan_run(self):
        self.assertEqual({one: made['instance'] for one, made in self.made.items()}, {'small-1': 'small-1', 'small-2': 'small-2', 'medium-1': 'medium-1'})
        for name in ('small-1', 'small-2', 'medium-1'):
            one = self.instance(name)
            self.assertTrue(one['isComplete'], name)
            for kind in ('database', 'connection', 'pool', 'mig-plan', 'mig-exec', 'check-plan', 'check-exec'):
                self.assertGreaterEqual(one['countByKind'].get(kind, 0), 1, (name, kind))
            self.assertTrue(one['itemDir'].endswith(os.path.join('item', 'example', name)))
            self.assertTrue(os.path.isdir(self.project.path('example', name, 'local-db', 'source')))
            self.assertTrue(os.path.isfile(self.project.path('example', name, 'example.yaml')))
        self.assertTrue(os.path.isfile(self.project.path('example', 'small-1', 'doc', 'explain.md')))
        # every resource of an instance lies in its folder, says which, and is named by its short label
        for one in DatabaseStore(self.project).list():
            if one['id'] == 'mine':
                continue
            self.assertEqual(one['partition'], f'example/{one["example"]["instance"]}')
            self.assertTrue(one['name'].startswith({'small-1': 'S1 ', 'small-2': 'S2 ', 'medium-1': 'M1 '}[one['example']['instance']]), one['name'])
        node = {one['path']: one for one in api_call('project/graph', {}, ApiContext(self.root))['data']['nodeList']}
        database = self.made['medium-1']['database']['source']
        self.assertEqual(node[f'/database/{database}']['exampleInstance'], 'medium-1')
        # the check executions were run: their reports are there
        from dmt.check.check_exec import exec_list
        self.assertEqual(sum(1 for one in exec_list(self.project) if one.get('isExample') and one.get('hasReport')), 3)
        # an instance named twice is refused; a type no version makes too
        with self.assertRaises(DmtError):
            example_add(self.project, 'small', instance='small-1')
        with self.assertRaises(DmtError):
            example_add(self.project, 'large')

    def test_2_the_data_folders_are_your_data_then_each_instance(self):
        folder = data_folder_list(self.project)
        self.assertEqual([one['id'] for one in folder['folderList']], ['real', 'example/medium-1', 'example/small-1', 'example/small-2'])
        real, medium = folder['folderList'][:2]
        self.assertTrue(real['isDefault'] and not real['isManaged'])
        self.assertEqual(real['resourceCount'], 1)
        self.assertTrue(medium['isManaged'] and not medium['isDefault'])
        self.assertEqual((medium['label'], medium['example']['type']), ('Medium 1', 'medium'))
        self.assertEqual(medium['fileDir'], self.project.path('example', 'medium-1'))

    def test_3_reset_makes_one_instance_again_and_leaves_the_others(self):
        other_before = {one['id'] for one in ConnectionStore(self.project).list() if one['partition'] != 'example/small-2'}
        ids_before = {one['id'] for one in ConnectionStore(self.project).list() if one['partition'] == 'example/small-2'}
        out = example_reset(self.project, 'small-2')
        self.assertEqual(out['instance'], 'small-2')
        connection_list = ConnectionStore(self.project).list()
        self.assertEqual({one['id'] for one in connection_list if one['partition'] != 'example/small-2'}, other_before)
        ids_after = {one['id'] for one in connection_list if one['partition'] == 'example/small-2'}
        self.assertEqual(len(ids_after), len(ids_before))
        self.assertFalse(ids_after & ids_before, 'the instance is made anew, with new ids')

    def test_4_remove_takes_an_instance_whole_whatever_was_changed_in_it(self):
        from dmt.mig.mig_exec import MigExec
        from dmt.mig.mig_plan import plan_create
        call = lambda name, **arg: api_call(name, arg, ApiContext(self.root))  # noqa: E731
        made = self.made['small-1']
        # changed, made in, removed from, run: what a person does to an example after it is made
        DatabaseStore(self.project).update(made['database']['source'], {'description': 'changed by a person'})
        later = plan_create(self.project, made['database']['source'], made['database']['target'], 'made later', table_list=['new_area'])
        self.assertEqual(later['partition'], 'example/small-1')
        self.assertEqual(call('diagram/remove', id=next(one['id'] for one in call('diagram/list')['data']['diagramList'] if one['partition'] == 'example/small-1'))['code'], 0)
        one = MigExec(self.project, made['exec'])
        for step in one.step_list():
            if step['kind'] == 'manual':
                one.manual_done(step['id'])
        self.assertEqual(one.run({})['reason'], 'completed')
        self.assertTrue(os.path.isdir(self.project.path('run', 'example', 'small-1')))
        database_list = set(made['database'].values())
        self.assertTrue(database_list <= set(self.project.workspace.metadata.get('databaseById') or {}))
        others = {one['key'] for one in self.project.workspace.records() if one.get('partition') != 'example/small-1'}
        out = example_remove(self.project, 'small-1')
        self.assertGreater(out['removedCount'], 20)
        self.assertEqual([one for one in self.project.workspace.records() if one.get('partition') == 'example/small-1'], [])
        self.assertEqual({one['key'] for one in self.project.workspace.records()}, others)
        self.assertFalse(os.path.exists(self.project.path('example', 'small-1')))
        self.assertFalse(os.path.exists(self.project.path('run', 'example', 'small-1')))
        self.assertFalse(database_list & set(self.project.workspace.metadata.get('databaseById') or {}))
        self.assertEqual([one['instance'] for one in example_list(self.project)['instanceList']], ['medium-1', 'small-2'])
        # added again, it takes the first number free
        self.assertEqual(example_add(self.project, 'small')['instance'], 'small-1')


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

    def test_databases_are_put_in_order_lazily_each_data_folder_alone(self):
        """a database has no rank until its order has to be kept; a move writes the one moved and the
        unranked it passes, in place (no version); an example instance is put in order among its own"""
        databases = DatabaseStore(self.project)
        for one in ('da', 'db', 'dc', 'dd'):
            databases.create({'id': one})
        # two of an example instance (doc/dmt_core.md#the-order-of-a-list): a folder of their own
        for one in ('dx', 'dy'):
            databases.folder.write({'id': one, 'name': one.upper(), 'timeCreated': '1'}, partition='example/small-1')

        def order(folder='real'):
            return [one['id'] for one in databases.list() if one['partition'] == folder]
        self.assertEqual((order(), order('example/small-1')), (['da', 'db', 'dc', 'dd'], ['dx', 'dy']))
        self.assertFalse(any(one.get('rank') for one in databases.list()))
        # dd before db: da is passed (ranked for the first time), db and dc after it stay without one
        written = databases.move('dd', before='db')['rankById']
        self.assertEqual(sorted(written), ['da', 'dd'])
        self.assertEqual(order(), ['da', 'dd', 'db', 'dc'])
        # among the ranked, the moved alone changes; a move is no version of the database
        api = lambda **param: api_call('database/move', param, ApiContext(self.root))  # noqa: E731
        self.assertEqual(list(api(id='da', after='dd')['data']['rankById']), ['da'])
        self.assertEqual(order(), ['dd', 'da', 'db', 'dc'])
        self.assertEqual(len(self.project.workspace.version_list('da')), 1)
        moved = api(id='da')
        self.assertEqual(moved['code'], 0, moved)
        self.assertEqual(order(), ['dd', 'db', 'dc', 'da'])
        # the example's: among themselves, nothing of your data written; never beside one of your data
        before = {one['id']: one.get('rank') for one in databases.list() if one['partition'] == 'real'}
        self.assertEqual(api(id='dy', before='dx')['data']['rankById'], {'dy': 'i'})
        self.assertEqual(order('example/small-1'), ['dy', 'dx'])
        self.assertEqual({one['id']: one.get('rank') for one in databases.list() if one['partition'] == 'real'}, before)
        refused = api(id='dy', before='db')
        self.assertNotEqual(refused['code'], 0)
        self.assertIn('another data folder', refused['message'])
        self.assertIn('not both', api(id='da', before='db', after='dc')['message'])
        self.assertIn('no database gone', api(id='da', before='gone')['message'])
        # a new one is the last of its folder; a change keeps its place
        databases.create({'id': 'de'})
        databases.update('dd', {'description': 'changed', 'rank': 'zz'})
        self.assertEqual(order(), ['dd', 'db', 'dc', 'da', 'de'])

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

    def test_the_input_workspace_has_a_lease_of_its_own(self):
        # Migration check input works in a workspace of its own: its window and a window of the tools work at once
        # (the user, 2026-12-07); a window turning to the other area is covered there, and leaves its lease free
        input_root = os.path.join(self.home + '-input-test')
        env_before = os.environ.get('DMT_INPUT_DATA_DIR')
        os.environ['DMT_INPUT_DATA_DIR'] = input_root
        tools, check_input, third = AppInstance(self.home), AppInstance(self.home), AppInstance(self.home)
        check_input.id = f'{check_input.id}-b'
        third.id = f'{third.id}-c'
        tools.start()
        check_input.start()
        try:
            self.assertEqual(app_instance.area_of_root(input_root), app_instance.AREA_INPUT)
            self.assertEqual(app_instance.area_of_root(self.home), app_instance.AREA_DATA)
            self.assertTrue(tools.state(app_instance.AREA_DATA)['isHolder'])
            state = check_input.state(app_instance.AREA_INPUT)
            self.assertTrue(state['isHolder'])
            self.assertEqual(state['otherList'], [])
            state = tools.state(app_instance.AREA_DATA)
            self.assertTrue(state['isHolder'])
            self.assertEqual(state['otherList'], [])
            # each writes its own area, by the workspace of the call
            token = app_instance.WRITE_ROOT.set(input_root)
            try:
                check_input.write_check()
                with self.assertRaises(DmtError):
                    tools.write_check()
            finally:
                app_instance.WRITE_ROOT.reset(token)
            tools.write_check()
            with self.assertRaises(DmtError):
                check_input.write_check()
            # the window of the tools turns to the input workspace: covered there by the input tool
            state = tools.state(app_instance.AREA_INPUT)
            self.assertFalse(state['isHolder'])
            self.assertEqual([one['id'] for one in state['otherList']], [check_input.id])
            # meanwhile a third window shows the workspaces of the tools: their lease is free, held by a window gone elsewhere
            third.start()
            self.assertTrue(third.state(app_instance.AREA_DATA)['isHolder'])
        finally:
            for one in (tools, check_input, third):
                one.stop()
            if env_before is None:
                os.environ.pop('DMT_INPUT_DATA_DIR', None)
            else:
                os.environ['DMT_INPUT_DATA_DIR'] = env_before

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
