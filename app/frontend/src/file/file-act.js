// Files in the app (doc/dmt_impl_file.md#in-the-app, doc/dmt_impl_pack.md): what a drop, a menu entry and the bar
// of a pack opened as External do. Whatever is handed on is a pack; writing and reading one is file/pack-act.js.
// Every one is an api of the backend; the app adds only what a window can do and a backend cannot: the path of a
// file dropped on it, the dialogs of the system choosing a file, a download in a browser.
//
//   fileDropped(fileList)        each file: a pack opened as External where it is (its path known: the app) when it
//                                is one the main mode opens so; any other file, and any file in a browser (no
//                                path): what it holds shown, to import (the panel of file/PackDialog.jsx)
//   fileOpenPick(), fileImportPick()     the menu of the header, the Import… of a page: a file chosen, opened or read
//   fileSave(key, option), fileSaveAs(file), fileLock(file), fileDiscard(key), fileClose(file, isDiscarded)
//                                the bar of an External pack
//   kindOfPath(path)             (kind, key, path) of the resource a path names, when its kind goes into a pack:
//                                a held one (a scope under its database or plan) before its holder
import { isApp } from '../api.js';
import { kindOfPathIn } from './file-kind.js';
import { PACK_FILTER, packInspect } from './pack-act.js';
import { store } from '../store.js';
import { t } from '../i18n.js';

// the kinds a pack may hold (file/kind/list), read once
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

// the filters of the dialogs of the system writing a file: a pack
export const filterListOf = () => PACK_FILTER();

// what a file opened or read may be: a pack, or a file holding one thing alone (a resource as one YAML file, what
// Export writes as YAML files; a zip of YAML files or a migration check execution report written as JSON, of a
// version before packs)
export const filterOpenList = () => [...PACK_FILTER(), { name: t('A resource file on its own'), extensions: ['yaml', 'yml', 'zip', 'json'] }];

// (kind, key, path) of the resource a path names: file-kind.js, the kinds as file/kind/list answered them
export const kindOfPath = (path, kindList = fileKindList.list) => kindOfPathIn(path, kindList);

// a name a pack gets at first: the name of what it holds, what a file name may not hold replaced
export function fileNameOfResource(name) {
  const base = String(name || 'pack').replace(/[<>:"/\\|?*\u0000-\u001f]+/g, '-').replace(/[ .-]+$/, '').slice(0, 120) || 'pack';
  return `${base}.zip`;
}

// the bytes of a file a browser gives (no path), as base64: what pack/inspect, pack/import and scope/import take
export const base64Of = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result).split(',', 2)[1] ?? '');
  reader.onerror = () => reject(reader.error ?? new Error('the file could not be read'));
  reader.readAsDataURL(file);
});

// ---------- opening, reading

// a pack of the disk opened as External, then shown
export function fileOpen(path) {
  return store.run('file-open', async () => {
    const state = await store.call('file/open', { path, toolList: store.toolList });
    await store.refresh();
    store.go(state.resourcePath);
    return state;
  }, (state) => (state.isAlreadyOpen ? t('{file} is open already: shown', { file: state.fileName })
    : state.isRecovered ? t('{file} opened as External, with the changes not saved left in its temp file', { file: state.fileName })
      : state.isLocked ? t('{file} opened as External: a locked pack, read only', { file: state.fileName })
        : t('{file} opened as External', { file: state.fileName })));
}

// A file a tool takes before it is read as a pack of the main mode: what the tool shown reads itself (a pack of
// Migration check input, in that tool and, holding its resources, in the Migration check). Each registered function
// answers whether it took the file ({ path } | { content, name }), having shown what it does with it
const fileTakerList = [];
export const fileTakerRegister = (taker) => { fileTakerList.push(taker); };
async function fileTaken(source) {
  for (const taker of fileTakerList) if (await taker(source)) return true;
  return false;
}

// files dropped on the window: in the app a pack the main mode opens as External is opened where it is (pack/inspect
// says so: isOpenable); any other file, and in a browser every file (no path), shows what it holds, to import
export async function fileDropped(fileList) {
  const list = [...(fileList ?? [])];
  if (!list.length) return;
  for (const file of list) {
    const path = window.dmtApp?.pathOfFile?.(file) ?? '';
    if (path) {
      if (await fileTaken({ path })) return;
      const seen = await store.call('pack/inspect', { path, toolList: store.toolList }).catch(() => null);
      if (!seen || !seen.isOpenable) {
        await packInspect({ path });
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
    await packInspect({ content, name: file.name });
    // one dialog at a time: the other files are dropped again
    return;
  }
}

export async function fileOpenPick() {
  const picked = (await window.dmtApp.fileOpenPick({ title: t('Open a pack as External'), filterList: filterOpenList() })).data?.path;
  if (picked) await fileOpen(picked);
}

// a file chosen to import: in the app by the dialog of the system; in a browser by a field of files
export async function fileImportPick() {
  if (isApp()) {
    const picked = (await window.dmtApp.fileOpenPick({ title: t('Import a pack'), filterList: filterOpenList() })).data?.path;
    if (!picked) return;
    if (await fileTaken({ path: picked })) return;
    await packInspect({ path: picked });
    return;
  }
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = '.zip,.yaml,.yml,.json';
  input.onchange = async () => {
    const file = input.files?.[0];
    if (!file) return;
    const content = await base64Of(file).catch(() => null);
    if (content === null) store.noticeSet('error', t('{file} could not be read', { file: file.name }));
    else if (!(await fileTaken({ content, name: file.name }))) await packInspect({ content, name: file.name });
  };
  input.click();
}

// ---------- the bar of an External pack

const stateDone = async (state) => {
  store.filePut(state);
  await store.refresh();
  return state;
};

// the pack of an External resource written; option: { path (Save As), isOverwrite }
export function fileSave(key, option = {}) {
  return store.run('file-save', async () => stateDone(await store.call('file/save', { key, ...option })), (state) => t('{file} saved', { file: state.fileName }));
}

// Save As: where the system's dialog says, as a pack; of a locked pack, an unlocked copy (the pack as saved; nothing
// when the dialog of the system was cancelled)
export async function fileSaveAs(file) {
  const stem = file.path.replace(/\.(ya?ml|zip|json)$/i, '');
  const picked = (await window.dmtApp.fileSavePick({ title: file.isLocked ? t('Make an unlocked copy of {file}', { file: file.fileName }) : t('Save {file} as', { file: file.fileName }),
    defaultPath: file.isLocked ? `${stem} (${t('unlocked')}).zip` : `${stem}.zip`, filterList: PACK_FILTER() })).data?.path;
  if (!picked) return null;
  return fileSave(file.key, { path: picked });
}

// the pack locked where it lies, for good (what is not saved saved first)
export function fileLock(file) {
  return store.run('file-lock', async () => {
    const state = await stateDone(await store.call('file/lock', { key: file.key }));
    store.dialogClose();
    return state;
  }, (state) => t('{file} is locked: it is never changed again', { file: state.fileName }));
}

export function fileDiscard(key) {
  return store.run('file-discard', async () => {
    const state = await stateDone(await store.call('file/discard', { key }));
    store.dialogClose();
    return state;
  }, (state) => t('{file} read again: what was not saved is gone', { file: state.fileName }));
}

// closed: the file forgotten here, its resources gone from the app; the page of the kind shown
export function fileClose(file, isDiscarded = false) {
  return store.run('file-close', async () => {
    const out = await store.call('file/close', { key: file.key, isDiscarded });
    store.dialogClose();
    const pathList = (file.resourceList ?? []).map((one) => one.path).filter(Boolean);
    const shown = pathList.find((one) => store.path.startsWith(one)) ?? (store.path.startsWith(file.resourcePath) ? file.resourcePath : '');
    if (shown) store.go(shown.slice(0, shown.lastIndexOf('/')) || store.root);
    await store.refresh();
    return out;
  }, t('{file} closed', { file: file.fileName }));
}

// the open files read again, nothing else: what the bar says after a page changed its resource
export async function fileListRead() {
  const out = await store.call('file/list').catch(() => null);
  if (out) store.fileListSet(out.fileList);
}
