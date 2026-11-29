import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// The workers of a run as the page of an execution shows them (blockmap/block-data.js): a block each,
// by the database parameter it works for, in its state; and every word said of them in Japanese
let server, block, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  block = await server.ssrLoadModule('/src/blockmap/block-data.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const workerList = [
  { id: 'source:a:1', param: 'source', connection: 'a', connectionName: 'Legacy', label: 'Legacy', user: 'checker', state: 'healthy', taskDone: 4, doing: { kind: 'batch', action: 'x', actionName: 'Members', index: 2 } },
  { id: 'target:b:1', param: 'target', connection: 'b', connectionName: 'Cloud #1', label: 'Cloud #1', state: 'healthy', taskDone: 3, doing: null },
  { id: 'target:b:2', param: 'target', connection: 'b', connectionName: 'Cloud #2', label: 'Cloud #2', state: 'unhealthy', failCount: 3, error: 'no answer', timeNextCheck: '2026-11-28T10:00:08.000+09:00', requeueCount: 1 },
  { id: 'target:c:1', param: 'target', connection: 'c', label: 'Cloud spare', state: 'untested' },
];

test('a block per worker, by the database it works for, in its state', () => {
  const [section] = block.workerBlockMap(workerList, [{ id: 'source', name: 'S1 Legacy' }, { id: 'target', name: 'S1 Cloud' }]);
  assert.deepEqual(section.groupList.map((group) => [group.label, group.note, group.blockList.map((one) => one.state)]), [
    ['source: S1 Legacy', '1 workers, 1 answering', ['working']],
    ['target: S1 Cloud', '3 workers, 1 answering', ['idle', 'unhealthy', 'untested']],
  ]);
  const field = (one) => Object.fromEntries(one.fieldList.filter((item) => item.value !== undefined).map((item) => [item.label, item.value]));
  assert.deepEqual(field(section.groupList[0].blockList[0]), { Account: 'checker', Connection: 'Legacy', 'Works on': 'Members: batch 3', 'Tasks done': 4 });
  assert.deepEqual(field(section.groupList[1].blockList[1]), { Connection: 'Cloud #2', 'Batches given back': 1, 'Failures in a row': 3, 'Asked again': '2026-11-28 10:00:08 +09', Error: 'no answer' });
  assert.equal(section.groupList[1].blockList[1].connection, 'b');
  assert.ok(section.groupList.flatMap((group) => group.blockList).every((one) => block.WORKER_STATE_LIST.some((state) => state.id === one.state)));
  assert.equal(block.workerDoingText({ kind: 'prepare', actionName: 'Members' }), 'Members: cutting its batches');
});

test('a side none of whose workers answers says when it is asked again', () => {
  assert.deepEqual(block.workerWaitList(workerList), []);
  const down = workerList.map((one) => (one.param === 'target' ? { ...one, state: 'unhealthy', timeNextCheck: one.timeNextCheck ?? '2026-11-28T10:00:04.000+09:00' } : one));
  assert.deepEqual(block.workerWaitList(down), [{ param: 'target', timeNextCheck: '2026-11-28T10:00:04.000+09:00' }]);
});

test('every word said of a worker has its Japanese', () => {
  const said = new Set();
  const word = (text, param) => { said.add(text); return param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text; };
  const [section] = block.workerBlockMap(workerList, [], word);
  for (const group of section.groupList) for (const one of group.blockList) for (const item of one.fieldList) said.add(item.label);
  block.workerDoingText({ kind: 'prepare', actionName: 'x' }, word);
  for (const state of block.WORKER_STATE_LIST) said.add(state.label);
  const page = [
    'Workers', 'The accounts the run works through, by database: a connection works for its database once at a time, or as many times as its parameter says; a pool with each of its connections. A batch starts once it has a worker of each database it reads.',
    'No worker of {param} answers: the run waits, and asks again at {time}.', 'Not run yet: its workers are made when a run starts.', '{size} rows per batch, at most {count} batches at once',
    '{count} ({each} at once on each connection, {connections} in all)', 'Batches at once, at most', 'Longest wait to ask a worker again (seconds)', 'Workers on each connection', 'No connection reaches it yet: no worker.',
    '{count} workers: {each} at once on each of its connections ({connections}). A batch reading this database starts once one of them is free.',
  ];
  const missing = [...said, ...page].filter((text) => !(text in ja.JA));
  assert.deepEqual(missing, []);
});
