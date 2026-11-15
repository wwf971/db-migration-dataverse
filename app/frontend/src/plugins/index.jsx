import { ActionMenu } from '../components/index.jsx';
import { store } from '../store.js';
import { optionSetExcel } from './option-set-excel.jsx';
import { erDiagramHtml } from './er-diagram-html.jsx';

export const pluginList = [optionSetExcel, erDiagramHtml];
export const pluginDialogs = Object.assign({}, ...pluginList.map((plugin) => plugin.dialogs));
export const pluginMessageComponents = Object.assign({}, ...pluginList.map((plugin) => plugin.messageComponents));

export function PluginActionMenu({ resource, slot, context, disabled, label, icon }) {
  const actions = pluginList.flatMap((plugin) => plugin.actions)
    .filter((action) => action.resource === resource && action.slot === slot);
  return <ActionMenu label={label} icon={icon} disabled={disabled} itemList={actions}
    onChoose={(action) => store.dialogOpen(action.dialog, context)} />;
}
