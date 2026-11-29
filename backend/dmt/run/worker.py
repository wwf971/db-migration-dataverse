"""Workers (doc/dmt_impl_execution.md#workers): who does the tasks of a run that reach a database.

A worker is one account working for one type of work, one task at a time: in a check execution the
type is a database parameter of the frozen plan, and the workers of it are the connections it is
reached through (a connection, or the members of a pool), each as many times as it is said to work
at once. A task is started only once it has **hired** the workers it needs (Engine admission:
StepHandler.task_acquire), so what runs at once is what the workers can carry, never more.

    WorkerPool       the workers of a run by type: hire, release, their health, the re-check thread
    Worker           one of them: its driver, its health, the task it works on
    WorkerGuard      the driver a task is given: a failure of the database through it asks at once
                     whether the worker still answers; if not, the task gives its work back
                     (TaskRequeue): nothing of it is kept, and another worker does it again

Health: a worker is untested until it is asked (who_am_i), healthy while it answers, unhealthy when
it does not. An unhealthy worker is hired by nobody and asked again later, waiting longer each time
it fails (base CHECK_BASE_SEC, doubled per failure, at most checkMaxSec), until it answers again.

Nothing here knows what a task does or what a check is.
"""
from __future__ import annotations

import datetime
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from dmt.driver.base import DriverError
from dmt.run.engine import TaskRequeue
from dmt.util.ids import time_now

STATE_UNTESTED = 'untested'
STATE_HEALTHY = 'healthy'
STATE_UNHEALTHY = 'unhealthy'

# the first wait before an unhealthy worker is asked again; doubled at each failure, up to the max
CHECK_BASE_SEC = 2.0
CHECK_MAX_SEC_DEFAULT = 120.0
# how often the re-check thread looks for a worker whose time has come
CHECK_POLL_SEC = 0.2


def check_delay(fail_count: int, max_sec: float, base_sec: Optional[float] = None) -> float:
    """how long an unhealthy worker waits before it is asked again, after so many failures in a row"""
    base = CHECK_BASE_SEC if base_sec is None else base_sec
    return min(float(max_sec), base * (2 ** max(0, int(fail_count) - 1)))


def _time_after(sec: float) -> str:
    """a time so many seconds from now, as time_now writes one (its zone with it)"""
    return (datetime.datetime.now().astimezone() + datetime.timedelta(seconds=sec)).isoformat(timespec='milliseconds')


class Worker:
    def __init__(self, worker_id: str, worker_type: str, driver, info: Optional[dict] = None):
        self.id = worker_id
        self.type = worker_type
        self.driver = driver
        self.info = dict(info or {})
        self.state = STATE_UNTESTED
        self.fail_count = 0
        self.last_error: Optional[str] = None
        self.time_checked: Optional[str] = None
        self.time_next_check: Optional[str] = None
        self.next_at = 0.0
        self.holder: Optional[str] = None
        self.is_checking = False

    def describe(self) -> dict:
        return {'id': self.id, 'type': self.type, **self.info}

    def health(self) -> dict:
        return {'workerId': self.id, 'state': self.state, 'failCount': self.fail_count, 'error': self.last_error,
                'timeChecked': self.time_checked, 'timeNextCheck': self.time_next_check}


class WorkerGuard:
    """the driver of a hired worker, as a task is given it: what the driver does, and on a failure of the
    database the question whether the worker still answers. It does not: the worker is unhealthy, and
    the task gives its work back (TaskRequeue). It does: the failure is the task's own, raised as it was"""

    def __init__(self, pool: 'WorkerPool', worker: Worker):
        self._pool = pool
        self._worker = worker

    def __getattr__(self, name: str) -> Any:
        found = getattr(self._worker.driver, name)
        if not callable(found):
            return found

        def call(*arg, **kw):
            try:
                return found(*arg, **kw)
            except DriverError as error:
                if self._pool.probe(self._worker, cause=error):
                    raise
                raise TaskRequeue(f'the worker {self._worker.info.get("label") or self._worker.id} stopped answering: {error.message}', worker=self._worker.id)
        return call


class WorkerPool:
    def __init__(self, worker_list: List[Worker], check_max_sec: float = CHECK_MAX_SEC_DEFAULT,
                 on_event: Optional[Callable[..., None]] = None):
        self.worker_list = list(worker_list)
        self.worker_by_id = {one.id: one for one in self.worker_list}
        self.check_max_sec = max(0.1, float(check_max_sec or CHECK_MAX_SEC_DEFAULT))
        self.on_event = on_event
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # ----- what there is
    def type_list(self) -> List[str]:
        return list(dict.fromkeys(one.type for one in self.worker_list))

    def of_type(self, worker_type: str) -> List[Worker]:
        return [one for one in self.worker_list if one.type == worker_type]

    def describe(self) -> List[dict]:
        return [one.describe() for one in self.worker_list]

    def _event(self, kind: str, **data) -> None:
        if self.on_event:
            try:
                self.on_event(kind, **data)
            except Exception:
                pass

    # ----- hiring
    def hire(self, need: List[str], holder: str) -> Optional[List[Worker]]:
        """the workers of a task, one for each type it names, in that order; None: not now (none of a
        type is healthy, or those that are work on something else). A type named twice (the two sides
        of a check on one database) is two workers when two of the type are healthy, else the one
        serves both"""
        with self._lock:
            count_by: Dict[str, int] = {}
            for one in need:
                count_by[one] = count_by.get(one, 0) + 1
            taken_by: Dict[str, List[Worker]] = {}
            for worker_type, count in count_by.items():
                healthy = [one for one in self.worker_list if one.type == worker_type and one.state == STATE_HEALTHY and not one.is_checking]
                want = min(count, len(healthy))
                idle = [one for one in healthy if one.holder is None]
                if want == 0 or len(idle) < want:
                    return None
                taken_by[worker_type] = idle[:want]
            for taken in taken_by.values():
                for one in taken:
                    one.holder = holder
            seen: Dict[str, int] = {}
            out = []
            for one in need:
                index = seen.get(one, 0)
                seen[one] = index + 1
                taken = taken_by[one]
                out.append(taken[index % len(taken)])
            return out

    def release(self, worker_list: List[Worker]) -> None:
        with self._lock:
            for one in worker_list:
                one.holder = None

    def guard(self, worker: Worker) -> WorkerGuard:
        return WorkerGuard(self, worker)

    def is_any_healthy(self, worker_type: str) -> bool:
        return any(one.state == STATE_HEALTHY for one in self.of_type(worker_type))

    # ----- health
    def probe(self, worker: Worker, cause: Optional[Exception] = None) -> bool:
        """asks the worker whether it answers (who_am_i), now: its health set by what it says"""
        with self._lock:
            worker.is_checking = True
        try:
            worker.driver.who_am_i()
            ok, error = True, None
        except Exception as caught:  # whatever stops it from answering
            ok, error = False, f'{getattr(caught, "message", None) or caught}'
        finally:
            with self._lock:
                worker.is_checking = False
        self._health_set(worker, ok, error if not ok else None, cause)
        return ok

    def probe_type(self, worker_type: str) -> List[Worker]:
        """every worker of a type asked; answers those that answer"""
        return [one for one in self.of_type(worker_type) if self.probe(one)]

    def _health_set(self, worker: Worker, ok: bool, error: Optional[str], cause: Optional[Exception] = None) -> None:
        with self._lock:
            before = (worker.state, worker.fail_count)
            worker.time_checked = time_now()
            if ok:
                worker.state, worker.fail_count, worker.last_error = STATE_HEALTHY, 0, None
                worker.time_next_check, worker.next_at = None, 0.0
            else:
                worker.state = STATE_UNHEALTHY
                worker.fail_count += 1
                worker.last_error = error if cause is None else f'{getattr(cause, "message", None) or cause}; asked again: {error}'
                delay = check_delay(worker.fail_count, self.check_max_sec)
                worker.next_at = time.monotonic() + delay
                worker.time_next_check = _time_after(delay)
            changed = before != (worker.state, worker.fail_count)
            health = worker.health()
        if changed:
            self._event('worker-health', **health)

    def _check_due(self) -> None:
        now = time.monotonic()
        due = [one for one in self.worker_list if one.state == STATE_UNHEALTHY and one.holder is None and not one.is_checking and one.next_at <= now]
        for one in due:
            if self._stop.is_set():
                return
            self.probe(one)

    def _loop(self) -> None:
        while not self._stop.wait(CHECK_POLL_SEC):
            try:
                self._check_due()
            except Exception:
                pass

    def start(self) -> None:
        """the workers said, and the thread asking the unhealthy ones again"""
        self._event('worker-list', workerList=self.describe())
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name='worker-check')
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
