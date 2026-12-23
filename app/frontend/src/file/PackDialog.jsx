// The two panels every tool hands on and takes in files with (doc/dmt_impl_pack.md#the-panels): whatever leaves a
// workspace as a file is a pack (or, chosen in the panel preparing it, the same things as YAML files of their own:
// plain), prepared and read in the panels of the kit (PackPanel.jsx), in two panes. The main
// mode and Migration check input draw the same panels; what each asks of its own workspace is its adapter (pack:
// MAIN_PACK of file/pack-act.js, INPUT_PACK of view/check-input-act.js), and what the two have in common (how an
// entry is drawn, what a pack holds as a tree, what is missing in one) is put to it here.
//
//   packDialogs      the dialogs of the main mode: pack-export, pack-import, pack-note
//   PackExport, PackImport, PackImportNote   the panels, given an adapter (pack)
import { ExampleMark, ResourceIcon } from '@wwf971/react-comp-misc/mui';
import { PackExport as PackExportPanel, PackImport as PackImportPanel, PackImportNote } from '@wwf971/react-comp-misc/mui/PackPanel.jsx';
import { fileNameOf } from '../plugins/export-file.jsx';
import { t } from '../i18n.js';
import { CONFLICT_CHOICE_LIST } from '../view/check-input-data.js';
import { entryNameOf, entryTextOf, needMissingOf, packTreeOf } from '../view/check-input-entry.js';
import { MAIN_PACK, YAML_PLAIN, packUnlockedCopy } from './pack-act.js';

const MARK_SX = { ml: 0.25 };

// what every adapter says alike: a row drawn the same on both sides (its kind, and what it still lacks), the names of
// entries, the tree of a pack, the names of files
const COMMON_PACK = {
  // what a thing given to the panel names: an entry by its id, or { type, kind, id }
  idOf: (one) => `${one.type ?? 'input'}:${one.kind}:${one.id}`,
  iconOf: (item) => <ResourceIcon kind={item.nodeKind} status={item.errorCount || item.error ? 'failed' : item.warningCount || item.warning ? 'warning' : ''} size={15} isPlain />,
  badgeOf: (item) => (item.isExample ? <ExampleMark sx={MARK_SX} /> : null),
  nameOf: (item) => entryNameOf(item, t),
  textOf: (item) => entryTextOf(item, t),
  treeOf: (entryList) => packTreeOf(entryList, t),
  missingOf: needMissingOf,
  fileNameOf,
  copyKey: 'pack-unlocked-copy',
  unlockedCopy: packUnlockedCopy,
  conflictList: CONFLICT_CHOICE_LIST.filter((one) => one.value !== 'skip'),
  // every export of every tool is written as a pack, or as YAML files of their own (file/pack-act.js)
  plain: YAML_PLAIN,
};
const packOf = (pack) => ({ ...COMMON_PACK, ...pack });

export const PackExport = ({ pack = MAIN_PACK, ...props }) => <PackExportPanel pack={packOf(pack)} {...props} />;
export const PackImport = ({ pack = MAIN_PACK, ...props }) => <PackImportPanel pack={packOf(pack)} {...props} />;
export { PackImportNote };

export const packDialogs = { 'pack-export': PackExport, 'pack-import': PackImport, 'pack-note': PackImportNote };
