// Resource files on the page of a resource and on the page of its kind (doc/dmt_impl_file.md#in-the-app):
// **a resource a person can hand on as a file says so with a button on its page, and the page of its kind
// with a button to take one in**, never only in a menu.
//
//   ResourceExportButton                 'Export…' on the page of a resource ({ kind, resourceKey, name, path })
//   ResourceImportButton                 'Import…' on the page of a kind, of a tool (the file says what it is)
//   resourceExportOpen({ kind, key, name, path })   what Export does for that resource
//   exportOpenerRegister(opener)         a tool exporting its own way ({ isShown, open }): Migration check input
//                                        opens its panel preparing a pack, with the resource chosen to start
//                                        with. No tool shown doing so: the resource written as its own file
//                                        (the dialog file-export)
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { observer } from 'mobx-react-lite';
import { ActionButton } from '@wwf971/react-comp-misc/mui';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { fileImportPick, fileKindList } from './file-act.js';

// a tool exporting its own way: { isShown(): whether it does now (the tool shown), open(list, name): its panel
// with these resources chosen to start with ([{ kind, key, name, path }]) }
const exportOpenerList = [];
export const exportOpenerRegister = (opener) => { exportOpenerList.push(opener); };
const exportOpenerShown = () => exportOpenerList.find((opener) => opener.isShown()) ?? null;

export function resourceExportOpen({ kind, key, name, path }) {
  const opener = exportOpenerShown();
  if (opener) { opener.open([{ kind, key, name, path }], name); return; }
  const container = fileKindList.list.find((one) => one.kind === kind)?.container ?? 'yaml';
  store.dialogOpen('file-export', { resourceKey: key, name, container, path });
}

// Export… of the resource a page shows: written as a file to keep, to send, to take in elsewhere.
// resourceList ([{ kind, key, name, path }]): Export… of the page of a kind, every resource of it chosen to
// start with; drawn only in a tool that writes several things as one file (Migration check input: a pack)
export const ResourceExportButton = observer(function ResourceExportButton({ kind, resourceKey, name, path, resourceList, children = 'Export…', ...rest }) {
  if (resourceList) {
    const opener = exportOpenerShown();
    if (!opener) return null;
    return <ActionButton icon={<SaveAltOutlined />} disabled={!resourceList.length} disabledWhy={t('There is none to export yet.')} onClick={() => opener.open(resourceList, '')} {...rest}>{children}</ActionButton>;
  }
  return <ActionButton icon={<SaveAltOutlined />} onClick={() => resourceExportOpen({ kind, key: resourceKey, name, path })} {...rest}>{children}</ActionButton>;
});

// Import… on the page of a kind: a file chosen, what it holds shown before anything is written
export function ResourceImportButton({ children = 'Import…', ...rest }) {
  return <ActionButton icon={<FileUploadOutlined />} onClick={fileImportPick} {...rest}>{children}</ActionButton>;
}
