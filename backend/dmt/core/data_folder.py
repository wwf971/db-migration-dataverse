"""The data folders of a workspace (doc/dmt_core.md#where-it-is-kept): where the resources the app shows
are kept, each a folder of the workspace object.

    real                  your data: what a person makes is kept there (the partition real, the default)
    example/{instance}    an example instance (small-1, medium-2), managed by the tool: added, reset and
                          removed whole (example-data/python/dmt_example/build.py), its files beside it in the folder
                          example/{instance}/ of the workspace; its resources relate only to one another
                          (dmt/core/isolation.py)
    external/{id}         a file opened as External (dmt/file/file_external.py): its items while it is
                          open, the file staying the truth

The workspace itself is the folder holding them, with what is never an item (secrets, run data, the
messages); a person works in one workspace at a time and may switch to another (home/workspace,
project/open).
"""
from __future__ import annotations

import os
from typing import Dict, List

from dmt.core.workspace_object import FOLDER_REAL

FOLDER_LABEL_REAL = 'Your data'
FOLDER_WHAT_REAL = 'What you make is kept here'


def example_is_hidden(project) -> bool:
    try:
        from dmt.core.app_config import AppConfig
        return bool(AppConfig(project).get()['value'].get('example.isHidden'))
    except Exception:
        return False


def data_folder_list(project) -> dict:
    """{ workspace: { root, name, docDir }, folderList: [{ id, partition, label, what, dir, fileDir?,
    resourceCount, isManaged, isDefault, isHidden?, example? }] }: your data, then each example instance"""
    from dmt.example_package import example_package_ensure
    example_package_ensure()
    from dmt_example.build import RESOURCE_KIND_LIST, example_list
    workspace = project.workspace
    count_by: Dict[str, int] = {}
    for record in workspace.records():
        if record.get('kind') in RESOURCE_KIND_LIST:
            folder = record.get('partition') or FOLDER_REAL
            count_by[folder] = count_by.get(folder, 0) + 1
    folder_list: List[dict] = [{'id': FOLDER_REAL, 'partition': FOLDER_REAL, 'label': FOLDER_LABEL_REAL, 'what': FOLDER_WHAT_REAL,
                                'dir': workspace.folder_dir(FOLDER_REAL), 'resourceCount': count_by.get(FOLDER_REAL, 0), 'isManaged': False, 'isDefault': True}]
    is_hidden = example_is_hidden(project)
    for one in example_list(project)['instanceList']:
        folder_list.append({'id': one['folder'], 'partition': one['folder'], 'label': one['label'], 'what': one['typeWhat'], 'dir': one['itemDir'],
                            'fileDir': one['fileDir'], 'resourceCount': one['resourceCount'], 'isManaged': True, 'isDefault': False,
                            'isHidden': is_hidden, 'example': one})
    # each file opened as External: a data folder of its own while it is open (dmt/file/file_external.py)
    from dmt.file.file_external import registry_list
    for entry in registry_list(project):
        folder_list.append({'id': entry['folder'], 'partition': entry['folder'], 'label': os.path.basename(entry['path']),
                            'what': 'Opened as External: worked on where its file is, the file stays the truth',
                            'dir': workspace.folder_dir(entry['folder']), 'resourceCount': count_by.get(entry['folder'], 0), 'isManaged': False, 'isDefault': False,
                            'isExternal': True, 'external': {'id': entry['id'], 'path': entry['path'], 'kind': entry['kind'], 'key': entry['key']}})
    return {'workspace': {'root': project.root, 'name': project.name, 'docDir': project.doc_dir}, 'folderList': folder_list}
