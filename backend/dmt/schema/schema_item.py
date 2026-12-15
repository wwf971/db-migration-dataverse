"""A table and an option set as read, in the shape of the items the views of react-doc's package
cloud-dev-vis draw (schema-table, schema-choice): what a canvas is drawn from, and an ER diagram
(plugins/er-diagram-visualization/python/er_diagram_build.py). Nothing here writes: the shape alone."""
from __future__ import annotations

from typing import Dict

from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, TYPE_LABEL_BY_TYPE, SchemaIndex

SYSTEM_COLUMN_SKIP = {'versionnumber', 'timezoneruleversionnumber', 'utcconversiontimezonecode', 'createdonbehalfby', 'modifiedonbehalfby',
                      'owningbusinessunit', 'owninguser', 'owningteam', 'overriddencreatedon'}


def table_item_build(index: SchemaIndex, logical: str, db: str, table_key_by_logical: Dict[str, str], choice_key_of, choice_needed: Dict[str, dict],
                     column_skip=SYSTEM_COLUMN_SKIP, is_external_named: bool = False, choice_type_set=('Picklist',), table_name_of=None) -> dict:
    """a table of a schema as read in the shape of a schema-table item (what the views of the migration draw).
    A lookup names the item of the table it refers to when table_key_by_logical has it, else the table
    by its logical name (lookupTable; with is_external_named also lookupTableName, its display name,
    which table_name_of answers for a table the schema does not hold).
    The option sets its columns use are collected into choice_needed, by the key choice_key_of gives:
    those of the column types of choice_type_set (a canvas draws every one, state and status too).
    The two id columns of an intersect table are drawn as lookups of the tables its N:N relationship
    joins (relationshipManyToManyList), though their type is Uniqueidentifier"""
    table = index.table(logical)
    rel = index.many_to_many_by_intersect.get(logical) if table.get('isIntersect') else None
    joined_by_column = {rel['column1']: rel['table1'], rel['column2']: rel['table2']} if rel else {}
    column_list = []
    for column in table.get('columnList') or []:
        if column['logical'] in column_skip:
            continue
        one = {'id': column['logical'], 'name': column.get('name') or column['logical'], 'logical': column['logical'],
               'type': TYPE_LABEL_BY_TYPE.get(column.get('type'), column.get('type'))}
        if column['logical'] == table.get('primaryId'):
            one['key'] = 'PK'
            one['isRequired'] = True
        elif column.get('type') in LOOKUP_TYPE_SET or column['logical'] in joined_by_column:
            one['key'] = 'FK'
            if column['logical'] in joined_by_column:
                one['isManyToMany'] = True
            target = joined_by_column.get(column['logical']) or (column.get('targetList') or [None])[0]
            if target in table_key_by_logical:
                one['lookup'] = table_key_by_logical[target]
            elif target:
                one['lookupTable'] = target
                if is_external_named:
                    one['lookupTableName'] = (index.table(target) or {}).get('name') or (table_name_of(target) if table_name_of else '') or target
        if column.get('isRequired') and column['logical'] != table.get('primaryId'):
            one['isRequired'] = True
        if column.get('maxLength'):
            one['maxLength'] = column['maxLength']
        if column.get('type') in CHOICE_TYPE_SET and column.get('choice') in index.choice_by_name and column.get('type') in choice_type_set:
            choice = index.choice_by_name[column['choice']]
            key = choice_key_of(choice)
            one['choice'] = key
            choice_needed[key] = choice
        column_list.append(one)
    data = {'db': db, 'logical': logical, 'name': table.get('name') or logical, 'entitySet': table.get('entitySet'),
            'primaryId': table.get('primaryId'), 'isCustom': bool(table.get('isCustom')), 'columnList': column_list}
    if table.get('isIntersect'):
        data['isIntersect'] = True
    # the N:N relationships it is the first table of, for a line straight to the other one where the
    # intersect table is not drawn: { schema, intersect, intersectName, table }
    many_list = [{'schema': one['schema'], 'intersect': one['intersect'], 'table': one['table2'],
                  'intersectName': (index.table(one['intersect']) or {}).get('name') or (table_name_of(one['intersect']) if table_name_of else '') or one['intersect']}
                 for one in index.many_to_many_by_table1.get(logical, []) if one.get('table2')]
    if many_list:
        data['manyToManyList'] = sorted(many_list, key=lambda one: one['schema'])
    return data


def choice_item_build(choice: dict, db: str) -> dict:
    data = {'db': db, 'logical': choice['name'], 'name': choice.get('displayName') or choice['name'],
            'optionList': [{'value': option.get('value'), 'label': option.get('label')} for option in choice.get('optionList') or []]}
    if not choice.get('isGlobal'):
        data['isGlobal'] = False
    # where it is used, when the scan of option sets read the columns: drawn where no table of the canvas uses it
    if choice.get('usageList'):
        data['usageList'] = [{key: use.get(key) for key in ('table', 'tableDisplayName', 'column', 'columnDisplayName')} for use in choice['usageList']]
    return data
