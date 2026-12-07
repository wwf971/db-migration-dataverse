"""The interface every method of reaching a database implements (doc/dmt_impl_connection.md#drivers).

The layers above never see a url, an OData query or a sqlite row: they speak of tables (by the
plan's resolved names), rows (values by logical name, a lookup by the id it refers to) and writes.
A driver handles its own transport: the requests in flight at once (the connection's
maxConcurrency), retrying what fails for a reason that passes (429 with Retry-After, 5xx, the
network), batching writes. A new method (SQL Server's filtered views, the SOAP organization service,
the TDS endpoint) is a new driver, registered by its name; nothing above changes.

    table   { logical, entitySet, primaryId }
    column  { logical, isLookup?, isNameWanted? }      what a read selects. isNameWanted (a lookup): the row
                                                       also carries '{logical}@name', the primary name of the
                                                       record it refers to, as the database shows it
    write   { op: upsert | create | update, table, id?, values: { logical: value },
              lookups: { logical: { table, entitySet, navigation, id } } }
            { op: associate, table, id, navigation, target: table, targetId }
    result  { ok, id?, status, code?, error?, isTransient, isExisting? }

Beside the reads by table, a driver answers a whole FetchXML query page by page (fetch_page: rows of
keys the query names itself, dmt/driver/fetchxml.py): what a person asks of a database directly.
"""
from __future__ import annotations

import random
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from dmt.util.ids import guid_partition_bound_list


class DriverError(Exception):
    def __init__(self, message: str, status: int = 0, code: str = '', is_transient: bool = False):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.is_transient = is_transient


# a result of Dataverse that means "it is there already": a second association, a create of an id
# that exists. A write run again after an interruption meets these, and they are its success
CODE_DUPLICATE_SET = {'0x80040237', '0x80060892'}


class DriverStat:
    """what a driver did, for the logs of an execution: requests, throttling, retries"""

    def __init__(self):
        self._lock = threading.Lock()
        self.value = {'request': 0, 'throttled': 0, 'retried': 0, 'failed': 0, 'rowRead': 0, 'rowWritten': 0, 'waitSec': 0.0}

    def add(self, key: str, amount: float = 1) -> None:
        with self._lock:
            self.value[key] = self.value.get(key, 0) + amount

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self.value)


class Driver:
    method = ''

    def __init__(self, connection: dict, secret_get: Callable[[str], Optional[str]]):
        self.connection = connection
        self.option = connection.get('option') or {}
        self.secret_get = secret_get
        self.stat = DriverStat()
        self.concurrency = threading.BoundedSemaphore(max(1, int(self.option.get('maxConcurrency', 8))))

    # ---------- what a driver implements
    def who_am_i(self) -> dict:
        raise NotImplementedError

    def schema_read(self, table_filter: Optional[List[str]] = None, progress: Optional[Callable[[str], None]] = None) -> dict:
        raise NotImplementedError

    def table_name_list(self) -> List[dict]:
        """the names of every table, without their columns: [{ logical, name, entitySet, primaryId,
        isIntersect, isCustom }], by logical name. One request where the method has one; this one
        reads the whole schema"""
        return [{key: table.get(key) for key in ('logical', 'name', 'entitySet', 'primaryId', 'isIntersect', 'isCustom')}
                for table in self.schema_read().get('tableList') or []]

    def choice_global_list(self) -> List[dict]:
        """the global option sets with their options: [{ name, displayName, isGlobal: True,
        optionList: [{ value, label }] }], by name"""
        return [choice for choice in self.schema_read().get('choiceList') or [] if choice.get('isGlobal')]

    def choice_all_list(self, progress: Optional[Callable[[str], None]] = None) -> List[dict]:
        """All global and local option sets, including unused global sets, each with usageList:
        [{ table, tableDisplayName, column, columnDisplayName }], the columns using it"""
        schema = self.schema_read(progress=progress)
        choices = {(bool(one.get('isGlobal')), one['name']): one for one in schema.get('choiceList') or []}
        for one in self.choice_global_list():
            choices[(True, one['name'])] = one
        usage_by_name: Dict[str, List[dict]] = {}
        for table in schema.get('tableList') or []:
            for column in table.get('columnList') or []:
                if column.get('choice'):
                    usage_by_name.setdefault(column['choice'], []).append({
                        'table': table['logical'], 'tableDisplayName': table.get('name') or '',
                        'column': column['logical'], 'columnDisplayName': column.get('name') or ''})
        out = [{**one, 'usageList': sorted(usage_by_name.get(one['name'], []), key=lambda use: (use['table'], use['column']))}
               for one in choices.values()]
        return sorted(out, key=lambda one: (not one.get('isGlobal'), one['name']))

    def count(self, table: dict) -> int:
        raise NotImplementedError

    def row_page(self, table: dict, column_list: List[dict], after: Optional[str], page_size: int,
                 lo: Optional[str] = None, hi: Optional[str] = None) -> List[dict]:
        """rows ordered by the primary id as the database orders it, after an id, within [lo, hi)"""
        raise NotImplementedError

    def row_get(self, table: dict, rid: str, column_list: List[dict]) -> Optional[dict]:
        raise NotImplementedError

    def row_find(self, table: dict, where: Dict[str, Any], column_list: List[dict]) -> List[dict]:
        raise NotImplementedError

    def row_get_many(self, table: dict, rid_list: List[str], column_list: List[dict]) -> Dict[str, dict]:
        """rows by their ids, { id: row } (lowercased ids); what is not found is absent. A driver may
        read them in groups; this one reads them one by one"""
        out = {}
        for rid in rid_list:
            row = self.row_get(table, rid, column_list)
            if row:
                out[str(rid).lower()] = row
        return out

    def fetch_page(self, fetch_xml: str, page: int = 1, page_size: int = 500, cookie: Optional[str] = None) -> dict:
        """one page of the rows a FetchXML query answers (dmt/driver/fetchxml.py): { rowList: [{ value,
        text }], isMore, cookie }. A query with top answers its rows at once, whatever the page.
        cookie: what the page before answered, given back as it is"""
        raise DriverError(f'the method {self.method or "of this connection"} reads no FetchXML query', status=400)

    def write(self, op_list: List[dict]) -> List[dict]:
        raise NotImplementedError

    def close(self) -> None:
        pass

    # ---------- shared
    @staticmethod
    def partition_bound_list(count: int) -> list:
        return guid_partition_bound_list(count)

    def retry_run(self, attempt_fn: Callable[[], Any]) -> Any:
        """runs a request, again while it fails for a reason that passes, at most retryMax times"""
        retry_max = max(1, int(self.option.get('retryMax', 4)))
        attempt = 0
        while True:
            attempt += 1
            try:
                return attempt_fn()
            except DriverError as error:
                if not error.is_transient or attempt >= retry_max:
                    self.stat.add('failed')
                    raise
                wait = getattr(error, 'retry_after', None)
                if wait is None:
                    wait = min(30.0, 0.5 * (2 ** (attempt - 1))) * (0.75 + random.random() * 0.5)
                self.stat.add('retried')
                self.stat.add('waitSec', wait)
                time.sleep(wait)


def lookup_name_key(logical: str) -> str:
    """the key under which a row carries the name of what a lookup refers to (column isNameWanted)"""
    return f'{logical}@name'


def result_ok(rid: Optional[str] = None, status: int = 204, is_existing: bool = False) -> dict:
    out = {'ok': True, 'id': rid, 'status': status, 'isTransient': False}
    if is_existing:
        out['isExisting'] = True
    return out


def result_error(error: DriverError) -> dict:
    return {'ok': False, 'status': error.status, 'code': error.code, 'error': error.message, 'isTransient': error.is_transient}
