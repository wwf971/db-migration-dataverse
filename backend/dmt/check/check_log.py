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

import os
from typing import Dict, List, Optional

LEVEL_INFO = 'info'
LEVEL_WARNING = 'warning'
LEVEL_ERROR = 'error'
# what of run.log a report carries: its end
PROCESS_LOG_MAX = 64 * 1024
RUN_END_WORD = {'completed': 'every action done', 'paused': 'paused', 'stopped': 'paused', 'scope': 'paused', 'breakpoint': 'paused',
                'failed': 'failed', 'interrupted': 'ended without saying so'}


def first_line(text, size: int = 300) -> str:
    line = str(text or '').strip().split('\n', 1)[0]
    return line if len(line) <= size else line[:size - 1] + '…'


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


def journal_log(event_list: List[dict], name_by_action: Optional[Dict[str, str]] = None) -> dict:
    """{ runList, logList, errorList } of the events of a journal, in their order"""
    name_by_action = name_by_action or {}
    run_list: List[dict] = []
    run_by_id: Dict[str, dict] = {}
    log_list: List[dict] = []
    error_list: List[dict] = []
    worker_by: Dict[str, dict] = {}
    step_failed_final = set()

    def run_of(event) -> Optional[int]:
        found = run_by_id.get(event.get('runId'))
        return found['index'] if found else None

    def about(step_id, task_id=None) -> dict:
        kind, rest = _step_of(step_id)
        out: dict = {'step': kind}
        if kind == 'connect':
            out['param'] = rest
        elif kind in ('prepare', 'batch'):
            out.update({'action': rest, 'actionName': name_by_action.get(rest, rest)})
            if kind == 'batch' and str(task_id or '').isdigit():
                out['batch'] = int(task_id)
        return out

    def where_text(about_one: dict) -> str:
        if about_one.get('step') == 'connect':
            return f'the workers of {about_one.get("param")}'
        if about_one.get('step') == 'prepare':
            return f'{about_one.get("actionName")}, cutting its batches'
        if 'batch' in about_one:
            return f'{about_one.get("actionName")}, batch {about_one["batch"] + 1}'
        if about_one.get('action'):
            return str(about_one.get('actionName'))
        return 'the run'

    def line(event, level: str, kind: str, text: str, **value) -> dict:
        one = {'index': len(log_list), 'time': event.get('time'), 'run': run_of(event), 'level': level, 'kind': kind, 'text': text,
               **{key: one for key, one in value.items() if one is not None and one != ''}}
        log_list.append(one)
        return one

    def error(event, level: str, kind: str, where: str, message, **value) -> None:
        error_list.append({'index': len(error_list), 'time': event.get('time'), 'run': run_of(event), 'level': level, 'kind': kind, 'where': where,
                           'message': str(message or '').strip(), **{key: one for key, one in value.items() if one is not None and one != ''}})

    for event in event_list:
        kind = event.get('type')
        if kind == 'instance-create':
            came = event.get('from') or {}
            said = f'{came.get("planName") or came.get("plan") or "its plan"}' + (f', version {came["versionNumber"]}' if came.get('versionNumber') else '')
            line(event, LEVEL_INFO, 'made', f'made from {said}' + (' with changes not saved' if came.get('isUnsaved') else ''),
                 planName=came.get('planName'), versionNumber=came.get('versionNumber'), isUnsaved=bool(came.get('isUnsaved')) or None)
        elif kind == 'run-start':
            run = {'index': len(run_list) + 1, 'runId': event.get('runId'), 'timeStart': event.get('time'), 'timeEnd': None, 'reason': None,
                   'host': event.get('host'), 'pid': event.get('pid'), 'error': None, 'requestCount': 0}
            run_list.append(run)
            run_by_id[run['runId']] = run
            worker_by = {}
            line(event, LEVEL_INFO, 'run-start', f'run {run["index"]} started on {event.get("host") or "a machine"} (process {event.get("pid")})',
                 host=event.get('host'), pid=event.get('pid'))
        elif kind == 'run-interrupted':
            run = run_by_id.get(event.get('runId'))
            if run and not run['reason']:
                run.update({'reason': 'interrupted', 'timeEnd': event.get('time')})
            text = f'run {run["index"] if run else "?"} ended without saying so: the process was killed, or the machine went down'
            line(event, LEVEL_WARNING, 'run-interrupted', text)
            error(event, LEVEL_WARNING, 'crash', 'the run', 'it ended without saying so: the process was killed, or the machine went down; the next run went on from where it was')
        elif kind == 'worker-list':
            worker_by = {one['id']: {'label': one.get('label') or one['id'], 'param': one.get('param') or one.get('type'), 'state': 'untested'}
                         for one in event.get('workerList') or [] if isinstance(one, dict) and one.get('id')}
            label_list = [one['label'] for one in worker_by.values()]
            line(event, LEVEL_INFO, 'worker-list', f'{len(label_list)} workers: {", ".join(label_list)}', workerCount=len(label_list),
                 workerLabelList=label_list)
        elif kind == 'worker-health':
            worker = worker_by.setdefault(event.get('workerId'), {'label': event.get('workerId'), 'param': '', 'state': 'untested'})
            before = worker['state']
            worker['state'] = event.get('state')
            said = {'worker': event.get('workerId'), 'workerLabel': worker['label'], 'param': worker.get('param')}
            if event.get('state') == 'unhealthy' and int(event.get('failCount') or 0) == 1:
                line(event, LEVEL_WARNING, 'worker-down', f'{worker["label"]} does not answer: {first_line(event.get("error"))}', error=first_line(event.get('error')),
                     timeNextCheck=event.get('timeNextCheck'), **said)
                error(event, LEVEL_WARNING, 'worker', f'the worker {worker["label"]}', event.get('error'), **said)
            elif event.get('state') == 'healthy' and before == 'unhealthy':
                line(event, LEVEL_INFO, 'worker-up', f'{worker["label"]} answers again', **said)
        elif kind == 'step-done':
            step, rest = _step_of(event.get('stepId'))
            stat = event.get('stat') or {}
            said = about(event.get('stepId'))
            if step == 'connect':
                text = f'{rest}: {stat.get("workerHealthy", 0)} of {stat.get("workerCount", 0)} workers answer' + (f', as {stat["user"]}' if stat.get('user') else '')
                line(event, LEVEL_INFO, 'connect-done', text, workerHealthy=stat.get('workerHealthy'), workerCount=stat.get('workerCount'), user=stat.get('user'), **said)
            elif step == 'prepare':
                line(event, LEVEL_INFO, 'prepare-done', f'{said["actionName"]}: {stat.get("rowCount") or 0} rows in {stat.get("batchCount") or 0} batches',
                     rowCount=stat.get('rowCount'), batchCount=stat.get('batchCount'), **said)
            elif step == 'batch':
                line(event, LEVEL_INFO, 'batch-all-done', f'{said["actionName"]}: every batch done, {count_text(stat.get("count"))}',
                     count=stat.get('count'), batchCount=stat.get('batchCount'), **said)
        elif kind == 'task-fail':
            said = about(event.get('stepId'), event.get('taskId'))
            is_final = bool(event.get('isFinal'))
            attempt = event.get('attempt')
            where = where_text(said)
            text = f'{where}: failed (attempt {attempt}), ' + ('given up' if is_final else 'tried again') + f': {first_line(event.get("error"))}'
            line(event, LEVEL_ERROR if is_final else LEVEL_WARNING, 'task-fail', text, attempt=attempt, isFinal=is_final, error=first_line(event.get('error')), **said)
            error(event, LEVEL_ERROR if is_final else LEVEL_WARNING, 'batch' if said.get('step') == 'batch' else said.get('step') or 'task', where, event.get('error'),
                  attempt=attempt, isFinal=is_final, trace=str(event.get('trace') or '').strip() or None, **said)
            if is_final:
                step_failed_final.add(event.get('stepId'))
        elif kind == 'step-fail':
            if event.get('stepId') in step_failed_final:
                continue
            said = about(event.get('stepId'))
            where = where_text(said)
            line(event, LEVEL_ERROR, 'step-fail', f'{where}: {first_line(event.get("error"))}', error=first_line(event.get('error')), **said)
            error(event, LEVEL_ERROR, said.get('step') or 'step', where, event.get('error'), **said)
        elif kind == 'task-requeue':
            said = about(event.get('stepId'), event.get('taskId'))
            label = (worker_by.get(event.get('worker')) or {}).get('label') or event.get('worker') or 'a worker'
            where = where_text(said)
            line(event, LEVEL_WARNING, 'task-requeue', f'{where}: given back by {label}, which stopped answering; done again by another worker',
                 worker=event.get('worker'), workerLabel=label, **said)
            error(event, LEVEL_WARNING, 'requeue', where, event.get('reason') or f'{label} stopped answering', worker=event.get('worker'), workerLabel=label, **said)
        elif kind in ('run-pause-request', 'run-stop-request'):
            by = str(event.get('by') or '')
            line(event, LEVEL_INFO, 'pause-request' if kind == 'run-pause-request' else 'stop-request', 'a pause was asked' + (f' by {by}' if by else ''), by=by)
        elif kind == 'run-end':
            run = run_by_id.get(event.get('runId'))
            request = sum(int((one or {}).get('request') or 0) for one in (event.get('stat') or {}).values() if isinstance(one, dict))
            if run:
                run.update({'reason': event.get('reason'), 'timeEnd': event.get('time'), 'error': event.get('error'), 'requestCount': request})
            reason = event.get('reason') or ''
            is_failed = reason == 'failed'
            text = f'run {run["index"] if run else "?"} ended: {RUN_END_WORD.get(reason, reason)}' + (f': {first_line(event.get("error"))}' if event.get('error') else '')
            line(event, LEVEL_ERROR if is_failed and event.get('error') else LEVEL_INFO, 'run-end', text, reason=reason, requestCount=request,
                 error=first_line(event.get('error')) if event.get('error') else None)
            # the error of a run that failed whole (its engine, not a batch: those are said by their task)
            if event.get('error') and not step_failed_final:
                error(event, LEVEL_ERROR, 'run', 'the run', event.get('error'))
            step_failed_final = set()
    return {'runList': run_list, 'logList': log_list, 'errorList': error_list}


def process_log_of(folder: str, size_max: int = PROCESS_LOG_MAX) -> Optional[dict]:
    """what the detached runs printed (run.log), its end: { text, size, isCut }; None when none ran detached"""
    path = os.path.join(folder, 'run.log')
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as stream:
            if size > size_max:
                stream.seek(size - size_max)
            data = stream.read()
    except OSError:
        return None
    text = data.decode('utf-8', errors='replace')
    if size > size_max:
        # from the first whole line
        text = text.split('\n', 1)[1] if '\n' in text else text
    return {'text': text, 'size': size, 'isCut': size > size_max}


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
