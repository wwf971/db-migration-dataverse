import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';
import { stringify } from 'yaml';

// The ETL operators as the renderer reads them (etl/etl-op.js, etl/etl-diagram.js), what the pages of
// the tool Migration check compute (view/check-data.js), the scenes of a check plan
// (graph/check-plan-scenes.js), their drafts (graph/check-plan-scene-edit.js) and the tools a path is
// shown in (tool.js)
let server, op, diagram, data, scenes, edit, tool, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  op = await server.ssrLoadModule('/src/etl/etl-op.js');
  diagram = await server.ssrLoadModule('/src/etl/etl-diagram.js');
  data = await server.ssrLoadModule('/src/view/check-data.js');
  scenes = await server.ssrLoadModule('/src/graph/check-plan-scenes.js');
  edit = await server.ssrLoadModule('/src/graph/check-plan-scene-edit.js');
  tool = await server.ssrLoadModule('/src/tool.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

// ---------- the operators

test('the operators are read from the declaration of the backend: grouped, each for the type classes it names', () => {
  assert.ok(op.ETL_OP_BY['half-width'] && op.ETL_OP_BY.abandon && op.ETL_FILTER_OP_BY['starts-with']);
  assert.equal(op.typeClassOf('Memo'), 'text');
  assert.equal(op.typeClassOf('Money'), 'number');
  assert.equal(op.typeClassOf('Picklist'), 'choice');
  assert.equal(op.typeClassOf('Virtual'), '');
  const groupList = op.etlOpGroupList('text');
  const offered = groupList.flatMap((group) => group.opList);
  assert.equal(offered.find((one) => one.id === 'half-width').isFit, true);
  assert.equal(offered.find((one) => one.id === 'round').isFit, false);
  // an operator saying nothing of types is for any value; one never chosen by hand is not offered
  assert.equal(offered.find((one) => one.id === 'default').isFit, true);
  assert.ok(offered.every((one) => one.isOffered !== false));
  assert.ok(groupList.every((group) => group.opList.length > 0));
  // a column type of no class is offered everything
  assert.ok(op.etlOpGroupList('').flatMap((group) => group.opList).every((one) => one.isFit));
});

test('a step: what it lacks, in a few words, the class of the value after it, a parameter typed in a field', () => {
  assert.equal(op.stepProblem({ op: 'trim' }), '');
  assert.equal(op.stepProblem({ op: 'truncate' }), 'truncate names no length');
  assert.equal(op.stepProblem({ op: 'upn' }), 'upn names no domain');
  assert.equal(op.stepProblem({ op: 'const' }), 'const names no value');
  assert.equal(op.stepProblem({ op: 'const', value: null }), '');
  assert.match(op.stepProblem({ op: 'nope' }), /unknown operator/);
  assert.equal(op.stepText({ op: 'truncate', length: 20 }), `${op.ETL_OP_BY.truncate.label} (20)`);
  assert.equal(op.stepText({ op: 'digits', name: 'no hyphen' }), 'no hyphen');
  assert.equal(op.stepText({ op: 'trim' }, (text) => `«${text}»`), `«${op.ETL_OP_BY.trim.label}»`);
  assert.equal(op.stepListText([{ op: 'trim' }, { op: 'lower' }]), `${op.ETL_OP_BY.trim.label} → ${op.ETL_OP_BY.lower.label}`);
  assert.equal(op.stepListIsAbandoned([{ op: 'trim' }, { op: 'abandon' }]), true);
  assert.equal(op.typeClassAfter({ op: 'string' }, 'number'), 'text');
  assert.equal(op.typeClassAfter({ op: 'round' }, 'number'), 'number');
  assert.equal(op.typeClassAfter({ op: 'trim' }, 'text'), 'text');
  assert.equal(op.typeClassAfter({ op: 'map' }, 'text'), '');
  const map = { key: 'map', type: 'map' };
  assert.deepEqual(op.stepParamValue(map, 'a=1, b = x=y'), { a: '1', b: 'x=y' });
  assert.equal(op.stepParamText(map, { a: '1', b: '2' }), 'a=1, b=2');
  assert.equal(op.stepParamValue({ type: 'number' }, ''), undefined);
  assert.equal(op.stepParamValue({ type: 'number' }, '12'), 12);
});

test('a row filter: in words, as an editor holds it and back, what a condition lacks, a value as its column types it', () => {
  const filter = { op: 'and', itemList: [
    { op: 'starts-with', column: 'domainname', value: 'CORP\\' },
    { op: 'not', itemList: [{ op: 'is-empty', column: 'fullname' }] },
    { op: 'or', itemList: [{ op: 'eq', column: 'kind', value: 1 }, { op: 'in', column: 'kind', value: [2, 3] }] },
  ] };
  const text = op.filterText(filter);
  assert.match(text, /^domainname .*"CORP\\" and not \(fullname .*\) and \(kind .* 1 or kind .* 2, 3\)$/);
  assert.equal(op.filterText(filter, { columnLabelOf: (logical) => logical.toUpperCase() }).startsWith('DOMAINNAME '), true);
  assert.equal(op.filterText(null), '');
  assert.deepEqual(op.filterColumnList(filter).sort(), ['domainname', 'fullname', 'kind']);
  // an editor always holds a group; a group of one condition is kept as that condition, an empty one as nothing
  const one = { op: 'eq', column: 'a', value: 1 };
  assert.deepEqual(op.filterEditStart(one), { op: 'and', itemList: [one] });
  assert.deepEqual(op.filterEditEnd(op.filterEditStart(one)), one);
  assert.equal(op.filterEditEnd({ op: 'and', itemList: [{ op: 'or', itemList: [] }] }), null);
  assert.deepEqual(op.filterEditEnd({ op: 'not', itemList: [one] }), { op: 'not', itemList: [one] });
  assert.equal(op.filterProblem(filter), '');
  assert.equal(op.filterProblem({ op: 'eq', column: '', value: 1 }), 'a condition names its column');
  assert.equal(op.filterProblem({ op: 'eq', column: 'a' }), 'a condition takes a value');
  assert.equal(op.filterProblem({ op: 'in', column: 'a', value: [] }), 'a condition of a list takes its values');
  assert.equal(op.filterProblem({ op: 'is-empty', column: 'a' }), '');
  assert.equal(op.filterProblem({ op: 'and', itemList: [one, { op: 'gt', column: 'b' }] }), 'a condition takes a value');
  assert.equal(op.filterValueOf('12', 'number'), 12);
  assert.equal(op.filterValueOf('12', 'text'), '12');
  assert.equal(op.filterValueOf('true', 'boolean'), true);
  assert.equal(op.filterValueOf('', 'number'), undefined);
});

test('a pipeline is drawn from its source to its target, a card per step; a check meets in the middle; an abandoned one ends there', () => {
  const column = { source: { title: 'Phone', text: 'new_phone' }, target: { title: 'Phone', text: 'new_phone' } };
  const carried = diagram.etlPipelineDiagramBuild({ ...column, stepList: [{ op: 'digits' }, { op: 'check-length', length: 15 }] });
  assert.deepEqual(carried.nodes.map((node) => node.id), ['source', 'step-0', 'step-1', 'target']);
  assert.equal(carried.connections.length, 3);
  // left to right, no card over another
  for (let index = 1; index < carried.nodes.length; index += 1) assert.ok(carried.nodes[index].position.x >= carried.nodes[index - 1].position.x + carried.nodes[index - 1].size.width);
  const judged = diagram.etlPipelineDiagramBuild({ ...column, stepList: [{ op: 'trim' }], targetStepList: [{ op: 'lower' }], isJudged: true });
  const idList = judged.nodes.map((node) => node.id);
  assert.ok(idList.indexOf('source') < idList.findIndex((id) => id.includes('judge')) && idList.findIndex((id) => id.includes('judge')) < idList.indexOf('target'));
  assert.equal(judged.nodes.length, 5);
  const gone = diagram.etlPipelineDiagramBuild({ ...column, stepList: [{ op: 'trim' }, { op: 'abandon' }, { op: 'lower' }] });
  assert.deepEqual(gone.nodes.map((node) => node.id), ['source', 'step-0', 'abandon']);
});

// ---------- what the pages compute

test('a rule and a key in words', () => {
  assert.equal(data.ruleText({ compare: 'same' }), 'The same value');
  assert.equal(data.ruleText({}), 'The same value');
  assert.equal(data.ruleText({ compare: 'ignore', reason: 'written by the platform' }), 'Not compared: written by the platform');
  assert.equal(data.ruleText({ judge: 'ignore', compare: 'same' }), 'Not compared');
  assert.equal(data.ruleText({ compare: 'pipeline', stepList: [{ op: 'abandon' }] }), 'Not compared');
  assert.equal(data.ruleText({ compare: 'pipeline', stepList: [] }), 'The same value');
  assert.match(data.ruleText({ compare: 'pipeline', stepList: [{ op: 'trim' }], targetStepList: [{ op: 'lower' }] }), /＝.*\(target\)$/);
  assert.equal(data.ruleText({ compare: 'lookup', lookup: { by: 'name' } }), 'The same name, whatever the ids');
  assert.equal(data.ruleText({ compare: 'lookup', lookup: { by: 'id', isNameChecked: true } }), 'The same record: the same id and the same name');
  assert.equal(data.ruleText({ compare: 'lookup' }), 'The same record: the same id');
  assert.equal(data.ruleText({ compare: 'choice' }), 'The same option value');
  assert.equal(data.ruleText({ compare: 'choice', choice: { by: 'label' } }), 'The same label');
  assert.equal(data.ruleText({ compare: 'choice', choice: { by: 'map', map: { from: 'plan', key: 'k' } } }, undefined, (ref) => `map ${ref.key}`), 'Through an option set mapping: map k');
  assert.equal(data.identifyText(null), 'The same id');
  assert.equal(data.identifyText({ by: 'key', columnList: [{ source: 'code', target: 'code' }, { source: 'dn', target: 'dn', stepList: [{ op: 'lower' }] }] }),
    `Found by key: code ＝ code, dn (${op.ETL_OP_BY.lower.label}) ＝ dn`);
  assert.deepEqual(data.compareCountOf([{ compare: 'same' }, {}, { compare: 'pipeline' }, { judge: 'ignore', compare: 'pipeline' }, { compare: 'ignore' }]),
    { same: 2, pipeline: 1, lookup: 0, choice: 0, ignore: 2 });
});

test('how a row finds its row: an expression in words, and the ways as a form offers them, in Japanese too', () => {
  const expression = { op: 'and', itemList: [{ source: 'code', target: 'code' }, { op: 'not', itemList: [{ source: 'dn', target: 'name', stepList: [{ op: 'lower' }] }] }] };
  assert.equal(data.identifyText({ by: 'expression', expression }), `Found by an expression: code ＝ code and not (dn (${op.ETL_OP_BY.lower.label}) ＝ name)`);
  const word = (text) => ja.JA[text] ?? text;
  assert.equal(data.identifyText({ by: 'expression', expression: { op: 'or', itemList: [{ source: 'a', target: 'b' }, { source: 'c', target: 'd' }] } }, word), '条件式: a ＝ b または c ＝ d');
  // a key of one column and of several are one way of the data, two of the form
  assert.deepEqual(data.IDENTIFY_MODE_LIST.map((one) => [one.id, one.by]), [['guid', 'guid'], ['key-one', 'key'], ['key', 'key'], ['expression', 'expression']]);
  assert.deepEqual([null, { by: 'key', columnList: [{}] }, { by: 'key', columnList: [{}, {}] }, { by: 'expression' }].map(data.identifyModeOf), ['guid', 'key-one', 'key', 'expression']);
  assert.deepEqual(data.IDENTIFY_MODE_LIST.map((one) => word(one.label)), ['同じ GUID', '同じ列の値（1 つの列）', '同じ列の値（複数の列、すべて一致）', '条件式（AND・OR・NOT）']);
  const wordList = [...Object.values(data.IDENTIFY_LABEL), ...data.IDENTIFY_MODE_LIST.flatMap((one) => [one.label, one.what])];
  assert.deepEqual(wordList.filter((text) => !(text in ja.JA)), []);
});

test('the rows a filter keeps are said in the language shown, else in the words of the backend, else as every row', () => {
  const word = (text) => ({ 'every row': 'すべての行', 'is empty': 'が空' }[text] ?? text);
  assert.equal(data.filterShownOf({ op: 'is-empty', column: 'a' }, 'a is empty', word), 'a が空');
  assert.equal(data.filterShownOf(null, 'a is empty', word), 'a is empty');
  assert.equal(data.filterShownOf(null, '', word), 'すべての行');
});

test('a filter is a sentence in the order of the language shown: in Japanese the value stands before its condition', () => {
  const word = (text) => ja.JA[text] ?? text;
  const filter = { op: 'and', itemList: [
    { op: 'starts-with', column: 'domainname', value: 'CORP\\' },
    { op: 'not', itemList: [{ op: 'is-empty', column: 'fullname' }] },
    { op: 'in', column: 'kind', value: [2, 3] },
  ] };
  assert.equal(op.filterText(filter, { word }), 'domainname が "CORP\\" で始まる かつ （fullname が空）ではない かつ kind が 2, 3 のいずれか');
  assert.equal(op.filterText({ op: 'eq', column: 'statecode', value: 0 }, { word }), 'statecode が 0 と等しい');
  // a value holding braces is a value, not a place of the sentence
  assert.equal(op.filterText({ op: 'eq', column: 'a', value: '{op}' }), 'a is "{op}"');
});

test('the counts of an action, the state of a batch and of an execution', () => {
  assert.equal(data.countText({ same: 153, different: 1, missing: 2, ambiguous: 0, failed: 0 }), '153 rows the same · 1 rows different · 2 rows missing');
  assert.equal(data.countText({ sourceCount: 300, targetCount: 0 }, (text, param) => text.replace('{source}', param.source).replace('{target}', param.target)), '300 in the source, 0 in the target');
  assert.equal(data.countText(null), '');
  assert.equal(data.problemCountOf({ same: 5, different: 1, missing: 2, ambiguous: 1, failed: 1 }), 5);
  assert.equal(data.batchStateOf({ state: 'pending' }), 'pending');
  assert.equal(data.batchStateOf({ state: 'running' }), 'running');
  assert.equal(data.batchStateOf({ state: 'failed' }), 'failed');
  assert.equal(data.batchStateOf({ state: 'done', count: { same: 100 } }), 'clean');
  assert.equal(data.batchStateOf({ state: 'done', result: { count: { same: 99, missing: 1 } } }), 'problem');
  assert.equal(data.batchStateOf({ state: 'done', count: { sourceCount: 3, targetCount: 3 } }), 'clean');
  assert.equal(data.batchStateOf({ state: 'done', count: { sourceCount: 3, targetCount: 2 } }), 'problem');
  assert.ok(data.BATCH_STATE_LIST.some((one) => one.id === data.batchStateOf({ state: 'done', count: {} })));
  assert.equal(data.checkExecStatusOf({ state: 'before' }), 'created');
  assert.equal(data.checkExecStatusOf({ state: 'ongoing' }), 'running');
  assert.equal(data.checkExecStatusOf({ state: 'paused', reason: 'crash' }), 'interrupted');
  assert.equal(data.checkExecStatusOf({ state: 'paused' }), 'paused');
  assert.equal(data.checkExecStatusOf({ state: 'complete', isClean: true }), 'completed');
  assert.equal(data.checkExecStatusOf({ state: 'complete', isClean: false }), 'warning');
  assert.equal(data.checkExecStateWord({ state: 'complete', isClean: false }), 'complete: with differences');
  assert.equal(data.checkExecStateWord({ state: 'paused', reason: 'failed' }), 'paused: a batch failed');
});

test('the batches of an execution become blocks by action; a row that differs is said column by column', () => {
  const [section] = data.checkBlockMap([
    { id: 'a1', name: 'Area', state: 'done', summary: 'x', batchList: [{ index: 0, state: 'done', rowCount: 10, result: { count: { same: 9, different: 1 } } }, { index: 1, state: 'running', rowCount: 4 }] },
    { id: 'a2', name: 'Member', state: 'pending', batchList: [] },
  ]);
  assert.deepEqual(section.groupList.map((group) => group.blockList.map((block) => block.state)), [['problem', 'running'], []]);
  assert.equal(section.groupList[0].blockList[0].title, 'Batch {index} of {count}');
  assert.equal(section.groupList[1].emptyText, 'not started');
  // where an action is stands in its status, not under its name
  assert.deepEqual([section.groupList[1].status, section.groupList[1].note], [{ label: 'waiting', tone: 'slate' }, undefined]);
  assert.deepEqual(data.diffLineList([{ column: 'name', source: 'A', target: 'B' }, { column: 'phone', source: '03-1', expected: '031', target: '0312', actual: '0312' }, { column: 'owner', part: 'name', source: null, target: 'X' }]),
    [{ column: 'name', source: 'A', target: 'B', why: 'The values differ' }, { column: 'phone', source: '03-1 → 031', target: '0312 → 0312', why: 'The values differ' }, { column: 'owner (name)', source: '–', target: 'X', why: 'The names differ' }]);
  assert.equal(data.outcomeDetailText({ outcome: 'different', diff: [{ column: 'name', source: 'A', target: 'B' }] }), 'name: A / B');
  assert.equal(data.outcomeDetailText({ outcome: 'failed', reason: 'key is empty' }), 'key is empty');
});

test('a batch going shows the number of its worker: its place among the workers of its parameter', () => {
  const workerList = [
    { id: 'source:c1:1', param: 'source', label: 'Legacy #1', doing: null },
    { id: 'source:c1:2', param: 'source', label: 'Legacy #2', doing: { kind: 'batch', action: 'a1', index: 1 } },
    { id: 'target:c2:1', param: 'target', label: 'Cloud', doing: { kind: 'batch', action: 'a1', index: 1 } },
  ];
  const [section] = data.checkBlockMap([{ id: 'a1', name: 'Area', state: 'running', batchList: [{ index: 0, state: 'done', rowCount: 10, result: { count: { same: 10 } } }, { index: 1, state: 'running', rowCount: 4 }] }], undefined, workerList);
  const [done, going] = section.groupList[0].blockList;
  assert.equal(done.mark, undefined);
  assert.equal(going.mark, '2');
  assert.equal(going.fieldList.find((one) => one.label === 'Workers').value, 'Legacy #2, Cloud');
});

// ---------- the scenes of a plan

const column = (logical, type = 'String', more = {}) => ({ logical, name: logical.toUpperCase(), type, ...more });
const plan = {
  id: 'p1', name: 'P', isRunnable: true, option: { batchSize: 100 },
  paramList: [{ id: 'source', type: 'database', name: 'Legacy', database: 'd1', throughName: 'Legacy (local)' }, { id: 'target', type: 'database', name: 'Cloud', database: 'd2', throughName: 'Cloud (local)' }],
  tableByParam: {
    source: { m: { logical: 'm', name: 'Member', primaryId: 'mid', columnList: [column('mid', 'Uniqueidentifier', { isPrimaryId: true }), column('town'), column('kind', 'Picklist', { choice: 'kind' }), column('web'), column('mas', 'Lookup')] } },
    target: { m2: { logical: 'm2', name: 'Member 2', primaryId: 'm2id', columnList: [column('m2id', 'Uniqueidentifier', { isPrimaryId: true }), column('town'), column('kind2', 'Picklist', { choice: 'kind2' }), column('mas', 'Lookup'), column('origin')] } },
  },
  choiceByParam: {
    source: { kind: { name: 'kind', optionList: [{ value: 1, label: 'One' }] } },
    target: { kind2: { name: 'kind2', optionList: [{ value: 10, label: 'One' }] } },
  },
  choiceMapList: [{ key: 'kind', name: 'Kind', source: { param: 'source', choice: 'kind' }, target: { param: 'target', choice: 'kind2' }, optionList: [{ source: 1, target: 10 }], onMissing: 'fail' }],
  execList: [],
  actionList: [
    { id: 'a1', kind: 'row-compare', name: 'Member', source: { param: 'source', table: 'm' }, target: { param: 'target', table: 'm2' }, isRunnable: true, problemList: [],
      column: { from: 'inline', columnList: [{ source: 'town', target: 'town', compare: 'pipeline' }, { source: 'web', compare: 'ignore', reason: 'gone' }] },
      resolved: { name: 'Member', identify: { by: 'guid' }, batchSize: 100, columnList: [
        { source: 'town', target: 'town', compare: 'pipeline', stepList: [{ op: 'trim' }], targetStepList: [{ op: 'lower' }] },
        { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', name: 'Kind' } },
        { source: 'mas', target: 'mas', compare: 'lookup', lookup: { by: 'name' } },
        { source: 'web', judge: 'ignore', reason: 'gone' },
        { target: 'origin', compare: 'pipeline', stepList: [{ op: 'const', value: 'legacy' }] }] } },
    { id: 'a2', kind: 'row-compare', name: 'Member again', source: { param: 'source', table: 'm' }, target: { param: 'target', table: 'm2' }, isDisabled: true, problemList: [],
      resolved: { identify: { by: 'key', columnList: [{ source: 'town', target: 'town' }] }, columnList: [] } },
    { id: 'a3', kind: 'row-compare', name: 'Unresolved', source: { param: 'source', table: 'gone' }, target: { param: 'target', table: 'm2' }, problemList: [{ level: 'error', message: 'no table gone' }] },
  ],
};

// what the commands do, written down
function actBuild() {
  const log = [];
  const act = {
    log,
    dialogOpen: (dialog, param) => log.push(['dialog', dialog, param]),
    call: async (name, param) => {
      log.push(['call', name, param]);
      if (name === 'check/plan/table/list') return { tableList: Object.values(plan.tableByParam[param.param] ?? {}), choiceList: Object.values(plan.choiceByParam[param.param] ?? {}) };
      if (name === 'check/plan/action/add') return { addedList: ['a4'] };
      return {};
    },
    run: async (key, work) => work(),
    go: (path) => log.push(['go', path]),
    reload: async () => { log.push(['reload']); },
    sceneGo: async (path) => { log.push(['scene', path]); },
    execNew: () => log.push(['exec']),
    listOf: () => [{ id: 'd3', name: 'Third' }],
    // the card of a card of the scene of a column, in its edit (view/CheckRuleCard.jsx): its words, here
    columnCard: ({ nodeId, part }) => `card ${nodeId} ${part.kind}`,
  };
  return act;
}

const linesAreDrawable = (diagram) => {
  const nodeById = new Map(diagram.nodes.map((node) => [node.id, node]));
  for (const line of diagram.connections) {
    for (const role of ['source', 'target']) {
      const node = nodeById.get(line[role].nodeId);
      assert.ok(node, `${line.id}.${role}: no node ${line[role].nodeId}`);
      assert.ok((node.handles ?? []).some((handle) => handle.id === line[role].handleId), `${line.id}.${role}: no handle ${line[role].handleId} on ${node.id}`);
    }
  }
};

test('the plan is a block board: its parameters, its actions numbered in the order they run, its option set mappings, a line from what each uses', () => {
  const provider = scenes.checkPlanProviderBuild(plan, { act: actBuild() });
  const root = provider.sceneGet('/plan');
  assert.deepEqual(root.viewList.map((one) => one.id), ['board', 'tables']);
  const board = root.viewList[0].diagram;
  const at = (id) => board.nodes.find((node) => node.id === id);
  assert.ok(at('block:param') && at('block:action') && at('block:choice'));
  assert.deepEqual(board.nodes.filter((node) => node.id.startsWith('action:')).map((node) => node.data.title), ['1. Member', '2. Member again', '3. Unresolved']);
  assert.equal(at('action:a2').data.badge, 'off');
  assert.equal(at('action:a3').data.statusTone, 'red');
  assert.equal(at('action:a1').link, '/plan/actions/a1');
  assert.equal(at('choice:kind').link, '/plan/mappings/kind');
  // a click never opens what can be done with a thing (that is a right-click): a parameter has no
  // link; a dashed row is a button making something, and starts that command
  assert.equal(at('param:source').link, undefined);
  assert.equal(at('ghost:action').link, 'command:action-new');
  assert.equal(at('head:action').link, '/plan/actions');
  for (const one of [board, root.viewList[1].diagram]) assert.ok(!one.nodes.some((node) => node.link === 'command:') && !one.connections.some((line) => line.link === 'command:'));
  // a line from a map to the actions going through it: the parameters every action uses are not lines
  assert.deepEqual(board.connections.map((line) => line.id), ['use:choice:kind>action:a1']);
  linesAreDrawable(board);
  assert.ok(at('block:choice').position.x < at('block:action').position.x);
  // by table: a line per action whose tables are read, labelled with its number, opening it
  const tables = root.viewList[1].diagram;
  assert.deepEqual(tables.connections.map((line) => line.id), ['action:a1', 'action:a2']);
  assert.equal(tables.connections[0].link, '/plan/actions/a1');
  assert.match(tables.connections[0].label.text, /^1\. /);
  linesAreDrawable(tables);
  // every segment of a path is a scene: the plan, its actions, one of them
  assert.deepEqual(provider.childListGet('/plan').map((one) => one.path), ['/plan/actions', '/plan/mappings']);
  assert.deepEqual(provider.childListGet('/plan/actions').map((one) => one.path), ['/plan/actions/a1', '/plan/actions/a2', '/plan/actions/a3']);
  assert.equal(provider.labelGet('/plan/actions/a2'), '2. Member again');
  // the actions in the order they run: an arrow from each to the next
  const order = provider.sceneGet('/plan/actions').diagram;
  assert.deepEqual(order.nodes.map((node) => node.data.title), ['1. Member', '2. Member again', '3. Unresolved']);
  assert.deepEqual(order.connections.map((line) => [line.source.nodeId, line.target.nodeId]), [['action:a1', 'action:a2'], ['action:a2', 'action:a3']]);
  linesAreDrawable(order);
  assert.equal(provider.sceneGet('/plan/mappings').diagram.nodes[0].link, '/plan/mappings/kind');
});

test('an action is its two tables: each column of the source says how it is compared, a line to the column it is held against; its settings are a label', () => {
  const provider = scenes.checkPlanProviderBuild(plan, { act: actBuild() });
  const scene = provider.sceneGet('/plan/actions/a1');
  const { diagram } = scene;
  const node = (id) => diagram.nodes.find((one) => one.id === id);
  const line = (id) => diagram.connections.find((one) => one.id === id);
  const column = (id) => node('source').data.columns.find((one) => one.id === id);
  // the title is its name alone (typed where it stands); its place in the order is said by the path
  assert.equal(scene.title, 'Member');
  assert.equal(scene.label, '1. Member');
  // a click on a thing starts no edit (the pencil of the bar does) and opens no form, a right-click gives its
  // commands: the labels of its two basic things lead to the scenes drawing them, read only, as do the lines of
  // the key; the line of each column leads to the scene of that column (a constant's: target:{column})
  assert.deepEqual(diagram.nodes.filter((one) => one.link).map((one) => [one.id, one.link]),
    [['identify', '/plan/actions/a1/rows:found-by'], ['filter', '/plan/actions/a1/rows:source'], ['filter-target', '/plan/actions/a1/rows:target']]);
  assert.deepEqual(diagram.connections.filter((one) => one.link).map((one) => [one.id, one.link]),
    [['rule:town', '/plan/actions/a1/town'], ['rule:kind', '/plan/actions/a1/kind'], ['rule:mas', '/plan/actions/a1/mas'], ['rule:target:origin', '/plan/actions/a1/target:origin'], ['identify:0', '/plan/actions/a1/rows:found-by']]);
  assert.ok(diagram.connections.filter((one) => one.link).every((one) => one.linkTitle));
  assert.ok(![...diagram.nodes, ...diagram.connections].some((one) => String(one.link ?? '').startsWith('command:')), 'no form from a click');
  // the settings: a label carrying what the edit card shows beside it, some of it only said
  const settings = node('settings');
  assert.equal(settings.renderer.type, 'card-label');
  assert.deepEqual(settings.data.propertyList.map((one) => [one.id, Boolean(one.isReadOnly)]), [['name', false], ['checks', true], ['isEnabled', false], ['batchSize', false], ['ruleFrom', true], ['note', false]]);
  assert.equal(settings.data.name, 'Member');
  assert.equal(settings.data.isEnabled, true);
  // how each column is compared: a choice in its row, among the ways its kind can take
  assert.deepEqual(node('source').data.fieldExtraList.map((one) => [one.id, one.kind, one.valuesKey]), [['compare', 'enum', 'compareValueList']]);
  assert.equal(column('town').compare, 'kept');
  assert.ok(column('town').compareLabels.kept.length > 0);
  assert.equal(column('kind').compare, 'map:kind');
  assert.equal(column('mas').compare, 'lookup-name');
  assert.equal(column('web').compare, 'ignore');
  assert.equal(column('web').reason, 'gone');
  assert.equal(column('mid').compare, '');
  assert.deepEqual(column('mas').compareValueList, ['', 'ignore', 'same', 'lookup-id', 'lookup-id-name', 'lookup-name']);
  assert.deepEqual(column('kind').compareValueList, ['', 'ignore', 'same', 'choice-value', 'choice-label', 'map:kind']);
  assert.deepEqual(column('town').compareValueList, ['', 'ignore', 'same', 'kept']);
  assert.equal(node('source').data.fieldExtraList[0].valueLabels['map:kind'], 'via Kind');
  // a line per column compared, none for one that is not: no card of the columns not compared; and the line of how a row finds its row
  assert.deepEqual(diagram.connections.map((one) => one.id).sort(), ['identify:0', 'rule:kind', 'rule:mas', 'rule:target:origin', 'rule:town']);
  assert.deepEqual([line('rule:kind').source.handleId, line('rule:kind').target.handleId], ['c-kind', 'c-kind2']);
  // every line says how its column is compared: the words of its way, or of its rule as written
  assert.equal(line('rule:mas').label.text, 'same name');
  assert.equal(line('rule:kind').label.text, 'via Kind');
  assert.equal(line('rule:town').label.text, column('town').compareLabels.kept);
  assert.equal(line('rule:target:origin').label.text, 'constant');
  assert.ok(!diagram.nodes.some((one) => one.renderer.type === 'operator-abandon'));
  // where a line may be drawn from and to is seen when reading too: the squares of the handles (those of a key are no place to draw from)
  const columnHandleList = (id) => node(id).handles.filter((handle) => handle.id.startsWith('c-'));
  assert.ok([...columnHandleList('source'), ...columnHandleList('target')].every((handle) => handle.isMarkerHidden === false));
  // the second view: what is not compared too, a line from each such column to 廃棄, dashed, saying why
  assert.deepEqual(scene.viewList.map((one) => one.id), ['compared', 'abandon']);
  const abandonView = scene.viewList[1];
  // a 廃棄 per column not compared, the one to draw to under them
  assert.deepEqual(abandonView.diagram.nodes.filter((one) => one.renderer.type === 'operator-abandon').map((one) => one.id), ['abandon:web', 'abandon']);
  const toAbandon = abandonView.diagram.connections.find((one) => one.source.handleId === 'c-web');
  assert.deepEqual([toAbandon.target.nodeId, toAbandon.label.text, Boolean(toAbandon.style.strokeDasharray)], ['abandon:web', 'gone', true]);
  // the labels of the lines of the columns stand in one band beside the source: as far along each line, one under another
  for (const view of scene.viewList) {
    const distanceList = view.diagram.connections.filter((one) => one.source.nodeId === 'source' && one.label).map((one) => one.label.distance);
    assert.ok(distanceList.length > 1 && distanceList.every((one) => typeof one === 'number' && one === distanceList[0]), JSON.stringify(distanceList));
  }
  assert.notEqual(abandonView.edit, scene.edit);
  assert.equal(abandonView.edit.source, abandonView.diagram);
  // every row has its handle, so a line can be drawn from any column; a column of the source has one rule
  assert.equal(columnHandleList('source').length, 5);
  assert.ok(columnHandleList('source').every((handle) => handle.attachPolicy === 'single' && handle.direction === 'out'));
  assert.ok(node('target').handles.every((handle) => handle.direction === 'in'));
  // a constant starts from a card of its own, its value its words
  assert.equal(line('rule:target:origin').source.nodeId, 'const:origin');
  assert.equal(node('const:origin').data.description, 'legacy');
  linesAreDrawable(diagram);
  for (const one of diagram.connections) assert.ok(one.route, `${one.id} is routed`);
  // the scene is its own draft: edited where it is drawn, its structure given
  assert.equal(scene.edit.source, diagram);
  assert.equal(scene.edit.isStructureFixed, true);
  assert.equal(scene.edit.isTitleEditable, true);
  assert.equal(scenes.compareShortOf({ source: 'a', target: 'a', compare: 'same' }), 'same value');
  assert.equal(scenes.compareShortOf({ source: 'a', target: 'a', compare: 'lookup', lookup: { by: 'id', isNameChecked: true } }), 'same id and name');
  // an action whose table is gone: its labels, with what is wrong; nothing of it is a draft
  const unresolvedScene = provider.sceneGet('/plan/actions/a3');
  const unresolved = unresolvedScene.diagram;
  assert.deepEqual(unresolved.nodes.map((one) => one.id), ['settings', 'identify', 'filter', 'filter-target']);
  assert.equal(unresolved.nodes[0].data.statusTone, 'red');
  assert.match(unresolved.nodes[0].data.problemText, /no table gone/);
  assert.equal(unresolvedScene.edit, undefined);
  // a mapping: its two option sets, the source saying what each option is written as, a line per pair
  const choiceScene = provider.sceneGet('/plan/mappings/kind');
  const choice = choiceScene.diagram;
  assert.equal(choice.connections.length, 1);
  assert.deepEqual(choice.nodes.find((one) => one.id === 'source').data.fields.map((field) => [field.id, Boolean(field.isReadOnly)]), [['value', true], ['label', true], ['target', false]]);
  assert.deepEqual(choice.nodes.find((one) => one.id === 'source').data.rows, [{ id: 'o1', value: '1', label: 'One', target: '10' }]);
  assert.equal(choice.nodes.find((one) => one.id === 'settings').data.onMissing, 'fail');
  assert.equal(choiceScene.edit.source, choice);
  linesAreDrawable(choice);
});

test('what makes, orders or removes something is a command, scene by scene; a value of an action or of a mapping is none', async () => {
  const act = actBuild();
  const provider = scenes.checkPlanProviderBuild(plan, { act });
  const idsOf = (answer) => (Array.isArray(answer) ? answer : answer.list).map((one) => one.id);
  const planCommand = provider.commandListGet('/plan', { kind: 'canvas' });
  assert.deepEqual(idsOf(planCommand), ['action-new', 'action-map', 'action-find', 'param-database', 'param-mig-plan', 'choice-new', 'choice-import', 'option', 'run']);
  // what cannot be done here is shown greyed out, with why: the plan is given no migration plan
  const disabledOf = (answer) => answer.list.filter((one) => one.isDisabled).map((one) => one.id);
  assert.deepEqual(disabledOf(planCommand), ['action-map', 'choice-import']);
  assert.match(planCommand.list.find((one) => one.id === 'choice-import').reason, /migration plan/);
  // in the actions, what makes actions; in the mappings, what makes a mapping
  assert.deepEqual(idsOf(provider.commandListGet('/plan/actions', { kind: 'canvas' })), ['action-find', 'action-new', 'action-map']);
  assert.deepEqual(idsOf(provider.commandListGet('/plan/mappings', { kind: 'canvas' })), ['choice-new', 'choice-import']);
  const first = provider.commandListGet('/plan', { kind: 'node', node: { id: 'action:a1' } });
  assert.equal(first.heading, '1. Member');
  // the first cannot run earlier: greyed out, not hidden
  assert.deepEqual(disabledOf(first).filter((one) => ['up', 'top', 'down', 'bottom'].includes(one)), ['up', 'top']);
  assert.deepEqual(disabledOf(provider.commandListGet('/plan/actions', { kind: 'node', node: { id: 'action:a2' } })).filter((one) => ['up', 'down'].includes(one)), []);
  assert.deepEqual(idsOf(provider.commandListGet('/plan', { kind: 'node', node: { id: 'block:action' } })), []);
  // the order: a1 one place down; the plan alone is read again
  first.list.find((one) => one.id === 'down').start({});
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(act.log.find((one) => one[1] === 'check/plan/update')[2], { id: 'p1', actionIdList: ['a2', 'a1', 'a3'] });
  assert.ok(act.log.some((one) => one[0] === 'reload'));
  // removing asks first
  const confirm = first.list.find((one) => one.id === 'remove').start({});
  assert.equal(confirm.id, 'confirm');
  await confirm.choose({ id: 'yes' });
  assert.ok(act.log.some((one) => one[1] === 'check/plan/action/remove'));
  assert.ok(act.log.some((one) => one[0] === 'scene' && one[1] === '/plan'));
  // a new action, asked for in the panel: the table read from, the one looked into, what it checks
  const newAction = provider.commandListGet('/plan', { kind: 'canvas' }).list.find((one) => one.id === 'action-new');
  const sourceState = newAction.start({});
  const sourceFound = await sourceState.search('member');
  assert.deepEqual(sourceFound.entryList.map((one) => one.id), ['source\tm', 'target\tm2']);
  const targetState = sourceState.choose(sourceFound.entryList[0]);
  const kindState = targetState.choose((await targetState.search('')).entryList.find((one) => one.table === 'm2'));
  await kindState.choose({ id: 'row-compare' });
  assert.deepEqual(act.log.find((one) => one[1] === 'check/plan/action/add')[2], { id: 'p1', add: { kind: 'row-compare', source: { param: 'source', table: 'm' }, target: { param: 'target', table: 'm2' } } });
  assert.ok(act.log.some((one) => one[0] === 'scene' && one[1] === '/plan/actions/a4'));
  // in the scene of an action: what is done with it. Its name, its batch and how a column is compared
  // are values, changed where they are drawn: no command renames, none chooses a way
  const inScene = provider.commandListGet('/plan/actions/a1', { kind: 'canvas' });
  assert.deepEqual(idsOf(inScene), ['identify', 'filter', 'filter-clear', 'filter-target', 'filter-target-clear', 'up', 'top', 'down', 'bottom', 'const-new', 'switch', 'remove', 'action-find']);
  // a constant for a column of the target: the column, then its value typed
  const constState = inScene.list.find((one) => one.id === 'const-new').start({});
  assert.deepEqual((await constState.search('')).entryList.map((one) => one.id), ['m2id', 'town', 'kind2', 'mas']);
  constState.choose({ id: 'town' }).choose({ text: 'Tokyo' });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(act.log.findLast((one) => one[1] === 'check/plan/action/set')[2].data.column.columnList.at(-1), { target: 'town', compare: 'pipeline', stepList: [{ op: 'const', value: 'Tokyo' }] });
  // a rule (its line): taken out; a constant (its line, its card): taken out
  assert.deepEqual(idsOf(provider.commandListGet('/plan/actions/a1', { kind: 'line', connection: { id: 'rule:town' } })), ['remove']);
  provider.commandListGet('/plan/actions/a1', { kind: 'line', connection: { id: 'rule:town' } }).list[0].start({});
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(act.log.findLast((one) => one[1] === 'check/plan/action/set')[2].data.column.columnList.map((rule) => rule.source), ['web']);
  assert.deepEqual(idsOf(provider.commandListGet('/plan/actions/a1', { kind: 'node', node: { id: 'const:origin' } })), ['remove']);
  // a mapping: paired again, removed. Its name and what a value the mapping lacks does are its settings
  assert.deepEqual(idsOf(provider.commandListGet('/plan/mappings/kind', { kind: 'canvas' })), ['propose', 'remove']);
  // nothing of the plan opens a form: a link is a scene, or a page of the app
  assert.equal(provider.linkOpen('/plan/actions/a1'), false);
  assert.equal(provider.linkOpen('go:/check/exec/e1'), true);
  assert.deepEqual(act.log.at(-1), ['go', '/check/exec/e1']);
  assert.ok(!act.log.some((one) => one[0] === 'dialog'));
});

test('a set of rows an action reads, and an execution derived from another, in words of either language', () => {
  const derivedSet = { count: 7, from: { kind: 'exec', exec: 'e1', execName: 'Check execution 1', outcomeList: ['different', 'missing'] } };
  assert.equal(data.rowSetText({ idList: ['a', 'b'] }), 'a set of 2 rows');
  assert.equal(data.rowSetText({ count: 1 }), 'a set of 1 row');
  assert.equal(data.rowSetText(derivedSet), 'a set of 7 rows: the different, missing rows of Check execution 1');
  // the rows of the source checked: the set read, then what its conditions keep; every row without either
  assert.equal(data.sourceRowsShownOf({ count: 3 }, null, ''), 'a set of 3 rows');
  assert.equal(data.sourceRowsShownOf({ count: 3 }, null, 'statecode is 0'), 'a set of 3 rows · statecode is 0');
  assert.equal(data.sourceRowsShownOf(null, null, ''), 'every row');
  assert.equal(data.derivedFromText({ exec: 'e1', execName: 'X', outcomeList: ['missing'] }), 'derived from X: its missing rows');
  // ids as a person writes them: a line each, or by commas, braces and case as they come
  assert.deepEqual(data.rowIdListOf(' {AAAAAAAA-0000-0000-0000-000000000001} , bbbbbbbb-0000-0000-0000-000000000002\n\n x '),
    ['aaaaaaaa-0000-0000-0000-000000000001', 'bbbbbbbb-0000-0000-0000-000000000002', 'x']);
  assert.ok(data.ROW_ID_REGEX.test('aaaaaaaa-0000-0000-0000-000000000001') && !data.ROW_ID_REGEX.test('x'));
  // the scene of an action reading a set says it on the label of the rows of the source
  const variant = structuredClone(plan);
  variant.actionList[0].rowSet = { idList: ['aaaaaaaa-0000-0000-0000-000000000001'] };
  variant.actionList[0].resolved.rowSet = derivedSet;
  const label = scenes.checkPlanProviderBuild(variant, { act: actBuild() }).sceneGet('/plan/actions/a1').diagram.nodes.find((one) => one.id === 'filter');
  assert.ok(label.data.title.startsWith('Rows of the source checked: a set of 7 rows'), label.data.title);
  assert.equal(label.data.valueText, 'a set of 7 rows: the different, missing rows of Check execution 1');
  assert.equal(label.data.tone, 'blue');
  // every word of them, of the form writing a set, of deriving an execution and of a derived one, in Japanese
  const said = new Set();
  const word = (text, param) => { said.add(text); return param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text; };
  data.rowSetText(derivedSet, word);
  data.rowSetText({ count: 1 }, word);
  data.derivedFromText(derivedSet.from, word);
  const wordList = [...said, 'Which rows are read', 'Every row of the table', 'A set of rows, by their ids', 'The rows of the table are read in batches of ids, every one of them.',
    'Only the rows whose ids are given are read, by their ids: one a line, or by commas.', 'A set names at least one row: give the id of each, one a line.',
    '{count} of them are not the id of a row: {first}', 'One of them is not the id of a row: {first}', 'Changed: it is a set of its own now, no longer the one {exec} gave.', 'The ids of the rows',
    'Of the rows read, those these conditions keep are checked.', 'the rows of the set these conditions keep', 'the rows of the set, read by their ids',
    'Derived from', 'its {outcomes} rows', 'Derive an execution…', 'Derive an execution of {name}', 'It holds no plan as frozen, so nothing can be derived from it.',
    'It is going: what it finds changes while it goes. Pause it first, or let it end.', 'It has checked nothing yet: run it first.',
    'The plan {exec} froze, narrowed to the rows it checks again: {rows} rows by {count} actions, each reading the set of its rows.',
    '{count} actions of the plan are not in it: they had nothing to check again, or were not chosen.', 'its two tables held as many rows', 'it counted nothing yet',
    'none of the rows it checked is {outcomes}', 'it checked nothing yet', 'Made {name}: the rows it checks again are those {parent} found', 'The rows', 'Check actions', 'Review',
    'Which rows should be checked again?', 'None of its actions found a row of these outcomes, nor a count that differed.',
    'The rows of the outcomes chosen, gathered across the batches of each action into a set of rows per action: the batches are gone, and the new execution cuts its own. Several outcomes may be chosen; none chosen is every row checked.',
    'It is not complete: the rows of the batches it did so far.', 'Rows checked again', 'Every row checked', 'every row checked', '{rows} rows to check again, in {count} actions',
    'By which actions?', 'Tick one action at least.',
    'Every action holding such rows starts ticked, and reads the set of them. A row count whose counts differed counts its two tables again, as it is: it has no rows to narrow to. The others have nothing to check again.',
    'Find an action', 'It has no action.', '{ticked} of {total} actions ticked: {rows} rows', 'counted again', '{count} rows', 'Make this execution?',
    'An execution like any other, run when you choose. It runs the plan {name} froze, narrowed to these rows, says it was derived from {name}, and follows none of it.',
    'The plan', 'the {outcomes} rows', '{count} actions: {rows} rows, {again} counted again', '1 row', '{count} actions: {rows} rows', 'Name', 'Left empty: {name}', 'Make the execution',
    'derived · 3 of 7 actions'];
  assert.deepEqual(wordList.filter((text) => !(text in ja.JA) && !ja.JA_PATTERN_LIST.some(([pattern]) => pattern.test(text))), []);
});

test('how the rows of an action are found and which are checked: a label each beside the settings, and the key drawn as lines of their own', () => {
  const provider = scenes.checkPlanProviderBuild(plan, { act: actBuild() });
  const sceneOf = (id) => provider.sceneGet(`/plan/actions/${id}`).diagram;
  const node = (diagram, id) => diagram.nodes.find((one) => one.id === id);
  const line = (diagram, id) => diagram.connections.find((one) => one.id === id);
  // found by the same id: a label saying so, and a line from the id of the source to the id of the target
  const byId = sceneOf('a1');
  assert.equal(node(byId, 'identify').renderer.type, 'card-label');
  assert.equal(node(byId, 'identify').data.title, 'Rows found by: the same id');
  assert.equal(node(byId, 'identify').data.tone, 'amber');
  assert.equal(node(byId, 'filter').data.title, 'Rows of the source checked: every row');
  assert.equal(node(byId, 'filter').data.tone, 'slate');
  // which rows of the target are checked: a label of its own, alike
  assert.equal(node(byId, 'filter-target').data.title, 'Rows of the target checked: every row');
  // the labels stand one after another over the tables, none over another
  const labelList = ['settings', 'identify', 'filter', 'filter-target'].map((id) => node(byId, id));
  assert.ok(labelList.every((one) => one.position.y === 0));
  assert.ok(labelList[0].position.x < labelList[1].position.x && labelList[1].position.x + 150 < labelList[2].position.x && labelList[2].position.x + 150 < labelList[3].position.x);
  assert.deepEqual([line(byId, 'identify:0').source, line(byId, 'identify:0').target], [{ nodeId: 'source', handleId: 'k-mid' }, { nodeId: 'target', handleId: 'k-m2id' }]);
  // a look of its own (thick, solid), its words beginning with how a row is found (the user, 2026-12-09)
  assert.deepEqual(line(byId, 'identify:0').style, edit.IDENTIFY_LINE_STYLE);
  assert.ok(!edit.IDENTIFY_LINE_STYLE.strokeDasharray && edit.IDENTIFY_LINE_STYLE.strokeWidth >= 4);
  assert.equal(line(byId, 'identify:0').label.text, 'Rows found by: the same id');
  assert.equal(line(byId, 'identify:0').legendKey, 'identify');
  assert.notDeepEqual(line(byId, 'rule:town').style, edit.IDENTIFY_LINE_STYLE);
  // the handles of the key are their own, where the handle of the row stands (no offset): the lines leave
  // and reach the handles of the tables
  const keyHandle = node(byId, 'source').handles.find((handle) => handle.id === 'k-mid');
  assert.deepEqual([keyHandle.isMarkerHidden, keyHandle.attachPolicy, keyHandle.anchor.offset], [true, undefined, undefined]);
  assert.ok(line(byId, 'identify:0').route, 'the line of the key is routed with the others');
  // nothing of them may change in the draft: no value, and the line is no rule of a column
  const scene = provider.sceneGet('/plan/actions/a1');
  assert.equal(scene.edit.fieldIsEditable(node(byId, 'identify'), null, 'valueText'), false);
  assert.equal(scene.edit.fieldIsEditable(node(byId, 'filter'), null, 'title'), false);
  assert.equal(edit.lineColumnOf(line(byId, 'identify:0')), null);
  assert.equal(edit.lineIsIdentify(line(byId, 'identify:0')), true);
  assert.equal(scene.edit.lineCardGet?.(line(byId, 'identify:0'), {}) ?? null, null);
  // the legend, pinned: the kinds of line drawn (this action checks every row: no line 検証する行), each
  // shown or hidden by its box (the user, 2026-12-09: a kind with nothing to plot is not listed)
  const legend = node(byId, 'legend');
  assert.deepEqual([legend.renderer.type, legend.pin], ['card-legend', 'top-right']);
  assert.deepEqual(legend.data.groupList[0].itemList.map((one) => one.toggleKey), ['rule', 'identify', 'constant']);
  // a kind that comes to be drawn in a draft joins the legend; with nothing drawn there is no legend
  const legendFollowed = edit.legendFollow(byId.nodes, [...byId.connections, { id: 'filter:source:in:x', legendKey: 'filter' }], {});
  assert.deepEqual(legendFollowed.nodes[0].data.groupList[0].itemList.map((one) => one.toggleKey), ['rule', 'identify', 'filter', 'constant']);
  assert.equal(edit.actionLegendOf({ nodes: [], connections: [] }), null);
  assert.equal(line(byId, 'rule:town').legendKey, 'rule');
  // a key of one column: from that column to the column it is looked for in
  const byKey = sceneOf('a2');
  assert.equal(node(byKey, 'identify').data.title, 'Rows found by: key town');
  assert.deepEqual([line(byKey, 'identify:0').source.handleId, line(byKey, 'identify:0').target.handleId, line(byKey, 'identify:0').label.text], ['k-town', 'k-town', 'Rows found by: same value']);
  assert.ok(!node(byKey, 'identify:and'));
  // a key of several columns: each pair a node 同じ値 under the tables, a line into it from the column of
  // each table; the nodes into AND, AND into 対応している行と判定 (the user, 2026-12-09)
  const several = structuredClone(plan);
  several.actionList[0].resolved.identify = { by: 'key', columnList: [{ source: 'town', target: 'town' }, { source: 'mas', target: 'mas' }, { source: 'gone', target: 'town' }] };
  several.actionList[0].filter = { column: 'town', op: 'is-not-empty' };
  several.actionList[0].resolved.filterText = 'town is not empty';
  const withAnd = scenes.checkPlanProviderBuild(several, { act: actBuild() }).sceneGet('/plan/actions/a1').diagram;
  assert.equal(node(withAnd, 'identify').data.title, 'Rows found by: key town, mas, gone ＝ town');
  assert.match(node(withAnd, 'identify').data.valueText, /town ＝ town, mas ＝ mas/);
  // a condition narrows the rows: its label is colored
  assert.match(node(withAnd, 'filter').data.title, /^Rows of the source checked: /);
  assert.equal(node(withAnd, 'filter').data.tone, 'blue');
  const and = node(withAnd, 'identify:and');
  assert.deepEqual([and.renderer.type, and.data.title, and.handles.map((handle) => handle.id)], ['card-label', 'AND', ['in', 'out']]);
  const pairList = withAnd.nodes.filter((one) => one.id.startsWith('identify:pair:'));
  assert.deepEqual(pairList.map((one) => one.data.title), ['same value', 'same value']);
  // a column neither table has is not drawn
  const identifyLineList = withAnd.connections.filter(edit.lineIsIdentify);
  assert.deepEqual(identifyLineList.map((one) => [one.id, one.source.nodeId, one.source.handleId, one.target.nodeId, one.target.handleId]), [
    ['identify:in:s:0', 'source', 'k-town', 'identify:pair:0', 'in-s'], ['identify:in:t:0', 'target', 'ko-town', 'identify:pair:0', 'in-t'],
    ['identify:in:s:1', 'source', 'k-mas', 'identify:pair:1', 'in-s'], ['identify:in:t:1', 'target', 'ko-mas', 'identify:pair:1', 'in-t'],
    ['identify:join:identify:pair:0', 'identify:pair:0', 'out', 'identify:and', 'in'], ['identify:join:identify:pair:1', 'identify:pair:1', 'out', 'identify:and', 'in'],
    ['identify:out', 'identify:and', 'out', 'identify:result', 'in']]);
  assert.equal(node(withAnd, 'identify:result').data.title, 'judged its row');
  // under both tables and their constants, the pairs over AND, AND over the result
  const bottomOf = (id) => node(withAnd, id).position.y;
  assert.ok(pairList.every((one) => one.position.y > bottomOf('target') && one.position.y > bottomOf('const:origin')));
  assert.ok(pairList.every((one) => one.position.y < and.position.y) && and.position.y < bottomOf('identify:result'));
  assert.ok(identifyLineList.every((one) => one.legendKey === 'identify'));
  // which rows of the source are checked: a condition at the left of the source, a line into it from its
  // row, into 比べる行 of the source
  const leaf = node(withAnd, 'filter:source:leaf:0');
  assert.ok(leaf.position.x + leaf.size.width < node(withAnd, 'source').position.x);
  const filterLineList = withAnd.connections.filter((one) => one.id.startsWith('filter:'));
  assert.ok(filterLineList.some((one) => one.source.nodeId === 'source' && one.source.handleId === 'f-town' && one.target.nodeId === 'filter:source:leaf:0'));
  assert.ok(filterLineList.some((one) => one.target.nodeId === 'filter:source:result'));
  assert.ok(node(withAnd, 'source').handles.some((handle) => handle.id === 'f-town' && handle.anchor.side === 'left'));
  assert.equal(edit.lineColumnOf(filterLineList[0]), null);
  linesAreDrawable(withAnd);
  // the lines from the tables are routed with the others (those between the nodes under the tables run straight down)
  for (const one of identifyLineList.filter((line) => line.id.startsWith('identify:in:'))) assert.ok(one.route, `${one.id} is routed`);
  // AND, the pairs and the conditions are no constant: the draft reads the rules as it did
  const read = edit.actionDraftRead(structuredClone(withAnd), several.actionList[0], { plan: several });
  assert.ok(read.column.columnList.every((rule) => rule.source || rule.target === 'origin'));
  assert.equal(read.column.columnList.filter((rule) => !rule.source).length, 1);
  // a row count: which rows are counted, on each side
  const count = structuredClone(plan);
  Object.assign(count.actionList[0], { kind: 'row-count', targetFilter: { column: 'town', op: 'is-not-empty' } });
  const countScene = scenes.checkPlanProviderBuild(count, { act: actBuild() }).sceneGet('/plan/actions/a1').diagram;
  assert.deepEqual(countScene.nodes.filter((one) => one.renderer.type === 'card-label').map((one) => [one.id, one.link]),
    [['settings', undefined], ['filter', '/plan/actions/a1/rows:source'], ['filter-target', '/plan/actions/a1/rows:target']]);
  assert.match(node(countScene, 'filter').data.title, /^Rows of the source counted: every row$/);
  assert.equal(node(countScene, 'filter-target').data.tone, 'blue');
  assert.ok(!countScene.connections.some(edit.lineIsIdentify));
});

test('the labels of an action lead to the scenes drawing them, whose commands (and a right-click on a label) change that thing; an action is found by its name or its tables', async () => {
  const act = actBuild();
  const provider = scenes.checkPlanProviderBuild(plan, { act });
  const idsOf = (answer) => answer.list.map((one) => one.id);
  // the + of the scene drawing how the rows are found: its form, opened alone, and what else changes it
  const inScene = provider.commandListGet('/plan/actions/a1/rows:found-by', { kind: 'canvas' });
  assert.deepEqual(idsOf(inScene), ['identify-form', 'identify-guid', 'identify-key']);
  assert.equal(inScene.list[0].start({}), undefined);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(act.log.at(-1), ['dialog', 'check-plan-action', { id: 'p1', action: 'a1', isIdentify: true }]);
  provider.commandListGet('/plan/actions/a1/rows:source', { kind: 'canvas' }).list[0].start({});
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(act.log.at(-1), ['dialog', 'check-plan-action', { id: 'p1', action: 'a1', filterKey: 'filter' }]);
  assert.deepEqual(idsOf(provider.commandListGet('/plan/actions/a1/rows:target', { kind: 'canvas' }))[0], 'filter-target-form');
  // the old way, a click starting the command of a form, is gone
  assert.equal(provider.commandListGet('/plan/actions/a1', { kind: 'canvas', actionId: 'identify-form' }).heading, '1. Member');
  // a right-click on the label, on the operator of the key or on a line of the key: how its rows are found
  const onLabel = provider.commandListGet('/plan/actions/a1', { kind: 'node', node: { id: 'identify' } });
  assert.equal(onLabel.heading, 'Rows found by');
  assert.deepEqual(idsOf(onLabel), ['identify-form', 'identify-guid', 'identify-key']);
  assert.deepEqual(idsOf(provider.commandListGet('/plan/actions/a1', { kind: 'line', connection: { id: 'identify:0' } })), idsOf(onLabel));
  assert.deepEqual(idsOf(provider.commandListGet('/plan/actions/a1', { kind: 'node', node: { id: 'identify:and' } })), idsOf(onLabel));
  // found by the same id already: greyed out, with why; found by a key, it is offered
  assert.deepEqual(onLabel.list.filter((one) => one.isDisabled).map((one) => one.id), ['identify-guid']);
  assert.deepEqual(provider.commandListGet('/plan/actions/a2', { kind: 'node', node: { id: 'identify' } }).list.filter((one) => one.isDisabled), []);
  // a key: the pairs of columns compared, ticked
  const keyState = onLabel.list.find((one) => one.id === 'identify-key').start({});
  assert.equal(keyState.isMulti, true);
  const pairList = (await keyState.search('')).entryList;
  assert.deepEqual(pairList.map((one) => one.id), ['town\ttown', 'kind\tkind2', 'mas\tmas']);
  keyState.commit(pairList.slice(0, 2));
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(act.log.findLast((one) => one[1] === 'check/plan/action/set')[2].data.identify, { from: 'inline', by: 'key', columnList: [{ source: 'town', target: 'town' }, { source: 'kind', target: 'kind2' }] });
  // which rows are checked: its form, a condition added, every row
  const onFilter = provider.commandListGet('/plan/actions/a1', { kind: 'node', node: { id: 'filter' } });
  assert.equal(onFilter.heading, 'Rows of the source checked');
  assert.deepEqual(idsOf(onFilter), ['filter-form', 'filter', 'filter-clear']);
  // and of the target: the same, on the columns of the target table
  const onFilterTarget = provider.commandListGet('/plan/actions/a1', { kind: 'node', node: { id: 'filter-target' } });
  assert.equal(onFilterTarget.heading, 'Rows of the target checked');
  assert.deepEqual(idsOf(onFilterTarget), ['filter-target-form', 'filter-target', 'filter-target-clear']);
  const targetColumnState = onFilterTarget.list.find((one) => one.id === 'filter-target').start({});
  const targetColumnList = (await targetColumnState.search('')).entryList;
  const opState = targetColumnState.choose(targetColumnList[0]);
  const valueState = opState.choose((await opState.search('')).entryList.find((one) => one.id === 'eq'));
  valueState.choose({ text: 'x' });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(act.log.findLast((one) => one[1] === 'check/plan/action/set')[2].data.targetFilter, { column: targetColumnList[0].id, op: 'eq', value: 'x' });
  // an action found: every word in its name, its tables (the name read or the logical name), its parameters
  const find = provider.commandListGet('/plan/actions', { kind: 'canvas' }).list.find((one) => one.id === 'action-find');
  const findState = find.start({});
  assert.deepEqual((await findState.search('')).entryList.map((one) => one.label), ['1. Member', '2. Member again', '3. Unresolved']);
  assert.deepEqual((await findState.search('again')).entryList.map((one) => one.id), ['a2']);
  assert.deepEqual((await findState.search('gone')).entryList.map((one) => one.id), ['a3']);
  assert.deepEqual((await findState.search('m2 member')).entryList.map((one) => one.id), ['a1', 'a2']);
  assert.match((await findState.search('nothing here')).note, /No action/);
  const went = [];
  findState.choose({ id: 'a2' }, { editor: { scene: { go: (path) => went.push(path) } } });
  assert.deepEqual(went, ['/plan/actions/a2']);
  // the same search leaves the rows of the list Actions of the page
  assert.deepEqual(data.actionListFind(plan.actionList, 'TARGET  m2').map((one) => one.id), ['a1', 'a2', 'a3']);
  assert.deepEqual(data.actionListFind(plan.actionList, 'row comparison unresolved').map((one) => one.id), ['a3']);
  assert.equal(data.actionListFind(plan.actionList, '   '), plan.actionList);
});

test('an action is edited where it is drawn: a cell and its line follow each other, and the draft is read back as the action', async () => {
  const act = actBuild();
  const provider = scenes.checkPlanProviderBuild(plan, { act });
  const scene = provider.sceneGet('/plan/actions/a1');
  // the draft as the editor holds it: the diagram of the scene, with the title of the scene as a node of it
  const draftBuild = () => { const draft = structuredClone(scene.diagram); draft.nodes.unshift({ id: 'scene-title', renderer: { type: 'scene-title' }, data: { text: scene.title } }); return draft; };
  const node = (draft, id) => draft.nodes.find((one) => one.id === id);
  const column = (draft, id) => node(draft, 'source').data.columns.find((one) => one.id === id);
  const lineOf = (draft, id) => draft.connections.find((one) => one.source.nodeId === 'source' && one.source.handleId === `c-${id}`);
  const react = (before, change) => { const value = structuredClone(before); change(value); return edit.actionDraftReact(value, before) ?? value; };
  // which values may change: the settings but the words of their label, a way and what is said of it, a constant
  assert.equal(scene.edit.fieldIsEditable(node(scene.diagram, 'settings'), null, 'name'), true);
  assert.equal(scene.edit.fieldIsEditable(node(scene.diagram, 'settings'), null, 'title'), false);
  assert.equal(scene.edit.fieldIsEditable(node(scene.diagram, 'source'), 'town', 'compare'), true);
  assert.equal(scene.edit.fieldIsEditable(node(scene.diagram, 'source'), 'town', 'name'), false);
  assert.equal(scene.edit.fieldIsEditable(node(scene.diagram, 'target'), 'town', 'name'), false);
  assert.equal(scene.edit.fieldIsEditable(node(scene.diagram, 'const:origin'), null, 'description'), true);
  const start = draftBuild();
  // nothing changed: nothing follows
  assert.equal(edit.actionDraftReact(structuredClone(start), start), undefined);
  // Not compared chosen in a cell: its line goes
  let draft = react(start, (value) => { column(value, 'mas').compare = 'ignore'; });
  assert.equal(lineOf(draft, 'mas'), undefined);
  // a way chosen for a column not compared: a line to the column of the same name
  draft = react(draft, (value) => { column(value, 'mas').compare = 'lookup-id-name'; });
  assert.deepEqual(lineOf(draft, 'mas').target, { nodeId: 'target', handleId: 'c-mas' });
  assert.equal(lineOf(draft, 'mas').style.stroke, edit.wayColorOf('lookup-id-name'));
  assert.ok(draft.connections.every((one) => one.route), 'the lines are in their lanes again');
  // the target has no column of that name: refused, with why
  assert.throws(() => react(draft, (value) => { column(value, 'web').compare = 'same'; }), /no column of this name/);
  // a line drawn from a column not compared: compared, the way its types call for (a text: the same value)
  draft = react(draft, (value) => { value.connections.push({ id: 'drawn', source: { nodeId: 'source', handleId: 'c-web' }, target: { nodeId: 'target', handleId: 'c-origin' } }); });
  assert.equal(column(draft, 'web').compare, 'same');
  // a line taken away: the rule is dropped
  draft = react(draft, (value) => { value.connections = value.connections.filter((one) => one.id !== 'rule:kind'); });
  assert.equal(column(draft, 'kind').compare, '');
  // the name typed in the title is the name of the settings, and the other way round
  draft = react(draft, (value) => { node(value, 'scene-title').data.text = 'Members'; });
  assert.equal(node(draft, 'settings').data.name, 'Members');
  draft = react(draft, (value) => { node(value, 'settings').data.name = 'Members of the club'; });
  assert.equal(node(draft, 'scene-title').data.text, 'Members of the club');
  // the settings and a constant typed, a reason said
  node(draft, 'settings').data.batchSize = '250';
  node(draft, 'settings').data.isEnabled = false;
  node(draft, 'const:origin').data.description = 'old';
  column(draft, 'mid').compare = 'ignore';
  column(draft, 'mid').reason = 'its id';
  // read back: a rule per column that says how it is compared, in the order of the table
  const { id: _id, resolved: _resolved, problemList: _problem, isRunnable: _runnable, ...base } = plan.actionList[0];
  const written = edit.actionDraftRead(draft, base, { nameDefault: 'Member' });
  assert.equal(written.name, 'Members of the club');
  assert.equal(written.batchSize, 250);
  assert.equal(written.isDisabled, true);
  assert.deepEqual(written.column, { from: 'inline', columnList: [
    { source: 'mid', compare: 'ignore', reason: 'its id' },
    { source: 'town', target: 'town', compare: 'pipeline' },
    { source: 'web', target: 'origin', compare: 'same' },
    { source: 'mas', target: 'mas', compare: 'lookup', lookup: { by: 'id', isNameChecked: true } },
    { target: 'origin', compare: 'pipeline', stepList: [{ op: 'const', value: 'old' }] },
  ] });
  assert.throws(() => edit.actionDraftRead({ ...draft, nodes: draft.nodes.map((one) => (one.id === 'settings' ? { ...one, data: { ...one.data, batchSize: 'many' } } : one)) }, base), /is a number/);
  // a way with no line: said, never guessed
  const noLine = structuredClone(draft);
  noLine.connections = noLine.connections.filter((one) => one.source.handleId !== 'c-mas');
  assert.throws(() => edit.actionDraftRead(noLine, base), /has no line/);
  // only the settings changed: where the rules come from is kept (those of a table map stay the map's)
  const renamed = structuredClone(start);
  node(renamed, 'settings').data.name = 'Renamed';
  assert.equal(edit.actionDraftRuleSignature(renamed), edit.actionDraftRuleSignature(scene.diagram));
  assert.notEqual(edit.actionDraftRuleSignature(draft), edit.actionDraftRuleSignature(scene.diagram));
  assert.deepEqual(edit.actionDraftRead(renamed, { ...base, column: { from: 'table-map', param: 's', table: 'm' } }, { isRuleUntouched: true }).column, { from: 'table-map', param: 's', table: 'm' });
  // how a row finds its row is drawn, not changed in the draft: its line taken away or moved comes back
  const keyLine = (value) => value.connections.find((one) => one.id === 'identify:0');
  const removed = react(start, (value) => { value.connections = value.connections.filter((one) => one.id !== 'identify:0'); });
  assert.deepEqual([keyLine(removed).source.handleId, keyLine(removed).target.handleId], ['k-mid', 'k-m2id']);
  const moved = react(start, (value) => { keyLine(value).target = { nodeId: 'target', handleId: 'c-town' }; });
  assert.deepEqual(keyLine(moved).target, { nodeId: 'target', handleId: 'k-m2id' });
  assert.deepEqual(keyLine(moved).style, edit.IDENTIFY_LINE_STYLE);
  // a line of a rule let go on a handle of the key is meant for that row: it ends at the handle of its column
  const dropped = react(start, (value) => { value.connections.push({ id: 'drawn-1', source: { nodeId: 'source', handleId: 'c-mid' }, target: { nodeId: 'target', handleId: 'k-m2id' } }); });
  assert.deepEqual(lineOf(dropped, 'mid').target, { nodeId: 'target', handleId: 'c-m2id' });
  assert.equal(column(dropped, 'mid').compare, 'same');
  // one drawn from a handle of the key becomes the line of that column, or goes where the column has its line
  const fromKey = react(start, (value) => { value.connections.push({ id: 'drawn-2', source: { nodeId: 'source', handleId: 'k-mid' }, target: { nodeId: 'target', handleId: 'c-m2id' } }); });
  assert.equal(fromKey.connections.filter((one) => one.source.nodeId === 'source' && one.source.handleId === 'c-mid').length, 1);
  assert.equal(fromKey.connections.filter((one) => !edit.lineIsIdentify(one) && one.source.handleId === 'k-mid').length, 0);
  // the line of the key is never read as a rule, and changes nothing of what the rules say
  assert.ok(!edit.actionDraftRead(structuredClone(start), base, { nameDefault: 'Member' }).column.columnList.some((rule) => rule.source === 'mid'));
  assert.equal(edit.actionDraftRuleSignature(removed), edit.actionDraftRuleSignature(start));
  // Save: the draft written back, then the plan alone read again
  await scene.edit.save(stringify(renamed));
  assert.equal(act.log.findLast((one) => one[1] === 'check/plan/action/set')[2].data.name, 'Renamed');
  assert.deepEqual(act.log.at(-1), ['reload']);
  assert.ok(!act.log.some((one) => one[1] === 'check/plan/action/inline'));
});

test('in the view of what is not compared a line to 廃棄 is a column not compared; a rule set in the card of a line is read back as set; a line let go searches the target', async () => {
  const ruleCardList = [];
  const actFake = actBuild();
  // the columns of the target the column let go most likely corresponds to, as the backend suggests them
  const callPlain = actFake.call;
  actFake.call = async (name, param) => (name === 'suggest/column/rank' ? { candidateList: [{ logical: 'origin', score: 0.82 }, { logical: 'town', score: 0.2 }] } : callPlain(name, param));
  const provider = scenes.checkPlanProviderBuild(plan, { act: { ...actFake, ruleCard: (param) => { ruleCardList.push(param); return 'the card'; } } });
  const scene = provider.sceneGet('/plan/actions/a1');
  const view = scene.viewList.find((one) => one.id === 'abandon');
  const node = (draft, id) => draft.nodes.find((one) => one.id === id);
  const column = (draft, id) => node(draft, 'source').data.columns.find((one) => one.id === id);
  const lineOf = (draft, id) => draft.connections.find((one) => one.source.nodeId === 'source' && one.source.handleId === `c-${id}`);
  const react = (before, change) => { const value = structuredClone(before); change(value); return edit.actionDraftReact(value, before, { plan }) ?? value; };
  const start = structuredClone(view.diagram);
  assert.equal(edit.actionDraftReact(structuredClone(start), start, { plan }), undefined);
  const abandonIdList = (draft) => draft.nodes.filter((one) => one.renderer.type === 'operator-abandon').map((one) => one.id);
  // Not compared chosen in a cell: its line goes to a 廃棄 of its own, stacked in the order of the columns
  let draft = react(start, (value) => { column(value, 'mas').compare = 'ignore'; });
  assert.equal(lineOf(draft, 'mas').target.nodeId, 'abandon:mas');
  const columnOrder = node(draft, 'source').data.columns.map((one) => one.id);
  assert.deepEqual(abandonIdList(draft), [...['mas', 'web'].sort((a, b) => columnOrder.indexOf(a) - columnOrder.indexOf(b)).map((id) => `abandon:${id}`), 'abandon']);
  const yList = abandonIdList(draft).map((id) => node(draft, id).position.y);
  assert.deepEqual(yList, [...yList].sort((a, b) => a - b));
  // a line drawn to the 廃棄 under them from a column with no rule: not compared, moved to its own
  draft = react(draft, (value) => { value.connections.push({ id: 'drawn', source: { nodeId: 'source', handleId: 'c-mid' }, target: { nodeId: 'abandon', handleId: 'in' } }); });
  assert.deepEqual([column(draft, 'mid').compare, lineOf(draft, 'mid').target.nodeId], ['ignore', 'abandon:mid']);
  // dropped on the 廃棄 of another column: moved to its own too
  draft = react(draft, (value) => { lineOf(value, 'mid').target = { nodeId: 'abandon:mas', handleId: 'in' }; });
  assert.deepEqual([column(draft, 'mid').compare, lineOf(draft, 'mid').target.nodeId], ['ignore', 'abandon:mid']);
  // its line taken from 廃棄 to a column of the target: compared, the way its types call for
  draft = react(draft, (value) => { lineOf(value, 'web').target = { nodeId: 'target', handleId: 'c-origin' }; });
  assert.equal(column(draft, 'web').compare, 'same');
  // a line to 廃棄 taken away: no rule
  draft = react(draft, (value) => { value.connections = value.connections.filter((one) => one.source.handleId !== 'c-mid'); });
  assert.equal(column(draft, 'mid').compare, '');
  // the rule of a line set in its card: the cell follows it, the label says it, it is read back as set
  draft = react(draft, (value) => { lineOf(value, 'web').data = { rule: { source: 'web', target: 'origin', compare: 'pipeline', stepList: [{ op: 'trim' }], note: 'spaces' } }; });
  assert.deepEqual([column(draft, 'web').compare, column(draft, 'web').note], ['kept', 'spaces']);
  // the 廃棄 of a column compared again is gone, the others close up
  assert.ok(!abandonIdList(draft).includes('abandon:web') && !abandonIdList(draft).includes('abandon:mid'));
  assert.ok(column(draft, 'web').compareValueList.includes('kept'));
  assert.equal(lineOf(draft, 'web').label.text, edit.compareShortOf(lineOf(draft, 'web').data.rule));
  const { id: _id, resolved: _resolved, problemList: _problem, isRunnable: _runnable, ...base } = plan.actionList[0];
  assert.deepEqual(edit.actionDraftRead(draft, base, { plan }).column.columnList.find((rule) => rule.source === 'web'), { source: 'web', target: 'origin', compare: 'pipeline', stepList: [{ op: 'trim' }], note: 'spaces' });
  // a rule set in the card saying Not compared: its line goes to 廃棄, saying why
  draft = react(draft, (value) => { lineOf(value, 'web').data = { rule: { source: 'web', compare: 'ignore', reason: 'no longer kept' } }; });
  assert.deepEqual([column(draft, 'web').compare, lineOf(draft, 'web').target.nodeId, lineOf(draft, 'web').label.text], ['ignore', 'abandon:web', 'no longer kept']);
  // the card of a line of a column: drawn by the page, with the column; a constant's is the editor's
  const card = view.edit.lineCardGet(lineOf(start, 'town'), { store: null });
  assert.deepEqual([card.render(), ruleCardList.at(-1).column, ruleCardList.at(-1).connectionId], ['the card', 'town', lineOf(start, 'town').id]);
  assert.equal(view.edit.lineCardGet(start.connections.find((one) => one.source.nodeId === 'const:origin'), {}), null);
  // a line from a column let go on the empty canvas: the columns of the target searched there, its name typed first
  const opened = [];
  assert.equal(view.edit.connectEmpty({ from: { nodeId: 'source', handleId: 'c-web' }, position: { x: 1, y: 2 } }, { createOpen: (position, option) => opened.push([position, option]) }), true);
  assert.deepEqual(opened[0], [{ x: 1, y: 2 }, { actionId: 'column-pick', param: { column: 'web', connectionId: undefined } }]);
  assert.equal(view.edit.connectEmpty({ from: { nodeId: 'target', handleId: 'c-town' }, position: { x: 0, y: 0 } }, {}), false);
  const pick = view.edit.createActionList.find((one) => one.id === 'column-pick');
  assert.equal(pick.isHidden, true);
  const state = pick.start({ param: { column: 'web' } });
  assert.equal(state.queryInitial, plan.tableByParam.source.m.columnList.find((one) => one.logical === 'web').name);
  const targetColumnList = plan.tableByParam.target[plan.actionList[0].target.table].columnList;
  assert.deepEqual((await state.search('')).entryList.map((one) => one.id), targetColumnList.map((one) => one.logical));
  // while the name typed first stands, the likeliest column comes first, saying how likely, whatever its name holds
  const first = (await state.search(state.queryInitial)).entryList;
  assert.equal(first[0].id, 'origin');
  assert.match(first[0].description, /likely: 82%/);
  assert.ok(first.slice(1).every((one) => !/likely/.test(one.description)));
  const made = [];
  const storeFake = (connections) => ({ connections, connectionCreate: (source, target) => { made.push(['create', source, target]); return 'line'; }, connectionEndpointSet: (id, role, end) => { made.push(['move', id, role, end]); return true; } });
  state.choose({ id: 'origin' }, { editor: { change: (work) => work(), store: storeFake([]) } });
  assert.deepEqual(made.at(-1), ['create', { nodeId: 'source', handleId: 'c-web' }, { nodeId: 'target', handleId: 'c-origin' }]);
  // a column with a line already (a column has one): that line moved to the column chosen
  state.choose({ id: 'origin' }, { editor: { change: (work) => work(), store: storeFake([{ id: 'rule:web', source: { nodeId: 'source', handleId: 'c-web' }, target: { nodeId: 'abandon:web', handleId: 'in' } }]) } });
  assert.deepEqual(made.at(-1), ['move', 'rule:web', 'target', { nodeId: 'target', handleId: 'c-origin' }]);
  // a column searched by a name or a logical name, every word; the one equal to what is typed first
  const columnList = [{ logical: 'new_towncode', name: 'Town code' }, { logical: 'town', name: 'Town' }, { logical: 'kind', name: 'Kind' }];
  assert.deepEqual(scenes.columnSearch(columnList, 'town').map((one) => one.logical), ['town', 'new_towncode']);
  assert.deepEqual(scenes.columnSearch(columnList, 'code town').map((one) => one.logical), ['new_towncode']);
  assert.equal(scenes.columnSearch(columnList, '').length, 3);
});

test('a mapping is edited where it is drawn: what an option is written as is its cell and its line', async () => {
  const act = actBuild();
  const big = { ...plan, choiceByParam: { source: { kind: { name: 'kind', optionList: [{ value: 1, label: 'One' }, { value: 2, label: 'Two' }] } }, target: { kind2: { name: 'kind2', optionList: [{ value: 10, label: 'One' }, { value: 20, label: 'Two' }] } } } };
  const provider = scenes.checkPlanProviderBuild(big, { act });
  const scene = provider.sceneGet('/plan/mappings/kind');
  const row = (draft, id) => draft.nodes.find((one) => one.id === 'source').data.rows.find((one) => one.id === id);
  const lineOf = (draft, id) => draft.connections.find((one) => one.source.handleId === id);
  const react = (before, change) => { const value = structuredClone(before); change(value); return edit.mappingDraftReact(value, before) ?? value; };
  const start = structuredClone(scene.diagram);
  assert.deepEqual(start.nodes.find((one) => one.id === 'source').data.rows.map((one) => one.target), ['10', '']);
  assert.equal(edit.mappingDraftReact(structuredClone(start), start), undefined);
  // a cell chosen: its line is drawn; chosen again: moved; No pair: taken away
  let draft = react(start, (value) => { row(value, 'o2').target = '20'; });
  assert.deepEqual(lineOf(draft, 'o2').target, { nodeId: 'target', handleId: 'o20' });
  draft = react(draft, (value) => { row(value, 'o2').target = '10'; });
  assert.deepEqual(draft.connections.filter((one) => one.source.handleId === 'o2').map((one) => one.target.handleId), ['o10']);
  draft = react(draft, (value) => { row(value, 'o1').target = ''; });
  assert.equal(lineOf(draft, 'o1'), undefined);
  // a line drawn: the cell follows; taken away: No pair
  draft = react(draft, (value) => { value.connections.push({ id: 'drawn', source: { nodeId: 'source', handleId: 'o1' }, target: { nodeId: 'target', handleId: 'o20' } }); });
  assert.equal(row(draft, 'o1').target, '20');
  draft = react(draft, (value) => { value.connections = value.connections.filter((one) => one.source.handleId !== 'o2'); });
  assert.equal(row(draft, 'o2').target, '');
  // its settings: its name, what a value the mapping lacks does
  draft.nodes.find((one) => one.id === 'settings').data.name = 'An alias';
  draft.nodes.find((one) => one.id === 'settings').data.onMissing = 'keep';
  const map = big.choiceMapList[0];
  assert.deepEqual(edit.mappingDraftRead(draft, map, { valueByRow: scenes.mappingValueByRow(big, map) }), { name: 'An alias', source: map.source, target: map.target, onMissing: 'keep', optionList: [{ source: 1, target: 20 }, { source: 2, target: null }] });
  assert.throws(() => edit.mappingDraftRead({ ...draft, nodes: draft.nodes.map((one) => (one.id === 'settings' ? { ...one, data: { ...one.data, name: ' ' } } : one)) }, map), /has a name/);
  await scene.edit.save(stringify(draft));
  assert.deepEqual(act.log.find((one) => one[1] === 'check/plan/choice/set')[2].map.optionList, [{ source: 1, target: 20 }, { source: 2, target: null }]);
  assert.deepEqual(act.log.at(-1), ['reload']);
});

// ---------- the tools

test('a path is shown in the tool it is of; a base resource stays in the tool the reader is in', () => {
  const every = ['migration', 'check', 'sql2fetchxml'];
  assert.equal(tool.toolOfPath('/check/plan/x'), 'check');
  assert.equal(tool.toolOfPath('/check'), 'check');
  assert.equal(tool.toolOfPath('/checkers'), 'migration');
  assert.equal(tool.toolOfPath('/mig-plan/x'), 'migration');
  assert.equal(tool.pathIsBase('/database/x/canvas/y'), true);
  assert.equal(tool.pathIsBase('/check/plan'), false);
  assert.equal(tool.toolShownOf('/database/x', 'check', every), 'check');
  assert.equal(tool.toolShownOf('/database/x', 'migration', every), 'migration');
  // a tool not working on databases does not show them: the first that does takes the path
  assert.equal(tool.toolShownOf('/database/x', 'sql2fetchxml', every), 'migration');
  assert.equal(tool.toolShownOf('/database/x', 'sql2fetchxml', ['check', 'sql2fetchxml']), 'check');
  assert.equal(tool.toolShownOf('/check/exec/x', 'migration', every), 'check');
  // the executable Migration Check holds one tool: the databases are shown, a migration plan is not
  assert.equal(tool.pathIsShown('/database/x', ['check']), true);
  assert.equal(tool.pathIsShown('/check/plan', ['check']), true);
  assert.equal(tool.pathIsShown('/mig-plan/x', ['check']), false);
  assert.equal(tool.pathIsShown('/connection/x', ['sql2fetchxml']), false);
});

// ---------- the words

// ---------- what the runs did, and a report as a file (doc/chk_impl.md#what-the-runs-did)

test('a line of the log is worded by its kind and its values, in either language', () => {
  const said = new Set();
  const word = (text, param) => { said.add(text); return param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text; };
  const lineList = [
    { kind: 'made', planName: 'Legacy against Cloud', versionNumber: 2 },
    { kind: 'made', planName: 'Legacy against Cloud', versionNumber: 2, isUnsaved: true },
    { kind: 'run-start', run: 1, host: 'pc-1', pid: 42 },
    { kind: 'worker-list', workerCount: 2, workerLabelList: ['Legacy', 'Cloud'] },
    { kind: 'connect-done', step: 'connect', param: 'source', workerHealthy: 1, workerCount: 1, user: 'admin' },
    { kind: 'prepare-done', step: 'prepare', action: 'a1', actionName: 'Units', rowCount: 60, batchCount: 3 },
    { kind: 'task-fail', step: 'batch', action: 'a1', actionName: 'Units', batch: 1, attempt: 2, isFinal: true, error: 'RuntimeError: the network went away' },
    { kind: 'task-fail', step: 'batch', action: 'a1', actionName: 'Units', batch: 1, attempt: 1, isFinal: false, error: 'x' },
    { kind: 'task-requeue', step: 'batch', action: 'a1', actionName: 'Units', batch: 0, workerLabel: 'Legacy #2' },
    { kind: 'worker-down', workerLabel: 'Legacy', error: 'timed out' },
    { kind: 'worker-up', workerLabel: 'Legacy' },
    { kind: 'batch-all-done', step: 'batch', actionName: 'Units', count: { checked: 60, missing: 60 } },
    { kind: 'pause-request', by: 'app' },
    { kind: 'run-end', run: 1, reason: 'failed', error: 'the step batch.a1 failed' },
    { kind: 'run-end', run: 2, reason: 'completed' },
    { kind: 'run-interrupted', run: 1 },
  ];
  const text = lineList.map((line) => data.logLineText(line, word));
  assert.equal(text[0], 'Made from Legacy against Cloud, version 2');
  assert.equal(text[2], 'Run 1 started on pc-1 (process 42)');
  assert.equal(text[4], 'source: 1 of 1 workers answer, as admin');
  assert.equal(text[6], 'Units, batch 2: failed (attempt 2), given up: RuntimeError: the network went away');
  assert.equal(text[8], 'Units, batch 1: given back by Legacy #2, which stopped answering; done again by another worker');
  assert.equal(text[11], 'Units: every batch done; 60 rows missing');
  assert.equal(text[13], 'Run 1 ended: failed: the step batch.a1 failed');
  // a kind this app does not know: as the file says it
  assert.equal(data.logLineText({ kind: 'later', text: 'as written' }), 'as written');
  // where an error is
  assert.equal(data.logWhereText({ kind: 'worker', workerLabel: 'Cloud' }), 'the worker Cloud');
  assert.equal(data.logWhereText({ kind: 'row', actionName: 'Units' }), 'Units, its rows');
  assert.equal(data.logWhereText({ step: 'prepare', actionName: 'Units' }), 'Units, cutting its batches');
  assert.equal(data.levelCountText([{ level: 'error' }, { level: 'warning' }, { level: 'warning' }, { level: 'info' }]), '1 error · 2 warnings');
  // every wording has its Japanese, and is said in it
  const missing = [...said].filter((one) => !(one in ja.JA));
  assert.deepEqual(missing, []);
  const japanese = (one, param) => (param ? (ja.JA[one] ?? one).replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : (ja.JA[one] ?? one));
  assert.equal(data.logLineText(lineList[6], japanese), 'Units のバッチ 2：失敗（2 回目）、断念：RuntimeError: the network went away');
});

test('what the file of a report holds with it, and why a part of it cannot be opened', () => {
  assert.equal(data.reportHeldWhy({ hasPlan: true, hasExec: false }, 'plan'), '');
  assert.match(data.reportHeldWhy({ hasPlan: true, hasExec: false }, 'exec'), /without the execution/);
  assert.match(data.reportHeldWhy({ hasPlan: false }, 'plan'), /without the plan/);
  assert.ok(data.reportHeldWhy({}, 'exec', (text) => ja.JA[text]).includes('検証実行なし'));
});

test('an action\'s scene alone: no scene above it or under it, nothing leading to another one, edited as in the plan', () => {
  const act = actBuild();
  const provider = scenes.checkPlanProviderBuild(plan, { act, signature: 'test' });
  const alone = scenes.actionProviderOf(provider, 'a1');
  assert.equal(alone.root, '/plan/actions/a1');
  // under it, its two basic things and its columns compared: a label leads there, Up back
  assert.deepEqual(alone.childListGet(alone.root).map((one) => one.path), ['rows:found-by', 'rows:source', 'rows:target', 'town', 'kind', 'mas', 'web', 'target:origin'].map((one) => `/plan/actions/a1/${one}`));
  assert.ok(alone.sceneGet('/plan/actions/a1/town'));
  // a column compared, read: its edit started, its form, its action; nothing changed from there
  assert.deepEqual(alone.commandListGet('/plan/actions/a1/town', { kind: 'canvas' }).list.map((one) => one.id), ['column-edit', 'column-form', 'column-up']);
  assert.equal(alone.sceneGet('/plan'), null, 'the plan is not a scene of it');
  assert.equal(alone.sceneGet('/plan/actions/a2'), null, 'nor another action');
  const scene = alone.sceneGet(alone.root);
  assert.ok(scene.edit, 'changed where it is drawn');
  assert.equal(scene.viewList.length, 2, 'its two views are its own');
  const said = alone.commandListGet(alone.root, {});
  const idList = (Array.isArray(said) ? said : said.list).map((one) => one.id);
  assert.ok(!idList.includes('action-find') && !idList.includes('open'), 'nothing going to another scene');
  assert.ok(idList.includes('remove'), 'what is done to it stays');
  assert.deepEqual(alone.commandListGet('/plan', {}), []);
  assert.notEqual(alone.signature, provider.signature);
  assert.equal(scenes.actionProviderOf(provider, 'nope'), null, 'an action the plan does not hold');
  assert.equal(scenes.checkPlanSceneSignatureOf(plan, 'en'), scenes.checkPlanSceneSignatureOf(structuredClone(plan), 'en'), 'the same plan, the same signature');
});

test('a column compared is a scene of its own under its action: the pipeline its rule is compiled into, the two values meeting in what holds them together', async () => {
  const variant = structuredClone(plan);
  const a1 = variant.actionList[0];
  a1.problemList = [{ level: 'warning', where: 'Member · town', message: 'town is long' }];
  a1.resolved.columnList[2] = { source: 'mas', target: 'mas', compare: 'lookup', kind: 'Lookup', lookup: { by: 'id', isNameChecked: true } };
  a1.resolved.columnList.splice(3, 0, { source: 'web', target: 'origin', compare: 'lookup', kind: 'Lookup', lookup: { by: 'record',
    match: { op: 'and', itemList: [{ source: 'name', target: 'name', kind: 'String' }, { op: 'or', itemList: [{ source: 'code', target: 'code2', kind: 'String' }, { source: 'no', target: 'no', kind: 'Integer' }] }] },
    sourceTable: { logical: 'region', name: 'Region' }, targetTable: { logical: 'region', name: 'Region' } } });
  a1.resolved.columnList[1] = { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', name: 'Kind' }, stepList: [{ op: 'map', name: 'Kind', map: { 1: 10 }, onMissing: 'fail' }] };
  a1.column.columnList.push({ source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'plan', key: 'kind' } } });
  const provider = scenes.checkPlanProviderBuild(variant, { act: actBuild() });
  const sceneOf = (segment) => provider.sceneGet(`/plan/actions/a1/${segment}`);
  const nodeOf = (scene, id) => scene.diagram.nodes.find((one) => one.id === id);
  const lineIdList = (scene) => scene.diagram.connections.map((one) => one.id).sort();
  // the columns of the action are the scenes under it (after its two basic things), each said by its name and how it is compared
  assert.deepEqual(provider.childListGet('/plan/actions/a1').slice(3).map((one) => [one.path.split('/').pop(), one.label]),
    [['town', 'TOWN'], ['kind', 'KIND'], ['mas', 'MAS'], ['web', 'WEB'], ['target:origin', 'Constant: ORIGIN']]);
  assert.equal(provider.sceneGet('/plan/actions/a1/nope'), null);
  assert.equal(provider.sceneGet('/plan/actions/a3/town'), null, 'an action whose tables are not read has none');
  // through steps: the value of each side through its own steps, into one leaf, then what it judges; the label
  // of its way over it (holding the rule as written), edited where it is drawn
  const town = sceneOf('town');
  assert.equal(town.title, 'TOWN → TOWN');
  assert.ok(town.edit?.isStructureFixed);
  assert.deepEqual(nodeOf(town, 'way').data.rule, { source: 'town', target: 'town', compare: 'pipeline' });
  assert.match(nodeOf(town, 'way').data.title, /^How it is compared: /);
  assert.deepEqual(['source:column', 'source:step:0', 'target:column', 'target:step:0'].map((id) => nodeOf(town, id)?.renderer.type), ['card-note', 'operator-text', 'card-note', 'operator-text']);
  assert.deepEqual(lineIdList(town), ['logic:n0>otherwise', 'logic:n0>result', 'source:column>source:step:0', 'source:step:0>logic:n0:in-s', 'target:column>target:step:0', 'target:step:0>logic:n0:in-t']);
  assert.match(nodeOf(town, 'logic:n0').data.title, /the same value/);
  assert.deepEqual(['logic:result', 'logic:otherwise'].map((id) => nodeOf(town, id).data.title), ['Same', 'Different'], 'the answer: one of the two');
  assert.ok(nodeOf(town, 'source:column').position.y < nodeOf(town, 'logic:n0').position.y && nodeOf(town, 'logic:n0').position.y < nodeOf(town, 'target:column').position.y, 'the source over the leaf, the target under it');
  assert.ok(town.diagram.nodes.some((one) => one.id.startsWith('note:') && one.data.text === 'town is long'), 'what the plan says wrongly of the column, beside it');
  linesAreDrawable(town.diagram);
  // through a mapping of the plan: its pairs as a card with their labels, opening the scene of the mapping
  const kind = sceneOf('kind');
  const map = nodeOf(kind, 'source:step:0');
  assert.equal(map.renderer.type, 'operator-mapping');
  assert.deepEqual(map.data.rows.map((row) => [row.key, row.value]), [['1 · One', '10 · One']]);
  assert.equal(map.link, '/plan/mappings/kind');
  // a value the mapping lacks: a way of its own off the mapping, in a row under it; the row cannot be judged, so it ends there
  const missing = nodeOf(kind, 'source:missing');
  assert.deepEqual([missing.data.title, missing.data.text], ['A value the mapping lacks', 'The row cannot be judged']);
  assert.ok(lineIdList(kind).includes('source:step:0>source:missing') && !lineIdList(kind).some((id) => id.startsWith('source:missing>')), 'it ends on its card');
  assert.ok(missing.position.y > map.position.y && missing.position.x > map.position.x, 'right of the mapping, in a row under it');
  assert.ok(!kind.diagram.nodes.some((one) => one.id.startsWith('note:') && one.data.title === 'A value the mapping lacks'), 'said on the way, not in a note');
  linesAreDrawable(kind.diagram);
  // compared as empty, or as it is: the way goes on into the leaf, as the mapping's does
  for (const onMissing of ['null', 'keep']) {
    a1.resolved.columnList[1].stepList[0].onMissing = onMissing;
    const other = scenes.checkPlanProviderBuild(variant, { act: actBuild() }).sceneGet('/plan/actions/a1/kind');
    assert.equal(nodeOf(other, 'source:missing').data.text, onMissing === 'null' ? 'Compared as empty' : 'Compared as it is');
    assert.ok(lineIdList(other).includes('source:missing>logic:n0:in-s') && lineIdList(other).includes('source:step:0>logic:n0:in-s'));
    linesAreDrawable(other.diagram);
  }
  a1.resolved.columnList[1].stepList[0].onMissing = 'fail';
  // a lookup by its id and its name: two leaves joined by AND, the name read on a branch of its own
  const mas = sceneOf('mas');
  assert.deepEqual(mas.diagram.nodes.filter((one) => one.renderer.type === 'card-label' && one.id !== 'way').map((one) => one.data.title), ['AND']);
  assert.ok(lineIdList(mas).includes('source:column>logic:n1:in-s') && lineIdList(mas).includes('source:name>logic:n2:in-s'));
  assert.ok(nodeOf(mas, 'source:name').position.y > nodeOf(mas, 'source:column').position.y, 'a branch stands in a row of its own');
  linesAreDrawable(mas.diagram);
  // a lookup by the records referred to: the record of each side, a leaf per pair of columns, the groups of its expression
  const web = sceneOf('web');
  assert.deepEqual(web.diagram.nodes.filter((one) => one.renderer.type === 'card-label' && one.id !== 'way').map((one) => one.data.title).sort(), ['AND', 'OR']);
  assert.equal(web.diagram.nodes.filter((one) => one.id.startsWith('logic:') && one.renderer.type === 'card-note' && !['logic:result', 'logic:otherwise'].includes(one.id)).length, 3);
  assert.equal(lineIdList(web).filter((id) => id.startsWith('source:record>')).length, 3);
  assert.deepEqual([nodeOf(web, 'logic:result').data.title, nodeOf(web, 'logic:result').data.text], ['Same', 'The same record']);
  linesAreDrawable(web.diagram);
  // a constant: from nothing, its steps the source
  const origin = sceneOf('target:origin');
  assert.equal(nodeOf(origin, 'source:column'), undefined);
  assert.equal(nodeOf(origin, 'source:step:0').renderer.type, 'operator-text');
  linesAreDrawable(origin.diagram);
  // shown alone (the dialog of the action), nothing of the scene of a column leads out of it
  const kindAlone = scenes.actionProviderOf(provider, 'a1').sceneGet('/plan/actions/a1/kind');
  assert.equal(nodeOf(kindAlone, 'source:step:0').link, undefined);
  // a column not compared ends on 廃棄, with why; its line to 廃棄 leads there in the view drawing it
  const abandonView = scenes.checkPlanProviderBuild(plan, { act: actBuild() }).sceneGet('/plan/actions/a1').viewList.find((one) => one.id === 'abandon').diagram;
  assert.equal(abandonView.connections.find((one) => one.id === 'rule:web').link, '/plan/actions/a1/web');
  const notCompared = scenes.checkPlanProviderBuild(plan, { act: actBuild() }).sceneGet('/plan/actions/a1/web');
  assert.ok(notCompared.diagram.nodes.some((one) => one.renderer.type === 'operator-abandon'));
  assert.ok(notCompared.diagram.nodes.some((one) => one.data.title === 'Why it is not compared' && one.data.text === 'gone'));
  linesAreDrawable(notCompared.diagram);
  // every word said there has its Japanese (the names of the column types are said as the platform says them)
  const { typeLabelOf } = await server.ssrLoadModule('/src/graph/mig-map-scenes.js');
  const typeWordSet = new Set(['String', 'Picklist', 'Lookup', 'Uniqueidentifier'].map(typeLabelOf));
  const said = new Set();
  const word = (text) => { said.add(text); return text; };
  const wordProvider = scenes.checkPlanProviderBuild(variant, { word, act: actBuild() });
  for (const one of wordProvider.childListGet('/plan/actions/a1').slice(3)) wordProvider.sceneGet(one.path);
  scenes.checkPlanProviderBuild(plan, { word, act: actBuild() }).sceneGet('/plan/actions/a1/web');
  assert.deepEqual([...said].filter((one) => !(one in ja.JA) && !typeWordSet.has(one)), []);
});

test('how the rows of an action are found and which are checked are scenes of their own under it, read only: the query each is', async () => {
  const variant = structuredClone(plan);
  const a1 = variant.actionList[0];
  a1.identify = { from: 'inline', by: 'expression', expression: { op: 'and', itemList: [{ source: 'town', target: 'town', stepList: [{ op: 'trim' }] }, { op: 'or', itemList: [{ source: 'kind', target: 'kind2' }, { op: 'not', itemList: [{ source: 'mid', target: 'm2id' }] }] }] } };
  a1.resolved.identify = a1.identify;
  a1.filter = { op: 'and', itemList: [{ column: 'town', op: 'is-not-empty' }, { op: 'or', itemList: [{ column: 'kind', op: 'eq', value: 1 }, { column: 'web', op: 'is-empty' }] }] };
  a1.rowSet = { idList: ['x', 'y'], count: 2 };
  const provider = scenes.checkPlanProviderBuild(variant, { act: actBuild() });
  const nodeOf = (scene, id) => scene.diagram.nodes.find((one) => one.id === id);
  const groupsOf = (scene) => scene.diagram.nodes.filter((one) => one.renderer.type === 'card-label').map((one) => one.data.title).sort();
  // under the action, first: its two basic things, then its columns
  assert.deepEqual(provider.childListGet('/plan/actions/a1').slice(0, 3).map((one) => [one.path.split('/').pop(), one.label]),
    [['rows:found-by', 'Rows found by'], ['rows:source', 'Rows of the source checked'], ['rows:target', 'Rows of the target checked']]);
  // the lines and nodes of the key and of the conditions lead there too; the label says an expression as one
  const actionScene = provider.sceneGet('/plan/actions/a1').diagram;
  assert.match(actionScene.nodes.find((one) => one.id === 'identify').data.title, /^Rows found by: expression town and \(kind ＝ kind2 or not/);
  assert.equal(actionScene.nodes.find((one) => one.id === 'identify').data.valueText, 'Found by an expression: town (Trim spaces) ＝ town and (kind ＝ kind2 or not (mid ＝ m2id))');
  assert.ok(actionScene.nodes.filter((one) => one.id.startsWith('identify:')).every((one) => one.link === '/plan/actions/a1/rows:found-by'));
  assert.ok(actionScene.connections.filter((one) => one.id.startsWith('filter:source')).every((one) => one.link === '/plan/actions/a1/rows:source'));
  // how a row finds its row: each pair a leaf reached from its column of each side (the source's through its
  // steps), joined as the expression says, into judged its row; read only
  const found = provider.sceneGet('/plan/actions/a1/rows:found-by');
  assert.equal(found.edit, undefined);
  assert.deepEqual(groupsOf(found), ['AND', 'NOT', 'OR']);
  assert.equal(nodeOf(found, 'logic:result').data.title, 'judged its row');
  assert.equal(nodeOf(found, 'source:step:0:0').renderer.type, 'operator-text');
  assert.ok(found.diagram.connections.some((one) => one.id === 'source:step:0:0>logic:n1:in-s') && found.diagram.connections.some((one) => one.id === 'target:column:town>logic:n1:in-t'));
  assert.ok(found.diagram.nodes.some((one) => one.data.title === 'When no single row is found'));
  linesAreDrawable(found.diagram);
  // the same id: one leaf, the ids of the two tables
  const byId = scenes.checkPlanProviderBuild(plan, { act: actBuild() }).sceneGet('/plan/actions/a1/rows:found-by');
  assert.deepEqual(['source:column:mid', 'target:column:m2id'].map((id) => Boolean(nodeOf(byId, id))), [true, true]);
  assert.equal(nodeOf(byId, 'logic:n0').data.title, '＝ the same id');
  // which rows of the source are checked: the set it reads AND its conditions, each from its column
  const source = provider.sceneGet('/plan/actions/a1/rows:source');
  assert.deepEqual(groupsOf(source), ['AND', 'AND', 'OR']);
  assert.equal(nodeOf(source, 'logic:n1').data.title, 'A set of rows');
  assert.ok(source.diagram.connections.some((one) => one.id === 'source:table>logic:n1:in'));
  assert.ok(source.diagram.connections.some((one) => one.id === 'source:column:town>logic:n3:in'));
  assert.equal(nodeOf(source, 'logic:result').data.title, 'Rows of the source checked');
  linesAreDrawable(source.diagram);
  // no condition: every row of the table
  const target = provider.sceneGet('/plan/actions/a1/rows:target');
  assert.equal(nodeOf(target, 'logic:n0').data.title, 'Every row');
  linesAreDrawable(target.diagram);
  // a row count finds no rows: its two sides counted alone
  const count = structuredClone(plan);
  Object.assign(count.actionList[0], { kind: 'row-count', targetFilter: { column: 'town', op: 'is-not-empty' } });
  const countProvider = scenes.checkPlanProviderBuild(count, { act: actBuild() });
  assert.deepEqual(countProvider.childListGet('/plan/actions/a1').map((one) => one.path.split('/').pop()), ['rows:source', 'rows:target']);
  assert.equal(countProvider.sceneGet('/plan/actions/a1/rows:found-by'), null);
  assert.equal(nodeOf(countProvider.sceneGet('/plan/actions/a1/rows:target'), 'logic:result').data.title, 'Rows of the target counted');
  // shown alone (the dialog of the action): they are scenes under it, with their commands
  const alone = scenes.actionProviderOf(provider, 'a1');
  assert.ok(alone.sceneGet('/plan/actions/a1/rows:source'));
  assert.equal(alone.commandListGet('/plan/actions/a1/rows:source', { kind: 'canvas' }).list[0].id, 'filter-form');
  // every word said there has its Japanese (the names of the column types are said as the platform says them)
  const { typeLabelOf } = await server.ssrLoadModule('/src/graph/mig-map-scenes.js');
  const typeWordSet = new Set(['String', 'Picklist', 'Lookup', 'Uniqueidentifier', 'DateTime'].map(typeLabelOf));
  const said = new Set();
  const word = (text) => { said.add(text); return text; };
  const wordProvider = scenes.checkPlanProviderBuild(variant, { word, act: actBuild() });
  for (const one of wordProvider.childListGet('/plan/actions/a1').slice(0, 3)) wordProvider.sceneGet(one.path);
  wordProvider.sceneGet('/plan/actions/a1');
  assert.deepEqual([...said].filter((one) => !(one in ja.JA) && !typeWordSet.has(one)), []);
});

test('every word of the check pages and of the operators has its Japanese', () => {
  const wordList = [
    ...Object.values(data.ACTION_KIND_LABEL), ...Object.values(data.ACTION_KIND_WHAT), ...Object.values(data.COMPARE_LABEL), ...Object.values(data.IDENTIFY_LABEL),
    ...Object.values(data.LOOKUP_BY_LABEL), ...Object.values(data.CHOICE_BY_LABEL), ...Object.values(data.CHOICE_MAP_FROM_LABEL), ...Object.values(data.CHOICE_ON_MISSING_LABEL),
    ...Object.values(data.RULE_FROM_LABEL), ...Object.values(data.OUTCOME_LABEL), ...Object.values(data.OUTCOME_SHORT), ...Object.values(data.OUTCOME_WHAT),
    ...Object.values(data.ACTION_STATE_LABEL), ...data.BATCH_STATE_LIST.map((one) => one.label),
    ...Object.values(data.LOG_LEVEL_LABEL), ...Object.values(data.ERROR_KIND_LABEL), ...['completed', 'paused', 'failed', 'interrupted', null].map(data.runEndLabel),
    ...op.ETL_OP_LIST.flatMap((one) => [one.label, one.does, ...(one.paramList ?? []).map((param) => param.label)]),
    ...op.ETL_FILTER_OP_LIST.map((one) => one.label), ...op.ETL_GROUP_LIST.map((one) => one.label), ...op.ETL_TYPE_CLASS_LIST.map((one) => one.label),
    ...Object.values(op.ETL_LOGIC_LABEL), 'and', 'or', 'not ({text})', '{column} {op} {value}', '{column} {op}', 'every row',
    tool.TOOL.check.label, tool.TOOL.check.what,
  ];
  const missing = [...new Set(wordList)].filter((text) => !(text in ja.JA));
  assert.deepEqual(missing, []);
  // what the scenes of an action say of its two basic things, and what a right-click on them offers
  const said = new Set();
  const word = (text, param) => { said.add(text); return param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text; };
  const variant = structuredClone(plan);
  variant.actionList[0].resolved.identify = { by: 'key', columnList: [{ source: 'town', target: 'town' }, { source: 'mas', target: 'mas' }] };
  variant.actionList[0].identify = { from: 'table-map', param: 'migration', table: 'm' };
  variant.actionList.push({ ...structuredClone(plan.actionList[0]), id: 'a9', kind: 'row-count' });
  const provider = scenes.checkPlanProviderBuild(variant, { word, act: actBuild() });
  const before = new Set();
  for (const id of ['a1', 'a2', 'a9']) {
    provider.sceneGet(`/plan/actions/${id}`);
    for (const target of [{ kind: 'node', node: { id: 'identify' } }, { kind: 'node', node: { id: 'filter' } }, { kind: 'node', node: { id: 'filter-target' } }]) provider.commandListGet(`/plan/actions/${id}`, target);
  }
  provider.commandListGet('/plan/actions', { kind: 'canvas' }).list.find((one) => one.id === 'action-find').start({}).search('nothing here');
  assert.deepEqual([...said].filter((text) => !before.has(text) && !(text in ja.JA)), []);
});

// ---------- adding actions, step by step; why a plan cannot run

test('adding actions asks one question a step, the steps following the answers', () => {
  // the usual answers: a row comparison of one pair
  assert.deepEqual(data.actionAddPathOf({ kind: 'row-compare', count: 'one' }), ['count', 'database', 'pair', 'kind', 'column', 'review']);
  // several pairs: where they come from is asked; from the tables of concern, the pairs are ticked
  assert.deepEqual(data.actionAddPathOf({ kind: 'row-compare', count: 'many', from: 'concern' }), ['count', 'from', 'database', 'pair-list', 'kind', 'column', 'review']);
  // from the table maps of a migration plan: no database and no columns are asked, the maps say them
  assert.deepEqual(data.actionAddPathOf({ kind: 'row-compare', count: 'many', from: 'table-map' }), ['count', 'from', 'table-map', 'review']);
  // a row count compares no column
  assert.deepEqual(data.actionAddPathOf({ kind: 'row-count', count: 'one' }), ['count', 'database', 'pair', 'kind', 'review']);
  for (const stepId of ['kind', 'count', 'from', 'database', 'pair', 'pair-list', 'table-map', 'column', 'review']) assert.ok(data.ACTION_ADD_STEP_LABEL[stepId], stepId);
});

test('a plan that cannot run says why: no action, every action off, its errors (the first few)', () => {
  assert.deepEqual(data.planRunWhy({ isRunnable: true }), []);
  assert.deepEqual(data.planRunWhy({ isRunnable: false, actionList: [], problemList: [] }), ['It has no action yet: add one first.']);
  assert.deepEqual(data.planRunWhy({ isRunnable: false, actionList: [{ isDisabled: true }], problemList: [] }), ['Every action is switched off.']);
  const problemList = [1, 2, 3, 4, 5].map((n) => ({ level: 'error', where: `action ${n}`, message: `wrong ${n}` }));
  const why = data.planRunWhy({ isRunnable: false, actionList: [{}], problemList: [...problemList, { level: 'warning', where: 'x', message: 'only a warning' }] });
  assert.deepEqual(why, ['5 errors keep it from running:', '・action 1: wrong 1', '・action 2: wrong 2', '・action 3: wrong 3', 'and 2 more: see Problems below.']);
});

test('every word of adding actions step by step and of a button that cannot be used has its Japanese', () => {
  const wordList = [...Object.values(data.ACTION_ADD_STEP_LABEL), 'Next', 'Steps', 'Step {at} of {count}',
    'What should the action check?', 'One pair of tables, or several at once?', 'Where do the pairs come from?', 'Which databases does it read?', 'Which two tables?',
    'Which pairs of tables?', 'Which table maps?', 'How are the columns compared at first?', 'Add this action?', 'Add these {count} actions?',
    'It has no action yet: add one first.', 'Every action is switched off.', '{count} errors keep it from running:', 'and {count} more: see Problems below.', 'No action of it can run yet: see their problems.'];
  assert.deepEqual([...new Set(wordList)].filter((text) => !(text in ja.JA)), []);
});

// ---------- a plan as a document kept in versions; what it depends on

test('a plan is read in versions: which one, whether its changes are saved, why they cannot be saved', () => {
  assert.equal(data.versionText({ number: 2, count: 3 }), 'Version 2 of 3');
  assert.equal(data.versionText({}), '');
  assert.equal(data.planFromText({ plan: 'p1', planName: 'Areas', versionNumber: 2 }), 'Areas, version 2');
  assert.equal(data.planFromText({ plan: 'p1', planName: 'Areas', versionNumber: 2, isUnsaved: true }), 'Areas, version 2 with changes not saved');
  // nothing changed: nothing to save, into it or as a new version
  assert.equal(data.saveWhy({ number: 1, isDirty: false }, false), 'Nothing changed since it was saved.');
  assert.match(data.saveWhy({ number: 1, isDirty: false }, true), /nothing to save as a new version/);
  // a version an execution was made from is kept as it was: only a new version
  assert.match(data.saveWhy({ number: 2, isDirty: true, isLocked: true }, false), /kept as it was/);
  assert.equal(data.saveWhy({ number: 2, isDirty: true, isLocked: true }, true), '');
  assert.equal(data.saveWhy({ number: 2, isDirty: true }, false), '');
});

test('what is not found as expected says what it names, what was expected, and what can be done', () => {
  const column = { kind: 'column-missing', effect: 'rule', param: 'target', table: 'new_area', column: 'new_title', expected: { name: 'Title', type: 'String' }, sideList: ['target'],
    actionList: [{ id: 'a1', name: 'Areas', effect: 'rule' }, { id: 'a2', name: 'Areas 2', effect: 'rule' }] };
  assert.equal(data.dependWhatOf(column), 'target.new_area.new_title');
  assert.equal(data.dependExpectedText(column), 'Title · String');
  assert.equal(data.dependSideOf(column), 'target');
  assert.deepEqual(data.dependFixListOf(column), ['column-rebind', 'column-drop', 'table-open']);
  // of a key or a condition: not dropped from there; of one action: its form too
  assert.deepEqual(data.dependFixListOf({ ...column, actionList: [{ id: 'a1', effect: 'action' }] }), ['column-rebind', 'table-open', 'action']);
  assert.deepEqual(data.dependFixListOf({ kind: 'table-missing', actionList: [] }), ['table-rebind']);
  // the table a lookup refers to, not of the plan: copied into it from its database
  assert.deepEqual(data.dependFixListOf({ kind: 'table-missing', isReferred: true, actionList: [] }), ['table-copy', 'action']);
  assert.deepEqual(data.dependFixListOf({ kind: 'binding-none' }), ['bind']);
  assert.deepEqual(data.dependFixListOf({ kind: 'column-changed', actionList: [{ id: 'a1' }] }), ['accept', 'table-open', 'action']);
  assert.deepEqual(data.dependFixListOf({ kind: 'table-map-missing' }), ['localize', 'bind']);
  // a table of the plan its database lacks or has otherwise: said, opened, copied again
  assert.deepEqual(data.dependFixListOf({ kind: 'table-not-read' }), ['table-open']);
  assert.deepEqual(data.dependFixListOf({ kind: 'table-differs' }), ['table-read', 'table-open']);
  assert.equal(data.dependExpectedText({ kind: 'table-changed', expected: { logical: 'new_a' }, found: { logical: 'new_b' } }), 'new_a → new_b');
  assert.equal(data.dependExpectedText({ kind: 'column-changed', changeList: [{ key: 'type', expected: 'String', found: 'Memo' }] }), 'type String → Memo');
  for (const kind of data.DEPEND_KIND_LIST) assert.ok(data.DEPEND_KIND_LABEL[kind], kind);
  // every action left out: a plan that cannot run says what they need is not found
  const why = data.planRunWhy({ isRunnable: false, actionList: [{ isLeftOut: true, leftOutWhy: 'the source table gone is not defined' }], problemList: [] });
  assert.match(why[0], /not found as expected/);
  assert.equal(why[1], '・the source table gone is not defined');
  // why an action cannot run, in the words of the app: the parameter its table is read through, or what it names itself
  const action = { id: 'a1', source: { param: 'source' }, target: { param: 'target' }, tableBySide: { source: { param: 'source', logical: 'x' }, target: { param: 'target', logical: 'y' } }, leftOutWhy: 'raw' };
  const blocked = (...dependList) => data.actionBlockedText({ dependList }, action);
  assert.equal(blocked(), 'raw');
  assert.match(blocked({ kind: 'binding-missing', effect: 'run', param: 'source' }, { kind: 'binding-none', effect: 'run', param: 'other' }), /^source: Bound to what is gone$/i);
  assert.equal(blocked({ kind: 'table-missing', effect: 'action', param: 'target', table: 'y', actionList: [{ id: 'a1' }] }), 'target.y: Table not found');
  assert.equal(data.actionBlockedText({}, { id: 'a1' }), '');
});

test('the board of a plan holds no execution, marks an action left out and a parameter bound to nothing', () => {
  const variant = structuredClone(plan);
  variant.actionList[2].isLeftOut = true;
  variant.paramList[0] = { ...variant.paramList[0], binding: 'none', planTable: { tableCount: 2, choiceCount: 0 } };
  variant.execList = [{ id: 'e1', name: 'E' }];
  const board = scenes.checkPlanProviderBuild(variant, { act: actBuild() }).sceneGet('/plan').viewList[0].diagram;
  const at = (id) => board.nodes.find((node) => node.id === id);
  assert.ok(!at('block:exec'));
  assert.equal(at('action:a3').data.badge, 'cannot run');
  // the tables of the plan assumed to be in it, counted on its row
  assert.equal(at('param:source').data.badge, '2 tables');
  assert.equal(at('param:source').data.statusTone, 'amber');
  // read only (given nothing to do): no command, no edit
  const read = scenes.checkPlanProviderBuild(variant, {});
  assert.deepEqual(read.commandListGet('/plan', { kind: 'canvas' }), []);
  assert.ok(!read.sceneGet('/plan').viewList[0].diagram.nodes.some((node) => node.id.startsWith('ghost:')));
  assert.equal(read.sceneGet('/plan/actions/a1').edit, undefined);
  // nor how the plan stands today: that is said where it is changed
  const readAt = (id) => read.sceneGet('/plan').viewList[0].diagram.nodes.find((node) => node.id === id);
  assert.deepEqual([readAt('action:a3').data.badge, readAt('param:source').data.statusTone], [undefined, undefined]);
});

test('every word of a plan as a document and of what it depends on has its Japanese', () => {
  const wordList = [...Object.values(data.DEPEND_KIND_LABEL), ...Object.values(data.DEPEND_EFFECT_LABEL), 'Version {number} of {count}', '{name}, version {number}',
    '{name}, version {number} with changes not saved', 'Nothing changed since it was saved.', 'Nothing changed since version {number}: there is nothing to save as a new version.',
    'Version {number} is kept as it was: an execution was made from it. Save the changes as a new version.', '{key} {expected} → {found}', 'type', 'choice', 'targetList', 'none',
    'No action can run: what they need is not found as expected. See What it depends on.', 'left out', 'cannot run', 'local', 'Icons', 'List'];
  assert.deepEqual([...new Set(wordList)].filter((text) => !(text in ja.JA)), []);
});

test('a side of an action reads a table of the plan and a version of it, an action of before its tables a table by name', () => {
  const definition = { logical: 'new_member', name: '会員', columnList: [{ logical: 'new_name', type: 'String' }] };
  const planNow = { tableById: { t1: { id: 't1', param: 'target', version: 2, definitionByVersion: { 2: definition } } } };
  const action = { source: { table: 't0', version: 1 }, target: { table: 't1', version: 2 },
    tableBySide: { source: { id: 't0', version: 1, param: 'source', logical: 'new_memberbasic', name: '会員基本', versionCount: 1 }, target: { id: 't1', version: 2, param: 'target', logical: 'new_member', name: '会員', versionCount: 2 } } };
  assert.deepEqual(data.sideOf(action, 'target'), { param: 'target', table: 'new_member', name: '会員', tableId: 't1', version: 2, versionCount: 2, isLatest: undefined, isMissing: false });
  assert.equal(data.tableOf(planNow, action, 'target'), definition);
  // the version said only when the table has more than one
  assert.equal(data.sideText(action, 'target'), '会員 v2');
  assert.equal(data.sideText(action, 'source'), '会員基本');
  // a plan frozen before the plan held its tables, an execution's action, a spec: { param, table }
  const before = { tableByParam: { source: { new_area: definition } } };
  assert.equal(data.tableOf(before, { source: { param: 'source', table: 'new_area' } }, 'source'), definition);
  assert.equal(data.sideOf({ source: { param: 'source', table: { logical: 'new_area', name: 'エリア' } } }, 'source').name, 'エリア');
  // the scope narrows by the logical name a side reads, whatever holds it
  assert.deepEqual([...data.actionShownSetOf([{ id: 'a1', ...action }], { target: new Set(['new_member']) })], ['a1']);
  // where a table came from, said and never followed
  assert.equal(data.tableFromText({ kind: 'reading', databaseName: 'Cloud' }), 'Cloud as read');
  assert.equal(data.tableFromText({ kind: 'table', tableName: '会員', version: 1 }), '会員 v1 of the plan');
});

test('the status of an action of an execution: where it is, then its rows, the same and not the same apart', () => {
  const text = (partList) => partList.map((part) => part.text).join('');
  const compare = { id: 'a1', kind: 'row-compare', name: 'Members', state: 'running', rowCount: 5000, source: { table: 'new_memberbasic' }, target: { table: 'new_member' },
    count: { read: 1200, filtered: 10, checked: 1190, same: 1180, different: 6, missing: 3, ambiguous: 0, failed: 1 }, batchList: [{ index: 0, state: 'done', count: { same: 5 } }, { index: 1, state: 'running' }] };
  assert.deepEqual(data.actionStatusOf(compare), { label: 'going', tone: 'blue' });
  const partList = data.actionStatusPartList(compare);
  assert.equal(text(partList), '1,200 (1,180 / 10) / 5,000');
  assert.deepEqual(partList.filter((part) => part.tone).map((part) => [part.text, part.tone]), [['1,180', 'green'], ['10', 'red']]);
  assert.ok(partList.filter((part) => part.text.trim().match(/^\d/)).every((part) => part.title));
  // done: clean or not; nothing to say before its batches are cut; a count of none has no colour
  assert.deepEqual(data.actionStatusOf({ ...compare, state: 'done', isClean: true }), { label: 'clean', tone: 'green' });
  assert.deepEqual(data.actionStatusOf({ ...compare, state: 'done', isClean: false }), { label: 'not clean', tone: 'amber' });
  assert.deepEqual(data.actionStatusPartList({ kind: 'row-compare', state: 'pending', count: {} }), []);
  assert.equal(text(data.actionStatusPartList({ kind: 'row-compare', state: 'running', rowCount: 40, count: { read: 0 } })), '0 (0 / 0) / 40');
  assert.equal(data.actionStatusPartList({ kind: 'row-compare', state: 'running', rowCount: 40, count: { read: 0 } }).filter((part) => part.tone).length, 0);
  // a row count: its two counts, the target green when they are equal; it has no batches, said in their place
  const count = { id: 'a2', kind: 'row-count', name: 'Areas', state: 'done', isClean: false, count: { sourceCount: 10, targetCount: 9 }, batchList: [{ index: 0, state: 'done', count: { sourceCount: 10, targetCount: 9 } }] };
  const fill = (words, param = {}) => words.replace(/\{(\w+)\}/g, (found, key) => param[key] ?? found);
  assert.equal(text(data.actionStatusPartList(count, fill)), 'source 10 · target 9');
  assert.equal(data.actionStatusPartList(count).at(-1).tone, 'red');
  assert.equal(data.actionStatusPartList({ ...count, count: { sourceCount: 10, targetCount: 10 } }).at(-1).tone, 'green');
  assert.deepEqual(data.actionStatusPartList({ ...count, state: 'pending', count: {} }), []);
  const [section] = data.checkBlockMap([compare, count]);
  assert.deepEqual(section.groupList.map((group) => [group.label, group.note, group.status.label, group.blockText, group.blockList.length]),
    [['Members', 'new_memberbasic → new_member', 'going', undefined, 2], ['Areas', undefined, 'not clean', 'counted in one pass: no batches', 0]]);
  // every word of it has its Japanese
  for (const key of [...Object.values(data.CHECK_BLOCK_COLUMN), 'counted in one pass: no batches', 'source {count}', 'target {count}', 'Rows read so far', 'Rows of the source table'])
    assert.ok(key in ja.JA, key);
});

// ---------- the rows side by side (view/check-sides.js)

test('the rows side by side: the key first, a line a group in the color of its outcome, cells in words', async () => {
  const { sidesTablesOf } = await server.ssrLoadModule('/src/view/check-sides.js');
  const sides = {
    by: 'key', source: { table: 'new_lease', tableName: '賃貸契約' }, target: { table: 'new_contract', tableName: '契約' },
    keyList: [{ id: 'k0', source: 'new_number', target: 'new_contractnumber', sourceName: '契約番号', targetName: '契約番号' }],
    columnList: [{ id: 'c1', source: 'new_rent', target: 'new_rent', sourceName: '賃料', targetName: '賃料', count: 2 }],
    groupList: [
      { id: 's1', outcome: 'different', source: { id: 's1', keyBy: { k0: { state: 'value', value: 'C-1' } }, cellBy: { c1: { state: 'differ', value: 80000, after: 80000 } } },
        targetList: [{ id: 't1', keyBy: { k0: { state: 'same' } }, cellBy: { c1: { state: 'differ', value: 88000 } } }] },
      { id: 's2', outcome: 'missing', source: { id: 's2', keyBy: { k0: { state: 'value', value: 'C-2' } }, cellBy: {} }, targetList: [] },
      { id: 's3', outcome: 'ambiguous', targetCount: 3, source: { id: 's3', keyBy: {}, cellBy: { c1: { state: 'value', value: 1 } } },
        targetList: [{ id: 't3', outcome: 'same', keyBy: {}, cellBy: { c1: { state: 'same' } } }, { id: 't4', outcome: 'different', isFilteredTarget: true, keyBy: {}, cellBy: { c1: { state: 'differ', value: 2 } } }] },
    ],
  };
  const tables = sidesTablesOf(sides, (text, value = {}) => text.replace(/\{(\w+)\}/g, (_, key) => String(value[key])));
  assert.equal(tables.leftTitle, 'Source: 賃貸契約 (new_lease)');
  assert.deepEqual(tables.columnList.map((one) => [one.id, one.left.title, one.left.sub]), [['k0', '契約番号', 'Finds the row · new_number'], ['c1', '賃料', 'new_rent']]);
  const [different, missing, ambiguous] = tables.groupList;
  assert.deepEqual([different.link, different.tone, different.label], ['pair', 'warning.main', 'Different']);
  assert.deepEqual(different.leftList[0].cellBy.c1, { text: '80000', sub: '→ 80000', tone: 'error' });
  assert.deepEqual(different.rightList[0].cellBy.k0, { text: '＝', isDim: true, title: 'The same as the other side' });
  assert.deepEqual([missing.link, missing.rightEmpty], ['none', 'No row of the target has the values of its key']);
  assert.deepEqual([ambiguous.link, ambiguous.label, ambiguous.rightMore], ['fork', 'Ambiguous 3', '1 more rows of the target have the values of its key']);
  assert.deepEqual(ambiguous.rightList.map((one) => [one.headSub, one.tone, one.isDim]), [['Would be the same', 'success', false], ['Would differ in 1 · left out by the conditions of the target', undefined, true]]);
});

// ---------- a row whole (view/check-row.js)

test('a row whole: a row of each table per column, how it is found first and thick, a pair that differs red, the rest dimmed or alone', async () => {
  const { rowWholeTablesOf, pairWayText, candidateSaidOf, rowNowText } = await server.ssrLoadModule('/src/view/check-row.js');
  const word = (text, value = {}) => text.replace(/\{(\w+)\}/g, (_, key) => String(value[key]));
  const column = (logical, name, type) => ({ logical, name, type });
  const whole = {
    by: 'guid', isRead: true, isIndexed: false, isChanged: true, now: { outcome: 'different' },
    source: { table: 'new_area', tableName: 'エリア', primaryId: 'new_areaid', columnList: [column('new_areaid', 'エリア', 'Uniqueidentifier'), column('new_name', 'エリア名', 'String'), column('new_memo', 'メモ', 'Memo'), { ...column('to', '宛先', 'PartyList'), readWhy: 'a party list' }] },
    target: { table: 'new_area', tableName: 'エリア', primaryId: 'new_areaid', columnList: [column('new_areaid', 'エリア', 'Uniqueidentifier'), column('new_name', 'エリア名', 'String'), column('new_code', 'コード', 'String')] },
    pairList: [
      { id: 'id', kind: 'identify', by: 'guid', source: 'new_areaid', target: 'new_areaid' },
      { id: 'c0', kind: 'compare', source: 'new_memo', target: null, compare: 'ignore', judge: 'ignore', label: 'not compared' },
      { id: 'c1', kind: 'compare', source: 'new_name', target: 'new_name', compare: 'pipeline', judge: 'equal', label: 'trim', isStepped: true },
    ],
    row: { id: 'a1', outcome: 'same' },
    sourceRow: { id: 'a1', valueBy: { new_areaid: 'a1', new_name: ' 本町 ', new_memo: null }, judgeBy: {} },
    targetList: [{ id: 'a1', valueBy: { new_areaid: 'a1', new_name: '本町（改称）', new_code: 'X' }, outcome: 'different',
      judgeBy: { id: { state: 'same' }, c1: { state: 'differ', source: ' 本町 ', target: '本町（改称）', expected: '本町' } } }],
  };
  const tables = rowWholeTablesOf(whole, null, word);
  assert.deepEqual(tables.columnList.map((one) => one.left.title), ['Logical name', 'Type', 'Value']);
  assert.deepEqual(tables.groupList.map((one) => one.id), ['pair:id', 'pair:c1', 'pair:c0', 'source:to', 'target:new_code']);
  const [identify, name, memo, alone, code] = tables.groupList;
  assert.deepEqual([identify.link, identify.tone, identify.lineWidth, identify.label], ['pair', 'warning.main', 3, 'Rows found by: the same id']);
  assert.deepEqual([name.tone, name.label], ['error', 'same value, after steps']);
  assert.deepEqual(name.leftList[0].cellBy.value, { text: '␣本町␣', sub: '→ 本町', tone: 'error', title: '␣本町␣\n→ 本町\nThe values differ' });
  assert.deepEqual(name.rightList[0].cellBy.value, { text: '本町（改称）', sub: undefined, tone: 'error', title: '本町（改称）\nThe values differ' });
  assert.deepEqual([memo.link, memo.tone, memo.label, memo.leftList[0].isDim, memo.rightList.length], ['none', 'muted', 'not compared', true, 0]);
  assert.deepEqual([alone.leftList[0].cellBy.value.text, alone.leftList[0].cellBy.value.isDim, alone.rightList.length], ['—', true, 0]);
  assert.deepEqual([code.leftList.length, code.rightList[0].cellBy.value.text], [0, 'X']);
  assert.equal(rowNowText(whole, word), 'Different: otherwise than when it was checked');
  // missing: no row of the target; the right of how it is found says why, dashed
  const missing = rowWholeTablesOf({ ...whole, now: { outcome: 'missing' }, targetList: [] }, null, word);
  assert.deepEqual([missing.groupList[0].rightEmpty, missing.groupList[1].label, missing.groupList[1].rightList.length], ['No row of the target has its id', undefined, 0]);
  // ambiguous: the row of the target shown is the one chosen; each says what it would be
  const ambiguous = { ...whole, targetList: [whole.targetList[0], { id: 'a2', valueBy: { new_areaid: 'a2', new_name: '本町' }, outcome: 'same', judgeBy: { id: { state: 'same' }, c1: { state: 'same' } } }] };
  assert.equal(rowWholeTablesOf(ambiguous, 'a2', word).groupList[1].rightList[0].cellBy.value.text, '本町');
  assert.deepEqual(candidateSaidOf(ambiguous.targetList[0], word), { text: 'Would differ in 1', tone: 'error.main' });
  assert.deepEqual(pairWayText({ kind: 'compare', source: 'statuscode', compare: 'choice', judge: 'equal', label: 'through the option set map its own map' }, word), 'via its own map');
  assert.equal(pairWayText({ kind: 'compare', source: null, target: 'new_source', compare: 'pipeline', judge: 'equal' }, word), 'constant');
  // every word of it has its Japanese
  for (const key of ['A row whole', 'When it was checked', 'Row of the target shown', 'Not there now', 'same records referred to', '{now}: otherwise than when it was checked', 'Not read: {why}', 'not in its database as read'])
    assert.ok(key in ja.JA, key);
});

test('white space a reader would not see is drawn: at either end of a value, tabs and new lines', async () => {
  const { visibleWhitespace } = await server.ssrLoadModule('/src/shared/visible-whitespace.js');
  assert.deepEqual(['331', '331  ', ' a b ', '  ', 'a\tb', 'a\r\nb', 12].map(visibleWhitespace), ['331', '331␣␣', '␣a b␣', '␣␣', 'a⇥b', 'a⏎↵b', '12']);
});

test('a plan made of other plans: the plans as a tree, what was chosen as the api takes it, examples kept apart', () => {
  const side = (name) => ({ name, logical: 'x' });
  const planList = [{ id: 'p1', name: 'A', partition: 'real', actionList: [{ id: 'a:1', name: 'Members', isNamed: true, kind: 'row-compare', source: side('Old'), target: side('New') }] },
    { id: 'p2', name: 'B', partition: 'example/small-1', isExample: true, actionList: [] }];
  const itemList = data.composeItemListOf(planList);
  assert.deepEqual(itemList.map((one) => [one.id, one.parentId, Boolean(one.isFolder)]), [['plan:p1', null, true], ['action:p1:a:1', 'plan:p1', false], ['plan:p2', null, true]]);
  assert.equal(itemList[1].tableText, 'Old → New');
  assert.deepEqual(data.composeActionListOf([{ id: 'action:p1:a:1', name: 'Renamed' }, { id: 'action:p2:b' }]), [{ plan: 'p1', action: 'a:1', name: 'Renamed' }, { plan: 'p2', action: 'b' }]);
  assert.deepEqual([data.composeFolderWhy('real', ''), data.composeFolderWhy('real', 'real'), data.composeFolderWhy('external/x', 'real')], ['', '', '']);
  assert.ok(data.composeFolderWhy('example/small-1', 'real') && data.composeFolderWhy('example/small-1', 'example/medium-1'));
});

test('a folder for the execution tool: what a side is reached through, whose password goes with it', () => {
  const account = (id, secret) => ({ id, name: id, secret });
  const sideList = [{ side: 'source', throughList: [{ kind: 'connection', id: 'a', name: 'A', why: '', connectionList: [account('a', 'kept')] }, { kind: 'connection', id: 'local', name: 'L', why: 'it holds no connection', isOther: true, connectionList: [account('local', 'none')] }] },
    { side: 'target', throughList: [{ kind: 'pool', id: 'p', name: 'P', why: '', connectionList: [account('a', 'kept'), account('b', 'lacking'), account('c', 'none')] }] }];
  assert.deepEqual(data.runFolderThroughOptionList(sideList[0].throughList).map((one) => [one.value, one.disabled]), [['connection:a', false], ['connection:local', true]]);
  // ready when one is chosen and the tool can use it: what the plan uses may be neither
  assert.deepEqual(['connection:a', 'connection:local', ''].map((value) => data.isThroughUsable(sideList[0], value)), [true, false, false]);
  const pool = { kind: 'pool', name: 'P', why: 'A: no url', connectionList: [{ name: 'A', why: 'no url' }] };
  assert.equal(data.throughWhyText(pool, (text) => `<${text}>`), 'A: <no url>');
  const found = data.runFolderSecretOf(sideList, { source: 'connection:a', target: 'pool:p' });
  // an account of both sides is said once; one that needs no sign-in is not asked
  assert.deepEqual([found.keptCount, found.lackList.map((one) => one.id), found.askedList.map((one) => one.id)], [1, ['b'], ['a', 'b']]);
  assert.deepEqual(data.runFolderSecretOf(sideList, {}), { keptCount: 0, lackList: [], askedList: [] });
});

test('the pairs of tables a plan checks, read off its actions: each once, with the actions checking it by their numbers', () => {
  const side = (logical, name, version) => ({ id: logical, param: logical.startsWith('s') ? 'source' : 'target', logical, name, version });
  const action = (id, source, target, more = {}) => ({ id, kind: 'row-compare', tableBySide: { source, target }, ...more });
  const pairList = data.tablePairListOf({ actionList: [
    action('a', side('s_unit', '部屋', 1), side('t_room', '部屋')), action('b', side('s_area', 'エリア'), side('t_area', 'エリア')),
    // the same pair again, its table read in another version: one pair
    action('c', side('s_unit', '部屋', 2), side('t_room', '部屋'), { kind: 'row-count', isDisabled: true, name: 'Counted' }), { id: 'd', source: {}, target: {}, isLeftOut: true }] });
  assert.deepEqual(pairList.map((one) => [one.source.table, one.target.table, one.actionList.map((each) => each.number)]), [['s_unit', 't_room', [1, 3]], ['s_area', 't_area', [2]], [undefined, undefined, [4]]]);
  assert.deepEqual(pairList[0].actionList[1], { id: 'c', number: 3, name: 'Counted', kind: 'row-count', isDisabled: true });
  assert.equal(pairList[2].source.name, '?');
  assert.deepEqual(data.tablePairListOf(null), []);
});

test('the files a folder for the execution tool will hold, named as they are written', () => {
  const sideList = [{ side: 'source', throughList: [{ kind: 'connection', id: 'a', connectionList: [{ id: 'a', name: 'A', url: 'https://a', user: 'u', secret: 'kept', fileName: 'A.yaml' }] }] },
    { side: 'target', throughList: [{ kind: 'pool', id: 'p', connectionList: [{ id: 'b', name: 'B', secret: 'none', fileName: 'B.yaml' }, { id: 'a', name: 'A', secret: 'kept', fileName: 'A.yaml' }, { id: 'c', name: 'C', secret: 'lacking' }] }] }];
  const chosen = { source: 'connection:a', target: 'pool:p' };
  const folder = { connection: '01.コネクション', plan: '02.検証計画' };
  // a folder of its own: its config file, the plan in the folder of plans, a file a connection (one of both sides once)
  const listed = data.runFolderFileListOf(sideList, chosen, { folder, planFileName: 'マスタ比較', fileNameBy: { b: '移行先 B' } });
  assert.deepEqual(listed.map((one) => one.file), ['config.yaml', '02.検証計画/マスタ比較.yaml', '01.コネクション/A.yaml', '01.コネクション/移行先 B.yaml', '01.コネクション/C.yaml']);
  assert.deepEqual(listed[2].sideList, ['source', 'target']);
  // added to a folder there is: no config file, the names alone (its folders are those its config file names)
  assert.deepEqual(data.runFolderFileListOf(sideList, chosen, { planFileName: 'p.yaml', isConfig: false, isConnectionTaken: false }).map((one) => one.file), ['p.yaml']);
  assert.deepEqual(data.runFolderFileListOf(sideList, { source: 'connection:a' }, { folder, planFileName: 'p' }).length, 3);
  assert.deepEqual(['マスタ 比較', 'a.yaml', '', ' ', 'a/b', 'x.', 'a?'].map(data.runFolderFileNameWhy), ['', '', 'empty', 'empty', 'forbidden', 'forbidden', 'forbidden']);
});
