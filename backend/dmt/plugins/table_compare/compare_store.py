"""What the plugin Table comparison keeps in an instance (doc/dmt_impl_plugin_table_compare.md#what-it-keeps):

    {instance}/comparison/{id}.yaml   a comparison: its name, the database each side is read from (a
                                      reference), and what is compared and how: `action`, a row comparison
                                      in the fixed input format (dmt.check-input/1: its two tables carried
                                      in it, filter, targetFilter, identify, columnList)
    {instance}/result/{id}/           what a run found (plugin_result.py): the comparison as it was,
                                      frozen, the counts, the rows of each outcome

    format   dmt.plugin-table-compare/1, dmt.plugin-table-compare-result/1

**The definition is the format's, checked by the format** (input_format.resource_check): this module adds
which database each side is read from and nothing else. An option set mapping a rule names as a resource
of the input tool ({ ref, name }) is **localized** when it is written, where it is found (copied into the
rule as its own mapping), so a comparison reads with nothing beside it; one not found stays named, said,
and its rule is not compared.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from dmt.check_input.input_format import CHECK_ROW_COMPARE, KEY_BY_KIND, KIND_ACTION, SIDE_LIST, action_name_default, resource_check
from dmt.check_input.input_problem import action_problem_list
from dmt.core.error import invalid
from dmt.plugins.plugin_instance import PluginInstance, YamlFolder
from dmt.plugins.plugin_resource import ref_check, resource_resolve
from dmt.plugins.plugin_result import ResultStore

COMPARISON_FORMAT = 'dmt.plugin-table-compare/1'
RESULT_FORMAT = 'dmt.plugin-table-compare-result/1'
COMPARISON_HEADER = ('A comparison of the plugin Table comparison (doc/dmt_impl_plugin_table_compare.md).\n'
                     'database: the database each side is read from, by id with the name it had; action: a row comparison in the format dmt.check-input/1.')
# the keys of an action a comparison keeps: those of a row comparison (a comparison is never switched off)
ACTION_KEY_LIST = [key for key in KEY_BY_KIND[KIND_ACTION] if key != 'isDisabled']
# what became of a row, a set of rows of a result each (compare_run.py)
SET_LIST = ['different', 'source-only', 'target-only', 'ambiguous', 'failed', 'same']
SET_PROBLEM_LIST = ['different', 'source-only', 'target-only', 'ambiguous', 'failed']
# the count of each set in a result
COUNT_KEY_BY_SET = {'same': 'same', 'different': 'different', 'source-only': 'sourceOnly', 'target-only': 'targetOnly', 'ambiguous': 'ambiguous', 'failed': 'failed'}


def action_check(action: Any) -> dict:
    """the action of a comparison in the form of the format: a row comparison, refused where the format
    does not say it"""
    if action in (None, ''):
        action = {}
    if not isinstance(action, dict):
        raise invalid('what a comparison compares is a mapping: { source, target, filter?, targetFilter?, identify, columnList }')
    if action.get('check') not in (None, '', CHECK_ROW_COMPARE):
        raise invalid('a comparison compares the rows of two tables: it is a row comparison')
    checked = resource_check({**{key: value for key, value in action.items() if key in ACTION_KEY_LIST}, 'kind': KIND_ACTION, 'id': 'action', 'name': '', 'check': CHECK_ROW_COMPARE}, KIND_ACTION)
    return {key: checked[key] for key in ACTION_KEY_LIST if key in checked}


def comparison_check(data: dict) -> dict:
    """a comparison in its form; refused where it says what a comparison does not"""
    out: Dict[str, Any] = {'format': COMPARISON_FORMAT, 'id': str(data['id']), 'name': str(data.get('name') or '').strip(), 'description': str(data.get('description') or '')}
    said = data.get('database') or {}
    if not isinstance(said, dict):
        raise invalid('the databases of a comparison are { source?, target? }, each a reference')
    database = {}
    for side in SIDE_LIST:
        ref = ref_check(said.get(side), f'the {side} database of a comparison')
        if ref:
            database[side] = ref
    out['database'] = database
    out['action'] = action_check(data.get('action'))
    for key in ('timeCreated', 'timeUpdated'):
        if data.get(key):
            out[key] = str(data[key])
    return out


def action_resource(comparison: dict) -> dict:
    """the action of a comparison as a resource of the format reads (what its problems, its translation
    and its sheet take): the same keys under an envelope of the comparison's name"""
    return resource_check({**copy.deepcopy(comparison.get('action') or {}), 'kind': KIND_ACTION, 'id': 'action', 'name': comparison.get('name') or ''}, KIND_ACTION)


def name_shown(comparison: dict) -> str:
    return comparison.get('name') or action_name_default(comparison.get('action') or {}) or ''


def mapping_localize(project, action: dict) -> Tuple[dict, List[str]]:
    """the option set mappings the rules name as resources of the input tool ({ ref, name }) copied into
    the rules, where the workspace holds them: (the action, the names of those copied). A workspace that
    is not of the input tool, or a mapping not there, changes nothing: the rule says what it names"""
    try:
        from dmt.check_input.input_format import KIND_CHOICE_MAP
        from dmt.check_input.input_store import InputStore
        store = InputStore(project)
    except Exception:
        return action, []
    copied: List[str] = []
    out = copy.deepcopy(action)
    for rule in out.get('columnList') or []:
        said = (rule.get('choice') or {}).get('map') or {}
        if not said.get('ref'):
            continue
        found = store.find(KIND_CHOICE_MAP, said['ref'])
        if found and not found.get('problem'):
            rule['choice']['map'] = {'optionList': copy.deepcopy(found.get('optionList') or []), 'onMissing': found.get('onMissing') or 'fail'}
            copied.append(found.get('name') or said.get('name') or said['ref'])
    return out, copied


def _problem(level: str, code: str, message: str, **about) -> dict:
    return {'level': level, 'code': code, 'message': message, **{key: value for key, value in about.items() if value not in (None, '')}}


def comparison_problem_list(project, comparison: dict) -> List[dict]:
    """what keeps a comparison from running, or is worth a look: said, never refused. Those of its action
    are the input tool's own (input_problem.py: a table not chosen, a key or a condition naming no column
    of its table, …); beside them, a side whose database is not chosen, or is not here any more"""
    out: List[dict] = []
    for side in SIDE_LIST:
        found = resource_resolve(project, (comparison.get('database') or {}).get(side))
        if not found:
            out.append(_problem('error', 'database-none', f'the database the {side} table is read from is not chosen yet', side=side))
        elif not found['isFound']:
            out.append(_problem('error', 'database-missing', f'the {side} database {found.get("name") or found["id"]} is not here any more: choose another', side=side, name=found.get('name') or found['id']))
        elif not found.get('isReachable'):
            out.append(_problem('error', 'database-unreached', f'the {side} database {found["name"]} is reached by no connection yet', side=side, name=found['name']))
    out.extend(action_problem_list(action_resource(comparison), lambda kind, rid: None))
    return out


def result_summary(result: dict) -> dict:
    """a result without what it froze: what a list shows"""
    return {**{key: result.get(key) for key in ('id', 'name', 'state', 'owner', 'timeStart', 'timeEnd', 'timeKept', 'count', 'isClean', 'error', 'progress', 'table', 'database') if result.get(key) is not None},
            'isKept': bool(result.get('isKept')), 'comparisonName': name_shown(result.get('comparison') or {})}


class CompareStore:
    def __init__(self, instance: PluginInstance):
        self.instance = instance
        self.comparison = YamlFolder(instance, 'comparison', COMPARISON_FORMAT, 'Comparison', comparison_check, COMPARISON_HEADER)
        self.result = ResultStore(instance, RESULT_FORMAT, 'Result')

    def described(self, comparison: dict, result_list: Optional[List[dict]] = None) -> dict:
        """a comparison with its databases held against what the host has now, what it lacks, its results"""
        project = self.instance.project
        if comparison.get('problem'):
            return {**comparison, 'nameShown': comparison.get('name') or comparison['id'], 'databaseFound': {}, 'problemList': [_problem('error', 'unread', comparison['problem'])], 'resultLatest': None, 'resultKeptList': []}
        found = [result_summary(one) for one in (self.result.all() if result_list is None else result_list) if one.get('owner') == comparison['id']]
        return {**comparison, 'nameShown': name_shown(comparison), 'databaseFound': {side: resource_resolve(project, (comparison.get('database') or {}).get(side)) for side in SIDE_LIST},
                'problemList': comparison_problem_list(project, comparison),
                'resultLatest': next((one for one in found if not one['isKept']), None), 'resultKeptList': [one for one in found if one['isKept']]}


# ---------- what the mechanism asks of the plugin

def _count(number: int, word: str, plural: str = '') -> str:
    return f'{number} {word if number == 1 else plural or word + "s"}'


def compare_summary(instance: PluginInstance) -> str:
    store = CompareStore(instance)
    kept = sum(1 for one in store.result.all() if one.get('isKept'))
    return _count(len(store.comparison.id_list()), 'comparison') + (f' · {_count(kept, "result")} kept' if kept else '')


def compare_graph(instance: PluginInstance, path: str) -> Tuple[List[dict], List[dict]]:
    """its comparisons under it, then its results kept, in a folder of their own"""
    store = CompareStore(instance)
    project = instance.project
    node_list: List[dict] = []
    edge_list: List[dict] = []
    for comparison in store.comparison.all():
        node_path = f'{path}/comparison/{comparison["id"]}'
        if comparison.get('problem'):
            node_list.append({'path': node_path, 'parent': path, 'kind': 'plugin.table-compare.comparison', 'label': comparison.get('name') or comparison['id'], 'text': '', 'status': 'failed'})
            continue
        problem_list = comparison_problem_list(project, comparison)
        action = comparison.get('action') or {}
        compared = sum(1 for rule in action.get('columnList') or [] if rule.get('compare') != 'ignore')
        label = name_shown(comparison)
        node_list.append({'path': node_path, 'parent': path, 'kind': 'plugin.table-compare.comparison', 'label': label or 'Not named yet', 'text': _count(compared, 'column') + ' compared',
                          **({'isUnnamed': True} if not label else {}),
                          **({'status': 'failed'} if any(one['level'] == 'error' for one in problem_list) else {'status': 'warning'} if problem_list else {})})
        seen = set()
        for side in SIDE_LIST:
            found = resource_resolve(project, (comparison.get('database') or {}).get(side))
            if found and found['isFound'] and found['id'] not in seen:
                seen.add(found['id'])
                edge_list.append({'source': node_path, 'target': f'/database/{found["id"]}', 'label': 'reads'})
    kept_list = [one for one in store.result.all() if one.get('isKept')]
    folder = f'{path}/result'
    node_list.append({'path': folder, 'parent': path, 'kind': 'plugin.table-compare.result', 'label': 'Results kept', 'text': _count(len(kept_list), 'result'), 'isCollection': True})
    for result in kept_list:
        count = result.get('count') or {}
        differing = sum(int(count.get(COUNT_KEY_BY_SET[name]) or 0) for name in SET_PROBLEM_LIST)
        node_list.append({'path': f'{folder}/{result["id"]}', 'parent': folder, 'kind': 'plugin.table-compare.result', 'label': result.get('name') or result['id'],
                          'text': _count(differing, 'row') + ' not the same' if differing else 'every row the same',
                          **({'status': 'failed'} if result.get('state') == 'failed' else {'status': 'warning'} if differing else {'status': 'completed'} if result.get('state') == 'done' else {})})
    return node_list, edge_list


# ---------- a comparison as a thing the host lists, removes and carries as a file (plugin_core.PluginItemKind)

def comparison_folder(instance: PluginInstance):
    return CompareStore(instance).comparison


def comparison_remove(instance: PluginInstance, rid: str) -> dict:
    """a comparison removed, with the result of its last run nobody kept; the results kept stay"""
    store = CompareStore(instance)
    out = store.comparison.remove(rid)
    store.result.prune(rid)
    return out


def comparison_item_summary(comparison: dict) -> str:
    table = lambda side: (((comparison.get('action') or {}).get(side) or {}).get('table') or {}).get('logical') or ''  # noqa: E731
    return f'{table("source") or "…"} → {table("target") or "…"}' if table('source') or table('target') else ''


def comparison_item_need(comparison: dict) -> List[dict]:
    seen, out = set(), []
    for side in SIDE_LIST:
        ref = (comparison.get('database') or {}).get(side)
        if ref and ref['id'] not in seen:
            seen.add(ref['id'])
            out.append(ref)
    return out


def compare_rename(instance: PluginInstance, part_list: List[str], name: str) -> None:
    store = CompareStore(instance)
    if len(part_list) == 2 and part_list[0] == 'comparison':
        store.comparison.update(part_list[1], {'name': name})
    elif len(part_list) == 2 and part_list[0] == 'result':
        store.result.update(part_list[1], {'name': name})
    else:
        raise invalid('nothing there can be renamed')
