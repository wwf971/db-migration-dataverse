// The state of the app (doc/dmt_impl_ui.md#the-store): the workspace, its resources as the
// backend answered them last (their graph, and the lists the pages show), the path shown and where
// the reader was before, what is being done. The backend is the truth: after a write everything is
// read again, never patched here.
import { makeAutoObservable, observable, runInAction } from 'mobx';
import { apiCall, backendGet } from './api.js';
import { language, t } from './i18n.js';
import { ResourceGraph, pathNormalize, pathRead } from './resource.js';
import { target } from './target.js';
import { uiState } from './ui-state.js';
import { TOOL, toolOfPath } from './tool.js';

// below this width the side panel is folded by default and opens over the page
export const NARROW_QUERY = '(max-width: 959.95px)';

function narrowMedia() {
  try {
    return window.matchMedia?.(NARROW_QUERY) ?? null;
  } catch {
    return null;
  }
}

// the path of the address, when it is of a tool this executable holds; else the landing page of its first tool
const hashPathGet = () => {
  const path = pathNormalize(window.location.hash.replace(/^#/, ''));
  return target.toolList.includes(toolOfPath(path)) ? path : TOOL[target.toolList[0]].root;
};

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
  // the tools this executable holds (target.js), and where the reader was in each when it was left
  toolList = target.toolList;
  toolPathLast = {};
  graph = new ResourceGraph();
  databaseList = [];
  connectionList = [];
  poolList = [];
  apiList = [];
  // the migration (doc/dmt_core.md): its schemas, plans, executions, and the diagrams explaining anything
  schemaList = [];
  planList = [];
  execList = [];
  diagramList = [];
  // the config of the workspace (doc/dmt_core_config.md): { value, sourceByKey, layerList, declareList, problemList }
  appConfig = null;
  // the queries kept by the tool SQL to FetchXML, their groups, the T-SQL texts they take their text from (sql2fetchxml-store.js works on them)
  sqlQueryList = [];
  sqlGroupList = [];
  sqlTsqlList = [];
  methodInfo = null;
  busy = {};
  notice = null;
  // the form open over the page: { name, param } (view/Dialog.jsx)
  dialog = null;
  // the messages of the workspace as the backend keeps them, oldest first (view/Message.jsx), with
  // those of requests still running; the panel of them: { target, isAll } or null
  messageList = [];
  messagePanel = null;
  // counts the times everything was read again: a page holding more of a resource reads it again too
  refreshCount = 0;

  constructor() {
    makeAutoObservable(this, { graph: observable.ref, messageList: observable.ref }, { autoBind: true });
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

  // the tool shown: the one the path is of (tool.js)
  get tool() {
    return toolOfPath(this.path);
  }

  // a value of the config of the workspace: its final value, else the default the backend declared
  configValue(key) {
    return this.appConfig?.value?.[key];
  }

  // the example left out (config example.isHidden): what a drawing of the resources shows, the side
  // panel and the overview. The graph itself keeps everything, so a path to an example still opens it
  get graphShown() {
    if (!this.configValue('example.isHidden')) return this.graph;
    const kept = this.graph.nodeList.filter((node) => !node.isExample);
    // a collection counts what it shows: "6 connections" of which 6 are examples says "0 connections"
    const nodeList = kept.map((node) => {
      if (!node.isCollection) return node;
      const count = kept.filter((one) => one.parent === node.path && !one.isCollection).length;
      return { ...node, text: countTextSet(node.text, count) };
    });
    const pathSet = new Set(nodeList.map((node) => node.path));
    return new ResourceGraph({ nodeList, edgeList: this.graph.edgeList.filter((edge) => pathSet.has(edge.source) && pathSet.has(edge.target)) });
  }

  // a list of resources as shown: without the example when it is hidden
  listShown(list) {
    return this.configValue('example.isHidden') ? list.filter((one) => !one.isExample) : list;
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

  // the graph of one tool alone: its resources and the uses between them. The graph of the store holds
  // every tool (one root each); a drawing of everything of a tool, like the overview, takes its own
  // (without the example when it is hidden)
  graphOf(tool) {
    const nodeList = this.graphShown.nodeList.filter((node) => toolOfPath(node.path) === tool);
    const pathSet = new Set(nodeList.map((node) => node.path));
    return new ResourceGraph({ nodeList, edgeList: this.graph.edgeList.filter((edge) => pathSet.has(edge.source) && pathSet.has(edge.target)) });
  }

  // the landing page of the tool shown
  get root() {
    return TOOL[this.tool].root;
  }

  // another tool of the app: where the reader left it, else its landing page
  toolGo(id) {
    if (id !== this.tool && this.toolList.includes(id)) this.go(this.toolPathLast[id] ?? TOOL[id].root);
  }

  pathEnter(path) {
    this.toolPathLast = { ...this.toolPathLast, [this.tool]: this.path };
    this.historyList = [...this.historyList.slice(-49), this.path];
    this.forwardList = [];
    this.path = path;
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
    this.path = path;
    window.history.replaceState(null, '', `#${path}`);
  }

  back() {
    if (this.historyList.length === 0) return;
    this.forwardList = [this.path, ...this.forwardList];
    this.path = this.historyList[this.historyList.length - 1];
    this.historyList = this.historyList.slice(0, -1);
    window.location.hash = `#${this.path}`;
  }

  forward() {
    if (this.forwardList.length === 0) return;
    this.historyList = [...this.historyList, this.path];
    [this.path] = this.forwardList;
    this.forwardList = this.forwardList.slice(1);
    window.location.hash = `#${this.path}`;
  }

  get pathUp() {
    if (this.path === this.root) return null;
    return this.graph.get(this.path)?.parent ?? pathNormalize(this.path.split('/').slice(0, -1).join('/'));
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
      const [methodInfo, workspace] = await Promise.all([apiCall('connection/method/list').catch(() => null), apiCall('home/workspace')]);
      runInAction(() => { this.methodInfo = methodInfo; this.workspace = workspace; this.projectRoot = workspace.root; });
      await this.refresh();
    } catch (error) {
      // nothing to show without the resources: the page says why, with a button to try again
      runInAction(() => { this.isBackendUp = false; this.backendError = `The backend runs, but the resources could not be read: ${error.message}`; });
    }
    runInAction(() => { this.isReady = true; });
  }

  // an api of the workspace
  async call(name, param = {}, option = {}) {
    const full = option.isProjectless ? param : { project: this.projectRoot, ...param };
    return apiCall(name, full);
  }

  async run(key, fn, success) {
    this.busy = { ...this.busy, [key]: true };
    try {
      const out = await fn();
      if (success) this.noticeSet('success', typeof success === 'function' ? success(out) : success);
      return out;
    } catch (error) {
      this.noticeSet('error', error.message);
      return undefined;
    } finally {
      runInAction(() => { const next = { ...this.busy }; delete next[key]; this.busy = next; });
    }
  }

  noticeSet(tone, text) {
    this.notice = { tone, text: t(text), time: Date.now() };
    const time = this.notice.time;
    // an error stays until it is closed; a success goes by itself
    if (tone !== 'error') setTimeout(() => runInAction(() => { if (this.notice?.time === time) this.notice = null; }), 3500);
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
      this.noticeSet('error', error.message);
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
    // a folder that is not a workspace yet becomes one
    const workspace = await apiCall('project/open', { dir }).catch(async () => (await apiCall('project/init', { dir, name: dir.split(/[\\/]/).filter(Boolean).pop() })).project);
    const root = this.root;
    runInAction(() => { this.workspace = workspace; this.projectRoot = workspace.root; this.historyList = []; this.forwardList = []; this.toolPathLast = {}; });
    this.go(root);
    await this.refresh();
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
    // each tool the executable holds reads its own resources: one that holds the SQL tool alone asks nothing of the migration
    const isMigration = this.toolList.includes('migration');
    const isSql = this.toolList.includes('sql2fetchxml');
    const [sqlGraph, sqlQuery] = await Promise.all([
      isSql ? this.call('sql2fetchxml/graph').catch(() => ({ nodeList: [], edgeList: [] })) : { nodeList: [], edgeList: [] },
      isSql ? this.call('sql2fetchxml/query/list').catch(() => ({ queryList: [], groupList: [], tsqlList: [] })) : { queryList: [], groupList: [], tsqlList: [] },
    ]);
    if (!isMigration) {
      const [database, message, appConfig] = await Promise.all([this.call('database/list').catch(() => ({ databaseList: [] })), this.call('message/list').catch(() => ({ messageList: [] })),
        this.call('app-config/get').catch(() => null)]);
      runInAction(() => {
        this.graph = new ResourceGraph(sqlGraph);
        this.refreshCount += 1;
        this.databaseList = database.databaseList;
        this.sqlQueryList = sqlQuery.queryList;
        this.sqlGroupList = sqlQuery.groupList;
        this.sqlTsqlList = sqlQuery.tsqlList ?? [];
        this.appConfigPut(appConfig);
        this.messageList = [...message.messageList, ...this.messageList.filter((one) => one.isPending)];
      });
      return;
    }
    const [graph, database, connection, api, schema, plan, exec, diagram, appConfig, message, pool] = await Promise.all([
      this.call('project/graph').catch(() => ({ nodeList: [], edgeList: [] })),
      this.call('database/list').catch(() => ({ databaseList: [] })),
      this.call('connection/list').catch(() => ({ connectionList: [] })),
      apiCall('api/system/list').catch(() => ({ apiList: [] })),
      this.call('mig-schema/list').catch(() => ({ schemaList: [] })),
      this.call('mig-plan/list').catch(() => ({ planList: [] })),
      this.call('mig-exec/list').catch(() => ({ execList: [] })),
      this.call('diagram/list').catch(() => ({ diagramList: [] })),
      this.call('app-config/get').catch(() => null),
      this.call('message/list').catch(() => ({ messageList: [] })),
      this.call('pool/list').catch(() => ({ poolList: [] })),
    ]);
    runInAction(() => {
      // one graph of two roots: the resources of the migration under /, those of the SQL tool under its own
      this.graph = new ResourceGraph({ nodeList: [...graph.nodeList, ...sqlGraph.nodeList], edgeList: [...graph.edgeList, ...sqlGraph.edgeList] });
      this.sqlQueryList = sqlQuery.queryList;
      this.sqlGroupList = sqlQuery.groupList;
      this.sqlTsqlList = sqlQuery.tsqlList ?? [];
      this.refreshCount += 1;
      this.databaseList = database.databaseList;
      this.connectionList = connection.connectionList;
      this.apiList = api.apiList;
      this.poolList = pool.poolList;
      this.schemaList = schema.schemaList;
      this.planList = plan.planList;
      this.execList = exec.execList;
      this.diagramList = diagram.diagramList;
      this.appConfigPut(appConfig);
      // the requests still running here are not in the log yet
      this.messageList = [...message.messageList, ...this.messageList.filter((one) => one.isPending)];
    });
  }

  // the canvases of every database (each database answers its own with it)
  get canvasList() {
    return this.databaseList.flatMap((database) => database.canvasList || []);
  }

  get isAnyRunning() {
    return this.execList.some((one) => one.state === 'ongoing');
  }
}

export const store = new AppStore();
