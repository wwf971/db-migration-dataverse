"""A pack written into the workspace (doc/dmt_impl_file.md#importing): imported as a copy into a data
folder, or materialized into the data folder of a file opened as External (file_external.py).

**Its key is kept when it is free** in the workspace (no item is it, none lies under it), else it gets
a new id, and every place of its items naming the old one names the new one (pack_rekey). What it names
outside itself is written as it was: found here by its key, it is related; not found, it is what the
resource meets as an abnormality (a parameter bound to what is not here, a connection gone), processed
on its page, never an error of the import.

**The files it carries** (a check report holding the execution as it was: every row's outcome) are
written into the run folder of its key in its data folder (run/{folder}/{key}/), as they were.

**A part a kind of today keeps is loaded as an item of that kind** (doc/dmt_core_resource.md#what-was-there-before):
a file of a database written before the migration orders were a plugin's carries them as parts; each is loaded
into the plugin when the file is imported, saying the file, and never written under the database
(dmt/kind/kind_before.py). One that does not read is said (beforeList of the answer), never an error of the import.
A file opened as External is placed again each time it is read: there such a part is left out, and the file keeps
it until it is saved.

**The data folder of an import** is that of what it names (dmt/core/isolation.py folder_for): your data
when it names nothing here, or names your data; an example instance when it names only resources of
that instance (a file exported from an example, imported into the same workspace, joins it again).
"""
from __future__ import annotations

from typing import List, Optional

from dmt.core.error import conflict
from dmt.file.file_kind import draft_of, kind_declared, path_of
from dmt.file.file_pack import pack_file_place, pack_rekey
from dmt.util.ids import id_new


def key_is_free(project, key: str) -> bool:
    workspace = project.workspace
    return not workspace.has(key) and not any(one['key'].startswith(key + '.') for one in workspace.records())


def key_for(project, pack: dict) -> str:
    """the key a pack is written under here: its own when free, else a new id"""
    key = str(pack.get('key') or '')
    return key if key and key_is_free(project, key) else id_new()


def need_resolve(project, pack: dict) -> List[dict]:
    """what the pack names outside itself, each said found here or not (isFound), with the name it has
    here when found"""
    # each resource once: an item held under one (a reading a file of another version named) is of it
    by_key = {}
    for one in pack.get('needList') or []:
        key = str(one.get('key') or '')
        holder = key.split('.', 1)[0]
        if holder == pack.get('key'):
            continue
        if holder not in by_key or key == holder:
            by_key[holder] = {**one, 'key': holder, **({} if key == holder else {'name': (by_key.get(holder) or {}).get('name') or '', 'kind': ''})}
    out = []
    for one in by_key.values():
        record = project.workspace.record(str(one.get('key') or ''))
        out.append({**one, 'isFound': bool(record), **({'nameHere': record.get('name') or '', 'kindHere': record.get('kind') or '',
                                                         'partition': record.get('partition') or 'real'} if record else {})})
    return out


def secret_carried(pack: dict) -> dict:
    """the secrets a pack of a connection carries (doc/dmt_impl_pack.md#the-secrets-of-a-connection): those that
    are secrets and hold something; {} for none"""
    from dmt.core.resource import SECRET_KEY_LIST
    said = pack.get('secret')
    if not isinstance(said, dict):
        return {}
    return {key: value for key, value in said.items() if key in SECRET_KEY_LIST and value not in (None, '')}


def pack_place(project, pack: dict, folder: str, key: Optional[str] = None, is_before_loaded: bool = False) -> dict:
    """the items of a pack written into a data folder under key (key_for when not given), the main item
    first: { key, kind, name, path, folder }. Every write passes the rule of the data folders. is_before_loaded:
    a part a kind of today keeps is loaded as an item of it (an import); else it is left out (a file opened as
    External, placed again each time it is read)"""
    workspace = project.workspace
    kind = str(pack['kind'])
    kind_declared(kind)
    key = key or key_for(project, pack)
    if not key_is_free(project, key):
        raise conflict(f'the workspace has {key} already: a file is written under a key of its own')
    placed = pack_rekey(pack, key)
    draft = draft_of(kind)
    from dmt.kind.kind_before import before_load, before_of
    before_list = []
    for one in placed['itemList']:
        data = one.get('data')
        found = before_of(kind, one['part']) if one['part'] else None
        if found and not is_before_loaded:
            continue
        if found:
            # what a kind of today keeps: an item of it, saying this file
            said = {'file': {'name': placed.get('name') or key, 'kind': kind}, 'of': {'kind': kind, 'id': key, 'name': placed.get('name') or key}}
            out = before_load(project, found, one, said)
            before_list.append({'part': one['part'], 'kind': found['kind'], **({'item': out['item']['id'], 'name': out['item'].get('name') or ''} if out.get('item') else {'problem': out['problem']['message']})})
            continue
        if draft and one['part'] == draft and isinstance(data, dict):
            # a draft is made on the version read: here the head the main item has now
            data = {**data, 'base': workspace.version_head(key)}
        workspace.put(one['kind'], key + one['part'], data, partition=folder, lang=one.get('lang') or 'yaml', name=one.get('name') or '',
                      path_list=list(one.get('pathList') or []), note='read from a file')
    if kind == 'database':
        from dmt.schema.database_object import DatabaseObject
        DatabaseObject(project, key).summary_rebuild()
    if kind == 'connection':
        # the secrets a pack exported with them carries: kept where the secrets of this connection are
        secret = secret_carried(placed)
        if secret:
            from dmt.core.resource import ConnectionStore
            ConnectionStore(project).secret_set(key, secret)
    if placed.get('fileList'):
        # the run folder it carries, where the run folder of a resource of that key in that folder lies
        pack_file_place(placed, project.run_dir(folder, key))
    return {'key': key, 'kind': kind, 'name': placed.get('name') or key, 'path': path_of(kind, key), 'folder': folder, 'keyBefore': placed.get('keyBefore'),
            **({'beforeList': before_list} if before_list else {})}


def pack_rank_dropped(pack: dict) -> dict:
    """the pack without the rank of its main item: a copy has no place among the things of this workspace
    yet, so it comes unranked, after the ranked, whatever rank it had where it was written
    (doc/dmt_core.md#the-order-of-a-list)"""
    item_list = []
    for one in pack.get('itemList') or []:
        data = one.get('data')
        if one.get('part') == '' and isinstance(data, dict) and 'rank' in data:
            one = {**one, 'data': {key: value for key, value in data.items() if key != 'rank'}}
        item_list.append(one)
    return {**pack, 'itemList': item_list}


def pack_import(project, pack: dict) -> dict:
    """a copy of the pack in the workspace, in the data folder of what it names, unranked: { key, kind,
    name, path, folder, keyBefore?, needList }"""
    from dmt.core.isolation import folder_for
    pack = pack_rank_dropped(pack)
    need = need_resolve(project, pack)
    folder = folder_for(project, [('key', one['key']) for one in need if one['isFound']], f'the {kind_declared(pack["kind"])["label"].lower()} {pack.get("name") or ""}'.strip())
    if folder.startswith('external/'):
        folder = 'real'
    out = pack_place(project, pack, folder, is_before_loaded=True)
    return {**out, 'needList': need}
