import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// What the pages ask of the one api every kind of resource answers (kind/kind-act.js), and the plugin Migration
// order planning over it (plugins/mig-order-planning/order-act.js): where a reference leads, an order as a list
// draws it, which database an order is of; an order renamed by its path in every tool; the Japanese of every
// word of their pages.
let server, kind, order, resource, ja;
before(async () => {
  // the store of the app reads the place and what the window keeps when it is loaded
  globalThis.window = { location: { hash: '', search: '' }, localStorage: { getItem: () => null, setItem() {} }, addEventListener() {} };
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  await server.ssrLoadModule('/src/i18n.js');
  delete globalThis.document;
  kind = await server.ssrLoadModule('/src/kind/kind-act.js');
  order = await server.ssrLoadModule('/src/plugins/mig-order-planning/order-act.js');
  resource = await server.ssrLoadModule('/src/resource.js');
  await server.ssrLoadModule('/src/plugins/plugin-host.jsx');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.window; delete globalThis.document; });

const LEGACY = { kind: 'database', id: 'db1', name: 'Legacy' };
const PLUGIN = { kind: 'mig-order-planning', id: 'mig-order-planning', name: 'Migration order planning' };
const ITEM = { id: 'o1', type: 'dmt.table-order/1', name: 'Everything', time: '2026-12-15T10:00:00+09:00', origin: { by: 'execution', execution: 'e1', output: 'order' }, isOriginThere: true, text: '7 tables',
  summary: { count: { table: 7, level: 3, cycle: 0 }, isOrdered: true,
    source: { name: 'Scan: every table', scanList: [{ name: 'Scan: every table', heldBy: LEGACY, item: 'canvas.c1' }, { name: 'legacy-scan', heldBy: PLUGIN, item: 'i9' }] },
    scope: { name: 'Members', text: 'Members:Core', heldBy: LEGACY, item: 'scope.s1', groupList: ['g1'] } } };

test('a reference leads to the page of what it names: what a database holds under it, an item of a plugin under the plugin', () => {
  kind.kindListPut([{ id: 'database', isPlugin: false, holdList: [] },
    { id: 'mig-order-planning', isPlugin: true, holdList: [{ type: 'dmt.table-order/1', label: 'Migration order', node: 'order' }, { type: 'dmt.table-scan/1', label: 'Table scan result', node: '' }] }]);
  assert.equal(kind.refPathOf({ resource: LEGACY, item: 'canvas.c1', type: 'dmt.table-scan/1' }), '/database/db1/canvas/c1');
  assert.equal(kind.refPathOf({ resource: LEGACY, item: 'scope.s1', type: 'dmt.table-scope/1' }), '/database/db1/scope/s1');
  assert.equal(kind.refPathOf({ resource: PLUGIN, item: 'o1', type: 'dmt.table-order/1' }), '/plugin/mig-order-planning/order/o1');
  // a resource itself: its page
  assert.equal(kind.refPathOf(LEGACY), '/database/db1');
  assert.equal(kind.refPathOf({ resource: PLUGIN }), '/plugin/mig-order-planning');
  // an item with no page of its own (the option sets read of a database, a scan result loaded), a kind the app
  // knows no page of: nowhere
  assert.equal(kind.refPathOf({ resource: LEGACY, item: 'choice-list' }), '');
  assert.equal(kind.refPathOf({ resource: PLUGIN, item: 'i9', type: 'dmt.table-scan/1' }), '');
  assert.equal(kind.refPathOf({ resource: { kind: 'nothing', id: 'x' }, item: 'y' }), '');
  assert.equal(kind.typeLabelOf('dmt.table-order/1', 'mig-order-planning'), 'Migration order');
  assert.equal(kind.refKeyOf({ resource: LEGACY, item: 'canvas.c1', version: 'v2' }), 'database/db1/canvas.c1@v2');
  assert.equal(kind.refIsOf({ resource: LEGACY, item: 'canvas.c1' }, 'database', 'db1'), true);
});

test('an order is listed from the record of its item, and is of the databases whose scan results it was planned from', () => {
  const row = order.orderRowOf(ITEM);
  assert.deepEqual([row.id, row.name, row.count.table, row.isOrdered, row.source.name, row.scope.text], ['o1', 'Everything', 7, true, 'Scan: every table', 'Members:Core']);
  assert.equal(order.orderIsOf(row, 'db1'), true);
  assert.equal(order.orderIsOf(row, 'db2'), false);
  // what the board of a database draws its lines from: the canvases and the scope of that database alone
  assert.deepEqual(row.scanList.map((scan) => order.scanCanvasOf(scan, 'db1')), ['c1', '']);
  assert.equal(order.scopeIdOf(row.scope, 'db1'), 's1');
  assert.equal(order.scopeIdOf(row.scope, 'db2'), '');
  // an order loaded from a file of before says little: nothing breaks
  const bare = order.orderRowOf({ id: 'o2', name: 'Old', type: 'dmt.table-order/1' });
  assert.deepEqual([bare.count, bare.scanList, bare.scope], [null, [], null]);
  assert.equal(order.orderPathOf('o1'), '/plugin/mig-order-planning/order/o1');
});

test('an order is renamed by its path in every tool; the plugin and its lists are not', () => {
  for (const root of ['', '/check', '/check-input']) {
    assert.equal(resource.pathIsRenamable(`${root}/plugin/mig-order-planning/order/o1`), true, root);
    assert.equal(resource.pathIsRenamable(`${root}/plugin/mig-order-planning`), false, root);
    assert.equal(resource.pathIsRenamable(`${root}/plugin`), false, root);
  }
  assert.ok(resource.KIND['plugin.mig-order-planning'] && resource.KIND['plugin.mig-order-planning.order']);
});

test('every word of the pages of a kind and of the plugins of the workspace has its Japanese', () => {
  const root = path.resolve('frontend/src');
  const folderList = ['kind', 'plugins/mig-order-planning', 'plugins/er-diagram-visualization', 'plugins/option-set-listing'];
  const fileList = folderList.flatMap((folder) => fs.readdirSync(path.join(root, folder)).map((name) => `${folder}/${name}`)).filter((name) => /\.jsx?$/.test(name) && !name.endsWith('i18n-ja.js'));
  const missing = new Set();
  for (const file of fileList) {
    const text = fs.readFileSync(path.join(root, file), 'utf8');
    const found = [];
    // what is given to t(), to a prop the components translate, to a notice; the words between tags
    for (const [, word] of text.matchAll(/\bt\(\s*'((?:[^'\\]|\\.)+)'/g)) found.push(word);
    for (const [, word] of text.matchAll(/\b(?:title|label|empty|placeholder|lead|helperText|what|one|many|actionLabel|badge|doneLead|exportLead|emptyLabel)[=:]\s*["']((?:[^"'\\]|\\.)+)["']/g)) found.push(word);
    for (const [, word] of text.matchAll(/[?:]\s*'((?:[^'\\]|\\.){4,})'\s*[:}]/g)) found.push(word);
    for (const [, word] of text.matchAll(/noticeSet\('\w+',\s*'((?:[^'\\]|\\.)+)'/g)) found.push(word);
    for (const [, word] of text.matchAll(/>([A-Z][^<>{}\n]{3,})<\//g)) found.push(word.trim());
    for (const word of found) {
      const said = word.replace(/\\'/g, "'");
      // an id, a path or a mark with no word in it is no text
      if (!(said in ja.JA) && !/^[a-z0-9.:/{}@$-]+$/.test(said) && /[A-Za-z]/.test(said)) missing.add(`${file}: ${said}`);
    }
  }
  assert.deepEqual([...missing], []);
  // what the backend words of the plugin: the names of its states, what its nodes say
  for (const text of ['running', 'done', 'failed', 'cancelled', 'interrupted', 'Migration order planning', 'Migration order', 'Plan the order', 'Excel workbook', '{count} planned',
    'ER diagram visualization', 'Draw the ER diagram', 'HTML page', 'Option set listing', 'Global only, with table columns']) assert.ok(text in ja.JA, text);
  const patternList = ja.JA_PATTERN_LIST.map(([pattern]) => pattern);
  for (const text of ['1 migration order', '12 migration orders', '7 tables', '36 tables · 2 cycles', '5 plugins']) assert.ok(patternList.some((pattern) => pattern.test(text)), text);
});
