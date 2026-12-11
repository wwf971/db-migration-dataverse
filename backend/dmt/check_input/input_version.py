"""A versioned migration check plan of Migration check input (doc/chk_impl_input.md#a-versioned-plan): a plan
that holds its history. **Its versions are kept by the general version system of the app**: the asset layer
of react-doc, as every resource of a workspace kept in versions is (an item of the workspace object of the
input workspace, a version of the item per version of the plan, with its note, its alias and its lock:
dmt/schema/frontend_object_write.py; react-doc main/doc_page_impl_asset.md#items).

    the item       {plan id}, kind input-versioned-plan, path /check-input/versioned-plan/{id}
    a version      its data { timeCreated, timeUpdated, plan: { name, description?, note?, source, target,
                   option?, actionList: [action whole], scope? } } (input_format.version_plan_check); of the
                   version system: its note (what a person said of it when it was kept), its alias, its lock

**The history is linear, and a version is changed only while it is the latest**: constraints of this
module, over a version system that allows more (another version made the head, a version saved into in
place, a history that branches):

    - every change is written into the latest version, which is the head: in place while it is open
    - Save as a new version keeps the latest as it is (its lock, with its note and its alias); the change
      after it makes the next version, from it (the version system makes a new version of a locked head)
    - every version but the latest is locked; the head never moves back; no version is removed

A history found otherwise (its head moved by another tool) is refused before anything is written, never
mended in silence. What a file of the format says of the plan (input_format.py, kind versioned-plan) is
built from the item (find), and an item is built from what a file says (write_whole): a pack carries the
history, and another input tool takes it in whole, or adds the versions it lacks.
"""
from __future__ import annotations

import copy
import os
from typing import Any, List, Optional

from dmt.check_input.input_format import FORMAT, KIND_VERSIONED_PLAN, id_check, inline_action_check, resource_check, version_alias_check, version_plan_check
from dmt.core.error import conflict, invalid, not_found
from dmt.util.fileio import yaml_read
from dmt.util.ids import id_new, time_now

KIND_ITEM = 'input-versioned-plan'
# what a version holds besides its plan
VERSION_KEY_LIST = ('timeCreated', 'timeUpdated', 'plan')
# the keys of the plan of a version a change may set (a patch of the latest version)
PLAN_KEY_LIST = ('name', 'description', 'note', 'source', 'target', 'option', 'actionList', 'scope')


def plan_path(pid: str) -> str:
    return f'/check-input/{KIND_VERSIONED_PLAN}/{pid}'


def plan_body_new(name: str) -> dict:
    """the plan of the first version of a plan just made: its name, its two sides not named yet, no action"""
    return {'name': name, 'source': {'name': ''}, 'target': {'name': ''}, 'actionList': []}


class VersionedPlanStore:
    """the versioned plans of the input workspace, each an item of its workspace object"""

    def __init__(self, project):
        self.project = project
        self.workspace = project.workspace

    # ---------- what there is
    def id_list(self) -> List[str]:
        return sorted(one['key'] for one in self.workspace.records(KIND_ITEM))

    def has(self, pid: str) -> bool:
        record = self.workspace.record(pid)
        return bool(record) and record.get('kind') == KIND_ITEM

    def folder_of(self, pid: str) -> str:
        return self.workspace.folder_of(pid)

    def _meta(self, pid: str) -> dict:
        folder = self.workspace.item_dir(pid)
        meta = yaml_read(os.path.join(folder, 'item.yaml'), {}) if folder else None
        if not isinstance(meta, dict):
            raise not_found(f'no migration check plan {pid}')
        return meta

    def version_record_list(self, pid: str) -> List[dict]:
        """its versions as the version system keeps them, the first first: [{ versionId, number, time, note,
        alias?, isLocked, isHead, isLatest }]"""
        meta = self._meta(pid)
        head = meta.get('versionIdHead')
        listed = meta.get('versionList') or []
        out = []
        for number, one in enumerate(listed, 1):
            out.append({'versionId': one.get('versionId'), 'number': number, 'time': one.get('time'), 'note': one.get('note') or '', 'isLocked': bool(one.get('isLocked')),
                        'isHead': one.get('versionId') == head, 'isLatest': number == len(listed), **({'alias': one['alias']} if one.get('alias') else {})})
        return out

    def version_id_of(self, pid: str, said: Any) -> str:
        """a version named by its number (3, '3', 'v3'), its alias or its id; none: the latest"""
        record_list = self.version_record_list(pid)
        text = str(said if said is not None else '').strip()
        if text in ('', 'head', 'latest'):
            return record_list[-1]['versionId']
        number = int(text[1:]) if text[:1] == 'v' and text[1:].isdigit() else int(text) if text.isdigit() else None
        found = next((one for one in record_list if (number is not None and one['number'] == number) or one['versionId'] == text or one.get('alias') == text), None)
        if not found:
            raise not_found(f'the plan has no version {said}: it has {len(record_list)}')
        return found['versionId']

    def version_data(self, pid: str, version_id: str) -> dict:
        data = self.workspace.data_of_version(pid, version_id)
        return data if isinstance(data, dict) else {}

    def find(self, pid: str) -> Optional[dict]:
        """the plan as a file of the format says it: { format, kind, id, name, …, versionList }; None when there
        is none; a history that is not read is answered with why (problem)"""
        if not self.has(pid):
            return None
        try:
            record_list = self.version_record_list(pid)
            version_list = []
            created = ''
            for one in record_list:
                data = self.version_data(pid, one['versionId'])
                created = created or str(data.get('timeCreated') or '')
                version_list.append({**({'time': data['timeUpdated']} if data.get('timeUpdated') else {}), **({'alias': one['alias']} if one.get('alias') else {}),
                                     **({'note': one['note']} if one['note'] else {}), **({'isLocked': True} if one['isLocked'] else {}), 'plan': data.get('plan') or {}})
            latest = version_list[-1]['time'] if version_list and version_list[-1].get('time') else ''
            said = {'format': FORMAT, 'kind': KIND_VERSIONED_PLAN, 'id': pid, 'name': '', **({'timeCreated': created} if created else {}),
                    **({'timeUpdated': latest} if latest else {}), 'versionList': version_list}
            return resource_check(said, KIND_VERSIONED_PLAN)
        except Exception as error:
            return {'format': FORMAT, 'kind': KIND_VERSIONED_PLAN, 'id': pid, 'name': (self.workspace.record(pid) or {}).get('name') or pid,
                    'problem': f'its history is not read: {getattr(error, "message", None) or error}'}

    # ---------- the constraints over the version system
    def _linear_check(self, pid: str) -> List[dict]:
        """the history as this tool keeps it: its head the latest version. Refused otherwise, with why; a
        version before the latest found open is locked again (it is never changed)"""
        record_list = self.version_record_list(pid)
        if not record_list[-1]['isHead']:
            head = next((one for one in record_list if one['isHead']), None)
            raise conflict(f'the history of this plan was changed outside Migration check input: version {head["number"] if head else "?"} was made the one read, '
                           f'and only the latest ({len(record_list)}) is ever changed here. Make the latest the head again (react-doc: check it out), then change the plan')
        for one in record_list[:-1]:
            if not one['isLocked']:
                self.workspace.version_lock_set(pid, one['versionId'], True)
        return record_list

    def _put(self, pid: str, data: dict, partition: Optional[str] = None) -> None:
        name = str((data.get('plan') or {}).get('name') or '')
        self.workspace.put(KIND_ITEM, pid, data, partition=partition, lang='yaml', name=name, path_list=[plan_path(pid)], note='', mode='in-place', is_note_exact=True)

    # ---------- writes
    def create(self, name: str, plan: Optional[dict] = None, partition: Optional[str] = None, pid: str = '') -> dict:
        """a plan made: its first version, open (changed by every change until it is kept)"""
        pid = id_check(pid or id_new(), 'the id of a plan')
        if self.has(pid):
            raise conflict(f'the input workspace has a plan {pid} already')
        body = version_plan_check({**(plan or plan_body_new(name)), 'name': name or (plan or {}).get('name') or ''})
        now = time_now()
        self._put(pid, {'timeCreated': now, 'timeUpdated': now, 'plan': body}, partition=partition)
        return self.find(pid)

    def latest(self, pid: str) -> dict:
        """the plan as its latest version holds it"""
        record_list = self.version_record_list(pid)
        return copy.deepcopy(self.version_data(pid, record_list[-1]['versionId']).get('plan') or {})

    def write_latest(self, pid: str, plan: dict) -> dict:
        """the plan changed: written into its latest version while it is open, else as the next version made
        from it. What it becomes is put in its form first, and refused whole when the format does not say it"""
        if not self.has(pid):
            raise not_found(f'no migration check plan {pid}')
        record_list = self._linear_check(pid)
        body = version_plan_check(plan)
        data = self.version_data(pid, record_list[-1]['versionId'])
        if body == version_plan_check(data.get('plan') or {}):
            return self.find(pid)
        self._put(pid, {'timeCreated': data.get('timeCreated') or time_now(), 'timeUpdated': time_now(), 'plan': body})
        return self.find(pid)

    def keep(self, pid: str, note: str = '', alias: Optional[str] = None) -> dict:
        """Save as a new version: the latest version kept as it is from now on, with what a person says of it
        (note) and a name for it (alias). The next change makes the version after it. Answers its record"""
        record_list = self._linear_check(pid)
        latest = record_list[-1]
        if latest['isLocked']:
            raise invalid(f'version {latest["number"]} is kept as it is already: the next change makes version {latest["number"] + 1}')
        if alias is not None:
            self.workspace.version_alias_set(pid, latest['versionId'], version_alias_check(alias) or None)
        self.workspace.version_lock_set(pid, latest['versionId'], True, note=str(note or '').strip())
        return next(one for one in self.version_record_list(pid) if one['versionId'] == latest['versionId'])

    def alias_set(self, pid: str, version: Any, alias: Optional[str]) -> dict:
        """the alias of a version given, changed or taken away ('' or None): it names, it changes nothing of
        the version, so a version kept as it is takes one too"""
        version_id = self.version_id_of(pid, version)
        self.workspace.version_alias_set(pid, version_id, version_alias_check(alias) if alias else None)
        return next(one for one in self.version_record_list(pid) if one['versionId'] == version_id)

    def write_whole(self, resource: dict, partition: Optional[str] = None) -> dict:
        """a versioned plan as a file of the format says it written here (taken from a pack, copied): a new
        item of its versions; one here whose history the file goes on from takes the versions it lacks
        (history_relation: continues); any other is made anew of the file's (replaced)"""
        checked = resource_check(resource, KIND_VERSIONED_PLAN)
        pid = checked['id']
        version_list = checked['versionList']
        start = 0
        if self.has(pid):
            here = self.find(pid)
            relation = history_relation(here, checked) if here and not here.get('problem') else 'differs'
            if relation in ('same', 'earlier'):
                self._names_set(pid, version_list[:len(here['versionList'])])
                return self.find(pid)
            if relation == 'continues':
                start = len(here['versionList'])
            else:
                partition = partition or self.folder_of(pid)
                self.workspace.remove(pid)
        created = str(checked.get('timeCreated') or time_now())
        for index in range(start, len(version_list)):
            one = version_list[index]
            if index > 0:
                record_list = self._linear_check(pid)
                before = version_list[index - 1]
                if not record_list[-1]['isLocked']:
                    self.workspace.version_lock_set(pid, record_list[-1]['versionId'], True, note=str(before.get('note') or ''))
            self._put(pid, {'timeCreated': created, 'timeUpdated': one.get('time') or time_now(), 'plan': one['plan']}, partition=partition if index == 0 else None)
        last = self.version_record_list(pid)[-1]
        said = version_list[-1]
        if said.get('isLocked') or said.get('note'):
            self.workspace.version_lock_set(pid, last['versionId'], bool(said.get('isLocked')), note=str(said.get('note') or ''))
        self._names_set(pid, version_list)
        return self.find(pid)

    def _names_set(self, pid: str, version_list: List[dict]) -> None:
        """the aliases a file gives its versions, each on its version (one another version had first given way)"""
        record_list = self.version_record_list(pid)
        wanted = {one['versionId']: str(version_list[index].get('alias') or '') for index, one in enumerate(record_list) if index < len(version_list)}
        for one in record_list:
            if one.get('alias') and one['versionId'] in wanted and wanted[one['versionId']] != one['alias']:
                self.workspace.version_alias_set(pid, one['versionId'], None)
        for version_id, alias in wanted.items():
            if alias:
                self.workspace.version_alias_set(pid, version_id, alias)

    def remove(self, pid: str) -> None:
        """the plan taken out with its history (the item marked deleted: its files stay, as the asset layer removes)"""
        if not self.has(pid):
            raise not_found(f'no migration check plan {pid}')
        self.workspace.remove(pid)


def history_relation(here: dict, there: dict) -> str:
    """what a history is to another of the same plan: same (every version alike), continues (there holds the
    versions here, then more), earlier (here holds there's, then more), differs. Versions are alike when the
    plans they hold are; aliases and notes are names, said of them"""
    a = [one.get('plan') for one in here.get('versionList') or []]
    b = [one.get('plan') for one in there.get('versionList') or []]
    common = min(len(a), len(b))
    if a[:common] != b[:common]:
        # the latest here may still be open: the same history when it is the version there being kept
        return 'differs'
    if len(a) == len(b):
        return 'same'
    return 'continues' if len(b) > len(a) else 'earlier'


def latest_view(resource: dict) -> dict:
    """a versioned plan as its page shows it: the envelope, then the plan of its latest version (name,
    sides, options, its actions whole, scopes)"""
    version_list = resource.get('versionList') or []
    body = copy.deepcopy(version_list[-1]['plan']) if version_list else {}
    out = {key: resource[key] for key in ('format', 'kind', 'id', 'name', 'description', 'note', 'timeCreated', 'timeUpdated', 'problem') if key in resource}
    out.update({key: value for key, value in body.items() if key not in ('name', 'description', 'note')})
    return out


def action_new(data: Optional[dict] = None, taken: Optional[set] = None) -> dict:
    """an action a plan holds, made: an id of its own in the plan (the one given while it is free), what is given"""
    body = {key: copy.deepcopy(value) for key, value in (data or {}).items() if key not in ('format', 'kind', 'timeCreated', 'timeUpdated')}
    said = str(body.get('id') or '')
    if not said or (taken is not None and said in taken):
        said = id_new()
    return inline_action_check({**body, 'id': said, 'name': str(body.get('name') or '')})


# ---------- two versions compared

def _action_key(_document: dict, action: dict) -> tuple:
    """what an action of a plan is about: its two tables (what it checks of them may change)"""
    def logical(side: str) -> str:
        return str(((action.get(side) or {}).get('table') or {}).get('logical') or '')
    return (logical('source'), logical('target'))


def _action_label(_document: dict, action: dict) -> str:
    from dmt.check_input.input_format import name_shown
    return name_shown({**action, 'kind': 'action'}) or str(action.get('id') or '')


def version_compare(store: VersionedPlanStore, pid: str, before: Any = None, after: Any = None, context: int = 3) -> dict:
    """Two versions of a versioned plan compared (dmt/plan/plan_compare.py): as lines of their text, and its
    actions matched one to one (the same id, else the same two tables, else alike), each pair compared key by
    key; a difference of spacing alone said apart. after not said: the latest; before: the version before it"""
    from dmt.plan.plan_compare import document_versions_compare
    record_list = store.version_record_list(pid)
    after_id = store.version_id_of(pid, after)
    after_record = next(one for one in record_list if one['versionId'] == after_id)
    if before in (None, ''):
        before_record = record_list[max(0, after_record['number'] - 2)]
    else:
        before_id = store.version_id_of(pid, before)
        before_record = next(one for one in record_list if one['versionId'] == before_id)
    document = {one['versionId']: version_plan_check(store.version_data(pid, one['versionId']).get('plan') or {}) for one in (before_record, after_record)}
    answer = document_versions_compare(document[before_record['versionId']], document[after_record['versionId']], 'actionList', _action_key, _action_label, context=context)
    return {'before': _version_said(before_record), 'after': _version_said(after_record), 'itemKey': 'actionList', **answer}


def _version_said(record: dict) -> dict:
    return {key: record[key] for key in ('versionId', 'number', 'time', 'note', 'alias', 'isLocked', 'isLatest') if key in record}


__all__ = ['KIND_ITEM', 'PLAN_KEY_LIST', 'VersionedPlanStore', 'action_new', 'history_relation', 'latest_view', 'plan_body_new', 'plan_path', 'version_compare']
