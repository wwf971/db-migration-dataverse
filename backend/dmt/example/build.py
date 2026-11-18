"""The example data (doc/dmt_impl_example.md): every resource of the tool made of example data, so
everything can be seen working with no Dataverse at hand: the databases read, a migration schema made
from them, a plan, an execution of it, diagrams, a check plan with an execution of it.

**It is a data folder of the workspace, managed by the tool** (doc/dmt_core.md#where-it-is-kept): its
resources are the partition example of the workspace object, and everything else it is made of lies in
one folder of the workspace, example/ (its local databases, its documents, example.yaml saying when it
was made and how). Added, reset and removed as a whole; never mixed with what a person made.

    database-legacy.yaml, database-cloud.yaml   the tables of the two databases (the neutral form)
    seed_rows          rows of Legacy (the source) and what Cloud (the target) has already, with records
                       meant to fail (a town too long, an empty name the target requires), a user Cloud
                       lacks, and records found in the target already, the same or not (a conflict)
    example_add        the example added to a workspace: local databases, connections (local, or the
                       mock Web API), a pool of accounts, the scans, the schema with what a person
                       decided, a plan, an execution bound to the pool, two diagrams (one held, one
                       imported from the documents of the example), a check plan with an execution of
                       it, run (example_check_create). Names of no real system
    example_remove     every resource of the partition example, its run data, the folder example/
    example_reset      removed and added again, as it was made (rows, API system)
    example_state      whether the workspace holds it, what it holds, when it was made
    example_create     a new workspace holding the example (the command line: dmt example create DIR)
"""
from __future__ import annotations

import os
import random
import shutil
import uuid
from typing import Dict, List, Optional

import yaml

from dmt.core.project import Project, project_init
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.local.store import LocalDataverse
from dmt.schema.database_object import DatabaseObject
from dmt.util.fileio import text_read, text_write_atomic, yaml_read, yaml_write_atomic
from dmt.util.ids import time_now

HERE = os.path.dirname(os.path.abspath(__file__))
# the files of the example in a workspace: its local databases, its documents, what it was made as
EXAMPLE_FOLDER = 'example'
EXAMPLE_FILE = 'example.yaml'
EXAMPLE_FORMAT = 'dmt.example/1'
# the kinds of the resources an example counts, as a person sees them (items under a key are parts)
RESOURCE_KIND_LIST = ['connection', 'pool', 'database', 'canvas', 'mig-schema', 'mig-plan', 'mig-exec', 'diagram', 'diagram-source', 'check-plan', 'check-exec']
# the source of the example is Legacy, its target Cloud: names of no real system
EXAMPLE_DB = {'source': 'legacy', 'target': 'cloud'}


def example_schema_read(db: str) -> dict:
    with open(os.path.join(HERE, f'database-{db}.yaml'), 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


# ---------- rows

USER_LIST = [('CORP', 'taro.yamada', '山田 太郎'), ('CORP', 'hanako.sato', '佐藤 花子'), ('CORP', 'ichiro.suzuki', '鈴木 一郎'),
             ('CORP', 'yuki.tanaka', '田中 由紀'), ('CORP', 'ken.ito', '伊藤 健'), ('CORP', 'mai.kato', '加藤 舞')]
TOWN_LIST = ['中央', '本町', '栄', '緑ヶ丘', '桜台', '新町', '東山', '西原', '南が丘', '北野']


def _guid(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def seed_rows(row_count: int = 300, seed: int = 7) -> Dict[str, Dict[str, List[dict]]]:
    """{ db: { table: rows } }; row_count members and properties, twice as many rooms"""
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
    master = [{'new_propertymasterid': _guid(rng), 'new_code': f'B-{i + 1:03d}', 'new_name': f'物件マスタ {i + 1}'} for i in range(20)]
    legacy['new_propertymaster'] = master
    # half of the masters exist in Cloud already, with ids of their own: found by their code
    cloud['new_propertymaster'] = [{'new_propertymasterid': _guid(rng), 'new_code': one['new_code'], 'new_name': one['new_name']} for one in master[::2]]

    def stamp(index: int) -> str:
        return f'20{19 + index % 5}-0{1 + index % 9}-1{index % 9}T0{index % 10}:1{index % 6}:00+09:00'
    member = []
    for i in range(row_count):
        town = f'{rng.choice(TOWN_LIST)}{i % 9 + 1}丁目'
        if i in (17, 211):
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
        prop.append({'new_propertyid': _guid(rng), 'new_name': '' if i == 42 else f'物件 {i + 1:04d}',  # empty: Cloud requires it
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


# ---------- what a person decided in the schema, beyond what the names told

def _entry(source=None, target=None, process='copy', **more) -> dict:
    out = {'process': process, **more}
    if source:
        out['source'] = source
    if target:
        out['target'] = target
    return out


def example_schema_decide(project: Project, sid: str) -> None:
    from dmt.mig.mig_schema import MigSchema, schema_choice_propose, schema_choice_set, schema_table_set
    schema = MigSchema(project, sid)
    choice = {}
    for source, target in (('new_areamailstatus', 'new_areamailstatus'), ('new_listingstatus', 'new_status'), ('new_layout', 'new_layout')):
        proposed = schema_choice_propose(project, sid, source, target)
        choice[source] = schema_choice_set(project, sid, proposed, source.replace('_', '-'))['choiceMap']['key']
    system = [_entry(name, process='skip', reason='written by the platform') for name in ('createdby', 'modifiedby', 'modifiedon')]
    schema_table_set(project, sid, 'systemuser', {
        'target': 'systemuser', 'match': 'key', 'write': 'none', 'note': 'the users exist in Cloud: found by their sign-in name',
        'matchColumnList': [{'source': 'domainname', 'target': 'domainname', 'stepList': [{'op': 'upn', 'name': 'UPN', 'domainMap': {'CORP': 'example.com'}}]}],
        'columnList': [_entry(name, process='skip', reason='the users are not migrated, only found') for name in
                       ('systemuserid', 'domainname', 'fullname', 'internalemailaddress', 'createdon', 'modifiedon', 'overriddencreatedon', 'createdby', 'modifiedby')]})
    schema_table_set(project, sid, 'new_propertymaster', {
        'target': 'new_propertymaster', 'match': 'key', 'write': 'create', 'note': 'half of the masters are in Cloud with ids of their own: found by code, the rest created',
        'matchColumnList': [{'source': 'new_code', 'target': 'new_code'}],
        'columnList': [_entry('new_propertymasterid', 'new_propertymasterid'), _entry('new_code', 'new_code'), _entry('new_name', 'new_name'),
                       _entry('createdon', 'createdon'), _entry('overriddencreatedon', process='skip', reason='createdon is written into it'), *system]})
    schema_table_set(project, sid, 'new_memberbasic', {
        'target': 'new_member', 'match': 'guid',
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
    schema_table_set(project, sid, 'new_property', {
        'target': 'new_estate', 'match': 'guid',
        'columnList': [_entry('new_propertyid', 'new_estateid'), _entry('new_name', 'new_name'), _entry('createdon', 'createdon'), *system,
                       _entry('new_propertymasterid', 'new_propertymasterid'), _entry('new_thirdareaid', 'new_thirdareaid'),
                       _entry('new_areamailcomment1', 'new_areamailcomment1'),
                       _entry('new_areamailstatus', 'new_areamailstatus', 'choice', choiceMap=choice['new_areamailstatus']),
                       _entry('new_address', 'new_location', stepList=[{'op': 'check-length', 'max': 100}]),
                       _entry('new_listingstatus', 'new_status', 'choice', choiceMap=choice['new_listingstatus']),
                       _entry('importsequencenumber', process='skip', reason='a number of an import of the source'),
                       _entry('overriddencreatedon', process='skip', reason='createdon is written into it'),
                       _entry(target='new_source', process='const', value='Legacy')]})
    schema_table_set(project, sid, 'new_unit', {
        'target': 'new_room', 'match': 'guid',
        'columnList': [_entry('new_unitid', 'new_roomid'), _entry('new_number', 'new_number'), _entry('new_propertyid', 'new_estateid'),
                       _entry('new_layout', 'new_layout', 'choice', choiceMap=choice['new_layout']), _entry('createdon', 'createdon'), *system,
                       _entry('overriddencreatedon', process='skip', reason='createdon is written into it')]})
    schema_table_set(project, sid, 'new_systemuser_new_area', {
        'target': 'new_systemuser_new_area', 'match': 'pair', 'write': 'associate', 'note': 'the areas each user is in charge of: associations of the N:N relationship',
        'columnList': [_entry('new_systemuser_new_areaid', 'new_systemuser_new_areaid'), _entry('systemuserid', 'systemuserid'), _entry('new_areaid', 'new_areaid')]})
    # the areas keep the proposal (every column of the same name), but the audit columns
    one = schema.table_map('new_area') or {}
    schema_table_set(project, sid, 'new_area', {**one, 'columnList': [entry if entry.get('source') != 'overriddencreatedon' else
                                                                     _entry('overriddencreatedon', process='skip', reason='createdon is written into it')
                                                                     for entry in one.get('columnList') or []]})


# ---------- the example check: whether what the schema migrates is in Cloud, and the same

def example_check_create(project: Project, schema_id: str, is_run: bool = True) -> dict:
    """The check plan of the example (doc/chk_impl.md), showing each way a rule may be said:

        most tables      their rules taken from the table maps of the schema (from: table-map)
        the users        written in the action: found by their sign-in name (a key, through the operator
                         upn), only the on-premises accounts with a name (a filter of and / not), the
                         mail held against the target through a pipeline
        the members      the rules of its table map written into the action, the contact method through
                         an option set map of the plan's own
        the properties   counted as well (row-count)

    and one execution of it, run: before the migration, most rows are missing in Cloud; an area is the
    same, another renamed since (different), the masters and the users found by their keys"""
    from dmt.check.check_exec import CheckExec, exec_create
    from dmt.check.check_plan import plan_action_add, plan_action_inline, plan_action_set, plan_choice_propose, plan_choice_set, plan_create, plan_update
    plan = plan_create(project, 'Example check', 'Whether the rows of Legacy are in Cloud, and the same: the tables the example schema migrates, by its own rules', schema=schema_id)
    pid = plan['id']
    # small batches, so the tables of the example are checked in several
    plan_update(project, pid, {'option': {'batchSize': 100}})
    action_by = {one['source']['table']: one['id'] for one in plan['actionList']}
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
    execution = exec_create(project, pid, 'Example check execution')
    if is_run:
        CheckExec(project, execution['id']).run()
    return {'plan': pid, 'exec': execution['id']}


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


def example_create(folder: str, row_count: int = 300, is_webapi: bool = False) -> dict:
    """a new workspace in a folder, holding the example (the command line: dmt example create DIR)"""
    project = project_init(folder, 'Example', 'A workspace holding the example data: two local databases of example rows, a migration schema, a plan, an execution, a check plan')
    step = [f'workspace     {project.root}']
    try:
        from dmt.docpage.bridge import doc_page_init
        doc_page_init(project, 'db-migration example')
        step.append(f'doc page      {project.doc_dir} (react-doc init page)')
    except Exception as error:  # no react-doc here: the doc page is a folder the objects lie in
        step.append(f'doc page      {project.doc_dir} (no react-doc: {getattr(error, "message", error)})')
    out = example_add(project, row_count=row_count, is_webapi=is_webapi)
    out['stepList'] = step + out['stepList']
    return out


def example_dir(project: Project, *part: str) -> str:
    return project.path(EXAMPLE_FOLDER, *part)


def example_add(project: Project, row_count: int = 300, is_webapi: bool = False) -> dict:
    """every resource of the example, in the partition example of the workspace object, its files in
    example/. Refused when the workspace holds it already (reset it)"""
    from dmt.core.error import conflict
    if example_state(project)['isPresent']:
        raise conflict('the workspace holds the example already: reset it, or remove it first')
    step = []
    dir_files = example_dir(project)
    os.makedirs(dir_files, exist_ok=True)
    yaml_write_atomic(os.path.join(dir_files, EXAMPLE_FILE), {'format': EXAMPLE_FORMAT, 'timeMade': time_now(), 'rowCount': row_count, 'isWebApi': bool(is_webapi), 'isComplete': False})
    row = seed_rows(row_count)
    for side, db in EXAMPLE_DB.items():
        local_database_create(example_dir(project, 'local-db', side), example_schema_read(db), row[db])
    step.append(f'databases     {EXAMPLE_FOLDER}/local-db/source ({sum(len(v) for v in row["legacy"].values())} rows), {EXAMPLE_FOLDER}/local-db/target ({sum(len(v) for v in row["cloud"].values())} rows)')
    connections = ConnectionStore(project)
    databases = DatabaseStore(project)
    method = 'webapi' if is_webapi else 'local'
    port = {'source': 45201, 'target': 45202}

    def connection_make(side: str, name: str) -> str:
        if is_webapi:
            return connections.create({'name': name, 'method': 'webapi', 'url': f'http://127.0.0.1:{port[side]}', 'auth': {'kind': 'none'}, 'isExample': True,
                                       'description': f'dmt local serve {EXAMPLE_FOLDER}/local-db/{side} --port {port[side]}', **({'option': {'bypassPlugin': True}} if side == 'target' else {})})['id']
        return connections.create({'name': name, 'method': 'local', 'url': f'./{EXAMPLE_FOLDER}/local-db/{side}', 'isExample': True})['id']
    label = {'source': 'Legacy', 'target': 'Cloud'}
    database = {}
    for side in EXAMPLE_DB:
        database[side] = databases.create({'name': f'Example {label[side]}', 'description': f'A local database of example rows: what the example migrates {"from" if side == "source" else "to"}',
                                           'isExample': True, 'api': method,
                                           'connectionList': [connection_make(side, f'Example {label[side]} ({"mock Web API" if is_webapi else "local"})')]})['id']
    step.append(f'connections   to each database one of its API system ({method})' + (': serve them with dmt local serve' if is_webapi else ''))
    pool = PoolStore(project).create({'name': 'Example accounts', 'database': database['target'], 'isExample': True,
                                      'description': 'Four connections to the example target, as four accounts would be: bound to an execution, they work side by side',
                                      'connectionList': [connection_make('target', f'Example account {index}') for index in range(1, 5)]})
    step.append(f'pool          {pool["id"]}: {len(pool["connectionList"])} connections to the target')
    out = {'project': project.describe(), 'database': database, 'pool': pool['id'], 'stepList': step}
    if is_webapi:
        step.append('next          serve the two databases (dmt local serve), scan them, then make a migration schema of them')
        _example_complete(project)
        return out
    for side in EXAMPLE_DB:
        known = DatabaseObject(project, database[side])
        scanned = known.scan_run('scan-all')
        known.scan_run('scan-choice-list', param={'scope': 'all', 'columns': True})
        step.append(f'scan          {label[side]}: {scanned["count"]} tables read (Scan: every table), option sets with their columns')
    known = DatabaseObject(project, database['source'])
    canvas = known.canvas_create('Example canvas', 'The member and property tables of the example source, and what they look up.', ['new_memberbasic', 'new_property'], is_example=True)
    step.append(f'canvas        {canvas["id"]}: new_memberbasic, new_property')
    from dmt.mig.mig_schema import schema_create
    from dmt.mig.mig_plan import plan_derive
    from dmt.mig.mig_exec import exec_create
    from dmt.mig.diagram import diagram_create, diagram_import, source_create, source_scan
    source_table = [one['logical'] for one in example_schema_read('legacy')['tableList']]
    schema = schema_create(project, database['source'], database['target'], 'Example migration', 'Legacy into Cloud: members, properties, rooms, areas, the users found by name',
                           table_list=source_table)
    example_schema_decide(project, schema['id'])
    step.append(f'schema        {schema["id"]}: {len(source_table)} tables of Legacy frozen with what Cloud has')
    plan = plan_derive(project, schema['id'], 'Example plan', option={
        'rangeCount': 4, 'pageSize': 50, 'maxConcurrency': 6,
        'manualList': [{'id': 'plugins-off', 'label': 'Switch off the plugins of the target', 'place': 'before',
                        'text': 'Or bind accounts whose connections bypass them (bypassPlugin). Say it is done to go on.'}]})
    step.append(f'plan          {plan["id"]}: {len(plan["actionList"])} actions in {len(plan["groupList"])} groups, executable: {plan["isExecutable"]}')
    if plan.get('isExecutable'):
        execution = exec_create(project, plan['id'], 'Example execution', binding={'target': {'pool': pool['id']}})
        out['exec'] = execution['id']
        step.append(f'execution     {execution["id"]}: the target worked through the pool')
    held = diagram_create(project, 'How a record is migrated', 'card-diagram', DIAGRAM_RECORD, [f'/mig-plan/{plan["id"]}'],
                          'Every record: read, converted, asked for in the target, then created, passed over or logged as a conflict', is_example=True)
    text_write_atomic(example_dir(project, 'doc', 'explain.md'), EXPLAIN_DOC)
    source = source_create(project, f'./{EXAMPLE_FOLDER}/doc', 'The documents of the example', is_example=True)
    offered = source_scan(project, source['id'])['candidateList']
    imported = diagram_import(project, source['id'], [one['locator'] for one in offered if one['locator'].get('document') == 'explain.md'], [f'/mig-schema/{schema["id"]}'])
    step.append(f'diagrams      {held["id"]} (held), {len(imported)} imported from {EXAMPLE_FOLDER}/doc/explain.md')
    out.update({'schema': schema['id'], 'plan': plan['id']})
    check = example_check_create(project, schema['id'])
    out.update({'checkPlan': check['plan'], 'checkExec': check['exec']})
    step.append(f'check         {check["plan"]}: the tables of the schema looked for in Cloud; its execution {check["exec"]} run (before the migration, most rows are missing)')
    step.append(f'next          dmt --project {project.root} mig-exec run {out.get("exec")}')
    _example_complete(project)
    return out


def _example_complete(project: Project) -> None:
    file = example_dir(project, EXAMPLE_FILE)
    yaml_write_atomic(file, {**(yaml_read(file, {}) or {}), 'isComplete': True, 'timeComplete': time_now()})


def _example_running_list(project: Project) -> List[str]:
    """the executions of the example a run goes on: what it writes would be lost"""
    from dmt.check.check_exec import exec_list as check_exec_list
    from dmt.mig.mig_exec import exec_list as mig_exec_list
    out = []
    for one in [*mig_exec_list(project), *check_exec_list(project)]:
        if one.get('isExample') and one.get('state') == 'ongoing':
            out.append(one.get('name') or one.get('id'))
    return out


def example_state(project: Project) -> dict:
    """whether the workspace holds the example, what it holds, when it was made, where it lies"""
    workspace = project.workspace
    count_by_kind: Dict[str, int] = {}
    for record in workspace.records():
        if record.get('partition') == 'example' and record.get('kind') in RESOURCE_KIND_LIST:
            count_by_kind[record['kind']] = count_by_kind.get(record['kind'], 0) + 1
    made = yaml_read(example_dir(project, EXAMPLE_FILE), {}) or {}
    is_present = bool(count_by_kind) or os.path.isdir(example_dir(project))
    obj = workspace.obj
    return {'isPresent': is_present, 'resourceCount': sum(count_by_kind.values()), 'countByKind': count_by_kind,
            'timeMade': made.get('timeMade'), 'rowCount': made.get('rowCount'), 'isWebApi': bool(made.get('isWebApi')),
            'isComplete': bool(made.get('isComplete')) if made else bool(count_by_kind),
            'fileDir': example_dir(project), 'itemDir': os.path.join(obj.item_dir, 'example') if obj else ''}


def example_remove(project: Project) -> dict:
    """every resource of the partition example (and what was made from them: it lies there too), the run
    data of its executions, the folder example/. Refused while an execution of the example runs"""
    from dmt.core.error import conflict
    running = _example_running_list(project)
    if running:
        raise conflict(f'an execution of the example runs ({", ".join(running)}): pause it first')
    workspace = project.workspace
    # an example made before it had a folder of its own left its local databases and its document in the
    # workspace itself: the folders its local connections read, and doc/explain.md as it wrote it
    legacy_list = _example_legacy_file_list(project)
    removed = workspace.partition_clear('example')
    # what the entry says of the databases that are gone
    by_id = dict(workspace.metadata.get('databaseById') or {})
    kept = {key: value for key, value in by_id.items() if workspace.has(key)}
    if kept != by_id:
        workspace.metadata_set({'databaseById': kept})
    for folder in (project.path('run', 'example'), example_dir(project)):
        if os.path.isdir(folder):
            shutil.rmtree(folder, ignore_errors=True)
    for path in legacy_list:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
            # local-db/ itself, once its databases are gone
            parent = os.path.dirname(path)
            if os.path.isdir(parent) and not os.listdir(parent) and os.path.realpath(parent) != os.path.realpath(project.root):
                os.rmdir(parent)
        elif os.path.isfile(path):
            os.remove(path)
    return {'removedCount': removed, 'state': example_state(project)}


def _example_legacy_file_list(project: Project) -> List[str]:
    """what an example of the layout before (no folder example/) left in the workspace: the folders of its
    local databases (only those no connection of your data reads), and doc/explain.md when it is the
    example's text"""
    root = os.path.realpath(project.root)
    files = os.path.realpath(example_dir(project))
    by_partition: Dict[str, set] = {'example': set(), 'real': set()}
    for record in project.workspace.records('connection'):
        data = project.workspace.data(record['key']) or {}
        url = str(data.get('url') or '')
        if data.get('method') != 'local' or not url or os.path.isabs(url):
            continue
        folder = os.path.realpath(os.path.join(project.root, url))
        by_partition.setdefault(record.get('partition') or 'real', set()).add(folder)
    out = [folder for folder in sorted(by_partition['example'] - by_partition.get('real', set()))
           if folder.startswith(root + os.sep) and not folder.startswith(files + os.sep) and os.path.isdir(folder)]
    explain = os.path.join(project.doc_dir, 'explain.md')
    if os.path.isfile(explain) and text_read(explain) == EXPLAIN_DOC:
        out.append(explain)
    return out


def example_reset(project: Project, row_count: Optional[int] = None, is_webapi: Optional[bool] = None) -> dict:
    """the example removed and added again: as it was made (its rows, its API system) unless said"""
    before = example_state(project)
    if before['isPresent']:
        example_remove(project)
    out = example_add(project, row_count=row_count or before.get('rowCount') or 300, is_webapi=before.get('isWebApi') if is_webapi is None else is_webapi)
    return out
