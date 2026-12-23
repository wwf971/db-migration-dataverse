// What the page holds while the window is open (doc/chk_impl_exec_tool.md#the-window): which of its
// three faces is shown (the setup, a run, an output folder examined), what the core answered last of
// each, what is busy, the dialog open. Everything the tool knows is in the core; this is only what was
// read of it, and the page keeps nothing when the window closes.
import { makeAutoObservable, runInAction } from 'mobx';
import { call, confirmAsk } from './api.js';
import { language, said, t } from './i18n.js';

export const store = makeAutoObservable({
  // setup | run | examine
  mode: 'setup',
  info: null,
  // setup/get: { plan, connectionList, isRunOpen, library, config, output, environmentProblem, excelSameCell }
  setup: null,
  // the output folder typed or chosen (the folder the results are written under), and where a run started
  // now would be written (output/check: { root, planDir, runFolderExample, lastRun }; { error } when it cannot be)
  outDir: '',
  // the workbook of a check item written as it ends: as ticked on the first page (null: as the config file says, on when it says nothing)
  autoExcelSaid: null,
  // what a run started now runs: every check item of the plan in turn (all), or one of them alone, into a folder
  // of its own (one), and which one (the id of its action)
  runWhat: 'all',
  runActionId: '',
  outState: null,
  // run/state while a run is open; examine/open while a folder is examined
  run: null,
  examine: null,
  // the action shown (its place, from 1); null: the one going, else the next
  shownOrder: null,
  // how the rows that are not the same are shown: sides (side by side, what it starts with) | list; for as long as the window is open
  rowView: 'sides',
  busy: {},
  notice: null,
  dialog: null,

  noticeSet(tone, text) {
    this.notice = text ? { tone, text, key: Date.now() } : null;
  },
  rowViewSet(next) {
    this.rowView = next;
  },
  dialogOpen(kind, param = {}) {
    this.dialog = { kind, param };
  },
  dialogClose() {
    this.dialog = null;
  },
  // the config file found at launch (doc/chk_impl_exec_tool.md#the-config-file; setup/get config): the folders
  // the tool works in; its state sound (followed) or wrong (said, nothing runs). null: none
  get config() {
    return this.setup?.config ?? null;
  },
  // what there is to choose from: the files of the folders of the config file, and those chosen from elsewhere
  get library() {
    return this.setup?.library ?? { planList: [], connectionList: [], otherList: [] };
  },
  // the output folder on the first page: shown (typed or chosen), fixed (shown, not changed), hidden
  get outputField() {
    return this.setup?.output?.field ?? 'shown';
  },
  // why the output folder is not changed here
  get outputFixedWhy() {
    return this.outputField === 'shown' ? '' : t('Fixed by the config file beside the tool ({file}): the results are written under the folder it names.', { file: this.setup?.config?.file ?? '' });
  },
  // the run or the folder shown
  get view() {
    return this.mode === 'examine' ? this.examine : this.run;
  },
  get isAutoExcel() {
    return this.autoExcelSaid ?? this.setup?.autoExcel ?? true;
  },
  get isGoing() {
    return Boolean(this.run?.going);
  },
  // the check item a run started now would run alone; null: none chosen, or every check item is run
  get runAction() {
    if (this.runWhat !== 'one') return null;
    return (this.setup?.plan?.chosen?.actionList ?? []).find((one) => one.id === this.runActionId) ?? null;
  },
  // of the run or the folder shown, one check item run alone: which one of its plan ({ id, order, count, name }); else null
  get only() {
    return this.view?.only ?? null;
  },
  // the action the panel shows: the one chosen, else the one going, else the next, else the last
  get shownAction() {
    const view = this.view;
    if (!view) return null;
    const order = this.shownOrder ?? view.going?.order ?? view.nextOrder ?? view.actionList.length;
    return view.actionList[order - 1] ?? view.actionList[0] ?? null;
  },
});

// The number a check item is shown under, and of how many: its place in its plan. In a run of every check item
// that is its place in the run; one run alone is the first and only of its run, and still the third of its plan
export const orderShownOf = (action) => store.only?.order ?? action?.order ?? null;
export const countShown = () => store.only?.count ?? store.view?.actionList.length ?? 0;

// something done that may be refused: busy while it goes (busyKey), what it refused said as a notice.
// Answers what fn answers, undefined when it was refused
export async function act(busyKey, fn) {
  if (busyKey) store.busy[busyKey] = true;
  try {
    return await fn();
  } catch (error) {
    // what the core refused, in the language shown where its form is known (i18n-ja.js JA_PATTERN_LIST), else as it said it
    store.noticeSet('error', said(error?.message ?? String(error)));
    return undefined;
  } finally {
    if (busyKey) store.busy[busyKey] = false;
  }
}

const setupTake = (setup) => runInAction(() => { store.setup = setup; });

// the output folder the page starts with: the one the config file names
const outDirStart = (setup) => runInAction(() => { if (!store.outDir && setup?.output?.dir) store.outDir = setup.output.dir; });

// ---------- the start

export const appStart = () => act('start', async () => {
  const info = await call('app/info');
  const setup = await call('setup/get');
  runInAction(() => {
    store.info = info;
    store.setup = setup;
  });
  outDirStart(setup);
  outDirCheck();
  // a run open in the core already (the page read again): shown
  if (setup.isRunOpen) {
    const run = await call('run/state');
    runInAction(() => {
      store.run = run;
      store.outDir = run.outDir;
      store.mode = 'run';
    });
  }
});

// ---------- what there is to choose from

// the folders of the config file read again: a file put there by hand since is listed
export const libraryScan = () => act('library', async () => {
  const answer = await call('library/scan');
  setupTake(answer);
  // a connection under a side whose file is gone was taken out: said, as it changes what a run would use
  if (answer.goneList?.length) store.noticeSet('warning', t('Taken out, as its file is no longer there: {names}', { names: answer.goneList.join(', ') }));
});

// another folder of the tool followed from now on (its config.yaml): what was chosen is let go
export const configOpen = (path) => act('config', async () => {
  const setup = await call('config/open', { path });
  runInAction(() => {
    store.setup = setup;
    store.outDir = setup.output?.dir ?? '';
    store.outState = null;
  });
  await outDirCheck();
  return setup;
});

// a folder for the tool prepared: its folders made, its config file written. Answers what was made
export const folderCreate = (param) => act('folder-create', async () => call('folder/create', param));

// ---------- the plan

// a plan file chosen: one of the list (which plan of it: id, kind), or any other
export const planOpen = (path, which = {}) => act('plan', async () => {
  setupTake(await call('plan/open', { path, ...which }));
  await outDirCheck();
});

export const planChoose = (kind, id, version) => act('plan', async () => {
  setupTake(await call('plan/choose', { kind, id, ...(version ? { version } : {}) }));
  await outDirCheck();
});

export const planClose = () => act('plan', async () => {
  setupTake(await call('plan/close'));
  await outDirCheck();
});

// ---------- connections

export const connectionAdd = (side, from) => act(`connection-add-${side}`, async () => setupTake(await call('connection/add', { side, ...from })));
export const connectionRemove = (id) => act(null, async () => setupTake(await call('connection/remove', { id })));
export const connectionSecretSet = (id, secret) => act(null, async () => setupTake(await call('connection/secret/set', { id, secret })));
// how much a run asks of a connection's database: answers true once it is kept
export const connectionOptionSet = (id, option) => act(`connection-option-${id}`, async () => { setupTake(await call('connection/option/set', { id, ...option })); return true; });
export const connectionTest = (id) => act(`connection-test-${id}`, async () => setupTake(await call('connection/test', { id })));
// a connection file from elsewhere listed with the others, to be put under the side a person chooses
export const connectionListAdd = (path) => act('connection-list-add', async () => setupTake(await call('connection/list/add', { path })));
// a connection file read to be changed: { path, file, connection, secretKept } (never a secret)
export const connectionFileGet = (path) => act(null, async () => call('connection/file/get', { path }));
// its file written again (its name, its database, the version of the Web API, how it signs in; fileName: renamed)
export const connectionFileUpdate = (param) => act('connection-file', async () => {
  const done = await call('connection/file/update', param);
  setupTake(done.setup);
  return done;
});
export const connectionFileCopy = (param) => act('connection-file', async () => {
  const done = await call('connection/file/copy', param);
  setupTake(done.setup);
  return done;
});
export const connectionFileDelete = (param) => act('connection-file', async () => {
  setupTake(await call('connection/file/delete', param));
  return true;
});
// the environments the Microsoft account of a connection being made sees: answers { environmentList }
export const draftEnvironmentList = (param) => act('connection-environment', async () => call('connection/draft/environment/list', param));
// a connection being made, tried before it is written: answers { who } (refused: said as a notice)
export const connectionDraftTest = (param) => act('connection-draft-test', async () => call('connection/draft/test', param));
// a connection made here written as a connection file: answers { path, file, isSecretKept, isOfFolder }
export const connectionCreate = (param) => act('connection-create', async () => {
  const made = await call('connection/create', param);
  setupTake(made.setup);
  return made;
});

// ---------- the output folder

// where a run started now would be written: asked each time the folder typed or the plan chosen changes
export async function outDirCheck() {
  const path = store.outDir.trim();
  const asked = store.outputField === 'shown' ? path : '';
  // a check item of another plan is no longer the one chosen
  if (store.runActionId && !(store.setup?.plan?.chosen?.actionList ?? []).some((one) => one.id === store.runActionId)) runInAction(() => { store.runActionId = ''; });
  if (store.outputField === 'shown' && !path) {
    runInAction(() => { store.outState = null; });
    return;
  }
  // of one check item run alone: its own folder
  const actionId = store.runAction?.id ?? '';
  const isStill = () => store.outDir.trim() === path && (store.runAction?.id ?? '') === actionId;
  try {
    const state = await call('output/check', { ...(asked ? { path: asked } : {}), ...(actionId ? { actionId } : {}) });
    runInAction(() => { if (isStill()) store.outState = state; });
  } catch (error) {
    runInAction(() => { if (isStill()) store.outState = { error: said(error.message) }; });
  }
}

// what a run started now runs: every check item (all) or one alone (one); which one
export function runWhatSet(what) {
  store.runWhat = what;
  return outDirCheck();
}

export function runActionSet(id) {
  store.runActionId = id ?? '';
  return outDirCheck();
}

export function outDirSet(path) {
  store.outDir = path;
  return outDirCheck();
}

// what keeps a run from starting, each a line: [] when it may start
export function startWhyList() {
  const out = [];
  // a config file that is wrong: said first, as nothing else set here can change it
  if (store.config?.state === 'wrong') out.push(t('The config file is wrong: correct it, or take it away, and start the tool again.'));
  const chosen = store.setup?.plan?.chosen;
  if (!store.setup?.plan) out.push(t('Choose the check plan.'));
  else if (!chosen) out.push(t('Choose which plan of the file is run.'));
  else if (chosen.errorCount > 0) out.push(t('The plan has errors: it does not run until it has none.'));
  else if (!chosen.actionList.length) out.push(t('The plan has no action that runs.'));
  else if (store.runWhat === 'one' && !store.runAction) out.push(t('Choose the check item to run.'));
  for (const side of ['source', 'target']) {
    const list = (store.setup?.connectionList ?? []).filter((one) => one.side === side);
    if (!list.length) out.push(t(side === 'source' ? 'Choose the connection of the source database.' : 'Choose the connection of the target database.'));
    for (const one of list) if (one.lack) out.push(t('{name}: {lack}', { name: one.name, lack: t(one.lack) }));
    // several connections of a side are accounts of one database
    const problem = store.setup?.environmentProblem?.[side];
    if (problem) out.push(said(problem));
  }
  // the output folder: fixed or hidden, the config file names it (a folder of the plan or of a check item that
  // is no folder, a placeholder of it wrong, is said all the same)
  if (store.outputField !== 'shown') {
    if (store.outState?.error) out.push(store.outState.error);
    return out;
  }
  const state = store.outState;
  if (!store.outDir.trim()) out.push(t('Choose the output folder.'));
  else if (!state) out.push(t('The output folder is being looked at: a moment.'));
  else if (state.error) out.push(state.error);
  return out;
}

// ---------- a run

// a run started: a new folder of the folder of the plan under the output folder, named by its time (the
// core names it). runDir: a run found there gone on with instead
export const runStart = (runDir) => act('run-start', async () => {
  // the workbooks written as the check items end are in the language the page is shown in now
  const said = { autoExcel: store.isAutoExcel, language: language.id };
  // one check item alone: a run of it and no other, in its own folder (a run gone on with says itself what it is of)
  const actionId = runDir ? '' : store.runAction?.id ?? '';
  if (actionId) said.actionId = actionId;
  let run = await call('run/start', runDir ? { ...said, runDir } : store.outputField === 'shown' ? { ...said, outDir: store.outDir.trim() } : said);
  runInAction(() => {
    store.run = run;
    store.shownOrder = null;
    store.mode = 'run';
  });
  call('setup/get').then(setupTake).catch(() => {});
  // the check item chosen was asked for by choosing it: it runs at once
  if (actionId && run.nextOrder) {
    run = await call('run/action/start', { order: run.nextOrder });
    runInAction(() => {
      store.run = run;
      store.shownOrder = run.going?.order ?? null;
    });
  }
});

// where the run stands, read again (while an action goes: every few hundred milliseconds)
export async function runRefresh() {
  try {
    const run = await call('run/state');
    runInAction(() => { store.run = run; });
  } catch (error) {
    // a refresh that fails says nothing: the next one will
  }
}

export const actionStart = (order) => act('action', async () => {
  const run = await call('run/action/start', order ? { order } : {});
  runInAction(() => {
    store.run = run;
    // the page shows the action that goes, and stays on it once it ended: what it found is read there
    store.shownOrder = run.going?.order ?? order ?? null;
  });
});

export const actionStop = () => act('action-stop', async () => {
  const run = await call('run/action/stop');
  runInAction(() => { store.run = run; });
});

export const runClose = () => act('run-close', async () => {
  if (store.run && !store.run.isComplete) {
    const isSure = await confirmAsk(t('The run is not complete: {done} of {count} actions are done. It can be gone on with later, from its output folder. Close it?', { done: store.run.actionDoneCount, count: store.run.actionCount }),
      { title: t('Close the run'), okLabel: t('Close the run'), cancelLabel: t('Stay') });
    if (!isSure) return;
  }
  const setup = await call('run/close');
  runInAction(() => {
    store.setup = setup;
    store.run = null;
    store.shownOrder = null;
    store.mode = 'setup';
  });
  await outDirCheck();
});

// ---------- an output folder examined

export const examineOpen = (path) => act('examine', async () => {
  const examine = await call('examine/open', { path });
  runInAction(() => {
    store.examine = examine;
    store.shownOrder = examine.actionList.length ? 1 : null;
    store.mode = 'examine';
    store.dialog = null;
  });
});

export const examineClose = () => act(null, async () => {
  await call('examine/close');
  runInAction(() => {
    store.examine = null;
    store.shownOrder = null;
    store.mode = store.run ? 'run' : 'setup';
  });
});

// the rows of an action that are not the same, a page of them
export const rowsRead = (order, param) => call(store.mode === 'examine' ? 'examine/rows' : 'run/rows', { order, ...param });

// one row of an action whole: of a run, read again now through its connections; of a folder examined, as recorded
export const rowWholeRead = (order, row) => call(store.mode === 'examine' ? 'examine/row' : 'run/row', { order, row });

export const exportWrite = (param) => call('export', { from: store.mode === 'examine' ? 'examine' : 'run', ...param });
