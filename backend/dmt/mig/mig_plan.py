"""The migration plan (doc/dmt_core_mig_plan.md): operator nodes and actions with dependencies,
compiled from one migration schema. An item of kind mig-plan (json) of the workspace object, in the
partition of its schema; derived again, a new version.

    schema       { key, versionByKey, hash }        what it was derived from, item by item
    operatorList [{ id, kind, ... }]                read / convert / write / idmap / associate / check
    actionList   [{ id, kind, label, group, dependsOn, operatorList, param, isPerRun? }]
    groupList    [{ id, kind, label, table?, actionIdList, dependsOn }]
    tableList    [{ key, source, target, match, write, rank, columnCount, fixupCount }]
    problemList  [{ level, where, message }]       an error: not executable
"""
from __future__ import annotations

import copy
from typing import Dict, List, Optional, Tuple

from dmt.core.error import invalid, not_found
from dmt.mig.mig_schema import KIND_SCHEMA, MigSchema, SYSTEM_COLUMN_REASON, schema_check
from dmt.mig.transform import OP_DESCRIPTIVE, step_check
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET
from dmt.util.fileio import hash_data
from dmt.util.ids import guid_partition_bound_list, id_new, name_default, range_count_fit, time_now

KIND_PLAN = 'mig-plan'
PLAN_FORMAT = 'dmt.mig-plan/1'
OPTION_DEFAULT = {
    'rangeCount': 16, 'pageSize': 500, 'maxConcurrency': 8, 'retryMax': 3,
    'abnormal': {'failRate': 0.05, 'conflictRate': 0.5, 'minCount': 50},
    'stateSeparate': True, 'bypassPlugin': False, 'manualList': [],
}
STATE_COLUMN_SET = {'statecode', 'statuscode'}
GROUP_KIND_LABEL = {'checks': 'Checks before', 'manual-before': 'Before the migration', 'idmap': 'Rows found by key', 'migrate': 'Migrate',
                    'associate': 'Associate', 'fixup': 'Fix up', 'manual-after': 'After the migration', 'post': 'Checks after'}


class Problem:
    def __init__(self):
        self.list: List[dict] = []

    def add(self, level: str, where: str, message: str) -> None:
        self.list.append({'level': level, 'where': where, 'message': message})

    @property
    def error_count(self) -> int:
        return sum(1 for one in self.list if one['level'] == 'error')


def option_resolve(project, option: Optional[dict], before: Optional[dict] = None) -> dict:
    """the defaults, the config, what the plan had (its manual actions), the call"""
    from dmt.core.app_config import AppConfig
    out = copy.deepcopy(OPTION_DEFAULT)
    try:
        value = AppConfig(project).get()['value']
        out['rangeCount'] = value.get('migPlan.rangeCount', out['rangeCount'])
        out['pageSize'] = value.get('migPlan.pageSize', out['pageSize'])
        out['maxConcurrency'] = value.get('migPlan.maxConcurrency', out['maxConcurrency'])
    except Exception:
        pass
    if before:
        out['manualList'] = list(before.get('manualList') or [])
    for key, value in (option or {}).items():
        if key not in OPTION_DEFAULT:
            raise invalid(f'a plan has no option {key}: {sorted(OPTION_DEFAULT)}')
        out[key] = {**out[key], **value} if isinstance(out[key], dict) and isinstance(value, dict) else value
    return out


def _table_ref(table: dict) -> dict:
    return {'logical': table['logical'], 'entitySet': table.get('entitySet'), 'primaryId': table.get('primaryId'), 'name': table.get('name') or table['logical']}


def plan_derive(project, schema_id: str, name: str = '', option: Optional[dict] = None, plan_id: Optional[str] = None, is_saved: bool = True) -> dict:
    schema = MigSchema(project, schema_id)
    before = None
    if plan_id:
        before = project.workspace.data(plan_id)
        if before is None:
            raise not_found(f'no migration plan {plan_id}')
    option = option_resolve(project, option, (before or {}).get('option'))
    problem = Problem()
    for one in schema_check(schema):
        problem.add(one['level'], f'schema · {one["where"]}', one['message'])
    fit = range_count_fit(option['rangeCount'])
    if fit != option['rangeCount']:
        problem.add('note', 'option', f'{option["rangeCount"]} ranges per table: cut into {fit}, the power of two below')
        option['rangeCount'] = fit
    src_ix, tgt_ix = schema.index('source'), schema.index('target')
    choice_map = dict(schema.choice_map_list())
    map_list = sorted(schema.table_map_list(), key=lambda pair: pair[0])
    # the maps migrated, by source and by target table
    live = [(source, one) for source, one in map_list if not one.get('isSkipped') and one.get('target') and src_ix.table(source) and tgt_ix.table(one['target'])]
    map_by_target = {one['target']: (source, one) for source, one in live}
    for source, one in map_list:
        if one.get('isSkipped'):
            problem.add('note', f'table {source}', 'not migrated (移管対象外)' + (f': {one["reason"]}' if one.get('reason') else ''))
    table_list: List[dict] = []
    operator_list: List[dict] = []
    refer_by: Dict[str, List[Tuple[str, str]]] = {}
    for source, one in live:
        compiled = _table_compile(source, one, src_ix, tgt_ix, choice_map, map_by_target, option, problem)
        table_list.append(compiled)
        refer_by[source] = [(column['lookup']['mapSource'], column['target']) for column in compiled['columnList'] if column.get('lookup') and column['lookup'].get('mapSource')]
    _rank_set(table_list, refer_by, problem)
    for table in table_list:
        operator_list.extend(_operator_list(table))
    action_list, group_list = _action_list(table_list, option, problem)
    plan = {'format': PLAN_FORMAT, 'name': name or (before or {}).get('name') or '', 'note': (before or {}).get('note') or '',
            'schema': {'key': schema.id, 'name': schema.data.get('name') or schema.id, 'versionByKey': schema.version_by_key()},
            'source': {'database': schema.database_of('source')}, 'target': {'database': schema.database_of('target')},
            'option': option, 'tableList': [_table_summary(table) for table in table_list], 'table': {table['key']: table for table in table_list},
            'operatorList': operator_list, 'actionList': action_list, 'groupList': group_list,
            'problemList': problem.list, 'isExecutable': problem.error_count == 0 and bool(action_list), 'timeDerived': time_now()}
    if not live:
        problem.add('error', 'schema', 'no table of the schema is migrated: choose target tables first')
        plan['isExecutable'] = False
    plan['schema']['hash'] = hash_data(plan['schema']['versionByKey'])
    plan['hash'] = hash_data({key: value for key, value in plan.items() if key not in ('name', 'note', 'timeDerived', 'hash')})
    if not is_saved:
        return {'id': plan_id or '', **plan}
    pid = plan_id or id_new()
    if not plan['name']:
        plan['name'] = name_default('Plan', [one.get('name') for one in plan_list(project)])
    project.workspace.put(KIND_PLAN, pid, plan, partition=schema.partition, lang='json', name=plan['name'], path_list=[f'/mig-plan/{pid}'],
                          note='derived again' if before else 'derived')
    return plan_get(project, pid)


def _column_type(column: Optional[dict]) -> str:
    return (column or {}).get('type') or ''


def _table_compile(source: str, one: dict, src_ix, tgt_ix, choice_map: Dict[str, dict], map_by_target: Dict[str, tuple], option: dict, problem: Problem) -> dict:
    src, tgt = src_ix.table(source), tgt_ix.table(one['target'])
    where = f'table {source}'
    match = one.get('match') or 'guid'
    write = one.get('write') or {'guid': 'create', 'key': 'none', 'pair': 'associate'}[match]
    out = {'key': source, 'source': _table_ref(src), 'target': _table_ref(tgt), 'match': match, 'write': write,
           'matchColumnList': list(one.get('matchColumnList') or []), 'columnList': [], 'readColumnList': [], 'leftList': []}
    read = {src['primaryId']}
    for match_column in out['matchColumnList']:
        read.add(match_column.get('source'))
    # an intersect table: its two columns are the ids of the rows it joins, found as lookups are
    rel_target = {}
    if match == 'pair':
        out['relationship'] = _relationship_compile(src, tgt, tgt_ix, out, problem)
        if out['relationship']:
            rel_target = {out['relationship']['column1']: out['relationship']['table1']['logical'], out['relationship']['column2']: out['relationship']['table2']['logical']}
    for entry in one.get('columnList') or []:
        process = entry.get('process') or 'undecided'
        label = entry.get('source') or entry.get('target')
        if process in ('skip', 'undecided'):
            out['leftList'].append({'column': label, 'process': process, 'reason': entry.get('reason') or ''})
            continue
        tcol = tgt_ix.column(tgt['logical'], entry.get('target') or '')
        scol = src_ix.column(source, entry['source']) if entry.get('source') else None
        if not tcol or (entry.get('source') and not scol):
            continue  # a problem of the schema already
        if entry.get('source') == src['primaryId'] or entry.get('target') == tgt['primaryId']:
            continue  # the id: written by the record's id, never as a column
        column = {'source': entry.get('source'), 'target': tcol['logical'], 'type': _column_type(tcol), 'stepList': [], 'phase': 'main'}
        if entry.get('source'):
            read.add(entry['source'])
        for step in entry.get('stepList') or []:
            if step.get('op') in OP_DESCRIPTIVE:
                problem.add('note', f'{where} · {label}', f'described, not executed: {step.get("description") or step.get("name") or step.get("op")}')
                continue
            text = step_check(step)
            if text:
                problem.add('error', f'{where} · {label}', text)
            column['stepList'].append(dict(step))
        if process == 'const':
            column['stepList'] = [{'op': 'const', 'value': entry.get('value')}]
        elif process == 'choice':
            mapped = choice_map.get(entry.get('choiceMap')) if entry.get('choiceMap') else entry.get('choiceMapInline')
            if not mapped:
                continue  # a problem of the schema already
            table = {str(pair.get('source')): pair.get('target') for pair in mapped.get('optionList') or []}
            column['stepList'].append({'op': 'map', 'name': entry.get('choiceMap') or 'inline', 'map': table, 'onMissing': entry.get('onMissing') or mapped.get('onMissing') or 'fail'})
        if tcol['logical'] in rel_target and process == 'copy':
            column['lookup'] = _lookup_compile({**tcol, 'targetList': [rel_target[tcol['logical']]], 'navigation': '-'}, tgt['logical'], map_by_target, tgt_ix,
                                               f'{where} · {label}', problem, entry)
            if column['lookup'] is None:
                continue
        elif tcol.get('type') in LOOKUP_TYPE_SET and process == 'copy':
            column['lookup'] = _lookup_compile(tcol, tgt['logical'], map_by_target, tgt_ix, f'{where} · {label}', problem, entry)
            if column['lookup'] is None:
                continue
        if tcol['logical'] == 'createdon' and tgt_ix.column(tgt['logical'], 'overriddencreatedon'):
            column['target'] = 'overriddencreatedon'
            problem.add('note', f'{where} · createdon', 'written as overriddencreatedon, the one way to keep it')
        elif tcol['logical'] in STATE_COLUMN_SET and option.get('stateSeparate'):
            column['phase'] = 'fixup'
        elif not tcol.get('isValidForCreate', True):
            if tcol.get('isValidForUpdate', True):
                column['phase'] = 'fixup'
            else:
                problem.add('warning', f'{where} · {label}', f'the target column {tcol["logical"]} can be neither created nor updated: left out')
                continue
        out['columnList'].append(column)
    out['readColumnList'] = sorted(one for one in read if one)
    if match == 'key' and not out['matchColumnList']:
        problem.add('error', where, 'a table found by key names its match columns')
    return out


def _lookup_compile(tcol: dict, target_table: str, map_by_target: Dict[str, tuple], tgt_ix, where: str, problem: Problem, entry: dict) -> Optional[dict]:
    candidate_list = list(tcol.get('targetList') or [])
    mapped = [logical for logical in candidate_list if logical in map_by_target]
    referred = mapped[0] if mapped else (candidate_list[0] if candidate_list else None)
    if not referred:
        problem.add('error', where, 'a lookup names no table it refers to')
        return None
    if len(mapped) > 1:
        problem.add('warning', where, f'refers to several migrated tables ({", ".join(mapped)}): {referred} is used')
    ref_table = tgt_ix.table(referred)
    if not ref_table or not ref_table.get('entitySet'):
        problem.add('error', where, f'{referred} was not frozen with the target: freeze the target again')
        return None
    navigation = (tcol.get('navigationByTarget') or {}).get(referred) or tcol.get('navigation')
    if not navigation:
        problem.add('error', where, f'the target column {tcol["logical"]} has no navigation property for {referred}')
        return None
    out = {'table': referred, 'entitySet': ref_table['entitySet'], 'navigation': navigation, 'strategy': 'same-id', 'onMissing': entry.get('onMissing') or 'fail'}
    if referred in map_by_target:
        map_source, ref_map = map_by_target[referred]
        out['mapSource'] = map_source
        if (ref_map.get('match') or 'guid') == 'key':
            out['strategy'] = 'idmap'
            out['idmap'] = f'idmap.{map_source}'
    else:
        problem.add('warning', where, f'refers to {referred}, which is not migrated: its records must exist in the target with the same ids')
    return out


def _relationship_compile(src: dict, tgt: dict, tgt_ix, table: dict, problem: Problem) -> Optional[dict]:
    rel = tgt_ix.many_to_many_by_intersect.get(tgt['logical'])
    if not rel:
        problem.add('error', f'table {table["key"]}', f'{tgt["logical"]} is no intersect table of an N:N relationship of the target (frozen)')
        return None
    t1, t2 = tgt_ix.table(rel['table1']), tgt_ix.table(rel['table2'])
    if not t1 or not t2:
        problem.add('error', f'table {table["key"]}', f'the tables of {rel["schema"]} were not frozen with the target')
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
                    problem.add('note', f'table {key} · {column.get("source") or column["target"]}',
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


def _range_list(count: int) -> List[dict]:
    bound = guid_partition_bound_list(count)
    return [{'index': index, 'count': count, 'lo': bound[index], 'hi': bound[index + 1]} for index in range(count)]


def _action_list(table_list: List[dict], option: dict, problem: Problem) -> Tuple[List[dict], List[dict]]:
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
    group('checks', 'checks', GROUP_KIND_LABEL['checks'])
    for side in ('source', 'target'):
        action(f'check-connection.{side}', 'check-connection', f'The {side} answers', 'checks', [], [f'check.connection.{side}'], {'side': side})
        action(f'check-account.{side}', 'check-account', f'The accounts of the {side} answer', 'checks', [f'check-connection.{side}'], [f'check.account.{side}'],
               {'side': side}, isPerRun=True)
        tables = sorted({(table['source'] if side == 'source' else table['target'])['logical'] for table in table_list})
        action(f'check-schema.{side}', 'check-schema', f'The {side} is still as frozen', 'checks', [f'check-connection.{side}'], [f'check.schema.{side}'],
               {'side': side, 'tableList': tables})
    for table in table_list:
        if table['write'] == 'create':
            action(f'check-target.{table["key"]}', 'check-target', f'What {table["target"]["name"]} holds already', 'checks', ['check-connection.target'],
                   [f'check.target.{table["key"]}'], {'table': table['key']})
    before = ['checks']
    manual_before = [one for one in option.get('manualList') or [] if (one.get('place') or 'before') == 'before']
    manual_after = [one for one in option.get('manualList') or [] if one.get('place') == 'after']
    if manual_before:
        group('manual-before', 'manual', GROUP_KIND_LABEL['manual-before'], depends=['checks'])
        for index, one in enumerate(manual_before):
            action(f'manual.{one.get("id") or index}', 'manual', one.get('label') or 'A step done by hand', 'manual-before', ['checks'], [],
                   {'text': one.get('text') or ''})
        before.append('manual-before')
    range_list = _range_list(option['rangeCount'])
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
        if table['match'] == 'pair':
            continue
        if table['write'] != 'create':
            continue
        gid = f'migrate.{key}'
        need = before + needs_of(table, 'main')
        group(gid, 'migrate', f'Migrate {table["target"]["name"]}', key, need)
        operators = [f'read.{key}', f'convert.{key}', f'write.{key}']
        for one in range_list:
            action(f'{gid}.{one["index"]}', 'batch-migrate', f'{table["source"]["name"]} · range {one["index"] + 1} of {one["count"]}', gid,
                   need + ([f'check-target.{key}'] if key else []), operators, {'table': key, 'range': one})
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
        for index, one in enumerate(manual_after):
            action(f'manual.{one.get("id") or ("after-" + str(index))}', 'manual', one.get('label') or 'A step done by hand', 'manual-after', after, [],
                   {'text': one.get('text') or ''})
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
    for one in action_list:
        one['dependsOn'] = [dep for dep in one['dependsOn'] if dep in group_by or any(other['id'] == dep for other in action_list)]
    for one in group_by.values():
        one['dependsOn'] = [dep for dep in one['dependsOn'] if dep in group_by or any(other['id'] == dep for other in action_list)]
    return action_list, list(group_by.values())


def _table_summary(table: dict) -> dict:
    return {'key': table['key'], 'source': table['source'], 'target': table['target'], 'match': table['match'], 'write': table['write'],
            'rank': table.get('rank'), 'columnCount': len(table['columnList']), 'fixupCount': sum(1 for column in table['columnList'] if column['phase'] == 'fixup'),
            'leftCount': len(table['leftList'])}


# ---------- the store

def plan_get(project, pid: str, version: Optional[str] = None) -> dict:
    record = project.workspace.record(pid)
    if not record or record.get('kind') != KIND_PLAN:
        raise not_found(f'no migration plan {pid}')
    data = project.workspace.data_of_version(pid, version) if version else project.workspace.data(pid)
    data = dict(data or {})
    data['id'] = pid
    data['partition'] = record.get('partition') or ''
    data['isExample'] = data['partition'] == 'example'
    data['versionId'] = version or project.workspace.version_head(pid)
    data['versionList'] = project.workspace.version_list(pid)
    return data


def plan_summary(project, pid: str) -> dict:
    data = plan_get(project, pid)
    count = {'error': 0, 'warning': 0, 'note': 0}
    for one in data.get('problemList') or []:
        count[one['level']] = count.get(one['level'], 0) + 1
    return {'id': pid, 'name': data.get('name') or pid, 'schema': data.get('schema') or {}, 'source': data.get('source'), 'target': data.get('target'),
            'tableCount': len(data.get('tableList') or []), 'actionCount': len(data.get('actionList') or []), 'groupCount': len(data.get('groupList') or []),
            'problemCount': count, 'isExecutable': data.get('isExecutable'), 'timeDerived': data.get('timeDerived'), 'partition': data['partition'],
            'isExample': data['isExample'], 'versionId': data['versionId'], 'hash': data.get('hash')}


def plan_list(project) -> List[dict]:
    out = []
    for record in project.workspace.records(KIND_PLAN):
        try:
            out.append(plan_summary(project, record['key']))
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], 'problem': str(error)})
    return out


def plan_update(project, pid: str, patch: dict) -> dict:
    data = plan_get(project, pid)
    body = {key: value for key, value in data.items() if key not in ('id', 'partition', 'isExample', 'versionId', 'versionList')}
    for key in ('name', 'note'):
        if patch.get(key) is not None:
            body[key] = str(patch[key])
    if 'manualList' in patch:
        # manual actions are options: the plan is derived again with them
        return plan_derive(project, data['schema']['key'], option={'manualList': patch['manualList']}, plan_id=pid)
    project.workspace.put(KIND_PLAN, pid, body, lang='json', name=body.get('name') or pid, note='named')
    return plan_get(project, pid)


def plan_remove(project, pid: str) -> None:
    plan_get(project, pid)
    project.workspace.remove(pid)


def action_expand(plan: dict) -> List[dict]:
    """the actions with their dependencies on groups written out as the actions of those groups"""
    group_action = {group['id']: list(group['actionIdList']) for group in plan.get('groupList') or []}
    out = []
    for one in plan.get('actionList') or []:
        depends = []
        for dep in one.get('dependsOn') or []:
            depends.extend(group_action.get(dep, [dep]))
        out.append({**one, 'dependsOn': [dep for dep in dict.fromkeys(depends) if dep != one['id']]})
    return out
