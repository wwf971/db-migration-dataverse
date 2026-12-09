// Logic expressions in the app (doc/dmt_impl_logic.md): the one module of AND / OR / NOT, the row
// filter and the records two lookups refer to built on it, the drawing, the conditions said at once,
// and that every word has its Japanese.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

let server, logic, op, data, edit, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  logic = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/logic-expr.js');
  op = await server.ssrLoadModule('/src/etl/etl-op.js');
  data = await server.ssrLoadModule('/src/view/check-data.js');
  edit = await server.ssrLoadModule('/src/graph/check-plan-scene-edit.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const holds = (leaf) => leaf.v;
const T = { v: true };
const F = { v: false };

test('a logic expression: groups, their nesting, words, and the form an editor holds', () => {
  assert.equal(logic.logicEval(null, holds), true);
  assert.equal(logic.logicEval({ op: 'and', itemList: [T, F] }, holds), false);
  assert.equal(logic.logicEval({ op: 'or', itemList: [F, T] }, holds), true);
  assert.equal(logic.logicEval({ op: 'and', itemList: [T, { op: 'or', itemList: [F, { op: 'not', itemList: [F] }] }] }, holds), true);
  const node = { op: 'and', itemList: [{ n: 'a' }, { op: 'or', itemList: [{ n: 'b' }, { n: 'c' }] }, { op: 'not', itemList: [{ n: 'd' }] }] };
  assert.equal(logic.logicText(node, (leaf) => leaf.n), 'a and (b or c) and not (d)');
  assert.deepEqual(logic.logicLeafList(node).map((leaf) => leaf.n), ['a', 'b', 'c', 'd']);
  assert.deepEqual(logic.logicEditStart({ n: 'a' }), { op: 'and', itemList: [{ n: 'a' }] });
  assert.deepEqual(logic.logicEditEnd({ op: 'and', itemList: [{ n: 'a' }] }), { n: 'a' });
  assert.deepEqual(logic.logicEditEnd({ op: 'not', itemList: [{ n: 'a' }] }), { op: 'not', itemList: [{ n: 'a' }] });
  assert.equal(logic.logicEditEnd({ op: 'or', itemList: [] }), null);
  assert.equal(logic.logicProblem({ op: 'or', itemList: [{ n: 'a' }, { n: '' }] }, (leaf) => (leaf.n ? '' : 'no n')), 'no n');
});

test('NOT takes exactly one item: judged, said, checked, kept and switched to as such', () => {
  const leafText = (leaf) => leaf.n;
  assert.equal(logic.logicEval({ op: 'not', itemList: [F] }, holds), true);
  assert.equal(logic.logicEval({ op: 'not', itemList: [T] }, holds), false);
  // several are negated as a group inside it: not (a and b), not (a or b)
  assert.equal(logic.logicEval({ op: 'not', itemList: [{ op: 'and', itemList: [T, F] }] }, holds), true);
  assert.equal(logic.logicEval({ op: 'not', itemList: [{ op: 'or', itemList: [T, F] }] }, holds), false);
  // a not of several is never judged, as NOR or as NAND
  assert.throws(() => logic.logicEval({ op: 'not', itemList: [F, F] }, holds), /exactly one item/);
  assert.equal(logic.logicText({ op: 'not', itemList: [{ op: 'or', itemList: [{ n: 'a' }, { n: 'b' }] }] }, leafText), 'not (a or b)');
  assert.equal(logic.logicText({ op: 'not', itemList: [{ n: 'a' }, { n: 'b' }] }, leafText), 'not (a, b)'); // a wrong form, listed as it is
  // a not of no item or of several is a problem; of one item none
  const none = () => '';
  assert.equal(logic.logicProblem({ op: 'not', itemList: [{ n: 'a' }, { n: 'b' }] }, none), logic.LOGIC_NOT_PROBLEM);
  assert.equal(logic.logicProblem({ op: 'and', itemList: [{ n: 'a' }, { op: 'not', itemList: [] }] }, none), logic.LOGIC_NOT_PROBLEM);
  assert.equal(logic.logicProblem({ op: 'not', itemList: [{ n: 'a' }] }, none), '');
  assert.equal(logic.LOGIC_LABEL.not, 'Not');
  // kept: a not stays a not of its item, and goes when its item is nothing
  assert.deepEqual(logic.logicEditEnd({ op: 'and', itemList: [{ n: 'a' }, { op: 'not', itemList: [{ op: 'or', itemList: [] }] }] }), { n: 'a' });
  assert.deepEqual(logic.logicEditEnd({ op: 'not', itemList: [{ op: 'and', itemList: [{ n: 'a' }] }] }), { op: 'not', itemList: [{ n: 'a' }] });
  // switched to NOT: several kept in a group of the op they had, one negated as it is, nothing stays nothing
  const a = { n: 'a' };
  const b = { n: 'b' };
  assert.deepEqual(logic.logicOpSet({ op: 'and', itemList: [a, b] }, 'not'), { op: 'not', itemList: [{ op: 'and', itemList: [a, b] }] });
  assert.deepEqual(logic.logicOpSet({ op: 'or', itemList: [a, b] }, 'not'), { op: 'not', itemList: [{ op: 'or', itemList: [a, b] }] });
  assert.deepEqual(logic.logicOpSet({ op: 'and', itemList: [a] }, 'not'), { op: 'not', itemList: [a] });
  assert.deepEqual(logic.logicOpSet({ op: 'or', itemList: [] }, 'not'), { op: 'not', itemList: [] });
  // and back: its one item kept; a group of the op chosen gives its items back, so and → not → and is as it was
  assert.deepEqual(logic.logicOpSet({ op: 'not', itemList: [a] }, 'or'), { op: 'or', itemList: [a] });
  assert.deepEqual(logic.logicOpSet(logic.logicOpSet({ op: 'and', itemList: [a, b] }, 'not'), 'and'), { op: 'and', itemList: [a, b] });
  assert.deepEqual(logic.logicOpSet({ op: 'not', itemList: [{ op: 'and', itemList: [a, b] }] }, 'or'), { op: 'or', itemList: [{ op: 'and', itemList: [a, b] }] });
  assert.deepEqual(logic.logicOpSet({ op: 'and', itemList: [a, b] }, 'or'), { op: 'or', itemList: [a, b] });
  // the switch keeps what else the group says
  assert.deepEqual(logic.logicOpSet({ op: 'and', itemList: [a, b], note: 'x' }, 'not'), { op: 'not', itemList: [{ op: 'and', itemList: [a, b] }], note: 'x' });
  // drawn: its one item into its card
  const diagram = logic.logicDiagramBuild({ op: 'not', itemList: [{ op: 'and', itemList: [a, b] }] }, { leafCardOf: (leaf) => ({ title: leaf.n }) });
  const not = diagram.nodes.find((one) => one.data.title === 'NOT');
  assert.equal(diagram.connections.filter((one) => one.target.nodeId === not.id).length, 1);
});

test('an expression drawn: leaves at the left one under another, a card per group right of its items, the result at the right', () => {
  const node = { op: 'and', itemList: [{ n: 'a' }, { op: 'or', itemList: [{ n: 'b' }, { n: 'c' }] }] };
  const diagram = logic.logicDiagramBuild(node, { leafCardOf: (leaf) => ({ title: leaf.n }), result: { title: 'kept' } });
  const leafList = diagram.nodes.filter((one) => one.renderer.type === 'card-note' && one.id !== 'result');
  assert.deepEqual(leafList.map((one) => one.data.title), ['a', 'b', 'c']);
  assert.ok(leafList.every((one) => one.position.x === 0));
  assert.ok(leafList[0].position.y < leafList[1].position.y && leafList[1].position.y < leafList[2].position.y);
  const groupList = diagram.nodes.filter((one) => one.renderer.type === 'card-label');
  assert.deepEqual(groupList.map((one) => one.data.title), ['OR', 'AND']);
  const [or, and] = groupList;
  assert.ok(or.position.x < and.position.x);
  const result = diagram.nodes.find((one) => one.id === 'result');
  assert.ok(result.position.x > and.position.x);
  // every item joins its group, the top group the result
  assert.equal(diagram.connections.length, 4 + 1); // a, OR into AND; b, c into OR; AND into the result
  assert.ok(diagram.connections.some((one) => one.source.nodeId === and.id && one.target.nodeId === 'result'));
  assert.deepEqual(logic.logicDiagramBuild(null, { leafCardOf: () => ({}) }).nodes, []);
});

test('a row filter is a logic expression of conditions; conditions said at once; the records of two lookups in words', () => {
  const filter = { op: 'and', itemList: [{ column: 'statecode', op: 'eq', value: 0 }, { op: 'not', itemList: [{ column: 'name', op: 'contains', value: 'x' }] }] };
  assert.equal(op.filterText(filter), 'statecode is 0 and not (name contains "x")');
  assert.deepEqual(op.filterColumnList(filter), ['statecode', 'name']);
  assert.equal(op.filterProblem({ op: 'or', itemList: [{ column: 'a', op: 'eq' }] }), 'a condition takes a value');
  // offered where the table has the column; added to what the filter says already
  const table = { columnList: [{ logical: 'modifiedon', type: 'DateTime' }, { logical: 'name', type: 'String' }] };
  assert.deepEqual(data.filterPresetListOf(table).map((one) => one.id), ['modified-after', 'modified-before']);
  const changed = data.FILTER_PRESET_LIST.find((one) => one.id === 'modified-after');
  assert.deepEqual(data.filterPresetAdd(null, changed, '2026-11-01'), { column: 'modifiedon', op: 'gt', value: '2026-11-01' });
  assert.deepEqual(data.filterPresetAdd(filter, changed, '2026-11-01'), { op: 'and', itemList: [filter, { column: 'modifiedon', op: 'gt', value: '2026-11-01' }] });
  assert.deepEqual(data.filterPresetAdd(null, data.FILTER_PRESET_LIST.find((one) => one.id === 'active')), { column: 'statecode', op: 'eq', value: 0 });
  const match = { op: 'and', itemList: [{ source: 'new_name', target: 'new_name' }, { op: 'or', itemList: [{ source: 'new_code', target: 'cr_code' }, { source: 'new_areaid', target: 'new_areaid' }] }] };
  assert.equal(data.lookupMatchText(match), 'new_name and (new_code ＝ cr_code or new_areaid)');
  assert.equal(data.ruleText({ compare: 'lookup', lookup: { by: 'record', match: { source: 'new_name', target: 'new_name' } } }), 'The same values in the records referred to: new_name');
  assert.deepEqual(data.lookupMatchStart({ primaryName: 'new_name' }, { primaryName: 'cr_name' }), { source: 'new_name', target: 'cr_name' });
});

test('in the scenes of a plan a lookup compared by its records is kept as written, said by its columns', () => {
  const rule = { source: 'new_thirdareaid', target: 'new_thirdareaid', compare: 'lookup', lookup: { by: 'record', match: { op: 'or', itemList: [{ source: 'new_name', target: 'new_name' }, { source: 'new_code', target: 'cr_code' }] } } };
  // never one of the ways a cell chooses: a draft read back must not turn it into a lookup by id
  assert.equal(edit.ruleWayOf(rule, { choiceMapList: [] }), edit.WAY_KEPT);
  const fill = (text, param = {}) => text.replace(/\{(\w+)\}/g, (found, key) => param[key] ?? found);
  assert.match(edit.compareShortOf(rule, fill), /^records alike: new_name or new_co/); // cut to the length of a label
  assert.equal(edit.ruleWayOf({ ...rule, lookup: { by: 'id' } }, { choiceMapList: [] }), 'lookup-id');
});

test('every word of the logic expressions and of the conditions said at once has its Japanese', () => {
  const wordList = [...Object.values(logic.LOGIC_LABEL), ...Object.values(logic.LOGIC_HINT), ...Object.values(logic.LOGIC_WORD), logic.LOGIC_NOT_SENTENCE, logic.LOGIC_NOT_PROBLEM,
    'NOT takes exactly one item: add to the group inside it.', 'NOT takes exactly one item. To negate several: choose All of or Any of, add them, then choose Not again.', 'Add the one item it negates.',
    'Nothing yet: it always holds.', 'An empty group always holds.', ...data.FILTER_PRESET_LIST.map((one) => one.label), ...Object.values(data.LOOKUP_BY_LABEL), 'records alike: {columns}', 'Common conditions',
    'Rows of the source checked', 'Rows of the target checked', 'Rows of the source checked: a condition…', 'Rows of the target checked: a condition…'];
  assert.deepEqual([...new Set(wordList)].filter((text) => !(text in ja.JA)), []);
});
