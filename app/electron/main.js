// The main process of the app (doc/dmt_impl_ui.md#the-start). It shows the window at once,
// on the renderer's own first paint (a title and the icon), and starts the backend beside it: a
// python it remembers or finds, running dmt serve on a free port of 127.0.0.1 with a token made
// here. The renderer asks where the backend is and waits for the answer; what the start is doing
// is told to it as it goes (dmt:status). The renderer is the same page a browser opens (frontend/),
// so the app adds only what a browser cannot do: choosing a folder, opening one in the file manager,
// a window of its own for the doc page.
//
// From the source:  ../backend, ../frontend/dist (or DMT_FRONTEND_URL), data in ./data
// Packaged:         resources/backend, resources/frontend, resources/react-doc-package; the data folder
//                   beside the folder of the build (doc/dmt_impl_ui.md#the-data-folder)
const { app, BrowserWindow, dialog, ipcMain, nativeTheme, shell } = require('electron');
const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const readline = require('node:readline');

const isWindows = process.platform === 'win32';
const RESOURCE_DIR = app.isPackaged ? process.resourcesPath : path.join(__dirname, '..', '..');
const BACKEND_DIR = path.join(RESOURCE_DIR, 'backend');
const FRONTEND_DIST = app.isPackaged ? path.join(RESOURCE_DIR, 'frontend', 'index.html') : path.join(__dirname, '..', 'frontend', 'dist', 'index.html');

// ---------- the data folder

// what a new build must never replace: beside the folder of the build on Windows (the folder build
// and the portable file share it), the app's own folder elsewhere, ./data from the source.
// DMT_DATA_DIR names another. A place that cannot be written gives way to the app's own folder
function dataDirGet() {
  const candidateList = [];
  if (process.env.DMT_DATA_DIR) candidateList.push(path.resolve(process.env.DMT_DATA_DIR));
  else if (!app.isPackaged) candidateList.push(path.join(__dirname, '..', 'data'));
  else if (isWindows) candidateList.push(path.join(process.env.PORTABLE_EXECUTABLE_DIR || path.dirname(app.getPath('exe')), '..', 'data'));
  candidateList.push(path.join(app.getPath('userData'), 'data'));
  for (const dir of candidateList) {
    try {
      fs.mkdirSync(dir, { recursive: true });
      fs.accessSync(dir, fs.constants.W_OK);
      return dir;
    } catch {
      // the next one
    }
  }
  return candidateList[candidateList.length - 1];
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

let backend = null;
let backendPromise = null;
let statusLast = { step: 'start', text: 'Starting…' };

function statusSet(step, text) {
  statusLast = { step, text };
  for (const window of BrowserWindow.getAllWindows()) window.webContents.send('dmt:status', statusLast);
}

// a python able to run the backend: 3.8 or later, with pyyaml and requests. DMT_PYTHON first, then
// what a machine usually has (the py launcher of Windows, python, python3). Answers
// { command, args, exe, version } or throws, saying what was found and what it lacks
const PYTHON_CHECK = [
  'import json, sys',
  'missing = []',
  'for name in ("yaml", "requests"):',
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
  if (foundList.length === 0) throw new Error('No python was found. Install python 3.8 or later (python.org; on Windows tick "Add python.exe to PATH"), then: python -m pip install pyyaml requests');
  const text = foundList.map((one) => `  ${one.exe} (${one.version.join('.')})${one.isNew ? '' : ' is older than 3.8'}${one.missing.length ? `, lacks ${one.missing.join(', ')}` : ''}`).join('\n');
  const usable = foundList.find((one) => one.isNew);
  const hint = usable ? `\n\nInstall what it lacks:\n  "${usable.exe}" -m pip install pyyaml requests` : '\n\nInstall python 3.8 or later.';
  throw new Error(`No python could run the backend:\n${text}${hint}\n\n(DMT_PYTHON names a python to use.)`);
}

function backendSpawn(python) {
  const token = crypto.randomBytes(24).toString('hex');
  const argv = [...python.args, '-m', 'dmt', 'serve', '--port', '0', '--token', token];
  return new Promise((resolve, reject) => {
    let info = null;
    let errorText = '';
    let child;
    try {
      child = spawn(python.command, argv, {
        cwd: BACKEND_DIR,
        env: { ...process.env, PYTHONUTF8: '1', DMT_DATA_DIR: DATA_DIR, PYTHONPATH: BACKEND_DIR + (process.env.PYTHONPATH ? path.delimiter + process.env.PYTHONPATH : '') },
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
        if (event.event === 'ready') {
          clearTimeout(timer);
          backend = child;
          info = { url: event.url, token, python: `${python.exe} (${python.version})`, dataDir: DATA_DIR };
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
    title: 'DB Migration Tool',
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#121212' : '#f5f5f5',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false },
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

// isShown false: created behind the small window of the start, shown when its page says it is
// ready (dmt:ready), or after a while whatever happened, so the app never stays hidden
let windowMain = null;
function windowCreate({ isShown = true } = {}) {
  const window = new BrowserWindow({
    width: 1440,
    height: 920,
    show: isShown,
    title: 'DB Migration Tool',
    autoHideMenuBar: true,
    // no title bar of the system: the header line of the page is the title bar, and holds the
    // controls of the app (doc/dmt_impl_ui.md#the-header-line). The buttons of the window are the
    // system's, drawn over its right end (Windows) or its left end (macOS)
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'hidden',
    ...(process.platform === 'darwin' ? {} : { titleBarOverlay: titleBarOverlayGet() }),
    // the color of the page, so nothing flashes before its first paint
    backgroundColor: nativeTheme.shouldUseDarkColors ? '#121212' : '#f5f5f5',
    // the page loads and starts at full speed while the window is not shown yet
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, webviewTag: false, backgroundThrottling: false },
  });
  windowMain = window;
  window.on('closed', () => { if (windowMain === window) windowMain = null; });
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
  window.webContents.setWindowOpenHandler(({ url: target }) => {
    if (/^https?:\/\/localhost:\d+\//.test(target)) return { action: 'allow' };
    if (SIGNIN_URL.test(target)) return { action: 'allow', overrideBrowserWindowOptions: { width: 520, height: 720, title: 'Sign in', parent: window, titleBarStyle: 'default', titleBarOverlay: false, autoHideMenuBar: true, webPreferences: { contextIsolation: true, nodeIntegration: false } } };
    shell.openExternal(target);
    return { action: 'deny' };
  });
  return window;
}

function windowReveal() {
  if (windowMain && !windowMain.isDestroyed() && !windowMain.isVisible()) windowMain.show();
  if (splash && !splash.isDestroyed()) splash.close();
}
ipcMain.on('dmt:ready', windowReveal);

// answers once the backend is ready: { url, token, python, dataDir }, or { error }
ipcMain.handle('dmt:backend', async () => {
  try {
    return await backendEnsure();
  } catch (error) {
    return { error: error.message };
  }
});
ipcMain.handle('dmt:status', () => statusLast);
ipcMain.handle('dmt:folder-pick', async (event, option = {}) => {
  const answer = await dialog.showOpenDialog({ properties: ['openDirectory', 'createDirectory'], title: option.title || 'Choose a folder', defaultPath: option.defaultPath });
  return answer.canceled ? null : answer.filePaths[0];
});
ipcMain.handle('dmt:path-open', (event, target) => shell.openPath(String(target)));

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
