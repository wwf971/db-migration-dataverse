// The acts of the plugin ER diagram visualization (plugins/er-diagram-visualization/README.md of the repository),
// over the one api every kind answers (kind/kind-act.js): a diagram drawn from a table scan result (an action,
// its execution kept, the diagram held), a diagram written as one HTML page (a special export, never held).
import { store } from '../../store.js';
import { actionRun, exportRun, pluginRefOf } from '../../kind/kind-act.js';
import { pluginBaseOf } from '../plugin-act.js';

export const PLUGIN = 'er-diagram-visualization';
export const TYPE_DIAGRAM = 'dmt.diagram-data/1';
export const TYPE_SCAN = 'dmt.table-scan/1';
export const TYPE_OPTION_SET_SCAN = 'dmt.option-set-scan/1';
export const ER_KIND = { plugin: `plugin.${PLUGIN}` };
export const pluginRef = pluginRefOf(PLUGIN);
export const erHomePath = () => `${pluginBaseOf(store.tool)}/${PLUGIN}`;

// a diagram drawn: scan, optionSets (or null): references; scope: { holder, scope, groupList? } of a table scope
// of a database (scope/ScopeRefField.jsx). Answers the reference of the diagram made
export async function erDraw({ scan, optionSets, scope, name }) {
  const input = { scan, ...(optionSets ? { optionSets } : {}), ...(scope?.scope ? { scope: { resource: { kind: 'database', id: scope.holder }, item: `scope.${scope.scope}` } } : {}) };
  const param = { ...(name ? { name } : {}), ...(scope?.groupList?.length ? { groupList: scope.groupList } : {}) };
  const execution = await actionRun(pluginRef, 'draw', { input, param });
  return execution.outputList?.[0]?.ref ?? null;
}

// the page of a diagram written (diagram: its reference, whoever holds it): where the system's dialog says (the
// app), or downloaded (a browser); null when nothing was chosen. fileName: with its extension
export const erPageWrite = (diagram, { fileName, language, title, filterName }) => exportRun(pluginRef, 'page', diagram,
  { param: { language }, fileName, extension: '.html', filterName, title });
