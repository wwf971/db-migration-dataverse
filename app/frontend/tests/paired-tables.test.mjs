import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// Where the groups of the tables side by side stand and where their lines go (src/shared/paired-tables-data.js),
// shared by the app and the Migration check execution tool
let server, layout;
before(async () => {
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  layout = await server.ssrLoadModule('/src/shared/paired-tables-data.js');
});
after(async () => { await server?.close(); });

const row = (id) => ({ id, cellBy: {} });

test('a group is as high as its longer side, the room of an empty side or of more rows counted', () => {
  assert.equal(layout.groupRowCount({ leftList: [row('a')], rightList: [row('b')] }), 1);
  assert.equal(layout.groupRowCount({ leftList: [row('a')], rightList: [row('b'), row('c'), row('d')] }), 3);
  assert.equal(layout.groupRowCount({ leftList: [row('a')], rightList: [row('b'), row('c')], rightMore: '1 more' }), 3);
  assert.equal(layout.groupRowCount({ leftList: [row('a')], rightList: [], rightEmpty: 'none' }), 1);
  assert.equal(layout.groupRowCount({ leftList: [], rightList: [] }), 1);
});

test('groups stand one under the other, a gap between, and their links leave the first row of the left', () => {
  const placed = layout.pairedLayout([
    { id: 'g1', link: 'pair', leftList: [row('a')], rightList: [row('b')] },
    { id: 'g2', link: 'fork', leftList: [row('c')], rightList: [row('d'), row('e')] },
    { id: 'g3', link: 'none', leftList: [row('f')], rightList: [], rightEmpty: 'none there' },
  ], { rowHeight: 40, groupGap: 10 });
  assert.deepEqual(placed.groupList.map((one) => [one.id, one.top, one.height]), [['g1', 0, 40], ['g2', 50, 80], ['g3', 140, 40]]);
  assert.equal(placed.height, 180);
  assert.deepEqual(placed.linkList.map((one) => [one.id, one.kind, one.from, one.toList]), [['g1', 'pair', 20, [20]], ['g2', 'fork', 70, [70, 110]], ['g3', 'empty', 160, [160]]]);
});

test('a link is level when its two ends are, else bent once in the gutter; a fork a branch a row', () => {
  assert.deepEqual(layout.linkPathList({ kind: 'pair', from: 20, toList: [20] }, 100), ['M 0 20 H 100']);
  const [, second] = layout.linkPathList({ kind: 'fork', from: 20, toList: [20, 60] }, 100);
  assert.equal(second, 'M 0 20 H 36 Q 42 20 42 26 V 54 Q 42 60 48 60 H 100');
});

test('a group says how its line is drawn: thicker, dashed; the others keep the line of every group', () => {
  const placed = layout.pairedLayout([
    { id: 'key', link: 'pair', lineWidth: 3, leftList: [row('a')], rightList: [row('b')] },
    { id: 'unsure', link: 'pair', isDashed: true, leftList: [row('c')], rightList: [row('d')] },
    { id: 'plain', link: 'none', label: 'not compared', leftList: [row('e')], rightList: [] },
  ], { rowHeight: 40, groupGap: 0 });
  assert.deepEqual(placed.linkList.map((one) => [one.id, one.kind, one.lineWidth, one.isDashed, one.label]), [['key', 'pair', 3, undefined, undefined], ['unsure', 'pair', undefined, true, undefined], ['plain', 'none', undefined, undefined, 'not compared']]);
});
