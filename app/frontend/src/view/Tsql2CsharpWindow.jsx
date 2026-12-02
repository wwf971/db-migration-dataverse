// The files of a C# program shown in a window of their own (doc/s2f_impl_ui.md#the-files-in-a-window-of-their-own):
// the pane of the files (Tsql2Csharp.jsx, FileView), drawn by this app into another window, so they
// are the same files as the main window's, changing as the T-SQL is typed there and going to the
// method of a step chosen there. Nothing is copied between the two: the window holds a part of this
// app's page, as a portal.
//
//   sqlStore.popoutKey      the text whose files are shown there ('' when none): the main window shows
//                           its T-SQL and its steps meanwhile (Tsql2Csharp.jsx, CsharpBody)
//   the window closed       the key is let go, and the files are back where they stood
//   the main window closed  the window closes with it
//
// What the window needs of the page around a panel is given to it here: the styles of the page,
// copied into it and followed as they come (a new style of the dev server), its own cache of the
// styles of Material UI, and the popups of Material UI opened in it rather than in the main window.
// Its size and place are remembered (uiState s2f.csharp.popupWindow).
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { observer } from 'mobx-react-lite';
import createCache from '@emotion/cache';
import { CacheProvider } from '@emotion/react';
import { ThemeProvider } from '@mui/material/styles';
import Box from '@mui/material/Box';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import CloseFullscreenOutlined from '@mui/icons-material/CloseFullscreenOutlined';
import { ActionButton } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { isScratch, sqlStore } from '../sql2fetchxml-store.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { CsharpBody, FileView, FlashLayer, TranslatedAt, csharpStateOf } from './Tsql2Csharp.jsx';

// the name the window is opened by: the main process lets it open as a window of the app (electron/main.js)
export const CSHARP_WINDOW_NAME = 'dmt-csharp';
const SIZE_DEFAULT = { width: 960, height: 780 };

export const CsharpWindow = observer(function CsharpWindow() {
  const key = sqlStore.popoutKey;
  const [host, setHost] = useState(null);
  useEffect(() => {
    if (!key) return undefined;
    const opened = windowOpen();
    if (!opened) {
      store.noticeSet('error', t('The window could not be opened.'));
      sqlStore.popoutClose();
      return undefined;
    }
    const { view, root, cache, stop } = opened;
    sqlStore.popoutWindow = view;
    // closed by its reader: the size and place are kept, and the main window shows both again
    const onClose = () => {
      sizeKeep(view);
      sqlStore.popoutClose();
    };
    view.addEventListener('pagehide', onClose);
    const onMainClose = () => view.close();
    window.addEventListener('pagehide', onMainClose);
    setHost({ view, root, cache });
    return () => {
      view.removeEventListener('pagehide', onClose);
      window.removeEventListener('pagehide', onMainClose);
      stop();
      if (!view.closed) { sizeKeep(view); view.close(); }
      sqlStore.popoutWindow = null;
      setHost(null);
    };
  }, [key]);
  if (!key || !host) return null;
  const body = host.view.document.body;
  return createPortal(
    <CacheProvider value={host.cache}>
      {/* the popups of Material UI open in this window: the default container of each is its body */}
      <ThemeProvider theme={(outer) => ({ ...outer, components: { ...outer.components, ...containerDefaults(outer.components, body) } })}>
        <WindowContent draftKey={key} view={host.view} />
      </ThemeProvider>
    </CacheProvider>,
    host.root,
  );
});

// the files, filling the window, under a line saying whose program they are of
const WindowContent = observer(function WindowContent({ draftKey, view }) {
  const translation = sqlStore.translationById[draftKey];
  // a program in C# or in JavaScript: the files are called by what it is
  const isJavascript = sqlStore.targetOf(draftKey) === 'javascript';
  const name = isScratch(draftKey) ? t(isJavascript ? 'T-SQL to JavaScript' : 'T-SQL to C#') : sqlStore.queryById[draftKey]?.name ?? '';
  const filesWord = t(isJavascript ? 'Files of the JavaScript program' : 'Files of the C# program');
  const isStaleSaid = sqlStore.isStale(draftKey) && sqlStore.translateMode === 'manual';
  const result = translation?.result;
  useEffect(() => { view.document.title = `${filesWord} · ${name}`; }, [view, name, filesWord]);
  return (
    <Box sx={{ height: '100vh', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', gap: 1, p: 1.25, bgcolor: 'background.default', color: 'text.primary' }}>
      <Stack direction="row" spacing={1} sx={{ flex: 'none', alignItems: 'center', px: 0.5 }}>
        <Typography variant="subtitle2" noWrap sx={{ flex: 1, minWidth: 0 }}>{name}</Typography>
        <ActionButton icon={<CloseFullscreenOutlined />} onClick={() => view.close()}>Back to the main window</ActionButton>
      </Stack>
      <Paper variant="outlined" sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <Stack direction="row" spacing={1} sx={{ flex: 'none', alignItems: 'center', height: 34, pl: 1.5, pr: 0.75, borderBottom: 1, borderColor: 'divider' }}>
          <Typography variant="subtitle2" sx={{ fontSize: 12.5 }}>{filesWord}</Typography>
          {csharpStateOf(translation?.result, isStaleSaid)}
          {sqlStore.isFlashed(draftKey) && <TranslatedAt time={translation.time} />}
          <Box sx={{ flex: 1 }} />
        </Stack>
        <Box sx={{ flex: 1, minHeight: 0, position: 'relative', display: 'flex', opacity: isStaleSaid ? 0.5 : 1 }}>
          {result?.isConverted ? <FileView draftKey={draftKey} result={result} isWindow /> : <CsharpBody draftKey={draftKey} isStaleSaid={isStaleSaid} isEmpty={!sqlStore.draftById[draftKey]?.sql.trim()} />}
          {sqlStore.isFlashed(draftKey) && <FlashLayer key={translation.time} />}
        </Box>
      </Paper>
    </Box>
  );
});

// ---------- the window

// the window, opened where it was left, with what a part of this page needs to be drawn in it:
// { view, root, cache, stop }; null when it could not be opened (a blocker of popups)
function windowOpen() {
  const size = uiState.get('s2f.csharp.popupWindow');
  const feature = [`width=${size?.width ?? SIZE_DEFAULT.width}`, `height=${size?.height ?? SIZE_DEFAULT.height}`, ...(size ? [`left=${size.x}`, `top=${size.y}`] : [])].join(',');
  const view = window.open('', CSHARP_WINDOW_NAME, `popup,${feature}`);
  if (!view) return null;
  const doc = view.document;
  // a window of that name left open: drawn again from nothing
  doc.head.replaceChildren();
  doc.body.replaceChildren();
  doc.head.append(Object.assign(doc.createElement('meta'), { httpEquiv: 'Content-Type', content: 'text/html; charset=utf-8' }));
  doc.body.style.margin = '0';
  for (const node of document.head.querySelectorAll('style, link[rel="stylesheet"]')) doc.head.append(styleClone(node, doc));
  // a style the page adds later (the dev server, a part loaded late) is added there too
  const observer = new MutationObserver((recordList) => {
    for (const record of recordList) for (const node of record.addedNodes) if (node.matches?.('style, link[rel="stylesheet"]')) doc.head.append(styleClone(node, doc));
  });
  observer.observe(document.head, { childList: true });
  // the diagrams read dark from a class of the document, as main.jsx sets it on the page's
  const darkApply = () => doc.documentElement.classList.toggle('dark', document.documentElement.classList.contains('dark'));
  darkApply();
  const darkObserver = new MutationObserver(darkApply);
  darkObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
  const root = doc.createElement('div');
  doc.body.append(root);
  const cache = createCache({ key: 'dmt-window', container: doc.head });
  return { view, root, cache, stop: () => { observer.disconnect(); darkObserver.disconnect(); } };
}

// a style of the page for another document. A style whose rules were put in by script (the styles
// of Material UI in a build) has no text: its rules are written out
function styleClone(node, doc) {
  if (node.tagName === 'LINK') return Object.assign(doc.createElement('link'), { rel: 'stylesheet', href: node.href });
  const style = doc.createElement('style');
  let text = node.textContent;
  if (!text.trim() && node.sheet) {
    try {
      text = Array.from(node.sheet.cssRules, (rule) => rule.cssText).join('\n');
    } catch {
      text = '';
    }
  }
  style.textContent = text;
  return style;
}

// what the reader made of the window: its size and place, for the next time
function sizeKeep(view) {
  try {
    if (view.outerWidth >= 200 && view.outerHeight >= 150) uiState.set('s2f.csharp.popupWindow', { x: view.screenX, y: view.screenY, width: view.outerWidth, height: view.outerHeight, isMaximized: false });
  } catch {
    // the window is gone already
  }
}

// the components of Material UI that open a popup, each opening it in the body given
function containerDefaults(componentByName = {}, body) {
  const out = {};
  for (const name of ['MuiPopper', 'MuiPopover', 'MuiModal', 'MuiMenu', 'MuiDialog']) {
    const own = componentByName[name] ?? {};
    out[name] = { ...own, defaultProps: { ...(own.defaultProps ?? {}), container: body } };
  }
  return out;
}
