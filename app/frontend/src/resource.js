// The resources of a project as the ui names them (doc/dmt_impl_ui.md#the-path-system): every
// resource has a path (the backend's, project/graph), and its kind says how it is drawn wherever
// it is drawn: in the path bar, in the side panel, on the overview.
//
//   icon   a word of the icon nodes of the card diagram (CARD_ICON_BY_NAME)
//   tone   a tone of the cards
export const KIND = {
  home: { icon: 'dashboard', tone: 'slate', one: 'Overview' },
  api: { icon: 'zap', tone: 'amber', one: 'API system', many: 'API systems', what: 'How the tool speaks to a database. Built in.' },
  connection: { icon: 'plug', tone: 'amber', one: 'Connection', many: 'Connections', what: 'How a database is reached, and as whom.' },
  pool: { icon: 'layers', tone: 'amber', one: 'Connection pool', many: 'Connection pools', what: 'Several connections to one database, worked through side by side.' },
  database: { icon: 'database', tone: 'blue', one: 'Database', many: 'Databases', what: 'What is migrated from and to.' },
  canvas: { icon: 'network', tone: 'teal', one: 'Canvas', what: 'Tables of a database as they were read, looked at together.' },
  // what a database or a plan holds beside its readings (doc/dmt_core_scope.md, dmt_core_database.md#the-migration-order-of-tables)
  scope: { icon: 'filter', tone: 'blue', one: 'Scope', many: 'Scopes', what: 'A set of tables, or a set of option sets: what is of concern, named by logical name, display name, or both.' },
  'table-order': { icon: 'waypoints', tone: 'violet', one: 'Migration order', many: 'Migration orders', what: 'The order the tables of a database can be migrated in, told from their lookups.' },
  // the migration (doc/dmt_core.md): a plan between two databases (one document in versions: its own tables,
  // its table maps, how it runs), its executions (each freezing it), their reports (written as files, read again)
  'mig-plan': { icon: 'book', tone: 'violet', one: 'Migration plan', many: 'Migration plans', what: 'What should happen between a source and a target database, and how: tables of its own, a table map each, the actions it compiles to. One document kept in versions.' },
  'mig-exec': { icon: 'play', tone: 'green', one: 'Migration execution', many: 'Migration executions', what: 'A migration plan frozen into a resource of its own and run: accounts bound run by run, the log of its actions.' },
  'mig-report': { icon: 'file-check', tone: 'green', one: 'Migration execution report', many: 'Migration execution reports', what: 'What a migration execution did, at any moment of it: counts by table, every action, the runs, the log, the errors met. Written as a file, read again here.' },
  diagram: { icon: 'workflow', tone: 'teal', one: 'Diagram', many: 'Diagrams', what: 'An explanation drawn as a card diagram, attached to what it explains.' },
  // the tool Migration check (doc/chk_impl.md): its root, the migration check plans, their executions and reports
  check: { icon: 'shield', tone: 'teal', one: 'Migration check' },
  'check-plan': { icon: 'list-todo', tone: 'teal', one: 'Migration check plan', many: 'Migration check plans', what: 'A series of check actions on the databases it is given: which rows are looked for, how each is found, how each column is judged the same.' },
  'check-table': { icon: 'table', tone: 'slate', one: 'Table of the plan', many: 'Tables of the plan', what: 'A table a plan holds of its own: copied into it once, kept in versions, assumed to be in one of its databases.' },
  'check-exec': { icon: 'check', tone: 'green', one: 'Migration check execution', many: 'Migration check executions', what: 'A migration check plan frozen and run, batch by batch; complete, it holds its report.' },
  'check-report': { icon: 'file-check', tone: 'green', one: 'Migration check execution report', many: 'Migration check execution reports', what: 'What an execution found, at any moment of it: the receipt of every action, the runs, the log, the errors met. Written as a file, read again here.' },
  // the tool Migration check input (doc/chk_impl_input.md): its root, and what is written with it, each a file of the fixed format
  'check-input': { icon: 'file', tone: 'violet', one: 'Migration check input' },
  'input-versioned-plan': { icon: 'list-todo', tone: 'violet', one: 'Migration check plan', many: 'Migration check plans', what: 'What a migration check runs, kept in versions: its two sides by their names, its options, the actions it holds in the order they run. Only the latest version is changed; any two are compared.' },
  'input-plan': { icon: 'list-checks', tone: 'violet', one: 'Migration check plan (single)', many: 'Migration check plans (single)', what: 'A plan of one version: its two sides by their names, its options, the actions it names (each a resource of its own) in the order they run.' },
  'input-plan-action': { icon: 'table-properties', tone: 'teal', one: 'Check action', many: 'Check actions', what: 'An action a migration check plan holds: kept in its versions.' },
  'input-action': { icon: 'table-properties', tone: 'teal', one: 'Check action', many: 'Check actions', what: 'One check of one pair of tables: a row count, or a row comparison (which rows, how a row finds its row, how each column is judged the same). A resource of its own, put into plans.' },
  'input-scope': { icon: 'filter', tone: 'blue', one: 'Scope', many: 'Scopes', what: 'A set of tables, or a set of option sets: what is of concern, named by logical name, display name, or both.' },
  'input-choice-map': { icon: 'arrow-right-left', tone: 'amber', one: 'Option set mapping', many: 'Option set mappings', what: 'The values of an option set of the source written as those of the target: what a column compared through a mapping goes through.' },
  // the tool SQL to FetchXML (tool.js): its root, the queries kept, their groups
  'sql2fetchxml': { icon: 'arrow-right-left', tone: 'blue', one: 'SQL to FetchXML' },
  // a playground, first under its conversion; the overview of the playgrounds, pointing at each
  playground: { icon: 'boxes', tone: 'blue', one: 'Playground', what: 'Where a text is written and tried, then saved as a query.' },
  'playground-list': { icon: 'dashboard', tone: 'slate', one: 'Playgrounds', what: 'The playgrounds of the conversions.' },
  tsql2csharp: { icon: 'workflow', tone: 'violet', one: 'T-SQL to C#', what: 'T-SQL that ran on the SQL Server of the database, written as a C# program that runs as a batch.' },
  tsql2javascript: { icon: 'workflow', tone: 'green', one: 'T-SQL to JavaScript', what: 'T-SQL that ran on the SQL Server of the database, written as a JavaScript program of Node.js reading Dataverse through the Web API.' },
  'sql-query': { icon: 'file', tone: 'teal', one: 'Query', many: 'Queries', what: 'A SELECT statement kept, with the versions of its text.' },
  'sql-group': { icon: 'folder', tone: 'slate', one: 'Group', many: 'Groups', what: 'Queries kept together.' },
  // the T-SQL texts kept on their own, with versions numbered once, which queries take their text from (doc/s2f_impl_tsql.md)
  'tsql-list': { icon: 'archive', tone: 'amber', one: 'T-SQL texts', what: 'T-SQL kept on its own, with versions, for queries to take their text from.' },
  'tsql-text': { icon: 'book', tone: 'amber', one: 'T-SQL text', many: 'T-SQL texts', what: 'A T-SQL text with its versions; a query bound to a version reads it, frozen.' },
  'tsql-version': { icon: 'history', tone: 'amber', one: 'Version', many: 'Versions', what: 'A version of a T-SQL text: frozen once a query is bound to it.' },
  // what a conversion runs on: built in (runtime.py)
  'runtime-list': { icon: 'layers', tone: 'slate', one: 'Runtimes', what: 'What each conversion runs on, with the versions.' },
  runtime: { icon: 'package', tone: 'slate', one: 'Runtime', many: 'Runtimes', what: 'A language, what runs it and the API of Dataverse it reads through, with their versions. Built in.' },
};

// The kinds of the plugins (doc/dmt_core_plugin.md#in-the-app): Plugins, a plugin of a build that has no panel
// for it; each plugin adds its own (kindRegister: plugin.{id}, plugin.{id}.{what})
Object.assign(KIND, {
  'plugin-list': { icon: 'package', tone: 'slate', one: 'Plugins', many: 'Plugins', what: 'Small tools of their own held by this tool: each keeps what it keeps in a folder of its own.' },
  plugin: { icon: 'package', tone: 'slate', one: 'Plugin', many: 'Plugins' },
});
export const kindRegister = (kindBy) => { Object.assign(KIND, kindBy); };

// the state of a thing as the tone of a dot
const STATUS_TONE = { running: 'blue', waiting: 'violet', completed: 'green', done: 'green', paused: 'amber', stopped: 'amber', warning: 'amber', created: 'slate', interrupted: 'red', failed: 'red', pending: 'slate' };
export const statusToneOf = (status) => (status ? STATUS_TONE[status] ?? '' : '');

export const pathNormalize = (path) => `/${String(path || '').split('/').filter(Boolean).map(decodeURIComponent).join('/')}`;
export const pathSegmentList = (path) => pathNormalize(path).split('/').filter(Boolean);

// the kinds a person names: an API system is built in, the plan of an execution frozen
// what a database holds under a path of its own: /database/{id}/{held}/{id}
export const DATABASE_HELD_LIST = ['canvas', 'scope', 'order'];
// who else says whether a path can be renamed: a function answering true or false for a path of its own,
// undefined for any other (the plugins: plugins/plugin-host.jsx)
const renamableHookList = [];
export const renamableRegister = (hook) => { renamableHookList.push(hook); };
export const pathIsRenamable = (path) => {
  for (const hook of renamableHookList) {
    const said = hook(path);
    if (said !== undefined) return said;
  }
  const [kind, id, sub, subId, held, heldId] = pathSegmentList(path);
  if (kind === 'sql2fetchxml') return (id === 'query' || id === 'group' || id === 'tsql') && Boolean(sub) && !subId;
  // a resource of the input tool: /check-input/{kind}/{id}
  // an action a versioned plan holds: /check-input/versioned-plan/{id}/action/{action}
  if (kind === 'check-input') return (['versioned-plan', 'plan', 'action', 'scope', 'choice-map'].includes(id) && Boolean(sub) && !subId) || (id === 'versioned-plan' && subId === 'action' && Boolean(held) && !heldId);
  // a plan, an execution, a scope and a table of a plan (/check/plan/{id}/scope/{id}, /check/plan/{id}/table/{id})
  if (kind === 'check') return (id === 'plan' || id === 'exec') && Boolean(sub) && (!subId || (id === 'plan' && (subId === 'scope' || subId === 'table') && Boolean(held) && !heldId));
  if (!id || kind === 'api') return false;
  // a table of a migration plan's own (/mig-plan/{id}/table/{id}), as a scope of it
  if (kind === 'mig-plan' && sub === 'table') return Boolean(subId);
  return !sub || (DATABASE_HELD_LIST.includes(sub) && Boolean(subId));
};

// what a path names: { kind, id, sub, subId }: /database/{id}/canvas/{subId}, /mig-plan/{id}/table/{subId}
export function pathRead(path) {
  const [kind = '', id = '', sub = '', subId = ''] = pathSegmentList(path);
  return { kind, id, sub, subId };
}

export class ResourceGraph {
  constructor({ nodeList = [], edgeList = [] } = {}) {
    this.nodeList = nodeList;
    this.edgeList = edgeList;
    this.nodeByPath = new Map(nodeList.map((node) => [node.path, node]));
  }

  get(path) {
    return this.nodeByPath.get(path) ?? null;
  }

  // from the project down to the node
  chainOf(path) {
    const chain = [];
    for (let node = this.get(path); node; node = node.parent ? this.get(node.parent) : null) chain.unshift(node);
    return chain;
  }

  childListOf(path) {
    return this.nodeList.filter((node) => node.parent === path);
  }

  // what a node uses, and what uses it: [{ node, label }]
  useListOf(path) {
    return this.edgeList.filter((edge) => edge.source === path).map((edge) => ({ node: this.get(edge.target), label: edge.label })).filter((one) => one.node);
  }

  usedByListOf(path) {
    return this.edgeList.filter((edge) => edge.target === path).map((edge) => ({ node: this.get(edge.source), label: edge.label })).filter((one) => one.node);
  }
}
