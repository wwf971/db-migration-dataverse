// The main process of the app (doc/dmt_impl_ui.md#the-start). It shows the window at once,
// on the renderer's own first paint (a title and the icon), and starts the backend beside it: a
// python it remembers or finds, running dmt serve on a free port of 127.0.0.1 with a token made
// here. The renderer asks where the backend is and waits for the answer; what the start is doing
// is told to it as it goes (dmt:status). The renderer is the same page a browser opens (frontend/),
// so the app adds only what a browser cannot do: choosing a folder, opening one in the file manager,
// a window of its own for the doc page.
//
// Source and builds inside a checkout share {repository}/data (doc/dmt_impl_ui.md#the-data-folder).
// Packaged resources: backend, frontend, react-doc-package.
const { app, BrowserWindow, dialog, ipcMain, nativeTheme, screen, shell } = require('electron');
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const readline = require('node:readline');
const { dataDirResolve } = require('./data-dir.js');
const { targetFind } = require('./app-target.js');

const isWindows = process.platform === 'win32';

// ---------- an error nobody caught

// Electron by itself shows such an error and goes on living. While the app starts there is no window
// yet, so what goes on living is a process nobody sees, holding the files of the build: the next
// build cannot replace them, and nothing says why. So an error before the first window is said, and
// the process ends. Once a window is there the error is said and the app goes on, as Electron has it.
let isWindowMade = false;
// the backend started beside the window, when there is one (below)
let backend = null;
process.on('uncaughtException', (error) => {
  const title = isWindowMade ? 'A JavaScript error occurred in the main process' : 'The app could not start';
  // DMT_ERROR_OUTPUT=stderr: a start nobody watches (a test, a script) has nobody to close a box
  if (process.env.DMT_ERROR_OUTPUT === 'stderr') console.error(`${title}\n${error?.stack || error}`);
  // what was said where it happened (the data folder) is not said twice
  else if (!error?.isShown) dialog.showErrorBox(title, error?.stack || String(error));
  if (isWindowMade) return;
  if (backend && !backend.killed) backend.kill();
  app.exit(1);
});

// ---------- the build target (doc/dmt_impl_build.md#build-targets)

// every target runs this same script: the targets as the build declared them, and which one this
// process is (app-target.js)
function targetListRead() {
  const builtFile = path.join(app.isPackaged ? path.join(process.resourcesPath, 'frontend') : path.join(__dirname, '..', 'frontend', 'dist'), 'app-target.json');
  // a packaged app carries no library: the build of the renderer wrote the targets beside it
  if (app.isPackaged) return JSON.parse(fs.readFileSync(builtFile, 'utf8'));
  return require('../script-build/app-target.js').appTargetListRead();
}

const TARGET_LIST = targetListRead();
const TARGET = targetFind(TARGET_LIST, { argv: process.argv, env: process.env, execPath: process.execPath, isPackaged: app.isPackaged });
// where a packaged app outside a checkout keeps the data folder on macOS and Linux: one place, whichever target runs
const USER_DATA_SHARED = app.getPath('userData');
// what the browser of a target keeps (its window, the language chosen) is its own; the first target keeps the folder it always had
if (TARGET !== TARGET_LIST[0]) app.setPath('userData', path.join(app.getPath('appData'), TARGET.exeName));
if (isWindows) app.setAppUserModelId(TARGET.appId);

const RESOURCE_DIR = app.isPackaged ? process.resourcesPath : path.join(__dirname, '..', '..');
const BACKEND_DIR = path.join(RESOURCE_DIR, 'backend');
const FRONTEND_DIST = app.isPackaged ? path.join(RESOURCE_DIR, 'frontend', 'index.html') : path.join(__dirname, '..', 'frontend', 'dist', 'index.html');
// the runner of react-doc's yaml utilities (doc/dmt_impl_yaml_text.md): the backend runs it with this
// app's own runtime (ELECTRON_RUN_AS_NODE=1), so a yaml file it writes keeps a person's comments
const YAML_RUNNER = app.isPackaged ? path.join(RESOURCE_DIR, 'yaml-runner', 'yaml-runner.cjs') : path.join(__dirname, '..', 'build', 'yaml-runner', 'yaml-runner.cjs');

// ---------- the data folder

function dataDirGet() {
  const dir = dataDirResolve({
    isPackaged: app.isPackaged,
    sourceRoot: path.resolve(__dirname, '..', '..'),
    executableDir: process.env.PORTABLE_EXECUTABLE_DIR || path.dirname(app.getPath('exe')),
    userDataDir: USER_DATA_SHARED,
    platform: process.platform,
    override: process.env.DMT_DATA_DIR,
  });
  try {
    fs.mkdirSync(dir, { recursive: true });
    fs.accessSync(dir, fs.constants.W_OK);
  } catch (error) {
    dialog.showErrorBox('Cannot open the data folder', `${dir}\n\n${error.message}\n\nCheck its permissions or set DMT_DATA_DIR.`);
    error.isShown = true;
    throw error;
  }
  return dir;
}

const DATA_DIR = dataDirGet();
const STATE_FILE = path.join(DATA_DIR, 'app-state.json');

function stateRead() {
  try {
    return JSON.parse(fs.readFileSync(STATE_FILE, 'utf8')) || {};
  } catch {
    return {};
  }
}

function stateWrite(patch) {
  try {
    const next = { ...stateRead(), ...patch };
    fs.writeFileSync(`${STATE_FILE}.tmp`, JSON.stringify(next, null, 1));
    fs.renameSync(`${STATE_FILE}.tmp`, STATE_FILE);
  } catch {
    // a state that cannot be kept is found again at the next start
  }
}

// ---------- the backend

let backendPromise = null;
let statusLast = { step: 'start', text: 'Starting…' };

function statusSet(step, text) {
  statusLast = { step, text };
  for (const window of BrowserWindow.getAllWindows()) window.webContents.send('dmt:status', statusLast);
}

// a python able to run the backend: 3.8 or later, with pyyaml, requests and openpyxl. DMT_PYTHON first, then
// what a machine usually has (the py launcher of Windows, python, python3). Answers
// { command, args, exe, version } or throws, saying what was found and what it lacks
const PYTHON_CHECK = [
  'import json, sys',
  'missing = []',
  'for name in ("yaml", "requests", "openpyxl"):',
  '    try: __import__(name)',
  '    except Exception: missing.append({"yaml": "pyyaml"}.get(name, name))',
  'print(json.dumps({"exe": sys.executable, "version": list(sys.version_info[:3]), "missing": missing}))',
].join('\n');

function pythonAsk(command, args) {
  return new Promise((resolve) => {
    let out = '';
    let child;
    try {
      child = spawn(command, [...args, '-c', PYTHON_CHECK], { windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'] });
    } catch {
      resolve(null);
      return;
    }
    const timer = setTimeout(() => { child.kill(); resolve(null); }, 10000);
    child.stdout.on('data', (chunk) => { out += chunk; });
    child.on('error', () => { clearTimeout(timer); resolve(null); });
    child.on('exit', (code) => {
      clearTimeout(timer);
      if (code !== 0 || !out) { resolve(null); return; }
      try {
        resolve(JSON.parse(out.trim().split(/\r?\n/).pop()));
      } catch {
        resolve(null);
      }
    });
  });
}

async function pythonFind() {
  const candidateList = [];
  if (process.env.DMT_PYTHON) candidateList.push([process.env.DMT_PYTHON, []]);
  if (isWindows) candidateList.push(['py', ['-3']], ['python', []], ['python3', []]);
  else candidateList.push(['python3', []], ['python', []], ['/usr/local/bin/python3', []], ['/opt/homebrew/bin/python3', []]);
  // asked side by side, taken in order
  const infoList = await Promise.all(candidateList.map(([command, args]) => pythonAsk(command, args)));
  const foundList = [];
  for (const [index, info] of infoList.entries()) {
    if (!info) continue;
    const [major, minor] = info.version;
    const isNew = major > 3 || (major === 3 && minor >= 8);
    const [command, args] = candidateList[index];
    if (isNew && info.missing.length === 0) return { command, args, exe: info.exe, version: info.version.join('.') };
    foundList.push({ ...info, isNew });
  }
  if (foundList.length === 0) throw new Error('No python was found. Install python 3.8 or later (python.org; on Windows tick "Add python.exe to PATH"), then: python -m pip install pyyaml requests openpyxl');
  const text = foundList.map((one) => `  ${one.exe} (${one.version.join('.')})${one.isNew ? '' : ' is older than 3.8'}${one.missing.length ? `, lacks ${one.missing.join(', ')}` : ''}`).join('\n');
  const usable = foundList.find((one) => one.isNew);
  const hint = usable ? `\n\nInstall what it lacks:\n  "${usable.exe}" -m pip install pyyaml requests openpyxl` : '\n\nInstall python 3.8 or later.';
  throw new Error(`No python could run the backend:\n${text}${hint}\n\n(DMT_PYTHON names a python to use.)`);
}

// DMT_BACKEND=rust: the Rust backend instead (rust-backend dmt serve, doc/dmt_impl_rust.md#passing-on), which answers
// what it has and passes the rest to a python backend it starts beside itself. It finds that python as this
// process does, remembering it in the same place (app-state.json), and says what its start does
const IS_RUST_BACKEND = process.env.DMT_BACKEND === 'rust';

// the Rust backend's executable: DMT_RUST_BACKEND, else the newest build of the checkout (target/release, target/debug)
function rustBackendFind() {
  if (process.env.DMT_RUST_BACKEND) return { command: process.env.DMT_RUST_BACKEND, args: [], exe: process.env.DMT_RUST_BACKEND, version: 'rust', isRust: true };
  const name = isWindows ? 'dmt.exe' : 'dmt';
  const candidateList = app.isPackaged ? [path.join(RESOURCE_DIR, name)] : ['release', 'debug'].map((profile) => path.join(__dirname, '..', '..', 'target', profile, name));
  const found = candidateList.filter((file) => fs.existsSync(file)).sort((one, two) => fs.statSync(two).mtimeMs - fs.statSync(one).mtimeMs)[0];
  if (!found) throw new Error(`DMT_BACKEND=rust: the Rust backend is not built (cargo build -p dmt-backend), none of:\n${candidateList.join('\n')}\n(DMT_RUST_BACKEND names it.)`);
  return { command: found, args: [], exe: found, version: 'rust', isRust: true };
}

function backendSpawn(python) {
  const token = crypto.randomBytes(24).toString('hex');
  const argv = python.isRust ? ['serve', '--port', '0', '--token', token] : [...python.args, '-m', 'dmt', 'serve', '--port', '0', '--token', token];
  return new Promise((resolve, reject) => {
    let info = null;
    let errorText = '';
    let child;
    try {
      child = spawn(python.command, argv, {
        cwd: BACKEND_DIR,
        env: {
          ...process.env, PYTHONUTF8: '1', DMT_DATA_DIR: DATA_DIR, DMT_VIEWER_DIR: path.join(path.dirname(FRONTEND_DIST), 'viewer'),
          DMT_NODE_RUNTIME: process.env.DMT_NODE_RUNTIME || process.execPath, DMT_YAML_RUNNER: process.env.DMT_YAML_RUNNER || YAML_RUNNER,
          PYTHONPATH: BACKEND_DIR + (process.env.PYTHONPATH ? path.delimiter + process.env.PYTHONPATH : ''),
          // the python package the Rust backend passes to (DMT_BACKEND=rust)
          DMT_BACKEND_DIR: BACKEND_DIR,
        },
        stdio: ['ignore', 'pipe', 'pipe'],
        windowsHide: true,
      });
    } catch (error) {
      reject(error);
      return;
    }
    const timer = setTimeout(() => { child.kill(); reject(new Error(`the backend did not say it was ready within 30 s\n${errorText}`)); }, 30000);
    readline.createInterface({ input: child.stdout }).on('line', (line) => {
      try {
        const event = JSON.parse(line);
        // the Rust backend says what its start does (looking for python, starting it)
        if (event.event === 'status' && event.step) statusSet(event.step, event.text);
        if (event.event === 'ready') {
          clearTimeout(timer);
          backend = child;
          info = { url: event.url, token, python: event.python || `${python.exe} (${python.version})`, dataDir: DATA_DIR };
          resolve(info);
        }
      } catch {
        // a line that is not an event
      }
    });
    child.stderr.on('data', (chunk) => {
      errorText = (errorText + chunk).slice(-2000);
      process.stderr.write(`[dmt] ${chunk}`);
    });
    child.on('error', (error) => { clearTimeout(timer); reject(error); });
    child.on('exit', (code) => {
      clearTimeout(timer);
      if (!info) reject(new Error(`the backend ended at once (code ${code}), with ${python.exe}:\n${errorText}`));
      else if (backend === child) { backend = null; backendPromise = null; }
    });
  });
}

// the python that ran the backend last time is tried as it is, without being asked again: the
// start then costs one process. When it no longer runs the backend, a python is looked for
async function backendStart() {
  if (IS_RUST_BACKEND) {
    statusSet('backend', 'Starting the backend…');
    return backendSpawn(rustBackendFind());
  }
  const remembered = stateRead().python;
  if (remembered && !process.env.DMT_PYTHON) {
    statusSet('backend', 'Starting the backend…');
    try {
      return await backendSpawn(remembered);
    } catch {
      stateWrite({ python: null });
    }
  }
  statusSet('python', 'Looking for python…');
  const python = await pythonFind();
  statusSet('backend', 'Starting the backend…');
  const info = await backendSpawn(python);
  stateWrite({ python });
  return info;
}

function backendEnsure() {
  if (!backendPromise) {
    backendPromise = backendStart().then(
      (info) => { statusSet('ready', 'Ready'); return info; },
      (error) => { backendPromise = null; statusSet('error', error.message); throw error; },
    );
    backendPromise.catch(() => {});
  }
  return backendPromise;
}

// ---------- the window

// the height and the colors of the header line of the page (frontend/src/view/Header.jsx)
const HEADER_HEIGHT = 40;
const titleBarOverlayGet = () => (nativeTheme.shouldUseDarkColors
  ? { color: '#0d0d0d', symbolColor: '#ebebeb', height: HEADER_HEIGHT }
  : { color: '#ebebeb', symbolColor: '#0a0a0a', height: HEADER_HEIGHT });

// the small window of the start (frontend/splash.html): the icon, the name, what the start is
// doing. It is the only window until the landing page is ready
let splash = null;
function splashCreate() {
  splash = new BrowserWindow({
    width: 380,
    height: 250,
    frame: false,
    resizable: false,
    maximizable: false,
    fullscreenable: false,
    center: true,
    show: false,
    title: TARGET.name,
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#121212' : '#f5f5f5',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), additionalArguments: [`--dmt-target=${TARGET.id}`], contextIsolation: true, nodeIntegration: false },
  });
  splash.once('ready-to-show', () => splash?.show());
  splash.on('closed', () => { splash = null; });
  const url = process.env.DMT_FRONTEND_URL;
  if (url) splash.loadURL(new URL('splash.html', url).href);
  else splash.loadFile(path.join(path.dirname(FRONTEND_DIST), 'splash.html'));
}

// the sign-in of Microsoft opens in a small window of the app; the doc page in a window of the
// app; any other link in the browser
const SIGNIN_URL = /^https:\/\/((www\.)?microsoft\.com\/(devicelogin|link)|login\.microsoftonline\.com\/|login\.microsoft\.com\/|aka\.ms\/devicelogin)/;

// ---------- the size and place of the window, remembered (doc/dmt_impl_config.md#remembered-state)

// The shape the app was left in is kept by the backend (ui-state.json of the data folder), written as
// the page reports it. The window is made before the backend runs, so its size is read from the file
// here, once; a window that would stand off every screen (a screen unplugged since) takes the default
const WINDOW_DEFAULT = { width: 1440, height: 920 };

function windowBoundsRead() {
  let bounds = null;
  try {
    bounds = JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'ui-state.json'), 'utf8'))?.targetById?.[TARGET.id]?.window ?? null;
  } catch {
    return null;
  }
  if (!bounds || ![bounds.x, bounds.y, bounds.width, bounds.height].every(Number.isFinite)) return null;
  // seen when a good part of its title line is on a screen
  const isSeen = screen.getAllDisplays().some(({ workArea: area }) => bounds.x + bounds.width - 120 > area.x && bounds.x + 120 < area.x + area.width && bounds.y >= area.y - 8 && bounds.y + 40 < area.y + area.height);
  return isSeen ? bounds : null;
}

// what the page is told of the window when it changes: the size it has when not maximized, and
// whether it is; the page writes it with the rest of the shape. Told a moment after the last change
function windowBoundsReport(window) {
  let timer = null;
  const report = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (window.isDestroyed() || window.isMinimized() || window.isFullScreen()) return;
      const { x, y, width, height } = window.getNormalBounds();
      window.webContents.send('dmt:window-bounds', { x, y, width, height, isMaximized: window.isMaximized() });
    }, 300);
  };
  for (const name of ['resize', 'move', 'maximize', 'unmaximize']) window.on(name, report);
  window.on('closed', () => clearTimeout(timer));
}

// Closing: the page writes what it has not written yet (the last size of the window among it), then
// the window closes. A page that does not answer in a moment does not keep it open
function windowCloseAfterFlush(window) {
  let isFlushed = false;
  window.on('close', (event) => {
    if (isFlushed || window.webContents.isCrashed()) return;
    event.preventDefault();
    const close = () => { if (isFlushed) return; isFlushed = true; ipcMain.removeListener('dmt:flushed', onFlushed); if (!window.isDestroyed()) window.close(); };
    const onFlushed = (flushEvent) => { if (flushEvent.sender === window.webContents) close(); };
    ipcMain.on('dmt:flushed', onFlushed);
    const { x, y, width, height } = window.getNormalBounds();
    window.webContents.send('dmt:flush', { window: { x, y, width, height, isMaximized: window.isMaximized() } });
    setTimeout(close, 1500);
  });
}

// isShown false: created behind the small window of the start, shown when its page says it is
// ready (dmt:ready), or after a while whatever happened, so the app never stays hidden
let windowMain = null;
let windowMaximizePending = false;
function windowCreate({ isShown = true } = {}) {
  const bounds = windowBoundsRead();
  const window = new BrowserWindow({
    ...(bounds ? { x: bounds.x, y: bounds.y, width: bounds.width, height: bounds.height } : WINDOW_DEFAULT),
    show: isShown,
    title: TARGET.name,
    autoHideMenuBar: true,
    // no title bar of the system: the header line of the page is the title bar, and holds the
    // controls of the app (doc/dmt_impl_ui.md#the-header-line). The buttons of the window are the
    // system's, drawn over its right end (Windows) or its left end (macOS)
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'hidden',
    ...(process.platform === 'darwin' ? {} : { titleBarOverlay: titleBarOverlayGet() }),
    // the color of the page, so nothing flashes before its first paint
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#121212' : '#f5f5f5',
    // the page loads and starts at full speed while the window is not shown yet
    webPreferences: { preload: path.join(__dirname, 'preload.js'), additionalArguments: [`--dmt-target=${TARGET.id}`], contextIsolation: true, nodeIntegration: false, webviewTag: false, backgroundThrottling: false },
  });
  windowMain = window;
  isWindowMade = true;
  window.on('closed', () => { if (windowMain === window) windowMain = null; });
  // maximize() also shows a window: one made hidden behind the small window of the start is
  // maximized when it is revealed (windowReveal), not before its page is ready
  if (bounds?.isMaximized) {
    if (isShown) window.maximize();
    else windowMaximizePending = true;
  }
  windowBoundsReport(window);
  windowCloseAfterFlush(window);
  if (process.platform !== 'darwin') {
    const overlayApply = () => { if (!window.isDestroyed()) window.setTitleBarOverlay(titleBarOverlayGet()); };
    nativeTheme.on('updated', overlayApply);
    window.on('closed', () => nativeTheme.removeListener('updated', overlayApply));
  }
  if (!isShown) {
    const timer = setTimeout(windowReveal, 30000);
    window.on('closed', () => clearTimeout(timer));
    window.webContents.on('did-fail-load', windowReveal);
    window.webContents.on('render-process-gone', windowReveal);
  }
  const url = process.env.DMT_FRONTEND_URL;
  if (url) window.loadURL(url);
  else window.loadFile(FRONTEND_DIST);
  window.webContents.setWindowOpenHandler(({ url: target, frameName }) => {
    // a part of the page shown in a window of its own (a C# program: frontend/src/view/Tsql2CsharpWindow.jsx):
    // an empty window the page draws into itself, with the frame of the system, not a child of this one
    if (frameName === 'dmt-csharp' && (target === 'about:blank' || target === '')) {
      return { action: 'allow', overrideBrowserWindowOptions: { title: TARGET.name, frame: true, titleBarStyle: 'default', titleBarOverlay: false, autoHideMenuBar: true, backgroundColor: nativeTheme.shouldUseDarkColors ? '#121212' : '#f5f5f5', minWidth: 420, minHeight: 320 } };
    }
    if (/^https?:\/\/localhost:\d+\//.test(target)) return { action: 'allow' };
    if (SIGNIN_URL.test(target)) return { action: 'allow', overrideBrowserWindowOptions: { width: 520, height: 720, title: 'Sign in', parent: window, titleBarStyle: 'default', titleBarOverlay: false, autoHideMenuBar: true, webPreferences: { contextIsolation: true, nodeIntegration: false } } };
    shell.openExternal(target);
    return { action: 'deny' };
  });
  return window;
}

function windowReveal() {
  if (windowMain && !windowMain.isDestroyed() && !windowMain.isVisible()) {
    if (windowMaximizePending) windowMain.maximize();
    windowMain.show();
  }
  windowMaximizePending = false;
  if (splash && !splash.isDestroyed()) splash.close();
}
ipcMain.on('dmt:ready', windowReveal);

// what the main process answers the page: { code, message, data } as every answer of the tool
// (doc/dmt_impl_api.md), code 0 with what the handler returned as data, -1 with the message of what it
// threw. so nothing a handler does reaches the page as a rejected invoke or in a shape of its own
const ipcAnswer = (handle) => async (...argList) => {
  try {
    return { code: 0, message: '', data: (await handle(...argList)) ?? null };
  } catch (error) {
    return { code: -1, message: String(error?.message ?? error), data: null };
  }
};

// answers once the backend is ready: data { url, token, python, dataDir }; a failure of the start is the message
ipcMain.handle('dmt:backend', ipcAnswer(() => backendEnsure()));
// data { step, text }: what the start is doing
ipcMain.handle('dmt:status', ipcAnswer(() => statusLast));
// data { path }: the folder chosen, null when the dialog was cancelled
ipcMain.handle('dmt:folder-pick', ipcAnswer(async (event, option = {}) => {
  const answer = await dialog.showOpenDialog({ properties: ['openDirectory', 'createDirectory'], title: option.title || 'Choose a folder', defaultPath: option.defaultPath });
  return { path: answer.canceled ? null : answer.filePaths[0] };
}));
// data { path }: a file chosen, null when the dialog was cancelled (doc/dmt_impl_file.md#in-the-app)
const filterListOf = (option) => (Array.isArray(option?.filterList) ? option.filterList.filter((one) => one && one.name && Array.isArray(one.extensions)) : []);
ipcMain.handle('dmt:file-open-pick', ipcAnswer(async (event, option = {}) => {
  const answer = await dialog.showOpenDialog({ properties: ['openFile'], title: option.title || 'Choose a file', defaultPath: option.defaultPath, filters: filterListOf(option) });
  return { path: answer.canceled ? null : answer.filePaths[0] };
}));
// data { path }: where to save, null when the dialog was cancelled; the system asks before a file is replaced
ipcMain.handle('dmt:file-save-pick', ipcAnswer(async (event, option = {}) => {
  const answer = await dialog.showSaveDialog({ title: option.title || 'Save as', defaultPath: option.defaultPath, filters: filterListOf(option) });
  return { path: answer.canceled ? null : answer.filePath };
}));
// a folder or a file opened by the system: what the system says when it cannot is the message
ipcMain.handle('dmt:path-open', ipcAnswer(async (event, target) => {
  const failure = await shell.openPath(String(target));
  if (failure) throw new Error(failure);
  return null;
}));

// the backend starts while Electron does: it needs nothing of it
backendEnsure();
app.whenReady().then(() => {
  splashCreate();
  windowCreate({ isShown: false });
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) windowCreate();
  });
});

// closing the small window of the start before the app is shown gives the start up
app.on('window-all-closed', () => app.quit());
// the backend goes with the app; an execution it started is a process of its own and goes on
app.on('quit', () => {
  if (backend && !backend.killed) backend.kill();
});
