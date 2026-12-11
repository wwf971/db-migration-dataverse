"""The resources of the input workspace (doc/chk_impl_input.md#the-resources): made, read, changed,
copied, removed. **A resource is one YAML file of the fixed format** (input_format.py), and the file is
the truth:

    {input workspace}/input/{kind}/{id}.yaml

It is the very text a pack carries (input_pack.py), so what the tool keeps and what it sends never
differ. Nothing of a resource is kept beside it: a list is the files of a folder read, what names a
resource is found by reading those that may name it. An id is given by the tool (never typed), a name is a
person's and may be empty (an action is then shown by its two tables).

**A versioned plan is the one kind kept otherwise**: its history by the general version system of the app,
an item of the workspace object of the input workspace, a version a version (input_version.py). The store
answers it as a file of the format says it (its versions in it), and writes it from one, so the rest of the
tool (problems, entries, packs) knows no difference; a change of it goes into its latest version.

**The order a person gives the resources of a kind** (doc/dmt_core.md#the-order-of-a-list) is of this
workspace, not of a resource: a rank per resource moved, in one file beside the folders of the kinds
(input/rank.yaml), never in the file of the resource, so a pack carries none and a file of the format
says nothing of where it stood. A kind nobody dragged has no ranks: its resources stand as they were made.

A resource names another by its id, with the name it had ({ id, name }): what is not found is said
(input_problem.py), never an error, so a resource is removed whatever names it, and a pack read without
what it names is still read (doc/dmt_core_principle.md#the-model, depend by name).
"""
from __future__ import annotations

import copy
import os
from typing import Any, Dict, List, Optional

from dmt.check_input.input_format import (ENVELOPE_KEY_LIST, FORMAT, KIND_ACTION, KIND_CHOICE_MAP, KIND_LABEL, KIND_LIST, KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, id_check,
                                          kind_check, name_shown, reference_list, resource_check)
from dmt.check_input.input_home import input_project_check
from dmt.core.error import invalid, not_found
from dmt.util.fileio import dir_make, text_write_atomic, yaml_dump, yaml_read
from dmt.util.ids import id_new, time_now

FOLDER = 'input'
FILE_HEADER = ('A resource of Migration check input (doc/chk_impl_input_format.md): {label}.\n'
               'Written by the tool; a change made by hand is read as it is, and refused where the format does not say it.')
# the word a resource made without a name is named by, and a number: a plan of either kind is a migration check
# plan (that it is a single one is said of its kind, not in its name)
NAME_WORD = {KIND_VERSIONED_PLAN: 'Migration check plan', KIND_PLAN: 'Migration check plan', KIND_ACTION: 'Check action', KIND_SCOPE: 'Scope', KIND_CHOICE_MAP: 'Option set mapping'}
PLAN_KIND_LIST = [KIND_VERSIONED_PLAN, KIND_PLAN]
# the keys of a resource a change may not set: who it is, and when it was made
KEY_KEPT_LIST = ('format', 'kind', 'id', 'timeCreated')
# the order a person gave the resources of each kind: { format, rankByKind: { kind: { id: rank } } }
RANK_FILE = 'rank.yaml'
RANK_FORMAT = 'dmt.check-input-rank/1'
RANK_HEADER = ('The order a person gave the resources of Migration check input, a kind at a time (doc/chk_impl_input.md#the-resources).\n'
               'Written by the tool when a resource is dragged to another place; removing this file puts every kind back in the order its resources were made.')


def resource_text(resource: dict) -> str:
    """a resource as the text of its file: a comment saying what it is, then its YAML"""
    head = ''.join(f'# {line}\n' for line in FILE_HEADER.format(label=KIND_LABEL[resource['kind']].lower()).splitlines())
    return head + yaml_dump(resource)


class InputStore:
    def __init__(self, project):
        self.project = input_project_check(project)
        self.root = project.path(FOLDER)
        self._versioned = None

    @property
    def versioned(self):
        """the versioned plans: items of the workspace object, kept by the general version system"""
        if self._versioned is None:
            from dmt.check_input.input_version import VersionedPlanStore
            self._versioned = VersionedPlanStore(self.project)
        return self._versioned

    # ---------- files
    def dir(self, kind: str) -> str:
        return os.path.join(self.root, kind_check(kind))

    def file(self, kind: str, rid: str) -> str:
        return os.path.join(self.dir(kind), f'{id_check(rid)}.yaml')

    def id_list(self, kind: str) -> List[str]:
        if kind_check(kind) == KIND_VERSIONED_PLAN:
            return self.versioned.id_list()
        folder = self.dir(kind)
        if not os.path.isdir(folder):
            return []
        return sorted(name[:-5] for name in os.listdir(folder) if name.endswith('.yaml') and not name.startswith('.'))

    # ---------- read
    def find(self, kind: str, rid: str) -> Optional[dict]:
        """a resource as its file says it, in its form; None when there is none. A file the format
        refuses is answered as it can be: its id, its kind, and why it is not read (problem)"""
        if kind == KIND_VERSIONED_PLAN:
            try:
                return self.versioned.find(id_check(rid))
            except Exception:
                return None
        try:
            path = self.file(kind, rid)
        except Exception:
            return None
        if not os.path.isfile(path):
            return None
        try:
            data = yaml_read(path, {}) or {}
            return resource_check({**data, 'id': data.get('id') or rid, 'kind': data.get('kind') or kind}, kind)
        except Exception as error:
            return {'format': FORMAT, 'kind': kind, 'id': rid, 'name': rid, 'problem': f'its file is not read: {getattr(error, "message", None) or error}'}

    def get(self, kind: str, rid: str) -> dict:
        found = self.find(kind, rid)
        if not found:
            raise not_found(f'no {KIND_LABEL[kind_check(kind)].lower()} {rid}')
        return found

    def all(self, kind: str) -> List[dict]:
        """the resources of a kind, in the order a person gave them: the ranked by rank, the others after
        them in the order they were made"""
        from dmt.core.resource_order import order_sorted
        found = [one for one in (self.find(kind, rid) for rid in self.id_list(kind)) if one]
        rank = self.rank_map(kind)
        made = sorted(found, key=lambda one: (str(one.get('timeCreated') or ''), one['id']))
        return order_sorted(made, rank_of=lambda one: rank.get(one['id']) or '', folder_of=lambda one: '') if rank else made

    # ---------- the order of a kind
    def rank_map(self, kind: Optional[str] = None) -> dict:
        """{ id: rank } of a kind (every kind: { kind: { id: rank } }), as the rank file says it"""
        data = yaml_read(os.path.join(self.root, RANK_FILE), {}) or {}
        by_kind = data.get('rankByKind') if isinstance(data, dict) and isinstance(data.get('rankByKind'), dict) else {}
        clean = {one: {str(rid): str(rank) for rid, rank in (by_kind.get(one) or {}).items()} if isinstance(by_kind.get(one), dict) else {} for one in KIND_LIST}
        return clean if kind is None else clean[kind_check(kind)]

    def _rank_write(self, by_kind: dict) -> None:
        dir_make(self.root)
        head = ''.join(f'# {line}\n' for line in RANK_HEADER.splitlines())
        kept = {kind: by_kind[kind] for kind in KIND_LIST if by_kind.get(kind)}
        text_write_atomic(os.path.join(self.root, RANK_FILE), head + yaml_dump({'format': RANK_FORMAT, 'rankByKind': kept}))

    def move(self, kind: str, rid: str, before: str = '', after: str = '') -> dict:
        """a resource put in another place among those of its kind: right before one, right after one, or
        the last (neither). Its rank is written (and, the first time, those of the resources it passes),
        nothing of any resource: { kind, id, rankById }"""
        from dmt.core.resource_order import order_move
        from dmt.schema.frontend_object_write import write_guard
        write_guard()
        kind = kind_check(kind)
        by_kind = self.rank_map()
        rank = by_kind[kind]
        made = sorted((one for one in (self.find(kind, one_id) for one_id in self.id_list(kind)) if one), key=lambda one: (str(one.get('timeCreated') or ''), one['id']))
        changed = order_move(made, id_check(rid), str(before or ''), str(after or ''), word=KIND_LABEL[kind].lower(), rank_of=lambda one: rank.get(one['id']) or '', folder_of=lambda one: '')
        here = {one['id'] for one in made}
        by_kind[kind] = {one_id: value for one_id, value in {**rank, **changed}.items() if one_id in here}
        self._rank_write(by_kind)
        return {'kind': kind, 'id': rid, 'rankById': changed}

    def everything(self) -> Dict[str, List[dict]]:
        return {kind: self.all(kind) for kind in KIND_LIST}

    # ---------- write
    def write(self, resource: dict) -> dict:
        """a resource written whole: put in its form first (refused otherwise), its file replaced at once. A
        versioned plan: its history written (input_version.write_whole: new, or its later versions added)"""
        from dmt.schema.frontend_object_write import write_guard
        write_guard()
        checked = resource_check(resource)
        if checked['kind'] == KIND_VERSIONED_PLAN:
            return self.versioned.write_whole(checked)
        dir_make(self.dir(checked['kind']))
        text_write_atomic(self.file(checked['kind'], checked['id']), resource_text(checked))
        return checked

    def create(self, kind: str, data: Optional[dict] = None, name: str = '') -> dict:
        """a resource made at once: an id of its own, the name given (a plan, a scope and a mapping are
        named when made; an action may stay without one), what is given of its kind"""
        kind = kind_check(kind)
        now = time_now()
        body = {key: copy.deepcopy(value) for key, value in (data or {}).items() if key not in KEY_KEPT_LIST}
        said = str(name or body.get('name') or '').strip()
        if not said and kind != KIND_ACTION:
            said = self.name_free(kind, NAME_WORD[kind])
        if kind == KIND_VERSIONED_PLAN:
            # its first version: what is given of the plan of a version, or a plan of nothing yet
            from dmt.check_input.input_version import PLAN_KEY_LIST
            plan = {key: value for key, value in body.items() if key in PLAN_KEY_LIST}
            return self.versioned.create(said, {**plan, 'name': said} if plan else None)
        return self.write({**body, 'format': FORMAT, 'kind': kind, 'id': id_new(), 'name': said, 'timeCreated': now, 'timeUpdated': now})

    def name_free(self, kind: str, word: str) -> str:
        """a name no resource of the kind has (a plan: no plan of either kind): the word given and a number"""
        taken = {one.get('name') for one_kind in (PLAN_KIND_LIST if kind in PLAN_KIND_LIST else [kind]) for one in self.all(one_kind)}
        count = len(taken) + 1
        while f'{word} {count}' in taken:
            count += 1
        return f'{word} {count}'

    def update(self, kind: str, rid: str, patch: dict) -> dict:
        """keys of a resource replaced (a key given as null is taken away); who it is and when it was
        made stay. What it becomes is put in its form, and refused whole when the format does not say it"""
        current = self.get(kind, rid)
        if current.get('problem'):
            raise invalid(f'{current["problem"]}: put its file right, or remove it')
        if not isinstance(patch, dict):
            raise invalid('a change of a resource is a mapping of its keys')
        if kind == KIND_VERSIONED_PLAN:
            # a change of a versioned plan is a change of the plan of its latest version
            from dmt.check_input.input_version import PLAN_KEY_LIST
            plan = self.versioned.latest(rid)
            for key, value in patch.items():
                if key not in PLAN_KEY_LIST:
                    continue
                if value is None:
                    plan.pop(key, None)
                else:
                    plan[key] = copy.deepcopy(value)
            return self.versioned.write_latest(rid, plan)
        body = dict(current)
        for key, value in patch.items():
            if key in KEY_KEPT_LIST:
                continue
            if value is None:
                body.pop(key, None)
            else:
                body[key] = copy.deepcopy(value)
        body['timeUpdated'] = time_now()
        return self.write(body)

    def duplicate(self, kind: str, rid: str, name: str = '') -> dict:
        """a copy under an id of its own: what it names stays named (a copy of a plan runs the same actions)"""
        current = self.get(kind, rid)
        if current.get('problem'):
            raise invalid(f'{current["problem"]}: put its file right first')
        body = {key: value for key, value in current.items() if key not in KEY_KEPT_LIST and key != 'timeUpdated'}
        base = name or (f'{current["name"]} (copy)' if current.get('name') else '')
        said, count = base, 2
        taken = {one.get('name') for one in self.all(kind)}
        while said and said in taken:
            said, count = f'{base} {count}', count + 1
        if kind == KIND_VERSIONED_PLAN:
            # a copy of a versioned plan is a copy of its history: its latest version named as the copy
            version_list = copy.deepcopy(current['versionList'])
            version_list[-1]['plan']['name'] = said
            now = time_now()
            return self.versioned.write_whole({'format': FORMAT, 'kind': kind, 'id': id_new(), 'name': said, 'timeCreated': now, 'timeUpdated': now, 'versionList': version_list})
        return self.create(kind, body, said)

    def remove(self, kind: str, rid: str) -> dict:
        """a resource removed: its file gone. What named it says so from then on (never refused for it)"""
        from dmt.schema.frontend_object_write import write_guard
        write_guard()
        if kind == KIND_VERSIONED_PLAN:
            self.versioned.remove(id_check(rid))
            return {'kind': kind, 'id': rid, 'usedByList': []}
        path = self.file(kind, rid)
        if not os.path.isfile(path):
            raise not_found(f'no {KIND_LABEL[kind_check(kind)].lower()} {rid}')
        used = self.used_by(kind, rid)
        os.remove(path)
        return {'kind': kind, 'id': rid, 'usedByList': used}

    # ---------- what names what
    def used_by(self, kind: str, rid: str, everything: Optional[Dict[str, List[dict]]] = None) -> List[dict]:
        """the resources naming one: [{ kind, id, name }]"""
        holder_kind_list = {KIND_ACTION: [KIND_PLAN], KIND_SCOPE: [KIND_VERSIONED_PLAN, KIND_PLAN], KIND_CHOICE_MAP: [KIND_VERSIONED_PLAN, KIND_ACTION]}.get(kind, [])
        out = []
        for holder_kind in holder_kind_list:
            for one in (everything[holder_kind] if everything else self.all(holder_kind)):
                if any(ref_kind == kind and ref_id == rid for ref_kind, ref_id, _name, _where in reference_list(one)):
                    out.append({'kind': holder_kind, 'id': one['id'], 'name': name_shown(one) or one['id']})
        return out

    def name_follow(self, kind: str, rid: str, name: str) -> int:
        """the name a resource has now written where others name it ({ id, name }), so what a reader sees
        beside the id stays what the thing is called. Answers how many resources were written"""
        count = 0
        for holder in self.used_by(kind, rid):
            resource = self.get(holder['kind'], holder['id'])
            if holder['kind'] == KIND_VERSIONED_PLAN:
                # a versioned plan: in its latest version while it is open; a version kept as it is keeps the
                # name it said, and the next change of the plan says the name of now
                if resource['versionList'][-1].get('isLocked'):
                    continue
                plan = copy.deepcopy(resource['versionList'][-1]['plan'])
                if _plan_ref_name_set(plan, kind, rid, name):
                    self.versioned.write_latest(holder['id'], plan)
                    count += 1
                continue
            changed = _ref_name_set(resource, kind, rid, name)
            if changed:
                self.write({**resource, 'timeUpdated': resource.get('timeUpdated') or time_now()})
                count += 1
        return count


def _plan_ref_name_set(plan: dict, kind: str, rid: str, name: str) -> bool:
    """the name a plan of a version (of a versioned plan) names a resource by, made the one given"""
    changed = False
    if kind == KIND_SCOPE:
        for said in (plan.get('scope') or {}).values():
            for ref in said.values():
                if ref['id'] == rid and ref.get('name') != name:
                    ref['name'], changed = name, True
    if kind == KIND_CHOICE_MAP:
        for action in plan.get('actionList') or []:
            changed = _ref_name_set({**action, 'kind': KIND_ACTION}, kind, rid, name, action) or changed
    return changed


def _ref_name_set(resource: dict, kind: str, rid: str, name: str, target: Optional[dict] = None) -> bool:
    """the name a resource names another by, made the one given (target: where its rules are, when not the
    resource itself). A versioned plan: in every version (a pack names it so)"""
    if resource.get('kind') == KIND_VERSIONED_PLAN:
        changed = False
        for version in resource.get('versionList') or []:
            changed = _plan_ref_name_set(version['plan'], kind, rid, name) or changed
        return changed
    changed = False
    if resource['kind'] == KIND_PLAN and kind == KIND_ACTION:
        for one in resource.get('actionList') or []:
            if one['id'] == rid and one.get('name') != name:
                one['name'], changed = name, True
    if resource['kind'] == KIND_PLAN and kind == KIND_SCOPE:
        for said in (resource.get('scope') or {}).values():
            for ref in said.values():
                if ref['id'] == rid and ref.get('name') != name:
                    ref['name'], changed = name, True
    if resource['kind'] == KIND_ACTION and kind == KIND_CHOICE_MAP:
        for rule in (target if target is not None else resource).get('columnList') or []:
            ref = (rule.get('choice') or {}).get('map') or {}
            if ref.get('ref') == rid and ref.get('name') != name:
                ref['name'], changed = name, True
    return changed


def resource_body(resource: dict) -> Dict[str, Any]:
    """what a resource says of its kind: without who it is and when it was written (what two copies of
    one resource are compared by)"""
    return {key: value for key, value in resource.items() if key not in ENVELOPE_KEY_LIST or key in ('name', 'description', 'note')}
