// The kind of a difference between two rows, of any way of comparing a column (doc/chk_impl_pipeline.md#a-difference): by
// what the backend says of a column compared through steps (why, as), else by the values the difference keeps. Shared
// by the app (view/check-pipeline.js) and the page of the Migration check execution tool (@dmt-shared).
//
//   diffWhyOf(diff)            its code
//   diffWhyText(diff, word)    in words: The target value is not a number
// said alike whichever way a column is compared: by what the backend says of a column compared through steps (why), else
// by the values it keeps
const WHY_LABEL = {
  value: 'The values differ', 'source-empty': 'Empty in the source', 'target-empty': 'Empty in the target', 'not-contains': 'The source does not contain the target', 'not-contained': 'The target does not contain the source',
  name: 'The names differ', record: 'The records referred to differ', expression: 'Its conditions do not hold',
};
const UNREAD_LABEL = {
  'source-unread': { number: 'The source value is not a number', time: 'The source value is not a date or time', boolean: 'The source value is not a yes or no' },
  'target-unread': { number: 'The target value is not a number', time: 'The target value is not a date or time', boolean: 'The target value is not a yes or no' },
};
const isNothing = (value) => value === null || value === undefined || value === '';
export function diffWhyOf(one) {
  if (one.why) return one.why;
  if (one.part === 'expression') return 'expression';
  if (one.part === 'name') return 'name';
  const source = 'expected' in one && one.part !== 'record' ? one.expected : one.source;
  const target = 'actual' in one && one.part !== 'record' ? one.actual : one.target;
  if (isNothing(source) !== isNothing(target)) return isNothing(source) ? 'source-empty' : 'target-empty';
  return one.part === 'record' ? 'record' : 'value';
}
export function diffWhyText(one, word = (text) => text) {
  const why = diffWhyOf(one);
  return word(UNREAD_LABEL[why]?.[one.as] ?? WHY_LABEL[why] ?? WHY_LABEL.value);
}
