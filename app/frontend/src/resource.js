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
  schema: { icon: 'book', tone: 'violet', one: 'Migration schema', what: 'What should happen, as data.' },
  canvas: { icon: 'network', tone: 'teal', one: 'Canvas', what: 'Tables of a database as they were read, looked at together.' },
  plan: { icon: 'list-checks', tone: 'slate', one: 'Plan', many: 'Plans', what: 'The schema joined with what the databases are.' },
  execution: { icon: 'play', tone: 'green', one: 'Execution', many: 'Executions', what: 'A plan run, journaled, resumable.' },
  verification: { icon: 'shield', tone: 'green', one: 'Verification', many: 'Verifications' },
  // the tool SQL to FetchXML (tool.js): its root, the queries kept, their groups
  'sql2fetchxml': { icon: 'arrow-right-left', tone: 'blue', one: 'SQL to FetchXML' },
  'sql-query': { icon: 'file', tone: 'teal', one: 'Query', many: 'Queries', what: 'A SELECT statement kept, with the versions of its text.' },
  'sql-group': { icon: 'folder', tone: 'slate', one: 'Group', many: 'Groups', what: 'Queries kept together.' },
};

// the state of a thing as the tone of a dot
const STATUS_TONE = { running: 'blue', completed: 'green', done: 'green', paused: 'amber', stopped: 'amber', warning: 'amber', created: 'slate', interrupted: 'red', failed: 'red', pending: 'slate' };
export const statusToneOf = (status) => (status ? STATUS_TONE[status] ?? '' : '');

export const pathNormalize = (path) => `/${String(path || '').split('/').filter(Boolean).map(decodeURIComponent).join('/')}`;
export const pathSegmentList = (path) => pathNormalize(path).split('/').filter(Boolean);

// the kinds a person names: an API system is built in, the plan of an execution frozen
export const pathIsRenamable = (path) => {
  const [kind, id, sub, subId] = pathSegmentList(path);
  if (kind === 'sql2fetchxml') return (id === 'query' || id === 'group') && Boolean(sub) && !subId;
  if (!id || kind === 'api' || kind === 'schema') return false;
  return !sub || ((sub === 'canvas' || sub === 'verification') && Boolean(subId));
};

// what a path names: { kind, id, sub, subId }: /execution/{id}/verification/{subId}, /database/{id}/canvas/{subId}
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
