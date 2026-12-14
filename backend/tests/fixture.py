"""What the tests build on: a workspace of the example's two local databases of the small example
(example-data/data/migration-small-*.yaml) with their rows, a connection and a database each (ids legacy
and cloud), their tables read by a scan.
No react-doc runs: the workspace object is written by the tool itself.

And what a test reads a pack by (doc/dmt_impl_pack.md): the files of its zip, one changed by hand and written
again (as a person or a tool outside might), and a resource it holds read as its resource file."""
from __future__ import annotations

import io
import shutil
import tempfile
import zipfile
from typing import Dict, Tuple, Union

from dmt.core.project import project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt_example.migration_small import example_plan_decide, example_schema_read, local_database_create, seed_rows
from dmt.schema.database_object import DatabaseObject

SOURCE_TABLE_LIST = ['systemuser', 'new_area', 'new_systemuser_new_area', 'new_propertymaster', 'new_memberbasic', 'new_property', 'new_unit']


def zip_files(source: Union[str, bytes]) -> Dict[str, bytes]:
    """the files of a zip (a path, or its bytes) by their path in it, in the order they lie"""
    if isinstance(source, bytes):
        data = source
    else:
        with open(source, 'rb') as stream:
            data = stream.read()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist() if not name.endswith('/')}


def zip_bytes(file_by: Dict[str, bytes]) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in file_by.items():
            archive.writestr(name, data)
    return stream.getvalue()


def zip_write(path: str, file_by: Dict[str, bytes]) -> None:
    """a zip written whole from its files: a pack changed by hand"""
    with open(path, 'wb') as stream:
        stream.write(zip_bytes(file_by))


def entry_read(source: Union[str, bytes], kind: str = '') -> Tuple[dict, str, str]:
    """the resource a pack holds (of kind, else its only one) read as its resource file (dmt.resource/1):
    (what the file holds, its container, its path in the pack)"""
    from dmt.file.file_pack import pack_from_bytes
    file_by = zip_files(source)
    name_list = [name for name in file_by if name.startswith('resource/') and (not kind or name.split('/')[1] == kind)]
    assert len(name_list) == 1, f'the pack holds {len(name_list)} resources{" of the kind " + kind if kind else ""}: {list(file_by)}'
    resource, container = pack_from_bytes(file_by[name_list[0]], name_list[0])
    return resource, container, name_list[0]


class ExampleProject:
    """a temporary workspace of the example: local databases, a connection and a database each, read by a scan"""

    def __init__(self, row_count: int = 60, is_snapshot: bool = True):
        self.root = tempfile.mkdtemp(prefix='dmt-test-')
        self.project = project_init(self.root, 'test')
        row = seed_rows(row_count)
        for db in ('legacy', 'cloud'):
            local_database_create(self.project.path('local-db', db), example_schema_read(db), row.get(db, {}))
        connections = ConnectionStore(self.project)
        connections.create({'id': 'legacy-local', 'method': 'local', 'url': './local-db/legacy'})
        connections.create({'id': 'cloud-local', 'method': 'local', 'url': './local-db/cloud'})
        databases = DatabaseStore(self.project)
        databases.create({'id': 'legacy', 'connection': 'legacy-local'})
        databases.create({'id': 'cloud', 'connection': 'cloud-local'})
        if is_snapshot:
            DatabaseObject(self.project, 'legacy').scan_run('scan-all')
            DatabaseObject(self.project, 'cloud').scan_run('scan-all')

    def plan_make(self, option: dict = None, source: str = 'legacy', target: str = 'cloud', name: str = 'test plan') -> str:
        """the migration plan of the example: Legacy into Cloud, with what a person decided (and the
        options given), saved as its second version (the first: as made, its maps proposed from the names)"""
        from dmt.mig.mig_plan import plan_create, plan_save, plan_update
        pid = plan_create(self.project, source, target, name, table_list=SOURCE_TABLE_LIST)['id']
        example_plan_decide(self.project, pid)
        if option:
            plan_update(self.project, pid, {'option': option})
        plan_save(self.project, pid, is_new_version=True, note='decided')
        return pid

    def close(self) -> None:
        from dmt.driver.local import local_store_forget
        for db in ('legacy', 'cloud'):
            local_store_forget(self.project.path('local-db', db))
        shutil.rmtree(self.root, ignore_errors=True)
