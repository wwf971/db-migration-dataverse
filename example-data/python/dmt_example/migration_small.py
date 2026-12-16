"""The small example (doc/dmt_impl_example.md#the-small-example): seven tables of Legacy and Cloud and
about a hundred rows, every resource of the tools made of them. Its functions are also what the tests
build on (tests/fixture.py), at the sizes they ask for.

    example_schema_read     the tables of the two databases, in the neutral form (example-data/data/
                            migration-small-legacy.yaml, migration-small-cloud.yaml)
    seed_rows          rows of Legacy (the source) and what Cloud (the target) has already, with records
                       meant to fail (a town too long, an empty name the target requires), a user Cloud
                       lacks, and records found in the target already, the same or not (a conflict)
    example_plan_decide     what a person decided in the migration plan beyond what the names told
    example_check_create    the migration check plan, showing each way a rule may be said, and its
                            execution, run
    example_check_revise    what a person changed in it after that run: two versions more
    build              an instance (example-data/python/dmt_example/build.py ExampleBuild): local databases, connections
                       (local, or the mock Web API), a pool of accounts, the scans, a migration plan
                       (version 1 as made, version 2 as decided), an execution of it bound to the pool,
                       two diagrams (one held, one imported from the documents of the instance), a
                       migration check plan in four versions with an execution of its second, run. Names
                       of no real system
"""
from __future__ import annotations

import os
import random
import uuid
from typing import Dict, List, Optional, Sequence

import yaml

from dmt.core.project import Project
from dmt.core.resource import PoolStore
from dmt.local.store import LocalDataverse
from dmt.schema.database_object import DatabaseObject
from dmt.util.fileio import text_write_atomic

HERE = os.path.dirname(os.path.abspath(__file__))
# the source of the example is Legacy, its target Cloud: names of no real system
EXAMPLE_DB = {'source': 'legacy', 'target': 'cloud'}
# the sizes of an instance of the small example: several dozen rows on each side
SMALL_SIZE = {'rowCount': 10, 'masterCount': 8, 'memberFail': (3,), 'propertyEmpty': (5,)}


def _data_dir() -> str:
    """the tables of the example (read by its Rust version too): example-data/data of the checkout, data/ beside this
    package in a build"""
    for folder in (os.path.join(HERE, 'data'), os.path.join(os.path.dirname(os.path.dirname(HERE)), 'data')):
        if os.path.isfile(os.path.join(folder, 'migration-small-legacy.yaml')):
            return folder
    return os.path.join(HERE, 'data')


def example_schema_read(db: str) -> dict:
    """the tables of Legacy or Cloud of the small example, in the neutral form"""
    with open(os.path.join(_data_dir(), f'migration-small-{db}.yaml'), 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


# ---------- rows

USER_LIST = [('CORP', 'taro.yamada', '山田 太郎'), ('CORP', 'hanako.sato', '佐藤 花子'), ('CORP', 'ichiro.suzuki', '鈴木 一郎'),
             ('CORP', 'yuki.tanaka', '田中 由紀'), ('CORP', 'ken.ito', '伊藤 健'), ('CORP', 'mai.kato', '加藤 舞')]
TOWN_LIST = ['中央', '本町', '栄', '緑ヶ丘', '桜台', '新町', '東山', '西原', '南が丘', '北野']


def _guid(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def seed_rows(row_count: int = 300, seed: int = 7, master_count: int = 20, member_fail: Sequence[int] = (17, 211),
              property_empty: Sequence[int] = (42,)) -> Dict[str, Dict[str, List[dict]]]:
    """{ db: { table: rows } }; row_count members and properties, twice as many rooms, master_count
    masters; the members whose town is too long, the properties without a name, by their index"""
    rng = random.Random(seed)
    legacy: Dict[str, List[dict]] = {}
    cloud: Dict[str, List[dict]] = {}
    user_pw = [{'systemuserid': _guid(rng), 'domainname': f'{d}\\{u}', 'fullname': n, 'internalemailaddress': f'{u}@corp.local'} for d, u, n in USER_LIST]
    legacy['systemuser'] = user_pw
    # Cloud has the users of its own: other ids, UPNs; the last user of Legacy is not there
    cloud['systemuser'] = [{'systemuserid': _guid(rng), 'domainname': f'{u}@example.com', 'fullname': n, 'internalemailaddress': f'{u}@example.com'}
                           for _, u, n in USER_LIST[:-1]] + [{'systemuserid': _guid(rng), 'domainname': 'admin@example.com', 'fullname': '管理者', 'internalemailaddress': 'admin@example.com'}]
    area = [{'new_areaid': _guid(rng), 'new_name': f'{name}エリア'} for name in TOWN_LIST]
    legacy['new_area'] = area
    # two areas are in Cloud already with the same ids: one the same, one renamed since (a conflict)
    cloud['new_area'] = [dict(area[0]), {**area[1], 'new_name': f'{area[1]["new_name"]}（改称）'}]
    legacy['new_systemuser_new_area'] = []
    pair_seen = set()
    for user in user_pw:
        for one in rng.sample(area, 3):
            if (user['systemuserid'], one['new_areaid']) in pair_seen:
                continue
            pair_seen.add((user['systemuserid'], one['new_areaid']))
            legacy['new_systemuser_new_area'].append({'new_systemuser_new_areaid': _guid(rng), 'systemuserid': user['systemuserid'], 'new_areaid': one['new_areaid']})
    master = [{'new_propertymasterid': _guid(rng), 'new_code': f'B-{i + 1:03d}', 'new_name': f'物件マスタ {i + 1}'} for i in range(master_count)]
    legacy['new_propertymaster'] = master
    # half of the masters exist in Cloud already, with ids of their own: found by their code
    cloud['new_propertymaster'] = [{'new_propertymasterid': _guid(rng), 'new_code': one['new_code'], 'new_name': one['new_name']} for one in master[::2]]

    def stamp(index: int) -> str:
        return f'20{19 + index % 5}-0{1 + index % 9}-1{index % 9}T0{index % 10}:1{index % 6}:00+09:00'
    member = []
    for i in range(row_count):
        town = f'{rng.choice(TOWN_LIST)}{i % 9 + 1}丁目'
        if i in member_fail:
            town = '長い町名の例' * 12  # longer than the 50 characters of Cloud: the record fails
        member.append({'new_memberbasicid': _guid(rng), 'createdby': rng.choice(user_pw)['systemuserid'], 'createdon': stamp(i),
                       'modifiedby': rng.choice(user_pw)['systemuserid'], 'modifiedon': stamp(i + 3),
                       'new_desiredmasterid': rng.choice(master)['new_propertymasterid'] if i % 3 else None,
                       'new_bonusplan': float(rng.randrange(0, 200)) if i % 4 else None, 'new_street': f'{i % 9 + 1}-{i % 20 + 1}-{i % 7 + 1}',
                       'new_town': town, 'new_phone': f'090-{1000 + i:04d}-{5678 + i % 4000:04d}', 'new_phonearea': f'0{3 + i % 6}',
                       'new_contactmethod': rng.choice([1, 2, 3]), 'importsequencenumber': i, 'new_webjoin': rng.choice(['0', '1'])})
    legacy['new_memberbasic'] = member
    prop = []
    for i in range(row_count):
        prop.append({'new_propertyid': _guid(rng), 'new_name': '' if i in property_empty else f'物件 {i + 1:04d}',  # empty: Cloud requires it
                     'createdby': rng.choice(user_pw)['systemuserid'], 'createdon': stamp(i), 'modifiedby': rng.choice(user_pw)['systemuserid'],
                     'modifiedon': stamp(i + 5), 'new_propertymasterid': rng.choice(master)['new_propertymasterid'],
                     'new_thirdareaid': rng.choice(area)['new_areaid'], 'new_areamailcomment1': f'お知らせ {i % 12}' if i % 5 else None,
                     'new_areamailstatus': rng.choice([100000000, 100000001, 100000002]), 'new_address': f'{rng.choice(TOWN_LIST)} {i % 30 + 1}-{i % 12 + 1}',
                     'new_listingstatus': rng.choice([1, 2, 3]), 'importsequencenumber': i})
    legacy['new_property'] = prop
    legacy['new_unit'] = [{'new_unitid': _guid(rng), 'new_number': f'{100 + i % 12 + (i // 12 % 3) * 100}', 'new_propertyid': prop[i // 2]['new_propertyid'],
                           'new_layout': rng.choice([1, 2, 3])} for i in range(row_count * 2)]
    return {'legacy': legacy, 'cloud': cloud}


def local_database_create(folder: str, schema: dict, row_by_table: Dict[str, List[dict]]) -> LocalDataverse:
    store = LocalDataverse.create(folder, schema)
    for table, row_list in row_by_table.items():
        store.bulk_insert(table, row_list)
    return store


# ---------- what a person decided in the migration plan, beyond what the names told

def _entry(source=None, target=None, process='copy', **more) -> dict:
    out = {'process': process, **more}
    if source:
        out['source'] = source
    if target:
        out['target'] = target
    return out


def _target(logical: str) -> dict:
    """a target table of a map: the table of the plan of that name in the target, else copied from the target as read"""
    return {'param': 'target', 'table': logical}


def example_plan_decide(project: Project, pid: str) -> None:
    """what a person decides of the example's migration plan (its table maps are keyed by the source tables)"""
    from dmt.mig.mig_plan import plan_choice_propose, plan_choice_set, plan_map_get, plan_map_set
    choice = {}
    for source, target in (('new_areamailstatus', 'new_areamailstatus'), ('new_listingstatus', 'new_status'), ('new_layout', 'new_layout')):
        proposed = plan_choice_propose(project, pid, source, target)
        choice[source] = plan_choice_set(project, pid, proposed, source.replace('_', '-'))['choiceMap']['key']
    system = [_entry(name, process='skip', reason='written by the platform') for name in ('createdby', 'modifiedby', 'modifiedon')]
    plan_map_set(project, pid, 'systemuser', {
        'target': _target('systemuser'), 'match': 'key', 'write': 'none', 'note': 'the users exist in Cloud: found by their sign-in name',
        'matchColumnList': [{'source': 'domainname', 'target': 'domainname', 'stepList': [{'op': 'upn', 'name': 'UPN', 'domainMap': {'CORP': 'example.com'}}]}],
        'columnList': [_entry(name, process='skip', reason='the users are not migrated, only found') for name in
                       ('systemuserid', 'domainname', 'fullname', 'internalemailaddress', 'createdon', 'modifiedon', 'overriddencreatedon', 'createdby', 'modifiedby')]})
    plan_map_set(project, pid, 'new_propertymaster', {
        'target': _target('new_propertymaster'), 'match': 'key', 'write': 'create', 'note': 'half of the masters are in Cloud with ids of their own: found by code, the rest created',
        'matchColumnList': [{'source': 'new_code', 'target': 'new_code'}],
        'columnList': [_entry('new_propertymasterid', 'new_propertymasterid'), _entry('new_code', 'new_code'), _entry('new_name', 'new_name'),
                       _entry('createdon', 'createdon'), _entry('overriddencreatedon', process='skip', reason='createdon is written into it'), *system]})
    plan_map_set(project, pid, 'new_memberbasic', {
        'target': _target('new_member'), 'match': 'guid',
        'columnList': [_entry('new_memberbasicid', 'new_memberid'), _entry('createdon', 'createdon'), *system,
                       _entry('new_desiredmasterid', 'new_desiredmasterid'), _entry('new_bonusplan', 'new_bonusplan'),
                       _entry('new_street', 'new_street', stepList=[{'op': 'check-length', 'max': 50, 'name': '桁数の確認'}]),
                       _entry('new_town', 'new_town', stepList=[{'op': 'check-length', 'max': 50, 'name': '桁数の確認'}]),
                       _entry('new_phone', 'new_phone', stepList=[{'op': 'digits', 'name': 'ハイフンを除く'}, {'op': 'check-length', 'max': 15}]),
                       _entry('new_phonearea', 'new_phone1'),
                       _entry('new_contactmethod', 'new_preferredcontact', 'choice',
                              choiceMapInline={'optionList': [{'source': 1, 'target': 10}, {'source': 2, 'target': 20}, {'source': 3, 'target': 30}], 'onMissing': 'fail'}),
                       _entry('importsequencenumber', process='skip', reason='a number of an import of the source'),
                       _entry('new_webjoin', process='skip', reason='移管対象外: the target keeps no web sign-up flag'),
                       _entry('overriddencreatedon', process='skip', reason='createdon is written into it')]})
    plan_map_set(project, pid, 'new_property', {
        'target': _target('new_estate'), 'match': 'guid',
        'columnList': [_entry('new_propertyid', 'new_estateid'), _entry('new_name', 'new_name'), _entry('createdon', 'createdon'), *system,
                       _entry('new_propertymasterid', 'new_propertymasterid'), _entry('new_thirdareaid', 'new_thirdareaid'),
                       _entry('new_areamailcomment1', 'new_areamailcomment1'),
                       _entry('new_areamailstatus', 'new_areamailstatus', 'choice', choiceMap=choice['new_areamailstatus']),
                       _entry('new_address', 'new_location', stepList=[{'op': 'check-length', 'max': 100}]),
                       _entry('new_listingstatus', 'new_status', 'choice', choiceMap=choice['new_listingstatus']),
                       _entry('importsequencenumber', process='skip', reason='a number of an import of the source'),
                       _entry('overriddencreatedon', process='skip', reason='createdon is written into it'),
                       _entry(target='new_source', process='const', value='Legacy')]})
    plan_map_set(project, pid, 'new_unit', {
        'target': _target('new_room'), 'match': 'guid',
        'columnList': [_entry('new_unitid', 'new_roomid'), _entry('new_number', 'new_number'), _entry('new_propertyid', 'new_estateid'),
                       _entry('new_layout', 'new_layout', 'choice', choiceMap=choice['new_layout']), _entry('createdon', 'createdon'), *system,
                       _entry('overriddencreatedon', process='skip', reason='createdon is written into it')]})
    plan_map_set(project, pid, 'new_systemuser_new_area', {
        'target': _target('new_systemuser_new_area'), 'match': 'pair', 'write': 'associate', 'note': 'the areas each user is in charge of: associations of the N:N relationship',
        'columnList': [_entry('new_systemuser_new_areaid', 'new_systemuser_new_areaid'), _entry('systemuserid', 'systemuserid'), _entry('new_areaid', 'new_areaid')]})
    # the areas keep the proposal (every column of the same name), but the audit columns
    one = plan_map_get(project, pid, 'new_area')['map']
    plan_map_set(project, pid, 'new_area', {**one, 'columnList': [entry if entry.get('source') != 'overriddencreatedon' else
                                                                     _entry('overriddencreatedon', process='skip', reason='createdon is written into it')
                                                                     for entry in one.get('columnList') or []]})


# ---------- the example check: whether what the migration plan migrates is in Cloud, and the same

def example_check_create(project: Project, mig_plan_id: str, is_run: bool = True, name_of=None, batch_size: int = 100) -> dict:
    """The migration check plan of the example (doc/chk_impl.md), showing each way a rule may be said:

        most tables      their rules taken from the table maps of the migration plan (from: table-map)
        the users        written in the action: found by their sign-in name (a key, through the operator
                         upn), only the on-premises accounts with a name (a filter of and / not), the
                         mail held against the target through a pipeline
        the members      the rules of its table map written into the action, the contact method through
                         an option set map of the plan's own
        the properties   counted as well (row-count)

    saved as its second version (the first: as made from the migration plan), and one execution of it, run:
    before the migration, most rows are missing in Cloud; an area is the
    same, another renamed since (different), the masters and the users found by their keys. name_of:
    how an instance names what it makes (ExampleBuild.name)"""
    name_of = name_of or (lambda base: f'Example {base[0].lower()}{base[1:]}' if base != 'Check' else 'Example check')
    from dmt.check.check_exec import CheckExec, exec_create
    from dmt.check.check_plan import plan_action_add, plan_action_inline, plan_action_set, plan_choice_propose, plan_choice_set, plan_create, plan_save, plan_update
    plan = plan_create(project, name_of('Check'), 'Whether the rows of Legacy are in Cloud, and the same: the tables the example migration plan migrates, by its own rules', mig_plan=mig_plan_id)
    pid = plan['id']
    # small batches, so the tables of the example are checked in several
    plan_update(project, pid, {'option': {'batchSize': batch_size}})
    action_by = {one['tableBySide']['source']['logical']: one['id'] for one in plan['actionList']}
    plan_action_set(project, pid, action_by['systemuser'], {
        'kind': 'row-compare', 'source': {'param': 'source', 'table': 'systemuser'}, 'target': {'param': 'target', 'table': 'systemuser'},
        'filter': {'op': 'and', 'itemList': [{'column': 'domainname', 'op': 'starts-with', 'value': 'CORP\\'}, {'op': 'not', 'itemList': [{'column': 'fullname', 'op': 'is-empty'}]}]},
        'identify': {'from': 'inline', 'by': 'key', 'columnList': [{'source': 'domainname', 'target': 'domainname', 'stepList': [{'op': 'upn', 'name': 'UPN', 'domainMap': {'CORP': 'example.com'}}]}]},
        'column': {'from': 'inline', 'columnList': [
            {'source': 'fullname', 'target': 'fullname', 'compare': 'pipeline', 'stepList': [{'op': 'nfkc'}, {'op': 'collapse-space'}], 'targetStepList': [{'op': 'nfkc'}, {'op': 'collapse-space'}],
             'note': 'the same name, whatever the width of its characters and its spaces'},
            {'source': 'internalemailaddress', 'target': 'internalemailaddress', 'compare': 'pipeline', 'stepList': [{'op': 'replace', 'pattern': '@corp.local', 'with': '@example.com', 'name': 'ドメインの置換'}]},
            {'source': 'createdon', 'compare': 'ignore', 'reason': 'the users of Cloud were made there'}]},
        'note': 'the users exist in Cloud with ids of their own: found by their sign-in name'})
    proposed = plan_choice_propose(project, pid, {'param': 'source', 'choice': 'new_contactmethod'}, {'param': 'target', 'choice': 'new_preferredcontact'})
    plan_choice_set(project, pid, {**proposed, 'name': '連絡方法', 'optionList': [{'source': 1, 'target': 10}, {'source': 2, 'target': 20}, {'source': 3, 'target': 30}]}, 'contact-method')
    member = plan_action_inline(project, pid, action_by['new_memberbasic'])['action']
    for rule in member['column']['columnList']:
        if rule.get('source') == 'new_contactmethod':
            rule['choice'] = {'by': 'map', 'map': {'from': 'plan', 'key': 'contact-method'}}
    plan_action_set(project, pid, action_by['new_memberbasic'], member)
    plan_action_add(project, pid, {'action': {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_property'}, 'target': {'param': 'target', 'table': 'new_estate'}}})
    # version 1 is the plan as made from the migration plan; what was changed since is version 2, run (and so kept as it was)
    plan_save(project, pid, is_new_version=True, note='the users found by their sign-in name, the members through the mapping of the contact method, the properties counted')
    # its two versions named for people, as a tag names a commit (doc/dmt_core_plan.md#a-document-in-versions)
    from dmt.check.check_plan import CheckPlan
    CheckPlan(project, pid).version_alias_set('v1', 'as derived')
    CheckPlan(project, pid).version_alias_set('v2', 'reviewed')
    execution = exec_create(project, pid, name_of('Check execution'))
    if is_run:
        CheckExec(project, execution['id']).run()
    return {'plan': pid, 'exec': execution['id']}


# what the example check plan says of itself after its first run (version 3, two lines), then with an empty line
# between them (version 4)
CHECK_DESCRIPTION_AFTER = ('Whether the rows of Legacy are in Cloud, and the same: the tables the example migration plan migrates, by its own rules.\n'
                           'The properties without a name are left to the migration; the rooms are counted.')


def check_action_by(plan: dict) -> dict:
    """the actions of a check plan as plan_get answers them, by the logical name of the table of their source
    (a row count by it and '#count')"""
    return {one['tableBySide']['source']['logical'] + ('#count' if one['kind'] == 'row-count' else ''): one['id'] for one in plan['actionList']}


def check_note_spaced(project: Project, pid: str, aid: str) -> None:
    """the note of an action one space wider after its first colon: a change of spacing alone"""
    from dmt.check.check_plan import plan_action_get, plan_action_set
    action = plan_action_get(project, pid, aid)['action']
    action['note'] = action['note'].replace(': ', ':  ', 1)
    plan_action_set(project, pid, aid, action)


def example_check_revise(project: Project, pid: str) -> None:
    """What a person changed in the example check plan after its first run, as the apis a person uses change it,
    saved as two more versions, so a comparison of any two of its versions shows each way two versions differ
    (doc/dmt_core_plan.md#two-versions-compared):

        version 3   alias "after the first run": the second phone of the members no longer compared and their
                    phone compared without its hyphens on both sides (rules changed), the properties without a
                    name left out (a filter added), the count of the properties taken out and one of the rooms
                    added, the members run first (moved), the description changed
        version 4   the latest, read now: a change of spacing alone (the note of the users one space wider, an
                    empty line in the description)

    Version 2, which the execution of the example was made from, stays as it was"""
    from dmt.check.check_plan import CheckPlan, plan_action_add, plan_action_get, plan_action_remove, plan_action_set, plan_get, plan_save, plan_update
    action_by = check_action_by(plan_get(project, pid))
    member = plan_action_get(project, pid, action_by['new_memberbasic'])['action']
    for rule in member['column']['columnList']:
        if rule.get('source') == 'new_phonearea':
            rule.clear()
            rule.update({'source': 'new_phonearea', 'compare': 'ignore', 'reason': 'the second phone is changed by the members themselves in Cloud'})
        elif rule.get('source') == 'new_phone':
            rule['targetStepList'] = [{'op': 'digits', 'name': 'ハイフンを除く'}]
    plan_action_set(project, pid, action_by['new_memberbasic'], member)
    estate = plan_action_get(project, pid, action_by['new_property'])['action']
    estate['filter'] = {'op': 'and', 'itemList': [{'column': 'new_name', 'op': 'is-not-empty'}]}
    estate['note'] = 'a property without a name is refused by Cloud: the migration says so'
    plan_action_set(project, pid, action_by['new_property'], estate)
    plan_action_remove(project, pid, action_by['new_property#count'])
    plan_action_add(project, pid, {'action': {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_unit'}, 'target': {'param': 'target', 'table': 'new_room'}}})
    plan_update(project, pid, {'description': CHECK_DESCRIPTION_AFTER, 'actionIdList': [action_by['new_memberbasic']]})
    plan_save(project, pid, is_new_version=True, note='after the first run: the second phone of the members no longer compared, their phone without hyphens on both sides, '
                                                      'the properties without a name left out, the rooms counted instead of the properties, the members first')
    CheckPlan(project, pid).version_alias_set('v3', 'after the first run')
    check_note_spaced(project, pid, action_by['systemuser'])
    plan_update(project, pid, {'description': CHECK_DESCRIPTION_AFTER.replace('\n', '\n\n', 1)})
    plan_save(project, pid, is_new_version=True, note='spacing alone')


# ---------- diagrams

DIAGRAM_RECORD = {
    'defaults': {'connection': {'renderer': {'type': 'smoothstep'}, 'markerEnd': 'arrowClosed'}},
    'nodes': [
        {'id': 'read', 'renderer': {'type': 'card-note'}, 'position': {'x': 0, 'y': 120}, 'size': {'width': 200, 'height': 'auto'},
         'data': {'title': 'Read a page', 'text': 'records of one range of ids, from the source', 'tone': 'blue'},
         'handles': [{'id': 'out', 'direction': 'out', 'anchor': {'side': 'right'}}]},
        {'id': 'convert', 'renderer': {'type': 'card-note'}, 'position': {'x': 280, 'y': 120}, 'size': {'width': 200, 'height': 'auto'},
         'data': {'title': 'Convert', 'text': 'each column by its table map: steps, option set maps, lookups', 'tone': 'violet'},
         'handles': [{'id': 'in', 'direction': 'in', 'anchor': {'side': 'left'}}, {'id': 'out', 'direction': 'out', 'anchor': {'side': 'right'}}]},
        {'id': 'ask', 'renderer': {'type': 'card-note'}, 'position': {'x': 560, 'y': 120}, 'size': {'width': 220, 'height': 'auto'},
         'data': {'title': 'The same id in the target?', 'text': 'asked for the whole page at once', 'tone': 'amber'},
         'handles': [{'id': 'in', 'direction': 'in', 'anchor': {'side': 'left'}}, {'id': 'out', 'direction': 'out', 'anchor': {'side': 'right'}}]},
        {'id': 'created', 'renderer': {'type': 'card-note'}, 'position': {'x': 880, 'y': 0}, 'size': {'width': 200, 'height': 'auto'},
         'data': {'title': 'created', 'text': 'none there: created with the id of the source', 'tone': 'green'},
         'handles': [{'id': 'in', 'direction': 'in', 'anchor': {'side': 'left'}}]},
        {'id': 'same', 'renderer': {'type': 'card-note'}, 'position': {'x': 880, 'y': 130}, 'size': {'width': 200, 'height': 'auto'},
         'data': {'title': 'same', 'text': 'there, every column equal: nothing done', 'tone': 'slate'},
         'handles': [{'id': 'in', 'direction': 'in', 'anchor': {'side': 'left'}}]},
        {'id': 'conflict', 'renderer': {'type': 'card-note'}, 'position': {'x': 880, 'y': 260}, 'size': {'width': 200, 'height': 'auto'},
         'data': {'title': 'conflict', 'text': 'there, a column differs: logged, never overwritten', 'tone': 'red'},
         'handles': [{'id': 'in', 'direction': 'in', 'anchor': {'side': 'left'}}]},
    ],
    'connections': [
        {'id': 'read-convert', 'source': {'nodeId': 'read', 'handleId': 'out'}, 'target': {'nodeId': 'convert', 'handleId': 'in'}},
        {'id': 'convert-ask', 'source': {'nodeId': 'convert', 'handleId': 'out'}, 'target': {'nodeId': 'ask', 'handleId': 'in'}},
        {'id': 'ask-created', 'source': {'nodeId': 'ask', 'handleId': 'out'}, 'target': {'nodeId': 'created', 'handleId': 'in'}},
        {'id': 'ask-same', 'source': {'nodeId': 'ask', 'handleId': 'out'}, 'target': {'nodeId': 'same', 'handleId': 'in'}},
        {'id': 'ask-conflict', 'source': {'nodeId': 'ask', 'handleId': 'out'}, 'target': {'nodeId': 'conflict', 'handleId': 'in'}},
    ],
}

EXPLAIN_DOC = """---
title: How the example migrates
---

The diagrams of this document are imported by the workspace as diagrams (doc/dmt_core_diagram.md):
the workspace names this doc page as a source, and each block below as one diagram of it.

<!--renderComp=CardDiagramSwitch,height=420,title=Tables and what they become-->
```yaml
version: 1
sceneList:
  - path: /tables
    label: Tables and what they become
    diagram:
      defaults:
        connection: { renderer: { type: smoothstep }, markerEnd: arrowClosed }
      nodes:
        - { id: member, renderer: { type: card-note }, position: { x: 0, y: 0 }, size: { width: 200, height: auto }, data: { title: 会員基本情報, text: new_memberbasic, tone: blue }, handles: [{ id: out, direction: out, anchor: { side: right } }] }
        - { id: property, renderer: { type: card-note }, position: { x: 0, y: 130 }, size: { width: 200, height: auto }, data: { title: 物件基本, text: new_property, tone: blue }, handles: [{ id: out, direction: out, anchor: { side: right } }] }
        - { id: member2, renderer: { type: card-note }, position: { x: 320, y: 0 }, size: { width: 200, height: auto }, data: { title: 会員情報, text: new_member, tone: green }, handles: [{ id: in, direction: in, anchor: { side: left } }] }
        - { id: estate, renderer: { type: card-note }, position: { x: 320, y: 130 }, size: { width: 200, height: auto }, data: { title: 物件基本, text: new_estate, tone: green }, handles: [{ id: in, direction: in, anchor: { side: left } }] }
      connections:
        - { id: m, source: { nodeId: member, handleId: out }, target: { nodeId: member2, handleId: in } }
        - { id: p, source: { nodeId: property, handleId: out }, target: { nodeId: estate, handleId: in } }
```

<!--renderComp=CardDiagram,height=320,title=Users found by key-->
```yaml
defaults:
  connection: { renderer: { type: smoothstep }, markerEnd: arrowClosed }
nodes:
  - { id: legacy, renderer: { type: card-note }, position: { x: 0, y: 0 }, size: { width: 220, height: auto }, data: { title: 'CORP\\taro.yamada', text: the sign-in name in Legacy, tone: blue }, handles: [{ id: out, direction: out, anchor: { side: right } }] }
  - { id: upn, renderer: { type: card-note }, position: { x: 300, y: 0 }, size: { width: 200, height: auto }, data: { title: upn, text: 'DOMAIN\\user → user@domain', tone: violet }, handles: [{ id: in, direction: in, anchor: { side: left } }, { id: out, direction: out, anchor: { side: right } }] }
  - { id: cloud, renderer: { type: card-note }, position: { x: 580, y: 0 }, size: { width: 220, height: auto }, data: { title: taro.yamada@example.com, text: found in Cloud, its id taken, tone: green }, handles: [{ id: in, direction: in, anchor: { side: left } }] }
connections:
  - { id: a, source: { nodeId: legacy, handleId: out }, target: { nodeId: upn, handleId: in } }
  - { id: b, source: { nodeId: upn, handleId: out }, target: { nodeId: cloud, handleId: in } }
```
"""


def build(b) -> None:
    """an instance of the small example (b: example-data/python/dmt_example/build.py ExampleBuild): every resource in its
    data folder, its files in example/{instance}/"""
    from dmt.mig.diagram import diagram_create, diagram_import, source_create, source_scan
    from dmt.mig.mig_exec import exec_create
    from dmt.mig.mig_plan import plan_create, plan_get, plan_save, plan_update
    project = b.project
    row = seed_rows(SMALL_SIZE['rowCount'], master_count=SMALL_SIZE['masterCount'], member_fail=SMALL_SIZE['memberFail'], property_empty=SMALL_SIZE['propertyEmpty'])
    for side, db in EXAMPLE_DB.items():
        b.local_database(side, example_schema_read(db), row[db])
    b.step('databases', f'{b.rel("local-db", "source")} ({sum(len(v) for v in row["legacy"].values())} rows), '
                        f'{b.rel("local-db", "target")} ({sum(len(v) for v in row["cloud"].values())} rows)')
    label = {'source': 'Legacy', 'target': 'Cloud'}
    via = 'mock Web API' if b.is_webapi else 'local'
    database = {}
    for side in EXAMPLE_DB:
        connection = b.connection(side, b.name(f'{label[side]} ({via})'), **({'option': {'bypassPlugin': True}} if b.is_webapi and side == 'target' else {}))
        database[side] = b.database(b.name(label[side]), f'A local database of example rows: what the example migrates {"from" if side == "source" else "to"}', [connection])
    b.step('connections', f'to each database one of its API system ({"webapi" if b.is_webapi else "local"})' + (': serve them with dmt local serve' if b.is_webapi else ''))
    pool = PoolStore(project).create({'name': b.name('accounts'), 'database': database['target'],
                                      'description': 'Four connections to the example target, as four accounts would be: bound to an execution, they work side by side',
                                      'connectionList': [b.connection('target', b.name(f'account {index}')) for index in range(1, 5)]})
    b.step('pool', f'{pool["id"]}: {len(pool["connectionList"])} connections to the target')
    b.out.update({'database': database, 'pool': pool['id']})
    if b.is_webapi:
        b.step('next', f'serve the two databases (dmt local serve {b.rel("local-db", "source")[2:]} --port {b.port["source"]}, and the target on {b.port["target"]}), '
                       'scan them, then make a migration plan of them')
        return
    for side in EXAMPLE_DB:
        known = DatabaseObject(project, database[side])
        scanned = known.scan_run('scan-all')
        known.scan_run('scan-choice-list', param={'scope': 'all', 'columns': True})
        b.step('scan', f'{label[side]}: {scanned["count"]} tables read (Scan: every table), option sets with their columns')
    canvas = DatabaseObject(project, database['source']).canvas_create(b.name('canvas'), 'The member and property tables of the example source, and what they look up.',
                                                                         ['new_memberbasic', 'new_property'])
    b.step('canvas', f'{canvas["id"]}: new_memberbasic, new_property')
    source_table = [one['logical'] for one in example_schema_read('legacy')['tableList']]
    made = plan_create(project, database['source'], database['target'], b.name('migration'), 'Legacy into Cloud: members, properties, rooms, areas, the users found by name',
                       table_list=source_table)
    pid = made['id']
    example_plan_decide(project, pid)
    plan_update(project, pid, {'option': {'rangeCount': 4, 'pageSize': 5, 'maxConcurrency': 6},
                               'manualList': [{'id': 'plugins-off', 'label': 'Switch off the plugins of the target', 'place': 'before',
                                               'text': 'Or bind accounts whose connections bypass them (bypassPlugin). Say it is done to go on.'}]})
    # version 1 is the plan as made (its maps proposed from the names); what a person decided is version 2
    plan_save(project, pid, is_new_version=True, note='the users found by their sign-in name, the masters by code, option sets mapped, a step done by hand')
    plan = plan_get(project, pid)
    compiled = plan['compiled']
    b.step('plan', f'{pid}: {len(source_table)} tables of Legacy mapped into Cloud; {len(compiled["actionList"])} actions in {len(compiled["groupList"])} groups, runnable: {plan["isRunnable"]}')
    if plan.get('isRunnable'):
        execution = exec_create(project, pid, b.name('execution'), binding={'target': {'pool': pool['id']}})
        b.out['exec'] = execution['id']
        b.step('execution', f'{execution["id"]}: version 2 of the plan frozen; the target worked through the pool')
    held = diagram_create(project, b.name('How a record is migrated'), 'card-diagram', DIAGRAM_RECORD, [f'/mig-plan/{pid}'],
                          'Every record: read, converted, asked for in the target, then created, passed over or logged as a conflict')
    text_write_atomic(b.dir('doc', 'explain.md'), EXPLAIN_DOC)
    source = source_create(project, b.rel('doc'), b.name('documents'))
    offered = source_scan(project, source['id'])['candidateList']
    imported = diagram_import(project, source['id'], [one['locator'] for one in offered if one['locator'].get('document') == 'explain.md'], [f'/mig-plan/{pid}'])
    b.step('diagrams', f'{held["id"]} (held), {len(imported)} imported from {b.rel("doc", "explain.md")}')
    b.out.update({'plan': pid})
    check = example_check_create(project, pid, name_of=b.name, batch_size=10)
    example_check_revise(project, check['plan'])
    b.out.update({'checkPlan': check['plan'], 'checkExec': check['exec']})
    b.step('check', f'{check["plan"]}: the tables of the migration plan looked for in Cloud, in 4 versions; its execution {check["exec"]} run from version 2 '
                    f'(before the migration, most rows are missing)')
    b.step('next', f'dmt --project {project.root} mig-exec run {b.out.get("exec")}')
