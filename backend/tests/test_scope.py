"""Scopes, their groups, what is of concern through them, the suggestions and the migration order of
tables (doc/dmt_core_scope.md, doc/dmt_impl_suggest.md, doc/dmt_core_database.md#the-migration-order-of-tables),
on the example: the items of a scope held against what was read, a scope kept under a database and
under a check plan, imported and derived, its groups named alone and together, the tables and option
sets of concern of a check plan, tables and columns matched by their names, and the order tables are
migrated in with its cycles."""
from __future__ import annotations

import re
import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call
from dmt.check.check_plan import plan_freeze
from dmt.check.check_rule import REASON_EXCLUDED, rule_list_propose
from dmt.core.graph import project_graph
from dmt_example.migration_small import example_schema_read
from dmt.schema.mig_table_order import table_order_compute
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


class TableOrderCase(ApiCase):
    def test_tables_are_ordered_by_their_lookups(self):
        schema = {'tableList': [table('new_c', 'C', [lookup('new_b', 'new_b')]), table('new_b', 'B', [lookup('new_a', 'new_a'), lookup('new_owner', 'systemuser')]),
                                table('new_a', 'A', [lookup('new_parent', 'new_a'), lookup('createdby', 'new_c'), lookup('modifiedby', 'systemuser')]),
                                table('new_alone', '')], 'relationshipManyToManyList': []}
        found = table_order_compute(schema)
        self.assertEqual([(one['logical'], one['level']) for one in found['tableList']], [('new_a', 0), ('new_alone', 0), ('new_b', 1), ('new_c', 2)])
        self.assertTrue(found['isOrdered'])
        # a table looking itself up orders nothing between tables: its own lookup is deferred
        self.assertEqual((found['count']['self'], found['groupList'][0]['deferList']), (1, [{'table': 'new_a', 'column': 'new_parent', 'columnName': '', 'target': 'new_a', 'isRequired': False}]))
        # a table looked up that is not among those ordered is taken to be there; a lookup the platform writes
        # itself (who made a row, who changed it) orders nothing, so it closes no cycle and names nothing outside
        self.assertEqual(found['externalList'], [{'logical': 'systemuser', 'byList': ['new_b'], 'columnList': [{'table': 'new_b', 'logical': 'new_owner', 'name': '', 'isRequired': False}]}])
        self.assertEqual(found['count']['cycle'], 0)
        self.assertEqual([(one['level'], one['tableCount']) for one in found['levelList']], [(0, 2), (1, 1), (2, 1)])
        # only the tables asked for: a lookup to one left out orders nothing
        narrowed = table_order_compute(schema, ['new_c', 'new_b'])
        self.assertEqual(([one['logical'] for one in narrowed['tableList']], [one['logical'] for one in narrowed['externalList']]), (['new_b', 'new_c'], ['new_a', 'systemuser']))

    def test_a_cycle_is_a_group_written_with_some_lookups_deferred(self):
        schema = {'tableList': [table('new_order', '', [lookup('new_customer', 'new_customer', True), lookup('new_lastline', 'new_line')]), table('new_line', '', [lookup('new_order', 'new_order', True)]),
                                table('new_customer', '', [lookup('new_lastorder', 'new_order')]), table('new_after', '', [lookup('new_line', 'new_line')]), table('new_before', '')],
                  'relationshipManyToManyList': []}
        found = table_order_compute(schema)
        group = next(one for one in found['groupList'] if one['isCycle'])
        self.assertFalse(found['isOrdered'])
        self.assertEqual(sorted(group['tableList']), ['new_customer', 'new_line', 'new_order'])
        # the lookups that may be empty are deferred rather than those that must be filled
        self.assertEqual(sorted((one['table'], one['column']) for one in group['deferList']), [('new_customer', 'new_lastorder'), ('new_order', 'new_lastline')])
        self.assertTrue(all(not one['isRequired'] for one in group['deferList']))
        self.assertEqual(group['tableList'], ['new_customer', 'new_order', 'new_line'])
        # what waits for the cycle stands one level after it; what waits for nothing stands with it
        level_of = {one['logical']: one['level'] for one in found['tableList']}
        self.assertEqual((level_of['new_before'], level_of['new_order'], level_of['new_after']), (0, 0, 1))
        self.assertEqual((found['count']['cycle'], found['count']['cycleTable'], found['count']['deferred']), (1, 3, 2))
        deferred = {(one['source'], one['target']) for one in found['edgeList'] if one['isDeferred']}
        self.assertEqual(deferred, {('new_customer', 'new_order'), ('new_order', 'new_line')})

    def test_the_table_of_a_many_to_many_relationship_comes_after_the_two_it_joins_and_many_tables_are_no_trouble(self):
        schema = {'tableList': [table('new_a_b', '', isIntersect=True), table('new_a', ''), table('new_b', '')],
                  'relationshipManyToManyList': [{'schema': 'new_a_b', 'intersect': 'new_a_b', 'table1': 'new_a', 'column1': 'new_aid', 'table2': 'new_b', 'column2': 'new_bid'}]}
        self.assertEqual([(one['logical'], one['level']) for one in table_order_compute(schema)['tableList']], [('new_a', 0), ('new_b', 0), ('new_a_b', 1)])
        # a chain of thousands of tables: no recursion to run out of
        chain = {'tableList': [table(f'new_t{index}', '', [lookup('new_up', f'new_t{index - 1}')] if index else []) for index in range(3000)], 'relationshipManyToManyList': []}
        found = table_order_compute(chain)
        self.assertEqual((found['count']['level'], found['tableList'][-1]['logical']), (3000, 'new_t2999'))

    def test_an_order_is_an_action_of_a_database_kept_under_it(self):
        scope = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area', 'new_unit', 'new_gone'])['scope']
        group = self.call('scope/group/create', holder='legacy', id=scope['id'], name='Core', itemList=['new_area', 'new_memberbasic'])['scope']['groupList'][0]
        whole = self.call('database/order/run', id='legacy')['order']
        self.assertEqual((whole['name'], whole['from']['kind'], whole['scope'], whole['count']['table'], whole['count']['level']), ('Migration order 1', 'active', None, 7, 3))
        full = self.call('database/order/get', id='legacy', order=whole['id'])['order']
        self.assertEqual([(one['logical'], one['level']) for one in full['result']['tableList']],
                         [('new_area', 0), ('new_propertymaster', 0), ('systemuser', 0), ('new_memberbasic', 1), ('new_property', 1), ('new_systemuser_new_area', 1), ('new_unit', 2)])
        # who made and changed a row is written by the platform: those lookups order nothing, so the users look nothing up
        self.assertEqual((full['result']['count']['self'], full['result']['count']['cycle']), (0, 0))
        # of a scan result (a canvas), of the tables of a scope, of a group of it: a warning for what is not found
        canvas = self.call('database/order/list', id='legacy')['canvasList'][0]
        scoped = self.call('database/order/run', id='legacy', canvas=canvas['id'], scope={'scope': scope['id']})['order']
        self.assertEqual((scoped['from']['kind'], scoped['scope']['name'], scoped['scope']['missingList'], scoped['count']['table']), ('canvas', 'Members', ['new_gone'], 3))
        # a table looked up that the scope leaves out is taken to be there already
        external = self.call('database/order/get', id='legacy', order=scoped['id'])['order']['result']['externalList']
        self.assertEqual([one['logical'] for one in external], ['new_property', 'new_propertymaster'])
        grouped = self.call('database/order/run', id='legacy', scope={'scope': scope['id'], 'groupList': [group['id']]})['order']
        self.assertEqual((grouped['scope']['text'], grouped['count']['table']), ('Members:Core', 2))
        # sent as a message, its reply says what it found and where it is
        reply = self.call('message/send', kind='database.order', target='/database/legacy', param={'scope': {'scope': scope['id']}})['reply']
        self.assertEqual((reply['status'], reply['title']), ('ok', '3 tables in 1 level'))
        self.assertEqual(reply['content'][0]['itemList'][1], {'label': 'Scope', 'value': 'Members'})
        self.assertTrue(any(one.get('name') == 'resource-link' for one in reply['content']))
        # in the graph under its database, renamed by its path, removed
        self.call('resource/rename', path=f'/database/legacy/order/{whole["id"]}', name='Everything')
        node_list = [one for one in project_graph(self.project)['nodeList'] if one['kind'] == 'table-order']
        self.assertEqual(len(node_list), 4)
        self.assertEqual(next(one for one in node_list if one['path'].endswith(whole['id']))['label'], 'Everything')
        self.call('database/order/remove', id='legacy', order=whole['id'])
        self.assertEqual(len(self.call('database/order/list', id='legacy')['orderList']), 3)
        self.assertIn('nothing is of concern', self.refused('database/order/run', id='legacy', scope={'scope': self.call('scope/create', holder='legacy', type='table')['scope']['id']}))

    def test_an_order_is_written_as_excel_a_block_per_table_a_row_per_lookup(self):
        from openpyxl import load_workbook
        import base64
        import io
        scope = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area', 'new_unit'])['scope']
        scoped = self.call('database/order/run', id='legacy', scope={'scope': scope['id']})['order']
        # a table left out is looked up from outside: by which tables, and by which columns
        external = {one['logical']: one for one in self.call('database/order/get', id='legacy', order=scoped['id'])['order']['result']['externalList']}
        self.assertTrue(external and all(one['columnList'] and {column['table'] for column in one['columnList']} == set(one['byList']) for one in external.values()))
        order = self.call('database/order/run', id='legacy')['order']
        full = self.call('database/order/get', id='legacy', order=order['id'])['order']
        reply = self.call('message/send', kind='database.order.export', target='/database/legacy', param={'order': order['id'], 'language': 'ja', 'fileName': 'order'})['reply']
        result = next(one for one in reply['content'] if one.get('name') == 'mig-table-order-excel')['data']
        self.assertEqual((result['fileName'], result['tableCount']), ('order.xlsx', 7))
        file = self.call('mig-table-order-excel/download', exportId=result['exportId'])
        book = load_workbook(io.BytesIO(base64.b64decode(file['base64'])))
        self.assertEqual(book.sheetnames, ['概要', '可視化', '移行順序', '循環', '順序外の参照先'])
        sheet = book['移行順序']
        rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=2)]
        # every table in order, both its names; a row per lookup, the table's cells merged down its block
        self.assertEqual([row[4] for row in rows if row[4]], [one['logical'] for one in full['result']['tableList']])
        unit = next(index for index, row in enumerate(rows) if row[4] == 'new_unit')
        self.assertTrue(any(row[8] == 'new_property' and row[9] == '前のレベル：レベル 2' and row[10] == '行と一緒に' for row in rows[unit:]))
        # each table's own cells are merged down the rows of its lookups
        start_list = [index for index, row in enumerate(rows) if row[4]] + [len(rows)]
        block_list = [(start + 2, end + 1) for start, end in zip(start_list, start_list[1:]) if end - start > 1]
        self.assertTrue(block_list)
        merged = {str(one) for one in sheet.merged_cells.ranges}
        self.assertTrue(all(f'A{first}:A{last}' in merged and f'E{first}:E{last}' in merged for first, last in block_list))
        # in Japanese, in a font made for it
        self.assertEqual((sheet['A2'].font.name, book['概要']['A1'].font.name), ('Yu Gothic UI', 'Yu Gothic UI'))

    def test_the_views_of_an_order_are_drawn_on_a_sheet_and_its_lookups_are_a_matrix(self):
        from openpyxl import load_workbook
        import base64
        import io
        import zipfile
        from dmt.plugins.mig_table_order_excel import CROSS_CENTER_FILL, CROSS_FILL, workbook_bytes
        order = self.call('database/order/run', id='legacy')['order']
        full = self.call('database/order/get', id='legacy', order=order['id'])['order']
        picture = {'width': 300, 'height': 90, 'itemList': [{'type': 'box', 'shape': 'roundRect', 'x': 0, 'y': 0, 'width': 120, 'height': 40, 'fill': 'FFFFFF', 'line': '3B82F6',
                                                              'paragraphList': [[{'text': 'Area', 'size': 12, 'isBold': True}]]},
                                                             {'type': 'line', 'pointList': [[60, 40], [60, 80], [200, 80]], 'isArrow': True}]}
        reply = self.call('message/send', kind='database.order.export', target='/database/legacy',
                          param={'order': order['id'], 'language': 'en', 'pictureList': [{'id': 'lane', 'picture': picture}, {'id': 'level', 'picture': picture}]})['reply']
        result = next(one for one in reply['content'] if one.get('name') == 'mig-table-order-excel')['data']
        data = base64.b64decode(self.call('mig-table-order-excel/download', exportId=result['exportId'])['base64'])
        book = load_workbook(io.BytesIO(data))
        self.assertEqual(book.sheetnames, ['Summary', 'Visualization', 'Order', 'Cycles', 'Looked up from outside'])
        # each view a group of shapes of Excel, in the order of the views, under its caption
        drawing = zipfile.ZipFile(io.BytesIO(data)).read('xl/drawings/drawing1.xml').decode('utf-8')
        self.assertEqual(re.findall(r'<xdr:nvGrpSpPr><xdr:cNvPr id="\d+" name="([^"]+)"', drawing), ['Levels', 'Swimlanes'])
        self.assertIn('<a:t>Area</a:t>', drawing)
        self.assertIn('<a:tailEnd type="triangle"', drawing)
        sheet = book['Visualization']
        # the matrix at the top, the views under it
        caption = [sheet.cell(row, 1).value for row in range(1, sheet.max_row + 1)]
        self.assertEqual(caption[2], 'Matrix of the lookups')
        self.assertLess(caption.index('Levels'), caption.index('Swimlanes'))
        # the log keeps which views were sent, not their pictures
        request = next(one for one in self.call('message/list')['messageList'] if one.get('role') == 'request' and one['kind'] == 'database.order.export')
        self.assertEqual(request['param']['pictureList'], ['lane', 'level'])
        # the matrix: a row and a column per table in order, a dot where the row looks the column up, its columns in a comment
        table_list = full['result']['tableList']
        head = next(row for row in range(1, sheet.max_row + 1) if sheet.cell(row, 4).value == table_list[0]['logical']) - 1
        place = {one['logical']: index for index, one in enumerate(table_list)}
        cell = sheet.cell(head + 1 + place['new_unit'], 5 + place['new_property'])
        self.assertEqual(cell.value, '●')
        name_of = {one['logical']: one.get('name') or one['logical'] for one in table_list}
        self.assertTrue(cell.comment.text.startswith(f'{name_of["new_unit"]} → {name_of["new_property"]}\n'))
        self.assertIsNone(sheet.cell(head + 1 + place['new_property'], 5 + place['new_unit']).value)
        # the levels divided by thick lines
        first_of_level_2 = next(index for index, one in enumerate(table_list) if one['level'] == 1)
        self.assertEqual(sheet.cell(head + 1 + first_of_level_2, 1).border.top.style, 'thick')
        self.assertEqual(sheet.cell(head + 1, 5 + first_of_level_2).border.left.style, 'thick')
        # a cycle is a cross: its rows and its columns bright, lighter where they cross
        cycle = {'result': {'tableList': [{'logical': 'a', 'name': 'A', 'level': 0, 'order': 1, 'group': 'a'}, {'logical': 'b', 'name': 'B', 'level': 1, 'order': 2, 'group': 'g'},
                                          {'logical': 'c', 'name': 'C', 'level': 1, 'order': 3, 'group': 'g'}],
                            'groupList': [{'id': 'a', 'level': 0, 'tableList': ['a']}, {'id': 'g', 'level': 1, 'isCycle': True, 'tableList': ['b', 'c'], 'deferList': []}],
                            'edgeList': [{'source': 'b', 'target': 'c', 'columnList': [], 'isInGroup': True}, {'source': 'c', 'target': 'b', 'columnList': [], 'isInGroup': True, 'isDeferred': True},
                                         {'source': 'b', 'target': 'a', 'columnList': []}], 'levelList': [], 'externalList': [], 'count': {}}}
        matrix = load_workbook(io.BytesIO(workbook_bytes(cycle, 'db')[0]))['Visualization']
        top = next(row for row in range(1, matrix.max_row + 1) if matrix.cell(row, 4).value == 'a')
        fill = lambda row, column: matrix.cell(top + row, 5 + column).fill.fgColor.rgb[-6:]  # noqa: E731
        self.assertEqual((fill(1, 1), fill(2, 2), fill(1, 0), fill(0, 1)), (CROSS_CENTER_FILL, CROSS_CENTER_FILL, CROSS_FILL, CROSS_FILL))
        self.assertEqual(matrix.cell(top + 2, 6).font.color.rgb[-6:], 'DC2626')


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

    def test_the_er_diagram_exported_is_narrowed_by_a_table_scope(self):
        from dmt.plugins.er_diagram_html import export_run
        whole = export_run(self.project, 'legacy')
        scope = self.call('scope/create', holder='legacy', type='table', name='Members', itemList=['new_memberbasic', 'new_area'])['scope']
        narrowed = export_run(self.project, 'legacy', tableScope={'scope': scope['id']})
        self.assertEqual(narrowed['tableCount'], 2)
        self.assertLess(narrowed['tableCount'], whole['tableCount'])
        self.assertEqual(narrowed['choiceAsideCount'], 0)
        self.assertEqual((narrowed['source']['tableScope']['text'], narrowed['source']['tableScope']['tableCount']), ('Members', 2))
        empty = self.call('scope/create', holder='legacy', type='table', itemList=['new_gone'])['scope']
        with self.assertRaises(Exception) as caught:
            export_run(self.project, 'legacy', tableScope={'scope': empty['id']})
        self.assertIn('nothing of the canvas is in the scope', str(caught.exception))

    def test_the_option_sets_exported_are_narrowed_by_an_option_set_scope(self):
        from dmt.plugins.option_set_excel import export_run, snapshot_read
        from dmt.schema.database_object import DatabaseObject
        known = DatabaseObject(self.project, 'legacy')
        snapshot, _ = snapshot_read(known)
        name_list = [one['name'] for one in snapshot['itemList']][:2]
        self.assertEqual(len(name_list), 2)
        scope = self.call('scope/create', holder='legacy', type='choice', name='Two sets', itemList=name_list)['scope']
        whole = export_run(self.project, 'legacy')
        narrowed = export_run(self.project, 'legacy', choice_scope={'scope': scope['id']})
        self.assertEqual(narrowed['optionSetCount'], 2)
        self.assertLess(narrowed['optionSetCount'], whole['optionSetCount'])
        self.assertEqual((narrowed['choiceScope']['text'], narrowed['choiceScope']['count']), ('Two sets', 2))


if __name__ == '__main__':
    unittest.main()
