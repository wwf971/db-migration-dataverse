"""The operators of a value (doc/dmt_impl_etl_ops.md): what a step of a pipeline does to a value on
its way from a source column to a target column. A pipeline is a list of steps (`stepList`), applied
in order; whoever has values to carry over or to compare uses it: the table maps of a migration
schema (a column copied through its steps), the plan compiled from them, the check actions (the
value a target column is expected to hold).

    step            { op, name?, description?, ...the parameters of its operator }
    step_list_apply the value after every step; a step refusing it raises RowError
    step_check      what is wrong with a step as it is written (an error of whoever holds it)
    step_type_problem   an operator used on a column it is not for (a warning)
    step_list_is_abandoned   the pipeline carries nothing over: it holds the operator abandon

The operators are declared once, in etl_op.yaml (label, group, the type classes they are for, their
parameters), which the renderer reads too; each has its function here, `op_{id}` (a pure function of
the value and of the row), so a check computes again exactly what a migration wrote.

Start reading at step_list_apply; the functions of the operators follow.
"""
from __future__ import annotations

import datetime
import os
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional

import yaml

DECLARE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'etl_op.yaml')


class RowError(Exception):
    """a value a step refuses: the row cannot be carried over (or judged) as it is, and says why"""


def step_list_apply(value: Any, step_list: List[dict], row: Optional[dict] = None) -> Any:
    """the value after every step of a pipeline, in order. row: the columns read of the same row,
    for the operators that look beside the value (format)"""
    row = row or {}
    for step in step_list or []:
        fn = OP_BY_NAME.get(step.get('op'))
        if fn is None:
            raise RowError(f'unknown operator {step.get("op")}')
        value = fn(value, step, row)
    return value


# ---------- the declaration

def _declare_read() -> dict:
    with open(DECLARE_FILE, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


_DECLARE = _declare_read()
OP_DECLARE_LIST: List[dict] = _DECLARE['opList']
OP_DECLARE_BY_ID: Dict[str, dict] = {one['id']: one for one in OP_DECLARE_LIST}
FILTER_OP_DECLARE_LIST: List[dict] = _DECLARE['filterOpList']
TYPE_CLASS_DECLARE_LIST: List[dict] = _DECLARE['typeClassList']
OP_GROUP_DECLARE_LIST: List[dict] = _DECLARE['groupList']


def op_declare_list() -> List[dict]:
    """the operators as declared, for whoever lists them (etl/op/list)"""
    return [dict(one) for one in OP_DECLARE_LIST]


# ---------- the operators

def _text(value) -> Optional[str]:
    return None if value is None else str(value)


def _name(step: dict) -> str:
    return str(step.get('name') or step.get('op') or '')


def op_text(value, step, row):
    return value


def op_trim(value, step, row):
    return value.strip() if isinstance(value, str) else value


def op_collapse_space(value, step, row):
    return re.sub(r'\s+', ' ', value).strip() if isinstance(value, str) else value


def op_lower(value, step, row):
    return value.lower() if isinstance(value, str) else value


def op_upper(value, step, row):
    return value.upper() if isinstance(value, str) else value


# full-width letters, digits and signs (U+FF01 to U+FF5E) and the full-width space, to their half-width forms
_HALF_BY_FULL = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
_HALF_BY_FULL[0x3000] = 0x20
_FULL_BY_HALF = {half: full for full, half in _HALF_BY_FULL.items()}
_KANA_HALF_REGEX = re.compile('[｡-ﾟ]+')


def _kana_half_by_full() -> Dict[str, str]:
    """full-width katakana to half-width, a letter with a sound mark to two characters (ガ: ｶﾞ): the
    reverse of what Unicode's compatibility form makes of the half-width ones"""
    out: Dict[str, str] = {}
    for code in range(0xFF61, 0xFFA0):
        half = chr(code)
        full = unicodedata.normalize('NFKC', half)
        if len(full) == 1:
            out.setdefault(full, half)
        for mark in ('ﾞ', 'ﾟ'):
            joined = unicodedata.normalize('NFKC', half + mark)
            if len(joined) == 1:
                out.setdefault(joined, half + mark)
    return out


_KANA_HALF_BY_FULL = _kana_half_by_full()


def op_half_width(value, step, row):
    """全角→半角: letters, digits, signs and the space; katakana too with isKana"""
    if not isinstance(value, str):
        return value
    out = value.translate(_HALF_BY_FULL)
    if step.get('isKana'):
        out = ''.join(_KANA_HALF_BY_FULL.get(char, char) for char in out)
    return out


def op_full_width(value, step, row):
    """半角→全角: half-width katakana, a sound mark joined to its letter; letters, digits, signs and the space too with isAscii"""
    if not isinstance(value, str):
        return value
    out = _KANA_HALF_REGEX.sub(lambda found: unicodedata.normalize('NFKC', found.group(0)), value)
    if step.get('isAscii'):
        out = out.translate(_FULL_BY_HALF)
    return out


def op_nfkc(value, step, row):
    return unicodedata.normalize('NFKC', value) if isinstance(value, str) else value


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
    """refuses a text longer than max: the row fails, to be fixed at the source"""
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


def op_round(value, step, row):
    if value is None or value == '':
        return None
    try:
        digits = int(step.get('digits') or 0)
        out = round(float(value), digits)
    except (TypeError, ValueError):
        raise RowError(f'{_name(step)}: not a number: {value}')
    return int(out) if digits <= 0 else out


def zone_offset_of(text) -> datetime.timedelta:
    """the offset a zone is written as: +09, +09:00, -0530, UTC, nothing"""
    found = re.match(r'^\s*(?:utc|gmt|z)?\s*(?:([+-])(\d{1,2})(?::?(\d{2}))?)?\s*$', str(text or ''), re.IGNORECASE)
    if not found:
        raise RowError(f'not a zone: {text} (write +09, -05:30 or UTC)')
    if not found.group(1):
        return datetime.timedelta(0)
    minutes = int(found.group(2)) * 60 + int(found.group(3) or 0)
    return datetime.timedelta(minutes=minutes if found.group(1) == '+' else -minutes)


def time_parse(value) -> Optional[datetime.datetime]:
    """a time as a database answers it (2026-01-01T15:30:00Z, with or without a fraction or an offset); None when it is none"""
    if isinstance(value, datetime.datetime):
        return value
    text = str(value or '').strip()
    if not text:
        return None
    text = text.replace('Z', '+00:00').replace('z', '+00:00')
    # python 3.8 reads fractions of 3 or 6 digits only: the fraction is cut to the microsecond and padded
    found = re.match(r'^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2})?)(?:\.(\d+))?)?\s*([+-]\d{2}:?\d{2})?$', text)
    if not found:
        return None
    day, clock, fraction, offset = found.groups()
    clock = clock or '00:00:00'
    if len(clock) == 5:
        clock += ':00'
    built = f'{day}T{clock}' + (f'.{(fraction + "000000")[:6]}' if fraction else '')
    if offset:
        built += offset if ':' in offset else f'{offset[:3]}:{offset[3:]}'
    try:
        return datetime.datetime.fromisoformat(built)
    except ValueError:
        return None


def op_date_only(value, step, row):
    """a time as the date it falls on in a zone (UTC without one); a time that names no zone is taken as it is written"""
    if value is None or value == '':
        return None
    moment = time_parse(value)
    if moment is None:
        raise RowError(f'{_name(step)}: not a time: {value}')
    if moment.tzinfo is not None:
        moment = (moment.astimezone(datetime.timezone.utc) + zone_offset_of(step.get('zone'))).replace(tzinfo=None)
    return moment.date().isoformat()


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
    """a mapping of option sets, resolved into map { from: to }"""
    return _map_apply(value, step.get('map') or {}, step, 'choice')


def op_of_comparison(value, step, row):
    """a step only a comparison of a check runs, with the records and the option sets it reads (dmt/check/check_pipeline.py)"""
    raise RowError(f'{step.get("op")} is a step of a comparison of a check')


def op_abandon(value, step, row):
    return None


OP_BY_NAME: Dict[str, Callable] = {
    'text': op_text,
    'map': op_choice,
    'trim': op_trim,
    'collapse-space': op_collapse_space,
    'lower': op_lower,
    'upper': op_upper,
    'half-width': op_half_width,
    'full-width': op_full_width,
    'nfkc': op_nfkc,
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
    'round': op_round,
    'date-only': op_date_only,
    'upn': op_upn,
    'mapping': op_mapping,
    'choice': op_choice,
    'lookup': op_of_comparison,
    'option-label': op_of_comparison,
    'abandon': op_abandon,
}

# the ops that only describe: whoever runs a pipeline lists them as notes
OP_DESCRIPTIVE = {'text'}
# the op that carries nothing over: a column not migrated, a column not compared
OP_ABANDON = 'abandon'


# ---------- checking a pipeline as it is written

def step_check(step: dict, is_comparison: bool = False) -> Optional[str]:
    """what is wrong with a step as it is written (an error of whoever holds it); None when nothing.
    is_comparison: it is of a comparison of a check, which runs the steps reading records and labels too"""
    op = step.get('op')
    if op not in OP_BY_NAME:
        return f'unknown operator {op}'
    if not is_comparison and (OP_DECLARE_BY_ID.get(op) or {}).get('isComparison'):
        return f'{op} is a step of a comparison of a check (a column compared through steps), and of nothing else'
    if op == 'upn' and not (step.get('domainMap') or step.get('domain')):
        return 'upn names no domain (domainMap or domain)'
    for param in (OP_DECLARE_BY_ID.get(op) or {}).get('paramList') or []:
        if not param.get('isRequired'):
            continue
        key = param['key']
        # a value may be anything, nothing too, as long as it is said; another parameter is not left empty
        is_given = key in step if param.get('type') == 'value' else step.get(key) not in (None, '')
        if not is_given:
            return f'{op} names no {key}'
    if op == 'replace' and step.get('isRegex'):
        try:
            re.compile(str(step.get('pattern') or ''))
        except re.error as error:
            return f'replace: the pattern is no regular expression ({error})'
    if op == 'date-only':
        try:
            zone_offset_of(step.get('zone'))
        except RowError as error:
            return f'date-only: {error}'
    return None


def step_type_problem(step: dict, type_class: str) -> Optional[str]:
    """an operator used on a value of a type class it is not for (a warning); None when it fits, or
    when either says nothing of types"""
    type_list = (OP_DECLARE_BY_ID.get(step.get('op')) or {}).get('typeList')
    if not type_list or not type_class or type_class in type_list:
        return None
    return f'{step.get("op")} is for {" or ".join(type_list)} values, and the column holds a {type_class}'


def step_type_class_after(step: dict, type_class: str) -> str:
    """the type class of a value once a step is through: what the next step works on"""
    op = step.get('op')
    if op in ('string', 'format', 'upn', 'digits', 'date-only', 'option-label'):
        return 'text'
    if op in ('number', 'integer', 'round'):
        return 'number'
    if op in ('map', 'mapping', 'choice', 'const', 'default', 'lookup'):
        return ''
    return type_class


def step_list_is_abandoned(step_list: Optional[List[dict]]) -> bool:
    """the pipeline carries nothing over: the column is not migrated, not compared (廃棄)"""
    return any(step.get('op') == OP_ABANDON for step in step_list or [])


def step_text(step: dict) -> str:
    """a step in a few words: its name, else the label of its operator, and its parameters"""
    declared = OP_DECLARE_BY_ID.get(step.get('op')) or {}
    part = []
    for param in declared.get('paramList') or []:
        value = step.get(param['key'])
        if value in (None, '', False):
            continue
        if param.get('type') == 'boolean':
            part.append(param['label'])
        elif isinstance(value, dict):
            part.append(f'{len(value)} values')
        else:
            part.append(str(value))
    head = step.get('name') or declared.get('label') or step.get('op') or ''
    return f'{head} ({", ".join(part)})' if part else str(head)


def step_list_text(step_list: Optional[List[dict]]) -> str:
    return ' → '.join(step_text(step) for step in step_list or [])


# ---------- what a pipeline reads besides its value

TEMPLATE_COLUMN_REGEX = re.compile(r'\{([A-Za-z0-9_]+)\}')


def step_list_column_list(step_list: Optional[List[dict]]) -> List[str]:
    """the other columns of the row a pipeline reads: those a format template names (a check names them in its expectations, a table map of a migration in its own)"""
    out: List[str] = []
    for step in step_list or []:
        if step.get('op') == 'format':
            out.extend(name for name in TEMPLATE_COLUMN_REGEX.findall(str(step.get('template') or '')) if name != 'value')
    return out
