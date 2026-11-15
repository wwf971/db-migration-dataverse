// The forms of a migration schema (doc/dmt_core_mig_schema.md), one level under its page: making one
// from two databases, adding tables of concern, freezing a side again, the map of a table with its
// columns, one column, an option set map, removing it. Gathered in migSchemaDialogs (view/MigSchema.jsx),
// which Dialog.jsx spreads among the dialogs of the app.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import MenuItem from '@mui/material/MenuItem';
import Radio from '@mui/material/Radio';
import RadioGroup from '@mui/material/RadioGroup';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ArrowDownwardOutlined from '@mui/icons-material/ArrowDownwardOutlined';
import ArrowUpwardOutlined from '@mui/icons-material/ArrowUpwardOutlined';
import AutoFixHighOutlined from '@mui/icons-material/AutoFixHighOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EastOutlined from '@mui/icons-material/EastOutlined';
import { ActionButton, COMPACT_FIELD_SX, DataTable, DetailDialog, FormDialog, SelectField, TwoLine, timeShort } from '../components/index.jsx';
import { CheckList, NameField, nameDefault } from '../components/FormFields.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { act } from './dialog-act.js';
import { typeLabelOf } from '../graph/mig-schema-scenes.js';
import {
  MATCH_LABEL, MATCH_LIST, NUMBER_TYPE_SET, ON_MISSING_LABEL, ON_MISSING_LIST, PROCESS_COLOR, PROCESS_LABEL, PROCESS_LIST, STEP_OP_BY, STEP_OP_LIST, WRITE_BY_MATCH, WRITE_LABEL,
  constValueOf, frozenChoiceOf, frozenTableOf, optionPairPropose, problemListOfChoice, problemListOfTable, stepParamText, stepParamValue, stepText, tableConcernDefault, tableMapRowList,
} from './mig-schema-data.js';

// what can be frozen of a database: the canvases made by a scan with their versions, the versions of
// its option-set list, the tables read (mig-schema/reading/list), read once per database while a form is open
function useReadingOf(databaseList) {
  const [byDatabase, setByDatabase] = useState({});
  const key = databaseList.filter(Boolean).join('|');
  useEffect(() => {
    for (const database of new Set(databaseList.filter(Boolean))) {
      if (byDatabase[database]) continue;
      store.call('mig-schema/reading/list', { database })
        .then((out) => setByDatabase((old) => ({ ...old, [database]: out })))
        .catch((error) => setByDatabase((old) => ({ ...old, [database]: { error: error.message, canvasList: [], choiceVersionList: [], tableList: [] } })));
    }
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return byDatabase;
}

const headOf = (versionList) => versionList?.find((one) => one.isHead)?.versionId ?? versionList?.[0]?.versionId ?? '';
// every canvas made by a scan at its head, and the head of the option-set list: what a side freezes by default
const readingDefault = (reading) => ({ canvasList: (reading?.canvasList ?? []).map((one) => ({ canvas: one.id, version: headOf(one.versionList) })),
  choiceVersion: reading?.choiceVersionList?.length ? headOf(reading.choiceVersionList) : null });
// a version in a few words: when, whether it is the head, the parameters of the scan that made it (the tag ending its note)
const versionLabel = (one) => {
  const tag = (one.note ?? '').match(/(-(?:global|all)-(?:cols|nocols))$/)?.[1];
  // the short form of a time (month, day, minute, zone): a select is narrow
  const time = timeShort(one.time).replace(/^\d{4}-/, '').replace(/(\d{2}:\d{2}):\d{2}/, '$1');
  return `${time}${one.isHead ? ` · ${t('head')}` : ''}${tag ? ` · ${tag.slice(1)}` : ''}`;
};

// which readings of a database a side is frozen from: each canvas made by a scan, ticked, at a
// version; the option-set list at a version, or none
function ReadingPicker({ reading, value, onChange }) {
  if (!reading) return <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>;
  if (reading.error) return <Alert severity="error">{reading.error}</Alert>;
  if (!reading.canvasList.length) return <Alert severity="warning">{t('Nothing was read of its tables yet: run a scan of tables on the database first.')}</Alert>;
  const chosenOf = (canvas) => value.canvasList.find((one) => one.canvas === canvas);
  const canvasSet = (canvas, version) => {
    const rest = value.canvasList.filter((one) => one.canvas !== canvas);
    onChange({ ...value, canvasList: version === null ? rest : [...rest, { canvas, version }] });
  };
  return (
    <Stack spacing={0.5} sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, p: 1, maxHeight: 230, overflowY: 'auto' }}>
      {reading.canvasList.map((one) => {
        const chosen = chosenOf(one.id);
        return (
          <Stack key={one.id} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <Checkbox size="small" checked={Boolean(chosen)} onChange={(event) => canvasSet(one.id, event.target.checked ? headOf(one.versionList) : null)} sx={{ p: 0.5 }}
              slotProps={{ input: { 'aria-label': t(one.name) } }} />
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography noWrap sx={{ fontSize: 13 }}>{t(one.name)}</Typography>
              <Typography noWrap variant="caption" color="text.secondary" component="div">{t('{count} tables', { count: one.tableCount })}</Typography>
            </Box>
            <SelectField isCompact label={t('Version')} value={chosen?.version ?? headOf(one.versionList)} disabled={!chosen} onChange={(version) => canvasSet(one.id, version)}
              optionList={(one.versionList ?? []).map((version) => ({ value: version.versionId, label: versionLabel(version) }))} sx={{ flex: '0 1 215px', minWidth: 120, '& .MuiSelect-select': { pr: '28px !important' } }} />
          </Stack>
        );
      })}
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', pt: 0.5, borderTop: 1, borderColor: 'divider' }}>
        <Typography sx={{ fontSize: 13, flex: 1, pl: 0.75 }}>{t('Option-set list')}</Typography>
        <SelectField isCompact label={t('Option-set list')} value={value.choiceVersion ?? 'none'} onChange={(version) => onChange({ ...value, choiceVersion: version === 'none' ? null : version })}
          optionList={[{ value: 'none', label: t('none: the option sets of the canvases alone') }, ...(reading.choiceVersionList ?? []).map((version) => ({ value: version.versionId, label: versionLabel(version) }))]}
          sx={{ flex: '0 1 215px', minWidth: 120, '& .MuiSelect-select': { pr: '28px !important' } }} />
      </Stack>
    </Stack>
  );
}

// tables ticked from a long list, found by words: those of the source of a schema
function TableTickList({ tableList, valueList, onChange, empty }) {
  const [search, setSearch] = useState('');
  const wordList = search.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const shown = tableList.filter((one) => wordList.every((word) => `${one.name} ${one.logical}`.toLowerCase().includes(word)));
  return (
    <Stack spacing={1}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <TextField size="small" label={t('Find a table')} value={search} onChange={(event) => setSearch(event.target.value)} sx={{ flex: 1, ...COMPACT_FIELD_SX }} />
        <Button size="small" onClick={() => onChange([...new Set([...valueList, ...shown.map((one) => one.logical)])])}>{t('Tick those shown')}</Button>
        <Button size="small" onClick={() => onChange(valueList.filter((one) => !shown.some((table) => table.logical === one)))}>{t('Untick those shown')}</Button>
      </Stack>
      <CheckList optionList={shown.map((one) => ({ value: one.logical, label: one.name || one.logical, note: [one.logical, one.isCustom ? t('custom') : t('system'), one.isIntersect ? t('N:N') : '', t('{count} columns', { count: one.columnCount })].filter(Boolean).join(' · ') }))}
        valueList={valueList} onChange={onChange} empty={empty} />
      <Typography variant="caption" color="text.secondary">{t('{count} of {total} tables ticked', { count: valueList.length, total: tableList.length })}</Typography>
    </Stack>
  );
}

// ---------- a new schema

const databaseOptionList = () => store.listShown(store.databaseList).map((one) => ({ value: one.id, label: one.isExample ? `${one.name} (${t('example')})` : one.name }));

function MigSchemaCreate({ source: sourceGiven = '', target: targetGiven = '', onClose }) {
  const [form, setForm] = useState({ name: '', source: sourceGiven, target: targetGiven });
  const [readingBySide, setReadingBySide] = useState({ source: null, target: null });
  const [tableList, setTableList] = useState(null);
  const byDatabase = useReadingOf([form.source, form.target]);
  const placeholder = nameDefault('Migration schema', store.schemaList);
  const sourceReading = byDatabase[form.source];
  const targetReading = byDatabase[form.target];
  // the readings and the tables of concern start from what each database has, when it is chosen
  useEffect(() => { setReadingBySide((old) => ({ ...old, source: sourceReading ? readingDefault(sourceReading) : null })); }, [sourceReading]);
  useEffect(() => { setReadingBySide((old) => ({ ...old, target: targetReading ? readingDefault(targetReading) : null })); }, [targetReading]);
  useEffect(() => {
    setTableList(sourceReading && targetReading ? tableConcernDefault(sourceReading.tableList, targetReading.tableList) : null);
  }, [sourceReading, targetReading]);
  const sourceDb = store.databaseList.find((one) => one.id === form.source);
  const isSame = form.source && form.source === form.target;
  const isReady = form.source && form.target && readingBySide.source?.canvasList.length && readingBySide.target?.canvasList.length && tableList?.length;
  return (
    <FormDialog title={t('New migration schema')} width="md" busyKey="mig-schema-create" actionLabel={t('Make the schema')} isDisabled={!isReady} onClose={onClose}
      lead={t('What should happen between a source and a target database. It is made on what was read of both, frozen: the tables of concern and those they look up, their option sets. Target tables and the processing of each column are proposed from the names; you decide the rest.')}
      onAction={() => act('mig-schema-create', () => store.call('mig-schema/create', {
        source: form.source, target: form.target, name: form.name.trim() || placeholder,
        reading: { source: readingBySide.source, target: readingBySide.target }, tableList,
      }), { success: 'Made.', go: (out) => `/mig-schema/${out.id}` })}>
      <NameField value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={placeholder} />
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
        <SelectField label={t('Source database')} value={form.source} onChange={(source) => setForm({ ...form, source })} optionList={databaseOptionList()} emptyLabel={t('choose one')} sx={{ flex: 1 }} />
        <EastOutlined sx={{ color: 'text.secondary', flex: 'none' }} />
        <SelectField label={t('Target database')} value={form.target} onChange={(target) => setForm({ ...form, target })} optionList={databaseOptionList()} emptyLabel={t('choose one')} sx={{ flex: 1 }} />
      </Stack>
      {isSame && <Alert severity="info">{t('The same database is the source and the target: a migration inside one database.')}</Alert>}
      {form.source && form.target && (
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5}>
          {['source', 'target'].map((side) => (
            <Box key={side} sx={{ flex: 1, minWidth: 0 }}>
              <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t(side === 'source' ? 'The source is frozen from' : 'The target is frozen from')}</Typography>
              <ReadingPicker reading={byDatabase[form[side]]} value={readingBySide[side] ?? { canvasList: [], choiceVersion: null }} onChange={(value) => setReadingBySide((old) => ({ ...old, [side]: value }))} />
            </Box>
          ))}
        </Stack>
      )}
      {sourceReading && tableList && (
        <Box>
          <Typography variant="subtitle2" sx={{ mb: 0.25 }}>{t('Tables of concern')}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{t('The tables of the source the migration is about. Ticked first: the custom tables whose name the target has too. More can be added later.')}</Typography>
          <TableTickList tableList={sourceReading.tableList} valueList={tableList} onChange={setTableList} empty={t('No table of the source was read.')} />
        </Box>
      )}
      {sourceDb && (
        <Typography variant="body2" color="text.secondary">
          {sourceDb.isExample ? t('Goes to the partition example of the workspace object, kept by git, as its source database.') : t('Goes to the partition real of the workspace object, kept out of git.')}
        </Typography>
      )}
    </FormDialog>
  );
}

// ---------- the schema, read by a form

function useSchema(id) {
  const [schema, setSchema] = useState(null);
  const load = useCallback(() => store.call('mig-schema/get', { id }).then(setSchema).catch((error) => setSchema({ error: error.message })), [id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  return [schema, load];
}

// ---------- tables of concern added

const MigSchemaTableAdd = observer(function MigSchemaTableAdd({ id, onClose }) {
  const [schema] = useSchema(id);
  const byDatabase = useReadingOf([schema?.source?.database]);
  const reading = byDatabase[schema?.source?.database];
  const [valueList, setValueList] = useState([]);
  const concern = new Set((schema?.tableMapList ?? []).map((one) => one.source ?? one.key));
  const tableList = (reading?.tableList ?? []).filter((one) => !concern.has(one.logical));
  return (
    <FormDialog title={t('Add tables of concern')} width="md" busyKey="mig-schema-table-add" actionLabel={t('Add {count} tables', { count: valueList.length })} isDisabled={!valueList.length} onClose={onClose}
      lead={t('Tables of the source the schema is about, frozen from the readings the schema froze while their versions exist, else from the newest. Their target tables and columns are proposed from the names.')}
      onAction={() => act('mig-schema-table-add', () => store.call('mig-schema/table/add', { id, tableList: valueList }), { success: (out) => t('{count} tables added.', { count: out.addedList.length }) })}>
      {schema?.error && <Alert severity="error">{schema.error}</Alert>}
      {!reading ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>
        : <TableTickList tableList={tableList} valueList={valueList} onChange={setValueList} empty={t('Every table read of the source is of concern already.')} />}
    </FormDialog>
  );
});

// ---------- a side frozen again

const DIFF_PART_LIST = [['tableAdded', 'Tables added'], ['tableRemoved', 'Tables gone'], ['choiceAdded', 'Option sets added'], ['choiceRemoved', 'Option sets gone']];

function DiffView({ result }) {
  const { diff, changeCount, missingList } = result;
  if (!changeCount && !missingList?.length) return <Alert severity="success">{t('Nothing changed: the side is as it was frozen.')}</Alert>;
  const columnRow = (one) => `${one.table}.${one.column}: ${t(one.change)}${one.diff ? ` (${Object.entries(one.diff).map(([key, [before, after]]) => `${key} ${before ?? '–'} → ${after ?? '–'}`).join(', ')})` : ''}`;
  return (
    <Stack spacing={1.25}>
      <Alert severity="warning">{t('{count} changes. The maps were left as they are: the problems of the schema say what no longer fits.', { count: changeCount })}</Alert>
      {missingList?.length > 0 && <Typography variant="body2">{t('Not found in the readings any more: {list}', { list: missingList.join(', ') })}</Typography>}
      {DIFF_PART_LIST.filter(([key]) => diff[key]?.length).map(([key, label]) => (
        <Typography key={key} variant="body2"><b>{t(label)}</b>: {diff[key].join(', ')}</Typography>
      ))}
      {diff.tableChange?.map((one) => <Typography key={one.table} variant="body2">{one.table}: {Object.entries(one.diff).map(([key, [before, after]]) => `${key} ${before ?? '–'} → ${after ?? '–'}`).join(', ')}</Typography>)}
      {diff.columnChange?.length > 0 && (
        <Box sx={{ maxHeight: 220, overflowY: 'auto', border: 1, borderColor: 'divider', borderRadius: 1.5, p: 1 }}>
          {diff.columnChange.map((one) => <Typography key={`${one.table}.${one.column}`} variant="body2" sx={{ fontSize: 12.5 }}>{columnRow(one)}</Typography>)}
        </Box>
      )}
      {diff.choiceChange?.map((one) => (
        <Typography key={one.choice} variant="body2">{one.choice}: {[...one.optionAdded.map((option) => `+${option.value}`), ...one.optionRemoved.map((option) => `−${option.value}`), ...one.optionRenamed.map((option) => `${option.value} ${option.label[0]} → ${option.label[1]}`)].join(', ')}</Typography>
      ))}
    </Stack>
  );
}

const MigSchemaFreeze = observer(function MigSchemaFreeze({ id, side, onClose }) {
  const [schema] = useSchema(id);
  const database = schema?.[side]?.database;
  const byDatabase = useReadingOf([database]);
  const reading = byDatabase[database];
  const [value, setValue] = useState(null);
  const [result, setResult] = useState(null);
  useEffect(() => { if (reading && !value) setValue(readingDefault(reading)); }, [reading, value]);
  const close = () => { if (result) store.refresh(); onClose(); };
  const run = () => store.run('mig-schema-freeze', async () => setResult(await store.call('mig-schema/freeze', { id, side, reading: value })));
  return (
    <FormDialog title={t(side === 'source' ? 'Freeze the source again' : 'Freeze the target again')} width="md" busyKey="mig-schema-freeze" onClose={close}
      actionLabel={result ? undefined : t('Freeze again')} onAction={result ? undefined : run} isDisabled={!value?.canvasList.length}
      lead={t('The tables of concern of this side and the option sets they use, read again from the readings chosen (the newest by default). What changed is said; the maps are left as they are.')}>
      {schema?.error && <Alert severity="error">{schema.error}</Alert>}
      {!result && <ReadingPicker reading={reading} value={value ?? { canvasList: [], choiceVersion: null }} onChange={setValue} />}
      {result && <DiffView result={result} />}
    </FormDialog>
  );
});

// ---------- the steps of a column

function StepEditor({ value, onChange }) {
  const set = (index, step) => onChange(value.map((one, at) => (at === index ? step : one)));
  const move = (index, delta) => {
    const next = [...value];
    const [one] = next.splice(index, 1);
    next.splice(index + delta, 0, one);
    onChange(next);
  };
  return (
    <Stack spacing={0.75}>
      {value.length === 0 && <Typography variant="body2" color="text.secondary">{t('No step: the value goes as it is.')}</Typography>}
      {value.map((step, index) => {
        const def = STEP_OP_BY[step.op];
        return (
          <Stack key={index} direction="row" spacing={0.75} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.75, border: 1, borderColor: 'divider', borderRadius: 1.5, p: 0.75 }}>
            <Typography color="text.secondary" sx={{ fontSize: 12, width: 18, textAlign: 'right', flex: 'none' }}>{index + 1}</Typography>
            <TextField select size="small" value={step.op} onChange={(event) => set(index, { op: event.target.value, ...(step.name ? { name: step.name } : {}) })} sx={{ width: 200, ...COMPACT_FIELD_SX }}
              slotProps={{ htmlInput: { 'aria-label': t('Operator') } }}>
              {STEP_OP_LIST.map((one) => <MenuItem key={one.op} value={one.op}>{t(one.label)}</MenuItem>)}
              {!def && <MenuItem value={step.op}>{step.op}</MenuItem>}
            </TextField>
            {(def?.param ?? []).map((param) => (param.type === 'boolean'
              ? <FormControlLabel key={param.key} control={<Checkbox size="small" checked={Boolean(step[param.key])} onChange={(event) => set(index, { ...step, [param.key]: event.target.checked })} />} label={<Typography sx={{ fontSize: 13 }}>{t(param.label)}</Typography>} />
              : <TextField key={param.key} size="small" label={t(param.label)} type={param.type === 'number' ? 'number' : 'text'} value={stepParamText(param, step[param.key])}
                onChange={(event) => set(index, { ...step, [param.key]: stepParamValue(param, event.target.value) })} sx={{ flex: param.type === 'map' ? '1 1 220px' : '0 1 150px', ...COMPACT_FIELD_SX }} />))}
            <TextField size="small" label={t('Label')} value={step.name ?? ''} onChange={(event) => set(index, { ...step, name: event.target.value || undefined })} sx={{ flex: '0 1 140px', ...COMPACT_FIELD_SX }} />
            <Box sx={{ flex: 1 }} />
            <IconButton size="small" aria-label={t('Up')} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUpwardOutlined sx={{ fontSize: 16 }} /></IconButton>
            <IconButton size="small" aria-label={t('Down')} disabled={index === value.length - 1} onClick={() => move(index, 1)}><ArrowDownwardOutlined sx={{ fontSize: 16 }} /></IconButton>
            <IconButton size="small" aria-label={t('Remove the step')} onClick={() => onChange(value.filter((_, at) => at !== index))}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Stack>
        );
      })}
      <Box><Button size="small" startIcon={<AddOutlined />} onClick={() => onChange([...value, { op: 'trim' }])}>{t('Add a step')}</Button></Box>
    </Stack>
  );
}

// ---------- the pairs of an option set map: each option of the source to one of the target

// onPropose: what proposing the pairs does (by default paired here, by value then label)
function OptionPairEditor({ sourceChoice, targetChoice, value, onChange, onPropose, proposeBusyKey }) {
  if (!sourceChoice) return <Alert severity="warning">{t('The source has no option set frozen for this: choose one first.')}</Alert>;
  const targetOf = (source) => value.find((one) => one.source === source);
  const set = (source, target) => onChange([...(sourceChoice.optionList ?? []).map((option) => (option.value === source ? { source, target } : targetOf(option.value) ?? { source: option.value, target: null }))]);
  const targetList = targetChoice?.optionList ?? [];
  return (
    <Stack spacing={0.75}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{t('{count} options of the source; an option written empty is not carried over.', { count: sourceChoice.optionList?.length ?? 0 })}</Typography>
        <ActionButton size="small" icon={<AutoFixHighOutlined />} busyKey={proposeBusyKey} disabled={!targetChoice} onClick={() => (onPropose ? onPropose() : onChange(optionPairPropose(sourceChoice, targetChoice)))}>{t('Pair by value, then label')}</ActionButton>
      </Stack>
      <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, maxHeight: 280, overflowY: 'auto', px: 1, py: 0.5 }}>
        {(sourceChoice.optionList ?? []).map((option) => {
          const pair = targetOf(option.value);
          return (
            <Stack key={String(option.value)} direction="row" spacing={1} sx={{ alignItems: 'center', py: 0.25 }}>
              <Typography sx={{ fontSize: 12.5, width: 92, flex: 'none', fontVariantNumeric: 'tabular-nums' }} color="text.secondary">{String(option.value)}</Typography>
              <Typography noWrap sx={{ fontSize: 13, flex: 1, minWidth: 0 }}>{option.label}</Typography>
              <EastOutlined sx={{ fontSize: 16, color: 'text.secondary' }} />
              <SelectField isCompact label={t('Option of the target')} value={pair?.target === null || pair?.target === undefined ? 'empty' : String(pair.target)}
                onChange={(chosen) => set(option.value, chosen === 'empty' ? null : targetList.find((one) => String(one.value) === chosen)?.value ?? null)}
                optionList={[{ value: 'empty', label: t('— written empty') }, ...targetList.map((one) => ({ value: String(one.value), label: `${one.value} · ${one.label}` }))]} sx={{ width: 240, flex: 'none' }} />
            </Stack>
          );
        })}
      </Box>
    </Stack>
  );
}

// ---------- one column of a table map

const columnOptionLabel = (column) => `${column.logical} · ${column.name || column.logical} · ${t(typeLabelOf(column.type))}`;
const columnInfo = (column) => [column.name && column.name !== column.logical ? column.name : '', column.logical, t(typeLabelOf(column.type)), column.maxLength ? t('{count} characters', { count: column.maxLength }) : '',
  column.choice ? t('option set {name}', { name: column.choice }) : '', column.isRequired ? t('required') : ''].filter(Boolean).join(' · ');

// the form of one entry of the columns of a table map. row: { index, entry, sourceColumn };
// onSaved(answer): after it is written (answer: { tableMap, problemList })
function ColumnEditor({ schema, map, row, onSaved, onClose }) {
  const [entry, setEntry] = useState(() => ({ ...row.entry, process: row.entry.process ?? 'undecided' }));
  const [problemList, setProblemList] = useState([]);
  const source = map.source ?? map.key;
  const targetTable = map.target ? frozenTableOf(schema, 'target', map.target) : null;
  const targetColumn = (targetTable?.columnList ?? []).find((one) => one.logical === entry.target) ?? null;
  const sourceChoice = row.sourceColumn?.choice ? frozenChoiceOf(schema, 'source', row.sourceColumn.choice) : null;
  const targetChoice = targetColumn?.choice ? frozenChoiceOf(schema, 'target', targetColumn.choice) : null;
  const isConstOnly = !row.entry.source;
  const processList = isConstOnly ? ['const'] : PROCESS_LIST;
  const isTargeted = ['copy', 'choice', 'const'].includes(entry.process);
  const isLookup = ['Lookup', 'Customer', 'Owner'].includes(targetColumn?.type);
  const mapMatching = (schema.choiceMapList ?? []).filter((one) => !sourceChoice || one.source?.choice === sourceChoice.name);
  const choiceMode = entry.choiceMapInline ? 'inline' : 'schema';
  const processSet = (process) => {
    const next = { ...entry, process };
    if (process === 'choice' && !next.choiceMap && !next.choiceMapInline) {
      if (mapMatching[0]) next.choiceMap = mapMatching[0].key;
      else next.choiceMapInline = { optionList: optionPairPropose(sourceChoice, targetChoice), onMissing: 'fail' };
    }
    setEntry(next);
  };
  // the entry as written: what its process does not use is left out
  const entryClean = () => {
    const out = { process: entry.process };
    if (entry.source) out.source = entry.source;
    if (isTargeted && entry.target) out.target = entry.target;
    if (entry.process === 'copy' && entry.stepList?.length) out.stepList = entry.stepList;
    if (entry.process === 'choice' && choiceMode === 'schema' && entry.choiceMap) out.choiceMap = entry.choiceMap;
    if (entry.process === 'choice' && choiceMode === 'inline') out.choiceMapInline = entry.choiceMapInline;
    if (entry.process === 'const') out.value = entry.value ?? null;
    if (entry.process === 'skip' && entry.reason) out.reason = entry.reason;
    if (isLookup && entry.onMissing) out.onMissing = entry.onMissing;
    if (entry.note) out.note = entry.note;
    return out;
  };
  const save = () => store.run('mig-schema-column', async () => {
    const answer = await store.call('mig-schema/table/column/set', { id: schema.id, source, entry: entryClean(), ...(row.index !== null && row.index !== undefined ? { index: row.index } : {}) });
    const label = entry.source || entry.target;
    const own = answer.problemList.filter((one) => one.where === `table ${source} · ${label}`);
    onSaved?.(answer);
    if (own.length) setProblemList(own);
    else onClose();
  });
  const title = isConstOnly ? t('A target column fed by no source column') : `${row.sourceColumn?.name || entry.source}`;
  return (
    <FormDialog title={title} width="md" busyKey="mig-schema-column" actionLabel={t('Save')} onAction={save} onClose={onClose}
      isDisabled={isTargeted && !entry.target}
      lead={isConstOnly ? t('{table}: a column of the target given a value of its own.', { table: map.target }) : `${source} · ${row.sourceColumn ? columnInfo(row.sourceColumn) : entry.source}`}>
      {problemList.length > 0 && <Alert severity={problemList.some((one) => one.level === 'error') ? 'error' : 'warning'}>{t('Saved. What does not fit yet:')} {problemList.map((one) => one.message).join(' · ')}</Alert>}
      <Box>
        <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{t('How the column is processed')}</Typography>
        <ToggleButtonGroup exclusive size="small" value={entry.process} onChange={(event, process) => process && processSet(process)} sx={{ flexWrap: 'wrap' }}>
          {processList.map((process) => <ToggleButton key={process} value={process} sx={{ textTransform: 'none', px: 1.5 }}>{t(PROCESS_LABEL[process])}</ToggleButton>)}
        </ToggleButtonGroup>
      </Box>
      {isTargeted && (map.target
        ? <SelectField label={t('Column of the target')} value={entry.target ?? ''} onChange={(target) => setEntry({ ...entry, target })} emptyLabel={t('choose one')}
          optionList={(targetTable?.columnList ?? []).map((column) => ({ value: column.logical, label: columnOptionLabel(column) }))} />
        : <Alert severity="warning">{t('The table has no target table yet: choose it in the settings of the table first.')}</Alert>)}
      {targetColumn && <Typography variant="caption" color="text.secondary">{t('Target')}: {columnInfo(targetColumn)}</Typography>}
      {entry.process === 'copy' && (
        <Box>
          <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Steps, in order')}</Typography>
          <StepEditor value={entry.stepList ?? []} onChange={(stepList) => setEntry({ ...entry, stepList })} />
        </Box>
      )}
      {entry.process === 'choice' && (
        <Stack spacing={1}>
          <RadioGroup row value={choiceMode} onChange={(event) => setEntry(event.target.value === 'inline'
            ? { ...entry, choiceMap: undefined, choiceMapInline: entry.choiceMapInline ?? { optionList: optionPairPropose(sourceChoice, targetChoice), onMissing: 'fail' } }
            : { ...entry, choiceMapInline: undefined, choiceMap: entry.choiceMap ?? mapMatching[0]?.key })}>
            <FormControlLabel value="schema" control={<Radio size="small" />} label={t('A map of the schema')} />
            <FormControlLabel value="inline" control={<Radio size="small" />} label={t('Its own map')} />
          </RadioGroup>
          {choiceMode === 'schema' && (
            <SelectField label={t('Option set map')} value={entry.choiceMap ?? ''} onChange={(choiceMap) => setEntry({ ...entry, choiceMap })} emptyLabel={t('choose one')}
              optionList={(schema.choiceMapList ?? []).map((one) => ({ value: one.key, label: `${one.name || one.key} (${one.source?.choice} → ${one.target?.choice})${mapMatching.includes(one) ? '' : ` · ${t('another option set')}`}` }))} />
          )}
          {choiceMode === 'inline' && (
            <>
              <OptionPairEditor sourceChoice={sourceChoice} targetChoice={targetChoice} value={entry.choiceMapInline?.optionList ?? []}
                onChange={(optionList) => setEntry({ ...entry, choiceMapInline: { ...entry.choiceMapInline, optionList } })} />
              <SelectField label={t('A value the map lacks')} value={entry.choiceMapInline?.onMissing ?? 'fail'} onChange={(onMissing) => setEntry({ ...entry, choiceMapInline: { ...entry.choiceMapInline, onMissing } })}
                optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(ON_MISSING_LABEL[one]) }))} />
            </>
          )}
        </Stack>
      )}
      {entry.process === 'const' && (targetColumn?.type === 'Boolean'
        ? <SelectField label={t('Value')} value={String(entry.value ?? '')} onChange={(value) => setEntry({ ...entry, value: value === 'true' })} optionList={[{ value: 'true', label: t('yes') }, { value: 'false', label: t('no') }]} />
        : <TextField label={t('Value')} type={NUMBER_TYPE_SET.has(targetColumn?.type) ? 'number' : 'text'} value={entry.value ?? ''} onChange={(event) => setEntry({ ...entry, value: constValueOf(event.target.value, targetColumn?.type) })} />)}
      {entry.process === 'skip' && <TextField label={t('Why it is not migrated')} value={entry.reason ?? ''} onChange={(event) => setEntry({ ...entry, reason: event.target.value })} multiline minRows={2} />}
      {entry.process === 'undecided' && <Typography variant="body2" color="text.secondary">{t('Undecided: the column is left out of plans, with a warning, until a process is chosen.')}</Typography>}
      {isLookup && isTargeted && (
        <SelectField label={t('A record it refers to and is not found')} value={entry.onMissing ?? 'fail'} onChange={(onMissing) => setEntry({ ...entry, onMissing })}
          optionList={['fail', 'null'].map((one) => ({ value: one, label: t(ON_MISSING_LABEL[one]) }))} />
      )}
      <TextField label={t('Note')} value={entry.note ?? ''} onChange={(event) => setEntry({ ...entry, note: event.target.value })} />
    </FormDialog>
  );
}

// a column opened alone (mig-schema-column { id, source, index })
const MigSchemaColumn = observer(function MigSchemaColumn({ id, source, index, onClose }) {
  const [schema] = useSchema(id);
  const map = schema?.tableMapList?.find((one) => (one.source ?? one.key) === source);
  if (!schema || schema.error || !map) return null;
  const row = tableMapRowList(schema, map).find((one) => one.index === index);
  return row ? <ColumnEditor schema={schema} map={map} row={row} onClose={() => { store.refresh(); onClose(); }} /> : null;
});

// ---------- the map of a table: its settings and its columns

// a column of a row, in words: the steps, the map, the value, the reason
function entryDetail(schema, entry) {
  if (entry.process === 'copy') return (entry.stepList ?? []).map(stepText).join(' → ');
  if (entry.process === 'choice') {
    if (entry.choiceMapInline) return t('its own map: {count} options', { count: entry.choiceMapInline.optionList?.length ?? 0 });
    return (schema.choiceMapList ?? []).find((one) => one.key === entry.choiceMap)?.name ?? entry.choiceMap ?? '';
  }
  if (entry.process === 'const') return JSON.stringify(entry.value);
  if (entry.process === 'skip') return entry.reason ?? '';
  return '';
}

// a process in a small outlined chip, with how many columns have it when count is given
export const ProcessChip = ({ process, count }) => (
  <Chip size="small" variant="outlined" color={PROCESS_COLOR[process ?? 'undecided']}
    label={count === undefined ? t(PROCESS_LABEL[process ?? 'undecided']) : `${t(PROCESS_LABEL[process ?? 'undecided'])} ${count}`}
    sx={{ height: 19, fontSize: 11.5, '& .MuiChip-label': { px: 0.75 }, fontVariantNumeric: 'tabular-nums' }} />
);

function TableSettings({ schema, map, targetTableList, onSaved }) {
  const [form, setForm] = useState(() => ({ target: map.target ?? '', isSkipped: Boolean(map.isSkipped), reason: map.reason ?? '', match: map.match ?? 'guid',
    write: map.write ?? WRITE_BY_MATCH[map.match ?? 'guid'][0], matchColumnList: map.matchColumnList ?? [], note: map.note ?? '' }));
  const [isRemoving, setIsRemoving] = useState(false);
  const source = map.source ?? map.key;
  const sourceTable = frozenTableOf(schema, 'source', source);
  const targetTable = form.target ? frozenTableOf(schema, 'target', form.target) : null;
  const isDirty = JSON.stringify(form) !== JSON.stringify({ target: map.target ?? '', isSkipped: Boolean(map.isSkipped), reason: map.reason ?? '', match: map.match ?? 'guid',
    write: map.write ?? WRITE_BY_MATCH[map.match ?? 'guid'][0], matchColumnList: map.matchColumnList ?? [], note: map.note ?? '' });
  const save = () => store.run('mig-schema-table-set', async () => {
    const next = { ...map, target: form.target || undefined, isSkipped: form.isSkipped || undefined, reason: form.isSkipped ? form.reason : undefined, match: form.match, write: form.write,
      matchColumnList: form.match === 'key' ? form.matchColumnList : [], note: form.note };
    delete next.key;
    const answer = await store.call('mig-schema/table/set', { id: schema.id, source, map: JSON.parse(JSON.stringify(next)) });
    onSaved(answer);
  });
  const matchSet = (index, side, value) => setForm({ ...form, matchColumnList: form.matchColumnList.map((one, at) => (at === index ? { ...one, [side]: value } : one)) });
  return (
    <Stack spacing={1.25} sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, p: 1.5, flex: 'none' }}>
      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1.25 }}>
        <FormControlLabel control={<Switch size="small" checked={form.isSkipped} onChange={(event) => setForm({ ...form, isSkipped: event.target.checked })} />}
          label={<Typography sx={{ fontSize: 13.5 }}>{t('Not migrated (移管対象外)')}</Typography>} sx={{ mr: 1 }} />
        {form.isSkipped
          ? <TextField size="small" label={t('Why it is not migrated')} value={form.reason} onChange={(event) => setForm({ ...form, reason: event.target.value })} sx={{ flex: '1 1 260px' }} />
          : (
            <>
              <SelectField label={t('Target table')} value={form.target} onChange={(target) => setForm({ ...form, target })} emptyLabel={t('not decided')} size="small" sx={{ flex: '1 1 240px' }}
                optionList={targetTableList.map((one) => ({ value: one.logical, label: `${one.name || one.logical} (${one.logical})` }))} />
              <SelectField label={t('How a record is found in the target')} value={form.match} size="small" sx={{ flex: '1 1 200px' }}
                onChange={(match) => setForm({ ...form, match, write: WRITE_BY_MATCH[match][0], matchColumnList: match === 'key' && !form.matchColumnList.length ? [{ source: '', target: '' }] : form.matchColumnList })}
                optionList={MATCH_LIST.map((one) => ({ value: one, label: t(MATCH_LABEL[one]) }))} />
              {WRITE_BY_MATCH[form.match].length > 1 && (
                <SelectField label={t('What is written')} value={form.write} onChange={(write) => setForm({ ...form, write })} size="small" sx={{ flex: '1 1 200px' }}
                  optionList={WRITE_BY_MATCH[form.match].map((one) => ({ value: one, label: t(WRITE_LABEL[one]) }))} />
              )}
            </>
          )}
      </Stack>
      {!form.isSkipped && form.match === 'key' && (
        <Stack spacing={0.75}>
          <Typography variant="caption" color="text.secondary">{t('The columns finding a record: the source column (through its steps) against the target column')}</Typography>
          {form.matchColumnList.map((one, index) => (
            <Stack key={index} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
              <SelectField isCompact label={t('Column of the source')} value={one.source} onChange={(value) => matchSet(index, 'source', value)} sx={{ flex: 1 }}
                optionList={(sourceTable?.columnList ?? []).map((column) => ({ value: column.logical, label: columnOptionLabel(column) }))} />
              <EastOutlined sx={{ fontSize: 16, color: 'text.secondary' }} />
              <SelectField isCompact label={t('Column of the target')} value={one.target} onChange={(value) => matchSet(index, 'target', value)} sx={{ flex: 1 }}
                optionList={(targetTable?.columnList ?? []).map((column) => ({ value: column.logical, label: columnOptionLabel(column) }))} />
              {one.stepList?.length > 0 && <Tooltip title={one.stepList.map(stepText).join(' → ')}><Chip size="small" label={t('{count} steps', { count: one.stepList.length })} /></Tooltip>}
              <IconButton size="small" aria-label={t('Remove')} onClick={() => setForm({ ...form, matchColumnList: form.matchColumnList.filter((_, at) => at !== index) })}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
            </Stack>
          ))}
          <Box><Button size="small" startIcon={<AddOutlined />} onClick={() => setForm({ ...form, matchColumnList: [...form.matchColumnList, { source: '', target: '' }] })}>{t('Add a column to the key')}</Button></Box>
        </Stack>
      )}
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <TextField size="small" label={t('Note')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} sx={{ flex: 1 }} />
        {isRemoving
          ? <ActionButton color="error" variant="outlined" busyKey="mig-schema-table-remove" onClick={() => act('mig-schema-table-remove', () => store.call('mig-schema/table/remove', { id: schema.id, source }), { success: 'Removed.' })}>{t('Remove it from the schema')}</ActionButton>
          : <Button color="error" startIcon={<DeleteOutline />} onClick={() => setIsRemoving(true)}>{t('No longer of concern…')}</Button>}
        <ActionButton variant="contained" busyKey="mig-schema-table-set" disabled={!isDirty} onClick={save}>{t('Save the settings')}</ActionButton>
      </Stack>
    </Stack>
  );
}

const MigSchemaTable = observer(function MigSchemaTable({ id, source, onClose }) {
  const [schema, reload] = useSchema(id);
  const [editing, setEditing] = useState(null);
  const byDatabase = useReadingOf([schema?.target?.database]);
  const map = schema?.tableMapList?.find((one) => (one.source ?? one.key) === source);
  const sourceTable = schema ? frozenTableOf(schema, 'source', source) : null;
  const targetTableList = byDatabase[schema?.target?.database]?.tableList ?? schema?.frozen?.target?.tableList ?? [];
  const rowList = useMemo(() => (schema && map ? tableMapRowList(schema, map) : []), [schema, map]);
  const problemList = problemListOfTable(schema?.problemList, source);
  const saved = () => { reload(); store.refresh(); };
  const title = `${sourceTable?.name || source} → ${map?.isSkipped ? t('not migrated') : map?.target ? frozenTableOf(schema, 'target', map.target)?.name || map.target : t('not decided')}`;
  return (
    <DetailDialog title={schema ? title : t('Reading…')} width="lg" onClose={onClose}
      headerActions={map && !map.isSkipped && map.target && <Button startIcon={<AddOutlined />} onClick={() => setEditing({ index: null, entry: { process: 'const', target: '' }, sourceColumn: null })}>{t('A constant column')}</Button>}>
      {schema?.error && <Alert severity="error">{schema.error}</Alert>}
      {schema && !map && !schema.error && <Alert severity="warning">{t('The schema has no map of {table} any more.', { table: source })}</Alert>}
      {schema && map && (
        <>
          <TableSettings key={JSON.stringify(map)} schema={schema} map={map} targetTableList={targetTableList} onSaved={saved} />
          {problemList.length > 0 && (
            <Box sx={{ flex: 'none', maxHeight: 120, overflowY: 'auto' }}>
              {problemList.map((one, index) => <Alert key={index} severity={one.level === 'error' ? 'error' : one.level === 'warning' ? 'warning' : 'info'} sx={{ py: 0, mb: 0.5, '& .MuiAlert-message': { fontSize: 12.5 } }}>{one.where === `table ${source}` ? one.message : `${one.where.replace(`table ${source} · `, '')}: ${one.message}`}</Alert>)}
            </Box>
          )}
          <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
            <DataTable rowList={rowList} rowKey={(row) => `${row.index}:${row.entry.source ?? ''}:${row.entry.target ?? ''}`} onRowClick={setEditing} empty="No column."
              columnList={[
                { key: 'source', title: 'Column of the source', render: (row) => (row.entry.source ? <TwoLine main={row.sourceColumn?.name || row.entry.source} sub={`${row.entry.source} · ${t(typeLabelOf(row.sourceColumn?.type))}`} /> : <Typography variant="body2" color="text.secondary">{t('none: a constant')}</Typography>) },
                { key: 'process', title: 'Processing', isNoWrap: true, render: (row) => <ProcessChip process={row.entry.process} /> },
                { key: 'target', title: 'Column of the target', render: (row) => (['copy', 'choice', 'const'].includes(row.entry.process) && row.entry.target ? <TwoLine main={row.targetColumn?.name || row.entry.target} sub={`${row.entry.target} · ${t(typeLabelOf(row.targetColumn?.type))}`} /> : '') },
                { key: 'detail', title: 'Detail', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{entryDetail(schema, row.entry)}</Typography> },
              ]} />
          </Box>
        </>
      )}
      {editing && schema && map && <ColumnEditor schema={schema} map={map} row={editing} onSaved={saved} onClose={() => setEditing(null)} />}
    </DetailDialog>
  );
});

// ---------- an option set map

const MigSchemaChoice = observer(function MigSchemaChoice({ id, mapKey = '', onClose }) {
  const [schema] = useSchema(id);
  const [form, setForm] = useState(null);
  const [isRemoving, setIsRemoving] = useState(false);
  const existing = schema?.choiceMapList?.find((one) => one.key === mapKey);
  useEffect(() => {
    if (!schema || form) return;
    setForm(existing ? { name: existing.name ?? '', source: existing.source?.choice ?? '', target: existing.target?.choice ?? '', optionList: existing.optionList ?? [], onMissing: existing.onMissing ?? 'fail' }
      : { name: '', source: '', target: '', optionList: [], onMissing: 'fail' });
  }, [schema, form, existing]);
  if (!schema || !form) return null;
  const sourceChoice = frozenChoiceOf(schema, 'source', form.source);
  const targetChoice = frozenChoiceOf(schema, 'target', form.target);
  const usedCount = (schema.tableMapList ?? []).reduce((sum, one) => sum + (one.columnList ?? []).filter((entry) => entry.choiceMap === mapKey && mapKey).length, 0);
  const problemList = mapKey ? problemListOfChoice(schema.problemList, mapKey) : [];
  const choiceOptionList = (side) => (schema.frozen?.[side]?.choiceList ?? []).map((one) => ({ value: one.name, label: `${one.displayName || one.name} (${one.name})${one.isGlobal === false ? ` · ${t('local')}` : ''}` }));
  const propose = () => store.run('mig-schema-choice-propose', async () => {
    const proposed = await store.call('mig-schema/choice/propose', { id, source: form.source, target: form.target });
    setForm({ ...form, name: form.name || proposed.name, optionList: proposed.optionList });
  });
  return (
    <FormDialog title={existing ? t('Option set map {name}', { name: existing.name || existing.key }) : t('New option set map')} width="md" busyKey="mig-schema-choice" actionLabel={t('Save')}
      isDisabled={!form.source || !form.target} onClose={onClose}
      lead={t('Each option of an option set of the source written as one of an option set of the target. A global option set is mapped once here, and every column using it names the map.')}
      onAction={() => act('mig-schema-choice', () => store.call('mig-schema/choice/set', { id, key: mapKey, map: { name: form.name || form.source, source: { choice: form.source }, target: { choice: form.target }, optionList: form.optionList, onMissing: form.onMissing } }), { success: 'Saved.' })}>
      {problemList.map((one, index) => <Alert key={index} severity={one.level === 'error' ? 'error' : 'warning'} sx={{ py: 0 }}>{one.message}</Alert>)}
      <TextField label={t('Name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder={form.source || t('Name')} slotProps={{ inputLabel: { shrink: true } }} />
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
        <SelectField label={t('Option set of the source')} value={form.source} onChange={(source) => setForm({ ...form, source, optionList: [] })} emptyLabel={t('choose one')} optionList={choiceOptionList('source')} sx={{ flex: 1 }} />
        <EastOutlined sx={{ color: 'text.secondary' }} />
        <SelectField label={t('Option set of the target')} value={form.target} onChange={(target) => setForm({ ...form, target })} emptyLabel={t('choose one')} optionList={choiceOptionList('target')} sx={{ flex: 1 }} />
      </Stack>
      {form.source && <OptionPairEditor sourceChoice={sourceChoice} targetChoice={targetChoice} value={form.optionList} onChange={(optionList) => setForm({ ...form, optionList })}
        onPropose={propose} proposeBusyKey="mig-schema-choice-propose" />}
      <SelectField label={t('A value the map lacks')} value={form.onMissing} onChange={(onMissing) => setForm({ ...form, onMissing })} optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(ON_MISSING_LABEL[one]) }))} />
      {existing && (
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{t('Used by {count} columns.', { count: usedCount })}</Typography>
          {isRemoving
            ? <ActionButton color="error" variant="outlined" busyKey="mig-schema-choice-remove" disabled={usedCount > 0} onClick={() => act('mig-schema-choice-remove', () => store.call('mig-schema/choice/remove', { id, key: mapKey }), { success: 'Removed.' })}>{t('Remove the map')}</ActionButton>
            : <Button color="error" startIcon={<DeleteOutline />} disabled={usedCount > 0} onClick={() => setIsRemoving(true)}>{t('Remove…')}</Button>}
        </Stack>
      )}
    </FormDialog>
  );
});

// ---------- removing a schema

function MigSchemaRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the migration schema {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="mig-schema-remove" onClose={onClose}
      lead={t('The schema leaves the workspace with its maps and what it froze. Its items stay on disk, marked deleted; the plans derived from it keep what they were derived from.')}
      onAction={() => act('mig-schema-remove', () => store.call('mig-schema/remove', { id }), { go: '/mig-schema' })} />
  );
}

export const migSchemaDialogs = {
  'mig-schema-create': MigSchemaCreate, 'mig-schema-table-add': MigSchemaTableAdd, 'mig-schema-freeze': MigSchemaFreeze, 'mig-schema-table': MigSchemaTable,
  'mig-schema-column': MigSchemaColumn, 'mig-schema-choice': MigSchemaChoice, 'mig-schema-remove': MigSchemaRemove,
};
