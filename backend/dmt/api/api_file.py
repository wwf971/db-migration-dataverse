"""The apis of packs opened as External (doc/dmt_impl_file.md#external): the resources of a pack worked on where
the file is, the file staying the truth. Writing and reading packs otherwise: api_pack.py (pack/*).

    file/kind/list                  the kinds of resource a pack may hold, the tools taking each
    file/open, file/list, file/get  a pack opened as External; those open; one of them
    file/save, file/lock, file/discard, file/close
"""
from __future__ import annotations

from typing import List, Optional

from dmt.api.registry import api
from dmt.file.file_external import file_close, file_discard, file_list, file_lock, file_open, file_save, file_state
from dmt.file.file_kind import TOOL_LABEL, TOOL_LIST, kind_list


@api('file/kind/list', 'the kinds of resource a pack may hold, the tools taking each', is_project=False)
def kind_list_api(ctx) -> dict:
    return {'kindList': kind_list(), 'toolList': [{'id': one, 'label': TOOL_LABEL[one]} for one in TOOL_LIST]}


@api('file/open', 'a pack opened as External: its resources worked on where the file is, the file staying the truth (changes in {name}-temp until saved); a locked pack read only. toolList (or tool): the tools asking, refusing a kind none of them shows')
def open_file(ctx, path: str, tool: Optional[str] = None, toolList: Optional[List[str]] = None) -> dict:
    return file_open(ctx.project, path, tool or '', toolList)


@api('file/list', 'the files opened as External here, each with whether it has changes not saved and whether it changed on the disk')
def list_file(ctx) -> dict:
    return {'fileList': file_list(ctx.project)}


@api('file/get', 'the file a resource opened as External lies in')
def get_file(ctx, key: str) -> dict:
    return file_state(ctx.project, key)


@api('file/save', 'the pack of a resource opened as External written (the file before kept as {name}-back); path: Save As (of a locked pack: an unlocked copy), the resources following that file')
def save_file(ctx, key: str, path: Optional[str] = None, container: Optional[str] = None, isOverwrite: bool = False) -> dict:
    return file_save(ctx.project, key, path=path, container=container, is_overwrite=bool(isOverwrite))


@api('file/lock', 'the pack of a resource opened as External locked where it lies (what is not saved saved first): the hash of every file kept in it; read only from then on, never unlocked')
def lock_file(ctx, key: str) -> dict:
    return file_lock(ctx.project, key)


@api('file/discard', 'what is not saved of a file opened as External thrown away: its resource read again from the file')
def discard_file(ctx, key: str) -> dict:
    return file_discard(ctx.project, key)


@api('file/close', 'a file opened as External forgotten here; with changes not saved, refused unless isDiscarded')
def close_file(ctx, key: str, isDiscarded: bool = False) -> dict:
    return file_close(ctx.project, key, is_discarded=bool(isDiscarded))
