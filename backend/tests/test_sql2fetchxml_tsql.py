"""The T-SQL texts kept on their own (doc/s2f_impl_tsql.md): versions numbered once, saving in place
until a query is bound, a frozen version saved as a new one, nothing removed that a query is bound
to; the queries bound to a version, let go; groups and the tree of the texts; the graph of the tool
with its runtimes."""
from __future__ import annotations

import shutil
import tempfile
import unittest

from dmt.api.registry import ApiContext, api_call
from dmt.core.project import project_init
from dmt.sql2fetchxml.example import example_get

TEXT_ONE = 'select name from account where statecode = 0'
TEXT_TWO = 'select name, accountnumber from account where statecode = 0'


class TestTsql(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='dmt-s2f-tsql-')
        project_init(self.root, 'sql')
        self.ctx = ApiContext(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def call(self, api: str, **param):
        answer = api_call(api, param, self.ctx)
        self.assertEqual(answer['code'], 0, answer.get('message'))
        return answer['data']

    def refused(self, api: str, **param) -> str:
        answer = api_call(api, param, self.ctx)
        self.assertNotEqual(answer['code'], 0, f'{api} was not refused')
        return answer['message']

    def test_made_at_once_and_saved_in_place_while_nothing_is_bound(self):
        made = self.call('sql2fetchxml/tsql/create')
        self.assertEqual((made['name'], made['headNumber'], made['versionCount']), ('T-SQL 1', 1, 1))
        self.assertEqual(made['sql'], example_get('csharp-enrollment')['sql'])
        saved = self.call('sql2fetchxml/tsql/save', id=made['id'], sql=TEXT_ONE)
        # in place: the same version, its text changed
        self.assertEqual((saved['saved'], saved['versionCount'], saved['headNumber'], saved['sql']), ('in-place', 1, 1, TEXT_ONE))
        self.assertEqual(self.call('sql2fetchxml/tsql/save', id=made['id'], sql=TEXT_ONE)['saved'], 'unchanged')
        # a new version can always be asked for
        second = self.call('sql2fetchxml/tsql/save', id=made['id'], sql=TEXT_TWO, isNewVersion=True, note='a column more')
        self.assertEqual((second['saved'], second['versionCount'], second['headNumber']), ('version', 2, 2))
        self.assertEqual([(one['number'], one['isHead'], one['note']) for one in second['versionList']], [(2, True, 'a column more'), (1, False, 'made')])
        # a version is read by its number too
        self.assertEqual(self.call('sql2fetchxml/tsql/get', id=made['id'], version='v1')['sql'], TEXT_ONE)

    def test_a_bound_version_is_frozen_and_kept(self):
        text = self.call('sql2fetchxml/tsql/save', id=self.call('sql2fetchxml/tsql/create', sql=TEXT_ONE)['id'], sql=TEXT_ONE)
        query = self.call('sql2fetchxml/query/create', target='csharp', source={'tsql': text['id'], 'version': text['versionHead']})
        # the query reads the text of the version, frozen
        self.assertEqual((query['sql'], query['isFrozen'], query['source']['number'], query['source']['isHead']), (TEXT_ONE, True, 1, True))
        self.assertIn('frozen', self.refused('sql2fetchxml/query/update', id=query['id'], sql=TEXT_TWO))
        # the head bound: saving in place is refused, a new version is made
        self.assertIn('Save the text as version 2', self.refused('sql2fetchxml/tsql/save', id=text['id'], sql=TEXT_TWO))
        second = self.call('sql2fetchxml/tsql/save', id=text['id'], sql=TEXT_TWO, isNewVersion=True)
        self.assertEqual(second['headNumber'], 2)
        # the query stays on version 1, which is no longer the head
        query = self.call('sql2fetchxml/query/get', id=query['id'])
        self.assertEqual((query['sql'], query['source']['number'], query['source']['isHead'], query['source']['headNumber']), (TEXT_ONE, 1, False, 2))
        version_one = next(one for one in second['versionList'] if one['number'] == 1)
        self.assertEqual([one['name'] for one in version_one['useList']], [query['name']])
        # nothing bound is removed: neither the version nor the text
        self.assertIn('no conversion is bound to it', self.refused('sql2fetchxml/tsql/version/remove', id=text['id'], version='v1'))
        self.assertIn('no conversion is bound to any of its versions', self.refused('sql2fetchxml/tsql/remove', id=text['id']))
        # version 2 is bound by nobody: it is saved in place
        self.assertEqual(self.call('sql2fetchxml/tsql/save', id=text['id'], sql=TEXT_TWO + ' -- checked')['saved'], 'in-place')

    def test_let_go_the_text_becomes_its_own(self):
        text = self.call('sql2fetchxml/tsql/create', sql=TEXT_ONE)
        query = self.call('sql2fetchxml/query/create', target='javascript', source={'tsql': text['id'], 'version': text['versionHead']})
        self.call('sql2fetchxml/tsql/save', id=text['id'], sql=TEXT_TWO, isNewVersion=True)
        # bound to the head: its own text follows
        head = self.call('sql2fetchxml/tsql/get', id=text['id'])['versionHead']
        query = self.call('sql2fetchxml/query/update', id=query['id'], source={'tsql': text['id'], 'version': head})
        self.assertEqual((query['sql'], query['source']['number']), (TEXT_TWO, 2))
        # let go: the text is its own, changed like any other
        query = self.call('sql2fetchxml/query/update', id=query['id'], source=None)
        self.assertEqual((query['sql'], query['isFrozen'], query['source']), (TEXT_TWO, False, None))
        self.call('sql2fetchxml/query/update', id=query['id'], sql=TEXT_ONE)
        # version 1 is bound by nobody now, and is not the head: it goes; numbers are never given again
        left = self.call('sql2fetchxml/tsql/version/remove', id=text['id'], version='v1')
        self.assertEqual([one['number'] for one in left['versionList']], [2])
        self.assertEqual(self.call('sql2fetchxml/tsql/save', id=text['id'], sql=TEXT_ONE, isNewVersion=True)['headNumber'], 3)
        self.call('sql2fetchxml/tsql/remove', id=text['id'])
        self.assertEqual(self.call('sql2fetchxml/tsql/list')['tsqlList'], [])

    def test_a_query_kept_as_a_text_of_its_own(self):
        query = self.call('sql2fetchxml/query/create', sql=TEXT_ONE, target='csharp')
        text = self.call('sql2fetchxml/tsql/from-query', query=query['id'])
        self.assertEqual((text['sql'], text['headNumber']), (TEXT_ONE, 1))
        query = self.call('sql2fetchxml/query/get', id=query['id'])
        self.assertEqual((query['source']['tsql'], query['isFrozen']), (text['id'], True))

    def test_groups_and_the_tree_of_the_texts(self):
        one = self.call('sql2fetchxml/tsql/create', sql=TEXT_ONE)
        two = self.call('sql2fetchxml/tsql/create', sql=TEXT_TWO)
        group = self.call('sql2fetchxml/group/create', target='tsql')
        self.assertEqual((group['name'], group['target']), ('Group 1', 'tsql'))
        self.call('sql2fetchxml/tree/move', key=f'tsql:{two["id"]}', parent=f'group:{group["id"]}')
        self.assertEqual({row['id']: row['group'] for row in self.call('sql2fetchxml/tsql/list')['tsqlList']}, {one['id']: None, two['id']: group['id']})
        # a text stands in a group of the texts, never in one of queries, and a query never in one of texts
        query_group = self.call('sql2fetchxml/group/create', target='csharp')
        self.refused('sql2fetchxml/tree/move', key=f'tsql:{one["id"]}', parent=f'group:{query_group["id"]}')
        self.refused('sql2fetchxml/query/create', target='csharp', group=group['id'])
        # renamed by its path
        self.call('resource/rename', path=f'/sql2fetchxml/tsql/{one["id"]}', name='Survey batch')
        self.assertEqual(self.call('sql2fetchxml/tsql/get', id=one['id'])['name'], 'Survey batch')
        self.call('sql2fetchxml/group/remove', id=group['id'])
        self.assertIsNone(self.call('sql2fetchxml/tsql/get', id=two['id'])['group'])

    def test_the_list_of_the_texts_is_their_tree_read_top_to_bottom(self):
        """the page of the texts lists them as their tree stands (doc/s2f_impl_tsql.md), so a row dragged
        there is put where the tree shows it"""
        one = self.call('sql2fetchxml/tsql/create', sql=TEXT_ONE, name='one')
        two = self.call('sql2fetchxml/tsql/create', sql=TEXT_TWO, name='two')
        group = self.call('sql2fetchxml/group/create', target='tsql')
        self.call('sql2fetchxml/tree/move', key=f'tsql:{one["id"]}', parent=f'group:{group["id"]}')
        # the group before the text in no group: its text first
        self.call('sql2fetchxml/tree/move', key=f'group:{group["id"]}', before=f'tsql:{two["id"]}')
        self.assertEqual([row['name'] for row in self.call('sql2fetchxml/tsql/list')['tsqlList']], ['one', 'two'])
        self.call('sql2fetchxml/tree/move', key=f'tsql:{two["id"]}', before=f'group:{group["id"]}')
        self.assertEqual([row['name'] for row in self.call('sql2fetchxml/tsql/list')['tsqlList']], ['two', 'one'])

    def test_the_graph_holds_the_texts_their_versions_and_the_runtimes(self):
        text = self.call('sql2fetchxml/tsql/create', sql=TEXT_ONE)
        query = self.call('sql2fetchxml/query/create', target='csharp', csharpOption={'sdk': 'xrm-tooling'}, source={'tsql': text['id'], 'version': text['versionHead']})
        program = self.call('sql2fetchxml/query/create', target='javascript', javascriptOption={'runtime': 'node-webapi', 'isLinkMany': True})
        # only what differs from the defaults is kept
        self.assertEqual((program['javascriptOption'], program['runtime']), ({'isLinkMany': True}, 'javascript-node-webapi'))
        graph = self.call('sql2fetchxml/graph')
        node_by_path = {node['path']: node for node in graph['nodeList']}
        version_path = f'/sql2fetchxml/tsql/{text["id"]}/v1'
        self.assertEqual(node_by_path[version_path]['parent'], f'/sql2fetchxml/tsql/{text["id"]}')
        self.assertEqual(node_by_path[f'/sql2fetchxml/tsql/{text["id"]}']['parent'], '/sql2fetchxml/tsql')
        self.assertIn('/sql2fetchxml/javascript/playground', node_by_path)
        self.assertEqual(node_by_path['/sql2fetchxml/runtime/csharp-xrm-tooling']['parent'], '/sql2fetchxml/runtime')
        edge_set = {(edge['source'], edge['target'], edge['label']) for edge in graph['edgeList']}
        self.assertIn((query['path'], version_path, 'text from'), edge_set)
        self.assertIn((query['path'], '/sql2fetchxml/runtime/csharp-xrm-tooling', 'runs on'), edge_set)
        self.assertIn((program['path'], '/sql2fetchxml/runtime/javascript-node-webapi', 'runs on'), edge_set)
        runtime_list = self.call('sql2fetchxml/runtime/list')['runtimeList']
        dotnet = next(one for one in runtime_list if one['id'] == 'csharp-dataverse-client')
        self.assertIn({'role': 'package', 'name': 'Microsoft.PowerPlatform.Dataverse.Client', 'version': '1.*', 'detail': 'NuGet, fetched by dotnet build'}, dotnet['partList'])


if __name__ == '__main__':
    unittest.main()
