"""The tests run against a backend over http (doc/dmt_impl_rust.md#tests-held-to-python): the same test calls
the apis of python in this process, or of a dmt serve, by their names, and expects the same answers. So the
Rust version of the backend is held to the python one by the tests python already has.

    DMT_TEST_BACKEND    (not set)          api_call of the registry, in this process: python, the reference
                        rust               the Rust dmt serve (DMT_TEST_RUST_BACKEND, else target/debug/dmt of the
                                           checkout: cargo build -p dmt-backend), started here with this python
                                           for what it passes on (DMT_PYTHON)
                        python             python's dmt serve, started here: the adapter itself held to the
                                           reference
                        http://host:port   a backend started by whoever runs the tests (DMT_TEST_TOKEN, its
                                           token); the environment of the tests is not followed then

A backend started here serves one environment: the variables DMT_* of this process when it is called. A test
naming another data folder (DMT_DATA_DIR in its setUp) is answered by a backend of that folder, started then;
the last few stay, the others are ended.

`api_call` of `dmt.api.registry` is replaced by tests/__init__.py before any test imports it, when
DMT_TEST_BACKEND is set; `ApiContext(project_root)` of a call becomes its parameter `project`. A test that
reaches into python itself between its calls (a function of the tool patched, a process-wide state read) is
marked `@in_process`: its calls stay in this process, whatever the backend (the part it tests is held to
Rust by a test written again in Rust beside it).
"""
from __future__ import annotations

import atexit
import functools
import http.client
import json
import os
import secrets
import subprocess
import sys
import threading
import unittest
from typing import Dict, List, Optional, Tuple

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPOSITORY_DIR = os.path.dirname(BACKEND_DIR)
ENV_BACKEND = 'DMT_TEST_BACKEND'
# how many backends of other environments are kept running
KEPT_MAX = 3

# set while a test marked @in_process runs (tests run one after the other; a thread it starts follows it)
_in_process_depth = 0
_lock = threading.RLock()
_api_call_in_process = None
# (environment) -> (process, url, token), the latest used last
_started: Dict[Tuple, Tuple[subprocess.Popen, str, str]] = {}


def backend_kind() -> str:
    return os.environ.get(ENV_BACKEND, '')


def is_over_http() -> bool:
    return bool(backend_kind()) and _in_process_depth == 0


def _environment_key() -> Tuple:
    return tuple(sorted((key, value) for key, value in os.environ.items() if key.startswith('DMT_') and not key.startswith('DMT_TEST_')))


def rust_backend_path() -> str:
    named = os.environ.get('DMT_TEST_RUST_BACKEND')
    if named:
        return named
    return os.path.join(REPOSITORY_DIR, 'target', 'debug', 'dmt.exe' if sys.platform == 'win32' else 'dmt')


def _start(kind: str) -> Tuple[subprocess.Popen, str, str]:
    token = secrets.token_hex(16)
    env = dict(os.environ, PYTHONUTF8='1')
    for key in [key for key in env if key.startswith('DMT_TEST_')]:
        env.pop(key)
    if kind == 'rust':
        exe = rust_backend_path()
        if not os.path.isfile(exe):
            raise RuntimeError(f'{ENV_BACKEND}=rust: the Rust backend is not built ({exe}): cargo build -p dmt-backend')
        command = [exe, 'serve', '--port', '0', '--token', token]
        # what it passes on is answered by this very python, with this very package
        env.update(DMT_PYTHON=sys.executable, DMT_BACKEND_DIR=BACKEND_DIR)
    elif kind == 'python':
        command = [sys.executable, '-m', 'dmt', 'serve', '--port', '0', '--token', token]
        env['PYTHONPATH'] = BACKEND_DIR + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    else:
        raise RuntimeError(f'{ENV_BACKEND} is rust, python or the url of a backend: {kind}')
    process = subprocess.Popen(command, cwd=BACKEND_DIR, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8')
    for line in process.stdout:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('event') == 'ready':
            # what it says after is read, so it never waits on a full pipe; closed when it ends
            def drain(stream=process.stdout):
                for _ in stream:
                    pass
                stream.close()
            threading.Thread(target=drain, daemon=True).start()
            return process, event['url'], token
    process.wait(timeout=10)
    raise RuntimeError(f'{ENV_BACKEND}={kind}: the backend ended before it was ready (code {process.returncode}): {" ".join(command)}')


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


@atexit.register
def _stop_all() -> None:
    with _lock:
        for process, _url, _token in _started.values():
            _stop(process)
        _started.clear()


def backend_of_environment() -> Tuple[str, str]:
    """(url, token) of the backend answering this environment, started when there is none"""
    kind = backend_kind()
    if kind.startswith('http://') or kind.startswith('https://'):
        return kind.rstrip('/'), os.environ.get('DMT_TEST_TOKEN', '')
    key = _environment_key()
    with _lock:
        found = _started.pop(key, None)
        if found is not None and found[0].poll() is not None:
            found = None
        if found is None:
            found = _start(kind)
        _started[key] = found
        while len(_started) > KEPT_MAX:
            oldest = next(iter(_started))
            _stop(_started.pop(oldest)[0])
        return found[1], found[2]


def api_call_http(name: str, param: Optional[dict] = None, ctx=None) -> dict:
    """api_call of the registry, answered by the backend over http: the same answer, { code, message, data }"""
    if not is_over_http():
        return _api_call_in_process(name, param, ctx)
    body = param
    if isinstance(param, dict) or param is None:
        body = dict(param or {})
        project_root = getattr(ctx, 'project_root', None)
        if project_root and 'project' not in body:
            body['project'] = project_root
    url, token = backend_of_environment()
    host_port = url.split('://', 1)[1]
    connection = http.client.HTTPConnection(host_port, timeout=600)
    try:
        connection.request('POST', f'/api/{name}', body=json.dumps(body).encode('utf-8'), headers={'Content-Type': 'application/json', 'X-Dmt-Token': token})
        answer = connection.getresponse()
        return json.loads(answer.read() or b'{}')
    finally:
        connection.close()
        # the backend may have written: what this process keeps read is looked at again, as a call of the
        # registry here makes it (dmt/core/workspace_object.py call_begin)
        from dmt.core.workspace_object import call_begin
        call_begin()


def install() -> None:
    """api_call of the registry carried over http, for every test importing it after this"""
    global _api_call_in_process
    from dmt.api import registry
    if _api_call_in_process is None:
        _api_call_in_process = registry.api_call
        registry.api_call = api_call_http


def in_process(what):
    """a test (a method or a class) whose calls stay in this process whatever DMT_TEST_BACKEND says: it reaches
    into python itself between them (a function of the tool patched, a state of this process read)"""
    if isinstance(what, type):
        # the run of each of its tests, setUp and tearDown with it; a class deriving from it too
        what.run = in_process(what.run)
        return what

    @functools.wraps(what)
    def run(*arg_list, **arg_map):
        global _in_process_depth
        _in_process_depth += 1
        try:
            return what(*arg_list, **arg_map)
        finally:
            _in_process_depth -= 1
    return run


def skip_unless_built(test: unittest.TestCase) -> str:
    """the Rust backend for a test of it: its path, the test skipped when it is not built"""
    exe = rust_backend_path()
    if not os.path.isfile(exe):
        test.skipTest(f'the Rust backend is not built ({exe}): cargo build -p dmt-backend')
    return exe
