// What the pages of a migration schema compute from it (doc/dmt_core_mig_schema.md): the processes of
// a column and their words, the rows of a table map (every column of the source table, decided or
// not), the option pairs proposed from names. Pure:
// the views (MigSchema.jsx, MigSchemaDialog.jsx) and the tests use it alike.

// how a column is processed, in the order a reader decides it
export const PROCESS_LIST = ['copy', 'choice', 'const', 'skip', 'undecided'];
export const PROCESS_LABEL = { copy: 'Copy', choice: 'Option set mapping', const: 'Constant', skip: 'Not migrated', undecided: 'Undecided' };
// the tone of a process where it is a chip
export const PROCESS_COLOR = { copy: 'success', choice: 'secondary', const: 'info', skip: 'default', undecided: 'warning' };
export const MATCH_LIST = ['guid', 'key', 'pair'];
export const MATCH_LABEL = { guid: 'The same id', key: 'Found by key', pair: 'N:N associations' };
// what a table found one way may write
export const WRITE_BY_MATCH = { guid: ['create'], key: ['none', 'create'], pair: ['associate'] };
export const WRITE_LABEL = { create: 'Create what is missing', none: 'Write nothing: only found', associate: 'Associate' };
export const ON_MISSING_LIST = ['fail', 'null', 'keep'];
export const ON_MISSING_LABEL = { fail: 'The record fails', null: 'Written empty', keep: 'Kept as it is' };

// The operators of a step, their parameters and a step in words are the ETL module's (etl/etl-op.js,
// doc/dmt_impl_etl_ops.md): one declaration for the migration schema and for the check actions

// ---------- the frozen sides

export function frozenTableOf(schema, side, logical) {
  return (schema?.frozen?.[side]?.tableList ?? []).find((table) => table.logical === logical) ?? null;
}

export function frozenChoiceOf(schema, side, name) {
  return (schema?.frozen?.[side]?.choiceList ?? []).find((choice) => choice.name === name) ?? null;
}

export const NUMBER_TYPE_SET = new Set(['Integer', 'BigInt', 'Decimal', 'Double', 'Money']);

// a value typed for a constant, as the type of its target column wants it
export function constValueOf(text, type) {
  if (type === 'Boolean') return text === true || text === 'true';
  if (NUMBER_TYPE_SET.has(type) || ['Picklist', 'State', 'Status'].includes(type)) return text === '' ? null : Number(text);
  return text;
}

// ---------- the rows of a table map: every entry, and every column of the source no entry names
//   [{ index (of the entry, null: none yet), entry, sourceColumn, targetColumn }]
export function tableMapRowList(schema, map) {
  const source = frozenTableOf(schema, 'source', map.source ?? map.key);
  const target = map.target ? frozenTableOf(schema, 'target', map.target) : null;
  const columnOf = (table, logical) => (table?.columnList ?? []).find((column) => column.logical === logical) ?? null;
  const rowList = (map.columnList ?? []).map((entry, index) => ({ index, entry, sourceColumn: entry.source ? columnOf(source, entry.source) : null, targetColumn: entry.target ? columnOf(target, entry.target) : null }));
  const named = new Set((map.columnList ?? []).map((entry) => entry.source).filter(Boolean));
  for (const column of source?.columnList ?? []) {
    if (!named.has(column.logical)) rowList.push({ index: null, entry: { source: column.logical, process: 'undecided' }, sourceColumn: column, targetColumn: null });
  }
  return rowList;
}

export function processCountOf(map) {
  const out = Object.fromEntries(PROCESS_LIST.map((one) => [one, 0]));
  for (const entry of map.columnList ?? []) out[entry.process ?? 'undecided'] = (out[entry.process ?? 'undecided'] ?? 0) + 1;
  return out;
}

// the options of a source option set paired with those of a target one: the same value, else the same label
export function optionPairPropose(sourceChoice, targetChoice) {
  const targetValue = new Set((targetChoice?.optionList ?? []).map((option) => option.value));
  const byLabel = new Map((targetChoice?.optionList ?? []).map((option) => [String(option.label ?? '').trim().toLowerCase(), option.value]));
  return (sourceChoice?.optionList ?? []).map((option) => {
    if (targetValue.has(option.value)) return { source: option.value, target: option.value };
    const label = String(option.label ?? '').trim().toLowerCase();
    return { source: option.value, target: byLabel.has(label) ? byLabel.get(label) : null };
  });
}

// the problems of one table map, or of one option set mapping (mig-schema/check words them "table {source} · …")
export const problemListOfTable = (problemList, source) => (problemList ?? []).filter((one) => one.where === `table ${source}` || one.where.startsWith(`table ${source} · `));
export const problemListOfChoice = (problemList, key) => (problemList ?? []).filter((one) => one.where === `option set mapping ${key}`);

// the default tables of concern of a new schema: the custom tables of the source the target has by name
export function tableConcernDefault(sourceTableList, targetTableList) {
  const target = new Set((targetTableList ?? []).map((one) => one.logical));
  const custom = (sourceTableList ?? []).filter((one) => one.isCustom && !one.isIntersect).map((one) => one.logical);
  const both = custom.filter((logical) => target.has(logical));
  return both.length ? both : custom;
}
