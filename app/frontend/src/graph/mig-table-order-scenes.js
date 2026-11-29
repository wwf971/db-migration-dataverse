// The scenes of a migration order of tables (doc/dmt_core_database.md#the-migration-order-of-tables):
// the data the flexible switch of the card diagram framework draws. Nothing here draws, and nothing
// reads the store.
//
//   /order               the order as a block board (graph/block-board.js): a block per level, in the
//                        order they are migrated in; the rows of a block its tables, a cycle a row with
//                        its tables one step in. Views: Levels (the blocks alone, row after row as a text
//                        is read, so many levels stay as wide as a window), With lookups (the levels left
//                        to right, a column each, a line from a table looked up to the table looking it
//                        up), offered while the lookups are few enough to be read
//                        Swimlanes (a lane per level, top to bottom: swimlane-arrange.js), Matrix (a row
//                        and a column per table in the order they are migrated in, a dot where the row
//                        looks the column up, the levels divided by thick lines, a cycle a cross: offered
//                        while the tables are few enough to be read, MATRIX_TABLE_MAX)
//   /order/level-{n}     one level whole: every table of it, in rows (a level of more tables than the
//                        board shows opens it)
//   /order/cycle-{id}    one cycle: its tables as cards one under another, in the order they are written.
//                        At their left, a line per lookup written with its row (down, from the table
//                        looked up to the table looking it up); at their right, dashed, a line per lookup
//                        deferred (up: the table looked up is written later, so the lookup waits)
// Every segment of a path is a scene, so the path bar of the viewport names each.
//
// tableOrderProviderBuild(order, { word, act, signature }) answers the provider; act: { tableOpen(logical) }.
// tableOrderNarrow(order, logicalSet) the order narrowed to the tables a scope keeps (doc/dmt_core_scope.md#narrowing-a-view):
// drawn by the same views; a lookup to or from a table out of the scope is said on the row of the table
// in it, a cycle with tables out of the scope keeps them as cards of their own (outside) in its scene.
// tableOrderPictureListBuild(order, { word }) answers the views as pictures (diagram-picture.js): what the
// Excel export of an order draws on its sheet Visualization.
import { cardMatrixWidthGet } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CardMatrixData.js';
import { BOARD_LINE, blockBoardBuild } from './block-board.js';
import { diagramPictureOf } from './diagram-picture.js';
import { swimlaneArrange } from './swimlane-arrange.js';

export const TABLE_ORDER_ROOT = '/order';
export const levelPathOf = (level) => `${TABLE_ORDER_ROOT}/level-${level + 1}`;
export const cyclePathOf = (id) => `${TABLE_ORDER_ROOT}/cycle-${id}`;
// the tables a block of the board shows before it says how many more there are
export const LEVEL_ROW_MAX = 14;
// past this many lookups between levels, the view with lines is not offered: nothing would be read
export const LINE_COUNT_MAX = 160;
// past this many tables, the view Matrix is not offered (a cell a pair: too many to draw); the Excel has it
export const MATRIX_TABLE_MAX = 160;
const LEVEL_TONE_LIST = ['blue', 'teal', 'green', 'violet', 'amber', 'slate'];
const DEFAULTS = { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'arrowClosed', style: { stroke: '#94a3b8', strokeWidth: 1.25 } } };
const DEFER_STYLE = { stroke: '#d97706', strokeWidth: 1.5, strokeDasharray: '5 4' };
// a table of a cycle: at its left the lines of the lookups written with the rows (out of its lower
// part to the tables after it, into its upper part from those before it), at its right those deferred
const CYCLE_HANDLE_LIST = [
  { id: 'kept-out', direction: 'out', anchor: { side: 'left', offset: 0.7 } }, { id: 'kept-in', direction: 'in', anchor: { side: 'left', offset: 0.3 } },
  { id: 'defer-out', direction: 'out', anchor: { side: 'right', offset: 0.3 } }, { id: 'defer-in', direction: 'in', anchor: { side: 'right', offset: 0.7 } },
];
const CYCLE_CARD_WIDTH = 260;
const CYCLE_ROW_STEP = 150;

const wordPlain = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text);
const tableLabelOf = (table) => table.name || table.logical;

// what a narrowed order says of a table's lookups out of the scope (tableOrderNarrow)
function outsideTextListOf(table, word) {
  return [table.outsideLookupList?.length ? word('looks up {count} outside the scope', { count: table.outsideLookupList.length }) : '',
    table.outsideLookedUpByList?.length ? word('looked up by {count} outside the scope', { count: table.outsideLookedUpByList.length }) : ''].filter(Boolean);
}

// what a row says after the name of its table
function tableTextOf(table, word) {
  return [table.name ? table.logical : '', table.isSelf ? word('looks itself up') : '', table.isIntersect ? word('N:N') : '', ...outsideTextListOf(table, word)].filter(Boolean).join(' · ');
}

// a cycle as its row says it: how many tables, and of a narrowed order how many of them are out of the scope
function cycleTitleOf(group, word) {
  const whole = group.tableListWhole?.length ?? group.tableList.length;
  return group.outsideList?.length ? word('Cycle of {count} tables, {outside} of them outside the scope', { count: whole, outside: group.outsideList.length }) : word('Cycle of {count} tables', { count: whole });
}

// the rows of a level: its tables, a cycle headed by a row of its own with its tables one step in
function levelRowListBuild(order, level, { word }) {
  const tableBy = new Map(order.tableList.map((table) => [table.logical, table]));
  const rowList = [];
  for (const group of order.groupList.filter((one) => one.level === level)) {
    if (group.isCycle) {
      rowList.push({ id: `cycle:${group.id}`, link: cyclePathOf(group.id), data: { title: cycleTitleOf(group, word), text: word('{count} lookups deferred', { count: group.deferList.length }), icon: 'refresh', tone: 'amber', statusTone: 'amber' } });
    }
    for (const logical of group.tableList) {
      const table = tableBy.get(logical);
      rowList.push({ id: `table:${logical}`, level: group.isCycle ? 1 : 0, link: group.isCycle ? cyclePathOf(group.id) : `table:${logical}`,
        // a table looking itself up is a cycle of one table: the mark of a cycle
        data: { title: tableLabelOf(table), text: tableTextOf(table, word), icon: table.isSelf ? 'refresh' : 'table', tone: group.isCycle || table.isSelf ? 'amber' : 'blue', statusTone: table.isSelf ? 'amber' : undefined } });
    }
  }
  return rowList;
}

function levelBlockBuild(order, levelInfo, { word, rowMax }) {
  const level = levelInfo.level;
  const tone = LEVEL_TONE_LIST[level % LEVEL_TONE_LIST.length];
  return { id: `level:${level}`, tone, column: level, rowMax, moreLink: levelPathOf(level),
    head: { link: levelPathOf(level), data: { title: word('Level {number}', { number: level + 1 }), icon: 'layers', tone,
      text: [word('{count} tables', { count: levelInfo.tableCount }), level === 0 ? word('nothing to wait for') : ''].filter(Boolean).join(' · ') } },
    rowList: levelRowListBuild(order, level, { word }) };
}

// the lookups drawn on the board: between two levels, from what is looked up to what looks it up. A
// table of a cycle is drawn under the row of its cycle, which stands for it: a line ends there
export function tableOrderLineList(order) {
  const tableBy = new Map(order.tableList.map((table) => [table.logical, table]));
  const rowOf = (logical) => (tableBy.get(logical).isInCycle ? `cycle:${tableBy.get(logical).group}` : `table:${logical}`);
  const lineBy = new Map();
  for (const edge of order.edgeList) {
    if (edge.isSelf || tableBy.get(edge.source).level === tableBy.get(edge.target).level) continue;
    const [source, target] = [rowOf(edge.target), rowOf(edge.source)];
    lineBy.set(`${source}>${target}`, { id: `lookup:${source}>${target}`, source, target, style: BOARD_LINE });
  }
  return [...lineBy.values()];
}

// the levels of a row of the view Levels: past this many, the next level starts a new row
export const LEVEL_PER_ROW = 5;

// rowMax: the tables a block shows (a picture shows them all: nothing in it opens the rest)
export function tableOrderBoardBuild(order, { word = wordPlain, isLineShown = false, rowMax = LEVEL_ROW_MAX } = {}) {
  const blockList = order.levelList.map((levelInfo) => levelBlockBuild(order, levelInfo, { word, rowMax }));
  if (!isLineShown) return blockBoardBuild({ blockList, isLineShown: false, gridColumnCount: LEVEL_PER_ROW });
  return blockBoardBuild({ blockList, lineList: tableOrderLineList(order), isLineShown: true });
}

export function tableOrderLevelBuild(order, level, { word = wordPlain } = {}) {
  const levelInfo = order.levelList.find((one) => one.level === level);
  if (!levelInfo) return null;
  return blockBoardBuild({ blockList: [levelBlockBuild(order, levelInfo, { word, rowMax: Infinity })], isLineShown: false });
}

// one cycle: its tables one under another in the order they are written, a line per lookup between them
export function tableOrderCycleBuild(order, groupId, { word = wordPlain } = {}) {
  const group = order.groupList.find((one) => one.id === groupId);
  if (!group) return null;
  // a narrowed order (tableOrderNarrow): the cycle is said whole, its tables out of the scope drawn as outside
  const tableBy = new Map((order.tableListWhole ?? order.tableList).map((table) => [table.logical, table]));
  const memberList = group.tableListWhole ?? group.tableList;
  const memberSet = new Set(memberList);
  const inSet = new Set(group.tableList);
  const nodes = memberList.map((logical, index) => {
    const table = tableBy.get(logical) ?? { logical };
    const isOutside = !inSet.has(logical);
    return { id: `table:${logical}`, renderer: { type: 'card-note' }, link: `table:${logical}`, position: { x: 0, y: index * CYCLE_ROW_STEP }, size: { width: CYCLE_CARD_WIDTH, height: 'auto' },
      data: { title: `${index + 1}. ${tableLabelOf(table)}`, text: [table.logical, table.isSelf ? word('looks itself up') : '', isOutside ? word('outside the scope') : ''].filter(Boolean).join(' · '), tone: isOutside ? 'slate' : 'amber' }, handles: CYCLE_HANDLE_LIST };
  });
  const connections = (order.edgeListWhole ?? order.edgeList).filter((edge) => !edge.isSelf && memberSet.has(edge.source) && memberSet.has(edge.target)).map((edge) => {
    const columnText = edge.columnList.map((column) => column.name || column.logical).join(', ');
    // a line goes from the table looked up to the table looking it up: down at the left when the lookup
    // is written with its row, up at the right, dashed, when it waits for a table written later
    const side = edge.isDeferred ? 'defer' : 'kept';
    return { id: `lookup:${edge.source}>${edge.target}`, source: { nodeId: `table:${edge.target}`, handleId: `${side}-out` }, target: { nodeId: `table:${edge.source}`, handleId: `${side}-in` },
      ...(edge.isDeferred ? { style: DEFER_STYLE } : {}), label: { text: edge.isDeferred ? word('{column}: deferred', { column: columnText }) : columnText, position: 0.5 } };
  });
  // a table looking itself up: a loop at its right, out of it and back into it, dashed (written in a second pass)
  for (const edge of (order.edgeListWhole ?? order.edgeList).filter((one) => one.isSelf && memberSet.has(one.source))) {
    const columnText = edge.columnList.map((column) => column.name || column.logical).join(', ');
    connections.push({ id: `self:${edge.source}`, source: { nodeId: `table:${edge.source}`, handleId: 'defer-out' }, target: { nodeId: `table:${edge.source}`, handleId: 'defer-in' },
      style: DEFER_STYLE, label: { text: word('{column}: itself', { column: columnText }), position: 0.5 } });
  }
  return { defaults: DEFAULTS, nodes, connections };
}

// ---------- the swimlanes: a lane per level, top to bottom, the tables of a level small labels in it

// every label stands in a slot of one width, the slots of every row of every lane at the same places: the
// gaps between two labels line up from lane to lane, and a line goes down one of them past the rows between
// its ends (swimlane-arrange.js)
const LANE_CARD_WIDTH = 200;
const LANE_CARD_HEIGHT = 40;
const LANE_SLOT_GAP = 44;
// the slots of a row of a lane, and the tables of a row of a cycle, before the next row starts
export const LANE_ROW_MAX = 6;
const CYCLE_ROW_MAX = 4;
const LANE_PAD = 18;
const LANE_LABEL_WIDTH = 170;
// between two lanes, and between two rows of a lane, at least: the gaps grow with the lines turning in them
const LANE_GAP = 28;
const LANE_ROW_GAP = 26;
const CYCLE_PAD = 10;
const LANE_LINE_STYLE = { stroke: '#94a3b8', strokeWidth: 1.25 };
const CYCLE_LINE_STYLE = { stroke: '#d97706', strokeWidth: 1.5 };
// a table: a line to a table it looks up leaves at its top and enters at the bottom of that table; the
// lines between the tables of a cycle leave and enter at their bottom, beside, under the row
const LANE_HANDLE_LIST = [
  { id: 'up', direction: 'out', anchor: { side: 'top' }, isMarkerHidden: true },
  { id: 'down', direction: 'in', anchor: { side: 'bottom' }, isMarkerHidden: true },
  { id: 'loop-out', direction: 'out', anchor: { side: 'bottom', offset: 0.25 }, isMarkerHidden: true },
  { id: 'loop-in', direction: 'in', anchor: { side: 'bottom', offset: 0.75 }, isMarkerHidden: true },
];

// how many lines the view of the lanes would draw between levels
export const tableOrderLaneLineCount = (order) => order.edgeList.filter((edge) => !edge.isSelf && !edge.isInGroup).length;

// where each thing of a level stands in its lane: { place: [{ group, row, slot, rowCount, slotCount }], rowCount }.
// A table takes a slot; a cycle its head and a slot per table, its tables CYCLE_ROW_MAX a row under the
// head's row one slot in; a cycle of several rows starts a row and ends it. A row is LANE_ROW_MAX slots
export function laneSlotPlace(groupList) {
  const placeList = [];
  let row = 0;
  let slot = 0;
  for (const group of groupList) {
    const count = group.isCycle ? group.tableList.length : 1;
    const slotCount = group.isCycle ? 1 + Math.min(count, CYCLE_ROW_MAX) : 1;
    const rowCount = group.isCycle ? Math.ceil(count / CYCLE_ROW_MAX) : 1;
    if (slot > 0 && (slot + slotCount > LANE_ROW_MAX || rowCount > 1)) {
      row += 1;
      slot = 0;
    }
    placeList.push({ group, row, slot, rowCount, slotCount });
    if (rowCount > 1) {
      row += rowCount - 1;
      slot = LANE_ROW_MAX;
    } else slot += slotCount;
  }
  return { placeList, rowCount: placeList.length ? Math.max(...placeList.map((one) => one.row + one.rowCount)) : 1 };
}

// A lane per level (its label at its left), the tables of the level as small labels in it, a cycle a
// group of its own in its lane, headed by what it is. A line from each table to each table it looks up
// in an earlier level (from its top to the bottom of that table), between the labels, never through one;
// the lines between the tables of a cycle under its rows, in the look of a cycle, the deferred ones dashed.
// isLineShown: the lines between levels drawn (too many are not read: tableOrderLaneLineCount)
export function tableOrderLaneBuild(order, { word = wordPlain, isLineShown = true } = {}) {
  const tableBy = new Map(order.tableList.map((table) => [table.logical, table]));
  const laneNodeList = [];
  const groupNodeList = [];
  const nodes = [];
  const connections = [];
  const contentX = LANE_PAD + LANE_LABEL_WIDTH + LANE_PAD;
  const slotX = (slot) => contentX + slot * (LANE_CARD_WIDTH + LANE_SLOT_GAP);
  const cardOf = (logical, x, y, tone) => {
    const table = tableBy.get(logical);
    return { id: `table:${logical}`, renderer: { type: 'card-brief' }, link: `table:${logical}`, position: { x, y }, size: { width: LANE_CARD_WIDTH, height: LANE_CARD_HEIGHT },
      data: { title: tableLabelOf(table), icon: table.isSelf ? 'refresh' : 'table', tone: table.isSelf ? 'amber' : tone, statList: [table.name ? table.logical : '', table.isSelf ? word('looks itself up') : '', ...outsideTextListOf(table, word)].filter(Boolean) }, handles: LANE_HANDLE_LIST };
  };
  let y = 0;
  let slotMax = 1;
  for (const levelInfo of order.levelList) {
    const level = levelInfo.level;
    const tone = LEVEL_TONE_LIST[level % LEVEL_TONE_LIST.length];
    const { placeList, rowCount } = laneSlotPlace(order.groupList.filter((group) => group.level === level));
    const top = y;
    const rowY = (row) => top + LANE_PAD + row * (LANE_CARD_HEIGHT + LANE_ROW_GAP);
    for (const { group, row, slot, rowCount: groupRowCount, slotCount } of placeList) {
      slotMax = Math.max(slotMax, slot + slotCount);
      if (!group.isCycle) {
        nodes.push(cardOf(group.tableList[0], slotX(slot), rowY(row), tone));
        continue;
      }
      const left = slotX(slot) - CYCLE_PAD;
      const blockTop = rowY(row) - CYCLE_PAD;
      groupNodeList.push({ id: `cycle:${group.id}`, renderer: { type: 'color-block' }, position: { x: left, y: blockTop },
        size: { width: slotX(slot + slotCount - 1) + LANE_CARD_WIDTH + CYCLE_PAD - left, height: rowY(row + groupRowCount - 1) + LANE_CARD_HEIGHT + CYCLE_PAD - blockTop }, data: { tone: 'amber', itemList: [] }, handles: [] });
      nodes.push({ id: `cycle-head:${group.id}`, renderer: { type: 'card-icon' }, link: cyclePathOf(group.id), position: { x: slotX(slot), y: rowY(row) }, size: { width: LANE_CARD_WIDTH, height: LANE_CARD_HEIGHT },
        data: { title: cycleTitleOf(group, word), text: word('{count} lookups deferred', { count: group.deferList.length }), icon: 'refresh', tone: 'amber', isFocus: true }, handles: [] });
      group.tableList.forEach((logical, index) => {
        nodes.push(cardOf(logical, slotX(slot + 1 + (index % CYCLE_ROW_MAX)), rowY(row + Math.floor(index / CYCLE_ROW_MAX)), 'amber'));
      });
    }
    const height = LANE_PAD * 2 + rowCount * LANE_CARD_HEIGHT + (rowCount - 1) * LANE_ROW_GAP;
    laneNodeList.push({ id: `lane:${level}`, renderer: { type: 'color-block' }, position: { x: 0, y: top }, size: { width: 0, height }, data: { tone, itemList: [] }, handles: [] });
    nodes.push({ id: `lane-head:${level}`, renderer: { type: 'card-icon' }, link: levelPathOf(level), position: { x: LANE_PAD - 4, y: rowY(0) }, size: { width: LANE_LABEL_WIDTH, height: LANE_CARD_HEIGHT },
      data: { title: word('Level {number}', { number: level + 1 }), text: [word('{count} tables', { count: levelInfo.tableCount }), level === 0 ? word('nothing to wait for') : ''].filter(Boolean).join(' · '), icon: 'layers', tone, isFocus: true }, handles: [] });
    y = top + height + LANE_GAP;
  }
  // the lanes as wide as the widest of them
  for (const lane of laneNodeList) lane.size.width = slotX(slotMax) - LANE_SLOT_GAP + LANE_PAD;
  for (const edge of order.edgeList) {
    if (!tableBy.has(edge.source) || !tableBy.has(edge.target)) continue;
    const columnText = edge.columnList.map((column) => column.name || column.logical).join(', ');
    if (edge.isSelf) {
      // a table looking itself up: a loop under its label, out of it and back into it, in the look of a cycle
      connections.push({ id: `self:${edge.source}`, source: { nodeId: `table:${edge.source}`, handleId: 'loop-out' }, target: { nodeId: `table:${edge.source}`, handleId: 'loop-in' },
        style: { ...CYCLE_LINE_STYLE, strokeDasharray: '5 4' }, label: { text: word('{column}: itself', { column: columnText }), position: 0.5 } });
    } else if (edge.isInGroup) {
      connections.push({ id: `loop:${edge.source}>${edge.target}`, source: { nodeId: `table:${edge.source}`, handleId: 'loop-out' }, target: { nodeId: `table:${edge.target}`, handleId: 'loop-in' },
        style: edge.isDeferred ? { ...CYCLE_LINE_STYLE, strokeDasharray: '5 4' } : CYCLE_LINE_STYLE, label: { text: edge.isDeferred ? word('{column}: deferred', { column: columnText }) : columnText, position: 0.5 } });
    } else if (isLineShown) {
      connections.push({ id: `lookup:${edge.source}>${edge.target}`, source: { nodeId: `table:${edge.source}`, handleId: 'up' }, target: { nodeId: `table:${edge.target}`, handleId: 'down' }, style: LANE_LINE_STYLE });
    }
  }
  // the lanes behind the cycles, the cycles behind their tables; the rows moved apart for the lines, which
  // go between the labels
  return swimlaneArrange({ defaults: DEFAULTS, nodes: [...laneNodeList, ...groupNodeList, ...nodes], connections }, { gapMin: LANE_ROW_GAP, fenceRight: LANE_PAD - 4 + LANE_LABEL_WIDTH });
}

// ---------- the matrix: a row and a column per table, in the order they are migrated in

// A cell where the table of its row looks up the table of its column (red: deferred to a second pass; amber
// with a loop on the diagonal, isLoop of card-matrix: a table looking itself up; the
// count of columns beside its dot when more than one), the columns in its title; so every lookup but those
// of a cycle stands under the diagonal. A thick line before the first table of a level; a cycle a band of its
// rows and of its columns, a cross lighter where they meet (card-matrix of the framework)
export function tableOrderMatrixBuild(order, { word = wordPlain } = {}) {
  const tableList = [...order.tableList].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  const tableBy = new Map(tableList.map((table) => [table.logical, table]));
  const cycleOf = new Map(order.groupList.filter((group) => group.isCycle).flatMap((group) => group.tableList.map((logical) => [logical, group.id])));
  const itemOf = (table, index, isColumn) => ({
    id: table.logical, label: isColumn ? `${index + 1} ${tableLabelOf(table)}` : `${index + 1}. ${tableLabelOf(table)}`,
    title: [tableLabelOf(table), table.name ? table.logical : '', word('Level {number}', { number: table.level + 1 })].filter(Boolean).join(' · '),
    link: `table:${table.logical}`, tone: LEVEL_TONE_LIST[table.level % LEVEL_TONE_LIST.length],
    ...(index > 0 && table.level !== tableList[index - 1].level ? { isGroupStart: true } : {}),
    ...(cycleOf.has(table.logical) ? { band: { id: cycleOf.get(table.logical), tone: 'amber' } } : {}),
  });
  const cellList = order.edgeList.filter((edge) => tableBy.has(edge.source) && tableBy.has(edge.target)).map((edge) => {
    const columnText = edge.columnList.map((column) => (column.name ? `${column.name} (${column.logical})` : column.logical)).join(', ');
    if (edge.isSelf) return { row: edge.source, column: edge.target, tone: 'amber', isLoop: true, title: `${tableLabelOf(tableBy.get(edge.source))}: ${word('looks itself up')}: ${columnText}` };
    return { row: edge.source, column: edge.target, ...(edge.isDeferred ? { tone: 'red' } : {}), ...(edge.columnList.length > 1 ? { mark: String(edge.columnList.length) } : {}),
      title: `${tableLabelOf(tableBy.get(edge.source))} → ${tableLabelOf(tableBy.get(edge.target))}: ${columnText}${edge.isDeferred ? ` (${word('deferred')})` : ''}` };
  });
  const data = { title: word('Matrix of the lookups'), subtitle: word('{count} tables', { count: tableList.length }), tone: 'blue', rowAxisLabel: word('Looks up'), columnAxisLabel: word('Looked up'),
    rowList: tableList.map((table, index) => itemOf(table, index, false)), columnList: tableList.map((table, index) => itemOf(table, index, true)), cellList, isDiagonalMarked: true, cellSize: 24 };
  return { nodes: [{ id: 'matrix', renderer: { type: 'card-matrix' }, position: { x: 0, y: 0 }, size: { width: cardMatrixWidthGet(data), height: 'auto' }, data, handles: [] }], connections: [] };
}

// the views of an order as pictures, for a file: Levels (every table of a level shown), With lookups (when
// offered), Swimlanes. [{ id, picture }]
export function tableOrderPictureListBuild(order, { word = wordPlain } = {}) {
  const lineCount = tableOrderLineList(order).length;
  return [
    { id: 'level', picture: diagramPictureOf(tableOrderBoardBuild(order, { word, rowMax: Infinity })) },
    ...(lineCount > 0 && lineCount <= LINE_COUNT_MAX ? [{ id: 'lookup', picture: diagramPictureOf(tableOrderBoardBuild(order, { word, isLineShown: true, rowMax: Infinity })) }] : []),
    { id: 'lane', picture: diagramPictureOf(tableOrderLaneBuild(order, { word, isLineShown: tableOrderLaneLineCount(order) <= LINE_COUNT_MAX })) },
  ];
}

// ---------- narrowed by a table scope (doc/dmt_core_scope.md#narrowing-a-view)

// An order narrowed to the tables a scope keeps (logicalSet: a Set of logical names; none: the order as
// it is). The same shape, so every view draws it: its levels numbered as in the whole (a level of no
// table of the scope is not drawn, the gap in the numbers says so), each table saying the tables out of
// the scope it looks up and is looked up by (outsideLookupList, outsideLookedUpByList: never silently
// dropped), a cycle with tables out of the scope keeping them (outsideList; tableListWhole, edgeListWhole,
// tableListWhole of the order) so its scene still draws it whole. narrow: { tableCount, tableTotal }
export function tableOrderNarrow(order, logicalSet) {
  if (!logicalSet) return order;
  const isIn = (logical) => logicalSet.has(logical);
  const tableBy = new Map(order.tableList.map((table) => [table.logical, table]));
  const outsideOf = (logical) => ({ logical, name: tableBy.get(logical)?.name ?? '' });
  const outsideListOf = (logicalList) => [...new Set(logicalList)].map(outsideOf);
  const tableList = order.tableList.filter((table) => isIn(table.logical)).map((table) => ({
    ...table,
    outsideLookupList: outsideListOf(order.edgeList.filter((edge) => !edge.isSelf && edge.source === table.logical && !isIn(edge.target)).map((edge) => edge.target)),
    outsideLookedUpByList: outsideListOf(order.edgeList.filter((edge) => !edge.isSelf && edge.target === table.logical && !isIn(edge.source)).map((edge) => edge.source)),
  }));
  const groupList = order.groupList.filter((group) => group.tableList.some(isIn))
    .map((group) => ({ ...group, tableList: group.tableList.filter(isIn), tableListWhole: group.tableList, outsideList: outsideListOf(group.tableList.filter((logical) => !isIn(logical))) }));
  const groupIdSet = new Set(groupList.map((group) => group.id));
  const levelList = order.levelList.map((levelInfo) => ({ ...levelInfo, groupList: (levelInfo.groupList ?? []).filter((id) => groupIdSet.has(id)), tableCount: tableList.filter((table) => table.level === levelInfo.level).length }))
    .filter((levelInfo) => levelInfo.tableCount > 0);
  return { ...order, tableList, groupList, levelList, edgeList: order.edgeList.filter((edge) => isIn(edge.source) && isIn(edge.target)),
    tableListWhole: order.tableList, edgeListWhole: order.edgeList, narrow: { tableCount: tableList.length, tableTotal: order.tableList.length } };
}

export function tableOrderProviderBuild(order, { word = wordPlain, act, signature, title = '' } = {}) {
  const sceneByPath = new Map();
  const cycleList = order.groupList.filter((one) => one.isCycle);
  const lineCount = tableOrderLineList(order).length;
  const cycleLabelOf = (group) => word('Cycle: {list}', { list: group.tableList.slice(0, 3).map((logical) => tableLabelOf(order.tableList.find((one) => one.logical === logical))).join(', ') + (group.tableList.length > 3 ? '…' : '') });
  const levelLabelOf = (level) => word('Level {number}', { number: level + 1 });
  const sceneOf = (path) => {
    if (sceneByPath.has(path)) return sceneByPath.get(path);
    let scene = null;
    // narrowed to a scope that keeps none of its tables: the view says so, in its place
    if (path === TABLE_ORDER_ROOT && order.narrow && order.narrow.tableCount === 0) {
      const diagram = blockBoardBuild({ isLineShown: false, blockList: [{ id: 'none', tone: 'slate', rowList: [],
        head: { data: { title: word('Nothing in the scope chosen'), text: word('None of its {total} tables is in the scope chosen', { total: order.narrow.tableTotal }), icon: 'filter', tone: 'slate' } } }] });
      scene = { path, label: title || word('Migration order'), diagram };
      sceneByPath.set(path, scene);
      return scene;
    }
    if (path === TABLE_ORDER_ROOT) {
      const viewList = [{ id: 'level', label: word('Levels'), description: word('A block per level, in the order they are migrated in, row after row'), diagram: tableOrderBoardBuild(order, { word }) }];
      if (lineCount > 0 && lineCount <= LINE_COUNT_MAX) viewList.push({ id: 'lookup', label: word('With lookups'), description: word('The levels left to right, a line from each table looked up to the table looking it up'), diagram: tableOrderBoardBuild(order, { word, isLineShown: true }) });
      // made when first shown: a large order makes many cards
      const isLaneLineShown = tableOrderLaneLineCount(order) <= LINE_COUNT_MAX;
      let laneDiagram = null;
      viewList.push({ id: 'lane', label: word('Swimlanes'),
        description: isLaneLineShown ? word('A lane per level, top to bottom: a line from each table to each table it looks up in an earlier level; a cycle a group, its lookups under its tables')
          : word('A lane per level, top to bottom; the lines between levels are too many to be read, and left out'),
        get diagram() { laneDiagram ??= tableOrderLaneBuild(order, { word, isLineShown: isLaneLineShown }); return laneDiagram; } });
      if (order.tableList.length <= MATRIX_TABLE_MAX) {
        let matrixDiagram = null;
        viewList.push({ id: 'matrix', label: word('Matrix'),
          description: word('A row and a column per table, in the order they are migrated in: a dot where the row looks the column up (red: deferred); thick lines divide the levels, a cycle is a cross'),
          get diagram() { matrixDiagram ??= tableOrderMatrixBuild(order, { word }); return matrixDiagram; } });
      }
      scene = { path, label: title || word('Migration order'), viewDefault: 'level', viewList };
    }
    const levelMatch = path.match(/^\/order\/level-(\d+)$/);
    if (levelMatch) {
      const diagram = tableOrderLevelBuild(order, Number(levelMatch[1]) - 1, { word });
      if (diagram) scene = { path, label: levelLabelOf(Number(levelMatch[1]) - 1), diagram };
    }
    const cycleMatch = path.match(/^\/order\/cycle-([^/]+)$/);
    const group = cycleMatch ? cycleList.find((one) => one.id === cycleMatch[1]) : null;
    if (group) scene = { path, label: cycleLabelOf(group), diagram: tableOrderCycleBuild(order, group.id, { word }) };
    sceneByPath.set(path, scene);
    return scene;
  };
  return {
    signature,
    root: TABLE_ORDER_ROOT,
    title,
    labelGet: (path) => sceneOf(path)?.label ?? path,
    childListGet: (path) => (path === TABLE_ORDER_ROOT ? [
      ...order.levelList.map((one) => ({ path: levelPathOf(one.level), label: levelLabelOf(one.level), description: word('{count} tables', { count: one.tableCount }) })),
      ...cycleList.map((one) => ({ path: cyclePathOf(one.id), label: cycleLabelOf(one), description: word('a cycle') })),
    ] : []),
    sceneGet: (path) => sceneOf(path),
    // a table opens what was read of it: the page answers
    linkOpen: (link) => {
      if (!act?.tableOpen || !String(link).startsWith('table:')) return false;
      act.tableOpen(String(link).slice(6));
      return true;
    },
  };
}
