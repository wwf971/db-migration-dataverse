"""The types of a program (../../README.md#the-type-set): declarations read from the folders it names, and
every question asked of them.

    TypeSet()
      load(folder, by)                every declaration of a folder (*.yaml), with who declares them
      declare(data, by, where)        one declaration given as data (a test, a program declaring in code)
      get(ref), list(), problems(), type_of(value)
      check(value, ref?)              the problems of a value, each at its place; none: it holds
      made_of(ref), reach(given, asked), part_list(value, asked, ref?)
      is_of(value, ref)               whether a value is of a type, a narrowed one included
      base_of(ref)                    the type whose format its values say: itself, or what a narrowed type follows
      given_where_asked(given, asked) whether, and how, a value of one type serves where another is asked for
      upgrade(value, to)              the value in a newer version: (value, problems)
      check_give(name, fn), upgrade_give(id, version_from, version_to, fn)   code given under a name

A type is named `{id}/{version}` everywhere (ref). What a declaration says wrongly is refused when it is read
(TypeDeclareError: a mistake of the program); what a value does not hold is a problem, never an exception.
"""
from __future__ import annotations

import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

from .type_schema import EVERY, place_join, place_value_list, schema_check, schema_keyword_problem, schema_part_list

DECLARE_FORMAT = 'types.type/1'
FORM_LIST = ['data', 'text', 'bytes', 'folder']
ID_PATTERN = re.compile(r'^[a-z][a-z0-9]*([.-][a-z0-9]+)*$')
KEY_LIST = ['format', 'id', 'version', 'label', 'description', 'form', 'lang', 'mediaType', 'schema', 'checkList', 'reads', 'readBy', 'file', 'fileList', 'narrows', 'where']
READ_WAY_LIST = ['same', 'upgrade']
WHERE_TEST_LIST = ['equals', 'in', 'exists']

HOW_SAME, HOW_UPGRADE, HOW_AS_OLDER, HOW_PART, HOW_NARROWED, HOW_NO = 'same', 'upgrade', 'as-older', 'part', 'narrowed', 'no'


class TypeDeclareError(Exception):
    """a declaration that does not read: a mistake of the program declaring it"""


def ref_of(type_id: str, version: int) -> str:
    return f'{type_id}/{version}'


def ref_parse(ref: Any) -> Optional[Tuple[str, int]]:
    """(id, version) of `id/version`; None when it is not written so"""
    if not isinstance(ref, str) or '/' not in ref:
        return None
    type_id, _, version = ref.rpartition('/')
    if not ID_PATTERN.match(type_id) or not version.isdigit() or int(version) < 1:
        return None
    return type_id, int(version)


def _declaration_read(data: Any, where: str) -> dict:
    def refuse(message: str):
        raise TypeDeclareError(f'{where}: {message}')

    if not isinstance(data, dict) or data.get('format') != DECLARE_FORMAT:
        refuse(f'no declaration of a type (format: {DECLARE_FORMAT})')
    for key in data:
        if key not in KEY_LIST:
            refuse(f'{key} is no key of a declaration ({", ".join(KEY_LIST)})')
    type_id, version = data.get('id'), data.get('version')
    if not isinstance(type_id, str) or not ID_PATTERN.match(type_id):
        refuse('id is lowercase words joined by dots and hyphens')
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        refuse('version is a whole number, 1 or more')
    one = {'id': type_id, 'version': version, 'ref': ref_of(type_id, version), 'label': str(data.get('label') or type_id), 'description': str(data.get('description') or '')}
    if data.get('narrows') is not None:
        for key in ('form', 'schema', 'checkList', 'reads', 'readBy', 'file', 'fileList', 'lang', 'mediaType'):
            if key in data:
                refuse(f'a narrowed type follows the type it narrows: it says no {key}')
        if not ref_parse(data['narrows']):
            refuse('narrows names a type, as id/version')
        where_list = data.get('where')
        if not isinstance(where_list, list) or not where_list:
            refuse('a narrowed type says where: the conditions its data meets')
        for test in where_list:
            if not isinstance(test, dict) or not isinstance(test.get('at'), str) or not test['at'].startswith('/') or EVERY in test['at'].split('/'):
                refuse('a condition says at: one place of the data, as /key/key')
            said = [key for key in test if key != 'at']
            if len(said) != 1 or said[0] not in WHERE_TEST_LIST:
                refuse(f'a condition says one of {", ".join(WHERE_TEST_LIST)}')
            if said[0] == 'in' and not isinstance(test['in'], list):
                refuse('in is a list of values')
            if said[0] == 'exists' and not isinstance(test['exists'], bool):
                refuse('exists is true or false')
        one.update({'narrows': data['narrows'], 'where': [dict(test) for test in where_list]})
        return one
    if 'where' in data:
        refuse('where is of a narrowed type (narrows)')
    form = data.get('form', 'data')
    if form not in FORM_LIST:
        refuse(f'form is one of {", ".join(FORM_LIST)}')
    one['form'] = form
    if form == 'data':
        schema = data.get('schema')
        if schema is None:
            refuse('a type of data says its schema')
        problem = schema_keyword_problem(schema)
        if problem:
            refuse(problem)
        one['schema'] = schema
    elif 'schema' in data:
        refuse(f'a schema is of data, not of {form}')
    if form == 'folder':
        file_list = data.get('fileList')
        if not isinstance(file_list, list) or not all(isinstance(each, dict) and isinstance(each.get('path'), str) and ref_parse(each.get('type')) for each in file_list):
            refuse('a folder says fileList: [{ path, type }]')
        one['fileList'] = [{'path': each['path'], 'type': each['type']} for each in file_list]
    elif 'fileList' in data:
        refuse('fileList is of a folder')
    lang = data.get('lang')
    if lang is not None:
        if not isinstance(lang, list) or not all(isinstance(each, str) for each in lang):
            refuse('lang is a list of languages')
        one['lang'] = list(lang)
    if data.get('mediaType') is not None:
        one['mediaType'] = str(data['mediaType'])
    check_list = data.get('checkList') or []
    if not isinstance(check_list, list) or not all(isinstance(each, str) and each for each in check_list):
        refuse('checkList is a list of names')
    one['checkList'] = list(check_list)
    reads = data.get('reads') or []
    if not isinstance(reads, list):
        refuse('reads is a list of { version, by }')
    one['reads'] = []
    for each in reads:
        if not isinstance(each, dict) or not isinstance(each.get('version'), int) or isinstance(each.get('version'), bool) or not 1 <= each['version'] < version:
            refuse('reads names versions before this one')
        if each.get('by') not in READ_WAY_LIST:
            refuse(f'reads says by: one of {", ".join(READ_WAY_LIST)}')
        one['reads'].append({'version': each['version'], 'by': each['by'], 'note': str(each.get('note') or '')})
    read_by = data.get('readBy') or []
    if not isinstance(read_by, list) or not all(isinstance(each, int) and not isinstance(each, bool) and 1 <= each < version for each in read_by):
        refuse('readBy is a list of versions before this one')
    one['readBy'] = list(read_by)
    file = data.get('file') or {}
    if not isinstance(file, dict):
        refuse('file is a map: { extension }')
    one['file'] = dict(file)
    return one


def _where_holds(value: Any, test: dict) -> bool:
    found = place_value_list(value, test['at'])
    if 'exists' in test:
        return bool(found) == test['exists']
    if not found:
        return False
    if 'equals' in test:
        return found[0]['value'] == test['equals']
    return found[0]['value'] in test['in']


def _where_said(test: dict) -> str:
    if 'exists' in test:
        return f'{test["at"]} is {"there" if test["exists"] else "not there"}'
    if 'equals' in test:
        return f'{test["at"]} is {test["equals"]}'
    return f'{test["at"]} is one of {", ".join(str(one) for one in test["in"])}'


class TypeSet:
    def __init__(self):
        self._by_ref: Dict[str, dict] = {}
        self._check_by_name: Dict[str, Callable[[Any], List[dict]]] = {}
        self._upgrade_by_step: Dict[Tuple[str, int, int], Callable[[Any], Any]] = {}

    # ---------- declared

    def declare(self, data: Any, by: str = '', where: str = 'a declaration') -> dict:
        one = _declaration_read(data, where)
        if one['ref'] in self._by_ref:
            raise TypeDeclareError(f'{where}: {one["ref"]} is declared already ({self._by_ref[one["ref"]]["declaredAt"]})')
        one.update({'by': by, 'declaredAt': where})
        self._by_ref[one['ref']] = one
        return one

    def load(self, folder: str, by: str = '') -> List[dict]:
        out = []
        for name in sorted(os.listdir(folder)):
            if not name.endswith('.yaml'):
                continue
            path = os.path.join(folder, name)
            try:
                with open(path, encoding='utf-8') as file:
                    data = yaml.safe_load(file)
            except (OSError, yaml.YAMLError) as error:
                raise TypeDeclareError(f'{path}: it does not read ({error})')
            out.append(self.declare(data, by, path))
        return out

    def get(self, ref: str) -> Optional[dict]:
        return self._by_ref.get(ref)

    def list(self) -> List[dict]:
        return [self._by_ref[ref] for ref in sorted(self._by_ref, key=lambda ref: (ref_parse(ref) or (ref, 0)))]

    def problems(self) -> List[dict]:
        """what the set as a whole lacks: a type named that no folder declares. Said, never refused"""
        out = []
        for one in self.list():
            named = [('narrows', one['narrows'])] if one.get('narrows') else []
            named += [('made of', part['type']) for part in self._made_of_own(one)]
            named += [('reads', ref_of(one['id'], each['version'])) for each in one.get('reads') or []]
            for how, ref in named:
                if ref not in self._by_ref:
                    out.append({'type': one['ref'], 'code': 'type-unknown', 'message': f'{one["ref"]} {how} {ref}, which is not declared here'})
        return out

    def check_give(self, name: str, fn: Callable[[Any], List[dict]]) -> None:
        self._check_by_name[name] = fn

    def upgrade_give(self, type_id: str, version_from: int, version_to: int, fn: Callable[[Any], Any]) -> None:
        self._upgrade_by_step[(type_id, version_from, version_to)] = fn

    def type_of(self, value: Any) -> Optional[str]:
        said = value.get('format') if isinstance(value, dict) else None
        return said if isinstance(said, str) and ref_parse(said) else None

    # ---------- narrowed types

    def base_of(self, ref: str) -> Optional[dict]:
        """the type whose format its values say: the type itself, or the one a narrowed type follows; None when
        it, or what it narrows, is not declared"""
        return self._base_of(ref)

    def _base_of(self, ref: str) -> Optional[dict]:
        """the type holding the format: the type itself, or what a narrowed type narrows (through several)"""
        seen = set()
        one = self._by_ref.get(ref)
        while one and one.get('narrows') and one['ref'] not in seen:
            seen.add(one['ref'])
            one = self._by_ref.get(one['narrows'])
        return one if one and not one.get('narrows') else None

    def _where_list_of(self, ref: str) -> List[dict]:
        """every condition a value of a narrowed type meets, its own and those of what it narrows"""
        out: List[dict] = []
        seen = set()
        one = self._by_ref.get(ref)
        while one and one.get('narrows') and one['ref'] not in seen:
            seen.add(one['ref'])
            out.extend(one['where'])
            one = self._by_ref.get(one['narrows'])
        return out

    def is_of(self, value: Any, ref: str) -> bool:
        base = self._base_of(ref)
        if not base:
            return False
        if base['form'] == 'data' and self.type_of(value) != base['ref']:
            return False
        return all(_where_holds(value, test) for test in self._where_list_of(ref))

    # ---------- made of

    def _made_of_own(self, one: dict) -> List[dict]:
        if one.get('narrows'):
            return []
        if one['form'] == 'folder':
            return [{'at': '/' + each['path'], 'type': each['type'], 'isMany': EVERY in each['path']} for each in one['fileList']]
        return [{'at': part['at'], 'type': part['type'], 'isMany': EVERY in part['at'].split('/')} for part in schema_part_list(one.get('schema'))]

    def made_of(self, ref: str) -> List[dict]:
        base = self._base_of(ref)
        return self._made_of_own(base) if base else []

    def _inside_list(self, ref: str) -> List[dict]:
        """every type inside a type, at any depth, each with its place: [{ at, type, isMany }]. A type met again
        on its own way down (a tree) is not walked a second time"""
        out: List[dict] = []

        def walk(here: str, at: str, is_many: bool, way: Tuple[str, ...]) -> None:
            for part in self.made_of(here):
                place = at + part['at']
                many = is_many or part['isMany']
                out.append({'at': place, 'type': part['type'], 'isMany': many})
                if part['type'] not in way:
                    walk(part['type'], place, many, way + (part['type'],))

        walk(ref, '', False, (ref,))
        return out

    def reach(self, given: str, asked: str) -> List[dict]:
        return [{'at': one['at'], 'isMany': one['isMany']} for one in self._inside_list(given) if one['type'] == asked]

    # ---------- versions

    def _read_chain(self, type_id: str, version_from: int, version_to: int) -> Optional[List[dict]]:
        """the steps bringing data of an older version to a newer one, through what each version says it reads:
        [{ from, to, by }], the shortest; None when no way is declared"""
        if version_from == version_to:
            return []
        best: Optional[List[dict]] = None
        todo: List[Tuple[int, List[dict]]] = [(version_to, [])]
        seen = {version_to}
        while todo:
            here, steps = todo.pop(0)
            declared = self._by_ref.get(ref_of(type_id, here))
            for each in (declared or {}).get('reads') or []:
                chain = [{'from': each['version'], 'to': here, 'by': each['by']}] + steps
                if each['version'] == version_from:
                    if best is None or len(chain) < len(best):
                        best = chain
                elif each['version'] > version_from and each['version'] not in seen:
                    seen.add(each['version'])
                    todo.append((each['version'], chain))
        return best

    def _direct(self, given: str, asked: str) -> dict:
        """how a value of one type serves for another without going inside it"""
        if given == asked:
            return {'how': HOW_SAME}
        base_given, base_asked = self._base_of(given), self._base_of(asked)
        if not base_given or not base_asked:
            missing = given if not base_given else asked
            return {'how': HOW_NO, 'why': f'{missing} is not declared here'}
        if base_given['id'] != base_asked['id']:
            return {'how': HOW_NO, 'why': f'{given} is no {asked}'}
        answer: Dict[str, Any]
        if base_given['version'] == base_asked['version']:
            answer = {'how': HOW_SAME}
        elif base_given['version'] < base_asked['version']:
            chain = self._read_chain(base_given['id'], base_given['version'], base_asked['version'])
            if chain is None:
                return {'how': HOW_NO, 'why': f'{base_asked["ref"]} does not say it reads {base_given["ref"]}'}
            answer = {'how': HOW_UPGRADE, 'chain': chain, 'isAsItIs': all(step['by'] == 'same' for step in chain)}
        elif base_asked['version'] in base_given['readBy']:
            answer = {'how': HOW_AS_OLDER}
        else:
            return {'how': HOW_NO, 'why': f'{base_given["ref"]} is newer than the {base_asked["ref"]} asked for, and says no reader of it reads it'}
        # a narrowed type asked for: whatever of its base is given serves when its data meets the conditions,
        # unless the type given says them already (it is the type asked for, or narrowed from it)
        where_asked = self._where_list_of(asked)
        where_given = self._where_list_of(given)
        if any(test not in where_given for test in where_asked):
            answer = {**answer, 'how': HOW_NARROWED, 'through': answer['how'], 'where': [_where_said(test) for test in where_asked if test not in where_given]}
        return answer

    def given_where_asked(self, given: str, asked: str) -> dict:
        direct = self._direct(given, asked)
        if direct['how'] != HOW_NO:
            return direct
        part_list = []
        for one in self._inside_list(given):
            inner = self._direct(one['type'], asked)
            if inner['how'] != HOW_NO:
                part_list.append({'at': one['at'], 'isMany': one['isMany'], 'type': one['type'], **inner})
        if part_list:
            return {'how': HOW_PART, 'partList': part_list, 'isMany': len(part_list) > 1 or part_list[0]['isMany']}
        return direct

    def part_list(self, value: Any, asked: str, ref: Optional[str] = None) -> List[dict]:
        """the parts of a value that serve where a type is asked for: [{ at, value, type }], the places as they are
        in this value. ref: the type of the value, when it does not say it itself"""
        given = ref or self.type_of(value)
        if not given:
            return []
        answer = self.given_where_asked(given, asked)
        if answer['how'] != HOW_PART:
            return []
        out = []
        for part in answer['partList']:
            for found in place_value_list(value, part['at']):
                if part['how'] != HOW_NARROWED or all(_where_holds(found['value'], test) for test in self._where_list_of(asked)):
                    out.append({'at': found['at'], 'value': found['value'], 'type': part['type']})
        return out

    def upgrade(self, value: Any, to: str) -> Tuple[Any, List[dict]]:
        """a value brought to a newer version of its type: (the value, problems). Nothing of the value given is changed"""
        given = self.type_of(value)
        target = self._by_ref.get(to)
        if not given or not target or target.get('narrows'):
            return value, [{'at': '', 'code': 'format-missing' if not given else 'type-unknown', 'type': to, 'message': 'the value says no type' if not given else f'{to} is not declared here'}]
        given_id, given_version = ref_parse(given)  # type: ignore[misc]
        if given_id != target['id']:
            return value, [{'at': '', 'code': 'format-other', 'type': to, 'message': f'{given} is no {target["id"]}'}]
        chain = self._read_chain(given_id, given_version, target['version'])
        if chain is None:
            return value, [{'at': '', 'code': 'version-unread', 'type': to, 'message': f'{to} does not say it reads {given}'}]
        out = value
        for step in chain:
            if step['by'] == 'upgrade':
                fn = self._upgrade_by_step.get((given_id, step['from'], step['to']))
                if not fn:
                    return value, [{'at': '', 'code': 'upgrade-not-given', 'type': to,
                                    'message': f'the upgrade of {given_id} from /{step["from"]} to /{step["to"]} is not given here'}]
                out = fn(out)
            out = {**out, 'format': ref_of(given_id, step['to'])}
        return out, []

    # ---------- check

    def check(self, value: Any, ref: Optional[str] = None) -> List[dict]:
        asked = ref or self.type_of(value)
        if not asked:
            return [{'at': '', 'code': 'format-missing', 'type': '', 'message': 'it says no type (format: id/version)'}]
        declared = self._by_ref.get(asked)
        if not declared:
            return [{'at': '', 'code': 'type-unknown', 'type': asked, 'message': f'{asked} is not declared here'}]
        base = self._base_of(asked)
        if not base:
            return [{'at': '', 'code': 'type-unknown', 'type': asked, 'message': f'{asked} narrows a type that is not declared here'}]
        out = self._check_as(value, base, is_item=True)
        if not out:
            for test in self._where_list_of(asked):
                if not _where_holds(value, test):
                    out.append({'at': test['at'], 'code': 'where', 'type': asked, 'message': f'it is no {declared["label"].lower()}: {_where_said(test)} does not hold'})
        return out

    def _check_as(self, value: Any, declared: dict, is_item: bool, at: str = '') -> List[dict]:
        """a value checked as a type declares it. is_item: a thing of its own, which says its type; a part says nothing"""
        ref = declared['ref']
        if declared['form'] == 'text':
            return [] if isinstance(value, str) else [{'at': at, 'code': 'schema', 'type': ref, 'message': 'it is no text'}]
        if declared['form'] != 'data':
            return []
        if is_item:
            said = self.type_of(value)
            if not said:
                return [{'at': at, 'code': 'format-missing', 'type': ref, 'message': 'it says no type (format: id/version)'}]
            if said != ref:
                said_id, said_version = ref_parse(said)  # type: ignore[misc]
                if said_id != declared['id']:
                    return [{'at': at, 'code': 'format-other', 'type': ref, 'message': f'it says it is {said}, not {ref}'}]
                older = self._by_ref.get(said)
                if said_version > declared['version']:
                    if declared['version'] in ((older or {}).get('readBy') or []):
                        return self._check_as(value, older, True, at)  # type: ignore[arg-type]
                    return [{'at': at, 'code': 'version-newer', 'type': ref, 'message': f'it is {said}, newer than the {ref} read here'}]
                if not older or self._read_chain(declared['id'], said_version, declared['version']) is None:
                    return [{'at': at, 'code': 'version-unread', 'type': ref, 'message': f'it is {said}, which {ref} does not read any more'}]
                # an older version: checked as that version declares it
                return self._check_as(value, older, True, at)

        def part_check(part_ref: str, part_value: Any, part_at: str) -> List[dict]:
            part_base = self._base_of(part_ref)
            if not part_base:
                return [{'at': part_at, 'code': 'type-unknown', 'type': part_ref, 'message': f'{part_ref} is not declared here: this part is not checked'}]
            found = self._check_as(part_value, part_base, False, part_at)
            if not found:
                for test in self._where_list_of(part_ref):
                    if not _where_holds(part_value, test):
                        found.append({'at': part_at + test['at'], 'code': 'where', 'type': part_ref, 'message': f'{_where_said(test)} does not hold'})
            return found

        out = []
        for problem in schema_check(declared['schema'], value, at, part_check):
            out.append(problem if 'code' in problem else {'at': problem['at'], 'code': 'schema', 'type': ref, 'message': problem['message']})
        for name in declared['checkList']:
            fn = self._check_by_name.get(name)
            if not fn:
                out.append({'at': at, 'code': 'check-not-given', 'type': ref, 'message': f'the check {name} is not given here: it is not checked'})
                continue
            if any(problem['code'] == 'schema' for problem in out):
                continue  # a check reads what the schema promises
            for problem in fn(value) or []:
                out.append({'at': at + str(problem.get('at') or ''), 'code': 'check', 'type': ref, 'message': str(problem.get('message') or name)})
        return out
