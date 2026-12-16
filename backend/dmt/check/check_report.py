"""A migration check execution report as a file (doc/chk_impl.md#a-report-as-a-file; the machinery of any
report of an execution: dmt/run/report_file.py): what an execution found, written at any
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

from typing import List, Optional

from dmt.check.check_exec import KIND_REPORT, REPORT_FORMAT_PREFIX, CheckExec, outcome_list_of
from dmt.check.check_plan import ROOT_PATH
from dmt.core.error import not_found
from dmt.run import report_file
from dmt.run.report_file import EXPORT_FOLDER, FOLDER_KEY_LIST, PART_EXEC, PART_PLAN  # noqa: F401

KIND_REPORT_PLAN = 'check-report-plan'
KIND_REPORT_EXEC = 'check-report-exec'
REPORT_PATH = f'{ROOT_PATH}/report'


class CheckReportSpec(report_file.ReportSpec):
    KIND = KIND_REPORT
    KIND_PLAN = KIND_REPORT_PLAN
    KIND_EXEC = KIND_REPORT_EXEC
    EXEC_KIND = 'check-exec'
    REPORT_PATH = REPORT_PATH
    ROOT_PATH = ROOT_PATH
    WORD = 'migration check execution report'
    LIST_LABEL = 'Migration check execution reports'
    FORMAT_PREFIX = REPORT_FORMAT_PREFIX

    def exec_of(self, project, eid: str):
        return CheckExec(project, eid)

    def row_count(self, view: dict) -> int:
        return sum(int((spec.get('count') or {}).get('read') or (spec.get('count') or {}).get('checked') or 0) for spec in view.get('actionList') or [])

    def outcome_list(self, folder: str, action: str, outcome: Optional[str], batch: Optional[int], limit: int, offset: int) -> dict:
        return outcome_list_of(folder, action, outcome, batch, limit, offset)

    def summary_more(self, data: dict) -> dict:
        return {'actionCount': data.get('actionCount') or 0, 'actionCleanCount': data.get('actionCleanCount') or 0}

    def is_format_before(self, format_said: str) -> bool:
        return not format_said.endswith('/2')


SPEC = CheckReportSpec()


def report_path(key: str, *part: str) -> str:
    return SPEC.path(key, *part)


# ---------- written

def report_pack_build(project, eid: str, is_plan: bool = False, is_exec: bool = False) -> dict:
    return report_file.report_pack_build(SPEC, project, eid, is_plan, is_exec)


def export_size(project, eid: str) -> dict:
    return report_file.export_size(SPEC, project, eid)


def report_export(project, eid: str, is_plan: bool = False, is_exec: bool = False, container: Optional[str] = None, path: Optional[str] = None,
                  file_name: Optional[str] = None, is_locked: bool = False) -> dict:
    return report_file.report_export(SPEC, project, eid, is_plan, is_exec, container, path, file_name, is_locked)


# ---------- read

def report_list(project) -> List[dict]:
    return report_file.report_list(SPEC, project)


def report_get(project, key: str) -> dict:
    return report_file.report_get(SPEC, project, key)


def report_plan(project, key: str) -> dict:
    return report_file.report_plan(SPEC, project, key)


def report_exec(project, key: str) -> dict:
    return report_file.report_exec(SPEC, project, key)


def report_receipt(project, key: str, action: str) -> dict:
    """the receipt of one action of a report, as the file holds it; isRowRead: whether every row of it can
    be read (the file holds the execution, its run folder), else only the first rows of each outcome"""
    report_file.report_require(SPEC, project, key)
    data = project.workspace.data(key) or {}
    found = next((one for one in data.get('actionList') or [] if (one.get('action') or {}).get('id') == action), None)
    if not found:
        raise not_found(f'the report has no action {action}')
    return {**found, 'isRowRead': project.workspace.has(key + PART_EXEC)}


def report_outcome_list(project, key: str, action: str, outcome: Optional[str] = None, batch: Optional[int] = None, limit: int = 500, offset: int = 0,
                        is_side_by_side: bool = False) -> dict:
    out = report_file.report_outcome_list(SPEC, project, key, action, outcome, batch, limit, offset)
    if is_side_by_side:
        # the action as the report keeps it: its receipt
        from dmt.check.check_sides import shape_of_spec, side_by_side
        out['sideBySide'] = side_by_side(shape_of_spec(report_receipt(project, key, action)), out.get('outcomeList') or [])
    return out


def report_row(project, key: str, action: str, row: str) -> dict:
    """one row of an action of a report whole, as its file holds it (dmt/check/check_row.py): a report reaches
    no database, so what the run recorded of the row (its line: from the run folder the file carries, else
    the first rows of each outcome its receipt carries), with the columns of the plan as frozen when the file
    holds it, and why the rest cannot be read"""
    from dmt.check.check_row import WHY_REPORT, column_list_of, definition_of_side, outcome_find, row_whole
    from dmt.core.error import invalid
    record = report_file.report_require(SPEC, project, key)
    receipt = report_receipt(project, key, action)
    if receipt.get('kind') == 'row-count':
        raise invalid(f'the action {(receipt.get("action") or {}).get("name") or action} counts rows: it has no row of its own')
    frozen = project.workspace.data(key + PART_PLAN) or {}
    spec = next((one for one in frozen.get('actionList') or [] if one.get('id') == action), None)
    if spec is None:
        # the file holds no plan: the action as its receipt says it, its tables by their names
        side = lambda said: {'table': {'logical': said.get('table') or '', 'name': said.get('tableName') or said.get('table') or '', 'primaryId': f'{said.get("table") or ""}id'}}  # noqa: E731
        spec = {'id': action, 'name': (receipt.get('action') or {}).get('name') or '', 'kind': receipt.get('kind'), 'source': side(receipt.get('source') or {}), 'target': side(receipt.get('target') or {}),
                'identify': receipt.get('identify') or {'by': 'guid'}, 'columnList': receipt.get('columnList') or [], 'leftOutList': []}
    line = outcome_find(project.run_dir(record.get('partition') or 'real', key), action, row) if receipt.get('isRowRead') else None
    if line is None:
        line = next((dict(one) for one_list in (receipt.get('sampleList') or {}).values() for one in one_list or [] if str(one.get('id') or '').lower() == str(row or '').lower()), None)
    if line is None:
        raise not_found(f'the report holds no row {row} of the action {(receipt.get("action") or {}).get("name") or action}')
    column_by = {side_name: column_list_of(definition_of_side(frozen.get('document'), spec, side_name), spec[side_name]['table'].get('primaryId') or '', None) for side_name in ('source', 'target')}
    return row_whole(spec, column_by, line, why=WHY_REPORT)


def report_remove(project, key: str) -> dict:
    return report_file.report_remove(SPEC, project, key)


def report_node_list(project) -> List[dict]:
    """the nodes of the reports read from files, under /check/report (dmt/check/check_graph.py)"""
    return report_file.report_node_list(SPEC, project)
