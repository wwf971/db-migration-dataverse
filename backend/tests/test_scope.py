"""Scopes, their groups, what is of concern through them and the suggestions (doc/dmt_core_scope.md,
doc/dmt_impl_suggest.md), on the example: the items of a scope held against what was read, a scope kept
under a database and under a check plan, imported and derived, its groups named alone and together, the
tables and option sets of concern of a check plan, tables and columns matched by their names. (The order
tables are migrated in is a plugin's: tests/test_plugin_mig_order.py)"""
from __future__ import annotations

import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.check.check_plan import plan_freeze
from dmt.check.check_rule import REASON_EXCLUDED, rule_list_propose
from dmt.core.graph import project_graph
from dmt_example.migration_small import example_schema_read
from dmt.scope.scope_group import scope_ref_text, scope_ref_text_parse
from dmt.scope.scope_match import item_list_check, scope_match
from dmt.suggest import EXCLUDE_DEFAULT, column_match, column_rank, name_core, name_score, table_pair, table_rank

ENTRY_LIST = [{'logical': 'new_member', 'name': '会員'}, {'logical': 'new_area', 'name': 'エリア'}, {'logical': 'cr1_area', 'name': 'エリア'}, {'logical': 'account', 'name': '取引先企業'}]


def table(logical: str, name: str = '', column_list=None, **more) -> dict:
    """a table of the neutral form: its id column, then the columns given as (logical, name, type, extra?)"""
    out = [{'logical': f'{logical}id', 'name': '', 'type': 'Uniqueidentifier'}]
    for one in column_list or []:
        out.append({'logical': one[0], 'name': one[1], 'type': one[2], **(one[3] if len(one) > 3 else {})})
    return {'logical': logical, 'name': name, 'primaryId': f'{logical}id', 'columnList': out, **more}


def lookup(logical: str, target: str, is_required: bool = False) -> tuple:
    return (logical, '', 'Lookup', {'targetList': [target], 'isRequired': is_required})


class ScopeMatchCase(unittest.TestCase):
    def test_an_item_finds_what_it_names_by_logical_name_display_name_or_both(self):
        found = scope_match(item_list_check(['NEW_MEMBER', {'name': '取引先企業'}, {'logical': 'new_gone', 'name': '会員'}, {'logical': 'new_gone2'}]), ENTRY_LIST)
        self.assertEqual([one['state'] for one in found['itemList']], ['matched', 'matched', 'matched', 'missing'])
        # the logical name without case; a logical name that is gone falls back to the display name said with it
        self.assertEqual(found['logicalList'], ['new_member', 'account'])
        self.assertEqual((found['matchedCount'], found['missingCount']), (3, 1))
        self.assertIn('1 of its 4 items are not found: new_gone2', found['warningList'][0])
        self.assertFalse(found['isEmpty'])

    def test_a_display_name_several_share_takes_them_all_and_says_so(self):
        found = scope_match(item_list_check([{'name': 'エリア'}]), ENTRY_LIST)
        self.assertEqual((found['itemList'][0]['state'], found['logicalList'], found['ambiguousCount']), ('ambiguous', ['new_area', 'cr1_area'], 1))
        self.assertIn('2 are named エリア', found['warningList'][0])

    def test_nothing_found_is_empty_and_an_item_said_twice_is_kept_once(self):
        self.assertTrue(scope_match(item_list_check(['nope']), ENTRY_LIST)['isEmpty'])
        self.assertEqual(item_list_check(['new_a', {'logical': 'NEW_A', 'name': 'A'}, {'name': 'x'}, {'name': 'x'}]), [{'logical': 'NEW_A', 'name': 'A'}, {'name': 'x'}])
        with self.assertRaises(Exception):
            item_list_check([{}])

    def test_a_scope_named_as_a_text(self):
        self.assertEqual(scope_ref_text('Members'), 'Members')
        self.assertEqual(scope_ref_text('Members', ['Masters']), 'Members:Masters')
        self.assertEqual(scope_ref_text('Members', ['Masters', 'Ledgers']), 'Members:{Masters,Ledgers}')
        self.assertEqual(scope_ref_text_parse('Members:{Masters, Ledgers}'), ('Members', '{Masters, Ledgers}'))
        self.assertEqual(scope_ref_text_parse(' Members : all '), ('Members', 'all'))
        self.assertEqual(scope_ref_text_parse('Members'), ('Members', ''))


class ApiCase(unittest.TestCase):
    def setUp(self):
        self.example = ExampleProject(row_count=10)
        self.project = self.example.project
        self.ctx = ApiContext(self.example.root)

    def tearDown(self):
        self.example.close()

    def call(self, api_name: str, **param):
        answer = api_call(api_name, param, self.ctx)
        self.assertEqual(answer['code'], 0, answer)
        return answer['data']

    def refused(self, api_name: str, **param) -> str:
        answer = api_call(api_name, param, self.ctx)
        self.assertNotEqual(answer['code'], 0, f'{api_name} was allowed')
        return answer['message']

    def plan_make(self) -> str:
        return self.call('check/plan/create', paramList=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}])['id']


class ScopeStoreCase(ApiCase):
    def test_a_scope_is_made_at_once_changed_and_held_against_what_was_read(self):
        scope = self.call('scope/create', holder='legacy', type='table')['scope']
        self.assertEqual((scope['name'], scope['type'], scope['itemCount'], scope['path']), ('Table scope 1', 'table', 0, f'/database/legacy/scope/{scope["id"]}'))
        added = self.call('scope/item/add', holder='legacy', id=scope['id'], itemList=['new_memberbasic', {'name': 'エリア'}, 'new_gone', 'NEW_MEMBERBASIC'])['scope']
        self.assertEqual((added['itemCount'], added['addedCount']), (3, 3))
        got = self.call('scope/get', holder='legacy', id=scope['id'])
        self.assertEqual((got['scope']['matchCount'], got['scope']['missingCount'], got['database']['id']), (2, 1, 'legacy'))
        self.assertEqual(got['entryByLogical']['new_area']['name'], 'エリア')
        self.assertTrue(got['entryByLogical']['new_area']['isRead'])
        # the names offered: every table listed or read; the items not found taken out at once; an item taken out
        self.assertEqual(len(self.call('scope/candidate/list', holder='legacy', type='table')['entryList']), 7)
        self.assertEqual(self.call('scope/missing/remove', holder='legacy', id=scope['id'])['scope']['removedCount'], 1)
        self.assertEqual(self.call('scope/item/remove', holder='legacy', id=scope['id'], itemList=[{'name': 'エリア'}])['scope']['itemCount'], 1)
        # renamed by its path, as every resource is; listed with what it matches; in the graph under its database
        self.call('resource/rename', path=scope['path'], name='Members')
        listed = self.call('scope/list', holder='legacy')['scopeList']
        self.assertEqual([(one['name'], one['matchCount']) for one in listed], [('Members', 1)])
        node = next(one for one in project_graph(self.project)['nodeList'] if one['kind'] == 'scope')
        self.assertEqual((node['path'], node['parent'], node['label'], node['text']), (scope['path'], '/database/legacy', 'Members', '1 table'))
        self.assertEqual(self.refused('scope/update', holder='legacy', id=scope['id'], name=' '), 'a scope has a name')
        self.call('scope/remove', holder='legacy', id=scope['id'])
        self.assertEqual(self.call('scope/list', holder='legacy')['scopeList'], [])

    def test_a_scope_is_duplicated_imported_and_derived(self):
        scope = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area', 'new_unit'])['scope']
        copy = self.call('scope/duplicate', holder='legacy', id=scope['id'])['scope']
        self.assertEqual((copy['name'], copy['itemCount']), ('Members (copy)', 3))
        # a check plan given the database imports its scope: a copy saying where it came from
        plan = self.plan_make()
        offered = self.call('scope/import/candidate/list', holder=plan)['scopeList']
        self.assertEqual(sorted(one['name'] for one in offered), ['Members', 'Members (copy)'])
        imported = self.call('scope/import', holder=plan, source={'holder': 'legacy', 'scope': scope['id']})['scope']
        self.assertEqual((imported['name'], imported['holderKind'], imported['from']['holder'], imported['path']), ('Members', 'check-plan', 'legacy', f'/check/plan/{plan}/scope/{imported["id"]}'))
        self.assertIn('imported from another holder', self.refused('scope/import', holder='legacy', source={'holder': 'legacy', 'scope': scope['id']}))
        # held against the database of a parameter of the plan: the target lacks two of the three tables
        against = self.call('scope/get', holder=plan, id=imported['id'], database='target')
        self.assertEqual((against['database']['param'], against['scope']['matchCount'], against['scope']['missingCount']), ('target', 1, 2))
        # the option sets its tables use, local or global: a scope of option sets remembering what it was derived from
        derived = self.call('scope/derive', holder='legacy', id=scope['id'], kind='both')['scope']
        self.assertEqual((derived['type'], derived['name'], derived['derive']['scope'], derived['derive']['kind']), ('choice', 'Members: option sets', scope['id'], 'both'))
        both = {one['logical'] for one in derived['itemList']}
        local = {one['logical'] for one in self.call('scope/derive', holder='legacy', id=scope['id'], kind='local')['scope']['itemList']}
        glob = {one['logical'] for one in self.call('scope/derive', holder='legacy', id=scope['id'], kind='global')['scope']['itemList']}
        self.assertTrue(both and local | glob == both and not local & glob)
        # derived again into itself after the tables changed
        self.call('scope/item/remove', holder='legacy', id=scope['id'], itemList=['new_memberbasic', 'new_unit'])
        again = self.call('scope/derive', holder='legacy', id=scope['id'], into=derived['id'], kind='both')['scope']
        self.assertEqual(again['id'], derived['id'])
        self.assertLess(again['itemCount'], derived['itemCount'])
        self.assertIn('is a scope of option sets, not of tables', self.refused('scope/derive', holder='legacy', id=derived['id']))
        self.assertEqual([one['how'] for one in self.call('scope/get', holder='legacy', id=scope['id'])['useList'] if one['kind'] == 'scope'][0], 'derived from it')

    def test_groups_are_subsets_named_alone_or_together(self):
        scope = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area', 'new_property', 'new_unit'])['scope']
        sid = scope['id']
        made = self.call('scope/group/create', holder='legacy', id=sid, name='Masters', itemList=['new_area', 'new_propertymaster'])['scope']
        # an item put into a group that the scope lacked is added to the scope
        self.assertEqual((made['itemCount'], made['groupList'][0]['itemCount'], made['ungroupedCount']), (5, 2, 3))
        second = self.call('scope/group/create', holder='legacy', id=sid)['scope']['groupList'][1]
        self.assertEqual(second['name'], 'Group 2')
        self.call('scope/group/item/set', holder='legacy', id=sid, group='Group 2', itemList=['new_area', 'new_unit'])
        self.call('scope/group/update', holder='legacy', id=sid, group=second['id'], name='Stock', description='what is leased')
        # a name is its own in its scope, never "all", without the marks of a text naming a scope
        self.assertIn('has a group Masters already', self.refused('scope/group/update', holder='legacy', id=sid, group=second['id'], name='masters'))
        self.assertIn('holds none of', self.refused('scope/group/update', holder='legacy', id=sid, group=second['id'], name='a:b'))
        self.assertIn('names the whole scope', self.refused('scope/group/create', holder='legacy', id=sid, name='All'))
        # named as a text: the whole scope, one group, several (the items in any of them), by name or id, whatever the case
        expected = {'Members': ['new_memberbasic', 'new_area', 'new_property', 'new_unit', 'new_propertymaster'], 'Members:all': None, 'Members:Masters': ['new_area', 'new_propertymaster'],
                    'Members:{Masters,Stock}': ['new_area', 'new_unit', 'new_propertymaster'], 'members:stock': ['new_area', 'new_unit'], f'{sid}:{second["id"]}': ['new_area', 'new_unit']}
        for text, logical_list in expected.items():
            found = self.call('scope/ref/resolve', holder='legacy', text=text)
            self.assertEqual(found['logicalList'], logical_list or expected['Members'], text)
        self.assertEqual(self.call('scope/ref/resolve', holder='legacy', text='members:{stock,MASTERS}')['text'], 'Members:{Stock,Masters}')
        self.assertNotIn('groupList', self.call('scope/ref/resolve', holder='legacy', text='Members:all')['ref'])
        self.assertIn('has no group Nope', self.refused('scope/ref/resolve', holder='legacy', text='Members:Nope'))
        # an item taken out of the scope leaves every group; one taken out of a group stays in the scope
        after = self.call('scope/item/remove', holder='legacy', id=sid, itemList=['new_area'])['scope']
        self.assertEqual(([one['itemCount'] for one in after['groupList']], after['itemCount']), ([1, 1], 4))
        out = self.call('scope/group/item/set', holder='legacy', id=sid, group='Stock', itemList=['new_unit'], isIn=False)['scope']
        self.assertEqual((out['changedCount'], out['itemCount'], out['groupList'][1]['itemCount']), (1, 4, 0))
        self.call('scope/item/add', holder='legacy', id=sid, itemList=['new_unit', 'new_property'], groupList=['Stock'])
        # a group something names is not removed; removed, its items stay
        plan = self.plan_make()
        param = self.call('check/plan/param/set', id=plan, param={'id': 'source', 'type': 'database', 'database': 'legacy', 'tableScope': {'scope': sid, 'groupList': ['Stock']}})['paramList'][0]
        self.assertEqual((param['tableScope'], param['concern']['tableCount'], param['concern']['tableScope']['text']), ({'holder': 'legacy', 'scope': sid, 'groupList': [second['id']]}, 2, 'Members:Stock'))
        self.assertIn('the group Stock is named by', self.refused('scope/group/remove', holder='legacy', id=sid, group='Stock'))
        removed = self.call('scope/group/remove', holder='legacy', id=sid, group='Masters')['scope']
        self.assertEqual(([one['name'] for one in removed['groupList']], removed['itemCount']), (['Stock'], 4))
        # a copy keeps its groups; the option sets derived from a group alone say so
        self.assertEqual([one['name'] for one in self.call('scope/duplicate', holder='legacy', id=sid)['scope']['groupList']], ['Stock'])
        derived = self.call('scope/derive', holder='legacy', id=sid, groupList=['Stock'])['scope']
        self.assertEqual((derived['name'], derived['derive']['groupList']), ('Members:Stock: option sets', [second['id']]))

    def test_items_stand_in_an_order_of_the_scope_moved_one_at_a_time(self):
        from dmt.scope.scope_store import KIND_SCOPE, key_scope
        scope = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area', 'new_property', 'new_unit'])['scope']
        sid = scope['id']
        # a scope kept before items had ranks: in the order they were added, ranked when read, kept so when next written
        key = key_scope('legacy', sid)
        body = self.project.workspace.data(key)
        self.project.workspace.put(KIND_SCOPE, key, {**body, 'itemList': [{k: v for k, v in one.items() if k != 'rank'} for one in body['itemList']]}, partition='example', name='Members',
                                   path_list=[scope['path']], note='kept before ranks')
        logical_of = lambda reply: [one['logical'] for one in reply['itemList']]  # noqa: E731
        got = self.call('scope/get', holder='legacy', id=sid)['scope']
        self.assertEqual(logical_of(got), ['new_memberbasic', 'new_area', 'new_property', 'new_unit'])
        rank_list = [one['rank'] for one in got['itemList']]
        self.assertEqual(rank_list, sorted(rank_list))
        self.assertNotIn('rank', self.project.workspace.data(key)['itemList'][0])
        # moved before one, after one, last: its rank alone changes
        moved = self.call('scope/item/move', holder='legacy', id=sid, item='new_unit', before='new_memberbasic')['scope']
        self.assertEqual(logical_of(moved), ['new_unit', 'new_memberbasic', 'new_area', 'new_property'])
        self.assertEqual([one['rank'] for one in moved['itemList'][1:]], rank_list[:3])
        self.assertEqual(logical_of(self.call('scope/item/move', holder='legacy', id=sid, item='new_memberbasic', after='new_property')['scope']), ['new_unit', 'new_area', 'new_property', 'new_memberbasic'])
        self.assertEqual(logical_of(self.call('scope/item/move', holder='legacy', id=sid, item={'logical': 'new_unit'})['scope']), ['new_area', 'new_property', 'new_memberbasic', 'new_unit'])
        self.assertTrue(all('rank' in one for one in self.project.workspace.data(key)['itemList']))
        # one order for the whole scope: a group shows its items in it; what is added goes last
        self.call('scope/group/create', holder='legacy', id=sid, name='Core', itemList=['new_unit', 'new_area'])
        self.assertEqual(self.call('scope/ref/resolve', holder='legacy', text='Members:Core')['logicalList'], ['new_area', 'new_unit'])
        self.assertEqual(logical_of(self.call('scope/item/add', holder='legacy', id=sid, itemList=['new_room'])['scope'])[-1], 'new_room')
        self.assertIn('has no item new_gone', self.refused('scope/item/move', holder='legacy', id=sid, item='new_gone'))
        self.assertIn('not both', self.refused('scope/item/move', holder='legacy', id=sid, item='new_unit', before='new_area', after='new_room'))

    def test_the_scopes_of_a_holder_are_put_in_order_within_their_type(self):
        """the scopes of tables first, then those of option sets; within a type, the order a person gives
        them (rank, written in place: no version); a scope is never put among those of the other type"""
        table_list = [self.call('scope/create', holder='legacy', type='table', name=name)['scope']['id'] for name in ('T1', 'T2', 'T3')]
        choice_list = [self.call('scope/create', holder='legacy', type='choice', name=name)['scope']['id'] for name in ('C1', 'C2')]
        name_list = lambda: [one['name'] for one in self.call('scope/list', holder='legacy')['scopeList']]  # noqa: E731
        self.assertEqual(name_list(), ['T1', 'T2', 'T3', 'C1', 'C2'])
        moved = self.call('scope/move', holder='legacy', id=table_list[2], before=table_list[0])
        self.assertEqual(list(moved['rankById']), [table_list[2]])
        self.call('scope/move', holder='legacy', id=choice_list[0])
        self.assertEqual(name_list(), ['T3', 'T1', 'T2', 'C2', 'C1'])
        self.assertEqual(len(self.project.workspace.version_list(f'legacy.scope.{table_list[2]}')), 1)
        # changed, duplicated: it keeps its place; the copy is the last of its type
        self.call('scope/item/add', holder='legacy', id=table_list[2], itemList=['new_area'])
        self.call('scope/duplicate', holder='legacy', id=table_list[2], name='T3 copy')
        self.assertEqual(name_list(), ['T3', 'T1', 'T2', 'T3 copy', 'C2', 'C1'])
        self.assertIn('its own type', self.refused('scope/move', holder='legacy', id=choice_list[0], before=table_list[0]))
        self.assertIn('has no scope gone', self.refused('scope/move', holder='legacy', id='gone'))
        # the scopes of a plan, held in its data folder, likewise
        plan = self.plan_make()
        plan_list = [self.call('scope/create', holder=plan, type='table', name=name)['scope']['id'] for name in ('P1', 'P2')]
        self.call('scope/move', holder=plan, id=plan_list[1], before=plan_list[0])
        self.assertEqual([one['name'] for one in self.call('scope/list', holder=plan)['scopeList']], ['P2', 'P1'])


class ConcernCase(ApiCase):
    def test_a_check_plan_works_on_what_is_of_concern(self):
        plan = self.plan_make()
        of_database = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', {'name': 'エリア'}, 'new_gone'])['scope']
        of_plan = self.call('scope/create', holder=plan, type='table', itemList=['new_member', 'new_area'])['scope']
        self.call('check/plan/param/set', id=plan, param={'id': 'source', 'type': 'database', 'database': 'legacy', 'tableScope': {'scope': of_database['id']}, 'choiceScope': {'from': 'tables', 'kind': 'both'}})
        got = self.call('check/plan/param/set', id=plan, param={'id': 'target', 'type': 'database', 'database': 'cloud', 'tableScope': {'holder': plan, 'scope': of_plan['id']}})
        source, target = got['paramList']
        self.assertEqual((source['concern']['tableCount'], source['concern']['tableTotal'], target['concern']['tableCount']), (2, 7, 2))
        self.assertLess(source['concern']['choiceCount'], source['concern']['choiceTotal'])
        # an item that finds nothing is a warning of the parameter: the rest goes on
        self.assertEqual([(one['level'], one['where']) for one in got['problemList']], [('warning', 'parameter source')])
        self.assertIn('new_gone', got['problemList'][0]['message'])
        self.assertEqual([one['name'] for one in got['scopeList']], ['Table scope 1'])
        # what a form offers, and what is suggested, is of concern alone
        self.assertEqual([one['logical'] for one in self.call('check/plan/table/list', id=plan, param='source')['tableList']], ['new_area', 'new_memberbasic'])
        pair_list = self.call('suggest/table/pair', source={'plan': plan, 'param': 'source'}, target={'plan': plan, 'param': 'target'})['pairList']
        self.assertEqual([(one['source']['logical'], one['target']['logical']) for one in pair_list], [('new_area', 'new_area'), ('new_memberbasic', 'new_member')])
        # actions added for the pairs at once, their columns matched; an action names its tables itself, so one out of concern is said, not refused
        added = self.call('check/plan/action/add', id=plan, add={'pairList': [{'source': {'param': 'source', 'table': one['source']['logical']}, 'target': {'param': 'target', 'table': one['target']['logical']}} for one in pair_list]})
        self.assertEqual((len(added['addedList']), added['isRunnable']), (2, True))
        out_of = self.call('check/plan/action/add', id=plan, add={'source': {'param': 'source', 'table': 'new_area'}, 'target': {'param': 'target', 'table': 'new_room'}})
        said = next(one for one in out_of['actionList'] if one['id'] == out_of['addedList'][0])['problemList']
        self.assertTrue(any(one['level'] == 'warning' and 'is not among the tables of concern of the parameter target' in one['message'] for one in said), said)
        self.call('check/plan/action/remove', id=plan, action=out_of['addedList'][0])
        # an execution freezes what was of concern with the plan
        frozen = plan_freeze(self.project, plan)
        self.assertEqual(frozen['paramList'][0]['concern']['tableScope']['name'], 'Members')
        # a scope a parameter names is not removed; one that finds nothing narrows nothing: said, and the plan runs on what its actions name
        self.assertIn('choose another scope there first', self.refused('scope/remove', holder='legacy', id=of_database['id']))
        self.call('scope/update', holder='legacy', id=of_database['id'], itemList=['new_nothing'])
        broken = self.call('check/plan/get', id=plan)
        self.assertTrue(broken['isRunnable'])
        self.assertIn('scope-missing', [one['kind'] for one in broken['dependList']])
        self.assertEqual(broken['paramList'][0]['concern']['tableCount'], broken['paramList'][0]['concern']['tableTotal'])
        # a scope is a set of names: one of another database is held against this one; a scope of another kind is refused
        other = self.call('scope/create', holder='cloud', type='table')['scope']
        self.assertEqual(self.call('check/plan/param/set', id=plan, param={'id': 'source', 'type': 'database', 'database': 'legacy', 'tableScope': {'holder': 'cloud', 'scope': other['id']}})['paramList'][0]['tableScope']['holder'], 'cloud')
        self.assertIn('not of option sets', self.refused('check/plan/param/set', id=plan, param={'id': 'source', 'type': 'database', 'database': 'legacy', 'choiceScope': {'scope': of_database['id']}}))
        # the scopes of a plan go with it
        self.call('check/plan/remove', id=plan)
        self.assertFalse([one for one in self.project.workspace.records('scope') if one['key'].startswith(f'{plan}.')])

    def test_rules_are_proposed_by_matching_the_columns_but_those_left_out(self):
        plan = self.plan_make()
        add = {'source': {'param': 'source', 'table': 'new_memberbasic'}, 'target': {'param': 'target', 'table': 'new_member'}}
        rule_by = {one['source']: one for one in self.call('check/plan/action/add', id=plan, add=add)['actionList'][-1]['column']['columnList']}
        # who made and changed a row, and when, are left out by default; a column the platform writes is not compared either
        for logical in EXCLUDE_DEFAULT:
            self.assertEqual((rule_by[logical]['compare'], rule_by[logical]['reason']), ('ignore', REASON_EXCLUDED))
        self.assertEqual(rule_by['importsequencenumber']['compare'], 'ignore')
        # a column renamed in the target is found by its display name, and says how
        self.assertEqual((rule_by['new_contactmethod']['target'], rule_by['new_contactmethod']['compare']), ('new_preferredcontact', 'choice'))
        self.assertIn('display names alike', rule_by['new_contactmethod']['note'])
        self.assertEqual(rule_by['new_webjoin']['reason'], 'no column of the target was matched to it')
        # the columns left out are said with the action, by logical or display name; the config keeps them for the next time
        rule_by = {one['source']: one for one in self.call('check/plan/action/add', id=plan, add={**add, 'columnExcludeList': ['電話番号', 'new_town']})['actionList'][-1]['column']['columnList']}
        self.assertEqual([rule_by[one]['compare'] for one in ('new_phone', 'new_town', 'createdon')], ['ignore', 'ignore', 'same'])
        self.assertEqual(self.call('suggest/list')['columnExcludeList'], EXCLUDE_DEFAULT)
        self.call('app-config/set', key='check.columnMatchExcludeList', value=['createdon'])
        self.assertEqual(self.call('suggest/list')['columnExcludeList'], ['createdon'])
        rule_by = {one['source']: one for one in self.call('check/plan/action/add', id=plan, add=add)['actionList'][-1]['column']['columnList']}
        self.assertEqual((rule_by['createdon']['compare'], rule_by['modifiedon']['compare']), ('ignore', 'same'))
        # without matching, no column is compared yet
        self.assertEqual(self.call('check/plan/action/add', id=plan, add={**add, 'isColumnMatched': False})['actionList'][-1]['column']['columnList'], [])

    def test_a_set_of_tables_given_to_a_suggestion_is_a_plan_parameter_or_a_database_with_scopes(self):
        scope = self.call('scope/create', holder='cloud', type='table', itemList=['new_member', 'new_room'])['scope']
        ranked = self.call('suggest/table/match', source={'database': 'legacy'}, table='new_unit', target={'database': 'cloud'})['candidateList']
        self.assertEqual((ranked[0]['logical'], ranked[0]['reasonList'][0]), ('new_room', 'the same display name'))
        narrowed = self.call('suggest/table/match', source={'database': 'legacy'}, table='new_area', target={'database': 'cloud', 'tableScope': {'scope': scope['id']}})['candidateList']
        self.assertNotIn('new_area', [one['logical'] for one in narrowed])
        matched = self.call('suggest/column/match', source={'database': 'legacy'}, sourceTable='new_unit', target={'database': 'cloud'}, targetTable='new_room')
        self.assertIn({'source': 'new_propertyid', 'target': 'new_estateid'}, [{'source': one['source'], 'target': one['target']} for one in matched['pairList']])
        self.assertEqual(matched['excludeSaid'], EXCLUDE_DEFAULT)
        rank = self.call('suggest/column/rank', source={'database': 'legacy'}, sourceTable='new_memberbasic', column='new_phonearea', target={'database': 'cloud'}, targetTable='new_member', takenList=['new_phone'])
        self.assertEqual([(one['logical'], one.get('isTaken', False)) for one in rank['candidateList'][:2]], [('new_phone', True), ('new_phone1', False)])
        self.assertEqual(len(self.call('suggest/list')['suggestList']), 4)


class SuggestCase(unittest.TestCase):
    def test_names_are_compared_without_the_prefix_of_their_publisher(self):
        self.assertEqual([name_core(one) for one in ('new_member', 'cr1a2_member_name', 'account', 'a_b')], ['member', 'member_name', 'account', 'a_b'])
        self.assertEqual(name_score({'logical': 'new_member'}, {'logical': 'new_member'}), (1.0, 'the same logical name'))
        self.assertEqual(name_score({'logical': 'new_member'}, {'logical': 'cr1_member'})[1], 'the same logical name but for its prefix')
        self.assertEqual(name_score({'logical': 'new_a', 'name': '会員 情報'}, {'logical': 'cr1_b', 'name': '会員情報'})[1], 'the same display name')
        self.assertLess(name_score({'logical': 'new_member', 'name': '会員'}, {'logical': 'new_building', 'name': '建物'})[0], 0.4)

    def test_a_table_finds_its_likeliest_tables_by_names_and_columns(self):
        source = table('new_memberbasic', '会員基本情報', [('new_name', '氏名', 'String'), ('new_phone', '電話番号', 'String'), ('new_areaid', 'エリア', 'Lookup', {'targetList': ['new_area']})])
        target_list = [table('cr1_member', '会員情報', [('cr1_name', '氏名', 'String'), ('cr1_phone', '電話', 'String'), ('cr1_area', 'エリア', 'Lookup', {'targetList': ['cr1_area']})]),
                       table('cr1_area', 'エリア', [('cr1_name', '名前', 'String')]), table('cr1_memberlog', '会員ログ', [('cr1_text', '', 'Memo')] * 1)]
        ranked = table_rank(source, target_list)
        self.assertEqual(ranked[0]['logical'], 'cr1_member')
        self.assertEqual(ranked[0]['columnScore'], 1.0)
        # one to one: a target table is taken once, by the source table it is likeliest for
        pair_list = table_pair([source, table('new_area', 'エリア', [('new_name', '名前', 'String')]), table('new_nothing', '無関係')], target_list)
        self.assertEqual([(one['source']['logical'], (one['target'] or {}).get('logical')) for one in pair_list], [('new_memberbasic', 'cr1_member'), ('new_area', 'cr1_area'), ('new_nothing', None)])
        # the table of an N:N relationship corresponds to one of them only
        self.assertLess(table_rank(table('new_a_b', '', isIntersect=True), [table('new_a_b', '')])[0]['score'], 0.6)

    def test_columns_are_matched_one_to_one_by_names_and_types(self):
        source = table('new_m', '', [('new_name', '氏名', 'String'), ('new_count', '件数', 'Integer'), ('new_memo', '備考', 'String'), ('createdon', '作成日', 'DateTime'), lookup('new_areaid', 'new_area'), ('new_only', 'だけ', 'String')])
        target = table('cr1_m', '', [('cr1_name', '氏名', 'String'), ('cr1_count', '件数', 'DateTime'), ('cr1_note', '備考', 'Memo'), ('createdon', '作成日', 'DateTime'), lookup('cr1_area', 'cr1_area')])
        found = column_match(source, target)
        self.assertEqual([(one['source'], one['target']) for one in found['pairList']], [('new_name', 'cr1_name'), ('new_memo', 'cr1_note'), ('new_areaid', 'cr1_area')])
        # a type that cannot carry the values keeps a pair from being proposed; what is left out is said
        self.assertEqual((found['excludeList'], found['unmatchedSourceList'], found['unmatchedTargetList']), (['createdon'], ['new_count', 'new_only'], ['cr1_count']))
        self.assertEqual(column_match(source, target, exclude_list=[])['pairList'][2]['source'], 'createdon')
        self.assertEqual(column_match(source, target, exclude_list=['氏名'])['excludeList'], ['new_name'])
        ranked = column_rank(source['columnList'][2], target, limit=2)
        self.assertEqual((ranked[0]['logical'], ranked[0]['reasonList'][-1]), ('cr1_count', 'types differ: Integer, DateTime'))
        self.assertLess(ranked[0]['score'], 0.7)

    def test_rules_proposed_follow_the_types_of_each_pair(self):
        schema = {db: {one['logical']: one for one in example_schema_read(db)['tableList']} for db in ('legacy', 'cloud')}
        rule_by = {one['source']: one for one in rule_list_propose(schema['legacy']['new_unit'], schema['cloud']['new_room'])}
        self.assertEqual((rule_by['new_propertyid']['compare'], rule_by['new_propertyid']['target'], rule_by['new_propertyid']['lookup']), ('lookup', 'new_estateid', {'by': 'id'}))
        self.assertNotIn('note', rule_by['new_number'])


class ScanResultScopedCase(ApiCase):
    def test_a_scan_result_is_read_at_a_version_and_narrowed_by_scopes_of_its_database(self):
        canvas = next(one for one in self.call('canvas/list', database='legacy')['canvasList'] if one.get('action') == 'scan-all')
        head = self.call('canvas/get', database='legacy', id=canvas['id'])
        self.assertTrue(head['reading']['isHead'])
        self.assertNotIn('isMain', head['canvas'])
        table_all = {one['logical'] for one in head['tableList']}
        self.call('canvas/refresh', database='legacy', id=canvas['id'])
        version_list = self.call('canvas/get', database='legacy', id=canvas['id'])['versionList']
        older = next(one for one in version_list if not one.get('isHead'))
        old = self.call('canvas/get', database='legacy', id=canvas['id'], version=older['versionId'])
        self.assertEqual((old['reading']['versionId'], old['reading']['isHead']), (older['versionId'], False))
        self.assertIn('no version', self.refused('canvas/get', database='legacy', id=canvas['id'], version='gone'))
        # a table scope: its tables alone, with the option sets they use and not every one the scan read
        scope = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area', 'new_gone'])['scope']
        group = self.call('scope/group/create', holder='legacy', id=scope['id'], name='Core', itemList=['new_area'])['scope']['groupList'][0]
        scoped = self.call('canvas/get', database='legacy', id=canvas['id'], version=older['versionId'], tableScope={'scope': scope['id']})
        self.assertEqual({one['logical'] for one in scoped['tableList']}, {'new_memberbasic', 'new_area'})
        self.assertEqual((scoped['concern']['tableCount'], scoped['concern']['tableTotal']), (2, len(table_all)))
        self.assertEqual([one['level'] for one in scoped['problemList']], ['warning'])
        self.assertLess(sum(1 for item in scoped['itemList'] if item['kind'] == 'schema-choice'), sum(1 for item in head['itemList'] if item['kind'] == 'schema-choice'))
        grouped = self.call('canvas/get', database='legacy', id=canvas['id'], tableScope={'scope': scope['id'], 'groupList': [group['id']]})
        self.assertEqual([one['logical'] for one in grouped['tableList']], ['new_area'])
        # a scope that finds nothing draws nothing and says why; an option set scope narrows the option sets
        empty = self.call('scope/create', holder='legacy', type='table')['scope']
        nothing = self.call('canvas/get', database='legacy', id=canvas['id'], tableScope={'scope': empty['id']})
        self.assertEqual((nothing['tableList'], nothing['problemList'][0]['level']), ([], 'error'))
        choice_name = next(item['data']['logical'] for item in head['itemList'] if item['kind'] == 'schema-choice')
        choice_scope = self.call('scope/create', holder='legacy', type='choice', itemList=[choice_name])['scope']
        narrowed = self.call('canvas/get', database='legacy', id=canvas['id'], choiceScope={'scope': choice_scope['id']})
        self.assertEqual([item['data']['logical'] for item in narrowed['itemList'] if item['kind'] == 'schema-choice'], [choice_name])
        # the main canvas is no more: neither said of a database nor an api
        self.assertNotIn('canvasMain', self.call('database/get', id='legacy'))
        self.assertIn('canvas/main/set', self.refused('canvas/main/set', database='legacy', id=canvas['id']))



class ViewNarrowedCase(ApiCase):
    """a view of tables narrowed by a table scope, of option sets alone by an option set scope
    (doc/dmt_core_scope.md#narrowing-a-view): what a scope named by its reference selects, and the
    exports drawn of a database narrowed alike"""

    def test_a_scope_named_by_its_reference_selects_its_tables_and_its_groups(self):
        scope = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area', 'new_gone'])['scope']
        core = self.call('scope/group/create', holder='legacy', id=scope['id'], name='Core', itemList=['new_area'])['scope']['groupList'][0]
        more = self.call('scope/group/create', holder='legacy', id=scope['id'], name='More', itemList=['new_memberbasic'])['scope']['groupList'][1]
        whole = self.call('scope/select', ref={'holder': 'legacy', 'scope': scope['id']})
        self.assertEqual((sorted(whole['logicalList']), whole['missingCount'], whole['text']), (['new_area', 'new_memberbasic'], 1, 'Members'))
        one = self.call('scope/select', ref={'holder': 'legacy', 'scope': scope['id'], 'groupList': [core['id']]})
        self.assertEqual((one['logicalList'], one['text']), (['new_area'], 'Members:Core'))
        both = self.call('scope/select', ref={'holder': 'legacy', 'scope': scope['id'], 'groupList': [core['id'], more['id']]})
        self.assertEqual((sorted(both['logicalList']), both['text']), (['new_area', 'new_memberbasic'], 'Members:{Core,More}'))
        self.assertIn('holder', self.refused('scope/select', ref={'scope': scope['id']}))
