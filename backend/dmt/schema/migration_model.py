"""The migration schema as a model (doc/dmt_impl_schema.md#the-migration-schema): the data items of one
category of the frontend object, read as cloud-dev-vis reads them (MigrationData.js,
migrationModelBuild), so the tool and the scenes of the doc page see the same thing.

The kinds, their paths and what they hold are those of power-platform-migration.md; the type
db-migration.project-real adds what makes a plan executable (dmt_impl_schema.md#what-the-real-type-adds),
each key optional, so the views of the doc page draw both types alike.
"""
from __future__ import annotations

from typing import Dict, List, Optional

MIGRATION_KIND_LIST = ['system', 'schema-table', 'schema-choice', 'mapping-table', 'mapping-column', 'mapping-choice',
                       'plan', 'plan-post', 'report-run', 'report-verify', 'layout']

TYPE_ILLUSTRATION = 'db-migration.project'
TYPE_REAL = 'db-migration.project-real'


def segment_build(text) -> str:
    import re
    return re.sub(r'[\s/]+', '-', str(text if text is not None else '').strip())


def pair_build(source, target) -> str:
    return f'{segment_build(source)}--{segment_build(target)}'


def path_build(category: str, kind: str, part: Optional[dict] = None) -> str:
    part = part or {}
    root = f'/{category}'
    if kind == 'system':
        return f'{root}/system'
    if kind == 'schema-table':
        return f'{root}/schema/{part["db"]}/table/{segment_build(part["logical"])}'
    if kind == 'schema-choice':
        return f'{root}/schema/{part["db"]}/choice/{segment_build(part["logical"])}'
    if kind == 'mapping-table':
        return f'{root}/mapping/table/{pair_build(part["source"], part["target"])}'
    if kind == 'mapping-column':
        return f'{root}/mapping/column/{pair_build(part["source"], part["target"])}/{segment_build(part["id"])}'
    if kind == 'mapping-choice':
        return f'{root}/mapping/choice/{pair_build(part["source"], part["target"])}'
    if kind in ('plan', 'plan-post', 'layout'):
        return f'{root}/{kind}'
    if kind == 'report-run':
        return f'{root}/report/run'
    if kind == 'report-verify':
        return f'{root}/report/verify'
    raise ValueError(f'no path is defined for the kind {kind}')


def category_of(path: str) -> str:
    part = [one for one in str(path or '').split('/') if one]
    return part[0] if part else ''


class MigrationModel:
    def __init__(self, category: str):
        self.category = category
        self.system = {'source': {'id': 'source', 'name': 'Source'}, 'target': {'id': 'target', 'name': 'Target'},
                       'tool': {'name': 'Migration tool', 'stepList': []}, 'labels': {}}
        self.table_by_key: Dict[str, dict] = {}
        self.choice_by_key: Dict[str, dict] = {}
        self.mapping_table_by_key: Dict[str, dict] = {}
        self.mapping_column_by_key: Dict[str, dict] = {}
        self.mapping_choice_by_key: Dict[str, dict] = {}
        self.plan: Optional[dict] = None
        self.plan_post: Optional[dict] = None
        self.report_run: Optional[dict] = None
        self.report_verify: Optional[dict] = None
        self.problem_list: List[str] = []
        self.unverified_list: List[str] = []
        self.item_head_list: List[dict] = []

    # what a category says of its two databases
    @property
    def source_db(self) -> str:
        return str((self.system.get('source') or {}).get('id') or 'source')

    @property
    def target_db(self) -> str:
        return str((self.system.get('target') or {}).get('id') or 'target')

    def table_list_of(self, db: str) -> List[dict]:
        return [table for table in self.table_by_key.values() if table.get('db') == db]

    def choice_list_of(self, db: str) -> List[dict]:
        return [choice for choice in self.choice_by_key.values() if choice.get('db') == db]

    def mapping_column_list_of(self, mapping: dict) -> List[dict]:
        return [self.mapping_column_by_key[key] for key in mapping.get('columnKeyList') or [] if key in self.mapping_column_by_key]

    def pair_of(self, mapping: dict) -> str:
        source = self.table_by_key.get(mapping.get('source')) or {}
        target = self.table_by_key.get(mapping.get('target')) or {}
        return pair_build(source.get('logical') or mapping.get('source'), target.get('logical') or mapping.get('target'))

    def table_of_logical(self, db: str, logical: str) -> Optional[dict]:
        return next((table for table in self.table_list_of(db) if table.get('logical') == logical), None)

    def describe(self) -> dict:
        return {
            'category': self.category,
            'system': {'source': self.system.get('source'), 'target': self.system.get('target'), 'title': self.system.get('title')},
            'tableCount': {self.source_db: len(self.table_list_of(self.source_db)), self.target_db: len(self.table_list_of(self.target_db))},
            'choiceCount': len(self.choice_by_key),
            'mappingTableCount': len(self.mapping_table_by_key),
            'mappingColumnCount': len(self.mapping_column_by_key),
            'mappingChoiceCount': len(self.mapping_choice_by_key),
            'problemList': list(self.problem_list),
            'unverifiedCount': len(self.unverified_list),
        }


def model_build(category: str, item_list: List[dict]) -> MigrationModel:
    """item_list: [{ key, kind, path, data, head? }], the assets of the object; those of the category are read"""
    model = MigrationModel(category)
    for item in item_list:
        if category_of(item.get('path')) != category:
            continue
        if item.get('status', 'found') != 'found':
            model.problem_list.append(f'{item["key"]}: the item is {item.get("status")}.')
            continue
        data = item.get('data') if isinstance(item.get('data'), dict) else {}
        record = {**data, 'key': item['key'], 'path': item.get('path')}
        model.item_head_list.append({'key': item['key'], 'kind': item.get('kind'), 'itemId': item.get('itemId'),
                                     'versionId': (item.get('head') or {}).get('versionId'), 'hash': (item.get('head') or {}).get('hash')})
        if data.get('isUnverified'):
            model.unverified_list.append(item.get('path') or item['key'])
        kind = item.get('kind')
        if kind == 'system':
            model.system = {**model.system, **data, 'key': item['key']}
        elif kind == 'schema-table':
            record['columnList'] = [{**column, 'id': str(column.get('id') or column.get('logical'))} for column in record.get('columnList') or []]
            model.table_by_key[item['key']] = record
        elif kind == 'schema-choice':
            record['optionList'] = record.get('optionList') or []
            model.choice_by_key[item['key']] = record
        elif kind == 'mapping-table':
            record['columnKeyList'] = record.get('columnKeyList') or []
            model.mapping_table_by_key[item['key']] = record
        elif kind == 'mapping-column':
            record['stepList'] = record.get('stepList') or []
            model.mapping_column_by_key[item['key']] = record
        elif kind == 'mapping-choice':
            record['optionList'] = record.get('optionList') or []
            model.mapping_choice_by_key[item['key']] = record
        elif kind == 'plan':
            model.plan = record
        elif kind == 'plan-post':
            model.plan_post = record
        elif kind == 'report-run':
            model.report_run = record
        elif kind == 'report-verify':
            model.report_verify = record
    model_check(model)
    return model


def model_check(model: MigrationModel) -> None:
    """what does not fit together, said in the words of MigrationData.js"""
    problem = model.problem_list.append
    for table in model.table_by_key.values():
        for column in table['columnList']:
            if column.get('lookup') and column['lookup'] not in model.table_by_key:
                problem(f'{table.get("logical")}.{column["id"]}: the lookup names a table not found: {column["lookup"]}.')
            if column.get('choice') and column['choice'] not in model.choice_by_key:
                problem(f'{table.get("logical")}.{column["id"]}: the column names an option set not found: {column["choice"]}.')
    for mapping in model.mapping_table_by_key.values():
        if mapping.get('source') not in model.table_by_key:
            problem(f'{mapping["key"]}: the source table is not found: {mapping.get("source")}.')
        if mapping.get('target') not in model.table_by_key:
            problem(f'{mapping["key"]}: the target table is not found: {mapping.get("target")}.')
        for key in mapping['columnKeyList']:
            if key not in model.mapping_column_by_key:
                problem(f'{mapping["key"]}: the column mapping is not found: {key}.')
    for mapping in model.mapping_choice_by_key.values():
        if mapping.get('source') not in model.choice_by_key:
            problem(f'{mapping["key"]}: the source option set is not found: {mapping.get("source")}.')
        if mapping.get('target') not in model.choice_by_key:
            problem(f'{mapping["key"]}: the target option set is not found: {mapping.get("target")}.')


def rank_build(table_key_list: List[str], refer_of) -> dict:
    """the order of loading (migrationRankBuild): a table loads once what it looks up has loaded, so its
    rank is one past the highest rank it looks up; a lookup closing a cycle, or of a table to itself,
    is not ranked and is said (isCycle), to be filled by a later pass.
    -> { rankByKey, cycleSet: {(from, to)} }"""
    rank_by: Dict[str, int] = {}
    cycle_set = set()
    key_set = set(table_key_list)

    def visit(key: str, chain: List[str]) -> int:
        if key in rank_by:
            return rank_by[key]
        rank = 1
        for refer in refer_of(key):
            if refer not in key_set:
                continue
            if refer == key or refer in chain:
                cycle_set.add((key, refer))
                continue
            rank = max(rank, visit(refer, chain + [key]) + 1)
        rank_by[key] = rank
        return rank
    for key in table_key_list:
        visit(key, [])
    return {'rankByKey': rank_by, 'cycleSet': cycle_set}
