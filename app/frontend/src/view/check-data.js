// What the pages of the tool Migration check compute from what the backend answers (doc/chk_impl_ui.md):
// the ways a column is compared and the outcomes of a row with their words and tones, a rule and a
// key in words, the state of an execution, its batches as blocks. Pure: the views (CheckPlan.jsx,
// CheckExec.jsx, CheckPlanDialog.jsx) and the tests use it alike.
import { diffWhyText, pipelineIsPlain, pipelineText, testText } from './check-pipeline.js';
import { ETL_OP_BY, filterEditEnd, filterText, stepListIsAbandoned, stepListText } from '../etl/etl-op.js';
import { wordListOf } from '@wwf971/react-comp-misc/mui/name-match.js';
import { logicText } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { visibleWhitespace } from '../shared/visible-whitespace.js';

export const CHECK_ROOT = '/check';
export const ACTION_KIND_LIST = ['row-compare', 'row-count'];
export const ACTION_KIND_LABEL = { 'row-compare': 'Row comparison', 'row-count': 'Row count' };
export const ACTION_KIND_WHAT = {
  'row-compare': 'Every row of the source table has its row in the target table, and the two are the same, column by column.',
  'row-count': 'The source table and the target table hold as many rows (of each, those its filter keeps).',
};

// how a column is judged the same, in the order a reader decides it
export const COMPARE_LIST = ['same', 'pipeline', 'lookup', 'choice', 'ignore'];
export const COMPARE_LABEL = { same: 'The same value', pipeline: 'Through steps', lookup: 'Lookup', choice: 'Option set', ignore: 'Not compared' };
export const COMPARE_COLOR = { same: 'success', pipeline: 'info', lookup: 'secondary', choice: 'secondary', ignore: 'default' };
// how a row of the source finds its row of the target: a query answering exactly one row of the target for
// each source row (none: missing, several: ambiguous, its values empty: not judged). by: the data of the
// action; a key of one column and a key of several are one way of the data, told apart for a reader
// (IDENTIFY_MODE_LIST): doc/chk_impl_action.md#how-a-row-finds-its-row
export const IDENTIFY_BY_LIST = ['guid', 'key', 'expression'];
export const IDENTIFY_LABEL = { guid: 'The same id', key: 'Found by key', expression: 'Found by an expression' };
// the ways as a form offers them, in the order a reader decides: { id, by, label, what }
export const IDENTIFY_MODE_LIST = [
  { id: 'guid', by: 'guid', label: 'The same id', what: 'The row of the target with the id of the source row.' },
  { id: 'key-one', by: 'key', label: 'The same value of one column', what: 'The row of the target holding the value of a column of the source row, through steps where needed.' },
  { id: 'key', by: 'key', label: 'The same values of several columns (all of them)', what: 'The row of the target holding the values of every column chosen, each through its steps.' },
  { id: 'expression', by: 'expression', label: 'An expression (AND, OR, NOT)', what: 'The row of the target the pairs of columns joined by AND, OR and NOT find.' },
];
export const IDENTIFY_MODE_BY = Object.fromEntries(IDENTIFY_MODE_LIST.map((one) => [one.id, one]));
// the mode of a way written: a key of one column or of several, an expression, else the same id
export function identifyModeOf(identify) {
  if (identify?.by === 'expression') return 'expression';
  if (identify?.by === 'key') return (identify.columnList?.length ?? 0) > 1 ? 'key' : 'key-one';
  return 'guid';
}
export const LOOKUP_BY_LIST = ['id', 'name', 'record'];
export const LOOKUP_BY_LABEL = { id: 'The same record: the same id', name: 'The same name, whatever the ids', record: 'The same values in the records referred to' };
export const CHOICE_BY_LIST = ['value', 'label', 'map'];
export const CHOICE_BY_LABEL = { value: 'The same option value', label: 'The same label', map: 'Through an option set mapping' };
export const CHOICE_MAP_FROM_LABEL = { plan: 'A mapping of the plan', 'mig-plan': 'A mapping of a migration plan', inline: 'Its own mapping' };
// a value of the source the option set mapping has no pair for: what the comparison does with it
export const CHOICE_ON_MISSING_LABEL = { fail: 'The row cannot be judged', null: 'Compared as empty', keep: 'Compared as it is' };
// where the rules of an action are from, when they are its own (those of a table map are said with the name of the map)
export const RULE_FROM_LABEL = { inline: 'written in the action' };

// what became of a source row
// how a person reads a parameter of a plan (the user, 2026-12-16: never source / target / migration in Japanese): the
// usual ones by what they are (移行元, 移行先, 移行計画), any other by its id
export const PARAM_WORD = { source: 'Source', target: 'Target', migration: 'Migration plan' };
export const paramShown = (id, word = (text) => text) => (PARAM_WORD[id] ? word(PARAM_WORD[id]) : String(id ?? ''));

export const OUTCOME_LIST = ['same', 'different', 'missing', 'ambiguous', 'failed'];
export const OUTCOME_PROBLEM_LIST = ['different', 'missing', 'ambiguous', 'failed'];
export const OUTCOME_LABEL = { same: 'The same', different: 'Different', missing: 'Missing in the target', ambiguous: 'Several rows by its key', failed: 'Could not be judged' };
// the same in a word, where room is short: the head of a column of numbers, a figure
export const OUTCOME_SHORT = { same: 'Same', different: 'Different', missing: 'Missing', ambiguous: 'Ambiguous', failed: 'Not judged' };
export const OUTCOME_WHAT = {
  same: 'Its row was found in the target, every compared column the same.',
  different: 'Its row was found, and a compared column differs.',
  missing: 'No row of the target is its row.',
  ambiguous: 'Several rows of the target have its key: an abnormality of the target.',
  failed: 'It could not be judged: a step refused a value, or its key is empty.',
};
export const OUTCOME_COLOR = { same: 'success.main', different: 'warning.main', missing: 'error.main', ambiguous: 'secondary.main', failed: 'error.main' };
export const OUTCOME_TONE = { same: 'green', different: 'amber', missing: 'red', ambiguous: 'violet', failed: 'red' };

// how many columns are compared each way
export function compareCountOf(columnList) {
  const out = Object.fromEntries(COMPARE_LIST.map((one) => [one, 0]));
  for (const column of columnList ?? []) {
    const key = column.judge === 'ignore' || column.compare === 'ignore' ? 'ignore' : column.compare ?? 'same';
    out[key] = (out[key] ?? 0) + 1;
  }
  return out;
}

// A rule in words, in the language shown (word: the app's t). rule: as written, or as compiled (the
// same keys); choiceMapName(ref): what an option set mapping a rule names is called
export function ruleText(rule, word = (text) => text, choiceMapName = () => '') {
  const compare = rule.judge === 'ignore' ? 'ignore' : rule.compare ?? 'same';
  if (compare === 'ignore') return rule.reason ? `${word('Not compared')}: ${rule.reason}` : word('Not compared');
  if (compare === 'same') return word('The same value');
  if (compare === 'pipeline') {
    if (stepListIsAbandoned(rule.stepList)) return word('Not compared');
    // values of two types, records referred to, several comparisons: the expression in words
    if (!pipelineIsPlain(rule)) return pipelineText(rule, word);
    const source = stepListText(rule.stepList, word) || word('The same value');
    return rule.targetStepList?.length ? `${source}  ＝  ${stepListText(rule.targetStepList, word)} (${word('target')})` : source;
  }
  if (compare === 'lookup') {
    const lookup = rule.lookup ?? {};
    if (lookup.by === 'name') return word('The same name, whatever the ids');
    if (lookup.by === 'record') return `${word('The same values in the records referred to')}: ${lookupMatchText(lookup.match, word)}`;
    return lookup.isNameChecked ? word('The same record: the same id and the same name') : word('The same record: the same id');
  }
  const choice = rule.choice ?? {};
  if (choice.by === 'label') return word('The same label');
  if (choice.by === 'map') return `${word('Through an option set mapping')}${choice.name || choiceMapName(choice.map) ? `: ${choice.name || choiceMapName(choice.map)}` : ''}`;
  return word('The same option value');
}

// ---------- an action found among many (the list Actions of a plan, Find an action… of its scenes)

// ---------- what a side of an action reads (doc/chk_impl.md#the-tables-of-a-plan)

// A side of an action as the pages say it, whatever holds it: a plan's action names a table of the plan
// and its version ({ table, version }, with tableBySide as the backend answers it); an action of an
// execution, a receipt, a plan frozen before the plan held its tables name { param, table } (a logical
// name, or the table itself in a spec). Answers { param, table (logical), name, tableId?, version?,
// versionCount?, isLatest?, isMissing? }
export function sideOf(action, side) {
  const by = action?.tableBySide?.[side];
  if (by) return { param: by.param, table: by.logical, name: by.name ?? '', tableId: by.id, version: by.version, versionCount: by.versionCount, isLatest: by.isLatest, isMissing: Boolean(by.isMissing) };
  const said = action?.[side] ?? {};
  const isSpec = said.table && typeof said.table === 'object';
  return { param: said.param, table: isSpec ? said.table.logical : said.table, name: (isSpec ? said.table.name : '') || action?.resolved?.[side]?.table?.name || '',
    tableId: said.tableId, version: said.version };
}

// the definition of the table a side of an action reads, with its columns: the version it reads of a
// table of the plan (plan.tableById), or, of a plan frozen before, the table of its parameter by name
export function tableOf(plan, action, side) {
  const one = sideOf(action, side);
  if (one.tableId && plan?.tableById) return plan.tableById[one.tableId]?.definitionByVersion?.[String(one.version)] ?? null;
  return plan?.tableByParam?.[one.param]?.[one.table] ?? null;
}

// a side in a few words: 会員情報 v2 (the version only when the table has more than one)
export function sideText(action, side) {
  const one = sideOf(action, side);
  const name = one.name || one.table || '?';
  return one.versionCount > 1 ? `${name} v${one.version}` : name;
}

// what a table of the plan is against its database as read (doc/chk_impl.md#the-tables-of-a-plan)
export const TABLE_STATE_LABEL = { 'as-read': 'As its database was read', differs: 'Differs from its database as read', 'not-read': 'Not in its database as read', unknown: 'Its database not read', unused: 'Read by no action' };

// where a table of the plan came from, in words: Legacy as read 11-28 (said, never followed)
export function tableFromText(from, word) {
  const say = wordOf(word);
  if (!from?.kind) return '';
  if (from.kind === 'reading') return say('{database} as read', { database: from.databaseName || from.database || '?' });
  if (from.kind === 'mig-plan') return say('{table} of {plan}', { plan: from.planName || from.plan || '?', table: from.tableName || from.table || '?' });
  if (from.kind === 'table') return say('{table} v{version} of the plan', { table: from.tableName || from.table || '?', version: from.version ?? '?' });
  if (from.kind === 'file') return from.file ? say('the file {file}', { file: from.file }) : say('a file');
  return say('written in the plan');
}

// what an action is found by: its name, its two tables by the name people read and by their logical
// name, the parameters they are of, what it checks
export function actionSearchText(action, word = (text) => text) {
  const side = (key) => { const one = sideOf(action, key); return [action.resolved?.[key]?.table?.name, one.name, one.table, one.param]; };
  return [action.resolved?.name, action.name, ...side('source'), ...side('target'), word(ACTION_KIND_LABEL[action.kind] ?? action.kind ?? '')].filter(Boolean).join(' ').toLowerCase();
}

// the actions holding every word typed, in the order they run (every action when nothing is typed)
export function actionListFind(actionList, text, word = (one) => one) {
  const wordList = wordListOf(text);
  if (wordList.length === 0) return actionList ?? [];
  return (actionList ?? []).filter((action) => { const hay = actionSearchText(action, word); return wordList.every((one) => hay.includes(one)); });
}

// a pair of columns a row is found by (a column of a key, a pair of an expression), in words: the source
// column, its steps, ＝ the target column
export function identifyPairText(one, word = (text) => text) {
  const step = stepListText(one.stepList, word);
  return `${one.source || '?'}${step ? ` (${step})` : ''} ＝ ${one.target || '?'}`;
}

// how a row of the source finds its row of the target, in words: the same id; a key, its columns; an
// expression, its pairs joined by and, or, not (the logic expression's words)
export function identifyText(identify, word = (text) => text) {
  if (identify?.by === 'expression') return `${word('Found by an expression')}: ${logicText(identify.expression, (leaf) => identifyPairText(leaf, word), { word })}`;
  if (!identify || identify.by !== 'key') return word('The same id');
  return `${word('Found by key')}: ${(identify.columnList ?? []).map((one) => identifyPairText(one, word)).join(', ')}`;
}

// the pairs of columns of the records two lookups refer to, as an expression in words: new_name and
// (new_code or new_areaid = cr_areaid); a pair of one name on both sides said once
export const lookupMatchText = (match, word = (text) => text) => logicText(match, (leaf) => (leaf.source === leaf.target ? leaf.source : `${leaf.source} ＝ ${leaf.target}`), { word });

// the first expression of a lookup compared by its records: the primary names of the two tables
export const lookupMatchStart = (sourceTable, targetTable) => ({ source: sourceTable?.primaryName ?? '', target: targetTable?.primaryName ?? '' });

export const filterWords = (filter, word = (text) => text) => filterText(filter, { word });

// Which rows are checked, said at once: conditions on the columns every table of Dataverse has,
// added to what a filter says already (and), the person giving the time where one is asked
// (valueKind). Offered where the table has the column
export const FILTER_PRESET_LIST = [
  { id: 'modified-after', label: 'Changed after a time', column: 'modifiedon', op: 'gt', valueKind: 'time' },
  { id: 'modified-before', label: 'Not changed since a time', column: 'modifiedon', op: 'le', valueKind: 'time' },
  { id: 'created-after', label: 'Made after a time', column: 'createdon', op: 'gt', valueKind: 'time' },
  { id: 'active', label: 'Active rows only', column: 'statecode', op: 'eq', value: 0 },
];
export const filterPresetListOf = (table) => FILTER_PRESET_LIST.filter((preset) => (table?.columnList ?? []).some((column) => column.logical === preset.column));
// a filter with a preset added: the condition, its value given (or left to be typed)
export const filterPresetAdd = (filter, preset, value = preset.value) => filterEditEnd({ op: 'and', itemList: [...(filter ? [filter] : []), { column: preset.column, op: preset.op, ...(value === undefined ? {} : { value }) }] });
// the rows a filter keeps, as a page shows it: the filter in the language shown; the words the backend
// wrote (text) where a result carries only them; every row when there is no filter
export const filterShownOf = (filter, text, word = (one) => one) => filterWords(filter, word) || text || word('every row');

// ---------- actions added, step by step (view/CheckPlanDialog.jsx CheckPlanActionAdd)

// The questions of adding actions, in the order they are asked; which are asked follows the answers so
// far (doc/chk_impl_ui.md#adding-actions):
//   kind       what an action checks: rows compared, or rows counted
//   count      one pair of tables, or several at once
//   from       (several) where the pairs come from: the tables of concern paired, or the table maps of
//              a migration plan (a row comparison only: they give the rules)
//   database   (but from table maps) the database read from and the one looked into
//   pair       (one) the two tables          pair-list   (several of concern) the pairs kept
//   table-map  (several from a migration plan) the table maps kept
//   column     (a row comparison, but from table maps) how the columns are matched at first
//   review     what will be made
export const ACTION_ADD_STEP_LABEL = { kind: 'Kind', count: 'How many', from: 'From where', database: 'Databases', pair: 'Tables', 'pair-list': 'Pairs', 'table-map': 'Table maps', column: 'Columns compared', review: 'Review' };
// the steps of adding actions (doc/chk_impl_ui.md#adding-actions): the tables first (one pair or several,
// where the pairs come from, the databases, the tables), then what is checked of them (a row comparison
// or a row count), how the columns are compared, the review. Pairs from table maps are row comparisons:
// they skip what is checked
export function actionAddPathOf(answer) {
  const isMany = answer.count === 'many';
  const isFromMap = isMany && answer.from === 'table-map';
  return ['count', ...(isMany ? ['from'] : []), ...(isFromMap ? ['table-map'] : ['database', isMany ? 'pair-list' : 'pair', 'kind']),
    ...(answer.kind === 'row-compare' && !isFromMap ? ['column'] : []), 'review'];
}

// Why a plan cannot run, in lines a greyed-out Run says (doc/dmt_core_principle.md: a control that
// cannot be used says why): no action, every action switched off, or its errors, the first few said
// with where they are. Nothing when it can run
const RUN_WHY_ERROR_MAX = 3;
export function planRunWhy(plan, word = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (found, key) => param[key] ?? found) : text)) {
  if (!plan || plan.isRunnable) return [];
  const errorList = (plan.problemList ?? []).filter((one) => one.level === 'error');
  const actionList = plan.actionList ?? [];
  const out = [];
  if (!actionList.length) out.push(word('It has no action yet: add one first.'));
  else if (actionList.every((one) => one.isDisabled)) out.push(word('Every action is switched off.'));
  // left out: what they need is not found as expected (doc/chk_impl.md#dependencies)
  else if (!errorList.length && actionList.some((one) => one.leftOutWhy)) {
    out.push(word('No action can run: what they need is not found as expected. See What it depends on.'));
    out.push(`・${actionBlockedText(plan, actionList.find((one) => one.leftOutWhy), word)}`);
  }
  if (errorList.length) {
    out.push(word('{count} errors keep it from running:', { count: errorList.length }));
    for (const one of errorList.slice(0, RUN_WHY_ERROR_MAX)) out.push(`・${one.where ? `${one.where}: ` : ''}${one.message}`);
    if (errorList.length > RUN_WHY_ERROR_MAX) out.push(word('and {count} more: see Problems below.', { count: errorList.length - RUN_WHY_ERROR_MAX }));
  }
  if (!out.length) out.push(word('No action of it can run yet: see their problems.'));
  return out;
}

// the counts of an action in a few words: 153 the same · 1 different · 2 missing
export function countText(count, word = (text, param) => text.replace('{count}', param.count)) {
  if (!count) return '';
  if (count.sourceCount !== undefined) return word('{source} in the source, {target} in the target', { source: count.sourceCount, target: count.targetCount });
  const wording = { same: '{count} rows the same', different: '{count} rows different', missing: '{count} rows missing', ambiguous: '{count} rows ambiguous', failed: '{count} rows not judged' };
  return OUTCOME_LIST.filter((key) => Number(count[key] || 0) > 0).map((key) => word(wording[key], { count: count[key] })).join(' · ');
}

export const problemCountOf = (count) => OUTCOME_PROBLEM_LIST.reduce((sum, key) => sum + Number(count?.[key] || 0), 0);

// ---------- an execution

// the state of an execution as the status of its mark, and in a word
export function checkExecStatusOf(exec) {
  if (exec.state === 'ongoing') return 'running';
  if (exec.state === 'paused') return { crash: 'interrupted', failed: 'failed' }[exec.reason] ?? 'paused';
  if (exec.state === 'complete') return exec.isClean ? 'completed' : 'warning';
  return 'created';
}

const STATE_WORD = { before: 'not run yet', ongoing: 'ongoing', paused: 'paused', crash: 'paused after a crash', failed: 'paused: a batch failed' };
export function checkExecStateWord(exec, word = (text) => text) {
  if (exec.state === 'complete') return word(exec.isClean ? 'complete: clean' : 'complete: with differences');
  if (exec.state === 'paused') return word(STATE_WORD[exec.reason] ?? STATE_WORD.paused);
  return word(STATE_WORD[exec.state] ?? exec.state ?? '');
}

export const checkExecStateColor = (exec) => ({ running: 'info', completed: 'success', warning: 'warning', interrupted: 'error', failed: 'error', paused: 'warning', created: 'default' }[checkExecStatusOf(exec)]);

// the state of an action of an execution, in a word
export const ACTION_STATE_LABEL = { pending: 'waiting', preparing: 'cutting its batches', running: 'going', paused: 'paused', done: 'done', failed: 'failed' };

// the states of a batch as a block: what the engine says (pending, running, done, failed), a done one
// with rows that are not the same apart
export const BATCH_STATE_LIST = [
  { id: 'pending', label: 'waiting', tone: 'slate', look: 'outline' },
  { id: 'running', label: 'going', tone: 'blue', look: 'pulse' },
  { id: 'clean', label: 'done, every row the same', tone: 'green', look: 'fill' },
  { id: 'problem', label: 'done, with rows that are not the same', tone: 'amber', look: 'stripe' },
  { id: 'retry', label: 'failed, to be tried again', tone: 'red', look: 'soft' },
  { id: 'failed', label: 'failed', tone: 'red', look: 'fill' },
];

// batch: { state, result?: { count }, error? } of an execution, or { state, count } of a receipt. A batch waiting
// again after an attempt failed (its error kept) is taken, once its wait is over, before the batches after it
export function batchStateOf(batch) {
  if (batch.state === 'pending' && batch.error) return 'retry';
  if (batch.state !== 'done') return ['running', 'failed'].includes(batch.state) ? batch.state : 'pending';
  const count = batch.count ?? batch.result?.count ?? {};
  if (count.sourceCount !== undefined) return count.sourceCount === count.targetCount ? 'clean' : 'problem';
  return problemCountOf(count) > 0 ? 'problem' : 'clean';
}

// a number as a table of counts shows it
const countShown = (value) => Number(value ?? 0).toLocaleString('en-US');

// The status of an action of an execution, the first line of its row (BlockMap: group.status): where it is,
// in a word and a tone; done, whether every row is the same
const ACTION_STATE_TONE = { pending: 'slate', preparing: 'blue', running: 'blue', paused: 'violet', failed: 'red' };
export function actionStatusOf(action) {
  if (action.state === 'done') return action.isClean ? { label: 'clean', tone: 'green' } : { label: 'not clean', tone: 'amber' };
  return { label: ACTION_STATE_LABEL[action.state] ?? action.state, tone: ACTION_STATE_TONE[action.state] ?? 'slate' };
}

// What an action has done so far, the second line of its row (BlockMap: group.statusPartList), a part in a
// tone where its colour says something:
//   a row comparison   {rows read} ({the same} / {not the same}) / {rows of the source table}
//                      the same in green, not the same (different, missing, ambiguous, not judged) in red
//   a row count        source {count} · target {count}: the target in green when the two are equal, else red
// Nothing while there is nothing to say (not started, its batches not cut yet)
export function actionStatusPartList(action, word = (text) => text) {
  const count = action.count ?? {};
  if (action.kind === 'row-count') {
    if (count.sourceCount === undefined || count.sourceCount === null) return [];
    const isEqual = count.sourceCount === count.targetCount;
    return [{ text: word('source {count}', { count: countShown(count.sourceCount) }), title: word('Rows counted in the source') }, { text: ' · ' },
      { text: word('target {count}', { count: countShown(count.targetCount) }), tone: isEqual ? 'green' : 'red', title: word(isEqual ? 'Rows counted in the target: as many' : 'Rows counted in the target: not as many') }];
  }
  const read = Number(count.read ?? 0);
  const total = action.rowCount;
  if (!read && (total === undefined || total === null)) return [];
  const same = Number(count.same ?? 0);
  const bad = problemCountOf(count);
  return [{ text: countShown(read), title: word('Rows read so far') }, { text: ' (' },
    { text: countShown(same), tone: same ? 'green' : undefined, title: word('The same') }, { text: ' / ' },
    { text: countShown(bad), tone: bad ? 'red' : undefined, title: word('Not the same: different, missing, ambiguous or not judged') }, { text: ')' },
    ...(total === undefined || total === null ? [] : [{ text: ' / ' }, { text: countShown(total), title: word('Rows of the source table') }])];
}

// the blocks of the map of an execution, as a table (BlockMap columnTitle): a row an action (its name over
// its two tables, its status, a block per batch). A row count has no batches by nature: said in their place
export const CHECK_BLOCK_COLUMN = { name: 'Check action', status: 'Status', block: 'Batches' };
// the workers on each batch going, by `${action}\t${index}`: their labels, and the place of the first of them
// among the workers of its database (1, 2, …: as the map of workers lists them), drawn on the block
function workerOnBatchBy(workerList) {
  const placeBy = new Map();
  const countBy = new Map();
  for (const worker of workerList ?? []) {
    countBy.set(worker.param, (countBy.get(worker.param) ?? 0) + 1);
    placeBy.set(worker.id, countBy.get(worker.param));
  }
  const out = new Map();
  for (const worker of workerList ?? []) {
    if (worker.doing?.kind !== 'batch') continue;
    const key = `${worker.doing.action}\t${worker.doing.index}`;
    const one = out.get(key) ?? { mark: String(placeBy.get(worker.id)), labelList: [] };
    one.labelList.push(worker.label || worker.connectionName || worker.id);
    out.set(key, one);
  }
  return out;
}

// workerList (optional): the workers of the run going (check/exec/get), whose numbers are drawn on the batches they work on
export function checkBlockMap(actionList, word = (text) => text, workerList = []) {
  const workerOnBatch = workerOnBatchBy(workerList);
  return [{
    id: 'batches',
    groupList: (actionList ?? []).map((action) => ({
      id: action.id, label: action.name, note: action.source?.table && action.target?.table ? `${action.source.table} → ${action.target.table}` : undefined,
      status: actionStatusOf(action), statusPartList: actionStatusPartList(action, word),
      blockText: action.kind === 'row-count' ? 'counted in one pass: no batches' : undefined,
      emptyText: action.state === 'failed' ? 'failed before its batches were cut' : action.state === 'preparing' ? 'cutting its batches' : 'not started',
      // (the one pass of a row count is no batch of rows: it is not drawn as a block, nor counted in the legend)
      blockList: (action.kind === 'row-count' ? [] : action.batchList ?? []).map((batch) => {
        const count = batch.count ?? batch.result?.count ?? {};
        const state = batchStateOf(batch);
        const worker = state === 'running' ? workerOnBatch.get(`${action.id}\t${batch.index}`) : undefined;
        return {
          id: String(batch.index), state, mark: worker?.mark, title: word('Batch {index} of {count}', { index: batch.index + 1, count: action.batchList.length }),
          fieldList: [{ label: 'Workers', value: worker ? worker.labelList.join(', ') : undefined }, { label: 'Rows', value: batch.rowCount ?? count.read }, { label: 'Filtered out', value: count.filtered || undefined }, { label: 'Left out by the target', value: count.filteredTarget || undefined },
            ...OUTCOME_LIST.map((key) => ({ label: OUTCOME_LABEL[key], value: count[key] || undefined })), { label: 'Error', value: batch.error ? String(batch.error).slice(0, 200) : undefined }],
        };
      }),
    })),
  }];
}

// what differs in a row, one line per column: { column, source, target (each what it was → what it came to), why (the kind
// of the difference, said alike for every way of comparing), testList? (of several comparisons: each, held or not) }
export function diffLineList(diff, word = (text) => text) {
  return (diff ?? []).map((one) => {
    const shown = (value) => (value === null || value === undefined || value === '' ? '–' : visibleWhitespace(String(value)));
    // of several comparisons, what each came to is said with it, under the two values
    const isEach = Boolean(one.testList?.length);
    const source = one.expected !== undefined && !isEach ? `${shown(one.source)} → ${shown(one.expected)}` : shown(one.source);
    const target = one.actual !== undefined && !isEach ? `${shown(one.target)} → ${shown(one.actual)}` : shown(one.target);
    const testList = (one.testList ?? []).map((test) => ({ text: testText(test.test, test.sourceText || word('constant'), test.targetText, word), isSame: test.isSame,
      detail: test.isSame === null || test.isSame === undefined ? test.reason ?? '' : `${shown(test.expected)} / ${shown(test.actual)}`, why: test.isSame === false ? diffWhyText(test, word) : '' }));
    return { column: one.part === 'name' ? `${one.column} (${word('name')})` : one.column, source, target, why: diffWhyText(one, word), ...(testList.length ? { testList } : {}) };
  });
}

// why a row was not judged (its cause: backend dmt/check/check_action.py CAUSE_*; doc/chk_impl_action.md#a-row-not-judged)
export const NOT_JUDGED_CAUSE_LABEL = {
  'key-not-made': 'Its key could not be made',
  'key-empty': 'Its key is empty',
  'step-refused': 'A step refused its value',
  'record-not-found': 'A record its lookup refers to is not there',
  'row-gone': 'Not in the source any more',
};

// a row not judged, in words: its cause, and what the cause concerns as label/value lines (the
// column and its side, the value refused, the step; the record and its table; the empty columns of
// its key). Of an outcome kept before causes were written: its reason alone
export function notJudgedOf(row, word = (text) => text) {
  const shown = (value) => (value === null || value === undefined || value === '' ? '–' : String(value));
  const lineList = [];
  if (row.column) lineList.push({ label: word('Column'), text: row.side ? `${row.column} (${word(row.side)})` : row.column });
  if (row.columnList?.length) lineList.push({ label: word('Empty columns of its key'), text: row.columnList.join(', ') });
  if ('value' in row) lineList.push({ label: word('Value'), text: shown(row.value) });
  if (row.step) lineList.push({ label: word('Step'), text: row.step.name || word(ETL_OP_BY[row.step.op]?.label ?? row.step.op ?? '') });
  if (row.record) lineList.push({ label: word('Record'), text: row.table ? `${row.record} (${row.table})` : String(row.record) });
  return { cause: row.cause ? word(NOT_JUDGED_CAUSE_LABEL[row.cause] ?? row.cause) : '', reason: row.reason ?? '', lineList };
}

// a row of an outcome list in one text, for a detail cell
export function outcomeDetailText(row, word = (text) => text) {
  if (row.outcome === 'failed') {
    const one = notJudgedOf(row, word);
    return [one.cause, one.reason, ...one.lineList.map((line) => `${line.label}: ${line.text}`)].filter(Boolean).join(' · ');
  }
  if (row.reason) return row.reason;
  if (row.outcome === 'ambiguous') return word('{count} rows of the target have the key {key}', { count: row.targetCount ?? (row.targetIdList ?? []).length, key: row.key ?? '' });
  if (row.outcome === 'missing' && row.key) return word('no row of the target has the key {key}', { key: row.key });
  return diffLineList(row.diff, word).map((one) => `${one.column}: ${one.source} / ${one.target}`).join(' · ');
}

// the operator labels of the scenes, in the language shown: word('op:trim', 'trim')
export const opWordOf = (word) => (id, text) => (String(id).startsWith('op:') ? word(ETL_OP_BY[text]?.label ?? text) : word(text));

// ---------- narrowed by a table scope (doc/dmt_core_scope.md#narrowing-a-view)

// the tables a scope keeps of one parameter, as a set of logical names: given a set, or what
// scope/select answered ({ logicalSet } or { logicalList }); null when no scope narrows it
const scopeSetOf = (one) => (!one ? null : one instanceof Set ? one : one.logicalSet ?? new Set(one.logicalList ?? []));

// The actions drawn when the tables of database parameters are narrowed by scopes: an action is drawn
// when each of its sides whose parameter is narrowed has its table among those the scope keeps (a
// plan's action, an execution's action, a receipt alike: side { param, table }). selectedByParam:
// { [param]: what the scope keeps | null }. Answers the ids drawn, or null when nothing is narrowed
export function actionShownSetOf(actionList, selectedByParam) {
  const setByParam = Object.fromEntries(Object.entries(selectedByParam ?? {}).map(([param, one]) => [param, scopeSetOf(one)]).filter(([, set]) => set));
  if (!Object.keys(setByParam).length) return null;
  const isDrawn = (action) => ['source', 'target'].every((side) => {
    const one = sideOf(action, side);
    const set = setByParam[one.param];
    return !set || set.has(one.table);
  });
  return new Set((actionList ?? []).filter(isDrawn).map((action) => action.id ?? action.action?.id));
}

// the tables of a plan drawn when the tables of its database parameters are narrowed by scopes: a table
// is drawn when the scope of the parameter it is assumed to be in keeps its logical name (no scope: every
// table of it). selectedByParam as for actionShownSetOf
export function tableShownOf(tableList, selectedByParam) {
  const setByParam = Object.fromEntries(Object.entries(selectedByParam ?? {}).map(([param, one]) => [param, scopeSetOf(one)]).filter(([, set]) => set));
  return (tableList ?? []).filter((table) => !setByParam[table.param] || setByParam[table.param].has(table.logical));
}

// the database parameters the actions name, in the order the plan gives its parameters
export function actionParamListOf(paramList, actionList) {
  const named = new Set((actionList ?? []).flatMap((action) => [sideOf(action, 'source').param, sideOf(action, 'target').param]));
  return (paramList ?? []).filter((param) => param.type === 'database' && named.has(param.id));
}

// how many of the tables of a parameter the actions name a scope keeps, as the chip says it: '3/7';
// nothing without a scope
export function paramTableCountText(actionList, paramId, selected) {
  const set = scopeSetOf(selected);
  if (!set) return '';
  const tableSet = new Set((actionList ?? []).flatMap((action) => ['source', 'target'].map((side) => sideOf(action, side)).filter((one) => one.param === paramId).map((one) => one.table)));
  return `${[...tableSet].filter((logical) => set.has(logical)).length}/${tableSet.size}`;
}

// ---------- a plan as a document kept in versions (doc/chk_impl_ui.md#a-plan-as-a-document)

const wordOf = (word) => word ?? ((text, param) => (param ? text.replace(/\{(\w+)\}/g, (found, key) => param[key] ?? found) : text));

// the version read, in words: Version 2 of 3
export function versionText(version, word) {
  const say = wordOf(word);
  if (!version?.number) return '';
  return say('Version {number} of {count}', { number: version.number, count: version.count });
}

// where a frozen plan came from, in words: Example check, version 2 (or: with changes not saved)
// ---------- which rows of the source are read: every row of its table, or a set of them given by their ids
// (doc/chk_impl_action.md#which-rows-are-checked); an execution derived from another reads sets of rows

// outcomes in words: different, missing (in Japanese 不一致・欠落: the separator is a word of its own)
export const outcomeListText = (outcomeList, word) => (outcomeList ?? []).map((one) => wordOf(word)(OUTCOME_SHORT[one] ?? one).toLowerCase()).join(wordOf(word)(', '));

// a set of rows in words: how many, and where it came from (the rows of some outcomes of an execution)
export function rowSetText(rowSet, word) {
  const say = wordOf(word);
  if (!rowSet) return '';
  const count = rowSet.count ?? rowSet.idList?.length ?? 0;
  const head = count === 1 ? say('a set of 1 row') : say('a set of {count} rows', { count });
  if (rowSet.from?.kind !== 'exec') return head;
  return say('{set}: the {outcomes} rows of {exec}', { set: head, outcomes: outcomeListText(rowSet.from.outcomeList, word), exec: rowSet.from.execName || rowSet.from.exec });
}

// the rows of the source checked, as a page shows them: the set it reads (when it reads one), then what
// its conditions keep of them; every row of the table and its conditions otherwise (filterShownOf)
export function sourceRowsShownOf(rowSet, filter, text, word) {
  const set = rowSetText(rowSet, word);
  if (!set) return filterShownOf(filter, text, word);
  const kept = filterWords(filter, word) || text;
  return kept ? `${set} · ${kept}` : set;
}

// an execution derived from another, in words: derived from Check execution 1: its different, missing rows
export function derivedFromText(derivedFrom, word) {
  const say = wordOf(word);
  if (!derivedFrom?.exec) return '';
  return say('derived from {exec}: its {outcomes} rows', { exec: derivedFrom.execName || derivedFrom.exec, outcomes: outcomeListText(derivedFrom.outcomeList, word) });
}

// the ids of rows a person writes: one a line, or by commas or spaces; braces and case as they come
export const rowIdListOf = (text) => String(text ?? '').split(/[\s,;]+/).map((one) => one.trim().replace(/^\{|\}$/g, '').toLowerCase()).filter(Boolean);
export const ROW_ID_REGEX = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

// an execution made by an earlier version of the tool (isEarlierVersion, dmt/run/instance.py exec_version_problem): a
// state, never an error. Said in the head of its page, in the place of its state, and by every control that would run it
export const earlierVersionText = (word) => wordOf(word)('Made by an earlier version of the tool: it can be looked at, not run. Make a new execution from its plan.');

export function planFromText(from, word) {
  const say = wordOf(word);
  if (!from?.plan) return '';
  return from.isUnsaved ? say('{name}, version {number} with changes not saved', { name: from.planName || from.plan, number: from.versionNumber })
    : say('{name}, version {number}', { name: from.planName || from.plan, number: from.versionNumber });
}

// why the changes of a plan cannot be saved into its version, or as a new one ('' when they can)
export function saveWhy(version, isNewVersion, word) {
  const say = wordOf(word);
  if (!version?.isDirty) return isNewVersion ? say('Nothing changed since version {number}: there is nothing to save as a new version.', { number: version?.number ?? '' }) : say('Nothing changed since it was saved.');
  if (!isNewVersion && version.isLocked) return say('Version {number} is kept as it was: an execution was made from it. Save the changes as a new version.', { number: version.number });
  return '';
}

// ---------- what a plan depends on (doc/chk_impl.md#dependencies)

export const DEPEND_KIND_LIST = ['binding-none', 'binding-missing', 'through-missing', 'table-missing', 'version-missing', 'table-map-missing', 'column-missing', 'table-changed', 'column-changed',
  'choice-missing', 'choice-map-missing', 'scope-missing', 'table-not-read', 'table-differs'];
export const DEPEND_KIND_LABEL = {
  'binding-none': 'Bound to nothing', 'binding-missing': 'Bound to what is gone', 'through-missing': 'Reached through nothing',
  'table-missing': 'Table not found', 'version-missing': 'Version not found', 'table-map-missing': 'Table map not found', 'column-missing': 'Column not found',
  'table-changed': 'Another table read', 'column-changed': 'Column changed', 'choice-missing': 'Option set not found', 'choice-map-missing': 'Mapping of the migration plan not found',
  'scope-missing': 'Scope narrowing nothing', 'table-not-read': 'Not in its database yet', 'table-differs': 'Differs from its database',
};
// what is left out because of it
export const DEPEND_EFFECT_LABEL = { run: 'Its actions do not run', action: 'The action is left out', rule: 'The rule is left out', none: 'Nothing is left out' };
// what is left out of a migration plan: a table map, a column entry
const DEPEND_EFFECT_LABEL_MAP = { run: 'Nothing is migrated through it', action: 'The table map is left out', rule: 'The column is not migrated', none: 'Nothing is left out' };
export const dependEffectLabel = (effect, kind = 'check-plan') => (kind === 'mig-plan' ? DEPEND_EFFECT_LABEL_MAP : DEPEND_EFFECT_LABEL)[effect] ?? effect;
export const DEPEND_EFFECT_STATUS = { run: 'error', action: 'warning', rule: 'warning', none: 'pending' };

// what it names, as the plan names it: source.new_unit.new_name (v2), a mapping, a parameter
export function dependWhatOf(one) {
  if (one.tableMap) return [one.param, one.tableMap].filter(Boolean).join(' · ');
  if (one.choiceMap && !one.choice) return [one.param, one.choiceMap].filter(Boolean).join(' · ');
  if (one.choice) return [one.param, one.choice].filter(Boolean).join('.');
  return [one.param, one.table || one.tableId, one.column].filter(Boolean).join('.') + (one.kind === 'version-missing' && one.version ? ` v${one.version}` : '');
}

// what was expected of it, in words: FAX · String (or the changes found: type String → Memo)
export function dependExpectedText(one, word) {
  const say = wordOf(word);
  if (one.kind === 'column-changed') return (one.changeList ?? []).map((change) => say('{key} {expected} → {found}', { key: say(change.key), expected: change.expected ?? say('none'), found: change.found ?? say('none') })).join(', ');
  if (one.kind === 'table-changed') return say('{expected} → {found}', { expected: one.expected?.logical ?? '?', found: one.found?.logical ?? one.table ?? '?' });
  const expected = one.expected ?? {};
  return [expected.name, expected.type ?? (expected.logical && expected.logical !== one.table ? expected.logical : '')].filter(Boolean).join(' · ');
}

// what a person can do about it, in the order offered (doc/chk_impl_ui.md#what-it-depends-on)
//   bind            another instance bound to the parameter (the parameter dialog)
//   table-rebind    the actions pointed at another table of the plan (or another version of it)
//   table-open      the page of the table of the plan: its columns changed, another version made
//   table-copy      the table a lookup refers to copied into the plan from its database as read
//   table-read      the table copied again from its database as read, as a new version its actions read
//   column-rebind   the actions pointed at another column of the table
//   column-drop     the rules naming the column taken out (not of a key, not of a condition)
//   accept          what is found taken as what is expected
//   choice-copy     the option set copied into the plan from its database as read
//   localize        what the plan takes from a migration plan written into it
//   action, map     the form of the action, of the table map (one meets it)
export function dependFixListOf(one, kind = 'check-plan') {
  const userList = one.actionList ?? one.mapList ?? [];
  const isOfOneAction = userList.length === 1;
  const isKeyOrFilter = userList.some((action) => action.effect === 'action');
  const ofAction = isOfOneAction ? [kind === 'mig-plan' ? 'map' : 'action'] : [];
  switch (one.kind) {
    case 'binding-none': case 'binding-missing': case 'through-missing': return ['bind'];
    case 'table-missing': return one.isReferred ? ['table-copy', 'action'] : ['table-rebind', ...ofAction];
    case 'version-missing': return ['table-rebind', ...ofAction];
    case 'table-changed': return ['accept', 'table-rebind', 'table-open'];
    case 'column-missing': return one.isReferred ? ['action'] : ['column-rebind', ...(isKeyOrFilter ? [] : ['column-drop']), 'table-open', ...ofAction];
    case 'column-changed': return ['accept', 'table-open', ...ofAction];
    case 'table-map-missing': case 'choice-map-missing': return ['localize', 'bind'];
    case 'choice-missing': return ['choice-copy', 'bind'];
    case 'scope-missing': return ['bind'];
    case 'table-not-read': return ['table-open'];
    case 'table-differs': return ['table-read', 'table-open'];
    default: return [];
  }
}

// why an action cannot run, in the words of the app: what it needs that is not there (its tables' parameters first, then
// what it names itself); the backend's own words when the plan says nothing of it
export function actionBlockedText(plan, action, word) {
  if (!action?.leftOutWhy) return '';
  const say = wordOf(word);
  const paramSet = new Set(['source', 'target'].map((side) => sideOf(action, side).param));
  const found = (plan?.dependList ?? []).filter((one) => (one.effect === 'run' && paramSet.has(one.param)) || (one.actionList ?? []).some((each) => each.id === action.id && (each.effect ?? one.effect) === 'action'));
  if (!found.length) return action.leftOutWhy;
  return found.map((one) => `${one.effect === 'run' ? paramShown(one.param, word) : dependWhatOf(one)}: ${say(DEPEND_KIND_LABEL[one.kind] ?? one.kind)}`).join(say(', '));
}

// the side a dependency is met on, when every action meets it on one side ('' when on both or none)
export const dependSideOf = (one) => ((one.sideList ?? []).length === 1 ? one.sideList[0] : '');

// ---------- what the runs of an execution did (doc/chk_impl.md#what-the-runs-did): its runs, the log,
// the errors met, as the backend tells them from the journal (dmt/check/check_log.py); worded here by
// the kind of a line and its values, so they are said in the language of the app

export const LOG_LEVEL_LIST = ['info', 'warning', 'error'];
export const LOG_LEVEL_LABEL = { info: 'Info', warning: 'Warning', error: 'Error' };
export const LOG_LEVEL_COLOR = { info: 'text.secondary', warning: 'warning.main', error: 'error.main' };
const RUN_END_LABEL = { completed: 'every check action done', paused: 'paused', stopped: 'paused', scope: 'paused', breakpoint: 'paused', failed: 'failed', interrupted: 'ended without saying so' };
export const runEndLabel = (reason) => RUN_END_LABEL[reason] ?? (reason || 'going');
// what an error is about, in a word or two
export const ERROR_KIND_LABEL = { batch: 'A batch', prepare: 'Cutting the batches', connect: 'Asking the workers', worker: 'A worker', requeue: 'A batch given back', crash: 'A crash', run: 'The run', row: 'Rows not judged', step: 'A step',
  action: 'An action', record: 'Records' };

// where a line of the log or an error is: an action and its batch, the workers of a parameter, a worker
export function logWhereText(one, word) {
  const say = wordOf(word);
  if (one.step === 'connect') return say('the workers of {param}', { param: one.param ?? '' });
  if (one.step === 'prepare') return say('{action}, cutting its batches', { action: one.actionName ?? '' });
  if (one.batch !== undefined && one.batch !== null) return say('{action}, batch {index}', { action: one.actionName ?? '', index: Number(one.batch) + 1 });
  if (one.kind === 'worker') return say('the worker {worker}', { worker: one.workerLabel ?? '' });
  if (one.kind === 'row') return say('{action}, its rows', { action: one.actionName ?? '' });
  if (one.kind === 'record') return one.where ?? '';
  if (one.actionName) return one.actionName;
  if (one.kind === 'crash' || one.kind === 'run') return say('the run');
  return one.where ?? '';
}

// a line of the log in words: by its kind and its values; a kind this app does not know, as the file says it
export function logLineText(line, word) {
  const say = wordOf(word);
  const where = logWhereText(line, word);
  const run = line.run ?? '';
  switch (line.kind) {
    case 'made':
      if (!line.versionNumber) return say('Made from {plan}', { plan: line.planName ?? '' });
      return say(line.isUnsaved ? 'Made from {plan}, version {number}, with changes not saved' : 'Made from {plan}, version {number}', { plan: line.planName ?? '', number: line.versionNumber });
    case 'run-start': return say('Run {run} started on {host} (process {pid})', { run, host: line.host ?? '', pid: line.pid ?? '' });
    case 'run-interrupted': return say('Run {run} ended without saying so: the process was killed, or the machine went down', { run });
    case 'worker-list': return say('{count} workers: {list}', { count: line.workerCount ?? 0, list: (line.workerLabelList ?? []).join(', ') });
    case 'worker-down': return say('{worker} does not answer: {error}', { worker: line.workerLabel ?? '', error: line.error ?? '' });
    case 'worker-up': return say('{worker} answers again', { worker: line.workerLabel ?? '' });
    case 'connect-done':
      return say(line.user ? '{param}: {healthy} of {count} workers answer, as {user}' : '{param}: {healthy} of {count} workers answer',
        { param: line.param ?? '', healthy: line.workerHealthy ?? 0, count: line.workerCount ?? 0, user: line.user ?? '' });
    case 'prepare-done': return say(line.batchCount === 1 ? '{action}: {rows} rows in one batch' : '{action}: {rows} rows in {batches} batches', { action: line.actionName ?? '', rows: line.rowCount ?? 0, batches: line.batchCount ?? 0 });
    case 'batch-all-done': return say('{action}: every batch done; {count}', { action: line.actionName ?? '', count: countText(line.count, say) || say('no row') });
    case 'task-fail':
      return say(line.isFinal ? '{where}: failed (attempt {attempt}), given up: {error}' : '{where}: failed (attempt {attempt}), tried again: {error}',
        { where, attempt: line.attempt ?? '', error: line.error ?? '' });
    case 'step-fail': return say('{where}: {error}', { where, error: line.error ?? '' });
    case 'task-requeue': return say('{where}: given back by {worker}, which stopped answering; done again by another worker', { where, worker: line.workerLabel ?? '' });
    case 'pause-request': return line.by ? say('A pause was asked by {by}', { by: line.by }) : say('A pause was asked');
    case 'stop-request': return line.by ? say('A stop was asked by {by}', { by: line.by }) : say('A stop was asked');
    // of a migration execution (dmt/mig/mig_report.py): an action done, with the counts of its records; the execution ended by a person
    case 'action-done': return line.count ? say('{action}: done; {count}', { action: line.actionName ?? '', count: migCountText(line.count, say) }) : say('{action}: done', { action: line.actionName ?? '' });
    case 'exit': return line.note ? say('Ended by a person: {note}', { note: line.note }) : say('Ended by a person');
    case 'run-end':
      return line.error ? say('Run {run} ended: {how}: {error}', { run, how: say(runEndLabel(line.reason)), error: line.error })
        : say('Run {run} ended: {how}', { run, how: say(runEndLabel(line.reason)) });
    default: return line.text ?? '';
  }
}

// the counts of the records of a migration in words: 40 created, 2 the same
export function migCountText(count, word) {
  const say = wordOf(word);
  const text = { created: '{count} created', same: '{count} the same', conflict: '{count} in conflict', failed: '{count} failed' };
  return Object.keys(text).filter((key) => Number(count?.[key] || 0) > 0).map((key) => say(text[key], { count: count[key] })).join(', ') || say('no record');
}

// how a level is counted in a few words: "2 errors · 3 warnings"
export function levelCountText(list, word) {
  const say = wordOf(word);
  const count = (level) => (list ?? []).filter((one) => one.level === level).length;
  const part = [[count('error'), '{count} error', '{count} errors'], [count('warning'), '{count} warning', '{count} warnings']].filter(([number]) => number > 0);
  return part.map(([number, one, many]) => say(number === 1 ? one : many, { count: number })).join(' · ');
}

// what a report file holds beside the report, and why a part of it cannot be opened ('' when it can)
export function reportHeldWhy(report, part, word) {
  const say = wordOf(word);
  if (part === 'plan') return report?.hasPlan ? '' : say('The file was written without the plan: export the report again with it, from the execution.');
  if (part === 'exec') return report?.hasExec ? '' : say('The file was written without the execution: export the report again with it, from the execution.');
  return '';
}

// ---------- a plan made of other plans (CheckPlanCompose.jsx; check/plan/compose/source)

// the plans as the tree actions are chosen from: a plan a folder, its actions under it in their order. An action is
// found by its name and by its two tables (tableText, said after the name of one called otherwise)
export function composeItemListOf(planList) {
  return (planList ?? []).flatMap((plan) => [
    { id: `plan:${plan.id}`, parentId: null, isFolder: true, name: plan.name, partition: plan.partition, isExample: plan.isExample, count: plan.actionList.length },
    ...plan.actionList.map((one) => ({ id: `action:${plan.id}:${one.id}`, parentId: `plan:${plan.id}`, name: one.name, plan: plan.id, action: one.id, partition: plan.partition, kind: one.kind,
      isDisabled: one.isDisabled, isNamed: one.isNamed, tableText: `${one.source.name || one.source.logical} → ${one.target.name || one.target.logical}` })),
  ]);
}

// what was chosen, as the api takes it
export const composeActionListOf = (chosenList) => chosenList.map((one) => {
  const [, plan, ...rest] = one.id.split(':');
  return { plan, action: rest.join(':'), ...(one.name ? { name: one.name } : {}) };
});

// why an action of one data folder cannot be joined with those chosen of another ('' when it can): an example
// instance relates to nothing outside it (doc/dmt_core.md#example-data-is-isolated)
export function composeFolderWhy(partition, folder, word) {
  const isExample = (one) => String(one ?? '').startsWith('example/');
  if (!folder || partition === folder || (!isExample(partition) && !isExample(folder))) return '';
  return wordOf(word)('Example data is kept apart: the actions of an example are joined only with those of the same example.');
}

// ---------- a folder for the execution tool (CheckRunFolder.jsx; check/run-folder/preview)

export const throughKeyOf = (one) => `${one.kind}:${one.id}`;

// why the tool cannot use a connection or a pool, in words: of a pool, the connection it is about named before it
export function throughWhyText(one, word) {
  const say = wordOf(word);
  const bad = one?.kind === 'pool' ? one.connectionList.find((each) => each.why) : null;
  return bad ? `${bad.name}: ${say(bad.why)}` : one?.why ? say(one.why) : '';
}

// a connection or a pool by its name, as the field shows the one chosen: what keeps the tool from using it is under it
export const throughNameText = (one, word) => (one.kind === 'pool' ? wordOf(word)('the pool {name}: {count} connections', { name: one.name, count: one.connectionList.length }) : wordOf(word)('the connection {name}', { name: one.name }));

// the connections and pools a side may be reached through, as a select shows them: those of its database first; one the
// tool cannot use greyed, saying why
export function runFolderThroughOptionList(throughList, word) {
  const say = wordOf(word);
  return (throughList ?? []).map((one) => ({
    value: throughKeyOf(one), disabled: Boolean(one.why),
    label: [throughNameText(one, word), one.isOther ? say('of another database') : '', throughWhyText(one, word)].filter(Boolean).join(' · '),
  }));
}

// what a side is to be reached through as chosen: ready when there is one and the tool can use it
export const isThroughUsable = (side, value) => { const one = side.throughList.find((each) => throughKeyOf(each) === value); return Boolean(one && !one.why); };

// the sign-ins of the connections chosen: how many are kept here (and may go with them), which are typed in the tool
// whatever is chosen (lackList), which are when none goes with them (askedList). An account of both sides is said once
export function runFolderSecretOf(sideList, throughBy) {
  const by = new Map();
  for (const side of sideList ?? []) {
    for (const one of side.throughList.find((each) => throughKeyOf(each) === throughBy[side.side])?.connectionList ?? []) by.set(one.id, one);
  }
  const askedList = [...by.values()].filter((one) => one.secret !== 'none');
  return { keptCount: askedList.filter((one) => one.secret === 'kept').length, lackList: askedList.filter((one) => one.secret !== 'kept'), askedList };
}

// ---------- a plan read as a document (CheckPlanDocument.jsx)

// the pairs of tables a plan checks, from its actions: [{ key, source, target, actionList: [{ id, number, name, kind,
// isDisabled }] }], a pair once however many actions check it, in the order the actions run. A side: { param,
// table (its logical name), name }. A table is one whatever version of it an action reads
export function tablePairListOf(plan) {
  const by = new Map();
  (plan?.actionList ?? []).forEach((action, index) => {
    const [source, target] = ['source', 'target'].map((side) => { const one = sideOf(action, side); return { param: one.param, table: one.table, name: one.name || one.table || '?' }; });
    const key = JSON.stringify([source.param, source.table, target.param, target.table]);
    if (!by.has(key)) by.set(key, { key, source, target, actionList: [] });
    by.get(key).actionList.push({ id: action.id, number: index + 1, name: action.name || '', kind: action.kind ?? 'row-compare', isDisabled: Boolean(action.isDisabled) });
  });
  return [...by.values()];
}

// the files a folder for the execution tool will hold, with what each is, for whoever confirms it: [{ file, kind: config |
// plan | connection, id?, sideList?, name?, url?, user?, secret?, fileName? }], as check/run-folder/write names them.
// said: { folder: { connection, plan } (the folders they go into; none: of a folder there is, known by its config file
// alone), planFileName, fileNameBy: { connection id: the name typed }, isConfig, isConnectionTaken }. A connection of
// both sides is one file; the name of a file gets .yaml when it has no such ending
export const runFolderFileNameOf = (name) => { const said = String(name ?? '').trim(); return /\.ya?ml$/i.test(said) ? said : `${said}.yaml`; };
export function runFolderFileListOf(sideList, throughBy, said = {}) {
  const { folder = null, planFileName = '', fileNameBy = {}, isConfig = true, isConnectionTaken = true } = said;
  const inFolder = (key, name) => (folder?.[key] ? `${folder[key]}/${name}` : name);
  const by = new Map();
  for (const side of isConnectionTaken ? sideList ?? [] : []) {
    for (const one of side.throughList.find((each) => throughKeyOf(each) === throughBy[side.side])?.connectionList ?? []) {
      if (by.has(one.id)) by.get(one.id).sideList.push(side.side);
      else by.set(one.id, { kind: 'connection', id: one.id, sideList: [side.side], name: one.name, url: one.url, user: one.user, secret: one.secret, fileName: runFolderFileNameOf(fileNameBy[one.id] || one.fileName || one.name || one.id) });
    }
  }
  return [...(isConfig ? [{ file: 'config.yaml', kind: 'config' }] : []), { file: inFolder('plan', runFolderFileNameOf(planFileName)), kind: 'plan' },
    ...[...by.values()].map((one) => ({ ...one, file: inFolder('connection', one.fileName) }))];
}

// why a name typed for a file cannot be one ('' when it can): what no file system takes
export function runFolderFileNameWhy(name) {
  const said = String(name ?? '').trim().replace(/\.ya?ml$/i, '');
  if (!said) return 'empty';
  return /[<>:"/\\|?*]/.test(said) || /[ .]$/.test(said) || said === '.' || said === '..' ? 'forbidden' : '';
}
