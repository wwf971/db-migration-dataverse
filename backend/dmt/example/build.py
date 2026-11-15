"""The example workspace (doc/dmt_impl_example.md): every resource of the tool made of example data, in
the partition example of the workspace object, so everything can be seen working with no Dataverse at
hand: the databases read, a migration schema made from them, a plan, an execution of it, diagrams.

    database-legacy.yaml, database-cloud.yaml   the tables of the two databases (the neutral form)
    seed_rows          rows of Legacy (the source) and what Cloud (the target) has already, with records
                       meant to fail (a town too long, an empty name the target requires), a user Cloud
                       lacks, and records found in the target already, the same or not (a conflict)
    example_create     the workspace: local databases, connections (local, or the mock Web API), a pool
                       of accounts, the scans, the schema with what a person decided, a plan, an
                       execution bound to the pool, two diagrams (one held, one imported from the doc
                       page of the workspace). Names of no real system
"""
from __future__ import annotations

import os
import random
import uuid
from typing import Dict, List

import yaml

from dmt.core.project import Project, project_init
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.local.store import LocalDataverse
from dmt.schema.database_object import DatabaseObject
from dmt.util.fileio import text_read, text_write_atomic

HERE = os.path.dirname(os.path.abspath(__file__))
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


def example_create(folder: str, row_count: int = 300, is_webapi: bool = False, is_server_kept: bool = False) -> dict:
    """every resource of the example, in the partition example of the workspace object"""
    step = []
    project = project_init(folder, 'Example', 'Example resources: two local databases of example rows, a migration schema, a plan, an execution')
    step.append(f'workspace     {project.root}')
    try:
        from dmt.docpage.bridge import doc_page_init
        doc_page_init(project, 'db-migration example')
        step.append(f'doc page      {project.doc_dir} (react-doc init page)')
    except Exception as error:  # no react-doc here: the doc page is a folder the objects lie in
        step.append(f'doc page      {project.doc_dir} (no react-doc: {getattr(error, "message", error)})')
    row = seed_rows(row_count)
    for side, db in EXAMPLE_DB.items():
        local_database_create(project.path('local-db', side), example_schema_read(db), row[db])
    step.append(f'databases     local-db/source ({sum(len(v) for v in row["legacy"].values())} rows), local-db/target ({sum(len(v) for v in row["cloud"].values())} rows)')
    connections = ConnectionStore(project)
    databases = DatabaseStore(project)
    method = 'webapi' if is_webapi else 'local'
    port = {'source': 45201, 'target': 45202}

    def connection_make(side: str, name: str) -> str:
        if is_webapi:
            return connections.create({'name': name, 'method': 'webapi', 'url': f'http://127.0.0.1:{port[side]}', 'auth': {'kind': 'none'}, 'isExample': True,
                                       'description': f'dmt local serve local-db/{side} --port {port[side]}', **({'option': {'bypassPlugin': True}} if side == 'target' else {})})['id']
        return connections.create({'name': name, 'method': 'local', 'url': f'./local-db/{side}', 'isExample': True})['id']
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
    text_write_atomic(os.path.join(project.doc_dir, 'explain.md'), EXPLAIN_DOC)
    source = source_create(project, './doc', 'The doc page of the workspace', is_example=True)
    offered = source_scan(project, source['id'])['candidateList']
    imported = diagram_import(project, source['id'], [one['locator'] for one in offered if one['locator'].get('document') == 'explain.md'], [f'/mig-schema/{schema["id"]}'])
    step.append(f'diagrams      {held["id"]} (held), {len(imported)} imported from doc/explain.md')
    out.update({'schema': schema['id'], 'plan': plan['id']})
    step.append(f'next          dmt --project {project.root} mig-exec run {out.get("exec")}')
    return out
