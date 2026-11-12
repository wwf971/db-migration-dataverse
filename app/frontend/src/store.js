// The state of the app (doc/dmt_impl_ui.md#the-store): the workspace, its resources as the
// backend answered them last (their graph, and the lists the pages show), the path shown and where
// the reader was before, what is being done. The backend is the truth: after a write everything is
// read again, never patched here.
import { makeAutoObservable, observable, runInAction } from 'mobx';
import { apiCall, backendGet } from './api.js';
import { t } from './i18n.js';
import { ResourceGraph, pathNormalize, pathRead } from './resource.js';

function sideShownRead() {
  try {
    return window.localStorage.getItem('dmt.side') !== '0';
  } catch {
    return true;
  }
}

// below this width the side panel is folded by default and opens over the page
export const NARROW_QUERY = '(max-width: 959.95px)';

function narrowMedia() {
  try {
    return window.matchMedia?.(NARROW_QUERY) ?? null;
  } catch {
    return null;
  }
}

const hashPathGet = () => pathNormalize(window.location.hash.replace(/^#/, ''));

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
  // what a wide window shows is remembered; a narrow one starts folded every time
  isSideShown = !this.isNarrow && sideShownRead();
  path = hashPathGet();
  historyList = [];
  forwardList = [];
  graph = new ResourceGraph();
  databaseList = [];
  connectionList = [];
  poolList = [];
  apiList = [];
  planList = [];
  executionList = [];
  schema = null;
  methodInfo = null;
  docServer = null;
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
      this.isSideShown = !event.matches && sideShownRead();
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

  pathEnter(path) {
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
    if (this.path === '/') return null;
    return this.graph.get(this.path)?.parent ?? pathNormalize(this.path.split('/').slice(0, -1).join('/'));
  }

  // ---------- the start

  async start() {
    const unlisten = window.dmtApp?.onStatus?.((status) => runInAction(() => { this.startStatus = status.text; }));
    window.dmtApp?.status?.().then((status) => runInAction(() => { if (this.isBackendUp === null) this.startStatus = status.text; }));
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
    runInAction(() => { this.workspace = workspace; this.projectRoot = workspace.root; this.historyList = []; this.forwardList = []; });
    this.go('/');
    await this.refresh();
  }

  sideToggle() {
    this.isSideShown = !this.isSideShown;
    if (this.isNarrow) return;
    try {
      window.localStorage.setItem('dmt.side', this.isSideShown ? '1' : '0');
    } catch {
      // not remembered
    }
  }

  // the panel over the page of a narrow window goes once it has been used
  sideOverlayClose() {
    if (this.isNarrow) this.isSideShown = false;
  }

  async refresh() {
    if (!this.projectRoot) return;
    const [graph, database, connection, api, plan, execution, schema, docServer, message, pool] = await Promise.all([
      this.call('project/graph').catch(() => ({ nodeList: [], edgeList: [] })),
      this.call('database/list').catch(() => ({ databaseList: [] })),
      this.call('connection/list').catch(() => ({ connectionList: [] })),
      apiCall('api/system/list').catch(() => ({ apiList: [] })),
      this.call('plan/list').catch(() => ({ planList: [] })),
      this.call('execution/list').catch(() => ({ executionList: [] })),
      this.call('schema/get').catch((error) => ({ error: error.message })),
      this.call('doc/server/status').catch(() => null),
      this.call('message/list').catch(() => ({ messageList: [] })),
      this.call('pool/list').catch(() => ({ poolList: [] })),
    ]);
    runInAction(() => {
      this.graph = new ResourceGraph(graph);
      this.refreshCount += 1;
      this.databaseList = database.databaseList;
      this.connectionList = connection.connectionList;
      this.apiList = api.apiList;
      this.poolList = pool.poolList;
      this.planList = plan.planList;
      this.executionList = execution.executionList;
      this.schema = schema;
      this.docServer = docServer;
      // the requests still running here are not in the log yet
      this.messageList = [...message.messageList, ...this.messageList.filter((one) => one.isPending)];
    });
  }

  // the canvases of every database (each database answers its own with it)
  get canvasList() {
    return this.databaseList.flatMap((database) => database.canvasList || []);
  }

  get isAnyRunning() {
    return this.executionList.some((one) => one.status === 'running');
  }
}

export const store = new AppStore();
