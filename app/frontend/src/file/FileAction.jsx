// What is handed on as a file, on the page of a thing and on the page of its kind (doc/dmt_impl_pack.md#the-panels):
// **a thing a person can hand on says so with a button on its page, and the page of its kind with a button to
// take one in**, never only in a menu. Whatever leaves a workspace is a pack: every Export… opens the panel
// preparing one, every Import… reads one.
//
//   ResourceExportButton                 'Export…' on the page of a resource ({ kind, resourceKey, name, path }), or of
//                                        a kind (resourceList: every one of it chosen to start with)
//   ResourceImportButton                 'Import…' on the page of a kind, of a tool (the file says what it is)
//   resourceExportOpen({ kind, key, name, path })   what Export does for that resource (resourceListExportOpen(list): for a kind),
//                                        where a page hands its thing on in more than one way and Export is a menu of them
//                                        (CheckHandOnMenu of view/CheckRunFolder.jsx)
//   exportOpenerRegister(opener)         a tool preparing packs of its own ({ isShown, open }): Migration check input
//                                        opens its panel (its tree: its own resources too). Any other tool shown:
//                                        the main mode's panel (file/pack-act.js)
import { observer } from 'mobx-react-lite';
import { ActionButton, ExportIcon, ImportIcon } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { fileImportPick } from './file-act.js';
import { packExportOpen } from './pack-act.js';

// a tool preparing packs of its own: { isShown(): whether it does now (the tool shown), open(list, name): its panel
// with these resources chosen to start with ([{ kind, key, name, path }]) }
const exportOpenerList = [];
export const exportOpenerRegister = (opener) => { exportOpenerList.push(opener); };
const exportOpenerShown = () => exportOpenerList.find((opener) => opener.isShown()) ?? null;

const exportOpen = (list, name) => {
  const opener = exportOpenerShown();
  if (opener) opener.open(list, name);
  else packExportOpen(list, name);
};

export function resourceExportOpen({ kind, key, name, path }) {
  exportOpen([{ kind, key, name, path }], name);
}
// and what it does for every resource of a kind
export const resourceListExportOpen = (list) => exportOpen(list, '');

// Export… of the resource a page shows: written as a pack, to keep, to send, to take in elsewhere.
// resourceList ([{ kind, key, name, path }]): Export… of the page of a kind, every resource of it chosen to start with
export const ResourceExportButton = observer(function ResourceExportButton({ kind, resourceKey, name, path, resourceList, children = 'Export…', ...rest }) {
  if (resourceList) {
    return <ActionButton icon={<ExportIcon />} disabled={!resourceList.length} disabledWhy={t('There is none to export yet.')} onClick={() => exportOpen(resourceList, '')} {...rest}>{children}</ActionButton>;
  }
  return <ActionButton icon={<ExportIcon />} onClick={() => resourceExportOpen({ kind, key: resourceKey, name, path })} {...rest}>{children}</ActionButton>;
});

// Import… on the page of a kind: a pack chosen, what it holds shown before anything is written
export function ResourceImportButton({ children = 'Import…', ...rest }) {
  return <ActionButton icon={<ImportIcon />} onClick={fileImportPick} {...rest}>{children}</ActionButton>;
}
