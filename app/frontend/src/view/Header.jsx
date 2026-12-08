// The header line (doc/dmt_impl_ui.md#the-header-line): the title bar of the window, drawn by the
// page, holding the controls of the app instead of a title. The window is dragged by it; the
// buttons of the window are the system's, over its right end (Windows) or its left end (macOS).
//
//   left     the icon of the app, the switch between its tools (when it holds several), the side
//            panel shown or hidden, back, forward, up
//   middle   the path (doc/dmt_impl_ui.md#the-path-system): where the reader is among the
//            resources, one button per segment; the chevron before a segment lists what stands
//            beside it, the one after the last what stands below
//   right    something new of a kind, everything read again, the messages, the menu of the app,
//            the backend, and, nearest the buttons of the window, the language
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Divider from '@mui/material/Divider';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ArrowBack from '@mui/icons-material/ArrowBack';
import ArrowForward from '@mui/icons-material/ArrowForward';
import ArrowUpward from '@mui/icons-material/ArrowUpward';
import ChevronRight from '@mui/icons-material/ChevronRight';
import FolderOutlined from '@mui/icons-material/FolderOutlined';
import AspectRatioOutlined from '@mui/icons-material/AspectRatioOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import CheckOutlined from '@mui/icons-material/CheckOutlined';
import ExpandMore from '@mui/icons-material/ExpandMore';
import ForumOutlined from '@mui/icons-material/ForumOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import Popover from '@mui/material/Popover';
import TranslateOutlined from '@mui/icons-material/TranslateOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import SchoolOutlined from '@mui/icons-material/SchoolOutlined';
import FileOpenOutlined from '@mui/icons-material/FileOpenOutlined';
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import Inventory2Outlined from '@mui/icons-material/Inventory2Outlined';
import ViewSidebarOutlined from '@mui/icons-material/ViewSidebarOutlined';
import { CARD_ICON_BY_NAME } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CompactCard.jsx';
import { ResourceIcon } from '@wwf971/react-comp-misc/mui';
import { LANGUAGE_LIST, language, t } from '../i18n.js';
import { KIND } from '../resource.js';
import { sqlStore } from '../sql2fetchxml-store.js';
import { store } from '../store.js';
import { target, targetIconUrl } from '../target.js';
import { MODE, TOOL } from '../tool.js';
import { checkPlanNew } from './check-act.js';
import { inputPackImportPick, inputResourceNew } from './check-input-act.js';

// the height, the drag regions and the room of the window's buttons: view/window-chrome.js
import { DRAG, HEADER_HEIGHT, NO_DRAG, PAD_LEFT, PAD_RIGHT } from './window-chrome.js';
import { SteadyText } from '@wwf971/react-comp-misc/mui/SteadyText.jsx';
import { isApp } from '../api.js';
import { exportOfPath, fileImportPick, fileKindList, fileKindLoad, fileOpenPick, kindOfPath } from '../file/file-act.js';

export { HEADER_HEIGHT };

function HeaderButton({ title, disabled, onClick, isOn, children }) {
  return (
    <Tooltip title={t(title)} disableInteractive>
      <Box component="span" sx={{ display: 'inline-flex', ...NO_DRAG }}>
        <ButtonBase disabled={disabled} onClick={onClick} aria-label={t(title)} aria-pressed={isOn}
          sx={{ width: 28, height: 26, borderRadius: 1, color: isOn === false ? 'text.disabled' : 'text.secondary', '&:hover': { bgcolor: 'action.hover', color: 'text.primary' }, '&.Mui-disabled': { color: 'text.disabled', opacity: 0.55 } }}>
          {children}
        </ButtonBase>
      </Box>
    </Tooltip>
  );
}

// the chevron of a place of the path: a gap when there is nothing to list, else a menu
function PathMenu({ nodeList, current, title, isCounted }) {
  const [anchor, setAnchor] = useState(null);
  if (nodeList.length === 0 || (nodeList.length === 1 && nodeList[0].path === current)) return <ChevronRight sx={{ fontSize: 15, color: 'text.disabled', mx: 0.125, flex: 'none' }} />;
  return (
    <>
      <Tooltip title={t(title)} disableInteractive>
        <ButtonBase onClick={(event) => setAnchor(event.currentTarget)} sx={{ flex: 'none', borderRadius: 1, px: 0.125, height: 22, color: 'text.secondary', '&:hover': { bgcolor: 'action.hover', color: 'text.primary' } }}>
          <ChevronRight sx={{ fontSize: 15 }} />
          {isCounted ? <Typography component="span" sx={{ fontSize: 11, pr: 0.5, fontVariantNumeric: 'tabular-nums' }}>{nodeList.length}</Typography> : null}
        </ButtonBase>
      </Tooltip>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)} slotProps={{ paper: { sx: { maxHeight: 420, minWidth: 220 } } }}>
        {nodeList.map((node) => (
          <MenuItem key={node.path} dense selected={node.path === current} onClick={() => { setAnchor(null); store.go(node.path); }}>
            <ListItemIcon><ResourceIcon kind={node.kind} status={node.status} size={22} /></ListItemIcon>
            <ListItemText primary={t(node.label)} secondary={t(node.text) || undefined} slotProps={{ primary: { noWrap: true, sx: { fontSize: 13 } }, secondary: { noWrap: true, sx: { fontSize: 11.5 } } }} />
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}

const HeaderPath = observer(function HeaderPath() {
  // the graph of the tool shown: a database stands under the landing page of the tool it is looked at in
  const graph = store.graphTool;
  const chain = graph.chainOf(store.path);
  const current = chain[chain.length - 1];
  return (
    <Box component="nav" aria-label={t('Path')} sx={{ ...NO_DRAG, display: 'flex', alignItems: 'center', minWidth: 0, maxWidth: '100%', height: 28, px: 0.5, borderRadius: 1.5, border: 1, borderColor: 'divider', bgcolor: 'background.default' }}>
      {/* a path the graph does not know (a resource just made, or gone): as it is */}
      {chain.length === 0 && <Typography noWrap sx={{ fontSize: 13, px: 0.75 }} color="text.secondary">{store.workspace ? store.path : target.name}</Typography>}
      {chain.map((node, index) => (
        <Box key={node.path} sx={{ display: 'flex', alignItems: 'center', minWidth: index === chain.length - 1 ? 'auto' : 0, flexShrink: index === chain.length - 1 ? 0 : 1 }}>
          {index > 0 && <PathMenu nodeList={graph.childListOf(node.parent)} current={node.path} title={t('What stands beside it')} />}
          <ButtonBase onClick={() => store.go(node.path)}
            sx={{ borderRadius: 1, px: 0.75, height: 22, minWidth: 0, gap: 0.75, fontSize: 13, color: node === current ? 'text.primary' : 'text.secondary', '&:hover': { bgcolor: 'action.hover', color: 'text.primary' } }}>
            {index === 0 && <ResourceIcon kind={node.kind} size={16} />}
            {/* the place shown in bold, as wide as when it is not: going up or down the path moves no segment */}
            <SteadyText isBold={node === current}>{t(node.label)}</SteadyText>
          </ButtonBase>
        </Box>
      ))}
      {current && <PathMenu nodeList={graph.childListOf(current.path)} title={t('What stands below it')} isCounted />}
    </Box>
  );
});

// something new of a kind: the forms a level below the pages (view/Dialog.jsx)
const NEW_LIST_BY_TOOL = {
  migration: [['connection', 'Connection', 'connection-create'], ['database', 'Database', 'database-create'], ['pool', 'Connection pool', 'pool-create'], ['canvas', 'Canvas of a database', 'canvas-create'],
    ['mig-plan', 'Migration plan, of two databases', 'mig-plan-create'], ['mig-exec', 'Migration execution of a plan', 'mig-exec-create'],
    ['diagram', 'Diagram, held or imported', 'diagram-create']],
  // the migration check: what it stands on, as the migration makes it; a migration check plan made at once, or from a migration plan
  check: [['connection', 'Connection', 'connection-create'], ['database', 'Database', 'database-create'], ['pool', 'Connection pool', 'pool-create'], ['canvas', 'Canvas of a database', 'canvas-create'],
    ['check-plan', 'Migration check plan', () => checkPlanNew()], ['check-plan', 'Migration check plan, from a migration plan', 'check-plan-from-mig-plan']],
  // Migration check input: each made at once and shown on its page; then what tables are found through
  'check-input': [['input-plan', 'Migration check plan', () => inputResourceNew('plan')], ['input-action', 'Check action', () => inputResourceNew('action')],
    ['input-scope', 'Scope', () => store.dialogOpen('check-input-scope-new')], ['input-choice-map', 'Option set mapping', () => inputResourceNew('choice-map')],
    ['connection', 'Connection', 'connection-create'], ['database', 'Database', 'database-create']],
  // made at once, with no form: each is shown on its page
  'sql2fetchxml': [['tsql-text', 'T-SQL text', () => sqlStore.tsqlNew()], ['sql-query', 'FetchXML query', () => sqlStore.queryNew('fetchxml')], ['tsql2csharp', 'C# program from T-SQL', () => sqlStore.queryNew('csharp')],
    ['tsql2javascript', 'JavaScript program from T-SQL', () => sqlStore.queryNew('javascript')], ['sql-group', 'Group of queries', () => sqlStore.groupNew()]],
};

// The modes of the app, when the executable holds tools of both (doc/dmt_impl_ui.md#modes): a state, so both are
// said and the one the app is in is marked; choosing the other reads its workspace and shows its tools
const HeaderMode = observer(function HeaderMode() {
  if (store.modeList.length < 2) return null;
  return (
    <Box role="radiogroup" aria-label={t('Mode')} sx={{ ...NO_DRAG, display: 'flex', alignItems: 'center', height: 26, p: '2px', mr: 0.75, borderRadius: 1.5, border: 1, borderColor: 'divider', bgcolor: 'background.default' }}>
      <Typography component="span" sx={{ display: { xs: 'none', lg: 'inline' }, px: 0.75, fontSize: 11.5, color: 'text.secondary' }}>{t('Mode')}</Typography>
      {store.modeList.map((id) => {
        const isOn = store.mode === id;
        return (
          <Tooltip key={id} title={t(MODE[id].what)} disableInteractive>
            <ButtonBase role="radio" aria-checked={isOn} aria-label={t('{mode} mode', { mode: t(MODE[id].label) })} disabled={Boolean(store.busy.mode)} onClick={() => store.modeGo(id)}
              sx={{ px: 1, height: '100%', borderRadius: 1, fontSize: 12.5, whiteSpace: 'nowrap', color: isOn ? 'text.primary' : 'text.secondary', bgcolor: isOn ? 'action.selected' : 'transparent', '&:hover': { color: 'text.primary', bgcolor: isOn ? 'action.selected' : 'action.hover' } }}>
              <SteadyText isBold={isOn} sx={{ justifyItems: 'center' }}>{t(MODE[id].label)}</SteadyText>
            </ButtonBase>
          </Tooltip>
        );
      })}
    </Box>
  );
});

// the tools of the app, when it holds several: one is shown at a time, each where the reader left it
const HeaderTool = observer(function HeaderTool() {
  if (store.toolList.length < 2) return null;
  return (
    <Box role="tablist" aria-label={t('Tool')} sx={{ ...NO_DRAG, display: 'flex', height: 26, p: '2px', mr: 0.75, borderRadius: 1.5, border: 1, borderColor: 'divider', bgcolor: 'background.default' }}>
      {store.toolList.map((id) => {
        const tool = TOOL[id];
        const Icon = CARD_ICON_BY_NAME[tool.icon];
        const isOn = store.tool === id;
        return (
          <Tooltip key={id} title={t(tool.what)} disableInteractive>
            <ButtonBase role="tab" aria-selected={isOn} aria-label={t(tool.label)} onClick={() => store.toolGo(id)}
              sx={{ px: 1, gap: 0.625, borderRadius: 1, fontSize: 12.5, whiteSpace: 'nowrap', color: isOn ? 'text.primary' : 'text.secondary', bgcolor: isOn ? 'action.selected' : 'transparent', '&:hover': { color: 'text.primary', bgcolor: isOn ? 'action.selected' : 'action.hover' } }}>
              <Icon size={13} aria-hidden="true" />
              {/* as wide as its label in bold, chosen or not: choosing a tool moves nothing after it (the path) */}
              <SteadyText isBold={isOn} sx={{ display: { xs: 'none', md: 'inline-grid' }, justifyItems: 'center' }}>{t(tool.label)}</SteadyText>
            </ButtonBase>
          </Tooltip>
        );
      })}
    </Box>
  );
});

// the entries of the menu writing and reading resource files (doc/dmt_impl_file.md#in-the-app): a file
// opened as External, a file imported, the resource shown exported. One that cannot be used says why
function FileMenuItem({ icon, label, why, onClick }) {
  return (
    <MenuItem dense disabled={Boolean(why)} onClick={onClick} sx={{ '&.Mui-disabled': { opacity: 1 } }}>
      <ListItemIcon sx={{ opacity: why ? 0.5 : 1 }}>{icon}</ListItemIcon>
      <ListItemText primary={label} secondary={why || undefined}
        slotProps={{ primary: { sx: { opacity: why ? 0.6 : 1 } }, secondary: { sx: { fontSize: 11.5, whiteSpace: 'normal' } } }} />
    </MenuItem>
  );
}

const HeaderMenus = observer(function HeaderMenus() {
  const [newAnchor, setNewAnchor] = useState(null);
  const [moreAnchor, setMoreAnchor] = useState(null);
  const { workspace, backend } = store;
  useEffect(() => { if (store.isBackendUp) fileKindLoad(); }, [store.isBackendUp]);
  // the resource the page shown is of, when its kind is written as a file
  const shownKind = moreAnchor ? kindOfPath(store.path, fileKindList.list) : null;
  const shownPath = shownKind ? shownKind.path ?? `${shownKind.pathPrefix}${shownKind.key}` : '';
  const shownName = shownKind ? t(store.graph.get(shownPath)?.label ?? shownKind.key) : '';
  // a page whose resource is no file of its own may still write one (a check execution: a report of it)
  const otherExport = moreAnchor && !shownKind ? exportOfPath(store.path) : null;
  return (
    <>
      <HeaderButton title={t('New…')} disabled={!workspace} onClick={(event) => setNewAnchor(event.currentTarget)}><AddOutlined sx={{ fontSize: 18 }} /></HeaderButton>
      <HeaderButton title={t('Read everything again')} disabled={!workspace} onClick={() => store.run('refresh', store.refresh)}><RefreshOutlined sx={{ fontSize: 17 }} /></HeaderButton>
      {/* the messages of the workspace, in either tool: what was asked of a resource of the migration, what a failed conversion left */}
      <HeaderButton title={t('Messages: what was asked, and what came of it')} disabled={!workspace} onClick={() => store.messagePanelOpen(store.path, store.path === store.root)}>
        <Box sx={{ position: 'relative', display: 'flex' }}>
          <ForumOutlined sx={{ fontSize: 17 }} />
          {store.messageErrorCount > 0 && <Box sx={{ position: 'absolute', right: -3, top: -2, width: 7, height: 7, borderRadius: '50%', bgcolor: 'error.main' }} />}
        </Box>
      </HeaderButton>
      {/* the tutorial: a doc page outside the tool, shown in a dialog (doc/dmt_impl_tutorial.md) */}
      <HeaderButton title={t('Tutorial')} onClick={() => store.dialogOpen('tutorial')}><SchoolOutlined sx={{ fontSize: 18 }} /></HeaderButton>
      <HeaderButton title={t('More')} onClick={(event) => setMoreAnchor(event.currentTarget)}><MoreHoriz sx={{ fontSize: 18 }} /></HeaderButton>
      <Tooltip title={store.isBackendUp ? t('The backend runs: dmt {version}, {python}', { version: backend?.version ?? '', python: backend?.python ?? '' }) : store.isBackendUp === false ? t('The backend is down') : t('The backend is starting')} disableInteractive>
        <Box sx={{ ...NO_DRAG, width: 20, height: 26, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Box sx={{ width: 7, height: 7, borderRadius: '50%', bgcolor: store.isBackendUp ? 'success.main' : store.isBackendUp === false ? 'error.main' : 'text.disabled' }} />
        </Box>
      </Tooltip>
      <Menu anchorEl={newAnchor} open={Boolean(newAnchor)} onClose={() => setNewAnchor(null)} onClick={() => setNewAnchor(null)}>
        {NEW_LIST_BY_TOOL[store.tool].map(([kind, label, dialog]) => (
          <MenuItem key={label} dense onClick={() => (typeof dialog === 'function' ? dialog() : store.dialogOpen(dialog))}><ListItemIcon><ResourceIcon kind={kind} size={22} /></ListItemIcon>{t(label)}</MenuItem>
        ))}
      </Menu>
      <Menu anchorEl={moreAnchor} open={Boolean(moreAnchor)} onClose={() => setMoreAnchor(null)} onClick={() => setMoreAnchor(null)} slotProps={{ paper: { sx: { maxWidth: 420 } } }}>
        {/* where the resources are kept: the workspace and its data folders (the example, your data), a
            section of the settings, as the example data is (doc/dmt_impl_ui.md#the-settings) */}
        {workspace && (
          <MenuItem dense onClick={() => store.dialogOpen('app-config', { section: 'data' })}>
            <ListItemIcon><FolderOutlined sx={{ fontSize: 18 }} /></ListItemIcon>
            <ListItemText primary={t('Data folders…')} secondary={workspace.root} slotProps={{ secondary: { sx: { fontSize: 11.5, wordBreak: 'break-all', whiteSpace: 'normal' } } }} />
          </MenuItem>
        )}
        {workspace && <MenuItem dense onClick={() => store.dialogOpen('app-config', { section: 'example' })}><ListItemIcon><ScienceOutlined sx={{ fontSize: 18 }} /></ListItemIcon>{t('Example data…')}</MenuItem>}
        {/* resource files: a file is opened where it is (External), imported as a copy, or written (doc/dmt_impl_file.md) */}
        {workspace && <Divider />}
        {workspace && <FileMenuItem icon={<FileOpenOutlined sx={{ fontSize: 18 }} />} label={t('Open a file as External…')} onClick={fileOpenPick}
          why={isApp() ? '' : t('A browser gives no path of a file: import it instead, or drop it on the window')} />}
        {workspace && <FileMenuItem icon={<FileUploadOutlined sx={{ fontSize: 18 }} />} label={t('Import a file…')} onClick={fileImportPick} />}
        {/* a pack of Migration check input: taken into its workspace here; read by the migration check from its own pages */}
        {workspace && store.tool === 'check-input' && <FileMenuItem icon={<Inventory2Outlined sx={{ fontSize: 18 }} />} label={t('Import a pack…')} onClick={() => inputPackImportPick()} />}
        {workspace && store.tool === 'check-input' && <FileMenuItem icon={<Inventory2Outlined sx={{ fontSize: 18 }} />} label={t('Export a pack…')} onClick={() => store.dialogOpen('check-input-pack-export')} />}
        {/* everything the input tool holds, managed in one panel: made, named, put in order, removed, put into a pack */}
        {workspace && store.tool === 'check-input' && <FileMenuItem icon={<TuneOutlined sx={{ fontSize: 18 }} />} label={t('Manage resources…')} onClick={() => store.dialogOpen('check-input-manage')} />}
        {workspace && <FileMenuItem icon={<SaveAltOutlined sx={{ fontSize: 18 }} />} label={shownKind ? t('Export {name}…', { name: shownName }) : otherExport ? otherExport.label : t('Export…')}
          why={shownKind || otherExport ? '' : t('Shown on the page of a resource kept as a file (a database, a connection, a pool, a migration plan, a migration check plan, a diagram, a report), or of an execution: a report of it')}
          onClick={() => (shownKind ? store.dialogOpen('file-export', { resourceKey: shownKind.key, name: shownName, container: shownKind.container, path: shownPath }) : otherExport.onClick())} />}
        <Divider />
        <MenuItem dense onClick={() => store.dialogOpen('app-config')}><ListItemIcon><TuneOutlined sx={{ fontSize: 18 }} /></ListItemIcon>{t('Settings…')}</MenuItem>
        {/* the shape the app was left in, and its stale entries (doc/dmt_impl_config.md#remembered-state) */}
        <MenuItem dense onClick={() => store.dialogOpen('ui-state')}><ListItemIcon><AspectRatioOutlined sx={{ fontSize: 18 }} /></ListItemIcon>{t('Remembered layout…')}</MenuItem>
      </Menu>
    </>
  );
});

// the language of the app: a button naming it, and the list of them under it
const HeaderLanguage = observer(function HeaderLanguage() {
  const [anchor, setAnchor] = useState(null);
  const current = LANGUAGE_LIST.find((one) => one.code === language.code) ?? LANGUAGE_LIST[0];
  return (
    <>
      <Tooltip title={t('Language')} disableInteractive>
        <ButtonBase onClick={(event) => setAnchor(event.currentTarget)} aria-haspopup="listbox" aria-expanded={Boolean(anchor)}
          sx={{ ...NO_DRAG, height: 26, pl: 0.75, pr: 0.25, ml: 0.5, gap: 0.5, borderRadius: 1, border: 1, borderColor: 'divider', color: 'text.secondary', fontSize: 12, fontWeight: 500, '&:hover': { bgcolor: 'action.hover', color: 'text.primary' } }}>
          <TranslateOutlined sx={{ fontSize: 14 }} />
          {current.short}
          <ExpandMore sx={{ fontSize: 15, transform: anchor ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }} />
        </ButtonBase>
      </Tooltip>
      <Popover open={Boolean(anchor)} anchorEl={anchor} onClose={() => setAnchor(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { mt: 0.75, p: 0.5, minWidth: 168, border: 1, borderColor: 'divider', boxShadow: '0 8px 24px rgba(0, 0, 0, 0.12)' } } }}>
        <Box role="listbox" aria-label={t('Language')}>
          {LANGUAGE_LIST.map((one) => (
            <ButtonBase key={one.code} role="option" aria-selected={one.code === language.code} onClick={() => { setAnchor(null); language.set(one.code); }}
              sx={{ width: '100%', justifyContent: 'flex-start', gap: 1, px: 1, py: 0.75, borderRadius: 1, fontSize: 13, '&:hover': { bgcolor: 'action.hover' } }}>
              <Box sx={{ width: 16, display: 'flex' }}>{one.code === language.code && <CheckOutlined sx={{ fontSize: 15 }} />}</Box>
              <SteadyText isBold={one.code === language.code}>{one.label}</SteadyText>
            </ButtonBase>
          ))}
        </Box>
      </Popover>
    </>
  );
});

export const Header = observer(function Header() {
  return (
    // the path starts right after the controls of the left, never centered: its root segment stands at
    // one place whatever the path, and a longer path grows to the right (doc/dmt_impl_ui.md#the-header-line)
    <Box component="header" sx={(t) => ({ ...DRAG, flex: 'none', height: HEADER_HEIGHT, display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr) max-content', alignItems: 'center', columnGap: 1.5, pl: PAD_LEFT, pr: PAD_RIGHT,
      borderBottom: 1, borderColor: 'divider', bgcolor: '#ebebeb', userSelect: 'none', ...t.applyStyles('dark', { bgcolor: '#0d0d0d' }) })}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25 }}>
        <Tooltip title={t(target.name)} disableInteractive>
          <ButtonBase onClick={() => store.go(store.root)} aria-label={t(store.graph.get(store.root)?.label ?? 'Overview')} sx={{ ...NO_DRAG, borderRadius: 1, p: 0.5, mr: 0.5 }}><Box component="img" src={targetIconUrl} alt="" sx={{ width: 20, height: 20, display: 'block' }} /></ButtonBase>
        </Tooltip>
        <HeaderMode />
        <HeaderTool />
        <HeaderButton title={store.isSideShown ? t('Hide the side panel') : t('Show the side panel')} isOn={store.isSideShown} onClick={store.sideToggle}><ViewSidebarOutlined sx={{ fontSize: 17, transform: 'scaleX(-1)' }} /></HeaderButton>
        <Box sx={{ width: 6 }} />
        <HeaderButton title={t('Back')} disabled={store.historyList.length === 0} onClick={store.back}><ArrowBack sx={{ fontSize: 17 }} /></HeaderButton>
        <HeaderButton title={t('Forward')} disabled={store.forwardList.length === 0} onClick={store.forward}><ArrowForward sx={{ fontSize: 17 }} /></HeaderButton>
        <HeaderButton title={store.pathUp ? t('Up to {name}', { name: t(store.graph.get(store.pathUp)?.label ?? store.pathUp) }) : t('Up')} disabled={!store.pathUp} onClick={() => store.go(store.pathUp)}><ArrowUpward sx={{ fontSize: 17 }} /></HeaderButton>
      </Box>
      <Box sx={{ minWidth: 0, display: 'flex', justifyContent: 'flex-start' }}><HeaderPath /></Box>
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 0.25 }}><HeaderMenus /><HeaderLanguage /></Box>
    </Box>
  );
});
