// A view narrowed by a scope (doc/dmt_core_scope.md#narrowing-a-view): the scope remembered per view,
// what the chip says, whether a table is drawn, and that every word has its Japanese.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

let server, view, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  view = await server.ssrLoadModule('/src/scope/scope-view.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const HOLDER_LIST = [{ holder: 'db1', label: 'Legacy', scopeList: [
  { id: 's1', name: 'Lease business', type: 'table', itemCount: 11, groupList: [{ id: 'g1', name: 'Places', itemCount: 6 }, { id: 'g2', name: 'Leases', itemCount: 6 }] },
  { id: 's2', name: 'Lease sets', type: 'choice', itemCount: 9, groupList: [] }] }];

test('the scope of a view is remembered as a text: its holder, the scope, the groups chosen', () => {
  assert.equal(view.scopeViewRefText({ holder: 'db1', scope: 's1' }), 'db1/s1');
  assert.equal(view.scopeViewRefText({ holder: 'db1', scope: 's1', groupList: ['g1', 'g2'] }), 'db1/s1/g1,g2');
  assert.deepEqual(view.scopeViewRefOf('db1/s1/g1,g2'), { holder: 'db1', scope: 's1', groupList: ['g1', 'g2'] });
  assert.equal(view.scopeViewRefOf(''), null);
  let map = view.scopeViewWrite(null, 'mig-schema:m1:source', { holder: 'db1', scope: 's1', groupList: ['g1'] });
  assert.deepEqual(map, { 'mig-schema:m1:source': 'db1/s1/g1' });
  assert.deepEqual(view.scopeViewRead(map, 'mig-schema:m1:source'), { holder: 'db1', scope: 's1', groupList: ['g1'] });
  map = view.scopeViewWrite(map, 'mig-schema:m1:source', null);
  assert.deepEqual(map, {});
  assert.ok(view.scopeViewRefSame({ holder: 'db1', scope: 's1', groupList: ['g2', 'g1'] }, { holder: 'db1', scope: 's1', groupList: ['g1', 'g2'] }));
});

test('the chip says what is drawn: every table, or the scope and its groups with how many of how many', () => {
  assert.equal(view.scopeViewChipText(null, HOLDER_LIST), 'Every table');
  assert.equal(view.scopeViewChipText(null, HOLDER_LIST, { type: 'choice' }), 'Every option set');
  assert.equal(view.scopeViewChipText({ holder: 'db1', scope: 's1' }, HOLDER_LIST, { count: '11/36' }), 'Lease business · 11/36');
  assert.equal(view.scopeViewChipText({ holder: 'db1', scope: 's1', groupList: ['g1'] }, HOLDER_LIST), 'Lease business:Places');
  assert.equal(view.scopeViewChipText({ holder: 'db1', scope: 's1', groupList: ['g1', 'g2'] }, HOLDER_LIST), 'Lease business:{Places,Leases}');
  // a table is drawn without a scope, or when the scope finds it
  assert.equal(view.scopeViewIsIn(null, 'new_area'), true);
  assert.equal(view.scopeViewIsIn({ logicalList: ['new_area'] }, 'new_area'), true);
  assert.equal(view.scopeViewIsIn({ logicalList: ['new_area'] }, 'new_unit'), false);
  assert.equal(view.scopeViewCountText(6, 36), '6/36');
});

test('every word of a view narrowed by a scope, and of the exports narrowed, has its Japanese', () => {
  const wordList = ['Every table', 'Every option set', 'no scope', 'The tables drawn', 'The option sets drawn', 'a scope narrows them',
    'Only the tables of the scope chosen are drawn; a lookup leaving it is drawn as the table it reaches.', 'Only the option sets of the scope chosen are drawn.',
    '{count} of its groups', '{count} drawn', '{count} items of the scope find nothing in what was read', 'There is no table scope to narrow it by yet.',
    'There is no option set scope to narrow it by yet.', 'Make or change scopes on the page of {name}…', 'Nothing of the canvas is in the scope chosen.',
    'While it is edited, the whole canvas is drawn: save or cancel to look at it through a scope.', 'Narrowing it to the scope…',
    'Narrowed to the scope {name}: {count} of {total} tables', 'Narrowed to the scope {name}: {count} of {total} option sets', 'Tables drawn', 'Option sets exported',
    'Every table of the canvas', 'Every option set of the version'];
  assert.deepEqual(wordList.filter((text) => !(text in ja.JA)), []);
});
