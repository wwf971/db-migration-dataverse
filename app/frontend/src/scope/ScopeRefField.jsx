// A field choosing a scope, and the groups of it (doc/dmt_core_scope.md#groups): what a parameter of a
// check plan takes its tables or option sets of concern from, what a migration order is computed for.
// The scope is chosen first; when it has groups, they are chosen beside it in the same row (none
// ticked: the whole scope), and the reference reads under the field as it is written:
// Members:{Masters,Ledgers}.
//
//   <ScopeRefField label type value onChange holderList emptyLabel isDerivedOffered? helperText? />
//     value        { holder, scope, groupList? } | { from: tables, kind } | null
//     holderList   [{ holder, label, scopeList }]: the holders whose scopes are offered, each scope as
//                  the backend describes it ({ id, name, type, itemCount, groupList })
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { SelectField } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { scopeGroupNameList, scopeOfRef, scopeOptionListBuild, scopeRefKeyOf, scopeRefOfKey, scopeRefText } from './scope-data.js';

export function ScopeRefField({ label, type, value, onChange, holderList = [], emptyLabel, isDerivedOffered = false, helperText, disabled = false }) {
  const optionList = scopeOptionListBuild({ type, holderList, isDerivedOffered, word: t });
  const found = scopeOfRef(value, holderList);
  const groupList = found?.scope.groupList ?? [];
  const groupIdList = (value?.groupList ?? []).filter((id) => groupList.some((one) => one.id === id));
  const key = scopeRefKeyOf(value);
  // a scope that is gone stays said in the field, so it is seen and chosen again
  const isGone = Boolean(value?.scope) && !found;
  const refText = found ? scopeRefText(found.scope.name, scopeGroupNameList(found.scope, groupIdList)) : '';
  return (
    <Box>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'flex-start' }}>
        <SelectField label={label} value={isGone ? '' : key} disabled={disabled} emptyLabel={isGone ? t('a scope that is gone: choose again') : emptyLabel} optionList={optionList} sx={{ flex: 1, minWidth: 0 }}
          onChange={(next) => onChange(scopeRefOfKey(next))} />
        {groupList.length > 0 && (
          <TextField select label={t('Groups')} value={groupIdList} disabled={disabled} sx={{ width: 230, flex: 'none' }}
            onChange={(event) => onChange({ holder: found.holder, scope: found.scope.id, ...(event.target.value.length ? { groupList: event.target.value } : {}) })}
            slotProps={{ inputLabel: { shrink: true }, select: { multiple: true, displayEmpty: true,
              renderValue: (chosen) => (chosen.length ? scopeGroupNameList(found.scope, chosen).join(', ') : <Typography component="span" variant="inherit" color="text.secondary">{t('all of it')}</Typography>) } }}>
            {groupList.map((group) => (
              <MenuItem key={group.id} value={group.id} sx={{ py: 0.25 }}>
                <Checkbox size="small" checked={groupIdList.includes(group.id)} sx={{ p: 0.5, mr: 0.5 }} />
                <Box component="span" sx={{ flex: 1, minWidth: 0 }}>{group.name}</Box>
                <Typography component="span" variant="caption" color="text.secondary" sx={{ ml: 1.5, fontVariantNumeric: 'tabular-nums' }}>{group.itemCount}</Typography>
              </MenuItem>
            ))}
          </TextField>
        )}
      </Stack>
      {/* one line whatever is chosen, so the form keeps its height */}
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5, minHeight: 18 }}>
        {refText ? t('Named {text}', { text: refText }) : helperText ?? ''}
      </Typography>
    </Box>
  );
}
