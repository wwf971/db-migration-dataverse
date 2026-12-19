// The forms of a check plan (doc/chk_impl_ui.md#the-forms), one level under its page: a plan made from
// a migration plan, a parameter, actions added, one action (its four basic things as tiles: its two
// tables, how its rows are found, which rows are checked, the last two each opening a form of its own;
// its settings, its column rules, a trial of it), a column rule, an option set mapping of the plan, its
// options, removing it. Gathered in checkPlanDialogs, which Check.jsx hands to the dialogs of the app.
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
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
import { ActionButton, ActionMenu, DataTable, DetailDialog, Empty, FormDialog, KeyValue, SelectField, TwoLine } from '@wwf971/react-comp-misc/mui';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import HubOutlined from '@mui/icons-material/HubOutlined';
import ViewAgendaOutlined from '@mui/icons-material/ViewAgendaOutlined';
import { DiagramScenes } from '../diagram/DiagramHost.jsx';
import { actionPathOf, actionProviderOf, checkPlanProviderBuild, checkPlanSceneSignatureOf } from '../graph/check-plan-scenes.js';
import { columnRuleOf } from '../graph/check-column-scene.js';
import { columnRuleRemoved } from '../graph/check-column-edit.js';
import { compareShortOf } from '../graph/check-plan-scene-edit.js';
import { uiState } from '../ui-state.js';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { FactTile, FactTileGrid } from '@wwf971/react-comp-misc/mui/FactTile.jsx';
import { CheckList } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { LogicDiagram } from '@wwf971/react-comp-misc/mui/LogicDiagram.jsx';
import { LogicEditor } from '@wwf971/react-comp-misc/mui/LogicEditor.jsx';
import { LOGIC_NOT_PROBLEM, logicEditEnd, logicEditStart, logicIsEmpty, logicLeafList, logicMap, logicProblem } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import BoltOutlined from '@mui/icons-material/BoltOutlined';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import AutoAwesomeOutlined from '@mui/icons-material/AutoAwesomeOutlined';
import CompareArrowsOutlined from '@mui/icons-material/CompareArrowsOutlined';
import LibraryAddOutlined from '@mui/icons-material/LibraryAddOutlined';
import LooksOneOutlined from '@mui/icons-material/LooksOneOutlined';
import NumbersOutlined from '@mui/icons-material/NumbersOutlined';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import { pipelineLanesBuild } from '../graph/check-pipeline-lanes.js';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
import { SidewaysScroll } from '@wwf971/react-comp-misc/mui/SidewaysScroll.jsx';
import { pipelineProblem, pipelineRuleOf, pipelineTargetSet, pipelineTreeOf } from './check-pipeline.js';
import { PipelineFields } from './PipelineFields.jsx';
import { EtlFilterEditor } from '../etl/EtlFilterEditor.jsx';
import { EtlPipelineDiagram } from '../etl/EtlPipelineDiagram.jsx';
import { EtlStepEditor } from '../etl/EtlStepEditor.jsx';
import { filterEditEnd, filterEditStart, filterProblem, filterText, stepProblem, typeClassOf } from '../etl/etl-op.js';
import { typeLabelOf } from '../graph/mig-map-scenes.js';
import { store } from '../store.js';
import { language, t } from '../i18n.js';
import { checkExecNew, checkPlanNew } from './check-act.js';
import { columnCardOf, ruleCardOf } from './CheckRuleCard.jsx';
import {
  ACTION_KIND_LABEL, ACTION_KIND_LIST, ACTION_KIND_WHAT, CHOICE_BY_LABEL, CHOICE_BY_LIST, CHOICE_MAP_FROM_LABEL, COMPARE_LABEL, COMPARE_LIST, IDENTIFY_BY_LIST, IDENTIFY_LABEL, IDENTIFY_MODE_BY, IDENTIFY_MODE_LIST, identifyModeOf,
  ACTION_ADD_STEP_LABEL, CHOICE_ON_MISSING_LABEL, LOOKUP_BY_LABEL, LOOKUP_BY_LIST, ROW_ID_REGEX, actionAddPathOf, filterPresetAdd, filterPresetListOf, filterWords, identifyText, lookupMatchStart, lookupMatchText,
  rowIdListOf, rowSetText, ruleText, sideOf, sideText, sourceRowsShownOf,
} from './check-data.js';
import { conditionText } from '../etl/etl-op.js';
import { CompareChip } from './CheckPlan.jsx';
import { ReceiptView } from './CheckReceipt.jsx';
import { act } from './dialog-act.js';
import { ScopeRefField } from '../scope/ScopeRefField.jsx';
import { ColumnExcludeField } from '../suggest/ColumnExcludeField.jsx';
import { SuggestScore } from '../suggest/SuggestScore.jsx';
import { TablePairList } from '../suggest/TablePairList.jsx';
import { COLUMN_EXCLUDE_KEY, columnOptionListRanked, pairChosenList, pairValueStart } from '../suggest/suggest-data.js';
import { useColumnRank } from '../suggest/use-column-rank.js';
import { OptionPairEditor } from './MigPlanDialog.jsx';
import { ON_MISSING_LIST, optionPairPropose } from './mig-plan-data.js';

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
const migPlanOptionList = (folder) => store.listShown(store.listOfFolder(store.planList, folder)).map((one) => ({ value: one.id, label: one.isExample ? `${one.name} (${t('example')})` : one.name }));
const databaseOptionList = (folder) => store.listShown(store.listOfFolder(store.databaseList, folder)).map((one) => ({ value: one.id, label: one.isExample ? `${one.name} (${t('example')})` : one.name }));

// ---------- a plan made from a migration plan

function CheckPlanFromMigPlan({ migPlan: given = '', onClose }) {
  const [migPlan, setMigPlan] = useState(given || store.listShown(store.planList)[0]?.id || '');
  return (
    <FormDialog title={t('New migration check plan from a migration plan')} actionLabel={t('Make the plan')} busyKey="check-plan-create" isDisabled={!migPlan} actionWhy={t('Choose a migration plan first.')} onClose={onClose}
      lead={t('Its two databases and the migration plan itself become the parameters of the migration check plan, and every table map that can be checked an action: how its rows are found and how each column is judged are taken from the map, so the check expects what the migration writes.')}
      onAction={() => checkPlanNew({ migPlan })}>
      <SelectField label={t('Migration plan')} value={migPlan} onChange={setMigPlan} optionList={migPlanOptionList()} emptyLabel={t('choose one')} />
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

// the workers a database parameter has when the plan runs (doc/chk_impl.md#workers): each connection it is
// reached through (one, or the members of its pool), as many times at once as said (the parameter, else
// the pool, else once). { connectionCount, perConnection, perDefault, count }
function workerCountOf(database, through, perSaid) {
  const pool = through.startsWith('pool:') ? store.poolList.find((one) => one.id === through.slice(5)) : null;
  const connectionCount = pool ? (pool.connectionList ?? []).length : through || store.databaseList.find((one) => one.id === database)?.connection ? 1 : 0;
  const perDefault = pool ? pool.workerPerConnection ?? 1 : 1;
  const perConnection = perSaid === '' || perSaid === undefined || perSaid === null ? perDefault : Number(perSaid) || perDefault;
  return { connectionCount, perConnection, perDefault, count: connectionCount * perConnection };
}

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
  const [form, setForm] = useState(() => ({ type: param?.type ?? 'database', database: param?.database ?? '', plan: param?.plan ?? '',
    through: param?.pool ? `pool:${param.pool}` : param?.connection && !param.isConnectionDefault ? `connection:${param.connection}` : '', paramId: param?.id ?? '',
    tableScope: param?.tableScope ?? null, choiceScope: param?.choiceScope ?? null, workerPerConnection: param?.workerPerConnection ?? '' }));
  const [isRemoving, setIsRemoving] = useState(false);
  const worker = workerCountOf(form.database, form.through, form.workerPerConnection);
  const isDatabase = form.type === 'database';
  const folder = store.folderOf(store.checkPlanList.find((one) => one.id === id));
  const holderList = useScopeHolderList(id, isDatabase ? form.database : '');
  const said = isDatabase ? { type: 'database', database: form.database, ...throughOf(form.through), ...(form.tableScope ? { tableScope: form.tableScope } : {}), ...(form.choiceScope ? { choiceScope: form.choiceScope } : {}),
    ...(form.workerPerConnection !== '' ? { workerPerConnection: Number(form.workerPerConnection) } : {}) }
    : { type: 'mig-plan', plan: form.plan };
  // another database: a scope of the one before is no longer one it may name
  const databaseSet = (database) => setForm({ ...form, database, through: '',
    tableScope: form.tableScope?.holder === id ? form.tableScope : null, choiceScope: form.choiceScope?.holder === id || form.choiceScope?.from === 'tables' ? form.choiceScope : null });
  return (
    <FormDialog title={isNew ? t('Add a parameter') : t('Parameter {id}', { id: param.id })} actionLabel={t('Save')} busyKey="check-plan-param" isDisabled={isDatabase ? !form.database : !form.plan} actionWhy={t(isDatabase ? 'Choose a database first.' : 'Choose a migration plan first.')} onClose={onClose}
      lead={t('A parameter is something the plan is given and its actions name by its id: a database instance, with the connection it is reached through when the plan runs, or a migration plan whose table maps and option set mappings the actions may take their rules from.')}
      onAction={() => act('check-plan-param', () => store.call('check/plan/param/set', { id, param: { ...(form.paramId ? { id: form.paramId } : {}), ...said } }), { success: 'Saved.' })}>
      {isNew && (
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{t('What the parameter is')}</Typography>
          <ToggleButtonGroup exclusive size="small" value={form.type} onChange={(event, type) => type && setForm({ ...form, type })}>
            <ToggleButton value="database" sx={{ textTransform: 'none', px: 1.5 }}>{t('A database')}</ToggleButton>
            <ToggleButton value="mig-plan" sx={{ textTransform: 'none', px: 1.5 }}>{t('A migration plan')}</ToggleButton>
          </ToggleButtonGroup>
        </Box>
      )}
      {isDatabase ? (
        <>
          <SelectField label={t('Database')} value={form.database} onChange={databaseSet} optionList={databaseOptionList(folder)} emptyLabel={t('choose one')} />
          <SelectField label={t('Reached through, when the plan runs')} value={form.through} onChange={(through) => setForm({ ...form, through })} emptyLabel={t('its first connection')} optionList={throughOptionList(form.database)} disabled={!form.database} />
          {/* its workers: how many batches may read it at once */}
          <NumberField label={t('Workers on each connection')} value={form.workerPerConnection} disabled={!form.database} disabledWhy={t('Choose its database first: the workers are those of its connections.')} isEmptyAllowed min={1} max={16}
            onChange={(value) => setForm({ ...form, workerPerConnection: value })} placeholder={String(worker.perDefault)}
            helperText={worker.connectionCount
              ? t('{count} workers: {each} at once on each of its connections ({connections}). A batch reading this database starts once one of them is free.', { count: worker.count, connections: worker.connectionCount, each: worker.perConnection })
              : t('No connection reaches it yet: no worker.')} />
          {/* what is of concern of it: everything read, or what a scope keeps of it (the whole scope, or groups of it) */}
          <ScopeRefField label={t('Tables of concern')} type="table" value={form.tableScope} onChange={(tableScope) => setForm({ ...form, tableScope })} holderList={holderList} emptyLabel={t('every table read')} disabled={!form.database}
            helperText={t('A scope of the database, or of this plan.')} />
          <ScopeRefField label={t('Option sets of concern')} type="choice" value={form.choiceScope} onChange={(choiceScope) => setForm({ ...form, choiceScope })} holderList={holderList} emptyLabel={t('every option set read')} isDerivedOffered disabled={!form.database}
            helperText={t('A scope, or those the columns of the tables of concern use.')} />
          <Typography variant="body2" color="text.secondary">{t('The tables and option sets the actions name are those of concern: the active reading of the database (each table as it was read last), narrowed by these scopes. Read the database again on its page to check against what it holds now.')}</Typography>
        </>
      ) : (
        <SelectField label={t('Migration plan')} value={form.plan} onChange={(plan) => setForm({ ...form, plan })} optionList={migPlanOptionList(folder)} emptyLabel={t('choose one')} />
      )}
      {isNew && <TextField label={t('Id in the plan')} value={form.paramId} onChange={(event) => setForm({ ...form, paramId: event.target.value.toLowerCase() })} placeholder={isDatabase ? t('source, then target') : 'migration'}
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

// a table of a database parameter, found by words: one of the plan says so; a choice that is no table
// yet (a copy of the source, isCopy) is said by its words alone
function TablePick({ label, tableList, value, onChange }) {
  const chosen = tableList.find((one) => one.logical === value) ?? null;
  return (
    <Autocomplete size="small" options={tableList} value={chosen} onChange={(event, next) => onChange(next?.logical ?? '')}
      getOptionLabel={(one) => (one.isCopy ? one.name : `${one.name} (${one.logical})${one.isPlan ? ` · ${t('of the plan')}` : ''}`)}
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

// Adding actions, as a questionnaire (doc/dmt_core_principle.md, doc/chk_impl_ui.md#adding-actions):
// the tables first (one pair or several, where the pairs come from, which databases, which tables), then
// what is checked of them, how the columns are matched, then what will be made. One question a step (StepDialog); the steps
// asked follow the answers (actionAddPathOf, view/check-data.js); an answer changed on going back
// keeps the others
const ACTION_KIND_ICON = { 'row-compare': <CompareArrowsOutlined />, 'row-count': <NumbersOutlined /> };
// a target that is no table of the target yet: a copy of the source table, made for the target database
// (doc/chk_impl.md#the-tables-of-a-plan): taken into the plan when the action is made
const COPY_TARGET = ':copy';
const REVIEW_PAIR_MAX = 8;

const CheckPlanActionAdd = observer(function CheckPlanActionAdd({ id, onClose }) {
  const [plan] = usePlan(id);
  const databaseParamList = (plan?.paramList ?? []).filter((one) => one.type === 'database' && !one.isMissing);
  const migPlanParamList = (plan?.paramList ?? []).filter((one) => one.type === 'mig-plan' && !one.isMissing);
  // the answers so far: the usual ones to start with, each changed by a person
  const [answer, setAnswer] = useState({ kind: 'row-compare', count: 'one', from: 'concern' });
  const answerSet = (patch) => setAnswer((old) => ({ ...old, ...patch }));
  const [migPlanParam, setMigPlanParam] = useState('');
  const [mapInfo, setMapInfo] = useState(null);
  const [tableList, setTableList] = useState([]);
  const [pair, setPair] = useState({ sourceParam: '', sourceTable: '', targetParam: '', targetTable: '' });
  const [columnOption, setColumnOption] = useColumnOption();
  // the tables of concern paired: what was suggested, and what a person keeps of it
  const [pairInfo, setPairInfo] = useState(null);
  const [pairValue, setPairValue] = useState({});
  // the tables a source table most likely corresponds to, for one pair
  const [candidateList, setCandidateList] = useState([]);
  const mode = answer.count === 'one' ? 'pair' : answer.from === 'table-map' ? 'table-map' : 'concern';
  // the databases start as the plan gives them: the first read from, the second looked into
  useEffect(() => {
    if (!plan || plan.error) return;
    setMigPlanParam((old) => old || migPlanParamList[0]?.id || '');
    setPair((old) => (old.sourceParam ? old : { ...old, sourceParam: databaseParamList[0]?.id ?? '', targetParam: (databaseParamList[1] ?? databaseParamList[0])?.id ?? '' }));
  }, [plan]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!migPlanParam) return;
    setMapInfo(null);
    store.call('check/plan/table-map/list', { id, param: migPlanParam }).then((out) => {
      setMapInfo(out);
      setTableList(out.tableMapList.filter((one) => !one.reason && !one.isUsed).map((one) => one.id));
    }).catch((error) => setMapInfo({ error: error.message, tableMapList: [] }));
  }, [id, migPlanParam]);
  const tableBy = useTableOf(id, [pair.sourceParam, pair.targetParam]);
  const sourceTableList = tableBy[pair.sourceParam]?.tableList ?? [];
  const targetTableListOwn = tableBy[pair.targetParam]?.tableList ?? [];
  const targetName = databaseParamList.find((one) => one.id === pair.targetParam)?.name ?? pair.targetParam;
  // the copy of the source offered while the target has no table of the plan of its name
  const isCopyOffered = Boolean(pair.sourceTable) && !targetTableListOwn.some((one) => one.logical === pair.sourceTable && one.isPlan);
  const copyLabel = t('A copy of the source table, made for {database} (not there yet)', { database: targetName });
  const targetTableList = isCopyOffered && mode === 'pair' ? [{ logical: COPY_TARGET, name: copyLabel, isCopy: true }, ...targetTableListOwn] : targetTableListOwn;
  const usedSet = useMemo(() => new Set(sourceTableList.filter((one) => one.isSource).map((one) => one.logical)), [sourceTableList]);
  // every source table of concern with the target table it most likely corresponds to
  useEffect(() => {
    if (mode !== 'concern' || !pair.sourceParam || !pair.targetParam) return undefined;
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
    if (mode !== 'pair' || !pair.sourceTable || !pair.targetParam) return undefined;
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
  const isCompare = answer.kind === 'row-compare';
  const columnSaid = isCompare ? { isColumnMatched: columnOption.isMatched, ...(columnOption.isMatched && columnOption.excludeList ? { columnExcludeList: columnOption.excludeList } : {}) } : {};
  // a side as what is taken into the plan: a table of its database as read (or the plan's of its name), or a copy of the source
  const targetOf = (table) => (table === COPY_TARGET ? { param: pair.targetParam, copyOf: 'source' } : { param: pair.targetParam, table });
  const add = mode === 'table-map' ? { from: 'table-map', param: migPlanParam, mapList: tableList }
    : mode === 'concern' ? { kind: answer.kind, pairList: chosenList.map((one) => ({ source: { param: pair.sourceParam, table: one.source }, target: targetOf(one.target) })), ...columnSaid }
      : { kind: answer.kind, source: { param: pair.sourceParam, table: pair.sourceTable }, target: targetOf(pair.targetTable), ...columnSaid };
  const count = mode === 'table-map' ? tableList.length : mode === 'concern' ? chosenList.length : 1;
  const run = () => act('check-plan-action-add', async () => {
    // what is left out is kept for the next time, when it was changed here
    const { excludeList, savedList } = columnOption;
    if (mode !== 'table-map' && isCompare && columnOption.isMatched && excludeList && JSON.stringify(excludeList) !== JSON.stringify(savedList ?? [])) await store.configSet(COLUMN_EXCLUDE_KEY, excludeList);
    return store.call('check/plan/action/add', { id, add });
  }, { success: (out) => t('{count} actions added.', { count: out.addedList.length }) });
  const paramOptionList = databaseParamList.map((one) => ({ value: one.id, label: `${one.id} · ${one.name}` }));
  const concernOf = (param) => tableBy[param]?.concern;
  // a pair as the review says it: the names people read, and the logical names beside them
  const pairShown = (source, target) => ({ source: sourceTableList.find((one) => one.logical === source)?.name || source, sourceLogical: source,
    ...(target === COPY_TARGET ? { target: t('a copy of it, made for {database}', { database: targetName }), targetLogical: source }
      : { target: targetTableListOwn.find((one) => one.logical === target)?.name || target, targetLogical: target }) });
  // a row count takes no rules: its pairs never come from table maps
  // (what is checked is asked after the tables: pairs from table maps are row comparisons, and skip it)
  const fromMapWhy = !migPlanParamList.length ? t('The plan is given no migration plan: add one as a parameter to take rules from its table maps.') : '';
  const kindSet = (kind) => answerSet({ kind });

  const stepOf = {
    kind: {
      title: t('What should the action check?'),
      lead: t('An action is one check of a table of one database against a table of another (or of the same one). Most actions compare rows; a row count only says whether the two tables hold as many rows.'),
      isReady: Boolean(answer.kind), why: t('Choose what it checks.'),
      body: <ChoiceCards label={t('What it checks')} value={answer.kind} onChange={kindSet}
        optionList={ACTION_KIND_LIST.map((one) => ({ value: one, label: t(ACTION_KIND_LABEL[one]), description: t(ACTION_KIND_WHAT[one]), icon: ACTION_KIND_ICON[one] }))} />,
    },
    count: {
      title: t('One pair of tables, or several at once?'),
      lead: t('An action checks one pair of tables. Add one, choosing the two tables yourself; or several at once, from pairs proposed to you.'),
      isReady: Boolean(answer.count), why: t('Choose one pair or several.'),
      body: <ChoiceCards label={t('How many pairs')} value={answer.count} onChange={(next) => answerSet({ count: next })}
        optionList={[{ value: 'one', label: t('One pair of tables'), description: t('You choose the source table and the target table; the likeliest target tables are proposed.'), icon: <LooksOneOutlined /> },
          { value: 'many', label: t('Several pairs at once'), description: t('Pairs are proposed for every table of concern, or taken from the table maps of a migration plan; you keep those you tick.'), icon: <LibraryAddOutlined /> }]} />,
    },
    from: {
      title: t('Where do the pairs come from?'),
      isReady: answer.from === 'concern' || (answer.from === 'table-map' && !fromMapWhy), why: t('Choose where the pairs come from.'),
      body: <ChoiceCards label={t('Where the pairs of tables come from')} value={answer.from} onChange={(next) => answerSet({ from: next, ...(next === 'table-map' ? { kind: 'row-compare' } : {}) })}
        optionList={[{ value: 'concern', label: t('The tables of concern, paired'), description: t('Every source table of concern with the target table it most likely corresponds to, by their names (also without the prefix of their publisher) and their columns.'), icon: <AutoAwesomeOutlined /> },
          { value: 'table-map', label: t('The table maps of a migration plan'), description: t('An action per table map: how its rows are found and how each column is judged are taken from the migration plan, so what the migration writes is what the check expects.'), icon: <AccountTreeOutlined />, isDisabled: Boolean(fromMapWhy), why: fromMapWhy }]} />,
    },
    database: {
      title: t('Which databases does it read?'),
      lead: t('A row of the source is read from the first database and looked for in the second. They may be the same database. Only their tables of concern are offered.'),
      isReady: Boolean(pair.sourceParam && pair.targetParam), why: t('Choose the two databases.'),
      body: (
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'flex-start' }}>
          <SelectField label={t('Read from')} value={pair.sourceParam} onChange={(sourceParam) => setPair({ ...pair, sourceParam, sourceTable: '', targetTable: '' })} optionList={paramOptionList} sx={{ flex: 1 }}
            helperText={concernOf(pair.sourceParam) ? t('{count} tables of concern', { count: concernOf(pair.sourceParam).tableCount }) : ' '} />
          <EastOutlined sx={{ fontSize: 18, color: 'text.disabled', flex: 'none', mt: 1.25 }} />
          <SelectField label={t('Looked for in')} value={pair.targetParam} onChange={(targetParam) => setPair({ ...pair, targetParam, targetTable: '' })} optionList={paramOptionList} sx={{ flex: 1 }}
            helperText={concernOf(pair.targetParam) ? t('{count} tables of concern', { count: concernOf(pair.targetParam).tableCount }) : ' '} />
        </Stack>
      ),
    },
    pair: {
      title: t('Which two tables?'),
      lead: t('The table read from, then the table looked into: once the first is chosen, the tables of the target it most likely corresponds to are proposed. A table the target does not have yet is checked as a copy of the source, made for it.'),
      isReady: Boolean(pair.sourceTable && pair.targetTable), why: t('Choose the source table and the target table.'),
      body: (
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
      ),
    },
    'pair-list': {
      title: t('Which pairs of tables?'),
      lead: t('Every source table of concern with the target table it most likely corresponds to, and how likely. Tick the pairs to add; a target is changed by clicking it.'),
      isReady: chosenList.length > 0, why: pairInfo ? t('Tick at least one pair.') : t('Pairing the tables of concern…'),
      body: (
        <>
          {pairInfo?.error && <Alert severity="error">{pairInfo.error}</Alert>}
          {/* one height while the pairs are read, so the step does not jump when they come */}
          {!pairInfo ? <Box sx={{ height: 398 }}><Typography variant="body2" color="text.secondary">{t('Pairing the tables of concern…')}</Typography></Box>
            : <TablePairList pairList={pairInfo.pairList} targetTableList={targetTableListOwn} value={pairValue} onChange={setPairValue} usedSet={usedSet}
              targetMakeList={[{ id: COPY_TARGET, label: t('A copy of it, made for {database}', { database: targetName }), description: t('The target table is not there yet: a copy of the source table is taken into the plan, assumed to be in {database}, and checked there when the plan runs.', { database: targetName }) }]} />}
        </>
      ),
    },
    'table-map': {
      title: t('Which table maps?'),
      lead: t('An action per table map ticked; its rules and how its rows are found follow the map.'),
      isReady: tableList.length > 0, why: t('Tick at least one table map.'),
      body: (
        <>
          {migPlanParamList.length > 1 && <SelectField label={t('Migration plan parameter')} value={migPlanParam} onChange={setMigPlanParam} optionList={migPlanParamList.map((one) => ({ value: one.id, label: `${one.id} · ${one.name}` }))} />}
          {mapInfo?.error && <Alert severity="error">{mapInfo.error}</Alert>}
          {!mapInfo ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography> : (
            <CheckList valueList={tableList} onChange={setTableList} empty={t('No table map of the migration plan can be checked.')}
              optionList={offered.map((one) => ({ value: one.id, label: one.name || `${one.source} → ${one.target}`, note: [t(IDENTIFY_LABEL[one.match === 'key' ? 'key' : 'guid']), t('{count} columns', { count: one.columnCount }), one.isUsed ? t('an action of the plan takes its rules from it already') : ''].filter(Boolean).join(' · ') }))} />
          )}
          {refused.length > 0 && <Typography variant="caption" color="text.secondary">{t('Not offered')}: {refused.map((one) => `${one.source} (${t(one.reason)})`).join(', ')}</Typography>}
        </>
      ),
    },
    column: {
      title: t('How are the columns compared at first?'),
      lead: t('The columns of the two tables are matched by their names and types, and each pair compared the way its types call for. Every rule is yours to change afterwards, in the action.'),
      isReady: true,
      body: <ColumnOptionFields option={columnOption} onChange={setColumnOption} columnList={COLUMN_EXCLUDE_OFFER_LIST} />,
    },
    review: {
      title: count === 1 ? t('Add this action?') : t('Add these {count} actions?', { count }),
      lead: t('Nothing is read from a database until the plan runs. Each action is changed afterwards in its form, or where it is drawn.'),
      isReady: count > 0, why: t('There is nothing to add: go back and choose.'),
      body: <ActionAddReview answer={answer} mode={mode} isCompare={isCompare} pairList={mode === 'pair' ? [pairShown(pair.sourceTable, pair.targetTable)]
        : mode === 'concern' ? chosenList.map((one) => pairShown(one.source, one.target))
          : tableList.map((one) => ({ source: one, target: offered.find((found) => found.source === one)?.target ?? '' }))}
        databaseText={mode === 'table-map' ? migPlanParamList.find((one) => one.id === migPlanParam)?.name ?? migPlanParam
          : `${databaseParamList.find((one) => one.id === pair.sourceParam)?.name ?? pair.sourceParam} → ${databaseParamList.find((one) => one.id === pair.targetParam)?.name ?? pair.targetParam}`}
        columnOption={columnOption} />,
    },
  };
  const stepList = actionAddPathOf(answer).map((stepId) => ({ id: stepId, label: t(ACTION_ADD_STEP_LABEL[stepId]), ...stepOf[stepId] }));
  if (plan?.error) return <FormDialog title={t('Add actions')} onClose={onClose}><Alert severity="error">{plan.error}</Alert></FormDialog>;
  return (
    <StepDialog title={t('Add actions')} stepList={stepList} busyKey="check-plan-action-add" onFinish={run} onClose={onClose}
      finishIcon={<PlaylistAddOutlined />} finishLabel={mode === 'pair' ? t('Add the action') : t('Add {count} actions', { count })} />
  );
});

// what the questionnaire will make, said before it is made: what is checked, between which databases,
// the pairs (the first few, and how many more), how the columns are compared at first
function ActionAddReview({ answer, mode, isCompare, pairList, databaseText, columnOption }) {
  const shown = pairList.slice(0, REVIEW_PAIR_MAX);
  return (
    <Stack spacing={1.5}>
      <KeyValue item={[
        ['What it checks', t(ACTION_KIND_LABEL[answer.kind])],
        [mode === 'table-map' ? 'Migration plan' : 'Databases', databaseText],
        ['Pairs of tables', t('{count} pairs', { count: pairList.length })],
        ...(mode === 'table-map' ? [['Columns compared', t('as the table maps say')]]
          : isCompare ? [['Columns compared', columnOption.isMatched ? t('matched by their names and types, but {list}', { list: (columnOption.excludeList ?? []).join(', ') || t('none left out') }) : t('none compared yet')]] : []),
      ]} />
      <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, px: 1.5, py: 1 }}>
        {shown.map((one, index) => (
          <Stack key={index} direction="row" spacing={1} sx={{ alignItems: 'center', py: 0.375 }}>
            {['source', 'target'].map((side) => (
              <Fragment key={side}>
                {side === 'target' && <EastOutlined sx={{ fontSize: 15, color: 'text.disabled', flex: 'none' }} />}
                <Typography sx={{ fontSize: 13, flex: 1, minWidth: 0 }} noWrap>
                  {one[side]}{one[`${side}Logical`] && one[`${side}Logical`] !== one[side] && <Typography component="span" color="text.secondary" sx={{ fontSize: 12, ml: 0.75 }}>{one[`${side}Logical`]}</Typography>}
                </Typography>
              </Fragment>
            ))}
          </Stack>
        ))}
        {pairList.length > REVIEW_PAIR_MAX && <Typography variant="caption" color="text.secondary">{t('and {count} more', { count: pairList.length - REVIEW_PAIR_MAX })}</Typography>}
        {pairList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No pair yet.')}</Typography>}
      </Box>
    </Stack>
  );
}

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

// which rows of the source a row comparison reads: every row of its table, or a set of rows given by
// their ids (doc/chk_impl_action.md#which-rows-are-checked); its conditions then keep or leave out each
const ROWS_READ_LIST = [
  { value: 'table', label: 'Every row of the table', what: 'The rows of the table are read in batches of ids, every one of them.' },
  { value: 'set', label: 'A set of rows, by their ids', what: 'Only the rows whose ids are given are read, by their ids: one a line, or by commas.' },
];

// a filter edited in a form of its own: the conditions (with those said at once: a time, active rows),
// what they read as, and the expression drawn. note: what the side it filters means for the rows.
// rowSet given (isRowSetOffered: the source of a row comparison): which rows are read is asked first, the
// ids of a set typed and checked as they are typed; onSave(filter, rowSet: null for every row)
export function FilterDialog({ title, lead, note = '', value, table, choiceList, rowSet = null, isRowSetOffered = false, onSave, onClose }) {
  const [node, setNode] = useState(() => filterEditStart(value));
  const [rowsRead, setRowsRead] = useState(rowSet ? 'set' : 'table');
  const [idText, setIdText] = useState(() => (rowSet?.idList ?? []).join('\n'));
  const idList = useMemo(() => [...new Set(rowIdListOf(idText))], [idText]);
  const idWrongList = idList.filter((one) => !ROW_ID_REGEX.test(one));
  const isSet = isRowSetOffered && rowsRead === 'set';
  const setProblem = !isSet ? '' : !idList.length ? t('A set names at least one row: give the id of each, one a line.')
    : idWrongList.length === 1 ? t('One of them is not the id of a row: {first}', { first: idWrongList[0] })
      : idWrongList.length ? t('{count} of them are not the id of a row: {first}', { count: idWrongList.length, first: idWrongList.slice(0, 2).join(', ') }) : '';
  // a set given by an execution keeps where it came from while its ids stay the same
  const isSetKept = rowSet && idList.length === (rowSet.idList ?? []).length && idList.every((one) => rowSet.idList.includes(one));
  const rowSetOut = isSet ? { idList, ...(isSetKept && rowSet.from ? { from: rowSet.from } : {}) } : null;
  const problem = filterProblem(node);
  // what keeps it from being saved, in words: a NOT of several items says so (logic-expr.js), anything else is a
  // condition lacking its column or its value
  const problemWords = problem === LOGIC_NOT_PROBLEM ? t(LOGIC_NOT_PROBLEM) : t('Not complete yet: a condition lacks its column or its value.');
  const choiceByName = useMemo(() => Object.fromEntries((choiceList ?? []).map((one) => [one.name, one])), [choiceList]);
  const columnLabelOf = (logical) => (table?.columnList ?? []).find((one) => one.logical === logical)?.name || logical;
  const words = filterText(filterEditEnd(node), { word: t, columnLabelOf });
  const presetList = filterPresetListOf(table);
  // a condition said at once: added to the others; its time is typed in its line
  const presetMenu = presetList.length > 0 && (
    <ActionMenu isLabelShown label="Common conditions" icon={<BoltOutlined sx={{ fontSize: 18 }} />} itemList={presetList.map((one) => ({ id: one.id, label: one.label }))}
      onChoose={(item) => setNode(filterEditStart(filterPresetAdd(filterEditEnd(node), presetList.find((one) => one.id === item.id))))} />
  );
  return (
    <FormDialog title={title} width="md" actionLabel={t('Save')} busyKey="check-plan-action-set" isDisabled={Boolean(problem || setProblem)} onClose={onClose} lead={lead}
      actionWhy={setProblem || problemWords}
      onAction={() => onSave(filterEditEnd(node), rowSetOut)}>
      {note && <Alert severity="info" sx={{ py: 0 }}>{t(note)}</Alert>}
      {isRowSetOffered && (
        <Stack spacing={1}>
          <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
            <SelectField label={t('Which rows are read')} size="small" value={rowsRead} onChange={setRowsRead} sx={{ flex: '0 1 260px' }}
              optionList={ROWS_READ_LIST.map((one) => ({ value: one.value, label: t(one.label) }))} />
            <Typography variant="body2" color="text.secondary" sx={{ flex: '1 1 300px' }}>{t(ROWS_READ_LIST.find((one) => one.value === rowsRead).what)}</Typography>
          </Stack>
          {isSet && (
            <>
              {rowSet?.from && <Typography variant="body2" color="text.secondary">{isSetKept ? rowSetText(rowSet, t) : t('Changed: it is a set of its own now, no longer the one {exec} gave.', { exec: rowSet.from.execName || rowSet.from.exec })}</Typography>}
              <TextField multiline minRows={4} maxRows={10} label={t('The ids of the rows')} value={idText} onChange={(event) => setIdText(event.target.value)} placeholder="00000000-0000-0000-0000-000000000000"
                slotProps={{ inputLabel: { shrink: true }, htmlInput: { spellCheck: false } }} sx={{ '& textarea': { fontVariantNumeric: 'tabular-nums' } }} />
              {/* how many, or what is wrong: one line, there in every state */}
              <Typography variant="body2" color={setProblem ? 'warning.main' : 'text.secondary'} sx={{ minHeight: 20, overflowWrap: 'anywhere' }}>
                {setProblem || rowSetText({ count: idList.length }, t)}
              </Typography>
            </>
          )}
          <Typography variant="body2" color="text.secondary">{t('Of the rows read, those these conditions keep are checked.')}</Typography>
        </Stack>
      )}
      <EtlFilterEditor value={node} onChange={setNode} columnList={table?.columnList ?? []} choiceByName={choiceByName} topAction={presetMenu} />
      {/* what the filter reads as: one line, there in every state */}
      <Typography variant="body2" color={problem ? 'warning.main' : 'text.secondary'} sx={{ minHeight: 40, overflowWrap: 'anywhere' }}>
        {problem ? problemWords : words ? `${t('Rows kept')}: ${words}` : t('Every row is kept.')}
      </Typography>
      <LogicDiagram value={filterEditEnd(node)} emptyText="No condition: every row." result={{ title: t('Kept'), text: t('the rows checked'), tone: 'green' }}
        leafCardOf={(leaf) => ({ title: leaf.column ? columnLabelOf(leaf.column) : t('Column'), text: leaf.column ? conditionText(leaf, { word: t, columnLabelOf: () => leaf.column }) : '', tone: 'blue' })} />
    </FormDialog>
  );
}

// How a row of the source finds its row of the target (doc/chk_impl_action.md#how-a-row-finds-its-row): a
// query answering exactly one row of the target for each row of the source. Four ways (IDENTIFY_MODE_LIST):
// the same id, the same value of one column, the same values of several (all of them), or an expression
// of pairs of columns joined by AND, OR and NOT (the logic expression: LogicEditor, LogicDiagram). The form
// holds { mode, columnList, expression } (the expression as an editor holds it: logicEditStart)
export function identifyFormOf(identify) {
  const mode = identifyModeOf(identify);
  const pairOf = (one) => ({ source: one.source ?? '', target: one.target ?? '', ...(one.stepList?.length ? { stepList: one.stepList } : {}) });
  return { mode, columnList: (identify?.columnList ?? []).map(pairOf),
    expression: logicEditStart(identify?.by === 'expression' ? logicMap(identify.expression, pairOf) : null) };
}

const pairIsOpen = (one) => !one.source || !one.target || (one.stepList ?? []).some(stepProblem);
// what keeps the way written from being saved, in words to give t(): '' when nothing does
export function identifyProblemOf(value) {
  const mode = value.mode ?? identifyModeOf({ by: value.by, columnList: value.columnList });
  if (mode === 'key' || mode === 'key-one') {
    const columnList = mode === 'key-one' ? (value.columnList ?? []).slice(0, 1) : value.columnList ?? [];
    return !columnList.length || columnList.some(pairIsOpen) ? 'Not complete yet: a key names a column of each side for every line of it.' : '';
  }
  if (mode === 'expression') {
    const expression = logicEditEnd(value.expression);
    if (logicIsEmpty(expression)) return 'Not complete yet: an expression names at least one pair of columns.';
    const notProblem = logicProblem(expression, () => '');
    if (notProblem) return notProblem;
    return logicLeafList(expression).some(pairIsOpen) ? 'Not complete yet: every pair of columns names a column of each side.' : '';
  }
  return '';
}

// the identify of an action as written: without what only the form keeps
export function identifyClean(value) {
  const mode = value.mode ?? identifyModeOf({ by: value.by, columnList: value.columnList });
  const pairClean = (one) => ({ source: one.source, target: one.target, ...(one.stepList?.length ? { stepList: one.stepList } : {}) });
  if (mode === 'key' || mode === 'key-one') {
    const columnList = (value.columnList ?? []).filter((one) => one.source && one.target).map(pairClean);
    return { from: 'inline', by: 'key', columnList: mode === 'key-one' ? columnList.slice(0, 1) : columnList };
  }
  if (mode === 'expression') return { from: 'inline', by: 'expression', expression: logicMap(logicEditEnd(value.expression), pairClean) };
  return { from: 'inline', by: 'guid' };
}

// one pair of columns: the column of the source, its steps, the column of the target it is looked for in
function IdentifyPairRow({ pair, onChange, onRemove, sourceTable, targetTable, isRemovable = true }) {
  return (
    <Box>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <SelectField isCompact label={t('Column of the source')} value={pair.source} onChange={(source) => onChange({ ...pair, source })} sx={{ flex: 1, minWidth: 0 }}
          optionList={(sourceTable?.columnList ?? []).map((column) => ({ value: column.logical, label: columnOptionLabel(column) }))} />
        <EastOutlined sx={{ fontSize: 16, color: 'text.secondary', flex: 'none' }} />
        <SelectField isCompact label={t('Column of the target')} value={pair.target} onChange={(target) => onChange({ ...pair, target })} sx={{ flex: 1, minWidth: 0 }}
          optionList={(targetTable?.columnList ?? []).map((column) => ({ value: column.logical, label: columnOptionLabel(column) }))} />
        <Tooltip title={t('Steps the source value goes through before it is looked for')} disableInteractive>
          <Button size="small" onClick={() => onChange({ ...pair, isStepShown: !pair.isStepShown })} sx={{ flex: 'none' }}>{pair.stepList?.length ? t('Steps ({count})', { count: pair.stepList.length }) : t('Steps…')}</Button>
        </Tooltip>
        {isRemovable ? <IconButton size="small" aria-label={t('Remove')} onClick={onRemove}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton> : null}
      </Stack>
      {pair.isStepShown && <Box sx={{ mt: 0.75, ml: 1.5 }}><EtlStepEditor value={pair.stepList ?? []} onChange={(stepList) => onChange({ ...pair, stepList })}
        typeClass={typeClassOf((sourceTable?.columnList ?? []).find((column) => column.logical === pair.source)?.type)} empty="No step: the value of the source column is looked for as it is." /></Box>}
    </Box>
  );
}

// how a row of the source finds its row of the target, in four ways
export function IdentifyFields({ value, onChange, sourceTable, targetTable }) {
  const mode = value.mode ?? identifyModeOf({ by: value.by, columnList: value.columnList });
  const columnList = value.columnList ?? [];
  const expression = value.expression ?? logicEditStart(null);
  const set = (index, next) => onChange({ ...value, mode, columnList: columnList.map((one, at) => (at === index ? next : one)) });
  const modeSet = (next) => {
    const pairStart = columnList[0] ?? { source: '', target: '' };
    // a way chosen starts from what the one before had: its pairs of columns
    if (next === 'key-one') onChange({ ...value, mode: next, columnList: [pairStart] });
    else if (next === 'key') onChange({ ...value, mode: next, columnList: columnList.length ? columnList : [pairStart] });
    else if (next === 'expression') onChange({ ...value, mode: next, expression: logicIsEmpty(logicEditEnd(expression)) ? { op: 'and', itemList: columnList.length ? columnList : [pairStart] } : expression });
    else onChange({ ...value, mode: next });
  };
  const columnLabelOf = (table, logical) => (table?.columnList ?? []).find((column) => column.logical === logical)?.name || logical;
  return (
    <Stack spacing={0.75}>
      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <SelectField label={t('How a row finds its row in the target')} size="small" value={mode} sx={{ flex: '0 1 320px' }} onChange={modeSet}
          optionList={IDENTIFY_MODE_LIST.map((one) => ({ value: one.id, label: t(one.label) }))} />
        <Typography variant="body2" color="text.secondary" sx={{ flex: '1 1 300px' }}>
          {t(IDENTIFY_MODE_BY[mode]?.what ?? '')} {t('None: the row is missing. Several: an abnormality, reported as such.')}
        </Typography>
      </Stack>
      {(mode === 'key' || mode === 'key-one') && (mode === 'key-one' ? columnList.slice(0, 1) : columnList).map((one, index) => (
        <IdentifyPairRow key={index} pair={one} onChange={(next) => set(index, next)} onRemove={() => onChange({ ...value, mode, columnList: columnList.filter((_, at) => at !== index) })}
          sourceTable={sourceTable} targetTable={targetTable} isRemovable={mode === 'key'} />
      ))}
      {mode === 'key' && <Box><Button size="small" startIcon={<AddOutlined />} onClick={() => onChange({ ...value, mode, columnList: [...columnList, { source: '', target: '' }] })}>{t('Add a column to the key')}</Button></Box>}
      {mode === 'expression' && (
        <>
          <LogicEditor value={expression} onChange={(next) => onChange({ ...value, mode, expression: next })} leafNew={() => ({ source: '', target: '' })} leafAddLabel="Pair of columns"
            emptyText="No pair of columns yet." groupEmptyText="An empty group always holds."
            renderLeaf={({ leaf, onChange: leafChange, onRemove }) => <IdentifyPairRow pair={leaf} onChange={leafChange} onRemove={onRemove} sourceTable={sourceTable} targetTable={targetTable} />} />
          <LogicDiagram value={logicEditEnd(expression)} emptyText="No pair of columns yet." result={{ title: t('judged its row'), text: t('the one row of the target it answers'), tone: 'green' }}
            leafCardOf={(leaf) => ({ title: t('same value'), text: leaf.source || leaf.target ? `${columnLabelOf(sourceTable, leaf.source)} ＝ ${columnLabelOf(targetTable, leaf.target)}` : '', tone: 'amber' })} />
        </>
      )}
    </Stack>
  );
}

// how the rows of an action are found, in a form of its own. Taken from a table map, it starts from
// what the map says and is written into the action when saved
function IdentifyDialog({ plan, detail, onSave, onClose }) {
  const { action } = detail;
  const isFromMap = action.identify?.from === 'table-map';
  const said = isFromMap ? detail.resolved?.identify : action.identify;
  const [value, setValue] = useState(() => identifyFormOf(said));
  const problem = identifyProblemOf(value);
  const migPlanName = (param) => plan?.paramList?.find((one) => one.id === param)?.name ?? param;
  return (
    <FormDialog title={t('Rows found by')} width="md" actionLabel={t('Save')} busyKey="check-plan-action-set" isDisabled={Boolean(problem)} actionWhy={t(problem)} onClose={onClose}
      lead={t('How a row is found is a query answering exactly one row of the target for each row of the source checked: by its id, by the values of one or several columns, or by an expression of pairs of columns.')}
      onAction={() => onSave(identifyClean(value))}>
      {isFromMap && <Alert severity="info" sx={{ py: 0 }}>{t('Taken from the table map {table} of {plan}. Saved here, it is written in the action, and follows the map no more.', { table: action.identify.map ?? action.identify.table, plan: migPlanName(action.identify.param) })}</Alert>}
      <IdentifyFields value={value} onChange={setValue} sourceTable={detail.table.source} targetTable={detail.table.target} />
      {/* what keeps it from being saved: one line, there in every state */}
      <Typography variant="body2" color="warning.main" sx={{ minHeight: 20 }}>{problem ? t(problem) : ''}</Typography>
    </FormDialog>
  );
}

// The basic things of an action, as tiles alike, the source at the left and the target at the
// right: the table read from and the table looked into (given when it was made), **which rows are
// checked** of each, then **how a row finds its row** across both; each but the tables a button
// opening its form (a row count: the rows counted on each side)
function ActionBasics({ plan, detail, onIdentify, onFilter, onTable }) {
  const { action } = detail;
  const isCompare = action.kind === 'row-compare';
  const paramName = (param) => plan.paramList.find((one) => one.id === param)?.name ?? param;
  // a table of the plan and the version of it read: changed to another table or version of the plan
  const tableTile = (side, caption) => {
    const one = sideOf(detail, side);
    const table = detail.table?.[side];
    return <FactTile caption={t(caption)} icon={<TableChartOutlined />} tone={one.isMissing ? 'warning.main' : undefined} main={one.isMissing ? t('{name}: not a table of the plan', { name: one.name || one.table || '?' }) : sideText(detail, side) || table?.name}
      sub={[paramName(one.param), one.table, one.versionCount > 1 ? t('version {number} of {count}', { number: one.version, count: one.versionCount }) : ''].filter(Boolean).join(' · ')}
      onClick={() => onTable(side)} actionLabel={t('Change')} />;
  };
  const filterTile = (key, caption) => {
    // the source of a row comparison: the set of rows it reads, when it reads one, then its conditions
    const rowSet = key === 'filter' && isCompare ? action.rowSet : null;
    const words = rowSet ? sourceRowsShownOf(rowSet, action[key], '', t) : action[key] ? filterWords(action[key], t) : '';
    return <FactTile caption={t(caption)} icon={<FilterAltOutlined />} tone={action[key] || rowSet ? 'info.main' : 'text.secondary'} main={words || t('every row')} title={words}
      sub={rowSet ? (action[key] ? t('the rows of the set these conditions keep') : t('the rows of the set, read by their ids')) : action[key] ? t('only the rows these conditions keep') : t('no condition')}
      onClick={() => onFilter(key)} actionLabel={t('Change')} />;
  };
  const found = detail.resolved ? identifyText(detail.resolved.identify, t) : '';
  return (
    <FactTileGrid columnCount={2}>
      {tableTile('source', 'Source table')}
      {tableTile('target', 'Target table')}
      {filterTile('filter', isCompare ? 'Rows of the source checked' : 'Rows of the source counted')}
      {filterTile('targetFilter', isCompare ? 'Rows of the target checked' : 'Rows of the target counted')}
      {isCompare && <FactTile isWide caption={t('Rows found by')} icon={<KeyOutlined />} tone="warning.main" main={found} title={found} onClick={onIdentify} actionLabel={t('Change')}
        sub={action.identify?.from === 'table-map' ? t('as the table map {table} finds them', { table: action.identify.map ?? action.identify.table }) : detail.resolved?.identify?.by === 'key' ? t('the row holding the same values') : t('the row with the id of the source row')} />}
    </FactTileGrid>
  );
}

// Which table of the plan a side of an action reads, and which version of it: another table, or another
// version of the same. What the action expects of its columns is kept and held against what it reads
// then, so what differs is said under What it depends on (doc/chk_impl.md#dependencies)
function ActionSideDialog({ plan, detail, side, onSave, onClose }) {
  const one = sideOf(detail, side);
  const [value, setValue] = useState(one.tableId ? `${one.tableId}@${one.version}` : '');
  const optionList = (plan.tableList ?? []).flatMap((table) => [...(table.versionList ?? [])].reverse().map((version) => ({
    value: `${table.id}@${version.number}`, label: `${table.name || table.logical} (${table.param}.${version.logical || table.logical}) v${version.number}${version.number === table.version ? ` · ${t('latest')}` : ''}` })));
  const [table, version] = value.split('@');
  const isSame = table === one.tableId && Number(version) === one.version;
  return (
    <FormDialog title={t(side === 'source' ? 'The source table it reads' : 'The target table it reads')} actionLabel={t('Read it')} busyKey="check-plan-action-set" onClose={onClose}
      isDisabled={!value || isSame} actionWhy={!value ? t('Choose the table first.') : t('It reads that version already.')} onAction={() => onSave({ table, version: Number(version) })}
      lead={t('A table of the plan, or another version of the one it reads. What the action expects of its columns is kept and held against what it reads then: a column it lacks, or of another kind, is said under What it depends on. A table is taken into the plan on the Tables of the plan.')}>
      <SelectField label={t('Table of the plan')} value={value} onChange={setValue} optionList={optionList} emptyLabel={t('choose one')} isSearchable />
      {one.tableId && <Box><ActionButton isCompact variant="outlined" icon={<TableChartOutlined />} onClick={() => { store.dialogClose(); store.go(`/check/plan/${plan.id}/table/${one.tableId}`); }}>The table it reads…</ActionButton></Box>}
    </FormDialog>
  );
}

// what the conditions of the target mean for a row comparison: the rows they leave out are not checked
const TARGET_FILTER_NOTE = 'A row of the source whose row in the target these conditions leave out is not checked. A row of the source with no row in the target at all is still missing.';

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
      {isCompare && <NumberField size="small" label={t('Rows per batch')} value={form.batchSize} isEmptyAllowed min={1} onChange={(value) => setForm({ ...form, batchSize: value })} placeholder={String(plan.option?.batchSize ?? '')}
        sx={{ flex: '0 1 170px' }} />}
      <TextField size="small" label={t('Note')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} placeholder={t('What is worth knowing of this action')}
        slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: '1 1 260px' }} />
      <FormControlLabel sx={{ mr: 0 }} control={<Switch size="small" checked={form.isDisabled} onChange={(event) => setForm({ ...form, isDisabled: event.target.checked })} />}
        label={<Typography sx={{ fontSize: 13.5 }}>{t('Switched off: left out when the plan runs')}</Typography>} />
      <ActionButton variant="contained" busyKey="check-plan-action-set" disabled={!isDirty} disabledWhy={t('Nothing changed yet.')} onClick={save} sx={{ ml: 'auto' }}>Save the settings</ActionButton>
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
const FILTER_LEAD = 'Conditions on the columns of the table, joined by groups: all of, any of, not (of one item), nested as needed. With no condition, every row. The tool judges them on the rows it reads, so they mean the same whatever the database is reached through.';
// the two ways an action is shown in its dialog (uiState check-plan-action.mode): its form, or its scene
// alone, drawn and changed as the plan's scenes are (graph/check-plan-scenes.js actionProviderOf)
const ACTION_MODE_LIST = [
  { value: 'form', label: 'Form', icon: ViewAgendaOutlined, tip: 'Its tables, how its rows are found, which rows are checked, its settings and its column rules, one under another' },
  { value: 'visual', label: 'Visual', icon: HubOutlined, tip: 'Its two tables drawn, a line per column compared, changed where they are drawn: its scene alone' },
];
// a constant column made: the form of a rule asking for its column and its value
const CONST_NEW = { index: null, rule: { compare: 'pipeline', target: '', stepList: [{ op: 'const', value: '' }] }, sourceColumn: null, targetColumn: null, isConst: true };
const CheckPlanAction = observer(function CheckPlanAction({ id, action: actionId, ruleKey = '', filterKey: filterKeyInitial = '', isIdentify: isIdentifyInitial = false, isConstNew = false, isTrial = false, onClose }) {
  const [plan, planLoad] = usePlan(id);
  const mode = uiState.get('check-plan-action.mode');
  const [detail, setDetail] = useState(null);
  const [editing, setEditing] = useState(null);
  // the rule of a column of the scene being removed (its question, over this dialog)
  const [ruleRemoving, setRuleRemoving] = useState(null);
  const [filterKey, setFilterKey] = useState(filterKeyInitial);
  const [isIdentify, setIsIdentify] = useState(isIdentifyInitial);
  // the side whose table (or version of it) is being changed
  const [sideEditing, setSideEditing] = useState('');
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
  const choiceMapName = (ref) => (ref?.from === 'plan' ? plan?.choiceMapList?.find((one) => one.key === ref.key)?.name ?? ref.key : ref?.from === 'mig-plan' ? ref.key : ref?.from === 'inline' ? t('its own map') : '');
  const migPlanName = (param) => plan?.paramList.find((one) => one.id === param)?.name ?? param;
  const title = detail?.resolved?.name || action?.name || (action ? `${sideText(detail, 'source')} → ${sideText(detail, 'target')}` : t('Reading…'));
  const filterSide = filterKey === 'targetFilter' ? 'target' : 'source';
  const filterTitle = t(filterKey === 'targetFilter' ? (isCompare ? 'Rows of the target checked' : 'Rows of the target counted') : isCompare ? 'Rows of the source checked' : 'Rows of the source counted');
  const filterNote = isCompare && filterKey === 'targetFilter' ? TARGET_FILTER_NOTE : '';
  // the source of a row comparison may read a set of rows instead of its whole table: asked in the same form
  const isRowSetOffered = isCompare && filterKey === 'filter';
  const filterSaved = (node, rowSet) => {
    const next = { ...action, [filterKey]: node ?? undefined };
    if (isRowSetOffered) next.rowSet = rowSet ?? undefined;
    return next;
  };
  // opened at one thing: found once the action is read
  const [isSole, setIsSole] = useState(Boolean(filterKeyInitial) || isIdentifyInitial);
  useEffect(() => {
    if (!detail || detail.error || !isCompare) return;
    if (ruleKey && isRuleOwn) {
      const isConst = ruleKey.startsWith('target:');
      const row = rowList.find((one) => (isConst ? !one.rule.source && one.rule.target === ruleKey.slice(7) : one.rule.source === ruleKey));
      if (row) { setEditing(row); setIsSole(true); }
    }
    if (isConstNew && isRuleOwn) { setEditing(CONST_NEW); setIsSole(true); }
  }, [detail === null]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (isTrial && detail?.isRunnable) tryRun(); }, [Boolean(detail?.isRunnable)]); // eslint-disable-line react-hooks/exhaustive-deps
  // ---- its scene alone (the visual mode): drawn by the plan's scenes, narrowed to it, changed where it is drawn
  // a form of this action a command of its scene asks for: opened here, in this dialog
  const formOpenRef = useRef(null);
  formOpenRef.current = (param) => {
    if (param.isIdentify) setIsIdentify(true);
    else if (param.filterKey) setFilterKey(param.filterKey);
    else if (param.isConstNew) setEditing(CONST_NEW);
    else if (param.ruleKey) {
      const isConst = param.ruleKey.startsWith('target:');
      const row = rowList.find((one) => (isConst ? !one.rule.source && one.rule.target === param.ruleKey.slice(7) : one.rule.source === param.ruleKey));
      if (row) setEditing(row);
    }
  };
  // what its edits and commands do: the plan and the action read again (the page behind too); going to
  // another scene or page leaves the dialog (the action removed: the actions of the plan)
  const sceneAct = useMemo(() => {
    const reload = async () => { await Promise.all([planLoad(), load()]); store.refresh(); };
    return {
      // the forms of this action, and the question removing a rule of a column, stand over this dialog
      dialogOpen: (dialog, param) => (dialog === 'check-plan-action' && param?.action === actionId ? formOpenRef.current(param)
        : dialog === 'check-plan-rule-remove' ? setRuleRemoving(param) : store.dialogOpen(dialog, param)),
      call: (name, param) => store.call(name, param),
      run: (key, work, message) => store.run(key, work, message),
      go: (to) => { onClose(); store.go(to); },
      reload,
      sceneGo: async (to) => { if (to === actionPathOf(actionId)) { await reload(); return; } onClose(); await store.refresh(); },
      execNew: () => checkExecNew(id),
      ruleCard: ruleCardOf,
      columnCard: columnCardOf,
      listOf: () => [],
      throughListOf: () => [],
    };
  }, [id, actionId, planLoad, load, onClose]);
  const sceneProvider = useMemo(() => (plan && !plan.error
    ? actionProviderOf(checkPlanProviderBuild(plan, { word: t, act: sceneAct, signature: checkPlanSceneSignatureOf(plan, language.code) }), actionId) : null), [plan, sceneAct, actionId]);
  if (isSole) {
    if (!detail || !plan) return null;
    return (
      <>
        {editing && <RuleEditor plan={plan} detail={detail} row={editing} onSave={(rule) => { const list = [...(action.column?.columnList ?? [])]; if (editing.index === null) list.push(rule); else list[editing.index] = rule; save({ ...action, column: { from: 'inline', columnList: list } }, onClose); }}
          onRemove={editing.index === null ? null : () => save({ ...action, column: { from: 'inline', columnList: (action.column?.columnList ?? []).filter((_, at) => at !== editing.index) } }, onClose)} onClose={onClose} />}
        {filterKey && <FilterDialog title={filterTitle} note={filterNote} value={action[filterKey]} table={detail.table[filterSide]} choiceList={detail.choice[filterSide]} lead={t(FILTER_LEAD)}
          rowSet={action.rowSet ?? null} isRowSetOffered={isRowSetOffered} onSave={(node, rowSet) => save(filterSaved(node, rowSet), onClose)} onClose={onClose} />}
        {isIdentify && isCompare && <IdentifyDialog plan={plan} detail={detail} onSave={(identify) => save({ ...action, identify }, onClose)} onClose={onClose} />}
      </>
    );
  }
  const nameDefault = action ? (action.name ? `${sideText(detail, 'source')} → ${sideText(detail, 'target')}` : title) : '';
  const isReady = detail && !detail.error && plan && !plan.error;
  // one size in either mode: switching never makes it jump (doc/dmt_core_principle.md#leading-a-person)
  return (
    <DetailDialog title={title} isLarge onClose={onClose}
      titleAction={action && <ActionTitleAction action={action} nameDefault={nameDefault} onRename={(name) => save({ ...action, name: name || undefined })}
        onRemove={() => act('check-plan-action-remove', () => store.call('check/plan/action/remove', { id, action: actionId }), { success: 'Removed.' })} />}
      headerActions={<>
        <PageModeSwitch value={mode} onChange={(next) => uiState.set('check-plan-action.mode', next)} label="How the action is shown" modeList={ACTION_MODE_LIST} />
        {detail?.isRunnable && <ActionButton icon={<ScienceOutlined />} busyKey="check-plan-action-try" onClick={tryRun} title={t('Run it now on its first {count} rows: nothing is kept', { count: TRIAL_ROW_MAX })}>Try it</ActionButton>}
      </>}>
      {detail?.error && <Alert severity="error">{detail.error}</Alert>}
      {isReady && mode === 'visual' && (
        sceneProvider ? (
          // its scene alone: no path to another scene, the forms its commands ask for opened here
          <Box sx={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
            <DiagramScenes provider={sceneProvider} title={title} />
            {ruleRemoving && <CheckPlanRuleRemove {...ruleRemoving} onClose={() => setRuleRemoving(null)} />}
          </Box>
        ) : <Empty>{t('The plan read has no such action: it was removed, or the plan was checked out at a version without it.')}</Empty>
      )}
      {isReady && mode !== 'visual' && (
        <>
          {/* its four basic things, alike: its two tables, how a row finds its row, which rows are checked */}
          <ActionBasics plan={plan} detail={detail} onIdentify={() => setIsIdentify(true)} onFilter={setFilterKey} onTable={setSideEditing} />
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
                  {isRuleOwn ? t('Written in the action: a row opens its rule.') : t('Taken from the table map {table} of {plan}: what the migration writes is what the check expects. Write them into the action to change them.', { table: action.column.map ?? action.column.table, plan: migPlanName(action.column.param) })}
                </Typography>
                {isRuleOwn
                  ? <Button size="small" startIcon={<AddOutlined />} onClick={() => setEditing(CONST_NEW)}>{t('A constant column')}</Button>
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
      {filterKey && <FilterDialog title={filterTitle} note={filterNote} value={action[filterKey]} table={detail.table[filterSide]} choiceList={detail.choice[filterSide]} lead={t(FILTER_LEAD)}
        rowSet={action.rowSet ?? null} isRowSetOffered={isRowSetOffered} onSave={(node, rowSet) => save(filterSaved(node, rowSet), () => setFilterKey(''))} onClose={() => setFilterKey('')} />}
      {isIdentify && isCompare && <IdentifyDialog plan={plan} detail={detail} onSave={(identify) => save({ ...action, identify }, () => setIsIdentify(false))} onClose={() => setIsIdentify(false)} />}
      {sideEditing && <ActionSideDialog plan={plan} detail={detail} side={sideEditing} onSave={(ref) => save({ ...action, [sideEditing]: ref }, () => setSideEditing(''))} onClose={() => setSideEditing('')} />}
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

const choiceMapValueOf = (ref) => (ref?.from === 'plan' ? `plan:${ref.key}` : ref?.from === 'mig-plan' ? `mig-plan:${ref.param}:${ref.key}` : ref?.from === 'inline' ? 'inline' : '');

// a side of the action a form is of, as { param, table } (the logical name): an action of a plan names a table
// of the plan (tableBySide of check/plan/action/get), one written elsewhere (Migration check input) its
// parameter and table
const detailSideOf = (detail, side) => {
  const by = detail?.tableBySide?.[side];
  return by ? { param: by.param, table: by.logical } : detail?.action?.[side] ?? {};
};

// the rule as written: what its way of comparing does not use is left out
export function ruleClean(rule) {
  const isCompared = rule.compare && rule.compare !== 'ignore';
  const choiceBy = rule.choice?.by ?? 'value';
  const out = { compare: rule.compare };
  if (rule.source) out.source = rule.source;
  if (isCompared && rule.target) out.target = rule.target;
  if (rule.compare === 'pipeline') {
    // one comparison, or several joined (check-pipeline.js): written as short as it says the same
    const { compare: _compare, source: _source, target: _target, note: _note, reason: _reason, lookup: _lookup, choice: _choice, ...said } = pipelineRuleOf(rule, pipelineTreeOf(rule)); // eslint-disable-line no-unused-vars
    Object.assign(out, said);
  }
  if (rule.compare === 'lookup') {
    const by = rule.lookup?.by ?? 'id';
    out.lookup = { by, ...(rule.lookup?.isNameChecked && by === 'id' ? { isNameChecked: true } : {}) };
    // the records referred to: the tables named (a lookup of several) and the expression as it is
    // edited, kept whole while it is made (a group of one item keeps how it is joined)
    if (by === 'record') out.lookup = { ...out.lookup, ...(rule.lookup?.table ? { table: rule.lookup.table } : {}), match: rule.lookup?.match ?? { op: 'and', itemList: [] } };
  }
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
// partList: the parts shown, the card of one thing of the scene of a column (view/CheckRuleCard.jsx
// ColumnPartCard): way, target, same, steps, targetSteps, lookup, choice, reason, none, diagram, note; every
// one when absent. stepOnly: { side, index?, leaf? }, the steps that card is of alone, the one it stands for marked
export function RuleFields({ plan, detail, row, rule, onRuleChange, isTargetChosen = true, isCompact = false, partList = null, stepOnly = null }) {
  const setRule = (next, isTyped = false) => onRuleChange(next, { isTyped });
  const isShown = (part) => !partList || partList.includes(part);
  const [migPlanMapList, setMigPlanMapList] = useState([]);
  const sourceTable = detail.table.source;
  const targetTable = detail.table.target;
  const sourceColumn = row.sourceColumn;
  const targetColumn = (targetTable?.columnList ?? []).find((one) => one.logical === rule.target) ?? null;
  const sourceChoice = sourceColumn?.choice ? detail.choice.source.find((one) => one.name === sourceColumn.choice) ?? null : null;
  const targetChoice = targetColumn?.choice ? detail.choice.target.find((one) => one.name === targetColumn.choice) ?? null : null;
  const migPlanParamList = plan.paramList.filter((one) => one.type === 'mig-plan' && !one.isMissing);
  useEffect(() => {
    Promise.all(migPlanParamList.map((param) => store.call('check/plan/table-map/list', { id: plan.id, param: param.id }).then((out) => out.choiceMapList.map((one) => ({ ...one, param: param.id, paramName: param.name }))).catch(() => [])))
      .then((list) => setMigPlanMapList(list.flat()));
  }, [plan.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const isCompared = rule.compare && rule.compare !== 'ignore';
  // the columns of the target this column most likely corresponds to: offered first, each saying how likely
  const rankList = useColumnRank({ plan: plan.id, source: detailSideOf(detail, 'source'), column: sourceColumn?.logical, target: detailSideOf(detail, 'target') });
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
    ...migPlanMapList.map((one) => ({ value: `mig-plan:${one.param}:${one.key}`, label: `${one.paramName}: ${one.name} (${one.source} → ${one.target})` })),
    { value: 'inline', label: t('Its own mapping, written here') },
  ];
  const mapSet = (value) => {
    const [from, ...rest] = value.split(':');
    const map = from === 'plan' ? { from: 'plan', key: rest.join(':') } : from === 'mig-plan' ? { from: 'mig-plan', param: rest[0], key: rest.slice(1).join(':') }
      : { from: 'inline', optionList: rule.choice?.map?.optionList ?? optionPairPropose(sourceChoice, targetChoice), onMissing: rule.choice?.map?.onMissing ?? 'fail' };
    setRule({ ...rule, choice: { by: 'map', map } });
  };
  // the tables the lookups of a side refer to, read when a step of the form asks for them
  const tableOf = useRecordTableSet(plan, detail);
  const columnOf = (side, logical) => (detail.table[side]?.columnList ?? []).find((one) => one.logical === logical) ?? null;
  const columnSide = (column, logical) => (column ? { title: column.name || column.logical, text: `${column.logical} · ${t(typeLabelOf(column.type))}` } : logical ? { title: logical, text: '' } : null);
  return (
    <>
      {rule.source && isShown('way') && (
        <Box>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{t('How the column is judged the same')}</Typography>
          <ToggleButtonGroup exclusive size="small" value={rule.compare} onChange={(event, compare) => compare && compareSet(compare)} sx={{ flexWrap: 'wrap' }}>
            {COMPARE_LIST.map((compare) => <ToggleButton key={compare} value={compare} sx={{ textTransform: 'none', px: isCompact ? 1 : 1.5, ...(isCompact ? { fontSize: 12.5, py: 0.5 } : {}) }}>{t(COMPARE_LABEL[compare])}</ToggleButton>)}
          </ToggleButtonGroup>
        </Box>
      )}
      {isCompared && isTargetChosen && isShown('target') && <SelectField label={t('Column of the target')} value={rule.target ?? ''} onChange={(target) => setRule(rule.compare === 'pipeline' ? pipelineTargetSet(rule, target) : { ...rule, target })} emptyLabel={t('choose one')}
        optionList={columnOptionListRanked(targetTable?.columnList ?? [], rankList, columnOptionLabel, t)} />}
      {isCompared && targetColumn && isShown('target') && <Typography variant="caption" color="text.secondary">{t('Target')}: {columnInfo(targetColumn)}</Typography>}
      {rule.compare === 'same' && isShown('same') && <Typography variant="body2" color="text.secondary">{t('The two values are the same as their type means it: nothing and an empty text are one, two times are held as moments, two numbers as numbers, two ids without case.')}</Typography>}
      {rule.compare === 'pipeline' && (isShown('steps') || isShown('targetSteps')) && (
        <PipelineFields rule={rule} onChange={setRule} only={stepOnly} columnOf={columnOf} columnListOf={(side) => detail.table[side]?.columnList ?? []} tableOf={tableOf} />
      )}
      {rule.compare === 'lookup' && isShown('lookup') && (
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
          {rule.lookup?.by === 'record' && <LookupRecordFields plan={plan} detail={detail} rule={rule} sourceColumn={sourceColumn} targetColumn={targetColumn} onChange={setRule} isDiagramShown={isShown('diagram')} />}
        </Stack>
      )}
      {rule.compare === 'choice' && isShown('choice') && (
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
              <SelectField label={t('A value the mapping lacks')} value={rule.choice.map.onMissing ?? 'fail'} onChange={(onMissing) => setRule({ ...rule, choice: { by: 'map', map: { ...rule.choice.map, onMissing } } })}
                optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(CHOICE_ON_MISSING_LABEL[one]) }))} />
            </>
          )}
        </Stack>
      )}
      {rule.compare === 'ignore' && isShown('reason') && <TextField label={t('Why it is not compared')} value={rule.reason ?? ''} onChange={(event) => setRule({ ...rule, reason: event.target.value }, true)} multiline minRows={2} />}
      {!rule.compare && isShown('none') && <Typography variant="body2" color="text.secondary">{t('The column has no rule yet: it is not compared until a way is chosen.')}</Typography>}
      {/* the rule as a pipeline: the source value through its steps, held against the target (or ended on the card Not compared) */}
      {rule.compare === 'pipeline' && isShown('diagram') && <PipelineDrawing rule={rule} columnOf={columnOf} tableOf={tableOf} tableNameOf={(side) => detail.table[side]?.name || detail.table[side]?.logical || ''} choiceOf={(side, name) => detail.choice[side]?.find((one) => one.name === name) ?? null} />}
      {['same', 'ignore'].includes(rule.compare) && isShown('diagram') && (
        <EtlPipelineDiagram source={columnSide(sourceColumn, rule.source)} target={columnSide(targetColumn, rule.target)} stepList={[]} isJudged isAbandoned={rule.compare === 'ignore'} abandonLabel="Not compared" judgeLabel="the same?" />
      )}
      {isShown('note') && <TextField label={t('Note')} value={rule.note ?? ''} onChange={(event) => setRule({ ...rule, note: event.target.value }, true)} slotProps={{ inputLabel: { shrink: true } }} placeholder={t('What is worth knowing of this rule')} />}
    </>
  );
}

// what a pair of columns of the records referred to lacks before it can be kept
const recordPairProblem = (leaf) => (leaf.source && leaf.target ? '' : 'a pair names a column of each record');
export const lookupRecordProblem = (lookup) => (logicIsEmpty(lookup?.match) ? 'no pair of columns yet' : logicProblem(lookup.match, recordPairProblem));

// The tables the lookups of each side refer to: tableOf(side, logical) answers one of them ({ name, primaryName,
// columnList }), null while it is read (asked for then), { error } when it is not there. What the plan holds is known
// at once; a rule written outside a plan reads it where it reads the side from (detail.recordTableRead)
function useRecordTableSet(plan, detail) {
  const [foundBy, setFoundBy] = useState({});
  const askedRef = useRef(new Set());
  const wanted = useRef([]);
  const tableOf = (side, logical) => {
    if (!logical) return null;
    const param = detailSideOf(detail, side).param;
    const held = plan.tableByParam?.[param]?.[logical];
    if (held) return held;
    const key = `${param}:${logical}`;
    if (!askedRef.current.has(key)) { askedRef.current.add(key); wanted.current.push({ key, param, logical }); }
    return foundBy[key] ?? null;
  };
  // asked after the form is drawn: the drawing said which are needed
  useEffect(() => {
    const list = wanted.current;
    wanted.current = [];
    for (const { key, param, logical } of list) {
      (detail.recordTableRead ? detail.recordTableRead(param, logical) : store.call('check/plan/table/get', { id: plan.id, param, table: logical }))
        .then((out) => setFoundBy((before) => ({ ...before, [key]: out.table }))).catch((error) => setFoundBy((before) => ({ ...before, [key]: { error: error.message } })));
    }
  });
  return tableOf;
}

// the rule drawn while it is edited, as its scene draws it: scaled down when it is a little wider, else scrolled
const PIPELINE_FIT_WIDTH = 1500;
function PipelineDrawing({ rule, columnOf, tableOf, tableNameOf, choiceOf }) {
  const diagram = pipelineLanesBuild({ tree: pipelineTreeOf(rule), columnOf, tableOf, tableNameOf, choiceOf, word: t });
  const key = JSON.stringify([diagram.nodes, language.code]);
  const width = diagram.nodes.reduce((right, node) => Math.max(right, node.position.x + (node.size?.width ?? 90)), 0);
  const isFit = width <= PIPELINE_FIT_WIDTH;
  return (
    <SidewaysScroll isOff={isFit} sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, bgcolor: 'background.default' }} scrollSx={{ px: 1.5, py: 1.25, minHeight: 92 }}>
      <DiagramStill key={key} diagram={diagram} padding={2} isFit={isFit} />
    </SidewaysScroll>
  );
}

// The table of the records a lookup refers to, read when it is needed (it may be out of the tables of
// concern): { [logical]: table | null while it is read | { error } }. read(param, logical): how whoever
// holds the rule reads it (detail.recordTableRead: a rule written outside a plan, by Migration check input);
// not given: as the plan knows the tables of the parameter
function useRecordTable(planId, param, logical, read) {
  const [found, setFound] = useState(null);
  useEffect(() => {
    if (!param || !logical) { setFound(null); return undefined; }
    let isCurrent = true;
    setFound(null);
    (read ? read(param, logical) : store.call('check/plan/table/get', { id: planId, param, table: logical }))
      .then((out) => { if (isCurrent) setFound(out.table); }).catch((error) => { if (isCurrent) setFound({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [planId, param, logical]); // eslint-disable-line react-hooks/exhaustive-deps
  return found;
}

// A lookup compared by the records it refers to (doc/chk_impl_action.md#column-rules): the table of
// each side (the one its lookup refers to; a lookup of several tables names one), the pairs of
// their columns that hold the same values, joined by all of / any of / not as deep as needed (the
// general LogicEditor: components/LogicEditor.jsx), and the expression drawn (isDiagramShown: not where the
// scene of the column draws it already)
function LookupRecordFields({ plan, detail, rule, sourceColumn, targetColumn, onChange, isDiagramShown = true }) {
  const lookup = rule.lookup ?? {};
  const tableNameOf = (side, column) => lookup.table?.[side] || column?.targetList?.[0] || '';
  const tableName = { source: tableNameOf('source', sourceColumn), target: tableNameOf('target', targetColumn) };
  const table = { source: useRecordTable(plan.id, detailSideOf(detail, 'source').param, tableName.source, detail.recordTableRead), target: useRecordTable(plan.id, detailSideOf(detail, 'target').param, tableName.target, detail.recordTableRead) };
  const isRead = table.source && !table.source.error && table.target && !table.target.error;
  const match = logicEditStart(lookup.match);
  const set = (patch) => onChange({ ...rule, lookup: { ...lookup, by: 'record', ...patch } });
  // the first expression, once both tables are read: their primary names
  useEffect(() => {
    if (isRead && logicIsEmpty(lookup.match)) set({ match: { op: 'and', itemList: [lookupMatchStart(table.source, table.target)] } });
  }, [Boolean(isRead)]); // eslint-disable-line react-hooks/exhaustive-deps
  const columnOptionOf = (side) => (table[side]?.columnList ?? []).map((column) => ({ value: column.logical, label: columnOptionLabel(column) }));
  const tableField = (side, column) => {
    const targetList = column?.targetList ?? [];
    if (targetList.length < 2) return null;
    return <SelectField isCompact label={t(side === 'source' ? 'Table of the records of the source' : 'Table of the records of the target')} value={tableName[side]} sx={{ flex: 1, minWidth: 0 }}
      onChange={(logical) => set({ table: { ...lookup.table, [side]: logical }, match: { op: 'and', itemList: [] } })} optionList={targetList.map((one) => ({ value: one, label: one }))} />;
  };
  const columnName = (side, logical) => (table[side]?.columnList ?? []).find((one) => one.logical === logical)?.name || logical;
  return (
    <Stack spacing={1} sx={{ pl: 3.5 }}>
      {(tableField('source', sourceColumn) || tableField('target', targetColumn)) && <Stack direction="row" spacing={1}>{tableField('source', sourceColumn)}{tableField('target', targetColumn)}</Stack>}
      <Typography variant="body2" color="text.secondary">
        {t('The record the source refers to (in {source}) and the one the target refers to (in {target}) are the same when these columns of theirs hold the same values.', { source: tableName.source || '?', target: tableName.target || '?' })}
      </Typography>
      {[table.source, table.target].map((one, index) => (one?.error ? <Alert key={index} severity="warning" sx={{ py: 0 }}>{one.error}</Alert> : null))}
      {isRead && (
        <LogicEditor value={match} onChange={(next) => set({ match: next })} leafNew={() => ({ source: '', target: '' })} leafAddLabel="Pair of columns"
          emptyText="No pair of columns yet." groupEmptyText="An empty group always holds."
          renderLeaf={({ leaf, onChange: leafChange, onRemove }) => (
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
              <SelectField isCompact label={t('Column of the source record')} value={leaf.source} onChange={(source) => leafChange({ ...leaf, source })} sx={{ flex: 1, minWidth: 0 }} optionList={columnOptionOf('source')} />
              <Typography color="text.secondary" sx={{ flex: 'none', fontSize: 14 }}>＝</Typography>
              <SelectField isCompact label={t('Column of the target record')} value={leaf.target} onChange={(target) => leafChange({ ...leaf, target })} sx={{ flex: 1, minWidth: 0 }} optionList={columnOptionOf('target')} />
              <IconButton size="small" aria-label={t('Remove')} onClick={onRemove}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
            </Stack>
          )} />
      )}
      {isRead && isDiagramShown && (
        <LogicDiagram value={logicEditEnd(match)} emptyText="No pair of columns yet."
          leafCardOf={(leaf) => ({ title: leaf.source === leaf.target ? columnName('source', leaf.source) || '…' : `${columnName('source', leaf.source) || '…'} ＝ ${columnName('target', leaf.target) || '…'}`,
            text: leaf.source && leaf.target ? `${leaf.source === leaf.target ? leaf.source : `${leaf.source} ＝ ${leaf.target}`} · ${t('the same in both records')}` : t('choose the two columns'), tone: 'violet' })}
          result={{ title: t('The same record'), text: t('the lookups refer alike'), tone: 'green' }} />
      )}
      {!logicIsEmpty(lookup.match) && !lookupRecordProblem(lookup) && <Typography variant="caption" color="text.secondary">{lookupMatchText(logicEditEnd(match), t)}</Typography>}
    </Stack>
  );
}

// the form of one rule, in the action dialog. row: { index, rule, sourceColumn, targetColumn, isConst }
export function RuleEditor({ plan, detail, row, onSave, onRemove, onClose }) {
  const [rule, setRule] = useState(() => ({ ...row.rule, compare: row.isImplicit ? '' : row.rule.compare ?? 'same' }));
  const sourceTable = detail.table.source;
  const targetTable = detail.table.target;
  const sourceColumn = row.sourceColumn;
  const isCompared = rule.compare && rule.compare !== 'ignore';
  const choiceBy = rule.choice?.by ?? 'value';
  const pipelineWhy = rule.compare === 'pipeline' ? pipelineProblem(rule) : '';
  const isDisabled = !rule.compare || (isCompared && !rule.target) || Boolean(pipelineWhy) || (rule.compare === 'choice' && choiceBy === 'map' && !rule.choice?.map?.from) || (row.isConst && !rule.target)
    || (rule.compare === 'lookup' && rule.lookup?.by === 'record' && Boolean(lookupRecordProblem(rule.lookup)));
  // what the rule still lacks, said on its greyed-out Save
  const ruleWhy = t(!rule.compare ? 'Choose how the column is compared.' : (isCompared || row.isConst) && !rule.target ? 'Choose the column of the target.' : pipelineWhy ? pipelineWhy
    : rule.compare === 'choice' ? 'Choose the option set mapping.' : 'Name both columns of every pair of the records referred to.');
  const title = row.isConst || !rule.source ? t('A target column held against a constant') : `${sourceColumn?.name || rule.source}`;
  return (
    <FormDialog title={title} width="md" busyKey="check-plan-action-set" actionLabel={t('Save')} isDisabled={isDisabled} actionWhy={ruleWhy} onAction={() => onSave(ruleClean(rule))} onClose={onClose}
      lead={rule.source ? `${sourceTable?.logical} · ${sourceColumn ? columnInfo(sourceColumn) : rule.source}` : t('{table}: a column of the target that must hold a value of its own.', { table: targetTable?.logical })}>
      <RuleFields plan={plan} detail={detail} row={row} rule={rule} onRuleChange={setRule} />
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
      isDisabled={!form.source || !form.target} actionWhy={t('Choose the two option sets first.')} onClose={onClose}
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
      <SelectField label={t('A value the mapping lacks')} value={form.onMissing} onChange={(onMissing) => setForm({ ...form, onMissing })} optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(CHOICE_ON_MISSING_LABEL[one]) }))} />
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
    lead={t('{count} options of the source; an option without a pair is a value the mapping lacks.', { count: choice.source.optionList?.length ?? 0 })} emptyLabel={t('— no pair')} />;
}

// ---------- the options of a plan

const OPTION_FIELD_LIST = [
  ['batchSize', 'Rows per batch', 'A table is cut into batches of so many rows when it is about to be checked: its ids are scanned once, a batch every so many.'],
  ['maxConcurrency', 'Batches at once, at most', 'An upper bound: a batch starts once it has a worker of each database it reads, so with one connection on each side one batch goes at a time. More workers: a pool, or a connection working several times at once (a database parameter says it).'],
  ['workerCheckMaxSec', 'Longest wait to ask a worker again (seconds)', 'A worker that does not answer is asked again after 2 seconds, then twice as long each time it still does not, never longer than this. Its batch is checked by another worker meanwhile.'],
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
        <NumberField key={key} label={t(label)} value={form[key]} isEmptyAllowed min={0} onChange={(value) => setForm({ ...form, [key]: value })} placeholder={String(plan.option?.[key] ?? '')}
          helperText={t(helper)} />
      ))}
    </FormDialog>
  );
}

function CheckPlanRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the migration check plan {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="check-plan-remove" onClose={onClose}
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

// The rule of a column taken out of its action (the scene of the column, graph/check-column-edit.js), asked
// first in words of the case: what it compares now (or why it is not compared, or the constant it holds),
// what becomes of the column, where the rules come from (a table map: written into the action first), and
// the changes of the scene not saved, lost with it. onRemoved: what the scene does once it is gone (its edit
// left, the scene of the action shown)
const CheckPlanRuleRemove = observer(function CheckPlanRuleRemove({ id, action: actionId, segment, isDirty = false, onRemoved, onClose }) {
  const [plan] = usePlan(id);
  const action = plan && !plan.error ? (plan.actionList ?? []).find((one) => one.id === actionId) : null;
  const found = action ? columnRuleOf(action, segment) : null;
  if (!plan) return null;
  const rule = found?.written ?? {};
  const compiled = found?.compiled ?? {};
  const sourceName = compiled.sourceName || rule.source || '';
  const targetName = compiled.targetName || rule.target || '';
  const isConst = !rule.source;
  const way = compareShortOf(rule, t);
  const lead = [
    !found ? t('The action has no rule of this column any more.')
      : isConst ? t('The column {target} of the target is held against the constant {value}. Taken away, the column is held against nothing.', { target: targetName, value: String((rule.stepList ?? []).find((step) => step.op === 'const')?.value ?? '') })
        : rule.compare === 'ignore' ? (rule.reason ? t('{column} is not compared, for this reason: {reason}. Taken away, the reason goes with it: a column without a rule is not compared, and nothing says why.', { column: sourceName, reason: rule.reason })
          : t('{column} is not compared. Taken away, a column without a rule is not compared all the same: only the rule goes.', { column: sourceName }))
          : t('{column} is compared with {target} ({way}). Taken away, it is compared no more: a column without a rule is not compared.', { column: sourceName, target: targetName, way }),
    action?.column?.from === 'table-map' ? t('Its rules are those of a table map: they are written into the action first, and only this one goes.') : '',
    isDirty ? t('What was changed in this scene and not saved is lost with it.') : '',
  ].filter(Boolean).join(' ');
  // written, the scene told (it reads the plan again), then closed: stacked over the dialog of an action, that one stays
  const remove = () => store.run('check-plan-rule-remove', async () => {
    const base = action.column?.from === 'table-map' ? ((await store.call('check/plan/action/inline', { id, action: actionId })).action ?? action) : action;
    await store.call('check/plan/action/set', { id, action: actionId, data: columnRuleRemoved(base, segment) });
    onClose();
    await onRemoved?.();
  }, 'Removed.');
  return (
    <FormDialog title={isConst ? t('Remove the constant of {column}?', { column: targetName }) : t('Remove the rule of {column}?', { column: sourceName })} actionLabel={t('Remove the rule')} actionColor="error" busyKey="check-plan-rule-remove" onClose={onClose}
      isDisabled={!found} actionWhy={t('The action has no rule of this column any more.')} lead={lead} onAction={remove} />
  );
});

export const checkPlanDialogs = {
  'check-plan-from-mig-plan': CheckPlanFromMigPlan, 'check-plan-param': CheckPlanParam, 'check-plan-action-add': CheckPlanActionAdd, 'check-plan-action': CheckPlanAction,
  'check-plan-action-remove': CheckPlanActionRemove, 'check-plan-choice': CheckPlanChoice, 'check-plan-option': CheckPlanOption, 'check-plan-remove': CheckPlanRemove,
  'check-plan-rule-remove': CheckPlanRuleRemove,
};
