// The rows of an action that are not the same, side by side (doc/chk_impl_ui.md#side-by-side): what the
// backend answers of a page of rows (sideBySide of check/exec/outcome/list: backend/dmt/check/check_sides.py)
// put into the tables of PairedTables (src/shared/), in words. Pure: tests/check.test.mjs.
//
//   sidesTablesOf(sides, word)   { leftTitle, rightTitle, headTitle, columnList, groupList }
//
// The row of the source at the left, the rows of the target it found at the right; the columns of its key
// first (what it was looked for with), then those compared in which a row of the page has something wrong.
// A group is joined by a line in the color of its outcome: one row of the target (different, or not judged
// with its row), several (ambiguous: each judged against it, said under its id), none (missing: its place
// said empty, dashed). A cell: a value that differs, red, what it became after its steps under it; a value a
// step refused, or a record not there, amber; ＝ where it is known the same; nothing where nothing is known.
import { visibleWhitespace } from '../shared/visible-whitespace.js';
import { diffWhyText } from './check-pipeline.js';
import { NOT_JUDGED_CAUSE_LABEL, OUTCOME_COLOR, OUTCOME_SHORT } from './check-data.js';

const KEY_WIDTH = 130;
const COLUMN_WIDTH = 150;

export function sidesValueText(value, word) {
  if (value === null || value === undefined || value === '') return word('(empty)');
  if (typeof value === 'object') return JSON.stringify(value);
  return visibleWhitespace(String(value));
}

function cellOf(cell, word) {
  if (!cell) return null;
  const shown = (value) => sidesValueText(value, word);
  switch (cell.state) {
    case 'value':
      return { text: shown(cell.value) };
    case 'same':
      return { text: '＝', isDim: true, title: word('The same as the other side') };
    case 'differ': {
      const sub = cell.after !== undefined ? `→ ${shown(cell.after)}` : cell.part === 'record' ? word('The record it refers to') : undefined;
      // the kind of the difference, whichever way the column is compared: under the pointer
      const titleParts = [shown(cell.value), cell.part === 'name' ? word('Its name') : sub, cell.why ? diffWhyText(cell, word) : ''].filter(Boolean);
      return { text: shown(cell.value), sub, tone: 'error', ...(cell.why ? { title: titleParts.join('\n') } : {}) };
    }
    case 'refused':
      return { text: shown(cell.value), sub: cell.step ? word('Refused by step {index}: {op}', { index: (cell.step.index ?? 0) + 1, op: cell.step.name || cell.step.op || '' }) : word('A step refused it'), tone: 'warning' };
    case 'not-found':
      return { text: shown(cell.value), sub: cell.table ? word('Not in {table}', { table: cell.table }) : word('The record is not there'), tone: 'warning' };
    case 'empty':
      return { text: word('(empty)'), sub: word('Empty: the row was not looked for'), tone: 'warning' };
    default:
      return { text: shown(cell.value) };
  }
}

function rowOf(row, keyList, word) {
  const cellBy = {};
  for (const key of keyList) cellBy[key.id] = cellOf(row.keyBy?.[key.id], word);
  for (const [id, cell] of Object.entries(row.cellBy ?? {})) cellBy[id] = cellOf(cell, word);
  return { id: row.id, head: row.id ?? '–', cellBy };
}

// a row of the target an ambiguous row found, as it would be if it were its row
function candidateSaid(target, word) {
  const part = [];
  if (target.outcome === 'same') part.push(word('Would be the same'));
  else if (target.outcome === 'different') part.push(word('Would differ in {count}', { count: Object.values(target.cellBy ?? {}).filter((cell) => cell.state === 'differ').length }));
  else if (target.outcome === 'failed') part.push(word('Could not be judged'));
  else if (target.outcome === 'missing') part.push(word('Not there when read'));
  if (target.isFilteredTarget) part.push(word('left out by the conditions of the target'));
  return { headSub: part.join(' · ') || undefined, tone: target.outcome === 'same' && !target.isFilteredTarget ? 'success' : undefined, isDim: Boolean(target.isFilteredTarget) };
}

function emptySaid(group, by, word) {
  if (group.outcome === 'missing') return by === 'guid' ? word('No row of the target has its id') : word('No row of the target has the values of its key');
  if (group.cause === 'row-gone') return word('Not in the source any more');
  if (group.cause === 'key-empty' || group.cause === 'key-not-made') return word('Its row of the target was not looked for: {why}', { why: word(NOT_JUDGED_CAUSE_LABEL[group.cause]) });
  return word('No row of the target');
}

export function sidesTablesOf(sides, word = (text) => text) {
  const keyList = sides?.keyList ?? [];
  const nameOf = (one, side) => one[`${side}Name`] || one[side] || '';
  const subOf = (one, side, isKey) => {
    const logical = one[side] || '';
    const part = [isKey ? word('Finds the row') : '', logical && logical !== nameOf(one, side) ? logical : ''].filter(Boolean);
    return part.join(' · ') || undefined;
  };
  const isNameCol = (id) => (sides?.groupList ?? []).some((group) =>
    group.source?.cellBy?.[id]?.part === 'name' || (group.targetList ?? []).some((target) => target.cellBy?.[id]?.part === 'name'));
  const columnList = [
    ...keyList.map((key) => ({ id: key.id, width: KEY_WIDTH, left: { title: nameOf(key, 'source'), sub: subOf(key, 'source', true) }, right: { title: nameOf(key, 'target'), sub: subOf(key, 'target', true) } })),
    ...(sides?.columnList ?? []).map((column) => {
      const tag = isNameCol(column.id) ? word('Its name') : undefined;
      return { id: column.id, width: COLUMN_WIDTH, left: { title: nameOf(column, 'source'), tag, sub: subOf(column, 'source', false) }, right: { title: nameOf(column, 'target'), tag, sub: subOf(column, 'target', false) } };
    }),
  ];
  const groupList = (sides?.groupList ?? []).map((group) => {
    const source = { ...rowOf(group.source ?? {}, keyList, word), ...(group.source?.isGone ? { headSub: word('Not in the source any more'), isDim: true } : {}) };
    const rightList = (group.targetList ?? []).map((target) => ({ ...rowOf(target, keyList, word), ...(group.outcome === 'ambiguous' ? candidateSaid(target, word) : {}) }));
    const count = group.targetCount ?? rightList.length;
    const label = group.outcome === 'ambiguous' ? `${word(OUTCOME_SHORT.ambiguous)} ${count}` : word(OUTCOME_SHORT[group.outcome] ?? group.outcome);
    const title = group.outcome === 'failed' ? [group.cause ? word(NOT_JUDGED_CAUSE_LABEL[group.cause] ?? group.cause) : '', group.reason ?? ''].filter(Boolean).join(': ') : undefined;
    return {
      id: group.id,
      link: group.outcome === 'ambiguous' ? 'fork' : rightList.length ? 'pair' : 'none',
      tone: OUTCOME_COLOR[group.outcome],
      label,
      title,
      leftList: [source],
      rightList,
      rightEmpty: rightList.length ? undefined : emptySaid(group, sides.by, word),
      rightMore: group.outcome === 'ambiguous' && count > rightList.length ? word('{count} more rows of the target have the values of its key', { count: count - rightList.length }) : undefined,
    };
  });
  const tableTitle = (side) => {
    const said = sides?.[side] ?? {};
    const name = said.tableName || said.table || '';
    return word(side === 'source' ? 'Source: {table}' : 'Target: {table}', { table: said.table && said.table !== name ? `${name} (${said.table})` : name });
  };
  return { leftTitle: tableTitle('source'), rightTitle: tableTitle('target'), headTitle: { left: word('Row of the source'), right: word('Row of the target') }, columnList, groupList };
}
