"""A folder the app prepares for the Migration check execution tool (doc/chk_impl_run_folder.md), run by that tool
and held against the Migration check: every row judged the same.

    1  the medium example, its two local databases served as mock Web APIs asking for a token
    2  a migration check plan holding every way an action is said (the plan of reference_test.py, taken in from
       its pack), bound to the two, the target through a pool of two connections
    3  the reference: the plan executed by the Migration check
    4  the folder prepared of the plan (check/run-folder/write), the tool started with it: its setup fixed, nothing
       lacking (the tokens came with the folder), Start pressed, every action run
    5  every row held together; no token anywhere in what the run wrote
    6  the same of the plan the execution froze, as a zip extracted, the plan changed since

    python3 tests/run_folder_test.py [--work DIR] [--keep] [--chkexec PATH]

It needs the python of the backend and the command line of the core with its server
(cargo build -p chkexec --features dev-server --bin chkexec).
"""
from __future__ import annotations

import argparse
import json
import os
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

    def run_in_folder(self, config_dir: str) -> str:
        """the tool started with a config folder, as its window is: Start, then every action. The folder of the run"""
        port = port_free()
        server = subprocess.Popen([self.chkexec, 'serve', '--port', str(port), '--config', config_dir], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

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
            assert setup['config']['state'] == 'fixed', setup['config']['problemList']
            assert [one['lack'] for one in setup['connectionList']] == [''] * 3, setup['connectionList']
            assert TOKEN not in json.dumps(setup), 'the setup shows a token'
            assert ask('connection/add', {'side': 'source', 'path': '/x'}, check=False)['code'] != 0, 'the setup is not fixed'
            print('     its setup: ' + ', '.join(f'{one["side"]} {one["name"]}' for one in setup['connectionList']) + f'; {len(setup["plan"]["chosen"]["actionList"])} actions, {setup["plan"]["chosen"]["errorCount"]} errors')
            state = ask('run/start')
            out_dir = state['outDir']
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

        print('4  the folder prepared of the plan, and the tool started with it')
        seen = bench.call('check/run-folder/preview', {'plan': plan_id})
        assert not [one for one in seen['actionList'] if one['why']], [one for one in seen['actionList'] if one['why']]
        written = bench.call('check/run-folder/write', {'plan': plan_id, 'path': work, 'folderName': 'config', 'description': 'run_folder_test.py'})
        out_dir = bench.run_in_folder(written['path'])
        assert os.path.dirname(out_dir) == written['path'], out_dir

        print('5  every row held together')
        problem += compare(bench, exec_id, out_dir)
        secret_free_check(out_dir)
        print('     no token in anything the run wrote')

        print('6  the folder of the plan the execution froze, as a zip, the plan changed since')
        bench.call('check/plan/update', {'id': plan_id, 'actionIdList': [], 'option': {'batchSize': 9}})
        action_id = bench.call('check/plan/get', {'id': plan_id})['actionList'][0]['id']
        bench.call('check/plan/action/remove', {'id': plan_id, 'action': action_id})
        zipped = bench.call('check/run-folder/write', {'exec': exec_id, 'container': 'zip', 'path': os.path.join(work, 'handed-on.zip')})
        beside = os.path.join(work, 'elsewhere')
        shutil.rmtree(beside, ignore_errors=True)
        with zipfile.ZipFile(zipped['path']) as archive:
            archive.extractall(beside)
        problem += compare(bench, exec_id, bench.run_in_folder(os.path.join(beside, 'config')), 'from the execution: ')
    finally:
        bench.stop()
        if not args.keep and not args.work:
            shutil.rmtree(work, ignore_errors=True)
    print('PASSED' if not problem else f'FAILED: {problem} differences')
    return 1 if problem else 0


if __name__ == '__main__':
    sys.exit(main())
