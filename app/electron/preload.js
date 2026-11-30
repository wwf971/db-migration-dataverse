// What the renderer may ask of the app (doc/dmt_impl_ui.md#the-start): where the backend is
// (answered once it is ready), what its start is doing, and the few things a browser cannot do. In a
// browser the page reads the backend from its url instead.
//
// What is asked (backend, status, folderPick, fileOpenPick, fileSavePick, pathOpen) is answered
// { code, message, data } as every answer of the tool: data { url, token, python, dataDir }, { step, text },
// { path } (null: cancelled), null. pathOfFile answers the path of a dropped file at once. What is told without being asked (onStatus, onWindowBounds, onFlush) is an event, with its own value.
const { contextBridge, ipcRenderer, webUtils } = require('electron');

// the build target this executable is (doc/dmt_impl_build.md#build-targets): the main process says it as an argument of the page
const target = (process.argv.find((one) => one.startsWith('--dmt-target=')) || '').slice('--dmt-target='.length);

contextBridge.exposeInMainWorld('dmtApp', {
  platform: process.platform,
  target,
  backend: () => ipcRenderer.invoke('dmt:backend'),
  status: () => ipcRenderer.invoke('dmt:status'),
  onStatus: (listener) => {
    const handle = (event, status) => listener(status);
    ipcRenderer.on('dmt:status', handle);
    return () => ipcRenderer.removeListener('dmt:status', handle);
  },
  // the landing page is ready: the main window is shown, the small window of the start goes
  ready: () => ipcRenderer.send('dmt:ready'),
  folderPick: (option) => ipcRenderer.invoke('dmt:folder-pick', option),
  // the size and place of the window, when they change (doc/dmt_impl_config.md#remembered-state)
  onWindowBounds: (listener) => {
    const handle = (event, bounds) => listener(bounds);
    ipcRenderer.on('dmt:window-bounds', handle);
    return () => ipcRenderer.removeListener('dmt:window-bounds', handle);
  },
  // the window is closing: what the page has not written yet is written, then the window is told
  onFlush: (listener) => ipcRenderer.on('dmt:flush', async (event, last) => {
    try { await listener(last); } finally { ipcRenderer.send('dmt:flushed'); }
  }),
  pathOpen: (target) => ipcRenderer.invoke('dmt:path-open', target),
  // a file dropped on the window: where it is on the disk ('' for one that is no file of the disk), so
  // its resource is opened where it is (doc/dmt_impl_file.md#in-the-app)
  pathOfFile: (file) => {
    try { return webUtils.getPathForFile(file) || ''; } catch { return ''; }
  },
  // data { path }: a file chosen to open, or a path to save into; null when the dialog was cancelled.
  // option: { title, defaultPath, filterList: [{ name, extensions }] }
  fileOpenPick: (option) => ipcRenderer.invoke('dmt:file-open-pick', option),
  fileSavePick: (option) => ipcRenderer.invoke('dmt:file-save-pick', option),
});
