// Check executions and their reports (doc/chk_impl_ui.md#the-page-of-an-execution): a check plan frozen
// and run. The page of an execution says its state and why, runs and pauses it, shows its batches as
// a map of blocks (a group per action, a block per batch, in its state), its workers as blocks too (a
// group per database parameter: free, at work, not answering), the counts of rows, and its actions as
// a list, each opening its receipt; while a run goes, it is read again every second.
// Complete, it holds its report: a page of its own under it (CheckReportDetail), read from the item
// the run wrote, with what it was made on and its export.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PauseOutlined from '@mui/icons-material/PauseOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import ReplayOutlined from '@mui/icons-material/ReplayOutlined';
import { isApp } from '../api.js';
import { ActionButton, ActionMenu, Bar, DataTable, DetailDialog, Empty, FormDialog, KeyValue, NameCell, Page, ResourceLink, Section, StatusChip, TwoLine, countPad, timeShort, useInterval } from '../components/index.jsx';
import { BlockMap } from '../components/BlockMap.jsx';
import { WORKER_STATE_LIST, workerBlockMap, workerWaitList } from '../blockmap/block-data.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { ACTION_KIND_LABEL, ACTION_STATE_LABEL, BATCH_STATE_LIST, OUTCOME_COLOR, OUTCOME_LABEL, OUTCOME_LIST, OUTCOME_SHORT, OUTCOME_WHAT, checkBlockMap, checkExecStateColor, checkExecStateWord, checkExecStatusOf, countText, planFromText } from './check-data.js';
import { ParamScopeChip, paramScopeHolderList, useScopeListByHolder } from './CheckPlan.jsx';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import { actionParamListOf, actionShownSetOf } from './check-data.js';
import { OutcomeTable, ReceiptView, leftOutHint } from './CheckReceipt.jsx';
import { act } from './dialog-act.js';

export const CheckExecStateChip = ({ exec }) => <StatusChip label={checkExecStateWord(exec, t)} color={checkExecStateColor(exec)} />;

// the plan an execution froze, as a badge: which version of which plan it was made from, opening the
// plan as it was frozen, read only, in a large dialog (never the plan, which may have changed since)
export function FrozenPlanChip({ id, from }) {
  return (
    <Chip clickable icon={<ArticleOutlined sx={{ fontSize: 18 }} />} onClick={() => store.dialogOpen('check-plan-read', { execId: id })}
      title={t('The plan as it was frozen, read only')}
      label={<Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>{t('Plan')}: {planFromText(from, t) || t('the plan it froze')}</Box>} />
  );
}

// what the state means, in a sentence
function stateSentence(exec) {
  if (exec.state === 'before') return t('Made, not run yet: the plan it froze is run batch by batch.');
  if (exec.state === 'ongoing') return t('A run is going: each table is cut into batches as it is about to be checked, and a batch starts once it has a worker of each database it reads.');
  if (exec.state === 'complete') return exec.isClean ? t('Complete: every row checked has its row in the target, the same.') : t('Complete: some rows are not in the target, or not the same. Its report says which.');
  return {
    crash: t('Paused: the run ended without saying so (the process was killed, the machine went down). Run goes on from where it was: a batch is done whole, or done again.'),
    failed: t('Paused: a batch failed as a whole after its attempts, or no worker of a database answered when the run started. Run goes on from where it was.'),
  }[exec.reason] ?? t('Paused by a person: the batches going were given up and are done again by the next run.');
}

// the report written as a file of the workspace, then shown: its folder in the app, a download in a browser
export const reportExport = (id, format) => store.run(`check-export:${format}`, async () => {
  const out = await store.call('check/exec/export', { id, format });
  if (isApp()) window.dmtApp.pathOpen(`${store.projectRoot}/${out.dir}`);
  else if (out.text) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([out.text], { type: format === 'json' ? 'application/json' : 'text/yaml' }));
    link.download = out.fileName;
    link.click();
    URL.revokeObjectURL(link.href);
  }
  return out;
}, (out) => t('Written: {file}', { file: `${out.dir}/${out.fileName}` }));

const ExportMenu = ({ id }) => (
  <ActionMenu label="Export the report" icon={<FileDownloadOutlined />} itemList={[{ id: 'json', label: 'Export as JSON' }, { id: 'yaml', label: 'Export as YAML' }]} onChoose={(item) => reportExport(id, item.id)} />
);

export const CheckExecList = observer(function CheckExecList() {
  return (
    <Page kind="check-exec" title={t('Check executions')}
      lead={t('A check plan frozen and run, batch by batch: paused at any moment and run again until it is complete. What it found is the outcome of every row, summed in its report. To check again, run the plan again: a new execution.')}>
      <Section>
        <DataTable tableId="check-exec" rowList={store.listShown(store.checkExecList)} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/check/exec/${row.id}`)} empty="No check execution yet: run a check plan."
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
            { key: 'plan', title: 'Made from', render: (row) => <Typography variant="body2" sx={{ fontSize: 13 }}>{planFromText(row.from, t)}</Typography> },
            { key: 'timeCreated', title: 'Made', isNoWrap: true, render: (row) => timeShort(row.timeCreated) },
          ]} />
      </Section>
    </Page>
  );
});

// the actions of an execution or of a report as a list: a row opens the receipt of its action
function ActionTable({ actionList, onOpen }) {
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
function useExecShown(execId, paramList, from, actionList) {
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
function ScopeShownNote({ shownSet, total }) {
  if (!shownSet) return null;
  return (
    <Typography variant="body2" color="text.secondary" sx={{ mb: 1.25 }}>
      {shownSet.size ? t('{count} of {total} actions shown: those whose tables are in the scopes chosen. The figures at the top are of the whole execution.', { count: shownSet.size, total })
        : t('None of its {total} actions has its tables in the scopes chosen. The figures at the top are of the whole execution.', { total })}
    </Typography>
  );
}

function FigureRow({ actionLabel = 'Actions', actionText, actionNote, batchDone, batchTotal, count }) {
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
  const [isStarting, setIsStarting] = useState(false);
  const load = async () => {
    const next = await store.call('check/exec/get', { id }).catch((error) => ({ error: error.message }));
    setData(next);
    return next;
  };
  useEffect(() => { setData(null); }, [id]);
  useEffect(() => { load(); }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const isOngoing = data?.state === 'ongoing';
  useInterval(async () => {
    const next = await load();
    if (next?.state === 'ongoing' && isStarting) setIsStarting(false);
    if (next?.state !== 'ongoing' && isStarting && Date.now() - isStarting > 4000) { setIsStarting(false); store.refresh(); }
  }, 1000, isOngoing || Boolean(isStarting));
  // when a run ends, everything is read again once (the graph, the lists: its report is there)
  const [stateLast, setStateLast] = useState(null);
  useEffect(() => {
    if (!data || data.error) return;
    if (stateLast === 'ongoing' && data.state !== 'ongoing') store.refresh();
    setStateLast(data.state);
  }, [data?.state]); // eslint-disable-line react-hooks/exhaustive-deps
  const { shownSet, chips: scopeChips } = useExecShown(id, data?.paramList, data?.from, data?.actionList);
  const path = `/check/exec/${id}`;
  if (!data) return <Page kind="check-exec" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="check-exec" title={id} lead={data.error} />;
  const isComplete = data.state === 'complete';
  const canRun = !isOngoing && !isComplete && !isStarting;
  const run = () => store.run('check-exec-run', async () => {
    await store.call('check/exec/run', { id });
    setIsStarting(Date.now());
    setTimeout(load, 400);
  });
  const progress = data.progress ?? {};
  return (
    <Page kind="check-exec" path={path} status={checkExecStatusOf(data)} title={data.name} isExample={data.isExample} badge={<CheckExecStateChip exec={data} />} lead={stateSentence(data)}
      action={<>
        <ActionButton icon={data.state === 'paused' ? <ReplayOutlined /> : <PlayArrowOutlined />} variant="contained" busyKey="check-exec-run" disabled={!canRun} disabledWhy={t(isComplete ? 'It is complete: make a new execution of its plan to check again.' : isOngoing ? 'It is going already.' : 'It is starting.')} onClick={run}>{data.state === 'paused' ? 'Resume' : 'Run'}</ActionButton>
        <ActionButton icon={<PauseOutlined />} busyKey="check-exec-pause" disabled={!isOngoing} disabledWhy={t('It is not going: nothing to pause.')} onClick={() => store.run('check-exec-pause', () => store.call('check/exec/pause', { id }), 'Pausing: the batches going are given up and done again by the next run.')}>Pause</ActionButton>
        <ExportMenu id={id} />
        {isApp() && <ActionButton icon={<FolderOpenOutlined />} onClick={() => window.dmtApp.pathOpen(`${store.projectRoot}/${data.dir}`)}>Folder</ActionButton>}
        <ActionMenu label="More" icon={<MoreHoriz />} disabled={isOngoing} disabledWhy={t('Pause it first.')} itemList={[{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]} onChoose={() => store.dialogOpen('check-exec-remove', { id, name: data.name })} />
      </>}>
      {data.problem && <Alert severity="error" sx={{ mt: 2 }}>{data.problem}</Alert>}
      {data.state === 'paused' && data.detail && <Alert severity={data.reason === 'crash' ? 'warning' : 'error'} sx={{ mt: 2, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{data.detail}</Alert>}
      <FigureRow actionText={`${progress.actionDone ?? 0} / ${progress.actionTotal ?? 0}`} actionNote={isComplete ? t('{count} of them clean', { count: data.actionCleanCount ?? 0 }) : ''}
        batchDone={progress.batchDone ?? 0} batchTotal={progress.batchTotal ?? 0} count={data.count} />
      <Section title={t('What it runs')} lead={t('The plan as it was when the execution was made, frozen into a resource of its own: its parameters, its actions, every table as it was defined then. It says which version of which plan it was made from, and follows none of it: a change of the plan, or a new reading, changes nothing of it.')}>
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1, alignItems: 'center' }}>
          {/* the plan it froze, read whole in a large dialog: not the plan, which may have changed since */}
          <FrozenPlanChip id={id} from={data.from} />
          {(data.paramList ?? []).filter((one) => one.type === 'database').map((one) => (
            <Chip key={one.id} sx={{ pl: 0.5 }} label={<Box sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}>{one.id}: <ResourceLink path={`/database/${one.database}`} />{one.throughPath && <><Typography component="span" variant="inherit" color="text.secondary">{t('through')}</Typography><ResourceLink path={one.throughPath} /></>}</Box>} />
          ))}
          <Typography variant="caption" color="text.secondary">{t('frozen {time}', { time: timeShort(data.timeFrozen) })} · {t('{size} rows per batch, at most {count} batches at once', { size: data.option?.batchSize ?? '', count: data.option?.maxConcurrency ?? '' })}</Typography>
        </Stack>
        {(data.leftOutList ?? []).filter((one) => !one.isDisabled).length > 0 && (
          <Alert severity="warning" sx={{ mt: 1.5 }}>
            {t('{count} actions were left out when it was frozen: what they need was not found as expected.', { count: data.leftOutList.filter((one) => !one.isDisabled).length })}
            {data.leftOutList.filter((one) => !one.isDisabled).slice(0, 4).map((one) => <Box key={one.action} sx={{ fontSize: 12.5 }}>・{one.name}: {one.why}</Box>)}
          </Alert>
        )}
      </Section>
      <WorkerSection data={data} isOngoing={isOngoing} />
      <Section title={t('Batches')} lead={t('A block per batch, by action, in its state now: a table is cut into batches of ids when it is about to be checked. A block opens the rows of its batch.')} action={scopeChips}>
        <ScopeShownNote shownSet={shownSet} total={data.actionList.length} />
        <Card><CardContent>
          <BlockMap stateList={BATCH_STATE_LIST} sectionList={checkBlockMap(data.actionList.filter((one) => !shownSet || shownSet.has(one.id)), t)} onBlockClick={(block, group) => store.dialogOpen('check-exec-batch', { id, action: group.id, batch: Number(block.id), name: group.label })} />
        </CardContent></Card>
      </Section>
      <Section title={t('Actions')} lead={t('Each action with the counts of its rows; a row opens its receipt: what it was asked, its batches, the columns that differ, its rows by outcome.')}>
        <ActionTable actionList={data.actionList.filter((one) => !shownSet || shownSet.has(one.id))} onOpen={(row) => store.dialogOpen('check-exec-action', { id, action: row.id })} />
      </Section>
      <Section title={t('Report')} lead={t('The receipt of every action and their counts summed, written as an item of the workspace when the execution completes.')}>
        {data.hasReport
          ? <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}><ResourceLink path={`${path}/report`} /><ActionButton onClick={() => store.go(`${path}/report`)}>Open the report</ActionButton></Stack>
          : <Empty>{t('Not complete yet: its report is written when every action is done. What it found so far is above, and can be exported as it is.')}</Empty>}
      </Section>
      <Section title={t('Runs')}>
        <DataTable rowList={(data.runList || []).map((one, index) => ({ ...one, index: index + 1 }))} rowKey={(row) => row.runId} empty="No run yet."
          columnList={[{ key: 'index', title: 'Run', isNum: true }, { key: 'timeStart', title: 'Started', isNoWrap: true, render: (row) => timeShort(row.timeStart) },
            { key: 'timeEnd', title: 'Ended', isNoWrap: true, render: (row) => timeShort(row.timeEnd) },
            { key: 'reason', title: 'How it ended', isNoWrap: true, render: (row) => <StatusChip status={row.reason || 'running'} label={runEndWord(row.reason)} /> },
            { key: 'request', title: 'Requests', isNum: true, render: (row) => Object.values(row.stat || {}).reduce((sum, one) => sum + (one.request || 0), 0) || '' },
            { key: 'error', title: 'Error', render: (row) => <Typography variant="body2" component="span" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>{row.error ? String(row.error).split('\n')[0].slice(0, 200) : ''}</Typography> }]} />
      </Section>
    </Page>
  );
});

// The workers of the last run (doc/chk_impl.md#workers): a block each, by the database parameter it
// works for. A batch starts once it has a worker of each side, so these say why batches wait; a worker
// that does not answer is asked again, later each time. A block opens its connection
function WorkerSection({ data, isOngoing }) {
  const workerList = data.workerList ?? [];
  const waitList = isOngoing ? workerWaitList(workerList) : [];
  return (
    <Section title={t('Workers')} lead={t('The accounts the run works through, by database: a connection works for its database once at a time, or as many times as its parameter says; a pool with each of its connections. A batch starts once it has a worker of each database it reads.')}>
      {waitList.map((one) => (
        <Alert key={one.param} severity="warning" sx={{ mb: 1.25 }}>{t('No worker of {param} answers: the run waits, and asks again at {time}.', { param: one.param, time: timeShort(one.timeNextCheck) })}</Alert>
      ))}
      <Card><CardContent>
        {workerList.length
          ? <BlockMap stateList={WORKER_STATE_LIST} sectionList={workerBlockMap(workerList, data.paramList, t)} size={18} onBlockClick={(block) => block.connection && store.go(`/connection/${block.connection}`)} />
          : <Typography variant="body2" color="text.secondary">{t('Not run yet: its workers are made when a run starts.')}</Typography>}
      </CardContent></Card>
    </Section>
  );
}

const RUN_END_WORD = { completed: 'every action done', paused: 'paused', stopped: 'paused', failed: 'a batch failed', interrupted: 'crashed' };
const runEndWord = (reason) => t(RUN_END_WORD[reason] ?? (reason || 'going'));

// ---------- the report: an item under its execution, once it is complete

export const CheckReportDetail = observer(function CheckReportDetail({ id }) {
  const [report, setReport] = useState(null);
  useEffect(() => { setReport(null); store.call('check/exec/report', { id }).then(setReport).catch((error) => setReport({ error: error.message })); }, [id, store.refreshCount]);
  // the receipts as the lists draw them, narrowed as the execution's page is (the same remembered scopes)
  const receiptList = useMemo(() => (report?.actionList ?? []).map((one) => ({ ...one, id: one.action.id, name: one.action.name })), [report]);
  const { shownSet, chips: scopeChips } = useExecShown(id, report?.paramList, report?.from, receiptList);
  const path = `/check/exec/${id}/report`;
  if (!report) return <Page kind="check-report" title={t('Report')} lead={t('Reading…')} />;
  if (report.error) return <Page kind="check-report" title={t('Report')} lead={report.error} />;
  const notClean = report.actionCount - report.actionCleanCount;
  return (
    <Page kind="check-report" status={report.isClean ? 'completed' : 'warning'} title={t('Report of {name}', { name: report.exec?.name ?? id })}
      badge={report.isLive ? <StatusChip status="pending" label="not complete yet" /> : <StatusChip status={report.isClean ? 'done' : 'warning'} label={report.isClean ? 'clean' : 'not clean'} />}
      lead={report.isLive ? t('The execution is not complete: this is what it found so far, not kept as an item yet.')
        : report.isClean ? t('Every action is clean: every row checked has its row in the target, the same.') : t('{count} of {total} actions are not clean: rows missing in the target, or not the same.', { count: notClean, total: report.actionCount })}
      action={<><ActionButton icon={<FileDownloadOutlined />} variant="contained" busyKey="check-export:json" onClick={() => reportExport(id, 'json')}>Export as JSON</ActionButton>
        <ActionButton icon={<FileDownloadOutlined />} busyKey="check-export:yaml" onClick={() => reportExport(id, 'yaml')}>Export as YAML</ActionButton></>}>
      <FigureRow actionLabel="Actions" actionText={`${report.actionCount}`} actionNote={t('{count} of them clean', { count: report.actionCleanCount ?? 0 })}
        batchDone={(report.actionList ?? []).reduce((sum, one) => sum + (one.batchList ?? []).filter((batch) => batch.state === 'done').length, 0)} batchTotal={report.batchCount ?? 0} count={report.count} />
      <Section title={t('What it was made on')}>
        <KeyValue item={[
          ['Execution', <ResourceLink key="exec" path={`/check/exec/${id}`} />],
          ['Plan', <FrozenPlanChip key="plan" id={id} from={report.from} />],
          ['Run time', report.timeStart ? `${timeShort(report.timeStart)} – ${timeShort(report.timeEnd)}` : ''],
          ['Report written', timeShort(report.time)],
          ...(report.paramList ?? []).filter((one) => one.type === 'database').map((one) => [`${one.id}`, <Box key={one.id} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
            <ResourceLink path={`/database/${one.database}`} />
            <Typography component="span" variant="body2" color="text.secondary">{[one.throughName ? t('through {name}', { name: one.throughName }) : '', one.reading?.time ? t('as read {time}', { time: timeShort(one.reading.time) }) : ''].filter(Boolean).join(' · ')}</Typography>
          </Box>]),
          ['Batches', t('{count} batches of up to {size} rows', { count: report.batchCount ?? 0, size: report.option?.batchSize ?? '' })],
        ]} />
      </Section>
      <Section title={t('By action')} lead={t('The receipt of each action: a row opens it.')} action={scopeChips}>
        <ScopeShownNote shownSet={shownSet} total={receiptList.length} />
        <ActionTable actionList={receiptList.filter((one) => !shownSet || shownSet.has(one.id))} onOpen={(row) => store.dialogOpen('check-exec-action', { id, action: row.id })} />
      </Section>
      <Section title={t('Batches')}>
        <Card><CardContent>
          <BlockMap stateList={BATCH_STATE_LIST} sectionList={checkBlockMap(receiptList.filter((one) => !shownSet || shownSet.has(one.id)), t)}
            onBlockClick={(block, group) => store.dialogOpen('check-exec-batch', { id, action: group.id, batch: Number(block.id), name: group.label })} />
        </CardContent></Card>
      </Section>
      <Typography variant="caption" color="text.disabled" component="div" sx={{ mt: 3 }}>{path} · {report.format}{report.versionId ? ` · ${report.versionId}` : ''}</Typography>
    </Page>
  );
});

// ---------- forms

// the receipt of one action of an execution: its rows are read from the run folder, outcome by outcome
const CheckExecAction = observer(function CheckExecAction({ id, action, onClose }) {
  const [receipt, setReceipt] = useState(null);
  useEffect(() => { store.call('check/exec/receipt', { id, action }).then(setReceipt).catch((error) => setReceipt({ error: error.message })); }, [id, action]);
  return (
    <DetailDialog title={receipt?.action?.name ?? t('Reading…')} width="lg" onClose={onClose}>
      {receipt?.error && <Alert severity="error">{receipt.error}</Alert>}
      {receipt && !receipt.error && <ReceiptView receipt={receipt} outcomeLoad={(outcome) => store.call('check/exec/outcome/list', { id, action, outcome, limit: 300 })} />}
    </DetailDialog>
  );
});

// the rows of one batch, by outcome
function CheckExecBatch({ id, action, batch, name, onClose }) {
  const [outcome, setOutcome] = useState('');
  const [loaded, setLoaded] = useState(null);
  useEffect(() => {
    setLoaded(null);
    store.call('check/exec/outcome/list', { id, action, batch, ...(outcome ? { outcome } : {}), limit: 300 }).then(setLoaded).catch(() => setLoaded({ outcomeList: [], total: 0 }));
  }, [id, action, batch, outcome]);
  const count = {};
  for (const row of loaded?.outcomeList ?? []) count[row.outcome] = (count[row.outcome] ?? 0) + 1;
  return (
    <DetailDialog title={t('{name}: batch {index}', { name, index: batch + 1 })} width="lg" onClose={onClose}>
      <Stack direction="row" spacing={0.75} sx={{ flexWrap: 'wrap', rowGap: 0.75, flex: 'none' }}>
        <Chip size="small" label={t('All')} color={outcome === '' ? 'primary' : 'default'} onClick={() => setOutcome('')} />
        {OUTCOME_LIST.map((one) => <Chip key={one} size="small" label={t(OUTCOME_LABEL[one])} color={outcome === one ? 'primary' : 'default'} variant={outcome === one ? 'filled' : 'outlined'} onClick={() => setOutcome(one)} />)}
      </Stack>
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
        {loaded && outcome === '' ? (
          loaded.outcomeList.length === 0 ? <Empty>{t('No row: the batch is not done yet, or holds none.')}</Empty> : (
            <Box>
              <DataTable rowList={loaded.outcomeList} rowKey={(row) => row.id}
                columnList={[{ key: 'id', title: 'Row of the source', isNoWrap: true, render: (row) => <Typography component="span" sx={{ fontSize: 12.5 }}>{row.id}</Typography> },
                  { key: 'outcome', title: 'Outcome', isNoWrap: true, render: (row) => <Typography component="span" variant="body2" sx={{ color: OUTCOME_COLOR[row.outcome] }}>{t(OUTCOME_LABEL[row.outcome] ?? row.outcome)}</Typography> },
                  { key: 'detail', title: 'Detail', render: (row) => <OutcomeDetail row={row} /> }]} />
              {loaded.total > loaded.outcomeList.length && <Typography variant="caption" color="text.secondary">{t('The first {count} of {total}.', { count: loaded.outcomeList.length, total: loaded.total })}</Typography>}
            </Box>
          )
        ) : <OutcomeTable rowList={loaded?.outcomeList} total={loaded?.total ?? 0} outcome={outcome} />}
      </Box>
    </DetailDialog>
  );
}

function OutcomeDetail({ row }) {
  const text = row.reason ?? (row.outcome === 'ambiguous' ? t('{count} rows of the target have the key {key}', { count: row.targetCount ?? 0, key: row.key ?? '' }) : row.outcome === 'missing' && row.key ? t('no row of the target has the key {key}', { key: row.key }) : '');
  if (row.diff?.length) return <Typography variant="body2" component="span" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>{row.diff.map((one) => `${one.column}: ${one.expected ?? one.source ?? '–'} / ${one.target ?? '–'}`).join(' · ')}</Typography>;
  return <Typography variant="body2" component="span" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>{text}</Typography>;
}

function CheckExecRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the check execution {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="check-exec-remove" onClose={onClose}
      lead={t('The execution leaves the workspace with the plan it froze, its report and its run folder (the outcome of every row). A report exported as a file stays where it was written.')}
      onAction={() => act('check-exec-remove', () => store.call('check/exec/remove', { id }), { go: '/check/exec' })} />
  );
}

export const checkExecDialogs = { 'check-exec-action': CheckExecAction, 'check-exec-batch': CheckExecBatch, 'check-exec-remove': CheckExecRemove };
