import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

let server, sideDiagramBuild, ResourceGraph, canvasArrangeAfterAdd, routeResolve, routeOverlapListGet, erGeometryEstimateBuild;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  ({ sideDiagramBuild } = await server.ssrLoadModule('/src/graph/side-diagram.js'));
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
  const initial = sideDiagramBuild(graph, '/', 312);
  for (const focus of ['/', '/database', '/database/one']) {
    const { diagram, layout } = sideDiagramBuild(graph, focus, 312);
    assert.equal(layout.foldList.length, kinds.length);
    for (const fold of layout.foldList) {
      const branch = diagram.connections.find((one) => one.id === `branch:${fold.id}`);
      assert.deepEqual(branch.route.waypoints[0], { x: fold.x, y: fold.y });
      assert.equal(fold.isDot, fold.id !== '/database');
    }
    for (const branch of diagram.connections) {
      const node = diagram.nodes.find((one) => branch.id === `branch:${one.id}`);
      const center = { x: node.position.x + (node.data.isFocus ? 16 : 13), y: node.position.y + 18 };
      assert.deepEqual(branch.target.position, center);
      // straight: the fork is level with the middle of the child, under the middle of the parent
      const fork = branch.route.waypoints[0];
      assert.equal(fork.y, center.y);
      assert.equal(fork.x, branch.source.position.x);
      assert.deepEqual(branch.route, initial.diagram.connections.find((one) => one.id === branch.id).route);
    }
  }
  const collapsed = sideDiagramBuild(graph, '/database/one', 312, ['/database']).diagram;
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
  const overview = sideDiagramBuild(graph, '/', 312).diagram;
  const detail = sideDiagramBuild(graph, '/database/two', 312).diagram;
  const relation = detail.connections.find((line) => line.id.startsWith('relation:'));
  assert.ok(relation);
  for (const end of [relation.source, relation.target]) {
    const node = detail.nodes.find((one) => one.id === end.nodeId);
    const anchor = node.handles.find((handle) => handle.id === end.handleId).anchor;
    assert.equal(anchor.target, 'text');
    // at the title: above the middle of the title and the line under it, the middle when there is no such line
    assert.ok(node.data.text ? anchor.offset < 0.3 : anchor.offset === 0.5, `${node.id} ${anchor.offset}`);
  }
  const middleOf = (nodeId) => { const node = detail.nodes.find((one) => one.id === nodeId); return node.position.y + node.size.height / 2; };
  const textOf = (nodeId) => detail.nodes.find((one) => one.id === nodeId).data.text;
  relation.route.waypoints.forEach((point, index) => {
    const nodeId = [relation.source, relation.target][index].nodeId;
    assert.ok(textOf(nodeId) ? point.y < middleOf(nodeId) : point.y === middleOf(nodeId), `${nodeId} ${point.y}`);
  });
  for (const line of overview.connections) {
    assert.deepEqual(detail.connections.find((one) => one.id === line.id), line);
  }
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
