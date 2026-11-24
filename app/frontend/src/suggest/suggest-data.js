// What the pages show of a suggestion (doc/dmt_impl_suggest.md#in-the-app): how likely a pair is, in a
// number and a color, and why. Pure: nothing here reads the store.

// the config key holding the columns left out when columns are matched (backend app_config_declare.yaml)
export const COLUMN_EXCLUDE_KEY = 'check.columnMatchExcludeList';

// a likeliness 0..1 as a whole percent
export const scorePercentOf = (score) => Math.round(Math.max(0, Math.min(1, Number(score) || 0)) * 100);

// the color of a likeliness: nearly certain, likely, to be looked at, unlikely
export const scoreColorOf = (score) => (score >= 0.9 ? 'success' : score >= 0.7 ? 'info' : score >= 0.5 ? 'warning' : 'default');

// why a pair is likely, as one line: the reasons of the backend, each through the word of the app
export const reasonTextOf = (reasonList, word = (text) => text) => (reasonList ?? []).map((one) => word(one)).join(' · ');

// The value of the list of table pairs: what a person keeps of what was suggested.
//   pairList   [{ source: { logical, name }, target: { logical, name } | null, score, reasonList, candidateList }]
//   → { [source logical]: { isOn, target (logical or '') } }: a pair with a likely target starts ticked,
//     unless its source table is checked by an action already (usedSet)
export function pairValueStart(pairList, usedSet = new Set()) {
  return Object.fromEntries((pairList ?? []).map((pair) => [pair.source.logical, { isOn: Boolean(pair.target) && !usedSet.has(pair.source.logical), target: pair.target?.logical ?? '' }]));
}

// the pairs ticked that have a target: what is made into actions
export function pairChosenList(pairList, value) {
  return (pairList ?? []).filter((pair) => value[pair.source.logical]?.isOn && value[pair.source.logical]?.target)
    .map((pair) => ({ source: pair.source.logical, target: value[pair.source.logical].target }));
}

// the target tables a row offers: its candidates first (the likeliest first), then every other table
export function pairTargetOptionList(pair, targetTableList) {
  const candidateList = pair.candidateList ?? [];
  const seen = new Set(candidateList.map((one) => one.logical));
  return [...candidateList.map((one) => ({ logical: one.logical, name: one.name, score: one.score, reasonList: one.reasonList, isCandidate: true })),
    ...(targetTableList ?? []).filter((one) => !seen.has(one.logical)).map((one) => ({ logical: one.logical, name: one.name }))];
}

// the score and the reasons of the target a row has now: those of the candidate chosen, none for a table chosen by hand
export function pairChosenInfo(pair, target) {
  if (!target) return null;
  if (pair.target?.logical === target) return { score: pair.score, reasonList: pair.reasonList };
  const found = (pair.candidateList ?? []).find((one) => one.logical === target);
  return found ? { score: found.score, reasonList: found.reasonList } : { score: null, reasonList: [] };
}

// a column is offered as likely from this likeliness up
export const COLUMN_LIKELY_MIN = 0.5;

// The columns of a target table as a field offers them, the likeliest first: those a ranking names
// (suggest/column/rank) in its order, each saying how likely it is, then the others as they stand.
//   columnList [{ logical, ... }], rankList [{ logical, score }], labelOf(column) → its label
// Answers [{ value, label, score? }]
export function columnOptionListRanked(columnList, rankList, labelOf, word = (text, param) => text.replace('{percent}', param.percent)) {
  const columnBy = new Map((columnList ?? []).map((column) => [column.logical, column]));
  const likelyList = (rankList ?? []).filter((one) => one.score >= COLUMN_LIKELY_MIN && columnBy.has(one.logical));
  const likelySet = new Set(likelyList.map((one) => one.logical));
  return [...likelyList.map((one) => ({ value: one.logical, score: one.score, label: `${labelOf(columnBy.get(one.logical))} · ${word('likely: {percent}%', { percent: scorePercentOf(one.score) })}` })),
    ...(columnList ?? []).filter((column) => !likelySet.has(column.logical)).map((column) => ({ value: column.logical, label: labelOf(column) }))];
}
