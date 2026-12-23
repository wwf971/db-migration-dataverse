// The scenes of a check plan (doc/chk_impl_ui.md#the-scenes-of-a-plan): the plan drawn so that it is
// read, and changed, where it is drawn. Every segment of a path is a scene:
//
//   /plan                    the plan, a block board (graph/block-board.js): its parameters, its actions
//                            in the order they run (numbered), its option set mappings (no executions:
//                            an execution froze the plan into a resource of its own, and is none of it); a
//                            line from a map to the actions going through it. The view tables: the
//                            tables of both sides, a line per action
//   /plan/actions            the actions in the order they run, one under another, an arrow from each
//                            to the next
//   /plan/actions/{id}       one action: the label of its settings and, beside it, a label for each
//                            of its two basic things after its tables (how a row finds its row, which
//                            rows are checked); its two tables, the source saying in each row how its
//                            column is compared (the field Compared as), a line from a column compared
//                            to the column of the target it is held against, in the color of the way;
//                            a constant a card of its own joined to its column; **how a row finds its
//                            row in thick lines of their own**: from the id of the source to the id of the
//                            target, or each pair of columns a node 同じ値 under the tables, joined by AND
//                            (or the groups of its expression) into 対応している行と判定; **which rows are
//                            checked** as cards of conditions at the outer side of each table; a legend
//                            whose boxes show and hide each kind of line. The line of a column leads
//                            (its label, its link) to the scene of that column
//   /plan/actions/{id}/rows:found-by, …/rows:source, …/rows:target   **how a row finds its row, which rows
//                            are checked** (graph/check-rows-scene.js), each the query it is, read only:
//                            reached by its label in the scene of the action, and by what draws it there
//   /plan/actions/{id}/{column}   **one column compared** (graph/check-column-scene.js): the pipeline its
//                            rule is compiled into, the value of each side through its steps into what
//                            holds them together (a logic expression where there are several parts),
//                            and what that judges; edited where it is drawn (graph/check-column-edit.js:
//                            a click on a card opens the fields of what it stands for, a right-click what
//                            is done with it). A constant: target:{column}
//   /plan/mappings           the option set mappings of the plan
//   /plan/mappings/{key}     one of them: the label of its settings, its two option sets, the source
//                            saying in each row what its option is written as, a line per pair
//
// An action and a mapping are edited where they are drawn (graph/check-plan-scene-edit.js): the
// diagram of the scene is the draft of the visual editor of the framework, so once the pencil of the bar
// starts the edit, nothing moving, a way of comparing is chosen in its cell, a line drawn between two
// columns, a name typed in the title, the settings set in the edit card beside their label. Save writes
// the draft back. **Only the pencil starts it** (the user, 2026-12-10): while the scene is read, a click
// on a thing follows its link (a line of a column: the scene of that column) or does nothing.
//
// What makes, orders or removes something is a command (#what-can-be-done below): the + of the bar
// or a double-click on the empty canvas for what is done in the scene, a right-click on a thing for
// what is done with it. A click never opens commands.
//
//   checkPlanProviderBuild(plan, { word, act, signature })   the provider of the scenes
//     plan    check/plan/get
//     act     what the scenes do, given by the page (the store stays there): { call(name, param),
//             run(key, work, message?), go(path) (a page of the app), reload() (the plan read again:
//             a promise), sceneGo(path) (a scene, once the plan is read again), execNew(),
//             listOf(kind), throughListOf(database), ruleCard({ plan, action, column, connectionId,
//             editor, word }) (the card of a line: the rule of its column, drawn by the page),
//             columnCard({ plan, action, segment, nodeId, part, editor, word }) (the card of a card of the
//             scene of a column: the fields of what it stands for, drawn by the page) }
//
// An action has two views: what is compared (a line from each column compared to the column it is
// held against), and also what is not (a line from each column not compared to the card 廃棄); each
// is edited in place with a draft of its own. A line let go on the empty canvas while editing opens
// a search of the columns of the target there, prefilled with the name of the column it comes from
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerLanesAcross } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeLayers.js';
import { diagramLaneWidthOf } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeRouter.js';
import { powerPlatformNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/power-platform-node-registry.js';
import { yamlParse } from '@react-doc/main/frontend/src/lib/yaml.js';
import { ArrowDown, ArrowUp, Check, Copy, Database, EyeOff, Filter, Key, ListChecks, Pencil, Play, Plus, Search, Settings, Table2, Trash2, Undo2, Workflow } from '@react-doc/main/frontend/UICommon.js';
import { ETL_FILTER_OP_LIST, conditionText, filterEditEnd, filterValueOf, stepListText, typeClassOf } from '../etl/etl-op.js';
import { LOGIC_WORD, logicIsEmpty, logicIsGroup, logicLeafList, logicText } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { KIND } from '../resource.js';
import { actionListFind, filterPresetAdd, filterPresetListOf, filterShownOf, identifyText, sideOf, sourceRowsShownOf, tableOf, paramShown } from '../view/check-data.js';
import { typeLabelOf } from './mig-map-scenes.js';
import { BOARD_LINE, blockBoardBuild } from './block-board.js';
import { COLUMN_WAY_ID, columnDraftReact, columnRuleListOf, columnRuleOf, columnRuleOfDraft, columnSceneBuild, columnSegmentOf, ruleIsSame } from './check-column-scene.js';
import { columnCommandListOf, columnDraftRead, columnDraftRuleOf, columnPanelWordsOf, columnPartOf, columnRuleImport, columnRuleProblem, ruleStepListOf } from './check-column-edit.js';
import { identifyTreeOf, rowsSceneBuild, rowsSegmentListOf, rowsSegmentOf } from './check-rows-scene.js';
import {
  ABANDON_HANDLE, ABANDON_ID, abandonIdOf, abandonNodeOf, abandonStackOf, actionLegendOf, CONST_COLOR, FILTER_COLOR, FILTER_ID, FILTER_LINE_STYLE, FILTER_TARGET_ID, IDENTIFY_AND_ID, IDENTIFY_COLOR, IDENTIFY_ID, IDENTIFY_LINE_STYLE, LABEL_ID_LIST, LEGEND_KEY, LINE_LABEL_POSITION, PAIR_COLOR,
  filterHandleOf, identifyOutHandleOf, lineIsFilter,
  SCENE_DEFAULTS, SETTINGS_ID, SOURCE_ID, TARGET_ID, WAY_IGNORE, WAY_KEPT, WAY_LIST, WAY_NONE,
  actionDraftRead, actionDraftReact, actionDraftRuleSignature, actionLinesDecorate, columnHandleOf, compareShortOf, draftFieldIsEditable, identifyHandleOf, labelBandOf, lineColumnOf, lineIsIdentify, lineStyleOf,
  mappingDraftRead, mappingDraftReact, optionHandleOf, ruleWayOf, sceneRouteApply, wayIsCompared, wayListOf, wayToneOf,
} from './check-plan-scene-edit.js';

export { compareShortOf };

export const CHECK_PLAN_SCENE_ROOT = '/plan';
export const ACTIONS = '/plan/actions';
export const MAPPINGS = '/plan/mappings';
export const actionPathOf = (id) => `${ACTIONS}/${id}`;
export const mappingPathOf = (key) => `${MAPPINGS}/${key}`;
// a column of an action compared (graph/check-column-scene.js): under the scene of its action, by the
// column of the source, or target:{column} for a constant
export const columnPathOf = (actionId, segment) => `${actionPathOf(actionId)}/${segment}`;
const DEFAULTS = SCENE_DEFAULTS;
const TABLE_WIDTH = 380;
const TABLE_HEAD = 62;
const TABLE_ROW = 33;
const TABLE_GAP = 380;
// the table of an action that says how each column is compared: a column wider
const SOURCE_WIDTH = 560;
const ACTION_GAP = 300;
// the gap between the tables of an action holds the bands of the labels of its lines (labelBandOf: beside
// the source; beside the target, those of its constants) and the lanes between them: as wide as they need,
// within these
const ACTION_GAP_MAX = 900;
// under the label of the settings
const TABLE_TOP = 60;
// a row whose words take two lines: what stands under a table keeps clear of it
const TABLE_ROW_TALL = 41;
const CONST_WIDTH = 220;
const LANE_MARGIN = 24;
const COLOR = { same: '#0d9488' };
const LABEL_MAX = 34;
export const ON_MISSING_WORD = { fail: 'The row cannot be judged', null: 'Compared as empty', keep: 'Compared as it is' };

// a handle a line ends at. In the scenes of an action and of a mapping its square is drawn, also when
// reading (isMarkerShown): where a line may be drawn from is seen, filled where one is
const handleOf = (id, direction, side, target, { isMarkerShown = false } = {}) => ({ id, direction, anchor: { side, ...(target ? { target } : {}) }, isMarkerHidden: !isMarkerShown });
const shorten = (text, max = LABEL_MAX) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);
const tableHeightOf = (table) => TABLE_HEAD + (table?.columnList?.length ?? 0) * TABLE_ROW;

// a table of the reading of a database parameter as the table card of the framework (dataverse-table).
// columnOf(column): what else its row says; dataExtra: what else the card says (further fields)
function tableNodeBuild(table, { id, x, y, width = TABLE_WIDTH, handleList = [], link, columnOf, dataExtra }) {
  return {
    id, renderer: { type: 'dataverse-table' }, position: { x, y }, size: { width, height: 'auto' }, link,
    data: {
      name: table.name || table.logical, nameLogical: table.logical,
      columns: (table.columnList ?? []).map((column) => ({ id: column.logical, name: column.name || column.logical, nameLogical: column.logical, type: column.type,
        key: column.isPrimaryId ? 'PK' : ['Lookup', 'Customer', 'Owner'].includes(column.type) ? 'FK' : undefined, isRequired: column.isRequired, ...columnOf?.(column) })),
      ...dataExtra,
    },
    handles: handleList,
  };
}

// the name an action goes by: its own, else its two tables
export const actionNameOf = (action) => action.resolved?.name || action.name || `${sideOf(action, 'source').name || sideOf(action, 'source').table} → ${sideOf(action, 'target').name || sideOf(action, 'target').table}`;

// the tone of what an action has to say: red with an error, amber with a warning
const levelToneOf = (problemList) => ((problemList ?? []).some((one) => one.level === 'error') ? 'red' : (problemList ?? []).some((one) => one.level === 'warning') ? 'amber' : undefined);

// ---------- the plan: a block board

// isReadOnly: drawn for reading alone (a version, a frozen plan): no dashed row making something, nor how the plan
// stands today (a parameter bound to nothing, an action that cannot run)
function boardBuild(plan, { word, shown = null, isReadOnly = false }) {
  const paramList = plan.paramList ?? [];
  // narrowed by a scope (checkPlanShownOf): the actions and mappings drawn, each numbered by its place in the whole plan
  const actionList = (plan.actionList ?? []).filter((action) => !shown || shown.actionIdSet.has(action.id));
  const numberOf = (action) => (plan.actionList ?? []).indexOf(action) + 1;
  const choiceMapList = (plan.choiceMapList ?? []).filter((map) => !shown || shown.choiceKeySet.has(map.key));
  const databaseParamCount = paramList.filter((one) => one.type === 'database').length;
  const head = (kind, title, text, icon, tone, link = '') => ({ data: { title, text, icon: icon ?? KIND[kind]?.icon, tone: tone ?? KIND[kind]?.tone }, link });
  const blockList = [
    { id: 'param', tone: 'blue', rowMax: Infinity, head: head('database', word('Parameters'), word('{count} given to the plan', { count: paramList.length }), 'database', 'blue'),
      rowList: paramList.map((param) => ({ id: `param:${param.id}`,
        data: { title: param.name || param.id, text: param.type === 'database' ? [paramShown(param.id, word), param.throughName ?? '', param.concern?.tableScope ? word('{count} of {total} tables', { count: param.concern.tableCount, total: param.concern.tableTotal }) : ''].filter(Boolean).join(' · ') : `${paramShown(param.id, word)} · ${word('migration plan')}`,
          icon: KIND[param.type === 'database' ? 'database' : 'mig-plan']?.icon, tone: KIND[param.type === 'database' ? 'database' : 'mig-plan']?.tone,
          badge: param.planTable?.tableCount ? word('{count} tables', { count: param.planTable.tableCount }) : undefined, statusTone: !isReadOnly && (param.isMissing || param.binding === 'none') ? 'amber' : undefined } })),
      ghostList: isReadOnly ? [] : [{ id: 'ghost:param', title: word('Add a database parameter'), link: 'command:param-database' }] },
    // the tables of the plan's own (doc/chk_impl.md#the-tables-of-a-plan): where each is assumed to be, the
    // version its actions read, what it is against its database as read; a row opens its page
    ...((plan.tableList ?? []).length ? [{ id: 'table', tone: 'slate', rowMax: 12,
      head: head('check-table', word('Tables'), word('{count} of the plan, each assumed to be in a database', { count: plan.tableList.length }), 'table', 'slate'),
      rowList: plan.tableList.map((table) => ({ id: `table:${table.id}`, link: isReadOnly || !plan.id ? '' : `go:/check/plan/${plan.id}/table/${table.id}`,
        data: { title: table.name || table.logical, text: [paramShown(table.param, word), table.versionList?.length > 1 ? `v${table.version}` : '', table.state?.state === 'not-read' ? word('not there yet') : ''].filter(Boolean).join(' · '),
          icon: 'table', tone: 'slate', badge: table.state?.state === 'differs' ? word('differs') : undefined, statusTone: table.state?.state === 'differs' ? 'amber' : undefined } })) }] : []),
    { id: 'action', tone: 'teal', rowMax: Infinity,
      head: head('check-plan', word('Check actions'), shown ? word('{count} of {total} in the scope chosen, run in this order', { count: actionList.length, total: shown.actionTotal }) : word('{count}, run in this order', { count: actionList.length }), 'list-checks', 'teal', ACTIONS),
      rowList: [...(shown && !actionList.length ? [{ id: 'action:none', data: { title: word('None of its actions is in the scope chosen'), icon: 'filter', tone: 'slate' } }] : []), ...actionList.map((action) => ({ id: `action:${action.id}`, link: actionPathOf(action.id),
        data: { title: `${numberOf(action)}. ${actionNameOf(action)}`, icon: action.kind === 'row-count' ? 'hash' : 'arrow-right-left', tone: 'teal',
          badge: action.isDisabled ? word('off') : !isReadOnly && action.isLeftOut ? word('cannot run') : undefined,
          text: [action.kind === 'row-count' ? word('row count') : word('{count} columns', { count: (action.resolved?.columnList ?? []).filter((one) => ruleWayOf(one, plan) !== WAY_IGNORE).length }),
            databaseParamCount > 2 ? `${paramShown(sideOf(action, 'source').param, word)} → ${paramShown(sideOf(action, 'target').param, word)}` : ''].filter(Boolean).join(' · '),
          statusTone: levelToneOf(action.problemList) } }))],
      ghostList: isReadOnly ? [] : [{ id: 'ghost:action', title: word('New action'), link: 'command:action-new' }] },
    { id: 'choice', tone: 'violet', rowMax: Infinity,
      head: head('mig-plan', word('Option set mappings'), shown ? word('{count} of {total}: those the actions drawn go through', { count: choiceMapList.length, total: shown.choiceTotal }) : word('{count} of the plan', { count: choiceMapList.length }), 'list-checks', 'violet', MAPPINGS),
      rowList: choiceMapList.map((map) => ({ id: `choice:${map.key}`, link: mappingPathOf(map.key),
        data: { title: map.name || map.key, text: `${map.source?.choice ?? ''} → ${map.target?.choice ?? ''}`, icon: 'split', tone: 'violet' } })),
      ghostList: isReadOnly ? [] : [{ id: 'ghost:choice', title: word('New option set mapping'), link: 'command:choice-new' }] },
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

function tablesBuild(plan, { word, shown = null }) {
  const nodes = [];
  const connections = [];
  const targetIdByKey = new Map();
  let ySource = 0;
  let yTarget = 0;
  (plan.actionList ?? []).forEach((action, index) => {
    if (shown && !shown.actionIdSet.has(action.id)) return;
    const source = tableOf(plan, action, 'source');
    const target = tableOf(plan, action, 'target');
    if (!source || !target) return;
    // every action its own card at the left (a table may be checked twice); a target table once
    const sourceId = `source:${action.id}`;
    nodes.push(tableNodeBuild(source, { id: sourceId, x: 0, y: ySource, handleList: [handleOf('out', 'out', 'right')], link: actionPathOf(action.id) }));
    const targetSide = sideOf(action, 'target');
    const key = `${targetSide.param}\t${targetSide.tableId ?? targetSide.table}\t${targetSide.version ?? ''}`;
    if (!targetIdByKey.has(key)) {
      const y = Math.max(ySource, yTarget);
      targetIdByKey.set(key, `target:${targetSide.param}:${targetSide.tableId ?? targetSide.table}:${targetSide.version ?? ''}`);
      nodes.push(tableNodeBuild(target, { id: targetIdByKey.get(key), x: TABLE_WIDTH + TABLE_GAP, y, handleList: [handleOf('in', 'in', 'left')] }));
      yTarget = y + tableHeightOf(target) + 48;
    }
    const count = (action.resolved?.columnList ?? []).filter((one) => ruleWayOf(one, plan) !== WAY_IGNORE).length;
    const text = `${index + 1}. ${action.kind === 'row-count' ? word('row count') : word('{count} columns', { count })}${action.isDisabled ? ` (${word('off')})` : ''}`;
    connections.push({ id: `action:${action.id}`, source: { nodeId: sourceId, handleId: 'out' }, target: { nodeId: targetIdByKey.get(key), handleId: 'in' }, link: actionPathOf(action.id),
      style: { stroke: COLOR.same, strokeWidth: 1.75, ...(action.isDisabled ? { strokeDasharray: '5 4' } : {}) }, label: { text, position: 0.5 } });
    ySource += tableHeightOf(source) + 48;
  });
  if (connections.length === 0) return { defaults: DEFAULTS, nodes, connections };
  return diagramArrangeApply({ defaults: DEFAULTS, nodes, connections }, diagramArrangerLanesAcross, { registry: powerPlatformNodeRegistry, laneMargin: LANE_MARGIN }).diagram;
}

// ---------- one action

// the label of the settings of an action: what the edit card shows beside it, the values it may
// change (name, rows per batch, switched on, note) and what it only says (where the rules come
// from, its problems). How its rows are found and which are checked have labels of their own
// (actionLabelListBuild)
function actionSettingsBuild(plan, action, { word }) {
  const isCompare = action.kind !== 'row-count';
  const problemList = action.problemList ?? [];
  const ruleFrom = action.column?.from === 'table-map' ? word('the table map {table}: written into the action when a rule is changed here', { table: action.column.table }) : word('written in the action');
  return {
    id: SETTINGS_ID, renderer: { type: 'card-label' }, position: { x: 0, y: 0 }, isPositionLocked: true, handles: [],
    data: {
      title: word('Settings'), icon: 'settings', tone: action.isDisabled ? 'slate' : 'teal', statusTone: levelToneOf(problemList),
      propertyList: [
        { id: 'name', label: word('Name'), kind: 'text' },
        { id: 'checks', label: word('Checks'), kind: 'text', isReadOnly: true },
        { id: 'isEnabled', label: word('Runs with the plan'), kind: 'bool' },
        ...(isCompare ? [{ id: 'batchSize', label: word('Rows per batch'), kind: 'text', placeholder: word('as the plan says: {count}', { count: plan.option?.batchSize ?? '' }) }] : []),
        ...(isCompare ? [{ id: 'ruleFrom', label: word('Rules'), kind: 'text', isReadOnly: true, isMultiline: true }] : []),
        { id: 'note', label: word('Note'), kind: 'text', isMultiline: true },
        ...(problemList.length ? [{ id: 'problemText', label: word('Problems'), kind: 'text', isReadOnly: true, isMultiline: true }] : []),
      ],
      name: actionNameOf(action), checks: isCompare ? word('Row comparison') : word('Row count'), isEnabled: !action.isDisabled, batchSize: String(action.batchSize ?? ''),
      ruleFrom, note: action.note ?? '', problemText: problemList.map((one) => one.message).join('\n'),
    },
  };
}

// The basic things of an action after its tables, each a label of its own beside the settings:
// **how a row of the source finds its row** (a row comparison; in the color of the lines drawing it),
// and **which rows are checked** of the source and of the target (colored once a condition narrows
// them; a row count: which rows are counted of each). A label says its value in a few words. They are not values of the draft of the scene: **a
// click on one opens the scene drawing it, read only** (its link: graph/check-rows-scene.js; the user,
// 2026-12-10: never a form from a click), a right-click what changes it, its form among it
// (#what-can-be-done). They are placed one after another (labelsPlace)
const LABEL_ROWS_KIND = { [IDENTIFY_ID]: 'identify', [FILTER_ID]: 'filter', [FILTER_TARGET_ID]: 'targetFilter' };
// the scene drawing one of the two basic things of an action (graph/check-rows-scene.js)
export const rowsPathOf = (actionId, kind) => `${actionPathOf(actionId)}/${rowsSegmentOf(kind)}`;
const PILL_VALUE_MAX = 44;
const PILL_GAP = 12;
// the width a label takes as the canvas draws it, before anything is drawn: its mark, its words (0.72rem,
// bold), its padding, the dot of a status. Rather wide than narrow: the next label starts after it
const pillWidthOf = (node) => 46 + (node.data.statusTone ? 14 : 0) + [...String(node.data.title ?? '')].reduce((sum, letter) => sum + (letter.charCodeAt(0) > 0x2e7f ? 11.8 : 6.9), 0);
function labelsPlace(labelList) {
  let x = 0;
  return labelList.map((node) => {
    const placed = { ...node, position: { x: Math.round(x), y: 0 } };
    x += pillWidthOf(node) + PILL_GAP;
    return placed;
  });
}

function actionLabelListBuild(plan, action, { word }) {
  const resolved = action.resolved ?? {};
  const isCompare = action.kind !== 'row-count';
  const howText = word('A click on this label shows it step by step; a right-click, what changes it (its form among it).');
  const labelOf = (id, { name, value, full = value, icon, tone, extraList = [] }) => ({
    id, renderer: { type: 'card-label' }, position: { x: 0, y: 0 }, isPositionLocked: true, handles: [], link: rowsPathOf(action.id, LABEL_ROWS_KIND[id]),
    data: {
      title: `${name}: ${shorten(String(value).replace(/\s+/g, ' '), PILL_VALUE_MAX)}`, icon, tone,
      propertyList: [{ id: 'valueText', label: name, kind: 'text', isReadOnly: true, isMultiline: true }, ...extraList.map(([key, label]) => ({ id: key, label, kind: 'text', isReadOnly: true, isMultiline: true })),
        { id: 'howText', label: word('Changed by'), kind: 'text', isReadOnly: true, isMultiline: true }],
      valueText: full, howText, ...Object.fromEntries(extraList.map(([key, , text]) => [key, text])),
    },
  });
  // the source: the set of rows it reads (when it reads one), then its conditions
  const rowSet = isCompare ? resolved.rowSet ?? action.rowSet ?? null : null;
  const filterOf = (labelId, key, name) => labelOf(labelId, { name: word(name), icon: 'filter', tone: action[key] || (key === 'filter' && rowSet) ? 'blue' : 'slate',
    value: key === 'filter' && rowSet ? sourceRowsShownOf(rowSet, resolved.filter ?? action.filter, resolved.filterText, word) : filterShownOf(resolved[key] ?? action[key], resolved[`${key}Text`], word) });
  if (!isCompare) return [filterOf(FILTER_ID, 'filter', 'Rows of the source counted'), filterOf(FILTER_TARGET_ID, 'targetFilter', 'Rows of the target counted')];
  // in the label, a key in a few words: its columns, a pair said once where both sides name it alike
  const identify = resolved.identify ?? action.identify;
  const pairShort = (one) => (one.source === one.target ? one.source : `${one.source} ＝ ${one.target}`);
  const identifyShort = identify?.by === 'key' ? word('key {columns}', { columns: (identify.columnList ?? []).map(pairShort).join(', ') })
    : identify?.by === 'expression' ? word('expression {text}', { text: logicText(identify.expression, pairShort, { word }) }) : word('the same id');
  const fromList = action.identify?.from === 'table-map' ? [['fromText', word('Taken from'), word('the table map {table}: written into the action when it is changed here', { table: action.identify.table })]] : [];
  return [
    labelOf(IDENTIFY_ID, { name: word('Rows found by'), value: identifyShort, full: identifyText(identify, word), icon: 'key', tone: 'amber', extraList: fromList }),
    filterOf(FILTER_ID, 'filter', 'Rows of the source checked'),
    filterOf(FILTER_TARGET_ID, 'targetFilter', 'Rows of the target checked'),
  ];
}

// the handles of the rows a row is found by: where the handle of each row stands, so the lines leave
// and reach the handles of the tables (the user, 2026-12-09), the target's both ways (a line into it, a
// line out of it into a node 同じ値)
const keyHandleListOf = (logicalList, side, handleIdOf, direction) => [...new Set(logicalList)].map((logical) => ({ id: handleIdOf(logical), direction,
  anchor: { side, target: `column/${logical}` }, isMarkerHidden: true }));

const IDENTIFY_LEAF_WIDTH = 116;
const IDENTIFY_GAP = 22;
const IDENTIFY_ROW = 78;
const legendOf = (id) => ({ legendKey: id });

// How a row finds its row, drawn (the user, 2026-12-09): lines much thicker than the others, never
// dashed. One pair of columns (the ids, a key of one column): one line from the column of the source to
// the column of the target, its label 行の特定方法: …. Several, or an expression: each pair a node 同じ値
// under the tables, a line into it from the column of each table; the nodes joined by the groups of the
// expression (AND for a key) one row lower each, into the node 対応している行と判定. The nodes stand under
// the gap between the tables (center), from top: the leaves in their order, then each group one row under
// the lowest of its items. Answers the nodes, the lines, the handles each table needs, the height taken
export function identifyDrawnBuild(tree, { word, center, top }) {
  const empty = { nodeList: [], connectionList: [], sourceHandleList: [], targetHandleList: [], height: 0 };
  if (!tree) return empty;
  const style = IDENTIFY_LINE_STYLE;
  const sourceEnd = (pair) => ({ nodeId: SOURCE_ID, handleId: identifyHandleOf(pair.source) });
  if (!logicIsGroup(tree)) {
    const text = `${word('Rows found by')}: ${tree.isId ? word('the same id') : word('same value')}`;
    return { ...empty, connectionList: [{ id: 'identify:0', source: sourceEnd(tree), target: { nodeId: TARGET_ID, handleId: identifyHandleOf(tree.target) }, style, label: { text, position: LINE_LABEL_POSITION }, ...legendOf(LEGEND_KEY.identify) }],
      sourceHandleList: keyHandleListOf([tree.source], 'right', identifyHandleOf, 'out'), targetHandleList: keyHandleListOf([tree.target], 'left', identifyHandleOf, 'in') };
  }
  const leafList = logicLeafList(tree);
  const heightOf = (node) => (logicIsGroup(node) ? 1 + Math.max(0, ...(node.itemList ?? []).map(heightOf)) : 0);
  const rowCount = heightOf(tree);
  const left = center - (leafList.length * (IDENTIFY_LEAF_WIDTH + IDENTIFY_GAP) - IDENTIFY_GAP) / 2;
  const nodeList = [];
  const connectionList = [];
  let leafIndex = 0;
  let groupIndex = 0;
  const handle = (id, direction, side, offset) => ({ id, direction, anchor: { side, ...(offset !== undefined ? { offset } : {}) }, isMarkerHidden: true });
  // answers { id, x } of the node placed (x: its middle)
  const place = (node) => {
    if (!logicIsGroup(node)) {
      const index = leafIndex++;
      const id = `identify:pair:${index}`;
      const x = left + index * (IDENTIFY_LEAF_WIDTH + IDENTIFY_GAP);
      const keyText = `${node.source} ＝ ${node.target}${node.stepList?.length ? ` (${stepListText(node.stepList, word)})` : ''}`;
      nodeList.push({ id, renderer: { type: 'card-label' }, position: { x, y: top }, size: { width: IDENTIFY_LEAF_WIDTH, height: 'auto' }, ...legendOf(LEGEND_KEY.identify),
        data: { title: node.stepList?.length ? word('same value, after steps') : word('same value'), icon: 'key', tone: 'amber', keyText,
          propertyList: [{ id: 'keyText', label: word('Rows found by'), kind: 'text', isReadOnly: true, isMultiline: true }] },
        handles: [handle('in-s', 'in', 'top', 0.3), handle('in-t', 'in', 'top', 0.7), handle('out', 'out', 'bottom')] });
      connectionList.push({ id: `identify:in:s:${index}`, source: sourceEnd(node), target: { nodeId: id, handleId: 'in-s' }, style, ...legendOf(LEGEND_KEY.identify) });
      connectionList.push({ id: `identify:in:t:${index}`, source: { nodeId: TARGET_ID, handleId: identifyOutHandleOf(node.target) }, target: { nodeId: id, handleId: 'in-t' }, style, ...legendOf(LEGEND_KEY.identify) });
      return { id, x: x + IDENTIFY_LEAF_WIDTH / 2 };
    }
    const placedList = (node.itemList ?? []).map(place);
    const id = node === tree ? IDENTIFY_AND_ID : `identify:group:${groupIndex}`;
    groupIndex += 1;
    const x = placedList.reduce((sum, one) => sum + one.x, 0) / Math.max(1, placedList.length);
    nodeList.push({ id, renderer: { type: 'card-label' }, position: { x: x - 40, y: top + heightOf(node) * IDENTIFY_ROW }, ...legendOf(LEGEND_KEY.identify),
      data: { title: word(LOGIC_WORD[node.op]), icon: 'split', tone: 'amber' }, handles: [handle('in', 'in', 'top'), handle('out', 'out', 'bottom')] });
    for (const one of placedList) connectionList.push({ id: `identify:join:${one.id}`, source: { nodeId: one.id, handleId: 'out' }, target: { nodeId: id, handleId: 'in' }, style, ...legendOf(LEGEND_KEY.identify) });
    return { id, x };
  };
  const placedTop = place(tree);
  const resultId = 'identify:result';
  nodeList.push({ id: resultId, renderer: { type: 'card-label' }, position: { x: placedTop.x - 80, y: top + (rowCount + 1) * IDENTIFY_ROW }, ...legendOf(LEGEND_KEY.identify),
    data: { title: word('judged its row'), icon: 'check', tone: 'green' }, handles: [handle('in', 'in', 'top')] });
  connectionList.push({ id: 'identify:out', source: { nodeId: placedTop.id, handleId: 'out' }, target: { nodeId: resultId, handleId: 'in' }, style, ...legendOf(LEGEND_KEY.identify) });
  return { nodeList, connectionList, height: (rowCount + 2) * IDENTIFY_ROW,
    sourceHandleList: keyHandleListOf(leafList.map((one) => one.source), 'right', identifyHandleOf, 'out'),
    targetHandleList: keyHandleListOf(leafList.map((one) => one.target), 'left', identifyOutHandleOf, 'out') };
}

const FILTER_LEAF_WIDTH = 220;
const FILTER_GROUP_WIDTH = 80;
const FILTER_STEP = 70;
const FILTER_LANE = 120;
const FILTER_LEAF_GAP = 14;
// the middle of a row of a table as its card draws it, about (the rows of the card are as tall as TABLE_ROW_TALL)
const rowMiddleOf = (table, logical) => TABLE_TOP + TABLE_HEAD + Math.max(0, (table.columnList ?? []).findIndex((column) => column.logical === logical)) * TABLE_ROW_TALL + TABLE_ROW_TALL / 2;

// Which rows of a table are checked, drawn (the user, 2026-12-09: the conditions on several columns of
// both sides, joined by AND / OR / NOT): at the outer side of the table (the source's left, the target's
// right), a card a condition (its column and what it asks) beside the row it reads, a line into it from
// that row; then the groups of the expression, a column further out each, at the middle of their items;
// and the node 比べる行 of that side. Mirrored for the target. edge: the x of the outer side of the table;
// direction: -1 to the left (the source), 1 to the right. Answers the nodes, the lines, the handles the
// table needs
export function filterDrawnBuild(filter, table, { word, side, tableId, edge, direction, title }) {
  const empty = { nodeList: [], connectionList: [], handleList: [] };
  if (logicIsEmpty(filter)) return empty;
  const tree = logicIsGroup(filter) ? filter : { op: 'and', itemList: [filter] };
  const style = FILTER_LINE_STYLE;
  const prefix = `filter:${side}`;
  const heightOf = (node) => (logicIsGroup(node) ? 1 + Math.max(0, ...(node.itemList ?? []).map(heightOf)) : 0);
  const columnLabelOf = (logical) => (table.columnList ?? []).find((column) => column.logical === logical)?.name || logical;
  const isLeft = direction < 0;
  const leafX = isLeft ? edge - FILTER_LANE - FILTER_LEAF_WIDTH : edge + FILTER_LANE;
  const groupXOf = (level) => (isLeft ? leafX - level * (FILTER_GROUP_WIDTH + FILTER_STEP) : leafX + FILTER_LEAF_WIDTH + FILTER_STEP + (level - 1) * (FILTER_GROUP_WIDTH + FILTER_STEP));
  const inSide = isLeft ? 'right' : 'left';
  const outSide = isLeft ? 'left' : 'right';
  const handle = (id, handleDirection, handleSide) => ({ id, direction: handleDirection, anchor: { side: handleSide }, isMarkerHidden: true });
  const nodeList = [];
  const connectionList = [];
  const handleColumnList = [];
  // the leaves in their order, each beside its row, none over another
  let below = -Infinity;
  let leafIndex = 0;
  let groupIndex = 0;
  const place = (node) => {
    if (!logicIsGroup(node)) {
      const id = `${prefix}:leaf:${leafIndex++}`;
      const y = Math.max(rowMiddleOf(table, node.column) - 22, below + FILTER_LEAF_GAP);
      below = y + 44;
      nodeList.push({ id, renderer: { type: 'card-note' }, position: { x: leafX, y }, size: { width: FILTER_LEAF_WIDTH, height: 'auto' }, ...legendOf(LEGEND_KEY.filter),
        data: { title: node.column ? columnLabelOf(node.column) : word('Column'), text: node.column ? conditionText(node, { word, columnLabelOf: () => node.column }) : '', tone: 'blue' },
        handles: [handle('in', 'in', inSide), handle('out', 'out', outSide)] });
      if (node.column && (table.columnList ?? []).some((column) => column.logical === node.column)) {
        handleColumnList.push(node.column);
        connectionList.push({ id: `${prefix}:in:${id}`, source: { nodeId: tableId, handleId: filterHandleOf(node.column) }, target: { nodeId: id, handleId: 'in' }, style, ...legendOf(LEGEND_KEY.filter) });
      }
      return { id, y: y + 22 };
    }
    const placedList = (node.itemList ?? []).map(place);
    const id = `${prefix}:group:${groupIndex++}`;
    const y = placedList.length ? (placedList[0].y + placedList[placedList.length - 1].y) / 2 : below + 30;
    nodeList.push({ id, renderer: { type: 'card-label' }, position: { x: groupXOf(heightOf(node)), y: y - 16 }, ...legendOf(LEGEND_KEY.filter),
      data: { title: word(LOGIC_WORD[node.op]), icon: 'split', tone: 'blue' }, handles: [handle('in', 'in', inSide), handle('out', 'out', outSide)] });
    for (const one of placedList) connectionList.push({ id: `${prefix}:join:${one.id}`, source: { nodeId: one.id, handleId: 'out' }, target: { nodeId: id, handleId: 'in' }, style, ...legendOf(LEGEND_KEY.filter) });
    return { id, y };
  };
  const placedTop = place(tree);
  const resultId = `${prefix}:result`;
  const resultX = isLeft ? groupXOf(heightOf(tree) + 1) - 60 : groupXOf(heightOf(tree) + 1);
  nodeList.push({ id: resultId, renderer: { type: 'card-label' }, position: { x: resultX, y: placedTop.y - 16 }, ...legendOf(LEGEND_KEY.filter),
    data: { title: title, icon: 'filter', tone: 'blue' }, handles: [handle('in', 'in', inSide)] });
  connectionList.push({ id: `${prefix}:out`, source: { nodeId: placedTop.id, handleId: 'out' }, target: { nodeId: resultId, handleId: 'in' }, style, ...legendOf(LEGEND_KEY.filter) });
  return { nodeList, connectionList, handleList: [...new Set(handleColumnList)].map((logical) => ({ id: filterHandleOf(logical), direction: 'out', anchor: { side: outSide, target: `column/${logical}` }, isMarkerHidden: false })) };
}

// the field of a source table saying how each column is compared: a choice in its row
function compareFieldBuild(plan, { word }) {
  const mappingList = plan.choiceMapList ?? [];
  const valueLabels = { [WAY_NONE]: word('No rule'), [WAY_IGNORE]: word('Not compared'), ...Object.fromEntries(WAY_LIST.map(([way, text]) => [way, word(text)])),
    ...Object.fromEntries(mappingList.map((map) => [`map:${map.key}`, word('via {name}', { name: map.name || map.key })])), [WAY_KEPT]: word('as written') };
  const valueList = Object.keys(valueLabels);
  return { id: 'compare', label: word('Compared as'), kind: 'enum', values: valueList, valueLabels, valuesKey: 'compareValueList', valueLabelsKey: 'compareLabels',
    valueTones: Object.fromEntries(valueList.filter((way) => way !== WAY_NONE).map((way) => [way, wayToneOf(way)])), width: '9.5rem' };
}

// One action as a diagram: read as it is, and the draft of its edit (check-plan-scene-edit.js).
// isAbandonShown: the view drawing what is not compared too, a line from each such column to a card
// 廃棄 of its own under the target table (a line drawn to one is a column not compared)
export function actionSceneBuild(plan, action, { word, isAbandonShown = false }) {
  const source = tableOf(plan, action, 'source');
  const target = tableOf(plan, action, 'target');
  const resolved = action.resolved ?? {};
  const isCompare = action.kind !== 'row-count';
  // the settings and, beside them, how its rows are found and which are checked
  const labelList = labelsPlace([actionSettingsBuild(plan, action, { word }), ...actionLabelListBuild(plan, action, { word })]);
  // a table the active reading no longer has: its labels and its problems are what is left to draw
  if (!source || !target) return { defaults: DEFAULTS, nodes: labelList, connections: [] };
  const nodes = [...labelList];
  const connections = [];
  if (!isCompare) {
    nodes.push(
      tableNodeBuild(source, { id: SOURCE_ID, x: 0, y: TABLE_TOP, handleList: [handleOf('out', 'out', 'right')] }),
      tableNodeBuild(target, { id: TARGET_ID, x: TABLE_WIDTH + ACTION_GAP, y: TABLE_TOP, handleList: [handleOf('in', 'in', 'left')] }),
    );
    connections.push({ id: 'count', source: { nodeId: SOURCE_ID, handleId: 'out' }, target: { nodeId: TARGET_ID, handleId: 'in' }, style: { stroke: COLOR.same, strokeWidth: 1.75 }, label: { text: word('as many rows'), position: 0.5 } });
    return sceneRouteApply({ defaults: DEFAULTS, nodes: nodes.map((node) => ({ ...node, isPositionLocked: true })), connections });
  }
  // the rules as they are written (those of a table map: as the map means them), each with what it compiled to
  const ruleList = resolved.ruleList ?? resolved.columnList ?? action.column?.columnList ?? [];
  const compiledByKey = new Map((resolved.columnList ?? []).map((one) => [one.source ?? `target:${one.target}`, one]));
  const ruleBySource = new Map(ruleList.filter((rule) => rule.source).map((rule) => [rule.source, rule]));
  const targetColumnSet = new Set((target.columnList ?? []).map((column) => column.logical));
  const xTarget = SOURCE_WIDTH + ACTION_GAP;
  // how a row is found: a logic expression of pairs of columns (identifyTreeOf), drawn under the tables
  const identifyTree = identifyTreeOf(resolved.identify ?? action.identify, source, target);
  nodes.push(
    tableNodeBuild(source, { id: SOURCE_ID, x: 0, y: TABLE_TOP, width: SOURCE_WIDTH,
      handleList: (source.columnList ?? []).map((column) => ({ ...handleOf(columnHandleOf(column.logical), 'out', 'right', `column/${column.logical}`, { isMarkerShown: true }), attachPolicy: 'single' })),
      columnOf: (column) => {
        const rule = ruleBySource.get(column.logical);
        const way = rule ? ruleWayOf(rule, plan) : WAY_NONE;
        const said = way === WAY_KEPT ? compareShortOf(compiledByKey.get(column.logical) ?? rule, word) : '';
        return { compare: way, compareBefore: way, compareValueList: wayListOf(column, plan, { isKept: way === WAY_KEPT }), ...(said ? { compareLabels: { [WAY_KEPT]: said } } : {}),
          reason: rule?.reason ?? '', note: rule?.note ?? '', description: rule?.reason || rule?.note || '' };
      },
      dataExtra: { fieldExtraList: [compareFieldBuild(plan, { word })],
        rowPropertyExtraList: [{ id: 'reason', label: word('Why it is not compared'), kind: 'text', isMultiline: true }, { id: 'note', label: word('Note'), kind: 'text', isMultiline: true }] } }),
    tableNodeBuild(target, { id: TARGET_ID, x: xTarget, y: TABLE_TOP, handleList: (target.columnList ?? []).map((column) => handleOf(columnHandleOf(column.logical), 'in', 'left', `column/${column.logical}`, { isMarkerShown: true })) }),
  );
  let yConst = TABLE_TOP + TABLE_HEAD + (target.columnList?.length ?? 0) * TABLE_ROW_TALL + 40;
  for (const rule of ruleList) {
    if (rule.source) {
      const way = ruleWayOf(rule, plan);
      const isColumnDrawn = ruleBySource.get(rule.source) === rule && (source.columnList ?? []).some((column) => column.logical === rule.source);
      if (wayIsCompared(way) && isColumnDrawn && rule.target && targetColumnSet.has(rule.target)) {
        connections.push({ id: `rule:${rule.source}`, source: { nodeId: SOURCE_ID, handleId: columnHandleOf(rule.source) }, target: { nodeId: TARGET_ID, handleId: columnHandleOf(rule.target) } });
      } else if (way === WAY_IGNORE && isColumnDrawn && isAbandonShown) {
        connections.push({ id: `rule:${rule.source}`, source: { nodeId: SOURCE_ID, handleId: columnHandleOf(rule.source) }, target: { nodeId: abandonIdOf(rule.source), handleId: ABANDON_HANDLE } });
      }
    } else if (rule.target && targetColumnSet.has(rule.target)) {
      // a constant: a card of its own under the target table, into its column from the left
      const id = `const:${rule.target}`;
      const value = (rule.stepList ?? []).find((step) => step.op === 'const')?.value;
      // a kind of line too: its card shown and hidden with it (the legend)
      nodes.push({ id, renderer: { type: 'operator-text' }, position: { x: xTarget + 40, y: yConst }, size: { width: CONST_WIDTH, height: 'auto' }, legendKey: LEGEND_KEY.constant,
        data: { name: word('Constant'), description: value === null || value === undefined ? '' : String(value) }, handles: [handleOf('left', 'out', 'left')] });
      yConst += 96;
      connections.push({ id: `rule:target:${rule.target}`, source: { nodeId: id, handleId: 'left' }, target: { nodeId: TARGET_ID, handleId: columnHandleOf(rule.target) } });
    }
  }
  // how a row finds its row: under both tables and their constants, centred on the gap between them (moved
  // with the gap: IDENTIFY_SHIFT below), lines of their own from handles where the handles of its rows are
  const tableNode = (id) => nodes.find((node) => node.id === id);
  const tableBottom = TABLE_TOP + TABLE_HEAD + Math.max(source.columnList?.length ?? 0, target.columnList?.length ?? 0) * TABLE_ROW_TALL;
  const identifyDrawn = identifyDrawnBuild(identifyTree, { word, center: SOURCE_WIDTH + ACTION_GAP / 2, top: Math.max(tableBottom + 60, yConst) });
  tableNode(SOURCE_ID).handles.push(...identifyDrawn.sourceHandleList);
  tableNode(TARGET_ID).handles.push(...identifyDrawn.targetHandleList);
  nodes.push(...identifyDrawn.nodeList);
  connections.push(...identifyDrawn.connectionList);
  if (identifyDrawn.height) yConst = Math.max(yConst, tableBottom + 60) + identifyDrawn.height;
  // which rows are checked: the conditions of each side at its outer side, the source's left, the target's right
  const filterSource = filterDrawnBuild(resolved.filter ?? action.filter, source, { word, side: 'source', tableId: SOURCE_ID, edge: 0, direction: -1, title: word('Rows of the source checked') });
  const filterTarget = filterDrawnBuild(resolved.targetFilter ?? action.targetFilter, target, { word, side: 'target', tableId: TARGET_ID, edge: xTarget + TABLE_WIDTH, direction: 1, title: word('Rows of the target checked') });
  tableNode(SOURCE_ID).handles.push(...filterSource.handleList);
  tableNode(TARGET_ID).handles.push(...filterTarget.handleList);
  nodes.push(...filterSource.nodeList, ...filterTarget.nodeList);
  connections.push(...filterSource.connectionList, ...filterTarget.connectionList);
  if (isAbandonShown) {
    // 廃棄: where a column of the target would be, under the target table and its constants, one per
    // column not compared and the one to draw to. Not in the gap: the arranger would take them for a
    // layer of their own, and every line would cross it
    nodes.push(abandonNodeOf(ABANDON_ID, { x: xTarget, y: yConst }, { word, stack: { x: xTarget, y: yConst } }));
    nodes.splice(0, nodes.length, ...abandonStackOf(nodes, connections, (source.columnList ?? []).map((column) => column.logical), { word }).nodes);
  }
  // every line says how its column is compared, in its color: as every draft of it does (actionLinesDecorate)
  const decorated = actionLinesDecorate({ nodes, connections }, { word, plan }).connections;
  // what stands right of the gap moves right as far as the labels need
  // the band of the labels beside the source, that of the constants beside the target (their lines leave it leftwards), the lanes between
  const bandWidth = labelBandOf(decorated, (id) => id === SOURCE_ID) + labelBandOf(decorated, (id) => String(id).startsWith('const:'));
  const shift = Math.min(ACTION_GAP_MAX, Math.max(ACTION_GAP, bandWidth + diagramLaneWidthOf(decorated.length, LANE_MARGIN))) - ACTION_GAP;
  // the nodes of how a row is found stay centred on the gap (half the shift); those of the source's conditions
  // stand left of it (none)
  const shiftOf = (node) => (node.id === SOURCE_ID || LABEL_ID_LIST.includes(node.id) || String(node.id).startsWith('filter:source') ? 0 : String(node.id).startsWith('identify:') ? shift / 2 : shift);
  const nodeShifted = (node) => (shift && shiftOf(node) ? { ...node, position: { ...node.position, x: node.position.x + shiftOf(node) },
    ...(node.data?.stack ? { data: { ...node.data, stack: { ...node.data.stack, x: node.data.stack.x + shiftOf(node) } } } : {}) } : node);
  const nodeList = nodes.map((node) => ({ ...nodeShifted(node), isPositionLocked: true }));
  // the legend first (the kinds drawn alone): the cards 廃棄 stay last, where a draft stacks them (abandonStackOf)
  const legend = actionLegendOf({ nodes: nodeList, connections: decorated }, { word });
  const routed = sceneRouteApply({ defaults: DEFAULTS, nodes: [...(legend ? [legend] : []), ...nodeList], connections: decorated });
  // **the line of a column leads to the scene of that column** (a click on it or its label, while the scene is
  // read): how it is compared, step by step. A line of a rule is rule:{column} (a constant: rule:target:{column});
  // added once the lines are routed, which keeps only what routing knows of them. While the scene is edited
  // a click focuses the line instead (the editor knows no link), its card beside it
  const segmentSet = new Set(columnRuleListOf(action).map(columnSegmentOf));
  // so do the lines and nodes drawing how a row finds its row, and which rows are checked: to the scene drawing
  // that thing (as its label does)
  const rowsLinkOf = (id) => (String(id).startsWith('identify:') ? { link: rowsPathOf(action.id, 'identify'), linkTitle: word('How a row finds its row, step by step') }
    : String(id).startsWith('filter:source') ? { link: rowsPathOf(action.id, 'filter'), linkTitle: word('Which rows are checked, step by step') }
      : String(id).startsWith('filter:target') ? { link: rowsPathOf(action.id, 'targetFilter'), linkTitle: word('Which rows are checked, step by step') } : null);
  return { ...routed,
    nodes: routed.nodes.map((node) => { const link = rowsLinkOf(node.id); return link ? { ...node, link: link.link } : node; }),
    connections: routed.connections.map((line) => {
      const segment = String(line.id).startsWith('rule:') ? String(line.id).slice('rule:'.length) : '';
      if (segment && segmentSet.has(segment)) return { ...line, link: columnPathOf(action.id, segment), linkTitle: word('How it is compared, step by step') };
      const link = rowsLinkOf(line.id);
      return link ? { ...line, ...link } : line;
    }) };
}

// ---------- the actions in the order they run

const ORDER_WIDTH = 420;
const ORDER_HEIGHT = 52;
const ORDER_GAP = 30;

function actionsOrderBuild(plan, { word, shown = null }) {
  // narrowed: the actions drawn one after another, each numbered by its place in the whole plan
  const actionList = (plan.actionList ?? []).filter((action) => !shown || shown.actionIdSet.has(action.id));
  const nodes = actionList.map((action, index) => ({
    id: `action:${action.id}`, renderer: { type: 'card-icon' }, position: { x: 0, y: index * (ORDER_HEIGHT + ORDER_GAP) }, size: { width: ORDER_WIDTH, height: ORDER_HEIGHT }, link: actionPathOf(action.id),
    data: { title: `${(plan.actionList ?? []).indexOf(action) + 1}. ${actionNameOf(action)}`, icon: action.kind === 'row-count' ? 'hash' : 'arrow-right-left', tone: 'teal', badge: action.isDisabled ? word('off') : undefined,
      text: action.kind === 'row-count' ? word('row count') : word('{count} columns', { count: (action.resolved?.columnList ?? []).filter((one) => ruleWayOf(one, plan) !== WAY_IGNORE).length }) },
    handles: [handleOf('next', 'out', 'bottom', 'icon'), handleOf('previous', 'in', 'top', 'icon')],
  }));
  // an arrow from each to the one run after it, straight down from mark to mark
  const connections = actionList.slice(1).map((action, index) => ({ id: `next:${actionList[index].id}`, source: { nodeId: `action:${actionList[index].id}`, handleId: 'next' }, target: { nodeId: `action:${action.id}`, handleId: 'previous' },
    renderer: { type: 'step' }, markerEnd: 'arrowClosed', style: { stroke: COLOR.same, strokeWidth: 1.5 } }));
  return { defaults: DEFAULTS, nodes, connections };
}

// ---------- the option set mappings of the plan

function mappingsBuild(plan, { word, shown = null }) {
  return { defaults: DEFAULTS, connections: [], nodes: (plan.choiceMapList ?? []).filter((map) => !shown || shown.choiceKeySet.has(map.key)).map((map, index) => ({
    id: `choice:${map.key}`, renderer: { type: 'card-icon' }, position: { x: 0, y: index * (ORDER_HEIGHT + 16) }, size: { width: ORDER_WIDTH, height: ORDER_HEIGHT }, link: mappingPathOf(map.key),
    data: { title: map.name || map.key, icon: 'split', tone: 'violet',
      text: `${paramShown(map.source?.param, word)} · ${map.source?.choice} → ${paramShown(map.target?.param, word)} · ${map.target?.choice} · ${word('{mapped} of {count} paired', { mapped: (map.optionList ?? []).filter((one) => one.target !== null && one.target !== undefined).length, count: (map.optionList ?? []).length })}` },
    handles: [],
  })) };
}

// ---------- an option set mapping

// the options of a side of a mapping: those of its option set as read, else those its pairs name
function mappingOptionListOf(plan, map, side) {
  const known = plan.choiceByParam?.[map[side]?.param]?.[map[side]?.choice]?.optionList;
  if (known?.length) return known;
  const valueSet = new Set((map.optionList ?? []).map((one) => one[side]).filter((one) => one !== null && one !== undefined));
  return [...valueSet].map((value) => ({ value, label: '' }));
}

// the value of each option by the id of its row, as its option set has it (a number, where a row keeps text)
export function mappingValueByRow(plan, map) {
  return Object.fromEntries(['source', 'target'].map((side) => [side, new Map(mappingOptionListOf(plan, map, side).map((option) => [optionHandleOf(option.value), option.value]))]));
}

// One mapping as a diagram: read as it is, and the draft of its edit (check-plan-scene-edit.js)
export function mappingSceneBuild(plan, map, { word }) {
  const choiceOf = (side) => plan.choiceByParam?.[map[side]?.param]?.[map[side]?.choice] ?? null;
  const sideText = (side) => `${paramShown(map[side]?.param, word)} · ${map[side]?.choice}`;
  const targetOptionList = mappingOptionListOf(plan, map, 'target');
  const targetValueSet = new Set(targetOptionList.map((option) => String(option.value)));
  const writtenBySource = new Map((map.optionList ?? []).filter((pair) => pair.target !== null && pair.target !== undefined && targetValueSet.has(String(pair.target))).map((pair) => [String(pair.source), String(pair.target)]));
  const migPlan = map.from ? (plan.paramList ?? []).find((one) => one.id === map.from.param) : null;
  const settings = {
    id: SETTINGS_ID, renderer: { type: 'card-label' }, position: { x: 0, y: 0 }, handles: [],
    data: {
      title: word('Settings'), icon: 'settings', tone: 'violet',
      propertyList: [
        { id: 'name', label: word('Name'), kind: 'text' },
        { id: 'onMissing', label: word('A value the mapping lacks'), kind: 'enum', values: Object.keys(ON_MISSING_WORD), valueLabels: Object.fromEntries(Object.entries(ON_MISSING_WORD).map(([key, text]) => [key, word(text)])) },
        { id: 'sourceText', label: word('Option set of the source'), kind: 'text', isReadOnly: true },
        { id: 'targetText', label: word('Written as one of'), kind: 'text', isReadOnly: true },
        ...(map.from ? [{ id: 'fromText', label: word('Imported'), kind: 'text', isReadOnly: true, isMultiline: true }] : []),
      ],
      name: map.name || map.key, onMissing: map.onMissing ?? 'fail', sourceText: sideText('source'), targetText: sideText('target'),
      fromText: map.from ? word('A copy of the mapping {key} of {plan}: the plan\'s own, under a name of its own.', { key: map.from.key, plan: migPlan?.name ?? map.from.param }) : '',
    },
  };
  const cardOf = (side, x, width, fields, rowOf, handleSide) => {
    const choice = choiceOf(side);
    const optionList = mappingOptionListOf(plan, map, side);
    // its title: the name people read, with where it is of; an option set with no other name is its name alone
    return { id: side, renderer: { type: 'table' }, position: { x, y: TABLE_TOP }, size: { width, height: 'auto' },
      data: { name: choice?.displayName || choice?.name || map[side]?.choice, nameLogical: choice?.displayName ? sideText(side) : map[side]?.param ?? '', isCompact: false, tone: 'violet', fields,
        rows: optionList.map((option) => ({ id: optionHandleOf(option.value), value: String(option.value), label: option.label ?? '', ...rowOf?.(option) })), columnTemplate: fields.length === 3 ? '4.5rem 1fr 10rem' : '4.5rem 1fr' },
      handles: optionList.map((option) => ({ ...handleOf(optionHandleOf(option.value), handleSide === 'right' ? 'out' : 'in', handleSide, `row/${optionHandleOf(option.value)}`, { isMarkerShown: true }), ...(handleSide === 'right' ? { attachPolicy: 'single' } : {}) })) };
  };
  const valueField = { id: 'value', label: word('Value'), isReadOnly: true };
  const labelField = { id: 'label', label: word('Label'), isReadOnly: true };
  // what an option of the source is written as: a choice among the options of the target, in its row
  const writtenField = { id: 'target', label: word('Paired with'), kind: 'enum', values: ['', ...targetOptionList.map((option) => String(option.value))], isSearchable: targetOptionList.length > 12,
    valueLabels: { '': word('No pair'), ...Object.fromEntries(targetOptionList.map((option) => [String(option.value), option.label ? `${option.value} · ${option.label}` : String(option.value)])) } };
  const nodes = [
    settings,
    cardOf('source', 0, 420, [valueField, labelField, writtenField], (option) => ({ target: writtenBySource.get(String(option.value)) ?? '' }), 'right'),
    cardOf('target', 420 + 260, 320, [valueField, labelField], null, 'left'),
  ];
  const connections = [...writtenBySource].filter(([sourceValue]) => nodes[1].data.rows.some((row) => row.value === sourceValue))
    .map(([sourceValue, targetValue]) => ({ id: `pair:${sourceValue}`, source: { nodeId: SOURCE_ID, handleId: optionHandleOf(sourceValue) }, target: { nodeId: TARGET_ID, handleId: optionHandleOf(targetValue) }, style: lineStyleOf(PAIR_COLOR) }));
  return sceneRouteApply({ defaults: DEFAULTS, nodes: nodes.map((node) => ({ ...node, isPositionLocked: true })), connections });
}

// ---------- what can be done, scene by scene (doc/chk_impl_ui.md#commands)
//
// What makes, orders or removes something: asked by the + of the bar or a double-click on the empty
// canvas (the scene), by a right-click on a card, a row or a line (that thing). A command is done at
// once, or asks in the panel for what it needs, state by state; what cannot be done there is greyed
// out with why. What is a value of an action or of a mapping (its name, how a column is compared, what
// an option is written as) is no command: it is changed where it is drawn.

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

function commandAnswerGet(plan, { word, act, shown = null }, path, target) {
  const id = plan.id;
  const scene = String(path ?? CHECK_PLAN_SCENE_ROOT);
  const actionList = plan.actionList ?? [];
  const mappingList = plan.choiceMapList ?? [];
  const databaseParamList = (plan.paramList ?? []).filter((one) => one.type === 'database' && !one.isMissing);
  const migPlanParamList = (plan.paramList ?? []).filter((one) => one.type === 'mig-plan' && !one.isMissing);
  const noDatabase = databaseParamList.length ? null : word('Give the plan a database first: Add a database parameter');
  const noMigPlan = migPlanParamList.length ? null : word('No migration plan is given to the plan: add one as a parameter');
  // what cannot be done here is shown, greyed out, with why
  const disabledIf = (reason, command) => (reason ? { ...command, isDisabled: true, reason, start: () => undefined } : command);
  // a command done at once answers nothing (an answer is a state of the panel)
  const done = (work) => () => { act.run('check-plan-scene', async () => { await work(); await act.reload(); }); };
  const sceneTo = (to) => ({ editor }) => { editor.scene?.go(to); };
  const pageTo = (to) => () => { act.go(to); };
  // the tables and option sets of a database parameter, read once per panel
  const tableCache = new Map();
  const tableListOf = (param) => {
    if (!tableCache.has(param)) tableCache.set(param, act.call('check/plan/table/list', { id, param }).catch(() => ({ tableList: [], choiceList: [] })));
    return tableCache.get(param);
  };
  // the tables of concern of the database parameters. sourceEntry: the table read from, when the table
  // looked into is searched: the tables it most likely corresponds to stand first, each saying how
  // likely it is (suggest/table/match: the names, the columns in common)
  const tableSearch = (sourceEntry = null) => {
    const likelyCache = new Map();
    const likelyOf = (param) => {
      if (!sourceEntry) return Promise.resolve([]);
      if (!likelyCache.has(param)) {
        likelyCache.set(param, act.call('suggest/table/match', { source: { plan: id, param: sourceEntry.param }, table: sourceEntry.table, target: { plan: id, param }, limit: 6 })
          .then((out) => out.candidateList ?? []).catch(() => []));
      }
      return likelyCache.get(param);
    };
    return async (text) => {
      const answerList = await Promise.all(databaseParamList.map(async (param) => ({ param, answer: await tableListOf(param.id), likelyList: await likelyOf(param.id) })));
      const entryList = answerList.flatMap(({ param, answer, likelyList }) => (answer.tableList ?? []).map((table) => {
        const likely = likelyList.find((one) => one.logical === table.logical);
        return { id: `${param.id}\t${table.logical}`, label: table.name || table.logical, icon: Table2, param: param.id, table: table.logical, score: likely?.score ?? 0,
          description: [paramShown(param.id, word), table.logical, likely ? word('likely: {percent}%', { percent: Math.round(likely.score * 100) }) : ''].filter(Boolean).join(' · ') };
      })).filter(matchOf(text)).sort((a, b) => b.score - a.score);
      return { entryList: entryList.slice(0, 80), note: entryList.length > 80 ? word('{count} more: type to narrow', { count: entryList.length - 80 }) : undefined };
    };
  };
  const choiceSearch = async (text) => {
    const answerList = await Promise.all(databaseParamList.map(async (param) => ({ param, answer: await tableListOf(param.id) })));
    return { entryList: answerList.flatMap(({ param, answer }) => (answer.choiceList ?? []).map((choice) => ({ id: `${param.id}\t${choice.name}`, label: choice.displayName || choice.name, description: `${paramShown(param.id, word)} · ${choice.name}`, icon: ListChecks, param: param.id, choice: choice.name })))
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
        id: 'target', label: word('Looked for in'), placeholder: word('A table of a database parameter'), search: tableSearch(sourceEntry),
        choose: (targetEntry) => ({
          id: 'kind', label: word('What it checks'), placeholder: '',
          search: () => ({ entryList: [{ id: 'row-compare', label: word('Row comparison'), description: word('Every row has its row in the target, the same column by column'), icon: Table2 }, { id: 'row-count', label: word('Row count'), description: word('As many rows on both sides'), icon: ListChecks }] }),
          choose: async (kindEntry) => {
            const out = await act.call('check/plan/action/add', { id, add: { kind: kindEntry.id, source: { param: sourceEntry.param, table: sourceEntry.table }, target: { param: targetEntry.param, table: targetEntry.table } } });
            const added = out?.addedList?.[0];
            if (added) act.sceneGo(actionPathOf(added)); else await act.reload();
          },
        }),
      }),
    }) });
  const migPlanStep = (next) => (migPlanParamList.length === 1 ? next(migPlanParamList[0])
    : { id: 'mig-plan', label: word('Migration plan'), search: () => ({ entryList: migPlanParamList.map((one) => ({ id: one.id, label: one.name, description: one.id, icon: Workflow })) }), choose: (entry) => next(migPlanParamList.find((one) => one.id === entry.id)) });
  const fromTableMaps = disabledIf(noMigPlan, { id: 'action-map', label: word('Actions from table maps…'), description: word('One per table map of a migration plan given to the plan, its rules taken from the map'), icon: Workflow,
    start: () => migPlanStep((param) => ({
      id: 'map', label: word('Table maps of {name}', { name: param.name }), placeholder: word('Tick the table maps to check'), isMulti: true,
      search: async (text) => {
        const out = await act.call('check/plan/table-map/list', { id, param: param.id });
        return { entryList: (out.tableMapList ?? []).filter((one) => !one.reason).map((one) => ({ id: one.id, label: one.name || `${one.source} → ${one.target}`, description: one.isUsed ? word('an action takes its rules from it already') : word('{count} columns', { count: one.columnCount }), icon: Workflow })).filter(matchOf(text)) };
      },
      commitLabel: (count) => word('Add {count} actions', { count }),
      commit: async (entryList) => { await act.call('check/plan/action/add', { id, add: { from: 'table-map', param: param.id, mapList: entryList.map((one) => one.id) } }); await act.reload(); },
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
  const importMapping = disabledIf(noMigPlan, { id: 'choice-import', label: word('Import an option set mapping…'), description: word('A mapping of a migration plan given to the plan, copied into it under a name of its own'), icon: Workflow,
    start: () => migPlanStep((param) => ({
      id: 'mapping', label: word('Option set mappings of {name}', { name: param.name }), placeholder: word('A mapping of the migration plan'),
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
      choose: async (entry) => { await act.call('check/plan/param/set', { id, param: { type: 'database', database: entry.id } }); await act.reload(); } }) };
  const addMigPlan = { id: 'param-mig-plan', label: word('Add a migration plan parameter…'), description: word('Its table maps and option set mappings become rules the actions may take'), icon: Workflow,
    start: () => ({ id: 'mig-plan', label: word('Migration plan'), placeholder: word('A migration plan of the workspace'), search: listSearch('mig-plan'),
      choose: async (entry) => { await act.call('check/plan/param/set', { id, param: { type: 'mig-plan', plan: entry.id } }); await act.reload(); } }) };
  const OPTION_LIST = [['batchSize', 'Rows per batch'], ['maxConcurrency', 'Batches at once'], ['pageSize', 'Rows per read'], ['sampleMax', 'Rows a receipt lists']];
  const planOption = { id: 'option', label: word('Options of the plan…'), description: word('Rows per batch, batches at once, rows per read'), icon: Settings,
    start: () => ({ id: 'option', label: word('Options of the plan'), search: () => ({ entryList: OPTION_LIST.map(([key, text]) => ({ id: key, label: word(text), description: String(plan.option?.[key] ?? ''), icon: Settings })) }),
      choose: (entry) => textState('value', entry.label, String(plan.option?.[entry.id] ?? ''), async (text) => {
        if (!(Number(text) > 0)) throw new Error(word('A number above 0'));
        await act.call('check/plan/update', { id, option: { ...(plan.optionSaid ?? {}), [entry.id]: Number(text) } });
        await act.reload();
      }) }) };
  const runPlan = disabledIf(plan.isRunnable ? null : word('It cannot run yet: see its problems'), { id: 'run', label: word('Run the plan'), description: word('An execution made of it now, and started'), icon: Play, start: () => { act.execNew(); } });
  // an action found by its name or its tables: its scene opens
  const findAction = disabledIf(actionList.length ? null : word('The plan has no action yet'), { id: 'action-find', label: word('Find an action…'), description: word('By its name or its tables: its scene opens'), icon: Search, keywordList: ['search', 'table', 'go', 'open'],
    start: () => ({ id: 'action', label: word('Find an action'), placeholder: word('A name, a table'),
      search: (text) => {
        // narrowed by a scope: among the actions drawn
        const foundList = actionListFind(actionList.filter((action) => !shown || shown.actionIdSet.has(action.id)), text, word);
        return { entryList: foundList.slice(0, 80).map((action) => ({ id: action.id, label: `${actionList.indexOf(action) + 1}. ${actionNameOf(action)}`, icon: action.kind === 'row-count' ? ListChecks : Table2,
          description: [`${paramShown(sideOf(action, 'source').param, word)}.${sideOf(action, 'source').table} → ${paramShown(sideOf(action, 'target').param, word)}.${sideOf(action, 'target').table}`, action.kind === 'row-count' ? word('row count') : '', action.isDisabled ? word('off') : ''].filter(Boolean).join(' · ') })),
        note: foundList.length > 80 ? word('{count} more: type to narrow', { count: foundList.length - 80 }) : foundList.length === 0 ? word('No action by these words.') : undefined };
      },
      choose: (entry, { editor }) => { editor.scene?.go(actionPathOf(entry.id)); } }) });
  // ---- an action
  const actionCommandList = (action, { isInScene = false } = {}) => {
    const index = actionList.indexOf(action);
    const name = `${index + 1}. ${actionNameOf(action)}`;
    const isCompare = action.kind !== 'row-count';
    const sourceTable = tableOf(plan, action, 'source');
    const targetTable = tableOf(plan, action, 'target');
    const pairList = (action.resolved?.columnList ?? []).filter((one) => one.source && one.target && ruleWayOf(one, plan) !== WAY_IGNORE);
    const constTargetSet = new Set((action.resolved?.ruleList ?? action.resolved?.columnList ?? []).filter((one) => !one.source && one.target).map((one) => one.target));
    const first = index === 0 ? word('It runs first already') : null;
    const last = index === actionList.length - 1 ? word('It runs last already') : null;
    // the form of one of its two basic things, opened alone (view/CheckPlanDialog.jsx): how its rows
    // are found (the key with its steps), which rows are checked (conditions in groups)
    // (opened once the panel is done with its own drawing: a command may be started while it draws)
    const formOf = (formId, label, description, param) => ({ id: formId, label, description, icon: Pencil, start: () => { Promise.resolve().then(() => act.dialogOpen?.('check-plan-action', { id, action: action.id, ...param })); } });
    const identifyForm = formOf('identify-form', word('Its form…'), word('The same id, or a key of columns, each with the steps its value goes through'), { isIdentify: true });
    const filterForm = formOf('filter-form', word('Its form…'), word('Conditions on the columns, in groups: all of, any of, not'), { filterKey: 'filter' });
    const filterTargetForm = formOf('filter-target-form', word('Its form…'), word('Conditions on the columns, in groups: all of, any of, not'), { filterKey: 'targetFilter' });
    // how its rows are found, chosen in the panel: the same id at once, or the pairs of columns of a key ticked
    const isByKey = action.resolved?.identify?.by === 'key';
    const identifyGuid = disabledIf(isByKey || action.identify?.from === 'table-map' ? null : word('Its rows are found by the same id already'), { id: 'identify-guid', label: word('the same id'), description: word('The row of the target with the id of the source row'), icon: Check,
      start: actionSet(action, (written) => ({ ...written, identify: { from: 'inline', by: 'guid' } })) });
    const identifyKeyState = () => ({ id: 'key', label: word('The key'), isMulti: true, placeholder: word('Pairs of columns'),
      search: (text) => ({ entryList: pairList.map((one) => ({ id: `${one.source}\t${one.target}`, label: `${one.sourceName || one.source} → ${one.targetName || one.target}`, description: `${one.source} → ${one.target}`, icon: Table2 })).filter(matchOf(text)) }),
      commitLabel: (count) => word('Find rows by {count} columns', { count }),
      commit: (entryList) => { actionSet(action, (written) => ({ ...written, identify: { from: 'inline', by: 'key', columnList: entryList.map((one) => { const [source, targetColumn] = one.id.split('\t'); return { source, target: targetColumn }; }) } }))(); } });
    const identifyKey = { id: 'identify-key', label: word('a key of columns…'), description: word('Tick the pairs of columns whose values together find the row'), icon: Key, start: identifyKeyState };
    // which rows of a side are checked, said in the panel: a condition on a column of its table, one
    // said at once (a time, active rows), or every row again. key: filter (the source), targetFilter
    const filterCommandsOf = (key, table) => {
      const isTarget = key === 'targetFilter';
      const set = (make) => actionSet(action, (written) => ({ ...written, [key]: make(written[key]) }));
      const add = { id: isTarget ? 'filter-target' : 'filter', label: word(isTarget ? 'Rows of the target checked: a condition…' : 'Rows of the source checked: a condition…'), description: filterShownOf(action[key], action.resolved?.[`${key}Text`], word), icon: Filter,
        start: () => ({ id: 'column', label: word(isTarget ? 'A column of the target' : 'A column of the source'), placeholder: word('The column the condition is on'),
          search: (text) => ({ entryList: (table?.columnList ?? []).map((column) => ({ id: column.logical, label: column.name || column.logical, description: `${column.logical} · ${column.type}`, icon: Table2, column })).filter(matchOf(text)) }),
          choose: (columnEntry) => ({ id: 'op', label: word('The condition'),
            search: () => ({ entryList: ETL_FILTER_OP_LIST.filter((one) => !one.typeList || one.typeList.includes(typeClassOf(columnEntry.column?.type))).map((one) => ({ id: one.id, label: word(one.label), description: word(one.does ?? ''), icon: Filter, op: one })) }),
            choose: (opEntry) => {
              const addOne = (value) => { set((filter) => filterEditEnd({ op: 'and', itemList: [...(filter ? [filter] : []), { column: columnEntry.id, op: opEntry.id, ...(value === undefined ? {} : { value }) }] }))(); };
              if (opEntry.op.isValued === false) { addOne(undefined); return undefined; }
              return textState('value', word('The value'), opEntry.op.isList ? word('values, by commas') : '', (text) => {
                const typeClass = typeClassOf(columnEntry.column?.type);
                addOne(opEntry.op.isList ? text.split(',').map((one) => filterValueOf(one.trim(), typeClass)).filter((one) => one !== undefined) : filterValueOf(text, typeClass));
              });
            } }) }) };
      // said at once: a time typed where one is asked
      const presetList = filterPresetListOf(table).map((preset) => ({ id: `${add.id}-${preset.id}`, label: word(preset.label), description: `${preset.column} · ${word((ETL_FILTER_OP_LIST.find((one) => one.id === preset.op) ?? {}).label ?? preset.op)}`, icon: Filter,
        start: preset.valueKind === 'time'
          ? () => textState('value', word('The time'), '2026-01-31, 2026-01-31T09:00:00+09:00', (text) => { set((filter) => filterPresetAdd(filter, preset, text.trim()))(); })
          : set((filter) => filterPresetAdd(filter, preset)) }));
      const clear = disabledIf(action[key] ? null : (isCompare ? word('Every row is checked already') : word('Every row is counted already')), { id: `${add.id}-clear`, label: word('Every row'), description: word('The conditions taken away'), icon: Filter, start: set(() => undefined) });
      return { add, presetList, clear };
    };
    const filterSource = filterCommandsOf('filter', sourceTable);
    const filterTarget = filterCommandsOf('targetFilter', targetTable);
    const list = [
        ...(isInScene ? [] : [{ id: 'open', label: word('Open'), description: word('Its tables and its column rules'), icon: Table2, start: sceneTo(actionPathOf(action.id)) }]),
        disabledIf(isCompare ? null : word('A row count finds no rows'), { id: 'identify', label: word('Rows found by…'), description: action.resolved?.identify?.by === 'key' ? word('a key') : word('the same id'), icon: Key,
          start: () => ({ id: 'by', label: word('Rows found by'), search: () => ({ entryList: [{ id: 'guid', label: word('the same id'), icon: Check }, { id: 'key', label: word('a key of columns…'), description: word('Tick the pairs of columns whose values together find the row'), icon: Settings }] }),
            choose: (entry) => {
              if (entry.id === 'guid') { actionSet(action, (written) => ({ ...written, identify: { from: 'inline', by: 'guid' } }))(); return undefined; }
              return identifyKeyState();
            } }) }),
        filterSource.add,
        filterSource.clear,
        ...(isCompare ? [filterTarget.add, filterTarget.clear] : []),
        disabledIf(first, { id: 'up', label: word('Run it earlier'), description: word('One place up'), icon: ArrowUp, start: order(action.id, 'up') }),
        disabledIf(first, { id: 'top', label: word('Run it first'), icon: ArrowUp, start: order(action.id, 'top') }),
        disabledIf(last, { id: 'down', label: word('Run it later'), description: word('One place down'), icon: ArrowDown, start: order(action.id, 'down') }),
        disabledIf(last, { id: 'bottom', label: word('Run it last'), icon: ArrowDown, start: order(action.id, 'bottom') }),
        // a constant: a column of the target held against a value typed, whatever the source row says
        ...(isInScene ? [disabledIf(isCompare && targetTable ? null : word('A row count compares no column'), { id: 'const-new', label: word('A constant for a column…'), description: word('A column of the target held against a value typed, the same for every row'), icon: Plus,
          start: () => ({ id: 'column', label: word('A column of the target'), placeholder: word('The column the constant is held against'),
            search: (text) => ({ entryList: (targetTable?.columnList ?? []).filter((column) => !constTargetSet.has(column.logical)).map((column) => ({ id: column.logical, label: column.name || column.logical, description: `${column.logical} · ${column.type}`, icon: Table2 })).filter(matchOf(text)) }),
            choose: (columnEntry) => textState('value', word('The value'), '', (text) => { actionSet(action, (written) => ({ ...written, column: { from: 'inline', columnList: [...(written.column?.columnList ?? []), { target: columnEntry.id, compare: 'pipeline', stepList: [{ op: 'const', value: text }] }] } }))(); }) }) })] : []),
        { id: 'switch', label: action.isDisabled ? word('Switch it on') : word('Switch it off'), description: action.isDisabled ? word('It runs with the plan again') : word('Left out when the plan runs'), icon: action.isDisabled ? Check : EyeOff,
          start: done(() => act.call('check/plan/action/set', { id, action: action.id, data: { ...actionWritten(action), isDisabled: !action.isDisabled || undefined } })) },
        { id: 'remove', label: word('Remove it…'), description: word('Taken out of the plan'), icon: Trash2,
          start: () => confirmState(word, word('Remove {name}?', { name }), async () => { await act.run('check-plan-scene', () => act.call('check/plan/action/remove', { id, action: action.id })); act.sceneGo(scene === actionPathOf(action.id) ? ACTIONS : scene); }) },
    ];
    // asked on the label of one of its two basic things (or on a line of its key): what changes that thing
    if (isInScene === IDENTIFY_ID) return { heading: word('Rows found by'), list: [identifyForm, identifyGuid, identifyKey] };
    if (isInScene === FILTER_ID) return { heading: isCompare ? word('Rows of the source checked') : word('Rows of the source counted'), list: [filterForm, { ...filterSource.add, label: word('Add a condition…') }, ...filterSource.presetList, filterSource.clear] };
    if (isInScene === FILTER_TARGET_ID) return { heading: isCompare ? word('Rows of the target checked') : word('Rows of the target counted'), list: [filterTargetForm, { ...filterTarget.add, label: word('Add a condition…') }, ...filterTarget.presetList, filterTarget.clear] };
    return { heading: name, list: isInScene ? [...list, findAction] : list };
  };
  // ---- a mapping
  const mappingCommandList = (map, { isInScene = false } = {}) => {
    return { heading: map.name || map.key, list: [
      ...(isInScene ? [] : [{ id: 'open', label: word('Open'), description: word('Its two option sets, a line per pair'), icon: ListChecks, start: sceneTo(mappingPathOf(map.key)) }]),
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
      if (scene === ACTIONS) return { heading: word('In the actions'), list: [findAction, newAction, fromTableMaps] };
      if (scene === MAPPINGS) return { heading: word('In the option set mappings'), list: [newMapping, importMapping] };
      return { heading: word('In the plan'), list: [newAction, fromTableMaps, findAction, addDatabase, addMigPlan, newMapping, importMapping, planOption, runPlan] };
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
      // bound anew, what it is narrowed by kept (a scope is a set of names, held against whatever it is bound to); what
      // reaches the database only while it is the same database
      const paramSet = (patch) => async () => {
        const kept = Object.fromEntries(['tableScope', 'choiceScope', 'workerPerConnection', ...(patch.database === undefined ? ['connection', 'pool'] : [])].filter((key) => param[key] !== undefined).map((key) => [key, param[key]]));
        await act.call('check/plan/param/set', { id, param: { id: param.id, type: param.type, ...(param.type === 'database' ? { database: param.database } : { plan: param.plan }), ...kept, ...patch } });
        await act.reload();
      };
      return {
        heading: `${paramShown(param.id, word)} · ${param.name ?? ''}`,
        list: [
          param.type === 'database'
            ? { id: 'change', label: word('Another database…'), description: param.name, icon: Database, start: () => ({ id: 'database', label: word('Database'), search: listSearch('database'), choose: (entry) => paramSet({ database: entry.id })() }) }
            : { id: 'change', label: word('Another migration plan…'), description: param.name, icon: Workflow, start: () => ({ id: 'mig-plan', label: word('Migration plan'), search: listSearch('mig-plan'), choose: (entry) => paramSet({ plan: entry.id })() }) },
          disabledIf(param.type === 'database' ? null : word('A migration plan is reached through nothing'), { id: 'through', label: word('Reached through…'), description: param.throughName ?? '', icon: Settings,
            start: () => ({ id: 'through', label: word('Reached through, when the plan runs'),
              search: () => ({ entryList: [{ id: '', label: word('its first connection'), icon: Database }, ...act.throughListOf(param.database).map((one) => ({ id: one.id, label: one.label, icon: Database }))] }),
              choose: (entry) => paramSet(entry.id.startsWith('pool:') ? { pool: entry.id.slice(5) } : entry.id.startsWith('connection:') ? { connection: entry.id.slice(11) } : {})() }) }),
          // what it takes from outside copied into the plan, no action changed (doc/chk_impl.md#dependencies)
          disabledIf(param.binding === 'bound' ? null : word('It is bound to nothing that is there: there is nothing to copy'),
            { id: 'localize', label: word('Localize what the plan uses…'), description: param.type === 'database' ? word('Its option sets and scopes copied into the plan: its tables are the plan\'s already') : word('Its rules and mappings written into the plan'),
              icon: Copy, start: () => { act.dialogOpen('check-plan-localize', { id, param: param.id }); } }),
          ...(param.type === 'database' && param.database ? [{ id: 'page', label: word('Open the database'), icon: Database, start: pageTo(`/database/${param.database}`) }] : []),
          ...(param.type === 'mig-plan' && param.plan ? [{ id: 'page', label: word('Open the migration plan'), icon: Workflow, start: pageTo(`/mig-plan/${param.plan}`) }] : []),
          { id: 'remove', label: word('Remove it…'), description: word('A parameter something of the plan names is not removed'), icon: Trash2,
            start: () => confirmState(word, word('Remove {name}?', { name: param.id }), done(() => act.call('check/plan/param/remove', { id, param: param.id }))) },
        ],
      };
    }
    if (kind === 'choice') {
      const map = mappingList.find((one) => one.key === key);
      return map ? mappingCommandList(map) : [];
    }
    return [];
  }
  // ---- how the rows of an action are found, which are checked (graph/check-rows-scene.js): what changes that thing
  const rowsMatch = scene.match(/^\/plan\/actions\/([^/]+)\/(rows:[a-z-]+)$/);
  if (rowsMatch) {
    const action = actionList.find((one) => one.id === rowsMatch[1]);
    const labelId = Object.keys(LABEL_ROWS_KIND).find((one) => rowsSegmentOf(LABEL_ROWS_KIND[one]) === rowsMatch[2]);
    return action && labelId && rowsSegmentListOf(action).includes(rowsMatch[2]) ? actionCommandList(action, { isInScene: labelId }) : [];
  }
  // ---- a column compared (graph/check-column-scene.js): changed in the edit of its scene (the pencil, or this
  // command), or in the form of its rule; nothing is changed from here
  const columnMatch = scene.match(/^\/plan\/actions\/([^/]+)\/([^/]+)$/);
  if (columnMatch) {
    const action = actionList.find((one) => one.id === columnMatch[1]);
    const found = action && action.kind !== 'row-count' ? columnRuleOf(action, columnMatch[2]) : null;
    if (!found) return [];
    const name = found.compiled.sourceName || found.compiled.source || found.compiled.targetName || found.compiled.target;
    return { heading: name, list: [
      { id: 'column-edit', label: word('Change it here'), description: word('The edit of this scene: a click on a card changes what it stands for, a right-click says what can be done with it'), icon: Pencil, keywordList: ['edit'],
        start: ({ editor }) => { void editor.scene?.edit(); } },
      { id: 'column-form', label: word('Its form…'), description: word('How the column is compared, in the form of its rule'), icon: Settings,
        start: () => { Promise.resolve().then(() => act.dialogOpen?.('check-plan-action', { id, action: action.id, ruleKey: columnMatch[2] })); } },
      { id: 'column-up', label: word('The scene of its action'), description: actionNameOf(action), icon: ArrowUp, start: sceneTo(actionPathOf(action.id)) },
    ] };
  }
  // ---- one action
  const actionMatch = scene.match(/^\/plan\/actions\/([^/]+)$/);
  if (actionMatch) {
    const action = actionList.find((one) => one.id === actionMatch[1]);
    if (!action) return [];
    // the rules written, with what a line or a card stands for taken out
    const rulesSet = (change) => actionSet(action, (written) => ({ ...written, column: { from: 'inline', columnList: change(written.column?.columnList ?? []) } }));
    const constRemove = (column) => ({ id: 'remove', label: word('Remove the constant'), description: word('The column is held against no value any more'), icon: Trash2, start: rulesSet((ruleList) => ruleList.filter((rule) => rule.source || rule.target !== column)) });
    if (target.kind === 'line' && String(target.connection?.id ?? '').startsWith('rule:')) {
      const key = target.connection.id.slice('rule:'.length);
      if (key.startsWith('target:')) return { heading: word('Constant'), list: [constRemove(key.slice('target:'.length))] };
      const column = (action.resolved?.columnList ?? []).find((one) => one.source === key);
      return {
        heading: `${column?.sourceName || key} → ${column?.targetName || column?.target || ''}`,
        list: [{ id: 'remove', label: word('Remove the rule'), description: word('A column without a rule is not compared'), icon: Trash2, start: rulesSet((ruleList) => ruleList.filter((rule) => rule.source !== key)) }],
      };
    }
    if (target.kind === 'node' && String(target.node?.id ?? '').startsWith('const:')) return { heading: word('Constant'), list: [constRemove(target.node.id.slice('const:'.length))] };
    // a label of one of its two basic things, the operator of its key, a line of its key: what changes that
    // thing (a click on such a label opens the scene drawing it: its link)
    const nodeId = target.kind === 'node' ? target.node?.id : null;
    if (nodeId === IDENTIFY_ID || String(nodeId ?? '').startsWith('identify:') || (target.kind === 'line' && lineIsIdentify(target.connection))) return actionCommandList(action, { isInScene: IDENTIFY_ID });
    // a node or a line of the conditions of a side: what changes them
    const filterSide = String(nodeId ?? '').startsWith('filter:') ? nodeId : target.kind === 'line' && lineIsFilter(target.connection) ? target.connection.id : '';
    if (filterSide) return actionCommandList(action, { isInScene: filterSide.startsWith('filter:target') ? FILTER_TARGET_ID : FILTER_ID });
    if (nodeId === FILTER_ID || nodeId === FILTER_TARGET_ID) return actionCommandList(action, { isInScene: nodeId });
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

// the columns a search finds: every word in the name or the logical name, those equal to what is typed
// first, then those starting with it, then the others in their order
const COLUMN_PICK = 'column-pick';
// a column of the target is said likely from this likeliness up (suggest/suggest-data.js)
const COLUMN_LIKELY_MIN = 0.5;
export function columnSearch(columnList, text) {
  const query = String(text ?? '').trim().toLowerCase();
  const wordList = query.split(/\s+/).filter(Boolean);
  const rankOf = (column) => {
    const nameList = [column.name ?? '', column.logical ?? ''].map((one) => one.toLowerCase());
    return nameList.includes(query) ? 0 : nameList.some((one) => one.startsWith(query)) ? 1 : 2;
  };
  return columnList.filter((column) => wordList.every((one) => `${column.name ?? ''} ${column.logical ?? ''}`.toLowerCase().includes(one)))
    .map((column, index) => ({ column, index, rank: wordList.length ? rankOf(column) : 0 })).sort((a, b) => a.rank - b.rank || a.index - b.index).map((one) => one.column);
}

// What the scenes of a plan draw when the tables of its database parameters are narrowed by scopes
// (doc/dmt_core_scope.md#narrowing-a-view): the actions drawn (actionIdSet, view/check-data.js
// actionShownSetOf) and the option set mappings they go through. Null when nothing is narrowed
export function checkPlanShownOf(plan, actionIdSet) {
  if (!actionIdSet) return null;
  const choiceMapList = plan.choiceMapList ?? [];
  const choiceKeySet = new Set();
  for (const action of plan.actionList ?? []) {
    if (!actionIdSet.has(action.id)) continue;
    for (const column of action.resolved?.columnList ?? []) {
      const map = column.choice?.by === 'map' ? choiceMapList.find((one) => one.name === column.choice.name || one.key === column.choice.map?.key) : null;
      if (map) choiceKeySet.add(map.key);
    }
  }
  return { actionIdSet, choiceKeySet, actionTotal: (plan.actionList ?? []).length, choiceTotal: choiceMapList.length };
}

// shown: what is drawn when a scope narrows the plan (checkPlanShownOf); the numbers, the order and the
// commands stay those of the whole plan
export function checkPlanProviderBuild(plan, { word = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text), act, signature, shown = null } = {}) {
  const actionList = plan.actionList ?? [];
  const actionShownList = actionList.filter((action) => !shown || shown.actionIdSet.has(action.id));
  const choiceMapShownList = (plan.choiceMapList ?? []).filter((map) => !shown || shown.choiceKeySet.has(map.key));
  const actionLabelOf = (action) => `${actionList.indexOf(action) + 1}. ${actionNameOf(action)}`;
  const sceneByPath = new Map();
  // the columns of the target a line let go on the empty canvas may be held against: searched by their
  // names and logical names, the words typed marked in both (the create panel draws them). Opened by the
  // line alone (isHidden), with the column it comes from, the name of that column typed first
  const columnPickOf = (action) => ({
    id: COLUMN_PICK, label: word('A column of the target'), isHidden: true,
    start: ({ param }) => {
      const source = tableOf(plan, action, 'source');
      const target = tableOf(plan, action, 'target');
      const from = (source?.columnList ?? []).find((column) => column.logical === param?.column);
      if (!target || !from) return null;
      const queryInitial = from.name || from.logical;
      // the columns of the target this column most likely corresponds to (suggest/column/rank), asked once per panel
      let rankAsked = null;
      const rankOf = () => {
        rankAsked ??= (act?.call ? act.call('suggest/column/rank', { source: { plan: plan.id, param: sideOf(action, 'source').param }, sourceTable: sideOf(action, 'source').table, column: from.logical,
          target: { plan: plan.id, param: sideOf(action, 'target').param }, targetTable: sideOf(action, 'target').table, limit: 6 }).then((out) => out?.candidateList ?? []).catch(() => []) : Promise.resolve([]));
        return rankAsked;
      };
      return {
        id: COLUMN_PICK, label: word('Held against a column of {table}', { table: target.name || target.logical }), placeholder: word('A name or a logical name'),
        queryInitial,
        search: async (text) => {
          const columnBy = new Map((target.columnList ?? []).map((column) => [column.logical, column]));
          const likelyList = (await rankOf()).filter((one) => one.score >= COLUMN_LIKELY_MIN && columnBy.has(one.logical));
          const scoreBy = new Map(likelyList.map((one) => [one.logical, one.score]));
          // while the name typed first stands, the likeliest columns come first, whether they hold those words or not
          const firstList = text.trim() === queryInitial.trim() ? likelyList.map((one) => columnBy.get(one.logical)) : [];
          const columnList = [...firstList, ...columnSearch(target.columnList ?? [], text).filter((column) => !firstList.includes(column))];
          return { entryList: columnList.map((column) => ({ id: column.logical, label: column.name || column.logical,
            description: [column.logical, word(typeLabelOf(column.type)), scoreBy.has(column.logical) ? word('likely: {percent}%', { percent: Math.round(scoreBy.get(column.logical) * 100) }) : ''].filter(Boolean).join(' · ') })),
          note: text.trim() ? '' : word('Every column of {table}: type a name or a logical name', { table: target.name || target.logical }) };
        },
        choose: (entry, { editor }) => {
          const end = { nodeId: TARGET_ID, handleId: columnHandleOf(entry.id) };
          // the line of the column, when it has one already (a column has one line): moved to the column chosen
          const from = { nodeId: SOURCE_ID, handleId: columnHandleOf(param.column) };
          const lineId = param.connectionId ?? editor.store.connections.find((line) => line.source?.nodeId === from.nodeId && line.source?.handleId === from.handleId)?.id;
          let isDone = false;
          editor.change(() => { isDone = lineId ? editor.store.connectionEndpointSet(lineId, 'target', end) : Boolean(editor.store.connectionCreate(from, end)); });
          if (!isDone) throw new Error(editor.store.message || word('The line could not be drawn there.'));
        },
      };
    },
  });
  // an action edited where it is drawn: its view is the draft; Save writes it back and reads the plan again
  const actionEditOf = (action, diagram) => (act && diagram.nodes.some((node) => node.id === SOURCE_ID) ? {
    label: word('Check action'), source: diagram, isStructureFixed: true, isTitleEditable: true, fieldIsEditable: draftFieldIsEditable,
    react: (value, before) => actionDraftReact(value, before, { word, plan }),
    // a line of a column: its rule, in the card beside it (the form of the action dialog, drawn by the page)
    lineCardGet: act.ruleCard ? (connection, editor) => {
      const at = lineColumnOf(connection);
      if (!at) return null;
      const column = (tableOf(plan, action, 'source')?.columnList ?? []).find((one) => one.logical === at.column);
      return { title: column?.name || at.column, kindLabel: word('How it is compared'), width: 500, render: () => act.ruleCard({ plan, action, column: at.column, connectionId: connection.id, editor, word }) };
    } : undefined,
    // a line from a column let go on the empty canvas: the columns of the target searched there
    connectEmpty: ({ from, position, connectionId }, editor) => {
      if (from.nodeId !== SOURCE_ID) return false;
      editor.createOpen(position, { actionId: COLUMN_PICK, param: { column: String(from.handleId).slice(2), connectionId } });
      return true;
    },
    createActionList: [columnPickOf(action)],
    save: async (raw) => {
      const draft = yamlParse(raw);
      // rules taken from a table map stay the map's while none of them is changed here
      const isRuleUntouched = actionDraftRuleSignature(draft) === actionDraftRuleSignature(diagram);
      const base = !isRuleUntouched && action.column?.from === 'table-map' ? ((await act.call('check/plan/action/inline', { id: plan.id, action: action.id })).action ?? action) : action;
      await act.call('check/plan/action/set', { id: plan.id, action: action.id, data: actionDraftRead(draft, base, { word, plan, nameDefault: actionNameOf(action), isRuleUntouched }) });
      await act.reload();
    },
  } : undefined);
  // a column compared, edited where it is drawn (graph/check-column-edit.js): the draft holds the rule as written
  // (the label of the way), the scene drawn again from it at every change; a card opens beside it the fields of
  // the form of a rule for what it stands for, drawn by the page (act.columnCard); a right-click, what can be
  // done with it. Save writes the action with that rule (into the plan's changes not saved)
  const COLUMN_PART_TITLE = { way: 'How it is compared', column: 'Column', step: 'Step', choice: 'Option set mapping', record: 'The records referred to', reason: 'Why it is not compared' };
  const columnEditOf = (action, segment, built) => (act?.columnCard ? {
    label: word('Column compared'), source: built.diagram, isStructureFixed: true, fieldIsEditable: () => false,
    nodeDataIsEditable: (node, keyPath) => node.id === COLUMN_WAY_ID && keyPath[0] === 'rule',
    react: (value, before) => columnDraftReact(value, before, { plan, action, segment, word, mappingPathOf }),
    nodeCardGet: (node, editor) => {
      const rule = columnDraftRuleOf(editor);
      const part = columnPartOf(rule, node.id);
      if (!part) return null;
      const step = part.kind === 'step' ? ruleStepListOf(rule, part.side, part.leaf)[part.index] : null;
      const title = step ? stepListText([step], word) : part.kind === 'column' ? node.data?.title ?? word('Column') : word(COLUMN_PART_TITLE[part.kind]);
      return { title, kindLabel: built.label, width: 560, render: () => act.columnCard({ plan, action, segment, nodeId: node.id, part, editor, word }) };
    },
    // a line of the drawing says what the rule does: its card is the way of comparing
    lineCardGet: (connection, editor) => ({ title: word('How it is compared'), kindLabel: built.label, width: 560,
      render: () => act.columnCard({ plan, action, segment, nodeId: COLUMN_WAY_ID, part: { kind: 'way' }, editor, word }) }),
    // a line let go on the empty canvas makes nothing: the lines are what the rule draws
    connectEmpty: () => true,
    createActionList: columnCommandListOf({ plan, action, segment, word, act, actionPath: actionPathOf(action.id),
      icon: { add: Plus, remove: Trash2, up: ArrowUp, down: ArrowDown, import: Copy, map: ListChecks, check: Check, rename: Pencil, step: Workflow } }),
    createWordsGet: (target, editor) => columnPanelWordsOf(target, editor, { plan, action, word }),
    save: async (raw) => {
      const ruleDrafted = columnRuleOfDraft(yamlParse(raw));
      // nothing of the rule changed (changed and taken back): nothing to write
      if (!ruleDrafted || ruleIsSame(ruleDrafted, built.written)) { await act.reload(); return; }
      const problem = columnRuleProblem(ruleDrafted);
      if (problem) throw new Error(word(problem));
      // a mapping of a migration plan taken in: the plan's own copy first, the rule through it
      const rule = await columnRuleImport(ruleDrafted, { planId: plan.id, call: act.call });
      // rules taken from a table map are written into the action first
      const base = action.column?.from === 'table-map' ? ((await act.call('check/plan/action/inline', { id: plan.id, action: action.id })).action ?? action) : action;
      await act.call('check/plan/action/set', { id: plan.id, action: action.id, data: columnDraftRead(base, segment, rule) });
      await act.reload();
    },
  } : undefined);
  const mappingEditOf = (map, diagram) => (act ? {
    label: word('Option set mapping'), source: diagram, isStructureFixed: true, isTitleEditable: true, fieldIsEditable: draftFieldIsEditable,
    react: (value, before) => mappingDraftReact(value, before),
    save: async (raw) => {
      await act.call('check/plan/choice/set', { id: plan.id, key: map.key, map: mappingDraftRead(yamlParse(raw), map, { word, valueByRow: mappingValueByRow(plan, map) }) });
      await act.reload();
    },
  } : undefined);
  const sceneOf = (path) => {
    if (sceneByPath.has(path)) return sceneByPath.get(path);
    let scene = null;
    if (path === CHECK_PLAN_SCENE_ROOT) {
      scene = { path, label: plan.name, viewDefault: 'board', viewList: [
        { id: 'board', label: word('Everything'), description: word('Its parameters, its actions in order, its option set mappings'), diagram: boardBuild(plan, { word, shown, isReadOnly: !act }) },
        { id: 'tables', label: word('By table'), description: word('The tables read from at the left, those looked into at the right, a line per action'), diagram: tablesBuild(plan, { word, shown }) },
      ] };
    }
    if (path === ACTIONS) scene = { path, label: word('Check actions'), description: word('In the order they run'), diagram: actionsOrderBuild(plan, { word, shown }) };
    if (path === MAPPINGS) scene = { path, label: word('Option set mappings'), diagram: mappingsBuild(plan, { word, shown }) };
    const actionMatch = path.match(/^\/plan\/actions\/([^/]+)$/);
    const action = actionMatch ? actionList.find((one) => one.id === actionMatch[1]) : null;
    if (action) {
      // the title is the name alone (typed where it stands); its place in the order is said by the path
      const diagram = actionSceneBuild(plan, action, { word });
      const edit = actionEditOf(action, diagram);
      scene = { path, label: actionLabelOf(action), title: actionNameOf(action), diagram, edit };
      if (action.kind !== 'row-count') {
        // what is not compared: no line (the first view), or a line to 廃棄 (the second), each edited as it is drawn
        const diagramAbandon = actionSceneBuild(plan, action, { word, isAbandonShown: true });
        scene.viewDefault = 'compared';
        scene.viewList = [
          { id: 'compared', label: word('Compared'), description: word('The columns compared, each with a line to the column it is held against'), diagram, edit },
          { id: 'abandon', label: word('And what is not'), description: word('Also the columns not compared, each with a line to 廃棄'), diagram: diagramAbandon, edit: actionEditOf(action, diagramAbandon) },
        ];
      }
    }
    // under an action, read only: how a row finds its row and which rows are checked (graph/check-rows-scene.js),
    // a column compared (graph/check-column-scene.js)
    const underMatch = path.match(/^\/plan\/actions\/([^/]+)\/([^/]+)$/);
    const underAction = underMatch ? actionList.find((one) => one.id === underMatch[1]) : null;
    if (underAction) {
      const rowsBuilt = rowsSceneBuild(plan, underAction, underMatch[2], { word });
      const columnBuilt = rowsBuilt || underAction.kind === 'row-count' ? null : columnSceneBuild(plan, underAction, underMatch[2], { word, mappingPathOf });
      const built = rowsBuilt ?? columnBuilt;
      if (built) scene = { path, label: built.label, title: built.title, diagram: built.diagram, ...(columnBuilt ? { edit: columnEditOf(underAction, underMatch[2], columnBuilt) } : {}) };
    }
    const mappingMatch = path.match(/^\/plan\/mappings\/([^/]+)$/);
    const map = mappingMatch ? (plan.choiceMapList ?? []).find((one) => one.key === mappingMatch[1]) : null;
    if (map) {
      const diagram = mappingSceneBuild(plan, map, { word });
      scene = { path, label: map.name || map.key, diagram, edit: mappingEditOf(map, diagram) };
    }
    sceneByPath.set(path, scene);
    return scene;
  };
  // under an action: how its rows are found and which are checked, then its columns compared, each a scene
  const columnChildListOf = (path) => {
    const action = actionList.find((one) => actionPathOf(one.id) === path);
    if (!action) return [];
    const rowsList = rowsSegmentListOf(action).map((segment) => ({ path: `${path}/${segment}`, label: sceneOf(`${path}/${segment}`)?.label ?? segment }));
    if (action.kind === 'row-count') return rowsList;
    return [...rowsList, ...columnRuleListOf(action).map((rule) => ({ path: columnPathOf(action.id, columnSegmentOf(rule)), label: sceneOf(columnPathOf(action.id, columnSegmentOf(rule)))?.label ?? columnSegmentOf(rule),
      description: compareShortOf(rule, word) || word('not compared') }))];
  };
  return {
    signature,
    root: CHECK_PLAN_SCENE_ROOT,
    title: plan.name,
    labelGet: (path) => sceneOf(path)?.label ?? path,
    childListGet: (path) => (path === CHECK_PLAN_SCENE_ROOT ? [{ path: ACTIONS, label: word('Check actions'), description: word('In the order they run') }, { path: MAPPINGS, label: word('Option set mappings') }]
      : path === ACTIONS ? actionShownList.map((action) => ({ path: actionPathOf(action.id), label: actionLabelOf(action), description: word('an action') }))
        : path === MAPPINGS ? choiceMapShownList.map((map) => ({ path: mappingPathOf(map.key), label: map.name || map.key, description: word('an option set mapping') }))
          : columnChildListOf(path)),
    sceneGet: (path) => sceneOf(path),
    // a link the provider answers: a page of the app (nothing of the plan opens a form)
    linkOpen: (link) => {
      if (!act || !String(link).startsWith('go:')) return false;
      act.go(String(link).slice(3));
      return true;
    },
    commandListGet: (path, target) => (act ? checkPlanCommandListGet(plan, { word, act, shown }, path, target) : []),
  };
}

// what the scenes of a plan are drawn anew for (the signature of its provider): its items as saved and
// not saved, what its parameters read, its actions, what the scenes say by name or state (a plan, a
// parameter, an action, a mapping or an execution renamed writes no version), the language
export function checkPlanSceneSignatureOf(plan, languageCode = '') {
  const nameList = [plan.name, (plan.paramList ?? []).map((one) => [one.id, one.name, one.throughName, one.isMissing]), (plan.actionList ?? []).map((one) => [one.resolved?.name, one.name, one.isDisabled]),
    (plan.choiceMapList ?? []).map((one) => one.name), (plan.execList ?? []).map((one) => [one.id, one.name, one.state])];
  return `${plan.id}:${JSON.stringify(plan.versionByKey)}:${JSON.stringify((plan.paramList ?? []).map((one) => [one.reading?.hash, one.concern?.tableCount, one.concern?.choiceCount]))}:${JSON.stringify((plan.actionList ?? []).map((one) => one.id))}:${JSON.stringify(nameList)}:${languageCode}`;
}

// a scene under an action shown alone, with no card leading out of it (the scene of an option set mapping
// from its card in the scene of a column: not a scene of the action's own)
function sceneInsideOf(scene, root) {
  if (!scene?.diagram) return scene;
  const isOutside = (link) => typeof link === 'string' && link.startsWith('/') && link !== root && !link.startsWith(`${root}/`);
  if (!scene.diagram.nodes.some((node) => isOutside(node.link))) return scene;
  const linkless = ({ link, ...node }) => node; // eslint-disable-line no-unused-vars
  return { ...scene, diagram: { ...scene.diagram, nodes: scene.diagram.nodes.map((node) => (isOutside(node.link) ? linkless(node) : node)) } };
}

// the commands of an action's scene that go to another scene: left out where its scene is shown alone
const SCENE_LEAVING_COMMAND_SET = new Set(['action-find', 'open']);

// One action's scene alone (the dialog of an action, view/CheckPlanDialog.jsx: its visual mode): the
// provider of the plan narrowed to that scene, so nothing there leads to another action. It is the root:
// no path above it; under it, its columns compared (a line's label leads there, and Up back); of its
// commands those going to another scene are left out (an action found by its name); what its edits and
// commands do is the provider's (act). Null when the plan has no such action
export function actionProviderOf(provider, actionId) {
  const root = actionPathOf(actionId);
  if (!provider?.sceneGet(root)) return null;
  const narrow = (answer) => {
    if (Array.isArray(answer)) return answer.filter((one) => !SCENE_LEAVING_COMMAND_SET.has(one.id));
    if (answer && Array.isArray(answer.list)) return { ...answer, list: answer.list.filter((one) => !SCENE_LEAVING_COMMAND_SET.has(one.id)) };
    return answer;
  };
  return {
    ...provider,
    signature: `${provider.signature}:alone:${actionId}`,
    root,
    title: provider.sceneGet(root)?.title ?? provider.labelGet(root),
    labelGet: (path) => provider.labelGet(path),
    childListGet: (path) => (path === root ? provider.childListGet(path) : []),
    sceneGet: (path) => (path === root ? provider.sceneGet(path) : path.startsWith(`${root}/`) ? sceneInsideOf(provider.sceneGet(path), root) : null),
    commandListGet: (path, target) => (path === root || path.startsWith(`${root}/`) ? narrow(provider.commandListGet(path, target)) : []),
  };
}

