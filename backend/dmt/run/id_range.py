"""Ranges of ids (doc/dmt_core_mig_plan.md#batches, doc/chk_impl.md#batches): a table worked a part at a
time, each part the rows whose id lies in [lo, hi) in the order the database keeps ids
(dmt/util/ids.py guid_sort_key), read by a keyset scan (Driver.row_page(table, columns, after, pageSize, lo, hi)).

    range   { index, count, lo, hi, rowCount? }     lo, hi: an id, or None for no bound; count: how many ranges

Two ways of cutting a table, the ranges of both covering every id once:

    range_list_fixed   bounds decided without reading a row: the ids divided evenly by their first
                       digits. What a migration plan freezes when it is derived
    range_list_scan    bounds read from the table when it is about to be worked: its ids scanned once
                       (the id alone, a large page), a range every batchSize rows. Every range but
                       the last holds exactly batchSize rows, however the ids are spread
"""
from __future__ import annotations

from typing import Callable, List, Optional

from dmt.util.ids import guid_partition_bound_list

SCAN_PAGE_SIZE = 5000


def range_list_fixed(count: int) -> List[dict]:
    bound = guid_partition_bound_list(count)
    return [{'index': index, 'count': count, 'lo': bound[index], 'hi': bound[index + 1]} for index in range(count)]


def range_list_scan(page_read: Callable[[Optional[str], int], List[dict]], primary_id: str, batch_size: int,
                    cancel_check: Optional[Callable[[], None]] = None, page_size: int = SCAN_PAGE_SIZE) -> dict:
    """{ rowCount, rangeList }. page_read(after, pageSize): the next rows in the order of their ids,
    after an id (the id alone is read of each). The first range has no lower bound and the last no
    upper one, so a row made after the scan still falls into one range"""
    batch_size = max(1, int(batch_size or 1))
    lo_list: List[Optional[str]] = [None]
    count_list: List[int] = [0]
    total = 0
    after = None
    while True:
        if cancel_check:
            cancel_check()
        page = page_read(after, page_size)
        for row in page:
            if count_list[-1] >= batch_size:
                lo_list.append(str(row[primary_id]).lower())
                count_list.append(0)
            count_list[-1] += 1
            total += 1
        if len(page) < page_size:
            break
        after = page[-1][primary_id]
    count = len(lo_list)
    return {'rowCount': total,
            'rangeList': [{'index': index, 'count': count, 'lo': lo_list[index], 'hi': lo_list[index + 1] if index + 1 < count else None, 'rowCount': count_list[index]}
                          for index in range(count)]}
