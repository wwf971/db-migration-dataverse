"""Several connections of one database worked through as one (doc/dmt_impl_connection.md#connection-pools).

A DriverPool is a driver: what works with a driver works with a pool, and knows nothing of it. Each
thread asking it for something is given one of its drivers the first time, in turn, and keeps it: a
worker of an engine is a thread, so each worker works as one account, and the limits a database
puts on an account are met by each of them apart.
"""
from __future__ import annotations

import threading
from typing import List

from dmt.driver.base import Driver, DriverStat


class _StatSum:
    def __init__(self, driver_list: List[Driver]):
        self.driver_list = driver_list

    def snapshot(self) -> dict:
        out: dict = {}
        for driver in self.driver_list:
            for key, value in driver.stat.snapshot().items():
                out[key] = out.get(key, 0) + value
        return out


class DriverPool(Driver):
    def __init__(self, driver_list: List[Driver], worker_per_connection: int = 1, pool: dict = None):
        if not driver_list:
            raise ValueError('a pool of no connection')
        self.driver_list = driver_list
        self.pool = pool or {}
        self.method = driver_list[0].method
        self.connection = driver_list[0].connection
        self.option = driver_list[0].option
        self.worker_count = len(driver_list) * max(1, int(worker_per_connection))
        self.stat = _StatSum(driver_list)
        self._local = threading.local()
        self._lock = threading.Lock()
        self._next = 0

    def member(self) -> Driver:
        """the driver of the thread asking: the next in turn the first time, the same from then on"""
        driver = getattr(self._local, 'driver', None)
        if driver is None:
            with self._lock:
                driver = self.driver_list[self._next % len(self.driver_list)]
                self._next += 1
            self._local.driver = driver
        return driver

    def who_am_i(self) -> dict:
        return self.member().who_am_i()

    def schema_read(self, table_filter=None, progress=None) -> dict:
        return self.member().schema_read(table_filter, progress)

    def count(self, table):
        return self.member().count(table)

    def row_page(self, table, column_list, after, page_size, lo=None, hi=None):
        return self.member().row_page(table, column_list, after, page_size, lo, hi)

    def row_get(self, table, rid, column_list):
        return self.member().row_get(table, rid, column_list)

    def row_find(self, table, where, column_list):
        return self.member().row_find(table, where, column_list)

    def row_get_many(self, table, rid_list, column_list):
        return self.member().row_get_many(table, rid_list, column_list)

    def fetch_page(self, fetch_xml, page=1, page_size=500, cookie=None):
        return self.member().fetch_page(fetch_xml, page, page_size, cookie)

    def write(self, op_list):
        return self.member().write(op_list)

    def close(self) -> None:
        for driver in self.driver_list:
            driver.close()
