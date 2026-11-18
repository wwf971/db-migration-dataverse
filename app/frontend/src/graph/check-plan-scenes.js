// The scenes of a check plan (doc/chk_impl_ui.md#the-scenes-of-a-plan): the plan drawn so that what its
// forms do is done where it is drawn, each thing where it belongs. Every segment of a path is a scene:
//
//   /plan                    the plan, a block board (graph/block-board.js): its parameters, its actions
//                            in the order they run (numbered), its option set mappings, its executions; a
//                            line from a map to the actions going through it. The view tables: the
//                            tables of both sides, a line per action
//   /plan/actions            the actions in the order they run, one under another, an arrow from each
//                            to the next
//   /plan/actions/{id}       one action: its two tables, a line per column rule labelled with how the
//                            column is judged the same (a column not compared ends on the card Not
//                            compared, a constant starts from a card of its own), and the card of how
//                            it checks (rows found by, rows checked, per batch, where its rules come from)
//   /plan/mappings           the option set mappings of the plan
//   /plan/mappings/{key}     one of them: its two option sets, a line per pair of options
//
// Everything is done in the viewport, never in a form over it. What can be done is said by each scene
// (provider.commandListGet, card-diagram-flexible-switch.md#commands): a double-click on the canvas
// (or the + of the bar) gives what is done in the scene, a right-click on a row, a card or a line what
// is done with it, and a click on a label, a dashed row or the card of how an action checks opens the
// same where it is (a link command:). A command is done at once, or asks in the panel for what it
// needs (a table, then another; a name typed); what cannot be done there is greyed out with why. An
// action and a mapping are also edited in place (the pencil of the bar, or Edit in place: the scene
// becomes the visual editor of the framework, #edit below): lines drawn and taken away, cells typed.
//
//   checkPlanProviderBuild(plan, { word, act, signature })   the provider of the scenes
//     plan    check/plan/get
//     act     what the commands do, given by the page (the store stays there): { call(name, param),
//             run(key, work, message?), go(path) (a page of the app), refresh(), sceneGo(path) (a
//             scene, once the plan is read again), execNew(), listOf(kind), throughListOf(database) }
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerLanesAcross } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeLayers.js';
import { powerPlatformNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/power-platform-node-registry.js';
import { nodeRegistryBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/node-registry.js';
import { tableNodeKind } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/card-diagram-node-registry.js';
import { dataverseTableNodeKind } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/power-platform-node-registry.js';
import { operatorNodeKindList } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/OperatorNodes.js';
import { yamlParse } from '@react-doc/main/frontend/src/lib/yaml.js';
import { ArrowDown, ArrowUp, Check, Database, EyeOff, Filter, ListChecks, Pencil, Play, Plus, Settings, SquarePen, Table2, Trash2, Undo2, Workflow } from '@react-doc/main/frontend/UICommon.js';
import { ETL_FILTER_OP_LIST, filterEditEnd, filterValueOf, stepListIsAbandoned, stepListText, typeClassOf } from '../etl/etl-op.js';
import { KIND } from '../resource.js';
import { BOARD_LINE, blockBoardBuild } from './block-board.js';

export const CHECK_PLAN_SCENE_ROOT = '/plan';
const ACTIONS = '/plan/actions';
const MAPPINGS = '/plan/mappings';
const actionPathOf = (id) => `${ACTIONS}/${id}`;
const mappingPathOf = (key) => `${MAPPINGS}/${key}`;
const DEFAULTS = { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'none' } };
const TABLE_WIDTH = 380;
const TABLE_HEAD = 62;
const TABLE_ROW = 33;
const TABLE_GAP = 380;
const NOTE_HEIGHT = 112;
const ABANDON_WIDTH = 96;
const CONST_WIDTH = 220;
const LANE_MARGIN = 24;
const COLOR = { same: '#0d9488', pipeline: '#2563eb', lookup: '#7c3aed', choice: '#7c3aed', ignore: '#94a3b8', const: '#2563eb' };
const LABEL_MAX = 34;

const handleOf = (id, direction, side, target) => ({ id, direction, anchor: { side, ...(target ? { target } : {}) }, isMarkerHidden: true });
const shorten = (text, max = LABEL_MAX) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);
const tableHeightOf = (table) => TABLE_HEAD + (table?.columnList?.length ?? 0) * TABLE_ROW;

// a table of the reading of a database parameter as the table card of the framework (dataverse-table)
function tableNodeBuild(table, { id, x, y, handleList = [], link }) {
  return {
    id, renderer: { type: 'dataverse-table' }, position: { x, y }, size: { width: TABLE_WIDTH, height: 'auto' }, link,
    data: {
      name: table.name || table.logical, nameLogical: table.logical,
      columns: (table.columnList ?? []).map((column) => ({ id: column.logical, name: column.name || column.logical, nameLogical: column.logical, type: column.type,
        key: column.isPrimaryId ? 'PK' : ['Lookup', 'Customer', 'Owner'].includes(column.type) ? 'FK' : undefined, isRequired: column.isRequired })),
    },
    handles: handleList,
  };
}

// the number an action runs at, and its name
const actionNameOf = (action) => action.resolved?.name || action.name || `${action.source.table} → ${action.target.table}`;

// how a column is judged the same, in a few words: the label of its line
export function compareShortOf(column, word = (text) => text) {
  const compare = column.judge === 'ignore' ? 'ignore' : column.compare ?? 'same';
  if (compare === 'ignore' || stepListIsAbandoned(column.stepList)) return column.reason ? shorten(column.reason, 26) : '';
  if (!column.source) return shorten(`${word('constant')}: ${stepListText(column.stepList, word)}`);
  if (compare === 'same') return word('same value');
  if (compare === 'lookup') {
    if (column.lookup?.by === 'name') return word('same name');
    return column.lookup?.isNameChecked ? word('same id and name') : word('same record');
  }
  if (compare === 'choice') {
    if (column.choice?.by === 'label') return word('same label');
    if (column.choice?.by === 'map') return shorten(word('via {name}', { name: column.choice.name ?? '' }));
    return word('same option value');
  }
  const source = stepListText(column.stepList, word);
  const target = stepListText(column.targetStepList, word);
  return shorten(target ? `${source || word('as it is')} = ${target}` : source || word('same value'));
}

const compareOf = (column) => (column.judge === 'ignore' || stepListIsAbandoned(column.stepList) ? 'ignore' : !column.source ? 'const' : column.compare ?? 'same');

// ---------- the plan: a block board

function boardBuild(plan, { word }) {
  const paramList = plan.paramList ?? [];
  const actionList = plan.actionList ?? [];
  const choiceMapList = plan.choiceMapList ?? [];
  const execList = plan.execList ?? [];
  const databaseParamCount = paramList.filter((one) => one.type === 'database').length;
  const head = (kind, title, text, icon, tone, link = '') => ({ data: { title, text, icon: icon ?? KIND[kind]?.icon, tone: tone ?? KIND[kind]?.tone }, link });
  const levelTone = (problemList) => ((problemList ?? []).some((one) => one.level === 'error') ? 'red' : (problemList ?? []).some((one) => one.level === 'warning') ? 'amber' : undefined);
  const blockList = [
    { id: 'param', tone: 'blue', rowMax: Infinity, head: head('database', word('Parameters'), word('{count} given to the plan', { count: paramList.length }), 'database', 'blue'),
      rowList: paramList.map((param) => ({ id: `param:${param.id}`, link: 'command:',
        data: { title: param.name || param.id, text: param.type === 'database' ? `${param.id} · ${param.throughName ?? ''}` : `${param.id} · ${word('migration schema')}`,
          icon: KIND[param.type === 'database' ? 'database' : 'mig-schema']?.icon, tone: KIND[param.type === 'database' ? 'database' : 'mig-schema']?.tone, statusTone: param.isMissing ? 'red' : undefined } })),
      ghostList: [{ id: 'ghost:param', title: word('Add a database parameter'), link: 'command:param-database' }] },
    { id: 'action', tone: 'teal', rowMax: Infinity, head: head('check-plan', word('Actions'), word('{count}, run in this order', { count: actionList.length }), 'list-checks', 'teal', ACTIONS),
      rowList: actionList.map((action, index) => ({ id: `action:${action.id}`, link: actionPathOf(action.id),
        data: { title: `${index + 1}. ${actionNameOf(action)}`, icon: action.kind === 'row-count' ? 'hash' : 'arrow-right-left', tone: 'teal', badge: action.isDisabled ? word('off') : undefined,
          text: [action.kind === 'row-count' ? word('row count') : word('{count} columns', { count: (action.resolved?.columnList ?? []).filter((one) => compareOf(one) !== 'ignore').length }),
            databaseParamCount > 2 ? `${action.source.param} → ${action.target.param}` : ''].filter(Boolean).join(' · '),
          statusTone: levelTone(action.problemList) } })),
      ghostList: [{ id: 'ghost:action', title: word('New action'), link: 'command:action-new' }] },
    { id: 'choice', tone: 'violet', rowMax: Infinity, head: head('mig-schema', word('Option set mappings'), word('{count} of the plan', { count: choiceMapList.length }), 'list-checks', 'violet', MAPPINGS),
      rowList: choiceMapList.map((map) => ({ id: `choice:${map.key}`, link: mappingPathOf(map.key),
        data: { title: map.name || map.key, text: `${map.source?.choice ?? ''} → ${map.target?.choice ?? ''}`, icon: 'split', tone: 'violet' } })),
      ghostList: [{ id: 'ghost:choice', title: word('New option set mapping'), link: 'command:choice-new' }] },
    ...(execList.length ? [{ id: 'exec', tone: 'green', rowMax: 5, head: head('check-exec', word('Executions'), word('{count} made from it', { count: execList.length })),
      rowList: execList.map((exec) => ({ id: `exec:${exec.id}`, link: `go:/check/exec/${exec.id}`, data: { title: exec.name, text: exec.state ?? '', icon: KIND['check-exec']?.icon, tone: 'green' } })) }] : []),
  ];
  // what each uses that says something: the maps of the plan an action's columns go through. Every
  // action uses its two database parameters, nearly always the same two: lines from them would be
  // many and alike, so a row names them instead when there are more than two
  const lineList = [];
  const lineAdd = (source, target) => { if (source !== target && !lineList.some((one) => one.source === source && one.target === target)) lineList.push({ id: `use:${source}>${target}`, source, target, style: BOARD_LINE }); };
  for (const action of actionList) {
    for (const column of action.resolved?.columnList ?? []) {
      const map = column.choice?.by === 'map' ? choiceMapList.find((one) => one.name === column.choice.name || one.key === column.choice.map?.key) : null;
      if (map) lineAdd(`choice:${map.key}`, `action:${action.id}`);
    }
  }
  return blockBoardBuild({ blockList, lineList, isLineShown: true });
}

// ---------- the plan by its tables: a card per table, a line per action

function tablesBuild(plan, { word }) {
  const nodes = [];
  const connections = [];
  const targetIdByKey = new Map();
  let ySource = 0;
  let yTarget = 0;
  (plan.actionList ?? []).forEach((action, index) => {
    const source = plan.tableByParam?.[action.source.param]?.[action.source.table];
    const target = plan.tableByParam?.[action.target.param]?.[action.target.table];
    if (!source || !target) return;
    // every action its own card at the left (a table may be checked twice); a target table once
    const sourceId = `source:${action.id}`;
    nodes.push(tableNodeBuild(source, { id: sourceId, x: 0, y: ySource, handleList: [handleOf('out', 'out', 'right')], link: actionPathOf(action.id) }));
    const key = `${action.target.param}\t${action.target.table}`;
    if (!targetIdByKey.has(key)) {
      const y = Math.max(ySource, yTarget);
      targetIdByKey.set(key, `target:${action.target.param}:${action.target.table}`);
      nodes.push(tableNodeBuild(target, { id: targetIdByKey.get(key), x: TABLE_WIDTH + TABLE_GAP, y, handleList: [handleOf('in', 'in', 'left')] }));
      yTarget = y + tableHeightOf(target) + 48;
    }
    const count = (action.resolved?.columnList ?? []).filter((one) => compareOf(one) !== 'ignore').length;
    const text = `${index + 1}. ${action.kind === 'row-count' ? word('row count') : word('{count} columns', { count })}${action.isDisabled ? ` (${word('off')})` : ''}`;
    connections.push({ id: `action:${action.id}`, source: { nodeId: sourceId, handleId: 'out' }, target: { nodeId: targetIdByKey.get(key), handleId: 'in' }, link: actionPathOf(action.id),
      style: { stroke: COLOR.same, strokeWidth: 1.75, ...(action.isDisabled ? { strokeDasharray: '5 4' } : {}) }, label: { text, position: 0.5 } });
    ySource += tableHeightOf(source) + 48;
  });
  if (connections.length === 0) return { defaults: DEFAULTS, nodes, connections };
  return diagramArrangeApply({ defaults: DEFAULTS, nodes, connections }, diagramArrangerLanesAcross, { registry: powerPlatformNodeRegistry, laneMargin: LANE_MARGIN }).diagram;
}

// ---------- one action

export function actionSceneBuild(plan, action, { word }) {
  const source = plan.tableByParam?.[action.source.param]?.[action.source.table];
  const target = plan.tableByParam?.[action.target.param]?.[action.target.table];
  const resolved = action.resolved ?? {};
  const isCompare = action.kind !== 'row-count';
  const nodes = [];
  const connections = [];
  // the card of how it checks: a click opens its settings
  const identify = resolved.identify?.by === 'key' ? `${word('by key')}: ${(resolved.identify.columnList ?? []).map((one) => one.source).join(', ')}` : word('the same id');
  const ruleFrom = action.column?.from === 'table-map' ? word('the table map {table}', { table: action.column.table }) : word('written in the action');
  const metaList = [
    ...(isCompare ? [{ label: word('rows found by'), value: identify }] : []),
    { label: word('rows checked'), value: resolved.filterText || word('every row') },
    ...(isCompare ? [{ label: word('rows per batch'), value: String(resolved.batchSize ?? plan.option?.batchSize ?? '') }, { label: word('rules'), value: ruleFrom }] : []),
  ];
  const width = TABLE_WIDTH * 2 + TABLE_GAP;
  const problemText = (action.problemList ?? []).map((one) => one.message).join(' · ');
  const note = { id: 'settings', renderer: { type: 'card-note' }, position: { x: 0, y: 0 }, size: { width, height: 'auto' }, link: 'command:',
    data: { title: word('How it checks'), text: problemText || word('A click on this card or on a label offers what can be done; the pencil above edits the rules in place, lines drawn between the columns.'),
      tone: (action.problemList ?? []).some((one) => one.level === 'error') ? 'red' : action.isDisabled ? 'slate' : 'teal', tag: action.isDisabled ? word('switched off') : (isCompare ? word('Row comparison') : word('Row count')), metaList } };
  if (!source || !target) return { defaults: DEFAULTS, nodes: [note], connections };
  const top = NOTE_HEIGHT + 40;
  const xTarget = TABLE_WIDTH + TABLE_GAP;
  const handleSource = [];
  const handleTarget = [];
  const handleAdd = (list, handle) => { if (!list.some((one) => one.id === handle.id)) list.push(handle); };
  const sourceId = 'source';
  const targetId = 'target';
  let yConst = top + tableHeightOf(target) + 48;
  const columnList = resolved.columnList ?? [];
  const ignoredList = columnList.filter((one) => one.source && compareOf(one) === 'ignore');
  if (!isCompare) {
    handleSource.push(handleOf('out', 'out', 'right'));
    handleTarget.push(handleOf('in', 'in', 'left'));
    connections.push({ id: 'count', source: { nodeId: sourceId, handleId: 'out' }, target: { nodeId: targetId, handleId: 'in' }, link: 'command:',
      style: { stroke: COLOR.same, strokeWidth: 1.75 }, label: { text: word('as many rows'), position: 0.5 } });
  }
  // the columns not compared end on one card under the source table, entered from its right
  if (ignoredList.length) {
    nodes.push({ id: 'abandon', renderer: { type: 'operator-abandon' }, position: { x: TABLE_WIDTH - ABANDON_WIDTH, y: top + tableHeightOf(source) + 48 }, size: { width: ABANDON_WIDTH, height: 'auto' },
      data: { name: word('Not compared') }, handles: [handleOf('right', 'in', 'right')] });
  }
  for (const column of columnList) {
    const compare = compareOf(column);
    const key = column.source ?? `target:${column.target}`;
    const label = { text: compareShortOf(column, word), position: 0.5 };
    const link = 'command:';
    const style = { stroke: COLOR[compare] ?? COLOR.same, strokeWidth: 1.5, ...(compare === 'ignore' ? { strokeDasharray: '4 4' } : {}) };
    if (column.source && compare === 'ignore') {
      handleAdd(handleSource, handleOf(`c-${column.source}`, 'out', 'right', `column/${column.source}`));
      // the card says it: no label (why is in the rule, a right-click away), so the lines stay a bundle into it
      connections.push({ id: `rule:${key}`, source: { nodeId: sourceId, handleId: `c-${column.source}` }, target: { nodeId: 'abandon', handleId: 'right' }, style, link });
    } else if (column.source && column.target) {
      handleAdd(handleSource, handleOf(`c-${column.source}`, 'out', 'right', `column/${column.source}`));
      handleAdd(handleTarget, handleOf(`c-${column.target}`, 'in', 'left', `column/${column.target}`));
      connections.push({ id: `rule:${key}`, source: { nodeId: sourceId, handleId: `c-${column.source}` }, target: { nodeId: targetId, handleId: `c-${column.target}` }, style, link, label });
    } else if (column.target) {
      // a constant: a card of its own under the target table, into the column from the left, both ends
      // in the gap before the target (no column of its own between the tables)
      const id = `const:${column.target}`;
      nodes.push({ id, renderer: { type: 'operator-text' }, position: { x: xTarget + 40, y: yConst }, size: { width: CONST_WIDTH, height: 'auto' },
        data: { name: word('Constant'), description: stepListText(column.stepList, word) }, handles: [handleOf('left', 'out', 'left')] });
      yConst += 96;
      handleAdd(handleTarget, handleOf(`c-${column.target}`, 'in', 'left', `column/${column.target}`));
      connections.push({ id: `rule:${key}`, source: { nodeId: id, handleId: 'left' }, target: { nodeId: targetId, handleId: `c-${column.target}` }, style, link, label: { text: '', position: 0.5 } });
    }
  }
  nodes.push(
    tableNodeBuild(source, { id: sourceId, x: 0, y: top, handleList: handleSource }),
    tableNodeBuild(target, { id: targetId, x: xTarget, y: top, handleList: handleTarget }),
  );
  // routed without the card of how it checks, which stands over both tables and would be read as a
  // column joining them; a route follows its target, so the card added after moves nothing
  const routed = connections.length ? diagramArrangeApply({ defaults: DEFAULTS, nodes, connections }, diagramArrangerLanesAcross, { registry: powerPlatformNodeRegistry, laneMargin: LANE_MARGIN }).diagram : { defaults: DEFAULTS, nodes, connections };
  return { ...routed, nodes: [note, ...routed.nodes] };
}

// ---------- the actions in the order they run

const ORDER_WIDTH = 420;
const ORDER_HEIGHT = 52;
const ORDER_GAP = 30;

function actionsOrderBuild(plan, { word }) {
  const actionList = plan.actionList ?? [];
  const nodes = actionList.map((action, index) => ({
    id: `action:${action.id}`, renderer: { type: 'card-icon' }, position: { x: 0, y: index * (ORDER_HEIGHT + ORDER_GAP) }, size: { width: ORDER_WIDTH, height: ORDER_HEIGHT }, link: actionPathOf(action.id),
    data: { title: `${index + 1}. ${actionNameOf(action)}`, icon: action.kind === 'row-count' ? 'hash' : 'arrow-right-left', tone: 'teal', badge: action.isDisabled ? word('off') : undefined,
      text: action.kind === 'row-count' ? word('row count') : word('{count} columns', { count: (action.resolved?.columnList ?? []).filter((one) => compareOf(one) !== 'ignore').length }) },
    handles: [handleOf('next', 'out', 'bottom', 'icon'), handleOf('previous', 'in', 'top', 'icon')],
  }));
  // an arrow from each to the one run after it, straight down from mark to mark
  const connections = actionList.slice(1).map((action, index) => ({ id: `next:${actionList[index].id}`, source: { nodeId: `action:${actionList[index].id}`, handleId: 'next' }, target: { nodeId: `action:${action.id}`, handleId: 'previous' },
    renderer: { type: 'step' }, markerEnd: 'arrowClosed', style: { stroke: COLOR.same, strokeWidth: 1.5 } }));
  return { defaults: DEFAULTS, nodes, connections };
}

// ---------- the option set mappings of the plan

function mappingsBuild(plan, { word }) {
  return { defaults: DEFAULTS, connections: [], nodes: (plan.choiceMapList ?? []).map((map, index) => ({
    id: `choice:${map.key}`, renderer: { type: 'card-icon' }, position: { x: 0, y: index * (ORDER_HEIGHT + 16) }, size: { width: ORDER_WIDTH, height: ORDER_HEIGHT }, link: mappingPathOf(map.key),
    data: { title: map.name || map.key, icon: 'split', tone: 'violet',
      text: `${map.source?.param} · ${map.source?.choice} → ${map.target?.param} · ${map.target?.choice} · ${word('{mapped} of {count} paired', { mapped: (map.optionList ?? []).filter((one) => one.target !== null && one.target !== undefined).length, count: (map.optionList ?? []).length })}` },
    handles: [],
  })) };
}

// ---------- an option set mapping

export function mappingSceneBuild(plan, map, { word }) {
  const choiceOf = (side) => plan.choiceByParam?.[map[side]?.param]?.[map[side]?.choice] ?? null;
  const optionListOf = (side) => {
    const known = choiceOf(side)?.optionList;
    if (known?.length) return known;
    const valueSet = new Set((map.optionList ?? []).map((one) => one[side]).filter((one) => one !== null && one !== undefined));
    return [...valueSet].map((value) => ({ value, label: '' }));
  };
  const fieldList = [{ id: 'value', label: word('Value') }, { id: 'label', label: word('Label') }];
  const cardOf = (side, x, handleList) => {
    const choice = choiceOf(side);
    return { id: side, renderer: { type: 'table' }, position: { x, y: 0 }, size: { width: 300, height: 'auto' }, link: 'command:',
      data: { name: choice?.displayName || choice?.name || map[side]?.choice, nameLogical: `${map[side]?.param} · ${map[side]?.choice}`, isCompact: false, tone: 'violet', fields: fieldList,
        rows: optionListOf(side).map((option) => ({ id: `o${option.value}`, value: String(option.value), label: option.label ?? '' })), columnTemplate: '4.5rem 1fr' }, handles: handleList };
  };
  const handleSource = [];
  const handleTarget = [];
  const connections = [];
  (map.optionList ?? []).forEach((pair, index) => {
    if (pair.target === null || pair.target === undefined) return;
    if (!handleSource.some((one) => one.id === `o${pair.source}`)) handleSource.push(handleOf(`o${pair.source}`, 'out', 'right', `row/o${pair.source}`));
    if (!handleTarget.some((one) => one.id === `o${pair.target}`)) handleTarget.push(handleOf(`o${pair.target}`, 'in', 'left', `row/o${pair.target}`));
    connections.push({ id: `pair:${index}`, source: { nodeId: 'source', handleId: `o${pair.source}` }, target: { nodeId: 'target', handleId: `o${pair.target}` }, style: { stroke: COLOR.choice, strokeWidth: 1.5 } });
  });
  const nodes = [cardOf('source', 0, handleSource), cardOf('target', 300 + 260, handleTarget)];
  const routed = connections.length ? diagramArrangeApply({ defaults: DEFAULTS, nodes, connections }, diagramArrangerLanesAcross, { registry: powerPlatformNodeRegistry, laneMargin: LANE_MARGIN }).diagram : { defaults: DEFAULTS, nodes, connections };
  // where a mapping imported from a migration schema came from: it is the plan's own copy, under a name of its own
  if (map.from) {
    const schema = (plan.paramList ?? []).find((one) => one.id === map.from.param);
    const height = Math.max(...nodes.map((node) => 62 + (node.data.rows?.length ?? 0) * 33));
    routed.nodes = [...routed.nodes, { id: 'from', renderer: { type: 'card-note' }, position: { x: 0, y: height + 40 }, size: { width: 560, height: 'auto' },
      data: { title: word('Imported'), text: word('A copy of the mapping {key} of {schema}: the plan\'s own, under a name of its own.', { key: map.from.key, schema: schema?.name ?? map.from.param }), tone: 'violet' } }];
  }
  return routed;
}

// ---------- edited in place (card-diagram-flexible-switch.md#a-scene-edited-in-place)
//
// An action and a mapping give their scene a draft the visual editor of the framework edits where
// it is drawn, and what writes it back. Nothing of them is typed in a form.
//   a mapping   a card of its settings (its title is its name, an alias of its own when it was
//               imported; a value without a pair: a menu in its cell), its two option sets, a line
//               per pair: drawn from an option of the source to one of the target, taken away to
//               unpair it
//   an action   a card of its settings (its title is its name; rows per batch typed), its two tables
//               and a line per rule: drawn from a column of the source to one of the target (or to
//               the card Not compared), taken away to drop the rule; how a column is compared is a
//               property of its row (the edit card, beside the row chosen); a constant is a text
//               operator joined to a column of the target, its description the value

export const ON_MISSING_WORD = { fail: 'The row cannot be judged', null: 'Compared as empty', keep: 'Compared as it is' };
const COMPARE_CHOICE_LIST = [['same', 'same value'], ['lookup-id', 'same record'], ['lookup-id-name', 'same id and name'], ['lookup-name', 'same name'], ['choice-value', 'same option value'], ['choice-label', 'same label']];
const yamlOf = (diagram) => ({ version: 1, ...diagram });

// how a compiled column (or a rule) is compared, as one value of the property of its row
function compareKeyOf(column, plan) {
  const compare = compareOf(column);
  if (compare === 'ignore' || compare === 'const') return '';
  if (compare === 'lookup') return column.lookup?.by === 'name' ? 'lookup-name' : column.lookup?.isNameChecked ? 'lookup-id-name' : 'lookup-id';
  if (compare === 'choice') {
    if (column.choice?.by === 'map') {
      const map = (plan.choiceMapList ?? []).find((one) => one.key === column.choice.map?.key || one.name === column.choice.name);
      return map ? `map:${map.key}` : 'steps';
    }
    return column.choice?.by === 'label' ? 'choice-label' : 'choice-value';
  }
  return compare === 'pipeline' ? 'steps' : 'same';
}

// a rule from that value: what it was written with kept where the value keeps it (its steps, its map)
function ruleOf(key, source, target, before) {
  if (key === 'lookup-id' || key === 'lookup-id-name' || key === 'lookup-name') return { source, target, compare: 'lookup', lookup: { by: key === 'lookup-name' ? 'name' : 'id', ...(key === 'lookup-id-name' ? { isNameChecked: true } : {}) } };
  if (key === 'choice-value' || key === 'choice-label') return { source, target, compare: 'choice', choice: { by: key === 'choice-label' ? 'label' : 'value' } };
  if (key.startsWith('map:')) return { source, target, compare: 'choice', choice: { by: 'map', map: { from: 'plan', key: key.slice(4) } } };
  if (key === 'steps' && before && (before.compare === 'pipeline' || before.compare === 'choice')) return { ...before, source, target };
  if (key === '' && before && before.target === target && before.compare !== 'ignore') return { ...before, source, target };
  return { source, target, compare: 'same' };
}

// the end of a line on a card: its node and handle, whichever way it was drawn
const endsOf = (connection, sourceId) => (connection.target?.nodeId === sourceId ? [connection.target, connection.source] : [connection.source, connection.target]);

export function mappingEditBuild(plan, map, { word }) {
  const scene = mappingSceneBuild(plan, map, { word });
  const optionOf = (side) => scene.nodes.find((node) => node.id === side)?.data.rows ?? [];
  const valueByRow = { source: new Map(), target: new Map() };
  for (const side of ['source', 'target']) {
    const choice = plan.choiceByParam?.[map[side]?.param]?.[map[side]?.choice];
    for (const option of choice?.optionList ?? []) valueByRow[side].set(`o${option.value}`, option.value);
    for (const row of optionOf(side)) if (!valueByRow[side].has(row.id)) valueByRow[side].set(row.id, Number.isNaN(Number(row.value)) ? row.value : Number(row.value));
  }
  const cardOf = (side, x, handleSide) => {
    const card = scene.nodes.find((node) => node.id === side);
    return { ...card, link: undefined, position: { x, y: 120 }, handles: card.data.rows.map((row) => ({ id: row.id, direction: handleSide === 'right' ? 'out' : 'in', anchor: { target: `row/${row.id}`, side: handleSide } })) };
  };
  const settings = { id: 'settings', renderer: { type: 'table' }, position: { x: 0, y: 0 }, size: { width: 560, height: 'auto' },
    data: { name: map.name || map.key, nameLogical: `${map.source?.param} · ${map.source?.choice} → ${map.target?.param} · ${map.target?.choice}`, isCompact: true,
      fields: [{ id: 'what', label: word('Setting') }, { id: 'value', label: word('Value'), kind: 'enum', values: Object.values(ON_MISSING_WORD).map((text) => word(text)) }],
      rows: [{ id: 'onMissing', what: word('A value without a pair'), value: word(ON_MISSING_WORD[map.onMissing ?? 'fail']) }] }, handles: [] };
  // the words of the menu, back to what they say
  const onMissingByWord = new Map(Object.entries(ON_MISSING_WORD).map(([key, text]) => [word(text), key]));
  const connections = (map.optionList ?? []).filter((pair) => pair.target !== null && pair.target !== undefined)
    .map((pair, index) => ({ id: `pair:${index}`, source: { nodeId: 'source', handleId: `o${pair.source}` }, target: { nodeId: 'target', handleId: `o${pair.target}` }, style: { stroke: COLOR.choice, strokeWidth: 1.5 } }));
  return {
    registry: powerPlatformNodeRegistry,
    source: yamlOf({ defaults: DEFAULTS, nodes: [settings, cardOf('source', 0, 'right'), cardOf('target', 560, 'left')], connections }),
    // the draft as the map of the plan: the name typed in the title, the pairs drawn
    toMap(diagram) {
      const card = diagram.nodes.find((node) => node.id === 'settings');
      const name = String(card?.data?.name ?? '').trim();
      if (!name) throw new Error(word('A mapping has a name: type it in the title of its settings.'));
      const targetBySource = new Map();
      for (const line of diagram.connections ?? []) {
        const [from, to] = endsOf(line, 'source');
        if (from?.nodeId !== 'source' || to?.nodeId !== 'target') continue;
        const value = valueByRow.source.get(from.handleId);
        if (targetBySource.has(value)) throw new Error(word('An option of the source is paired once: {value} has two lines.', { value }));
        targetBySource.set(value, valueByRow.target.get(to.handleId));
      }
      const said = card?.data?.rows?.find((row) => row.id === 'onMissing')?.value;
      const onMissing = onMissingByWord.get(said) ?? (ON_MISSING_WORD[said] ? said : map.onMissing ?? 'fail');
      return { name, source: map.source, target: map.target, onMissing, ...(map.from ? { from: map.from } : {}),
        optionList: [...valueByRow.source.values()].map((value) => ({ source: value, target: targetBySource.has(value) ? targetBySource.get(value) : null })) };
    },
  };
}

export function actionEditBuild(plan, action, { word }) {
  const source = plan.tableByParam?.[action.source.param]?.[action.source.table];
  const target = plan.tableByParam?.[action.target.param]?.[action.target.table];
  if (!source || !target || action.kind === 'row-count') return null;
  const columnList = action.resolved?.columnList ?? [];
  const mappingList = plan.choiceMapList ?? [];
  const compareValueList = ['', ...COMPARE_CHOICE_LIST.map(([key]) => key), ...mappingList.map((map) => `map:${map.key}`), 'steps'];
  const compareLabel = { '': word('as its line says'), ...Object.fromEntries(COMPARE_CHOICE_LIST.map(([key, text]) => [key, word(text)])),
    ...Object.fromEntries(mappingList.map((map) => [`map:${map.key}`, word('via {name}', { name: map.name || map.key })])), steps: word('its steps, as written') };
  // the table of the Dataverse cards, a row knowing how its column is compared (the edit card)
  const tableKind = { ...dataverseTableNodeKind, schema: { ...dataverseTableNodeKind.schema, rowPropertyList: [...(dataverseTableNodeKind.schema.rowPropertyList ?? []),
    { id: 'compare', label: word('Compared'), kind: 'enum', values: compareValueList, valueLabels: compareLabel, isSearchable: true }] } };
  const registry = nodeRegistryBuild({ id: 'check-action', label: word('Check action'), kindList: [tableKind, ...operatorNodeKindList, tableNodeKind] });
  const compareBySource = new Map(columnList.filter((one) => one.source).map((one) => [one.source, compareKeyOf(one, plan)]));
  const tableOf = (table, id, x, side) => ({
    ...tableNodeBuild(table, { id, x, y: 120 }),
    data: { ...tableNodeBuild(table, { id, x, y: 120 }).data, columns: tableNodeBuild(table, { id, x, y: 120 }).data.columns.map((column) => (side === 'right' ? { ...column, compare: compareBySource.get(column.id) ?? '' } : column)) },
    handles: (table.columnList ?? []).map((column) => ({ id: `c-${column.logical}`, direction: side === 'right' ? 'out' : 'in', anchor: { target: `column/${column.logical}`, side } })),
  });
  const xTarget = TABLE_WIDTH + TABLE_GAP;
  const nodes = [
    { id: 'settings', renderer: { type: 'table' }, position: { x: 0, y: 0 }, size: { width: xTarget + TABLE_WIDTH, height: 'auto' },
      data: { name: action.name || actionNameOf(action), nameLogical: `${action.source.param} · ${action.source.table} → ${action.target.param} · ${action.target.table}`, isCompact: true,
        fields: [{ id: 'what', label: word('Setting') }, { id: 'value', label: word('Value') }], rows: [{ id: 'batchSize', what: word('rows per batch'), value: String(action.batchSize ?? '') }] }, handles: [] },
    tableOf(source, 'source', 0, 'right'),
    tableOf(target, 'target', xTarget, 'left'),
    { id: 'abandon', renderer: { type: 'operator-abandon' }, position: { x: TABLE_WIDTH - ABANDON_WIDTH, y: 120 + tableHeightOf(source) + 48 }, size: { width: ABANDON_WIDTH, height: 'auto' }, data: { name: word('Not compared') }, handles: [{ id: 'right', direction: 'in', anchor: { side: 'right' } }] },
  ];
  const connections = [];
  let yConst = 120 + tableHeightOf(target) + 48;
  for (const column of columnList) {
    const compare = compareOf(column);
    const key = column.source ?? `target:${column.target}`;
    if (column.source && compare === 'ignore') connections.push({ id: `rule:${key}`, source: { nodeId: 'source', handleId: `c-${column.source}` }, target: { nodeId: 'abandon', handleId: 'right' }, style: { stroke: COLOR.ignore, strokeDasharray: '4 4' } });
    else if (column.source && column.target) connections.push({ id: `rule:${key}`, source: { nodeId: 'source', handleId: `c-${column.source}` }, target: { nodeId: 'target', handleId: `c-${column.target}` }, label: { text: compareShortOf(column, word), position: 0.5 }, style: { stroke: COLOR[compare] ?? COLOR.same } });
    else if (column.target) {
      const id = `const:${column.target}`;
      nodes.push({ id, renderer: { type: 'operator-text' }, position: { x: xTarget + 40, y: yConst }, size: { width: CONST_WIDTH, height: 'auto' }, data: { name: word('Constant'), description: String(column.stepList?.find((step) => step.op === 'const')?.value ?? '') },
        handles: [{ id: 'left', direction: 'out', anchor: { side: 'left' } }] });
      yConst += 96;
      connections.push({ id: `rule:${key}`, source: { nodeId: id, handleId: 'left' }, target: { nodeId: 'target', handleId: `c-${column.target}` }, style: { stroke: COLOR.const } });
    }
  }
  return {
    registry,
    source: yamlOf({ defaults: { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'none' } }, nodes, connections }),
    // the draft as the action written whole: its name and batch, a rule per line (the rules written
    // before are the base: base, those of a table map written into it first)
    toAction(diagram, base) {
      const settings = diagram.nodes.find((node) => node.id === 'settings');
      const name = String(settings?.data?.name ?? '').trim();
      const batchText = String(settings?.data?.rows?.find((row) => row.id === 'batchSize')?.value ?? '').trim();
      if (batchText && !(Number(batchText) > 0)) throw new Error(word('Rows per batch is a number: {value}', { value: batchText }));
      const compareOfRow = new Map((diagram.nodes.find((node) => node.id === 'source')?.data?.columns ?? []).map((column) => [column.id, column.compare ?? '']));
      const beforeBySource = new Map((base.column?.columnList ?? []).filter((one) => one.source).map((one) => [one.source, one]));
      const ruleList = [];
      const seen = new Set();
      for (const line of diagram.connections ?? []) {
        const [from, to] = endsOf(line, 'source');
        if (from?.nodeId === 'source') {
          const sourceColumn = from.handleId.slice(2);
          if (seen.has(sourceColumn)) throw new Error(word('A column of the source has one rule: {column} has two lines.', { column: sourceColumn }));
          seen.add(sourceColumn);
          const before = beforeBySource.get(sourceColumn);
          if (to?.nodeId === 'abandon') ruleList.push({ source: sourceColumn, compare: 'ignore', ...(before?.reason ? { reason: before.reason } : {}) });
          else if (to?.nodeId === 'target') ruleList.push(ruleOf(compareOfRow.get(sourceColumn) ?? '', sourceColumn, to.handleId.slice(2), before));
          continue;
        }
        // a constant: a text operator joined to a column of the target
        const [constEnd, columnEnd] = line.target?.nodeId === 'target' ? [line.source, line.target] : [line.target, line.source];
        const operator = diagram.nodes.find((node) => node.id === constEnd?.nodeId);
        if (columnEnd?.nodeId === 'target' && operator?.renderer?.type === 'operator-text') {
          ruleList.push({ target: columnEnd.handleId.slice(2), compare: 'pipeline', stepList: [{ op: 'const', value: String(operator.data?.description ?? '') }] });
        }
      }
      const { id: _id, resolved: _resolved, problemList: _problemList, isRunnable: _isRunnable, ...written } = base;
      return { ...written, name: name || undefined, batchSize: batchText ? Number(batchText) : undefined, column: { from: 'inline', columnList: ruleList } };
    },
  };
}

// ---------- what can be done, scene by scene

// a state of the panel asking to be sure before something is taken out
const confirmState = (word, label, run) => ({
  id: 'confirm', label, placeholder: word('Sure?'),
  search: () => ({ entryList: [{ id: 'yes', label: word('Remove it'), icon: Trash2 }, { id: 'no', label: word('Keep it'), icon: Undo2 }] }),
  choose: (entry) => (entry.id === 'yes' ? run() : undefined),
});

// a state of the panel asking for a text: Enter takes it
const textState = (id, label, placeholder, take) => ({ id, label, placeholder, isText: true, choose: ({ text }) => take(text) });

// the entries of a search: those holding every word typed
const matchOf = (text) => {
  const wordList = String(text ?? '').toLowerCase().split(/\s+/).filter(Boolean);
  return (entry) => wordList.every((one) => `${entry.label} ${entry.description ?? ''}`.toLowerCase().includes(one));
};

// the commands a scene answers with, the word of the field of the panel said
export function checkPlanCommandListGet(plan, option, path, target) {
  const answer = commandAnswerGet(plan, option, path, target);
  const placeholder = option.word('What to do');
  return Array.isArray(answer) ? { list: answer, placeholder } : { placeholder, ...answer };
}

function commandAnswerGet(plan, { word, act }, path, target) {
  const id = plan.id;
  const scene = String(path ?? CHECK_PLAN_SCENE_ROOT);
  const actionList = plan.actionList ?? [];
  const mappingList = plan.choiceMapList ?? [];
  const databaseParamList = (plan.paramList ?? []).filter((one) => one.type === 'database' && !one.isMissing);
  const schemaParamList = (plan.paramList ?? []).filter((one) => one.type === 'mig-schema' && !one.isMissing);
  const noDatabase = databaseParamList.length ? null : word('Give the plan a database first: Add a database parameter');
  const noSchema = schemaParamList.length ? null : word('No migration schema is given to the plan: add one as a parameter');
  // what cannot be done here is shown, greyed out, with why
  const disabledIf = (reason, command) => (reason ? { ...command, isDisabled: true, reason, start: () => undefined } : command);
  // a command done at once answers nothing (an answer is a state of the panel)
  const done = (work) => () => { act.run('check-plan-scene', async () => { await work(); act.refresh(); }); };
  const sceneTo = (to) => ({ editor }) => { editor.scene?.go(to); };
  const editIn = (to) => ({ editor }) => { editor.scene?.edit(to); };
  const pageTo = (to) => () => { act.go(to); };
  // the tables and option sets of a database parameter, read once per panel
  const tableCache = new Map();
  const tableListOf = (param) => {
    if (!tableCache.has(param)) tableCache.set(param, act.call('check/plan/table/list', { id, param }).catch(() => ({ tableList: [], choiceList: [] })));
    return tableCache.get(param);
  };
  const tableSearch = (preferred = '') => async (text) => {
    const answerList = await Promise.all(databaseParamList.map(async (param) => ({ param, answer: await tableListOf(param.id) })));
    const entryList = answerList.flatMap(({ param, answer }) => (answer.tableList ?? []).map((table) => ({ id: `${param.id}\t${table.logical}`, label: table.name || table.logical, description: `${param.id} · ${table.logical}`, icon: Table2, param: param.id, table: table.logical })))
      .filter(matchOf(text)).sort((a, b) => Number(b.table === preferred) - Number(a.table === preferred));
    return { entryList: entryList.slice(0, 80), note: entryList.length > 80 ? word('{count} more: type to narrow', { count: entryList.length - 80 }) : undefined };
  };
  const choiceSearch = async (text) => {
    const answerList = await Promise.all(databaseParamList.map(async (param) => ({ param, answer: await tableListOf(param.id) })));
    return { entryList: answerList.flatMap(({ param, answer }) => (answer.choiceList ?? []).map((choice) => ({ id: `${param.id}\t${choice.name}`, label: choice.displayName || choice.name, description: `${param.id} · ${choice.name}`, icon: ListChecks, param: param.id, choice: choice.name })))
      .filter(matchOf(text)).slice(0, 80) };
  };
  const listSearch = (kind) => (text) => ({ entryList: act.listOf(kind).map((one) => ({ id: one.id, label: one.name, description: one.isExample ? word('example') : '', icon: kind === 'database' ? Database : Workflow })).filter(matchOf(text)) });
  const actionWritten = (action) => {
    const { id: _id, resolved: _resolved, problemList: _problemList, isRunnable: _isRunnable, ...data } = action;
    return data;
  };
  // the action as written, its rules written into it first when they are a table map's
  const actionOwn = async (action) => {
    if (action.column?.from !== 'table-map') return actionWritten(action);
    const out = await act.call('check/plan/action/inline', { id, action: action.id });
    return actionWritten(out.action ?? out);
  };
  const actionSet = (action, change) => done(async () => { const written = await actionOwn(action); await act.call('check/plan/action/set', { id, action: action.id, data: change(written) }); });
  const order = (actionId, move) => {
    const idList = actionList.map((one) => one.id);
    const index = idList.indexOf(actionId);
    const next = idList.filter((one) => one !== actionId);
    const at = move === 'top' ? 0 : move === 'bottom' ? next.length : Math.max(0, Math.min(next.length, index + (move === 'up' ? -1 : 1)));
    next.splice(at, 0, actionId);
    return done(() => act.call('check/plan/update', { id, actionIdList: next }));
  };
  // ---- what makes things: in the plan, the actions, the mappings
  const newAction = disabledIf(noDatabase, { id: 'action-new', label: word('New action…'), description: word('A pair of tables: the one read from, then the one its rows are looked for in'), icon: Plus, keywordList: ['add', 'table'],
    start: () => ({
      id: 'source', label: word('Read from'), placeholder: word('A table of a database parameter'), search: tableSearch(),
      choose: (sourceEntry) => ({
        id: 'target', label: word('Looked for in'), placeholder: word('A table of a database parameter'), search: tableSearch(sourceEntry.table),
        choose: (targetEntry) => ({
          id: 'kind', label: word('What it checks'), placeholder: '',
          search: () => ({ entryList: [{ id: 'row-compare', label: word('Row comparison'), description: word('Every row has its row in the target, the same column by column'), icon: Table2 }, { id: 'row-count', label: word('Row count'), description: word('As many rows on both sides'), icon: ListChecks }] }),
          choose: async (kindEntry) => {
            const out = await act.call('check/plan/action/add', { id, add: { kind: kindEntry.id, source: { param: sourceEntry.param, table: sourceEntry.table }, target: { param: targetEntry.param, table: targetEntry.table } } });
            const added = out?.addedList?.[0];
            if (added) act.sceneGo(actionPathOf(added)); else act.refresh();
          },
        }),
      }),
    }) });
  const schemaStep = (next) => (schemaParamList.length === 1 ? next(schemaParamList[0])
    : { id: 'schema', label: word('Migration schema'), search: () => ({ entryList: schemaParamList.map((one) => ({ id: one.id, label: one.name, description: one.id, icon: Workflow })) }), choose: (entry) => next(schemaParamList.find((one) => one.id === entry.id)) });
  const fromTableMaps = disabledIf(noSchema, { id: 'action-map', label: word('Actions from table maps…'), description: word('One per table map of a migration schema given to the plan, its rules taken from the map'), icon: Workflow,
    start: () => schemaStep((param) => ({
      id: 'map', label: word('Table maps of {name}', { name: param.name }), placeholder: word('Tick the table maps to check'), isMulti: true,
      search: async (text) => {
        const out = await act.call('check/plan/table-map/list', { id, param: param.id });
        return { entryList: (out.tableMapList ?? []).filter((one) => !one.reason).map((one) => ({ id: one.source, label: `${one.source} → ${one.target}`, description: one.isUsed ? word('an action takes its rules from it already') : word('{count} columns', { count: one.columnCount }), icon: Workflow })).filter(matchOf(text)) };
      },
      commitLabel: (count) => word('Add {count} actions', { count }),
      commit: async (entryList) => { await act.call('check/plan/action/add', { id, add: { from: 'table-map', param: param.id, tableList: entryList.map((one) => one.id) } }); act.refresh(); },
    })) });
  const newMapping = disabledIf(noDatabase, { id: 'choice-new', label: word('New option set mapping…'), description: word('Two option sets of the database parameters, their options paired by value, then by label'), icon: ListChecks,
    start: () => ({
      id: 'source', label: word('Option set of the source'), placeholder: word('An option set of a database parameter'), search: choiceSearch,
      choose: (sourceEntry) => ({
        id: 'target', label: word('Written as one of'), placeholder: word('An option set of a database parameter'), search: choiceSearch,
        choose: async (targetEntry) => {
          const side = { source: { param: sourceEntry.param, choice: sourceEntry.choice }, target: { param: targetEntry.param, choice: targetEntry.choice } };
          const proposed = await act.call('check/plan/choice/propose', { id, ...side });
          const out = await act.call('check/plan/choice/set', { id, key: '', map: { name: proposed.name || sourceEntry.label, ...side, optionList: proposed.optionList ?? [], onMissing: 'fail' } });
          act.sceneGo(mappingPathOf(out.choiceMap.key));
        },
      }),
    }) });
  const importMapping = disabledIf(noSchema, { id: 'choice-import', label: word('Import an option set mapping…'), description: word('A mapping of a migration schema given to the plan, copied into it under a name of its own'), icon: Workflow,
    start: () => schemaStep((param) => ({
      id: 'mapping', label: word('Option set mappings of {name}', { name: param.name }), placeholder: word('A mapping of the migration schema'),
      search: async (text) => {
        const out = await act.call('check/plan/table-map/list', { id, param: param.id });
        return { entryList: (out.choiceMapList ?? []).map((one) => ({ id: one.key, label: one.name, description: `${one.source} → ${one.target}`, icon: ListChecks })).filter(matchOf(text)) };
      },
      choose: (mapping) => ({
        id: 'alias', label: word('Its name in the plan'), placeholder: word('Its own name'),
        search: () => ({ entryList: [{ id: 'keep', label: word('Keep its name: {name}', { name: mapping.label }), icon: Check }, { id: 'alias', label: word('Give it an alias…'), icon: Pencil }] }),
        choose: async (entry) => {
          const take = async (name) => { const out = await act.call('check/plan/choice/import', { id, param: param.id, key: mapping.id, name }); act.sceneGo(mappingPathOf(out.choiceMap.key)); };
          if (entry.id === 'keep') return take('');
          return textState('alias-text', word('An alias'), mapping.label, (text) => take(text));
        },
      }),
    })) });
  const addDatabase = { id: 'param-database', label: word('Add a database parameter…'), description: word('A database the actions name tables of, reached through its first connection'), icon: Database,
    start: () => ({ id: 'database', label: word('Database'), placeholder: word('A database of the workspace'), search: listSearch('database'),
      choose: async (entry) => { await act.call('check/plan/param/set', { id, param: { type: 'database', database: entry.id } }); act.refresh(); } }) };
  const addSchema = { id: 'param-schema', label: word('Add a migration schema parameter…'), description: word('Its table maps and option set mappings become rules the actions may take'), icon: Workflow,
    start: () => ({ id: 'schema', label: word('Migration schema'), placeholder: word('A migration schema of the workspace'), search: listSearch('mig-schema'),
      choose: async (entry) => { await act.call('check/plan/param/set', { id, param: { type: 'mig-schema', schema: entry.id } }); act.refresh(); } }) };
  const OPTION_LIST = [['batchSize', 'Rows per batch'], ['maxConcurrency', 'Batches at once'], ['pageSize', 'Rows per read'], ['sampleMax', 'Rows a receipt lists']];
  const planOption = { id: 'option', label: word('Options of the plan…'), description: word('Rows per batch, batches at once, rows per read'), icon: Settings,
    start: () => ({ id: 'option', label: word('Options of the plan'), search: () => ({ entryList: OPTION_LIST.map(([key, text]) => ({ id: key, label: word(text), description: String(plan.option?.[key] ?? ''), icon: Settings })) }),
      choose: (entry) => textState('value', entry.label, String(plan.option?.[entry.id] ?? ''), async (text) => {
        if (!(Number(text) > 0)) throw new Error(word('A number above 0'));
        await act.call('check/plan/update', { id, option: { ...(plan.optionSaid ?? {}), [entry.id]: Number(text) } });
        act.refresh();
      }) }) };
  const runPlan = disabledIf(plan.isRunnable ? null : word('It cannot run yet: see its problems'), { id: 'run', label: word('Run the plan'), description: word('An execution made of it now, and started'), icon: Play, start: () => { act.execNew(); } });
  // ---- an action
  const actionCommandList = (action, { isInScene = false } = {}) => {
    const index = actionList.indexOf(action);
    const name = `${index + 1}. ${actionNameOf(action)}`;
    const isCompare = action.kind !== 'row-count';
    const sourceTable = plan.tableByParam?.[action.source.param]?.[action.source.table];
    const pairList = (action.resolved?.columnList ?? []).filter((one) => one.source && one.target && compareOf(one) !== 'ignore');
    const first = index === 0 ? word('It runs first already') : null;
    const last = index === actionList.length - 1 ? word('It runs last already') : null;
    return {
      heading: name,
      list: [
        ...(isInScene ? [] : [{ id: 'open', label: word('Open'), description: word('Its tables and its column rules'), icon: Table2, start: sceneTo(actionPathOf(action.id)) }]),
        disabledIf(isCompare && actionEditBuild(plan, action, { word }) ? null : word('A row count has no rules to draw'), { id: 'edit', label: word('Edit in place'), description: word('Its rules as lines between the columns, drawn and taken away'), icon: SquarePen, start: editIn(actionPathOf(action.id)) }),
        { id: 'rename', label: word('Rename…'), description: action.name || actionNameOf(action), icon: Pencil,
          start: () => textState('name', word('Its name'), actionNameOf(action), (text) => { actionSet(action, (written) => ({ ...written, name: text }))(); }) },
        disabledIf(isCompare ? null : word('A row count is counted whole'), { id: 'batch', label: word('Rows per batch…'), description: String(action.batchSize ?? plan.option?.batchSize ?? ''), icon: Settings,
          start: () => textState('batch', word('Rows per batch'), String(action.batchSize ?? plan.option?.batchSize ?? ''), (text) => {
            if (!(Number(text) > 0)) throw new Error(word('A number above 0'));
            actionSet(action, (written) => ({ ...written, batchSize: Number(text) }))();
          }) }),
        disabledIf(isCompare ? null : word('A row count finds no rows'), { id: 'identify', label: word('Rows found by…'), description: action.resolved?.identify?.by === 'key' ? word('a key') : word('the same id'), icon: Settings,
          start: () => ({ id: 'by', label: word('Rows found by'), search: () => ({ entryList: [{ id: 'guid', label: word('the same id'), icon: Check }, { id: 'key', label: word('a key of columns…'), description: word('Tick the pairs of columns whose values together find the row'), icon: Settings }] }),
            choose: (entry) => {
              if (entry.id === 'guid') { actionSet(action, (written) => ({ ...written, identify: { from: 'inline', by: 'guid' } }))(); return undefined; }
              return { id: 'key', label: word('The key'), isMulti: true, placeholder: word('Pairs of columns'),
                search: (text) => ({ entryList: pairList.map((one) => ({ id: `${one.source}\t${one.target}`, label: `${one.sourceName || one.source} → ${one.targetName || one.target}`, description: `${one.source} → ${one.target}`, icon: Table2 })).filter(matchOf(text)) }),
                commitLabel: (count) => word('Find rows by {count} columns', { count }),
                commit: (entryList) => { actionSet(action, (written) => ({ ...written, identify: { from: 'inline', by: 'key', columnList: entryList.map((one) => { const [source, targetColumn] = one.id.split('\t'); return { source, target: targetColumn }; }) } }))(); } };
            } }) }),
        { id: 'filter', label: word('Rows checked: a condition…'), description: action.resolved?.filterText || word('every row'), icon: Filter,
          start: () => ({ id: 'column', label: word('A column of the source'), placeholder: word('The column the condition is on'),
            search: (text) => ({ entryList: (sourceTable?.columnList ?? []).map((column) => ({ id: column.logical, label: column.name || column.logical, description: `${column.logical} · ${column.type}`, icon: Table2, column })).filter(matchOf(text)) }),
            choose: (columnEntry) => ({ id: 'op', label: word('The condition'),
              search: () => ({ entryList: ETL_FILTER_OP_LIST.filter((one) => !one.typeList || one.typeList.includes(typeClassOf(columnEntry.column?.type))).map((one) => ({ id: one.id, label: word(one.label), description: word(one.does ?? ''), icon: Filter, op: one })) }),
              choose: (opEntry) => {
                const add = (value) => { actionSet(action, (written) => ({ ...written, filter: filterEditEnd({ op: 'and', itemList: [...(written.filter ? [written.filter] : []), { column: columnEntry.id, op: opEntry.id, ...(value === undefined ? {} : { value }) }] }) }))(); };
                if (opEntry.op.isValued === false) { add(undefined); return undefined; }
                return textState('value', word('The value'), opEntry.op.isList ? word('values, by commas') : '', (text) => {
                  const typeClass = typeClassOf(columnEntry.column?.type);
                  add(opEntry.op.isList ? text.split(',').map((one) => filterValueOf(one.trim(), typeClass)).filter((one) => one !== undefined) : filterValueOf(text, typeClass));
                });
              } }) }) },
        disabledIf(action.filter ? null : word('Every row is checked already'), { id: 'filter-clear', label: word('Every row'), description: word('The conditions taken away'), icon: Filter, start: actionSet(action, (written) => ({ ...written, filter: undefined })) }),
        disabledIf(first, { id: 'up', label: word('Run it earlier'), description: word('One place up'), icon: ArrowUp, start: order(action.id, 'up') }),
        disabledIf(first, { id: 'top', label: word('Run it first'), icon: ArrowUp, start: order(action.id, 'top') }),
        disabledIf(last, { id: 'down', label: word('Run it later'), description: word('One place down'), icon: ArrowDown, start: order(action.id, 'down') }),
        disabledIf(last, { id: 'bottom', label: word('Run it last'), icon: ArrowDown, start: order(action.id, 'bottom') }),
        { id: 'switch', label: action.isDisabled ? word('Switch it on') : word('Switch it off'), description: action.isDisabled ? word('It runs with the plan again') : word('Left out when the plan runs'), icon: action.isDisabled ? Check : EyeOff,
          start: done(() => act.call('check/plan/action/set', { id, action: action.id, data: { ...actionWritten(action), isDisabled: !action.isDisabled || undefined } })) },
        { id: 'remove', label: word('Remove it…'), description: word('Taken out of the plan'), icon: Trash2,
          start: () => confirmState(word, word('Remove {name}?', { name }), async () => { await act.run('check-plan-scene', () => act.call('check/plan/action/remove', { id, action: action.id })); act.sceneGo(scene === actionPathOf(action.id) ? ACTIONS : scene); }) },
      ],
    };
  };
  // ---- a mapping
  const mappingCommandList = (map, { isInScene = false } = {}) => {
    const mapSet = (change) => done(() => act.call('check/plan/choice/set', { id, key: map.key, map: change({ name: map.name, source: map.source, target: map.target, optionList: map.optionList ?? [], onMissing: map.onMissing ?? 'fail', ...(map.from ? { from: map.from } : {}) }) }));
    return { heading: map.name || map.key, list: [
      ...(isInScene ? [] : [{ id: 'open', label: word('Open'), description: word('Its two option sets, a line per pair'), icon: ListChecks, start: sceneTo(mappingPathOf(map.key)) }]),
      { id: 'edit', label: word('Edit in place'), description: word('Its pairs as lines, drawn and taken away; its name typed'), icon: SquarePen, start: editIn(mappingPathOf(map.key)) },
      { id: 'rename', label: map.from ? word('Give it an alias…') : word('Rename…'), description: map.name || map.key, icon: Pencil,
        start: () => textState('name', word('Its name in the plan'), map.name || map.key, (text) => { mapSet((data) => ({ ...data, name: text }))(); }) },
      { id: 'missing', label: word('A value without a pair…'), description: word(ON_MISSING_WORD[map.onMissing ?? 'fail']), icon: Settings,
        start: () => ({ id: 'missing', label: word('A value without a pair'), search: () => ({ entryList: Object.entries(ON_MISSING_WORD).map(([key, text]) => ({ id: key, label: word(text), icon: key === (map.onMissing ?? 'fail') ? Check : Settings })) }),
          choose: (entry) => { mapSet((data) => ({ ...data, onMissing: entry.id }))(); } }) },
      { id: 'propose', label: word('Pair them again'), description: word('By value, then by label: the pairs made by hand are lost'), icon: Undo2,
        start: done(async () => {
          const proposed = await act.call('check/plan/choice/propose', { id, source: map.source, target: map.target });
          await act.call('check/plan/choice/set', { id, key: map.key, map: { name: map.name, source: map.source, target: map.target, optionList: proposed.optionList ?? [], onMissing: map.onMissing ?? 'fail', ...(map.from ? { from: map.from } : {}) } });
        }) },
      { id: 'remove', label: word('Remove it…'), description: word('A mapping a column of an action names is not removed'), icon: Trash2,
        start: () => confirmState(word, word('Remove {name}?', { name: map.name || map.key }), async () => { await act.run('check-plan-scene', () => act.call('check/plan/choice/remove', { id, key: map.key })); act.sceneGo(isInScene ? MAPPINGS : scene); }) },
    ] };
  };
  // ---- the plan, its actions, its mappings
  if (scene === CHECK_PLAN_SCENE_ROOT || scene === ACTIONS || scene === MAPPINGS) {
    if (target.kind === 'canvas') {
      if (scene === ACTIONS) return { heading: word('In the actions'), list: [newAction, fromTableMaps] };
      if (scene === MAPPINGS) return { heading: word('In the option set mappings'), list: [newMapping, importMapping] };
      return { heading: word('In the plan'), list: [newAction, fromTableMaps, addDatabase, addSchema, newMapping, importMapping, planOption, runPlan] };
    }
    const nodeId = target.kind === 'node' ? target.node?.id ?? '' : target.connection?.id ?? '';
    const [kind, ...rest] = nodeId.split(':');
    const key = rest.join(':');
    if (kind === 'action' || kind === 'source') {
      const action = actionList.find((one) => one.id === key);
      return action ? actionCommandList(action) : [];
    }
    if (kind === 'param') {
      const param = (plan.paramList ?? []).find((one) => one.id === key);
      if (!param) return [];
      const paramSet = (patch) => async () => { await act.call('check/plan/param/set', { id, param: { id: param.id, type: param.type, ...(param.type === 'database' ? { database: param.database } : { schema: param.schema }), ...patch } }); act.refresh(); };
      return {
        heading: `${param.id} · ${param.name ?? ''}`,
        list: [
          param.type === 'database'
            ? { id: 'change', label: word('Another database…'), description: param.name, icon: Database, start: () => ({ id: 'database', label: word('Database'), search: listSearch('database'), choose: (entry) => paramSet({ database: entry.id })() }) }
            : { id: 'change', label: word('Another migration schema…'), description: param.name, icon: Workflow, start: () => ({ id: 'schema', label: word('Migration schema'), search: listSearch('mig-schema'), choose: (entry) => paramSet({ schema: entry.id })() }) },
          disabledIf(param.type === 'database' ? null : word('A migration schema is reached through nothing'), { id: 'through', label: word('Reached through…'), description: param.throughName ?? '', icon: Settings,
            start: () => ({ id: 'through', label: word('Reached through, when the plan runs'),
              search: () => ({ entryList: [{ id: '', label: word('its first connection'), icon: Database }, ...act.throughListOf(param.database).map((one) => ({ id: one.id, label: one.label, icon: Database }))] }),
              choose: (entry) => paramSet(entry.id.startsWith('pool:') ? { pool: entry.id.slice(5) } : entry.id.startsWith('connection:') ? { connection: entry.id.slice(11) } : {})() }) }),
          ...(param.type === 'database' && param.database ? [{ id: 'page', label: word('Open the database'), icon: Database, start: pageTo(`/database/${param.database}`) }] : []),
          ...(param.type === 'mig-schema' && param.schema ? [{ id: 'page', label: word('Open the migration schema'), icon: Workflow, start: pageTo(`/mig-schema/${param.schema}`) }] : []),
          { id: 'remove', label: word('Remove it…'), description: word('A parameter something of the plan names is not removed'), icon: Trash2,
            start: () => confirmState(word, word('Remove {name}?', { name: param.id }), done(() => act.call('check/plan/param/remove', { id, param: param.id }))) },
        ],
      };
    }
    if (kind === 'choice') {
      const map = mappingList.find((one) => one.key === key);
      return map ? mappingCommandList(map) : [];
    }
    if (kind === 'exec') return [{ id: 'open', label: word('Open the execution'), icon: Play, start: pageTo(`/check/exec/${key}`) }];
    return [];
  }
  // ---- one action
  const actionMatch = scene.match(/^\/plan\/actions\/([^/]+)$/);
  if (actionMatch) {
    const action = actionList.find((one) => one.id === actionMatch[1]);
    if (!action) return [];
    if (target.kind === 'line' && String(target.connection?.id ?? '').startsWith('rule:')) {
      const key = target.connection.id.slice('rule:'.length);
      const column = (action.resolved?.columnList ?? []).find((one) => (one.source ?? `target:${one.target}`) === key);
      if (!column) return [];
      const rulesSet = (change) => actionSet(action, (written) => ({ ...written, column: { from: 'inline', columnList: change(written.column?.columnList ?? []) } }));
      const ruleWay = (way) => rulesSet((ruleList) => {
        const index = ruleList.findIndex((rule) => rule.source === column.source);
        const rule = way === 'ignore' ? { source: column.source, compare: 'ignore' } : ruleOf(way, column.source, column.target ?? ruleList[index]?.target, ruleList[index]);
        return index >= 0 ? ruleList.map((one, at) => (at === index ? rule : one)) : [...ruleList, rule];
      });
      const current = compareKeyOf(column, plan);
      const bothLookup = column.isSourceLookup && column.isTargetLookup;
      const bothChoice = ['Picklist', 'State', 'Status', 'MultiSelectPicklist'].includes(column.sourceType) && ['Picklist', 'State', 'Status', 'MultiSelectPicklist'].includes(column.targetType);
      const notLookup = bothLookup ? null : word('Not a lookup on both sides');
      const notChoice = bothChoice ? null : word('Not an option set column on both sides');
      const noTarget = column.target ? null : word('Draw the line to a column of the target first');
      const way = (keyWay, reason) => disabledIf(reason, { id: keyWay, label: COMPARE_CHOICE_LIST.find(([one]) => one === keyWay)?.[1] ? word(COMPARE_CHOICE_LIST.find(([one]) => one === keyWay)[1]) : keyWay, icon: keyWay === current ? Check : Workflow, start: ruleWay(keyWay) });
      return {
        heading: `${column.sourceName || column.source || ''} → ${column.targetName || column.target || word('not compared')}`,
        list: column.source ? [
          way('same', noTarget),
          way('lookup-id', noTarget ?? notLookup), way('lookup-id-name', noTarget ?? notLookup), way('lookup-name', noTarget ?? notLookup),
          way('choice-value', noTarget ?? notChoice), way('choice-label', noTarget ?? notChoice),
          ...mappingList.map((map) => disabledIf(noTarget ?? notChoice, { id: `map:${map.key}`, label: word('via {name}', { name: map.name || map.key }), icon: `map:${map.key}` === current ? Check : ListChecks, start: ruleWay(`map:${map.key}`) })),
          disabledIf(current === 'ignore' || compareOf(column) === 'ignore' ? word('It is not compared already') : null, { id: 'ignore', label: word('Not compared'), description: word('The column is left out of the comparison'), icon: EyeOff, start: ruleWay('ignore') }),
          { id: 'remove', label: word('Remove the rule'), description: word('A column without a rule is not compared'), icon: Trash2, start: rulesSet((ruleList) => ruleList.filter((rule) => rule.source !== column.source)) },
          { id: 'edit', label: word('Edit in place'), description: word('Its rules as lines between the columns, drawn and taken away'), icon: SquarePen, start: editIn(actionPathOf(action.id)) },
        ] : [
          { id: 'remove', label: word('Remove the constant'), icon: Trash2, start: rulesSet((ruleList) => ruleList.filter((rule) => rule.source || rule.target !== column.target)) },
          { id: 'edit', label: word('Edit in place'), description: word('The value is the description of its card'), icon: SquarePen, start: editIn(actionPathOf(action.id)) },
        ],
      };
    }
    if (target.kind === 'node' && target.node?.id !== 'settings') return [];
    return actionCommandList(action, { isInScene: true });
  }
  // ---- an option set mapping
  const mappingMatch = scene.match(/^\/plan\/mappings\/([^/]+)$/);
  if (mappingMatch) {
    const map = mappingList.find((one) => one.key === mappingMatch[1]);
    return map ? mappingCommandList(map, { isInScene: true }) : [];
  }
  return [];
}

// ---------- the provider

export function checkPlanProviderBuild(plan, { word = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text), act, signature } = {}) {
  const actionList = plan.actionList ?? [];
  const actionLabelOf = (action) => `${actionList.indexOf(action) + 1}. ${actionNameOf(action)}`;
  const sceneByPath = new Map();
  // an edit saved: the draft written back, then the plan read again
  const editOf = (built, write) => (built && act ? { registry: built.registry, source: built.source, save: async (raw) => { await write(yamlParse(raw)); act.refresh(); } } : undefined);
  const sceneOf = (path) => {
    if (sceneByPath.has(path)) return sceneByPath.get(path);
    let scene = null;
    if (path === CHECK_PLAN_SCENE_ROOT) {
      scene = { path, label: plan.name, viewDefault: 'board', viewList: [
        { id: 'board', label: word('Everything'), description: word('Its parameters, its actions in order, its option set mappings, its executions'), diagram: boardBuild(plan, { word }) },
        { id: 'tables', label: word('By table'), description: word('The tables read from at the left, those looked into at the right, a line per action'), diagram: tablesBuild(plan, { word }) },
      ] };
    }
    if (path === ACTIONS) scene = { path, label: word('Actions'), description: word('In the order they run'), diagram: actionsOrderBuild(plan, { word }) };
    if (path === MAPPINGS) scene = { path, label: word('Option set mappings'), diagram: mappingsBuild(plan, { word }) };
    const actionMatch = path.match(/^\/plan\/actions\/([^/]+)$/);
    const action = actionMatch ? actionList.find((one) => one.id === actionMatch[1]) : null;
    if (action) {
      const built = actionEditBuild(plan, action, { word });
      scene = { path, label: actionLabelOf(action), diagram: actionSceneBuild(plan, action, { word }),
        edit: editOf(built, async (diagram) => {
          const base = action.column?.from === 'table-map' ? ((await act.call('check/plan/action/inline', { id: plan.id, action: action.id })).action ?? action) : action;
          await act.call('check/plan/action/set', { id: plan.id, action: action.id, data: built.toAction(diagram, base) });
        }) };
    }
    const mappingMatch = path.match(/^\/plan\/mappings\/([^/]+)$/);
    const map = mappingMatch ? (plan.choiceMapList ?? []).find((one) => one.key === mappingMatch[1]) : null;
    if (map) {
      const built = mappingEditBuild(plan, map, { word });
      scene = { path, label: map.name || map.key, diagram: mappingSceneBuild(plan, map, { word }),
        edit: editOf(built, (diagram) => act.call('check/plan/choice/set', { id: plan.id, key: map.key, map: built.toMap(diagram) })) };
    }
    sceneByPath.set(path, scene);
    return scene;
  };
  return {
    signature,
    root: CHECK_PLAN_SCENE_ROOT,
    title: plan.name,
    labelGet: (path) => sceneOf(path)?.label ?? path,
    childListGet: (path) => (path === CHECK_PLAN_SCENE_ROOT ? [{ path: ACTIONS, label: word('Actions'), description: word('In the order they run') }, { path: MAPPINGS, label: word('Option set mappings') }]
      : path === ACTIONS ? actionList.map((action) => ({ path: actionPathOf(action.id), label: actionLabelOf(action), description: word('an action') }))
        : path === MAPPINGS ? (plan.choiceMapList ?? []).map((map) => ({ path: mappingPathOf(map.key), label: map.name || map.key, description: word('an option set mapping') })) : []),
    sceneGet: (path) => sceneOf(path),
    // a link the provider answers: a page of the app (nothing of the plan opens a form)
    linkOpen: (link) => {
      if (!act || !String(link).startsWith('go:')) return false;
      act.go(String(link).slice(3));
      return true;
    },
    commandListGet: (path, target) => (act ? checkPlanCommandListGet(plan, { word, act }, path, target) : []),
  };
}
