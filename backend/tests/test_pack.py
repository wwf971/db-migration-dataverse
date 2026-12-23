"""Packs (doc/dmt_impl_pack.md): the container (dmt/pack/pack_container.py: written, locked, checked, broken each
way, copied unlocked, never locked again); the main mode's packs through the apis (one exported locked is said
intact, one changed after it was locked is still read and taken in with the warning, pack/lock and
pack/unlocked-copy); a locked pack opened as External (read only: Save refused, Save As an unlocked copy saying
what it was copied from), file/lock locking an open pack; a resource file of a version before packs, read
as a pack of one, opened as External, and saved only as a pack. Every kind as a pack, and External packs
otherwise: tests/test_file.py."""
from __future__ import annotations

import base64
import hashlib
import os
import shutil
import tempfile
import unittest

from tests.fixture import entry_read, zip_bytes, zip_files, zip_write

from dmt.api.registry import ApiContext, api_call
from dmt.core.error import DmtError
from dmt.core.project import project_init
from dmt.core.resource import ConnectionStore, DatabaseStore
from dmt.file.file_pack import pack_build, pack_bytes_build
from dmt.pack.pack_container import is_pack, manifest_of, pack_integrity, pack_lock, pack_unlocked_copy, pack_zip_write
from dmt.util.fileio import yaml_dump, yaml_parse

FILE_LIST = [('resource/connection/c1.yaml', b'kind: connection\nname: Legacy account\n'), ('resource/check-plan/p1.yaml', b'kind: check-plan\nname: Legacy against Cloud\n')]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sum_text(file_by: dict) -> str:
    """what `sha256sum` prints of the files of a pack but lock.yaml, ordered by path"""
    return ''.join(f'{_sha256(data)}  {path}\n' for path, data in sorted(file_by.items()) if path != 'lock.yaml')


class TestContainer(unittest.TestCase):
    """the container alone: what a pack is made of, nothing of a workspace"""

    def locked(self) -> bytes:
        return pack_zip_write({'name': 'For the review', 'entryList': []}, FILE_LIST, is_locked=True)

    def broken(self, change) -> dict:
        """the integrity of the locked pack with its files changed by hand"""
        file_by = zip_files(self.locked())
        change(file_by)
        return pack_integrity(zip_bytes(file_by))

    def test_a_locked_pack_is_intact(self):
        """locked: pack.yaml says when, lock.yaml lists the size and sha-256 of every other file, and the hash of
        the pack is sha-256 of what sha256sum prints of them: worked out here by hand, the same"""
        data = self.locked()
        file_by = zip_files(data)
        self.assertEqual(list(file_by), ['pack.yaml', *[one[0] for one in FILE_LIST], 'lock.yaml'], 'lock.yaml written last')
        self.assertTrue(yaml_parse(file_by['pack.yaml'].decode('utf-8'))['lock']['time'])
        lock = yaml_parse(file_by['lock.yaml'].decode('utf-8'))
        self.assertEqual((lock['format'], lock['algorithm']), ('dmt.pack-lock/1', 'sha-256'))
        self.assertEqual([(one['path'], one['size'], one['sha256']) for one in lock['fileList']],
                         [(path, len(one), _sha256(one)) for path, one in sorted(file_by.items()) if path != 'lock.yaml'])
        integrity = pack_integrity(data)
        pack_hash = _sha256(_sum_text(file_by).encode('utf-8'))
        self.assertEqual((integrity['isLocked'], integrity['isIntact'], integrity['problemList']), (True, True, []))
        self.assertEqual((integrity['packHash'], integrity['packHashLocked'], lock['packHash']), (pack_hash, pack_hash, pack_hash))
        self.assertTrue(integrity['lockTime'])
        # unlocked: its hash all the same, worked out the same way
        unlocked = pack_zip_write({'name': 'For the review', 'entryList': []}, FILE_LIST)
        self.assertNotIn('lock.yaml', zip_files(unlocked))
        self.assertEqual(pack_integrity(unlocked), {'isLocked': False, 'packHash': _sha256(_sum_text(zip_files(unlocked)).encode('utf-8'))})

    def test_broken_each_way(self):
        """a locked pack whose files do not hold to their hashes is broken, each failure said in words; it is still
        locked (its hash of the files as they are said beside the one locked)"""
        path = FILE_LIST[0][0]

        def changed(file_by):
            file_by[path] = file_by[path] + b'# changed\n'

        def added(file_by):
            file_by['resource/diagram/d1.yaml'] = b'kind: diagram\n'

        def taken_out(file_by):
            del file_by[path]

        def lock_removed(file_by):
            del file_by['lock.yaml']

        def lock_unreadable(file_by):
            file_by['lock.yaml'] = b'format: [\n'

        def manifest_unlocked(file_by):
            manifest = yaml_parse(file_by['pack.yaml'].decode('utf-8'))
            manifest.pop('lock')
            file_by['pack.yaml'] = yaml_dump(manifest).encode('utf-8')

        def pack_hash_edited(file_by):
            lock = yaml_parse(file_by['lock.yaml'].decode('utf-8'))
            lock['packHash'] = '0' * 64
            file_by['lock.yaml'] = yaml_dump(lock).encode('utf-8')

        for name, change, expected in [
            ('a file changed', changed, [f'{path} was changed']),
            ('a file added', added, ['resource/diagram/d1.yaml was added']),
            ('a file taken out', taken_out, [f'{path} was taken out']),
            ('lock.yaml removed', lock_removed, ['its list of hashes (lock.yaml) is gone']),
            ('lock.yaml no longer read', lock_unreadable, ['its list of hashes (lock.yaml) does not read as dmt.pack-lock/1 of sha-256']),
            ("pack.yaml's lock removed", manifest_unlocked, ['pack.yaml no longer says it is locked', 'pack.yaml was changed']),
            ('packHash edited', pack_hash_edited, ['the hash of the pack in lock.yaml is not that of its list']),
        ]:
            with self.subTest(name):
                integrity = self.broken(change)
                self.assertEqual((integrity['isLocked'], integrity['isIntact']), (True, False))
                self.assertEqual(integrity['problemList'], expected)
        # what lock.yaml says is said beside the hash of the files as they are
        data = self.locked()
        file_by = zip_files(data)
        changed(file_by)
        integrity = pack_integrity(zip_bytes(file_by))
        self.assertEqual(integrity['packHashLocked'], pack_integrity(data)['packHash'])
        self.assertEqual(integrity['packHash'], _sha256(_sum_text(file_by).encode('utf-8')))
        self.assertNotEqual(integrity['packHash'], integrity['packHashLocked'])

    def test_an_unlocked_copy_says_what_it_was_copied_from(self):
        """never unlocked, only copied unlocked: the same entries byte for byte, no lock, pack.yaml saying the hash,
        name and lock time of the pack it was copied from; of a broken pack, that it was broken"""
        data = self.locked()
        before = pack_integrity(data)
        copied, integrity = pack_unlocked_copy(data)
        self.assertEqual(integrity, before)
        file_by = zip_files(copied)
        self.assertNotIn('lock.yaml', file_by)
        self.assertEqual({path: one for path, one in file_by.items() if path != 'pack.yaml'}, dict(FILE_LIST))
        manifest = manifest_of(copied)['manifest']
        self.assertNotIn('lock', manifest)
        self.assertEqual(manifest['copiedFrom'], {'packHash': before['packHashLocked'], 'name': 'For the review', 'lockTime': before['lockTime']})
        self.assertEqual(pack_integrity(copied)['isLocked'], False)
        # of a broken pack
        file_by = zip_files(data)
        file_by[FILE_LIST[0][0]] += b'# changed\n'
        copied, integrity = pack_unlocked_copy(zip_bytes(file_by))
        self.assertFalse(integrity['isIntact'])
        self.assertEqual(manifest_of(copied)['manifest']['copiedFrom']['isIntact'], False)
        # an unlocked pack needs none
        with self.assertRaises(DmtError) as raised:
            pack_unlocked_copy(pack_zip_write({'name': 'x', 'entryList': []}, FILE_LIST))
        self.assertIn('not locked', raised.exception.message)

    def test_a_locked_pack_is_never_locked_again(self):
        """an unlocked pack locked where it lies (its pack.yaml's text kept above the lock); a locked one refused,
        intact or not"""
        unlocked = pack_zip_write({'name': 'For the review', 'entryList': []}, FILE_LIST)
        locked = pack_lock(unlocked)
        integrity = pack_integrity(locked)
        self.assertEqual((integrity['isLocked'], integrity['isIntact']), (True, True))
        self.assertTrue(zip_files(locked)['pack.yaml'].decode('utf-8').startswith(zip_files(unlocked)['pack.yaml'].decode('utf-8').rstrip('\n')))
        self.assertEqual({path: one for path, one in zip_files(locked).items() if path not in ('pack.yaml', 'lock.yaml')}, dict(FILE_LIST))
        for name, data in [('locked here', locked), ('locked when written', self.locked()),
                           ('broken: lock.yaml gone', zip_bytes({path: one for path, one in zip_files(locked).items() if path != 'lock.yaml'}))]:
            with self.subTest(name):
                with self.assertRaises(DmtError) as raised:
                    pack_lock(data)
                self.assertIn('locked already', raised.exception.message)

    def test_what_is_refused_whole(self):
        """no zip, no pack.yaml, a later format, a file named outside the pack: refused, in words"""
        for name, data, said in [('no zip', b'format: dmt.pack/1\n', 'a pack is a zip'),
                                 ('no pack.yaml', zip_bytes(dict(FILE_LIST)), 'holds no pack.yaml'),
                                 ('a later format', zip_bytes({'pack.yaml': b'format: dmt.pack/2\n'}), 'update the tool'),
                                 ('outside itself', zip_bytes({'pack.yaml': b'format: dmt.pack/1\n', '../outside.yaml': b'a: 1\n'}), 'outside itself')]:
            with self.subTest(name):
                with self.assertRaises(DmtError) as raised:
                    manifest_of(data)
                self.assertIn(said, raised.exception.message)


class PackCase(unittest.TestCase):
    """a workspace of your data: a connection, two databases, a check plan naming them"""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='dmt-test-pack-')
        self.out = tempfile.mkdtemp(prefix='dmt-test-pack-out-')
        self.project = project_init(self.root, 'test')
        ConnectionStore(self.project).create({'id': 'c1', 'name': 'Legacy account', 'method': 'webapi', 'url': 'https://org.example.com', 'auth': {'kind': 'none'}})
        DatabaseStore(self.project).create({'id': 'd1', 'name': 'Legacy', 'connection': 'c1'})
        DatabaseStore(self.project).create({'id': 'd2', 'name': 'Cloud', 'connection': 'c1'})
        self.plan = self.call('check/plan/create', name='Legacy against Cloud',
                              paramList=[{'id': 'source', 'type': 'database', 'database': 'd1'}, {'id': 'target', 'type': 'database', 'database': 'd2'}])['id']

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.out, ignore_errors=True)

    def call(self, api_name: str, root: str = '', **arg):
        out = api_call(api_name, arg, ApiContext(root or self.root))
        self.assertEqual(out['code'], 0, (api_name, out.get('message')))
        return out['data']

    def refused(self, api_name: str, root: str = '', **arg) -> str:
        out = api_call(api_name, arg, ApiContext(root or self.root))
        self.assertNotEqual(out['code'], 0, f'{api_name} was allowed')
        return out['message']

    def other(self) -> str:
        root = tempfile.mkdtemp(prefix='dmt-test-pack-other-')
        self.addCleanup(shutil.rmtree, root, True)
        project_init(root, 'other')
        return root

    def export(self, name: str, is_locked: bool = False, *ref) -> str:
        """the plan (and what else is named: (kind, key)) as a pack written to the folder of the test"""
        path = os.path.join(self.out, name)
        entry_list = [{'type': 'resource', 'kind': kind, 'id': key} for kind, key in [('check-plan', self.plan), *ref]]
        return self.call('pack/export', entryList=entry_list, name='The plan of the review', isLocked=is_locked, path=path)['path']

    @staticmethod
    def read(path: str) -> bytes:
        with open(path, 'rb') as stream:
            return stream.read()


class TestLocked(PackCase):
    def test_exported_locked_is_said_intact(self):
        """pack/export locked: answered, inspected and checked intact, its hash the same everywhere; for a browser too"""
        path = self.export('plan.zip', True, ('database', 'd1'))
        integrity = self.call('pack/integrity', path=path)
        self.assertEqual((integrity['isLocked'], integrity['isIntact'], integrity['problemList']), (True, True, []))
        seen = self.call('pack/inspect', path=path)
        self.assertEqual(seen['integrity'], {key: value for key, value in integrity.items() if key != 'fileName'})
        self.assertEqual([(one['kind'], one['state']) for one in seen['entryList']], [('check-plan', 'same'), ('database', 'same')])
        self.assertTrue(manifest_of(self.read(path))['manifest']['lock']['time'])
        written = self.call('pack/export', entryList=[{'type': 'resource', 'kind': 'check-plan', 'id': self.plan}], isLocked=True)
        self.assertTrue(written['integrity']['isIntact'])
        downloaded = self.call('pack/download', exportId=written['exportId'])
        self.assertEqual(pack_integrity(base64.b64decode(downloaded['base64']))['packHash'], written['integrity']['packHash'])

    def test_a_locked_pack_changed_is_still_read_with_the_warning(self):
        """changed after it was locked: inspected and taken in all the same, what is read of it shown, the
        integrity saying it is broken and why, beside it all the way (opened as External too)"""
        path = self.export('plan.zip', True, ('database', 'd1'))
        file_by = zip_files(path)
        name = entry_read(path, 'check-plan')[2]
        file_by[name] = file_by[name].decode('utf-8').replace('Legacy against Cloud', 'Changed by someone').encode('utf-8')
        zip_write(path, file_by)
        seen = self.call('pack/inspect', path=path)
        self.assertEqual((seen['integrity']['isLocked'], seen['integrity']['isIntact'], seen['integrity']['problemList']), (True, False, [f'{name} was changed']))
        self.assertEqual([(one['kind'], one['name']) for one in seen['entryList']], [('check-plan', 'Changed by someone'), ('database', 'Legacy')])
        other = self.other()
        made = self.call('pack/import', root=other, path=path)
        self.assertEqual([(one['kind'], one['state']) for one in made['importedList']], [('check-plan', 'added'), ('database', 'added')])
        self.assertEqual((made['integrity']['isIntact'], made['integrity']['problemList']), (False, [f'{name} was changed']))
        self.call('check/plan/remove', id=self.plan)
        opened = self.call('file/open', path=path, tool='check')
        self.assertEqual((opened['isLocked'], opened['isReadOnly'], opened['integrity']['isIntact']), (True, True, False))

    def test_a_locked_pack_opened_is_read_only(self):
        """opened as External, a locked pack is read only: what is changed stays in the workspace, Save says why
        it cannot, and Save As writes an unlocked copy saying the pack it was copied from, which the resources
        follow from then on; the locked pack never changes"""
        path = self.export('plan.zip', True)
        locked = self.read(path)
        lock = pack_integrity(locked)
        self.call('check/plan/remove', id=self.plan)
        opened = self.call('file/open', path=path, tool='check')
        key = opened['key']
        self.assertEqual((opened['isLocked'], opened['isReadOnly'], opened['integrity']['isIntact'], opened['packName']), (True, True, True, 'The plan of the review'))
        self.call('check/plan/update', id=key, name='Changed here')
        self.assertIn('locked pack', self.refused('file/save', key=key))
        self.assertIn('locked already', self.refused('file/lock', key=key))
        self.assertIn('open here as External', self.refused('pack/lock', path=path))
        self.assertEqual(self.read(path), locked)
        copy = os.path.join(self.out, 'plan-unlocked')
        saved = self.call('file/save', key=key, path=copy)
        self.assertEqual((saved['path'], saved['isLocked'], saved['isReadOnly']), (os.path.realpath(copy + '.zip'), False, False))
        manifest = manifest_of(self.read(saved['path']))['manifest']
        self.assertEqual((manifest['name'], manifest['copiedFrom']['packHash'], manifest['copiedFrom']['lockTime']), ('The plan of the review', lock['packHash'], lock['lockTime']))
        self.assertNotIn('lock', manifest)
        self.assertEqual(entry_read(saved['path'])[0]['name'], 'Changed here')
        self.assertEqual(self.read(path), locked, 'the locked pack as it was')
        # the copy is saved into from then on
        self.call('check/plan/update', id=key, name='Changed again')
        self.call('file/save', key=key)
        self.assertEqual(entry_read(saved['path'])[0]['name'], 'Changed again')
        self.assertEqual(self.read(path), locked)

    def test_file_lock_locks_an_open_pack(self):
        """Lock… of a pack open as External: what is not saved is saved first, then it is locked where it lies,
        and read only from then on"""
        path = self.export('plan.zip')
        self.call('check/plan/remove', id=self.plan)
        key = self.call('file/open', path=path, tool='check')['key']
        self.call('check/plan/update', id=key, name='Saved by the lock')
        locked = self.call('file/lock', key=key)
        self.assertEqual((locked['isLocked'], locked['isReadOnly'], locked['isUnsaved'], locked['integrity']['isIntact']), (True, True, False, True))
        self.assertFalse(os.path.isfile(os.path.join(self.out, 'plan-temp.zip')))
        self.assertEqual(entry_read(path)[0]['name'], 'Saved by the lock')
        integrity = self.call('pack/integrity', path=path)
        self.assertEqual((integrity['isIntact'], integrity['packHash']), (True, locked['integrity']['packHash']))
        self.assertIn('locked pack', self.refused('file/save', key=key))
        self.assertIn('locked already', self.refused('file/lock', key=key))

    def test_pack_lock_and_an_unlocked_copy(self):
        """pack/lock: an unlocked pack locked where it lies (never one open here), never twice; pack/unlocked-copy
        written beside it (never over it), or for a browser"""
        path = self.export('plan.zip')
        self.call('check/plan/remove', id=self.plan)
        key = self.call('file/open', path=path, tool='check')['key']
        self.assertIn('open here as External', self.refused('pack/lock', path=path))
        self.call('file/close', key=key)
        locked = self.call('pack/lock', path=path)
        self.assertEqual((locked['integrity']['isLocked'], locked['integrity']['isIntact']), (True, True))
        self.assertIn('locked already', self.refused('pack/lock', path=path))
        self.assertIn('beside the locked pack', self.refused('pack/unlocked-copy', path=path, targetPath=path))
        copied = self.call('pack/unlocked-copy', path=path, targetPath=os.path.join(self.out, 'plan-copy.zip'))
        self.assertEqual((copied['integrityBefore']['isIntact'], copied['integrity']['isLocked']), (True, False))
        self.assertEqual(manifest_of(self.read(copied['path']))['manifest']['copiedFrom']['packHash'], locked['integrity']['packHash'])
        self.assertEqual(self.call('pack/integrity', path=path)['isIntact'], True, 'the locked pack as it was')
        for_browser = self.call('pack/unlocked-copy', path=path)
        self.assertEqual(for_browser['fileName'], 'plan (unlocked).zip')
        self.assertFalse(pack_integrity(base64.b64decode(self.call('pack/download', exportId=for_browser['exportId'])['base64']))['isLocked'])
        self.assertIn('not locked', self.refused('pack/unlocked-copy', path=copied['path'], targetPath=os.path.join(self.out, 'again.zip')))


class TestResourceFileBefore(PackCase):
    """a resource file of a version before packs (dmt.resource/1), YAML or zip"""

    def write_before(self, key: str, container: str) -> str:
        data, _kept = pack_bytes_build(pack_build(self.project, key), container)
        path = os.path.join(self.out, f'{key}.{container}')
        with open(path, 'wb') as stream:
            stream.write(data)
        return path

    def test_read_as_a_pack_of_one(self):
        """inspected and imported as a pack of one, its entry the file itself; a scope file of the version before
        imported into a holder chosen"""
        for kind, key, container in [('check-plan', self.plan, 'yaml'), ('database', 'd1', 'zip')]:
            with self.subTest(kind=kind):
                path = self.write_before(key, container)
                seen = self.call('pack/inspect', path=path)
                self.assertEqual((seen['isResourceFile'], seen['isLegacy'], seen['integrity']['isLocked']), (True, True, False))
                self.assertEqual([(one['kind'], one['key'], one['state']) for one in seen['entryList']], [(kind, key, 'same')])
                self.assertIn('a resource file on its own', seen['noteList'][0])
                made = self.call('pack/import', root=self.other(), path=path)
                self.assertEqual([(one['kind'], one['id'], one['state']) for one in made['importedList']], [(kind, key, 'added')])
        scope = self.call('scope/create', holder='d1', type='table', name='Of concern', itemList=['account', 'contact'])['scope']
        path = self.write_before(f'd1.scope.{scope["id"]}', 'yaml')
        made = self.call('scope/import', holder='d2', source={'path': path})['scope']
        self.assertEqual((made['name'], made['itemCount']), ('Of concern', 2))

    def test_opened_and_saved_only_as_a_pack(self):
        """opened as External, a resource file of the version before is worked on, its changes in a temp of its own
        format; Save into it is refused (Lock… too, which saves first), Save As writes a pack, which the resource
        follows from then on; the file before is left as it was"""
        path = self.write_before(self.plan, 'yaml')
        before = self.read(path)
        self.call('check/plan/remove', id=self.plan)
        opened = self.call('file/open', path=path, tool='check')
        key = opened['key']
        self.assertEqual((opened['format'], opened['isResourceFile'], opened['isLocked'], key), ('resource-file', True, False, self.plan))
        self.call('check/plan/update', id=key, name='Changed here')
        self.assertTrue(os.path.isfile(os.path.join(self.out, f'{self.plan}-temp.yaml')))
        self.assertIn('a resource file on its own', self.refused('file/save', key=key))
        self.assertIn('a resource file on its own', self.refused('file/lock', key=key))
        saved = self.call('file/save', key=key, path=os.path.join(self.out, 'plan-pack'))
        self.assertEqual((saved['path'], saved['format'], saved['isResourceFile']), (os.path.realpath(os.path.join(self.out, 'plan-pack.zip')), 'pack', False))
        self.assertTrue(is_pack(self.read(saved['path'])))
        self.assertEqual(entry_read(saved['path'])[0]['name'], 'Changed here')
        self.assertEqual(self.read(path), before)
        self.assertFalse(os.path.isfile(os.path.join(self.out, f'{self.plan}-temp.yaml')))
        # the pack from then on: saved into, and locked
        self.call('check/plan/update', id=key, name='Changed again')
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'plan-pack-temp.zip')))
        self.call('file/save', key=key)
        self.assertEqual(entry_read(saved['path'])[0]['name'], 'Changed again')
        self.assertTrue(self.call('file/lock', key=key)['isLocked'])


if __name__ == '__main__':
    unittest.main()


class TestConnectionSecret(PackCase):
    """a pack of the main mode carries the secrets of its connections when exported with them
    (doc/dmt_impl_pack.md#the-secrets-of-a-connection)"""

    def connection_make(self) -> str:
        ConnectionStore(self.project).create({'id': 'c2', 'name': 'Legacy as jane', 'method': 'webapi', 'url': 'https://legacy.example.invalid', 'auth': {'kind': 'ntlm', 'user': 'CORP\\jane'}})
        ConnectionStore(self.project).secret_set('c2', {'password': 'pw-1', 'token': 't-1'})
        return 'c2'

    def export_connection(self, key: str, name: str, **arg) -> str:
        path = os.path.join(self.out, name)
        return self.call('pack/export', entryList=[{'type': 'resource', 'kind': 'connection', 'id': key}], path=path, **arg)['path']

    def test_exported_with_them_and_restored(self):
        from dmt.core.project import Project
        from dmt.core.resource import ConnectionStore
        key = self.connection_make()
        path = self.export_connection(key, 'with.zip')
        entry = entry_read(path, 'connection')[0]
        self.assertEqual(entry['secret'], {'password': 'pw-1', 'token': 't-1'})
        # never among its items, and no part of what the pack holds
        self.assertNotIn('pw-1', str(entry['itemList']))
        from dmt.file.file_pack import pack_hash
        bare = entry_read(self.export_connection(key, 'without.zip', includeSecret=False), 'connection')[0]
        self.assertNotIn('secret', bare)
        self.assertEqual(pack_hash(entry), pack_hash(bare))
        # taken into a clean workspace: the secrets are those of the connection there
        other = self.other()
        made = self.call('pack/import', other, path=path)['importedList'][0]
        self.assertEqual(made['state'], 'added')
        store = ConnectionStore(Project(other))
        self.assertEqual(store.secret_read(made['id']), {'password': 'pw-1', 'token': 't-1'})
        self.assertEqual(os.stat(store.secret_file(made['id'])).st_mode & 0o777, 0o600)
        self.assertEqual(store.secret_get(made['id'], 'password'), 'pw-1')
        # exported without them: the connection is there, and has none
        third = self.other()
        made = self.call('pack/import', third, path=os.path.join(self.out, 'without.zip'))['importedList'][0]
        self.assertEqual(ConnectionStore(Project(third)).secret_read(made['id']), {})

    def test_the_same_connection_here_gets_what_it_lacks(self):
        from dmt.core.project import Project
        from dmt.core.resource import ConnectionStore
        key = self.connection_make()
        path = self.export_connection(key, 'with.zip')
        store = ConnectionStore(Project(self.root))
        store.secret_set(key, {'password': 'changed-here', 'token': None})
        made = self.call('pack/import', path=path)['importedList'][0]
        self.assertEqual(made['state'], 'same')
        # the one it has is never replaced; the one it lacks is filled in
        self.assertEqual(ConnectionStore(Project(self.root)).secret_read(key), {'password': 'changed-here', 'token': 't-1'})
        # what is no secret is never taken in as one
        from dmt.file.file_import import secret_carried
        self.assertEqual(secret_carried({'secret': {'password': 'x', 'other': 'y', 'token': ''}}), {'password': 'x'})
        self.assertEqual(secret_carried({'secret': 'text'}), {})


class TestYamlFiles(PackCase):
    """Export as YAML files instead of a pack (pack/export isYaml): each resource its resource file, alone, in a
    folder, under a file name a person gives; no zip written; each file read again as a pack of one"""

    def entry_list(self, **file_name_by):
        return [{'type': 'resource', 'kind': kind, 'id': key, **({'fileName': file_name_by[key]} if key in file_name_by else {})}
                for kind, key in [('check-plan', self.plan), ('database', 'd1'), ('connection', 'c1')]]

    def folder(self, name: str = 'yaml') -> str:
        return os.path.join(self.out, name)

    def test_each_resource_a_yaml_file_under_the_name_given_and_no_zip(self):
        """the files are named as asked (.yaml added), else after their things; every one is a resource file with its
        items inline, a database too; nothing else is written: no zip, no pack.yaml"""
        from dmt.file.file_pack import pack_from_bytes, pack_hash
        out = self.call('pack/export', entryList=self.entry_list(**{self.plan: 'the plan', 'c1': 'source-legacy.yaml'}), isYaml=True, path=self.folder(), name='not used')
        folder = os.path.realpath(self.folder())
        self.assertEqual((out['isYaml'], out['path'], out['entryCount'], out['overwrittenList']), (True, folder, 3, []))
        self.assertNotIn('manifest', out)
        self.assertNotIn('integrity', out)
        self.assertEqual([(one['kind'], one['id'], one['fileName']) for one in out['fileList']],
                         [('check-plan', self.plan, 'the plan.yaml'), ('database', 'd1', 'Legacy.yaml'), ('connection', 'c1', 'source-legacy.yaml')])
        self.assertEqual(sorted(os.listdir(folder)), ['Legacy.yaml', 'source-legacy.yaml', 'the plan.yaml'])
        self.assertEqual(os.listdir(self.root + '/export') if os.path.isdir(self.root + '/export') else [], [], 'nothing for a browser to download either')
        for one in out['fileList']:
            data = self.read(one['path'])
            self.assertEqual((one['path'], one['size']), (os.path.join(folder, one['fileName']), len(data)))
            self.assertFalse(is_pack(data))
            self.assertNotEqual(data[:2], b'PK', 'no zip, whatever the kind')
            resource, container = pack_from_bytes(data, one['fileName'])
            self.assertEqual((container, resource['format'], resource['kind'], resource['key']), ('yaml', 'dmt.resource/1', one['kind'], one['id']))
            # what an entry of a pack holds: the resource as it is here
            self.assertEqual(pack_hash(resource), pack_hash(pack_build(self.project, one['id'])))
        self.assertEqual([one['name'] for one in out['missingList']], ['Cloud'], 'what the plan names and was not written is said')

    def test_each_file_is_read_again_alone(self):
        """a file written so is inspected and imported as a pack of one, and opened as External"""
        out = self.call('pack/export', entryList=self.entry_list(), isYaml=True, path=self.folder())
        other = self.other()
        for one in out['fileList']:
            with self.subTest(kind=one['kind']):
                seen = self.call('pack/inspect', path=one['path'])
                self.assertEqual((seen['isResourceFile'], seen['integrity']['isLocked']), (True, False))
                self.assertEqual([(each['kind'], each['key'], each['state']) for each in seen['entryList']], [(one['kind'], one['id'], 'same')])
                self.assertIn('a resource file on its own', seen['noteList'][0])
                made = self.call('pack/import', root=other, path=one['path'])
                self.assertEqual([(each['kind'], each['id'], each['state']) for each in made['importedList']], [(one['kind'], one['id'], 'added')])
        plan_path = out['fileList'][0]['path']
        self.call('check/plan/remove', id=self.plan)
        opened = self.call('file/open', path=plan_path, tool='check')
        self.assertEqual((opened['format'], opened['isResourceFile'], opened['key']), ('resource-file', True, self.plan))

    def test_a_name_given_goes_into_the_file_and_names_follow_it(self):
        """the name given for the export is the name the file says (as an entry of a pack does), and the file not
        named is named after it; two things of one name get a number"""
        entry_list = [{'type': 'resource', 'kind': 'database', 'id': 'd1', 'name': 'Legacy: as read'}, {'type': 'resource', 'kind': 'database', 'id': 'd2', 'name': 'Legacy: as read'},
                      {'type': 'resource', 'kind': 'connection', 'id': 'c1', 'name': 'CON'}]
        out = self.call('pack/export', entryList=entry_list, isYaml=True, path=self.folder())
        self.assertEqual([one['fileName'] for one in out['fileList']], ['Legacy- as read.yaml', 'Legacy- as read (2).yaml', 'connection-c1.yaml'])
        self.assertEqual(yaml_parse(self.read(out['fileList'][0]['path']).decode('utf-8'))['name'], 'Legacy: as read')
        self.assertEqual(DatabaseStore(self.project).get('d1')['name'], 'Legacy', 'the workspace keeps its own')

    def test_a_name_no_file_has_or_given_twice_is_refused_and_nothing_written(self):
        for name, file_name_by, said in [('forbidden', {'c1': 'a/b'}, 'cannot contain'), ('reserved', {'c1': 'nul.yaml'}, 'reserved Windows name'), ('empty', {'c1': '  '}, None),
                                         ('twice', {'c1': 'Same.yaml', 'd1': 'same'}, 'two things would be written as Same.yaml')]:
            with self.subTest(name):
                if said is None:
                    # a name left empty is one not given: the file is named after its thing
                    out = self.call('pack/export', entryList=self.entry_list(**file_name_by), isYaml=True, path=self.folder('empty'))
                    self.assertEqual(out['fileList'][2]['fileName'], 'Legacy account.yaml')
                    continue
                self.assertIn(said, self.refused('pack/export', entryList=self.entry_list(**file_name_by), isYaml=True, path=self.folder(name)))
                self.assertFalse(os.path.exists(self.folder(name)))

    def test_a_file_there_already_is_never_written_over_unless_asked(self):
        """refused with the names and nothing written; asked, written over, saying which, nothing kept beside"""
        folder = self.folder()
        os.makedirs(folder)
        with open(os.path.join(folder, 'Legacy.yaml'), 'wb') as stream:
            stream.write(b'mine: kept\n')
        said = self.refused('pack/export', entryList=self.entry_list(), isYaml=True, path=folder)
        self.assertIn('holds Legacy.yaml already: nothing was written', said)
        self.assertEqual((os.listdir(folder), self.read(os.path.join(folder, 'Legacy.yaml'))), (['Legacy.yaml'], b'mine: kept\n'))
        out = self.call('pack/export', entryList=self.entry_list(), isYaml=True, path=folder, isOverwrite=True)
        self.assertEqual(out['overwrittenList'], ['Legacy.yaml'])
        self.assertEqual(sorted(os.listdir(folder)), ['Legacy account.yaml', 'Legacy against Cloud.yaml', 'Legacy.yaml'], 'no -back file: the folder is read whole by what takes it')
        self.assertIn(b'dmt.resource/1', self.read(os.path.join(folder, 'Legacy.yaml')))
        # a folder of that name, a file where the folder should be, a file open here as External
        os.makedirs(os.path.join(folder, 'taken.yaml'))
        self.assertIn('is a folder', self.refused('pack/export', entryList=self.entry_list(c1='taken'), isYaml=True, path=folder, isOverwrite=True))
        self.assertIn('is a file', self.refused('pack/export', entryList=self.entry_list(), isYaml=True, path=os.path.join(folder, 'Legacy.yaml')))
        self.call('check/plan/remove', id=self.plan)
        self.call('file/open', path=os.path.join(folder, 'Legacy against Cloud.yaml'), tool='check')
        self.assertIn('is open here', self.refused('pack/export', entryList=[{'type': 'resource', 'kind': 'connection', 'id': 'c1', 'fileName': 'Legacy against Cloud'}], isYaml=True, path=folder, isOverwrite=True))

    def test_what_the_mode_does_not_take(self):
        """no folder (a browser has none), a lock (of a pack alone), nothing chosen: refused in words"""
        self.assertIn('written into a folder', self.refused('pack/export', entryList=self.entry_list(), isYaml=True))
        self.assertIn('written into a folder', self.refused('pack/export', entryList=self.entry_list(), isYaml=True, fileName='x.zip'))
        self.assertIn('YAML files are not locked', self.refused('pack/export', entryList=self.entry_list(), isYaml=True, isLocked=True, path=self.folder()))
        self.assertIn('at least one thing', self.refused('pack/export', entryList=[], isYaml=True, path=self.folder()))
        self.assertFalse(os.path.exists(self.folder()))

    def test_the_secrets_of_a_connection_go_with_it_when_said(self):
        """the rule of a pack: with them unless the call says no; restored where the file is imported"""
        from dmt.core.project import Project
        ConnectionStore(Project(self.root)).secret_set('c1', {'password': 'pw-1'})
        entry = [{'type': 'resource', 'kind': 'connection', 'id': 'c1'}]
        with_them = self.call('pack/export', entryList=entry, isYaml=True, path=self.folder('with'))['fileList'][0]['path']
        without = self.call('pack/export', entryList=entry, isYaml=True, includeSecret=False, path=self.folder('without'))['fileList'][0]['path']
        self.assertEqual(yaml_parse(self.read(with_them).decode('utf-8'))['secret'], {'password': 'pw-1'})
        self.assertNotIn(b'pw-1', self.read(without))
        other = self.other()
        made = self.call('pack/import', other, path=with_them)['importedList'][0]
        self.assertEqual(ConnectionStore(Project(other)).secret_read(made['id']), {'password': 'pw-1'})
