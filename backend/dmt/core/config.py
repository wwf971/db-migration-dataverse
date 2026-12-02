"""Application-wide configuration (doc/dmt_impl_config.md).

What config.yaml of the data folder may hold is declared once, in config_setting.yaml beside this
module: sections, their settings, the type and default of each. This module checks the file against
that declaration and answers it with the defaults filled in; the build of the app reads the same
declaration (app/script-build/app-config.js). A new setting is a line there, not code here.
"""
from __future__ import annotations

import copy
import os
import threading
from typing import Any, Dict

import yaml

from dmt.core.error import invalid
from dmt.core.home import home_dir
from dmt.util.fileio import yaml_read, yaml_write_atomic

SETTING_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config_setting.yaml')

_lock = threading.RLock()


def _is_path_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(one, str) and one.strip() for one in value)


# a type of setting: whether a value is one, and what a wrong one is told
TYPE_CHECK = {
    'boolean': (lambda value: isinstance(value, bool), 'must be a boolean (true or false)'),
    'text': (lambda value: isinstance(value, str), 'must be a text'),
    'path-list': (_is_path_list, 'must be a list of folder paths'),
    # places tried in order: each a url (http, https) or a path of a folder or a file
    'source-list': (_is_path_list, 'must be a list of places: urls, folder or file paths'),
}


def _setting_load() -> Dict[str, Dict[str, dict]]:
    with open(SETTING_FILE, 'r', encoding='utf-8') as stream:
        out = yaml.safe_load(stream)
    for section, setting_by_key in out.items():
        for key, setting in setting_by_key.items():
            if setting.get('type') not in TYPE_CHECK:
                raise ValueError(f'{SETTING_FILE}: {section}.{key} has no known type ({", ".join(TYPE_CHECK)})')
            is_ok, _ = TYPE_CHECK[setting['type']]
            if not is_ok(setting.get('default')):
                raise ValueError(f'{SETTING_FILE}: the default of {section}.{key} is not a {setting["type"]}')
    return out


# { section: { key: { type, default, description } } }
SETTING_BY_SECTION = _setting_load()


def config_file() -> str:
    return os.path.join(home_dir(), 'config.yaml')


def _validate(data: dict) -> None:
    if not isinstance(data, dict):
        raise invalid('config must be a mapping')
    for section, part in data.items():
        if section not in SETTING_BY_SECTION:
            raise invalid(f'unknown config key: {section}')
        if not isinstance(part, dict):
            raise invalid(f'config.{section} must be a mapping')
        for key, value in part.items():
            setting = SETTING_BY_SECTION[section].get(key)
            if setting is None:
                raise invalid(f'unknown config key: {section}.{key}')
            is_ok, problem = TYPE_CHECK[setting['type']]
            if not is_ok(value):
                raise invalid(f'config.{section}.{key} {problem}')


def _read() -> dict:
    path = config_file()
    try:
        data = yaml_read(path, {})
    except yaml.YAMLError as error:
        raise invalid(f'{path}: invalid YAML: {error}') from error
    _validate(data)
    return data


def config_get() -> dict:
    """every setting: what the file says, else its default"""
    with _lock:
        data = _read()
        return {section: {key: copy.deepcopy(data.get(section, {}).get(key, setting['default'])) for key, setting in setting_by_key.items()}
                for section, setting_by_key in SETTING_BY_SECTION.items()}


def config_update(patch: dict) -> dict:
    """the settings named in patch ({ section: { key: value } }) written, the others kept"""
    _validate(patch)
    with _lock:
        data = _read()
        for section, part in patch.items():
            data[section] = {**data.get(section, {}), **part}
        yaml_write_atomic(config_file(), data, header='Application-wide settings (doc/dmt_impl_config.md). Restart the app after changing network trust.')
        return config_get()
