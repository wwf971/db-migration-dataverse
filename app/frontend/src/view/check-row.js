// One row of an action whole (doc/chk_impl_ui.md#a-row-whole): what check/exec/row and check/report/row answer
// (backend/dmt/check/check_row.py) put into the tables of PairedTables (src/shared/), transposed, in words. Pure:
// tests/check.test.mjs. The Migration check execution tool draws the same (its view/sides.js).
//
//   rowWholeTablesOf(whole, chosenId, word)   { leftTitle, rightTitle, headTitle, columnList, groupList }
//   rowWholeTarget(whole, chosenId)           the row of the target shown at the right (of an ambiguous row, the
//                                             one chosen; else its row)
//   candidateSaidOf(target, word)             what a row an ambiguous row found would be: { text, tone }
//   pairWayText(pair, word)                   how a pair is compared, in a few words (the label of its line)
//   rowNowText(whole, word)                   how the row judges now, against what was recorded
//
// A row of each table per column (its name, logical name, type, value), each pair of columns a group joined by a
// line labelled by how it is compared: how the row is found first, its line thick and amber (the color of how
// rows are found); a pair that differs red (its line, its label, both cells, the value after its steps under it);
// a pair not judged amber on the side that refused; a pair not compared dimmed, no line; the columns no pair
// names alone on their side. Of a row with no row of the target, the right of how it is found says why, dashed.
import { visibleWhitespace } from '../shared/visible-whitespace.js';
import { LOGIC_WORD, logicIsGroup, logicLeafList } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { pipelineLanesBuild } from '../graph/check-pipeline-lanes.js';
import { TEST_HEAD, diffWhyOf, diffWhyText, stepKeyOf } from './check-pipeline.js';
import { NOT_JUDGED_CAUSE_LABEL, OUTCOME_COLOR, OUTCOME_LABEL } from './check-data.js';
import { sidesValueText } from './check-sides.js';

const NAME_WIDTH = 140;
const LOGICAL_WIDTH = 150;
const TYPE_WIDTH = 90;
const VALUE_WIDTH = 230;
// room for the words of how a pair is compared (行の特定方法：同じ GUID)
const GUTTER_WIDTH = 200;
// the color of how rows are found, wherever it is drawn (doc/chk_impl_ui.md#look)
export const IDENTIFY_TONE = 'warning.main';
const IDENTIFY_LINE = 3;
// what the backend says, said in words of the app (check_row.py WHY_REPORT)
const WHY_REPORT = 'a report read from a file reaches no database: what its run recorded of the row is shown';

export function pairWayText(pair, word = (text) => text) {
  if (pair.kind === 'identify') {
    const way = pair.by === 'guid' ? word('the same id') : pair.isStepped ? word('same value, after steps') : word('same value');
    return word('Rows found by: {way}', { way });
  }
  if (pair.judge === 'ignore') return word('not compared');
  if (!pair.source) return word('constant');
  if (pair.judge === 'left-out') return word('left out');
  if (pair.compare === 'lookup') {
    if (pair.lookup?.by === 'name') return word('same name');
    if (pair.lookup?.by === 'record') return word('same records referred to');
    return pair.lookup?.isNameChecked ? word('same id and name') : word('same record');
  }
  if (pair.compare === 'choice') {
    const label = pair.label ?? '';
    if (label === 'the same label') return word('same label');
    const map = label.startsWith('through the option set map ') ? label.slice('through the option set map '.length) : '';
    if (map) return word('via {name}', { name: map === 'its own map' ? word('its own map') : map });
    return word('same option value');
  }
  // compared through steps: what is tested, of one comparison; how many, of several
  if (pair.match) {
    const count = logicLeafList(pair.match).length;
    if (count > 1) return word('{count} comparisons, {joined}', { count, joined: word(LOGIC_WORD[pair.match.op]) });
    if ((pair.match.test ?? 'same') !== 'same') return word(TEST_HEAD[pair.match.test]);
  }
  if (pair.compare === 'pipeline' || pair.isStepped) return word('same value, after steps');
  return word('same value');
}

// ---------- a column compared through steps, as it was judged (doc/chk_impl_ui.md#how-a-pair-was-judged)

const STEP_PAIR_RANK = { differ: 0, 'not-judged': 1, unknown: 2, same: 3 };
// the pairs of a row compared through steps, those that are not the same first: [{ pair, judge, name }]
export function stepPairListOf(whole, chosenId) {
  const target = rowWholeTarget(whole, chosenId);
  if (!target || target.isGone) return [];
  const nameOf = (side, logical) => (whole?.[side]?.columnList ?? []).find((one) => one.logical === logical)?.name || logical || '';
  return (whole?.pairList ?? []).filter((pair) => pair.match).map((pair, index) => ({ pair, index, judge: target.judgeBy?.[pair.id] ?? { state: 'unknown' }, name: [...new Set([pair.source ? nameOf('source', pair.source) : '', nameOf('target', pair.target)].filter(Boolean))].join(' → ') }))
    .sort((a, b) => (STEP_PAIR_RANK[a.judge.state] ?? 2) - (STEP_PAIR_RANK[b.judge.state] ?? 2) || a.index - b.index);
}

// how a pair was judged: every value on its way, read again now; else what the run recorded of it, the value each side
// began with and what it came to
function traceRecorded(pair, judge) {
  if (judge.trace) return judge.trace;
  if (judge.state !== 'differ') return null;
  // a side of a comparison: undefined, a value on the way the run did not keep
  const valueListOf = (leaf, side, said) => {
    const count = (leaf[stepKeyOf(side)] ?? []).length;
    const after = side === 'source' ? 'expected' : 'actual';
    return count ? [said[side], ...Array(count - 1).fill(undefined), after in said ? said[after] : undefined] : [said[side]];
  };
  const leafOf = (leaf, said) => (said.isSame === null ? { isSame: null, source: [undefined], target: [undefined], reason: said.reason }
    : { isSame: said.isSame ?? false, source: valueListOf(leaf, 'source', said), target: valueListOf(leaf, 'target', said), why: said.why ?? diffWhyOf(said) });
  if (!logicIsGroup(pair.match)) return { isSame: false, leafList: [leafOf(pair.match, judge)] };
  const leafList = logicLeafList(pair.match);
  return judge.testList?.length === leafList.length ? { isSame: false, leafList: leafList.map((leaf, index) => leafOf(leaf, judge.testList[index])) } : null;
}

// the comparisons of a pair drawn with the values of the row on their lines; null when nothing of them is known
export function stepPairDiagram(whole, { pair, judge }, word = (text) => text) {
  const trace = traceRecorded(pair, judge);
  if (!trace) return null;
  return pipelineLanesBuild({ tree: pair.match, trace, word,
    columnOf: (side, logical) => (whole?.[side]?.columnList ?? []).find((one) => one.logical === logical) ?? null,
    tableNameOf: (side) => whole?.[side]?.tableName || whole?.[side]?.table || '' });
}

export function rowWholeTarget(whole, chosenId) {
  const list = whole?.targetList ?? [];
  return list.find((one) => one.id === chosenId) ?? list[0] ?? null;
}

export function candidateSaidOf(target, word = (text) => text) {
  const part = [];
  let tone;
  if (target.isGone) part.push(word('Not there now'));
  else if (target.outcome === 'same') { part.push(word('Would be the same')); tone = 'success.main'; }
  else if (target.outcome === 'different') {
    const count = Object.values(target.judgeBy ?? {}).filter((one) => one.state === 'differ').length;
    part.push(word('Would differ in {count}', { count })); tone = 'error.main';
  } else if (target.outcome === 'failed') { part.push(word('Could not be judged')); tone = 'warning.main'; }
  if (target.isFilteredTarget) { part.push(word('left out by the conditions of the target')); tone = undefined; }
  return { text: part.join(' · '), tone };
}

const NOW_OUTCOME_LABEL = { ...OUTCOME_LABEL, filtered: 'Left out by the conditions of the source', 'filtered-target': 'Its row is left out by the conditions of the target' };

export function rowNowText(whole, word = (text) => text) {
  if (!whole?.isRead) return '';
  if (!whole.now) return word('Not judged again: rows found by a key are found through an index of the whole target, which only a run reads.');
  const now = word(NOW_OUTCOME_LABEL[whole.now.outcome] ?? whole.now.outcome);
  return whole.isChanged ? word('{now}: otherwise than when it was checked', { now }) : word('{now}, as when it was checked', { now });
}

export const rowNowColor = (whole) => (whole?.now ? OUTCOME_COLOR[whole.now.outcome] ?? 'text.secondary' : 'text.secondary');

// why the rows could not be read now, in words of the app (the backend's own words under it)
export function rowReadWhyText(whole, word = (text) => text) {
  if (!whole || whole.isRead) return '';
  return whole.readWhy === WHY_REPORT ? word('A report read from a file reaches no database: what its run recorded of the row is shown.')
    : word('The rows could not be read now: what the run recorded of the row is shown.');
}

function valueCell(side, logical, column, valueBy, judge, isRead, word) {
  const shown = (value) => sidesValueText(value, word);
  const has = Object.prototype.hasOwnProperty.call(valueBy ?? {}, logical);
  if (judge?.state === 'differ') {
    const value = side in judge ? judge[side] : valueBy?.[logical];
    const after = side === 'source' ? judge.expected : judge.actual;
    const hasAfter = side === 'source' ? 'expected' in judge : 'actual' in judge;
    const sub = judge.part === 'name' ? undefined : ['record', 'expression'].includes(judge.part) && hasAfter ? visibleWhitespace(after ?? '') : hasAfter ? `→ ${shown(after)}` : undefined;
    return { text: shown(value), sub, tone: 'error', title: [shown(value), judge.part === 'name' ? word('Its name') : sub, diffWhyText(judge, word)].filter(Boolean).join('\n') };
  }
  if (judge?.state === 'not-judged' && (judge.side ?? 'source') === side) {
    const value = 'value' in judge ? judge.value : valueBy?.[logical];
    const sub = judge.cause === 'record-not-found' ? word('Not in {table}', { table: judge.table ?? '' })
      : judge.cause === 'key-empty' ? word('Empty: the row was not looked for')
        : judge.step ? word('Refused by step {index}: {op}', { index: (judge.step.index ?? 0) + 1, op: judge.step.name || judge.step.op || '' }) : word('A step refused it');
    return { text: judge.cause === 'key-empty' && !has ? word('(empty)') : shown(value), sub, tone: 'warning', title: judge.reason };
  }
  if (has) {
    const name = valueBy[`${logical}@name`];
    return { text: shown(valueBy[logical]), sub: name ? visibleWhitespace(name) : undefined };
  }
  if (column?.readWhy) return { text: '—', isDim: true, title: word('Not read: {why}', { why: word(column.readWhy) }) };
  return { text: '—', isDim: true, title: isRead ? word('Not read') : word('Not read now: what the run recorded of the row is shown') };
}

function columnRow(side, logical, columnBy, valueBy, judge, isRead, word, isDim = false, isName = false) {
  const column = columnBy[logical];
  return {
    id: `${side}:${logical}`,
    head: column?.name || logical,
    headTag: isName ? word('Its name') : undefined,
    isDim,
    title: column?.readWhy ? word('Not read: {why}', { why: word(column.readWhy) }) : undefined,
    cellBy: {
      logical: { text: logical },
      type: { text: column?.type ?? '', isDim: true },
      value: valueCell(side, logical, column, valueBy, judge, isRead, word),
    },
  };
}

// why there is no row of the target, at the right of how the row is found
function emptySaid(whole, word) {
  const row = whole.row ?? {};
  const cause = whole.now?.cause ?? (whole.isRead ? '' : row.cause);
  if (cause === 'key-empty' || cause === 'key-not-made') return word('Its row of the target was not looked for: {why}', { why: word(NOT_JUDGED_CAUSE_LABEL[cause]) });
  if (cause === 'row-gone' && !whole.isRead) return word('Not in the source any more');
  if (whole.by === 'guid') return word('No row of the target has its id');
  return whole.isRead && !whole.now ? word('No row of the target was found by its key when it was checked') : word('No row of the target has the values of its key');
}

export function rowWholeTablesOf(whole, chosenId, word = (text) => text) {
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
  const groupOf = (pair, index) => {
    const judge = judgeOf(pair);
    const isIdentify = pair.kind === 'identify';
    const isCompared = isIdentify || pair.judge === 'equal';
    // a rule of no source column holds the target against a constant: its place at the left, so its line is drawn
    const constantRow = () => ({ id: `constant:${pair.id}`, head: word('A constant'), isDim: true,
      cellBy: { logical: { text: '—', isDim: true }, type: { text: '' }, value: judge?.state === 'differ' && 'expected' in judge ? { text: sidesValueText(judge.expected, word), tone: 'error' } : { text: '—', isDim: true } } });
    const isName = pair.lookup?.by === 'name' || judge?.part === 'name';
    const leftList = pair.source ? [columnRow('source', pair.source, sourceBy, sourceValue, judge, isRead, word, !isCompared || isSourceGone, isName)] : isCompared && pair.target ? [constantRow()] : [];
    const rightList = target && pair.target && !target.isGone ? [columnRow('target', pair.target, targetBy, targetValue, judge, isRead, word, !isCompared, isName)] : [];
    const state = judge?.state;
    const tone = !isCompared ? 'muted' : state === 'differ' ? 'error' : state === 'not-judged' ? 'warning.main' : isIdentify ? IDENTIFY_TONE : state === 'unknown' || !state ? 'muted' : undefined;
    const titleList = [pairWayText(pair, word), pair.reason, state === 'differ' ? diffWhyText(judge, word) : state === 'not-judged' ? judge.reason : state === 'unknown' ? word('Not known: the run recorded nothing of it') : ''].filter(Boolean);
    return {
      id: `pair:${pair.id}`,
      link: isCompared ? 'pair' : 'none',
      tone,
      lineWidth: isIdentify ? IDENTIFY_LINE : undefined,
      isDashed: isCompared && state === 'unknown',
      // with no row of the target, only how it is found is labelled (what is compared joins nothing)
      label: isIdentify || rightList.length || !isCompared ? pairWayText(pair, word) : undefined,
      title: titleList.join('\n') || undefined,
      leftList,
      rightList,
      // a row with no row of the target: said at the right of how it is found
      rightEmpty: isIdentify && index === 0 && !rightList.length ? emptySaid(whole, word) : undefined,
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
  // the columns no pair names, alone on their side
  const sourceNamed = new Set(pairList.map((pair) => pair.source).filter(Boolean));
  const targetNamed = new Set(pairList.map((pair) => pair.target).filter(Boolean));
  for (const column of whole?.source?.columnList ?? []) {
    if (!sourceNamed.has(column.logical)) groupList.push({ id: `source:${column.logical}`, link: 'none', leftList: [columnRow('source', column.logical, sourceBy, sourceValue, null, isRead, word, isSourceGone)], rightList: [] });
  }
  for (const column of whole?.target?.columnList ?? []) {
    if (!targetNamed.has(column.logical) && target && !target.isGone) groupList.push({ id: `target:${column.logical}`, link: 'none', leftList: [], rightList: [columnRow('target', column.logical, targetBy, targetValue, null, isRead, word)] });
  }
  const tableTitle = (side) => {
    const said = whole?.[side] ?? {};
    const name = said.tableName || said.table || '';
    return word(side === 'source' ? 'Source: {table}' : 'Target: {table}', { table: said.table && said.table !== name ? `${name} (${said.table})` : name });
  };
  const side = (title) => ({ title });
  return {
    leftTitle: tableTitle('source'),
    rightTitle: tableTitle('target'),
    headTitle: { left: word('Column'), right: word('Column') },
    headWidth: NAME_WIDTH,
    gutterWidth: GUTTER_WIDTH,
    columnList: [
      { id: 'logical', width: LOGICAL_WIDTH, left: side(word('Logical name')), right: side(word('Logical name')) },
      { id: 'type', width: TYPE_WIDTH, left: side(word('Type')), right: side(word('Type')) },
      { id: 'value', width: VALUE_WIDTH, left: side(word('Value')), right: side(word('Value')) },
    ],
    groupList,
  };
}
