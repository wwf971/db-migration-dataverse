"""The example project (doc/dmt_impl_example.md): the illustration's migration schema made executable,
and two local databases holding rows shaped like it, so the whole tool can be seen working with no
Dataverse at hand: derive a plan, execute it, pause and resume it, kill it and resume it, verify it.

    real_enrich       what the type db-migration.project-real adds to the illustration's items, written
                      as one patch: the values of defaults, operators that do something, how rows of a
                      table found by columns are found, lengths and required columns of the tables
    seed_rows         rows of Legacy (the source) and the users of Cloud (the target), with a few rows
                      meant to fail: an empty required name, a town too long, a user Cloud lacks
    example_create    the project: its doc page and migration schema through react-doc, the databases,
                      their connections (local, or the mock Web API), a pool of accounts, the tables of
                      each read by a scan, a canvas. Every resource is marked isExample, and named after no real system
                      (example_sanitize: the illustration's names give way to Legacy and Cloud)
"""
from __future__ import annotations

import copy
import os
import random
import re
import uuid
from typing import Dict, List

import yaml

from dmt.core.project import Project, project_init
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.docpage.bridge import DocServer, doc_page_init
from dmt.local.store import LocalDataverse
from dmt.schema.migration_model import TYPE_REAL, model_build
from dmt.schema.database_object import DatabaseObject
from dmt.schema.schema_check import schema_of_model
from dmt.util.fileio import text_write_atomic, yaml_dump

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, 'schema-illustration.yaml')

COLUMN_PATCH = {
    # (table key, column id): keys set on the column of a schema-table item
    ('ex.legacy.table.new_memberbasic', 'new_street'): {'maxLength': 75},
    ('ex.legacy.table.new_memberbasic', 'new_town'): {'maxLength': 100},
    ('ex.legacy.table.new_memberbasic', 'new_phone'): {'maxLength': 17},
    ('ex.legacy.table.new_memberbasic', 'new_phonearea'): {'maxLength': 5},
    ('ex.legacy.table.new_memberbasic', 'new_webjoin'): {'maxLength': 1},
    ('ex.legacy.table.new_property', 'new_areamailcomment1'): {'maxLength': 40},
    ('ex.legacy.table.new_property', 'new_address'): {'maxLength': 100},
    ('ex.connect.table.new_member', 'new_street'): {'maxLength': 50},
    ('ex.connect.table.new_member', 'new_town'): {'maxLength': 50},
    ('ex.connect.table.new_member', 'new_phone'): {'maxLength': 15},
    ('ex.connect.table.new_member', 'new_phone1'): {'maxLength': 5},
    ('ex.connect.table.new_estate', 'new_areamailcomment1'): {'maxLength': 40},
    ('ex.connect.table.new_estate', 'new_location'): {'maxLength': 100, 'description': '最大 100 文字（25 文字から拡張済み）'},
}

TABLE_PATCH = {
    'ex.legacy.table.new_systemuser_new_area': {'isIntersect': True, 'primaryId': 'new_systemuser_new_areaid', 'relationship': 'new_systemuser_new_area'},
    'ex.connect.table.new_systemuser_new_area': {'isIntersect': True, 'primaryId': 'new_systemuser_new_areaid', 'relationship': 'new_systemuser_new_area'},
    'ex.connect.table.new_propertymaster': {'keyList': [['new_code']]},
}

MAPPING_TABLE_PATCH = {
    'ex.map.table.systemuser--systemuser': {
        'write': 'none',
        'matchColumnList': [{'source': 'domainname', 'target': 'domainname',
                             'stepList': [{'op': 'upn', 'name': '形式を揃える', 'domainMap': {'CORP': 'example.com'}}]}],
    },
    'ex.map.table.new_propertymaster--new_propertymaster': {
        'write': 'create-missing',
        'matchColumnList': [{'source': 'new_code', 'target': 'new_code'}],
    },
}

MAPPING_COLUMN_PATCH = {
    # what only a text described now does something
    'ex.map.column.new_memberbasic--new_member.new_phone': {
        'stepList': [{'op': 'digits', 'name': '正規化', 'description': 'ハイフンを除く'},
                     {'op': 'check-length', 'max': 15, 'name': '桁数の確認', 'description': '移行先の 15 字に収まらない行は DLQ'}]},
    'ex.map.column.new_memberbasic--new_member.new_street': {
        'stepList': [{'op': 'check-length', 'max': 50, 'name': '桁数の確認', 'description': '移行先は 50 字。超える行は DLQ'}]},
    'ex.map.column.new_memberbasic--new_member.new_town': {
        'stepList': [{'op': 'check-length', 'max': 50, 'name': '桁数の確認', 'description': '移行先は 50 字。超える行は課題（DLQ）'}]},
    'ex.map.column.new_property--new_estate.new_location': {
        'stepList': [{'op': 'check-length', 'max': 100, 'name': '桁数の確認', 'description': '拡張後の 100 字に収まるか'}]},
    'ex.map.column.new_property--new_estate.new_areamailcomment1': {'kind': 'copy', 'stepList': [], 'label': 'コピー'},
    'ex.map.column.new_property--new_estate.new_source': {'value': 'Legacy'},
    # createdon is kept through overriddencreatedon: the plan writes it there
    'ex.map.column.new_property--new_estate.createdon': {'kind': 'copy', 'stepList': [], 'label': 'overriddencreatedon で保持'},
    'ex.map.column.new_memberbasic--new_member.createdon': {'kind': 'copy', 'stepList': [], 'label': 'overriddencreatedon で保持'},
    # a lookup is resolved by the plan (the same id, or the id map of its table): no step describes it
    'ex.map.column.new_property--new_estate.new_propertymasterid': {'stepList': [], 'label': 'マスタの GUID 対応表'},
    'ex.map.column.new_memberbasic--new_member.new_desiredmasterid': {'stepList': [], 'label': 'マスタの GUID 対応表'},
    'ex.map.column.new_property--new_estate.new_thirdareaid': {'stepList': []},
    'ex.map.column.new_unit--new_room.new_estateid': {'stepList': []},
    'ex.map.column.new_systemuser_new_area--new_systemuser_new_area.systemuserid': {'stepList': [], 'label': 'ユーザー名の GUID 対応表'},
    'ex.map.column.new_systemuser_new_area--new_systemuser_new_area.new_areaid': {'stepList': []},
}

PLAN_PATCH = {'option': {'batchSize': 50, 'extractPartitionCount': 4, 'maxConcurrency': 6}}
SYSTEM_PATCH = {'title': 'データベース移行（リハーサル用の例）'}


def illustration_item_list() -> List[dict]:
    with open(FIXTURE, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)['itemList']


def real_enrich(item_list: List[dict]) -> List[dict]:
    out = copy.deepcopy(item_list)
    for item in out:
        data = item['data']
        key = item['key']
        if item['kind'] == 'schema-table':
            data.update(TABLE_PATCH.get(key, {}))
            for column in data.get('columnList') or []:
                column.update(COLUMN_PATCH.get((key, column['id']), {}))
        elif item['kind'] == 'mapping-table':
            data.update(MAPPING_TABLE_PATCH.get(key, {}))
        elif item['kind'] == 'mapping-column':
            data.update(MAPPING_COLUMN_PATCH.get(key, {}))
        elif item['kind'] == 'plan':
            data.update(PLAN_PATCH)
        elif item['kind'] == 'system':
            data.update(SYSTEM_PATCH)
    return out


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
    # Cloud has the users of its own: other ids, UPNs; the last user of Legacy is not there (a pattern 2 miss)
    cloud['systemuser'] = [{'systemuserid': _guid(rng), 'domainname': f'{u}@example.com', 'fullname': n, 'internalemailaddress': f'{u}@example.com'}
                             for _, u, n in USER_LIST[:-1]] + [{'systemuserid': _guid(rng), 'domainname': 'admin@example.com', 'fullname': '管理者', 'internalemailaddress': 'admin@example.com'}]
    area = [{'new_areaid': _guid(rng), 'new_name': f'{name}エリア'} for name in TOWN_LIST]
    legacy['new_area'] = area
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
    # half of the masters exist in Cloud already, with ids of their own (create-missing creates the others)
    cloud['new_propertymaster'] = [{'new_propertymasterid': _guid(rng), 'new_code': one['new_code'], 'new_name': one['new_name']} for one in master[::2]]

    def stamp(index: int) -> str:
        return f'20{19 + index % 5}-0{1 + index % 9}-1{index % 9}T0{index % 10}:1{index % 6}:00+09:00'
    member = []
    for i in range(row_count):
        town = f'{rng.choice(TOWN_LIST)}{i % 9 + 1}丁目'
        if i in (17, 211):
            town = '長い町名の例' * 12  # longer than the 50 characters of Cloud: a dead letter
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


def example_doc_write(project: Project, object_id: str) -> None:
    """the documents of the example's doc page: what it is, and the migration schema drawn"""
    doc = project.doc_dir
    text_write_atomic(os.path.join(doc, 'index.md'), EXAMPLE_HOME)
    text_write_atomic(os.path.join(doc, 'schema.md'), EXAMPLE_SCHEMA.replace('{object}', f'frontend:{object_id}'))
    text_write_atomic(os.path.join(doc, '.doc-page', 'side-panel.yaml'), EXAMPLE_SIDE_PANEL)


# The illustration names the two systems of the migration it was drawn for. An example names none:
# its source is Legacy (legacy), its target Cloud (cloud), in every key, path and text of its items
EXAMPLE_RENAME = [('Legacy', 'Legacy'), ('Cloud', 'Cloud'), ('legacy', 'legacy'), ('cloud', 'cloud')]
EXAMPLE_DB = {'source': 'legacy', 'target': 'cloud'}


def example_sanitize(value):
    """the names of the illustration's systems replaced wherever they stand as words of their own"""
    if isinstance(value, str):
        for old, new in EXAMPLE_RENAME:
            value = re.sub(rf'(?<![A-Za-z0-9_]){old}(?![A-Za-z0-9_])', new, value)
        return value
    if isinstance(value, list):
        return [example_sanitize(one) for one in value]
    if isinstance(value, dict):
        return {example_sanitize(key): example_sanitize(one) for key, one in value.items()}
    return value


def example_create(folder: str, row_count: int = 300, is_webapi: bool = False, is_server_kept: bool = False) -> dict:
    step = []
    project = project_init(folder, 'Example', 'Example resources: a migration schema made executable, two local databases of example rows')
    step.append(f'project       {project.root}')
    doc_page_init(project, 'db-migration example')
    step.append(f'doc page      {project.doc_dir} (react-doc init page)')
    server = DocServer(project)
    was_running = server.status().get('isRunning')
    api = server.api()
    try:
        object_id = api.object_create(TYPE_REAL, 'Example migration', 'The migration schema of the example: the illustration made executable')
        item_list = example_sanitize(real_enrich(illustration_item_list()))
        for item in item_list:
            api.asset_create(object_id, item['kind'], yaml_dump(item['data']), key=item['key'], name=item['name'], path_list=item['pathList'], partition='example')
        step.append(f'schema        frontend:{object_id}, {len(item_list)} items of /example (type {TYPE_REAL})')
        example_doc_write(project, object_id)
    finally:
        if not was_running and not is_server_kept:
            server.stop()
    project.update({'schema': {'object': f'frontend:{object_id}', 'category': 'example'}})
    # the databases: made from the migration schema itself, then filled
    model = model_build('example', [{**item, 'path': item['pathList'][0]} for item in item_list])
    row = seed_rows(row_count)
    row_by_db = {'legacy': row['legacy'], 'cloud': row['cloud']}
    for side, db in EXAMPLE_DB.items():
        local_database_create(project.path('local-db', side), schema_of_model(model, db), row_by_db[db])
    step.append(f'databases     local-db/source ({sum(len(v) for v in row_by_db["legacy"].values())} rows), local-db/target ({sum(len(v) for v in row_by_db["cloud"].values())} rows)')
    connections = ConnectionStore(project)
    databases = DatabaseStore(project)
    # every resource of the example says it is one (isExample), and its id is the tool's. A database
    # speaks one API system, chosen when it is made: the local one, or (is_webapi) the Web API, which
    # the mock serves over the same folders
    method = 'webapi' if is_webapi else 'local'
    port = {'source': 45201, 'target': 45202}

    def connection_make(side: str, name: str) -> str:
        if is_webapi:
            return connections.create({'name': name, 'method': 'webapi', 'url': f'http://127.0.0.1:{port[side]}', 'auth': {'kind': 'none'}, 'isExample': True,
                                       'description': f'dmt local serve local-db/{side} --port {port[side]}', **({'option': {'bypassPlugin': True}} if side == 'target' else {})})['id']
        return connections.create({'name': name, 'method': 'local', 'url': f'./local-db/{side}', 'isExample': True})['id']
    database = {}
    for side, db in EXAMPLE_DB.items():
        database[side] = databases.create({'name': f'Example {side}', 'description': f'The {side} of the example: a local database of example rows', 'side': side, 'schemaDb': db, 'isExample': True,
                                           'api': method, 'connectionList': [connection_make(side, f'Example {side} ({"mock Web API" if is_webapi else "local"})')]})['id']
    step.append(f'connections   to each database one of its API system ({method})' + (': serve them with dmt local serve' if is_webapi else ''))
    # several accounts of the target, as a pool: what an execution works through side by side
    pool = PoolStore(project).create({'name': 'Example accounts', 'database': database['target'], 'isExample': True,
                                      'description': 'Four connections to the example target, as four accounts would be: bind it to an execution to see them work side by side',
                                      'connectionList': [connection_make('target', f'Example account {index}') for index in range(1, 5)]})
    step.append(f'pool          {pool["id"]}: {len(pool["connectionList"])} connections to the target')
    if not is_webapi:
        for side in EXAMPLE_DB:
            known = DatabaseObject(project, database[side])
            out = known.scan_run('scan-all')
            known.scan_run('scan-choice-list')
            step.append(f'scan          {side}: {out["count"]} tables read (Scan: every table)')
        # something to look at: a canvas of a person on the source, the member table and the one beside it
        known = DatabaseObject(project, database['source'])
        logical_list = [one['logical'] for one in (known.name_list_get('table-list') or {}).get('itemList') or []]
        chosen = ([one for one in logical_list if 'member' in one] + [one for one in logical_list if 'property' in one and 'master' not in one])[:2] or logical_list[:2]
        canvas = known.canvas_create('Example canvas', 'The member tables of the example source, and what they look up.', chosen, is_example=True)
        known.canvas_main_set(canvas['id'])
        step.append(f'canvas        {canvas["id"]}: {", ".join(chosen)}')
    step.append(f'next          dmt --project {project.root} plan derive {database["source"]} {database["target"]}')
    return {'project': project.describe(), 'object': f'frontend:{object_id}', 'database': database, 'pool': pool['id'], 'stepList': step}


EXAMPLE_HOME = """---
title: db-migration example
---

A project of db-migration-tool made of example data: the migration schema of the illustration
(react-doc-db-migration, category `/example`) as an object of the type `db-migration.project-real`,
with what an execution needs added (values of defaults, operators that do something, how the rows of
users and of master tables are found), and two local databases holding rows of that shape.

Some rows are meant to fail, so the reports have something to show: a property with no name (the
target requires one), two members whose town is longer than the target holds, a user the target
does not have.

- [The migration schema](./schema.md), drawn by the components of cloud-dev-vis
"""

EXAMPLE_SCHEMA = """---
title: The migration schema
---

<!--renderComp=ObjectFrontend-->
```yaml
object: {object}
mode: explorer
param:
  category: example
  height: 720
```

## Its items

<!--renderComp=ObjectFrontend-->
```yaml
object: {object}
mode: items
param:
  category: example
```
"""

EXAMPLE_SIDE_PANEL = """# The side panel of the doc page (react-doc main/doc_page_impl_side_panel.md)
sidePanelById:
  main:
    tree:
      - doc: ~migration/index.md
        text: db-migration example
        children:
          - doc: ~migration/schema.md
            text: The migration schema
"""
