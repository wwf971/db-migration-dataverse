// Migration check input (doc/chk_impl_input_ui.md): what its pages say of its resources, with nothing
// drawn here. The resources are files of the fixed format (doc/chk_impl_input_format.md); a few of their
// parts are edited with the forms of the Migration check (a rule, a filter, how a row is found), which
// speak that tool's shape of the same things: the adapters below say one in the other, both ways, so
// the format never takes a key of the tool behind it.
import { identifyText, ruleText } from './check-data.js';

export const INPUT_ROOT = '/check-input';
// the kinds, in the order a person meets them (backend input_format.KIND_LIST): a plan kept in versions is the
// plan a person makes; a single plan (no versions, its actions named) is said so in its kind
export const INPUT_KIND_LIST = ['versioned-plan', 'plan', 'action', 'scope', 'choice-map'];
// the kinds that are plans
export const INPUT_PLAN_KIND_LIST = ['versioned-plan', 'plan'];
// the kind of the node of each in the graph (backend input_graph.NODE_KIND; resource.js KIND)
export const INPUT_NODE_KIND = { 'versioned-plan': 'input-versioned-plan', plan: 'input-plan', action: 'input-action', scope: 'input-scope', 'choice-map': 'input-choice-map' };
// an action a versioned plan holds (backend input_graph.NODE_KIND_PLAN_ACTION)
export const INPUT_PLAN_ACTION_NODE_KIND = 'input-plan-action';
export const INPUT_KIND_LABEL = { 'versioned-plan': 'Migration check plan', plan: 'Migration check plan (single)', action: 'Check action', scope: 'Scope', 'choice-map': 'Option set mapping' };
export const INPUT_KIND_LABEL_MANY = { 'versioned-plan': 'Migration check plans', plan: 'Migration check plans (single)', action: 'Check actions', scope: 'Scopes', 'choice-map': 'Option set mappings' };
// the word a resource made without a name is named by (a plan of either kind: a migration check plan; backend input_store.NAME_WORD)
export const INPUT_NAME_WORD = { 'versioned-plan': 'Migration check plan', plan: 'Migration check plan', action: 'Check action', scope: 'Scope', 'choice-map': 'Option set mapping' };
// what each kind is, in a sentence, on the landing page and on the page of its list
export const INPUT_KIND_WHAT = {
  'versioned-plan': 'What a migration check runs, kept in versions: its two sides, its options, and the actions it holds in the order they run. Only the latest version is changed; any two are compared.',
  plan: 'A plan of one version: the names of its two sides, its options, and the actions it names (each a resource of its own), in the order they run.',
  action: 'One check of one pair of tables: a row count, or a row comparison saying which rows are checked, how a row finds its row, and how each column is judged the same.',
  scope: 'A set of tables, or of option sets: what is of concern on a side of a plan.',
  'choice-map': 'The values of an option set of the source written as those of the target, for the columns compared through it.',
};
export const INPUT_KIND_EMPTY = {
  'versioned-plan': 'No migration check plan yet: make one, then make its actions in it.',
  plan: 'No single migration check plan yet. A plan is made in versions unless a single one is wanted.',
  action: 'No check action yet: make one, choose its two tables, and say how they are compared.',
  scope: 'No scope yet.',
  'choice-map': 'No option set mapping yet.',
};
export const INPUT_NEW_LABEL = { 'versioned-plan': 'New migration check plan', plan: 'New single plan', action: 'New check action', scope: 'New scope', 'choice-map': 'New option set mapping' };

export const inputPath = (kind, id = '') => `${INPUT_ROOT}/${kind}${id ? `/${id}` : ''}`;
// the page of an action a versioned plan holds
export const inputPlanActionPath = (planId, actionId) => `${INPUT_ROOT}/versioned-plan/${planId}/action/${actionId}`;

export const CHECK_LABEL = { 'row-compare': 'Row comparison', 'row-count': 'Row count' };
export const CHECK_WHAT = {
  'row-compare': 'Every row of the source has its row in the target, and the two are the same, column by column.',
  'row-count': 'The source table and the target table hold as many rows (of each, those its conditions keep).',
};
export const SCOPE_TYPE_LABEL = { table: 'Tables', choice: 'Option sets' };
export const SCOPE_TYPE_ONE = { table: 'table', choice: 'option set' };
export const SIDE_LIST = ['source', 'target'];
export const SIDE_LABEL = { source: 'Source', target: 'Target' };
export const PLAN_OPTION_LIST = [
  ['batchSize', 'Rows per batch', 'A table is cut into batches of so many rows when it is about to be checked.'],
  ['pageSize', 'Rows per read', 'The rows of a batch read from the source in one request.'],
  ['maxConcurrency', 'Batches at once, at most', 'An upper bound: how many batches go at once also depends on the connections the plan is run with.'],
  ['sampleMax', 'Rows a receipt lists', 'Of each outcome that is a problem, the first rows a report carries.'],
  ['retryMax', 'Tries of a failed batch', 'How often a batch is tried again when it fails.'],
];

// the name a resource is shown by: its own; an action without one by its two tables; else greyed words
export function inputNameOf(resource, word = (text) => text) {
  if (!resource) return '';
  if (resource.nameShown) return resource.nameShown;
  if (resource.name) return resource.name;
  const side = (key) => resource[key]?.table?.name || resource[key]?.table?.logical || resource.tableBySide?.[key]?.name || resource.tableBySide?.[key]?.logical || '';
  if ((resource.kind ?? 'action') === 'action' && (side('source') || side('target'))) return `${side('source') || '…'} → ${side('target') || '…'}`;
  return word('Not named yet');
}

export const tableLabel = (table) => (table ? (table.name && table.name !== table.logical ? `${table.name} (${table.logical})` : table.logical) : '');

// what a resource holds, in a few words, from the counts the list answers
export function inputSummaryText(one, word) {
  if (one.problem) return word('Its file is not read');
  if (one.kind === 'plan') return word('{count} check actions', { count: one.actionCount ?? 0 });
  if (one.kind === 'versioned-plan') return word('{count} actions · version {number}', { count: one.actionCount ?? 0, number: one.versionCount ?? 1 });
  if (one.kind === 'action') return one.check === 'row-count' ? word('Row count') : word('Row comparison · {count} columns compared', { count: one.comparedCount ?? 0 });
  if (one.kind === 'scope') return word(one.type === 'choice' ? '{count} option sets' : '{count} tables', { count: one.itemCount ?? 0 });
  if (one.kind === 'choice-map') return word('{count} pairs', { count: one.pairCount ?? 0 });
  return '';
}

// the worst of the problems of a resource as a state of its mark: failed (an error), warning, or none
export const problemStatusOf = (one) => (one?.errorCount ? 'failed' : one?.warningCount ? 'warning' : '');
export const problemCountText = (one, word) => [one?.errorCount ? word('{count} to put right', { count: one.errorCount }) : '', one?.warningCount ? word('{count} to look at', { count: one.warningCount }) : ''].filter(Boolean).join(' · ');

// ---------- a rule: the format's shape, and the shape the forms of the Migration check speak

// an option set mapping a rule goes through: { ref, name } | { optionList, onMissing }  ⇄  { from: plan, key } | { from: inline, … }
export const mapToTool = (map) => (!map ? undefined : map.ref ? { from: 'plan', key: map.ref } : { from: 'inline', optionList: map.optionList ?? [], onMissing: map.onMissing ?? 'fail' });
export const mapToFormat = (map, nameOf) => (!map ? undefined : map.from === 'plan' ? { ref: map.key, name: nameOf(map.key) } : { optionList: map.optionList ?? [], onMissing: map.onMissing ?? 'fail' });

export function ruleToTool(rule) {
  if (rule?.choice?.by !== 'map') return rule;
  return { ...rule, choice: { by: 'map', map: mapToTool(rule.choice.map) } };
}

export function ruleToFormat(rule, nameOf) {
  if (rule?.choice?.by !== 'map') return rule;
  return { ...rule, choice: { by: 'map', map: mapToFormat(rule.choice.map, nameOf) } };
}

// a rule in words, in the language shown: the words of the Migration check for it
export function inputRuleText(rule, word, mapNameOf) {
  return ruleText(ruleToTool(rule), word, (ref) => (ref?.from === 'plan' ? mapNameOf(ref.key) : ref?.from === 'inline' ? word('its own mapping') : ''));
}

// What the forms of a rule read of an action (view/CheckPlanDialog.jsx RuleFields: plan, detail), built of an
// action of the format: its two tables, the option sets their columns use, the option set mappings kept here
// as the mappings of a plan (key: their id), and how the table a lookup refers to is read (recordTableRead)
export function actionDetailOf(action, mappingList, recordTableRead) {
  const plan = { id: '', paramList: [], choiceMapList: mappingList.map((one) => ({ key: one.id, name: one.nameShown || one.name || one.id, source: { choice: one.choiceBySide?.source ?? '' }, target: { choice: one.choiceBySide?.target ?? '' } })) };
  const detail = {
    action: { source: { param: 'source', table: action.source?.table?.logical ?? '' }, target: { param: 'target', table: action.target?.table?.logical ?? '' } },
    table: { source: action.source?.table ?? null, target: action.target?.table ?? null },
    choice: { source: action.source?.choiceList ?? [], target: action.target?.choiceList ?? [] },
    recordTableRead,
  };
  return { plan, detail };
}

// how a row is found, in words
export function inputIdentifyText(identify, word) {
  // an expression of pairs of columns: as the check says it (check-data.js identifyText)
  if (identify?.by === 'expression') return identifyText(identify, word);
  if (identify?.by !== 'key') return word('The same id');
  const columnList = identify.columnList ?? [];
  return columnList.length ? `${word('Found by key')}: ${columnList.map((one) => (one.source === one.target ? one.source : `${one.source} → ${one.target}`)).join(', ')}` : word('Found by key');
}

// the problems of a resource of one part of its page (a side, the key, the rules): what a section says under its title
const PROBLEM_PART = {
  'table-none': 'table', 'column-none': 'table', 'filter-column-none': 'row', 'filter-column-missing': 'row', 'key-none': 'identify', 'key-column-none': 'identify', 'key-column-missing': 'identify',
  'rule-twice': 'rule', 'rule-column-missing': 'rule', 'rule-target-none': 'rule', 'rule-lookup-type': 'rule', 'rule-record-none': 'rule', 'rule-record-open': 'rule', 'rule-choice-type': 'rule',
  'rule-map-empty': 'rule', 'rule-none': 'rule', 'reference-missing': 'reference', 'action-none': 'action', 'action-unread': 'action', 'action-problem': 'action', 'scope-type': 'scope',
  'item-none': 'item', 'pair-none': 'pair', 'pair-twice': 'pair', unread: 'file',
};
export const problemListOfPart = (problemList, part) => (problemList ?? []).filter((one) => (PROBLEM_PART[one.code] ?? '') === part);

// a problem of the backend in the language shown: by its code and what it is about (its English message when the app has no words for it)
const PROBLEM_TEXT = {
  'table-none': { source: 'The source table is not chosen yet.', target: 'The target table is not chosen yet.' },
  'column-none': { source: 'The source table has no column yet: read them from a database, or write them.', target: 'The target table has no column yet: read them from a database, or write them.' },
  'filter-column-none': { source: 'A condition of the source rows names no column.', target: 'A condition of the target rows names no column.' },
  'filter-column-missing': { source: 'A condition of the source rows names {column}, which its table does not have.', target: 'A condition of the target rows names {column}, which its table does not have.' },
  'key-none': 'Rows found by a key name the columns of the key.',
  'key-column-none': { source: 'A column of the key names no source column.', target: 'A column of the key names no target column.' },
  'key-column-missing': { source: 'The key names {column}, which the source table does not have.', target: 'The key names {column}, which the target table does not have.' },
  'rule-twice': '{column} has two rules: a column of the source has one.',
  'rule-column-missing': { source: 'A rule names {column}, which the source table does not have.', target: 'A rule names {column}, which the target table does not have.' },
  'rule-target-none': 'The rule of {column} names no column of the target.',
  'rule-lookup-type': '{column} is compared as a lookup, and is not a lookup on both sides.',
  'rule-record-none': 'The lookup {column} is compared by the records it refers to, and names no pair of their columns yet.',
  'rule-record-open': 'A pair of columns of the records {column} refers to is not complete.',
  'rule-choice-type': '{column} is compared as an option set, and is not one on both sides.',
  'rule-map-empty': 'The option set mapping of {column} has no pair yet.',
  'rule-none': 'No column is compared yet: every row found is the same.',
  'action-none': 'The plan has no action yet.',
  'action-problem': 'The action {name} is not complete: {count} to put right.',
  'item-none': 'The scope names nothing yet: it narrows nothing.',
  'pair-none': 'The mapping has no pair yet.',
  'pair-twice': 'The source value {value} is mapped twice.',
};
const REFERENCE_MISSING_TEXT = {
  action: 'The action {name} is not here: it is left out.',
  scope: 'The scope {name} is not here: it narrows nothing.',
  'choice-map': 'The option set mapping {name} the rule of {column} goes through is not here.',
};

export function problemText(problem, word) {
  if (problem.code === 'reference-missing' && REFERENCE_MISSING_TEXT[problem.kind]) return word(REFERENCE_MISSING_TEXT[problem.kind], { name: problem.name || problem.id, column: problem.column ?? '' });
  const said = PROBLEM_TEXT[problem.code];
  const text = typeof said === 'string' ? said : said?.[problem.side];
  return text ? word(text, { column: problem.column ?? '', name: problem.name || word('Not named yet'), count: problem.count ?? '', value: String(problem.value ?? '') }) : problem.message;
}

// ---------- a pack

// a versioned plan whose history here the pack goes on from: its later versions are added (continues); one
// whose history here goes on from the pack's: nothing to take (earlier)
export const PACK_STATE_LABEL = { new: 'New here', same: 'The same as here', differs: 'Here already, and different', continues: 'Here with fewer versions: the later ones are added',
  earlier: 'Here already, with later versions' };
export const PACK_STATE_STATUS = { new: 'completed', same: 'pending', differs: 'warning', continues: 'completed', earlier: 'pending' };
export const PACK_IMPORTED_LABEL = { added: 'Added', replaced: 'Replaced', copied: 'Taken in beside the one here', same: 'The same: left', skipped: 'Left as it is here', extended: 'Its later versions added' };
export const CONFLICT_CHOICE_LIST = [
  { value: 'copy', label: 'Keep both', description: 'What the pack holds is taken in beside the one here, under an id of its own; what the pack names of it follows.' },
  { value: 'replace', label: 'Take the pack\'s', description: 'What the pack holds replaces the one here: what was written here of it is gone.' },
  { value: 'skip', label: 'Keep mine', description: 'The one here stays as it is: that resource of the pack is not taken.' },
];

// the first name of a pack: the name of the only thing chosen, else what it is of
export const packNameOf = (chosenList, word) => (chosenList.length === 1 ? chosenList[0].nameShown || chosenList[0].name || '' : '');
