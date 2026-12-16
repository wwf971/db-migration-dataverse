// What the page holds while the window is open (doc/chk_impl_exec_tool.md#the-window): which of its
// three faces is shown (the setup, a run, an output folder examined), what the core answered last of
// each, what is busy, the dialog open. Everything the tool knows is in the core; this is only what was
// read of it, and the page keeps nothing when the window closes.
import { makeAutoObservable, runInAction } from 'mobx';
import { call, confirmAsk } from './api.js';
import { said, t } from './i18n.js';

export const store = makeAutoObservable({
  // setup | run | examine
  mode: 'setup',
  info: null,
  // setup/get: { plan, connectionList, isRunOpen }
  setup: null,
  // the output folder typed or chosen, and what it is to a run (output/check; { error } when it cannot be one)
  outDir: '',
  outState: null,
  // run/state while a run is open; examine/open while a folder is examined
  run: null,
  examine: null,
  // the action shown (its place, from 1); null: the one going, else the next
  shownOrder: null,
  // how the rows that are not the same are shown: list | sides (side by side); for as long as the window is open
  rowView: 'list',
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
  // the config folder found at launch (doc/chk_impl_exec_tool.md#the-config-folder; setup/get config): the
  // setup fixed by it, its state fixed (the mode entered) or wrong (said, nothing runs). null: none
  get config() {
    return this.setup?.config ?? null;
  },
  get isFixed() {
    return Boolean(this.setup?.config);
  },
  // why a control changing what the config folder fixes is greyed out
  get fixedWhy() {
    return this.isFixed ? t('Fixed by the config folder beside the tool ({dir}): the tool runs what it names, and nothing is changed here.', { dir: this.setup.config.dir }) : '';
  },
  // the run or the folder shown
  get view() {
    return this.mode === 'examine' ? this.examine : this.run;
  },
  get isGoing() {
    return Boolean(this.run?.going);
  },
  // the action the panel shows: the one chosen, else the one going, else the next, else the last
  get shownAction() {
    const view = this.view;
    if (!view) return null;
    const order = this.shownOrder ?? view.going?.order ?? view.nextOrder ?? view.actionList.length;
    return view.actionList[order - 1] ?? view.actionList[0] ?? null;
  },
});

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

// ---------- the start

export const appStart = () => act('start', async () => {
  const info = await call('app/info');
  const setup = await call('setup/get');
  runInAction(() => {
    store.info = info;
    store.setup = setup;
  });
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

// ---------- the plan

export const planOpen = (path) => act('plan', async () => {
  setupTake(await call('plan/open', { path }));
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

// ---------- the output folder

// what the folder typed is to a run of the plan chosen: asked each time either changes
export async function outDirCheck() {
  const path = store.outDir.trim();
  if (!path) {
    runInAction(() => { store.outState = null; });
    return;
  }
  try {
    const state = await call('output/check', { path });
    runInAction(() => { if (store.outDir.trim() === path) store.outState = state; });
  } catch (error) {
    runInAction(() => { if (store.outDir.trim() === path) store.outState = { path, error: error.message }; });
  }
}

export function outDirSet(path) {
  store.outDir = path;
  return outDirCheck();
}

// what keeps a run from starting, each a line: [] when it may start
export function startWhyList() {
  const out = [];
  // a config folder that is wrong: said first, as nothing else set here can change it
  if (store.config?.state === 'wrong') out.push(t('The config folder is wrong: correct it, or take it away, and start the tool again.'));
  const chosen = store.setup?.plan?.chosen;
  if (!store.setup?.plan) out.push(t('Choose the check plan file.'));
  else if (!chosen) out.push(t('Choose which plan of the file is run.'));
  else if (chosen.errorCount > 0) out.push(t('The plan has errors: it does not run until it has none.'));
  else if (!chosen.actionList.length) out.push(t('The plan has no action that runs.'));
  for (const side of ['source', 'target']) {
    const list = (store.setup?.connectionList ?? []).filter((one) => one.side === side);
    if (!list.length) out.push(t(side === 'source' ? 'Choose the connection of the source database.' : 'Choose the connection of the target database.'));
    for (const one of list) if (one.lack) out.push(t('{name}: {lack}', { name: one.name, lack: t(one.lack) }));
  }
  // in the mode of a config folder the output folder is a new folder of it, each Start: nothing to choose
  if (store.isFixed) return out;
  const state = store.outState;
  if (!store.outDir.trim()) out.push(t('Choose the output folder.'));
  else if (!state) out.push(t('The output folder is being looked at: a moment.'));
  else if (state.error) out.push(state.error);
  else if (state.state === 'taken') out.push(t('The output folder is not empty: choose a folder that is empty, or one that is not there yet.'));
  else if (state.state === 'run' && !state.run?.isSamePlan) out.push(t('The output folder holds a run of another plan (or of another version): choose another folder.'));
  return out;
}

// ---------- a run

export const runStart = () => act('run-start', async () => {
  // fixed by a config folder: the core names the folder of the run (a new folder of it, by the time)
  const run = await call('run/start', store.isFixed ? {} : { outDir: store.outDir.trim() });
  runInAction(() => {
    store.run = run;
    store.shownOrder = null;
    store.mode = 'run';
  });
  call('setup/get').then(setupTake).catch(() => {});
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
