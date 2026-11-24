// The block board (doc/dmt_impl_ui.md#the-block-board): the layout of the landing pages, by its name.
// A board is blocks of one width, the way a page of documentation stands its sections. Each block is
// headed by what it holds (its mark, its name, how many: a click opens the list of it) and lists it as
// a file manager lists files: a compact row each, what one holds one step in under it, "N more" past
// the rows it shows, then dashed rows making something. The blocks stand in columns, by the arranger
// blocks of the framework (DiagramArrangeBlocks.js), one gap between columns and between blocks:
//   without lines   masonry: each block in the column shortest so far, the whole as near a usual
//                   window as it goes
//   with lines      flow: each block in the column of the work, one past the blocks it uses, and a
//                   line from the row used (after its words) to the mark of the row using it, in a
//                   lane of the gap 40 px clear of the blocks; a block no line joins goes where it is lowest
//
//   given columns   a block that says its column (block.column) stands there, in its order, with lines
//                   or without: a board whose columns mean something (the levels of an order)
//   a grid          (gridColumnCount, without lines) the blocks in their order, row after row as a text
//                   is read, each row as high as its tallest block: many blocks whose order means
//                   something, kept as wide as a window
//
//   blockBoardBuild({ blockList, lineList, isLineShown, gridColumnCount? }) → diagram
//     block    { id, tone, head: { data, link }, rowList, rowMax?, moreLink?, ghostList?, column? }
//              node ids: block:{id}, head:{id}, more:{id}
//     row      { id (the node id, one on the board), data (of a card-icon), link?, level? (0: a thing, 1: held) }
//     ghost    { id, title, icon?, link }: a dashed row (something to make, or to do)
//     line     { id, source (the row used), target (the row using it), style? }
// The rows of a block show rowMax things (level 0) at most, 8 unless said; what is held moves with its thing.
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerBlocks } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeBlocks.js';
import { cardDiagramNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/card-diagram-node-registry.js';
import { t } from '../i18n.js';

export const BOARD_LINE = { stroke: '#94a3b8', strokeWidth: 1.25 };
const DEFAULTS = { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'none' } };
export const BLOCK_WIDTH = 288;
export const BLOCK_GAP = 28;
const BLOCK_PAD = 14;
const BLOCK_HEAD = 58;
const HEAD_ROW = 40;
// the things a block shows before it says how many more there are
export const BLOCK_ROW_MAX = 8;
// a row of a block: a compact icon node
export const ROW_COMPACT = 24;
export const ROW_COMPACT_GAP = 2;
const INDENT = 20;
// the shape the blocks are stood in without lines (width over height), so a usual window shows them whole
const BLOCK_ASPECT = 1.9;

const handleOf = (id, direction, side, target) => ({ id, direction, anchor: { target, side, ...(target === 'text' ? { offset: 0.5 } : {}) }, isMarkerHidden: true });

// the column of each thing: one past the farthest thing it uses; a cycle is cut where it is met
export function columnByUseGet(keyList, usedOf) {
  const columnBy = new Map();
  const columnOf = (key, chain) => {
    if (columnBy.has(key)) return columnBy.get(key);
    if (chain.has(key)) return -1;
    chain.add(key);
    const column = Math.max(-1, ...usedOf(key).map((used) => columnOf(used, chain))) + 1;
    chain.delete(key);
    columnBy.set(key, column);
    return column;
  };
  keyList.forEach((key) => columnOf(key, new Set()));
  return columnBy;
}

export function blockBoardBuild({ blockList, lineList = [], isLineShown = true, gridColumnCount = 0 }) {
  const nodes = [];
  const blockOfRow = new Map();
  // where each block was written, and which nodes are its own: what a grid moves
  const placeList = [];
  let yNext = 0;
  for (const block of blockList) {
    const nodeStart = nodes.length;
    const rowMax = block.rowMax ?? BLOCK_ROW_MAX;
    const rowList = [...block.rowList];
    // more than a block shows stands behind its head: the list of it
    const restCount = Math.max(0, rowList.filter((row) => !row.level).length - rowMax);
    if (restCount > 0) {
      let seen = 0;
      rowList.length = rowList.findIndex((row) => !row.level && (seen += 1) > rowMax);
    }
    const ghostList = block.ghostList ?? [];
    const rowCount = rowList.length + (restCount ? 1 : 0) + ghostList.length;
    const height = BLOCK_HEAD + rowCount * (ROW_COMPACT + ROW_COMPACT_GAP) + BLOCK_PAD - (rowCount ? ROW_COMPACT_GAP : 6);
    // written one under another; the arranger stands them in columns
    const y = yNext;
    yNext += height + BLOCK_GAP;
    nodes.push({ id: `block:${block.id}`, renderer: { type: 'color-block' }, position: { x: 0, y }, size: { width: BLOCK_WIDTH, height }, data: { tone: block.tone, itemList: [] }, handles: [] });
    nodes.push({ id: `head:${block.id}`, renderer: { type: 'card-icon' }, position: { x: BLOCK_PAD - 4, y: y + BLOCK_PAD - 2 }, size: { width: BLOCK_WIDTH - BLOCK_PAD * 2 + 4, height: HEAD_ROW }, link: block.head.link,
      data: { ...block.head.data, isFocus: true }, handles: [] });
    let yRow = y + BLOCK_HEAD;
    for (const row of rowList) {
      const level = row.level ?? 0;
      nodes.push({ id: row.id, renderer: { type: 'card-icon' }, position: { x: BLOCK_PAD + level * INDENT, y: yRow }, size: { width: BLOCK_WIDTH - BLOCK_PAD * 2 - level * INDENT, height: ROW_COMPACT }, link: row.link,
        data: { ...row.data, isCompact: true }, handles: [] });
      if (!level) blockOfRow.set(row.id, block.id);
      yRow += ROW_COMPACT + ROW_COMPACT_GAP;
    }
    const ghostAdd = (id, title, icon, link) => {
      nodes.push({ id, renderer: { type: 'card-icon' }, position: { x: BLOCK_PAD, y: yRow }, size: { width: BLOCK_WIDTH - BLOCK_PAD * 2, height: ROW_COMPACT }, link,
        data: { title, icon, isGhost: true, isCompact: true }, handles: [] });
      yRow += ROW_COMPACT + ROW_COMPACT_GAP;
    };
    if (restCount > 0) ghostAdd(`more:${block.id}`, t('{count} more', { count: restCount }), 'layers', block.moreLink ?? block.head.link);
    for (const ghost of ghostList) ghostAdd(ghost.id, ghost.title, ghost.icon ?? 'plus', ghost.link);
    placeList.push({ nodeStart, nodeEnd: nodes.length, y, height });
  }
  const blockIdList = blockList.map((block) => `block:${block.id}`);
  // a grid: the blocks in their order, row after row, each row as high as its tallest block
  if (gridColumnCount > 0 && !(isLineShown && lineList.length)) {
    const rowTop = [];
    for (let index = 0, top = 0; index < placeList.length; index += gridColumnCount) {
      rowTop.push(top);
      top += Math.max(...placeList.slice(index, index + gridColumnCount).map((one) => one.height)) + BLOCK_GAP;
    }
    placeList.forEach((place, index) => {
      const dx = (index % gridColumnCount) * (BLOCK_WIDTH + BLOCK_GAP);
      const dy = rowTop[Math.floor(index / gridColumnCount)] - place.y;
      for (const node of nodes.slice(place.nodeStart, place.nodeEnd)) node.position = { x: node.position.x + dx, y: node.position.y + dy };
    });
    return { defaults: DEFAULTS, nodes, connections: [] };
  }
  // the blocks that say their column stand there, with lines or without
  const columnGiven = new Map(blockList.filter((block) => Number.isInteger(block.column)).map((block) => [block.id, block.column]));
  const columnGivenById = Object.fromEntries([...columnGiven].map(([id, column]) => [`block:${id}`, column]));
  // the lines: between two rows shown, of two blocks
  const lineShownList = isLineShown ? lineList.filter((line) => blockOfRow.has(line.source) && blockOfRow.has(line.target) && blockOfRow.get(line.source) !== blockOfRow.get(line.target)) : [];
  if (lineShownList.length === 0) {
    const option = columnGiven.size ? { columnById: columnGivenById, columnCount: Math.max(...columnGiven.values()) + 1 } : { aspect: BLOCK_ASPECT };
    return diagramArrangeApply({ defaults: DEFAULTS, nodes, connections: [] }, diagramArrangerBlocks, { gap: BLOCK_GAP, ...option, blockIdList, registry: cardDiagramNodeRegistry }).diagram;
  }
  // the column of a block: the one it says, else one past the blocks it uses; a block no line joins goes where it is lowest
  const usedByBlock = new Map();
  for (const { source, target } of lineShownList) {
    const user = blockOfRow.get(target);
    usedByBlock.set(user, new Set([...(usedByBlock.get(user) ?? []), blockOfRow.get(source)]));
  }
  const blockLinedList = blockList.map((block) => block.id).filter((id) => columnGiven.has(id) || lineShownList.some((line) => blockOfRow.get(line.source) === id || blockOfRow.get(line.target) === id));
  const columnByUse = columnByUseGet(blockLinedList, (id) => [...(usedByBlock.get(id) ?? [])]);
  const columnByBlock = new Map(blockLinedList.map((id) => [id, columnGiven.has(id) ? columnGiven.get(id) : columnByUse.get(id)]));
  const columnById = Object.fromEntries(blockLinedList.map((id) => [`block:${id}`, columnByBlock.get(id)]));
  // a row's handles: one a side, the line out of the side facing its other end (both on the right when
  // the two blocks share a column), as the arranger turns them. On the right a line starts after the
  // words (the anchor text), however short they are; on the left at the mark
  const nodeById = new Map(nodes.map((node) => [node.id, node]));
  const handleAdd = (nodeId, side) => {
    const node = nodeById.get(nodeId);
    if (!node.handles.some((one) => one.id === side)) node.handles.push(handleOf(side, side === 'right' ? 'out' : 'in', side, side === 'right' ? 'text' : 'icon'));
  };
  const connections = lineShownList.map(({ id, source, target, style }) => {
    const columnUsed = columnByBlock.get(blockOfRow.get(source));
    const columnUser = columnByBlock.get(blockOfRow.get(target));
    const [sideUsed, sideUser] = columnUsed < columnUser ? ['right', 'left'] : columnUsed > columnUser ? ['left', 'right'] : ['right', 'right'];
    handleAdd(source, sideUsed);
    handleAdd(target, sideUser);
    return { id, source: { nodeId: source, handleId: sideUsed }, target: { nodeId: target, handleId: sideUser }, style: style ?? BOARD_LINE };
  });
  return diagramArrangeApply({ defaults: DEFAULTS, nodes, connections }, diagramArrangerBlocks, { gap: BLOCK_GAP, blockIdList, columnById, connectionIdList: connections.map((one) => one.id), registry: cardDiagramNodeRegistry }).diagram;
}
