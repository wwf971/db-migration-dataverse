"""Files that survive a process killed at any instant (doc/dmt_impl_execution.md#surviving-an-abrupt-end).

- a whole file is written to a temporary file beside it, flushed, fsynced, then renamed over the
  old one: a reader sees the old file or the new one, never half of one;
- a journal is a file of JSON lines, only ever appended; a line is written whole with its newline
  and fsynced; a reader skips a last line without its newline (the process died while writing it),
  and the next writer cuts it off before appending.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from typing import Any, Iterator, List, Optional, Tuple

import yaml


def dir_make(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def text_write_atomic(path: str, text: str, mode: Optional[int] = None) -> None:
    dir_make(os.path.dirname(os.path.abspath(path)))
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    if mode is not None:
        os.chmod(tmp, mode)
    os.replace(tmp, path)


def text_read(path: str) -> str:
    with open(path, 'r', encoding='utf-8') as f:
        return f.read()


def json_write_atomic(path: str, data: Any) -> None:
    text_write_atomic(path, json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + '\n')


def json_read(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def yaml_dump(data: Any) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000)


def yaml_write_atomic(path: str, data: Any, header: str = '', mode: Optional[int] = None) -> None:
    head = ''.join(f'# {line}\n' if line else '#\n' for line in header.splitlines()) if header else ''
    text_write_atomic(path, head + yaml_dump(data), mode=mode)


def yaml_read(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    with open(path, 'r', encoding='utf-8') as f:
        data = yaml.safe_load(f)
    return default if data is None else data


def hash_text(text: str) -> str:
    return hashlib.sha1(text.encode('utf-8')).hexdigest()


def hash_data(data: Any) -> str:
    """the hash of a value as canonical JSON: the same data, the same hash, whatever its key order"""
    return hash_text(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


class Journal:
    """An append-only file of JSON lines. Thread-safe within one process; one process writes a
    journal at a time (the lock of the instance says which)."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._file = None

    def open_for_append(self) -> None:
        with self._lock:
            if self._file:
                return
            dir_make(os.path.dirname(os.path.abspath(self.path)))
            if os.path.exists(self.path):
                tail_cut(self.path)
            self._file = open(self.path, 'a', encoding='utf-8', newline='\n')

    def append(self, event: dict, is_synced: bool = True) -> None:
        line = json.dumps(event, ensure_ascii=False, separators=(',', ':')) + '\n'
        with self._lock:
            if not self._file:
                raise RuntimeError(f'journal {self.path} is not open for append')
            self._file.write(line)
            self._file.flush()
            if is_synced:
                os.fsync(self._file.fileno())

    def close(self) -> None:
        with self._lock:
            if self._file:
                self._file.flush()
                os.fsync(self._file.fileno())
                self._file.close()
                self._file = None


def tail_cut(path: str) -> int:
    """cuts a last line that has no newline (a write the process did not finish); answers the bytes cut"""
    size = os.path.getsize(path)
    if size == 0:
        return 0
    with open(path, 'rb+') as f:
        f.seek(-1, os.SEEK_END)
        if f.read(1) == b'\n':
            return 0
        # walk back to the last newline
        pos = size - 1
        chunk = 4096
        while pos > 0:
            start = max(0, pos - chunk)
            f.seek(start)
            data = f.read(pos - start)
            index = data.rfind(b'\n')
            if index >= 0:
                cut_at = start + index + 1
                f.truncate(cut_at)
                return size - cut_at
            pos = start
        f.truncate(0)
        return size


def jsonl_read(path: str) -> Tuple[List[dict], int]:
    """the events of a journal, and how many lines could not be read (a torn last line counts)"""
    event_list: List[dict] = []
    bad = 0
    if not os.path.exists(path):
        return event_list, 0
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            if not line.endswith('\n'):
                bad += 1
                break
            line = line.strip()
            if not line:
                continue
            try:
                event_list.append(json.loads(line))
            except ValueError:
                bad += 1
    return event_list, bad


def jsonl_iter(path: str) -> Iterator[dict]:
    if not os.path.exists(path):
        return
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            if not line.endswith('\n'):
                return
            line = line.strip()
            if line:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue


def jsonl_write_atomic(path: str, row_list: List[dict]) -> None:
    text_write_atomic(path, ''.join(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n' for row in row_list))
