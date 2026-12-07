// The scenes of how a migration plan runs (doc/dmt_core_mig_plan.md#how-it-runs): what it compiles to
// (the compiled of mig-plan/get, of the plan an execution froze), and of an execution of it (the same,
// coloured by the state of each action: doc/dmt_core_mig_exec.md#in-the-app): the data the flexible switch
// of the card diagram framework draws. Nothing here draws, and nothing reads the store. Every function
// takes what the plan compiles to (a compiled: { groupList, actionList, operatorList, table, tableList }),
// with name and hash when its scenes are titled and cached.
//
//   /plan                       the groups of actions, laid out by their dependencies, top to bottom (the
//                               layer arranger of the framework); a group of batches is a heatmap card, a
//                               cell per action; another group a note of what its actions are (and, of an
//                               execution, how many are in each state)
//   /plan/{group}               the actions of a group, a card each (a heatmap when they are very many)
//   /plan/{group}/{action}      the action and the chain of its operator nodes: read → convert → write,
//                               the columns of the convert with their steps, maps and lookups
//
// planScenesBuild(plan, { actionById?, registry?, title? }) answers the provider; actionById (of
// mig-exec/get) colours it. The rest is exported for the pages and the tests.
//
// A view of a plan may be narrowed by a table scope of each side (migPlanScoped,
// doc/dmt_core_scope.md#narrowing-a-view): the groups and actions of the tables of the scopes, the
// actions of no table (the preflight of a connection) kept; a group they wait for that is out of the
// scopes stands as a card saying so, so what a kept group waits for is never hidden.
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerLayers } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeLayers.js';
import { cardMatrixWidthGet } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CardMatrixData.js';
import { t } from '../i18n.js';

export const PLAN_ROOT = '/plan';
// the kinds of groups whose actions are batches of one table: drawn as heatmaps
export const BATCH_GROUP_KIND_SET = new Set(['migrate', 'associate', 'fixup']);
const GROUP_TONE = { preflight: 'slate', manual: 'violet', idmap: 'teal', migrate: 'blue', associate: 'teal', fixup: 'violet', post: 'green' };
const DEFAULTS = { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'arrowClosed', style: { stroke: '#94a3b8', strokeWidth: 1.25 } } };
const CELL_PER_ROW = 16;
const CARD_PER_ROW = 4;
const CARD_WIDTH = 230;
const ACTION_CARD_MAX = 48;
const MATRIX_WIDTH_MIN = 260;

// the state of an action as an execution says it, for a colour and a word: what the engine says
// (pending, running, paused, done, failed), a done one with records failed or in conflict apart
export const ACTION_STATE_LIST = [
  { id: 'pending', label: 'waiting', tone: 'slate', look: 'outline' },
  { id: 'running', label: 'going', tone: 'blue', look: 'pulse' },
  { id: 'paused', label: 'paused in the middle', tone: 'violet', look: 'stripe' },
  { id: 'done', label: 'done', tone: 'green', look: 'fill' },
  { id: 'partial', label: 'done, with records failed or in conflict', tone: 'amber', look: 'stripe' },
  { id: 'failed', label: 'failed', tone: 'red', look: 'fill' },
];
const STATE_BY_ID = Object.fromEntries(ACTION_STATE_LIST.map((one) => [one.id, one]));

// a batch is partial by its records; a count of records, when the records do not all have an outcome
export function actionStateOf(info, action) {
  if (!info) return null;
  if (info.status === 'done') {
    if (action && !String(action.kind).startsWith('batch-')) return info.result?.isBalanced === false ? 'partial' : 'done';
    const count = info.count || {};
    return Number(count.failed || 0) + Number(count.conflict || 0) > 0 ? 'partial' : 'done';
  }
  return STATE_BY_ID[info.status] ? info.status : 'pending';
}

export const actionStateToneOf = (state) => STATE_BY_ID[state]?.tone;

// the counts of an action in a few words: 120 created · 3 failed
export function actionCountText(count) {
  if (!count) return '';
  const word = { created: '{count} created', same: '{count} the same', conflict: '{count} in conflict', failed: '{count} failed' };
  return Object.keys(word).filter((key) => Number(count[key] || 0) > 0).map((key) => t(word[key], { count: count[key] })).join(' · ');
}

const isBatchGroup = (group) => BATCH_GROUP_KIND_SET.has(group.kind);

// the words of a group, an action, an operator node, in the language of the app: made here from what
// they are (the backend words them in English), the label of the backend for what a person wrote
const tableNameOf = (plan, key, side = 'source') => plan.table?.[key]?.[side]?.name || plan.table?.[key]?.[side]?.logical || key || '';
export function groupLabelOf(plan, group) {
  const target = tableNameOf(plan, group.table, 'target');
  switch (group.kind) {
    case 'preflight': return t('Preflight');
    case 'manual': return group.id === 'manual-after' ? t('After the migration') : t('Before the migration');
    case 'idmap': return t('Rows found by key');
    case 'migrate': return t('Migrate {table}', { table: target });
    case 'associate': return t('Associate {table}', { table: target });
    case 'fixup': return t('Fix up {table}', { table: target });
    case 'post': return t('Counts after');
    default: return group.label;
  }
}

export function actionLabelOf(plan, action) {
  const param = action.param || {};
  const isSource = param.side === 'source';
  switch (action.kind) {
    case 'preflight-connection': return isSource ? t('The source answers') : t('The target answers');
    case 'preflight-account': return isSource ? t('The accounts of the source answer') : t('The accounts of the target answer');
    case 'preflight-table': return isSource ? t('The tables of the source are as the plan says') : t('The tables of the target are as the plan says');
    case 'preflight-target': return t('What {table} holds already', { table: tableNameOf(plan, param.table, 'target') });
    case 'idmap-build': return t('Find the rows of {table} by key', { table: tableNameOf(plan, param.table, 'target') });
    case 'batch-migrate': case 'batch-associate': case 'batch-fixup':
      return t('{table}, range {index} of {count}', { table: tableNameOf(plan, param.table), index: (param.range?.index ?? 0) + 1, count: param.range?.count ?? 1 });
    case 'count-compare': return t('Every record of {table} accounted for', { table: tableNameOf(plan, param.table) });
    default: return action.label;
  }
}

export function operatorLabelOf(plan, operator) {
  const name = operator.table?.name || operator.table?.logical || '';
  switch (operator.kind) {
    case 'read': return t('Read {table}', { table: name });
    case 'convert': return t('Convert {source} → {target}', { source: tableNameOf(plan, operator.from), target: tableNameOf(plan, operator.from, 'target') });
    case 'write': return t('Write {table}', { table: name });
    case 'idmap': return t('Find {table} by key', { table: name });
    case 'associate': return t('Associate {table}', { table: name });
    default: return operator.label;
  }
}

// the kind of an action in a word
export const ACTION_KIND_LABEL = {
  'preflight-connection': 'connection preflight', 'preflight-account': 'account preflight', 'preflight-table': 'table preflight', 'preflight-target': 'target count',
  manual: 'done by hand', 'idmap-build': 'id map', 'batch-migrate': 'batch', 'batch-associate': 'associations', 'batch-fixup': 'fix-up batch', 'count-compare': 'record count',
};
export const groupPathOf = (groupId, root = PLAN_ROOT) => `${root}/${groupId}`;
export const actionPathOf = (action, root = PLAN_ROOT) => `${root}/${action.group}/${action.id}`;

// the dependencies of the groups, as groups: a dependency on an action is one on its group; what one
// reaches through another is left out (the transitive reduction), so the scene says only what decides
export function groupDependencyList(plan) {
  const groupOfAction = new Map((plan.actionList || []).map((action) => [action.id, action.group]));
  const groupIdSet = new Set((plan.groupList || []).map((group) => group.id));
  const direct = new Map();
  for (const group of plan.groupList || []) {
    const set = new Set();
    const add = (dep) => {
      const id = groupIdSet.has(dep) ? dep : groupOfAction.get(dep);
      if (id && id !== group.id) set.add(id);
    };
    for (const dep of group.dependsOn || []) add(dep);
    for (const actionId of group.actionIdList || []) {
      const action = (plan.actionList || []).find((one) => one.id === actionId);
      for (const dep of action?.dependsOn || []) add(dep);
    }
    direct.set(group.id, set);
  }
  const reach = (from, to, skip) => {
    const todo = [...(direct.get(from) || [])].filter((one) => !(from === skip[0] && one === skip[1]));
    const seen = new Set();
    while (todo.length) {
      const one = todo.pop();
      if (one === to) return true;
      if (seen.has(one)) continue;
      seen.add(one);
      todo.push(...(direct.get(one) || []));
    }
    return false;
  };
  const out = [];
  for (const [group, set] of direct) {
    for (const dep of set) if (!reach(group, dep, [group, dep])) out.push({ from: dep, to: group });
  }
  return out;
}

const handleIn = { id: 'in', direction: 'in', anchor: { side: 'top' } };
const handleOut = { id: 'out', direction: 'out', anchor: { side: 'bottom' } };

// a group of batches as a heatmap: a cell per action, rows of 16; the head of a row opens the group
export function groupMatrixBuild(plan, group, actionById, stateById, root) {
  const actionIdList = group.actionIdList || [];
  const rowCount = Math.max(1, Math.ceil(actionIdList.length / CELL_PER_ROW));
  const columnCount = Math.min(CELL_PER_ROW, Math.max(1, actionIdList.length));
  const link = groupPathOf(group.id, root);
  const rowList = Array.from({ length: rowCount }, (_, index) => ({ id: `r${index}`, label: rowCount === 1 ? t('Ranges') : `${index * CELL_PER_ROW + 1}–${Math.min(actionIdList.length, (index + 1) * CELL_PER_ROW)}`, link }));
  const columnList = Array.from({ length: columnCount }, (_, index) => ({ id: `c${index}`, label: String(index + 1) }));
  const cellList = actionIdList.map((actionId, index) => {
    const action = actionById.get(actionId);
    const info = stateById?.[actionId];
    const state = actionStateOf(info, action);
    const problem = Number(info?.count?.failed || 0) + Number(info?.count?.conflict || 0);
    return {
      row: `r${Math.floor(index / CELL_PER_ROW)}`, column: `c${index % CELL_PER_ROW}`,
      title: [action ? actionLabelOf(plan, action) : actionId, state ? t(STATE_BY_ID[state].label) : '', actionCountText(info?.count)].filter(Boolean).join(' · '),
      link: action ? actionPathOf(action, root) : undefined,
      ...(state ? { tone: actionStateToneOf(state) } : {}),
      ...(problem > 0 ? { mark: String(problem) } : {}),
    };
  });
  return {
    title: groupLabelOf(plan, group), subtitle: t('{count} actions', { count: actionIdList.length }), tone: GROUP_TONE[group.kind] || 'blue',
    // never narrower than its title needs: a table of few ranges gets a wider head
    rowList, columnList, cellList, rowHeadWidth: Math.max(rowCount === 1 ? 70 : 64, MATRIX_WIDTH_MIN - columnCount * 22), cellSize: 22, columnHeadDirection: 'horizontal',
  };
}

// the state of a group of an execution: the most telling state of its actions
const STATE_RANK = ['failed', 'running', 'paused', 'partial', 'pending', 'done'];
export function groupStateOf(group, stateById) {
  if (!stateById) return null;
  const actionById = new Map((group.actionList || []).map((action) => [action.id, action]));
  const stateList = (group.actionIdList || []).map((id) => actionStateOf(stateById[id], actionById.get(id)) ?? 'pending');
  if (stateList.length > 0 && stateList.every((state) => state === 'done')) return 'done';
  if (stateList.length > 0 && stateList.every((state) => state === 'done' || state === 'partial')) return 'partial';
  if (stateList.every((state) => state === 'pending')) return 'pending';
  return STATE_RANK.find((state) => state !== 'done' && state !== 'pending' && stateList.includes(state)) ?? 'running';
}

// a number as a table of counts shows it
const countShown = (value) => Number(value ?? 0).toLocaleString('en-US');

// What the actions of a group did so far, the second line of its row (BlockMap: group.statusPartList), a part
// in a tone where its colour says something:
//   a group migrating records   {records} ({created or the same} / {in conflict or failed}) · {done} / {count} actions
//                               the first in green, the second in red
//   any other group             {done} / {count} actions, then how many failed, in red
export function groupStatusPartList(plan, group, actionById) {
  const actionList = (group.actionIdList || []).map((actionId) => (plan.actionList || []).find((one) => one.id === actionId)).filter(Boolean);
  const stateList = actionList.map((action) => actionStateOf(actionById?.[action.id], action) ?? 'pending');
  const done = stateList.filter((state) => state === 'done' || state === 'partial').length;
  const failed = stateList.filter((state) => state === 'failed').length;
  const actionPart = { text: t('{done} / {total} actions', { done: countShown(done), total: countShown(actionList.length) }), title: t('Actions done, of those of the group') };
  if (BATCH_GROUP_KIND_SET.has(group.kind)) {
    const sum = (keyList) => actionList.reduce((total, action) => total + keyList.reduce((part, key) => part + Number(actionById?.[action.id]?.count?.[key] || 0), 0), 0);
    const good = sum(['created', 'same']);
    const bad = sum(['conflict', 'failed']);
    if (good + bad === 0) return [actionPart];
    return [{ text: countShown(good + bad), title: t('Records done so far') }, { text: ' (' }, { text: countShown(good), tone: good ? 'green' : undefined, title: t('Created in the target, or the same there already') }, { text: ' / ' },
      { text: countShown(bad), tone: bad ? 'red' : undefined, title: t('In conflict, or failed') }, { text: ') · ' }, actionPart];
  }
  return failed ? [actionPart, { text: ' · ' }, { text: t('{count} failed', { count: countShown(failed) }), tone: 'red' }] : [actionPart];
}

// a group of a few actions as a note: what its actions are, and, of an execution, how many are in each state
function groupNoteBuild(plan, group, actionById, stateById) {
  const actionList = (group.actionIdList || []).map((id) => actionById.get(id)).filter(Boolean);
  let text;
  if (actionList.length === 1) text = actionLabelOf(plan, actionList[0]);
  else {
    const byKind = new Map();
    for (const action of actionList) byKind.set(action.kind, (byKind.get(action.kind) ?? 0) + 1);
    text = [...byKind].map(([kind, count]) => `${t(ACTION_KIND_LABEL[kind] ?? kind)} ×${count}`).join(' · ');
  }
  const state = groupStateOf({ ...group, actionList }, stateById);
  if (state) {
    const count = new Map();
    for (const action of actionList) {
      const one = actionStateOf(stateById[action.id], action) ?? 'pending';
      count.set(one, (count.get(one) ?? 0) + 1);
    }
    text = `${text} — ${ACTION_STATE_LIST.filter((one) => count.get(one.id)).map((one) => `${t(one.label)} ${count.get(one.id)}`).join(' · ')}`;
  }
  return { title: groupLabelOf(plan, group), text, tone: state ? actionStateToneOf(state) : (GROUP_TONE[group.kind] || 'slate') };
}

// A plan narrowed by a table scope of each side (doc/dmt_core_scope.md#narrowing-a-view). selected:
// { source, target }, each a Set of logical names of that side's database, or null. A table of the
// plan (plan.table[key]) is kept when its source table is of the source scope and its target table
// of the target scope (a side without a scope keeps every one). Answers { plan, count: { table:
// { shown, total } } }:
//   - an action naming a table (param.table) is kept with its table; one naming none is kept
//   - a group of one table (group.table) is kept with its table; a group of several keeps the
//     actions kept, and goes when none is left
//   - a group that a kept group of one table, or a kept action of one table, waits for and that is not
//     kept stands as an outside group (isOutside: no actions, waiting for nothing), and the kept group
//     waits for it, so its line is drawn. What a group of no table waits for in general (the counts
//     after the migration wait for every table) makes no outside group: it goes with the tables
export function migPlanScoped(plan, selected = {}) {
  const tableKeyList = Object.keys(plan.table || {});
  const sourceSet = selected.source ?? null;
  const targetSet = selected.target ?? null;
  if (!sourceSet && !targetSet) return { plan, count: { table: { shown: tableKeyList.length, total: tableKeyList.length } } };
  const isTableKept = (key) => {
    const table = plan.table?.[key];
    if (!table) return false;
    return (!sourceSet || sourceSet.has(table.source?.logical)) && (!targetSet || (Boolean(table.target?.logical) && targetSet.has(table.target.logical)));
  };
  const keptTableSet = new Set(tableKeyList.filter(isTableKept));
  const isActionKept = (action) => !action.param?.table || keptTableSet.has(action.param.table);
  const actionKeptList = (plan.actionList || []).filter(isActionKept);
  const actionKeptSet = new Set(actionKeptList.map((action) => action.id));
  const groupOfAction = new Map((plan.actionList || []).map((action) => [action.id, action.group]));
  const groupById = new Map((plan.groupList || []).map((group) => [group.id, group]));
  const groupKeptList = [];
  for (const group of plan.groupList || []) {
    if (group.table) { if (keptTableSet.has(group.table)) groupKeptList.push({ ...group, actionIdList: (group.actionIdList || []).filter((id) => actionKeptSet.has(id)) }); continue; }
    const actionIdList = (group.actionIdList || []).filter((id) => actionKeptSet.has(id));
    if (actionIdList.length) groupKeptList.push({ ...group, actionIdList });
  }
  const keptGroupSet = new Set(groupKeptList.map((group) => group.id));
  // what a kept group waits for (its own dependencies and those of its actions), as groups
  const outsideSet = new Set();
  const actionById = new Map((plan.actionList || []).map((action) => [action.id, action]));
  const withWait = groupKeptList.map((group) => {
    const actionList = (group.actionIdList || []).map((id) => actionById.get(id)).filter(Boolean);
    const waitList = group.table ? [...(group.dependsOn || []), ...actionList.flatMap((action) => action.dependsOn || [])]
      : actionList.filter((action) => action.param?.table).flatMap((action) => action.dependsOn || []);
    const outsideList = [];
    for (const dep of waitList) {
      const depGroup = groupById.has(dep) ? dep : groupOfAction.get(dep);
      if (!depGroup || depGroup === group.id || keptGroupSet.has(depGroup)) continue;
      outsideSet.add(depGroup);
      outsideList.push(depGroup);
    }
    return outsideList.length ? { ...group, dependsOn: [...new Set([...(group.dependsOn || []), ...outsideList])] } : group;
  });
  const outsideList = [...outsideSet].map((id) => ({ ...groupById.get(id), actionIdList: [], dependsOn: [], isOutside: true }));
  return {
    plan: { ...plan, groupList: [...withWait, ...outsideList], actionList: actionKeptList, tableList: (plan.tableList || []).filter((one) => keptTableSet.has(one.key)) },
    count: { table: { shown: keptTableSet.size, total: tableKeyList.length } },
  };
}

// the root scene: the groups by their dependencies
export function planRootDiagramBuild(plan, { actionById: stateById, registry, root = PLAN_ROOT } = {}) {
  const actionById = new Map((plan.actionList || []).map((action) => [action.id, action]));
  const nodes = (plan.groupList || []).map((group) => {
    // a group waited for and out of the scopes: a card saying so, opening nothing
    if (group.isOutside) {
      return { id: `group:${group.id}`, renderer: { type: 'card-note' }, position: { x: 0, y: 0 }, size: { width: 240, height: 'auto' },
        data: { title: groupLabelOf(plan, group), text: t('outside the scope: waited for'), tone: 'slate' }, handles: [handleIn, handleOut] };
    }
    if (isBatchGroup(group)) {
      const data = groupMatrixBuild(plan, group, actionById, stateById, root);
      return { id: `group:${group.id}`, renderer: { type: 'card-matrix' }, position: { x: 0, y: 0 }, size: { width: cardMatrixWidthGet(data), height: 'auto' }, data, handles: [handleIn, handleOut] };
    }
    return { id: `group:${group.id}`, renderer: { type: 'card-note' }, link: groupPathOf(group.id, root), position: { x: 0, y: 0 }, size: { width: 280, height: 'auto' },
      data: groupNoteBuild(plan, group, actionById, stateById), handles: [handleIn, handleOut] };
  });
  const connections = groupDependencyList(plan).map(({ from, to }) => ({
    id: `after:${from}:${to}`, source: { nodeId: `group:${from}`, handleId: 'out' }, target: { nodeId: `group:${to}`, handleId: 'in' },
  }));
  const diagram = { defaults: DEFAULTS, nodes, connections };
  if (nodes.length === 0) return diagram;
  return diagramArrangeApply(diagram, diagramArrangerLayers, { origin: { x: 0, y: 0 }, registry }).diagram;
}

// a card of one action: what it is, its state and counts; it opens its scene
function actionCardBuild(plan, action, info, position, root) {
  const state = actionStateOf(info, action);
  const textList = [t(ACTION_KIND_LABEL[action.kind] ?? action.kind)];
  if (state) textList.push(t(STATE_BY_ID[state].label));
  const count = actionCountText(info?.count);
  if (count) textList.push(count);
  if (info?.error) textList.push(String(info.error).slice(0, 160));
  return { id: `action:${action.id}`, renderer: { type: 'card-note' }, link: actionPathOf(action, root), position, size: { width: CARD_WIDTH, height: 'auto' },
    data: { title: actionLabelOf(plan, action), text: textList.join(' · '), tone: state ? actionStateToneOf(state) : (GROUP_TONE[action.kind] || 'slate') }, handles: [] };
}

// the scene of a group: its actions, a card each, in rows; very many, a larger heatmap
export function planGroupDiagramBuild(plan, groupId, { actionById: stateById, root = PLAN_ROOT } = {}) {
  const group = (plan.groupList || []).find((one) => one.id === groupId);
  if (!group) return null;
  const actionById = new Map((plan.actionList || []).map((action) => [action.id, action]));
  const actionList = (group.actionIdList || []).map((id) => actionById.get(id)).filter(Boolean);
  if (actionList.length > ACTION_CARD_MAX) {
    const data = { ...groupMatrixBuild(plan, group, actionById, stateById, root), cellSize: 30 };
    return { defaults: DEFAULTS, nodes: [{ id: `group:${group.id}`, renderer: { type: 'card-matrix' }, position: { x: 0, y: 0 }, size: { width: cardMatrixWidthGet(data), height: 'auto' }, data, handles: [] }], connections: [] };
  }
  const nodes = actionList.map((action, index) => actionCardBuild(plan, action, stateById?.[action.id], { x: (index % CARD_PER_ROW) * (CARD_WIDTH + 40), y: Math.floor(index / CARD_PER_ROW) * 150 }, root));
  return { defaults: DEFAULTS, nodes, connections: [] };
}

// the rows of the table card of an operator node
function operatorRowList(operator) {
  const pair = (name, value) => ({ id: `${name}`, name: t(name), value: value === undefined || value === null ? '' : String(value) });
  if (operator.kind === 'read') {
    return [pair('Table', operator.table?.logical), pair('Entity set', operator.table?.entitySet), pair('Primary id', operator.table?.primaryId),
      ...(operator.columnList || []).map((column, index) => ({ id: `c${index}`, name: index === 0 ? t('Columns read') : '', value: column }))];
  }
  if (operator.kind === 'convert') {
    return (operator.columnList || []).map((column, index) => ({ id: `c${index}`, name: column.source || '—', value: `→ ${column.target}${column.phase === 'fixup' ? ` (${t('fixup')})` : ''}`, step: stepText(column) }));
  }
  if (operator.kind === 'write') {
    return [pair('Table', operator.table?.logical), pair('Entity set', operator.table?.entitySet), pair('Write', operator.mode === 'create-by-key' ? t('create, found by key') : t('create with the id of the source')),
      pair('Compared', t('{count} columns', { count: (operator.compareColumnList || []).length })),
      pair('Found there', t('the same: nothing; another value: a conflict, never overwritten'))];
  }
  if (operator.kind === 'idmap') {
    return [pair('Table', operator.table?.logical), ...(operator.matchColumnList || []).map((match, index) => ({ id: `m${index}`, name: index === 0 ? t('Found by') : '', value: `${match.source} → ${match.target}${(match.stepList || []).length ? ` (${match.stepList.map((one) => one.op).join(' → ')})` : ''}` }))];
  }
  if (operator.kind === 'associate') {
    const rel = operator.relationship || {};
    return [pair('Relationship', rel.schema), pair('From table', rel.table1?.logical), pair('To table', rel.table2?.logical), pair('Navigation', rel.navigation1)];
  }
  return [pair('Does', operator.label)];
}

// what a column goes through, in words: its steps, the map of its option set, its lookup
export function stepText(column) {
  const part = (column.stepList || []).map((step) => {
    if (step.op === 'map') return t('map {count} values', { count: Object.keys(step.map || {}).length });
    if (step.op === 'const') return `= ${step.value}`;
    return step.name ? `${step.op} (${step.name})` : step.op;
  });
  if (column.lookup) part.push(t('lookup {table} by {strategy}', { table: column.lookup.table, strategy: t(column.lookup.strategy === 'idmap' ? 'its id map' : 'the same id') }));
  return part.join(' → ');
}

// the scene of an action: its card, then the chain of its operator nodes, left to right
export function planActionDiagramBuild(plan, actionId, { actionById: stateById, root = PLAN_ROOT } = {}) {
  const action = (plan.actionList || []).find((one) => one.id === actionId);
  if (!action) return null;
  const operatorById = new Map((plan.operatorList || []).map((operator) => [operator.id, operator]));
  const nodes = [actionCardBuild(plan, action, stateById?.[action.id], { x: 0, y: 0 }, root)];
  nodes[0] = { ...nodes[0], link: undefined, handles: [{ id: 'out', direction: 'out', anchor: { side: 'right' } }] };
  if (action.dependsOn?.length) {
    const groupById = new Map((plan.groupList || []).map((group) => [group.id, group]));
    const actionMap = new Map((plan.actionList || []).map((one) => [one.id, one]));
    const nameOf = (dep) => (groupById.has(dep) ? groupLabelOf(plan, groupById.get(dep)) : actionMap.has(dep) ? actionLabelOf(plan, actionMap.get(dep)) : dep);
    nodes[0].data.text = `${nodes[0].data.text} · ${t('after: {list}', { list: action.dependsOn.slice(0, 5).map(nameOf).join(', ') + (action.dependsOn.length > 5 ? ' …' : '') })}`;
  }
  const connections = [];
  let x = CARD_WIDTH + 90;
  let previous = nodes[0].id;
  for (const operatorId of action.operatorList || []) {
    const operator = operatorById.get(operatorId);
    if (!operator) continue;
    const isConvert = operator.kind === 'convert';
    const width = isConvert ? 520 : 300;
    const fields = isConvert ? [{ id: 'name', label: t('Source') }, { id: 'value', label: t('Target') }, { id: 'step', label: t('Steps') }] : [{ id: 'name', label: '' }, { id: 'value', label: '' }];
    const id = `operator:${operator.id}`;
    nodes.push({ id, renderer: { type: 'table' }, position: { x, y: 0 }, size: { width, height: 'auto' },
      data: { name: operatorLabelOf(plan, operator), tone: { read: 'blue', convert: 'violet', write: 'green', idmap: 'teal', associate: 'teal' }[operator.kind] || 'slate', isFieldHeaderHidden: !isConvert, fields, rows: operatorRowList(operator) },
      handles: [{ id: 'in', direction: 'in', anchor: { side: 'left' } }, { id: 'out', direction: 'out', anchor: { side: 'right' } }] });
    connections.push({ id: `${previous}->${id}`, source: { nodeId: previous, handleId: 'out' }, target: { nodeId: id, handleId: 'in' } });
    previous = id;
    x += width + 90;
  }
  return { defaults: DEFAULTS, nodes, connections };
}

// the provider of the switch layer (card-diagram-flexible-switch.md#the-concepts)
export function planScenesBuild(plan, { actionById, registry, title, root = PLAN_ROOT, signature } = {}) {
  const groupById = new Map((plan.groupList || []).map((group) => [group.id, group]));
  const actionMap = new Map((plan.actionList || []).map((action) => [action.id, action]));
  const segmentOf = (path) => (path === root ? [] : path.startsWith(`${root}/`) ? path.slice(root.length + 1).split('/') : null);
  const labelGet = (path) => {
    const segment = segmentOf(path);
    if (!segment || segment.length === 0) return t('Actions');
    if (segment.length === 1) return groupById.has(segment[0]) ? groupLabelOf(plan, groupById.get(segment[0])) : segment[0];
    return actionMap.has(segment[1]) ? actionLabelOf(plan, actionMap.get(segment[1])) : segment[1];
  };
  const childPathList = (path) => {
    const segment = segmentOf(path);
    if (!segment) return [];
    if (segment.length === 0) return [...groupById.values()].filter((group) => !group.isOutside).map((group) => groupPathOf(group.id, root));
    if (segment.length === 1) return (groupById.get(segment[0])?.actionIdList || []).map((id) => `${path}/${id}`);
    return [];
  };
  return {
    signature: signature ?? `${plan.hash}:${actionStateSignature(actionById)}`,
    root,
    title: title ?? plan.name,
    labelGet,
    childListGet: (path) => childPathList(path).map((child) => ({ path: child, label: labelGet(child) })),
    sceneGet: (path) => {
      const segment = segmentOf(path);
      if (!segment || segment.length > 2) return null;
      if (segment.length === 0) return { path, label: labelGet(path), title: title ?? plan.name, diagram: planRootDiagramBuild(plan, { actionById, registry, root }) };
      if (segment.length === 1) {
        if (groupById.get(segment[0])?.isOutside) return null;
        const diagram = planGroupDiagramBuild(plan, segment[0], { actionById, root });
        return diagram ? { path, label: labelGet(path), title: labelGet(path), diagram } : null;
      }
      const action = actionMap.get(segment[1]);
      if (!action || action.group !== segment[0]) return null;
      return { path, label: labelGet(path), title: labelGet(path), diagram: planActionDiagramBuild(plan, segment[1], { actionById, root }) };
    },
  };
}

// what changes the colours of the scenes: the state of each action (not its counts while it goes,
// which would make the scenes again at every page)
export function actionStateSignature(actionById) {
  if (!actionById) return '';
  return Object.entries(actionById).map(([id, info]) => `${id}=${actionStateOf(info)}`).join(',');
}
