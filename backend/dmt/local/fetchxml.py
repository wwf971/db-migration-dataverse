"""A FetchXML query answered by the local database (doc/dmt_impl_connection.md#the-local-database), as
Dataverse answers one where a reader meets it: so a query is written, tried and tested with no
Dataverse at hand, and the mock Web API serves `?fetchXml=` from the same function.

    fetch_run(store, xml) -> { rowList, isMore, lookupKeyList, table }

    row            { value: { key: raw }, text: { key: what is shown } }
    key            a column of the first table by its logical name; of a linked table `alias.column`
                   (the alias of its link-entity, else `{table}{n}`); an aggregate or an attribute
                   given an alias by that alias
    text           the label of an option, the primary name of what a lookup refers to: what Dataverse
                   answers as the formatted value

What it knows: attributes (alias), all-attributes, filters of and / or nested, link-entity (inner, outer,
and the links that only keep rows: in, exists, any, not any), order, top, count and page, distinct,
aggregates (count, countcolumn, sum, avg, min, max) with groupby. The operators of a condition are
OPERATOR below; one it has no rule for is refused in words (a 400), never answered wrongly.
"""
from __future__ import annotations

import datetime
import re
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Tuple

from dmt.local.store import LocalDataverse, LocalError
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET

PAGE_SIZE_DEFAULT = 5000
NUMBER_TYPE_SET = {'Integer', 'BigInt', 'Decimal', 'Double', 'Money', 'Picklist', 'State', 'Status'}


def _refuse(message: str) -> LocalError:
    return LocalError(400, message, '0x80041103')


def _is_empty(value: Any) -> bool:
    return value is None or value == ''


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def _comparable(value: Any, column: Optional[dict]):
    """a value as it is compared: a number as a number, anything else as a text without case"""
    kind = (column or {}).get('type') or ''
    if kind in NUMBER_TYPE_SET or isinstance(value, (int, float)) and not isinstance(value, bool):
        number = _number(value)
        if number is not None:
            return (0, number)
    if kind == 'Boolean' or isinstance(value, bool):
        said = str(value).strip().lower()
        return (0, 1.0 if said in ('1', 'true') else 0.0)
    return (1, str(value).strip().lower())


def _like(pattern: str) -> 're.Pattern':
    out = ''
    for char in pattern:
        out += '.*' if char == '%' else '.' if char == '_' else re.escape(char)
    return re.compile(f'^{out}$', re.IGNORECASE | re.DOTALL)


def _day_of(value: Any) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _today() -> datetime.date:
    return datetime.datetime.utcnow().date()


def _compare(op: str) -> Callable[[Any, Any], bool]:
    return {'eq': lambda a, b: a == b, 'ne': lambda a, b: a != b, 'gt': lambda a, b: a > b, 'ge': lambda a, b: a >= b, 'lt': lambda a, b: a < b, 'le': lambda a, b: a <= b}[op]


# an operator: (how many values it takes: 0, 1, 2 or -1 for a list; judge(value, valueList, column, info))
def _op_compare(op: str):
    def judge(value, value_list, column, info) -> bool:
        if _is_empty(value):
            return False
        left, right = _comparable(value, column), _comparable(value_list[0], column)
        if left[0] != right[0]:
            left, right = (1, str(value).strip().lower()), (1, str(value_list[0]).strip().lower())
        return _compare(op)(left, right)
    return (1, judge)


def _op_text(test: Callable[[str, str], bool], is_not: bool = False):
    def judge(value, value_list, column, info) -> bool:
        if _is_empty(value):
            return False
        return test(str(value).lower(), str(value_list[0]).lower()) != is_not
    return (1, judge)


def _op_day(test: Callable[[datetime.date, datetime.date, int], bool], count: int = 0):
    def judge(value, value_list, column, info) -> bool:
        day = _day_of(value)
        if day is None:
            return False
        number = int(_number(value_list[0]) or 0) if count else 0
        return test(day, _today(), number)
    return (count, judge)


OPERATOR: Dict[str, Tuple[int, Callable]] = {
    'eq': _op_compare('eq'), 'gt': _op_compare('gt'), 'ge': _op_compare('ge'), 'lt': _op_compare('lt'), 'le': _op_compare('le'),
    'ne': (1, lambda value, value_list, column, info: _is_empty(value) or _comparable(value, column) != _comparable(value_list[0], column)),
    'neq': (1, lambda value, value_list, column, info: _is_empty(value) or _comparable(value, column) != _comparable(value_list[0], column)),
    'null': (0, lambda value, value_list, column, info: _is_empty(value)),
    'not-null': (0, lambda value, value_list, column, info: not _is_empty(value)),
    'like': (1, lambda value, value_list, column, info: not _is_empty(value) and bool(_like(str(value_list[0])).match(str(value)))),
    'not-like': (1, lambda value, value_list, column, info: _is_empty(value) or not _like(str(value_list[0])).match(str(value))),
    'begins-with': _op_text(lambda a, b: a.startswith(b)), 'not-begin-with': _op_text(lambda a, b: a.startswith(b), True),
    'ends-with': _op_text(lambda a, b: a.endswith(b)), 'not-end-with': _op_text(lambda a, b: a.endswith(b), True),
    'in': (-1, lambda value, value_list, column, info: not _is_empty(value) and _comparable(value, column) in {_comparable(one, column) for one in value_list}),
    'not-in': (-1, lambda value, value_list, column, info: _is_empty(value) or _comparable(value, column) not in {_comparable(one, column) for one in value_list}),
    'between': (2, lambda value, value_list, column, info: not _is_empty(value) and _comparable(value_list[0], column) <= _comparable(value, column) <= _comparable(value_list[1], column)),
    'not-between': (2, lambda value, value_list, column, info: _is_empty(value) or not _comparable(value_list[0], column) <= _comparable(value, column) <= _comparable(value_list[1], column)),
    'eq-userid': (0, lambda value, value_list, column, info: str(value or '').lower() == str(info.get('userId') or '').lower()),
    'ne-userid': (0, lambda value, value_list, column, info: str(value or '').lower() != str(info.get('userId') or '').lower()),
    'on': (1, lambda value, value_list, column, info: _day_of(value) is not None and _day_of(value) == _day_of(value_list[0])),
    'on-or-after': (1, lambda value, value_list, column, info: _day_of(value) is not None and _day_of(value) >= _day_of(value_list[0])),
    'on-or-before': (1, lambda value, value_list, column, info: _day_of(value) is not None and _day_of(value) <= _day_of(value_list[0])),
    'today': _op_day(lambda day, today, n: day == today), 'yesterday': _op_day(lambda day, today, n: day == today - datetime.timedelta(days=1)),
    'tomorrow': _op_day(lambda day, today, n: day == today + datetime.timedelta(days=1)),
    'last-x-days': _op_day(lambda day, today, n: today - datetime.timedelta(days=n) <= day <= today, 1),
    'next-x-days': _op_day(lambda day, today, n: today <= day <= today + datetime.timedelta(days=n), 1),
    'this-month': _op_day(lambda day, today, n: (day.year, day.month) == (today.year, today.month)),
    'this-year': _op_day(lambda day, today, n: day.year == today.year),
}

LINK_KEEP_SET = {'in', 'exists', 'any'}
LINK_DROP_SET = {'not any'}
AGGREGATE_SET = {'count', 'countcolumn', 'sum', 'avg', 'min', 'max'}


class _Source:
    """a table of the query: the first, or a linked one (with how it is linked to the one above it)"""

    def __init__(self, store: LocalDataverse, el: ET.Element, alias: str, is_root: bool):
        self.el = el
        self.table = store.table_require(str(el.get('name') or '').lower())
        self.logical = self.table['logical']
        self.alias = alias
        self.is_root = is_root
        self.column_by = store.index.column_by_table.get(self.logical, {})
        self.link_list: List['_Source'] = []
        self.own = str(el.get('from') or '').lower()
        self.other = str(el.get('to') or '').lower()
        self.link_type = str(el.get('link-type') or 'inner').lower()
        self._by_key: Optional[Dict[str, List[dict]]] = None

    def key_of(self, name: str) -> str:
        return name if self.is_root else f'{self.alias}.{name}'

    def by_key(self, store: LocalDataverse) -> Dict[str, List[dict]]:
        """its rows by the column it is linked by, read once"""
        if self._by_key is None:
            self._by_key = {}
            for row in store.row_all(self.logical):
                if not _is_empty(row.get(self.own)):
                    self._by_key.setdefault(str(row.get(self.own)).lower(), []).append(row)
        return self._by_key


class _Query:
    def __init__(self, store: LocalDataverse, xml: str):
        self.store = store
        try:
            self.fetch = ET.fromstring(xml)
        except ET.ParseError as error:
            raise _refuse(f'the FetchXML is not well formed: {error}')
        if self.fetch.tag != 'fetch':
            raise _refuse('a FetchXML query starts with <fetch>')
        entity = self.fetch.find('entity')
        if entity is None or not entity.get('name'):
            raise _refuse('the query names no entity')
        self.root = _Source(store, entity, str(entity.get('name')).lower(), True)
        self.source_by_alias: Dict[str, _Source] = {self.root.alias: self.root}
        self.link_count = 0
        self._sources(self.root)
        self.is_aggregate = str(self.fetch.get('aggregate') or '').lower() == 'true'
        self.info = store.info()

    def _sources(self, parent: _Source) -> None:
        """the linked tables under a table, each with its alias (its own, else {table}{n} as Dataverse numbers them)"""
        for el in parent.el.findall('link-entity'):
            self.link_count += 1
            alias = str(el.get('alias') or f'{str(el.get("name")).lower()}{self.link_count}').lower()
            source = _Source(self.store, el, alias, False)
            if not source.own or not source.other:
                raise _refuse(f'the link-entity {source.logical} names no from or no to')
            if source.link_type not in LINK_KEEP_SET | LINK_DROP_SET | {'inner', 'outer', 'natural'}:
                raise _refuse(f'the local database has no rule for the link-type {source.link_type}')
            self.source_by_alias[alias] = source
            parent.link_list.append(source)
            self._sources(source)

    # ---------- rows: each a mapping alias -> the row of that table (None: an outer link that found none)
    def rows(self) -> List[Dict[str, Optional[dict]]]:
        out = [{self.root.alias: row} for row in self.store.row_all(self.root.logical)]
        out = self._links(self.root, out)
        return [bound for bound in out if self._filters(self.root, bound)]

    def _links(self, parent: _Source, bound_list: List[Dict[str, Optional[dict]]]) -> List[Dict[str, Optional[dict]]]:
        for source in parent.link_list:
            by_key = source.by_key(self.store)
            next_list: List[Dict[str, Optional[dict]]] = []
            for bound in bound_list:
                parent_row = bound.get(parent.alias)
                key = None if parent_row is None or _is_empty(parent_row.get(source.other)) else str(parent_row.get(source.other)).lower()
                match_list = [{**bound, source.alias: row} for row in (by_key.get(key) or [])] if key is not None else []
                # the links under it, and its own conditions, decide which of its rows are there
                match_list = [one for one in self._links(source, match_list) if self._filters(source, one)]
                if source.link_type in LINK_KEEP_SET:
                    if match_list:
                        next_list.append(bound)
                elif source.link_type in LINK_DROP_SET:
                    if not match_list:
                        next_list.append(bound)
                elif source.link_type == 'outer':
                    next_list.extend(match_list or [{**bound, source.alias: None}])
                else:
                    next_list.extend(match_list)
            bound_list = next_list
        return bound_list

    def _filters(self, source: _Source, bound: Dict[str, Optional[dict]]) -> bool:
        return all(self._filter(source, el, bound) for el in source.el.findall('filter'))

    def _filter(self, source: _Source, el: ET.Element, bound) -> bool:
        is_or = str(el.get('type') or 'and').lower() == 'or'
        said = [self._condition(source, one, bound) for one in el.findall('condition')] + [self._filter(source, one, bound) for one in el.findall('filter')]
        if not said:
            return True
        return any(said) if is_or else all(said)

    def _condition(self, source: _Source, el: ET.Element, bound) -> bool:
        owner = source
        if el.get('entityname'):
            owner = self.source_by_alias.get(str(el.get('entityname')).lower())
            if owner is None:
                raise _refuse(f'a condition names {el.get("entityname")}, which the query does not link')
        name = str(el.get('attribute') or '').lower()
        column = owner.column_by.get(name)
        if column is None and name != owner.table['primaryId']:
            raise _refuse(f"'{owner.logical}' entity doesn't contain attribute with Name = '{name}'")
        row = bound.get(owner.alias)
        value = None if row is None else row.get(name)
        operator = str(el.get('operator') or '').lower()
        found = OPERATOR.get(operator)
        if not found:
            raise _refuse(f'the local database has no rule for the operator {operator}')
        count, judge = found
        if el.get('valueof'):
            other_name = str(el.get('valueof')).lower()
            other_source = owner
            if '.' in other_name:
                alias, other_name = other_name.split('.', 1)
                other_source = self.source_by_alias.get(alias) or owner
            other_row = bound.get(other_source.alias)
            value_list = [None if other_row is None else other_row.get(other_name)]
            if _is_empty(value_list[0]):
                return False
        else:
            value_list = [one.text or '' for one in el.findall('value')] if count == -1 or (count != 0 and el.get('value') is None) else ([el.get('value')] if el.get('value') is not None else [])
        if count > 0 and len(value_list) < count or count == -1 and not value_list:
            raise _refuse(f'the operator {operator} of {name} takes {"values" if count != 1 else "a value"}')
        return bool(judge(value, value_list, column, self.info))

    # ---------- what a row answers
    def text_of(self, source: _Source, name: str, value: Any) -> Optional[str]:
        column = source.column_by.get(name)
        if not column or _is_empty(value):
            return None
        if column.get('type') in LOOKUP_TYPE_SET:
            for target in column.get('targetList') or []:
                target_table = self.store.index.table(target)
                found = self.store.row_get(target, value) if target_table and target_table.get('primaryName') else None
                if found is not None:
                    # a record without a name shows nothing: the id is what a reader gets
                    return found.get(target_table['primaryName']) or None
            return None
        if column.get('type') in CHOICE_TYPE_SET or column.get('choice'):
            choice = self.store.index.choice_by_name.get(column.get('choice') or '') or {}
            for option in choice.get('optionList') or []:
                if str(option.get('value')) == str(value):
                    return option.get('label')
        return None

    def attribute_list(self) -> List[Tuple[_Source, ET.Element]]:
        """the attributes of the query in the order it writes them, each with its table"""
        out: List[Tuple[_Source, ET.Element]] = []

        def walk(source: _Source) -> None:
            if source.el.find('all-attributes') is not None:
                names = [source.table['primaryId']] + [name for name in source.column_by if name != source.table['primaryId']]
                out.extend((source, ET.Element('attribute', {'name': name})) for name in names)
            out.extend((source, el) for el in source.el.findall('attribute'))
            for linked in source.link_list:
                # a link that only keeps or drops rows answers no column
                if linked.link_type not in LINK_KEEP_SET | LINK_DROP_SET:
                    walk(linked)

        walk(self.root)
        return out

    def plain_rows(self, bound_list) -> Tuple[List[dict], List[str]]:
        attribute_list = self.attribute_list()
        lookup_key_list: List[str] = []
        key_list: List[Tuple[str, _Source, str]] = []
        for source, el in attribute_list:
            name = str(el.get('name') or '').lower()
            if name not in source.column_by and name != source.table['primaryId']:
                raise _refuse(f"'{source.logical}' entity doesn't contain attribute with Name = '{name}'")
            key = str(el.get('alias')) if el.get('alias') else source.key_of(name)
            key_list.append((key, source, name))
            if source.is_root and not el.get('alias') and (source.column_by.get(name) or {}).get('type') in LOOKUP_TYPE_SET:
                lookup_key_list.append(key)
        primary = self.root.table['primaryId']
        out = []
        for bound in bound_list:
            # as Dataverse: the id of the row of the first table is always answered
            value: Dict[str, Any] = {primary: (bound.get(self.root.alias) or {}).get(primary)}
            text: Dict[str, str] = {}
            for key, source, name in key_list:
                row = bound.get(source.alias)
                if row is None or _is_empty(row.get(name)):
                    continue
                value[key] = row.get(name)
                shown = self.text_of(source, name, row.get(name))
                if shown is not None:
                    text[key] = shown
            out.append({'value': value, 'text': text})
        return out, lookup_key_list

    def aggregate_rows(self, bound_list) -> List[dict]:
        group_list: List[Tuple[str, _Source, str]] = []
        measure_list: List[Tuple[str, _Source, str, str, bool]] = []
        for source, el in self.attribute_list():
            name = str(el.get('name') or '').lower()
            alias = el.get('alias')
            if not alias:
                raise _refuse('an attribute of an aggregate query has an alias')
            if str(el.get('groupby') or '').lower() == 'true':
                group_list.append((alias, source, name))
            else:
                function = str(el.get('aggregate') or '').lower()
                if function not in AGGREGATE_SET:
                    raise _refuse(f'the local database has no rule for the aggregate {function or "(none)"}')
                measure_list.append((alias, source, name, function, str(el.get('distinct') or '').lower() == 'true'))
        bucket: Dict[tuple, List[dict]] = {}
        for bound in bound_list:
            key = tuple(str((bound.get(source.alias) or {}).get(name)) if not _is_empty((bound.get(source.alias) or {}).get(name)) else None for _, source, name in group_list)
            bucket.setdefault(key, []).append(bound)
        if not group_list and not bucket:
            bucket[()] = []
        out = []
        for key, member_list in bucket.items():
            value: Dict[str, Any] = {}
            text: Dict[str, str] = {}
            first = member_list[0] if member_list else {}
            for alias, source, name in group_list:
                raw = (first.get(source.alias) or {}).get(name)
                if not _is_empty(raw):
                    value[alias] = raw
                    shown = self.text_of(source, name, raw)
                    if shown is not None:
                        text[alias] = shown
            for alias, source, name, function, is_distinct in measure_list:
                found = [(one.get(source.alias) or {}).get(name) for one in member_list]
                filled = [one for one in found if not _is_empty(one)]
                if function == 'count':
                    value[alias] = len(member_list)
                elif function == 'countcolumn':
                    value[alias] = len({str(one).lower() for one in filled}) if is_distinct else len(filled)
                elif not filled:
                    continue
                elif function in ('min', 'max'):
                    value[alias] = (min if function == 'min' else max)(filled, key=lambda one: _comparable(one, source.column_by.get(name)))
                else:
                    number_list = [number for number in (_number(one) for one in filled) if number is not None]
                    if number_list:
                        total = sum(number_list)
                        answer = total if function == 'sum' else total / len(number_list)
                        value[alias] = int(answer) if float(answer).is_integer() and function == 'sum' else answer
            out.append({'value': value, 'text': text})
        return out

    def ordered(self, row_list: List[dict]) -> List[dict]:
        order_list: List[Tuple[str, bool, Optional[dict]]] = []

        def walk(source: _Source) -> None:
            for el in source.el.findall('order'):
                is_down = str(el.get('descending') or '').lower() == 'true'
                if el.get('alias'):
                    order_list.append((str(el.get('alias')), is_down, None))
                else:
                    name = str(el.get('attribute') or '').lower()
                    order_list.append((source.key_of(name), is_down, source.column_by.get(name)))
            for linked in source.link_list:
                walk(linked)

        walk(self.root)
        for key, is_down, column in reversed(order_list):
            row_list.sort(key=lambda row: (0, (0, 0.0)) if _is_empty(row['value'].get(key)) else (1, _comparable(row['value'].get(key), column)), reverse=is_down)
        return row_list


def fetch_run(store: LocalDataverse, xml: str) -> dict:
    """the rows a FetchXML query answers, as one page of them: the query says which (top, or count and
    page); without either, the first PAGE_SIZE_DEFAULT"""
    query = _Query(store, xml)
    bound_list = query.rows()
    lookup_key_list: List[str] = []
    if query.is_aggregate:
        row_list = query.aggregate_rows(bound_list)
    else:
        # in the order of the ids of the first table, as a query without an order is read
        row_list, lookup_key_list = query.plain_rows(bound_list)
        if str(query.fetch.get('distinct') or '').lower() == 'true':
            seen = set()
            primary = query.root.table['primaryId']
            has_primary = any(name == primary and source.is_root for source, el in query.attribute_list() for name in [str(el.get('name') or '').lower()])
            unique = []
            for row in row_list:
                key = tuple(sorted((k, str(v)) for k, v in row['value'].items() if has_primary or k != primary))
                if key not in seen:
                    seen.add(key)
                    unique.append(row)
            row_list = unique
    row_list = query.ordered(row_list)
    top = query.fetch.get('top')
    if top is not None:
        return {'rowList': row_list[:max(0, int(top))], 'isMore': False, 'lookupKeyList': lookup_key_list, 'table': query.root.logical}
    size = max(1, int(query.fetch.get('count') or PAGE_SIZE_DEFAULT))
    page = max(1, int(query.fetch.get('page') or 1))
    start = (page - 1) * size
    return {'rowList': row_list[start:start + size], 'isMore': len(row_list) > start + size, 'lookupKeyList': lookup_key_list, 'table': query.root.logical}
