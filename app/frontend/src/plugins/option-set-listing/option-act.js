// The acts of the plugin Option set listing (plugins/option-set-listing/README.md of the repository), over the one
// api every kind answers (kind/kind-act.js): an option set scan result written as an Excel workbook, a special
// export of an item a database holds or of one loaded here. The plugin makes no item of its own.
import { store } from '../../store.js';
import { exportRun, pluginRefOf } from '../../kind/kind-act.js';
import { pluginBaseOf } from '../plugin-act.js';

export const PLUGIN = 'option-set-listing';
export const TYPE_OPTION_SET_SCAN = 'dmt.option-set-scan/1';
export const OPTION_KIND = { plugin: `plugin.${PLUGIN}` };
export const pluginRef = pluginRefOf(PLUGIN);
export const optionHomePath = () => `${pluginBaseOf(store.tool)}/${PLUGIN}`;

// the columns of the sheet, in the order they stand in at first (plugin.yaml: the columns of the special export)
export const COLUMN_LIST = [
  { id: 'displayName', label: 'Display name' }, { id: 'name', label: 'Logical name' }, { id: 'type', label: 'Type' }, { id: 'values', label: 'Values and labels' },
  { id: 'usageTable', label: 'Used in: table' }, { id: 'usageColumn', label: 'Used in: column' },
];
// the columns of where a set is used: only a scan result read with the table columns fills them
export const USAGE_COLUMNS = ['usageTable', 'usageColumn'];
export const KINDS_OF_SCOPE = { global: ['global'], all: ['global', 'local'] };

// scope: { holder, scope, groupList? } of an option set scope of a database (scope/ScopeRefField.jsx)
export function optionWorkbookWrite(item, { param, scope, fileName, title, filterName }) {
  const input = scope?.scope ? { scope: { resource: { kind: 'database', id: scope.holder }, item: `scope.${scope.scope}` } } : undefined;
  return exportRun(pluginRef, 'workbook', item, { param: { ...param, ...(scope?.groupList?.length ? { groupList: scope.groupList } : {}) }, input, fileName, extension: '.xlsx', filterName, title });
}
