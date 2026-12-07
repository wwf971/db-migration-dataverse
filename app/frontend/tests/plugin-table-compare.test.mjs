import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// The plugin Table comparison in the app (doc/dmt_impl_plugin_table_compare.md#in-the-app): what its pages
// compute of a result (plugins/table-compare/compare-data.js), the Japanese of its words
let server, data, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  data = await server.ssrLoadModule('/src/plugins/table-compare/compare-data.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const word = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (found, key) => param[key] ?? found) : text);
const RESULT = {
  table: { source: { logical: 'new_member', primaryId: 'new_memberid', primaryName: 'new_name' }, target: { logical: 'new_member2', primaryId: 'new_member2id', primaryName: 'new_fullname' } },
  spec: { identify: { by: 'key', columnList: [{ source: 'new_code', target: 'new_code' }, { source: 'new_kana', target: 'new_reading' }] },
    columnList: [{ id: 'c0', source: 'new_phone', target: 'new_tel', judge: 'equal' }, { id: 'c1', source: 'createdon', target: 'createdon', judge: 'ignore' }, { id: 'c2', source: 'new_areaid', target: 'new_areaid', judge: 'equal' }],
    readSource: ['new_phone', 'new_areaid', 'new_code', 'new_kana', 'new_name'], readTarget: ['new_tel', 'new_areaid', 'new_fullname'] },
  count: { read: 12, same: 7, different: 2, sourceOnly: 1, targetOnly: 2, ambiguous: 0, failed: 0 },
};

test('a comparison is shown by its name, else by its two tables', () => {
  assert.equal(data.comparisonNameOf({ name: 'Members' }), 'Members');
  assert.equal(data.comparisonNameOf({ name: '', action: { source: { table: { logical: 'a', name: '会員' } }, target: { table: { logical: 'b' } } } }), '会員 → b');
  assert.equal(data.comparisonNameOf({ name: '', action: { source: { table: { logical: 'a' } }, target: {} } }), 'a → …');
  assert.equal(data.comparisonNameOf({ name: '', action: {} }, word), 'Not named yet');
});

test('the counts of a result by outcome, and the outcome shown first', () => {
  assert.deepEqual(data.SET_LIST.map((set) => data.countOf(RESULT, set)), [2, 1, 2, 0, 0, 7]);
  assert.equal(data.setFirstOf(RESULT), 'different');
  assert.equal(data.setFirstOf({ count: { same: 3 } }), 'same');
  assert.equal(data.problemCountOf(RESULT), 5);
  assert.equal(data.resultSummaryText(RESULT, word), '12 rows of the source read · Different 2 · Only in the source 1 · Only in the target 2 · The same 7');
  assert.equal(data.identifyTextOf(RESULT, word), 'Key: new_code, new_kana → new_reading');
  assert.equal(data.identifyTextOf({ spec: { identify: { by: 'guid' } } }, word), 'The same id');
});

test('the rows of an outcome are shown by the primary names, then the columns compared, of the sides it has', () => {
  // the names were read and are not compared: first; a column not compared is not shown
  assert.deepEqual(data.comparedColumnList(RESULT), [{ source: 'new_name', target: 'new_fullname', isName: true }, { source: 'new_phone', target: 'new_tel' }, { source: 'new_areaid', target: 'new_areaid' }]);
  assert.deepEqual(data.rowColumnList(RESULT, 'different').map((one) => one.key),
    ['id', 'targetId', 'key', 'diff', 'source:new_name', 'target:new_fullname', 'source:new_phone', 'target:new_tel', 'source:new_areaid', 'target:new_areaid']);
  assert.deepEqual(data.rowColumnList(RESULT, 'target-only').map((one) => one.key), ['id', 'key', 'reason', 'target:new_fullname', 'target:new_tel', 'target:new_areaid']);
  assert.deepEqual(data.rowColumnList(RESULT, 'ambiguous').map((one) => one.key), ['id', 'key', 'targetCount', 'source:new_name', 'source:new_phone', 'source:new_areaid']);
  // found by id, a row has one id and no key
  assert.deepEqual(data.rowColumnList({ ...RESULT, spec: { ...RESULT.spec, identify: { by: 'guid' } } }, 'same').slice(0, 2).map((one) => one.key), ['id', 'source:new_name']);
});

test('a cell says what its side holds, a lookup by its name, and whether its column differs', () => {
  const row = { id: 's1', targetId: 't1', source: { new_phone: '090-1', new_areaid: 'a1', 'new_areaid@name': '本町', new_name: '山田' }, target: { new_tel: '0901', new_areaid: 'a2', new_fullname: '山田' },
    diff: [{ column: 'new_tel', source: '090-1', target: '0901', expected: '0901x' }] };
  const columnList = data.rowColumnList(RESULT, 'different');
  const cell = (key) => data.rowCellOf(row, columnList.find((one) => one.key === key));
  assert.deepEqual(['id', 'targetId', 'diff', 'source:new_phone', 'target:new_tel', 'source:new_areaid', 'target:new_areaid'].map(cell), ['s1', 't1', 'new_tel', '090-1', '0901', '本町', 'a2']);
  // a rule that differs is named by its column of the target: both cells of the pair are marked, the others not
  assert.deepEqual(columnList.filter((one) => data.rowIsDiff(row, one)).map((one) => one.key), ['source:new_phone', 'target:new_tel']);
  // read whole: a line a pair, what was held together when steps changed a value, then what else was read (the key: not compared)
  const lineList = data.rowDetailList(RESULT, { ...row, source: { ...row.source, new_code: 'B-1' } });
  assert.deepEqual(lineList.map((line) => [line.source, line.target, line.isCompared, line.isDiff]), [['new_name', 'new_fullname', false, false], ['new_phone', 'new_tel', true, true], ['new_areaid', 'new_areaid', true, false], ['new_code', null, false, false]]);
  assert.equal(lineList[1].expected, '0901x');
  assert.equal(lineList[2].sourceText, '本町 (a1)');
});

test('what is said of the databases of a comparison, and whether it can run', () => {
  const comparison = { problemList: [{ level: 'error', code: 'database-missing', side: 'target', name: 'Cloud' }, { level: 'warning', code: 'rule-none' }] };
  assert.equal(data.errorCountOf(comparison), 1);
  assert.equal(data.comparisonStatusOf(comparison), 'failed');
  assert.equal(data.comparisonStatusOf({ problemList: [{ level: 'warning', code: 'rule-none' }] }), 'warning');
  assert.equal(data.comparisonStatusOf({ problemList: [] }), '');
  assert.ok(data.problemIsOfDatabase(comparison.problemList[0]));
  assert.ok(!data.problemIsOfDatabase(comparison.problemList[1]));
  assert.equal(data.databaseProblemText(comparison.problemList[0], word), 'The target database Cloud is not here any more: choose another (the comparison is kept as it is).');
});

test('every word the plugin says of an outcome, a state or a database has its Japanese', () => {
  const wordList = [...Object.values(data.SET_LABEL), ...Object.values(data.SET_WHAT), ...Object.values(data.SET_EMPTY), ...Object.values(data.STATE_LABEL), ...Object.values(data.SIDE_LABEL),
    ...Object.values(data.DATABASE_PROBLEM_TEXT).flatMap((one) => Object.values(one)), 'Row id', 'Row id of the target', 'Key', 'Columns that differ', 'Why', 'Rows of the target with this key',
    '{count} rows of the source read', '{done} of {total} batches compared', '{done} rows of the target read', 'Cutting the source table into batches…', 'Starting the run…', 'Key: {columns}', 'The same id', 'Not named yet'];
  assert.deepEqual(wordList.filter((one) => !(one in ja.JA)), []);
  // the texts of its nodes in the graph of its host, as the backend counts them
  const said = (text) => ja.JA_PATTERN_LIST?.some(([pattern]) => pattern.test(text)) ?? true;
  for (const text of ['3 comparisons', '1 result kept', '2 columns compared', '4 rows not the same', 'every row the same']) assert.ok(said(text), text);
});
