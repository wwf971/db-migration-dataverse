// A table whose rows a person puts in order (doc/dmt_impl_ui.md#reorderable-tables). Each row ends
// with a drag handle and up/down buttons. While a row is dragged, a line shows where it will land.
// Near the top or bottom edge of the area that scrolls, the area scrolls by itself: faster the
// closer the pointer is to (or past) the edge, and faster the longer it stays there. The handle also
// moves its row with the arrow keys. The order changes only when the row is dropped.
import { useEffect, useRef } from 'react';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import ArrowDownward from '@mui/icons-material/ArrowDownward';
import ArrowUpward from '@mui/icons-material/ArrowUpward';
import DragIndicator from '@mui/icons-material/DragIndicator';
import { DataTable } from './index.jsx';
import { t } from '../i18n.js';

// px from the edge of the visible area where scrolling starts
const EDGE_ZONE = 48;
// px per frame at the edge, before acceleration
const SPEED_MAX = 18;
// how much faster scrolling gets after staying near the edge, and how long it takes to get there
const RAMP_MAX = 3;
const RAMP_MS = 900;
const FRAME_MS = 1000 / 60;

// the list with the item at `from` moved to index `to`
export function listMove(list, from, to) {
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return list;
  const out = [...list];
  const [item] = out.splice(from, 1);
  out.splice(to, 0, item);
  return out;
}

// signed px per frame for a pointer at y in a visible area [top, bottom], heldMs after entering
// the edge zone; 0 away from the edges
export function edgeScrollSpeed(y, top, bottom, heldMs = 0) {
  const zone = Math.min(EDGE_ZONE, (bottom - top) / 4);
  let depth = 0;
  if (y < top + zone) depth = -(top + zone - y) / zone;
  else if (y > bottom - zone) depth = (y - bottom + zone) / zone;
  if (!depth) return 0;
  const ramp = 1 + (RAMP_MAX - 1) * Math.min(1, heldMs / RAMP_MS);
  const strength = Math.min(1.5, Math.abs(depth)) ** 2;
  return Math.sign(depth) * Math.max(1, SPEED_MAX * strength * ramp);
}

function isPageScroller(node) {
  return node === document.scrollingElement || node === document.documentElement || node === document.body;
}

function scrollerOf(element) {
  for (let node = element.parentElement; node; node = node.parentElement) {
    const { overflowY } = window.getComputedStyle(node);
    if (/(auto|scroll|overlay)/.test(overflowY) && node.scrollHeight > node.clientHeight) return node;
  }
  return document.scrollingElement || document.documentElement;
}

function visibleOf(scroller) {
  if (isPageScroller(scroller)) return { top: 0, bottom: window.innerHeight };
  const rect = scroller.getBoundingClientRect();
  return { top: Math.max(0, rect.top), bottom: Math.min(window.innerHeight, rect.bottom) };
}

// where a row dropped at y goes: before the first row whose middle is below y, else last
function insertionOf(rowList, y) {
  const index = rowList.findIndex((row) => {
    const rect = row.getBoundingClientRect();
    return y < rect.top + rect.height / 2;
  });
  return index < 0 ? rowList.length : index;
}

// columnList and the other props are those of DataTable; an order column is appended.
// onReorder(next rowList, { row, from, to }): the row moved, where it was and where it is now (a list
// kept elsewhere is told where it went: beside next[to - 1], next[to + 1]); labelOf(row): how a row is
// named to assistive technology
export function ReorderTable({ rowList, columnList, onReorder, labelOf, disabled = false, orderTitle = 'Order', ...rest }) {
  const boxRef = useRef(null);
  const lineRef = useRef(null);
  const dragRef = useRef(null);
  const rowsOf = () => [...boxRef.current.querySelectorAll('tbody > tr')];

  const lineShow = (drag) => {
    const line = lineRef.current;
    const rows = rowsOf();
    const isSame = drag.insert === drag.from || drag.insert === drag.from + 1;
    if (!line || !rows.length || isSame) {
      if (line) line.style.display = 'none';
      return;
    }
    const y = drag.insert < rows.length ? rows[drag.insert].getBoundingClientRect().top : rows.at(-1).getBoundingClientRect().bottom;
    line.style.top = `${y - boxRef.current.getBoundingClientRect().top - 1}px`;
    line.style.display = 'block';
  };

  const frame = () => {
    const drag = dragRef.current;
    if (!drag) return;
    const now = performance.now();
    const elapsed = Math.min(64, now - drag.time);
    drag.time = now;
    const { top, bottom } = visibleOf(drag.scroller);
    if (!edgeScrollSpeed(drag.y, top, bottom)) drag.heldSince = null;
    else if (drag.heldSince === null) drag.heldSince = now;
    const speed = drag.heldSince === null ? 0 : edgeScrollSpeed(drag.y, top, bottom, now - drag.heldSince);
    // whole pixels only: some displays drop fractions of scrollTop, which would stall slow scrolling
    drag.carry += speed * elapsed / FRAME_MS;
    const step = Math.trunc(drag.carry);
    if (step) {
      drag.carry -= step;
      drag.scroller.scrollTop += step;
    }
    drag.insert = insertionOf(rowsOf(), drag.y);
    lineShow(drag);
    drag.frame = requestAnimationFrame(frame);
  };

  const finish = (isDrop) => {
    const drag = dragRef.current;
    if (!drag) return;
    dragRef.current = null;
    cancelAnimationFrame(drag.frame);
    window.removeEventListener('keydown', drag.onKey, true);
    drag.row.style.opacity = '';
    document.body.style.cursor = drag.cursor;
    document.body.style.userSelect = drag.userSelect;
    if (lineRef.current) lineRef.current.style.display = 'none';
    if (!isDrop) return;
    const to = drag.insert > drag.from ? drag.insert - 1 : drag.insert;
    if (to !== drag.from) onReorder(listMove(rowList, drag.from, to), { row: rowList[drag.from], from: drag.from, to });
  };

  useEffect(() => () => finish(false), []);

  const dragStart = (event, index) => {
    if (disabled || event.button !== 0 || dragRef.current) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    const row = rowsOf()[index];
    const drag = {
      from: index, insert: index, y: event.clientY, row, scroller: scrollerOf(boxRef.current),
      heldSince: null, time: performance.now(), carry: 0,
      cursor: document.body.style.cursor, userSelect: document.body.style.userSelect,
      onKey: (keyEvent) => {
        if (keyEvent.key !== 'Escape') return;
        keyEvent.preventDefault();
        keyEvent.stopPropagation();
        finish(false);
      },
    };
    dragRef.current = drag;
    row.style.opacity = '0.45';
    document.body.style.cursor = 'grabbing';
    document.body.style.userSelect = 'none';
    // captured first, so Escape cancels the drag without closing a dialog around the table
    window.addEventListener('keydown', drag.onKey, true);
    drag.frame = requestAnimationFrame(frame);
  };

  const keyMove = (event, index) => {
    const step = { ArrowUp: -1, ArrowDown: 1 }[event.key];
    if (!step || disabled) return;
    event.preventDefault();
    const next = listMove(rowList, index, index + step);
    if (next !== rowList) onReorder(next, { row: rowList[index], from: index, to: index + step });
  };

  const orderColumn = {
    key: '__order', title: orderTitle, isNoWrap: true,
    render: (row) => {
      const index = rowList.indexOf(row);
      const name = labelOf ? labelOf(row) : String(index + 1);
      return (
        <Stack direction="row" sx={{ alignItems: 'center' }}>
          <IconButton size="small" disableRipple disabled={disabled} aria-label={t('Drag to reorder {name}', { name })}
            title={t('Drag to reorder; arrow keys also move it')} aria-keyshortcuts="ArrowUp ArrowDown"
            onPointerDown={(event) => dragStart(event, index)}
            onPointerMove={(event) => { if (dragRef.current) dragRef.current.y = event.clientY; }}
            onPointerUp={() => finish(true)} onPointerCancel={() => finish(false)} onLostPointerCapture={() => finish(false)}
            onKeyDown={(event) => keyMove(event, index)}
            sx={{ cursor: disabled ? undefined : 'grab', touchAction: 'none', '&:active': { cursor: 'grabbing' } }}>
            <DragIndicator fontSize="inherit" />
          </IconButton>
          <IconButton size="small" aria-label={t('Move {name} up', { name })} disabled={disabled || index === 0}
            onClick={() => onReorder(listMove(rowList, index, index - 1), { row, from: index, to: index - 1 })}><ArrowUpward fontSize="inherit" /></IconButton>
          <IconButton size="small" aria-label={t('Move {name} down', { name })} disabled={disabled || index === rowList.length - 1}
            onClick={() => onReorder(listMove(rowList, index, index + 1), { row, from: index, to: index + 1 })}><ArrowDownward fontSize="inherit" /></IconButton>
        </Stack>
      );
    },
  };

  return (
    <Box ref={boxRef} sx={{ position: 'relative' }}>
      <DataTable {...rest} rowList={rowList} columnList={[...columnList, orderColumn]} />
      <Box ref={lineRef} aria-hidden sx={{
        display: 'none', position: 'absolute', left: 4, right: 4, height: '2px', bgcolor: 'primary.main', zIndex: 3, pointerEvents: 'none', borderRadius: 1,
        '&::before, &::after': { content: '""', position: 'absolute', top: -3, width: 8, height: 8, borderRadius: '50%', border: 2, borderColor: 'primary.main', bgcolor: 'background.paper' },
        '&::before': { left: -4 }, '&::after': { right: -4 },
      }} />
    </Box>
  );
}
