import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// Migration check input (doc/chk_impl_input_ui.md): the modes of the app and the tools of each (tool.js), what
// its pages say of its resources and the adapters between the format's shape of a rule and the one the forms
// of the Migration check speak (view/check-input-data.js), the Japanese of its words
let server, tool, data, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  tool = await server.ssrLoadModule('/src/tool.js');
  data = await server.ssrLoadModule('/src/view/check-input-data.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const word = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (found, key) => param[key] ?? found) : text);

test('a mode is a workspace with the tools working in it: the input tool is of a mode of its own', () => {
  assert.equal(tool.modeOfTool('check-input'), 'input');
  for (const id of ['migration', 'check', 'sql2fetchxml']) assert.equal(tool.modeOfTool(id), 'main');
  // an executable holding tools of both has both modes; one of a single mode has no switch
  assert.deepEqual(tool.modeListOf(['migration', 'check', 'sql2fetchxml', 'check-input']), ['main', 'input']);
  assert.deepEqual(tool.modeListOf(['check-input']), ['input']);
  assert.deepEqual(tool.modeListOf(['sql2fetchxml']), ['main']);
  assert.deepEqual(tool.toolListOfMode(['migration', 'check', 'sql2fetchxml', 'check-input'], 'main'), ['migration', 'check', 'sql2fetchxml']);
  assert.deepEqual(tool.toolListOfMode(['check', 'check-input'], 'input'), ['check-input']);
  assert.equal(tool.MODE.input.workspaceApi, 'check-input/workspace');
});

test('a path under /check-input is of the input tool, never of the migration check whose root it starts with', () => {
  assert.equal(tool.toolOfPath('/check-input'), 'check-input');
  assert.equal(tool.toolOfPath('/check-input/action/a1'), 'check-input');
  assert.equal(tool.toolOfPath('/check/plan/p1'), 'check');
  // a base resource is shown in the tool of the mode the reader is in
  assert.equal(tool.toolShownOf('/database/d1', 'check-input', ['check-input']), 'check-input');
  assert.equal(tool.toolShownOf('/database/d1', 'check', ['migration', 'check', 'sql2fetchxml']), 'check');
  assert.ok(tool.pathIsShown('/check-input/plan', ['check', 'check-input']));
  assert.ok(!tool.pathIsShown('/check-input/plan', ['check']));
});

test('a resource is shown by its name, an action without one by its two tables, else said not named', () => {
  assert.equal(data.inputNameOf({ kind: 'plan', name: 'P' }, word), 'P');
  assert.equal(data.inputNameOf({ kind: 'action', name: '', tableBySide: { source: { logical: 'new_a', name: 'A' }, target: { logical: 'new_b', name: '' } } }, word), 'A → new_b');
  assert.equal(data.inputNameOf({ kind: 'action', name: '', source: { table: { logical: 'new_a' } } }, word), 'new_a → …');
  assert.equal(data.inputNameOf({ kind: 'action', name: '' }, word), 'Not named yet');
  assert.equal(data.inputPath('choice-map', 'm1'), '/check-input/choice-map/m1');
  assert.equal(data.inputSummaryText({ kind: 'action', check: 'row-compare', comparedCount: 6 }, word), 'Row comparison · 6 columns compared');
  assert.equal(data.problemStatusOf({ errorCount: 0, warningCount: 2 }), 'warning');
  assert.equal(data.problemCountText({ errorCount: 1, warningCount: 2 }, word), '1 to put right · 2 to look at');
});

test('a rule goes to the forms of the Migration check and back unchanged', () => {
  const nameOf = (id) => ({ m1: 'Kind' }[id] ?? '');
  const byRef = { source: 'new_kind', target: 'new_kind', compare: 'choice', choice: { by: 'map', map: { ref: 'm1', name: 'Kind' } } };
  assert.deepEqual(data.ruleToTool(byRef).choice.map, { from: 'plan', key: 'm1' });
  assert.deepEqual(data.ruleToFormat(data.ruleToTool(byRef), nameOf), byRef);
  const own = { source: 'new_kind', target: 'new_kind', compare: 'choice', choice: { by: 'map', map: { optionList: [{ source: 1, target: 10 }], onMissing: 'null' } } };
  assert.deepEqual(data.ruleToTool(own).choice.map, { from: 'inline', optionList: [{ source: 1, target: 10 }], onMissing: 'null' });
  assert.deepEqual(data.ruleToFormat(data.ruleToTool(own), nameOf), own);
  // what goes through no mapping is the same in both
  for (const rule of [{ source: 'a', target: 'a', compare: 'same' }, { source: 'a', target: 'a', compare: 'choice', choice: { by: 'label' } }, { source: 'a', compare: 'ignore', reason: 'x' }]) {
    assert.deepEqual(data.ruleToFormat(data.ruleToTool(rule), nameOf), rule);
  }
  assert.equal(data.inputRuleText(byRef, word, nameOf), 'Through an option set mapping: Kind');
  assert.equal(data.inputRuleText(own, word, nameOf), 'Through an option set mapping: its own mapping');
  assert.equal(data.inputIdentifyText({ by: 'key', columnList: [{ source: 'new_code', target: 'new_code' }, { source: 'a', target: 'b' }] }, word), 'Found by key: new_code, a → b');
});

test('the forms of a rule are given an action of the format in the shape they read', () => {
  const action = { source: { table: { logical: 'new_a', columnList: [{ logical: 'new_kind' }] }, choiceList: [{ name: 'new_kind', optionList: [] }] }, target: { table: { logical: 'new_b', columnList: [] } } };
  const read = () => Promise.resolve({ table: {} });
  const { plan, detail } = data.actionDetailOf(action, [{ id: 'm1', name: 'Kind', choiceBySide: { source: 'new_kind', target: 'new_k' } }], read);
  assert.deepEqual(plan.choiceMapList, [{ key: 'm1', name: 'Kind', source: { choice: 'new_kind' }, target: { choice: 'new_k' } }]);
  assert.deepEqual(plan.paramList, []);
  assert.equal(detail.table.source.logical, 'new_a');
  assert.deepEqual(detail.choice.target, []);
  assert.deepEqual(detail.action.target, { param: 'target', table: 'new_b' });
  assert.equal(detail.recordTableRead, read);
});

test('what a resource lacks is worded by its code, in the language shown; a code the app has no words for by its message', () => {
  assert.equal(data.problemText({ code: 'table-none', side: 'target', message: 'x' }, word), 'The target table is not chosen yet.');
  assert.equal(data.problemText({ code: 'rule-column-missing', side: 'source', column: 'new_a', message: 'x' }, word), 'A rule names new_a, which the source table does not have.');
  assert.equal(data.problemText({ code: 'reference-missing', kind: 'action', name: 'Members', message: 'x' }, word), 'The action Members is not here: it is left out.');
  assert.equal(data.problemText({ code: 'action-problem', name: '', count: 2, message: 'x' }, word), 'The action Not named yet is not complete: 2 to put right.');
  assert.equal(data.problemText({ code: 'something-new', message: 'said by the backend' }, word), 'said by the backend');
  assert.deepEqual(data.problemListOfPart([{ code: 'table-none' }, { code: 'rule-none' }, { code: 'key-none' }], 'rule').map((one) => one.code), ['rule-none']);
  // every word a problem may say has its Japanese
  const said = [];
  for (const code of ['table-none', 'column-none', 'filter-column-none', 'filter-column-missing', 'key-column-none', 'key-column-missing', 'rule-column-missing']) {
    for (const side of ['source', 'target']) said.push(data.problemText({ code, side, column: '{column}', message: '' }, (text) => text));
  }
  for (const code of ['key-none', 'rule-twice', 'rule-target-none', 'rule-lookup-type', 'rule-record-none', 'rule-record-open', 'rule-choice-type', 'rule-map-empty', 'rule-none', 'action-none', 'action-problem', 'item-none', 'pair-none', 'pair-twice']) {
    said.push(data.problemText({ code, message: '' }, (text) => text));
  }
  for (const kind of ['action', 'scope', 'choice-map']) said.push(data.problemText({ code: 'reference-missing', kind, message: '' }, (text) => text));
  assert.deepEqual(said.filter((text) => !text || ja.JA[text] === undefined), []);
});

test('the words of the input tool and of the modes have their Japanese', () => {
  const textList = [...Object.values(data.INPUT_KIND_LABEL), ...Object.values(data.INPUT_KIND_LABEL_MANY), ...Object.values(data.INPUT_KIND_WHAT), ...Object.values(data.INPUT_KIND_EMPTY), ...Object.values(data.INPUT_NEW_LABEL),
    ...Object.values(data.CHECK_LABEL), ...Object.values(data.CHECK_WHAT), ...Object.values(data.SCOPE_TYPE_LABEL), ...Object.values(data.SIDE_LABEL), ...data.PLAN_OPTION_LIST.flatMap(([, label, what]) => [label, what]),
    ...Object.values(data.PACK_STATE_LABEL), ...Object.values(data.PACK_IMPORTED_LABEL), ...data.CONFLICT_CHOICE_LIST.flatMap((one) => [one.label, one.description]),
    ...Object.values(tool.MODE).flatMap((one) => [one.label, one.what]), tool.TOOL['check-input'].label, tool.TOOL['check-input'].what];
  assert.deepEqual(textList.filter((text) => ja.JA[text] === undefined), []);
  // what the backend words with a number (the graph of the tool, what a resource holds in short)
  const patternHit = (text) => ja.JA_PATTERN_LIST.some(([pattern]) => pattern.test(text));
  for (const text of ['3 scopes', '1 mapping', '2 pairs', '7 tables', '1 option set', 'row comparison · 6 columns compared', 'row count', '4 actions', '1 plan']) assert.ok(patternHit(text), text);
  for (const text of ['Migration check input', 'Check actions', 'Not named yet', 'runs', 'narrowed by', 'through']) assert.ok(ja.JA[text] !== undefined, text);
});

// ---------- everything the tool holds as entries (view/check-input-entry.js)

test('an entry is named by its type, kind and id, and a pack is drawn as a tree of its kinds in its own order', async () => {
  globalThis.window = { localStorage: { getItem: () => null, setItem: () => {} }, location: { search: '', hash: '' }, addEventListener: () => {} };
  const entry = await server.ssrLoadModule('/src/view/check-input-entry.js');
  assert.equal(entry.entryIdOf('resource', 'scope', 'db1.scope.s1'), 'resource:scope:db1.scope.s1');
  assert.deepEqual(entry.entryRefOf('plugin:query.query:q1'), { type: 'plugin', kind: 'query.query', id: 'q1' });
  assert.deepEqual(entry.entryRefOf(entry.entryIdOf('input', 'choice-map', 'm1')), { type: 'input', kind: 'choice-map', id: 'm1' });
  const tree = entry.packTreeOf([
    { id: 'resource:database:d1', type: 'resource', kind: 'database', key: 'd1', name: 'Legacy' },
    { id: 'input:versioned-plan:p1', type: 'input', kind: 'versioned-plan', key: 'p1', name: 'Plan' },
    { id: 'resource:database:d2', type: 'resource', kind: 'database', key: 'd2', name: 'Cloud' },
    { id: 'input:action:a1', type: 'input', kind: 'action', key: 'a1', name: 'a1', isUnnamed: true },
    { id: 'plugin:query.query:q1', type: 'plugin', kind: 'query.query', key: 'q1', name: 'Members', kindLabel: 'Query' },
  ], word);
  assert.deepEqual(tree.filter((one) => one.isFolder).map((one) => one.name), ['Databases', 'Migration check plans', 'Check actions', 'Query']);
  assert.deepEqual(tree.filter((one) => one.parentId === 'kind:resource:database').map((one) => one.key), ['d1', 'd2']);
  assert.equal(tree.find((one) => one.id === 'input:action:a1').name, '');
  assert.equal(entry.entryNameOf(tree.find((one) => one.id === 'input:action:a1'), word), 'Not named yet');
  assert.equal(tree.find((one) => one.id === 'plugin:query.query:q1').nodeKind, 'plugin.query.query');
  // what the things chosen name that is not chosen, each once; what is not here is not said here
  const itemById = new Map([
    ['input:plan:p1', { id: 'input:plan:p1', name: 'Plan', namedList: ['input:action:a1', 'input:scope:s1'] }],
    ['input:action:a1', { id: 'input:action:a1', name: 'Members', namedList: [] }],
    ['input:scope:s1', { id: 'input:scope:s1', name: 'Masters', namedList: [] }],
    ['plugin:query.query:q1', { id: 'plugin:query.query:q1', name: 'Ask', needList: ['resource:database:d1', 'resource:database:gone'] }],
    ['resource:database:d1', { id: 'resource:database:d1', name: 'Legacy' }],
  ]);
  const missing = entry.needMissingOf(itemById, [{ id: 'input:plan:p1' }, { id: 'input:action:a1' }, { id: 'plugin:query.query:q1', name: 'Ask (sent)' }]);
  assert.deepEqual(missing, [{ id: 'input:scope:s1', name: 'Masters', byName: 'Plan' }, { id: 'resource:database:d1', name: 'Legacy', byName: 'Ask (sent)' }]);
  // what is made at once, and what through the form of its kind
  assert.equal(entry.entryIsMadeAtOnce({ make: { type: 'input', kind: 'plan' } }), true);
  assert.equal(entry.entryIsMadeAtOnce({ make: { type: 'input', kind: 'scope' } }), false);
  assert.equal(entry.entryIsMadeAtOnce({ make: { type: 'plugin', kind: 'query.query' } }), true);
  assert.equal(entry.entryMakeDialogOf({ make: { type: 'resource', kind: 'connection' } }), 'connection-create');
  delete globalThis.window;
});
