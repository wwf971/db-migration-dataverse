"""A report of an execution as a file (doc/dmt_impl_execution.md#a-report-as-a-file), whatever runs on the
engine: a migration check execution report (dmt/check/check_report.py) and a migration execution report
(dmt/mig/mig_report.py) are each a ReportSpec, and share how a report is written as a file and read
again. A report is written at any moment of its execution (not run yet, going, paused, failed, over) as
a resource of its own:

    report_pack_build(spec, project, exec, isPlan, isExec)   the report as a pack (dmt/file/file_pack.py)
                            of kind spec.KIND: the report (the execution's report_build), and as the person
                            chooses, each on its own:
                              isPlan   the plan as the execution froze it          {key}.plan
                              isExec   the execution as it was: what its page drew  {key}.exec
                                       then, and its run folder (a zip)
    report_export(...)      that resource written as a pack of one (doc/dmt_impl_pack.md), locked when asked:
                            to a path, or for a browser to download

A report read from a file (opened as External, or imported) is a resource of its own, read only:

    {key}          {KIND}         the report
    {key}.plan     {KIND_PLAN}    the plan as the execution froze it, when written with it
    {key}.exec     {KIND_EXEC}    the execution as it was: { item, view, time }, when written with it
    run/{folder}/{key}/           its run folder as it was

**It says, and follows none of it**: which execution it is of, where the plan came from, on which
databases it ran. Its needList is empty, so it relates to nothing: opened anywhere, of an example or not,
it is the same file.
"""
from __future__ import annotations

import os
import re
import shutil
from typing import List, Optional

from dmt.core.error import conflict, invalid, not_found
from dmt.core.resource import folder_describe
from dmt.file.file_pack import container_check, file_write_whole, pack_bytes_build, pack_envelope, run_file_list
from dmt.util.ids import id_new

PART_PLAN = '.plan'
PART_EXEC = '.exec'
EXPORT_FOLDER = ('export', 'pack')
# what describe says of the folder of an execution: nothing of it holds in a file
FOLDER_KEY_LIST = ('partition', 'isExample', 'example', 'isExternal', 'external', 'dir')


class ReportSpec:
    """what a kind of report is: its kinds, where it is drawn, its execution, the words said of it"""

    KIND = ''                     # the report (an item under its execution, {exec}.report; and a file read back)
    KIND_PLAN = ''                # the plan as frozen, of a file
    KIND_EXEC = ''                # the execution as it was, of a file
    EXEC_KIND = ''                # the kind of an execution: a node of the execution as it was is drawn as one
    REPORT_PATH = ''              # where the reports read from files are: /check/report, /mig-report
    ROOT_PATH = ''                # what holds them in the graph
    WORD = 'report'               # how a message calls it
    LIST_LABEL = 'Reports'        # the node of the reports read from files
    FORMAT_PREFIX = ''

    def path(self, key: str, *part: str) -> str:
        return '/'.join([f'{self.REPORT_PATH}/{key}', *part])

    def exec_of(self, project, eid: str):
        """the execution: .report_build(), .frozen(), .version_problem(), .describe(is_detailed), .dir, .partition, .data"""
        raise NotImplementedError

    def row_count(self, view: dict) -> int:
        """how many rows the execution as it was read"""
        return 0

    def action_id_set(self, view: dict) -> set:
        return {one.get('id') for one in view.get('actionList') or []}

    def outcome_list(self, folder: str, action: str, outcome: Optional[str], batch: Optional[int], limit: int, offset: int) -> dict:
        raise NotImplementedError

    def summary_more(self, data: dict) -> dict:
        """what the list of reports says of one besides its state"""
        return {}

    def is_format_before(self, format_said: str) -> bool:
        return False


# ---------- written

def report_pack_build(spec: ReportSpec, project, eid: str, is_plan: bool = False, is_exec: bool = False) -> dict:
    """the report of an execution as it is now, as a pack of its own (a new key): with the plan as frozen,
    with the execution as it was and its run folder, as asked"""
    one = spec.exec_of(project, eid)
    report = one.report_build()
    key = id_new()
    name = one.data.get('name') or eid
    item_list = [{'part': '', 'kind': spec.KIND, 'name': name, 'lang': 'json', 'pathList': [spec.path(key)],
                  'data': {**report, 'bundle': {'plan': bool(is_plan), 'exec': bool(is_exec)}}}]
    file_list: List[dict] = []
    if is_plan:
        try:
            frozen = one.frozen()
        except Exception as error:
            # made by an earlier version of the tool: it lost nothing, its plan is frozen in a shape not read now
            if one.version_problem():
                raise invalid(f'the execution {name} was made by an earlier version of the tool: write the report without its plan')
            raise invalid(f'the execution {name} lost the plan it froze ({getattr(error, "message", error)}): write the report without it')
        item_list.append({'part': PART_PLAN, 'kind': spec.KIND_PLAN, 'name': f'{name}: the plan as frozen', 'lang': 'json', 'pathList': [], 'data': frozen})
    if is_exec:
        view = {k: v for k, v in one.describe(is_detailed=True).items() if k not in FOLDER_KEY_LIST}
        item_list.append({'part': PART_EXEC, 'kind': spec.KIND_EXEC, 'name': f'{name}: the execution as it was', 'lang': 'json', 'pathList': [spec.path(key, 'exec')],
                          'data': {'item': dict(one.data), 'view': view, 'time': report['time']}})
        file_list = run_file_list(one.dir)
    return pack_envelope(spec.KIND, name, key, item_list, one.partition, [], file_list)


def export_size(spec: ReportSpec, project, eid: str) -> dict:
    """what the execution as it was would add to a report file: its run folder, { fileCount, size, rowCount }"""
    one = spec.exec_of(project, eid)
    file_list = run_file_list(one.dir)
    return {'fileCount': len(file_list), 'size': sum(item['size'] for item in file_list), 'rowCount': spec.row_count(one.describe(is_detailed=True))}


def name_safe(name: str) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', str(name or '')).strip(' .-')
    return text[:120] or 'report'


def report_export(spec: ReportSpec, project, eid: str, is_plan: bool = False, is_exec: bool = False, container: Optional[str] = None, path: Optional[str] = None,
                  file_name: Optional[str] = None, is_locked: bool = False) -> dict:
    """the report of an execution written as a pack of one (doc/dmt_impl_pack.md): to path (a file there before
    kept beside it as {stem}-back), or into the export folder for a browser to download (pack/download
    { exportId }). Its entry is the report's resource file: a zip when it holds the execution (its run
    folder), else one YAML file (container: which, of a report without the execution). is_locked: the pack
    locked, the hash of every file kept in it: a report a person hands on as what was found"""
    from dmt.file.file_external import BACK_WORD, registry_list, side_path
    from dmt.pack.pack_container import EXTENSION, pack_integrity
    from dmt.pack.pack_entry import TYPE_RESOURCE, resource_file_name
    from dmt.check_input.input_pack import pack_bytes
    from dmt.util.export_file import export_write, file_name_check
    pack = report_pack_build(spec, project, eid, is_plan, is_exec)
    state = pack['itemList'][0]['data']
    inner = 'zip' if pack.get('fileList') else container_check(container, '', spec.KIND)
    if inner == 'yaml' and pack.get('fileList'):
        raise invalid('a report holding the execution as it was carries its run folder (every row\'s outcome): it is written as a zip, not as one YAML file')
    entry_data, _kept = pack_bytes_build(pack, inner)
    entry_file = resource_file_name(spec.KIND, pack['key'], inner)
    data, _manifest = pack_bytes([], pack['name'], '', [{'file': entry_file, 'data': entry_data}],
                                 [{'type': TYPE_RESOURCE, 'kind': spec.KIND, 'id': pack['key'], 'name': pack['name'], 'file': entry_file}], bool(is_locked))
    out = {'key': pack['key'], 'name': pack['name'], 'container': 'pack', 'entryContainer': inner, 'kind': spec.KIND, 'state': state.get('state'), 'reason': state.get('reason'),
           'isComplete': bool(state.get('isComplete')), 'isPlan': bool(is_plan), 'isExec': bool(is_exec), 'fileCount': len(pack.get('fileList') or []),
           'integrity': pack_integrity(data)}
    if path:
        from dmt.pack.pack_container import pack_path_of
        target = pack_path_of(path)
        if any(os.path.realpath(other['path']) == target for other in registry_list(project)):
            raise conflict(f'{os.path.basename(target)} is open here: close it first, or write the report to another file')
        back = ''
        if os.path.isfile(target):
            with open(target, 'rb') as stream:
                before = stream.read()
            back = side_path(target, BACK_WORD)
            file_write_whole(back, before)
        file_write_whole(target, data)
        return {**out, 'path': target, 'fileName': os.path.basename(target), 'size': len(data), **({'backPath': back} if back else {})}
    name = file_name_check(file_name, EXTENSION, 'the file name') or f'{name_safe(pack["name"])} report{EXTENSION}'
    export_id = export_write(project, EXPORT_FOLDER, data, EXTENSION, {'fileName': name, 'kind': spec.KIND, 'key': pack['key'], 'exec': eid})
    return {**out, 'exportId': export_id, 'fileName': name, 'size': len(data)}


# ---------- read

def is_report(spec: ReportSpec, project, key: str) -> bool:
    """a report resource: a report of a key of its own (the report of an execution here is {exec}.report)"""
    record = project.workspace.record(key)
    return bool(record) and record.get('kind') == spec.KIND and '.' not in key


def report_require(spec: ReportSpec, project, key: str) -> dict:
    if not is_report(spec, project, key):
        raise not_found(f'there is no {spec.WORD} {key}: open its file (drop it on the window), or import it')
    return project.workspace.record(key)


def report_summary(spec: ReportSpec, project, key: str, record: dict, data: dict) -> dict:
    workspace = project.workspace
    format_said = str(data.get('format') or '')
    return {'key': key, 'id': key, 'name': record.get('name') or (data.get('exec') or {}).get('name') or key, 'format': format_said,
            'isFormatBefore': spec.is_format_before(format_said), 'exec': data.get('exec') or {}, 'from': data.get('from') or {},
            'state': data.get('state'), 'reason': data.get('reason') or '', 'isComplete': bool(data.get('isComplete')), 'isClean': bool(data.get('isClean')),
            'time': data.get('time'), 'count': data.get('count') or {}, 'errorCount': sum(1 for one in data.get('errorList') or [] if one.get('level') == 'error'),
            'hasPlan': workspace.has(key + PART_PLAN), 'hasExec': workspace.has(key + PART_EXEC), **spec.summary_more(data), **folder_describe(record.get('partition') or 'real')}


def report_list(spec: ReportSpec, project) -> List[dict]:
    """the reports read from files here (opened as External, or imported): what each says of itself"""
    out = []
    for record in project.workspace.records(spec.KIND):
        if '.' in record['key']:
            continue
        data = project.workspace.data(record['key']) or {}
        out.append(report_summary(spec, project, record['key'], record, data if isinstance(data, dict) else {}))
    return sorted(out, key=lambda one: str(one.get('time') or ''), reverse=True)


def report_get(spec: ReportSpec, project, key: str) -> dict:
    """a report read from a file, whole: the report as it was written, and what the file holds with it"""
    record = report_require(spec, project, key)
    data = project.workspace.data(key) or {}
    if not str(data.get('format') or '').startswith(spec.FORMAT_PREFIX):
        raise invalid(f'{record.get("name") or key} holds no {spec.WORD}')
    return {**data, **report_summary(spec, project, key, record, data), 'path': spec.path(key)}


def report_plan(spec: ReportSpec, project, key: str) -> dict:
    """the plan the execution froze, as the file holds it"""
    report_require(spec, project, key)
    found = project.workspace.data(key + PART_PLAN)
    if not found:
        raise not_found('the file of this report holds no plan: it was written without it')
    return found


def report_exec(spec: ReportSpec, project, key: str) -> dict:
    """the execution as it was when the report was written: { item, view, time, hasRunFolder }"""
    record = report_require(spec, project, key)
    found = project.workspace.data(key + PART_EXEC)
    if not found:
        raise not_found('the file of this report holds no execution: it was written without it')
    folder = project.run_dir(record.get('partition') or 'real', key)
    return {**found, 'hasRunFolder': os.path.isdir(folder), 'reportKey': key, 'path': spec.path(key, 'exec')}


def report_outcome_list(spec: ReportSpec, project, key: str, action: str, outcome: Optional[str] = None, batch: Optional[int] = None, limit: int = 500, offset: int = 0) -> dict:
    """the outcomes of the rows of an action, from the run folder the file carries (written with the execution):
    of one outcome, or of several (outcome a list), as the kind of execution reads them"""
    record = report_require(spec, project, key)
    held = project.workspace.data(key + PART_EXEC)
    if not held:
        raise not_found('the file of this report holds no execution, so no row but those its report carries')
    if action not in spec.action_id_set(held.get('view') or {}):
        raise not_found(f'the execution of this report has no action {action}')
    return spec.outcome_list(project.run_dir(record.get('partition') or 'real', key), action, outcome, batch, limit, offset)


def report_remove(spec: ReportSpec, project, key: str) -> dict:
    """a report imported taken away, with its run folder; one opened as External is closed instead"""
    record = report_require(spec, project, key)
    if project.workspace.is_external(key):
        raise conflict('this report is opened from its file: close the file instead (the file stays where it is)')
    project.workspace.remove_prefix(key + '.')
    project.workspace.remove(key)
    shutil.rmtree(project.run_dir(record.get('partition') or 'real', key), ignore_errors=True)
    return {'key': key}


def report_node_list(spec: ReportSpec, project) -> List[dict]:
    """the nodes of the reports read from files, under spec.REPORT_PATH"""
    from dmt.core.graph import _count, example_mark
    report_list_now = report_list(spec, project)
    out = [{'path': spec.REPORT_PATH, 'parent': spec.ROOT_PATH, 'kind': spec.KIND, 'label': spec.LIST_LABEL, 'text': _count(len(report_list_now), 'report'), 'isCollection': True}]
    for one in report_list_now:
        status = 'completed' if one['isClean'] else 'warning' if one['isComplete'] else 'failed' if one['reason'] == 'failed' else 'paused'
        said = ['complete' if one['isComplete'] else (one.get('state') or ''), 'clean' if one['isClean'] else '']
        node = {'path': spec.path(one['key']), 'parent': spec.REPORT_PATH, 'kind': spec.KIND, 'label': one['name'], 'text': ' · '.join(word for word in said if word),
                'status': status, 'state': one.get('state'), 'hasPlan': one['hasPlan'], 'hasExec': one['hasExec'],
                # its run folder goes into its file: a zip (the app greys out one YAML file, saying why)
                'hasRunFile': one['hasExec'], **example_mark(one)}
        out.append(node)
        if one['hasExec']:
            out.append({'path': spec.path(one['key'], 'exec'), 'parent': node['path'], 'kind': spec.EXEC_KIND, 'label': 'The execution as it was',
                        'text': one.get('state') or '', 'status': status, **example_mark(one)})
    return out
