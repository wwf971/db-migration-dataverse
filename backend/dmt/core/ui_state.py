"""The shape the app was left in (doc/dmt_impl_config.md#remembered-state): the size of its window,
of its panes, what is folded, the widths of the columns of its tables, per build target.

    {data}/ui-state.json    { format, targetById: { {target id}: { {entry key}: value } } }

What it may hold is declared once, in ui_state_entry.yaml beside this module: the list of valid
entries. Unlike the settings of config.yaml, which a person chooses and a wrong one of which is an
error, this is written by the app as it is used, and the app is redesigned: an entry the list no longer
has, or whose value is no longer of its type, is **stale**. Stale entries are never served, said by
ui_state_get, and removed on purpose (ui_state_prune), never silently: a write leaves what it does not
know as it is, since another build of the app sharing the data folder may know it.

Start reading at ui_state_get.
"""
from __future__ import annotations

import copy
import os
import re
import threading
from typing import Any, Dict, List, Optional

import yaml

from dmt.core.error import invalid
from dmt.core.home import home_dir
from dmt.util.fileio import json_read, json_write_atomic

ENTRY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ui_state_entry.yaml')
STATE_FORMAT = 'dmt.ui-state/1'
TARGET_REGEX = re.compile(r'^[a-z0-9][a-z0-9-]*$')

_lock = threading.RLock()


# ---------- the state: the part to read first

def ui_state_get(target: str, target_id_list: Optional[List[str]] = None) -> dict:
    """the valid entries of a target, and every stale entry of the file (of any target): an entry not
    declared, a value not of its type, and with target_id_list the entries of a target not in it"""
    _target_check(target)
    with _lock:
        data = _read()
    state = {key: value for key, value in (data['targetById'].get(target) or {}).items() if _problem_of(key, value) is None}
    return {'target': target, 'state': state, 'staleList': _stale_list(data, target_id_list), 'file': state_file()}


def ui_state_update(target: str, patch: dict) -> dict:
    """the entries of patch written for a target (a value None removes its entry); each must be
    declared and of its type, else nothing is written. The other entries stay as they are, stale ones too"""
    _target_check(target)
    if not isinstance(patch, dict):
        raise invalid('patch is a mapping of entries to values')
    for key, value in patch.items():
        problem = None if value is None and _entry_of(key) else _problem_of(key, value)
        if problem:
            raise invalid(f'ui state {key}: {problem}')
    with _lock:
        data = _read()
        part = dict(data['targetById'].get(target) or {})
        for key, value in patch.items():
            if value is None:
                part.pop(key, None)
            else:
                part[key] = copy.deepcopy(value)
        data['targetById'][target] = part
        _write(data)
    return ui_state_get(target)


def ui_state_prune(target_id_list: Optional[List[str]] = None) -> dict:
    """every stale entry removed (with target_id_list, the entries of a target not in it too); answers what was removed"""
    with _lock:
        data = _read()
        removed = _stale_list(data, target_id_list)
        for one in removed:
            part = data['targetById'].get(one['target'])
            if part is None:
                continue
            if one['key'] is None:
                data['targetById'].pop(one['target'], None)
            else:
                part.pop(one['key'], None)
        if removed:
            _write(data)
    return {'removedList': removed}


def ui_state_reset(target: str) -> dict:
    """everything remembered of a target forgotten: it starts as its defaults say"""
    _target_check(target)
    with _lock:
        data = _read()
        removed = data['targetById'].pop(target, None)
        if removed is not None:
            _write(data)
    return {'removedCount': len(removed or {})}


# ---------- the declaration

def _entry_load() -> List[dict]:
    with open(ENTRY_FILE, 'r', encoding='utf-8') as stream:
        entry_list = (yaml.safe_load(stream) or {}).get('entryList') or []
    for entry in entry_list:
        if entry.get('type') not in TYPE_CHECK:
            raise ValueError(f'{ENTRY_FILE}: {entry.get("key")} has no known type ({", ".join(TYPE_CHECK)})')
        if '{id}' in entry['key'] and not entry.get('idList'):
            raise ValueError(f'{ENTRY_FILE}: {entry["key"]} stands for several entries: it needs an idList')
        if entry.get('default') is not None and TYPE_CHECK[entry['type']](entry['default'], entry):
            raise ValueError(f'{ENTRY_FILE}: the default of {entry["key"]} is not a {entry["type"]}')
    return entry_list


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def _number_check(value: Any, entry: dict) -> Optional[str]:
    if not _number(value):
        return 'not a number'
    if 'min' in entry and value < entry['min'] or 'max' in entry and value > entry['max']:
        return f'not between {entry.get("min", "-")} and {entry.get("max", "-")}'
    return None


def _window_check(value: Any, entry: dict) -> Optional[str]:
    if not isinstance(value, dict) or set(value) - {'x', 'y', 'width', 'height', 'isMaximized'}:
        return 'not a window: { x, y, width, height, isMaximized }'
    if not all(_number(value.get(key)) for key in ('x', 'y', 'width', 'height')) or value['width'] < 200 or value['height'] < 150:
        return 'not a window: x, y, width and height are numbers, the size at least 200 x 150'
    if not isinstance(value.get('isMaximized', False), bool):
        return 'not a window: isMaximized is a boolean'
    return None


# a type of entry: what is wrong with a value of it, or None
TYPE_CHECK = {
    'boolean': lambda value, entry: None if isinstance(value, bool) else 'not a boolean',
    'number': _number_check,
    'ratio': lambda value, entry: None if _number(value) and 0 < value < 1 else 'not a part of the whole (between 0 and 1)',
    'enum': lambda value, entry: None if value in entry.get('valueList', []) else f'not one of {", ".join(map(str, entry.get("valueList", [])))}',
    'string-list': lambda value, entry: None if isinstance(value, list) and all(isinstance(one, str) for one in value) else 'not a list of texts',
    'number-map': lambda value, entry: None if isinstance(value, dict) and all(isinstance(key, str) and _number(one) and one >= 0 for key, one in value.items()) else 'not a mapping of names to numbers',
    'string-map': lambda value, entry: None if isinstance(value, dict) and all(isinstance(key, str) and isinstance(one, str) for key, one in value.items()) else 'not a mapping of names to texts',
    'string-list-map': lambda value, entry: None if isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(one, list) and all(isinstance(text, str) for text in one) for key, one in value.items()) else 'not a mapping of names to lists of texts',
    'window': _window_check,
}

# the list of valid entries
ENTRY_LIST = _entry_load()


def _entry_of(key: str) -> Optional[dict]:
    """the declared entry a key is, or None: a key with {id} is one of its listed ids"""
    for entry in ENTRY_LIST:
        if '{id}' not in entry['key']:
            if entry['key'] == key:
                return entry
            continue
        head, tail = entry['key'].split('{id}', 1)
        if key.startswith(head) and key.endswith(tail) and len(key) > len(head) + len(tail):
            return entry if key[len(head):len(key) - len(tail)] in entry['idList'] else None
    return None


def _problem_of(key: str, value: Any) -> Optional[str]:
    entry = _entry_of(key)
    if entry is None:
        return 'not a valid entry: the app no longer remembers it'
    return TYPE_CHECK[entry['type']](value, entry)


def _stale_list(data: dict, target_id_list: Optional[List[str]]) -> List[dict]:
    out = []
    for target, part in data['targetById'].items():
        if target_id_list is not None and target not in target_id_list:
            out.append({'target': target, 'key': None, 'value': None, 'reason': 'not a build target of this app'})
            continue
        for key, value in (part or {}).items():
            problem = _problem_of(key, value)
            if problem:
                out.append({'target': target, 'key': key, 'value': value, 'reason': problem})
    return out


# ---------- the file

def state_file() -> str:
    return os.path.join(home_dir(), 'ui-state.json')


def _target_check(target: str) -> None:
    if not isinstance(target, str) or not TARGET_REGEX.match(target):
        raise invalid('target is the id of a build target (app/app-target.yaml)')


def _read() -> dict:
    """the file as it is; a file that is not one of ours reads as empty (it is replaced at the next
    write): what it remembered is a convenience, never worth refusing to start for"""
    try:
        data = json_read(state_file(), None)
    except (ValueError, OSError):
        data = None
    if not isinstance(data, dict) or not isinstance(data.get('targetById'), dict):
        return {'format': STATE_FORMAT, 'targetById': {}}
    data['targetById'] = {target: part for target, part in data['targetById'].items() if isinstance(part, dict)}
    return data


def _write(data: dict) -> None:
    json_write_atomic(state_file(), {'format': STATE_FORMAT, 'targetById': data['targetById']})


def entry_list_describe() -> List[dict]:
    return copy.deepcopy(ENTRY_LIST)
