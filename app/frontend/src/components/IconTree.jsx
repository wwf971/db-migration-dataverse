// A tree of icon nodes joined by lines, each level one step right of its parent, folds on the forks
// (doc/dmt_impl_ui.md#icon-trees): general purpose. It is a still diagram of the card diagram
// framework; what its items are, how one is drawn and what a click means is the caller's. The
// layout is components/icon-tree-data.js.
//
//   <IconTree itemList nodeOf width
//             foldedIdList onFoldedChange focusId?
//             isSlant? isFoldable? option?
//             slotOf? diagramFinish? onNodeClick? labelOf? padding? />
//
//   itemList        [{ id, parentId, isFoldable?, isDescendantFoldable?, slot? }]: see icon-tree-data.js,
//                   which also says which items have a fold, by priority
//   nodeOf(item, { isFocus })   the card of the framework drawing an item (an icon node); its place and
//                   size are the tree's
//   width           the room of the tree: every node reaches its right edge (less option.rightRoom)
//   foldedIdList, onFoldedChange   the items folded, kept by the caller (it may remember them). A folded
//                   item stands in for what it holds: it is marked when the one shown is inside it
//   focusId         the item shown: its node is marked (isFocus), or the folded item it is inside
//   isSlant         branches enter their child on a slant of 45° (default: horizontally)
//   isFoldable      the tree's own say on folds, the last of the priority (default true)
//   option          the rest of ICON_TREE_OPTION (row height, indents, rightRoom…)
//   slotOf(item, { isFolded, isFocus, onFoldedChange })   what fills a slot item (another tree, say):
//                   laid where the tree keeps room for it, as high as it is (measured, followed when
//                   it changes); isFolded: show only its head
//   diagramFinish(diagram, layout)   adds to the diagram what is not of the tree (lines between nodes);
//                   layout.anchorById: the places inside the slots a line can end at (below)
//   onNodeClick(node)   a click on a node; a fold is a button of its own and never reaches it
//
// Anchors: what fills a slot may mark places a line of the caller ends at, a row of a tree that is in
// the slot (TreeView marks its rows with data-tree-id and the end of their words with
// data-tree-anchor, its head with data-tree-head). They are measured once a slot is laid out and again
// when what it holds changes (a folder folded, a search), as { id: { x, y } } in the coordinates of the
// diagram: x just past the words, y the middle of the row; the head of a slot is anchored by the id of
// the slot itself.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import AddOutlined from '@mui/icons-material/AddOutlined';
import RemoveOutlined from '@mui/icons-material/RemoveOutlined';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
import { iconTreeBuild, iconTreeFrameOf } from './icon-tree-data.js';
import { t } from '../i18n.js';

const FOLD_SIZE = 13;
// the mark of a fork with nothing to fold: smaller than a fold, and not a box
const DOT_SIZE = 6;

export function IconTree({ itemList, nodeOf, width, foldedIdList = [], onFoldedChange, focusId = null, isSlant = false, isFoldable = true, option,
  slotOf, diagramFinish, onNodeClick, labelOf, padding = 4, defaults }) {
  // where the point (0, 0) of the diagram is drawn: folds and slots are placed from here. The frame of
  // the drawing is the tree's, from its layout, so the larger mark of the one shown, whichever it is,
  // moves nothing (doc/dmt_impl_ui.md#icon-trees)
  const [origin, setOrigin] = useState({ x: padding, y: padding });
  const onOrigin = useCallback((next) => setOrigin((old) => (old.x === next.x && old.y === next.y ? old : next)), []);
  const [slotHeightById, setSlotHeightById] = useState({});
  const onSlotHeight = useCallback((id, height) => setSlotHeightById((old) => (old[id] === height ? old : { ...old, [id]: height })), []);
  const foldedIdSet = useMemo(() => new Set(foldedIdList), [foldedIdList]);
  const hostRef = useRef(null);
  const anchorById = useSlotAnchor(hostRef, origin);
  const { diagram, layout } = useMemo(() => iconTreeBuild(itemList, { ...option, nodeOf, diagramFinish, defaults, width, foldedIdSet, focusId, slotHeightById, isSlant, isFoldable, anchorById }),
    [itemList, option, nodeOf, diagramFinish, defaults, width, foldedIdSet, focusId, slotHeightById, isSlant, isFoldable, anchorById]);
  const foldSet = (id, isFolded) => {
    const next = new Set(foldedIdSet);
    if (isFolded) next.add(id); else next.delete(id);
    onFoldedChange?.([...next]);
  };
  const itemById = useMemo(() => new Map(itemList.map((item) => [item.id, item])), [itemList]);
  const dotColor = layout.option.lineStyle.stroke;
  const frame = useMemo(() => iconTreeFrameOf(layout.option), [layout.option]);
  return (
    <Box ref={hostRef} data-icon-tree sx={{ position: 'relative', minHeight: origin.y + layout.height }}>
      <DiagramStill diagram={diagram} padding={padding} frame={frame} onOrigin={onOrigin} onNodeClick={onNodeClick} />
      {slotOf && layout.slotList.map((slot) => (
        <IconTreeSlot key={slot.item.id} slot={slot} origin={origin} onHeight={onSlotHeight}>
          {slotOf(slot.item, { isFolded: slot.isFolded, isFocus: slot.isFocus, onFoldedChange: (isFolded) => foldSet(slot.item.id, isFolded) })}
        </IconTreeSlot>
      ))}
      {layout.foldList.map((one) => {
        const label = labelOf?.(itemById.get(one.id)) ?? '';
        return one.isDot ? (
          // nothing under it to fold: no button, and nothing that looks like one
          <Box key={one.id} data-fold-id={one.id} data-fold="none" title={t('Nothing under it to fold')} aria-hidden
            sx={{ position: 'absolute', left: origin.x + one.x - DOT_SIZE / 2, top: origin.y + one.y - DOT_SIZE / 2, width: DOT_SIZE, height: DOT_SIZE, borderRadius: '50%', bgcolor: dotColor }} />
        ) : (
          <ButtonBase key={one.id} data-fold-id={one.id} onClick={() => foldSet(one.id, !one.isFolded)} title={t(one.isFolded ? 'Open' : 'Fold')}
            aria-label={`${t(one.isFolded ? 'Open' : 'Fold')} ${label}`.trim()} aria-expanded={!one.isFolded}
            sx={{ position: 'absolute', left: origin.x + one.x - FOLD_SIZE / 2, top: origin.y + one.y - FOLD_SIZE / 2, width: FOLD_SIZE, height: FOLD_SIZE, borderRadius: '3px', border: 1, borderColor: 'text.disabled',
              bgcolor: 'background.default', color: 'text.secondary', zIndex: 1, '&:hover': { borderColor: 'text.primary', color: 'text.primary' } }}>
            {one.isFolded ? <AddOutlined sx={{ fontSize: 11 }} /> : <RemoveOutlined sx={{ fontSize: 11 }} />}
          </ButtonBase>
        );
      })}
    </Box>
  );
}

// The anchors inside the slots (see the head of this file): measured after every layout, and again when
// what a slot holds changes. A new set is given only when something moved, so the diagram is built
// again only then
function useSlotAnchor(hostRef, origin) {
  const [anchorById, setAnchorById] = useState({});
  const measure = useCallback(() => {
    const host = hostRef.current;
    if (!host) return;
    const box = host.getBoundingClientRect();
    const next = {};
    const place = (element, id) => {
      const row = element.getBoundingClientRect();
      if (row.height === 0) return;
      const words = element.querySelector('[data-tree-anchor]') ?? element;
      // the end of the words themselves, not of the box they are laid in (it may fill the row)
      const range = element.ownerDocument.createRange();
      range.selectNodeContents(words);
      const right = Math.min(range.getBoundingClientRect().right || words.getBoundingClientRect().right, words.getBoundingClientRect().right);
      next[id] = { x: Math.round(right - box.left - origin.x + 4), y: Math.round(row.top + row.height / 2 - box.top - origin.y) };
    };
    for (const slot of host.querySelectorAll('[data-icon-tree-slot]')) {
      const head = slot.querySelector('[data-tree-head]');
      if (head) place(head, slot.getAttribute('data-icon-tree-slot'));
      for (const row of slot.querySelectorAll('[data-tree-id]')) place(row, row.getAttribute('data-tree-id'));
    }
    setAnchorById((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next));
  }, [hostRef, origin.x, origin.y]);
  useLayoutEffect(measure);
  useEffect(() => {
    const host = hostRef.current;
    if (!host) return undefined;
    const view = host.ownerDocument.defaultView ?? window;
    // only what changes inside a slot (a row, its words): the diagram drawn again changes no anchor
    const mutation = new view.MutationObserver((recordList) => { if (recordList.some((one) => (one.target.parentElement ?? one.target).closest?.('[data-icon-tree-slot]'))) measure(); });
    mutation.observe(host, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['aria-expanded', 'data-tree-id'] });
    const resize = new view.ResizeObserver(measure);
    resize.observe(host);
    // words are as wide as their font once it is there
    const fontSet = host.ownerDocument.fonts;
    fontSet?.addEventListener?.('loadingdone', measure);
    return () => { mutation.disconnect(); resize.disconnect(); fontSet?.removeEventListener?.('loadingdone', measure); };
  }, [hostRef, measure]);
  return anchorById;
}

// what fills a slot, where the tree keeps its room; how high it is said back, so the room follows it
function IconTreeSlot({ slot, origin, onHeight, children }) {
  const ref = useRef(null);
  const id = slot.item.id;
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return undefined;
    const report = () => onHeight(id, Math.ceil(element.getBoundingClientRect().height));
    report();
    const observer = new ResizeObserver(report);
    observer.observe(element);
    return () => observer.disconnect();
  }, [id, onHeight]);
  return <Box ref={ref} data-icon-tree-slot={id} sx={{ position: 'absolute', left: origin.x + slot.x, top: origin.y + slot.y, width: slot.width }}>{children}</Box>;
}
