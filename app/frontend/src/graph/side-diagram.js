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
//   └─◯ Migration plan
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
// conversion, the T-SQL texts with their versions, drawn as folders and files): it is a slot of the
// IconTree, an item under the kind like its resources, filled by a TreeView whose head is a folder
// (Queries) where the branch ends. What stands in such a tree (isTree in the graph) is no item of the
// IconTree; the dashed lines of the one shown reach it all the same, at the end of the words of its
// row (cross-entry lines: a query to the version of the T-SQL text it takes its text from, in the
// tree of another kind), or at what stands in for it when it is folded away.
import { t } from '../i18n.js';
import { iconTreeBuild } from '@wwf971/react-comp-misc/mui/icon-tree-data.js';
import { treeHeadMarkOf } from '@wwf971/react-comp-misc/mui/tree-data.js';
import { TEXT_ANCHOR_GAP } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CardIconData.js';
import { DEFAULTS, LINE, LINE_RELATED, handleOf, iconNodeBuild, textHandleFinish, titleRiseOf } from './graph-diagram.js';

// the overview and the kinds: icon nodes, their count under their name
export const SIDE_ROW = 36;
// what stands under a kind (its resources, what they hold, the trees of a kind): compact rows, a small
// mark and the words on one line, as high as the rows of a tree (SIDE_TREE_HEAD) with the gap
export const SIDE_ROW_COMPACT = 26;
// the dashed lines of the one shown share a trunk this far from the right edge
const TRUNK_INSET = 4;
// the lane of those lines at the right of every row: no node and no row of a tree reaches into it, so a
// line leaving words that fill their row (the anchor TEXT_ANCHOR_GAP after them) still runs left of
// the trunk, long enough for its arrow, whatever the width of the panel (doc/dmt_impl_ui_side.md, 8)
export const SIDE_LANE = TEXT_ANCHOR_GAP + 14 + TRUNK_INSET;
const KIND_ORDER = ['api', 'connection', 'database', 'mig-plan', 'mig-exec', 'mig-report', 'diagram', 'check-plan', 'check-exec', 'check-report', 'playground-list', 'tsql-list', 'sql2fetchxml', 'tsql2csharp', 'tsql2javascript', 'runtime-list', 'sql-query', 'plugin-list'];
// the head of the tree of a kind (Queries) stands where the mark of a node would: its fold is the IconTree's.
// Its rows are as high as a compact row with its gap. The dashed lines come to its rows from the right:
// what a row says and the buttons of the head stand right after their words (isRightClear of TreeView)
export const SIDE_TREE_HEAD = { rowHeight: SIDE_ROW_COMPACT + 2, isHeadArrowShown: false, isRightClear: true };

// how the IconTree of the panel is drawn: straight branches; a fold on every kind (a dot when it holds
// nothing), on the tree of a kind, and nowhere else
export const SIDE_TREE_OPTION = { row: SIDE_ROW, rowGap: 2, indent: 20, foldIndent: 30, rightRoom: SIDE_LANE, slotGap: 6, compact: { row: SIDE_ROW_COMPACT }, lineStyle: LINE };
export const SIDE_IS_SLANT = false;

// What stands under a kind (doc/dmt_impl_ui_side.md#what-stands-under-a-kind), chosen by the reader in the
// panel (uiState side.kindStyle):
//   file   a file tree (the default, the compact style): the resources of the kind and what they hold as
//          rows of a TreeView, filling one slot of the IconTree straight under the kind (files:{kind}),
//          no branch coming to it, folded with the kind
//   icon   compact icon nodes joined by lines, a level one step right of its parent
export const SIDE_KIND_STYLE_LIST = ['file', 'icon'];
export const SIDE_KIND_STYLE_DEFAULT = 'file';

// the kind a path stands under: the node of its chain right under the root of the tool (none for the
// root and for a kind itself)
const kindOf = (graph, path) => { const chain = graph.chainOf(path); return chain.length >= 3 ? chain[1] : null; };

// the slot of the file tree a resource is a row of (files:{kind}), in the file style: whatever stands
// under a kind and is no row of a tree of its own (isTree: the accounts, the queries) nor such a tree
export function sideFileSlotIdOf(graph, path, style = SIDE_KIND_STYLE_DEFAULT) {
  if (style !== 'file') return null;
  const resource = graph.get(path);
  if (!resource || resource.isTree || resource.hasTree) return null;
  const kind = kindOf(graph, path);
  return kind ? `files:${kind.path}` : null;
}

// the items of the panel's IconTree, from the graph: [{ id, parentId, resource, text?, isFoldable?, isCompact?, slot?, isFileTree? }].
// A resource is its path; the instances of a kind made of two sorts are instance:{kind}; the tree of a kind tree:{kind};
// in the file style, the file tree of a kind files:{kind} (isFileTree). The overview and the kinds are icon nodes;
// everything under a kind is a compact row (isCompact), or a row of its file tree
export function sideItemListBuild(graph, rootPath = '/', style = SIDE_KIND_STYLE_DEFAULT) {
  const root = graph.get(rootPath);
  if (!root) return [];
  const itemList = [{ id: rootPath, parentId: null, resource: root, text: '', isDescendantFoldable: false }];
  const resourceAdd = (resource, parentId) => {
    itemList.push({ id: resource.path, parentId, resource });
    // what it holds, under it
    for (const held of graph.childListOf(resource.path)) itemList.push({ id: held.path, parentId: resource.path, resource: held });
  };
  const kindList = graph.childListOf(rootPath).sort((one, two) => KIND_ORDER.indexOf(one.kind) - KIND_ORDER.indexOf(two.kind));
  const slotAdd = (holder, parentId) => itemList.push({ id: `tree:${holder.path}`, parentId, kindPath: holder.path, isFoldable: true, slot: { mark: treeHeadMarkOf(SIDE_TREE_HEAD) } });
  for (const kind of kindList) {
    const subList = graph.childListOf(kind.path).filter((one) => one.isCollection && !one.isTree);
    // a kind under it that is a tree of its own (the pools under the connections): a slot beside the kind's
    const subTreeList = graph.childListOf(kind.path).filter((one) => one.isCollection && one.hasTree);
    const resourceList = graph.childListOf(kind.path).filter((one) => !one.isCollection && !one.isTree);
    itemList.push({ id: kind.path, parentId: rootPath, resource: kind, text: kind.isCollection ? kind.text : '', isFoldable: true });
    if (resourceList.length === 0 && subList.length === 0 && kind.hasTree) {
      // a kind that is all trees (the connections: the accounts, the pools of accounts): the trees alone
      slotAdd(kind, kind.path);
      for (const sub of subTreeList) slotAdd(sub, kind.path);
      continue;
    }
    if (style === 'file') {
      // its resources, what they hold, the kinds under it: rows of one file tree (view/SideFileTree.jsx)
      if (resourceList.length > 0 || subList.length > 0) {
        itemList.push({ id: `files:${kind.path}`, parentId: kind.path, kindPath: kind.path, isFileTree: true, slot: { mark: treeHeadMarkOf(SIDE_TREE_HEAD), isBranchless: true } });
      }
    } else if (subList.length === 0) {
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
    if (kind.hasTree) slotAdd(kind, kind.path);
    for (const sub of subTreeList) slotAdd(sub, kind.path);
  }
  for (const item of itemList) if (item.parentId !== null && item.parentId !== rootPath) item.isCompact = true;
  return itemList;
}

// The rows of the file tree of a kind (view/SideFileTree.jsx): the resources of the kind in the order of the
// graph, what each holds under it, then each kind under the kind as a folder of its resources. A row of a tree
// of its own (an account, a query) is none, nor such a tree. [{ id, parentId, resource, isFolder }], id its path
export function sideFileRowListOf(graph, kindPath) {
  const out = [];
  const heldOf = (path) => graph.childListOf(path).filter((one) => !one.isTree && !one.hasTree);
  const add = (resource, parentId) => {
    const heldList = heldOf(resource.path);
    out.push({ id: resource.path, parentId, resource, isFolder: heldList.length > 0 });
    for (const held of heldList) add(held, resource.path);
  };
  const all = heldOf(kindPath);
  for (const one of all.filter((each) => !each.isCollection)) add(one, null);
  for (const one of all.filter((each) => each.isCollection)) add(one, null);
  return out;
}

// What the trees under the kinds have shown, taken as it is (uiState side.file.knownList, side.pool.knownList),
// for a tree that has kept nothing yet: a folder that appears new starts folded, and what is there the first
// time is no new folder. Read off the graph of a tool, so a kind holding nothing (its file tree is not drawn), a
// kind folded and a tool not shown have theirs before their tree is drawn: the folders of the first resources
// that come to them are new. { fileByKind: { [kind path]: [folder path] }, poolList: [pool:{id}] | null }
export function sideKnownSeedOf(graph, rootPath = '/') {
  const fileByKind = {};
  for (const kind of graph.childListOf(rootPath)) fileByKind[kind.path] = sideFileRowListOf(graph, kind.path).filter((row) => row.isFolder).map((row) => row.id);
  const poolList = graph.get('/pool') ? graph.childListOf('/pool').filter((one) => one.kind === 'pool' && !one.isCollection).map((one) => one.treeKey) : null;
  return { fileByKind, poolList };
}

// the item standing for a resource: itself, or for what stands in the tree of a kind, that tree; in the
// file style, for a row of the file tree of a kind, that file tree
export function sideItemIdOf(graph, path, style = SIDE_KIND_STYLE_DEFAULT) {
  const resource = graph.get(path);
  if (!resource?.isTree) return sideFileSlotIdOf(graph, path, style) ?? path;
  const kind = graph.chainOf(path).reverse().find((one) => one.hasTree);
  return kind ? `tree:${kind.path}` : null;
}

// a kind and the overview: their words on two lines, the mark of an example under the name; under a
// kind, a compact row: the name, the mark of an example right after it, and what it says, dimmed
export function sideNodeOf(item, { isFocus }) {
  if (!item.isCompact) return iconNodeBuild(item.resource, { id: item.id, width: 0, height: SIDE_ROW, text: item.text, isFocus, isBadgeUnder: true });
  const node = iconNodeBuild(item.resource, { id: item.id, width: 0, height: SIDE_ROW_COMPACT, text: item.text, isFocus });
  node.data = { ...node.data, isCompact: true };
  return node;
}

// what touches the one shown: the uses of the graph from it or to it, and, of a T-SQL text, to its
// versions (a query is bound to a version, which the text holds). [{ edge, isFocusUser }]
function focusEdgeListOf(graph, focus) {
  const isInside = (path) => path === focus.path || (focus.kind === 'tsql-text' && path.startsWith(`${focus.path}/`));
  const out = [];
  for (const edge of graph.edgeList) {
    if (isInside(edge.source)) out.push({ edge, isFocusUser: true });
    else if (isInside(edge.target)) out.push({ edge, isFocusUser: false });
  }
  return out;
}

// The words a row of the tree of a kind says of how it is joined to the one shown, by its key in the
// tree (treeKey; a row of a file tree: its path): the trees draw them right after the name, as the panel
// writes them under the name of a node (sideRelationFinish). path: the one shown
export function sideRelationNoteOf(graph, path, style = SIDE_KIND_STYLE_DEFAULT) {
  const focus = graph.get(path);
  const out = new Map();
  if (!focus || (focus.isCollection && !focus.isTree)) return out;
  const rowKeyOf = (resource) => (resource.isTree ? resource.treeKey : sideFileSlotIdOf(graph, resource.path, style) ? resource.path : null);
  for (const { edge, isFocusUser } of focusEdgeListOf(graph, focus)) {
    const other = graph.get(isFocusUser ? edge.target : edge.source);
    const otherKey = other ? rowKeyOf(other) : null;
    if (otherKey && !out.has(otherKey)) out.set(otherKey, t(edge.label));
    // of a T-SQL text shown, a version of it a line reaches: in use
    const own = graph.get(isFocusUser ? edge.source : edge.target);
    if (own && own !== focus && own.isTree && own.treeKey && !out.has(own.treeKey)) out.set(own.treeKey, t('in use'));
  }
  return out;
}

// A row of a tree standing for a resource that is listed somewhere else too: an account (a connection)
// under the pool holding it, whose own row is in the folder of the accounts. Its key in the tree:
// pool:{pool id}/{connection id}. The row a reader chose last (store.sideRowChosen) is the one shown
// when it stands for the resource shown: '' when it is not such a row, or of another resource
export const sideMemberRowOf = (rowKey, path) => {
  const found = /^pool:([^/]+)\/(.+)$/.exec(String(rowKey ?? ''));
  return found && path === `/connection/${found[2]}` ? { key: rowKey, poolKey: `pool:${found[1]}`, poolPath: `/pool/${found[1]}` } : null;
};

// how the one shown is joined: a dashed line along the right edge to each, the arrow at what is used.
// width: the width of the tree. An end is a node of the IconTree, or a row of the tree of a kind (an
// anchor the IconTree measured in its slot), or what stands in for either when it is folded away.
// rowChosen: the row of a tree a reader chose last (sideMemberRowOf): when it stands for the one shown,
// the lines leave from it, and one more joins it to the row of the resource itself ("is")
export function sideRelationFinish(graph, path, width, rowChosen = '', style = SIDE_KIND_STYLE_DEFAULT) {
  return (diagram, layout) => {
    const focus = graph.get(path);
    const rowById = new Map(layout.rowList.map((row) => [row.item.id, row]));
    const slotIdSet = new Set(layout.slotList.map((slot) => slot.item.id));
    const anchorById = layout.anchorById ?? {};
    // { id, row } (a node) or { id, anchor } (a row of a tree), and whether it is the resource itself
    const endOf = (resourcePath) => {
      const resource = graph.get(resourcePath);
      if (!resource) return null;
      const fileSlotId = sideFileSlotIdOf(graph, resourcePath, style);
      if (fileSlotId) {
        const shownId = layout.shownIdOf(fileSlotId);
        // the file tree is folded away inside its kind: the kind stands in
        if (shownId !== fileSlotId || !slotIdSet.has(fileSlotId)) {
          const row = rowById.get(shownId) ?? null;
          return row ? { id: row.item.id, row, isSelf: false } : null;
        }
        // its row, or the row of the folder it is folded in
        const kindPath = fileSlotId.slice('files:'.length);
        for (let one = resource; one && one.path !== kindPath; one = graph.get(one.parent)) {
          if (anchorById[one.path]) return { id: one.path, anchor: anchorById[one.path], isSelf: one === resource };
        }
        return null;
      }
      if (!resource.isTree) {
        const id = sideItemIdOf(graph, resourcePath, style);
        const row = id === null ? null : rowById.get(layout.shownIdOf(id)) ?? null;
        return row ? { id: row.item.id, row, isSelf: row.item.id === resourcePath } : null;
      }
      const kind = graph.chainOf(resourcePath).reverse().find((one) => one.hasTree);
      if (!kind) return null;
      const slotId = `tree:${kind.path}`;
      const shownId = layout.shownIdOf(slotId);
      // the tree is folded away inside a kind: the kind stands in
      if (shownId !== slotId || !slotIdSet.has(slotId)) {
        const row = rowById.get(shownId) ?? null;
        return row ? { id: row.item.id, row, isSelf: false } : null;
      }
      // its row, or the row of what holds it (a folder folded), or the head of the tree
      for (let one = resource; one && one !== kind; one = graph.get(one.parent)) {
        const anchor = one.treeKey ? anchorById[one.treeKey] : null;
        if (anchor) return { id: one.treeKey, anchor, isSelf: one === resource };
      }
      return anchorById[slotId] ? { id: slotId, anchor: anchorById[slotId], isSelf: false } : null;
    };
    const handleAdd = (node, handle) => {
      node.handles = node.handles ?? [];
      if (!node.handles.some((item) => item.id === handle.id)) node.handles.push(handle);
      return handle.id;
    };
    // only for a resource drawn as itself: a kind, the overview or one folded away has none
    if (!focus || (focus.isCollection && !focus.isTree)) return;
    // the row a reader chose, standing for the one shown (an account under its pool): its row, or, folded
    // away, the folder of its pool, or the head of the tree of the pools
    const member = sideMemberRowOf(rowChosen, path);
    const anchorEndOf = (key) => (anchorById[key] ? { id: key, anchor: anchorById[key], isSelf: true } : null);
    const memberEnd = member ? anchorEndOf(member.key) : null;
    const focusEnd = memberEnd ?? endOf(focus.path);
    if (!focusEnd?.isSelf) return;
    const xTrunk = width - TRUNK_INSET;
    const seen = new Set();
    const endList = [];
    const endAt = (resourcePath) => (memberEnd && resourcePath === focus.path ? memberEnd : endOf(resourcePath));
    const relationAdd = (userPath, usedPath, label, isFocusUser) => {
      // the pool holding the row chosen: the row stands in it, no line says so
      if (member && (userPath === member.poolPath || usedPath === member.poolPath)) return;
      const source = endAt(userPath);
      const target = endAt(usedPath);
      if (!source || !target || source.id === target.id || seen.has(`${source.id}>${target.id}`)) return;
      seen.add(`${source.id}>${target.id}`);
      const other = isFocusUser ? target : source;
      // under the name of the other end: how it is joined to the one shown (a node; a row of a tree says it itself: sideRelationNoteOf)
      if (other.row && other.isSelf) other.row.node.data = { ...other.row.node.data, text: t(label) };
      const ref = (end, side) => (end.row
        ? { nodeId: end.row.node.id, handleId: handleAdd(end.row.node, handleOf(side === 'source' ? 'relation' : 'related', side === 'source' ? 'out' : 'in', 'right', 'text')) }
        : { position: { x: end.anchor.x, y: end.anchor.y } });
      const line = { id: `relation:${source.id}>${target.id}`, source: ref(source, 'source'), target: ref(target, 'target'), style: LINE_RELATED,
        renderer: { type: 'polyline' }, route: { waypoints: [] }, markerEnd: 'arrowClosed' };
      diagram.connections.push(line);
      endList.push([line, source, target]);
    };
    for (const { edge, isFocusUser } of focusEdgeListOf(graph, focus)) relationAdd(edge.source, edge.target, edge.label, isFocusUser);
    // the row chosen and the row of the resource itself (folded away: what stands in for it)
    if (memberEnd) {
      const own = endOf(focus.path);
      if (own && own.id !== memberEnd.id) {
        const line = { id: `relation:${memberEnd.id}>${own.id}`, source: { position: { x: memberEnd.anchor.x, y: memberEnd.anchor.y } },
          target: own.row ? { nodeId: own.row.node.id, handleId: handleAdd(own.row.node, handleOf('related', 'in', 'right', 'text')) } : { position: { x: own.anchor.x, y: own.anchor.y } },
          style: LINE_RELATED, renderer: { type: 'polyline' }, route: { waypoints: [] }, markerEnd: 'arrowClosed' };
        diagram.connections.push(line);
        endList.push([line, memberEnd, own]);
      }
    }
    for (const node of diagram.nodes) if (node.handles?.length) textHandleFinish(node);
    // the trunk of a relation meets each end at the height of its title (of a row of a tree, its middle), once what each says is known
    const yOf = (end) => (end.row ? end.row.middle - titleRiseOf(end.row.node.data) : end.anchor.y);
    for (const [line, ...endPair] of endList) line.route.waypoints = endPair.map((end) => ({ x: xTrunk, y: yOf(end) }));
  };
}

// the whole panel at once, as Side.jsx draws it (for tests, and anything drawing it without React).
// foldedIdList: the items folded; slotHeightById: how high the tree of each kind is, as the panel measured it;
// anchorById: where the rows of those trees are, as the panel measured them (IconTree.jsx)
export function sideDiagramBuild(graph, path, width, foldedIdList = [], rootPath = '/', slotHeightById = {}, anchorById = {}, rowChosen = '', style = SIDE_KIND_STYLE_DEFAULT) {
  const itemList = sideItemListBuild(graph, rootPath, style);
  if (itemList.length === 0) return null;
  return iconTreeBuild(itemList, { ...SIDE_TREE_OPTION, isSlant: SIDE_IS_SLANT, defaults: DEFAULTS, nodeOf: sideNodeOf, diagramFinish: sideRelationFinish(graph, path, width, rowChosen, style),
    width, foldedIdSet: new Set(foldedIdList), focusId: sideItemIdOf(graph, graph.get(path) ? path : rootPath, style), slotHeightById, anchorById });
}
