"""Values compared (doc/dmt_impl_etl_ops.md#comparing-values): whether two values are the same, as
their type means it, and where a value stands among the others of its type. Used wherever a value
read of a database is held against another: a record found in the target by a migration (the same,
or a conflict), a column judged by a check action, a condition of a row filter.

    type_class_of     the type class of a column type: what the operators and the filters are declared for
    value_equal       the same value: empty is empty, a time as a time, a number as a number, an id without case
    value_order       a value as something that can be ordered with the others of its type class
"""
from __future__ import annotations

from typing import Any, Optional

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
