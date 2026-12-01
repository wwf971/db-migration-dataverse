"""The option set mappings of a plan (doc/dmt_core_plan.md#option-set-mappings), whatever kind of plan it is:
an option set of one database parameter written as one of another, value to value. A migration plan
writes the values of a column through one; a check plan judges a column through one, or takes one of a
migration plan.

    { key, name, source: { param, choice }, target: { param, choice },
      optionList: [{ source: value, target: value | null }], onMissing: fail | null | keep }

A mapping is made from two option sets as they are defined (the plan's own, copied with its tables), its
pairs proposed by value, then by label; an option set it names that is not defined any more is said, and
the mapping still works (it is value to value).
"""
from __future__ import annotations

from typing import List

from dmt.util.ids import slug_from

ON_MISSING_LIST = ['fail', 'null', 'keep']


def option_pair(source_choice: dict, target_choice: dict) -> List[dict]:
    """options of the source paired with those of the target: the same value, else the same label"""
    target_value = {option.get('value') for option in target_choice.get('optionList') or []}
    target_by_label = {str(option.get('label') or '').strip().lower(): option.get('value') for option in target_choice.get('optionList') or []}
    out = []
    for option in source_choice.get('optionList') or []:
        value = option.get('value')
        if value in target_value:
            out.append({'source': value, 'target': value})
        else:
            label = str(option.get('label') or '').strip().lower()
            out.append({'source': value, 'target': target_by_label.get(label) if label in target_by_label else None})
    return out


def choice_map_build(name: str, source_choice: dict, target_choice: dict, source_param: str = '', target_param: str = '') -> dict:
    """a mapping of two option sets proposed: its pairs by value, then by label"""
    source = {'choice': source_choice['name'], **({'param': source_param} if source_param else {})}
    target = {'choice': target_choice['name'], **({'param': target_param} if target_param else {})}
    return {'name': name, 'source': source, 'target': target, 'optionList': option_pair(source_choice, target_choice), 'onMissing': 'fail'}


def map_id_of(name: str) -> str:
    """the key of a mapping made for an option set: its name as a slug"""
    return slug_from(name.replace('_', '-'), 'map')


def option_problem_list(one: dict, source: dict = None, target: dict = None) -> List[dict]:
    """what a mapping says that the option sets it names do not have: a value mapped to one the target
    lacks; values of the source mapped to nothing while a record holding one fails. [{ level, message }]"""
    out = []
    target_value = {option.get('value') for option in (target or {}).get('optionList') or []}
    mapped = set()
    for pair in one.get('optionList') or []:
        mapped.add(pair.get('source'))
        if target and pair.get('target') is not None and pair.get('target') not in target_value:
            out.append({'level': 'error', 'message': f'{pair.get("source")} maps to {pair.get("target")}, which the target option set lacks'})
    if source:
        lacking = [option.get('value') for option in source.get('optionList') or [] if option.get('value') not in mapped]
        if lacking and (one.get('onMissing') or 'fail') == 'fail':
            out.append({'level': 'warning', 'message': f'values of the source not mapped (a record holding one fails): {", ".join(str(value) for value in lacking[:8])}'})
    return out
