// The scene of one column compared (doc/chk_impl_ui.md#a-column-compared): what a check action does with
// a column of the pair, drawn as the pipeline it is compiled into (doc/chk_impl_action.md#column-rules):
// the value of the source through its steps, the value of the target through its own, the two held
// together, and what that judges. It is under the scene of its action, its path the column of the source
// (a constant: target:{column}), reached by the label of the line of that column (its link):
//
//   (How it is compared: the same value, after steps)                     the label of the way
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
// **Edited where it is drawn** (graph/check-column-edit.js): the label of the way holds the rule as written
// (its data, rule), which the draft of the scene changes; every change draws the scene again from it
// (columnDraftReact): the rule as written is drawn as what it compiles into (ruleDrawnOf: what the plan
// compiled while it says the same, else the same compiling, of what the plan holds, without reading).
//
//   columnSegmentOf(rule)       the last segment of its path
//   columnRuleListOf(action)    the rules of an action that have a scene, in their order
//   columnRuleOf(action, segment)   { compiled, written }: the rule of the column as compiled and as written
//   columnSceneBuild(plan, action, segment, { word, mappingPathOf })   { label, title, diagram, written }, or null
//   ruleDrawnOf(plan, action, rule, { written, compiled })   the rule as a batch would run it, for the drawing
//   columnDraftDiagramOf(plan, action, segment, rule, option)   the diagram a draft holding that rule draws
//   columnDraftReact(value, before, { plan, action, segment, word, mappingPathOf })   edit.react of the scene
//
// Pure: no store, no api (tests/check.test.mjs).
import { logicLeafList, logicMap } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { etlStepNodeBuild } from '../etl/etl-diagram.js';
import { stepListIsAbandoned, typeClassOf } from '../etl/etl-op.js';
import { CHOICE_ON_MISSING_LABEL, OUTCOME_TONE, sideOf, tableOf } from '../view/check-data.js';
import { pipelineLanesBuild } from './check-pipeline-lanes.js';
import { PIPE_MAP_ROW_MAX, PIPE_PART_WIDTH, pipeColumnCardOf, pipeHandleListOf, pipelineDrawingBuild } from './check-pipeline-drawing.js';
import { pipelineTreeOf } from '../view/check-pipeline.js';
import { compareShortOf, ruleWayOf, wayToneOf } from './check-plan-scene-edit.js';
import { typeLabelOf } from './mig-map-scenes.js';

const bandOf = (side) => (side === 'source' ? 'top' : 'bottom');

// the label over the drawing saying how the column is compared: it holds the rule as written (data.rule),
// what the draft of the scene changes
export const COLUMN_WAY_ID = 'way';
const WAY_LABEL_Y = -58;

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

// the rule of a column as compiled (what a batch runs; a rule that did not compile: as written) and as
// written (where its map is from, its note, why it is not compared; of a table map, as the map means it)
export function columnRuleOf(action, segment) {
  const compiled = columnRuleListOf(action).find((one) => columnSegmentOf(one) === segment) ?? null;
  if (!compiled) return null;
  const written = (action.resolved?.ruleList ?? action.column?.columnList ?? []).find((one) => columnSegmentOf(one) === segment) ?? null;
  return { compiled, written: written ?? ruleWrittenOf(compiled) };
}

// a rule as written, from one compiled with nothing written beside it
function ruleWrittenOf(compiled) {
  const keyList = ['source', 'target', 'compare', 'stepList', 'targetStepList', 'test', 'as', 'match', 'lookup', 'choice', 'reason', 'note'];
  const out = Object.fromEntries(keyList.filter((key) => compiled[key] !== undefined && !(Array.isArray(compiled[key]) && !compiled[key].length)).map((key) => [key, compiled[key]]));
  if (compiled.judge === 'ignore' || stepListIsAbandoned(compiled.stepList)) return { ...(out.source ? { source: out.source } : {}), compare: 'ignore', ...(out.reason ? { reason: out.reason } : {}), ...(out.note ? { note: out.note } : {}) };
  return out;
}

// two values alike whatever the order of their keys (a rule written by a form, by the plan)
const canonical = (value) => (Array.isArray(value) ? value.map(canonical)
  : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().filter((key) => value[key] !== undefined).map((key) => [key, canonical(value[key])])) : value);
export const ruleIsSame = (one, other) => JSON.stringify(canonical(one ?? null)) === JSON.stringify(canonical(other ?? null));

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

// The rule as a batch would run it, for what the drawing shows: what rule_compile of
// dmt/check/check_rule.py makes of it (an option set by its labels: a map of each side from value to
// label; through a mapping: the map inlined; a lookup by the records it refers to: the table of each
// side), of what the plan holds, reading nothing. While it says what the rule written did, what the plan
// compiled is drawn (compiled). A mapping of a migration plan is drawn by its name alone (its pairs are
// the migration plan's, read when the plan is)
export function ruleDrawnOf(plan, action, rule, { written = null, compiled = null } = {}) {
  if (compiled && written && ruleIsSame(rule, written)) return compiled;
  const tableBy = { source: tableOf(plan, action, 'source'), target: tableOf(plan, action, 'target') };
  const columnOf = (side, logical) => (tableBy[side]?.columnList ?? []).find((one) => one.logical === logical) ?? null;
  const column = { source: rule.source ? columnOf('source', rule.source) : null, target: rule.target ? columnOf('target', rule.target) : null };
  const compare = rule.compare || 'same';
  const out = { source: rule.source, target: rule.target, sourceName: column.source?.name || rule.source, targetName: column.target?.name || rule.target,
    sourceType: column.source?.type, targetType: column.target?.type, compare, judge: 'equal', stepList: [], targetStepList: [], kind: column.target?.type ?? '',
    ...(rule.reason ? { reason: rule.reason } : {}), ...(rule.note ? { note: rule.note } : {}) };
  if (compare === 'ignore') return { ...out, judge: 'ignore', stepList: [{ op: 'abandon' }] };
  if (compare === 'pipeline') {
    const stepList = rule.stepList ?? [];
    return { ...out, stepList, targetStepList: rule.targetStepList ?? [], ...Object.fromEntries(['test', 'as', 'match'].filter((key) => rule[key]).map((key) => [key, rule[key]])), ...(stepListIsAbandoned(stepList) ? { judge: 'ignore' } : {}) };
  }
  if (compare === 'lookup') {
    const by = rule.lookup?.by ?? 'id';
    if (by !== 'record') return { ...out, kind: 'Lookup', lookup: { by, isNameChecked: by === 'id' && Boolean(rule.lookup?.isNameChecked) } };
    // the table of the records of each side: the one named, else the first its lookup refers to
    const recordTableOf = (side) => {
      const logical = rule.lookup?.table?.[side] || column[side]?.targetList?.[0] || '';
      const found = logical ? plan.tableByParam?.[sideOf(action, side).param]?.[logical] : null;
      return found ?? (logical ? { logical } : null);
    };
    const table = { source: recordTableOf('source'), target: recordTableOf('target') };
    const kindOf = (logical) => (table.target?.columnList ?? []).find((one) => one.logical === logical)?.type ?? '';
    const match = rule.lookup?.match ? logicMap(rule.lookup.match, (pair) => ({ source: pair.source, target: pair.target, kind: kindOf(pair.target) })) : null;
    return { ...out, kind: 'Lookup', lookup: { by: 'record', isNameChecked: false, match, sourceTable: table.source, targetTable: table.target } };
  }
  if (compare === 'choice') {
    const by = rule.choice?.by ?? 'value';
    if (by === 'value') return { ...out, choice: { by: 'value' } };
    const optionListOf = (side) => plan.choiceByParam?.[sideOf(action, side).param]?.[column[side]?.choice]?.optionList ?? [];
    if (by === 'label') {
      const labelMapOf = (side) => Object.fromEntries(optionListOf(side).map((option) => [String(option.value), option.label]));
      return { ...out, kind: '', choice: { by: 'label' }, stepList: [{ op: 'map', name: 'label', map: labelMapOf('source'), onMissing: 'keep' }], targetStepList: [{ op: 'map', name: 'label', map: labelMapOf('target'), onMissing: 'keep' }] };
    }
    const ref = rule.choice?.map ?? {};
    const tableOfPairs = (pairList) => Object.fromEntries((pairList ?? []).map((pair) => [String(pair.source), pair.target]));
    if (ref.from === 'inline') return { ...out, choice: { by: 'map', name: 'its own map' }, stepList: [{ op: 'map', name: 'its own map', map: tableOfPairs(ref.optionList), onMissing: ref.onMissing || 'fail' }] };
    if (ref.from === 'plan') {
      const found = (plan.choiceMapList ?? []).find((one) => one.key === ref.key);
      if (!found) return { ...out, choice: { by: 'map', name: ref.key ?? '' }, stepList: [{ op: 'map', name: ref.key ?? '', onMissing: 'fail' }] };
      return { ...out, choice: { by: 'map', name: found.name || found.key }, stepList: [{ op: 'map', name: found.name || found.key, map: tableOfPairs(found.optionList), onMissing: found.onMissing || 'fail' }] };
    }
    // of a migration plan: its name, its pairs read with the plan
    const name = ref.key ?? '';
    return { ...out, choice: { by: 'map', name }, stepList: name ? [{ op: 'map', name }] : [] };
  }
  return out;
}

// The scene of a column: the pipeline of its rule as compiled (or as a draft says it: rule given) under the
// label of its way. Null when the action has no rule of that column
export function columnSceneBuild(plan, action, segment, { word = (text) => text, mappingPathOf = null, rule: ruleGiven = null } = {}) {
  const found = columnRuleOf(action, segment);
  if (!found) return null;
  const written = ruleGiven ?? found.written;
  const isAsWritten = ruleIsSame(written, found.written);
  const rule = ruleDrawnOf(plan, action, written, found);
  const built = columnDrawingBuild(plan, action, rule, written, { word, mappingPathOf, isProblemSaid: isAsWritten });
  // the label of the way, over the drawing: what it holds is the rule as written
  const way = ruleWayOf(written, plan);
  const short = !written.compare ? word('No rule') : way === 'ignore' ? word('not compared') : compareShortOf(compareWayOf(written, isAsWritten ? rule : null, plan, action), word) || word('same value');
  const wayLabel = { id: COLUMN_WAY_ID, renderer: { type: 'card-label' }, position: { x: 0, y: WAY_LABEL_Y }, isPositionLocked: true, handles: [],
    data: { title: `${word('How it is compared')}: ${short}`, icon: 'arrow-right-left', tone: wayToneOf(way), rule: written } };
  return { ...built, written, diagram: { ...built.diagram, nodes: [wayLabel, ...built.diagram.nodes] } };
}

// a rule as its label says it: compared through steps, with the names of its columns (as compiled, when it says the same)
function compareWayOf(written, compiled, plan, action) {
  if (written.compare !== 'pipeline') return written;
  if (compiled) return compiled;
  const nameOf = (side) => (tableOf(plan, action, side)?.columnList ?? []).find((one) => one.logical === written[side])?.name || undefined;
  return { ...written, sourceName: nameOf('source'), targetName: nameOf('target') };
}

// the drawing of a rule (compiled: rule; written: where its map is from, its note, why it is not compared)
function columnDrawingBuild(plan, action, rule, written, { word, mappingPathOf, isProblemSaid = true }) {
  const segment = columnSegmentOf(rule.source || rule.target ? rule : written);
  const tableBy = { source: tableOf(plan, action, 'source'), target: tableOf(plan, action, 'target') };
  const columnOf = (side, logical) => (tableBy[side]?.columnList ?? []).find((one) => one.logical === logical) ?? null;
  const column = { source: rule.source ? columnOf('source', rule.source) : null, target: rule.target ? columnOf('target', rule.target) : null };
  const nameOf = (side) => column[side]?.name || rule[`${side}Name`] || rule[side] || '';
  const compare = rule.judge === 'ignore' || rule.compare === 'ignore' || stepListIsAbandoned(rule.stepList) ? 'ignore' : rule.compare ?? 'same';
  const label = rule.source ? nameOf('source') : `${word('Constant')}: ${nameOf('target') || segment.replace(/^target:/, '')}`;
  const title = compare === 'ignore' ? `${nameOf('source')}: ${word('not compared')}` : `${rule.source ? nameOf('source') : word('Constant')} → ${nameOf('target')}`;

  // ---- the parts: what the value of each side goes through, a card each (placed at the end)
  const partBy = new Map();
  const part = (id, node, side) => { if (!partBy.has(id)) partBy.set(id, { ...node, id, band: bandOf(side) }); return id; };
  const columnCard = (side) => {
    const table = tableBy[side];
    return part(`${side}:column`, pipeColumnCardOf({ title: nameOf(side) || word('choose a column'), tag: word(side === 'source' ? 'Source' : 'Target'), tone: side === 'source' ? 'blue' : 'green',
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
  // what the plan says of the rule as written (not of a draft saying otherwise)
  for (const problem of isProblemSaid ? action.problemList ?? [] : []) {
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
  // through steps: each comparison a lane of its own, joined into the answer (graph/check-pipeline-lanes.js)
  if (compare === 'pipeline') {
    return { label, title, diagram: pipelineLanesBuild({ tree: pipelineTreeOf(rule.match && !rule.source && !rule.target ? written : rule), columnOf,
      tableOf: (side, logical) => plan.tableByParam?.[sideOf(action, side).param]?.[logical] ?? null,
      tableNameOf: (side) => tableBy[side]?.name || tableBy[side]?.logical || sideOf(action, side).table || '',
      choiceOf: (side, name) => plan.choiceByParam?.[sideOf(action, side).param]?.[name] ?? null, noteList, word }) };
  }
  let tree;
  let branchList = [];
  let resultTitle = word('the column is the same');
  if (compare === 'lookup' && lookup.by === 'record') {
    const recordCard = (side) => {
      const table = lookup[`${side}Table`] ?? null;
      const text = table ? (table.name && table.logical && table.name !== table.logical ? `${table.name} (${table.logical})` : table.name || table.logical) : written.lookup?.table?.[side] ?? '';
      return part(`${side}:record`, { renderer: { type: 'card-note' }, size: { width: PIPE_PART_WIDTH, height: 'auto' }, handles: pipeHandleListOf(false), data: { title: word('The record it refers to'), text, tone: 'violet' } }, side);
    };
    const sourcePath = [...sourceStart, recordCard('source')];
    const targetPath = [...targetStart, recordCard('target')];
    const match = lookup.match ?? written.lookup?.match ?? null;
    tree = match && logicLeafList(match).length ? logicMap(match, (pair) => leafOf(sourcePath, targetPath, pair.source === pair.target ? pair.source || '…' : `${pair.source || '…'} ＝ ${pair.target || '…'}`, valueEqualText(pair.kind, word, { isShort: true }))) : null;
    // no pair yet: the two records meet in a leaf saying so
    if (!tree) tree = leafOf(sourcePath, targetPath, word('no pair of columns yet'), word('Name the columns of the two records that hold the same values'));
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
    const mapStep = (rule.stepList ?? []).find((step) => step.op === 'map');
    const onMissing = mapStep?.onMissing ?? mapOfPlan?.onMissing ?? 'fail';
    const missingText = word(CHOICE_ON_MISSING_LABEL[onMissing] ?? onMissing);
    // a mapping whose pairs are not known here (of a migration plan, in a draft): nothing said of what it lacks
    const isMapKnown = Boolean(mapStep?.map);
    tree = leafOf(sourcePath, targetStart, word('the same option value'), word('What the option of the source is written as, against the option of the target'));
    // a value the mapping lacks takes a way of its own off the mapping: the row ends there (it cannot be
    // judged), or the value goes on into the comparison (as empty, as it is)
    if (mapPart && isMapKnown) {
      const isEnd = onMissing === 'fail';
      const missingPart = part('source:missing', { renderer: { type: 'card-note' }, size: { width: PIPE_PART_WIDTH, height: 'auto' },
        handles: pipeHandleListOf(false).slice(0, isEnd ? 1 : 2), data: { title: word('A value the mapping lacks'), text: missingText, tone: isEnd ? OUTCOME_TONE.failed : 'slate' } }, 'source');
      // it leaves the mapping under its pairs, not beside one of them
      partBy.set(mapPart, { ...partBy.get(mapPart), handles: [...(partBy.get(mapPart).handles ?? []), { id: 'missing', direction: 'out', anchor: { target: 'body', side: 'right', offset: 1 } }] });
      branchList = [{ path: [...sourcePath.slice(0, sourcePath.indexOf(mapPart) + 1), missingPart], fromHandle: 'missing', ...(isEnd ? {} : { leafIndex: 0 }) }];
    } else if (isMapKnown || !mapPart) noteAdd(word('A value the mapping lacks'), missingText);
    if (ref?.from === 'mig-plan' && !isMapKnown) noteAdd(word('Mapping'), ref.importAs !== undefined ? word('A mapping of a migration plan, copied into the plan when this is saved: its pairs are drawn once it is the plan\'s.') : word('A mapping of a migration plan: its pairs are the migration plan\'s.'));
  } else if (compare === 'choice' && choice.by === 'label') {
    const labelStep = (step) => ({ ...step, name: word('Its label') });
    tree = leafOf([...sourceStart, ...stepPartList('source', (rule.stepList ?? []).map(labelStep))], [...targetStart, ...stepPartList('target', (rule.targetStepList ?? []).map(labelStep))],
      word('the same label'), word('Compared as written'));
  } else if (compare === 'choice') {
    tree = leafOf(sourceStart, targetStart, word('the same option value'), word('The values of the two options'));
  } else {
    tree = leafOf(sourceStart, targetStart, word('the same value'), valueEqualText(rule.kind || column.target?.type, word));
  }
  const leafList = tree ? logicLeafList(tree) : [];
  const result = { title: word('Same'), text: resultTitle, tone: 'green' };
  const otherwise = { title: word('Different'), text: word('the row is different; this column said, and how'), tone: 'red' };
  return { label, title, diagram: pipelineDrawingBuild({ partBy, leafList, tree, result, otherwise, branchList, noteList, word }) };
}

// ---------- the scene as a draft (graph/check-column-edit.js)

// the rule a draft of the scene holds (the data of the label of the way)
export const columnRuleOfDraft = (diagram) => (diagram?.nodes ?? []).find((node) => node.id === COLUMN_WAY_ID)?.data?.rule ?? null;

// the diagram a draft holding a rule draws: the scene drawn anew from it, every node locked where the
// drawing put it (a draft of a structure given)
export function columnDraftDiagramOf(plan, action, segment, rule, option = {}) {
  const built = columnSceneBuild(plan, action, segment, { ...option, rule });
  if (!built) return null;
  return { ...built.diagram, nodes: built.diagram.nodes.map((node) => ({ ...node, isPositionLocked: true })) };
}

// what joins the ends of the lines of a draft
const endsSignature = (connections) => (connections ?? []).map((line) => `${line.id}:${line.source?.nodeId}/${line.source?.handleId}>${line.target?.nodeId}/${line.target?.handleId}`).sort().join('|');

// After a change of the draft of the scene (edit.react): **the scene is drawn again from the rule it
// holds** when that changed; and a line drawn, moved or taken away by hand is put back, since what the
// lines say is the rule's (the drawing is what the rule compiles into). The title of the scene, a node
// the editor put there, stays. Answers the draft to hold instead, or nothing
export function columnDraftReact(value, before, { plan, action, segment, word = (text) => text, mappingPathOf = null } = {}) {
  const rule = columnRuleOfDraft(value);
  if (!rule) return undefined;
  const isRuleChanged = !ruleIsSame(rule, columnRuleOfDraft(before));
  if (!isRuleChanged && endsSignature(value.connections) === endsSignature(before?.connections)) return undefined;
  const drawn = columnDraftDiagramOf(plan, action, segment, rule, { word, mappingPathOf });
  if (!drawn) return undefined;
  if (!isRuleChanged && endsSignature(drawn.connections) === endsSignature(value.connections)) return undefined;
  // what of the draft is not the drawing's (the title of the scene) stays where it is
  const drawnIdSet = new Set(drawn.nodes.map((node) => node.id));
  const restList = (value.nodes ?? []).filter((node) => !drawnIdSet.has(node.id) && !isDrawnId(node.id));
  return { ...value, defaults: drawn.defaults ?? value.defaults, nodes: [...restList, ...drawn.nodes], connections: drawn.connections };
}

// a node the drawing makes (its parts, its expression, its notes, the label of the way)
const isDrawnId = (id) => id === COLUMN_WAY_ID || id === 'abandon' || /^(source|target|logic|note|lane):/.test(String(id ?? ''));
