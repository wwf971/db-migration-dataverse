// Reading Dataverse for the steps of batch.js: a FetchXML query sent through the Web API
// (GET {table set}?fetchXml=..., or inside a $batch when the address would be too long), every page
// of its answer, as rows. It needs fetch (Node.js 18 and later have it; a browser too).
//
//   a row        Row: the columns of the first table as "alias.column", those of a linked table as
//                "alias.column" too (the alias its link-entity has in the query). A table read once
//                for several joins has no alias yet: its columns are "column", and each join names them
//   a value      as SQL Server holds it, by the type of its column (read once per table from the
//                metadata: EntityDefinitions): a choice is its number, a lookup the Guid of the row it
//                points at, money and decimal a Decimal; a date and time a Date, in UTC
//   a label      what the database views call {column}name (the text of a choice, the name of the
//                row a lookup points at): "alias.column@label", the formatted value the Web API answers
//
// Written once for every batch made by tsql2javascript: what is particular to this batch is in batch.js.
import { Row } from './rows.js';
import { Decimal, Guid, Sql } from './sql.js';

const FORMATTED = '@OData.Community.Display.V1.FormattedValue';
const PAGING_COOKIE = '@Microsoft.Dynamics.CRM.fetchxmlpagingcookie';
const MORE_RECORDS = '@Microsoft.Dynamics.CRM.morerecords';
// what a row of the Web API holds as such (_x_value: a lookup of the first table)
const LOOKUP_COLUMN = /^_(.+)_value$/;
// the types of column whose values are not what JSON writes them as
const WHOLE_TYPE = new Set(['Integer', 'BigInt', 'Picklist', 'State', 'Status']);
const DECIMAL_TYPE = new Set(['Decimal', 'Money']);
const GUID_TYPE = new Set(['Uniqueidentifier', 'Lookup', 'Customer', 'Owner']);
// throttled (service protection), or the service not there for a moment: asked again after it says
const RETRY_STATUS = new Set([429, 503]);
const RETRY_MAX = 6;

export class Dataverse {
  /** The rows of a page: the most Dataverse answers at once. */
  static PageSize = 5000;

  /** The keys of one request of a read by key: a query cannot name any number of values. */
  static KeyChunkSize = 500;

  /** The longest address sent as it is; a longer one goes inside a $batch (up to 64 KB). */
  static UrlMax = 30000;

  static LabelSuffix = '@label';

  /**
   * url: the address of the environment (https://yourorg.crm.dynamics.com); tokenGet(): an access
   * token for it; apiVersion: of the Web API (9.2); fetch: what sends a request (the global one)
   */
  constructor({ url, tokenGet, apiVersion = '9.2', fetch: send = globalThis.fetch, log = () => {} }) {
    if (typeof send !== 'function') throw new Error('No fetch to send requests with: Node.js 18 or later has it.');
    this.url = String(url).replace(/\/+$/, '');
    this.apiVersion = apiVersion;
    this.tokenGet = tokenGet;
    this.send = send;
    this.log = log;
    this.tableByName = new Map();
  }

  /**
   * The connection of the batch, of a connection string:
   *   AuthType=ClientSecret;Url=https://org.crm.dynamics.com;ClientId=...;ClientSecret=...[;TenantId=...][;Authority=...]
   *   AuthType=Token;Url=https://org.crm.dynamics.com;Token=...      a token got elsewhere (az account get-access-token)
   * Without TenantId the tenant is the one the environment names when it is asked without a token.
   */
  static async connect(connectionString, { apiVersion = '9.2', fetch: send = globalThis.fetch, log = () => {} } = {}) {
    const said = connectionRead(connectionString);
    const url = said.url;
    if (!url) throw new Error('The connection string names no Url.');
    const authType = (said.authtype ?? 'ClientSecret').toLowerCase();
    let tokenGet;
    if (authType === 'token') {
      if (!said.token) throw new Error('AuthType=Token: the connection string names no Token.');
      tokenGet = async () => said.token;
    } else if (authType === 'clientsecret') {
      if (!said.clientid || !said.clientsecret) throw new Error('AuthType=ClientSecret: the connection string needs ClientId and ClientSecret.');
      const authority = said.authority ?? (said.tenantid ? `https://login.microsoftonline.com/${said.tenantid}` : await authorityFind(send, url, apiVersion));
      tokenGet = tokenByClientSecret(send, authority, said.clientid, said.clientsecret, `${new URL(url).origin}/.default`);
    } else {
      throw new Error(`AuthType=${said.authtype} has no rule in dataverse.js: ClientSecret or Token.`);
    }
    const service = new Dataverse({ url, tokenGet, apiVersion, fetch: send, log });
    // a first request: a connection that cannot read fails here, before any step
    await service.request(`${service.base}/WhoAmI`);
    return service;
  }

  get base() {
    return `${this.url}/api/data/v${this.apiVersion}`;
  }

  /**
   * Every row a FetchXML query answers.
   * rootAlias: what the columns of its first table are called in the rows ("alias.column"); "" when
   * the rows are those of a table read once for several joins, each of which names them itself.
   * parameters: the values that stand in the query as {name}; a NULL among them answers no row,
   * since a comparison with NULL is never true.
   * isPagingCookie: false for a query whose link-entity can find several rows for one: the
   * pages are then asked for by their number alone (a paging cookie can lose rows there).
   */
  async read(fetchXml, rootAlias, parameters, isPagingCookie) {
    const rows = [];
    const text = fill(fetchXml, parameters);
    if (text !== null) await this.readPages(text, rootAlias, isPagingCookie, rows);
    return rows;
  }

  /**
   * The rows of a query whose column is one of the keys: the query holds {keys} as the values of
   * an "in" condition, and is sent once per KeyChunkSize keys. No key, no request.
   */
  async readByKey(fetchXml, rootAlias, keys, parameters, isPagingCookie) {
    const rows = [];
    const text = fill(fetchXml, parameters);
    if (text === null) return rows;
    const place = '<value>{keys}</value>';
    if (!text.includes(place)) throw new Error(`The query read by key has no ${place}.`);
    for (let start = 0; start < keys.length; start += Dataverse.KeyChunkSize) {
      const values = keys.slice(start, start + Dataverse.KeyChunkSize).map((key) => `<value>${xmlEscape(Dataverse.valueText(key))}</value>`).join('');
      await this.readPages(text.replace(place, values), rootAlias, isPagingCookie, rows);
    }
    return rows;
  }

  /** A value as a FetchXML condition takes it. A date and time is written in UTC, with Z: the query then reads it as the database holds it. */
  static valueText(value) {
    if (value instanceof Date) return `${value.toISOString().slice(0, 19)}Z`;
    if (value instanceof Guid) return value.text;
    if (typeof value === 'boolean') return value ? '1' : '0';
    return Sql.toText(value);
  }

  /**
   * The bound a read tests in place of "column >= value": the same value, a date and time one
   * second earlier (a query compares to the second). It only narrows what is read: the step
   * after the read tests exactly.
   */
  static low(value) {
    return value instanceof Date ? new Date(value.getTime() - 1000) : value;
  }

  /** The bound a read tests in place of "column <= value": a date and time one second later. */
  static high(value) {
    return value instanceof Date ? new Date(value.getTime() + 1000) : value;
  }

  async readPages(fetchXml, rootAlias, isPagingCookie, rows) {
    const table = attributeOf(/<entity\b[^>]*>/.exec(fetchXml)?.[0] ?? '', 'name');
    if (!table) throw new Error('The query names no entity.');
    const info = await this.tableInfo(table);
    // the type of each column of the answer, by the alias of its table (the first table: rootAlias)
    const typeByAlias = new Map([['', info.typeByColumn]]);
    for (const link of fetchXml.matchAll(/<link-entity\b[^>]*>/g)) {
      const alias = attributeOf(link[0], 'alias');
      if (alias) typeByAlias.set(alias.toLowerCase(), (await this.tableInfo(attributeOf(link[0], 'name'))).typeByColumn);
    }
    // a query with top answers its rows at once, and takes no page
    const isPaged = !/^<fetch\b[^>]*\btop\s*=/.test(fetchXml.trimStart());
    let text = isPaged ? fetchAttributeSet(fetchXml, 'count', String(Dataverse.PageSize)) : fetchXml;
    for (let page = 1; ; page += 1) {
      if (isPaged) text = fetchAttributeSet(text, 'page', String(page));
      const answer = await this.request(`${this.base}/${info.entitySetName}?fetchXml=${encodeURIComponent(text)}`);
      for (const record of answer.value ?? []) rows.push(toRow(record, rootAlias, typeByAlias));
      if (!isPaged || answer[MORE_RECORDS] !== true) break;
      const cookie = isPagingCookie ? pagingCookieOf(answer[PAGING_COOKIE]) : '';
      if (cookie) text = fetchAttributeSet(text, 'paging-cookie', cookie);
    }
  }

  /** Of a table: the name of its set in the Web API, and the type of each of its columns (EntityDefinitions, once per table). */
  async tableInfo(table) {
    const name = String(table).toLowerCase();
    if (!this.tableByName.has(name)) {
      const promise = this.request(`${this.base}/EntityDefinitions(LogicalName='${encodeURIComponent(name)}')?$select=EntitySetName&$expand=Attributes($select=LogicalName,AttributeType)`)
        .then((answer) => ({ entitySetName: answer.EntitySetName, typeByColumn: new Map((answer.Attributes ?? []).map((one) => [String(one.LogicalName).toLowerCase(), one.AttributeType])) }));
      this.tableByName.set(name, promise);
      promise.catch(() => this.tableByName.delete(name));
    }
    return this.tableByName.get(name);
  }

  /** A GET of the Web API, as JSON. An address too long for a GET is sent inside a $batch. */
  async request(url) {
    return url.length > Dataverse.UrlMax ? this.batchRequest(url) : this.call(url, { method: 'GET' }, async (answer) => answer.json());
  }

  async batchRequest(url) {
    const boundary = `batch_${Math.random().toString(36).slice(2)}`;
    const body = [`--${boundary}`, 'Content-Type: application/http', 'Content-Transfer-Encoding: binary', '', `GET ${url} HTTP/1.1`, 'Accept: application/json',
      'Prefer: odata.include-annotations="*"', '', `--${boundary}--`, ''].join('\r\n');
    return this.call(`${this.base}/$batch`, { method: 'POST', body, headers: { 'Content-Type': `multipart/mixed; boundary=${boundary}` } }, async (answer) => batchAnswerRead(answer));
  }

  // a request with the token, asked again when throttled or when the token ran out
  async call(url, { method, body, headers = {} }, read) {
    let isTokenNew = false;
    for (let attempt = 1; ; attempt += 1) {
      const answer = await this.send(url, {
        method, body,
        headers: { Authorization: `Bearer ${await this.tokenGet(isTokenNew)}`, Accept: 'application/json', 'OData-MaxVersion': '4.0', 'OData-Version': '4.0', Prefer: 'odata.include-annotations="*"', ...headers },
      });
      if (answer.ok) return read(answer);
      if (answer.status === 401 && !isTokenNew) { isTokenNew = true; continue; }
      if (RETRY_STATUS.has(answer.status) && attempt < RETRY_MAX) {
        const wait = Number(answer.headers.get('Retry-After')) || 5;
        this.log(`Dataverse asks to wait ${wait} s (${answer.status}); asked again then`);
        await new Promise((done) => setTimeout(done, wait * 1000));
        continue;
      }
      throw new Error(`Dataverse answered ${answer.status} to ${method} ${url.slice(0, 160)}: ${await errorTextOf(answer)}`);
    }
  }
}

// ---------- reading an answer

/** A record of the Web API as a Row. */
function toRow(record, rootAlias, typeByAlias) {
  const row = new Row();
  for (const [key, value] of Object.entries(record)) {
    if (key.includes('@')) continue;
    // a lookup of the first table comes as _column_value; a column of a linked table as alias.column
    const column = LOOKUP_COLUMN.exec(key)?.[1] ?? key;
    const dot = column.lastIndexOf('.');
    const name = dot >= 0 || rootAlias === '' ? column : `${rootAlias}.${column}`;
    const type = (dot >= 0 ? typeByAlias.get(column.slice(0, dot).toLowerCase()) : typeByAlias.get(''))?.get(column.slice(dot + 1).toLowerCase());
    row.set(name, plain(value, type));
    const label = record[`${key}${FORMATTED}`];
    if (label !== undefined && label !== null) row.set(name + Dataverse.LabelSuffix, label);
  }
  return row;
}

// A value of the Web API as SQL Server holds it in the column, by its type
function plain(value, type) {
  if (value == null) return null;
  if (DECIMAL_TYPE.has(type)) return Decimal.of(value);
  if (WHOLE_TYPE.has(type)) return Number(value);
  if (GUID_TYPE.has(type) && typeof value === 'string') return new Guid(value);
  if (type === 'DateTime' && typeof value === 'string') {
    const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00Z` : value);
    return Number.isNaN(date.getTime()) ? value : date;
  }
  if (type === 'Boolean') return value === true || value === 1 || value === 'true';
  return value;
}

// the paging cookie of an answer, as the fetch of the next page takes it: the text the annotation holds, encoded twice
function pagingCookieOf(annotation) {
  if (!annotation) return '';
  const said = attributeOf(String(annotation), 'pagingcookie');
  return said ? decodeURIComponent(decodeURIComponent(said)) : '';
}

// the answer of a $batch holding one GET: the JSON of that GET
async function batchAnswerRead(answer) {
  const text = await answer.text();
  const status = /HTTP\/1\.1 (\d{3})/.exec(text);
  const body = text.slice(text.indexOf('{'), text.lastIndexOf('}') + 1);
  if (!status || status[1] !== '200') throw new Error(`Dataverse answered ${status?.[1] ?? '?'} inside a $batch: ${body.slice(0, 600)}`);
  return JSON.parse(body);
}

async function errorTextOf(answer) {
  const text = await answer.text().catch(() => '');
  try {
    return JSON.parse(text).error?.message ?? text.slice(0, 600);
  } catch {
    return text.slice(0, 600);
  }
}

// ---------- the text of a query

// The query with its {name} places filled; null when a value is NULL (no row can pass).
function fill(fetchXml, parameters) {
  let text = fetchXml;
  if (!parameters) return text;
  for (const [name, value] of Object.entries(parameters)) {
    if (value == null) return null;
    text = text.split(`{${name}}`).join(xmlEscape(Dataverse.valueText(value)));
  }
  return text;
}

// an attribute of the element <fetch> set (added, or its value replaced)
function fetchAttributeSet(fetchXml, name, value) {
  const start = fetchXml.indexOf('<fetch');
  const end = fetchXml.indexOf('>', start);
  if (start < 0 || end < 0) throw new Error('The query has no <fetch>.');
  const isEmpty = fetchXml[end - 1] === '/';
  let head = fetchXml.slice(start, isEmpty ? end - 1 : end);
  const attribute = new RegExp(`\\s${name}\\s*=\\s*("[^"]*"|'[^']*')`);
  const written = ` ${name}="${xmlEscape(value)}"`;
  head = attribute.test(head) ? head.replace(attribute, written) : head + written;
  return fetchXml.slice(0, start) + head + fetchXml.slice(isEmpty ? end - 1 : end);
}

// the value of an attribute of one element written as text, unescaped
function attributeOf(element, name) {
  const found = new RegExp(`\\s${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)')`).exec(element);
  return found ? xmlUnescape(found[1] ?? found[2]) : '';
}

const xmlEscape = (text) => String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&apos;');
const xmlUnescape = (text) => String(text).replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, '&');

// ---------- the connection

// Key=Value;Key=Value, the keys in small letters; a value may be quoted
function connectionRead(text) {
  const out = {};
  for (const part of String(text ?? '').split(';')) {
    const equal = part.indexOf('=');
    if (equal <= 0) continue;
    const value = part.slice(equal + 1).trim();
    out[part.slice(0, equal).trim().toLowerCase()] = /^(['"]).*\1$/.test(value) ? value.slice(1, -1) : value;
  }
  return out;
}

// the authority of the tenant of an environment: what it names when it is asked without a token
async function authorityFind(send, url, apiVersion) {
  const answer = await send(`${String(url).replace(/\/+$/, '')}/api/data/v${apiVersion}/`, { method: 'GET' });
  const found = /authorization_uri="?([^",\s]+)/i.exec(answer.headers.get('WWW-Authenticate') ?? '');
  if (!found) throw new Error('The environment named no tenant: give TenantId in the connection string.');
  return found[1].replace(/\/oauth2.*$/, '');
}

// the token of an application (client credentials of Microsoft Entra ID), kept until a little before it ends
function tokenByClientSecret(send, authority, clientId, clientSecret, scope) {
  let token = '';
  let until = 0;
  return async (isNew = false) => {
    if (!isNew && token && Date.now() < until) return token;
    const answer = await send(`${authority}/oauth2/v2.0/token`, {
      method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ client_id: clientId, client_secret: clientSecret, scope, grant_type: 'client_credentials' }).toString(),
    });
    const said = await answer.json().catch(() => ({}));
    if (!answer.ok || !said.access_token) throw new Error(`No token for ${scope}: ${said.error_description ?? said.error ?? answer.status}`);
    token = said.access_token;
    until = Date.now() + (Number(said.expires_in) || 3600) * 1000 - 120000;
    return token;
  };
}
