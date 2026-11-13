// The side panel (doc/dmt_impl_ui_side.md): the tree of every resource, the same whatever is shown;
// the one shown is marked in it, with dashed lines to what it uses and what uses it. It is a diagram
// of icon nodes built from the graph of the resources by graph/side-diagram.js; a click on a node
// goes there. The kinds of its first level are folded and opened by the small buttons standing on
// the line from the overview, which are the panel's own (what is folded is remembered).
// Shown and hidden from the header line.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import AddOutlined from '@mui/icons-material/AddOutlined';
import KeyboardDoubleArrowLeft from '@mui/icons-material/KeyboardDoubleArrowLeft';
import KeyboardDoubleArrowRight from '@mui/icons-material/KeyboardDoubleArrowRight';
import RemoveOutlined from '@mui/icons-material/RemoveOutlined';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
import { sideDiagramBuild } from '../graph/side-diagram.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { t } from '../i18n.js';

// its width is the reader's (uiState side.width): the edge between it and the page is dragged (App.jsx)
const RAIL_WIDTH = 36;
const PADDING_X = 14;
const PADDING_DIAGRAM = 4;
const FOLD_SIZE = 13;


const SideGraph = observer(function SideGraph() {
  const { graph, path, root } = store;
  const width = uiState.get('side.width');
  // the kinds folded: remembered (uiState side.foldedList)
  const collapsedSet = useMemo(() => new Set(uiState.get('side.foldedList')), [uiState.get('side.foldedList')]); // eslint-disable-line react-hooks/exhaustive-deps
  // where the point (0, 0) of the diagram is drawn: the diagram starts at what is drawn farthest
  // left, which moves with the one shown (its larger mark), so the folds are placed from here
  const [origin, setOrigin] = useState({ x: PADDING_DIAGRAM, y: PADDING_DIAGRAM });
  const onOrigin = useCallback((next) => setOrigin((old) => (old.x === next.x && old.y === next.y ? old : next)), []);
  const hostRef = useRef(null);
  const built = useMemo(() => sideDiagramBuild(graph, path, width - PADDING_X * 2 - 8, collapsedSet, root), [graph, path, collapsedSet, root, width]);
  // the one shown is brought into sight when it is out of it; nothing moves otherwise
  useEffect(() => {
    const frame = requestAnimationFrame(() => hostRef.current?.querySelector('.doc-card-icon.is-focus')?.scrollIntoView({ block: 'nearest' }));
    return () => cancelAnimationFrame(frame);
  }, [path, built]);
  if (!built) return null;
  const toggle = (kindPath) => {
    const next = new Set(collapsedSet);
    if (next.has(kindPath)) next.delete(kindPath); else next.add(kindPath);
    uiState.set('side.foldedList', [...next]);
  };
  return (
    <Box ref={hostRef} sx={{ position: 'relative' }}>
      <DiagramStill diagram={built.diagram} padding={PADDING_DIAGRAM} onOrigin={onOrigin} onNodeClick={(node) => { if (node.link) { store.go(node.link); store.sideOverlayClose(); } }} />
      {built.toggleList.map((one) => (
        <ButtonBase key={one.path} data-kind-path={one.path} disabled={one.isDisabled} onClick={() => toggle(one.path)} title={t(one.isCollapsed ? 'Open' : 'Fold')} aria-label={`${t(one.isCollapsed ? 'Open' : 'Fold')} ${t(graph.get(one.path).label)}`} aria-expanded={one.isDisabled ? undefined : !one.isCollapsed}
          sx={{ position: 'absolute', left: origin.x + one.x - FOLD_SIZE / 2, top: origin.y + one.y - FOLD_SIZE / 2, width: FOLD_SIZE, height: FOLD_SIZE, borderRadius: '3px', border: 1, borderColor: 'text.disabled',
            bgcolor: 'background.default', color: 'text.secondary', '&:hover': { borderColor: 'text.primary', color: 'text.primary' } }}>
          {one.isCollapsed || one.isDisabled ? <AddOutlined sx={{ fontSize: 11 }} /> : <RemoveOutlined sx={{ fontSize: 11 }} />}
        </ButtonBase>
      ))}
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
