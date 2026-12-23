// Packs in the main mode (doc/dmt_impl_pack.md): whatever the tools of the main mode hand on as a file is a pack,
// prepared and read in the panels of file/PackDialog.jsx, as Migration check input's are. Every one an api of
// the backend (pack/*); the app adds only what a window can do and a backend cannot: the dialogs of the
// system choosing a file, a download in a browser.
//
//   packExportOpen(list, name)        the panel preparing a pack, with these in it to start with ([{ kind, key }]
//                                     or entry ids)
//   packExport(param)                 the pack written: where the system's dialog says (the app), or downloaded;
//                                     or (isPlain) each thing as a YAML file of its own, into a folder chosen
//   YAML_PLAIN, yamlFolderPick, yamlWrittenText   what every tool's export says of YAML files instead of a pack
//   packInspect(source)               a pack (or a resource file of a version before) read: the panel taking it in
//   packImport(source, option)        what is picked of it taken in
//   packUnlockedCopy(source, name)    an unlocked copy of a locked pack, written where the person says
//   MAIN_PACK                         what the panels ask of the main mode (file/PackDialog.jsx)
import { isApp } from '../api.js';
import { exportFileDownload, fileNameOf, fileNameProblem } from '../plugins/export-file.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';

export const PACK_FILTER = () => [{ name: t('A pack (zip)'), extensions: ['zip'] }];
const ENTRY_TYPE = 'resource';
export const packEntryIdOf = (kind, key) => `${ENTRY_TYPE}:${kind}:${key}`;
const entryRefOf = (id) => {
  const [type, kind, ...rest] = String(id).split(':');
  return { type, kind, id: rest.join(':') };
};
// the tools of the main mode this build holds: what the backend lists and takes
const toolListOf = () => store.toolList.filter((one) => one !== 'check-input');

// Things written as YAML files of their own instead of a pack (doc/dmt_impl_pack.md#yaml-files-instead-of-a-pack):
// what the panel preparing an export asks of every tool for it (plain of the kit's PackExport). Each thing chosen is
// the file an entry of a pack is, in a folder the system's dialog chooses, under a file name seen and changed in
// the panel; no zip is written. A browser has no folder to choose: the way is greyed there, saying why
export const YAML_EXTENSION = '.yaml';
export const YAML_PLAIN = {
  label: 'YAML files',
  description: 'Each thing chosen is a YAML file of its own in a folder you choose, under the file name given below. No zip is written.',
  lead: 'Each thing you choose is written as a YAML file of its own (the file a pack holds of it) into a folder, under a file name you can change. No zip is written. A file is taken in again by Import…, or put where another tool reads it: the Migration check execution tool reads a plan and its connections so.',
  packDescription: 'One zip file holding everything chosen, in your order. It can be locked.',
  // asked when the panel is drawn: the window says what it is once the page runs
  get why() { return isApp() ? '' : 'A browser cannot write files into a folder: export a pack, or use the app.'; },
  extension: YAML_EXTENSION,
  fileNameOf: (name, item) => fileNameOf(name, item?.kind ? `${item.kind}-${item.key ?? ''}`.replace(/[^A-Za-z0-9._-]+/g, '-') : 'resource'),
  fileNameProblem: (name) => fileNameProblem(name, YAML_EXTENSION),
  optionList: [{ key: 'isOverwrite', isTicked: false, label: 'Write over files of the same name',
    title: 'Without it, a file of the same name already in the folder keeps anything from being written, and its name is said. With it, such a file is written over, and nothing is kept of what it held.' }],
};

// the folder the YAML files of an export are written into, chosen in the system's dialog: its path, or '' when none is
export const yamlFolderPick = async () => (await window.dmtApp.folderPick({ title: t('Where should the YAML files be written?') })).data?.path ?? '';

// what an export written as YAML files says once it is done
export const yamlWrittenText = (out) => t('{count} YAML files written into {folder}', { count: out.fileList.length, folder: out.path });

// what a call writing YAML files says of the things chosen: each with the name of its file
export const yamlEntryOf = (one, ref) => ({ ...ref, ...(one.name ? { name: one.name } : {}), ...(one.fileName ? { fileName: one.fileName } : {}) });

export function packExportOpen(list = [], name = '') {
  const chosenList = list.map((one) => (typeof one === 'string' ? one : packEntryIdOf(one.kind, one.key)));
  store.dialogOpen('pack-export', { chosenList, name });
}

// entryList: exactly what goes into the pack, in its order, each under the name given for it ([{ id, name? }]: ids of entries).
// includeSecret: the secrets of the connections in it (password, client secret, tokens) go with them, so they work where
// the pack is imported (doc/dmt_impl_pack.md#the-secrets-of-a-connection).
// isPlain: no pack; each thing a YAML file of its own (entryList: [{ id, name?, fileName }]) in a folder chosen
// in the system's dialog, a file there already written over only when asked (isOverwrite)
export const packExport = ({ entryList, name, description, fileName, isLocked, includeSecret = true, isPlain = false, isOverwrite = false }) => store.run('pack-export', async () => {
  if (isPlain) {
    const folder = await yamlFolderPick();
    if (!folder) return null;
    const out = await store.call('pack/export', { entryList: entryList.map((one) => yamlEntryOf(one, entryRefOf(one.id))), isYaml: true, isOverwrite, includeSecret, toolList: toolListOf(), path: folder });
    store.dialogClose();
    return out;
  }
  const param = { entryList: entryList.map((one) => ({ ...entryRefOf(one.id), ...(one.name ? { name: one.name } : {}) })), name, description, isLocked, includeSecret, toolList: toolListOf() };
  if (isApp()) {
    const picked = (await window.dmtApp.fileSavePick({ title: t('Export a pack'), defaultPath: fileName, filterList: PACK_FILTER() })).data?.path;
    if (!picked) return null;
    const out = await store.call('pack/export', { ...param, path: picked });
    store.dialogClose();
    return out;
  }
  const out = await store.call('pack/export', { ...param, fileName });
  await exportFileDownload('pack/download', out.exportId);
  store.dialogClose();
  return out;
}, (out) => (!out ? t('Nothing was exported') : out.isYaml ? yamlWrittenText(out) : t('{count} things written to {file}', { count: out.entryCount, file: out.path ?? out.fileName })));

// what a pack holds, read against the workspace: the panel taking it in. holder: a scope of it is taken into
// that one (Import a scope… of the page of a database or a plan)
export const packInspect = (source, holder = '') => store.run('pack-inspect', async () => {
  const seen = await store.call('pack/inspect', { ...source, toolList: toolListOf(), ...(holder ? { holder } : {}) });
  store.dialogOpen('pack-import', { seen, source, holder });
  return seen;
});

// what is picked of a pack taken in, under the names given (nameBy: { entry id: name }); what it said on its way is
// shown once it is done, else the first thing taken in
export const packImport = (source, { pickList, nameBy, holder = '' }) => store.run('pack-import', async () => {
  const out = await store.call('pack/import', { ...source, toolList: toolListOf(), ...(pickList ? { pickList } : {}), ...(nameBy && Object.keys(nameBy).length ? { nameBy } : {}),
    ...(holder ? { holder } : {}) });
  await store.refresh();
  if (out.noteList?.length) store.dialogOpen('pack-note', { result: out });
  else {
    store.dialogClose();
    const first = out.importedList.find((one) => one.path && one.state !== 'skipped');
    if (first) store.go(first.path);
  }
  return out;
}, (out) => t('{added} added, {copied} taken in beside, {same} left as they are', { added: out.count.added, copied: out.count.copied, same: out.count.same + out.count.skipped }));

// an unlocked copy of a locked pack: the same things, unlocked, saying which pack it was copied from; written where
// the system's dialog says, or downloaded. The locked pack stays as it is
export const packUnlockedCopy = (source, name = '') => store.run('pack-unlocked-copy', async () => {
  const stem = fileNameOf(String(source.path ?? source.name ?? name ?? '').split(/[\\/]/).pop().replace(/\.zip$/i, ''), 'pack');
  const fileName = `${stem} (${t('unlocked')}).zip`;
  if (isApp()) {
    const picked = (await window.dmtApp.fileSavePick({ title: t('Make an unlocked copy'), defaultPath: fileName, filterList: PACK_FILTER() })).data?.path;
    if (!picked) return null;
    return store.call('pack/unlocked-copy', { ...source, targetPath: picked });
  }
  const out = await store.call('pack/unlocked-copy', { ...source, fileName });
  await exportFileDownload('pack/download', out.exportId);
  return out;
}, (out) => (out ? t('An unlocked copy written to {file}', { file: out.path ?? out.fileName }) : t('Nothing was written')));

// what the panels ask of the main mode (file/PackDialog.jsx)
export const MAIN_PACK = {
  id: 'main',
  exportKey: 'pack-export',
  importKey: 'pack-import',
  treeRead: () => store.call('pack/tree', { toolList: toolListOf() }).then((out) => out.itemList ?? []),
  // what goes with a thing ticked: what it names (a plan its databases, a pool its connections)
  goesWithOf: (item) => item?.needList ?? [],
  goesWithText: 'Ticking a thing ticks what it names too: the databases of a plan, the connections and the database of a pool',
  exportLead: 'A pack is one zip file holding what you choose: connections, pools, databases with what was read of them, scopes, migration plans, migration check plans, diagrams, reports. Whoever receives it chooses what to take in.',
  fileFallback: 'pack',
  namePlaceholder: 'A pack',
  isReplaceable: false,
  // the secrets of the connections go with them unless the box is cleared (the main mode's packs alone carry them)
  optionList: [{ key: 'includeSecret', isTicked: true, label: 'Include connection secrets',
    title: 'The passwords, client secrets and tokens of the connections chosen are written with them (into the pack, or into the YAML file of each), so the connections work where they are imported. Whoever holds the file reads them: clear the box for files handed to others.' }],
  exportPack: packExport,
  importPack: packImport,
};
