"""The data folders of a workspace (doc/dmt_core.md#where-it-is-kept): where the resources the app shows
are kept, each a partition of the workspace object, a folder of its own.

    example   the example data, managed by the tool: there only while the workspace holds the example
              (example_add, example_reset, example_remove in dmt/example/build.py); its files beside it
              in the folder example/ of the workspace
    real      your data: what a person makes is kept there (the default partition)

The workspace itself is the folder holding them, with what is never an item (secrets, run data, the
messages); a person works in one workspace at a time and may switch to another (home/workspace,
project/open).
"""
from __future__ import annotations

import os
from typing import Dict, List

from dmt.core.workspace_object import PARTITION_EXAMPLE, PARTITION_LIST, PARTITION_REAL

FOLDER_LABEL = {PARTITION_EXAMPLE: 'Example data', PARTITION_REAL: 'Your data'}
FOLDER_WHAT = {PARTITION_EXAMPLE: 'Made by the app to try it with no Dataverse: added, reset and removed as a whole, never mixed with what you make',
               PARTITION_REAL: 'What you make is kept here'}


def example_is_hidden(project) -> bool:
    try:
        from dmt.core.app_config import AppConfig
        return bool(AppConfig(project).get()['value'].get('example.isHidden'))
    except Exception:
        return False


def data_folder_list(project) -> dict:
    """{ workspace: { root, name, docDir }, folderList: [{ id, partition, label, what, dir, fileDir?,
    resourceCount, isManaged, isDefault, isHidden? , example? }] }: the example only while it is there"""
    from dmt.example.build import RESOURCE_KIND_LIST, example_state
    workspace = project.workspace
    count_by: Dict[str, int] = {}
    for record in workspace.records():
        if record.get('kind') in RESOURCE_KIND_LIST:
            count_by[record.get('partition') or PARTITION_REAL] = count_by.get(record.get('partition') or PARTITION_REAL, 0) + 1
    folder_list: List[dict] = []
    for partition in PARTITION_LIST:
        one = {'id': partition, 'partition': partition, 'label': FOLDER_LABEL.get(partition, partition), 'what': FOLDER_WHAT.get(partition, ''),
               'dir': workspace.partition_dir(partition), 'resourceCount': count_by.get(partition, 0),
               'isManaged': partition == PARTITION_EXAMPLE, 'isDefault': partition == PARTITION_REAL}
        if partition == PARTITION_EXAMPLE:
            state = example_state(project)
            if not state['isPresent']:
                continue
            one.update({'fileDir': state['fileDir'], 'isHidden': example_is_hidden(project), 'example': state})
        folder_list.append(one)
    return {'workspace': {'root': project.root, 'name': project.name, 'docDir': project.doc_dir}, 'folderList': folder_list}
