"""What the runs of a check execution did, told from its journal (doc/chk_impl.md#what-the-runs-did):
the runs (when each started and stopped, where, how it ended), the log of what they did, and every
error met. Nothing of it is kept: it is the journal read again, as the state of an execution is
(dmt/run/instance.py state_replay). What a detached run printed (run.log) is read beside it.

    journal_log(event_list, name_by_action)  { runList, logList, errorList }
    process_log_of(folder)                   the end of what the detached runs printed
    row_error_list(action_list)              the rows that could not be judged, by action

A line of the log is { index, time, run, level, kind, text, ...what it is about }: level info, warning
or error; kind says what happened (the app words it by its kind and its values, text is the English of
it for whoever reads the file); what it is about: param, action, actionName, batch, worker,
workerLabel, attempt, isFinal, error, count, ... An error is { time, run, level, kind, where, message,
trace?, ...the same }: its message whole and the trace of where it was raised, where a line of the
log says its first line.

    made                 the execution was made                       info
    run-start            a run started (host, pid)                    info
    run-interrupted      a run ended without saying (a crash)         warning
    worker-list          the workers of a run                         info
    worker-down          a worker stopped answering (its first try)   warning
    worker-up            a worker answers again                       info
    connect-done         the workers of a parameter asked             info
    prepare-done         the batches of an action cut                 info
    batch-all-done       every batch of an action done                info
    task-fail            a batch (or the cutting) failed: tried again warning, or for good error
    step-fail            a step failed (no worker of a database answered at the start)   error
    task-requeue         a batch given back by a worker that stopped answering           warning
    pause-request, stop-request   a pause asked by a person           info
    run-end              a run ended (how; its error)                 info, or error when it failed
"""
from __future__ import annotations

from typing import Dict, List, Optional

from dmt.run.run_log import (LEVEL_ERROR, LEVEL_INFO, LEVEL_WARNING, PROCESS_LOG_MAX, RUN_END_WORD, Teller, first_line, process_log_of)  # noqa: F401
from dmt.run.run_log import journal_log as _journal_log


def _step_of(step_id) -> tuple:
    """('batch', 'a1') of batch.a1; ('connect', 'source') of connect.source"""
    kind, _, rest = str(step_id or '').partition('.')
    return kind, rest


def count_text(count: Optional[dict]) -> str:
    """the counts of rows, in words: 30 checked: 28 same, 2 missing"""
    count = count or {}
    if 'sourceCount' in count:
        return f'{count.get("sourceCount")} rows in the source, {count.get("targetCount")} in the target'
    part = [f'{count.get(key)} {key}' for key in ('same', 'different', 'missing', 'ambiguous', 'failed') if count.get(key)]
    return f'{count.get("checked", 0)} checked' + (f': {", ".join(part)}' if part else '')


class CheckTeller(Teller):
    """the steps of a check execution: connect.{param}, prepare.{action}, batch.{action} (a task a batch)"""

    def __init__(self, name_by_action: Optional[Dict[str, str]] = None):
        self.name_by_action = name_by_action or {}

    def about(self, step_id, task_id=None) -> dict:
        kind, rest = _step_of(step_id)
        out: dict = {'step': kind}
        if kind == 'connect':
            out['param'] = rest
        elif kind in ('prepare', 'batch'):
            out.update({'action': rest, 'actionName': self.name_by_action.get(rest, rest)})
            if kind == 'batch' and str(task_id or '').isdigit():
                out['batch'] = int(task_id)
        return out

    def where(self, about: dict) -> str:
        if about.get('step') == 'connect':
            return f'the workers of {about.get("param")}'
        if about.get('step') == 'prepare':
            return f'{about.get("actionName")}, cutting its batches'
        if 'batch' in about:
            return f'{about.get("actionName")}, batch {about["batch"] + 1}'
        if about.get('action'):
            return str(about.get('actionName'))
        return 'the run'

    def done(self, step_id, stat: dict, about: dict) -> Optional[dict]:
        step, rest = _step_of(step_id)
        if step == 'connect':
            text = f'{rest}: {stat.get("workerHealthy", 0)} of {stat.get("workerCount", 0)} workers answer' + (f', as {stat["user"]}' if stat.get('user') else '')
            return {'kind': 'connect-done', 'text': text, 'value': {'workerHealthy': stat.get('workerHealthy'), 'workerCount': stat.get('workerCount'), 'user': stat.get('user')}}
        if step == 'prepare':
            return {'kind': 'prepare-done', 'text': f'{about["actionName"]}: {stat.get("rowCount") or 0} rows in {stat.get("batchCount") or 0} batches',
                    'value': {'rowCount': stat.get('rowCount'), 'batchCount': stat.get('batchCount')}}
        if step == 'batch':
            return {'kind': 'batch-all-done', 'text': f'{about["actionName"]}: every batch done, {count_text(stat.get("count"))}',
                    'value': {'count': stat.get('count'), 'batchCount': stat.get('batchCount')}}
        return None

    def error_kind(self, about: dict) -> str:
        return 'batch' if about.get('step') == 'batch' else about.get('step') or 'task'


def journal_log(event_list: List[dict], name_by_action: Optional[Dict[str, str]] = None) -> dict:
    """{ runList, logList, errorList } of the events of the journal of a check execution, in their order
    (dmt/run/run_log.py journal_log, its steps told by CheckTeller)"""
    return _journal_log(event_list, CheckTeller(name_by_action))


def row_error_list(action_list: List[dict]) -> List[dict]:
    """the rows that could not be judged (outcome failed), by action: { level, kind: row, where, action,
    actionName, count, message } with the reason of the first, when a receipt says it"""
    out = []
    for one in action_list:
        action = one.get('action') or one
        count = int((one.get('count') or {}).get('failed') or 0)
        if not count:
            continue
        first = ((one.get('sampleList') or {}).get('failed') or [{}])[0]
        name = action.get('name') or action.get('id')
        out.append({'level': LEVEL_ERROR, 'kind': 'row', 'where': f'{name}, its rows', 'action': action.get('id'), 'actionName': name, 'count': count,
                    'message': f'{count} rows could not be judged' + (f'; the first: {first.get("reason")}' if first.get('reason') else '')})
    return out
