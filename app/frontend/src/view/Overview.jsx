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
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import CategoryOutlined from '@mui/icons-material/CategoryOutlined';
import CenterFocusStrongOutlined from '@mui/icons-material/CenterFocusStrongOutlined';
import HubOutlined from '@mui/icons-material/HubOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import VisibilityOffOutlined from '@mui/icons-material/VisibilityOffOutlined';
import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import { DiagramPan } from '../diagram/DiagramHost.jsx';
import { OVERVIEW_BY_TOOL, overviewDiagramBuild, overviewLinkedBuild } from '../graph/graph-diagram.js';
import { checkPlanNew } from './check-act.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { language, t } from '../i18n.js';

const ROOT = '/overview';
const VIEW_LIST = [['linked', 'By what hangs together', HubOutlined], ['kind', 'By kind of resource', CategoryOutlined]];
// The scene has each view with its lines and without (linked, linked-lines, kind, kind-lines): turning
// the lines on or off goes from one view to the other, a morph of the framework, so the blocks move
// to where they stand now and the lines fade in or out rather than the page being drawn anew
const viewIdOf = (view, isLineShown) => (isLineShown ? `${view}-lines` : view);
const BUILD_BY_VIEW = { linked: overviewLinkedBuild, kind: overviewDiagramBuild };
// what a dashed node of the overview does: a form opened (view/Dialog.jsx), or something made at once
const ACTION_DIALOG = { connection: 'connection-create', database: 'database-create', pool: 'pool-create', 'mig-schema': 'mig-schema-create', 'mig-plan': 'mig-plan-derive',
  'mig-exec': 'mig-exec-create', diagram: 'diagram-create', 'check-plan': () => checkPlanNew() };

export function overviewNodeClick(node) {
  if (!node.link) return;
  const action = node.link.startsWith('action:') ? ACTION_DIALOG[node.link.slice('action:'.length)] : null;
  if (typeof action === 'function') action();
  else if (action) store.dialogOpen(action);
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

// The example data shown or hidden, in every tool at once (the config example.isHidden): a button of the
// controls of a landing page, there while the workspace holds the example. What else can be done with
// it (made again, removed) is in the settings
export const ExampleShownButton = observer(function ExampleShownButton() {
  if (!store.isExamplePresent) return null;
  const isHidden = store.isExampleHidden;
  return (
    <Tooltip title={t(isHidden ? 'The example data is hidden: show it' : 'The example data is shown: hide it')} disableInteractive>
      <ToggleButton value="example" size="small" selected={!isHidden} aria-pressed={!isHidden} onChange={() => store.exampleShownSet(isHidden)}
        sx={{ px: 1.25, py: 0.25, gap: 0.75, textTransform: 'none', fontSize: 12.5, border: 0, borderRadius: '6px !important', color: isHidden ? 'text.disabled' : undefined }}>
        {isHidden ? <VisibilityOffOutlined sx={{ fontSize: 16 }} /> : <VisibilityOutlined sx={{ fontSize: 16 }} />}{t('Example data')}
      </ToggleButton>
    </Tooltip>
  );
});

// tool: the tool whose landing page this is, drawn from its own graph (the migration, the migration check)
export const Overview = observer(function Overview({ tool = 'migration' }) {
  const option = OVERVIEW_BY_TOOL[tool];
  const graph = useMemo(() => store.graphOf(tool), [tool, store.graphByTool, store.appConfig]); // eslint-disable-line react-hooks/exhaustive-deps
  // the view chosen is remembered (uiState overview.view), and whether the lines are drawn in both (overview.isLineShown)
  const view = uiState.get('overview.view');
  const isLineShown = uiState.get('overview.isLineShown') !== false;
  const [switchStore, setSwitchStore] = useState(null);
  const [pathInitial] = useState(() => `${ROOT}@${viewIdOf(view, isLineShown)}`);
  // the same graph gives the same scenes: the camera a reader left stays while nothing changed. The four
  // views are built once for a graph and a language
  const provider = useMemo(() => {
    const built = { code: null, viewList: null };
    const viewListGet = () => {
      if (built.code === language.code) return built.viewList;
      built.code = language.code;
      built.viewList = VIEW_LIST.flatMap(([id, label]) => [false, true].map((isLine) => ({
        id: viewIdOf(id, isLine), label: t(label), diagram: BUILD_BY_VIEW[id](graph, option, { isLineShown: isLine }),
      })));
      return built.viewList;
    };
    return {
      signature: JSON.stringify([language.code, graph.nodeList, graph.edgeList]),
      root: ROOT,
      title: '',
      labelGet: () => t('Overview'),
      childListGet: () => [],
      sceneGet: (path) => (path !== ROOT ? null : { path, label: t('Overview'), isTitleHidden: true, viewDefault: viewIdOf('linked', true), viewList: viewListGet() }),
      // a node opens a page of the app, or a form: nothing of the overview is a scene to enter
      linkOpen: (link) => { overviewNodeClick({ link }); return true; },
    };
  }, [graph, option]);
  const viewChoose = useCallback((next) => {
    if (!next) return;
    uiState.set('overview.view', next);
    switchStore?.viewSet({ view: viewIdOf(next, isLineShown) });
  }, [switchStore, isLineShown]);
  const lineShownSet = useCallback((next) => {
    uiState.set('overview.isLineShown', next);
    switchStore?.viewSet({ view: viewIdOf(view, next) });
  }, [switchStore, view]);
  return (
    <Box sx={{ position: 'relative', height: '100%', minHeight: 0 }}>
      <DiagramPan provider={provider} pathInitial={pathInitial} onStore={setSwitchStore} />
      <Paper variant="outlined" sx={{ position: 'absolute', top: 14, right: 16, display: 'flex', alignItems: 'center', gap: 0.5, p: 0.5, borderRadius: 2 }}>
        <ToggleButtonGroup exclusive size="small" value={view} onChange={(event, next) => viewChoose(next)}>
          {VIEW_LIST.map(([id, label, Icon]) => (
            <ToggleButton key={id} value={id} sx={{ px: 1.25, py: 0.25, gap: 0.75, textTransform: 'none', fontSize: 12.5, border: 0, borderRadius: '6px !important' }}>
              <Icon sx={{ fontSize: 16 }} />{t(label)}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Tooltip title={t('The lines of what uses what, in both views')} disableInteractive>
          <FormControlLabel label={t('Show lines')} sx={{ m: 0, pl: 0.5, pr: 1, gap: 0.25, '& .MuiFormControlLabel-label': { fontSize: 12.5 } }}
            control={<Checkbox size="small" checked={isLineShown} onChange={(event) => lineShownSet(event.target.checked)} sx={{ p: 0.5 }} />} />
        </Tooltip>
        {store.isExamplePresent && <Box sx={{ width: '1px', height: 20, bgcolor: 'divider', mx: 0.25 }} />}
        <ExampleShownButton />
        <OverviewSearchButton switchStore={switchStore} />
        <Tooltip title={t('Back to where the view started: everything in sight')} disableInteractive>
          <IconButton size="small" onClick={() => switchStore?.cameraReset()} sx={{ borderRadius: 1.5 }}><CenterFocusStrongOutlined sx={{ fontSize: 18 }} /></IconButton>
        </Tooltip>
      </Paper>
    </Box>
  );
});
