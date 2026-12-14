"""The doc page of a project, through react-doc (doc/dmt_impl_doc_page.md).

The tool reads its migration schema from the files (dmt/schema/frontend_object.py) and writes it only
through react-doc, so that every write is a version with its hash, recorded in its item list, as the
asset layer of react-doc wants it:

    doc_page_init      react-doc init page {project}/doc, the packages the schema needs named in its entry
    DocServer          react-doc dev {project}/doc, a process of its own on a port of 127.0.0.1, found
                       again by doc-server.lock; what the ui shows as the migration schema
    DocApi             the asset api of that server: /__doc-asset/object-frontend/* and /item/update

Where react-doc is: DMT_REACT_DOC (a checkout, or the folder of an installed copy), else the first of
the app's configuration reactDoc.pathCandidateList (doc/dmt_impl_config.md, relative ones from this
repository) holding its command line, else `react-doc` on the PATH.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from typing import List, Optional

import requests

from dmt.core.config import config_get
from dmt.core.error import DmtError, CODE_EXTERNAL, external, invalid, not_found
from dmt.core.project import Project
from dmt.util.process import detached_kwargs, pid_alive, process_tree_end
from dmt.util.fileio import json_read, json_write_atomic, text_read, text_write_atomic

TOOL_MAIN_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PACKAGE_DIR = os.path.join(TOOL_MAIN_DIR, 'react-doc-package')
DOC_ALIAS = 'migration'
SERVER_LOCK = 'doc-server.lock'
STOP_WAIT_SEC = 5.0
PACKAGE_LIST_TEXT = """
# the packages of the objects of the workspace (db-migration-tool doc/dmt_impl_doc_page.md): the type
# db-migration.workspace of db-migration-tool (served with --package-dir naming its folder), the config
# layers of app-config, the card diagrams of cloud-dev-vis
packageList:
  - name: cloud-dev-vis
  - name: app-config
  - name: db-migration-tool
"""


def react_doc_folder_list() -> List[str]:
    """where react-doc may be, in order: DMT_REACT_DOC, then reactDoc.pathCandidateList of the
    configuration (absolute, `~/`, or from this repository)"""
    root = os.environ.get('DMT_REACT_DOC')
    out = [os.path.abspath(root)] if root else []
    for one in config_get()['reactDoc']['pathCandidateList']:
        out.append(os.path.normpath(os.path.join(TOOL_MAIN_DIR, os.path.expanduser(one))))
    return out


def react_doc_cli() -> List[str]:
    for one in react_doc_folder_list():
        cli = os.path.join(one, 'main', 'frontend', 'cli', 'doc-cli.js')
        if os.path.isfile(cli):
            node = shutil.which('node')
            if not node:
                raise external('react-doc needs node, which is not on the PATH')
            return [node, cli]
    found = shutil.which('react-doc')
    if found:
        return [found]
    raise external('react-doc is not found: set DMT_REACT_DOC to its folder, or reactDoc.pathCandidateList in the configuration (doc/dmt_impl_config.md)')


def doc_page_init(project: Project, title: str = '') -> dict:
    """the doc page of a project: react-doc's own scaffold, then the packages in its entry"""
    folder = project.doc_dir
    # the object of a database may lie there already (the tool writes it itself): a folder is a doc
    # page once it has its entry
    if os.path.isfile(os.path.join(folder, '.doc-page', 'entry.yaml')):
        raise invalid(f'{folder} is a doc page already')
    argv = react_doc_cli() + ['init', 'page', folder, '--alias', DOC_ALIAS, '--title', title or project.name]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise external(f'react-doc init failed: {done.stderr.strip() or done.stdout.strip()}')
    entry = os.path.join(folder, '.doc-page', 'entry.yaml')
    text_write_atomic(entry, text_read(entry).rstrip('\n') + '\n' + PACKAGE_LIST_TEXT)
    return {'dir': folder, 'output': done.stdout}


def process_tree_kill(pid) -> None:
    """a process and its group ended for good (KILL): what a TERM did not end. Windows' taskkill /F ends it already"""
    if os.name == 'nt':
        return
    try:
        os.killpg(os.getpgid(int(pid)), 9)
    except (OSError, ProcessLookupError, TypeError, ValueError):
        try:
            os.kill(int(pid), 9)
        except (OSError, ProcessLookupError, TypeError, ValueError):
            pass


def _port_free() -> int:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class DocServer:
    def __init__(self, project: Project):
        self.project = project
        self.lock_file = project.path(SERVER_LOCK)

    def status(self) -> dict:
        lock = json_read(self.lock_file, None) if os.path.exists(self.lock_file) else None
        if not lock or not pid_alive(lock.get('pid')):
            return {'isRunning': False}
        try:
            answer = requests.get(f'{lock["url"]}/__doc-asset/status', timeout=2)
            is_ready = answer.status_code == 200
        except requests.RequestException:
            is_ready = False
        return {'isRunning': True, 'isReady': is_ready, **lock}

    def start(self, port: Optional[int] = None, wait_sec: float = 90.0) -> dict:
        found = self.status()
        if found.get('isRunning'):
            return found
        if not os.path.isdir(os.path.join(self.project.doc_dir, '.doc-page')):
            raise not_found(f'the project has no doc page at {self.project.doc_dir} (doc/init)')
        port = port or _port_free()
        argv = react_doc_cli() + ['dev', self.project.doc_dir, '--alias', DOC_ALIAS, '--port', str(port),
                                  '--package-dir', PACKAGE_DIR, '--no-backend']
        log = open(self.project.path('doc-server.log'), 'a', encoding='utf-8')
        process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   cwd=self.project.doc_dir, **detached_kwargs())
        log.close()
        # react-doc listens on localhost only (its --host would open every address)
        lock = {'pid': process.pid, 'port': port, 'url': f'http://localhost:{port}', 'time': time.time()}
        json_write_atomic(self.lock_file, lock)
        deadline = time.time() + wait_sec
        while time.time() < deadline:
            if process.poll() is not None:
                raise external(f'react-doc dev ended at once (code {process.returncode}): see doc-server.log')
            status = self.status()
            if status.get('isReady'):
                return status
            time.sleep(0.5)
        raise external(f'react-doc dev did not answer within {wait_sec:.0f}s: see doc-server.log')

    def stop(self) -> dict:
        lock = json_read(self.lock_file, None) if os.path.exists(self.lock_file) else None
        if lock and pid_alive(lock.get('pid')):
            process_tree_end(lock['pid'])
            # react-doc closes its server on TERM, which may never end (vite busy): ended for good after a while
            deadline = time.time() + STOP_WAIT_SEC
            while pid_alive(lock['pid']) and time.time() < deadline:
                time.sleep(0.1)
            if pid_alive(lock['pid']):
                process_tree_kill(lock['pid'])
        if os.path.exists(self.lock_file):
            os.remove(self.lock_file)
        return {'isRunning': False}

    def api(self) -> 'DocApi':
        status = self.status()
        if not status.get('isReady'):
            status = self.start()
        return DocApi(status['url'])


class DocApi:
    def __init__(self, url: str):
        self.url = url.rstrip('/')

    def call(self, method: str, route: str, body: Optional[dict] = None) -> dict:
        try:
            answer = requests.request(method, f'{self.url}/__doc-asset{route}', json=body, timeout=60)
        except requests.RequestException as error:
            raise external(f'react-doc did not answer {route}: {error}')
        try:
            data = answer.json()
        except ValueError:
            raise external(f'react-doc answered {route} with {answer.status_code}: {answer.text[:300]}')
        if data.get('code') != 0:
            raise DmtError(CODE_EXTERNAL, f'react-doc refused {route}: {data.get("message")}', data)
        return data.get('data') or {}

    def config(self) -> dict:
        return self.call('GET', '/object-frontend/config')

    def object_create(self, type_id: str, name: str, description: str = '', alias: str = DOC_ALIAS) -> str:
        data = self.call('POST', '/object-frontend/create', {'docPageAlias': alias, 'typeId': type_id, 'name': name, 'description': description})
        return data['id']

    def object_meta_set(self, object_id: str, **patch) -> dict:
        return self.call('POST', '/object-frontend/meta/set', {'id': object_id, **patch})

    def asset_create(self, object_id: str, kind: str, text: str, key: str = '', name: str = '', path_list: Optional[List[str]] = None,
                     partition: Optional[str] = None) -> dict:
        body = {'id': object_id, 'kind': kind, 'text': text, 'lang': 'yaml', 'key': key or None, 'name': name or None,
                'pathList': path_list or None, 'partition': partition}
        return self.call('POST', '/object-frontend/asset/create', {k: v for k, v in body.items() if v is not None})

    def item_update(self, item_id: str, text: str, hash_base: str, note: str = '') -> dict:
        return self.call('POST', '/item/update', {'store': 'local', 'itemId': item_id, 'hashBase': hash_base, 'text': text, 'note': note or None})
