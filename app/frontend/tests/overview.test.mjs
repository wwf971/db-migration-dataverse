import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// The landing pages (graph/graph-diagram.js): the view by kind as blocks in columns, the view by what
// hangs together with what each group is about; and the side panel's trees of the connections
// (graph/side-diagram.js), the frame of an icon tree (components/icon-tree-data.js)
let server, overview, side, ResourceGraph, iconTree;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  overview = await server.ssrLoadModule('/src/graph/graph-diagram.js');
  side = await server.ssrLoadModule('/src/graph/side-diagram.js');
  ({ ResourceGraph } = await server.ssrLoadModule('/src/resource.js'));
  iconTree = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/icon-tree-data.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

// the base resources of a tool working on databases, as base_graph answers them: nine connections (more
// than a block shows), a pool of four of them, two databases, one with canvases; a check plan and its
// execution with its report
function graphBuild(connectionCount = 9) {
  const connectionList = Array.from({ length: connectionCount }, (_, index) => `c${index + 1}`);
  const nodeList = [
    { path: '/check', parent: null, kind: 'check', label: 'Migration check' },
    { path: '/api', parent: '/check', kind: 'api', label: 'API systems', text: '1 API system', isCollection: true },
    { path: '/api/webapi', parent: '/api', kind: 'api', label: 'Dataverse Web API', text: 'built in' },
    { path: '/connection', parent: '/check', kind: 'connection', label: 'Connections', text: `${connectionCount} connections`, isCollection: true, hasTree: true },
    ...connectionList.map((id, index) => ({ path: `/connection/${id}`, parent: '/connection', kind: 'connection', label: `Account ${index + 1}`, text: 'webapi', isTree: true, treeKey: `connection:${id}`, isExample: index < 2 })),
    { path: '/pool', parent: '/connection', kind: 'pool', label: 'Connection pools', text: '1 pool', isCollection: true, hasTree: true, isTree: true },
    { path: '/pool/p1', parent: '/pool', kind: 'pool', label: 'Accounts', text: '4 connections', isTree: true, treeKey: 'pool:p1', connectionList: ['c1', 'c2', 'c3', 'c4'], database: 'd2' },
    { path: '/database', parent: '/check', kind: 'database', label: 'Databases', text: '2 databases', isCollection: true },
    { path: '/database/d1', parent: '/database', kind: 'database', label: 'Legacy', text: '7 tables' },
    { path: '/database/d1/canvas/k1', parent: '/database/d1', kind: 'canvas', label: 'Scan: every table', text: 'scan' },
    { path: '/database/d1/canvas/k2', parent: '/database/d1', kind: 'canvas', label: 'Members', text: '2 tables' },
    { path: '/database/d2', parent: '/database', kind: 'database', label: 'Cloud', text: '7 tables' },
    { path: '/check/plan', parent: '/check', kind: 'check-plan', label: 'Migration check plans', text: '1 plan', isCollection: true },
    { path: '/check/plan/q1', parent: '/check/plan', kind: 'check-plan', label: 'Legacy against Cloud', text: '3 actions' },
    // the tables of the plan: a collection under it, held by it (never resources on their own)
    { path: '/check/plan/q1/table', parent: '/check/plan/q1', kind: 'check-table', label: 'Tables', text: '2 tables', isCollection: true },
    { path: '/check/plan/q1/table/t1', parent: '/check/plan/q1/table', kind: 'check-table', label: 'Members', text: 'new_member · source' },
    { path: '/check/plan/q1/table/t2', parent: '/check/plan/q1/table', kind: 'check-table', label: 'Members', text: 'new_member · target' },
    { path: '/check/exec', parent: '/check', kind: 'check-exec', label: 'Migration check executions', text: '1 execution', isCollection: true },
    { path: '/check/exec/e1', parent: '/check/exec', kind: 'check-exec', label: 'First run', text: '3 of 3 actions' },
    { path: '/check/exec/e1/report', parent: '/check/exec/e1', kind: 'check-report', label: 'Report', text: 'clean' },
  ];
  const edgeList = [
    { source: '/database/d1', target: '/api/webapi', label: 'speaks' },
    { source: '/database/d2', target: '/api/webapi', label: 'speaks' },
    // reached through the last connection, which a block of nine cuts
    { source: '/database/d1', target: `/connection/${connectionList.at(-1)}`, label: 'reached through' },
    { source: '/database/d2', target: '/connection/c1', label: 'reached through' },
    ...['c1', 'c2', 'c3', 'c4'].map((id) => ({ source: '/pool/p1', target: `/connection/${id}`, label: 'account', isMany: true })),
    { source: '/pool/p1', target: '/database/d2', label: 'connections to' },
    { source: '/check/plan/q1', target: '/database/d1', label: 'source' },
    { source: '/check/plan/q1', target: '/database/d2', label: 'target' },
    { source: '/check/exec/e1', target: '/check/plan/q1', label: 'executes' },
  ];
  return new ResourceGraph({ nodeList, edgeList });
}

// every line ends at a node there is, on a handle it has: what a scene must hold to be drawn
function linesAreDrawable(diagram) {
  const nodeById = new Map(diagram.nodes.map((node) => [node.id, node]));
  for (const line of diagram.connections) {
    for (const role of ['source', 'target']) {
      const end = line[role];
      if (end.position) continue;
      const node = nodeById.get(end.nodeId);
      assert.ok(node, `${line.id}.${role}: no node ${end.nodeId}`);
      assert.ok((node.handles ?? []).some((handle) => handle.id === end.handleId), `${line.id}.${role}: no handle ${end.handleId} on ${end.nodeId}`);
    }
  }
}

const rectOf = (node) => ({ x: node.position.x, y: node.position.y, width: node.size.width, height: node.size.height });
const isInside = (inner, outer) => inner.x >= outer.x && inner.y >= outer.y && inner.x + inner.width <= outer.x + outer.width && inner.y + inner.height <= outer.y + outer.height;
const isApart = (a, b) => a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y;

// the corners of a routed line, where they are drawn: anchors follow the target end (along 1)
function cornerListOf(diagram, line) {
  const node = diagram.nodes.find((one) => one.id === line.target.nodeId);
  const handle = node.handles.find((one) => one.id === line.target.handleId);
  const x = handle.anchor.side === 'left' ? node.position.x : node.position.x + node.size.width;
  const y = node.position.y + node.size.height * (handle.anchor.offset ?? 0.5);
  return (line.route?.anchorList ?? []).map((anchor) => ({ x: x + anchor.x, y: y + anchor.y }));
}
// no stretch between two corners of a line crosses a card other than its two ends (and what they hold)
function linesMissCards(diagram, isCard) {
  const cardList = diagram.nodes.filter(isCard);
  for (const line of diagram.connections) {
    const endSet = new Set([line.source.nodeId, line.target.nodeId]);
    const cornerList = cornerListOf(diagram, line);
    for (let index = 1; index < cornerList.length; index += 1) {
      const [a, b] = [cornerList[index - 1], cornerList[index]];
      const stretch = { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), width: Math.abs(a.x - b.x) || 0.1, height: Math.abs(a.y - b.y) || 0.1 };
      for (const card of cardList) {
        if (endSet.has(card.id) || [...endSet].some((end) => card.id.startsWith(`${end}>`) || card.id.startsWith(`${end}/`))) continue;
        assert.ok(isApart(stretch, rectOf(card)), `${line.id} crosses ${card.id}`);
      }
    }
  }
}

test('by kind, no lines: a block per kind, headed by it, of one width, in columns, none over another, every row inside its block', () => {
  const diagram = overview.overviewDiagramBuild(graphBuild(), overview.OVERVIEW_BY_TOOL.check, { isLineShown: false });
  const blockList = diagram.nodes.filter((node) => node.renderer.type === 'color-block');
  assert.deepEqual(blockList.map((node) => node.id), ['block:api', 'block:connection', 'block:pool', 'block:database', 'block:check-plan', 'block:check-exec']);
  assert.equal(new Set(blockList.map((node) => node.size.width)).size, 1);
  for (const [index, one] of blockList.entries()) for (const other of blockList.slice(index + 1)) assert.ok(isApart(rectOf(one), rectOf(other)), `${one.id} over ${other.id}`);
  // more than one column, and a gap of one size both ways
  const xList = [...new Set(blockList.map((node) => node.position.x))].sort((a, b) => a - b);
  assert.ok(xList.length >= 2);
  for (const node of diagram.nodes.filter((one) => one.renderer.type !== 'color-block')) {
    const holder = blockList.find((block) => isInside(rectOf(node), rectOf(block)));
    assert.ok(holder, `${node.id} stands in no block`);
  }
  // the head of a block is its kind, opening the list of the kind
  const head = diagram.nodes.find((node) => node.id === 'head:connection');
  assert.equal(head.link, '/connection');
  assert.equal(head.data.isFocus, true);
  // the rows: compact, a block of nine shows eight and says how many more
  const connectionRow = diagram.nodes.filter((node) => node.id.startsWith('r:/connection/'));
  assert.equal(connectionRow.length, 8);
  assert.ok(connectionRow.every((node) => node.data.isCompact));
  assert.equal(diagram.nodes.find((node) => node.id === 'more:connection').data.title, '1 more');
  // what a resource holds, one step in: a database its canvases, a pool its accounts, an execution its report
  const row = (id) => diagram.nodes.find((node) => node.id === `r:${id}`);
  assert.ok(row('/database/d1/canvas/k1').position.x > row('/database/d1').position.x);
  assert.equal(row('/pool/p1>/connection/c3').link, '/connection/c3');
  assert.ok(row('/check/exec/e1/report').position.x > row('/check/exec/e1').position.x);
  assert.equal(diagram.connections.length, 0);
});

test('by kind, with lines: the kinds in the columns of the work, a line between two rows shown, each routed clear of the blocks', () => {
  const diagram = overview.overviewDiagramBuild(graphBuild(), overview.OVERVIEW_BY_TOOL.check);
  const at = (id) => diagram.nodes.find((node) => node.id === id).position;
  // an API system and the connections first, then the databases, then what uses them (a pool, a check plan: one
  // column, one under the other), then the executions of the check plans
  assert.equal(at('block:api').x, at('block:connection').x);
  assert.ok(at('block:connection').x < at('block:database').x);
  assert.ok(at('block:database').x < at('block:pool').x);
  assert.equal(at('block:pool').x, at('block:check-plan').x);
  assert.ok(at('block:pool').y < at('block:check-plan').y);
  assert.ok(at('block:check-plan').x < at('block:check-exec').x);
  const idList = diagram.connections.map((line) => line.id).sort();
  // the database reached through the ninth connection, which its block cuts, has no line to it; the accounts of the pool are its rows
  assert.deepEqual(idList, ['use:/api/webapi>/database/d1', 'use:/api/webapi>/database/d2', 'use:/check/plan/q1>/check/exec/e1', 'use:/connection/c1>/database/d2',
    'use:/database/d1>/check/plan/q1', 'use:/database/d2>/check/plan/q1', 'use:/database/d2>/pool/p1'].sort());
  linesAreDrawable(diagram);
  // out of the right of what is used, after its words (however short), into the mark of its user:
  // routed, none across a block
  for (const line of diagram.connections) {
    assert.equal(line.source.handleId, 'right');
    assert.ok(line.route?.anchorList?.length, line.id);
    const source = diagram.nodes.find((node) => node.id === line.source.nodeId).handles.find((one) => one.id === 'right');
    assert.deepEqual([source.anchor.target, source.anchor.offset], ['text', 0.5]);
    assert.equal(diagram.nodes.find((node) => node.id === line.target.nodeId).handles.find((one) => one.id === 'left').anchor.target, 'icon');
  }
  linesMissCards(diagram, (node) => node.renderer.type === 'color-block');
});

test('by what hangs together: a block per group, whole columns wide, the columns lined up; an account only a pool holds is its row; the lines miss every card', () => {
  const graph = graphBuild();
  for (const isLineShown of [true, false]) {
    const diagram = overview.overviewLinkedBuild(graph, overview.OVERVIEW_BY_TOOL.check, { isLineShown });
    const caption = diagram.nodes.filter((node) => node.renderer.type === 'card-caption').map((node) => node.data.text);
    assert.ok(caption.includes('Migration check plan: Legacy against Cloud'), caption.join(' | '));
    assert.ok(caption.includes('Joined to nothing yet') && caption.includes('What can be made'), caption.join(' | '));
    const blockList = diagram.nodes.filter((node) => node.renderer.type === 'color-block');
    for (const [index, one] of blockList.entries()) for (const other of blockList.slice(index + 1)) assert.ok(isApart(rectOf(one), rectOf(other)), `${one.id} over ${other.id}`);
    // a column is a block of one column (226 + 2 × 18), the gap 28: every block whole columns wide, and at a column
    for (const block of blockList) {
      assert.equal((block.size.width + 28) % (262 + 28), 0, `${block.id} ${block.size.width}`);
      assert.equal(Math.round(block.position.x) % (262 + 28), 0, `${block.id} at ${block.position.x}`);
    }
    for (const node of diagram.nodes.filter((one) => one.renderer.type !== 'color-block')) assert.ok(blockList.some((block) => isInside(rectOf(node), rectOf(block))), `${node.id} stands in no block`);
    // the accounts the pool alone holds are its rows, not cards of their own; the one a database is reached through is both
    assert.ok(!diagram.nodes.some((node) => node.id === 'r:/connection/c2'));
    assert.ok(diagram.nodes.some((node) => node.id === 'r:/pool/p1>/connection/c2'));
    assert.ok(diagram.nodes.some((node) => node.id === 'r:/connection/c1'));
    // the tables of a plan stand in it (its row Tables), never as cards joined to nothing
    assert.ok(diagram.nodes.some((node) => node.id === 'r:/check/plan/q1/table'));
    assert.ok(!diagram.nodes.some((node) => node.id.startsWith('r:/check/plan/q1/table/')), 'a table of a plan drawn as a card of its own');
    const canvas = diagram.nodes.find((node) => node.id === 'r:/database/d1/canvas/k1');
    assert.equal(canvas.data.isCompact, true);
    if (!isLineShown) { assert.equal(diagram.connections.length, 0); continue; }
    assert.ok(diagram.connections.length >= 6);
    assert.ok(!diagram.connections.some((line) => line.id.includes('/connection/c2')));
    linesAreDrawable(diagram);
    linesMissCards(diagram, (node) => node.renderer.type === 'card-icon');
  }
  assert.equal(overview.groupThemeOf([{ kind: 'database', label: 'A' }, { kind: 'database', label: 'B' }], ['check-plan', 'database']), 'Databases: A · B');
});

test('the side panel: the connections are two trees, the accounts and the pools, and no item of their own', () => {
  const itemList = side.sideItemListBuild(graphBuild(), '/check');
  const under = itemList.filter((item) => item.parentId === '/connection').map((item) => item.id);
  assert.deepEqual(under, ['tree:/connection', 'tree:/pool']);
  assert.ok(!itemList.some((item) => item.id.startsWith('instance:') || item.id.startsWith('/connection/') || item.id === '/pool'));
  // what stands in a tree is shown by its tree
  assert.equal(side.sideItemIdOf(graphBuild(), '/connection/c3'), 'tree:/connection');
  assert.equal(side.sideItemIdOf(graphBuild(), '/pool/p1'), 'tree:/pool');
});

test('an account chosen under its pool: the lines leave from its row, and one joins it to its own row (or to the folder standing in)', () => {
  const graph = graphBuild();
  assert.deepEqual(side.sideMemberRowOf('pool:p1/c3', '/connection/c3'), { key: 'pool:p1/c3', poolKey: 'pool:p1', poolPath: '/pool/p1' });
  assert.equal(side.sideMemberRowOf('pool:p1/c3', '/connection/c4'), null);
  assert.equal(side.sideMemberRowOf('connection:c3', '/connection/c3'), null);
  const anchorById = { 'tree:/connection': { x: 60, y: 120 }, 'connection:c3': { x: 150, y: 200 }, 'tree:/pool': { x: 60, y: 400 }, 'pool:p1': { x: 140, y: 430 }, 'pool:p1/c3': { x: 170, y: 500 } };
  const build = (anchor, rowChosen) => side.sideDiagramBuild(graph, '/connection/c3', 312, [], '/check', { 'tree:/connection': 300, 'tree:/pool': 200 }, anchor, rowChosen).diagram;
  const chosen = build(anchorById, 'pool:p1/c3');
  const line = chosen.connections.find((one) => one.id === 'relation:pool:p1/c3>connection:c3');
  assert.ok(line, chosen.connections.map((one) => one.id).join(' | '));
  assert.deepEqual(line.source.position, anchorById['pool:p1/c3']);
  assert.deepEqual(line.target.position, anchorById['connection:c3']);
  // no line to the pool the chosen row stands in
  assert.ok(!chosen.connections.some((one) => one.id.includes('pool:p1>') || one.id.endsWith('>pool:p1')));
  // the accounts folded: the line ends at the folder (the head of the tree of the accounts)
  const { 'connection:c3': _gone, ...folded } = anchorById;
  const standIn = build(folded, 'pool:p1/c3').connections.find((one) => one.id.startsWith('relation:pool:p1/c3>'));
  assert.equal(standIn.id, 'relation:pool:p1/c3>tree:/connection');
  // not chosen there: its own row, and no such line
  assert.ok(!build(anchorById, '').connections.some((one) => one.id.startsWith('relation:pool:p1/c3')));
});

test('an icon tree is drawn from a corner of its own, whichever item is shown: the larger mark of the root moves nothing', () => {
  assert.deepEqual(iconTree.iconTreeFrameOf(), { x: -iconTree.ICON_TREE_OPTION.focusShift, y: 0 });
  assert.deepEqual(iconTree.iconTreeFrameOf({ focusShift: 5 }), { x: -5, y: 0 });
  // the root shown stands no farther left than the frame
  const { diagram } = iconTree.iconTreeBuild([{ id: 'r', parentId: null }, { id: 'a', parentId: 'r' }], { nodeOf: () => ({ renderer: { type: 'card-icon' }, data: {} }), width: 200, focusId: 'r' });
  const root = diagram.nodes.find((node) => node.id === 'r');
  assert.ok(root.position.x >= iconTree.iconTreeFrameOf().x);
});
