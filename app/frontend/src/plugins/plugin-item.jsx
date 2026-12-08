// A thing a plugin keeps (a query, a comparison) as a file (doc/dmt_core_plugin.md#the-things-of-a-plugin): the
// buttons of its pages. What is done is the host's (plugin-act.js pluginHostActRegister, reached through ctx):
// a plugin knows nothing of what its host writes its things into.
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { ActionButton } from '@wwf971/react-comp-misc/mui';

// Export… on the page of a thing a plugin keeps: its host writes it as a file, its own way (Migration check
// input: the panel preparing a pack, with the thing in it to start with). A host writing none draws no button
export function PluginItemExportButton({ ctx, what, id, name }) {
  if (!ctx.itemExport) return null;
  return <ActionButton icon={<SaveAltOutlined />} onClick={() => ctx.itemExport(what, id, name)}>Export…</ActionButton>;
}

// Import… on the page listing the things of a plugin: a file chosen, what it holds shown before anything is written
export function PluginItemImportButton({ ctx }) {
  if (!ctx.itemImport) return null;
  return <ActionButton icon={<FileUploadOutlined />} onClick={() => ctx.itemImport()}>Import…</ActionButton>;
}
