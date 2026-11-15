// A stand-in for Dataverse, for the programs tsql2javascript writes from the examples to run without one
// (tests/test_tsql2javascript.py, TestProgramRuns): ../tsql2csharp_harness/FakeService.cs answering the
// Web API instead of the SDK. It is a fetch, given to the Dataverse of the program's runtime/dataverse.js.
//
//   FakeWebApi    answers
//                   GET  EntityDefinitions(LogicalName='t')  the set of the table ({table}s) and the type
//                                                            declared for each of its columns
//                   GET  {table}s?fetchXml=...               from records held here, two a page, applying the
//                                                            filters and the link-entities of the query
//                   POST $batch                              GETs inside a multipart body (an address too
//                                                            long for a GET), each answered as above
//                 and logs each FetchXML read as FakeService.cs does:
//                   "{entity} page {page} cookie {paging-cookie or -} values {count of <value> elements}"
//   row           a record of a table, as the harness writes it (Table.Row of FakeService.cs)
//   lookup        the value of a lookup column: the row it points at, and the name shown for it (EntityReference)
//   programLoad   the modules of a program tsql2javascript exported, from its folder
//   programRun    the program run on the stand-in, and what the harness prints: the steps, the requests, the CSV text
//
// A record is shaped as the Web API shapes it: a column of the first table is "column", a lookup of it
// "_column_value"; a column of a linked table "alias.column", a lookup too; a label (the name of the row a
// lookup points at, or the text given as "column@label") is the annotation
// "{key}@OData.Community.Display.V1.FormattedValue" beside the key; a date and time "2026-11-01T20:30:00Z";
// an empty column is not answered. Annotations are answered only as the header Prefer asks for them.
//
// Each folder beside this file is the harness of one example: rows chosen so that every rule of the
// example decides something, run on them, and the CSV text printed for the test to read.
import { randomUUID } from 'node:crypto';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const API = '/api/data/v9.2';
const FORMATTED = 'OData.Community.Display.V1.FormattedValue';
const LOOKUP_TABLE = 'Microsoft.Dynamics.CRM.lookuplogicalname';
const MORE_RECORDS = 'Microsoft.Dynamics.CRM.morerecords';
const PAGING_COOKIE = 'Microsoft.Dynamics.CRM.fetchxmlpagingcookie';
// the types of column, by what a record holds for them
const LOOKUP_TYPE = new Set(['Lookup', 'Customer', 'Owner']);
const NUMBER_TYPE = new Set(['Integer', 'BigInt', 'Picklist', 'State', 'Status', 'Decimal', 'Money', 'Double']);
const TEXT_TYPE = new Set(['String', 'Memo']);
const GUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
// the longest address Dataverse takes in a GET: a longer one is answered 414, and goes inside a $batch
const URL_MAX = 32768;
const PAGE_SIZE = 2;   // small pages, so the paging of the program is run
const STATUS_TEXT = { 200: 'OK', 400: 'Bad Request', 401: 'Unauthorized', 404: 'Not Found', 405: 'Method Not Allowed', 414: 'URI Too Long' };

/** The value of a lookup column: the table and the id of the row it points at, and the name shown for it (EntityReference.Name). */
export class Lookup {
  constructor(table, id, name = null) {
    this.table = table;
    this.id = id;
    this.name = name;
  }
}

export const lookup = (table, id, name = null) => new Lookup(table, id, name);

/** A record of a table: its id, then its columns by name; a name ending in @label is the text shown for the column. */
export function row(table, id, columns = {}) {
  const out = { table, values: new Map([[`${table}id`, id]]), labels: new Map() };
  for (const [name, value] of Object.entries(columns)) {
    if (name.endsWith('@label')) out.labels.set(name.slice(0, -6), value);
    // Dataverse holds a date and time to the second
    else if (value != null) out.values.set(name, value instanceof Date ? new Date(Math.floor(value.getTime() / 1000) * 1000) : value);
  }
  return out;
}

export class FakeWebApi {
  constructor(url = 'https://stand-in.invalid') {
    this.url = url;
    this.tableByName = new Map();
    /** The FetchXML reads, as FakeService.cs logs them. */
    this.requests = [];
    /** How many GETs were answered: in all, and inside a $batch. */
    this.getCount = 0;
    this.batchGetCount = 0;
    this.fetch = this.fetch.bind(this);
  }

  /** A table: the type of each of its columns (AttributeType of the metadata; its id is a Uniqueidentifier), and its records. */
  table(name, typeByColumn, rows) {
    const types = new Map([[`${name}id`, 'Uniqueidentifier'], ...Object.entries(typeByColumn)]);
    for (const one of rows) {
      if (one.table !== name) throw new Error(`A record of ${one.table} given as one of ${name}.`);
      for (const [column, value] of one.values) typeCheck(name, column, types.get(column), value);
    }
    this.tableByName.set(name, { name, types, rows });
  }

  /** fetch(url, init), as the Web API answers it. */
  async fetch(url, init = {}) {
    const method = String(init.method ?? 'GET').toUpperCase();
    const headers = new Headers(init.headers);
    if (!/^Bearer \S+$/.test(headers.get('Authorization') ?? '')) return jsonAnswer(401, errorBody('No access token was given.'));
    if (method === 'POST' && new URL(url).pathname === `${API}/$batch`) return this.batch(String(init.body ?? ''), headers.get('Content-Type') ?? '');
    if (method !== 'GET') return jsonAnswer(405, errorBody(`${method} has no rule in the stand-in.`));
    const answer = this.get(url, headers.get('Prefer'), false);
    return jsonAnswer(answer.status, answer.body);
  }

  // A GET: { status, body }. inBatch: asked inside a $batch, where the address may be longer.
  get(url, prefer, inBatch) {
    this.getCount += 1;
    if (inBatch) this.batchGetCount += 1;
    if (!inBatch && url.length > URL_MAX) return { status: 414, body: errorBody(`The address is ${url.length} characters long.`) };
    const address = new URL(url, `${this.url}${API}/`);
    const path = decodeURIComponent(address.pathname);
    if (address.origin !== new URL(this.url).origin || !path.startsWith(`${API}/`)) return { status: 404, body: errorBody(`No resource at ${url.slice(0, 160)}.`) };
    const resource = path.slice(API.length + 1);
    const definition = /^EntityDefinitions\(LogicalName='([^']+)'\)$/.exec(resource);
    if (definition) return this.definition(definition[1], address.searchParams);
    if (/^[a-z_0-9]+$/i.test(resource) && address.searchParams.has('fetchXml')) return this.read(resource, address.searchParams.get('fetchXml'), annotationTest(prefer));
    return { status: 404, body: errorBody(`Resource not found for the segment '${resource}'.`) };
  }

  // GET EntityDefinitions(LogicalName='t')?$select=EntitySetName&$expand=Attributes($select=LogicalName,AttributeType)
  definition(name, search) {
    const table = this.tableByName.get(name);
    if (!table) return { status: 404, body: errorBody(`Could not find an entity with name ${name}.`) };
    const body = { '@odata.context': `${this.url}${API}/$metadata#EntityDefinitions(EntitySetName,Attributes(LogicalName,AttributeType))/$entity`, EntitySetName: `${name}s` };
    if (/^Attributes\b/.test(search.get('$expand') ?? '')) body.Attributes = [...table.types].map(([column, type]) => ({ LogicalName: column, AttributeType: type }));
    return { status: 200, body };
  }

  // GET {table}s?fetchXml=...: a page of the records the query answers
  read(set, fetchXml, isAnnotated) {
    const fetch = xmlParse(fetchXml);
    const entity = childOf(fetch, 'entity');
    if (fetch.name !== 'fetch' || !entity) return { status: 400, body: errorBody('The query is no <fetch> with an <entity>.') };
    const table = this.tableByName.get(entity.attr.name);
    if (!table) return { status: 404, body: errorBody(`Could not find an entity with name ${entity.attr.name}.`) };
    if (set !== `${table.name}s`) return { status: 400, body: errorBody(`A query of ${table.name} sent to the set ${set}.`) };
    const missing = this.columnMissing(table, entity);
    if (missing) return { status: 400, body: errorBody(missing) };
    this.requests.push(`${table.name} page ${fetch.attr.page ?? ''} cookie ${fetch.attr['paging-cookie'] ?? '-'} values ${descendantsOf(entity, 'value').length}`);
    if (fetch.attr.aggregate === 'true' || childOf(entity, 'order')) throw new Error('The stand-in has no rule for aggregate or <order>.');

    const linkList = childrenOf(entity, 'link-entity');
    const found = [];
    for (const held of table.rows.filter((one) => pass(one, childOf(entity, 'filter')))) {
      // the record with the rows of each link-entity: each candidate is the first row and a row per link
      let candidates = [{ root: held, links: [] }];
      for (const link of linkList) {
        if (childOf(link, 'link-entity')) throw new Error('The stand-in has no rule for a link-entity inside a link-entity.');
        if (!link.attr.alias) throw new Error('The stand-in has no rule for a link-entity without an alias.');
        const right = this.tableByName.get(link.attr.name);
        const next = [];
        for (const left of candidates) {
          const to = left.root.values.get(link.attr.to);
          const matches = to == null ? [] : right.rows.filter((one) => textOf(one.values.get(link.attr.from)) === textOf(to) && pass(one, childOf(link, 'filter')));
          for (const match of matches) next.push({ root: left.root, links: [...left.links, { link, table: right, row: match }] });
          if (matches.length === 0 && link.attr['link-type'] === 'outer') next.push(left);
        }
        candidates = next;
      }
      found.push(...candidates);
    }

    // a query with top answers its rows at once; else a page of them
    let list = found;
    let more = false;
    const page = Number(fetch.attr.page ?? 1);
    if (fetch.attr.top != null) list = found.slice(0, Number(fetch.attr.top));
    else {
      list = found.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
      more = found.length > page * PAGE_SIZE;
    }
    const body = { '@odata.context': `${this.url}${API}/$metadata#${set}`, value: list.map((one) => recordOf(table, entity, one, isAnnotated)) };
    if (isAnnotated(MORE_RECORDS)) body[`@${MORE_RECORDS}`] = more;
    // the cookie of the page, encoded twice inside the attribute pagingcookie, as Dataverse writes it
    if (more && isAnnotated(PAGING_COOKIE)) {
      body[`@${PAGING_COOKIE}`] = `<cookie pagenumber="${page + 1}" pagingcookie="${encodeURIComponent(encodeURIComponent(`<cookie page="${page}" />`))}" istracking="False" />`;
    }
    return { status: 200, body };
  }

  // what Dataverse answers 400 for: a column the table does not have, named by the query
  columnMissing(table, entity) {
    const named = (element, of) => [
      ...childrenOf(element, 'attribute').map((one) => [of, one.attr.name]),
      ...descendantsOf(childOf(element, 'filter'), 'condition').map((one) => [of, one.attr.attribute]),
    ];
    const list = named(entity, table);
    for (const link of childrenOf(entity, 'link-entity')) {
      const right = this.tableByName.get(link.attr.name);
      if (!right) return `Could not find an entity with name ${link.attr.name}.`;
      list.push([table, link.attr.to], [right, link.attr.from], ...named(link, right));
    }
    const found = list.find(([of, column]) => !of.types.has(column));
    return found ? `'${found[0].name}' entity doesn't contain attribute with Name = '${found[1]}'.` : '';
  }

  // POST $batch: each GET of the multipart body answered in a part of the multipart answer
  batch(body, contentType) {
    const boundary = /boundary=([^;\s]+)/.exec(contentType)?.[1];
    if (!boundary) return jsonAnswer(400, errorBody('The $batch names no boundary.'));
    const answerBoundary = `batchresponse_${randomUUID()}`;
    const out = [];
    for (const part of body.split(`--${boundary}`).slice(1)) {
      if (part.startsWith('--')) break;
      // the headers of the part, then the request: its line, its headers
      const [, request = ''] = part.replace(/^\r\n/, '').split('\r\n\r\n');
      const [line, ...headerLines] = request.split('\r\n');
      const said = /^GET (\S+) HTTP\/1\.1$/.exec(line);
      if (!said) return jsonAnswer(400, errorBody(`The $batch holds what the stand-in has no rule for: ${line}`));
      const prefer = headerLines.find((one) => /^prefer:/i.test(one))?.replace(/^prefer:\s*/i, '') ?? null;
      const answer = this.get(said[1], prefer, true);
      out.push(`--${answerBoundary}`, 'Content-Type: application/http', 'Content-Transfer-Encoding: binary', '',
        `HTTP/1.1 ${answer.status} ${STATUS_TEXT[answer.status] ?? ''}`, 'Content-Type: application/json; odata.metadata=minimal', 'OData-Version: 4.0', '', JSON.stringify(answer.body));
    }
    out.push(`--${answerBoundary}--`, '');
    return new Response(out.join('\r\n'), { status: 200, headers: { 'Content-Type': `multipart/mixed; boundary=${answerBoundary}`, 'OData-Version': '4.0' } });
  }
}

// ---------- the FetchXML of a query, evaluated on a record

// as FakeService.cs compares values: their text, a GUID in small letters
function textOf(value) {
  if (value == null) return null;
  if (value instanceof Lookup) return String(value.id).toLowerCase();
  if (value instanceof Date) return value.toISOString();
  if (typeof value === 'boolean') return value ? '1' : '0';
  return String(value);
}

const isSame = (a, b) => a != null && b != null && a.toLowerCase() === b.toLowerCase();

function pass(held, filter) {
  if (!filter) return true;
  const results = [...childrenOf(filter, 'condition').map((one) => test(held, one)), ...childrenOf(filter, 'filter').map((inner) => pass(held, inner))];
  return filter.attr.type === 'or' ? results.some((one) => one) : results.every((one) => one);
}

function test(held, condition) {
  if (condition.attr.entityname) throw new Error('The stand-in has no rule for a condition with entityname.');
  const value = held.values.get(condition.attr.attribute) ?? null;
  const text = textOf(value);
  const wanted = condition.attr.value;
  const valueList = childrenOf(condition, 'value').map((one) => one.text.trim());
  switch (condition.attr.operator) {
    case 'eq': return isSame(text, wanted);
    // as not-in: a record whose column is empty passes
    case 'ne': return value == null || !isSame(text, wanted);
    case 'in': return value != null && valueList.some((one) => isSame(one, text));
    // of Dataverse, a record whose column is empty passes not-in: the query says not-null beside it
    case 'not-in': return value == null || !valueList.some((one) => isSame(one, text));
    case 'ge': return value != null && order(value, wanted) >= 0;
    case 'gt': return value != null && order(value, wanted) > 0;
    case 'le': return value != null && order(value, wanted) <= 0;
    case 'lt': return value != null && order(value, wanted) < 0;
    case 'not-null': return value != null;
    case 'null': return value == null;
    default: throw new Error(`The stand-in has no operator ${condition.attr.operator}.`);
  }
}

// a date compared with the date a condition names, a number with its number
function order(value, wanted) {
  if (value instanceof Date) {
    const other = new Date(wanted);
    if (Number.isNaN(other.getTime())) throw new Error(`The stand-in reads no date in ${wanted}.`);
    return value.getTime() - other.getTime();
  }
  if (typeof value === 'number') return value - Number(wanted);
  throw new Error(`The stand-in has no order for ${value}.`);
}

// ---------- a record, as the Web API answers it

function recordOf(table, entity, candidate, isAnnotated) {
  const record = { '@odata.etag': 'W/"1000"' };
  put(record, '', candidate.root, table, columnTestOf(entity, `${table.name}id`), isAnnotated);
  for (const one of candidate.links) put(record, `${one.link.attr.alias}.`, one.row, one.table, columnTestOf(one.link, ''), isAnnotated);
  return record;
}

// the columns of a record the query asks for: those it names (all of them for <all-attributes />); of the first table its id as well
function columnTestOf(element, id) {
  if (childOf(element, 'all-attributes')) return () => true;
  const named = new Set(childrenOf(element, 'attribute').map((one) => one.attr.name));
  return (column) => column === id || named.has(column);
}

function put(record, prefix, held, table, isAsked, isAnnotated) {
  for (const [column, value] of held.values) {
    if (!isAsked(column)) continue;
    const type = table.types.get(column);
    const key = prefix === '' && LOOKUP_TYPE.has(type) ? `_${column}_value` : `${prefix}${column}`;
    record[key] = jsonOf(value);
    const label = held.labels.get(column) ?? (value instanceof Lookup ? value.name : null);
    if (label != null && isAnnotated(FORMATTED)) record[`${key}@${FORMATTED}`] = label;
    if (value instanceof Lookup && isAnnotated(LOOKUP_TABLE)) record[`${key}@${LOOKUP_TABLE}`] = value.table;
  }
}

function jsonOf(value) {
  if (value instanceof Lookup) return String(value.id).toLowerCase();
  if (value instanceof Date) return `${value.toISOString().slice(0, 19)}Z`;
  return value;
}

// which annotations the header Prefer asks for: odata.include-annotations="*", or a list of names, a name ending in .* for all of its kind
function annotationTest(prefer) {
  const found = /odata\.include-annotations\s*=\s*"([^"]*)"/.exec(prefer ?? '');
  const list = found ? found[1].split(',').map((one) => one.trim()) : [];
  return (name) => list.some((one) => one === '*' || one === name || (one.endsWith('.*') && name.startsWith(one.slice(0, -1))));
}

function typeCheck(table, column, type, value) {
  const isOk = LOOKUP_TYPE.has(type) ? value instanceof Lookup
    : NUMBER_TYPE.has(type) ? typeof value === 'number'
      : TEXT_TYPE.has(type) ? typeof value === 'string'
        : type === 'DateTime' ? value instanceof Date
          : type === 'Uniqueidentifier' ? GUID.test(String(value))
            : type === 'Boolean' ? typeof value === 'boolean' : false;
  if (!isOk) throw new Error(`${table}.${column} is ${type ?? 'not a column of the table'}: it cannot hold ${value}.`);
}

const errorBody = (message) => ({ error: { code: '0x80040217', message } });

function jsonAnswer(status, body) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json; odata.metadata=minimal', 'OData-Version': '4.0' } });
}

// ---------- XML: the elements of a query, each { name, attr, children, text }

function xmlParse(text) {
  const document = { name: '', attr: {}, children: [], text: '' };
  const stack = [document];
  const token = /<!--[\s\S]*?-->|<\?[\s\S]*?\?>|<\/([\w:.-]+)\s*>|<([\w:.-]+)((?:\s+[\w:.-]+\s*=\s*(?:"[^"]*"|'[^']*'))*)\s*(\/?)>|([^<]+)/g;
  let at = 0;
  for (const found of String(text).matchAll(token)) {
    if (found.index !== at) break;
    at += found[0].length;
    const [, close, open, attrText, isEmpty, chars] = found;
    const top = stack[stack.length - 1];
    if (close) {
      if (top.name !== close) throw new Error(`The query closes <${close}> where <${top.name}> is open.`);
      stack.pop();
    } else if (open) {
      const element = { name: open, attr: {}, children: [], text: '' };
      for (const one of attrText.matchAll(/([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) element.attr[one[1]] = xmlUnescape(one[2] ?? one[3]);
      top.children.push(element);
      if (!isEmpty) stack.push(element);
    } else if (chars !== undefined) top.text += xmlUnescape(chars);
  }
  if (at !== String(text).length || stack.length !== 1 || document.children.length !== 1) throw new Error(`The query is not XML the stand-in reads (at ${at}).`);
  return document.children[0];
}

function xmlUnescape(text) {
  return text.replace(/&(lt|gt|quot|apos|amp|#\d+|#x[0-9a-f]+);/gi, (all, name) => {
    if (name[0] === '#') return String.fromCodePoint(name[1].toLowerCase() === 'x' ? Number.parseInt(name.slice(2), 16) : Number(name.slice(1)));
    return { lt: '<', gt: '>', quot: '"', apos: "'", amp: '&' }[name.toLowerCase()];
  });
}

const childrenOf = (element, name) => (element ? element.children.filter((one) => one.name === name) : []);
const childOf = (element, name) => childrenOf(element, name)[0] ?? null;
const descendantsOf = (element, name) => (element ? element.children.flatMap((one) => [...(one.name === name ? [one] : []), ...descendantsOf(one, name)]) : []);

// ---------- the run of a harness

/**
 * The modules of a program tsql2javascript exported, from its folder: batch.js, and the Sql, Dataverse
 * and Csv of its runtime (the same modules batch.js imports). urlMax: the longest address the program
 * sends as a GET (Dataverse.UrlMax), when given: a smaller one sends its reads inside a $batch.
 */
export async function programLoad(folder, urlMax = null) {
  const load = (file) => import(pathToFileURL(join(resolve(folder), file)).href);
  const [batch, sql, dataverse, csv] = await Promise.all([load('batch.js'), load('runtime/sql.js'), load('runtime/dataverse.js'), load('runtime/csv.js')]);
  if (urlMax) dataverse.Dataverse.UrlMax = Number(urlMax);
  return { batch, Sql: sql.Sql, Dataverse: dataverse.Dataverse, Csv: csv.Csv, isUrlMaxSet: Boolean(urlMax) };
}

/**
 * The program run on the stand-in, printing what the C# harness prints: each step (indented), each
 * request, and the CSV text with the label of each column as its header. nameById: ids replaced in the
 * text by a name (<R0>), since they are new each run.
 */
export async function programRun(program, fake, nameById = {}) {
  const service = new program.Dataverse({ url: fake.url, tokenGet: async () => 'token', fetch: fake.fetch });
  const rows = await program.batch.run(service, null, (text) => console.log(`  ${text}`));
  console.log();
  for (const request of fake.requests) console.log(`request: ${request}`);
  if (program.isUrlMaxSet) console.log(`in a $batch: ${fake.batchGetCount} of ${fake.getCount} requests`);
  console.log();
  let csv = program.Csv.text(program.batch.columnList, rows, 'label');
  for (const [id, name] of Object.entries(nameById)) csv = csv.split(String(id).toUpperCase()).join(name);
  console.log(csv);
}
