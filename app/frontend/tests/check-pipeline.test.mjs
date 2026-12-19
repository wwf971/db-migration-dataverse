// A column compared through steps as the app reads, edits, says and draws it (view/check-pipeline.js,
// graph/check-pipeline-lanes.js, stepWalk of etl/etl-op.js): doc/chk_impl_pipeline.md
import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';
import { fileURLToPath } from 'node:url';

const server = await createServer({ configFile: fileURLToPath(new URL('../vite.config.mjs', import.meta.url)), server: { middlewareMode: true, ws: false }, appType: 'custom', optimizeDeps: { noDiscovery: true, include: [] } });
after(() => server.close());
const pipe = await server.ssrLoadModule('/src/view/check-pipeline.js');
const lanes = await server.ssrLoadModule('/src/graph/check-pipeline-lanes.js');
const op = await server.ssrLoadModule('/src/etl/etl-op.js');
const row = await server.ssrLoadModule('/src/view/check-row.js');
const edit = await server.ssrLoadModule('/src/graph/check-column-edit.js');

const AREA = { logical: 'area', name: 'Area', primaryName: 'name', columnList: [{ logical: 'name', name: 'Area name', type: 'String' }, { logical: 'city', name: 'City', type: 'Lookup', targetList: ['city'] }] };
const CITY = { logical: 'city', name: 'City', columnList: [{ logical: 'code', name: 'Code', type: 'Integer' }] };
const tableOf = (logical) => ({ area: AREA, city: CITY }[logical] ?? null);
const COLUMN = { source: { note: { logical: 'note', name: 'Note', type: 'String' }, size: { logical: 'size', name: 'Size', type: 'String' } }, target: { areaid: { logical: 'areaid', name: 'Area', type: 'Lookup', targetList: ['area'] }, size: { logical: 'size', name: 'Size', type: 'Integer' } } };
const columnOf = (side, logical) => COLUMN[side][logical] ?? null;
const AREA_NAME = { op: 'lookup', column: 'name' };
const one = { source: 'note', target: 'areaid', compare: 'pipeline', stepList: [{ op: 'trim' }], targetStepList: [AREA_NAME] };
const size = { source: 'size', target: 'size' };

test('a value on its way through its steps: the column it still is, the record a lookup refers to, and the one that refers to', () => {
  const walk = op.stepWalk([{ op: 'lookup', column: 'city' }, { op: 'null-if-empty' }, { op: 'lookup', column: 'code' }, { op: 'string' }], COLUMN.target.areaid, tableOf);
  assert.deepEqual(walk.map((at) => [at.typeClass, at.column?.logical ?? null, at.table?.name]), [['id', 'areaid', undefined], ['id', 'city', 'Area'], ['id', 'city', undefined], ['number', 'code', 'City'], ['text', null, undefined]]);
  // a table not known here: what the compiled step says of it
  assert.deepEqual(op.stepWalk([{ op: 'lookup', column: 'x', columnName: 'X', table: 't', tableName: 'T' }], null)[1], { typeClass: '', column: { logical: 'x', name: 'X' }, table: { logical: 't', name: 'T' } });
  // the steps of a comparison are offered to a comparison alone
  const idList = (option) => op.etlOpGroupList('id', option).flatMap((group) => group.opList.map((each) => each.id));
  assert.ok(idList({ isComparison: true }).includes('lookup') && !idList().includes('lookup') && !idList().includes('option-label'));
});

test('a rule is written as short as it says the same: one comparison of its own columns without an expression', () => {
  assert.deepEqual(pipe.pipelineTreeOf(one), { source: 'note', stepList: [{ op: 'trim' }], target: 'areaid', targetStepList: [AREA_NAME] });
  assert.deepEqual(pipe.pipelineRuleOf(one, pipe.pipelineTreeOf(one)), one);
  const both = { op: 'or', itemList: [pipe.pipelineTreeOf(one), { ...size, test: 'same', as: 'number', stepList: [] }] };
  const made = pipe.pipelineRuleOf({ ...one, note: 'n' }, both);
  assert.deepEqual(made, { source: 'note', target: 'areaid', compare: 'pipeline', note: 'n', match: { op: 'or', itemList: [pipe.pipelineTreeOf(one), { source: 'size', as: 'number', target: 'size' }] } });
  // back to one: flat again; one of other columns keeps its expression; a not of one is an expression too
  assert.deepEqual(pipe.pipelineRuleOf(made, { op: 'or', itemList: [both.itemList[0]] }), { ...one, note: 'n' });
  assert.deepEqual(pipe.pipelineRuleOf(made, { op: 'or', itemList: [size] }).match, size);
  assert.equal(pipe.pipelineRuleOf(made, { op: 'not', itemList: [both.itemList[0]] }).match.op, 'not');
  // the column of the target changed: the comparisons held against it go with it, the others stay
  assert.deepEqual(pipe.pipelineTargetSet(made, 'other').match.itemList.map((leaf) => leaf.target), ['other', 'size']);
  assert.deepEqual([pipe.pipelineIsPlain({ stepList: [{ op: 'trim' }] }), pipe.pipelineIsPlain(one), pipe.pipelineIsPlain({ as: 'number' }), pipe.pipelineIsPlain({ test: 'contains' })], [true, false, false, false]);
  assert.equal(pipe.pipelineProblem(made), '');
  assert.equal(pipe.pipelineProblem({ ...one, targetStepList: [{ op: 'lookup' }] }), 'A step lacks a value.');
  assert.equal(pipe.pipelineProblem({ compare: 'pipeline', target: 'size', stepList: [{ op: 'trim' }] }), 'A constant starts with its value: a step Constant.');
});

test('two types are read as what both can be, as the backend reads them', () => {
  for (const [a, b, said] of [['text', 'number', 'number'], ['text', 'time', 'time'], ['id', 'text', 'id'], ['choice', 'text', 'number'], ['number', 'boolean', 'boolean'], ['time', 'number', 'text'], ['', 'time', 'time'], ['', '', '']]) {
    assert.deepEqual([pipe.compareClassOf(a, b), pipe.compareClassOf(b, a)], [said, said], `${a} ${b}`);
  }
  assert.equal(pipe.comparisonClass({ typeClass: 'text' }, { typeClass: 'number' }, { test: 'contains' }), 'text');
  assert.ok(pipe.comparisonIsDoubtful({ typeClass: 'time' }, { typeClass: 'number' }) && !pipe.comparisonIsDoubtful({ typeClass: 'time' }, { typeClass: 'number' }, { as: 'text' }));
});

test('a rule and a difference in words: the kind of a difference alike whichever way a column is compared', () => {
  assert.equal(pipe.pipelineText(one), 'note → Trim spaces ＝ areaid › name');
  assert.equal(pipe.pipelineText({ ...one, sourceName: 'Note', targetName: 'Area', test: 'contains', targetStepList: [{ ...AREA_NAME, columnName: 'Area name' }] }), 'Note → Trim spaces contains Area › Area name');
  assert.equal(pipe.pipelineText({ compare: 'pipeline', match: { op: 'or', itemList: [size, { op: 'not', itemList: [size] }] } }), 'size ＝ size or not (size ＝ size)');
  const why = (diff) => pipe.diffWhyText(diff);
  assert.deepEqual([why({ source: 'a', target: 'b' }), why({ source: 'a', target: null }), why({ source: ' ', expected: '', target: 'b' }), why({ part: 'name', source: 'a', target: 'b' }), why({ part: 'record', source: 'x', target: 'y' }), why({ part: 'record', source: 'x', target: null })],
    ['The values differ', 'Empty in the target', 'Empty in the source', 'The names differ', 'The records referred to differ', 'Empty in the target']);
  assert.deepEqual([why({ why: 'source-unread', as: 'number' }), why({ why: 'target-unread', as: 'time' }), why({ why: 'not-contains' }), why({ part: 'expression' })],
    ['The source value is not a number', 'The target value is not a date or time', 'The source does not contain the target', 'Its conditions do not hold']);
});

const nodeBy = (diagram) => Object.fromEntries(diagram.nodes.map((node) => [node.id, node]));
test('a rule drawn: a lane a comparison, the record a lookup refers to a card, the tests joined into one of two answers', () => {
  const tree = { op: 'or', itemList: [pipe.pipelineTreeOf(one), size] };
  const diagram = lanes.pipelineLanesBuild({ tree, columnOf, tableOf: (side, logical) => tableOf(logical), tableNameOf: (side) => side });
  const by = nodeBy(diagram);
  assert.deepEqual([by['target:step:0:0'].data.title, by['target:step:0:0'].data.text], ['Area name', 'Area · name']);
  // the two lanes one under the other, the test of each between its two rows, the group between the tests
  assert.ok(by['source:column:0'].position.y < by['target:column:0'].position.y && by['target:column:0'].position.y < by['source:column:1'].position.y);
  assert.ok(by['logic:n1'].position.y < by['logic:n0'].position.y && by['logic:n0'].position.y < by['logic:n2'].position.y);
  assert.deepEqual([by['logic:result'].data.title, by['logic:otherwise'].data.title], ['Same', 'Different']);
  assert.deepEqual(diagram.connections.filter((line) => line.label).map((line) => line.label.text), ['Yes', 'No']);
  // a text against a number: both types said, and what they are read as
  assert.equal(by['logic:n2'].data.text, 'Text ＝ Number: As numbers (10 = 10.0)');
  // every line ends on a handle that is there
  for (const line of diagram.connections) for (const end of [line.source, line.target]) assert.ok(by[end.nodeId].handles.some((handle) => handle.id === end.handleId), `${line.id}`);
  // one comparison: the ids a scene always had, and what an edit knows of those of several
  assert.ok(nodeBy(lanes.pipelineLanesBuild({ tree: pipe.pipelineTreeOf(one), columnOf }))['source:step:0']);
  assert.deepEqual(edit.columnPartOf({ compare: 'pipeline' }, 'target:step:0:1'), { kind: 'step', side: 'target', index: 0, leaf: 1 });
  assert.deepEqual(edit.columnPartOf({ compare: 'pipeline' }, 'source:column:1'), { kind: 'column', side: 'source', leaf: 1 });
  const rule = pipe.pipelineRuleOf(one, tree);
  assert.deepEqual(edit.ruleStepAdd(rule, 'source', 0, { op: 'digits' }, 1).match.itemList[1], { source: 'size', stepList: [{ op: 'digits' }], target: 'size' });
  assert.deepEqual(edit.ruleStepRemove(rule, 'target', 0, 0).match.itemList[0], { source: 'note', stepList: [{ op: 'trim' }], target: 'areaid' });
});

test('a pair of rows drawn as it was judged: the value on every line, the one answer it came to', () => {
  const tree = { op: 'and', itemList: [pipe.pipelineTreeOf(one), size] };
  const trace = { isSame: false, leafList: [{ isSame: true, source: [' A ', 'A'], target: ['0f8fb83a-33f2-4975-ab2c-769f74d32106', 'A'] }, { isSame: false, source: ['x'], target: [3], why: 'source-unread' }] };
  const diagram = lanes.pipelineLanesBuild({ tree, trace, columnOf });
  const by = nodeBy(diagram);
  assert.deepEqual(diagram.connections.filter((line) => line.label).map((line) => line.label.text).sort(), ['0f8fb83a…', '3', 'A', 'A', 'x', '␣A␣'].sort());
  assert.deepEqual([by['logic:n1'].data.tone, by['logic:n2'].data.tone, by['logic:n2'].data.text, by['logic:n0'].data.tone], ['green', 'red', 'The source value is not a number', 'red']);
  assert.deepEqual([by['logic:result'].data.title, by['logic:otherwise']], ['Different', undefined]);
  // a value a step refused goes no further, and the card says so
  const refused = lanes.pipelineLanesBuild({ tree: pipe.pipelineTreeOf(one), columnOf, trace: { isSame: null, leafList: [{ isSame: null, source: ['A', 'A'], target: ['id'], reason: 'the record id is not in area', side: 'target' }] } });
  assert.equal(nodeBy(refused)['target:step:0'].data.tone, 'amber');
  assert.equal(nodeBy(refused)['logic:result'].data.title, 'Not judged');
  assert.ok(!refused.connections.some((line) => line.id.startsWith('target:step:0>')));
  // not read again: what the run recorded, the values it did not keep left out
  const whole = { source: { columnList: [] }, target: { columnList: [] }, pairList: [{ id: 'c0', source: 'note', target: 'areaid', match: { ...pipe.pipelineTreeOf(one), targetStepList: [AREA_NAME, { op: 'trim' }] } }],
    targetList: [{ id: 't', judgeBy: { c0: { state: 'differ', source: 'b', expected: 'B', target: 'id', actual: 'A', why: 'value' } } }] };
  const [pair] = row.stepPairListOf(whole);
  assert.equal(pair.name, 'note → areaid');
  const recorded = row.stepPairDiagram(whole, pair);
  assert.deepEqual(recorded.connections.map((line) => line.label?.text ?? null).filter((text) => text !== null).sort(), ['A', 'B', 'b', 'id'].sort());
  assert.equal(recorded.connections.filter((line) => line.target.nodeId !== 'logic:result').length, 5, 'every line is drawn');
});
