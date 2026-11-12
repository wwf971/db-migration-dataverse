// The app (doc/dmt_impl_ui.md): the header line, which is the title bar of the window and holds
// the path and the controls; the side panel, drawing what is around the resource shown; the page
// of that resource. The cover of the start
// (index.html) stays until the first page is ready.
import { observer } from 'mobx-react-lite';
import { useEffect } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Snackbar from '@mui/material/Snackbar';
import Typography from '@mui/material/Typography';
import ReplayOutlined from '@mui/icons-material/ReplayOutlined';
import { ActionButton, Page } from './components/index.jsx';
import { store } from './store.js';
import { ApiDetail, ApiList } from './view/Api.jsx';
import { CanvasDetail } from './view/Canvas.jsx';
import { ConnectionDetail, ConnectionList } from './view/Connection.jsx';
import { DatabaseDetail, DatabaseList } from './view/Database.jsx';
import { DialogHost } from './view/Dialog.jsx';
import { ExecutionDetail, ExecutionList, VerificationDetail } from './view/Execution.jsx';
import { Overview } from './view/Overview.jsx';
import { Header } from './view/Header.jsx';
import { MessagePanel } from './view/Message.jsx';
import { PlanDetail, PlanList } from './view/Plan.jsx';
import { PoolDetail, PoolList } from './view/Pool.jsx';
import { SchemaView } from './view/Schema.jsx';
import { Side } from './view/Side.jsx';
import { language, t } from './i18n.js';

const Content = observer(function Content() {
  const { kind, id, sub, subId } = store.route;
  if (store.isBackendUp === false) {
    return (
      <Page title={t('The backend could not start')} lead={t('DB Migration Tool runs a python backend (dmt serve) beside its window. In a browser, open this page with ?backend=http://127.0.0.1:{port}&token={token}.')}
        action={<ActionButton icon={<ReplayOutlined />} variant="contained" busyKey="start" onClick={() => store.run('start', store.start)}>{t('Try again')}</ActionButton>}>
        {store.backendError && <Typography component="pre" sx={{ mt: 3, p: 2, border: 1, borderColor: 'divider', borderRadius: 1.5, whiteSpace: 'pre-wrap', fontFamily: 'inherit', fontSize: 13.5 }}>{store.backendError}</Typography>}
      </Page>
    );
  }
  if (!store.isReady) return null;
  if (!store.workspace) return null;
  if (kind === 'api') return id ? <ApiDetail id={id} /> : <ApiList />;
  if (kind === 'database' && id && sub === 'canvas' && subId) return <CanvasDetail database={id} id={subId} />;
  if (kind === 'database') return id ? <DatabaseDetail id={id} /> : <DatabaseList />;
  if (kind === 'connection') return id ? <ConnectionDetail id={id} /> : <ConnectionList />;
  if (kind === 'pool') return id ? <PoolDetail id={id} /> : <PoolList />;
  if (kind === 'schema') return <SchemaView />;
  if (kind === 'plan') return id ? <PlanDetail id={id} /> : <PlanList />;
  if (kind === 'execution' && id && sub === 'plan') return <PlanDetail executionId={id} />;
  if (kind === 'execution' && id && sub === 'verification' && subId) return <VerificationDetail executionId={id} id={subId} />;
  if (kind === 'execution') return id ? <ExecutionDetail id={id} /> : <ExecutionList />;
  return <Overview />;
});

// what an action said: an error stays until closed, a success goes by itself
const Notice = observer(function Notice() {
  const notice = store.notice;
  return (
    <Snackbar open={Boolean(notice)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} onClose={(event, reason) => { if (reason !== 'clickaway') store.noticeClear(); }}>
      {notice ? <Alert variant="filled" severity={notice.tone === 'error' ? 'error' : 'success'} onClose={store.noticeClear} sx={{ maxWidth: 560 }}>{notice.text}</Alert> : <span />}
    </Snackbar>
  );
});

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
  return (
    // drawn anew in another language: every text is read where it is drawn
    <Box key={language.code} sx={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>
      <Cover />
      <Header />
      <Box sx={{ flex: 1, minHeight: 0, display: 'flex', position: 'relative' }}>
        <Side />
        <Box component="main" sx={{ flex: 1, minWidth: 0, overflowY: 'auto', bgcolor: 'background.default' }}><Content /></Box>
      </Box>
      <MessagePanel />
      <DialogHost />
      <Notice />
    </Box>
  );
});
