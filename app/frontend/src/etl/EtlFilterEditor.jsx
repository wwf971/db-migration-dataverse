// A row filter, edited (doc/dmt_impl_etl_ops.md#row-filters): conditions joined by groups, nested as
// deep as needed. A group says how its items are joined (all of, any of, none of); a condition holds
// one column against a value, with the conditions the type of the column allows and a field for a
// value of that type (the options of an option set, yes or no, a number, a time, a text).
//
//   <EtlFilterEditor value onChange columnList choiceByName? />
//     value        the filter as edited: always a group at the top (etl-op.js filterEditStart / filterEditEnd)
//     columnList   the columns of the table: [{ logical, name, type, choice? }]
//     choiceByName the option sets its columns use, by name: { optionList: [{ value, label }] }
//
// A level is told from the one above by a rule at its left and a step in, never by a box in a box.
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import { COMPACT_FIELD_SX } from '../components/index.jsx';
import { t } from '../i18n.js';
import { ETL_FILTER_OP_BY, ETL_FILTER_OP_LIST, ETL_LOGIC_LABEL, ETL_LOGIC_OP_LIST, filterIsGroup, filterValueOf, opIsFit, typeClassOf } from './etl-op.js';

const LOGIC_HINT = { and: 'A row passes when every item holds', or: 'A row passes when at least one item holds', not: 'A row passes when no item holds' };
const TEXT_OP_SET = new Set(['eq', 'ne', 'contains', 'starts-with', 'ends-with', 'in']);
const DEPTH_MAX = 6;

export function EtlFilterEditor({ value, onChange, columnList, choiceByName = {} }) {
  return <FilterGroup node={value} onChange={onChange} columnList={columnList} choiceByName={choiceByName} depth={0} />;
}

function FilterGroup({ node, onChange, onRemove, columnList, choiceByName, depth }) {
  const itemList = node.itemList ?? [];
  const itemSet = (index, item) => onChange({ ...node, itemList: itemList.map((one, at) => (at === index ? item : one)) });
  const itemRemove = (index) => onChange({ ...node, itemList: itemList.filter((_, at) => at !== index) });
  const itemAdd = (item) => onChange({ ...node, itemList: [...itemList, item] });
  return (
    <Box>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5, minHeight: 30 }}>
        <ToggleButtonGroup exclusive size="small" value={node.op} onChange={(event, op) => op && onChange({ ...node, op })} aria-label={t('How the items are joined')}>
          {ETL_LOGIC_OP_LIST.map((op) => (
            <ToggleButton key={op} value={op} title={t(LOGIC_HINT[op])} sx={{ textTransform: 'none', px: 1.25, py: 0.125, fontSize: 12.5 }}>{t(ETL_LOGIC_LABEL[op])}</ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Button size="small" startIcon={<AddOutlined />} onClick={() => itemAdd({ column: '', op: 'eq' })}>{t('Condition')}</Button>
        {depth < DEPTH_MAX && <Button size="small" startIcon={<AddOutlined />} onClick={() => itemAdd({ op: node.op === 'and' ? 'or' : 'and', itemList: [{ column: '', op: 'eq' }] })}>{t('Group')}</Button>}
        {itemList.length === 0 && <Typography variant="body2" color="text.secondary">{depth === 0 ? t('No condition: every row.') : t('An empty group holds for every row.')}</Typography>}
        <Box sx={{ flex: 1 }} />
        {onRemove && <Tooltip title={t('Remove the group')} disableInteractive><IconButton size="small" aria-label={t('Remove the group')} onClick={onRemove}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton></Tooltip>}
      </Stack>
      {itemList.length > 0 && (
        <Stack spacing={0.75} sx={{ mt: 0.75, ml: 0.75, pl: 1.5, borderLeft: 2, borderColor: 'divider' }}>
          {itemList.map((item, index) => (filterIsGroup(item)
            ? <FilterGroup key={index} node={item} onChange={(next) => itemSet(index, next)} onRemove={() => itemRemove(index)} columnList={columnList} choiceByName={choiceByName} depth={depth + 1} />
            : <FilterCondition key={index} node={item} onChange={(next) => itemSet(index, next)} onRemove={() => itemRemove(index)} columnList={columnList} choiceByName={choiceByName} />))}
        </Stack>
      )}
    </Box>
  );
}

const columnLabel = (column) => (column.name && column.name !== column.logical ? `${column.name} (${column.logical})` : column.logical);

function FilterCondition({ node, onChange, onRemove, columnList, choiceByName }) {
  const column = columnList.find((one) => one.logical === node.column) ?? null;
  const typeClass = typeClassOf(column?.type);
  const declared = ETL_FILTER_OP_BY[node.op] ?? ETL_FILTER_OP_BY.eq;
  const optionList = column?.choice ? choiceByName[column.choice]?.optionList ?? [] : [];
  // another column: the condition is kept when it is for the new type, the value given up
  const columnSet = (next) => {
    const nextClass = typeClassOf(next?.type);
    const op = opIsFit(declared, nextClass) ? node.op : 'eq';
    onChange({ column: next?.logical ?? '', op, ...(ETL_FILTER_OP_BY[op].isValued === false ? {} : {}) });
  };
  const opSet = (op) => {
    const next = ETL_FILTER_OP_BY[op];
    const kept = next.isValued === false ? undefined : next.isList ? (Array.isArray(node.value) ? node.value : node.value === undefined ? [] : [node.value]) : Array.isArray(node.value) ? node.value[0] : node.value;
    onChange({ column: node.column, op, ...(kept === undefined ? {} : { value: kept }), ...(node.isCaseIgnored && TEXT_OP_SET.has(op) ? { isCaseIgnored: true } : {}) });
  };
  const valueSet = (value) => onChange({ ...node, value });
  return (
    <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.75 }}>
      <Autocomplete size="small" options={columnList} value={column} onChange={(event, next) => columnSet(next)} getOptionLabel={columnLabel} isOptionEqualToValue={(one, two) => one.logical === two.logical}
        noOptionsText={t('No column by these words')} sx={{ flex: '1 1 220px', maxWidth: 320, ...COMPACT_FIELD_SX }}
        renderInput={(params) => <TextField {...params} placeholder={t('Column')} slotProps={{ htmlInput: { ...params.inputProps, 'aria-label': t('Column') } }} />}
        slotProps={{ listbox: { sx: { fontSize: 13, maxHeight: 300 } } }} />
      <TextField select size="small" value={node.op} onChange={(event) => opSet(event.target.value)} sx={{ width: 150, flex: 'none', ...COMPACT_FIELD_SX }} slotProps={{ htmlInput: { 'aria-label': t('Condition') } }}>
        {ETL_FILTER_OP_LIST.map((one) => <MenuItem key={one.id} value={one.id} dense title={t(one.does)} sx={{ fontSize: 13, color: opIsFit(one, typeClass) ? undefined : 'text.disabled' }}>{t(one.label)}</MenuItem>)}
      </TextField>
      {declared.isValued !== false && <FilterValue node={node} declared={declared} typeClass={typeClass} optionList={optionList} onChange={valueSet} />}
      {typeClass === 'text' && TEXT_OP_SET.has(node.op) && (
        <FormControlLabel control={<Checkbox size="small" checked={Boolean(node.isCaseIgnored)} onChange={(event) => onChange({ ...node, isCaseIgnored: event.target.checked || undefined })} />}
          label={<Typography sx={{ fontSize: 12.5 }}>{t('Ignore case')}</Typography>} sx={{ mr: 0 }} />
      )}
      <Box sx={{ flex: 1 }} />
      <Tooltip title={t('Remove the condition')} disableInteractive><IconButton size="small" aria-label={t('Remove the condition')} onClick={onRemove}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton></Tooltip>
    </Stack>
  );
}

// the field of the value of a condition, by what the column holds: the options of an option set, yes
// or no, a number, a time, a text; of a condition of a list, several
function FilterValue({ node, declared, typeClass, optionList, onChange }) {
  const sx = { flex: '1 1 180px', maxWidth: 300, ...COMPACT_FIELD_SX };
  if (declared.isList) {
    const list = Array.isArray(node.value) ? node.value : [];
    if (optionList.length) {
      return (
        <Autocomplete multiple size="small" options={optionList.map((one) => one.value)} value={list} onChange={(event, next) => onChange(next)} disableCloseOnSelect
          getOptionLabel={(one) => `${one} · ${optionList.find((option) => option.value === one)?.label ?? ''}`} sx={{ flex: '1 1 260px', maxWidth: 420, ...COMPACT_FIELD_SX }}
          renderInput={(params) => <TextField {...params} placeholder={list.length ? '' : t('Options')} slotProps={{ htmlInput: { ...params.inputProps, 'aria-label': t('Options') } }} />} />
      );
    }
    return <TextField size="small" label={t('Values, separated by commas')} value={list.join(', ')} sx={{ ...sx, maxWidth: 420 }}
      onChange={(event) => onChange(event.target.value.split(',').map((one) => filterValueOf(one.trim(), typeClass)).filter((one) => one !== undefined))} />;
  }
  if (optionList.length) {
    return (
      <TextField select size="small" value={node.value ?? ''} onChange={(event) => onChange(event.target.value)} sx={sx} slotProps={{ htmlInput: { 'aria-label': t('Option') } }}>
        {optionList.map((one) => <MenuItem key={String(one.value)} value={one.value} dense sx={{ fontSize: 13 }}>{one.value} · {one.label}</MenuItem>)}
      </TextField>
    );
  }
  if (typeClass === 'boolean') {
    return (
      <TextField select size="small" value={node.value === undefined ? '' : String(Boolean(node.value))} onChange={(event) => onChange(event.target.value === 'true')} sx={{ ...sx, maxWidth: 120 }} slotProps={{ htmlInput: { 'aria-label': t('Value') } }}>
        <MenuItem value="true" dense>{t('yes')}</MenuItem>
        <MenuItem value="false" dense>{t('no')}</MenuItem>
      </TextField>
    );
  }
  return <TextField size="small" type={typeClass === 'number' ? 'number' : 'text'} value={node.value ?? ''} onChange={(event) => onChange(filterValueOf(event.target.value, typeClass))} sx={sx}
    placeholder={typeClass === 'time' ? '2026-01-31, 2026-01-31T09:00:00+09:00' : t('Value')} slotProps={{ htmlInput: { 'aria-label': t('Value') } }} />;
}
