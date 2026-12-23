"""A migration check plan as the app keeps it, handed to the Migration check execution tool as one resource file
(dmt.resource/1, kind check-plan: what Export… of the page of a plan writes as YAML), held against what the app
itself writes of the same plan for that tool (doc/chk_impl_run_folder.md): the same actions, the same plan as run.

    1  the medium example, its two local databases served as mock Web APIs
    2  a migration check plan holding every way an action is said (the plan of reference_test.py, taken in from
       its pack), its two parameters bound to two databases
    3  (a) the actions python writes of it in the format of the input (dmt/check/check_run_folder.py: _Run,
           action_format), put into one versioned plan as the tool makes one of a file: a plan file of the format
       (b) the plan as the app exports it: its resource file, YAML (pack/export, isYaml)
    4  chkexec opens both: the same plan as run (its hash), every action the same (its hash, and how it reads),
       the same actions left out; (b) says it is a plan of the app
    5  both run against the two databases: the same plan frozen, the same rows action by action; the run of (b)
       keeps the file as it was given, and its folder holds against its plan
    6  the plan of the example, most of whose rules come from the table maps of its migration plan: alone, its file
       leaves those actions out, saying which migration plan it lacks, and the others are the actions python writes;
       its rules copied into it (Localize), it is the plan python writes, whole

The two are held together by their hashes: the hash of a plan as run is the sha-256 of the plan with its actions
whole (keys sorted), so one hash means the action documents are the same, value for value. A hash that differs is
said action by action, with what each reads.

    python3 tests/plan_resource_test.py [--work DIR] [--keep] [--chkexec PATH]

It needs the python of the backend (backend/requirements.txt) and the built command line of the core
(cargo build -p chkexec --bin chkexec).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from reference_test import BACKEND_DIR, FORMAT, TOOL_DIR, Bench, pack_write, plan_build  # noqa: E402

SIDE_LIST = ('source', 'target')


# ---------- (a) what python writes of a plan, as one plan file of the format

def python_plan(bench: Bench, plan_id: str, written: dict) -> dict:
    """The plan as the app writes it for the tool (check_run_folder.py: the specs of its actions, each in the
    format), in one versioned plan as the tool makes one of a resource file: { resource, leftOutList: [id] }.
    What is around the actions follows what the tool says of a file (rust-check/src/plan_input.rs): the id of the
    plan, one version as old as the file, the sides called as their databases, the options of run_folder_build"""
    os.environ['DMT_DATA_DIR'] = bench.env['DMT_DATA_DIR']
    if BACKEND_DIR not in sys.path:
        sys.path.insert(0, BACKEND_DIR)
    from dmt.check.check_run_folder import _Run, action_format
    from dmt.check_input.input_format import PLAN_OPTION_LIMIT
    from dmt.core.error import DmtError
    from dmt.core.project import Project
    run = _Run(Project(bench.ws), plan_id=plan_id)
    pair_count = {}
    for spec in run.spec_list:
        pair = (spec['source']['param'], spec['target']['param'])
        pair_count[pair] = pair_count.get(pair, 0) + 1
    chosen = max(pair_count, key=lambda pair: pair_count[pair]) if pair_count else ('', '')
    action_list, left_out = [], [one['id'] for one in run.left_out]
    for spec in run.spec_list:
        if (spec['source']['param'], spec['target']['param']) != chosen:
            left_out.append(spec['id'])
            continue
        try:
            action_list.append(action_format(run, spec))
        except DmtError:
            left_out.append(spec['id'])
    option = {key: run.option[key] for key in ('batchSize', 'pageSize', 'retryMax') if run.option.get(key)}
    option.update({key: value for key, value in run.option_said.items() if key in PLAN_OPTION_LIMIT and value not in (None, '')})
    data = run.plan.data
    side_name = [(run.param_by_id.get(param) or {}).get('name') or param for param in chosen]
    resource = {'format': FORMAT, 'kind': 'versioned-plan', 'id': plan_id, 'name': run.name, 'timeCreated': data.get('timeCreated'), 'timeUpdated': written['time'],
                'versionList': [{'time': written['time'], 'isLocked': True,
                                 'plan': {'name': run.name, 'description': str(data.get('description') or ''), 'note': str(data.get('note') or ''), 'source': {'name': side_name[0]},
                                          'target': {'name': side_name[1]}, 'option': option, 'actionList': action_list}}]}
    return {'resource': resource, 'leftOutList': left_out}


# ---------- what the tool reads of a file

def opened(bench: Bench, path: str, check: bool = True):
    """a plan file opened by the tool (plan/open): its setup's plan, or the answer when it is refused"""
    answer = json.loads(bench.chk('call', 'plan/open', json.dumps({'path': path}), check=False).stdout or '{"code": -9, "message": "no answer"}')
    if not check:
        return answer
    if answer['code'] != 0:
        raise SystemExit(f'plan/open of {path} refused: {answer["message"]}')
    return answer['data']['plan']


def held_together(label: str, ours: dict, theirs: dict, left_out: list) -> int:
    """the plan the tool made of the resource file (ours) against the plan file of what python writes (theirs):
    how many differences"""
    problem = 0
    a, b = ours['chosen'], theirs['chosen']
    ours_by, theirs_by = ({one['id']: one for one in chosen['actionList']} for chosen in (a, b))
    if list(ours_by) != list(theirs_by):
        print(f'  {label}: the actions differ: the resource file gives {list(ours_by)}, python {list(theirs_by)}')
        problem += 1
    for aid in ours_by:
        if aid in theirs_by and ours_by[aid]['hash'] != theirs_by[aid]['hash']:
            problem += 1
            differ = [key for key in ours_by[aid] if ours_by[aid][key] != theirs_by[aid].get(key) and key != 'hash']
            print(f'  {label}: the action {ours_by[aid]["name"]} ({aid}) is another: {differ or "what it reads is said the same; its tables or option sets differ"}')
            for key in differ[:4]:
                print(f'      {key}: {json.dumps(ours_by[aid][key], ensure_ascii=False)[:400]}\n      python: {json.dumps(theirs_by[aid].get(key), ensure_ascii=False)[:400]}')
    for key in ('kind', 'id', 'name', 'description', 'version', 'sideName', 'option'):
        if a.get(key) != b.get(key):
            print(f'  {label}: {key} differs: {a.get(key)} / python {b.get(key)}')
            problem += 1
    if not problem and a['hash'] != b['hash']:
        print(f'  {label}: the hash of the plan differs ({a["hash"][:12]} / {b["hash"][:12]}), nothing said of it does')
        problem += 1
    # what the file alone cannot say is left out by both; the plan file of python holds none of it, so the tool says none there
    ours_left = sorted(one['id'] for one in a['leftOutList'] if one['id'] not in {each['id'] for each in b['leftOutList']})
    if ours_left != sorted(left_out):
        print(f'  {label}: left out by the tool {ours_left}, by python {sorted(left_out)}')
        problem += 1
    if a['errorCount'] or b['errorCount']:
        print(f'  {label}: the plan has errors: {[one for one in a["problemList"] if one["level"] == "error"][:3]}')
        problem += 1
    if not problem:
        print(f'     {label}: the same plan as run ({a["hash"][:12]}): {len(ours_by)} actions, each of the same hash; {len(a["leftOutList"])} left out by both')
    return problem


def rows_of(out_dir: str, folder: str) -> list:
    with open(os.path.join(out_dir, folder, 'rows.jsonl'), encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def runs_held_together(out_ours: str, out_theirs: str) -> int:
    """two runs of the tool, one of each file: the same plan frozen, the same rows action by action"""
    problem = 0
    ours, theirs = (yaml.safe_load(open(os.path.join(folder, 'check-exec.yaml'), encoding='utf-8')) for folder in (out_ours, out_theirs))
    with open(os.path.join(out_ours, 'plan', 'plan.json'), 'rb') as one, open(os.path.join(out_theirs, 'plan', 'plan.json'), 'rb') as other:
        if one.read() != other.read():
            print('  the plan as run kept in the two folders differs')
            problem += 1
    if ours['plan']['hash'] != theirs['plan']['hash'] or [one['hash'] for one in ours['actionList']] != [one['hash'] for one in theirs['actionList']]:
        print('  the two runs say other hashes of their plan or of its actions')
        problem += 1
    row_total = 0
    for action, other in zip(ours['actionList'], theirs['actionList']):
        result, reference = (yaml.safe_load(open(os.path.join(folder, one['folder'], 'result.yaml'), encoding='utf-8')) for folder, one in ((out_ours, action), (out_theirs, other)))
        assert result['state'] == 'done' and reference['state'] == 'done', f'{action["name"]}: {result["state"]} {result.get("error")} / {reference["state"]} {reference.get("error")}'
        if action['kind'] == 'row-count':
            same = result['countOfTables'] == reference['countOfTables']
        else:
            found, wanted = rows_of(out_ours, action['folder']), rows_of(out_theirs, other['folder'])
            row_total += len(found)
            same = found == wanted and result['count'] == reference['count']
        if not same:
            print(f'  {action["name"]}: the two runs found other rows')
            problem += 1
    if not problem:
        print(f'     {len(ours["actionList"])} actions, {row_total} rows: the same in both runs')
    return problem


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--work', help='the folder everything is made in (a temporary one when not said)')
    parser.add_argument('--keep', action='store_true', help='the folder is kept when the test ends')
    parser.add_argument('--chkexec', default=os.path.join(os.path.dirname(TOOL_DIR), 'target', 'debug', 'chkexec'))
    args = parser.parse_args()
    if not os.path.isfile(args.chkexec):
        raise SystemExit(f'{args.chkexec} is not built: cargo build -p chkexec --bin chkexec')
    work = os.path.abspath(args.work) if args.work else tempfile.mkdtemp(prefix='chkexec-plan-resource-')
    os.makedirs(work, exist_ok=True)
    bench = Bench(work, args.chkexec)
    problem = 0

    def exported(plan_id: str, folder: str) -> str:
        """the plan as the app exports it: its resource file, the one YAML file of the folder"""
        shutil.rmtree(folder, ignore_errors=True)
        written = bench.call('pack/export', {'entryList': [{'type': 'resource', 'kind': 'check-plan', 'id': plan_id}], 'isYaml': True, 'path': folder})
        assert len(written['fileList']) == 1, written
        return written['fileList'][0]['path']

    def python_file(plan_id: str, resource_file: str, name: str) -> dict:
        """what python writes of the plan, as a plan file of the format beside the resource file: { path, leftOutList }"""
        with open(resource_file, encoding='utf-8') as stream:
            said = yaml.safe_load(stream)
        assert (said['format'], said['kind'], said['itemList'][0]['pathList']) == ('dmt.resource/1', 'check-plan', [f'/check/plan/{plan_id}']), said['format']
        made = python_plan(bench, plan_id, said['written'])
        path = os.path.join(work, name)
        with open(path, 'w', encoding='utf-8') as stream:
            yaml.safe_dump(made['resource'], stream, allow_unicode=True, sort_keys=False)
        return {'path': path, 'leftOutList': made['leftOutList']}

    try:
        print('1  the example and its two mock Web APIs')
        if not os.path.isdir(bench.ws):
            bench.dmt('example', 'create', bench.ws, '--type', 'medium')
        local = os.path.join(bench.ws, 'example', 'medium-1', 'local-db')
        port_by = {side: bench.serve(os.path.join(local, side)) for side in SIDE_LIST}
        file_by = {side: bench.connection_file(side, port_by[side]) for side in SIDE_LIST}

        print('2  a plan holding every way an action is said, bound to two databases')
        example_plan = next(plan for plan in bench.call('check/plan/list', {})['planList'] if plan.get('isExample'))
        pack = os.path.join(work, 'reference-pack.zip')
        pack_write(pack, plan_build(bench, bench.call('check/plan/get', {'id': example_plan['id']}), port_by['source']))
        plan_id = bench.call('check/input/import', {'path': pack, 'mode': 'plan'})['planList'][0]['id']
        for side in SIDE_LIST:
            connection = bench.call('connection/create', {'name': f'{side} of the mock', 'method': 'webapi', 'url': f'http://127.0.0.1:{port_by[side]}', 'auth': {'kind': 'none'}})['id']
            database = bench.call('database/create', {'name': f'Mock {side}', 'api': 'webapi', 'connection': connection})['id']
            bench.call('check/plan/param/set', {'id': plan_id, 'param': {'id': side, 'type': 'database', 'database': database}})
        bench.call('check/plan/update', {'id': plan_id, 'description': 'Every way an action is said: 検証', 'note': 'kept by plan_resource_test.py', 'option': {'pageSize': 50, 'maxConcurrency': 4, 'retryMax': 6}})
        bench.call('check/plan/save', {'id': plan_id})

        print('3  (a) what python writes of it for the tool, (b) the plan as the app exports it')
        resource_file = exported(plan_id, os.path.join(work, 'exported'))
        python = python_file(plan_id, resource_file, 'python-plan.yaml')

        print('4  chkexec opens both')
        ours, theirs = opened(bench, resource_file), opened(bench, python['path'])
        assert (ours['file']['source'], ours['file']['container'], theirs['file']['source']) == ('check-plan', 'yaml', ''), ours['file']
        assert len(ours['planList']) == 1 and len(ours['planList'][0]['versionList']) == 1, ours['planList']
        assert ours['chosen']['sideName'] == {'source': 'Mock source', 'target': 'Mock target'}, ours['chosen']['sideName']
        assert len(ours['chosen']['actionList']) > 30 and ours['chosen']['leftOutList'], 'the plan holds too little: the test would test nothing'
        problem += held_together('every way an action is said', ours, theirs, python['leftOutList'])

        print('5  both run against the two databases')
        out_by = {}
        for name, path in (('ours', resource_file), ('theirs', python['path'])):
            out_by[name] = os.path.join(work, f'out-{name}')
            shutil.rmtree(out_by[name], ignore_errors=True)
            bench.chk('run', '--plan', path, '--source', file_by['source'], '--target', file_by['target'], '--out', out_by[name])
        problem += runs_held_together(out_by['ours'], out_by['theirs'])
        manifest = yaml.safe_load(open(os.path.join(out_by['ours'], 'check-exec.yaml'), encoding='utf-8'))
        assert (manifest['plan']['file']['container'], manifest['plan']['file']['stored']) == ('yaml', 'plan/source.yaml'), manifest['plan']['file']
        with open(resource_file, 'rb') as given, open(os.path.join(out_by['ours'], 'plan', 'source.yaml'), 'rb') as kept:
            assert given.read() == kept.read(), 'the run does not keep the file as it was given'
        assert sorted(one['id'] for one in manifest['leftOutList']) == sorted(one['id'] for one in ours['chosen']['leftOutList']), manifest['leftOutList']
        examined = json.loads(bench.chk('examine', out_by['ours']).stdout)
        assert examined['integrity']['isSound'], examined['integrity']
        print('     the run keeps the file as it was given, says what was left out, and its folder holds against its plan')

        print('6  the plan of the example: most of its rules come from its migration plan')
        plan = bench.call('check/plan/get', {'id': example_plan['id']})
        migration = next(param for param in plan['paramList'] if param['type'] == 'mig-plan')
        from_map = sorted(action['id'] for action in plan['actionList'] if 'table-map' in ((action.get('identify') or {}).get('from'), (action.get('column') or {}).get('from')))
        alone_file = exported(example_plan['id'], os.path.join(work, 'exported-example'))
        alone = opened(bench, alone_file)['chosen']
        why = f'it takes its rules from a table map of the migration plan {migration["name"]}, which the file does not hold: copy them into the plan in the app (Localize…) and export it again'
        assert from_map and sorted(one['id'] for one in alone['leftOutList']) == from_map, (from_map, [one['id'] for one in alone['leftOutList']])
        assert all(one['why'] == why for one in alone['leftOutList']), sorted(set(one['why'] for one in alone['leftOutList']))[:3]
        # what the file says itself runs, each action as python writes it (python has the migration plan, and writes the others too)
        written_by = {one['id']: one['hash'] for one in opened(bench, python_file(example_plan['id'], alone_file, 'python-example.yaml')['path'])['chosen']['actionList']}
        assert alone['actionList'] and alone['errorCount'] == 0 and all(written_by.get(one['id']) == one['hash'] for one in alone['actionList']), [one['name'] for one in alone['actionList'] if written_by.get(one['id']) != one['hash']]
        assert set(from_map) <= set(written_by), 'python writes none of the actions whose rules come from a table map: the test would test nothing'
        print(f'     alone: {len(alone["actionList"])} actions run as python writes them, {len(from_map)} are left out: {why[:92]}…')
        bench.call('check/plan/localize', {'id': example_plan['id'], 'param': migration['id']})
        localized_file = exported(example_plan['id'], os.path.join(work, 'exported-localized'))
        python = python_file(example_plan['id'], localized_file, 'python-localized.yaml')
        ours, theirs = opened(bench, localized_file), opened(bench, python['path'])
        assert len(ours['chosen']['actionList']) > 20, 'the plan holds too little: the test would test nothing'
        problem += held_together('its rules localized', ours, theirs, python['leftOutList'])
    finally:
        bench.stop()
        if not args.keep and not args.work:
            shutil.rmtree(work, ignore_errors=True)
    print('PASSED' if not problem else f'FAILED: {problem} differences')
    return 1 if problem else 0


if __name__ == '__main__':
    sys.exit(main())
