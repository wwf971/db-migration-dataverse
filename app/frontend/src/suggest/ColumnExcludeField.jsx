// The columns left out when the columns of two tables are matched (doc/dmt_impl_suggest.md#columns):
// names as tags, a logical name or a display name each, added by typing and taken away by their
// cross, with the button giving the default back. The value is the caller's (a form, a setting).
//
//   <ColumnExcludeField valueList onChange defaultList columnList? label? helperText? isDisabled? />
//     columnList   [{ logical, name }]: columns to offer while typing, and the display name shown
//                  beside a logical name (作成者 beside createdby)
import Autocomplete from '@mui/material/Autocomplete';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import RestoreOutlined from '@mui/icons-material/RestoreOutlined';
import { t } from '../i18n.js';
import { ActionButton } from '@wwf971/react-comp-misc/mui';

const sameList = (one, two) => one.length === two.length && one.every((value, index) => value === two[index]);

export function ColumnExcludeField({ valueList, onChange, defaultList = [], columnList = [], label = 'Columns left out', helperText, isDisabled = false }) {
  const nameOf = (word) => columnList.find((column) => column.logical === word)?.name ?? '';
  const optionList = [...new Set(columnList.map((column) => column.logical))].filter((logical) => !valueList.includes(logical));
  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
      <Autocomplete multiple freeSolo size="small" disabled={isDisabled} options={optionList} value={valueList} sx={{ flex: 1, minWidth: 0 }}
        onChange={(event, next) => onChange([...new Set(next.map((one) => String(one).trim()).filter(Boolean))])}
        getOptionLabel={(option) => (nameOf(option) ? `${nameOf(option)} (${option})` : option)}
        renderValue={(value, getItemProps) => value.map((option, index) => {
          const { key, ...itemProps } = getItemProps({ index });
          return <Chip key={key} size="small" label={nameOf(option) ? `${nameOf(option)} (${option})` : option} {...itemProps} sx={{ height: 22, fontSize: 12 }} />;
        })}
        renderInput={(params) => <TextField {...params} label={t(label)} helperText={helperText} placeholder={valueList.length ? '' : t('a logical name or a display name, then Enter')} slotProps={{ inputLabel: { shrink: true } }} />} />
      <ActionButton size="small" icon={<RestoreOutlined />} disabled={isDisabled || sameList(valueList, defaultList)} disabledWhy={t(isDisabled ? 'The columns are not matched: none is left out.' : 'These are the defaults already.')} onClick={() => onChange([...defaultList])} sx={{ flex: 'none', mt: 0.25 }}>{t('Restore the default')}</ActionButton>
    </Stack>
  );
}
