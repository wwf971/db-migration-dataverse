"""Processes, the same on macOS, Linux and Windows (doc/dmt_impl_execution.md#the-engine).

On Windows os.kill(pid, 0) is no probe: signal 0 is CTRL_C_EVENT, sent to the process; and there are
no process groups to kill. So whether a process lives, starting one that outlives its parent, and
ending one with what it started, each have their own form there.
"""
from __future__ import annotations

import os
import subprocess
import sys

IS_WINDOWS = sys.platform == 'win32'

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_NO_WINDOW = 0x08000000


def pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if IS_WINDOWS:
        import ctypes
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            # access denied (5) means it exists (another user's); anything else, gone
            return ctypes.get_last_error() == 5
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == _STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def detached_kwargs() -> dict:
    """the arguments of Popen for a process that outlives the one starting it, with no window of its own"""
    if IS_WINDOWS:
        return {'creationflags': _CREATE_NEW_PROCESS_GROUP | _CREATE_NO_WINDOW}
    return {'start_new_session': True}


def windowless_kwargs() -> dict:
    """the arguments of subprocess.run or Popen for a process the caller waits for, with no window of its
    own (Windows opens a console for a console program started from a program without one)"""
    if IS_WINDOWS:
        return {'creationflags': _CREATE_NO_WINDOW}
    return {}


def process_tree_end(pid) -> None:
    """ends a process and what it started (its group, started with detached_kwargs)"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return
    if IS_WINDOWS:
        subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, creationflags=_CREATE_NO_WINDOW)
        return
    try:
        os.killpg(os.getpgid(pid), 15)
    except (OSError, ProcessLookupError):
        try:
            os.kill(pid, 15)
        except (OSError, ProcessLookupError):
            pass
