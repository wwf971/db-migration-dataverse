// The scope a view is narrowed by (doc/dmt_core_scope.md#narrowing-a-view): a chip in the bar of the
// view, saying what is drawn (every table, or a scope with how many of how many), opening a panel that
// chooses it: no scope, a scope, or some of its groups (Members:{Masters,Ledgers}). A view of tables
// takes a table scope, a view of option sets alone an option set scope; the chip is filled while a
// scope narrows the view, so a narrowed drawing is never taken for the whole.
//
//   <ScopeViewChip type holderList value onChange label? countText? selected? isLoading? disabled? disabledWhy? />
//     type         table | choice: the scopes offered
//     holderList   [{ holder, label, scopeList, path? }]: whose scopes are offered (a database, a check plan)
//     value        { holder, scope, groupList? } | null
//     label        what the chip is about, when a view has several (Source tables)
//     countText    how many are drawn of how many (6/36)
//     selected     what scope/select answered of the scope (missingCount, warningList), said in the panel
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Checkbox from '@mui/material/Checkbox';
import Divider from '@mui/material/Divider';
import Popover from '@mui/material/Popover';
import Radio from '@mui/material/Radio';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import FilterAltOutlined from '@mui/icons-material/FilterAltOutlined';
import { BarChip } from '@wwf971/react-comp-misc/mui';
import { SteadyText } from '@wwf971/react-comp-misc/mui/SteadyText.jsx';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { scopeViewChipText, scopeViewRefSame } from './scope-view.js';

export const ScopeViewChip = observer(function ScopeViewChip({ type = 'table', holderList = [], value, onChange, label = '', countText = '', selected = null, isLoading = false, disabled = false, disabledWhy }) {
  // where the panel opened, kept while it is open: ticking a group changes the words of the chip, and so its
  // width; a panel anchored to the chip would move sideways with it at every tick
  const [anchor, setAnchor] = useState(null);
  const offerList = holderList.map((holder) => ({ ...holder, scopeList: (holder.scopeList ?? []).filter((one) => one.type === type) }));
  const offerCount = offerList.reduce((sum, holder) => sum + holder.scopeList.length, 0);
  const chipText = scopeViewChipText(value, holderList, { type, count: countText, word: t });
  const what = t(type === 'choice' ? 'The option sets drawn' : 'The tables drawn');
  const choose = (ref) => onChange(ref);
  return (
    <>
      <BarChip icon={<FilterAltOutlined sx={{ fontSize: 15 }} />} label={label ? `${t(label)}: ${chipText}` : chipText} isActive={Boolean(value?.scope)} isBusy={isLoading}
        title={`${label ? `${t(label)} · ` : ''}${what}: ${t('a scope narrows them')}`} disabled={disabled} disabledWhy={disabledWhy} onClick={(event) => { const rect = event.currentTarget.getBoundingClientRect(); setAnchor({ top: rect.bottom, left: rect.left }); }} maxWidth={label ? 440 : 320} />
      <Popover open={Boolean(anchor)} anchorReference="anchorPosition" anchorPosition={anchor ?? undefined} onClose={() => setAnchor(null)} transformOrigin={{ vertical: 'top', horizontal: 'left' }}
        slotProps={{ paper: { sx: { width: 340, maxHeight: 460, display: 'flex', flexDirection: 'column', mt: 0.5 } } }}>
        <Box sx={{ px: 1.75, pt: 1.5, pb: 1, flex: 'none' }}>
          <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>{label ? t(label) : what}</Typography>
          <Typography variant="caption" color="text.secondary" component="div">
            {t(type === 'choice' ? 'Only the option sets of the scope chosen are drawn.' : 'Only the tables of the scope chosen are drawn; a lookup leaving it is drawn as the table it reaches.')}
          </Typography>
        </Box>
        <Divider />
        <Box role="radiogroup" sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', py: 0.5 }}>
          <ScopeRow isChosen={!value?.scope} title={t(type === 'choice' ? 'Every option set' : 'Every table')} sub={t('no scope')} onClick={() => choose(null)} />
          {offerList.filter((holder) => holder.scopeList.length).map((holder) => (
            <Box key={holder.holder}>
              {offerList.length > 1 && <Typography variant="caption" color="text.secondary" component="div" sx={{ px: 1.75, pt: 1, fontWeight: 600 }}>{holder.label}</Typography>}
              {holder.scopeList.map((scope) => {
                const ref = { holder: holder.holder, scope: scope.id };
                const isThis = value?.scope === scope.id && (value?.holder ?? holder.holder) === holder.holder;
                const groupIdList = isThis ? value.groupList ?? [] : [];
                // a group ticked chooses the scope with it; every group unticked, the whole scope
                const groupToggle = (groupId) => {
                  const next = groupIdList.includes(groupId) ? groupIdList.filter((one) => one !== groupId) : [...groupIdList, groupId];
                  choose({ ...ref, ...(next.length ? { groupList: next } : {}) });
                };
                return (
                  <Box key={scope.id}>
                    <ScopeRow isChosen={isThis} title={scope.name} sub={groupIdList.length ? t('{count} of its groups', { count: groupIdList.length }) : t('{count} items', { count: scope.itemCount ?? 0 })} onClick={() => choose(ref)} />
                    {(scope.groupList ?? []).map((group) => (
                      <ButtonBase key={group.id} onClick={() => groupToggle(group.id)} sx={{ display: 'flex', width: '100%', justifyContent: 'flex-start', gap: 0.5, pl: 4.5, pr: 1.75, py: 0.125, textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
                        <Checkbox size="small" checked={groupIdList.includes(group.id)} tabIndex={-1} sx={{ p: 0.5 }} />
                        <Typography sx={{ fontSize: 13, flex: 1, minWidth: 0 }} noWrap>{group.name}</Typography>
                        <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{group.itemCount ?? 0}</Typography>
                      </ButtonBase>
                    ))}
                  </Box>
                );
              })}
            </Box>
          ))}
          {offerCount === 0 && (
            <Typography variant="body2" color="text.secondary" sx={{ px: 1.75, py: 1 }}>
              {t(type === 'choice' ? 'There is no option set scope to narrow it by yet.' : 'There is no table scope to narrow it by yet.')}
            </Typography>
          )}
        </Box>
        <Divider />
        {/* what the scope finds: how many are drawn, what of it finds nothing; and where scopes are made */}
        <Box sx={{ px: 1.75, py: 1, flex: 'none' }}>
          {value?.scope && countText && <Typography variant="caption" component="div">{t('{count} drawn', { count: countText })}</Typography>}
          {value?.scope && selected?.missingCount > 0 && (
            <Typography variant="caption" color="warning.main" component="div">{t('{count} items of the scope find nothing in what was read', { count: selected.missingCount })}</Typography>
          )}
          {holderList.filter((holder) => holder.path).slice(0, 1).map((holder) => (
            <ButtonBase key={holder.holder} onClick={() => { setAnchor(null); store.go(holder.path); }} sx={{ mt: 0.25, fontSize: 12.5, color: 'primary.main', '&:hover': { textDecoration: 'underline' } }}>
              {t('Make or change scopes on the page of {name}…', { name: holder.label })}
            </ButtonBase>
          ))}
        </Box>
      </Popover>
    </>
  );
});

// one answer of the panel: a round mark, the name, a line under it (a scope chosen with some of its
// groups is chosen: its ticked groups say which)
function ScopeRow({ isChosen, title, sub, onClick }) {
  return (
    <ButtonBase role="radio" aria-checked={isChosen} onClick={onClick} sx={{ display: 'flex', width: '100%', justifyContent: 'flex-start', alignItems: 'center', gap: 0.75, px: 1.25, py: 0.375, textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
      <Radio size="small" checked={isChosen} tabIndex={-1} sx={{ p: 0.5 }} />
      <Stack sx={{ minWidth: 0, flex: 1 }}>
        <Typography component="div" sx={{ fontSize: 13.5, display: 'flex', minWidth: 0 }}><SteadyText isBold={isChosen}>{title}</SteadyText></Typography>
        <Typography variant="caption" color="text.secondary" noWrap>{sub}</Typography>
      </Stack>
    </ButtonBase>
  );
}

// What a scope selects of a database, for a view filtering what it draws (scope/select): { selected:
// { logicalList, logicalSet, text, missingCount, warningList } | null, isLoading }. Asked again when
// the scope or the database changes; nothing without a scope
export function useScopeSelect(ref, database = '') {
  const [state, setState] = useState({ key: '', selected: null, isLoading: false });
  const key = ref?.scope ? JSON.stringify([ref.holder, ref.scope, [...(ref.groupList ?? [])].sort(), database, store.refreshCount]) : '';
  useEffect(() => {
    if (!key) { setState({ key: '', selected: null, isLoading: false }); return undefined; }
    let isLive = true;
    setState((old) => ({ ...old, isLoading: true }));
    store.call('scope/select', { ref, ...(database ? { database } : {}) })
      .then((out) => { if (isLive) setState({ key, selected: { ...out, logicalSet: new Set(out.logicalList) }, isLoading: false }); })
      .catch((error) => { if (isLive) setState({ key, selected: { logicalList: [], logicalSet: new Set(), error: error.message }, isLoading: false }); });
    return () => { isLive = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return { selected: key ? state.selected : null, isLoading: state.isLoading };
}

export { scopeViewRefSame };
