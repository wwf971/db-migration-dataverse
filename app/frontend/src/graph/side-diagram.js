// The side panel (doc/dmt_impl_ui_side.md): the tree of every resource, the same whatever is shown.
//
//   ◯ Overview
//   ⊟──◯ API systems                the first level: the kinds, each folded or open by its reader. A
//   │   └─◯ Dataverse Web API       child hangs on a line down from its parent that enters it
//   │                               horizontally; the fold of a kind is where its branch leaves the trunk
//   ⊟──◯ Connections                a kind made of two sorts says so: its instances, and the kind
//   │   ├─◯ Instances               under it (pools)
//   │   │   ├─◯ aa ◂┄┄┄┄┄┄┄┄┄┐
//   │   │   └─◯ account 1     ┆     the one shown is marked where it stands, and a dashed line along
//   │   └─◯ Pools             ┆     the right edge joins it to what it uses and to what uses it, the
//   │       └─◉ accounts ┄┄┄┄┄┘     arrow at what is used: a pool to its connections, a connection to
//   ⊞─◯ Databases                   the pools holding it
//   └─◯ Migration schema
//
// What is drawn depends on the resources there are and on what the reader folded, never on which
// one is shown: going anywhere moves the mark and the dashed lines, and nothing else.
//
// The tree itself (places, branches, folds, the one standing in for what is folded) is the general
// IconTree (components/icon-tree-data.js); what is here is what its items are: the list of them
// (sideItemListBuild), how one is drawn (sideNodeOf) and the dashed lines of the one shown
// (sideRelationFinish).
//
// A kind may hold a tree of its own beside its resources (hasTree: the queries and the groups of a
// conversion, drawn as folders and files): it is a slot of the IconTree, an item under the kind
// like its resources, filled by a TreeView whose head is a folder (Queries) where the branch ends.
// What stands in such a tree (isTree in the graph) is no item of the IconTree.
import { t } from '../i18n.js';
import { iconTreeBuild } from '../components/icon-tree-data.js';
import { treeHeadMarkOf } from '../components/tree-data.js';
import { DEFAULTS, LINE, LINE_RELATED, handleOf, iconNodeBuild, lineOf, textHandleFinish, titleRiseOf } from './graph-diagram.js';

export const SIDE_ROW = 36;
const TRUNK_ROOM = 14;
const KIND_ORDER = ['api', 'connection', 'database', 'mig-schema', 'mig-plan', 'mig-exec', 'diagram', 'playground-list', 'sql2fetchxml', 'tsql2csharp', 'sql-query'];
// the head of the tree of a kind (Queries) stands where the mark of a node would: its fold is the IconTree's
export const SIDE_TREE_HEAD = { rowHeight: 28, isHeadArrowShown: false };

// how the IconTree of the panel is drawn: straight branches; a fold on every kind (a dot when it holds
// nothing), on the tree of a kind, and nowhere else
export const SIDE_TREE_OPTION = { row: SIDE_ROW, rowGap: 2, indent: 20, foldIndent: 30, rightRoom: TRUNK_ROOM, slotGap: 6, lineStyle: LINE };
export const SIDE_IS_SLANT = false;

// the items of the panel's IconTree, from the graph: [{ id, parentId, resource, text?, isFoldable?, slot? }].
// A resource is its path; the instances of a kind made of two sorts are instance:{kind}; the tree of a kind tree:{kind}
export function sideItemListBuild(graph, rootPath = '/') {
  const root = graph.get(rootPath);
  if (!root) return [];
  const itemList = [{ id: rootPath, parentId: null, resource: root, text: '', isDescendantFoldable: false }];
  const resourceAdd = (resource, parentId) => {
    itemList.push({ id: resource.path, parentId, resource });
    // what it holds, under it
    for (const held of graph.childListOf(resource.path)) itemList.push({ id: held.path, parentId: resource.path, resource: held });
  };
  const kindList = graph.childListOf(rootPath).sort((one, two) => KIND_ORDER.indexOf(one.kind) - KIND_ORDER.indexOf(two.kind));
  for (const kind of kindList) {
    const subList = graph.childListOf(kind.path).filter((one) => one.isCollection && !one.isTree);
    const resourceList = graph.childListOf(kind.path).filter((one) => !one.isCollection && !one.isTree);
    itemList.push({ id: kind.path, parentId: rootPath, resource: kind, text: kind.isCollection ? kind.text : '', isFoldable: true });
    if (subList.length === 0) {
      for (const resource of resourceList) resourceAdd(resource, kind.path);
    } else {
      // a kind made of two sorts: its own instances (named by the kind when it has a word for them), then each kind under it
      const instanceId = `instance:${kind.path}`;
      itemList.push({ id: instanceId, parentId: kind.path, resource: { ...kind, label: kind.labelOwn ?? 'Instances' }, text: '' });
      for (const resource of resourceList) resourceAdd(resource, instanceId);
      for (const sub of subList) {
        itemList.push({ id: sub.path, parentId: kind.path, resource: sub.kind === 'pool' ? { ...sub, label: 'Pools' } : sub });
        for (const resource of graph.childListOf(sub.path)) resourceAdd(resource, sub.path);
      }
    }
    // the tree of the kind, under its resources
    if (kind.hasTree) itemList.push({ id: `tree:${kind.path}`, parentId: kind.path, kindPath: kind.path, isFoldable: true, slot: { mark: treeHeadMarkOf(SIDE_TREE_HEAD) } });
  }
  return itemList;
}

// the item standing for a resource: itself, or for what stands in the tree of a kind, that tree
export function sideItemIdOf(graph, path) {
  const resource = graph.get(path);
  if (!resource?.isTree) return path;
  const kind = graph.chainOf(path).reverse().find((one) => one.hasTree);
  return kind ? `tree:${kind.path}` : null;
}

export function sideNodeOf(item, { isFocus }) {
  return iconNodeBuild(item.resource, { id: item.id, width: 0, height: SIDE_ROW, text: item.text, isFocus, isBadgeUnder: true });
}

// how the one shown is joined: a dashed line along the right edge to each, the arrow at what is used.
// width: the width of the tree
export function sideRelationFinish(graph, path, width) {
  return (diagram, layout) => {
    const focus = graph.get(path);
    const rowById = new Map(layout.rowList.map((row) => [row.item.id, row]));
    const shownRowOf = (resourcePath) => {
      const id = sideItemIdOf(graph, resourcePath);
      return id === null ? null : rowById.get(layout.shownIdOf(id)) ?? null;
    };
    const handleAdd = (node, handle) => {
      node.handles = node.handles ?? [];
      if (!node.handles.some((item) => item.id === handle.id)) node.handles.push(handle);
      return handle.id;
    };
    const focusRow = focus ? shownRowOf(focus.path) : null;
    // only for a resource drawn as itself: a kind, the overview or one folded away has none
    if (!focusRow || focusRow.item.id !== focus.path || focus.isCollection) return;
    const xTrunk = width - 4;
    const seen = new Set();
    const endList = [];
    const relationAdd = (userPath, usedPath, label, isFocusUser) => {
      const source = shownRowOf(userPath);
      const target = shownRowOf(usedPath);
      if (!source || !target || source === target || seen.has(`${source.item.id}>${target.item.id}`)) return;
      seen.add(`${source.item.id}>${target.item.id}`);
      const other = isFocusUser ? target : source;
      // under the name of the other end: how it is joined to the one shown (not on a kind standing in for it)
      if (other.item.id === (isFocusUser ? usedPath : userPath)) other.node.data = { ...other.node.data, text: t(label) };
      const line = { ...lineOf(`relation:${source.item.id}>${target.item.id}`, [source.node.id, handleAdd(source.node, handleOf('relation', 'out', 'right', 'text'))], [target.node.id, handleAdd(target.node, handleOf('related', 'in', 'right', 'text'))], LINE_RELATED),
        renderer: { type: 'polyline' }, route: { waypoints: [] }, markerEnd: 'arrowClosed' };
      diagram.connections.push(line);
      endList.push([line, source, target]);
    };
    for (const edge of graph.edgeList) {
      if (edge.source === focus.path) relationAdd(edge.source, edge.target, edge.label, true);
      else if (edge.target === focus.path) relationAdd(edge.source, edge.target, edge.label, false);
    }
    for (const node of diagram.nodes) if (node.handles?.length) textHandleFinish(node);
    // the trunk of a relation meets each end at the height of its title, once what each says is known
    for (const [line, ...endPair] of endList) line.route.waypoints = endPair.map((end) => ({ x: xTrunk, y: end.middle - titleRiseOf(end.node.data) }));
  };
}

// the whole panel at once, as Side.jsx draws it (for tests, and anything drawing it without React).
// foldedIdList: the items folded; slotHeightById: how high the tree of each kind is, as the panel measured it
export function sideDiagramBuild(graph, path, width, foldedIdList = [], rootPath = '/', slotHeightById = {}) {
  const itemList = sideItemListBuild(graph, rootPath);
  if (itemList.length === 0) return null;
  return iconTreeBuild(itemList, { ...SIDE_TREE_OPTION, isSlant: SIDE_IS_SLANT, defaults: DEFAULTS, nodeOf: sideNodeOf, diagramFinish: sideRelationFinish(graph, path, width),
    width, foldedIdSet: new Set(foldedIdList), focusId: sideItemIdOf(graph, graph.get(path) ? path : rootPath), slotHeightById });
}
