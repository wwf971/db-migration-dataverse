"""Tables suggested (doc/dmt_impl_suggest.md#tables): given a source table, the tables of a target it
most likely corresponds to (table_rank); given the tables of both sides, a target for every source
table (table_pair). Told from the names of the tables (logical, without the prefix of the publisher,
display), the names and types of their columns, and how many columns each has; nothing is read from
a database, and nothing is decided.

A table is one of the neutral form (dmt/schema/snapshot_format.py); one whose columns were never
read (a name alone) is judged by its names.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional

from dmt.suggest.suggest_column import type_fits
from dmt.suggest.suggest_name import NameIndex, name_core, name_norm, name_score

# the columns every table has: they say nothing of which table a table corresponds to
COLUMN_COMMON_SET = {
    'createdby', 'createdon', 'createdonbehalfby', 'modifiedby', 'modifiedon', 'modifiedonbehalfby', 'ownerid', 'owningbusinessunit', 'owningteam', 'owninguser',
    'statecode', 'statuscode', 'versionnumber', 'importsequencenumber', 'overriddencreatedon', 'timezoneruleversionnumber', 'utcconversiontimezonecode',
}
NAME_WEIGHT = 0.65
COLUMN_WEIGHT = 0.35
# two tables whose numbers of columns differ by more than this (the smaller over the larger) are less likely one
COUNT_RATIO_MIN = 0.5
COUNT_FACTOR = 0.85
# a pair is proposed only when it is this likely
PAIR_SCORE_MIN = 0.6
CANDIDATE_MAX = 40


def _column_own_list(table: dict) -> List[dict]:
    return [column for column in table.get('columnList') or [] if column['logical'] != table.get('primaryId') and column['logical'] not in COLUMN_COMMON_SET]


def _column_key_by(table: dict) -> Dict[str, dict]:
    """the columns of a table by what they are called without their prefix, and by their display name"""
    out: Dict[str, dict] = {}
    for column in _column_own_list(table):
        for key in (name_norm(name_core(column['logical'])), name_norm(column.get('name') or '')):
            if key:
                out.setdefault(key, column)
    return out


def column_overlap(source_table: dict, target_table: dict) -> Optional[float]:
    """the share of the columns of the smaller table found in the other by their name (logical without
    its prefix, or display) with a type that fits: 0..1; None when the columns of one were not read"""
    source_list, target_list = _column_own_list(source_table), _column_own_list(target_table)
    if not source_list or not target_list:
        return None
    small, large = (source_table, target_table) if len(source_list) <= len(target_list) else (target_table, source_table)
    large_by = _column_key_by(large)
    found = 0
    for column in _column_own_list(small):
        other = large_by.get(name_norm(name_core(column['logical']))) or large_by.get(name_norm(column.get('name') or ''))
        if other is not None and type_fits(column.get('type'), other.get('type')):
            found += 1
    return found / min(len(source_list), len(target_list))


def table_score(source_table: dict, target_table: dict) -> dict:
    """how likely a target table is the table a source table corresponds to:
    { score 0..1, reasonList, nameScore, columnScore? }. The names weigh most; the columns in common
    confirm or contradict them; numbers of columns far apart take a little away. A table of an N:N
    relationship corresponds to one of them only"""
    name, why = name_score(source_table, target_table)
    reason_list = [why]
    overlap = column_overlap(source_table, target_table)
    if overlap is None:
        score = name
    else:
        score = NAME_WEIGHT * name + COLUMN_WEIGHT * overlap
        reason_list.append(f'{round(overlap * 100)}% of the columns in common')
        source_count, target_count = len(source_table.get('columnList') or []), len(target_table.get('columnList') or [])
        ratio = min(source_count, target_count) / max(source_count, target_count)
        if ratio < COUNT_RATIO_MIN:
            score *= COUNT_FACTOR
            reason_list.append(f'{source_count} columns against {target_count}')
        # the same name stays a likely table whatever its columns became
        score = max(score, name * 0.9) if name >= 0.9 else score
    if bool(source_table.get('isIntersect')) != bool(target_table.get('isIntersect')):
        score *= 0.5
        reason_list.append('one is the table of an N:N relationship, the other is not')
    return {'score': round(score, 4), 'reasonList': reason_list, 'nameScore': round(name, 4), **({'columnScore': round(overlap, 4)} if overlap is not None else {})}


def _candidate_of(target: dict, found: dict) -> dict:
    return {'logical': target['logical'], 'name': target.get('name') or '', 'columnCount': len(target.get('columnList') or []), **found}


def table_rank(source_table: dict, target_table_list: Iterable[dict], limit: int = 8, index: Optional[NameIndex] = None) -> List[dict]:
    """the tables of a target a source table most likely corresponds to, the likeliest first:
    [{ logical, name, columnCount, score, reasonList, nameScore, columnScore? }]. index: the target
    tables indexed once, when many source tables are ranked against them"""
    index = index or NameIndex(target_table_list)
    out = [_candidate_of(target, table_score(source_table, target)) for target in index.candidate_list(source_table, CANDIDATE_MAX)]
    out = [one for one in out if one['score'] > 0]
    out.sort(key=lambda one: (-one['score'], one['logical']))
    return out[:limit] if limit else out


def table_pair(source_table_list: Iterable[dict], target_table_list: Iterable[dict], score_min: float = PAIR_SCORE_MIN, candidate_count: int = 3) -> List[dict]:
    """A target table for every source table, one to one:

        [{ source: { logical, name }, target: { logical, name } | None, score, reasonList, candidateList }]

    in the order of the source tables. Every source table is ranked against the target tables, and the
    pairs taken from the likeliest down, a target table once; a source table whose likeliest table is
    taken, or not likely enough, has no target (its candidates are said, for a person to choose)."""
    source_list, target_list = list(source_table_list), list(target_table_list)
    index = NameIndex(target_list)
    ranked = {table['logical']: table_rank(table, target_list, limit=max(candidate_count, 6), index=index) for table in source_list}
    wanted = sorted(((candidate['score'], logical, candidate) for logical, candidate_list in ranked.items() for candidate in candidate_list if candidate['score'] >= score_min),
                    key=lambda one: (-one[0], one[1], one[2]['logical']))
    chosen: Dict[str, dict] = {}
    taken: set = set()
    for _, logical, candidate in wanted:
        if logical in chosen or candidate['logical'] in taken:
            continue
        chosen[logical] = candidate
        taken.add(candidate['logical'])
    out = []
    for table in source_list:
        found = chosen.get(table['logical'])
        out.append({'source': {'logical': table['logical'], 'name': table.get('name') or ''},
                    'target': {'logical': found['logical'], 'name': found['name']} if found else None,
                    'score': found['score'] if found else 0, 'reasonList': found['reasonList'] if found else [],
                    'candidateList': ranked[table['logical']][:candidate_count]})
    return out
