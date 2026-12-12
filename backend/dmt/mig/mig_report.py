"""The migration execution report (doc/dmt_core_mig_exec.md#its-report): what an execution did, at any
moment of it (not run yet, going, paused, failed, over): its counts by table, every action with its state,
what its runs did (the runs, the log, every error met: told from its journal, dmt/run/run_log.py), what
was left out of the plan and why. Once the execution is over it is an item of its own under it
({exec}.report); before, it is built from what the runs left so far (isLive).

Written as a file of its own at any moment (mig-exec/export: dmt/run/report_file.py), with the plan as
frozen and the execution as it was (its run folder: every record's outcome) each as asked; read again it
is a resource of its own, read only, naming nothing (/mig-report/{key}).

    { format: dmt.mig-report/1, exec: { key, name, note, timeCreated }, from: { plan, planName, versionNumber, isUnsaved },
      time, timeStart, timeEnd, state, reason, detail, isComplete, isClean, problem?,
      progress: { actionDone, actionTotal }, count: { created, same, conflict, failed },
      tableList: [{ key, source, target, created, same, conflict, failed }], groupList, actionList,
      paramList, binding, leftOutList, runList, logList, errorList, processLog, bundle? }
"""
from __future__ import annotations

from typing import Dict, List, Optional

from dmt.mig.mig_exec import KIND_REPORT, STATE_EXITED, MigExec, outcome_list_of
from dmt.mig.mig_exec_handler import OUTCOME_LIST
from dmt.run import report_file
from dmt.run.report_file import PART_EXEC
from dmt.run.run_log import LEVEL_ERROR, LEVEL_WARNING, Teller, journal_log, process_log_of
from dmt.util.ids import time_now

REPORT_FORMAT = 'dmt.mig-report/1'
REPORT_FORMAT_PREFIX = 'dmt.mig-report/'
KIND_REPORT_PLAN = 'mig-report-plan'
KIND_REPORT_EXEC = 'mig-report-exec'
REPORT_PATH = '/mig-report'
BATCH_KIND_SET = {'batch-migrate', 'batch-associate', 'batch-fixup'}


def count_text(count: Optional[dict]) -> str:
    """the counts of records, in words: 40 created, 2 same, 1 conflict"""
    count = count or {}
    part = [f'{count.get(key)} {key}' for key in OUTCOME_LIST if count.get(key)]
    return ', '.join(part) if part else 'no record'


class MigTeller(Teller):
    """the steps of a migration execution: one step per action of the plan, one task of it (run)"""

    def __init__(self, action_by_id: Dict[str, dict]):
        self.action_by_id = action_by_id

    def about(self, step_id, task_id=None) -> dict:
        action = self.action_by_id.get(str(step_id or '')) or {}
        return {'step': action.get('kind') or 'action', 'action': str(step_id or ''), 'actionName': action.get('label') or str(step_id or ''),
                **({'group': action['group']} if action.get('group') else {})}

    def done(self, step_id, stat: dict, about: dict) -> Optional[dict]:
        kind = about.get('step')
        if kind in BATCH_KIND_SET:
            return {'kind': 'action-done', 'text': f'{about["actionName"]}: done, {count_text(stat.get("count"))}', 'value': {'count': stat.get('count')}}
        if kind == 'count-compare':
            missing = stat.get('missing') or 0
            return {'kind': 'action-done', 'level': LEVEL_WARNING if missing else None,
                    'text': f'{about["actionName"]}: {stat.get("accounted", 0)} of {stat.get("sourceCount", 0)} records accounted for' + (f', {missing} not' if missing else ''),
                    'value': {'count': stat.get('count'), 'missing': missing}}
        if kind == 'manual':
            return {'kind': 'action-done', 'text': f'{about["actionName"]}: said done' + (f' by {stat["by"]}' if stat.get('by') else '')}
        return {'kind': 'action-done', 'text': f'{about["actionName"]}: done'}

    def error_kind(self, about: dict) -> str:
        return 'batch' if about.get('step') in BATCH_KIND_SET else 'action'


def journal_log_of(one: MigExec) -> dict:
    """{ runList, logList, errorList } of an execution, told from its journal"""
    try:
        action_by_id = {action['id']: action for action in one.compiled().get('actionList') or []}
    except Exception:
        action_by_id = {}
    return journal_log(one.instance.event_list(), MigTeller(action_by_id))


def _record_error_list(one: MigExec, table_list: List[dict]) -> List[dict]:
    """the records that failed or are in conflict, by table: an error, a warning, with the reason of the first"""
    out = []
    for table in table_list:
        for outcome, level in (('failed', LEVEL_ERROR), ('conflict', LEVEL_WARNING)):
            count = int(table.get(outcome) or 0)
            if not count:
                continue
            first = (outcome_list_of(one.dir, table=table['key'], outcome=outcome, limit=1).get('outcomeList') or [{}])[0]
            said = first.get('reason') or (', '.join(diff.get('column') or '' for diff in first.get('diff') or []) if first.get('diff') else '')
            out.append({'level': level, 'kind': 'record', 'where': f'{table.get("name") or table["key"]}, its records', 'table': table['key'], 'outcome': outcome, 'count': count,
                        'message': f'{count} records {"failed" if outcome == "failed" else "in conflict (never overwritten)"}' + (f'; the first: {said}' if said else '')})
    return out


def report_build(one: MigExec) -> dict:
    """the report of an execution as it is now, whatever its state"""
    info = one.describe(is_detailed=True)
    out = {'format': REPORT_FORMAT, 'exec': {'key': one.id, 'name': info['name'], 'note': info.get('note') or '', 'timeCreated': info.get('timeCreated')},
           'from': info.get('from') or {}, 'time': time_now(), 'state': info['state'], 'reason': info.get('reason') or '', 'detail': info.get('detail') or '',
           'progress': info['progress'], 'count': info['count'], 'binding': info.get('bindingDescribe') or {}}
    try:
        frozen = one.frozen()
        compiled = frozen['compiled']
    except Exception as error:
        frozen, compiled = {}, {}
        out['problem'] = str(getattr(error, 'message', error))
    action_by_id = info.get('actionById') or {}
    by_table: Dict[str, dict] = {}
    for key, table in (compiled.get('table') or {}).items():
        by_table[key] = {'key': key, 'name': (table.get('source') or {}).get('name') or key, 'source': (table.get('source') or {}).get('logical'),
                         'target': (table.get('target') or {}).get('logical'), 'match': table.get('match'), **{outcome: 0 for outcome in OUTCOME_LIST}}
    action_list = []
    for action in compiled.get('actionList') or []:
        state = action_by_id.get(action['id']) or {}
        action_list.append({'id': action['id'], 'kind': action['kind'], 'label': action.get('label') or action['id'], 'group': action.get('group'),
                            'table': (action.get('param') or {}).get('table'), 'status': state.get('status') or 'pending', 'count': state.get('count'),
                            'attempt': state.get('attempt') or 0, 'error': state.get('error'), 'timeStart': state.get('timeStart'), 'timeEnd': state.get('timeEnd')})
        table = (action.get('param') or {}).get('table')
        if action['kind'] in ('batch-migrate', 'batch-associate') and table in by_table:
            for outcome in OUTCOME_LIST:
                by_table[table][outcome] += int((state.get('count') or {}).get(outcome) or 0)
    group_list = []
    for group in compiled.get('groupList') or []:
        status_list = [(action_by_id.get(aid) or {}).get('status') or 'pending' for aid in group.get('actionIdList') or []]
        group_list.append({'id': group['id'], 'kind': group['kind'], 'label': group.get('label') or group['id'], 'table': group.get('table'), 'actionCount': len(status_list),
                           'doneCount': status_list.count('done'), 'failedCount': status_list.count('failed')})
    run_list = info.get('runList') or []
    table_list = sorted(by_table.values(), key=lambda one_table: one_table['key'])
    out.update({'timeStart': run_list[0]['timeStart'] if run_list else None, 'timeEnd': run_list[-1].get('timeEnd') if run_list else None,
                'isComplete': info['state'] == STATE_EXITED and info.get('reason') == 'finished',
                'tableList': table_list, 'groupList': group_list, 'actionList': action_list,
                'paramList': [{key: param.get(key) for key in ('id', 'type', 'database', 'name', 'binding') if param.get(key) is not None} for param in frozen.get('paramList') or []],
                'leftOutList': frozen.get('leftOutList') or [], 'option': compiled.get('option') or {},
                'runList': run_list, 'logList': info.get('logList') or [], 'errorList': (info.get('errorList') or []) + _record_error_list(one, table_list),
                'processLog': process_log_of(one.dir)})
    out['isClean'] = out['isComplete'] and not out['count'].get('failed') and not out['count'].get('conflict')
    return out


# ---------- as a file, and read again (dmt/run/report_file.py)

class MigReportSpec(report_file.ReportSpec):
    KIND = KIND_REPORT
    KIND_PLAN = KIND_REPORT_PLAN
    KIND_EXEC = KIND_REPORT_EXEC
    EXEC_KIND = 'mig-exec'
    REPORT_PATH = REPORT_PATH
    ROOT_PATH = '/'
    WORD = 'migration execution report'
    LIST_LABEL = 'Migration execution reports'
    FORMAT_PREFIX = REPORT_FORMAT_PREFIX

    def exec_of(self, project, eid: str):
        return MigExec(project, eid)

    def row_count(self, view: dict) -> int:
        return sum(int(value or 0) for value in (view.get('count') or {}).values())

    def action_id_set(self, view: dict) -> set:
        return set((view.get('actionById') or {}).keys())

    def outcome_list(self, folder: str, action: str, outcome: Optional[str], batch: Optional[int], limit: int, offset: int) -> dict:
        return outcome_list_of(folder, action, outcome, None, limit, offset)

    def summary_more(self, data: dict) -> dict:
        return {'tableCount': len(data.get('tableList') or []), 'progress': data.get('progress') or {}}


SPEC = MigReportSpec()


def report_path(key: str, *part: str) -> str:
    return SPEC.path(key, *part)


def report_export(project, eid: str, is_plan: bool = False, is_exec: bool = False, container: Optional[str] = None, path: Optional[str] = None,
                  file_name: Optional[str] = None, is_locked: bool = False) -> dict:
    return report_file.report_export(SPEC, project, eid, is_plan, is_exec, container, path, file_name, is_locked)


def export_size(project, eid: str) -> dict:
    return report_file.export_size(SPEC, project, eid)


def report_list(project) -> List[dict]:
    return report_file.report_list(SPEC, project)


def report_get(project, key: str) -> dict:
    return report_file.report_get(SPEC, project, key)


def report_plan(project, key: str) -> dict:
    return report_file.report_plan(SPEC, project, key)


def report_exec(project, key: str) -> dict:
    return report_file.report_exec(SPEC, project, key)


def report_outcome_list(project, key: str, action: str, outcome: Optional[str] = None, limit: int = 500, offset: int = 0) -> dict:
    return report_file.report_outcome_list(SPEC, project, key, action, outcome, None, limit, offset)


def report_remove(project, key: str) -> dict:
    return report_file.report_remove(SPEC, project, key)


def report_node_list(project) -> List[dict]:
    """the nodes of the reports read from files, under /mig-report (dmt/core/graph.py)"""
    return report_file.report_node_list(SPEC, project)


def report_is_row_read(project, key: str) -> bool:
    return project.workspace.has(key + PART_EXEC)
