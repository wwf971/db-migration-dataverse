"""The neutral form of a database schema (doc/dmt_impl_schema.md#the-schema-of-a-database): what
every driver answers when it reads the metadata of a database, what a snapshot keeps, and what the
local database is defined by. It speaks Dataverse's words (logical names, entity sets, attribute
types) without the shape of any of its apis.

    { format: dmt.schema/1,
      tableList: [{ logical, name, entitySet, primaryId, primaryName, isIntersect, isCustom,
                    columnList: [{ logical, name, type, isRequired, maxLength?, isValidForCreate,
                                   isValidForUpdate, isValidForRead?, targetList?, navigation?, choice? }],
                    keyList: [{ logical, columnList }] }],
      relationshipManyToManyList: [{ schema, intersect, table1, column1, navigation1,
                                     table2, column2, navigation2 }],
      choiceList: [{ name, isGlobal, optionList: [{ value, label }] }] }
"""
from __future__ import annotations

from typing import Dict, List, Optional

SCHEMA_FORMAT = 'dmt.schema/1'

# the attribute types of Dataverse, and the words the migration model of cloud-dev-vis writes for them (the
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
    # in a reading of a real database too, though no row answers the first two (column_unreadable_reason)
    'PartyList': 'Party list',
    'CalendarRules': 'Calendar rules',
    'ManagedProperty': 'Managed property',
}
TYPE_BY_LABEL = {label.lower(): kind for kind, label in TYPE_LABEL_BY_TYPE.items()}
TYPE_BY_LABEL.update({'text': 'String', 'choice': 'Picklist', 'lookup': 'Lookup', 'datetime': 'DateTime',
                      'date and time': 'DateTime', 'date only': 'DateTime', 'whole number': 'Integer',
                      'two options': 'Boolean', 'yes/no': 'Boolean', 'unique identifier': 'Uniqueidentifier'})

LOOKUP_TYPE_SET = {'Lookup', 'Customer', 'Owner'}
CHOICE_TYPE_SET = {'Picklist', 'State', 'Status', 'MultiSelectPicklist'}
# the columns the platform writes itself, with why: a migration does not write them (proposed as skip),
# a check does not compare them, and a lookup among them orders nothing between tables
SYSTEM_COLUMN_REASON = {
    'createdby': 'written by the platform: the user creating the record (restored after the migration if needed)',
    'modifiedby': 'written by the platform', 'modifiedon': 'written by the platform', 'versionnumber': 'written by the platform',
    'createdonbehalfby': 'written by the platform', 'modifiedonbehalfby': 'written by the platform',
    'timezoneruleversionnumber': 'written by the platform', 'utcconversiontimezonecode': 'written by the platform',
    'overriddencreatedon': 'the plan writes createdon into it', 'importsequencenumber': 'a number of an import of the source',
    'owningbusinessunit': 'follows the owner', 'owninguser': 'follows the owner', 'owningteam': 'follows the owner',
}

# columns a row read never answers ($select refuses them, and with them the whole page): by their type,
# so also of a reading made before isValidForRead was kept, and any column the metadata says is not
# valid for read (kept as isValidForRead: false, only when false)
UNREADABLE_TYPE_REASON = {
    'PartyList': 'a party list: its parties are rows of activityparty, never a value of the row',
    'CalendarRules': 'calendar rules: rows of calendarrule, never a value of the row',
}
REASON_NOT_VALID_FOR_READ = 'not valid for read: Dataverse never answers it in a row'


def column_unreadable_reason(column: Optional[dict]) -> str:
    """why a column cannot be read as a value of its row; '' when it can. The only place deciding it:
    whatever reads rows (a check, a migration) asks it before naming a column in a read"""
    if not column:
        return ''
    if column.get('type') in UNREADABLE_TYPE_REASON:
        return UNREADABLE_TYPE_REASON[column['type']]
    if column.get('isValidForRead') is False:
        return REASON_NOT_VALID_FOR_READ
    return ''

# types that may carry each other's values, beyond the same type
TYPE_COMPATIBLE = {('String', 'Memo'), ('Memo', 'String'), ('Integer', 'BigInt'), ('Integer', 'Decimal'), ('Integer', 'Double'),
                   ('Decimal', 'Double'), ('Double', 'Decimal'), ('Picklist', 'State'), ('Picklist', 'Status'),
                   ('Lookup', 'Owner'), ('Lookup', 'Customer'), ('Owner', 'Lookup'), ('Customer', 'Lookup')}


def type_compatible(source_type: Optional[str], target_type: Optional[str]) -> bool:
    """whether a value of the source type may be written into, or held against, the target type; a
    type that is not known fits"""
    if not source_type or not target_type:
        return True
    return source_type == target_type or (source_type, target_type) in TYPE_COMPATIBLE


def type_of_label(label: str) -> str:
    """the attribute type a label of the migration model stands for; an unknown one is kept"""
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


def schema_joined(doc_list: List[dict]) -> dict:
    """What several scan results read, joined into one schema (pure: the documents given, nothing read): a table as
    it was read last, whichever read it; an option set likewise; every N:N relationship. The rule of the active
    reading of a database (doc/dmt_core_database.md#the-active-reading), for whatever is handed scan results.

        doc_list    scan results as they are kept: [{ schema, time, tableTime? }]
        answers     { schema, tableTime: { logical: time }, time }   time: the latest a table was read, or None
    """
    table_by: Dict[str, dict] = {}
    time_by: Dict[str, str] = {}
    choice_by: Dict[str, tuple] = {}
    many_by: Dict[str, dict] = {}
    for doc in doc_list or []:
        schema = (doc or {}).get('schema') or {}
        table_time = doc.get('tableTime') or {}
        for table in schema.get('tableList') or []:
            read = table_time.get(table['logical']) or doc.get('time') or ''
            if table['logical'] not in table_by or read > time_by[table['logical']]:
                table_by[table['logical']] = table
                time_by[table['logical']] = read
        for choice in schema.get('choiceList') or []:
            if choice['name'] not in choice_by or (doc.get('time') or '') > choice_by[choice['name']][0]:
                choice_by[choice['name']] = (doc.get('time') or '', choice)
        for rel in schema.get('relationshipManyToManyList') or []:
            many_by[rel['schema']] = rel
    schema = {'format': SCHEMA_FORMAT, 'tableList': sorted(table_by.values(), key=lambda one: one['logical']),
              'choiceList': sorted((choice for _, choice in choice_by.values()), key=lambda one: one['name']),
              'relationshipManyToManyList': sorted(many_by.values(), key=lambda one: one['schema'])}
    return {'schema': schema, 'tableTime': time_by, 'time': max(time_by.values()) if time_by else None}
