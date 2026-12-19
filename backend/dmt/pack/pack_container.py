"""The container of a pack (doc/dmt_impl_pack.md#the-layout): a zip holding pack.yaml and an entry per
thing, and, locked, lock.yaml: the hash of every other file (doc/dmt_impl_pack.md#a-locked-pack).
Nothing here knows what an entry holds.

    pack_zip_write(manifest, file_list, is_locked, header)   the bytes of a pack (locked: lock written into
                                        pack.yaml, every file hashed, lock.yaml last)
    zip_file_list(data)                 [(path, bytes)] of a zip, its folders left out
    manifest_of(data)                   what pack.yaml says, its format checked: { manifest, isLegacy }
    pack_integrity(data)                { isLocked, isIntact, packHash, packHashLocked, lockTime, problemList }
    pack_lock(data)                     the pack locked (refused when it is already)
    pack_unlocked_copy(data)            the same entries, unlocked, saying what it was copied from

**The hash of a pack** is sha-256 of the lines "{sha256}  {path}\\n" of its files (lock.yaml left out),
ordered by path: what `sha256sum` prints of them, hashed. The Migration check execution tool works it
out the same (rust-common/pack/src/lib.rs).

**The container is shared with the other apps** (@react-doc-apps/AGENTS.md#the-shared-modules-of-the-backends): it
imports nothing else of dmt, and what differs between them (the format a pack says it is, who writes it, the words
above its manifest) is one value, a PackForm, given as `form`; without one it is db-migration-tool's, DMT_FORM.
"""
from __future__ import annotations

import hashlib
import io
import zipfile
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from dmt import __version__
from dmt.core.error import invalid
from dmt.util.fileio import yaml_dump, yaml_parse
from dmt.util.ids import time_now

PACK_FORMAT_PREFIX = 'dmt.pack/'
PACK_FORMAT_NUMBER = 1
PACK_FORMAT = f'{PACK_FORMAT_PREFIX}{PACK_FORMAT_NUMBER}'
# a pack written before every tool wrote one: the same layout (doc/dmt_impl_pack.md#files-of-earlier-versions)
LEGACY_PREFIX_LIST = ['dmt.check-input-pack/']
MANIFEST_NAME = 'pack.yaml'
LOCK_NAME = 'lock.yaml'
LOCK_FORMAT = 'dmt.pack-lock/1'
ALGORITHM = 'sha-256'
EXTENSION = '.zip'
MIME = 'application/zip'
ENTRY_COUNT_MAX = 20000
MANIFEST_SIZE_MAX = 32 * 1024 * 1024
HEADER = ('A pack of db-migration-tool (doc/dmt_impl_pack.md): what was chosen, each thing a file beside this one,\n'
          'listed under entryList in the order it was put. Import it, or open it, in the app.')
LOCK_HEADER = ('The hash of every file of this pack, written when it was locked: a tool reading the pack checks them,\n'
               'and says when one does not hold. packHash is sha-256 of the lines "{sha256}  {path}" of fileList.')


class PackForm(NamedTuple):
    """what a pack of one app says it is"""
    prefix: str                  # of its format: {prefix}{number}
    number: int                  # the latest this version writes and reads
    lock_format: str
    by: str                      # the app writing it
    version: str
    header: str                  # the words above pack.yaml
    lock_header: str
    legacy_prefix_list: Tuple[str, ...] = ()   # formats of before packs, of the same layout, read and never written

    @property
    def format(self) -> str:
        return f'{self.prefix}{self.number}'


DMT_FORM = PackForm(PACK_FORMAT_PREFIX, PACK_FORMAT_NUMBER, LOCK_FORMAT, 'db-migration-tool', __version__, HEADER, LOCK_HEADER, tuple(LEGACY_PREFIX_LIST))


def pack_path_of(path: str) -> str:
    """the path a pack is written to: a zip, whatever was asked (plan.yaml -> plan.zip, plan -> plan.zip)"""
    import os
    target = os.path.realpath(os.path.expanduser(str(path)))
    stem, ext = os.path.splitext(target)
    if ext.lower() == EXTENSION:
        return target
    return f'{stem if ext.lower() in (".yaml", ".yml", ".json") else target}{EXTENSION}'


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _comment(text: str) -> str:
    return ''.join(f'# {line}\n' for line in text.splitlines()) if text else ''


def pack_hash_of(file_list: List[dict]) -> str:
    """the hash of a pack from its files ([{ path, sha256 }]), whatever order they come in"""
    lines = ''.join(f'{one["sha256"]}  {one["path"]}\n' for one in sorted(file_list, key=lambda one: one['path'].encode('utf-8')))
    return sha256_hex(lines.encode('utf-8'))


def _hash_list(entry_list: List[Tuple[str, bytes]]) -> List[dict]:
    return sorted(({'path': name, 'size': len(data), 'sha256': sha256_hex(data)} for name, data in entry_list), key=lambda one: one['path'].encode('utf-8'))


def _lock_text(entry_list: List[Tuple[str, bytes]], form: PackForm) -> str:
    file_list = _hash_list(entry_list)
    return _comment(form.lock_header) + yaml_dump({'format': form.lock_format, 'algorithm': ALGORITHM, 'fileList': file_list, 'packHash': pack_hash_of(file_list)})


def _zip_bytes(entry_list: List[Tuple[str, bytes]]) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in entry_list:
            archive.writestr(name, data)
    return stream.getvalue()


def _written_mark(form: PackForm) -> dict:
    return {'time': time_now(), 'by': form.by, 'version': form.version}


def pack_zip_write(manifest: dict, file_list: List[Tuple[str, bytes]], is_locked: bool = False, header: Optional[str] = None, form: PackForm = DMT_FORM) -> bytes:
    """the bytes of a pack: its manifest as pack.yaml (format, name, description, written, entryList, …),
    then its files as given ([(path in the zip, bytes)]). Locked: lock said in pack.yaml, then every file
    hashed into lock.yaml, written last"""
    said = {key: value for key, value in manifest.items() if key != 'lock'}
    said['format'] = said.get('format') or form.format
    if is_locked:
        said['lock'] = _written_mark(form)
    entry_list = [(MANIFEST_NAME, (_comment(form.header if header is None else header) + yaml_dump(said)).encode('utf-8')), *[(name, data) for name, data in file_list if name not in (MANIFEST_NAME, LOCK_NAME)]]
    if is_locked:
        entry_list.append((LOCK_NAME, _lock_text(entry_list, form).encode('utf-8')))
    return _zip_bytes(entry_list)


def zip_file_list(data: bytes, what: str = 'the file') -> List[Tuple[str, bytes]]:
    """the files of a zip ([(path, bytes)], in the order they lie), its folders left out; refused when it
    is no zip, or names a place outside itself"""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        raise invalid(f'{what} is no pack: a pack is a zip')
    out = []
    with archive:
        info_list = archive.infolist()
        if len(info_list) > ENTRY_COUNT_MAX:
            raise invalid(f'{what} holds more than {ENTRY_COUNT_MAX} entries')
        for info in info_list:
            name = info.filename
            if name.endswith('/'):
                continue
            if name.startswith('/') or '..' in name.split('/') or '\\' in name or ':' in name:
                raise invalid(f'{what} names a file outside itself ({name}): it is not read')
            out.append((name, archive.read(name)))
    return out


def is_pack(data: bytes) -> bool:
    """whether bytes are a pack: a zip holding pack.yaml (a resource file in a zip holds resource.yaml)"""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return MANIFEST_NAME in archive.namelist()
    except Exception:
        return False


def format_check(manifest: Any, what: str = 'the pack', form: PackForm = DMT_FORM) -> dict:
    """what pack.yaml says, its format checked: { manifest, isLegacy }. Refused: no manifest, another format,
    or a later one than this version reads"""
    if not isinstance(manifest, dict):
        raise invalid(f'{what}: {MANIFEST_NAME} holds no manifest')
    said = str(manifest.get('format') or '')
    for prefix in [form.prefix, *form.legacy_prefix_list]:
        if not said.startswith(prefix):
            continue
        try:
            number = int(said[len(prefix):])
        except ValueError:
            break
        if prefix == form.prefix and number > form.number:
            raise invalid(f'{what} is written in the format {said}, which this version of the tool does not read yet (it reads up to {form.format}): update the tool')
        if prefix != form.prefix and number > 1:
            raise invalid(f'{what} is written in the format {said}, which this version of the tool does not read')
        return {'manifest': manifest, 'isLegacy': prefix != form.prefix}
    raise invalid(f'{what}: {MANIFEST_NAME} says the format {said or "nothing"}, not {form.format}')


def _manifest_read(file_by: Dict[str, bytes], what: str) -> Any:
    data = file_by.get(MANIFEST_NAME)
    if data is None:
        raise invalid(f'{what} is no pack: it holds no {MANIFEST_NAME}')
    if len(data) > MANIFEST_SIZE_MAX:
        raise invalid(f'{what}: {MANIFEST_NAME} is larger than a manifest may be')
    try:
        return yaml_parse(data.decode('utf-8-sig'))
    except Exception as error:
        raise invalid(f'{what}: {MANIFEST_NAME} does not read: {error}')


def manifest_of(data: bytes, what: str = 'the pack', form: PackForm = DMT_FORM) -> dict:
    """what a pack says of itself, checked: { manifest, isLegacy }"""
    return format_check(_manifest_read(dict(zip_file_list(data, what)), what), what, form)


# ---------- locked

def _integrity_of(file_list: List[Tuple[str, bytes]], manifest: Any, form: PackForm) -> dict:
    by = {name: data for name, data in file_list}
    hashed = _hash_list([(name, data) for name, data in file_list if name != LOCK_NAME])
    pack_hash = pack_hash_of(hashed)
    said_lock = manifest.get('lock') if isinstance(manifest, dict) else None
    is_locked = isinstance(said_lock, dict) or bool(said_lock) or LOCK_NAME in by
    if not is_locked:
        return {'isLocked': False, 'packHash': pack_hash}
    problem_list: List[str] = []
    lock: Any = None
    if LOCK_NAME not in by:
        problem_list.append(f'its list of hashes ({LOCK_NAME}) is gone')
    else:
        try:
            lock = yaml_parse(by[LOCK_NAME].decode('utf-8-sig'))
        except Exception:
            lock = None
        if not isinstance(lock, dict) or lock.get('format') != form.lock_format or lock.get('algorithm') != ALGORITHM or not isinstance(lock.get('fileList'), list):
            problem_list.append(f'its list of hashes ({LOCK_NAME}) does not read as {form.lock_format} of {ALGORITHM}')
            lock = None
    if not isinstance(said_lock, dict):
        problem_list.append(f'{MANIFEST_NAME} no longer says it is locked')
    listed: List[dict] = []
    if lock is not None:
        now_by = {one['path']: one for one in hashed}
        for one in lock['fileList']:
            path = str((one or {}).get('path') or '') if isinstance(one, dict) else ''
            if not path:
                problem_list.append(f'{LOCK_NAME} lists a file without its path')
                continue
            listed.append({'path': path, 'sha256': str(one.get('sha256') or '')})
            now = now_by.get(path)
            if now is None:
                problem_list.append(f'{path} was taken out')
            elif now['sha256'] != str(one.get('sha256') or '') or now['size'] != one.get('size'):
                problem_list.append(f'{path} was changed')
        listed_set = {one['path'] for one in listed}
        for one in hashed:
            if one['path'] not in listed_set:
                problem_list.append(f'{one["path"]} was added')
        if pack_hash_of(listed) != str(lock.get('packHash') or ''):
            problem_list.append(f'the hash of the pack in {LOCK_NAME} is not that of its list')
    return {'isLocked': True, 'isIntact': not problem_list, 'packHash': pack_hash, 'packHashLocked': str((lock or {}).get('packHash') or '') or None,
            'lockTime': (said_lock or {}).get('time') if isinstance(said_lock, dict) else None, 'problemList': problem_list}


def pack_integrity(data: bytes, what: str = 'the pack', form: PackForm = DMT_FORM) -> dict:
    """{ isLocked, packHash } of an unlocked pack; of a locked one also isIntact, packHashLocked, lockTime
    and problemList, each failure in words (doc/dmt_impl_pack.md#the-check)"""
    file_list = zip_file_list(data, what)
    try:
        manifest = _manifest_read(dict(file_list), what)
    except Exception:
        manifest = None
    return _integrity_of(file_list, manifest, form)


def pack_lock(data: bytes, what: str = 'the pack', form: PackForm = DMT_FORM) -> bytes:
    """an unlocked pack locked: lock said in pack.yaml (its text kept above it), every file hashed into lock.yaml"""
    file_list = zip_file_list(data, what)
    manifest = format_check(_manifest_read(dict(file_list), what), what, form)['manifest']
    if manifest.get('lock') or any(name == LOCK_NAME for name, _ in file_list):
        raise invalid(f'{what} is locked already: a locked pack is never changed, and never locked again')
    head = dict(file_list)[MANIFEST_NAME].decode('utf-8-sig')
    text = head.rstrip('\n') + '\n' + yaml_dump({'lock': _written_mark(form)})
    entry_list = [(MANIFEST_NAME, text.encode('utf-8')), *[(name, one) for name, one in file_list if name != MANIFEST_NAME]]
    entry_list.append((LOCK_NAME, _lock_text(entry_list, form).encode('utf-8')))
    return _zip_bytes(entry_list)


def pack_unlocked_copy(data: bytes, what: str = 'the pack', form: PackForm = DMT_FORM) -> Tuple[bytes, dict]:
    """an unlocked copy of a locked pack: its entries byte for byte, pack.yaml without lock and saying what it
    was copied from (copiedFrom: { packHash, name, lockTime, isIntact }), no lock.yaml. (bytes, integrity of
    the pack copied)"""
    file_list = zip_file_list(data, what)
    manifest = format_check(_manifest_read(dict(file_list), what), what, form)['manifest']
    integrity = _integrity_of(file_list, manifest, form)
    if not integrity['isLocked']:
        raise invalid(f'{what} is not locked: it is changed where it lies, and needs no unlocked copy')
    said = {key: value for key, value in manifest.items() if key not in ('lock', 'copiedFrom')}
    said['written'] = _written_mark(form)
    said['copiedFrom'] = {'packHash': integrity['packHashLocked'] or integrity['packHash'], 'name': str(manifest.get('name') or ''), 'lockTime': integrity.get('lockTime'),
                          **({} if integrity['isIntact'] else {'isIntact': False})}
    out = pack_zip_write(said, [(name, one) for name, one in file_list if name not in (MANIFEST_NAME, LOCK_NAME)], is_locked=False, form=form)
    return out, integrity
