// What the pages of the tool Data check compute from what the backend answers (doc/chk_impl_ui.md):
// the ways a column is compared and the outcomes of a row with their words and tones, a rule and a
// key in words, the state of an execution, its batches as blocks. Pure: the views (CheckPlan.jsx,
// CheckExec.jsx, CheckPlanDialog.jsx) and the tests use it alike.
import { ETL_OP_BY, filterText, stepListIsAbandoned, stepListText } from '../etl/etl-op.js';
import { wordListOf } from '../components/name-match.js';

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
export const IDENTIFY_BY_LIST = ['guid', 'key'];
export const IDENTIFY_LABEL = { guid: 'The same id', key: 'Found by key' };
export const LOOKUP_BY_LIST = ['id', 'name'];
export const LOOKUP_BY_LABEL = { id: 'The same record: the same id', name: 'The same name, whatever the ids' };
export const CHOICE_BY_LIST = ['value', 'label', 'map'];
export const CHOICE_BY_LABEL = { value: 'The same option value', label: 'The same label', map: 'Through an option set mapping' };
export const CHOICE_MAP_FROM_LABEL = { plan: 'A mapping of the plan', schema: 'A mapping of a migration schema', inline: 'Its own mapping' };
// a value of the source the option set mapping has no pair for: what the comparison does with it
export const CHOICE_ON_MISSING_LABEL = { fail: 'The row cannot be judged', null: 'Compared as empty', keep: 'Compared as it is' };
// where the rules of an action are from, when they are its own (those of a table map are said with the name of the map)
export const RULE_FROM_LABEL = { inline: 'written in the action' };

// what became of a source row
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
    const source = stepListText(rule.stepList, word) || word('The same value');
    return rule.targetStepList?.length ? `${source}  ＝  ${stepListText(rule.targetStepList, word)} (${word('target')})` : source;
  }
  if (compare === 'lookup') {
    const lookup = rule.lookup ?? {};
    if (lookup.by === 'name') return word('The same name, whatever the ids');
    return lookup.isNameChecked ? word('The same record: the same id and the same name') : word('The same record: the same id');
  }
  const choice = rule.choice ?? {};
  if (choice.by === 'label') return word('The same label');
  if (choice.by === 'map') return `${word('Through an option set mapping')}${choice.name || choiceMapName(choice.map) ? `: ${choice.name || choiceMapName(choice.map)}` : ''}`;
  return word('The same option value');
}

// ---------- an action found among many (the list Actions of a plan, Find an action… of its scenes)

// what an action is found by: its name, its two tables by the name people read and by their logical
// name, the parameters they are of, what it checks
export function actionSearchText(action, word = (text) => text) {
  const side = (key) => [action.resolved?.[key]?.table?.name, action[key]?.table, action[key]?.param];
  return [action.resolved?.name, action.name, ...side('source'), ...side('target'), word(ACTION_KIND_LABEL[action.kind] ?? action.kind ?? '')].filter(Boolean).join(' ').toLowerCase();
}

// the actions holding every word typed, in the order they run (every action when nothing is typed)
export function actionListFind(actionList, text, word = (one) => one) {
  const wordList = wordListOf(text);
  if (wordList.length === 0) return actionList ?? [];
  return (actionList ?? []).filter((action) => { const hay = actionSearchText(action, word); return wordList.every((one) => hay.includes(one)); });
}

// how a row of the source finds its row of the target, in words
export function identifyText(identify, word = (text) => text) {
  if (!identify || identify.by !== 'key') return word('The same id');
  const columnList = (identify.columnList ?? []).map((one) => {
    const step = stepListText(one.stepList, word);
    return `${one.source}${step ? ` (${step})` : ''} ＝ ${one.target}`;
  });
  return `${word('Found by key')}: ${columnList.join(', ')}`;
}

export const filterWords = (filter, word = (text) => text) => filterText(filter, { word });
// the rows a filter keeps, as a page shows it: the filter in the language shown; the words the backend
// wrote (text) where a result carries only them; every row when there is no filter
export const filterShownOf = (filter, text, word = (one) => one) => filterWords(filter, word) || text || word('every row');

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
  { id: 'failed', label: 'failed', tone: 'red', look: 'fill' },
];

// batch: { state, result?: { count } } of an execution, or { state, count } of a receipt
export function batchStateOf(batch) {
  if (batch.state !== 'done') return ['running', 'failed'].includes(batch.state) ? batch.state : 'pending';
  const count = batch.count ?? batch.result?.count ?? {};
  if (count.sourceCount !== undefined) return count.sourceCount === count.targetCount ? 'clean' : 'problem';
  return problemCountOf(count) > 0 ? 'problem' : 'clean';
}

// the blocks of the map of an execution: a group per action, a block per batch
export function checkBlockMap(actionList, word = (text) => text) {
  return [{
    id: 'batches',
    groupList: (actionList ?? []).map((action) => ({
      id: action.id, label: action.name, note: action.summary ? undefined : word(ACTION_STATE_LABEL[action.state] ?? action.state),
      emptyText: action.state === 'failed' ? 'failed before its batches were cut' : action.state === 'preparing' ? 'cutting its batches' : 'not started',
      blockList: (action.batchList ?? []).map((batch) => {
        const count = batch.count ?? batch.result?.count ?? {};
        return {
          id: String(batch.index), state: batchStateOf(batch), title: word('Batch {index} of {count}', { index: batch.index + 1, count: action.batchList.length }),
          fieldList: [{ label: 'Rows', value: batch.rowCount ?? count.read }, { label: 'Filtered out', value: count.filtered || undefined },
            ...OUTCOME_LIST.map((key) => ({ label: OUTCOME_LABEL[key], value: count[key] || undefined })), { label: 'Error', value: batch.error ? String(batch.error).slice(0, 200) : undefined }],
        };
      }),
    })),
  }];
}

// what differs in a row, one line per column: [{ column, text }]
export function diffLineList(diff, word = (text) => text) {
  return (diff ?? []).map((one) => {
    const shown = (value) => (value === null || value === undefined || value === '' ? '–' : String(value));
    const source = one.expected !== undefined ? `${shown(one.source)} → ${shown(one.expected)}` : shown(one.source);
    const target = one.actual !== undefined ? `${shown(one.target)} → ${shown(one.actual)}` : shown(one.target);
    return { column: one.part === 'name' ? `${one.column} (${word('name')})` : one.column, source, target };
  });
}

// a row of an outcome list in one text, for a detail cell
export function outcomeDetailText(row, word = (text) => text) {
  if (row.reason) return row.reason;
  if (row.outcome === 'ambiguous') return word('{count} rows of the target have the key {key}', { count: row.targetCount ?? (row.targetIdList ?? []).length, key: row.key ?? '' });
  if (row.outcome === 'missing' && row.key) return word('no row of the target has the key {key}', { key: row.key });
  return diffLineList(row.diff, word).map((one) => `${one.column}: ${one.source} / ${one.target}`).join(' · ');
}

// the operator labels of the scenes, in the language shown: word('op:trim', 'trim')
export const opWordOf = (word) => (id, text) => (String(id).startsWith('op:') ? word(ETL_OP_BY[text]?.label ?? text) : word(text));
