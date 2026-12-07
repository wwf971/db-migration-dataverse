// The plugin Query in the app (doc/dmt_impl_plugin_query.md#in-the-app): its words, and what its pages
// compute of what the backend answers. Nothing is drawn here.
//
//   queryDraftOf(query), queryIsDirty(query, draft)   what is being written of a query, and whether it differs from what is kept
//   resultColumnList(result)                           the columns of a result as a table draws them
//   cellShown(row, column), cellHeld(row, column)      a value as the database shows it, and as it holds it
//   resultStateText(result, word)                      what a result says of itself in a line
export const QUERY_KIND = { plugin: 'plugin.query', query: 'plugin.query.query', result: 'plugin.query.result' };
export const LANGUAGE_LABEL = { sql: 'SQL', fetchxml: 'FetchXML' };
export const LANGUAGE_WHAT = {
  sql: 'A SELECT statement. It is written as a FetchXML query when it runs: what FetchXML cannot say is said before anything is sent.',
  fetchxml: 'A FetchXML query, sent as it is written.',
};
export const LANGUAGE_CODE = { sql: 'sql', fetchxml: 'xml' };
// the rows a run reads at most: 0 is every row the query answers
export const ROW_MAX_LIST = [100, 1000, 10000, 100000, 0];
export const rowMaxLabel = (value, word) => (Number(value) === 0 ? word('Every row') : word('{count} rows', { count: Number(value).toLocaleString('en-US') }));
export const STATE_LABEL = { running: 'Running', done: 'Done', failed: 'Failed', cancelled: 'Stopped', interrupted: 'Interrupted' };
export const STATE_STATUS = { running: 'running', done: 'completed', failed: 'failed', cancelled: 'stopped', interrupted: 'interrupted' };
// the types of column whose values are numbers a reader compares: aligned at the right
const NUMBER_TYPE_SET = new Set(['Integer', 'BigInt', 'Decimal', 'Double', 'Money']);
const NUMBER_AGGREGATE_SET = new Set(['count', 'countcolumn', 'sum', 'avg']);

// what a page writes of a query: the keys a person changes on it
export const DRAFT_KEY_LIST = ['text', 'language', 'rowMax', 'database'];
export const queryDraftOf = (query) => ({ text: query?.text ?? '', language: query?.language ?? 'sql', rowMax: query?.rowMax ?? 1000, database: query?.database?.id ?? '' });
export const queryIsDirty = (query, draft) => { const kept = queryDraftOf(query); return DRAFT_KEY_LIST.some((key) => kept[key] !== draft[key]); };
// a draft as the apis take a query: its database a reference by id (the backend writes the name it has now)
export const draftAsQuery = (draft, name = '') => ({ name, text: draft.text, language: draft.language, rowMax: draft.rowMax, ...(draft.database ? { database: { type: 'database', id: draft.database } } : {}) });
export const draftAsPatch = (draft) => ({ text: draft.text, language: draft.language, rowMax: draft.rowMax, database: draft.database ? { type: 'database', id: draft.database } : null });

export const columnIsNumber = (column) => NUMBER_TYPE_SET.has(column.type) || NUMBER_AGGREGATE_SET.has(column.aggregate);

// a value as a cell says it: nothing as nothing, yes and no as words of the database, the rest as text
export function valueText(value) {
  if (value === undefined || value === null) return '';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'number') return Number.isInteger(value) ? String(value) : String(value);
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

// what the database shows for a value (the label of an option, the name of what a lookup refers to), else the value
// (a text that says nothing, the name of a record that has none, gives way to the value)
export const cellShown = (row, column) => valueText(row?.t?.[column.key]) || valueText(row?.v?.[column.key]);
export const cellHeld = (row, column) => valueText(row?.v?.[column.key]);
// whether what is shown is not what is held (said beside it where a row is read whole)
export const cellIsLabelled = (row, column) => valueText(row?.t?.[column.key]) !== '' && valueText(row.t[column.key]) !== valueText(row?.v?.[column.key]);

// what a result says of itself in a line: how many rows of how many columns, and whether more follow
export function resultCountText(result, word) {
  const rowText = word('{count} rows', { count: Number(result?.rowCount ?? 0).toLocaleString('en-US') });
  const columnText = word('{count} columns', { count: (result?.columnList ?? []).length });
  return result?.isMore ? word('{rows} · {columns} · more rows follow: a run reads {max} at most', { rows: rowText, columns: columnText, max: Number(result.query?.rowMax ?? 0).toLocaleString('en-US') })
    : word('{rows} · {columns}', { rows: rowText, columns: columnText });
}

// how far a running result is
export function progressText(result, word) {
  const progress = result?.progress;
  if (!progress) return word('Starting the run…');
  return progress.total ? word('{done} of at most {total} rows read', { done: Number(progress.done ?? 0).toLocaleString('en-US'), total: Number(progress.total).toLocaleString('en-US') })
    : word('{done} rows read', { done: Number(progress.done ?? 0).toLocaleString('en-US') });
}

// the problems of a translation in the order of the text, the errors first among those of one place
export const problemListSorted = (problemList) => [...(problemList ?? [])].sort((one, two) => (one.offset ?? 0) - (two.offset ?? 0) || (one.level === 'error' ? -1 : 1));
export const PROBLEM_TONE = { error: 'error.main', warning: 'warning.main', note: 'text.secondary' };
