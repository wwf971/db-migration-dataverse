// The resources of a project as diagrams (doc/dmt_impl_ui.md#the-resource-graph): the layer over the
// card diagram framework that fills it with data and decides the structure. The nodes are the
// generic icon nodes of the framework (card-icon), the layout an arranger's; nothing here draws.
//
//   sideDiagramBuild       the side panel (graph/side-diagram.js, doc/dmt_impl_ui_side.md)
//   overviewDiagramBuild   everything: the resources in blocks by kind, each under a head that opens
//                          the list of its kind: a block board (graph/block-board.js); with its lines,
//                          the blocks stand in the order the work goes and a line joins what uses to
//                          what it uses
//   overviewLinkedBuild    everything, by what hangs together: the resources joined by a use stand
//                          in one block, what is used at the left of what uses it and beside it,
//                          so a migration reads from its API system to its executions; the blocks
//                          stood in columns as those of the other view
// Both are drawn with their lines or without (isLineShown, the box Lines of the landing page).
//
// A node carries `link`: the path of its resource, or `action:{id}` for something to do (a new
// resource of a kind). What a click on a link does is the page's to say.
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerBlocks } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeBlocks.js';
import { diagramArrangerLanesAcross } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeLayers.js';
import { diagramLaneCountByGapGet } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeRouter.js';
import { ROW_COMPACT, ROW_COMPACT_GAP, blockBoardBuild, columnByUseGet } from './block-board.js';
import { cardDiagramNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/card-diagram-node-registry.js';
import { TEXT_ANCHOR_GAP } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CardIconData.js';
import { t } from '../i18n.js';
import { KIND, statusToneOf } from '../resource.js';

export const LINE = { stroke: '#94a3b8', strokeWidth: 1.25 };
export const LINE_RELATED = { stroke: '#94a3b8', strokeWidth: 1.25, strokeDasharray: '3 3' };
export const DEFAULTS = { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'none' } };
// the ends of the lines are not marked: a graph of things, not of handles to drag
export const handleOf = (id, direction, side, target = 'icon') => ({ id, direction, anchor: { target, side }, isMarkerHidden: true });
export const lineOf = (id, source, target, style) => ({ id, source: { nodeId: source[0], handleId: source[1] }, target: { nodeId: target[0], handleId: target[1] }, style });

// A line ends at the title of an icon node, not at the middle of its title and the line under it.
// The words of an icon node (CardIcon.css of the framework): a title line of 0.8rem × 1.25, and,
// when there is one, a line under it of 0.68rem × 1.25 after a gap of 0.05rem
const TITLE_REM = 1;
const UNDER_REM = 0.05 + 0.85;
const remPx = () => (typeof getComputedStyle === 'undefined' || typeof document === 'undefined' ? 16 : parseFloat(getComputedStyle(document.documentElement).fontSize) || 16);
// a compact node (a row of a list) has its words on one line: its title is the middle of the anchor
const isUnderOf = (data) => !data.isCompact && (Boolean(data.text) || Boolean(data.badge && data.isBadgeUnder));
// where on the anchor `text` (as high as the words) the middle of the title is
export const titleOffsetOf = (data) => (isUnderOf(data) ? TITLE_REM / 2 / (TITLE_REM + UNDER_REM) : 0.5);
// where on the anchor `text` the middle of the line under the title is (the middle of the words when there is none)
export const underOffsetOf = (data) => (isUnderOf(data) ? (TITLE_REM + UNDER_REM / 2) / (TITLE_REM + UNDER_REM) : 0.5);
// how far above the middle of the node the middle of the title is, in px
export const titleRiseOf = (data) => (isUnderOf(data) ? (UNDER_REM / 2) * remPx() : 0);
// handles on the anchor `text` take the offset of the title, from what the node finally says
export const textHandleFinish = (node) => {
  node.handles = (node.handles ?? []).map((handle) => (handle.anchor.target === 'text' ? { ...handle, anchor: { ...handle.anchor, offset: titleOffsetOf(node.data) } } : handle));
};

export function iconNodeBuild(resource, { id, width, height, text, isFocus = false, handleList = [], link, isBadgeUnder = false }) {
  const kind = KIND[resource.kind] ?? KIND.home;
  return {
    id, renderer: { type: 'card-icon' }, position: { x: 0, y: 0 }, size: { width, height }, link: link ?? resource.path,
    data: { title: t(resource.label), text: t(text ?? resource.text), badge: resource.isExample ? t('example') : resource.isExternal ? t('external') : undefined, isBadgeUnder: isBadgeUnder || undefined, icon: kind.icon, tone: kind.tone, statusTone: statusToneOf(resource.status) || undefined, isFocus },
    handles: handleList,
  };
}

// ---------- a whole project, by kind: a block board

// The view by kind of resource (doc/dmt_impl_ui.md#the-overview): a block board (graph/block-board.js,
// doc/dmt_impl_ui.md#the-block-board), a block per kind. Each is headed by its kind (its mark, its name,
// how many: a click opens the list of the kind), and lists its resources, what a resource holds one
// step in under it (a database its canvases, a pool its accounts, an execution its report), then
// "N more" past the rows a block shows, and the dashed row making one. With lines, each kind stands in
// the column of the work (the API systems and the connections first, then the databases, the pools
// and what is made of them) and a line joins the row of what is used to the row of its user. A row a
// block cuts ("N more") has no line; an account of a pool is its row under the pool.
//
//   ┌ ◉ Connections  6 ───┐    ┌ ◉ Databases  2 ──────┐    ┌ ◉ Check plans  1 ───┐
//   │ · Example Legacy  ──┼──┐ │ · Example Legacy  ───┼──┬─┼─ · Example check    │
//   │ · Example account 1 │  └─┼─ · Example Cloud  ───┼──┘ │ ＋ New check plan     │
//   │ ＋ New connection    │    │ ＋ New database      │    └──────────────────────┘
//   └─────────────────────┘    └──────────────────────┘
const ROW = 36;
const ROW_GAP = 6;
export { ROW_COMPACT };

// What the overview of a tool draws (doc/dmt_impl_ui.md#the-overview): the landing page of every tool
// working on databases is the same two views of its own graph.
//   root          the path its kinds stand under
//   kindList      the blocks of the view by kind, in the order its work goes through them
//   actionByKind  what can be made, by kind: the dashed nodes (link action:{kind})
//   kindOrder     the order of the kinds where resources of several stand together
//   themeList     the kinds a group of the other view is named after, the first found
export const OVERVIEW_BY_TOOL = {
  migration: { root: '/', kindList: ['api', 'connection', 'pool', 'database', 'mig-plan', 'mig-exec', 'mig-report', 'diagram'],
    actionByKind: { connection: 'New connection', pool: 'New pool', database: 'New database', 'mig-plan': 'New migration plan', 'mig-exec': 'New execution', diagram: 'New diagram' },
    kindOrder: ['api', 'connection', 'pool', 'database', 'mig-plan', 'mig-exec', 'mig-report', 'diagram'], themeList: ['mig-plan', 'check-plan', 'database', 'pool', 'connection'] },
  check: { root: '/check', kindList: ['api', 'connection', 'pool', 'database', 'check-plan', 'check-exec', 'check-report'],
    actionByKind: { connection: 'New connection', pool: 'New pool', database: 'New database', 'check-plan': 'New migration check plan' },
    kindOrder: ['api', 'connection', 'pool', 'database', 'check-plan', 'check-exec', 'check-report'], themeList: ['check-plan', 'mig-plan', 'database', 'pool', 'connection'] },
};

// a row of a block: what a file manager shows of a file
export function rowNodeBuild(resource, { id, width, link, text }) {
  const node = iconNodeBuild(resource, { id, width, height: ROW_COMPACT, link, text });
  node.data = { ...node.data, isCompact: true };
  return node;
}

// what a resource holds, as rows under it: its children in the graph; of a pool, the accounts it holds
function heldListOf(graph, resource) {
  if (resource.kind === 'pool') {
    return (resource.connectionList ?? []).map((id) => graph.get(`/connection/${id}`)).filter(Boolean).map((one) => ({ resource: one, id: `${resource.path}>${one.path}` }));
  }
  return graph.childListOf(resource.path).map((one) => ({ resource: one, id: one.path }));
}

// isLineShown: the lines of what uses what drawn, the blocks in the columns of the work
export function overviewDiagramBuild(graph, option = OVERVIEW_BY_TOOL.migration, { isLineShown = true } = {}) {
  const { kindList, actionByKind } = option;
  // the collection of a kind: where its resources stand, and what its head opens
  const collectionOf = (kind) => graph.nodeList.find((node) => node.isCollection && node.kind === kind)?.path ?? `/${kind}`;
  const idOf = (key) => `r:${key}`;
  const dataOf = (resource) => iconNodeBuild(resource, { id: '', width: 0, height: 0 }).data;
  const blockList = [];
  for (const kind of kindList) {
    const info = KIND[kind];
    const head = graph.get(collectionOf(kind));
    if (!info || !head) continue;
    const rowList = [];
    for (const resource of graph.childListOf(head.path).filter((one) => !one.isCollection)) {
      rowList.push({ id: idOf(resource.path), data: dataOf(resource), link: resource.path });
      for (const held of heldListOf(graph, resource)) rowList.push({ id: idOf(held.id), data: dataOf(held.resource), link: held.resource.path, level: 1 });
    }
    // the head of a block is its kind, as the head of a block of the landing page of SQL to FetchXML
    blockList.push({ id: kind, tone: info.tone, head: { data: dataOf({ ...head, label: info.many ?? info.one, kind }), link: head.path }, rowList,
      ghostList: actionByKind[kind] ? [{ id: `action:${kind}`, title: t(actionByKind[kind]), link: `action:${kind}` }] : [] });
  }
  // the lines: a use between two resources of two kinds (one of many of a kind, an account of a pool,
  // is its row under the pool); the board keeps those whose two rows it shows
  const lineList = resourceGroupBuild(graph, option.root).useList.filter((one) => !one.isMany && one.user.kind !== one.used.kind)
    .map(({ user, used }) => ({ id: `use:${used.path}>${user.path}`, source: idOf(used.path), target: idOf(user.path), style: LINE }));
  return blockBoardBuild({ blockList, lineList, isLineShown });
}

// ---------- what hangs together

// The resources joined by a use, in groups (the connected components of the graph), for whoever
// draws them: the overview by groups, the side panel by the group of the resource shown.
//   topList        the resources that stand on their own (not held by another: a canvas is held)
//   topOf(path)    the one of them a path belongs to
//   useList        [{ user, used, isMany }] between them; isMany: one of many of a kind
//   memberByRoot   the groups: a Map of lists of topList
//   groupOf(path)  the group a path belongs to ([] for the overview and for a kind)
// A resource stands on its own when nothing but collections stands between it and the root (the
// connections, the pools under them); a collection under a resource is a folder of that resource, and
// what is in it is held by it (the tables of a migration check plan, under its node Tables)
export function resourceGroupBuild(graph, root = '/') {
  const isUnderCollectionsOnly = (node) => {
    for (let parent = graph.get(node.parent); parent && parent.path !== root; parent = graph.get(parent.parent)) {
      if (!parent.isCollection) return false;
    }
    return true;
  };
  const topList = graph.nodeList.filter((node) => node.path !== root && !node.isCollection && (node.parent === root || graph.get(node.parent)?.isCollection) && isUnderCollectionsOnly(node));
  const topSet = new Set(topList);
  const topOf = (path) => { let node = graph.get(path); while (node && !topSet.has(node)) node = graph.get(node.parent); return node ?? null; };
  // source uses target: the target stands at the left
  const useList = [];
  for (const edge of graph.edgeList) {
    const user = topOf(edge.source);
    const used = topOf(edge.target);
    // one of many of a kind (the accounts of a pool) joins the group, and draws no line: its page says it
    const found = useList.find((one) => one.user === user && one.used === used);
    if (found) found.isMany = found.isMany && Boolean(edge.isMany);
    else if (user && used && user !== used) useList.push({ user, used, isMany: Boolean(edge.isMany), label: edge.label });
  }
  const groupOfNode = new Map(topList.map((node) => [node, node]));
  const find = (node) => { while (groupOfNode.get(node) !== node) node = groupOfNode.get(node); return node; };
  for (const { user, used } of useList) groupOfNode.set(find(user), find(used));
  const memberByRoot = new Map();
  for (const node of topList) memberByRoot.set(find(node), [...(memberByRoot.get(find(node)) ?? []), node]);
  const groupOf = (path) => { const top = topOf(path); return top ? memberByRoot.get(find(top)) : []; };
  return { topList, topOf, useList, memberByRoot, groupOf };
}

// ---------- a whole project, by what hangs together

// The view by what hangs together (doc/dmt_impl_ui.md#the-overview): a block per group of what is
// joined by a use (the connected components of the graph), named over it by what it is about. In a
// block, what is used stands at the left of what uses it, as near the height of its users as the
// others leave room, so the two ends of a line are close; what a resource holds stands under it as
// rows one step in (a database its canvases, an execution its report, a pool its accounts). An
// account only a pool holds (or one of the other accounts of a database) is that row alone, not a
// card of its own joined to nothing. The resources joined to nothing stand in a block of their own,
// and what can be made in another.
//   the lines   routed in their block, each in a lane of its own of the gap between two columns
//               (the arranger lanes-across of the framework); the gap as wide as its lanes
//   the blocks  of a width of whole columns, a column being as wide as a block of one column, so
//               the columns of every block line up; stood in columns as the blocks of the other
//               view (the arranger blocks), each where its columns are lowest
const LINKED_WIDTH = 226;
// what a resource holds stands under its words: one step in, the width of its mark
const HELD_INDENT = 32;
const LINKED_PAD = 18;
// between two blocks, both ways; between two columns of a block, the same once the room around
// the cards of both blocks is counted, so the columns of all the blocks line up
const LINKED_GAP = 28;
const LINKED_GAP_INNER = LINKED_GAP + LINKED_PAD * 2;
const LINKED_COLUMN = LINKED_WIDTH + LINKED_PAD * 2;
// the room of one lane of a gap, and how far from a column its outermost lanes stand (where a line turns)
const LINKED_LANE = 16;
const LINKED_LANE_MARGIN = 20;
const LINKED_ALONE_HEIGHT = 250;
// the room of the words over a block: what it is about, or "Joined to nothing yet"
const CAPTION = 22;
const LINKED_ASPECT = 1.9;

// What a group is about, in a few words over it: the names of its resources of the first kind of the
// theme list it has (its migration plans, its migration check plans), each with its kind; else of its first
// resource. themeList: OVERVIEW_BY_TOOL[tool].themeList
export function groupThemeOf(memberList, themeList = []) {
  for (const kind of themeList) {
    const found = memberList.filter((one) => one.kind === kind);
    if (found.length === 0) continue;
    const name = found.slice(0, 3).map((one) => t(one.label)).join(' · ') + (found.length > 3 ? ` · ${t('{count} more', { count: found.length - 3 })}` : '');
    return `${t(found.length === 1 ? KIND[kind]?.one ?? kind : KIND[kind]?.many ?? kind)}: ${name}`;
  }
  return t(memberList[0]?.label ?? '');
}

// The resources as groups of what is joined by a use, each a block of columns, the blocks stood in
// columns (above). isLineShown: the lines drawn, each gap as wide as its lanes; else as narrow as the
// blocks' own gap
export function overviewLinkedBuild(graph, option = OVERVIEW_BY_TOOL.migration, { isLineShown = true } = {}) {
  const { root, actionByKind: BLOCK_ACTION, kindOrder: KIND_ORDER } = option;
  const idOf = (path) => `r:${path}`;
  const { useList, memberByRoot } = resourceGroupBuild(graph, root);
  const kindRank = (node) => { const index = KIND_ORDER.indexOf(node.kind); return index < 0 ? KIND_ORDER.length : index; };
  const byKind = (a, b) => kindRank(a) - kindRank(b) || String(a.label).localeCompare(String(b.label));
  // a resource only one of many of a kind for all that use it (an account of a pool), using nothing:
  // a row under each of them, not a card of its own
  const isRowOnly = (node) => useList.some((one) => one.used === node) && useList.every((one) => (one.used === node ? one.isMany : one.user !== node));
  const rowOnlySet = new Set([...memberByRoot.values()].flat().filter(isRowOnly));
  // what a resource holds, as rows under it: its children, the accounts of a pool, and what it uses
  // as one of many that is a row alone and in no pool (another account of a database: an account of
  // a pool is said once, under the pool)
  const poolHeldSet = new Set(useList.filter((one) => one.isMany && one.user.kind === 'pool').map((one) => one.used));
  const heldOf = (node) => {
    const list = heldListOf(graph, node);
    const known = new Set(list.map((one) => one.resource));
    for (const { user, used, isMany } of useList) {
      if (user === node && isMany && rowOnlySet.has(used) && !poolHeldSet.has(used) && !known.has(used)) list.push({ resource: used, id: `${node.path}>${used.path}` });
    }
    return list;
  };
  const heightOf = (node) => { const count = heldOf(node).length; return ROW + (count ? 2 + count * (ROW_COMPACT + ROW_COMPACT_GAP) - ROW_COMPACT_GAP : 0); };
  const cardPlace = (list, node, x, y) => {
    const main = iconNodeBuild(node, { id: idOf(node.path), width: LINKED_WIDTH, height: ROW });
    main.position = { x, y };
    list.push(main);
    heldOf(node).forEach(({ resource, id }, index) => {
      const held = rowNodeBuild(resource, { id: idOf(id), width: LINKED_WIDTH - HELD_INDENT });
      held.position = { x: x + HELD_INDENT, y: y + ROW + 2 + index * (ROW_COMPACT + ROW_COMPACT_GAP) };
      list.push(held);
    });
    return main;
  };
  // a block: written one under another, the arranger stands them in columns
  const nodes = [];
  const connections = [];
  let yNext = 0;
  const blockAdd = (key, width, height, caption) => {
    const y = yNext;
    yNext += height + LINKED_GAP;
    nodes.push({ id: `group:${key}`, renderer: { type: 'color-block' }, position: { x: 0, y }, size: { width, height }, data: { tone: 'slate', itemList: [] }, handles: [] });
    nodes.push({ id: `caption:${key}`, renderer: { type: 'card-caption' }, position: { x: LINKED_PAD, y: y + LINKED_PAD - 4 }, size: { width: width - LINKED_PAD * 2, height: 16 }, data: { text: caption }, handles: [] });
    return y + LINKED_PAD + CAPTION;
  };
  // the width of a block of columns of cards: whole columns of the blocks, the room left over shared by its gaps
  const widthWhole = (width) => { const span = Math.max(1, Math.ceil((width + LINKED_GAP) / (LINKED_COLUMN + LINKED_GAP) - 0.02)); return span * LINKED_COLUMN + (span - 1) * LINKED_GAP; };
  const groupList = [...memberByRoot.values()].map((list) => list.filter((node) => !rowOnlySet.has(node))).sort((a, b) => b.length - a.length);
  const aloneList = groupList.filter((list) => list.length === 1).map((list) => list[0]).sort(byKind);
  for (const memberList of groupList.filter((list) => list.length > 1)) {
    const memberSet = new Set(memberList);
    const usedOf = (node) => useList.filter((one) => one.user === node && memberSet.has(one.used)).map((one) => one.used);
    const userOf = (node) => useList.filter((one) => one.used === node && memberSet.has(one.user)).map((one) => one.user);
    const columnBy = columnByUseGet(memberList, usedOf);
    const columnCount = Math.max(...columnBy.values()) + 1;
    // where each stands in its column: as near the middle of what it is joined to as the others leave
    // room. Three passes: by what each uses, then by what uses each (so what is used moves beside
    // its users), then by what each uses again
    const yBy = new Map();
    let heightGroup = 0;
    const middleOf = (list) => { const placed = list.filter((one) => yBy.has(one)); return placed.length ? placed.reduce((sum, one) => sum + yBy.get(one) + heightOf(one) / 2, 0) / placed.length : null; };
    const columnPlace = (column, nearOf) => {
      const want = new Map(memberList.filter((node) => columnBy.get(node) === column).map((node) => [node, middleOf(nearOf(node))]));
      const list = [...want.keys()].sort((a, b) => (want.get(a) ?? Infinity) - (want.get(b) ?? Infinity) || byKind(a, b));
      let cursor = 0;
      for (const node of list) {
        const y = Math.max(cursor, want.get(node) === null ? 0 : Math.round(want.get(node) - heightOf(node) / 2));
        yBy.set(node, y);
        cursor = y + heightOf(node) + ROW_GAP + 8;
      }
      return cursor - ROW_GAP - 8;
    };
    for (let column = 0; column < columnCount; column += 1) columnPlace(column, usedOf);
    for (let column = columnCount - 2; column >= 0; column -= 1) columnPlace(column, userOf);
    for (let column = 0; column < columnCount; column += 1) heightGroup = Math.max(heightGroup, columnPlace(column, column === 0 ? userOf : usedOf));
    // nothing stands above the top of its block
    const yTop = Math.min(...memberList.map((node) => yBy.get(node)));
    for (const node of memberList) yBy.set(node, yBy.get(node) - yTop);
    heightGroup -= yTop;
    // the lines: out of the end of the words of what is used, into the mark of its user; one of many
    // of a kind draws none (its row says it). Each gap as wide as its lanes, the block whole columns wide
    const lineUseList = isLineShown ? useList.filter((one) => !one.isMany && memberSet.has(one.user) && memberSet.has(one.used) && columnBy.get(one.used) < columnBy.get(one.user)) : [];
    const columnOfId = new Map(memberList.map((node) => [idOf(node.path), columnBy.get(node)]));
    const laneCount = diagramLaneCountByGapGet(lineUseList.map(({ user, used }) => ({ source: { side: 'right', x: 0, y: yBy.get(used) }, target: { side: 'left', x: 0, y: yBy.get(user) },
      sourceNodeId: idOf(used.path), targetNodeId: idOf(user.path), targetKey: `${idOf(user.path)}/in` })), columnOfId);
    // a line leaves after the words of its card, past the card when they fill it: its lanes stand after that
    // (and a place at each margin for a line turning before or after the others: the lane router's)
    const laneWidthOf = (count) => (count > 0 ? TEXT_ANCHOR_GAP + 2 * LINKED_LANE_MARGIN + LINKED_LANE * (count + 1) : 0);
    const gapList = Array.from({ length: columnCount }, (_, column) => (column === 0 ? 0 : Math.max(LINKED_GAP_INNER, laneWidthOf(laneCount.get(column) ?? 0))));
    const widthNatural = LINKED_PAD * 2 + columnCount * LINKED_WIDTH + gapList.reduce((sum, one) => sum + one, 0);
    const width = widthWhole(widthNatural);
    for (let column = 1; column < columnCount; column += 1) gapList[column] += (width - widthNatural) / (columnCount - 1);
    const xOfColumn = [LINKED_PAD];
    for (let column = 1; column < columnCount; column += 1) xOfColumn.push(xOfColumn[column - 1] + LINKED_WIDTH + gapList[column]);
    const top = blockAdd(memberList[0].path, width, heightGroup + LINKED_PAD * 2 + CAPTION, groupThemeOf(memberList, option.themeList));
    const cardList = [];
    const mainByNode = new Map(memberList.map((node) => [node, cardPlace(cardList, node, Math.round(xOfColumn[columnBy.get(node)]), top + yBy.get(node))]));
    const lineList = lineUseList.map(({ user, used }) => {
      const source = mainByNode.get(used);
      const target = mainByNode.get(user);
      if (!source.handles.some((one) => one.id === 'out')) source.handles.push(handleOf('out', 'out', 'right', 'text'));
      if (!target.handles.some((one) => one.id === 'in')) target.handles.push(handleOf('in', 'in', 'left', 'icon'));
      return lineOf(`use:${used.path}>${user.path}`, [source.id, 'out'], [target.id, 'in'], LINE);
    });
    for (const node of mainByNode.values()) textHandleFinish(node);
    // routed in the block: its cards are all a line keeps clear of, and a route follows its card
    // wherever the block goes
    const routed = lineList.length ? diagramArrangeApply({ defaults: DEFAULTS, nodes: cardList, connections: lineList }, diagramArrangerLanesAcross, { registry: cardDiagramNodeRegistry, laneMargin: LINKED_LANE_MARGIN }).diagram.connections : [];
    nodes.push(...cardList);
    connections.push(...routed);
  }
  // joined to nothing: in columns of the blocks' width, about as high as LINKED_ALONE_HEIGHT, at most four
  if (aloneList.length > 0) {
    const total = aloneList.reduce((sum, node) => sum + heightOf(node) + ROW_GAP, 0) - ROW_GAP;
    const columnCount = Math.max(1, Math.min(4, Math.ceil(total / LINKED_ALONE_HEIGHT)));
    const heightAim = total / columnCount;
    const placeList = [];
    let column = 0;
    let y = 0;
    let heightBlock = 0;
    for (const node of aloneList) {
      if (y > 0 && y + heightOf(node) / 2 > heightAim && column < columnCount - 1) { column += 1; y = 0; }
      placeList.push([node, column, y]);
      y += heightOf(node) + ROW_GAP;
      heightBlock = Math.max(heightBlock, y - ROW_GAP);
    }
    const columnUsed = Math.max(...placeList.map(([, one]) => one)) + 1;
    const top = blockAdd('alone', columnUsed * LINKED_COLUMN + (columnUsed - 1) * LINKED_GAP, heightBlock + LINKED_PAD * 2 + CAPTION, t('Joined to nothing yet'));
    for (const [node, one, yNode] of placeList) cardPlace(nodes, node, LINKED_PAD + one * (LINKED_WIDTH + LINKED_GAP_INNER), top + yNode);
  }
  // what can be made: a dashed row per kind, in a block of one column
  const actionList = Object.entries(BLOCK_ACTION);
  if (actionList.length > 0) {
    const top = blockAdd('action', LINKED_COLUMN, LINKED_PAD * 2 + CAPTION + actionList.length * (ROW_COMPACT + ROW_COMPACT_GAP) - ROW_COMPACT_GAP, t('What can be made'));
    actionList.forEach(([kind, label], index) => {
      nodes.push({ id: `action:${kind}`, renderer: { type: 'card-icon' }, position: { x: LINKED_PAD, y: top + index * (ROW_COMPACT + ROW_COMPACT_GAP) }, size: { width: LINKED_WIDTH, height: ROW_COMPACT }, link: `action:${kind}`,
        data: { title: t(label), icon: 'plus', isGhost: true, isCompact: true }, handles: [] });
    });
  }
  const blockIdList = nodes.filter((node) => node.renderer.type === 'color-block').map((node) => node.id);
  return diagramArrangeApply({ defaults: DEFAULTS, nodes, connections }, diagramArrangerBlocks,
    { gap: LINKED_GAP, columnWidth: LINKED_COLUMN, aspect: LINKED_ASPECT, blockIdList, connectionIdList: [], registry: cardDiagramNodeRegistry }).diagram;
}
