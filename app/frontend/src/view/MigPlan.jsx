// Migration plans (doc/dmt_core_mig_plan.md): how a migration happens, as operator nodes and actions
// with dependencies, derived from a migration schema. The page of a plan is the scenes of its actions
// (graph/mig-plan-scenes.js: the groups by their dependencies, a heatmap per group of batches, an
// action opening on the chain of its operator nodes); beside them its tables, options, manual
// actions, problems and versions. Derived again, a plan is a new version; an execution runs the
// version it was made from.
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import AutoAwesomeOutlined from '@mui/icons-material/AutoAwesomeOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import { ActionButton, ActionMenu, DataTable, Empty, FormDialog, KeyValue, NameCell, Page, PartCard, ResourceLink, Section, SelectField, StatusChip, timeShort } from '../components/index.jsx';
import { CardColumns } from '../components/CardColumns.jsx';
import { NameField, nameDefault } from '../components/FormFields.jsx';
import { NumberField } from '../components/NumberField.jsx';
import { DiagramScenes, diagramRegistry } from '../diagram/DiagramHost.jsx';
import { migPlanScoped, planScenesBuild } from '../graph/mig-plan-scenes.js';
import { ScopeViewChip, useScopeSelect } from '../scope/ScopeViewChip.jsx';
import { SCOPE_VIEW_ENTRY, scopeViewRead, scopeViewWrite } from '../scope/scope-view.js';
import { uiState } from '../ui-state.js';
import { DiagramAttachedSection } from './Diagram.jsx';
import { act } from './dialog-act.js';
import { store } from '../store.js';
import { t } from '../i18n.js';

const LEVEL_STATUS = { error: 'failed', warning: 'warning', note: 'created' };

export function problemCountText(count) {
  return ['error', 'warning', 'note'].filter((level) => count?.[level]).map((level) => t(`{count} ${level === 'error' ? 'errors' : level === 'warning' ? 'warnings' : 'notes'}`, { count: count[level] })).join(' · ');
}

export const MigPlanList = observer(function MigPlanList() {
  const planList = store.listShown(store.planList);
  return (
    <Page kind="mig-plan" title={t('Migration plans')}
      lead={t('How a migration happens: operator nodes, what records go through, and actions, the units of work an execution runs, each depending on others. A plan is derived from a migration schema and decides everything an execution does.')}
      action={<ActionButton icon={<AutoAwesomeOutlined />} variant="contained" disabled={store.schemaList.length === 0} disabledWhy={t('There is no migration schema yet: make one first.')} onClick={() => store.dialogOpen('mig-plan-derive')}>{t('Derive a plan')}</ActionButton>}>
      <Section>
        <DataTable tableId="plan" rowList={planList} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/mig-plan/${row.id}`)}
          empty={store.schemaList.length === 0 ? 'No plan yet: make a migration schema first.' : 'No plan yet.'}
          columnList={[
            { key: 'name', title: 'Plan', render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'schema', title: 'Derived from', render: (row) => (row.schema?.key ? <ResourceLink path={`/mig-schema/${row.schema.key}`} /> : '') },
            { key: 'tableCount', title: 'Tables', isNum: true },
            { key: 'actionCount', title: 'Actions', isNum: true },
            { key: 'state', title: 'State', render: (row) => (
              <Stack direction="row" spacing={1} alignItems="center" useFlexGap flexWrap="wrap">
                <StatusChip status={row.isExecutable ? 'done' : 'failed'} label={row.isExecutable ? 'executable' : 'not executable'} />
                {problemCountText(row.problemCount) && <Typography variant="body2" color="text.secondary">{problemCountText(row.problemCount)}</Typography>}
              </Stack>
            ) },
            { key: 'timeDerived', title: 'Derived', isNoWrap: true, render: (row) => timeShort(row.timeDerived) },
          ]} />
      </Section>
    </Page>
  );
});

// The table scope a view of a migration is narrowed by, on each side (doc/dmt_core_scope.md#narrowing-a-view):
// a scope of the source database, a scope of the target database, or none, remembered per view and
// side (uiState scope.viewChosen, {view}:source and {view}:target). Answers what each scope selects
// (selected.source / selected.target: what scope/select answered, or null), the same as the sets of
// logical names the pure filters take (setBySide: { source, target }, a Set or null), whether one is
// still read, a signature of the choice for the caches of the scenes, and chipsOf(countBySide) the
// two chips saying it (countBySide: { source, target } as '6/36')
//   view            mig-schema:{id}, mig-plan:{id}, mig-exec:{id}
//   databaseBySide  { source, target }: the ids of the two databases
export function useSideTableScope(view, databaseBySide) {
  const chosen = {
    source: scopeViewRead(uiState.get(SCOPE_VIEW_ENTRY), `${view}:source`),
    target: scopeViewRead(uiState.get(SCOPE_VIEW_ENTRY), `${view}:target`),
  };
  const [scopeListBy, setScopeListBy] = useState({});
  const databaseKey = `${databaseBySide.source ?? ''}|${databaseBySide.target ?? ''}`;
  useEffect(() => {
    let isLive = true;
    for (const database of new Set([databaseBySide.source, databaseBySide.target].filter(Boolean))) {
      store.call('scope/list', { holder: database }).then((out) => { if (isLive) setScopeListBy((old) => ({ ...old, [database]: out.scopeList ?? [] })); })
        .catch(() => { if (isLive) setScopeListBy((old) => ({ ...old, [database]: [] })); });
    }
    return () => { isLive = false; };
  }, [databaseKey, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const source = useScopeSelect(chosen.source, databaseBySide.source);
  const target = useScopeSelect(chosen.target, databaseBySide.target);
  const selected = { source: chosen.source ? source.selected : null, target: chosen.target ? target.selected : null };
  const setBySide = { source: selected.source?.logicalSet ?? null, target: selected.target?.logicalSet ?? null };
  // a scope chosen and not read yet: the view waits for it rather than draw everything a moment
  const isLoading = Boolean((chosen.source && !source.selected) || (chosen.target && !target.selected));
  const signature = JSON.stringify([selected.source?.logicalList ?? null, selected.target?.logicalList ?? null]);
  const databaseNameOf = (id) => store.databaseList.find((one) => one.id === id)?.name ?? id;
  const chipsOf = (countBySide = {}) => (
    <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flex: 'none' }}>
      {['source', 'target'].map((side) => {
        const database = databaseBySide[side];
        return (
          // the side in a word, so what the chip says of its scope keeps its room (the panel says it is of tables)
          <ScopeViewChip key={side} type="table" label={side === 'source' ? 'Source' : 'Target'} value={chosen[side]}
            holderList={database ? [{ holder: database, label: databaseNameOf(database), scopeList: scopeListBy[database] ?? [], path: `/database/${database}` }] : []}
            countText={chosen[side] ? countBySide[side] ?? '' : ''} selected={selected[side]} isLoading={side === 'source' ? source.isLoading : target.isLoading}
            disabled={!database} disabledWhy={t('The plan names no database of this side.')}
            onChange={(ref) => uiState.set(SCOPE_VIEW_ENTRY, scopeViewWrite(uiState.get(SCOPE_VIEW_ENTRY), `${view}:${side}`, ref))} />
        );
      })}
    </Stack>
  );
  return { selected, setBySide, isLoading, signature, chipsOf };
}

// how many are drawn of how many, as a chip says it: 6/36
export const shownCountText = (count) => (count ? `${count.shown}/${count.total}` : '');

// the scenes of the actions of a plan: of a plan, or of the plan an execution runs, coloured by
// the states of its actions (actionById of mig-exec/get). scope: when the view is narrowed by table
// scopes, { chips, signature, isScoped, isLoading }: plan is then the plan as narrowed
// (migPlanScoped), the chips stand in the bar of the viewport (barTrailing: its window too)
export const PlanScenes = observer(function PlanScenes({ plan, actionById, height = 620, scope = null }) {
  // the hash of a plan leaves out its name: a plan renamed is drawn anew all the same
  const signature = useMemo(() => `${plan.hash}:${plan.name}:${scope?.signature ?? ''}:${Object.entries(actionById || {}).map(([id, info]) => `${id}=${info.status}${(info.count?.failed || 0) + (info.count?.conflict || 0) > 0 ? '!' : ''}`).join(',')}`, [plan, actionById, scope?.signature]);
  const provider = useMemo(() => planScenesBuild(plan, { actionById, registry: diagramRegistry, signature }), [signature]); // eslint-disable-line react-hooks/exhaustive-deps
  // while a scope is read, or when it keeps no table of the plan, the place says so, its chips at hand
  const isEmpty = Boolean(scope?.isScoped) && !(plan.tableList || []).length;
  if (scope?.isLoading || isEmpty) {
    return (
      <Box sx={{ height: isEmpty ? 180 : height, display: 'flex', flexDirection: 'column', gap: 1.5, alignItems: 'center', justifyContent: 'center', border: 1, borderStyle: 'dashed', borderColor: 'divider', borderRadius: 2 }}>
        {scope.chips}
        <Typography variant="body2" color="text.secondary">{t(scope.isLoading ? 'Narrowing it to the scope…' : 'No table of the plan is in the scopes chosen.')}</Typography>
      </Box>
    );
  }
  // the host of the scenes is as high as its place
  return <Box sx={{ height }}><DiagramScenes provider={provider} height={height} barTrailing={scope?.chips ? () => scope.chips : undefined} /></Box>;
});

// the scenes of a plan narrowed by the table scopes of its two sides, remembered as the view {view}
// (mig-plan:{id}, mig-exec:{id}); children: (scoped plan, chips) for what else the view draws of it
export const PlanScenesScoped = observer(function PlanScenesScoped({ plan, actionById, view, height = 620, children }) {
  const sideScope = useSideTableScope(view, { source: plan.source?.database, target: plan.target?.database });
  const scoped = useMemo(() => migPlanScoped(plan, sideScope.setBySide), [plan, sideScope.signature]); // eslint-disable-line react-hooks/exhaustive-deps
  const countText = shownCountText(scoped.count.table);
  const chips = sideScope.chipsOf({ source: countText, target: countText });
  const scope = { chips, signature: sideScope.signature, isScoped: Boolean(sideScope.selected.source || sideScope.selected.target), isLoading: sideScope.isLoading };
  return (
    <>
      {children?.(scoped.plan, scope)}
      <PlanScenes plan={scoped.plan} actionById={actionById} height={height} scope={scope} />
    </>
  );
});

export const MigPlanDetail = observer(function MigPlanDetail({ id }) {
  const [data, setData] = useState(null);
  useEffect(() => { setData(null); }, [id]);
  useEffect(() => { store.call('mig-plan/get', { id }).then(setData).catch((error) => setData({ error: error.message })); }, [id, store.refreshCount]);
  const path = `/mig-plan/${id}`;
  if (!data) return <Page kind="mig-plan" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="mig-plan" title={id} lead={data.error} />;
  const problemCount = { error: 0, warning: 0, note: 0 };
  for (const one of data.problemList || []) problemCount[one.level] = (problemCount[one.level] || 0) + 1;
  const execList = store.execList.filter((one) => one.plan?.key === id);
  const option = data.option || {};
  const onMore = (item) => {
    if (item.id === 'remove') store.dialogOpen('mig-plan-remove', { id, name: data.name, execCount: execList.length });
  };
  return (
    <Page kind="mig-plan" path={path} title={data.name} isExample={data.isExample} status={data.isExecutable ? '' : 'failed'}
      badge={<StatusChip status={data.isExecutable ? 'done' : 'failed'} label={data.isExecutable ? 'executable' : 'not executable'} />}
      lead={t('Derived {time} from the schema {schema}: {actions} actions in {groups} groups, over {tables} tables. Derived again, it is a new version; an execution runs the version it was made from.',
        { time: timeShort(data.timeDerived), schema: data.schema?.name ?? data.schema?.key, actions: (data.actionList || []).length, groups: (data.groupList || []).length, tables: (data.tableList || []).length })}
      action={<>
        <ActionButton icon={<PlayArrowOutlined />} variant="contained" disabled={!data.isExecutable} disabledWhy={t('It cannot be executed yet: see its problems.')} onClick={() => store.dialogOpen('mig-exec-create', { plan: id })}>{t('Execute')}</ActionButton>
        <ActionButton icon={<AutoAwesomeOutlined />} onClick={() => store.dialogOpen('mig-plan-derive', { plan: id, schema: data.schema?.key })}>{t('Derive again')}</ActionButton>
        <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]} onChoose={onMore} />
      </>}>
      {!data.isExecutable && <Alert severity="error" sx={{ mt: 3 }}>{t('Not executable: {count} errors below. Correct the schema, then derive again.', { count: problemCount.error })}</Alert>}
      <Section title={t('Actions')} lead={t('The groups of actions by what each waits for, top to bottom: what waits for nothing left undone runs, side by side. A cell of a group of batches is an action, one range of ids; a group opens on its actions, an action on the operator nodes its records go through.')}>
        <PlanScenesScoped plan={data} view={`mig-plan:${id}`} />
      </Section>
      <Section title={t('Tables')} lead={t('In the order of loading: a table after those it refers to by the same id.')}>
        <DataTable rowList={data.tableList || []} rowKey={(row) => row.key}
          columnList={[
            { key: 'rank', title: 'Rank', isNum: true },
            { key: 'source', title: 'Source', render: (row) => <TableName table={row.source} /> },
            { key: 'target', title: 'Target', render: (row) => <TableName table={row.target} /> },
            { key: 'match', title: 'Found by', isNoWrap: true, render: (row) => t({ guid: 'the same id', key: 'key', pair: 'both ids' }[row.match] ?? row.match) },
            { key: 'write', title: 'Write', isNoWrap: true, render: (row) => t({ create: 'create', none: 'none: only found', associate: 'associate' }[row.write] ?? row.write) },
            { key: 'columnCount', title: 'Columns', isNum: true },
            { key: 'fixupCount', title: 'Fixed up', isNum: true },
          ]} />
      </Section>
      <CardColumns minWidth={320} sx={{ mt: 4 }}>
        <PartCard title="Options" action={<ActionButton isCompact icon={<AutoAwesomeOutlined />} onClick={() => store.dialogOpen('mig-plan-derive', { plan: id, schema: data.schema?.key })}>{t('Change…')}</ActionButton>}>
          <KeyValue item={[['Ranges per table', option.rangeCount], ['Records per page', option.pageSize], ['Actions at once', option.maxConcurrency], ['Attempts of an action', option.retryMax],
            ['Pause at failed records', `${Math.round((option.abnormal?.failRate ?? 0) * 100)} %`], ['Pause at conflicts', `${Math.round((option.abnormal?.conflictRate ?? 0) * 100)} %`],
            ['Counted from', t('{count} records', { count: option.abnormal?.minCount ?? 0 })], ['State after the load', option.stateSeparate ? 'yes' : 'no']]} />
        </PartCard>
        <PartCard title="Done by hand" action={<ActionButton isCompact icon={<EditOutlined />} onClick={() => store.dialogOpen('mig-plan-manual', { id })}>{t('Edit…')}</ActionButton>}>
          {(option.manualList || []).length === 0
            ? <Typography variant="body2" color="text.secondary">{t('No manual action: everything is done by the tool.')}</Typography>
            : <Stack spacing={0.75}>{option.manualList.map((one) => (
              <Box key={one.id}>
                <Typography variant="body2" sx={{ fontWeight: 500 }}>{one.label}</Typography>
                <Typography variant="caption" color="text.secondary" component="div">{t(one.place === 'after' ? 'after the migration' : 'before the migration')}{one.text ? ` · ${one.text}` : ''}</Typography>
              </Box>))}</Stack>}
        </PartCard>
        <PartCard title="Executions">
          {execList.length === 0
            ? <Typography variant="body2" color="text.secondary">{t('None yet.')}</Typography>
            : <Stack spacing={0.25} sx={{ mx: -0.5 }}>{execList.map((one) => <Box key={one.id}><ResourceLink path={`/mig-exec/${one.id}`} /></Box>)}</Stack>}
        </PartCard>
      </CardColumns>
      <Section title={t('Problems')} lead={t('What could not be resolved, or is only noted: an error makes the plan not executable.')}>
        <Box sx={{ maxHeight: 420, overflowY: 'auto' }}>
          <DataTable rowList={data.problemList || []} empty="None."
            columnList={[{ key: 'level', title: 'Level', isNoWrap: true, render: (row) => <StatusChip status={LEVEL_STATUS[row.level]} label={row.level} /> },
              { key: 'where', title: 'Where' }, { key: 'message', title: 'What', render: (row) => t(row.message) }]} />
        </Box>
      </Section>
      <Section title={t('Versions')} lead={t('Every derivation is a version; the head is what a new execution runs.')}>
        <DataTable rowList={data.versionList || []} rowKey={(row) => row.versionId}
          columnList={[{ key: 'time', title: 'When', isNoWrap: true, render: (row) => timeShort(row.time) }, { key: 'note', title: 'What', render: (row) => t(row.note) },
            { key: 'isHead', title: '', isNoWrap: true, render: (row) => (row.isHead ? <StatusChip status="done" label="head" /> : '') },
            { key: 'execution', title: 'Executions of it', render: (row) => execList.filter((one) => one.plan?.versionId === row.versionId).map((one) => one.name).join(', ') }]} />
      </Section>
      <DiagramAttachedSection path={path} />
    </Page>
  );
});

function TableName({ table }) {
  if (!table) return null;
  return (
    <Box>
      <Typography variant="body2" component="div">{table.name || table.logical}</Typography>
      {table.name && table.name !== table.logical && <Typography variant="caption" color="text.secondary" component="div">{table.logical}</Typography>}
    </Box>
  );
}

// ---------- forms

const POWER_OF_TWO = [1, 2, 4, 8, 16, 32, 64, 128, 256];

// a plan derived from a schema; with plan, derived again into that plan (a new version)
const MigPlanDerive = observer(function MigPlanDerive({ schema: schemaGiven = '', plan: planGiven = '', onClose }) {
  const before = store.planList.find((one) => one.id === planGiven);
  const [beforeOption, setBeforeOption] = useState(null);
  const [schema, setSchema] = useState(schemaGiven || before?.schema?.key || store.listShown(store.schemaList)[0]?.id || '');
  const [name, setName] = useState('');
  const [form, setForm] = useState(null);
  useEffect(() => {
    const defaults = { rangeCount: store.configValue('migPlan.rangeCount') ?? 16, pageSize: store.configValue('migPlan.pageSize') ?? 500, maxConcurrency: store.configValue('migPlan.maxConcurrency') ?? 8,
      retryMax: 3, failRate: 5, conflictRate: 50, minCount: 50 };
    if (!planGiven) { setForm(defaults); return; }
    store.call('mig-plan/get', { id: planGiven }).then((out) => {
      const option = out.option || {};
      setBeforeOption(option);
      setForm({ rangeCount: option.rangeCount, pageSize: option.pageSize, maxConcurrency: option.maxConcurrency, retryMax: option.retryMax,
        failRate: Math.round((option.abnormal?.failRate ?? 0.05) * 100), conflictRate: Math.round((option.abnormal?.conflictRate ?? 0.5) * 100), minCount: option.abnormal?.minCount ?? 50 });
    }).catch(() => setForm(defaults));
  }, [planGiven]);
  const placeholder = nameDefault('Plan', store.planList);
  const field = (key, label, helperText) => (
    <NumberField key={key} label={t(label)} value={form?.[key] ?? ''} min={0} max={key.endsWith('Rate') ? 100 : undefined} onChange={(value) => setForm({ ...form, [key]: value })} helperText={helperText ? t(helperText) : undefined} />
  );
  const option = form && {
    rangeCount: Number(form.rangeCount), pageSize: Number(form.pageSize), maxConcurrency: Number(form.maxConcurrency), retryMax: Number(form.retryMax),
    abnormal: { failRate: Number(form.failRate) / 100, conflictRate: Number(form.conflictRate) / 100, minCount: Number(form.minCount) },
  };
  const schemaItem = store.schemaList.find((one) => one.id === schema);
  return (
    <FormDialog title={planGiven ? t('Derive {name} again', { name: before?.name ?? '' }) : t('Derive a migration plan')} busyKey="plan-derive" onClose={onClose}
      lead={planGiven ? t('The schema read again, item by item at their heads: a new version of the plan. The executions made from it keep the version they run.')
        : t('Everything an execution does, compiled from the schema: names resolved in its frozen readings, lookups ordered, each table cut into ranges of ids. It lies where its schema lies: {where}.', { where: schemaItem?.isExample ? t('the example {name}', { name: store.exampleLabel(schemaItem) }) : t('your data, kept out of git') })}
      actionLabel={planGiven ? t('Derive again') : t('Derive')} isDisabled={!schema || !form}
      onAction={() => act('plan-derive', () => store.call('mig-plan/derive', { schema, ...(planGiven ? { id: planGiven } : { name: name.trim() || placeholder }), option: { ...option, ...(beforeOption ? { manualList: beforeOption.manualList || [] } : {}) } }),
        { go: (out) => `/mig-plan/${out.id}`, success: planGiven ? 'Derived again: a new version.' : 'Derived.' })}>
      {!planGiven && <SelectField label={t('Migration schema')} value={schema} onChange={setSchema} optionList={store.listShown(store.schemaList).map((one) => ({ value: one.id, label: `${one.name} (${one.source?.name ?? ''} → ${one.target?.name ?? ''})` }))} />}
      {!planGiven && <NameField autoFocus={false} value={name} onChange={setName} placeholder={placeholder} />}
      {form && (<>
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
      </>)}
    </FormDialog>
  );
});

// the manual actions of a plan: something a person does and says done; the plan derived again with them
const MigPlanManual = observer(function MigPlanManual({ id, onClose }) {
  const [list, setList] = useState(null);
  useEffect(() => { store.call('mig-plan/get', { id }).then((out) => setList((out.option?.manualList || []).map((one) => ({ ...one })))).catch(() => setList([])); }, [id]);
  const set = (index, patch) => setList(list.map((one, at) => (at === index ? { ...one, ...patch } : one)));
  const idOf = (label, index) => (label.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 32) || `step-${index + 1}`);
  return (
    <FormDialog title={t('Done by hand')} width="md" busyKey="plan-manual" isDisabled={!list || list.some((one) => !one.label?.trim())} onClose={onClose}
      lead={t('Something a person does during the migration (switching off the plugins of the target, telling the users), placed before or after the migration: the actions after it wait until it is said done. Saved, the plan is derived again with them.')}
      actionLabel={t('Save and derive again')}
      onAction={() => act('plan-manual', () => store.call('mig-plan/update', { id, manualList: list.map((one, index) => ({ id: one.id || idOf(one.label, index), label: one.label.trim(), text: one.text || '', place: one.place || 'before' })) }), { success: 'Derived again with them.' })}>
      {list && list.length === 0 && <Empty>{t('None yet.')}</Empty>}
      {list && list.map((one, index) => (
        <Card key={index} variant="outlined"><CardContent sx={{ pb: '16px !important' }}>
          <Stack spacing={1.25}>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
              <TextField label={t('What is done')} value={one.label} onChange={(e) => set(index, { label: e.target.value })} sx={{ flex: 1 }} />
              <SelectField label={t('When')} value={one.place || 'before'} onChange={(place) => set(index, { place })} optionList={[{ value: 'before', label: t('before the migration') }, { value: 'after', label: t('after the migration') }]} sx={{ width: 220 }} />
              <IconButton aria-label={t('Remove')} onClick={() => setList(list.filter((_, at) => at !== index))} sx={{ mt: 0.75 }}><DeleteOutline fontSize="small" /></IconButton>
            </Stack>
            <TextField label={t('What the person reads')} value={one.text || ''} onChange={(e) => set(index, { text: e.target.value })} multiline minRows={1} />
          </Stack>
        </CardContent></Card>
      ))}
      {list && <ActionButton icon={<AddOutlined />} sx={{ alignSelf: 'flex-start' }} onClick={() => setList([...list, { label: '', text: '', place: 'before' }])}>{t('Add one')}</ActionButton>}
    </FormDialog>
  );
});

function MigPlanRemove({ id, name, execCount, onClose }) {
  return (
    <FormDialog title={t('Remove the plan {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="plan-remove" onClose={onClose}
      lead={execCount ? t('The plan leaves the workspace; the {count} executions made from it keep the copy they run.', { count: execCount }) : t('The plan leaves the workspace; its files stay, marked deleted.')}
      onAction={() => act('plan-remove', () => store.call('mig-plan/remove', { id }), { go: '/mig-plan' })} />
  );
}

export const migPlanDialogs = { 'mig-plan-derive': MigPlanDerive, 'mig-plan-manual': MigPlanManual, 'mig-plan-remove': MigPlanRemove };
