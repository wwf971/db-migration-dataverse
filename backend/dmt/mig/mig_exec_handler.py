"""The actions of a migration plan as steps of the engine (doc/dmt_core_mig_plan.md#actions): one step
per action, one task per step, so the engine's concurrency is the number of actions at once.

    check-connection   the first connection of a side answers (WhoAmI)
    check-account      every account bound to a side answers, as whom (done again by every run)
    check-schema       the tables and columns the plan names are still what the database has
    check-target       how many records a target table holds already
    manual             waits until a person says it is done (manual/{action}.json of the run folder)
    idmap-build        the id map of a table found by key: idmap/{table}.json
    batch-migrate      the records of one range of ids, a page at a time: read → convert → the target
                       asked for the same ids → same | conflict (never overwritten) | created | failed
    batch-fixup        the columns of phase fixup of the records its batch created, by update
    batch-associate    the rows of an intersect table, as associations
    count-compare      the records read against their outcomes

A batch writes the outcome of every record (outcome/{action}.jsonl) before its checkpoint
{ lastId, count, outcomeSize }; resumed, it goes on after lastId, and the records of a page done but
not checkpointed are found again and keep the outcome they had (doc/dmt_core_mig_exec.md#a-record).
"""
from __future__ import annotations

import datetime
import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from dmt.driver.base import DriverError
from dmt.mig.transform import RowError, step_list_apply
from dmt.run.engine import Cancelled, RunContext, StepHandler, TaskContext, TaskFatal
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET
from dmt.util.fileio import json_read, json_write_atomic

OUTCOME_FOLDER = 'outcome'
IDMAP_FOLDER = 'idmap'
MANUAL_FOLDER = 'manual'
OUTCOME_LIST = ['created', 'same', 'conflict', 'failed']


# ---------- what the actions share

def plan_of(ctx) -> dict:
    run = ctx.run if isinstance(ctx, TaskContext) else ctx
    return run.shared['plan']


def table_of(ctx, key: str) -> dict:
    return plan_of(ctx)['table'][key]


def driver_of(ctx, side: str):
    run = ctx.run if isinstance(ctx, TaskContext) else ctx
    return run.shared['driverBySide'][side]


def outcome_file(folder: str, action_id: str) -> str:
    return os.path.join(folder, OUTCOME_FOLDER, f'{action_id}.jsonl')


def idmap_file(folder: str, table_key: str) -> str:
    return os.path.join(folder, IDMAP_FOLDER, f'{table_key}.json')


def manual_file(folder: str, action_id: str) -> str:
    return os.path.join(folder, MANUAL_FOLDER, f'{action_id}.json')


def _count_empty() -> Dict[str, int]:
    return {one: 0 for one in OUTCOME_LIST}


def outcome_read(folder: str, action_id: str, size: Optional[int] = None) -> List[dict]:
    file = outcome_file(folder, action_id)
    if not os.path.isfile(file):
        return []
    out = []
    with open(file, 'r', encoding='utf-8') as f:
        text = f.read() if size is None else f.read(size)
    for line in text.split('\n'):
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


class OutcomeLog:
    """the outcomes of one action, appended a page at a time; resumed, what was written after the last
    checkpoint is read (its records keep their outcome when done again) and cut off"""

    def __init__(self, folder: str, action_id: str, size: int):
        self.file = outcome_file(folder, action_id)
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        self.before: Dict[str, dict] = {}
        if os.path.isfile(self.file):
            with open(self.file, 'rb') as f:
                f.seek(size)
                rest = f.read().decode('utf-8', errors='replace')
            for line in rest.split('\n'):
                try:
                    one = json.loads(line) if line.strip() else None
                except ValueError:
                    one = None
                if one and one.get('id'):
                    self.before[str(one['id']).lower()] = one
            with open(self.file, 'r+b') as f:
                f.truncate(size)
        self.size = size

    def earlier(self, rid: str, outcome: dict) -> dict:
        """a record done again: created by the attempt that died, it is still created"""
        found = self.before.get(str(rid).lower())
        if found and found.get('outcome') == 'created' and outcome.get('outcome') == 'same':
            return found
        return outcome

    def append(self, outcome_list: List[dict]) -> None:
        if not outcome_list:
            return
        text = ''.join(json.dumps(one, ensure_ascii=False, default=str) + '\n' for one in outcome_list)
        with open(self.file, 'a', encoding='utf-8') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        self.size = os.path.getsize(self.file)


class Resolver:
    """the target id of what a lookup refers to: the same id, or through the id map of a table found by key"""

    def __init__(self, folder: str):
        self.folder = folder
        self._idmap: Dict[str, Dict[str, str]] = {}

    def idmap(self, table_key: str) -> Dict[str, str]:
        if table_key not in self._idmap:
            data = json_read(idmap_file(self.folder, table_key), {}) or {}
            self._idmap[table_key] = {str(key).lower(): value for key, value in (data.get('map') or {}).items()}
        return self._idmap[table_key]

    def lookup(self, lookup: dict, value: Any) -> Optional[str]:
        if value in (None, ''):
            return None
        if lookup.get('strategy') == 'idmap':
            found = self.idmap(lookup['idmap'][len('idmap.'):]).get(str(value).lower())
            if found:
                return found
            if (lookup.get('onMissing') or 'fail') == 'null':
                return None
            raise RowError(f'{lookup["table"]}: no record found by key for {value}')
        return str(value).lower()


def column_value(column: dict, row: dict) -> Any:
    value = row.get(column['source']) if column.get('source') else None
    return step_list_apply(value, column.get('stepList') or [], row)


def values_of(table: dict, row: dict, resolver: Resolver, phase: str) -> Tuple[dict, dict]:
    """the values and lookups a source record writes in a phase"""
    values, lookups = {}, {}
    for column in table['columnList']:
        if column.get('phase', 'main') != phase:
            continue
        value = column_value(column, row)
        if column.get('lookup'):
            found = resolver.lookup(column['lookup'], value)
            if found:
                lookups[column['target']] = {'table': column['lookup']['table'], 'entitySet': column['lookup']['entitySet'],
                                             'navigation': column['lookup']['navigation'], 'id': found}
            else:
                values[column['target']] = None
            continue
        values[column['target']] = value
    return values, lookups


def value_equal(expected: Any, actual: Any, kind: str = '') -> bool:
    if expected is None or expected == '':
        return actual is None or actual == ''
    if kind == 'DateTime' and isinstance(expected, str) and isinstance(actual, str):
        try:
            a = datetime.datetime.fromisoformat(expected.replace('Z', '+00:00'))
            b = datetime.datetime.fromisoformat(actual.replace('Z', '+00:00'))
            if a.tzinfo is None or b.tzinfo is None:
                return a.replace(tzinfo=None) == b.replace(tzinfo=None)
            return a == b
        except ValueError:
            return expected == actual
    if isinstance(expected, bool) or isinstance(actual, bool):
        return bool(expected) == bool(actual) if isinstance(expected, bool) and isinstance(actual, bool) else expected == actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(float(expected) - float(actual)) < 1e-9
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.lower() == actual.lower() if kind in ({'Uniqueidentifier'} | LOOKUP_TYPE_SET) else expected == actual
    return expected == actual


def diff_of(table: dict, values: dict, lookups: dict, found: dict, phase: str) -> List[dict]:
    """the columns where the record in the target differs from what would be written"""
    out = []
    for column in table['columnList']:
        if column.get('phase', 'main') != phase:
            continue
        name = column['target']
        read = 'createdon' if name == 'overriddencreatedon' else name
        if column.get('lookup'):
            expected = (lookups.get(name) or {}).get('id')
            kind = 'Lookup'
        else:
            expected = values.get(name)
            kind = column.get('type') or ''
        actual = found.get(read)
        if not value_equal(expected, actual, kind):
            out.append({'column': name, 'target': actual, 'migration': expected})
    return out


def read_column_list(table: dict, phase: str) -> List[dict]:
    """the columns of the target asked for when a record is compared"""
    out = []
    for column in table['columnList']:
        if column.get('phase', 'main') != phase:
            continue
        name = 'createdon' if column['target'] == 'overriddencreatedon' else column['target']
        out.append({'logical': name, 'isLookup': bool(column.get('lookup'))})
    return out


def abnormal_check(ctx: TaskContext, count: Dict[str, int]) -> None:
    """too many records failing or in conflict in this attempt: the action stops, the execution pauses"""
    abnormal = {**(plan_of(ctx)['option'].get('abnormal') or {}), **(ctx.run.shared.get('abnormal') or {})}
    total = sum(count.values())
    if total < int(abnormal.get('minCount') or 50):
        return
    if count['failed'] / total > float(abnormal.get('failRate', 1)):
        raise TaskFatal(f'abnormal: {count["failed"]} of {total} records failed (more than {float(abnormal["failRate"]):.0%})')
    if count['conflict'] / total > float(abnormal.get('conflictRate', 1)):
        raise TaskFatal(f'abnormal: {count["conflict"]} of {total} records in conflict (more than {float(abnormal["conflictRate"]):.0%})')


class ActionHandler(StepHandler):
    """an action is one task"""

    def task_list(self, step, ctx):
        return [{'id': 'run'}]

    def step_finish(self, step, ctx, result_by_task):
        return dict(next(iter(result_by_task.values()), None) or {})


# ---------- checks

class CheckConnectionHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        side = step['param']['side']
        driver = ctx.run.shared['firstDriverBySide'][side]
        try:
            who = driver.who_am_i()
        except DriverError as error:
            raise TaskFatal(f'the {side} does not answer: {error.message}')
        return {'side': side, 'user': who.get('userId') or who.get('UserId'), 'version': who.get('version')}


class CheckAccountHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        side = step['param']['side']
        driver = driver_of(ctx, side)
        account_list = []
        for member in getattr(driver, 'driver_list', None) or [driver]:
            ctx.cancel_check()
            one = {'connection': member.connection.get('id'), 'name': member.connection.get('name') or member.connection.get('id')}
            try:
                who = member.who_am_i()
                one.update({'ok': True, 'user': str(who.get('userId') or who.get('UserId') or '')})
            except DriverError as error:
                one.update({'ok': False, 'error': error.message})
            account_list.append(one)
        failed = [one['name'] for one in account_list if not one['ok']]
        if failed:
            raise TaskFatal(f'accounts of the {side} do not answer: {", ".join(failed)}')
        seen, twice = {}, []
        for one in account_list:
            if one['user'] and one['user'] in seen:
                twice.append(f'{seen[one["user"]]} and {one["name"]}')
            seen.setdefault(one['user'], one['name'])
        return {'side': side, 'accountList': account_list, 'binding': ctx.run.shared.get('bindingBySide', {}).get(side), 'sameUserList': twice}


class CheckSchemaHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        side = step['param']['side']
        plan = plan_of(ctx)
        driver = ctx.run.shared['firstDriverBySide'][side]
        wanted = list(step['param'].get('tableList') or [])
        try:
            schema = driver.schema_read(table_filter=wanted)
        except DriverError as error:
            raise TaskFatal(f'the schema of the {side} could not be read: {error.message}')
        from dmt.schema.snapshot_format import SchemaIndex
        index = SchemaIndex(schema)
        problem = []
        for table in plan['table'].values():
            ref = table[side]
            found = index.table(ref['logical'])
            if not found:
                problem.append(f'the table {ref["logical"]} is gone')
                continue
            for key in ('entitySet', 'primaryId'):
                if ref.get(key) and found.get(key) != ref.get(key):
                    problem.append(f'{ref["logical"]}: {key} is {found.get(key)}, the plan says {ref.get(key)}')
            for column in table['columnList']:
                name = (column.get('source') if side == 'source' else ('createdon' if column['target'] == 'overriddencreatedon' else column['target']))
                if name and not index.column(ref['logical'], name):
                    problem.append(f'{ref["logical"]}.{name} is gone')
                elif side == 'target' and column.get('lookup'):
                    tcol = index.column(ref['logical'], name) or {}
                    navigation = (tcol.get('navigationByTarget') or {}).get(column['lookup']['table']) or tcol.get('navigation')
                    if navigation and navigation != column['lookup']['navigation']:
                        problem.append(f'{ref["logical"]}.{name}: its navigation is {navigation}, the plan says {column["lookup"]["navigation"]}')
        if problem:
            raise TaskFatal(f'the {side} is not as frozen: ' + '; '.join(problem[:12]) + ' — freeze the schema again and derive the plan again')
        return {'side': side, 'tableCount': len(wanted)}


class CheckTargetHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        table = table_of(ctx, step['param']['table'])
        try:
            count = ctx.run.shared['firstDriverBySide']['target'].count(table['target'])
        except DriverError as error:
            raise TaskFatal(f'{table["target"]["logical"]} could not be counted: {error.message}')
        return {'table': table['key'], 'count': count}


class ManualHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        file = manual_file(ctx.run.engine.instance.dir, step['id'])
        while True:
            if os.path.isfile(file):
                return {**(json_read(file, {}) or {}), 'isManual': True}
            ctx.cancel_check()
            time.sleep(0.5)


# ---------- the records

class IdmapBuildHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        table = table_of(ctx, step['param']['table'])
        target, source = driver_of(ctx, 'target'), driver_of(ctx, 'source')
        match = table['matchColumnList']
        target_read = [{'logical': one['target']} for one in match]
        key_by_target: Dict[tuple, str] = {}
        twice = []
        after = None
        while True:
            ctx.cancel_check()
            page = target.row_page(table['target'], target_read, after, 5000)
            for row in page:
                key = tuple(str(row.get(one['target']) or '').strip().lower() for one in match)
                rid = str(row[table['target']['primaryId']]).lower()
                if not all(key):
                    continue
                if key in key_by_target:
                    twice.append(list(key))
                key_by_target.setdefault(key, rid)
            if len(page) < 5000:
                break
            after = page[-1][table['target']['primaryId']]
        out, missing = {}, []
        source_read = [{'logical': one['source']} for one in match]
        after = None
        while True:
            ctx.cancel_check()
            page = source.row_page(table['source'], source_read, after, 5000)
            for row in page:
                rid = str(row[table['source']['primaryId']]).lower()
                try:
                    key = tuple(str(step_list_apply(row.get(one['source']), one.get('stepList') or [], row) or '').strip().lower() for one in match)
                except RowError:
                    key = ()
                found = key_by_target.get(key) if key and all(key) else None
                if found:
                    out[rid] = found
                else:
                    missing.append(rid)
            if len(page) < 5000:
                break
            after = page[-1][table['source']['primaryId']]
        json_write_atomic(idmap_file(ctx.run.engine.instance.dir, table['key']), {'map': out, 'missing': missing, 'twice': twice})
        return {'table': table['key'], 'found': len(out), 'missing': len(missing), 'twice': len(twice)}


class BatchMigrateHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        plan = plan_of(ctx)
        table = table_of(ctx, step['param']['table'])
        bound = step['param']['range']
        folder = ctx.run.engine.instance.dir
        source, target = driver_of(ctx, 'source'), driver_of(ctx, 'target')
        resolver = ctx.run.shared_get('resolver', lambda: Resolver(folder))
        checkpoint = ctx.checkpoint_last or {}
        last_id = checkpoint.get('lastId')
        count = {**_count_empty(), **(checkpoint.get('count') or {})}
        page_count = int(checkpoint.get('pageCount') or 0)
        log = OutcomeLog(folder, step['id'], int(checkpoint.get('outcomeSize') or 0))
        attempt = _count_empty()
        page_size = int(plan['option'].get('pageSize') or 500)
        read = [{'logical': name, 'isLookup': False} for name in table['readColumnList']]
        compare = read_column_list(table, 'main')
        pid_source, pid_target = table['source']['primaryId'], table['target']['primaryId']
        is_by_key = table['match'] == 'key'
        while True:
            ctx.cancel_check()
            rows = source.row_page(table['source'], read, last_id, page_size, bound.get('lo'), bound.get('hi'))
            if not rows:
                break
            outcome_list: List[dict] = []
            pending: List[Tuple[dict, str, dict, dict]] = []
            for row in rows:
                rid = str(row[pid_source]).lower()
                try:
                    values, lookups = values_of(table, row, resolver, 'main')
                    pending.append((row, rid, values, lookups))
                except RowError as error:
                    outcome_list.append({'id': rid, 'outcome': 'failed', 'reason': str(error)})
            # the target asked for the same records: by id, or by key for a table found by key
            found_by: Dict[str, dict] = {}
            target_id_of: Dict[str, str] = {}
            if is_by_key:
                for row, rid, values, lookups in pending:
                    where = {}
                    for one in table['matchColumnList']:
                        where[one['target']] = step_list_apply(row.get(one['source']), one.get('stepList') or [], row)
                    found = target.row_find(table['target'], where, compare) if all(value not in (None, '') for value in where.values()) else []
                    if found:
                        target_id_of[rid] = str(found[0][pid_target]).lower()
                        found_by[target_id_of[rid]] = found[0]
            else:
                found_by = target.row_get_many(table['target'], [one[1] for one in pending], compare) if pending else {}
            op_list, op_of = [], []
            for row, rid, values, lookups in pending:
                tid = target_id_of.get(rid, rid)
                found = found_by.get(tid)
                if found is not None:
                    diff = diff_of(table, values, lookups, found, 'main')
                    outcome = {'id': rid, 'outcome': 'conflict', 'targetId': tid, 'diff': diff} if diff else {'id': rid, 'outcome': 'same', 'targetId': tid}
                    outcome_list.append(log.earlier(rid, outcome))
                    continue
                op_list.append({'op': 'create', 'table': table['target'], 'id': rid, 'values': values, 'lookups': lookups})
                op_of.append(rid)
            transient = []
            if op_list:
                for rid, result in zip(op_of, target.write(op_list)):
                    if result.get('ok') and result.get('isExisting'):
                        outcome_list.append(log.earlier(rid, {'id': rid, 'outcome': 'same', 'targetId': rid, 'note': 'made meanwhile'}))
                    elif result.get('ok'):
                        outcome_list.append({'id': rid, 'outcome': 'created', 'targetId': str(result.get('id') or rid).lower()})
                    elif result.get('isTransient'):
                        transient.append(result.get('error'))
                    else:
                        outcome_list.append({'id': rid, 'outcome': 'failed', 'reason': result.get('error') or 'refused', 'code': result.get('code')})
            log.append(outcome_list)
            if transient:
                # what was written is logged (beyond the checkpoint): the page is done again by the
                # retry, and the records created now keep their outcome (OutcomeLog.earlier)
                raise RuntimeError(f'the target refused {len(transient)} records for a reason that passes: {transient[0]}')
            for one in outcome_list:
                count[one['outcome']] += 1
                attempt[one['outcome']] += 1
            last_id = rows[-1][pid_source]
            page_count += 1
            ctx.checkpoint({'lastId': last_id, 'count': count, 'pageCount': page_count, 'outcomeSize': log.size})
            abnormal_check(ctx, attempt)
            if len(rows) < page_size:
                break
        return {'table': table['key'], 'range': bound['index'], 'count': count, 'pageCount': page_count, 'total': sum(count.values())}


class BatchFixupHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        table = table_of(ctx, step['param']['table'])
        folder = ctx.run.engine.instance.dir
        index = step['param']['range']['index']
        created = [one['id'] for one in outcome_read(folder, f'migrate.{table["key"]}.{index}') if one.get('outcome') == 'created']
        source, target = driver_of(ctx, 'source'), driver_of(ctx, 'target')
        resolver = ctx.run.shared_get('resolver', lambda: Resolver(folder))
        checkpoint = ctx.checkpoint_last or {}
        done = int(checkpoint.get('done') or 0)
        count = {**_count_empty(), **(checkpoint.get('count') or {})}
        log = OutcomeLog(folder, step['id'], int(checkpoint.get('outcomeSize') or 0))
        read = [{'logical': name} for name in table['readColumnList']]
        compare = read_column_list(table, 'fixup')
        page = int(plan_of(ctx)['option'].get('pageSize') or 500)
        while done < len(created):
            ctx.cancel_check()
            id_list = created[done:done + page]
            rows = source.row_get_many(table['source'], id_list, read)
            found_by = target.row_get_many(table['target'], id_list, compare)
            outcome_list, op_list, op_of = [], [], []
            for rid in id_list:
                row = rows.get(rid)
                if not row:
                    outcome_list.append({'id': rid, 'outcome': 'failed', 'reason': 'gone from the source'})
                    continue
                try:
                    values, lookups = values_of(table, row, resolver, 'fixup')
                except RowError as error:
                    outcome_list.append({'id': rid, 'outcome': 'failed', 'reason': str(error)})
                    continue
                if not diff_of(table, values, lookups, found_by.get(rid) or {}, 'fixup'):
                    outcome_list.append(log.earlier(rid, {'id': rid, 'outcome': 'same'}))
                    continue
                # the record was created by this execution: its own columns are set, nothing of anyone else
                op_list.append({'op': 'update', 'table': table['target'], 'id': rid, 'values': values, 'lookups': lookups})
                op_of.append(rid)
            for rid, result in zip(op_of, target.write(op_list) if op_list else []):
                outcome_list.append({'id': rid, 'outcome': 'created' if result.get('ok') else 'failed', **({} if result.get('ok') else {'reason': result.get('error')})})
            log.append(outcome_list)
            for one in outcome_list:
                count[one['outcome']] += 1
            done += len(id_list)
            ctx.checkpoint({'done': done, 'count': count, 'outcomeSize': log.size})
        return {'table': table['key'], 'range': index, 'count': count, 'total': sum(count.values())}


class BatchAssociateHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        table = table_of(ctx, step['param']['table'])
        rel = table['relationship']
        bound = step['param']['range']
        folder = ctx.run.engine.instance.dir
        source, target = driver_of(ctx, 'source'), driver_of(ctx, 'target')
        resolver = ctx.run.shared_get('resolver', lambda: Resolver(folder))
        checkpoint = ctx.checkpoint_last or {}
        last_id = checkpoint.get('lastId')
        count = {**_count_empty(), **(checkpoint.get('count') or {})}
        log = OutcomeLog(folder, step['id'], int(checkpoint.get('outcomeSize') or 0))
        page = int(plan_of(ctx)['option'].get('pageSize') or 500)
        read = [{'logical': name} for name in table['readColumnList']]
        while True:
            ctx.cancel_check()
            rows = source.row_page(table['source'], read, last_id, page, bound.get('lo'), bound.get('hi'))
            if not rows:
                break
            outcome_list, op_list, op_of = [], [], []
            for row in rows:
                rid = str(row[table['source']['primaryId']]).lower()
                try:
                    id_by = {}
                    for column in table['columnList']:
                        if column.get('lookup'):
                            id_by[column['target']] = resolver.lookup(column['lookup'], column_value(column, row))
                    id1, id2 = id_by.get(rel['column1']), id_by.get(rel['column2'])
                    if not id1 or not id2:
                        raise RowError(f'an association needs both ids: {rel["column1"]}={id1}, {rel["column2"]}={id2}')
                except RowError as error:
                    outcome_list.append({'id': rid, 'outcome': 'failed', 'reason': str(error)})
                    continue
                found = target.row_find(table['target'], {rel['column1']: id1, rel['column2']: id2}, [{'logical': rel['column1']}])
                if found:
                    outcome_list.append(log.earlier(rid, {'id': rid, 'outcome': 'same'}))
                    continue
                op_list.append({'op': 'associate', 'table': rel['table1'], 'id': id1, 'navigation': rel['navigation1'], 'target': rel['table2'], 'targetId': id2})
                op_of.append(rid)
            for rid, result in zip(op_of, target.write(op_list) if op_list else []):
                if result.get('ok'):
                    outcome_list.append(log.earlier(rid, {'id': rid, 'outcome': 'same' if result.get('isExisting') else 'created'}))
                else:
                    outcome_list.append({'id': rid, 'outcome': 'failed', 'reason': result.get('error')})
            log.append(outcome_list)
            for one in outcome_list:
                count[one['outcome']] += 1
            last_id = rows[-1][table['source']['primaryId']]
            ctx.checkpoint({'lastId': last_id, 'count': count, 'outcomeSize': log.size})
            if len(rows) < page:
                break
        return {'table': table['key'], 'range': bound['index'], 'count': count, 'total': sum(count.values())}


class CountCompareHandler(ActionHandler):
    def task_run(self, step, task, ctx: TaskContext) -> dict:
        table = table_of(ctx, step['param']['table'])
        state = ctx.run.engine.instance.state()
        prefix = f'{"associate" if table["match"] == "pair" else "migrate"}.{table["key"]}.'
        count = _count_empty()
        for step_id, step_state in state.step_by_id.items():
            if not step_id.startswith(prefix):
                continue
            for one in state.task_list_of(step_id):
                for key, value in (((one.get('result') or {}).get('count')) or {}).items():
                    count[key] = count.get(key, 0) + int(value or 0)
        try:
            read = driver_of(ctx, 'source').count(table['source'])
        except DriverError as error:
            raise TaskFatal(f'{table["source"]["logical"]} could not be counted: {error.message}')
        accounted = sum(count.values())
        return {'table': table['key'], 'sourceCount': read, 'accounted': accounted, 'count': count, 'isBalanced': accounted == read,
                'missing': max(0, read - accounted)}


HANDLER_BY_KIND = {
    'check-connection': CheckConnectionHandler(), 'check-account': CheckAccountHandler(), 'check-schema': CheckSchemaHandler(),
    'check-target': CheckTargetHandler(), 'manual': ManualHandler(), 'idmap-build': IdmapBuildHandler(),
    'batch-migrate': BatchMigrateHandler(), 'batch-fixup': BatchFixupHandler(), 'batch-associate': BatchAssociateHandler(),
    'count-compare': CountCompareHandler(),
}
