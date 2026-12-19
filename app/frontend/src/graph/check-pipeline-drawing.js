// The drawing the read-only scenes under a check action share (graph/check-column-scene.js: a column
// compared; graph/check-rows-scene.js: how a row finds its row, which rows are checked): values coming
// in from the left, each through the cards of what it goes through, into the leaves of a logic
// expression that holds them together, and what that judges:
//
//   [column] ─▶ [step] ─▶ [step] ──┐                    the top band
//                                  ├─▶ [leaf] ─┐
//                                  │           ├─▶ [AND] ─▶ [result]
//                                  └─▶ [leaf] ─┘
//   [column] ─▶ [step] ────────────┘                    the bottom band
//
// The expression is drawn by the one drawing of logic expressions (logicDiagramBuild of the kit); its
// leaves are reached by lines from the parts (a leaf reached from both bands: the top's into the upper
// part of its left side, the bottom's into the lower part). The lines are routed between the columns of
// cards by the lane router of the framework, so a line skipping a depth passes no card.
//
//   pipelineDrawingBuild({ partBy, leafList, tree, result?, pathList?, branchList?, noteList, word })
//     partBy     Map id -> a card (renderer, size, data, handles 'left' / 'right') and its band: top | bottom
//     tree       a logic expression whose leaves are leafList: { title, text?, tone?, topPath, bottomPath },
//                a path the ids of the parts a value goes through, its first a column; or null (parts alone)
//     result     { title, text?, tone? }: what the expression judges; otherwise: what it is when it does not hold
//     pathList   the paths drawn when there is no expression (a column not compared)
//     branchList [{ path, fromHandle?, leafIndex? }]: a way some values take off a path (the values a mapping
//                lacks): its path starts on the parts of another and goes on through parts of its own, in a row
//                of its own, leaving the last part it shares by fromHandle (else 'right'); it ends on its last
//                part (what becomes of the row), or joins the leaf leafIndex
//     noteList   [{ head, text, tone }]: what is said beside it, under everything
//
// Pure: no store, no api (tests/check.test.mjs).
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerLanesAcross } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeLayers.js';
import { powerPlatformNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/power-platform-node-registry.js';
import { logicDiagramBuild } from '@wwf971/react-comp-misc/mui/logic-expr.js';

const DEFAULTS = { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'arrowClosed', style: { stroke: '#94a3b8', strokeWidth: 1.25 } } };
export const PIPE_COLUMN_WIDTH = 210;
export const PIPE_PART_WIDTH = 200;
// a map is drawn as its pairs up to this many, else said in words
export const PIPE_MAP_ROW_MAX = 24;
const GAP_X = 56;
const BAND_GAP = 34;
const STACK_GAP = 18;
// the leaves of the drawing of a logic expression stand one under another this far (logicDiagramBuild)
const LEAF_ROW = 64;
const NOTE_WIDTH = 320;
const LANE_MARGIN = 16;
const BAND_LIST = ['top', 'bottom'];

// a card a value goes through: in at its left, out at its right (body: an operator card)
export const pipeHandleListOf = (isBody) => ['left', 'right'].map((side) => ({ id: side, direction: side === 'left' ? 'in' : 'out', anchor: { ...(isBody ? { target: 'body' } : {}), side } }));

// a column (or a table) a value comes from: a note card, its tag saying the side
export const pipeColumnCardOf = ({ title, tag, text, tone }) => ({ renderer: { type: 'card-note' }, size: { width: PIPE_COLUMN_WIDTH, height: 'auto' }, handles: pipeHandleListOf(false), data: { title, tag, text, tone } });

// rough heights of what is drawn, to place one band under another before anything is drawn (rather tall
// than short: a band starts under the one before)
const linesOf = (text, width) => Math.max(1, Math.ceil([...String(text ?? '')].reduce((sum, letter) => sum + (letter.charCodeAt(0) > 0x2e7f ? 12 : 6.6), 0) / Math.max(40, width - 28)));
function heightOf(node) {
  const width = node.size?.width ?? PIPE_PART_WIDTH;
  if (node.renderer.type === 'operator-mapping') return 70 + (node.data.rows?.length ?? 0) * 27;
  if (node.renderer.type === 'operator-abandon') return 34;
  if (node.renderer.type === 'card-note') return 22 + linesOf(node.data.title, width) * 18 + (node.data.text ? linesOf(node.data.text, width) * 17 : 0);
  return 34 + linesOf(node.data.name, width) * 18 + (node.data.description ? linesOf(node.data.description, width) * 17 : 0);
}

// a group of the drawing of a logic expression: a label of its operator (AND, OR, NOT)
const isGroupNode = (node) => node.renderer?.type === 'card-label';
// the height a card is drawn with, close to what its words take (a card of a lane stands by its middle, so the line
// through the cards of a row is straight): a title, then its lines
const LINE_HEIGHT = 12.5;
const textLinesOf = (text, width) => Math.max(1, Math.ceil([...String(text ?? '')].reduce((sum, letter) => sum + (letter.charCodeAt(0) > 0x2e7f ? 9.5 : 5.2), 0) / (width - 18)));
export function pipeCardHeightOf(node) {
  const width = node.size?.width ?? PIPE_PART_WIDTH;
  if (node.renderer.type === 'card-note') return 26 + (textLinesOf(`${node.data.title ?? ''} ${node.data.tag ?? ''}`, width) - 1) * LINE_HEIGHT + (node.data.text ? textLinesOf(node.data.text, width) * LINE_HEIGHT : 0);
  if (node.renderer.type === 'operator-text') return 41 + (node.data.description ? textLinesOf(node.data.description, width) * LINE_HEIGHT : 0);
  return heightOf(node);
}

// the lines of a drawing routed between its columns of cards, passing no card; the two ends of an expression (Yes, No)
// keep the way they are drawn with
const pipeLinesRoute = (diagram) => (diagram.connections.length ? diagramArrangeApply(diagram, diagramArrangerLanesAcross, { registry: powerPlatformNodeRegistry, laneMargin: LANE_MARGIN }).diagram : diagram);

// a drawing from its cards and its lines: the handles unmarked (nothing is drawn from here), the notes under everything
export function pipeDiagramOf({ nodes, connections, noteList = [], bottom = 0 }) {
  let y = bottom + BAND_GAP;
  const noteNodeList = noteList.map((note, index) => {
    const node = { id: `note:${index}`, renderer: { type: 'card-note' }, size: { width: NOTE_WIDTH, height: 'auto' }, handles: [], isPositionLocked: true,
      data: { title: note.head, text: note.text, tone: note.tone ?? 'slate', variant: 'bar' }, position: { x: 0, y } };
    y += heightOf(node) + STACK_GAP;
    return node;
  });
  return { defaults: DEFAULTS, nodes: [...nodes.map((node) => ({ ...node, isPositionLocked: true, handles: (node.handles ?? []).map((handle) => ({ ...handle, isMarkerHidden: true })) })), ...noteNodeList], connections };
}

const withoutBand = ({ band, ...node }) => node; // eslint-disable-line no-unused-vars
const pathsOfLeaf = (leaf) => [leaf.topPath, leaf.bottomPath].filter((path) => path?.length);

// Where everything stands. The parts by their depth along their paths (a column: 0), each band in rows:
// the first path in the first row, a path going through parts of its own (a branch: the primary name
// beside the id) in a row of its own, so a line skipping a depth passes no card; the drawing of the
// expression right of the parts, between the bands; the notes under everything, out of the routing (no
// line reaches a note, and one as wide as two columns of parts would make them one column to the router)
export function pipelineDrawingBuild({ partBy, leafList = [], tree = null, result = null, otherwise = null, pathList: pathListGiven = null, branchList = [], noteList = [], word = (text) => text }) {
  const mainPathList = pathListGiven ?? leafList.flatMap(pathsOfLeaf);
  const pathList = [...mainPathList, ...branchList.map((branch) => branch.path).filter((path) => path?.length)];
  const depthOf = new Map();
  const rowOf = new Map();
  const rowCountBy = { top: 0, bottom: 0 };
  for (const path of pathList) {
    const band = partBy.get(path[0])?.band ?? 'top';
    const isNew = path.some((id) => !depthOf.has(id));
    const row = rowCountBy[band];
    path.forEach((id, depth) => {
      if (depthOf.has(id)) return;
      depthOf.set(id, depth);
      rowOf.set(id, row);
    });
    if (isNew) rowCountBy[band] = row + 1;
  }
  const depthMax = Math.max(0, ...depthOf.values());
  const widthAt = Array.from({ length: depthMax + 1 }, (_, depth) => Math.max(0, ...[...depthOf].filter(([, at]) => at === depth).map(([id]) => partBy.get(id)?.size?.width ?? PIPE_PART_WIDTH)));
  const xAt = (depth) => widthAt.slice(0, depth).reduce((sum, width) => sum + width + GAP_X, 0);
  const nodes = [];
  const connections = [];
  const join = (from, fromHandle, to, toHandle) => {
    const id = `${from}>${to}${toHandle === 'left' ? '' : `:${toHandle}`}`;
    if (!connections.some((line) => line.id === id)) connections.push({ id, source: { nodeId: from, handleId: fromHandle }, target: { nodeId: to, handleId: toHandle } });
  };
  // a band: its parts, a row under another, each as high as its highest part
  const bandPlace = (band, top) => {
    let y = top;
    for (let row = 0; row < rowCountBy[band]; row += 1) {
      const inRow = [...depthOf].filter(([id]) => (partBy.get(id).band ?? 'top') === band && rowOf.get(id) === row);
      for (const [id, depth] of inRow) nodes.push({ ...withoutBand(partBy.get(id)), position: { x: xAt(depth), y } });
      y += Math.max(0, ...inRow.map(([id]) => heightOf(partBy.get(id)))) + STACK_GAP;
    }
    return y - STACK_GAP;
  };
  for (const path of mainPathList) path.slice(1).forEach((id, index) => join(path[index], 'right', id, 'left'));
  // a branch leaves the last part it shares by its own handle (fromHandle, else 'right')
  const mainIdSet = new Set(mainPathList.flat());
  for (const branch of branchList) {
    const path = branch.path ?? [];
    path.slice(1).forEach((id, index) => join(path[index], !mainIdSet.has(id) && mainIdSet.has(path[index]) ? branch.fromHandle ?? 'right' : 'right', id, 'left'));
  }
  let bottom = bandPlace(BAND_LIST[0], 0);
  if (tree) {
    const logic = logicDiagramBuild(tree, { leafCardOf: (leaf) => ({ title: leaf.title, text: leaf.text ?? '', tone: leaf.tone ?? 'amber' }), result, otherwise, word });
    // the leaves of the drawing, in the order of the expression (as logicLeafList lists them)
    const leafNodeList = logic.nodes.filter((node) => !['result', 'otherwise'].includes(node.id) && !isGroupNode(node));
    const top = (rowCountBy.top ? bottom : -BAND_GAP) + BAND_GAP;
    const left = depthOf.size ? xAt(depthMax) + widthAt[depthMax] + GAP_X * 1.5 : 0;
    const idOf = (id) => `logic:${id}`;
    // a leaf reached from both bands takes the top's line above the bottom's; from one, at its middle
    const inHandleOf = (leaf, band) => (pathsOfLeaf(leaf).length > 1 ? (band === 'top' ? 'in-s' : 'in-t') : 'in');
    for (const node of logic.nodes) {
      const leaf = leafList[leafNodeList.indexOf(node)];
      const inList = leaf ? (pathsOfLeaf(leaf).length > 1
        ? [{ id: 'in-s', direction: 'in', anchor: { side: 'left', offset: 0.3 } }, { id: 'in-t', direction: 'in', anchor: { side: 'left', offset: 0.7 } }]
        : [{ id: 'in', direction: 'in', anchor: { side: 'left' } }]) : [];
      nodes.push({ ...node, id: idOf(node.id), position: { x: node.position.x + left, y: node.position.y + top }, handles: [...(node.handles ?? []), ...inList] });
    }
    for (const line of logic.connections) connections.push({ ...line, id: idOf(line.id), source: { ...line.source, nodeId: idOf(line.source.nodeId) }, target: { ...line.target, nodeId: idOf(line.target.nodeId) } });
    leafList.forEach((leaf, index) => {
      if (!leafNodeList[index]) return;
      if (leaf.topPath?.length) join(leaf.topPath[leaf.topPath.length - 1], 'right', idOf(leafNodeList[index].id), inHandleOf(leaf, 'top'));
      if (leaf.bottomPath?.length) join(leaf.bottomPath[leaf.bottomPath.length - 1], 'right', idOf(leafNodeList[index].id), inHandleOf(leaf, 'bottom'));
    });
    // a branch joining a leaf comes into it where the path of its band does
    for (const branch of branchList) {
      const leaf = leafList[branch.leafIndex];
      if (!leaf || !leafNodeList[branch.leafIndex] || !branch.path?.length) continue;
      join(branch.path[branch.path.length - 1], 'right', idOf(leafNodeList[branch.leafIndex].id), inHandleOf(leaf, partBy.get(branch.path[0])?.band ?? 'top'));
    }
    bottom = top + Math.max(otherwise ? 1.8 : 1, leafList.length) * LEAF_ROW + 12;
    if (rowCountBy.bottom) bottom = bandPlace('bottom', bottom + BAND_GAP);
  }
  // nothing is drawn from here: the handles stand where the lines are, unmarked
  const diagram = pipeDiagramOf({ nodes, connections });
  const routed = pipeLinesRoute(diagram);
  return { ...routed, nodes: [...routed.nodes, ...pipeDiagramOf({ nodes: [], connections: [], noteList, bottom }).nodes] };
}
