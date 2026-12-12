// Everything the input workspace holds, said one way (doc/chk_impl_input.md#entries): an entry, named
// { type, kind, id } or by its id as a text, `{type}:{kind}:{id}`. The backend answers them as one tree
// (check-input/entry/tree): what a pack is prepared from, what the panel managing the workspace lists.
// Nothing drawn here.
//
//   entryIdOf(type, kind, id), entryRefOf(id)   the id of an entry as a text, and back
//   entryTreeRead()                    the tree of what there is: [{ id, parentId, name, isFolder?, … }]
//   entryNameOf(item, word)            its name; one without a name of its own yet said so
//   entryTextOf(item, word)            the few words beside it
//   packTreeOf(entryList, word)        what a pack holds as a tree: a folder a kind, in the order of the pack
//   goesWithOf(item), needMissingOf(itemById, chosenList)   what goes with a thing into a pack; what the
//                                      things chosen name that is not chosen
//   entryRemove(item), entryMove(item, place), entryRename(item, name), entryMake(folder, nameOf)
//                                      what the panel managing the workspace does, each the api of its kind
import { store } from '../store.js';
import { INPUT_KIND_LABEL, INPUT_KIND_LABEL_MANY, INPUT_NODE_KIND } from './check-input-data.js';

export const ENTRY_HOST = 'check-input';
export const entryIdOf = (type, kind, id) => `${type}:${kind}:${id}`;
export function entryRefOf(id) {
  const [type, kind, ...rest] = String(id).split(':');
  return { type, kind, id: rest.join(':') };
}

export const entryTreeRead = () => store.call('check-input/entry/tree').then((out) => out.itemList ?? []);

export const entryNameOf = (item, word = (text) => text) => (item?.isFolder ? word(item.name) : item?.name || word('Not named yet'));
// what the backend words in English (a count, a method) is put in the language shown where it has words for it
export const entryTextOf = (item, word = (text) => text) => (item?.text ? word(String(item.text)) : '');

// the kinds of the base resources and of the things of plugins, as a person names one and many
const RESOURCE_LABEL = { connection: 'Connection', pool: 'Connection pool', database: 'Database', scope: 'Scope of a database', 'mig-plan': 'Migration plan',
  'check-plan': 'Migration check plan', diagram: 'Diagram', 'mig-report': 'Migration execution report', 'check-report': 'Migration check execution report' };
const RESOURCE_LABEL_MANY = { connection: 'Connections', pool: 'Connection pools', database: 'Databases', scope: 'Scopes of databases', 'mig-plan': 'Migration plans',
  'check-plan': 'Migration check plans', diagram: 'Diagrams', 'mig-report': 'Migration execution reports', 'check-report': 'Migration check execution reports' };
export const entryKindLabel = (entry) => (entry.type === 'input' ? INPUT_KIND_LABEL[entry.kind] : entry.type === 'resource' ? RESOURCE_LABEL[entry.kind] ?? entry.kindLabel ?? entry.kind : entry.kindLabel ?? entry.kind);
const kindLabelMany = (entry) => (entry.type === 'input' ? INPUT_KIND_LABEL_MANY[entry.kind] : entry.type === 'resource' ? RESOURCE_LABEL_MANY[entry.kind] ?? entry.kind : entry.kindLabel ?? entry.kind);
export const entryNodeKind = (entry) => (entry.nodeKind ?? (entry.type === 'input' ? INPUT_NODE_KIND[entry.kind] : entry.type === 'resource' ? entry.kind : `plugin.${entry.kind}`));

// What a pack holds (the entryList of check-input/pack/inspect) as the tree of TreePick: a folder a kind,
// the kinds in the order the pack first names one, the things of a kind in the order of the pack
export function packTreeOf(entryList, word = (text) => text) {
  const out = [];
  const seen = new Set();
  for (const entry of entryList ?? []) {
    const folder = `kind:${entry.type}:${entry.kind}`;
    if (!seen.has(folder)) {
      seen.add(folder);
      out.push({ id: folder, parentId: null, isFolder: true, name: word(kindLabelMany(entry)), nodeKind: entryNodeKind(entry) });
    }
    out.push({ ...entry, parentId: folder, name: entry.isUnnamed ? '' : entry.name, nodeKind: entryNodeKind(entry) });
  }
  return out;
}

// what is chosen with a thing: what it names among the resources of the tool (the actions and scopes of a
// plan, the option set mappings of an action)
export const goesWithOf = (item) => item?.namedList ?? [];

// what the things chosen name that is not chosen: [{ id, name, byName }], each once. A resource of the tool
// read without what it names says so where it is read; a base resource named is found there by its id or not
export function needMissingOf(itemById, chosenList) {
  const chosenSet = new Set(chosenList.map((one) => one.id));
  const out = new Map();
  for (const chosen of chosenList) {
    const item = itemById.get(chosen.id);
    for (const id of [...(item?.namedList ?? []), ...(item?.needList ?? [])]) {
      if (chosenSet.has(id) || out.has(id) || !itemById.has(id)) continue;
      out.set(id, { id, name: itemById.get(id).name || id, byName: chosen.name || item.name || chosen.id });
    }
  }
  return [...out.values()];
}

// ---------- what is done to an entry, each the api of its kind

// removed for good: the api of its kind (a thing of a plugin through the mechanism: with what goes with it)
export function entryRemove(item) {
  if (item.type === 'input') return store.call('check-input/resource/remove', { kind: item.kind, id: item.key });
  if (item.type === 'plugin') return store.call('plugin/item/remove', { host: ENTRY_HOST, instance: item.instance, what: item.what, id: item.key });
  if (item.kind === 'scope') return store.call('scope/remove', { holder: item.holder, id: item.key.slice(item.key.lastIndexOf('.') + 1) });
  return store.call(`${item.kind}/remove`, { id: item.key });
}

// put right before another of its folder, right after one, or last: the api of its kind keeps its rank
export function entryMove(item, { before = '', after = '' }) {
  if (item.type === 'input') return store.call('check-input/resource/move', { kind: item.kind, id: item.key, before, after });
  return store.call(`${item.kind}/move`, { id: item.key, before, after });
}

// every resource is renamed by its path
export const entryRename = (item, name) => store.call('resource/rename', { path: item.path, name });

// what can be made in a folder at once, with no form (a default name, typed over in its place): the
// resources of the tool but a scope (asked what it is a set of first), and the things of the plugins
export const entryIsMadeAtOnce = (folder) => Boolean(folder?.make) && (folder.make.type === 'plugin' || (folder.make.type === 'input' && folder.make.kind !== 'scope'));

// made at once in a folder: answers the id of the entry made
export async function entryMake(folder, name) {
  const { type, kind } = folder.make;
  if (type === 'input') {
    const out = await store.call('check-input/resource/create', { kind, name });
    return entryIdOf('input', kind, out.resource.id);
  }
  const [plugin] = kind.split('.');
  const out = await store.call(`plugin/${plugin}/create`, { host: ENTRY_HOST, instance: folder.instance, name });
  return entryIdOf('plugin', kind, out.id);
}

// the form making a thing of a folder that is not made at once (a connection, a pool, a database; a scope)
export const ENTRY_MAKE_DIALOG = { 'input:scope': 'check-input-scope-new', 'resource:connection': 'connection-create', 'resource:pool': 'pool-create', 'resource:database': 'database-create' };
export const entryMakeDialogOf = (folder) => (folder?.make ? ENTRY_MAKE_DIALOG[`${folder.make.type}:${folder.make.kind}`] ?? '' : '');
