"""From a row of the source to a write of the target, as the plan says (doc/dmt_impl_execution.md#a-row).
Shared by the load, the fixup and the verification, which computes again what the load wrote."""
from __future__ import annotations

import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from dmt.plan.transform import RowError, step_list_apply
from dmt.util.fileio import json_read, jsonl_iter

DATA_FOLDER = 'data'
RESULT_FOLDER = 'result'
IDMAP_FOLDER = 'idmap'
DLQ_FOLDER = 'dlq'


def safe_name(text: str) -> str:
    return ''.join(ch if ch.isalnum() or ch in '._-' else '_' for ch in str(text))


def idmap_file(folder: str, table_key: str) -> str:
    return os.path.join(folder, IDMAP_FOLDER, f'{safe_name(table_key)}.json')


class Resolver:
    """the target id of a lookup: the same id, or through the id map of the table it refers to"""

    def __init__(self, execution_dir: str):
        self.dir = execution_dir
        self._map: Dict[str, Dict[str, str]] = {}
        self._lock = threading.Lock()

    def idmap(self, table_key: str) -> Dict[str, str]:
        with self._lock:
            if table_key not in self._map:
                data = json_read(idmap_file(self.dir, table_key), None)
                if data is None:
                    raise RuntimeError(f'the id map of {table_key} is not made yet')
                self._map[table_key] = data.get('map') or {}
            return self._map[table_key]

    def lookup(self, column: dict, value: Any) -> Optional[str]:
        if value is None or value == '':
            return None
        lookup = column['lookup']
        strategy = lookup.get('strategy')
        if strategy == 'idmap':
            found = self.idmap(lookup['table']).get(str(value).lower())
            if found is None:
                if lookup.get('onMissing') == 'null':
                    return None
                raise RowError(f'{column["target"]}: {value} has no counterpart in the target ({lookup["targetTable"]})')
            return found
        if strategy == 'error':
            raise RowError(f'{column["target"]}: the plan could not resolve the lookup')
        return str(value).lower()


def column_value(column: dict, row: dict) -> Any:
    """the value of a target column from a source row: read, through the operators (RowError refuses)"""
    if column.get('kind') == 'default':
        value = column.get('value')
    else:
        value = row.get(column['source']) if column.get('source') else None
    return step_list_apply(value, column.get('stepList') or [], row)


def match_key(table: dict, row: dict, side: str) -> Optional[Tuple]:
    """the key finding a row of a table matched by columns: the source columns through their operators,
    or the target columns as they are; lowercased texts, so DOMAIN\\user and its UPN compare"""
    part = []
    for one in table.get('matchColumnList') or []:
        if side == 'source':
            value = step_list_apply(row.get(one['source']), one.get('stepList') or [], row)
        else:
            value = row.get(one['target'])
        if value is None or value == '':
            return None
        part.append(str(value).strip().lower())
    return tuple(part)


def row_op(table: dict, row: dict, resolver: Resolver, phase: str = 'load', target_id: Optional[str] = None) -> Optional[dict]:
    """the write of one source row, or None when the phase has nothing to write for it"""
    source_id = row.get(table['source']['primaryId'])
    if table['match'] == 'pair':
        rel = table.get('relationship') or {}
        id_by_column = {}
        for column in table['columnList']:
            if column.get('lookup'):
                id_by_column[column['target']] = resolver.lookup(column, column_value(column, row))
        id1, id2 = id_by_column.get(rel.get('column1')), id_by_column.get(rel.get('column2'))
        if not id1 or not id2:
            raise RowError(f'an association needs both ids: {rel.get("column1")}={id1}, {rel.get("column2")}={id2}')
        return {'op': 'associate', 'table': rel['table1'], 'id': id1, 'navigation': rel['navigation1'], 'target': rel['table2'], 'targetId': id2}
    values, lookups = {}, {}
    for column in table['columnList']:
        if column.get('phase', 'load') != phase:
            continue
        if column['target'] == table['target']['primaryId']:
            continue
        value = column_value(column, row)
        if column.get('lookup'):
            found = resolver.lookup(column, value)
            if found:
                lookups[column['target']] = {'table': column['lookup']['targetTable'], 'entitySet': column['lookup']['entitySet'],
                                             'navigation': column['lookup'].get('navigation'), 'id': found}
            continue
        values[column['target']] = value
    if phase == 'load':
        if table['write'] == 'upsert':
            rid = _primary_value(table, row) or source_id
            return {'op': 'upsert', 'table': table['target'], 'id': str(rid).lower(), 'values': values, 'lookups': lookups}
        return {'op': 'create' if not target_id else 'update', 'table': table['target'], 'id': target_id, 'values': values, 'lookups': lookups}
    if not values and not lookups:
        return None
    return {'op': 'update', 'table': table['target'], 'id': target_id, 'values': values, 'lookups': lookups}


def _primary_value(table: dict, row: dict) -> Optional[str]:
    """the id a row of a table loaded by id gets: the column mapped to the primary id"""
    for column in table['columnList']:
        if column['target'] == table['target']['primaryId']:
            value = column_value(column, row)
            return str(value) if value else None
    return None


def batch_row_iter(execution_dir: str, extract_step: str, batch: str):
    return jsonl_iter(os.path.join(execution_dir, DATA_FOLDER, extract_step, f'{batch}.jsonl'))


def result_file(execution_dir: str, step_id: str, batch: str) -> str:
    return os.path.join(execution_dir, RESULT_FOLDER, step_id, f'{batch}.jsonl')


def result_row_list(execution_dir: str, step_id: str, batch: str) -> List[dict]:
    return list(jsonl_iter(result_file(execution_dir, step_id, batch)))
