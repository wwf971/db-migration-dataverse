// The rows of an action that are not the same, side by side (doc/chk_impl_exec_tool.md#an-action-in-the-window):
// what the core answers of a page of rows (sideBySide of run/rows and examine/rows: rust-common/check
// sides.rs) put into the tables of the app's PairedTables (@dmt-shared), in words; as the Migration check draws them
// (app/frontend/src/view/check-sides.js of the app).
//
//   sidesTablesOf(sides)   { leftTitle, rightTitle, headTitle, columnList, groupList }
//
// The row of the source at the left, the rows of the target it found at the right; the columns of its key
// first, then those compared in which a row of the page has something wrong. A group is joined by a line in
// the color of its outcome: one row of the target (different, or not judged with its row), several
// (ambiguous: each judged against it), none (missing: its place said empty, dashed). A cell: a value that
// differs, red, what it became after its steps under it; a value a step refused, or a record not there,
// amber; ＝ where it is known the same; nothing where nothing is known.
import { logicLeafList } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { diffWhyText } from '@dmt-shared/diff-why.js';
import { visibleWhitespace } from '@dmt-shared/visible-whitespace.js';
import { said, t } from '../i18n.js';
import { OUTCOME_BY_ID } from './words.js';

const KEY_WIDTH = 130;
const COLUMN_WIDTH = 150;

function valueText(value) {
  if (value === null || value === undefined || value === '') return t('(empty)');
  if (typeof value === 'object') return JSON.stringify(value);
  return visibleWhitespace(value);
}

function cellOf(cell) {
  if (!cell) return null;
  switch (cell.state) {
    case 'value':
      return { text: valueText(cell.value) };
    case 'same':
      return { text: '＝', isDim: true, title: t('The same as the other side') };
    case 'differ': {
      const sub = cell.after !== undefined ? `→ ${valueText(cell.after)}` : cell.part === 'name' ? t('Its name') : cell.part === 'record' ? t('The record it refers to') : undefined;
      return { text: valueText(cell.value), sub, tone: 'error', ...(cell.why ? { title: [valueText(cell.value), sub, diffWhyText(cell, t)].filter(Boolean).join('\n') } : {}) };
    }
    case 'refused':
      return { text: valueText(cell.value), sub: cell.step ? t('Refused by step {index}: {op}', { index: (cell.step.index ?? 0) + 1, op: cell.step.name || said(cell.step.op || '') }) : t('A step refused it'), tone: 'warning' };
    case 'not-found':
      return { text: valueText(cell.value), sub: cell.table ? t('Not in {table}', { table: cell.table }) : t('The record is not there'), tone: 'warning' };
    case 'empty':
      return { text: t('(empty)'), sub: t('Empty: the row was not looked for'), tone: 'warning' };
    default:
      return { text: valueText(cell.value) };
  }
}

function rowOf(row, keyList) {
  const cellBy = {};
  for (const key of keyList) cellBy[key.id] = cellOf(row.keyBy?.[key.id]);
  for (const [id, cell] of Object.entries(row.cellBy ?? {})) cellBy[id] = cellOf(cell);
  return { id: row.id, head: row.id ?? '–', cellBy };
}

// a row of the target an ambiguous row found, as it would be if it were its row
function candidateSaid(target) {
  const part = [];
  if (target.outcome === 'same') part.push(t('Would be the same'));
  else if (target.outcome === 'different') part.push(t('Would differ in {count}', { count: Object.values(target.cellBy ?? {}).filter((cell) => cell.state === 'differ').length }));
  else if (target.outcome === 'failed') part.push(t('Not judged'));
  else if (target.outcome === 'missing') part.push(t('Not there when read'));
  if (target.isFilteredTarget) part.push(t('left out by the conditions of the target'));
  return { headSub: part.join(' · ') || undefined, tone: target.outcome === 'same' && !target.isFilteredTarget ? 'success' : undefined, isDim: Boolean(target.isFilteredTarget) };
}

function emptySaid(group, by) {
  if (group.outcome === 'missing') return by === 'guid' ? t('No row of the target has its id') : t('No row of the target has the values of its key');
  if (group.cause === 'row-gone') return t('Not in the source any more');
  if (group.cause === 'key-empty' || group.cause === 'key-not-made') return t('Its row of the target was not looked for');
  return t('No row of the target');
}

export function sidesTablesOf(sides) {
  const keyList = sides?.keyList ?? [];
  const nameOf = (one, side) => one[`${side}Name`] || one[side] || '';
  const subOf = (one, side, isKey) => {
    const logical = one[side] || '';
    const part = [isKey ? t('Finds the row') : '', logical && logical !== nameOf(one, side) ? logical : ''].filter(Boolean);
    return part.join(' · ') || undefined;
  };
  const columnList = [
    ...keyList.map((key) => ({ id: key.id, width: KEY_WIDTH, left: { title: nameOf(key, 'source'), sub: subOf(key, 'source', true) }, right: { title: nameOf(key, 'target'), sub: subOf(key, 'target', true) } })),
    ...(sides?.columnList ?? []).map((column) => ({ id: column.id, width: COLUMN_WIDTH, left: { title: nameOf(column, 'source'), sub: subOf(column, 'source', false) }, right: { title: nameOf(column, 'target'), sub: subOf(column, 'target', false) } })),
  ];
  const groupList = (sides?.groupList ?? []).map((group) => {
    const source = { ...rowOf(group.source ?? {}, keyList), ...(group.source?.isGone ? { headSub: t('Not in the source any more'), isDim: true } : {}) };
    const rightList = (group.targetList ?? []).map((target) => ({ ...rowOf(target, keyList), ...(group.outcome === 'ambiguous' ? candidateSaid(target) : {}) }));
    const count = group.targetCount ?? rightList.length;
    const outcome = OUTCOME_BY_ID[group.outcome];
    const label = t(outcome?.label ?? group.outcome);
    return {
      id: group.id,
      link: group.outcome === 'ambiguous' ? 'fork' : rightList.length ? 'pair' : 'none',
      tone: outcome?.color,
      label: group.outcome === 'ambiguous' ? `${label} ${count}` : label,
      title: group.outcome === 'failed' && group.reason ? said(group.reason) : undefined,
      leftList: [source],
      rightList,
      rightEmpty: rightList.length ? undefined : emptySaid(group, sides.by),
      rightMore: group.outcome === 'ambiguous' && count > rightList.length ? t('{count} more rows of the target have the values of its key', { count: count - rightList.length }) : undefined,
    };
  });
  const tableTitle = (side) => {
    const one = sides?.[side] ?? {};
    const name = one.tableName || one.table || '';
    const table = one.table && one.table !== name ? `${name} (${one.table})` : name;
    return side === 'source' ? t('Source: {table}', { table }) : t('Target: {table}', { table });
  };
  return { leftTitle: tableTitle('source'), rightTitle: tableTitle('target'), headTitle: { left: t('Row of the source'), right: t('Row of the target') }, columnList, groupList };
}

// ---------- one row whole (doc/chk_impl_ui.md#a-row-whole): what run/row and examine/row answer (rust-common/check
// row.rs) put into the tables of PairedTables, transposed, as the Migration check draws it (app/frontend/src/view/
// check-row.js of the app). A row of each table per column (its name, logical name, type, value), each pair of
// columns a group joined by a line labelled by how it is compared: how the row is found first, thick and amber; a
// pair that differs red (its line, its label, both cells, the value after its steps under it); a pair not judged
// amber on the side that refused; a pair not compared dimmed, no line; the columns no pair names alone on their
// side. Of a row with no row of the target, the right of how it is found says why, dashed.
//
//   rowWholeTablesOf(whole, chosenId)   { leftTitle, rightTitle, headTitle, headWidth, columnList, groupList }
//   rowWholeTarget(whole, chosenId)     the row of the target shown at the right
//   candidateSaidOf(target)             what a row an ambiguous row found would be: { text, tone }
//   pairWayText(pair)                   how a pair is compared, in a few words
//   rowNowText(whole)                   how the row judges now, against what was recorded

const IDENTIFY_TONE = 'warning.main';
const MAP_PREFIX = 'through the option set map ';

export function pairWayText(pair) {
  if (pair.kind === 'identify') {
    const way = pair.by === 'guid' ? t('the same id') : pair.isStepped ? t('same value, after steps') : t('same value');
    return t('Rows found by: {way}', { way });
  }
  if (pair.judge === 'ignore') return t('not compared');
  if (!pair.source) return t('constant');
  if (pair.judge === 'left-out') return t('left out');
  if (pair.compare === 'lookup') {
    if (pair.lookup?.by === 'name') return t('same name');
    if (pair.lookup?.by === 'record') return t('same records referred to');
    return pair.lookup?.isNameChecked ? t('same id and name') : t('same record');
  }
  if (pair.compare === 'choice') {
    const label = pair.label ?? '';
    if (label === 'the same label') return t('same label');
    const map = label.startsWith(MAP_PREFIX) ? label.slice(MAP_PREFIX.length) : '';
    if (map) return t('via {name}', { name: map === 'its own map' ? t('its own map') : map });
    return t('same option value');
  }
  // compared through steps: what is tested, of one comparison; how many, of several
  const { match } = pair;
  if (Array.isArray(match?.itemList)) return t('{count} comparisons, {joined}', { count: logicLeafList(match).length, joined: match.op.toUpperCase() });
  if (match?.test === 'contains') return t('the source contains the target');
  if (match?.test === 'contained') return t('the target contains the source');
  if (pair.compare === 'pipeline' || pair.isStepped) return t('same value, after steps');
  return t('same value');
}

export function rowWholeTarget(whole, chosenId) {
  const list = whole?.targetList ?? [];
  return list.find((one) => one.id === chosenId) ?? list[0] ?? null;
}

export function candidateSaidOf(target) {
  const part = [];
  let tone;
  if (target.isGone) part.push(t('Not there now'));
  else if (target.outcome === 'same') { part.push(t('Would be the same')); tone = 'success.main'; }
  else if (target.outcome === 'different') {
    part.push(t('Would differ in {count}', { count: Object.values(target.judgeBy ?? {}).filter((one) => one.state === 'differ').length })); tone = 'error.main';
  } else if (target.outcome === 'failed') { part.push(t('Not judged')); tone = 'warning.main'; }
  if (target.isFilteredTarget) { part.push(t('left out by the conditions of the target')); tone = undefined; }
  return { text: part.join(' · '), tone };
}

const NOW_LABEL = { filtered: 'Left out by the conditions of the source', 'filtered-target': 'Its row is left out by the conditions of the target' };

export function rowNowText(whole) {
  if (!whole?.isRead) return '';
  if (!whole.now) return t('Not judged again: rows found by a key are found through an index of the whole target, which only a run reads.');
  const now = t(NOW_LABEL[whole.now.outcome] ?? OUTCOME_BY_ID[whole.now.outcome]?.label ?? whole.now.outcome);
  return whole.isChanged ? t('{now}: otherwise than when it was checked', { now }) : t('{now}, as when it was checked', { now });
}

export const rowNowColor = (whole) => (whole?.now ? OUTCOME_BY_ID[whole.now.outcome]?.color ?? 'text.secondary' : 'text.secondary');

function wholeValueCell(side, logical, column, valueBy, judge, isRead) {
  const has = Object.prototype.hasOwnProperty.call(valueBy ?? {}, logical);
  if (judge?.state === 'differ') {
    const value = side in judge ? judge[side] : valueBy?.[logical];
    const after = side === 'source' ? judge.expected : judge.actual;
    const hasAfter = side === 'source' ? 'expected' in judge : 'actual' in judge;
    const sub = judge.part === 'name' ? t('Its name') : ['record', 'expression'].includes(judge.part) && hasAfter ? String(after ?? '') : hasAfter ? `→ ${valueText(after)}` : undefined;
    return { text: valueText(value), sub, tone: 'error', title: [valueText(value), sub, diffWhyText(judge, t)].filter(Boolean).join('\n') };
  }
  if (judge?.state === 'not-judged' && (judge.side ?? 'source') === side) {
    const value = 'value' in judge ? judge.value : valueBy?.[logical];
    const sub = judge.cause === 'record-not-found' ? t('Not in {table}', { table: judge.table ?? '' })
      : judge.cause === 'key-empty' ? t('Empty: the row was not looked for')
        : judge.step ? t('Refused by step {index}: {op}', { index: (judge.step.index ?? 0) + 1, op: judge.step.name || said(judge.step.op || '') }) : t('A step refused it');
    return { text: judge.cause === 'key-empty' && !has ? t('(empty)') : valueText(value), sub, tone: 'warning', title: said(judge.reason ?? '') };
  }
  if (has) {
    const name = valueBy[`${logical}@name`];
    return { text: valueText(valueBy[logical]), sub: name ? String(name) : undefined };
  }
  if (column?.readWhy) return { text: '—', isDim: true, title: t('Not read: {why}', { why: said(column.readWhy) }) };
  return { text: '—', isDim: true, title: isRead ? t('Not read') : t('Not read now: what the run recorded of the row is shown') };
}

function wholeColumnRow(side, logical, columnBy, valueBy, judge, isRead, isDim = false) {
  const column = columnBy[logical];
  return {
    id: `${side}:${logical}`,
    head: column?.name || logical,
    isDim,
    title: column?.readWhy ? t('Not read: {why}', { why: said(column.readWhy) }) : undefined,
    cellBy: { logical: { text: logical }, type: { text: column?.type ?? '', isDim: true }, value: wholeValueCell(side, logical, column, valueBy, judge, isRead) },
  };
}

function wholeEmptySaid(whole) {
  const cause = whole.now?.cause ?? (whole.isRead ? '' : whole.row?.cause);
  if (cause === 'key-empty' || cause === 'key-not-made') return t('Its row of the target was not looked for');
  if (cause === 'row-gone' && !whole.isRead) return t('Not in the source any more');
  if (whole.by === 'guid') return t('No row of the target has its id');
  return whole.isRead && !whole.now ? t('No row of the target was found by its key when it was checked') : t('No row of the target has the values of its key');
}

export function rowWholeTablesOf(whole, chosenId) {
  const columnByOf = (list) => Object.fromEntries((list ?? []).map((column) => [column.logical, column]));
  const sourceBy = columnByOf(whole?.source?.columnList);
  const targetBy = columnByOf(whole?.target?.columnList);
  const target = rowWholeTarget(whole, chosenId);
  const sourceValue = whole?.sourceRow?.valueBy ?? {};
  const targetValue = target?.valueBy ?? {};
  const isSourceGone = Boolean(whole?.sourceRow?.isGone);
  const isRead = Boolean(whole?.isRead);
  const judgeOf = (pair) => whole?.sourceRow?.judgeBy?.[pair.id] ?? target?.judgeBy?.[pair.id];
  const pairList = whole?.pairList ?? [];
  const groupOf = (pair, place) => {
    const judge = judgeOf(pair);
    const isIdentify = pair.kind === 'identify';
    const isCompared = isIdentify || pair.judge === 'equal';
    // a rule of no source column holds the target against a constant: its place at the left, so its line is drawn
    const constantRow = () => ({ id: `constant:${pair.id}`, head: t('A constant'), isDim: true,
      cellBy: { logical: { text: '—', isDim: true }, type: { text: '' }, value: judge?.state === 'differ' && 'expected' in judge ? { text: valueText(judge.expected), tone: 'error' } : { text: '—', isDim: true } } });
    const leftList = pair.source ? [wholeColumnRow('source', pair.source, sourceBy, sourceValue, judge, isRead, !isCompared || isSourceGone)] : isCompared && pair.target ? [constantRow()] : [];
    const rightList = target && pair.target && !target.isGone ? [wholeColumnRow('target', pair.target, targetBy, targetValue, judge, isRead, !isCompared)] : [];
    const state = judge?.state;
    const tone = !isCompared ? 'muted' : state === 'differ' ? 'error' : state === 'not-judged' ? 'warning.main' : isIdentify ? IDENTIFY_TONE : state === 'unknown' || !state ? 'muted' : undefined;
    const titleList = [pairWayText(pair), pair.reason ? said(pair.reason) : '', state === 'differ' ? diffWhyText(judge, t) : state === 'not-judged' ? said(judge.reason ?? '') : state === 'unknown' ? t('Not known: the run recorded nothing of it') : ''].filter(Boolean);
    return {
      id: `pair:${pair.id}`,
      link: isCompared ? 'pair' : 'none',
      tone,
      lineWidth: isIdentify ? 3 : undefined,
      isDashed: isCompared && state === 'unknown',
      // with no row of the target, only how it is found is labelled (what is compared joins nothing)
      label: isIdentify || rightList.length || !isCompared ? pairWayText(pair) : undefined,
      title: titleList.join('\n') || undefined,
      leftList,
      rightList,
      rightEmpty: isIdentify && place === 0 && !rightList.length ? wholeEmptySaid(whole) : undefined,
    };
  };
  const rank = (pair) => {
    if (pair.kind === 'identify') return 0;
    if (pair.judge !== 'equal') return 3;
    const state = judgeOf(pair)?.state;
    return state === 'differ' || state === 'not-judged' ? 1 : 2;
  };
  const ordered = pairList.map((pair, index) => ({ pair, index })).sort((a, b) => rank(a.pair) - rank(b.pair) || a.index - b.index);
  const groupList = ordered.map(({ pair }, place) => groupOf(pair, place));
  const sourceNamed = new Set(pairList.map((pair) => pair.source).filter(Boolean));
  const targetNamed = new Set(pairList.map((pair) => pair.target).filter(Boolean));
  for (const column of whole?.source?.columnList ?? []) {
    if (!sourceNamed.has(column.logical)) groupList.push({ id: `source:${column.logical}`, link: 'none', leftList: [wholeColumnRow('source', column.logical, sourceBy, sourceValue, null, isRead, isSourceGone)], rightList: [] });
  }
  for (const column of whole?.target?.columnList ?? []) {
    if (!targetNamed.has(column.logical) && target && !target.isGone) groupList.push({ id: `target:${column.logical}`, link: 'none', leftList: [], rightList: [wholeColumnRow('target', column.logical, targetBy, targetValue, null, isRead)] });
  }
  const tableTitle = (side) => {
    const one = whole?.[side] ?? {};
    const name = one.tableName || one.table || '';
    const table = one.table && one.table !== name ? `${name} (${one.table})` : name;
    return side === 'source' ? t('Source: {table}', { table }) : t('Target: {table}', { table });
  };
  return {
    leftTitle: tableTitle('source'),
    rightTitle: tableTitle('target'),
    headTitle: { left: t('Column'), right: t('Column') },
    headWidth: 140,
    // room for the words of how a pair is compared (行の特定方法：同じ GUID)
    gutterWidth: 200,
    columnList: [
      { id: 'logical', width: 150, left: { title: t('Logical name') }, right: { title: t('Logical name') } },
      { id: 'type', width: 90, left: { title: t('Type') }, right: { title: t('Type') } },
      { id: 'value', width: 230, left: { title: t('Value') }, right: { title: t('Value') } },
    ],
    groupList,
  };
}
