import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// The ETL operators as the renderer reads them (etl/etl-op.js, etl/etl-diagram.js), what the pages of
// the tool Data check compute (view/check-data.js), the scenes of a check plan
// (graph/check-plan-scenes.js) and the tools a path is shown in (tool.js)
let server, op, diagram, data, scenes, tool, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  op = await server.ssrLoadModule('/src/etl/etl-op.js');
  diagram = await server.ssrLoadModule('/src/etl/etl-diagram.js');
  data = await server.ssrLoadModule('/src/view/check-data.js');
  scenes = await server.ssrLoadModule('/src/graph/check-plan-scenes.js');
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
  assert.equal(section.groupList[1].note, 'waiting');
  assert.deepEqual(data.diffLineList([{ column: 'name', source: 'A', target: 'B' }, { column: 'phone', source: '03-1', expected: '031', target: '0312', actual: '0312' }, { column: 'owner', part: 'name', source: null, target: 'X' }]),
    [{ column: 'name', source: 'A', target: 'B' }, { column: 'phone', source: '03-1 → 031', target: '0312 → 0312' }, { column: 'owner (name)', source: '–', target: 'X' }]);
  assert.equal(data.outcomeDetailText({ outcome: 'different', diff: [{ column: 'name', source: 'A', target: 'B' }] }), 'name: A / B');
  assert.equal(data.outcomeDetailText({ outcome: 'failed', reason: 'key is empty' }), 'key is empty');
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
    refresh: () => log.push(['refresh']),
    sceneGo: (path) => log.push(['scene', path]),
    execNew: () => log.push(['exec']),
    listOf: () => [{ id: 'd3', name: 'Third' }],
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
  // a parameter, a dashed row: what can be done there, in the panel where it is clicked (no form)
  assert.equal(at('param:source').link, 'command:');
  assert.equal(at('ghost:action').link, 'command:action-new');
  assert.equal(at('head:action').link, '/plan/actions');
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

test('an action is its tables, a line per column rule labelled with how it is judged, and the card of how it checks', () => {
  const provider = scenes.checkPlanProviderBuild(plan, { act: actBuild() });
  const diagram = provider.sceneGet('/plan/actions/a1').diagram;
  const line = (id) => diagram.connections.find((one) => one.id === id);
  assert.equal(diagram.nodes.find((node) => node.id === 'settings').link, 'command:');
  assert.equal(line('rule:town').link, 'command:');
  assert.ok(line('rule:town').label.text.length > 0);
  assert.equal(line('rule:kind').label.text, 'via Kind');
  assert.equal(line('rule:mas').label.text, 'same name');
  // not compared: dashed, into the card under the source table
  assert.equal(line('rule:web').target.nodeId, 'abandon');
  assert.ok(line('rule:web').style.strokeDasharray);
  // a constant starts from a card of its own
  assert.equal(line('rule:target:origin').source.nodeId, 'const:origin');
  linesAreDrawable(diagram);
  for (const one of diagram.connections) assert.ok(one.route, `${one.id} is routed`);
  assert.equal(scenes.compareShortOf({ source: 'a', target: 'a', compare: 'same' }), 'same value');
  assert.equal(scenes.compareShortOf({ source: 'a', target: 'a', compare: 'lookup', lookup: { by: 'id', isNameChecked: true } }), 'same id and name');
  // a map of the plan: its option sets, a line per pair
  const choice = provider.sceneGet('/plan/mappings/kind').diagram;
  assert.equal(choice.connections.length, 1);
  linesAreDrawable(choice);
});

test('what can be done is said scene by scene: in the plan, with an action, with a column rule', async () => {
  const act = actBuild();
  const provider = scenes.checkPlanProviderBuild(plan, { act });
  const idsOf = (answer) => (Array.isArray(answer) ? answer : answer.list).map((one) => one.id);
  const planCommand = provider.commandListGet('/plan', { kind: 'canvas' });
  assert.deepEqual(idsOf(planCommand), ['action-new', 'action-map', 'param-database', 'param-schema', 'choice-new', 'choice-import', 'option', 'run']);
  // what cannot be done here is shown greyed out, with why: the plan is given no migration schema
  const disabledOf = (answer) => answer.list.filter((one) => one.isDisabled).map((one) => one.id);
  assert.deepEqual(disabledOf(planCommand), ['action-map', 'choice-import']);
  assert.match(planCommand.list.find((one) => one.id === 'choice-import').reason, /migration schema/);
  // in the actions, what makes actions; in the mappings, what makes a mapping
  assert.deepEqual(idsOf(provider.commandListGet('/plan/actions', { kind: 'canvas' })), ['action-new', 'action-map']);
  assert.deepEqual(idsOf(provider.commandListGet('/plan/mappings', { kind: 'canvas' })), ['choice-new', 'choice-import']);
  const first = provider.commandListGet('/plan', { kind: 'node', node: { id: 'action:a1' } });
  assert.equal(first.heading, '1. Member');
  // the first cannot run earlier: greyed out, not hidden
  assert.deepEqual(disabledOf(first).filter((one) => ['up', 'top', 'down', 'bottom'].includes(one)), ['up', 'top']);
  assert.deepEqual(disabledOf(provider.commandListGet('/plan/actions', { kind: 'node', node: { id: 'action:a2' } })).filter((one) => ['up', 'down'].includes(one)), []);
  assert.deepEqual(idsOf(provider.commandListGet('/plan', { kind: 'node', node: { id: 'block:action' } })), []);
  // the order: a1 one place down
  first.list.find((one) => one.id === 'down').start({});
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(act.log.find((one) => one[1] === 'check/plan/update')[2], { id: 'p1', actionIdList: ['a2', 'a1', 'a3'] });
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
  // a column rule of an action whose rules are its own: changed there, or in its form
  const rule = provider.commandListGet('/plan/actions/a1', { kind: 'line', connection: { id: 'rule:town' } });
  // the ways a column is compared, at once; those its columns cannot take greyed out (town is a text)
  assert.deepEqual(idsOf(rule), ['same', 'lookup-id', 'lookup-id-name', 'lookup-name', 'choice-value', 'choice-label', 'map:kind', 'ignore', 'remove', 'edit']);
  assert.deepEqual(disabledOf(rule), ['lookup-id', 'lookup-id-name', 'lookup-name', 'choice-value', 'choice-label', 'map:kind']);
  assert.ok(idsOf(provider.commandListGet('/plan/actions/a1', { kind: 'canvas' })).includes('edit'));
  assert.deepEqual(idsOf(provider.commandListGet('/plan/mappings/kind', { kind: 'canvas' })), ['edit', 'rename', 'missing', 'propose', 'remove']);
  // renamed in the panel: a text typed, no form
  const rename = provider.commandListGet('/plan/mappings/kind', { kind: 'canvas' }).list.find((one) => one.id === 'rename').start({});
  assert.equal(rename.isText, true);
  rename.choose({ text: 'Kind alias' });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(act.log.find((one) => one[1] === 'check/plan/choice/set')[2].map.name, 'Kind alias');
  // nothing of the plan opens a form: a link is a scene, the panel, or a page of the app
  assert.equal(provider.linkOpen('/plan/actions/a1'), false);
  assert.equal(provider.linkOpen('go:/check/exec/e1'), true);
  assert.deepEqual(act.log.at(-1), ['go', '/check/exec/e1']);
  assert.ok(!act.log.some((one) => one[0] === 'dialog'));
});

test('a mapping and an action are edited in place: a draft of the visual editor, written back', () => {
  const mapping = scenes.mappingEditBuild(plan, plan.choiceMapList[0], { word: (text, param) => (param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text) });
  const draft = structuredClone(mapping.source);
  // the title of the settings is its name; a line per pair, drawn either way
  assert.equal(draft.nodes.find((node) => node.id === 'settings').data.name, 'Kind');
  draft.nodes.find((node) => node.id === 'settings').data.name = 'An alias';
  // a value without a pair: a menu of words in its cell, read back to what it says
  assert.equal(draft.nodes.find((node) => node.id === 'settings').data.rows[0].value, 'The row cannot be judged');
  draft.nodes.find((node) => node.id === 'settings').data.rows[0].value = 'Compared as it is';
  assert.deepEqual(mapping.toMap(draft), { name: 'An alias', source: plan.choiceMapList[0].source, target: plan.choiceMapList[0].target, onMissing: 'keep', optionList: [{ source: 1, target: 10 }] });
  draft.connections = [];
  assert.deepEqual(mapping.toMap(draft).optionList, [{ source: 1, target: null }]);
  draft.connections = [{ id: 'drawn', source: { nodeId: 'target', handleId: 'o10' }, target: { nodeId: 'source', handleId: 'o1' } }];
  assert.deepEqual(mapping.toMap(draft).optionList, [{ source: 1, target: 10 }]);
  draft.connections.push({ id: 'again', source: { nodeId: 'source', handleId: 'o1' }, target: { nodeId: 'target', handleId: 'o10' } });
  assert.throws(() => mapping.toMap(draft), /paired once/);
  // an action: its rules are the lines; how a column is compared, a property of its row
  const action = scenes.actionEditBuild(plan, plan.actionList[0], { word: (text) => text });
  const actionDraft = structuredClone(action.source);
  const sourceTable = actionDraft.nodes.find((node) => node.id === 'source');
  assert.equal(sourceTable.data.columns.find((one) => one.id === 'mas').compare, 'lookup-name');
  sourceTable.data.columns.find((one) => one.id === 'mas').compare = 'lookup-id-name';
  actionDraft.connections = actionDraft.connections.filter((line) => line.id !== 'rule:kind');
  actionDraft.nodes.find((node) => node.id === 'settings').data.rows[0].value = '250';
  const { id: _id, resolved: _resolved, problemList: _problem, isRunnable: _runnable, ...base } = plan.actionList[0];
  const written = action.toAction(actionDraft, base);
  const byKey = Object.fromEntries(written.column.columnList.map((rule) => [rule.source ?? `target:${rule.target}`, rule]));
  assert.equal(written.batchSize, 250);
  assert.deepEqual(byKey.mas, { source: 'mas', target: 'mas', compare: 'lookup', lookup: { by: 'id', isNameChecked: true } });
  assert.equal(byKey.kind, undefined);
  assert.equal(byKey.web.compare, 'ignore');
  assert.equal(byKey.web.reason, 'gone');
  assert.deepEqual(byKey['target:origin'].stepList, [{ op: 'const', value: 'legacy' }]);
  assert.equal(written.column.from, 'inline');
});

// ---------- the tools

test('a path is shown in the tool it is of; a base resource stays in the tool the reader is in', () => {
  const every = ['migration', 'check', 'sql2fetchxml'];
  assert.equal(tool.toolOfPath('/check/plan/x'), 'check');
  assert.equal(tool.toolOfPath('/check'), 'check');
  assert.equal(tool.toolOfPath('/checkers'), 'migration');
  assert.equal(tool.toolOfPath('/mig-schema/x'), 'migration');
  assert.equal(tool.pathIsBase('/database/x/canvas/y'), true);
  assert.equal(tool.pathIsBase('/check/plan'), false);
  assert.equal(tool.toolShownOf('/database/x', 'check', every), 'check');
  assert.equal(tool.toolShownOf('/database/x', 'migration', every), 'migration');
  // a tool not working on databases does not show them: the first that does takes the path
  assert.equal(tool.toolShownOf('/database/x', 'sql2fetchxml', every), 'migration');
  assert.equal(tool.toolShownOf('/database/x', 'sql2fetchxml', ['check', 'sql2fetchxml']), 'check');
  assert.equal(tool.toolShownOf('/check/exec/x', 'migration', every), 'check');
  // the executable Data Check holds one tool: the databases are shown, a migration schema is not
  assert.equal(tool.pathIsShown('/database/x', ['check']), true);
  assert.equal(tool.pathIsShown('/check/plan', ['check']), true);
  assert.equal(tool.pathIsShown('/mig-schema/x', ['check']), false);
  assert.equal(tool.pathIsShown('/connection/x', ['sql2fetchxml']), false);
});

// ---------- the words

test('every word of the check pages and of the operators has its Japanese', () => {
  const wordList = [
    ...Object.values(data.ACTION_KIND_LABEL), ...Object.values(data.ACTION_KIND_WHAT), ...Object.values(data.COMPARE_LABEL), ...Object.values(data.IDENTIFY_LABEL),
    ...Object.values(data.LOOKUP_BY_LABEL), ...Object.values(data.CHOICE_BY_LABEL), ...Object.values(data.CHOICE_MAP_FROM_LABEL), ...Object.values(data.CHOICE_ON_MISSING_LABEL),
    ...Object.values(data.RULE_FROM_LABEL), ...Object.values(data.OUTCOME_LABEL), ...Object.values(data.OUTCOME_SHORT), ...Object.values(data.OUTCOME_WHAT),
    ...Object.values(data.ACTION_STATE_LABEL), ...data.BATCH_STATE_LIST.map((one) => one.label),
    ...op.ETL_OP_LIST.flatMap((one) => [one.label, one.does, ...(one.paramList ?? []).map((param) => param.label)]),
    ...op.ETL_FILTER_OP_LIST.map((one) => one.label), ...op.ETL_GROUP_LIST.map((one) => one.label), ...op.ETL_TYPE_CLASS_LIST.map((one) => one.label),
    ...Object.values(op.ETL_LOGIC_LABEL), 'and', 'or', 'not ({text})', '{column} {op} {value}', '{column} {op}', 'every row',
    tool.TOOL.check.label, tool.TOOL.check.what,
  ];
  const missing = [...new Set(wordList)].filter((text) => !(text in ja.JA));
  assert.deepEqual(missing, []);
});
