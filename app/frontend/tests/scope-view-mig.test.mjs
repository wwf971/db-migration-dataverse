// The views of a migration narrowed by a table scope of each side (doc/dmt_core_scope.md#narrowing-a-view):
// a schema (migSchemaScoped), a plan and the actions of its executions (migPlanScoped), and the words.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

let server, schemaScenes, planScenes, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  schemaScenes = await server.ssrLoadModule('/src/graph/mig-schema-scenes.js');
  planScenes = await server.ssrLoadModule('/src/graph/mig-plan-scenes.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

// three source tables mapped to three target tables; b looks up a; c uses an option set
const table = (logical, columnList = []) => ({ logical, name: logical.toUpperCase(), primaryId: `${logical}id`, columnList: [{ logical: `${logical}id`, type: 'Uniqueidentifier' }, ...columnList] });
const SCHEMA = {
  name: 'S', source: { database: 'src', name: 'Src' }, target: { database: 'tgt', name: 'Tgt' },
  frozen: {
    source: { tableList: [table('a'), table('b', [{ logical: 'aid', type: 'Lookup', targetList: ['a'] }]), table('c', [{ logical: 'kind', type: 'Picklist', choice: 'c_kind' }])],
      choiceList: [{ name: 'c_kind', optionList: [] }, { name: 'unused', optionList: [] }] },
    target: { tableList: [table('x'), table('y', [{ logical: 'xid', type: 'Lookup', targetList: ['x'] }]), table('z', [{ logical: 'kind', type: 'Picklist', choice: 'z_kind' }])],
      choiceList: [{ name: 'z_kind', optionList: [] }] },
  },
  tableMapList: [{ source: 'a', target: 'x', columnList: [] }, { source: 'b', target: 'y', columnList: [] }, { source: 'c', target: 'z', columnList: [] }],
  choiceMapList: [{ key: 'k', source: { choice: 'c_kind' }, target: { choice: 'z_kind' }, optionList: [] }],
};
const logicalOf = (list) => list.map((one) => one.logical);

test('a schema without a scope is drawn as it is', () => {
  const out = schemaScenes.migSchemaScoped(SCHEMA, { source: null, target: null });
  assert.equal(out.schema, SCHEMA);
  assert.deepEqual(out.count, { source: { shown: 3, total: 3 }, target: { shown: 3, total: 3 } });
});

test('a source scope alone: its tables, the target tables their maps name, the option sets they use', () => {
  const out = schemaScenes.migSchemaScoped(SCHEMA, { source: new Set(['b', 'c']), target: null });
  assert.deepEqual(logicalOf(out.schema.frozen.source.tableList), ['b', 'c']);
  assert.deepEqual(logicalOf(out.schema.frozen.target.tableList), ['y', 'z']);
  assert.deepEqual(out.schema.frozen.source.choiceList.map((one) => one.name), ['c_kind']);
  assert.deepEqual(out.count.source, { shown: 2, total: 3 });
  // b looks up a, which is not drawn: a lookup to a table outside, as for a table the schema lacks
  const items = schemaScenes.migSchemaItemListBuild(out.schema);
  const b = items.find((one) => one.key === 'source.table.b').data.columnList.find((one) => one.logical === 'aid');
  assert.equal(b.lookup, undefined);
  assert.equal(b.lookupTable, 'a');
  // the maps between what is drawn, and the option set map between the option sets drawn
  assert.deepEqual(items.filter((one) => one.kind === 'mapping-table').map((one) => one.key), ['map.b', 'map.c']);
  assert.equal(items.filter((one) => one.kind === 'mapping-choice').length, 1);
});

test('a target scope alone, and both: a map leaving what is drawn is said on its table', () => {
  const onlyTarget = schemaScenes.migSchemaScoped(SCHEMA, { source: null, target: new Set(['x']) });
  assert.deepEqual(logicalOf(onlyTarget.schema.frozen.source.tableList), ['a']);
  assert.deepEqual(logicalOf(onlyTarget.schema.frozen.target.tableList), ['x']);
  const both = schemaScenes.migSchemaScoped(SCHEMA, { source: new Set(['a', 'b']), target: new Set(['y', 'z']) });
  assert.deepEqual(logicalOf(both.schema.frozen.source.tableList), ['a', 'b']);
  assert.deepEqual(logicalOf(both.schema.frozen.target.tableList), ['y', 'z']);
  const items = schemaScenes.migSchemaItemListBuild(both.schema);
  // a → x leaves the target scope; c → z comes from outside the source scope
  assert.equal(items.find((one) => one.key === 'source.table.a').data.badge, '→ x: outside the scope');
  assert.equal(items.find((one) => one.key === 'target.table.z').data.badge, '← c: outside the scope');
  assert.deepEqual(items.filter((one) => one.kind === 'mapping-table').map((one) => one.key), ['map.b']);
});

// a plan: checks of no table, the per-table checks, groups of one table, and a group waiting for another
const PLAN = {
  name: 'P', hash: 'h', source: { database: 'src' }, target: { database: 'tgt' },
  table: { a: { key: 'a', source: { logical: 'a' }, target: { logical: 'x' } }, b: { key: 'b', source: { logical: 'b' }, target: { logical: 'y' } } },
  tableList: [{ key: 'a' }, { key: 'b' }],
  actionList: [
    { id: 'check-connection.source', group: 'checks', param: { side: 'source' } },
    { id: 'check-target.a', group: 'checks', param: { table: 'a' } },
    { id: 'check-target.b', group: 'checks', param: { table: 'b' } },
    { id: 'migrate.a.0', group: 'migrate.a', param: { table: 'a' }, dependsOn: ['checks'] },
    { id: 'migrate.b.0', group: 'migrate.b', param: { table: 'b' }, dependsOn: ['checks', 'migrate.a'] },
    { id: 'count-compare.b', group: 'post', param: { table: 'b' }, dependsOn: ['migrate.b'] },
  ],
  groupList: [
    { id: 'checks', kind: 'checks', actionIdList: ['check-connection.source', 'check-target.a', 'check-target.b'] },
    { id: 'migrate.a', kind: 'migrate', table: 'a', actionIdList: ['migrate.a.0'], dependsOn: ['checks'] },
    { id: 'migrate.b', kind: 'migrate', table: 'b', actionIdList: ['migrate.b.0'], dependsOn: ['checks'] },
    // the checks after wait for every table: that makes no outside group
    { id: 'post', kind: 'post', actionIdList: ['count-compare.b'], dependsOn: ['migrate.a', 'migrate.b'] },
  ],
};

test('a plan narrowed: the actions of the tables kept and of no table; a group waited for and out of the scopes stands outside', () => {
  assert.equal(planScenes.migPlanScoped(PLAN, {}).plan, PLAN);
  const out = planScenes.migPlanScoped(PLAN, { source: new Set(['b']), target: null });
  assert.deepEqual(out.count.table, { shown: 1, total: 2 });
  assert.deepEqual(out.plan.actionList.map((one) => one.id), ['check-connection.source', 'check-target.b', 'migrate.b.0', 'count-compare.b']);
  const groupById = Object.fromEntries(out.plan.groupList.map((one) => [one.id, one]));
  assert.deepEqual(groupById.checks.actionIdList, ['check-connection.source', 'check-target.b']);
  // migrate.b waits for migrate.a, which is out of the scope: an outside group, and the line to it
  assert.equal(groupById['migrate.a'].isOutside, true);
  assert.deepEqual(groupById['migrate.a'].actionIdList, []);
  assert.ok(groupById['migrate.b'].dependsOn.includes('migrate.a'));
  assert.ok(planScenes.groupDependencyList(out.plan).some((one) => one.from === 'migrate.a' && one.to === 'migrate.b'));
  assert.deepEqual(out.plan.groupList.filter((one) => one.isOutside).map((one) => one.id), ['migrate.a']);
  assert.deepEqual(groupById.post.dependsOn, ['migrate.a', 'migrate.b']);
  // drawn: the outside group a card saying so, opening nothing; not offered as a scene
  const diagram = planScenes.planRootDiagramBuild(out.plan);
  const outside = diagram.nodes.find((one) => one.id === 'group:migrate.a');
  assert.equal(outside.link, undefined);
  assert.match(outside.data.text, /outside the scope/);
  const provider = planScenes.planScenesBuild(out.plan, { signature: 's' });
  assert.ok(!provider.childListGet('/plan').some((one) => one.path === '/plan/migrate.a'));
  // a target scope: a table is kept when its target table is of it
  assert.deepEqual(planScenes.migPlanScoped(PLAN, { source: null, target: new Set(['x']) }).plan.tableList.map((one) => one.key), ['a']);
  assert.deepEqual(planScenes.migPlanScoped(PLAN, { source: new Set(['a']), target: new Set(['y']) }).plan.tableList, []);
});

test('every word of the migration views narrowed by a scope has its Japanese', () => {
  const wordList = ['Source', 'Target', '→ {table}: outside the scope', '← {table}: outside the scope', 'outside the scope: waited for',
    'No table of the plan is in the scopes chosen.', 'No table of the schema is in the scopes chosen.', 'The plan names no database of this side.', 'Narrowing it to the scope…'];
  assert.deepEqual(wordList.filter((text) => !(text in ja.JA)), []);
});
