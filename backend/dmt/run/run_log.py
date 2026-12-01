"""What the runs of an execution did, told from its journal (doc/dmt_impl_execution.md#what-the-runs-did),
whatever runs on the engine (dmt/run/engine.py): a migration check execution (dmt/check/check_log.py)
and a migration execution (dmt/mig/mig_report.py) each give a teller saying what a step is about. The
runs (when each started and stopped, where, how it ended), the log of what they did, and every error
met. Nothing of it is kept: it is the journal read again, as the state of an execution is
(dmt/run/instance.py state_replay). What a detached run printed (run.log) is read beside it.

    journal_log(event_list, teller)   { runList, logList, errorList }
    process_log_of(folder)            the end of what the detached runs printed

A line of the log is { index, time, run, level, kind, text, ...what it is about }: level info, warning
or error; kind says what happened (the app words it by its kind and its values, text is the English of
it for whoever reads the file). An error is { time, run, level, kind, where, message, trace?, ... }: its
message whole and the trace of where it was raised, where a line of the log says its first line.

    made                 the execution was made (from which plan, which version)   info
    run-start            a run started (host, pid)                    info
    run-interrupted      a run ended without saying (a crash)         warning
    worker-list          the workers of a run                         info
    worker-down          a worker stopped answering (its first try)   warning
    worker-up            a worker answers again                       info
    (a step done)        as the teller says it                         info
    task-fail            a task failed: tried again                    warning, or for good error
    step-fail            a step failed whole                           error
    task-requeue         a task given back by a worker that stopped answering   warning
    pause-request, stop-request   a pause asked by a person           info
    exit                 the execution ended by a person              info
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


class Teller:
    """what a step of an execution is about, and how it is said: given by what runs on the engine"""

    def about(self, step_id, task_id=None) -> dict:
        """{ step, action?, actionName?, ... }: what a step (and a task of it) is about"""
        return {'step': str(step_id or '')}

    def where(self, about: dict) -> str:
        return str(about.get('actionName') or about.get('action') or 'the run')

    def done(self, step_id, stat: dict, about: dict) -> Optional[dict]:
        """the line of a step done: { kind, text, level?, value? }, or None for no line"""
        return None

    def error_kind(self, about: dict) -> str:
        return about.get('step') or 'task'


def journal_log(event_list: List[dict], teller: 'Teller') -> dict:
    """{ runList, logList, errorList } of the events of a journal, in their order; what a step is about
    and how it is said is the teller's"""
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
        return teller.about(step_id, task_id)

    def where_text(about_one: dict) -> str:
        return teller.where(about_one)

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
            said = about(event.get('stepId'))
            told = teller.done(event.get('stepId'), event.get('stat') or {}, said)
            if told:
                line(event, told.get('level') or LEVEL_INFO, told['kind'], told['text'], **{**told.get('value', {}), **said})
        elif kind == 'exec-exit':
            line(event, LEVEL_INFO, 'exit', 'ended by a person' + (f': {event.get("note")}' if event.get('note') else ''), note=event.get('note') or None)
        elif kind == 'task-fail':
            said = about(event.get('stepId'), event.get('taskId'))
            is_final = bool(event.get('isFinal'))
            attempt = event.get('attempt')
            where = where_text(said)
            text = f'{where}: failed (attempt {attempt}), ' + ('given up' if is_final else 'tried again') + f': {first_line(event.get("error"))}'
            line(event, LEVEL_ERROR if is_final else LEVEL_WARNING, 'task-fail', text, attempt=attempt, isFinal=is_final, error=first_line(event.get('error')), **said)
            error(event, LEVEL_ERROR if is_final else LEVEL_WARNING, teller.error_kind(said), where, event.get('error'),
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
