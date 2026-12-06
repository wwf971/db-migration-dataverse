// An option set mapping of Migration check input (doc/chk_impl_input_ui.md#an-option-set-mapping): the values
// of an option set of the source written as those of the target, with what a value it lacks does. A
// resource of its own: the rules of the actions name it. Each of its two option sets is typed (its name,
// its options), or copied once from a column of a table of a database of this tool.
import { observer } from 'mobx-react-lite';
import { useEffect, useState } from 'react';
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import AutoFixHighOutlined from '@mui/icons-material/AutoFixHighOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import EastOutlined from '@mui/icons-material/EastOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import FormatListBulletedOutlined from '@mui/icons-material/FormatListBulletedOutlined';
import HelpOutlineOutlined from '@mui/icons-material/HelpOutlineOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { ActionButton, DataTable, FormDialog, Page, Section, SelectField } from '@wwf971/react-comp-misc/mui';
import { FactTile, FactTileGrid } from '@wwf971/react-comp-misc/mui/FactTile.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { InputPageAction, InputPageState, ProblemLines, TableSearchField, UsedBySection, useInputDetail } from './CheckInputPiece.jsx';
import { INPUT_SAVE_KEY, inputUpdate } from './check-input-act.js';
import { SIDE_LIST, inputNameOf, inputPath } from './check-input-data.js';
import { CHOICE_ON_MISSING_LABEL } from './check-data.js';
import { ON_MISSING_LIST, optionPairPropose } from './mig-plan-data.js';

const CHOICE_TYPE_SET = new Set(['Picklist', 'State', 'Status', 'MultiSelectPicklist']);
// a value as it is shown: with its label when its option set says one
const valueText = (value, optionList) => {
  if (value === null || value === undefined) return t('— written empty');
  const label = (optionList ?? []).find((one) => String(one.value) === String(value))?.label;
  return label ? `${value} · ${label}` : String(value);
};
// a value as it is typed: a whole number is a number (the values of an option set), yes and no as said; nothing is none
function valueOfText(text) {
  const said = String(text ?? '').trim();
  if (said === '') return null;
  if (/^-?\d+$/.test(said)) return Number(said);
  if (said === 'true' || said === 'false') return said === 'true';
  return said;
}

export const CheckInputChoiceMapDetail = observer(function CheckInputChoiceMapDetail({ id }) {
  const detail = useInputDetail('choice-map', id);
  if (!detail || detail.error) return <InputPageState kind="choice-map" id={id} detail={detail} />;
  const mapping = detail.resource;
  const open = (name, param = {}) => store.dialogOpen(name, { id, ...param });
  const sideTile = (side) => {
    const said = mapping[side] ?? {};
    return (
      <FactTile key={side} caption={t(side === 'source' ? 'Option set of the source' : 'Option set of the target')} icon={<FormatListBulletedOutlined />} tone={side === 'source' ? 'info.main' : 'success.main'}
        main={said.choice ? (said.displayName ? `${said.displayName} (${said.choice})` : said.choice) : t('Not named yet')}
        sub={[said.optionList?.length ? t('{count} options', { count: said.optionList.length }) : t('its options are not written'), said.table && said.column ? `${said.table}.${said.column}` : ''].filter(Boolean).join(' · ')}
        onClick={() => open('check-input-choice-side', { side })} actionLabel={t('Change the option set')} />
    );
  };
  return (
    <Page kind="input-choice-map" path={inputPath('choice-map', id)} title={inputNameOf({ ...mapping, nameShown: detail.nameShown }, t)}
      lead={mapping.description || t('Each value of the option set of the source written as one of the target: a column compared through this mapping holds the same option when the target holds what the source value is written as.')}
      action={<InputPageAction detail={detail} />}>
      <Section title={t('Basics')} action={<ActionButton icon={<EditOutlined />} onClick={() => open('check-input-choice-edit')}>{t('Name, description…')}</ActionButton>}>
        <FactTileGrid columnCount={2}>
          {SIDE_LIST.map(sideTile)}
          <FactTile isWide caption={t('A value the mapping lacks')} icon={<HelpOutlineOutlined />} main={t(CHOICE_ON_MISSING_LABEL[mapping.onMissing] ?? mapping.onMissing)}
            sub={t('what a source value without a pair does to its row')} onClick={() => open('check-input-choice-pair')} actionLabel={t('Change')} />
        </FactTileGrid>
      </Section>
      <Section title={t('Pairs')} lead={t('Source value → target value.')} action={<ActionButton icon={<EditOutlined />} variant="contained" onClick={() => open('check-input-choice-pair')}>{t('Edit the pairs…')}</ActionButton>}>
        <ProblemLines problemList={detail.problemList} />
        <Box sx={{ maxHeight: 520, overflowY: 'auto', overscrollBehaviorY: 'contain', border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
          <DataTable tableId="check-input-pair" rowList={(mapping.optionList ?? []).map((one, index) => ({ ...one, index }))} rowKey={(row) => row.index} onRowClick={() => open('check-input-choice-pair')} empty="No pair yet."
            columnList={[
              { key: 'no', title: 'No.', isNum: true, isTight: true, render: (row) => row.index + 1 },
              { key: 'source', title: 'Source value', render: (row) => valueText(row.source, mapping.source?.optionList) },
              { key: 'target', title: 'Target value', render: (row) => valueText(row.target, mapping.target?.optionList) },
            ]} />
        </Box>
      </Section>
      <UsedBySection usedByList={detail.usedByList} />
    </Page>
  );
});

// ---------- forms

function useMapping(id) {
  const [mapping, setMapping] = useState(null);
  useEffect(() => { store.call('check-input/resource/get', { kind: 'choice-map', id }).then((out) => setMapping(out.resource)).catch((error) => { store.errorNote(error, { action: 'check-input-choice-read' }); store.dialogClose(); }); }, [id]);
  return mapping;
}

function ChoiceEdit({ id, onClose }) {
  const mapping = useMapping(id);
  const [form, setForm] = useState(null);
  useEffect(() => { if (mapping && !form) setForm({ name: mapping.name ?? '', description: mapping.description ?? '', note: mapping.note ?? '' }); }, [mapping, form]);
  if (!form) return null;
  return (
    <FormDialog title={t('Name and description')} actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} isDisabled={!form.name.trim()} actionWhy={t('A mapping has a name: the rules name it by it.')} onClose={onClose}
      onAction={() => inputUpdate('choice-map', id, { name: form.name.trim(), description: form.description || null, note: form.note || null })}>
      <TextField autoFocus label={t('Name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
      <TextField label={t('Description')} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} multiline minRows={2} />
      <TextField label={t('Note')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} multiline minRows={2} />
    </FormDialog>
  );
}

// One of the two option sets of a mapping: its name and its options, typed; or copied once from a column of
// a table of a database of this tool (the column chosen among those of the table that hold an option set)
const ChoiceSide = observer(function ChoiceSide({ id, side, onClose }) {
  const mapping = useMapping(id);
  const databaseList = store.listShown(store.databaseList);
  const [form, setForm] = useState(null);
  const [database, setDatabase] = useState(databaseList[side === 'target' ? Math.min(1, databaseList.length - 1) : 0]?.id ?? '');
  const [table, setTable] = useState(null);
  const [columnList, setColumnList] = useState(null);
  const [column, setColumn] = useState('');
  useEffect(() => { if (mapping && !form) setForm({ choice: mapping[side]?.choice ?? '', displayName: mapping[side]?.displayName ?? '', table: mapping[side]?.table ?? '', column: mapping[side]?.column ?? '', optionList: (mapping[side]?.optionList ?? []).map((one) => ({ value: String(one.value ?? ''), label: one.label ?? '' })) }); }, [mapping, form, side]);
  // the columns of the table chosen that hold an option set
  useEffect(() => {
    setColumnList(null);
    setColumn('');
    if (!database || !table) return undefined;
    let isCurrent = true;
    store.call('check-input/table/take', { database, table: table.logical }).then((out) => { if (isCurrent) setColumnList((out.side.table.columnList ?? []).filter((one) => CHOICE_TYPE_SET.has(one.type) && one.choice)); })
      .catch((error) => { if (isCurrent) setColumnList({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [database, table]);
  if (!form) return null;
  const optionSet = (index, patch) => setForm({ ...form, optionList: form.optionList.map((one, at) => (at === index ? { ...one, ...patch } : one)) });
  const take = () => store.run('check-input-choice-take', async () => {
    const out = await store.call('check-input/choice/take', { database, table: table.logical, column });
    setForm({ choice: out.choice, displayName: out.displayName ?? '', table: out.table, column: out.column, optionList: out.optionList.map((one) => ({ value: String(one.value ?? ''), label: one.label ?? '' })) });
    return out;
  }, (out) => t('{count} options copied from {column}', { count: out.optionList.length, column: out.column }));
  const written = { choice: form.choice.trim(), ...(form.displayName ? { displayName: form.displayName } : {}), ...(form.table && form.column ? { table: form.table, column: form.column } : {}),
    ...(form.optionList.length ? { optionList: form.optionList.filter((one) => one.value.trim() !== '').map((one) => ({ value: valueOfText(one.value), label: one.label })) } : {}) };
  return (
    <FormDialog title={t(side === 'source' ? 'Option set of the source' : 'Option set of the target')} width="md" actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} onAction={() => inputUpdate('choice-map', id, { [side]: written })} onClose={onClose}
      lead={t('Its name as the database calls it, and its options: typed here, or copied once from a column of a table.')}>
      {databaseList.length > 0 && (
        <Box sx={{ p: 1.5, border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
          <Typography variant="subtitle2" sx={{ mb: 1.25 }}>{t('Copy it from a column')}</Typography>
          <Stack spacing={1.25}>
            <SelectField label={t('Database')} value={database} onChange={(next) => { setDatabase(next); setTable(null); }} optionList={databaseList.map((one) => ({ value: one.id, label: one.name }))} />
            <TableSearchField database={database} value={table} onChange={setTable} />
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
              <SelectField label={t('Column holding an option set')} value={column} onChange={setColumn} emptyLabel={t('choose one')} sx={{ flex: 1, minWidth: 0 }}
                optionList={Array.isArray(columnList) ? columnList.map((one) => ({ value: one.logical, label: `${one.name || one.logical} · ${one.logical} · ${one.choice}` })) : []} />
              <ActionButton icon={<SaveAltOutlined />} busyKey="check-input-choice-take" disabled={!column} disabledWhy={t(!table ? 'Choose a table first.' : Array.isArray(columnList) && !columnList.length ? 'No column of this table holds an option set.' : 'Choose the column.')} onClick={take}>{t('Copy its options')}</ActionButton>
            </Stack>
            {columnList?.error && <Typography variant="body2" color="warning.main">{columnList.error}</Typography>}
          </Stack>
        </Box>
      )}
      <Stack direction="row" spacing={1.5}>
        <TextField label={t('Name of the option set')} value={form.choice} onChange={(event) => setForm({ ...form, choice: event.target.value })} placeholder="new_contactmethod" sx={{ flex: 1 }} slotProps={{ inputLabel: { shrink: true }, htmlInput: { spellCheck: false } }} />
        <TextField label={t('Display name')} value={form.displayName} onChange={(event) => setForm({ ...form, displayName: event.target.value })} sx={{ flex: 1 }} slotProps={{ inputLabel: { shrink: true } }} />
      </Stack>
      <Typography variant="subtitle2">{t('Options')}</Typography>
      <Box sx={{ maxHeight: 260, overflowY: 'auto', overscrollBehaviorY: 'contain', pr: 0.5 }}>
        <Stack spacing={0.75} sx={{ pt: 0.5 }}>
          {form.optionList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No option written: the pairs are then typed as values.')}</Typography>}
          {form.optionList.map((one, index) => (
            <Stack key={index} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
              <TextField size="small" label={t('Value')} value={one.value} onChange={(event) => optionSet(index, { value: event.target.value })} sx={{ width: 150, flex: 'none' }} slotProps={{ htmlInput: { spellCheck: false } }} />
              <TextField size="small" label={t('Label')} value={one.label} onChange={(event) => optionSet(index, { label: event.target.value })} sx={{ flex: 1, minWidth: 0 }} />
              <IconButton size="small" aria-label={t('Remove')} onClick={() => setForm({ ...form, optionList: form.optionList.filter((_, at) => at !== index) })}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
            </Stack>
          ))}
        </Stack>
      </Box>
      <Box><ActionButton size="small" icon={<AddOutlined />} onClick={() => setForm({ ...form, optionList: [...form.optionList, { value: '', label: '' }] })}>{t('Add an option')}</ActionButton></Box>
    </FormDialog>
  );
});

// a value of a pair: chosen among the options of its side when they are written, else typed
function PairValueField({ label, value, onChange, optionList }) {
  const textList = (optionList ?? []).map((one) => String(one.value));
  const labelOf = (text) => { const found = (optionList ?? []).find((one) => String(one.value) === text); return found?.label ? `${text} · ${found.label}` : text; };
  return (
    <Autocomplete freeSolo size="small" options={textList} value={value} inputValue={value} onInputChange={(event, next) => onChange(next)} onChange={(event, next) => onChange(next ?? '')} getOptionLabel={(one) => String(one)}
      renderOption={(props, one) => { const { key, ...rest } = props; return <Box component="li" key={key} {...rest} sx={{ fontSize: 13 }}>{labelOf(one)}</Box>; }} sx={{ flex: 1, minWidth: 0 }}
      renderInput={(params) => <TextField {...params} label={label} helperText={labelOf(value) !== value ? labelOf(value).slice(value.length + 3) : ' '} slotProps={{ inputLabel: { shrink: true }, htmlInput: { ...params.inputProps, spellCheck: false } }} />} />
  );
}

// the pairs of a mapping, and what a value it lacks does: a draft of the whole list, saved once
function ChoicePair({ id, onClose }) {
  const mapping = useMapping(id);
  const [pairList, setPairList] = useState(null);
  const [onMissing, setOnMissing] = useState('fail');
  useEffect(() => { if (mapping && !pairList) { setPairList((mapping.optionList ?? []).map((one) => ({ source: one.source === null ? '' : String(one.source), target: one.target === null || one.target === undefined ? '' : String(one.target) }))); setOnMissing(mapping.onMissing ?? 'fail'); } }, [mapping, pairList]);
  if (!pairList) return null;
  const set = (index, patch) => setPairList(pairList.map((one, at) => (at === index ? { ...one, ...patch } : one)));
  const sourceList = pairList.map((one) => one.source.trim());
  const problem = sourceList.some((one) => one === '') ? t('Every pair names a source value.') : new Set(sourceList).size !== sourceList.length ? t('A source value is mapped twice.') : '';
  const hasBothOptions = Boolean(mapping.source?.optionList?.length && mapping.target?.optionList?.length);
  const propose = () => setPairList(optionPairPropose(mapping.source, mapping.target).map((one) => ({ source: String(one.source), target: one.target === null || one.target === undefined ? '' : String(one.target) })));
  return (
    <FormDialog title={t('Pairs of the mapping')} width="md" actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} isDisabled={Boolean(problem)} actionWhy={problem} onClose={onClose}
      lead={t('Each value of the source with the value of the target it is written as. A target left empty: the source value is written as nothing.')}
      onAction={() => inputUpdate('choice-map', id, { optionList: pairList.map((one) => ({ source: valueOfText(one.source), target: valueOfText(one.target) })), onMissing })}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1, fontVariantNumeric: 'tabular-nums' }}>{t('{count} pairs', { count: pairList.length })}</Typography>
        <ActionButton size="small" icon={<AutoFixHighOutlined />} disabled={!hasBothOptions} disabledWhy={t('Write the options of both option sets first (the tiles above the pairs): the pairs are proposed from them.')} onClick={propose}>{t('Pair by value, then label')}</ActionButton>
        <ActionButton size="small" icon={<AddOutlined />} onClick={() => setPairList([...pairList, { source: '', target: '' }])}>{t('Add a pair')}</ActionButton>
      </Stack>
      <Box sx={{ maxHeight: 360, overflowY: 'auto', overscrollBehaviorY: 'contain', pr: 0.5 }}>
        <Stack spacing={0.25} sx={{ pt: 0.75 }}>
          {pairList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No pair yet.')}</Typography>}
          {pairList.map((one, index) => (
            <Stack key={index} direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
              <PairValueField label={t('Source value')} value={one.source} onChange={(source) => set(index, { source })} optionList={mapping.source?.optionList} />
              <EastOutlined sx={{ fontSize: 16, color: 'text.secondary', flex: 'none', mt: 1 }} />
              <PairValueField label={t('Target value')} value={one.target} onChange={(target) => set(index, { target })} optionList={mapping.target?.optionList} />
              <IconButton size="small" aria-label={t('Remove')} onClick={() => setPairList(pairList.filter((_, at) => at !== index))} sx={{ mt: 0.5 }}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
            </Stack>
          ))}
        </Stack>
      </Box>
      <SelectField label={t('A value the mapping lacks')} value={onMissing} onChange={setOnMissing} optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(CHOICE_ON_MISSING_LABEL[one]) }))} />
      <Typography variant="body2" color="warning.main" sx={{ minHeight: 20 }}>{pairList.length ? problem : ''}</Typography>
    </FormDialog>
  );
}

export const checkInputChoiceMapDialogs = { 'check-input-choice-edit': ChoiceEdit, 'check-input-choice-side': ChoiceSide, 'check-input-choice-pair': ChoicePair };
