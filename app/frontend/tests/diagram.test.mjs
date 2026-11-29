import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

let server, sideDiagramBuild, sideRelationNoteOf, sideItemIdOf, ResourceGraph, canvasArrangeAfterAdd, routeResolve, routeOverlapListGet, erGeometryEstimateBuild;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  ({ sideDiagramBuild, sideRelationNoteOf, sideItemIdOf } = await server.ssrLoadModule('/src/graph/side-diagram.js'));
  ({ ResourceGraph } = await server.ssrLoadModule('/src/resource.js'));
  ({ canvasArrangeAfterAdd } = await server.ssrLoadModule('/src/graph/canvas-diagram.js'));
  ({ routeResolve, routeOverlapListGet } = await server.ssrLoadModule('@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramRoute.js'));
  ({ erGeometryEstimateBuild } = await server.ssrLoadModule('@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/er-arrange/ErGeometry.js'));
});
after(async () => { await server?.close(); delete globalThis.document; });

test('every first-level row has a fold or a dot at its fork; branches are straight and aim at fixed circle centers', () => {
  const kinds = ['api', 'connection', 'database', 'schema', 'plan', 'execution'];
  const graph = new ResourceGraph({ nodeList: [
    { path: '/', kind: 'home', label: 'Overview' },
    ...kinds.map((kind) => ({ path: `/${kind}`, parent: '/', kind, label: kind, isCollection: kind !== 'schema' })),
    { path: '/database/one', parent: '/database', kind: 'database', label: 'One' },
  ] });
  // the style of compact icon nodes joined by lines (the other is a file tree: below)
  const initial = sideDiagramBuild(graph, '/', 312, [], '/', {}, {}, '', 'icon');
  for (const focus of ['/', '/database', '/database/one']) {
    const { diagram, layout } = sideDiagramBuild(graph, focus, 312, [], '/', {}, {}, '', 'icon');
    assert.equal(layout.foldList.length, kinds.length);
    for (const fold of layout.foldList) {
      const branch = diagram.connections.find((one) => one.id === `branch:${fold.id}`);
      assert.deepEqual(branch.route.waypoints[0], { x: fold.x, y: fold.y });
      assert.equal(fold.isDot, fold.id !== '/database');
    }
    for (const branch of diagram.connections) {
      const node = diagram.nodes.find((one) => branch.id === `branch:${one.id}`);
      // a kind: a mark of 26 in a row of 36, moved left by 3 when shown (its mark larger); under a kind, a
      // compact row: a mark of 18 in a row of 26, never moved (its mark keeps its size)
      const center = node.data.isCompact ? { x: node.position.x + 9, y: node.position.y + 13 } : { x: node.position.x + (node.data.isFocus ? 16 : 13), y: node.position.y + 18 };
      assert.deepEqual(branch.target.position, center);
      // straight: the fork is level with the middle of the child, under the middle of the parent
      const fork = branch.route.waypoints[0];
      assert.equal(fork.y, center.y);
      assert.equal(fork.x, branch.source.position.x);
      assert.deepEqual(branch.route, initial.diagram.connections.find((one) => one.id === branch.id).route);
    }
  }
  const collapsed = sideDiagramBuild(graph, '/database/one', 312, ['/database'], '/', {}, {}, '', 'icon').diagram;
  assert.ok(!collapsed.nodes.some((node) => node.id === '/database/one'));
  assert.ok(collapsed.nodes.find((node) => node.id === '/database').data.isFocus);
});

test('sidebar relations attach to text while the tree retains fixed geometry', () => {
  const graph = new ResourceGraph({ nodeList: [
    { path: '/', kind: 'home', label: 'Overview' },
    { path: '/connection', parent: '/', kind: 'connection', label: 'Connections', isCollection: true },
    { path: '/connection/one', parent: '/connection', kind: 'connection', label: 'One' },
    { path: '/database', parent: '/', kind: 'database', label: 'Databases', isCollection: true },
    { path: '/database/two', parent: '/database', kind: 'database', label: 'Two' },
  ], edgeList: [{ source: '/database/two', target: '/connection/one', kind: 'uses', label: 'reached through' }] });
  const overview = sideDiagramBuild(graph, '/', 312, [], '/', {}, {}, '', 'icon').diagram;
  const detail = sideDiagramBuild(graph, '/database/two', 312, [], '/', {}, {}, '', 'icon').diagram;
  const relation = detail.connections.find((line) => line.id.startsWith('relation:'));
  assert.ok(relation);
  for (const end of [relation.source, relation.target]) {
    const node = detail.nodes.find((one) => one.id === end.nodeId);
    const anchor = node.handles.find((handle) => handle.id === end.handleId).anchor;
    assert.equal(anchor.target, 'text');
    // at the title: above the middle of the title and the line under it, the middle when there is no such
    // line (a compact row, under a kind: its words on one line)
    assert.ok(node.data.text && !node.data.isCompact ? anchor.offset < 0.3 : anchor.offset === 0.5, `${node.id} ${anchor.offset}`);
  }
  const middleOf = (nodeId) => { const node = detail.nodes.find((one) => one.id === nodeId); return node.position.y + node.size.height / 2; };
  const isUnderOf = (nodeId) => { const { data } = detail.nodes.find((one) => one.id === nodeId); return Boolean(data.text) && !data.isCompact; };
  relation.route.waypoints.forEach((point, index) => {
    const nodeId = [relation.source, relation.target][index].nodeId;
    assert.ok(isUnderOf(nodeId) ? point.y < middleOf(nodeId) : point.y === middleOf(nodeId), `${nodeId} ${point.y}`);
  });
  // the lane of the lines at the right: no node reaches into it, and the trunk stands in it
  for (const node of detail.nodes) assert.ok(node.position.x + node.size.width <= 312 - 30, node.id);
  for (const point of relation.route.waypoints) assert.equal(point.x, 312 - 4);
  for (const line of overview.connections) {
    assert.deepEqual(detail.connections.find((one) => one.id === line.id), line);
  }
});

test('the file style: what stands under a kind is one file tree, no node and no branch; a line ends at a row, at its folder, or at the kind folded', () => {
  const graph = new ResourceGraph({ nodeList: [
    { path: '/', kind: 'home', label: 'Overview' },
    { path: '/api', parent: '/', kind: 'api', label: 'API systems', isCollection: true },
    { path: '/api/local', parent: '/api', kind: 'api', label: 'Local database' },
    { path: '/database', parent: '/', kind: 'database', label: 'Databases', isCollection: true },
    { path: '/database/two', parent: '/database', kind: 'database', label: 'Two' },
    { path: '/database/two/canvas/c', parent: '/database/two', kind: 'canvas', label: 'Scan' },
    { path: '/mig-plan', parent: '/', kind: 'mig-plan', label: 'Plans', isCollection: true },
  ], edgeList: [{ source: '/database/two/canvas/c', target: '/api/local', kind: 'uses', label: 'speaks' }] });
  const anchor = { '/api/local': { x: 140, y: 70 }, '/database/two': { x: 120, y: 160 }, '/database/two/canvas/c': { x: 150, y: 188 } };
  const slotHeight = { 'files:/api': 28, 'files:/database': 56 };
  const built = sideDiagramBuild(graph, '/database/two/canvas/c', 312, [], '/', slotHeight, anchor);
  assert.deepEqual(built.diagram.nodes.map((node) => node.id), ['/', '/api', '/database', '/mig-plan']);
  assert.deepEqual(built.layout.slotList.map((slot) => slot.item.id), ['files:/api', 'files:/database']);
  // no branch comes to a file tree, and it has no fold of its own: it folds with its kind, which has one; a kind holding nothing has its dot
  assert.ok(!built.diagram.connections.some((line) => line.id.startsWith('branch:files:')));
  assert.deepEqual(built.layout.foldList.map((one) => [one.id, one.isDot]), [['/api', false], ['/database', false], ['/mig-plan', true]]);
  // the one shown is a row of the file tree: the tree stands for it, no node is marked
  assert.equal(sideItemIdOf(graph, '/database/two/canvas/c'), 'files:/database');
  assert.equal(sideItemIdOf(graph, '/database/two/canvas/c', 'icon'), '/database/two/canvas/c');
  assert.equal(built.diagram.nodes.some((node) => node.data.isFocus), false);
  // a line from the row of the one shown to the row it uses, each at its anchor, the trunk in the lane
  const lineOf = (diagram) => diagram.connections.filter((line) => line.id.startsWith('relation:'));
  const [line] = lineOf(built.diagram);
  assert.deepEqual([line.source.position, line.target.position], [anchor['/database/two/canvas/c'], anchor['/api/local']]);
  assert.deepEqual(line.route.waypoints.map((point) => point.x), [312 - 4, 312 - 4]);
  assert.equal(sideRelationNoteOf(graph, '/database/two/canvas/c').get('/api/local'), 'speaks');
  // the other end folded away (the API system shown, the scan using it): in its folder, the line ends at the
  // folder; in its kind folded, at the kind
  const { '/database/two/canvas/c': gone, ...folderFolded } = anchor;
  assert.deepEqual(lineOf(sideDiagramBuild(graph, '/api/local', 312, [], '/', slotHeight, folderFolded).diagram)[0].source.position, anchor['/database/two']);
  assert.equal(lineOf(sideDiagramBuild(graph, '/api/local', 312, ['/database'], '/', slotHeight, anchor).diagram)[0].source.nodeId, '/database');
  // the one shown folded away in its kind: the kind is marked, and stands for it
  const kindFolded = sideDiagramBuild(graph, '/database/two/canvas/c', 312, ['/database'], '/', slotHeight, anchor).diagram;
  assert.equal(kindFolded.nodes.find((node) => node.id === '/database').data.isFocus, true);
});

test('a row of the tree of a kind is joined to a row of another tree, or to what stands in for it', () => {
  // the tool SQL to FetchXML: a query of T-SQL to C# takes its text from version 1 of a T-SQL text
  const root = '/sql2fetchxml';
  const graph = new ResourceGraph({ nodeList: [
    { path: root, kind: 'sql2fetchxml', label: 'SQL to FetchXML' },
    { path: `${root}/tsql`, parent: root, kind: 'tsql-list', label: 'T-SQL texts', isCollection: true, hasTree: true },
    { path: `${root}/tsql/t`, parent: `${root}/tsql`, kind: 'tsql-text', label: 'Survey', isTree: true, treeKey: 'tsql:t' },
    { path: `${root}/tsql/t/v1`, parent: `${root}/tsql/t`, kind: 'tsql-version', label: 'v1', isTree: true, treeKey: 'tsqlv:t:1' },
    { path: `${root}/csharp`, parent: root, kind: 'tsql2csharp', label: 'T-SQL to C#', isCollection: true, hasTree: true },
    { path: `${root}/query/q`, parent: `${root}/csharp`, kind: 'sql-query', label: 'Query 1', isTree: true, treeKey: 'query:q' },
  ], edgeList: [{ source: `${root}/query/q`, target: `${root}/tsql/t/v1`, label: 'text from' }] });
  const slotHeight = { [`tree:${root}/tsql`]: 90, [`tree:${root}/csharp`]: 60 };
  // where the panel measured the rows: the end of their words, their middle
  const anchor = { [`tree:${root}/tsql`]: { x: 90, y: 60 }, 'tsql:t': { x: 120, y: 88 }, 'tsqlv:t:1': { x: 110, y: 116 }, [`tree:${root}/csharp`]: { x: 90, y: 180 }, 'query:q': { x: 130, y: 208 } };
  const lineOf = (diagram) => diagram.connections.filter((one) => one.id.startsWith('relation:'));
  const [line] = lineOf(sideDiagramBuild(graph, `${root}/query/q`, 312, [], root, slotHeight, anchor).diagram);
  assert.deepEqual([line.source.position, line.target.position], [anchor['query:q'], anchor['tsqlv:t:1']]);
  // along the right edge, meeting each row at its middle; the arrow at what is used
  assert.deepEqual(line.route.waypoints, [{ x: 308, y: 208 }, { x: 308, y: 116 }]);
  assert.equal(line.markerEnd, 'arrowClosed');
  // shown from the other end, the same line
  assert.deepEqual(lineOf(sideDiagramBuild(graph, `${root}/tsql/t/v1`, 312, [], root, slotHeight, anchor).diagram)[0].route, line.route);
  // the versions folded away (no row of v1 measured): the text stands in
  const { 'tsqlv:t:1': gone, ...folded } = anchor;
  assert.deepEqual(lineOf(sideDiagramBuild(graph, `${root}/query/q`, 312, [], root, slotHeight, folded).diagram)[0].target.position, anchor['tsql:t']);
  // the whole kind folded: its node stands in
  const kindFolded = lineOf(sideDiagramBuild(graph, `${root}/query/q`, 312, [`${root}/tsql`], root, slotHeight, anchor).diagram)[0];
  assert.equal(kindFolded.target.nodeId, `${root}/tsql`);
  // the rows say how they are joined: the other end by the use, a version of a text shown that it is in use
  assert.deepEqual([...sideRelationNoteOf(graph, `${root}/query/q`)], [['tsqlv:t:1', 'text from']]);
  assert.deepEqual([...sideRelationNoteOf(graph, `${root}/tsql/t`)], [['query:q', 'text from'], ['tsqlv:t:1', 'in use']]);
});

test('insertion routing separates lanes and preserves cards and hand-drawn routes', () => {
  const handle = (id, side, offset) => ({ id, anchor: { target: 'body', side, offset } });
  const diagram = { nodes: [
    { id: 'table:db:one', renderer: { type: 'table' }, position: { x: 0, y: 0 }, size: { width: 200, height: 300 },
      handles: [handle('a', 'right', 0.2), handle('b', 'right', 0.8)] },
    { id: 'external:db:a', renderer: { type: 'table' }, position: { x: 500, y: 0 }, size: { width: 200, height: 40 }, handles: [handle('in', 'left', 0.25)] },
    { id: 'external:db:b', renderer: { type: 'table' }, position: { x: 500, y: 400 }, size: { width: 200, height: 40 }, handles: [handle('in', 'left', 0.25)] },
  ], connections: [
    ...['a', 'b'].map((id) => ({ id: `lookup:db:${id}`, source: { nodeId: 'table:db:one', handleId: id }, target: { nodeId: `external:db:${id}`, handleId: 'in' } })),
    { id: 'manual', renderer: { type: 'bezier' }, source: { nodeId: 'external:db:a', handleId: 'in' }, target: { nodeId: 'external:db:b', handleId: 'in' },
      route: { anchorList: [{ id: 'a1', along: 0.5, x: 250, y: 0 }] } },
  ] };
  const before = structuredClone(diagram);
  const { diagram: arranged, reportList } = canvasArrangeAfterAdd(diagram, 'db');
  assert.deepEqual(diagram, before);
  assert.deepEqual(arranged.nodes, before.nodes);
  assert.deepEqual(arranged.connections.find((line) => line.id === 'manual'), before.connections.find((line) => line.id === 'manual'));
  assert.ok(arranged.connections.slice(0, 2).every((line) => line.route?.anchorList?.length));
  assert.deepEqual(reportList.filter((one) => one.kind === 'overlap'), []);
  const geometry = erGeometryEstimateBuild(arranged);
  const lines = arranged.connections.slice(0, 2).map((line) => {
    const source = geometry.endOf(line, 'source'), target = geometry.endOf(line, 'target');
    return { id: line.id, d: routeResolve('smoothstep', line.route, { sourceX: source.x, sourceY: source.y, sourcePosition: source.side, targetX: target.x, targetY: target.y, targetPosition: target.side }).d,
      sourceKey: `${line.source.nodeId}/${line.source.handleId}`, targetKey: `${line.target.nodeId}/${line.target.handleId}` };
  });
  assert.deepEqual(routeOverlapListGet(lines), []);
});
