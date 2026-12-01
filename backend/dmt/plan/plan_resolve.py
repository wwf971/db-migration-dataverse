"""Resolving a plan against what it depends on (doc/dmt_core_plan.md#resolving), whatever kind of plan it
is: its database parameters followed, its own tables looked up, what each of its users (the actions of a
check plan, the table maps of a migration plan) expects of what it reads held against what it reads now,
every table held against its database as read. The kinds of plan resolve what is theirs on top of it
(dmt/check/check_plan.py PlanResolver, dmt/mig/mig_plan.py MapResolver).

What the plan says wrongly itself is a problem ({ level, where, message }); what is not found as expected
an abnormality besides (dmt/plan/plan_depend.py abnormal), said as a warning; never an exception.

    a database parameter   { id, type: database, database | None, tableScope?, choiceScope?, ... }
                           a name and a type, bound to a database (or to none), rebound at any time.
                           Its definitions are the plan's own tables assumed to be in it over the active
                           reading of its database (definition_merge): what a form offers; what is of
                           concern of it is those narrowed by the scopes it names (reading)
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from dmt.core.resource import DatabaseStore
from dmt.plan.plan_depend import SIDE_LIST, abnormal, column_change_list
from dmt.plan.plan_table import PlanTableSet, difference_text, table_difference, table_label, version_get, version_latest
from dmt.schema.database_object import DatabaseObject
from dmt.schema.snapshot_format import SchemaIndex
from dmt.scope.scope_set import reading_scoped
from dmt.util.fileio import hash_data


def definition_merge(external: Optional[dict], local: Optional[dict]) -> Optional[dict]:
    """The definitions of a database parameter, what a form offers of it: the plan's own tables and
    option sets assumed to be in it (local), over the active reading of the database it is bound to
    (external): { schema, tableTime, tableFrom, choiceFrom, meta } as a reading is, each table and
    option set saying where it is from (tableFrom[logical].tableId: a table of the plan). None when
    there is neither"""
    local = local or {}
    local_table, local_choice = list(local.get('tableList') or []), list(local.get('choiceList') or [])
    if external is None and not local_table and not local_choice:
        return None
    schema = (external or {}).get('schema') or {}
    table_set, choice_set = {one['logical'] for one in local_table}, {one['name'] for one in local_choice}
    table_list = [one for one in schema.get('tableList') or [] if one['logical'] not in table_set] + local_table
    choice_list = [one for one in schema.get('choiceList') or [] if one['name'] not in choice_set] + local_choice
    read_from = (external or {}).get('tableFrom') or {}
    table_from = {key: value for key, value in read_from.items() if key not in table_set}
    table_from.update({one['logical']: {'isPlan': True, 'tableId': one.get('tableId'), 'version': one.get('version'), 'isRead': one['logical'] in read_from} for one in local_table})
    choice_from = {key: value for key, value in ((external or {}).get('choiceFrom') or {}).items() if key not in choice_set}
    choice_from.update({one['name']: {'isPlan': True, **(one.get('from') or {})} for one in local_choice})
    meta_read = (external or {}).get('meta') or {}
    meta = {'hash': hash_data({'read': meta_read.get('hash'), 'plan': [[one['logical'], one.get('tableId'), one.get('version')] for one in local_table] + [[one['name'], (one.get('from') or {}).get('time')] for one in local_choice]}),
            'time': meta_read.get('time'), 'tableCount': len(table_list), 'choiceCount': len(choice_list), 'canvasCount': meta_read.get('canvasCount') or 0,
            'readTableCount': meta_read.get('tableCount') or 0, 'readChoiceCount': meta_read.get('choiceCount') or 0,
            'planTableCount': len(local_table), 'planChoiceCount': len(local_choice), 'isBound': external is not None}
    table_time = {key: value for key, value in ((external or {}).get('tableTime') or {}).items() if key not in table_set}
    return {'schema': {**schema, 'tableList': table_list, 'choiceList': choice_list}, 'tableTime': table_time, 'tableFrom': table_from, 'choiceFrom': choice_from, 'meta': meta}


class TableResolver:
    """a plan against what it is given: its database parameters followed, its own tables looked up, what
    a user of them expects held against them. WHO says how an abnormality names who meets it (the
    action of a check plan, the table map of a migration plan), WHO_WORD how a message says it"""

    WHO = 'action'
    WHO_WORD = 'action'
    PARAM_TYPE_LIST = ['database']

    def __init__(self, project, param_list: List[dict], table_list: Optional[List[dict]] = None, choice_list: Optional[List[dict]] = None):
        self.project = project
        self.param_list = list(param_list or [])
        self.param_by_id = {str(one.get('id')): one for one in self.param_list}
        self.problem_list: List[dict] = []
        self.abnormal_list: List[dict] = []
        self._external: Dict[str, Optional[dict]] = {}
        self._external_index: Dict[str, Optional[SchemaIndex]] = {}
        self.tables_set(table_list, choice_list)
        # the tables the users read (by table, the versions read), and those their lookups refer to:
        # what is drawn, held against the databases as read
        self.table_used: Dict[str, Dict[int, dict]] = {}
        self.table_referred: Dict[str, dict] = {}
        # a parameter its users cannot run through, and why (an abnormality of effect run)
        self.param_unrunnable: Dict[str, str] = {}
        # the user being resolved (who meets an abnormality), and why the last one resolved is left out
        self._now: Dict[str, Any] = {}
        self.left_out_why = ''

    def tables_set(self, table_list: Optional[List[dict]], choice_list: Optional[List[dict]]) -> None:
        """the plan's own tables and option sets, as they are now (again after one is taken into the plan)"""
        self.tables = PlanTableSet(table_list or [])
        self.choice_list = [dict(one) for one in choice_list or [] if isinstance(one, dict) and one.get('name')]
        self._definition: Dict[str, Optional[dict]] = {}
        self._index: Dict[str, Optional[SchemaIndex]] = {}
        self._reading: Dict[str, Optional[dict]] = {}

    def who(self) -> dict:
        """who meets an abnormality now: { action, actionName } or { map, mapName }"""
        return {self.WHO: self._now.get('id'), f'{self.WHO}Name': self._now.get('name')}

    def problem(self, level: str, where: str, message: str, **extra: Any) -> None:
        self.problem_list.append({'level': level, 'where': where, 'message': message, **extra})

    def abnormal_add(self, one: dict, where: str) -> None:
        """an abnormality met: kept, and said as a warning where it is"""
        self.abnormal_list.append({**one, 'where': where})
        self.problem('warning', where, one['message'], abnormal=one['kind'])

    @property
    def error_count(self) -> int:
        return sum(1 for one in self.problem_list if one['level'] == 'error')

    # ----- database parameters
    def external(self, param_id: str) -> Optional[dict]:
        """the active reading of the database a parameter is bound to: what a table is copied from and
        held against. None when it is bound to none, or nothing was read of it"""
        if param_id not in self._external:
            param = self.param_by_id.get(param_id) or {}
            found = None
            database_id = str(param.get('database') or '') if param.get('type') == 'database' else ''
            if database_id and DatabaseStore(self.project).folder.find(database_id):
                try:
                    found = DatabaseObject(self.project, database_id).reading_active()
                except Exception:
                    found = None
                if found is not None and not (found.get('schema') or {}).get('tableList') and not (found.get('schema') or {}).get('choiceList'):
                    found = None
            self._external[param_id] = found
        return self._external[param_id]

    def external_index(self, param_id: str) -> Optional[SchemaIndex]:
        if param_id not in self._external_index:
            external = self.external(param_id)
            self._external_index[param_id] = SchemaIndex(external['schema']) if external else None
        return self._external_index[param_id]

    def readable_of(self, param_id: str, definition: dict) -> dict:
        """A table of the plan as rows of it are read: what its database as read says no row answers (a
        column not valid for read: snapshot_format.column_unreadable_reason) marked so on its columns of
        the same name. That is the platform's, not the plan's: a table copied into the plan before its
        database was read with it learns it when the database is read again, its versions untouched. The
        definition itself when nothing is to be marked"""
        index = self.external_index(param_id)
        read = index.table(str(definition.get('logical') or '')) if index else None
        unreadable = {one['logical'] for one in (read or {}).get('columnList') or [] if one.get('isValidForRead') is False}
        if not any(one.get('logical') in unreadable and one.get('isValidForRead') is not False for one in definition.get('columnList') or []):
            return definition
        return {**definition, 'columnList': [{**one, 'isValidForRead': False} if one.get('logical') in unreadable else one for one in definition.get('columnList') or []]}

    def choice_list_of(self, param_id: str) -> List[dict]:
        return [one for one in self.choice_list if str(one.get('param') or '') == param_id]

    def definition(self, param_id: str) -> Optional[dict]:
        """the tables and option sets of a database parameter, what a form offers: the plan's own (the
        latest version of each table) over the active reading of the database it is bound to
        (definition_merge); None when there is neither"""
        if param_id not in self._definition:
            param = self.param_by_id.get(param_id) or {}
            found = None
            if param.get('type') == 'database':
                found = definition_merge(self.external(param_id), {'tableList': self.tables.definition_list(param_id), 'choiceList': self.choice_list_of(param_id)})
            self._definition[param_id] = found
        return self._definition[param_id]

    # the name callers of a reading know it by
    reading_all = definition

    def index(self, param_id: str) -> Optional[SchemaIndex]:
        if param_id not in self._index:
            found = self.definition(param_id)
            self._index[param_id] = SchemaIndex(found['schema']) if found else None
        return self._index[param_id]

    def reading(self, param_id: str) -> Optional[dict]:
        """What is of concern of a database parameter (doc/dmt_core_scope.md#of-concern): its definitions
        narrowed by the scopes it names: { schema, tableFrom, choiceFrom, meta, index, concern,
        problemList }; None when nothing is defined. What a form offers and what is suggested come
        from here. A scope that is gone, or keeps nothing, narrows nothing: said, never an empty side"""
        if param_id not in self._reading:
            param = self.param_by_id.get(param_id) or {}
            read = self.definition(param_id)
            found = None
            if read is not None:
                table_ref, choice_ref = param.get('tableScope'), param.get('choiceScope')
                found = reading_scoped(self.project, read, table_ref, choice_ref)
                lost = []

                def has_error(one: dict) -> bool:
                    return any(each['level'] == 'error' for each in one['problemList'])
                if has_error(found):
                    if table_ref and has_error(reading_scoped(self.project, read, table_ref, None)):
                        lost.append(('tableScope', table_ref))
                        table_ref = None
                        found = reading_scoped(self.project, read, table_ref, choice_ref)
                    if choice_ref and has_error(found):
                        lost.append(('choiceScope', choice_ref))
                        found = reading_scoped(self.project, read, table_ref, None)
                for key, ref in lost:
                    found['concern'][key] = {**ref, 'isMissing': True}
                found['lostList'] = lost
                found['index'] = SchemaIndex(found['schema'])
            self._reading[param_id] = found
        return self._reading[param_id]

    def param_describe_list(self) -> List[dict]:
        """the parameters with what each stands for, what is not as expected said: a database with its
        definitions (read and the plan's own) and what of them is of concern; another type as the kind of
        plan describes it (param_other_describe)"""
        out = []
        databases = DatabaseStore(self.project)
        for param in self.param_list:
            pid = str(param.get('id'))
            where = f'parameter {pid}'
            one = dict(param)
            if param.get('type') == 'database':
                database_id = str(param.get('database') or '')
                database = databases.folder.find(database_id) if database_id else None
                if not database_id:
                    one.update({'name': '', 'binding': 'none'})
                    self._unrunnable(pid, abnormal('binding-none', 'run', f'the parameter {pid} is bound to no database: bind it to one to run what reads through it', param=pid), where)
                elif not database:
                    one.update({'name': database_id, 'binding': 'missing', 'isMissing': True})
                    self._unrunnable(pid, abnormal('binding-missing', 'run', f'the database {database_id} the parameter {pid} is bound to is gone: bind it to another', param=pid,
                                                   expected={'database': database_id}), where)
                else:
                    database = databases.describe(database)
                    one.update({'name': database.get('name') or database['id'], 'isExample': bool(database.get('isExample')), 'api': database.get('api'), 'binding': 'bound'})
                    self._through_describe(param, one, database, where)
                definition = self.definition(pid)
                meta = (definition or {}).get('meta') or {}
                reading = self.reading(pid)
                # its database as read (what a table is copied from), and the plan's own tables assumed to be in it
                one['reading'] = {key: meta.get(key) for key in ('time', 'tableCount', 'choiceCount', 'canvasCount', 'hash', 'readTableCount', 'readChoiceCount', 'planTableCount', 'planChoiceCount')}
                one['reading']['isRead'] = self.external(pid) is not None
                one['planTable'] = {'tableCount': len(self.tables.of_param(pid)), 'choiceCount': len(self.choice_list_of(pid))}
                # what is of concern of it: everything defined, or what its scopes keep of it
                one['concern'] = (reading or {}).get('concern') or {'tableCount': 0, 'tableTotal': 0, 'choiceCount': 0, 'choiceTotal': 0}
                for key, ref in (reading or {}).get('lostList') or []:
                    self.abnormal_add(abnormal('scope-missing', 'none', f'the scope of its {"tables" if key == "tableScope" else "option sets"} of concern is gone or keeps nothing: it narrows nothing',
                                               param=pid, scope=ref.get('scope'), expected=dict(ref)), where)
                for said in (reading or {}).get('problemList') or []:
                    self.problem('warning' if said['level'] == 'error' else said['level'], where, said['message'])
            elif not self.param_other_describe(param, one, where):
                self.problem('error', where, f'a parameter is one of {self.PARAM_TYPE_LIST}')
            out.append(one)
        return out

    def param_other_describe(self, param: dict, one: dict, where: str) -> bool:
        """a parameter of another type than a database described into one: False when the kind of plan
        has no such type"""
        return False

    def _through_describe(self, param: dict, one: dict, database: dict, where: str) -> None:
        """what a bound database parameter is reached through: said by a kind of plan that reaches it
        itself (a check plan names its connections; a migration binds its accounts per execution)"""

    def _unrunnable(self, pid: str, one: dict, where: str) -> None:
        self.param_unrunnable.setdefault(pid, one['message'])
        self.abnormal_add(one, where)

    def table_elsewhere(self, database_id: str, logical: str) -> Optional[Tuple[dict, dict]]:
        """a table of a database known otherwise than by its reading (a kind of plan may know one through
        another parameter): (the table, from), or None"""
        return None

    # ----- what a user names
    def table_side(self, ref: Optional[dict], side: str, where: str) -> Optional[Tuple[dict, dict]]:
        """A table of the plan a user reads, and the version it reads: ({ param, database, databaseName,
        table, tableId, version, versionCount, from }, the definition of that version). None when it
        cannot be found: an abnormality when the plan has no such table or version (the user left out),
        an error when the table is assumed to be in no database parameter of the plan"""
        expected = ((self._now.get('expect') or {}).get(side) or {}).get('table') or {}
        table_id = str((ref or {}).get('table') or '')
        table = self.tables.get(table_id)
        if not table:
            self.abnormal_add(abnormal('table-missing', 'action', f'the {side} table {expected.get("name") or expected.get("logical") or table_id} is not a table of the plan: point the {self.WHO_WORD} at one of its tables',
                                       side=side, tableId=table_id or None, table=expected.get('logical') or None, expected=expected or None, **self.who()), where)
            return None
        version = version_get(table, (ref or {}).get('version'))
        if not version:
            self.abnormal_add(abnormal('version-missing', 'action', f'the {side} table {table_label(table)} has no version {(ref or {}).get("version")}: point the {self.WHO_WORD} at one of its versions',
                                       side=side, tableId=table['id'], table=version_latest(table)['definition'].get('logical'), version=(ref or {}).get('version'), param=table['param'],
                                       expected=expected or None, **self.who()), where)
            return None
        definition = version['definition']
        pid = table['param']
        param = self.param_by_id.get(pid)
        if not param or param.get('type') != 'database':
            self.problem('error', where, f'the {side} table {table_label(table, version)} is assumed to be in {pid or "nothing"}, which is no database parameter of the plan')
            return None
        self.table_used.setdefault(table['id'], {})[version['number']] = definition
        logical = str(definition.get('logical') or '')
        reading = self.reading(pid)
        if reading and not reading['index'].table(logical):
            scope = (reading.get('concern') or {}).get('tableScope') or {}
            self.problem('warning', where, f'the table {logical} is not among the tables of concern of the parameter {pid}: its scope {scope.get("text") or scope.get("name") or scope.get("scope") or ""} leaves it out')
        database = DatabaseStore(self.project).folder.find(str(param.get('database') or '')) or {}
        info = {'param': pid, 'database': param.get('database'), 'databaseName': database.get('name') or param.get('database') or pid,
                'table': {key: definition.get(key) for key in ('logical', 'name', 'entitySet', 'primaryId', 'primaryName')},
                'tableId': table['id'], 'version': version['number'], 'versionCount': len(table['versionList']), 'from': table.get('from')}
        return info, definition

    def table_read(self, param_id: str, logical: str) -> Optional[dict]:
        """a table of the plan assumed to be in a parameter, found by its logical name, of concern or
        not: the table a lookup refers to, whatever the scope of the plan says"""
        found = self.tables.find(param_id, logical)
        if not found:
            return None
        definition = version_latest(found)['definition']
        self.table_referred[found['id']] = definition
        return definition

    def choice_by(self, param_id: str) -> Dict[str, dict]:
        """the option sets of the plan's own assumed to be in a parameter, by name"""
        return {one['name']: one for one in self.choice_list_of(param_id)}

    def table_state_check(self, user_by_table: Dict[str, List[Tuple[str, str]]]) -> Dict[str, dict]:
        """every table of the plan a user reads (or a lookup refers to) held against its database as
        read, by its logical name: { tableId: { state, ...difference, text } } (plan_table.table_difference;
        state unknown: bound to nothing, or nothing read of it). Not there, or there with other columns,
        is an abnormality of effect none: said, nothing left out (the table may not be made yet: it is
        read from there when the plan runs). user_by_table: { tableId: [(id, name)] } of who reads it"""
        out: Dict[str, dict] = {}
        for table in self.tables.table_list:
            if table['id'] not in self.table_used and table['id'] not in self.table_referred:
                continue
            external = self.external(table['param'])
            version_number = max(self.table_used.get(table['id']) or {version_latest(table)['number']: None})
            definition = (version_get(table, version_number) or version_latest(table))['definition']
            logical = str(definition.get('logical') or '')
            if external is None:
                out[table['id']] = {'state': 'unknown', 'text': ''}
                continue
            read = self.external_index(table['param']).table(logical)
            found = table_difference(definition, read)
            found['text'] = difference_text(found)
            found['timeRead'] = (external.get('meta') or {}).get('time')
            out[table['id']] = found
            database = (DatabaseStore(self.project).folder.find(str((self.param_by_id.get(table['param']) or {}).get('database') or '')) or {}).get('name') or table['param']
            for uid, name in user_by_table.get(table['id']) or [('', '')]:
                detail = {'param': table['param'], 'tableId': table['id'], 'table': logical, 'version': version_number, self.WHO: uid or None, f'{self.WHO}Name': name or None}
                if found['state'] == 'not-read':
                    self.abnormal_add(abnormal('table-not-read', 'none', f'the table {logical} is not in {database} as read: not made there yet, or not read since. It is read from there when the plan runs', **detail),
                                      f'table {table_label(table)}')
                elif found['state'] == 'differs':
                    self.abnormal_add(abnormal('table-differs', 'none', f'the table {logical} of the plan differs from {database} as read: {found["text"]}', found=found, **detail), f'table {table_label(table)}')
        return out

    def _expect_check(self, user: dict, table_of: Dict[str, dict], param_of: Dict[str, str], where: str) -> None:
        """the columns a user expects, held against its tables as they are defined now: one there but not
        as expected (its type, its option set, the tables it refers to) is said, used still"""
        self._now['param'] = dict(param_of)
        for side in SIDE_LIST:
            # a table of another name than it was written for: it was moved to another table, or the
            # table renamed in the version it reads. Said; its columns are held against what it reads
            table_expected = ((user.get('expect') or {}).get(side) or {}).get('table') or {}
            logical_now = str(table_of[side].get('logical') or '')
            if table_expected.get('logical') and table_expected['logical'] != logical_now:
                self.abnormal_add(abnormal('table-changed', 'none', f'the {side} table is {logical_now}, and the {self.WHO_WORD} was written for {table_expected["logical"]}', param=param_of[side], side=side,
                                           tableId=str((user.get(side) or {}).get('table') or ''), table=logical_now, expected=table_expected, found={'logical': logical_now, 'name': table_of[side].get('name') or ''},
                                           **self.who()), where)
            column_by = {one['logical']: one for one in table_of[side].get('columnList') or []}
            for logical, expected in (((user.get('expect') or {}).get(side) or {}).get('column') or {}).items():
                found = column_by.get(logical)
                change_list = column_change_list(expected or {}, found) if found else []
                if change_list:
                    said = ', '.join(f'its {one["key"]} {one["expected"] or "none"} → {one["found"] or "none"}' for one in change_list)
                    self.abnormal_add(abnormal('column-changed', 'none', f'the {side} column {logical} is not as expected: {said}', param=param_of[side], side=side, table=table_of[side]['logical'],
                                               tableId=(self._now.get('tableId') or {}).get(side),
                                               column=logical, expected=expected, found={key: found.get(key) for key in ('name', 'type', 'choice', 'targetList') if found.get(key)},
                                               changeList=change_list, **self.who()), f'{where} · {logical}')

    def _missing(self, kind: str, at: str, message: str, side: Optional[str] = None, param: Optional[str] = None, use: Optional[str] = None,
                 isIgnored: bool = False, isReferred: bool = False, **detail: Any) -> None:
        """a dependency a user needs, not there: of a part of it (left out), of its key or of a condition
        of its rows (the user left out), of a part that uses nothing anyway (nothing left out)"""
        now = self._now
        effect = 'action' if use in ('key', 'filter') else 'none' if isIgnored else now.get('effect') or 'rule'
        side_param = (now.get('param') or {}).get(side) if side else None
        column = detail.pop('column', None)
        table = detail.pop('table', None)
        if not isReferred and side and table is None:
            table = (now.get('logical') or {}).get(side) or ((now.get('expect') or {}).get(side) or {}).get('table', {}).get('logical')
        if not isReferred and side and 'tableId' not in detail:
            detail['tableId'] = (now.get('tableId') or {}).get(side)
        expected = None
        if column and side and not isReferred:
            expected = (((now.get('expect') or {}).get(side) or {}).get('column') or {}).get(column)
        self.abnormal_add(abnormal(kind, effect, message, param=param or side_param, side=side, table=table, column=column, expected=expected or None,
                                   use=use, isReferred=isReferred or None, **self.who(), **detail),
                          f'{self.WHO_WORD} {now.get("name") or now.get("id")} · {at}')

    def _is_action_left_out(self, abnormal_before: int) -> bool:
        """whether what was met since abnormal_before leaves the user out (effect action)"""
        return any(one['effect'] == 'action' for one in self.abnormal_list[abnormal_before:])

    def _left_out(self, abnormal_before: int) -> None:
        found = next((one for one in self.abnormal_list[abnormal_before:] if one['effect'] == 'action'), None)
        self.left_out_why = found['message'] if found else ''
        return None
