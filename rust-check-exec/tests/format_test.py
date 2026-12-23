"""The input format as the Migration check execution tool reads it, held against the format itself
(doc/chk_impl_exec_tool.md#tests).

The format `dmt.check-input/1` is declared in one module, backend/dmt/check_input/input_format.py. This
tool reads the same files in Rust (rust-common/check/src/format.rs) and keeps the lists of the format a second
time. They must say the same: a value added to the format that this tool does not read yet (a way of
comparing, an operator of a step, a condition) fails here, and is decided: read it, or say so.

A locked pack is checked by both the same (doc/dmt_impl_pack.md#the-check): packs written by the
Migration check's own container (backend/dmt/pack/pack_container.py), locked and then changed each way,
are checked by it and by this tool (chkexec pack-check, rust-common/pack/src/lib.rs), and must be said the same:
locked or not, intact or not, the hash of the pack, each problem in the same words.

    python3 tests/format_test.py [--chkexec PATH]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_DIR = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(TOOL_DIR), 'backend'))

from dmt.check_input import input_format as F  # noqa: E402
from dmt.pack.pack_container import pack_integrity, pack_zip_write  # noqa: E402


def _zip_entries(data: bytes) -> list:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return [(info.filename, archive.read(info.filename)) for info in archive.infolist()]


def _zip_of(entry_list: list) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in entry_list:
            archive.writestr(name, data)
    return stream.getvalue()


def _changed(data: bytes, change) -> bytes:
    """a pack written again with its entries changed by change([(name, bytes)]) -> [(name, bytes)]"""
    return _zip_of(change(_zip_entries(data)))


def _pack_case_list() -> list:
    """(what, bytes) of packs the Migration check writes, locked and changed each way"""
    manifest = {'format': 'dmt.pack/1', 'name': 'format test', 'description': '', 'written': {'time': '2026-12-13T10:02:11.000+09:00', 'by': 'format_test.py', 'version': '0'},
                'entryList': [{'type': 'input', 'kind': 'versioned-plan', 'id': 'p1', 'name': 'P', 'file': 'versioned-plan/p1.yaml'}]}
    # paths ordered by their bytes: B < a/z < b < versioned-plan < é
    file_list = [('versioned-plan/p1.yaml', b'kind: versioned-plan\nid: p1\n'), ('resource/connection/c1.yaml', 'format: dmt.resource/1\nname: 接続\n'.encode('utf-8')),
                 ('b.yaml', b'b: 1\n'), ('B.yaml', b'B: 1\n'), ('a/z.yaml', b'z: 1\n'), ('é.yaml', b'e: 1\n')]
    unlocked = pack_zip_write(manifest, file_list)
    locked = pack_zip_write(manifest, file_list, is_locked=True)
    lock_text = dict(_zip_entries(locked))['lock.yaml'].decode('utf-8')
    said_hash = next(line.split(':', 1)[1].strip() for line in lock_text.splitlines() if line.startswith('packHash:'))
    # pack.yaml without its lines saying it is locked (lock: and what is indented under it)
    manifest_line_list, is_lock = [], False
    for line in dict(_zip_entries(locked))['pack.yaml'].decode('utf-8').splitlines(keepends=True):
        is_lock = line.startswith('lock:') or (is_lock and line.startswith(' '))
        if not is_lock:
            manifest_line_list.append(line)
    unlocked_manifest = ''.join(manifest_line_list)
    return [
        ('unlocked', unlocked),
        ('unlocked, with a folder', _changed(unlocked, lambda entries: [('versioned-plan/', b''), *entries])),
        ('locked, intact', locked),
        ('locked, a file changed', _changed(locked, lambda entries: [(name, b'kind: versioned-plan\nid: p1\nname: other\n' if name == 'versioned-plan/p1.yaml' else data) for name, data in entries])),
        ('locked, a file added', _changed(locked, lambda entries: [*entries, ('x.yaml', b'x: 1\n')])),
        ('locked, a file taken out', _changed(locked, lambda entries: [(name, data) for name, data in entries if name != 'b.yaml'])),
        ('locked, lock.yaml gone', _changed(locked, lambda entries: [(name, data) for name, data in entries if name != 'lock.yaml'])),
        ('locked, pack.yaml no longer locked', _changed(locked, lambda entries: [(name, unlocked_manifest.encode('utf-8') if name == 'pack.yaml' else data) for name, data in entries])),
        ('locked, its hash edited', _changed(locked, lambda entries: [(name, lock_text.replace(said_hash, 'a' * 63 + 'b').encode('utf-8') if name == 'lock.yaml' else data) for name, data in entries])),
        ('locked, lock.yaml unreadable', _changed(locked, lambda entries: [(name, b'format: dmt.pack-lock/9\n' if name == 'lock.yaml' else data) for name, data in entries])),
        ('locked, everything at once', _changed(locked, lambda entries: [*[(name, b'changed\n' if name == 'a/z.yaml' else data) for name, data in entries if name != 'B.yaml'], ('new.yaml', b'n: 1\n')])),
    ]


def pack_lock_check(chkexec: str) -> list:
    """the packs whose check differs: [what], each said"""
    differ = []
    with tempfile.TemporaryDirectory() as folder:
        for index, (what, data) in enumerate(_pack_case_list()):
            path = os.path.join(folder, f'pack-{index}.zip')
            with open(path, 'wb') as stream:
                stream.write(data)
            done = subprocess.run([chkexec, 'pack-check', path], capture_output=True, text=True)
            if done.returncode not in (0, 1):
                differ.append(what)
                print(f'pack ({what}): chkexec pack-check refused it: {done.stderr.strip()}')
                continue
            ours = json.loads(done.stdout)
            theirs = pack_integrity(data)
            if ours != theirs:
                differ.append(what)
                print(f'pack ({what}):\n  the Migration check : {theirs}\n  this tool           : {ours}')
            elif done.returncode != (1 if theirs['isLocked'] and not theirs['isIntact'] else 0):
                differ.append(what)
                print(f'pack ({what}): chkexec pack-check ended with {done.returncode}')
    return differ


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--chkexec', default=os.path.join(os.path.dirname(TOOL_DIR), 'target', 'debug', 'chkexec'))
    args = parser.parse_args()
    answer = json.loads(subprocess.run([args.chkexec, 'call', 'format/list'], capture_output=True, text=True, check=True).stdout)
    ours = answer['data']
    theirs = {
        'format': F.FORMAT, 'kindList': F.KIND_LIST, 'checkList': F.CHECK_LIST, 'identifyByList': F.IDENTIFY_BY_LIST, 'compareList': F.COMPARE_LIST,
        'lookupByList': F.LOOKUP_BY_LIST, 'choiceByList': F.CHOICE_BY_LIST, 'onMissingList': F.ON_MISSING_LIST, 'filterOpList': F.FILTER_OP_LIST,
        'logicOpList': F.LOGIC_OP_LIST, 'logicDepthMax': F.LOGIC_DEPTH_MAX, 'stepParamByOp': F.STEP_PARAM_BY_OP,
        'planOptionLimit': {key: list(bound) for key, bound in F.PLAN_OPTION_LIMIT.items()},
        'tableFromKindList': F.TABLE_FROM_KIND_LIST, 'versionAliasMax': F.VERSION_ALIAS_MAX,
    }
    differ = [key for key in theirs if ours.get(key) != theirs[key]]
    for key in differ:
        print(f'{key}:\n  the format : {theirs[key]}\n  this tool  : {ours.get(key)}')
    print('PASSED: the lists of the format are the same in both' if not differ else f'FAILED: {len(differ)} lists differ')
    # the placeholders of a folder of results: what the app lets a person write is what this tool fills in
    from dmt.check.check_run_folder import PLACEHOLDER_BY, PLACEHOLDER_NUMBER
    placeholder = json.loads(subprocess.run([args.chkexec, 'call', 'placeholder/list'], capture_output=True, text=True, check=True).stdout)['data']
    said = {'plan': list(PLACEHOLDER_BY['plan']), 'action': list(PLACEHOLDER_BY['action']), 'number': sorted(PLACEHOLDER_NUMBER)}
    if placeholder != said:
        differ.append('placeholder')
        print(f'placeholders:\n  the app    : {said}\n  this tool  : {placeholder}')
    print('PASSED: the placeholders of a folder of results are the same in both' if placeholder == said else 'FAILED: the placeholders differ')
    pack_differ = pack_lock_check(args.chkexec)
    case_count = len(_pack_case_list())
    print(f'PASSED: {case_count} packs, locked and changed each way, are checked the same by both' if not pack_differ else f'FAILED: {len(pack_differ)} of {case_count} packs are checked differently')
    return 1 if differ or pack_differ else 0


if __name__ == '__main__':
    sys.exit(main())
