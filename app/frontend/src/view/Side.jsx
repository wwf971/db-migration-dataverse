// The side panel (doc/dmt_impl_ui_side.md): the tree of every resource, the same whatever is shown;
// the one shown is marked in it, with dashed lines to what it uses and what uses it. It is the
// general IconTree, its items built from the graph of the resources by graph/side-diagram.js; a click
// on a node goes there. The kinds are folded and opened by the small buttons on the forks of the
// line from the overview (what is folded is remembered), and so is the tree of a kind (Queries).
// Shown and hidden from the header line.
import { useCallback, useEffect, useMemo, useRef } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import KeyboardDoubleArrowLeft from '@mui/icons-material/KeyboardDoubleArrowLeft';
import KeyboardDoubleArrowRight from '@mui/icons-material/KeyboardDoubleArrowRight';
import { IconTree } from '../components/IconTree.jsx';
import { DEFAULTS } from '../graph/graph-diagram.js';
import { SIDE_IS_SLANT, SIDE_TREE_OPTION, sideItemIdOf, sideItemListBuild, sideNodeOf, sideRelationFinish } from '../graph/side-diagram.js';
import { SIDE_TREE_BY_KIND } from './side-tree.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { t } from '../i18n.js';

// its width is the reader's (uiState side.width): the edge between it and the page is dragged (App.jsx)
const RAIL_WIDTH = 36;
const PADDING_X = 14;


const SideGraph = observer(function SideGraph() {
  // the graph of the tool shown, without the example when the config hides it
  const { graphToolShown: graph, path, root } = store;
  const width = uiState.get('side.width') - PADDING_X * 2 - 8;
  // the items folded: remembered (uiState side.foldedList)
  const foldedIdList = uiState.get('side.foldedList');
  const hostRef = useRef(null);
  const itemList = useMemo(() => sideItemListBuild(graph, root), [graph, root]);
  const focusId = useMemo(() => sideItemIdOf(graph, graph.get(path) ? path : root), [graph, path, root]);
  // the row of a tree a reader chose last: an account under its pool is the one shown from there
  const rowChosen = store.sideRowChosen;
  const diagramFinish = useMemo(() => sideRelationFinish(graph, path, width, rowChosen), [graph, path, width, rowChosen]);
  const slotOf = useCallback((item, { isFolded, onFoldedChange }) => {
    const kind = graph.get(item.kindPath);
    const Tree = SIDE_TREE_BY_KIND[kind?.kind];
    return Tree ? <Tree node={kind} isFolded={isFolded} onFoldedChange={onFoldedChange} /> : null;
  }, [graph]);
  const labelOf = useCallback((item) => t(item.resource?.label ?? ''), []);
  // the one shown is brought into sight when it is out of it; nothing moves otherwise
  useEffect(() => {
    const frame = requestAnimationFrame(() => hostRef.current?.querySelector('.doc-card-icon.is-focus, [role="treeitem"][aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }));
    return () => cancelAnimationFrame(frame);
  }, [path, itemList, foldedIdList]);
  if (itemList.length === 0) return null;
  return (
    <Box ref={hostRef}>
      <IconTree itemList={itemList} nodeOf={sideNodeOf} width={width} focusId={focusId} isSlant={SIDE_IS_SLANT} option={SIDE_TREE_OPTION} defaults={DEFAULTS}
        foldedIdList={foldedIdList} onFoldedChange={(list) => uiState.set('side.foldedList', list)}
        slotOf={slotOf} diagramFinish={diagramFinish} labelOf={labelOf}
        onNodeClick={(node) => { if (node.link) { store.go(node.link); store.sideOverlayClose(); } }} />
    </Box>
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
