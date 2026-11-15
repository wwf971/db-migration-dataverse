import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import InputAdornment from '@mui/material/InputAdornment';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import { ActionButton, FormDialog, SelectField, timeShort } from '../components/index.jsx';
import { ReorderTable } from '../components/ReorderTable.jsx';
import { language, t } from '../i18n.js';
import { store } from '../store.js';

const TITLE = 'Export: option sets as Excel';
const SCAN = 'scan-choice-list';
// the columns of where a set is used: only a version scanned with table columns fills them
const USAGE_COLUMNS = ['usageTable', 'usageColumn'];
const KINDS_OF_SCOPE = { global: ['global'], all: ['global', 'local'] };
const versionKeyOf = (one) => `${one.itemKey}:${one.versionId}`;

// the words for the parameters of an option-set scan, as the scan's own menu says them
export function scanLabel({ scope, columns }) {
  return `${scope === 'all' ? 'Global and local' : 'Global only'}, ${columns ? 'with table columns' : 'without table columns'}`;
}
// checkboxes of a group, close together
const CHECK_SX = { py: 0.5 };
// the same rules as file_name_check of the backend, so a name is refused before anything runs
const FILE_NAME_MAX = 150;
const FILE_NAME_RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;

// extension: what the name ends with, added when it does not (the ER diagram export says .html)
export function fileNameProblem(name, extension = '.xlsx') {
  const text = name.trim();
  if (!text) return 'Enter a file name.';
  const full = text.toLowerCase().endsWith(extension) ? text : `${text}${extension}`;
  const stem = full.slice(0, -extension.length);
  // eslint-disable-next-line no-control-regex
  if (/[<>:"/\\|?*\u0000-\u001f]/.test(full)) return 'A file name cannot contain < > : " / \\ | ? * or control characters.';
  if (!stem || stem.replace(/[ .]+$/, '') !== stem) return 'A file name cannot end with a dot or space.';
  if (FILE_NAME_RESERVED.test(stem.split('.')[0].trim())) return 'This name is reserved by Windows.';
  if (full.length > FILE_NAME_MAX) return extension === '.xlsx' ? 'A file name can have at most 150 characters, including .xlsx.' : 'A file name can have at most 150 characters, including its extension.';
  return '';
}

function fileNameDefault(database) {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, '0');
  return `option-sets-${database}-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
}

async function downloadExcel(exportId) {
  const file = await store.call('option-set-excel/download', { exportId });
  const bytes = Uint8Array.from(atob(file.base64), (char) => char.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: file.mimeType }));
  const link = document.createElement('a');
  link.href = url;
  link.download = file.fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

const ExcelResult = observer(function ExcelResult({ data }) {
  return (
    <Stack spacing={1}>
      <Typography variant="body2">{t('{count} option sets · {rows} Excel rows', { count: data.optionSetCount, rows: data.rowCount })}</Typography>
      <Typography variant="caption" color="text.secondary">{t('Source version: {version} · read {time}', { version: data.version, time: timeShort(data.timeRead) })}
        {data.scan ? ` · ${t(scanLabel(data.scan))}` : ''}</Typography>
      <Stack direction="row">
        <ActionButton icon={<FileDownloadOutlined />} busyKey={`excel-download:${data.exportId}`}
          onClick={() => store.run(`excel-download:${data.exportId}`, () => downloadExcel(data.exportId))}>{t('Download Excel')}</ActionButton>
      </Stack>
    </Stack>
  );
});

const ExcelDialog = observer(function ExcelDialog({ database, onClose }) {
  const [input, setInput] = useState(null);
  const [error, setError] = useState('');
  const [versionKey, setVersionKey] = useState('');
  const [refresh, setRefresh] = useState(false);
  const [locale, setLocale] = useState(language.code);
  const [order, setOrder] = useState([]);
  const [selected, setSelected] = useState([]);
  const [kinds, setKinds] = useState(['global', 'local']);
  const [excludeBoolean, setExcludeBoolean] = useState(true);
  const [fileName, setFileName] = useState(() => fileNameDefault(database));
  const fileNameError = fileNameProblem(fileName);
  const versionList = input?.versionList || [];
  const chosen = versionList.find((one) => versionKeyOf(one) === versionKey);
  const needsColumns = selected.some((id) => USAGE_COLUMNS.includes(id));
  // a saved version holds what it was scanned with; a scan made now reads what the export asks for
  const kindsAllowed = refresh || !chosen ? KINDS_OF_SCOPE.all : KINDS_OF_SCOPE[chosen.scope];
  const kindsUsed = kinds.filter((kind) => kindsAllowed.includes(kind));
  const scanNow = { scope: kindsUsed.includes('local') ? 'all' : 'global', columns: needsColumns };
  const isColumnsMissing = !refresh && chosen && needsColumns && !chosen.columns;
  const busyKey = refresh ? `scan:${database}:${SCAN}` : `excel-export:${database}`;
  const busy = Boolean(store.busy[busyKey]);
  const chooseVersion = (one) => {
    setVersionKey(versionKeyOf(one));
    setKinds(KINDS_OF_SCOPE[one.scope]);
  };
  useEffect(() => {
    let active = true;
    store.call('option-set-excel/input', { id: database }).then((data) => {
      if (!active) return;
      setInput(data);
      const newest = data.versionList[0];
      if (newest) chooseVersion(newest);
      setOrder(data.columnList.map((one) => one.id));
      // "Used in" is chosen at first only when the newest version can fill it
      setSelected(data.columnList.map((one) => one.id).filter((id) => !USAGE_COLUMNS.includes(id) || newest?.columns));
    }).catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [database]);
  const toggle = (list, id, checked) => checked ? [...list, id] : list.filter((one) => one !== id);
  const submit = () => store.run(busyKey, async () => {
    setError('');
    const reply = await store.messageSend('database.option-sets.export', `/database/${database}`,
      { ...(refresh ? {} : { itemKey: chosen.itemKey, version: chosen.versionId }), refresh, language: locale,
        columns: order.filter((id) => selected.includes(id)), kinds: kindsUsed, excludeBoolean, fileName: fileName.trim() }, TITLE);
    await store.refresh();
    if (!reply || reply.status !== 'ok') {
      setError(t('Export failed. See Activity for details.'));
      return;
    }
    const result = reply.content.find((block) => block.name === 'option-set-excel')?.data;
    if (!result) throw new Error(t('The export returned no file.'));
    await downloadExcel(result.exportId);
    onClose();
  });
  return (
    <FormDialog title={t(TITLE)} width="md" onClose={onClose} isCloseDisabled={busy}
      lead={t('Choose a saved scan version. No database connection is used unless you choose to scan again first.')}
      busyKey={busyKey} actionLabel={t('Export Excel')} actionIcon={<FileDownloadOutlined />} onAction={submit}
      isDisabled={!input || !selected.length || !kindsUsed.length || Boolean(fileNameError) || (refresh ? !input.canScan : !chosen || isColumnsMissing)}>
      {error && <Alert severity="error">{error}</Alert>}
      {!input && !error && <Typography>{t('Reading…')}</Typography>}
      {input && <>
        {!versionList.length && <Alert severity="info">{t('No option-set scan is saved yet. Tick “Scan again first”, or scan the option sets from the page of the database.')}</Alert>}
        <SelectField label={t('Saved scan version')} value={versionKey} disabled={busy || refresh || !versionList.length}
          onChange={(key) => chooseVersion(versionList.find((one) => versionKeyOf(one) === key))}
          optionList={versionList.map((one) => ({ value: versionKeyOf(one), disabled: needsColumns && !one.columns,
            label: t('{time} · {version} · {scan}', { time: timeShort(one.time), version: one.versionId, scan: t(scanLabel(one)) }) }))} />
        {isColumnsMissing && <Alert severity="warning">{t('This version was scanned without table columns, so it cannot fill “Used in”. Choose a version with table columns, tick “Scan again first”, or leave out “Used in”.')}</Alert>}
        {/* in a box, so the checkbox keeps its offset and lines up with the fields */}
        <Box><FormControlLabel label={t('Scan again first and export the new version (may take several minutes)')}
          control={<Checkbox checked={refresh} disabled={busy || !input.canScan} onChange={(event) => setRefresh(event.target.checked)} />} /></Box>
        {refresh && <Typography variant="caption" color="text.secondary" sx={{ mt: '-8px !important' }}>{t('The scan reads what this export needs: {scan}.', { scan: t(scanLabel(scanNow)) })}</Typography>}
        <SelectField label={t('Excel language')} value={locale} onChange={setLocale} disabled={busy}
          optionList={[{ value: 'en', label: 'English' }, { value: 'ja', label: '\u65e5\u672c\u8a9e' }]}
          helperText={t('Labels use the selected language when saved in the scan; otherwise the original label is kept.')} />
        <Box component="fieldset" sx={{ border: 0, m: 0, p: 0, minWidth: 0 }}>
          <Typography component="legend" variant="subtitle2" sx={{ p: 0, mb: 0.25 }}>{t('Option sets to include')}</Typography>
          <Stack direction="row" spacing={2} useFlexGap>
            {['global', 'local'].map((kind) => <FormControlLabel key={kind} label={t(kind)}
              control={<Checkbox sx={CHECK_SX} checked={kindsUsed.includes(kind)} disabled={busy || !kindsAllowed.includes(kind)} onChange={(event) => setKinds(toggle(kindsUsed, kind, event.target.checked))} />} />)}
          </Stack>
          <FormControlLabel sx={{ alignItems: 'flex-start' }}
            control={<Checkbox sx={CHECK_SX} checked={excludeBoolean} disabled={busy} onChange={(event) => setExcludeBoolean(event.target.checked)} />}
            label={<Box sx={{ pt: '4px' }}>
              <Typography>{t('Exclude Yes/No (two-option) option sets')}</Typography>
              <Typography variant="caption" color="text.secondary" component="div">{t('Scans that read every table record which sets are Yes/No. Others are judged by having exactly the values 0 and 1 (statecode is kept).')}</Typography>
            </Box>} />
        </Box>
        <Typography variant="subtitle2">{t('Columns, in Excel order')}</Typography>
        <ReorderTable rowList={order.map((id) => input.columnList.find((one) => one.id === id))} rowKey={(row) => row.id}
          disabled={busy} labelOf={(row) => t(row.label)} onReorder={(next) => setOrder(next.map((row) => row.id))}
          columnList={[
            { key: 'selected', title: 'Include', render: (row) => <Checkbox size="small" checked={selected.includes(row.id)} disabled={busy}
              slotProps={{ input: { 'aria-label': t('Include {name}', { name: t(row.label) }) } }}
              onChange={(event) => setSelected(toggle(selected, row.id, event.target.checked))} sx={{ p: 0.25 }} /> },
            { key: 'label', title: 'Column', render: (row) => t(row.label) },
          ]} />
        <Typography variant="caption" color="text.secondary">{t('Global sets come first, then local sets. Cells wrap to fit; long sets continue on additional rows to respect Excel’s row-height limit.')}
          {' '}{t('“Used in” needs a version scanned with table columns.')}</Typography>
        <TextField label={t('File name')} value={fileName} disabled={busy} onChange={(event) => setFileName(event.target.value)}
          error={Boolean(fileNameError)} helperText={fileNameError ? t(fileNameError) : t('The name of the downloaded file.')}
          slotProps={{ input: { endAdornment: /\.xlsx$/i.test(fileName.trim()) ? undefined : <InputAdornment position="end">.xlsx</InputAdornment> } }} />
      </>}
    </FormDialog>
  );
});

export const optionSetExcel = {
  id: 'option-set-excel',
  actions: [{ id: 'database.option-sets.export', resource: 'database', slot: 'option-sets', label: 'Export as Excel', dialog: 'option-set-excel', icon: <FileDownloadOutlined /> }],
  dialogs: { 'option-set-excel': ExcelDialog },
  messageComponents: { 'option-set-excel': ExcelResult },
};
