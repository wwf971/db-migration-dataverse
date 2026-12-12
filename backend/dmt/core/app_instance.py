"""The windows working on one data folder at once (doc/dmt_impl_config.md#several-windows-on-one-data-folder).

Every executable of the app (DbMigrationTool, MigrationCheck, Sql2FetchXml, and a second window of any of
them) starts a backend of its own (dmt serve) on the same data folder: the same workspaces, the same
config, the same objects. Two of them writing one file at the same moment would lose a change, or leave
the file half of each. So **one window writes at a time**: the one holding the lease of the data folder.

    {data folder}/instance/{id}.json   a backend serving a window: { id, pid, target, name, area, timeStart,
                                       timeBeat }, beaten every BEAT_SECOND by a thread of its own; gone
                                       when it ends (or stale: its process gone, or no beat for STALE_SECOND)
    {data folder}/instance/lease.json        { id, time }: the backend that may write the workspaces of the tools
    {data folder}/instance/lease-input.json  { id, time }: the one that may write the input workspace

**A lease is of an area**: the workspaces of the tools (data) and the workspace of Migration check input
(input, a folder of its own: dmt/check_input/input_home.py) are written apart, never by one api, so a
window of the input tool and a window of the tools work at once (the user, 2026-12-07: the input tool
works independently). The area of a window is that of the workspace it shows (the project of its calls:
area_of_root), said again at every instance/state; a lease held by a window now showing another area is
free to take.

    the first window asking for an area nobody alive holds takes its lease; one asking beside another waits
    the window of a backend without the lease of its area is covered (the renderer asks instance/state); a
    click on the cover takes it (instance/take), and the window that had it is covered in turn
    a write of a frontend object (dmt/schema/frontend_object_write.py) by a backend without the lease of
    the area it writes (WRITE_ROOT: the workspace of the api call) is refused (-3), whatever asked for it:
    the cover is what a person sees, the refusal what keeps the files

A run of an execution is a process of its own started by a window that held the lease, writing its own
run folder and the items of its execution: it is not a window, and is not asked. A backend of the
command line or of stdio is not one either: only dmt serve registers (instance_start).

**A python backend started by the Rust one is one window with it** (doc/dmt_impl_rust.md#passing-on): the
Rust dmt serve passes it the calls it does not answer itself, and both work on the same data folder. It
says so by DMT_INSTANCE_ID (the id it gave) and DMT_INSTANCE_PID (its process): the Rust backend registers
the window and beats it, answers instance/state and instance/take (rust-core/src/app_instance.rs, the same
files), and this one registers nothing: it takes that id, so a write of either asks the one lease, and it
ends when that process is gone (instance_start watches it).
"""
from __future__ import annotations

import contextvars
import json
import os
import threading
import time
from typing import Optional

from dmt.core.error import conflict
from dmt.util.process import pid_alive

BEAT_SECOND = 3
STALE_SECOND = 15
# a backend started by the Rust one (rust-backend dmt serve): the id it gave, its process
ENV_INSTANCE_ID = 'DMT_INSTANCE_ID'
ENV_INSTANCE_PID = 'DMT_INSTANCE_PID'
PARENT_CHECK_SECOND = 2
FOLDER = 'instance'
AREA_DATA = 'data'          # the workspaces of the tools that run something
AREA_INPUT = 'input'        # the workspace of Migration check input
LEASE_FILE_BY_AREA = {AREA_DATA: 'lease.json', AREA_INPUT: 'lease-input.json'}
LEASE_FILE = LEASE_FILE_BY_AREA[AREA_DATA]

# the workspace the api call running now works on (set by dmt/api/registry.py api_call): what a write is
# checked against, the lease of its area
WRITE_ROOT: contextvars.ContextVar = contextvars.ContextVar('dmt_write_root', default='')


def area_of_root(root: Optional[str]) -> str:
    """the area of a workspace: input for the workspace of Migration check input, data for any other"""
    if not root:
        return AREA_DATA
    from dmt.check_input.input_home import input_dir
    same = lambda path: os.path.normcase(os.path.abspath(path)).rstrip('/\\')
    return AREA_INPUT if same(root) == same(input_dir()) else AREA_DATA

_instance: Optional['AppInstance'] = None


def _parent_pid() -> Optional[int]:
    try:
        pid = int(os.environ.get(ENV_INSTANCE_PID) or 0)
    except ValueError:
        return None
    return pid if pid > 0 and pid != os.getpid() else None


def _json_read(path: str) -> Optional[dict]:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _json_write(path: str, data: dict) -> None:
    """written whole or not at all: a reader never meets half of it"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f'{path}.{os.getpid()}.tmp'
    with open(temp, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    os.replace(temp, path)


class AppInstance:
    """the backend of one window, registered in its data folder"""

    def __init__(self, home: str):
        self.dir = os.path.join(home, FOLDER)
        # one window with the Rust backend that started this one: its id, its process (the head of the module);
        # the registration is that backend's
        self.parent_pid = _parent_pid()
        self.is_registered_by_parent = bool(os.environ.get(ENV_INSTANCE_ID))
        self.id = os.environ.get(ENV_INSTANCE_ID) or f'{os.getpid()}-{int(time.time() * 1000) % 100000000}'
        self.pid = self.parent_pid or os.getpid()
        self.target = ''
        self.name = ''
        # the area of the workspace its window shows, said at every instance/state ('' until then: data)
        self.area = ''
        self.time_start = time.time()
        self._stop = threading.Event()

    @property
    def file(self) -> str:
        return os.path.join(self.dir, f'{self.id}.json')

    def lease_file(self, area: str = AREA_DATA) -> str:
        return os.path.join(self.dir, LEASE_FILE_BY_AREA[area])

    def beat(self) -> None:
        if self.is_registered_by_parent:
            return
        _json_write(self.file, {'id': self.id, 'pid': self.pid, 'target': self.target, 'name': self.name, 'area': self.area, 'timeStart': self.time_start, 'timeBeat': time.time()})

    def _beat_loop(self) -> None:
        while not self._stop.wait(BEAT_SECOND):
            try:
                self.beat()
            except OSError:
                pass

    def start(self) -> None:
        # registered; a lease is taken when its window first asks for the area it shows (state): a backend
        # does not know before which workspace its window shows. One started by the Rust backend is
        # registered by it
        if not self.is_registered_by_parent:
            self.beat()
            threading.Thread(target=self._beat_loop, daemon=True).start()
        if self.parent_pid:
            threading.Thread(target=self._parent_watch, daemon=True).start()

    def _parent_watch(self) -> None:
        """started by the Rust backend: it ends when that one is gone, however it went (a window closed, a
        process killed); the registration of that window, turned stale, is removed by whoever finds it"""
        while not self._stop.wait(PARENT_CHECK_SECOND):
            if not pid_alive(self.parent_pid):
                self.stop()
                os._exit(0)

    def stop(self) -> None:
        self._stop.set()
        if self.is_registered_by_parent:
            # the registration and the lease are the Rust backend's: it removes them, or they turn stale
            return
        path_list = [self.file]
        for area in LEASE_FILE_BY_AREA:
            if (_json_read(self.lease_file(area)) or {}).get('id') == self.id:
                path_list.append(self.lease_file(area))
        for path in path_list:
            try:
                os.remove(path)
            except OSError:
                pass

    def live_list(self) -> list:
        """every backend of the data folder still serving a window: its file beaten lately, its process there"""
        out = []
        now = time.time()
        try:
            name_list = os.listdir(self.dir)
        except OSError:
            return out
        for name in name_list:
            if not name.endswith('.json') or name in LEASE_FILE_BY_AREA.values():
                continue
            data = _json_read(os.path.join(self.dir, name))
            if not data or not data.get('id'):
                continue
            if now - float(data.get('timeBeat') or 0) > STALE_SECOND or not pid_alive(data.get('pid')):
                # gone without saying: its file is left over
                try:
                    os.remove(os.path.join(self.dir, name))
                except OSError:
                    pass
                continue
            out.append(data)
        return out

    def lease_holder_alive(self, area: str = AREA_DATA) -> Optional[str]:
        """the window holding the lease of an area: alive and showing that area (one gone, or showing
        another area now, leaves it free)"""
        lease = _json_read(self.lease_file(area)) or {}
        holder = lease.get('id')
        if not holder:
            return None
        if holder == self.id:
            return holder
        if any(one['id'] == holder and (one.get('area') or AREA_DATA) == area for one in self.live_list()):
            return holder
        return None

    def take(self, area: str = AREA_DATA) -> None:
        _json_write(self.lease_file(area), {'id': self.id, 'time': time.time()})

    def area_set(self, area: str) -> None:
        if area != self.area:
            self.area = area
            self.beat()

    def state(self, area: str = AREA_DATA) -> dict:
        """this window in an area: whether it holds its lease, the other windows showing that area"""
        self.area_set(area)
        live = self.live_list()
        holder = self.lease_holder_alive(area)
        if holder is None:
            # nobody alive works there: the one asking takes it at once
            self.take(area)
            holder = self.id
        other_list = [{key: one.get(key) for key in ('id', 'target', 'name', 'timeStart')} for one in live
                      if one['id'] != self.id and (one.get('area') or AREA_DATA) == area]
        return {'id': self.id, 'target': self.target, 'area': area, 'isHolder': holder == self.id, 'holder': holder, 'otherList': other_list}

    def write_check(self, area: Optional[str] = None) -> None:
        """refused when another live window holds the lease of the area written (the workspace of the api
        call running, WRITE_ROOT, when not said)"""
        area = area or area_of_root(WRITE_ROOT.get())
        holder = self.lease_holder_alive(area)
        if holder is not None and holder != self.id:
            raise conflict('another window works on this data folder now: one window changes it at a time. Click this window to work here')


def instance_start(home: str) -> AppInstance:
    """the backend serving a window registers itself, and guards every write of a frontend object"""
    global _instance
    from dmt.schema import frontend_object_write
    _instance = AppInstance(home)
    _instance.start()
    frontend_object_write.WRITE_GUARD = _instance.write_check
    import atexit
    atexit.register(_instance.stop)
    return _instance


def instance_get() -> Optional[AppInstance]:
    return _instance
