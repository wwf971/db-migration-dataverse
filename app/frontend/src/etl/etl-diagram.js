// A pipeline drawn (doc/dmt_impl_etl_ops.md#in-the-app): the column a value comes from, each step as an
// operator card of the card diagram framework (operator-text, operator-mapping, operator-abandon of
// cloud-dev-vis: @react-doc/.../power-platform.md#mapping-operators), the column it goes to. The data
// of a diagram; nothing here draws.
//
//   source ─▶ step ─▶ step ─▶ target                      a value carried over (a table map)
//   source ─▶ step ─▶ ＝ ◀─ step ◀─ target                 two values held together (a check): the steps
//                                                          of the target run toward the middle
//   source ─▶ Abandon                                      nothing carried over, nothing compared (廃棄)
import { ETL_OP_BY, stepListIsAbandoned, stepParamText } from './etl-op.js';

const GAP = 44;
const WIDTH = { column: 190, text: 196, mapping: 230, abandon: 104, judge: 84 };
const DEFAULTS = { connection: { renderer: { type: 'smoothstep' }, markerEnd: 'arrowClosed', style: { stroke: '#94a3b8', strokeWidth: 1.25 } } };
const MAP_ROW_MAX = 8;

const bodyHandleList = (isReversed) => [
  { id: 'left', direction: isReversed ? 'out' : 'in', anchor: { target: 'body', side: 'left' } },
  { id: 'right', direction: isReversed ? 'in' : 'out', anchor: { target: 'body', side: 'right' } },
];

// a step as its card: a map of a few values as a mapping card, anything else as a text card (the
// label of its operator, its parameters under it). option (etlStepNodeBuild): rowMax, the most pairs
// of a map drawn as rows; keyText(key) and valueText(value), what a pair says of each (a value with
// its label)
function stepNode(step, id, word, isReversed, { rowMax = MAP_ROW_MAX, keyText = String, valueText = String } = {}) {
  const declared = ETL_OP_BY[step.op];
  const name = step.name || word(declared?.label ?? step.op);
  const table = step.op === 'mapping' && !step.map ? Object.fromEntries((step.rows ?? []).map((row) => [row.key, row.value])) : step.map;
  if (['map', 'mapping', 'choice'].includes(step.op) && table && Object.keys(table).length <= rowMax) {
    return { id, renderer: { type: 'operator-mapping' }, size: { width: WIDTH.mapping, height: 'auto' }, handles: bodyHandleList(isReversed),
      data: { name, rows: Object.entries(table).map(([key, value], index) => ({ id: `e${index}`, key: keyText(key), value: value === null || value === undefined ? '—' : valueText(value) })) } };
  }
  const paramText = (declared?.paramList ?? []).map((param) => {
    const value = step[param.key];
    if (value === undefined || value === null || value === '' || value === false) return '';
    if (param.type === 'boolean') return word(param.label);
    return `${word(param.label)}: ${param.type === 'map' && Object.keys(value).length > rowMax ? `${Object.keys(value).length}` : stepParamText(param, value)}`;
  }).filter(Boolean).join(' · ');
  return { id, renderer: { type: 'operator-text' }, size: { width: WIDTH.text, height: 'auto' }, handles: bodyHandleList(isReversed),
    data: { name, description: paramText || (step.name ? word(declared?.label ?? step.op) : word(declared?.does ?? '')) } };
}

// a step as its card, for a drawing of its own (the scene of a column compared, graph/check-column-scene.js):
// { id, renderer, size, handles ('left', 'right'), data }, no position
export const etlStepNodeBuild = (step, id, { word = (text) => text, isReversed = false, rowMax, keyText, valueText } = {}) => stepNode(step, id, word, isReversed, { rowMax, keyText, valueText });
export const ETL_STEP_WIDTH = WIDTH;

// option:
//   source, target   { title, text }: the two columns (a missing source: a value from nothing, a constant)
//   stepList         the steps of the source value
//   targetStepList   the steps of the target value, when the two are held together (isJudged)
//   isJudged         a check: the two ends meet in the middle; else the value goes from source to target
//   isAbandoned      nothing is carried over: the pipeline ends on the Abandon card
//   word(text)       the wording of a label in the language shown
export function etlPipelineDiagramBuild({ source, target, stepList = [], targetStepList = [], isJudged = false, isAbandoned = false, word = (text) => text, abandonLabel = 'Abandon', judgeLabel = 'the same?' }) {
  const nodes = [];
  const connections = [];
  let x = 0;
  const place = (node, width) => { nodes.push({ ...node, position: { x, y: 0 } }); x += width + GAP; return node.id; };
  const join = (from, to, fromHandle = 'right', toHandle = 'left') => connections.push({ id: `${from}>${to}`, source: { nodeId: from, handleId: fromHandle }, target: { nodeId: to, handleId: toHandle } });
  const columnNode = (id, column, tone, isReversed) => ({ id, renderer: { type: 'card-note' }, size: { width: WIDTH.column, height: 'auto' }, data: { title: column.title, text: column.text ?? '', tone },
    handles: [{ id: 'left', direction: isReversed ? 'out' : 'in', anchor: { side: 'left' } }, { id: 'right', direction: isReversed ? 'in' : 'out', anchor: { side: 'right' } }] });
  let last = source ? place(columnNode('source', source, 'blue', false), WIDTH.column) : null;
  const isGone = isAbandoned || stepListIsAbandoned(stepList);
  for (const [index, step] of stepList.entries()) {
    if (step.op === 'abandon') break;
    const node = stepNode(step, `step-${index}`, word, false);
    const id = place(node, node.size.width);
    if (last) join(last, id);
    last = id;
  }
  if (isGone) {
    const id = place({ id: 'abandon', renderer: { type: 'operator-abandon' }, size: { width: WIDTH.abandon, height: 'auto' }, data: { name: word(abandonLabel) }, handles: [{ id: 'left', direction: 'in', anchor: { target: 'body', side: 'left' } }, { id: 'right', direction: 'in', anchor: { target: 'body', side: 'right' } }] }, WIDTH.abandon);
    if (last) join(last, id);
    return { defaults: DEFAULTS, nodes, connections };
  }
  if (!isJudged) {
    if (target) {
      const id = place(columnNode('target', target, 'green', false), WIDTH.column);
      if (last) join(last, id);
    }
    return { defaults: DEFAULTS, nodes, connections };
  }
  // held together: the judge in the middle, the target and its steps coming from the right
  const judge = place({ id: 'judge', renderer: { type: 'card-note' }, size: { width: WIDTH.judge, height: 'auto' }, data: { title: '＝', text: word(judgeLabel), tone: 'amber' },
    handles: [{ id: 'left', direction: 'in', anchor: { side: 'left' } }, { id: 'right', direction: 'in', anchor: { side: 'right' } }] }, WIDTH.judge);
  if (last) join(last, judge);
  let next = judge;
  for (const [index, step] of [...targetStepList].reverse().entries()) {
    const node = stepNode(step, `target-step-${index}`, word, true);
    const id = place(node, node.size.width);
    join(id, next, 'left', 'right');
    next = id;
  }
  if (target) join(place(columnNode('target', target, 'green', true), WIDTH.column), next, 'left', 'right');
  return { defaults: DEFAULTS, nodes, connections };
}
