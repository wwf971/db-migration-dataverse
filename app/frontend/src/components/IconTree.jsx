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
//   diagramFinish(diagram, layout)   adds to the diagram what is not of the tree (lines between nodes)
//   onNodeClick(node)   a click on a node; a fold is a button of its own and never reaches it
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import AddOutlined from '@mui/icons-material/AddOutlined';
import RemoveOutlined from '@mui/icons-material/RemoveOutlined';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
import { iconTreeBuild } from './icon-tree-data.js';
import { t } from '../i18n.js';

const FOLD_SIZE = 13;
// the mark of a fork with nothing to fold: smaller than a fold, and not a box
const DOT_SIZE = 6;

export function IconTree({ itemList, nodeOf, width, foldedIdList = [], onFoldedChange, focusId = null, isSlant = false, isFoldable = true, option,
  slotOf, diagramFinish, onNodeClick, labelOf, padding = 4, defaults }) {
  // where the point (0, 0) of the diagram is drawn: the diagram starts at what is drawn farthest
  // left, which moves with the larger mark of the one shown, so folds and slots are placed from here
  const [origin, setOrigin] = useState({ x: padding, y: padding });
  const onOrigin = useCallback((next) => setOrigin((old) => (old.x === next.x && old.y === next.y ? old : next)), []);
  const [slotHeightById, setSlotHeightById] = useState({});
  const onSlotHeight = useCallback((id, height) => setSlotHeightById((old) => (old[id] === height ? old : { ...old, [id]: height })), []);
  const foldedIdSet = useMemo(() => new Set(foldedIdList), [foldedIdList]);
  const { diagram, layout } = useMemo(() => iconTreeBuild(itemList, { ...option, nodeOf, diagramFinish, defaults, width, foldedIdSet, focusId, slotHeightById, isSlant, isFoldable }),
    [itemList, option, nodeOf, diagramFinish, defaults, width, foldedIdSet, focusId, slotHeightById, isSlant, isFoldable]);
  const foldSet = (id, isFolded) => {
    const next = new Set(foldedIdSet);
    if (isFolded) next.add(id); else next.delete(id);
    onFoldedChange?.([...next]);
  };
  const itemById = useMemo(() => new Map(itemList.map((item) => [item.id, item])), [itemList]);
  const dotColor = layout.option.lineStyle.stroke;
  return (
    <Box data-icon-tree sx={{ position: 'relative', minHeight: origin.y + layout.height }}>
      <DiagramStill diagram={diagram} padding={padding} onOrigin={onOrigin} onNodeClick={onNodeClick} />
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
