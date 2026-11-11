"""The steps of an execution (doc/dmt_impl_execution.md#the-steps), each a handler of the engine.

    check-connection   who the connection is (WhoAmI)
    check-schema       the tables and columns the plan names are still what the plan resolved
    extract            the rows of a source table, read by ranges of ids side by side (one task per
                       range), each range a keyset scan written as batch files; a checkpoint per batch
    idmap              a table found by columns: the target read, its rows matched with the source by key
    load               one task per batch file: each row through its operators to a write; refused rows
                       are dead letters with the reason
    fixup              after the loads: the columns that could not be written then (a lookup closing a
                       cycle, statecode / statuscode), by update

Every task is idempotent (dmt_impl_execution.md#idempotent-tasks): a task done again after an
interruption writes the same rows to the same ids.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from dmt.driver.base import DriverError
from dmt.execution.rowop import (DATA_FOLDER, DLQ_FOLDER, Resolver, batch_row_iter, idmap_file, match_key, result_file,
                                 result_row_list, row_op)
from dmt.plan.derive import plan_table
from dmt.plan.transform import RowError
from dmt.run.engine import RunContext, StepHandler, TaskContext, TaskFatal
from dmt.util.fileio import json_write_atomic, jsonl_write_atomic


def _plan(ctx: RunContext) -> dict:
    return ctx.shared['plan']


def _driver(ctx: RunContext, side: str):
    return ctx.shared['driverBySide'][side]


def _resolver(ctx: RunContext) -> Resolver:
    return ctx.shared_get('resolver', lambda: Resolver(ctx.dir))


def _step_result_list(ctx: RunContext, step_id: str) -> List[dict]:
    """the results of the tasks of a step done before, in the order of its tasks"""
    state = ctx.instance.state()
    return [task['result'] for task in state.task_list_of(step_id) if task['status'] == 'done' and task['result'] is not None]


def _batch_list_of(ctx: RunContext, extract_step: str) -> List[str]:
    out = []
    for result in _step_result_list(ctx, extract_step):
        out.extend(batch['name'] for batch in result.get('batchList') or [])
    return out


class CheckConnectionHandler(StepHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        driver = _driver(ctx.run, step['side'])
        try:
            who = driver.who_am_i()
        except DriverError as error:
            raise RuntimeError(f'the {step["side"]} database cannot be reached: {error.message}')
        return {'side': step['side'], 'who': who, 'connection': driver.connection.get('id')}


class CheckSchemaHandler(StepHandler):
    """what the plan resolved, against the metadata read now: the tables, the columns, the navigation"""

    def task_list(self, step, ctx):
        return [{'id': 'source'}, {'id': 'target'}]

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        plan = _plan(ctx.run)
        side = task['id']
        if (plan[side].get('schemaRead') or plan[side].get('snapshot') or {}).get('isFromSchema'):
            return {'side': side, 'isSkipped': True, 'note': 'planned without the schema of the database read: nothing to compare'}
        table_list = plan['tableList']
        wanted = sorted({table[side]['logical'] for table in table_list})
        if side == 'target':
            for table in table_list:
                rel = table.get('relationship') or {}
                for one in (rel.get('table1'), rel.get('table2')):
                    if one and one['logical'] not in wanted:
                        wanted.append(one['logical'])
        from dmt.schema.snapshot_format import SchemaIndex
        index = SchemaIndex(_driver(ctx.run, side).schema_read(table_filter=wanted))
        problem = []
        for table in table_list:
            ref = table[side]
            real = index.table(ref['logical'])
            if not real:
                problem.append(f'{ref["logical"]}: the table is gone')
                continue
            if real.get('entitySet') != ref.get('entitySet') or real.get('primaryId') != ref.get('primaryId'):
                problem.append(f'{ref["logical"]}: entity set or primary id changed')
            for column in table['columnList']:
                name = column['source'] if side == 'source' else column['target']
                if not name:
                    continue
                found = index.column(ref['logical'], name)
                if not found:
                    problem.append(f'{ref["logical"]}.{name}: the column is gone')
                elif side == 'target' and column.get('lookup') and column['lookup'].get('navigation') and table['match'] != 'pair' \
                        and found.get('navigation') and found.get('navigation') != column['lookup']['navigation'] \
                        and column['lookup']['navigation'] not in (found.get('navigationByTarget') or {}).values():
                    problem.append(f'{ref["logical"]}.{name}: the navigation property is {found.get("navigation")}, the plan has {column["lookup"]["navigation"]}')
        if problem:
            raise TaskFatal(f'the {side} schema is not what the plan was derived from: ' + '; '.join(problem[:20]) + ' — derive the plan again')
        return {'side': side, 'tableCount': len(wanted)}


class ExtractHandler(StepHandler):
    def task_list(self, step, ctx):
        count = int(_plan(ctx)['option'].get('extractPartitionCount') or 1)
        bound = _driver(ctx, 'source').partition_bound_list(count)
        return [{'id': f'p{index}', 'lo': bound[index], 'hi': bound[index + 1]} for index in range(len(bound) - 1)]

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        plan = _plan(ctx.run)
        driver = _driver(ctx.run, 'source')
        size = int(plan['option'].get('batchSize') or 500)
        folder = ctx.path(DATA_FOLDER, step['id'])
        checkpoint = ctx.checkpoint_last or {'batchList': [], 'lastId': None}
        batch_list = list(checkpoint.get('batchList') or [])
        last_id = checkpoint.get('lastId')
        pk = step['source']['primaryId']
        while True:
            ctx.cancel_check()
            page = driver.row_page(step['source'], step['columnList'], last_id, size, task.get('lo'), task.get('hi'))
            if not page:
                break
            name = f'{task["id"]}-b{len(batch_list) + 1:05d}'
            jsonl_write_atomic(os.path.join(folder, f'{name}.jsonl'), page)
            last_id = page[-1][pk]
            batch_list.append({'name': name, 'rowCount': len(page), 'firstId': page[0][pk], 'lastId': last_id})
            ctx.checkpoint({'batchList': batch_list, 'lastId': last_id})
            if len(page) < size:
                break
        return {'batchList': batch_list, 'rowCount': sum(batch['rowCount'] for batch in batch_list)}

    def step_finish(self, step, ctx, result_by_task):
        batch_list = [batch for result in result_by_task.values() for batch in result.get('batchList') or []]
        return {'rowCount': sum(batch['rowCount'] for batch in batch_list), 'batchCount': len(batch_list)}


class IdmapHandler(StepHandler):
    """source id -> target id for a table found by columns, from the keys of both sides"""

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        plan = _plan(ctx.run)
        table = plan_table(plan, step['table'])
        driver = _driver(ctx.run, 'target')
        target_column = [{'logical': one['target']} for one in table['matchColumnList']]
        target_by_key: Dict[tuple, str] = {}
        duplicate = []
        last = None
        pk = table['target']['primaryId']
        while True:
            ctx.cancel_check()
            page = driver.row_page(table['target'], target_column, last, 5000)
            for row in page:
                key = match_key(table, row, 'target')
                if key is None:
                    continue
                if key in target_by_key:
                    duplicate.append({'key': list(key), 'id': row[pk]})
                    continue
                target_by_key[key] = str(row[pk]).lower()
            if len(page) < 5000:
                break
            last = page[-1][pk]
        id_map, missing = {}, []
        source_pk = table['source']['primaryId']
        for batch in _batch_list_of(ctx.run, table['extractStep']):
            for row in batch_row_iter(ctx.run.dir, table['extractStep'], batch):
                try:
                    key = match_key(table, row, 'source')
                except RowError as error:
                    missing.append({'sourceId': row.get(source_pk), 'reason': str(error)})
                    continue
                found = target_by_key.get(key) if key else None
                if found:
                    id_map[str(row[source_pk]).lower()] = found
                else:
                    missing.append({'sourceId': row.get(source_pk), 'key': list(key) if key else None, 'reason': 'no row of the target has the key'})
        json_write_atomic(idmap_file(ctx.run.dir, table['key']), {'table': table['key'], 'map': id_map, 'missing': missing, 'duplicate': duplicate})
        return {'mapped': len(id_map), 'missing': len(missing), 'duplicate': len(duplicate)}

    def step_finish(self, step, ctx, result_by_task):
        return dict(next(iter(result_by_task.values()), {}))


class LoadHandler(StepHandler):
    def task_list(self, step, ctx):
        table = plan_table(_plan(ctx), step['table'])
        return [{'id': batch} for batch in _batch_list_of(ctx, table['extractStep'])]

    def task_concurrency(self, step):
        # a table found by columns creates what it does not find: one batch at a time, so a key is
        # never created twice by two batches looking at once
        return 1 if step.get('write') == 'create-missing' else 0

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        plan = _plan(ctx.run)
        table = plan_table(plan, step['table'])
        driver = _driver(ctx.run, 'target')
        resolver = _resolver(ctx.run)
        source_pk = table['source']['primaryId']
        op_list, owner, out = [], [], []
        for row in batch_row_iter(ctx.run.dir, table['extractStep'], task['id']):
            source_id = row.get(source_pk)
            try:
                target_id = None
                if table['write'] == 'create-missing':
                    target_id = self._find_by_key(driver, table, row)
                op = row_op(table, row, resolver, 'load', target_id)
            except RowError as error:
                out.append({'sourceId': source_id, 'ok': False, 'isRowError': True, 'error': str(error)})
                continue
            op_list.append(op)
            owner.append((len(out), source_id))
            out.append(None)
        ctx.cancel_check()
        result_list = driver.write(op_list) if op_list else []
        for (index, source_id), op, result in zip(owner, op_list, result_list):
            record = {'sourceId': source_id, 'targetId': result.get('id') or op.get('id'), 'ok': result['ok'], 'status': result.get('status')}
            if result.get('isExisting'):
                record['isExisting'] = True
            if not result['ok']:
                record.update({'error': result.get('error'), 'code': result.get('code'), 'isTransient': result.get('isTransient')})
            out[index] = record
        jsonl_write_atomic(result_file(ctx.run.dir, step['id'], task['id']), out)
        success = sum(1 for one in out if one['ok'])
        return {'batch': task['id'], 'rowCount': len(out), 'success': success, 'dlq': len(out) - success,
                'existing': sum(1 for one in out if one.get('isExisting'))}

    @staticmethod
    def _find_by_key(driver, table: dict, row: dict) -> Optional[str]:
        key = match_key(table, row, 'source')
        if key is None:
            raise RowError('the columns finding the row are empty')
        where = {one['target']: value for one, value in zip(table['matchColumnList'], key)}
        found = driver.row_find(table['target'], where, [{'logical': name} for name in where])
        return str(found[0][table['target']['primaryId']]).lower() if found else None

    def step_finish(self, step, ctx, result_by_task):
        dlq = []
        for batch in result_by_task:
            for row in result_row_list(ctx.dir, step['id'], batch):
                if not row['ok']:
                    dlq.append({**row, 'batch': batch})
        jsonl_write_atomic(os.path.join(ctx.dir, DLQ_FOLDER, f'{step["id"]}.jsonl'), dlq)
        row_count = sum(result.get('rowCount', 0) for result in result_by_task.values())
        success = sum(result.get('success', 0) for result in result_by_task.values())
        return {'rowCount': row_count, 'success': success, 'dlq': row_count - success, 'batchCount': len(result_by_task)}


class FixupHandler(StepHandler):
    def task_list(self, step, ctx):
        table = plan_table(_plan(ctx), step['table'])
        return [{'id': batch} for batch in _batch_list_of(ctx, table['extractStep'])]

    def task_run(self, step, task, ctx: TaskContext) -> dict:
        plan = _plan(ctx.run)
        table = plan_table(plan, step['table'])
        driver = _driver(ctx.run, 'target')
        resolver = _resolver(ctx.run)
        target_by_source = {str(one['sourceId']).lower(): one.get('targetId') for one in result_row_list(ctx.run.dir, table['loadStep'], task['id']) if one['ok']}
        op_list, owner, out = [], [], []
        for row in batch_row_iter(ctx.run.dir, table['extractStep'], task['id']):
            source_id = str(row.get(table['source']['primaryId'])).lower()
            target_id = target_by_source.get(source_id)
            if not target_id:
                continue
            try:
                op = row_op(table, row, resolver, 'fixup', target_id)
            except RowError as error:
                out.append({'sourceId': source_id, 'ok': False, 'isRowError': True, 'error': str(error)})
                continue
            if op is None:
                continue
            op_list.append(op)
            owner.append(source_id)
        ctx.cancel_check()
        for source_id, op, result in zip(owner, op_list, driver.write(op_list) if op_list else []):
            record = {'sourceId': source_id, 'targetId': op['id'], 'ok': result['ok'], 'status': result.get('status')}
            if not result['ok']:
                record.update({'error': result.get('error'), 'code': result.get('code')})
            out.append(record)
        jsonl_write_atomic(result_file(ctx.run.dir, step['id'], task['id']), out)
        success = sum(1 for one in out if one['ok'])
        return {'batch': task['id'], 'rowCount': len(out), 'success': success, 'dlq': len(out) - success}

    def step_finish(self, step, ctx, result_by_task):
        return LoadHandler.step_finish(self, step, ctx, result_by_task)


HANDLER_BY_KIND = {
    'check-connection': CheckConnectionHandler(),
    'check-schema': CheckSchemaHandler(),
    'extract': ExtractHandler(),
    'idmap': IdmapHandler(),
    'load': LoadHandler(),
    'fixup': FixupHandler(),
}
