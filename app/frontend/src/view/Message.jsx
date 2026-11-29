// The messages (doc/dmt_impl_message.md): what was asked of the tool and what it answered, as the
// backend keeps it. Something done on a resource is a request sent to it; what came of it is a
// reply under the request. The two are drawn as one thread, on the page of the resource and in the
// panel of every message, which is the history of the tool.
//
//   messageThreadList   the messages as threads, the newest first
//   MessageThread       one thread as a card: its standard line (state, title, resource, time),
//                       then the reply, whose content is free
//   MessageContent      the blocks of a content: text, fields, table, code, and components by
//                       name (MESSAGE_COMPONENT), for what deserves a drawing of its own
//   MessageSection      the threads of a resource, on its page
//   MessagePanel        every thread, in a panel at the right of the window
import { useEffect, useState } from 'react';
import { pluginMessageComponents } from '../plugins/index.jsx';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import CircularProgress from '@mui/material/CircularProgress';
import Drawer from '@mui/material/Drawer';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteSweepOutlined from '@mui/icons-material/DeleteSweepOutlined';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import ExpandMore from '@mui/icons-material/ExpandMore';
import InfoOutlined from '@mui/icons-material/InfoOutlined';
import { BlockMap } from '../components/BlockMap.jsx';
import { POOL_STATE_LIST, poolBlockMap } from '../blockmap/block-data.js';
import { textCopy } from '../components/LogList.jsx';
import { SidewaysScroll } from '../components/SidewaysScroll.jsx';
import { DataTable, Empty, FormDialog, ResourceIcon, ResourceLink, Section, timeShort } from '../components/index.jsx';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { HEADER_HEIGHT } from './Header.jsx';

// ---------- threads

export function messageThreadList(messageList, target) {
  const byThread = new Map();
  for (const message of messageList) {
    const path = message.target || '/';
    if (target && !(path === target || path.startsWith(`${target.replace(/\/$/, '')}/`))) continue;
    const id = message.thread || message.id;
    if (!byThread.has(id)) byThread.set(id, { id, root: null, replyList: [] });
    const thread = byThread.get(id);
    if (message.id === id) thread.root = message;
    else thread.replyList.push(message);
  }
  const out = [];
  for (const thread of byThread.values()) {
    const root = thread.root ?? thread.replyList[0];
    const last = thread.replyList[thread.replyList.length - 1];
    // a request with nothing under it was never answered: still running, or its process died
    const status = root.role === 'request' ? last?.status ?? (root.isPending ? 'pending' : 'unanswered') : root.status ?? 'info';
    out.push({ ...thread, root, last, status, time: (last ?? root).time });
  }
  return out.reverse();
}

// A thread as a text, to be sent to someone: its standard line, then what each message under it
// holds, block by block. A block of code is the text itself (the context of a failed conversion)
export function messageThreadText(thread) {
  const { root, status } = thread;
  const lineList = [`${root.title} [${status}]`, `${root.time} · ${root.kind} · ${root.target || '/'}`];
  const blockText = (block) => {
    if (block.type === 'text' || block.type === 'code') return block.text ?? '';
    if (block.type === 'fields') return (block.itemList ?? []).map((one) => `${one.label}: ${one.value}`).join('\n');
    if (block.type === 'table') return [(block.columnList ?? []).map((one) => one.title).join('\t'), ...(block.rowList ?? []).map((row) => (block.columnList ?? []).map((one) => String(row[one.key] ?? '')).join('\t'))].join('\n');
    if (block.type === 'component') return Object.entries(block.data ?? {}).map(([label, value]) => `${label}: ${typeof value === 'object' ? JSON.stringify(value) : value}`).join('\n');
    return '';
  };
  for (const message of root.role === 'request' ? thread.replyList : [root, ...thread.replyList]) {
    if (message !== root) lineList.push('', `${message.title} [${message.status ?? ''}] ${message.time}`);
    lineList.push('', ...(message.content ?? []).map(blockText).filter(Boolean));
  }
  return `${lineList.join('\n')}\n`;
}

// ---------- content

const TEXT_TONE = { error: 'error.main', warning: 'warning.main', muted: 'text.secondary' };

function FieldGrid({ itemList }) {
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', columnGap: 2, rowGap: 0.4, fontSize: 13 }}>
      {itemList.filter((one) => one && one.value !== undefined && one.value !== null && one.value !== '').map((one) => (
        <Box key={one.label} sx={{ display: 'contents' }}>
          <Typography variant="body2" color="text.secondary">{t(one.label)}</Typography>
          <Typography variant="body2" sx={{ wordBreak: 'break-all', fontVariantNumeric: 'tabular-nums' }}>{String(one.value)}</Typography>
        </Box>
      ))}
    </Box>
  );
}

// who a connection is, as its test found it
function ConnectionIdentity({ data }) {
  return (
    <FieldGrid itemList={[
      { label: 'Database', value: data.url }, { label: 'Version', value: data.version }, { label: 'User id', value: data.userId },
      { label: 'Organization id', value: data.organizationId }, { label: 'Business unit id', value: data.businessUnitId },
    ]} />
  );
}

// the components a content may name. One not known here is drawn as the fields of its data, so a
// message of a newer backend is still read
// the connections of a pool as its test found them: a block each, and what the failed ones said
function PoolTest({ data }) {
  const rowList = data.rowList ?? [];
  const failedList = rowList.filter((row) => row.status !== 'ok');
  return (
    <Stack spacing={1.25}>
      <BlockMap stateList={POOL_STATE_LIST} size={16} onBlockClick={(block) => store.go(`/connection/${block.id}`)}
        sectionList={poolBlockMap({ id: 'pool', name: t('{count} connections', { count: rowList.length }) }, rowList.map((row) => ({ id: row.id, name: row.name, auth: { user: row.user } })), rowList)} />
      {data.sharedCount > 0 && <Typography variant="body2" color="warning.main">{t('{count} connections answer as a user another connection also is: they share the limits of that one account.', { count: data.sharedCount })}</Typography>}
      {failedList.length > 0 && <DataTable rowList={failedList} rowKey={(row) => row.id} columnList={[{ key: 'name', title: 'Connection' }, { key: 'error', title: 'Reason' }]} />}
    </Stack>
  );
}

// a resource a reply names: its mark and its name, opening it
function ResourceLinkBlock({ data }) {
  return <Box><ResourceLink path={data.path} /></Box>;
}

export const MESSAGE_COMPONENT = { ...pluginMessageComponents, 'connection-identity': ConnectionIdentity, 'pool-test': PoolTest, 'resource-link': ResourceLinkBlock };

export function MessageContent({ content }) {
  return (
    <Stack spacing={1}>
      {(content ?? []).map((block, index) => {
        const key = `${block.type}:${index}`;
        if (block.type === 'text') return <Typography key={key} variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: TEXT_TONE[block.tone] }}>{block.text}</Typography>;
        if (block.type === 'fields') return <FieldGrid key={key} itemList={block.itemList ?? []} />;
        if (block.type === 'table') return <DataTable key={key} rowList={block.rowList ?? []} columnList={block.columnList ?? []} />;
        // a long line scrolls sideways, its scrollbar in sight wherever the messages are scrolled
        if (block.type === 'code') return <SidewaysScroll key={key} component="pre" sx={{ borderRadius: 1, bgcolor: 'action.hover' }} scrollSx={{ m: 0, p: 1.25, fontSize: 12 }}>{block.text}</SidewaysScroll>;
        if (block.type === 'component') {
          const Comp = MESSAGE_COMPONENT[block.name];
          return Comp ? <Comp key={key} data={block.data ?? {}} /> : <FieldGrid key={key} itemList={Object.entries(block.data ?? {}).map(([label, value]) => ({ label, value: typeof value === 'object' ? JSON.stringify(value) : value }))} />;
        }
        return null;
      })}
    </Stack>
  );
}

// ---------- a thread

function StatusMark({ status }) {
  if (status === 'pending') return <CircularProgress size={15} thickness={5} sx={{ color: 'info.main', flex: 'none', m: '1.5px' }} />;
  if (status === 'ok') return <CheckCircleOutline sx={{ fontSize: 18, color: 'success.main', flex: 'none' }} />;
  if (status === 'error' || status === 'unanswered') return <ErrorOutline sx={{ fontSize: 18, color: status === 'error' ? 'error.main' : 'warning.main', flex: 'none' }} />;
  return <InfoOutlined sx={{ fontSize: 18, color: 'text.secondary', flex: 'none' }} />;
}

const elapsedText = (ms) => (ms === undefined || ms === null ? '' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

// isTargetShown: with the resource it was sent to (the panel of every message); isOpenInitial: drawn open
export const MessageThread = observer(function MessageThread({ thread, isTargetShown = false, isOpenInitial = false }) {
  const [isOpen, setIsOpen] = useState(isOpenInitial);
  const { root, last, status } = thread;
  const target = store.graph.get(root.target);
  // what stands under the standard line: the replies of a request; of a note, what the note itself holds
  const bodyList = root.role === 'request' ? thread.replyList : [root, ...thread.replyList].filter((one) => (one.content ?? []).length > 0);
  const hasBody = bodyList.length > 0;
  const timeText = [elapsedText(last?.elapsedMs), timeShort(thread.time)].filter(Boolean).join(' · ');
  return (
    <Box sx={{ border: 1, borderColor: status === 'error' ? 'color-mix(in srgb, var(--mui-palette-error-main) 45%, transparent)' : 'divider', borderRadius: 1.5, bgcolor: 'background.paper', overflow: 'hidden' }}>
      <ButtonBase component="div" disabled={!hasBody} onClick={() => setIsOpen(!isOpen)} sx={{ width: '100%', display: 'flex', alignItems: 'center', gap: 1, px: 1.5, py: 0.9, textAlign: 'left', '&.Mui-disabled': { pointerEvents: 'auto', cursor: 'default' } }}>
        <StatusMark status={status} />
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline', minWidth: 0 }}>
            <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 600, flexShrink: 0, maxWidth: '100%' }}>{t(root.title)}</Typography>
            <Typography noWrap variant="body2" color={status === 'error' ? 'error' : 'text.secondary'} sx={{ minWidth: 0 }}>
              {status === 'pending' ? t('Running…') : status === 'unanswered' ? t('Never answered') : root.role === 'request' ? t(last.title) : ''}
            </Typography>
          </Stack>
          {isTargetShown && (
            <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', mt: 0.25, minWidth: 0 }}>
              <ResourceIcon kind={target?.kind ?? root.target.split('/')[1] ?? 'home'} size={16} />
              <Typography noWrap variant="caption" color="text.secondary" component="a" onClick={(event) => { event.stopPropagation(); store.go(root.target); }} sx={{ cursor: 'pointer', '&:hover': { color: 'text.primary', textDecoration: 'underline' } }}>
                {target ? t(target.label) : root.target}
              </Typography>
              <Box sx={{ flex: 1 }} />
              <Typography variant="caption" color="text.disabled" noWrap sx={{ flex: 'none', fontVariantNumeric: 'tabular-nums' }}>{timeText}</Typography>
            </Stack>
          )}
        </Box>
        {!isTargetShown && <Typography variant="caption" color="text.disabled" noWrap sx={{ flex: 'none', fontVariantNumeric: 'tabular-nums' }}>{timeText}</Typography>}
        {/* the whole of it as a text: what a failed conversion left here is sent on this way */}
        <Tooltip title={t('Copy this message, with all it holds')} disableInteractive>
          <IconButton size="small" aria-label={t('Copy this message, with all it holds')} onClick={(event) => { event.stopPropagation(); textCopy(messageThreadText(thread), event.currentTarget, 'The message is copied.'); }}
            sx={{ flex: 'none', p: 0.375, color: 'text.secondary' }}><ContentCopyOutlined sx={{ fontSize: 15 }} /></IconButton>
        </Tooltip>
        {hasBody && <ExpandMore sx={{ fontSize: 18, color: 'text.secondary', flex: 'none', transform: isOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s' }} />}
      </ButtonBase>
      {isOpen && hasBody && (
        <Stack spacing={1.25} sx={{ px: 1.5, pb: 1.5, pt: 1.25, borderTop: 1, borderColor: 'divider' }}>
          {bodyList.map((reply) => (
            <Box key={reply.id}>
              {bodyList.length > 1 && <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{t(reply.title)} · {timeShort(reply.time)}</Typography>}
              <MessageContent content={reply.content} />
            </Box>
          ))}
        </Stack>
      )}
    </Box>
  );
});

// ---------- on the page of a resource

// the threads of a resource and of what it holds: the latest open, a few before it, the rest in the panel
export const MessageSection = observer(function MessageSection({ target, countMax = 4 }) {
  const threadList = messageThreadList(store.messageList, target);
  if (threadList.length === 0) return null;
  return (
    <Section title={t('Activity')} action={threadList.length > countMax && <ButtonBase onClick={() => store.messagePanelOpen(target)} sx={{ borderRadius: 1, px: 1, py: 0.5, fontSize: 13, color: 'text.secondary', '&:hover': { color: 'text.primary', bgcolor: 'action.hover' } }}>{t('All {count}', { count: threadList.length })}</ButtonBase>}>
      <Stack spacing={1}>
        {threadList.slice(0, countMax).map((thread, index) => <MessageThread key={`${thread.id}:${thread.status}`} thread={thread} isOpenInitial={index === 0} />)}
      </Stack>
    </Section>
  );
});

// ---------- the panel of every message

const sizeText = (byteCount) => (byteCount < 1024 ? `${byteCount} B` : byteCount < 1024 * 1024 ? `${(byteCount / 1024).toFixed(1)} KB` : `${(byteCount / 1024 / 1024).toFixed(1)} MB`);

// The log itself, under the head of the panel: how many messages it keeps on disk and how much room
// they take, and the button that empties it. The log is kept for good until then
const MessageLogLine = observer(function MessageLogLine() {
  const [stat, setStat] = useState(null);
  const count = store.messageList.length;
  useEffect(() => {
    let isCurrent = true;
    store.messageStat().then((next) => { if (isCurrent) setStat(next); }, () => {});
    return () => { isCurrent = false; };
  }, [count]);
  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', px: 2, py: 0.5, borderBottom: 1, borderColor: 'divider', minHeight: 34 }}>
      <Typography noWrap variant="caption" color="text.secondary" title={stat?.file} sx={{ flex: 1, minWidth: 0 }}>
        {stat ? t('{count} messages kept on disk, {size}', { count: stat.count, size: sizeText(stat.byteCount) }) : ''}
      </Typography>
      <Tooltip title={t('Empty the log, to give its room back')} disableInteractive>
        <span><IconButton size="small" aria-label={t('Empty the log, to give its room back')} disabled={!stat || stat.count === 0} onClick={() => store.dialogOpen('message-clear', { count: stat.count, size: sizeText(stat.byteCount) })}>
          <DeleteSweepOutlined sx={{ fontSize: 17 }} />
        </IconButton></span>
      </Tooltip>
    </Stack>
  );
});

// the form that empties the log: what goes is gone for good
export function MessageClear({ count, size, onClose }) {
  return (
    <FormDialog title={t('Empty the messages')} lead={t('The {count} messages kept ({size}) are removed from the disk for good: what was asked, what came of it, and what failed conversions left. Copy first what is still needed.', { count, size })}
      actionLabel={t('Empty')} actionColor="error" busyKey="message-clear" onClose={onClose} onAction={() => store.messageClear()} />
  );
}

export const MessagePanel = observer(function MessagePanel() {
  const panel = store.messagePanel;
  const isOpen = Boolean(panel);
  const target = panel?.target;
  const scope = panel?.isAll || !target ? null : target;
  const threadList = isOpen ? messageThreadList(store.messageList, scope) : [];
  const targetNode = target ? store.graph.get(target) : null;
  return (
    <Drawer anchor="right" open={isOpen} onClose={store.messagePanelClose} slotProps={{ paper: { sx: { width: 460, maxWidth: '92vw', top: HEADER_HEIGHT, height: `calc(100% - ${HEADER_HEIGHT}px)`, borderLeft: 1, borderColor: 'divider', boxShadow: 'none', bgcolor: 'background.default' } }, backdrop: { sx: { top: HEADER_HEIGHT, bgcolor: 'rgba(0, 0, 0, 0.18)' } } }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', px: 2, py: 1.25, borderBottom: 1, borderColor: 'divider' }}>
        <Typography sx={{ fontSize: 15, fontWeight: 600, flex: 1 }}>{t('Messages')}</Typography>
        {targetNode && target !== '/' && (
          <ToggleButtonGroup size="small" exclusive value={panel.isAll ? 'all' : 'target'} onChange={(event, value) => value && store.messagePanelOpen(target, value === 'all')}>
            <ToggleButton value="target" sx={{ px: 1.25, py: 0.25, textTransform: 'none', maxWidth: 180 }}><Typography noWrap sx={{ fontSize: 12.5 }}>{t(targetNode.label)}</Typography></ToggleButton>
            <ToggleButton value="all" sx={{ px: 1.25, py: 0.25, textTransform: 'none', fontSize: 12.5 }}>{t('Everything')}</ToggleButton>
          </ToggleButtonGroup>
        )}
        <IconButton size="small" onClick={store.messagePanelClose} aria-label={t('Close')}><CloseOutlined sx={{ fontSize: 18 }} /></IconButton>
      </Stack>
      {isOpen && <MessageLogLine />}
      <Stack spacing={1} sx={{ p: 2, overflowY: 'auto', flex: 1 }}>
        {threadList.length === 0 && <Empty>{t('Nothing was asked yet. What is done on a resource (a connection tested) is kept here, with what came of it.')}</Empty>}
        {threadList.map((thread, index) => <MessageThread key={`${thread.id}:${thread.status}`} thread={thread} isTargetShown={!scope || thread.root.target !== scope} isOpenInitial={index === 0} />)}
      </Stack>
    </Drawer>
  );
});
