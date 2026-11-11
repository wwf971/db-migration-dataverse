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
import AddOutlined from '@mui/icons-material/AddOutlined';
import RemoveOutlined from '@mui/icons-material/RemoveOutlined';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
import { sideDiagramBuild } from '../graph/side-diagram.js';
import { store } from '../store.js';
import { t } from '../i18n.js';

export const SIDE_WIDTH = 348;
const PADDING_X = 14;
const PADDING_DIAGRAM = 4;
const FOLD_SIZE = 13;

function collapsedRead() {
  try {
    return new Set(JSON.parse(window.localStorage.getItem('dmt.side.collapsed') || '[]'));
  } catch {
    return new Set();
  }
}

const SideGraph = observer(function SideGraph() {
  const { graph, path } = store;
  const [collapsedSet, setCollapsedSet] = useState(collapsedRead);
  // where the point (0, 0) of the diagram is drawn: the diagram starts at what is drawn farthest
  // left, which moves with the one shown (its larger mark), so the folds are placed from here
  const [origin, setOrigin] = useState({ x: PADDING_DIAGRAM, y: PADDING_DIAGRAM });
  const onOrigin = useCallback((next) => setOrigin((old) => (old.x === next.x && old.y === next.y ? old : next)), []);
  const hostRef = useRef(null);
  const built = useMemo(() => sideDiagramBuild(graph, path, SIDE_WIDTH - PADDING_X * 2 - 8, collapsedSet), [graph, path, collapsedSet]);
  // the one shown is brought into sight when it is out of it; nothing moves otherwise
  useEffect(() => {
    const frame = requestAnimationFrame(() => hostRef.current?.querySelector('.doc-card-icon.is-focus')?.scrollIntoView({ block: 'nearest' }));
    return () => cancelAnimationFrame(frame);
  }, [path, built]);
  if (!built) return null;
  const toggle = (kindPath) => {
    const next = new Set(collapsedSet);
    if (next.has(kindPath)) next.delete(kindPath); else next.add(kindPath);
    setCollapsedSet(next);
    try { window.localStorage.setItem('dmt.side.collapsed', JSON.stringify([...next])); } catch { /* for this visit only */ }
  };
  return (
    <Box ref={hostRef} sx={{ position: 'relative' }}>
      <DiagramStill diagram={built.diagram} padding={PADDING_DIAGRAM} onOrigin={onOrigin} onNodeClick={(node) => node.link && store.go(node.link)} />
      {built.toggleList.map((one) => (
        <ButtonBase key={one.path} onClick={() => toggle(one.path)} title={t(one.isCollapsed ? 'Open' : 'Fold')} aria-label={t(one.isCollapsed ? 'Open' : 'Fold')} aria-expanded={!one.isCollapsed}
          sx={{ position: 'absolute', left: origin.x + one.x - FOLD_SIZE / 2, top: origin.y + one.y - FOLD_SIZE / 2, width: FOLD_SIZE, height: FOLD_SIZE, borderRadius: '3px', border: 1, borderColor: 'text.disabled',
            bgcolor: 'background.default', color: 'text.secondary', '&:hover': { borderColor: 'text.primary', color: 'text.primary' } }}>
          {one.isCollapsed ? <AddOutlined sx={{ fontSize: 11 }} /> : <RemoveOutlined sx={{ fontSize: 11 }} />}
        </ButtonBase>
      ))}
    </Box>
  );
});

export const Side = observer(function Side() {
  if (!store.isSideShown) return null;
  return (
    <Box component="aside" sx={{ width: SIDE_WIDTH, flex: 'none', borderRight: 1, borderColor: 'divider', bgcolor: 'background.default', minHeight: 0, overflowY: 'auto', overflowX: 'hidden', px: `${PADDING_X}px`, py: 2 }}>
      <SideGraph />
    </Box>
  );
});
