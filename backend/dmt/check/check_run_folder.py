"""A folder for the Migration check execution tool (doc/chk_impl_run_folder.md): **a migration check plan, and the
connections its databases are reached through, written as plain YAML files into the folder that tool works in**
(doc/chk_impl_exec_tool.md#the-config-file): a `config.yaml` naming a folder of connection files, a folder of plan
files and a folder of results. Whoever runs the check puts the tool into the folder, starts it, chooses the plan and
ticks the connections of each side: nothing is made there, and every file may be changed by hand.

    {folder}/
      config.yaml                  which folders: connectionFolder, planFolder, outputFolder (dmt.check-exec-config/2)
      01.コネクション/{name}.yaml    a connection file an account (dmt.resource/1); a pool is its connections, each a file
      02.検証計画/{name}.yaml        the plan: one versioned plan of the fixed format (dmt.check-input/1), a YAML file
      03.アウトプット/               where the tool writes its results: {folder of the plan}/{time of the run}

    run_folder_preview(project, …)   what would be written, and what keeps it from being: nothing written
    run_folder_build(project, …)     its files: { entryList: [{ kind, name, data }], … }
    run_folder_write_folder(…)       written as a folder of its own; run_folder_write_into(…): its plan and its
                                     connections into a folder of the tool there is; run_folder_zip(…): as a zip

No file is a pack and no name is an id: a file is named as a person would (the name of the plan, the name of the
connection), and the tool tells what a file is by what it holds.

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
# the config file of the tool (rust-check-exec/core/src/config.rs reads it; config_text writes the same text as it does)
CONFIG_FORMAT = 'dmt.check-exec-config/2'
CONFIG_FILE = 'config.yaml'
# the folders of a folder of the tool, as they are named when a person names none
FOLDER_DEFAULT = {'connection': '01.コネクション', 'plan': '02.検証計画', 'output': '03.アウトプット'}
FOLDER_KEY = {'connection': 'connectionFolder', 'plan': 'planFolder', 'output': 'outputFolder'}
OUTPUT_FIELD_LIST = ('shown', 'fixed', 'hidden')
SAME_CELL_LIST = ('value', 'equal')
# the name a folder of the tool has when a person gives it none
FOLDER_NAME = 'MigrationCheck'
# folder: a folder of the tool of its own; into: the plan and the connections into one there is; zip: the folder as a zip
CONTAINER_LIST = ['folder', 'into', 'zip']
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

def _quoted(text: Any) -> str:
    """a text of a YAML file between double quotes (as the tool writes it: config.rs quoted)"""
    return '"' + str(text).replace('\\', '\\\\').replace('"', '\\"') + '"'


def config_text(description: str = '', folder: Optional[Dict[str, str]] = None, output_field: str = 'shown', excel_same_cell: str = 'value', is_auto_excel: bool = True) -> str:
    """config.yaml, every key said above it in English and Japanese: **the very text the tool writes when it prepares
    a folder itself** (rust-check-exec/core/src/config.rs config_text; run_folder_test.py holds the two together)"""
    said = {**FOLDER_DEFAULT, **(folder or {})}
    return ''.join([
        '# The config file of the Migration check execution tool (MigrationCheckExec): it stands beside the executable.\n',
        '# 移行検証実行ツール（MigrationCheckExec）の設定ファイルです。実行ファイルと同じフォルダーに置きます。\n',
        '# A path is relative to this folder (01.xxx, sub/folder, ../shared), or whole (D:\\work\\output).\n',
        '# パスは、このフォルダーからの相対パス（01.xxx、sub/folder、../shared）、または絶対パス（D:\\work\\output）で書きます。\n',
        f'format: {CONFIG_FORMAT}\n\n',
        '# What this folder is for, shown on the first page (optional).\n# このフォルダーの用途。最初の画面に表示されます（省略可）。\n',
        f'description: {_quoted(description)}\n\n',
        '# The folder of the connection files (yaml). Every connection file in it is listed; a connection made in the tool is saved here.\n',
        '# コネクションファイル（yaml）のフォルダー。この中のコネクションファイルが一覧に表示されます。ツールで作成したコネクションもここに保存されます。\n',
        f'connectionFolder: {_quoted(said["connection"])}\n\n',
        '# The folder of the check plan files (yaml). Every plan file in it is listed. A file may have any name.\n',
        '# 検証計画ファイル（yaml）のフォルダー。この中の計画ファイルが一覧に表示されます。ファイル名は自由です。\n',
        f'planFolder: {_quoted(said["plan"])}\n\n',
        '# The folder the results are written under: {outputFolder}/{folder of the plan}/{time of the run}.\n',
        '# The folder of a plan is its name, unless its plan file says outputFolder (a path relative to this folder).\n',
        '# 結果の出力先フォルダー：{outputFolder}/{計画のフォルダー}/{実行日時}。\n',
        '# 計画のフォルダーは計画名です。計画ファイルに outputFolder（このフォルダーからの相対パス）があれば、そちらになります。\n',
        f'outputFolder: {_quoted(said["output"])}\n\n',
        '# The output folder on the first page: shown (filled in, another may be chosen), fixed (shown, not changed), hidden (not shown).\n',
        '# 最初の画面の出力先フォルダー：shown（入力済みで表示、変更可）、fixed（表示、変更不可）、hidden（表示しない）。\n',
        f'outputFolderField: {output_field}\n\n',
        '# A cell with nothing wrong in an Excel workbook exported: value (what it holds), equal (＝). Chosen again when exporting.\n',
        '# エクスポートする Excel の、問題のないセル：value（値を書く）、equal（＝ と書く）。エクスポート時に変更できます。\n',
        f'excelSameCell: {excel_same_cell}\n\n',
        '# When a check item ends, an Excel workbook of its rows with problems is written at once: true, false.\n',
        '# It goes into the folder the check item names in its plan file (outputFolder, relative to the output folder), else into export/ of the run.\n',
        '# 検証項目が終わるたびに、問題のある行の Excel ブックを自動で書き出します：true、false。\n',
        '# 保存先は、計画ファイルで検証項目に指定したフォルダー（outputFolder、出力フォルダーからの相対パス）、指定がなければ実行のフォルダーの export/ です。\n',
        f'autoExcel: {"true" if is_auto_excel else "false"}\n',
    ])


def file_name_safe(name: Any, fallback: str = 'file') -> str:
    """a name a person gave a thing, as the name of a file: what no file system takes replaced, never empty"""
    text = FOLDER_NAME_FORBIDDEN.sub('_', str(name or '')).strip().strip('.').strip()[:80].strip()
    return text or fallback


def file_name_check(name: Any, what: str) -> str:
    """the name of a YAML file a person gave: as it is, `.yaml` after it when it has no such ending; refused when a
    file system would not take it (never changed unsaid)"""
    said = str(name or '').strip()
    if said.lower().endswith(('.yaml', '.yml')):
        said = said[:said.rindex('.')]
    if not said or FOLDER_NAME_FORBIDDEN.search(said) or said in ('.', '..') or said.rstrip(' .') != said or len(said) > 120:
        raise invalid(f'the name of the file of {what} cannot be empty, contain < > : " / \\ | ? *, nor end with a dot or a space')
    return f'{said}.yaml'


def _name_free(name: str, taken: set) -> str:
    """a file name no other file of the folder has: (2), (3)… before its ending when it is taken (told apart as
    Windows tells names apart: whatever their case)"""
    stem = name[:name.rindex('.')]
    out, count = name, 2
    while out.lower() in taken:
        out = f'{stem} ({count}).yaml'
        count += 1
    taken.add(out.lower())
    return out


def _folder_said(folder: Optional[Dict[str, str]]) -> Dict[str, str]:
    """the three folders of a folder of the tool, as said or by their names of every day: paths relative to it"""
    out = {}
    for key, default in FOLDER_DEFAULT.items():
        said = str((folder or {}).get(key) or '').strip().replace('\\', '/').strip('/') or default
        part_list = said.split('/')
        if os.path.isabs(said) or re.match(r'^[A-Za-z]:', said) or any(part in ('', '.', '..') or FOLDER_NAME_FORBIDDEN.search(part) or part.rstrip(' .') != part for part in part_list):
            raise invalid(f'{FOLDER_KEY[key]} is a folder inside the folder written (a name, or names joined by /): {said} is not')
        out[key] = said
    if len(set(one.lower() for one in out.values())) < 3:
        raise invalid('the folders of the connections, of the plans and of the results are three folders: two have one name')
    return out


# The placeholders of a folder of results, as the tool fills them in when a run starts
# (rust-check-exec/core/src/config.rs path_expand, api.rs plan_var_list, action_var_list; doc/chk_impl_exec_tool.md
# #placeholders-of-a-path): by what the folder is of; those standing for a number take digits (${index:02})
PLACEHOLDER_BY = {'plan': ('index', 'name', 'plan', 'id', 'version'),
                  'action': ('index', 'name', 'id', 'kind', 'sourceTable', 'targetTable', 'plan', 'planIndex', 'version', 'run')}
PLACEHOLDER_NUMBER = ('index', 'planIndex', 'version')


def placeholder_check(text: str, of: str) -> None:
    """the placeholders of a folder of results (of: plan | action) held as the tool reads them: refused, in its
    words, when one is not closed, is none there is, asks digits of a text, or says no number of digits"""
    known = PLACEHOLDER_BY[of]
    rest = text
    while '${' in rest:
        after = rest[rest.index('${') + 2:]
        if '}' not in after:
            raise invalid(f'{text}: a placeholder is written ${{name}}, closed by }}')
        inner, rest = after[:after.index('}')], after[after.index('}') + 1:]
        found = re.match(r'^([^:%]*)(?:[:%](.*))?$', inner)
        name, said = found.group(1).strip(), found.group(2)
        if name not in known:
            raise invalid(f'{text}: ${{{name}}} is no placeholder here (there are: {", ".join("${" + one + "}" for one in known)})')
        if said is None:
            continue
        digits = said.strip()[:-1] if said.strip().endswith('d') else said.strip()
        if not re.fullmatch(r'[0-9]+', digits) or not 1 <= int(digits) <= 9:
            raise invalid(f'{text}: ${{{inner}}} does not say a number of digits (written ${{{name}:02}})')
        if name not in PLACEHOLDER_NUMBER:
            raise invalid(f'{text}: ${{{inner}}} asks digits of a text: only a number takes them')


def _output_folder_check(said: Any, what: str, of: str = 'action') -> str:
    """a folder of results as a person says it (a path under the output folder of the tool, or whole; it may
    hold placeholders: ${index:02}.${name}): as it is, but refused when it holds what no path holds, or a
    placeholder the tool would not fill in"""
    text = str(said or '').strip()
    if re.search(r'[\x00-\x1f<>"|?*]', text):
        raise invalid(f'the folder of the results of {what} (outputFolder) is a path: it cannot contain < > " | ? *')
    placeholder_check(text, of)
    return text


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
    throughList, chosen, isMissing? }], planFileName, folder, folderName }: chosen is what the plan uses, even one the
    tool cannot use (its why); a connection says the name its file gets when a person gives none (fileName)"""
    run = _Run(project, plan, exec_id)
    chosen, pair_list, action_list = _described(project, run, pair)
    side_list = []
    for side, param_id in zip(SIDE_LIST, chosen.split(':') if chosen else ('', '')):
        param = run.param_by_id.get(param_id) or {}
        offered = through_list(project, param) if param else []
        for one in offered:
            for connection in one['connectionList']:
                connection['fileName'] = f'{file_name_safe(connection["name"], connection["id"])}.yaml'
        default = _through_default(param, offered)
        side_list.append({'side': side, 'param': param_id, 'database': param.get('database'), 'name': param.get('name') or '', **({'isMissing': True} if param.get('isMissing') else {}), 'throughList': offered,
                          'chosen': {'kind': default['kind'], 'id': default['id']} if default else None})
    return {'name': run.name, 'origin': run.origin, 'pair': chosen, 'pairList': pair_list, 'leftOutList': run.left_out, 'otherCount': sum(1 for one in action_list if one['pair'] != chosen),
            'actionList': [{key: value for key, value in one.items() if key not in ('format', 'pair')} for one in action_list if one['pair'] == chosen], 'sideList': side_list,
            'planFileName': f'{file_name_safe(run.name, "check-plan")}.yaml', 'folder': dict(FOLDER_DEFAULT), 'folderName': file_name_safe(run.name, FOLDER_NAME)}


def run_folder_build(project, plan: str = '', exec_id: str = '', pair: str = '', through: Optional[dict] = None, action_list: Optional[List[str]] = None, description: str = '',
                     is_secret_taken: bool = True, folder: Optional[Dict[str, str]] = None, plan_file_name: str = '', connection_file_name: Optional[Dict[str, str]] = None,
                     output_folder: str = '', output_field: str = 'shown', excel_same_cell: str = 'value', is_connection_taken: bool = True,
                     action_output_folder: Optional[Dict[str, str]] = None, is_auto_excel: bool = True, action_output_default: str = '') -> dict:
    """The files of the folder: { entryList: [{ kind: config | plan | connection, name (of its file), data (bytes),
    sideList?, id? }], folder: { connection, plan, output }, name, planId, actionCount, connectionCount,
    secretLackList, isSecretIn }. through: { source: { kind: pool | connection, id }, target: … } (none: as the
    preview chooses); action_list: the ids of the actions written (none: every one that can be); plan_file_name,
    connection_file_name { connection id: name }: the names of the files (none: the names of the plan and of the
    connections); output_folder: the folder of the results of this plan under the output folder (none: its name);
    action_output_folder { action id: folder }: the folder the workbook of a check item is written into as the item ends,
    under the output folder (none: export/ of the run); action_output_default: that folder for every check item naming
    none of its own (with placeholders, a folder each: ${index:02}.${name}); is_auto_excel: whether those workbooks are
    written (config.yaml). A folder of results may hold placeholders (placeholder_check);
    is_connection_taken False: the plan alone (its connections are in the folder of the tool already)"""
    from dmt.check_input.input_store import resource_text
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
    if output_field not in OUTPUT_FIELD_LIST:
        raise invalid(f'outputFolderField is one of {", ".join(OUTPUT_FIELD_LIST)}, not {output_field}')
    if excel_same_cell not in SAME_CELL_LIST:
        raise invalid(f'excelSameCell is one of {", ".join(SAME_CELL_LIST)}, not {excel_same_cell}')
    folder_said = _folder_said(folder)
    # the connections of each side, a file an account: one of both sides is one file
    entry_list: List[dict] = []
    lack_list: List[dict] = []
    is_secret_in = False
    name_taken: set = set()
    by_id: Dict[str, dict] = {}
    for side, param_id in zip(SIDE_LIST, chosen.split(':')) if is_connection_taken else []:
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
        for one in found['connectionList']:
            if one['id'] in by_id:
                by_id[one['id']]['sideList'].append(side)
                continue
            said = (connection_file_name or {}).get(one['id'])
            name = file_name_check(said, f'the connection {one["name"]}') if said else f'{file_name_safe(one["name"], one["id"])}.yaml'
            if said and name.lower() in name_taken:
                raise invalid(f'two connection files are named {name}: give one another name')
            entry = {'kind': 'connection', 'id': one['id'], 'label': one['name'], 'sideList': [side], 'name': _name_free(name, name_taken), 'data': _connection_file(project, one['id'], worker, is_secret_taken)}
            by_id[one['id']] = entry
            entry_list.append(entry)
            if one['secret'] == 'kept' and is_secret_taken:
                is_secret_in = True
            elif one['secret'] != 'none':
                lack_list.append({'side': side, 'name': one['name'], 'secret': one['secret']})
    # the plan, kept as it is: one version, whole
    now = time_now()
    option = {key: run.option[key] for key in ('batchSize', 'pageSize', 'retryMax') if run.option.get(key)}
    option.update({key: value for key, value in run.option_said.items() if key in PLAN_OPTION_LIMIT and value not in (None, '')})
    origin = run.origin
    note = f'Written from {"the execution " + origin["execName"] + " of " if origin.get("exec") else ""}the migration check plan {origin.get("planName") or run.name}' + (
        f', version {origin["versionNumber"]}' if origin.get('versionNumber') else '') + (' with changes not saved' if origin.get('isUnsaved') else '') + '.'
    side_name = [(run.param_by_id.get(one) or {}).get('name') or one for one in chosen.split(':')]
    plan_id = id_new()
    output_said = _output_folder_check(output_folder, 'the plan', 'plan')
    default_said = _output_folder_check(action_output_default, 'every check item')
    taken_by_id = {one['id']: one for one in taken}
    action_output = {}
    for aid, said in (action_output_folder or {}).items():
        if aid not in taken_by_id:
            raise invalid(f'a folder of results is said for the action {aid}, which is not written')
        said = _output_folder_check(said, f'the action {taken_by_id[aid]["name"]}')
        if said:
            action_output[aid] = said
    resource = resource_check({'format': INPUT_FORMAT, 'kind': KIND_VERSIONED_PLAN, 'id': plan_id, 'name': run.name, 'timeCreated': now, 'timeUpdated': now, 'versionList': [
        {'time': now, 'note': note, 'isLocked': True, 'plan': {'name': run.name, 'description': str(run.plan.data.get('description') or ''), 'note': note, 'source': {'name': side_name[0]}, 'target': {'name': side_name[1]},
                                                               'option': option, 'actionList': [one['format'] for one in taken]}}]})
    said_list = [*([('outputFolder', output_said)] if output_said else []), *([('actionOutputFolder', default_said)] if default_said else [])]
    if said_list:
        # of a plan file alone, read by the tool beside the resource (the format of the input does not hold them): after its name
        resource = {key: value for pair in ((one, *(said_list if one[0] == 'name' else [])) for one in resource.items()) for key, value in pair}
    if action_output:
        # likewise of each action: where the workbook written of it as it ends goes, after its name
        action_list = resource['versionList'][0]['plan']['actionList']
        for index, action in enumerate(action_list):
            said = action_output.get(action['id'])
            if said:
                action_list[index] = {key: value for pair in ((one, *([('outputFolder', said)] if one[0] == 'name' else [])) for one in action.items()) for key, value in pair}
    plan_name = file_name_check(plan_file_name, 'the plan') if plan_file_name else f'{file_name_safe(run.name, "check-plan")}.yaml'
    plan_entry = {'kind': 'plan', 'id': plan_id, 'label': run.name, 'name': plan_name, 'data': resource_text(resource).encode('utf-8')}
    config_entry = {'kind': 'config', 'name': CONFIG_FILE, 'data': config_text(description.strip(), folder_said, output_field, excel_same_cell, bool(is_auto_excel)).encode('utf-8')}
    return {'entryList': [config_entry, plan_entry, *entry_list], 'folder': folder_said, 'name': run.name, 'planId': plan_id, 'actionCount': len(taken), 'connectionCount': len(entry_list),
            'secretLackList': lack_list, 'isSecretIn': is_secret_in}


def file_list_of(built: dict) -> List[Tuple[str, bytes]]:
    """the files of a folder of its own, each under its path inside it: config.yaml, the plan in the folder of the
    plans, the connections in the folder of the connections"""
    folder = built['folder']
    return [(one['name'] if one['kind'] == 'config' else f'{folder[one["kind"]]}/{one["name"]}', one['data']) for one in built['entryList']]


def folder_name_check(name: str) -> str:
    said = str(name or '').strip() or FOLDER_NAME
    if FOLDER_NAME_FORBIDDEN.search(said) or said in ('.', '..') or said.rstrip(' .') != said or len(said) > 120:
        raise invalid('the name of the folder cannot contain < > : " / \\ | ? *, nor end with a dot or a space')
    return said


def _file_new(full: str, data: bytes, is_secret: bool) -> None:
    os.makedirs(os.path.dirname(full), exist_ok=True)
    # a connection file may hold a password: this user's alone, where the system knows users
    with os.fdopen(os.open(full, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600 if is_secret else 0o644), 'wb') as stream:
        stream.write(data)


def run_folder_write_folder(built: dict, parent: str, name: str = '') -> str:
    """A folder of the tool written into a folder there is, whole or not at all: made beside under a name of its own,
    then renamed; its three folders are in it, the one of the results empty. **One there already that holds anything
    is never written into**: it may hold the results of runs (a plan is added to it with run_folder_write_into)"""
    parent = os.path.realpath(os.path.expanduser(str(parent or '')))
    if not parent or not os.path.isdir(parent):
        raise invalid(f'there is no folder {parent} to write into')
    target = os.path.join(parent, folder_name_check(name))
    if os.path.lexists(target) and (not os.path.isdir(target) or os.listdir(target)):
        raise conflict(f'{target} is there already and is not empty: it may hold the results of runs, so nothing of it is replaced. Give the folder another name, choose another place, or add the plan to it')
    making = os.path.join(parent, f'.{os.path.basename(target)}-{id_new()}')
    connection_folder = built['folder']['connection']
    try:
        for path, data in file_list_of(built):
            _file_new(os.path.join(making, *path.split('/')), data, path.startswith(f'{connection_folder}/'))
        for said in built['folder'].values():
            os.makedirs(os.path.join(making, *said.split('/')), exist_ok=True)
        if os.path.isdir(target):
            os.rmdir(target)
        os.rename(making, target)
    finally:
        if os.path.isdir(making):
            shutil.rmtree(making, ignore_errors=True)
    return target


def tool_folder_read(path: str) -> dict:
    """A folder of the tool there is, as its config.yaml says it: { path, connection, plan } (its folders of the
    connection files and of the plan files, whole paths). Refused: no config file, one of another format, a folder
    it names that is not there"""
    root = os.path.realpath(os.path.expanduser(str(path or '')))
    file = os.path.join(root, CONFIG_FILE)
    if not os.path.isfile(file):
        raise invalid(f'{root} holds no {CONFIG_FILE}: it is no folder of the execution tool (prepare a folder of its own instead)')
    try:
        with open(file, encoding='utf-8-sig') as stream:
            said = yaml.safe_load(stream)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise invalid(f'{file} cannot be read: {str(error).splitlines()[0] if str(error) else type(error).__name__}')
    if not isinstance(said, dict) or said.get('format') != CONFIG_FORMAT:
        raise invalid(f'{file} is not a config file of the format {CONFIG_FORMAT}: the plan is not added to this folder')
    out = {'path': root}
    for key in ('connection', 'plan'):
        named = str(said.get(FOLDER_KEY[key]) or '').strip()
        if not named:
            raise invalid(f'{file} names no {FOLDER_KEY[key]}')
        # relative to the folder of the config file, or whole: as the tool reads it
        full = os.path.normpath(os.path.join(root, named.replace('\\', os.sep) if os.sep == '/' else named))
        if os.path.isfile(full):
            raise invalid(f'{FOLDER_KEY[key]} of {file} names {named}, which is a file')
        out[key] = full
    return out


def _same_but_written(before: bytes, after: bytes) -> bool:
    """two resource files holding the same thing: the same but for when and by what each was written"""
    try:
        one, other = (yaml.safe_load(data.decode('utf-8-sig')) for data in (before, after))
    except (UnicodeDecodeError, yaml.YAMLError):
        return False
    if not isinstance(one, dict) or not isinstance(other, dict):
        return False
    return {key: value for key, value in one.items() if key != 'written'} == {key: value for key, value in other.items() if key != 'written'}


def run_folder_write_into(built: dict, path: str) -> dict:
    """The plan and its connections written into a folder of the tool there is (the folders its config.yaml names):
    { path, writtenList, keptList }. **No file there is replaced**: a connection file of the same name holding the
    same connection is kept as it is (keptList); any other file of a name wanted is refused, and nothing is written"""
    found = tool_folder_read(path)
    wanted = [(one, os.path.join(found[one['kind']], one['name'])) for one in built['entryList'] if one['kind'] != 'config']
    kept_list, new_list = [], []
    for one, full in wanted:
        if not os.path.lexists(full):
            new_list.append((one, full))
            continue
        with open(full, 'rb') as stream:
            before = stream.read() if os.path.isfile(full) else b''
        if one['kind'] == 'connection' and _same_but_written(before, one['data']):
            kept_list.append(full)
            continue
        raise conflict(f'{full} is there already and holds something else: nothing of the folder is replaced. Give the file of {"the plan" if one["kind"] == "plan" else "the connection " + one["label"]} another name')
    written: List[str] = []
    try:
        for one, full in new_list:
            _file_new(full, one['data'], one['kind'] == 'connection')
            written.append(full)
    except OSError:
        for full in written:
            os.remove(full)
        raise
    return {'path': found['path'], 'writtenList': written, 'keptList': kept_list}


def run_folder_zip(built: dict, name: str = '') -> bytes:
    """the same as a zip holding the folder: extracted, it is a folder of the tool (its plain files; no pack)"""
    top = folder_name_check(name)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, data in file_list_of(built):
            archive.writestr(f'{top}/{path}', data)
        archive.writestr(f'{top}/{built["folder"]["output"]}/', b'')
    return stream.getvalue()


def zip_file_name(name: str) -> str:
    return f'{file_name_safe(name, "check")} (execution tool).zip'
