"""A migration check execution derived from another (doc/chk_impl.md#a-derived-execution): **the rows of
some outcomes an execution found, checked again by an execution of their own**. Made once, by one
action: what the parent found is gathered across its batches into a set of rows per action (5 rows
different in one batch and 2 in another make a set of 7: the batches of the parent are gone, and the
derived execution cuts its own when it runs), and the plan the parent froze is narrowed to those sets.

    its plan        **the plan the parent froze**, never the plan as it is now: its parameters, its tables,
                    its rules as they were. Each action kept reads its set of rows (rowSet, saying where it
                    came from: dmt/check/check_row_set.py); the others are left out of it, each said why
                    (isDerivedOut). A row count kept counts again as it is (it has no rows to narrow to)
    the execution   an execution like any other (exec_put of dmt/check/check_exec.py), saying where it came
                    from (derivedFrom: { exec, execName, outcomeList, actionCount, rowCount, state, time })
                    and following nothing of it: the parent removed, or run on, changes nothing of it

Which rows, and which actions, are a person's choice: by default the rows of every outcome that is a
problem (different, missing, ambiguous, not judged) and every action holding some, with a row count that
differed; rows of any outcome may be chosen (the same rows, checked again). Nothing of a derived
execution is special but what it says of itself: it runs, pauses, reports, is written as a file and may
be derived from in its turn. **An execution that holds no plan as frozen** (lost, or changed since)
**cannot be derived from**; nor one going, whose rows change while it goes.

Start reading at derive_plan: what would be made of an execution, action by action.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from dmt.check.check_action import OUTCOME_LIST, OUTCOME_PROBLEM_LIST
from dmt.check.check_exec import STATE_COMPLETE, STATE_ONGOING, CheckExec, exec_list, exec_put, outcome_file
from dmt.check.check_row_set import row_set_check, row_set_shown, row_set_spec, row_set_text
from dmt.core.error import DmtError, conflict, invalid
from dmt.util.fileio import hash_data, jsonl_iter
from dmt.util.ids import time_now


def outcome_list_check(outcome_list: Any) -> List[str]:
    """the outcomes whose rows are checked again, in their order; none said: those that are a problem"""
    if outcome_list is None:
        return list(OUTCOME_PROBLEM_LIST)
    if not isinstance(outcome_list, list) or not outcome_list:
        raise invalid(f'the rows checked again are those of one outcome or more: {", ".join(OUTCOME_LIST)}')
    wrong = [str(one) for one in outcome_list if one not in OUTCOME_LIST]
    if wrong:
        raise invalid(f'an outcome is one of {", ".join(OUTCOME_LIST)}, not {wrong[0]}')
    return [one for one in OUTCOME_LIST if one in outcome_list]


def parent_of(project, eid: str) -> Tuple[CheckExec, dict, dict]:
    """the execution derived from, the plan it froze, its state: refused when it holds no plan as frozen,
    or while it goes"""
    one = CheckExec(project, eid)
    name = one.data.get('name') or eid
    try:
        frozen = one.frozen()
    except DmtError as error:
        raise invalid(f'the execution {name} holds no plan as frozen, so nothing can be derived from it: {error.message}')
    state = one.state_of()
    if state['state'] == STATE_ONGOING:
        raise conflict(f'the execution {name} is going: what it finds changes while it goes. Pause it first, or let it end')
    return one, frozen, state


def _gather(one: CheckExec, spec: dict, batch_list: List[dict], outcome_set: set) -> Tuple[List[str], Dict[str, int]]:
    """the ids of the source rows of those outcomes, across the batches done (each row once), and how
    many rows of each outcome they hold"""
    id_list: List[str] = []
    count_by: Dict[str, int] = {}
    for batch in batch_list:
        if batch['state'] != 'done':
            continue
        for row in jsonl_iter(outcome_file(one.dir, spec['id'], batch['index'])):
            said = row.get('outcome') or ''
            count_by[said] = count_by.get(said, 0) + 1
            if said in outcome_set and row.get('id'):
                id_list.append(str(row['id']).lower())
    return list(dict.fromkeys(id_list)), count_by


def derive_plan(one: CheckExec, frozen: dict, state: dict, outcome_list: Any = None, action_id_list: Any = None) -> Tuple[dict, Dict[str, List[str]]]:
    """What would be derived of an execution, action by action, and the ids of the rows of each kept.
    Every action of the plan it froze: { id, name, kind, source, target, state, isClean, batchDone,
    batchTotal, countByOutcome? (a row comparison), rowCount (of the outcomes chosen), isPossible, why
    (when not), isIncluded }. action_id_list: the actions chosen (None: every one possible); one chosen
    that is not possible is refused, saying why"""
    outcome_list = outcome_list_check(outcome_list)
    outcome_set = set(outcome_list)
    if action_id_list is not None and not isinstance(action_id_list, list):
        raise invalid('the actions chosen are a list of their ids')
    chosen = None if action_id_list is None else [str(one_id) for one_id in action_id_list]
    st = one.state()
    out_list: List[dict] = []
    id_list_by: Dict[str, List[str]] = {}
    for spec in frozen['actionList']:
        found = one._action_state(spec, st, False)
        item: Dict[str, Any] = {'id': spec['id'], 'name': found['name'], 'kind': spec['kind'], 'source': found['source'], 'target': found['target'], 'state': found['state'],
                                'isClean': found['isClean'], 'batchDone': found['batchDone'], 'batchTotal': found['batchTotal'], 'rowCount': 0}
        if spec['kind'] == 'row-compare':
            id_list, count_by = _gather(one, spec, found['batchList'], outcome_set)
            item['countByOutcome'] = count_by
            item['rowCount'] = len(id_list)
            id_list_by[spec['id']] = id_list
            why = '' if id_list else f'none of the rows it checked is {" or ".join(outcome_list)}' if found['batchDone'] else 'it checked nothing yet'
        else:
            # a row count has no rows to narrow to: counted again as it is, when its counts differed
            item['isCountedAgain'] = True
            why = '' if found['state'] == 'done' and not found['isClean'] else 'its two tables held as many rows' if found['state'] == 'done' else 'it counted nothing yet'
        item['isPossible'] = not why
        item['why'] = why
        item['isIncluded'] = item['isPossible'] and (chosen is None or spec['id'] in chosen)
        out_list.append(item)
    if chosen is not None:
        known = {item['id']: item for item in out_list}
        for action_id in chosen:
            if action_id not in known:
                raise invalid(f'the plan the execution froze has no action {action_id}')
            if not known[action_id]['isPossible']:
                raise invalid(f'{known[action_id]["name"]} has nothing to check again: {known[action_id]["why"]}')
    included = [item for item in out_list if item['isIncluded']]
    preview = {'exec': one.id, 'execName': one.data.get('name') or one.id, 'state': state['state'], 'isComplete': state['state'] == STATE_COMPLETE, 'from': frozen.get('from') or {},
               'outcomeList': outcome_list, 'actionList': out_list, 'actionCount': len(included), 'rowCount': sum(item['rowCount'] for item in included)}
    return preview, {item['id']: id_list_by[item['id']] for item in included if item['id'] in id_list_by}


def derive_preview(project, eid: str, outcome_list: Any = None, action_id_list: Any = None) -> dict:
    """what deriving would make of an execution, nothing made: its actions, each with how many rows it
    would check again, or why none"""
    one, frozen, state = parent_of(project, eid)
    return derive_plan(one, frozen, state, outcome_list, action_id_list)[0]


def frozen_narrowed(frozen: dict, preview: dict, id_list_by: Dict[str, List[str]], origin: dict) -> dict:
    """the plan an execution froze, narrowed to what is checked again: the specs, the plan as a document
    and the plan as drawn hold the actions kept alone, each row comparison reading its set of rows; the
    others are left out, said why. Nothing is resolved again: it is the same plan, frozen as it was"""
    out = copy.deepcopy(frozen)
    kept = [item['id'] for item in preview['actionList'] if item['isIncluded']]
    row_set_by = {action_id: row_set_check({'idList': id_list, 'from': origin}) for action_id, id_list in id_list_by.items()}
    spec_by = {spec['id']: spec for spec in out['actionList']}
    out['actionList'] = []
    for action_id in kept:
        spec = spec_by[action_id]
        if action_id in row_set_by:
            spec['rowSet'] = row_set_spec(row_set_by[action_id])
            spec['rowSetText'] = row_set_text(spec['rowSet'])
        out['actionList'].append(spec)
    word = f'{" or ".join(preview["outcomeList"])} rows of {preview["execName"]}'
    out['leftOutList'] = list(out.get('leftOutList') or []) + [
        {'action': item['id'], 'name': item['name'], 'why': f'not checked again: {item["why"]}' if item['isPossible'] is False else f'not chosen to check again the {word}', 'isDerivedOut': True}
        for item in preview['actionList'] if not item['isIncluded']]
    kept_set = set(kept)
    document = out.get('document') or {}
    document['actionList'] = [{**action, **({'rowSet': row_set_by[action['id']]} if action.get('id') in row_set_by else {})}
                              for action in document.get('actionList') or [] if action.get('id') in kept_set]
    # the plan as drawn is only read: its sets cut, whole in the document and the specs
    view = out.get('view') or {}
    view_action_list = []
    for action in view.get('actionList') or []:
        if action.get('id') not in kept_set:
            continue
        if action['id'] in row_set_by:
            shown = row_set_shown(row_set_by[action['id']])
            action = {**action, 'rowSet': shown, 'resolved': {**(action.get('resolved') or {}), 'rowSet': shown, 'rowSetText': row_set_text(row_set_by[action['id']])}}
        view_action_list.append(action)
    view['actionList'] = view_action_list
    return out


def name_free(base: str, name_list: List[str]) -> str:
    """base, or base and a number no other name has"""
    taken = {str(name) for name in name_list}
    if base not in taken:
        return base
    count = 2
    while f'{base} {count}' in taken:
        count += 1
    return f'{base} {count}'


def exec_derive(project, eid: str, outcome_list: Any = None, action_id_list: Any = None, name: str = '') -> dict:
    """An execution derived from another: the rows of those outcomes it found checked again, by the actions
    chosen (derive_plan), in the plan it froze narrowed to them. Made at once, in the partition of the
    execution derived from, never run. Refused when there is nothing to check again"""
    one, frozen, state = parent_of(project, eid)
    preview, id_list_by = derive_plan(one, frozen, state, outcome_list, action_id_list)
    if not preview['actionCount']:
        raise invalid(f'nothing to check again: none of the actions of {preview["execName"]} found a row that is {" or ".join(preview["outcomeList"])}, nor a count that differed')
    now = time_now()
    origin = {'kind': 'exec', 'exec': one.id, 'execName': preview['execName'], 'outcomeList': preview['outcomeList'], 'time': now}
    derived_from = {'exec': one.id, 'execName': preview['execName'], 'outcomeList': preview['outcomeList'], 'actionCount': preview['actionCount'],
                    'rowCount': preview['rowCount'], 'state': state['state'], 'time': now}
    narrowed = frozen_narrowed(frozen, preview, id_list_by, origin)
    narrowed['derivedFrom'] = derived_from
    narrowed['time'] = now
    narrowed['hash'] = hash_data({key: value for key, value in narrowed.items() if key not in ('time', 'hash')})
    # derived from one derived already: named after the first, numbered
    base = re.sub(r' \(derived\)( \d+)?$', '', preview['execName'])
    name = (name or '').strip() or name_free(f'{base} (derived)', [item.get('name') for item in exec_list(project)])
    new_id = exec_put(project, narrowed, name, one.partition, {'derivedFrom': derived_from})
    return CheckExec(project, new_id).describe(is_detailed=True)
