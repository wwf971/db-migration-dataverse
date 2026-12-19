// A column compared through steps, as the app reads, edits and says it (doc/chk_impl_pipeline.md; the backend's is
// dmt/check/check_pipeline.py): an expression that answers whether the column is the same. Its leaves are comparisons,
// each { source?, stepList?, test?, as?, target, targetStepList? }: the value of a column of each side through its steps,
// held together by a test; joined by AND, OR and NOT. A rule that is one comparison of its own two columns is written
// without an expression, its steps on the rule itself, as every plan written before has it.
//
//   pipelineTreeOf(rule)          its expression, every leaf naming its columns
//   pipelineRuleOf(rule, tree)    the rule written from an expression: flat when it is one comparison of its columns
//   pipelineIsPlain(rule)         one comparison, the same value, no record and no label read
//   comparisonClass(source, target, leaf)   what the two values are read as before they are held together
//   pipelineText(rule, word)      in words: 契約番号 contains 区画 › 区画名 → Cut to a length (1)
//   diffWhyText(diff, word)       the kind of a difference, of any way of comparing
//
// Pure: tests/check-pipeline.test.mjs.
import { logicEditEnd, logicIsEmpty, logicIsGroup, logicLeafList, logicMap, logicText } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { stepProblem, stepText } from '../etl/etl-op.js';

export const stepKeyOf = (side) => (side === 'target' ? 'targetStepList' : 'stepList');
// how the two values are held together
export const TEST_LIST = ['same', 'contains', 'contained'];
export const TEST_LABEL = { same: 'is the same as the target', contains: 'contains the target', contained: 'is contained in the target' };
// a comparison as a sentence, whose order of words is a language's own
export const TEST_SENTENCE = { same: '{source} ＝ {target}', contains: '{source} contains {target}', contained: '{source} is contained in {target}' };
export const testText = (test, source, target, word = (text) => text) => word(TEST_SENTENCE[test ?? 'same']).replace(/\{(source|target)\}/g, (found, side) => (side === 'source' ? source : target));
export const TEST_SIGN = { same: '＝', contains: '⊇', contained: '⊆' };
export const TEST_HEAD = { same: 'the same value', contains: 'the source contains the target', contained: 'the target contains the source' };
// what the two values are read as before that; '' as their types call for
export const AS_LIST = ['text', 'number', 'time', 'boolean', 'id'];
export const AS_LABEL = { text: 'As texts', number: 'As numbers (10 = 10.0)', time: 'As moments, whatever the zone', boolean: 'As yes or no', id: 'As ids, whatever the case' };
const LEAF_KEY_LIST = ['stepList', 'test', 'as', 'targetStepList'];

const leafClean = (leaf) => {
  const out = {};
  if (leaf.source) out.source = leaf.source;
  if (leaf.stepList?.length) out.stepList = leaf.stepList;
  if (leaf.test && leaf.test !== 'same') out.test = leaf.test;
  if (leaf.as && (leaf.test ?? 'same') === 'same') out.as = leaf.as;
  if (leaf.target) out.target = leaf.target;
  if (leaf.targetStepList?.length) out.targetStepList = leaf.targetStepList;
  return out;
};

export function pipelineTreeOf(rule) {
  if (!logicIsEmpty(rule?.match)) return rule.match;
  return leafClean(rule ?? {});
}

export function pipelineRuleOf(rule, tree) {
  const { match: _match, stepList: _s, targetStepList: _t, test: _test, as: _as, ...rest } = rule; // eslint-disable-line no-unused-vars
  const ended = logicEditEnd(tree);
  if (!ended) return { ...rest, compare: 'pipeline' };
  if (!logicIsGroup(ended) && (ended.source ?? '') === (rule.source ?? '') && (ended.target ?? '') === (rule.target ?? '')) {
    const { source: _source, target: _target, ...said } = leafClean(ended); // eslint-disable-line no-unused-vars
    return { ...rest, compare: 'pipeline', ...said };
  }
  return { ...rest, compare: 'pipeline', match: logicMap(ended, leafClean) };
}

// the rule with the column of its target changed: the comparisons held against the one before go with it
export function pipelineTargetSet(rule, target) {
  if (logicIsEmpty(rule.match)) return { ...rule, target };
  return pipelineRuleOf({ ...rule, target }, logicMap(rule.match, (leaf) => (leaf.target === rule.target ? { ...leaf, target } : leaf)));
}

const isOfComparison = (step) => step.op === 'lookup' || step.op === 'option-label' || Boolean(step.isLabel);
export const pipelineIsPlain = (rule) => logicIsEmpty(rule?.match) && (rule?.test ?? 'same') === 'same' && !rule?.as && ![...(rule?.stepList ?? []), ...(rule?.targetStepList ?? [])].some(isOfComparison);

// what is wrong with a rule compared through steps, in the words of the form; '' when nothing
export function pipelineProblem(rule) {
  for (const leaf of logicLeafList(pipelineTreeOf(rule))) {
    if (!leaf.target) return 'Choose the column of the target.';
    if ([...(leaf.stepList ?? []), ...(leaf.targetStepList ?? [])].some((step) => stepProblem(step))) return 'A step lacks a value.';
    if (!leaf.source && !(leaf.stepList ?? []).some((step) => step.op === 'const')) return 'A constant starts with its value: a step Constant.';
  }
  return '';
}

// how two values of two type classes are read before they are held together (check_pipeline.py compare_class_of)
export function compareClassOf(sourceClass, targetClass) {
  const of = (one) => (one === 'choice' ? 'number' : one);
  const pair = [...new Set([of(sourceClass), of(targetClass)].filter(Boolean))];
  if (pair.length < 2) return pair[0] ?? '';
  if (pair.includes('text')) return pair.find((one) => one !== 'text');
  return pair.includes('number') && pair.includes('boolean') ? 'boolean' : 'text';
}
const endClassOf = (end) => (end?.column?.type === 'MultiSelectPicklist' ? 'text' : end?.typeClass ?? '');
// source, target: what each value is after its steps (the last of stepWalk)
export const comparisonClass = (source, target, leaf = {}) => ((leaf.test ?? 'same') !== 'same' ? 'text' : leaf.as || compareClassOf(endClassOf(source), endClassOf(target)));
// whether the two are of types nothing joins: read as texts, they may never be the same
export const comparisonIsDoubtful = (source, target, leaf = {}) => (leaf.test ?? 'same') === 'same' && !leaf.as && Boolean(endClassOf(source) && endClassOf(target))
  && endClassOf(source) !== endClassOf(target) && compareClassOf(endClassOf(source), endClassOf(target)) === 'text';

// ---------- in words

// a value of a side: its column, the columns of the records it goes on to, its steps
export function pathText(name, stepList, word = (text) => text) {
  let path = name ?? '';
  const part = [];
  for (const step of stepList ?? []) {
    if (step.op === 'lookup') path += ` › ${step.columnName || step.column || '…'}`;
    else part.push(step.isLabel || step.op === 'option-label' ? word('its label') : stepText(step, word));
  }
  return [path, ...part].filter(Boolean).join(' → ');
}

export const leafText = (leaf, word = (text) => text) => testText(leaf.test, pathText(leaf.sourceName || leaf.source, leaf.stepList, word), pathText(leaf.targetName || leaf.target, leaf.targetStepList, word), word);

// rule: as written, or as compiled (its names and tables then in its leaves)
export function pipelineText(rule, word = (text) => text) {
  const tree = pipelineTreeOf(rule);
  return logicText(logicIsGroup(tree) || tree.sourceName !== undefined ? tree : { ...tree, sourceName: rule.sourceName, targetName: rule.targetName }, (leaf) => leafText(leaf, word), { word });
}

export { diffWhyOf, diffWhyText } from '../shared/diff-why.js';
export { LEAF_KEY_LIST };
