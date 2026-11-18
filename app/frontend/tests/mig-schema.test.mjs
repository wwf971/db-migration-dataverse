import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// the scenes of a migration schema (graph/mig-schema-scenes.js) and what its pages compute (view/mig-schema-data.js)
let server, scenes, data;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  scenes = await server.ssrLoadModule('/src/graph/mig-schema-scenes.js');
  data = await server.ssrLoadModule('/src/view/mig-schema-data.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const column = (logical, type = 'String', more = {}) => ({ logical, name: logical.toUpperCase(), type, ...more });
const schema = {
  id: 's1', name: 'S', source: { database: 'a', name: 'Legacy' }, target: { database: 'b', name: 'Cloud' },
  frozen: {
    source: { tableList: [
      { logical: 'm', name: 'Member', primaryId: 'mid', role: 'concern', columnList: [column('mid', 'Uniqueidentifier'), column('town'), column('kind', 'Picklist', { choice: 'kind' }), column('web'), column('mas', 'Lookup', { targetList: ['master'] })] },
      { logical: 'old', name: 'Old', primaryId: 'oid', role: 'concern', columnList: [column('oid', 'Uniqueidentifier')] },
      { logical: 'master', name: 'Master', primaryId: 'masterid', role: 'reference', columnList: [column('masterid', 'Uniqueidentifier')] },
    ], choiceList: [{ name: 'kind', isGlobal: false, optionList: [{ value: 1, label: 'One' }, { value: 2, label: 'Two' }] }] },
    target: { tableList: [
      { logical: 'm2', name: 'Member 2', primaryId: 'm2id', role: 'concern', columnList: [column('m2id', 'Uniqueidentifier'), column('town'), column('kind2', 'Picklist', { choice: 'kind2' }), column('origin')] },
    ], choiceList: [{ name: 'kind2', isGlobal: false, optionList: [{ value: 10, label: 'One' }, { value: 30, label: 'Three' }] }] },
  },
  tableMapList: [
    { key: 'm', source: 'm', target: 'm2', match: 'guid', columnList: [
      { source: 'mid', target: 'm2id', process: 'copy' }, { source: 'town', target: 'town', process: 'copy', stepList: [{ op: 'trim' }] },
      { source: 'kind', target: 'kind2', process: 'choice', choiceMapInline: { optionList: [{ source: 1, target: 10 }, { source: 2, target: null }] } },
      { source: 'web', process: 'skip', reason: 'gone' }, { target: 'origin', process: 'const', value: 'legacy' }] },
    { key: 'old', source: 'old', isSkipped: true, reason: 'not used', columnList: [] },
  ],
  choiceMapList: [], versionByKey: {},
};

test('a schema becomes the items of the migration model: states on the cards, a line per decided column', () => {
  const itemList = scenes.migSchemaItemListBuild(schema);
  const byKey = new Map(itemList.map((item) => [item.key, item]));
  assert.equal(byKey.get('source.table.old').data.badge, 'Not migrated');
  assert.equal(byKey.get('source.table.master').data.badge, 'Looked up');
  const member = byKey.get('source.table.m').data;
  // a column no entry names is undecided, marked on its card
  assert.equal(member.columnList.find((one) => one.id === 'mas').tone, undefined);
  assert.equal(member.columnList.find((one) => one.id === 'mas').lookup, 'source.table.master');
  const pair = byKey.get('map.m').data;
  assert.equal(pair.columnKeyList.length, 5);
  const kind = byKey.get('column.m.2').data;
  assert.deepEqual(kind.stepList, [{ op: 'choice', mapping: 'inline.m.2' }]);
  assert.deepEqual(byKey.get('inline.m.2').data.optionList, [{ from: 1, to: 10 }, { from: 2, to: null }]);
  assert.equal(byKey.get('column.m.3').data.target, null);
  assert.equal(byKey.get('column.m.4').data.source, null);
  assert.ok(!byKey.has('map.old'));
  const undecided = scenes.migSchemaItemListBuild({ ...schema, tableMapList: [{ ...schema.tableMapList[0], columnList: [...schema.tableMapList[0].columnList, { source: 'mas', process: 'undecided' }] }] });
  assert.equal(undecided.find((item) => item.key === 'source.table.m').data.columnList.find((one) => one.id === 'mas').tone, 'amber');
});

test('the scenes of cloud-dev-vis under /maps, every path inside them moved too', () => {
  const provider = scenes.migSchemaProviderBuild(schema);
  assert.equal(provider.root, '/maps');
  const root = provider.sceneGet('/maps');
  assert.ok(root.diagram.nodes.some((node) => node.id === 'table:source:m'));
  const childPathList = provider.childListGet('/maps').map((one) => one.path);
  assert.ok(childPathList.includes('/maps/m--m2'));
  assert.ok(childPathList.includes('/maps/source') && childPathList.includes('/maps/target'));
  const text = JSON.stringify(root);
  assert.ok(!text.includes('/overview'), 'a link still names /overview');
  const pairScene = provider.sceneGet('/maps/m--m2');
  assert.equal(pairScene.path, '/maps/m--m2');
  assert.ok(pairScene.diagram.connections.length >= 4);
  assert.equal(provider.sceneGet('/maps/plan'), null);
  for (const path of ['/maps', '/maps/m--m2', '/maps/m--m2/c1', '/maps/source/m', '/maps/choice']) {
    assert.equal(scenes.migSchemaPathOuter(scenes.migSchemaPathInner(path)), path);
  }
});

test('the rows of a table map, option pairs proposed, the parameters of a step', async () => {
  const rowList = data.tableMapRowList(schema, schema.tableMapList[0]);
  assert.equal(rowList.length, 6);
  assert.deepEqual(rowList.at(-1).entry, { source: 'mas', process: 'undecided' });
  assert.equal(rowList.at(-1).index, null);
  assert.deepEqual(data.optionPairPropose(schema.frozen.source.choiceList[0], schema.frozen.target.choiceList[0]), [{ source: 1, target: 10 }, { source: 2, target: null }]);
  const etl = await server.ssrLoadModule('/src/etl/etl-op.js');
  const param = etl.ETL_OP_BY.upn.paramList.find((one) => one.key === 'domainMap');
  assert.deepEqual(etl.stepParamValue(param, 'CORP=example.com, X = y.com'), { CORP: 'example.com', X: 'y.com' });
  assert.equal(etl.stepParamText(param, { CORP: 'example.com' }), 'CORP=example.com');
  assert.equal(etl.stepText({ op: 'check-length', max: 50 }), 'Refuse a longer text (50)');
  assert.deepEqual(data.tableConcernDefault([{ logical: 'a', isCustom: true }, { logical: 'b', isCustom: true }, { logical: 'c' }], [{ logical: 'b' }]), ['b']);
  assert.equal(data.problemListOfTable([{ where: 'table m · town' }, { where: 'table mm' }, { where: 'table m' }], 'm').length, 2);
});
