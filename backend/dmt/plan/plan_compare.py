"""Two versions of a plan compared (doc/dmt_core_plan.md#two-versions-compared), whatever kind of plan it is:
a migration check plan, a migration plan (a PlanDocument), or a versioned plan of Migration check input
(dmt/check_input/input_version.py). The comparison itself is dmt/util/doc_diff.py; what is said here is
what a plan is made of: which of its lists hold items found by a key (its tables by their ids, the columns of
a table by their logical names, the rules of an action by their columns), what an item of the list of what
reads its tables (its actions, its table maps) is about (its kind and its two tables), and how it is called.

    plan_compare(plan_class, project, id, before, after)   two versions of a PlanDocument, by id, number
                                                           (v2), alias; `unsaved`: the plan as read now,
                                                           its changes not saved included

The answer (compare_answer): { before: version, after: version, text, part, itemList, count } as
document_compare says them, each version { number, versionId?, alias?, time?, note?, isUnsaved? }.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Tuple

import yaml

from dmt.core.error import invalid
from dmt.util.doc_diff import document_compare

# a version named so is the plan as it is read now, its changes not saved included
UNSAVED = 'unsaved'


def _rule_key(rule: Any) -> Any:
    """a rule of a column found by its column: the source, or for a constant the target"""
    if not isinstance(rule, dict):
        return None
    return rule.get('source') or (f'→ {rule["target"]}' if rule.get('target') else None)


def _pair_key(pair: Any) -> Any:
    return (pair.get('source'), pair.get('target')) if isinstance(pair, dict) else None


def plan_list_key_of(path: Tuple[Any, ...]) -> Optional[Callable[[Any], Any]]:
    """the key the items of a list of a plan are found by, by where the list stands; None: by their place.
    Said once for every kind of plan and for the format of the input tool, which name these lists alike"""
    if not path:
        return None
    last = path[-1]
    before = path[-2] if len(path) > 1 else None
    if last in ('paramList', 'tableList', 'tableMapList', 'manualList') or (last == 'actionList' and len(path) > 1):
        return lambda one: one.get('id') if isinstance(one, dict) else None
    if last == 'versionList':
        return lambda one: one.get('number') if isinstance(one, dict) else None
    if last == 'columnList':
        if before in ('definition', 'table') or (len(path) > 2 and path[-3] == 'referredList'):
            return lambda one: one.get('logical') if isinstance(one, dict) else None
        if before == 'identify':
            return _pair_key
        # the rules of an action (its own list, or under column of a check action), of a table map
        return _rule_key
    if last == 'referredList':
        return lambda one: one.get('logical') if isinstance(one, dict) else None
    if last == 'choiceList':
        return lambda one: (one.get('param'), one.get('name')) if isinstance(one, dict) and one.get('param') else (one.get('name') if isinstance(one, dict) else None)
    if last == 'choiceMapList':
        return lambda one: one.get('key') if isinstance(one, dict) else None
    if last == 'optionList':
        # the options of an option set by their values; the pairs of a mapping by the value of the source
        return lambda one: (one.get('value') if 'value' in one else one.get('source')) if isinstance(one, dict) else None
    if last == 'groupList':
        return lambda one: one.get('id') if isinstance(one, dict) else None
    return None


class _BlockDumper(yaml.SafeDumper):
    """YAML whose texts of several lines are written as blocks (|), a line of the text a line of the dump: so
    lines compared are the lines a person wrote"""


def _text_represent(dumper, value: str):
    # a block cannot hold a line ending in spaces, a tab or a control character: such a text stays quoted
    is_block = '\n' in value and not any(line != line.rstrip() for line in value.split('\n')) and not any(ord(one) < 32 and one != '\n' for one in value)
    return dumper.represent_scalar('tag:yaml.org,2002:str', value, style='|' if is_block else None)


_BlockDumper.add_representer(str, _text_represent)


def dump_text(document: Any) -> str:
    """a version as the lines it is compared by: its YAML, keys in the order the document writes them, a text of
    several lines a block of them"""
    return yaml.dump(document, Dumper=_BlockDumper, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000)


def document_versions_compare(before: dict, after: dict, item_key: str, key_of: Callable[[dict, Any], Any], label_of: Callable[[dict, Any], str],
                              list_key_of=plan_list_key_of, context: int = 3) -> dict:
    """two documents of a plan compared (doc_diff.document_compare), what an item is about and how it is
    called asked of the document it stands in (key_of(document, item), label_of(document, item))"""
    key_by: Dict[int, Any] = {}
    label_by: Dict[int, str] = {}
    for document in (before, after):
        for one in document.get(item_key) or []:
            key_by[id(one)] = key_of(document, one)
            label_by[id(one)] = label_of(document, one)
    return document_compare(before, after, item_key, id_of=lambda one: one.get('id') if isinstance(one, dict) else None, key_of=lambda one: key_by.get(id(one)),
                            label_of=lambda one: label_by.get(id(one)) or '', dump=dump_text, list_key_of=list_key_of, context=context)


# ---------- a PlanDocument (a migration check plan, a migration plan)

def _table_logical(document: dict, side: Any) -> str:
    """the logical name of the table of the plan a side of a user reads (the version it names, else the latest)"""
    if not isinstance(side, dict):
        return ''
    table = next((one for one in document.get('tableList') or [] if one.get('id') == side.get('table')), None)
    if not table:
        return str(side.get('table') or '')
    version_list = table.get('versionList') or []
    version = next((one for one in version_list if one.get('number') == side.get('version')), version_list[-1] if version_list else {})
    return str(((version or {}).get('definition') or {}).get('logical') or '')


def _user_key(document: dict, user: dict) -> Tuple[str, str]:
    """what a user of the tables of a plan is about: its two tables (what it does with them may change)"""
    return (_table_logical(document, user.get('source')), _table_logical(document, user.get('target')))


def _user_label(document: dict, user: dict) -> str:
    if user.get('name'):
        return str(user['name'])
    source, target = _user_key(document, user)
    return f'{source or "…"} → {target or "…"}' if source or target else str(user.get('id') or '')


def plan_compare(plan_class, project, pid: str, before: str = '', after: str = '', context: int = 3) -> dict:
    """Two versions of a plan compared: before and after named by id, v{number}, alias, or `unsaved` (the plan as
    read now). after not said: the version read (its changes not saved, when it has some); before not said: the
    version before after"""
    plan = plan_class(project, pid)
    version_list = plan.version_list()
    head = next((one for one in version_list if one['isHead']), version_list[-1] if version_list else None)

    def resolve(said: str, default: Optional[dict]) -> Optional[dict]:
        text = str(said or '').strip()
        if text == UNSAVED:
            return {'isUnsaved': True}
        if not text:
            return default
        version_id = plan.version_id_of(text)
        return next(one for one in version_list if one['versionId'] == version_id)
    after_version = resolve(after, {'isUnsaved': True} if plan.is_dirty else head)
    if after_version is None:
        raise invalid('the plan has no version to compare')
    if after_version.get('isUnsaved'):
        default_before = head
    else:
        default_before = next((one for one in version_list if one['number'] == after_version['number'] - 1), after_version)
    before_version = resolve(before, default_before)

    def document_of(version: dict) -> dict:
        if version.get('isUnsaved'):
            return plan.document_of(plan.data)
        return plan_class(project, pid, version['versionId']).document_of(plan_class(project, pid, version['versionId']).data)
    answer = document_versions_compare(document_of(before_version), document_of(after_version), plan.USER_KEY, _user_key, _user_label, context=context)
    return {'before': version_said(before_version, plan), 'after': version_said(after_version, plan), 'itemKey': plan.USER_KEY, **answer}


def version_said(version: dict, plan=None) -> dict:
    """a version as a comparison says which it is"""
    if version.get('isUnsaved'):
        info = plan.version_info() if plan is not None else {}
        return {'isUnsaved': True, 'number': info.get('number') or 0}
    return {key: version[key] for key in ('versionId', 'number', 'time', 'note', 'alias', 'isLocked') if key in version}
