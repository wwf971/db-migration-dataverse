"""The windows working on one data folder at once (doc/dmt_impl_config.md#several-windows-on-one-data-folder).

Every executable of the app (DbMigrationTool, MigrationCheck, Sql2FetchXml, and a second window of any of
them) starts a backend of its own (dmt serve) on the same data folder: the same workspaces, the same
config, the same objects. Two of them writing one file at the same moment would lose a change, or leave
the file half of each. So **one window writes at a time**: the one holding the lease of the data folder.

    {data folder}/instance/{id}.json   a backend serving a window: { id, pid, target, name, timeStart,
                                       timeBeat }, beaten every BEAT_SECOND by a thread of its own; gone
                                       when it ends (or stale: its process gone, or no beat for STALE_SECOND)
    {data folder}/instance/lease.json  { id, time }: the backend that may write

    a backend starting while no other lives takes the lease; one starting beside another waits
    the window of a backend without the lease is covered (the renderer asks instance/state); a click on
    the cover takes the lease (instance/take), and the window that had it is covered in turn
    a write of a frontend object (dmt/schema/frontend_object_write.py) by a backend without the lease is
    refused (-3), whatever asked for it: the cover is what a person sees, the refusal what keeps the files

A run of an execution is a process of its own started by a window that held the lease, writing its own
run folder and the items of its execution: it is not a window, and is not asked. A backend of the
command line or of stdio is not one either: only dmt serve registers (instance_start).
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Optional

from dmt.core.error import conflict
from dmt.util.process import pid_alive

BEAT_SECOND = 3
STALE_SECOND = 15
FOLDER = 'instance'
LEASE_FILE = 'lease.json'

_instance: Optional['AppInstance'] = None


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
        self.id = f'{os.getpid()}-{int(time.time() * 1000) % 100000000}'
        self.target = ''
        self.name = ''
        self.time_start = time.time()
        self._stop = threading.Event()

    @property
    def file(self) -> str:
        return os.path.join(self.dir, f'{self.id}.json')

    @property
    def lease_file(self) -> str:
        return os.path.join(self.dir, LEASE_FILE)

    def beat(self) -> None:
        _json_write(self.file, {'id': self.id, 'pid': os.getpid(), 'target': self.target, 'name': self.name, 'timeStart': self.time_start, 'timeBeat': time.time()})

    def _beat_loop(self) -> None:
        while not self._stop.wait(BEAT_SECOND):
            try:
                self.beat()
            except OSError:
                pass

    def start(self) -> None:
        self.beat()
        # nobody else alive holds it: this one does
        if not self.lease_holder_alive():
            self.take()
        threading.Thread(target=self._beat_loop, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        lease = _json_read(self.lease_file) or {}
        for path in ([self.file] + ([self.lease_file] if lease.get('id') == self.id else [])):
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
            if not name.endswith('.json') or name == LEASE_FILE:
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

    def lease_holder_alive(self) -> Optional[str]:
        lease = _json_read(self.lease_file) or {}
        holder = lease.get('id')
        if holder and any(one['id'] == holder for one in self.live_list()):
            return holder
        return None

    def take(self) -> None:
        _json_write(self.lease_file, {'id': self.id, 'time': time.time()})

    def state(self) -> dict:
        live = self.live_list()
        holder = self.lease_holder_alive()
        if holder is None:
            # the one that had it is gone: a backend alone takes it at once
            self.take()
            holder = self.id
        other_list = [{key: one.get(key) for key in ('id', 'target', 'name', 'timeStart')} for one in live if one['id'] != self.id]
        return {'id': self.id, 'target': self.target, 'isHolder': holder == self.id, 'holder': holder, 'otherList': other_list}

    def write_check(self) -> None:
        """refused when another live window holds the lease"""
        holder = self.lease_holder_alive()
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
