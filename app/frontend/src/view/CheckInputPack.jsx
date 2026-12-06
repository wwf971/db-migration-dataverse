// What Migration check input sends and receives (doc/chk_impl_input_ui.md#packs-and-excel): a pack, the
// resources chosen written as one zip (what they name going with them), made through two questions; a pack
// read, shown before anything of it is written, with what becomes of a resource already here asked when
// one differs; a resource written as an Excel workbook.
import { observer } from 'mobx-react-lite';
import { useEffect, useMemo, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import GridOnOutlined from '@mui/icons-material/GridOnOutlined';
import Inventory2Outlined from '@mui/icons-material/Inventory2Outlined';
import { DataTable, FormDialog, KeyValue, ResourceIcon, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { ExcelLanguageField, fileNameOf } from '../plugins/export-file.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { uiState } from '../ui-state.js';
import { ProblemChip } from './CheckInputPiece.jsx';
import { inputExcelExport, inputPackExport, inputPackImport } from './check-input-act.js';
import {
  CONFLICT_CHOICE_LIST, INPUT_KIND_LABEL, INPUT_KIND_LABEL_MANY, INPUT_KIND_LIST, INPUT_NODE_KIND, PACK_STATE_LABEL, PACK_STATE_STATUS, inputNameOf, inputSummaryText, packNameOf,
} from './check-input-data.js';

const tickId = (one) => `${one.kind}:${one.id}`;
const refOf = (id) => { const at = id.indexOf(':'); return { kind: id.slice(0, at), id: id.slice(at + 1) }; };

// ---------- a pack written

// Two questions: what goes into it (ticked under a search, those of a page ticked to start with), then what
// it will hold (what the things chosen name goes with them; what is not complete is said) and how it is named
const PackExport = observer(function PackExport({ chosenList: given = [], onClose }) {
  const [chosenList, setChosenList] = useState(() => given.map(tickId));
  const [isNamedTaken, setIsNamedTaken] = useState(true);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [selected, setSelected] = useState(null);
  const itemList = useMemo(() => store.inputResourceList.map((one) => ({ id: tickId(one), kind: one.kind, name: inputNameOf(one, t), badge: INPUT_KIND_LABEL[one.kind], sub: inputSummaryText(one, t),
    note: one.errorCount ? t('{count} to put right', { count: one.errorCount }) : '', isDisabled: Boolean(one.problem) })), [store.inputResourceList]); // eslint-disable-line react-hooks/exhaustive-deps
  const chosenKey = chosenList.join('|');
  // what the pack would hold, asked again whenever what is chosen changes
  useEffect(() => {
    setSelected(null);
    if (!chosenList.length) return undefined;
    let isCurrent = true;
    store.call('check-input/pack/select', { refList: chosenList.map(refOf), isNamedTaken }).then((out) => { if (isCurrent) setSelected(out); }).catch((error) => { if (isCurrent) setSelected({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [chosenKey, isNamedTaken]); // eslint-disable-line react-hooks/exhaustive-deps
  const chosenResourceList = store.inputResourceList.filter((one) => chosenList.includes(tickId(one)));
  const nameDefault = packNameOf(chosenResourceList, t);
  const resourceList = selected?.resourceList ?? [];
  const problemList = resourceList.filter((one) => one.errorCount);
  const fileName = `${fileNameOf(name.trim() || nameDefault, 'migration-check-input')}.zip`;
  const stepList = [
    { id: 'what', label: t('Resources'), title: t('What goes into the pack?'), lead: t('Tick the plans, actions, scopes and option set mappings to send. A pack is one zip file; whoever receives it imports it whole.'),
      isReady: chosenList.length > 0, why: t('Tick at least one resource.'),
      body: (
        <Stack spacing={1.25}>
          <NameTickList itemList={itemList} valueList={chosenList} onChange={setChosenList} height={330} placeholder="Find by name" empty="Nothing is written yet."
            filterList={INPUT_KIND_LIST.map((kind) => ({ id: kind, label: INPUT_KIND_LABEL_MANY[kind], test: (item) => item.kind === kind }))} />
          <FormControlLabel control={<Checkbox size="small" checked={isNamedTaken} onChange={(event) => setIsNamedTaken(event.target.checked)} />}
            label={<Typography sx={{ fontSize: 13.5 }}>{t('What they name goes with them: the actions and scopes of a plan, the option set mappings of an action')}</Typography>} />
        </Stack>
      ) },
    { id: 'review', label: t('Name and review'), title: t('What the pack will hold'), lead: t('Check what goes, then name the pack.'), isReady: Boolean(selected && !selected.error && resourceList.length), why: selected?.error ?? t('Reading…'),
      body: (
        <Stack spacing={1.5}>
          {selected?.error && <Alert severity="error" sx={{ py: 0 }}>{selected.error}</Alert>}
          <KeyValue item={[...INPUT_KIND_LIST.map((kind) => [INPUT_KIND_LABEL_MANY[kind], String(resourceList.filter((one) => one.kind === kind).length)]),
            selected?.addedList?.length ? ['Going with what was chosen', selected.addedList.map((one) => inputNameOf(resourceList.find((found) => found.kind === one.kind && found.id === one.id) ?? one, t)).join(', ')] : null]} />
          {(selected?.missingList ?? []).length > 0 && <Alert severity="warning" sx={{ py: 0 }}>{t('Named and not here, so not in the pack: {names}', { names: selected.missingList.map((one) => one.name).join(', ') })}</Alert>}
          {problemList.length > 0 && <Alert severity="warning" sx={{ py: 0 }}>{t('Not complete yet, and written as they are: {names}', { names: problemList.map((one) => inputNameOf(one, t)).join(', ') })}</Alert>}
          <TextField label={t('Name of the pack')} value={name} onChange={(event) => setName(event.target.value)} placeholder={nameDefault || t('Migration check input')} slotProps={{ inputLabel: { shrink: true } }}
            helperText={t('The file: {file}', { file: fileName })} />
          <TextField label={t('What it is for (said in the pack)')} value={description} onChange={(event) => setDescription(event.target.value)} multiline minRows={2} slotProps={{ inputLabel: { shrink: true } }} />
        </Stack>
      ) },
  ];
  return <StepDialog title={t('Export a pack')} stepList={stepList} finishLabel={t('Export')} finishIcon={<Inventory2Outlined />} busyKey="check-input-pack-export" onClose={onClose}
    onFinish={() => inputPackExport({ refList: chosenList.map(refOf), name: name.trim() || nameDefault, description, isNamedTaken, fileName })} />;
});

// ---------- a pack read

// What a pack holds, before anything of it is written: each resource with what it is to the workspace. When
// one is here already and differs, what becomes of it is asked (the safe answer chosen: keep both)
function PackImport({ seen, source, onClose }) {
  const [onConflict, setOnConflict] = useState('copy');
  const differCount = seen.resourceList.filter((one) => one.state === 'differs').length;
  const newCount = seen.resourceList.filter((one) => one.state === 'new').length;
  const written = seen.manifest?.written ?? {};
  const takenCount = newCount + (onConflict === 'skip' ? 0 : differCount);
  return (
    <FormDialog title={t('Import a pack')} width="md" actionLabel={t('Import {count}', { count: takenCount })} actionIcon={<Inventory2Outlined />} busyKey="check-input-pack-import" isDisabled={takenCount === 0}
      actionWhy={t(seen.resourceList.length ? 'Everything the pack holds is here already, the same (or kept as it is here).' : 'The pack holds no resource this version reads.')} onClose={onClose}
      onAction={() => inputPackImport(source, { onConflict })}
      lead={[seen.manifest?.name || seen.fileName, written.time ? t('written {time}', { time: timeShort(written.time) }) : '', seen.manifest?.description].filter(Boolean).join(' · ')}>
      <Box sx={{ maxHeight: 320, overflowY: 'auto', overscrollBehaviorY: 'contain', border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
        <DataTable rowList={seen.resourceList} rowKey={(row) => `${row.kind}:${row.id}`} empty="It holds no resource."
          columnList={[
            { key: 'kind', title: 'Kind', isNoWrap: true, render: (row) => <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}><ResourceIcon kind={INPUT_NODE_KIND[row.kind]} size={20} /><span>{t(INPUT_KIND_LABEL[row.kind])}</span></Stack> },
            { key: 'name', title: 'Name' },
            { key: 'summary', title: 'Holds', render: (row) => t(row.summary) },
            { key: 'state', title: 'Here', isNoWrap: true, render: (row) => <StatusChip status={PACK_STATE_STATUS[row.state]} label={PACK_STATE_LABEL[row.state]} /> },
            { key: 'problem', title: 'To put right', isNoWrap: true, render: (row) => <ProblemChip one={{ errorCount: row.error, warningCount: row.warning }} /> },
          ]} />
      </Box>
      {seen.refusedList.map((one) => <Alert key={one.file} severity="warning" sx={{ py: 0 }}>{t('{file} is not read: {why}', { file: one.file, why: one.why })}</Alert>)}
      {seen.missingList.filter((one) => !one.isHere).length > 0 && (
        <Alert severity="info" sx={{ py: 0 }}>{t('Named by what the pack holds, and neither in it nor here: {names}. What names them says so, and goes on.', { names: [...new Set(seen.missingList.filter((one) => !one.isHere).map((one) => one.name))].join(', ') })}</Alert>
      )}
      {seen.noteList.map((note, index) => <Typography key={index} variant="caption" color="text.secondary" component="div">{note}</Typography>)}
      {differCount > 0 && (
        <>
          <Typography variant="subtitle2">{t('{count} of them are here already, and different. What becomes of them?', { count: differCount })}</Typography>
          <ChoiceCards label={t('A resource already here')} value={onConflict} onChange={setOnConflict} columnCount={3} optionList={CONFLICT_CHOICE_LIST.map((one) => ({ value: one.value, label: t(one.label), description: t(one.description) }))} />
        </>
      )}
    </FormDialog>
  );
}

// ---------- a resource as an Excel workbook

function ExcelExport({ resource, onClose }) {
  const [language, setLanguage] = useState(() => uiState.get('check-input.excelLanguage'));
  return (
    <FormDialog title={t('Export as Excel')} actionLabel={t('Export')} actionIcon={<GridOnOutlined />} busyKey="check-input-excel" onClose={onClose}
      onAction={() => { uiState.set('check-input.excelLanguage', language); return inputExcelExport(resource, language); }}
      lead={t(resource.kind === 'plan' ? 'A workbook of the plan: its basics, its actions, a sheet an action, its option set mappings and its scopes, laid out as the design document of the migration check lays them out.'
        : 'A workbook of it, laid out as the design document of the migration check lays it out.')}>
      <Typography variant="body2">{inputNameOf(resource, t)}</Typography>
      <ExcelLanguageField value={language} onChange={setLanguage} helperText={t('The words of its sheets and headings. The names of tables and columns stay as they are.')} />
    </FormDialog>
  );
}

export const checkInputPackDialogs = { 'check-input-pack-export': PackExport, 'check-input-pack-import': PackImport, 'check-input-excel': ExcelExport };
