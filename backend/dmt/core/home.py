"""The data folder of the tool (doc/dmt_impl_project.md#the-data-folder): what it keeps for whoever uses
it on this machine, outside any project.

    {data}/
      recent.yaml       the projects opened last, the first being the one open when the app closed
      config.yaml       application-wide settings (dmt/core/config.py)
      project/{slug}/   the projects made without naming a folder (project/init, example/create)
      app-state.json    what the app keeps for itself (the python it found, its window)

DMT_DATA_DIR names it (the app shares repository-root data between source and checkout builds);
else ~/.config/dmt for the backend CLI.
"""
from __future__ import annotations

import os
from typing import List

from dmt.core.error import conflict
from dmt.core.project import PROJECT_FILE_NAME
from dmt.util.fileio import yaml_read, yaml_write_atomic
from dmt.util.ids import slug_from, time_now

FOLDER_HOME_PROJECT = 'project'


def home_dir() -> str:
    return os.path.abspath(os.path.expanduser(os.environ.get('DMT_DATA_DIR') or os.path.join('~', '.config', 'dmt')))


def home_project_dir() -> str:
    return os.path.join(home_dir(), FOLDER_HOME_PROJECT)


def recent_file() -> str:
    return os.path.join(home_dir(), 'recent.yaml')


def recent_list() -> List[dict]:
    data = yaml_read(recent_file(), {}) or {}
    return [one for one in data.get('projectList') or [] if os.path.isfile(os.path.join(one.get('root', ''), PROJECT_FILE_NAME))]


def recent_add(root: str) -> None:
    root = os.path.abspath(root)
    item_list = [one for one in recent_list() if one.get('root') != root]
    item_list.insert(0, {'root': root, 'time': time_now()})
    yaml_write_atomic(recent_file(), {'projectList': item_list[:20]}, header='the projects db-migration-tool opened last')


def recent_remove(root: str) -> None:
    root = os.path.abspath(root)
    yaml_write_atomic(recent_file(), {'projectList': [one for one in recent_list() if one.get('root') != root]}, header='the projects db-migration-tool opened last')


def home_project_root_list() -> List[str]:
    """the projects standing in the data folder, whether opened before or not"""
    folder = home_project_dir()
    if not os.path.isdir(folder):
        return []
    return [os.path.join(folder, name) for name in sorted(os.listdir(folder)) if os.path.isfile(os.path.join(folder, name, PROJECT_FILE_NAME))]


def home_project_dir_new(name: str) -> str:
    """a folder of the data folder for a new project of this name: its slug, which must be free"""
    path = os.path.join(home_project_dir(), slug_from(name, 'project'))
    if os.path.exists(path):
        raise conflict(f'the data folder has a project folder {os.path.basename(path)} already: give another name, or a folder')
    return path
