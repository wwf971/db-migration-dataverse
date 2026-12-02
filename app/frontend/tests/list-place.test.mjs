import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// A thing dragged in a list kept by ranks (src/list-place.js, doc/dmt_core.md#the-order-of-a-list): the
// neighbour the backend is told, among the siblings of the thing alone, and the list shown in its new
// order until everything is read again.
let server, besideOf, listPlace, treeBesideOf;
before(async () => {
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  ({ besideOf, listPlace, treeBesideOf } = await server.ssrLoadModule('/src/list-place.js'));
});
after(async () => { await server?.close(); });

const ROW_LIST = [
  { id: 'a', partition: 'real' }, { id: 'b', partition: 'real' }, { id: 'c', partition: 'real' },
  { id: 'x', partition: 'example/small-1' }, { id: 'y', partition: 'example/small-1' },
];
const sameFolder = (row) => (one) => one.partition === row.partition;
// what a ReorderTable hands onReorder for the row at from dropped at to (listMove of ReorderTable.jsx)
const drop = (list, from, to) => {
  const next = list.filter((one, index) => index !== from);
  next.splice(to, 0, list[from]);
  return { next, to, row: list[from] };
};

test('the neighbour is the row after it, else the row before it, of its own folder', () => {
  let { next, to, row } = drop(ROW_LIST, 2, 0);
  assert.deepEqual(besideOf(next, to, sameFolder(row)), { before: 'a' });
  ({ next, to, row } = drop(ROW_LIST, 0, 2));
  assert.deepEqual(besideOf(next, to, sameFolder(row)), { after: 'c' });
  // the last of your data, right before the example: beside the one before it
  ({ next, to, row } = drop(ROW_LIST, 1, 2));
  assert.deepEqual(besideOf(next, to, sameFolder(row)), { after: 'c' });
  // an example among your data: nothing moves
  ({ next, to, row } = drop(ROW_LIST, 4, 1));
  assert.equal(besideOf(next, to, sameFolder(row)), null);
  assert.deepEqual(besideOf(next, to), { before: 'b' });
});

test('the list in full shows the thing where it was put, the rest as it was', () => {
  const idList = (list) => list.map((one) => one.id);
  assert.deepEqual(idList(listPlace(ROW_LIST, 'c', { before: 'a' })), ['c', 'a', 'b', 'x', 'y']);
  assert.deepEqual(idList(listPlace(ROW_LIST, 'a', { after: 'c' })), ['b', 'c', 'a', 'x', 'y']);
  assert.deepEqual(idList(listPlace(ROW_LIST, 'y', { before: 'x' })), ['a', 'b', 'c', 'y', 'x']);
  // nothing known: as it was
  assert.equal(listPlace(ROW_LIST, 'gone', { before: 'a' }), ROW_LIST);
  assert.equal(listPlace(ROW_LIST, 'a', { before: 'gone' }), ROW_LIST);
});

// the queries of a conversion as their tree reads: second[z, x], u, first[y]
const QUERY_LIST = [{ id: 'z', group: 'second' }, { id: 'x', group: 'second' }, { id: 'u', group: null }, { id: 'y', group: 'first' }];

test('a row of a tree read flat stays in its group; one in no group goes beside a group at its edge', () => {
  // in its group
  let { next, to } = drop(QUERY_LIST, 1, 0);
  assert.deepEqual(treeBesideOf(next, to, 'query'), { parent: 'group:second', before: 'query:z' });
  // out of its group: nothing moves
  ({ next, to } = drop(QUERY_LIST, 0, 3));
  assert.equal(treeBesideOf(next, to, 'query'), null);
  // in no group, to the top: right before the group second; to the end: right after first
  ({ next, to } = drop(QUERY_LIST, 2, 0));
  assert.deepEqual(treeBesideOf(next, to, 'query'), { parent: null, before: 'group:second' });
  ({ next, to } = drop(QUERY_LIST, 2, 3));
  assert.deepEqual(treeBesideOf(next, to, 'query'), { parent: null, after: 'group:first' });
  // in no group, among the rows of a group: nothing moves
  ({ next, to } = drop([...QUERY_LIST, { id: 'w', group: 'first' }], 2, 3));
  assert.equal(treeBesideOf(next, to, 'query'), null);
});
