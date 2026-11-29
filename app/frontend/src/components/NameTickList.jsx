// Names ticked under a search (doc/dmt_impl_ui.md#pieces): many things of one kind, each with a name
// and what stands under it (a display name and a logical name), of which a person ticks some. General
// purpose: it knows nothing of what its things are.
//
//   <NameTickList itemList valueList onChange height? placeholder? empty? filterList? countText? isDisabled? />
//     itemList    [{ id, name, sub?, note?, badge?, isDisabled? }]   sub: the name under the name, searched too;
//                 note: a few words at the end of the row; badge: a small word before the name
//     valueList   the ids ticked; onChange(nextValueList)
//     filterList  [{ id, label, test(item) }]: kinds to show alone, chosen beside the field (All first)
//     countText   (ticked, total) => text under the list; else "{count} of {total} ticked"
//
// The list keeps one height whatever is typed (it scrolls inside); the words typed are marked in both
// names; "Tick those shown" and "Untick those shown" act on what the search and the filter leave.
// Past ROW_MAX rows the rest is said, not drawn: typing narrows it.
import { useMemo, useState } from 'react';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import InputAdornment from '@mui/material/InputAdornment';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import { t } from '../i18n.js';
import { Highlight } from './NameTag.jsx';
import { nameTickShownList, wordListOf } from './name-match.js';
import { ActionButton, COMPACT_FIELD_SX } from './index.jsx';

const ROW_HEIGHT = 30;
export const NAME_TICK_ROW_MAX = 300;

export function NameTickList({ itemList, valueList, onChange, height = 300, placeholder = 'Find by name', empty = 'Nothing to choose from.', filterList = [], countText, isDisabled = false }) {
  const [text, setText] = useState('');
  const [filterId, setFilterId] = useState('');
  const filter = filterList.find((one) => one.id === filterId) ?? null;
  const shownList = useMemo(() => nameTickShownList(itemList, text, filter), [itemList, text, filter]);
  const wordList = useMemo(() => wordListOf(text), [text]);
  const valueSet = useMemo(() => new Set(valueList), [valueList]);
  const toggle = (id) => onChange(valueSet.has(id) ? valueList.filter((one) => one !== id) : [...valueList, id]);
  const shownIdList = shownList.filter((item) => !item.isDisabled).map((item) => item.id);
  const tickShown = () => onChange([...new Set([...valueList, ...shownIdList])]);
  const untickShown = () => { const gone = new Set(shownIdList); onChange(valueList.filter((one) => !gone.has(one))); };
  return (
    <Stack spacing={1}>
      <Stack direction="row" spacing={1} useFlexGap sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
        <TextField value={text} onChange={(event) => setText(event.target.value)} placeholder={t(placeholder)} disabled={isDisabled} sx={{ flex: '1 1 200px', minWidth: 160, ...COMPACT_FIELD_SX }}
          slotProps={{ input: { startAdornment: <InputAdornment position="start" sx={{ mr: 0.75 }}><SearchOutlined sx={{ fontSize: 17, color: 'text.secondary' }} /></InputAdornment> } }} />
        {filterList.length > 0 && (
          <ToggleButtonGroup exclusive size="small" value={filterId} onChange={(event, next) => setFilterId(next ?? '')} sx={{ flex: 'none' }}>
            <ToggleButton value="" sx={{ textTransform: 'none', px: 1.25, py: 0.25, fontSize: 12.5 }}>{t('All')}</ToggleButton>
            {filterList.map((one) => <ToggleButton key={one.id} value={one.id} sx={{ textTransform: 'none', px: 1.25, py: 0.25, fontSize: 12.5 }}>{t(one.label)}</ToggleButton>)}
          </ToggleButtonGroup>
        )}
        <ActionButton size="small" disabled={isDisabled || shownIdList.length === 0} disabledWhy={t(isDisabled ? 'It cannot be changed now.' : 'None is shown.')} onClick={tickShown} sx={{ flex: 'none' }}>{t('Tick those shown')}</ActionButton>
        <ActionButton size="small" disabled={isDisabled || shownIdList.length === 0} disabledWhy={t(isDisabled ? 'It cannot be changed now.' : 'None is shown.')} onClick={untickShown} sx={{ flex: 'none' }}>{t('Untick those shown')}</ActionButton>
      </Stack>
      <Box role="listbox" aria-multiselectable sx={{ height, overflowY: 'auto', overscrollBehaviorY: 'contain', border: 1, borderColor: 'divider', borderRadius: 1.5, p: 0.5 }}>
        {shownList.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ p: 1 }}>{itemList.length === 0 ? t(empty) : t('Nothing by these words.')}</Typography>}
        {shownList.slice(0, NAME_TICK_ROW_MAX).map((item) => (
          <Box key={item.id} role="option" aria-selected={valueSet.has(item.id)} onClick={item.isDisabled || isDisabled ? undefined : () => toggle(item.id)}
            sx={{ height: ROW_HEIGHT, display: 'flex', alignItems: 'center', gap: 0.75, px: 0.5, borderRadius: 1, cursor: item.isDisabled || isDisabled ? 'default' : 'pointer', opacity: item.isDisabled ? 0.55 : 1,
              '&:hover': item.isDisabled || isDisabled ? undefined : { bgcolor: 'action.hover' } }}>
            <Checkbox size="small" tabIndex={-1} disableRipple checked={valueSet.has(item.id)} disabled={item.isDisabled || isDisabled} sx={{ p: 0.25, flex: 'none' }} />
            {item.badge && <Box component="span" sx={{ flex: 'none', fontSize: 10.5, px: 0.5, borderRadius: 0.5, bgcolor: 'action.selected', color: 'text.secondary' }}>{t(item.badge)}</Box>}
            <Typography noWrap sx={{ fontSize: 13, flex: '0 1 auto', minWidth: 0 }}><Highlight text={item.name} wordList={wordList} /></Typography>
            {item.sub && item.sub !== item.name && <Typography noWrap color="text.secondary" sx={{ fontSize: 12, flex: '0 2 auto', minWidth: 0 }}><Highlight text={item.sub} wordList={wordList} /></Typography>}
            <Box sx={{ flex: 1 }} />
            {item.note && <Typography noWrap color="text.secondary" sx={{ fontSize: 11.5, flex: 'none', maxWidth: '45%' }}>{item.note}</Typography>}
          </Box>
        ))}
        {shownList.length > NAME_TICK_ROW_MAX && <Typography variant="caption" color="text.secondary" component="div" sx={{ p: 0.75 }}>{t('{count} more: type to narrow', { count: shownList.length - NAME_TICK_ROW_MAX })}</Typography>}
      </Box>
      <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>
        {countText ? countText(valueList.length, itemList.length) : t('{count} of {total} ticked', { count: valueList.length, total: itemList.length })}
      </Typography>
    </Stack>
  );
}
