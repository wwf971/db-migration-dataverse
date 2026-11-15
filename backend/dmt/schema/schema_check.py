"""Two readings of the schema of a database compared (doc/dmt_core_database.md#readings): what a
canvas keeps as its changes, what freezing a side of a migration schema again answers (schema_diff);
the hash of a reading; a table as a list shows it.
"""
from __future__ import annotations

from typing import Dict, List, Optional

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
