"""What the schema of a database is compared with (doc/dmt_impl_schema.md): two readings of it with each
other (schema_diff: what a canvas keeps as its changes), the migration schema with what was read
(schema_check), and a schema made from the items of the migration schema where nothing was read
(schema_of_model: a local database of a rehearsal).
"""
from __future__ import annotations

from typing import Dict, List, Optional

from dmt.schema.migration_model import MigrationModel
from dmt.schema.snapshot_format import (CHOICE_TYPE_SET, LOOKUP_TYPE_SET, SCHEMA_FORMAT, SchemaIndex, entity_set_guess,
                                        type_of_label)
from dmt.util.fileio import hash_data

SYSTEM_COLUMN_LIST = [
    {'logical': 'createdon', 'name': 'Created On', 'type': 'DateTime', 'isValidForCreate': False, 'isValidForUpdate': False},
    {'logical': 'modifiedon', 'name': 'Modified On', 'type': 'DateTime', 'isValidForCreate': False, 'isValidForUpdate': False},
    {'logical': 'overriddencreatedon', 'name': 'Record Created On', 'type': 'DateTime', 'isValidForUpdate': False},
    {'logical': 'createdby', 'name': 'Created By', 'type': 'Lookup', 'targetList': ['systemuser'], 'navigation': 'createdby', 'isValidForCreate': False, 'isValidForUpdate': False},
    {'logical': 'modifiedby', 'name': 'Modified By', 'type': 'Lookup', 'targetList': ['systemuser'], 'navigation': 'modifiedby', 'isValidForCreate': False, 'isValidForUpdate': False},
]


def schema_hash(schema: dict) -> str:
    return hash_data({key: schema.get(key) for key in ('tableList', 'choiceList', 'relationshipManyToManyList')})


def table_view(table: dict) -> dict:
    """a table of a schema, as a list shows it"""
    return {'logical': table['logical'], 'name': table.get('name') or '', 'entitySet': table.get('entitySet'),
            'primaryId': table.get('primaryId'), 'isIntersect': table.get('isIntersect', False), 'isCustom': table.get('isCustom', False),
            'columnCount': len(table.get('columnList') or [])}


COLUMN_DIFF_KEY_LIST = ('name', 'type', 'maxLength', 'isRequired', 'targetList', 'choice')
TABLE_DIFF_KEY_LIST = ('name', 'entitySet', 'primaryId', 'primaryName')


def schema_diff(old: dict, new: dict) -> dict:
    """what changed between two readings of a schema: { tableAdded, tableRemoved, tableChange,
    columnChange, choiceAdded, choiceRemoved, choiceChange }. A column or a table changed says which of
    its attributes, each [before, after]; an option set changed says its options added, removed, renamed"""
    a, b = SchemaIndex(old), SchemaIndex(new)
    out = {'tableAdded': sorted(set(b.table_by_logical) - set(a.table_by_logical)),
           'tableRemoved': sorted(set(a.table_by_logical) - set(b.table_by_logical)), 'tableChange': [], 'columnChange': [],
           'choiceAdded': sorted(set(b.choice_by_name) - set(a.choice_by_name)), 'choiceRemoved': sorted(set(a.choice_by_name) - set(b.choice_by_name)),
           'choiceChange': []}
    for logical in sorted(set(a.table_by_logical) & set(b.table_by_logical)):
        table_diff = {key: [a.table(logical).get(key), b.table(logical).get(key)] for key in TABLE_DIFF_KEY_LIST if a.table(logical).get(key) != b.table(logical).get(key)}
        if table_diff:
            out['tableChange'].append({'table': logical, 'diff': table_diff})
        col_a, col_b = a.column_by_table[logical], b.column_by_table[logical]
        for name in sorted(set(col_b) - set(col_a)):
            out['columnChange'].append({'table': logical, 'column': name, 'change': 'added'})
        for name in sorted(set(col_a) - set(col_b)):
            out['columnChange'].append({'table': logical, 'column': name, 'change': 'removed'})
        for name in sorted(set(col_a) & set(col_b)):
            diff = {key: [col_a[name].get(key), col_b[name].get(key)] for key in COLUMN_DIFF_KEY_LIST if col_a[name].get(key) != col_b[name].get(key)}
            if diff:
                out['columnChange'].append({'table': logical, 'column': name, 'change': 'changed', 'diff': diff})
    for name in sorted(set(a.choice_by_name) & set(b.choice_by_name)):
        option_a = {option.get('value'): option.get('label') for option in a.choice_by_name[name].get('optionList') or []}
        option_b = {option.get('value'): option.get('label') for option in b.choice_by_name[name].get('optionList') or []}
        change = {'choice': name, 'optionAdded': [{'value': value, 'label': option_b[value]} for value in option_b if value not in option_a],
                  'optionRemoved': [{'value': value, 'label': option_a[value]} for value in option_a if value not in option_b],
                  'optionRenamed': [{'value': value, 'label': [option_a[value], option_b[value]]} for value in option_a if value in option_b and option_a[value] != option_b[value]]}
        if change['optionAdded'] or change['optionRemoved'] or change['optionRenamed']:
            out['choiceChange'].append(change)
    return out


def schema_diff_count(diff: dict) -> int:
    """how many things a diff names: 0 means nothing changed"""
    return sum(len(diff.get(key) or []) for key in ('tableAdded', 'tableRemoved', 'tableChange', 'columnChange', 'choiceAdded', 'choiceRemoved', 'choiceChange'))


# ---------- the migration schema against a database

def schema_check(model: MigrationModel, db: str, schema: dict) -> List[dict]:
    """what the items of one database of the migration schema say that the database does not have:
    [{ level: error | warning, table, column?, message }]"""
    index = SchemaIndex(schema)
    out = []
    choice_by_key = model.choice_by_key
    for table in model.table_list_of(db):
        logical = table.get('logical')
        found = index.table(logical)
        if not found:
            out.append({'level': 'error', 'table': logical, 'message': f'the table {logical} is not in the database'})
            continue
        for column in table['columnList']:
            name = column.get('logical') or column['id']
            real = index.column(logical, name)
            if not real:
                out.append({'level': 'error', 'table': logical, 'column': name, 'message': f'the column {logical}.{name} is not in the database'})
                continue
            kind = type_of_label(column.get('type'))
            if kind and real.get('type') and kind != real['type'] and not (kind == 'Picklist' and real['type'] in CHOICE_TYPE_SET) \
                    and not (kind == 'Uniqueidentifier' and real['type'] in LOOKUP_TYPE_SET) and not (kind == 'Lookup' and real['type'] in LOOKUP_TYPE_SET):
                out.append({'level': 'warning', 'table': logical, 'column': name, 'message': f'{logical}.{name} is {column.get("type")} here and {real["type"]} in the database'})
            if column.get('maxLength') and real.get('maxLength') and int(column['maxLength']) != int(real['maxLength']):
                out.append({'level': 'warning', 'table': logical, 'column': name, 'message': f'{logical}.{name} holds {column["maxLength"]} characters here and {real["maxLength"]} in the database'})
            choice_key = column.get('choice')
            if choice_key and choice_key in choice_by_key and real.get('choice'):
                real_choice = index.choice_by_name.get(real['choice']) or {}
                real_value = {int(option['value']) for option in real_choice.get('optionList') or [] if option.get('value') is not None}
                for option in choice_by_key[choice_key].get('optionList') or []:
                    try:
                        value = int(option.get('value'))
                    except (TypeError, ValueError):
                        continue
                    if real_value and value not in real_value:
                        out.append({'level': 'error', 'table': logical, 'column': name, 'message': f'the option {value} ({option.get("label")}) of {choice_key} is not in the option set {real["choice"]} of the database'})
    return out


def schema_of_model(model: MigrationModel, db: str) -> dict:
    """a schema in the neutral form from the items of one database: what a local database of a
    rehearsal is made from, and what a plan reads where no snapshot exists"""
    table_list, choice_by_name, many_list = [], {}, []
    table_logical_by_key = {key: table.get('logical') for key, table in model.table_by_key.items()}
    for table in model.table_list_of(db):
        logical = table['logical']
        primary = table.get('primaryId') or next((c['logical'] for c in table['columnList'] if type_of_label(c.get('type')) == 'Uniqueidentifier' and not c.get('lookup') and c.get('key') == 'PK'), None) or f'{logical}id'
        column_list = []
        name_set = set()
        for column in table['columnList']:
            name = column.get('logical') or column['id']
            kind = type_of_label(column.get('type'))
            if column.get('lookup') and kind not in LOOKUP_TYPE_SET and not table.get('isIntersect'):
                kind = 'Lookup'
            one = {'logical': name, 'name': column.get('name') or name, 'type': kind or 'String',
                   'isRequired': bool(column.get('isRequired')) and name != primary}
            if name == primary:
                one.update({'type': 'Uniqueidentifier', 'isPrimaryId': True})
            if column.get('maxLength'):
                one['maxLength'] = int(column['maxLength'])
            elif one['type'] in ('String', 'Memo'):
                one['maxLength'] = 100 if one['type'] == 'String' else 2000
            if one['type'] in LOOKUP_TYPE_SET:
                target = table_logical_by_key.get(column.get('lookup')) or column.get('lookupTable')
                one['targetList'] = [target] if target else []
                one['navigation'] = column.get('navigation') or name
            if column.get('choice') and column['choice'] in model.choice_by_key:
                choice = model.choice_by_key[column['choice']]
                one['type'] = 'Picklist' if one['type'] not in CHOICE_TYPE_SET else one['type']
                one['choice'] = choice.get('logical')
                choice_by_name[choice.get('logical')] = {'name': choice.get('logical'), 'isGlobal': choice.get('isGlobal') is not False,
                                                         'optionList': [{'value': option.get('value'), 'label': option.get('label')} for option in choice.get('optionList') or []]}
            if name in ('createdon', 'modifiedon', 'createdby', 'modifiedby'):
                one['isValidForCreate'] = False
                one['isValidForUpdate'] = False
            column_list.append(one)
            name_set.add(name)
        if primary not in name_set:
            column_list.insert(0, {'logical': primary, 'name': primary, 'type': 'Uniqueidentifier', 'isPrimaryId': True})
        if not table.get('isIntersect'):
            for system in SYSTEM_COLUMN_LIST:
                if system['logical'] not in name_set:
                    column_list.append(dict(system))
        primary_name = table.get('primaryName') or ('new_name' if 'new_name' in name_set else ('fullname' if 'fullname' in name_set else None))
        table_list.append({'logical': logical, 'name': table.get('name') or logical, 'entitySet': table.get('entitySet') or entity_set_guess(logical),
                           'primaryId': primary, 'primaryName': primary_name, 'isIntersect': bool(table.get('isIntersect')),
                           'isCustom': logical.startswith('new_'), 'columnList': column_list,
                           'keyList': [{'logical': f'{logical}_{"_".join(key)}', 'columnList': list(key)} for key in table.get('keyList') or []]})
        if table.get('isIntersect'):
            lookup_list = [c for c in table['columnList'] if c.get('lookup')]
            if len(lookup_list) == 2:
                one, two = lookup_list
                many_list.append({'schema': table.get('relationship') or logical, 'intersect': logical,
                                  'table1': table_logical_by_key.get(one['lookup']), 'column1': one.get('logical') or one['id'], 'navigation1': table.get('relationship') or logical,
                                  'table2': table_logical_by_key.get(two['lookup']), 'column2': two.get('logical') or two['id'], 'navigation2': table.get('relationship') or logical})
    return {'format': SCHEMA_FORMAT, 'tableList': table_list, 'choiceList': list(choice_by_name.values()), 'relationshipManyToManyList': many_list}
