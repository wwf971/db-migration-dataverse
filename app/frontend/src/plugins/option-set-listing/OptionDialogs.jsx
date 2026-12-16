// The form of the plugin Option set listing: an option set scan result written as an Excel workbook (which scan
// result, chosen among what is found in the workspace or loaded from a file, each version of it a choice; its
// language, its rows, its columns in order, an option set scope narrowing it). Nothing is read from a database.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { ExportIcon, FormDialog } from '@wwf971/react-comp-misc/mui';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { isApp } from '../../api.js';
import { language, t } from '../../i18n.js';
import { ItemSelectField, itemChoiceOf } from '../../kind/ItemSelectField.jsx';
import { choiceScanLabel } from '../../kind/core-word.js';
import { ScopeRefField } from '../../scope/ScopeRefField.jsx';
import { store } from '../../store.js';
import { ExcelLanguageField, ExportFileNameField, fileNameOf, fileNameProblem } from '../export-file.jsx';
import { COLUMN_LIST, KINDS_OF_SCOPE, TYPE_OPTION_SET_SCAN, USAGE_COLUMNS, optionWorkbookWrite, pluginRef } from './option-act.js';

const TITLE = 'Export: option sets as Excel';
// checkboxes of a group, close together
const CHECK_SX = { py: 0.5 };
// a scan result saying nothing of its scan was read before a scan had parameters: the global sets, without columns
const SCAN_DEFAULT = { scope: 'global', columns: false };

function fileNameDefault(word) {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, '0');
  return fileNameOf(`option-sets-${word}-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`, 'option-sets');
}

// database: the database whose page the form was opened from (its scan result is chosen at first); scan: what is
// chosen at first instead (a row of the page of the plugin it was opened from)
const OptionWorkbook = observer(function OptionWorkbook({ database = '', scan: scanFirst = null, onClose }) {
  const [foundList, setFoundList] = useState(null);
  const [scanRef, setScanRef] = useState(scanFirst);
  const [error, setError] = useState('');
  const [locale, setLocale] = useState(language.code);
  const [order, setOrder] = useState(COLUMN_LIST.map((one) => one.id));
  const [selected, setSelected] = useState(null);
  const [kinds, setKinds] = useState(['global', 'local']);
  const [excludeBoolean, setExcludeBoolean] = useState(true);
  const [fileName, setFileName] = useState(() => fileNameDefault(database || 'scan'));
  // an option set scope narrowing the sheet to its option sets (none: every one of the scan result)
  const [holder, setHolder] = useState(null);
  const [choiceScope, setChoiceScope] = useState(null);
  const holderId = scanRef?.resource.kind === 'database' ? scanRef.resource.id : '';
  useEffect(() => {
    setChoiceScope(null);
    if (!holderId) { setHolder(null); return undefined; }
    let isCurrent = true;
    store.call('scope/list', { holder: holderId }).then((out) => { if (isCurrent) setHolder({ holder: holderId, label: out.holder?.name ?? t('the database'), scopeList: out.scopeList ?? [] }); }).catch(() => { if (isCurrent) setHolder(null); });
    return () => { isCurrent = false; };
  }, [holderId]);
  // what the scan result chosen holds: what it was scanned with
  const scanOf = (found, version) => version?.scan ?? found?.summary?.scan ?? SCAN_DEFAULT;
  const chosen = itemChoiceOf(foundList, scanRef);
  const scan = chosen ? scanOf(chosen.found, chosen.version) : null;
  const columnsChosen = selected ?? COLUMN_LIST.map((one) => one.id).filter((id) => !USAGE_COLUMNS.includes(id) || scan?.columns);
  const needsColumns = columnsChosen.some((id) => USAGE_COLUMNS.includes(id));
  const kindsAllowed = scan ? KINDS_OF_SCOPE[scan.scope] : KINDS_OF_SCOPE.all;
  const kindsUsed = kinds.filter((kind) => kindsAllowed.includes(kind));
  const isColumnsMissing = Boolean(scan) && needsColumns && !scan.columns;
  const fileNameError = isApp() ? '' : fileNameProblem(fileName);
  const busyKey = 'option-workbook';
  const busy = Boolean(store.busy[busyKey]);
  const toggle = (list, id, checked) => (checked ? [...list, id] : list.filter((one) => one !== id));
  const submit = () => store.run(busyKey, async () => {
    setError('');
    try {
      const full = fileName.trim().toLowerCase().endsWith('.xlsx') ? fileName.trim() : `${fileName.trim()}.xlsx`;
      const out = await optionWorkbookWrite(scanRef, { param: { language: locale, columns: order.filter((id) => columnsChosen.includes(id)), kinds: kindsUsed, excludeBoolean }, scope: choiceScope, fileName: full,
        title: t('Export as Excel'), filterName: t('Excel workbook') });
      if (!out) return;
      await store.refresh();
      store.noticeSet('success', 'The Excel workbook was written.');
      onClose();
    } catch (problem) {
      setError(problem.message);
    }
  });
  return (
    <FormDialog title={t(TITLE)} width="md" onClose={onClose} isCloseDisabled={busy}
      lead={t('The option sets a scan read, a row each: its names, global or local, its values with their labels, the columns using it. Nothing is read from a database: to read the option sets again, scan them on the page of the database.')}
      busyKey={busyKey} actionLabel={t('Export Excel')} actionIcon={<ExportIcon />} onAction={submit}
      isDisabled={!scanRef || !columnsChosen.length || !kindsUsed.length || Boolean(fileNameError) || isColumnsMissing}
      actionWhy={!scanRef ? t('Choose an option set scan result first.') : !columnsChosen.length ? t('Include at least one column.') : !kindsUsed.length ? t('Include global or local option sets.')
        : fileNameError ? t('The name of the file is not right yet.') : t('This scan result cannot fill “Used in”: choose another, or leave the column out.')}>
      {error && <Alert severity="error">{error}</Alert>}
      <ItemSelectField type={TYPE_OPTION_SET_SCAN} label="Option set scan result" value={scanRef} loadInto={pluginRef} firstOf={database ? { kind: 'database', id: database } : undefined} disabled={busy}
        onFound={setFoundList} noteOf={(found, version) => t(choiceScanLabel(scanOf(found, version)))}
        onChange={(ref) => { setScanRef(ref); const next = itemChoiceOf(foundList, ref); if (next) setKinds(KINDS_OF_SCOPE[scanOf(next.found, next.version).scope]); }}
        helperText={t('What a scan of option sets read: of a database of the workspace, or loaded from a file. Each version of it is a choice, with what it was scanned with.')} />
      {isColumnsMissing && <Alert severity="warning">{t('This scan result was read without table columns, so it cannot fill “Used in”. Choose one read with table columns, scan the option sets again with their columns, or leave out “Used in”.')}</Alert>}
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
      <ReorderTable rowList={order.map((id) => COLUMN_LIST.find((one) => one.id === id))} rowKey={(row) => row.id}
        disabled={busy} labelOf={(row) => t(row.label)} onReorder={(next) => setOrder(next.map((row) => row.id))}
        columnList={[
          { key: 'selected', title: 'Include', render: (row) => <Checkbox size="small" checked={columnsChosen.includes(row.id)} disabled={busy}
            slotProps={{ input: { 'aria-label': t('Include {name}', { name: t(row.label) }) } }}
            onChange={(event) => setSelected(toggle(columnsChosen, row.id, event.target.checked))} sx={{ p: 0.25 }} /> },
          { key: 'label', title: 'Column', render: (row) => t(row.label) },
        ]} />
      <Typography variant="caption" color="text.secondary">{t('Global sets come first, then local sets. Cells wrap to fit; long sets continue on additional rows to respect Excel’s row-height limit.')}
        {' '}{t('“Used in” needs a scan result read with table columns.')}</Typography>
      <ScopeRefField label={t('Option sets exported')} type="choice" value={choiceScope} onChange={setChoiceScope} disabled={busy || !holder} emptyLabel={t('Every option set of the scan result')}
        holderList={holder ? [holder] : []} helperText={t('An option set scope of the database narrows the sheet to its option sets.')} />
      {/* in the app the dialog of the system asks where it is written, and under which name */}
      {!isApp() && <ExportFileNameField value={fileName} onChange={setFileName} disabled={busy} />}
    </FormDialog>
  );
});

export const optionDialogs = { 'option-workbook': OptionWorkbook };
