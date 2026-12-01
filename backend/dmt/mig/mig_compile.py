"""How a migration plan runs (doc/dmt_core_mig_plan.md#how-it-runs): its table maps, resolved against the
tables of the plan (dmt/mig/mig_plan.py MapResolver), compiled into operator nodes and actions with
dependencies. **Computed whenever the plan is read, never kept**: what a person writes is the plan, and
what an execution runs is this, frozen with it (dmt/mig/mig_exec.py).

    tableList    [{ key, source, target, match, write, rank, columnCount, fixupCount, leftCount }]
    table        { key: a map compiled: its two tables, how a row is found, every column with its
                   target, type, steps, lookup, phase (main, or fixup: written after) }
    operatorList [{ id, kind, ... }]                read / convert / write / idmap / associate / preflight
    actionList   [{ id, kind, label, group, dependsOn, operatorList, param, isPerRun? }]
    groupList    [{ id, kind, label, table?, actionIdList, dependsOn }]

What cannot be compiled is a problem of the plan (problem(level, where, message)), never an exception.
The actions before the records are the **preflight** (preflight-connection, -account, -table, -target:
what is true of the databases before anything is written), the counts after them the **post** group;
neither is the migration check, a tool of its own (doc/chk_impl.md).
"""
from __future__ import annotations

import copy
from typing import Callable, Dict, List, Optional, Tuple

from dmt.core.error import invalid
from dmt.etl import OP_DESCRIPTIVE, step_check
from dmt.run.id_range import range_list_fixed
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET
from dmt.util.ids import range_count_fit

OPTION_DEFAULT = {
    'rangeCount': 16, 'pageSize': 500, 'maxConcurrency': 8, 'retryMax': 3,
    'abnormal': {'failRate': 0.05, 'conflictRate': 0.5, 'minCount': 50},
    'stateSeparate': True, 'bypassPlugin': False,
}
STATE_COLUMN_SET = {'statecode', 'statuscode'}
GROUP_KIND_LABEL = {'preflight': 'Preflight', 'manual-before': 'Before the migration', 'idmap': 'Rows found by key', 'migrate': 'Migrate',
                    'associate': 'Associate', 'fixup': 'Fix up', 'manual-after': 'After the migration', 'post': 'Counts after'}
PLACE_LIST = ['before', 'after']

Problem = Callable[[str, str, str], None]


def option_resolve(project, option: Optional[dict]) -> dict:
    """the defaults, the config of the workspace (migPlan.*), what the plan says"""
    from dmt.core.app_config import AppConfig
    out = copy.deepcopy(OPTION_DEFAULT)
    try:
        value = AppConfig(project).get()['value']
        out['rangeCount'] = value.get('migPlan.rangeCount', out['rangeCount'])
        out['pageSize'] = value.get('migPlan.pageSize', out['pageSize'])
        out['maxConcurrency'] = value.get('migPlan.maxConcurrency', out['maxConcurrency'])
    except Exception:
        pass
    for key, value in (option or {}).items():
        if key not in OPTION_DEFAULT:
            raise invalid(f'a migration plan has no option {key}: {sorted(OPTION_DEFAULT)}')
        if value is None or value == '':
            continue
        out[key] = {**out[key], **value} if isinstance(out[key], dict) and isinstance(value, dict) else value
    return out


def manual_check(manual_list) -> List[dict]:
    """the manual steps of a plan as they may be written: [{ id, label, text, place: before | after }]"""
    out = []
    for index, one in enumerate(manual_list or []):
        if not isinstance(one, dict):
            raise invalid('a manual step is { id?, label, text, place: before | after }')
        place = one.get('place') or 'before'
        if place not in PLACE_LIST:
            raise invalid(f'the place of a manual step is one of {PLACE_LIST}')
        out.append({'id': str(one.get('id') or f'step-{index + 1}'), 'label': str(one.get('label') or 'A step done by hand'), 'text': str(one.get('text') or ''), 'place': place})
    if len({one['id'] for one in out}) != len(out):
        raise invalid('two manual steps have one id')
    return out


def _table_ref(table: dict) -> dict:
    return {'logical': table['logical'], 'entitySet': table.get('entitySet'), 'primaryId': table.get('primaryId'), 'name': table.get('name') or table['logical']}


def plan_compile(resolved_list: List[dict], target_index, choice_map: Dict[str, dict], option: dict, manual_list: List[dict], problem: Problem) -> dict:
    """The maps resolved (each { key, name, source, target: their definitions, match, write,
    matchColumnList, columnList: the entries whose columns are there, leftList }) compiled; target_index:
    the tables of the target parameter (the plan's over its database as read: what a lookup refers to)"""
    option = dict(option)
    fit = range_count_fit(option['rangeCount'])
    if fit != option['rangeCount']:
        problem('note', 'option', f'{option["rangeCount"]} ranges per table: cut into {fit}, the power of two below')
        option['rangeCount'] = fit
    map_by_target = {one['target']['logical']: one for one in resolved_list}
    table_list: List[dict] = []
    operator_list: List[dict] = []
    refer_by: Dict[str, List[Tuple[str, str]]] = {}
    for one in resolved_list:
        compiled = _table_compile(one, target_index, choice_map, map_by_target, option, problem)
        table_list.append(compiled)
        refer_by[one['key']] = [(column['lookup']['mapSource'], column['target']) for column in compiled['columnList'] if column.get('lookup') and column['lookup'].get('mapSource')]
    _rank_set(table_list, refer_by, problem)
    for table in table_list:
        operator_list.extend(_operator_list(table))
    action_list, group_list = _action_list(table_list, option, manual_list)
    return {'option': option, 'tableList': [_table_summary(table) for table in table_list], 'table': {table['key']: table for table in table_list},
            'operatorList': operator_list, 'actionList': action_list, 'groupList': group_list}


def _table_compile(one: dict, tgt_ix, choice_map: Dict[str, dict], map_by_target: Dict[str, dict], option: dict, problem: Problem) -> dict:
    src, tgt = one['source'], one['target']
    key = one['key']
    where = f'table map {one.get("name") or key}'
    match = one.get('match') or 'guid'
    write = one.get('write') or {'guid': 'create', 'key': 'none', 'pair': 'associate'}[match]
    src_column = {column['logical']: column for column in src.get('columnList') or []}
    tgt_column = {column['logical']: column for column in tgt.get('columnList') or []}
    out = {'key': key, 'source': _table_ref(src), 'target': _table_ref(tgt), 'match': match, 'write': write,
           'matchColumnList': list(one.get('matchColumnList') or []), 'columnList': [], 'readColumnList': [], 'leftList': list(one.get('leftList') or [])}
    read = {src.get('primaryId')}
    for match_column in out['matchColumnList']:
        read.add(match_column.get('source'))
    # an intersect table: its two columns are the ids of the rows it joins, found as lookups are
    rel_target = {}
    if match == 'pair':
        out['relationship'] = _relationship_compile(tgt, tgt_ix, key, problem)
        if out['relationship']:
            rel_target = {out['relationship']['column1']: out['relationship']['table1']['logical'], out['relationship']['column2']: out['relationship']['table2']['logical']}
    for entry in one.get('columnList') or []:
        process = entry.get('process') or 'undecided'
        label = entry.get('source') or entry.get('target')
        if process in ('skip', 'undecided'):
            out['leftList'].append({'column': label, 'process': process, 'reason': entry.get('reason') or ''})
            continue
        tcol = tgt_column.get(entry.get('target') or '')
        scol = src_column.get(entry['source']) if entry.get('source') else None
        if not tcol or (entry.get('source') and not scol):
            continue  # an abnormality of the plan already: the entry is left out
        if entry.get('source') == src.get('primaryId') or entry.get('target') == tgt.get('primaryId'):
            continue  # the id: written by the record's id, never as a column
        column = {'source': entry.get('source'), 'target': tcol['logical'], 'type': tcol.get('type') or '', 'stepList': [], 'phase': 'main'}
        if entry.get('source'):
            read.add(entry['source'])
        for step in entry.get('stepList') or []:
            if step.get('op') in OP_DESCRIPTIVE:
                problem('note', f'{where} · {label}', f'described, not executed: {step.get("description") or step.get("name") or step.get("op")}')
                continue
            text = step_check(step)
            if text:
                problem('error', f'{where} · {label}', text)
            column['stepList'].append(dict(step))
        if process == 'const':
            column['stepList'] = [{'op': 'const', 'value': entry.get('value')}]
        elif process == 'choice':
            mapped = choice_map.get(entry.get('choiceMap')) if entry.get('choiceMap') else entry.get('choiceMapInline')
            if not mapped:
                continue  # a problem of the plan already
            table = {str(pair.get('source')): pair.get('target') for pair in mapped.get('optionList') or []}
            column['stepList'].append({'op': 'map', 'name': entry.get('choiceMap') or 'inline', 'map': table, 'onMissing': entry.get('onMissing') or mapped.get('onMissing') or 'fail'})
        if tcol['logical'] in rel_target and process == 'copy':
            column['lookup'] = _lookup_compile({**tcol, 'targetList': [rel_target[tcol['logical']]], 'navigation': '-'}, map_by_target, tgt_ix, f'{where} · {label}', problem, entry)
            if column['lookup'] is None:
                continue
        elif tcol.get('type') in LOOKUP_TYPE_SET and process == 'copy':
            column['lookup'] = _lookup_compile(tcol, map_by_target, tgt_ix, f'{where} · {label}', problem, entry)
            if column['lookup'] is None:
                continue
        if tcol['logical'] == 'createdon' and 'overriddencreatedon' in tgt_column:
            column['target'] = 'overriddencreatedon'
            problem('note', f'{where} · createdon', 'written as overriddencreatedon, the one way to keep it')
        elif tcol['logical'] in STATE_COLUMN_SET and option.get('stateSeparate'):
            column['phase'] = 'fixup'
        elif not tcol.get('isValidForCreate', True):
            if tcol.get('isValidForUpdate', True):
                column['phase'] = 'fixup'
            else:
                problem('warning', f'{where} · {label}', f'the target column {tcol["logical"]} can be neither created nor updated: left out')
                continue
        out['columnList'].append(column)
    out['readColumnList'] = sorted(one for one in read if one)
    if match == 'key' and not out['matchColumnList']:
        problem('error', where, 'a table found by key names its match columns')
    return out


def _lookup_compile(tcol: dict, map_by_target: Dict[str, dict], tgt_ix, where: str, problem: Problem, entry: dict) -> Optional[dict]:
    candidate_list = list(tcol.get('targetList') or [])
    mapped = [logical for logical in candidate_list if logical in map_by_target]
    referred = mapped[0] if mapped else (candidate_list[0] if candidate_list else None)
    if not referred:
        problem('error', where, 'a lookup names no table it refers to')
        return None
    if len(mapped) > 1:
        problem('warning', where, f'refers to several migrated tables ({", ".join(mapped)}): {referred} is used')
    ref_map = map_by_target.get(referred)
    ref_table = ref_map['target'] if ref_map else (tgt_ix.table(referred) if tgt_ix else None)
    if not ref_table or not ref_table.get('entitySet'):
        problem('error', where, f'{referred} is neither a table of the plan nor of the target as read: copy it into the plan, or scan the target')
        return None
    navigation = (tcol.get('navigationByTarget') or {}).get(referred) or tcol.get('navigation')
    if not navigation:
        problem('error', where, f'the target column {tcol["logical"]} has no navigation property for {referred}')
        return None
    out = {'table': referred, 'entitySet': ref_table['entitySet'], 'navigation': navigation, 'strategy': 'same-id', 'onMissing': entry.get('onMissing') or 'fail'}
    if ref_map:
        out['mapSource'] = ref_map['key']
        if (ref_map.get('match') or 'guid') == 'key':
            out['strategy'] = 'idmap'
            out['idmap'] = f'idmap.{ref_map["key"]}'
    else:
        problem('warning', where, f'refers to {referred}, which is not migrated: its records must exist in the target with the same ids')
    return out


def _relationship_compile(tgt: dict, tgt_ix, key: str, problem: Problem) -> Optional[dict]:
    rel = tgt.get('relationship') or ((tgt_ix.many_to_many_by_intersect.get(tgt['logical']) if tgt_ix else None))
    if not rel:
        problem('error', f'table map {key}', f'{tgt["logical"]} is no intersect table of an N:N relationship of the target: copy it again from the target as read')
        return None
    t1 = tgt_ix.table(rel['table1']) if tgt_ix else None
    t2 = tgt_ix.table(rel['table2']) if tgt_ix else None
    if not t1 or not t2:
        problem('error', f'table map {key}', f'the tables of {rel["schema"]} are neither tables of the plan nor of the target as read')
        return None
    return {'schema': rel['schema'], 'table1': _table_ref(t1), 'table2': _table_ref(t2), 'column1': rel['column1'], 'column2': rel['column2'],
            'navigation1': rel['navigation1']}


def _rank_set(table_list: List[dict], refer_by: Dict[str, List[Tuple[str, str]]], problem: Problem) -> None:
    """the rank of a table: one past the tables it refers to by the same id; a lookup to itself or
    closing a cycle is written by the fixup, and orders nothing"""
    by_key = {table['key']: table for table in table_list}
    rank: Dict[str, int] = {}
    visiting: set = set()

    def visit(key: str) -> int:
        if key in rank:
            return rank[key]
        visiting.add(key)
        best = 0
        table = by_key[key]
        for column in table['columnList']:
            lookup = column.get('lookup') or {}
            other = lookup.get('mapSource')
            if not other or other not in by_key:
                continue
            if other == key or other in visiting:
                if column['phase'] != 'fixup':
                    column['phase'] = 'fixup'
                    problem('note', f'table map {key} · {column.get("source") or column["target"]}',
                            'a lookup to itself' if other == key else f'closes a cycle through {other}: written by the fixup, after the records exist')
                continue
            best = max(best, visit(other))
        visiting.discard(key)
        rank[key] = best + 1
        return rank[key]
    for key in by_key:
        visit(key)
    for table in table_list:
        table['rank'] = rank[table['key']]


def _operator_list(table: dict) -> List[dict]:
    key = table['key']
    out = [{'id': f'read.{key}', 'kind': 'read', 'side': 'source', 'label': f'Read {table["source"]["name"]}', 'table': table['source'],
            'columnList': table['readColumnList']}]
    if table['match'] == 'pair':
        out.append({'id': f'associate.{key}', 'kind': 'associate', 'side': 'target', 'label': f'Associate {table["target"]["name"]}', 'table': table['target'],
                    'relationship': table.get('relationship'), 'columnList': table['columnList']})
        return out
    out.append({'id': f'convert.{key}', 'kind': 'convert', 'label': f'Convert {table["source"]["name"]} → {table["target"]["name"]}', 'from': key,
                'to': table['target']['logical'], 'columnList': table['columnList']})
    if table['match'] == 'key':
        out.append({'id': f'idmap.{key}', 'kind': 'idmap', 'label': f'Find {table["target"]["name"]} by key', 'table': table['target'], 'source': table['source'],
                    'matchColumnList': table['matchColumnList']})
    if table['write'] in ('create',):
        main = [column for column in table['columnList'] if column['phase'] == 'main']
        out.append({'id': f'write.{key}', 'kind': 'write', 'side': 'target', 'label': f'Write {table["target"]["name"]}', 'table': table['target'],
                    'mode': 'create-by-key' if table['match'] == 'key' else 'create', 'compareColumnList': [column['target'] for column in main]})
    return out


def _action_list(table_list: List[dict], option: dict, manual_list: List[dict]) -> Tuple[List[dict], List[dict]]:
    action_list: List[dict] = []
    group_by: Dict[str, dict] = {}

    def group(gid: str, kind: str, label: str, table: Optional[str] = None, depends: Optional[List[str]] = None) -> dict:
        if gid not in group_by:
            group_by[gid] = {'id': gid, 'kind': kind, 'label': label, 'table': table, 'actionIdList': [], 'dependsOn': list(depends or [])}
        return group_by[gid]

    def action(aid: str, kind: str, label: str, gid: str, depends: List[str], operators: List[str], param: Optional[dict] = None, **more) -> None:
        action_list.append({'id': aid, 'kind': kind, 'label': label, 'group': gid, 'dependsOn': list(dict.fromkeys(depends)), 'operatorList': operators,
                            'param': param or {}, 'onError': {'retryMax': option['retryMax'], 'then': 'pause'}, **more})
        group_by[gid]['actionIdList'].append(aid)

    by_key = {table['key']: table for table in table_list}
    group('preflight', 'preflight', GROUP_KIND_LABEL['preflight'])
    for side in ('source', 'target'):
        action(f'preflight-connection.{side}', 'preflight-connection', f'The {side} answers', 'preflight', [], [f'preflight.connection.{side}'], {'side': side})
        action(f'preflight-account.{side}', 'preflight-account', f'The accounts of the {side} answer', 'preflight', [f'preflight-connection.{side}'], [f'preflight.account.{side}'],
               {'side': side}, isPerRun=True)
        tables = sorted({(table['source'] if side == 'source' else table['target'])['logical'] for table in table_list})
        action(f'preflight-table.{side}', 'preflight-table', f'The tables of the {side} are as the plan says', 'preflight', [f'preflight-connection.{side}'], [f'preflight.table.{side}'],
               {'side': side, 'tableList': tables})
    for table in table_list:
        if table['write'] == 'create':
            action(f'preflight-target.{table["key"]}', 'preflight-target', f'What {table["target"]["name"]} holds already', 'preflight', ['preflight-connection.target'],
                   [f'preflight.target.{table["key"]}'], {'table': table['key']})
    before = ['preflight']
    manual_before = [one for one in manual_list if (one.get('place') or 'before') == 'before']
    manual_after = [one for one in manual_list if one.get('place') == 'after']
    if manual_before:
        group('manual-before', 'manual', GROUP_KIND_LABEL['manual-before'], depends=['preflight'])
        for one in manual_before:
            action(f'manual.{one["id"]}', 'manual', one.get('label') or 'A step done by hand', 'manual-before', ['preflight'], [], {'text': one.get('text') or ''})
        before.append('manual-before')
    range_list = range_list_fixed(option['rangeCount'])
    # the tables found by key and written by nobody: their id map before what refers to them
    for table in table_list:
        if table['match'] == 'key' and table['write'] != 'create':
            group('idmap', 'idmap', GROUP_KIND_LABEL['idmap'], depends=before)
            action(f'idmap-build.{table["key"]}', 'idmap-build', f'Find the rows of {table["target"]["name"]} by key', 'idmap', before,
                   [f'read.{table["key"]}', f'idmap.{table["key"]}'], {'table': table['key']})

    def needs_of(table: dict, phase: str) -> List[str]:
        """what the records of a table need first: the id maps and the records of what they refer to"""
        out = []
        for column in table['columnList']:
            if column['phase'] != phase:
                continue
            lookup = column.get('lookup') or {}
            other = by_key.get(lookup.get('mapSource') or '')
            if not other or other['key'] == table['key'] and phase == 'main':
                continue
            if lookup.get('strategy') == 'idmap':
                out.append(f'idmap-build.{other["key"]}')
            elif other['write'] == 'create' and other['match'] != 'pair':
                if other['key'] != table['key']:
                    out.append(f'migrate.{other["key"]}')
        return out

    later: List[str] = []
    for table in sorted(table_list, key=lambda one: (one.get('rank') or 0, one['key'])):
        key = table['key']
        if table['match'] == 'pair' or table['write'] != 'create':
            continue
        gid = f'migrate.{key}'
        need = before + needs_of(table, 'main')
        group(gid, 'migrate', f'Migrate {table["target"]["name"]}', key, need)
        operators = [f'read.{key}', f'convert.{key}', f'write.{key}']
        for one in range_list:
            action(f'{gid}.{one["index"]}', 'batch-migrate', f'{table["source"]["name"]} · range {one["index"] + 1} of {one["count"]}', gid,
                   need + [f'preflight-target.{key}'], operators, {'table': key, 'range': one})
        later.append(gid)
        if table['match'] == 'key':
            group('idmap', 'idmap', GROUP_KIND_LABEL['idmap'], depends=before)
            action(f'idmap-build.{key}', 'idmap-build', f'Find the rows of {table["target"]["name"]} by key', 'idmap', [gid], [f'read.{key}', f'idmap.{key}'], {'table': key})
    for table in table_list:
        key = table['key']
        fixup = [column for column in table['columnList'] if column['phase'] == 'fixup']
        if not fixup or table['write'] != 'create':
            continue
        gid = f'fixup.{key}'
        need = needs_of(table, 'fixup')
        group(gid, 'fixup', f'Fix up {table["target"]["name"]}', key, [f'migrate.{key}'] + need)
        for one in range_list:
            action(f'{gid}.{one["index"]}', 'batch-fixup', f'{table["source"]["name"]} · range {one["index"] + 1} of {one["count"]}: {", ".join(column["target"] for column in fixup)}',
                   gid, [f'migrate.{key}.{one["index"]}'] + need, [f'read.{key}', f'convert.{key}'], {'table': key, 'range': one})
        later.append(gid)
    for table in table_list:
        if table['match'] != 'pair' or not table.get('relationship'):
            continue
        key = table['key']
        gid = f'associate.{key}'
        need = before + [dep for column in table['columnList'] for dep in needs_of({**table, 'columnList': [column]}, column['phase'])]
        group(gid, 'associate', f'Associate {table["target"]["name"]}', key, need)
        for one in range_list:
            action(f'{gid}.{one["index"]}', 'batch-associate', f'{table["source"]["name"]} · range {one["index"] + 1} of {one["count"]}', gid, need,
                   [f'read.{key}', f'associate.{key}'], {'table': key, 'range': one})
        later.append(gid)
    after = list(later) or list(before)
    if manual_after:
        group('manual-after', 'manual', GROUP_KIND_LABEL['manual-after'], depends=after)
        for one in manual_after:
            action(f'manual.{one["id"]}', 'manual', one.get('label') or 'A step done by hand', 'manual-after', after, [], {'text': one.get('text') or ''})
        after = ['manual-after']
    migrated = [table for table in table_list if table['write'] == 'create' or table['match'] == 'pair']
    if migrated:
        group('post', 'post', GROUP_KIND_LABEL['post'], depends=after)
        for table in migrated:
            key = table['key']
            own = [gid for gid in (f'migrate.{key}', f'fixup.{key}', f'associate.{key}') if gid in group_by]
            action(f'count-compare.{key}', 'count-compare', f'Every record of {table["source"]["name"]} accounted for', 'post',
                   own + (['manual-after'] if manual_after else []), [f'read.{key}'], {'table': key})
    # a dependency on a group that does not exist (nothing of it was needed) is dropped
    id_set = {one['id'] for one in action_list} | set(group_by)
    for one in action_list:
        one['dependsOn'] = [dep for dep in one['dependsOn'] if dep in id_set]
    for one in group_by.values():
        one['dependsOn'] = [dep for dep in one['dependsOn'] if dep in id_set]
    return action_list, list(group_by.values())


def _table_summary(table: dict) -> dict:
    return {'key': table['key'], 'source': table['source'], 'target': table['target'], 'match': table['match'], 'write': table['write'],
            'rank': table.get('rank'), 'columnCount': len(table['columnList']), 'fixupCount': sum(1 for column in table['columnList'] if column['phase'] == 'fixup'),
            'leftCount': len(table['leftList'])}


def action_expand(compiled: dict) -> List[dict]:
    """the actions with their dependencies on groups written out as the actions of those groups"""
    group_action = {group['id']: list(group['actionIdList']) for group in compiled.get('groupList') or []}
    out = []
    for one in compiled.get('actionList') or []:
        depends = []
        for dep in one.get('dependsOn') or []:
            depends.extend(group_action.get(dep, [dep]))
        out.append({**one, 'dependsOn': [dep for dep in dict.fromkeys(depends) if dep != one['id']]})
    return out
