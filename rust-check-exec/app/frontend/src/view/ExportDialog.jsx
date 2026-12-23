// What a run found, written for people (doc/chk_impl_exec_tool.md#exported-for-people): an Excel workbook
// of the check items chosen, each a sheet of its rows side by side (one workbook of them all, or a workbook
// each), or JSON for a program. Read from the output folder as it lies: the results of the actions are the
// truth, this is a copy of them. **Only what was run is exported**: a check item not done yet is listed
// greyed out, saying why. **Where**: into the folder of the run (export/, named by the time it is written:
// nothing is asked, and the file is shown where it lies), or elsewhere, through the system's dialog.
import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { ActionButton, FormDialog, WhyDisabled } from '@wwf971/react-comp-misc/mui';
import { folderPick, isWindow, pathReveal, savePick } from '../api.js';
import { LANGUAGE_LIST, language, t } from '../i18n.js';
import { act, exportWrite, orderShownOf, store } from '../store.js';
import { numberText } from './words.js';

const FORMAT_LIST = [
  { id: 'xlsx', label: 'Excel workbook', said: 'For people: a summary of the run, then a sheet a check item: its rows that are not the same, the source at the left and the target at the right, what differs filled.' },
  { id: 'json', label: 'JSON', said: 'For a program: the run as it was examined, each action with its result and its rows that are not the same.' },
];

// a small group of choices, one of them taken
const Choice = observer(function Choice({ label, value, onChange, optionList }) {
  return (
    <ToggleButtonGroup exclusive size="small" value={value} onChange={(event, next) => next && onChange(next)} aria-label={t(label)}>
      {optionList.map((one) => <ToggleButton key={one.id} value={one.id} sx={{ textTransform: 'none', px: 1.25 }}>{t(one.label)}</ToggleButton>)}
    </ToggleButtonGroup>
  );
});

// a check item of the run in the list: ticked, it is exported; one not done yet cannot be, and says why
const ItemRow = observer(function ItemRow({ action, isTicked, onToggle }) {
  const isDone = action.state === 'done';
  const why = isDone ? '' : t(action.state === 'running' ? 'It is running: export it once it ended.' : 'Not run yet: only what was run is exported.');
  const row = (
    <Box component="label" sx={{ display: 'flex', alignItems: 'center', gap: 0.5, pl: 0.25, pr: 1, minHeight: 32, cursor: isDone ? 'pointer' : 'default', opacity: isDone ? 1 : 0.5,
      '&:not(:last-child)': { borderBottom: 1, borderColor: 'divider' } }}>
      <Checkbox size="small" checked={isDone && isTicked} disabled={!isDone} onChange={onToggle} sx={{ p: 0.5 }} />
      <Typography component="span" color="text.secondary" sx={{ fontSize: 12.5, flex: 'none', minWidth: 20, textAlign: 'right' }}>{orderShownOf(action)}</Typography>
      <Typography component="span" noWrap title={action.name} sx={{ fontSize: 13.5, minWidth: 0, flex: 1 }}>{action.name}</Typography>
      <Typography component="span" noWrap sx={{ fontSize: 12, flex: 'none', color: !isDone ? 'text.secondary' : action.isClean ? 'success.main' : 'warning.main' }}>
        {isDone ? t(action.isClean ? 'clean' : 'with differences') : t(action.state === 'running' ? 'running' : 'not run yet')}
      </Typography>
    </Box>
  );
  return isDone ? row : <WhyDisabled why={why} sx={{ display: 'block' }}>{row}</WhyDisabled>;
});

export const ExportDialog = observer(function ExportDialog() {
  const view = store.view;
  const doneList = view.actionList.filter((one) => one.state === 'done');
  const [format, setFormat] = useState('xlsx');
  const [mode, setMode] = useState('combined');
  const [bookLanguage, setBookLanguage] = useState(language.id);
  const [sameCell, setSameCell] = useState(store.setup?.excelSameCell ?? 'value');
  const [tickedList, setTickedList] = useState(() => doneList.map((one) => one.order));
  const [place, setPlace] = useState('run');
  const [path, setPath] = useState('');
  const [written, setWritten] = useState(null);
  const isBook = format === 'xlsx';
  const isEach = isBook && mode === 'separate';
  const toggle = (order) => { setTickedList((before) => (before.includes(order) ? before.filter((one) => one !== order) : [...before, order])); setWritten(null); };
  const choose = async () => {
    const picked = isEach ? await folderPick({ title: t('The folder the workbooks are written into') })
      : await savePick({ title: t('Export the results'), defaultPath: `${view.plan.name}.${format}`, name: isBook ? t('Excel workbook') : 'JSON', extensionList: [format] });
    if (picked) { setPath(picked); setWritten(null); }
    return picked;
  };
  const write = () => act('export', async () => {
    // elsewhere: where is asked now, when none was chosen yet
    let where = {};
    if (place === 'elsewhere') {
      const said = path.trim() || (isWindow ? await choose() : '');
      if (!said) return;
      where = { path: said };
    }
    const done = await exportWrite({ format, ...(isBook ? { mode, language: bookLanguage, sameCell, orderList: tickedList } : {}), ...where });
    setWritten(done);
    // into the folder of the run: nothing was asked, so the file is shown where it lies
    if (done.isDefaultPlace && isWindow && done.fileList.length) pathReveal(done.fileList[0].path);
  });
  const said = FORMAT_LIST.find((one) => one.id === format);
  const whyList = [
    isBook && tickedList.length === 0 && t('Tick one check item at least.'),
    place === 'elsewhere' && !isWindow && !path.trim() && t('Say where it is written.'),
  ].filter(Boolean);
  return (
    <FormDialog title={t('Export the results')} width="md" actionLabel={place === 'elsewhere' && !path.trim() && isWindow ? 'Export to…' : 'Export'} busyKey="export" onAction={write} onClose={() => store.dialogClose()}
      isDisabled={whyList.length > 0} actionWhy={whyList}
      lead={view.isComplete ? undefined : t('The run is not complete: what is done so far is exported ({done} of {count} actions).', { done: view.actionDoneCount, count: view.actionCount })}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
        <Choice label="Format of the file" value={format} onChange={(next) => { setFormat(next); setWritten(null); setPath(''); }} optionList={FORMAT_LIST.map((one) => ({ id: one.id, label: `${t(one.label)} (.${one.id})` }))} />
        {isBook && <Choice label="Language of the workbook" value={bookLanguage} onChange={setBookLanguage} optionList={LANGUAGE_LIST.map((one) => ({ id: one.id, label: one.label }))} />}
      </Box>
      <Typography color="text.secondary" sx={{ fontSize: 12.5, minHeight: '2.8em' }}>{t(said.said)}</Typography>
      {isBook && (
        <>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t('Check items')}</Typography>
            <Choice label="How they are written" value={mode} onChange={(next) => { setMode(next); setWritten(null); setPath(''); }}
              optionList={[{ id: 'combined', label: 'One workbook, a sheet each' }, { id: 'separate', label: 'A workbook each' }]} />
            <Box sx={{ flex: 1 }} />
            <ActionButton variant="text" isCompact disabled={tickedList.length === doneList.length} disabledWhy={t('Every check item that was run is ticked.')} onClick={() => setTickedList(doneList.map((one) => one.order))}>Tick all</ActionButton>
            <ActionButton variant="text" isCompact disabled={tickedList.length === 0} disabledWhy={t('None is ticked.')} onClick={() => setTickedList([])}>Untick all</ActionButton>
          </Box>
          <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, maxHeight: 200, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
            {view.actionList.map((action) => <ItemRow key={action.order} action={action} isTicked={tickedList.includes(action.order)} onToggle={() => toggle(action.order)} />)}
          </Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t('A cell with nothing wrong')}</Typography>
            <Choice label="A cell with nothing wrong" value={sameCell} onChange={setSameCell} optionList={[{ id: 'value', label: 'Its value' }, { id: 'equal', label: '＝' }]} />
            <Typography color="text.secondary" sx={{ fontSize: 12.5, minWidth: 0, flex: 1 }}>
              {t(sameCell === 'value' ? 'What the cell holds, as the run kept it (a run made by a version before kept none: ＝).' : 'An equal sign, whatever it holds: only what differs stands out.')}
            </Typography>
          </Box>
        </>
      )}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t('Where')}</Typography>
        <Choice label="Where" value={place} onChange={(next) => { setPlace(next); setWritten(null); }} optionList={[{ id: 'run', label: 'The folder of the run' }, { id: 'elsewhere', label: 'Elsewhere…' }]} />
        <Typography color="text.secondary" sx={{ fontSize: 12.5, minWidth: 0, flex: 1, overflowWrap: 'anywhere' }}>
          {place === 'run' ? t('Into export/ of the run, named by the time it is written. Nothing is asked: the file is shown where it lies.')
            : path.trim() ? path : t(isEach ? 'A folder is asked for when it is exported.' : 'A file is asked for when it is exported.')}
        </Typography>
        {place === 'elsewhere' && isWindow && <ActionButton isCompact onClick={choose} sx={{ flex: 'none' }}>Choose…</ActionButton>}
      </Box>
      {place === 'elsewhere' && !isWindow && <TextField label={t(isEach ? 'Folder' : 'File')} value={path} spellCheck={false} onChange={(event) => { setPath(event.target.value); setWritten(null); }} />}
      {/* its room is kept, so the dialog does not move when the file is written */}
      <Box sx={{ minHeight: 52 }}>
        {written && (
          <Alert severity={written.isCut ? 'warning' : 'success'} sx={{ py: 0, '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}
            action={isWindow ? <ActionButton variant="text" isCompact onClick={() => pathReveal(written.fileList[0].path)}>Show the file</ActionButton> : undefined}>
            {written.fileList.length === 1
              ? t('Written: {path} ({count} rows that are not the same)', { path: written.fileList[0].path, count: numberText(written.rowCount) })
              : t('Written: {files} workbooks in {dir} ({count} rows that are not the same)', { files: written.fileList.length, dir: written.dir, count: numberText(written.rowCount) })}
            {written.isCut ? ` · ${t('The rows were cut: a sheet holds no more. Every row is in rows.jsonl of each action.')}` : ''}
          </Alert>
        )}
      </Box>
    </FormDialog>
  );
});
