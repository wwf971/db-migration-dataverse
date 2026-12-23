"""A folder the app prepares for the Migration check execution tool (doc/chk_impl_run_folder.md), run by that tool
and held against the Migration check: every row judged the same.

    1  the medium example, its two local databases served as mock Web APIs asking for a token
    2  a migration check plan holding every way an action is said (the plan of reference_test.py, taken in from
       its pack), bound to the two, the target through a pool of two connections
    3  the reference: the plan executed by the Migration check
    4  the folder prepared of the plan (check/run-folder/write): plain YAML files, its config.yaml the very text the
       tool writes itself. The tool started in it lists the plan and the three connections; the plan chosen, the
       connections ticked (the two of the target a pool), nothing lacking (the tokens came with the files), Start
       pressed, every action run into {output folder}/{folder the plan names}/{time of the run}
    5  every row held together; no token anywhere in what the run wrote
    6  the same of the plan the execution froze, as a zip extracted, the plan changed since; then the plan added
       to the first folder under another name: listed beside the first
    7  one check item run alone (run/start actionId): a run of that one and no other, into a folder of its own
       ({folder of the plan}/{its place}.{its name}/{time}; of one that names a folder in the plan file, that
       folder), its workbook beside the folder of its run, what it found the same as in the run of them all;
       left before it ran, the tool started again finds it as the last run of that check item and goes on with it

    python3 tests/run_folder_test.py [--work DIR] [--keep] [--chkexec PATH]

It needs the python of the backend and the command line of the core with its server
(cargo build -p chkexec --features dev-server --bin chkexec).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from reference_test import TOOL_DIR, Bench, compare, pack_write, plan_build, port_free  # noqa: E402

TOKEN = 'token-of-the-mock-4711'


class FolderBench(Bench):
    def serve_locked(self, folder: str) -> int:
        """a mock Web API answering nobody without the token"""
        port = port_free()
        log = open(os.path.join(self.work, f'mock-{port}.log'), 'w')
        self.server_list.append(subprocess.Popen([sys.executable, '-m', 'dmt', 'local', 'serve', folder, '--port', str(port), '--token', TOKEN], cwd=os.path.join(os.path.dirname(TOOL_DIR), 'backend'), env=self.env, stdout=log, stderr=log))
        for _ in range(100):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{port}/api/data/v9.2/WhoAmI', timeout=1).read()
                raise SystemExit('the mock answers without its token: the test would test nothing')
            except urllib.error.HTTPError:
                return port
            except OSError:
                time.sleep(0.1)
        raise SystemExit(f'the mock Web API of {folder} did not start')

    def run_in_folder(self, folder: str, written: dict, plan_folder: str, only: int = 0, is_left: bool = False, go_on: str = '') -> str:
        """the tool started in a folder prepared for it, as its window is: the plan chosen from its list, the
        connections of each side ticked, Start, then every action. The folder of the run.
        only: the check item of that place alone (is_left: its run left before it runs; go_on: the run found
        as the last of that check item gone on with, which must be this folder)"""
        port = port_free()
        server = subprocess.Popen([self.chkexec, 'serve', '--port', str(port), '--config', folder], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

        def ask(name: str, param: dict = None, check: bool = True):
            request = urllib.request.Request(f'http://127.0.0.1:{port}/api', data=json.dumps({'name': name, 'param': param or {}}).encode('utf-8'), headers={'Content-Type': 'application/json'})
            answer = json.loads(urllib.request.urlopen(request, timeout=120).read())
            if check and answer['code'] != 0:
                raise SystemExit(f'{name} refused: {answer["message"]}')
            return answer['data'] if check else answer
        try:
            for line in server.stdout:
                if line.startswith('chkexec serve:'):
                    break
            else:
                raise SystemExit('the tool did not start')
            setup = ask('setup/get')
            assert setup['config']['state'] == 'sound', setup['config']['problemList']
            library = setup['library']
            assert not library['otherList'], library['otherList']
            # what the folders hold is what was written, each file told by what it holds
            plan_by = {one['file']: one for one in library['planList']}
            connection_by = {one['file']: one for one in library['connectionList']}
            assert written['planFile'] in plan_by, (written['planFile'], list(plan_by))
            assert sorted(connection_by) == sorted(one['file'] for one in written['connectionFileList']), list(connection_by)
            assert TOKEN not in json.dumps(setup), 'the setup shows a token'
            setup = ask('plan/open', {'path': plan_by[written['planFile']]['path']})
            for one in written['connectionFileList']:
                for side in one['sideList']:
                    setup = ask('connection/add', {'side': side, 'path': connection_by[one['file']]['path']})
            assert [one['lack'] for one in setup['connectionList']] == [''] * 3, setup['connectionList']
            assert not any(setup['environmentProblem'].values()), setup['environmentProblem']
            assert TOKEN not in json.dumps(setup), 'the setup shows a token'
            print('     its setup: ' + ', '.join(f'{one["side"]} {one["name"]}' for one in setup['connectionList']) + f'; {len(setup["plan"]["chosen"]["actionList"])} actions, {setup["plan"]["chosen"]["errorCount"]} errors')
            if only:
                return self.only_run(ask, setup, folder, written, plan_folder, only, is_left, go_on)
            state = ask('run/start')
            out_dir = state['outDir']
            # under the output folder of the config file, in the folder of its plan, named by the time it started
            assert os.path.realpath(os.path.dirname(out_dir)) == os.path.join(os.path.realpath(folder), written['folder']['output'], *plan_folder.split('/')), out_dir
            assert re.fullmatch(r'\d{8}_\d{8}[+-]\d{2}(\d{2})?(_\d+)?', os.path.basename(out_dir)), out_dir
            while state.get('nextOrder'):
                ask('run/action/start', {'order': state['nextOrder']})
                state = ask('run/state')
                while state['going']:
                    time.sleep(0.05)
                    state = ask('run/state')
            return out_dir
        finally:
            server.terminate()
            server.wait()


    def only_run(self, ask, setup: dict, folder: str, written: dict, plan_folder: str, only: int, is_left: bool, go_on: str) -> str:
        action = setup['plan']['chosen']['actionList'][only - 1]
        count = len(setup['plan']['chosen']['actionList'])
        plan_dir = os.path.join(os.path.realpath(folder), written['folder']['output'], *plan_folder.split('/'))
        # where it would go, said before it is started: the folder the check item names, else one of its place and name
        seen = ask('output/check', {'actionId': action['id']})
        item_dir = os.path.realpath(seen['planDir'])
        if action.get('outputFolder'):
            assert item_dir == os.path.join(os.path.realpath(folder), written['folder']['output'], *action['outputFolder'].split('/')), (item_dir, action['outputFolder'])
        else:
            assert os.path.dirname(item_dir) == plan_dir and os.path.basename(item_dir).startswith(f'{only:02}.'), (item_dir, plan_dir)
        if go_on:
            last = seen['lastRun']
            assert last and os.path.realpath(last['path']) == os.path.realpath(go_on) and last['isSamePlan'] and not last['isComplete'] and last['actionCount'] == 1, last
            state = ask('run/start', {'runDir': last['path']})
        else:
            state = ask('run/start', {'actionId': action['id']})
        out_dir = state['outDir']
        assert os.path.realpath(os.path.dirname(out_dir)) == item_dir, (out_dir, item_dir)
        # a run of that one and no other: the first of its run, saying which one of its plan it is
        assert [one['name'] for one in state['actionList']] == [action['name']] and state['nextOrder'] == 1, state['actionList']
        assert (state['only']['id'], state['only']['order'], state['only']['count']) == (action['id'], only, count), state['only']
        if is_left:
            ask('run/close')
            return out_dir
        ask('run/action/start', {'order': 1})
        state = ask('run/state')
        while state['going']:
            time.sleep(0.05)
            state = ask('run/state')
        assert state['isComplete'] and state['actionDoneCount'] == 1, state
        # its workbook beside the folder of its run, named by its place in the plan
        book_list = [name for name in os.listdir(item_dir) if name.endswith('.xlsx')]
        assert len(book_list) == 1 and re.fullmatch(rf'\d{{8}}_\d{{8}}[+-]\d{{2}}(\d{{2}})?_{only:02}_.+\.xlsx', book_list[0]), book_list
        ask('run/close')
        # the folder examined: every result of it came from the plan it holds
        examined = ask('examine/open', {'path': out_dir})
        assert examined['integrity']['isSound'] and examined['only']['order'] == only, examined['integrity']
        ask('examine/close')
        return out_dir


def count_of(out_dir: str, name: str) -> dict:
    """what the check item of that name found in a run: the counts of its result"""
    import yaml
    with open(os.path.join(out_dir, 'check-exec.yaml'), encoding='utf-8') as stream:
        manifest = yaml.safe_load(stream)
    said = next(one for one in manifest['actionList'] if one['name'] == name)
    with open(os.path.join(out_dir, said['folder'], 'result.yaml'), encoding='utf-8') as stream:
        result = yaml.safe_load(stream)
    # (a count of two tables says the two counts, a check of rows what was found of them; with what it says in a line)
    return {key: result.get(key) for key in ('state', 'isClean', 'summary', 'count', 'countOfTables', 'rowCount', 'columnDiffList')}


def secret_free_check(folder: str) -> None:
    for where, _dirs, names in os.walk(folder):
        for name in names:
            with open(os.path.join(where, name), 'rb') as stream:
                data = stream.read()
            assert TOKEN.encode() not in data, f'{os.path.join(where, name)} holds the token'
            if name.endswith('.zip'):
                with zipfile.ZipFile(os.path.join(where, name)) as archive:
                    assert all(TOKEN.encode() not in archive.read(one) for one in archive.namelist()), f'{name} holds the token'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--work', help='the folder everything is made in (a temporary one when not said)')
    parser.add_argument('--keep', action='store_true', help='the folder is kept when the test ends')
    parser.add_argument('--chkexec', default=os.path.join(os.path.dirname(TOOL_DIR), 'target', 'debug', 'chkexec'))
    args = parser.parse_args()
    if not os.path.isfile(args.chkexec):
        raise SystemExit(f'{args.chkexec} is not built: cargo build -p chkexec --features dev-server --bin chkexec')
    work = os.path.abspath(args.work) if args.work else tempfile.mkdtemp(prefix='chkexec-folder-')
    os.makedirs(work, exist_ok=True)
    bench = FolderBench(work, args.chkexec)
    problem = 0
    try:
        print('1  the example and its two mock Web APIs, asking for a token')
        if not os.path.isdir(bench.ws):
            bench.dmt('example', 'create', bench.ws, '--type', 'medium')
        local = os.path.join(bench.ws, 'example', 'medium-1', 'local-db')
        open_port = bench.serve(os.path.join(local, 'source'))
        port_by = {side: bench.serve_locked(os.path.join(local, side)) for side in ('source', 'target')}

        print('2  a plan holding every way an action is said, its target reached through a pool')
        example_plan = next(plan for plan in bench.call('check/plan/list', {})['planList'] if plan.get('isExample'))
        pack = os.path.join(work, 'reference-pack.zip')
        pack_write(pack, plan_build(bench, bench.call('check/plan/get', {'id': example_plan['id']}), open_port))
        plan_id = bench.call('check/input/import', {'path': pack, 'mode': 'plan'})['planList'][0]['id']
        for side, count in (('source', 1), ('target', 2)):
            connection_list = []
            for index in range(count):
                made = bench.call('connection/create', {'name': f'{side} {index + 1}', 'method': 'webapi', 'url': f'http://127.0.0.1:{port_by[side]}', 'auth': {'kind': 'bearer'}})
                bench.call('connection/secret/set', {'id': made['id'], 'secret': {'token': TOKEN}})
                connection_list.append(made['id'])
            database = bench.call('database/create', {'name': f'Mock {side}', 'api': 'webapi', 'connection': connection_list[0]})['id']
            for connection in connection_list[1:]:
                bench.call('database/connection/add', {'id': database, 'connectionList': [connection]})
            param = {'id': side, 'type': 'database', 'database': database}
            if count > 1:
                param['pool'] = bench.call('pool/create', {'name': f'Pool of the {side}', 'database': database, 'connectionList': connection_list, 'workerPerConnection': 2})['id']
            bench.call('check/plan/param/set', {'id': plan_id, 'param': param})
        bench.call('check/plan/save', {'id': plan_id})

        print('3  the reference: the Migration check')
        exec_id = bench.call('check/exec/create', {'plan': plan_id})['id']
        print('    ', bench.dmt('--project', bench.ws, 'check-exec', 'run', exec_id).strip().splitlines()[-1])

        print('4  the folder prepared of the plan, and the tool started in it')
        seen = bench.call('check/run-folder/preview', {'plan': plan_id})
        assert not [one for one in seen['actionList'] if one['why']], [one for one in seen['actionList'] if one['why']]
        written = bench.call('check/run-folder/write', {'plan': plan_id, 'path': work, 'folderName': 'tool', 'description': 'run_folder_test.py', 'outputFolder': '01.reference/all ways'})
        # its config file is the text the tool writes when it prepares a folder itself
        beside = os.path.join(work, 'made-by-the-tool')
        shutil.rmtree(beside, ignore_errors=True)
        folder = written['folder']
        subprocess.run([args.chkexec, 'folder-new', beside, '--connection', folder['connection'], '--plan', folder['plan'], '--output', folder['output']], check=True, stdout=subprocess.DEVNULL)
        with open(os.path.join(written['path'], 'config.yaml'), encoding='utf-8') as stream:
            config_text = stream.read()
        with open(os.path.join(beside, 'config.yaml'), encoding='utf-8') as stream:
            assert stream.read().replace('description: ""', 'description: "run_folder_test.py"') == config_text, 'the config file of the app is not the one the tool writes'
        out_dir = bench.run_in_folder(written['path'], written, '01.reference/all ways')

        print('5  every row held together')
        problem += compare(bench, exec_id, out_dir)
        secret_free_check(out_dir)
        print('     no token in anything the run wrote')

        print('6  the folder of the plan the execution froze, as a zip, the plan changed since')
        bench.call('check/plan/update', {'id': plan_id, 'actionIdList': [], 'option': {'batchSize': 9}})
        action_id = bench.call('check/plan/get', {'id': plan_id})['actionList'][0]['id']
        bench.call('check/plan/action/remove', {'id': plan_id, 'action': action_id})
        zipped = bench.call('check/run-folder/write', {'exec': exec_id, 'container': 'zip', 'path': os.path.join(work, 'handed-on.zip'), 'folderName': 'handed on'})
        elsewhere = os.path.join(work, 'elsewhere')
        shutil.rmtree(elsewhere, ignore_errors=True)
        with zipfile.ZipFile(zipped['path']) as archive:
            archive.extractall(elsewhere)
        plan_name = bench.call('check/plan/get', {'id': plan_id})['name']
        problem += compare(bench, exec_id, bench.run_in_folder(os.path.join(elsewhere, 'handed on'), zipped, plan_name), 'from the execution: ')
        # the plan of the execution added to the first folder under another name: listed beside the first, run the same
        added = bench.call('check/run-folder/write', {'exec': exec_id, 'container': 'into', 'path': written['path'], 'planFileName': 'as the execution froze it'})
        assert (added['fileList'], len(added['keptList'])) == ([f'{folder["plan"]}/as the execution froze it.yaml'], 3), added
        problem += compare(bench, exec_id, bench.run_in_folder(written['path'], added, plan_name), 'added to the folder: ')

        print('7  one check item run alone, into a folder of its own')
        with open(os.path.join(out_dir, 'check-exec.yaml'), encoding='utf-8') as stream:
            import yaml
            name_list = [one['name'] for one in yaml.safe_load(stream)['actionList']]
        for place in (1, 30, len(name_list)):
            left = bench.run_in_folder(written['path'], written, '01.reference/all ways', only=place, is_left=True)
            alone = bench.run_in_folder(written['path'], written, '01.reference/all ways', only=place, go_on=left)
            assert alone == left, (alone, left)
            found, whole = count_of(alone, name_list[place - 1]), count_of(out_dir, name_list[place - 1])
            if found != whole:
                problem += 1
                print(f'     DIFFERENT: {name_list[place - 1]} alone found {found}, among them all {whole}')
            else:
                print(f'     {place:02} {name_list[place - 1]}: {os.path.relpath(alone, written["path"])}; found the same as among them all')
            secret_free_check(os.path.dirname(alone))
        # a check item that names a folder in its plan file (here: every one of the plan, by its place): into that one
        named = bench.call('check/run-folder/write', {'exec': exec_id, 'container': 'into', 'path': written['path'], 'planFileName': 'with folders', 'isConnectionTaken': False,
                                                      'actionOutputFolderDefault': 'by item/${index:02}'})
        alone = bench.run_in_folder(written['path'], {**written, 'planFile': named['fileList'][0].split('/')[-1]}, plan_name, only=2)
        assert os.path.relpath(alone, written['path']).split(os.sep)[1:3] == ['by item', '02'], alone
        if count_of(alone, name_list[1]) != count_of(out_dir, name_list[1]):
            problem += 1
            print(f'     DIFFERENT: {name_list[1]} alone, in the folder it names')
        else:
            print(f'     02 {name_list[1]}: {os.path.relpath(alone, written["path"])} (the folder it names); found the same as among them all')
    finally:
        bench.stop()
        if not args.keep and not args.work:
            shutil.rmtree(work, ignore_errors=True)
    print('PASSED' if not problem else f'FAILED: {problem} differences')
    return 1 if problem else 0


if __name__ == '__main__':
    sys.exit(main())
