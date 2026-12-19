"""A migration check plan made of the actions of others (doc/chk_impl.md#a-plan-made-of-other-plans): actions
chosen from any of the plans of the workspace, in the order a person puts them, each under the name given
for the new plan. **The plans they come from are read, never followed and never changed**: the new plan is a
document of its own, holding everything its actions read.

    compose_source(project)         every plan with its actions in short: what there is to choose from
    plan_compose(project, …)        the plan made (or, is_preview, what would be made and what is to be known)

What goes with an action, each once in the new plan whatever many actions brought it:

    its databases      a database an action reads from is a parameter `source`, one it looks into a parameter
                       `target` (`source2`, … when the plans read several), reached as the plan it came from
                       reaches it. Two plans of one database share its parameter; binding_list points what the
                       actions read at another database
    its tables         as the action reads them. Two plans describing one table differently: **two versions of
                       the table**, each action reading the one it was written against
    the option sets    those its columns use, and the tables its lookups compared by their records refer to
    its mappings       the option set mappings its rules go through; two of one key holding something else: two
    its migration      when it takes its rules from a table map by reference, as a parameter
    plan

The scopes narrowing a parameter are not taken: they say what is of concern to the plan they were made for.
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from dmt.check.check_pipeline import pipeline_table_list
from dmt.check.check_plan import KIND_PLAN, PARAM_MIG_PLAN, CheckPlan, _param_check, action_write, column_getter, document_of, option_resolve, plan_get, plan_path
from dmt.core.error import DmtError, invalid, not_found
from dmt.core.isolation import folder_for, references_of
from dmt.core.resource import DatabaseStore, folder_describe
from dmt.plan.plan_document import plan_record_sorted
from dmt.plan.plan_table import choice_used_of, table_label, version_add, version_get, version_latest
from dmt.util.ids import id_new, name_default, time_now

SIDE_LIST = ('source', 'target')


def _side_said(resolver, database_name: Dict[str, str], ref: Optional[dict]) -> dict:
    """a side of an action in short: the table it reads, and the database the table is assumed to be in"""
    table = resolver.tables.get(str((ref or {}).get('table') or ''))
    if not table:
        return {'param': '', 'logical': '', 'name': '', 'database': '', 'databaseName': ''}
    definition = (version_get(table, (ref or {}).get('version')) or version_latest(table))['definition']
    database = str((resolver.param_by_id.get(table['param']) or {}).get('database') or '')
    return {'param': table['param'], 'logical': definition.get('logical') or '', 'name': definition.get('name') or definition.get('logical') or '',
            'database': database, 'databaseName': database_name.get(database, '')}


def _action_said(plan: CheckPlan, resolver, database_name: Dict[str, str], action: dict) -> dict:
    return {'id': action['id'], 'name': action.get('name') or resolver.action_label(action), 'isNamed': bool(action.get('name')), 'kind': action.get('kind') or 'row-compare',
            'isDisabled': bool(action.get('isDisabled')), **{side: _side_said(resolver, database_name, action.get(side)) for side in SIDE_LIST}}


def _database_name_by(project) -> Dict[str, str]:
    return {one['id']: one.get('name') or one['id'] for one in DatabaseStore(project).list()}


def compose_source(project) -> dict:
    """what there is to choose from: { planList: [{ id, name, partition, version, actionList: [{ id, name, kind,
    isDisabled, source, target }] }] }, the plans in their order, each as it is read now (its changes not saved
    included); nothing is resolved, so a workspace of many plans is listed at once"""
    database_name = _database_name_by(project)
    out = []
    for record in plan_record_sorted(project.workspace, KIND_PLAN):
        try:
            plan = CheckPlan(project, record['key'])
            resolver = plan.resolver()
            out.append({'id': plan.id, 'name': plan.data.get('name') or plan.id, **folder_describe(plan.partition), 'version': plan.version_info(),
                        'actionList': [_action_said(plan, resolver, database_name, one) for one in plan.data.get('actionList') or []]})
        except Exception as error:
            out.append({'id': record['key'], 'name': record.get('name') or record['key'], **folder_describe(record.get('partition')), 'actionList': [], 'problem': str(getattr(error, 'message', error))})
    return {'planList': out}


class _Composer:
    """the document of the new plan, filled action by action"""

    def __init__(self, project, binding_list: Optional[List[dict]]):
        self.project = project
        self.database_name = _database_name_by(project)
        self.binding_by_slot = {str(one.get('slot') or ''): one for one in binding_list or [] if isinstance(one, dict)}
        self.plan_by_id: Dict[str, CheckPlan] = {}
        self.resolver_by_id: Dict[str, Any] = {}
        self.note_list: List[str] = []
        # what the actions read, before and after a person pointed it elsewhere: { slot: { role, database, … } }
        self.slot_by_key: Dict[str, dict] = {}
        self.param_list: List[dict] = []
        self.param_by_slot: Dict[str, str] = {}
        self.param_by_target: Dict[Tuple[str, str], str] = {}
        self.mig_param_by_plan: Dict[str, str] = {}
        self.table_by: Dict[Tuple[str, str], dict] = {}
        self.place_by: Dict[Tuple[str, str, int, str], dict] = {}
        self.table_said_by: Dict[Tuple[str, str], str] = {}
        self.choice_by: Dict[Tuple[str, str], dict] = {}
        self.choice_said_by: Dict[Tuple[str, str], str] = {}
        self.map_list: List[dict] = []
        self.action_list: List[dict] = []
        self.said_list: List[dict] = []
        # the tables lookups find by name, as their plans hold them: [(param, logical, definition, plan)]
        self.referred_list: List[Tuple[str, str, dict, str]] = []

    def note(self, text: str) -> None:
        if text not in self.note_list:
            self.note_list.append(text)

    def plan(self, plan_id: str) -> Tuple[CheckPlan, Any]:
        if plan_id not in self.plan_by_id:
            self.plan_by_id[plan_id] = CheckPlan(self.project, plan_id)
            self.resolver_by_id[plan_id] = self.plan_by_id[plan_id].resolver()
        return self.plan_by_id[plan_id], self.resolver_by_id[plan_id]

    # ----- the parameters
    def _param_id(self, word: str) -> str:
        taken = {one['id'] for one in self.param_list}
        found, count = word, 2
        while found in taken:
            found, count = f'{word}{count}', count + 1
        return found

    def slot_of(self, plan: CheckPlan, param_id: str, role: str) -> str:
        """what an action reads through a parameter, as a person points it elsewhere: a database in a role.
        Bound to nothing, or to a database that is gone: parameters of one name are taken as one thing"""
        said = next((one for one in plan.param_list if one['id'] == param_id), None) or {}
        database = str(said.get('database') or '')
        return f'{role}:{database if database in self.database_name else "none." + param_id}'

    def param_database(self, plan: CheckPlan, param_id: str, role: str, plan_name: str) -> str:
        """the parameter of the new plan standing for a database parameter of a plan, as an action of it reads
        it (read from: source, looked into: target): one per database and role"""
        said = next((one for one in plan.param_list if one['id'] == param_id), None) or {}
        database = str(said.get('database') or '')
        is_there = database in self.database_name
        slot = self.slot_of(plan, param_id, role)
        found = self.slot_by_key.setdefault(slot, {'slot': slot, 'role': role, 'database': database if is_there else None,
                                                   'databaseName': self.database_name.get(database, ''), 'planList': [], 'actionCount': 0})
        if plan_name not in found['planList']:
            found['planList'].append(plan_name)
        if slot in self.param_by_slot:
            return self.param_by_slot[slot]
        binding = self.binding_by_slot.get(slot)
        bound = str(binding.get('database') or '') if binding is not None else (database if is_there else '')
        if bound and bound not in self.database_name:
            raise not_found(f'no database {bound}')
        found['bound'], found['boundName'] = bound or None, self.database_name.get(bound, '')
        target = (role, bound or slot)
        if target not in self.param_by_target:
            param: Dict[str, Any] = {'id': self._param_id(role), 'type': 'database', 'database': bound or None}
            if bound and bound == database:
                # reached as the plan it came from reaches it, when that still holds
                through = {key: said[key] for key in ('connection', 'pool', 'workerPerConnection') if said.get(key)}
                try:
                    param = _param_check(self.project, {**param, **through}, [])
                except DmtError as error:
                    self.note(f'{self.database_name[bound]} is reached through its first connection: {error.message}')
                    param = _param_check(self.project, param, [])
            else:
                param = _param_check(self.project, param, [])
            self.param_list.append(param)
            self.param_by_target[target] = param['id']
        self.param_by_slot[slot] = self.param_by_target[target]
        found['param'] = self.param_by_slot[slot]
        return self.param_by_slot[slot]

    def param_migration(self, plan: CheckPlan, param_id: str) -> str:
        said = next((one for one in plan.param_list if one['id'] == param_id), None) or {}
        key = str(said.get('plan') or f'none.{param_id}')
        if key not in self.mig_param_by_plan:
            record = self.project.workspace.record(key)
            param = {'id': self._param_id('migration'), 'type': PARAM_MIG_PLAN, 'plan': key if record else None}
            self.param_list.append(param)
            self.mig_param_by_plan[key] = param['id']
        return self.mig_param_by_plan[key]

    # ----- what an action reads
    def _choices_take(self, resolver, param_before: str, param: str, name_list: List[str], plan_name: str) -> None:
        there = resolver.choice_by(param_before)
        for name in name_list:
            choice = there.get(name)
            if not choice:
                continue
            key = (param, name)
            if key not in self.choice_by:
                self.choice_by[key] = {**copy.deepcopy(choice), 'param': param}
                self.choice_said_by[key] = plan_name
            elif [(one.get('value'), one.get('label')) for one in self.choice_by[key].get('optionList') or []] != [(one.get('value'), one.get('label')) for one in choice.get('optionList') or []]:
                self.note(f'the option set {name} has other options in {plan_name} than in {self.choice_said_by[key]}: the new plan keeps those of {self.choice_said_by[key]}')

    def table_take(self, plan: CheckPlan, resolver, table: dict, version: Any, param: str, plan_name: str) -> dict:
        """a version of a table of a plan taken into the new one: { table, version } there. A table of its
        name that is there already and says the same is it; one that says something else gets it as a version"""
        found = version_get(table, version) or version_latest(table)
        key = (plan.id, table['id'], found['number'], param)
        if key in self.place_by:
            return dict(self.place_by[key])
        definition = found['definition']
        logical = str(definition.get('logical') or '')
        at = (param, logical)
        if at not in self.table_by:
            made = {'id': id_new(), 'param': param, **({'note': table['note']} if table.get('note') else {}), 'from': copy.deepcopy(table.get('from') or {'kind': 'new', 'time': time_now()}),
                    'versionList': [{**copy.deepcopy(found), 'number': 1}]}
            self.table_by[at], self.table_said_by[at] = made, plan_name
            number = 1
        else:
            made = self.table_by[at]
            same = next((one for one in made['versionList'] if one['definition'] == definition), None)
            if same:
                number = same['number']
            else:
                number = version_add(made, definition, f'as {plan_name} describes it')['number']
                self.note(f'{table_label(table, found)} ({logical}) is described differently by {self.table_said_by[at]} and {plan_name}: kept as versions of one table, each action reading the one it was written against')
        self._choices_take(resolver, table['param'], param, choice_used_of(definition), plan_name)
        self.place_by[key] = {'table': made['id'], 'version': number}
        return dict(self.place_by[key])

    def _map_take(self, plan: CheckPlan, resolver, key: str, plan_name: str) -> str:
        """an option set mapping of a plan taken into the new one: its key there"""
        mapping = next((one for one in plan.data.get('choiceMapList') or [] if one.get('key') == key), None)
        if not mapping:
            return key
        body = {part: copy.deepcopy(value) for part, value in mapping.items() if part not in ('key', 'from')}
        for side in SIDE_LIST:
            ref = body.get(side) or {}
            if ref.get('param'):
                param = self.param_database(plan, str(ref['param']), side, plan_name)
                self._choices_take(resolver, str(ref['param']), param, [str(ref.get('choice') or '')], plan_name)
                body[side] = {**ref, 'param': param}
        taken = {one['key']: one for one in self.map_list}
        next_key, count = key, 2
        while next_key in taken:
            if {part: value for part, value in taken[next_key].items() if part != 'key'} == body:
                return next_key
            next_key, count = f'{key}-{count}', count + 1
        self.map_list.append({'key': next_key, **body})
        return next_key

    def action_take(self, plan_id: str, action_id: str, name: str) -> None:
        plan, resolver = self.plan(plan_id)
        plan_name = plan.data.get('name') or plan.id
        action = plan.action_find(action_id)
        if action is None:
            raise not_found(f'the plan {plan_name} has no action {action_id} any more')
        said = _action_said(plan, resolver, self.database_name, action)
        out = copy.deepcopy(action)
        out['name'] = name or action.get('name') or ''
        param_before = {}
        for side in SIDE_LIST:
            table = resolver.tables.get(str((action.get(side) or {}).get('table') or ''))
            if not table:
                raise invalid(f'the action {said["name"]} of {plan_name} reads a table its plan does not hold any more: put it right there, or leave it out')
            param_before[side] = table['param']
            param = self.param_database(plan, table['param'], side, plan_name)
            self.slot_by_key[self.slot_of(plan, table['param'], side)]['actionCount'] += 1
            out[side] = self.table_take(plan, resolver, table, (action.get(side) or {}).get('version'), param, plan_name)
        for key in ('identify', 'column'):
            if (out.get(key) or {}).get('from') == 'table-map':
                out[key]['param'] = self.param_migration(plan, str(out[key].get('param') or ''))
        for rule in (out.get('column') or {}).get('columnList') or []:
            ref = (rule.get('choice') or {}).get('map') or {}
            if ref.get('from') == 'plan':
                ref['key'] = self._map_take(plan, resolver, str(ref.get('key') or ''), plan_name)
            elif ref.get('from') == PARAM_MIG_PLAN:
                ref['param'] = self.param_migration(plan, str(ref.get('param') or ''))
            self._referred_take(plan, resolver, action, rule, param_before, plan_name)
        # its id is kept where it is free, so a version of the plan it came from is compared with it by it
        out['id'] = action_id if all(one['id'] != action_id for one in self.action_list) else id_new()
        self.action_list.append(out)
        self.said_list.append({**said, 'id': out['id'], 'action': action_id, 'plan': plan_id, 'planName': plan_name, 'nameBefore': said['name'], 'name': name or said['name']})

    def _referred_take(self, plan: CheckPlan, resolver, action: dict, rule: dict, param_before: Dict[str, str], plan_name: str) -> None:
        """the tables a lookup compared by its records refers to, taken with the action (a lookup finds its table by name)"""
        if rule.get('compare') == 'pipeline':
            for side in SIDE_LIST:
                said = action.get(side) or {}
                own = resolver.tables.get(str(said.get('table') or ''))
                for named in pipeline_table_list(rule, side, column_getter(resolver, own, said.get('version'))) if own else []:
                    self._referred_table_take(plan, resolver, param_before[side], side, named, plan_name)
            return
        lookup = rule.get('lookup') or {}
        if lookup.get('by') != 'record':
            return
        for side in SIDE_LIST:
            own = resolver.tables.get(str((action.get(side) or {}).get('table') or ''))
            definition = (version_get(own, (action.get(side) or {}).get('version')) or version_latest(own))['definition'] if own else {}
            column = next((one for one in definition.get('columnList') or [] if one.get('logical') == rule.get(side)), None) or {}
            named = (lookup.get('table') or {}).get(side) or (column.get('targetList') or [''])[0]
            if named:
                self._referred_table_take(plan, resolver, param_before[side], side, named, plan_name)

    def _referred_table_take(self, plan: CheckPlan, resolver, param_id: str, side: str, named: str, plan_name: str) -> None:
        table = resolver.tables.find(param_id, named)
        if table:
            param = self.param_database(plan, param_id, side, plan_name)
            self.table_take(plan, resolver, table, None, param, plan_name)
            self.referred_list.append((param, named, version_latest(table)['definition'], plan_name))

    def referred_check(self) -> None:
        """a lookup finds the latest version of a table: said when that is not the one its plan held"""
        for param, logical, definition, plan_name in self.referred_list:
            table = self.table_by.get((param, logical))
            if table and version_latest(table)['definition'] != definition:
                self.note(f'the lookups of {plan_name} referring to {logical} read it as its latest version describes it, which is not how {plan_name} did')

    def origin_text(self) -> str:
        """the plans its actions came from, as the note of the new plan says it: said, never followed"""
        count: Dict[str, int] = {}
        for one in self.said_list:
            count[one['plan']] = count.get(one['plan'], 0) + 1
        part = []
        for plan_id, number in count.items():
            plan = self.plan_by_id[plan_id]
            version = plan.version_info()
            part.append(f'{plan.data.get("name") or plan_id} (version {version["number"]}{", changes not saved" if plan.is_dirty else ""}: {number} action{"" if number == 1 else "s"})')
        return 'Made of actions of ' + ', '.join(part) + '.'


def plan_compose(project, action_list: List[dict], name: str = '', description: str = '', binding_list: Optional[List[dict]] = None, is_preview: bool = False) -> dict:
    """A migration check plan made of actions of others: action_list [{ plan, action, name? }] in the order they are
    to run, name: what it is called in the new plan (none: what it is called now). binding_list [{ slot, database }]:
    what the actions read, pointed at another database of the workspace (or at none), slot as the preview says it.

    is_preview: { actionList, databaseList, noteList, nameDefault, tableCount, choiceMapCount }, nothing made. databaseList:
    [{ slot, role, database, databaseName, bound, boundName, param, planList, actionCount }]. noteList: what is to be
    known of it (a table two plans describe differently). Made: the plan (check/plan/get) with noteList"""
    if not action_list:
        raise invalid('a plan made of other plans takes one action at least: choose which')
    composer = _Composer(project, binding_list)
    for one in action_list:
        if not isinstance(one, dict) or not one.get('plan') or not one.get('action'):
            raise invalid('an action taken is { plan, action, name? }')
        composer.action_take(str(one['plan']), str(one['action']), str(one.get('name') or '').strip())
    composer.referred_check()
    name_made = name_default('Check plan', [record.get('name') for record in project.workspace.records(KIND_PLAN) if '.' not in record['key']])
    option = option_said(project, composer)
    data = document_of({'name': (name or '').strip() or name_made, 'description': description or '', 'note': composer.origin_text(), 'paramList': composer.param_list,
                        'tableList': list(composer.table_by.values()), 'choiceList': list(composer.choice_by.values()), 'option': option, 'choiceMapList': composer.map_list, 'timeCreated': time_now()})
    partition = folder_for(project, references_of(KIND_PLAN, {'paramList': composer.param_list}), f'the check plan {data["name"]}')
    pid = id_new()
    plan = CheckPlan.of_new(project, pid, partition, data)
    resolver = plan.resolver()
    for action in composer.action_list:
        action_write(plan, action['id'], action, resolver)
    if is_preview:
        return {'actionList': composer.said_list, 'databaseList': list(composer.slot_by_key.values()), 'noteList': composer.note_list, 'nameDefault': name_made,
                'tableCount': len(plan.table_list), 'choiceMapCount': len(composer.map_list), 'option': option}
    project.workspace.put(KIND_PLAN, pid, document_of(plan.data), partition=partition, lang='json', name=data['name'], path_list=[plan_path(pid)], note='made of other plans')
    return {**plan_get(project, pid), 'noteList': composer.note_list}


def option_said(project, composer: _Composer) -> dict:
    """the options of the new plan: what the plans say, where they say the same; where they differ, the first's, said"""
    out: Dict[str, Any] = {}
    said_by: Dict[str, str] = {}
    for plan in composer.plan_by_id.values():
        plan_name = plan.data.get('name') or plan.id
        for key, value in (plan.data.get('option') or {}).items():
            if value in (None, ''):
                continue
            if key not in out:
                out[key], said_by[key] = value, plan_name
            elif out[key] != value:
                composer.note(f'the option {key} is {out[key]} in {said_by[key]} and {value} in {plan_name}: the new plan takes {out[key]}')
    option_resolve(project, out)
    return out
