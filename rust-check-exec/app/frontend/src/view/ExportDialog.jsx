// What a run found, written as one file (doc/chk_impl_exec_tool.md#exported-as-one-file): an Excel
// workbook for people, or JSON for a program. Read from the output folder as it lies: the results of the
// actions are the truth, this is a copy of them.
import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { ActionButton, FormDialog } from '@wwf971/react-comp-misc/mui';
import { isWindow, pathReveal, savePick } from '../api.js';
import { LANGUAGE_LIST, language, t } from '../i18n.js';
import { act, exportWrite, store } from '../store.js';
import { numberText } from './words.js';

const FORMAT_LIST = [
  { id: 'xlsx', label: 'Excel workbook', said: 'For people: a summary, a row an action, every row that is not the same (a line a column that differs).' },
  { id: 'json', label: 'JSON', said: 'For a program: the run as it was examined, each action with its result and its rows that are not the same.' },
];

// a name a file may have on any system
const fileNameOf = (text) => String(text ?? '').replace(/[\\/:*?"<>|\s]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 60) || 'result';

const stampNow = () => {
  const now = new Date();
  const two = (value) => String(value).padStart(2, '0');
  return `${now.getFullYear()}${two(now.getMonth() + 1)}${two(now.getDate())}-${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`;
};

export const ExportDialog = observer(function ExportDialog() {
  const view = store.view;
  const separator = view.outDir.includes('\\') ? '\\' : '/';
  const [format, setFormat] = useState('xlsx');
  const [bookLanguage, setBookLanguage] = useState(language.id);
  const [stamp] = useState(stampNow);
  const pathOf = (ext) => `${view.outDir}${separator}export${separator}${fileNameOf(view.plan.name)}_${stamp}.${ext}`;
  const [path, setPath] = useState(() => pathOf('xlsx'));
  const [written, setWritten] = useState(null);
  const formatSet = (next) => {
    if (!next) return;
    setFormat(next);
    setPath((before) => before.replace(/\.(xlsx|json)$/i, `.${next}`));
    setWritten(null);
  };
  const choose = async () => {
    const picked = await savePick({ title: t('Export the results'), defaultPath: path, name: format === 'xlsx' ? t('Excel workbook') : 'JSON', extensionList: [format] });
    if (picked) setPath(picked);
  };
  const write = () => act('export', async () => {
    setWritten(await exportWrite({ format, path: path.trim(), language: bookLanguage }));
  });
  const said = FORMAT_LIST.find((one) => one.id === format);
  return (
    <FormDialog title={t('Export the results as one file')} actionLabel="Export" busyKey="export" onAction={write} onClose={() => store.dialogClose()}
      isDisabled={!path.trim()} actionWhy={t('Say where the file is written.')}
      lead={view.isComplete ? undefined : t('The run is not complete: the file holds what is done so far ({done} of {count} actions).', { done: view.actionDoneCount, count: view.actionCount })}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
        <ToggleButtonGroup exclusive size="small" value={format} onChange={(event, next) => formatSet(next)} aria-label={t('Format of the file')}>
          {FORMAT_LIST.map((one) => <ToggleButton key={one.id} value={one.id}>{t(one.label)} (.{one.id})</ToggleButton>)}
        </ToggleButtonGroup>
        {format === 'xlsx' && (
          <ToggleButtonGroup exclusive size="small" value={bookLanguage} onChange={(event, next) => next && setBookLanguage(next)} aria-label={t('Language of the workbook')}>
            {LANGUAGE_LIST.map((one) => <ToggleButton key={one.id} value={one.id}>{one.label}</ToggleButton>)}
          </ToggleButtonGroup>
        )}
      </Box>
      <Typography color="text.secondary" sx={{ fontSize: 12.5, minHeight: '2.8em' }}>{t(said.said)}</Typography>
      <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
        <TextField label={t('File')} value={path} spellCheck={false} onChange={(event) => { setPath(event.target.value); setWritten(null); }} />
        {isWindow && <ActionButton onClick={choose} sx={{ flex: 'none' }}>Choose…</ActionButton>}
      </Box>
      {/* its room is kept, so the dialog does not move when the file is written */}
      <Box sx={{ minHeight: 52 }}>
        {written && (
          <Alert severity={written.isCut ? 'warning' : 'success'} sx={{ py: 0, '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}
            action={isWindow ? <ActionButton variant="text" isCompact onClick={() => pathReveal(written.path)}>Show the file</ActionButton> : undefined}>
            {t('Written: {path} ({count} rows that are not the same)', { path: written.path, count: numberText(written.rowCount) })}
            {written.isCut ? ` · ${t('The rows were cut: a file holds no more. Every row is in rows.jsonl of each action.')}` : ''}
          </Alert>
        )}
      </Box>
    </FormDialog>
  );
});
