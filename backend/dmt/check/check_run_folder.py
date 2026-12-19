"""A folder for the Migration check execution tool (doc/chk_impl_run_folder.md): **a migration check plan, and the
connections its databases are reached through, written as the config folder that tool looks for beside its
executable** (doc/chk_impl_exec_tool.md#the-config-folder), so whoever runs the check copies one folder, starts
the tool and presses Start: no plan to choose, no connection to make.

    config/
      config.yaml              mode fixed-run, the plan, the connection files of each side
      check-plan.zip           the plan: a pack of one versioned plan (dmt.check-input/1), locked
      connection/source-1.yaml, target-1.yaml, target-2.yaml   a connection file an account (dmt.resource/1);
                               a pool is its connections, each a file of its own

    run_folder_preview(project, …)   what would be written, and what keeps it from being: nothing written
    run_folder_build(project, …)     its files: { fileList: [(path inside config, bytes)], … }
    run_folder_write(…)              written as a folder, or as the bytes of a zip

**This module writes the fixed format of the input from what the Migration check keeps**: the other way round of
check_input_import.py, and beside it the one place where the two meet. It works from the specs of the actions (a
plan resolved, or the plan an execution froze), so what a table map of a migration plan means is written into the
action, and the tool judges every row as the Migration check does (rust-check-exec/tests/run_folder_test.py runs
both). An action the format cannot say is never written otherwise than it is: it is left out, said with why.
"""
from __future__ import annotations

import copy
import io
import os
import re
import shutil
import zipfile
from typing import Any, Dict, List, Optional, Tuple

import yaml

from dmt.check.check_plan import CheckPlan
from dmt.check_input.input_format import FORMAT as INPUT_FORMAT, KIND_VERSIONED_PLAN, LOGIC_OP_LIST, PLAN_OPTION_LIMIT, STEP_PARAM_BY_OP, inline_action_check, resource_check
from dmt.core.error import DmtError, conflict, invalid
from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
from dmt.plan.plan_table import version_get, version_latest
from dmt.util.ids import id_new, time_now

SIDE_LIST = ('source', 'target')
CONFIG_FORMAT = 'dmt.check-exec-config/1'
CONFIG_FILE = 'config.yaml'
PLAN_FILE = 'check-plan.zip'
# the name the folder has beside the executable, in a zip always
FOLDER_NAME = 'config'
CONTAINER_LIST = ['folder', 'zip']
# where a zip a browser downloads lies until it does
RUN_FOLDER_EXPORT = ('export', 'run-folder')
METHOD_WEBAPI = 'webapi'
# what a sign-in asks of a person, by its kind: any one of these given is enough
SECRET_BY_AUTH = {'bearer': ['token'], 'basic': ['password'], 'ntlm': ['password'], 'oauth-client-credentials': ['clientSecret'], 'entra-user': ['refreshToken', 'password']}
COLUMN_KEY_LIST = ('logical', 'name', 'type', 'choice', 'targetList', 'isRequired', 'maxLength')
TABLE_KEY_LIST = ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')
FOLDER_NAME_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


# ---------- what is run: a plan as it is read now, or the plan an execution froze

class _Run:
    """a plan resolved: its actions as specs, the tables and option sets they read"""

    def __init__(self, project, plan_id: str = '', exec_id: str = ''):
        self.project = project
        if bool(plan_id) == bool(exec_id):
            raise invalid('a folder is made of a migration check plan (plan) or of the plan an execution froze (exec)')
        if exec_id:
            from dmt.check.check_exec import CheckExec
            execution = CheckExec(project, exec_id)
            frozen = execution.frozen()
            document = frozen['document']
            self.plan = CheckPlan.of_new(project, exec_id, 'real', document)
            self.resolver = self.plan.resolver()
            self.param_list = frozen['paramList']
            self.name = document.get('name') or execution.data.get('name') or exec_id
            said = frozen.get('from') or {}
            self.origin = {'exec': exec_id, 'execName': execution.data.get('name') or exec_id, 'plan': said.get('plan'), 'planName': said.get('planName'), 'versionNumber': said.get('versionNumber'), 'isUnsaved': bool(said.get('isUnsaved'))}
            self.option = dict(frozen.get('option') or {})
            self.spec_list = list(frozen['actionList'])
            self.left_out = [{'id': one['action'], 'name': one['name'], 'why': one['why'], 'isDisabled': bool(one.get('isDisabled'))} for one in frozen.get('leftOutList') or []]
        else:
            self.plan = CheckPlan(project, plan_id)
            resolved = self.plan.resolve()
            self.resolver = resolved['resolver']
            self.param_list = resolved['paramList']
            self.name = self.plan.data.get('name') or plan_id
            version = self.plan.version_info()
            self.origin = {'plan': plan_id, 'planName': self.name, 'versionNumber': version['number'], 'isUnsaved': self.plan.is_dirty}
            self.option = dict(self.resolver.option)
            self.spec_list, self.left_out = [], []
            for one in resolved['actionList']:
                spec = resolved['specById'].get(one['id'])
                name = (one.get('resolved') or {}).get('name') or one.get('name') or self.resolver.action_label(one)
                if one.get('isDisabled'):
                    self.left_out.append({'id': one['id'], 'name': name, 'why': 'switched off', 'isDisabled': True})
                elif not spec:
                    error = next((each['message'] for each in one.get('problemList') or [] if each['level'] == 'error'), '')
                    self.left_out.append({'id': one['id'], 'name': name, 'why': one.get('leftOutWhy') or error or 'it cannot be resolved', 'isDisabled': False})
                else:
                    self.spec_list.append(spec)
        self.option_said = dict(self.plan.data.get('option') or {})
        self.param_by_id = {one['id']: one for one in self.param_list}

    def definition(self, side: dict) -> dict:
        """the table a side reads, as rows of it are read"""
        table = self.resolver.tables.get(str(side.get('tableId') or ''))
        version = (version_get(table, side.get('version')) or version_latest(table)) if table else None
        if not version:
            raise invalid(f'its table {(side.get("table") or {}).get("logical") or ""} is not in the plan')
        return self.resolver.readable_of(side['param'], version['definition'])

    def referred(self, param: str, logical: str) -> Optional[dict]:
        found = self.resolver.table_read(param, logical)
        return self.resolver.readable_of(param, found) if found else None

    def action_written(self, aid: str) -> dict:
        return self.plan.action_find(aid) or {}


def _pair_of(spec: dict) -> str:
    return f'{spec["source"]["param"]}:{spec["target"]["param"]}'


# ---------- an action, in the format of the input

def _table_of(definition: dict) -> dict:
    out = {key: definition[key] for key in TABLE_KEY_LIST if definition.get(key) not in (None, '')}
    out['columnList'] = [{**{key: copy.deepcopy(column[key]) for key in COLUMN_KEY_LIST if column.get(key) not in (None, '', [])}, **({'isValidForRead': False} if column.get('isValidForRead') is False else {})}
                         for column in definition.get('columnList') or []]
    return out


def _side_of(run: _Run, side: dict, referred_list: List[str]) -> dict:
    """a side of an action: its table whole, the tables its lookups compared by their records refer to, the
    option sets their columns use"""
    param = side['param']
    table = _table_of(run.definition(side))
    out: Dict[str, Any] = {'table': table}
    referred = [_table_of(found) for found in (run.referred(param, logical) for logical in dict.fromkeys(referred_list) if logical != table.get('logical')) if found]
    if referred:
        out['referredList'] = referred
    choice_by = run.resolver.choice_by(param)
    name_list = dict.fromkeys(column['choice'] for one in [table, *referred] for column in one['columnList'] if column.get('choice'))
    choice_list = [{'name': name, **({'displayName': choice_by[name]['displayName']} if choice_by[name].get('displayName') else {}), 'isGlobal': bool(choice_by[name].get('isGlobal')),
                    'optionList': [{'value': option.get('value'), 'label': str(option.get('label') or '')} for option in choice_by[name].get('optionList') or []]} for name in name_list if name in choice_by]
    if choice_list:
        out['choiceList'] = choice_list
    out['from'] = {'kind': 'database', **({'databaseName': run.param_by_id[param]['name']} if (run.param_by_id.get(param) or {}).get('name') else {})}
    return out


def _step_list_of(step_list: Optional[List[dict]], what: str) -> List[dict]:
    """steps as the format says them; one it does not say cannot be left out: the value would be another"""
    out = []
    for step in step_list or []:
        op = step.get('op')
        if op not in STEP_PARAM_BY_OP:
            raise invalid(f'{what} goes through the step {op}, which the execution tool does not have')
        out.append({'op': op, **{key: copy.deepcopy(step[key]) for key in (said.rstrip('!') for said in STEP_PARAM_BY_OP[op]) if step.get(key) is not None}})
    return out


def _pair_said(pair: dict) -> dict:
    step_list = _step_list_of(pair.get('stepList'), f'the column {pair.get("source")} rows are found by')
    return {'source': pair['source'], 'target': pair['target'], **({'stepList': step_list} if step_list else {})}


def _logic_said(node: dict, leaf) -> dict:
    return {'op': node['op'], 'itemList': [_logic_said(one, leaf) for one in node.get('itemList') or []]} if node.get('op') in LOGIC_OP_LIST and 'itemList' in node else leaf(node)


def _identify_of(identify: dict) -> dict:
    by = identify.get('by') or 'guid'
    if by == 'guid':
        return {'by': 'guid'}
    if by == 'expression':
        return {'by': 'expression', 'expression': _logic_said(identify['expression'], _pair_said)}
    return {'by': 'key', 'columnList': [_pair_said(one) for one in identify.get('columnList') or []]}


def _map_of(run: _Run, ref: dict, compiled: Optional[dict]) -> dict:
    """an option set mapping a rule goes through, written into the rule: { optionList, onMissing }"""
    if ref.get('from') != 'mig-plan':
        found, why = run.resolver.choice_map_get(ref)
        if not found:
            raise invalid(why or 'its option set mapping is not there')
        return {'optionList': [{'source': one.get('source'), 'target': one.get('target')} for one in found.get('optionList') or []], 'onMissing': found.get('onMissing') or 'fail'}
    # one of a migration plan: as it was when the action was resolved (the plan an execution froze follows none)
    step = next((one for one in (compiled or {}).get('stepList') or [] if one.get('op') == 'map'), None)
    if not step:
        raise invalid('the option set mapping of its migration plan is not there')
    return {'optionList': [{'source': int(key) if re.fullmatch(r'-?\d+', str(key)) else key, 'target': value} for key, value in (step.get('map') or {}).items()], 'onMissing': step.get('onMissing') or 'fail'}


def _rule_of(run: _Run, rule: dict, compiled: Optional[dict], left_out: Optional[dict]) -> dict:
    compare = rule.get('compare') or 'same'
    column = rule.get('source') or rule.get('target') or ''
    out = {key: rule[key] for key in ('source', 'target') if rule.get(key)}
    note = {'note': str(rule['note'])} if rule.get('note') else {}
    # left out of the check here (what it needs is not there), or a pipeline that abandons its column: not compared there either
    if left_out:
        return {**out, 'compare': 'ignore', 'reason': str(left_out.get('why') or 'left out of the plan'), **note}
    if compare == 'ignore' or any(step.get('op') == 'abandon' for step in rule.get('stepList') or []):
        return {**out, 'compare': 'ignore', **({'reason': str(rule['reason'])} if rule.get('reason') else {}), **note}
    out['compare'] = compare
    if compare == 'pipeline':
        def comparison_of(said: dict) -> dict:
            made = {key: said[key] for key in ('test', 'as') if said.get(key)}
            for key in ('stepList', 'targetStepList'):
                step_list = _step_list_of(said.get(key), f'the column {column}')
                if step_list:
                    made[key] = step_list
            return made
        if rule.get('match'):
            out['match'] = _logic_said(rule['match'], lambda leaf: {**{key: leaf[key] for key in SIDE_LIST if leaf.get(key)}, **comparison_of(leaf)})
        else:
            out.update(comparison_of(rule))
    elif compare == 'lookup':
        lookup = rule.get('lookup') or {}
        by = lookup.get('by') or 'id'
        out['lookup'] = {'by': by}
        if by == 'id' and lookup.get('isNameChecked'):
            out['lookup']['isNameChecked'] = True
        if by == 'record':
            table = {side: lookup['table'][side] for side in SIDE_LIST if (lookup.get('table') or {}).get(side)}
            out['lookup'].update({**({'table': table} if table else {}), 'match': _logic_said(lookup.get('match') or {}, lambda leaf: {'source': leaf.get('source'), 'target': leaf.get('target')})})
    elif compare == 'choice':
        choice = rule.get('choice') or {}
        by = choice.get('by') or 'value'
        out['choice'] = {'by': by, **({'map': _map_of(run, choice.get('map') or {}, compiled)} if by == 'map' else {})}
    return {**out, **note}


def action_format(run: _Run, spec: dict) -> dict:
    """an action of the Migration check as the format of the input says it, whole; refused (invalid) when the
    format has no words for it"""
    written = run.action_written(spec['id'])
    out: Dict[str, Any] = {'id': spec['id'], 'name': spec.get('name') or '', 'check': spec['kind']}
    if written.get('note'):
        out['note'] = str(written['note'])
    compiled_by = {one.get('id'): one for one in spec.get('columnList') or []}
    left_by = {one.get('index'): one for one in spec.get('leftOutList') or []}
    rule_list = list(spec.get('ruleList') or [])
    referred: Dict[str, List[str]] = {'source': [], 'target': []}
    for index in range(len(rule_list)):
        lookup = (compiled_by.get(f'c{index}') or {}).get('lookup') or {}
        for read in (compiled_by.get(f'c{index}') or {}).get('recordRead') or []:
            referred[read['side']].append(read['key'])
        for side in SIDE_LIST:
            logical = (lookup.get(f'{side}Table') or {}).get('logical')
            if lookup.get('by') == 'record' and logical:
                referred[side].append(logical)
    for side in SIDE_LIST:
        out[side] = _side_of(run, spec[side], referred[side])
    for key in ('filter', 'targetFilter'):
        if spec.get(key):
            out[key] = copy.deepcopy(spec[key])
    if spec['kind'] == 'row-compare':
        if spec.get('rowSet'):
            out['rowSet'] = {'idList': list(spec['rowSet'].get('idList') or [])}
        out['identify'] = _identify_of(spec['identify'])
        out['columnList'] = [_rule_of(run, rule, compiled_by.get(f'c{index}'), left_by.get(index)) for index, rule in enumerate(rule_list)]
        if written.get('batchSize'):
            out['batchSize'] = int(written['batchSize'])
    return inline_action_check(out)


# ---------- the connections

def connection_describe(project, connection: dict) -> dict:
    """a connection as the folder would hold it: whom it reaches as, what it lacks for the tool to use it
    (why: it cannot), whether its sign-in is kept here (secret: none needed | kept | machine: read from this
    machine's environment, never carried | lacking)"""
    auth = connection.get('auth') or {}
    kind = auth.get('kind') or 'none'
    state = connection.get('secretState') or {}
    wanted = SECRET_BY_AUTH.get(kind) or []
    secret = 'none' if not wanted else 'kept' if any(state.get(key) == 'stored' for key in wanted) else 'machine' if any(state.get(key) for key in wanted) else 'lacking'
    why = ''
    if connection.get('method') != METHOD_WEBAPI:
        why = 'it reaches a local database of this workspace: the execution tool reaches a database through the Dataverse Web API alone'
    elif not re.match(r'^https?://', str(connection.get('url') or '')):
        why = 'it names no url of a database yet (its environment is not chosen)'
    user = str(auth.get('user') or '') or (f'app {auth["clientId"]}' if auth.get('clientId') else '')
    return {'id': connection['id'], 'name': connection.get('name') or connection['id'], 'url': connection.get('url') or '', 'method': connection.get('method'), 'authKind': kind, 'user': user, 'secret': secret, 'why': why}


def through_list(project, param: dict) -> List[dict]:
    """what a side may be reached through, each { kind: pool | connection, id, name, workerPerConnection?,
    connectionList, why, isOther }: the pools and the connections of its database, then the others of the workspace
    (isOther: of another database, or the side is bound to none): a plan tried on one database is handed on to run on
    another, whose connection a person chooses knowing so"""
    database = str(param.get('database') or '') if not param.get('isMissing') else ''
    found = next((one for one in DatabaseStore(project).list() if one['id'] == database), None) if database else None
    connection_by = {one['id']: one for one in ConnectionStore(project).list()}
    out = []
    for pool in PoolStore(project).list():
        is_other = not found or pool.get('database') != found['id']
        described = [connection_describe(project, connection_by[one]) for one in pool.get('connectionList') or [] if one in connection_by]
        bad = next((one for one in described if one['why']), None)
        why = 'it holds no connection' if not described else f'{bad["name"]}: {bad["why"]}' if bad else ''
        out.append({'kind': 'pool', 'id': pool['id'], 'name': pool.get('name') or pool['id'], 'workerPerConnection': int(pool.get('workerPerConnection') or 1), 'connectionList': described, 'why': why, 'isOther': is_other})
    for connection in connection_by.values():
        is_other = not found or connection['id'] not in (found.get('connectionList') or [])
        described = connection_describe(project, connection)
        out.append({'kind': 'connection', 'id': connection['id'], 'name': described['name'], 'connectionList': [described], 'why': described['why'], 'isOther': is_other})
    return sorted(out, key=lambda one: one['isOther'])


def _through_default(param: dict, offered: List[dict]) -> Optional[dict]:
    """what the plan reaches the side through, whether the tool can use it or not (its why says so: never another put in
    its place unsaid); when that is gone, the first of its database the tool can use; never one of another database,
    which a person chooses"""
    wanted = ('pool', param['pool']) if param.get('pool') else ('connection', str(param.get('connection') or ''))
    found = next((one for one in offered if (one['kind'], one['id']) == wanted), None)
    return found or next((one for one in offered if not one['why'] and not one['isOther']), None)


def _connection_file(project, connection_id: str, worker: Optional[int], is_secret_taken: bool) -> bytes:
    """a connection as its resource file (what Export… writes of it), with how many requests it carries at once when
    the plan or its pool says, and its secrets when they are taken"""
    from dmt.file.file_pack import pack_build, pack_bytes_build
    pack = copy.deepcopy(pack_build(project, connection_id, include_secret=is_secret_taken))
    if worker:
        main = next(one for one in pack['itemList'] if not one.get('part') and one.get('kind') == 'connection')
        main['data'] = {**main['data'], 'option': {**(main['data'].get('option') or {}), 'workerPerConnection': int(worker)}}
    return pack_bytes_build(pack, 'yaml')[0]


# ---------- the folder

def _quoted(value: Any) -> str:
    """a value on one line of YAML, whatever it holds"""
    return yaml.safe_dump(value, allow_unicode=True, default_style='"', width=100000).strip()


def config_text(description: str, plan_id: str, file_by_side: Dict[str, List[str]], said_by_side: Dict[str, str], is_secret_in: bool) -> str:
    """config.yaml, said in English and Japanese to whoever opens it"""
    line = ['# The config folder of the Migration check execution tool, prepared by db-migration-tool.',
            '# 移行検証実行ツールの設定フォルダー（db-migration-tool で作成）',
            '#',
            '# Put this folder, named "config", beside MigrationCheckExec.exe and start the tool: the check plan and the',
            '# connections below are filled in, and each Start writes its results into a new folder of this one.',
            '# このフォルダーを「config」という名前のまま MigrationCheckExec.exe と同じフォルダーに置いて、ツールを起動',
            '# してください。下の検証計画と接続が設定された状態で開き、「開始」のたびに結果の新しいフォルダーが作られます。']
    if is_secret_in:
        line += ['#',
                 '# THE CONNECTION FILES HOLD PASSWORDS OR KEYS IN CLEAR: whoever has this folder can use them. Delete it when done.',
                 '# 接続ファイルにはパスワードやキーが平文で入っています。このフォルダーを持つ人は誰でも使えます。使い終わったら削除してください。']
    line += ['', f'format: {CONFIG_FORMAT}', 'mode: fixed-run']
    if description:
        line.append(f'description: {_quoted(description)}')
    line += ['plan:', f'  file: {PLAN_FILE}', f'  id: {_quoted(plan_id)}', 'connection:']
    for side in SIDE_LIST:
        line.append(f'  # {said_by_side[side]}'.replace('\n', ' ').replace('\r', ' '))
        line += [f'  {side}:', *[f'    - {name}' for name in file_by_side[side]]]
    return '\n'.join(line) + '\n'


def _described(project, run: _Run, pair: str = '') -> Tuple[str, List[dict], List[dict]]:
    """(the pair of databases chosen, the pairs there are, the actions of the one chosen, each in the format or with why not)"""
    pair_by: Dict[str, dict] = {}
    for spec in run.spec_list:
        key = _pair_of(spec)
        one = pair_by.setdefault(key, {'id': key, 'source': {'param': spec['source']['param'], 'name': (run.param_by_id.get(spec['source']['param']) or {}).get('name') or ''},
                                       'target': {'param': spec['target']['param'], 'name': (run.param_by_id.get(spec['target']['param']) or {}).get('name') or ''}, 'actionCount': 0})
        one['actionCount'] += 1
    if pair and pair not in pair_by:
        raise invalid(f'no action of the plan reads the databases {pair.replace(":", " and ")}')
    chosen = pair or (max(pair_by.values(), key=lambda one: one['actionCount'])['id'] if pair_by else '')
    action_list = []
    for spec in run.spec_list:
        one = {'id': spec['id'], 'name': spec.get('name') or spec['id'], 'kind': spec['kind'], 'source': spec['source']['table'].get('name') or spec['source']['table']['logical'],
               'target': spec['target']['table'].get('name') or spec['target']['table']['logical'], 'pair': _pair_of(spec), 'why': '', 'format': None, 'ruleLeftOutCount': len(spec.get('leftOutList') or [])}
        if one['pair'] == chosen:
            try:
                one['format'] = action_format(run, spec)
            except DmtError as error:
                one['why'] = error.message
        action_list.append(one)
    return chosen, list(pair_by.values()), action_list


def run_folder_preview(project, plan: str = '', exec_id: str = '', pair: str = '') -> dict:
    """What a folder of a plan (or of the plan an execution froze) would hold, nothing written: { name, origin,
    pair, pairList, actionList: [{ id, name, kind, source, target, why }] (those of the pair chosen; why: it cannot be
    written), leftOutList (not run here either), otherCount (actions of other databases), sideList: [{ side, param, name,
    throughList, chosen, isMissing? }] }: chosen is what the plan uses, even one the tool cannot use (its why)"""
    run = _Run(project, plan, exec_id)
    chosen, pair_list, action_list = _described(project, run, pair)
    side_list = []
    for side, param_id in zip(SIDE_LIST, chosen.split(':') if chosen else ('', '')):
        param = run.param_by_id.get(param_id) or {}
        offered = through_list(project, param) if param else []
        default = _through_default(param, offered)
        side_list.append({'side': side, 'param': param_id, 'database': param.get('database'), 'name': param.get('name') or '', **({'isMissing': True} if param.get('isMissing') else {}), 'throughList': offered,
                          'chosen': {'kind': default['kind'], 'id': default['id']} if default else None})
    return {'name': run.name, 'origin': run.origin, 'pair': chosen, 'pairList': pair_list, 'leftOutList': run.left_out, 'otherCount': sum(1 for one in action_list if one['pair'] != chosen),
            'actionList': [{key: value for key, value in one.items() if key not in ('format', 'pair')} for one in action_list if one['pair'] == chosen], 'sideList': side_list}


def run_folder_build(project, plan: str = '', exec_id: str = '', pair: str = '', through: Optional[dict] = None, action_list: Optional[List[str]] = None, description: str = '',
                     is_secret_taken: bool = True) -> dict:
    """The files of the folder: { fileList: [(path inside it, bytes)], actionCount, connectionCount, secretLackList,
    isSecretIn }. through: { source: { kind: pool | connection, id }, target: … } (none: as the preview chooses);
    action_list: the ids of the actions written (none: every one that can be)"""
    from dmt.check_input.input_pack import pack_bytes
    run = _Run(project, plan, exec_id)
    chosen, _pair_list, described = _described(project, run, pair)
    of_pair = [one for one in described if one['pair'] == chosen]
    if action_list is not None:
        unknown = [one for one in action_list if one not in {each['id'] for each in of_pair}]
        if unknown:
            raise invalid(f'the plan has no action {unknown[0]} to run on these databases')
    taken = [one for one in of_pair if (one['id'] in action_list if action_list is not None else not one['why'])]
    if not taken:
        raise invalid('a folder runs one action at least: choose which')
    bad = next((one for one in taken if one['why']), None)
    if bad:
        raise invalid(f'the action {bad["name"]} cannot be run by the execution tool: {bad["why"]}')
    # the connections of each side, a file an account
    file_list: List[Tuple[str, bytes]] = []
    file_by_side: Dict[str, List[str]] = {}
    said_by_side: Dict[str, str] = {}
    lack_list: List[dict] = []
    is_secret_in = False
    for side, param_id in zip(SIDE_LIST, chosen.split(':')):
        param = run.param_by_id.get(param_id) or {}
        offered = through_list(project, param)
        ref = (through or {}).get(side)
        found = next((one for one in offered if (one['kind'], one['id']) == (str(ref.get('kind') or ''), str(ref.get('id') or ''))), None) if ref else _through_default(param, offered)
        if not found:
            raise invalid(f'the {side} is reached through nothing the execution tool can use: choose a connection or a pool of it')
        if found['why']:
            raise invalid(f'the {found["kind"]} {found["name"]} of the {side} cannot be used by the execution tool: {found["why"]}')
        # how much each connection carries: as the plan says of what it reaches the side through itself, else as the pool says
        is_own = (found['kind'] == 'pool' and param.get('pool') == found['id']) or (found['kind'] == 'connection' and not param.get('pool') and param.get('connection') == found['id'])
        worker = (param.get('workerPerConnection') if is_own else None) or found.get('workerPerConnection')
        file_by_side[side] = []
        for index, one in enumerate(found['connectionList'], 1):
            name = f'connection/{side}-{index}.yaml'
            file_by_side[side].append(name)
            file_list.append((name, _connection_file(project, one['id'], worker, is_secret_taken)))
            if one['secret'] == 'kept' and is_secret_taken:
                is_secret_in = True
            elif one['secret'] != 'none':
                lack_list.append({'side': side, 'name': one['name'], 'secret': one['secret']})
        count = len(found['connectionList'])
        said_by_side[side] = (f'the pool {found["name"]}: {count} connection{"" if count == 1 else "s"}' if found['kind'] == 'pool' else f'the connection {found["name"]}') + (f' of {param["name"]}' if param.get('name') else '')
    # the plan, kept as it is: one version, whole
    now = time_now()
    option = {key: run.option[key] for key in ('batchSize', 'pageSize', 'retryMax') if run.option.get(key)}
    option.update({key: value for key, value in run.option_said.items() if key in PLAN_OPTION_LIMIT and value not in (None, '')})
    origin = run.origin
    note = f'Written from {"the execution " + origin["execName"] + " of " if origin.get("exec") else ""}the migration check plan {origin.get("planName") or run.name}' + (
        f', version {origin["versionNumber"]}' if origin.get('versionNumber') else '') + (' with changes not saved' if origin.get('isUnsaved') else '') + '.'
    side_name = [(run.param_by_id.get(one) or {}).get('name') or one for one in chosen.split(':')]
    plan_id = id_new()
    resource = resource_check({'format': INPUT_FORMAT, 'kind': KIND_VERSIONED_PLAN, 'id': plan_id, 'name': run.name, 'timeCreated': now, 'timeUpdated': now, 'versionList': [
        {'time': now, 'note': note, 'isLocked': True, 'plan': {'name': run.name, 'description': str(run.plan.data.get('description') or ''), 'note': note, 'source': {'name': side_name[0]}, 'target': {'name': side_name[1]},
                                                               'option': option, 'actionList': [one['format'] for one in taken]}}]})
    plan_bytes, _manifest = pack_bytes([resource], run.name, note, is_locked=True)
    text = config_text(description.strip(), plan_id, file_by_side, said_by_side, is_secret_in)
    return {'fileList': [(CONFIG_FILE, text.encode('utf-8')), (PLAN_FILE, plan_bytes), *file_list], 'name': run.name, 'actionCount': len(taken), 'connectionCount': len(file_list), 'secretLackList': lack_list, 'isSecretIn': is_secret_in}


def folder_name_check(name: str) -> str:
    said = str(name or '').strip() or FOLDER_NAME
    if FOLDER_NAME_FORBIDDEN.search(said) or said in ('.', '..') or said.rstrip(' .') != said or len(said) > 120:
        raise invalid('the name of the folder cannot contain < > : " / \\ | ? *, nor end with a dot or a space')
    return said


def run_folder_write_folder(file_list: List[Tuple[str, bytes]], parent: str, name: str = '') -> str:
    """The folder written into a folder there is, whole or not at all: made beside under a name of its own, then
    renamed. **One there already that holds anything is never written into**: it may hold the results of runs"""
    parent = os.path.realpath(os.path.expanduser(str(parent or '')))
    if not parent or not os.path.isdir(parent):
        raise invalid(f'there is no folder {parent} to write into')
    target = os.path.join(parent, folder_name_check(name))
    if os.path.lexists(target) and (not os.path.isdir(target) or os.listdir(target)):
        raise conflict(f'{target} is there already and is not empty: it may hold the results of runs, so nothing of it is replaced. Give the folder another name, or choose another place')
    making = os.path.join(parent, f'.{os.path.basename(target)}-{id_new()}')
    try:
        for path, data in file_list:
            full = os.path.join(making, *path.split('/'))
            os.makedirs(os.path.dirname(full), exist_ok=True)
            # a connection file may hold a password: this user's alone, where the system knows users
            with os.fdopen(os.open(full, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600 if path.startswith('connection/') else 0o644), 'wb') as stream:
                stream.write(data)
        if os.path.isdir(target):
            os.rmdir(target)
        os.rename(making, target)
    finally:
        if os.path.isdir(making):
            shutil.rmtree(making, ignore_errors=True)
    return target


def run_folder_zip(file_list: List[Tuple[str, bytes]]) -> bytes:
    """the same as a zip holding the folder `config`: extracted beside the executable, it is in its place"""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, data in file_list:
            archive.writestr(f'{FOLDER_NAME}/{path}', data)
    return stream.getvalue()


def zip_file_name(name: str) -> str:
    text = FOLDER_NAME_FORBIDDEN.sub('-', str(name or '')).strip(' .-')[:100]
    return f'{text or "check"} (config).zip'
