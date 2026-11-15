import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

let server, scene, routeResolve, routeOverlapListGet, geometryEstimate, registry;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  scene = await server.ssrLoadModule('/src/graph/mig-plan-scenes.js');
  ({ routeResolve, routeOverlapListGet } = await server.ssrLoadModule('@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramRoute.js'));
  ({ diagramGeometryEstimateBuild: geometryEstimate } = await server.ssrLoadModule('@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeOutline.js'));
  ({ powerPlatformNodeRegistry: registry } = await server.ssrLoadModule('@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/power-platform-node-registry.js'));
});
after(async () => { await server?.close(); delete globalThis.document; });

// a plan of the shape mig-plan/get answers: checks, two tables of four ranges (b looks a up), the counts after
function planMake() {
  const range = (index) => ({ index, count: 4, lo: null, hi: null });
  const batch = (table, after) => [0, 1, 2, 3].map((index) => ({ id: `migrate.${table}.${index}`, kind: 'batch-migrate', label: `${table} · range ${index + 1} of 4`, group: `migrate.${table}`,
    dependsOn: after, operatorList: [`read.${table}`, `convert.${table}`, `write.${table}`], param: { table, range: range(index) } }));
  const actionList = [
    { id: 'check-connection.source', kind: 'check-connection', label: 'The source answers', group: 'checks', dependsOn: [], operatorList: ['check.connection.source'], param: { side: 'source' } },
    { id: 'check-account.target', kind: 'check-account', label: 'The accounts of the target answer', group: 'checks', dependsOn: [], operatorList: ['check.account.target'], param: { side: 'target' }, isPerRun: true },
    ...batch('a', ['checks']), ...batch('b', ['checks', 'migrate.a']),
    { id: 'count-compare.b', kind: 'count-compare', label: 'Every record of b accounted for', group: 'post', dependsOn: ['migrate.b'], operatorList: ['read.b'], param: { table: 'b' } },
  ];
  const groupList = [
    { id: 'checks', kind: 'checks', label: 'Checks before', actionIdList: actionList.filter((one) => one.group === 'checks').map((one) => one.id), dependsOn: [] },
    { id: 'migrate.a', kind: 'migrate', label: 'Migrate a', table: 'a', actionIdList: actionList.filter((one) => one.group === 'migrate.a').map((one) => one.id), dependsOn: ['checks'] },
    { id: 'migrate.b', kind: 'migrate', label: 'Migrate b', table: 'b', actionIdList: actionList.filter((one) => one.group === 'migrate.b').map((one) => one.id), dependsOn: ['checks', 'migrate.a'] },
    { id: 'post', kind: 'post', label: 'Checks after', actionIdList: ['count-compare.b'], dependsOn: ['migrate.b'] },
  ];
  const tableOf = (key, name) => ({ key, source: { logical: key, name, entitySet: `${key}s`, primaryId: `${key}id` }, target: { logical: `${key}2`, name: `${name} 2`, entitySet: `${key}2s`, primaryId: `${key}2id` } });
  const operatorList = ['a', 'b'].flatMap((key) => [
    { id: `read.${key}`, kind: 'read', table: tableOf(key, key.toUpperCase()).source, columnList: [`${key}id`, 'name'] },
    { id: `convert.${key}`, kind: 'convert', from: key, to: `${key}2`, columnList: [{ source: 'name', target: 'name', type: 'String', stepList: [{ op: 'trim' }], phase: 'main' },
      { source: 'status', target: 'statuscode', type: 'Status', stepList: [{ op: 'map', map: { 1: 10, 2: 20 } }], phase: 'fixup' },
      ...(key === 'b' ? [{ source: 'aid', target: 'aid', type: 'Lookup', stepList: [], phase: 'main', lookup: { table: 'a2', strategy: 'same-id' } }] : [])] },
    { id: `write.${key}`, kind: 'write', table: tableOf(key, key.toUpperCase()).target, mode: 'create', compareColumnList: ['name'] },
  ]);
  return { name: 'P', hash: 'h1', actionList, groupList, operatorList, table: { a: tableOf('a', 'A'), b: tableOf('b', 'B') } };
}

test('the groups depend on one another as the actions do, and what is reached through another is left out', () => {
  const pair = scene.groupDependencyList(planMake()).map((one) => `${one.from}>${one.to}`).sort();
  assert.deepEqual(pair, ['checks>migrate.a', 'migrate.a>migrate.b', 'migrate.b>post']);
});

test('the root scene: a heatmap per group of batches, coloured by the states of an execution, laid out top to bottom without lines on each other', () => {
  const plan = planMake();
  const actionById = { 'migrate.a.0': { status: 'done', count: { created: 5 } }, 'migrate.a.1': { status: 'done', count: { created: 4, failed: 1 } }, 'migrate.a.2': { status: 'failed' }, 'migrate.a.3': { status: 'running' } };
  const diagram = scene.planRootDiagramBuild(plan, { actionById, registry });
  const node = Object.fromEntries(diagram.nodes.map((one) => [one.id, one]));
  const matrix = node['group:migrate.a'];
  assert.equal(matrix.renderer.type, 'card-matrix');
  assert.equal(matrix.data.title, 'Migrate A 2');
  assert.deepEqual(matrix.data.cellList.map((cell) => cell.tone), ['green', 'amber', 'red', 'blue']);
  assert.equal(matrix.data.cellList[1].mark, '1');
  assert.equal(matrix.data.cellList[0].link, '/plan/migrate.a/migrate.a.0');
  assert.equal(node['group:checks'].renderer.type, 'card-note');
  assert.equal(node['group:checks'].link, '/plan/checks');
  assert.equal(node['group:checks'].data.text, 'connection check ×1 · account check ×1 — waiting 2');
  assert.equal(scene.groupStateOf(plan.groupList[1], actionById), 'failed');
  assert.ok(node['group:checks'].position.y < matrix.position.y);
  assert.ok(matrix.position.y < node['group:migrate.b'].position.y);
  assert.ok(node['group:migrate.b'].position.y < node['group:post'].position.y);
  // without an execution, no cell says a state
  assert.ok(scene.planRootDiagramBuild(plan, { registry }).nodes.find((one) => one.id === 'group:migrate.a').data.cellList.every((cell) => cell.tone === undefined));
  const geometry = geometryEstimate(diagram, { registry });
  const lineList = diagram.connections.map((line) => {
    const source = geometry.endOf(line, 'source'), target = geometry.endOf(line, 'target');
    return { id: line.id, d: routeResolve('smoothstep', line.route, { sourceX: source.x, sourceY: source.y, sourcePosition: source.side, targetX: target.x, targetY: target.y, targetPosition: target.side }).d,
      sourceKey: `${line.source.nodeId}/${line.source.handleId}`, targetKey: `${line.target.nodeId}/${line.target.handleId}` };
  });
  assert.deepEqual(routeOverlapListGet(lineList), []);
});

test('a group opens on its actions, an action on the chain of its operator nodes', () => {
  const plan = planMake();
  const provider = scene.planScenesBuild(plan, { registry });
  assert.deepEqual(provider.childListGet('/plan').map((one) => one.path), ['/plan/checks', '/plan/migrate.a', '/plan/migrate.b', '/plan/post']);
  assert.equal(provider.sceneGet('/plan/migrate.b').diagram.nodes.length, 4);
  const action = provider.sceneGet('/plan/migrate.b/migrate.b.2');
  assert.equal(action.label, 'B, range 3 of 4');
  assert.deepEqual(action.diagram.nodes.map((one) => one.id), ['action:migrate.b.2', 'operator:read.b', 'operator:convert.b', 'operator:write.b']);
  assert.equal(action.diagram.connections.length, 3);
  const convert = action.diagram.nodes[2].data.rows;
  assert.equal(convert[1].value, '→ statuscode (fixup)');
  assert.equal(convert[1].step, 'map 2 values');
  assert.equal(convert[2].step, 'lookup a2 by the same id');
  assert.equal(provider.sceneGet('/plan/migrate.a/migrate.b.2'), null);
  // what colours the scenes is the state of each action, not its counts
  assert.equal(scene.actionStateSignature({ x: { status: 'running', count: { created: 1 } } }), scene.actionStateSignature({ x: { status: 'running', count: { created: 9 } } }));
});
