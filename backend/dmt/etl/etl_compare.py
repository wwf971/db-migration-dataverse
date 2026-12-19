"""Values compared (doc/dmt_impl_etl_ops.md#comparing-values): whether two values are the same, as
their type means it, and where a value stands among the others of its type. Used wherever a value
read of a database is held against another: a record found in the target by a migration (the same,
or a conflict), a column judged by a check action, a condition of a row filter.

    type_class_of     the type class of a column type: what the operators and the filters are declared for
    value_equal       the same value: empty is empty, a time as a time, a number as a number, an id without case
    value_same_as     the same value, both read as one type class first: values of different types held together
    value_contains    a text contained in another
    value_order       a value as something that can be ordered with the others of its type class
"""
from __future__ import annotations

import re
from typing import Any, Optional, Tuple

from dmt.etl.etl_op import TYPE_CLASS_DECLARE_LIST, time_parse
from dmt.schema.snapshot_format import LOOKUP_TYPE_SET

# the type class of each column type of Dataverse, as etl_op.yaml declares them (typeClassList)
TYPE_CLASS_BY_TYPE = {kind: one['id'] for one in TYPE_CLASS_DECLARE_LIST for kind in one['typeList']}
TYPE_CLASS_LIST = [one['id'] for one in TYPE_CLASS_DECLARE_LIST]


def type_class_of(column_type: Optional[str]) -> str:
    """the type class of a column type of Dataverse; '' for one the operators say nothing of"""
    return TYPE_CLASS_BY_TYPE.get(str(column_type or ''), '')


def is_empty(value: Any) -> bool:
    return value is None or value == ''


def value_equal(expected: Any, actual: Any, kind: str = '') -> bool:
    """the same value, as the type of the column (kind) means it: nothing and an empty text are one,
    two times are compared as moments, two numbers as numbers, two ids without case"""
    if is_empty(expected):
        return is_empty(actual)
    if kind == 'DateTime' and isinstance(expected, str) and isinstance(actual, str):
        a, b = time_parse(expected), time_parse(actual)
        if a is None or b is None:
            return expected == actual
        if a.tzinfo is None or b.tzinfo is None:
            return a.replace(tzinfo=None) == b.replace(tzinfo=None)
        return a == b
    if isinstance(expected, bool) or isinstance(actual, bool):
        return bool(expected) == bool(actual) if isinstance(expected, bool) and isinstance(actual, bool) else expected == actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return abs(float(expected) - float(actual)) < 1e-9
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.lower() == actual.lower() if kind in ({'Uniqueidentifier'} | LOOKUP_TYPE_SET) else expected == actual
    return expected == actual


# ---------- values of different types

NUMBER_REGEX = re.compile(r'^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$')
YES_SET, NO_SET = {'true', '1', 'yes'}, {'false', '0', 'no'}


def value_text(value: Any) -> str:
    """a value as a text another is held against: a whole number without a fraction, a yes-or-no as true or false"""
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return str(value)


def _value_read(value: Any, as_class: str) -> Any:
    """a value read as a type class; None when it is none of it (a text that is no number)"""
    if as_class == 'number':
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip()
        return float(text) if NUMBER_REGEX.match(text) else None
    if as_class == 'time':
        return time_parse(value) if isinstance(value, str) else None
    if as_class == 'boolean':
        text = value_text(value).strip().lower()
        return True if text in YES_SET else False if text in NO_SET else None
    if as_class == 'id':
        return str(value).strip().strip('{}').lower()
    return value_text(value)


def value_same_as(expected: Any, actual: Any, as_class: str) -> Tuple[bool, str]:
    """(the same value, the side that could not be read): the two read as a type class first (text, number, time,
    boolean, id), so a text holding 10.0 is the number 10. '' as value_equal holds two values no type is known of.
    Nothing and an empty text are one. A value that is none of the class is never the same as one that is: 'source' or
    'target' says which (the source first)"""
    if is_empty(expected) or is_empty(actual):
        return is_empty(expected) and is_empty(actual), ''
    if not as_class:
        return value_equal(expected, actual), ''
    a, b = _value_read(expected, as_class), _value_read(actual, as_class)
    if a is None or b is None:
        return (True, '') if value_text(expected) == value_text(actual) else (False, 'source' if a is None else 'target')
    if as_class == 'time':
        return value_equal(expected, actual, 'DateTime'), ''
    if as_class == 'number':
        return abs(a - b) < 1e-9, ''
    return a == b, ''


def value_contains(value: Any, part: Any) -> bool:
    """whether a value, as a text, holds another; nothing holds nothing, and only that"""
    if is_empty(value) or is_empty(part):
        return is_empty(value) and is_empty(part)
    return value_text(part) in value_text(value)


def value_order(value: Any, type_class: str):
    """a value as something ordered among the others of its type class: a number, a moment (UTC,
    naive), a text. None for nothing, or for a value that is not of the class"""
    if is_empty(value):
        return None
    if type_class in ('number', 'choice'):
        if isinstance(value, bool):
            return float(value)
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    if type_class == 'time':
        moment = time_parse(value)
        if moment is None:
            return None
        if moment.tzinfo is not None:
            import datetime
            moment = moment.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return moment
    if type_class == 'boolean':
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ('true', '1', 'yes')
    if type_class == 'id':
        return str(value).lower()
    return str(value)
