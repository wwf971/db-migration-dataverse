"""A check report as a file (doc/chk_impl.md#a-report-as-a-file): what an execution found, written at any
moment of it (not run yet, going, paused, failed, complete) as a resource of its own, and read again.

    report_pack_build(project, exec, isPlan, isExec)   the report as a pack (dmt/file/file_pack.py) of kind
                                    check-report: the report (CheckExec.report_build: its receipts, its runs,
                                    the log of what they did, every error met), and as the person chooses,
                                    each on its own:
                                      isPlan   the plan as the execution froze it          {key}.plan
                                      isExec   the execution as it was: what its page drew  {key}.exec
                                               then, and its run folder (every row's outcome; a zip)
    report_export(...)              that pack written: to a path, or for a browser to download

A report read from a file (opened as External, or imported) is a resource of its own, read only:

    {key}          check-report         the report (format dmt.check-report/2; a file of /1 is read too)
    {key}.plan     check-report-plan    the plan as the execution froze it, when written with it
    {key}.exec     check-report-exec    the execution as it was: { item, view, time }, when written with it
    run/{folder}/{key}/                 its run folder as it was: journal.jsonl, run.log, prepare/, outcome/

**It says, and follows none of it**: which execution it is of (exec.key, its name), where the plan came
from (from), on which databases it ran (paramList, by key and name). Its needList is empty, so it
relates to nothing: opened anywhere, of an example or not, it is the same file. Its path is
/check/report/{key}; the execution as it was, /check/report/{key}/exec.

Start reading at report_pack_build.
"""
from __future__ import annotations

import os
from typing import List, Optional

from dmt.check.check_exec import KIND_REPORT, REPORT_FORMAT_PREFIX, CheckExec, outcome_list_of
from dmt.check.check_plan import ROOT_PATH
from dmt.core.error import conflict, invalid, not_found
from dmt.core.resource import folder_describe
from dmt.file.file_kind import FILE_KIND
from dmt.file.file_pack import (container_check, extension_of, file_write_whole, pack_bytes_build, pack_envelope, run_file_list)
from dmt.util.ids import id_new

KIND_REPORT_PLAN = 'check-report-plan'
KIND_REPORT_EXEC = 'check-report-exec'
PART_PLAN = '.plan'
PART_EXEC = '.exec'
REPORT_PATH = f'{ROOT_PATH}/report'
EXPORT_FOLDER = ('export', 'resource')
# what describe says of the folder of an execution: nothing of it holds in a file
FOLDER_KEY_LIST = ('partition', 'isExample', 'example', 'isExternal', 'external', 'dir')


def report_path(key: str, *part: str) -> str:
    return '/'.join([f'{REPORT_PATH}/{key}', *part])


# ---------- written

def report_pack_build(project, eid: str, is_plan: bool = False, is_exec: bool = False) -> dict:
    """the report of an execution as it is now, as a pack of its own (a new key): with the plan as frozen,
    with the execution as it was and its run folder, as asked"""
    one = CheckExec(project, eid)
    report = one.report_build()
    key = id_new()
    name = one.data.get('name') or eid
    item_list = [{'part': '', 'kind': KIND_REPORT, 'name': name, 'lang': 'json', 'pathList': [report_path(key)],
                  'data': {**report, 'bundle': {'plan': bool(is_plan), 'exec': bool(is_exec)}}}]
    file_list: List[dict] = []
    if is_plan:
        try:
            frozen = one.frozen()
        except Exception as error:
            raise invalid(f'the execution {name} lost the plan it froze ({getattr(error, "message", error)}): write the report without it')
        item_list.append({'part': PART_PLAN, 'kind': KIND_REPORT_PLAN, 'name': f'{name}: the plan as frozen', 'lang': 'json', 'pathList': [], 'data': frozen})
    if is_exec:
        view = {k: v for k, v in one.describe(is_detailed=True).items() if k not in FOLDER_KEY_LIST}
        item_list.append({'part': PART_EXEC, 'kind': KIND_REPORT_EXEC, 'name': f'{name}: the execution as it was', 'lang': 'json', 'pathList': [report_path(key, 'exec')],
                          'data': {'item': dict(one.data), 'view': view, 'time': report['time']}})
        file_list = run_file_list(one.dir)
    return pack_envelope(KIND_REPORT, name, key, item_list, one.partition, [], file_list)


def export_size(project, eid: str) -> dict:
    """what the execution as it was would add to a report file: its run folder, { fileCount, size, rowCount }"""
    one = CheckExec(project, eid)
    file_list = run_file_list(one.dir)
    row_count = 0
    for spec in (one.describe(is_detailed=True).get('actionList') or []):
        row_count += int((spec.get('count') or {}).get('read') or (spec.get('count') or {}).get('checked') or 0)
    return {'fileCount': len(file_list), 'size': sum(item['size'] for item in file_list), 'rowCount': row_count}


def _name_safe(name: str) -> str:
    import re
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', str(name or '')).strip(' .-')
    return text[:120] or 'report'


def report_export(project, eid: str, is_plan: bool = False, is_exec: bool = False, container: Optional[str] = None, path: Optional[str] = None,
                  file_name: Optional[str] = None) -> dict:
    """the report of an execution written as a file: to path (a file there before kept beside it as
    {stem}-back), or into the export folder for a browser to download (file/download { exportId }).
    A report holding the execution is a zip: a YAML file carries no files"""
    from dmt.file.file_external import BACK_WORD, registry_list, side_path
    from dmt.util.export_file import export_write, file_name_check
    pack = report_pack_build(project, eid, is_plan, is_exec)
    state = pack['itemList'][0]['data']
    chosen = container_check(container, path or file_name or '', KIND_REPORT if pack.get('fileList') else '')
    if chosen == 'yaml' and pack.get('fileList'):
        raise invalid('a report holding the execution as it was carries its run folder (every row\'s outcome): it is written as a zip, not as one YAML file')
    out = {'key': pack['key'], 'name': pack['name'], 'container': chosen, 'kind': KIND_REPORT, 'state': state.get('state'), 'reason': state.get('reason'),
           'isComplete': bool(state.get('isComplete')), 'isPlan': bool(is_plan), 'isExec': bool(is_exec), 'fileCount': len(pack.get('fileList') or [])}
    if path:
        target = os.path.realpath(os.path.expanduser(str(path)))
        if not os.path.splitext(target)[1]:
            target += extension_of(chosen)
        if any(os.path.realpath(other['path']) == target for other in registry_list(project)):
            raise conflict(f'{os.path.basename(target)} is open here: close it first, or write the report to another file')
        before = None
        if os.path.isfile(target):
            with open(target, 'rb') as stream:
                before = stream.read()
        data, _kept = pack_bytes_build(pack, chosen)
        back = ''
        if before is not None:
            back = side_path(target, BACK_WORD)
            file_write_whole(back, before)
        file_write_whole(target, data)
        return {**out, 'path': target, 'fileName': os.path.basename(target), 'size': len(data), **({'backPath': back} if back else {})}
    extension = extension_of(chosen)
    name = file_name_check(file_name, extension, 'the file name') or f'{_name_safe(pack["name"])} report{extension}'
    data, _kept = pack_bytes_build(pack, chosen)
    export_id = export_write(project, EXPORT_FOLDER, data, extension, {'fileName': name, 'kind': KIND_REPORT, 'key': pack['key'], 'container': chosen,
                                                                       'label': FILE_KIND[KIND_REPORT]['label'], 'exec': eid})
    return {**out, 'exportId': export_id, 'fileName': name, 'size': len(data)}


# ---------- read

def _is_report(project, key: str) -> bool:
    """a report resource: a check report of a key of its own (the report of an execution here is {exec}.report)"""
    record = project.workspace.record(key)
    return bool(record) and record.get('kind') == KIND_REPORT and '.' not in key


def _require(project, key: str) -> dict:
    if not _is_report(project, key):
        raise not_found(f'there is no check report {key}: open its file (drop it on the window), or import it')
    return project.workspace.record(key)


def _summary(project, key: str, record: dict, data: dict) -> dict:
    workspace = project.workspace
    format_said = str(data.get('format') or '')
    return {'key': key, 'id': key, 'name': record.get('name') or (data.get('exec') or {}).get('name') or key, 'format': format_said,
            'isFormatBefore': not format_said.endswith('/2'), 'exec': data.get('exec') or {}, 'from': data.get('from') or {},
            'state': data.get('state'), 'reason': data.get('reason') or '', 'isComplete': bool(data.get('isComplete')), 'isClean': bool(data.get('isClean')),
            'time': data.get('time'), 'actionCount': data.get('actionCount') or 0, 'actionCleanCount': data.get('actionCleanCount') or 0, 'count': data.get('count') or {},
            'errorCount': sum(1 for one in data.get('errorList') or [] if one.get('level') == 'error'),
            'hasPlan': workspace.has(key + PART_PLAN), 'hasExec': workspace.has(key + PART_EXEC), **folder_describe(record.get('partition') or 'real')}


def report_list(project) -> List[dict]:
    """the reports read from files here (opened as External, or imported): what each says of itself"""
    out = []
    for record in project.workspace.records(KIND_REPORT):
        if '.' in record['key']:
            continue
        data = project.workspace.data(record['key']) or {}
        out.append(_summary(project, record['key'], record, data if isinstance(data, dict) else {}))
    return sorted(out, key=lambda one: str(one.get('time') or ''), reverse=True)


def report_get(project, key: str) -> dict:
    """a report read from a file, whole: the report as it was written, and what the file holds with it"""
    record = _require(project, key)
    data = project.workspace.data(key) or {}
    if not str(data.get('format') or '').startswith(REPORT_FORMAT_PREFIX):
        raise invalid(f'{record.get("name") or key} holds no check report')
    return {**data, **_summary(project, key, record, data), 'path': report_path(key)}


def report_plan(project, key: str) -> dict:
    """the plan the execution froze, as the file holds it (what check/exec/frozen answers of an execution here)"""
    _require(project, key)
    found = project.workspace.data(key + PART_PLAN)
    if not found:
        raise not_found('the file of this report holds no plan: it was written without it')
    return found


def report_exec(project, key: str) -> dict:
    """the execution as it was when the report was written: { item, view, time, hasRunFolder }"""
    record = _require(project, key)
    found = project.workspace.data(key + PART_EXEC)
    if not found:
        raise not_found('the file of this report holds no execution: it was written without it')
    folder = project.run_dir(record.get('partition') or 'real', key)
    return {**found, 'hasRunFolder': os.path.isdir(folder), 'reportKey': key, 'path': report_path(key, 'exec')}


def report_receipt(project, key: str, action: str) -> dict:
    """the receipt of one action of a report, as the file holds it; isRowRead: whether every row of it can
    be read (the file holds the execution, its run folder), else only the first rows of each outcome"""
    _require(project, key)
    data = project.workspace.data(key) or {}
    found = next((one for one in data.get('actionList') or [] if (one.get('action') or {}).get('id') == action), None)
    if not found:
        raise not_found(f'the report has no action {action}')
    return {**found, 'isRowRead': project.workspace.has(key + PART_EXEC)}


def report_outcome_list(project, key: str, action: str, outcome: Optional[str] = None, batch: Optional[int] = None, limit: int = 500, offset: int = 0) -> dict:
    """the outcomes of the rows of an action, from the run folder the file carries (written with the execution)"""
    record = _require(project, key)
    held = project.workspace.data(key + PART_EXEC)
    if not held:
        raise not_found('the file of this report holds no execution, so no row but the first of each outcome its receipts carry')
    if action not in {one.get('id') for one in (held.get('view') or {}).get('actionList') or []}:
        raise not_found(f'the execution of this report has no action {action}')
    return outcome_list_of(project.run_dir(record.get('partition') or 'real', key), action, outcome, batch, limit, offset)


def report_remove(project, key: str) -> dict:
    """a report imported taken away, with its run folder; one opened as External is closed instead"""
    record = _require(project, key)
    if project.workspace.is_external(key):
        raise conflict('this report is opened from its file: close the file instead (the file stays where it is)')
    project.workspace.remove_prefix(key + '.')
    project.workspace.remove(key)
    import shutil
    shutil.rmtree(project.run_dir(record.get('partition') or 'real', key), ignore_errors=True)
    return {'key': key}


def report_node_list(project) -> List[dict]:
    """the nodes of the reports read from files, under /check/report (dmt/check/check_graph.py)"""
    from dmt.core.graph import _count, example_mark
    report_list_now = report_list(project)
    out = [{'path': REPORT_PATH, 'parent': ROOT_PATH, 'kind': KIND_REPORT, 'label': 'Check reports', 'text': _count(len(report_list_now), 'report'), 'isCollection': True}]
    for one in report_list_now:
        status = 'completed' if one['isClean'] else 'warning' if one['isComplete'] else 'failed' if one['reason'] == 'failed' else 'paused'
        said = ['complete' if one['isComplete'] else (one.get('state') or ''), 'clean' if one['isClean'] else '']
        node = {'path': report_path(one['key']), 'parent': REPORT_PATH, 'kind': KIND_REPORT, 'label': one['name'], 'text': ' · '.join(word for word in said if word),
                'status': status, 'state': one.get('state'), 'hasPlan': one['hasPlan'], 'hasExec': one['hasExec'],
                # its run folder goes into its file: a zip (the app greys out one YAML file, saying why)
                'hasRunFile': one['hasExec'], **example_mark(one)}
        out.append(node)
        if one['hasExec']:
            out.append({'path': report_path(one['key'], 'exec'), 'parent': node['path'], 'kind': 'check-exec', 'label': 'The execution as it was',
                        'text': one.get('state') or '', 'status': status, **example_mark(one)})
    return out
