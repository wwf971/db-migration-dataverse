"""The method `local`: a local database (dmt/local/store.py) opened in the process. Its url is the
folder of the database (or file:///folder)."""
from __future__ import annotations

import os
import threading
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse, unquote

from dmt.driver.base import CODE_DUPLICATE_SET, Driver, DriverError, lookup_name_key, result_error, result_ok
from dmt.local.store import LocalDataverse, LocalError

_store_by_folder: Dict[str, LocalDataverse] = {}
_store_lock = threading.Lock()


def local_folder_of(url: str) -> str:
    if url.startswith('file://'):
        return os.path.abspath(unquote(urlparse(url).path))
    return os.path.abspath(os.path.expanduser(url))


def local_store_open(folder: str) -> LocalDataverse:
    """one store per folder in a process, shared by the threads of an execution"""
    folder = os.path.abspath(folder)
    with _store_lock:
        store = _store_by_folder.get(folder)
        if store is None:
            store = LocalDataverse(folder)
            _store_by_folder[folder] = store
        return store


def local_store_forget(folder: str) -> None:
    with _store_lock:
        store = _store_by_folder.pop(os.path.abspath(folder), None)
    if store:
        store.close()


def _error_of(error: LocalError) -> DriverError:
    return DriverError(error.message, status=error.status, code=error.code, is_transient=False)


class LocalDriver(Driver):
    method = 'local'

    def __init__(self, connection: dict, secret_get, secret_set=None):
        super().__init__(connection, secret_get)
        url = str(connection.get('url') or '')
        if not url:
            raise DriverError('a local connection names the folder of its database as its url', status=400)
        try:
            self.store = local_store_open(local_folder_of(url))
        except LocalError as error:
            raise _error_of(error)

    def who_am_i(self) -> dict:
        info = self.store.info()
        return {'userId': info.get('userId'), 'organizationId': info.get('organizationId'), 'version': info.get('version'),
                'method': self.method, 'url': self.store.folder}

    def schema_read(self, table_filter=None, progress=None) -> dict:
        schema = dict(self.store.schema)
        if table_filter:
            wanted = set(table_filter)
            schema['tableList'] = [table for table in schema.get('tableList') or [] if table['logical'] in wanted]
        return schema

    def table_name_list(self) -> List[dict]:
        return sorted(({key: table.get(key) for key in ('logical', 'name', 'entitySet', 'primaryId', 'isIntersect', 'isCustom')}
                       for table in self.store.schema.get('tableList') or []), key=lambda one: one['logical'])

    def choice_global_list(self) -> List[dict]:
        return sorted((dict(choice) for choice in self.store.schema.get('choiceList') or [] if choice.get('isGlobal')), key=lambda one: one['name'])

    def count(self, table: dict) -> int:
        with self.concurrency:
            self.stat.add('request')
            return self.store.count(table['logical'])

    def _project(self, row: dict, column_list: List[dict], primary: str, table: Optional[dict] = None) -> dict:
        if not column_list:
            return dict(row)
        out = {primary: row.get(primary)}
        for column in column_list:
            out[column['logical']] = row.get(column['logical'])
            if column.get('isNameWanted') and table:
                out[lookup_name_key(column['logical'])] = self._lookup_name(table, column['logical'], row.get(column['logical']))
        return out

    def _lookup_name(self, table: dict, logical: str, rid) -> Optional[str]:
        """the primary name of the record a lookup refers to: looked for in each table it may refer to"""
        if not rid:
            return None
        column = self.store.index.column(table['logical'], logical) or {}
        for target in column.get('targetList') or []:
            target_table = self.store.index.table(target)
            if not target_table or not target_table.get('primaryName'):
                continue
            found = self.store.row_get(target, rid)
            if found is not None:
                return found.get(target_table['primaryName'])
        return None

    def row_page(self, table, column_list, after, page_size, lo=None, hi=None) -> List[dict]:
        with self.concurrency:
            self.stat.add('request')
            try:
                row_list = self.store.row_scan(table['logical'], after=after, lo=lo, hi=hi, limit=page_size)
            except LocalError as error:
                raise _error_of(error)
        self.stat.add('rowRead', len(row_list))
        return [self._project(row, column_list, table['primaryId'], table) for row in row_list]

    def row_get(self, table, rid, column_list) -> Optional[dict]:
        with self.concurrency:
            self.stat.add('request')
            row = self.store.row_get(table['logical'], rid)
        return self._project(row, column_list, table['primaryId'], table) if row else None

    def row_find(self, table, where: Dict[str, Any], column_list) -> List[dict]:
        with self.concurrency:
            self.stat.add('request')
            out = []
            for row in self.store.row_all(table['logical']):
                if all(_equal(row.get(key), value) for key, value in where.items()):
                    out.append(self._project(row, column_list, table['primaryId'], table))
            return out

    def fetch_page(self, fetch_xml: str, page: int = 1, page_size: int = 500, cookie=None) -> dict:
        from dmt.driver.fetchxml import fetch_paged
        from dmt.local.fetchxml import fetch_run
        with self.concurrency:
            self.stat.add('request')
            try:
                found = fetch_run(self.store, fetch_paged(fetch_xml, page, page_size))
            except LocalError as error:
                raise _error_of(error)
        self.stat.add('rowRead', len(found['rowList']))
        return {'rowList': found['rowList'], 'isMore': found['isMore'], 'cookie': None}

    def write(self, op_list: List[dict]) -> List[dict]:
        result_list = []
        for op in op_list:
            with self.concurrency:
                self.stat.add('request')
                result_list.append(self._write_one(op))
        self.stat.add('rowWritten', sum(1 for result in result_list if result['ok']))
        return result_list

    def _write_one(self, op: dict) -> dict:
        try:
            kind = op['op']
            table = op['table']
            if kind == 'associate':
                self.store.associate(table['logical'], op['id'], op['navigation'], op['target']['logical'], op['targetId'])
                return result_ok(None)
            values = dict(op.get('values') or {})
            for logical, lookup in (op.get('lookups') or {}).items():
                values[logical] = {'table': lookup['table'], 'id': lookup['id']}
            rid, is_created = self.store.upsert(table['logical'], op.get('id'), values, mode=kind)
            return result_ok(rid, status=201 if is_created else 204)
        except LocalError as error:
            if error.code in CODE_DUPLICATE_SET:
                return result_ok(op.get('id'), status=204, is_existing=True)
            return result_error(_error_of(error))


def _equal(stored: Any, wanted: Any) -> bool:
    if isinstance(stored, str) and isinstance(wanted, str):
        return stored.lower() == wanted.lower()
    return stored == wanted
