// What every panel of a plugin does the same way (doc/dmt_core_plugin.md#in-the-app): the instance it is
// shown for, an api of its plugin called for that instance, a path of its own, a file it exports.
//
//   pluginRouteOf(path)                 { host, base, instance, partList } of a path of a plugin, else null
//   pluginCtxOf(host, instance)         { host, instance, path, call(api, param), pathOf(...part), go(...part),
//                                         itemExport?(what, id, name), itemImport?() }
//   pluginHostActRegister(host, act)    what a host does with a thing of a plugin as a file ({ itemExport(kind,
//                                       id, name), itemImport() }, kind: {plugin}.{what}): a plugin asks its
//                                       ctx and knows nothing of packs; a host offering none, ctx has neither
//   pluginDatabaseOptionList(list, ref) the databases of the host as the options of a choice; one named
//                                       and not here any more stays, said so
//   pluginExcelExport(ctx, …)           a workbook written where the system's dialog says, or downloaded
//
// A module of its own with nothing drawn, so the acts of a plugin need nothing of its pages.
import { isApp } from '../api.js';
import { pathNormalize, pathSegmentList } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { TOOL } from '../tool.js';
import { exportFileDownload } from './export-file.jsx';

export const PLUGIN_SEGMENT = 'plugin';
// the path the plugins of a tool stand under: {root}/plugin
export const pluginBaseOf = (host) => pathNormalize(`${TOOL[host]?.root ?? '/'}/${PLUGIN_SEGMENT}`);

export function pluginRouteOf(path) {
  const said = pathNormalize(path);
  const tool = Object.values(TOOL).find((one) => { const base = pluginBaseOf(one.id); return said === base || said.startsWith(`${base}/`); });
  if (!tool) return null;
  const base = pluginBaseOf(tool.id);
  const [instance = '', ...partList] = pathSegmentList(said).slice(pathSegmentList(base).length);
  return { host: tool.id, base, instance, partList };
}

const hostActBy = {};
export const pluginHostActRegister = (host, act) => { hostActBy[host] = act; };

export function pluginCtxOf(host, instance) {
  const path = `${pluginBaseOf(host)}/${instance}`;
  const pathOf = (...part) => [path, ...part.filter((one) => one !== undefined && one !== null && one !== '')].join('/');
  const act = hostActBy[host];
  // the plugin an instance is of: what its node says (a host of one instance of each: the instance itself)
  const kindOf = (what) => `${store.graph.get(path)?.plugin ?? instance}.${what}`;
  return { host, instance, path, pathOf, go: (...part) => store.go(pathOf(...part)), call: (api, param = {}) => store.call(api, { host, instance, ...param }),
    ...(act ? { itemExport: (what, id, name) => act.itemExport(kindOf(what), id, name), itemImport: () => act.itemImport() } : {}) };
}

// a reference a plugin keeps of a database ({ type, id, name }) as the options of a choice: those of the
// host, and the one named that is not here any more (kept until another is chosen: nothing is lost)
export function pluginDatabaseOptionList(databaseList, ref) {
  const optionList = (databaseList ?? []).map((one) => ({ value: one.id, label: one.name }));
  if (ref?.id && !optionList.some((one) => one.value === ref.id)) optionList.unshift({ value: ref.id, label: t('{name} (not here any more)', { name: ref.name || ref.id }) });
  return optionList;
}

// A workbook of a plugin: in the app written where the system's dialog says (api with path), in a browser
// written into the export folder and downloaded (api, then downloadApi). Answers what the api answered, or
// null when nothing was chosen
export async function pluginExcelExport(ctx, { api, downloadApi, param, fileName }) {
  if (isApp()) {
    const picked = (await window.dmtApp.fileSavePick({ title: t('Export as Excel'), defaultPath: fileName, filterList: [{ name: t('Excel workbook'), extensions: ['xlsx'] }] })).data?.path;
    if (!picked) return null;
    return ctx.call(api, { ...param, path: picked });
  }
  const out = await ctx.call(api, { ...param, fileName });
  await exportFileDownload(downloadApi, out.exportId, { host: ctx.host, instance: ctx.instance });
  return out;
}
