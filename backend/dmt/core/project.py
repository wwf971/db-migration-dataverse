"""A project: the folder of one migration (doc/dmt_impl_project.md).

    {project}/
      dmt-project.yaml        what the project is: name, its doc page, its migration schema
      doc/                    the doc page of the project (react-doc): its documents, and in .doc-page/
                              the frontend object that is the migration schema
      database/{id}.yaml      the databases, source and target alike
      connection/{id}.yaml    how a database is reached and as whom
      secret/{id}.yaml        the secrets of the connections (kept out of git)
      pool/{id}.yaml          connection pools
      plan/{id}/              a plan derived from the migration schema
      execution/{id}--{name}/ an execution of a plan, with its verifications

A folder is made by its first item, never empty. The project file is the truth that the folder is a
project; everything else is found by convention.
"""
from __future__ import annotations

import os
from typing import Optional

from dmt.core.error import invalid, not_found
from dmt.util.fileio import dir_make, text_write_atomic, yaml_read, yaml_write_atomic
from dmt.util.ids import id_new, time_now

PROJECT_FILE_NAME = 'dmt-project.yaml'

FOLDER_DOC = 'doc'
FOLDER_DATABASE = 'database'
FOLDER_CONNECTION = 'connection'
FOLDER_SECRET = 'secret'
FOLDER_POOL = 'pool'
# what a project kept before the object of a database held what is read from it
# (doc/dmt_impl_schema.md#the-object-of-a-database): no longer read, and removed when met
FOLDER_LEGACY_LIST = ['snapshot', 'canvas']
FOLDER_PLAN = 'plan'
FOLDER_EXECUTION = 'execution'

GITIGNORE_TEXT = """# what a project of db-migration-tool keeps out of git (doc/dmt_impl_project.md#what-git-keeps)
# the secrets of the connections, always
secret/
# what the tool writes while it runs
*.tmp
*.lock
# the rows read from a database: real data. Remove a line to keep it, for a project of example data
execution/*/data/
execution/*/verification/*/data/
"""

PROJECT_HEADER = """The project file of db-migration-tool (doc/dmt_impl_project.md).
docPage: the folder of its doc page; schema: the frontend object that is its migration schema,
and the category of its items the plans read (/real, /example)."""


class Project:
    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self.file = os.path.join(self.root, PROJECT_FILE_NAME)
        if not os.path.isfile(self.file):
            raise not_found(f'no project at {self.root}: {PROJECT_FILE_NAME} is missing')
        self.reload()
        self.legacy_remove()

    def legacy_remove(self) -> None:
        """the folders of the readings of before (snapshots, canvases as files of their own) are gone:
        nothing reads them any more, so a project met with them is rid of them"""
        import shutil
        for name in FOLDER_LEGACY_LIST:
            folder = os.path.join(self.root, name)
            if os.path.isdir(folder):
                shutil.rmtree(folder, ignore_errors=True)

    def reload(self) -> None:
        data = yaml_read(self.file, {}) or {}
        if not isinstance(data, dict):
            raise invalid(f'{self.file} is not a mapping')
        self.data = data

    # what the file says
    @property
    def id(self) -> str:
        return str(self.data.get('id') or '')

    @property
    def name(self) -> str:
        return str(self.data.get('name') or os.path.basename(self.root))

    @property
    def doc_dir(self) -> str:
        return os.path.normpath(os.path.join(self.root, str(self.data.get('docPage') or FOLDER_DOC)))

    @property
    def schema(self) -> dict:
        schema = self.data.get('schema') or {}
        return schema if isinstance(schema, dict) else {}

    def path(self, *part: str) -> str:
        return os.path.join(self.root, *part)

    def update(self, patch: dict) -> None:
        data = dict(self.data)
        for key, value in patch.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        yaml_write_atomic(self.file, data, header=PROJECT_HEADER)
        self.data = data

    def describe(self) -> dict:
        return {
            'id': self.id, 'name': self.name, 'root': self.root, 'docPage': self.doc_dir,
            'schema': self.schema, 'description': self.data.get('description') or '',
            'timeCreated': self.data.get('timeCreated'),
        }


def project_find(start: Optional[str] = None) -> Optional[str]:
    """the project holding a folder: the folder itself or the nearest one above with a project file"""
    path = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.isfile(os.path.join(path, PROJECT_FILE_NAME)):
            return path
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def project_init(root: str, name: str = '', description: str = '') -> Project:
    """the project file and .gitignore; the doc page is made by the doc page layer (react-doc init)"""
    root = os.path.abspath(root)
    file = os.path.join(root, PROJECT_FILE_NAME)
    if os.path.exists(file):
        raise invalid(f'{root} is a project already')
    dir_make(root)
    yaml_write_atomic(file, {
        'id': id_new(),
        'name': name or os.path.basename(root),
        'description': description,
        'docPage': f'./{FOLDER_DOC}',
        'schema': {'object': '', 'category': 'real'},
        'timeCreated': time_now(),
    }, header=PROJECT_HEADER)
    gitignore = os.path.join(root, '.gitignore')
    if not os.path.exists(gitignore):
        text_write_atomic(gitignore, GITIGNORE_TEXT)
    return Project(root)
