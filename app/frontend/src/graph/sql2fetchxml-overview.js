// The landing page of the tool SQL to FetchXML as a diagram (doc/s2f_impl_ui.md#the-landing-page): what
// hangs together, in three columns of blocks, as the overview of the migration draws its kinds
// (graph-diagram.js overviewDiagramBuild), here from the graph of the tool:
//
//   ┌ T-SQL texts ────┐       ┌ SQL to FetchXML ┐       ┌ Runtimes ──────────────────┐
//   │ ◯ Survey batch  │       │ ◯ Playground    │   ┌──▶│ ◯ FetchXML · Web API or SDK │
//   │   ◯ v3 current ─┼──┐    │ ◯ Accounts ─────┼───┘   │ ◯ .NET 8 · ServiceClient    │
//   │   ◯ v2 ─────────┼┐ │    ├ T-SQL to C# ────┤   ┌──▶│ ◯ Node.js 18+ · Web API     │
//   │ ＋ New T-SQL    │└─┼───▶│ ◯ Query 2 ──────┼───┘   └────────────────────────────┘
//   └─────────────────┘  └───▶│ ◯ Query 3 (JS)  │
//
// A version of a text joins each query bound to it (its text, frozen); a query joins the runtime it
// runs on. The blocks are stood in their columns by the arranger of the landing pages (blocks,
// DiagramArrangeBlocks.js: a column each, one gap between blocks, a wider one between columns for
// the lines); the lines run between neighbouring columns only, in lanes the arranger of the
// framework gives them (erArrangerLanes), so none crosses a block. A node carries link: the path of its resource, or
// action:{place} for something to make there. Nothing here draws.
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerBlocks } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeBlocks.js';
import { erArrangerLanes } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/er-arrange/er-arranger-list.js';
import { t } from '../i18n.js';
import { KIND } from '../resource.js';
import { DEFAULTS, LINE, handleOf, iconNodeBuild, lineOf, textHandleFinish } from './graph-diagram.js';

const ROOT = '/sql2fetchxml';
const BLOCK_WIDTH = 264;
const BLOCK_GAP_X = 120;
const BLOCK_GAP_Y = 26;
const BLOCK_PAD = 14;
const BLOCK_HEAD = 64;
const HEAD_ROW = 40;
const ROW = 36;
const ROW_GAP = 6;
const INDENT = 22;
// the mark of an icon node (CARD_ICON_MARK_SIZE)
const MARK = 26;
// the blocks, in the columns a text goes through: kept, written as, run on
const COLUMN_LIST = [[`${ROOT}/tsql`], [`${ROOT}/fetchxml`, `${ROOT}/csharp`, `${ROOT}/javascript`], [`${ROOT}/runtime`]];
// what can be made in a block, by its place
export const OVERVIEW_ACTION = { tsql: 'New T-SQL text', fetchxml: 'New FetchXML query', csharp: 'New C# program', javascript: 'New JavaScript program' };
// the uses drawn: the text of a query, and what it runs on
const LINE_LABEL = new Set(['text from', 'runs on']);

// the rows of a block, from the graph: [{ resource, level }]. The things of a tree stand in its order,
// groups left out (the side panel shows them); a T-SQL text holds its versions
function rowListOf(graph, place) {
  const out = [];
  const walk = (path) => {
    for (const one of graph.childListOf(path)) {
      if (one.isGroup) { walk(one.path); continue; }
      out.push({ resource: one, level: 0 });
      if (one.kind === 'tsql-text') for (const version of graph.childListOf(one.path)) out.push({ resource: version, level: 1 });
    }
  };
  walk(place);
  return out;
}

export function sql2fetchxmlOverviewBuild(graph) {
  const nodes = [];
  const connections = [];
  const holdList = [];
  const idOf = (path) => `r:${path}`;
  const handleByNode = new Map();
  const handleAdd = (nodeId, handle) => {
    const list = handleByNode.get(nodeId) ?? [];
    if (!list.some((item) => item.id === handle.id)) list.push(handle);
    handleByNode.set(nodeId, list);
  };
  const columnByPath = new Map();
  // written one under another, each with its column; the arranger stands them
  const columnByBlock = {};
  const x = 0;
  let y = 0;
  COLUMN_LIST.forEach((placeList, column) => {
    for (const place of placeList) {
      const head = graph.get(place);
      if (!head) continue;
      const key = place.split('/').pop();
      const rowList = rowListOf(graph, place);
      const rowCount = rowList.length + (OVERVIEW_ACTION[key] ? 1 : 0);
      const height = BLOCK_HEAD + rowCount * ROW + Math.max(0, rowCount - 1) * ROW_GAP + BLOCK_PAD - (rowCount ? 0 : 8);
      nodes.push({ id: `block:${key}`, renderer: { type: 'color-block' }, position: { x, y }, size: { width: BLOCK_WIDTH, height }, data: { tone: KIND[head.kind]?.tone ?? 'slate', itemList: [] }, handles: [] });
      columnByBlock[`block:${key}`] = column;
      // the head of a block is the place itself: a click opens its page
      const headNode = iconNodeBuild(head, { id: `head:${key}`, width: BLOCK_WIDTH - BLOCK_PAD * 2 + 4, height: HEAD_ROW, isFocus: true, link: place });
      headNode.position = { x: x + BLOCK_PAD - 4, y: y + BLOCK_PAD - 2 };
      nodes.push(headNode);
      let yRow = y + BLOCK_HEAD;
      for (const { resource, level } of rowList) {
        const node = iconNodeBuild(resource, { id: idOf(resource.path), width: BLOCK_WIDTH - BLOCK_PAD * 2 - level * INDENT, height: ROW });
        node.position = { x: x + BLOCK_PAD + level * INDENT, y: yRow };
        nodes.push(node);
        columnByPath.set(resource.path, column);
        // a version stands under its text, on a line turning once under the mark of the text
        if (level > 0) {
          handleAdd(idOf(resource.parent), handleOf('hold', 'out', 'bottom'));
          handleAdd(node.id, handleOf('held', 'in', 'left'));
          holdList.push({ ...lineOf(`hold:${resource.path}`, [idOf(resource.parent), 'hold'], [node.id, 'held'], LINE), route: { anchorList: [{ id: 'a1', along: 1, x: MARK / 2 - INDENT, y: 0 }] } });
        }
        yRow += ROW + ROW_GAP;
      }
      if (OVERVIEW_ACTION[key]) {
        nodes.push({ id: `action:${key}`, renderer: { type: 'card-icon' }, position: { x: x + BLOCK_PAD, y: yRow }, size: { width: BLOCK_WIDTH - BLOCK_PAD * 2, height: ROW }, link: `action:${key}`,
          data: { title: t(OVERVIEW_ACTION[key]), icon: 'plus', isGhost: true }, handles: [] });
      }
      y += height + BLOCK_GAP_Y;
    }
  });
  // the uses: from what is at the left (a version, a query) to what is at the right of it (a query, a runtime)
  graph.edgeList.forEach((edge, index) => {
    if (!LINE_LABEL.has(edge.label) || !columnByPath.has(edge.source) || !columnByPath.has(edge.target)) return;
    const [left, right] = columnByPath.get(edge.target) < columnByPath.get(edge.source) ? [edge.target, edge.source] : [edge.source, edge.target];
    if (columnByPath.get(right) - columnByPath.get(left) !== 1) return;
    handleAdd(idOf(left), handleOf('out', 'out', 'right', 'text'));
    handleAdd(idOf(right), handleOf('in', 'in', 'left', 'icon'));
    connections.push(lineOf(`use:${index}`, [idOf(left), 'out'], [idOf(right), 'in'], LINE));
  });
  for (const node of nodes) if (handleByNode.has(node.id)) { node.handles = handleByNode.get(node.id); textHandleFinish(node); }
  const placed = diagramArrangeApply({ defaults: DEFAULTS, nodes, connections: [...connections, ...holdList] }, diagramArrangerBlocks,
    { gap: BLOCK_GAP_Y, gapColumn: BLOCK_GAP_X, columnById: columnByBlock, blockIdList: Object.keys(columnByBlock) }).diagram;
  return diagramArrangeApply(placed, erArrangerLanes, { connectionIdList: connections.map((connection) => connection.id) }).diagram;
}
