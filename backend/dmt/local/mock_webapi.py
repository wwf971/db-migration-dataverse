"""A mock of the Dataverse Web API over a local database (doc/dmt_impl_connection.md#the-mock-web-api).

It answers what the driver webapi asks, in the shapes Dataverse answers them: WhoAmI, RetrieveVersion,
EntityDefinitions with their Attributes (and the casts), relationships and keys, keyset reads with
$select / $filter / $orderby / $top, PATCH upsert (If-Match, If-None-Match), POST create, $ref
associations and $batch with Prefer: odata.continue-on-error. So the driver is tested over HTTP
as it will run, and a migration is rehearsed against two mocks.

Faults, for testing what an execution survives: throttleEvery (every n-th request answers 429 with
Retry-After), failRate (a share of the requests answers 503), latencyMs, a bearer token required.
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from dmt.local.store import LocalDataverse, LocalError
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, LOOKUP_TYPE_SET, column_unreadable_reason
from dmt.util.ids import guid_sort_key

API_PREFIX_REGEX = re.compile(r'^/api/data/v[0-9.]+/')

CAST_TYPE = {
    'StringAttributeMetadata': {'String'},
    'MemoAttributeMetadata': {'Memo'},
    'LookupAttributeMetadata': LOOKUP_TYPE_SET,
    'PicklistAttributeMetadata': {'Picklist'},
    'StateAttributeMetadata': {'State'},
    'StatusAttributeMetadata': {'Status'},
    'MultiSelectPicklistAttributeMetadata': {'MultiSelectPicklist'},
}


class QuietHTTPServer(ThreadingHTTPServer):
    """a client closing its connection is no error worth a trace"""
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys as _sys
        if isinstance(_sys.exc_info()[1], (ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class MockError(Exception):
    def __init__(self, status: int, message: str, code: str = '0x80040216'):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def label(text: str) -> dict:
    return {'UserLocalizedLabel': {'Label': text, 'LanguageCode': 1041}, 'LocalizedLabels': [{'Label': text, 'LanguageCode': 1041}]}


# ---------- $filter: a small parser for what the driver writes

TOKEN_REGEX = re.compile(r"\s*(?:(\()|(\))|('(?:[^']|'')*')|([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[A-Za-z_][A-Za-z0-9_.]*|-?[0-9.]+))")


def filter_parse(text: str):
    tokens = []
    pos = 0
    while pos < len(text):
        found = TOKEN_REGEX.match(text, pos)
        if not found:
            if text[pos:].strip() == '':
                break
            raise MockError(400, f'cannot read the $filter at {text[pos:pos + 20]!r}', '0x80060888')
        pos = found.end()
        if found.group(1):
            tokens.append(('(', None))
        elif found.group(2):
            tokens.append((')', None))
        elif found.group(3):
            tokens.append(('lit', found.group(3)[1:-1].replace("''", "'")))
        else:
            tokens.append(('word', found.group(4)))
    index = [0]

    def peek():
        return tokens[index[0]] if index[0] < len(tokens) else (None, None)

    def take():
        token = peek()
        index[0] += 1
        return token

    def expr_or():
        left = expr_and()
        while peek() == ('word', 'or'):
            take()
            right = expr_and()
            left = ('or', left, right)
        return left

    def expr_and():
        left = expr_atom()
        while peek() == ('word', 'and'):
            take()
            right = expr_atom()
            left = ('and', left, right)
        return left

    def expr_atom():
        kind, value = take()
        if kind == '(':
            inner = expr_or()
            if take()[0] != ')':
                raise MockError(400, 'a ( of the $filter is not closed', '0x80060888')
            return inner
        if kind != 'word':
            raise MockError(400, 'a $filter comparison starts with a property', '0x80060888')
        op = take()
        if op[0] != 'word' or op[1] not in ('eq', 'ne', 'gt', 'ge', 'lt', 'le'):
            raise MockError(400, f'unknown $filter operator {op[1]}', '0x80060888')
        lit_kind, lit = take()
        if lit_kind == 'word':
            if lit == 'null':
                lit = None
            elif lit in ('true', 'false'):
                lit = lit == 'true'
            elif re.match(r'^-?[0-9.]+$', lit):
                lit = float(lit) if '.' in lit else int(lit)
        return ('cmp', value, op[1], lit)
    tree = expr_or()
    return tree


def filter_eval(tree, row: dict, guid_key_set: set) -> bool:
    if tree[0] == 'and':
        return filter_eval(tree[1], row, guid_key_set) and filter_eval(tree[2], row, guid_key_set)
    if tree[0] == 'or':
        return filter_eval(tree[1], row, guid_key_set) or filter_eval(tree[2], row, guid_key_set)
    _, name, op, lit = tree
    value = row.get(name)
    if name in guid_key_set:
        value = guid_sort_key(value) if value else None
        lit = guid_sort_key(lit) if lit else None
    elif isinstance(value, str) and isinstance(lit, str):
        value, lit = value.lower(), lit.lower()
    if op == 'eq':
        return value == lit
    if op == 'ne':
        return value != lit
    if value is None or lit is None:
        return False
    try:
        return {'gt': value > lit, 'ge': value >= lit, 'lt': value < lit, 'le': value <= lit}[op]
    except TypeError:
        return False


class MockWebApi:
    """the logic, apart from HTTP: (method, path, query, header, body) -> (status, header, body)"""

    def __init__(self, store: LocalDataverse, option: Optional[dict] = None):
        self.store = store
        self.option = dict(option or {})
        self._count = 0
        self._lock = threading.Lock()
        self.log: List[str] = []

    # ---------- faults
    def fault(self, header: dict) -> Optional[Tuple[int, dict, Any]]:
        token = self.option.get('token')
        if token and header.get('authorization') != f'Bearer {token}':
            return 401, {}, {'error': {'code': '0x80040220', 'message': 'the bearer token is missing or wrong'}}
        with self._lock:
            self._count += 1
            count = self._count
        latency = float(self.option.get('latencyMs') or 0)
        if latency:
            time.sleep(latency / 1000.0)
        every = int(self.option.get('throttleEvery') or 0)
        if every and count % every == 0:
            return 429, {'Retry-After': str(self.option.get('retryAfterSec', 1))}, {'error': {'code': '0x80072322', 'message': 'Number of requests exceeded the limit of 6000 over time window of 300 seconds.'}}
        rate = float(self.option.get('failRate') or 0)
        if rate and random.random() < rate:
            return 503, {}, {'error': {'code': '0x80044151', 'message': 'the service is unavailable for a moment'}}
        return None

    # ---------- routing
    def handle(self, method: str, path: str, query: Dict[str, str], header: dict, body: bytes) -> Tuple[int, dict, Any]:
        found = self.fault(header)
        if found:
            return found
        if not API_PREFIX_REGEX.match(path):
            return 404, {}, {'error': {'code': '0x80060888', 'message': f'no route {path}'}}
        rest = unquote(API_PREFIX_REGEX.sub('', path, count=1))
        try:
            if rest == '$batch' and method == 'POST':
                return self.batch(header, body)
            return self.route(method, rest, query, header, body)
        except MockError as error:
            return error.status, {}, {'error': {'code': error.code, 'message': error.message}}
        except LocalError as error:
            return error.status, {}, {'error': {'code': error.code or '0x80040216', 'message': error.message}}

    def route(self, method: str, rest: str, query: Dict[str, str], header: dict, body: bytes) -> Tuple[int, dict, Any]:
        if method == 'GET' and rest == 'WhoAmI':
            info = self.store.info()
            return 200, {}, {'UserId': info.get('userId'), 'OrganizationId': info.get('organizationId'), 'BusinessUnitId': info.get('organizationId')}
        if method == 'GET' and rest == 'RetrieveVersion':
            return 200, {}, {'Version': self.store.info().get('version', '9.2.0.0')}
        if rest.startswith('EntityDefinitions'):
            return self.metadata(rest, query)
        if method == 'GET' and rest == 'GlobalOptionSetDefinitions':
            return 200, {}, {'value': [{'Name': choice['name'], 'IsGlobal': True, 'IsCustomOptionSet': True, 'DisplayName': label(choice.get('displayName') or choice['name']),
                                        'Options': [{'Value': option.get('value'), 'Label': label(option.get('label') or '')} for option in choice.get('optionList') or []]}
                                       for choice in self.store.schema.get('choiceList') or [] if choice.get('isGlobal')]}
        found = re.match(r'^([A-Za-z0-9_]+)(?:\(([0-9a-fA-F-]{36})\))?(?:/([A-Za-z0-9_]+)/\$ref)?$', rest)
        if not found:
            raise MockError(404, f'Resource not found for the segment {rest!r}.', '0x80060888')
        entity_set, rid, navigation = found.group(1), found.group(2), found.group(3)
        table = self.store.table_of_entity_set(entity_set)
        if navigation:
            if method != 'POST':
                raise MockError(405, 'only POST makes an association here')
            data = json.loads(body or b'{}')
            target = re.search(r'/([A-Za-z0-9_]+)\(([0-9a-fA-F-]{36})\)\s*$', str(data.get('@odata.id') or ''))
            if not target:
                raise MockError(400, '@odata.id names no row')
            target_table = self.store.table_of_entity_set(target.group(1))
            self.store.associate(table['logical'], rid, navigation, target_table['logical'], target.group(2))
            return 204, {}, None
        if method == 'GET':
            if rid:
                row = self.store.row_get(table['logical'], rid)
                if row is None:
                    raise MockError(404, f'{table["logical"]} With Id = {rid} Does Not Exist', '0x80040217')
                return 200, {}, self.row_answer(table, row, query.get('$select'), self.is_annotated(header))
            if query.get('fetchXml'):
                return 200, {}, self.fetch_query(table, query['fetchXml'], self.is_annotated(header))
            return 200, {}, self.rows_query(table, query, self.is_annotated(header))
        if method in ('PATCH', 'POST'):
            values = self.body_values(table, json.loads(body or b'{}'))
            if method == 'POST':
                mode, rid = 'create', rid or values.pop(table['primaryId'], None)
            elif header.get('if-match') == '*':
                mode = 'update'
            elif header.get('if-none-match') == '*':
                mode = 'create'
            else:
                mode = 'upsert'
            if mode == 'create' and rid and self.store.row_get(table['logical'], rid) is not None:
                raise MockError(412 if method == 'PATCH' else 409, 'A record with matching key values already exists.', '0x80040237')
            new_id, _ = self.store.upsert(table['logical'], rid, values, mode=mode)
            return 204, {'OData-EntityId': f'{entity_set}({new_id})'}, None
        if method == 'DELETE' and rid:
            self.store.delete(table['logical'], rid)
            return 204, {}, None
        raise MockError(405, f'{method} is not served on {rest}')

    def body_values(self, table: dict, data: dict) -> dict:
        column_by = self.store.index.column_by_table.get(table['logical'], {})
        nav_to_column = {}
        for column in column_by.values():
            if column.get('navigation'):
                nav_to_column[column['navigation']] = column
            for target, nav in (column.get('navigationByTarget') or {}).items():
                nav_to_column[nav] = column
        values = {}
        for key, value in data.items():
            if key.endswith('@odata.bind'):
                nav = key[:-len('@odata.bind')]
                column = nav_to_column.get(nav)
                if not column:
                    raise MockError(400, f"An undeclared property '{nav}' which only has property annotations in the payload but no property value was found in the payload.", '0x80060888')
                found = re.match(r'^/?([A-Za-z0-9_]+)\(([0-9a-fA-F-]{36})\)$', str(value))
                if not found:
                    raise MockError(400, f'the binding {value} names no row')
                target = self.store.table_of_entity_set(found.group(1))
                values[column['logical']] = {'table': target['logical'], 'id': found.group(2)}
            elif key.startswith('@'):
                continue
            else:
                values[key] = value
        return values

    def row_answer(self, table: dict, row: dict, select: Optional[str], is_annotated: bool = False) -> dict:
        """is_annotated: the request prefers the formatted values: a lookup then carries the primary
        name of the record it refers to, as Dataverse answers it"""
        column_by = self.store.index.column_by_table.get(table['logical'], {})
        name_list = select.split(',') if select else list(row.keys())
        out = {}
        for name in name_list:
            found = re.match(r'^_(.+)_value$', name)
            logical = found.group(1) if found else name
            column = column_by.get(logical)
            if column_unreadable_reason(column):
                # a column the metadata has and the entity type of the Web API does not: asked for, Dataverse
                # refuses the request; not asked for (no $select), it is not in the answer
                if not select:
                    continue
                raise MockError(400, f"Could not find a property named '{name}' on type 'Microsoft.Dynamics.CRM.{table['logical']}'.", '0x80060888')
            if column and column.get('type') in LOOKUP_TYPE_SET:
                out[f'_{logical}_value'] = row.get(logical)
                if is_annotated and row.get(logical):
                    shown = self.lookup_name(column, row.get(logical))
                    if shown is not None:
                        out[f'_{logical}_value@OData.Community.Display.V1.FormattedValue'] = shown
            elif column or logical == table['primaryId'] or logical in row:
                out[logical] = row.get(logical)
            else:
                raise MockError(400, f"Could not find a property named '{name}' on type 'Microsoft.Dynamics.CRM.{table['logical']}'.", '0x80060888')
        return out

    def lookup_name(self, column: dict, rid: str) -> Optional[str]:
        for target in column.get('targetList') or []:
            target_table = self.store.index.table(target)
            found = self.store.row_get(target, rid) if target_table and target_table.get('primaryName') else None
            if found is not None:
                return found.get(target_table['primaryName'])
        return None

    @staticmethod
    def is_annotated(header: dict) -> bool:
        prefer = str(header.get('prefer') or '')
        return 'odata.include-annotations' in prefer and ('FormattedValue' in prefer or '"*"' in prefer)

    def rows_query(self, table: dict, query: Dict[str, str], is_annotated: bool = False) -> dict:
        column_by = self.store.index.column_by_table.get(table['logical'], {})
        guid_key_set = {table['primaryId']} | {f'_{c["logical"]}_value' for c in column_by.values() if c.get('type') in LOOKUP_TYPE_SET}
        order = (query.get('$orderby') or '').strip()
        descending = order.endswith(' desc')
        order_name = order.split(' ')[0] if order else ''
        if order_name and order_name != table['primaryId']:
            raise MockError(400, 'the mock orders by the primary id only')
        top = int(query.get('$top') or 5000)
        tree = filter_parse(query['$filter']) if query.get('$filter') else None
        out = []
        for row in self.store.row_scan(table['logical'], descending=descending):
            view = dict(row)
            for column in column_by.values():
                if column.get('type') in LOOKUP_TYPE_SET:
                    view[f'_{column["logical"]}_value'] = row.get(column['logical'])
            if tree is None or filter_eval(tree, view, guid_key_set):
                out.append(self.row_answer(table, row, query.get('$select'), is_annotated))
                if len(out) >= top:
                    break
        return {'@odata.context': f'$metadata#{table["entitySet"]}', 'value': out}

    def fetch_query(self, table: dict, fetch_xml: str, is_annotated: bool = False) -> dict:
        """GET {set}?fetchXml=…: a page of the rows the query answers (dmt/local/fetchxml.py), as the Web API
        writes them: a lookup of the first table as _{column}_value, what is shown of a value as its
        formatted value (asked for), whether more rows follow and the cookie of the page"""
        from urllib.parse import quote
        from dmt.local.fetchxml import fetch_run
        found = fetch_run(self.store, fetch_xml)
        if found['table'] != table['logical']:
            raise MockError(400, f"the query reads {found['table']}, asked of the set of {table['logical']}")
        lookup_key_set = set(found['lookupKeyList'])
        out = []
        for row in found['rowList']:
            record = {}
            for key, value in row['value'].items():
                name = f'_{key}_value' if key in lookup_key_set else key
                record[name] = value
                if is_annotated and key in row['text']:
                    record[f'{name}@OData.Community.Display.V1.FormattedValue'] = row['text'][key]
            out.append(record)
        answer = {'@odata.context': f'$metadata#{table["entitySet"]}', 'value': out}
        if found['isMore']:
            page = int(re.search(r'<fetch\b[^>]*\bpage="(\d+)"', fetch_xml).group(1)) if re.search(r'<fetch\b[^>]*\bpage="(\d+)"', fetch_xml) else 1
            answer['@Microsoft.Dynamics.CRM.morerecords'] = True
            cookie = quote(quote(f'<cookie page="{page}" />', safe=''), safe='')
            answer['@Microsoft.Dynamics.CRM.fetchxmlpagingcookie'] = f'<cookie pagenumber="{page + 1}" pagingcookie="{cookie}" istracking="False" />'
        return answer

    # ---------- metadata
    def metadata(self, rest: str, query: Dict[str, str]) -> Tuple[int, dict, Any]:
        if rest == 'EntityDefinitions':
            table_list = self.store.index.table_list()
            if query.get('$filter'):
                tree = filter_parse(query['$filter'])
                table_list = [table for table in table_list if filter_eval(tree, {'LogicalName': table['logical']}, set())]
            return 200, {}, {'value': [self.table_definition(table) for table in table_list]}
        found = re.match(r"^EntityDefinitions\(LogicalName='([^']+)'\)(?:/([A-Za-z]+))?(?:/Microsoft\.Dynamics\.CRM\.([A-Za-z]+))?$", rest)
        if not found:
            raise MockError(404, f'no metadata route {rest}', '0x80060888')
        table = self.store.table_require(found.group(1))
        part, cast = found.group(2), found.group(3)
        if not part:
            return 200, {}, self.table_definition(table)
        if part == 'Attributes':
            return 200, {}, {'value': self.attribute_list(table, cast)}
        if part == 'ManyToOneRelationships':
            value = []
            for column in table.get('columnList') or []:
                if column.get('type') in LOOKUP_TYPE_SET:
                    for target in column.get('targetList') or []:
                        nav = (column.get('navigationByTarget') or {}).get(target) or column.get('navigation') or column['logical']
                        value.append({'SchemaName': f'{table["logical"]}_{column["logical"]}_{target}', 'ReferencingAttribute': column['logical'],
                                      'ReferencedEntity': target, 'ReferencingEntityNavigationPropertyName': nav})
            return 200, {}, {'value': value}
        if part == 'ManyToManyRelationships':
            value = []
            for rel in self.store.schema.get('relationshipManyToManyList') or []:
                if table['logical'] in (rel['table1'], rel['table2'], rel['intersect']):
                    value.append({'SchemaName': rel['schema'], 'IntersectEntityName': rel['intersect'],
                                  'Entity1LogicalName': rel['table1'], 'Entity1IntersectAttribute': rel['column1'], 'Entity1NavigationPropertyName': rel.get('navigation1'),
                                  'Entity2LogicalName': rel['table2'], 'Entity2IntersectAttribute': rel['column2'], 'Entity2NavigationPropertyName': rel.get('navigation2')})
            return 200, {}, {'value': value}
        if part == 'Keys':
            return 200, {}, {'value': [{'LogicalName': key['logical'], 'KeyAttributes': key['columnList']} for key in table.get('keyList') or []]}
        raise MockError(404, f'no metadata route {rest}', '0x80060888')

    @staticmethod
    def table_definition(table: dict) -> dict:
        return {'LogicalName': table['logical'], 'EntitySetName': table.get('entitySet'), 'PrimaryIdAttribute': table.get('primaryId'),
                'PrimaryNameAttribute': table.get('primaryName'), 'IsIntersect': bool(table.get('isIntersect')),
                'IsCustomEntity': bool(table.get('isCustom')), 'DisplayName': label(table.get('name') or table['logical'])}

    def attribute_list(self, table: dict, cast: Optional[str]) -> List[dict]:
        out = []
        for column in table.get('columnList') or []:
            kind = column.get('type')
            if cast and kind not in CAST_TYPE.get(cast, set()):
                continue
            one = {'LogicalName': column['logical'], 'AttributeType': kind, 'DisplayName': label(column.get('name') or column['logical']),
                   'RequiredLevel': {'Value': 'ApplicationRequired' if column.get('isRequired') else 'None'},
                   'IsValidForCreate': column.get('isValidForCreate') is not False, 'IsValidForUpdate': column.get('isValidForUpdate') is not False,
                   'IsValidForRead': column.get('isValidForRead') is not False, 'AttributeOf': None, 'IsPrimaryId': column['logical'] == table.get('primaryId'), 'IsPrimaryName': column['logical'] == table.get('primaryName')}
            if cast in ('StringAttributeMetadata', 'MemoAttributeMetadata'):
                one['MaxLength'] = column.get('maxLength') or 100
            if cast == 'LookupAttributeMetadata':
                one['Targets'] = column.get('targetList') or []
            if cast and cast.endswith('PicklistAttributeMetadata') or cast in ('StateAttributeMetadata', 'StatusAttributeMetadata'):
                choice = self.store.index.choice_by_name.get(column.get('choice') or '') or {'name': column.get('choice'), 'optionList': []}
                one['OptionSet'] = {'Name': choice.get('name'), 'IsGlobal': choice.get('isGlobal', True),
                                    'Options': [{'Value': option['value'], 'Label': label(option.get('label') or '')} for option in choice.get('optionList') or []]}
            out.append(one)
        return out

    # ---------- $batch
    def batch(self, header: dict, body: bytes) -> Tuple[int, dict, Any]:
        found = re.search(r'boundary="?([^";]+)"?', header.get('content-type', ''))
        if not found:
            raise MockError(400, 'a $batch request is multipart/mixed with a boundary')
        boundary = found.group(1)
        is_continue = 'odata.continue-on-error' in header.get('prefer', '')
        text = body.decode('utf-8')
        answer_boundary = f'batchresponse_{int(time.time() * 1000)}'
        part_out = []
        is_stopped = False
        for part in text.split(f'--{boundary}'):
            part = part.strip('\r\n')
            if not part or part == '--':
                continue
            if is_stopped:
                break
            mime_end = re.search(r'\r?\n\r?\n', part)
            http = part[mime_end.end():] if mime_end else ''
            head_end = re.search(r'\r?\n\r?\n', http)
            head_text = http[:head_end.start()] if head_end else http
            body_text = http[head_end.end():] if head_end else ''
            line_list = head_text.splitlines()
            request_line = re.match(r'^(GET|POST|PATCH|DELETE|PUT)\s+(\S+)\s+HTTP/1\.\d', line_list[0] if line_list else '')
            if not request_line:
                continue
            sub_header = {}
            for line in line_list[1:]:
                key, _, value = line.partition(':')
                sub_header[key.strip().lower()] = value.strip()
            url = urlparse(request_line.group(2))
            sub_path = url.path if url.path.startswith('/api/') else '/api/data/v9.2/' + url.path.lstrip('/')
            sub_query = {key: value[0] for key, value in parse_qs(url.query).items()}
            try:
                status, out_header, out_body = self.route(request_line.group(1), unquote(API_PREFIX_REGEX.sub('', sub_path, count=1)), sub_query, sub_header, body_text.strip().encode('utf-8'))
            except MockError as error:
                status, out_header, out_body = error.status, {}, {'error': {'code': error.code, 'message': error.message}}
            except LocalError as error:
                status, out_header, out_body = error.status, {}, {'error': {'code': error.code or '0x80040216', 'message': error.message}}
            reason = {200: 'OK', 201: 'Created', 204: 'No Content'}.get(status, 'Error')
            head = [f'--{answer_boundary}', 'Content-Type: application/http', 'Content-Transfer-Encoding: binary', '', f'HTTP/1.1 {status} {reason}']
            for key, value in out_header.items():
                head.append(f'{key}: {value}')
            if out_body is not None:
                head.append('Content-Type: application/json; odata.metadata=minimal')
            head.append('')
            head.append(json.dumps(out_body, ensure_ascii=False) if out_body is not None else '')
            part_out.append('\r\n'.join(head))
            if status >= 400 and not is_continue:
                is_stopped = True
        raw = ('\r\n'.join(part_out) + f'\r\n--{answer_boundary}--\r\n').encode('utf-8')
        return 200, {'Content-Type': f'multipart/mixed; boundary={answer_boundary}'}, raw


class _Handler(BaseHTTPRequestHandler):
    api: MockWebApi = None
    protocol_version = 'HTTP/1.1'

    def log_message(self, format, *args):  # quiet
        pass

    def _serve(self, method: str):
        url = urlparse(self.path)
        query = {key: value[0] for key, value in parse_qs(url.query, keep_blank_values=True).items()}
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else b''
        header = {key.lower(): value for key, value in self.headers.items()}
        status, out_header, out_body = self.api.handle(method, url.path, query, header, body)
        if isinstance(out_body, (bytes, bytearray)):
            raw = bytes(out_body)
        elif out_body is None:
            raw = b''
        else:
            raw = json.dumps(out_body, ensure_ascii=False).encode('utf-8')
            out_header.setdefault('Content-Type', 'application/json; odata.metadata=minimal')
        self.send_response(status)
        for key, value in out_header.items():
            self.send_header(key, value)
        self.send_header('OData-Version', '4.0')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        if raw:
            self.wfile.write(raw)

    def do_GET(self):
        self._serve('GET')

    def do_POST(self):
        self._serve('POST')

    def do_PATCH(self):
        self._serve('PATCH')

    def do_DELETE(self):
        self._serve('DELETE')


class MockServer:
    """the mock on a port of 127.0.0.1, in a thread of its own"""

    def __init__(self, store: LocalDataverse, port: int = 0, option: Optional[dict] = None):
        self.api = MockWebApi(store, option)
        handler = type('Handler', (_Handler,), {'api': self.api})
        self.server = QuietHTTPServer(('127.0.0.1', port), handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f'http://127.0.0.1:{self.port}'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> 'MockServer':
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
