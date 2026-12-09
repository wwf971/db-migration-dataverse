// The side panel (doc/dmt_impl_ui_side.md): the tree of every resource, the same whatever is shown;
// the one shown is marked in it, with dashed lines to what it uses and what uses it. It is the
// general IconTree, its items built from the graph of the resources by graph/side-diagram.js; a click
// on a node goes there. The kinds are folded and opened by the small buttons on the forks of the
// line from the overview (what is folded is remembered), and so is the tree of a kind (Queries).
// What stands under a kind is a file tree (view/SideFileTree.jsx), or compact icon nodes joined by lines:
// the reader's choice, by the switch at its top right (uiState side.kindStyle). Shown and hidden from the
// header line.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import ViewListOutlined from '@mui/icons-material/ViewListOutlined';
import KeyboardDoubleArrowLeft from '@mui/icons-material/KeyboardDoubleArrowLeft';
import KeyboardDoubleArrowRight from '@mui/icons-material/KeyboardDoubleArrowRight';
import { IconTree } from '@wwf971/react-comp-misc/mui/IconTree.jsx';
import { DEFAULTS } from '../graph/graph-diagram.js';
import { SIDE_IS_SLANT, SIDE_KIND_STYLE_DEFAULT, SIDE_TREE_OPTION, sideItemIdOf, sideItemListBuild, sideKnownSeedOf, sideNodeOf, sideRelationFinish } from '../graph/side-diagram.js';
import { SIDE_TREE_BY_KIND } from './side-tree.js';
import { KindFileTree, sideKnownNameOf, sideKnownPropsOf } from './SideFileTree.jsx';
import { store } from '../store.js';
import { TOOL } from '../tool.js';
import { uiState } from '../ui-state.js';
import { t } from '../i18n.js';

// its width is the reader's (uiState side.width): the edge between it and the page is dragged (App.jsx),
// never below SIDE_WIDTH_MIN (the min of side.width in backend/dmt/core/ui_state_entry.yaml: the same),
// so a name under a kind keeps some words beside the lane of the dashed lines
export const SIDE_WIDTH_MIN = 280;
const RAIL_WIDTH = 36;
const PADDING_X = 14;
// what stands under a kind: a file tree, or icon nodes joined by lines (graph/side-diagram.js)
const kindStyleOf = () => uiState.get('side.kindStyle') ?? SIDE_KIND_STYLE_DEFAULT;

// the width the tree really has: the panel's less its padding and its scrollbar (a classic one takes
// room, an overlay one none), or the panel over a narrow window, narrower than the width remembered.
// Drawn with a width wider than this, the trunk of the dashed lines would stand out of sight
function useWidthOf(ref, widthGuess) {
  const [width, setWidth] = useState(null);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return undefined;
    const measure = () => setWidth(Math.floor(element.clientWidth) || null);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return width ?? widthGuess;
}


const SideGraph = observer(function SideGraph() {
  // the graph of the tool shown, without the example when the config hides it
  const { graphToolShown: graph, path, root, tool } = store;
  const hostRef = useRef(null);
  const width = useWidthOf(hostRef, uiState.get('side.width') - PADDING_X * 2 - 8);
  // the items folded: remembered (uiState side.foldedList)
  const foldedIdList = uiState.get('side.foldedList');
  const style = kindStyleOf();
  const itemList = useMemo(() => sideItemListBuild(graph, root, style), [graph, root, style]);
  const focusId = useMemo(() => sideItemIdOf(graph, graph.get(path) ? path : root, style), [graph, path, root, style]);
  // the row of a tree a reader chose last: an account under its pool is the one shown from there
  const rowChosen = store.sideRowChosen;
  const diagramFinish = useMemo(() => sideRelationFinish(graph, path, width, rowChosen, style), [graph, path, width, rowChosen, style]);
  const slotOf = useCallback((item, { isFolded, onFoldedChange }) => {
    const kind = graph.get(item.kindPath);
    if (item.isFileTree) return kind ? <KindFileTree node={kind} style={style} /> : null;
    const Tree = SIDE_TREE_BY_KIND[kind?.kind];
    return Tree ? <Tree node={kind} isFolded={isFolded} onFoldedChange={onFoldedChange} /> : null;
  }, [graph, style]);
  const labelOf = useCallback((item) => t(item.resource?.label ?? ''), []);
  // What the trees under the kinds have shown, for those that kept nothing yet, read off the graph of every tool as it is
  // (sideKnownSeedOf): a kind holding nothing, a kind folded and a tool not shown have theirs before their tree is drawn,
  // so the folders of what comes to them later (an example added) start folded. A tree keeps its own once it is drawn
  const { graphByTool, toolList } = store;
  const isExampleHidden = store.isExampleHidden;
  const graphWorkspaceId = store.graphWorkspaceId;
  useEffect(() => {
    if (!graphWorkspaceId) return;
    const seed = (key, name, list) => { if (uiState.listOf(key, name) === null) uiState.listSet(key, name, list); };
    for (const one of toolList) {
      const { fileByKind, poolList } = sideKnownSeedOf(store.graphOf(one), TOOL[one].root);
      for (const [kindPath, list] of Object.entries(fileByKind)) seed('side.file.knownList', sideKnownNameOf(kindPath), list);
      if (poolList) seed('side.pool.knownList', sideKnownNameOf(), poolList);
    }
  }, [graphByTool, graphWorkspaceId, toolList, isExampleHidden]);
  // the one shown is brought into sight when it is out of it; nothing moves otherwise
  useEffect(() => {
    const frame = requestAnimationFrame(() => hostRef.current?.querySelector('.doc-card-icon.is-focus, [role="treeitem"][aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }));
    return () => cancelAnimationFrame(frame);
  }, [path, itemList, foldedIdList]);
  return (
    <Box ref={hostRef} sx={{ position: 'relative' }}>
      <KindStyleSwitch />
      {itemList.length > 0 && (
      <IconTree itemList={itemList} nodeOf={sideNodeOf} width={width} focusId={focusId} isSlant={SIDE_IS_SLANT} option={SIDE_TREE_OPTION} defaults={DEFAULTS}
        foldedIdList={foldedIdList} onFoldedChange={(list) => uiState.set('side.foldedList', list)}
        // a kind or a tree of a kind that appears new starts folded; what the panel has shown is kept by tool (each has its own items)
        {...sideKnownPropsOf('side.knownList', tool)}
        slotOf={slotOf} diagramFinish={diagramFinish} labelOf={labelOf}
        onNodeClick={(node) => { if (node.link) { store.go(node.link); store.sideOverlayClose(); } }} />
      )}
    </Box>
  );
});

// What stands under a kind, chosen at the right of the overview's row: a file tree, or marks joined by lines.
// Remembered (uiState side.kindStyle); the tree is the same tree either way, only drawn otherwise
const KIND_STYLE_CHOICE = [
  { value: 'file', label: 'Under a kind: a file tree', Icon: ViewListOutlined },
  { value: 'icon', label: 'Under a kind: marks joined by lines', Icon: AccountTreeOutlined },
];
const KindStyleSwitch = observer(function KindStyleSwitch() {
  return (
    <ToggleButtonGroup exclusive size="small" value={kindStyleOf()} aria-label={t('What stands under a kind')}
      onChange={(event, value) => { if (value) uiState.set('side.kindStyle', value); }}
      // in the row of the overview, which no dashed line reaches, scrolled with the tree; left of the button hiding the panel
      sx={{ position: 'absolute', top: -10, right: 26, zIndex: 2, bgcolor: 'background.default', '& .MuiToggleButton-root': { p: '3px', border: 'none', color: 'text.disabled', '&.Mui-selected': { color: 'text.primary', bgcolor: 'action.selected' } } }}>
      {KIND_STYLE_CHOICE.map(({ value, label, Icon }) => (
        <ToggleButton key={value} value={value} aria-label={t(label)}>
          {/* the tip on the icon: a tooltip around the button would hide it from the group */}
          <Tooltip title={t(label)} disableInteractive><Box component="span" sx={{ display: 'inline-flex' }}><Icon sx={{ fontSize: 17 }} /></Box></Tooltip>
        </ToggleButton>
      ))}
    </ToggleButtonGroup>
  );
});

export const Side = observer(function Side() {
  const { isSideShown, isNarrow } = store;
  useEffect(() => {
    if (!isSideShown || !isNarrow) return undefined;
    const onKey = (event) => { if (event.key === 'Escape' && !store.dialog) store.sideOverlayClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isSideShown, isNarrow]);
  // folded, a narrow strip keeps the way to open it in sight
  const rail = (
    <Box sx={{ width: RAIL_WIDTH, flex: 'none', borderRight: 1, borderColor: 'divider', bgcolor: 'background.default', display: 'flex', justifyContent: 'center', pt: 1 }}>
      <Tooltip title={t('Show the side panel')} placement="right" disableInteractive>
        <IconButton size="small" aria-label={t('Show the side panel')} aria-expanded={false} onClick={store.sideToggle}><KeyboardDoubleArrowRight fontSize="small" /></IconButton>
      </Tooltip>
    </Box>
  );
  if (!isSideShown) return rail;
  const panel = (
    <Box component="aside" aria-label={t('Side panel')} sx={{
      // beside the page it fills its pane, whose width is the reader's; over the page of a narrow window it has that width itself
      width: isNarrow ? uiState.get('side.width') : '100%', maxWidth: isNarrow ? `calc(100% - ${RAIL_WIDTH + 12}px)` : undefined, flex: 'none', minHeight: 0, display: 'flex', flexDirection: 'column',
      borderRight: 1, borderColor: 'divider', bgcolor: 'background.default',
      ...(isNarrow ? { position: 'absolute', top: 0, bottom: 0, left: 0, zIndex: 20, boxShadow: 8 } : { position: 'relative' }),
    }}>
      <Tooltip title={t('Hide the side panel')} placement="right" disableInteractive>
        <IconButton size="small" aria-label={t('Hide the side panel')} aria-expanded onClick={store.sideToggle}
          sx={{ position: 'absolute', top: 6, right: 6, zIndex: 2, bgcolor: 'background.default' }}><KeyboardDoubleArrowLeft fontSize="small" /></IconButton>
      </Tooltip>
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overflowX: 'hidden', px: `${PADDING_X}px`, py: 2 }}>
        <SideGraph />
      </Box>
    </Box>
  );
  if (!isNarrow) return panel;
  return (
    <>
      {rail}
      <Box aria-hidden onClick={store.sideOverlayClose} sx={{ position: 'absolute', inset: 0, zIndex: 19, bgcolor: 'rgba(0, 0, 0, 0.32)' }} />
      {panel}
    </>
  );
});
