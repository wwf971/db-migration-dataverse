"""A plan as one document kept in versions (doc/dmt_core_plan.md#a-document-in-versions), whatever kind of
plan it is: a check plan (dmt/check/check_plan.py) and a migration plan (dmt/mig/mig_plan.py) are each a
PlanDocument, and say what is theirs through the hooks below.

    {id}           {KIND}           the plan as saved: one version per save as a new version, the head
                                    the version checked out
    {id}.draft     {KIND_DRAFT}     what is changed and not saved yet: { base, document, rank? }, document
                                    None when nothing is; written in place, never in versions. rank: where
                                    the plan stands among the plans of its data folder (plan_move,
                                    doc/dmt_core.md#the-order-of-a-list), said of the plan and of no version

**Every change goes into what is not saved yet**; Save writes it into the version read (refused for a
version kept as it was: an execution was made from it), or as a new version, the head from then on;
Discard throws it away; Check out makes another version the head. A plan opened from a file (External,
doc/dmt_impl_file.md) is its file: one version, saved into the file.

**What a plan works on are tables of its own** (dmt/plan/plan_table.py), and something of it reads them,
a side each: its users (the actions of a check plan, the table maps of a migration plan), kept in a list
of its document (USER_KEY), each { id, source: { table, version }, target: { table, version }, expect }.
What the generic operations of the tables (dmt/plan/plan_take.py) and of what is not found as expected
need of them is asked of the hooks: the columns a user names, a column it names renamed or dropped, a
user written again with what it expects updated.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Set, Tuple

from dmt.core.error import conflict, invalid, not_found
from dmt.plan.plan_depend import SIDE_LIST
from dmt.util.fileio import hash_data
from dmt.util.ids import time_now

LOCK_WHY = 'an execution was made from it'


def key_draft(pid: str) -> str:
    return f'{pid}.draft'


class PlanDocument:
    """A plan, read as a person works on it: its changes not saved yet (the draft) over the version checked
    out (the head of its item); with version, that version alone, read and never written"""

    KIND = ''
    KIND_DRAFT = ''
    DRAFT_FORMAT = ''
    WORD = 'plan'                   # how a message calls it: check plan, migration plan
    USER_KEY = 'actionList'         # where what reads its tables is kept in its document
    WHO = 'action'                  # how an abnormality names who meets it: action, map
    WHO_WORD = 'action'             # and how a message says it: action, table map

    def __init__(self, project, pid: str, version: str = ''):
        self.project = project
        self.workspace = project.workspace
        self.id = pid
        record = self.workspace.record(pid)
        if not record or record.get('kind') != self.KIND:
            raise not_found(f'no {self.WORD} {pid}')
        self.partition = record.get('partition') or 'real'
        self.head = self.workspace.version_head(pid)
        self.version_view = ''
        self.is_dirty = False
        self.rank = ''
        # what a kind of plan computes from the document and reads many times while it is not changed (the
        # map views of a migration plan a check plan reads): cleared by every write (derived)
        self._derived: dict = {}
        if version:
            self.version_view = self.version_id_of(version)
            self.data = self._document_read(self.workspace.data_of_version(pid, self.version_view))
            return
        draft = self.workspace.data(key_draft(pid)) if self.workspace.has(key_draft(pid)) else None
        # its place among the plans (rank_set): kept beside what is not saved, never in a version
        self.rank = str((draft or {}).get('rank') or '') if isinstance(draft, dict) else ''
        document = (draft or {}).get('document')
        if isinstance(document, dict):
            self.data = self._document_read(document)
            self.is_dirty = True
        else:
            self.data = self._document_read(self.workspace.data(pid) or {})

    @classmethod
    def of_new(cls, project, pid: str, partition: str, data: dict) -> 'PlanDocument':
        """a plan being made, not written yet: what is added to it goes into its first version"""
        one = cls.__new__(cls)
        one.project, one.workspace, one.id, one.partition = project, project.workspace, pid, partition
        one.head, one.version_view, one.is_dirty, one.rank = None, '', False, ''
        one.data = data
        one.write = lambda note='changed': None
        return one

    # ----- the hooks of a kind of plan
    def document_of(self, data: Any) -> dict:
        """the plan as one document, its parts in their places (what is compared to say whether it changed)"""
        raise NotImplementedError

    def path(self, *part: str) -> str:
        raise NotImplementedError

    def resolver(self):
        """what resolves it: a TableResolver of dmt/plan/plan_resolve.py"""
        raise NotImplementedError

    def user_names(self, user: dict) -> Dict[str, Dict[str, Set[str]]]:
        """the columns a user names on each side, and where: { side: { column: { rule | key | filter | ... } } }"""
        raise NotImplementedError

    def user_column_rename(self, user: dict, side: str, before: str, after: str) -> dict:
        raise NotImplementedError

    def user_column_drop(self, user: dict, side: str, column: str) -> dict:
        """the parts of a user naming a column taken out; refused (conflict) where the column is part of
        what cannot go without it (a key, a condition)"""
        raise NotImplementedError

    def user_write(self, uid: str, user: dict, resolver=None, is_accepted: bool = False) -> dict:
        """a user put into the plan (replacing the one of its id, else last), its sides tables of the plan,
        what it expects of them written by the plan"""
        raise NotImplementedError

    def user_label(self, user: dict, resolver) -> str:
        return str(user.get('name') or user.get('id') or '')

    def _document_read(self, data: Any) -> dict:
        return self.document_of(copy.deepcopy(data))

    # ----- what it is made of
    @property
    def param_list(self) -> List[dict]:
        return list(self.data.get('paramList') or [])

    @property
    def table_list(self) -> List[dict]:
        return list(self.data.get('tableList') or [])

    def user_list(self) -> List[dict]:
        return list(self.data.get(self.USER_KEY) or [])

    def user_find(self, uid: str) -> Optional[dict]:
        return next((one for one in self.data.get(self.USER_KEY) or [] if one.get('id') == uid), None)

    def users_on(self, table: str, side: str = '') -> List[Tuple[dict, List[str]]]:
        """the users reading a table of the plan (by its id: a table gone is named by the id its users
        keep), each with the sides it is on"""
        out = []
        for one in self.data.get(self.USER_KEY) or []:
            sides = [each for each in SIDE_LIST if (not side or each == side) and str((one.get(each) or {}).get('table') or '') == table]
            if sides:
                out.append((one, sides))
        return out

    def users_move(self, resolver, table: str, to: str, version: int, side: str = '', id_list: Optional[List[str]] = None) -> List[str]:
        """the users reading a table (those listed; none listed: all, on the side said or on either) moved to
        another table or version: what each expects is kept, held against what it reads then"""
        changed = []
        for one, sides in self.users_on(table, side):
            if id_list is not None and one['id'] not in id_list:
                continue
            next_user = one
            for each in sides:
                next_user = {**next_user, each: {'table': to, 'version': int(version)}}
            if next_user != one:
                self.user_write(one['id'], next_user, resolver)
                changed.append(one['id'])
        return changed

    # ----- its versions
    def version_list(self) -> List[dict]:
        """its versions, the first first, each numbered: [{ versionId, number, time, note, alias?, isHead, isLocked }]
        (alias: a name a person gave it, as a tag names a commit: version_alias_set)"""
        out = []
        for number, one in enumerate(reversed(self.workspace.version_list(self.id)), 1):
            out.append({'versionId': one['versionId'], 'number': number, 'time': one.get('time'), 'note': one.get('note') or '', 'isHead': bool(one.get('isHead')),
                        'isLocked': bool(one.get('isLocked')), **({'alias': one['alias']} if one.get('alias') else {})})
        return out

    def version_id_of(self, said: str) -> str:
        """a version by its id, by v{number}, or by its alias"""
        found = self.version_list()
        text = str(said or '')
        number = int(text[1:]) if text[:1] == 'v' and text[1:].isdigit() else None
        one = next((one for one in found if one['versionId'] == text or (number is not None and one['number'] == number)), None) \
            or next((one for one in found if one.get('alias') and one['alias'] == text), None)
        if not one:
            raise not_found(f'the {self.WORD} {self.data.get("name") if hasattr(self, "data") else self.id} has no version {said}')
        return one['versionId']

    def version_info(self) -> dict:
        """the version read: { id, number, count, time, note, isLocked, isHead, isDirty, isView }"""
        found = self.version_list()
        chosen = self.version_view or self.head
        one = next((one for one in found if one['versionId'] == chosen), found[-1] if found else {})
        return {'id': one.get('versionId'), 'number': one.get('number') or 0, 'count': len(found), 'time': one.get('time'), 'note': one.get('note') or '',
                'isLocked': bool(one.get('isLocked')), 'isHead': chosen == self.head, 'isDirty': self.is_dirty, 'isView': bool(self.version_view),
                **({'alias': one['alias']} if one.get('alias') else {})}

    # ----- writes
    def _writable(self) -> None:
        if self.version_view:
            raise invalid(f'a version of a {self.WORD} is read, never changed: check it out to change it')

    def derived(self, key: str, compute):
        """a value computed from the document, once while it is not changed (a write clears it)"""
        if key not in self._derived:
            self._derived[key] = compute()
        return self._derived[key]

    def write(self, note: str = 'changed') -> None:
        """the plan as it is now kept as its changes not saved yet (the draft); none when it is as saved"""
        self._writable()
        self._derived = {}
        document = self.document_of(self.data)
        is_same = hash_data(document) == hash_data(self.document_of(self.workspace.data(self.id) or {}))
        has_draft = self.workspace.has(key_draft(self.id))
        if is_same and not (has_draft and (self.workspace.data(key_draft(self.id)) or {}).get('document') is not None):
            self.is_dirty = False
            return
        self.workspace.put(self.KIND_DRAFT, key_draft(self.id), {'format': self.DRAFT_FORMAT, 'base': self.head, 'time': time_now(), 'document': None if is_same else document,
                                                                 **self._draft_kept()},
                           partition=self.partition, lang='json', name=f'{document.get("name") or self.id}: changes not saved', path_list=[], note=note, mode='in-place')
        self.is_dirty = not is_same

    def _draft_kept(self) -> dict:
        """what the draft holds beside what is not saved, kept whatever is saved or discarded: the rank"""
        draft = self.workspace.data(key_draft(self.id)) if self.workspace.has(key_draft(self.id)) else None
        return {'rank': draft['rank']} if isinstance(draft, dict) and draft.get('rank') else {}

    def _draft_clear(self) -> None:
        if self.workspace.has(key_draft(self.id)) and (self.workspace.data(key_draft(self.id)) or {}).get('document') is not None:
            self.workspace.put(self.KIND_DRAFT, key_draft(self.id), {'format': self.DRAFT_FORMAT, 'base': self.head, 'time': time_now(), 'document': None, **self._draft_kept()},
                               partition=self.partition, lang='json', path_list=[], note='saved', mode='in-place')
        self.is_dirty = False

    def rank_set(self, rank: str) -> None:
        """the plan's place among the plans of its data folder (plan_move): said of the plan, never of a
        version, so kept in its draft beside what is not saved, in place; nothing is changed by it"""
        draft = self.workspace.data_copy(key_draft(self.id)) if self.workspace.has(key_draft(self.id)) else None
        body = draft if isinstance(draft, dict) else {'format': self.DRAFT_FORMAT, 'base': self.head, 'time': time_now(), 'document': None}
        self.workspace.put(self.KIND_DRAFT, key_draft(self.id), {**body, 'rank': rank}, partition=self.partition, lang='json',
                           name=f'{self.data.get("name") or self.id}: changes not saved', path_list=[], note='put in order', mode='in-place')
        self.rank = rank

    def save(self, is_new_version: bool = False, note: str = '') -> None:
        """the changes saved: into the version checked out (unless it is kept as it was: locked, as a
        version an execution was made from is), or as a new version, the head from then on"""
        self._writable()
        info = self.version_info()
        document = self.document_of(self.data)
        name = document.get('name') or self.id
        # a plan opened from a file (doc/dmt_impl_file.md): the file is its one version, saved where it is
        is_external = self.workspace.is_external(self.id)
        if is_external and is_new_version:
            raise invalid(f'{name} is kept in a file, which holds one version: save it into the file, save it as another file, or import it into the workspace to keep versions')
        if not is_new_version:
            if not self.is_dirty:
                return
            if info['isLocked']:
                raise conflict(f'version {info["number"]} of {name} is kept as it was, {LOCK_WHY}: save the changes as a new version')
            self.workspace.put(self.KIND, self.id, document, partition=self.partition, lang='json', name=name, path_list=[self.path()], note=note or 'saved', mode='in-place')
        else:
            if not self.is_dirty:
                raise invalid(f'nothing changed since version {info["number"]}: there is nothing to save as a new version')
            self.workspace.put(self.KIND, self.id, document, partition=self.partition, lang='json', name=name, path_list=[self.path()], note=note or 'saved as a new version')
        self.head = self.workspace.version_head(self.id)
        self._draft_clear()
        if is_external:
            self.workspace.external_save(self.id)

    def discard(self) -> None:
        self._writable()
        self._draft_clear()
        self.data = self._document_read(self.workspace.data(self.id) or {})

    def checkout(self, version: str, is_discarded: bool = False) -> None:
        """another version made the head: what is read and changed from now on"""
        self._writable()
        if self.is_dirty and not is_discarded:
            raise conflict(f'the {self.WORD} has changes not saved: save them, or discard them, before checking out another version')
        chosen = self.version_id_of(version)
        if chosen != self.head:
            self.workspace.head_set(self.id, chosen)
            self.head = chosen
        self._draft_clear()
        self.data = self._document_read(self.workspace.data(self.id) or {})
        self.workspace.meta_set(self.id, name=self.data.get('name') or self.id)

    def version_alias_set(self, version: str, alias: Optional[str]) -> dict:
        """a version named for people (alias, as a tag names a commit), renamed, or its name taken away ('' or
        None): it changes nothing of the version, so a version kept as it was takes one too. A plan kept in a
        file has its one version and no alias"""
        if self.workspace.is_external(self.id):
            raise invalid(f'{self.data.get("name") or self.id} is kept in a file, which holds one version: import it into the workspace to name its versions')
        version_id = self.version_id_of(version)
        self.workspace.version_alias_set(self.id, version_id, alias or None)
        return next(one for one in self.version_list() if one['versionId'] == version_id)

    def version_remove(self, version: str) -> str:
        """a version removed for good (never the one read now, never a locked one, never the only one)"""
        name = self.data.get('name') or self.id
        if self.workspace.is_external(self.id):
            raise invalid(f'{name} is kept in a file, which holds one version')
        version_id = self.version_id_of(version)
        found = self.version_list()
        if len(found) <= 1:
            raise invalid(f'the only version of {name} cannot be removed')
        one = next(item for item in found if item['versionId'] == version_id)
        if one.get('isHead'):
            raise conflict('the version read now cannot be removed: check out another version first')
        if one.get('isLocked'):
            raise conflict(f'version {one["number"]} of {name} is kept as it was, {LOCK_WHY}')
        self.workspace.version_remove(self.id, version_id)
        return version_id

    def version_lock(self, version_id: str) -> None:
        """a version kept as it was from now on: an execution was made from it, and says so. A plan kept in a
        file has no versions to keep: the execution says the file it came from"""
        if self.workspace.is_external(self.id):
            return
        self.workspace.version_lock_set(self.id, version_id, True)

    def from_said(self) -> dict:
        """where something made from the plan as it is read now came from, said and never followed (an
        execution freezing it): the plan, its name, the version read, whether it had changes not saved"""
        version = self.version_info()
        return {'plan': self.id, 'planName': self.data.get('name') or self.id, 'versionId': version['id'], 'versionNumber': version['number'], 'versionCount': version['count'],
                'isUnsaved': self.is_dirty, 'timeSaved': version['time']}


# ---------- the order of the plans of a kind (doc/dmt_core.md#the-order-of-a-list)

def plan_record_sorted(workspace, kind: str) -> List[dict]:
    """the records of the plans of a kind in the order a person gave them, each with its rank (rank):
    by data folder, by rank, those never moved after them in the order they were made"""
    from dmt.core.resource_order import order_sorted
    out = []
    for record in workspace.records(kind):
        draft = workspace.data(key_draft(record['key'])) if workspace.has(key_draft(record['key'])) else None
        out.append({**record, 'id': record['key'], 'rank': str(draft.get('rank') or '') if isinstance(draft, dict) else ''})
    return order_sorted(out)


def plan_move(project, plan_class, pid: str, before: str = '', after: str = '') -> dict:
    """a plan put right before one (before), right after one (after), or last, among the plans of its
    kind and data folder: its rank changes (and, the first time, those of the plans it passes), each
    kept in its draft. -> { id, rank, rankById }: what was written"""
    from dmt.core.resource_order import order_move
    written = order_move(plan_record_sorted(project.workspace, plan_class.KIND), pid, before, after, plan_class.WORD)
    for one, rank in written.items():
        plan_class(project, one).rank_set(rank)
    return {'id': pid, 'rank': plan_class(project, pid).rank, 'rankById': written}
