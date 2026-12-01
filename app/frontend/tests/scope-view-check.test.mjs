// Views of the migration check and of a migration order narrowed by a table scope (doc/dmt_core_scope.md#narrowing-a-view):
// which actions a plan, an execution or a report draws when the tables of its parameters are narrowed,
// the scenes of a plan narrowed (numbers kept, mappings following the actions), an order narrowed (levels
// numbered as in the whole, lookups out of the scope said, a cycle crossing the scope said whole), and
// that every new word has its Japanese.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

let server, data, scenes, order, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  data = await server.ssrLoadModule('/src/view/check-data.js');
  scenes = await server.ssrLoadModule('/src/graph/check-plan-scenes.js');
  order = await server.ssrLoadModule('/src/graph/mig-table-order-scenes.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const fill = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (found, key) => param[key] ?? found) : text);
const actionOf = (id, source, target, extra = {}) => ({ id, kind: 'row-compare', name: id, source: { param: 'source', table: source }, target: { param: 'target', table: target }, problemList: [], resolved: { columnList: [] }, ...extra });

test('an action is drawn when each of its narrowed sides has its table in the scope: one side, both, none', () => {
  const actionList = [actionOf('a1', 'lease', 'lease'), actionOf('a2', 'site', 'site2'), actionOf('a3', 'invoice', 'site2')];
  assert.equal(data.actionShownSetOf(actionList, {}), null);
  assert.equal(data.actionShownSetOf(actionList, { source: null, target: null }), null);
  // the source narrowed alone: its table decides
  assert.deepEqual([...data.actionShownSetOf(actionList, { source: new Set(['lease', 'site']) })], ['a1', 'a2']);
  // both narrowed: both tables in their scopes
  assert.deepEqual([...data.actionShownSetOf(actionList, { source: new Set(['lease', 'site', 'invoice']), target: { logicalList: ['site2'] } })], ['a2', 'a3']);
  // a scope keeping none of them: nothing drawn, not everything
  assert.deepEqual([...data.actionShownSetOf(actionList, { source: { logicalSet: new Set(['nothing']) } })], []);
  // a receipt of a report names its action under action.id
  assert.deepEqual([...data.actionShownSetOf([{ action: { id: 'r1' }, source: { param: 'source', table: 'lease' }, target: { param: 'target', table: 'x' } }], { source: new Set(['lease']) })], ['r1']);
  // the parameters the actions name, and how many of their tables a scope keeps
  const paramList = [{ id: 'migration', type: 'mig-plan' }, { id: 'target', type: 'database', database: 'd2' }, { id: 'source', type: 'database', database: 'd1' }, { id: 'spare', type: 'database', database: 'd3' }];
  assert.deepEqual(data.actionParamListOf(paramList, actionList).map((one) => one.id), ['target', 'source']);
  assert.equal(data.paramTableCountText(actionList, 'source', new Set(['lease', 'site'])), '2/3');
  assert.equal(data.paramTableCountText(actionList, 'source', null), '');
});

test('the scenes of a plan narrowed: the actions drawn keep their numbers, the mappings follow them, Find looks among them', () => {
  const map = { key: 'm1', name: 'Kinds', source: { param: 'source', choice: 'k' }, target: { param: 'target', choice: 'k2' }, optionList: [] };
  const plan = { id: 'p1', name: 'Plan', paramList: [{ id: 'source', type: 'database', database: 'd1', name: 'Legacy' }, { id: 'target', type: 'database', database: 'd2', name: 'Cloud' }],
    choiceMapList: [map, { ...map, key: 'm2', name: 'Unused' }], tableByParam: {},
    actionList: [actionOf('a1', 'lease', 'lease'), actionOf('a2', 'site', 'site'), actionOf('a3', 'invoice', 'invoice', { resolved: { columnList: [{ source: 'kind', target: 'kind', compare: 'choice', choice: { by: 'map', name: 'Kinds' } }] } })] };
  const shown = scenes.checkPlanShownOf(plan, new Set(['a3']));
  assert.deepEqual([...shown.choiceKeySet], ['m1']);
  assert.equal(scenes.checkPlanShownOf(plan, null), null);
  const provider = scenes.checkPlanProviderBuild(plan, { word: fill, shown });
  const board = provider.sceneGet('/plan').viewList.find((one) => one.id === 'board').diagram;
  const titleList = board.nodes.map((one) => one.data?.title).filter(Boolean);
  // the third action stays the third, the others are not drawn
  assert.ok(titleList.includes('3. a3'), titleList.join(' | '));
  assert.ok(!titleList.some((one) => one.startsWith('1. ') || one.startsWith('2. ')));
  assert.ok(titleList.includes('Kinds') && !titleList.includes('Unused'));
  assert.ok(board.nodes.some((one) => /1 of 3 in the scope chosen/.test(one.data?.text ?? '')));
  assert.deepEqual(provider.childListGet('/plan/actions').map((one) => one.label), ['3. a3']);
  assert.deepEqual(provider.childListGet('/plan/mappings').map((one) => one.label), ['Kinds']);
  // Find an action… looks among the actions drawn, numbered as in the whole plan
  const withAct = scenes.checkPlanProviderBuild(plan, { word: fill, shown, act: { call: async () => ({}), dialogOpen: () => {}, run: async () => {}, go: () => {}, reload: async () => {}, sceneGo: async () => {} } });
  const find = withAct.commandListGet('/plan/actions', { kind: 'canvas' }).list.find((one) => one.id === 'action-find');
  assert.deepEqual(find.start({}).search('').entryList.map((one) => one.label), ['3. a3']);
  // nothing in the scope: the board says so
  const none = scenes.checkPlanProviderBuild(plan, { word: fill, shown: scenes.checkPlanShownOf(plan, new Set()) }).sceneGet('/plan').viewList[0].diagram;
  assert.ok(none.nodes.some((one) => one.data?.title === 'None of its actions is in the scope chosen'));
});

// an order of five tables over three levels; b and c look each other up (a cycle), c looks a up, d looks b up, e looks d up
const ORDER = {
  tableList: [
    { logical: 'a', name: 'A', order: 1, group: 'g1', level: 0, isSelf: false, isInCycle: false, isIntersect: false, lookupCount: 0, lookedUpCount: 1 },
    { logical: 'b', name: 'B', order: 2, group: 'g2', level: 1, isSelf: false, isInCycle: true, isIntersect: false, lookupCount: 1, lookedUpCount: 2 },
    { logical: 'c', name: 'C', order: 3, group: 'g2', level: 1, isSelf: false, isInCycle: true, isIntersect: false, lookupCount: 2, lookedUpCount: 1 },
    { logical: 'd', name: 'D', order: 4, group: 'g3', level: 2, isSelf: false, isInCycle: false, isIntersect: false, lookupCount: 1, lookedUpCount: 1 },
    { logical: 'e', name: 'E', order: 5, group: 'g4', level: 3, isSelf: false, isInCycle: false, isIntersect: false, lookupCount: 1, lookedUpCount: 0 },
  ],
  groupList: [
    { id: 'g1', level: 0, tableList: ['a'], isCycle: false, isSelf: false, deferList: [] },
    { id: 'g2', level: 1, tableList: ['b', 'c'], isCycle: true, isSelf: false, deferList: [{ table: 'b', column: 'cid', target: 'c' }] },
    { id: 'g3', level: 2, tableList: ['d'], isCycle: false, isSelf: false, deferList: [] },
    { id: 'g4', level: 3, tableList: ['e'], isCycle: false, isSelf: false, deferList: [] },
  ],
  levelList: [{ level: 0, groupList: ['g1'], tableCount: 1 }, { level: 1, groupList: ['g2'], tableCount: 2 }, { level: 2, groupList: ['g3'], tableCount: 1 }, { level: 3, groupList: ['g4'], tableCount: 1 }],
  edgeList: [
    { source: 'c', target: 'a', columnList: [{ logical: 'aid' }], isSelf: false, isDeferred: false },
    { source: 'b', target: 'c', columnList: [{ logical: 'cid' }], isSelf: false, isDeferred: true },
    { source: 'c', target: 'b', columnList: [{ logical: 'bid' }], isSelf: false, isDeferred: false },
    { source: 'd', target: 'b', columnList: [{ logical: 'bid' }], isSelf: false, isDeferred: false },
    { source: 'e', target: 'd', columnList: [{ logical: 'did' }], isSelf: false, isDeferred: false },
  ],
  externalList: [], count: { table: 5, level: 4, cycle: 1 }, isOrdered: false,
};

test('an order narrowed: levels numbered as in the whole, lookups out of the scope said, a cycle crossing the scope said whole', () => {
  assert.equal(order.tableOrderNarrow(ORDER, null), ORDER);
  const narrowed = order.tableOrderNarrow(ORDER, new Set(['b', 'e']));
  assert.deepEqual(narrowed.tableList.map((one) => one.logical), ['b', 'e']);
  // the levels of no table of the scope are not drawn; the others keep their numbers
  assert.deepEqual(narrowed.levelList.map((one) => [one.level, one.tableCount]), [[1, 1], [3, 1]]);
  assert.deepEqual(narrowed.narrow, { tableCount: 2, tableTotal: 5 });
  // b looks c up and is looked up by c and d, all out of the scope; e looks d up
  const b = narrowed.tableList.find((one) => one.logical === 'b');
  assert.deepEqual(b.outsideLookupList.map((one) => one.logical), ['c']);
  assert.deepEqual(b.outsideLookedUpByList.map((one) => one.logical).sort(), ['c', 'd']);
  assert.deepEqual(narrowed.edgeList, []);
  // the cycle keeps its table out of the scope
  const cycle = narrowed.groupList.find((one) => one.isCycle);
  assert.deepEqual([cycle.tableList, cycle.tableListWhole, cycle.outsideList.map((one) => one.logical)], [['b'], ['b', 'c'], ['c']]);
  const provider = order.tableOrderProviderBuild(narrowed, { word: fill });
  const board = provider.sceneGet('/order').viewList[0].diagram;
  const textOf = (node) => `${node.data?.title ?? ''} ${node.data?.text ?? ''}`;
  assert.ok(board.nodes.some((one) => textOf(one).includes('Level 2')) && board.nodes.some((one) => textOf(one).includes('Level 4')));
  assert.ok(!board.nodes.some((one) => textOf(one).includes('Level 1 ')));
  assert.ok(board.nodes.some((one) => textOf(one).includes('Cycle of 2 tables, 1 of them outside the scope')));
  assert.ok(board.nodes.some((one) => textOf(one).includes('looks up 1 outside the scope') && textOf(one).includes('looked up by 2 outside the scope')));
  // the scene of the cycle draws it whole, the table out of the scope as outside, with the lookups between them
  const cycleScene = provider.sceneGet('/order/cycle-g2').diagram;
  assert.deepEqual(cycleScene.nodes.map((one) => [one.id, one.data.tone]), [['table:b', 'amber'], ['table:c', 'slate']]);
  assert.ok(cycleScene.nodes[1].data.text.includes('outside the scope'));
  assert.equal(cycleScene.connections.length, 2);
  // a scope keeping none of its tables: the scene says so
  const none = order.tableOrderProviderBuild(order.tableOrderNarrow(ORDER, new Set(['x'])), { word: fill }).sceneGet('/order').diagram;
  assert.ok(none.nodes.some((one) => (one.data?.title ?? '') === 'Nothing in the scope chosen'));
});

test('every word of the narrowed views of the check and of an order has its Japanese', () => {
  const wordList = ['Tables of {param}', '{count} of {total} in the scope chosen, run in this order', 'None of its actions is in the scope chosen', '{count} of {total}: those the actions drawn go through',
    '{count} of {total} actions shown: those whose tables are in the scopes chosen. The figures at the top are of the whole execution.',
    'None of its {total} actions has its tables in the scopes chosen. The figures at the top are of the whole execution.',
    'looks up {count} outside the scope', 'looked up by {count} outside the scope', 'Cycle of {count} tables, {outside} of them outside the scope', 'outside the scope',
    'Nothing in the scope chosen', 'None of its {total} tables is in the scope chosen', 'Tables'];
  assert.deepEqual(wordList.filter((text) => !(text in ja.JA)), []);
});
