// The state of the app (doc/dmt_impl_ui.md#the-store): the workspace, its resources as the
// backend answered them last (their graph, and the lists the pages show), the path shown and where
// the reader was before, what is being done. The backend is the truth: after a write everything is
// read again, never patched here (a thing dragged into another place of a list stands there until it
// is: orderMove).
import { makeAutoObservable, observable, runInAction } from 'mobx';
import { ApiError, apiCall, backendGet } from './api.js';
import { timeNowText } from '@wwf971/react-comp-misc/mui/time-text.js';
import { language, t } from './i18n.js';
import { ResourceGraph, pathNormalize, pathRead } from './resource.js';
import { target } from './target.js';
import { uiState } from './ui-state.js';
import { MODE, TOOL, modeListOf, modeOfTool, pathIsBase, pathIsShown, toolListOfMode, toolOfPath, toolShownOf } from './tool.js';
import { besideOf, listPlace } from './list-place.js';

// the busy key of a thing put in order (orderMove)
const ORDER_MOVE_KEY = 'order-move';

// below this width the side panel is folded by default and opens over the page
export const NARROW_QUERY = '(max-width: 959.95px)';

function narrowMedia() {
  try {
    return window.matchMedia?.(NARROW_QUERY) ?? null;
  } catch {
    return null;
  }
}

// the path of the address, when a tool this executable holds shows it; else the landing page of its first tool
const hashPathGet = () => {
  const path = pathNormalize(window.location.hash.replace(/^#/, ''));
  return pathIsShown(path, target.toolList) ? path : TOOL[target.toolList[0]].root;
};

const GRAPH_EMPTY = { nodeList: [], edgeList: [] };
// how many errors the app keeps for the Details of its notice (doc/dmt_impl_ui.md#errors)
const ERROR_KEPT = 30;

// the types of example data (backend dmt/example/build.py EXAMPLE_TYPE_LIST): how a person names them
export const EXAMPLE_TYPE_LABEL = { small: 'Small', medium: 'Medium' };
// the graph of each tool an executable may hold, by the api answering it (each of the form of project/graph)
const GRAPH_API_BY_TOOL = { migration: 'project/graph', check: 'check/graph', 'sql2fetchxml': 'sql2fetchxml/graph', 'check-input': 'check-input/graph' };

// The mode the app starts in (tool.js MODE, doc/dmt_impl_ui.md#modes), among those the executable holds: the one
// of the tool the address names, when it names a page of a tool's own; else the one the configuration names
// (app.modeDefault); else the first. A base resource (a database) says no mode: it is of the workspace shown
function modeStartOf(modeList, configured) {
  const hash = pathNormalize(window.location.hash.replace(/^#/, ''));
  const isNamed = window.location.hash.replace(/^#\/?/, '') !== '' && !pathIsBase(hash) && pathIsShown(hash, target.toolList);
  const named = isNamed ? modeOfTool(toolOfPath(hash)) : '';
  if (modeList.includes(named)) return named;
  return modeList.includes(configured) ? configured : modeList[0];
}

// a text of the backend counting something ("6 connections", "1 pool") with another count, the word
// in the number it takes
const PLURAL_BY_WORD = { canvas: 'canvases' };
function countTextSet(text, count) {
  const found = /^(\d+) (\S+)(.*)$/.exec(String(text || ''));
  if (!found) return text;
  const [, number, word, rest] = found;
  if (Number(number) === count) return text;
  const plural = Object.values(PLURAL_BY_WORD).includes(word) || (Number(number) !== 1 && word.endsWith('s'));
  const singular = plural ? (Object.keys(PLURAL_BY_WORD).find((one) => PLURAL_BY_WORD[one] === word) ?? word.replace(/s$/, '')) : word;
  return `${count} ${count === 1 ? singular : PLURAL_BY_WORD[singular] ?? `${singular}s`}${rest}`;
}

export class AppStore {
  backend = null;
  // null: starting; true; false: it could not start (backendError says why)
  isBackendUp = null;
  backendError = '';
  startStatus = 'Starting…';
  // the first page is ready to be seen: the cover of the start goes
  isReady = false;
  // the folder the resources lie in (project/get of the backend)
  workspace = null;
  projectRoot = '';
  // a narrow window: the side panel starts folded and, opened, lies over the page
  isNarrow = Boolean(narrowMedia()?.matches);
  // what a wide window shows is remembered (uiState side.isShown, read at the start); a narrow one starts folded every time
  isSideShown = false;
  path = hashPathGet();
  historyList = [];
  forwardList = [];
  // The modes this executable holds (tool.js MODE, doc/dmt_impl_ui.md#modes) and the one it is in: a mode is a
  // workspace of its own (workspace, projectRoot: those of the mode shown) with the tools working in it. Where the
  // reader was in each mode when it was left; the workspace of each as its api answered it
  modeList = modeListOf(target.toolList);
  mode = modeStartOf(this.modeList, '');
  modePathLast = {};
  workspaceByMode = {};
  // where the reader was in each tool when it was left
  toolPathLast = {};
  // the tool a base resource (a database, a connection) is shown in: the one the reader was in last
  // among those showing them. A path of the tool's own says its tool itself (tool.js)
  toolBase = toolShownOf('/database', toolOfPath(this.path), toolListOfMode(target.toolList, this.mode));
  // the resources of Migration check input, as check-input/resource/list answered them last (view/CheckInput*.jsx)
  inputResourceList = [];
  // the graph of each tool, as its api answered it last, and all of them as one for whoever looks a
  // path up (a resource of another tool named on a page)
  graphByTool = {};
  graph = new ResourceGraph();
  // the workspace those graphs were read of (its id): what the side panel keeps by workspace follows the
  // graph drawn, never the workspace just opened whose resources are still being read
  graphWorkspaceId = '';
  databaseList = [];
  connectionList = [];
  poolList = [];
  apiList = [];
  // the migration (doc/dmt_core.md): its plans, executions, the reports of executions read from files, and
  // the diagrams explaining anything
  planList = [];
  execList = [];
  migReportList = [];
  diagramList = [];
  // the config of the workspace (doc/dmt_core_config.md): { value, sourceByKey, layerList, declareList, problemList }
  appConfig = null;
  // the tool Migration check (doc/chk_impl.md): its plans and their executions (the migration check plans and executions)
  checkPlanList = [];
  checkExecList = [];
  // the files opened as External, as file/list answers them (file/file-act.js)
  fileList = [];
  // the queries kept by the tool SQL to FetchXML, their groups, the T-SQL texts they take their text from (sql2fetchxml-store.js works on them)
  sqlQueryList = [];
  sqlGroupList = [];
  sqlTsqlList = [];
  methodInfo = null;
  busy = {};
  notice = null;
  // the errors met, the last first (errorNote), and the one whose details are shown
  errorList = [];
  errorShown = null;
  // the form open over the page: { name, param } (view/Dialog.jsx)
  dialog = null;
  // the messages of the workspace as the backend keeps them, oldest first (view/Message.jsx), with
  // those of requests still running; the panel of them: { target, isAll } or null
  messageList = [];
  messagePanel = null;
  // counts the times everything was read again: a page holding more of a resource reads it again too
  refreshCount = 0;
  // executions just started from a plan page (checkExecNew), before their page reads 'ongoing': when, by id. Their
  // page says they are starting from its first drawing, for 8 seconds at most
  execStartingById = {};

  execStartingSet(id) {
    this.execStartingById = { ...this.execStartingById, [id]: Date.now() };
  }

  execStartingAt(id) {
    const at = this.execStartingById[id];
    return at && Date.now() - at < 8000 ? at : false;
  }

  constructor() {
    makeAutoObservable(this, { graph: observable.ref, graphByTool: observable.ref, messageList: observable.ref }, { autoBind: true });
    narrowMedia()?.addEventListener?.('change', (event) => runInAction(() => {
      this.isNarrow = event.matches;
      this.isSideShown = !event.matches && uiState.get('side.isShown');
    }));
    window.addEventListener('hashchange', () => {
      const path = hashPathGet();
      if (path !== this.path) this.pathEnter(path);
    });
  }

  // ---------- the path

  get route() {
    return pathRead(this.path);
  }

  // the tools shown: those of the mode the app is in, among those this executable holds (target.js)
  get toolList() {
    return toolListOfMode(target.toolList, this.mode);
  }

  // the tool shown: the one the path is of; a base resource is shown in the tool the reader is in (tool.js)
  get tool() {
    return toolShownOf(this.path, this.toolBase, this.toolList);
  }

  // the graph of the tool shown, as it is navigated: the path bar, going up. Whole, the example too
  get graphTool() {
    return this.graphByTool[this.tool] ?? this.graph;
  }

  // a value of the config of the workspace: its final value, else the default the backend declared
  configValue(key) {
    return this.appConfig?.value?.[key];
  }

  // The example left out (config example.isHidden) of a graph: what a drawing of the resources shows,
  // the side panel and the overview. The graph itself keeps everything, so a path to an example still opens it
  graphExampleLess(graph) {
    if (!this.configValue('example.isHidden')) return graph;
    const kept = graph.nodeList.filter((node) => !node.isExample);
    // a collection counts what it shows: "6 connections" of which 6 are examples says "0 connections"
    const nodeList = kept.map((node) => {
      if (!node.isCollection) return node;
      const count = kept.filter((one) => one.parent === node.path && !one.isCollection).length;
      return { ...node, text: countTextSet(node.text, count) };
    });
    const pathSet = new Set(nodeList.map((node) => node.path));
    return new ResourceGraph({ nodeList, edgeList: graph.edgeList.filter((edge) => pathSet.has(edge.source) && pathSet.has(edge.target)) });
  }

  // the graph of the tool shown as it is drawn: what the side panel is the tree of
  get graphToolShown() {
    return this.graphOf(this.tool);
  }

  // a list of resources as shown: without the example when it is hidden
  listShown(list) {
    return this.configValue('example.isHidden') ? list.filter((one) => !one.isExample) : list;
  }

  // The data folder a resource lies in (doc/dmt_core.md#example-data-is-isolated): your data (real), or an
  // example instance (example/small-1); a resource of a list says it as its partition, a node of the
  // graph as its exampleInstance. **An example relates only to its own instance**: a choice of what a
  // resource names (its connections, the databases of a plan, a parameter, what a diagram explains)
  // offers those of its folder alone, so the backend's refusal is never what a person meets first
  folderOf(resource) {
    if (!resource) return 'real';
    if (resource.partition) return resource.partition;
    return resource.isExample && resource.exampleInstance ? `example/${resource.exampleInstance}` : 'real';
  }

  // the resources of a list a resource of a folder may name; folder empty: all of them
  listOfFolder(list, folder) {
    return folder ? list.filter((one) => this.folderOf(one) === folder) : list;
  }

  // how an example instance is named for a person: its type, its number (Small 1)
  exampleLabel(resource) {
    const found = resource?.example ?? (resource?.exampleInstance ? { type: resource.exampleInstance.split('-')[0], number: resource.exampleInstance.split('-')[1] } : null);
    if (!found) return '';
    return t('{type} {number}', { type: t(EXAMPLE_TYPE_LABEL[found.type] ?? found.type), number: found.number });
  }

  // the example data (doc/dmt_impl_example.md): there when a resource of the graph is of it, hidden or
  // shown by the config example.isHidden, in every tool at once
  get isExamplePresent() {
    return this.graph.nodeList.some((node) => node.isExample);
  }

  get isExampleHidden() {
    return Boolean(this.configValue('example.isHidden'));
  }

  exampleShownSet(isShown) {
    return this.run('example-shown', () => this.configSet('example.isHidden', !isShown));
  }

  async configSet(key, value, layer) {
    const appConfig = await this.call('app-config/set', { key, value, ...(layer ? { layer } : {}) });
    this.appConfigPut(appConfig);
    return appConfig;
  }

  // the config as the backend answered it last (app-config/get, /set, /layer/*); its language.default
  // is the language shown while nobody has chosen one
  appConfigPut(appConfig) {
    this.appConfig = appConfig;
    language.defaultSet(appConfig?.value?.['language.default']);
  }

  // The graph of one tool as it is drawn: its resources and the uses between them, without the example
  // when it is hidden, and without the uses of what another tool holds (a check plan taking its rules
  // from a migration plan): the side panel, the overview of a tool
  graphOf(tool) {
    const graph = this.graphByTool[tool] ?? new ResourceGraph();
    const shown = this.graphExampleLess(graph);
    const pathSet = new Set(shown.nodeList.map((node) => node.path));
    return shown.edgeList.every((edge) => pathSet.has(edge.source) && pathSet.has(edge.target)) ? shown
      : new ResourceGraph({ nodeList: shown.nodeList, edgeList: shown.edgeList.filter((edge) => pathSet.has(edge.source) && pathSet.has(edge.target)) });
  }

  // the landing page of the tool shown
  get root() {
    return TOOL[this.tool].root;
  }

  // another tool of the app: where the reader left it, else its landing page
  toolGo(id) {
    if (id === this.tool || !this.toolList.includes(id)) return;
    const path = this.toolPathLast[id] ?? TOOL[id].root;
    // where it was left may be a base resource: it is shown in the tool gone to
    this.toolPathLast = { ...this.toolPathLast, [this.tool]: this.path };
    if (TOOL[id].isBaseShown) this.toolBase = id;
    this.go(path);
  }

  // the path shown from now on: a path of a tool's own says which tool the base resources are shown in next
  pathSet(path) {
    this.path = path;
    const tool = toolOfPath(path);
    if (!pathIsBase(path) && TOOL[tool].isBaseShown && this.toolList.includes(tool)) this.toolBase = tool;
  }

  pathEnter(path) {
    this.toolPathLast = { ...this.toolPathLast, [this.tool]: this.path };
    this.historyList = [...this.historyList.slice(-49), this.path];
    this.forwardList = [];
    this.pathSet(path);
  }

  go(target) {
    const path = pathNormalize(target);
    if (path === this.path) return;
    this.pathEnter(path);
    window.location.hash = `#${path}`;
  }

  // a path that stands for another (the root of a tool opening its first page, a path of an older
  // design): the other in its place, as if it had been gone to, and nothing left in the history
  pathReplace(target) {
    const path = pathNormalize(target);
    if (path === this.path) return;
    this.pathSet(path);
    window.history.replaceState(null, '', `#${path}`);
  }

  back() {
    if (this.historyList.length === 0) return;
    this.forwardList = [this.path, ...this.forwardList];
    this.pathSet(this.historyList[this.historyList.length - 1]);
    this.historyList = this.historyList.slice(0, -1);
    window.location.hash = `#${this.path}`;
  }

  forward() {
    if (this.forwardList.length === 0) return;
    this.historyList = [...this.historyList, this.path];
    this.pathSet(this.forwardList[0]);
    this.forwardList = this.forwardList.slice(1);
    window.location.hash = `#${this.path}`;
  }

  get pathUp() {
    if (this.path === this.root) return null;
    return this.graphTool.get(this.path)?.parent ?? pathNormalize(this.path.split('/').slice(0, -1).join('/'));
  }

  // ---------- the start

  async start() {
    const unlisten = window.dmtApp?.onStatus?.((status) => runInAction(() => { this.startStatus = status.text; }));
    window.dmtApp?.status?.().then((answer) => runInAction(() => { if (this.isBackendUp === null && answer.code === 0) this.startStatus = answer.data.text; }));
    try {
      const backend = await backendGet(true);
      if (backend.error) throw new Error(backend.error);
      const health = await fetch(`${backend.url}/health`).then((r) => r.json());
      runInAction(() => { this.backend = { ...backend, version: health.data?.version }; this.isBackendUp = true; this.backendError = ''; });
    } catch (error) {
      runInAction(() => { this.isBackendUp = false; this.backendError = error.message; this.isReady = true; });
      unlisten?.();
      return;
    }
    unlisten?.();
    runInAction(() => { this.startStatus = 'Reading the resources…'; });
    // the shape the app was left in, before the first page is shown (ui-state.js)
    await uiState.load();
    runInAction(() => { this.isSideShown = !this.isNarrow && uiState.get('side.isShown'); });
    // nobody starts by choosing where to work: the backend answers the workspace worked in last,
    // or makes one in the data folder
    try {
      // the mode it opens in: what the address names, else what the configuration of the machine says (config.yaml,
      // app.modeDefault); an executable of one mode has no choice
      const setting = this.modeList.length > 1 ? await apiCall('config/get').catch(() => null) : null;
      const mode = modeStartOf(this.modeList, setting?.app?.modeDefault ?? '');
      if (mode !== this.mode || !this.toolList.includes(toolOfPath(this.path)) && !pathIsBase(this.path)) {
        runInAction(() => { this.mode = mode; });
        if (!pathIsBase(this.path) && modeOfTool(toolOfPath(this.path)) !== mode) this.pathReplace(TOOL[this.toolList[0]].root);
        runInAction(() => { this.toolBase = toolShownOf('/database', toolOfPath(this.path), this.toolList); });
      }
      const [methodInfo, workspace] = await Promise.all([apiCall('connection/method/list').catch(() => null), apiCall(MODE[this.mode].workspaceApi)]);
      runInAction(() => { this.methodInfo = methodInfo; this.workspacePut(workspace); });
      await this.refresh();
    } catch (error) {
      // nothing to show without the resources: the page says why, with a button to try again
      runInAction(() => { this.isBackendUp = false; this.backendError = `The backend runs, but the resources could not be read: ${error.message}`; });
    }
    runInAction(() => { this.isReady = true; });
  }

  // the workspace of the mode shown, as its api answered it
  workspacePut(workspace) {
    this.workspace = workspace;
    this.projectRoot = workspace.root;
    this.workspaceByMode = { ...this.workspaceByMode, [this.mode]: workspace };
  }

  // **Another mode of the app** (doc/dmt_impl_ui.md#modes): its workspace, its tools, where the reader left it.
  // Nothing of the mode left stays shown (its resources are of another workspace): everything is read again.
  // toolId: the tool of that mode gone to, where the reader left it (the strip at the left: view/ModeRail.jsx)
  modeGo(mode, toolId) {
    if (!this.modeList.includes(mode)) return Promise.resolve();
    if (mode === this.mode) {
      if (toolId) this.toolGo(toolId);
      return Promise.resolve();
    }
    return this.run('mode', async () => {
      const workspace = this.workspaceByMode[mode] ?? await apiCall(MODE[mode].workspaceApi);
      const toolList = toolListOfMode(target.toolList, mode);
      const chosen = toolId && toolList.includes(toolId) ? toolId : null;
      runInAction(() => {
        this.modePathLast = { ...this.modePathLast, [this.mode]: this.path };
        this.toolPathLast = { ...this.toolPathLast, [this.tool]: this.path };
        this.mode = mode;
        this.workspace = workspace;
        this.projectRoot = workspace.root;
        this.workspaceByMode = { ...this.workspaceByMode, [mode]: workspace };
        this.historyList = [];
        this.forwardList = [];
        this.dialog = null;
        this.messagePanel = null;
        // what was read of the mode left is gone at once: a page never draws another workspace's resources
        this.graphByTool = {};
        this.graph = new ResourceGraph();
        this.graphWorkspaceId = '';
        this.databaseList = []; this.connectionList = []; this.poolList = []; this.planList = []; this.execList = []; this.migReportList = []; this.diagramList = [];
        this.checkPlanList = []; this.checkExecList = []; this.fileList = []; this.sqlQueryList = []; this.sqlGroupList = []; this.sqlTsqlList = []; this.inputResourceList = [];
        this.messageList = [];
        this.toolBase = toolShownOf('/database', chosen ?? toolList[0], toolList);
        this.path = chosen ? (this.toolPathLast[chosen] ?? TOOL[chosen].root) : (this.modePathLast[mode] ?? TOOL[toolList[0]].root);
      });
      window.location.hash = `#${this.path}`;
      await this.refresh();
    });
  }

  // an api of the workspace
  async call(name, param = {}, option = {}) {
    const full = option.isProjectless ? param : { project: this.projectRoot, ...param };
    return apiCall(name, full);
  }

  // an action of a button: busy while it runs; what failed is an error noted with the action's key,
  // and a success said. Saying the success is apart: an error there is the app's, not the action's
  async run(key, fn, success) {
    this.busy = { ...this.busy, [key]: true };
    let out;
    try {
      out = await fn();
    } catch (error) {
      this.errorNote(error, { action: key });
      return undefined;
    } finally {
      runInAction(() => { const next = { ...this.busy }; delete next[key]; this.busy = next; });
    }
    if (success) {
      try {
        this.noticeSet('success', typeof success === 'function' ? success(out) : success);
      } catch (error) {
        this.errorNote(error, { action: key, phase: 'saying what it did, after it was done' });
      }
    }
    return out;
  }

  // **A thing of a list put in the person's order** (doc/dmt_core.md#the-order-of-a-list): dropped in a list
  // shown (ReorderTable, ItemGallery: next, where it went, the row), kept as its rank by the api of its kind
  // ({ ...param, id, before | after }: the neighbour of its own place, isSibling: of its data folder, its
  // group, its type), everything read again after. listKey: the list of the store holding it, shown at once
  // in its new order (onPlace: a list of a page's own); a drop among other things moves nothing and says
  // why (whyNot)
  orderMove(api, { next, to, row, isSibling = () => true, whyNot = '', param = {}, idOf = (one) => one.id, listKey = '', onPlace }) {
    const id = idOf(row);
    const beside = besideOf(next, to, (one) => idOf(one) !== id && isSibling(one), idOf);
    if (!beside) {
      this.noticeSet('info', whyNot);
      return Promise.resolve();
    }
    if (listKey) this[listKey] = listPlace(this[listKey], id, beside, idOf);
    onPlace?.(beside);
    return this.run(ORDER_MOVE_KEY, async () => {
      try {
        await this.call(api, { ...param, id, ...beside });
      } finally {
        await this.refresh();
      }
    });
  }

  // a thing put in order among those of its data folder alone (your data, an example instance: orderMove),
  // and why a drop beside a thing of another folder moves nothing
  orderInFolderOf(row) {
    const folder = this.folderOf(row);
    return { isSibling: (one) => this.folderOf(one) === folder, whyNot: 'It is put in order among the things of its own data folder only (your data, or its example instance): drop it beside one of them.' };
  }

  // why the lists put in order are not dragged now ('' when they are): a move is being kept
  get orderWhy() {
    return this.busy[ORDER_MOVE_KEY] ? t('The last move is being kept: a moment.') : '';
  }

  // **An error is kept with where it came from** (doc/dmt_impl_ui.md#errors): its message, what was
  // being done (the key of the action, the phase), the api asked and with what (secrets masked: api.js
  // paramMasked), what the backend answered (its code, its data), the page shown, when; of an error of
  // the app itself its stack. Its notice has Details, showing all of it (view/ErrorDetail.jsx)
  errorNote(error, context = {}) {
    const isApi = error instanceof ApiError;
    return this.errorKeep({
      message: String(error?.message ?? error ?? 'an error without a message'), kind: isApi ? 'backend' : 'app', action: context.action ?? '', phase: context.phase ?? '',
      api: error?.api ?? '', param: error?.param, code: error?.code, data: error?.data, stack: isApi ? '' : String(error?.stack ?? ''),
    });
  }

  errorKeep(said) {
    const one = { id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, time: timeNowText(), path: this.path, tool: this.tool, ...said };
    // the same error again at once (a render failing twice) is one
    const last = this.errorList[0];
    if (last && last.message === one.message && last.action === one.action && Date.now() - Number(last.id.split('-')[0]) < 1500) return last;
    this.errorList = [one, ...this.errorList].slice(0, ERROR_KEPT);
    this.notice = { tone: 'error', text: t(one.message), time: Date.now(), errorId: one.id };
    return one;
  }

  errorShow(id) {
    this.errorShown = id;
  }

  noticeSet(tone, text) {
    // an error said in words by the app is kept too, with where it was said
    if (tone === 'error') {
      this.errorKeep({ message: t(text), kind: 'app', action: '', phase: 'said by the app', stack: String(new Error().stack ?? '').split('\n').slice(2).join('\n') });
      return;
    }
    this.notice = { tone, text: t(text), time: Date.now() };
    const time = this.notice.time;
    // an error stays until it is closed; a success goes by itself
    setTimeout(() => runInAction(() => { if (this.notice?.time === time) this.notice = null; }), 3500);
  }

  noticeClear() {
    this.notice = null;
  }

  dialogOpen(name, param = {}) {
    this.dialog = { name, param };
  }

  dialogClose() {
    this.dialog = null;
  }

  // ---------- messages: something done on a resource is a request sent to it, kept with its reply

  async messageSend(kind, target, param = {}, title = '') {
    const pending = { id: `pending:${Date.now()}`, role: 'request', kind, target, title, time: new Date().toISOString(), isPending: true };
    pending.thread = pending.id;
    this.messageList = [...this.messageList, pending];
    try {
      const out = await this.call('message/send', { kind, target, param });
      runInAction(() => { this.messageList = [...this.messageList.filter((one) => one.id !== pending.id), out.request, out.reply]; });
      return out.reply;
    } catch (error) {
      runInAction(() => { this.messageList = this.messageList.filter((one) => one.id !== pending.id); });
      this.errorNote(error, { action: `message ${kind}` });
      return null;
    }
  }

  messagePanelOpen(target = this.path, isAll = false) {
    this.messagePanel = { target, isAll };
  }

  messagePanelClose() {
    this.messagePanel = null;
  }

  // something worth keeping that nobody asked for (a conversion that failed): written in the log, and shown with the rest
  async messageNote(note) {
    const message = await this.call('message/note', note);
    runInAction(() => { this.messageList = [...this.messageList, message]; });
    return message;
  }

  // how much the log holds on disk: { count, byteCount, file }
  messageStat() {
    return this.call('message/stat');
  }

  // the log emptied, to give its room back: what is removed is gone for good
  messageClear() {
    return this.run('message-clear', async () => {
      const out = await this.call('message/clear');
      runInAction(() => { this.messageList = this.messageList.filter((one) => one.isPending); });
      this.dialogClose();
      return out;
    }, (out) => t('{count} messages removed.', { count: out.removed }));
  }

  get messageErrorCount() {
    const last = new Map();
    for (const message of this.messageList) if (message.role !== 'request') last.set(message.thread, message.status);
    return [...last.values()].filter((status) => status === 'error').length;
  }

  // ---------- the workspace: the folder the resources lie in. Not a resource, and nothing a reader
  // starts from; another folder can be worked in from the menu of the header

  async workspaceOpen(dir) {
    // the input mode works in the input workspace alone: another folder is never opened as it
    if (this.mode !== 'main') throw new Error(t('Migration check input keeps everything in its own folder: another workspace is opened in the main mode.'));
    // a folder that is not a workspace yet becomes one
    const workspace = await apiCall('project/open', { dir }).catch(async () => (await apiCall('project/init', { dir, name: dir.split(/[\\/]/).filter(Boolean).pop() })).project);
    const root = this.root;
    runInAction(() => { this.workspacePut(workspace); this.historyList = []; this.forwardList = []; this.toolPathLast = {}; });
    this.go(root);
    await this.refresh();
  }

  // the row of a tree of the side panel a reader chose last (graph/side-diagram.js sideMemberRowOf): an
  // account chosen under its pool stays marked there while its page is shown
  sideRowChosen = '';

  sideRowChoose(rowKey) {
    this.sideRowChosen = rowKey ?? '';
  }

  // a row of a table of a page marked by the app, never by a click in the table: what was asked to be
  // shown there from elsewhere (an action of the overview of a database, shown in its details).
  // { table, key } or null; the page clears it when it is left
  rowShown = null;

  rowShow(table, key) {
    this.rowShown = table && key ? { table, key } : null;
  }

  rowShownOf(table) {
    return this.rowShown?.table === table ? this.rowShown.key : undefined;
  }

  sideToggle() {
    this.isSideShown = !this.isSideShown;
    if (!this.isNarrow) uiState.set('side.isShown', this.isSideShown);
  }

  // the panel over the page of a narrow window goes once it has been used
  sideOverlayClose() {
    if (this.isNarrow) this.isSideShown = false;
  }

  async refresh() {
    if (!this.projectRoot) return;
    const workspaceId = this.workspace?.id || this.workspace?.root || '';
    // each tool the executable holds reads its own resources (one holding the SQL tool alone asks
    // nothing of the migration); the tools working on databases share the base resources
    const has = (tool) => this.toolList.includes(tool);
    const isBase = this.toolList.some((tool) => TOOL[tool].isBaseShown);
    const listOf = (isAsked, name, empty) => (isAsked ? this.call(name).catch(() => empty) : Promise.resolve(empty));
    const [graphList, database, appConfig, message, connection, pool, api, plan, exec, migReport, diagram, sqlQuery, checkPlan, checkExec, file, inputResource] = await Promise.all([
      Promise.all(this.toolList.map((tool) => this.call(GRAPH_API_BY_TOOL[tool]).catch(() => GRAPH_EMPTY))),
      this.call('database/list').catch(() => ({ databaseList: [] })),
      this.call('app-config/get').catch(() => null),
      this.call('message/list').catch(() => ({ messageList: [] })),
      listOf(isBase, 'connection/list', { connectionList: [] }),
      listOf(isBase, 'pool/list', { poolList: [] }),
      isBase ? apiCall('api/system/list').catch(() => ({ apiList: [] })) : { apiList: [] },
      // the migration plans are read for the check tool too: a migration check plan may take its rules from one
      listOf(has('migration') || has('check'), 'mig-plan/list', { planList: [] }),
      listOf(has('migration'), 'mig-exec/list', { execList: [] }),
      listOf(has('migration'), 'mig-report/list', { reportList: [] }),
      listOf(has('migration'), 'diagram/list', { diagramList: [] }),
      listOf(has('sql2fetchxml'), 'sql2fetchxml/query/list', { queryList: [], groupList: [], tsqlList: [] }),
      listOf(has('check'), 'check/plan/list', { planList: [] }),
      listOf(has('check'), 'check/exec/list', { execList: [] }),
      // the files opened as External (doc/dmt_impl_file.md#in-the-app): what each is, whether it has changes not saved
      this.call('file/list').catch(() => ({ fileList: [] })),
      // the resources of Migration check input (the input mode alone holds them)
      listOf(has('check-input'), 'check-input/resource/list', { resourceList: [] }),
    ]);
    runInAction(() => {
      // a graph per tool, each with a root of its own; and all of them as one, a path found in the first tool holding it
      this.graphByTool = Object.fromEntries(this.toolList.map((tool, index) => [tool, new ResourceGraph(graphList[index])]));
      const seen = new Set();
      const nodeList = graphList.flatMap((graph) => graph.nodeList).filter((node) => !seen.has(node.path) && seen.add(node.path));
      const edgeSeen = new Set();
      const edgeList = graphList.flatMap((graph) => graph.edgeList).filter((edge) => { const key = `${edge.source}>${edge.target}>${edge.label}`; return !edgeSeen.has(key) && edgeSeen.add(key); });
      this.graph = new ResourceGraph({ nodeList, edgeList });
      this.graphWorkspaceId = workspaceId;
      this.refreshCount += 1;
      this.databaseList = database.databaseList;
      this.connectionList = connection.connectionList;
      this.apiList = api.apiList;
      this.poolList = pool.poolList;
      this.planList = plan.planList;
      this.execList = exec.execList;
      this.migReportList = migReport.reportList ?? [];
      this.diagramList = diagram.diagramList;
      this.sqlQueryList = sqlQuery.queryList;
      this.sqlGroupList = sqlQuery.groupList;
      this.sqlTsqlList = sqlQuery.tsqlList ?? [];
      this.checkPlanList = checkPlan.planList;
      this.checkExecList = checkExec.execList;
      this.fileList = file.fileList ?? [];
      this.inputResourceList = inputResource.resourceList ?? [];
      this.appConfigPut(appConfig);
      // the requests still running here are not in the log yet
      this.messageList = [...message.messageList, ...this.messageList.filter((one) => one.isPending)];
    });
  }

  // ---------- the files opened as External (doc/dmt_impl_file.md#in-the-app)

  // an open file by its id (a node of the graph says it as externalId)
  fileOf(id) {
    return this.fileList.find((one) => one.id === id) ?? null;
  }

  // the open file a path of the app lies in: the resource of the file, or what it holds (/database/{id}/canvas/{c})
  fileOfPath(path) {
    // a path the graph does not hold (a scene of a plan) is of the nearest path above it that it holds
    let known = String(path || '');
    while (known && known !== '/' && !this.graph.get(known)) known = known.slice(0, known.lastIndexOf('/')) || '/';
    const node = this.graph.chainOf(known).reverse().find((one) => one.isExternal && one.externalId);
    return node ? this.fileOf(node.externalId) : null;
  }

  fileListSet(list) {
    this.fileList = list ?? [];
  }

  // one open file read again (after a save, a discard), the rest as they are
  filePut(state) {
    if (!state?.id) return;
    const index = this.fileList.findIndex((one) => one.id === state.id);
    this.fileList = index < 0 ? [...this.fileList, state] : this.fileList.map((one, at) => (at === index ? state : one));
  }

  // the canvases of every database (each database answers its own with it)
  get canvasList() {
    return this.databaseList.flatMap((database) => database.canvasList || []);
  }

  get isAnyRunning() {
    return this.execList.some((one) => one.state === 'ongoing') || this.checkExecList.some((one) => one.state === 'ongoing');
  }
}

export const store = new AppStore();
