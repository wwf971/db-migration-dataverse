"""The example of Migration check input (doc/dmt_impl_example.md#in-the-input-workspace): what an instance of
an example added to the input workspace writes there beside its databases, so the tool shows its resources
working with nothing typed: **a versioned migration check plan in three versions**, the check of what the
migration plan of the instance migrates, its tables copied from the databases of the instance as read.

    version 1   alias "first draft", kept: a row count of the first pair of tables, a row comparison of the
                second, its column rules proposed from the columns
    version 2   alias "after review", kept: a column of the comparison compared through steps, a rule added,
                its note one space wider (a change of spacing alone), the rows of the count narrowed, a row
                comparison of a third pair added
    version 3   the latest, being written: the comparison made again under another id (the same two tables:
                found as the same action by them), the third moved first, an empty line in the description
                (spacing again)

So a comparison of any two of its versions shows each way two versions differ: an action added, one
changed, one the same, one moved, one matched by its tables and not its id, a difference of spacing alone.

Like every resource of an instance, the plan lies in the data folder of the instance (the partition
example/{instance} of the workspace object: a versioned plan is an item of it, input_version.py), and goes
when the instance is removed. It names nothing outside itself (its option set mappings are its rules' own).
"""
from __future__ import annotations

import copy
from typing import List, Optional, Tuple

from dmt.check_input.input_version import VersionedPlanStore, action_new
from dmt.util.ids import id_new

# the words of the example, in English as every example of the tool
PLAN_DESCRIPTION = 'What the migration of the example should have made in Cloud: rows counted, rows compared column by column.'
NOTE_COMPARE = 'Compared once the migration is done'


def _table_pair_list(project, mig_plan_id: str) -> List[Tuple[str, str]]:
    """the pairs of tables (source, target logical names) the migration plan of the instance maps, in its order"""
    from dmt.mig.mig_plan import MigPlan
    plan = MigPlan(project, mig_plan_id)
    logical_by_id = {}
    for table in plan.table_list:
        version_list = table.get('versionList') or []
        logical_by_id[table['id']] = ((version_list[-1] if version_list else {}).get('definition') or {}).get('logical') or ''
    out = []
    for one in plan.data.get('tableMapList') or []:
        source = logical_by_id.get((one.get('source') or {}).get('table') or '', '')
        target = logical_by_id.get((one.get('target') or {}).get('table') or '', '')
        if source and target and (source, target) not in out:
            out.append((source, target))
    return out


def _side(project, database: str, logical: str) -> Optional[dict]:
    from dmt.check_input.input_table import side_take
    try:
        return side_take(project, database, logical)['side']
    except Exception:
        return None


def _rule_list(source: dict, target: dict) -> List[dict]:
    from dmt.check_input.input_table import rule_propose
    return rule_propose(source['table'], target['table'])['ruleList']


def _first_compared(rule_list: List[dict], string_only: bool, source: dict) -> Optional[int]:
    """the place of the first rule comparing a column as the same value (of a text column, string_only)"""
    type_by = {one['logical']: one.get('type') for one in source['table'].get('columnList') or []}
    for index, rule in enumerate(rule_list):
        if rule.get('compare') == 'same' and rule.get('source') and (not string_only or type_by.get(rule['source']) in ('String', 'Memo')):
            return index
    return None


def input_example_build(b) -> None:
    """the versioned plan of an instance added to the input workspace (b: example-data/python/dmt_example/build.py ExampleBuild).
    Needs the migration plan of the instance and its databases as read: an instance not read yet (its
    databases behind the mock Web API) gets none, said in its steps"""
    project = b.project
    database = b.out.get('database') or {}
    if not b.out.get('plan') or not database.get('source') or not database.get('target'):
        b.step('input', 'no versioned check plan: the databases of the instance are not read yet')
        return
    pair_list = [(source, target, _side(project, database['source'], source), _side(project, database['target'], target)) for source, target in _table_pair_list(project, b.out['plan'])]
    pair_list = [one for one in pair_list if one[2] and one[3]]
    if len(pair_list) < 3:
        b.step('input', 'no versioned check plan: the migration plan of the instance maps fewer than three pairs of tables found in its databases')
        return
    # the two tables of most columns compared (a table renamed in the target first: what a check is for), the
    # one of fewest counted
    width = lambda one: (one[0] != one[1], len(one[2]['table'].get('columnList') or []))  # noqa: E731
    ranked = sorted(pair_list, key=width, reverse=True)
    compare_pair, third_pair = ranked[0], ranked[1]
    # counted: the table of fewest columns that has a time of creation (so its rows can be narrowed by it)
    has_created = lambda one: any(column['logical'] == 'createdon' for column in one[3]['table'].get('columnList') or [])  # noqa: E731
    count_pair = min(ranked[2:], key=lambda one: (not has_created(one), len(one[2]['table'].get('columnList') or [])))
    store = VersionedPlanStore(project)
    name = b.name('migration check (versioned)')
    # version 1: a row count, and a row comparison its rules proposed from its columns
    count_action = action_new({'name': f'{count_pair[0]}: rows counted', 'check': 'row-count', 'source': count_pair[2], 'target': count_pair[3]})
    rule_list = _rule_list(compare_pair[2], compare_pair[3])
    compare_action = action_new({'check': 'row-compare', 'source': compare_pair[2], 'target': compare_pair[3], 'identify': {'by': 'guid'}, 'columnList': rule_list,
                                 'note': NOTE_COMPARE})
    plan = {'name': name, 'description': PLAN_DESCRIPTION, 'source': {'name': 'Legacy'}, 'target': {'name': 'Cloud'}, 'option': {'batchSize': 100},
            'actionList': [count_action, compare_action]}
    made = store.create(name, plan, partition=b.folder)
    pid = made['id']
    store.keep(pid, note='The first actions: what is counted, what is compared', alias='first draft')
    # version 2: reviewed. A text column compared through steps, the note one space wider, the count narrowed
    # to rows that have a creation time, a third pair compared
    plan = store.latest(pid)
    compare = next(one for one in plan['actionList'] if one['id'] == compare_action['id'])
    at = _first_compared(compare['columnList'], True, compare_pair[2])
    if at is not None:
        compare['columnList'][at] = {**compare['columnList'][at], 'compare': 'pipeline', 'stepList': [{'op': 'trim'}, {'op': 'collapse-space'}], 'targetStepList': [{'op': 'trim'}]}
    compare['note'] = NOTE_COMPARE.replace('once the', 'once  the')
    count = next(one for one in plan['actionList'] if one['id'] == count_action['id'])
    if any(column['logical'] == 'createdon' for column in count['target']['table'].get('columnList') or []):
        count['targetFilter'] = {'op': 'and', 'itemList': [{'column': 'createdon', 'op': 'is-not-empty'}]}
    third_action = action_new({'check': 'row-compare', 'source': third_pair[2], 'target': third_pair[3], 'identify': {'by': 'guid'},
                               'columnList': _rule_list(third_pair[2], third_pair[3])}, {one['id'] for one in plan['actionList']})
    plan['actionList'].append(third_action)
    store.write_latest(pid, plan)
    store.keep(pid, note='After the review: a text compared without its spaces, the count narrowed, a third pair compared', alias='after review')
    # version 3, being written: the comparison made again (another id, the same tables), the third run first,
    # an empty line in the description
    plan = store.latest(pid)
    before = next(one for one in plan['actionList'] if one['id'] == compare_action['id'])
    again = copy.deepcopy(before)
    again['id'] = id_new()
    again['batchSize'] = 500
    at = _first_compared(again['columnList'], False, compare_pair[2])
    if at is not None:
        again['columnList'][at] = {**again['columnList'][at], 'note': 'checked again by hand'}
    plan['actionList'] = [next(one for one in plan['actionList'] if one['id'] == third_action['id']), _action_of(plan, count_action['id']), again]
    plan['description'] = PLAN_DESCRIPTION.replace(': rows counted', ':\n\nrows counted')
    store.write_latest(pid, plan)
    b.out['inputPlan'] = pid
    b.step('input', f'{pid}: a versioned check plan in 3 versions ("first draft", "after review", the latest being written), '
                    f'{compare_pair[0]} → {compare_pair[1]} compared, {count_pair[0]} counted, {third_pair[0]} → {third_pair[1]} added')


def _action_of(plan: dict, aid: str) -> dict:
    return next(one for one in plan['actionList'] if one['id'] == aid)

