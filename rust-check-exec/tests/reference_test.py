"""The Migration check execution tool held against the Migration check itself (doc/chk_impl_exec_tool.md#tests).

A check action must mean in this tool exactly what it means in the Migration check: this test runs one
plan through both and holds every row of every action together.

    1  an example workspace is made (medium: 36 tables, ~7000 rows, migrated, then changed on both sides)
       and its two local databases are served as two mock Web APIs (dmt local serve)
    2  a plan of the input format is written from the migration check plan of the example (every table of
       it: rows found by id and by key, lookups by id and by name, option set mappings, pipelines), with
       actions of its own for what the example does not hold: rows found by an expression, lookups
       compared by their records, option sets by label, conditions of both sides, a set of rows, the
       operators of a value, a row count with conditions; packed as Migration check input packs it
    3  the reference: the pack imported into the Migration check, its plan bound to the two mock
       databases, executed (backend/dmt)
    4  the same pack run by chkexec against the same two mock databases
    5  every row: the same outcome, the same target row, the same differences, the same reason

Then what only this tool has: a run stopped and gone on with, batches failing and tried again (a mock
that fails some requests), the output folder examined, a result changed by hand told.

    python3 tests/reference_test.py [--work DIR] [--keep] [--chkexec PATH]

It needs the python of the backend (backend/requirements.txt) and the built command line of the core
(cargo build -p chkexec --bin chkexec).
"""
from __future__ import annotations

import argparse
import glob
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_DIR = os.path.dirname(HERE)
BACKEND_DIR = os.path.join(os.path.dirname(TOOL_DIR), 'backend')
FORMAT = 'dmt.check-input/1'


def port_free() -> int:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class Bench:
    def __init__(self, work: str, chkexec: str):
        self.work = work
        self.chkexec = chkexec
        self.env = {**os.environ, 'DMT_DATA_DIR': os.path.join(work, 'home'), 'PYTHONPATH': BACKEND_DIR}
        self.ws = os.path.join(work, 'ws')
        self.server_list = []

    # ----- the backend of the other tools, by its command line
    def dmt(self, *arg, check: bool = True) -> str:
        done = subprocess.run([sys.executable, '-m', 'dmt', *arg], cwd=BACKEND_DIR, env=self.env, capture_output=True, text=True)
        if check and done.returncode != 0:
            raise SystemExit(f'dmt {" ".join(arg)} failed:\n{done.stdout}\n{done.stderr}')
        return done.stdout

    def call(self, name: str, param: dict, check: bool = True):
        answer = json.loads(self.dmt('--project', self.ws, '--json', 'call', name, json.dumps(param), check=False) or '{"code": -9, "message": "no answer"}')
        if check and answer['code'] != 0:
            raise SystemExit(f'{name} refused: {answer["message"]}')
        return answer['data'] if check else answer

    def serve(self, folder: str, *option) -> int:
        port = port_free()
        log = open(os.path.join(self.work, f'mock-{port}.log'), 'w')
        self.server_list.append(subprocess.Popen([sys.executable, '-m', 'dmt', 'local', 'serve', folder, '--port', str(port), *option], cwd=BACKEND_DIR, env=self.env, stdout=log, stderr=log))
        for _ in range(100):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{port}/api/data/v9.2/WhoAmI', timeout=1).read()
                return port
            except Exception:
                time.sleep(0.1)
        raise SystemExit(f'the mock Web API of {folder} did not start')

    def stop(self) -> None:
        for server in self.server_list:
            server.terminate()

    def get(self, port: int, path: str) -> dict:
        return json.loads(urllib.request.urlopen(f'http://127.0.0.1:{port}/api/data/v9.2/{path}', timeout=30).read())

    def connection_file(self, name: str, port: int, retry_max: int = 6) -> str:
        path = os.path.join(self.work, f'connection-{name}.yaml')
        with open(path, 'w', encoding='utf-8') as f:
            yaml.safe_dump({'format': 'dmt.resource/1', 'kind': 'connection', 'name': name, 'key': f'mock-{name}', 'toolList': ['check'],
                            'itemList': [{'part': '', 'kind': 'connection', 'name': name, 'lang': 'yaml',
                                          'data': {'name': name, 'method': 'webapi', 'url': f'http://127.0.0.1:{port}', 'auth': {'kind': 'none'}, 'option': {'retryMax': retry_max}}}]}, f, allow_unicode=True)
        return path

    def chk(self, *arg, check: bool = True) -> subprocess.CompletedProcess:
        done = subprocess.run([self.chkexec, *arg], capture_output=True, text=True)
        if check and done.returncode not in (0, 1):
            raise SystemExit(f'chkexec {" ".join(arg)} failed ({done.returncode}):\n{done.stdout}\n{done.stderr}')
        return done


# ---------- the plan of the test, in the input format

def plan_build(bench: Bench, plan: dict, source_port: int) -> dict:
    """the resources of the pack: a versioned plan holding every action, and the mappings it names"""
    table_by, choice_by = {}, plan['choiceByParam']
    for table in plan['tableById'].values():
        definition = table['definitionByVersion'].get(str(table['version'])) or list(table['definitionByVersion'].values())[-1]
        table_by[(table['param'], definition['logical'])] = definition

    def table_of(param: str, logical: str) -> dict:
        definition = table_by[(param, logical)]
        column_list = []
        for column in definition['columnList']:
            one = {'logical': column['logical'], 'name': column.get('name') or '', 'type': column.get('type')}
            for key in ('choice', 'targetList', 'isRequired', 'maxLength'):
                if column.get(key):
                    one[key] = column[key]
            if column.get('isValidForRead') is False:
                one['isValidForRead'] = False
            column_list.append(one)
        return {key: value for key, value in {'logical': logical, 'name': definition.get('name') or '', 'entitySet': definition.get('entitySet'), 'primaryId': definition.get('primaryId'),
                                              'primaryName': definition.get('primaryName'), 'columnList': column_list}.items() if value not in (None, '')}

    def side(param: str, logical: str, referred=()) -> dict:
        table = table_of(param, logical)
        name_list = [column['choice'] for one in [table, *[table_of(param, other) for other in referred]] for column in one['columnList'] if column.get('choice')]
        choice_list = [{'name': name, 'isGlobal': bool(choice_by[param][name].get('isGlobal')), 'optionList': [{'value': option['value'], 'label': option.get('label') or ''} for option in choice_by[param][name]['optionList']]}
                       for name in dict.fromkeys(name_list) if name in choice_by.get(param, {})]
        out = {'table': table}
        if referred:
            out['referredList'] = [table_of(param, other) for other in referred]
        if choice_list:
            out['choiceList'] = choice_list
        out['from'] = {'kind': 'typed'}
        return out

    def step_of(step: dict) -> dict:
        return {key: value for key, value in step.items() if key not in ('name', 'description')}

    map_list, action_list = [], []
    for action in plan['actionList']:
        resolved = action.get('resolved')
        if not resolved or action.get('isLeftOut'):
            continue
        source, target = resolved['source']['table']['logical'], resolved['target']['table']['logical']
        one = {'id': action['id'], 'name': action.get('name') or '', 'check': action['kind'], 'source': side('source', source), 'target': side('target', target)}
        if action['kind'] == 'row-compare':
            identify = resolved['identify']
            one['identify'] = {'by': identify['by']} if identify['by'] == 'guid' else {
                'by': 'key', 'columnList': [{'source': pair['source'], 'target': pair['target'], **({'stepList': [step_of(step) for step in pair['stepList']]} if pair.get('stepList') else {})} for pair in identify['columnList']]}
            compiled_by = {(column.get('source'), column.get('target')): column for column in resolved['columnList']}
            rule_list = []
            for rule in resolved['ruleList']:
                said = {key: rule[key] for key in ('source', 'target', 'compare', 'lookup', 'reason', 'note') if rule.get(key)}
                for key in ('stepList', 'targetStepList'):
                    if rule.get(key):
                        said[key] = [step_of(step) for step in rule[key]]
                choice = rule.get('choice')
                if choice:
                    mapping = (choice.get('map') or {})
                    if choice.get('by') != 'map':
                        said['choice'] = {'by': choice.get('by') or 'value'}
                    elif mapping.get('from') == 'inline':
                        said['choice'] = {'by': 'map', 'map': {'optionList': mapping['optionList'], 'onMissing': mapping.get('onMissing') or 'fail'}}
                    else:
                        # a mapping of the migration plan: as it was compiled, kept as a resource of the pack (every second one), or as the rule's own
                        step = compiled_by[(rule.get('source'), rule.get('target'))]['stepList'][0]
                        pair_list = [{'source': int(key) if key.lstrip('-').isdigit() else key, 'target': value} for key, value in step['map'].items()]
                        if len(map_list) % 2 == 0 or any(one['name'] == mapping['key'] for one in map_list):
                            found = next((one for one in map_list if one['name'] == mapping['key']), None)
                            if not found:
                                found = {'format': FORMAT, 'kind': 'choice-map', 'id': f'map{len(map_list) + 1}', 'name': mapping['key'], 'source': {'choice': ''}, 'target': {'choice': ''},
                                         'optionList': pair_list, 'onMissing': step.get('onMissing') or 'fail'}
                                map_list.append(found)
                            said['choice'] = {'by': 'map', 'map': {'ref': found['id'], 'name': found['name']}}
                        else:
                            map_list.append({'name': f'inline:{mapping["key"]}'})
                            said['choice'] = {'by': 'map', 'map': {'optionList': pair_list, 'onMissing': step.get('onMissing') or 'fail'}}
                rule_list.append(said)
            one['columnList'] = rule_list
        action_list.append(one)
    map_list = [one for one in map_list if one.get('kind')]

    # ----- what the example does not hold
    text_steps = [{'op': 'trim'}, {'op': 'collapse-space'}, {'op': 'upper'}, {'op': 'half-width', 'isKana': True}, {'op': 'nfkc'}, {'op': 'replace', 'pattern': '[0-9]+', 'with': '#', 'isRegex': True}, {'op': 'truncate', 'length': 20}]
    document_id_list = [row['new_documentid'] for row in bench.get(source_port, 'new_documents?$select=new_documentid&$orderby=new_documentid%20asc&$top=25')['value']]
    action_list += [
        {'id': 'x1', 'name': 'Users found by an expression', 'check': 'row-compare', 'source': side('source', 'systemuser'), 'target': side('target', 'systemuser'),
         'identify': {'by': 'expression', 'expression': {'op': 'or', 'itemList': [
             {'source': 'domainname', 'target': 'domainname', 'stepList': [{'op': 'upn', 'domainMap': {'CORP': 'example.com'}}]},
             {'op': 'and', 'itemList': [{'source': 'fullname', 'target': 'fullname'}, {'op': 'not', 'itemList': [{'source': 'new_employeeno', 'target': 'new_employeeno'}]}]}]}},
         'columnList': [{'source': 'fullname', 'target': 'fullname', 'compare': 'same'},
                        {'source': 'internalemailaddress', 'target': 'internalemailaddress', 'compare': 'pipeline', 'stepList': [{'op': 'lower'}], 'targetStepList': [{'op': 'lower'}]},
                        {'source': 'businessunitid', 'target': 'businessunitid', 'compare': 'lookup', 'lookup': {'by': 'name'}}]},
        {'id': 'x2', 'name': 'Leases: records, labels, steps, conditions', 'check': 'row-compare', 'batchSize': 37,
         'source': side('source', 'new_lease', ['transactioncurrency', 'systemuser']), 'target': side('target', 'new_contract', ['transactioncurrency', 'systemuser']),
         'filter': {'op': 'and', 'itemList': [{'column': 'statecode', 'op': 'eq', 'value': 0},
                                              {'op': 'or', 'itemList': [{'column': 'new_monthlyrent', 'op': 'ge', 'value': 150000}, {'column': 'new_name', 'op': 'contains', 'value': '1'}]},
                                              {'op': 'not', 'itemList': [{'column': 'new_enddate', 'op': 'lt', 'value': '2020-06-01'}]}]},
         'targetFilter': {'op': 'or', 'itemList': [{'column': 'new_deposit', 'op': 'is-not-empty'}, {'column': 'new_leasetype', 'op': 'in', 'value': [1, 2]}]},
         'identify': {'by': 'guid'},
         'columnList': [
             {'source': 'transactioncurrencyid', 'target': 'transactioncurrencyid', 'compare': 'lookup', 'lookup': {'by': 'record', 'match': {'source': 'isocurrencycode', 'target': 'isocurrencycode'}}},
             {'source': 'ownerid', 'target': 'ownerid', 'compare': 'lookup',
              'lookup': {'by': 'record', 'match': {'op': 'or', 'itemList': [{'source': 'internalemailaddress', 'target': 'internalemailaddress'}, {'op': 'and', 'itemList': [{'source': 'fullname', 'target': 'fullname'}, {'source': 'new_employeeno', 'target': 'new_employeeno'}]}]}}},
             {'source': 'new_leasetype', 'target': 'new_leasetype', 'compare': 'choice', 'choice': {'by': 'label'}},
             {'source': 'statuscode', 'target': 'statuscode', 'compare': 'choice', 'choice': {'by': 'value'}},
             {'source': 'new_name', 'target': 'new_name', 'compare': 'pipeline', 'stepList': text_steps, 'targetStepList': text_steps},
             {'source': 'new_startdate', 'target': 'new_startdate', 'compare': 'pipeline', 'stepList': [{'op': 'date-only', 'zone': '+09'}], 'targetStepList': [{'op': 'date-only', 'zone': '+09:00'}]},
             {'source': 'new_monthlyrent', 'target': 'new_rentamount', 'compare': 'pipeline', 'stepList': [{'op': 'round', 'digits': -3}], 'targetStepList': [{'op': 'round', 'digits': -3}]},
             {'source': 'new_deposit', 'target': 'new_deposit', 'compare': 'pipeline', 'stepList': [{'op': 'string'}, {'op': 'default', 'value': '0'}], 'targetStepList': [{'op': 'string'}, {'op': 'default', 'value': '0'}]},
             {'source': 'new_unitid', 'target': 'new_unitid', 'compare': 'lookup', 'lookup': {'by': 'id', 'isNameChecked': True}},
             {'target': 'new_source', 'compare': 'pipeline', 'stepList': [{'op': 'const', 'value': 'Legacy'}]},
             {'source': 'new_enddate', 'target': 'new_enddate', 'compare': 'same'},
             {'source': 'nowhere', 'target': 'new_name', 'compare': 'same'}]},
        {'id': 'x3', 'name': 'Documents: a set of rows', 'check': 'row-compare', 'batchSize': 10, 'source': side('source', 'new_document'), 'target': side('target', 'new_document'),
         'rowSet': {'idList': [*document_id_list, '00000000-0000-4000-8000-00000000dead']},
         'filter': {'column': 'new_filesize', 'op': 'gt', 'value': 0},
         'identify': {'by': 'guid'},
         'columnList': [{'source': 'new_name', 'target': 'new_name', 'compare': 'same'},
                        {'source': 'new_url', 'target': 'new_url', 'compare': 'pipeline', 'stepList': [{'op': 'check-length', 'max': 60}]},
                        {'source': 'new_filesize', 'target': 'new_filesize', 'compare': 'pipeline', 'stepList': [{'op': 'number'}, {'op': 'format', 'template': '{new_name}:{value}'}],
                         'targetStepList': [{'op': 'number'}, {'op': 'format', 'template': '{new_name}:{value}'}]},
                        {'source': 'new_leaseid', 'target': 'new_leaseid', 'compare': 'lookup', 'lookup': {'by': 'id'}}]},
        {'id': 'x4', 'name': 'Accounts counted, with conditions', 'check': 'row-count', 'source': side('source', 'account'), 'target': side('target', 'account'),
         'filter': {'op': 'or', 'itemList': [{'column': 'new_isvendor', 'op': 'eq', 'value': True}, {'column': 'revenue', 'op': 'gt', 'value': 50000000}, {'column': 'name', 'op': 'ends-with', 'value': '1'}]},
         'targetFilter': {'op': 'and', 'itemList': [{'column': 'modifiedon', 'op': 'ge', 'value': '2020-01-01'}, {'column': 'industrycode', 'op': 'in', 'value': [1, 2, 3]}]}},
        {'id': 'x5', 'name': 'Contacts found by two columns', 'check': 'row-compare', 'batchSize': 250, 'source': side('source', 'contact'), 'target': side('target', 'contact'),
         'identify': {'by': 'key', 'columnList': [{'source': 'lastname', 'target': 'lastname'}, {'source': 'firstname', 'target': 'firstname', 'stepList': [{'op': 'trim'}]}]},
         'columnList': [{'source': 'emailaddress1', 'target': 'emailaddress1', 'compare': 'pipeline', 'stepList': [{'op': 'lower'}, {'op': 'null-if-empty'}], 'targetStepList': [{'op': 'lower'}, {'op': 'null-if-empty'}]},
                        {'source': 'mobilephone', 'target': 'mobilephone', 'compare': 'pipeline', 'stepList': [{'op': 'digits'}, {'op': 'full-width', 'isAscii': True}], 'targetStepList': [{'op': 'digits'}, {'op': 'full-width', 'isAscii': True}]},
                        {'source': 'birthdate', 'target': 'birthdate', 'compare': 'pipeline', 'stepList': [{'op': 'date-only'}], 'targetStepList': [{'op': 'date-only'}]},
                        {'source': 'gendercode', 'target': 'gendercode', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'optionList': [{'source': 1, 'target': 1}, {'source': 2, 'target': 2}], 'onMissing': 'null'}}},
                        {'source': 'parentcustomerid', 'target': 'parentcustomerid', 'compare': 'lookup', 'lookup': {'by': 'name'}},
                        {'source': 'ownerid', 'target': 'ownerid', 'compare': 'ignore', 'reason': 'users are found by their sign-in name'}]},
        # a column compared through steps, as an expression (doc/chk_impl_pipeline.md): values of two types, the records a
        # lookup refers to and those these refer to, labels, several comparisons joined, one that cannot be judged among them
        {'id': 'x8', 'name': 'Leases: through steps, with the records referred to', 'check': 'row-compare', 'batchSize': 90,
         'source': side('source', 'new_lease', ['new_unit', 'new_floor', 'new_building', 'systemuser', 'account']), 'target': side('target', 'new_contract', ['new_unit', 'new_floor', 'new_building', 'systemuser', 'account']),
         'identify': {'by': 'guid'},
         'columnList': [
             {'source': 'new_unitid', 'target': 'new_unitid', 'compare': 'pipeline', 'stepList': [{'op': 'lookup', 'column': 'new_floorid'}, {'op': 'lookup', 'column': 'new_buildingid'}, {'op': 'lookup', 'column': 'new_name'}],
              'targetStepList': [{'op': 'lookup', 'column': 'new_floorid'}, {'op': 'lookup', 'column': 'new_buildingid'}, {'op': 'lookup', 'column': 'new_name'}]},
             {'source': 'new_name', 'target': 'new_unitid', 'compare': 'pipeline', 'targetStepList': [{'op': 'lookup', 'column': 'new_name'}, {'op': 'truncate', 'length': 1}], 'test': 'contains'},
             {'source': 'new_tenantid', 'target': 'new_tenantid', 'compare': 'pipeline', 'match': {'op': 'or', 'itemList': [
                 {'source': 'new_tenantid', 'target': 'new_tenantid', 'stepList': [{'op': 'lookup', 'column': 'name'}, {'op': 'nfkc'}], 'targetStepList': [{'op': 'lookup', 'column': 'name'}]},
                 {'op': 'and', 'itemList': [{'source': 'new_monthlyrent', 'target': 'new_rentamount', 'stepList': [{'op': 'string'}]}, {'op': 'not', 'itemList': [{'source': 'new_name', 'target': 'new_name', 'stepList': [{'op': 'check-length', 'max': 8}]}]}]}]}},
             {'source': 'ownerid', 'target': 'ownerid', 'compare': 'pipeline', 'match': {'op': 'and', 'itemList': [
                 {'source': 'ownerid', 'target': 'ownerid', 'stepList': [{'op': 'lookup', 'column': 'fullname'}], 'targetStepList': [{'op': 'lookup', 'column': 'fullname'}]},
                 {'source': 'ownerid', 'target': 'ownerid', 'stepList': [{'op': 'lookup', 'column': 'internalemailaddress'}], 'test': 'contained', 'targetStepList': [{'op': 'lookup', 'column': 'internalemailaddress'}]}]}},
             {'source': 'new_leasetype', 'target': 'new_leasetype', 'compare': 'pipeline', 'stepList': [{'op': 'option-label'}], 'targetStepList': [{'op': 'option-label'}]},
             {'source': 'new_startdate', 'target': 'new_startdate', 'compare': 'pipeline', 'stepList': [{'op': 'date-only', 'zone': '+09'}]},
             {'source': 'new_deposit', 'target': 'new_name', 'compare': 'pipeline', 'as': 'number'}]},
        {'id': 'x6', 'name': 'Switched off', 'check': 'row-count', 'isDisabled': True, 'source': side('source', 'account'), 'target': side('target', 'account')},
        {'id': 'x7', 'name': 'A key naming a column that is gone', 'check': 'row-compare', 'source': side('source', 'account'), 'target': side('target', 'account'),
         'identify': {'by': 'key', 'columnList': [{'source': 'nowhere', 'target': 'name'}]}, 'columnList': [{'source': 'name', 'target': 'name', 'compare': 'same'}]},
    ]
    now = '2026-12-11T00:00:00.000+09:00'
    first = [action for action in action_list if not action['id'].startswith('x')][:3]
    versioned = {'format': FORMAT, 'kind': 'versioned-plan', 'id': 'reftest', 'name': 'Reference test', 'timeCreated': now, 'timeUpdated': now,
                 'versionList': [{'time': now, 'alias': 'first', 'isLocked': True, 'plan': {'name': 'Reference test', 'source': {'name': 'Legacy'}, 'target': {'name': 'Cloud'}, 'actionList': first}},
                                 {'time': now, 'plan': {'name': 'Reference test', 'description': 'Every way an action is said, run by both tools.', 'source': {'name': 'Legacy'}, 'target': {'name': 'Cloud'},
                                                        'option': {'batchSize': 120, 'pageSize': 50, 'maxConcurrency': 4, 'retryMax': 6}, 'actionList': action_list}}]}
    return {'versioned-plan': [versioned], 'choice-map': map_list}


def pack_write(path: str, resource_by: dict) -> None:
    manifest = {'format': 'dmt.check-input-pack/1', 'name': 'reference test', 'description': '', 'written': {'time': '2026-12-11T00:00:00.000+09:00', 'by': 'reference_test.py', 'version': '0'}, 'resourceList': []}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for kind, resource_list in resource_by.items():
            for resource in resource_list:
                name = f'{kind}/{resource["id"]}.yaml'
                manifest['resourceList'].append({'kind': kind, 'id': resource['id'], 'name': resource['name'], 'file': name})
                archive.writestr(name, yaml.safe_dump(resource, allow_unicode=True, sort_keys=False))
        archive.writestr('pack.yaml', yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))
    with open(path, 'wb') as f:
        f.write(buffer.getvalue())


# ---------- holding the two together

COMPARED_KEY_LIST = ('outcome', 'targetId', 'key', 'keyValue', 'diff', 'cause', 'reason', 'column', 'columnList', 'targetIdList', 'targetCount', 'candidateList', 'value', 'step', 'side', 'record', 'table')


def rows_of(out_dir: str, folder: str) -> dict:
    out = {}
    with open(os.path.join(out_dir, folder, 'rows.jsonl'), encoding='utf-8') as f:
        for line in f:
            one = json.loads(line)
            assert one['id'] not in out, f'{folder}: the row {one["id"]} is written twice'
            out[one['id']] = one
    return out


def compare(bench: Bench, exec_id: str, out_dir: str, label: str = '') -> int:
    """every action of a run of chkexec held against the execution of the Migration check: how many differences"""
    manifest = yaml.safe_load(open(os.path.join(out_dir, 'check-exec.yaml'), encoding='utf-8'))
    run_dir = os.path.join(bench.ws, 'run', 'real', exec_id)
    frozen = bench.call('check/exec/frozen', {'id': exec_id})
    reference_id_list = [action['id'] for action in frozen['actionList']]
    ours_id_list = [action['id'] for action in manifest['actionList']]
    total = 0
    if reference_id_list != ours_id_list:
        print(f'  the actions that run differ: the reference runs {reference_id_list}, chkexec {ours_id_list}')
        total += 1
    row_total = 0
    for action in manifest['actionList']:
        result = yaml.safe_load(open(os.path.join(out_dir, action['folder'], 'result.yaml'), encoding='utf-8'))
        assert result['state'] == 'done', f'{action["name"]}: {result["state"]} {result.get("error")}'
        receipt = bench.call('check/exec/receipt', {'id': exec_id, 'action': action['id']})
        differ = []
        if action['kind'] == 'row-count':
            if receipt['count'] != result['countOfTables']:
                differ.append(('counts', receipt['count'], result['countOfTables']))
        else:
            reference = {}
            for path in sorted(glob.glob(os.path.join(run_dir, 'outcome', action['id'], '*.jsonl'))):
                for line in open(path, encoding='utf-8'):
                    if line.strip():
                        one = json.loads(line)
                        reference[one['id']] = one
            ours = rows_of(out_dir, action['folder'])
            checked = {key: one for key, one in ours.items() if one['outcome'] not in ('filtered', 'filtered-target')}
            for key in sorted(set(reference) | set(checked)):
                a, b = reference.get(key), checked.get(key)
                if a is None or b is None:
                    differ.append((key, 'only in the reference' if b is None else 'only in chkexec', a or b))
                    continue
                for field in COMPARED_KEY_LIST:
                    if a.get(field) != b.get(field):
                        differ.append((key, field, a.get(field), b.get(field)))
            if receipt['count'] != result['count']:
                differ.append(('counts', receipt['count'], result['count']))
            if result['rows']['lineCount'] != result['count']['read'] or len(ours) != result['count']['read']:
                differ.append(('lines', result['rows']['lineCount'], result['count']['read'], len(ours)))
            row_total += len(ours)
        mark = 'ok  ' if not differ else 'DIFF'
        said = result.get('summary') or ''
        print(f'  {mark} {action["order"]:>3} {action["name"][:44]:44} {said[:70]}')
        for one in differ[:6]:
            print('        ', json.dumps(one, ensure_ascii=False)[:400])
        total += len(differ)
    print(f'  {label}{len(manifest["actionList"])} actions, {row_total} rows: ' + ('the same as the reference' if not total else f'{total} DIFFERENCES'))
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--work', help='the folder everything is made in (a temporary one when not said)')
    parser.add_argument('--keep', action='store_true', help='the folder is kept when the test ends')
    parser.add_argument('--chkexec', default=os.path.join(os.path.dirname(TOOL_DIR), 'target', 'debug', 'chkexec'))
    args = parser.parse_args()
    if not os.path.isfile(args.chkexec):
        raise SystemExit(f'{args.chkexec} is not built: cargo build -p chkexec --bin chkexec')
    work = os.path.abspath(args.work) if args.work else tempfile.mkdtemp(prefix='chkexec-ref-')
    os.makedirs(work, exist_ok=True)
    bench = Bench(work, args.chkexec)
    problem = 0
    try:
        print('1  the example and its two mock Web APIs')
        if not os.path.isdir(bench.ws):
            bench.dmt('example', 'create', bench.ws, '--type', 'medium')
        local = os.path.join(bench.ws, 'example', 'medium-1', 'local-db')
        source_port, target_port = bench.serve(os.path.join(local, 'source')), bench.serve(os.path.join(local, 'target'))
        source_file, target_file = bench.connection_file('source', source_port), bench.connection_file('target', target_port)

        print('2  the plan, in the input format')
        example_plan = next(plan for plan in bench.call('check/plan/list', {})['planList'] if plan.get('isExample'))
        pack = os.path.join(work, 'reference-pack.zip')
        pack_write(pack, plan_build(bench, bench.call('check/plan/get', {'id': example_plan['id']}), source_port))

        print('3  the reference: the Migration check')
        ids = []
        for name, port in (('Ref Legacy', source_port), ('Ref Cloud', target_port)):
            connection = bench.call('connection/create', {'name': f'{name} {port}', 'method': 'webapi', 'url': f'http://127.0.0.1:{port}', 'auth': {'kind': 'none'}})
            ids.append(bench.call('database/create', {'name': f'{name} {port}', 'api': 'webapi', 'connection': connection['id']})['id'])
        imported = bench.call('check/input/import', {'path': pack, 'mode': 'plan'})
        for note in imported.get('noteList') or []:
            print('     note:', note[:200])
        plan_id = imported['planList'][0]['id']
        for param, database in zip(('source', 'target'), ids):
            bench.call('check/plan/param/set', {'id': plan_id, 'param': {'id': param, 'type': 'database', 'database': database}})
        bench.call('check/plan/save', {'id': plan_id})
        exec_id = bench.call('check/exec/create', {'plan': plan_id})['id']
        ran = bench.dmt('--project', bench.ws, 'check-exec', 'run', exec_id)
        print('    ', ran.strip().splitlines()[-1])

        print('4  chkexec, on the same two databases')
        out = os.path.join(work, 'out')
        shutil.rmtree(out, ignore_errors=True)
        done = bench.chk('run', '--plan', pack, '--source', source_file, '--target', target_file, '--out', out, '--export', os.path.join(out, 'export', 'result.xlsx'), '--language', 'ja')
        for line in done.stdout.splitlines():
            if line.startswith(('left out', 'error')):
                print('    ', line[:200])
        print('5  every row held together')
        problem += compare(bench, exec_id, out)

        print('6  an earlier version of the plan is another plan: its own hash, its own actions')
        out_first = os.path.join(work, 'out-first')
        shutil.rmtree(out_first, ignore_errors=True)
        bench.chk('run', '--plan', pack, '--version', '1', '--source', source_file, '--target', target_file, '--out', out_first)
        first, latest = (yaml.safe_load(open(os.path.join(folder, 'check-exec.yaml'), encoding='utf-8')) for folder in (out_first, out))
        assert first['plan']['version']['number'] == 1 and first['plan']['version']['alias'] == 'first' and len(first['actionList']) == 3, first['plan']
        assert first['plan']['hash'] != latest['plan']['hash']
        refused = bench.chk('run', '--plan', pack, '--source', source_file, '--target', target_file, '--out', out_first, check=False)
        assert refused.returncode == 2 and 'another plan' in refused.stderr, refused.stderr
        print('   ok: version 1 ran its 3 actions under its own hash; its folder refuses the latest version')

        print('7  databases that fail: a request is not asked again, so batches fail, are tried again, and a run that gives up is gone on with')
        flaky_source = bench.serve(os.path.join(local, 'source'), '--fail-rate', '0.04')
        flaky_target = bench.serve(os.path.join(local, 'target'), '--fail-rate', '0.04', '--throttle-every', '41')
        out_flaky = os.path.join(work, 'out-flaky')
        shutil.rmtree(out_flaky, ignore_errors=True)
        args_flaky = ['run', '--plan', pack, '--source', bench.connection_file('flaky-source', flaky_source, 1), '--target', bench.connection_file('flaky-target', flaky_target, 1), '--out', out_flaky, '--workers', '6']
        for attempt in range(1, 40):
            done = bench.chk(*args_flaky, check=False)
            if done.returncode in (0, 1):
                break
        else:
            raise SystemExit(f'the run through failing databases never ended:\n{done.stdout}\n{done.stderr}')
        problem += compare(bench, exec_id, out_flaky, 'through failing databases: ')
        log = [json.loads(line) for line in open(os.path.join(out_flaky, 'log', 'run.jsonl'), encoding='utf-8')]
        failed, resumed = sum(1 for one in log if one['kind'] == 'batch-fail'), sum(1 for one in log if one['kind'] == 'run-resume')
        assert failed > 0, 'no batch failed: the test tested nothing'
        print(f'     {failed} batch attempts failed and were tried again; the run was gone on with {resumed} times')

        print('7b a run killed while it works: gone on with from its folder, no row lost and none twice; one run a folder at a time')
        slow_source = bench.serve(os.path.join(local, 'source'), '--latency-ms', '25')
        out_killed = os.path.join(work, 'out-killed')
        shutil.rmtree(out_killed, ignore_errors=True)
        args_killed = ['run', '--plan', pack, '--source', bench.connection_file('slow-source', slow_source), '--target', target_file, '--out', out_killed, '--workers', '3']
        kills = 0
        held = None
        for wait in (4, 7, 5):
            going = subprocess.Popen([bench.chkexec, *args_killed], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if held is None:
                # a folder is written by one run at a time: a second one asked for it while the first goes is refused
                time.sleep(2)
                second = bench.chk(*args_killed, check=False)
                held = going.poll() is None and second.returncode not in (0, 1) and 'one run at a time' in (second.stdout + second.stderr)
                assert going.poll() is not None or held, f'a second run of the same folder was not refused: {second.stdout[-300:]} {second.stderr[-300:]}'
                wait -= 2
            try:
                going.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                going.kill()
                going.wait()
                kills += 1
        assert kills > 0, 'the run ended before it was killed: the test tested nothing'
        assert held, 'no second run was asked for the folder while the first went: the test tested nothing'
        bench.chk(*args_killed)
        problem += compare(bench, exec_id, out_killed, f'killed {kills} times: ')
        cut_off = 0
        for path in glob.glob(os.path.join(out_killed, 'action', '*', 'temp', 'b*.jsonl')):
            with open(path, encoding='utf-8') as f:
                last = f.read().rstrip('\n').rsplit('\n', 1)[-1]
            cut_off += 0 if last.startswith('{"end":true') else 1
        print(f'     {cut_off} batch files were cut off by the kills and are kept beside those that replaced them')
        print('     a second run asked for the folder while the first went was refused; the folder was free again after each kill')

        print('8  the output folder examined: its results came from its plan; a result changed by hand is told')
        examined = bench.chk('examine', out)
        view = json.loads(examined.stdout)
        assert view['integrity']['isSound'] and view['isComplete'], view['integrity']
        victim = sorted(glob.glob(os.path.join(out, 'action', '*', 'rows.jsonl')))[0]
        with open(victim, 'a', encoding='utf-8') as f:
            f.write('{"id":"00000000-0000-0000-0000-000000000000","outcome":"same"}\n')
        view = json.loads(bench.chk('examine', out).stdout)
        assert not view['integrity']['isSound'] and any('changed since' in one['message'] for one in view['integrity']['checkList']), view['integrity']
        result_path = sorted(glob.glob(os.path.join(out_first, 'action', '*', 'result.yaml')))[0]
        text = open(result_path, encoding='utf-8').read().replace(first['plan']['hash'], latest['plan']['hash'])
        open(result_path, 'w', encoding='utf-8').write(text)
        view = json.loads(bench.chk('examine', out_first).stdout)
        assert any('another plan' in one['message'] for one in view['integrity']['checkList']), view['integrity']
        print('   ok: sound as written; rows changed by hand and a result of another plan are both said')
    finally:
        bench.stop()
        if not args.keep and not args.work:
            shutil.rmtree(work, ignore_errors=True)
    print('PASSED' if not problem else f'FAILED: {problem} differences')
    return 1 if problem else 0


if __name__ == '__main__':
    sys.exit(main())
