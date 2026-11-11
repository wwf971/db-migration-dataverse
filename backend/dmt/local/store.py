"""A local database that behaves as a Dataverse database does where a migration meets it
(doc/dmt_impl_connection.md#the-local-database): a folder holding the schema in the neutral form
(schema.json) and the rows (data.sqlite). It is the database of the method `local`, and what the
mock Web API serves, so a migration is rehearsed, tested and demonstrated with no Dataverse at hand.

What it enforces, as Dataverse does: a column the table does not have, a required column left
empty, a text longer than its maximum, a value no option of its choice has, a lookup naming a row
that does not exist, a column not valid for create or update, an association made twice. Ids are
ordered and compared as SQL Server orders a uniqueidentifier (guid_sort_key), so a keyset scan and
a partition by id ranges read the same rows as on a real database.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, SCHEMA_FORMAT, SchemaIndex
from dmt.util.fileio import dir_make, json_read, json_write_atomic
from dmt.util.ids import guid_is, guid_new, guid_sort_key, time_now

SYSTEM_COLUMN_AUTO = {'createdon', 'modifiedon', 'createdby', 'modifiedby'}


class LocalError(Exception):
    """a refusal of the database: status 400 (the request), 404 (no such row), 409 (exists already)"""

    def __init__(self, status: int, message: str, code: str = ''):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


class LocalDataverse:
    def __init__(self, folder: str):
        self.folder = os.path.abspath(folder)
        self.schema_file = os.path.join(self.folder, 'schema.json')
        self.data_file = os.path.join(self.folder, 'data.sqlite')
        if not os.path.isfile(self.schema_file):
            raise LocalError(404, f'no local database at {self.folder}: schema.json is missing')
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.data_file, check_same_thread=False, isolation_level=None)
        self._conn.execute('PRAGMA journal_mode=WAL')
        self._conn.execute('PRAGMA synchronous=NORMAL')
        self.reload()

    @staticmethod
    def create(folder: str, schema: dict, info: Optional[dict] = None) -> 'LocalDataverse':
        dir_make(folder)
        schema = dict(schema)
        schema['format'] = SCHEMA_FORMAT
        schema.setdefault('info', {})
        schema['info'].update({'organizationId': guid_new(), 'userId': guid_new(), 'version': '9.2.0.0-local', **(info or {})})
        json_write_atomic(os.path.join(folder, 'schema.json'), schema)
        data = os.path.join(folder, 'data.sqlite')
        for suffix in ('', '-wal', '-shm'):
            if os.path.exists(data + suffix):
                os.remove(data + suffix)
        return LocalDataverse(folder)

    def reload(self) -> None:
        with self._lock:
            self.schema = json_read(self.schema_file, {})
            self.index = SchemaIndex(self.schema)
            for table in self.index.table_list():
                self._conn.execute(f'CREATE TABLE IF NOT EXISTS "{self._t(table["logical"])}" (id TEXT PRIMARY KEY, sk TEXT NOT NULL, data TEXT NOT NULL)')
                self._conn.execute(f'CREATE INDEX IF NOT EXISTS "{self._t(table["logical"])}_sk" ON "{self._t(table["logical"])}" (sk)')

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _t(logical: str) -> str:
        return 't_' + logical.replace('"', '')

    # ---------- reads

    def info(self) -> dict:
        return dict(self.schema.get('info') or {})

    def table_require(self, logical: str) -> dict:
        table = self.index.table(logical)
        if not table:
            raise LocalError(404, f"the table {logical} does not exist", '0x80040217')
        return table

    def table_of_entity_set(self, entity_set: str) -> dict:
        for table in self.index.table_list():
            if table.get('entitySet') == entity_set:
                return table
        raise LocalError(404, f"Resource not found for the segment '{entity_set}'.", '0x80060888')

    def count(self, logical: str) -> int:
        self.table_require(logical)
        with self._lock:
            return int(self._conn.execute(f'SELECT COUNT(*) FROM "{self._t(logical)}"').fetchone()[0])

    def row_get(self, logical: str, rid: str) -> Optional[dict]:
        self.table_require(logical)
        with self._lock:
            found = self._conn.execute(f'SELECT data FROM "{self._t(logical)}" WHERE id = ?', (str(rid).lower(),)).fetchone()
        return json.loads(found[0]) if found else None

    def row_scan(self, logical: str, after: Optional[str] = None, lo: Optional[str] = None, hi: Optional[str] = None,
                 limit: Optional[int] = None, descending: bool = False) -> List[dict]:
        """rows in id order (the order of SQL Server), after an id, in [lo, hi)"""
        self.table_require(logical)
        cond, arg = [], []
        if after:
            cond.append('sk < ?' if descending else 'sk > ?')
            arg.append(guid_sort_key(after))
        if lo:
            cond.append('sk >= ?')
            arg.append(guid_sort_key(lo))
        if hi:
            cond.append('sk < ?')
            arg.append(guid_sort_key(hi))
        sql = f'SELECT data FROM "{self._t(logical)}"'
        if cond:
            sql += ' WHERE ' + ' AND '.join(cond)
        sql += ' ORDER BY sk DESC' if descending else ' ORDER BY sk'
        if limit:
            sql += f' LIMIT {int(limit)}'
        with self._lock:
            return [json.loads(row[0]) for row in self._conn.execute(sql, arg).fetchall()]

    def row_all(self, logical: str) -> List[dict]:
        return self.row_scan(logical)

    # ---------- writes

    def _value_check(self, table: dict, column: dict, value: Any, is_create: bool) -> Any:
        logical = column['logical']
        kind = column.get('type')
        if value is None:
            return None
        if kind == 'Uniqueidentifier':
            if not guid_is(value):
                raise LocalError(400, f'the value of {logical} is not a guid: {value}')
            return str(value).lower()
        if kind in ('String', 'Memo'):
            text = str(value)
            limit = column.get('maxLength')
            if limit and len(text) > int(limit):
                raise LocalError(400, f'A validation error occurred. The length of the \'{logical}\' attribute of the \'{table["logical"]}\' entity exceeded the maximum allowed length of \'{limit}\'.', '0x80044331')
            return text
        if kind in ('Integer', 'BigInt'):
            try:
                return int(value)
            except (TypeError, ValueError):
                raise LocalError(400, f'the value of {logical} is not an integer: {value}')
        if kind in ('Decimal', 'Double', 'Money'):
            try:
                return float(value)
            except (TypeError, ValueError):
                raise LocalError(400, f'the value of {logical} is not a number: {value}')
        if kind == 'Boolean':
            if not isinstance(value, bool):
                raise LocalError(400, f'the value of {logical} is not true or false: {value}')
            return value
        if kind in CHOICE_TYPE_SET:
            choice = self.index.choice_by_name.get(column.get('choice') or '')
            try:
                number = int(value)
            except (TypeError, ValueError):
                raise LocalError(400, f'the value of {logical} is not an option value: {value}')
            if choice and not any(int(option['value']) == number for option in choice.get('optionList') or []):
                raise LocalError(400, f'A validation error occurred. The value {number} of \'{logical}\' on record of type \'{table["logical"]}\' is outside the valid range.', '0x8004431a')
            return number
        if kind in LOOKUP_TYPE_SET:
            # a lookup is { table, id } or an id of its only target
            if isinstance(value, dict):
                target, rid = value.get('table'), value.get('id')
            else:
                target_list = column.get('targetList') or []
                target, rid = (target_list[0] if target_list else ''), value
            if target not in (column.get('targetList') or [target]):
                raise LocalError(400, f'{logical} cannot refer to the table {target}')
            if not guid_is(rid):
                raise LocalError(400, f'the lookup {logical} is not a guid: {rid}')
            if self.index.table(target) and self.row_get(target, rid) is None:
                raise LocalError(400, f'{target} With Id = {rid} Does Not Exist', '0x80040217')
            return str(rid).lower()
        return value

    def _values_check(self, table: dict, values: Dict[str, Any], is_create: bool) -> Dict[str, Any]:
        out = {}
        column_by = self.index.column_by_table.get(table['logical'], {})
        for logical, value in values.items():
            column = column_by.get(logical)
            if logical == 'overriddencreatedon' and is_create:
                out['createdon'] = value
                continue
            if not column:
                raise LocalError(400, f"An undeclared property '{logical}' which only has property annotations in the payload but no property value was found in the payload.", '0x80060888')
            if is_create and column.get('isValidForCreate') is False:
                raise LocalError(400, f'the column {logical} cannot be set on create', '0x80048d19')
            if not is_create and column.get('isValidForUpdate') is False:
                raise LocalError(400, f'the column {logical} cannot be set on update', '0x80048d19')
            out[logical] = self._value_check(table, column, value, is_create)
        return out

    def _required_check(self, table: dict, row: dict) -> None:
        for column in table.get('columnList') or []:
            if column.get('isRequired') and column['logical'] != table.get('primaryId') and column['logical'] not in SYSTEM_COLUMN_AUTO:
                value = row.get(column['logical'])
                if value is None or value == '':
                    raise LocalError(400, f'A record with the specified key values does not exist or required field missing: {column["logical"]} of {table["logical"]} is required', '0x80040220')

    def upsert(self, logical: str, rid: Optional[str], values: Dict[str, Any], mode: str = 'upsert') -> Tuple[str, bool]:
        """a row written: mode upsert (create or update by id), create (refused when it exists), update
        (refused when it does not). Answers the id and whether it was created."""
        table = self.table_require(logical)
        primary = table.get('primaryId')
        values = dict(values)
        if primary in values:
            given = values.pop(primary)
            rid = rid or given
        rid = str(rid).lower() if rid else None
        with self._lock:
            existing = self.row_get(logical, rid) if rid else None
            if existing is not None and mode == 'create':
                raise LocalError(409, f'Cannot insert duplicate key: {logical} {rid}', '0x80040237')
            if existing is None and mode == 'update':
                raise LocalError(404, f'{logical} With Id = {rid} Does Not Exist', '0x80040217')
            is_create = existing is None
            checked = self._values_check(table, values, is_create)
            now = time_now()
            if is_create:
                rid = str(rid or guid_new()).lower()
                if not guid_is(rid):
                    raise LocalError(400, f'the id is not a guid: {rid}')
                row = {primary: rid, 'createdon': now, 'modifiedon': now}
                row.update(checked)
                self._required_check(table, row)
                self._conn.execute(f'INSERT INTO "{self._t(logical)}" (id, sk, data) VALUES (?, ?, ?)',
                                   (rid, guid_sort_key(rid), json.dumps(row, ensure_ascii=False)))
            else:
                row = dict(existing)
                row.update(checked)
                row['modifiedon'] = now
                self._required_check(table, row)
                self._conn.execute(f'UPDATE "{self._t(logical)}" SET data = ? WHERE id = ?', (json.dumps(row, ensure_ascii=False), rid))
            return rid, is_create

    def delete(self, logical: str, rid: str) -> None:
        self.table_require(logical)
        with self._lock:
            found = self._conn.execute(f'DELETE FROM "{self._t(logical)}" WHERE id = ?', (str(rid).lower(),))
            if found.rowcount == 0:
                raise LocalError(404, f'{logical} With Id = {rid} Does Not Exist', '0x80040217')

    def relationship_of(self, table: str, navigation: str) -> Tuple[dict, int]:
        for rel in self.schema.get('relationshipManyToManyList') or []:
            if rel.get('table1') == table and rel.get('navigation1') == navigation:
                return rel, 1
            if rel.get('table2') == table and rel.get('navigation2') == navigation:
                return rel, 2
        raise LocalError(400, f'no many-to-many relationship {navigation} on {table}')

    def associate(self, table: str, rid: str, navigation: str, target_table: str, target_id: str) -> str:
        """an N:N association: a row of the intersect table holding both ids"""
        rel, side = self.relationship_of(table, navigation)
        if side == 1:
            id1, id2 = rid, target_id
        else:
            id1, id2 = target_id, rid
        if self.row_get(rel['table1'], id1) is None:
            raise LocalError(404, f'{rel["table1"]} With Id = {id1} Does Not Exist', '0x80040217')
        if self.row_get(rel['table2'], id2) is None:
            raise LocalError(404, f'{rel["table2"]} With Id = {id2} Does Not Exist', '0x80040217')
        intersect = self.table_require(rel['intersect'])
        with self._lock:
            for row in self.row_all(rel['intersect']):
                if row.get(rel['column1']) == str(id1).lower() and row.get(rel['column2']) == str(id2).lower():
                    raise LocalError(409, 'Cannot insert duplicate key.', '0x80040237')
            rid_new = guid_new()
            row = {intersect['primaryId']: rid_new, rel['column1']: str(id1).lower(), rel['column2']: str(id2).lower()}
            self._conn.execute(f'INSERT INTO "{self._t(rel["intersect"])}" (id, sk, data) VALUES (?, ?, ?)',
                               (rid_new, guid_sort_key(rid_new), json.dumps(row)))
            return rid_new

    def bulk_insert(self, logical: str, row_list: List[dict]) -> None:
        """rows put in as they are, unchecked: for seeding a database"""
        table = self.table_require(logical)
        primary = table['primaryId']
        with self._lock:
            self._conn.execute('BEGIN')
            for row in row_list:
                rid = str(row.get(primary) or guid_new()).lower()
                row = dict(row)
                row[primary] = rid
                self._conn.execute(f'INSERT OR REPLACE INTO "{self._t(logical)}" (id, sk, data) VALUES (?, ?, ?)',
                                   (rid, guid_sort_key(rid), json.dumps(row, ensure_ascii=False)))
            self._conn.execute('COMMIT')
