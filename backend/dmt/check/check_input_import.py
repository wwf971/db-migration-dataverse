"""A pack of Migration check input read by the Migration check (doc/chk_impl_input.md#read-by-the-migration-check):
the resources of its own made of what other people wrote with the input tool.

**This module is the one place where the fixed format (`dmt.check-input/1`, dmt/check_input/input_format.py)
is translated into what the Migration check keeps today.** The format stays while the tool behind it is
changed: when a plan, an action or a rule of the tool is refactored, this module follows, and no file
written before has to. tests/test_check_input_import.py holds the lists of the format against those of
the tool, so a change the format does not say fails there and is decided here.

    input_inspect   what a pack holds, nothing written: its resources with their problems, its plans, the
                    actions no plan of it names
    input_import    mode plan   every plan of the pack (or those picked) becomes a new migration check plan;
                                a versioned plan one in as many versions, each the translation of one
                                of its own, in their order, with their aliases and notes
                    mode into   the actions picked are added to a migration check plan there is (a
                                versioned plan picked: the actions of its latest version)

How a plan of the pack becomes a migration check plan (_plan_make):

    its two sides           the database parameters `source` and `target`, **bound to nothing**: a person
                            binds them on the page of the plan (a parameter bound to nothing is an
                            abnormality, its actions resolved and not run; never an error)
    the tables of its       tables of the plan's own, one per parameter and logical name: the descriptions
    actions                 of every action naming one merged (the first says a column, a later one adds
                            what the first lacks), said to come from the file
    the option set          option set mappings of the plan (choiceMapList), their two option sets the
    mappings its rules      plan's own; a rule naming one by { ref } names it { from: plan, key }
    go through
    its actions             in its order, each written by the plan (what it expects of its tables)
    its scopes              scopes of the plan's own, named by its parameters

**What a pack lacks, or says half, is said and the rest goes on** (noteList): an action the plan names and
the pack does not hold, an action without a table, a rule naming a mapping that is not there (kept as not
compared, with why), a rule not complete yet. Nothing here raises for what one resource says: a pack of
a hundred actions is not refused for one of them.
"""
from __future__ import annotations

import base64
import binascii
import copy
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from dmt.check.check_plan import (KIND_PLAN, OPTION_LIMIT, SCOPE_KEY_BY_TYPE, CheckPlan, _choice_put, _param_check, action_check, action_write, document_of, plan_param_set,
                                  plan_path)
from dmt.check_input.input_format import (CHECK_ROW_COMPARE, KIND_ACTION, KIND_CHOICE_MAP, KIND_PLAN as INPUT_KIND_PLAN, KIND_SCOPE, KIND_VERSIONED_PLAN, LOGIC_OP_LIST, PLAN_KIND_SET,
                                          SIDE_LIST, name_shown, version_plan_of)
from dmt.check_input.input_pack import pack_describe, pack_find, pack_read
from dmt.core.error import DmtError, invalid, not_found
from dmt.core.isolation import folder_for, references_of
from dmt.plan.plan_table import table_new, version_latest
from dmt.plan.plan_take import choice_put, table_put
from dmt.util.ids import id_new, time_now

MODE_PLAN = 'plan'
MODE_INTO = 'into'
# nothing made of its plans and actions: the base resources it carries alone (a database, a connection)
MODE_BASE = 'base'
MODE_LIST = [MODE_PLAN, MODE_INTO, MODE_BASE]
# the tool taking the pack, as the kinds of resource files name it (dmt/file/file_kind.py)
TOOL_ID = 'check'
MAP_KEY_REGEX = re.compile(r'^[a-z0-9][a-z0-9-]*$')
# the keys of a table and of a column the format says, as a table of a plan keeps them (the same names today)
TABLE_KEY_LIST = ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')
COLUMN_KEY_LIST = ('logical', 'name', 'type', 'choice', 'targetList', 'isRequired', 'maxLength', 'isValidForRead')
REASON_MAP_MISSING = 'not compared: the option set mapping {name} it went through was not in the pack'
REASON_TARGET_NONE = 'not complete in the input: no column of the target'
REASON_RECORD_OPEN = 'not complete in the input: the columns of the records referred to are not all named'


# ---------- a pack, from where it is

def pack_source_read(path: Optional[str], content: Optional[str], name: Optional[str]) -> Tuple[bytes, str]:
    """(bytes, file name) of a pack named by its path, or given as its bytes (base64: a browser has no path)"""
    if path:
        real = os.path.realpath(os.path.expanduser(str(path)))
        if not os.path.isfile(real):
            raise not_found(f'no file {real}')
        with open(real, 'rb') as stream:
            return stream.read(), os.path.basename(real)
    if content is None:
        raise invalid('a pack is named by its path, or given as its content (base64)')
    try:
        return base64.b64decode(str(content), validate=True), str(name or '')
    except (binascii.Error, ValueError):
        raise invalid('the content of a pack is given as base64')


def _label(resource: dict) -> str:
    return name_shown(resource) or resource['id']


def input_inspect(data: bytes, file_name: str = '', project=None) -> dict:
    """what a pack holds, as a person looks at it before anything is made: what pack_describe says of it
    (each resource with its problems counted, what the format refused, what it names and lacks), its plans,
    and the actions no plan of it names (added to a plan there is, or left). With a project, the base
    resources the pack carries say what each is to that workspace (entryList: new, the same, differing; a
    thing of a plugin is said not taken: the Migration check holds none)"""
    pack = pack_read(data, file_name)
    out = pack_describe(pack, project=project, tool=TOOL_ID)
    named = {ref['id'] for one in pack['resourceList'] if one['kind'] == INPUT_KIND_PLAN for ref in one.get('actionList') or []}
    out['planList'] = [{'id': one['id'], 'kind': one['kind'], 'name': _label(one), 'actionCount': len(_plan_action_refs(one)),
                        **({'versionCount': len(one['versionList'])} if one['kind'] == KIND_VERSIONED_PLAN else {})} for one in pack['resourceList'] if one['kind'] in PLAN_KIND_SET]
    out['looseActionList'] = [{'id': one['id'], 'name': _label(one)} for one in pack['resourceList'] if one['kind'] == KIND_ACTION and one['id'] not in named]
    out['carriedList'] = [one for one in out['entryList'] if one['type'] != 'input']
    return out


def _plan_action_refs(plan: dict) -> List[dict]:
    """the actions a plan of a pack runs: those a single plan names, those the latest version of a versioned plan holds"""
    if plan.get('kind') == KIND_VERSIONED_PLAN:
        return list(version_plan_of(plan).get('actionList') or [])
    return list(plan.get('actionList') or [])


def carried_import(project, pack: dict, carried_list: Optional[List[str]], note_list: List[str]) -> List[dict]:
    """the base resources of a pack picked (their ids as entries) taken into the workspace of the tools,
    each a copy as Import of its file makes one (dmt/check_input/input_entry.py): what the import of the
    rest of the pack then finds here. A thing of a plugin (a query, a comparison) is taken into the plugin of
    the Migration check keeping it (dmt/check/check_plugin.py), what it names of the base resources taken
    in under another key following them"""
    from dmt.check_input.input_entry import TYPE_RESOURCE, resource_entry_import
    from dmt.pack.pack_entry import plugin_entry_import
    if not carried_list:
        return []
    wanted = [str(one) for one in carried_list]
    found = [one for one in pack.get('carriedList') or [] if one['id'] in wanted]
    out, key_after = resource_entry_import(project, [one for one in found if one['type'] == TYPE_RESOURCE], TOOL_ID, 'copy', None, note_list)
    return out + plugin_entry_import(project, [one for one in found if one['type'] != TYPE_RESOURCE], TOOL_ID, 'copy', None, key_after, note_list)


# ---------- the format, as the tool keeps it

def _definition_of(table: dict) -> dict:
    """a table of the format as a table of a plan describes one: its names, its columns"""
    out: Dict[str, Any] = {key: copy.deepcopy(table[key]) for key in TABLE_KEY_LIST if table.get(key) not in (None, '')}
    out['columnList'] = [{key: copy.deepcopy(column[key]) for key in COLUMN_KEY_LIST if column.get(key) not in (None, '', [])} for column in table.get('columnList') or []]
    return out


def _definition_merge(first: dict, later: dict) -> bool:
    """what a later description of a table says that the first lacks, added to the first (the first keeps
    what it said). Answers whether the two differed"""
    is_different = False
    for key in TABLE_KEY_LIST:
        if later.get(key) and not first.get(key):
            first[key] = later[key]
        elif later.get(key) and first.get(key) != later.get(key):
            is_different = True
    by = {column['logical']: column for column in first['columnList']}
    if set(by) != {column['logical'] for column in later['columnList']}:
        is_different = True
    for column in later['columnList']:
        said = by.get(column['logical'])
        if not said:
            first['columnList'].append(copy.deepcopy(column))
        elif any(said.get(key) != column.get(key) for key in ('type', 'choice', 'targetList')):
            is_different = True
    return is_different


def _choice_of_side(mapping: dict, side: str, name: str) -> dict:
    """the option set a side of a mapping names, as a plan keeps one: its options as the mapping says them,
    else the values its pairs name (a value its own label)"""
    said = mapping.get(side) or {}
    option_list = [{'value': one.get('value'), 'label': str(one.get('label') or '')} for one in said.get('optionList') or []]
    if not option_list:
        seen: List[Any] = []
        for pair in mapping.get('optionList') or []:
            value = pair.get(side)
            if value is not None and value not in seen:
                seen.append(value)
        option_list = [{'value': value, 'label': str(value)} for value in seen]
    return {'name': name, **({'displayName': said['displayName']} if said.get('displayName') else {}), 'optionList': option_list}


def _match_is_open(node: Optional[dict]) -> bool:
    """whether the pairs of columns of the records a lookup refers to are none, or not all named"""
    def leaf_list(one):
        if not one:
            return []
        if one.get('op') in LOGIC_OP_LIST:
            return [leaf for item in one.get('itemList') or [] for leaf in leaf_list(item)]
        return [one]
    found = leaf_list(node)
    return not found or any(not leaf.get('source') or not leaf.get('target') for leaf in found)


class _Translation:
    """the resources of a pack written into one plan: its tables, its option set mappings, its actions.
    Everything left out or decided on the way is said (note), never raised"""

    def __init__(self, plan: CheckPlan, pack: dict, file_name: str, param_by_side: Dict[str, str], note_list: List[str]):
        self.plan = plan
        self.resolver = plan.resolver()
        self.find = pack_find(pack)
        self.file_name = file_name or pack.get('fileName') or 'a pack'
        self.param_by_side = param_by_side
        self.note_list = note_list
        self.now = time_now()
        self.from_said = {'kind': 'file', 'file': self.file_name, 'time': self.now}
        self.table_id: Dict[Tuple[str, str], str] = {}
        self.table_reused: List[str] = []
        self.map_key_by_id: Dict[str, Optional[str]] = {}
        self.added: List[str] = []
        # a versioned plan made version by version (_versioned_plan_make): a table keeps the id it had in the
        # version before, an action the id it has in the input, so the versions of the plan differ where the
        # input's do
        self.table_id_given: Dict[Tuple[str, str], str] = {}
        self.is_id_kept = False

    def note(self, text: str) -> None:
        if text not in self.note_list:
            self.note_list.append(text)

    # ----- tables and the option sets their columns use
    def tables_take(self, action_list: List[dict]) -> None:
        """the tables the actions describe taken into the plan, one per parameter and logical name: the
        descriptions merged; a table the plan holds already in the parameter is reused as it is"""
        merged: Dict[Tuple[str, str], dict] = {}
        said_by: Dict[Tuple[str, str], str] = {}
        choice_by: Dict[Tuple[str, str], dict] = {}
        for action in action_list:
            for side in SIDE_LIST:
                said = action.get(side) or {}
                param = self.param_by_side[side]
                for table in [said.get('table'), *(said.get('referredList') or [])]:
                    if not table:
                        continue
                    key = (param, table['logical'])
                    definition = _definition_of(table)
                    if key not in merged:
                        merged[key], said_by[key] = definition, _label(action)
                    elif _definition_merge(merged[key], definition):
                        self.note(f'{table["logical"]} ({param}) is described differently by {said_by[key]} and {_label(action)}: one table of the plan, holding the columns of both (a column both name, as the first says it)')
                for choice in said.get('choiceList') or []:
                    choice_by.setdefault((param, choice['name']), choice)
        for (param, logical), definition in merged.items():
            found = self.resolver.tables.find(param, logical)
            if found:
                self.table_id[(param, logical)] = found['id']
                self.table_reused.append(logical)
                have = {column['logical'] for column in version_latest(found)['definition'].get('columnList') or []}
                lacking = [column['logical'] for column in definition['columnList'] if column['logical'] not in have]
                self.note(f'the plan holds {logical} in {param} already: reused as it is' + (f' ({len(lacking)} column{"" if len(lacking) == 1 else "s"} the pack names and it lacks: said by what the plan depends on)' if lacking else ''))
                continue
            try:
                table = table_put(self.plan, self.resolver, table_new(param, definition, dict(self.from_said), table_id=self.table_id_given.get((param, logical), '')))
                self.table_id[(param, logical)] = table['id']
            except DmtError as error:
                self.note(f'the table {logical} ({param}) was not taken: {error.message}')
        for (param, _name), choice in choice_by.items():
            choice_put(self.plan, self.resolver, param, {key: copy.deepcopy(value) for key, value in choice.items()}, dict(self.from_said))

    # ----- option set mappings
    def _map_key(self, mapping: dict, body: dict) -> Tuple[str, bool]:
        """the key a mapping of the pack takes in the plan, and whether a mapping holding the same is there
        under it already: its name as a slug when that says something, else its id; a key taken by another
        mapping gives way to the next free one"""
        slug = re.sub(r'[^a-z0-9]+', '-', str(mapping.get('name') or '').lower()).strip('-')[:48]
        base = slug if slug and MAP_KEY_REGEX.match(slug) else mapping['id']
        by = {one['key']: one for one in self.plan.data.get('choiceMapList') or []}
        key, count = base, 2
        while key in by:
            there = by[key]
            if all(there.get(part) == body.get(part) for part in ('source', 'target', 'optionList', 'onMissing')):
                return key, True
            key, count = f'{base}-{count}', count + 1
        return key, False

    def map_take(self, map_id: str) -> Optional[str]:
        """a mapping of the pack made a mapping of the plan (once): its key there, None when the pack lacks it"""
        if map_id in self.map_key_by_id:
            return self.map_key_by_id[map_id]
        mapping = self.find(KIND_CHOICE_MAP, map_id)
        key = None
        if mapping:
            try:
                side_said = {}
                for side in SIDE_LIST:
                    param = self.param_by_side[side]
                    # a mapping naming no option set of a side is given one of its own, of the values it maps
                    name = (mapping.get(side) or {}).get('choice') or f'{mapping["id"]}_{side}'
                    if name not in self.resolver.choice_by(param):
                        choice_put(self.plan, self.resolver, param, _choice_of_side(mapping, side, name), dict(self.from_said))
                    side_said[side] = {'param': param, 'choice': name}
                body = {'name': _label(mapping), **side_said, 'optionList': [{'source': pair.get('source'), 'target': pair.get('target')} for pair in mapping.get('optionList') or []],
                        'onMissing': mapping.get('onMissing') or 'fail'}
                key, is_there = self._map_key(mapping, {'source': {'choice': side_said['source']['choice'], 'param': side_said['source']['param']},
                                                        'target': {'choice': side_said['target']['choice'], 'param': side_said['target']['param']},
                                                        'optionList': body['optionList'], 'onMissing': body['onMissing']})
                if not is_there:
                    made = _choice_put(self.plan, body, key, self.resolver)
                    self.resolver.choice_map_by_key[key] = {part: value for part, value in made.items() if part != 'key'}
            except DmtError as error:
                self.note(f'the option set mapping {_label(mapping)} was not taken: {error.message}')
                key = None
        self.map_key_by_id[map_id] = key
        return key

    # ----- actions
    def _rule_of(self, rule: dict, label: str) -> dict:
        """a rule of the format as an action of the tool writes one. What it lacks before it can be compared
        is kept as not compared, with why, and said: the plan is never refused for it"""
        out = {key: copy.deepcopy(value) for key, value in rule.items()}
        column = rule.get('source') or rule.get('target') or ''
        compare = rule.get('compare') or 'same'

        def ignored(reason: str, said: str) -> dict:
            self.note(f'{label}: the rule of {column} {said}')
            return {**{key: rule[key] for key in ('source', 'target', 'note') if rule.get(key)}, 'compare': 'ignore', 'reason': reason}
        if compare != 'ignore' and not rule.get('target'):
            return ignored(REASON_TARGET_NONE, 'names no column of the target: kept as not compared')
        if compare == 'lookup' and (rule.get('lookup') or {}).get('by') == 'record' and _match_is_open(rule['lookup'].get('match')):
            return ignored(REASON_RECORD_OPEN, 'compares the records its lookup refers to without naming their columns: kept as not compared')
        if compare == 'choice' and (rule.get('choice') or {}).get('by') == 'map':
            said = rule['choice'].get('map') or {}
            if said.get('ref'):
                key = self.map_take(said['ref'])
                if not key:
                    name = said.get('name') or said['ref']
                    return ignored(REASON_MAP_MISSING.format(name=name), f'goes through the option set mapping {name}, which the pack does not hold: kept as not compared')
                out['choice'] = {'by': 'map', 'map': {'from': 'plan', 'key': key}}
            else:
                out['choice'] = {'by': 'map', 'map': {'from': 'inline', 'optionList': copy.deepcopy(said.get('optionList') or []), 'onMissing': said.get('onMissing') or 'fail'}}
        return out

    def _action_of(self, resource: dict) -> Optional[dict]:
        """an action of the format as the tool writes one, its sides tables of the plan; None (said) when a
        side has no table of the plan to read"""
        label = _label(resource)
        out: Dict[str, Any] = {'kind': resource.get('check') or CHECK_ROW_COMPARE, 'name': resource.get('name') or ''}
        for side in SIDE_LIST:
            table = (resource.get(side) or {}).get('table')
            table_id = self.table_id.get((self.param_by_side[side], table['logical'])) if table else None
            if not table_id:
                self.note(f'the action {label} was left out: its {side} table {"was not taken into the plan" if table else "is not chosen"}')
                return None
            out[side] = {'table': table_id}
        for key in ('filter', 'targetFilter', 'rowSet', 'batchSize'):
            if resource.get(key) not in (None, {}, ''):
                out[key] = copy.deepcopy(resource[key])
        if out['kind'] == CHECK_ROW_COMPARE:
            out['identify'] = {'from': 'inline', **copy.deepcopy(resource.get('identify') or {'by': 'guid'})}
            out['column'] = {'from': 'inline', 'columnList': [self._rule_of(rule, label) for rule in resource.get('columnList') or []]}
        if resource.get('isDisabled'):
            out['isDisabled'] = True
        # what the input says of an action beside its name: the tool keeps one note
        note = '\n'.join(part for part in (resource.get('description'), resource.get('note')) if part)
        if note:
            out['note'] = note
        return out

    def actions_write(self, action_list: List[dict]) -> None:
        """the actions written into the plan, in the order given; one the tool refuses is said and the rest go on"""
        self.tables_take(action_list)
        for resource in action_list:
            action = self._action_of(resource)
            if not action:
                continue
            try:
                taken = {one.get('id') for one in self.plan.data.get('actionList') or []}
                aid = resource['id'] if self.is_id_kept and resource.get('id') and resource['id'] not in taken else id_new()
                action_write(self.plan, aid, action_check(action), self.resolver)
                self.added.append(aid)
            except (DmtError, ValueError, KeyError, TypeError) as error:
                self.note(f'the action {_label(resource)} was left out: {getattr(error, "message", None) or error}')


# ---------- a plan of the pack made a migration check plan

class _ActionTranslation(_Translation):
    """the translation of one action that goes into no plan: nothing is written anywhere"""

    def __init__(self, table_id: Dict[Tuple[str, str], str], note_list: List[str], param_by_side: Optional[Dict[str, str]] = None):
        self.note_list = note_list
        self.table_id = table_id
        self.param_by_side = dict(param_by_side or {side: side for side in SIDE_LIST})

    def map_take(self, map_id: str) -> Optional[str]:
        # no plan holds a mapping kept as a resource: the rule naming one is kept as not compared, and said
        return None


def table_definition_of(table: dict) -> dict:
    """a table of the format as a table of a plan describes one (its names, its columns): what whoever runs
    an action outside a plan makes its tables of"""
    return _definition_of(table)


def action_translate(action: dict, table_id: Dict[Tuple[str, str], str], note_list: List[str], param_by_side: Optional[Dict[str, str]] = None) -> Optional[dict]:
    """**One action of the format as the action the Migration check runs, for no plan** (a table comparison
    run as a function: dmt/plugins/table_compare/compare_run.py): its rules, its key, its conditions
    translated as those of a pack are, here and nowhere else.

        table_id        { (side, logical name): the id of the table the caller made for it }
        param_by_side   the parameter each side is read through (none: `source`, `target`)

    A rule going through a mapping kept as a resource is kept as not compared (the caller copies such a
    mapping into the rule first, when it has it). What was left out or decided is added to note_list;
    None: the action has no table"""
    return _ActionTranslation(table_id, note_list, param_by_side)._action_of(action)


def _option_of(option: Optional[dict], note_list: List[str], label: str) -> dict:
    """the options of a plan of the format as the tool takes them: one beyond what the tool allows is brought to its bound, said"""
    out = {}
    for key, value in (option or {}).items():
        if key not in OPTION_LIMIT or not isinstance(value, int) or isinstance(value, bool):
            note_list.append(f'{label}: the option {key} is not one the Migration check has: left out')
            continue
        low, high = OPTION_LIMIT[key]
        kept = min(max(value, low), high)
        if kept != value:
            note_list.append(f'{label}: the option {key} ({value}) is beyond what the Migration check takes: {kept}')
        out[key] = kept
    return out


def _plan_make(project, pack: dict, resource: dict, file_name: str, note_list: List[str]) -> dict:
    find = pack_find(pack)
    label = _label(resource)
    side_name = {side: str((resource.get(side) or {}).get('name') or '') for side in SIDE_LIST}
    param_list: List[dict] = []
    for side in SIDE_LIST:
        param_list.append(_param_check(project, {'id': side, 'type': 'database', 'database': None, **({'label': side_name[side]} if side_name[side] else {})}, [one['id'] for one in param_list]))
    # what the input called its two sides: said, since nothing here is bound to a database yet
    side_text = ' · '.join(f'{side}: {side_name[side]}' + (f' ({resource[side]["note"]})' if (resource.get(side) or {}).get('note') else '') for side in SIDE_LIST if side_name[side])
    description = '\n'.join(part for part in (resource.get('description') or '', f'As the input names its databases: {side_text}' if side_text else '') if part)
    note = '\n'.join(part for part in (resource.get('note') or '', f'Imported from {file_name or "a pack"} (Migration check input).') if part)
    pid = id_new()
    name = label
    partition = folder_for(project, references_of(KIND_PLAN, {'paramList': param_list}), f'the check plan {name}')
    data = document_of({'name': name, 'description': description, 'note': note, 'paramList': param_list, 'option': _option_of(resource.get('option'), note_list, label), 'timeCreated': time_now()})
    plan = CheckPlan.of_new(project, pid, partition, data)
    translation = _Translation(plan, pack, file_name, {side: side for side in SIDE_LIST}, note_list)
    action_list = []
    for ref in resource.get('actionList') or []:
        action = find(KIND_ACTION, ref['id'])
        if not action:
            note_list.append(f'{label}: the action {ref.get("name") or ref["id"]} is not in the pack: left out')
            continue
        action_list.append(action)
    translation.actions_write(action_list)
    project.workspace.put(KIND_PLAN, pid, document_of(plan.data), partition=partition, lang='json', name=name, path_list=[plan_path(pid)], note=f'imported from {file_name or "a pack"}')
    scope_count = _scopes_make(project, pid, pack, resource, file_name, note_list)
    made = CheckPlan(project, pid)
    return {'id': pid, 'name': name, 'path': plan_path(pid), 'actionCount': len(made.data.get('actionList') or []), 'tableCount': len(made.table_list),
            'choiceMapCount': len(made.data.get('choiceMapList') or []), 'scopeCount': scope_count}


def _scopes_make(project, pid: str, pack: dict, resource: dict, file_name: str, note_list: List[str], made_by_id: Optional[Dict[str, str]] = None) -> int:
    """the scopes a plan of the pack names made scopes of the new plan's own, named by its parameters; saved
    into the version just made, so the plan is as made with nothing left unsaved. A scope the pack lacks:
    said, nothing narrowed. made_by_id: those made for a version before (a versioned plan), made once.
    Answers how many were made"""
    from dmt.scope.scope_store import scope_create
    find = pack_find(pack)
    label = _label(resource)
    made_by_id = made_by_id if made_by_id is not None else {}
    patch_by_side: Dict[str, dict] = {}
    for side, said in (resource.get('scope') or {}).items():
        for scope_type, ref in said.items():
            scope = find(KIND_SCOPE, ref['id'])
            if not scope:
                note_list.append(f'{label}: the scope {ref.get("name") or ref["id"]} of the {side} is not in the pack: it narrows nothing')
                continue
            if scope.get('type') != scope_type:
                note_list.append(f'{label}: the scope {_label(scope)} is not a scope of {"tables" if scope_type == "table" else "option sets"}: it narrows nothing')
                continue
            if scope['id'] not in made_by_id:
                try:
                    made = scope_create(project, pid, scope_type, _label(scope), copy.deepcopy(scope.get('itemList') or []), scope.get('description') or '',
                                        extra={'groupList': copy.deepcopy(scope.get('groupList') or []), 'from': {'file': file_name or 'a pack', 'time': time_now()}})
                    made_by_id[scope['id']] = made['id']
                except DmtError as error:
                    note_list.append(f'{label}: the scope {_label(scope)} was not taken: {error.message}')
                    continue
            patch_by_side.setdefault(side, {})[SCOPE_KEY_BY_TYPE[scope_type]] = {'holder': pid, 'scope': made_by_id[scope['id']]}
    if not patch_by_side:
        return 0
    for side, patch in patch_by_side.items():
        param = next(one for one in CheckPlan(project, pid).param_list if one['id'] == side)
        plan_param_set(project, pid, {**param, **patch})
    # the parameters naming them go into the version just made: nothing is left as changes not saved
    CheckPlan(project, pid).save(note='imported')
    return len(made_by_id)


def _versioned_plan_make(project, pack: dict, resource: dict, file_name: str, note_list: List[str]) -> dict:
    """A versioned plan of the pack made a migration check plan in as many versions (the general version
    system keeps both): each version the translation of one of the input's, in their order, with its alias
    and its note. A table keeps its id from version to version, an action the id it has in the input, a
    scope is made once: the versions differ where the input's do. The latest is the version read"""
    from dmt.check.check_plan import plan_path as check_plan_path
    label = _label(resource)
    version_list = resource['versionList']
    pid = id_new()
    table_id_kept: Dict[Tuple[str, str], str] = {}
    scope_made: Dict[str, str] = {}
    partition = ''
    scope_count = 0
    for number, version in enumerate(version_list, 1):
        body = version['plan']
        flat = {**body, 'kind': INPUT_KIND_PLAN, 'id': resource['id'], 'name': body.get('name') or label}
        side_name = {side: str((body.get(side) or {}).get('name') or '') for side in SIDE_LIST}
        param_list: List[dict] = []
        for side in SIDE_LIST:
            param_list.append(_param_check(project, {'id': side, 'type': 'database', 'database': None, **({'label': side_name[side]} if side_name[side] else {})}, [one['id'] for one in param_list]))
        side_text = ' · '.join(f'{side}: {side_name[side]}' + (f' ({body[side]["note"]})' if (body.get(side) or {}).get('note') else '') for side in SIDE_LIST if side_name[side])
        description = '\n'.join(part for part in (body.get('description') or '', f'As the input names its databases: {side_text}' if side_text else '') if part)
        note = '\n'.join(part for part in (body.get('note') or '', f'Imported from {file_name or "a pack"} (Migration check input).') if part)
        partition = partition or folder_for(project, references_of(KIND_PLAN, {'paramList': param_list}), f'the check plan {label}')
        data = document_of({'name': flat['name'], 'description': description, 'note': note, 'paramList': param_list,
                            'option': _option_of(body.get('option'), note_list, label), 'timeCreated': time_now()})
        plan = CheckPlan.of_new(project, pid, partition, data)
        translation = _Translation(plan, pack, file_name, {side: side for side in SIDE_LIST}, note_list)
        translation.table_id_given = table_id_kept
        translation.is_id_kept = True
        translation.actions_write(body.get('actionList') or [])
        table_id_kept.update(translation.table_id)
        said_note = version.get('note') or (f'imported from {file_name or "a pack"}' if number == 1 else '')
        project.workspace.put(KIND_PLAN, pid, document_of(plan.data), partition=partition, lang='json', name=flat['name'], path_list=[check_plan_path(pid)],
                              note=said_note or f'version {number} of the input', mode='version')
        scope_count = _scopes_make(project, pid, pack, flat, file_name, note_list, scope_made) or scope_count
        if version.get('alias'):
            try:
                project.workspace.version_alias_set(pid, project.workspace.version_head(pid), version['alias'])
            except DmtError as error:
                note_list.append(f'{label}: the alias {version["alias"]} of version {number} was not given: {error.message}')
    made = CheckPlan(project, pid)
    return {'id': pid, 'name': made.data.get('name') or label, 'path': check_plan_path(pid), 'actionCount': len(made.data.get('actionList') or []), 'tableCount': len(made.table_list),
            'choiceMapCount': len(made.data.get('choiceMapList') or []), 'scopeCount': len(scope_made), 'versionCount': len(made.version_list())}


# ---------- actions of the pack added to a plan there is

def _param_by_side(plan: CheckPlan, said: Optional[dict]) -> Dict[str, str]:
    """which database parameter of the plan each side of the actions is assumed to be in: as said, else
    `source` and `target` when it has them, else its first two"""
    database_list = [one['id'] for one in plan.param_list if one.get('type') == 'database']
    said = said if isinstance(said, dict) else {}
    out = {}
    for index, side in enumerate(SIDE_LIST):
        named = str(said.get(side) or '')
        if named:
            if named not in database_list:
                raise invalid(f'{plan.data.get("name") or plan.id} has no database parameter {named} for the {side} tables: it has {", ".join(database_list) or "none"}')
            out[side] = named
        elif side in database_list and all(one in database_list for one in SIDE_LIST):
            out[side] = side
        elif len(database_list) >= len(SIDE_LIST):
            out[side] = database_list[index]
        else:
            raise invalid(f'{plan.data.get("name") or plan.id} has {len(database_list)} database parameter{"" if len(database_list) == 1 else "s"}: the actions of a pack read a source and a target, '
                          'so it needs two (or say which parameter each side is: paramBySide)')
    return out


def _into_add(project, pack: dict, into: str, picked: Optional[set], param_by_side: Optional[dict], file_name: str, note_list: List[str]) -> dict:
    plan = CheckPlan(project, str(into or ''))
    sides = _param_by_side(plan, param_by_side)
    find = pack_find(pack)
    # the actions picked, a plan picked standing for its actions in its order; none picked: every action of the pack
    action_list: List[dict] = []
    seen = set()

    def take(action: Optional[dict]) -> None:
        if action and action['id'] not in seen:
            seen.add(action['id'])
            action_list.append(action)
    for one in pack['resourceList']:
        if picked is not None and (one['kind'], one['id']) not in picked:
            continue
        if one['kind'] == KIND_VERSIONED_PLAN and picked is not None:
            # the actions its latest version holds
            for action in version_plan_of(one).get('actionList') or []:
                take({**action, 'kind': KIND_ACTION})
        elif one['kind'] == INPUT_KIND_PLAN and picked is not None:
            for ref in one.get('actionList') or []:
                found = find(KIND_ACTION, ref['id'])
                if not found:
                    note_list.append(f'{_label(one)}: the action {ref.get("name") or ref["id"]} is not in the pack: left out')
                take(found)
        elif one['kind'] == KIND_ACTION:
            take(one)
    if not action_list:
        raise invalid('the pack holds no action to add: choose actions of it, or make plans of it instead')
    translation = _Translation(plan, pack, file_name, sides, note_list)
    translation.actions_write(action_list)
    plan.write(f'actions imported from {file_name or "a pack"}')
    return {'id': plan.id, 'name': plan.data.get('name') or plan.id, 'path': plan_path(plan.id), 'addedList': translation.added, 'tableReusedList': translation.table_reused,
            'paramBySide': sides}


def input_import(project, data: bytes, file_name: str = '', mode: str = MODE_PLAN, into: str = '', pick_list: Optional[List[dict]] = None, param_by_side: Optional[dict] = None,
                 carried_list: Optional[List[str]] = None) -> dict:
    """The resources of a pack made resources of the Migration check: { planList, into?, carriedList, noteList }.
    mode plan: a new migration check plan per plan of the pack (those picked; none picked: all).
    mode into: the actions picked (none picked: every action of the pack) added to the plan `into`.
    mode base: nothing made of its plans and actions. carried_list: the base resources it carries taken in
    first, in every mode (carried_import)"""
    if mode not in MODE_LIST:
        raise invalid(f'a pack is imported as one of {", ".join(MODE_LIST)}: new plans of its plans, its actions into a plan there is, or the base resources it carries alone')
    pack = pack_read(data, file_name)
    picked = None
    if pick_list is not None:
        if not isinstance(pick_list, list) or any(not isinstance(one, dict) or not one.get('kind') or not one.get('id') for one in pick_list):
            raise invalid('what is picked of a pack is a list of { kind, id }')
        picked = {(str(one['kind']), str(one['id'])) for one in pick_list}
    note_list: List[str] = [f'{one["file"]} was not read: {one["why"]}' for one in pack['refusedList']] + list(pack['noteList'])
    if mode == MODE_BASE and not carried_list:
        raise invalid('nothing of the pack was chosen')
    if mode == MODE_INTO and not into:
        raise invalid('the actions of a pack are added to a migration check plan: name it (into)')
    plan_list = [one for one in pack['resourceList'] if one['kind'] in PLAN_KIND_SET and (picked is None or (one['kind'], one['id']) in picked)]
    if mode == MODE_PLAN and not plan_list:
        raise invalid('the pack holds no plan to make a migration check plan of: add its actions to a plan there is instead (mode: into)')
    carried = carried_import(project, pack, carried_list, note_list)
    if mode == MODE_BASE:
        return {'planList': [], 'carriedList': carried, 'noteList': note_list}
    if mode == MODE_INTO:
        return {'planList': [], 'into': _into_add(project, pack, into, picked, param_by_side, file_name, note_list), 'carriedList': carried, 'noteList': note_list}
    made_list = [_versioned_plan_make(project, pack, one, file_name, note_list) if one['kind'] == KIND_VERSIONED_PLAN else _plan_make(project, pack, one, file_name, note_list)
                 for one in plan_list]
    return {'planList': made_list, 'carriedList': carried, 'noteList': note_list}
