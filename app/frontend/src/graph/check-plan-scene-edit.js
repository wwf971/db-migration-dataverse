// The scenes of a check plan as drafts (doc/chk_impl_ui.md#edited-where-it-is-drawn): an action and
// an option set mapping are edited where they are drawn, in the visual editor of the framework
// (@react-doc/package/cloud-dev-vis/doc/card-diagram-flexible-switch.md#a-scene-edited-in-place). The
// draft is the diagram of the scene itself (graph/check-plan-scenes.js), so nothing moves when an
// edit starts; its structure is given (the tables are those of the databases), and what changes is:
//
//   an action    how each column of the source is compared: a choice in its row (the field
//                Compared), and the column of the target it is held against: its line. Its settings
//                (name, rows per batch, switched on, note) are the properties of the label
//                Settings; why a column is not compared, a property of its row; the value of a
//                constant, the words of its card
//   a mapping    what each option of the source is written as: a choice in its row, and its line.
//                Its settings (name, a value the mapping lacks) are the properties of the label
//
// **How its rows are found and which rows are checked are drawn, not changed there**: each a label of
// its own beside the settings (IDENTIFY_ID, FILTER_ID), and how a row finds its row as lines in a look
// of their own (lineIsIdentify: from the id of the source to the id of the target; by a key, from each
// column of the key, through AND when there are several). A draft keeps those lines as they were
// built, and takes away a line drawn from one of their handles.
//
// A cell and its line say the same thing twice, so each follows the other (…DraftReact, given to
// the editor as edit.react): choosing a way draws the line to the column of the same name, choosing
// Not compared takes the line away (or, in the view of what is not compared, takes it to the card
// 廃棄), a line drawn gives its column the way its types call for (to 廃棄: Not compared), a line
// taken away drops the rule. **Every line says how its column is compared** (its label, its color:
// actionLinesDecorate, the same for the scene as built and for every draft), and **a click on it, while
// editing, opens its rule in the card of the line**, which the page draws (the rule form of the action
// dialog): what is set there is kept on the line (data.rule) and the cell follows it. While the scene is
// read, the same click leads to the scene of its column (the line's link). The name typed
// in the title of the scene is the name of the settings. …DraftRead turns a draft back into what the
// plan keeps.
//
// Pure: no store, no api (tests/check.test.mjs).
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerLanesAcross } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeLayers.js';
import { labelBandWidthOf } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramLabelPlace.js';
import { powerPlatformNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/power-platform-node-registry.js';
import { SWITCH_TITLE_EDIT_ID } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/SwitchData.js';
import { stepListIsAbandoned, stepListText } from '../etl/etl-op.js';
import { LOGIC_WORD, logicLeafList, logicText } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { leafText, pipelineIsPlain, pipelineTreeOf } from '../view/check-pipeline.js';

export const SCENE_DEFAULTS = { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'none' } };
export const SETTINGS_ID = 'settings';
export const SOURCE_ID = 'source';
export const TARGET_ID = 'target';
// the labels beside the settings saying the two basic things of an action after its tables: how a row
// of the source finds its row (IDENTIFY_ID), and which rows are checked (FILTER_ID; of a row count,
// also which rows of the target are counted: FILTER_TARGET_ID)
export const IDENTIFY_ID = 'identify';
export const FILTER_ID = 'filter';
export const FILTER_TARGET_ID = 'filter-target';
// what stands over the tables, beside each other: never read as a column of cards by the lane router
export const LABEL_ID_LIST = [SETTINGS_ID, IDENTIFY_ID, FILTER_ID, FILTER_TARGET_ID];
// how a row finds its row, drawn: lines and nodes in a look of their own (their ids start with identify:):
// a much thicker line, never dashed (the user, 2026-12-09), from handles of their own on the rows it is
// found by (identifyHandleOf: where the handle of the row stands; identifyOutHandleOf: the same place of
// the target, a line leaving it), each pair of columns a node 同じ値 when there are several, joined by
// AND (or the expression's groups) into the node 対応している行と判定
export const IDENTIFY_AND_ID = 'identify:and';
export const IDENTIFY_COLOR = '#d97706';
export const IDENTIFY_LINE_STYLE = { stroke: IDENTIFY_COLOR, strokeWidth: 4.5 };
export const identifyHandleOf = (logical) => `k-${logical}`;
export const identifyOutHandleOf = (logical) => `ko-${logical}`;
export const lineIsIdentify = (line) => String(line?.id ?? '').startsWith('identify:');
// which rows are checked, drawn: from handles at the outer side of each table (the source's left, the
// target's right) on the columns a condition reads, into its condition and the groups of its expression,
// to the node 比べる行 of that side (filterHandleOf; ids starting filter:)
export const FILTER_COLOR = '#0284c7';
export const FILTER_LINE_STYLE = { stroke: FILTER_COLOR, strokeWidth: 2.5 };
export const filterHandleOf = (logical) => `f-${logical}`;
export const lineIsFilter = (line) => String(line?.id ?? '').startsWith('filter:');
// a line drawn from what the action says and never changed in the scene: how a row finds its row, which
// rows are checked
export const lineIsDrawnOnly = (line) => lineIsIdentify(line) || lineIsFilter(line);
export const nodeIsDrawnOnly = (id) => /^(identify|filter):/.test(String(id ?? ''));
// the kinds of lines the legend of an action shows and hides (CardLegend toggleKey, a line's legendKey)
export const LEGEND_KEY = { rule: 'rule', identify: 'identify', filter: 'filter', constant: 'constant', abandon: 'abandon' };
const TONE_COLOR_TEAL = '#0d9488';
// the legend of an action, pinned to the corner of the canvas: the kinds of lines the scene draws, each with
// its check box showing or hiding that kind (the user, 2026-12-09), the box of its title every kind at once.
// **Only the kinds drawn** (the user, 2026-12-09: a kind with nothing to plot is not listed): a line or a node
// of that kind in the scene (its legendKey); none: no legend. legendFollow keeps it so for every draft
export const LEGEND_ID = 'legend';
const LEGEND_ITEM_LIST = [
  [LEGEND_KEY.rule, 'How a column is compared', { color: TONE_COLOR_TEAL, width: 1.75 }],
  [LEGEND_KEY.identify, 'Rows found by', { color: IDENTIFY_COLOR, width: 4.5 }],
  [LEGEND_KEY.filter, 'Rows checked', { color: FILTER_COLOR, width: 2.5 }],
  [LEGEND_KEY.constant, 'constant', { color: '#2563eb', width: 1.75 }],
  [LEGEND_KEY.abandon, 'not compared', { color: '#94a3b8', width: 1.75, dash: '4 4' }],
];
const legendKeySetOf = (diagram) => new Set([...(diagram.connections ?? []), ...(diagram.nodes ?? [])].map((one) => one.legendKey).filter(Boolean));
export function actionLegendOf(diagram, { word = (text) => text } = {}) {
  const keySet = legendKeySetOf(diagram);
  const itemList = LEGEND_ITEM_LIST.filter(([key]) => keySet.has(key)).map(([key, label, line]) => ({ id: key, label: word(label), line, toggleKey: key }));
  if (!itemList.length) return null;
  return { id: LEGEND_ID, renderer: { type: 'card-legend' }, position: { x: 0, y: 0 }, pin: 'top-right', isPositionLocked: true, handles: [],
    data: { title: word('Kinds of lines'), groupList: [{ id: 'line', itemList }] } };
}
// the legend of a draft as its lines and nodes now are: answers the nodes (the legend first), and whether it changed
export function legendFollow(nodes, connections, { word } = {}) {
  const rest = (nodes ?? []).filter((node) => node.id !== LEGEND_ID);
  const before = (nodes ?? []).find((node) => node.id === LEGEND_ID);
  const legend = actionLegendOf({ nodes: rest, connections }, { word });
  const keysOf = (node) => (node?.data?.groupList?.[0]?.itemList ?? []).map((item) => item.id).join('|');
  if (keysOf(legend) === keysOf(before)) return { nodes, isChanged: false };
  return { nodes: legend ? [legend, ...rest] : rest, isChanged: true };
}
// an end of a line on a handle only the drawn lines use
const endIsKeyHandle = (end) => /^(k|ko|f)-/.test(String(end?.handleId ?? ''));
const identifySignature = (connections) => JSON.stringify((connections ?? []).filter(lineIsDrawnOnly).map((line) => [line.id, line.source, line.target]));
// the cards 廃棄 of the view drawing what is not compared: a line from a column to one is that column
// not compared (abandoned). Each such column ends at a 廃棄 of its own, one under another in the order
// of the columns, so each line has a stretch of its own for its label; under them the 廃棄 a line is
// drawn to (ABANDON_ID). A line dropped on any 廃棄 is moved to the one of its column
export const ABANDON_ID = 'abandon';
export const ABANDON_HANDLE = 'in';
export const ABANDON_SIZE = { width: 120, height: 32 };
const ABANDON_STEP = 46;
export const abandonIdOf = (column) => `${ABANDON_ID}:${column}`;
export const isAbandonId = (id) => id === ABANDON_ID || String(id ?? '').startsWith(`${ABANDON_ID}:`);
// a card 廃棄; stack: where the first stands (the one a line is drawn to keeps it, for the draft)
export function abandonNodeOf(id, position, { word = (text) => text, stack } = {}) {
  return { id, renderer: { type: 'operator-abandon' }, position, size: { ...ABANDON_SIZE }, isPositionLocked: true, legendKey: LEGEND_KEY.abandon, data: { name: word(id === ABANDON_ID ? 'Abandon a column' : 'Abandon'), ...(stack ? { stack } : {}) },
    handles: [{ id: ABANDON_HANDLE, direction: 'in', anchor: { side: 'left' }, isMarkerHidden: false }] };
}
// the cards 廃棄 of a diagram as its lines want them: one per column whose line ends at its own, in
// the order of the columns, the one to draw to under them. Answers the nodes, and whether they changed
export function abandonStackOf(nodes, connections, columnIdList, { word } = {}) {
  const general = nodes.find((node) => node.id === ABANDON_ID);
  if (!general) return { nodes, isChanged: false };
  const stack = general.data?.stack ?? { ...general.position };
  const endSet = new Set((connections ?? []).map((line) => line.target?.nodeId).filter((id) => id !== ABANDON_ID && isAbandonId(id)));
  const usedList = columnIdList.filter((id) => endSet.has(abandonIdOf(id)));
  const byId = new Map(nodes.filter((node) => isAbandonId(node.id)).map((node) => [node.id, node]));
  const stacked = [...usedList.map(abandonIdOf), ABANDON_ID].map((id, index) => {
    const position = { x: stack.x, y: stack.y + index * ABANDON_STEP };
    const node = byId.get(id) ?? abandonNodeOf(id, position, { word });
    return node.position.x === position.x && node.position.y === position.y ? node : { ...node, position };
  });
  const next = [...nodes.filter((node) => !isAbandonId(node.id)), ...stacked];
  const isChanged = next.length !== nodes.length || next.some((node, index) => node !== nodes[index]);
  return { nodes: isChanged ? next : nodes, isChanged };
}
const LANE_MARGIN = 24;
const LABEL_MAX = 34;
// every label of a line at the same part of it: lines side by side keep their labels in one column
// (the arranger moves a label only off a card or another label)
export const LINE_LABEL_POSITION = 0.5;
const shorten = (text, max = LABEL_MAX) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);

// how a column is judged the same, in a few words: what its row and its line say of a rule as written
export function compareShortOf(column, word = (text) => text) {
  const compare = column.judge === 'ignore' ? 'ignore' : column.compare ?? 'same';
  if (compare === 'ignore') return column.reason ? shorten(column.reason, 26) : '';
  if (!column.source) return shorten(`${word('constant')}: ${stepListText(column.stepList, word)}`);
  if (compare === 'same') return word('same value');
  if (compare === 'lookup') {
    if (column.lookup?.by === 'name') return word('same name');
    // by the records referred to: the columns held together, in a few words
    if (column.lookup?.by === 'record') return shorten(word('records alike: {columns}', { columns: logicText(column.lookup.match, (leaf) => leaf.source || '…', { word }) }));
    return column.lookup?.isNameChecked ? word('same id and name') : word('same record');
  }
  if (compare === 'choice') {
    if (column.choice?.by === 'label') return word('same label');
    // a map of its own: as written (from inline) or as compiled (the backend names it 'its own map')
    if (column.choice?.by === 'map') {
      const isOwn = column.choice.map?.from === 'inline' || (!column.choice.map && column.choice.name === 'its own map');
      return shorten(word('via {name}', { name: isOwn ? word('its own map') : column.choice.name ?? column.choice.map?.key ?? '' }));
    }
    return word('same option value');
  }
  // more than one value held against another of its kind: its comparison in words, or how many there are
  if (!pipelineIsPlain(column)) {
    const tree = pipelineTreeOf(column);
    const count = logicLeafList(tree).length;
    return count > 1 ? word('{count} comparisons, {joined}', { count, joined: word(LOGIC_WORD[tree.op]) }) : shorten(leafText({ ...tree, sourceName: tree.sourceName || column.sourceName, targetName: tree.targetName || column.targetName }, word), 40);
  }
  const source = stepListText(column.stepList, word);
  const target = stepListText(column.targetStepList, word);
  return shorten(target ? `${source || word('as it is')} = ${target}` : source || word('same value'));
}

// ---------- how a column is compared: one value of the field Compared

export const WAY_NONE = '';
export const WAY_IGNORE = 'ignore';
// a rule kept as it is written (the steps of a pipeline, a mapping of a migration plan): what
// it says is the words of its row; it is changed in the form of the action
export const WAY_KEPT = 'kept';
export const WAY_LIST = [['same', 'same value'], ['lookup-id', 'same record'], ['lookup-id-name', 'same id and name'], ['lookup-name', 'same name'], ['choice-value', 'same option value'], ['choice-label', 'same label']];
const LOOKUP_TYPE_LIST = ['Lookup', 'Customer', 'Owner'];
const CHOICE_TYPE_LIST = ['Picklist', 'State', 'Status', 'MultiSelectPicklist'];
const TONE_COLOR = { teal: '#0d9488', violet: '#7c3aed', blue: '#2563eb', slate: '#94a3b8' };
export const wayIsCompared = (way) => way !== WAY_NONE && way !== WAY_IGNORE;
export const wayToneOf = (way) => (way === 'same' ? 'teal' : way === WAY_KEPT ? 'blue' : way === WAY_IGNORE || way === WAY_NONE ? 'slate' : 'violet');
export const wayColorOf = (way) => TONE_COLOR[wayToneOf(way)];
export const CONST_COLOR = TONE_COLOR.blue;
export const PAIR_COLOR = TONE_COLOR.violet;
export const lineStyleOf = (color) => ({ stroke: color, strokeWidth: 1.5 });

// the way a rule compares its column, as written or as compiled (a compiled choice names its map by name)
export function ruleWayOf(rule, plan) {
  const compare = rule.judge === 'ignore' ? 'ignore' : rule.compare ?? 'same';
  if (compare === 'ignore' || stepListIsAbandoned(rule.stepList)) return WAY_IGNORE;
  if (compare === 'same') return 'same';
  // a lookup held together by the records it refers to is kept as written: its expression is changed in its form
  if (compare === 'lookup') return rule.lookup?.by === 'record' ? WAY_KEPT : rule.lookup?.by === 'name' ? 'lookup-name' : rule.lookup?.isNameChecked ? 'lookup-id-name' : 'lookup-id';
  if (compare === 'choice') {
    const by = rule.choice?.by ?? 'value';
    if (by === 'label') return 'choice-label';
    if (by !== 'map') return 'choice-value';
    const ref = rule.choice.map;
    const map = (plan.choiceMapList ?? []).find((one) => (ref ? ref.from === 'plan' && one.key === ref.key : one.name === rule.choice.name));
    return map ? `map:${map.key}` : WAY_KEPT;
  }
  return WAY_KEPT;
}

// a rule from a way: what it was written with is kept where the way keeps it (its steps, its map, its target)
export function ruleOfWay(way, source, target, before) {
  if (way === 'lookup-id' || way === 'lookup-id-name' || way === 'lookup-name') return { source, target, compare: 'lookup', lookup: { by: way === 'lookup-name' ? 'name' : 'id', ...(way === 'lookup-id-name' ? { isNameChecked: true } : {}) } };
  if (way === 'choice-value' || way === 'choice-label') return { source, target, compare: 'choice', choice: { by: way === 'choice-label' ? 'label' : 'value' } };
  if (way.startsWith('map:')) return { source, target, compare: 'choice', choice: { by: 'map', map: { from: 'plan', key: way.slice(4) } } };
  if (way === WAY_KEPT && before && (before.compare === 'pipeline' || before.compare === 'choice')) return { ...before, source, target };
  return { source, target, compare: 'same' };
}

// the ways a column of the source can be compared: by what it is (a lookup, an option set)
export function wayListOf(column, plan, { isKept = false } = {}) {
  const isLookup = LOOKUP_TYPE_LIST.includes(column.type);
  const isChoice = CHOICE_TYPE_LIST.includes(column.type);
  return [
    WAY_NONE, WAY_IGNORE, 'same',
    ...(isLookup ? ['lookup-id', 'lookup-id-name', 'lookup-name'] : []),
    ...(isChoice ? ['choice-value', 'choice-label', ...(plan.choiceMapList ?? []).map((map) => `map:${map.key}`)] : []),
    ...(isKept ? [WAY_KEPT] : []),
  ];
}

// the way a line just drawn gives its column: what the types of both ends call for
export function wayDefaultOf(sourceType, targetType) {
  if (LOOKUP_TYPE_LIST.includes(sourceType) && LOOKUP_TYPE_LIST.includes(targetType)) return 'lookup-id';
  if (CHOICE_TYPE_LIST.includes(sourceType) && CHOICE_TYPE_LIST.includes(targetType)) return 'choice-value';
  return 'same';
}

// ---------- the lines of a scene in their lanes

// the lines routed between the cards they join, each in a lane of its own. What stands over the
// tables (the label of the settings, the title) is left out: it would be read as a column
// The labels of the lines leaving a card stand in **a band beside it**, one under another, so they read
// as one more column of its rows (labelBand of the lane router: no lane enters it, each label a
// distance along its line, the band as wide as its widest label). The width of the band of the lines
// leaving the cards isOf(nodeId) says, for a caller sizing the gap
export const labelBandOf = (connections, isOf) => labelBandWidthOf((connections ?? []).filter((line) => isOf(line.source?.nodeId)).map((line) => line.label?.text));

export function sceneRouteApply(diagram) {
  const connections = diagram.connections ?? [];
  if (connections.length === 0) return diagram;
  const routedIdSet = new Set([...LABEL_ID_LIST, SWITCH_TITLE_EDIT_ID]);
  // a node pinned to a corner of the canvas (a legend) is no card the lines pass
  const routed = diagramArrangeApply({ defaults: diagram.defaults ?? SCENE_DEFAULTS, nodes: diagram.nodes.filter((node) => !routedIdSet.has(node.id) && !node.pin), connections }, diagramArrangerLanesAcross,
    { registry: powerPlatformNodeRegistry, laneMargin: LANE_MARGIN, labelBand: true }).diagram;
  // what the router leaves out of a line it routes, kept: the kind of line a legend shows or hides
  const legendKeyBy = new Map(connections.filter((line) => line.legendKey).map((line) => [line.id, line.legendKey]));
  return { ...diagram, connections: routed.connections.map((line) => (legendKeyBy.has(line.id) && !line.legendKey ? { ...line, legendKey: legendKeyBy.get(line.id) } : line)) };
}

// ---------- reading a draft

const nodeOf = (diagram, id) => (diagram?.nodes ?? []).find((node) => node.id === id);
// the two ends of a line: the one on a card, the other, whichever way it was drawn
const endsOf = (line, nodeId) => (line.source?.nodeId === nodeId ? [line.source, line.target] : line.target?.nodeId === nodeId ? [line.target, line.source] : [null, null]);
// the line leaving a row of the source card (its handle), or none
const lineOfHandle = (connections, nodeId, handleId) => (connections ?? []).find((line) => endsOf(line, nodeId)[0]?.handleId === handleId);
export const columnHandleOf = (logical) => `c-${logical}`;
export const optionHandleOf = (value) => `o${value}`;
const lineIdNext = (connections, prefix) => {
  const idSet = new Set(connections.map((line) => line.id));
  let index = connections.length + 1;
  while (idSet.has(`${prefix}${index}`)) index += 1;
  return `${prefix}${index}`;
};
// what joins the ends of the lines of a draft: when it changes, the lanes are made again
const endsSignature = (connections) => (connections ?? []).map((line) => `${line.source?.nodeId}/${line.source?.handleId}>${line.target?.nodeId}/${line.target?.handleId}`).sort().join('|');

// the name of the settings and the title of the scene are one name: the one typed is taken by the other
function nameFollow(value, before) {
  const settings = nodeOf(value, SETTINGS_ID);
  const title = nodeOf(value, SWITCH_TITLE_EDIT_ID);
  if (!settings || !title) return false;
  const nameBefore = nodeOf(before, SETTINGS_ID)?.data?.name;
  const titleBefore = nodeOf(before, SWITCH_TITLE_EDIT_ID)?.data?.text;
  if (title.data.text !== titleBefore && title.data.text !== settings.data.name) { settings.data.name = title.data.text; return true; }
  if (settings.data.name !== nameBefore && settings.data.name !== title.data.text) { title.data.text = settings.data.name; return true; }
  return false;
}

// ---------- an action

// the source column a line leaves from, and where it ends: { column (its id), end (the node it ends
// on), handleId }, or null for a line not leaving a column of the source (a constant's)
export function lineColumnOf(line) {
  // a line of the key, or of a condition, is no rule of a column
  if (lineIsDrawnOnly(line)) return null;
  const [end, other] = endsOf(line, SOURCE_ID);
  if (!end) return null;
  return { column: String(end.handleId).slice(2), end: other?.nodeId ?? null, handleId: other?.handleId ?? null };
}

// the rule a line keeps (its card set it), when it says what its column's cell says: else none
export const ruleOfLine = (line, column, plan) => {
  const rule = line?.data?.rule;
  return rule && ruleWayOf(rule, plan) === (column?.compare ?? WAY_NONE) ? rule : null;
};

// The look of every line of an action: the color of how its column is compared (a constant's in its
// own), dashed to 廃棄, and **a label saying how** (the words of its rule, of its way, or why it is not
// compared). The same for the scene as built and for every draft, so nothing changes until something
// does. Answers the lines, and whether one changed
export function actionLinesDecorate(diagram, { word = (text) => text, plan = {} } = {}) {
  const source = nodeOf(diagram, SOURCE_ID);
  const columnBy = new Map((source?.data?.columns ?? []).map((column) => [column.id, column]));
  const wordOfWay = { ...(source?.data?.fieldExtraList ?? []).find((field) => field.id === 'compare')?.valueLabels };
  let isChanged = false;
  const connections = (diagram.connections ?? []).map((line) => {
    // how a row finds its row, and which rows are checked, keep the look they were built with
    if (lineIsDrawnOnly(line)) return line;
    const at = lineColumnOf(line);
    let style;
    let text;
    let legendKey;
    if (at) {
      const column = columnBy.get(at.column);
      const way = column?.compare ?? WAY_NONE;
      const rule = ruleOfLine(line, column, plan);
      style = way === WAY_IGNORE ? { ...lineStyleOf(wayColorOf(way)), strokeDasharray: '4 4' } : lineStyleOf(wayColorOf(way === WAY_NONE ? 'same' : way));
      legendKey = way === WAY_IGNORE ? LEGEND_KEY.abandon : LEGEND_KEY.rule;
      if (way === WAY_IGNORE) text = shorten(String(rule?.reason ?? column?.reason ?? '').trim()) || word('not compared');
      else text = rule ? compareShortOf({ ...rule, source: at.column }, word) : column?.compareLabels?.[way] ?? wordOfWay[way] ?? word(way);
    } else if (endsOf(line, TARGET_ID)[0]) {
      style = lineStyleOf(CONST_COLOR);
      text = word('constant');
      legendKey = LEGEND_KEY.constant;
    } else return line;
    // where the arranger put it stays (it moves a label off a card or another label only)
    // where the router put it stays: its distance in the band beside the source, else its part of the line
    const label = { ...line.label, text, position: line.label?.position ?? LINE_LABEL_POSITION };
    if (JSON.stringify(line.style) === JSON.stringify(style) && line.label?.text === label.text && line.label?.position === label.position && line.legendKey === legendKey) return line;
    isChanged = true;
    return { ...line, style, label, legendKey };
  });
  return { connections, isChanged };
}

// After a change of the draft of an action, what follows from it (edit.react). Answers the draft
// to hold instead, or nothing when nothing follows. A way chosen for a column the target has no
// column of the same name for is refused, with why.
//
//   the cell of a column chosen           its line follows: to the column of the same name; Not
//                                         compared: none, or to 廃棄 where the view draws it; no rule: none
//   the line of a column drawn, moved,    the cell follows where it ends: a column of the target (the
//   taken away                            way its types call for, unless it is compared already),
//                                         廃棄 (Not compared), nowhere (no rule; Not compared stays
//                                         where the view draws no 廃棄)
//   the rule of a line set (its card)     the cell follows it: its way, why it is not compared, its note
export function actionDraftReact(value, before, { word = (text) => text, plan = {} } = {}) {
  const source = nodeOf(value, SOURCE_ID);
  const target = nodeOf(value, TARGET_ID);
  let isChanged = nameFollow(value, before);
  if (!source || !target || !Array.isArray(source.data?.columns)) return isChanged ? { ...value } : undefined;
  const isAbandonDrawn = Boolean(nodeOf(value, ABANDON_ID));
  const columnBeforeBy = new Map((nodeOf(before, SOURCE_ID)?.data?.columns ?? []).map((column) => [column.id, column]));
  const targetColumnBy = new Map((target.data?.columns ?? []).map((column) => [column.id, column]));
  let connections = [...(value.connections ?? [])];
  // how a row finds its row is drawn, not changed here: its lines stay as they were. A line of a rule
  // let go on a handle of theirs is meant for that row, so it ends at the handle of its column (taken
  // away where that one has its line already); one drawn to the operator AND is taken away
  if (identifySignature(connections) !== identifySignature(before?.connections)) {
    connections = [...connections.filter((line) => !lineIsDrawnOnly(line)), ...(before?.connections ?? []).filter(lineIsDrawnOnly)];
    isChanged = true;
  }
  const endOfColumn = (end) => (endIsKeyHandle(end) ? { ...end, handleId: columnHandleOf(String(end.handleId).replace(/^(k|ko|f)-/, '')) } : end);
  for (const line of connections.filter((one) => !lineIsDrawnOnly(one))) {
    // a line drawn to a node of what is drawn only (a 同じ値, an operator, 比べる行) is taken away
    const isAtAnd = nodeIsDrawnOnly(line.source?.nodeId) || nodeIsDrawnOnly(line.target?.nodeId);
    if (!isAtAnd && !endIsKeyHandle(line.source) && !endIsKeyHandle(line.target)) continue;
    const moved = { ...line, source: endOfColumn(line.source), target: endOfColumn(line.target) };
    const isTaken = moved.source?.nodeId === SOURCE_ID && connections.some((one) => one !== line && one.source?.nodeId === SOURCE_ID && one.source.handleId === moved.source.handleId);
    connections = isAtAnd || isTaken ? connections.filter((one) => one !== line) : connections.map((one) => (one === line ? moved : one));
    isChanged = true;
  }
  const endSet = (line, nodeId, handleId) => {
    const next = { ...line, target: { nodeId, handleId } };
    connections = connections.map((one) => (one === line ? next : one));
    return next;
  };
  const lineAdd = (handleId, nodeId, otherHandleId) => connections.push({ id: lineIdNext(connections, 'rule-'), source: { nodeId: SOURCE_ID, handleId }, target: { nodeId, handleId: otherHandleId } });
  for (const column of source.data.columns) {
    const handleId = columnHandleOf(column.id);
    const columnBefore = columnBeforeBy.get(column.id);
    let way = column.compare ?? WAY_NONE;
    const wayBefore = columnBefore?.compare ?? WAY_NONE;
    let line = lineOfHandle(connections, SOURCE_ID, handleId);
    const lineBefore = lineOfHandle(before?.connections, SOURCE_ID, handleId);
    const rule = line?.data?.rule;
    // the rule of the line was set in its card: the cell follows it
    if (rule && way === wayBefore && JSON.stringify(rule) !== JSON.stringify(lineBefore?.id === line.id ? lineBefore?.data?.rule : undefined)) {
      const wayOfRule = ruleWayOf(rule, plan);
      if (wayOfRule === WAY_KEPT && !(column.compareValueList ?? []).includes(WAY_KEPT)) column.compareValueList = [...(column.compareValueList ?? []), WAY_KEPT];
      if (wayOfRule !== way) { column.compare = wayOfRule; way = wayOfRule; }
      if (wayOfRule === WAY_IGNORE && String(rule.reason ?? '') !== String(column.reason ?? '')) column.reason = rule.reason ?? '';
      if (String(rule.note ?? '') !== String(column.note ?? '')) column.note = rule.note ?? '';
      isChanged = true;
    }
    const end = line ? lineColumnOf(line).end : null;
    const endBefore = lineBefore ? lineColumnOf(lineBefore).end : null;
    if (way !== wayBefore) {
      // the cell was chosen (or the rule of the line): the line follows. A rule of another way the line kept is dropped
      if (line?.data?.rule && !ruleOfLine(line, column, plan)) {
        const { rule: _rule, ...data } = line.data;
        const next = { ...line, data };
        connections = connections.map((one) => (one === line ? next : one));
        line = next;
        isChanged = true;
      }
      if (way === WAY_NONE || (way === WAY_IGNORE && !isAbandonDrawn)) {
        if (line) { connections = connections.filter((one) => one !== line); isChanged = true; }
      } else if (way === WAY_IGNORE) {
        if (!line) { lineAdd(handleId, abandonIdOf(column.id), ABANDON_HANDLE); isChanged = true; } else if (end !== abandonIdOf(column.id)) { endSet(line, abandonIdOf(column.id), ABANDON_HANDLE); isChanged = true; }
      } else if (end !== TARGET_ID) {
        if (!targetColumnBy.has(column.id)) throw new Error(word('{column}: the target has no column of this name. Draw a line from it to the column it is compared with.', { column: column.name || column.id }));
        if (line) endSet(line, TARGET_ID, columnHandleOf(column.id)); else lineAdd(handleId, TARGET_ID, columnHandleOf(column.id));
        isChanged = true;
      }
    } else if (end !== endBefore || (line && lineBefore && lineColumnOf(line).handleId !== lineColumnOf(lineBefore).handleId)) {
      // the line was drawn, moved or taken away: the cell follows where it ends
      if (end === TARGET_ID && !wayIsCompared(way)) {
        column.compare = wayDefaultOf(column.type, targetColumnBy.get(String(lineColumnOf(line).handleId).slice(2))?.type);
        isChanged = true;
      } else if (isAbandonId(end) && way !== WAY_IGNORE) {
        column.compare = WAY_IGNORE;
        isChanged = true;
      } else if (!end && (wayIsCompared(way) || (way === WAY_IGNORE && isAbandonDrawn && isAbandonId(endBefore)))) {
        column.compare = WAY_NONE;
        isChanged = true;
      }
      // dropped on a 廃棄 not of its column (the one to draw to, another's): moved to its own
      if (line && isAbandonId(end) && end !== abandonIdOf(column.id)) { endSet(line, abandonIdOf(column.id), ABANDON_HANDLE); isChanged = true; }
    }
  }
  const stacked = abandonStackOf(value.nodes ?? [], connections, source.data.columns.map((column) => column.id), { word });
  const decorated = actionLinesDecorate({ ...value, nodes: stacked.nodes, connections }, { word, plan });
  const legend = legendFollow(stacked.nodes, decorated.connections, { word });
  if (!isChanged && !decorated.isChanged && !stacked.isChanged && !legend.isChanged) return undefined;
  const next = { ...value, nodes: legend.nodes, connections: decorated.connections };
  return endsSignature(next.connections) !== endsSignature(before?.connections) ? sceneRouteApply(next) : next;
}

// The draft of an action as the action the plan keeps: its settings, and a rule per column of
// the source that says how it is compared (a line to the column of the target it is held
// against), a rule per constant joined to a column of the target. base: the action as written
// (its rules written into it first when they are a table map's); what the draft does not show
// of it (how rows are found, which rows are checked, rules of columns the tables no longer
// have) is kept. nameDefault: the name it goes by while it has none of its own. isRuleUntouched:
// no rule was changed in the draft (actionDraftRuleSignature), so where they come from is kept too
export function actionDraftRead(diagram, base, { word = (text) => text, nameDefault = '', isRuleUntouched = false, plan = {} } = {}) {
  const { id: _id, resolved: _resolved, problemList: _problemList, isRunnable: _isRunnable, ...written } = base;
  const settings = nodeOf(diagram, SETTINGS_ID)?.data ?? {};
  const name = String(settings.name ?? '').trim();
  const out = { ...written, name: name && !(name === nameDefault && !base.name) ? name : undefined, isDisabled: settings.isEnabled === false ? true : undefined, note: String(settings.note ?? '').trim() || undefined };
  const source = nodeOf(diagram, SOURCE_ID);
  if (base.kind === 'row-count' || !source) return out;
  const batchText = String(settings.batchSize ?? '').trim();
  if (batchText && !(Number.isInteger(Number(batchText)) && Number(batchText) > 0)) throw new Error(word('Rows per batch is a number: {value}', { value: batchText }));
  out.batchSize = batchText ? Number(batchText) : undefined;
  if (isRuleUntouched) return out;
  const beforeList = base.column?.columnList ?? [];
  const beforeBySource = new Map(beforeList.filter((rule) => rule.source).map((rule) => [rule.source, rule]));
  const ruleList = [];
  const sourceSeen = new Set();
  for (const column of source.data?.columns ?? []) {
    sourceSeen.add(column.id);
    const way = column.compare ?? WAY_NONE;
    const before = beforeBySource.get(column.id);
    const note = String(column.note ?? '').trim();
    if (way === WAY_NONE) continue;
    if (way === WAY_IGNORE) {
      const reason = String(column.reason ?? '').trim();
      ruleList.push({ source: column.id, ...(before?.compare === 'ignore' && before.target ? { target: before.target } : {}), compare: 'ignore', ...(reason ? { reason } : {}), ...(note ? { note } : {}) });
      continue;
    }
    const line = lineOfHandle(diagram.connections, SOURCE_ID, columnHandleOf(column.id));
    const [, other] = endsOf(line ?? {}, SOURCE_ID);
    if (other?.nodeId !== TARGET_ID) {
      // compared as before with a column the target no longer has: kept as it was written
      if (before && way === column.compareBefore) { ruleList.push(before); continue; }
      throw new Error(word('{column} is compared, and has no line: draw one to the column of the target it is compared with.', { column: column.name || column.id }));
    }
    // the rule set in the card of the line, as it was set (its steps, its map); else the one of its way
    const ruleSet = ruleOfLine(line, column, plan);
    const rule = ruleSet ? { ...ruleSet, source: column.id, target: String(other.handleId).slice(2) } : ruleOfWay(way, column.id, String(other.handleId).slice(2), before);
    ruleList.push({ ...rule, ...(note ? { note } : rule.note ? { note: undefined } : {}) });
  }
  // a constant: the words of its card, joined to a column of the target
  for (const node of diagram.nodes ?? []) {
    if (node.renderer?.type !== 'operator-text') continue;
    const line = (diagram.connections ?? []).find((one) => endsOf(one, node.id)[0]);
    const [, other] = line ? endsOf(line, node.id) : [null, null];
    if (other?.nodeId === TARGET_ID) ruleList.push({ target: String(other.handleId).slice(2), compare: 'pipeline', stepList: [{ op: 'const', value: String(node.data?.description ?? '') }] });
  }
  // rules of columns the source table no longer has: not drawn, not lost
  for (const rule of beforeList) if (rule.source && !sourceSeen.has(rule.source)) ruleList.push(rule);
  return { ...out, column: { from: 'inline', columnList: ruleList.map((rule) => Object.fromEntries(Object.entries(rule).filter(([, value]) => value !== undefined))) } };
}

// what a draft of an action says of its rules: how each column is compared and why, where its
// line ends, the value of each constant. The same before and after: no rule was changed
export function actionDraftRuleSignature(diagram) {
  const source = nodeOf(diagram, SOURCE_ID);
  return JSON.stringify([
    (source?.data?.columns ?? []).map((column) => [column.id, column.compare ?? WAY_NONE, String(column.reason ?? ''), String(column.note ?? '')]),
    endsSignature(diagram?.connections),
    (diagram?.connections ?? []).map((line) => JSON.stringify(line.data?.rule ?? null)),
    (diagram?.nodes ?? []).filter((node) => node.renderer?.type === 'operator-text').map((node) => [node.id, String(node.data?.description ?? '')]),
  ]);
}

// ---------- an option set mapping

// After a change of the draft of a mapping: the cell Written as of an option and its line follow
// each other (edit.react)
export function mappingDraftReact(value, before) {
  const source = nodeOf(value, SOURCE_ID);
  let isChanged = nameFollow(value, before);
  if (!source || !Array.isArray(source.data?.rows)) return isChanged ? { ...value } : undefined;
  const rowBeforeBy = new Map((nodeOf(before, SOURCE_ID)?.data?.rows ?? []).map((row) => [row.id, row]));
  let connections = [...(value.connections ?? [])];
  for (const row of source.data.rows) {
    const written = String(row.target ?? '');
    const writtenBefore = String(rowBeforeBy.get(row.id)?.target ?? '');
    const line = lineOfHandle(connections, SOURCE_ID, row.id);
    const targetOfLine = line ? String(endsOf(line, SOURCE_ID)[1]?.handleId ?? '').slice(1) : '';
    if (written !== writtenBefore) {
      // the cell was chosen: the line follows
      if (targetOfLine === written) continue;
      connections = connections.filter((one) => one !== line);
      if (written !== '') connections.push({ id: lineIdNext(connections, 'pair-'), source: { nodeId: SOURCE_ID, handleId: row.id }, target: { nodeId: TARGET_ID, handleId: optionHandleOf(written) }, style: lineStyleOf(PAIR_COLOR) });
      isChanged = true;
    } else if (targetOfLine !== written) {
      // the line was drawn, moved or taken away: the cell follows
      row.target = targetOfLine;
      isChanged = true;
    }
  }
  connections = connections.map((line) => {
    if (line.style?.stroke === PAIR_COLOR && line.style?.strokeWidth === 1.5) return line;
    isChanged = true;
    return { ...line, style: lineStyleOf(PAIR_COLOR) };
  });
  if (!isChanged) return undefined;
  const next = { ...value, connections };
  return endsSignature(connections) !== endsSignature(before?.connections) ? sceneRouteApply(next) : next;
}

// The draft of a mapping as the map the plan keeps: its name, what a value the mapping lacks does,
// and for every option of the source the option of the target it is written as (none: null).
// valueByRow: the value of each option by the id of its row, as its option set has it (a number)
export function mappingDraftRead(diagram, map, { word = (text) => text, valueByRow } = {}) {
  const settings = nodeOf(diagram, SETTINGS_ID)?.data ?? {};
  const name = String(settings.name ?? '').trim();
  if (!name) throw new Error(word('A mapping has a name: type it in its title, or in its settings.'));
  const valueOf = (side, rowId) => (valueByRow?.[side]?.has(rowId) ? valueByRow[side].get(rowId) : Number.isNaN(Number(rowId.slice(1))) ? rowId.slice(1) : Number(rowId.slice(1)));
  const optionList = (nodeOf(diagram, SOURCE_ID)?.data?.rows ?? []).map((row) => ({ source: valueOf('source', row.id), target: String(row.target ?? '') === '' ? null : valueOf('target', optionHandleOf(row.target)) }));
  return { name, source: map.source, target: map.target, onMissing: ['fail', 'null', 'keep'].includes(settings.onMissing) ? settings.onMissing : map.onMissing ?? 'fail', ...(map.from ? { from: map.from } : {}), optionList };
}

// which values of a draft may change (edit.fieldIsEditable): the settings but the words of their
// label, how a column is compared and what is said of that, what an option is written as, the
// value of a constant
export function draftFieldIsEditable(node, rowId, fieldId) {
  if (node.id === SETTINGS_ID) return fieldId !== 'title';
  if (node.id === SOURCE_ID) return Boolean(rowId) && ['compare', 'reason', 'note', 'target'].includes(fieldId);
  if (node.renderer?.type === 'operator-text') return fieldId === 'description';
  return false;
}
