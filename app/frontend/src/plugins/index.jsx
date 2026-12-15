// What the plugins add to the pages of other resources (doc/dmt_core_resource.md#in-the-app): an entry of a menu
// of a page (a menu place: the menu of the option sets of a database, of its scans), a section among a page's own
// (the migration orders planned from what a database holds). A page names the place, never a plugin; a plugin
// says which places it stands in. The pages of a plugin itself: plugin-host.jsx.
//
//   PluginActionMenu({ resource, place, context, … })   the entries the plugins add to a menu place, as one menu
//   PluginSectionList({ resource, context })            the sections the plugins add to the page of a resource
import { ActionMenu } from '@wwf971/react-comp-misc/mui';
import { store } from '../store.js';
import { PLUGIN_PANEL } from './plugin-host.jsx';

// actions of a plugin: [{ id, resource, place, label, dialog, icon }]: the form opened is given the context of the place
export function PluginActionMenu({ resource, place, context, disabled, disabledWhy, label, icon }) {
  const actions = Object.values(PLUGIN_PANEL).flatMap((plugin) => plugin.actions ?? [])
    .filter((action) => action.resource === resource && action.place === place);
  return <ActionMenu label={label} icon={icon} disabled={disabled} disabledWhy={disabledWhy} itemList={actions}
    onChoose={(action) => store.dialogOpen(action.dialog, context)} />;
}

export function PluginSectionList({ resource, context }) {
  const sectionList = Object.values(PLUGIN_PANEL).flatMap((plugin) => (plugin.sectionList ?? []).map((one) => ({ ...one, plugin: plugin.id })))
    .filter((one) => one.resource === resource);
  return sectionList.map((one) => <one.Section key={`${one.plugin}:${one.place}`} {...context} />);
}
