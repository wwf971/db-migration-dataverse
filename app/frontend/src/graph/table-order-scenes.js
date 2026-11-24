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
//   /order/level-{n}     one level whole: every table of it, in rows (a level of more tables than the
//                        board shows opens it)
//   /order/cycle-{id}    one cycle: its tables as cards one under another, in the order they are written.
//                        At their left, a line per lookup written with its row (down, from the table
//                        looked up to the table looking it up); at their right, dashed, a line per lookup
//                        deferred (up: the table looked up is written later, so the lookup waits)
// Every segment of a path is a scene, so the path bar of the viewport names each.
//
// tableOrderProviderBuild(order, { word, act, signature }) answers the provider; act: { tableOpen(logical) }.
import { BOARD_LINE, blockBoardBuild } from './block-board.js';

export const TABLE_ORDER_ROOT = '/order';
export const levelPathOf = (level) => `${TABLE_ORDER_ROOT}/level-${level + 1}`;
export const cyclePathOf = (id) => `${TABLE_ORDER_ROOT}/cycle-${id}`;
// the tables a block of the board shows before it says how many more there are
export const LEVEL_ROW_MAX = 14;
// past this many lookups between levels, the view with lines is not offered: nothing would be read
export const LINE_COUNT_MAX = 160;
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

// what a row says after the name of its table
function tableTextOf(table, word) {
  return [table.name ? table.logical : '', table.isSelf ? word('looks itself up') : '', table.isIntersect ? word('N:N') : ''].filter(Boolean).join(' · ');
}

// the rows of a level: its tables, a cycle headed by a row of its own with its tables one step in
function levelRowListBuild(order, level, { word }) {
  const tableBy = new Map(order.tableList.map((table) => [table.logical, table]));
  const rowList = [];
  for (const group of order.groupList.filter((one) => one.level === level)) {
    if (group.isCycle) {
      rowList.push({ id: `cycle:${group.id}`, link: cyclePathOf(group.id), data: { title: word('Cycle of {count} tables', { count: group.tableList.length }), text: word('{count} lookups deferred', { count: group.deferList.length }), icon: 'refresh', tone: 'amber', statusTone: 'amber' } });
    }
    for (const logical of group.tableList) {
      const table = tableBy.get(logical);
      rowList.push({ id: `table:${logical}`, level: group.isCycle ? 1 : 0, link: group.isCycle ? cyclePathOf(group.id) : `table:${logical}`,
        data: { title: tableLabelOf(table), text: tableTextOf(table, word), icon: 'table', tone: group.isCycle ? 'amber' : 'blue', statusTone: table.isSelf ? 'amber' : undefined } });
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

export function tableOrderBoardBuild(order, { word = wordPlain, isLineShown = false } = {}) {
  const blockList = order.levelList.map((levelInfo) => levelBlockBuild(order, levelInfo, { word, rowMax: LEVEL_ROW_MAX }));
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
  const tableBy = new Map(order.tableList.map((table) => [table.logical, table]));
  const memberSet = new Set(group.tableList);
  const nodes = group.tableList.map((logical, index) => {
    const table = tableBy.get(logical);
    return { id: `table:${logical}`, renderer: { type: 'card-note' }, link: `table:${logical}`, position: { x: 0, y: index * CYCLE_ROW_STEP }, size: { width: CYCLE_CARD_WIDTH, height: 'auto' },
      data: { title: `${index + 1}. ${tableLabelOf(table)}`, text: [table.logical, table.isSelf ? word('looks itself up') : ''].filter(Boolean).join(' · '), tone: 'amber' }, handles: CYCLE_HANDLE_LIST };
  });
  const connections = order.edgeList.filter((edge) => !edge.isSelf && memberSet.has(edge.source) && memberSet.has(edge.target)).map((edge) => {
    const columnText = edge.columnList.map((column) => column.name || column.logical).join(', ');
    // a line goes from the table looked up to the table looking it up: down at the left when the lookup
    // is written with its row, up at the right, dashed, when it waits for a table written later
    const side = edge.isDeferred ? 'defer' : 'kept';
    return { id: `lookup:${edge.source}>${edge.target}`, source: { nodeId: `table:${edge.target}`, handleId: `${side}-out` }, target: { nodeId: `table:${edge.source}`, handleId: `${side}-in` },
      ...(edge.isDeferred ? { style: DEFER_STYLE } : {}), label: { text: edge.isDeferred ? word('{column}: deferred', { column: columnText }) : columnText, position: 0.5 } };
  });
  return { defaults: DEFAULTS, nodes, connections };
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
    if (path === TABLE_ORDER_ROOT) {
      const viewList = [{ id: 'level', label: word('Levels'), description: word('A block per level, in the order they are migrated in, row after row'), diagram: tableOrderBoardBuild(order, { word }) }];
      if (lineCount > 0 && lineCount <= LINE_COUNT_MAX) viewList.push({ id: 'lookup', label: word('With lookups'), description: word('The levels left to right, a line from each table looked up to the table looking it up'), diagram: tableOrderBoardBuild(order, { word, isLineShown: true }) });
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
