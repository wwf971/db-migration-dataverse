// Check executions (doc/chk_impl_ui.md#the-page-of-an-execution): a check plan frozen and run. The page
// of an execution says its state and why, runs and pauses it, shows its batches as a map of blocks (a
// group per action, a block per batch, in its state), its workers as blocks too (a group per database
// parameter: free, at work, not answering), the counts of rows, its actions as a list, each opening its
// receipt, and what its runs did (runs, errors, log: CheckRunLog.jsx); while a run goes, it is read
// again every second. Its report, and a report written as a file, are CheckReport.jsx.
//
// An execution derived from another (doc/chk_impl.md#a-derived-execution) is an execution like any
// other: it says what it was derived from (DerivedFromChip), and an execution is derived from on its page
// (Derive an execution…: CheckExecDerive.jsx).
//
// The body of the page (ExecBody) is also the execution as it was that a report file holds
// (/check/report/{key}/exec): the same sections, read only, its rows read from the run folder the file
// carries (reportKey given to the dialogs of a receipt and of a batch).
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import CreateNewFolderOutlined from '@mui/icons-material/CreateNewFolderOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PauseOutlined from '@mui/icons-material/PauseOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import ReplayOutlined from '@mui/icons-material/ReplayOutlined';
import { isApp } from '../api.js';
import { ActionButton, ActionMenu, Bar, DataTable, DetailDialog, Empty, ExportIcon, FormDialog, NameCell, Page, ResourceLink, Section, StatusChip, TwoLine, countPad, timeShort, useInterval } from '@wwf971/react-comp-misc/mui';
import { BlockMap, BlockMapGroup } from '@wwf971/react-comp-misc/mui/BlockMap.jsx';
import { WORKER_STATE_LIST, workerBlockMap, workerWaitList } from '../blockmap/block-data.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { ACTION_KIND_LABEL, ACTION_STATE_LABEL, BATCH_STATE_LIST, OUTCOME_COLOR, OUTCOME_LABEL, OUTCOME_LIST, OUTCOME_SHORT, OUTCOME_WHAT, CHECK_BLOCK_COLUMN, checkBlockMap, checkExecStateColor, checkExecStateWord, checkExecStatusOf, countText, earlierVersionText, outcomeListText, planFromText } from './check-data.js';
import { CheckHandOnMenu } from './CheckRunFolder.jsx';
import { ParamScopeChip, paramScopeHolderList, useScopeListByHolder } from './CheckPlan.jsx';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import CallSplitOutlined from '@mui/icons-material/CallSplitOutlined';
import { actionParamListOf, actionShownSetOf, derivedFromText } from './check-data.js';
import { CheckExecDerive } from './CheckExecDerive.jsx';
import { ReceiptView, leftOutHint } from './CheckReceipt.jsx';
import { ErrorSection, LogSection, RunSection, SaidLink } from './CheckRunLog.jsx';
import { act } from './dialog-act.js';

export const CheckExecStateChip = ({ exec }) => <StatusChip label={checkExecStateWord(exec, t)} color={checkExecStateColor(exec)} />;

// the plan an execution froze, as a badge: which version of which plan it was made from, opening the
// plan as it was frozen, read only, in a large dialog (never the plan, which may have changed since). Of
// a report read from a file (reportKey): the plan its file holds; greyed out, saying why, when it holds none
export function FrozenPlanChip({ id, from, reportKey, why = '' }) {
  return (
    <Chip clickable={!why} icon={<ArticleOutlined sx={{ fontSize: 18 }} />} onClick={why ? undefined : () => store.dialogOpen('check-plan-read', reportKey ? { reportKey } : { execId: id })}
      title={why || t('The plan as it was frozen, read only')} aria-disabled={why ? true : undefined} sx={why ? { opacity: 0.6 } : undefined}
      label={<Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>{t('Plan')}: {planFromText(from, t) || t('the plan it froze')}</Box>} />
  );
}

// what an execution was derived from, as a badge: the execution (a link while it is here, else its name
// as said) and the outcomes of the rows it checks again. It follows none of it
export function DerivedFromChip({ derivedFrom }) {
  if (!derivedFrom?.exec) return null;
  return (
    <Chip sx={{ pl: 0.5 }} icon={<CallSplitOutlined sx={{ fontSize: 18 }} />} title={derivedFromText(derivedFrom, t)}
      label={<Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>{t('Derived from the execution')} <SaidLink path={`/check/exec/${derivedFrom.exec}`} name={derivedFrom.execName} kind="check-exec" />
        <Typography component="span" variant="inherit" color="text.secondary">{t('its {outcomes} rows', { outcomes: outcomeListText(derivedFrom.outcomeList, t) })}</Typography></Box>} />
  );
}

// why an execution cannot be derived from now, or '' (doc/chk_impl.md#a-derived-execution)
export function deriveWhy(exec) {
  if (exec.isEarlierVersion) return earlierVersionText(t);
  if (exec.problem) return t('It holds no plan as frozen, so nothing can be derived from it.');
  if (exec.state === 'ongoing') return t('It is going: what it finds changes while it goes. Pause it first, or let it end.');
  if (!exec.progress?.batchDone) return t('It has checked nothing yet: run it first.');
  return '';
}

// what the state means, in a sentence
export function stateSentence(exec) {
  if (exec.state === 'before') return t('Made, not run yet: the plan it froze is run batch by batch.');
  if (exec.state === 'ongoing') return t('A run is going: each table is cut into batches as it is about to be checked, and a batch starts once it has a worker of each database it reads.');
  if (exec.state === 'complete') return exec.isClean ? t('Complete: every row checked has its row in the target, the same.') : t('Complete: some rows are not in the target, or not the same. Its report says which.');
  return {
    crash: t('Paused: the run ended without saying so (the process was killed, the machine went down). Run goes on from where it was: a batch is done whole, or done again.'),
    failed: t('Paused: a batch failed as a whole after its attempts, or no worker of a database answered when the run started. Run goes on from where it was.'),
  }[exec.reason] ?? t('Paused by a person: the batches going were given up and are done again by the next run.');
}

// a report of the execution written as a file, at any moment of it: what goes in is asked step by step
// (CheckReport.jsx, the dialog check-report-export)
export const ReportExportButton = ({ id, name, variant }) => (
  <ActionButton icon={<ExportIcon />} variant={variant} onClick={() => store.dialogOpen('check-report-export', { id, name })}>Export a report…</ActionButton>
);

export const CheckExecList = observer(function CheckExecList() {
  return (
    <Page kind="check-exec" title={t('Migration check executions')}
      lead={t('A migration check plan frozen and run, batch by batch: paused at any moment and run again until it is complete. What it found is the outcome of every row, summed in its report. To check again, run the plan again: a new execution.')}
      action={<ActionButton icon={<CreateNewFolderOutlined />} disabled={!store.checkPlanList.length} disabledWhy={t('There is no migration check plan to run yet.')} onClick={() => store.dialogOpen('check-run-folder')}>For the execution tool…</ActionButton>}>
      <Section>
        <DataTable tableId="check-exec" rowList={store.listShown(store.checkExecList)} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/check/exec/${row.id}`)} empty="No migration check execution yet: run a migration check plan."
          columnList={[
            { key: 'name', title: 'Execution', render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'state', title: 'State', isNoWrap: true, render: (row) => <CheckExecStateChip exec={row} /> },
            { key: 'progress', title: 'Batches', render: (row) => (
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 140 }}>
                <Bar value={row.progress?.batchDone ?? 0} total={row.progress?.batchTotal ?? 0} />
                <Typography variant="caption" color="text.secondary" noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>{countPad(row.progress?.batchDone, row.progress?.batchTotal)}/{row.progress?.batchTotal ?? 0}</Typography>
              </Stack>) },
            { key: 'count', title: 'Rows', render: (row) => countText(row.count, t) },
            // where its plan came from, said: an execution follows nothing of it
            { key: 'plan', title: 'Made from', render: (row) => (row.derivedFrom
              ? <TwoLine main={planFromText(row.from, t)} sub={derivedFromText(row.derivedFrom, t)} />
              : <Typography variant="body2" sx={{ fontSize: 13 }}>{planFromText(row.from, t)}</Typography>) },
            { key: 'timeCreated', title: 'Made', isNoWrap: true, render: (row) => timeShort(row.timeCreated) },
          ]} />
      </Section>
    </Page>
  );
});

// the actions of an execution or of a report as a list: a row opens the receipt of its action
export function ActionTable({ actionList, onOpen, onExportExcel }) {
  return (
    <DataTable rowList={actionList} rowKey={(row) => row.id ?? row.action?.id} onRowClick={onOpen}
      columnList={[
        { key: 'name', title: 'Check action', render: (row) => <Box sx={{ minWidth: 220 }}><TwoLine main={row.name ?? row.action?.name} sub={`${row.source?.table} → ${row.target?.table} · ${t(ACTION_KIND_LABEL[row.kind] ?? row.kind)}`} /></Box> },
        { key: 'state', title: 'State', isNoWrap: true, render: (row) => (row.state === 'done'
          ? <StatusChip status={row.isClean ? 'done' : 'warning'} label={row.isClean ? 'clean' : 'not clean'} />
          : <StatusChip status={row.state === 'failed' ? 'failed' : row.state === 'running' || row.state === 'preparing' ? 'running' : 'pending'} label={ACTION_STATE_LABEL[row.state] ?? row.state} />) },
        { key: 'batch', title: 'Batches', isNoWrap: true, render: (row) => {
          const total = row.batchTotal ?? (row.batchList ?? []).length;
          const done = row.batchDone ?? (row.batchList ?? []).filter((one) => one.state === 'done').length;
          return total ? <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>{`${countPad(done, total)} / ${total}`}</Box> : '';
        } },
        { key: 'checked', title: 'Checked', isNum: true, render: (row) => (row.kind === 'row-count' ? `${row.count?.sourceCount ?? ''} / ${row.count?.targetCount ?? ''}` : row.count?.checked ?? 0) },
        ...OUTCOME_LIST.map((key) => ({ key, title: OUTCOME_SHORT[key], isNum: true, render: (row) => (row.kind === 'row-count' ? '' : row.count?.[key] ? <Typography component="span" variant="body2" sx={{ color: OUTCOME_COLOR[key] }}>{row.count[key]}</Typography> : 0) })),
        ...(onExportExcel ? [{
          key: 'excel', title: '', isNoWrap: true, render: (row) => (row.kind === 'row-count' ? null : (
            <Tooltip title={t('Export to Excel…')} disableInteractive>
              <IconButton size="small" aria-label={t('Export to Excel…')} onClick={(e) => { e.stopPropagation(); onExportExcel(row); }}>
                <ExportIcon fontSize="small" />
              </IconButton>
            </Tooltip>
          )),
        }] : []),
      ]} />
  );
}

function Figure({ label, value, color, hint, children }) {
  return (
    <Card title={hint || undefined}><CardContent sx={{ px: '12px !important', pb: '12px !important' }}>
      <Typography variant="body2" color="text.secondary" noWrap>{t(label)}</Typography>
      <Typography sx={{ fontSize: 24, fontWeight: 600, lineHeight: 1.3, fontVariantNumeric: 'tabular-nums', color }}>{value}</Typography>
      {children}
    </CardContent></Card>
  );
}

// the figures of an execution or of a report: its actions, its batches, then its rows by what became of each
// The actions an execution (or its report) shows, narrowed by scopes of the tables of its database
// parameters (doc/dmt_core_scope.md#narrowing-a-view): the chips (one per database parameter its
// actions name, remembered per view check-exec:{id}:{param}, the scopes of the database, and those of
// the plan it was made from while that plan is there: a scope is a set of names, held against the
// tables of the execution, never a part of it), the ids shown (null: every one). The figures of the
// whole execution are not narrowed
export function useExecShown(execId, paramList, from, actionList) {
  const plan = from?.plan && store.graph.get(`/check/plan/${from.plan}`) ? { key: from.plan, name: from.planName } : null;
  const [selectedByParam, setSelectedByParam] = useState({});
  useEffect(() => { setSelectedByParam({}); }, [execId]);
  const onSelected = useCallback((param, selected) => setSelectedByParam((old) => (old[param] === selected ? old : { ...old, [param]: selected })), []);
  const scopeParamList = useMemo(() => actionParamListOf(paramList, actionList), [paramList, actionList]);
  const scopeListByHolder = useScopeListByHolder([plan?.key, ...scopeParamList.map((one) => one.database)]);
  const shownSet = useMemo(() => actionShownSetOf(actionList, Object.fromEntries(scopeParamList.map((one) => [one.id, selectedByParam[one.id] ?? null]))), [actionList, scopeParamList, selectedByParam]);
  const chips = scopeParamList.length > 0 && (
    <Stack direction="row" spacing={0.75} sx={{ flexWrap: 'wrap', rowGap: 0.75 }}>
      {scopeParamList.map((param) => <ParamScopeChip key={param.id} viewKey={`check-exec:${execId}`} param={param} actionList={actionList} holderList={paramScopeHolderList(param, plan?.key ? { id: plan.key, name: plan.name } : null, scopeListByHolder)} onSelected={onSelected} />)}
    </Stack>
  );
  return { shownSet, chips };
}

// narrowed by a scope: how many actions are shown of how many, and that the figures are of the whole
export function ScopeShownNote({ shownSet, total }) {
  if (!shownSet) return null;
  return (
    <Typography variant="body2" color="text.secondary" sx={{ mb: 1.25 }}>
      {shownSet.size ? t('{count} of {total} actions shown: those whose tables are in the scopes chosen. The figures at the top are of the whole execution.', { count: shownSet.size, total })
        : t('None of its {total} actions has its tables in the scopes chosen. The figures at the top are of the whole execution.', { total })}
    </Typography>
  );
}

export function FigureRow({ actionLabel = 'Check actions', actionText, actionNote, batchDone, batchTotal, count }) {
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', sm: 'repeat(4, minmax(0, 1fr))', lg: 'repeat(8, minmax(0, 1fr))' }, gap: 1.25, mt: 3 }}>
      <Figure label={actionLabel} value={actionText}><Typography variant="caption" color="text.secondary" noWrap component="div">{actionNote || ' '}</Typography></Figure>
      <Figure label="Batches" value={`${batchDone} / ${batchTotal}`}><Box sx={{ mt: 0.75, display: 'flex' }}><Bar value={batchDone} total={batchTotal} /></Box></Figure>
      <Figure label="Checked rows" value={count?.checked ?? 0} hint={count?.filtered || count?.filteredTarget ? leftOutHint(count) : undefined} />
      {OUTCOME_LIST.map((key) => <Figure key={key} label={OUTCOME_SHORT[key]} value={count?.[key] ?? 0} color={count?.[key] ? OUTCOME_COLOR[key] : 'text.disabled'} hint={`${t(OUTCOME_LABEL[key])}: ${t(OUTCOME_WHAT[key])}`} />)}
    </Box>
  );
}

export const CheckExecDetail = observer(function CheckExecDetail({ id }) {
  const [data, setData] = useState(null);
  const [isStarting, setIsStarting] = useState(() => store.execStartingAt(id));
  // the id shown now: an answer of an id left meanwhile is dropped (a refresh reads the page left while
  // the page gone to is read, as after deriving an execution, and the larger answer comes last)
  const idShown = useRef(id);
  idShown.current = id;
  const load = async () => {
    const next = await store.call('check/exec/get', { id }).catch((error) => ({ error: error.message }));
    if (idShown.current !== id) return null;
    setData(next);
    return next;
  };
  useEffect(() => { setData(null); setIsStarting(store.execStartingAt(id)); }, [id]);
  useEffect(() => { load(); }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const isOngoing = data?.state === 'ongoing';
  useInterval(async () => {
    const next = await load();
    if ((next?.state === 'ongoing' || next?.state === 'complete') && isStarting) setIsStarting(false);
    if (next?.state !== 'ongoing' && isStarting && Date.now() - isStarting > 4000) { setIsStarting(false); store.refresh(); }
  }, 1000, isOngoing || Boolean(isStarting));
  // when a run ends, everything is read again once (the graph, the lists: its report is there)
  const [stateLast, setStateLast] = useState(null);
  useEffect(() => {
    if (!data || data.error) return;
    if ((data.state === 'ongoing' || data.state === 'complete') && isStarting) setIsStarting(false);
    if (stateLast === 'ongoing' && data.state !== 'ongoing') store.refresh();
    setStateLast(data.state);
  }, [data?.state]); // eslint-disable-line react-hooks/exhaustive-deps
  const path = `/check/exec/${id}`;
  if (!data) return <Page kind="check-exec" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="check-exec" title={id} lead={data.error} />;
  const isComplete = data.state === 'complete';
  // made by an earlier version of the tool: looked at, never run (its message where the state is said)
  const isEarlierVersion = Boolean(data.isEarlierVersion);
  const canRun = !isOngoing && !isComplete && !isStarting && !isEarlierVersion;
  const run = () => store.run('check-exec-run', async () => {
    setIsStarting(Date.now());
    try {
      await store.call('check/exec/run', { id });
      setTimeout(load, 400);
    } catch (error) {
      setIsStarting(false);
      await load();
      throw error;
    }
  });
  return (
    <Page kind="check-exec" path={path} status={checkExecStatusOf(data)} title={data.name} isExample={data.isExample} badge={<CheckExecStateChip exec={data} />} lead={isEarlierVersion ? earlierVersionText(t) : stateSentence(data)}
      action={<>
        <ActionButton icon={data.state === 'paused' ? <ReplayOutlined /> : <PlayArrowOutlined />} variant="contained" busyKey="check-exec-run" disabled={!canRun} disabledWhy={isEarlierVersion ? earlierVersionText(t) : t(isComplete ? 'It is complete: make a new execution of its plan to check again.' : isOngoing ? 'It is going already.' : 'It is starting.')} onClick={run}>{data.state === 'paused' ? 'Resume' : 'Run'}</ActionButton>
        <ActionButton icon={<PauseOutlined />} busyKey="check-exec-pause" disabled={!isOngoing || isEarlierVersion} disabledWhy={isEarlierVersion ? earlierVersionText(t) : t('It is not going: nothing to pause.')} onClick={() => store.run('check-exec-pause', () => store.call('check/exec/pause', { id }), 'Pausing: the batches going are given up and done again by the next run.')}>Pause</ActionButton>
        <CheckHandOnMenu packLabel="Its report…" packDetail="What it found so far, as a pack: to read elsewhere, or to keep" onPack={() => store.dialogOpen('check-report-export', { id, name: data.name })}
          folderWhy={isEarlierVersion ? earlierVersionText(t) : ''} onFolder={() => store.dialogOpen('check-run-folder', { exec: id, name: data.name })} />
        <ActionMenu label="More" icon={<MoreHoriz />} itemList={[
          { id: 'derive', label: 'Derive an execution…', icon: <CallSplitOutlined fontSize="small" />, detail: t('Some of the rows it checked, checked again'), disabled: Boolean(deriveWhy(data)), disabledWhy: deriveWhy(data) },
          ...(isApp() ? [{ id: 'folder', label: 'Show its folder', icon: <FolderOpenOutlined fontSize="small" /> }] : []),
          { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" />, isDividerBefore: true, disabled: isOngoing, disabledWhy: t('Pause it first.') },
        ]} onChoose={(item) => (item.id === 'folder' ? window.dmtApp.pathOpen(`${store.projectRoot}/${data.dir}`)
          : store.dialogOpen(item.id === 'derive' ? 'check-exec-derive' : 'check-exec-remove', { id, name: data.name }))} />
      </>}>
      <ExecBody data={data} id={id} isOngoing={isOngoing} />
    </Page>
  );
});

// The body of the page of an execution: of one here (live), or the execution as it was that a report
// file holds (reportKey: read only; its plan as the file holds it, or greyed out saying why: planWhy;
// its rows from the run folder the file carries)
export function ExecBody({ data, id, reportKey, planWhy = '', isOngoing = false }) {
  const { shownSet, chips: scopeChips } = useExecShown(id, data?.paramList, data?.from, data?.actionList);
  const path = `/check/exec/${id}`;
  const isComplete = data.state === 'complete';
  const progress = data.progress ?? {};
  const dialogOf = (param) => (reportKey ? { ...param, reportKey } : param);
  // the workers and the batches: two maps of one execution, their blocks of one size (BlockMapGroup)
  const workerSectionList = workerBlockMap(data.workerList ?? [], data.paramList, t);
  const batchSectionList = checkBlockMap(data.actionList.filter((one) => !shownSet || shownSet.has(one.id)), t, data.workerList);
  return (
    <>
      {data.problem && !data.isEarlierVersion && <Alert severity="error" sx={{ mt: 2 }}>{data.problem}</Alert>}
      {data.state === 'paused' && data.detail && <Alert severity={data.reason === 'crash' ? 'warning' : 'error'} sx={{ mt: 2, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{data.detail}</Alert>}
      <FigureRow actionText={`${progress.actionDone ?? 0} / ${progress.actionTotal ?? 0}`} actionNote={isComplete ? t('{count} of them clean', { count: data.actionCleanCount ?? 0 }) : ''}
        batchDone={progress.batchDone ?? 0} batchTotal={progress.batchTotal ?? 0} count={data.count} />
      <Section title={t('What it runs')} lead={t('The plan as it was when the execution was made, frozen into a resource of its own: its parameters, its actions, every table as it was defined then. It says which version of which plan it was made from, and follows none of it: a change of the plan, or a new reading, changes nothing of it.')}>
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1, alignItems: 'center' }}>
          {/* the plan it froze, read whole in a large dialog: not the plan, which may have changed since */}
          <FrozenPlanChip id={id} from={data.from} reportKey={reportKey} why={planWhy} />
          <DerivedFromChip derivedFrom={data.derivedFrom} />
          {(data.paramList ?? []).filter((one) => one.type === 'database').map((one) => (
            <Chip key={one.id} sx={{ pl: 0.5 }} label={<Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>{one.id}: <SaidLink path={`/database/${one.database}`} name={one.name} />{one.throughPath && <><Typography component="span" variant="inherit" color="text.secondary">{t('through')}</Typography><SaidLink path={one.throughPath} name={one.throughName} /></>}</Box>} />
          ))}
          <Typography variant="caption" color="text.secondary">{t('frozen {time}', { time: timeShort(data.timeFrozen) })} · {t('{size} rows per batch, at most {count} batches at once', { size: data.option?.batchSize ?? '', count: data.option?.maxConcurrency ?? '' })}</Typography>
        </Stack>
        {(data.leftOutList ?? []).filter((one) => !one.isDisabled && !one.isDerivedOut).length > 0 && (
          <Alert severity="warning" sx={{ mt: 1.5 }}>
            {t('{count} actions were left out when it was frozen: what they need was not found as expected.', { count: data.leftOutList.filter((one) => !one.isDisabled && !one.isDerivedOut).length })}
            {data.leftOutList.filter((one) => !one.isDisabled && !one.isDerivedOut).slice(0, 4).map((one) => <Box key={one.action} sx={{ fontSize: 12.5 }}>・{one.name}: {one.why}</Box>)}
          </Alert>
        )}
        {/* derived: the plan its parent froze, narrowed to the rows it checks again; the other actions are not in it */}
        {data.derivedFrom && (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1.25 }}>
            {t('The plan {exec} froze, narrowed to the rows it checks again: {rows} rows by {count} actions, each reading the set of its rows.', { exec: data.derivedFrom.execName, rows: data.derivedFrom.rowCount, count: data.derivedFrom.actionCount })}
            {(data.leftOutList ?? []).some((one) => one.isDerivedOut) ? ` ${t('{count} actions of the plan are not in it: they had nothing to check again, or were not chosen.', { count: data.leftOutList.filter((one) => one.isDerivedOut).length })}` : ''}
          </Typography>
        )}
      </Section>
      <BlockMapGroup sectionListList={[workerSectionList, batchSectionList]}>
      <WorkerSection data={data} sectionList={workerSectionList} isOngoing={isOngoing} isHeld={Boolean(reportKey)} />
      <Section title={t('Batches')} lead={t('A row per action: its status (where it is, then the rows read, the same and not the same of those of its table) and a block per batch in its state now. A table is cut into batches of ids when it is about to be checked; a block opens the rows of its batch.')} action={scopeChips}>
        <ScopeShownNote shownSet={shownSet} total={data.actionList.length} />
        <Card><CardContent>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>{t('Status counts: checked (same / with differences or issues) / total source rows')}</Typography>
          <BlockMap stateList={BATCH_STATE_LIST} sectionList={batchSectionList} columnTitle={CHECK_BLOCK_COLUMN} onBlockClick={(block, group) => store.dialogOpen('check-exec-batch', dialogOf({ id, action: group.id, batch: Number(block.id), name: group.label }))} />
        </CardContent></Card>
      </Section>
      </BlockMapGroup>
      <Section title={t('Check actions')} lead={t('Each action with the counts of its rows; a row opens its receipt: what it was asked, its batches, the columns that differ, its rows by outcome.')}>
        <ActionTable actionList={data.actionList.filter((one) => !shownSet || shownSet.has(one.id))}
          onOpen={(row) => store.dialogOpen('check-exec-action', dialogOf({ id, action: row.id }))}
          onExportExcel={(row) => store.dialogOpen('check-excel-export', dialogOf({ id, name: data.name, actionId: row.id }))} />
      </Section>
      {!reportKey && (
        <Section title={t('Report')} lead={t('The receipt of every action and their counts summed, written as an item of the workspace when the execution completes. A report of it as it is now is written as a file at any moment, complete or not: Export a report….')}>
          {data.hasReport
            ? <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}><ResourceLink path={`${path}/report`} /><ActionButton onClick={() => store.go(`${path}/report`)}>Open the report</ActionButton></Stack>
            : <Empty>{isComplete ? t('Its report is written when the run that completes it ends.') : t('Not complete yet: its report is kept when every action is done. What it found so far is above, and is written as a file as it is: Export a report….')}</Empty>}
        </Section>
      )}
      <ErrorSection errorList={data.errorList} />
      <RunSection runList={data.runList} />
      <LogSection logList={data.logList} />
    </>
  );
}

// The workers of the last run (doc/chk_impl.md#workers): a block each, by the database parameter it
// works for. A batch starts once it has a worker of each side, so these say why batches wait; a worker
// that does not answer is asked again, later each time. A block opens its connection
function WorkerSection({ data, sectionList, isOngoing, isHeld }) {
  const workerList = data.workerList ?? [];
  const waitList = isOngoing ? workerWaitList(workerList) : [];
  return (
    <Section title={t('Workers')} lead={t('The accounts the run works through, by database: a connection works for its database once at a time, or as many times as its parameter says; a pool with each of its connections. A batch starts once it has a worker of each database it reads.')}>
      {waitList.map((one) => (
        <Alert key={one.param} severity="warning" sx={{ mb: 1.25 }}>{t('No worker of {param} answers: the run waits, and asks again at {time}.', { param: one.param, time: timeShort(one.timeNextCheck) })}</Alert>
      ))}
      <Card><CardContent>
        {workerList.length
          ? <BlockMap stateList={WORKER_STATE_LIST} sectionList={sectionList} onBlockClick={(block) => block.connection && (!isHeld || store.graph.get(`/connection/${block.connection}`)) && store.go(`/connection/${block.connection}`)} />
          : <Typography variant="body2" color="text.secondary">{t('Not run yet: its workers are made when a run starts.')}</Typography>}
      </CardContent></Card>
    </Section>
  );
}


// ---------- forms

// the receipt of one action of an execution, or of one batch of it (batch): its rows are read from the
// run folder, of the outcomes chosen. Of a report read from a file (reportKey): the receipt its file
// holds, every row read from the run folder it carries when it holds the execution, else the first rows
// of each outcome the receipt carries
function useReceipt(id, action, reportKey) {
  const [receipt, setReceipt] = useState(null);
  useEffect(() => {
    setReceipt(null);
    const load = reportKey ? store.call('check/report/receipt', { key: reportKey, action }) : store.call('check/exec/receipt', { id, action });
    load.then(setReceipt).catch((error) => setReceipt({ error: error.message }));
  }, [id, action, reportKey]);
  return receipt;
}

// the rows of outcomes (outcomeList; []: every row) of an action, of one batch of it; more: side by side,
// a page of them ({ isSideBySide, limit, offset })
const rowLoadOf = (id, action, reportKey, receipt, batch = null) => {
  const param = { action, outcomeList: [], limit: 300, ...(batch === null ? {} : { batch }) };
  if (reportKey) return receipt?.isRowRead ? (outcomeList, more = {}) => store.call('check/report/outcome/list', { key: reportKey, ...param, outcomeList, ...more }) : undefined;
  return (outcomeList, more = {}) => store.call('check/exec/outcome/list', { id, ...param, outcomeList, ...more });
};

// one row of an action whole: read again now (an execution), or as the file of a report holds it
const rowReadOf = (id, action, reportKey) => (row) => (reportKey ? store.call('check/report/row', { key: reportKey, action, row }) : store.call('check/exec/row', { id, action, row }));

const CheckExecAction = observer(function CheckExecAction({ id, action, reportKey, onClose }) {
  const receipt = useReceipt(id, action, reportKey);
  // the rows of a report are those its file carries: one written without the execution has none to write
  const canExcel = receipt && !receipt.error && receipt.kind !== 'row-count' && (!reportKey || receipt.isRowRead);
  return (
    <DetailDialog title={receipt?.action?.name || t('Reading…')} width="xl" onClose={onClose}
      lead={reportKey && receipt && !receipt.error && !receipt.isRowRead ? t('The file of the report was written without the execution: the first rows of each outcome are what it holds.') : undefined}>
      {receipt?.error && <Alert severity="error">{receipt.error}</Alert>}
      {receipt && !receipt.error && (
        <ReceiptView receipt={receipt} rowLoad={rowLoadOf(id, action, reportKey, receipt)} rowRead={rowReadOf(id, action, reportKey)}
          onExportExcel={canExcel ? () => store.dialogOpen('check-excel-export', { ...(reportKey ? { reportKey } : { id }), actionId: action }) : undefined} />
      )}
    </DetailDialog>
  );
});

// one batch of an action: the same view, its rows and counts alone
const CheckExecBatch = observer(function CheckExecBatch({ id, action, batch, name, reportKey, onClose }) {
  const receipt = useReceipt(id, action, reportKey);
  return (
    <DetailDialog title={t('{name}: batch {index}', { name: name || receipt?.action?.name || '', index: batch + 1 })} width="xl" onClose={onClose}>
      {receipt?.error && <Alert severity="error">{receipt.error}</Alert>}
      {receipt && !receipt.error && <ReceiptView receipt={receipt} batch={batch} rowLoad={rowLoadOf(id, action, reportKey, receipt, batch)} rowRead={rowReadOf(id, action, reportKey)} />}
    </DetailDialog>
  );
});

function CheckExecRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the migration check execution {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="check-exec-remove" onClose={onClose}
      lead={t('The execution leaves the workspace with the plan it froze, its report and its run folder (the outcome of every row). A report written as a file stays where it was written, and is opened again by dropping it on the window.')}
      onAction={() => act('check-exec-remove', () => store.call('check/exec/remove', { id }), { go: '/check/exec' })} />
  );
}

export const checkExecDialogs = { 'check-exec-action': CheckExecAction, 'check-exec-batch': CheckExecBatch, 'check-exec-remove': CheckExecRemove, 'check-exec-derive': CheckExecDerive };
