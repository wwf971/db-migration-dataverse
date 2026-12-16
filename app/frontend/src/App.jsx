// The app (doc/dmt_impl_ui.md): the header line, which is the title bar of the window and holds
// the path, the switch between the tools of the app and the controls; the side panel, drawing what is around the resource shown; the page
// of that resource. The cover of the start
// (index.html) stays until the first page is ready.
import { observer } from 'mobx-react-lite';
import { useEffect } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import IconButton from '@mui/material/IconButton';
import Snackbar from '@mui/material/Snackbar';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import Typography from '@mui/material/Typography';
import ReplayOutlined from '@mui/icons-material/ReplayOutlined';
import { ActionButton, Page } from '@wwf971/react-comp-misc/mui';
import { PanelSplit } from '@wwf971/react-comp-misc/mui/PanelSplit.jsx';
import { ModeRail } from './view/ModeRail.jsx';
import { store } from './store.js';
import { uiState } from './ui-state.js';
import { target } from './target.js';
import { ApiDetail, ApiList } from './view/Api.jsx';
import { CanvasDetail } from './view/Canvas.jsx';
import { CheckView } from './view/Check.jsx';
import { CheckInputView } from './view/CheckInput.jsx';
import { ConnectionDetail, ConnectionList } from './view/Connection.jsx';
import { DatabaseDetail, DatabaseList } from './view/Database.jsx';
import { DialogHost } from './view/Dialog.jsx';
import { ErrorDetail } from './view/ErrorDetail.jsx';
import { DiagramDetail, DiagramList } from './view/Diagram.jsx';
import { MigExecDetail, MigExecList } from './view/MigExec.jsx';
import { MigPlanDetail, MigPlanList } from './view/MigPlan.jsx';
import { MigReportDetail, MigReportView } from './view/MigReport.jsx';
import { CheckPlanTableDetail, CheckPlanTableList } from './view/CheckPlanTable.jsx';
import { Overview } from './view/Overview.jsx';
import { Header } from './view/Header.jsx';
import { InstanceCover } from './view/InstanceCover.jsx';
import { MessagePanel } from './view/Message.jsx';
import { PoolDetail, PoolList } from './view/Pool.jsx';
import { SIDE_WIDTH_MIN, Side } from './view/Side.jsx';
import { ScopeDetail } from './scope/ScopeDetail.jsx';
import { Sql2FetchXmlView } from './view/Sql2FetchXml.jsx';
import { CsharpWindow } from './view/Tsql2CsharpWindow.jsx';
import { ExternalBar } from './file/ExternalBar.jsx';
import { pluginRouteOf } from './plugins/plugin-act.js';
import { PluginView } from './plugins/plugin-host.jsx';
import { FileDrop } from './file/FileDrop.jsx';
import { language, t } from './i18n.js';

const Content = observer(function Content() {
  const { kind, id, sub, subId } = store.route;
  if (store.isBackendUp === false) {
    return (
      <Page title={t('The backend could not start')} lead={t('{name} runs a python backend (dmt serve) beside its window. In a browser, open this page with ?backend=http://127.0.0.1:{port}&token={token}.', { name: target.name, port: '{port}', token: '{token}' })}
        action={<ActionButton icon={<ReplayOutlined />} variant="contained" busyKey="start" onClick={() => store.run('start', store.start)}>{t('Try again')}</ActionButton>}>
        {store.backendError && <Typography component="pre" sx={{ mt: 3, p: 2, border: 1, borderColor: 'divider', borderRadius: 1.5, whiteSpace: 'pre-wrap', fontFamily: 'inherit', fontSize: 13.5 }}>{store.backendError}</Typography>}
      </Page>
    );
  }
  if (!store.isReady) return null;
  if (!store.workspace) return null;
  // a plugin a tool holds (doc/dmt_core_plugin.md#in-the-app): its panel, under {root of the tool}/plugin
  if (pluginRouteOf(store.path)) return <PluginView />;
  // another tool of the app has its pages under its own root (tool.js)
  if (store.tool === 'sql2fetchxml') return <Sql2FetchXmlView />;
  if (kind === 'check') return <CheckView />;
  // Migration check input (doc/chk_impl_input_ui.md): its pages under /check-input, in the input mode
  if (kind === 'check-input') return <CheckInputView />;
  if (kind === 'api') return id ? <ApiDetail id={id} /> : <ApiList />;
  if (kind === 'database' && id && sub === 'canvas' && subId) return <CanvasDetail database={id} id={subId} />;
  // what a database holds beside its canvases: its scopes
  if (kind === 'database' && id && sub === 'scope' && subId) return <ScopeDetail holder={id} id={subId} />;
  if (kind === 'database') return id ? <DatabaseDetail id={id} /> : <DatabaseList />;
  if (kind === 'connection') return id ? <ConnectionDetail id={id} /> : <ConnectionList />;
  if (kind === 'pool') return id ? <PoolDetail id={id} /> : <PoolList />;
  // the migration (doc/dmt_core.md): its plans (with their own tables and scopes), their executions, the
  // reports of executions here and read from files; diagrams explaining any resource
  if (kind === 'mig-plan' && id && sub === 'table') return subId ? <CheckPlanTableDetail id={id} table={subId} kind="mig-plan" /> : <CheckPlanTableList id={id} kind="mig-plan" />;
  if (kind === 'mig-plan' && id && sub === 'scope' && subId) return <ScopeDetail holder={id} id={subId} />;
  if (kind === 'mig-plan') return id ? <MigPlanDetail id={id} /> : <MigPlanList />;
  if (kind === 'mig-exec' && id && sub === 'report') return <MigReportDetail id={id} />;
  if (kind === 'mig-exec') return id ? <MigExecDetail id={id} /> : <MigExecList />;
  if (kind === 'mig-report') return <MigReportView id={id} sub={sub} />;
  if (kind === 'diagram') return id ? <DiagramDetail id={id} /> : <DiagramList />;
  // the landing page of a tool working on databases: its own graph on a canvas
  return <Overview tool={store.tool} />;
});

// the look of a notice by its tone (store.noticeSet): info, what was not done and why (a row dropped where it cannot go)
const NOTICE_SEVERITY = { error: 'error', info: 'info', success: 'success' };

// what an action said: an error stays until closed, a success goes by itself. An error has Details:
// where it came from, what was asked, what was answered (view/ErrorDetail.jsx)
const Notice = observer(function Notice() {
  const notice = store.notice;
  const action = notice?.errorId ? (
    <>
      <Button color="inherit" size="small" onClick={() => store.errorShow(notice.errorId)} sx={{ fontWeight: 600 }}>{t('Details')}</Button>
      <IconButton color="inherit" size="small" aria-label={t('Close')} onClick={store.noticeClear}><CloseOutlined fontSize="small" /></IconButton>
    </>
  ) : undefined;
  return (
    <Snackbar open={Boolean(notice)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} onClose={(event, reason) => { if (reason !== 'clickaway') store.noticeClear(); }}>
      {notice ? <Alert variant="filled" severity={NOTICE_SEVERITY[notice.tone] ?? 'success'} onClose={store.noticeClear} action={action} sx={{ maxWidth: 620, alignItems: 'center' }}>{notice.text}</Alert> : <span />}
    </Snackbar>
  );
});

// an error nothing caught (a failing render, a promise no action waited for) is noted as the errors
// of the actions are, so it is seen and its place in the app known; the loop warnings of
// ResizeObserver are not errors
function useUncaughtNoted() {
  useEffect(() => {
    const onError = (event) => {
      if (/ResizeObserver loop/.test(event.message || '')) return;
      store.errorNote(event.error ?? event.message, { phase: 'not caught' });
    };
    const onRejection = (event) => store.errorNote(event.reason, { phase: 'a promise no action waited for' });
    window.addEventListener('error', onError);
    window.addEventListener('unhandledrejection', onRejection);
    return () => { window.removeEventListener('error', onError); window.removeEventListener('unhandledrejection', onRejection); };
  }, []);
}

// the cover of index.html: what the start is doing, then gone
const Cover = observer(function Cover() {
  const { isReady, startStatus } = store;
  useEffect(() => {
    const status = document.getElementById('dmt-cover-status');
    if (status) status.textContent = startStatus;
  }, [startStatus]);
  useEffect(() => {
    const cover = document.getElementById('dmt-cover');
    if (!isReady) return undefined;
    // in the app the main window was not shown until now (the small window of the start was): it
    // is shown as the landing page, with no cover to fade
    if (window.dmtApp?.ready) {
      cover?.remove();
      requestAnimationFrame(() => window.dmtApp.ready());
      return undefined;
    }
    if (!cover) return undefined;
    cover.classList.add('is-done');
    const timer = setTimeout(() => cover.remove(), 300);
    return () => clearTimeout(timer);
  }, [isReady]);
  return null;
});

export const App = observer(function App() {
  useEffect(() => { store.start(); }, []);
  useUncaughtNoted();
  return (
    // drawn anew in another language: every text is read where it is drawn
    <Box key={language.code} sx={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>
      <Cover />
      <Header />
      {/* the modes at the left edge (an executable holding more than one), then the side panel and the page: the
          edge between those two is dragged while the panel stands beside the page */}
      <Box sx={{ flex: 1, minHeight: 0, display: 'flex' }}>
      <ModeRail />
      <PanelSplit direction="row" sizeOf="first" size={uiState.get('side.width')} sizeMin={SIDE_WIDTH_MIN} sizeMax={720} otherMin={420} sizeDefault={uiState.defaultOf('side.width')}
        isResizable={store.isSideShown && !store.isNarrow} onSizeChange={(width) => uiState.set('side.width', width)} label="Width of the side panel" sx={{ flex: 1, minWidth: 0 }}
        first={<Side />}
        second={(
          // the page, under the bar of the file it is of when its resource was opened as External
          // (file/ExternalBar.jsx): the page scrolls under the bar, which stays
          <Box component="main" sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', bgcolor: 'background.default' }}>
            <ExternalBar />
            <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}><Content /></Box>
          </Box>
        )} />
      </Box>
      <MessagePanel />
      <DialogHost />
      {/* a C# program shown in a window of its own, whatever page the main window shows */}
      <CsharpWindow />
      <Notice />
      {/* over any dialog, the one an error came from included */}
      <ErrorDetail />
      {/* one window changes the data folder at a time: the others are covered (doc/dmt_impl_config.md#several-windows-on-one-data-folder) */}
      <InstanceCover />
      {/* a file dragged over the window: what dropping it does (doc/dmt_impl_file.md#in-the-app) */}
      <FileDrop />
    </Box>
  );
});
