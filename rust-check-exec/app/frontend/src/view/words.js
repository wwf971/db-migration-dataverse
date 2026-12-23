import { said, t } from '../i18n.js';

// The words of what a check holds, said the same wherever they are drawn: what an action is, what became
// of a row, where an action stands. English here (the keys of i18n-ja.js); t() says them in the language shown.

// what an action checks: 件数比較 / データ比較
export const KIND_LABEL = { 'row-count': 'Count comparison', 'row-compare': 'Data comparison' };

// what became of a row, with the color it is drawn in (a color of the theme)
export const OUTCOME_LIST = [
  { id: 'same', label: 'Same', color: 'success.main' },
  { id: 'different', label: 'Different', color: 'warning.main' },
  { id: 'missing', label: 'Missing', color: 'error.main' },
  { id: 'ambiguous', label: 'Ambiguous', color: 'error.main' },
  { id: 'failed', label: 'Not judged', color: 'error.main' },
];
export const OUTCOME_BY_ID = Object.fromEntries(OUTCOME_LIST.map((one) => [one.id, one]));
// the outcomes whose rows are listed: every row that is not the same
export const OUTCOME_PROBLEM_LIST = OUTCOME_LIST.filter((one) => one.id !== 'same');

// where an action stands
export const STATE_LABEL = { pending: 'Not run yet', running: 'Running', done: 'Done', failed: 'Failed', stopped: 'Stopped' };
// what a running action does now
export const PHASE_LABEL = {
  prepare: 'Asking the two tables of the databases, cutting the batches',
  index: 'Reading the target table once, to find rows by their key',
  batches: 'Checking the rows, batch by batch',
  merge: 'Writing the result of the action',
  export: 'Writing the Excel workbook of its rows with problems',
};

// the tone of an action in the bar of the run: what its segment is filled with
export function actionTone(action) {
  if (action.state === 'running') return 'running';
  if (action.state === 'failed') return 'failed';
  if (action.state === 'stopped') return 'stopped';
  if (action.state === 'done') return action.isClean ? 'clean' : 'unclean';
  return 'pending';
}

// the states of a batch as a block of the map of an action's batches (BlockMap of the kit, as the
// Migration check draws them): where the engine says it is, a done one with rows that are not the same apart
export const BATCH_STATE_LIST = [
  { id: 'pending', label: 'waiting', tone: 'slate', look: 'outline' },
  { id: 'running', label: 'going', tone: 'blue', look: 'pulse' },
  { id: 'clean', label: 'done, every row the same', tone: 'green', look: 'fill' },
  { id: 'problem', label: 'done, with rows that are not the same', tone: 'amber', look: 'stripe' },
  { id: 'retry', label: 'failed, to be tried again', tone: 'red', look: 'soft' },
  { id: 'failed', label: 'failed', tone: 'red', look: 'fill' },
  { id: 'stopped', label: 'stopped', tone: 'slate', look: 'soft' },
];

export function batchStateOf(batch) {
  // waiting again after an attempt failed: its wait (2 s, 4 s, …), then the next free worker takes it before the later ones
  if (batch.state === 'pending' && (batch.error || (batch.attemptList ?? []).some((one) => one.state === 'failed'))) return 'retry';
  if (batch.state !== 'done') return ['running', 'failed', 'stopped'].includes(batch.state) ? batch.state : 'pending';
  const count = batch.count ?? {};
  return OUTCOME_PROBLEM_LIST.some((one) => Number(count[one.id] ?? 0) > 0) ? 'problem' : 'clean';
}

// the name a person knows a column of an action by, as the plan describes its table (the display name
// of the target column, else of the source one); '' when the plan gives none
export function columnNameOf(action, logical) {
  const ruleList = action?.spec?.columnList ?? [];
  const rule = ruleList.find((one) => one.target === logical) ?? ruleList.find((one) => one.source === logical);
  const name = !rule ? '' : rule.target === logical ? rule.targetName : rule.sourceName;
  return name && name !== logical ? name : '';
}

// a column in one line: its display name, its logical name after it
export const columnText = (action, logical) => {
  const name = columnNameOf(action, logical);
  return name ? `${name} (${logical})` : String(logical ?? '');
};

// whence the workers of a connection come (core throughput.rs: said | hint | default)
export const workerFromSaid = (from) => ({ said: 'said', hint: 'as the database recommends', default: 'the default' }[from] ?? from ?? '');

export const TONE_COLOR = { pending: 'action.disabledBackground', running: 'info.main', clean: 'success.main', unclean: 'warning.main', failed: 'error.main', stopped: 'text.disabled' };

// a hash as a person reads it: its first 12 characters
export const hashShort = (hash) => String(hash ?? '').slice(0, 12);

// a count with its thousands apart: 1,234,567
export const numberText = (value) => (value === null || value === undefined ? '–' : Number(value).toLocaleString('en-US'));

// the name of a path: what comes after its last separator
export const pathName = (path) => String(path ?? '').split(/[\\/]/).filter(Boolean).pop() ?? '';

// a path cut at its start, so its end (what tells it apart) stays in sight
export const pathTail = (path, most = 64) => {
  const text = String(path ?? '');
  return text.length <= most ? text : `…${text.slice(text.length - most + 1)}`;
};

// the operators of a value, as the core labels them (rust-common/etl/src/op.rs): what a step that refused a value is called
const OP_LABEL = {
  trim: 'Trim spaces', 'collapse-space': 'Collapse spaces', lower: 'Lower case', upper: 'Upper case', 'half-width': 'Full-width to half-width', 'full-width': 'Half-width to full-width',
  nfkc: 'Unify compatible characters', digits: 'Digits only', replace: 'Replace', truncate: 'Cut to a length', format: 'Format', upn: 'DOMAIN\\user as user@domain', round: 'Round',
  'date-only': 'Date only', string: 'As text', number: 'As a number', integer: 'As a whole number', 'null-if-empty': 'Empty as nothing', default: 'A value when empty', const: 'Always a value',
  'check-length': 'Refuse a longer text', 'check-required': 'Refuse an empty value', map: 'Map values', lookup: 'A column of its record', 'option-label': 'The label of the option',
};

const valueShown = (value) => (value === null || value === undefined ? '–' : typeof value === 'object' ? JSON.stringify(value) : String(value));

// Why a row was not judged, in the language shown: by its cause and what the cause concerns
// (doc/chk_impl_action.md#a-row-not-judged); a row saying no cause says its reason as the core wrote it
export function notJudgedSaid(row, action) {
  const step = row.step ? row.step.name || said(OP_LABEL[row.step.op] ?? row.step.op ?? '') : '';
  const about = { column: row.column ? columnText(action, row.column) : '', value: valueShown(row.value), step, columns: (row.columnList ?? []).map((one) => columnText(action, one)).join(', '), record: row.record ?? '', table: row.table ?? '' };
  if (row.cause === 'key-not-made') return t('Its key could not be made: {column} = {value}, refused by {step}', about);
  if (row.cause === 'key-empty') return t('Its key is empty: {columns}', about);
  if (row.cause === 'step-refused') return t('A step refused its value: {column} = {value}, refused by {step}', about);
  if (row.cause === 'record-not-found') return t('A record its lookup refers to is not there: {record} in {table} ({column})', about);
  if (row.cause === 'row-gone') return t('Not in the source any more');
  return row.reason ?? '';
}
