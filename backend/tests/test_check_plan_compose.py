"""A migration check plan made of the actions of others (doc/chk_impl.md#a-plan-made-of-other-plans)."""
from __future__ import annotations

from dmt.api.registry import api_call
from dmt.check.check_plan import plan_action_add, plan_create, plan_get, plan_table_column_remove, plan_update
from dmt.core.resource import ConnectionStore, DatabaseStore

from tests.test_check import CheckCase, run_to_end, summary_of


class TestCompose(CheckCase):
    def plan_two(self):
        """a plan taking its rules from a migration plan, and one written by hand"""
        derived = plan_create(self.project, name='Derived', mig_plan=self.example.plan_make())
        by_hand = self.plan_of_pair('new_area', 'new_area', name='Areas by hand', column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]})
        plan_update(self.project, by_hand, {'name': 'By hand', 'option': {'batchSize': 7}})
        return derived, plan_get(self.project, by_hand)

    def test_what_there_is_to_choose_from(self):
        derived, by_hand = self.plan_two()
        found = {one['id']: one for one in self.call('check/plan/compose/source')['planList']}
        self.assertEqual([one['id'] for one in found[derived['id']]['actionList']], [one['id'] for one in derived['actionList']])
        action = found[by_hand['id']]['actionList'][0]
        self.assertEqual((action['name'], action['isNamed'], action['source']['logical'], action['source']['database'], action['target']['database']), ('Areas by hand', True, 'new_area', 'legacy', 'cloud'))
        # an action without a name of its own is called by its two tables
        self.assertFalse(found[derived['id']]['actionList'][0]['isNamed'])
        self.assertIn(' → ', found[derived['id']]['actionList'][0]['name'])

    def test_actions_of_two_plans_in_an_order_of_ones_own_run_as_they_did(self):
        derived, by_hand = self.plan_two()
        by_table = {one['tableBySide']['source']['logical']: one for one in derived['actionList']}
        chosen = [{'plan': derived['id'], 'action': by_table['new_memberbasic']['id'], 'name': '会員の照合'}, {'plan': by_hand['id'], 'action': by_hand['actionList'][0]['id']},
                  {'plan': derived['id'], 'action': by_table['new_propertymaster']['id']}]
        before = [plan_get(self.project, one['id'])['revision'] for one in (derived, by_hand)]
        preview = self.call('check/plan/compose', actionList=chosen, isPreview=True)
        self.assertEqual([(one['role'], one['database'], one['bound'], one['param'], one['actionCount'], one['planList']) for one in preview['databaseList']],
                         [('source', 'legacy', 'legacy', 'source', 3, ['Derived', 'By hand']), ('target', 'cloud', 'cloud', 'target', 3, ['Derived', 'By hand'])])
        count = len(self.call('check/plan/list')['planList'])
        made = self.call('check/plan/compose', actionList=chosen, name='Combined')
        self.assertEqual(len(self.call('check/plan/list')['planList']), count + 1)
        # in the order given, under the names given; the rules still taken from the migration plan, as a parameter of its own
        self.assertEqual([one['resolved']['name'] for one in made['actionList']][:2], ['会員の照合', 'Areas by hand'])
        self.assertEqual([(one['id'], one['type']) for one in made['paramList']], [('source', 'database'), ('target', 'database'), ('migration', 'mig-plan')])
        self.assertTrue(made['isRunnable'], made['problemList'])
        self.assertEqual(made['option']['batchSize'], 7)
        self.assertIn('Derived (version 1: 2 actions)', made['note'])
        self.assertEqual(made['dependList'], [])
        # the plans it came from are as they were
        self.assertEqual([plan_get(self.project, one['id'])['revision'] for one in (derived, by_hand)], before)
        # what each action finds is what it found in its own plan
        mine, first, second = (summary_of(run_to_end(self.project, one)) for one in (made['id'], derived['id'], by_hand['id']))
        self.assertEqual(mine, {'new_memberbasic': first['new_memberbasic'], 'new_area': second['new_area'], 'new_propertymaster': first['new_propertymaster']})

    def test_a_table_two_plans_describe_differently_is_kept_in_versions(self):
        _derived, one = self.plan_two()
        other = plan_get(self.project, self.plan_of_pair('new_area', 'new_area', name='Other', column={'from': 'inline', 'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'}]}))
        table = next(each for each in other['tableList'] if each['param'] == 'source')
        dropped = next(column['logical'] for column in other['tableById'][table['id']]['definitionByVersion']['1']['columnList'] if column['logical'] not in ('new_areaid', 'new_name'))
        plan_table_column_remove(self.project, other['id'], table['id'], dropped)
        chosen = [{'plan': plan['id'], 'action': plan['actionList'][0]['id']} for plan in (one, other)]
        made = self.call('check/plan/compose', actionList=chosen)
        area = [each for each in made['tableList'] if each['param'] == 'source']
        self.assertEqual((len(area), len(area[0]['versionList'])), (1, 2))
        self.assertEqual([action['source'] for action in made['actionList']], [{'table': area[0]['id'], 'version': 1}, {'table': area[0]['id'], 'version': 2}])
        self.assertTrue(any('described differently' in note for note in made['noteList']), made['noteList'])
        self.assertTrue(made['isRunnable'])
        # the same table of both sides, said once by both
        self.assertEqual([len(each['versionList']) for each in made['tableList'] if each['param'] == 'target'], [1])

    def test_mappings_and_option_sets_come_with_their_rules(self):
        derived, _by_hand = self.plan_two()
        key = self.call('check/plan/table-map/list', id=derived['id'], param='migration')['choiceMapList'][0]['key']
        plan_id_list = []
        for count in (1, 2):
            plan = plan_create(self.project, name=f'Mapped {count}', param_list=[{'type': 'database', 'database': 'legacy'}, {'type': 'database', 'database': 'cloud'}, {'type': 'mig-plan', 'plan': derived['paramList'][2]['plan']}])
            made = self.call('check/plan/choice/import', id=plan['id'], param='migration', key=key, name='Contact')['choiceMap']
            if count == 2:
                self.call('check/plan/choice/set', id=plan['id'], key=made['key'], map={**made, 'onMissing': 'keep'})
            plan_action_add(self.project, plan['id'], {'action': {'kind': 'row-compare', 'source': {'param': 'source', 'table': 'new_memberbasic'}, 'target': {'param': 'target', 'table': 'new_member'}, 'column': {'from': 'inline', 'columnList': [
                {'source': 'new_contactmethod', 'target': 'new_preferredcontact', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'from': 'plan', 'key': made['key']}}}]}}})
            plan_id_list.append(plan['id'])
            made_key = made['key']
        chosen = [{'plan': pid, 'action': plan_get(self.project, pid)['actionList'][0]['id']} for pid in plan_id_list]
        made = self.call('check/plan/compose', actionList=chosen)
        # two mappings of one key holding something else: two, each rule through its own
        self.assertEqual([(one['key'], one['onMissing']) for one in made['choiceMapList']], [(made_key, 'fail'), (f'{made_key}-2', 'keep')])
        self.assertEqual([one['column']['columnList'][0]['choice']['map']['key'] for one in made['actionList']], [made_key, f'{made_key}-2'])
        self.assertTrue(made['isRunnable'], made['problemList'])
        # no migration plan: nothing taken by reference is in it
        self.assertEqual([one['type'] for one in made['paramList']], ['database', 'database'])

    def test_what_they_read_is_pointed_at_another_database(self):
        _derived, by_hand = self.plan_two()
        connection = ConnectionStore(self.project).create({'id': 'other-local', 'method': 'local', 'url': './local-db/cloud'})
        DatabaseStore(self.project).create({'id': 'rehearsal', 'name': 'Rehearsal', 'connection': connection['id']})
        chosen = [{'plan': by_hand['id'], 'action': by_hand['actionList'][0]['id']}]
        made = self.call('check/plan/compose', actionList=chosen, bindingList=[{'slot': 'target:cloud', 'database': 'rehearsal'}])
        self.assertEqual([(one['id'], one['database'], one['connection']) for one in made['paramList']], [('source', 'legacy', 'legacy-local'), ('target', 'rehearsal', 'other-local')])
        self.assertTrue(made['isRunnable'], made['problemList'])
        unbound = self.call('check/plan/compose', actionList=chosen, bindingList=[{'slot': 'target:cloud', 'database': None}])
        self.assertEqual([one['binding'] for one in unbound['paramList']], ['bound', 'none'])

    def test_what_cannot_be_taken_is_refused(self):
        _derived, by_hand = self.plan_two()
        for chosen, word in (([], 'one action at least'), ([{'plan': by_hand['id'], 'action': 'nothing'}], 'has no action'), ([{'plan': 'nothing', 'action': 'x'}], 'nothing')):
            answer = api_call('check/plan/compose', {'actionList': chosen}, self.ctx)
            self.assertNotEqual(answer['code'], 0)
            self.assertIn(word, answer['message'])
        # the same action twice: two actions, each an id of its own
        twice = self.call('check/plan/compose', actionList=[{'plan': by_hand['id'], 'action': by_hand['actionList'][0]['id'], 'name': name} for name in ('one', 'two')])
        self.assertEqual(len({one['id'] for one in twice['actionList']}), 2)
