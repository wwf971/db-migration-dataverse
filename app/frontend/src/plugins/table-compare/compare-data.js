// The plugin Table comparison in the app (doc/dmt_impl_plugin_table_compare.md#in-the-app): its words, and what
// its pages compute of what the backend answers. Nothing is drawn here.
//
//   comparisonNameOf(comparison, word)      the name a comparison is shown by: its own, else its two tables
//   SET_LIST, SET_LABEL, SET_WHAT, …        what became of a row: the sets of rows of a result
//   countOf(result, set)                    how many rows of a set a result holds
//   comparedColumnList(result)              the pairs of columns the rows of a result are shown by
//   rowColumnList(result, set)              the columns of the table of a set: [{ key, title, sub, side, column }]
//   rowCellOf(row, column), rowIsDiff(row, column)
//   rowDetailList(result, row)              a row read whole: every column read of either side, a line each
//   resultSummaryText(result, word), progressText(result, word)
import { diffWhyText } from '../../shared/diff-why.js';
export const COMPARE_KIND = { plugin: 'plugin.table-compare', comparison: 'plugin.table-compare.comparison', result: 'plugin.table-compare.result' };
export const SIDE_LIST = ['source', 'target'];
export const SIDE_LABEL = { source: 'Source', target: 'Target' };

// what became of a row, in the order a result shows them: what is not the same first
export const SET_LIST = ['different', 'source-only', 'target-only', 'ambiguous', 'failed', 'same'];
export const SET_PROBLEM_LIST = ['different', 'source-only', 'target-only', 'ambiguous', 'failed'];
export const SET_LABEL = { same: 'The same', different: 'Different', 'source-only': 'Only in the source', 'target-only': 'Only in the target', ambiguous: 'Several rows for one key', failed: 'Not judged' };
export const SET_WHAT = {
  same: 'Rows of the source whose row was found in the target, every compared column the same.',
  different: 'Rows of the source whose row was found in the target, and a compared column differs.',
  'source-only': 'Rows of the source that no row of the target is the row of.',
  'target-only': 'Rows of the target that no row of the source is the row of.',
  ambiguous: 'Rows of the source whose key several rows of the target have: no one row to compare with.',
  failed: 'Rows that could not be judged, with why.',
};
export const SET_EMPTY = {
  same: 'No row is the same on both sides.', different: 'No row differs.', 'source-only': 'No row is in the source alone.', 'target-only': 'No row is in the target alone.',
  ambiguous: 'No key is held by several rows of the target.', failed: 'Every row could be judged.',
};
// the count of each set in a result (backend compare_store.py COUNT_KEY_BY_SET)
export const SET_COUNT_KEY = { same: 'same', different: 'different', 'source-only': 'sourceOnly', 'target-only': 'targetOnly', ambiguous: 'ambiguous', failed: 'failed' };
// the color of the count of a set when it is not zero (a color of the theme)
export const SET_COLOR = { same: 'success.main', different: 'warning.main', 'source-only': 'info.main', 'target-only': 'info.main', ambiguous: 'warning.main', failed: 'error.main' };
// which sides a row of a set has
export const SET_SIDE = { same: ['source', 'target'], different: ['source', 'target'], failed: ['source', 'target'], 'source-only': ['source'], ambiguous: ['source'], 'target-only': ['target'] };

export const STATE_LABEL = { running: 'Running', done: 'Done', failed: 'Failed', cancelled: 'Stopped', interrupted: 'Interrupted' };
export const STATE_STATUS = { running: 'running', done: 'completed', failed: 'failed', cancelled: 'stopped', interrupted: 'interrupted' };

const numberText = (value) => Number(value ?? 0).toLocaleString('en-US');

export const tableLabelOf = (table) => (table ? (table.name && table.name !== table.logical ? `${table.name} (${table.logical})` : table.logical ?? '') : '');

// the name a comparison is shown by: its own, else its two tables, else that it has none yet
export function comparisonNameOf(comparison, word = (text) => text) {
  if (comparison?.nameShown) return comparison.nameShown;
  if (comparison?.name) return comparison.name;
  const side = (name) => { const table = comparison?.action?.[name]?.table; return table?.name || table?.logical || ''; };
  return side('source') || side('target') ? `${side('source') || '…'} → ${side('target') || '…'}` : word('Not named yet');
}

export const countOf = (result, set) => Number(result?.count?.[SET_COUNT_KEY[set]] ?? 0);
// the set a result shows first: the first that is not the same and has rows, else the same
export const setFirstOf = (result) => SET_PROBLEM_LIST.find((set) => countOf(result, set) > 0) ?? 'same';
export const problemCountOf = (result) => SET_PROBLEM_LIST.reduce((sum, set) => sum + countOf(result, set), 0);

// how a result found the row of a row: by its id, or by a key (its columns)
export function identifyTextOf(result, word) {
  const identify = result?.spec?.identify;
  if (identify?.by !== 'key') return word('The same id');
  const columns = (identify.columnList ?? []).map((one) => (one.source === one.target ? one.source : `${one.source} → ${one.target}`)).join(', ');
  return word('Key: {columns}', { columns });
}

// The pairs of columns the rows of a result are shown by: the primary names first (when read and not
// compared), then the columns compared. { source?, target?, isName? }
export function comparedColumnList(result) {
  const spec = result?.spec ?? {};
  const out = (spec.columnList ?? []).filter((column) => column.judge !== 'ignore').map((column) => ({ source: column.source ?? null, target: column.target ?? null }));
  const nameOf = (side) => result?.table?.[side]?.primaryName ?? null;
  const first = {
    source: nameOf('source') && (spec.readSource ?? []).includes(nameOf('source')) && !out.some((one) => one.source === nameOf('source')) ? nameOf('source') : null,
    target: nameOf('target') && (spec.readTarget ?? []).includes(nameOf('target')) && !out.some((one) => one.target === nameOf('target')) ? nameOf('target') : null,
  };
  return first.source || first.target ? [{ ...first, isName: true }, ...out] : out;
}

export function valueText(value) {
  if (value === undefined || value === null) return '';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

// a value of a row of a side as a cell says it: what it holds; of a lookup read with its name, the name
// (its id beside it where a row is read whole: isIdShown)
export function sideValueText(row, logical, isIdShown = false) {
  if (!row || !logical) return '';
  const held = row[logical];
  const name = row[`${logical}@name`];
  if (name !== undefined && name !== null && name !== '' && held !== undefined && held !== null && held !== '') return isIdShown ? `${name} (${held})` : String(name);
  return valueText(held);
}

// what differs in a row, by the column the check names it by (the column of the target of its rule, else of the source)
export const diffByColumn = (row) => Object.fromEntries((row?.diff ?? []).map((one) => [String(one.column), one]));
export const pairDiffOf = (row, pair) => diffByColumn(row)[pair.target ?? pair.source] ?? null;

// The columns of the table of a set, after the number of the row: its id, what the set says of it (the columns
// that differ, why, how many rows of the target), then a column a column shown of each side it has
export function rowColumnList(result, set) {
  const isByKey = result?.spec?.identify?.by === 'key';
  const sideList = SET_SIDE[set] ?? [];
  const out = [{ key: 'id', title: 'Row id', kind: 'id' }];
  if (sideList.length === 2 && isByKey) out.push({ key: 'targetId', title: 'Row id of the target', kind: 'targetId' });
  if (isByKey) out.push({ key: 'key', title: 'Key', kind: 'key' });
  if (set === 'different') out.push({ key: 'diff', title: 'Columns that differ', kind: 'diff' });
  if (set === 'failed' || set === 'target-only') out.push({ key: 'reason', title: 'Why', kind: 'reason' });
  if (set === 'ambiguous') out.push({ key: 'targetCount', title: 'Rows of the target with this key', kind: 'targetCount' });
  for (const pair of comparedColumnList(result)) {
    for (const side of sideList) {
      if (!pair[side]) continue;
      out.push({ key: `${side}:${pair[side]}`, title: pair[side], sub: sideList.length === 2 ? SIDE_LABEL[side] : '', kind: 'value', side, column: pair[side], pair });
    }
  }
  return out;
}

export function rowCellOf(row, column) {
  if (column.kind === 'value') return sideValueText(row?.[column.side], column.column);
  if (column.kind === 'diff') return (row?.diff ?? []).map((one) => one.column).join(', ');
  if (column.kind === 'targetCount') return row?.targetCount ? numberText(row.targetCount) : '';
  return valueText(row?.[column.key]);
}

export const rowIsDiff = (row, column) => column.kind === 'value' && Boolean(pairDiffOf(row, column.pair));

// A row read whole: a line a pair of columns compared (what each side holds, whether it differs, and what the
// two were held together as when their values went through steps), then a line for whatever else was read of
// either side (a column of the key or of a condition: read, not compared)
export function rowDetailList(result, row) {
  const pairList = comparedColumnList(result);
  const out = pairList.map((pair) => {
    const diff = pairDiffOf(row, pair);
    return { key: `${pair.source ?? ''}>${pair.target ?? ''}`, source: pair.source, target: pair.target, sourceText: sideValueText(row?.source, pair.source, true), targetText: sideValueText(row?.target, pair.target, true),
      isCompared: !pair.isName, isDiff: Boolean(diff), part: diff?.part ?? '', why: diff ? diffWhyText(diff) : '', expected: diff && diff.expected !== undefined ? valueText(diff.expected) : '', actual: diff && diff.actual !== undefined ? valueText(diff.actual) : '' };
  });
  const seen = { source: new Set(pairList.map((pair) => pair.source).filter(Boolean)), target: new Set(pairList.map((pair) => pair.target).filter(Boolean)) };
  for (const side of SIDE_LIST) {
    for (const logical of Object.keys(row?.[side] ?? {})) {
      if (logical.includes('@') || seen[side].has(logical) || logical === result?.table?.[side]?.primaryId) continue;
      out.push({ key: `${side}:${logical}`, source: side === 'source' ? logical : null, target: side === 'target' ? logical : null, sourceText: side === 'source' ? sideValueText(row.source, logical, true) : '',
        targetText: side === 'target' ? sideValueText(row.target, logical, true) : '', isCompared: false, isDiff: false, part: '', expected: '', actual: '' });
    }
  }
  return out;
}

// what a result says of itself in a line
export function resultSummaryText(result, word) {
  if (!result?.count || result.count.read === undefined) return '';
  const partList = SET_LIST.filter((set) => countOf(result, set) > 0).map((set) => `${word(SET_LABEL[set])} ${numberText(countOf(result, set))}`);
  return word('{count} rows of the source read', { count: numberText(result.count.read) }) + (partList.length ? ` · ${partList.join(' · ')}` : '');
}

// how far a running result is
export function progressText(result, word) {
  const progress = result?.progress;
  if (!progress) return word('Starting the run…');
  if (progress.total) return word('{done} of {total} batches compared', { done: numberText(progress.done), total: numberText(progress.total) });
  if (progress.text === 'reading the target table') return word('{done} rows of the target read', { done: numberText(progress.done) });
  return word('Cutting the source table into batches…');
}

// the problems of a comparison that are about its databases (said in its basics), and those that keep it from running
export const DATABASE_PROBLEM_TEXT = {
  'database-none': { source: 'The database the source table is read from is not chosen yet.', target: 'The database the target table is read from is not chosen yet.' },
  'database-missing': { source: 'The source database {name} is not here any more: choose another (the comparison is kept as it is).', target: 'The target database {name} is not here any more: choose another (the comparison is kept as it is).' },
  'database-unreached': { source: 'The source database {name} is reached by no connection yet: give it one on its page.', target: 'The target database {name} is reached by no connection yet: give it one on its page.' },
};
export const problemIsOfDatabase = (problem) => problem.code in DATABASE_PROBLEM_TEXT;
export const databaseProblemText = (problem, word) => word(DATABASE_PROBLEM_TEXT[problem.code]?.[problem.side] ?? problem.message, { name: problem.name ?? '' });
export const errorCountOf = (comparison) => (comparison?.problemList ?? []).filter((one) => one.level === 'error').length;
export const comparisonStatusOf = (comparison) => ((comparison?.problemList ?? []).some((one) => one.level === 'error') ? 'failed' : (comparison?.problemList ?? []).length ? 'warning' : '');
