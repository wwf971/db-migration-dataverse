// The page of the window (doc/chk_impl_exec_tool.md#the-window): one line of head, and under it one of
// three faces: what a run is made of (the setup), a run worked action by action, an output folder examined.
// No side panel and no tree: what is done here is done in one place at a time.
import { Component, useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Snackbar from '@mui/material/Snackbar';
import Typography from '@mui/material/Typography';
import CreateNewFolderOutlined from '@mui/icons-material/CreateNewFolderOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import FolderSpecialOutlined from '@mui/icons-material/FolderSpecialOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import { ActionButton, ActionMenu } from '@wwf971/react-comp-misc/mui';
import { WindowButtons } from '@wwf971/react-comp-misc/mui/WindowButtons.jsx';
import { LanguageButton } from '@wwf971/react-comp-misc/mui/LanguageButton.jsx';
import { closeGuard, confirmAsk, folderPick, windowClose, windowMaximizeToggle, windowMaximizedWatch, windowMinimize, windowSystem } from './api.js';
import { LANGUAGE_LIST, language, t } from './i18n.js';
import { appStart, configOpen, examineClose, examineOpen, runClose, store } from './store.js';
import { SetupView } from './view/SetupView.jsx';
import { RunView } from './view/RunView.jsx';
import { PlanDialog } from './view/PlanDialog.jsx';
import { ExportDialog } from './view/ExportDialog.jsx';
import { SignInDialog } from './view/SignInDialog.jsx';
import { RowDialog } from './view/RowDialog.jsx';
import { ConnectionOptionDialog } from './view/ConnectionOptionDialog.jsx';
import { ConnectionNewDialog } from './view/ConnectionNewDialog.jsx';
import { ConnectionCopyDialog, ConnectionDeleteDialog, ConnectionRenameDialog } from './view/ConnectionFileDialog.jsx';
import { FolderGuideDialog, FolderMadeDialog } from './view/FolderGuideDialog.jsx';
import { DemoBanner } from './view/Demo.jsx';
import { ConfigBanner } from './view/Config.jsx';
import { demoMenuItemList, demoRefresh } from './demo.js';

export const HEAD_HEIGHT = 44;

// the icon of the tool, as its executable has it (db-migration/app/icon/migration-check-exec)
const AppIcon = () => (
  <svg viewBox="0 0 256 256" width="22" height="22" aria-hidden="true">
    <rect x="14" y="14" width="228" height="228" rx="54" fill="#171717" />
    <g fill="none" stroke="#fafafa" strokeWidth="10" strokeLinejoin="round">
      <path d="M44 136v44c0 8.3 16.1 15 36 15s36-6.700 36-15v-44" />
      <ellipse cx="80" cy="136" rx="36" ry="15" />
    </g>
    <path d="M140 140v40c0 8.300 16.100 15 36 15s36-6.700 36-15v-40c0 8.300-16.100 15-36 15s-36-6.700-36-15z" fill="#fafafa" />
    <ellipse cx="176" cy="136" rx="36" ry="15" fill="#fafafa" stroke="#171717" strokeWidth="6" />
    <path d="M106 42v62l52-31z" fill="#4c8dff" stroke="#4c8dff" strokeWidth="12" strokeLinejoin="round" />
  </svg>
);

async function examineAsk() {
  const path = await folderPick({ title: t('The output folder of a run') });
  if (path) await examineOpen(path);
}

// another folder of the tool worked in from now on (its config.yaml), as if the tool had been started there
async function folderOpenAsk() {
  const path = await folderPick({ title: t('A folder of the tool (holding its config.yaml)') });
  if (path) await configOpen(path);
}

// the menu of the head, in the setup: what is offered beside the one thing the setup is for (a folder
// prepared or worked in, an output folder examined, the demonstration), quiet on purpose; the demonstration
// gives its own entries
const HeadMenu = observer(function HeadMenu() {
  // what the demonstration left in the temporary folder, asked again each time the setup is shown
  useEffect(() => { if (store.mode === 'setup') demoRefresh(); }, [store.mode]);
  if (store.mode !== 'setup') return null;
  const itemList = [
    { id: 'folder-guide', label: 'Prepare a folder for the tool…', icon: <CreateNewFolderOutlined fontSize="small" />, run: () => store.dialogOpen('folder-guide') },
    { id: 'folder-open', label: 'Work in another folder of the tool…', icon: <FolderSpecialOutlined fontSize="small" />, run: folderOpenAsk },
    { id: 'examine', label: 'Examine an output folder…', icon: <FolderOpenOutlined fontSize="small" />, run: examineAsk },
    ...demoMenuItemList(),
  ];
  return <ActionMenu label="More" icon={<MoreHoriz fontSize="small" />} itemList={itemList} onChoose={(item) => item.run()} />;
});

// whether the window fills the screen now (the middle button of the window restores it then)
function useMaximized() {
  const [isMaximized, setIsMaximized] = useState(false);
  useEffect(() => {
    if (windowSystem !== 'win') return undefined;
    let stop = () => {};
    let isLive = true;
    windowMaximizedWatch((now) => { if (isLive) setIsMaximized(now); }).then((unlisten) => { if (isLive) stop = unlisten; else unlisten(); });
    return () => { isLive = false; stop(); };
  }, []);
  return isMaximized;
}

// The one line at the top of the window: the window has no title bar of the system, so this line is it.
// It drags the window (data-tauri-drag-region "deep": anywhere on it but its buttons; a double click
// maximizes), and leaves the room of the window's buttons: the page's own at its right end on Windows,
// the system's over its left end on macOS (src-tauri/src/main.rs window_make)
const Head = observer(function Head() {
  const face = store.mode === 'examine' ? t('An output folder examined') : store.mode === 'run' ? t('Run') : t('Setup');
  const isMaximized = useMaximized();
  return (
    <Box component="header" data-tauri-drag-region="deep"
      sx={{ flex: 'none', height: HEAD_HEIGHT, pl: windowSystem === 'mac' ? '80px' : 2, pr: windowSystem === 'win' ? 0 : 2, display: 'flex', alignItems: 'center', gap: 1.25, borderBottom: 1, borderColor: 'divider', bgcolor: 'background.paper', userSelect: 'none' }}>
      <Box sx={{ flex: 'none', display: 'flex' }}><AppIcon /></Box>
      {/* the title gives way first in a narrow window: cut with an ellipsis, never pushing the buttons out */}
      <Typography component="h1" noWrap title={t('Migration check execution')} sx={{ fontSize: 14.5, fontWeight: 600, minWidth: 0, flexShrink: 1 }}>{t('Migration check execution')}</Typography>
      <Typography color="text.secondary" noWrap sx={{ fontSize: 13, minWidth: 0, flexShrink: 2 }}>{face}</Typography>
      <Box sx={{ flex: 1 }} />
      {store.mode === 'run' && (
        <ActionButton variant="text" isCompact busyKey="run-close" disabled={store.isGoing} disabledWhy={t('An action is going: stop it first, or let it end.')} onClick={runClose} sx={{ color: 'text.secondary' }}>
          Close the run
        </ActionButton>
      )}
      {store.mode === 'examine' && <ActionButton variant="text" isCompact onClick={examineClose} sx={{ color: 'text.secondary' }}>Close the folder</ActionButton>}
      <HeadMenu />
      <LanguageButton languageList={LANGUAGE_LIST.map((one) => ({ code: one.id, label: one.label, short: one.short }))} code={language.id} onChoose={(code) => { language.id = code; }} sx={{ ml: 0.25 }} />
      {windowSystem === 'win' && (
        <Box sx={{ alignSelf: 'stretch', display: 'flex', ml: 0.75 }}>
          <WindowButtons height={HEAD_HEIGHT - 1} isMaximized={isMaximized} onMinimize={windowMinimize} onMaximizeToggle={windowMaximizeToggle} onClose={windowClose} />
        </Box>
      )}
    </Box>
  );
});

const Notice = observer(function Notice() {
  const notice = store.notice;
  return (
    <Snackbar key={notice?.key} open={Boolean(notice)} onClose={(event, reason) => { if (reason !== 'clickaway') store.noticeSet(null); }}
      autoHideDuration={notice?.tone === 'error' ? null : 6000} anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
      {notice ? (
        <Alert severity={notice.tone === 'error' ? 'error' : notice.tone === 'warning' ? 'warning' : 'success'} variant="filled" onClose={() => store.noticeSet(null)}
          sx={{ maxWidth: 720, alignItems: 'center', '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}>
          {notice.text}
        </Alert>
      ) : undefined}
    </Snackbar>
  );
});

const Dialogs = observer(function Dialogs() {
  const dialog = store.dialog;
  if (!dialog) return null;
  if (dialog.kind === 'plan') return <PlanDialog {...dialog.param} />;
  if (dialog.kind === 'export') return <ExportDialog {...dialog.param} />;
  if (dialog.kind === 'signin') return <SignInDialog {...dialog.param} />;
  if (dialog.kind === 'row') return <RowDialog {...dialog.param} />;
  if (dialog.kind === 'connection-option') return <ConnectionOptionDialog {...dialog.param} />;
  if (dialog.kind === 'connection-new') return <ConnectionNewDialog {...dialog.param} />;
  if (dialog.kind === 'connection-rename') return <ConnectionRenameDialog {...dialog.param} />;
  if (dialog.kind === 'connection-copy') return <ConnectionCopyDialog {...dialog.param} />;
  if (dialog.kind === 'connection-delete') return <ConnectionDeleteDialog {...dialog.param} />;
  if (dialog.kind === 'folder-guide') return <FolderGuideDialog {...dialog.param} />;
  if (dialog.kind === 'folder-made') return <FolderMadeDialog {...dialog.param} />;
  return null;
});

// What the page could not draw is said in its place, never a blank window: the run in the core goes on
// whatever the page does, and the page drawn again shows it
class DrawGuard extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <Box sx={{ p: 3, display: 'flex', flexDirection: 'column', gap: 1.5, alignItems: 'flex-start' }}>
        <Alert severity="error" sx={{ alignSelf: 'stretch', '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}>
          <Box sx={{ fontWeight: 600 }}>{t('The page could not draw this. Nothing of the run is lost: what is written is in its output folder, and an action going goes on.')}</Box>
          {String(this.state.error?.message ?? this.state.error)}
        </Alert>
        <ActionButton variant="contained" onClick={() => { store.dialog = null; store.shownOrder = null; this.setState({ error: null }); }}>Draw the page again</ActionButton>
      </Box>
    );
  }
}

export const App = observer(function App() {
  useEffect(() => {
    appStart();
    // the window closed while an action goes: its batches going would be cut off (they are done again by the next run)
    closeGuard(async () => {
      if (!store.isGoing) return true;
      return confirmAsk(t('An action is going. Closed now, the batches going are cut off and done again the next time; what is done is kept. Close the window?'),
        { title: t('Migration check execution'), okLabel: t('Close the window'), cancelLabel: t('Stay') });
    });
  }, []);
  // the language of the page, for whoever reads it aloud
  useEffect(() => { document.documentElement.lang = language.id; }, [language.id]);
  return (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column', fontVariantNumeric: 'tabular-nums' }}>
      <Head />
      {/* the folder the tool works in (a config file found at launch), or what is wrong with its config file */}
      <DrawGuard><ConfigBanner /></DrawGuard>
      <DrawGuard><DemoBanner /></DrawGuard>
      <Box component="main" sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
        <DrawGuard>{store.mode === 'setup' ? <SetupView /> : <RunView />}</DrawGuard>
      </Box>
      <DrawGuard><Dialogs /></DrawGuard>
      <Notice />
    </Box>
  );
});
