import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// What the pages of the scopes compute (scope/scope-data.js), what the pages show of a suggestion
// (suggest/suggest-data.js), the names a tick list shows (components/name-match.js), the block
// board standing its blocks in given columns and in a grid (graph/block-board.js), and the scenes of
// a migration order of tables (graph/mig-table-order-scenes.js)
let server, scope, suggest, tick, board, order, resource, ja, file;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  scope = await server.ssrLoadModule('/src/scope/scope-data.js');
  suggest = await server.ssrLoadModule('/src/suggest/suggest-data.js');
  tick = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/name-match.js');
  board = await server.ssrLoadModule('/src/graph/block-board.js');
  order = await server.ssrLoadModule('/src/graph/mig-table-order-scenes.js');
  resource = await server.ssrLoadModule('/src/resource.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
  file = await server.ssrLoadModule('/src/file/file-kind.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

// ---------- scopes

test('names typed or pasted are read as items: a logical name, a display name, or both on a line', () => {
  const { itemList, lineCount } = scope.scopeItemListParse('new_member\n会員情報\n\nnew_area\tエリア\n取引先企業, account\nnew_member\nNew Member\n  new_unit  ');
  assert.deepEqual(itemList, [{ logical: 'new_member' }, { name: '会員情報' }, { logical: 'new_area', name: 'エリア' }, { logical: 'account', name: '取引先企業' }, { name: 'New Member' }, { logical: 'new_unit' }]);
  assert.equal(lineCount, 7);
  assert.deepEqual(scope.scopeItemListParse('').itemList, []);
  assert.equal(scope.scopeItemText({ logical: 'new_a', name: 'A' }), 'A · new_a');
});

test('a path of a scope names its holder: a database, or a check plan', () => {
  assert.deepEqual(scope.scopePathRead('/database/db1/scope/s1'), { holder: 'db1', id: 's1', holderPath: '/database/db1' });
  assert.deepEqual(scope.scopePathRead('/check/plan/p1/scope/s2'), { holder: 'p1', id: 's2', holderPath: '/check/plan/p1' });
  assert.equal(scope.scopePathRead('/database/db1/canvas/c1'), null);
  assert.equal(scope.scopePathOf('/check/plan/p1', 's2'), '/check/plan/p1/scope/s2');
  // both are renamed by their path, as the canvases and the orders of a database are
  for (const path of ['/database/db1/scope/s1', '/database/db1/order/o1', '/check/plan/p1/scope/s2', '/database/db1/canvas/c1', '/check/plan/p1']) assert.equal(resource.pathIsRenamable(path), true, path);
  for (const path of ['/database/db1/scope', '/check/plan/p1/scope', '/check/exec/e1/report', '/api/webapi']) assert.equal(resource.pathIsRenamable(path), false, path);
  assert.ok(resource.KIND.scope && resource.KIND['table-order']);
});

test('a scope is named with its groups as a text, and chosen by a field', () => {
  assert.equal(scope.scopeRefText('Members'), 'Members');
  assert.equal(scope.scopeRefText('Members', ['Masters']), 'Members:Masters');
  assert.equal(scope.scopeRefText('Members', ['Masters', 'Ledgers']), 'Members:{Masters,Ledgers}');
  const one = { id: 's1', name: 'Members', type: 'table', itemCount: 5, groupList: [{ id: 'g1', name: 'Masters', itemCount: 2 }, { id: 'g2', name: 'Ledgers', itemCount: 3 }] };
  assert.deepEqual(scope.scopeGroupNameList(one, ['g2', 'g1', 'gone']), ['Masters', 'Ledgers']);
  const holderList = [{ holder: 'db1', label: 'Legacy', scopeList: [one, { id: 's3', name: 'Choices', type: 'choice', itemCount: 4, groupList: [] }] }, { holder: 'p1', label: 'this plan', scopeList: [{ id: 's2', name: 'Mine', type: 'table', itemCount: 1 }] }];
  // the scopes of the kind asked for, of each holder; for option sets, those the tables of concern use first
  assert.deepEqual(scope.scopeOptionListBuild({ type: 'table', holderList }).map((option) => option.value), ['scope:db1:s1', 'scope:p1:s2']);
  assert.equal(scope.scopeOptionListBuild({ type: 'table', holderList })[0].label, 'Members (5) · of Legacy');
  assert.deepEqual(scope.scopeOptionListBuild({ type: 'choice', holderList, isDerivedOffered: true }).map((option) => option.value), ['tables:both', 'tables:local', 'tables:global', 'scope:db1:s3']);
  // a reference as the value of the field, and back; the scope it names among those offered
  for (const ref of [null, { from: 'tables', kind: 'local' }, { holder: 'db1', scope: 's1' }]) assert.deepEqual(scope.scopeRefOfKey(scope.scopeRefKeyOf(ref)), ref);
  assert.equal(scope.scopeOfRef({ holder: 'p1', scope: 's2' }, holderList).label, 'this plan');
  assert.equal(scope.scopeOfRef({ holder: 'db1', scope: 'gone' }, holderList), null);
});

test('the name of a group is its own in its scope, never "all", without the marks of a reference', () => {
  const groupList = [{ id: 'g1', name: 'Masters' }];
  assert.equal(scope.groupNameProblem('Ledgers', groupList), '');
  assert.equal(scope.groupNameProblem('masters', groupList, 'g1'), '');
  assert.match(scope.groupNameProblem('masters', groupList), /already/);
  assert.match(scope.groupNameProblem('a:b', groupList), /none of/);
  assert.match(scope.groupNameProblem('{a,b}', groupList), /none of/);
  assert.match(scope.groupNameProblem('All', groupList), /whole scope/);
  assert.match(scope.groupNameProblem('  ', groupList), /has a name/);
});

test('what is of concern of a parameter is said in a few words', () => {
  const concern = { tableCount: 12, tableTotal: 340, choiceCount: 8, choiceTotal: 120, tableScope: { name: 'Members', text: 'Members:{Masters,Ledgers}', holderName: 'Legacy' }, choiceScope: { from: 'tables', kind: 'both' } };
  assert.equal(scope.concernCountText(concern, 'table'), '12 of 340 tables');
  assert.equal(scope.concernCountText(concern, 'choice'), '8 of 120 option sets');
  assert.equal(scope.concernCountText({ tableCount: 340, tableTotal: 340 }, 'table'), 'every table read (340)');
  assert.equal(scope.concernScopeText(concern.tableScope), 'the scope Members:{Masters,Ledgers} of Legacy');
  assert.equal(scope.concernScopeText(concern.choiceScope), 'those its tables of concern use: local and global');
  assert.equal(scope.concernScopeText({ scope: 'x', isMissing: true }), 'a scope that is gone');
  assert.equal(scope.scopeOriginText({ derive: { scope: 's1', kind: 'global' } }, undefined, () => 'Members'), 'derived from Members: global only');
  assert.equal(scope.scopeOriginText({ from: { holder: 'db1', scope: 's1' } }), 'imported');
});

test('an entry of a reading is a row of a tick list, narrowed by what it is', () => {
  const custom = scope.scopeEntryItemOf('table', { logical: 'new_a', name: 'A', isCustom: true, isRead: true, columnCount: 9 });
  assert.deepEqual([custom.id, custom.name, custom.sub, custom.note], ['new_a', 'A', 'new_a', 'custom · 9 columns']);
  const intersect = scope.scopeEntryItemOf('table', { logical: 'new_a_b', name: '', isIntersect: true, isRead: false });
  assert.equal(intersect.note, 'N:N · columns not read yet');
  const filterBy = Object.fromEntries(scope.SCOPE_FILTER_LIST.table.map((one) => [one.id, one]));
  assert.deepEqual([filterBy.custom.test(custom), filterBy.intersect.test(custom), filterBy.intersect.test(intersect), filterBy.read.test(intersect)], [true, false, true, false]);
  assert.equal(scope.scopeEntryItemOf('choice', { logical: 'new_kind', name: '種別', isGlobal: true, optionCount: 3 }).note, 'global · 3 options');
  // what a search and a filter leave of the rows: both names are searched
  const itemList = [custom, intersect, scope.scopeEntryItemOf('table', { logical: 'account', name: '取引先企業', isRead: true, columnCount: 17 })];
  assert.deepEqual(tick.nameTickShownList(itemList, 'new', null).map((one) => one.id), ['new_a', 'new_a_b']);
  assert.deepEqual(tick.nameTickShownList(itemList, '取引', null).map((one) => one.id), ['account']);
  assert.deepEqual(tick.nameTickShownList(itemList, '', filterBy.custom).map((one) => one.id), ['new_a']);
  // the options of a select searched where it opens: every word typed, in their label (or in searchText when the label is no text)
  const optionList = [{ value: 'new_name', label: 'new_name · 建物名 · Text' }, { value: 'new_siteid', label: 'new_siteid · 拠点 · Lookup' }, { value: 0, label: { node: true }, searchText: 'Active 有効' }, { value: 'x' }];
  assert.equal(tick.optionShownList(optionList, '  '), optionList);
  assert.deepEqual(tick.optionShownList(optionList, 'NEW text').map((one) => one.value), ['new_name']);
  assert.deepEqual(tick.optionShownList(optionList, '拠点').map((one) => one.value), ['new_siteid']);
  assert.deepEqual(tick.optionShownList(optionList, '有効').map((one) => one.value), [0]);
  assert.deepEqual(tick.optionShownList(optionList, 'x').map((one) => one.value), ['new_name', 'x']);
  assert.ok(tick.SELECT_SEARCH_FROM > 1);
});

// ---------- suggestions

test('a likeliness is a percent in a color, and the pairs suggested start as a person would keep them', () => {
  assert.deepEqual([0.994, 0.7, 0, 2].map(suggest.scorePercentOf), [99, 70, 0, 100]);
  assert.deepEqual([0.95, 0.75, 0.55, 0.2].map(suggest.scoreColorOf), ['success', 'info', 'warning', 'default']);
  assert.equal(suggest.reasonTextOf(['the same display name', '86% of the columns in common']), 'the same display name · 86% of the columns in common');
  const pairList = [
    { source: { logical: 'new_a', name: 'A' }, target: { logical: 'cr1_a', name: 'A' }, score: 0.95, reasonList: ['x'], candidateList: [{ logical: 'cr1_a', name: 'A', score: 0.95, reasonList: ['x'] }, { logical: 'cr1_b', name: 'B', score: 0.4, reasonList: ['y'] }] },
    { source: { logical: 'new_used', name: '' }, target: { logical: 'cr1_used', name: '' }, score: 1, reasonList: [], candidateList: [] },
    { source: { logical: 'new_none', name: '' }, target: null, score: 0, reasonList: [], candidateList: [] },
  ];
  // a pair with a likely target is ticked, but one whose source table is checked already
  const value = suggest.pairValueStart(pairList, new Set(['new_used']));
  assert.deepEqual(value, { new_a: { isOn: true, target: 'cr1_a' }, new_used: { isOn: false, target: 'cr1_used' }, new_none: { isOn: false, target: '' } });
  assert.deepEqual(suggest.pairChosenList(pairList, value), [{ source: 'new_a', target: 'cr1_a' }]);
  assert.deepEqual(suggest.pairChosenList(pairList, { ...value, new_none: { isOn: true, target: '' }, new_used: { isOn: true, target: 'cr1_x' } }), [{ source: 'new_a', target: 'cr1_a' }, { source: 'new_used', target: 'cr1_x' }]);
  // the targets a row offers: its candidates first, then every other table; a table chosen by hand has no score
  assert.deepEqual(suggest.pairTargetOptionList(pairList[0], [{ logical: 'cr1_b', name: 'B' }, { logical: 'cr1_c', name: 'C' }]).map((one) => [one.logical, Boolean(one.isCandidate)]), [['cr1_a', true], ['cr1_b', true], ['cr1_c', false]]);
  assert.deepEqual(suggest.pairChosenInfo(pairList[0], 'cr1_b'), { score: 0.4, reasonList: ['y'] });
  assert.deepEqual(suggest.pairChosenInfo(pairList[0], 'cr1_c'), { score: null, reasonList: [] });
  assert.equal(suggest.pairChosenInfo(pairList[0], ''), null);
});

test('the columns of a target are offered the likeliest first, each saying how likely', () => {
  const columnList = [{ logical: 'a' }, { logical: 'b' }, { logical: 'c' }];
  const optionList = suggest.columnOptionListRanked(columnList, [{ logical: 'c', score: 0.92 }, { logical: 'gone', score: 0.9 }, { logical: 'a', score: 0.3 }], (column) => column.logical.toUpperCase());
  assert.deepEqual(optionList.map((one) => [one.value, one.label]), [['c', 'C · likely: 92%'], ['a', 'A'], ['b', 'B']]);
  assert.deepEqual(suggest.columnOptionListRanked(columnList, [], (column) => column.logical).map((one) => one.value), ['a', 'b', 'c']);
});

// ---------- the block board, and the scenes of a migration order

const blockOf = (id, rowCount, more = {}) => ({ id, tone: 'blue', head: { data: { title: id }, link: '' }, rowMax: Infinity, rowList: Array.from({ length: rowCount }, (_, index) => ({ id: `${id}:${index}`, data: { title: `${id} ${index}` } })), ...more });
const blockAt = (diagram, id) => diagram.nodes.find((node) => node.id === `block:${id}`).position;

test('a block board stands its blocks in the columns they say, or row after row in a grid', () => {
  // given columns: each where it says, without lines too
  const columned = board.blockBoardBuild({ blockList: [blockOf('a', 2, { column: 0 }), blockOf('b', 5, { column: 1 }), blockOf('c', 1, { column: 2 })], isLineShown: false });
  assert.ok(blockAt(columned, 'a').x < blockAt(columned, 'b').x && blockAt(columned, 'b').x < blockAt(columned, 'c').x);
  assert.equal(blockAt(columned, 'a').y, blockAt(columned, 'c').y);
  // a grid of two columns: the third block starts the second row, under the tallest of the first; its rows move with it
  const grid = board.blockBoardBuild({ blockList: [blockOf('a', 2), blockOf('b', 6), blockOf('c', 1)], isLineShown: false, gridColumnCount: 2 });
  assert.equal(blockAt(grid, 'a').y, blockAt(grid, 'b').y);
  assert.equal(blockAt(grid, 'c').x, blockAt(grid, 'a').x);
  const tall = grid.nodes.find((node) => node.id === 'block:b');
  assert.equal(blockAt(grid, 'c').y, tall.position.y + tall.size.height + board.BLOCK_GAP);
  const row = grid.nodes.find((node) => node.id === 'c:0');
  assert.ok(row.position.y > blockAt(grid, 'c').y && row.position.x > blockAt(grid, 'c').x);
  assert.equal(grid.connections.length, 0);
});

const ORDER = {
  tableList: [
    { logical: 'new_a', name: 'A', order: 1, group: 'g1', level: 0, isSelf: true, isInCycle: false }, { logical: 'new_x', name: 'X', order: 2, group: 'g2', level: 0, isInCycle: true },
    { logical: 'new_y', name: '', order: 3, group: 'g2', level: 0, isInCycle: true }, { logical: 'new_b', name: 'B', order: 4, group: 'g3', level: 1, isInCycle: false },
  ],
  groupList: [
    { id: 'g1', index: 0, level: 0, tableList: ['new_a'], isCycle: false, isSelf: true, deferList: [{ table: 'new_a', column: 'new_parent', target: 'new_a' }] },
    { id: 'g2', index: 1, level: 0, tableList: ['new_x', 'new_y'], isCycle: true, isSelf: false, deferList: [{ table: 'new_x', column: 'new_y', columnName: 'Y', target: 'new_y' }] },
    { id: 'g3', index: 2, level: 1, tableList: ['new_b'], isCycle: false, isSelf: false, deferList: [] },
  ],
  levelList: [{ level: 0, groupList: ['g1', 'g2'], tableCount: 3 }, { level: 1, groupList: ['g3'], tableCount: 1 }],
  edgeList: [
    { source: 'new_a', target: 'new_a', columnList: [{ logical: 'new_parent', name: '' }], isSelf: true, isInGroup: true, isDeferred: true },
    { source: 'new_x', target: 'new_y', columnList: [{ logical: 'new_y', name: 'Y' }], isSelf: false, isInGroup: true, isDeferred: true },
    { source: 'new_y', target: 'new_x', columnList: [{ logical: 'new_x', name: '' }], isSelf: false, isInGroup: true, isDeferred: false },
    { source: 'new_b', target: 'new_a', columnList: [{ logical: 'new_a', name: 'A' }], isSelf: false, isInGroup: false, isDeferred: false },
    { source: 'new_b', target: 'new_x', columnList: [{ logical: 'new_x', name: '' }], isSelf: false, isInGroup: false, isDeferred: false },
  ],
  externalList: [], count: { table: 4, level: 2, cycle: 1 }, isOrdered: false,
};

test('the scenes of a migration order: its levels as blocks, a cycle with its lookups', () => {
  let opened = '';
  const provider = order.tableOrderProviderBuild(ORDER, { title: 'Everything', signature: 'x', act: { tableOpen: (logical) => { opened = logical; } } });
  assert.equal(provider.root, '/order');
  const root = provider.sceneGet('/order');
  assert.deepEqual(root.viewList.map((view) => view.id), ['level', 'lookup', 'lane', 'matrix']);
  const level = root.viewList[0].diagram;
  const dataOf = (diagram, id) => diagram.nodes.find((node) => node.id === id);
  // a block per level, headed by its level; a cycle a row of its own with its tables one step in
  assert.equal(dataOf(level, 'head:level:0').data.title, 'Level 1');
  assert.match(dataOf(level, 'head:level:0').data.text, /3 tables · nothing to wait for/);
  assert.equal(dataOf(level, 'cycle:g2').data.title, 'Cycle of 2 tables');
  assert.equal(dataOf(level, 'cycle:g2').link, '/order/cycle-g2');
  assert.ok(dataOf(level, 'table:new_x').position.x > dataOf(level, 'table:new_a').position.x);
  assert.match(dataOf(level, 'table:new_a').data.text, /looks itself up/);
  assert.equal(level.connections.length, 0);
  // with lookups: a line from the table looked up to the table looking it up, between levels alone
  const lookup = root.viewList[1].diagram;
  // (a table of a cycle stands under the row of its cycle: the line ends at that row)
  assert.deepEqual(lookup.connections.map((line) => [line.source.nodeId, line.target.nodeId]).sort(), [['cycle:g2', 'table:new_b'], ['table:new_a', 'table:new_b']]);
  assert.ok(dataOf(lookup, 'block:level:0').position.x < dataOf(lookup, 'block:level:1').position.x);
  assert.deepEqual(order.tableOrderLineList(ORDER).map((line) => line.id), ['lookup:table:new_a>table:new_b', 'lookup:cycle:g2>table:new_b']);
  // a level whole, and a cycle: its tables in the order written, the lookup deferred dashed and said so
  assert.equal(provider.sceneGet('/order/level-1').label, 'Level 1');
  assert.equal(provider.sceneGet('/order/level-9'), null);
  const cycle = provider.sceneGet('/order/cycle-g2');
  assert.equal(cycle.label, 'Cycle: X, new_y');
  assert.deepEqual(cycle.diagram.nodes.map((node) => node.data.title), ['1. X', '2. new_y']);
  // its tables one under another in the order written; a lookup written with its row goes down at the left,
  // from the table looked up to the one looking it up; a deferred one up at the right, dashed
  assert.ok(cycle.diagram.nodes[0].position.y < cycle.diagram.nodes[1].position.y);
  const deferred = cycle.diagram.connections.find((line) => line.id === 'lookup:new_x>new_y');
  assert.equal(deferred.label.text, 'Y: deferred');
  assert.ok(deferred.style.strokeDasharray);
  assert.deepEqual([deferred.source, deferred.target], [{ nodeId: 'table:new_y', handleId: 'defer-out' }, { nodeId: 'table:new_x', handleId: 'defer-in' }]);
  const kept = cycle.diagram.connections.find((line) => line.id === 'lookup:new_y>new_x');
  assert.equal(kept.label.text, 'new_x');
  assert.deepEqual([kept.source, kept.target], [{ nodeId: 'table:new_x', handleId: 'kept-out' }, { nodeId: 'table:new_y', handleId: 'kept-in' }]);
  assert.deepEqual(provider.childListGet('/order').map((one) => one.path), ['/order/level-1', '/order/level-2', '/order/cycle-g2']);
  // a table opens what was read of it: the page answers
  assert.equal(provider.linkOpen('table:new_b'), true);
  assert.equal(opened, 'new_b');
  assert.equal(provider.linkOpen('/order/cycle-g2'), false);
  // lookups too many to be read are not offered as lines
  const count = order.LINE_COUNT_MAX + 1;
  const many = { tableList: [{ logical: 'root', name: '', group: 'g0', level: 0 }, ...Array.from({ length: count }, (_, index) => ({ logical: `t${index}`, name: '', group: `g${index + 1}`, level: 1 }))],
    groupList: [{ id: 'g0', level: 0, tableList: ['root'], deferList: [] }, ...Array.from({ length: count }, (_, index) => ({ id: `g${index + 1}`, level: 1, tableList: [`t${index}`], deferList: [] }))],
    levelList: [{ level: 0, groupList: ['g0'], tableCount: 1 }, { level: 1, groupList: [], tableCount: count }],
    edgeList: Array.from({ length: count }, (_, index) => ({ source: `t${index}`, target: 'root', columnList: [{ logical: 'up' }], isSelf: false })) };
  assert.deepEqual(order.tableOrderProviderBuild(many, {}).sceneGet('/order').viewList.map((view) => view.id), ['level', 'lane']);
  // the lanes stand them all the same, without the lines between levels, which would not be read
  assert.equal(order.tableOrderProviderBuild(many, {}).sceneGet('/order').viewList[1].diagram.connections.length, 0);
  // a picture of the levels, for a file, shows every table of a level: nothing in it opens the rest
  const text = (picture) => picture.itemList.flatMap((item) => (item.paragraphList ?? []).flat().map((run) => run.text)).join('\n');
  assert.match(text(order.tableOrderPictureListBuild(many)[0].picture), new RegExp(`\\bt${count - 1}\\b`));
});

test('the matrix of an order: a row and a column per table in order, a dot where one looks up another, a cycle a cross', () => {
  const node = order.tableOrderMatrixBuild(ORDER).nodes[0];
  assert.equal(node.renderer.type, 'card-matrix');
  const { rowList, columnList, cellList } = node.data;
  assert.deepEqual(rowList.map((row) => row.id), ['new_a', 'new_x', 'new_y', 'new_b']);
  assert.deepEqual(columnList.map((column) => column.id), rowList.map((row) => row.id));
  // a thick line before the first table of a level; a cycle a band of its rows and of its columns
  assert.deepEqual(rowList.map((row) => Boolean(row.isGroupStart)), [false, false, false, true]);
  assert.deepEqual([rowList[1].band, columnList[2].band, rowList[0].band], [{ id: 'g2', tone: 'amber' }, { id: 'g2', tone: 'amber' }, undefined]);
  // a lookup under the diagonal but within a cycle; a deferred one red; its columns in its title
  const cellOf = (row, column) => cellList.find((cell) => cell.row === row && cell.column === column);
  const place = Object.fromEntries(rowList.map((row, index) => [row.id, index]));
  assert.ok(cellList.filter((cell) => !['new_x', 'new_y'].includes(cell.row) || !['new_x', 'new_y'].includes(cell.column)).every((cell) => place[cell.row] >= place[cell.column]));
  assert.equal(cellOf('new_x', 'new_y').tone, 'red');
  assert.equal(cellOf('new_y', 'new_x').tone, undefined);
  assert.equal(cellOf('new_b', 'new_a').title, 'B → A: A (new_a)');
  // a table looking itself up: on the diagonal, amber, the loop of the matrix (an arrow round its dot), no sign beside it
  assert.deepEqual([cellOf('new_a', 'new_a').tone, cellOf('new_a', 'new_a').isLoop, cellOf('new_a', 'new_a').mark], ['amber', true, undefined]);
  assert.equal(node.data.isDiagonalMarked, true);
});

test('the views of an order as pictures: boxes and lines where the framework draws them', () => {
  const list = order.tableOrderPictureListBuild(ORDER);
  assert.deepEqual(list.map((one) => one.id), ['level', 'lookup', 'lane']);
  for (const { picture } of list) {
    assert.ok(picture.width > 0 && picture.height > 0);
    for (const item of picture.itemList) {
      const pointList = item.type === 'line' ? item.pointList : [[item.x, item.y], [item.x + item.width, item.y + item.height]];
      assert.ok(pointList.every(([x, y]) => x >= -1 && y >= -1 && x <= picture.width + 1 && y <= picture.height + 1), `${item.type} inside`);
    }
  }
  const lineOf = (picture) => picture.itemList.filter((item) => item.type === 'line');
  // with lookups: the two lines between levels, no arrows; the lanes: the two lookups up, the two of the cycle and the loop of a table looking itself up
  assert.deepEqual(lineOf(list[1].picture).map((line) => line.isArrow), [false, false]);
  assert.equal(lineOf(list[2].picture).length, 5);
  assert.ok(lineOf(list[2].picture).every((line) => line.isArrow && line.pointList.length >= 2));
  assert.equal(lineOf(list[2].picture).filter((line) => line.isDashed).length, 2);
  // every table by its name, the cards over the lines, the lines over the lanes
  const words = list[2].picture.itemList.flatMap((item) => (item.paragraphList ?? []).flat().map((run) => run.text));
  for (const name of ['A', 'X', 'new_y', 'B', 'Level 1', 'Cycle of 2 tables']) assert.ok(words.includes(name), name);
  const firstLine = list[2].picture.itemList.findIndex((item) => item.type === 'line');
  assert.ok(list[2].picture.itemList.slice(0, firstLine).every((item) => item.type === 'box' && item.shape === 'roundRect'));
});

test('the swimlanes of an order: a lane per level top to bottom, a cycle a group in its lane, lines up to what a table looks up', () => {
  const lane = order.tableOrderLaneBuild(ORDER);
  const nodeOf = (id) => lane.nodes.find((node) => node.id === id);
  // a lane per level, one under another, as wide as the widest; its label at its left, opening the level
  assert.ok(nodeOf('lane:0').position.y + nodeOf('lane:0').size.height < nodeOf('lane:1').position.y);
  assert.equal(nodeOf('lane:0').size.width, nodeOf('lane:1').size.width);
  assert.equal(nodeOf('lane-head:1').link, '/order/level-2');
  assert.equal(nodeOf('lane-head:0').data.text, '3 tables · nothing to wait for');
  // the tables of a level in its lane, as small labels with both names; a cycle a group around its tables
  const box = (node) => ({ left: node.position.x, top: node.position.y, right: node.position.x + node.size.width, bottom: node.position.y + node.size.height });
  const inside = (inner, outer) => inner.left >= outer.left && inner.right <= outer.right && inner.top >= outer.top && inner.bottom <= outer.bottom;
  assert.ok(inside(box(nodeOf('table:new_a')), box(nodeOf('lane:0'))) && inside(box(nodeOf('table:new_b')), box(nodeOf('lane:1'))));
  assert.ok(inside(box(nodeOf('table:new_x')), box(nodeOf('cycle:g2'))) && inside(box(nodeOf('table:new_y')), box(nodeOf('cycle:g2'))));
  assert.ok(!inside(box(nodeOf('table:new_a')), box(nodeOf('cycle:g2'))));
  assert.deepEqual([nodeOf('table:new_x').data.title, nodeOf('table:new_x').data.statList], ['X', ['new_x']]);
  assert.equal(nodeOf('cycle-head:g2').link, '/order/cycle-g2');
  // the lanes behind the cycles, the cycles behind the tables
  const index = (id) => lane.nodes.findIndex((node) => node.id === id);
  assert.ok(index('lane:1') < index('cycle:g2') && index('cycle:g2') < index('table:new_x'));
  // a line from a table to what it looks up above; the lookups within a cycle under it, the deferred one dashed; none for a table looking itself up
  const lineOf = (id) => lane.connections.find((line) => line.id === id);
  assert.deepEqual([lineOf('lookup:new_b>new_a').source, lineOf('lookup:new_b>new_a').target], [{ nodeId: 'table:new_b', handleId: 'up' }, { nodeId: 'table:new_a', handleId: 'down' }]);
  assert.ok(lineOf('loop:new_x>new_y').style.strokeDasharray);
  assert.equal(lineOf('loop:new_x>new_y').source.handleId, 'loop-out');
  // a table looking itself up: a loop under its label, out of it and back into it, dashed; its label in the look of a cycle
  const self = lineOf('self:new_a');
  assert.deepEqual([self.source, self.target], [{ nodeId: 'table:new_a', handleId: 'loop-out' }, { nodeId: 'table:new_a', handleId: 'loop-in' }]);
  assert.ok(self.style.strokeDasharray && self.route?.anchorList?.length);
  assert.deepEqual([nodeOf('table:new_a').data.icon, nodeOf('table:new_a').data.tone], ['refresh', 'amber']);
  assert.ok(!order.tableOrderLaneBuild(ORDER, { isLineShown: false }).connections.some((line) => line.id.startsWith('lookup:')));
  // every line routed between the labels: followed from its top to the bottom of what it looks up, it crosses no other table
  const cardList = lane.nodes.filter((node) => node.id.startsWith('table:') || node.id.startsWith('cycle-head:') || node.id.startsWith('lane-head:'));
  for (const line of lane.connections.filter((one) => one.id.startsWith('lookup:'))) {
    assert.ok(line.route?.anchorList?.length, `${line.id} is routed`);
    const [source, target] = [nodeOf(line.source.nodeId), nodeOf(line.target.nodeId)];
    const end = { x: target.position.x + target.size.width / 2, y: target.position.y + target.size.height };
    const pointList = [{ x: source.position.x + source.size.width / 2, y: source.position.y }, ...line.route.anchorList.map((anchor) => ({ x: end.x + anchor.x, y: end.y + anchor.y })), end];
    // never left of the labels of the lanes
    const labelRight = nodeOf('lane-head:0').position.x + nodeOf('lane-head:0').size.width;
    assert.ok(pointList.every((point) => point.x >= labelRight), `${line.id} runs left of the labels`);
    for (let index = 1; index < pointList.length; index += 1) {
      const [a, b] = [pointList[index - 1], pointList[index]];
      for (const card of cardList.filter((one) => one !== source && one !== target)) {
        const crossed = Math.max(a.x, b.x) > card.position.x + 1 && Math.min(a.x, b.x) < card.position.x + card.size.width - 1
          && Math.max(a.y, b.y) > card.position.y + 1 && Math.min(a.y, b.y) < card.position.y + card.size.height - 1;
        assert.ok(!crossed, `${line.id} crosses ${card.id}`);
      }
    }
  }
});

test('the swimlanes stand the tables in slots: a cycle its head and its tables, a cycle of many rows a row of its own', () => {
  const place = (groupList) => order.laneSlotPlace(groupList).placeList.map((one) => [one.group.id, one.row, one.slot]);
  const table = (id) => ({ id, tableList: [id] });
  const cycle = (id, count) => ({ id, isCycle: true, tableList: Array.from({ length: count }, (_, index) => `${id}${index}`) });
  // a row is LANE_ROW_MAX slots; a cycle of two its head and two slots, beside the tables while it fits
  assert.equal(order.LANE_ROW_MAX, 6);
  assert.deepEqual(place([table('a'), table('b'), cycle('c', 2), table('d'), table('e')]), [['a', 0, 0], ['b', 0, 1], ['c', 0, 2], ['d', 0, 5], ['e', 1, 0]]);
  // a cycle of six: two rows of its own, the table after it on the next row
  assert.deepEqual(place([table('a'), cycle('c', 6), table('d')]), [['a', 0, 0], ['c', 1, 0], ['d', 3, 0]]);
  assert.equal(order.laneSlotPlace([table('a'), cycle('c', 6), table('d')]).rowCount, 4);
});

// ---------- the words

test('every word of the scopes, the suggestions and the migration order has its Japanese', () => {
  const wordList = [
    ...Object.values(scope.SCOPE_TYPE_LABEL), ...Object.values(scope.SCOPE_COUNT_TEXT), ...Object.values(scope.SCOPE_THING_LABEL), ...Object.values(scope.SCOPE_STATE_LABEL),
    ...Object.values(scope.CHOICE_KIND_LABEL), ...Object.values(scope.SCOPE_FILTER_LIST).flat().map((one) => one.label),
    resource.KIND.scope.one, resource.KIND.scope.many, resource.KIND.scope.what, resource.KIND['table-order'].one, resource.KIND['table-order'].many, resource.KIND['table-order'].what,
    // what the backend words: why a pair is likely, what uses a scope, the setting of the columns left out
    'the same logical name', 'the same logical name but for its prefix', 'the same display name', 'display names alike', 'logical names alike', 'lookups to the same table',
    'derived from it', 'Columns left out when columns are matched', 'Plan the migration order of the tables', 'Computed from', 'Lookups deferred', 'Tables looking themselves up',
    'Level {number}', 'Cycle of {count} tables', '{count} of {total} tables', 'Swimlanes', 'Matrix', 'Matrix of the lookups', 'deferred', 'Export: migration order as Excel', 'Download the migration order', 'Export as Excel…', 'every table read ({count})', 'A group has a name.', 'A name holds none of : { } ,',
  ];
  const missing = [...new Set(wordList)].filter((text) => !(text in ja.JA));
  assert.deepEqual(missing, []);
  // and the texts the backend words with a number in them
  const patternList = ja.JA_PATTERN_LIST.map(([pattern]) => pattern);
  for (const text of ['36 tables in 10 levels, 2 cycles', '3 tables in 1 level', '36 tables · 2 cycles', '19 option sets', '86% of the columns in common', 'types differ: String, DateTime', 'tables of concern of source',
    'the scope Members:Core is empty: nothing is of concern', 'none of the option sets of the scope Status sets was read: nothing is of concern', 'its tables of concern: Members has no scope s9 (any more)']) {
    assert.ok(patternList.some((pattern) => pattern.test(text)), text);
  }
});

test('a scope is a file of its own: its page exports it, never its holder; where a file it came from is said', () => {
  // the kinds as file/kind/list answers them: a scope held under a database or a plan, by a part of its path
  const kindList = [
    { kind: 'database', label: 'Database', pathPrefix: '/database/', container: 'zip' },
    { kind: 'check-plan', label: 'Migration check plan', pathPrefix: '/check/plan/', container: 'yaml' },
    { kind: 'scope', label: 'Scope', pathPrefix: null, container: 'yaml', heldUnder: '.scope.', pathPart: '/scope/', holderKindList: ['database', 'check-plan', 'mig-plan'] },
  ];
  assert.deepEqual(['kind', 'key', 'path', 'holder'].map((key) => file.kindOfPathIn('/database/d1/scope/s9', kindList)[key]), ['scope', 'd1.scope.s9', '/database/d1/scope/s9', 'd1']);
  assert.equal(file.kindOfPathIn('/check/plan/p1/scope/s2/item', kindList).key, 'p1.scope.s2');
  assert.deepEqual(['kind', 'key', 'path'].map((key) => file.kindOfPathIn('/database/d1/canvas/c', kindList)[key]), ['database', 'd1', '/database/d1']);
  assert.equal(file.kindOfPathIn('/database/d1/scope', kindList).kind, 'database');
  assert.equal(file.kindOfPathIn('/connection/c1', kindList), null);
  // where it came from: a file, said with what held it where it was written; another holder, imported
  assert.equal(scope.scopeOriginText({ from: { file: 'members.yaml' } }), 'imported from members.yaml');
  assert.equal(scope.scopeOriginText({ from: { holder: 'd2', scope: 's1' } }), 'imported');
  assert.equal(scope.scopeFileOriginText({ file: 'members.yaml', holderName: 'Legacy', holderKind: 'database' }, undefined, (kind) => ({ database: 'Database' })[kind]), 'the file members.yaml, written from Legacy (Database)');
  assert.equal(scope.scopeFileOriginText({ file: 'members.yaml' }), 'the file members.yaml');
  // every word of a scope as a file, of importing one and of where it came from, in Japanese
  const said = new Set();
  const word = (text, param) => { said.add(text); return param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text; };
  scope.scopeOriginText({ from: { file: 'a.yaml' } }, word);
  scope.scopeFileOriginText({ file: 'a.yaml', holderName: 'X', holderKind: 'database' }, word, (kind) => ({ database: 'Database' })[kind]);
  scope.scopeFileOriginText({ file: 'a.yaml' }, word);
  const wordList = [...said, 'Export…', 'Choose a scope file', 'From where', 'Where does the scope come from?', 'A scope of a resource here',
    'Of a database into a migration check plan given that database, of a migration check plan into its database: copied, following nothing of it afterwards.', 'A scope file',
    'A scope written as a file (Export… of a scope), wherever it was written: copied, saying the file it came from.', 'The scope', 'Which scope?', 'Which scope file?',
    'It holds no scope: choose a scope file.', 'Choose a file first.', 'A scope written as a file, by Export… of a scope here or elsewhere. Whatever held it there, it is copied into this one.',
    'Choose another file…', 'Choose a file…', '{file} holds a {kind}, not a scope.', 'Held where it was written', 'Import this scope?',
    'A copy, saying where it came from: what becomes of what it was taken from changes nothing of it.', 'Scope', 'Of', 'Items', 'Groups', 'Tables', 'Option sets', 'Review', 'Name', 'File',
    'A scope is held by a database or a plan: a copy of it is made in the one you choose, saying the file it came from. The file is left as it is.',
    'Nothing here may hold it yet: make a database or a plan first.', 'Choose where it goes first.', 'Held by', 'Imported from',
    // what the backend says of a scope file
    'a scope is imported into what holds it: name it (holder: a database, a migration check plan, a migration plan)', 'a scope is not opened as External: import it',
    'members.yaml holds a connection, not a scope'];
  assert.deepEqual(wordList.filter((text) => !(text in ja.JA) && !ja.JA_PATTERN_LIST.some(([pattern]) => pattern.test(text))), []);
});
