"""What a plugin did, kept (doc/dmt_core_plugin.md#a-result): **a result is a folder of its instance
holding what was run, frozen, and the rows it answered.** A query and its rows, a comparison and what
became of every row: each plugin says what its results hold, this module keeps them.

    {instance}/result/{id}/
      result.yaml             what it is: { format, id, name, isKept, state, timeStart, timeEnd, error?,
                              progress?, …what the plugin froze and counted }
      {set}/{n:06}.jsonl      its rows, a set a kind of row (row, same, different, …), CHUNK rows a file,
                              so a page is read without reading what comes before it

    state   running | done | failed | cancelled        as written; read while nothing of this process
            interrupted                                 runs it, a result still `running` is said interrupted

**Every run leaves a result; a person keeps the ones worth keeping** (isKept, with a name). The others
are working copies: the latest of each owner (the query, the comparison it was run of) stays until the
next run of that owner replaces it (prune).

A run is work done beside the call that asked for it (job_start: a thread of this process), so a long
read never holds a request open; the app asks for the result until its state is no longer `running`.
With is_wait the call waits for it (the command line, the tests). What a result froze follows nothing:
the query or the comparison changed or removed afterwards changes nothing of it.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from typing import Callable, Dict, List, Optional

from dmt.core.error import conflict, invalid, not_found
from dmt.plugins.plugin_instance import PluginInstance
from dmt.util.fileio import dir_make, text_write_atomic, yaml_dump, yaml_read
from dmt.util.ids import id_new, slug_check, time_now

FOLDER = 'result'
RESULT_FILE = 'result.yaml'
CHUNK = 200
STATE_RUNNING, STATE_DONE, STATE_FAILED, STATE_CANCELLED, STATE_INTERRUPTED = 'running', 'done', 'failed', 'cancelled', 'interrupted'
# how often a running result writes how far it is
PROGRESS_SEC = 0.4


class JobCancelled(Exception):
    """raised inside a run when a person stopped it"""


class RowSet:
    """Rows of one kind of a result, appended while it runs and read by page afterwards."""

    def __init__(self, folder: str):
        self.dir = folder
        self.count = 0
        self._buffer: List[str] = []

    # ---------- written
    def append(self, row: dict) -> None:
        self._buffer.append(json.dumps(row, ensure_ascii=False, separators=(',', ':'), default=str))
        self.count += 1
        if len(self._buffer) >= CHUNK:
            self.flush()

    def flush(self) -> None:
        if not self._buffer:
            return
        dir_make(self.dir)
        first = self.count - len(self._buffer)
        index, at = divmod(first, CHUNK)
        # a chunk is appended to until it is full: a flush before that (the end of the run) leaves a short last one
        while self._buffer:
            room = CHUNK - at
            part, self._buffer = self._buffer[:room], self._buffer[room:]
            with open(os.path.join(self.dir, f'{index:06}.jsonl'), 'a', encoding='utf-8') as stream:
                stream.write('\n'.join(part) + '\n')
            index, at = index + 1, 0

    # ---------- read
    def count_read(self) -> int:
        if not os.path.isdir(self.dir):
            return 0
        name_list = sorted(name for name in os.listdir(self.dir) if name.endswith('.jsonl'))
        if not name_list:
            return 0
        with open(os.path.join(self.dir, name_list[-1]), 'r', encoding='utf-8') as stream:
            last = sum(1 for line in stream if line.strip())
        return (len(name_list) - 1) * CHUNK + last

    def page(self, offset: int = 0, limit: int = 100) -> List[dict]:
        offset, limit = max(0, int(offset)), max(1, min(5000, int(limit)))
        out: List[dict] = []
        index, at = divmod(offset, CHUNK)
        while len(out) < limit:
            path = os.path.join(self.dir, f'{index:06}.jsonl')
            if not os.path.isfile(path):
                break
            with open(path, 'r', encoding='utf-8') as stream:
                line_list = [line for line in stream if line.strip()]
            for line in line_list[at:at + limit - len(out)]:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
            if len(line_list) < CHUNK:
                break
            index, at = index + 1, 0
        return out

    def iterate(self):
        offset = 0
        while True:
            page = self.page(offset, 1000)
            if not page:
                return
            for row in page:
                yield row
            offset += len(page)


# the runs of this process: { folder of the result: { cancel, thread } }
_JOB_BY_DIR: Dict[str, dict] = {}
_JOB_LOCK = threading.Lock()


class Job:
    """what a run is given: where its rows go, how it says how far it is, whether it was stopped"""

    def __init__(self, store: 'ResultStore', result_id: str):
        self.store = store
        self.id = result_id
        self.cancel = threading.Event()
        self._row_set: Dict[str, RowSet] = {}
        self._said_at = 0.0

    def row_set(self, name: str) -> RowSet:
        if name not in self._row_set:
            self._row_set[name] = RowSet(self.store.row_dir(self.id, name))
        return self._row_set[name]

    def cancel_check(self) -> None:
        if self.cancel.is_set():
            raise JobCancelled()

    def progress(self, said: dict, is_forced: bool = False) -> None:
        """how far the run is, written into its result now and then: { text, done?, total?, …counts }"""
        now = time.monotonic()
        if not is_forced and now - self._said_at < PROGRESS_SEC:
            return
        self._said_at = now
        self.store._patch(self.id, {'progress': said})

    def flush(self) -> None:
        for one in self._row_set.values():
            one.flush()


class ResultStore:
    """the results of an instance: {instance}/result/{id}/"""

    def __init__(self, instance: PluginInstance, file_format: str, word: str = 'Result'):
        self.instance = instance
        self.format = file_format
        self.word = word
        self.dir = instance.path(FOLDER)

    def result_dir(self, rid: str) -> str:
        return os.path.join(self.dir, slug_check(rid, 'an id'))

    def row_dir(self, rid: str, name: str) -> str:
        return os.path.join(self.result_dir(rid), slug_check(name, 'a set of rows'))

    def row_set(self, rid: str, name: str) -> RowSet:
        return RowSet(self.row_dir(rid, name))

    # ---------- read
    def find(self, rid: str) -> Optional[dict]:
        try:
            path = os.path.join(self.result_dir(rid), RESULT_FILE)
        except ValueError:
            return None
        if not os.path.isfile(path):
            return None
        try:
            data = yaml_read(path, {}) or {}
        except Exception as error:
            return {'format': self.format, 'id': rid, 'name': rid, 'state': STATE_FAILED, 'error': f'its file is not read: {error}'}
        data['id'] = rid
        # nothing of this process runs it any more: it was cut short (the app closed, the process ended)
        if data.get('state') == STATE_RUNNING and self.result_dir(rid) not in _JOB_BY_DIR:
            data['state'] = STATE_INTERRUPTED
        return data

    def get(self, rid: str) -> dict:
        found = self.find(rid)
        if not found:
            raise not_found(f'no {self.word.lower()} {rid}')
        return found

    def all(self) -> List[dict]:
        if not os.path.isdir(self.dir):
            return []
        found = [self.find(name) for name in sorted(os.listdir(self.dir)) if os.path.isdir(os.path.join(self.dir, name))]
        return sorted((one for one in found if one), key=lambda one: (str(one.get('timeStart') or ''), one['id']), reverse=True)

    # ---------- write
    def _write(self, data: dict) -> dict:
        dir_make(self.result_dir(data['id']))
        text_write_atomic(os.path.join(self.result_dir(data['id']), RESULT_FILE), yaml_dump(data))
        return data

    def _patch(self, rid: str, patch: dict) -> dict:
        path = os.path.join(self.result_dir(rid), RESULT_FILE)
        data = yaml_read(path, {}) or {}
        for key, value in patch.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        data['id'] = rid
        return self._write(data)

    def create(self, body: dict) -> dict:
        """a result begun: running, not kept, holding what the plugin froze of what is run"""
        from dmt.schema.frontend_object_write import write_guard
        self.instance.ensure()
        write_guard()
        return self._write({**body, 'format': self.format, 'id': id_new(), 'isKept': False, 'state': STATE_RUNNING, 'timeStart': time_now()})

    def update(self, rid: str, patch: dict) -> dict:
        from dmt.schema.frontend_object_write import write_guard
        self.get(rid)
        write_guard()
        return self._patch(rid, patch)

    def keep(self, rid: str, name: str = '') -> dict:
        """a result kept under a name: it stays until a person removes it"""
        found = self.get(rid)
        if found.get('state') == STATE_RUNNING:
            raise conflict('it is still running: keep it when it is done')
        said = str(name or '').strip() or found.get('name') or self.word
        return self.update(rid, {'isKept': True, 'name': said, 'timeKept': time_now()})

    def remove(self, rid: str) -> dict:
        from dmt.schema.frontend_object_write import write_guard
        found = self.get(rid)
        if self.result_dir(rid) in _JOB_BY_DIR:
            raise conflict('it is still running: stop it first')
        write_guard()
        shutil.rmtree(self.result_dir(rid), ignore_errors=True)
        return {'id': rid, 'name': found.get('name') or ''}

    def prune(self, owner: str, keep_id: str = '') -> int:
        """the results of an owner that nobody kept, gone, but the one named (the run beginning)"""
        count = 0
        for one in self.all():
            if one.get('isKept') or one['id'] == keep_id or str(one.get('owner') or '') != owner or self.result_dir(one['id']) in _JOB_BY_DIR:
                continue
            shutil.rmtree(self.result_dir(one['id']), ignore_errors=True)
            count += 1
        return count

    # ---------- a run
    def job_start(self, rid: str, work: Callable[[Job], Optional[dict]], is_wait: bool = False) -> dict:
        """work(job) run beside the call: what it answers is written into the result with its end. A
        failure is the state of the result (failed, with why), never an exception of the caller"""
        folder = self.result_dir(rid)
        job = Job(self, rid)

        def run() -> None:
            patch: dict = {}
            try:
                patch = dict(work(job) or {})
                job.flush()
                patch['state'] = STATE_DONE
            except JobCancelled:
                job.flush()
                patch = {'state': STATE_CANCELLED}
            except Exception as error:  # what a run met is what its result says
                job.flush()
                patch = {'state': STATE_FAILED, 'error': str(getattr(error, 'message', None) or error) or type(error).__name__}
            finally:
                with _JOB_LOCK:
                    _JOB_BY_DIR.pop(folder, None)
                try:
                    self._patch(rid, {**patch, 'timeEnd': time_now(), 'progress': None})
                except Exception:
                    pass

        thread = threading.Thread(target=run, name=f'plugin-result-{rid}', daemon=True)
        with _JOB_LOCK:
            _JOB_BY_DIR[folder] = {'job': job, 'thread': thread}
        thread.start()
        if is_wait:
            thread.join()
        return self.get(rid)

    def job_cancel(self, rid: str) -> dict:
        found = _JOB_BY_DIR.get(self.result_dir(rid))
        if not found:
            raise invalid('it is not running')
        found['job'].cancel.set()
        return self.get(rid)

    def job_wait(self, rid: str, timeout: Optional[float] = None) -> dict:
        found = _JOB_BY_DIR.get(self.result_dir(rid))
        if found:
            found['thread'].join(timeout)
        return self.get(rid)
