// What the renderer may ask of the app (doc/dmt_impl_ui.md#the-start): where the backend is
// (answered once it is ready), what its start is doing, and the few things a browser cannot do. In a
// browser the page reads the backend from its url instead.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('dmtApp', {
  platform: process.platform,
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
  pathOpen: (target) => ipcRenderer.invoke('dmt:path-open', target),
});
