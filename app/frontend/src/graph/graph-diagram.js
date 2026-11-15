// The resources of a project as diagrams (doc/dmt_impl_ui.md#the-resource-graph): the layer over the
// card diagram framework that fills it with data and decides the structure. The nodes are the
// generic icon nodes of the framework (card-icon), the layout an arranger's; nothing here draws.
//
//   sideDiagramBuild       the side panel (graph/side-diagram.js, doc/dmt_impl_ui_side.md)
//   overviewDiagramBuild   everything: the resources in blocks by kind, each under a head that opens
//                          the list of its kind, the lines of what uses what between them
//   overviewLinkedBuild    everything, by what hangs together: the resources joined by a use stand
//                          in one group, what is used at the left of what uses it and beside it,
//                          so a migration reads from its API system to its executions
//
// A node carries `link`: the path of its resource, or `action:{id}` for something to do (a new
// resource of a kind). What a click on a link does is the page's to say.
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { erArrangerLanes } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/er-arrange/er-arranger-list.js';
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
const isUnderOf = (data) => Boolean(data.text) || Boolean(data.badge && data.isBadgeUnder);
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
    data: { title: t(resource.label), text: t(text ?? resource.text), badge: resource.isExample ? t('example') : undefined, isBadgeUnder: isBadgeUnder || undefined, icon: kind.icon, tone: kind.tone, statusTone: statusToneOf(resource.status) || undefined, isFocus },
    handles: handleList,
  };
}

// ---------- a whole project

const BLOCK_WIDTH = 236;
const BLOCK_GAP_X = 84;
const BLOCK_GAP_Y = 28;
const BLOCK_PAD = 14;
const BLOCK_HEAD = 64;
const HEAD_ROW = 40;
// the resources a block shows before it says how many more there are
const BLOCK_ROW_MAX = 6;
const ROW = 36;
const ROW_GAP = 6;
const INDENT = 22;
// the mark of an icon node (CARD_ICON_MARK_SIZE)
const MARK = 26;
// the blocks, in the columns a migration goes through: what is reached, what is described and
// looked at, what is derived, what is run
const COLUMN_LIST = [['api', 'connection', 'pool'], ['database', 'mig-schema'], ['mig-plan', 'diagram'], ['mig-exec']];
const BLOCK_ACTION = { connection: 'New connection', pool: 'New pool', database: 'New database', 'mig-schema': 'New migration schema', 'mig-plan': 'Derive a plan', 'mig-exec': 'New execution', diagram: 'New diagram' };

export function overviewDiagramBuild(graph) {
  const nodes = [];
  const connections = [];
  const idOf = (path) => `r:${path}`;
  const holdList = [];
  const handleByNode = new Map();
  const handleAdd = (nodeId, handle) => {
    const list = handleByNode.get(nodeId) ?? [];
    if (!list.some((item) => item.id === handle.id)) list.push(handle);
    handleByNode.set(nodeId, list);
  };
  COLUMN_LIST.forEach((kindList, columnIndex) => {
    const x = columnIndex * (BLOCK_WIDTH + BLOCK_GAP_X);
    let y = 0;
    for (const kind of kindList) {
      const info = KIND[kind];
      // a kind of many: its collection holds its resources; the schema is one resource
      const rowList = [];
      if (info.many) {
        for (const resource of graph.childListOf(`/${kind}`).filter((one) => !one.isCollection)) {
          rowList.push({ resource, level: 0 });
          for (const child of graph.childListOf(resource.path)) rowList.push({ resource: child, level: 1 });
        }
      }
      // more than a block shows stands behind its head: the list of the kind
      const restCount = Math.max(0, rowList.filter((row) => row.level === 0).length - BLOCK_ROW_MAX);
      if (restCount > 0) {
        let seen = 0;
        const cut = rowList.findIndex((row) => row.level === 0 && (seen += 1) > BLOCK_ROW_MAX);
        rowList.length = cut;
      }
      const rowCount = rowList.length + (restCount ? 1 : 0) + (BLOCK_ACTION[kind] ? 1 : 0);
      const height = BLOCK_HEAD + rowCount * ROW + Math.max(0, rowCount - 1) * ROW_GAP + BLOCK_PAD - (rowCount ? 0 : 8);
      nodes.push({ id: `block:${kind}`, renderer: { type: 'color-block' }, position: { x, y }, size: { width: BLOCK_WIDTH, height }, data: { tone: info.tone, itemList: [] }, handles: [] });
      // the head of a block is the kind itself: a click opens the list of its resources. the
      // migration schema is one resource, and its head is that resource
      const head = graph.get(`/${kind}`);
      const headNode = iconNodeBuild({ ...head, label: info.many ?? info.one, kind }, { id: info.many ? `head:${kind}` : idOf(`/${kind}`), width: BLOCK_WIDTH - BLOCK_PAD * 2 + 4, height: HEAD_ROW, isFocus: true, link: `/${kind}` });
      headNode.position = { x: x + BLOCK_PAD - 4, y: y + BLOCK_PAD - 2 };
      nodes.push(headNode);
      let yRow = y + BLOCK_HEAD;
      for (const { resource, level } of rowList) {
        const node = iconNodeBuild(resource, { id: idOf(resource.path), width: BLOCK_WIDTH - BLOCK_PAD * 2 - level * INDENT, height: ROW });
        node.position = { x: x + BLOCK_PAD + level * INDENT, y: yRow };
        nodes.push(node);
        // what a resource holds stands under it, on a line turning once under its mark
        if (level > 0) {
          handleAdd(idOf(resource.parent), handleOf('hold', 'out', 'bottom'));
          handleAdd(node.id, handleOf('held', 'in', 'left'));
          holdList.push({ ...lineOf(`hold:${resource.path}`, [idOf(resource.parent), 'hold'], [node.id, 'held'], LINE), route: { anchorList: [{ id: 'a1', along: 1, x: MARK / 2 - INDENT, y: 0 }] } });
        }
        yRow += ROW + ROW_GAP;
      }
      if (restCount > 0) {
        nodes.push({ id: `more:${kind}`, renderer: { type: 'card-icon' }, position: { x: x + BLOCK_PAD, y: yRow }, size: { width: BLOCK_WIDTH - BLOCK_PAD * 2, height: ROW }, link: `/${kind}`, data: { title: t('{count} more', { count: restCount }), icon: 'layers', isGhost: true }, handles: [] });
        yRow += ROW + ROW_GAP;
      }
      if (BLOCK_ACTION[kind]) {
        nodes.push({ id: `action:${kind}`, renderer: { type: 'card-icon' }, position: { x: x + BLOCK_PAD, y: yRow }, size: { width: BLOCK_WIDTH - BLOCK_PAD * 2, height: ROW }, link: `action:${kind}`, data: { title: t(BLOCK_ACTION[kind]), icon: 'plus', isGhost: true }, handles: [] });
      }
      y += height + BLOCK_GAP_Y;
    }
  });
  // what uses what: a line from the thing used, at the left, to its user
  const columnOf = (path) => COLUMN_LIST.findIndex((kindList) => kindList.includes(path.split('/')[1]));
  graph.edgeList.forEach((edge, index) => {
    if (!graph.get(edge.source) || !graph.get(edge.target)) return;
    const [left, right] = columnOf(edge.target) <= columnOf(edge.source) ? [edge.target, edge.source] : [edge.source, edge.target];
    // drawn between neighbouring columns only, so no line crosses a block; and never one of many of
    // a kind (the accounts of a pool, the other connections of a database), which the page of the
    // resource shows
    if (edge.isMany || Math.abs(columnOf(left) - columnOf(right)) !== 1) return;
    handleAdd(idOf(left), handleOf('out', 'out', 'right', 'text'));
    handleAdd(idOf(right), handleOf('in', 'in', 'left', 'icon'));
    connections.push(lineOf(`use:${index}`, [idOf(left), 'out'], [idOf(right), 'in'], LINE));
  });
  for (const node of nodes) if (handleByNode.has(node.id)) { node.handles = handleByNode.get(node.id); textHandleFinish(node); }
  // the lines between the blocks get their lanes from the arranger; those inside a block are placed
  return diagramArrangeApply({ defaults: DEFAULTS, nodes, connections: [...connections, ...holdList] }, erArrangerLanes, { connectionIdList: connections.map((connection) => connection.id) }).diagram;
}

// ---------- what hangs together

// The resources joined by a use, in groups (the connected components of the graph), for whoever
// draws them: the overview by groups, the side panel by the group of the resource shown.
//   topList        the resources that stand on their own (not held by another: a canvas is held)
//   topOf(path)    the one of them a path belongs to
//   useList        [{ user, used, isMany }] between them; isMany: one of many of a kind
//   memberByRoot   the groups: a Map of lists of topList
//   groupOf(path)  the group a path belongs to ([] for the overview and for a kind)
export function resourceGroupBuild(graph) {
  const topList = graph.nodeList.filter((node) => node.path !== '/' && !node.isCollection && (node.parent === '/' || graph.get(node.parent)?.isCollection));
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

const LINKED_WIDTH = 226;
const LINKED_GAP_X = 96;
const LINKED_GAP_Y = 26;
const LINKED_PAD = 18;
const LINKED_ALONE_HEIGHT = 250;
const KIND_ORDER = ['api', 'connection', 'pool', 'database', 'mig-schema', 'mig-plan', 'mig-exec', 'diagram'];

// The resources as groups of what is joined by a use (the connected components of the graph): in a
// group, what is used stands at the left of what uses it, and as near its height as the others
// leave room, so the two ends of a line are close; what a resource holds stands under it. The
// resources joined to nothing stand together at the end, and after them what can be made
export function overviewLinkedBuild(graph) {
  const idOf = (path) => `r:${path}`;
  const { topList, useList, memberByRoot } = resourceGroupBuild(graph);
  const kindRank = (node) => { const index = KIND_ORDER.indexOf(node.kind); return index < 0 ? KIND_ORDER.length : index; };
  const byKind = (a, b) => kindRank(a) - kindRank(b) || String(a.label).localeCompare(String(b.label));
  const heightOf = (node) => { const count = graph.childListOf(node.path).length; return ROW + count * (ROW + ROW_GAP); };
  const nodes = [];
  const connections = [];
  const holdList = [];
  const handleByNode = new Map();
  const handleAdd = (nodeId, handle) => {
    const list = handleByNode.get(nodeId) ?? [];
    if (!list.some((item) => item.id === handle.id)) list.push(handle);
    handleByNode.set(nodeId, list);
  };
  const resourcePlace = (node, x, y) => {
    const main = iconNodeBuild(node, { id: idOf(node.path), width: LINKED_WIDTH, height: ROW });
    main.position = { x, y };
    nodes.push(main);
    graph.childListOf(node.path).forEach((child, index) => {
      const held = iconNodeBuild(child, { id: idOf(child.path), width: LINKED_WIDTH - INDENT, height: ROW });
      held.position = { x: x + INDENT, y: y + (index + 1) * (ROW + ROW_GAP) };
      nodes.push(held);
      handleAdd(main.id, handleOf('hold', 'out', 'bottom'));
      handleAdd(held.id, handleOf('held', 'in', 'left'));
      holdList.push({ ...lineOf(`hold:${child.path}`, [main.id, 'hold'], [held.id, 'held'], LINE), route: { anchorList: [{ id: 'a1', along: 1, x: MARK / 2 - INDENT, y: 0 }] } });
    });
  };
  const blockList = [];
  const blockAdd = (id, x, y, width, height, tone = 'slate') => blockList.push({ id, renderer: { type: 'color-block' }, position: { x, y }, size: { width, height }, data: { tone, itemList: [] }, handles: [] });
  const groupList = [...memberByRoot.values()].filter((list) => list.length > 1).sort((a, b) => b.length - a.length);
  const aloneList = [...memberByRoot.values()].filter((list) => list.length === 1).map((list) => list[0]).sort(byKind);
  let yGroup = 0;
  let widthMax = 0;
  for (const memberList of groupList) {
    const memberSet = new Set(memberList);
    const usedOf = (node) => useList.filter((one) => one.user === node && memberSet.has(one.used)).map((one) => one.used);
    // the column of a resource: one past the farthest thing it uses (a cycle is cut where it is met)
    const columnBy = new Map();
    const columnOf = (node, seen = new Set()) => {
      if (columnBy.has(node)) return columnBy.get(node);
      if (seen.has(node)) return 0;
      seen.add(node);
      const column = Math.max(-1, ...usedOf(node).map((used) => columnOf(used, seen))) + 1;
      columnBy.set(node, column);
      return column;
    };
    memberList.forEach((node) => columnOf(node));
    const columnCount = Math.max(...columnBy.values()) + 1;
    // where each stands in its column: as near the middle of what it is joined to as the others leave
    // room. Three passes: by what each uses, then by what uses each (so what is used moves beside
    // its users), then by what each uses again
    const yBy = new Map();
    let heightGroup = 0;
    const userOf = (node) => useList.filter((one) => one.used === node && memberSet.has(one.user)).map((one) => one.user);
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
    // nothing stands above the top of its group
    const yTop = Math.min(...memberList.map((node) => yBy.get(node)));
    for (const node of memberList) yBy.set(node, yBy.get(node) - yTop);
    heightGroup -= yTop;
    const width = columnCount * LINKED_WIDTH + (columnCount - 1) * LINKED_GAP_X + LINKED_PAD * 2;
    blockAdd(`group:${memberList[0].path}`, 0, yGroup, width, heightGroup + LINKED_PAD * 2);
    for (const node of memberList) resourcePlace(node, LINKED_PAD + columnBy.get(node) * (LINKED_WIDTH + LINKED_GAP_X), yGroup + LINKED_PAD + yBy.get(node));
    // the lines: out of what is used at its right, down or up a lane in the room before the column of
    // its user, into the mark of the user. A lane belongs to one used thing, so its lines share it
    // and no two lines of different ends lie on each other
    const lineList = useList.filter((one) => !one.isMany && memberSet.has(one.user) && memberSet.has(one.used));
    const laneByGap = new Map();
    for (const { user, used } of [...lineList].sort((a, b) => yBy.get(a.used) - yBy.get(b.used))) {
      const gap = columnBy.get(user);
      const laneList = laneByGap.get(gap) ?? [];
      if (!laneList.includes(used)) laneList.push(used);
      laneByGap.set(gap, laneList);
    }
    for (const { user, used } of lineList) {
      const laneList = laneByGap.get(columnBy.get(user));
      const step = Math.min(12, (LINKED_GAP_X - 36) / Math.max(1, laneList.length - 1));
      const xUser = LINKED_PAD + columnBy.get(user) * (LINKED_WIDTH + LINKED_GAP_X);
      const xLane = xUser - 18 - (laneList.length - 1 - laneList.indexOf(used)) * step;
      const yDelta = yBy.get(used) - yBy.get(user) - titleRiseOf({ text: t(used.text) });
      handleAdd(idOf(used.path), handleOf('out', 'out', 'right', 'text'));
      handleAdd(idOf(user.path), handleOf('in', 'in', 'left', 'icon'));
      const line = lineOf(`use:${used.path}>${user.path}`, [idOf(used.path), 'out'], [idOf(user.path), 'in'], LINE);
      // the corners, from the end at the user: where the lane meets the height of the title of what is used, and of the user
      connections.push(yDelta === 0 ? line : { ...line, route: { anchorList: [{ id: 'a1', along: 1, x: xLane - xUser, y: yDelta }, { id: 'a2', along: 1, x: xLane - xUser, y: 0 }] } });
    }
    widthMax = Math.max(widthMax, width);
    yGroup += heightGroup + LINKED_PAD * 2 + LINKED_GAP_Y;
  }
  // joined to nothing: side by side in columns, under a caption
  if (aloneList.length > 0) {
    let x = LINKED_PAD;
    let y = 0;
    let heightBlock = 0;
    const top = yGroup + LINKED_PAD + 22;
    const placeList = [];
    for (const node of aloneList) {
      if (y > 0 && y + heightOf(node) > LINKED_ALONE_HEIGHT) { x += LINKED_WIDTH + 28; y = 0; }
      placeList.push([node, x, top + y]);
      y += heightOf(node) + ROW_GAP;
      heightBlock = Math.max(heightBlock, y - ROW_GAP);
    }
    const width = Math.max(x + LINKED_WIDTH + LINKED_PAD, widthMax);
    blockAdd('group:alone', 0, yGroup, width, heightBlock + LINKED_PAD * 2 + 22, 'slate');
    nodes.push({ id: 'caption:alone', renderer: { type: 'card-caption' }, position: { x: LINKED_PAD, y: yGroup + LINKED_PAD - 4 }, size: { width: 320, height: 16 }, data: { text: t('Joined to nothing yet') }, handles: [] });
    for (const [node, xNode, yNode] of placeList) resourcePlace(node, xNode, yNode);
    widthMax = Math.max(widthMax, width);
    yGroup += heightBlock + LINKED_PAD * 2 + 22 + LINKED_GAP_Y;
  }
  // what can be made: one dashed node per kind, in a row
  Object.entries(BLOCK_ACTION).forEach(([kind, label], index) => {
    nodes.push({ id: `action:${kind}`, renderer: { type: 'card-icon' }, position: { x: LINKED_PAD + index * 186, y: yGroup + 4 }, size: { width: 176, height: ROW }, link: `action:${kind}`, data: { title: t(label), icon: 'plus', isGhost: true }, handles: [] });
  });
  for (const node of nodes) if (handleByNode.has(node.id)) { node.handles = handleByNode.get(node.id); textHandleFinish(node); }
  return { defaults: DEFAULTS, nodes: [...blockList, ...nodes], connections: [...connections, ...holdList] };
}
