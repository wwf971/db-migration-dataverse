// A tree of folders and what they hold, as a file manager draws one (doc/dmt_impl_ui.md#trees):
// general purpose, all Material UI. It draws and it says what the reader did; what a thing is, what
// opening, renaming or moving it means is the caller's, given as functions. It follows what TreeView
// and ItemTree of react-comp-misc do (2025/react-comp-misc/src/layout/tree/TreeView.jsx,
// src/app/side-list/ItemTree.jsx), made for this app.
//
//   <TreeView itemList selectedId onOpen
//             foldedIdList onFoldedChange
//             title? action? isSearchable? searchPlaceholder? empty?
//             iconOf? textOf? noteOf? badgeOf? titleOf? menuOf?
//             onFolderOpen? onRename? canRename? onMove? canDrag? canDrop?
//             isHeadFolder? isHeadFolded? onHeadFoldedChange? isHeadArrowShown? isRightClear?
//             label? rowHeight? indent? sx? />
//
//   itemList        [{ id, parentId, name, isFolder? }]: every thing of the tree, in the order it stands
//                   among those of its folder (parentId null: at the top). Anything else an item
//                   holds is the caller's, and comes back with it
//   selectedId      the one shown elsewhere (the page open): marked
//   onOpen(item)    a click, or Enter, on what is no folder
//   onFolderOpen    given: the name of a folder opens it as a click on a file does, and its arrow folds
//                   it; without it a click anywhere on a folder folds and opens it
//   foldedIdList, onFoldedChange   the folders folded, kept by the caller (it may remember them)
//   title, action   a head line over the tree: a few words, and the caller's buttons at its right
//   isHeadFolder    the head line is a folder holding the whole tree: its mark is a folder, its title
//                   reads as a name, a click on it folds and opens the tree (isHeadFolded,
//                   onHeadFoldedChange: kept by the caller), and what it holds stands one step in.
//                   Folded, it is marked when the one shown is inside. isHeadArrowShown (default
//                   true): the arrow before it; without it the caller draws the fold (an IconTree on
//                   its fork). Where its mark is: treeHeadMarkOf, for a line drawn to it
//   isSearchable    a search of the names, opened by its button in the head line (or Ctrl/⌘+F, or /
//                   while the tree has the keyboard): what matches is lit in the names, what does not
//                   is left out, the folders of a match stand open. Escape, or the cross, ends it
//   iconOf(item, { isOpen })    its mark; without it a folder and a file
//   textOf(item)    a few words at the end of its row, dimmed (how many it holds)
//   noteOf(item)    a word or two right after its name (how it is joined to something shown elsewhere),
//                   in the place of textOf; where the words of a row end is marked (data-tree-anchor),
//                   for a line drawn to it. Narrow, the note (or text) gives way first, then the name
//                   (an ellipsis each), the badge keeps its room, and nothing of the words lies over another
//   badgeOf(item)   a small mark right after its name, part of its words (the mark of an example)
//   isRightClear    lines of the caller come to the rows from the right (the side panel): what a row
//                   says stands right after its name (textOf too), the buttons of a folder head right
//                   after its title, all of it the words a line ends at; so no line runs through a word
//                   or a button on its way. The ⋯ of a row takes no room of its words: hovered, it
//                   stands over the right end of the row, on the ground of the panel (background.default)
//   menuOf(item)    [{ label, icon?, onClick, color?, isDisabled? } | 'divider']: what can be done with
//                   it, behind its ⋯ button and the right button of the mouse. Rename is the first
//                   line of it when the tree renames
//   onRename(item, name)   given: a name is changed in its place (F2, or Rename of the menu): Enter
//                   or leaving the field says the new name, Escape gives it up. canRename(item): which
//   onMove(item, { parentId, beforeId, afterId })   given: things are dragged. Dropped on the upper
//                   or lower edge of a row, a thing stands right before (beforeId) or right after
//                   (afterId) it in its folder; dropped on a folder, or under the last row, it is the
//                   last there (neither). How the order is kept is the caller's (ranks, for one)
//   canDrag(item), canDrop(item, { parentId, target, position })   which, and where; a folder is
//                   never dropped into itself
//
// The keyboard: the arrows move from row to row, right opens a folder and left folds it (or goes to
// its folder), Enter opens, F2 renames, Home and End go to the ends. While dragging, a folder the
// pointer rests on opens, the tree scrolls near its edges, and Escape gives the drag up.
import { useEffect, useMemo, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Divider from '@mui/material/Divider';
import IconButton from '@mui/material/IconButton';
import InputBase from '@mui/material/InputBase';
import ListItemIcon from '@mui/material/ListItemIcon';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import ChevronRightOutlined from '@mui/icons-material/ChevronRightOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import FolderOutlined from '@mui/icons-material/FolderOutlined';
import InsertDriveFileOutlined from '@mui/icons-material/InsertDriveFileOutlined';
import MoreHorizOutlined from '@mui/icons-material/MoreHorizOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import { t } from '../i18n.js';
import { SteadyText } from './SteadyText.jsx';
import { ARROW, ARROW_GAP, HEAD_PAD, ROW_HEIGHT, matchRangeList, treeHeadMarkOf, treeRowListBuild } from './tree-data.js';

export { matchRangeList, treeHeadMarkOf, treeRowListBuild };

const INDENT = 16;
const DRAG_START = 5;
const DRAG_OPEN_MS = 600;
const SCROLL_EDGE = 28;
const SCROLL_SPEED = 12;
const SELECTED_BG = 'color-mix(in srgb, var(--mui-palette-primary-main) 12%, transparent)';
const MATCH_BG = 'color-mix(in srgb, var(--mui-palette-warning-main) 38%, transparent)';

// a text with what was searched for lit in it
export function Highlight({ text, query }) {
  const rangeList = matchRangeList(text, query);
  if (rangeList.length === 0) return text;
  const partList = [];
  let reached = 0;
  rangeList.forEach(([from, to], index) => {
    if (from > reached) partList.push(text.slice(reached, from));
    partList.push(<Box key={index} component="mark" sx={{ bgcolor: MATCH_BG, color: 'inherit', borderRadius: '2px' }}>{text.slice(from, to)}</Box>);
    reached = to;
  });
  if (reached < text.length) partList.push(text.slice(reached));
  return partList;
}

export function TreeView({ itemList, selectedId = null, onOpen, onFolderOpen, foldedIdList = [], onFoldedChange, title = '', action = null, isSearchable = false, searchPlaceholder = 'Search the names',
  empty = '', iconOf, textOf, noteOf, badgeOf, titleOf, menuOf, onRename, canRename, onMove, canDrag, canDrop, label = 'Tree', rowHeight = ROW_HEIGHT, indent = INDENT, sx,
  isHeadFolder = false, isHeadFolded = false, onHeadFoldedChange, isHeadArrowShown = true, isRightClear = false }) {
  const hostRef = useRef(null);
  const searchRef = useRef(null);
  const [query, setQuery] = useState('');
  const [isSearchShown, setIsSearchShown] = useState(false);
  const [activeId, setActiveId] = useState(null);
  const [renameId, setRenameId] = useState(null);
  const [menu, setMenu] = useState(null);       // { item, x, y }
  // what a line of the menu does, done once the menu is gone: while it goes it holds the keyboard,
  // which a name being changed needs
  const menuActionRef = useRef(null);
  const [drag, setDrag] = useState(null);       // { id, x, y, drop: { targetId, position } | null }
  const foldedSet = useMemo(() => new Set(foldedIdList), [foldedIdList]);
  const itemById = useMemo(() => new Map(itemList.map((item) => [item.id, item])), [itemList]);
  const { rowList, matchCount } = useMemo(() => treeRowListBuild(itemList, foldedSet, isSearchShown ? query : ''), [itemList, foldedSet, query, isSearchShown]);
  const queryShown = isSearchShown ? query : '';
  // what a drag reads while it lasts: the tree as it is now, not as it was when the drag began (a
  // folder opens under the pointer meanwhile)
  const latest = useRef({});
  latest.current = { foldedSet, itemById, itemList, onFoldedChange, onMove, canDrop };

  const foldSet = (id, isFolded) => {
    const next = new Set(latest.current.foldedSet);
    if (isFolded) next.add(id); else next.delete(id);
    latest.current.onFoldedChange?.([...next]);
  };
  const isRenamable = (item) => Boolean(onRename) && (canRename ? canRename(item) : true);
  const rowFocus = (id) => {
    setActiveId(id);
    // after the row is drawn (a folder just opened holds it)
    const view = hostRef.current?.ownerDocument.defaultView ?? window;
    view.requestAnimationFrame(() => hostRef.current?.querySelector(`[data-tree-id="${CSS.escape(String(id))}"]`)?.focus());
  };
  const open = (row) => {
    if (row.isFolder && !onFolderOpen) foldSet(row.item.id, row.isOpen);
    else if (row.isFolder) onFolderOpen(row.item);
    else onOpen?.(row.item);
  };
  const searchOpen = () => {
    setIsSearchShown(true);
    const view = hostRef.current?.ownerDocument.defaultView ?? window;
    view.requestAnimationFrame(() => { searchRef.current?.focus(); searchRef.current?.select(); });
  };
  const searchClose = () => { setIsSearchShown(false); setQuery(''); };

  // ---------- the keyboard, on a row
  const onRowKey = (event, row, index) => {
    if (event.nativeEvent.isComposing || renameId !== null) return;
    const go = (to) => { if (rowList[to]) { event.preventDefault(); rowFocus(rowList[to].item.id); } };
    if (event.key === 'ArrowDown') go(index + 1);
    else if (event.key === 'ArrowUp') go(index - 1);
    else if (event.key === 'Home') go(0);
    else if (event.key === 'End') go(rowList.length - 1);
    else if (event.key === 'ArrowRight' && row.isFolder) {
      event.preventDefault();
      if (!row.isOpen) foldSet(row.item.id, false); else go(index + 1);
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      if (row.isFolder && row.isOpen) foldSet(row.item.id, true);
      else if (row.item.parentId !== null && row.item.parentId !== undefined) rowFocus(row.item.parentId);
    } else if (event.key === 'Enter') { event.preventDefault(); open(row); }
    else if (event.key === 'F2' && isRenamable(row.item)) { event.preventDefault(); setRenameId(row.item.id); }
    else if (isSearchable && (event.key === '/' || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'f'))) { event.preventDefault(); searchOpen(); }
  };

  // ---------- dragging: a thing taken by its row, put before or after another, or into a folder
  const dragRef = useRef(null);
  const dropOf = (id, x, y) => {
    const { itemById, canDrop } = latest.current; // eslint-disable-line no-shadow
    const host = hostRef.current;
    const element = host?.ownerDocument.elementFromPoint(x, y);
    const rowElement = element?.closest?.('[data-tree-id]');
    const item = itemById.get(id);
    const allowed = (parentId, target, position) => {
      // never into itself, or into what it holds
      for (let at = parentId; at !== null && at !== undefined; at = itemById.get(at)?.parentId ?? null) if (at === id) return false;
      return canDrop ? canDrop(item, { parentId, target, position }) !== false : true;
    };
    if (!rowElement || !host.contains(rowElement)) {
      // under the last row: the last of the top
      const rect = host?.querySelector('[data-tree-rows]')?.getBoundingClientRect();
      if (!rect || x < rect.left || x > rect.right || y < rect.top || y > rect.bottom + rowHeight * 2) return null;
      return allowed(null, null, 'inside') ? { targetId: null, position: 'inside', parentId: null } : null;
    }
    const target = [...itemById.values()].find((one) => String(one.id) === rowElement.dataset.treeId);
    if (!target || target.id === id) return null;
    const rect = rowElement.getBoundingClientRect();
    const part = (y - rect.top) / rect.height;
    const position = target.isFolder ? (part < 0.25 ? 'before' : part > 0.75 ? 'after' : 'inside') : part < 0.5 ? 'before' : 'after';
    const parentId = position === 'inside' ? target.id : target.parentId ?? null;
    if (allowed(parentId, target, position)) return { targetId: target.id, position, parentId };
    // a folder that takes nothing inside still has an edge to stand at
    if (position === 'inside') {
      const edge = part < 0.5 ? 'before' : 'after';
      return allowed(target.parentId ?? null, target, edge) ? { targetId: target.id, position: edge, parentId: target.parentId ?? null } : null;
    }
    return null;
  };
  const dragEnd = (isDropped) => {
    const session = dragRef.current;
    if (!session) return;
    dragRef.current = null;
    const view = session.view;
    view.removeEventListener('pointermove', session.onMove);
    view.removeEventListener('pointerup', session.onUp);
    view.removeEventListener('keydown', session.onKey, true);
    view.clearTimeout(session.openTimer);
    view.cancelAnimationFrame(session.scrollFrame);
    setDrag(null);
    if (!session.isDragging) return;
    // the click that ends a drag opens nothing
    const swallow = (event) => { event.stopPropagation(); event.preventDefault(); };
    view.addEventListener('click', swallow, { capture: true, once: true });
    view.setTimeout(() => view.removeEventListener('click', swallow, true), 80);
    const { itemById, itemList, onMove } = latest.current; // eslint-disable-line no-shadow
    const drop = session.drop;
    const item = itemById.get(session.id);
    if (!isDropped || !drop || !item) return;
    // put where it already stands: nothing to say
    const siblingList = itemList.filter((one) => (one.parentId ?? null) === drop.parentId && one.id !== item.id);
    const at = drop.position === 'inside' ? siblingList.length : siblingList.findIndex((one) => one.id === drop.targetId) + (drop.position === 'after' ? 1 : 0);
    const before = siblingList[at] ?? null;
    const after = siblingList[at - 1] ?? null;
    const allList = itemList.filter((one) => (one.parentId ?? null) === (item.parentId ?? null));
    const here = allList.findIndex((one) => one.id === item.id);
    if ((item.parentId ?? null) === drop.parentId && (allList[here + 1]?.id ?? null) === (before?.id ?? null) && (allList[here - 1]?.id ?? null) === (after?.id ?? null)) return;
    onMove(item, { parentId: drop.parentId, ...(before ? { beforeId: before.id } : after ? { afterId: after.id } : {}) });
  };
  const onRowPointerDown = (event, row) => {
    if (!onMove || event.button !== 0 || renameId !== null || queryShown.trim() || (canDrag && !canDrag(row.item))) return;
    if (event.target.closest('button, input, [data-tree-fold]')) return;
    const view = event.currentTarget.ownerDocument.defaultView ?? window;
    const session = { id: row.item.id, view, element: event.currentTarget, startX: event.clientX, startY: event.clientY, isDragging: false, drop: null, openTimer: 0, openId: null, scrollFrame: 0, x: 0, y: 0 };
    const scroller = (() => {
      for (let at = hostRef.current; at; at = at.parentElement) {
        const overflow = view.getComputedStyle(at).overflowY;
        if ((overflow === 'auto' || overflow === 'scroll') && at.scrollHeight > at.clientHeight) return at;
      }
      return null;
    })();
    const scrollStep = () => {
      session.scrollFrame = 0;
      if (!dragRef.current || !scroller) return;
      const rect = scroller.getBoundingClientRect();
      const near = session.y < rect.top + SCROLL_EDGE ? -(1 - Math.max(0, session.y - rect.top) / SCROLL_EDGE) : session.y > rect.bottom - SCROLL_EDGE ? 1 - Math.max(0, rect.bottom - session.y) / SCROLL_EDGE : 0;
      if (near === 0) return;
      scroller.scrollTop += near * SCROLL_SPEED;
      session.scrollFrame = view.requestAnimationFrame(scrollStep);
    };
    session.onMove = (moved) => {
      session.x = moved.clientX;
      session.y = moved.clientY;
      if (!session.isDragging && Math.hypot(moved.clientX - session.startX, moved.clientY - session.startY) < DRAG_START) return;
      session.isDragging = true;
      session.drop = dropOf(session.id, moved.clientX, moved.clientY);
      // a folded folder the pointer rests on opens
      const openId = session.drop?.position === 'inside' && session.drop.targetId !== null && latest.current.foldedSet.has(session.drop.targetId) ? session.drop.targetId : null;
      if (openId !== session.openId) {
        view.clearTimeout(session.openTimer);
        session.openId = openId;
        if (openId !== null) session.openTimer = view.setTimeout(() => foldSet(openId, false), DRAG_OPEN_MS);
      }
      if (!session.scrollFrame) session.scrollFrame = view.requestAnimationFrame(scrollStep);
      setDrag({ id: session.id, x: moved.clientX, y: moved.clientY, drop: session.drop });
    };
    session.onUp = () => dragEnd(true);
    session.onKey = (pressed) => { if (pressed.key === 'Escape') { pressed.stopPropagation(); dragEnd(false); } };
    dragRef.current = session;
    view.addEventListener('pointermove', session.onMove);
    view.addEventListener('pointerup', session.onUp);
    view.addEventListener('keydown', session.onKey, true);
  };
  useEffect(() => () => dragEnd(false), []); // eslint-disable-line react-hooks/exhaustive-deps

  const menuListOf = (item) => {
    const own = menuOf?.(item) ?? [];
    return isRenamable(item) ? [{ label: 'Rename', icon: <EditOutlined fontSize="small" />, hint: 'F2', onClick: () => setRenameId(item.id) }, ...(own.length ? ['divider'] : []), ...own] : own;
  };
  const menuList = menu ? menuListOf(menu.item) : [];
  const isHeadShown = isHeadFolder || Boolean(title) || Boolean(action) || isSearchable;
  const dragItem = drag ? itemById.get(drag.id) : null;
  // a folder head holds the whole tree: folded, nothing under it is drawn, and it is marked for the one shown inside
  const isFolded = isHeadFolder && isHeadFolded;
  const isHeadSelected = isFolded && selectedId !== null && itemById.has(selectedId);
  // what a folder head holds stands one step in: its arrows under the mark of the head
  const rowPad = HEAD_PAD + (isHeadFolder && isHeadArrowShown ? indent : 0);
  const headFold = () => onHeadFoldedChange?.(!isHeadFolded);
  const headButtonList = (
    <>
      {isSearchable && !isFolded && (
        <Tooltip title={t('Search the names')} disableInteractive>
          <IconButton size="small" aria-label={t('Search the names')} aria-pressed={isSearchShown} onClick={(event) => { event.stopPropagation(); if (isSearchShown) searchClose(); else searchOpen(); }} sx={{ p: 0.375, color: isSearchShown ? 'primary.main' : 'text.secondary' }}>
            <SearchOutlined sx={{ fontSize: 16 }} />
          </IconButton>
        </Tooltip>
      )}
      {action && <Box component="span" onClick={(event) => event.stopPropagation()} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25 }}>{action}</Box>}
    </>
  );

  return (
    <Box ref={hostRef} sx={{ minWidth: 0, display: 'flex', flexDirection: 'column', ...sx }}>
      {isHeadFolder && (
        <ButtonBase component="div" role="treeitem" data-tree-head aria-level={1} aria-expanded={!isFolded} aria-selected={isHeadSelected} aria-label={title || t(label)}
          onClick={headFold} onKeyDown={(event) => { if (event.target === event.currentTarget && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); headFold(); } }}
          sx={{ flex: 'none', width: '100%', height: rowHeight, display: 'flex', alignItems: 'center', justifyContent: 'flex-start', gap: `${ARROW_GAP}px`, pl: `${HEAD_PAD}px`, pr: 0.5, borderRadius: 1,
            fontSize: 13, textAlign: 'left', color: 'text.primary', bgcolor: isHeadSelected ? SELECTED_BG : 'transparent',
            '&:hover': { bgcolor: isHeadSelected ? SELECTED_BG : 'action.hover' }, '&.Mui-focusVisible': { boxShadow: 'inset 0 0 0 1.5px var(--mui-palette-primary-main)' } }}>
          {isHeadArrowShown && (
            <Box component="span" sx={{ flex: 'none', width: ARROW, height: ARROW, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', color: 'text.secondary' }}>
              <ChevronRightOutlined sx={{ fontSize: 16, transform: isFolded ? 'none' : 'rotate(90deg)', transition: 'transform 0.12s' }} />
            </Box>
          )}
          <Box component="span" sx={{ flex: 'none', display: 'inline-flex', color: isHeadSelected ? 'primary.main' : 'text.secondary' }}>
            {isFolded ? <FolderOutlined sx={{ fontSize: 16 }} /> : <FolderOpenOutlined sx={{ fontSize: 16 }} />}
          </Box>
          <Box component="span" sx={{ flex: 1, minWidth: 0, display: 'flex' }}>
            {/* lines from the right: the buttons are part of its words, a line drawn to the head starts after them */}
            <Box component="span" data-tree-anchor={isRightClear ? '' : undefined} sx={{ flex: '0 1 auto', minWidth: 0, display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>
              <SteadyText isBold={isHeadSelected} sx={{ flex: '0 1 auto' }}><span data-tree-anchor={isRightClear ? undefined : ''}>{title}</span></SteadyText>
              {isRightClear && <Box component="span" sx={{ flex: 'none', display: 'inline-flex', alignItems: 'center', gap: 0.25 }}>{headButtonList}</Box>}
            </Box>
          </Box>
          {!isRightClear && headButtonList}
        </ButtonBase>
      )}
      {isHeadShown && !isHeadFolder && (
        <Box sx={{ flex: 'none', display: 'flex', alignItems: 'center', minHeight: rowHeight, pl: 0.75, gap: 0.25 }}>
          <Typography noWrap variant="caption" color="text.secondary" sx={{ flex: 1, minWidth: 0, fontWeight: 600, letterSpacing: 0.2 }}>{title}</Typography>
          {isSearchable && (
            <Tooltip title={t('Search the names')} disableInteractive>
              <IconButton size="small" aria-label={t('Search the names')} aria-pressed={isSearchShown} onClick={() => (isSearchShown ? searchClose() : searchOpen())} sx={{ p: 0.375, color: isSearchShown ? 'primary.main' : 'text.secondary' }}>
                <SearchOutlined sx={{ fontSize: 16 }} />
              </IconButton>
            </Tooltip>
          )}
          {action}
        </Box>
      )}
      {isSearchShown && !isFolded && (
        <Box sx={{ flex: 'none', display: 'flex', alignItems: 'center', gap: 0.5, height: rowHeight, mx: 0.5, mb: 0.5, px: 0.75, border: 1, borderColor: 'divider', borderRadius: 1, bgcolor: 'background.paper',
          '&:focus-within': { borderColor: 'primary.main' } }}>
          <SearchOutlined sx={{ fontSize: 15, color: 'text.disabled', flex: 'none' }} />
          <InputBase inputRef={searchRef} value={query} placeholder={t(searchPlaceholder)} onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing) return;
              if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); searchClose(); }
              // down into what was found; Enter opens the first that matches
              const first = rowList.find((row) => row.isMatch) ?? rowList[0];
              if (event.key === 'ArrowDown' && first) { event.preventDefault(); rowFocus(first.item.id); }
              if (event.key === 'Enter' && first) { event.preventDefault(); open(first); }
            }}
            inputProps={{ 'aria-label': t(searchPlaceholder), spellCheck: false }} sx={{ flex: 1, minWidth: 0, fontSize: 13, '& input': { p: 0 } }} />
          {query.trim() !== '' && <Typography variant="caption" color={matchCount ? 'text.secondary' : 'error'} sx={{ flex: 'none', fontVariantNumeric: 'tabular-nums' }}>{matchCount}</Typography>}
          <IconButton size="small" aria-label={t('End the search')} onClick={searchClose} sx={{ p: 0.125, color: 'text.disabled' }}><CloseOutlined sx={{ fontSize: 14 }} /></IconButton>
        </Box>
      )}
      {!isFolded && <Box role="tree" aria-label={t(label)} data-tree-rows sx={{ minWidth: 0, position: 'relative', cursor: drag ? (drag.drop ? 'grabbing' : 'not-allowed') : 'default', userSelect: 'none' }}>
        {rowList.length === 0 && (
          <Typography variant="body2" color="text.secondary" sx={{ px: 1, py: 0.5, fontSize: 12.5 }}>{queryShown.trim() ? t('No name holds “{text}”.', { text: queryShown.trim() }) : t(empty)}</Typography>
        )}
        {rowList.map((row, index) => {
          const { item } = row;
          const isSelected = item.id === selectedId;
          const isRenaming = renameId === item.id;
          const drop = drag?.drop?.targetId === item.id ? drag.drop.position : null;
          const hasMenu = menuListOf(item).length > 0;
          const text = textOf?.(item) ?? '';
          const note = noteOf?.(item) ?? '';
          // said right after the name: how it is joined to something shown elsewhere, or, when lines come from
          // the right, the few words otherwise at the end of the row
          const after = note || (isRightClear ? text : '');
          const badge = badgeOf?.(item) ?? null;
          const icon = iconOf?.(item, { isOpen: row.isOpen })
            ?? (row.isFolder ? (row.isOpen ? <FolderOpenOutlined sx={{ fontSize: 16 }} /> : <FolderOutlined sx={{ fontSize: 16 }} />) : <InsertDriveFileOutlined sx={{ fontSize: 15 }} />);
          return (
            <ButtonBase key={item.id} component="div" role="treeitem" data-tree-id={item.id} aria-level={row.level + (isHeadFolder ? 2 : 1)} aria-selected={isSelected} aria-expanded={row.isFolder ? row.isOpen : undefined}
              tabIndex={(activeId ?? selectedId ?? rowList[0].item.id) === item.id ? 0 : -1} title={isRenaming ? undefined : titleOf?.(item)} disableRipple={isRenaming}
              onClick={() => { if (!isRenaming) { setActiveId(item.id); open(row); } }} onFocus={() => setActiveId(item.id)} onKeyDown={(event) => onRowKey(event, row, index)}
              onPointerDown={(event) => onRowPointerDown(event, row)}
              onContextMenu={(event) => { if (hasMenu) { event.preventDefault(); setActiveId(item.id); setMenu({ item, x: event.clientX, y: event.clientY }); } }}
              sx={{ position: 'relative', width: '100%', height: rowHeight, display: 'flex', alignItems: 'center', justifyContent: 'flex-start', gap: 0.5, pl: `${rowPad + row.level * indent}px`, pr: 0.5, borderRadius: 1,
                fontSize: 13, textAlign: 'left', color: 'text.primary', bgcolor: drop === 'inside' ? SELECTED_BG : isSelected ? SELECTED_BG : 'transparent',
                opacity: drag?.id === item.id ? 0.45 : 1, outline: drop === 'inside' ? '1.5px solid' : 'none', outlineColor: 'primary.main', outlineOffset: '-1.5px',
                '&:hover': { bgcolor: drag ? undefined : isSelected ? SELECTED_BG : 'action.hover' }, '&.Mui-focusVisible': { boxShadow: 'inset 0 0 0 1.5px var(--mui-palette-primary-main)' },
                '& .tree-more': { opacity: menu?.item.id === item.id ? 1 : 0 }, '&:hover .tree-more, &:focus-within .tree-more': { opacity: 1 }, '&:hover .tree-text, &:focus-within .tree-text': { display: hasMenu ? 'none' : undefined } }}>
              {/* the arrow of a folder; a file keeps its room, so names of one level stand under each other */}
              <Box component="span" data-tree-fold={row.isFolder ? '' : undefined} onClick={row.isFolder ? (event) => { event.stopPropagation(); foldSet(item.id, row.isOpen); } : undefined}
                sx={{ flex: 'none', width: 16, height: 16, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', color: 'text.secondary', borderRadius: 0.5, '&:hover': row.isFolder ? { bgcolor: 'action.selected' } : undefined }}>
                {row.isFolder && <ChevronRightOutlined sx={{ fontSize: 16, transform: row.isOpen ? 'rotate(90deg)' : 'none', transition: 'transform 0.12s' }} />}
              </Box>
              <Box component="span" sx={{ flex: 'none', display: 'inline-flex', color: isSelected ? 'primary.main' : 'text.secondary' }}>{icon}</Box>
              {isRenaming ? (
                <RenameField name={item.name} onDone={(name) => { setRenameId(null); if (name !== null && name !== item.name) onRename(item, name); rowFocus(item.id); }} />
              ) : (
                // the words of the row as long as they are (its name, its badge, what is said after them), the rest of
                // the row empty after them: a line drawn to the row ends there. Narrow, what is said after the name
                // gives way first, then the name (an ellipsis each); the badge keeps its room, and the box clips what
                // is left: nothing lies over another
                <Box component="span" sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center' }}>
                  <Box component="span" data-tree-anchor sx={{ flex: '0 1 auto', minWidth: 0, overflow: 'hidden', display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>
                    {/* never shrunk while what follows has room to give: a name shrunk by a fraction of a pixel shows an ellipsis */}
                    <Box component="span" sx={{ flex: '0 0 auto', maxWidth: '100%', minWidth: 0, display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>
                      {/* bold while it is the one shown, as wide either way: nothing after it moves */}
                      <SteadyText isBold={isSelected} sx={{ flex: '0 1 auto' }}><Highlight text={String(item.name ?? '')} query={queryShown} /></SteadyText>
                      {badge && <Box component="span" sx={{ flex: 'none', display: 'inline-flex' }}>{badge}</Box>}
                    </Box>
                    {/* not slanted: the font has no italic, and a slanted last letter would stand past the box that clips it */}
                    {after && <Typography noWrap component="span" color={note ? 'text.secondary' : 'text.disabled'} sx={{ flex: '0 1 auto', minWidth: 0, fontSize: 11.5, fontWeight: 400, fontVariantNumeric: 'tabular-nums' }}>{after}</Typography>}
                  </Box>
                </Box>
              )}
              {/* a note says how the row is joined in the place of what it says otherwise: a line drawn to it runs where the words were */}
              {!isRenaming && text && !note && !isRightClear && <Typography className="tree-text" noWrap component="span" color="text.disabled" sx={{ flex: 'none', fontSize: 11.5, fontVariantNumeric: 'tabular-nums' }}>{text}</Typography>}
              {!isRenaming && hasMenu && (
                <IconButton className="tree-more" size="small" tabIndex={-1} aria-label={t('What can be done with {name}', { name: item.name })} aria-haspopup="menu"
                  onClick={(event) => { event.stopPropagation(); const rect = event.currentTarget.getBoundingClientRect(); setMenu({ item, x: rect.left, y: rect.bottom }); }}
                  // lines from the right: it takes no room of the words, standing over the end of the row while it
                  // shows, on the ground of the row (that of the panel under the colour of the row)
                  sx={isRightClear
                    ? { position: 'absolute', right: 4, top: '50%', transform: 'translateY(-50%)', p: 0.25, color: 'text.secondary',
                      background: `linear-gradient(${isSelected ? SELECTED_BG : 'var(--mui-palette-action-hover)'}, ${isSelected ? SELECTED_BG : 'var(--mui-palette-action-hover)'}), var(--mui-palette-background-default)` }
                    : { flex: 'none', p: 0.25, color: 'text.secondary' }}>
                  <MoreHorizOutlined sx={{ fontSize: 16 }} />
                </IconButton>
              )}
              {/* where a thing dragged would stand: a line over or under the row, from where its name starts */}
              {(drop === 'before' || drop === 'after') && (
                <Box aria-hidden sx={{ position: 'absolute', left: `${rowPad + row.level * indent + 16}px`, right: 4, [drop === 'before' ? 'top' : 'bottom']: -1, height: 2, borderRadius: 1, bgcolor: 'primary.main', pointerEvents: 'none',
                  '&::before': { content: '""', position: 'absolute', left: -4, top: -2, width: 6, height: 6, borderRadius: '50%', border: '1.5px solid', borderColor: 'primary.main', bgcolor: 'background.default' } }} />
              )}
            </ButtonBase>
          );
        })}
        {/* under the last row: the last of the top */}
        {drag?.drop && drag.drop.targetId === null && <Box aria-hidden sx={{ height: 2, mx: 0.5, borderRadius: 1, bgcolor: 'primary.main' }} />}
      </Box>}
      {/* what is dragged, at the pointer */}
      {drag && dragItem && (
        <Box aria-hidden sx={{ position: 'fixed', left: drag.x + 12, top: drag.y + 10, zIndex: 2000, pointerEvents: 'none', px: 1, py: 0.25, maxWidth: 240, borderRadius: 1, border: 1, borderColor: 'divider', bgcolor: 'background.paper', boxShadow: 3,
          fontSize: 12.5, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', opacity: drag.drop ? 1 : 0.6 }}>{dragItem.name}</Box>
      )}
      <Menu open={Boolean(menu)} onClose={() => setMenu(null)} disableRestoreFocus anchorReference="anchorPosition" anchorPosition={menu ? { left: menu.x, top: menu.y } : undefined}
        slotProps={{ paper: { sx: { minWidth: 168 } }, list: { dense: true }, transition: { onExited: () => { const action = menuActionRef.current; menuActionRef.current = null; action?.(); } } }}>
        {menuList.map((one, index) => (one === 'divider' ? <Divider key={`divider-${index}`} /> : (
          <MenuItem key={one.label} disabled={one.isDisabled} onClick={() => { menuActionRef.current = one.onClick; setMenu(null); }} sx={{ fontSize: 13, color: one.color ? `${one.color}.main` : undefined }}>
            {one.icon && <ListItemIcon sx={{ color: 'inherit', minWidth: '28px !important' }}>{one.icon}</ListItemIcon>}
            <Box component="span" sx={{ flex: 1 }}>{t(one.label)}</Box>
            {one.hint && <Typography component="span" variant="caption" color="text.disabled" sx={{ ml: 2 }}>{one.hint}</Typography>}
          </MenuItem>
        )))}
      </Menu>
    </Box>
  );
}

// a name changed in its place: Enter or leaving says it, Escape gives it up (onDone(null))
function RenameField({ name, onDone }) {
  const [value, setValue] = useState(name);
  const isDoneRef = useRef(false);
  const done = (next) => { if (!isDoneRef.current) { isDoneRef.current = true; onDone(next); } };
  return (
    <InputBase autoFocus value={value} onChange={(event) => setValue(event.target.value)} onFocus={(event) => event.target.select()}
      onClick={(event) => event.stopPropagation()} onPointerDown={(event) => event.stopPropagation()}
      onKeyDown={(event) => {
        event.stopPropagation();
        if (event.nativeEvent.isComposing) return;
        if (event.key === 'Enter') { event.preventDefault(); done(value.trim() || null); }
        if (event.key === 'Escape') { event.preventDefault(); done(null); }
      }}
      onBlur={() => done(value.trim() || null)} inputProps={{ 'aria-label': t('Name'), spellCheck: false }}
      sx={{ flex: 1, minWidth: 0, fontSize: 13, px: 0.5, mr: 0.5, borderRadius: 0.5, bgcolor: 'background.paper', boxShadow: 'inset 0 0 0 1.5px var(--mui-palette-primary-main)', '& input': { p: 0, height: 20 } }} />
  );
}
