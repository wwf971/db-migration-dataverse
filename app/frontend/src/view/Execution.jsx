// Executions: run, paused, resumed, stopped, step by step or a phase at a time; their progress read
// from the journal while they run, their dead letters and report; the verifications made on them.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Divider from '@mui/material/Divider';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import PauseOutlined from '@mui/icons-material/PauseOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import ReplayOutlined from '@mui/icons-material/ReplayOutlined';
import SkipNextOutlined from '@mui/icons-material/SkipNextOutlined';
import StopOutlined from '@mui/icons-material/StopOutlined';
import RedoOutlined from '@mui/icons-material/RedoOutlined';
import VerifiedOutlined from '@mui/icons-material/VerifiedOutlined';
import { isApp } from '../api.js';
import { ActionButton, Bar, COMPACT_FIELD_SX, DataTable, KeyValue, Page, Section, SelectField, StatusChip, timeShort, useInterval } from '../components/index.jsx';
import Chip from '@mui/material/Chip';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { BlockMap } from '../components/BlockMap.jsx';
import { TASK_STATE_LIST, executionBlockMap, verificationBlockMap } from '../blockmap/block-data.js';
import { ResourceIcon, ResourceLink } from '../components/index.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';

const RESUMABLE = new Set(['created', 'paused', 'interrupted', 'stopped', 'failed']);
const BAR_COLOR = { done: 'success', failed: 'error', running: 'info' };

export const ExecutionList = observer(function ExecutionList() {
  return (
    <Page kind="execution" title={t('Executions')}
      lead={t('An execution runs one plan, a locked copy of it in its own folder, with a journal of everything it did: it can be paused, stopped, killed, and resumed from where the journal says it was.')}
      action={<ActionButton icon={<AddOutlined />} variant="contained" onClick={() => store.dialogOpen('execution-create')}>{t('New execution')}</ActionButton>}>
      <Section>
        <DataTable tableId="execution" rowList={store.executionList} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/execution/${row.id}`)} empty={t('No execution yet: make one from a plan.')}
          columnList={[{ key: 'name', title: 'Execution' }, { key: 'status', title: 'Status', render: (row) => <StatusChip status={row.status} /> },
            { key: 'progress', title: 'Steps', render: (row) => (
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 160 }}>
                <Bar value={row.progress?.stepDone || 0} total={row.progress?.stepTotal || 1} color={row.status === 'completed' ? 'success' : 'primary'} />
                <Typography variant="body2">{row.progress?.stepDone}/{row.progress?.stepTotal}</Typography>
              </Stack>) },
            { key: 'runCount', title: 'Runs', isNum: true }, { key: 'plan', title: 'Made from', render: (row) => (row.plan?.id && store.graph.get(`/plan/${row.plan.id}`) ? <ResourceLink path={`/plan/${row.plan.id}`} /> : row.plan?.name) }, { key: 'timeCreated', title: 'Created', render: (row) => timeShort(row.timeCreated) }]} />
      </Section>
    </Page>
  );
});

function stepStat(step) {
  const stat = step.stat || {};
  if (step.kind === 'load' || step.kind === 'fixup') return stat.rowCount !== undefined ? `${stat.success} / ${stat.rowCount} written${stat.dlq ? `, ${stat.dlq} dead letters` : ''}` : step.rowDone ? `${step.rowDone} rows so far` : '';
  if (step.kind === 'extract') return stat.rowCount !== undefined ? `${stat.rowCount} rows in ${stat.batchCount} batches` : step.rowDone ? `${step.rowDone} rows so far` : '';
  if (step.kind === 'idmap') return stat.mapped !== undefined ? `${stat.mapped} mapped${stat.missing ? `, ${stat.missing} not found` : ''}` : '';
  return '';
}

const EVENT_SHOWN = new Set(['run-start', 'run-end', 'run-interrupted', 'step-start', 'step-done', 'step-fail', 'task-fail', 'run-pause-request', 'run-stop-request', 'breakpoint', 'note']);

function PhaseCard({ phase }) {
  const done = phase.stepList.filter((s) => s.status === 'done').length;
  return (
    <Card>
      <CardContent sx={{ py: 1.25, '&:last-child': { pb: 1.25 } }}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: phase.stepList.length ? 0.75 : 0 }}>
          <Typography variant="subtitle2" sx={{ minWidth: 70 }}>{phase.id}</Typography>
          <Box sx={{ width: 160, display: 'flex' }}><Bar value={done} total={phase.stepList.length || 1} color={done === phase.stepList.length ? 'success' : 'primary'} /></Box>
          <Typography variant="body2" color="text.secondary">{done}/{phase.stepList.length}</Typography>
        </Stack>
        {phase.stepList.map((step) => (
          <Box key={step.id}>
            <Divider />
            <Box sx={{ display: 'grid', gridTemplateColumns: 'minmax(0, 2fr) 104px 170px minmax(0, 2fr)', gap: 1.25, alignItems: 'center', py: 0.6 }}>
              <Typography variant="body2" noWrap title={step.id}>{step.id}</Typography>
              <Box><StatusChip status={step.status} /></Box>
              <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
                <Bar value={step.taskDone} total={step.taskTotal || 1} color={BAR_COLOR[step.status] || 'primary'} />
                <Typography variant="caption" color="text.secondary" noWrap>{step.taskDone}/{step.taskTotal}{step.taskRunning ? ` (${step.taskRunning} on)` : ''}</Typography>
              </Stack>
              <Typography variant="body2" color={step.error ? 'error' : 'text.primary'}>{step.error || stepStat(step)}</Typography>
            </Box>
          </Box>
        ))}
      </CardContent>
    </Card>
  );
}

export const ExecutionDetail = observer(function ExecutionDetail({ id }) {
  const [data, setData] = useState(null);
  const [eventList, setEventList] = useState([]);
  const [dlq, setDlq] = useState([]);
  const [untilPhase, setUntilPhase] = useState('');
  const [isStarting, setIsStarting] = useState(false);
  const load = async () => {
    const next = await store.call('execution/get', { id }).catch((error) => ({ error: error.message }));
    setData(next);
    const event = await store.call('execution/event/list', { id, since: 0, limit: 100000 }).catch(() => ({ eventList: [] }));
    setEventList(event.eventList.filter((one) => EVENT_SHOWN.has(one.type)).slice(-80).reverse());
    if (next.status !== 'running') setDlq((await store.call('execution/dlq', { id, limit: 200 }).catch(() => ({ dlqList: [] }))).dlqList);
    return next;
  };
  useEffect(() => { setData(null); }, [id]);
  useEffect(() => { load(); }, [id, store.refreshCount]);
  const isRunning = data?.status === 'running';
  useInterval(async () => {
    const next = await load();
    if (next?.status !== 'running') { setIsStarting(false); store.refresh(); }
  }, 1000, isRunning || isStarting);
  if (!data) return <Page kind="execution" title={store.graph.get(`/execution/${id}`)?.label ?? id} lead={t('Reading…')} />;
  if (data.error) return <Page kind="execution" title={id} lead={data.error} />;
  const run = (scope) => store.run('run', async () => {
    await store.call('execution/run', { id, ...scope });
    setIsStarting(true);
    setTimeout(load, 400);
  });
  const phaseIdList = (data.phaseList || []).map((phase) => phase.id);
  const canRun = RESUMABLE.has(data.status) && !isStarting;
  return (
    <Page kind="execution" path={`/execution/${id}`} status={data.status} title={data.name} badge={<StatusChip status={data.status} />}
      lead={t('Runs its own copy of the plan {plan}, frozen when the execution was made (hash {hash}). {done} of {total} steps done, {runs} runs.', { plan: data.plan?.name, hash: String(data.plan?.hash).slice(0, 12), done: data.progress?.stepDone, total: data.progress?.stepTotal, runs: data.runCount })}
      action={isApp() && <ActionButton icon={<FolderOpenOutlined />} onClick={() => window.dmtApp.pathOpen(data.dir)}>{t('Folder')}</ActionButton>}>
      <Section title={t('Run')}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
          <ActionButton icon={data.status === 'created' ? <PlayArrowOutlined /> : <ReplayOutlined />} variant="contained" busyKey="run" disabled={!canRun} onClick={() => run({})}>{data.status === 'created' ? 'Run' : 'Resume'}</ActionButton>
          <ActionButton icon={<RedoOutlined />} disabled={!canRun} onClick={() => run({ stepLimit: 1 })} title={t('start one more step, then pause')}>{t('Next step')}</ActionButton>
          <SelectField isCompact label={t('until the phase…')} value={untilPhase} onChange={setUntilPhase} optionList={phaseIdList.map((one) => ({ value: one, label: one }))} sx={{ width: 170 }} />
          <ActionButton icon={<SkipNextOutlined />} disabled={!canRun || !untilPhase} onClick={() => run({ untilPhase })}>{t('Run until it')}</ActionButton>
          <Box sx={{ width: 12 }} />
          <ActionButton icon={<PauseOutlined />} busyKey="pause" disabled={!isRunning} onClick={() => store.run('pause', () => store.call('execution/pause', { id }), 'Pausing: the tasks in flight finish.')}>{t('Pause')}</ActionButton>
          <ActionButton icon={<StopOutlined />} color="error" busyKey="stop" disabled={!isRunning} onClick={() => store.run('stop', () => store.call('execution/stop', { id }), 'Stopping: what is not finished is done again on resume.')}>{t('Stop')}</ActionButton>
        </Stack>
        {data.parallel && (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1, mt: 1.5 }}>
            {['source', 'target'].map((side) => {
              const one = data.parallel.sideBy[side];
              const database = store.databaseList.find((db) => db.id === one.database);
              return (
                <Chip key={side} icon={<ResourceIcon kind={one.pool ? 'pool' : 'connection'} size={18} />} sx={{ pl: 0.5 }} onClick={() => store.go(one.pool ? `/pool/${one.pool}` : one.connection ? `/connection/${one.connection}` : `/database/${one.database}`)}
                  label={one.pool ? t('{database} through the pool {pool}: {count} accounts', { database: database?.name ?? t(side), pool: one.poolName, count: one.connectionCount }) : t('{database} through one connection', { database: database?.name ?? t(side) })} />
              );
            })}
            <Chip label={t('{count} tasks at once', { count: data.parallel.taskAtOnce })} />
            <ActionButton icon={<TuneOutlined />} disabled={isRunning || isStarting} onClick={() => store.dialogOpen('execution-parallel', { id })}>{t('Parallelism')}</ActionButton>
          </Stack>
        )}
        {data.status === 'interrupted' && <Alert severity="error" sx={{ mt: 1.5 }}>The last run ended without saying so (the process was killed, or the machine went down). Resume goes on from the journal: what was started and not journaled as done is done again.</Alert>}
      </Section>
      <Section title={t('Tasks')} lead={t('Each block is a task of a step: a range read from the source, a batch written to the target. Its look says its state, as it is now.')}>
        <Card><CardContent>
          <BlockMap stateList={TASK_STATE_LIST} sectionList={executionBlockMap(data, stepStat)} />
        </CardContent></Card>
      </Section>
      <Section title={t('Phases and steps')}>
        <Stack spacing={1.5}>{(data.phaseList || []).map((phase) => <PhaseCard key={phase.id} phase={phase} />)}</Stack>
      </Section>
      <VerificationSection execution={data} />
      <Section title={t('Dead letters')} lead={t('Rows refused, by the target or by an operator of the plan, with the reason. Fix them at the source, then make another execution.')}>
        <DataTable rowList={dlq} empty={isRunning ? 'Read once the run ends.' : 'None.'}
          columnList={[{ key: 'stepId', title: 'Step' }, { key: 'batch', title: 'Batch' }, { key: 'sourceId', title: 'Source row' }, { key: 'error', title: 'Reason' }]} />
      </Section>
      <Section title={t('Runs')}>
        <DataTable rowList={data.runList || []} rowKey={(row) => row.runId}
          columnList={[{ key: 'runId', title: 'Run' }, { key: 'timeStart', title: 'Started', render: (row) => timeShort(row.timeStart) }, { key: 'timeEnd', title: 'Ended', render: (row) => timeShort(row.timeEnd) },
            { key: 'reason', title: 'How it ended', render: (row) => <StatusChip status={row.reason || 'running'} /> }, { key: 'pid', title: 'Process', isNum: true }]} />
      </Section>
      <Section title={t('Journal')} lead={t('The latest events, newest first (every event is in journal.jsonl of the execution).')}>
        <DataTable rowList={eventList} columnList={[{ key: 'time', title: 'Time', render: (row) => timeShort(row.time) }, { key: 'type', title: 'Event' },
          { key: 'what', title: '', render: (row) => (
            <Typography variant="body2" component="span">
              {row.stepId || ''}{row.taskId ? ` / ${row.taskId}` : ''} {row.reason || ''} {row.text || ''}
              {row.error && <Typography component="span" variant="body2" color="error"> {String(row.error).slice(0, 200)}</Typography>}
            </Typography>) }]} />
      </Section>
    </Page>
  );
});

const VerificationSection = observer(function VerificationSection({ execution }) {
  const [rate, setRate] = useState('1');
  return (
    <Section title={t('Verifications')} lead={t('A verification reads back what the execution wrote and compares it, row by row, with what the plan computes again from the rows read from the source; and checks that every row read has a result.')}
      action={<>
        <TextField value={rate} onChange={(e) => setRate(e.target.value)} sx={{ width: 96, ...COMPACT_FIELD_SX }} title={t('the share of the rows read back (sampleRate)')}
          slotProps={{ input: { startAdornment: <Typography variant="caption" color="text.secondary" sx={{ mr: 0.75 }}>{t('sample')}</Typography> } }} />
        <ActionButton icon={<AddOutlined />} busyKey="verify-create" disabled={execution.status === 'running'} onClick={() => store.run('verify-create', async () => {
          const out = await store.call('verification/create', { execution: execution.id, option: { sampleRate: Number(rate) || 1 } });
          await store.call('verification/run', { execution: execution.id, id: out.id });
          await store.refresh();
          store.go(`/execution/${execution.id}/verification/${out.id}`);
        })}>{t('Verify')}</ActionButton>
      </>}>
      <DataTable rowList={execution.verificationList || []} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/execution/${execution.id}/verification/${row.id}`)} empty={t('None yet.')}
        columnList={[{ key: 'name', title: 'Verification' }, { key: 'status', title: 'Status', render: (row) => <StatusChip status={row.status} /> },
          { key: 'progress', title: 'Steps', render: (row) => `${row.progress?.stepDone}/${row.progress?.stepTotal}` }, { key: 'option', title: 'Sample', render: (row) => row.option?.sampleRate ?? 1 },
          { key: 'timeCreated', title: 'Created', render: (row) => timeShort(row.timeCreated) }]} />
    </Section>
  );
});

function Figure({ label, value, color }) {
  return (
    <Card><CardContent>
      <Typography variant="body2" color="text.secondary">{label}</Typography>
      <Typography sx={{ fontSize: 26, fontWeight: 600, color }}>{value}</Typography>
    </CardContent></Card>
  );
}

export const VerificationDetail = observer(function VerificationDetail({ executionId, id }) {
  const [data, setData] = useState(null);
  const [report, setReport] = useState(null);
  const load = async () => {
    const next = await store.call('verification/get', { execution: executionId, id }).catch((error) => ({ error: error.message }));
    setData(next);
    setReport(await store.call('verification/report', { execution: executionId, id }).catch(() => null));
    return next;
  };
  useEffect(() => { setData(null); load(); }, [id]);
  useInterval(load, 1000, data?.status === 'running' || data?.status === 'created');
  if (!data) return <Page kind="verification" title={id} lead={t('Reading…')} />;
  if (data.error) return <Page kind="verification" title={id} lead={data.error} />;
  return (
    <Page kind="verification" path={`/execution/${executionId}/verification/${id}`} status={data.status}
      title={data.name} badge={<StatusChip status={data.status} />}
      lead={data.option?.sampleRate && data.option.sampleRate < 1 ? t('A share of {rate} of the loaded rows read back from the target and compared with what the plan computes from the source row.', { rate: data.option.sampleRate }) : t('Every loaded row read back from the target and compared with what the plan computes from the source row.')}
      action={RESUMABLE.has(data.status) && data.status !== 'created' && <ActionButton icon={<VerifiedOutlined />} busyKey="v-run" onClick={() => store.run('v-run', async () => { await store.call('verification/run', { execution: executionId, id }); setTimeout(load, 400); })}>{t('Resume')}</ActionButton>}>
      {report && (
        <Section title={t('Result')}>
          <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 1.5, mb: 1.5 }}>
            <Figure label={t('Rows compared')} value={report.stat.total} />
            <Figure label={t('Matched')} value={report.stat.matched} />
            <Figure label={t('Exceptions')} value={report.stat.exception} color={report.stat.exception ? 'error.main' : undefined} />
          </Box>
          <DataTable rowList={report.checkList} columnList={[{ key: 'check', title: 'Check' }, { key: 'table', title: 'Table' }, { key: 'result', title: 'Result' },
            { key: 'isException', title: '', render: (row) => <StatusChip color={row.isException ? 'error' : 'success'} label={row.isException ? 'exceptions' : 'ok'} /> }]} />
        </Section>
      )}
      {report && report.exceptionList.length > 0 && (
        <Section title={t('Exceptions')}>
          <DataTable rowList={report.exceptionList} columnList={[{ key: 'check', title: 'Check' }, { key: 'table', title: 'Table' }, { key: 'key', title: 'Row' }, { key: 'reason', title: 'Reason' }]} />
        </Section>
      )}
      <Section title={t('Tasks')} lead={t('Each block is a batch read back and compared.')}>
        <Card><CardContent>
          <BlockMap stateList={TASK_STATE_LIST} sectionList={verificationBlockMap(data)} />
        </CardContent></Card>
      </Section>
      <Section title={t('Steps')}>
        <DataTable rowList={data.stepList || []} rowKey={(row) => row.id}
          columnList={[{ key: 'id', title: 'Step' }, { key: 'status', title: 'Status', render: (row) => <StatusChip status={row.status} /> },
            { key: 'task', title: 'Tasks', render: (row) => `${row.taskDone}/${row.taskTotal}` },
            { key: 'stat', title: '', render: (row) => Object.entries(row.stat || {}).map(([k, v]) => `${k} ${v}`).join(', ') }]} />
      </Section>
      <Section title={t('What it was')}>
        <KeyValue item={[['Folder', data.dir], ['Created', timeShort(data.timeCreated)]]} />
      </Section>
    </Page>
  );
});
