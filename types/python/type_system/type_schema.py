"""The schema of a type (../../README.md#the-schema): what data of a type must hold, in a small fixed part of
JSON Schema and one keyword of its own, `$type` (the value at this place is of another type).

    schema_keyword_problem(schema)      the first thing a schema says outside the language, in words; '' when it
                                        holds. Asked when a declaration is read: a keyword one implementation
                                        checks and another passes over would make them answer differently
    schema_check(schema, value, at, part_check)   the problems of a value against a schema, each at its place:
                                        [{ at, message }]. part_check(ref, value, at) answers the problems of a
                                        part (a place the schema gives to another type)
    schema_part_list(schema)            the places a schema gives to another type: [{ at, type }], `*` standing
                                        for every element of a list and every value of a map
    place_join(at, key)                 a place under another: /lineList + 2 -> /lineList/2

A place is written as a path from the top of the value: '' the value itself, /address, /lineList/2/product.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional

TYPE_NAME_LIST = ['object', 'array', 'string', 'number', 'integer', 'boolean', 'null']
KEYWORD_LIST = ['type', 'properties', 'required', 'additionalProperties', 'items', 'minItems', 'maxItems', 'enum', 'const', 'pattern',
                'minLength', 'maxLength', 'minimum', 'maximum', 'anyOf', 'description', '$type']
EVERY = '*'


def place_join(at: str, key: Any) -> str:
    return f'{at}/{key}'


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_whole(value: Any) -> bool:
    return (isinstance(value, int) and not isinstance(value, bool)) or (isinstance(value, float) and value.is_integer())


def _name_of(value: Any) -> str:
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'boolean'
    if isinstance(value, dict):
        return 'object'
    if isinstance(value, list):
        return 'array'
    if isinstance(value, str):
        return 'string'
    if _is_number(value):
        return 'integer' if _is_whole(value) else 'number'
    return type(value).__name__


def _is_of_name(value: Any, name: str) -> bool:
    if name == 'number':
        return _is_number(value)
    if name == 'integer':
        return _is_number(value) and _is_whole(value)
    return _name_of(value) == name


def _said(value: Any) -> str:
    """a value as a message says it: short, a text in quotes"""
    if isinstance(value, str):
        return f'"{value}"' if len(value) <= 40 else f'"{value[:37]}..."'
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (dict, list)):
        return 'a map' if isinstance(value, dict) else 'a list'
    return str(value)


def schema_keyword_problem(schema: Any, at: str = '') -> str:
    where = at or 'the schema'
    if not isinstance(schema, dict):
        return f'{where} is no map of keywords'
    for key in schema:
        if key not in KEYWORD_LIST:
            return f'{where} says {key}, which is no keyword of the schema language ({", ".join(KEYWORD_LIST)})'
    if '$type' in schema:
        if not isinstance(schema['$type'], str) or not schema['$type']:
            return f'{where}: $type names a type, as id/version'
        other = [key for key in schema if key not in ('$type', 'description')]
        if other:
            return f'{where}: a place given to another type ($type) says nothing else of it ({", ".join(other)})'
        return ''
    said = schema.get('type')
    if said is not None:
        for name in (said if isinstance(said, list) else [said]):
            if name not in TYPE_NAME_LIST:
                return f'{where}: type is one of {", ".join(TYPE_NAME_LIST)}, or a list of them'
    if 'properties' in schema:
        if not isinstance(schema['properties'], dict):
            return f'{where}: properties is a map of keys'
        for key, one in schema['properties'].items():
            problem = schema_keyword_problem(one, f'{at}/properties/{key}')
            if problem:
                return problem
    if 'required' in schema and not (isinstance(schema['required'], list) and all(isinstance(one, str) for one in schema['required'])):
        return f'{where}: required is a list of keys'
    extra = schema.get('additionalProperties')
    if extra is not None and not isinstance(extra, bool):
        problem = schema_keyword_problem(extra, f'{at}/additionalProperties')
        if problem:
            return problem
    if 'items' in schema:
        problem = schema_keyword_problem(schema['items'], f'{at}/items')
        if problem:
            return problem
    if 'anyOf' in schema:
        if not isinstance(schema['anyOf'], list) or not schema['anyOf']:
            return f'{where}: anyOf is a list of shapes'
        for index, one in enumerate(schema['anyOf']):
            problem = schema_keyword_problem(one, f'{at}/anyOf/{index}')
            if problem:
                return problem
    if 'enum' in schema and not isinstance(schema['enum'], list):
        return f'{where}: enum is a list of values'
    if 'pattern' in schema:
        try:
            re.compile(schema['pattern'])
        except (re.error, TypeError):
            return f'{where}: pattern is no regular expression'
    for key in ('minItems', 'maxItems', 'minLength', 'maxLength'):
        if key in schema and not (isinstance(schema[key], int) and not isinstance(schema[key], bool) and schema[key] >= 0):
            return f'{where}: {key} is a whole number, 0 or more'
    for key in ('minimum', 'maximum'):
        if key in schema and not _is_number(schema[key]):
            return f'{where}: {key} is a number'
    return ''


def schema_check(schema: dict, value: Any, at: str = '', part_check: Optional[Callable[[str, Any, str], List[dict]]] = None) -> List[dict]:
    out: List[dict] = []

    def say(message: str) -> None:
        out.append({'at': at, 'message': message})

    if '$type' in schema:
        return part_check(schema['$type'], value, at) if part_check else []
    said = schema.get('type')
    if said is not None:
        name_list = said if isinstance(said, list) else [said]
        if not any(_is_of_name(value, name) for name in name_list):
            wanted = ' or '.join(('an ' if name[0] in 'aeiou' else 'a ') + name if name != 'null' else 'null' for name in name_list)
            say(f'{_said(value)} is {_article(_name_of(value))}: it is {wanted}')
            return out
    if 'const' in schema and value != schema['const']:
        say(f'{_said(value)} is not {_said(schema["const"])}')
    if 'enum' in schema and value not in schema['enum']:
        say(f'{_said(value)} is none of {", ".join(_said(one) for one in schema["enum"])}')
    if isinstance(value, str):
        if 'pattern' in schema and not re.search(schema['pattern'], value):
            say(f'{_said(value)} is not written as {schema["pattern"]}')
        if 'minLength' in schema and len(value) < schema['minLength']:
            say(f'{_said(value)} has {len(value)} characters: it has at least {schema["minLength"]}')
        if 'maxLength' in schema and len(value) > schema['maxLength']:
            say(f'{_said(value)} has {len(value)} characters: it has at most {schema["maxLength"]}')
    if _is_number(value):
        if 'minimum' in schema and value < schema['minimum']:
            say(f'{_said(value)} is under {schema["minimum"]}')
        if 'maximum' in schema and value > schema['maximum']:
            say(f'{_said(value)} is over {schema["maximum"]}')
    if isinstance(value, dict):
        named = schema.get('properties') or {}
        for key in schema.get('required') or []:
            if key not in value:
                out.append({'at': at, 'message': f'{key} is missing'})
        extra = schema.get('additionalProperties')
        for key, one in value.items():
            if key in named:
                out.extend(schema_check(named[key], one, place_join(at, key), part_check))
            elif extra is False:
                out.append({'at': place_join(at, key), 'message': f'{key} is no key of it'})
            elif isinstance(extra, dict):
                out.extend(schema_check(extra, one, place_join(at, key), part_check))
    if isinstance(value, list):
        if 'minItems' in schema and len(value) < schema['minItems']:
            say(f'it holds {len(value)}: it holds at least {schema["minItems"]}')
        if 'maxItems' in schema and len(value) > schema['maxItems']:
            say(f'it holds {len(value)}: it holds at most {schema["maxItems"]}')
        if 'items' in schema:
            for index, one in enumerate(value):
                out.extend(schema_check(schema['items'], one, place_join(at, index), part_check))
    if 'anyOf' in schema:
        answer_list = [schema_check(one, value, at, part_check) for one in schema['anyOf']]
        if all(answer_list):
            # none of the shapes holds: the one nearest to holding says why
            out.extend(min(answer_list, key=len))
    return out


def _article(name: str) -> str:
    return name if name == 'null' else ('an ' if name[0] in 'aeiou' else 'a ') + name


def schema_part_list(schema: Any, at: str = '') -> List[dict]:
    if not isinstance(schema, dict):
        return []
    if '$type' in schema:
        return [{'at': at, 'type': schema['$type']}]
    out: List[dict] = []
    for key, one in (schema.get('properties') or {}).items():
        out.extend(schema_part_list(one, place_join(at, key)))
    if isinstance(schema.get('additionalProperties'), dict):
        out.extend(schema_part_list(schema['additionalProperties'], place_join(at, EVERY)))
    if 'items' in schema:
        out.extend(schema_part_list(schema['items'], place_join(at, EVERY)))
    for one in schema.get('anyOf') or []:
        for part in schema_part_list(one, at):
            if part not in out:
                out.append(part)
    return out


def place_value_list(value: Any, at: str) -> List[dict]:
    """the values of a value at a place, `*` taken as every element or value there: [{ at, value }], the places
    said as they are in this value. A place the value does not have gives none"""
    found = [{'at': '', 'value': value}]
    for step in [one for one in at.split('/') if one != '']:
        after: List[dict] = []
        for one in found:
            here = one['value']
            if step == EVERY:
                if isinstance(here, list):
                    after.extend({'at': place_join(one['at'], index), 'value': each} for index, each in enumerate(here))
                elif isinstance(here, dict):
                    after.extend({'at': place_join(one['at'], key), 'value': each} for key, each in here.items())
            elif isinstance(here, dict) and step in here:
                after.append({'at': place_join(one['at'], step), 'value': here[step]})
            elif isinstance(here, list) and step.isdigit() and int(step) < len(here):
                after.append({'at': place_join(one['at'], step), 'value': here[int(step)]})
        found = after
    return found
