// Resource files in the app (doc/dmt_impl_file.md#in-the-app): what a drop, a menu entry and the bar
// of a file opened as External do. Every one is an api of the backend (file/*); the app adds only
// what a window can do and a backend cannot: the path of a file dropped on it, the dialogs of the
// system choosing a file, a download in a browser.
//
//   fileDropped(fileList)        each file: opened as External where it is (its path known: the app), but
//                                a kind never opened so (a scope: held by a database or a plan) and any
//                                file in a browser (no path): what it holds shown, to import
//   fileOpenPick(), fileImportPick()     the menu of the header: a file chosen, opened or imported
//   resourceExport(key, container)       a resource written as a file: where the system's dialog says,
//                                or downloaded in a browser
//   fileSave(key, option), fileDiscard(key), fileClose(key, isDiscarded)   the bar of an External resource
//   kindOfPath(path)             (kind, key, path) of the resource a path names, when its kind is written as a
//                                file: a held one (a scope under its database or plan) before its holder
//   exportOfPath(path)           what the menu of the header exports on a page whose resource is not a file
//                                of its own (an execution writes a report): { label, onClick }, registered by
//                                the tool (exportOfPathRegister)
import { isApp } from '../api.js';
import { kindOfPathIn } from './file-kind.js';
import { exportFileDownload } from '../plugins/export-file.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';

// the kinds a file may hold (file/kind/list), read once
let kindListPromise = null;
export const fileKindList = { list: [] };

export function fileKindLoad() {
  if (!kindListPromise) {
    kindListPromise = store.call('file/kind/list', {}, { isProjectless: true })
      .then((out) => { fileKindList.list = out.kindList; return out.kindList; })
      .catch(() => { kindListPromise = null; return []; });
  }
  return kindListPromise;
}

// the filters of the dialogs of the system: one per container, the kind's own first
export function filterListOf(container) {
  const yaml = { name: t('A resource as one YAML file'), extensions: ['yaml', 'yml'] };
  const zip = { name: t('A resource as a zip of YAML files'), extensions: ['zip'] };
  return container === 'zip' ? [zip, yaml] : [yaml, zip];
}

// what a file opened or imported may be: a resource file, or a migration check execution report a version before wrote as JSON
const filterOpenList = () => [...filterListOf('yaml'), { name: t('A migration check execution report a version before wrote (JSON)'), extensions: ['json'] }];

// (kind, key, path) of the resource a path names: file-kind.js, the kinds as file/kind/list answered them
export const kindOfPath = (path, kindList = fileKindList.list) => kindOfPathIn(path, kindList);

// what a tool writes as a file from a page whose resource is no file kind of its own (the page of a check
// execution: a report of it). Each registered function answers { label, onClick } for a path, or null
const exportOfPathList = [];
export const exportOfPathRegister = (of) => { exportOfPathList.push(of); };
export const exportOfPath = (path) => exportOfPathList.map((of) => of(path)).find(Boolean) ?? null;

// a name a file gets at first: the name of the resource, what a file name may not hold replaced
export function fileNameOfResource(name, container) {
  const base = String(name || 'resource').replace(/[<>:"/\\|?*\u0000-\u001f]+/g, '-').replace(/[ .-]+$/, '').slice(0, 120) || 'resource';
  return `${base}.${container === 'zip' ? 'zip' : 'yaml'}`;
}

// the bytes of a file a browser gives (no path), as base64: what file/inspect, file/import and scope/import take
export const base64Of = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result).split(',', 2)[1] ?? '');
  reader.onerror = () => reject(reader.error ?? new Error('the file could not be read'));
  reader.readAsDataURL(file);
});

// ---------- opening, importing

// a file of the disk opened as External, then shown
export function fileOpen(path) {
  return store.run('file-open', async () => {
    const state = await store.call('file/open', { path, tool: store.tool });
    await store.refresh();
    store.go(state.resourcePath);
    return state;
  }, (state) => (state.isAlreadyOpen ? t('{file} is open already: shown', { file: state.fileName })
    : state.isRecovered ? t('{file} opened as External, with the changes not saved left in its temp file', { file: state.fileName })
      : t('{file} opened as External', { file: state.fileName })));
}

// a copy of what a file holds, in the workspace: by its path, or by its bytes (a browser); a scope into the
// holder chosen (holder: a database or a plan), under the name given (newName) or its own
export function fileImport({ path, content, name, holder, newName }) {
  return store.run('file-import', async () => {
    const out = await store.call('file/import', { ...(path ? { path } : { content, name }), tool: store.tool, ...(holder ? { holder } : {}), ...(newName ? { newName } : {}) });
    await store.refresh();
    store.dialogClose();
    store.go(out.path);
    return out;
  }, (out) => t('{name} imported', { name: out.name }));
}

// A file a tool takes before it is read as a resource file: a file of another format the tool shown reads itself
// (a pack of Migration check input, in that tool). Each registered function answers whether it took the file
// ({ path } | { content, name }), having shown what it does with it
const fileTakerList = [];
export const fileTakerRegister = (taker) => { fileTakerList.push(taker); };
async function fileTaken(source) {
  for (const taker of fileTakerList) if (await taker(source)) return true;
  return false;
}

// files dropped on the window: in the app each is opened where it is; a browser gives no path, so what
// the first holds is shown, to import (file/inspect says whether this tool takes it)
export async function fileDropped(fileList) {
  const list = [...(fileList ?? [])];
  if (!list.length) return;
  for (const file of list) {
    const path = window.dmtApp?.pathOfFile?.(file) ?? '';
    if (path) {
      if (await fileTaken({ path })) return;
      // a kind never opened where it is (a scope: a part of what holds it) is imported, into a holder chosen
      const seen = await store.call('file/inspect', { path, tool: store.tool }).catch(() => null);
      if (seen && !seen.isExternalKind) {
        store.dialogOpen('file-import', { seen, path });
        return;
      }
      await fileOpen(path);
      continue;
    }
    const content = await base64Of(file).catch(() => null);
    if (content === null) {
      store.noticeSet('error', t('{file} could not be read', { file: file.name }));
      continue;
    }
    if (await fileTaken({ content, name: file.name })) return;
    await store.run('file-inspect', async () => {
      const seen = await store.call('file/inspect', { content, name: file.name, tool: store.tool });
      store.dialogOpen('file-import', { seen, content, name: file.name });
    });
    // one dialog at a time: the other files are dropped again
    return;
  }
}

export async function fileOpenPick() {
  const picked = (await window.dmtApp.fileOpenPick({ title: t('Open a file as External'), filterList: filterOpenList() })).data?.path;
  if (picked) await fileOpen(picked);
}

// a file chosen to import: in the app by the dialog of the system; in a browser by a field of files
export async function fileImportPick() {
  if (isApp()) {
    const picked = (await window.dmtApp.fileOpenPick({ title: t('Import a file'), filterList: filterOpenList() })).data?.path;
    if (!picked) return;
    if (await fileTaken({ path: picked })) return;
    await store.run('file-inspect', async () => {
      const seen = await store.call('file/inspect', { path: picked, tool: store.tool });
      store.dialogOpen('file-import', { seen, path: picked });
    });
    return;
  }
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = '.yaml,.yml,.zip,.json';
  input.onchange = () => fileDropped(input.files);
  input.click();
}

// ---------- writing a file

// a resource written as a file: where the system's dialog says (the app), else downloaded
export function resourceExport({ key, name, container }) {
  return store.run('file-export', async () => {
    if (isApp()) {
      const picked = (await window.dmtApp.fileSavePick({ title: t('Export {name}', { name }), defaultPath: fileNameOfResource(name, container), filterList: filterListOf(container) })).data?.path;
      if (!picked) return null;
      const out = await store.call('file/export', { key, path: picked, container: picked.toLowerCase().endsWith('.zip') ? 'zip' : picked.toLowerCase().match(/\.ya?ml$/) ? 'yaml' : container });
      store.dialogClose();
      return out;
    }
    const out = await store.call('file/export', { key, container, fileName: fileNameOfResource(name, container) });
    await exportFileDownload('file/download', out.exportId);
    store.dialogClose();
    return out;
  }, (out) => (out ? t('{name} written to {file}', { name: out.name, file: out.path ?? out.fileName }) : t('Nothing was exported')));
}

const stateDone = async (state) => {
  store.filePut(state);
  await store.refresh();
  return state;
};

// the file of an External resource written; option: { path (Save As), container, isOverwrite }
export function fileSave(key, option = {}) {
  return store.run('file-save', async () => stateDone(await store.call('file/save', { key, ...option })),
    (state) => (state.isCommentLost ? t('{file} saved; what was written around its values could not be kept: {why}', { file: state.fileName, why: t(state.why) })
      : t('{file} saved', { file: state.fileName })));
}

// Save As: where the system's dialog says, in the container its name says
// (the file as saved; nothing when the dialog of the system was cancelled)
export async function fileSaveAs(file) {
  const stem = file.path.replace(/\.(ya?ml|zip)$/i, '');
  const picked = (await window.dmtApp.fileSavePick({ title: t('Save {file} as', { file: file.fileName }), defaultPath: `${stem}.${file.container === 'zip' ? 'zip' : 'yaml'}`, filterList: filterListOf(file.container) })).data?.path;
  if (!picked) return null;
  const lower = picked.toLowerCase();
  return fileSave(file.key, { path: picked, container: lower.endsWith('.zip') ? 'zip' : lower.match(/\.ya?ml$/) ? 'yaml' : file.container });
}

export function fileDiscard(key) {
  return store.run('file-discard', async () => {
    const state = await stateDone(await store.call('file/discard', { key }));
    store.dialogClose();
    return state;
  }, (state) => t('{file} read again: what was not saved is gone', { file: state.fileName }));
}

// closed: the file forgotten here, its resource gone from the app; the page of its kind shown
export function fileClose(file, isDiscarded = false) {
  return store.run('file-close', async () => {
    const out = await store.call('file/close', { key: file.key, isDiscarded });
    store.dialogClose();
    const kindPath = file.resourcePath.slice(0, file.resourcePath.lastIndexOf('/')) || store.root;
    if (store.path.startsWith(file.resourcePath)) store.go(kindPath);
    await store.refresh();
    return out;
  }, t('{file} closed', { file: file.fileName }));
}

// the open files read again, nothing else: what the bar says after a page changed its resource
export async function fileListRead() {
  const out = await store.call('file/list').catch(() => null);
  if (out) store.fileListSet(out.fileList);
}
