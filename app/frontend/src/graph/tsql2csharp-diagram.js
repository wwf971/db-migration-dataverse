// The plan of a C# program as a diagram (doc/s2f_impl_ui.md#the-plan-of-a-program): the layer over
// the card diagram framework that fills it with the steps of a conversion (tsql2csharp). The nodes
// are the icon nodes of the framework; where they stand and how the lines run is the rows arranger's
// (card-diagram-arrange.md#the-rows-arranger of cloud-dev-vis). Nothing here draws.
//
//   ◯ 1 Read answers                      a row per step, from the top in the order they run
//   │   rows: r ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┐
//   ◯ 2 Keep the rows of WHERE ┆          a step under the one whose rows it takes; the rows that
//   │                          ▼          are joined to them stand a column to the right, from
//   │                          ◯ 3 Read details            their read down to the join
//   │                          │
//   │                          ◯ 4 Group into detail
//   │                          │
//   ◯ 5 Join ──────────────────┘          a dashed line: a read that takes the keys of the rows of
//   ├───────────────────────┐             an earlier step (only the rows the join needs are read),
//   ◯ 6 Compute the columns │             leaving from the line that names those rows
//   │                       └──◯ 8 ...
//   ◯ 7 Write the result                  rows used again further down, in another column: a line of
//                                         its own in the channel between the columns, clear of the steps
//
// What this file says is the structure: the column of a step (its lane) and the side of a step each
// line ends on. A node carries `link`: the id of its step. Which step is chosen is not said here,
// so choosing one draws nothing again: the page marks it (view/Tsql2Csharp.jsx).
import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramArrangerRows } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeRows.js';
import { cardDiagramNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/card-diagram-node-registry.js';
import { DEFAULTS, LINE, LINE_RELATED, handleOf, lineOf, textHandleFinish, underOffsetOf } from './graph-diagram.js';
import { t } from '../i18n.js';

const ROW = 38;
const ROW_GAP = 10;
const LANE_GAP = 24;
// a column is as wide as the room allows, between what a title needs to be read and what is too far to follow a line
const LANE_WIDTH_MIN = 176;
const LANE_WIDTH_MAX = 300;
const LANE_WIDTH_CANVAS = 232;
// what a step is, as the mark of its node
const KIND_ICON = { read: 'database', filter: 'filter', join: 'link', exists: 'search', split: 'split', window: 'hash', group: 'layers', pivot: 'table', select: 'table-properties', distinct: 'list-checks', order: 'list-todo', top: 'hash',
  prefix: 'hash', output: 'file-spreadsheet' };
const KIND_TONE = { read: 'blue', filter: 'amber', join: 'violet', exists: 'amber', split: 'teal', window: 'teal', group: 'teal', pivot: 'teal', select: 'slate', distinct: 'slate', order: 'slate', top: 'slate', prefix: 'slate',
  output: 'green' };

export const planNodeId = (stepId) => `step:${stepId}`;

// plan: the plan of a conversion ({ stepList, readList }); width: the room there is for it, so its
// columns share it; without one (a canvas the reader zooms) each column has the room of a long title.
// Answers a diagram ({ nodes, connections })
export function planDiagramBuild(plan, width = 0) {
  const laneCount = Math.max(1, ...plan.stepList.map((step) => step.lane + 1));
  // on a canvas that zooms, a column is as wide as its titles need, so a fit of the camera fills the room with words
  const laneWidth = width > 0 ? Math.round(Math.max(LANE_WIDTH_MIN, Math.min(LANE_WIDTH_MAX, (width - LANE_GAP * (laneCount - 1)) / laneCount))) : LANE_WIDTH_CANVAS;
  const readById = new Map(plan.readList.map((read) => [read.id, read]));
  const stepById = new Map(plan.stepList.map((step) => [step.id, step]));
  const nodeById = new Map();
  const handleAdd = (node, handle) => {
    if (!node.handles.some((item) => item.id === handle.id)) node.handles.push(handle);
    return handle.id;
  };
  const nodes = plan.stepList.map((step) => {
    const read = readById.get(step.read);
    const node = {
      id: planNodeId(step.id), renderer: { type: 'card-icon' }, link: step.id,
      position: { x: 0, y: 0 }, size: { width: laneWidth, height: ROW },
      // under the title: of a read, which query it sends and whose keys it takes; of another step, the rows it answers
      data: { title: `${step.index}  ${t(step.title)}`, text: read ? readTextOf(read) : step.var ? t('rows: {name}', { name: step.var }) : t('a CSV file'), icon: KIND_ICON[step.kind] ?? 'boxes', tone: KIND_TONE[step.kind] ?? 'slate' },
      handles: [],
    };
    nodeById.set(step.id, node);
    return node;
  });
  const connections = [];
  for (const step of plan.stepList) {
    const node = nodeById.get(step.id);
    for (const inputId of step.inputList) {
      const source = nodeById.get(inputId);
      if (!source) continue;
      const laneFrom = stepById.get(inputId).lane;
      // the rows of the column to the right come down their column and turn into the join at the end of its
      // words; rows of a column to the left (computed earlier, used again here) come in at the mark
      const target = laneFrom > step.lane ? handleAdd(node, handleOf('in-beside', 'in', 'right', 'text')) : laneFrom < step.lane ? handleAdd(node, handleOf('in-left', 'in', 'left')) : handleAdd(node, handleOf('in', 'in', 'top'));
      connections.push(lineOf(`rows:${inputId}>${step.id}`, [source.id, handleAdd(source, handleOf('out', 'out', 'bottom'))], [node.id, target], LINE));
    }
    const keySource = step.keyInput ? nodeById.get(step.keyInput) : null;
    if (keySource) {
      connections.push({ ...lineOf(`keys:${step.keyInput}>${step.id}`, [keySource.id, handleAdd(keySource, handleOf('keys', 'out', 'right', 'text'))], [node.id, handleAdd(node, handleOf('in-keys', 'in', 'top'))], LINE_RELATED),
        markerEnd: 'arrowClosed' });
    }
  }
  for (const node of nodes) {
    textHandleFinish(node);
    // the keys leave from the line under the title, which names the rows they are of: the rows of another
    // column arrive at the title, so the two lines of a join do not lie on each other
    node.handles = node.handles.map((handle) => (handle.id === 'keys' ? { ...handle, anchor: { ...handle.anchor, offset: underOffsetOf(node.data) } } : handle));
  }
  const columnById = Object.fromEntries(plan.stepList.map((step) => [planNodeId(step.id), step.lane]));
  return diagramArrangeApply({ defaults: DEFAULTS, nodes, connections }, diagramArrangerRows, { columnById, rowGap: ROW_GAP, columnGap: LANE_GAP, registry: cardDiagramNodeRegistry }).diagram;
}

const readTextOf = (read) => t('query {index}', { index: String(read.index).padStart(2, '0') }) + (read.key ? ` · ${t('by the keys of {rows}', { rows: read.key.fromVar })}` : '');
