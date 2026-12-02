// Resource files on the page of a resource and on the page of its kind (doc/dmt_impl_file.md#in-the-app):
// the same export and import as the menu of the header, where the thing is.
//
//   exportMenuItem()                     the entry 'Export as a file…' of the ⋯ menu of a resource's page
//   resourceExportOpen({ kind, key, name, path })   the export dialog of that resource
//   FileImportButton                     'Import from a file…' on the page of a kind (the file says its kind)
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { ActionButton } from '@wwf971/react-comp-misc/mui';
import { store } from '../store.js';
import { fileImportPick, fileKindList } from './file-act.js';

export const EXPORT_MENU_ID = 'file-export';

export const exportMenuItem = () => ({ id: EXPORT_MENU_ID, label: 'Export as a file…', icon: <SaveAltOutlined fontSize="small" /> });

export function resourceExportOpen({ kind, key, name, path }) {
  const container = fileKindList.list.find((one) => one.kind === kind)?.container ?? 'yaml';
  store.dialogOpen('file-export', { resourceKey: key, name, container, path });
}

export function FileImportButton() {
  return <ActionButton icon={<FileUploadOutlined />} onClick={fileImportPick}>Import from a file…</ActionButton>;
}
