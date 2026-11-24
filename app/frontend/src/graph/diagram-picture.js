// A diagram as a picture of boxes and lines (doc/dmt_impl_export_file.md#pictures): what the framework
// draws of the data of a diagram (src/graph/), as plain shapes a file can hold, its top left at 0, 0.
// The Excel export of a migration order draws its views with it, as shapes of Excel
// (backend/dmt/util/excel_drawing.py); nothing here knows Excel.
//
//   diagramPictureOf(diagram, { registry?, pad?, fontScale? }) → { width, height, itemList }
//     box    { type: 'box', x, y, width, height, shape: rect | roundRect | ellipse, radius?, fill, line, lineWidth,
//              isDashed, align, paragraphList: [[{ text, size, isBold, color }]] }
//     line   { type: 'line', pointList: [[x, y]], color, width, isDashed, isArrow }
//   in the order drawn: the backgrounds (blocks, lanes, groups), the lines and their labels, the cards.
//   Where things are is where the framework puts them (diagramGeometryEstimateBuild: the size of a card,
//   the end of a line at its handle); a line goes as its route says, its corners sharp ('step'). A text
//   longer than its card ends in an ellipsis, measured as a wide character twice a narrow one.
import { lineTypeOfConnection } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { diagramGeometryEstimateBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrangeOutline.js';
import { routePathPolylineGet, routePolylinePointAt, routeResolve } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramRoute.js';
import { cardDiagramNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/card-diagram-node-registry.js';

// the tones of the framework as colors: a light fill, its border, the strong color of a mark
export const PICTURE_TONE = {
  blue: { fill: 'EEF4FC', line: 'BFD3F2', strong: '3B82F6' },
  teal: { fill: 'ECF8F7', line: 'A7DCD7', strong: '0D9488' },
  green: { fill: 'EEF8F0', line: 'B5DFBF', strong: '16A34A' },
  violet: { fill: 'F3F1FC', line: 'CEC6F1', strong: '7C3AED' },
  amber: { fill: 'FFF7E6', line: 'F5D392', strong: 'D97706' },
  slate: { fill: 'F2F4F7', line: 'CBD2DC', strong: '64748B' },
  red: { fill: 'FDF0F0', line: 'F2B8B8', strong: 'DC2626' },
};
const INK = '1F2937';
const INK_SOFT = '64748B';
const INK_GHOST = '94A3B8';
const round = (value) => Math.round(value * 10) / 10;
const toneOf = (name) => PICTURE_TONE[name] ?? PICTURE_TONE.slate;
// #94a3b8 → 94A3B8; anything else (a variable of a theme) → the fallback
const colorOf = (value, fallback) => (typeof value === 'string' && /^#?[0-9a-f]{6}$/i.test(value) ? value.replace('#', '').toUpperCase() : fallback);

// how wide a text is in px at a size: a wide character as the size, a narrow one as a little over half
export function textWidthOf(text, size) {
  let width = 0;
  for (const char of String(text ?? '')) width += /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60\uffe0-\uffe6]/.test(char) ? size : size * 0.6;
  return width;
}

// the text cut to a width, ending in an ellipsis when it was longer
export function textFit(text, width, size) {
  const value = String(text ?? '');
  if (textWidthOf(value, size) <= width) return value;
  let out = '';
  for (const char of value) {
    if (textWidthOf(`${out}${char}…`, size) > width) break;
    out += char;
  }
  return `${out}…`;
}

const run = (text, size, { isBold = false, color = INK } = {}) => ({ text, size, isBold, color });

// a card of the framework as boxes: its mark a dot of its tone, its words beside it
function cardItemList(node, rect) {
  const data = node.data ?? {};
  const tone = toneOf(data.tone);
  const type = node.renderer?.type;
  // the mark of a loop (a cycle, a table looking itself up) said as a loop: a picture holds no icons
  const isLoop = data.icon === 'refresh';
  if (type === 'card-brief') {
    const textWidth = rect.width - 16;
    return [{ type: 'box', shape: 'roundRect', radius: 6, x: rect.x, y: rect.y, width: rect.width, height: rect.height, fill: 'FFFFFF', line: tone.strong, lineWidth: isLoop ? 1.5 : 1,
      paragraphList: [[...(isLoop ? [run('↻ ', 11, { isBold: true, color: tone.strong })] : []), run(textFit(data.title, textWidth - (isLoop ? 14 : 0), 11), 11, { isBold: true })], ...(data.statList?.length ? [[run(textFit(data.statList.join(' · '), textWidth, 9), 9, { color: INK_SOFT })]] : [])] }];
  }
  if (type === 'card-icon') {
    const isHead = Boolean(data.isFocus);
    const dot = isHead ? Math.min(22, rect.height - 8) : Math.min(14, rect.height - 6);
    const left = rect.x + 2 + dot + 6;
    const width = rect.x + rect.width - left;
    const color = data.isGhost ? INK_GHOST : INK;
    const markItem = { type: 'box', shape: 'ellipse', x: rect.x + 2, y: rect.y + (rect.height - dot) / 2, width: dot, height: dot,
      fill: data.isGhost ? null : isHead || isLoop ? tone.strong : tone.fill, line: data.isGhost ? INK_GHOST : tone.strong, lineWidth: 1, isDashed: Boolean(data.isGhost),
      ...(isLoop ? { align: 'ctr', paragraphList: [[run('↻', Math.max(7, dot * 0.6), { isBold: true, color: 'FFFFFF' })]] } : {}) };
    const wordItem = { type: 'box', shape: 'rect', x: left, y: rect.y, width, height: rect.height, fill: null, line: null };
    if (isHead) {
      wordItem.paragraphList = [[run(textFit(data.title, width - 8, 12), 12, { isBold: true })], ...(data.text ? [[run(textFit(data.text, width - 8, 9), 9, { color: INK_SOFT })]] : [])];
    } else {
      const title = textFit(data.title, width - 8, 11);
      const rest = width - 8 - textWidthOf(title, 11) - 8;
      wordItem.paragraphList = [[run(title, 11, { isBold: !data.isGhost, color }), ...(data.text && rest > 30 ? [run(`  ${textFit(data.text, rest, 9)}`, 9, { color: INK_SOFT })] : [])]];
    }
    return [markItem, wordItem];
  }
  return [{ type: 'box', shape: 'rect', x: rect.x, y: rect.y, width: rect.width, height: rect.height, fill: 'FFFFFF', line: tone.line, lineWidth: 1,
    paragraphList: data.title ? [[run(textFit(data.title, rect.width - 12, 11), 11, { isBold: true })]] : [] }];
}

export function diagramPictureOf(diagram, { registry = cardDiagramNodeRegistry, pad = 12 } = {}) {
  const geometry = diagramGeometryEstimateBuild(diagram, { registry });
  const rectById = new Map();
  for (const node of diagram.nodes ?? []) {
    const rect = geometry.rectOf(node.id);
    if (rect) rectById.set(node.id, rect);
  }
  const rectList = [...rectById.values()];
  if (!rectList.length) return { width: 1, height: 1, itemList: [] };
  const left = Math.min(...rectList.map((rect) => rect.x)) - pad;
  const top = Math.min(...rectList.map((rect) => rect.y)) - pad;
  const at = (rect) => ({ ...rect, x: round(rect.x - left), y: round(rect.y - top) });
  const backList = [];
  const lineList = [];
  const cardList = [];
  let right = 0;
  let bottom = 0;
  for (const node of diagram.nodes ?? []) {
    const rect = rectById.get(node.id);
    if (!rect) continue;
    const place = at(rect);
    right = Math.max(right, place.x + place.width);
    bottom = Math.max(bottom, place.y + place.height);
    if (rect.isBackground) {
      const tone = toneOf(node.data?.tone);
      backList.push({ type: 'box', shape: 'roundRect', radius: 12, x: place.x, y: place.y, width: place.width, height: place.height, fill: tone.fill, line: tone.line, lineWidth: 1 });
    } else cardList.push(...cardItemList(node, place));
  }
  const markerDefault = diagram.defaults?.connection?.markerEnd ?? 'none';
  for (const connection of diagram.connections ?? []) {
    const source = connection.source?.nodeId ? geometry.endOf(connection, 'source') : null;
    const target = connection.target?.nodeId ? geometry.endOf(connection, 'target') : null;
    if (!source || !target) continue;
    const type = lineTypeOfConnection(diagram, connection);
    const ends = { sourceX: source.x, sourceY: source.y, sourcePosition: source.side, targetX: target.x, targetY: target.y, targetPosition: target.side };
    const pointList = routePathPolylineGet(routeResolve(type === 'smoothstep' ? 'step' : type, connection.route ?? null, ends).d).map((point) => ({ x: round(point.x - left), y: round(point.y - top) }));
    if (pointList.length < 2) continue;
    const style = connection.style ?? {};
    lineList.push({ type: 'line', pointList: pointList.map((point) => [point.x, point.y]), color: colorOf(style.stroke, '94A3B8'), width: Number(style.strokeWidth) || 1.25,
      isDashed: Boolean(style.strokeDasharray), isArrow: (connection.markerEnd ?? markerDefault) !== 'none' });
    if (connection.label?.text) {
      const point = routePolylinePointAt(pointList, connection.label.position ?? 0.5);
      const width = textWidthOf(connection.label.text, 9) + 10;
      lineList.push({ type: 'box', shape: 'roundRect', x: round(point.x - width / 2), y: round(point.y - 8), width: round(width), height: 16, fill: 'FFFFFF', line: null, align: 'ctr',
        paragraphList: [[run(connection.label.text, 9, { color: colorOf(style.stroke, INK_SOFT) })]] });
    }
  }
  return { width: round(right + pad), height: round(bottom + pad), itemList: [...backList, ...lineList, ...cardList] };
}
