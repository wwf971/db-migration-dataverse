// Migration plans (doc/dmt_core_mig_plan.md#in-the-app): what should happen between a source and a target
// database, and how, as one document kept in versions. The page of one is shown in one of two modes,
// switched at its top right and remembered (uiState mig-plan.mode), as the page of a database and of a
// migration check plan are (PageModeSwitch):
//   overview   the plan on one canvas filling the page (MigPlanCanvas.jsx: a block board of its source and
//              target tables, its table maps between them, its option set mappings, how it runs, its steps
//              by hand, what it depends on, its executions; its table maps and how it runs mounted under
//              it), edited where it is drawn: a click on a table, a map, a mapping opens its form, a dashed
//              row and the commands of the bar make something
//   details    its sections: its two databases, its table maps, its own tables, its option set mappings,
//              how it runs, its options and steps by hand, its problems, what it depends on and is not
//              found as expected, its scopes, its executions
// The line under its title says which version is read and whether it has changes not saved, and saves them
// (CheckPlanVersion.jsx, of the kind mig-plan). Execute freezes it into an execution of its own (with
// changes not saved, it asks first whether to save them). The list of plans shows them as documents, as
// icons or as a list (ItemGallery, uiState mig-plan-list.mode).
//
// Also here, for the page of an execution: the scenes of how a plan runs coloured by the states of its
// actions (PlanScenes, PlanScenesScoped), narrowed by a table scope of each side (useSideTableScope).
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EastOutlined from '@mui/icons-material/EastOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import LinkOutlined from '@mui/icons-material/LinkOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { ResourceExportButton, ResourceImportButton } from '../file/FileAction.jsx';
import { ActionButton, ActionMenu, DataTable, Empty, KeyValue, NameCell, Page, PartCard, ResourceIcon, ResourceLink, Section, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { CardColumns } from '@wwf971/react-comp-misc/mui/CardColumns.jsx';
import { ItemGallery, viewModeListOf } from '@wwf971/react-comp-misc/mui/ItemGallery.jsx';
import { PageModeSwitch, pageModeListOf } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { DiagramScenes, diagramRegistry } from '../diagram/DiagramHost.jsx';
import { migPlanScoped, planScenesBuild } from '../graph/mig-plan-scenes.js';
import { ScopeViewChip, useScopeSelect } from '../scope/ScopeViewChip.jsx';
import { SCOPE_VIEW_ENTRY, scopeViewRead, scopeViewWrite } from '../scope/scope-view.js';
import { ScopeSection } from '../scope/ScopeSection.jsx';
import { uiState } from '../ui-state.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { DiagramAttachedSection } from './Diagram.jsx';
import { DependSection } from './CheckPlanDepend.jsx';
import { PlanTableSection } from './CheckPlanTable.jsx';
import { PlanVersionBar, planRun } from './CheckPlanVersion.jsx';
import { versionText } from './check-data.js';
import { MigPlanCanvas } from './MigPlanCanvas.jsx';
import { ProcessCountRow, migExecNew, migPlanDialogs as dialogs } from './MigPlanDialog.jsx';
import { MATCH_LABEL } from './mig-plan-data.js';

export const migPlanDialogs = dialogs;

const LEVEL_STATUS = { error: 'failed', warning: 'warning', note: 'created' };

export function problemCountText(count) {
  return ['error', 'warning', 'note'].filter((level) => count?.[level]).map((level) => t(`{count} ${level === 'error' ? 'errors' : level === 'warning' ? 'warnings' : 'notes'}`, { count: count[level] })).join(' · ');
}

// the databases of a plan, the source and the target: links in a list, names on an icon
const SourceTarget = ({ plan, isPlain = false }) => (
  <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.25 }}>
    {['source', 'target'].map((side, index) => {
      const database = plan[side]?.database;
      return (
        <Box key={side} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
          {index > 0 && <EastOutlined sx={{ fontSize: 15, color: 'text.secondary' }} />}
          {!database ? <Typography component="span" variant="inherit" color="text.disabled">{t('{side}: nothing', { side: t(side) })}</Typography>
            : isPlain ? <Typography component="span" variant="inherit">{plan[side]?.name || database}</Typography> : <ResourceLink path={`/database/${database}`} />}
        </Box>
      );
    })}
  </Stack>
);

// the version of a plan in a list: Version 2 of 3, and whether it has changes not saved
const PlanVersionCell = ({ plan }) => (
  <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
    <span>{versionText(plan.version, t)}</span>
    {plan.version?.isDirty && <StatusChip status="warning" label="changes not saved" />}
  </Stack>
);

const MIG_PLAN_LIST_MODE_LIST = viewModeListOf('Each plan as a document', 'One plan a row, in columns');

export const MigPlanList = observer(function MigPlanList() {
  const mode = uiState.get('mig-plan-list.mode');
  const planList = store.listShown(store.planList);
  return (
    <Page kind="mig-plan" title={t('Migration plans')}
      lead={t('What should happen between a source and a target database, and how: tables of its own, copied once from the databases as read; a table map for each table of the source, how a record is found in the target, how every column is processed; the actions it compiles to. One document kept in versions; an execution freezes the version it runs.')}
      action={<>
        <PageModeSwitch value={mode} onChange={(next) => uiState.set('mig-plan-list.mode', next)} label="How the migration plans are shown" modeList={MIG_PLAN_LIST_MODE_LIST} />
        <ActionButton icon={<AddOutlined />} variant="contained" onClick={() => store.dialogOpen('mig-plan-create')}>{t('New migration plan…')}</ActionButton>
        <ResourceImportButton />
        <ResourceExportButton resourceList={planList.map((one) => ({ kind: 'mig-plan', key: one.id, name: one.name, path: `/mig-plan/${one.id}` }))} />
      </>}>
      <Section>
        {/* in the order a person gives them, those of each data folder among themselves (doc/dmt_core.md#the-order-of-a-list) */}
        <ItemGallery mode={mode} look="document" itemList={planList} itemKey={(row) => row.id} onOpen={(row) => store.go(`/mig-plan/${row.id}`)}
          onReorder={(next, { item, to }) => store.orderMove('mig-plan/move', { next, to, row: item, listKey: 'planList', ...store.orderInFolderOf(item) })} reorderDisabledWhy={store.orderWhy} tableId="mig-plan"
          empty="No migration plan yet: make one of two databases read by a scan."
          tileOf={(row) => ({
            title: row.name, isExample: row.isExample, mark: <ResourceIcon kind="mig-plan" size={26} />,
            badge: row.problem ? <StatusChip status="error" label="cannot be read" /> : row.version?.isDirty ? <StatusChip status="warning" label="changes not saved" /> : null,
            lineList: [<SourceTarget key="db" plan={row} isPlain />,
              t('{count} table maps, {maps} option set mappings', { count: row.tableMapCount ?? 0, maps: row.choiceMapCount ?? 0 }),
              row.tableSkippedCount ? t('{count} not migrated', { count: row.tableSkippedCount }) : ''],
            foot: [versionText(row.version, t), row.version?.time ? t('saved {time}', { time: timeShort(row.version.time) }) : ''].filter(Boolean).join(' · '),
          })}
          columnList={[
            { key: 'name', title: 'Migration plan', isNoWrap: true, render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'database', title: 'Source → target', render: (row) => <SourceTarget plan={row} /> },
            { key: 'tableMapCount', title: 'Table maps', isNum: true, render: (row) => (row.tableSkippedCount ? t('{count} ({skipped} not migrated)', { count: row.tableMapCount, skipped: row.tableSkippedCount }) : row.tableMapCount) },
            { key: 'choiceMapCount', title: 'Option set mappings', isNum: true },
            { key: 'column', title: 'Columns', render: (row) => <ProcessCountRow count={row.columnCountByProcess} /> },
            { key: 'version', title: 'Version', isNoWrap: true, render: (row) => <PlanVersionCell plan={row} /> },
            { key: 'timeSaved', title: 'Saved', isNoWrap: true, render: (row) => timeShort(row.version?.time) },
          ]} />
      </Section>
    </Page>
  );
});

// ---------- the scenes of how a plan runs (for the page of an execution)

// The table scope a view of a migration is narrowed by, on each side (doc/dmt_core_scope.md#narrowing-a-view):
// a scope of the source database, a scope of the target database, or none, remembered per view and
// side (uiState scope.viewChosen, {view}:source and {view}:target). Answers what each scope selects
// (selected.source / selected.target: what scope/select answered, or null), the same as the sets of
// logical names the pure filters take (setBySide: { source, target }, a Set or null), whether one is
// still read, a signature of the choice for the caches of the scenes, and chipsOf(countBySide) the
// two chips saying it (countBySide: { source, target } as '6/36')
//   view            mig-plan:{id}, mig-exec:{id}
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

// the scenes of how a plan runs: what a plan compiles to (compiled, with name and hash), of a plan or of the
// plan an execution froze, coloured by the states of its actions (actionById of mig-exec/get). scope: when
// the view is narrowed by table scopes, { chips, signature, isScoped, isLoading }: compiled is then as
// narrowed (migPlanScoped), the chips stand in the bar of the viewport
export const PlanScenes = observer(function PlanScenes({ plan, actionById, height = 620, scope = null }) {
  // the hash of a plan leaves out its name: a plan renamed is drawn anew all the same
  const signature = useMemo(() => `${plan.hash}:${plan.name}:${scope?.signature ?? ''}:${Object.entries(actionById || {}).map(([id, info]) => `${id}=${info.status}${(info.count?.failed || 0) + (info.count?.conflict || 0) > 0 ? '!' : ''}`).join(',')}`, [plan, actionById, scope?.signature]);
  const provider = useMemo(() => planScenesBuild(plan, { actionById, registry: diagramRegistry, signature, title: t('How it runs') }), [signature]); // eslint-disable-line react-hooks/exhaustive-deps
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
  return <Box sx={{ height }}><DiagramScenes provider={provider} height={height} barTrailing={scope?.chips ? () => scope.chips : undefined} /></Box>;
});

// the scenes of how a plan runs narrowed by the table scopes of its two sides, remembered as the view
// {view} (mig-plan:{id}, mig-exec:{id}); plan: what it compiles to, with its databases (source, target);
// children: (scoped, chips) for what else the view draws of it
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

// what a plan compiles to, as the scenes of how it runs read it: with its name, a hash and its databases
export const compiledOf = (plan) => ({ ...(plan?.compiled ?? {}), name: plan?.name ?? '', hash: plan?.revision ?? plan?.version?.id ?? '' });

// ---------- the page of a plan

const MIG_PLAN_MODE_LIST = pageModeListOf('The plan on one canvas: its tables, its table maps between them, how it runs, edited where they are drawn',
  'The plan as sections: its databases, its table maps, its tables, how it runs, what it depends on');

const MAP_STATE_STATUS = { ready: 'done', skipped: 'pending', undecided: 'warning', 'left-out': 'warning' };
const MAP_STATE_LABEL = { ready: 'ready', skipped: 'not migrated', undecided: 'no target yet', 'left-out': 'left out' };

// one side of a plan: the database its parameter is bound to, what was read of it, its tables of concern
const SideCard = observer(function SideCard({ plan, side }) {
  const param = (plan.paramList ?? []).find((one) => one.id === side) ?? { id: side };
  const tableCount = (plan.tableList ?? []).filter((one) => one.param === side).length;
  const concern = param.concern ?? {};
  return (
    <Card><CardContent>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 0.75, minHeight: 32 }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 0 }}>
          <Typography variant="subtitle2" sx={{ flex: 'none' }}>{t(side === 'source' ? 'Source' : 'Target')}</Typography>
          {param.database && !param.isMissing ? <ResourceLink path={`/database/${param.database}`} /> : <Typography variant="body2" color="text.disabled">{param.isMissing ? t('{name}: gone', { name: param.name }) : t('bound to nothing')}</Typography>}
        </Stack>
        <ActionButton isCompact icon={<LinkOutlined />} onClick={() => store.dialogOpen('mig-plan-param', { id: plan.id, param })}>{t('Bind…')}</ActionButton>
      </Stack>
      <KeyValue item={[
        ['Read', param.reading?.time ? t('{time}: {tables} tables, {choices} option sets', { time: timeShort(param.reading.time), tables: param.reading.readTableCount ?? 0, choices: param.reading.readChoiceCount ?? 0 }) : t('never')],
        ['Tables of the plan', t('{count} assumed to be in it', { count: tableCount })],
        ['Tables of concern', concern.tableScope ? t('{count} of {total}: {scope}', { count: concern.tableCount ?? 0, total: concern.tableTotal ?? 0, scope: concern.tableScope.text ?? concern.tableScope.name ?? '' }) : t('every table read')],
      ]} />
    </CardContent></Card>
  );
});

export const MigPlanDetail = observer(function MigPlanDetail({ id }) {
  const path = `/mig-plan/${id}`;
  const mode = uiState.get('mig-plan.mode');
  const modeSet = useCallback((next) => uiState.set('mig-plan.mode', next), []);
  const [data, setData] = useState(null);
  const dataRef = useRef(null);
  const load = useCallback(() => store.call('mig-plan/get', { id }).then((out) => { dataRef.current = out; setData(out); }).catch((error) => setData({ error: error.message })), [id]);
  useEffect(() => { setData(null); }, [id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const execList = store.execList.filter((one) => one.from?.plan === id);
  // what the canvas does: its forms one level down, the pages of the app
  const act = useMemo(() => ({
    go: (to) => store.go(to),
    do: (what) => {
      const [verb, ...rest] = String(what).split(':');
      const arg = rest.join(':');
      const plan = dataRef.current;
      const paramOf = (side) => (plan?.paramList ?? []).find((one) => one.id === side) ?? { id: side };
      if (verb === 'param') store.dialogOpen('mig-plan-param', { id, param: paramOf(arg || 'source') });
      else if (verb === 'table') store.go(`${path}/table/${arg}`);
      else if (verb === 'table-add') store.dialogOpen('mig-plan-table-add', { id });
      else if (verb === 'tables') store.go(`${path}/table`);
      else if (verb === 'map') store.dialogOpen('mig-plan-map', { id, map: arg });
      else if (verb === 'map-add' || verb === 'maps') store.dialogOpen('mig-plan-map-add', { id });
      else if (verb === 'choice') store.dialogOpen('mig-plan-choice', { id, mapKey: arg });
      else if (verb === 'choice-new' || verb === 'choices') store.dialogOpen('mig-plan-choice', { id });
      else if (verb === 'manual' || verb === 'option') store.dialogOpen('mig-plan-option', { id });
      else if (verb === 'exec-new') { if (plan?.isRunnable) planRun(plan, load, 'mig-plan', migExecNew); else store.noticeSet(plan?.runnableWhy ?? '', 'warning'); }
      else if (verb === 'depend') modeSet('detail');
    },
  }), [id, path, load, modeSet]);
  // a table scope of each side narrows every scene of the canvas, remembered as the view of the plan (as its details are)
  const sideScope = useSideTableScope(`mig-plan:${id}`, { source: data?.source?.database, target: data?.target?.database });
  if (!data) return <Page kind="mig-plan" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} isWide isFill={mode === 'overview'} />;
  if (data.error) return <Page kind="mig-plan" title={id} lead={data.error} />;
  const problemCount = { error: 0, warning: 0, note: 0 };
  for (const one of data.problemList ?? []) problemCount[one.level] = (problemCount[one.level] ?? 0) + 1;
  const problemOwnList = (data.problemList ?? []).filter((one) => !one.abnormal);
  const option = data.option ?? {};
  const pageProp = {
    kind: 'mig-plan', path, title: data.name, isExample: data.isExample, isWide: true,
    // the plan as a document: the version read, whether it has changes not saved, what saves them
    sub: <PlanVersionBar plan={data} reload={load} kind="mig-plan" />,
    badge: problemCount.error ? <StatusChip status="error" label={t('{count} errors', { count: problemCount.error })} />
      : !(data.tableMapList ?? []).length ? <StatusChip status="pending" label={t('no table map yet')} />
        : !data.isRunnable ? <StatusChip status="warning" label={t('not runnable yet')} />
          : problemCount.warning ? <StatusChip status="warning" label={t('{count} warnings', { count: problemCount.warning })} /> : <StatusChip status="done" label={t('ready to run')} />,
    lead: data.description || t('What should happen between its two databases, and how: its tables, a table map each, the actions it compiles to. Nothing is read from a database or written until an execution of it runs.'),
    action: <>
      <PageModeSwitch value={mode} onChange={modeSet} label="How the migration plan is shown" modeList={MIG_PLAN_MODE_LIST} />
      <ActionButton icon={<PlaylistAddOutlined />} onClick={() => store.dialogOpen('mig-plan-map-add', { id })}>{t('Add table maps…')}</ActionButton>
      <ActionButton icon={<PlayArrowOutlined />} variant="contained" busyKey="mig-exec-create" disabled={!data.isRunnable} disabledWhy={data.runnableWhy}
        onClick={() => planRun(data, load, 'mig-plan', migExecNew)}>{t('Execute…')}</ActionButton>
      <ResourceExportButton kind="mig-plan" resourceKey={id} name={data.name} path={path} />
      <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'option', label: 'Options and steps by hand…', icon: <TuneOutlined fontSize="small" /> }, { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]}
        onChoose={(item) => (item.id === 'option' ? store.dialogOpen('mig-plan-option', { id }) : store.dialogOpen('mig-plan-remove', { id, name: data.name, execCount: execList.length }))} />
    </>,
  };
  // the overview: the plan on one canvas, as large as the page leaves it; edited where it is drawn
  if (mode === 'overview') {
    return (
      <Page {...pageProp} isFill>
        <MigPlanCanvas plan={data} act={act} execList={execList} scope={sideScope} />
      </Page>
    );
  }
  return (
    <Page {...pageProp}>
      {problemCount.error > 0 && <Alert severity="error" sx={{ mt: 3 }}>{t('Not runnable: {why}', { why: data.runnableWhy })}</Alert>}
      <CardColumns minWidth={360} sx={{ mt: 3.5 }}>
        <SideCard plan={data} side="source" />
        <SideCard plan={data} side="target" />
      </CardColumns>
      <Section title={t('Table maps')} lead={t('One per table of the source: the table of the target it is written into, how a record is found there, how each column is processed. A row opens it.')}
        action={<ActionButton icon={<PlaylistAddOutlined />} onClick={() => store.dialogOpen('mig-plan-map-add', { id })}>{t('Add table maps…')}</ActionButton>}>
        <Box sx={{ maxHeight: 520, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <DataTable tableId="mig-plan-map" rowList={data.tableMapList ?? []} rowKey={(row) => row.id} onRowClick={(row) => store.dialogOpen('mig-plan-map', { id, map: row.id })} empty="No table map yet: add one for a table of the source."
            columnList={[
              { key: 'source', title: 'Table of the source', render: (row) => <TwoLine main={row.tableBySide?.source?.name || row.tableBySide?.source?.logical || row.id} sub={row.tableBySide?.source?.logical} /> },
              { key: 'target', title: 'Table of the target', render: (row) => (row.isSkipped ? <Chip size="small" variant="outlined" label={t('Not migrated')} sx={{ height: 20 }} />
                : row.tableBySide?.target ? <TwoLine main={row.tableBySide.target.name || row.tableBySide.target.logical} sub={row.tableBySide.target.logical} /> : <Chip size="small" color="warning" label={t('not decided')} sx={{ height: 20 }} />) },
              { key: 'match', title: 'Found by', isNoWrap: true, render: (row) => (row.isSkipped ? '' : t(MATCH_LABEL[row.match ?? 'guid'])) },
              { key: 'count', title: 'Columns', render: (row) => <ProcessCountRow count={row.count} /> },
              { key: 'state', title: 'State', isNoWrap: true, render: (row) => {
                const error = (row.problemList ?? []).filter((one) => one.level === 'error').length;
                return (
                  <Stack direction="row" spacing={0.5}>
                    <StatusChip status={MAP_STATE_STATUS[row.state] ?? 'pending'} label={t(MAP_STATE_LABEL[row.state] ?? row.state)} />
                    {error > 0 && <StatusChip status="error" label={String(error)} />}
                    {row.dependCount > 0 && <StatusChip status="warning" label={t('{count} not as expected', { count: row.dependCount })} />}
                  </Stack>
                );
              } },
            ]} />
        </Box>
      </Section>
      <PlanTableSection plan={data} kind="mig-plan" />
      <Section title={t('Option set mappings')} lead={t('An option set of the source written as one of the target, value to value; a column of an option set names one of these, or has a mapping of its own.')}
        action={<ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('mig-plan-choice', { id })}>{t('New option set mapping…')}</ActionButton>}>
        <DataTable tableId="mig-plan-choice" rowList={data.choiceMapList ?? []} rowKey={(row) => row.key} onRowClick={(row) => store.dialogOpen('mig-plan-choice', { id, mapKey: row.key })} empty="No option set mapping yet."
          columnList={[
            { key: 'name', title: 'Mapping', isNoWrap: true },
            { key: 'pair', title: 'Source → target', render: (row) => `${row.source?.choice} → ${row.target?.choice}` },
            { key: 'option', title: 'Options written', isNum: true, render: (row) => t('{mapped} of {count} written', { mapped: (row.optionList ?? []).filter((one) => one.target !== null && one.target !== undefined).length, count: (row.optionList ?? []).length }) },
            { key: 'used', title: 'Columns using it', isNum: true, render: (row) => (data.tableMapList ?? []).reduce((sum, map) => sum + (map.columnList ?? []).filter((entry) => entry.choiceMap === row.key).length, 0) },
          ]} />
      </Section>
      <Section title={t('How it runs')} lead={t('What the plan compiles to, whenever it is read: the groups of actions by what each waits for, top to bottom. A cell of a group of batches is an action, one range of ids; a group opens on its actions, an action on the operator nodes its records go through. An execution freezes it as it is.')}>
        {(data.compiled?.actionList ?? []).length ? <PlanScenesScoped plan={{ ...compiledOf(data), source: data.source, target: data.target }} view={`mig-plan:${id}`} />
          : <Empty>{t('Nothing to run yet: no table map is ready.')}</Empty>}
      </Section>
      <CardColumns minWidth={320} sx={{ mt: 4 }}>
        <PartCard title="Options" action={<ActionButton isCompact icon={<EditOutlined />} onClick={() => store.dialogOpen('mig-plan-option', { id })}>{t('Change…')}</ActionButton>}>
          <KeyValue item={[['Ranges per table', option.rangeCount], ['Records per page', option.pageSize], ['Actions at once', option.maxConcurrency], ['Attempts of an action', option.retryMax],
            ['Pause at failed records', `${Math.round((option.abnormal?.failRate ?? 0) * 100)} %`], ['Pause at conflicts', `${Math.round((option.abnormal?.conflictRate ?? 0) * 100)} %`],
            ['Counted from', t('{count} records', { count: option.abnormal?.minCount ?? 0 })], ['State after the load', option.stateSeparate ? 'yes' : 'no']]} />
        </PartCard>
        <PartCard title="Steps by hand" action={<ActionButton isCompact icon={<EditOutlined />} onClick={() => store.dialogOpen('mig-plan-option', { id })}>{t('Edit…')}</ActionButton>}>
          {(data.manualList ?? []).length === 0
            ? <Typography variant="body2" color="text.secondary">{t('No step done by hand: everything is done by the tool.')}</Typography>
            : <Stack spacing={0.75}>{data.manualList.map((one) => (
              <Box key={one.id}>
                <Typography variant="body2">{one.label}</Typography>
                <Typography variant="caption" color="text.secondary" component="div">{t(one.place === 'after' ? 'after the migration' : 'before the migration')}{one.text ? ` · ${one.text}` : ''}</Typography>
              </Box>))}</Stack>}
        </PartCard>
        <PartCard title="Executions of it">
          {execList.length === 0
            ? <Typography variant="body2" color="text.secondary">{t('None yet: Execute freezes the plan into an execution of its own.')}</Typography>
            : <Stack spacing={0.25} sx={{ mx: -0.5 }}>{execList.map((one) => (
              <Stack key={one.id} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                <ResourceLink path={`/mig-exec/${one.id}`} />
                <Typography variant="caption" color="text.secondary">{t('version {number}', { number: one.from?.versionNumber ?? '?' })}</Typography>
              </Stack>))}</Stack>}
        </PartCard>
      </CardColumns>
      <Section title={t('Problems')} lead={t('What the plan says wrongly itself (an error keeps it from running), and what is only noted. What is not found as expected is said under What it depends on.')}>
        <Box sx={{ maxHeight: 420, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <DataTable tableId="mig-plan-problem" rowList={problemOwnList} empty="None."
            columnList={[{ key: 'level', title: 'Level', isNoWrap: true, render: (row) => <StatusChip status={LEVEL_STATUS[row.level]} label={row.level} /> },
              { key: 'where', title: 'Where' }, { key: 'message', title: 'What', render: (row) => t(row.message) }]} />
        </Box>
      </Section>
      <DependSection plan={data} reload={load} kind="mig-plan" />
      <ScopeSection holder={id} title="Scopes of the plan"
        lead={t('Sets of tables or option sets of the plan\'s own: what its sides take as of concern, imported from a database or made here.')} />
      <DiagramAttachedSection path={path} />
    </Page>
  );
});
