"""The method `webapi`: the Dataverse Web API (OData v4, {url}/api/data/v{apiVersion}/), which both
an on-premises database (8.0 and later) and the online one expose (0-report-xrmtoolbox.md#5).

    reading     GET {set}?$select&$filter=pk gt {last}&$orderby=pk&$top: a keyset scan, so a read
                that stopped goes on from the last id it kept; a lookup is read as _{logical}_value
    metadata    EntityDefinitions, their Attributes (cast to String / Lookup / Picklist / State /
                Status metadata for what only they have), ManyToOne and ManyToMany relationships, Keys
    writing     PATCH {set}({id}) (upsert by id), POST {set} (create), PATCH + If-Match (update),
                POST {set}({id})/{navigation}/$ref (associate); a lookup is {navigation}@odata.bind;
                several at once in a $batch request, each outside a changeset, with
                Prefer: odata.continue-on-error, so one row refused leaves the others written
    limits      429 waits Retry-After; 5xx and the network back off; MSCRM.BypassCustomPluginExecution
                when the connection says bypassPlugin
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import requests

from dmt.driver.auth import auth_create, environment_hint_of
from dmt.driver.base import CODE_DUPLICATE_SET, Driver, DriverError, lookup_name_key, result_error, result_ok
from dmt.driver.http import session_create
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, SCHEMA_FORMAT

TRANSIENT_STATUS_SET = {429, 500, 502, 503, 504}
# the annotation of a value holding what the database shows for it: of a lookup, the primary name of the record it refers to
FORMATTED_VALUE = '@OData.Community.Display.V1.FormattedValue'


def odata_literal(value: Any, is_guid: bool = False) -> str:
    if value is None:
        return 'null'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return repr(value)
    text = str(value)
    if is_guid:
        return text
    return "'" + text.replace("'", "''") + "'"


def label_of(display) -> str:
    if not isinstance(display, dict):
        return ''
    user = display.get('UserLocalizedLabel')
    if isinstance(user, dict) and user.get('Label'):
        return str(user['Label'])
    for one in display.get('LocalizedLabels') or []:
        if one.get('Label'):
            return str(one['Label'])
    return ''


def labels_of(display) -> dict:
    if not isinstance(display, dict):
        return {}
    labels = list(display.get('LocalizedLabels') or [])
    if isinstance(display.get('UserLocalizedLabel'), dict):
        labels.append(display['UserLocalizedLabel'])
    return {str(one['LanguageCode']): str(one['Label']) for one in labels
            if one.get('LanguageCode') is not None and one.get('Label') is not None}


def choice_of(data: dict, name: str = '', display=None) -> dict:
    options = data.get('Options')
    if options is None:
        options = [one for one in (data.get('FalseOption'), data.get('TrueOption')) if one]
    display = data.get('DisplayName') if label_of(data.get('DisplayName')) else display
    return {'name': data.get('Name') or name, 'displayName': label_of(display), 'displayNameByLanguage': labels_of(display),
            'isGlobal': bool(data.get('IsGlobal')), 'isCustom': bool(data.get('IsCustomOptionSet')),
            'optionList': [{'value': one.get('Value'), 'label': label_of(one.get('Label')),
                            'labelByLanguage': labels_of(one.get('Label'))} for one in options]}


class WebApiDriver(Driver):
    method = 'webapi'

    def __init__(self, connection: dict, secret_get, secret_set=None):
        super().__init__(connection, secret_get)
        url = str(connection.get('url') or '').rstrip('/')
        if not url or environment_hint_of(url):
            if (connection.get('auth') or {}).get('kind') == 'entra-user':
                raise DriverError('the environment of the connection is not chosen yet: sign in (or give user and password), then choose it (connection/environment/list, /set)', status=400)
            raise DriverError('the connection names no url: the url of the database, https://<org>.crm5.dynamics.com or http://<server>/<org>', status=400)
        self.url = url
        self.base = f'{url}/api/data/v{connection.get("apiVersion") or "9.2"}/'
        self.timeout = float(self.option.get('timeoutSec', 60))
        self.auth = auth_create(connection.get('auth') or {}, url, secret_get, secret_set)
        self._local = threading.local()

    # ---------- transport
    def _session(self) -> requests.Session:
        session = getattr(self._local, 'session', None)
        if session is None:
            session = session_create()
            session.headers.update({'OData-MaxVersion': '4.0', 'OData-Version': '4.0', 'Accept': 'application/json'})
            self.auth.apply(session)
            self._local.session = session
        return session

    def _request_once(self, method: str, path: str, body: Any = None, header: Optional[dict] = None, raw: Optional[bytes] = None) -> requests.Response:
        url = path if path.startswith('http') else self.base + path
        head = dict(self.auth.header())
        if body is not None:
            head['Content-Type'] = 'application/json; charset=utf-8'
        head.update(header or {})
        data = raw if raw is not None else (json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None)
        with self.concurrency:
            self.stat.add('request')
            try:
                answer = self._session().request(method, url, data=data, headers=head, timeout=self.timeout)
            except requests.RequestException as error:
                raise DriverError(f'{method} {path}: {error}', is_transient=True)
        if answer.status_code == 401 and self.auth.refresh():
            raise DriverError(f'{method} {path}: 401, the token was asked again', status=401, is_transient=True)
        if answer.status_code in TRANSIENT_STATUS_SET:
            error = DriverError(f'{method} {path}: {answer.status_code} {answer.text[:200]}', status=answer.status_code, is_transient=True)
            if answer.status_code == 429:
                self.stat.add('throttled')
                error.retry_after = _retry_after(answer)
            raise error
        return answer

    def request(self, method: str, path: str, body: Any = None, header: Optional[dict] = None, raw: Optional[bytes] = None) -> requests.Response:
        return self.retry_run(lambda: self._request_once(method, path, body, header, raw))

    def get_json(self, path: str, header: Optional[dict] = None) -> dict:
        answer = self.request('GET', path, header=header)
        if answer.status_code == 404:
            return None
        if answer.status_code >= 400:
            raise _error_of_answer(answer, f'GET {path}')
        return answer.json()

    def get_all(self, path: str, header: Optional[dict] = None) -> List[dict]:
        out = []
        data = self.get_json(path, header)
        while data:
            out.extend(data.get('value') or [])
            link = data.get('@odata.nextLink')
            data = self.get_json(link, header) if link else None
        return out

    def _write_header(self) -> dict:
        return {'MSCRM.BypassCustomPluginExecution': 'true'} if self.option.get('bypassPlugin') else {}

    # ---------- reads
    def who_am_i(self) -> dict:
        data = self.get_json('WhoAmI') or {}
        # a place that answers no user is no database (a wrong url, a version of the Web API it does not have):
        # said, as the Rust driver says it (rust-common driver/src/webapi.rs), never a test that passes on nobody
        if not data.get('UserId'):
            raise DriverError(f'{self.url} did not answer who the connection is (WhoAmI): is it the url of a Dataverse database?', 404)
        version = ''
        try:
            version = (self.get_json('RetrieveVersion') or {}).get('Version', '')
        except DriverError:
            pass
        return {'userId': data.get('UserId'), 'organizationId': data.get('OrganizationId'),
                'businessUnitId': data.get('BusinessUnitId'), 'version': version, 'method': self.method, 'url': self.url}

    DEFINITION_SELECT = 'LogicalName,EntitySetName,PrimaryIdAttribute,PrimaryNameAttribute,IsIntersect,IsCustomEntity,DisplayName'
    # the names a $filter of EntityDefinitions carries at most: more of them are read by reading every
    # definition and keeping those wanted (a url has a length)
    FILTER_NAME_MAX = 20

    def _definition_list(self, table_filter=None) -> List[dict]:
        path = f'EntityDefinitions?$select={self.DEFINITION_SELECT}'
        if table_filter is not None and len(table_filter) <= self.FILTER_NAME_MAX:
            if not table_filter:
                return []
            path += '&$filter=' + quote(' or '.join(f"LogicalName eq '{name}'" for name in table_filter))
            return self.get_all(path)
        definition_list = self.get_all(path)
        if table_filter is None:
            return definition_list
        wanted = set(table_filter)
        return [one for one in definition_list if one['LogicalName'] in wanted]

    def table_name_list(self) -> List[dict]:
        """one request: the definitions of every table, without their attributes"""
        return sorted(({'logical': one['LogicalName'], 'name': label_of(one.get('DisplayName')), 'entitySet': one.get('EntitySetName'),
                        'primaryId': one.get('PrimaryIdAttribute'), 'isIntersect': bool(one.get('IsIntersect')), 'isCustom': bool(one.get('IsCustomEntity'))}
                       for one in self._definition_list()), key=lambda one: one['logical'])

    def choice_global_list(self, is_boolean_marked: bool = False) -> List[dict]:
        """GlobalOptionSetDefinitions: the option sets tables share, with their options. A two-option
        set (Boolean) has TrueOption and FalseOption in the place of Options; the complete scan marks it"""
        out = []
        for one in self.get_all('GlobalOptionSetDefinitions'):
            if not one.get('Name'):
                continue
            choice = {**choice_of(one), 'isGlobal': True}
            if is_boolean_marked:
                choice['isBoolean'] = one.get('OptionSetType') == 'Boolean' or ('Options' not in one and ('TrueOption' in one or 'FalseOption' in one))
            out.append(choice)
        return sorted(out, key=lambda choice: choice['name'])

    def _choice_read(self, logical: str, include_boolean: bool = False, table_display=None):
        by_column, choices = {}, []
        casts = ['PicklistAttributeMetadata', 'StateAttributeMetadata', 'StatusAttributeMetadata', 'MultiSelectPicklistAttributeMetadata']
        if include_boolean:
            casts.append('BooleanAttributeMetadata')
        for cast in casts:
            for one in self.get_all(f"EntityDefinitions(LogicalName='{logical}')/Attributes/Microsoft.Dynamics.CRM.{cast}?$select=LogicalName,DisplayName&$expand=OptionSet"):
                choice = choice_of(one.get('OptionSet') or {}, f'{logical}_{one["LogicalName"]}', one.get('DisplayName'))
                # only the complete scan says which sets are two-option ones and where each is used;
                # schema reads stay as they were
                if include_boolean:
                    choice['isBoolean'] = cast == 'BooleanAttributeMetadata'
                    choice['usageList'] = [{
                        'table': logical, 'tableDisplayName': label_of(table_display), 'tableDisplayNameByLanguage': labels_of(table_display),
                        'column': one['LogicalName'], 'columnDisplayName': label_of(one.get('DisplayName')),
                        'columnDisplayNameByLanguage': labels_of(one.get('DisplayName'))}]
                by_column[one['LogicalName']] = choice['name']
                choices.append(choice)
        return by_column, choices

    def choice_all_list(self, progress=None) -> List[dict]:
        from concurrent.futures import ThreadPoolExecutor
        choices = self.choice_global_list(is_boolean_marked=True)
        usage_by_global: Dict[str, List[dict]] = {}
        definitions = self._definition_list()
        with ThreadPoolExecutor(max_workers=max(1, int(self.option.get('maxConcurrency', 8)))) as pool:
            results = pool.map(lambda one: self._choice_read(one['LogicalName'], include_boolean=True, table_display=one.get('DisplayName')), definitions)
            for definition, (_, read) in zip(definitions, results):
                for one in read:
                    if one['isGlobal']:
                        usage_by_global.setdefault(one['name'], []).extend(one['usageList'])
                    else:
                        choices.append(one)
                if progress:
                    progress(definition['LogicalName'])
        for one in choices:
            if one['isGlobal']:
                one['usageList'] = sorted(usage_by_global.get(one['name'], []), key=lambda use: (use['table'], use['column']))
        by_key = {(one['isGlobal'], one['name']): one for one in choices}
        return sorted(by_key.values(), key=lambda one: (not one['isGlobal'], one['name']))

    def schema_read(self, table_filter=None, progress=None) -> dict:
        definition_list = self._definition_list(list(table_filter) if table_filter else None)
        table_list, choice_by_name, many_list = [], {}, {}
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max(1, int(self.option.get('maxConcurrency', 8)))) as pool:
            for table, choice_list, many in pool.map(self._table_read, definition_list):
                if progress:
                    progress(table['logical'])
                table_list.append(table)
                for choice in choice_list:
                    choice_by_name.setdefault(choice['name'], choice)
                for rel in many:
                    many_list.setdefault(rel['schema'], rel)
        table_list.sort(key=lambda one: one['logical'])
        return {'format': SCHEMA_FORMAT, 'tableList': table_list, 'choiceList': sorted(choice_by_name.values(), key=lambda one: one['name']),
                'relationshipManyToManyList': sorted(many_list.values(), key=lambda one: one['schema'])}

    def _table_read(self, definition: dict):
        logical = definition['LogicalName']
        root = f"EntityDefinitions(LogicalName='{logical}')"
        attribute_list = self.get_all(f'{root}/Attributes?$select=LogicalName,AttributeType,DisplayName,RequiredLevel,IsValidForCreate,IsValidForUpdate,IsValidForRead,AttributeOf,IsPrimaryId,IsPrimaryName')
        max_by = {one['LogicalName']: one.get('MaxLength') for one in self.get_all(f'{root}/Attributes/Microsoft.Dynamics.CRM.StringAttributeMetadata?$select=LogicalName,MaxLength')}
        max_by.update({one['LogicalName']: one.get('MaxLength') for one in self.get_all(f'{root}/Attributes/Microsoft.Dynamics.CRM.MemoAttributeMetadata?$select=LogicalName,MaxLength')})
        target_by = {one['LogicalName']: one.get('Targets') or [] for one in self.get_all(f'{root}/Attributes/Microsoft.Dynamics.CRM.LookupAttributeMetadata?$select=LogicalName,Targets')}
        choice_by_column, choice_list = self._choice_read(logical)
        navigation_by = {}
        for rel in self.get_all(f'{root}/ManyToOneRelationships?$select=ReferencingAttribute,ReferencedEntity,ReferencingEntityNavigationPropertyName,SchemaName'):
            navigation_by.setdefault(rel['ReferencingAttribute'], {})[rel['ReferencedEntity']] = rel.get('ReferencingEntityNavigationPropertyName')
        key_list = [{'logical': key['LogicalName'], 'columnList': key.get('KeyAttributes') or []}
                    for key in self.get_all(f'{root}/Keys?$select=LogicalName,KeyAttributes')]
        many = []
        for rel in self.get_all(f'{root}/ManyToManyRelationships?$select=SchemaName,IntersectEntityName,Entity1LogicalName,Entity1IntersectAttribute,Entity1NavigationPropertyName,Entity2LogicalName,Entity2IntersectAttribute,Entity2NavigationPropertyName'):
            many.append({'schema': rel['SchemaName'], 'intersect': rel['IntersectEntityName'],
                         'table1': rel['Entity1LogicalName'], 'column1': rel['Entity1IntersectAttribute'], 'navigation1': rel.get('Entity1NavigationPropertyName'),
                         'table2': rel['Entity2LogicalName'], 'column2': rel['Entity2IntersectAttribute'], 'navigation2': rel.get('Entity2NavigationPropertyName')})
        column_list = []
        for attr in attribute_list:
            if attr.get('AttributeOf') or attr.get('AttributeType') == 'Virtual':
                continue
            name = attr['LogicalName']
            level = (attr.get('RequiredLevel') or {}).get('Value')
            column = {'logical': name, 'name': label_of(attr.get('DisplayName')), 'type': attr.get('AttributeType'),
                      'isRequired': level in ('ApplicationRequired', 'SystemRequired'),
                      'isValidForCreate': attr.get('IsValidForCreate') is not False,
                      'isValidForUpdate': attr.get('IsValidForUpdate') is not False}
            # a column a row never answers stays in the reading (the migration and the pages show it), said
            # so; only when false, as readings are large (snapshot_format.column_unreadable_reason)
            if attr.get('IsValidForRead') is False:
                column['isValidForRead'] = False
            if attr.get('IsPrimaryId'):
                column['isPrimaryId'] = True
            if attr.get('IsPrimaryName'):
                column['isPrimaryName'] = True
            if max_by.get(name):
                column['maxLength'] = max_by[name]
            if column['type'] in LOOKUP_TYPE_SET:
                column['targetList'] = target_by.get(name, [])
                nav = navigation_by.get(name) or {}
                if nav:
                    column['navigation'] = nav.get(column['targetList'][0]) if column['targetList'] else next(iter(nav.values()))
                    if len(nav) > 1:
                        column['navigationByTarget'] = nav
            if column['type'] in CHOICE_TYPE_SET and name in choice_by_column:
                column['choice'] = choice_by_column[name]
            column_list.append(column)
        column_list.sort(key=lambda one: (not one.get('isPrimaryId'), one['logical']))
        table = {'logical': logical, 'name': label_of(definition.get('DisplayName')), 'entitySet': definition.get('EntitySetName'),
                 'primaryId': definition.get('PrimaryIdAttribute'), 'primaryName': definition.get('PrimaryNameAttribute'),
                 'isIntersect': bool(definition.get('IsIntersect')), 'isCustom': bool(definition.get('IsCustomEntity')),
                 'columnList': column_list, 'keyList': key_list}
        return table, choice_list, many

    @staticmethod
    def _select_of(table: dict, column_list: List[dict]) -> str:
        name_list = [table['primaryId']]
        for column in column_list:
            name = f'_{column["logical"]}_value' if column.get('isLookup') else column['logical']
            if column['logical'] != table['primaryId'] and name not in name_list:
                name_list.append(name)
        return ','.join(name_list)

    @staticmethod
    def _row_of(table: dict, record: dict, column_list: List[dict]) -> dict:
        row = {table['primaryId']: record.get(table['primaryId'])}
        for column in column_list:
            key = f'_{column["logical"]}_value' if column.get('isLookup') else column['logical']
            row[column['logical']] = record.get(key)
            if column.get('isNameWanted'):
                row[lookup_name_key(column['logical'])] = record.get(f'{key}{FORMATTED_VALUE}')
        return row

    @staticmethod
    def _read_header(column_list: List[dict]) -> Optional[dict]:
        """the name of what a lookup refers to is an annotation of its value, sent when asked for"""
        if any(column.get('isNameWanted') for column in column_list):
            return {'Prefer': f'odata.include-annotations="{FORMATTED_VALUE[1:]}"'}
        return None

    def count(self, table: dict) -> int:
        """exact: the ids paged through (the counts of RetrieveTotalRecordCount are snapshots)"""
        total, after = 0, None
        while True:
            page = self.row_page(table, [], after, 5000)
            total += len(page)
            if len(page) < 5000:
                return total
            after = page[-1][table['primaryId']]

    def row_page(self, table, column_list, after, page_size, lo=None, hi=None) -> List[dict]:
        pk = table['primaryId']
        cond = []
        if after:
            cond.append(f'{pk} gt {after}')
        if lo:
            cond.append(f'{pk} ge {lo}')
        if hi:
            cond.append(f'{pk} lt {hi}')
        path = f'{table["entitySet"]}?$select={self._select_of(table, column_list)}&$orderby={pk} asc&$top={int(page_size)}'
        if cond:
            path += '&$filter=' + quote(' and '.join(cond))
        data = self.get_json(path, self._read_header(column_list)) or {}
        record_list = data.get('value') or []
        self.stat.add('rowRead', len(record_list))
        return [self._row_of(table, record, column_list) for record in record_list]

    def row_get(self, table, rid, column_list) -> Optional[dict]:
        data = self.get_json(f'{table["entitySet"]}({rid})?$select={self._select_of(table, column_list)}', self._read_header(column_list))
        return self._row_of(table, data, column_list) if data else None

    def row_get_many(self, table, rid_list, column_list) -> Dict[str, dict]:
        """in groups of 50 ids: $filter=pk eq a or pk eq b ..., one request per group"""
        out = {}
        pk = table['primaryId']
        for start in range(0, len(rid_list), 50):
            group = rid_list[start:start + 50]
            path = f'{table["entitySet"]}?$select={self._select_of(table, column_list)}&$filter=' + quote(' or '.join(f'{pk} eq {rid}' for rid in group))
            for record in self.get_all(path, self._read_header(column_list)):
                row = self._row_of(table, record, column_list)
                out[str(row[pk]).lower()] = row
        return out

    def row_find(self, table, where: Dict[str, Any], column_list) -> List[dict]:
        is_lookup = {column['logical']: column.get('isLookup') for column in column_list}
        cond = []
        for key, value in where.items():
            name = f'_{key}_value' if is_lookup.get(key) else key
            cond.append(f'{name} eq {odata_literal(value, is_guid=bool(is_lookup.get(key)) or key == table["primaryId"])}')
        path = f'{table["entitySet"]}?$select={self._select_of(table, column_list)}&$filter=' + quote(' and '.join(cond))
        return [self._row_of(table, record, column_list) for record in self.get_all(path, self._read_header(column_list))]

    # ---------- a FetchXML query (dmt/driver/fetchxml.py)
    def entity_set_of(self, logical: str) -> str:
        """the name of the set of a table in the Web API, asked once per table"""
        known = self.__dict__.setdefault('_entity_set_by', {})
        if logical not in known:
            data = self.get_json(f"EntityDefinitions(LogicalName='{quote(logical)}')?$select=EntitySetName") or {}
            if not data.get('EntitySetName'):
                raise DriverError(f'no table {logical} in this database', status=404)
            known[logical] = data['EntitySetName']
        return known[logical]

    def fetch_page(self, fetch_xml: str, page: int = 1, page_size: int = 500, cookie=None) -> dict:
        from dmt.driver.fetchxml import MORE_RECORDS, PAGING_COOKIE, cookie_of, fetch_entity, fetch_paged, record_row
        entity_set = self.entity_set_of(fetch_entity(fetch_xml))
        text = fetch_paged(fetch_xml, page, page_size, cookie)
        data = self.get_json(f'{entity_set}?fetchXml={quote(text, safe="")}', {'Prefer': 'odata.include-annotations="*"'}) or {}
        record_list = data.get('value') or []
        self.stat.add('rowRead', len(record_list))
        return {'rowList': [record_row(record) for record in record_list], 'isMore': data.get(MORE_RECORDS) is True, 'cookie': cookie_of(data.get(PAGING_COOKIE))}

    # ---------- writes
    def _op_request(self, op: dict):
        """the method, the path and the body of one write"""
        table = op['table']
        if op['op'] == 'associate':
            return ('POST', f'{table["entitySet"]}({op["id"]})/{op["navigation"]}/$ref',
                    {'@odata.id': f'{self.base}{op["target"]["entitySet"]}({op["targetId"]})'}, {})
        body = dict(op.get('values') or {})
        for logical, lookup in (op.get('lookups') or {}).items():
            body[f'{lookup["navigation"]}@odata.bind'] = f'/{lookup["entitySet"]}({lookup["id"]})'
        if op['op'] == 'create':
            if op.get('id'):
                body[table['primaryId']] = op['id']
            return 'POST', table['entitySet'], body, {}
        if op['op'] == 'update':
            return 'PATCH', f'{table["entitySet"]}({op["id"]})', body, {'If-Match': '*'}
        return 'PATCH', f'{table["entitySet"]}({op["id"]})', body, {}

    @staticmethod
    def _result_of(op: dict, status: int, header: dict, text: str) -> dict:
        if status < 300:
            rid = op.get('id')
            entity_id = header.get('odata-entityid') or ''
            found = re.search(r'\(([0-9a-fA-F-]{36})\)\s*$', entity_id)
            if found:
                rid = found.group(1)
            return result_ok(rid, status=status)
        code, message = '', text[:500]
        try:
            error = json.loads(text).get('error') or {}
            code, message = str(error.get('code') or ''), str(error.get('message') or message)
        except ValueError:
            pass
        if code in CODE_DUPLICATE_SET:
            return result_ok(op.get('id'), status=status, is_existing=True)
        return result_error(DriverError(message, status=status, code=code, is_transient=status in TRANSIENT_STATUS_SET))

    def write(self, op_list: List[dict]) -> List[dict]:
        if not op_list:
            return []
        size = max(1, min(1000, int(self.option.get('requestPerBatch', 50))))
        if not self.option.get('useBatchRequest', True) or len(op_list) == 1:
            result_list = [self._write_one(op) for op in op_list]
        else:
            result_list = []
            for start in range(0, len(op_list), size):
                result_list.extend(self._write_batch(op_list[start:start + size]))
        self.stat.add('rowWritten', sum(1 for result in result_list if result['ok']))
        return result_list

    def _write_one(self, op: dict) -> dict:
        method, path, body, header = self._op_request(op)
        try:
            answer = self.request(method, path, body=body, header={**self._write_header(), **header})
        except DriverError as error:
            return result_error(error)
        return self._result_of(op, answer.status_code, {k.lower(): v for k, v in answer.headers.items()}, answer.text)

    def _write_batch(self, op_list: List[dict]) -> List[dict]:
        """one $batch request; the operations refused for a reason that passes are sent again"""
        result_by_index: Dict[int, dict] = {}
        pending = list(range(len(op_list)))
        attempt = 0
        retry_max = max(1, int(self.option.get('retryMax', 4)))
        while pending:
            attempt += 1
            boundary = f'batch_{uuid.uuid4().hex}'
            raw = self._batch_body(boundary, [op_list[i] for i in pending])
            try:
                answer = self.request('POST', '$batch', raw=raw, header={
                    'Content-Type': f'multipart/mixed; boundary="{boundary}"', 'Prefer': 'odata.continue-on-error', **self._write_header()})
            except DriverError as error:
                for i in pending:
                    result_by_index[i] = result_error(error)
                break
            if answer.status_code >= 400:
                error = _error_of_answer(answer, 'POST $batch')
                for i in pending:
                    result_by_index[i] = result_error(error)
                break
            part_list = batch_response_parse(answer.headers.get('Content-Type', ''), answer.content)
            again = []
            for position, i in enumerate(pending):
                if position >= len(part_list):
                    result_by_index[i] = result_error(DriverError('the $batch answer has fewer parts than requests', status=500, is_transient=True))
                    again.append(i)
                    continue
                status, header, text = part_list[position]
                result = self._result_of(op_list[i], status, header, text)
                result_by_index[i] = result
                if not result['ok'] and result['isTransient']:
                    again.append(i)
            if not again or attempt >= retry_max:
                break
            self.stat.add('retried', len(again))
            pending = again
            time.sleep(min(10.0, 0.5 * (2 ** (attempt - 1))))
        return [result_by_index[i] for i in range(len(op_list))]

    def _batch_body(self, boundary: str, op_list: List[dict]) -> bytes:
        chunk = []
        for op in op_list:
            method, path, body, header = self._op_request(op)
            line = [f'--{boundary}', 'Content-Type: application/http', 'Content-Transfer-Encoding: binary', '',
                    f'{method} {self.base}{path} HTTP/1.1', 'Content-Type: application/json; type=entry']
            for key, value in {**self._write_header(), **header}.items():
                line.append(f'{key}: {value}')
            line.append('')
            line.append(json.dumps(body, ensure_ascii=False))
            chunk.append('\r\n'.join(line))
        return ('\r\n'.join(chunk) + f'\r\n--{boundary}--\r\n').encode('utf-8')


def batch_response_parse(content_type: str, content: bytes):
    """the parts of a $batch answer: (status, headers lowercased, body text) each"""
    found = re.search(r'boundary="?([^";]+)"?', content_type)
    if not found:
        return []
    boundary = found.group(1)
    text = content.decode('utf-8', errors='replace')
    out = []
    for part in text.split(f'--{boundary}'):
        part = part.strip('\r\n')
        if not part or part == '--':
            continue
        # the mime headers of the part, then the http answer
        _, _, http = _split_once(part)
        status_found = re.match(r'HTTP/1\.\d\s+(\d+)', http)
        if not status_found:
            continue
        head_text, _, body = _split_once(http)
        header = {}
        for head_line in head_text.splitlines()[1:]:
            if ':' in head_line:
                key, _, value = head_line.partition(':')
                header[key.strip().lower()] = value.strip()
        out.append((int(status_found.group(1)), header, body.strip()))
    return out


def _split_once(text: str):
    """(before, separator, after) at the first blank line"""
    found = re.search(r'\r?\n\r?\n', text)
    if not found:
        return text, '', ''
    return text[:found.start()], found.group(0), text[found.end():]


def _retry_after(answer) -> Optional[float]:
    value = answer.headers.get('Retry-After')
    try:
        return max(0.0, float(value)) if value is not None else None
    except ValueError:
        return None


def _error_of_answer(answer, what: str) -> DriverError:
    code, message = '', answer.text[:500]
    try:
        error = answer.json().get('error') or {}
        code, message = str(error.get('code') or ''), str(error.get('message') or message)
    except ValueError:
        pass
    return DriverError(f'{what}: {message}', status=answer.status_code, code=code, is_transient=answer.status_code in TRANSIENT_STATUS_SET)
