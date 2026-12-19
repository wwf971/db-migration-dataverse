// A column compared through steps, drawn (doc/chk_impl_pipeline.md#drawn): the rule as it will judge any row, and one
// pair of rows as it was judged, the same drawing with every value on its line. Each comparison is a lane of its own,
// read from the left: the source's value through its steps above, the target's under it, the two meeting in the test;
// the tests joined by AND / OR / NOT (logicDiagramBuild of the kit) into the answer, 一致 or 不一致:
//
//   ┌ [source column] ─▶ [step] ───────────────┐                ┐
//   │                                           ├─▶ [＝ the same]─┤
//   └ [target column] ─▶ [its record: column] ──┘                │         ┌ Yes ─▶ [Same]
//   ┌ [source column] ───────────────────────── ┐                ├─▶ [OR] ─┤
//   │                                           ├─▶ [⊇ contains] ┘         └ No ──▶ [Different: how]
//   └ [target column] ─▶ [step] ────────────────┘
//
// A lane repeats the column it starts from, so no line crosses another lane. A step reading the record a lookup refers
// to is the card of that record (its table, the column read), so a chain of lookups reads as the way through the tables.
//
//   pipelineLanesBuild({ tree, columnOf, tableOf, tableNameOf, choiceOf, optionText, trace, noteList, word })
//     tree          the expression (view/check-pipeline.js pipelineTreeOf), as written or as compiled
//     columnOf(side, logical)    { name, type, choice?, targetList? } | null;   tableOf(side, logical)   a table a lookup refers to
//     tableNameOf(side)          the table of the side, for people;   choiceOf(side, name)   an option set, for the labels
//     trace         how one pair of rows was judged: { isSame, leafList: [{ isSame, source: [value…], target, why?, reason?, side? }] }
//                   (backend dmt/check/check_row.py; a value undefined: not known, its line without one); then the one answer it came to is drawn, the other not
//     noteList      [{ head, text, tone }], under everything
//
// Ids of the cards, what an edit knows them by (graph/check-column-edit.js columnPartOf): {side}:column, {side}:step:{i};
// with several comparisons, of the comparison n: {side}:column:{n}, {side}:step:{i}:{n}; logic:… the tests and the answer.
// Pure: tests/check-pipeline.test.mjs.
import { logicDiagramBuild, logicIsGroup, logicLeafList } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { etlStepNodeBuild } from '../etl/etl-diagram.js';
import { ETL_TYPE_CLASS_LIST, stepWalk } from '../etl/etl-op.js';
import { visibleWhitespace } from '../shared/visible-whitespace.js';
import { AS_LABEL, TEST_HEAD, TEST_SIGN, comparisonClass, comparisonIsDoubtful, diffWhyText, stepKeyOf } from '../view/check-pipeline.js';
import { PIPE_COLUMN_WIDTH, PIPE_MAP_ROW_MAX, PIPE_PART_WIDTH, pipeCardHeightOf, pipeColumnCardOf, pipeDiagramOf, pipeHandleListOf } from './check-pipeline-drawing.js';
import { typeLabelOf } from './mig-map-scenes.js';

const SIDE_LIST = ['source', 'target'];
const GAP_X = 52;
// a line carrying a value has room for it
const GAP_VALUE = 186;
const ROW_GAP = 26;
const LANE_GAP = 22;
const LANE_PAD = 14;
// a line runs level from its card and turns once, this far before the card it enters: in a lane nothing stands between
const TURN = 24;
const ROUTE = { anchorList: [{ along: 1, x: -TURN, y: 0 }] };
const LEAF_HEIGHT = 46;
const VALUE_MAX = 25;
// the middle of a group's label under its top
const GROUP_MIDDLE = 13.5;
// an id says little but that it is one: its beginning, as the rest of the app shortens it
const ID_REGEX = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const LINE = { same: '#16a34a', differ: '#dc2626', refused: '#d97706', plain: '#94a3b8' };

const valueShown = (value, word) => {
  if (value === null || value === undefined || value === '') return word('(empty)');
  if (ID_REGEX.test(String(value))) return `${String(value).slice(0, 8)}…`;
  const text = visibleWhitespace(typeof value === 'object' ? JSON.stringify(value) : String(value));
  return text.length > VALUE_MAX ? `${text.slice(0, VALUE_MAX - 1)}…` : text;
};

export function pipelineLanesBuild({ tree, columnOf, tableOf = () => null, tableNameOf = () => '', choiceOf = () => null, optionText = () => undefined, trace = null, noteList = [], word = (text) => text }) {
  const leafList = logicLeafList(tree);
  const isMany = logicIsGroup(tree);
  const classLabel = (id) => word(ETL_TYPE_CLASS_LIST.find((one) => one.id === id)?.label ?? '');
  const nodes = [];
  const connections = [];
  const gap = trace ? GAP_VALUE : GAP_X;

  // ---- the cards of each lane: the column a value starts from, then a card a step
  const laneList = leafList.map((leaf, n) => {
    const idOf = (id) => (isMany ? `${id}:${n}` : id);
    const traced = trace?.leafList?.[n] ?? null;
    const sideOf = (side) => {
      const logical = leaf[side];
      const column = logical ? columnOf(side, logical) : null;
      const stepList = (leaf[stepKeyOf(side)] ?? []).filter((step) => step.op !== 'abandon');
      const walk = stepWalk(stepList, column, (one) => tableOf(side, one));
      const valueList = traced?.[side] ?? null;
      const cardList = [];
      if (logical) {
        cardList.push({ id: idOf(`${side}:column`), ...pipeColumnCardOf({ title: leaf[`${side}Name`] || column?.name || logical, tag: word(side === 'source' ? 'Source' : 'Target'), tone: side === 'source' ? 'blue' : 'green',
          text: [tableNameOf(side), logical, word(typeLabelOf(column?.type))].filter(Boolean).join(' · ') }) });
      } else if (side === 'target') {
        cardList.push({ id: idOf('target:column'), ...pipeColumnCardOf({ title: word('choose a column'), tag: word('Target'), tone: 'green', text: tableNameOf(side) }) });
      }
      stepList.forEach((step, index) => {
        const id = idOf(`${side}:step:${index}`);
        // the value the step was given was the last there is: the step refused it, or its record is not there
        const isRefused = Boolean(traced?.reason) && (traced.side ?? 'source') === side && valueList && valueList.length === index + 1;
        if (step.op === 'lookup') {
          const { table, column: read } = walk[index + 1];
          const name = read?.name || step.columnName || step.column;
          cardList.push({ id, renderer: { type: 'card-note' }, size: { width: PIPE_COLUMN_WIDTH, height: 'auto' }, handles: pipeHandleListOf(false),
            data: { title: name || word('choose a column'), tag: word('Its record'), tone: isRefused ? 'amber' : 'violet',
              text: isRefused ? word('Not in {table}', { table: table?.name || table?.logical || '' }) : [table?.name || table?.logical || word('a table not known here'), step.column && step.column !== name ? step.column : ''].filter(Boolean).join(' · ') } });
          return;
        }
        // the label of an option: as its option set says it, as compiled or as this plan holds it
        const choice = step.op === 'option-label' ? choiceOf(side, walk[index].column?.choice) : null;
        const drawn = step.op === 'option-label' ? { op: 'map', name: word('Its label'), map: choice ? Object.fromEntries((choice.optionList ?? []).map((one) => [String(one.value), one.label])) : undefined }
          : step.isLabel ? { ...step, name: step.name && step.name !== 'label' ? step.name : word('Its label') } : step;
        // a drawing with values shows the value, not every pair of the map it went through
        const node = etlStepNodeBuild(drawn, id, { word, rowMax: trace ? 0 : PIPE_MAP_ROW_MAX, valueText: optionText });
        const said = step.isLabel || step.op === 'option-label' ? { ...node, ...(node.renderer.type === 'operator-text' ? { data: { name: drawn.name, description: word('the label of the option instead of its value') } } : {}) } : node;
        cardList.push(isRefused ? { ...said, renderer: { type: 'card-note' }, handles: pipeHandleListOf(false), data: { title: said.data.name, text: word('It refused the value'), tone: 'amber' } } : said);
      });
      return { cardList, walk, valueList, stepCount: stepList.length, hasColumn: Boolean(logical) || side === 'target' };
    };
    const side = { source: sideOf('source'), target: sideOf('target') };
    return { leaf, traced, side, id: n };
  });

  // ---- where everything stands: a column of cards as wide as its widest card, in every lane
  const depth = Math.max(1, ...laneList.flatMap((lane) => SIDE_LIST.map((side) => lane.side[side].cardList.length)));
  const widthAt = Array.from({ length: depth }, (_, at) => Math.max(0, ...laneList.flatMap((lane) => SIDE_LIST.map((side) => lane.side[side].cardList[at]?.size?.width ?? 0))) || PIPE_PART_WIDTH);
  const xAt = (at) => widthAt.slice(0, at).reduce((sum, width) => sum + width + gap, 0);
  const leafX = xAt(depth - 1) + widthAt[depth - 1] + gap + 12;
  const leafY = [];
  let y = 0;
  for (const lane of laneList) {
    const heightOf = (side) => Math.max(0, ...lane.side[side].cardList.map(pipeCardHeightOf));
    const height = { source: heightOf('source'), target: heightOf('target') };
    const top = y;
    const between = ROW_GAP;
    const rowTop = { source: top, target: top + height.source + between };
    for (const side of SIDE_LIST) {
      lane.side[side].cardList.forEach((card, at) => {
        // the cards of a row stand with their middles in one line, so the line through them is straight
        const own = pipeCardHeightOf(card);
        nodes.push({ ...card, position: { x: xAt(at), y: rowTop[side] + (height[side] - own) / 2 }, ...(card.renderer.type === 'card-note' ? { size: { ...card.size, height: own } } : {}) });
      });
    }
    const bottom = rowTop.target + height.target;
    lane.box = { top: top - LANE_PAD, bottom: bottom + LANE_PAD };
    leafY.push((rowTop.source + height.source / 2 + rowTop.target + height.target / 2) / 2 - LEAF_HEIGHT / 2);
    y = bottom + LANE_PAD * 2 + LANE_GAP;
  }

  // ---- the tests, joined into the answer
  const testOf = (lane) => {
    const { leaf, side, traced } = lane;
    const test = leaf.test ?? 'same';
    const end = { source: side.source.walk[side.source.walk.length - 1], target: side.target.walk[side.target.walk.length - 1] };
    const asClass = leaf.as || comparisonClass(end.source, end.target, leaf);
    const how = test === 'same' ? word(AS_LABEL[asClass] ?? 'Compared as written') : word('As texts');
    if (traced) {
      if (traced.isSame === null || traced.isSame === undefined) return { title: word('Could not be judged'), text: traced.reason ?? '', tone: 'amber' };
      return { title: `${traced.isSame ? (TEST_SIGN[test] ?? '＝') : '≠'} ${word(traced.isSame ? 'It holds' : 'It does not hold')}`, text: traced.isSame ? how : diffWhyText({ why: traced.why, as: asClass }, word), tone: traced.isSame ? 'green' : 'red' };
    }
    const classes = [end.source.typeClass, end.target.typeClass].filter(Boolean);
    const isTwoTypes = test === 'same' && classes.length === 2 && classes[0] !== classes[1];
    return { title: `${TEST_SIGN[test]} ${word(TEST_HEAD[test])}`, tone: comparisonIsDoubtful(end.source, end.target, leaf) ? 'red' : 'amber',
      text: isTwoTypes ? `${classLabel(classes[0])} ＝ ${classLabel(classes[1])}: ${how}` : how };
  };
  const cardByLeaf = new Map(laneList.map((lane) => [lane.leaf, testOf(lane)]));
  const same = { title: word('Same'), text: word('the column is the same'), tone: 'green' };
  const differ = { title: word('Different'), text: word('the row is different; this column said, and how'), tone: 'red' };
  const answer = !trace ? { result: same, otherwise: differ }
    : trace.isSame === true ? { result: same } : trace.isSame === false ? { result: { ...differ, text: isMany ? word('Its conditions do not hold') : cardByLeaf.get(leafList[0])?.text ?? '' } }
      : { result: { title: word('Not judged'), text: word('the row could not be judged'), tone: 'amber' } };
  const logic = logicDiagramBuild(tree, { leafCardOf: (leaf) => cardByLeaf.get(leaf) ?? {}, leafY, ...answer, word });
  const isLeafNode = (node) => node.renderer.type === 'card-note' && !['result', 'otherwise'].includes(node.id);
  const testNodeList = logic.nodes.filter(isLeafNode);
  const logicId = (id) => `logic:${id}`;
  // what each node of the expression came to, for the color of the lines leaving it
  const cameTo = new Map();
  if (trace) {
    const groupNodeList = logic.nodes.filter((node) => node.renderer.type === 'card-label');
    const walk = (node) => {
      if (!logicIsGroup(node)) {
        const index = leafList.indexOf(node);
        cameTo.set(testNodeList[index]?.id, trace.leafList?.[index]?.isSame ?? null);
        return cameTo.get(testNodeList[index]?.id);
      }
      const said = (node.itemList ?? []).map(walk);
      // an OR one of which holds, an AND one of which does not, is decided whatever the others are
      const decisive = node.op === 'or';
      const came = node.op === 'not' ? (said[0] === null ? null : !said[0]) : said.includes(decisive) ? decisive : said.includes(null) ? null : !decisive;
      cameTo.set(groupNodeList.shift()?.id, came);
      return came;
    };
    walk(tree);
  }
  const colorOf = (came) => (came === true ? LINE.same : came === false ? LINE.differ : LINE.refused);
  // the one answer a pair came to stands level with what it comes from
  if (trace) {
    const end = logic.nodes.find((node) => node.id === 'result');
    const from = logic.nodes.find((node) => node.id === logic.connections.find((line) => line.target.nodeId === 'result')?.source.nodeId);
    if (end && from) {
      const height = pipeCardHeightOf(end);
      end.size = { ...end.size, height };
      end.position = { ...end.position, y: from.position.y + (from.renderer.type === 'card-label' ? GROUP_MIDDLE : LEAF_HEIGHT / 2) - height / 2 };
    }
  }
  for (const node of logic.nodes) {
    const index = testNodeList.indexOf(node);
    const inList = index < 0 ? [] : [{ id: 'in-s', direction: 'in', anchor: { side: 'left', offset: 0.3 } }, { id: 'in-t', direction: 'in', anchor: { side: 'left', offset: 0.7 } }];
    nodes.push({ ...node, id: logicId(node.id), position: { x: node.position.x + leafX, y: node.position.y }, handles: [...(node.handles ?? []), ...inList],
      ...(index >= 0 ? { size: { ...node.size, height: LEAF_HEIGHT } } : {}),
      ...(node.renderer.type === 'card-label' && trace ? { data: { ...node.data, tone: cameTo.get(node.id) === true ? 'green' : cameTo.get(node.id) === false ? 'red' : 'amber' } } : {}) });
  }
  for (const line of logic.connections) {
    connections.push({ route: ROUTE, ...line, id: logicId(line.id), source: { ...line.source, nodeId: logicId(line.source.nodeId) }, target: { ...line.target, nodeId: logicId(line.target.nodeId) },
      ...(trace ? { style: { stroke: colorOf(cameTo.get(line.source.nodeId)), strokeWidth: 1.75 } } : {}) });
  }

  // ---- the lines through each lane, each with the value it carried
  laneList.forEach((lane, n) => {
    for (const side of SIDE_LIST) {
      const { cardList, valueList, hasColumn } = lane.side[side];
      const test = { nodeId: logicId(testNodeList[n].id), handleId: side === 'source' ? 'in-s' : 'in-t' };
      cardList.forEach((card, at) => {
        const isLast = at === cardList.length - 1;
        const next = cardList[at + 1];
        // the value after this card: the first is the column's own (of a constant, what its first step gave)
        const place = hasColumn ? at : at + 1;
        const isCarried = Boolean(valueList) && place < valueList.length;
        if (valueList && !isCarried) return;
        const came = lane.traced?.isSame;
        connections.push({ id: `${card.id}>${isLast ? `${test.nodeId}:${test.handleId}` : next.id}`, source: { nodeId: card.id, handleId: 'right' }, target: isLast ? test : { nodeId: next.id, handleId: 'left' }, ...(isLast ? { route: ROUTE } : {}),
          ...(isCarried ? { ...(valueList[place] === undefined ? {} : { label: { text: valueShown(valueList[place], word), position: isLast ? 0.4 : 0.5 } }), style: { stroke: isLast ? colorOf(came ?? null) : LINE.plain, strokeWidth: 1.5 } } : {}) });
      });
    }
  });

  // ---- each lane on a ground of its own, when there are several
  const ground = isMany ? laneList.map((lane, n) => ({ id: `lane:${n}`, renderer: { type: 'color-block' }, position: { x: -LANE_PAD, y: lane.box.top }, size: { width: leafX + 230 + LANE_PAD * 2, height: lane.box.bottom - lane.box.top },
    data: { tone: 'slate', itemList: [] }, handles: [], isPositionLocked: true })) : [];
  const bottom = Math.max(...laneList.map((lane) => lane.box.bottom), ...nodes.filter((node) => node.id.startsWith('logic:')).map((node) => node.position.y + 64));
  return pipeDiagramOf({ nodes: [...ground, ...nodes], connections, noteList, bottom });
}
