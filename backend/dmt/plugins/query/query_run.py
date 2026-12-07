"""A query of the plugin Query run (doc/dmt_impl_plugin_query.md#a-run): made a FetchXML query, sent to
the database page by page, its rows kept as a result.

    query_fetch(project, query)   -> { isOk, fetchXml, problemList, table }
        sql        translated by sql2fetchxml (dmt/sql2fetchxml/sql_translate.py), its names looked up in
                   what was read of the database when there is one: the problems of the translation are
                   answered as they are, with their place in the text
        fetchxml   taken as it is, once it is well formed and names a table

    query_run(store, query, owner, is_wait)   -> the result begun (plugin_result.py)
        rows are read until the query answers no more or rowMax is reached (isMore then says more follow)

    a row kept    { v: { key: raw }, t: { key: what is shown } }     (dmt/driver/fetchxml.py)
    a column      { key, label, name?, type?, table? }: in the order the query names them, then whatever
                  else a row answered; its display name and type from what was read of the database
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Dict, List, Optional

from dmt.core.error import invalid
from dmt.plugins.plugin_resource import database_driver, database_table_by, resource_resolve
from dmt.plugins.plugin_result import Job
from dmt.plugins.query.query_store import QueryStore

PAGE_SIZE = 500


def _lookup_of(project, database: Optional[dict]):
    """what was read of the database, for the translation (its tables and their primary keys); none when
    nothing names one that is here"""
    found = resource_resolve(project, database)
    if not found or not found['isFound']:
        return None
    try:
        from dmt.api.api_sql2fetchxml import DatabaseLookup
        return DatabaseLookup(project, found['id'])
    except Exception:
        return None


def query_fetch(project, query: dict) -> dict:
    """the FetchXML query a query is, with what keeps it from being one"""
    text = str(query.get('text') or '')
    if not text.strip():
        return {'isOk': False, 'fetchXml': '', 'table': '', 'problemList': [{'level': 'error', 'kind': 'sql', 'text': 'the query is empty', 'offset': 0, 'length': 0, 'line': 1, 'column': 1}]}
    if query.get('language') == 'fetchxml':
        try:
            fetch = ET.fromstring(text.strip())
        except ET.ParseError as error:
            line, column = getattr(error, 'position', (1, 0))
            return {'isOk': False, 'fetchXml': '', 'table': '', 'problemList': [{'level': 'error', 'kind': 'fetchxml', 'text': f'the FetchXML is not well formed: {error}', 'offset': 0, 'length': 0,
                                                                                 'line': line, 'column': column + 1}]}
        entity = fetch.find('entity') if fetch.tag == 'fetch' else None
        if entity is None or not entity.get('name'):
            return {'isOk': False, 'fetchXml': '', 'table': '', 'problemList': [{'level': 'error', 'kind': 'fetchxml', 'text': 'a FetchXML query is <fetch> holding an <entity name="…">', 'offset': 0, 'length': 0,
                                                                                 'line': 1, 'column': 1}]}
        return {'isOk': True, 'fetchXml': text.strip(), 'table': str(entity.get('name')).lower(), 'problemList': []}
    from dmt.sql2fetchxml.sql_translate import sql_translate
    out = sql_translate(text, _lookup_of(project, query.get('database')))
    return {'isOk': out['isOk'], 'fetchXml': out['fetchXml'], 'table': out.get('table') or '', 'problemList': out['problemList']}


def column_key_list(fetch_xml: str) -> List[dict]:
    """the columns a FetchXML query names, in its order: [{ key, table, column, isAlias }]. A query
    answering every column (all-attributes) names none here: its rows say them"""
    out: List[dict] = []
    try:
        fetch = ET.fromstring(fetch_xml)
    except ET.ParseError:
        return out
    count = [0]

    def walk(el: ET.Element, alias: Optional[str]) -> None:
        table = str(el.get('name') or '').lower()
        for attribute in el.findall('attribute'):
            name = str(attribute.get('name') or '').lower()
            said = attribute.get('alias')
            out.append({'key': said or (name if alias is None else f'{alias}.{name}'), 'table': table, 'column': name, 'isAlias': bool(said),
                        **({'aggregate': attribute.get('aggregate')} if attribute.get('aggregate') else {})})
        for link in el.findall('link-entity'):
            count[0] += 1
            walk(link, str(link.get('alias') or f'{str(link.get("name")).lower()}{count[0]}').lower())

    entity = fetch.find('entity')
    if entity is not None:
        walk(entity, None)
    return out


def column_list_build(fetch_xml: str, key_seen_list: List[str], table_by: Dict[str, dict], root_table: str) -> List[dict]:
    """the columns of a result: those the query names first, then what the rows answered beside them;
    each with what was read of its column (its display name, its type) when the database was read"""
    named = column_key_list(fetch_xml)
    by_key = {one['key']: one for one in named}
    alias_table = {one['key'].split('.')[0]: one['table'] for one in named if '.' in one['key'] and not one['isAlias']}
    order = [one['key'] for one in named] + [key for key in key_seen_list if key not in by_key]
    primary = (table_by.get(root_table) or {}).get('primaryId') or f'{root_table}id'
    # the id of the row is answered whether asked for or not: last, unless the query names it
    if primary in order and primary not in by_key:
        order = [key for key in order if key != primary] + [primary]
    out = []
    for key in dict.fromkeys(order):
        said = by_key.get(key)
        if said:
            table, column = said['table'], said['column']
        elif '.' in key:
            table, column = alias_table.get(key.split('.')[0], ''), key.split('.', 1)[1]
        else:
            table, column = root_table, key
        found = next((one for one in (table_by.get(table) or {}).get('columnList') or [] if one['logical'] == column), None)
        one = {'key': key, 'label': key, 'table': table, 'column': column}
        if said and said.get('aggregate'):
            one['aggregate'] = said['aggregate']
        if found:
            if found.get('name'):
                one['name'] = found['name']
            if found.get('type') and not one.get('aggregate'):
                one['type'] = found['type']
        if key not in key_seen_list:
            one['isEmpty'] = True
        out.append(one)
    return out


def query_run(store: QueryStore, query: dict, owner: str = '', is_wait: bool = False) -> dict:
    """a run begun: the query frozen into a result, its rows read beside the call"""
    project = store.instance.project
    fetch = query_fetch(project, query)
    if not fetch['isOk']:
        problem = next((one for one in fetch['problemList'] if one.get('level') == 'error'), None) or {'text': 'the query cannot be run'}
        raise invalid(f'the query cannot be run: {problem["text"]}')
    database = resource_resolve(project, query.get('database'))
    if not database:
        raise invalid('choose the database the query is asked of')
    if not database['isFound']:
        raise invalid(database['why'])
    row_max = int(query.get('rowMax') or 0)
    frozen = {key: query.get(key) for key in ('name', 'description', 'language', 'text', 'rowMax') if query.get(key) is not None}
    result = store.result.create({'owner': owner, 'name': query.get('name') or 'Query', 'query': frozen, 'database': {'type': 'database', 'id': database['id'], 'name': database['name']},
                                  'fetchXml': fetch['fetchXml'], 'table': fetch['table'], 'problemList': fetch['problemList'], 'rowCount': 0, 'columnList': []})
    if owner:
        store.result.prune(owner, keep_id=result['id'])

    def work(job: Job) -> dict:
        driver = database_driver(project, query.get('database'))
        try:
            row_set = job.row_set('row')
            key_seen: Dict[str, None] = {}
            page, cookie, is_more = 1, None, False
            while True:
                job.cancel_check()
                size = PAGE_SIZE if not row_max else max(1, min(PAGE_SIZE, row_max - row_set.count))
                found = driver.fetch_page(fetch['fetchXml'], page, size, cookie)
                for row in found['rowList']:
                    if row_max and row_set.count >= row_max:
                        is_more = True
                        break
                    row_set.append({'v': row.get('value') or {}, 't': row.get('text') or {}})
                    for key in (row.get('value') or {}):
                        key_seen.setdefault(key)
                job.progress({'text': 'reading rows', 'done': row_set.count, **({'total': row_max} if row_max else {})})
                if is_more or not found.get('isMore') or not found['rowList']:
                    break
                if row_max and row_set.count >= row_max:
                    is_more = True
                    break
                page, cookie = page + 1, found.get('cookie')
            return {'rowCount': row_set.count, 'isMore': is_more, 'columnList': column_list_build(fetch['fetchXml'], list(key_seen), database_table_by(project, query.get('database')), fetch['table'])}
        finally:
            driver.close()

    return store.result.job_start(result['id'], work, is_wait)
