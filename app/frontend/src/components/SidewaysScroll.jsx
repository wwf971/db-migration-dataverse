// A box scrolled sideways whose scrollbar stays in sight (doc/dmt_impl_ui.md#scrolling-sideways):
// general purpose.
//
//   <SidewaysScroll sx? scrollSx? scrollRef? component? isOff?>…</SidewaysScroll>
//   <SidewaysBar scrollRef />   the bar alone, under a box scrolled sideways of one's own (DataTable)
//
// What it is for: something wider than its place (a table of many columns, a long line of code, a
// wide diagram) scrolls sideways in a box of its own, while what scrolls it up and down is another
// box around it (a page, a dialog, a box of a fixed height). The scrollbar of a box is at its
// bottom: a box taller than the view around it has its sideways scrollbar out of sight, and it
// goes with the rows when they are scrolled up and down. So the box keeps its own bar hidden, and a
// bar of the same width stands under it, sticking to the bottom of the view around it while any of
// the box is in that view (position: sticky); the two are scrolled together. Whatever holds it, the
// sideways scrollbar is where the eye expects it: at the bottom of what is seen.
//
//   sx         the frame around the box and its bar (a border, a ground: the bar takes its ground, so
//              what it stands over while it sticks is hidden): never an overflow of its own, which
//              would hold the bar instead of the view scrolling it
//   scrollSx   the box itself (its padding, what it is: component, a pre say)
//   scrollRef  the box, for its owner (its width, its children)
//   isOff      the box scrolls nothing sideways (what it holds is fitted): no bar
//
// The bar is a real scrollbar of the platform (a box of the same width, scrolled), hidden from a
// screen reader and the keyboard: the box itself scrolls by them, by the wheel and by the touchpad.
import { useLayoutEffect, useRef, useState } from 'react';
import Box from '@mui/material/Box';

// a box scrolled sideways without a scrollbar of its own: its bar is a SidewaysBar
export const SIDEWAYS_SCROLL_SX = { overflowX: 'auto', overflowY: 'hidden', scrollbarWidth: 'none', '&::-webkit-scrollbar': { display: 'none' } };

// the room a scrollbar drawn over its box (macOS) needs to be seen: a classic one takes room of its own
const OVERLAY_ROOM = 10;

// how thick a scrollbar of the platform is: 0 when it is drawn over its box. Measured once, on a box of
// its own: the bar measuring itself may be asked before its scrollbar is laid out
let scrollbarThick = null;
function scrollbarThickOf(doc) {
  if (scrollbarThick !== null) return scrollbarThick;
  const probe = doc.createElement('div');
  probe.style.cssText = 'position: absolute; top: -9999px; left: -9999px; width: 100px; height: 100px; overflow: scroll; visibility: hidden';
  doc.body.appendChild(probe);
  scrollbarThick = probe.offsetHeight - probe.clientHeight;
  probe.remove();
  return scrollbarThick;
}

export function SidewaysBar({ scrollRef, isOff = false }) {
  const barRef = useRef(null);
  const [size, setSize] = useState({ scroll: 0, client: 0 });
  const [isOverlay, setIsOverlay] = useState(false);
  const isShown = !isOff && size.scroll > size.client + 1;
  useLayoutEffect(() => {
    const box = scrollRef.current;
    const bar = barRef.current;
    if (!box || !bar) return undefined;
    const view = box.ownerDocument.defaultView ?? window;
    setIsOverlay(scrollbarThickOf(box.ownerDocument) === 0);
    const measure = () => setSize((old) => (old.scroll === box.scrollWidth && old.client === box.clientWidth ? old : { scroll: box.scrollWidth, client: box.clientWidth }));
    measure();
    // the box, and what it holds, as their sizes change (a row more, a column dragged wider)
    const resize = new view.ResizeObserver(measure);
    resize.observe(box);
    const observeChildren = () => { for (const child of box.children) resize.observe(child); };
    observeChildren();
    const mutation = new view.MutationObserver(() => { observeChildren(); measure(); });
    mutation.observe(box, { childList: true });
    // scrolled together; a scroll set to where it already is starts nothing
    const fromBox = () => { if (Math.abs(bar.scrollLeft - box.scrollLeft) > 0.5) bar.scrollLeft = box.scrollLeft; };
    const fromBar = () => { if (Math.abs(box.scrollLeft - bar.scrollLeft) > 0.5) box.scrollLeft = bar.scrollLeft; };
    box.addEventListener('scroll', fromBox, { passive: true });
    bar.addEventListener('scroll', fromBar, { passive: true });
    return () => { resize.disconnect(); mutation.disconnect(); box.removeEventListener('scroll', fromBox); bar.removeEventListener('scroll', fromBar); };
  }, [scrollRef]);
  // shown again: where the box is
  useLayoutEffect(() => {
    const box = scrollRef.current;
    const bar = barRef.current;
    if (!isShown || !box || !bar) return;
    bar.scrollLeft = box.scrollLeft;
  }, [isShown, scrollRef, size]);
  return (
    <Box ref={barRef} aria-hidden tabIndex={-1} data-sideways-bar
      sx={{ display: isShown ? 'block' : 'none', position: 'sticky', bottom: 0, zIndex: 3, overflowX: 'auto', overflowY: 'hidden', bgcolor: 'inherit',
        borderBottomLeftRadius: 'inherit', borderBottomRightRadius: 'inherit' }}>
      {/* px said in words: a number up to 1 is a fraction of the box to sx */}
      <Box sx={{ width: `${size.scroll}px`, height: `${isOverlay ? OVERLAY_ROOM : 1}px` }} />
    </Box>
  );
}

export function SidewaysScroll({ children, sx, scrollSx, scrollRef, component = 'div', isOff = false }) {
  const ownRef = useRef(null);
  const ref = scrollRef ?? ownRef;
  return (
    <Box sx={{ position: 'relative', ...sx }}>
      <Box ref={ref} component={component} sx={{ ...SIDEWAYS_SCROLL_SX, ...(isOff ? { overflowX: 'hidden' } : {}), ...scrollSx }}>{children}</Box>
      <SidewaysBar scrollRef={ref} isOff={isOff} />
    </Box>
  );
}
