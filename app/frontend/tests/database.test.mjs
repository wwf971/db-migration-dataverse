import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
import { createTheme, ThemeProvider } from '@mui/material/styles';

let server, ProductTable, store, DetailDialog, FormDialog;
before(async () => {
  globalThis.window = { location: { hash: '' }, localStorage: { getItem: () => null }, addEventListener() {} };
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  await server.ssrLoadModule('/src/i18n.js');
  delete globalThis.document;
  ({ ProductTable } = await server.ssrLoadModule('/src/view/Database.jsx'));
  ({ store } = await server.ssrLoadModule('/src/store.js'));
  ({ DetailDialog, FormDialog } = await server.ssrLoadModule('/src/components/index.jsx'));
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
  const { NameTagSearch } = await server.ssrLoadModule('/src/components/NameTag.jsx');
  const { listMove, edgeScrollSpeed, ReorderTable } = await server.ssrLoadModule('/src/components/ReorderTable.jsx');
  const { fileNameProblem } = await server.ssrLoadModule('/src/plugins/option-set-excel.jsx');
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
});

test('option-set downloads use an icon menu beside the section heading', async () => {
  const { Section } = await server.ssrLoadModule('/src/components/index.jsx');
  const { PluginActionMenu } = await server.ssrLoadModule('/src/plugins/index.jsx');
  const menu = createElement(PluginActionMenu, {
    resource: 'database', slot: 'option-sets', context: { database: 'db' },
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
