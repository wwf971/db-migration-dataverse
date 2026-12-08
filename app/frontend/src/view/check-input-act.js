// What is done in Migration check input (doc/chk_impl_input_ui.md): every one an api of the backend
// (check-input/*), then everything read again. A module of its own, so the header line needs nothing of
// the pages.
//
//   inputResourceNew(kind, data?)        a resource made at once (a default name, no form), its page shown
//   inputUpdate(kind, id, patch, option) keys of a resource written: what a form saves, once
//   inputDuplicate, inputRemove          a copy; the resource gone (what named it says so from then on)
//   inputExcelExport(resource, language) a resource as an Excel workbook: where the system's dialog says, or downloaded
//   inputPackExport(param)               what was chosen as a pack (a zip): where the dialog says, or downloaded
//   inputPackImportPick()                a pack chosen, what it holds shown before anything is written
//   inputPackImport(source, option)      a pack taken into the workspace
import { isApp } from '../api.js';
import { base64Of } from '../file/file-act.js';
import { exportFileDownload, fileNameOf } from '../plugins/export-file.jsx';
import { nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { INPUT_KIND_LABEL, inputNameOf, inputPath } from './check-input-data.js';

// the busy key of every form saving a part of a resource (the forms of the Migration check reused here save under theirs)
export const INPUT_SAVE_KEY = 'check-plan-action-set';

const listOfKind = (kind) => store.inputResourceList.filter((one) => one.kind === kind);

// A resource made at once: a plan, a scope and a mapping get a name of their own in the language shown
// ("Migration check plan 2"); an action stays without one, and is shown by its two tables once it has them
export const inputResourceNew = (kind, data = {}, option = {}) => store.run('check-input-create', async () => {
  const name = data.name ?? (kind === 'action' ? '' : nameDefault(INPUT_KIND_LABEL[kind], listOfKind(kind)));
  const out = await store.call('check-input/resource/create', { kind, name, data });
  await store.refresh();
  if (!option.isStaying) {
    store.dialogClose();
    store.go(inputPath(kind, out.resource.id));
  }
  return out;
});

// keys of a resource written: the save of a form. Answers what the backend answered (undefined: refused, said)
export const inputUpdate = (kind, id, patch, { success = 'Saved.', isDialogKept = false, busyKey = INPUT_SAVE_KEY } = {}) => store.run(busyKey, async () => {
  const out = await store.call('check-input/resource/update', { kind, id, patch });
  await store.refresh();
  if (!isDialogKept) store.dialogClose();
  return out;
}, success);

export const inputDuplicate = (kind, id) => store.run('check-input-duplicate', async () => {
  const out = await store.call('check-input/resource/duplicate', { kind, id });
  await store.refresh();
  store.go(inputPath(kind, out.resource.id));
  return out;
}, (out) => t('Copied as {name}', { name: inputNameOf(out.resource, t) }));

export const inputRemove = (kind, id) => store.run('check-input-remove', async () => {
  const out = await store.call('check-input/resource/remove', { kind, id });
  store.dialogClose();
  if (store.path.startsWith(inputPath(kind, id))) store.go(inputPath(kind));
  await store.refresh();
  return out;
}, 'Removed.');

// ---------- Excel

export const inputExcelExport = (resource, language) => store.run('check-input-excel', async () => {
  const { kind, id } = resource;
  const name = `${fileNameOf(inputNameOf(resource, t), t(INPUT_KIND_LABEL[kind]))}.xlsx`;
  if (isApp()) {
    const picked = (await window.dmtApp.fileSavePick({ title: t('Export as Excel'), defaultPath: name, filterList: [{ name: t('Excel workbook'), extensions: ['xlsx'] }] })).data?.path;
    if (!picked) return null;
    const out = await store.call('check-input/excel/export', { kind, id, language, path: picked });
    store.dialogClose();
    return out;
  }
  const out = await store.call('check-input/excel/export', { kind, id, language });
  await exportFileDownload('check-input/excel/download', out.exportId);
  store.dialogClose();
  return out;
}, (out) => (out ? t('Written to {file}', { file: out.path ?? out.fileName }) : t('Nothing was exported')));

// ---------- packs

const PACK_FILTER = () => [{ name: t('A pack of Migration check input (zip)'), extensions: ['zip'] }];

// entryList: exactly what goes into the pack, in its order, each under the name given for the pack
// ([{ type, kind, id, name? }]: check-input-entry.js); name: of the pack
export const inputPackExport = ({ entryList, name, description, fileName }) => store.run('check-input-pack-export', async () => {
  const param = { entryList, name, description };
  if (isApp()) {
    const picked = (await window.dmtApp.fileSavePick({ title: t('Export a pack'), defaultPath: fileName, filterList: PACK_FILTER() })).data?.path;
    if (!picked) return null;
    const out = await store.call('check-input/pack/export', { ...param, path: picked });
    store.dialogClose();
    return out;
  }
  const out = await store.call('check-input/pack/export', { ...param, fileName });
  await exportFileDownload('check-input/pack/download', out.exportId);
  store.dialogClose();
  return out;
}, (out) => (out ? t('{count} things written to {file}', { count: out.resourceCount, file: out.path ?? out.fileName }) : t('Nothing was exported')));

// a pack named by its path (the app) or given as its bytes (a browser): what it holds, shown before anything is written
export const inputPackInspect = (source) => store.run('check-input-pack-inspect', async () => {
  const seen = await store.call('check-input/pack/inspect', source);
  store.dialogOpen('check-input-pack-import', { seen, source });
  return seen;
});

export async function inputPackImportPick() {
  if (isApp()) {
    const picked = (await window.dmtApp.fileOpenPick({ title: t('Import a pack'), filterList: PACK_FILTER() })).data?.path;
    if (picked) await inputPackInspect({ path: picked });
    return;
  }
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = '.zip';
  input.onchange = async () => {
    const file = input.files?.[0];
    if (!file) return;
    const content = await base64Of(file).catch(() => null);
    if (content === null) store.noticeSet('error', t('{file} could not be read', { file: file.name }));
    else await inputPackInspect({ content, name: file.name });
  };
  input.click();
}

// what is picked of a pack taken into the workspace, under the names given (nameBy: { entry id: name });
// what it said on its way (left out, kept beside) is shown once it is done
export const inputPackImport = (source, { onConflict, pickList, nameBy }) => store.run('check-input-pack-import', async () => {
  const out = await store.call('check-input/pack/import', { ...source, onConflict, ...(pickList ? { pickList } : {}), ...(nameBy && Object.keys(nameBy).length ? { nameBy } : {}) });
  await store.refresh();
  if (out.noteList?.length) store.dialogOpen('check-input-pack-note', { result: out });
  else store.dialogClose();
  return out;
}, (out) => t('{added} added, {replaced} replaced, {copied} taken in beside, {same} left as they are', { added: out.count.added, replaced: out.count.replaced, copied: out.count.copied, same: out.count.same + out.count.skipped }));

// a file dropped on the window, or chosen to import, that is a pack of the input tool (a zip holding pack.yaml):
// answers whether it was one, and shows what it holds when it is. Asked before the file is taken for a
// resource file of the other tools (file/file-act.js)
export async function inputPackTry(source, fileName = '') {
  if (!/\.zip$/i.test(source.path ?? source.name ?? fileName)) return false;
  const seen = await store.call('check-input/pack/inspect', source).catch(() => null);
  if (!seen) return false;
  store.dialogOpen('check-input-pack-import', { seen, source });
  return true;
}
