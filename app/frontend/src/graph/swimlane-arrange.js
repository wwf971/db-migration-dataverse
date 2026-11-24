// The swimlane arranger (doc/dmt_impl_ui.md#the-migration-order): cards standing in rows, read top to
// bottom (the rows of the lanes of a diagram), the right-angled lines between rows routed the way the
// lines of a block board are, a lane of its own each, never through a card. It is the app's own: the
// framework's routing (react-doc cloud-dev-vis, the lane router turned a quarter: diagramArrangerLanesDown)
// keeps the cards where they are, and here the rows are first moved apart so the gap between two rows
// is as high as the lanes of the lines turning in it need.
//
//   rows   the cards whose heights overlap (the columns of the lane router, turned): what stands in a
//          row of a lane, and its head
//   gap    the space between two rows: what the lines leaving the row under it (from their top) and
//          entering the row above it (at their bottom) turn in, each in a lane of its own
//   track  where a line goes past the rows between its two ends: a gap between two cards of each of
//          those rows (the caller stands its cards in slots of one width, so these gaps line up), or past
//          the end of a row
//
//   swimlaneArrange(diagram, { connectionIdList?, laneMargin?, gapMin?, fenceRight? }) → diagram
//     a background card (a lane, a group) grows with the gaps inside it and moves with those above it;
//     a card moves with its row; then every line of connectionIdList (all right-angled ones without it)
//     is routed, its label placed clear of the cards; with fenceRight, no line runs left of that x (the
//     labels of the lanes stand there)
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerLanesDown } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeLayers.js';
import { diagramGeometryEstimateBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeOutline.js';
import { diagramColumnListGet, diagramLaneCountByGapGet, diagramLaneWidthOf, diagramLineSceneGet } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeRouter.js';
import { cardDiagramNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/card-diagram-node-registry.js';

// px from a row to the nearest lane of a gap: where a line turns, clear of the cards it leaves
export const SWIMLANE_LANE_MARGIN = 10;
// the outer places under the last row, one a line (the router's LANE_SPACING_OUTER)
const OUTER_STEP = 18;
const FENCE_MARGIN = 400;

// a quarter turn: rows become the router's columns, the top of a card its left
const SIDE_TURNED = { top: 'left', left: 'top', bottom: 'right', right: 'bottom' };
function geometryTurn(geometry) {
  return {
    rectOf: (nodeId) => {
      const rect = geometry.rectOf(nodeId);
      return rect ? { ...rect, x: rect.y, y: rect.x, width: rect.height, height: rect.width } : null;
    },
    endOf: (connection, role) => {
      const end = geometry.endOf(connection, role);
      return end ? { x: end.y, y: end.x, side: SIDE_TURNED[end.side] ?? end.side } : null;
    },
  };
}

// the rows of a diagram and the lanes each gap between them needs: { rowList: [{ top, bottom }], laneCountByGap }
// (gap i stands above row i; gap rowList.length under the last)
export function swimlaneRowListGet(diagram, { connectionIdList, registry = cardDiagramNodeRegistry } = {}) {
  const geometry = diagramGeometryEstimateBuild(diagram, { registry });
  const scene = diagramLineSceneGet(diagram, geometryTurn(geometry), { connectionIdList });
  const columnList = diagramColumnListGet(scene.rectList);
  const columnOf = new Map();
  columnList.forEach((column, index) => column.idList.forEach((id) => columnOf.set(id, index)));
  return { geometry, rowList: columnList.map((column) => ({ top: column.left, bottom: column.right })), laneCountByGap: diagramLaneCountByGapGet(scene.lineList, columnOf) };
}

// the rows moved apart so each gap holds its lanes: half of what a gap lacks is put just under the row
// above it, half just over the row under it, so a background ending in a gap (a lane, a group) grows by
// the half on its side, and the lines turn between the two
export function swimlaneGapFit(diagram, { connectionIdList, laneMargin = SWIMLANE_LANE_MARGIN, gapMin = 0, registry = cardDiagramNodeRegistry } = {}) {
  const { geometry, rowList, laneCountByGap } = swimlaneRowListGet(diagram, { connectionIdList, registry });
  const cutList = [];
  rowList.forEach((row, index) => {
    if (index === 0) return;
    const above = rowList[index - 1];
    const lack = Math.max(gapMin, diagramLaneWidthOf(laneCountByGap.get(index) ?? 0, laneMargin)) - (row.top - above.bottom);
    if (lack > 0) cutList.push({ y: above.bottom + 0.5, add: lack / 2 }, { y: row.top - 0.5, add: lack / 2 });
  });
  // under the last row: its lines turn outside it, one place a line
  const last = rowList.at(-1);
  const below = laneCountByGap.get(rowList.length) ?? 0;
  if (last && below) cutList.push({ y: last.bottom + 0.5, add: below * OUTER_STEP + laneMargin });
  if (!cutList.length) return diagram;
  const shiftOf = (y) => cutList.reduce((sum, cut) => sum + (y > cut.y ? cut.add : 0), 0);
  const nodes = (diagram.nodes ?? []).map((node) => {
    const rect = geometry.rectOf(node.id);
    if (!rect) return node;
    const top = rect.y + shiftOf(rect.y);
    const position = { ...node.position, y: Math.round((node.position.y + top - rect.y) * 10) / 10 };
    if (!rect.isBackground) return { ...node, position };
    return { ...node, position, size: { ...node.size, height: Math.round((rect.y + rect.height + shiftOf(rect.y + rect.height) - top) * 10) / 10 } };
  });
  return { ...diagram, nodes };
}

export function swimlaneArrange(diagram, { connectionIdList, laneMargin = SWIMLANE_LANE_MARGIN, gapMin = 0, fenceRight, registry = cardDiagramNodeRegistry } = {}) {
  const fitted = swimlaneGapFit(diagram, { connectionIdList, laneMargin, gapMin, registry });
  if (!(fitted.connections ?? []).length) return fitted;
  // fenceRight: no line runs left of it (the labels of the lanes): in every row a card from left of everything to it,
  // the router's to keep off and gone once the lines are routed. Farther left than the cards are wide: the router weighs
  // the free tracks nearest a line, and the free room right of the last card is always nearer than past the fence
  const xList = (fitted.nodes ?? []).flatMap((node) => [node.position?.x ?? 0, (node.position?.x ?? 0) + (Number(node.size?.width) || 0)]);
  const left = Math.min(...xList) - (Math.max(...xList) - Math.min(...xList)) - FENCE_MARGIN;
  const fenceList = Number.isFinite(fenceRight) ? swimlaneRowListGet(fitted, { connectionIdList, registry }).rowList.map((row, index) => ({
    id: `swimlane-fence:${index}`, renderer: { type: 'card-brief' }, position: { x: left, y: row.top }, size: { width: fenceRight - left, height: row.bottom - row.top }, data: { title: '' }, handles: [] })) : [];
  const routed = diagramArrangeApply({ ...fitted, nodes: [...(fitted.nodes ?? []), ...fenceList] }, diagramArrangerLanesDown, { registry, laneMargin, ...(connectionIdList ? { connectionIdList } : {}) }).diagram;
  return fenceList.length ? { ...routed, nodes: routed.nodes.filter((node) => !node.id.startsWith('swimlane-fence:')) } : routed;
}
