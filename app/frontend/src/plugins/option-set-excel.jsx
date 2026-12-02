import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import { ActionButton, FormDialog, SelectField, timeShort } from '@wwf971/react-comp-misc/mui';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { language, t } from '../i18n.js';
import { store } from '../store.js';
import { ExcelLanguageField, ExportFileNameField, exportFileDownload, fileNameProblem } from './export-file.jsx';
import { ScopeRefField } from '../scope/ScopeRefField.jsx';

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
function fileNameDefault(database) {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, '0');
  return `option-sets-${database}-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
}

const downloadExcel = (exportId) => exportFileDownload('option-set-excel/download', exportId);

const ExcelResult = observer(function ExcelResult({ data }) {
  return (
    <Stack spacing={1}>
      <Typography variant="body2">{t('{count} option sets · {rows} Excel rows', { count: data.optionSetCount, rows: data.rowCount })}</Typography>
      {data.choiceScope && <Typography variant="caption" color="text.secondary" component="div">{t('Narrowed to the scope {name}: {count} of {total} option sets', { name: data.choiceScope.text, count: data.choiceScope.count, total: data.choiceScope.total })}</Typography>}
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
  // an option set scope narrowing the sheet to its option sets (none: every one of the version)
  const [scopeList, setScopeList] = useState([]);
  const [choiceScope, setChoiceScope] = useState(null);
  useEffect(() => { store.call('scope/list', { holder: database }).then((out) => setScopeList(out.scopeList ?? [])).catch(() => setScopeList([])); }, [database]);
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
        columns: order.filter((id) => selected.includes(id)), kinds: kindsUsed, excludeBoolean, fileName: fileName.trim(), ...(choiceScope?.scope ? { choiceScope } : {}) }, TITLE);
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
      isDisabled={!input || !selected.length || !kindsUsed.length || Boolean(fileNameError) || (refresh ? !input.canScan : !chosen || isColumnsMissing)}
      actionWhy={!input ? t('Reading…') : !selected.length ? t('Include at least one column.') : !kindsUsed.length ? t('Include global or local option sets.') : fileNameError ? t('The name of the file is not right yet.')
        : refresh && !input.canScan ? t('The database is reached by no connection yet: bind one on its page.') : !chosen ? t('Choose a saved scan version first.') : t('This version cannot fill “Used in”: choose another, or leave the column out.')}>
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
        <ExcelLanguageField value={locale} onChange={setLocale} disabled={busy}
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
        <ScopeRefField label={t('Option sets exported')} type="choice" value={choiceScope} onChange={setChoiceScope} disabled={busy} emptyLabel={t('Every option set of the version')}
          holderList={[{ holder: database, label: t('the database'), scopeList }]} helperText={t('An option set scope of the database narrows the sheet to its option sets.')} />
        <ExportFileNameField value={fileName} onChange={setFileName} disabled={busy} />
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
