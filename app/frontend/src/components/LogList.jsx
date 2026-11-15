// A list of lines a reader picks and copies, as files are picked in a file manager
// (doc/dmt_impl_ui.md#lists-picked-and-copied): general purpose, all Material UI. The problems of a
// conversion are one; any log of lines is another. What a line is and what it says when copied are
// the caller's.
//
//   <LogList rowList rowKey renderRow textOf onRowOpen? summary? action? empty? label? isDimmed? sx? />
//
//   rowList, rowKey(row)   the lines, and what tells one from another
//   renderRow(row)         what a line shows
//   textOf(row)            what it is as a text: what is copied, one line each
//   onRowOpen(row)         a plain click on a line, or Enter: what it leads to (its place in a text)
//   summary                a few words at the left of the head line (how many of each kind); while
//                          lines are picked, how many are
//   action                 the caller's buttons at the right of the head line, after Copy
//
// Picking: a click picks one line (and opens it); Ctrl/⌘+click adds it or takes it away; Shift+click
// picks all from the last one picked to it. With the keyboard: the arrows move (Shift: pick along),
// Ctrl/⌘+A picks all, Ctrl/⌘+C copies what is picked, Escape picks nothing. Copy in the head line
// copies what is picked, or every line when none is; the button at the end of a line copies that one.
import { useEffect, useMemo, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import { t } from '../i18n.js';
import { store } from '../store.js';

const SELECTED_BG = 'color-mix(in srgb, var(--mui-palette-primary-main) 12%, transparent)';

// a text put on the clipboard of the window an element stands in, and said
export function textCopy(text, element, said = 'Copied.') {
  const view = element?.ownerDocument?.defaultView ?? window;
  return view.navigator.clipboard.writeText(text).then(() => store.noticeSet('success', said), () => store.noticeSet('error', 'The text could not be copied.'));
}

export function LogList({ rowList, rowKey, renderRow, textOf, onRowOpen, summary = '', action = null, empty = '', label = 'Lines', isDimmed = false, sx }) {
  const hostRef = useRef(null);
  const keyList = useMemo(() => rowList.map(rowKey), [rowList, rowKey]);
  const [selected, setSelected] = useState(() => new Set());
  const [anchor, setAnchor] = useState(null);
  const [active, setActive] = useState(null);
  // lines that are gone are picked no more
  useEffect(() => {
    setSelected((old) => { const next = new Set([...old].filter((key) => keyList.includes(key))); return next.size === old.size ? old : next; });
  }, [keyList]);
  const rangeOf = (from, to) => {
    const [a, b] = [keyList.indexOf(from), keyList.indexOf(to)];
    return a < 0 || b < 0 ? [to] : keyList.slice(Math.min(a, b), Math.max(a, b) + 1);
  };
  const pick = (key, { isRange = false, isToggle = false } = {}) => {
    setActive(key);
    if (isRange && anchor !== null) { setSelected(new Set(rangeOf(anchor, key))); return; }
    setAnchor(key);
    if (isToggle) setSelected((old) => { const next = new Set(old); if (!next.delete(key)) next.add(key); return next; });
    else setSelected(new Set([key]));
  };
  const textOfKeys = (keys) => rowList.filter((row) => keys.has(rowKey(row))).map(textOf).join('\n');
  const copy = (keys, element) => {
    const count = keys.size;
    return textCopy(textOfKeys(keys), element ?? hostRef.current, t(count === 1 ? 'Copied 1 line.' : 'Copied {count} lines.', { count }));
  };
  const copyPicked = (element) => copy(selected.size ? selected : new Set(keyList), element);
  const onKey = (event) => {
    if (event.nativeEvent.isComposing) return;
    const isCommand = event.ctrlKey || event.metaKey;
    const at = keyList.indexOf(active);
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const next = keyList[Math.max(0, Math.min(keyList.length - 1, (at < 0 ? (event.key === 'ArrowDown' ? -1 : keyList.length) : at) + (event.key === 'ArrowDown' ? 1 : -1)))];
      if (next === undefined) return;
      pick(next, { isRange: event.shiftKey });
      hostRef.current?.querySelector(`[data-log-key="${CSS.escape(String(next))}"]`)?.scrollIntoView({ block: 'nearest' });
    } else if (isCommand && event.key.toLowerCase() === 'a') {
      event.preventDefault();
      setSelected(new Set(keyList));
    } else if (isCommand && event.key.toLowerCase() === 'c' && selected.size) {
      event.preventDefault();
      copy(selected);
    } else if (event.key === 'Escape' && selected.size) {
      event.preventDefault();
      setSelected(new Set());
    } else if (event.key === 'Enter' && at >= 0) {
      event.preventDefault();
      onRowOpen?.(rowList[at]);
    }
  };
  const copyLabel = selected.size ? t(selected.size === 1 ? 'Copy the line picked' : 'Copy the {count} lines picked', { count: selected.size }) : t('Copy every line');
  return (
    <Box ref={hostRef} sx={{ minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column', ...sx }}>
      <Box sx={{ flex: 'none', display: 'flex', alignItems: 'center', gap: 0.5, minHeight: 30, pl: 1.5, pr: 0.5, borderBottom: 1, borderColor: 'divider' }}>
        <Typography noWrap variant="caption" color="text.secondary" sx={{ flex: 1, minWidth: 0 }}>
          {selected.size ? t(selected.size === 1 ? '1 of {total} picked' : '{count} of {total} picked', { count: selected.size, total: keyList.length }) : summary}
        </Typography>
        <Tooltip title={copyLabel} disableInteractive>
          <span><IconButton size="small" aria-label={copyLabel} disabled={keyList.length === 0} onClick={(event) => copyPicked(event.currentTarget)}><ContentCopyOutlined sx={{ fontSize: 15 }} /></IconButton></span>
        </Tooltip>
        {action}
      </Box>
      <Box role="listbox" aria-label={t(label)} aria-multiselectable tabIndex={0} onKeyDown={onKey}
        sx={{ flex: 1, minHeight: 0, overflowY: 'auto', userSelect: 'none', opacity: isDimmed ? 0.5 : 1, outline: 'none', '&:focus-visible': { boxShadow: 'inset 0 0 0 1.5px var(--mui-palette-primary-main)' } }}>
        {rowList.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ px: 1.5, py: 1 }}>{t(empty)}</Typography>}
        {rowList.map((row) => {
          const key = rowKey(row);
          const isSelected = selected.has(key);
          return (
            <Box key={key} role="option" aria-selected={isSelected} data-log-key={key}
              onClick={(event) => {
                const isToggle = event.ctrlKey || event.metaKey;
                pick(key, { isRange: event.shiftKey, isToggle });
                // a line picked among others is not followed: only a plain click goes to its place
                if (!event.shiftKey && !isToggle) onRowOpen?.(row);
              }}
              sx={{ position: 'relative', display: 'flex', alignItems: 'flex-start', gap: 1, pl: 1.5, pr: 4.5, py: 0.625, fontSize: 13, cursor: 'default', bgcolor: isSelected ? SELECTED_BG : 'transparent',
                boxShadow: active === key && isSelected ? 'inset 2px 0 0 var(--mui-palette-primary-main)' : 'none', '&:hover': { bgcolor: isSelected ? SELECTED_BG : 'action.hover' },
                '& .log-copy': { opacity: 0 }, '&:hover .log-copy': { opacity: 1 } }}>
              {renderRow(row)}
              <Tooltip title={t('Copy this line')} disableInteractive>
                <IconButton className="log-copy" size="small" tabIndex={-1} aria-label={t('Copy this line')} onClick={(event) => { event.stopPropagation(); copy(new Set([key]), event.currentTarget); }}
                  sx={{ position: 'absolute', right: 6, top: 2, p: 0.375, color: 'text.secondary' }}><ContentCopyOutlined sx={{ fontSize: 14 }} /></IconButton>
              </Tooltip>
            </Box>
          );
        })}
      </Box>
    </Box>
  );
}
