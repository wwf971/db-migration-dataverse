// The one api every kind of resource answers (doc/dmt_core_resource.md#one-api), as the pages of the app ask it:
// what a resource holds, what is found by type, an action run, a special export written, an item as a file.
// A module with nothing drawn, so the acts of a plugin need nothing of the pages.
//
//   pluginRefOf(plugin)                    the instance of a plugin in the workspace, named: { kind, id }
//   refKeyOf(ref), refIsOf(ref, kind, id)  a reference of an item as a key; whether a resource holds it
//   refPathOf(ref)                         the page of what a reference names, where the app has one; else ''
//   kindListGet(), kindOf(id), typeLabelOf(type)   the kinds as declared (kind/list), read once (kindListPut: given)
//   takenTypeListOf(kind)                  the types a kind takes in: loaded from a file, or copied from another resource
//   itemFind(type), itemList(resource, type?), itemGet, itemRead, executionList, executionGet, exportRecordList
//   choiceListOf(foundList)                [{ found, version, ref }] of what was found: each version a choice
//   actionRun(resource, action, { input, param })      its execution; one that failed is an error, in its own words
//   exportRun(resource, export, item, { … })           written where the system's dialog says (the app), or
//                                                       downloaded (a browser); null when nothing was chosen
//   itemLoadPick(resource)                 an item loaded from a file a person chooses; null when none was
//   itemCopy(resource, ref, { name?, type? })   an item another resource holds, copied in (localized): the copy
//   itemFileSave(resource, item)           an item written as a file, to be loaded again
import { isApp } from '../api.js';
import { pathNormalize } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { TOOL } from '../tool.js';

export const pluginRefOf = (plugin) => ({ kind: plugin, id: plugin });
export const refKeyOf = (ref) => `${ref?.resource?.kind}/${ref?.resource?.id}/${ref?.item}${ref?.version ? `@${ref.version}` : ''}`;
export const refIsOf = (ref, kind, id) => ref?.resource?.kind === kind && ref.resource.id === id;

// ---------- the kinds as declared

let kindPromise = null;
let kindList = [];
export function kindListGet() {
  kindPromise ??= store.call('kind/list', {}, { isProjectless: true }).then((out) => { kindList = out.kindList ?? []; return kindList; }).catch(() => { kindPromise = null; return []; });
  return kindPromise;
}
// the kinds given instead of read (a test)
export const kindListPut = (list) => { kindList = list; kindPromise = Promise.resolve(list); };
export const kindOf = (id) => kindList.find((one) => one.id === id) ?? null;
// how a person names a type: as the kind holding it says (Migration order), else its id
export function typeLabelOf(type, kindId = '') {
  const holdList = (kindId ? [kindOf(kindId)] : kindList).filter(Boolean).flatMap((kind) => kind.holdList ?? []);
  return holdList.find((hold) => hold.type === type)?.label ?? type;
}

// ---------- where a reference leads

// the path the plugins of the tool shown stand under: {root}/plugin (plugins/plugin-act.js pluginBaseOf)
const pluginBase = () => pathNormalize(`${TOOL[store.tool]?.root ?? '/'}/plugin`);

// The page of what a reference names: of a resource, its page; of an item, the page of its own, '' when it has
// none (it is read on the page of what holds it). Of the core: what a database holds stands under its page (an
// item of it is named canvas.{id}, scope.{id}). Of a plugin: an item of a type whose hold says its word in paths
// (node) stands at {the plugin}/{node}/{item}
export function refPathOf(ref) {
  const resource = ref?.resource ?? ref;
  if (!resource?.kind) return '';
  const item = String(ref?.item ?? '');
  if (resource.kind === 'database') {
    if (item.startsWith('canvas.')) return `/database/${resource.id}/canvas/${item.slice(7)}`;
    if (item.startsWith('scope.')) return `/database/${resource.id}/scope/${item.slice(6)}`;
    return item ? '' : `/database/${resource.id}`;
  }
  const kind = kindOf(resource.kind);
  if (!kind?.isPlugin) return '';
  if (!item) return `${pluginBase()}/${kind.id}`;
  const node = (kind.holdList ?? []).find((hold) => hold.type === ref?.type)?.node;
  return node ? `${pluginBase()}/${kind.id}/${node}/${item}` : '';
}

// ---------- read

// the choices of what was found by type: an item kept in versions gives one a version, its head first and named by
// no version
export function choiceListOf(foundList) {
  return foundList.flatMap((found) => (found.versionList?.length
    ? found.versionList.map((version) => ({ found, version, ref: version.isHead ? found.ref : { ...Object.fromEntries(Object.entries(found.ref).filter(([key]) => key !== 'hash')), version: version.version } }))
    : [{ found, version: null, ref: found.ref }]));
}

export const itemFind = async (type) => (await store.call('item/find', { type })).itemList ?? [];
export const itemList = async (resource, type) => (await store.call('item/list', { resource, ...(type ? { type } : {}) })).itemList ?? [];
export const itemGet = async (resource, item) => (await store.call('item/get', { resource, item })).item;
export const itemRead = async (resource, item) => (await store.call('item/read', { resource, item })).data;
export const executionList = async (resource) => (await store.call('execution/list', { resource })).executionList ?? [];
export const executionGet = async (resource, execution) => (await store.call('execution/get', { resource, execution })).execution;
export const exportRecordList = async (resource) => (await store.call('export/record/list', { resource })).recordList ?? [];

// ---------- do

export async function actionRun(resource, action, { input = {}, param = {} } = {}) {
  const out = await store.call('action/run', { resource, action, input, param });
  // what a run meets is the state of its execution: kept, and said here as the error it is
  if (out.execution && out.execution.state !== 'done') throw new Error(out.execution.error || t('It did not finish.'));
  return out.execution ?? out;
}

function bytesDownload(base64, fileName, mediaType) {
  const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
  blobDownload(new Blob([bytes], { type: mediaType || 'application/octet-stream' }), fileName);
}

function blobDownload(blob, fileName) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

// fileName: the name it gets at first (with its extension); filterName: how the system's dialog names the format
export async function exportRun(resource, exportId, item, { param = {}, input, fileName, extension = '', filterName = '', title = '' } = {}) {
  const said = { resource, export: exportId, item, param, ...(input ? { input } : {}) };
  if (isApp()) {
    const picked = (await window.dmtApp.fileSavePick({ title: title || t('Export'), defaultPath: fileName, filterList: [{ name: filterName || extension.slice(1), extensions: [extension.slice(1)] }] })).data?.path;
    if (!picked) return null;
    return store.call('export/run', { ...said, to: picked });
  }
  const out = await store.call('export/run', said);
  bytesDownload(out.base64, fileName || out.fileName, out.mediaType);
  return out;
}

const ITEM_FILE_FILTER = () => [{ name: t('A file of an item'), extensions: ['json', 'yaml', 'yml'] }];

export async function itemLoadPick(resource) {
  if (isApp()) {
    const picked = (await window.dmtApp.fileOpenPick({ title: t('Load from a file'), filterList: ITEM_FILE_FILTER() })).data?.path;
    if (!picked) return null;
    return (await store.call('item/load', { resource, file: picked })).item;
  }
  const file = await new Promise((resolve) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.json,.yaml,.yml';
    input.onchange = () => resolve(input.files?.[0] ?? null);
    input.oncancel = () => resolve(null);
    input.click();
  });
  if (!file) return null;
  return (await store.call('item/load', { resource, text: await file.text(), name: file.name })).item;
}

export const itemCopy = async (resource, ref, { name, type } = {}) => (await store.call('item/copy', { resource, item: ref, ...(name ? { name } : {}), ...(type ? { type } : {}) })).item;

// the types a kind takes in (loaded from a file, copied from another resource): its holds saying so
export const takenTypeListOf = (kindId) => (kindOf(kindId)?.holdList ?? []).filter((hold) => hold.isLoadable).map((hold) => hold.type);

export async function itemFileSave(resource, item, name = '') {
  if (isApp()) {
    const picked = (await window.dmtApp.fileSavePick({ title: t('Save as a file'), defaultPath: `${String(name || item).replace(/[<>:"/\\|?*]/g, '-')}.json`, filterList: ITEM_FILE_FILTER() })).data?.path;
    if (!picked) return null;
    return store.call('item/file', { resource, item, to: picked });
  }
  const out = await store.call('item/file', { resource, item });
  blobDownload(new Blob([out.text], { type: 'application/json' }), out.fileName);
  return out;
}
