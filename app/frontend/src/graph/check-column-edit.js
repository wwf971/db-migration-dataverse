// The scene of a column compared, edited where it is drawn (doc/chk_impl_ui.md#a-column-compared): in the
// edit started by the pencil of its bar (the gate of every scene of a plan: nothing is changed outside it),
// what the scene draws is the rule of the column, held by the label of its way (graph/check-column-scene.js,
// COLUMN_WAY_ID: data.rule), and every change of it draws the scene again (columnDraftReact). What a reader
// does there:
//
//   a click on a card       its card beside it (the page draws it: view/CheckRuleCard.jsx ColumnPartCard),
//                           with the fields of the form of the action for what that card stands for
//                           (columnPartOf): the way of comparing (the label, a leaf, what it judges), the
//                           steps of a side (a step, a column), the column held against (the target), the
//                           mapping (its card, a value it lacks), the records referred to and the pairs of
//                           their columns (the logic expression), why it is not compared (廃棄)
//   a right-click           what can be done with that thing, or in the column (columnCommandListOf): a step
//                           added before or after another, moved, removed; a mapping of a migration plan
//                           imported; the rule of the column removed (asked first, in the app's dialog)
//   Save                    the action written with the rule as the draft says it (columnDraftRead), into
//                           the plan's changes not saved; Cancel: nothing
//
// Pure but for what the commands ask of the page (act, as the scenes of a plan are given it).
import { etlOpGroupList, stepText, stepWalk } from '../etl/etl-op.js';
import { logicIsEmpty, logicLeafList, logicMap } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { sideOf, tableOf } from '../view/check-data.js';
import { pipelineProblem, pipelineRuleOf, pipelineTreeOf, stepKeyOf } from '../view/check-pipeline.js';
import { COLUMN_WAY_ID, columnRuleOfDraft, columnSegmentOf, ruleIsSame } from './check-column-scene.js';

const SIDE_LIST = ['source', 'target'];
export { stepKeyOf };
// the card of a step in the scene
const stepIdOf = (side, index, leaf) => `${side}:step:${index}${leaf === undefined || leaf === null ? '' : `:${leaf}`}`;
const isRecordLookup = (rule) => rule?.compare === 'lookup' && rule.lookup?.by === 'record';

// What a card of the scene stands for, by its id and the rule drawn: { kind, side?, index? }, or null (a
// note, the title)
//   way       how the column is compared: the label of the way, a leaf, what it judges, a primary name
//   column    a column of a side: the source's steps, the column of the target it is held against
//   step      a step a value of a side goes through (index: its place among the steps of that side; leaf: of several
//             comparisons, which one)
//   choice    the mapping an option goes through, its labels, a value the mapping lacks
//   record    the records a lookup refers to, the pairs of their columns and how they are joined
//   reason    廃棄: why it is not compared
export function columnPartOf(rule, nodeId) {
  const id = String(nodeId ?? '');
  if (!rule) return null;
  if (id === COLUMN_WAY_ID) return { kind: 'way' };
  if (id === 'abandon') return { kind: 'reason' };
  // of several comparisons, which one it is of: {side}:column:{n}, {side}:step:{i}:{n}
  const columnMatch = id.match(/^(source|target):column:(\d+)$/);
  if (columnMatch) return { kind: 'column', side: columnMatch[1], leaf: Number(columnMatch[2]) };
  const sideMatch = id.match(/^(source|target):(column|step|name|record|missing)(?::(\d+))?(?::(\d+))?$/);
  if (sideMatch) {
    const [, side, what, index, leaf] = sideMatch;
    if (what === 'column') return { kind: 'column', side };
    if (what === 'record') return { kind: 'record', side };
    if (what === 'missing') return { kind: 'choice', side };
    if (what === 'name') return { kind: 'way', side };
    // a step: of a pipeline, a step of its own; of an option set, the mapping or the labels
    if (rule.compare === 'choice') return { kind: 'choice', side };
    if (rule.compare === 'ignore') return { kind: 'reason' };
    return { kind: 'step', side, index: Number(index), ...(leaf === undefined ? {} : { leaf: Number(leaf) }) };
  }
  if (id.startsWith('logic:')) return isRecordLookup(rule) && id !== 'logic:result' ? { kind: 'record' } : { kind: 'way' };
  return null;
}

// the parts of the form of a rule (RuleFields of view/CheckPlanDialog.jsx) the card of each shows
export const COLUMN_PART_FIELD = {
  way: ['way', 'target', 'same', 'steps', 'targetSteps', 'lookup', 'choice', 'reason', 'none', 'note'],
  column: { source: ['way', 'steps'], target: ['target', 'targetSteps'] },
  step: { source: ['steps'], target: ['targetSteps'] },
  choice: ['choice'],
  record: ['lookup'],
  reason: ['way', 'reason'],
};
export function columnPartFieldListOf(part) {
  const said = COLUMN_PART_FIELD[part?.kind];
  if (!said) return null;
  return Array.isArray(said) ? said : said[part.side ?? 'source'] ?? said.source;
}

// ---------- the steps of a side, changed

// whether the values of a rule go through steps of their own: the same value and a pipeline (a constant
// too); a lookup, an option set and a column not compared do not. '' when they may, else why not
export function ruleStepWhy(rule, side = 'source', word = (text) => text) {
  if (!rule) return word('The column has no rule.');
  if (!rule.source && side === 'source' && rule.compare === 'pipeline') return '';
  if (rule.compare === 'ignore') return word('It is not compared: compare it first (How it is compared).');
  if (rule.compare === 'lookup') return word('A lookup is held together by what it refers to, not through steps: compare it as the same value or through steps first.');
  if (rule.compare === 'choice') return word('An option set goes through a mapping or its labels, not through steps: compare it as the same value or through steps first.');
  if (!rule.target && side === 'target') return word('Choose the column of the target first.');
  return '';
}

// the steps of a side: of the rule, or of one of its comparisons (leaf: its place in the expression)
export function ruleStepListOf(rule, side, leaf) {
  const said = leaf === undefined || leaf === null ? rule : logicLeafList(rule?.match)[leaf];
  return said?.[stepKeyOf(side)] ?? [];
}

// the rule with the steps of a side as given: the same value with steps is a pipeline, a pipeline left with
// no step (and a column of the source) the same value again
function ruleWithSteps(rule, side, stepList, leaf) {
  if (leaf !== undefined && leaf !== null) {
    let at = -1;
    return pipelineRuleOf(rule, logicMap(rule.match, (one) => { at += 1; return at === leaf ? { ...one, [stepKeyOf(side)]: stepList } : one; }));
  }
  const next = { ...rule, compare: rule.compare === 'same' || !rule.compare ? 'pipeline' : rule.compare, [stepKeyOf(side)]: stepList };
  if (!next[stepKeyOf(side)].length) delete next[stepKeyOf(side)];
  if (next.compare === 'pipeline' && next.source && !next.match && !next.as && !next.test && !(next.stepList ?? []).length && !(next.targetStepList ?? []).length) {
    const { stepList: _s, targetStepList: _t, ...same } = next; // eslint-disable-line no-unused-vars
    return { ...same, compare: 'same' };
  }
  return next;
}

// a step put at a place among those of a side (index: where it goes; none: last)
export function ruleStepAdd(rule, side, index, step, leaf) {
  const list = [...ruleStepListOf(rule, side, leaf)];
  const at = index === undefined || index === null ? list.length : Math.max(0, Math.min(list.length, index));
  list.splice(at, 0, step);
  return ruleWithSteps(rule, side, list, leaf);
}

export function ruleStepRemove(rule, side, index, leaf) {
  return ruleWithSteps(rule, side, ruleStepListOf(rule, side, leaf).filter((_, at) => at !== index), leaf);
}

// a step one place earlier (delta -1) or later (1); '' when it can, else why not
export function ruleStepMoveWhy(rule, side, index, delta, word = (text) => text, leaf) {
  const list = ruleStepListOf(rule, side, leaf);
  if (index + delta < 0) return word('It is the first step already.');
  if (index + delta >= list.length) return word('It is the last step already.');
  return '';
}
export function ruleStepMove(rule, side, index, delta, leaf) {
  const list = [...ruleStepListOf(rule, side, leaf)];
  if (index + delta < 0 || index + delta >= list.length) return rule;
  const [one] = list.splice(index, 1);
  list.splice(index + delta, 0, one);
  return ruleWithSteps(rule, side, list, leaf);
}

// the type class of the value a step at a place of a side works on: that of its column, then what the steps
// before make of it
export const stepTypeClassAt = (plan, action, rule, side, index, leaf) => stepPlaceAt(plan, action, rule, side, index, leaf).typeClass;
// the same, with the column the value still is there (a lookup a step may read the record of)
export function stepPlaceAt(plan, action, rule, side, index, leaf) {
  const said = leaf === undefined || leaf === null ? rule : logicLeafList(rule?.match)[leaf];
  const column = (tableOf(plan, action, side)?.columnList ?? []).find((one) => one.logical === said?.[side]);
  const walk = stepWalk(ruleStepListOf(rule, side, leaf).slice(0, Math.max(0, index)), column, (logical) => tableReferredOf(plan, action, side, logical));
  return walk[walk.length - 1];
}
// a table a lookup of a side refers to, as the plan holds it
export const tableReferredOf = (plan, action, side, logical) => plan.tableByParam?.[sideOf(action, side).param]?.[logical] ?? null;

// a step as it is put there: one reading the record a lookup refers to starts from the name people know it by
function stepNewOf(plan, action, rule, side, index, op, leaf) {
  if (op !== 'lookup') return { op };
  const { column } = stepPlaceAt(plan, action, rule, side, index, leaf);
  const table = column?.targetList?.[0] ? tableReferredOf(plan, action, side, column.targetList[0]) : null;
  return { op, column: table?.primaryName ?? '' };
}

// ---------- what keeps the draft from being saved

// what the rule still lacks before it is written, in words to give word(): '' when nothing (the same
// sentences the form of a rule says on its greyed Save)
export function columnRuleProblem(rule) {
  if (!rule?.compare) return 'Choose how the column is compared.';
  const isCompared = rule.compare !== 'ignore';
  if ((isCompared || !rule.source) && !rule.target) return 'Choose the column of the target.';
  if (rule.compare === 'pipeline' && pipelineProblem(rule)) return pipelineProblem(rule);
  if (rule.compare === 'choice' && rule.choice?.by === 'map' && !rule.choice?.map?.from) return 'Choose the option set mapping.';
  if (isRecordLookup(rule) && (logicIsEmpty(rule.lookup?.match) || logicLeafList(rule.lookup.match).some((leaf) => !leaf.source || !leaf.target))) return 'Name both columns of every pair of the records referred to.';
  return '';
}

// the action as written with the rule of the column as the draft says it, written in its place (a
// rule of a column it had none of: added). base: the action as written, its rules written into it first
// when they are a table map's
export function columnDraftRead(base, segment, rule) {
  const { id: _id, resolved: _resolved, problemList: _problemList, isRunnable: _isRunnable, ...written } = base; // eslint-disable-line no-unused-vars
  const list = [...(written.column?.columnList ?? [])];
  const index = list.findIndex((one) => columnSegmentOf(one) === segment);
  if (index < 0) list.push(rule); else list[index] = rule;
  return { ...written, column: { from: 'inline', columnList: list } };
}

// the action as written without the rule of the column (the rule removed)
export function columnRuleRemoved(base, segment) {
  const { id: _id, resolved: _resolved, problemList: _problemList, isRunnable: _isRunnable, ...written } = base; // eslint-disable-line no-unused-vars
  return { ...written, column: { from: 'inline', columnList: (written.column?.columnList ?? []).filter((one) => columnSegmentOf(one) !== segment) } };
}

// A mapping of a migration plan the draft takes into the plan (importAs: the name it is given there, ''
// its own): imported as the plan's own copy (check/plan/choice/import), the rule then going through that
// copy. Answers the rule to write
export async function columnRuleImport(rule, { planId, call }) {
  const map = rule?.choice?.map;
  if (rule?.compare !== 'choice' || map?.from !== 'mig-plan' || map.importAs === undefined) return rule;
  const out = await call('check/plan/choice/import', { id: planId, param: map.param, key: map.key, name: String(map.importAs ?? '').trim() });
  return { ...rule, choice: { by: 'map', map: { from: 'plan', key: out.choiceMap.key } } };
}

// ---------- what can be done there (the panel of a right-click, the + of the editor's bar)

// the rule the draft of an editor holds
const draftRuleOf = (editor) => editor?.store?.nodeGet?.(COLUMN_WAY_ID)?.data?.rule ?? null;
// the rule of the draft changed, as one step of its history; the card of what was asked for then opened
function draftRuleSet(editor, rule, selectId = '') {
  let isDone = false;
  editor.change(() => { isDone = editor.store.nodeDataSet(COLUMN_WAY_ID, ['rule'], rule); });
  if (!isDone) throw new Error(editor.store.message || 'The rule could not be changed.');
  if (selectId && editor.store.nodeGet(selectId)) editor.select?.(selectId);
}

// the entries of a search: those holding every word typed
const matchOf = (text) => {
  const wordList = String(text ?? '').toLowerCase().split(/\s+/).filter(Boolean);
  return (entry) => wordList.every((one) => `${entry.label} ${entry.description ?? ''}`.toLowerCase().includes(one));
};

// The commands of the edit of the scene of a column (createActionList of its edit): on the empty canvas
// (also the + of the editor's bar), on a step, on a column, on the mapping. Each says the kind of what it is
// for (targetKindList) and narrows it to its cards (targetIs, of the draft as it is), so a right-click on a
// card offers what is done with that card alone; what cannot be done there now is greyed with why (reasonGet).
//   act: { call, dialogOpen, sceneGo } (the page's); actionPath: the scene gone up to once the rule is removed;
//   icon: the icons of the panel by what they mean (add, remove, up, down, import, map, check, rename, step)
export function columnCommandListOf({ plan, action, segment, word = (text) => text, act, actionPath, icon = {} }) {
  const migPlanParamList = (plan.paramList ?? []).filter((one) => one.type === 'mig-plan' && !one.isMissing);
  const sourceColumnOf = (rule) => (tableOf(plan, action, 'source')?.columnList ?? []).find((one) => one.logical === rule?.source) ?? null;
  const isChoiceColumn = (rule) => ['Picklist', 'State', 'Status', 'MultiSelectPicklist'].includes(sourceColumnOf(rule)?.type);
  // the card right-clicked (the panel's target, else what is selected), and what it stands for
  const nodeIdAsked = (editor) => editor?.store?.create?.target?.nodeId ?? editor?.store?.display?.nodeId ?? '';
  const partAt = (target, editor) => (target?.kind === 'node' ? columnPartOf(draftRuleOf(editor), target.nodeId) : null);
  // which operator a step is: a search of those of etl_op.yaml, those for the value there first; the step
  // added opens its card, for its parameters
  const stepAddState = (editor, side, index, leaf) => ({
    id: 'op', label: word('An operator'), placeholder: word('What the value goes through'),
    search: (text) => {
      const entryList = etlOpGroupList(stepTypeClassAt(plan, action, draftRuleOf(editor), side, index, leaf), { isComparison: true }).flatMap((group) => group.opList.map((one) => ({ id: one.id, label: word(one.label), icon: icon.step,
        description: [word(group.label), word(one.does ?? '')].filter(Boolean).join(' · '), isFit: one.isFit })));
      return { entryList: [...entryList.filter((one) => one.isFit), ...entryList.filter((one) => !one.isFit)].filter(matchOf(text)) };
    },
    choose: (entry, api) => {
      const editorNow = api?.editor ?? editor;
      const rule = draftRuleOf(editorNow);
      draftRuleSet(editorNow, ruleStepAdd(rule, side, index, stepNewOf(plan, action, rule, side, index, entry.id, leaf), leaf), stepIdOf(side, index, leaf));
    },
  });
  // ---- in the column: a step of either value, a mapping imported, the rule removed
  const stepAddList = SIDE_LIST.map((side) => ({
    id: `step-add-${side}`, label: word(side === 'source' ? 'A step of the source value…' : 'A step of the target value…'), icon: icon.add, targetKindList: ['canvas'], keywordList: ['step', 'operator', 'add'],
    description: word(side === 'source' ? 'The value of the source goes through it, after its other steps' : 'The value of the target goes through it before the two are held together'),
    reasonGet: (target, editor) => (draftRuleOf(editor)?.match ? word('It has several comparisons: right-click the column or the step of the one meant.') : ruleStepWhy(draftRuleOf(editor), side, word)),
    start: ({ editor }) => stepAddState(editor, side, (draftRuleOf(editor)?.[stepKeyOf(side)] ?? []).length),
  }));
  // another comparison, joined to those there: both to hold, or any of them
  const comparisonAddList = [['and', 'Another comparison, both to hold (AND)'], ['or', 'Another comparison, either enough (OR)']].map(([op, label]) => ({
    id: `comparison-add-${op}`, label: word(label), icon: icon.add, targetKindList: ['canvas'], keywordList: ['comparison', 'condition', op],
    description: word('A comparison of its own, of two columns and their steps, joined to what is there'),
    reasonGet: (target, editor) => (draftRuleOf(editor)?.source || draftRuleOf(editor)?.match ? ruleStepWhy(draftRuleOf(editor), 'target', word) : word('A constant is one comparison.')),
    start: ({ editor }) => {
      const rule = draftRuleOf(editor);
      const tree = pipelineTreeOf(rule);
      const more = { source: rule.source, target: rule.target };
      draftRuleSet(editor, pipelineRuleOf(rule, tree.op === op ? { ...tree, itemList: [...tree.itemList, more] } : { op, itemList: [tree, more] }), COLUMN_WAY_ID);
    },
  }));
  const importEntry = {
    id: 'map-import', label: word('Import an option set mapping…'), icon: icon.import, targetKindList: ['canvas', 'node'], keywordList: ['mapping', 'option set', 'import'],
    description: word('A mapping of a migration plan given to the plan, copied into it when this is saved, and the column compared through it'),
    targetIs: (target, editor) => target.kind === 'canvas' || partAt(target, editor)?.kind === 'choice',
    reasonGet: (target, editor) => (!isChoiceColumn(draftRuleOf(editor)) ? word('Not an option set column: it is compared through no mapping.')
      : !migPlanParamList.length ? word('No migration plan is given to the plan: add one as a parameter') : ''),
    start: ({ editor }) => {
      const mappingState = (param) => ({
        id: 'mapping', label: word('Option set mappings of {name}', { name: param.name }), placeholder: word('A mapping of the migration plan'),
        search: async (text) => {
          const out = await act.call('check/plan/table-map/list', { id: plan.id, param: param.id });
          return { entryList: (out.choiceMapList ?? []).map((one) => ({ id: one.key, label: one.name, description: `${one.source} → ${one.target}`, icon: icon.map })).filter(matchOf(text)) };
        },
        choose: (mapping) => ({
          id: 'alias', label: word('Its name in the plan'), placeholder: word('Its own name'),
          search: () => ({ entryList: [{ id: 'keep', label: word('Keep its name: {name}', { name: mapping.label }), icon: icon.check }, { id: 'alias', label: word('Give it an alias…'), icon: icon.rename }] }),
          choose: (entry, api) => {
            const editorNow = api?.editor ?? editor;
            const take = (name) => {
              const before = draftRuleOf(editorNow);
              draftRuleSet(editorNow, { ...before, compare: 'choice', choice: { by: 'map', map: { from: 'mig-plan', param: param.id, key: mapping.id, importAs: name } } }, 'source:step:0');
            };
            if (entry.id === 'keep') { take(''); return undefined; }
            return { id: 'alias-text', label: word('An alias'), placeholder: mapping.label, isText: true, choose: ({ text }) => { take(text); } };
          },
        }),
      });
      if (migPlanParamList.length === 1) return mappingState(migPlanParamList[0]);
      return { id: 'mig-plan', label: word('Migration plan'), search: () => ({ entryList: migPlanParamList.map((one) => ({ id: one.id, label: one.name, description: one.id, icon: icon.map })) }),
        choose: (entry) => mappingState(migPlanParamList.find((one) => one.id === entry.id)) };
    },
  };
  const removeEntry = {
    id: 'rule-remove', label: word('Remove the rule of this column…'), kind: 'danger', icon: icon.remove, targetKindList: ['canvas'], keywordList: ['delete', 'remove', 'rule'],
    description: word('Taken out of the action, after a question; then the scene of the action'),
    start: ({ editor }) => {
      act.dialogOpen('check-plan-rule-remove', { id: plan.id, action: action.id, segment, isDirty: Boolean(editor?.store?.isDirty),
        onRemoved: async () => { editor?.editCancel?.(); await act.sceneGo(actionPath); } });
    },
  };
  // ---- on a step: where it stands, a step before or after it, its removal
  const stepEntry = (id, label, description, run, extra = {}) => ({
    id, label: word(label), description: word(description), targetKindList: ['node'], ...extra,
    targetIs: (target, editor) => partAt(target, editor)?.kind === 'step',
    reasonGet: (target, editor) => {
      const part = partAt(target, editor);
      return extra.whyOf && part ? extra.whyOf(draftRuleOf(editor), part) : '';
    },
    start: ({ editor }) => {
      const rule = draftRuleOf(editor);
      const part = columnPartOf(rule, nodeIdAsked(editor));
      return part?.kind === 'step' ? run(rule, part, editor) : undefined;
    },
  });
  const moveRun = (delta) => (rule, part, editor) => {
    if (ruleStepMoveWhy(rule, part.side, part.index, delta, word, part.leaf)) return undefined;
    draftRuleSet(editor, ruleStepMove(rule, part.side, part.index, delta, part.leaf), stepIdOf(part.side, part.index + delta, part.leaf));
    return undefined;
  };
  const moveWhy = (delta) => (rule, part) => ruleStepMoveWhy(rule, part.side, part.index, delta, word, part.leaf);
  const stepList = [
    stepEntry('step-earlier', 'Earlier', 'One place up: the value goes through it before the step above', moveRun(-1), { icon: icon.up, whyOf: moveWhy(-1) }),
    stepEntry('step-later', 'Later', 'One place down: the value goes through it after the step under it', moveRun(1), { icon: icon.down, whyOf: moveWhy(1) }),
    stepEntry('step-before', 'A step before it…', 'An operator the value goes through before this one', (rule, part, editor) => stepAddState(editor, part.side, part.index, part.leaf), { icon: icon.add }),
    stepEntry('step-after', 'A step after it…', 'An operator the value goes through after this one', (rule, part, editor) => stepAddState(editor, part.side, part.index + 1, part.leaf), { icon: icon.add }),
    stepEntry('step-remove', 'Remove the step', 'The value no longer goes through it', (rule, part, editor) => { draftRuleSet(editor, ruleStepRemove(rule, part.side, part.index, part.leaf)); }, { icon: icon.remove, kind: 'danger' }),
  ];
  // ---- on a column: a step its value goes through first
  const columnStep = {
    id: 'column-step', label: word('A step of its value…'), description: word('An operator its value goes through first'), icon: icon.add, targetKindList: ['node'], keywordList: ['step', 'operator', 'add'],
    targetIs: (target, editor) => partAt(target, editor)?.kind === 'column',
    reasonGet: (target, editor) => ruleStepWhy(draftRuleOf(editor), partAt(target, editor)?.side, word),
    start: ({ editor }) => {
      const part = columnPartOf(draftRuleOf(editor), nodeIdAsked(editor));
      return part?.kind === 'column' && !ruleStepWhy(draftRuleOf(editor), part.side, word) ? stepAddState(editor, part.side, 0, part.leaf) : undefined;
    },
  };
  return [...stepAddList, ...comparisonAddList, importEntry, ...stepList, columnStep, removeEntry];
}

// the words of the panel of a right-click (createWordsGet of the edit): what it is about
export function columnPanelWordsOf(target, editor, { plan, action, word = (text) => text }) {
  const placeholder = word('What to do');
  if (target?.kind !== 'node') return { heading: word('In this column'), placeholder };
  const rule = draftRuleOf(editor);
  const part = columnPartOf(rule, target.nodeId);
  if (part?.kind === 'step') {
    const step = ruleStepListOf(rule, part.side, part.leaf)[part.index];
    return { heading: step ? stepText(step, word) : word('A step'), placeholder };
  }
  if (part?.kind === 'column') {
    const logical = (part.leaf === undefined ? rule : logicLeafList(rule?.match)[part.leaf])?.[part.side];
    const column = (tableOf(plan, action, part.side)?.columnList ?? []).find((one) => one.logical === logical);
    return { heading: column?.name || logical || word('Column'), placeholder };
  }
  return { heading: word('In this column'), placeholder };
}

export { draftRuleOf as columnDraftRuleOf, columnRuleOfDraft, ruleIsSame };
