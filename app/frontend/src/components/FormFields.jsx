import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemText from '@mui/material/ListItemText';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import { isApp } from '../api.js';
import { t } from '../i18n.js';

export function FolderField({ label, value, onChange, placeholder, helperText }) {
  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
      <TextField label={label} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} helperText={helperText} />
      {isApp() && <Button sx={{ flex: 'none' }} startIcon={<FolderOpenOutlined />} onClick={async () => { const picked = (await window.dmtApp.folderPick()).data?.path; if (picked) onChange(picked); }}>{t('Choose…')}</Button>}
    </Stack>
  );
}

// the name a resource gets when none is typed: its kind and a number no other has, as the backend
// gives it (dmt/util/ids.py name_default). Shown in grey in the field, and sent when it is left empty
export function nameDefault(word, list) {
  const taken = new Set(list.map((one) => one.name));
  let count = taken.size + 1;
  while (taken.has(`${t(word)} ${count}`)) count += 1;
  return `${t(word)} ${count}`;
}

export function NameField({ value, onChange, placeholder, autoFocus = true }) {
  return <TextField autoFocus={autoFocus} label={t('Name')} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} slotProps={{ inputLabel: { shrink: true } }} />;
}

export function CheckList({ optionList, valueList, onChange, empty }) {
  const toggle = (value) => onChange(valueList.includes(value) ? valueList.filter((one) => one !== value) : [...valueList, value]);
  if (optionList.length === 0) return <Typography variant="body2" color="text.secondary">{empty}</Typography>;
  return (
    <List dense disablePadding sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, maxHeight: 260, overflowY: 'auto', p: 0.5 }}>
      {optionList.map((one) => (
        <ListItemButton key={one.value} onClick={() => toggle(one.value)} sx={{ py: 0.25, gap: 1 }}>
          <Checkbox size="small" edge="start" tabIndex={-1} disableRipple checked={valueList.includes(one.value)} sx={{ p: 0.5 }} />
          <ListItemText primary={one.label} secondary={one.note} slotProps={{ primary: { noWrap: true, sx: { fontSize: 13 } }, secondary: { noWrap: true, sx: { fontSize: 11.5 } } }} />
        </ListItemButton>
      ))}
    </List>
  );
}
