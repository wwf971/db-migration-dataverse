// Source tables each with the target table suggested for it (doc/dmt_impl_suggest.md#in-the-app): what
// a person keeps of the pairs proposed. A row is ticked to keep its pair; its target is changed where
// it stands (a search of the target tables, the likeliest candidates first); how likely the pair is
// stands beside it, with why under the pointer. It knows nothing of what the pairs become.
//
//   <TablePairList pairList targetTableList value onChange usedSet? targetMakeList? height? />
//     pairList          the answer of suggest/table/pair
//     targetTableList   [{ logical, name }]: every table a target may be
//     value             { [source logical]: { isOn, target } } (suggest-data.js pairValueStart); onChange(next)
//     usedSet           source tables something checks already: said in their row
//     targetMakeList    [{ id, label, description? }]: targets that are no table of the target yet but what
//                       the caller makes of the source (a copy of it); a row's target is then the id
//
// The list keeps one height (it scrolls inside), its columns one width each whatever a row holds.
import { useMemo, useState } from 'react';
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import ButtonBase from '@mui/material/ButtonBase';
import Checkbox from '@mui/material/Checkbox';
import InputAdornment from '@mui/material/InputAdornment';
import Popover from '@mui/material/Popover';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import EastOutlined from '@mui/icons-material/EastOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import { COMPACT_FIELD_SX } from '@wwf971/react-comp-misc/mui';
import { Highlight, wordListOf } from '@wwf971/react-comp-misc/mui/NameTag.jsx';
import { t } from '../i18n.js';
import { SuggestScore } from './SuggestScore.jsx';
import { pairChosenInfo, pairTargetOptionList } from './suggest-data.js';

const ROW_HEIGHT = 34;
const ROW_MAX = 300;
const FILTER_LIST = [['', 'All'], ['paired', 'With a target'], ['unpaired', 'Without']];

export function TablePairList({ pairList, targetTableList, value, onChange, usedSet = new Set(), targetMakeList = [], height = 320 }) {
  const [text, setText] = useState('');
  const [filter, setFilter] = useState('');
  // the row whose target is being chosen: { logical, anchor }
  const [picking, setPicking] = useState(null);
  const wordList = useMemo(() => wordListOf(text), [text]);
  const targetBy = useMemo(() => new Map([...(targetTableList ?? []).map((one) => [one.logical, one]), ...targetMakeList.map((one) => [one.id, { logical: '', name: one.label, isMade: true }])]), [targetTableList, targetMakeList]);
  const shownList = useMemo(() => pairList.filter((pair) => {
    const target = value[pair.source.logical]?.target;
    if (filter === 'paired' && !target) return false;
    if (filter === 'unpaired' && target) return false;
    const hay = `${pair.source.name} ${pair.source.logical} ${targetBy.get(target)?.name ?? ''} ${target ?? ''}`.toLowerCase();
    return wordList.every((word) => hay.includes(word));
  }), [pairList, value, filter, wordList, targetBy]);
  const set = (logical, patch) => onChange({ ...value, [logical]: { ...value[logical], ...patch } });
  const tickShown = (isOn) => onChange({ ...value, ...Object.fromEntries(shownList.filter((pair) => !isOn || value[pair.source.logical]?.target).map((pair) => [pair.source.logical, { ...value[pair.source.logical], isOn }])) });
  const pickingPair = picking ? pairList.find((pair) => pair.source.logical === picking.logical) : null;
  const countOn = pairList.filter((pair) => value[pair.source.logical]?.isOn && value[pair.source.logical]?.target).length;
  return (
    <Stack spacing={1}>
      <Stack direction="row" spacing={1} useFlexGap sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
        <TextField value={text} onChange={(event) => setText(event.target.value)} placeholder={t('Find a table')} sx={{ flex: '1 1 200px', minWidth: 160, ...COMPACT_FIELD_SX }}
          slotProps={{ input: { startAdornment: <InputAdornment position="start" sx={{ mr: 0.75 }}><SearchOutlined sx={{ fontSize: 17, color: 'text.secondary' }} /></InputAdornment> } }} />
        <ToggleButtonGroup exclusive size="small" value={filter} onChange={(event, next) => setFilter(next ?? '')} sx={{ flex: 'none' }}>
          {FILTER_LIST.map(([id, label]) => <ToggleButton key={id} value={id} sx={{ textTransform: 'none', px: 1.25, py: 0.25, fontSize: 12.5 }}>{t(label)}</ToggleButton>)}
        </ToggleButtonGroup>
        <Button size="small" onClick={() => tickShown(true)} sx={{ flex: 'none' }}>{t('Tick those shown')}</Button>
        <Button size="small" onClick={() => tickShown(false)} sx={{ flex: 'none' }}>{t('Untick those shown')}</Button>
      </Stack>
      <Box sx={{ height, overflowY: 'auto', overscrollBehaviorY: 'contain', border: 1, borderColor: 'divider', borderRadius: 1.5, p: 0.5 }}>
        {shownList.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ p: 1 }}>{pairList.length === 0 ? t('No table of concern on the source side.') : t('Nothing by these words.')}</Typography>}
        {shownList.slice(0, ROW_MAX).map((pair) => {
          const logical = pair.source.logical;
          const one = value[logical] ?? { isOn: false, target: '' };
          const target = targetBy.get(one.target);
          const info = pairChosenInfo(pair, one.target);
          return (
            // a grid of fixed columns: the tick, the source, the arrow, the target, how likely, a note
            <Box key={logical} sx={{ height: ROW_HEIGHT, display: 'grid', gridTemplateColumns: '28px minmax(0, 1fr) 18px minmax(0, 1fr) 54px 96px', alignItems: 'center', columnGap: 0.75, px: 0.5, borderRadius: 1, '&:hover': { bgcolor: 'action.hover' } }}>
              <Checkbox size="small" checked={Boolean(one.isOn && one.target)} disabled={!one.target} onChange={(event) => set(logical, { isOn: event.target.checked })} sx={{ p: 0.25 }} />
              <Box sx={{ minWidth: 0, display: 'flex', alignItems: 'baseline', gap: 0.75 }}>
                <Typography noWrap sx={{ fontSize: 13 }}><Highlight text={pair.source.name || logical} wordList={wordList} /></Typography>
                {pair.source.name && <Typography noWrap color="text.secondary" sx={{ fontSize: 11.5 }}><Highlight text={logical} wordList={wordList} /></Typography>}
              </Box>
              <EastOutlined sx={{ fontSize: 15, color: 'text.disabled' }} />
              <ButtonBase onClick={(event) => setPicking({ logical, anchor: event.currentTarget })} title={t('Choose the target table')}
                sx={{ minWidth: 0, height: 26, px: 0.75, justifyContent: 'flex-start', gap: 0.75, borderRadius: 1, border: 1, borderColor: 'divider', bgcolor: 'background.paper', textAlign: 'left', '&:hover': { borderColor: 'text.secondary' } }}>
                {target ? (
                  <>
                    <Typography noWrap sx={{ fontSize: 13, ...(target.isMade ? { fontStyle: 'italic' } : {}) }}><Highlight text={target.name || target.logical} wordList={wordList} /></Typography>
                    {target.name && target.logical && <Typography noWrap color="text.secondary" sx={{ fontSize: 11.5 }}><Highlight text={target.logical} wordList={wordList} /></Typography>}
                  </>
                ) : <Typography noWrap color="text.disabled" sx={{ fontSize: 12.5 }}>{t('no likely table: choose one')}</Typography>}
              </ButtonBase>
              <Box sx={{ display: 'flex', justifyContent: 'center' }}>{info && <SuggestScore score={info.score} reasonList={info.reasonList} />}</Box>
              <Typography noWrap color="text.secondary" sx={{ fontSize: 11.5 }}>{usedSet.has(logical) ? t('checked already') : ''}</Typography>
            </Box>
          );
        })}
        {shownList.length > ROW_MAX && <Typography variant="caption" color="text.secondary" component="div" sx={{ p: 0.75 }}>{t('{count} more: type to narrow', { count: shownList.length - ROW_MAX })}</Typography>}
      </Box>
      <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{t('{count} of {total} pairs ticked', { count: countOn, total: pairList.length })}</Typography>
      <Popover open={Boolean(picking)} anchorEl={picking?.anchor} onClose={() => setPicking(null)} anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}>
        {pickingPair && (
          <Box sx={{ p: 1.25, width: 420 }}>
            <Autocomplete size="small" autoHighlight openOnFocus options={pairTargetOptionList(pickingPair, targetTableList)} value={null}
              groupBy={(option) => (option.isCandidate ? t('Likely') : t('Every table of concern'))}
              getOptionLabel={(option) => `${option.name || option.logical} ${option.logical}`} isOptionEqualToValue={(option, chosen) => option.logical === chosen.logical}
              onChange={(event, next) => { if (next) { set(pickingPair.source.logical, { target: next.logical, isOn: true }); setPicking(null); } }}
              renderOption={(props, option) => {
                const { key, ...rest } = props;
                return (
                  <Box component="li" key={key} {...rest} sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75, fontSize: 13, py: '3px !important' }}>
                    <Box component="span" sx={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{option.name || option.logical}</Box>
                    <Box component="span" sx={{ color: 'text.secondary', fontSize: 11.5, flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{option.name ? option.logical : ''}</Box>
                    {option.isCandidate && <SuggestScore score={option.score} reasonList={option.reasonList} />}
                  </Box>
                );
              }}
              renderInput={(params) => <TextField {...params} autoFocus placeholder={t('A name or a logical name')} />} slotProps={{ listbox: { sx: { maxHeight: 280 } } }} />
            {/* not a table of the target yet: what the caller makes of the source */}
            {targetMakeList.length > 0 && (
              <Stack spacing={0.5} sx={{ mt: 1 }}>
                {targetMakeList.map((made) => (
                  <Button key={made.id} size="small" variant={value[pickingPair.source.logical]?.target === made.id ? 'outlined' : 'text'} title={made.description}
                    onClick={() => { set(pickingPair.source.logical, { target: made.id, isOn: true }); setPicking(null); }} sx={{ justifyContent: 'flex-start', textTransform: 'none' }}>{made.label}</Button>
                ))}
              </Stack>
            )}
            <Stack direction="row" sx={{ mt: 1, justifyContent: 'space-between' }}>
              <Button size="small" color="inherit" onClick={() => { set(pickingPair.source.logical, { target: '', isOn: false }); setPicking(null); }}>{t('No target')}</Button>
              <Button size="small" onClick={() => setPicking(null)}>{t('Close')}</Button>
            </Stack>
          </Box>
        )}
      </Popover>
    </Stack>
  );
}
