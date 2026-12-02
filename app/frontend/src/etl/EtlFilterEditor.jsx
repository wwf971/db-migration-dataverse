// A row filter, edited (doc/dmt_impl_etl_ops.md#row-filters): a logic expression whose leaves are
// conditions, so the groups (all of, any of, none of, nested as deep as needed) are the general
// LogicEditor's (components/LogicEditor.jsx); this file holds the condition: one column against a
// value, with the conditions the type of the column allows and a field for a value of that type (the
// options of an option set, yes or no, a number, a time, a text).
//
//   <EtlFilterEditor value onChange columnList choiceByName? topAction? />
//     value        the filter as edited: always a group at the top (etl-op.js filterEditStart / filterEditEnd)
//     columnList   the columns of the table: [{ logical, name, type, choice? }]
//     choiceByName the option sets its columns use, by name: { optionList: [{ value, label }] }
//     topAction    buttons beside the top group (conditions added at once: FilterPresetMenu)
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import { COMPACT_FIELD_SX, SelectField } from '@wwf971/react-comp-misc/mui';
import { LogicEditor } from '@wwf971/react-comp-misc/mui/LogicEditor.jsx';
import { t } from '../i18n.js';
import { ETL_FILTER_OP_BY, ETL_FILTER_OP_LIST, filterValueOf, opIsFit, typeClassOf } from './etl-op.js';

const TEXT_OP_SET = new Set(['eq', 'ne', 'contains', 'starts-with', 'ends-with', 'in']);

export function EtlFilterEditor({ value, onChange, columnList, choiceByName = {}, topAction = null }) {
  return (
    <LogicEditor value={value} onChange={onChange} leafNew={() => ({ column: '', op: 'eq' })} leafAddLabel="Condition" topAction={topAction}
      emptyText="No condition: every row." groupEmptyText="An empty group holds for every row."
      renderLeaf={({ leaf, onChange: leafChange, onRemove }) => <FilterCondition node={leaf} onChange={leafChange} onRemove={onRemove} columnList={columnList} choiceByName={choiceByName} />} />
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
      // the options of an option set: searched where the list opens, once they are many
      <SelectField isCompact label={t('Option')} value={node.value ?? ''} onChange={onChange} sx={{ ...sx, flex: '1 1 180px' }}
        optionList={optionList.map((one) => ({ value: one.value, label: `${one.value} · ${one.label ?? ''}` }))} />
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
