"""Application-wide configuration (doc/dmt_impl_config.md)."""
from __future__ import annotations

import os
import threading

import yaml

from dmt.core.error import invalid
from dmt.core.home import home_dir
from dmt.util.fileio import yaml_read, yaml_write_atomic

_lock = threading.RLock()


def config_file() -> str:
    return os.path.join(home_dir(), 'config.yaml')


def _validate(data: dict) -> None:
    if not isinstance(data, dict):
        raise invalid('config must be a mapping')
    for key in data:
        if key != 'network':
            raise invalid(f'unknown config key: {key}')
    if 'network' not in data:
        return
    network = data['network']
    if not isinstance(network, dict):
        raise invalid('config.network must be a mapping')
    for key, value in network.items():
        if key != 'trustWindowsCertificates':
            raise invalid(f'unknown config key: network.{key}')
        if not isinstance(value, bool):
            raise invalid('config.network.trustWindowsCertificates must be a boolean (true or false)')


def _read() -> dict:
    path = config_file()
    try:
        data = yaml_read(path, {})
    except yaml.YAMLError as error:
        raise invalid(f'{path}: invalid YAML: {error}') from error
    _validate(data)
    return data


def config_get() -> dict:
    with _lock:
        data = _read()
        return {'network': {'trustWindowsCertificates': False, **data.get('network', {})}}


def config_update(patch: dict) -> dict:
    _validate(patch)
    with _lock:
        data = _read()
        if 'network' in patch:
            data['network'] = {**data.get('network', {}), **patch['network']}
        yaml_write_atomic(config_file(), data, header='Application-wide settings. Restart the app after changing network trust.')
        return config_get()
