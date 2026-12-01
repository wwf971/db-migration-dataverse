"""Example data is isolated (doc/dmt_core.md#example-data-is-isolated, dmt/core/isolation.py): the resources
of an example instance relate only to one another. Every kind of item declares what it names; every
relation of a workspace holding your data and several instances stays inside one data folder; each way of
relating across one is refused; what is made from an example resource goes into its instance."""
from __future__ import annotations

import shutil
import tempfile
import unittest

from dmt.api.registry import ApiContext, api_call
from dmt.core.error import DmtError
from dmt.core.isolation import REFERENCE_BY_KIND, crossing, folder_for_keys, folder_of_ref, references_of
from dmt.core.project import project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt.example.build import example_add


class IsolationCase(unittest.TestCase):
    """your data (a connection, a database, a diagram of your own) beside small-1, small-2 and medium-1"""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix='dmt-test-isolation-')
        cls.project = project_init(cls.root, 'test')
        cls.made = {name: example_add(cls.project, name.split('-')[0]) for name in ('small-1', 'small-2', 'medium-1')}
        cls.mine = ConnectionStore(cls.project).create({'id': 'mine', 'name': 'Mine', 'method': 'webapi', 'url': 'https://org.example.com', 'auth': {'kind': 'none'}})
        cls.mine_db = DatabaseStore(cls.project).create({'id': 'mine-db', 'name': 'Mine', 'connection': 'mine'})
        # of the API system of the examples (local), so only their data folders keep them apart
        ConnectionStore(cls.project).create({'id': 'mine-local', 'name': 'Mine (local)', 'method': 'local', 'url': './mine-local'})
        DatabaseStore(cls.project).create({'id': 'mine-local-db', 'name': 'Mine (local)', 'api': 'local', 'connection': 'mine-local'})
        cls.diagram = cls.call('diagram/create', name='mine')

    @classmethod
    def tearDownClass(cls):
        from dmt.driver.local import local_store_forget
        for name in cls.made:
            for side in ('source', 'target'):
                local_store_forget(cls.project.path('example', name, 'local-db', side))
        shutil.rmtree(cls.root, ignore_errors=True)

    @classmethod
    def call(cls, api_name: str, **arg):
        out = api_call(api_name, arg, ApiContext(cls.root))
        assert out['code'] == 0, (api_name, out.get('message'))
        return out['data']

    def refused(self, api_name: str, **arg) -> str:
        out = api_call(api_name, arg, ApiContext(self.root))
        self.assertNotEqual(out['code'], 0, f'{api_name} was allowed')
        self.assertIn('example data is isolated', out.get('message') or '')
        return out['message']

    def test_every_kind_written_declares_what_it_names(self):
        kind_set = {one['kind'] for one in self.project.workspace.records()}
        self.assertFalse(kind_set - set(REFERENCE_BY_KIND), 'a kind of the workspace object without a declaration in dmt/core/isolation.py')
        with self.assertRaises(DmtError):
            references_of('a-new-kind', {})

    def test_every_relation_of_the_workspace_stays_inside_one_data_folder(self):
        workspace = self.project.workspace
        count = 0
        for record in workspace.records():
            folder = record.get('partition')
            for ref in references_of(record['kind'], workspace.data(record['key'])):
                other = folder_of_ref(self.project, ref)
                if other is None:
                    continue
                count += 1
                self.assertFalse(crossing(folder, other), (record['key'], record['kind'], folder, ref, other))
        self.assertGreater(count, 100)

    def test_relating_across_an_instance_is_refused(self):
        s1, s2, m1 = (self.made[name] for name in ('small-1', 'small-2', 'medium-1'))
        # a migration plan of two instances (another instance of the same type, another type), of your data and an example
        self.refused('mig-plan/create', source=s1['database']['source'], target=s2['database']['target'], tableList=[])
        self.refused('mig-plan/create', source=s1['database']['source'], target=m1['database']['target'], tableList=[])
        self.refused('mig-plan/create', source='mine-db', target=s1['database']['target'], tableList=[])
        # a parameter of an example plan bound to a database of another instance
        self.refused('mig-plan/param/set', id=s1['plan'], param={'id': 'target', 'database': s2['database']['target']})
        # a database reached by a connection of your data, of another instance; yours by an example's
        self.refused('database/bind', id=s1['database']['source'], connection='mine-local')
        other = DatabaseStore(self.project).get(s2['database']['source'])['connectionList'][0]
        self.refused('database/connection/add', id=s1['database']['source'], connectionList=[other])
        self.refused('database/bind', id='mine-local-db', connection=other)
        # a pool of one instance holding a connection of another
        self.refused('pool/create', database=s1['database']['target'], connectionList=[other])
        # a diagram of yours explaining an example, an example's explaining yours, one explaining two instances
        self.refused('diagram/attach', id=self.diagram['id'], path=f'/database/{s1["database"]["source"]}')
        example_diagram = next(one for one in self.call('diagram/list')['diagramList'] if one['partition'] == 'example/small-1')
        self.refused('diagram/attach', id=example_diagram['id'], path='/database/mine-db')
        self.refused('diagram/create', name='both', attachList=[f'/database/{s1["database"]["source"]}', f'/database/{s2["database"]["source"]}'])
        # a check plan of two instances, or one given a parameter of another
        self.refused('check/plan/create', name='x', paramList=[{'id': 'a', 'type': 'database', 'database': s1['database']['source']},
                                                                {'id': 'b', 'type': 'database', 'database': m1['database']['target']}])
        self.refused('check/plan/param/set', id=s1['checkPlan'], param={'id': 'other', 'type': 'mig-plan', 'plan': s2['plan']})
        self.refused('check/plan/param/set', id=s1['checkPlan'], param={'id': 'mine', 'type': 'database', 'database': 'mine-db'})
        # a scope of an example database imported into a plan of yours (it would say where it came from), a parameter
        # of a plan of one instance taking its tables of concern from a scope of another
        scope = self.call('scope/create', holder=s1['database']['source'], type='table', itemList=['new_area'])['scope']
        mine_plan = self.call('check/plan/create', name='mine too', paramList=[{'id': 'a', 'type': 'database', 'database': 'mine-db'}])
        self.refused('scope/import', holder=mine_plan['id'], source={'holder': s1['database']['source'], 'scope': scope['id']})
        out = api_call('check/plan/param/set', {'id': s2['checkPlan'], 'param': {'id': 'source', 'type': 'database', 'database': s2['database']['source'],
                                                                                 'tableScope': {'holder': s1['database']['source'], 'scope': scope['id']}}}, ApiContext(self.root))
        self.assertNotEqual(out['code'], 0)
        # an execution bound to accounts of another instance
        pool_other = s2['pool']
        out = api_call('mig-exec/bind', {'id': s1['exec'], 'binding': {'target': {'pool': pool_other}}}, ApiContext(self.root))
        self.assertNotEqual(out['code'], 0)

    def test_what_is_made_from_an_example_goes_into_its_instance_and_from_nothing_into_your_data(self):
        s1 = self.made['small-1']
        canvas = self.call('canvas/create', database=s1['database']['source'], name='later', tableList=['new_area'])
        self.assertTrue(canvas['isExample'])
        pool = self.call('pool/create', database=s1['database']['target'], name='later')
        self.assertEqual(pool['partition'], 'example/small-1')
        diagram = self.call('diagram/create', name='explains S1', attachList=[f'/mig-plan/{s1["plan"]}'])
        self.assertEqual((diagram['partition'], diagram['example']['instance']), ('example/small-1', 'small-1'))
        plan = self.call('check/plan/create', name='later', migPlan=s1['plan'])
        # a migration plan of the databases of an instance lies in it too
        self.assertEqual(self.call('mig-plan/create', source=s1['database']['source'], target=s1['database']['target'], tableList=['new_area'])['partition'], 'example/small-1')
        self.assertEqual(plan['partition'], 'example/small-1')
        # a scope of an example database, of an example plan, and a migration order of the database: of the instance
        for holder in (s1['database']['source'], plan['id']):
            self.assertEqual(self.call('scope/create', holder=holder, type='table', itemList=['new_area'])['scope']['partition'], 'example/small-1')
        order = self.call('database/order/run', id=s1['database']['source'])['order']
        self.assertEqual(self.project.workspace.folder_of(f'{s1["database"]["source"]}.table-order.{order["id"]}'), 'example/small-1')
        # a connection reading the files of an instance is made in it
        connection = self.call('connection/create', name='peek', method='local', url='./example/small-1/local-db/source')
        self.assertEqual(connection['partition'], 'example/small-1')
        # made from nothing, or from your data: your data
        self.assertEqual(self.call('diagram/create', name='alone')['partition'], 'real')
        self.assertEqual(folder_for_keys(self.project, 'mine-db', 'mine'), 'real')
        self.assertEqual(self.call('check/plan/create', name='mine', paramList=[{'id': 'a', 'type': 'database', 'database': 'mine-db'}])['partition'], 'real')
        # nobody makes a resource into an example by hand
        self.assertNotEqual(api_call('database/create', {'name': 'x', 'isExample': True}, ApiContext(self.root))['code'], 0)


if __name__ == '__main__':
    unittest.main()
