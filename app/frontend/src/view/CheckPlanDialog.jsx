// The forms of a check plan (doc/chk_impl_ui.md#the-forms), one level under its page: a plan made from
// a migration schema, a parameter, actions added, one action (its four basic things as tiles: its two
// tables, how its rows are found, which rows are checked, the last two each opening a form of its own;
// its settings, its column rules, a trial of it), a column rule, an option set mapping of the plan, its
// options, removing it. Gathered in checkPlanDialogs, which Check.jsx hands to the dialogs of the app.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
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
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EastOutlined from '@mui/icons-material/EastOutlined';
import EditNoteOutlined from '@mui/icons-material/EditNoteOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import FilterAltOutlined from '@mui/icons-material/FilterAltOutlined';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import { ActionButton, DataTable, DetailDialog, FormDialog, SelectField, TwoLine } from '../components/index.jsx';
import { FactTile, FactTileGrid } from '../components/FactTile.jsx';
import { CheckList } from '../components/FormFields.jsx';
import { EtlFilterEditor } from '../etl/EtlFilterEditor.jsx';
import { EtlPipelineDiagram } from '../etl/EtlPipelineDiagram.jsx';
import { EtlStepEditor } from '../etl/EtlStepEditor.jsx';
import { filterEditEnd, filterEditStart, filterProblem, filterText, stepProblem, typeClassOf } from '../etl/etl-op.js';
import { typeLabelOf } from '../graph/mig-schema-scenes.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { checkPlanNew } from './check-act.js';
import {
  ACTION_KIND_LABEL, ACTION_KIND_LIST, ACTION_KIND_WHAT, CHOICE_BY_LABEL, CHOICE_BY_LIST, CHOICE_MAP_FROM_LABEL, COMPARE_LABEL, COMPARE_LIST, IDENTIFY_BY_LIST, IDENTIFY_LABEL,
  CHOICE_ON_MISSING_LABEL, LOOKUP_BY_LABEL, LOOKUP_BY_LIST, filterWords, identifyText, ruleText,
} from './check-data.js';
import { CompareChip } from './CheckPlan.jsx';
import { ReceiptView } from './CheckReceipt.jsx';
import { act } from './dialog-act.js';
import { ScopeRefField } from '../scope/ScopeRefField.jsx';
import { ColumnExcludeField } from '../suggest/ColumnExcludeField.jsx';
import { SuggestScore } from '../suggest/SuggestScore.jsx';
import { TablePairList } from '../suggest/TablePairList.jsx';
import { COLUMN_EXCLUDE_KEY, columnOptionListRanked, pairChosenList, pairValueStart } from '../suggest/suggest-data.js';
import { useColumnRank } from '../suggest/use-column-rank.js';
import { OptionPairEditor } from './MigSchemaDialog.jsx';
import { ON_MISSING_LIST, optionPairPropose } from './mig-schema-data.js';

const LOOKUP_TYPE_SET = new Set(['Lookup', 'Customer', 'Owner']);
const CHOICE_TYPE_SET = new Set(['Picklist', 'State', 'Status', 'MultiSelectPicklist']);
const TRIAL_ROW_MAX = 200;
// a column of the target is taken for a column of the source without being chosen from this likeliness up (backend suggest MATCH_SCORE_MIN)
const MATCH_SCORE_MIN = 0.7;

function usePlan(id) {
  const [plan, setPlan] = useState(null);
  const load = useCallback(() => store.call('check/plan/get', { id }).then(setPlan).catch((error) => setPlan({ error: error.message })), [id]);
  useEffect(() => { load(); }, [load]);
  return [plan, load];
}

const columnOptionLabel = (column) => `${column.logical} · ${column.name || column.logical} · ${t(typeLabelOf(column.type))}`;
const columnInfo = (column) => [column.name && column.name !== column.logical ? column.name : '', column.logical, t(typeLabelOf(column.type)), column.choice ? t('option set {name}', { name: column.choice }) : ''].filter(Boolean).join(' · ');
// folder: only those of the data folder of the plan (an example's plan is given what its instance has)
const schemaOptionList = (folder) => store.listShown(store.listOfFolder(store.schemaList, folder)).map((one) => ({ value: one.id, label: one.isExample ? `${one.name} (${t('example')})` : one.name }));
const databaseOptionList = (folder) => store.listShown(store.listOfFolder(store.databaseList, folder)).map((one) => ({ value: one.id, label: one.isExample ? `${one.name} (${t('example')})` : one.name }));

// ---------- a plan made from a migration schema

function CheckPlanFromSchema({ schema: schemaGiven = '', onClose }) {
  const [schema, setSchema] = useState(schemaGiven || store.listShown(store.schemaList)[0]?.id || '');
  return (
    <FormDialog title={t('New check plan from a migration schema')} actionLabel={t('Make the plan')} busyKey="check-plan-create" isDisabled={!schema} onClose={onClose}
      lead={t('Its two databases and the schema itself become the parameters of the plan, and every table map that can be checked an action: how its rows are found and how each column is judged are taken from the map, so the check expects what the migration writes.')}
      onAction={() => checkPlanNew({ schema })}>
      <SelectField label={t('Migration schema')} value={schema} onChange={setSchema} optionList={schemaOptionList()} emptyLabel={t('choose one')} />
    </FormDialog>
  );
}

// ---------- a parameter

// what a database is reached through when the plan runs: its first connection, a pool or a connection of it
function throughOptionList(database) {
  return [
    ...store.poolList.filter((one) => one.database === database).map((one) => ({ value: `pool:${one.id}`, label: t('the pool {name} ({count} workers)', { name: one.name, count: one.workerCount }) })),
    ...store.connectionList.filter((one) => (one.databaseList || []).includes(database)).map((one) => ({ value: `connection:${one.id}`, label: t('the connection {name}', { name: one.name }) })),
  ];
}
const throughOf = (value) => (value.startsWith('pool:') ? { pool: value.slice(5) } : value.startsWith('connection:') ? { connection: value.slice(11) } : {});

// the scopes a database parameter may take what is of concern from: those of the plan itself, and those of its database
function useScopeHolderList(planId, database) {
  const [byHolder, setByHolder] = useState({});
  useEffect(() => {
    for (const holder of [planId, database].filter(Boolean)) {
      if (byHolder[holder]) continue;
      store.call('scope/list', { holder }).then((out) => setByHolder((old) => ({ ...old, [holder]: out }))).catch(() => setByHolder((old) => ({ ...old, [holder]: { scopeList: [], holder: { name: '' } } })));
    }
  }, [planId, database]); // eslint-disable-line react-hooks/exhaustive-deps
  return [
    ...(database && byHolder[database] ? [{ holder: database, label: byHolder[database].holder?.name ?? t('the database'), scopeList: byHolder[database].scopeList }] : []),
    ...(byHolder[planId] ? [{ holder: planId, label: t('this plan'), scopeList: byHolder[planId].scopeList }] : []),
  ];
}

const CheckPlanParam = observer(function CheckPlanParam({ id, param, onClose }) {
  const isNew = !param;
  const [form, setForm] = useState(() => ({ type: param?.type ?? 'database', database: param?.database ?? '', schema: param?.schema ?? '',
    through: param?.pool ? `pool:${param.pool}` : param?.connection && !param.isConnectionDefault ? `connection:${param.connection}` : '', paramId: param?.id ?? '',
    tableScope: param?.tableScope ?? null, choiceScope: param?.choiceScope ?? null }));
  const [isRemoving, setIsRemoving] = useState(false);
  const isDatabase = form.type === 'database';
  const folder = store.folderOf(store.checkPlanList.find((one) => one.id === id));
  const holderList = useScopeHolderList(id, isDatabase ? form.database : '');
  const said = isDatabase ? { type: 'database', database: form.database, ...throughOf(form.through), ...(form.tableScope ? { tableScope: form.tableScope } : {}), ...(form.choiceScope ? { choiceScope: form.choiceScope } : {}) }
    : { type: 'mig-schema', schema: form.schema };
  // another database: a scope of the one before is no longer one it may name
  const databaseSet = (database) => setForm({ ...form, database, through: '',
    tableScope: form.tableScope?.holder === id ? form.tableScope : null, choiceScope: form.choiceScope?.holder === id || form.choiceScope?.from === 'tables' ? form.choiceScope : null });
  return (
    <FormDialog title={isNew ? t('Add a parameter') : t('Parameter {id}', { id: param.id })} actionLabel={t('Save')} busyKey="check-plan-param" isDisabled={isDatabase ? !form.database : !form.schema} onClose={onClose}
      lead={t('A parameter is something the plan is given and its actions name by its id: a database instance, with the connection it is reached through when the plan runs, or a migration schema whose table maps and option set mappings the actions may take their rules from.')}
      onAction={() => act('check-plan-param', () => store.call('check/plan/param/set', { id, param: { ...(form.paramId ? { id: form.paramId } : {}), ...said } }), { success: 'Saved.' })}>
      {isNew && (
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{t('What the parameter is')}</Typography>
          <ToggleButtonGroup exclusive size="small" value={form.type} onChange={(event, type) => type && setForm({ ...form, type })}>
            <ToggleButton value="database" sx={{ textTransform: 'none', px: 1.5 }}>{t('A database')}</ToggleButton>
            <ToggleButton value="mig-schema" sx={{ textTransform: 'none', px: 1.5 }}>{t('A migration schema')}</ToggleButton>
          </ToggleButtonGroup>
        </Box>
      )}
      {isDatabase ? (
        <>
          <SelectField label={t('Database')} value={form.database} onChange={databaseSet} optionList={databaseOptionList(folder)} emptyLabel={t('choose one')} />
          <SelectField label={t('Reached through, when the plan runs')} value={form.through} onChange={(through) => setForm({ ...form, through })} emptyLabel={t('its first connection')} optionList={throughOptionList(form.database)} disabled={!form.database} />
          {/* what is of concern of it: everything read, or what a scope keeps of it (the whole scope, or groups of it) */}
          <ScopeRefField label={t('Tables of concern')} type="table" value={form.tableScope} onChange={(tableScope) => setForm({ ...form, tableScope })} holderList={holderList} emptyLabel={t('every table read')} disabled={!form.database}
            helperText={t('A scope of the database, or of this plan.')} />
          <ScopeRefField label={t('Option sets of concern')} type="choice" value={form.choiceScope} onChange={(choiceScope) => setForm({ ...form, choiceScope })} holderList={holderList} emptyLabel={t('every option set read')} isDerivedOffered disabled={!form.database}
            helperText={t('A scope, or those the columns of the tables of concern use.')} />
          <Typography variant="body2" color="text.secondary">{t('The tables and option sets the actions name are those of concern: the active reading of the database (each table as it was read last), narrowed by these scopes. Read the database again on its page to check against what it holds now.')}</Typography>
        </>
      ) : (
        <SelectField label={t('Migration schema')} value={form.schema} onChange={(schema) => setForm({ ...form, schema })} optionList={schemaOptionList(folder)} emptyLabel={t('choose one')} />
      )}
      {isNew && <TextField label={t('Id in the plan')} value={form.paramId} onChange={(event) => setForm({ ...form, paramId: event.target.value.toLowerCase() })} placeholder={isDatabase ? t('source, then target') : 'schema'}
        helperText={t('What the actions call it. Left empty, it is given one.')} slotProps={{ inputLabel: { shrink: true } }} />}
      {!isNew && (
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{t('A parameter something of the plan names is not removed.')}</Typography>
          {isRemoving
            ? <ActionButton color="error" variant="outlined" busyKey="check-plan-param-remove" onClick={() => act('check-plan-param-remove', () => store.call('check/plan/param/remove', { id, param: param.id }), { success: 'Removed.' })}>Remove the parameter</ActionButton>
            : <Button color="error" startIcon={<DeleteOutline />} onClick={() => setIsRemoving(true)}>{t('Remove…')}</Button>}
        </Stack>
      )}
    </FormDialog>
  );
});

// ---------- actions added

// the tables of the active reading of a database parameter, read once per parameter while a form is open
function useTableOf(id, paramList) {
  const [byParam, setByParam] = useState({});
  const key = paramList.filter(Boolean).join('|');
  useEffect(() => {
    for (const param of new Set(paramList.filter(Boolean))) {
      if (byParam[param]) continue;
      store.call('check/plan/table/list', { id, param }).then((out) => setByParam((old) => ({ ...old, [param]: out }))).catch((error) => setByParam((old) => ({ ...old, [param]: { error: error.message, tableList: [], choiceList: [] } })));
    }
  }, [id, key]); // eslint-disable-line react-hooks/exhaustive-deps
  return byParam;
}

// a table of a database parameter, found by words
function TablePick({ label, tableList, value, onChange }) {
  const chosen = tableList.find((one) => one.logical === value) ?? null;
  return (
    <Autocomplete size="small" options={tableList} value={chosen} onChange={(event, next) => onChange(next?.logical ?? '')} getOptionLabel={(one) => `${one.name} (${one.logical})`}
      isOptionEqualToValue={(one, two) => one.logical === two.logical} noOptionsText={t('No table by these words')} sx={{ flex: 1, minWidth: 0 }}
      renderInput={(params) => <TextField {...params} label={label} slotProps={{ inputLabel: { shrink: true } }} placeholder={t('choose one')} />} slotProps={{ listbox: { sx: { fontSize: 13, maxHeight: 300 } } }} />
  );
}

// how the columns of the pairs added are compared at first: matched by their names and types (the
// default), but the columns left out; or nothing compared yet. What is left out is kept for the next
// time as the config of the workspace (check.columnMatchExcludeList), and given back by its button
function useColumnOption() {
  const [option, setOption] = useState({ isMatched: true, excludeList: null, defaultList: [] });
  useEffect(() => {
    store.call('suggest/list').then((out) => setOption((old) => ({ ...old, excludeList: old.excludeList ?? out.columnExcludeList, defaultList: out.columnExcludeDefault, savedList: out.columnExcludeList })))
      .catch(() => setOption((old) => ({ ...old, excludeList: old.excludeList ?? [] })));
  }, []);
  return [option, setOption];
}

function ColumnOptionFields({ option, onChange, columnList }) {
  return (
    <Box>
      <FormControlLabel sx={{ ml: -0.75 }} control={<Checkbox size="small" checked={option.isMatched} onChange={(event) => onChange({ ...option, isMatched: event.target.checked })} />}
        label={<Typography variant="body2">{t('Match the columns of each pair by their names and types, and compare each pair the way its types call for')}</Typography>} />
      <Box sx={{ mt: 0.75 }}>
        <ColumnExcludeField valueList={option.excludeList ?? []} onChange={(excludeList) => onChange({ ...option, excludeList })} defaultList={option.defaultList} columnList={columnList} isDisabled={!option.isMatched || option.excludeList === null}
          helperText={t('Never proposed for comparison: by logical or display name. Kept for the next time.')} />
      </Box>
    </Box>
  );
}

// the modes of adding actions: where the pairs of tables come from
const ADD_MODE_LIST = [['table-map', 'The table maps of a migration schema'], ['concern', 'The tables of concern, paired'], ['pair', 'One pair of tables']];

const CheckPlanActionAdd = observer(function CheckPlanActionAdd({ id, onClose }) {
  const [plan] = usePlan(id);
  const databaseParamList = (plan?.paramList ?? []).filter((one) => one.type === 'database' && !one.isMissing);
  const schemaParamList = (plan?.paramList ?? []).filter((one) => one.type === 'mig-schema' && !one.isMissing);
  const [mode, setMode] = useState('');
  const [schemaParam, setSchemaParam] = useState('');
  const [mapInfo, setMapInfo] = useState(null);
  const [tableList, setTableList] = useState([]);
  const [pair, setPair] = useState({ kind: 'row-compare', sourceParam: '', sourceTable: '', targetParam: '', targetTable: '' });
  const [columnOption, setColumnOption] = useColumnOption();
  // the tables of concern paired: what was suggested, and what a person keeps of it
  const [pairInfo, setPairInfo] = useState(null);
  const [pairValue, setPairValue] = useState({});
  // the tables a source table most likely corresponds to, for one pair
  const [candidateList, setCandidateList] = useState([]);
  // it starts on what the plan can offer: the table maps of its schema when it has one, else its tables of concern paired
  useEffect(() => {
    if (!plan || plan.error || mode) return;
    setMode(schemaParamList.length ? 'table-map' : 'concern');
    setSchemaParam(schemaParamList[0]?.id ?? '');
    setPair((old) => ({ ...old, sourceParam: databaseParamList[0]?.id ?? '', targetParam: (databaseParamList[1] ?? databaseParamList[0])?.id ?? '' }));
  }, [plan]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!schemaParam) return;
    setMapInfo(null);
    store.call('check/plan/table-map/list', { id, param: schemaParam }).then((out) => {
      setMapInfo(out);
      setTableList(out.tableMapList.filter((one) => !one.reason && !one.isUsed).map((one) => one.source));
    }).catch((error) => setMapInfo({ error: error.message, tableMapList: [] }));
  }, [id, schemaParam]);
  const tableBy = useTableOf(id, [pair.sourceParam, pair.targetParam]);
  const sourceTableList = tableBy[pair.sourceParam]?.tableList ?? [];
  const targetTableList = tableBy[pair.targetParam]?.tableList ?? [];
  const usedSet = useMemo(() => new Set(sourceTableList.filter((one) => one.isSource).map((one) => one.logical)), [sourceTableList]);
  // every source table of concern with the target table it most likely corresponds to
  useEffect(() => {
    if (mode !== 'concern' || !pair.sourceParam || !pair.targetParam) return;
    setPairInfo(null);
    let isLive = true;
    store.call('suggest/table/pair', { source: { plan: id, param: pair.sourceParam }, target: { plan: id, param: pair.targetParam } })
      .then((out) => { if (isLive) setPairInfo(out); }).catch((error) => { if (isLive) setPairInfo({ error: error.message, pairList: [] }); });
    return () => { isLive = false; };
  }, [id, mode, pair.sourceParam, pair.targetParam]);
  useEffect(() => { if (pairInfo?.pairList) setPairValue(pairValueStart(pairInfo.pairList, usedSet)); }, [pairInfo, usedSet]);
  // one pair: the source table chosen, its likeliest target tables; the likeliest is taken while none is chosen
  useEffect(() => {
    setCandidateList([]);
    if (mode !== 'pair' || !pair.sourceTable || !pair.targetParam) return;
    let isLive = true;
    store.call('suggest/table/match', { source: { plan: id, param: pair.sourceParam }, table: pair.sourceTable, target: { plan: id, param: pair.targetParam }, limit: 4 }).then((out) => {
      if (!isLive) return;
      setCandidateList(out.candidateList);
      const best = out.candidateList[0];
      if (best && best.score >= 0.6) setPair((old) => (old.targetTable ? old : { ...old, targetTable: best.logical }));
    }).catch(() => {});
    return () => { isLive = false; };
  }, [id, mode, pair.sourceParam, pair.sourceTable, pair.targetParam]);
  const offered = (mapInfo?.tableMapList ?? []).filter((one) => !one.reason);
  const refused = (mapInfo?.tableMapList ?? []).filter((one) => one.reason);
  const chosenList = mode === 'concern' ? pairChosenList(pairInfo?.pairList, pairValue) : [];
  const isReady = mode === 'table-map' ? tableList.length > 0 : mode === 'concern' ? chosenList.length > 0 : Boolean(pair.sourceParam && pair.sourceTable && pair.targetParam && pair.targetTable);
  const columnSaid = pair.kind === 'row-compare' ? { isColumnMatched: columnOption.isMatched, ...(columnOption.isMatched && columnOption.excludeList ? { columnExcludeList: columnOption.excludeList } : {}) } : {};
  const add = mode === 'table-map' ? { from: 'table-map', param: schemaParam, tableList }
    : mode === 'concern' ? { kind: pair.kind, pairList: chosenList.map((one) => ({ source: { param: pair.sourceParam, table: one.source }, target: { param: pair.targetParam, table: one.target } })), ...columnSaid }
      : { kind: pair.kind, source: { param: pair.sourceParam, table: pair.sourceTable }, target: { param: pair.targetParam, table: pair.targetTable }, ...columnSaid };
  const count = mode === 'table-map' ? tableList.length : mode === 'concern' ? chosenList.length : 1;
  const run = () => act('check-plan-action-add', async () => {
    // what is left out is kept for the next time, when it was changed here
    const { excludeList, savedList } = columnOption;
    if (mode !== 'table-map' && columnOption.isMatched && excludeList && JSON.stringify(excludeList) !== JSON.stringify(savedList ?? [])) await store.configSet(COLUMN_EXCLUDE_KEY, excludeList);
    return store.call('check/plan/action/add', { id, add });
  }, { success: (out) => t('{count} actions added.', { count: out.addedList.length }) });
  const paramOptionList = databaseParamList.map((one) => ({ value: one.id, label: `${one.id} · ${one.name}` }));
  const concernOf = (param) => tableBy[param]?.concern;
  return (
    <FormDialog title={t('Add actions')} width="md" busyKey="check-plan-action-add" isDisabled={!isReady} onClose={onClose}
      actionLabel={mode === 'pair' ? t('Add the action') : t('Add {count} actions', { count })}
      lead={t('An action checks one pair of tables. Its rules are taken from a table map of a migration schema given to the plan, or written in it: proposed by matching the columns of the two tables, then yours to change.')}
      onAction={run}>
      {plan?.error && <Alert severity="error">{plan.error}</Alert>}
      <Box>
        <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{t('Where the pairs of tables come from')}</Typography>
        <ToggleButtonGroup exclusive size="small" value={mode} onChange={(event, next) => next && setMode(next)}>
          {ADD_MODE_LIST.map(([value, label]) => <ToggleButton key={value} value={value} disabled={value === 'table-map' && !schemaParamList.length} sx={{ textTransform: 'none', px: 1.5 }}>{t(label)}</ToggleButton>)}
        </ToggleButtonGroup>
        {!schemaParamList.length && <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>{t('The plan is given no migration schema: add one as a parameter to take rules from its table maps.')}</Typography>}
      </Box>
      {mode === 'table-map' && (
        <>
          {schemaParamList.length > 1 && <SelectField label={t('Migration schema parameter')} value={schemaParam} onChange={setSchemaParam} optionList={schemaParamList.map((one) => ({ value: one.id, label: `${one.id} · ${one.name}` }))} />}
          {mapInfo?.error && <Alert severity="error">{mapInfo.error}</Alert>}
          {!mapInfo ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography> : (
            <CheckList valueList={tableList} onChange={setTableList} empty={t('No table map of the schema can be checked.')}
              optionList={offered.map((one) => ({ value: one.source, label: `${one.source} → ${one.target}`, note: [t(IDENTIFY_LABEL[one.match === 'key' ? 'key' : 'guid']), t('{count} columns', { count: one.columnCount }), one.isUsed ? t('an action of the plan takes its rules from it already') : ''].filter(Boolean).join(' · ') }))} />
          )}
          {refused.length > 0 && <Typography variant="caption" color="text.secondary">{t('Not offered')}: {refused.map((one) => `${one.source} (${t(one.reason)})`).join(', ')}</Typography>}
        </>
      )}
      {mode !== 'table-map' && mode !== '' && (
        <>
          <SelectField label={t('What it checks')} value={pair.kind} onChange={(kind) => setPair({ ...pair, kind })} optionList={ACTION_KIND_LIST.map((one) => ({ value: one, label: `${t(ACTION_KIND_LABEL[one])}: ${t(ACTION_KIND_WHAT[one])}` }))} />
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'flex-start' }}>
            <SelectField label={t('Read from')} value={pair.sourceParam} onChange={(sourceParam) => setPair({ ...pair, sourceParam, sourceTable: '', targetTable: '' })} optionList={paramOptionList} sx={{ flex: 1 }}
              helperText={concernOf(pair.sourceParam) ? t('{count} tables of concern', { count: concernOf(pair.sourceParam).tableCount }) : ' '} />
            <SelectField label={t('Looked for in')} value={pair.targetParam} onChange={(targetParam) => setPair({ ...pair, targetParam, targetTable: '' })} optionList={paramOptionList} sx={{ flex: 1 }}
              helperText={concernOf(pair.targetParam) ? t('{count} tables of concern', { count: concernOf(pair.targetParam).tableCount }) : ' '} />
          </Stack>
        </>
      )}
      {mode === 'concern' && (
        <>
          {pairInfo?.error && <Alert severity="error">{pairInfo.error}</Alert>}
          {/* one height while the pairs are read, so the form does not jump when they come */}
          {!pairInfo ? <Box sx={{ height: 398 }}><Typography variant="body2" color="text.secondary">{t('Pairing the tables of concern…')}</Typography></Box>
            : <TablePairList pairList={pairInfo.pairList} targetTableList={targetTableList} value={pairValue} onChange={setPairValue} usedSet={usedSet} />}
        </>
      )}
      {mode === 'pair' && (
        <>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
            <TablePick label={t('Source table')} tableList={sourceTableList} value={pair.sourceTable} onChange={(sourceTable) => setPair({ ...pair, sourceTable, targetTable: '' })} />
            <EastOutlined sx={{ fontSize: 18, color: 'text.disabled', flex: 'none' }} />
            <TablePick label={t('Target table')} tableList={targetTableList} value={pair.targetTable} onChange={(targetTable) => setPair({ ...pair, targetTable })} />
          </Stack>
          {/* the likeliest target tables of the source chosen: one line whatever it holds */}
          <Stack direction="row" spacing={0.75} useFlexGap sx={{ alignItems: 'center', flexWrap: 'wrap', minHeight: 26 }}>
            <Typography variant="caption" color="text.secondary">{candidateList.length ? t('Likely') : pair.sourceTable ? t('No table of the target is likely: choose one.') : t('Choose the source table: its likeliest target tables are proposed.')}</Typography>
            {candidateList.map((one) => (
              <Button key={one.logical} size="small" variant={pair.targetTable === one.logical ? 'outlined' : 'text'} color="inherit" onClick={() => setPair({ ...pair, targetTable: one.logical })}
                sx={{ textTransform: 'none', py: 0, gap: 0.75, fontSize: 12.5 }}>{one.name || one.logical}<SuggestScore score={one.score} reasonList={one.reasonList} /></Button>
            ))}
          </Stack>
          {[pair.sourceParam, pair.targetParam].map((param) => tableBy[param]?.error).filter(Boolean).map((error) => <Alert key={error} severity="warning">{error}</Alert>)}
        </>
      )}
      {mode !== 'table-map' && mode !== '' && pair.kind === 'row-compare' && <ColumnOptionFields option={columnOption} onChange={setColumnOption} columnList={COLUMN_EXCLUDE_OFFER_LIST} />}
    </FormDialog>
  );
});

// the columns every table has, offered while typing what is left out, with the names the platform gives them
const COLUMN_EXCLUDE_OFFER_LIST = [
  { logical: 'createdby', name: '作成者' }, { logical: 'createdon', name: '作成日' }, { logical: 'modifiedby', name: '更新者' }, { logical: 'modifiedon', name: '更新日' },
  { logical: 'ownerid', name: '所有者' }, { logical: 'statecode', name: '状態' }, { logical: 'statuscode', name: 'ステータス' },
];

// ---------- one action

// the rows of the rules of an action: every rule, then every column of the source no rule names
//   [{ index (of the rule; null: none yet), rule, sourceColumn, targetColumn, isImplicit }]
export function ruleRowList(ruleList, sourceTable, targetTable) {
  const columnOf = (table, logical) => (table?.columnList ?? []).find((column) => column.logical === logical) ?? null;
  const rowList = (ruleList ?? []).map((rule, index) => ({ index, rule, sourceColumn: rule.source ? columnOf(sourceTable, rule.source) : null, targetColumn: rule.target ? columnOf(targetTable, rule.target) : null }));
  const named = new Set((ruleList ?? []).map((rule) => rule.source).filter(Boolean));
  for (const column of sourceTable?.columnList ?? []) {
    if (!named.has(column.logical) && column.logical !== sourceTable.primaryId) rowList.push({ index: null, rule: { source: column.logical, compare: 'ignore' }, sourceColumn: column, targetColumn: null, isImplicit: true });
  }
  return rowList;
}

// a filter edited in a form of its own: the conditions, and what they read as
function FilterDialog({ title, lead, value, table, choiceList, onSave, onClose }) {
  const [node, setNode] = useState(() => filterEditStart(value));
  const problem = filterProblem(node);
  const choiceByName = useMemo(() => Object.fromEntries((choiceList ?? []).map((one) => [one.name, one])), [choiceList]);
  const columnLabelOf = (logical) => (table?.columnList ?? []).find((one) => one.logical === logical)?.name || logical;
  const words = filterText(filterEditEnd(node), { word: t, columnLabelOf });
  return (
    <FormDialog title={title} width="md" actionLabel={t('Save')} busyKey="check-plan-action-set" isDisabled={Boolean(problem)} onClose={onClose} lead={lead}
      onAction={() => onSave(filterEditEnd(node))}>
      <EtlFilterEditor value={node} onChange={setNode} columnList={table?.columnList ?? []} choiceByName={choiceByName} />
      {/* what the filter reads as: one line, there in every state */}
      <Typography variant="body2" color={problem ? 'warning.main' : 'text.secondary'} sx={{ minHeight: 40, overflowWrap: 'anywhere' }}>
        {problem ? t('Not complete yet: a condition lacks its column or its value.') : words ? `${t('Rows kept')}: ${words}` : t('Every row is kept.')}
      </Typography>
    </FormDialog>
  );
}

// how a row of the source finds its row of the target: the same id, or a key of columns
function IdentifyFields({ value, onChange, sourceTable, targetTable }) {
  const columnList = value.columnList ?? [];
  const set = (index, patch) => onChange({ ...value, columnList: columnList.map((one, at) => (at === index ? { ...one, ...patch } : one)) });
  return (
    <Stack spacing={0.75}>
      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <SelectField label={t('How a row finds its row in the target')} size="small" value={value.by ?? 'guid'} sx={{ flex: '0 1 260px' }}
          onChange={(by) => onChange({ ...value, by, columnList: by === 'key' && !columnList.length ? [{ source: '', target: '' }] : columnList })}
          optionList={IDENTIFY_BY_LIST.map((one) => ({ value: one, label: t(IDENTIFY_LABEL[one]) }))} />
        <Typography variant="body2" color="text.secondary" sx={{ flex: '1 1 300px' }}>
          {value.by === 'key' ? t('The row of the target holding the same values in these columns. None: the row is missing. Several: an abnormality, reported as such.') : t('The row of the target with the id of the source row.')}
        </Typography>
      </Stack>
      {value.by === 'key' && columnList.map((one, index) => (
        <Box key={index}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <SelectField isCompact label={t('Column of the source')} value={one.source} onChange={(source) => set(index, { source })} sx={{ flex: 1, minWidth: 0 }}
              optionList={(sourceTable?.columnList ?? []).map((column) => ({ value: column.logical, label: columnOptionLabel(column) }))} />
            <EastOutlined sx={{ fontSize: 16, color: 'text.secondary', flex: 'none' }} />
            <SelectField isCompact label={t('Column of the target')} value={one.target} onChange={(target) => set(index, { target })} sx={{ flex: 1, minWidth: 0 }}
              optionList={(targetTable?.columnList ?? []).map((column) => ({ value: column.logical, label: columnOptionLabel(column) }))} />
            <Tooltip title={t('Steps the source value goes through before it is looked for')} disableInteractive>
              <Button size="small" onClick={() => set(index, { isStepShown: !one.isStepShown })} sx={{ flex: 'none' }}>{one.stepList?.length ? t('Steps ({count})', { count: one.stepList.length }) : t('Steps…')}</Button>
            </Tooltip>
            <IconButton size="small" aria-label={t('Remove')} onClick={() => onChange({ ...value, columnList: columnList.filter((_, at) => at !== index) })}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Stack>
          {one.isStepShown && <Box sx={{ mt: 0.75, ml: 1.5 }}><EtlStepEditor value={one.stepList ?? []} onChange={(stepList) => set(index, { stepList })}
            typeClass={typeClassOf((sourceTable?.columnList ?? []).find((column) => column.logical === one.source)?.type)} empty="No step: the value of the source column is looked for as it is." /></Box>}
        </Box>
      ))}
      {value.by === 'key' && <Box><Button size="small" startIcon={<AddOutlined />} onClick={() => onChange({ ...value, columnList: [...columnList, { source: '', target: '' }] })}>{t('Add a column to the key')}</Button></Box>}
    </Stack>
  );
}

// the identify of an action as written: without what only the form keeps
const identifyClean = (identify) => (identify.by === 'key'
  ? { from: 'inline', by: 'key', columnList: (identify.columnList ?? []).filter((one) => one.source && one.target).map((one) => ({ source: one.source, target: one.target, ...(one.stepList?.length ? { stepList: one.stepList } : {}) })) }
  : { from: 'inline', by: 'guid' });

// how the rows of an action are found, in a form of its own. Taken from a table map, it starts from
// what the map says and is written into the action when saved
function IdentifyDialog({ plan, detail, onSave, onClose }) {
  const { action } = detail;
  const isFromMap = action.identify?.from === 'table-map';
  const said = isFromMap ? detail.resolved?.identify : action.identify;
  const [value, setValue] = useState(() => ({ by: said?.by ?? 'guid', columnList: (said?.columnList ?? []).map((one) => ({ source: one.source, target: one.target, ...(one.stepList?.length ? { stepList: one.stepList } : {}) })) }));
  const isKeyOpen = value.by === 'key' && (value.columnList.length === 0 || value.columnList.some((one) => !one.source || !one.target || (one.stepList ?? []).some(stepProblem)));
  const schemaName = (param) => plan?.paramList?.find((one) => one.id === param)?.name ?? param;
  return (
    <FormDialog title={t('Rows found by')} width="md" actionLabel={t('Save')} busyKey="check-plan-action-set" isDisabled={isKeyOpen} onClose={onClose}
      lead={t('Every row of the source checked is looked for in the target: by its id, the same on both sides after a migration that keeps ids, or by a key, the columns whose values together name one row.')}
      onAction={() => onSave(identifyClean(value))}>
      {isFromMap && <Alert severity="info" sx={{ py: 0 }}>{t('Taken from the table map {table} of {schema}. Saved here, it is written in the action, and follows the map no more.', { table: action.identify.table, schema: schemaName(action.identify.param) })}</Alert>}
      <IdentifyFields value={value} onChange={setValue} sourceTable={detail.table.source} targetTable={detail.table.target} />
      {/* what keeps it from being saved: one line, there in every state */}
      <Typography variant="body2" color="warning.main" sx={{ minHeight: 20 }}>{isKeyOpen ? t('Not complete yet: a key names a column of each side for every line of it.') : ''}</Typography>
    </FormDialog>
  );
}

// The four basic things of an action, as tiles alike: the table read from and the table looked
// into (given when it was made), then **how a row finds its row** and **which rows are checked**,
// each a button opening its form (a row count: the rows counted on each side)
function ActionBasics({ plan, detail, onIdentify, onFilter }) {
  const { action } = detail;
  const isCompare = action.kind === 'row-compare';
  const paramName = (param) => plan.paramList.find((one) => one.id === param)?.name ?? param;
  const tableTile = (side, caption) => {
    const table = detail.table?.[side];
    return <FactTile caption={t(caption)} icon={<TableChartOutlined />} main={table?.name || action[side].table} sub={`${paramName(action[side].param)} · ${action[side].table}`} />;
  };
  const filterTile = (key, caption) => {
    const words = action[key] ? filterWords(action[key], t) : '';
    return <FactTile caption={t(caption)} icon={<FilterAltOutlined />} tone={action[key] ? 'info.main' : 'text.secondary'} main={words || t('every row')} title={words}
      sub={action[key] ? t('only the rows these conditions keep') : t('no condition')} onClick={() => onFilter(key)} actionLabel={t('Change')} />;
  };
  const found = detail.resolved ? identifyText(detail.resolved.identify, t) : '';
  return (
    <FactTileGrid columnCount={2}>
      {tableTile('source', 'Source table')}
      {tableTile('target', 'Target table')}
      {isCompare
        ? <FactTile caption={t('Rows found by')} icon={<KeyOutlined />} tone="warning.main" main={found} title={found} onClick={onIdentify} actionLabel={t('Change')}
          sub={action.identify?.from === 'table-map' ? t('as the table map {table} finds them', { table: action.identify.table }) : detail.resolved?.identify?.by === 'key' ? t('the row holding the same values') : t('the row with the id of the source row')} />
        : filterTile('filter', 'Rows of the source counted')}
      {isCompare ? filterTile('filter', 'Rows checked') : filterTile('targetFilter', 'Rows of the target counted')}
    </FactTileGrid>
  );
}

// the settings of an action: its batch size, whether it runs, its note. Its name is changed and it is
// removed from the line of its title (ActionTitleAction)
function ActionSettings({ plan, detail, onSave }) {
  const { action } = detail;
  const start = () => ({ batchSize: action.batchSize ?? '', isDisabled: Boolean(action.isDisabled), note: action.note ?? '' });
  const [form, setForm] = useState(start);
  const isCompare = action.kind === 'row-compare';
  const isDirty = JSON.stringify(form) !== JSON.stringify(start());
  const save = () => onSave({ ...action, batchSize: form.batchSize === '' ? undefined : Number(form.batchSize), isDisabled: form.isDisabled || undefined, note: form.note || undefined });
  return (
    <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1.25, border: 1, borderColor: 'divider', borderRadius: 1.5, p: 1.5, pt: 2, flex: 'none' }}>
      {isCompare && <TextField size="small" type="number" label={t('Rows per batch')} value={form.batchSize} onChange={(event) => setForm({ ...form, batchSize: event.target.value })} placeholder={String(plan.option?.batchSize ?? '')}
        slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: '0 1 150px' }} />}
      <TextField size="small" label={t('Note')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} placeholder={t('What is worth knowing of this action')}
        slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: '1 1 260px' }} />
      <FormControlLabel sx={{ mr: 0 }} control={<Switch size="small" checked={form.isDisabled} onChange={(event) => setForm({ ...form, isDisabled: event.target.checked })} />}
        label={<Typography sx={{ fontSize: 13.5 }}>{t('Switched off: left out when the plan runs')}</Typography>} />
      <ActionButton variant="contained" busyKey="check-plan-action-set" disabled={!isDirty} onClick={save} sx={{ ml: 'auto' }}>Save the settings</ActionButton>
    </Stack>
  );
}

// beside the title of an action: renaming it (its name is its own, else its two tables) and removing it
function ActionTitleAction({ action, nameDefault, onRename, onRemove }) {
  const [isRenaming, setIsRenaming] = useState(false);
  const [isRemoving, setIsRemoving] = useState(false);
  const [name, setName] = useState('');
  const rename = () => { onRename(name.trim()); setIsRenaming(false); };
  return (
    <>
      <Tooltip title={t('Rename')} disableInteractive>
        <IconButton size="small" aria-label={t('Rename')} onClick={() => { setName(action.name ?? ''); setIsRenaming(true); }} sx={{ color: 'text.disabled', borderRadius: 1.5, p: 0.5, '&:hover': { color: 'text.primary' } }}>
          <EditOutlined sx={{ fontSize: 17 }} />
        </IconButton>
      </Tooltip>
      <Tooltip title={t('Remove…')} disableInteractive>
        <IconButton size="small" aria-label={t('Remove…')} onClick={() => setIsRemoving(true)} sx={{ color: 'text.disabled', borderRadius: 1.5, p: 0.5, '&:hover': { color: 'error.main' } }}>
          <DeleteOutline sx={{ fontSize: 18 }} />
        </IconButton>
      </Tooltip>
      {isRenaming && (
        <FormDialog title={t('Rename the action')} actionLabel={t('Rename')} busyKey="check-plan-action-set" onAction={rename} onClose={() => setIsRenaming(false)}
          lead={t('Left empty, the action is named by its two tables: {name}', { name: nameDefault })}>
          <TextField autoFocus label={t('Name')} value={name} placeholder={nameDefault} onChange={(event) => setName(event.target.value)} slotProps={{ inputLabel: { shrink: true } }}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || event.nativeEvent.isComposing) return;
              // the key ends here: it would press the button the focus goes back to, and open the form again
              event.preventDefault();
              rename();
            }} />
        </FormDialog>
      )}
      {isRemoving && (
        <FormDialog title={t('Remove the action {name}?', { name: action.name || nameDefault })} actionLabel={t('Remove it from the plan')} actionColor="error" busyKey="check-plan-action-remove"
          lead={t('Only the action goes: its tables, the rules of other actions and the executions made before are left as they are.')} onAction={onRemove} onClose={() => setIsRemoving(false)} />
      )}
    </>
  );
}

// opened from the scenes of the plan at one thing of the action (graph/check-plan-scenes.js): ruleKey (a
// column rule: the source column, or target:{column} of a constant), filterKey (which rows are checked:
// filter, or targetFilter of a row count), isIdentify (how its rows are found), isConstNew (a constant
// column made), isTrial (run at once on its first rows). That form alone is shown, closing with it;
// a rule taken from a table map cannot be changed there, so the form of the action is shown instead
const FILTER_LEAD = 'Conditions on the columns of the table, joined by groups: all of, any of, none of, nested as needed. With no condition, every row. The tool judges them on the rows it reads, so they mean the same whatever the database is reached through.';
const CheckPlanAction = observer(function CheckPlanAction({ id, action: actionId, ruleKey = '', filterKey: filterKeyInitial = '', isIdentify: isIdentifyInitial = false, isConstNew = false, isTrial = false, onClose }) {
  const [plan] = usePlan(id);
  const [detail, setDetail] = useState(null);
  const [editing, setEditing] = useState(null);
  const [filterKey, setFilterKey] = useState(filterKeyInitial);
  const [isIdentify, setIsIdentify] = useState(isIdentifyInitial);
  const [trial, setTrial] = useState(null);
  const load = useCallback(() => store.call('check/plan/action/get', { id, action: actionId }).then(setDetail).catch((error) => setDetail({ error: error.message })), [id, actionId]);
  useEffect(() => { load(); }, [load]);
  const action = detail?.action;
  const isCompare = action?.kind === 'row-compare';
  const isRuleOwn = isCompare && action.column?.from !== 'table-map';
  const ruleList = isCompare ? (isRuleOwn ? action.column?.columnList ?? [] : detail.resolved?.ruleList ?? []) : [];
  const rowList = useMemo(() => (detail && !detail.error && isCompare ? ruleRowList(ruleList, detail.table.source, detail.table.target) : []), [detail]); // eslint-disable-line react-hooks/exhaustive-deps
  // every change is written at once, the whole action: the page behind reads everything again
  const save = (next, done) => store.run('check-plan-action-set', async () => {
    setDetail(await store.call('check/plan/action/set', { id, action: actionId, data: JSON.parse(JSON.stringify(next)) }));
    store.refresh();
    done?.();
  });
  const ruleSave = (row, rule) => {
    const list = [...(action.column?.columnList ?? [])];
    if (row.index === null) list.push(rule); else list[row.index] = rule;
    save({ ...action, column: { from: 'inline', columnList: list } }, () => setEditing(null));
  };
  const ruleRemove = (row) => save({ ...action, column: { from: 'inline', columnList: (action.column?.columnList ?? []).filter((_, at) => at !== row.index) } }, () => setEditing(null));
  const inline = () => store.run('check-plan-action-inline', async () => { setDetail(await store.call('check/plan/action/inline', { id, action: actionId })); store.refresh(); }, 'Its rules are written in the action now.');
  const tryRun = () => store.run('check-plan-action-try', async () => setTrial((await store.call('check/plan/action/run', { id, action: actionId, rowMax: TRIAL_ROW_MAX })).receipt));
  const choiceMapName = (ref) => (ref?.from === 'plan' ? plan?.choiceMapList?.find((one) => one.key === ref.key)?.name ?? ref.key : ref?.from === 'schema' ? ref.key : ref?.from === 'inline' ? t('its own map') : '');
  const schemaName = (param) => plan?.paramList.find((one) => one.id === param)?.name ?? param;
  const title = detail?.resolved?.name || action?.name || (action ? `${action.source.table} → ${action.target.table}` : t('Reading…'));
  const filterSide = filterKey === 'targetFilter' ? 'target' : 'source';
  const filterTitle = t(filterKey === 'targetFilter' ? 'Rows of the target counted' : isCompare ? 'Rows of the source checked' : 'Rows of the source counted');
  // opened at one thing: found once the action is read
  const [isSole, setIsSole] = useState(Boolean(filterKeyInitial) || isIdentifyInitial);
  useEffect(() => {
    if (!detail || detail.error || !isCompare) return;
    if (ruleKey && isRuleOwn) {
      const isConst = ruleKey.startsWith('target:');
      const row = rowList.find((one) => (isConst ? !one.rule.source && one.rule.target === ruleKey.slice(7) : one.rule.source === ruleKey));
      if (row) { setEditing(row); setIsSole(true); }
    }
    if (isConstNew && isRuleOwn) { setEditing({ index: null, rule: { compare: 'pipeline', target: '', stepList: [{ op: 'const', value: '' }] }, sourceColumn: null, targetColumn: null, isConst: true }); setIsSole(true); }
  }, [detail === null]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (isTrial && detail?.isRunnable) tryRun(); }, [Boolean(detail?.isRunnable)]); // eslint-disable-line react-hooks/exhaustive-deps
  if (isSole) {
    if (!detail || !plan) return null;
    return (
      <>
        {editing && <RuleEditor plan={plan} detail={detail} row={editing} onSave={(rule) => { const list = [...(action.column?.columnList ?? [])]; if (editing.index === null) list.push(rule); else list[editing.index] = rule; save({ ...action, column: { from: 'inline', columnList: list } }, onClose); }}
          onRemove={editing.index === null ? null : () => save({ ...action, column: { from: 'inline', columnList: (action.column?.columnList ?? []).filter((_, at) => at !== editing.index) } }, onClose)} onClose={onClose} />}
        {filterKey && <FilterDialog title={filterTitle} value={action[filterKey]} table={detail.table[filterSide]} choiceList={detail.choice[filterSide]} lead={t(FILTER_LEAD)}
          onSave={(node) => save({ ...action, [filterKey]: node ?? undefined }, onClose)} onClose={onClose} />}
        {isIdentify && isCompare && <IdentifyDialog plan={plan} detail={detail} onSave={(identify) => save({ ...action, identify }, onClose)} onClose={onClose} />}
      </>
    );
  }
  const nameDefault = action ? (action.name ? `${detail?.table?.source?.name || action.source.table} → ${detail?.table?.target?.name || action.target.table}` : title) : '';
  return (
    <DetailDialog title={title} width="lg" onClose={onClose}
      titleAction={action && <ActionTitleAction action={action} nameDefault={nameDefault} onRename={(name) => save({ ...action, name: name || undefined })}
        onRemove={() => act('check-plan-action-remove', () => store.call('check/plan/action/remove', { id, action: actionId }), { success: 'Removed.' })} />}
      headerActions={detail?.isRunnable && <ActionButton icon={<ScienceOutlined />} busyKey="check-plan-action-try" onClick={tryRun} title={t('Run it now on its first {count} rows: nothing is kept', { count: TRIAL_ROW_MAX })}>Try it</ActionButton>}>
      {detail?.error && <Alert severity="error">{detail.error}</Alert>}
      {detail && !detail.error && plan && !plan.error && (
        <>
          {/* its four basic things, alike: its two tables, how a row finds its row, which rows are checked */}
          <ActionBasics plan={plan} detail={detail} onIdentify={() => setIsIdentify(true)} onFilter={setFilterKey} />
          <ActionSettings key={JSON.stringify([action.batchSize, action.isDisabled, action.note])} plan={plan} detail={detail} onSave={(next) => save(next)} />
          {detail.problemList.length > 0 && (
            <Box sx={{ flex: 'none', maxHeight: 104, overflowY: 'auto' }}>
              {detail.problemList.map((one, index) => <Alert key={index} severity={one.level === 'error' ? 'error' : one.level === 'warning' ? 'warning' : 'info'} sx={{ py: 0, mb: 0.5, '& .MuiAlert-message': { fontSize: 12.5 } }}>{one.where.includes(' · ') ? `${one.where.split(' · ').slice(1).join(' · ')}: ` : ''}{one.message}</Alert>)}
            </Box>
          )}
          {isCompare && (
            <>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flex: 'none', minHeight: 32 }}>
                <Typography variant="subtitle2" sx={{ flex: 'none' }}>{t('Column rules')}</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ flex: 1, minWidth: 0 }}>
                  {isRuleOwn ? t('Written in the action: a row opens its rule.') : t('Taken from the table map {table} of {schema}: what the migration writes is what the check expects. Write them into the action to change them.', { table: action.column.table, schema: schemaName(action.column.param) })}
                </Typography>
                {isRuleOwn
                  ? <Button size="small" startIcon={<AddOutlined />} onClick={() => setEditing({ index: null, rule: { compare: 'pipeline', target: '', stepList: [{ op: 'const', value: '' }] }, sourceColumn: null, targetColumn: null, isConst: true })}>{t('A constant column')}</Button>
                  : <ActionButton size="small" icon={<EditNoteOutlined />} busyKey="check-plan-action-inline" onClick={inline}>Write them into the action</ActionButton>}
              </Stack>
              <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
                <DataTable rowList={rowList} rowKey={(row) => `${row.index}:${row.rule.source ?? ''}:${row.rule.target ?? ''}`} onRowClick={isRuleOwn ? setEditing : undefined} empty="No column."
                  columnList={[
                    { key: 'source', title: 'Column of the source', render: (row) => (row.rule.source ? <TwoLine main={row.sourceColumn?.name || row.rule.source} sub={`${row.rule.source} · ${t(typeLabelOf(row.sourceColumn?.type))}`} /> : <Typography variant="body2" color="text.secondary">{t('none: a constant')}</Typography>) },
                    { key: 'compare', title: 'Comparison', isNoWrap: true, render: (row) => (
                      <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}><CompareChip compare={row.rule.compare} />{row.isImplicit && <Typography variant="caption" color="text.disabled">{t('no rule')}</Typography>}</Stack>) },
                    { key: 'target', title: 'Column of the target', render: (row) => (row.rule.compare !== 'ignore' && row.rule.target ? <TwoLine main={row.targetColumn?.name || row.rule.target} sub={`${row.rule.target} · ${t(typeLabelOf(row.targetColumn?.type))}`} /> : '') },
                    { key: 'detail', title: 'How it is judged the same', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.isImplicit ? '' : ruleText(row.rule, t, choiceMapName)}</Typography> },
                  ]} />
              </Box>
            </>
          )}
        </>
      )}
      {editing && <RuleEditor plan={plan} detail={detail} row={editing} onSave={(rule) => ruleSave(editing, rule)} onRemove={editing.index === null ? null : () => ruleRemove(editing)} onClose={() => setEditing(null)} />}
      {filterKey && <FilterDialog title={filterTitle} value={action[filterKey]} table={detail.table[filterSide]} choiceList={detail.choice[filterSide]} lead={t(FILTER_LEAD)}
        onSave={(node) => save({ ...action, [filterKey]: node ?? undefined }, () => setFilterKey(''))} onClose={() => setFilterKey('')} />}
      {isIdentify && isCompare && <IdentifyDialog plan={plan} detail={detail} onSave={(identify) => save({ ...action, identify }, () => setIsIdentify(false))} onClose={() => setIsIdentify(false)} />}
      {trial && (
        <DetailDialog title={t('Trial: {name}', { name: title })} width="lg" onClose={() => setTrial(null)}>
          <Alert severity="info" sx={{ py: 0, flex: 'none' }}>{t('The action run now on its first {count} rows, as the function it is: nothing of it is kept. An execution checks every row, in batches.', { count: TRIAL_ROW_MAX })}</Alert>
          <ReceiptView receipt={trial} />
        </DetailDialog>
      )}
    </DetailDialog>
  );
});

// ---------- one column rule

const choiceMapValueOf = (ref) => (ref?.from === 'plan' ? `plan:${ref.key}` : ref?.from === 'schema' ? `schema:${ref.param}:${ref.key}` : ref?.from === 'inline' ? 'inline' : '');

// the rule as written: what its way of comparing does not use is left out
export function ruleClean(rule, { isTargetStepShown = false } = {}) {
  const isCompared = rule.compare && rule.compare !== 'ignore';
  const choiceBy = rule.choice?.by ?? 'value';
  const out = { compare: rule.compare };
  if (rule.source) out.source = rule.source;
  if (isCompared && rule.target) out.target = rule.target;
  if (rule.compare === 'pipeline') {
    if (rule.stepList?.length) out.stepList = rule.stepList;
    if (isTargetStepShown && rule.targetStepList?.length) out.targetStepList = rule.targetStepList;
  }
  if (rule.compare === 'lookup') out.lookup = { by: rule.lookup?.by ?? 'id', ...(rule.lookup?.isNameChecked && (rule.lookup?.by ?? 'id') === 'id' ? { isNameChecked: true } : {}) };
  if (rule.compare === 'choice') out.choice = choiceBy === 'map' ? { by: 'map', map: rule.choice.map } : { by: choiceBy };
  if (rule.compare === 'ignore' && rule.reason) out.reason = rule.reason;
  if (rule.note) out.note = rule.note;
  return out;
}

// The fields of one rule: how a column is judged the same, and what that way needs (the column of the
// target, the steps, the way a lookup or an option set is compared, why it is not compared, a note).
// Controlled: rule, onRuleChange(next, { isTyped }) (isTyped: a text being typed, one step of history
// while it is). The form of a rule in the action dialog (RuleEditor), and the card of a line in the
// scenes of a plan (CheckRuleCard.jsx): one way to say a rule, wherever it is said.
// row: { rule (as first written), sourceColumn, isConst, isImplicit }
// isCompact: the ways of comparing in a narrower row (the card of a line)
export function RuleFields({ plan, detail, row, rule, onRuleChange, isTargetStepShown, onTargetStepShow, isTargetChosen = true, isCompact = false }) {
  const setRule = (next, isTyped = false) => onRuleChange(next, { isTyped });
  const [schemaMapList, setSchemaMapList] = useState([]);
  const sourceTable = detail.table.source;
  const targetTable = detail.table.target;
  const sourceColumn = row.sourceColumn;
  const targetColumn = (targetTable?.columnList ?? []).find((one) => one.logical === rule.target) ?? null;
  const sourceChoice = sourceColumn?.choice ? detail.choice.source.find((one) => one.name === sourceColumn.choice) ?? null : null;
  const targetChoice = targetColumn?.choice ? detail.choice.target.find((one) => one.name === targetColumn.choice) ?? null : null;
  const schemaParamList = plan.paramList.filter((one) => one.type === 'mig-schema' && !one.isMissing);
  useEffect(() => {
    Promise.all(schemaParamList.map((param) => store.call('check/plan/table-map/list', { id: plan.id, param: param.id }).then((out) => out.choiceMapList.map((one) => ({ ...one, param: param.id, paramName: param.name }))).catch(() => [])))
      .then((list) => setSchemaMapList(list.flat()));
  }, [plan.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const isCompared = rule.compare && rule.compare !== 'ignore';
  // the columns of the target this column most likely corresponds to: offered first, each saying how likely
  const rankList = useColumnRank({ plan: plan.id, source: detail.action?.source, column: sourceColumn?.logical, target: detail.action?.target });
  // a way of comparing chosen: the target column of the same name when none is named yet (else the
  // likeliest, when one is likely enough), and what the way needs to start from
  const compareSet = (compare) => {
    const sameName = (targetTable?.columnList ?? []).find((one) => one.logical === rule.source)?.logical ?? rankList.find((one) => one.score >= MATCH_SCORE_MIN)?.logical;
    const next = { ...rule, compare, target: rule.target || (compare !== 'ignore' ? sameName : undefined) };
    if (compare === 'lookup' && !next.lookup) next.lookup = { by: 'id' };
    if (compare === 'choice' && !next.choice) next.choice = { by: 'value' };
    setRule(next);
  };
  const choiceBy = rule.choice?.by ?? 'value';
  const mapValue = choiceMapValueOf(rule.choice?.map);
  const mapOptionList = [
    ...(plan.choiceMapList ?? []).map((one) => ({ value: `plan:${one.key}`, label: `${t('the plan')}: ${one.name || one.key} (${one.source?.choice} → ${one.target?.choice})` })),
    ...schemaMapList.map((one) => ({ value: `schema:${one.param}:${one.key}`, label: `${one.paramName}: ${one.name} (${one.source} → ${one.target})` })),
    { value: 'inline', label: t('Its own mapping, written here') },
  ];
  const mapSet = (value) => {
    const [from, ...rest] = value.split(':');
    const map = from === 'plan' ? { from: 'plan', key: rest.join(':') } : from === 'schema' ? { from: 'schema', param: rest[0], key: rest.slice(1).join(':') }
      : { from: 'inline', optionList: rule.choice?.map?.optionList ?? optionPairPropose(sourceChoice, targetChoice), onMissing: rule.choice?.map?.onMissing ?? 'fail' };
    setRule({ ...rule, choice: { by: 'map', map } });
  };
  const columnSide = (column, logical) => (column ? { title: column.name || column.logical, text: `${column.logical} · ${t(typeLabelOf(column.type))}` } : logical ? { title: logical, text: '' } : null);
  return (
    <>
      {rule.source && (
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{t('How the column is judged the same')}</Typography>
          <ToggleButtonGroup exclusive size="small" value={rule.compare} onChange={(event, compare) => compare && compareSet(compare)} sx={{ flexWrap: 'wrap' }}>
            {COMPARE_LIST.map((compare) => <ToggleButton key={compare} value={compare} sx={{ textTransform: 'none', px: isCompact ? 1 : 1.5, ...(isCompact ? { fontSize: 12.5, py: 0.5 } : {}) }}>{t(COMPARE_LABEL[compare])}</ToggleButton>)}
          </ToggleButtonGroup>
        </Box>
      )}
      {isCompared && isTargetChosen && <SelectField label={t('Column of the target')} value={rule.target ?? ''} onChange={(target) => setRule({ ...rule, target })} emptyLabel={t('choose one')}
        optionList={columnOptionListRanked(targetTable?.columnList ?? [], rankList, columnOptionLabel, t)} />}
      {isCompared && targetColumn && <Typography variant="caption" color="text.secondary">{t('Target')}: {columnInfo(targetColumn)}</Typography>}
      {rule.compare === 'same' && <Typography variant="body2" color="text.secondary">{t('The two values are the same as their type means it: nothing and an empty text are one, two times are held as moments, two numbers as numbers, two ids without case.')}</Typography>}
      {rule.compare === 'pipeline' && (
        <Stack spacing={1.25}>
          <Box>
            <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{rule.source ? t('Steps of the source value, in order') : t('The value the target must hold')}</Typography>
            <EtlStepEditor value={rule.stepList ?? []} onChange={(stepList) => setRule({ ...rule, stepList }, true)} typeClass={typeClassOf(sourceColumn?.type)} empty="No step: the value of the source as it is." />
          </Box>
          {isTargetStepShown ? (
            <Box>
              <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Steps of the target value, before the two are held together')}</Typography>
              <EtlStepEditor value={rule.targetStepList ?? []} onChange={(targetStepList) => setRule({ ...rule, targetStepList }, true)} typeClass={typeClassOf(targetColumn?.type)} empty="No step: the value of the target as it is." />
            </Box>
          ) : <Box><Button size="small" startIcon={<AddOutlined />} onClick={onTargetStepShow}>{t('Steps on the target value too')}</Button></Box>}
        </Stack>
      )}
      {rule.compare === 'lookup' && (
        <Stack spacing={0.5}>
          <RadioGroup value={rule.lookup?.by ?? 'id'} onChange={(event) => setRule({ ...rule, lookup: { ...rule.lookup, by: event.target.value } })}>
            {LOOKUP_BY_LIST.map((by) => (
              <Box key={by}>
                <FormControlLabel value={by} control={<Radio size="small" />} label={<Typography sx={{ fontSize: 13.5 }}>{t(LOOKUP_BY_LABEL[by])}</Typography>} />
                {/* the name beside the id is a choice of the way by id alone, so it stands under it */}
                {by === 'id' && (rule.lookup?.by ?? 'id') === 'id' && (
                  <Box sx={{ pl: 3.5 }}>
                    <FormControlLabel control={<Checkbox size="small" checked={Boolean(rule.lookup?.isNameChecked)} onChange={(event) => setRule({ ...rule, lookup: { ...rule.lookup, isNameChecked: event.target.checked } })} />}
                      label={<Typography sx={{ fontSize: 13.5 }}>{t('And the same name: the primary name of the record each refers to')}</Typography>} />
                  </Box>
                )}
              </Box>
            ))}
          </RadioGroup>
          {!(LOOKUP_TYPE_SET.has(sourceColumn?.type) && LOOKUP_TYPE_SET.has(targetColumn?.type)) && targetColumn && <Alert severity="warning" sx={{ py: 0 }}>{t('Not a lookup on both sides: a name is only known of a lookup.')}</Alert>}
        </Stack>
      )}
      {rule.compare === 'choice' && (
        <Stack spacing={1}>
          <RadioGroup row value={choiceBy} onChange={(event) => (event.target.value === 'map' ? mapSet(mapValue || mapOptionList[0].value) : setRule({ ...rule, choice: { by: event.target.value } }))}>
            {CHOICE_BY_LIST.map((by) => <FormControlLabel key={by} value={by} control={<Radio size="small" />} label={<Typography sx={{ fontSize: 13.5 }}>{t(CHOICE_BY_LABEL[by])}</Typography>} />)}
          </RadioGroup>
          {!(CHOICE_TYPE_SET.has(sourceColumn?.type) && CHOICE_TYPE_SET.has(targetColumn?.type)) && targetColumn && choiceBy !== 'value' && <Alert severity="warning" sx={{ py: 0 }}>{t('Not an option set column on both sides.')}</Alert>}
          {choiceBy === 'label' && <Typography variant="body2" color="text.secondary">{t('The label of the option each side holds, as its option set was read: the values may differ.')}</Typography>}
          {choiceBy === 'map' && <SelectField label={t('Option set mapping')} value={mapValue} onChange={mapSet} emptyLabel={t('choose one')} optionList={mapOptionList} />}
          {choiceBy === 'map' && rule.choice?.map?.from === 'inline' && (
            <>
              <OptionPairEditor sourceChoice={sourceChoice} targetChoice={targetChoice} value={rule.choice.map.optionList ?? []} onChange={(optionList) => setRule({ ...rule, choice: { by: 'map', map: { ...rule.choice.map, optionList } } })} />
              <SelectField label={t('A value the map lacks')} value={rule.choice.map.onMissing ?? 'fail'} onChange={(onMissing) => setRule({ ...rule, choice: { by: 'map', map: { ...rule.choice.map, onMissing } } })}
                optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(CHOICE_ON_MISSING_LABEL[one]) }))} />
            </>
          )}
        </Stack>
      )}
      {rule.compare === 'ignore' && <TextField label={t('Why it is not compared')} value={rule.reason ?? ''} onChange={(event) => setRule({ ...rule, reason: event.target.value }, true)} multiline minRows={2} />}
      {!rule.compare && <Typography variant="body2" color="text.secondary">{t('The column has no rule yet: it is not compared until a way is chosen.')}</Typography>}
      {/* the rule as a pipeline: the source value through its steps, held against the target (or ended on the card Not compared) */}
      {['same', 'pipeline', 'ignore'].includes(rule.compare) && (
        <EtlPipelineDiagram source={columnSide(sourceColumn, rule.source)} target={columnSide(targetColumn, rule.target)} stepList={rule.compare === 'pipeline' ? rule.stepList ?? [] : []}
          targetStepList={rule.compare === 'pipeline' && isTargetStepShown ? rule.targetStepList ?? [] : []} isJudged isAbandoned={rule.compare === 'ignore'} abandonLabel="Not compared" judgeLabel="the same?" />
      )}
      <TextField label={t('Note')} value={rule.note ?? ''} onChange={(event) => setRule({ ...rule, note: event.target.value }, true)} slotProps={{ inputLabel: { shrink: true } }} placeholder={t('What is worth knowing of this rule')} />
    </>
  );
}

// the form of one rule, in the action dialog. row: { index, rule, sourceColumn, targetColumn, isConst }
function RuleEditor({ plan, detail, row, onSave, onRemove, onClose }) {
  const [rule, setRule] = useState(() => ({ ...row.rule, compare: row.isImplicit ? '' : row.rule.compare ?? 'same' }));
  const [isTargetStepShown, setIsTargetStepShown] = useState(Boolean(row.rule.targetStepList?.length));
  const sourceTable = detail.table.source;
  const targetTable = detail.table.target;
  const sourceColumn = row.sourceColumn;
  const isCompared = rule.compare && rule.compare !== 'ignore';
  const choiceBy = rule.choice?.by ?? 'value';
  const isStepOpen = [...(rule.stepList ?? []), ...(isTargetStepShown ? rule.targetStepList ?? [] : [])].some(stepProblem);
  const isDisabled = !rule.compare || (isCompared && !rule.target) || isStepOpen || (rule.compare === 'choice' && choiceBy === 'map' && !rule.choice?.map?.from) || (row.isConst && !rule.target);
  const title = row.isConst || !rule.source ? t('A target column held against a constant') : `${sourceColumn?.name || rule.source}`;
  return (
    <FormDialog title={title} width="md" busyKey="check-plan-action-set" actionLabel={t('Save')} isDisabled={isDisabled} onAction={() => onSave(ruleClean(rule, { isTargetStepShown }))} onClose={onClose}
      lead={rule.source ? `${sourceTable?.logical} · ${sourceColumn ? columnInfo(sourceColumn) : rule.source}` : t('{table}: a column of the target that must hold a value of its own.', { table: targetTable?.logical })}>
      <RuleFields plan={plan} detail={detail} row={row} rule={rule} onRuleChange={setRule} isTargetStepShown={isTargetStepShown} onTargetStepShow={() => setIsTargetStepShown(true)} />
      {onRemove && <Box><Button color="error" startIcon={<DeleteOutline />} onClick={onRemove}>{t('Remove the rule')}</Button></Box>}
    </FormDialog>
  );
}

// ---------- an option set mapping of the plan

const CheckPlanChoice = observer(function CheckPlanChoice({ id, mapKey = '', onClose }) {
  const [plan] = usePlan(id);
  const [form, setForm] = useState(null);
  const [isRemoving, setIsRemoving] = useState(false);
  const existing = plan?.choiceMapList?.find((one) => one.key === mapKey);
  const databaseParamList = (plan?.paramList ?? []).filter((one) => one.type === 'database' && !one.isMissing);
  useEffect(() => {
    if (!plan || plan.error || form) return;
    setForm(existing ? { name: existing.name ?? '', sourceParam: existing.source?.param ?? '', source: existing.source?.choice ?? '', targetParam: existing.target?.param ?? '', target: existing.target?.choice ?? '', optionList: existing.optionList ?? [], onMissing: existing.onMissing ?? 'fail' }
      : { name: '', sourceParam: databaseParamList[0]?.id ?? '', source: '', targetParam: (databaseParamList[1] ?? databaseParamList[0])?.id ?? '', target: '', optionList: [], onMissing: 'fail' });
  }, [plan, form, existing]); // eslint-disable-line react-hooks/exhaustive-deps
  const tableBy = useTableOf(id, [form?.sourceParam, form?.targetParam]);
  const [choiceDetail, setChoiceDetail] = useState({});
  // the options of the two option sets: asked with a proposal, which also names them
  useEffect(() => {
    if (!form?.source || !form?.target) return;
    store.call('check/plan/choice/propose', { id, source: { param: form.sourceParam, choice: form.source }, target: { param: form.targetParam, choice: form.target } })
      .then((out) => setChoiceDetail({ key: `${form.sourceParam}:${form.source}>${form.targetParam}:${form.target}`, proposed: out })).catch(() => setChoiceDetail({}));
  }, [id, form?.sourceParam, form?.source, form?.targetParam, form?.target]);
  if (!plan || !form) return null;
  const choiceOptionList = (param) => (tableBy[param]?.choiceList ?? []).map((one) => ({ value: one.name, label: `${one.displayName || one.name} (${one.name})${one.isGlobal === false ? ` · ${t('local')}` : ''}` }));
  const paramOptionList = databaseParamList.map((one) => ({ value: one.id, label: `${one.id} · ${one.name}` }));
  const propose = () => { if (choiceDetail.proposed) setForm({ ...form, name: form.name || choiceDetail.proposed.name, optionList: choiceDetail.proposed.optionList }); };
  return (
    <FormDialog title={existing ? t('Option set mapping {name}', { name: existing.name || existing.key }) : t('New option set mapping of the plan')} width="md" busyKey="check-plan-choice" actionLabel={t('Save')}
      isDisabled={!form.source || !form.target} onClose={onClose}
      lead={t('Two option sets taken from the database parameters of the plan, as their active readings have them, and each option of the first written as one of the second. A column of an option set compared through a map of the plan names it.')}
      onAction={() => act('check-plan-choice', () => store.call('check/plan/choice/set', { id, key: mapKey, map: { name: form.name || form.source, source: { param: form.sourceParam, choice: form.source }, target: { param: form.targetParam, choice: form.target }, optionList: form.optionList, onMissing: form.onMissing } }), { success: 'Saved.' })}>
      <TextField label={t('Name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder={form.source || t('Name')} slotProps={{ inputLabel: { shrink: true } }} />
      {[['source', 'sourceParam', 'Option set of the source'], ['target', 'targetParam', 'Option set of the target']].map(([key, paramKey, label]) => (
        <Stack key={key} direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
          <SelectField label={t(key === 'source' ? 'Taken from' : 'Written as one of')} value={form[paramKey]} onChange={(param) => setForm({ ...form, [paramKey]: param, [key]: '', optionList: key === 'source' ? [] : form.optionList })} optionList={paramOptionList} sx={{ width: 230, flex: 'none' }} />
          <SelectField label={t(label)} value={form[key]} onChange={(choice) => setForm({ ...form, [key]: choice, optionList: key === 'source' ? [] : form.optionList })} emptyLabel={t('choose one')} optionList={choiceOptionList(form[paramKey])} sx={{ flex: 1, minWidth: 0 }} />
        </Stack>
      ))}
      {form.source && form.target && choiceDetail.proposed && (
        <ChoicePairFields id={id} form={form} onChange={(optionList) => setForm({ ...form, optionList })} onPropose={propose} />
      )}
      <SelectField label={t('A value the map lacks')} value={form.onMissing} onChange={(onMissing) => setForm({ ...form, onMissing })} optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(CHOICE_ON_MISSING_LABEL[one]) }))} />
      {existing && (
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{t('A map a column of an action names is not removed.')}</Typography>
          {isRemoving
            ? <ActionButton color="error" variant="outlined" busyKey="check-plan-choice-remove" onClick={() => act('check-plan-choice-remove', () => store.call('check/plan/choice/remove', { id, key: mapKey }), { success: 'Removed.' })}>Remove the mapping</ActionButton>
            : <Button color="error" startIcon={<DeleteOutline />} onClick={() => setIsRemoving(true)}>{t('Remove…')}</Button>}
        </Stack>
      )}
    </FormDialog>
  );
});

// the pairs of a map of the plan: the options of the two option sets are read with the tables of their parameters
function ChoicePairFields({ id, form, onChange, onPropose }) {
  const [choice, setChoice] = useState({ source: null, target: null });
  useEffect(() => {
    let isCurrent = true;
    Promise.all([['source', form.sourceParam, form.source], ['target', form.targetParam, form.target]].map(([side, param, name]) => store.call('check/plan/choice/get', { id, param, choice: name }).then((out) => [side, out]).catch(() => [side, null])))
      .then((list) => { if (isCurrent) setChoice(Object.fromEntries(list)); });
    return () => { isCurrent = false; };
  }, [id, form.sourceParam, form.source, form.targetParam, form.target]);
  if (!choice.source) return <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>;
  return <OptionPairEditor sourceChoice={choice.source} targetChoice={choice.target} value={form.optionList} onChange={onChange} onPropose={onPropose}
    lead={t('{count} options of the source; an option without a pair is a value the map lacks.', { count: choice.source.optionList?.length ?? 0 })} emptyLabel={t('— no pair')} />;
}

// ---------- the options of a plan

const OPTION_FIELD_LIST = [
  ['batchSize', 'Rows per batch', 'A table is cut into batches of so many rows when it is about to be checked: its ids are scanned once, a batch every so many.'],
  ['maxConcurrency', 'Batches at once', 'How many batches are worked on side by side.'],
  ['pageSize', 'Rows per read', 'The rows of a batch read from the source in one request.'],
  ['sampleMax', 'Rows a receipt lists', 'Of each outcome that is a problem, the first rows a receipt and a report carry; every row stays in the run folder.'],
];

function CheckPlanOption({ id, onClose }) {
  const [plan] = usePlan(id);
  const [form, setForm] = useState(null);
  useEffect(() => { if (plan && !plan.error && !form) setForm(Object.fromEntries(OPTION_FIELD_LIST.map(([key]) => [key, plan.optionSaid?.[key] ?? '']))); }, [plan, form]);
  if (!plan || !form) return null;
  const option = Object.fromEntries(Object.entries(form).filter(([, value]) => value !== '').map(([key, value]) => [key, Number(value)]));
  return (
    <FormDialog title={t('Options of {name}', { name: plan.name })} actionLabel={t('Save')} busyKey="check-plan-option" onClose={onClose}
      lead={t('How the plan runs. Left empty, an option takes the setting of the workspace, shown in grey; an action may say its own batch size.')}
      onAction={() => act('check-plan-option', () => store.call('check/plan/update', { id, option }), { success: 'Saved.' })}>
      {OPTION_FIELD_LIST.map(([key, label, helper]) => (
        <TextField key={key} type="number" label={t(label)} value={form[key]} onChange={(event) => setForm({ ...form, [key]: event.target.value })} placeholder={String(plan.option?.[key] ?? '')}
          helperText={t(helper)} slotProps={{ inputLabel: { shrink: true } }} />
      ))}
    </FormDialog>
  );
}

function CheckPlanRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the check plan {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="check-plan-remove" onClose={onClose}
      lead={t('The plan leaves the workspace with its actions and its option set mappings. Its items stay on disk, marked deleted; the executions made from it keep the plan they froze, and their reports.')}
      onAction={() => act('check-plan-remove', () => store.call('check/plan/remove', { id }), { go: '/check/plan' })} />
  );
}

// an action chosen in the list of the plan, removed without opening it (the same question its own dialog asks)
function CheckPlanActionRemove({ id, action, name, onClose }) {
  return (
    <FormDialog title={t('Remove the action {name}?', { name })} actionLabel={t('Remove it from the plan')} actionColor="error" busyKey="check-plan-action-remove" onClose={onClose}
      lead={t('Only the action goes: its tables, the rules of other actions and the executions made before are left as they are.')}
      onAction={() => act('check-plan-action-remove', () => store.call('check/plan/action/remove', { id, action }), { success: 'Removed.' })} />
  );
}

export const checkPlanDialogs = {
  'check-plan-from-schema': CheckPlanFromSchema, 'check-plan-param': CheckPlanParam, 'check-plan-action-add': CheckPlanActionAdd, 'check-plan-action': CheckPlanAction,
  'check-plan-action-remove': CheckPlanActionRemove, 'check-plan-choice': CheckPlanChoice, 'check-plan-option': CheckPlanOption, 'check-plan-remove': CheckPlanRemove,
};
