// The diagram viewer of an exported HTML file (doc/dmt_impl_plugin_er_diagram_html.md#what-is-drawn):
// the ER provider joins the global option sets no column uses as scenes of the path bar's menu.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

let server, databaseErProviderBuild, ER_ROOT;
before(async () => {
  globalThis.window = { location: { hash: '' }, localStorage: { getItem: () => null }, addEventListener() {} };
  server = await createServer({ configFile: 'frontend/vite.viewer.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom', optimizeDeps: { noDiscovery: true, include: [] } });
  ({ databaseErProviderBuild, ER_ROOT } = await server.ssrLoadModule('/viewer/database-er.js'));
});
after(async () => { await server?.close(); });

const db = 'legacy';
const choice = (logical, name) => ({ key: `canvas.${db}.choice.${logical}`, kind: 'schema-choice', name, path: `/canvas/schema/${db}/choice/${logical}`,
  data: { db, logical, name, optionList: [{ value: 1, label: 'One' }] } });
const data = {
  exportId: 'x1', db, database: { id: db, name: 'Legacy' }, canvas: { name: 'Scan: every table' },
  itemList: [
    { key: `canvas.${db}.table.new_unit`, kind: 'schema-table', name: 'Unit', path: `/canvas/schema/${db}/table/new_unit`,
      data: { db, logical: 'new_unit', name: 'Unit', primaryId: 'new_unitid', columnList: [
        { id: 'new_unitid', logical: 'new_unitid', name: 'Unit', type: 'Unique identifier', key: 'PK' },
        { id: 'new_layout', logical: 'new_layout', name: 'Layout', type: 'Choice', choice: `canvas.${db}.choice.new_layout` }] } },
    choice('new_layout', 'Layout'),
  ],
  choiceAsideList: [choice('new_unused', 'Unused')],
};

test('a set no column uses is a scene of the menu, not a card of the diagram', () => {
  const provider = databaseErProviderBuild(data);
  const childList = provider.childListGet(ER_ROOT).map((child) => child.path);
  assert.deepEqual(childList, [`${ER_ROOT}/new_unit`, `${ER_ROOT}/new_layout`, `${ER_ROOT}/new_unused`]);
  const root = provider.sceneGet(ER_ROOT);
  const nodeIdList = root.viewList[0].diagram.nodes.map((node) => node.id);
  assert.ok(nodeIdList.some((id) => id.includes('new_layout')));
  assert.ok(!nodeIdList.some((id) => id.includes('new_unused')));
  const aside = provider.sceneGet(`${ER_ROOT}/new_unused`);
  assert.ok(aside.diagram.nodes.some((node) => node.id.includes('new_unused')));
  assert.equal(provider.labelGet(`${ER_ROOT}/new_unused`), 'Unused');
  assert.deepEqual(provider.childListGet(`${ER_ROOT}/new_unused`), []);
});

test('without sets aside the provider is the one the app draws a canvas with', () => {
  const provider = databaseErProviderBuild({ ...data, choiceAsideList: [] });
  assert.deepEqual(provider.childListGet(ER_ROOT).map((child) => child.path), [`${ER_ROOT}/new_unit`, `${ER_ROOT}/new_layout`]);
});
