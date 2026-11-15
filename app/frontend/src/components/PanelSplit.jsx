// Two panes side by side, or one over the other, with the edge between them dragged to give one
// more room and the other less (doc/dmt_impl_ui.md#resizable-panes). It follows what PanelDual of
// react-comp-misc does (2025/react-comp-misc/src/layout/panel/PanelDual.jsx), made for this app: the
// size is the page's, like the value of a field, and the edge looks like the other edges of the app
// until the pointer is on it.
//
//   <PanelSplit direction="row|column" first second
//               sizeOf="first|second" size onSizeChange isRatio? sizeMin? sizeMax? otherMin? sizeDefault?
//               gap? isResizable? isLive? label? sx? />
//
//   sizeOf, size    one pane has the size, the other takes the room left. size is in pixels, or with
//                   isRatio a part of the whole (0 to 1), so the two keep their proportion when the
//                   window changes
//   onSizeChange    the size a reader asked for, within the limits: the page keeps it and hands it back
//   sizeMin, sizeMax, otherMin   in pixels: the least and the most of the sized pane, the least of the other
//   sizeDefault     the size a double click on the edge gives back
//   gap             the room between the panes, in pixels: 0 for two panes sharing a border
//   isResizable     false: the first pane is as large as what it holds, and there is no edge to drag
//   isLive          the panes follow the pointer; by default a line shows where the edge will be and
//                   the panes change when it is released, so what they hold is laid out once
//
// The edge: dragged with the pointer; Escape while dragging gives the drag up; a double click gives
// the default back; with the keyboard, the arrows move it by a step (Shift: a larger one), Home and
// End to its limits. A pane is a flex box: what it holds fills it with `flex: 1`.
import { useEffect, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import { t } from '../i18n.js';

export function PanelSplit({ direction = 'row', first, second, sizeOf = 'first', size, onSizeChange, isRatio = false, sizeMin = 120, sizeMax = Infinity, otherMin = 120,
  sizeDefault, gap = 0, isResizable = true, isLive = false, label = 'Resize', sx }) {
  const containerRef = useRef(null);
  // while the edge is dragged: where the line stands (from the start of the container), and the
  // size it stands for; null otherwise
  const [drag, setDrag] = useState(null);
  const dragRef = useRef(null);
  const isRow = direction === 'row';

  // the room the two panes share, and the size a place of the pointer stands for, within the limits
  const measure = () => {
    const rect = containerRef.current.getBoundingClientRect();
    return { start: isRow ? rect.left : rect.top, total: Math.max(0, (isRow ? rect.width : rect.height) - gap) };
  };
  const pixelClamp = (pixel, total) => Math.max(sizeMin, Math.min(pixel, sizeMax, Math.max(sizeMin, total - otherMin)));
  // a ratio to the thousandth: finer than a pixel of any pane, and short in the file that keeps it
  const valueOf = (pixel, total) => (isRatio ? (total > 0 ? Math.round((pixel / total) * 1000) / 1000 : 0.5) : Math.round(pixel));
  const pixelOf = (total) => (isRatio ? size * total : size);
  const report = (pixel, total) => onSizeChange?.(valueOf(pixelClamp(pixel, total), total));

  const dragEnd = (isKept) => {
    const state = dragRef.current;
    dragRef.current = null;
    setDrag(null);
    if (state && isKept && !isLive) onSizeChange?.(state.value);
  };

  const onPointerDown = (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    const { start, total } = measure();
    const pixel = pixelClamp(pixelOf(total), total);
    const edge = sizeOf === 'first' ? pixel + gap / 2 : total + gap / 2 - pixel;
    // where the edge was taken: the pointer keeps that distance from it
    const grab = (isRow ? event.clientX : event.clientY) - start - edge;
    dragRef.current = { grab, position: edge, value: valueOf(pixel, total) };
    setDrag({ position: edge });
  };

  const onPointerMove = (event) => {
    const state = dragRef.current;
    if (!state) return;
    const { start, total } = measure();
    const edge = (isRow ? event.clientX : event.clientY) - start - state.grab;
    const pixel = pixelClamp(sizeOf === 'first' ? edge - gap / 2 : total + gap / 2 - edge, total);
    state.position = sizeOf === 'first' ? pixel + gap / 2 : total + gap / 2 - pixel;
    state.value = valueOf(pixel, total);
    if (isLive) onSizeChange?.(state.value);
    setDrag({ position: state.position });
  };

  // Escape gives the drag up, wherever the keyboard is in the window the panes are drawn in (another
  // window than the main one may hold them: Tsql2CsharpWindow.jsx)
  useEffect(() => {
    if (!drag) return undefined;
    const view = containerRef.current?.ownerDocument.defaultView ?? window;
    const onKey = (event) => { if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); dragEnd(false); } };
    view.addEventListener('keydown', onKey, true);
    return () => view.removeEventListener('keydown', onKey, true);
  }, [Boolean(drag)]); // eslint-disable-line react-hooks/exhaustive-deps

  const onKeyDown = (event) => {
    const toward = { ArrowLeft: isRow ? -1 : 0, ArrowRight: isRow ? 1 : 0, ArrowUp: isRow ? 0 : -1, ArrowDown: isRow ? 0 : 1 }[event.key] ?? 0;
    if (!toward && event.key !== 'Home' && event.key !== 'End') return;
    event.preventDefault();
    const { total } = measure();
    // an arrow moves the edge the way it points: the first pane grows when it goes right or down
    const step = toward * (event.shiftKey ? 64 : 16) * (sizeOf === 'first' ? 1 : -1);
    if (event.key === 'Home') report(sizeMin, total);
    else if (event.key === 'End') report(Infinity, total);
    else report(pixelClamp(pixelOf(total), total) + step, total);
  };

  const sizedStyle = !isResizable ? { flex: 'none' }
    : { flex: `0 1 ${isRatio ? `calc((100% - ${gap}px) * ${size})` : `${size}px`}`, [isRow ? 'minWidth' : 'minHeight']: sizeMin, ...(Number.isFinite(sizeMax) ? { [isRow ? 'maxWidth' : 'maxHeight']: sizeMax } : {}) };
  const otherStyle = { flex: '1 1 0', [isRow ? 'minWidth' : 'minHeight']: isResizable ? otherMin : 0 };
  const paneSx = { display: 'flex', minWidth: 0, minHeight: 0 };

  return (
    <Box ref={containerRef} sx={[{ position: 'relative', display: 'flex', flexDirection: direction, minWidth: 0, minHeight: 0 }, ...(Array.isArray(sx) ? sx : [sx])]}>
      <Box sx={{ ...paneSx, ...(sizeOf === 'first' ? sizedStyle : otherStyle) }}>{first}</Box>
      <Box sx={{ flex: `0 0 ${gap}px`, position: 'relative', zIndex: 3 }}>
        {isResizable && (
          <Box role="separator" tabIndex={0} aria-orientation={isRow ? 'vertical' : 'horizontal'} aria-label={t(label)} title={t('Drag to resize; double click for the default')}
            onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={() => dragEnd(true)} onPointerCancel={() => dragEnd(false)}
            onDoubleClick={() => { if (sizeDefault !== undefined) onSizeChange?.(sizeDefault); }} onKeyDown={onKeyDown}
            sx={{
              position: 'absolute', touchAction: 'none', outline: 'none', cursor: isRow ? 'col-resize' : 'row-resize',
              // wider than the gap, so an edge between two panes sharing a border can still be taken
              ...(isRow ? { top: 0, bottom: 0, left: '50%', width: Math.max(gap, EDGE_REACH), transform: 'translateX(-50%)' } : { left: 0, right: 0, top: '50%', height: Math.max(gap, EDGE_REACH), transform: 'translateY(-50%)' }),
              // the line of the edge: shown when the pointer or the keyboard is on it
              '&::after': { content: '""', position: 'absolute', borderRadius: '1px', bgcolor: 'primary.main', opacity: 0, transition: 'opacity 0.12s',
                ...(isRow ? { top: 0, bottom: 0, left: '50%', width: '2px', transform: 'translateX(-50%)' } : { left: 0, right: 0, top: '50%', height: '2px', transform: 'translateY(-50%)' }) },
              '&:hover::after, &:focus-visible::after': { opacity: drag && !isLive ? 0 : 0.55 },
            }} />
        )}
      </Box>
      <Box sx={{ ...paneSx, ...(sizeOf === 'second' ? sizedStyle : otherStyle) }}>{second}</Box>
      {/* while dragging: the line where the edge will be, over everything the panes hold */}
      {drag && !isLive && (
        <Box aria-hidden sx={{ position: 'absolute', zIndex: 4, pointerEvents: 'none', bgcolor: 'primary.main',
          ...(isRow ? { top: 0, bottom: 0, left: drag.position - 1, width: '2px' } : { left: 0, right: 0, top: drag.position - 1, height: '2px' }) }} />
      )}
    </Box>
  );
}

// how far from an edge, in all, a press still takes it
const EDGE_REACH = 9;
