"""The operators of a column (doc/dmt_core_mig_plan.md#operators): what a step of `stepList` does to a
value on its way from a source column to a target column. An option set map is inlined by the plan as
the step `map` ({ map: { from: to }, onMissing }).

A step is `{ op, name?, description?, ...its parameters }`. The ops the views of cloud-dev-vis know
stay what they are: `text` describes a step in words and changes nothing (the plan lists it as a note, so nobody
takes it for done), `mapping` and `choice` map values, `abandon` drops the column. The type
db-migration.project-real adds the ops that do something, each a pure function of the value (and the
row), so a verification computes again exactly what the load wrote.

A step refusing a value raises RowError: the row goes to the dead letters with the reason, as a row
the target refused does.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional


class RowError(Exception):
    """a row that cannot be carried over as it is: the reason goes to the dead letters"""


def _text(value) -> Optional[str]:
    return None if value is None else str(value)


def op_text(value, step, row):
    return value


def op_trim(value, step, row):
    return value.strip() if isinstance(value, str) else value


def op_lower(value, step, row):
    return value.lower() if isinstance(value, str) else value


def op_upper(value, step, row):
    return value.upper() if isinstance(value, str) else value


def op_digits(value, step, row):
    """only the digits: 090-1234-5678 -> 09012345678"""
    if value is None:
        return None
    return re.sub(r'[^0-9]', '', str(value))


def op_replace(value, step, row):
    if value is None:
        return None
    pattern, repl = str(step.get('pattern') or ''), str(step.get('with') or '')
    if step.get('isRegex'):
        return re.sub(pattern, repl, str(value))
    return str(value).replace(pattern, repl)


def op_truncate(value, step, row):
    if value is None:
        return None
    return str(value)[:int(step.get('length') or 0)]


def op_check_length(value, step, row):
    """refuses a text longer than max: the row is a dead letter, to be fixed at the source"""
    limit = int(step.get('max') or 0)
    if value is not None and limit and len(str(value)) > limit:
        raise RowError(f'{step.get("name") or "check-length"}: {len(str(value))} characters, more than {limit}')
    return value


def op_check_required(value, step, row):
    if value is None or value == '':
        raise RowError(f'{step.get("name") or "check-required"}: the value is empty')
    return value


def op_format(value, step, row):
    """a text built from a template: {value}, and {column} for any column read from the source row"""
    template = str(step.get('template') or '{value}')

    def fill(found):
        name = found.group(1)
        got = value if name == 'value' else row.get(name)
        return '' if got is None else str(got)
    return re.sub(r'\{([A-Za-z0-9_]+)\}', fill, template)


def op_default(value, step, row):
    return step.get('value') if value is None or value == '' else value


def op_const(value, step, row):
    return step.get('value')


def op_null_if_empty(value, step, row):
    return None if value == '' else value


def op_number(value, step, row):
    if value is None or value == '':
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise RowError(f'{step.get("name") or "number"}: not a number: {value}')


def op_integer(value, step, row):
    if value is None or value == '':
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        raise RowError(f'{step.get("name") or "integer"}: not an integer: {value}')


def op_string(value, step, row):
    return _text(value)


def op_upn(value, step, row):
    """DOMAIN\\user -> user@domain, the form of a user name online; domainMap names the domain of each
    on-premises domain, domain the one for all"""
    if value is None:
        return None
    text = str(value)
    if '\\' not in text:
        return text.lower() if step.get('isLower', True) else text
    domain, user = text.split('\\', 1)
    mapped = (step.get('domainMap') or {}).get(domain) or (step.get('domainMap') or {}).get(domain.upper()) or step.get('domain')
    if not mapped:
        raise RowError(f'{step.get("name") or "upn"}: no domain for {domain}')
    out = f'{user}@{mapped}'
    return out.lower() if step.get('isLower', True) else out


def _map_apply(value, table: Dict[str, Any], step: dict, what: str):
    if value is None:
        return None
    key = str(value)
    if key in table:
        return table[key]
    on_missing = step.get('onMissing') or 'fail'
    if on_missing == 'null':
        return None
    if on_missing == 'keep':
        return value
    raise RowError(f'{step.get("name") or what}: no value maps {value}')


def op_mapping(value, step, row):
    """a mapping written in the step: rows [{ key, value }]"""
    table = step.get('map')
    if table is None:
        table = {str(one.get('key')): one.get('value') for one in step.get('rows') or []}
    return _map_apply(value, table, step, 'mapping')


def op_choice(value, step, row):
    """a mapping of option sets, which the plan resolved into map { from: to }"""
    return _map_apply(value, step.get('map') or {}, step, 'choice')


def op_abandon(value, step, row):
    return None


OP_BY_NAME: Dict[str, Callable] = {
    'text': op_text,
    'map': op_choice,
    'trim': op_trim,
    'lower': op_lower,
    'upper': op_upper,
    'digits': op_digits,
    'replace': op_replace,
    'truncate': op_truncate,
    'check-length': op_check_length,
    'check-required': op_check_required,
    'format': op_format,
    'default': op_default,
    'const': op_const,
    'null-if-empty': op_null_if_empty,
    'number': op_number,
    'integer': op_integer,
    'string': op_string,
    'upn': op_upn,
    'mapping': op_mapping,
    'choice': op_choice,
    'abandon': op_abandon,
}

# the ops that only describe: the plan lists them as notes
OP_DESCRIPTIVE = {'text'}


def step_list_apply(value: Any, step_list: List[dict], row: dict) -> Any:
    for step in step_list or []:
        fn = OP_BY_NAME.get(step.get('op'))
        if fn is None:
            raise RowError(f'unknown operator {step.get("op")}')
        value = fn(value, step, row)
    return value


def step_check(step: dict) -> Optional[str]:
    """what is wrong with a step, for the plan's problems; None when nothing"""
    op = step.get('op')
    if op not in OP_BY_NAME:
        return f'unknown operator {op}'
    if op == 'replace' and not step.get('pattern'):
        return 'replace names no pattern'
    if op == 'truncate' and not step.get('length'):
        return 'truncate names no length'
    if op == 'check-length' and not step.get('max'):
        return 'check-length names no max'
    if op == 'upn' and not (step.get('domainMap') or step.get('domain')):
        return 'upn names no domain (domainMap or domain)'
    if op in ('default', 'const') and 'value' not in step:
        return f'{op} names no value'
    return None
