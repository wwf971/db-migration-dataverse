// The landing page (doc/dmt_impl_ui.md#the-overview): every resource on one canvas a reader pans
// and zooms, in one of two views switched at its top right: by what hangs together (the resources
// joined by a use in one group, what is used beside what uses it), or in blocks by kind, in the
// order a migration goes through them. A resource opens its page, a dashed node the form making
// one. Both are diagrams built from the graph of the resources (graph/graph-diagram.js), views of
// one scene of the card diagram framework. What is drawn is searched with the framework's search
// (card-diagram-impl.md#search): the magnifier beside the views, or Ctrl/⌘+F on the page.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import CategoryOutlined from '@mui/icons-material/CategoryOutlined';
import CenterFocusStrongOutlined from '@mui/icons-material/CenterFocusStrongOutlined';
import HubOutlined from '@mui/icons-material/HubOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import { DiagramPan } from '../diagram/DiagramHost.jsx';
import { overviewDiagramBuild, overviewLinkedBuild } from '../graph/graph-diagram.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { language, t } from '../i18n.js';

const ROOT = '/overview';
const VIEW_LIST = [['linked', 'By what hangs together', HubOutlined], ['kind', 'By kind of resource', CategoryOutlined]];
// what a dashed node of the overview opens (view/Dialog.jsx)
const ACTION_DIALOG = { connection: 'connection-create', database: 'database-create', pool: 'pool-create', 'mig-schema': 'mig-schema-create', 'mig-plan': 'mig-plan-derive',
  'mig-exec': 'mig-exec-create', diagram: 'diagram-create' };

export function overviewNodeClick(node) {
  if (!node.link) return;
  if (node.link.startsWith('action:')) store.dialogOpen(ACTION_DIALOG[node.link.slice('action:'.length)]);
  else store.go(node.link);
}


// the search of the canvas, kept by its store: the bar opens at the top right, under the controls.
// The app has no find of a page to ask, so Ctrl/⌘+F opens it here while no dialog is open
export const OverviewSearchButton = observer(function OverviewSearchButton({ switchStore }) {
  const search = switchStore?.searchStoreGet();
  useEffect(() => {
    if (!search) return undefined;
    const keyDown = (event) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey || event.key.toLowerCase() !== 'f' || store.dialog) return;
      event.preventDefault();
      search.open();
    };
    window.addEventListener('keydown', keyDown);
    return () => window.removeEventListener('keydown', keyDown);
  }, [search]);
  return (
    <Tooltip title={t('Find in the overview (Ctrl+F)')} disableInteractive>
      <span>
        <IconButton size="small" disabled={!search} aria-pressed={Boolean(search?.isOpen)} onClick={() => (search.isOpen ? search.close() : search.open())}
          sx={{ borderRadius: 1.5, ...(search?.isOpen ? { bgcolor: 'action.selected' } : {}) }}>
          <SearchOutlined sx={{ fontSize: 18 }} />
        </IconButton>
      </span>
    </Tooltip>
  );
});

export const Overview = observer(function Overview() {
  // the resources of the migration alone: the queries of the SQL tool are not of it
  const graph = useMemo(() => store.graphOf('migration'), [store.graph, store.appConfig]); // eslint-disable-line react-hooks/exhaustive-deps
  // the view chosen is remembered (uiState overview.view)
  const view = uiState.get('overview.view');
  const [switchStore, setSwitchStore] = useState(null);
  const [viewInitial] = useState(view);
  // the same graph gives the same scenes: the camera a reader left stays while nothing changed
  const provider = useMemo(() => ({
    signature: JSON.stringify([language.code, graph.nodeList, graph.edgeList]),
    root: ROOT,
    title: '',
    labelGet: () => t('Overview'),
    childListGet: () => [],
    sceneGet: (path) => (path !== ROOT ? null : {
      path, label: t('Overview'), isTitleHidden: true, viewDefault: 'linked',
      viewList: [{ id: 'linked', label: t(VIEW_LIST[0][1]), diagram: overviewLinkedBuild(graph) }, { id: 'kind', label: t(VIEW_LIST[1][1]), diagram: overviewDiagramBuild(graph) }],
    }),
    // a node opens a page of the app, or a form: nothing of the overview is a scene to enter
    linkOpen: (link) => { overviewNodeClick({ link }); return true; },
  }), [graph]);
  const viewChoose = useCallback((next) => {
    if (!next) return;
    uiState.set('overview.view', next);
    switchStore?.viewSet({ view: next });
  }, [switchStore]);
  return (
    <Box sx={{ position: 'relative', height: '100%', minHeight: 0 }}>
      <DiagramPan provider={provider} pathInitial={`${ROOT}@${viewInitial}`} onStore={setSwitchStore} />
      <Paper variant="outlined" sx={{ position: 'absolute', top: 14, right: 16, display: 'flex', alignItems: 'center', gap: 0.5, p: 0.5, borderRadius: 2 }}>
        <ToggleButtonGroup exclusive size="small" value={view} onChange={(event, next) => viewChoose(next)}>
          {VIEW_LIST.map(([id, label, Icon]) => (
            <ToggleButton key={id} value={id} sx={{ px: 1.25, py: 0.25, gap: 0.75, textTransform: 'none', fontSize: 12.5, border: 0, borderRadius: '6px !important' }}>
              <Icon sx={{ fontSize: 16 }} />{t(label)}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        <OverviewSearchButton switchStore={switchStore} />
        <Tooltip title={t('Back to where the view started: everything in sight')} disableInteractive>
          <IconButton size="small" onClick={() => switchStore?.cameraReset()} sx={{ borderRadius: 1.5 }}><CenterFocusStrongOutlined sx={{ fontSize: 18 }} /></IconButton>
        </Tooltip>
      </Paper>
    </Box>
  );
});
