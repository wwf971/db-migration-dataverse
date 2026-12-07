"""A FetchXML query read page by page, whatever the method (doc/dmt_impl_connection.md#fetchxml): what
the drivers share of it.

    Driver.fetch_page(fetch_xml, page, page_size, cookie) -> { rowList, isMore, cookie }

    row      { value: { key: raw }, text: { key: what is shown } }
    key      a column of the first table by its logical name; of a linked table `alias.column`; an
             aggregate or an attribute given an alias by that alias
    text     what the database shows for a value that is not what it holds: the label of an option, the
             primary name of what a lookup refers to, a date and a number as its user reads them

    fetch_entity(xml)               the logical name of the first table of a query; refused when none
    fetch_paged(xml, page, size, cookie)   the query asking for one page: count, page and paging-cookie
                                    set on <fetch>; a query with top answers its rows at once, unchanged
    record_row(record)              a record of the Web API as a row
    cookie_of(annotation)           the paging cookie of an answer, as the next page is asked with it
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, Optional
from urllib.parse import unquote

from dmt.driver.base import DriverError

FORMATTED = '@OData.Community.Display.V1.FormattedValue'
PAGING_COOKIE = '@Microsoft.Dynamics.CRM.fetchxmlpagingcookie'
MORE_RECORDS = '@Microsoft.Dynamics.CRM.morerecords'
LOOKUP_KEY = re.compile(r'^_(.+)_value$')
# the dot between an alias and a column, as the Web API may write it in the name of a property
DOT_ENCODED = '_x002e_'
PAGE_SIZE_MAX = 5000


def fetch_parse(fetch_xml: str) -> ET.Element:
    try:
        fetch = ET.fromstring(str(fetch_xml or '').strip())
    except ET.ParseError as error:
        raise DriverError(f'the FetchXML is not well formed: {error}', status=400)
    if fetch.tag != 'fetch':
        raise DriverError('a FetchXML query starts with <fetch>', status=400)
    return fetch


def fetch_entity(fetch_xml: str) -> str:
    entity = fetch_parse(fetch_xml).find('entity')
    if entity is None or not entity.get('name'):
        raise DriverError('the query names no entity', status=400)
    return str(entity.get('name')).lower()


def fetch_is_paged(fetch: ET.Element) -> bool:
    return fetch.get('top') is None


def fetch_paged(fetch_xml: str, page: int, page_size: int, cookie: Optional[str] = None) -> str:
    fetch = fetch_parse(fetch_xml)
    if not fetch_is_paged(fetch):
        return ET.tostring(fetch, encoding='unicode')
    fetch.set('count', str(max(1, min(PAGE_SIZE_MAX, int(page_size)))))
    fetch.set('page', str(max(1, int(page))))
    if cookie:
        fetch.set('paging-cookie', cookie)
    elif 'paging-cookie' in fetch.attrib:
        del fetch.attrib['paging-cookie']
    return ET.tostring(fetch, encoding='unicode')


def record_row(record: Dict[str, Any]) -> dict:
    value: Dict[str, Any] = {}
    text: Dict[str, str] = {}
    for name, held in record.items():
        if name.startswith('@'):
            continue
        base, _, annotation = name.partition('@')
        found = LOOKUP_KEY.match(base)
        key = (found.group(1) if found else base).replace(DOT_ENCODED, '.')
        if not annotation:
            if held is not None:
                value[key] = held
        elif '@' + annotation == FORMATTED and held not in (None, ''):
            text[key] = str(held)
    # a text saying nothing more than its value (a text column) is not kept twice
    return {'value': value, 'text': {key: shown for key, shown in text.items() if str(value.get(key)) != shown}}


def cookie_of(annotation: Optional[str]) -> Optional[str]:
    """the paging cookie inside the annotation of an answer: <cookie pagenumber="2" pagingcookie="…" />,
    its cookie encoded twice"""
    if not annotation:
        return None
    try:
        held = ET.fromstring(annotation).get('pagingcookie')
    except ET.ParseError:
        return None
    return unquote(unquote(held)) if held else None
