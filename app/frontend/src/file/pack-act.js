// Packs in the main mode (doc/dmt_impl_pack.md): whatever the tools of the main mode hand on as a file is a pack,
// prepared and read in the panels of file/PackDialog.jsx, as Migration check input's are. Every one an api of
// the backend (pack/*); the app adds only what a window can do and a backend cannot: the dialogs of the
// system choosing a file, a download in a browser.
//
//   packExportOpen(list, name)        the panel preparing a pack, with these in it to start with ([{ kind, key }]
//                                     or entry ids)
//   packExport(param)                 the pack written: where the system's dialog says (the app), or downloaded
//   packInspect(source)               a pack (or a resource file of a version before) read: the panel taking it in
//   packImport(source, option)        what is picked of it taken in
//   packUnlockedCopy(source, name)    an unlocked copy of a locked pack, written where the person says
//   MAIN_PACK                         what the panels ask of the main mode (file/PackDialog.jsx)
import { isApp } from '../api.js';
import { exportFileDownload, fileNameOf } from '../plugins/export-file.jsx';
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

export function packExportOpen(list = [], name = '') {
  const chosenList = list.map((one) => (typeof one === 'string' ? one : packEntryIdOf(one.kind, one.key)));
  store.dialogOpen('pack-export', { chosenList, name });
}

// entryList: exactly what goes into the pack, in its order, each under the name given for it ([{ id, name? }]: ids of entries).
// includeSecret: the secrets of the connections in it (password, client secret, tokens) go with them, so they work where
// the pack is imported (doc/dmt_impl_pack.md#the-secrets-of-a-connection)
export const packExport = ({ entryList, name, description, fileName, isLocked, includeSecret = true }) => store.run('pack-export', async () => {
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
}, (out) => (out ? t('{count} things written to {file}', { count: out.entryCount, file: out.path ?? out.fileName }) : t('Nothing was exported')));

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
    title: 'The passwords, client secrets and tokens of the connections in the pack are written into it, so the connections work where it is imported. Whoever holds the file reads them: clear the box for a pack handed to others.' }],
  exportPack: packExport,
  importPack: packImport,
};
