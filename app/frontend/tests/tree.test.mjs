import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// The general tree of the app (components/TreeView.jsx): the rows it draws from the things it is
// given, what a search leaves of them; and the room the side panel keeps for the tree of a kind.
let server, treeRowListBuild, matchRangeList, treeFoldNewOf, treeHolderSetOf, sideDiagramBuild, ResourceGraph, SIDE_ROW_COMPACT, iconTreeFoldOf, iconTreeLayout;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  ({ treeRowListBuild, matchRangeList, treeFoldNewOf, treeHolderSetOf } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/tree-data.js'));
  ({ sideDiagramBuild, SIDE_ROW_COMPACT } = await server.ssrLoadModule('/src/graph/side-diagram.js'));
  ({ ResourceGraph } = await server.ssrLoadModule('/src/resource.js'));
  ({ iconTreeFoldOf, iconTreeLayout } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/icon-tree-data.js'));
});
after(async () => { await server?.close(); delete globalThis.document; });

const ITEM_LIST = [
  { id: 'g1', parentId: null, name: 'Checks', isFolder: true },
  { id: 'q1', parentId: 'g1', name: 'Accounts by owner' },
  { id: 'q2', parentId: 'g1', name: 'Open cases' },
  { id: 'q3', parentId: null, name: 'Owners of accounts' },
  { id: 'g2', parentId: null, name: 'Reports', isFolder: true },
  { id: 'q4', parentId: 'g2', name: 'Monthly' },
];
const said = (built) => built.rowList.map((row) => `${'  '.repeat(row.level)}${row.item.name}${row.isFolder ? (row.isOpen ? ' v' : ' >') : ''}`);

test('the rows of a tree: each thing under its folder, in the order given; a folded folder holds nothing', () => {
  assert.deepEqual(said(treeRowListBuild(ITEM_LIST, new Set())), ['Checks v', '  Accounts by owner', '  Open cases', 'Owners of accounts', 'Reports v', '  Monthly']);
  assert.deepEqual(said(treeRowListBuild(ITEM_LIST, new Set(['g1']))), ['Checks >', 'Owners of accounts', 'Reports v', '  Monthly']);
});

test('a search leaves what matches, the folders it stands in (open, whatever was folded), and what a matching folder holds', () => {
  // a folded folder opens for the match in it; what does not match is left out, a folder with no match too
  const found = treeRowListBuild(ITEM_LIST, new Set(['g1']), 'ACCOUNT');
  assert.deepEqual(said(found), ['Checks v', '  Accounts by owner', 'Owners of accounts']);
  assert.equal(found.matchCount, 2);
  assert.deepEqual(found.rowList.map((row) => row.isMatch), [false, true, true]);
  // a folder that matches is shown with what it holds, as the reader left it
  assert.deepEqual(said(treeRowListBuild(ITEM_LIST, new Set(), 'reports')), ['Reports v', '  Monthly']);
  assert.deepEqual(said(treeRowListBuild(ITEM_LIST, new Set(['g2']), 'reports')), ['Reports >']);
  assert.deepEqual(treeRowListBuild(ITEM_LIST, new Set(), 'nothing like it'), { rowList: [], matchCount: 0 });
  // where the words stand in a name, every time they do
  assert.deepEqual(matchRangeList('Accounts of accounts', 'account'), [[0, 7], [12, 19]]);
  assert.deepEqual(matchRangeList('Accounts', '  '), []);
});

test('folders that appear new start folded: against those the tree showed last, never the first time, never what holds the one shown', () => {
  // nothing kept yet (the first time, or kept by an older app): what is there is taken as it is
  assert.deepEqual(treeFoldNewOf(['g1', 'g2'], null), { foldIdList: [], knownIdList: ['g1', 'g2'] });
  // the same folders: nothing to fold, nothing to keep anew
  assert.deepEqual(treeFoldNewOf(['g1', 'g2'], ['g2', 'g1']), { foldIdList: [], knownIdList: null });
  // a new folder folds; one gone is dropped, so it is new again when it comes back
  assert.deepEqual(treeFoldNewOf(['g1', 'g3'], ['g1', 'g2']), { foldIdList: ['g3'], knownIdList: ['g1', 'g3'] });
  // drawn already since the tree was made (a thing that just came to hold something): no new folder
  assert.deepEqual(treeFoldNewOf(['g1', 'q3'], ['g1'], { seenSet: new Set(['g1', 'q3']) }), { foldIdList: [], knownIdList: ['g1', 'q3'] });
  // what holds the one shown stays open, so it stays in sight; the one shown itself folds
  const itemList = [...ITEM_LIST, { id: 'g3', parentId: 'g2', name: 'Weekly', isFolder: true }, { id: 'q5', parentId: 'g3', name: 'Mondays' }];
  const holderSet = treeHolderSetOf(new Map(itemList.map((item) => [item.id, item])), 'q5');
  assert.deepEqual([...holderSet], ['g3', 'g2']);
  assert.deepEqual(treeFoldNewOf(['g1', 'g2', 'g3'], ['g1'], { keepOpenSet: holderSet }).foldIdList, []);
  assert.deepEqual(treeFoldNewOf(['g1', 'g2', 'g3'], ['g1'], { keepOpenSet: treeHolderSetOf(new Map(itemList.map((item) => [item.id, item])), 'g3') }).foldIdList, ['g3']);
  // an icon tree keeps track of the dots too, and folds only what a fold does something to
  assert.deepEqual(treeFoldNewOf(['a', 'c'], [], { foldableIdSet: new Set(['a']) }), { foldIdList: ['a'], knownIdList: ['a', 'c'] });
});

test('the side panel keeps room for the tree of a kind under its resources, as an item with a branch and a fold; no node for what stands in it', () => {
  const graph = new ResourceGraph({ nodeList: [
    { path: '/tool', kind: 'sql2fetchxml', label: 'Tool' },
    { path: '/tool/a', parent: '/tool', kind: 'sql2fetchxml', label: 'A', isCollection: true, hasTree: true },
    { path: '/tool/a/playground', parent: '/tool/a', kind: 'playground', label: 'Playground' },
    { path: '/tool/group/g', parent: '/tool/a', kind: 'sql-group', label: 'Group', isCollection: true, isGroup: true, isTree: true, treeKey: 'group:g' },
    { path: '/tool/query/q', parent: '/tool/group/g', kind: 'sql-query', label: 'Query', isTree: true, treeKey: 'query:q' },
    { path: '/tool/b', parent: '/tool', kind: 'tsql2csharp', label: 'B', isCollection: true, hasTree: true },
    { path: '/tool/b/playground', parent: '/tool/b', kind: 'playground', label: 'Playground' },
  ] });
  const yOf = (built, id) => built.diagram.nodes.find((node) => node.id === id).position.y;
  const flat = sideDiagramBuild(graph, '/tool', 312, [], '/tool', {}, {}, '', 'icon');
  assert.deepEqual(flat.diagram.nodes.map((node) => node.id), ['/tool', '/tool/a', '/tool/a/playground', '/tool/b', '/tool/b/playground']);
  assert.deepEqual(flat.layout.slotList.map((slot) => [slot.item.id, slot.height]), [['tree:/tool/a', 0], ['tree:/tool/b', 0]]);
  // the tree of A is 90 high: what stands under it is that much lower (and a gap), the tree itself right under the playground of A
  const built = sideDiagramBuild(graph, '/tool', 312, [], '/tool', { 'tree:/tool/a': 90 }, {}, '', 'icon');
  assert.equal(yOf(built, '/tool/b') - yOf(flat, '/tool/b'), 96);
  assert.equal(yOf(built, '/tool/a/playground'), yOf(flat, '/tool/a/playground'));
  const [slotA, slotB] = built.layout.slotList;
  assert.equal(slotA.y, yOf(flat, '/tool/b'));
  assert.equal(slotA.y + 96, yOf(built, '/tool/b'));
  // what stands under a kind is a compact row
  assert.ok(slotB.y > yOf(built, '/tool/b/playground') + SIDE_ROW_COMPACT - 1);
  // a branch comes down from A to the head of its tree, and stops at the edge of its mark; its fold stands on the fork
  const branch = built.diagram.connections.find((one) => one.id === 'branch:tree:/tool/a');
  const fork = branch.route.waypoints[0];
  assert.equal(branch.target.position.y, fork.y);
  assert.ok(branch.target.position.x > fork.x && branch.target.position.x < slotA.x + 14);
  assert.deepEqual(built.layout.foldList.filter((one) => one.id.startsWith('tree:')).map((one) => [one.id, one.x, one.y]), [['tree:/tool/a', fork.x, fork.y], ['tree:/tool/b', ...Object.values(built.diagram.connections.find((one) => one.id === 'branch:tree:/tool/b').route.waypoints[0])]]);
  // going to a query moves nothing: the tree marks it
  const shown = sideDiagramBuild(graph, '/tool/query/q', 312, [], '/tool', { 'tree:/tool/a': 90 }, {}, '', 'icon');
  assert.deepEqual(shown.diagram.nodes.map((node) => [node.id, node.position.y]), built.diagram.nodes.map((node) => [node.id, node.position.y]));
  assert.equal(shown.diagram.nodes.some((node) => node.data.isFocus), false);
  // a kind with a tree folds, even with nothing but its playground; folded, it stands in for the query shown, and keeps no room
  assert.deepEqual(built.layout.foldList.filter((one) => !one.id.startsWith('tree:')).map((one) => one.isDot), [false, false]);
  const folded = sideDiagramBuild(graph, '/tool/query/q', 312, ['/tool/a'], '/tool', { 'tree:/tool/a': 90 }, {}, '', 'icon');
  assert.deepEqual(folded.layout.slotList.map((slot) => slot.item.id), ['tree:/tool/b']);
  assert.equal(folded.diagram.nodes.find((node) => node.id === '/tool/a').data.isFocus, true);
  // the tree folded on its own: its slot stays (its head), said folded
  const treeFolded = sideDiagramBuild(graph, '/tool/query/q', 312, ['tree:/tool/a'], '/tool', { 'tree:/tool/a': 28 }, {}, '', 'icon');
  assert.equal(treeFolded.layout.slotList[0].isFolded, true);
});

test('an icon tree: a compact item is lower, its mark nearer its left and never moved; what hangs under it stands as far from its line; a slot leaves the lane at the right free', () => {
  const itemList = [
    { id: 'r', parentId: null },
    { id: 'a', parentId: 'r' },
    { id: 'a1', parentId: 'a', isCompact: true },
    { id: 'a1x', parentId: 'a1', isCompact: true },
    { id: 's', parentId: 'a', isCompact: true, slot: { mark: { x: 14, y: 14, radius: 9 } } },
  ];
  const layout = iconTreeLayout(itemList, { width: 300, rightRoom: 30, focusId: 'a1' });
  const rowOf = (id) => layout.rowList.find((row) => row.item.id === id);
  assert.deepEqual([rowOf('a').height, rowOf('a1').height, rowOf('a1x').height], [36, 26, 26]);
  assert.equal(rowOf('a1').isFocus, true);
  assert.equal(rowOf('a1').focusShift, 0);
  // a step is the tree's from the middle of the parent's mark: under a compact mark (middle 9) the mark of a
  // leaf stands as far from the line coming down (indent 20 - 13) as under a full one
  assert.equal(rowOf('a1x').x - (rowOf('a1').x + 9), 20 - 13);
  const branch = layout.branchList.find((one) => one.id === 'a1x');
  assert.deepEqual(branch.from, { x: rowOf('a1').x + 9, y: rowOf('a1').y + 13 });
  assert.deepEqual(branch.to, { x: rowOf('a1x').x + 9, y: rowOf('a1x').y + 13 });
  // the head of a compact slot has its mark where a compact mark would be; the slot ends where the nodes end
  const slot = layout.slotList[0];
  assert.equal(slot.x + 14, rowOf('a1').x + 9);
  assert.equal(slot.x + slot.width, 300 - 30);
});

test('an icon tree: which items have a fold, by priority; folded items stand in for what they hold', () => {
  const itemList = [
    { id: 'r', parentId: null },
    { id: 'a', parentId: 'r', isDescendantFoldable: false },
    { id: 'a1', parentId: 'a' },
    { id: 'a1x', parentId: 'a1' },
    { id: 'a2', parentId: 'a', isFoldable: true },
    { id: 'a2x', parentId: 'a2' },
    { id: 'b', parentId: 'r' },
    { id: 'b1', parentId: 'b' },
    { id: 'c', parentId: 'r', isFoldable: true },
    { id: 'd', parentId: 'r', isFoldable: false },
    { id: 'd1', parentId: 'd' },
  ];
  const fold = iconTreeFoldOf(itemList);
  // r: a root has no fork; a: the tree says yes; a1: a says no for all under it; a2: its own yes wins;
  // b: the tree; b1, a1x, a2x: leaves; c: a leaf saying yes has a dot; d: its own no
  assert.deepEqual(Object.fromEntries(fold), { r: null, a: 'fold', a1: null, a1x: null, a2: 'fold', a2x: null, b: 'fold', b1: null, c: 'dot', d: null, d1: null });
  assert.equal(iconTreeFoldOf(itemList, false).get('b'), null);
  const layout = iconTreeLayout(itemList, { width: 300, foldedIdSet: new Set(['a2', 'b', 'd']), focusId: 'a2x' });
  assert.deepEqual(layout.rowList.map((row) => row.item.id), ['r', 'a', 'a1', 'a1x', 'a2', 'b', 'c', 'd', 'd1']);
  assert.equal(layout.shownIdOf('a2x'), 'a2');
  assert.equal(layout.shownIdOf('b1'), 'b');
  assert.deepEqual(layout.rowList.filter((row) => row.isFocus).map((row) => row.item.id), ['a2']);
  // straight branches by default; a slant ends at 45°
  for (const branch of layout.branchList) assert.equal(branch.fork.y, branch.to.y);
  const slant = iconTreeLayout(itemList, { width: 300, isSlant: true });
  for (const branch of slant.branchList) assert.equal(branch.to.x - branch.fork.x, branch.to.y - branch.fork.y);
});

// ---------- things chosen out of a tree into a list of one's own (TreePick: tree-pick-data.js)

test('a folder is ticked by what it holds, and things chosen keep their order and the names given there', async () => {
  const pick = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/tree-pick-data.js');
  assert.deepEqual(pick.leafListUnder(ITEM_LIST, 'g1').map((one) => one.id), ['q1', 'q2']);
  assert.equal(pick.tickOfFolder(ITEM_LIST, 'g1', new Set()), false);
  assert.equal(pick.tickOfFolder(ITEM_LIST, 'g1', new Set(['q1'])), 'some');
  assert.equal(pick.tickOfFolder(ITEM_LIST, 'g1', new Set(['q1', 'q2'])), true);
  // what cannot be chosen does not count; a folder holding nothing to choose has no box
  assert.equal(pick.tickOfFolder(ITEM_LIST, 'g1', new Set(['q1']), (item) => item.id !== 'q2'), true);
  assert.equal(pick.tickOfFolder(ITEM_LIST, 'g1', new Set(), () => false), null);
  // added at the end, each followed by what goes with it, taken through; one chosen already stays where it is
  const goesWith = (id) => ({ q1: ['q3'], q3: ['q2'] }[id] ?? []);
  let chosen = pick.chosenAdd([{ id: 'q2' }], ['q1'], goesWith);
  assert.deepEqual(chosen.map((one) => one.id), ['q2', 'q1', 'q3']);
  // put right before another, right after one, or last
  chosen = pick.chosenMove(chosen, 'q3', { beforeId: 'q2' });
  assert.deepEqual(chosen.map((one) => one.id), ['q3', 'q2', 'q1']);
  chosen = pick.chosenMove(chosen, 'q3', { afterId: 'q2' });
  assert.deepEqual(chosen.map((one) => one.id), ['q2', 'q3', 'q1']);
  assert.deepEqual(pick.chosenMove(chosen, 'q2', {}).map((one) => one.id), ['q3', 'q1', 'q2']);
  // a name given there; its own name again takes the name away
  chosen = pick.chosenRename(chosen, 'q3', ' Owners (sent) ', 'Owners of accounts');
  assert.deepEqual(chosen.find((one) => one.id === 'q3'), { id: 'q3', name: 'Owners (sent)' });
  assert.deepEqual(pick.chosenRename(chosen, 'q3', 'Owners of accounts', 'Owners of accounts').find((one) => one.id === 'q3'), { id: 'q3' });
  assert.deepEqual(pick.chosenRemove(chosen, ['q2', 'q1']).map((one) => one.id), ['q3']);
});

test('a thing taken out and chosen again is where it was, under the name it had', async () => {
  const { chosenAdd, chosenMove, chosenPlaceKeep, chosenRemove } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/tree-pick-data.js');
  const idOf = (list) => list.map((one) => one.id).join('');
  const all = [{ id: 'a' }, { id: 'b', name: 'B!' }, { id: 'c' }, { id: 'd' }];
  const none = () => [];
  let place = chosenPlaceKeep([], all);
  let chosen = chosenRemove(all, ['b']);
  assert.deepEqual(chosenAdd(chosen, ['b'], none, place), all);
  // the first, and two side by side put back in the other order
  assert.equal(idOf(chosenAdd(chosenRemove(all, ['a']), ['a'], none, place)), 'abcd');
  chosen = chosenAdd(chosenRemove(all, ['b', 'c']), ['c'], none, place);
  assert.equal(idOf(chosenAdd(chosen, ['b'], none, place)), 'abcd');
  // all of them at once (a folder off and on): the order made by hand is kept
  assert.deepEqual(chosenAdd([], ['d', 'c', 'b', 'a'], none, place), all);
  // moved and added meanwhile: after the one it stood after, wherever that is now; one never chosen goes last
  chosen = chosenAdd(chosenMove(chosenRemove(all, ['b']), 'a', { afterId: 'd' }), ['e'], none, place);
  place = chosenPlaceKeep(place, chosen);
  assert.equal(idOf(place), 'cdabe');
  assert.equal(idOf(chosenAdd(chosen, ['b'], none, place)), 'cdabe');
});
