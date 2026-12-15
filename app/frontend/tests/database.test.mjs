import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import { createTheme, ThemeProvider } from '@mui/material/styles';

let server, ProductTable, store, DetailDialog, FormDialog, scenes, ja;
before(async () => {
  globalThis.window = { location: { hash: '' }, localStorage: { getItem: () => null }, addEventListener() {} };
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  await server.ssrLoadModule('/src/i18n.js');
  delete globalThis.document;
  ({ ProductTable } = await server.ssrLoadModule('/src/view/Database.jsx'));
  ({ store } = await server.ssrLoadModule('/src/store.js'));
  ({ DetailDialog, FormDialog } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui'));
  scenes = await server.ssrLoadModule('/src/graph/database-scenes.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});

test('database detail controls precede the body while editing forms retain footer actions', () => {
  const theme = createTheme({ components: { MuiDialog: { defaultProps: { disablePortal: true } } } });
  const props = { title: 'Options', onClose() {}, onAction() {}, actionLabel: 'Apply', headerActions: createElement('button', null, 'Refresh'), children: 'Detail body' };
  const render = (component) => renderToStaticMarkup(createElement(ThemeProvider, { theme }, createElement(component, props)));
  const detail = render(DetailDialog);
  const ids = [...detail.matchAll(/\sid="([^"]+)"/g)].map((match) => match[1]);
  assert.equal(new Set(ids).size, ids.length);
  assert.ok(detail.includes('aria-label="Close"'));
  assert.ok(detail.indexOf('aria-label="Close"') < detail.indexOf('Detail body'));
  assert.ok(detail.indexOf('>Refresh<') < detail.indexOf('Detail body'));
  assert.ok(detail.indexOf('>Apply<') < detail.indexOf('Detail body'));
  assert.ok(!detail.includes('MuiDialogActions-root'));
  const form = render(FormDialog);
  assert.ok(form.indexOf('>Cancel<') > form.indexOf('Detail body'));
  assert.ok(form.indexOf('>Apply<') > form.indexOf('Detail body'));
});
after(async () => { await server?.close(); delete globalThis.window; delete globalThis.document; });

test('scan rows render during refresh completion with custom canvases and no progress', () => {
  store.busy = { 'scan:db:scan-table-list': true };
  const props = {
    id: 'db',
    detail: { connection: 'local', canvasList: [{ id: 'custom', origin: 'user', name: 'Custom canvas', tableCount: 2 }] },
    actionList: [
      { id: 'scan-table-list', label: 'Table names', productKind: 'list', product: { kind: 'table-list', count: 7 } },
      { id: 'scan-choice-list', label: 'Option sets', productKind: 'list' },
    ],
  };
  for (const progress of [null, undefined]) {
    const html = renderToStaticMarkup(createElement(ProductTable, { ...props, progress }));
    assert.match(html, /Custom canvas/);
    assert.match(html, /Table names/);
    assert.doesNotMatch(html, /role="progressbar"/);
  }
  const html = renderToStaticMarkup(createElement(ProductTable, {
    ...props, progress: { action: 'scan-table-list', done: 1, total: 2, table: 'account' },
  }));
  assert.equal((html.match(/role="progressbar"/g) ?? []).length, 1);
  assert.match(html, /1 of 2: account/);
});

test('option tags visibly distinguish types and export columns can be reordered', async () => {
  const { NameTagSearch } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/NameTag.jsx');
  const { listMove, edgeScrollSpeed, ReorderTable } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/ReorderTable.jsx');
  const { fileNameOf, fileNameProblem } = await server.ssrLoadModule('/src/plugins/export-file.jsx');
  const html = renderToStaticMarkup(createElement(NameTagSearch, {
    itemList: [{ id: 'g', name: 'Global choice', badge: 'global' }, { id: 'l', name: 'Local choice', badge: 'local' }],
    filter: createElement('select', { 'aria-label': 'Option-set type' }),
  }));
  assert.match(html, />global</);
  assert.match(html, />local</);
  assert.match(html, /aria-label="Option-set type"/);
  const order = ['displayName', 'name', 'type', 'values'];
  assert.deepEqual(listMove(order, 3, 2), ['displayName', 'name', 'values', 'type']);
  assert.deepEqual(listMove(order, 0, 3), ['name', 'type', 'values', 'displayName']);
  assert.equal(listMove(order, 0, -1), order);
  // still in the middle; faster deeper into the edge zone and the longer it is held there
  assert.equal(edgeScrollSpeed(300, 0, 600), 0);
  assert.ok(edgeScrollSpeed(5, 0, 600) < 0 && edgeScrollSpeed(595, 0, 600) > 0);
  assert.ok(edgeScrollSpeed(595, 0, 600) > edgeScrollSpeed(560, 0, 600));
  assert.ok(edgeScrollSpeed(595, 0, 600, 900) > edgeScrollSpeed(595, 0, 600, 0));
  const table = renderToStaticMarkup(createElement(ReorderTable, {
    rowList: [{ id: 'a', label: 'Alpha' }, { id: 'b', label: 'Beta' }], rowKey: (row) => row.id, labelOf: (row) => row.label,
    onReorder() {}, columnList: [{ key: 'label', title: 'Column' }],
  }));
  assert.match(table, /aria-label="Drag to reorder Alpha"/);
  assert.match(table, /<button[^>]*\bdisabled\b[^>]*aria-label="Move Beta down"/);
  assert.doesNotMatch(table, /<button[^>]*\bdisabled\b[^>]*aria-label="Move Alpha down"/);
  assert.equal(fileNameProblem('Option sets 2026'), '');
  for (const bad of ['', 'a/b', 'what?', 'CON', 'trailing.', 'x'.repeat(150)]) assert.notEqual(fileNameProblem(bad), '', bad);
  // the ER diagram export names an .html file by the same rules
  assert.equal(fileNameProblem('er-legacy 2026', '.html'), '');
  assert.notEqual(fileNameProblem('x'.repeat(146), '.html'), '');
  // the first name of a file, from the name of what it is of: what a file name cannot hold taken out
  assert.equal(fileNameOf('M1: order / phase 2.', 'migration-order'), 'M1- order - phase 2');
  assert.equal(fileNameOf('CON', 'migration-order'), 'migration-order');
});

test('option-set downloads use an icon menu beside the section heading', async () => {
  const { Section } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui');
  const { PluginActionMenu } = await server.ssrLoadModule('/src/plugins/index.jsx');
  const menu = createElement(PluginActionMenu, {
    resource: 'database', place: 'option-sets', context: { database: 'db' },
    label: 'Download option sets', icon: createElement('svg', { 'aria-hidden': true }),
  });
  const html = renderToStaticMarkup(createElement(Section, { title: 'Option sets', titleAction: menu, children: 'Section body' }));
  assert.match(html, /aria-label="Download option sets"/);
  assert.match(html, /aria-haspopup="menu"/);
  assert.match(html, /aria-expanded="false"/);
  assert.doesNotMatch(html, />Export as Excel</);
  assert.ok(html.indexOf('</h2>') < html.indexOf('aria-label="Download option sets"'));
  assert.ok(html.indexOf('aria-label="Download option sets"') < html.indexOf('Section body'));
});

// ---------- the overview of a database (graph/database-scenes.js)

const VIEW = {
  database: { id: 'db', name: 'Legacy' }, isReachable: true, runningAction: '',
  connectionList: [{ id: 'c1', name: 'local', text: 'local' }], poolList: [],
  tableNames: { time: '2026-11-20T10:00:00+09:00', count: 7 }, choiceNames: { time: null, count: 0 },
  actionList: [{ id: 'scan-all', label: 'Scan: every table', product: { kind: 'canvas', time: '2026-11-20T10:00:00+09:00' } }, { id: 'scan-choice-list', label: 'Scan: option sets', product: null }],
  canvasList: [
    { id: 'all', name: 'Scan: every table', origin: 'action', action: 'scan-all', tableCount: 7, time: 't1', versionCount: 2 },
    { id: 'opt', name: 'Scan: option sets', origin: 'action', action: 'scan-choice-list', choiceCount: 4, tableCount: 0, time: 't2', versionCount: 1 },
    { id: 'mine', name: 'Mine', origin: 'user', tableCount: 2 },
  ],
  scopeList: [{ id: 's1', name: 'Members', type: 'table', itemCount: 3, path: '/database/db/scope/s1', groupList: [{ id: 'g1', name: 'Core', itemCount: 1 }] },
    { id: 's2', name: 'Their sets', type: 'choice', itemCount: 2, path: '/database/db/scope/s2', derive: { scope: 's1' }, groupList: [] }],
  // the orders planned from what the database holds, as the page gives them to the board (plugins/mig-order-planning/order-act.js)
  orderList: [{ id: 'o1', name: 'Migration order 1', path: '/plugin/mig-order-planning/order/o1', canvasList: ['all'], scopeId: 's1', scope: { text: 'Members' }, count: { table: 3, cycle: 0 } }],
  useList: [{ path: '/mig-plan/m1', kind: 'mig-plan', label: 'plan', text: 'source' }],
};

test('what is chosen of a scan result is remembered as text, and its head and no scope are forgotten', () => {
  let map = scenes.readingChosenWrite(null, 'db', 'all', { version: 'v1', scope: { scope: 's1', groupList: ['g1'] } });
  assert.deepEqual(map, { 'db/all/version': 'v1', 'db/all/scope': 's1/g1' });
  assert.deepEqual(scenes.readingChosenRead(map, 'db', 'all'), { version: 'v1', scope: { holder: 'db', scope: 's1', groupList: ['g1'] } });
  map = scenes.readingChosenWrite(map, 'db', 'all', { version: '' });
  assert.deepEqual(scenes.readingChosenRead(map, 'db', 'all'), { version: '', scope: { holder: 'db', scope: 's1', groupList: ['g1'] } });
  // some groups of a scope: {scope}/{group},{group}
  map = scenes.readingChosenWrite(map, 'db', 'all', { scope: { scope: 's1', groupList: ['g1', 'g2'] } });
  assert.deepEqual(scenes.readingChosenRead(map, 'db', 'all').scope, { holder: 'db', scope: 's1', groupList: ['g1', 'g2'] });
  map = scenes.readingChosenWrite(map, 'db', 'all', { scope: null });
  assert.deepEqual(map, {});
  assert.equal(scenes.scopeRefTextOf(VIEW.scopeList, { scope: 's1', groupList: ['g1'] }), 'Members:Core');
  assert.equal(scenes.readingTextOf({ version: 'v1', scope: { scope: 's1' } }, { scopeList: VIEW.scopeList }), 'an older version · scope Members');
});

test('the board of a database: its scan results open their scenes, what is made from what is drawn, an action runs', () => {
  const view = { ...VIEW, chosenByCanvas: { all: { version: 'v1', scope: { scope: 's1' } } } };
  const board = scenes.databaseBoardBuild(view);
  const nodeOf = (id) => board.nodes.find((node) => node.id === id);
  assert.equal(nodeOf('scan:all').link, '/database/scans/all');
  assert.match(nodeOf('scan:all').data.text, /7 tables · an older version · scope Members/);
  assert.match(nodeOf('scan:opt').data.text, /4 option sets/);
  assert.equal(nodeOf('canvas:mine').link, 'go:/database/db/canvas/mine');
  assert.equal(nodeOf('order:o1').link, '/database/orders/o1');
  assert.equal(nodeOf('scope:s1:g1').link, 'go:/database/db/scope/s1');
  assert.equal(nodeOf('action:scan-all').link, 'do:action-show:scan-all');
  assert.equal(nodeOf('ghost:order').link, 'do:order-new');
  // a scan result and a scope to the order computed from them
  assert.deepEqual(board.connections.map((line) => [line.source.nodeId, line.target.nodeId]).sort(), [['scan:all', 'order:o1'], ['scope:s1', 'order:o1']]);
  assert.equal(scenes.databaseBoardBuild(view, { isLineShown: false }).connections.length, 0);
  // an action is shown in the details by a click, whatever runs, whether anything reaches the database
  for (const other of [{ runningAction: 'scan-all' }, { isReachable: false }]) {
    const quiet = scenes.databaseBoardBuild({ ...view, ...other });
    assert.equal(quiet.nodes.find((node) => node.id === 'action:scan-choice-list').link, 'do:action-show:scan-choice-list');
  }
});

test('the scenes of a database: its board, its scan results and orders mounted, their links and commands', () => {
  const done = [];
  const act = { go: (path) => done.push(`go ${path}`), do: (what) => done.push(`do ${what}`), tableOpen: (logical) => done.push(`table ${logical}`) };
  const mounted = { root: '/canvas', title: 'all', labelGet: () => 'Scan: every table', childListGet: () => [], sceneGet: (path) => (path === '/canvas' ? { path, label: 'Scan: every table', diagram: { nodes: [{ id: 'x', link: '/canvas/account' }] } } : null) };
  const provider = scenes.databaseProviderBuild(VIEW, { act, signature: 's', mountList: [
    { mount: { path: '/database/scans/all', sourcePath: '/canvas', label: 'Scan: every table' }, provider: mounted },
    { mount: { path: '/database/orders/o1', sourcePath: '/order', label: 'Migration order 1' }, message: 'Reading the migration order…' },
  ] });
  const root = provider.sceneGet('/database');
  assert.equal(root.label, 'Legacy');
  assert.deepEqual(root.viewList.map((view) => view.id), ['flow', 'blocks']);
  assert.deepEqual(provider.childListGet('/database').map((one) => one.path), ['/database/scans', '/database/orders']);
  assert.deepEqual(provider.childListGet('/database/scans').map((one) => one.path), ['/database/scans/all']);
  // a mounted scene is drawn in the paths of the viewport; a mount not read yet says so
  assert.equal(provider.sceneGet('/database/scans/all').diagram.nodes[0].link, '/database/scans/all/account');
  assert.match(provider.sceneGet('/database/orders/o1').diagram.nodes[0].data.text, /Reading the migration order/);
  assert.equal(provider.linkOpen('go:/connection/c1'), true);
  assert.equal(provider.linkOpen('do:scan:scan-all'), true);
  assert.equal(provider.linkOpen('table:account'), true);
  assert.equal(provider.linkOpen('/database/scans'), false);
  assert.deepEqual(done, ['go /connection/c1', 'do scan:scan-all', 'table account']);
  // what can be done with a scan result: its order planned from what is shown, only of tables
  const idsOf = (answer) => answer.list.map((one) => one.id);
  assert.deepEqual(idsOf(provider.commandListGet('/database/scans/all', { kind: 'canvas' })), ['scan-again', 'order-of', 'versions', 'page']);
  assert.deepEqual(idsOf(provider.commandListGet('/database', { kind: 'node', node: { id: 'scan:opt' } })), ['scan-again', 'versions', 'page']);
  // an action: run from its menu (greyed out while another runs), or shown in the details
  assert.deepEqual(idsOf(provider.commandListGet('/database', { kind: 'node', node: { id: 'action:scan-all' } })), ['run', 'show']);
  const busy = scenes.databaseProviderBuild({ ...VIEW, runningAction: 'scan-all' }, { act, signature: 's2', mountList: [] });
  assert.equal(busy.commandListGet('/database', { kind: 'node', node: { id: 'action:scan-all' } }).list[0].isDisabled, true);
  const running = scenes.databaseProviderBuild({ ...VIEW, runningAction: 'scan-all' }, { act, signature: 'r' });
  assert.ok(running.commandListGet('/database', { kind: 'canvas' }).list.filter((one) => one.id.startsWith('scan:')).every((one) => one.isDisabled));
});

test('every word of the overview of a database has its Japanese', () => {
  const said = new Set();
  const word = (text) => { said.add(text); return text; };
  const view = { ...VIEW, chosenByCanvas: { all: { version: 'v1', scope: { scope: 's1' } } } };
  scenes.databaseBoardBuild(view, { word });
  scenes.databaseBoardBuild({ ...view, isReachable: false, runningAction: 'scan-all', connectionList: [], useList: [], tableNames: {}, choiceNames: {} }, { word });
  const provider = scenes.databaseProviderBuild(view, { word, act: { go() {}, do() {} }, signature: 'w' });
  for (const path of ['/database', '/database/scans', '/database/orders']) provider.sceneGet(path);
  provider.childListGet('/database');
  provider.commandListGet('/database', { kind: 'canvas' });
  provider.commandListGet('/database/scans/all', { kind: 'canvas' });
  scenes.databaseProviderBuild({ ...view, runningAction: 'scan-all' }, { word, act: { go() {}, do() {} } }).commandListGet('/database', { kind: 'canvas' });
  // the labels of the scans are the backend's, translated where they are listed
  const missing = [...said].filter((text) => !(text in ja.JA) && !VIEW.actionList.some((one) => one.label === text) && !VIEW.canvasList.some((one) => one.name === text) && text !== 'Legacy');
  assert.deepEqual(missing, []);
  for (const text of ['Head', 'No scope', 'Every table read', 'Every option set read', 'The database has no table scope yet.', 'The database has no option set scope yet.', 'Version {time}', '{time} · the head',
    'Which version of the scan result is shown', 'The tables shown: those of a scope, or every one', 'The option sets shown: those of a scope, or every one', 'The latest reading, following every new scan',
    'Reading the scan result…', 'This scan found nothing.', 'Reading the migration order…', 'Overview', 'Details', 'How the database is shown',
    'Everything read from it and done to it, on one canvas', 'Its sections: connections, names read, scans, scopes, orders, activity']) assert.ok(text in ja.JA, text);
});
