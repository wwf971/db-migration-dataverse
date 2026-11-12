// Names as tags under a search field (doc/dmt_impl_ui.md#pieces): the tables of a database, its
// option sets. Many names in little room: the tags wrap into a fixed number of rows and what does
// not fit is not shown, so typing narrows them and the page keeps its height. A tag holds a name
// and the name under it (display and logical), with the words typed marked; a click opens it.
import { useMemo, useState } from 'react';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import InputAdornment from '@mui/material/InputAdornment';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import { t } from '../i18n.js';

const TAG_HEIGHT = 28;
const TAG_GAP = 6;
// more tags than a few rows can show are never drawn
const TAG_DRAWN_MAX = 160;

export const wordListOf = (text) => String(text || '').toLowerCase().split(/\s+/).filter(Boolean);

// every word typed found in the name or in what stands under it
export function nameMatch(item, wordList) {
  if (wordList.length === 0) return true;
  const hay = `${item.name || ''} ${item.sub || ''}`.toLowerCase();
  return wordList.every((word) => hay.includes(word));
}

// a text with the words typed marked
export function Highlight({ text, wordList }) {
  const value = String(text ?? '');
  if (!wordList?.length || !value) return value;
  const lower = value.toLowerCase();
  const isMarked = new Array(value.length).fill(false);
  for (const word of wordList) {
    for (let index = lower.indexOf(word); index !== -1; index = lower.indexOf(word, index + word.length)) isMarked.fill(true, index, index + word.length);
  }
  const partList = [];
  for (let index = 0; index < value.length;) {
    let end = index;
    while (end < value.length && isMarked[end] === isMarked[index]) end += 1;
    partList.push({ text: value.slice(index, end), isMarked: isMarked[index] });
    index = end;
  }
  return partList.map((part, index) => (part.isMarked
    ? <Box key={index} component="mark" sx={{ bgcolor: 'rgba(250, 204, 21, 0.45)', color: 'inherit', borderRadius: '2px', px: '1px', mx: '-1px' }}>{part.text}</Box>
    : <span key={index}>{part.text}</span>));
}

// itemList: [{ id, name, sub, isMarked?, title? }]; isMarked: a dot before the name (its columns were read)
// trailing: what stands at the right of the field (a count, a button reading the names again)
// empty: what the place of the tags says when there is nothing to show
export function NameTagSearch({ itemList, placeholder, rowCount = 3, onChoose, trailing, filter, empty, emptySearch }) {
  const [text, setText] = useState('');
  const wordList = useMemo(() => wordListOf(text), [text]);
  const matchList = useMemo(() => itemList.filter((item) => nameMatch(item, wordList)), [itemList, wordList]);
  // the rows follow how many names there are in all, never what is typed: typing moves nothing
  const rowShown = Math.max(1, Math.min(rowCount, Math.ceil(itemList.length / 6)));
  const height = rowShown * TAG_HEIGHT + (rowShown - 1) * TAG_GAP;
  return (
    <Box>
      <Stack direction="row" spacing={1.5} useFlexGap sx={{ alignItems: 'center', mb: 1.25, flexWrap: 'wrap' }}>
        <TextField value={text} onChange={(event) => setText(event.target.value)} placeholder={placeholder} sx={{ width: 'auto', minWidth: 200, maxWidth: 320, flex: '1 1 260px' }}
          slotProps={{ input: { startAdornment: <InputAdornment position="start" sx={{ mr: 0.75 }}><SearchOutlined sx={{ fontSize: 17, color: 'text.secondary' }} /></InputAdornment> } }} />
        {filter}
        <Typography variant="caption" color="text.secondary" noWrap sx={{ flex: 'none', fontVariantNumeric: 'tabular-nums' }}>
          {wordList.length ? t('{count} of {total}', { count: matchList.length, total: itemList.length }) : itemList.length > 0 ? String(itemList.length) : ''}
        </Typography>
        <Box sx={{ flex: 1 }} />
        {trailing}
      </Stack>
      <Box sx={{ height, overflow: 'hidden', display: 'flex', flexWrap: 'wrap', alignContent: 'flex-start', columnGap: `${TAG_GAP}px`, rowGap: `${TAG_GAP}px` }}>
        {matchList.length === 0 && (
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', height: TAG_HEIGHT }}>
            <Typography variant="body2" color="text.secondary">{itemList.length === 0 ? empty : t('Nothing by these words.')}</Typography>
            {itemList.length > 0 && emptySearch}
          </Stack>
        )}
        {matchList.slice(0, TAG_DRAWN_MAX).map((item) => (
          <ButtonBase key={item.id} onClick={() => onChoose?.(item)} title={item.title ?? `${item.name} · ${item.sub}`}
            sx={{ height: TAG_HEIGHT, maxWidth: 360, px: 1.25, gap: 0.75, borderRadius: `${TAG_HEIGHT / 2}px`, border: 1, borderColor: 'divider', bgcolor: 'background.paper', fontSize: 12.5, whiteSpace: 'nowrap',
              '&:hover': { borderColor: 'text.secondary', bgcolor: 'action.hover' } }}>
            {item.isMarked && <Box component="i" sx={{ flex: 'none', width: 6, height: 6, borderRadius: '50%', bgcolor: 'primary.main', opacity: 0.75 }} />}
            {item.badge && <Box component="span" sx={{ flex: 'none', fontSize: 10.5, px: 0.5, borderRadius: 0.5, bgcolor: 'action.selected', color: 'text.secondary' }}>{t(item.badge)}</Box>}
            <Box component="span" sx={{ fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis' }}><Highlight text={item.name} wordList={wordList} /></Box>
            {item.sub && item.sub !== item.name && <Box component="span" sx={{ color: 'text.secondary', fontSize: 11.5, overflow: 'hidden', textOverflow: 'ellipsis' }}><Highlight text={item.sub} wordList={wordList} /></Box>}
          </ButtonBase>
        ))}
      </Box>
    </Box>
  );
}
