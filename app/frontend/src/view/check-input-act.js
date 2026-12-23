// What is done in Migration check input (doc/chk_impl_input_ui.md): every one an api of the backend
// (check-input/*), then everything read again. A module of its own, so the header line needs nothing of
// the pages.
//
//   inputResourceNew(kind, data?)        a resource made at once (a default name, no form), its page shown
//   inputUpdate(kind, id, patch, option) keys of a resource written: what a form saves, once
//   inputDuplicate, inputRemove          a copy; the resource gone (what named it says so from then on)
//   inputExcelExport(resource, language) a resource as an Excel workbook: where the system's dialog says, or downloaded
//   inputPackExport(param)               what was chosen as a pack (a zip): where the dialog says, or downloaded;
//                                        or (isPlain) each thing as a YAML file of its own, into a folder chosen
//   inputPackImport(source, option)      a pack taken into the workspace
//   INPUT_PACK                           what the panels of packs ask of this tool (file/PackDialog.jsx)
import { isApp } from '../api.js';
import { PACK_FILTER, yamlEntryOf, yamlFolderPick, yamlWrittenText } from '../file/pack-act.js';
import { exportFileDownload, fileNameOf } from '../plugins/export-file.jsx';
import { nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { INPUT_KIND_LABEL, INPUT_NAME_WORD, INPUT_PLAN_KIND_LIST, inputNameOf, inputPath, inputPlanActionPath } from './check-input-data.js';
import { entryRefOf, entryTreeRead, goesWithOf } from './check-input-entry.js';

// the busy key of every form saving a part of a resource (the forms of the Migration check reused here save under theirs)
export const INPUT_SAVE_KEY = 'check-plan-action-set';

// what a name made for a resource must not be: the names of its kind (of a plan: of either kind of plan)
const listOfKind = (kind) => store.inputResourceList.filter((one) => one.kind === kind || (INPUT_PLAN_KIND_LIST.includes(kind) && INPUT_PLAN_KIND_LIST.includes(one.kind)));

// A resource made at once: a plan, a scope and a mapping get a name of their own in the language shown
// ("Migration check plan 2"); an action stays without one, and is shown by its two tables once it has them
export const inputResourceNew = (kind, data = {}, option = {}) => store.run('check-input-create', async () => {
  const name = data.name ?? (kind === 'action' ? '' : nameDefault(INPUT_NAME_WORD[kind], listOfKind(kind)));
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


// entryList: exactly what goes into the pack, in its order, each under the name given for the pack
// ([{ id, name? }]: ids of entries, check-input-entry.js); name: of the pack; isLocked: the pack locked.
// isPlain: no pack; each thing a YAML file of its own (entryList: [{ id, name?, fileName }]) in a folder chosen in
// the system's dialog, a file there already written over only when asked (isOverwrite)
export const inputPackExport = ({ entryList, name, description, fileName, isLocked = false, isPlain = false, isOverwrite = false }) => store.run('check-input-pack-export', async () => {
  if (isPlain) {
    const folder = await yamlFolderPick();
    if (!folder) return null;
    const out = await store.call('check-input/pack/export', { entryList: entryList.map((one) => yamlEntryOf(one, entryRefOf(one.id))), isYaml: true, isOverwrite, path: folder });
    store.dialogClose();
    return out;
  }
  const param = { entryList: entryList.map((one) => ({ ...entryRefOf(one.id), ...(one.name ? { name: one.name } : {}) })), name, description, isLocked };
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
}, (out) => (!out ? t('Nothing was exported') : out.isYaml ? yamlWrittenText(out) : t('{count} things written to {file}', { count: out.resourceCount, file: out.path ?? out.fileName })));

// a pack named by its path (the app) or given as its bytes (a browser): what it holds, shown before anything is written
export const inputPackInspect = (source) => store.run('check-input-pack-inspect', async () => {
  const seen = await store.call('check-input/pack/inspect', source);
  store.dialogOpen('check-input-pack-import', { seen, source });
  return seen;
});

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

// ---------- a versioned plan: the actions it holds, its versions (check-input/versioned-plan/*)

// what is changed of the actions of a versioned plan: an api, everything read again. A change goes into its
// latest version (a new version when the latest is kept as it is: the backend says which it is)
export const planActionCall = (api, param, { success = 'Saved.', busyKey = INPUT_SAVE_KEY, isDialogKept = false } = {}) => store.run(busyKey, async () => {
  const out = await store.call(`check-input/versioned-plan/action/${api}`, param);
  await store.refresh();
  if (!isDialogKept) store.dialogClose();
  return out;
}, success);

// an action made in a versioned plan, at once, its page shown
export const planActionNew = (planId, data = {}) => store.run('check-input-create', async () => {
  const out = await store.call('check-input/versioned-plan/action/create', { id: planId, data });
  await store.refresh();
  store.dialogClose();
  store.go(inputPlanActionPath(planId, out.action.id));
  return out;
});

// Save as a new version: the latest kept as it is, with what is said of it; the next change makes the next version
export const planVersionSave = (planId, { note, alias }) => store.run('check-input-version-save', async () => {
  const out = await store.call('check-input/versioned-plan/version/save', { id: planId, note, alias });
  await store.refresh();
  return out;
}, (out) => t('Version {number} is kept as it is.', { number: out.version.number }));

export const planVersionAliasSet = (planId, version, alias) => store.run('check-input-version-alias', async () => {
  const out = await store.call('check-input/versioned-plan/version/alias/set', { id: planId, version: String(version), alias });
  await store.refresh();
  return out;
}, (out) => (out.version.alias ? t('Version {number} is called “{alias}”.', { number: out.version.number, alias: out.version.alias }) : t('Version {number} has no alias any more.', { number: out.version.number })));


// what the panels of packs ask of this tool (file/PackDialog.jsx): its tree, what goes with a thing, its words
export const INPUT_PACK = {
  id: 'check-input',
  exportKey: 'check-input-pack-export',
  importKey: 'check-input-pack-import',
  treeRead: entryTreeRead,
  goesWithOf,
  goesWithText: 'Ticking a thing ticks what it names too: the actions and scopes of a plan, the option set mappings of an action',
  exportLead: 'A pack is one zip file holding what you choose: plans, actions, scopes, option set mappings, the databases and connections tables are found through, the queries and comparisons of the plugins. Whoever receives it chooses what to take in.',
  fileFallback: 'migration-check-input',
  namePlaceholder: 'Migration check input',
  isReplaceable: true,
  exportPack: inputPackExport,
  importPack: inputPackImport,
};
