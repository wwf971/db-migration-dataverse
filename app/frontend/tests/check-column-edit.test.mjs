import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';
import { stringify } from 'yaml';

// The scene of a column compared, edited where it is drawn (graph/check-column-scene.js, graph/check-column-edit.js,
// doc/chk_impl_ui.md#a-column-compared): the rule its label of the way holds, drawn again at every change; what a
// card stands for; the steps added, moved and removed; what a right-click offers there; what Save writes
let server, scene, edit, scenes, target, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  scene = await server.ssrLoadModule('/src/graph/check-column-scene.js');
  edit = await server.ssrLoadModule('/src/graph/check-column-edit.js');
  scenes = await server.ssrLoadModule('/src/graph/check-plan-scenes.js');
  target = await server.ssrLoadModule('@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramCreateTarget.js');
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const column = (logical, type = 'String', more = {}) => ({ logical, name: logical.toUpperCase(), type, ...more });
function planOf() {
  return {
    id: 'p1', name: 'P', isRunnable: true, option: { batchSize: 100 },
    paramList: [{ id: 'source', type: 'database', name: 'Legacy', database: 'd1' }, { id: 'target', type: 'database', name: 'Cloud', database: 'd2' }, { id: 'mig', type: 'mig-plan', name: 'Migration', plan: 'm1' }],
    tableByParam: {
      source: { m: { logical: 'm', name: 'Member', columnList: [column('mid', 'Uniqueidentifier', { isPrimaryId: true }), column('town'), column('kind', 'Picklist', { choice: 'kind' }), column('mas', 'Lookup', { targetList: ['region'] }), column('born', 'DateTime')] },
        region: { logical: 'region', name: 'Region', columnList: [column('name'), column('code')] } },
      target: { m2: { logical: 'm2', name: 'Member 2', columnList: [column('m2id', 'Uniqueidentifier', { isPrimaryId: true }), column('town'), column('kind2', 'Picklist', { choice: 'kind2' }), column('mas', 'Lookup', { targetList: ['region'] }), column('born', 'DateTime'), column('origin')] },
        region: { logical: 'region', name: 'Region', columnList: [column('name'), column('code', 'Integer')] } },
    },
    choiceByParam: {
      source: { kind: { name: 'kind', optionList: [{ value: 1, label: 'One' }, { value: 2, label: 'Two' }] } },
      target: { kind2: { name: 'kind2', optionList: [{ value: 10, label: 'One' }] } },
    },
    choiceMapList: [{ key: 'kind', name: 'Kind', source: { param: 'source', choice: 'kind' }, target: { param: 'target', choice: 'kind2' }, optionList: [{ source: 1, target: 10 }], onMissing: 'null' }],
    actionList: [
      { id: 'a1', kind: 'row-compare', name: 'Member', source: { param: 'source', table: 'm' }, target: { param: 'target', table: 'm2' }, problemList: [{ level: 'warning', where: 'Member · town', message: 'town is long' }],
        column: { from: 'inline', columnList: [{ source: 'town', target: 'town', compare: 'same' }, { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'plan', key: 'kind' } } }, { target: 'origin', compare: 'pipeline', stepList: [{ op: 'const', value: 'legacy' }] }] },
        resolved: { name: 'Member', identify: { by: 'guid' }, columnList: [
          { source: 'town', target: 'town', compare: 'same', kind: 'String' },
          { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', name: 'Kind' }, stepList: [{ op: 'map', name: 'Kind', map: { 1: 10 }, onMissing: 'null' }] },
          { target: 'origin', compare: 'pipeline', stepList: [{ op: 'const', value: 'legacy' }] }] } },
      { id: 'a2', kind: 'row-compare', name: 'From a map', source: { param: 'source', table: 'm' }, target: { param: 'target', table: 'm2' }, problemList: [],
        column: { from: 'table-map', param: 'mig', map: 'member' },
        resolved: { ruleList: [{ source: 'town', target: 'town', compare: 'same' }], columnList: [{ source: 'town', target: 'town', compare: 'same', kind: 'String' }] } },
    ],
  };
}

// a draft as the editor holds it: the scene's diagram, changed through nodeDataSet (the scope says the rule of
// the label of the way), each change followed by the scene's react, one step of a history
function editorOf(plan, action, segment, { word = (text) => text } = {}) {
  const built = scene.columnSceneBuild(plan, action, segment, { word });
  const store = {
    value: built.diagram, historyList: [], isDirty: false, create: null, display: {},
    nodeGet: (id) => store.value.nodes.find((node) => node.id === id),
    nodeDataSet: (nodeId, keyPath, value) => {
      if (!(nodeId === scene.COLUMN_WAY_ID && keyPath[0] === 'rule')) return false;
      const before = store.value;
      const next = { ...before, nodes: before.nodes.map((node) => (node.id === nodeId ? { ...node, data: { ...node.data, rule: value } } : node)) };
      store.value = scene.columnDraftReact(next, before, { plan, action, segment, word }) ?? next;
      store.historyList.push(before);
      store.isDirty = true;
      return true;
    },
  };
  const editor = { store, selected: null, isCancelled: false, change: (fn) => fn(), select: (id) => { editor.selected = id; }, editCancel: () => { editor.isCancelled = true; } };
  return { editor, built };
}
const ruleOf = (editor) => scene.columnRuleOfDraft(editor.store.value);
const idsOf = (diagram) => diagram.nodes.map((node) => node.id);

test('a card of the scene says what it stands for, and the fields its card shows', () => {
  const pipeline = { source: 'town', target: 'town', compare: 'pipeline', stepList: [{ op: 'trim' }], targetStepList: [{ op: 'lower' }] };
  assert.deepEqual(edit.columnPartOf(pipeline, 'way'), { kind: 'way' });
  assert.deepEqual(edit.columnPartOf(pipeline, 'source:column'), { kind: 'column', side: 'source' });
  assert.deepEqual(edit.columnPartOf(pipeline, 'target:step:0'), { kind: 'step', side: 'target', index: 0 });
  assert.deepEqual(edit.columnPartOf(pipeline, 'logic:n0'), { kind: 'way' });
  assert.deepEqual(edit.columnPartOf(pipeline, 'logic:result'), { kind: 'way' });
  assert.equal(edit.columnPartOf(pipeline, 'note:0'), null, 'a note is no part');
  // an option set: its steps are the mapping or the labels
  const choice = { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'plan', key: 'kind' } } };
  assert.deepEqual(edit.columnPartOf(choice, 'source:step:0'), { kind: 'choice', side: 'source' });
  assert.deepEqual(edit.columnPartOf(choice, 'source:missing'), { kind: 'choice', side: 'source' });
  // a lookup by its records: its records and its expression
  const record = { source: 'mas', target: 'mas', compare: 'lookup', lookup: { by: 'record', match: { op: 'and', itemList: [{ source: 'name', target: 'name' }] } } };
  assert.deepEqual(edit.columnPartOf(record, 'logic:n1'), { kind: 'record' });
  assert.deepEqual(edit.columnPartOf(record, 'source:record'), { kind: 'record', side: 'source' });
  assert.deepEqual(edit.columnPartOf(record, 'logic:result'), { kind: 'way' });
  assert.deepEqual(edit.columnPartOf({ source: 'town', compare: 'ignore' }, 'abandon'), { kind: 'reason' });
  assert.equal(edit.columnPartOf(null, 'way'), null);
  // the fields each card shows of the form of a rule
  assert.ok(edit.columnPartFieldListOf({ kind: 'way' }).includes('lookup') && !edit.columnPartFieldListOf({ kind: 'way' }).includes('diagram'));
  assert.deepEqual(edit.columnPartFieldListOf({ kind: 'step', side: 'target', index: 0 }), ['targetSteps']);
  assert.deepEqual(edit.columnPartFieldListOf({ kind: 'column', side: 'target' }), ['target', 'targetSteps']);
  assert.deepEqual(edit.columnPartFieldListOf({ kind: 'record' }), ['lookup']);
  assert.equal(edit.columnPartFieldListOf({ kind: 'nope' }), null);
});

test('steps of a side added, moved and removed: the same value with steps is a pipeline, a pipeline with none the same value again', () => {
  const same = { source: 'town', target: 'town', compare: 'same', note: 'kept' };
  const one = edit.ruleStepAdd(same, 'source', null, { op: 'trim' });
  assert.deepEqual(one, { source: 'town', target: 'town', compare: 'pipeline', note: 'kept', stepList: [{ op: 'trim' }] });
  const two = edit.ruleStepAdd(one, 'source', 0, { op: 'half-width' });
  assert.deepEqual(two.stepList.map((step) => step.op), ['half-width', 'trim']);
  const both = edit.ruleStepAdd(two, 'target', undefined, { op: 'lower' });
  assert.deepEqual(both.targetStepList, [{ op: 'lower' }]);
  assert.deepEqual(edit.ruleStepMove(two, 'source', 0, 1).stepList.map((step) => step.op), ['trim', 'half-width']);
  assert.equal(edit.ruleStepMove(two, 'source', 0, -1), two, 'nothing before the first');
  assert.equal(edit.ruleStepMoveWhy(two, 'source', 0, -1), 'It is the first step already.');
  assert.equal(edit.ruleStepMoveWhy(two, 'source', 1, 1), 'It is the last step already.');
  assert.equal(edit.ruleStepMoveWhy(two, 'source', 0, 1), '');
  // the last step taken away: the same value, the note kept
  assert.deepEqual(edit.ruleStepRemove(one, 'source', 0), same);
  assert.deepEqual(edit.ruleStepRemove(both, 'source', 0).stepList, [{ op: 'trim' }]);
  // a constant keeps being a pipeline whatever its steps
  const constant = { target: 'origin', compare: 'pipeline', stepList: [{ op: 'const', value: 'x' }] };
  assert.equal(edit.ruleStepAdd(constant, 'source', null, { op: 'trim' }).compare, 'pipeline');
  // which values may go through steps at all, and why not
  assert.equal(edit.ruleStepWhy(same, 'source'), '');
  assert.equal(edit.ruleStepWhy(constant, 'source'), '');
  assert.match(edit.ruleStepWhy({ source: 'mas', compare: 'lookup' }, 'source'), /A lookup is held together by what it refers to/);
  assert.match(edit.ruleStepWhy({ source: 'kind', compare: 'choice' }, 'target'), /An option set goes through a mapping/);
  assert.match(edit.ruleStepWhy({ source: 'town', compare: 'ignore' }, 'source'), /not compared/);
  assert.match(edit.ruleStepWhy({ source: 'town', compare: 'same' }, 'target'), /column of the target first/);
  // the type class a step works on: its column's, then what the steps before make of it
  const plan = planOf();
  assert.equal(edit.stepTypeClassAt(plan, plan.actionList[0], { source: 'born', stepList: [] }, 'source', 0), 'time');
  assert.equal(edit.stepTypeClassAt(plan, plan.actionList[0], { source: 'born', stepList: [{ op: 'date-only' }] }, 'source', 1), 'text');
});

test('the rule a draft says is drawn as what it compiles into: what the plan compiled while it says the same', () => {
  const plan = planOf();
  const action = plan.actionList[0];
  const found = scene.columnRuleOf(action, 'kind');
  assert.equal(scene.ruleDrawnOf(plan, action, found.written, found), found.compiled, 'as written: as compiled');
  assert.equal(scene.ruleDrawnOf(plan, action, { ...found.written }, found), found.compiled, 'whatever the order of its keys');
  // through a mapping of the plan, of its own, of a migration plan (its pairs not known here)
  const byPlan = scene.ruleDrawnOf(plan, action, { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'plan', key: 'kind' } }, note: 'n' });
  assert.deepEqual(byPlan.stepList, [{ op: 'map', name: 'Kind', map: { 1: 10 }, onMissing: 'null' }]);
  const own = scene.ruleDrawnOf(plan, action, { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'inline', optionList: [{ source: 2, target: 10 }], onMissing: 'keep' } } });
  assert.deepEqual([own.choice.name, own.stepList[0].map, own.stepList[0].onMissing], ['its own map', { 2: 10 }, 'keep']);
  const ofMig = scene.ruleDrawnOf(plan, action, { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'mig-plan', param: 'mig', key: 'k' } } });
  assert.deepEqual(ofMig.stepList, [{ op: 'map', name: 'k' }]);
  // by labels: a map of each side from value to label
  const label = scene.ruleDrawnOf(plan, action, { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'label' } });
  assert.deepEqual([label.stepList[0].map, label.targetStepList[0].map], [{ 1: 'One', 2: 'Two' }, { 10: 'One' }]);
  // a lookup by its records: the table of each side, each pair with the type of its column
  const record = scene.ruleDrawnOf(plan, action, { source: 'mas', target: 'mas', compare: 'lookup', lookup: { by: 'record', match: { op: 'and', itemList: [{ source: 'code', target: 'code' }] } } });
  assert.deepEqual([record.lookup.sourceTable.name, record.lookup.match.itemList[0].kind], ['Region', 'Integer']);
  // not compared, a pipeline ending on 廃棄
  assert.equal(scene.ruleDrawnOf(plan, action, { source: 'town', compare: 'ignore', reason: 'r' }).judge, 'ignore');
  assert.equal(scene.ruleDrawnOf(plan, action, { source: 'town', target: 'town', compare: 'pipeline', stepList: [{ op: 'abandon' }] }).judge, 'ignore');
});

test('a change of the rule of the draft draws the scene again from it; a line moved by hand is put back; nothing else changes it', () => {
  const plan = planOf();
  const action = plan.actionList[0];
  const { editor, built } = editorOf(plan, action, 'town');
  assert.deepEqual(scene.columnRuleOfDraft(built.diagram), { source: 'town', target: 'town', compare: 'same' });
  // the title of the scene, a node the editor puts there, stays
  editor.store.value = { ...editor.store.value, nodes: [{ id: 'scene-title', renderer: { type: 'scene-title' }, data: { text: 'TOWN' } }, ...editor.store.value.nodes] };
  editor.store.nodeDataSet(scene.COLUMN_WAY_ID, ['rule'], edit.ruleStepAdd(ruleOf(editor), 'source', null, { op: 'trim' }));
  const drawn = editor.store.value;
  assert.ok(idsOf(drawn).includes('source:step:0') && idsOf(drawn).includes('scene-title'));
  assert.ok(drawn.connections.some((line) => line.id === 'source:column>source:step:0'));
  assert.match(drawn.nodes.find((node) => node.id === 'way').data.title, /How it is compared: /);
  assert.ok(!drawn.nodes.some((node) => node.data?.text === 'town is long'), 'what the plan says of the rule as written is not said of a draft saying otherwise');
  assert.ok(drawn.nodes.every((node) => node.id === 'scene-title' || node.isPositionLocked));
  // nothing changed: nothing follows
  assert.equal(scene.columnDraftReact(drawn, drawn, { plan, action, segment: 'town' }), undefined);
  // a line taken away by hand: drawn again
  const cut = { ...drawn, connections: drawn.connections.slice(1) };
  const back = scene.columnDraftReact(cut, drawn, { plan, action, segment: 'town' });
  assert.equal(back.connections.length, drawn.connections.length);
  // back to the rule as written: the scene as the plan compiled it
  editor.store.nodeDataSet(scene.COLUMN_WAY_ID, ['rule'], edit.ruleStepRemove(ruleOf(editor), 'source', 0));
  assert.deepEqual(idsOf(editor.store.value).filter((id) => id !== 'scene-title'), idsOf(built.diagram));
});

test('Save writes the action with the rule as the draft says it: in its place, added, taken away; what it lacks keeps it', () => {
  const plan = planOf();
  const action = plan.actionList[0];
  const written = edit.columnDraftRead(action, 'town', { source: 'town', target: 'town', compare: 'pipeline', stepList: [{ op: 'trim' }] });
  assert.equal(written.id, undefined, 'what only the plan says of it is not written');
  assert.equal(written.resolved, undefined);
  assert.deepEqual(written.column.columnList.map((rule) => rule.compare), ['pipeline', 'choice', 'pipeline']);
  assert.deepEqual(edit.columnDraftRead(action, 'born', { source: 'born', target: 'born', compare: 'same' }).column.columnList.length, 4, 'a column with no rule yet: added');
  assert.deepEqual(edit.columnDraftRead(action, 'target:origin', { target: 'origin', compare: 'pipeline', stepList: [{ op: 'const', value: 'new' }] }).column.columnList[2].stepList[0].value, 'new');
  assert.deepEqual(edit.columnRuleRemoved(action, 'kind').column.columnList.map(scene.columnSegmentOf), ['town', 'target:origin']);
  // what keeps a rule from being written
  assert.equal(edit.columnRuleProblem({ source: 'town' }), 'Choose how the column is compared.');
  assert.equal(edit.columnRuleProblem({ source: 'town', compare: 'same' }), 'Choose the column of the target.');
  assert.equal(edit.columnRuleProblem({ source: 'town', compare: 'ignore' }), '', 'a column not compared names no target');
  assert.equal(edit.columnRuleProblem({ source: 'town', target: 'town', compare: 'pipeline', stepList: [{ op: 'truncate' }] }), 'A step lacks a value.');
  assert.equal(edit.columnRuleProblem({ target: 'origin', compare: 'pipeline', stepList: [{ op: 'trim' }] }), 'A constant starts with its value: a step Constant.');
  assert.equal(edit.columnRuleProblem({ source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map' } }), 'Choose the option set mapping.');
  assert.equal(edit.columnRuleProblem({ source: 'mas', target: 'mas', compare: 'lookup', lookup: { by: 'record', match: { op: 'and', itemList: [{ source: 'name', target: '' }] } } }), 'Name both columns of every pair of the records referred to.');
});

test('a mapping of a migration plan taken in is imported into the plan when saved, the rule going through its copy', async () => {
  const callList = [];
  const call = async (name, param) => { callList.push([name, param]); return { choiceMap: { key: 'copy' } }; };
  const rule = { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'mig-plan', param: 'mig', key: 'k', importAs: ' Kinds ' } } };
  assert.deepEqual(await edit.columnRuleImport(rule, { planId: 'p1', call }), { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'plan', key: 'copy' } } });
  assert.deepEqual(callList, [['check/plan/choice/import', { id: 'p1', param: 'mig', key: 'k', name: 'Kinds' }]]);
  // one followed where it is: nothing imported
  const kept = { ...rule, choice: { by: 'map', map: { from: 'mig-plan', param: 'mig', key: 'k' } } };
  assert.equal(await edit.columnRuleImport(kept, { planId: 'p1', call }), kept);
  assert.equal(callList.length, 1);
});

test('a right-click on a card offers what is done with it, greyed with why where it cannot; on the empty space what is done in the column', () => {
  const plan = planOf();
  const action = plan.actionList[0];
  const log = [];
  const act = { call: async () => ({ choiceMapList: [{ key: 'k', name: 'Kinds', source: 'kind', target: 'kind2' }] }), dialogOpen: (name, param) => log.push(['dialog', name, param]), sceneGo: async (path) => { log.push(['scene', path]); } };
  const list = edit.columnCommandListOf({ plan, action, segment: 'town', act, actionPath: '/plan/actions/a1' });
  const { editor } = editorOf(plan, action, 'town');
  const offered = (asked) => target.createActionListForTarget(list, asked, editor);
  // the empty space: a step of either value, a mapping imported (greyed: no option set column), the rule removed
  const canvas = offered({ kind: 'canvas' });
  assert.deepEqual(canvas.map((one) => one.id), ['step-add-source', 'step-add-target', 'comparison-add-and', 'comparison-add-or', 'map-import', 'rule-remove']);
  assert.match(canvas.find((one) => one.id === 'map-import').reason, /Not an option set column/);
  assert.deepEqual(target.createActionListMadeFor(list, { kind: 'canvas' }, editor).map((one) => one.id), ['step-add-source', 'step-add-target', 'comparison-add-and', 'comparison-add-or', 'map-import', 'rule-remove'], 'each opens the menu of a right-click there');
  // a step added from there: the operator chosen, the step drawn, its card opened
  const state = canvas[0].start({ editor });
  assert.equal(state.id, 'op');
  const opList = state.search('trim').entryList;
  assert.equal(opList[0].id, 'trim');
  state.choose({ id: 'trim' }, { editor });
  assert.deepEqual(ruleOf(editor).stepList, [{ op: 'trim' }]);
  assert.equal(editor.selected, 'source:step:0');
  // a card: a column, a step, the leaf
  assert.deepEqual(offered({ kind: 'node', nodeId: 'source:column' }).map((one) => one.id), ['column-step']);
  assert.deepEqual(offered({ kind: 'node', nodeId: 'logic:n0' }).map((one) => one.id), [], 'the leaf: changed in its card');
  const stepList = offered({ kind: 'node', nodeId: 'source:step:0' });
  assert.deepEqual(stepList.map((one) => one.id), ['step-earlier', 'step-later', 'step-before', 'step-after', 'step-remove']);
  assert.deepEqual(stepList.filter((one) => one.isDisabled).map((one) => [one.id, one.reason]), [['step-earlier', 'It is the first step already.'], ['step-later', 'It is the last step already.']]);
  // a step before it, then moved and removed, each one step of the history
  editor.store.create = { target: { kind: 'node', nodeId: 'source:step:0' } };
  offered({ kind: 'node', nodeId: 'source:step:0' }).find((one) => one.id === 'step-before').start({ editor }).choose({ id: 'half-width' }, { editor });
  assert.deepEqual(ruleOf(editor).stepList.map((step) => step.op), ['half-width', 'trim']);
  editor.store.create = { target: { kind: 'node', nodeId: 'source:step:1' } };
  offered({ kind: 'node', nodeId: 'source:step:1' }).find((one) => one.id === 'step-earlier').start({ editor });
  assert.deepEqual(ruleOf(editor).stepList.map((step) => step.op), ['trim', 'half-width']);
  editor.store.create = { target: { kind: 'node', nodeId: 'source:step:0' } };
  offered({ kind: 'node', nodeId: 'source:step:0' }).find((one) => one.id === 'step-remove').start({ editor });
  assert.deepEqual(ruleOf(editor).stepList.map((step) => step.op), ['half-width']);
  assert.equal(editor.store.historyList.length, 4);
  // the rule removed: asked in the app's dialog first, worded by the case; once removed, the edit left and the action shown
  canvas.find((one) => one.id === 'rule-remove').start({ editor });
  const [, dialogName, param] = log[0];
  assert.deepEqual([dialogName, param.action, param.segment, param.isDirty], ['check-plan-rule-remove', 'a1', 'town', true]);
  return param.onRemoved().then(() => {
    assert.equal(editor.isCancelled, true);
    assert.deepEqual(log[1], ['scene', '/plan/actions/a1']);
  });
});

test('an option set column: a mapping of the migration plan imported from the menu, kept in the draft until saved', async () => {
  const plan = planOf();
  const action = plan.actionList[0];
  const act = { call: async () => ({ choiceMapList: [{ key: 'k', name: 'Kinds', source: 'kind', target: 'kind2' }] }), dialogOpen: () => {}, sceneGo: async () => {} };
  const list = edit.columnCommandListOf({ plan, action, segment: 'kind', act, actionPath: '/plan/actions/a1' });
  const { editor } = editorOf(plan, action, 'kind');
  const entry = target.createActionListForTarget(list, { kind: 'node', nodeId: 'source:step:0' }, editor).find((one) => one.id === 'map-import');
  assert.ok(entry && !entry.isDisabled, 'on the card of the mapping');
  // one migration plan: its mappings at once
  const mappingState = entry.start({ editor });
  const found = await mappingState.search('');
  assert.deepEqual(found.entryList.map((one) => one.id), ['k']);
  const aliasState = mappingState.choose(found.entryList[0]);
  aliasState.choose({ id: 'alias' }, { editor }).choose({ text: 'Kinds of the plan' });
  assert.deepEqual(ruleOf(editor).choice, { by: 'map', map: { from: 'mig-plan', param: 'mig', key: 'k', importAs: 'Kinds of the plan' } });
  // the scene says its pairs are drawn once it is the plan's
  assert.ok(editor.store.value.nodes.some((node) => /copied into the plan when this is saved/.test(node.data?.text ?? '')));
  assert.ok(!editor.store.value.nodes.some((node) => node.id === 'source:missing'), 'what it lacks is not known yet');
});

test('the scene of a column is edited where it is drawn: its draft, its cards, its words, what Save writes', async () => {
  const plan = planOf();
  const callList = [];
  const act = {
    call: async (name, param) => { callList.push([name, param]); return name === 'check/plan/action/inline' ? { action: { ...plan.actionList[1], column: { from: 'inline', columnList: [{ source: 'town', target: 'town', compare: 'same' }] } } } : {}; },
    run: async (key, work) => work(), reload: async () => { callList.push(['reload']); }, sceneGo: async () => {}, go: () => {}, dialogOpen: () => {}, execNew: () => {}, listOf: () => [],
    columnCard: ({ nodeId, part }) => `card ${nodeId} ${part.kind}`,
  };
  const provider = scenes.checkPlanProviderBuild(plan, { act });
  const town = provider.sceneGet('/plan/actions/a1/town');
  const sceneEdit = town.edit;
  assert.ok(sceneEdit.isStructureFixed && sceneEdit.source === town.diagram, 'the draft is the scene as drawn');
  assert.equal(sceneEdit.nodeDataIsEditable({ id: 'way' }, ['rule']), true);
  assert.equal(sceneEdit.nodeDataIsEditable({ id: 'way' }, ['title']), false);
  assert.equal(sceneEdit.nodeDataIsEditable({ id: 'source:column' }, ['rule']), false);
  // a card: the page draws the fields of what it stands for
  const { editor } = editorOf(plan, plan.actionList[0], 'town');
  const card = sceneEdit.nodeCardGet({ id: 'logic:n0', data: {} }, editor);
  assert.deepEqual([card.title, card.kindLabel, card.render()], ['How it is compared', 'TOWN', 'card logic:n0 way']);
  assert.equal(sceneEdit.nodeCardGet({ id: 'note:0', data: {} }, editor), null);
  assert.equal(sceneEdit.lineCardGet({ id: 'x' }, editor).render(), 'card way way', 'a line: the way of comparing');
  assert.deepEqual(sceneEdit.createWordsGet({ kind: 'canvas' }, editor), { heading: 'In this column', placeholder: 'What to do' });
  assert.equal(sceneEdit.connectEmpty({}), true, 'a line let go makes nothing');
  // Save: the action with the rule as drafted, into the plan's changes not saved
  const yaml = { stringify };
  const draftOf = (rule) => yaml.stringify({ ...town.diagram, nodes: town.diagram.nodes.map((node) => (node.id === 'way' ? { ...node, data: { ...node.data, rule } } : node)) });
  await sceneEdit.save(draftOf({ source: 'town', target: 'town', compare: 'pipeline', stepList: [{ op: 'trim' }] }));
  const [name, param] = callList[0];
  assert.equal(name, 'check/plan/action/set');
  assert.deepEqual(param.data.column.columnList[0], { source: 'town', target: 'town', compare: 'pipeline', stepList: [{ op: 'trim' }] });
  assert.deepEqual(callList[1], ['reload']);
  // the rule as written again: nothing written
  callList.length = 0;
  await sceneEdit.save(draftOf({ source: 'town', target: 'town', compare: 'same' }));
  assert.deepEqual(callList, [['reload']]);
  // what it lacks: said, nothing written
  callList.length = 0;
  await assert.rejects(sceneEdit.save(draftOf({ source: 'town', compare: 'same' })), /Choose the column of the target/);
  assert.deepEqual(callList, []);
  // rules of a table map: written into the action first
  const fromMap = provider.sceneGet('/plan/actions/a2/town').edit;
  await fromMap.save(yaml.stringify({ ...provider.sceneGet('/plan/actions/a2/town').diagram, nodes: provider.sceneGet('/plan/actions/a2/town').diagram.nodes.map((node) => (node.id === 'way' ? { ...node, data: { ...node.data, rule: { source: 'town', target: 'town', compare: 'ignore', reason: 'later' } } } : node)) }));
  assert.deepEqual(callList.map((one) => one[0]), ['check/plan/action/inline', 'check/plan/action/set', 'reload']);
  assert.deepEqual(callList[1][1].data.column, { from: 'inline', columnList: [{ source: 'town', target: 'town', compare: 'ignore', reason: 'later' }] });
  // no page to draw a card: read only
  assert.equal(scenes.checkPlanProviderBuild(plan, { act: { ...act, columnCard: undefined } }).sceneGet('/plan/actions/a1/town').edit, undefined);
});

test('every word of the edit of the scene of a column has its Japanese', async () => {
  const plan = planOf();
  const said = new Set();
  const word = (text, param) => { said.add(text); return param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text; };
  const act = { call: async () => ({}), dialogOpen: () => {}, sceneGo: async () => {}, columnCard: () => null };
  for (const segment of ['town', 'kind', 'target:origin']) {
    const { editor } = editorOf(plan, plan.actionList[0], segment, { word });
    const list = edit.columnCommandListOf({ plan, action: plan.actionList[0], segment, word, act, actionPath: '/plan/actions/a1' });
    for (const asked of [{ kind: 'canvas' }, { kind: 'node', nodeId: 'source:column' }, { kind: 'node', nodeId: 'source:step:0' }]) {
      target.createActionListForTarget(list, asked, editor);
      edit.columnPanelWordsOf(asked, editor, { plan, action: plan.actionList[0], word });
    }
    canvasStates(list, editor);
  }
  for (const rule of [{ source: 'mas', compare: 'lookup' }, { source: 'kind', compare: 'choice' }, { source: 'town', compare: 'ignore' }, { source: 'town', compare: 'same' }]) edit.ruleStepWhy(rule, 'target', word);
  edit.ruleStepMoveWhy({ stepList: [{}] }, 'source', 0, -1, word);
  edit.ruleStepMoveWhy({ stepList: [{}] }, 'source', 0, 1, word);
  for (const rule of [{}, { compare: 'same' }, { target: 'x', compare: 'pipeline', stepList: [{ op: 'truncate' }], source: 'a' }, { target: 'x', compare: 'pipeline' }, { source: 'a', target: 'b', compare: 'choice', choice: { by: 'map' } }, { source: 'a', target: 'b', compare: 'lookup', lookup: { by: 'record' } }]) said.add(edit.columnRuleProblem(rule));
  const provider = scenes.checkPlanProviderBuild(plan, { word, act: { ...act, run: async () => {}, reload: async () => {}, go: () => {}, execNew: () => {}, listOf: () => [] } });
  provider.commandListGet('/plan/actions/a1/town', { kind: 'canvas' });
  provider.sceneGet('/plan/actions/a1/town');
  scene.columnSceneBuild(plan, plan.actionList[0], 'kind', { word, rule: { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'mig-plan', param: 'mig', key: 'k', importAs: '' } } } });
  scene.columnSceneBuild(plan, plan.actionList[0], 'kind', { word, rule: { source: 'kind', target: 'kind2', compare: 'choice', choice: { by: 'map', map: { from: 'mig-plan', param: 'mig', key: 'k' } } } });
  scene.columnSceneBuild(plan, plan.actionList[0], 'town', { word, rule: { source: 'town', target: 'town', compare: 'lookup', lookup: { by: 'record' } } });
  said.delete('');
  // the names of the column types are said as the platform says them
  const { typeLabelOf } = await server.ssrLoadModule('/src/graph/mig-map-scenes.js');
  const typeWordSet = new Set(['String', 'Picklist', 'Lookup', 'Uniqueidentifier', 'DateTime', 'Integer'].map(typeLabelOf));
  assert.deepEqual([...said].filter((one) => !(one in ja.JA) && !typeWordSet.has(one)), []);
});

// the states of what is done in the column, asked once each (their words)
function canvasStates(list, editor) {
  for (const entry of list.filter((one) => one.targetKindList?.includes('canvas') && one.id.startsWith('step-add'))) {
    const state = entry.start({ editor });
    if (state?.search) state.search('');
  }
}
