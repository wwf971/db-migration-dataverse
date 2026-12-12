// The scene of one column compared (doc/chk_impl_ui.md#a-column-compared): what a check action does with
// a column of the pair, drawn as the pipeline it is compiled into (doc/chk_impl_action.md#column-rules):
// the value of the source through its steps, the value of the target through its own, the two held
// together, and what that judges. It is under the scene of its action, its path the column of the source
// (a constant: target:{column}), reached by the label of the line of that column (its link):
//
//   [source column] ─▶ [step] ─▶ [step] ──┐
//                                         ├─▶ [＝ held together] ─▶ [the column is the same]
//   [target column] ─▶ [step] ────────────┘
//
// Both values come from the left and meet in the middle (graph/check-pipeline-drawing.js). A comparison
// of several parts is a logic expression of them, drawn by the one drawing of logic expressions (logicDiagramBuild of the kit: its
// leaves one under another, a card of AND / OR / NOT joining each group), each leaf reached by a line
// from each side: a lookup held together by the records it refers to is the record of each side, then a
// leaf per pair of their columns, joined as its expression says; a lookup by its id and its name is two
// leaves joined by AND; anything else is one leaf. A column not compared ends on 廃棄, with why. Through a
// mapping, a value the mapping lacks leaves it by a way of its own, to a card saying what becomes of it:
//
//   [source column] ─▶ [mapping] ──────────────────────────▶ [＝ the same option value] ─▶ …
//                             └─▶ [a value the mapping lacks:          ▲   (as empty, as it is: joins it;
//                                  the row cannot be judged]           │    cannot be judged: ends there)
//   [target column] ───────────────────────────────────────────────────┘
//
// Read only: it is changed in the scene of its action (its edit), or in the form of the action.
//
//   columnSegmentOf(rule)       the last segment of its path
//   columnRuleListOf(action)    the rules of an action that have a scene, in their order
//   columnSceneBuild(plan, action, segment, { word, mappingPathOf })   { label, title, diagram }, or null
//
// Pure: no store, no api (tests/check.test.mjs).
import { logicLeafList, logicMap } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { etlStepNodeBuild } from '../etl/etl-diagram.js';
import { stepListIsAbandoned, typeClassOf } from '../etl/etl-op.js';
import { CHOICE_ON_MISSING_LABEL, OUTCOME_TONE, sideOf, tableOf } from '../view/check-data.js';
import { PIPE_MAP_ROW_MAX, PIPE_PART_WIDTH, pipeColumnCardOf, pipeHandleListOf, pipelineDrawingBuild } from './check-pipeline-drawing.js';
import { typeLabelOf } from './mig-map-scenes.js';

const bandOf = (side) => (side === 'source' ? 'top' : 'bottom');

export const columnSegmentOf = (rule) => (rule.source ? rule.source : `target:${rule.target}`);

// the rules of an action whose column has a scene, one per column of the source and per constant: as
// compiled (what a batch runs), and a rule written that did not compile (what it lacks is a problem of
// the plan) as written
export function columnRuleListOf(action) {
  const resolved = action.resolved ?? {};
  const list = [...(resolved.columnList ?? []), ...(resolved.ruleList ?? action.column?.columnList ?? [])];
  const seen = new Set();
  return list.filter((rule) => {
    if (!rule.source && !rule.target) return false;
    const key = columnSegmentOf(rule);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

// how two values are held together, as the type of the column means it (value_equal of dmt/etl/etl_compare.py),
// in a few words: a leaf among others has one line of words (the rows of the drawing of an expression)
export function valueEqualText(kind, word, { isShort = false } = {}) {
  const typeClass = typeClassOf(kind);
  const how = typeClass === 'time' ? word('As moments, whatever the zone')
    : typeClass === 'number' ? word('As numbers (10 = 10.0)')
      : typeClass === 'id' ? word('As ids, whatever the case')
        : typeClass === 'boolean' ? word('As yes or no') : word('Compared as written');
  return isShort ? how : word('{how}. Nothing and an empty text are the same.', { how });
}

export function columnSceneBuild(plan, action, segment, { word = (text) => text, mappingPathOf = null } = {}) {
  const rule = columnRuleListOf(action).find((one) => columnSegmentOf(one) === segment);
  if (!rule) return null;
  // the rule as written: where its map is from, its note, why it is not compared
  const written = (action.resolved?.ruleList ?? action.column?.columnList ?? []).find((one) => columnSegmentOf(one) === segment) ?? rule;
  const tableBy = { source: tableOf(plan, action, 'source'), target: tableOf(plan, action, 'target') };
  const columnOf = (side, logical) => (tableBy[side]?.columnList ?? []).find((one) => one.logical === logical) ?? null;
  const column = { source: rule.source ? columnOf('source', rule.source) : null, target: rule.target ? columnOf('target', rule.target) : null };
  const nameOf = (side) => column[side]?.name || rule[`${side}Name`] || rule[side] || '';
  const compare = rule.judge === 'ignore' || rule.compare === 'ignore' || stepListIsAbandoned(rule.stepList) ? 'ignore' : rule.compare ?? 'same';
  const label = rule.source ? nameOf('source') : `${word('Constant')}: ${nameOf('target')}`;
  const title = compare === 'ignore' ? `${nameOf('source')}: ${word('not compared')}` : `${rule.source ? nameOf('source') : word('Constant')} → ${nameOf('target')}`;

  // ---- the parts: what the value of each side goes through, a card each (placed at the end)
  const partBy = new Map();
  const part = (id, node, side) => { if (!partBy.has(id)) partBy.set(id, { ...node, id, band: bandOf(side) }); return id; };
  const columnCard = (side) => {
    const table = tableBy[side];
    return part(`${side}:column`, pipeColumnCardOf({ title: nameOf(side), tag: word(side === 'source' ? 'Source' : 'Target'), tone: side === 'source' ? 'blue' : 'green',
      text: [table ? table.name || table.logical : sideOf(action, side).table, rule[side], word(typeLabelOf(column[side]?.type ?? rule[`${side}Type`]))].filter(Boolean).join(' · ') }), side);
  };
  const stepPartList = (side, stepList, option = {}) => (stepList ?? []).filter((step) => step.op !== 'abandon')
    .map((step, index) => part(`${side}:step:${index}`, etlStepNodeBuild(step, '', { word, rowMax: PIPE_MAP_ROW_MAX, ...option }), side));
  const operatorPart = (id, side, name, description) => part(id, { renderer: { type: 'operator-text' }, size: { width: PIPE_PART_WIDTH, height: 'auto' }, handles: pipeHandleListOf(true), data: { name, description } }, side);
  // an option said with its label, as a pair of a map says it
  const optionText = (side) => {
    const labelBy = new Map((plan.choiceByParam?.[sideOf(action, side).param]?.[column[side]?.choice]?.optionList ?? []).map((option) => [String(option.value), option.label]));
    return (value) => (labelBy.get(String(value)) ? `${value} · ${labelBy.get(String(value))}` : String(value));
  };
  // what is said of the column beside its pipeline
  const noteList = [];
  const noteAdd = (head, text, tone = 'slate') => noteList.push({ head, text, tone });
  if (written.note || rule.note) noteAdd(word('Note'), written.note || rule.note);
  for (const problem of action.problemList ?? []) {
    const at = String(problem.where ?? '').split(' · ').pop();
    if (at && (at === rule.source || at === rule.target)) noteAdd(word(problem.level === 'error' ? 'Error' : problem.level === 'warning' ? 'Warning' : 'Note'), problem.message, problem.level === 'error' ? 'red' : 'amber');
  }

  // ---- not compared: the column ends on 廃棄
  if (compare === 'ignore') {
    const path = [...(rule.source ? [columnCard('source')] : []), ...stepPartList('source', rule.stepList),
      part('abandon', { renderer: { type: 'operator-abandon' }, size: { width: 120, height: 'auto' }, data: { name: word('Abandon') }, handles: [{ id: 'left', direction: 'in', anchor: { target: 'body', side: 'left' } }] }, 'source')];
    const reason = rule.reason || written.reason;
    noteList.unshift({ head: word('Why it is not compared'), text: reason || word('No reason is written.'), tone: 'slate' });
    return { label, title, diagram: pipelineDrawingBuild({ partBy, pathList: [path], noteList, word }) };
  }

  // ---- compared: the leaves the two values meet in, each reached from each side
  const sourceStart = rule.source ? [columnCard('source')] : [];
  const targetStart = [columnCard('target')];
  const leafOf = (topPath, bottomPath, text, how) => ({ topPath, bottomPath, title: `＝ ${text}`, text: how });
  const nameCard = (side) => operatorPart(`${side}:name`, side, word('Its primary name'), word('the name of the record it refers to, read with the row'));
  const lookup = rule.lookup ?? {};
  const choice = rule.choice ?? {};
  let tree;
  let branchList = [];
  let resultTitle = word('The column is judged the same');
  if (compare === 'lookup' && lookup.by === 'record') {
    const recordCard = (side) => {
      const table = lookup[`${side}Table`] ?? null;
      const text = table ? (table.name && table.logical && table.name !== table.logical ? `${table.name} (${table.logical})` : table.name || table.logical) : written.lookup?.table?.[side] ?? '';
      return part(`${side}:record`, { renderer: { type: 'card-note' }, size: { width: PIPE_PART_WIDTH, height: 'auto' }, handles: pipeHandleListOf(false), data: { title: word('The record it refers to'), text, tone: 'violet' } }, side);
    };
    const sourcePath = [...sourceStart, recordCard('source')];
    const targetPath = [...targetStart, recordCard('target')];
    const match = lookup.match ?? written.lookup?.match ?? null;
    tree = match ? logicMap(match, (pair) => leafOf(sourcePath, targetPath, pair.source === pair.target ? pair.source : `${pair.source} ＝ ${pair.target}`, valueEqualText(pair.kind, word, { isShort: true }))) : null;
    resultTitle = word('The same record');
    noteAdd(word('Records not there'), word('No record on either side: the same. On one side alone: different. A record not in its table: the row cannot be judged.'));
  } else if (compare === 'lookup' && lookup.by === 'name') {
    tree = leafOf([...sourceStart, nameCard('source')], [...targetStart, nameCard('target')], word('the same name'), word('Compared as written, whatever the ids'));
  } else if (compare === 'lookup') {
    const idLeaf = leafOf(sourceStart, targetStart, word('the same id referred to'), valueEqualText('Lookup', word, { isShort: lookup.isNameChecked }));
    tree = lookup.isNameChecked ? { op: 'and', itemList: [idLeaf, leafOf([...sourceStart, nameCard('source')], [...targetStart, nameCard('target')], word('the same name'), word('Compared as written'))] } : idLeaf;
    resultTitle = word('The same record');
  } else if (compare === 'choice' && choice.by === 'map') {
    // a map of the action's own is compiled under the name 'its own map'
    const ref = written.choice?.map;
    const mapStepList = (rule.stepList ?? []).map((step) => (step.op === 'map' && (ref?.from === 'inline' || step.name === 'its own map') ? { ...step, name: word('its own map') } : step));
    const sourcePath = [...sourceStart, ...stepPartList('source', mapStepList, { keyText: optionText('source'), valueText: optionText('target') })];
    // a mapping of the plan opens its own scene from its card
    const mapOfPlan = ref?.from === 'plan' ? (plan.choiceMapList ?? []).find((one) => one.key === ref.key) : null;
    const mapPart = sourcePath.find((id) => id.startsWith('source:step:'));
    if (mapOfPlan && mapPart && mappingPathOf) partBy.set(mapPart, { ...partBy.get(mapPart), link: mappingPathOf(mapOfPlan.key) });
    const onMissing = (rule.stepList ?? []).find((step) => step.op === 'map')?.onMissing ?? mapOfPlan?.onMissing ?? 'fail';
    const missingText = word(CHOICE_ON_MISSING_LABEL[onMissing] ?? onMissing);
    tree = leafOf(sourcePath, targetStart, word('the same option value'), word('What the option of the source is written as, against the option of the target'));
    // a value the mapping lacks takes a way of its own off the mapping: the row ends there (it cannot be
    // judged), or the value goes on into the comparison (as empty, as it is)
    if (mapPart) {
      const isEnd = onMissing === 'fail';
      const missingPart = part('source:missing', { renderer: { type: 'card-note' }, size: { width: PIPE_PART_WIDTH, height: 'auto' },
        handles: pipeHandleListOf(false).slice(0, isEnd ? 1 : 2), data: { title: word('A value the mapping lacks'), text: missingText, tone: isEnd ? OUTCOME_TONE.failed : 'slate' } }, 'source');
      // it leaves the mapping under its pairs, not beside one of them
      partBy.set(mapPart, { ...partBy.get(mapPart), handles: [...(partBy.get(mapPart).handles ?? []), { id: 'missing', direction: 'out', anchor: { target: 'body', side: 'right', offset: 1 } }] });
      branchList = [{ path: [...sourcePath.slice(0, sourcePath.indexOf(mapPart) + 1), missingPart], fromHandle: 'missing', ...(isEnd ? {} : { leafIndex: 0 }) }];
    } else noteAdd(word('A value the mapping lacks'), missingText);
  } else if (compare === 'choice' && choice.by === 'label') {
    const labelStep = (step) => ({ ...step, name: word('Its label') });
    tree = leafOf([...sourceStart, ...stepPartList('source', (rule.stepList ?? []).map(labelStep))], [...targetStart, ...stepPartList('target', (rule.targetStepList ?? []).map(labelStep))],
      word('the same label'), word('Compared as written'));
  } else if (compare === 'choice') {
    tree = leafOf(sourceStart, targetStart, word('the same option value'), word('The values of the two options'));
  } else {
    // the same value, or through steps (a constant: steps from nothing)
    const isStepped = Boolean((rule.stepList ?? []).length || (rule.targetStepList ?? []).length);
    tree = leafOf([...sourceStart, ...stepPartList('source', rule.stepList)], [...targetStart, ...stepPartList('target', rule.targetStepList)],
      word(isStepped ? 'the same value, after steps' : 'the same value'), valueEqualText(rule.kind || column.target?.type, word));
  }
  const leafList = tree ? logicLeafList(tree) : [];
  const result = { title: resultTitle, text: word('Not the same: the row is different, this column said.'), tone: 'green' };
  return { label, title, diagram: pipelineDrawingBuild({ partBy, leafList, tree, result, branchList, noteList, word }) };
}
