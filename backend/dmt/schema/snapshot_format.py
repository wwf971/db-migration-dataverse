"""The neutral form of a database schema (doc/dmt_impl_schema.md#the-schema-of-a-database): what
every driver answers when it reads the metadata of a database, what a snapshot keeps, and what the
local database is defined by. It speaks Dataverse's words (logical names, entity sets, attribute
types) without the shape of any of its apis.

    { format: dmt.schema/1,
      tableList: [{ logical, name, entitySet, primaryId, primaryName, isIntersect, isCustom,
                    columnList: [{ logical, name, type, isRequired, maxLength?, isValidForCreate,
                                   isValidForUpdate, targetList?, navigation?, choice? }],
                    keyList: [{ logical, columnList }] }],
      relationshipManyToManyList: [{ schema, intersect, table1, column1, navigation1,
                                     table2, column2, navigation2 }],
      choiceList: [{ name, isGlobal, optionList: [{ value, label }] }] }
"""
from __future__ import annotations

from typing import Dict, List, Optional

SCHEMA_FORMAT = 'dmt.schema/1'

# the attribute types of Dataverse, and the words the migration schema writes for them (the
# labels of the maker portal, as the views of cloud-dev-vis draw them)
TYPE_LABEL_BY_TYPE = {
    'Uniqueidentifier': 'Unique identifier',
    'String': 'Text',
    'Memo': 'Multiline text',
    'Integer': 'Whole number',
    'BigInt': 'Big integer',
    'Decimal': 'Decimal number',
    'Double': 'Float',
    'Money': 'Currency',
    'Boolean': 'Yes/No',
    'DateTime': 'DateTime',
    'Picklist': 'Choice',
    'MultiSelectPicklist': 'Choices',
    'State': 'Status',
    'Status': 'Status reason',
    'Lookup': 'Lookup',
    'Customer': 'Customer',
    'Owner': 'Owner',
    'EntityName': 'Entity name',
    'Virtual': 'Virtual',
}
TYPE_BY_LABEL = {label.lower(): kind for kind, label in TYPE_LABEL_BY_TYPE.items()}
TYPE_BY_LABEL.update({'text': 'String', 'choice': 'Picklist', 'lookup': 'Lookup', 'datetime': 'DateTime',
                      'date and time': 'DateTime', 'date only': 'DateTime', 'whole number': 'Integer',
                      'two options': 'Boolean', 'yes/no': 'Boolean', 'unique identifier': 'Uniqueidentifier'})

LOOKUP_TYPE_SET = {'Lookup', 'Customer', 'Owner'}
CHOICE_TYPE_SET = {'Picklist', 'State', 'Status', 'MultiSelectPicklist'}


def type_of_label(label: str) -> str:
    """the attribute type a label of the migration schema stands for; an unknown one is kept"""
    text = str(label or '').strip()
    return TYPE_BY_LABEL.get(text.lower(), text)


def entity_set_guess(logical: str) -> str:
    """the entity set name Dataverse gives a table by default (its plural); a snapshot has the real one"""
    if logical.endswith('y') and not logical.endswith(('ay', 'ey', 'oy', 'uy')):
        return logical[:-1] + 'ies'
    if logical.endswith(('s', 'x', 'z', 'ch', 'sh')):
        return logical + 'es'
    return logical + 's'


class SchemaIndex:
    """a schema in the neutral form, indexed"""

    def __init__(self, schema: dict):
        self.schema = schema or {}
        self.table_by_logical: Dict[str, dict] = {}
        self.column_by_table: Dict[str, Dict[str, dict]] = {}
        for table in self.schema.get('tableList') or []:
            self.table_by_logical[table['logical']] = table
            self.column_by_table[table['logical']] = {col['logical']: col for col in table.get('columnList') or []}
        self.choice_by_name = {choice['name']: choice for choice in self.schema.get('choiceList') or []}
        self.many_to_many_by_intersect: Dict[str, dict] = {}
        self.many_to_many_by_table1: Dict[str, List[dict]] = {}
        for rel in self.schema.get('relationshipManyToManyList') or []:
            self.many_to_many_by_intersect[rel['intersect']] = rel
            self.many_to_many_by_table1.setdefault(rel.get('table1'), []).append(rel)

    def table(self, logical: str) -> Optional[dict]:
        return self.table_by_logical.get(logical)

    def column(self, table: str, column: str) -> Optional[dict]:
        return self.column_by_table.get(table, {}).get(column)

    def table_list(self) -> List[dict]:
        return list(self.table_by_logical.values())
