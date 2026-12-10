// The scenes of the two basic things of a check action after its tables
// (doc/chk_impl_ui.md#the-scenes-of-rows-found-by-and-rows-checked): **how a row of the source finds its row** and **which rows of each side are checked**,
// each drawn as the query it is, read only, under the scene of its action. The label of each in the scene
// of the action (Rows found by, Rows of the source checked, Rows of the target checked) leads there, as do
// the lines and nodes drawing it; what changes it is a command (its form, the same id, a condition added),
// asked by the + of the bar or a right-click, never a click (the user, 2026-12-10).
//
//   /plan/actions/{id}/rows:found-by   the pairs of columns a row is found by: the column of the source
//                                      (through its steps) and the column of the target, held together
//                                      as a key holds them, joined as the expression says (a key: AND),
//                                      into 対応している行と判定; what no single row means, beside it
//   /plan/actions/{id}/rows:source     the conditions on the columns of the source table, joined by
//   /plan/actions/{id}/rows:target     their groups, into the rows checked (of a row count: counted); the
//                                      set of rows the source reads first, joined to them by AND
//
// Drawn as the scene of a column is (graph/check-pipeline-drawing.js).
//
//   rowsSegmentOf(kind)                         the last segment of the path of each: identify | filter | targetFilter
//   rowsSceneBuild(plan, action, segment, { word })   { label, title, diagram }, or null
//   identifyTreeOf(identify, source, target)    how a row is found as a logic expression of pairs of columns
//
// Pure: no store, no api (tests/check.test.mjs).
import { logicIsEmpty, logicIsGroup, logicLeafList, logicMap } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { etlStepNodeBuild } from '../etl/etl-diagram.js';
import { conditionText } from '../etl/etl-op.js';
import { rowSetText, sideOf, tableOf } from '../view/check-data.js';
import { valueEqualText } from './check-column-scene.js';
import { PIPE_MAP_ROW_MAX, pipeColumnCardOf, pipelineDrawingBuild } from './check-pipeline-drawing.js';
import { typeLabelOf } from './mig-map-scenes.js';

// the segments, after the path of the action: never the logical name of a column (none holds a colon)
export const ROWS_SEGMENT = { identify: 'rows:found-by', filter: 'rows:source', targetFilter: 'rows:target' };
export const rowsSegmentOf = (kind) => ROWS_SEGMENT[kind];
const KIND_BY_SEGMENT = Object.fromEntries(Object.entries(ROWS_SEGMENT).map(([kind, segment]) => [segment, kind]));
// the segments an action has: a row count finds no rows, it counts those of each side
export const rowsSegmentListOf = (action) => (action.kind === 'row-count' ? [ROWS_SEGMENT.filter, ROWS_SEGMENT.targetFilter] : Object.values(ROWS_SEGMENT));

// How a row of the source finds its row (doc/chk_impl_action.md#how-a-row-finds-its-row: a query answering
// exactly one row of the target), as a logic expression whose leaves are pairs of columns { source,
// target, stepList? }: the same id of both tables (guid), a key of one or several columns (all of them:
// AND), or an expression of its own. Leaves naming a column a table no longer has are left out
export function identifyTreeOf(identify, source, target) {
  const has = (table, logical) => Boolean(logical) && (table.columnList ?? []).some((column) => column.logical === logical);
  const idOf = (table) => table.primaryId ?? (table.columnList ?? []).find((column) => column.isPrimaryId)?.logical;
  const prune = (node) => {
    if (!node) return null;
    if (!logicIsGroup(node)) return has(source, node.source) && has(target, node.target) ? node : null;
    const itemList = (node.itemList ?? []).map(prune).filter(Boolean);
    return itemList.length ? { ...node, itemList } : null;
  };
  if (identify?.by === 'expression') return prune(identify.expression);
  if (identify?.by === 'key') {
    const pairList = (identify.columnList ?? []).map((one) => ({ source: one.source, target: one.target, stepList: one.stepList }));
    return prune(pairList.length === 1 ? pairList[0] : { op: 'and', itemList: pairList });
  }
  return prune({ source: idOf(source), target: idOf(target), isId: true });
}

export function rowsSceneBuild(plan, action, segment, { word = (text) => text } = {}) {
  const kind = KIND_BY_SEGMENT[segment];
  if (!kind || !rowsSegmentListOf(action).includes(segment)) return null;
  const isCompare = action.kind !== 'row-count';
  const resolved = action.resolved ?? {};
  const tableBy = { source: tableOf(plan, action, 'source'), target: tableOf(plan, action, 'target') };
  const tableNameOf = (side) => tableBy[side]?.name || tableBy[side]?.logical || sideOf(action, side).table || '';
  const partBy = new Map();
  const part = (id, node, band) => { if (!partBy.has(id)) partBy.set(id, { ...node, id, band }); return id; };
  // a column of a side: its table, its logical name, its type
  const columnCard = (side, logical, band) => {
    const column = (tableBy[side]?.columnList ?? []).find((one) => one.logical === logical);
    return part(`${side}:column:${logical}`, pipeColumnCardOf({ title: column?.name || logical, tag: word(side === 'source' ? 'Source' : 'Target'), tone: side === 'source' ? 'blue' : 'green',
      text: [tableNameOf(side), logical, word(typeLabelOf(column?.type))].filter(Boolean).join(' · ') }), band);
  };
  const noteList = [];

  // ---- how a row finds its row
  if (kind === 'identify') {
    const identify = resolved.identify ?? action.identify;
    const label = word('Rows found by');
    if (!tableBy.source || !tableBy.target) return { label, title: label, diagram: pipelineDrawingBuild({ partBy, noteList: [{ head: word('Nothing to draw'), text: word('A table of the action is not in its database as read.') }], word }) };
    let leafIndex = 0;
    const tree = logicMap(identifyTreeOf(identify, tableBy.source, tableBy.target), (pair) => {
      const index = leafIndex++;
      const stepList = (pair.stepList ?? []).filter((step) => step.op !== 'abandon');
      const topPath = [columnCard('source', pair.source, 'top'), ...stepList.map((step, at) => part(`source:step:${index}:${at}`, etlStepNodeBuild(step, '', { word, rowMax: PIPE_MAP_ROW_MAX }), 'top'))];
      return { topPath, bottomPath: [columnCard('target', pair.target, 'bottom')],
        title: `＝ ${word(pair.isId ? 'the same id' : stepList.length ? 'the same value, after steps' : 'the same value')}`,
        text: pair.isId ? valueEqualText('Uniqueidentifier', word, { isShort: true }) : word('As a key: a text, trimmed, whatever the case') };
    });
    if (action.identify?.from === 'table-map') noteList.push({ head: word('Taken from'), text: word('the table map {table}: written into the action when it is changed here', { table: action.identify.table ?? action.identify.map ?? '' }) });
    noteList.push({ head: word('When no single row is found'), text: word('No row of the target: missing. Several rows: ambiguous. The values it is asked with empty: the row cannot be judged.') });
    if (!tree) noteList.unshift({ head: word('Nothing to draw'), text: word('A column it names is not in its table: the action is left out until it is.'), tone: 'amber' });
    const leafList = tree ? logicLeafList(tree) : [];
    return { label, title: label, diagram: pipelineDrawingBuild({ partBy, leafList, tree, result: { title: word('judged its row'), text: word('Exactly one row of the target: its row.'), tone: 'green' }, noteList, word }) };
  }

  // ---- which rows of a side are checked (of a row count: counted)
  const side = kind === 'filter' ? 'source' : 'target';
  const label = word(isCompare ? (side === 'source' ? 'Rows of the source checked' : 'Rows of the target checked') : (side === 'source' ? 'Rows of the source counted' : 'Rows of the target counted'));
  const filter = resolved[kind] ?? action[kind];
  const rowSet = isCompare && side === 'source' ? resolved.rowSet ?? action.rowSet ?? null : null;
  const table = tableBy[side];
  const tableCard = () => part(`${side}:table`, pipeColumnCardOf({ title: tableNameOf(side), tag: word(side === 'source' ? 'Source' : 'Target'), tone: side === 'source' ? 'blue' : 'green',
    text: table?.logical ?? '' }), 'top');
  const columnLabelOf = (logical) => (table?.columnList ?? []).find((one) => one.logical === logical)?.name || logical;
  const tone = 'blue';
  const conditionTree = logicIsEmpty(filter) ? null : logicMap(filter, (leaf) => ({ topPath: leaf.column ? [columnCard(side, leaf.column, 'top')] : [tableCard()], bottomPath: [],
    title: conditionText(leaf, { word, columnLabelOf }), tone }));
  // the set of rows the source reads first (by their ids), the rows of it its conditions keep: AND
  const setLeaf = rowSet ? { topPath: [tableCard()], bottomPath: [], title: word('A set of rows'), text: rowSetText(rowSet, word), tone } : null;
  const tree = setLeaf && conditionTree ? { op: 'and', itemList: [setLeaf, conditionTree] }
    : setLeaf ?? conditionTree ?? { topPath: [tableCard()], bottomPath: [], title: word('Every row'), tone };
  const resultText = !isCompare ? word('The rows counted.')
    : side === 'source' ? word('Of the rows read, those kept are checked; a row left out is counted as filtered.')
      : word('A source row whose row in the target is left out is not checked; one with no row in the target is still missing.');
  return { label, title: label, diagram: pipelineDrawingBuild({ partBy, leafList: logicLeafList(tree), tree, result: { title: label, text: resultText, tone }, noteList, word }) };
}
