"""Columns suggested (doc/dmt_impl_suggest.md#columns): given a column of a source table, the columns
of a target table it most likely corresponds to (column_rank); given a pair of tables, their columns
matched one to one (column_match). Told from the names (logical, without the prefix of the publisher,
display) and the types; nothing is read from a database, and nothing is decided: a suggestion is
what a form proposes, a person changes it freely.

A table is one of the neutral form (dmt/schema/snapshot_format.py): { logical, name, primaryId,
columnList: [{ logical, name, type, targetList?, choice? }] }.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional

from dmt.schema.snapshot_format import LOOKUP_TYPE_SET, type_compatible
from dmt.suggest.suggest_name import name_core, name_entry_match, name_norm, name_score

# the columns left out when the columns of two tables are matched, unless a person says otherwise:
# who made and changed a row, and when (作成者, 作成日, 更新者, 更新日): they differ on purpose after a migration
EXCLUDE_DEFAULT = ['createdby', 'createdon', 'modifiedby', 'modifiedon']
# a pair is proposed only when it is this likely
MATCH_SCORE_MIN = 0.7
TYPE_SAME_BONUS = 0.04
TYPE_OTHER_FACTOR = 0.55


def type_fits(source_type: Optional[str], target_type: Optional[str]) -> bool:
    """whether a value of one type may be held against one of the other, whichever side it is on"""
    return type_compatible(source_type, target_type) or type_compatible(target_type, source_type)


def exclude_match(column: dict, exclude_list: Optional[Iterable[str]]) -> bool:
    """whether a column is one of those left out: named by its logical name or its display name"""
    return any(name_entry_match(column, word) for word in exclude_list or [])


def column_score(source: dict, target: dict) -> dict:
    """how likely a target column is the column a source column corresponds to:
    { score 0..1, reasonList }. The names first, then the types: the same type a little more, types
    that cannot carry each other's values much less; two lookups referring to tables of the same
    name a little more"""
    score, why = name_score(source, target)
    reason_list = [why]
    source_type, target_type = source.get('type'), target.get('type')
    if source_type and target_type:
        if source_type == target_type:
            score = min(1.0, score + TYPE_SAME_BONUS)
        elif type_fits(source_type, target_type):
            reason_list.append(f'types that fit: {source_type}, {target_type}')
        else:
            score *= TYPE_OTHER_FACTOR
            reason_list.append(f'types differ: {source_type}, {target_type}')
    if source_type in LOOKUP_TYPE_SET and target_type in LOOKUP_TYPE_SET:
        referred = {name_norm(name_core(one)) for one in source.get('targetList') or []} & {name_norm(name_core(one)) for one in target.get('targetList') or []}
        if referred:
            score = min(1.0, score + TYPE_SAME_BONUS)
            reason_list.append('lookups to the same table')
    return {'score': round(score, 4), 'reasonList': reason_list}


def _candidate_of(target: dict, found: dict) -> dict:
    return {'logical': target['logical'], 'name': target.get('name') or '', 'type': target.get('type'), 'score': found['score'], 'reasonList': found['reasonList']}


def column_rank(source_column: dict, target_table: dict, limit: int = 12, taken: Optional[Iterable[str]] = None) -> List[dict]:
    """the columns of a target table a source column most likely corresponds to, the likeliest first:
    [{ logical, name, type, score, reasonList, isTaken? }]. taken: the target columns another column
    is held against already (said, and ranked after an equal score)"""
    taken_set = set(taken or [])
    out = []
    for target in target_table.get('columnList') or []:
        found = column_score(source_column, target)
        if found['score'] <= 0:
            continue
        out.append({**_candidate_of(target, found), **({'isTaken': True} if target['logical'] in taken_set else {})})
    out.sort(key=lambda one: (-one['score'], bool(one.get('isTaken')), one['logical']))
    return out[:limit] if limit else out


def column_match(source_table: dict, target_table: dict, exclude_list: Optional[Iterable[str]] = None, score_min: float = MATCH_SCORE_MIN) -> dict:
    """The columns of two tables matched, one to one:

        { pairList: [{ source, target, score, reasonList }],     the likeliest pairs, in the order of the source
          excludeList: [logical],            source columns left out (exclude_list: logical or display names)
          unmatchedSourceList: [logical],    source columns no target column is likely enough for
          unmatchedTargetList: [logical] }   target columns nothing was held against

    The primary id of each side is no column to match: it is what a row is found by. Every pair of
    columns is scored (column_score), and the pairs taken from the likeliest down, a column once."""
    exclude_list = list(EXCLUDE_DEFAULT if exclude_list is None else exclude_list)
    source_list = [column for column in source_table.get('columnList') or [] if column['logical'] != source_table.get('primaryId')]
    target_list = [column for column in target_table.get('columnList') or [] if column['logical'] != target_table.get('primaryId')]
    excluded = [column['logical'] for column in source_list if exclude_match(column, exclude_list)]
    excluded_set = set(excluded)
    excluded_target = {column['logical'] for column in target_list if exclude_match(column, exclude_list)}
    # an equal logical name is nearly every pair of two tables of one solution: taken first, so the
    # scoring of every source column against every target column is left to what remains
    target_by_logical = {column['logical']: column for column in target_list}
    scored: List[tuple] = []
    rest_source: List[dict] = []
    for column in source_list:
        if column['logical'] in excluded_set:
            continue
        same = target_by_logical.get(column['logical'])
        found = column_score(column, same) if same and same['logical'] not in excluded_target else None
        if found and found['score'] >= score_min:
            scored.append((found['score'], column['logical'], same['logical'], found['reasonList']))
        else:
            rest_source.append(column)
    taken_target = {target for _, _, target, _ in scored}
    rest_target = [column for column in target_list if column['logical'] not in taken_target and column['logical'] not in excluded_target]
    candidate: List[tuple] = []
    for column in rest_source:
        for target in rest_target:
            found = column_score(column, target)
            if found['score'] >= score_min:
                candidate.append((found['score'], column['logical'], target['logical'], found['reasonList']))
    candidate.sort(key=lambda one: (-one[0], one[1], one[2]))
    taken_source: set = set()
    for score, source, target, reason_list in candidate:
        if source in taken_source or target in taken_target:
            continue
        taken_source.add(source)
        taken_target.add(target)
        scored.append((score, source, target, reason_list))
    pair_by_source: Dict[str, dict] = {source: {'source': source, 'target': target, 'score': score, 'reasonList': reason_list} for score, source, target, reason_list in scored}
    return {'pairList': [pair_by_source[column['logical']] for column in source_list if column['logical'] in pair_by_source],
            'excludeList': excluded,
            'unmatchedSourceList': [column['logical'] for column in source_list if column['logical'] not in pair_by_source and column['logical'] not in excluded_set],
            'unmatchedTargetList': [column['logical'] for column in target_list if column['logical'] not in taken_target and column['logical'] not in excluded_target]}
