// The steps of a pipeline, edited (doc/dmt_impl_etl_ops.md#in-the-app): a row per step, in order: its
// operator (those of etl_op.yaml, by group; one that is not for the value at that point of the pipeline
// is greyed, and says so when it is chosen all the same), the parameters the operator declares, a
// label of one's own, its place. Under the steps, a value can be tried through them.
//
//   <EtlStepEditor value onChange typeClass? column? tableOf? isComparison? empty? isTryShown? markIndex? />
//     value       the stepList
//     typeClass   the type class of the value the pipeline starts from (etl-op.js typeClassOf)
//     column      the column the pipeline starts from, when it is known ({ type, targetList?, choice? })
//     isComparison, tableOf(logical)   of a column compared by a check: the steps reading the record a lookup refers
//                 to are offered too, their column chosen among those of its table (tableOf: { name, primaryName,
//                 columnList }, null while it is read, or { error })
//     markIndex   a step marked among the others (the one a card of a drawing is of), its row framed
//
// It knows nothing of what holds the pipeline: a column of a table map, a rule of a check action,
// a column of a key.
import { useEffect, useState } from 'react';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import ListSubheader from '@mui/material/ListSubheader';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ArrowDownwardOutlined from '@mui/icons-material/ArrowDownwardOutlined';
import ArrowUpwardOutlined from '@mui/icons-material/ArrowUpwardOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import EastOutlined from '@mui/icons-material/EastOutlined';
import LabelOutlined from '@mui/icons-material/LabelOutlined';
import { apiCall } from '../api.js';
import { COMPACT_FIELD_SX, SelectField } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { ETL_OP_BY, ETL_TYPE_CLASS_LIST, etlOpGroupList, opIsFit, stepParamText, stepParamValue, stepProblem, stepWalk } from './etl-op.js';

const classLabel = (id) => t(ETL_TYPE_CLASS_LIST.find((one) => one.id === id)?.label ?? id);

// a step reading the record a lookup refers to: which table (a lookup of several), which of its columns
function RecordStepFields({ step, place, tableOf, onChange }) {
  const targetList = place.column?.targetList ?? [];
  const logical = step.table || targetList[0] || '';
  const table = logical ? tableOf(logical) : null;
  const columnList = table?.columnList ?? [];
  // its column not chosen yet: the name its record is known by, once the table is read
  const nameStart = !step.column && columnList.some((one) => one.logical === table?.primaryName) ? table.primaryName : '';
  useEffect(() => { if (nameStart) onChange({ ...step, column: nameStart }); }, [nameStart]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!logical) return <Typography variant="body2" color="warning.main" sx={{ flex: 1 }}>{t('The value here is no lookup: it refers to no record.')}</Typography>;
  return (
    <>
      {targetList.length > 1 && <SelectField isCompact label={t('Table it refers to')} value={logical} onChange={(next) => onChange({ ...step, table: next, column: '' })} sx={{ flex: '0 1 190px', minWidth: 0 }} optionList={targetList.map((one) => ({ value: one, label: one }))} />}
      {table?.error ? <Typography variant="body2" color="error.main" sx={{ flex: 1 }}>{table.error}</Typography>
        : <SelectField isCompact label={table ? t('Column of {table}', { table: table.name || logical }) : t('Reading…')} value={step.column ?? ''} onChange={(next) => onChange({ ...step, column: next })} sx={{ flex: '1 1 260px', minWidth: 0 }}
          optionList={columnList.length || !step.column ? columnList.map((one) => ({ value: one.logical, label: `${one.logical} · ${one.name || one.logical}` })) : [{ value: step.column, label: step.column }]} />}
    </>
  );
}

export function EtlStepEditor({ value, onChange, typeClass = '', column = null, tableOf = () => null, isComparison = false, empty = 'No step: the value goes as it is.', isTryShown = true, markIndex = -1 }) {
  const set = (index, step) => onChange(value.map((one, at) => (at === index ? step : one)));
  const move = (index, delta) => {
    const next = [...value];
    const [one] = next.splice(index, 1);
    next.splice(index + delta, 0, one);
    onChange(next);
  };
  // the type class of the value each step works on: that of the column, then what the steps before make of it
  const walk = stepWalk(value, column, tableOf, typeClass);
  const classList = walk.slice(0, value.length).map((one) => one.typeClass);
  const end = walk[walk.length - 1];
  // what a value that stands for something can go on to: the record it refers to, the label of the option
  const canRefer = isComparison && (end.column?.targetList ?? []).length > 0;
  const canLabel = isComparison && Boolean(end.column?.choice);
  // the table is asked for as soon as the step is offered, so it starts with the name its record is known by
  const referred = canRefer ? tableOf(end.column.targetList[0]) : null;
  const stepNew = (op) => (op === 'lookup' ? { op, column: referred?.primaryName ?? '' } : { op });
  return (
    <Stack spacing={0.75}>
      {value.length === 0 && <Typography variant="body2" color="text.secondary">{t(empty)}</Typography>}
      {value.map((step, index) => {
        const declared = ETL_OP_BY[step.op];
        const groupList = etlOpGroupList(classList[index], { isComparison });
        const isRecord = step.op === 'lookup';
        const isFit = opIsFit(declared, classList[index]);
        return (
          <Box key={index} sx={{ border: 1, borderColor: index === markIndex ? 'primary.main' : 'divider', borderRadius: 1.5, p: 0.75, boxShadow: index === markIndex ? (theme) => `0 0 0 1px ${theme.palette.primary.main}` : 'none' }}>
            <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.75 }}>
              <Typography color="text.secondary" sx={{ fontSize: 12, width: 18, textAlign: 'right', flex: 'none' }}>{index + 1}</Typography>
              <TextField select size="small" value={step.op} onChange={(event) => set(index, { op: event.target.value, ...(step.name ? { name: step.name } : {}) })} sx={{ width: 220, ...COMPACT_FIELD_SX }}
                slotProps={{ htmlInput: { 'aria-label': t('Operator') }, select: { MenuProps: { slotProps: { paper: { sx: { maxHeight: 420 } } } } } }}>
                {groupList.flatMap((group) => [
                  <ListSubheader key={`group:${group.id}`} sx={{ lineHeight: '28px', fontSize: 11.5 }}>{t(group.label)}</ListSubheader>,
                  ...group.opList.map((one) => <MenuItem key={one.id} value={one.id} dense title={t(one.does)} sx={{ fontSize: 13, color: one.isFit ? undefined : 'text.disabled' }}>{t(one.label)}</MenuItem>),
                ])}
                {(!declared || declared.isOffered === false) && <MenuItem value={step.op}>{declared ? t(declared.label) : step.op}</MenuItem>}
              </TextField>
              {isRecord && <RecordStepFields step={step} place={walk[index]} tableOf={tableOf} onChange={(next) => set(index, next)} />}
              {(isRecord ? [] : declared?.paramList ?? []).map((param) => (param.type === 'boolean'
                ? <FormControlLabel key={param.key} control={<Checkbox size="small" checked={Boolean(step[param.key])} onChange={(event) => set(index, { ...step, [param.key]: event.target.checked || undefined })} />} label={<Typography sx={{ fontSize: 13 }}>{t(param.label)}</Typography>} sx={{ mr: 0.5 }} />
                : <TextField key={param.key} size="small" label={t(param.label)} type={param.type === 'number' ? 'number' : 'text'} value={stepParamText(param, step[param.key])}
                  onChange={(event) => set(index, { ...step, [param.key]: stepParamValue(param, event.target.value) })} sx={{ flex: param.type === 'map' ? '1 1 220px' : '0 1 150px', ...COMPACT_FIELD_SX }} />))}
              {!isRecord && step.op !== 'option-label' && <TextField size="small" label={t('Label')} value={step.name ?? ''} onChange={(event) => set(index, { ...step, name: event.target.value || undefined })} sx={{ flex: '0 1 140px', ...COMPACT_FIELD_SX }} />}
              {!isRecord && <Box sx={{ flex: 1 }} />}
              <IconButton size="small" aria-label={t('Up')} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUpwardOutlined sx={{ fontSize: 16 }} /></IconButton>
              <IconButton size="small" aria-label={t('Down')} disabled={index === value.length - 1} onClick={() => move(index, 1)}><ArrowDownwardOutlined sx={{ fontSize: 16 }} /></IconButton>
              <IconButton size="small" aria-label={t('Remove the step')} onClick={() => onChange(value.filter((_, at) => at !== index))}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
            </Stack>
            {/* what the operator does, and what does not fit, in one line under its row */}
            <Typography variant="caption" component="div" color={isFit && !stepProblem(step) ? 'text.secondary' : 'warning.main'} sx={{ pl: '26px', pt: 0.25 }}>
              {stepProblem(step) ? t('Not complete yet: a parameter is missing.')
                : isFit ? t(declared?.does ?? '')
                  : t('For {classes} values: the value here is a {now}.', { classes: (declared?.typeList ?? []).map(classLabel).join(', '), now: classLabel(classList[index]) })}
            </Typography>
          </Box>
        );
      })}
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.75 }}>
        <Button size="small" startIcon={<AddOutlined />} onClick={() => onChange([...value, { op: end.typeClass === 'number' ? 'round' : end.typeClass === 'time' ? 'date-only' : end.typeClass === 'boolean' || end.typeClass === 'choice' || end.typeClass === 'id' ? 'string' : 'trim' }])}>{t('Add a step')}</Button>
        {canRefer && <Button size="small" startIcon={<AccountTreeOutlined />} onClick={() => onChange([...value, stepNew('lookup')])}>{t('A column of its record')}</Button>}
        {canLabel && <Button size="small" startIcon={<LabelOutlined />} onClick={() => onChange([...value, stepNew('option-label')])}>{t('The label of the option')}</Button>}
        {isTryShown && value.length > 0 && !value.some((step) => ETL_OP_BY[step.op]?.isComparison) && <EtlStepTry stepList={value} />}
      </Stack>
    </Stack>
  );
}

// a value tried through the steps: what comes out, or the step that refuses it. Asked of the backend,
// which runs the very functions a migration and a check run
function EtlStepTry({ stepList }) {
  const [text, setText] = useState('');
  const [result, setResult] = useState(null);
  const key = JSON.stringify(stepList);
  useEffect(() => {
    if (text === '' || stepList.some((step) => stepProblem(step))) { setResult(null); return undefined; }
    let isCurrent = true;
    const timer = setTimeout(() => {
      apiCall('etl/step/apply', { stepList, value: text }).then((out) => { if (isCurrent) setResult(out); }).catch((error) => { if (isCurrent) setResult({ isRefused: true, reason: error.message }); });
    }, 250);
    return () => { isCurrent = false; clearTimeout(timer); };
  }, [text, key]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flex: '1 1 320px', minWidth: 0 }}>
      <TextField size="small" label={t('Try a value')} value={text} onChange={(event) => setText(event.target.value)} sx={{ flex: '0 1 200px', ...COMPACT_FIELD_SX }} />
      <EastOutlined sx={{ fontSize: 16, color: 'text.secondary', flex: 'none' }} />
      {/* one line, one height, whatever it says */}
      <Typography noWrap sx={{ fontSize: 13, flex: 1, minWidth: 0, color: result?.isRefused ? 'error.main' : result ? 'text.primary' : 'text.disabled' }}
        title={result?.isRefused ? result.reason : undefined}>
        {!result ? t('what comes out') : result.isRefused ? t('refused: {reason}', { reason: result.reason }) : result.value === null ? t('nothing') : JSON.stringify(result.value)}
      </Typography>
    </Stack>
  );
}
