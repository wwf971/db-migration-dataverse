"""What a check plan depends on, declared by name (doc/chk_impl.md#dependencies; the principle:
doc/dmt_core_principle.md#the-model, *Depend by name*).

A plan never holds a thing of another resource by its identity alone: it says **what it expects** to
find, by name and type, and holds that expectation against what it finds each time it is resolved.

    a parameter        a name (source), a type (database, mig-plan), and what it is bound to: an
                       instance of that type, changed to another at any time, or none
    a table            a table of the plan's own (dmt/plan/plan_table.py), copied in once and kept in
                       versions, assumed to be in a database parameter: an action names it and the
                       version it reads ({ table, version }), and a lookup a table by its logical name
                       among the tables of its parameter
    an expectation     what an action expects of its two tables (expect): each table by its logical
                       name with its display name, each column it names by its logical name with its
                       display name, its type, the option set it uses, the tables a lookup refers to.
                       Written by the plan whenever the action is written, never by a person, and kept
                       with the side of the action whatever table or version it is moved to

A dependency not as expected is an **abnormality**, never an error and never an exception: it is said
(kind, where, what was expected, what was found), what needs it is left out (a rule whose column is
gone is not compared, an action whose table is gone is not run) and the rest goes on. A person
processes it: another instance bound to the parameter, another table, version or column pointed at
(rebind), the expectation accepted as it is found now, the reference dropped, the table copied again.

    kind               effect     what it says
    binding-none       run        a parameter bound to nothing: its actions cannot run (their
                                  tables are the plan's, and resolve still)
    binding-missing    run        bound to an instance that is gone
    through-missing    run        what a database is reached through is gone, or reaches it no more
    table-missing      action     a table an action names is not a table of the plan (or, of a
                       | rule     lookup referring to it, not among the tables of its parameter: the rule)
    version-missing    action     a version an action names is not a version of its table
    table-changed      none       an action reads a table of another logical name than it was written
                                  for (moved to another table, or the table renamed in a version)
    table-map-missing  action     a table map an action takes its rules from is not in its migration plan
    column-missing     rule       a column a rule names is not in its table (a rule left out); of a
                       | action   key or of a condition of the rows checked: the action left out
    column-changed     none       a column is there but not as expected (type, option set, the
                                  tables a lookup refers to): compared still, said
    choice-missing     rule       an option set a rule needs (its labels) is not among the plan's
    choice-map-missing rule       an option set mapping of a migration plan parameter is gone
    scope-missing      none       a scope a parameter narrows its tables by is gone, or keeps nothing
    table-not-read     none       a table of the plan is not in its database as read: not made there
                                  yet, or not read since (it is read from there when the plan runs)
    table-differs      none       a table of the plan is there, with other columns than it has

Start reading at expect_update and action_name_list; abnormality_group_list is what the page draws.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, Iterable, List, Optional, Set

from dmt.check.check_action import step_list_column_list
from dmt.check.check_pipeline import pipeline_column_list
from dmt.check.check_rule import identify_pair_list
from dmt.etl import filter_column_list
from dmt.logic.logic_expr import logic_is_empty, logic_leaf_list, logic_map
# the expectations and abnormalities of any plan: said here by what an action names
from dmt.plan.plan_depend import (ABNORMAL_KIND_LIST, COLUMN_EXPECT_KEY_LIST, EFFECT_LIST, SIDE_LIST, abnormal, abnormal_id_of, abnormality_group_list,  # noqa: F401
                                  column_change_list, column_expect_of, expect_update_of, table_expect_of)


def _rule_columns(rule: dict) -> Dict[str, List[str]]:
    out = {'source': [], 'target': []}
    if rule.get('source'):
        out['source'].append(rule['source'])
    if rule.get('target'):
        out['target'].append(rule['target'])
    if rule.get('match'):
        # the columns its comparisons name, each its own
        for side, names in pipeline_column_list(rule).items():
            out[side].extend(names)
        return out
    out['source'].extend(step_list_column_list(rule.get('stepList')))
    out['target'].extend(step_list_column_list(rule.get('targetStepList')))
    return out


def action_name_list(action: dict, rule_list: Optional[List[dict]] = None) -> Dict[str, Dict[str, Set[str]]]:
    """the columns an action names on each side, and where: { side: { column: { rule | key | filter } } }.
    rule_list: the rules to count (those a table map means, when the action takes them from one)"""
    out: Dict[str, Dict[str, Set[str]]] = {'source': {}, 'target': {}}

    def add(side: str, column: Optional[str], where: str) -> None:
        if column:
            out[side].setdefault(column, set()).add(where)
    rules = rule_list if rule_list is not None else ((action.get('column') or {}).get('columnList') or [])
    for rule in rules:
        for side, names in _rule_columns(rule).items():
            for name in names:
                add(side, name, 'rule')
    # the columns a row is found by: of its key, or the pairs of its expression (where says key alike)
    for one in identify_pair_list(action.get('identify')):
        add('source', one.get('source'), 'key')
        add('target', one.get('target'), 'key')
        for name in step_list_column_list(one.get('stepList')):
            add('source', name, 'key')
    for side, key in (('source', 'filter'), ('target', 'targetFilter')):
        for name in filter_column_list(action.get(key)):
            add(side, name, 'filter')
    return out


def expect_update(expect_before: Optional[dict], action: dict, table_by_side: Dict[str, Optional[dict]], rule_list: Optional[List[dict]] = None,
                  is_accepted: bool = False) -> dict:
    """What an action expects of its two tables, as it is written now (plan_depend.expect_update_of: the
    expectation belongs to the side of the action, not to the table it reads)"""
    return expect_update_of(expect_before, action_name_list(action, rule_list), table_by_side, is_accepted)


# ---------- a reference pointed at another name (rebind)

def _template_rename(template: str, before: str, after: str) -> str:
    return re.sub(r'\{' + re.escape(before) + r'\}', '{' + after + '}', template)


def _step_list_rename(step_list: Optional[List[dict]], before: str, after: str) -> Optional[List[dict]]:
    if not step_list:
        return step_list
    out = []
    for step in step_list:
        step = dict(step)
        if step.get('op') == 'format' and step.get('template'):
            step['template'] = _template_rename(str(step['template']), before, after)
        out.append(step)
    return out


def _filter_rename(node: Any, before: str, after: str) -> Any:
    if logic_is_empty(node):
        return node
    return logic_map(node, lambda leaf: {**leaf, 'column': after} if leaf.get('column') == before else dict(leaf))


def action_column_rename(action: dict, side: str, before: str, after: str) -> dict:
    """an action with every place it names a column of one side naming another: its rules (and the
    columns their steps read), its key or the pairs of its expression, the conditions of the rows of that side. What was expected of
    the column goes with it, to be held against the column named now"""
    out = copy.deepcopy(action)
    column = out.get('column') or {}
    if column.get('from') != 'table-map':
        for rule in column.get('columnList') or []:
            if rule.get(side) == before:
                rule[side] = after
            key = 'stepList' if side == 'source' else 'targetStepList'
            if rule.get(key):
                rule[key] = _step_list_rename(rule[key], before, after)
            for leaf in logic_leaf_list(rule.get('match')):
                # the comparisons of its expression (the leaves of the copy, changed in place)
                if leaf.get(side) == before:
                    leaf[side] = after
                if leaf.get(key):
                    leaf[key] = _step_list_rename(leaf[key], before, after)
    identify = out.get('identify') or {}
    if identify.get('from') != 'table-map':
        # a column of its key, or a pair of its expression (the leaves of the copy, changed in place)
        for one in identify_pair_list(identify):
            if one.get(side) == before:
                one[side] = after
            if side == 'source' and one.get('stepList'):
                one['stepList'] = _step_list_rename(one['stepList'], before, after)
    key = 'filter' if side == 'source' else 'targetFilter'
    if not logic_is_empty(out.get(key)):
        out[key] = _filter_rename(out[key], before, after)
    expect = (out.get('expect') or {}).get(side) or {}
    if before in (expect.get('column') or {}):
        expect['column'].pop(before)
    return out


def action_table_rename(action: dict, side: str, table_id: str, version: int) -> dict:
    """an action reading another table (or another version of it) on one side: what it expected of its
    table and of its columns is kept, to be held against what it reads now"""
    out = copy.deepcopy(action)
    out[side] = {'table': str(table_id), 'version': int(version)}
    return out


def action_column_drop(action: dict, side: str, column: str) -> dict:
    """the rules of an action naming a column of one side taken out; a key or a condition naming it is
    not (it says which rows are checked: changed in its own form)"""
    out = copy.deepcopy(action)
    said = out.get('column') or {}
    if said.get('from') != 'table-map':
        said['columnList'] = [rule for rule in said.get('columnList') or [] if column not in _rule_columns(rule)[side]]
    return out
