// The landing page of the tool SQL to FetchXML (doc/s2f_impl_ui.md#the-landing-page): what hangs
// together on a canvas a reader pans and zooms, as the landing page of the migration does
// (view/Overview.jsx): the T-SQL texts with their versions, the queries of each conversion, the
// runtimes, and the lines between them: a version to each query bound to it, a query to what it runs
// on. A node opens its page; a dashed node makes something new at once. What is drawn is searched
// with the framework's search (the magnifier, or Ctrl/⌘+F on the page).
import { useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import CenterFocusStrongOutlined from '@mui/icons-material/CenterFocusStrongOutlined';
import { DiagramPan } from '../diagram/DiagramHost.jsx';
import { sql2fetchxmlOverviewBuild } from '../graph/sql2fetchxml-overview.js';
import { sqlStore } from '../sql2fetchxml-store.js';
import { store } from '../store.js';
import { language, t } from '../i18n.js';
import { OverviewSearchButton } from './Overview.jsx';

const ROOT = '/sql2fetchxml-overview';

// a dashed node: something made at once, its page shown
function actionRun(place) {
  if (place === 'tsql') sqlStore.tsqlNew();
  else sqlStore.queryNew(place);
}

export const Sql2FetchXmlOverview = observer(function Sql2FetchXmlOverview() {
  const graph = useMemo(() => store.graphOf('sql2fetchxml'), [store.graphByTool, store.appConfig]); // eslint-disable-line react-hooks/exhaustive-deps
  const [switchStore, setSwitchStore] = useState(null);
  // the same graph gives the same scene: the camera a reader left stays while nothing changed
  const provider = useMemo(() => ({
    signature: JSON.stringify([language.code, graph.nodeList, graph.edgeList]),
    root: ROOT,
    title: '',
    labelGet: () => t('SQL to FetchXML'),
    childListGet: () => [],
    sceneGet: (path) => (path !== ROOT ? null : {
      path, label: t('SQL to FetchXML'), isTitleHidden: true, viewDefault: 'linked',
      viewList: [{ id: 'linked', label: t('What hangs together'), diagram: sql2fetchxmlOverviewBuild(graph) }],
    }),
    linkOpen: (link) => {
      if (link.startsWith('action:')) actionRun(link.slice('action:'.length));
      else store.go(link);
      return true;
    },
  }), [graph]);
  return (
    <Box sx={{ position: 'relative', height: '100%', minHeight: 0 }}>
      <DiagramPan provider={provider} pathInitial={`${ROOT}@linked`} onStore={setSwitchStore} />
      <Paper variant="outlined" sx={{ position: 'absolute', top: 14, right: 16, display: 'flex', alignItems: 'center', gap: 0.5, p: 0.5, pl: 1.25, borderRadius: 2, maxWidth: 'calc(100% - 32px)' }}>
        <Typography variant="body2" color="text.secondary" noWrap sx={{ fontSize: 12.5, mr: 0.5 }}>{t('T-SQL texts, what they are written as, what that runs on')}</Typography>
        <OverviewSearchButton switchStore={switchStore} />
        <Tooltip title={t('Back to where the view started: everything in sight')} disableInteractive>
          <IconButton size="small" onClick={() => switchStore?.cameraReset()} sx={{ borderRadius: 1.5 }}><CenterFocusStrongOutlined sx={{ fontSize: 18 }} /></IconButton>
        </Tooltip>
      </Paper>
    </Box>
  );
});
