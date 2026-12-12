// The forms of a migration plan (doc/dmt_core_mig_plan.md), one level under its page: making one (a
// questionnaire: what kind of plan, which databases, which tables of the source), table maps added, a table
// map with its columns, one column, an option set mapping, a side bound to another database, its options
// and steps by hand, removing it, a plan read whole (a version of it, the plan an execution froze, the plan
// the file of a report holds). With them the forms it shares with the migration check plan, given its kind
// (view/plan-kind.js): its versions (CheckPlanVersion.jsx), what it depends on (CheckPlanDepend.jsx), its
// own tables (CheckPlanTable.jsx). Gathered in migPlanDialogs, which Dialog.jsx spreads among the dialogs
// of the app.
//
// What the editors of a map read of the plan is its view by the logical names of its tables
// (migPlanMapView of graph/mig-map-scenes.js): its sides (the tables of the plan, the version each map
// reads), its maps (key: the id of a map), its option set mappings.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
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
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import AutoFixHighOutlined from '@mui/icons-material/AutoFixHighOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EastOutlined from '@mui/icons-material/EastOutlined';
import FilterAltOutlined from '@mui/icons-material/FilterAltOutlined';
import HubOutlined from '@mui/icons-material/HubOutlined';
import NoteAddOutlined from '@mui/icons-material/NoteAddOutlined';
import PlaylistAddCheckOutlined from '@mui/icons-material/PlaylistAddCheckOutlined';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import { ActionButton, DataTable, DetailDialog, Empty, FormDialog, KeyValue, SelectField, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { NameField, nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { ScopeRefField } from '../scope/ScopeRefField.jsx';
import { uiState } from '../ui-state.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { act } from './dialog-act.js';
import { migPlanMapView, typeLabelOf } from '../graph/mig-map-scenes.js';
import { EtlPipelineDiagram } from '../etl/EtlPipelineDiagram.jsx';
import { EtlStepEditor } from '../etl/EtlStepEditor.jsx';
import { stepText as etlStepText, typeClassOf } from '../etl/etl-op.js';
import {
  MATCH_LABEL, MATCH_LIST, NUMBER_TYPE_SET, ON_MISSING_LABEL, ON_MISSING_LIST, PROCESS_COLOR, PROCESS_LABEL, PROCESS_LIST, WRITE_BY_MATCH, WRITE_LABEL,
  constValueOf, frozenChoiceOf, frozenTableOf, optionPairPropose, problemListOfChoice, tableConcernDefault, tableMapRowList,
} from './mig-plan-data.js';
import { planFromText, versionText } from './check-data.js';
import { planVersionDialogsOf } from './CheckPlanVersion.jsx';
import { planDependDialogsOf } from './CheckPlanDepend.jsx';
import { planTableDialogsOf } from './CheckPlanTable.jsx';
import { MigPlanCanvas } from './MigPlanCanvas.jsx';

// a step in a few words, in the language shown
const stepText = (step) => etlStepText(step, t);

// the plan as a form reads it: as mig-plan/get answers it, and its view by the logical names of its tables
export function useMigPlan(id) {
  const [plan, setPlan] = useState(null);
  const load = useCallback(() => store.call('mig-plan/get', { id }).then(setPlan).catch((error) => setPlan({ error: error.message })), [id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const view = useMemo(() => (plan && !plan.error ? { ...migPlanMapView(plan), id: plan.id, problemList: plan.problemList ?? [] } : plan), [plan]);
  return { plan, view, reload: load };
}

// an execution of a plan, made at once (no form) and shown: it freezes the plan as it is read now; it is
// run from its page, after its accounts are bound (a migration writes into the target: never run at once)
export const migExecNew = (planId) => store.run('mig-exec-create', async () => {
  const out = await store.call('mig-exec/create', { plan: planId });
  await store.refresh();
  store.dialogClose();
  store.go(`/mig-exec/${out.id}`);
  return out;
}, 'The plan is frozen into a new execution: bind its accounts, then run it.');

const databaseOptionList = (folder) => store.listShown(store.listOfFolder(store.databaseList, folder)).map((one) => ({ value: one.id, label: one.isExample ? `${one.name} (${t('example')})` : one.name }));

// ---------- a plan made: a questionnaire (doc/dmt_core_principle.md#leading-a-person)

const MigPlanCreate = observer(function MigPlanCreate({ source: sourceGiven = '', target: targetGiven = '', tableList: tableGiven = null, onClose }) {
  const [answer, setAnswer] = useState({ kind: tableGiven ? 'chosen' : 'proposed', source: sourceGiven, target: targetGiven, which: tableGiven ? 'chosen' : 'found', tableList: tableGiven ?? [], name: '' });
  const answerSet = (patch) => setAnswer((old) => ({ ...old, ...patch }));
  const [offered, setOffered] = useState({});
  // the tables read of each database: what the source offers, what the target has by name
  useEffect(() => {
    for (const database of [answer.source, answer.target].filter(Boolean)) {
      if (offered[database]) continue;
      store.call('database/table/list', { id: database, isRead: true }).then((out) => setOffered((old) => ({ ...old, [database]: out.tableList ?? [] })))
        .catch(() => setOffered((old) => ({ ...old, [database]: [] })));
    }
  }, [answer.source, answer.target]); // eslint-disable-line react-hooks/exhaustive-deps
  const sourceTableList = (offered[answer.source] ?? []).filter((one) => one.timeRead);
  const found = useMemo(() => tableConcernDefault(sourceTableList, offered[answer.target] ?? []), [sourceTableList, offered, answer.target]); // eslint-disable-line react-hooks/exhaustive-deps
  const isEmpty = answer.kind === 'empty';
  const tableList = isEmpty ? [] : answer.which === 'found' ? found : answer.tableList;
  const nameOf = (id) => store.databaseList.find((one) => one.id === id)?.name ?? id;
  const placeholder = nameDefault('Migration plan', store.planList);
  const stepOf = {
    kind: {
      title: t('What kind of migration plan?'),
      lead: t('A migration plan says what should happen between a source and a target database, and how: tables of its own, a table map each, and the actions it compiles to. It is one document kept in versions.'),
      isReady: Boolean(answer.kind), why: t('Choose what kind of plan.'),
      body: <ChoiceCards label={t('What kind of plan')} value={answer.kind} onChange={(kind) => answerSet({ kind })} columnCount={2}
        optionList={[
          { value: 'proposed', label: t('Of two databases, its maps proposed'), description: t('Tables of the source each mapped to the table of the same name in the target, their columns proposed from the names and types: a person decides the rest.'), icon: <AutoFixHighOutlined /> },
          { value: 'empty', label: t('An empty plan'), description: t('Its two databases alone: table maps added one by one, or tables written in the plan before the target has them.'), icon: <NoteAddOutlined /> },
        ]} />,
    },
    database: {
      title: t('Between which databases?'),
      lead: t('Source and target are what the plan says of its databases: the same one may be both. Each is a parameter of the plan, bound again to another database at any time.'),
      isReady: Boolean(answer.source && answer.target), why: t('Choose both databases.'),
      body: (
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
          <SelectField label={t('Source')} value={answer.source} onChange={(source) => answerSet({ source, tableList: [] })} optionList={databaseOptionList()} emptyLabel={t('choose one')} sx={{ flex: 1 }} />
          <EastOutlined sx={{ color: 'text.secondary' }} />
          <SelectField label={t('Target')} value={answer.target} onChange={(target) => answerSet({ target })} optionList={databaseOptionList(store.folderOf(store.databaseList.find((one) => one.id === answer.source)))} emptyLabel={t('choose one')} sx={{ flex: 1 }} />
        </Stack>
      ),
    },
    which: {
      title: t('Which tables of the source?'),
      lead: t('A table map is made for each: the table copied into the plan as its database was read, its target the table of the same name in the target when there is one.'),
      isReady: answer.which === 'found' ? found.length > 0 : answer.tableList.length > 0,
      why: sourceTableList.length ? t('Choose at least one table.') : t('Nothing of the source is read: scan its tables first.'),
      body: (
        <Stack spacing={1.5} sx={{ minHeight: 0 }}>
          <ChoiceCards label={t('Which tables')} value={answer.which} onChange={(which) => answerSet({ which })} columnCount={2}
            optionList={[
              { value: 'found', label: t('Those found by name in the target'), description: t('{count} custom tables of the source the target has by name (else every custom table).', { count: found.length }), icon: <PlaylistAddCheckOutlined /> },
              { value: 'chosen', label: t('Chosen one by one'), description: t('Tick the tables of the source, whatever the target has.'), icon: <TableChartOutlined /> },
            ]} />
          {answer.which === 'chosen' && (
            <NameTickList itemList={sourceTableList.map((one) => ({ id: one.logical, name: one.name || one.logical, sub: one.logical }))} valueList={answer.tableList}
              onChange={(next) => answerSet({ tableList: next })} empty={t('Nothing of the source is read: scan its tables first.')} />
          )}
        </Stack>
      ),
    },
    review: {
      title: t('Make this plan?'),
      lead: isEmpty ? t('Made with its two databases alone: version 1. Add table maps from its page.') : t('Made with {count} table maps proposed from the names: version 1. What a person decides is saved as the versions after it.', { count: tableList.length }),
      isReady: true,
      body: (
        <Stack spacing={1.5}>
          <NameField autoFocus={false} value={answer.name} onChange={(name) => answerSet({ name })} placeholder={placeholder} />
          <KeyValue item={[['Source', nameOf(answer.source)], ['Target', nameOf(answer.target)], ['Table maps', isEmpty ? t('none yet') : tableList.join(', ')]]} />
        </Stack>
      ),
    },
  };
  const stepIdList = isEmpty ? ['kind', 'database', 'review'] : ['kind', 'database', 'which', 'review'];
  const stepLabel = { kind: 'What', database: 'Databases', which: 'Tables', review: 'Review' };
  const run = () => act('mig-plan-create', () => store.call('mig-plan/create', { source: answer.source, target: answer.target, name: answer.name.trim() || placeholder, tableList }),
    { go: (out) => `/mig-plan/${out.id}`, success: 'Made: version 1.' });
  return <StepDialog title={t('New migration plan')} stepList={stepIdList.map((one) => ({ id: one, label: t(stepLabel[one]), ...stepOf[one] }))} busyKey="mig-plan-create" finishLabel={t('Make the plan')} onFinish={run} onClose={onClose} />;
});

// ---------- table maps added: tables of the source, their targets found by name, their columns proposed

const MigPlanMapAdd = observer(function MigPlanMapAdd({ id, onClose }) {
  const [offered, setOffered] = useState(null);
  const [valueList, setValueList] = useState([]);
  const [isProposed, setIsProposed] = useState(true);
  useEffect(() => { store.call('mig-plan/table/list', { id, param: 'source' }).then(setOffered).catch((error) => setOffered({ error: error.message, tableList: [] })); }, [id]);
  const tableList = (offered?.tableList ?? []).filter((one) => !one.isSource);
  return (
    <FormDialog title={t('Add table maps')} width="md" busyKey="mig-plan-map-add" actionLabel={t('Add {count} table maps', { count: valueList.length })} isDisabled={!valueList.length} actionWhy={t('Tick at least one table.')} onClose={onClose}
      lead={t('A table map for each table of the source ticked: the table copied into the plan as its database was read, its target the table of the same name in the target when there is one. The tables offered are those of concern of the source.')}
      onAction={() => act('mig-plan-map-add', () => store.call('mig-plan/map/add', { id, add: { tableList: valueList, isProposed } }), { success: (out) => t('{count} table maps added.', { count: out.addedList.length }) })}>
      {offered?.error && <Alert severity="warning">{offered.error}</Alert>}
      {!offered ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography> : (
        <NameTickList itemList={tableList.map((one) => ({ id: one.logical, name: one.name || one.logical, sub: one.logical, note: one.isPlan ? t('a table of the plan') : '' }))}
          valueList={valueList} onChange={setValueList} empty={t('Every table of concern of the source has its table map already.')} />
      )}
      <FormControlLabel control={<Switch size="small" checked={isProposed} onChange={(event) => setIsProposed(event.target.checked)} />} label={t('Propose their columns from the names')} />
    </FormDialog>
  );
});

// ---------- option pairs, the editor of an option set mapping

// onPropose: what proposing the pairs does (by default paired here, by value then label)
// lead, emptyLabel: what an option without a pair means where the map is used (a migration leaves it out;
// a check says its own)
export function OptionPairEditor({ sourceChoice, targetChoice, value, onChange, onPropose, proposeBusyKey, lead, emptyLabel }) {
  if (!sourceChoice) return <Alert severity="warning">{t('The source has no option set of the plan for this: choose one first.')}</Alert>;
  const targetOf = (source) => value.find((one) => one.source === source);
  const set = (source, target) => onChange([...(sourceChoice.optionList ?? []).map((option) => (option.value === source ? { source, target } : targetOf(option.value) ?? { source: option.value, target: null }))]);
  const targetList = targetChoice?.optionList ?? [];
  return (
    <Stack spacing={0.75}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{lead ?? t('{count} options of the source; an option written empty is not carried over.', { count: sourceChoice.optionList?.length ?? 0 })}</Typography>
        <ActionButton size="small" icon={<AutoFixHighOutlined />} busyKey={proposeBusyKey} disabled={!targetChoice} disabledWhy={t('Choose the option set of the target first.')} onClick={() => (onPropose ? onPropose() : onChange(optionPairPropose(sourceChoice, targetChoice)))}>{t('Pair by value, then label')}</ActionButton>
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
                optionList={[{ value: 'empty', label: emptyLabel ?? t('— written empty') }, ...targetList.map((one) => ({ value: String(one.value), label: `${one.value} · ${one.label}` }))]} sx={{ width: 240, flex: 'none' }} />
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
function ColumnEditor({ view, map, row, onSaved, onClose }) {
  const [entry, setEntry] = useState(() => ({ ...row.entry, process: row.entry.process ?? 'undecided' }));
  const [problemList, setProblemList] = useState([]);
  const source = map.source ?? map.key;
  const targetTable = map.target ? frozenTableOf(view, 'target', map.target) : null;
  const targetColumn = (targetTable?.columnList ?? []).find((one) => one.logical === entry.target) ?? null;
  const sourceChoice = row.sourceColumn?.choice ? frozenChoiceOf(view, 'source', row.sourceColumn.choice) : null;
  const targetChoice = targetColumn?.choice ? frozenChoiceOf(view, 'target', targetColumn.choice) : null;
  const isConstOnly = !row.entry.source;
  const processList = isConstOnly ? ['const'] : PROCESS_LIST;
  const isTargeted = ['copy', 'choice', 'const'].includes(entry.process);
  const isLookup = ['Lookup', 'Customer', 'Owner'].includes(targetColumn?.type);
  const mapMatching = (view.choiceMapList ?? []).filter((one) => !sourceChoice || one.source?.choice === sourceChoice.name);
  const choiceMode = entry.choiceMapInline ? 'inline' : 'plan';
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
    if (entry.process === 'choice' && choiceMode === 'plan' && entry.choiceMap) out.choiceMap = entry.choiceMap;
    if (entry.process === 'choice' && choiceMode === 'inline') out.choiceMapInline = entry.choiceMapInline;
    if (entry.process === 'const') out.value = entry.value ?? null;
    if (entry.process === 'skip' && entry.reason) out.reason = entry.reason;
    if (isLookup && entry.onMissing) out.onMissing = entry.onMissing;
    if (entry.note) out.note = entry.note;
    return out;
  };
  const save = () => store.run('mig-plan-column', async () => {
    const answer = await store.call('mig-plan/map/column/set', { id: view.id, map: map.key, entry: entryClean(), ...(row.index !== null && row.index !== undefined ? { index: row.index } : {}) });
    const label = entry.source || entry.target;
    const own = answer.problemList.filter((one) => one.where.endsWith(` · ${label}`));
    onSaved?.(answer);
    if (own.length) setProblemList(own);
    else onClose();
  });
  const title = isConstOnly ? t('A target column fed by no source column') : `${row.sourceColumn?.name || entry.source}`;
  return (
    <FormDialog title={title} width="md" busyKey="mig-plan-column" actionLabel={t('Save')} onAction={save} onClose={onClose}
      isDisabled={isTargeted && !entry.target}
      lead={isConstOnly ? t('{table}: a column of the target given a value of its own.', { table: map.target }) : `${source} · ${row.sourceColumn ? columnInfo(row.sourceColumn) : entry.source}`}
      >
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
        : <Alert severity="warning">{t('The table map has no target table yet: choose it in its settings first.')}</Alert>)}
      {targetColumn && <Typography variant="caption" color="text.secondary">{t('Target')}: {columnInfo(targetColumn)}</Typography>}
      {entry.process === 'copy' && (
        <Box>
          <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Steps, in order')}</Typography>
          <EtlStepEditor value={entry.stepList ?? []} onChange={(stepList) => setEntry({ ...entry, stepList })} typeClass={typeClassOf(row.sourceColumn?.type)} />
        </Box>
      )}
      {/* the column as a pipeline: where its value comes from, what it goes through, where it goes (or the Abandon card) */}
      {['copy', 'skip'].includes(entry.process) && (
        <EtlPipelineDiagram source={{ title: row.sourceColumn?.name || entry.source, text: `${entry.source} · ${t(typeLabelOf(row.sourceColumn?.type))}` }}
          target={targetColumn ? { title: targetColumn.name || targetColumn.logical, text: `${targetColumn.logical} · ${t(typeLabelOf(targetColumn.type))}` } : null}
          stepList={entry.process === 'copy' ? entry.stepList ?? [] : []} isAbandoned={entry.process === 'skip'} abandonLabel="Not migrated" />
      )}
      {entry.process === 'choice' && (
        <Stack spacing={1}>
          <RadioGroup row value={choiceMode} onChange={(event) => setEntry(event.target.value === 'inline'
            ? { ...entry, choiceMap: undefined, choiceMapInline: entry.choiceMapInline ?? { optionList: optionPairPropose(sourceChoice, targetChoice), onMissing: 'fail' } }
            : { ...entry, choiceMapInline: undefined, choiceMap: entry.choiceMap ?? mapMatching[0]?.key })}>
            <FormControlLabel value="plan" control={<Radio size="small" />} label={t('A mapping of the plan')} />
            <FormControlLabel value="inline" control={<Radio size="small" />} label={t('Its own mapping')} />
          </RadioGroup>
          {choiceMode === 'plan' && (
            <SelectField label={t('Option set mapping')} value={entry.choiceMap ?? ''} onChange={(choiceMap) => setEntry({ ...entry, choiceMap })} emptyLabel={t('choose one')}
              optionList={(view.choiceMapList ?? []).map((one) => ({ value: one.key, label: `${one.name || one.key} (${one.source?.choice} → ${one.target?.choice})${mapMatching.includes(one) ? '' : ` · ${t('another option set')}`}` }))} />
          )}
          {choiceMode === 'inline' && (
            <>
              <OptionPairEditor sourceChoice={sourceChoice} targetChoice={targetChoice} value={entry.choiceMapInline?.optionList ?? []}
                onChange={(optionList) => setEntry({ ...entry, choiceMapInline: { ...entry.choiceMapInline, optionList } })} />
              <SelectField label={t('A value the mapping lacks')} value={entry.choiceMapInline?.onMissing ?? 'fail'} onChange={(onMissing) => setEntry({ ...entry, choiceMapInline: { ...entry.choiceMapInline, onMissing } })}
                optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(ON_MISSING_LABEL[one]) }))} />
            </>
          )}
        </Stack>
      )}
      {entry.process === 'const' && (targetColumn?.type === 'Boolean'
        ? <SelectField label={t('Value')} value={String(entry.value ?? '')} onChange={(value) => setEntry({ ...entry, value: value === 'true' })} optionList={[{ value: 'true', label: t('yes') }, { value: 'false', label: t('no') }]} />
        : <TextField label={t('Value')} type={NUMBER_TYPE_SET.has(targetColumn?.type) ? 'number' : 'text'} value={entry.value ?? ''} onChange={(event) => setEntry({ ...entry, value: constValueOf(event.target.value, targetColumn?.type) })} />)}
      {entry.process === 'skip' && <TextField label={t('Why it is not migrated')} value={entry.reason ?? ''} onChange={(event) => setEntry({ ...entry, reason: event.target.value })} multiline minRows={2} />}
      {entry.process === 'undecided' && <Typography variant="body2" color="text.secondary">{t('Undecided: the column is not migrated, with a warning, until a process is chosen.')}</Typography>}
      {isLookup && isTargeted && (
        <SelectField label={t('A record it refers to and is not found')} value={entry.onMissing ?? 'fail'} onChange={(onMissing) => setEntry({ ...entry, onMissing })}
          optionList={['fail', 'null'].map((one) => ({ value: one, label: t(ON_MISSING_LABEL[one]) }))} />
      )}
      <TextField label={t('Note')} value={entry.note ?? ''} onChange={(event) => setEntry({ ...entry, note: event.target.value })} />
    </FormDialog>
  );
}

// ---------- a table map: its settings and its columns

// a column of a row, in words: the steps, the map, the value, the reason
function entryDetail(view, entry) {
  if (entry.process === 'copy') return (entry.stepList ?? []).map(stepText).join(' → ');
  if (entry.process === 'choice') {
    if (entry.choiceMapInline) return t('its own map: {count} options', { count: entry.choiceMapInline.optionList?.length ?? 0 });
    return (view.choiceMapList ?? []).find((one) => one.key === entry.choiceMap)?.name ?? entry.choiceMap ?? '';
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

function TableSettings({ view, map, targetTableList, onSaved }) {
  // view: the view of the plan (migPlanMapView); a target chosen is the table of that name in the target: of the plan, else taken from the target as read
  const [form, setForm] = useState(() => ({ target: map.target ?? '', isSkipped: Boolean(map.isSkipped), reason: map.reason ?? '', match: map.match ?? 'guid',
    write: map.write ?? WRITE_BY_MATCH[map.match ?? 'guid'][0], matchColumnList: map.matchColumnList ?? [], note: map.note ?? '' }));
  const [isRemoving, setIsRemoving] = useState(false);
  const source = map.source ?? map.key;
  const sourceTable = frozenTableOf(view, 'source', source);
  const targetTable = form.target ? frozenTableOf(view, 'target', form.target) : null;
  const isDirty = JSON.stringify(form) !== JSON.stringify({ target: map.target ?? '', isSkipped: Boolean(map.isSkipped), reason: map.reason ?? '', match: map.match ?? 'guid',
    write: map.write ?? WRITE_BY_MATCH[map.match ?? 'guid'][0], matchColumnList: map.matchColumnList ?? [], note: map.note ?? '' });
  const save = () => store.run('mig-plan-map-set', async () => {
    const targetTable = targetTableList.find((one) => one.logical === form.target);
    const target = !form.target ? null : form.target === map.target ? map.targetRef : targetTable?.tableId ? { table: targetTable.tableId } : { param: 'target', table: form.target };
    const data = { target, isSkipped: form.isSkipped || false, reason: form.isSkipped ? form.reason : undefined, match: form.match, write: form.write,
      matchColumnList: form.match === 'key' ? form.matchColumnList : [], note: form.note, columnList: map.columnList ?? [] };
    const answer = await store.call('mig-plan/map/set', { id: view.id, map: map.key, data: JSON.parse(JSON.stringify(data)) });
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
                optionList={targetTableList.map((one) => ({ value: one.logical, label: `${one.name || one.logical} (${one.logical})${one.isPlan ? '' : ` · ${t('copied from the target as read')}`}` }))} />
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
          ? <ActionButton color="error" variant="outlined" busyKey="mig-plan-map-remove" onClick={() => act('mig-plan-map-remove', () => store.call('mig-plan/map/remove', { id: view.id, map: map.key }), { success: 'Removed.' })}>{t('Remove the table map')}</ActionButton>
          : <Button color="error" startIcon={<DeleteOutline />} onClick={() => setIsRemoving(true)}>{t('Remove…')}</Button>}
        <ActionButton variant="contained" busyKey="mig-plan-map-set" disabled={!isDirty} disabledWhy={t('Nothing changed yet.')} onClick={save}>{t('Save the settings')}</ActionButton>
      </Stack>
    </Stack>
  );
}

// a table map of the plan (mig-plan-map { id, map }): its settings (its target, how a record is found, what
// is written), the problems met, every column of its source table with how it is processed
const MigPlanMap = observer(function MigPlanMap({ id, map: mapId, onClose }) {
  const { view, reload } = useMigPlan(id);
  const [editing, setEditing] = useState(null);
  const [offered, setOffered] = useState(null);
  useEffect(() => { store.call('mig-plan/table/list', { id, param: 'target' }).then(setOffered).catch(() => setOffered({ tableList: [] })); }, [id, store.refreshCount]);
  const map = view?.tableMapList?.find((one) => one.key === mapId);
  const source = map?.source ?? mapId;
  const sourceTable = view && map ? frozenTableOf(view, 'source', source) : null;
  const targetTableList = offered?.tableList ?? view?.frozen?.target?.tableList ?? [];
  const rowList = useMemo(() => (view && map ? tableMapRowList(view, map) : []), [view, map]);
  const problemList = map?.problemList ?? [];
  const saved = () => { reload(); store.refresh(); };
  const title = `${sourceTable?.name || source} → ${map?.isSkipped ? t('not migrated') : map?.target ? frozenTableOf(view, 'target', map.target)?.name || map.target : t('not decided')}`;
  return (
    <DetailDialog title={view ? title : t('Reading…')} width="lg" onClose={onClose}
      headerActions={map && !map.isSkipped && map.target && <Button startIcon={<AddOutlined />} onClick={() => setEditing({ index: null, entry: { process: 'const', target: '' }, sourceColumn: null })}>{t('A constant column')}</Button>}>
      {view?.error && <Alert severity="error">{view.error}</Alert>}
      {view && !map && !view.error && <Alert severity="warning">{t('The plan has no table map {map} any more.', { map: mapId })}</Alert>}
      {map?.isLeftOut && <Alert severity="warning">{t('Left out: {why}', { why: map.leftOutWhy })}</Alert>}
      {view && map && (
        <>
          <TableSettings key={JSON.stringify(map)} view={view} map={map} targetTableList={targetTableList} onSaved={saved} />
          {problemList.length > 0 && (
            <Box sx={{ flex: 'none', maxHeight: 120, overflowY: 'auto' }}>
              {problemList.map((one, index) => <Alert key={index} severity={one.level === 'error' ? 'error' : one.level === 'warning' ? 'warning' : 'info'} sx={{ py: 0, mb: 0.5, '& .MuiAlert-message': { fontSize: 12.5 } }}>{one.where.includes(' · ') ? `${one.where.split(' · ').slice(1).join(' · ')}: ${one.message}` : one.message}</Alert>)}
            </Box>
          )}
          <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
            <DataTable rowList={rowList} rowKey={(row) => `${row.index}:${row.entry.source ?? ''}:${row.entry.target ?? ''}`} onRowClick={setEditing} empty="No column."
              columnList={[
                { key: 'source', title: 'Column of the source', render: (row) => (row.entry.source ? <TwoLine main={row.sourceColumn?.name || row.entry.source} sub={`${row.entry.source} · ${t(typeLabelOf(row.sourceColumn?.type))}`} /> : <Typography variant="body2" color="text.secondary">{t('none: a constant')}</Typography>) },
                { key: 'process', title: 'Processing', isNoWrap: true, render: (row) => <ProcessChip process={row.entry.process} /> },
                { key: 'target', title: 'Column of the target', render: (row) => (['copy', 'choice', 'const'].includes(row.entry.process) && row.entry.target ? <TwoLine main={row.targetColumn?.name || row.entry.target} sub={`${row.entry.target} · ${t(typeLabelOf(row.targetColumn?.type))}`} /> : '') },
                { key: 'detail', title: 'Detail', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{entryDetail(view, row.entry)}</Typography> },
              ]} />
          </Box>
        </>
      )}
      {editing && view && map && <ColumnEditor view={view} map={map} row={editing} onSaved={saved} onClose={() => setEditing(null)} />}
    </DetailDialog>
  );
});

// ---------- an option set mapping

// an option set mapping of the plan (mig-plan-choice { id, mapKey? }): an option set of the source written as
// one of the target, value to value
const MigPlanChoice = observer(function MigPlanChoice({ id, mapKey = '', onClose }) {
  const { view } = useMigPlan(id);
  const [form, setForm] = useState(null);
  const [isRemoving, setIsRemoving] = useState(false);
  const existing = view?.choiceMapList?.find((one) => one.key === mapKey);
  useEffect(() => {
    if (!view || form) return;
    setForm(existing ? { name: existing.name ?? '', source: existing.source?.choice ?? '', target: existing.target?.choice ?? '', optionList: existing.optionList ?? [], onMissing: existing.onMissing ?? 'fail' }
      : { name: '', source: '', target: '', optionList: [], onMissing: 'fail' });
  }, [view, form, existing]);
  if (!view || !form) return null;
  const sourceChoice = frozenChoiceOf(view, 'source', form.source);
  const targetChoice = frozenChoiceOf(view, 'target', form.target);
  const usedCount = (view.tableMapList ?? []).reduce((sum, one) => sum + (one.columnList ?? []).filter((entry) => entry.choiceMap === mapKey && mapKey).length, 0);
  const problemList = existing ? problemListOfChoice(view.problemList, existing.name || existing.key) : [];
  const choiceOptionList = (side) => (view.frozen?.[side]?.choiceList ?? []).map((one) => ({ value: one.name, label: `${one.displayName || one.name} (${one.name})${one.isGlobal === false ? ` · ${t('local')}` : ''}` }));
  const propose = () => store.run('mig-plan-choice-propose', async () => {
    const proposed = await store.call('mig-plan/choice/propose', { id, source: form.source, target: form.target });
    setForm({ ...form, name: form.name || proposed.name, optionList: proposed.optionList });
  });
  return (
    <FormDialog title={existing ? t('Option set mapping {name}', { name: existing.name || existing.key }) : t('New option set mapping')} width="md" busyKey="mig-plan-choice" actionLabel={t('Save')}
      isDisabled={!form.source || !form.target} onClose={onClose}
      lead={t('Each option of an option set of the source written as one of an option set of the target. A global option set is mapped once here, and every column using it names the mapping. The two option sets are copied into the plan.')}
      onAction={() => act('mig-plan-choice', () => store.call('mig-plan/choice/set', { id, key: mapKey, data: { name: form.name || form.source, source: { choice: form.source }, target: { choice: form.target }, optionList: form.optionList, onMissing: form.onMissing } }), { success: 'Saved.' })}>
      {problemList.map((one, index) => <Alert key={index} severity={one.level === 'error' ? 'error' : 'warning'} sx={{ py: 0 }}>{one.message}</Alert>)}
      <TextField label={t('Name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder={form.source || t('Name')} slotProps={{ inputLabel: { shrink: true } }} />
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
        <SelectField label={t('Option set of the source')} value={form.source} onChange={(source) => setForm({ ...form, source, optionList: [] })} emptyLabel={t('choose one')} optionList={choiceOptionList('source')} sx={{ flex: 1 }} />
        <EastOutlined sx={{ color: 'text.secondary' }} />
        <SelectField label={t('Option set of the target')} value={form.target} onChange={(target) => setForm({ ...form, target })} emptyLabel={t('choose one')} optionList={choiceOptionList('target')} sx={{ flex: 1 }} />
      </Stack>
      {form.source && <OptionPairEditor sourceChoice={sourceChoice} targetChoice={targetChoice} value={form.optionList} onChange={(optionList) => setForm({ ...form, optionList })}
        onPropose={propose} proposeBusyKey="mig-plan-choice-propose" />}
      <SelectField label={t('A value the mapping lacks')} value={form.onMissing} onChange={(onMissing) => setForm({ ...form, onMissing })} optionList={ON_MISSING_LIST.map((one) => ({ value: one, label: t(ON_MISSING_LABEL[one]) }))} />
      {existing && (
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{t('Used by {count} columns.', { count: usedCount })}</Typography>
          {isRemoving
            ? <ActionButton color="error" variant="outlined" busyKey="mig-plan-choice-remove" disabled={usedCount > 0} disabledWhy={t('A column of a table map uses it.')} onClick={() => act('mig-plan-choice-remove', () => store.call('mig-plan/choice/remove', { id, key: mapKey }), { success: 'Removed.' })}>{t('Remove the mapping')}</ActionButton>
            : <ActionButton color="error" icon={<DeleteOutline />} disabled={usedCount > 0} disabledWhy={t('A column of a table map uses it.')} onClick={() => setIsRemoving(true)}>{t('Remove…')}</ActionButton>}
        </Stack>
      )}
    </FormDialog>
  );
});


// ---------- a side bound to another database, its scopes of concern

const MigPlanParam = observer(function MigPlanParam({ id, param, onClose }) {
  const side = param?.id ?? 'source';
  const [form, setForm] = useState(() => ({ side, database: param?.database ?? '', tableScope: param?.tableScope ?? null, choiceScope: param?.choiceScope ?? null }));
  const [byHolder, setByHolder] = useState({});
  useEffect(() => {
    for (const holder of [id, form.database].filter(Boolean)) {
      if (byHolder[holder]) continue;
      store.call('scope/list', { holder }).then((out) => setByHolder((old) => ({ ...old, [holder]: out }))).catch(() => setByHolder((old) => ({ ...old, [holder]: { scopeList: [] } })));
    }
  }, [id, form.database]); // eslint-disable-line react-hooks/exhaustive-deps
  const holderList = [
    ...(form.database && byHolder[form.database] ? [{ holder: form.database, label: byHolder[form.database].holder?.name ?? t('the database'), scopeList: byHolder[form.database].scopeList }] : []),
    ...(byHolder[id] ? [{ holder: id, label: t('this plan'), scopeList: byHolder[id].scopeList }] : []),
  ];
  const folder = store.folderOf(store.planList.find((one) => one.id === id));
  return (
    <FormDialog title={t('The {side} of the plan', { side: t(form.side) })} actionLabel={t('Save')} busyKey="mig-plan-param" onClose={onClose}
      lead={t('A parameter of the plan: the database it is bound to, changed to another at any time (the tables of the plan stay its own, held against the database bound now), and which of its tables and option sets are of concern.')}
      onAction={() => act('mig-plan-param', () => store.call('mig-plan/param/set', { id, param: { id: form.side, database: form.database || null, ...(form.tableScope ? { tableScope: form.tableScope } : {}), ...(form.choiceScope ? { choiceScope: form.choiceScope } : {}) } }), { success: 'Saved.' })}>
      <ToggleButtonGroup exclusive size="small" value={form.side} onChange={(event, next) => next && setForm({ ...form, side: next })}>
        <ToggleButton value="source" sx={{ textTransform: 'none', px: 1.5 }}>{t('Source')}</ToggleButton>
        <ToggleButton value="target" sx={{ textTransform: 'none', px: 1.5 }}>{t('Target')}</ToggleButton>
      </ToggleButtonGroup>
      <SelectField label={t('Database')} value={form.database ?? ''} onChange={(database) => setForm({ ...form, database, tableScope: form.tableScope?.holder === id ? form.tableScope : null, choiceScope: form.choiceScope?.holder === id ? form.choiceScope : null })}
        optionList={databaseOptionList(folder)} emptyLabel={t('none')} />
      <ScopeRefField label={t('Tables of concern')} type="table" value={form.tableScope} onChange={(tableScope) => setForm({ ...form, tableScope })} holderList={holderList} emptyLabel={t('every table read')} disabled={!form.database}
        helperText={t('A scope of the database, or of this plan: what a form offers, and what a plan made without a list maps.')} />
      <ScopeRefField label={t('Option sets of concern')} type="choice" value={form.choiceScope} onChange={(choiceScope) => setForm({ ...form, choiceScope })} holderList={holderList} emptyLabel={t('every option set read')} isDerivedOffered disabled={!form.database} />
    </FormDialog>
  );
});

// ---------- its options and its steps by hand

const POWER_OF_TWO = [1, 2, 4, 8, 16, 32, 64, 128, 256];

const MigPlanOption = observer(function MigPlanOption({ id, onClose }) {
  const { plan } = useMigPlan(id);
  const [form, setForm] = useState(null);
  const [manualList, setManualList] = useState(null);
  useEffect(() => {
    if (!plan || plan.error || form) return;
    const option = plan.option ?? {};
    setForm({ rangeCount: option.rangeCount, pageSize: option.pageSize, maxConcurrency: option.maxConcurrency, retryMax: option.retryMax, stateSeparate: option.stateSeparate !== false,
      failRate: Math.round((option.abnormal?.failRate ?? 0.05) * 100), conflictRate: Math.round((option.abnormal?.conflictRate ?? 0.5) * 100), minCount: option.abnormal?.minCount ?? 50 });
    setManualList((plan.manualList ?? []).map((one) => ({ ...one })));
  }, [plan, form]);
  if (!form || !manualList) return null;
  const field = (key, label, helperText) => (
    <NumberField key={key} label={t(label)} value={form[key] ?? ''} min={0} max={key.endsWith('Rate') ? 100 : undefined} onChange={(value) => setForm({ ...form, [key]: value })} helperText={helperText ? t(helperText) : undefined} />
  );
  const set = (index, patch) => setManualList(manualList.map((one, at) => (at === index ? { ...one, ...patch } : one)));
  const idOf = (label, index) => (label.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 32) || `step-${index + 1}`);
  const option = { rangeCount: Number(form.rangeCount), pageSize: Number(form.pageSize), maxConcurrency: Number(form.maxConcurrency), retryMax: Number(form.retryMax), stateSeparate: Boolean(form.stateSeparate),
    abnormal: { failRate: Number(form.failRate) / 100, conflictRate: Number(form.conflictRate) / 100, minCount: Number(form.minCount) } };
  const missingLabel = manualList.some((one) => !one.label?.trim());
  return (
    <FormDialog title={t('Options and steps by hand')} width="md" busyKey="mig-plan-option" actionLabel={t('Save')} isDisabled={missingLabel} actionWhy={t('Say what each step done by hand is.')} onClose={onClose}
      lead={t('How the plan runs: each table cut into ranges of ids, a batch action each, records read and written a page at a time; when an execution pauses; and the steps a person does, before or after the migration, the actions after a step waiting until it is said done. The actions are computed again at once.')}
      onAction={() => act('mig-plan-option', () => store.call('mig-plan/update', { id, patch: { option, manualList: manualList.map((one, index) => ({ id: one.id || idOf(one.label, index), label: one.label.trim(), text: one.text || '', place: one.place || 'before' })) } }), { success: 'Saved.' })}>
      <Stack direction="row" spacing={1.5}>
        <SelectField label={t('Ranges per table')} value={POWER_OF_TWO.includes(Number(form.rangeCount)) ? Number(form.rangeCount) : 16} onChange={(value) => setForm({ ...form, rangeCount: value })}
          optionList={POWER_OF_TWO.map((one) => ({ value: one, label: String(one) }))} helperText={t('a batch action each')} sx={{ flex: 1 }} />
        {field('pageSize', 'Records per page', 'read and written at once')}
      </Stack>
      <Stack direction="row" spacing={1.5}>
        {field('maxConcurrency', 'Actions at once', 'when no pool is bound')}
        {field('retryMax', 'Attempts of an action', 'failing as a whole')}
      </Stack>
      <Typography variant="body2" color="text.secondary">{t('An action stops and the execution pauses when, among its records, more than these fail or are in conflict:')}</Typography>
      <Stack direction="row" spacing={1.5}>
        {field('failRate', 'Failed, in %')}
        {field('conflictRate', 'In conflict, in %')}
        {field('minCount', 'Counted from (records)')}
      </Stack>
      <FormControlLabel control={<Switch size="small" checked={form.stateSeparate} onChange={(event) => setForm({ ...form, stateSeparate: event.target.checked })} />} label={t('Status written after the records, by a fix-up')} />
      <Typography variant="subtitle2">{t('Steps by hand')}</Typography>
      {manualList.length === 0 && <Empty>{t('No step done by hand: everything is done by the tool.')}</Empty>}
      {manualList.map((one, index) => (
        <Card key={index} variant="outlined"><CardContent sx={{ pb: '16px !important' }}>
          <Stack spacing={1.25}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
              <TextField label={t('What is done')} value={one.label} onChange={(event) => set(index, { label: event.target.value })} sx={{ flex: 1 }} />
              <SelectField label={t('When it is done')} value={one.place || 'before'} onChange={(place) => set(index, { place })} optionList={[{ value: 'before', label: t('before the migration') }, { value: 'after', label: t('after the migration') }]} sx={{ width: 220 }} />
              <IconButton aria-label={t('Remove')} onClick={() => setManualList(manualList.filter((_, at) => at !== index))} sx={{ mt: 0.75 }}><DeleteOutline fontSize="small" /></IconButton>
            </Stack>
            <TextField label={t('What the person reads')} value={one.text || ''} onChange={(event) => set(index, { text: event.target.value })} multiline minRows={1} />
          </Stack>
        </CardContent></Card>
      ))}
      <ActionButton icon={<AddOutlined />} sx={{ alignSelf: 'flex-start' }} onClick={() => setManualList([...manualList, { label: '', text: '', place: 'before' }])}>{t('Add a step')}</ActionButton>
    </FormDialog>
  );
});

// ---------- removing a plan

function MigPlanRemove({ id, name, execCount, onClose }) {
  return (
    <FormDialog title={t('Remove the migration plan {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="mig-plan-remove" onClose={onClose}
      lead={execCount ? t('The plan leaves the workspace with its tables, its maps and its scopes; the {count} executions made from it keep the plan each froze.', { count: execCount }) : t('The plan leaves the workspace with its tables, its maps and its scopes; its files stay, marked deleted.')}
      onAction={() => act('mig-plan-remove', () => store.call('mig-plan/remove', { id }), { go: '/mig-plan' })} />
  );
}

// ---------- a plan read whole, read only

// the two ways a plan read whole is shown (uiState mig-plan-read.mode)
const READ_MODE_LIST = [
  { value: 'document', label: 'Document', icon: ArticleOutlined, tip: 'The plan as a document: its databases, its table maps one after another, its mappings, its steps by hand' },
  { value: 'scenes', label: 'Scenes', icon: HubOutlined, tip: 'The plan as its canvas, read only' },
];

// the plan as a document: what it is made of, one part after another
export function MigPlanDocument({ plan, frozen }) {
  const sideName = (side) => (plan.paramList ?? []).find((one) => one.id === side)?.name || t('nothing');
  return (
    <Stack spacing={2} sx={{ maxWidth: 980, mx: 'auto', px: 3 }}>
      <Typography variant="h5">{plan.name}</Typography>
      {plan.description && <Typography variant="body2" color="text.secondary">{plan.description}</Typography>}
      <KeyValue item={[
        ['Source', sideName('source')], ['Target', sideName('target')],
        ...(frozen ? [['Made from', planFromText(frozen.from, t)], ['Frozen', timeShort(frozen.time)]] : [['Version', versionText(plan.version, t)]]),
        ['Actions', t('{count} actions in {groups} groups', { count: plan.compiled?.actionList?.length ?? 0, groups: plan.compiled?.groupList?.length ?? 0 })],
      ]} />
      <Typography variant="subtitle1">{t('Table maps')}</Typography>
      <DataTable rowList={plan.tableMapList ?? []} rowKey={(row) => row.id} empty="No table map."
        columnList={[
          { key: 'source', title: 'Table of the source', render: (row) => <TwoLine main={row.tableBySide?.source?.name || row.tableBySide?.source?.logical} sub={row.tableBySide?.source?.logical} /> },
          { key: 'target', title: 'Table of the target', render: (row) => (row.isSkipped ? t('Not migrated') : row.tableBySide?.target ? <TwoLine main={row.tableBySide.target.name || row.tableBySide.target.logical} sub={row.tableBySide.target.logical} /> : t('not decided')) },
          { key: 'match', title: 'Found by', isNoWrap: true, render: (row) => (row.isSkipped ? '' : t(MATCH_LABEL[row.match ?? 'guid'])) },
          { key: 'count', title: 'Columns', render: (row) => <ProcessCountRow count={row.count} /> },
        ]} />
      {(plan.choiceMapList ?? []).length > 0 && (
        <>
          <Typography variant="subtitle1">{t('Option set mappings')}</Typography>
          <DataTable rowList={plan.choiceMapList} rowKey={(row) => row.key}
            columnList={[{ key: 'name', title: 'Mapping', isNoWrap: true }, { key: 'pair', title: 'Source → target', render: (row) => `${row.source?.choice} → ${row.target?.choice}` },
              { key: 'option', title: 'Options written', isNum: true, render: (row) => t('{mapped} of {count} written', { mapped: (row.optionList ?? []).filter((one) => one.target !== null && one.target !== undefined).length, count: (row.optionList ?? []).length }) }]} />
        </>
      )}
      {(plan.manualList ?? []).length > 0 && (
        <>
          <Typography variant="subtitle1">{t('Steps by hand')}</Typography>
          {plan.manualList.map((one) => <Typography key={one.id} variant="body2">{`${one.label} · ${t(one.place === 'after' ? 'after the migration' : 'before the migration')}`}</Typography>)}
        </>
      )}
      {frozen && (frozen.leftOutList ?? []).length > 0 && (
        <Alert severity="info">{t('Left out when it was frozen: {list}', { list: frozen.leftOutList.map((one) => `${one.name} (${one.why})`).join('; ') })}</Alert>
      )}
    </Stack>
  );
}

// how many columns of each process a map has: chips side by side
export function ProcessCountRow({ count }) {
  return (
    <Stack direction="row" spacing={0.5} sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
      {PROCESS_LIST.filter((process) => count?.[process]).map((process) => <ProcessChip key={process} process={process} count={count[process]} />)}
    </Stack>
  );
}

// A plan read whole, read only, in a large dialog: a version of a plan (planId, version), the plan an
// execution froze (execId: a resource of its own, which says where it came from and follows none of it),
// or that plan as the file of a report holds it (reportKey)
const MigPlanRead = observer(function MigPlanRead({ planId, version, execId, reportKey, onClose }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    setData(null);
    const load = execId ? store.call('mig-exec/frozen', { id: execId }).then((frozen) => ({ plan: frozen.view, frozen }))
      : reportKey ? store.call('mig-report/plan', { key: reportKey }).then((frozen) => ({ plan: frozen.view, frozen }))
        : store.call('mig-plan/get', { id: planId, version }).then((plan) => ({ plan }));
    load.then(setData).catch((error) => setData({ error: error.message }));
  }, [planId, version, execId, reportKey]);
  const mode = uiState.get('mig-plan-read.mode');
  const plan = data?.plan;
  const checkoutWhy = plan?.version?.isHead ? t('It is the version read already.') : '';
  const checkout = () => store.run(`mig-plan-checkout:${version}`, async () => {
    await store.call('mig-plan/version/checkout', { id: planId, version });
    store.dialogClose();
    await store.refresh();
  }, t('Version {number} checked out.', { number: plan?.version?.number ?? '' }));
  const title = data?.frozen ? t('{name}, as frozen', { name: plan?.name ?? '' }) : plan ? `${plan.name} · ${versionText(plan.version, t)}` : t('Reading…');
  return (
    <DetailDialog title={title} onClose={onClose} isLarge
      lead={data?.frozen ? t('The migration plan as the execution froze it, made from {what}: read only. It depends on nothing of the plan, which may have changed since.', { what: planFromText(data.frozen.from, t) })
        : plan ? t('A version of the plan as it was saved: read only.') : ''}
      headerActions={<>
        <PageModeSwitch value={mode} onChange={(next) => uiState.set('mig-plan-read.mode', next)} label="How the plan read is shown" modeList={READ_MODE_LIST} />
        {!execId && !reportKey && plan && (
          <ActionButton busyKey={`mig-plan-checkout:${version}`} disabled={Boolean(checkoutWhy)} disabledWhy={checkoutWhy} onClick={checkout}>Check out this version</ActionButton>
        )}
      </>}>
      {!data ? <Empty>{t('Reading…')}</Empty> : data.error ? <Empty>{data.error}</Empty> : mode === 'scenes' ? (
        <MigPlanCanvas plan={plan} />
      ) : (
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', bgcolor: 'action.hover', borderRadius: 1, py: 2 }}>
          <MigPlanDocument plan={plan} frozen={data.frozen} />
        </Box>
      )}
    </DetailDialog>
  );
});

// a column opened alone (mig-plan-column { id, map, index })
const MigPlanColumn = observer(function MigPlanColumn({ id, map: mapId, index, onClose }) {
  const { view } = useMigPlan(id);
  const map = view?.tableMapList?.find((one) => one.key === mapId);
  if (!view || view.error || !map) return null;
  const row = tableMapRowList(view, map).find((one) => one.index === index);
  return row ? <ColumnEditor view={view} map={map} row={row} onClose={() => { store.refresh(); onClose(); }} /> : null;
});

export const migPlanDialogs = {
  'mig-plan-create': MigPlanCreate, 'mig-plan-map-add': MigPlanMapAdd, 'mig-plan-map': MigPlanMap, 'mig-plan-column': MigPlanColumn, 'mig-plan-choice': MigPlanChoice,
  'mig-plan-param': MigPlanParam, 'mig-plan-option': MigPlanOption, 'mig-plan-remove': MigPlanRemove, 'mig-plan-read': MigPlanRead,
  // what it shares with the migration check plan, of its kind (view/plan-kind.js)
  ...planVersionDialogsOf('mig-plan'), ...planDependDialogsOf('mig-plan'), ...planTableDialogsOf('mig-plan'),
};
