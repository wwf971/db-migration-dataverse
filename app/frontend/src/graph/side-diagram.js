// The side panel (doc/dmt_impl_ui_side.md): the tree of every resource, the same whatever is shown.
//
//   ◯ Overview
//   ⊟╲                              the first level: the kinds, each folded or open by its reader. A
//   │ ◯ API systems                 child hangs on a line down from its parent that enters it on a slant
//   │   └─◯ Dataverse Web API       of 45°; the fold of a kind is where its slant leaves the trunk
//   ⊟─◯ Connections                 a kind made of two sorts says so: its instances, and the kind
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
import { t } from '../i18n.js';
import { DEFAULTS, LINE, LINE_RELATED, handleOf, iconNodeBuild, lineOf } from './graph-diagram.js';

export const SIDE_ROW = 36;
const ROW_GAP = 2;
const INDENT = 20;
// the first level stands farther right than a step: its slant leaves the trunk where the fold of the
// kind stands (the middle of the fold is the fork), and runs far enough past the fold to be seen.
// The slant leaves a square fold through its corner
const KIND_X = 30;
// room under the overview, so the fold of the first kind stands clear of its mark (and of the ring of
// the mark when the overview is shown)
const ROOT_GAP = 10;
const TRUNK_ROOM = 14;
// the middle of the mark of an icon node from its left; the mark of the one shown is larger, and
// its node is moved left by half the difference, so its middle is where any other's is
const MARK_MIDDLE = 13;
const FOCUS_SHIFT = 3;
const KIND_ORDER = ['api', 'connection', 'database', 'schema', 'plan', 'execution'];

// graph: a ResourceGraph; path: the resource shown; width: the room of the panel; collapsedSet: the
// paths of the kinds the reader folded. Answers { diagram, toggleList: [{ path, x, y, isCollapsed }] }:
// the diagram, and where the folds of the first level stand in it (the middle of each)
export function sideDiagramBuild(graph, path, width, collapsedSet = new Set()) {
  const root = graph.get('/');
  if (!root) return null;
  const focus = graph.get(path) ?? root;
  const nodes = [];
  const connections = [];
  const toggleList = [];
  const handleByNode = new Map();
  const handleAdd = (node, handle) => {
    const list = handleByNode.get(node.id) ?? [];
    if (!list.some((item) => item.id === handle.id)) list.push(handle);
    handleByNode.set(node.id, list);
    return handle.id;
  };
  // where a node stands, whoever is shown: its level and its row. The node itself is moved for the
  // larger mark of the one shown; every line is computed from here
  const placeByNode = new Map();
  const nodeByPath = new Map();
  let row = 0;
  const xRight = width - TRUNK_ROOM;
  const rowAdd = (node, level, resourcePath) => {
    const x = level === 0 ? 0 : KIND_X + (level - 1) * INDENT;
    const y = row * (SIDE_ROW + ROW_GAP) + (row > 0 ? ROOT_GAP : 0);
    const shift = node.data.isFocus ? FOCUS_SHIFT : 0;
    node.size = { width: xRight - x + shift, height: SIDE_ROW };
    node.position = { x: x - shift, y };
    placeByNode.set(node, { x, y, middle: y + SIDE_ROW / 2 });
    nodes.push(node);
    if (resourcePath) nodeByPath.set(resourcePath, node);
    row += 1;
    return node;
  };
  // a child under its parent: down from the mark of the parent, then into the mark of the child on a
  // slant of 45 degrees. The lines of one parent share the way down. Both places are those of the
  // level and the row, so the line is the same whoever is shown
  const forkOf = (parent, child) => {
    const xDown = placeByNode.get(parent).x + MARK_MIDDLE;
    const to = placeByNode.get(child);
    return { x: xDown, y: to.middle - (to.x - xDown) };
  };
  const branch = (parent, child) => {
    connections.push({ ...lineOf(`branch:${child.id}`, [parent.id, handleAdd(parent, handleOf('down', 'out', 'bottom'))], [child.id, handleAdd(child, handleOf('in', 'in', 'left'))], LINE),
      // the slant ends where the edge of any mark is; into the larger mark of the one shown the line
      // goes on straight, under the mark, so the slant stays at 45 degrees whoever is shown
      renderer: { type: 'polyline' }, route: { waypoints: [forkOf(parent, child), { x: placeByNode.get(child).x, y: placeByNode.get(child).middle }] } });
  };
  const nodeOf = (resource, { id, label, text } = {}) => iconNodeBuild(label ? { ...resource, label } : resource, { id: id ?? `r:${resource.path}`, width: 0, height: SIDE_ROW, text, isFocus: resource === focus, isBadgeUnder: true });
  const resourceAdd = (resource, level, parent) => {
    const node = rowAdd(nodeOf(resource), level, resource.path);
    branch(parent, node);
    // what it holds, under it
    for (const held of graph.childListOf(resource.path)) branch(node, rowAdd(nodeOf(held), level + 1, held.path));
  };

  const rootNode = rowAdd(nodeOf(root, { text: '' }), 0, '/');
  const kindList = graph.childListOf('/').sort((one, two) => KIND_ORDER.indexOf(one.kind) - KIND_ORDER.indexOf(two.kind));
  // a kind folded stands for everything under it: the one shown, the ends of its lines
  const standInByPath = new Map();
  for (const kind of kindList) {
    const subList = graph.childListOf(kind.path).filter((one) => one.isCollection);
    const resourceList = graph.childListOf(kind.path).filter((one) => !one.isCollection);
    const isFoldable = kind.isCollection && (resourceList.length > 0 || subList.length > 0);
    const isCollapsed = isFoldable && collapsedSet.has(kind.path);
    const insideList = [...resourceList, ...subList, ...subList.flatMap((sub) => graph.childListOf(sub.path))].flatMap((one) => [one, ...graph.childListOf(one.path)]);
    const kindNode = rowAdd(iconNodeBuild(kind, { id: `r:${kind.path}`, width: 0, height: SIDE_ROW, text: kind.isCollection ? kind.text : '', isBadgeUnder: true,
      isFocus: kind === focus || (isCollapsed && insideList.includes(focus)) }), 1, kind.path);
    branch(rootNode, kindNode);
    // the fold stands on the fork, where the slant into the kind leaves the trunk
    if (isFoldable) toggleList.push({ path: kind.path, ...forkOf(rootNode, kindNode), isCollapsed });
    if (isCollapsed) {
      for (const one of insideList) standInByPath.set(one.path, kindNode);
      continue;
    }
    if (subList.length === 0) {
      for (const resource of resourceList) resourceAdd(resource, 2, kindNode);
      continue;
    }
    // a kind made of two sorts: its own instances, then each kind under it
    const instanceNode = rowAdd(iconNodeBuild({ ...kind, label: 'Instances' }, { id: `instance:${kind.path}`, width: 0, height: SIDE_ROW, text: '', isBadgeUnder: true }), 2, null);
    branch(kindNode, instanceNode);
    for (const resource of resourceList) resourceAdd(resource, 3, instanceNode);
    for (const sub of subList) {
      const subNode = rowAdd(nodeOf(sub, { label: sub.kind === 'pool' ? 'Pools' : undefined }), 2, sub.path);
      branch(kindNode, subNode);
      for (const resource of graph.childListOf(sub.path)) resourceAdd(resource, 3, subNode);
    }
  }

  // ----- how the one shown is joined: a dashed line along the right edge to each, the arrow at what is used
  const visibleOf = (resourcePath) => nodeByPath.get(resourcePath) ?? standInByPath.get(resourcePath) ?? null;
  const focusNode = visibleOf(focus.path);
  const xTrunk = width - 4;
  const relationSeen = new Set();
  const relationAdd = (userPath, usedPath, label, isFocusUser) => {
    const source = visibleOf(userPath);
    const target = visibleOf(usedPath);
    if (!source || !target || source === target || relationSeen.has(`${source.id}>${target.id}`)) return;
    relationSeen.add(`${source.id}>${target.id}`);
    const other = isFocusUser ? target : source;
    // under the name of the other end: how it is joined to the one shown (not on a kind standing in for it)
    if (nodeByPath.get(isFocusUser ? usedPath : userPath) === other) other.data = { ...other.data, text: t(label) };
    connections.push({ ...lineOf(`relation:${source.id}>${target.id}`, [source.id, handleAdd(source, handleOf('relation', 'out', 'right', 'body'))], [target.id, handleAdd(target, handleOf('related', 'in', 'right', 'body'))], LINE_RELATED),
      renderer: { type: 'polyline' }, route: { waypoints: [{ x: xTrunk, y: placeByNode.get(source).middle }, { x: xTrunk, y: placeByNode.get(target).middle }] }, markerEnd: 'arrowClosed' });
  };
  if (focusNode && nodeByPath.get(focus.path) === focusNode && !focus.isCollection) {
    for (const edge of graph.edgeList) {
      if (edge.source === focus.path) relationAdd(edge.source, edge.target, edge.label, true);
      else if (edge.target === focus.path) relationAdd(edge.source, edge.target, edge.label, false);
    }
  }
  for (const node of nodes) if (handleByNode.has(node.id)) node.handles = handleByNode.get(node.id);
  return { diagram: { defaults: DEFAULTS, nodes, connections }, toggleList };
}
