// Migration executions (doc/dmt_core_mig_exec.md): a migration plan frozen into a resource of its own and
// run. The page of one says where its plan came from (said, never followed: a click reads the plan as it
// froze it, MigPlanRead), its state and why (before, ongoing, paused and why, exited: finished or ended),
// runs, pauses and ends it, binds the accounts each side is worked through (between runs), shows the
// actions as a map of blocks and as the scenes of how its plan runs coloured by their states, the counts
// of the records, the conflicts and failures record by record, the runs (each with the accounts it ran
// with), every error met and the log of what the runs did (CheckRunLog.jsx, told from its journal), and
// its report, written as a file at any moment (the export of CheckReport.jsx, of the kind mig). While a
// run goes, it is read again every second.
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CheckOutlined from '@mui/icons-material/CheckOutlined';
import ExitToAppOutlined from '@mui/icons-material/ExitToAppOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import PauseOutlined from '@mui/icons-material/PauseOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import ReplayOutlined from '@mui/icons-material/ReplayOutlined';
import SupervisorAccountOutlined from '@mui/icons-material/SupervisorAccountOutlined';
import { isApp } from '../api.js';
import { ActionButton, Bar, DataTable, DetailDialog, Empty, FormDialog, KeyValue, NameCell, Page, ResourceIcon, ResourceLink, Section, SelectField, StatusChip, countPad, timeShort, useInterval } from '@wwf971/react-comp-misc/mui';
import { BlockMap } from '@wwf971/react-comp-misc/mui/BlockMap.jsx';
import { NameField, nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { ACTION_KIND_LABEL, ACTION_STATE_LIST, actionCountText, actionLabelOf, actionStateOf, groupLabelOf, groupStateOf, groupStatusPartList, migPlanScoped } from '../graph/mig-plan-scenes.js';
import { DiagramAttachedSection } from './Diagram.jsx';
import { PlanScenes, shownCountText, useSideTableScope } from './MigPlan.jsx';
import { ErrorSection, LogSection, PrintedSection } from './CheckRunLog.jsx';
import { ReportExportDialog } from './CheckReport.jsx';
import { earlierVersionText, planFromText } from './check-data.js';
import { exportOfPathRegister } from '../file/file-act.js';
import { pathSegmentList } from '../resource.js';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import { act } from './dialog-act.js';
import { store } from '../store.js';
import { t } from '../i18n.js';

const OUTCOME_LIST = ['created', 'same', 'conflict', 'failed'];
const OUTCOME_COLOR = { created: 'success.main', same: 'text.primary', conflict: 'warning.main', failed: 'error.main' };
const OUTCOME_LABEL = { created: 'Created in the target', same: 'The same, passed over', conflict: 'In conflict, left as it is', failed: 'Failed, with the reason' };
// the same, as the head of a column of numbers
const OUTCOME_HEAD = { created: 'Rows created', same: 'Rows the same', conflict: 'Rows in conflict', failed: 'Rows failed' };

// the state of an execution as a chip, and the status of its mark
export function execStatusOf(exec) {
  if (exec.state === 'ongoing') return exec.reason === 'waiting' ? 'waiting' : 'running';
  if (exec.state === 'paused') return { crash: 'interrupted', failed: 'failed', abnormal: 'failed' }[exec.reason] ?? 'paused';
  if (exec.state === 'exited') return exec.reason === 'finished' ? 'completed' : 'stopped';
  return 'created';
}

const STATE_WORD = {
  before: 'not run yet', ongoing: 'ongoing', waiting: 'waiting for you', paused: 'paused', crash: 'paused after a crash', failed: 'paused: an action failed',
  abnormal: 'paused: an abnormality', scope: 'paused', finished: 'finished', ended: 'ended',
};
export function execStateWord(exec) {
  if (exec.state === 'ongoing') return t(exec.reason === 'waiting' ? STATE_WORD.waiting : STATE_WORD.ongoing);
  if (exec.state === 'paused') return t(STATE_WORD[exec.reason] ?? STATE_WORD.paused);
  if (exec.state === 'exited') return t(STATE_WORD[exec.reason] ?? 'over');
  return t(STATE_WORD.before);
}

export function ExecStateChip({ exec }) {
  const status = execStatusOf(exec);
  const color = { running: 'info', waiting: 'secondary', completed: 'success', stopped: 'default', interrupted: 'error', failed: 'error', paused: 'warning', created: 'default' }[status];
  return <StatusChip label={execStateWord(exec)} color={color} />;
}

// what the state means, in a sentence
function stateSentence(exec, manualLabel) {
  if (exec.state === 'before') return t('Made, never run: bind the accounts of each side if needed, then run it.');
  if (exec.state === 'ongoing' && exec.reason === 'waiting') return t('Going, and waiting for something done by hand: {label}. Say it is done to go on.', { label: manualLabel || exec.detail });
  if (exec.state === 'ongoing') return t('A run is going: the actions whose dependencies are done run side by side.');
  if (exec.state === 'exited' && exec.reason === 'finished') return t('Over: every action is done.');
  if (exec.state === 'exited') return t('Over: ended by a person{note}. What was not done stays as it is; a new execution goes on from it.', { note: exec.detail ? ` (${exec.detail})` : '' });
  return {
    paused: t('Paused by a person: the actions going ended at their page, each with its checkpoint. Run goes on from there.'),
    scope: t('Paused: the run did what it was asked to.'),
    crash: t('Paused: the run ended without saying so (the process was killed, the machine went down). Run goes on from where it was; records written and not logged are found again and called the same.'),
    failed: t('Paused: an action failed as a whole after its attempts.'),
    abnormal: t('Paused: too many records of an action failed or are in conflict. Look at them, then run again (or bind with other thresholds).'),
  }[exec.reason] ?? t('Paused.');
}

export const MigExecList = observer(function MigExecList() {
  const execList = store.listShown(store.execList);
  const hasPlan = store.planList.length > 0;
  return (
    <Page kind="mig-exec" title={t('Migration executions')}
      lead={t('A migration plan frozen into a resource of its own and run: paused at any moment, given other accounts and run again, as many times as needed, until it is over. It says which version of which plan it was made from, and follows none of it. What it did is the log of its actions and the outcome of every record.')}
      action={<ActionButton icon={<AddOutlined />} variant="contained" disabled={!hasPlan} disabledWhy={t('There is no migration plan yet: make one first.')} onClick={() => store.dialogOpen('mig-exec-create')}>{t('New execution…')}</ActionButton>}>
      <Section>
        <DataTable tableId="execution" rowList={execList} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/mig-exec/${row.id}`)}
          empty={hasPlan ? 'No execution yet: Execute on the page of a migration plan freezes it into one.' : 'No execution yet: make a migration plan first.'}
          columnList={[
            { key: 'name', title: 'Execution', render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'state', title: 'State', isNoWrap: true, render: (row) => <ExecStateChip exec={row} /> },
            { key: 'progress', title: 'Actions', render: (row) => (
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 140 }}>
                <Bar value={row.progress?.actionDone ?? 0} total={row.progress?.actionTotal ?? 0} />
                <Typography variant="caption" color="text.secondary" noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>{countPad(row.progress?.actionDone, row.progress?.actionTotal)}/{row.progress?.actionTotal ?? 0}</Typography>
              </Stack>) },
            { key: 'count', title: 'Records', render: (row) => actionCountText(row.count) },
            // where its plan came from: said, never followed (the plan may have changed since, or be gone)
            { key: 'from', title: 'Made from', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{planFromText(row.from, t)}</Typography> },
            { key: 'timeCreated', title: 'Made', isNoWrap: true, render: (row) => timeShort(row.timeCreated) },
          ]} />
      </Section>
    </Page>
  );
});

function Figure({ label, value, color, children }) {
  return (
    <Card><CardContent sx={{ pb: '14px !important' }}>
      <Typography variant="body2" color="text.secondary" noWrap>{t(label)}</Typography>
      <Typography sx={{ fontSize: 24, fontWeight: 600, color, lineHeight: 1.3 }}>{value}</Typography>
      {children}
    </CardContent></Card>
  );
}

// what works a side, in words
function bindingText(side, one) {
  if (!one) return '';
  const name = one.name ?? one.pool ?? one.connection ?? '';
  if (one.pool) return t('The {side} through the pool {name}: {count} accounts', { side: t(side), name, count: one.connectionCount ?? one.workerCount });
  if (one.isDefault) return t('The {side} through its first connection, {name}', { side: t(side), name });
  return t('The {side} through the connection {name}', { side: t(side), name });
}


export const MigExecDetail = observer(function MigExecDetail({ id }) {
  const [data, setData] = useState(null);
  const [plan, setPlan] = useState(null);
  const [outcome, setOutcome] = useState({ conflict: null, failed: null });
  const [outcomeShown, setOutcomeShown] = useState('conflict');
  const [isStarting, setIsStarting] = useState(false);
  const [tick, setTick] = useState(0);
  const load = async () => {
    const next = await store.call('mig-exec/get', { id }).catch((error) => ({ error: error.message }));
    setData(next);
    if (next.error) return next;
    return next;
  };
  const outcomeLoad = () => Promise.all(['conflict', 'failed'].map((kind) => store.call('mig-exec/outcome/list', { id, outcome: kind, limit: 300 }).catch(() => ({ outcomeList: [], total: 0 }))))
    .then(([conflict, failed]) => setOutcome({ conflict, failed }));
  useEffect(() => { setData(null); setPlan(null); setOutcome({ conflict: null, failed: null }); }, [id]);
  useEffect(() => { load(); outcomeLoad(); }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  // the plan it froze, a resource of its own: what it compiled to, as the scenes of how it runs read it
  useEffect(() => { store.call('mig-exec/frozen', { id }).then((frozen) => setPlan({ ...frozen.compiled, name: frozen.view?.name ?? '', hash: frozen.hash })).catch((error) => setPlan({ error: error.message })); }, [id]);
  // the actions shown (the blocks and the scenes) narrowed by a table scope of each side
  // (doc/dmt_core_scope.md#narrowing-a-view), remembered as the view mig-exec:{id}
  const sideScope = useSideTableScope(`mig-exec:${id}`, { source: plan?.source?.database, target: plan?.target?.database });
  const scoped = useMemo(() => (plan && !plan.error ? migPlanScoped(plan, sideScope.setBySide) : null), [plan, sideScope.signature]); // eslint-disable-line react-hooks/exhaustive-deps
  const isOngoing = data?.state === 'ongoing';
  useInterval(async () => {
    const next = await load();
    setTick((value) => value + 1);
    if (tick % 4 === 0) outcomeLoad();
    if (next?.state !== 'ongoing' && !isStarting) return;
    if (next?.state !== 'ongoing' && isStarting && Date.now() - isStarting > 4000) { setIsStarting(false); outcomeLoad(); store.refresh(); }
    if (next?.state === 'ongoing' && isStarting) setIsStarting(false);
  }, 1000, isOngoing || Boolean(isStarting));
  // when a run ends, everything is read again once (the graph, the lists)
  const [stateLast, setStateLast] = useState(null);
  useEffect(() => {
    if (!data || data.error) return;
    if (stateLast === 'ongoing' && data.state !== 'ongoing') { outcomeLoad(); store.refresh(); }
    setStateLast(data.state);
  }, [data?.state]); // eslint-disable-line react-hooks/exhaustive-deps
  const path = `/mig-exec/${id}`;
  if (!data) return <Page kind="mig-exec" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="mig-exec" title={id} lead={data.error} />;
  const actionMap = new Map((plan?.actionList || []).map((one) => [one.id, one]));
  const manualWaiting = (data.manualWaitingList || []).map((actionId) => actionMap.get(actionId) ?? { id: actionId, label: actionId, param: {} });
  const isOver = data.state === 'exited';
  // made by an earlier version of the tool: looked at, never run (its message where the state is said)
  const isEarlierVersion = Boolean(data.isEarlierVersion);
  const canRun = !isOngoing && !isOver && !isStarting && !isEarlierVersion;
  const run = () => store.run('exec-run', async () => {
    await store.call('mig-exec/run', { id });
    setIsStarting(Date.now());
    setTimeout(load, 400);
  });
  const status = execStatusOf(data);
  const count = data.count || {};
  return (
    <Page kind="mig-exec" path={path} status={status} title={data.name} isExample={data.isExample} badge={<ExecStateChip exec={data} />}
      // where its plan came from, said and never followed: the plan as it froze it opens read only
      sub={<Stack direction="row" spacing={1} sx={{ mt: 0.75, alignItems: 'center' }}>
        <Chip size="small" icon={<ResourceIcon kind="mig-plan" size={16} />} sx={{ pl: 0.5 }} label={t('Made from {what}', { what: planFromText(data.from, t) })}
          onClick={() => store.dialogOpen('mig-plan-read', { execId: id })} />
        {data.from?.plan && store.graph.get(`/mig-plan/${data.from.plan}`) && <Typography variant="caption" color="text.secondary">{t('The plan may have changed since: what runs is the plan as frozen.')}</Typography>}
      </Stack>}
      lead={isEarlierVersion ? earlierVersionText(t) : stateSentence(data, manualWaiting[0]?.label)}
      action={<>
        <ActionButton icon={data.state === 'before' ? <PlayArrowOutlined /> : <ReplayOutlined />} variant="contained" busyKey="exec-run" disabled={!canRun} disabledWhy={isEarlierVersion ? earlierVersionText(t) : t(isOver ? 'It has exited: make a new execution to run the plan again.' : isOngoing ? 'It is going already.' : 'It is starting.')} onClick={run}>{data.state === 'before' ? t('Run') : t('Run again')}</ActionButton>
        <ActionButton icon={<PauseOutlined />} busyKey="exec-pause" disabled={!isOngoing || isEarlierVersion} disabledWhy={isEarlierVersion ? earlierVersionText(t) : t('It is not going: nothing to pause.')} onClick={() => store.run('exec-pause', () => store.call('mig-exec/pause', { id }), 'Pausing: the actions going end at their next page.')}>{t('Pause')}</ActionButton>
        <ActionButton icon={<ExitToAppOutlined />} disabled={isOngoing || isOver || isEarlierVersion} disabledWhy={isEarlierVersion ? earlierVersionText(t) : t(isOngoing ? 'Pause it first.' : 'It has exited already.')} onClick={() => store.dialogOpen('mig-exec-exit', { id, name: data.name })}>{t('Exit…')}</ActionButton>
        <ActionButton icon={<SaveAltOutlined />} onClick={() => store.dialogOpen('mig-report-export', { id, name: data.name })}>{t('Export a report…')}</ActionButton>
        {isApp() && <ActionButton icon={<FolderOpenOutlined />} onClick={() => window.dmtApp.pathOpen(`${store.projectRoot}/${data.dir}`)}>{t('Folder')}</ActionButton>}
      </>}>
      {manualWaiting.length > 0 && (
        <Stack spacing={1} sx={{ mt: 3 }}>
          {manualWaiting.map((action) => (
            <Alert key={action.id} severity="info" sx={{ alignItems: 'center' }}
              action={<ActionButton isCompact color="inherit" icon={<CheckOutlined />} busyKey={`manual:${action.id}`} onClick={() => store.run(`manual:${action.id}`, async () => { await store.call('mig-exec/manual/done', { id, action: action.id }); await load(); }, 'Said done: the actions after it go on.')}>{t('Mark it done')}</ActionButton>}>
              <Typography variant="body2" sx={{ fontWeight: 600 }}>{t('Waiting for you: {label}', { label: action.label })}</Typography>
              {action.param?.text && <Typography variant="body2">{action.param.text}</Typography>}
            </Alert>
          ))}
        </Stack>
      )}
      {data.state === 'paused' && ['failed', 'abnormal', 'crash'].includes(data.reason) && data.detail && (
        <Alert severity={data.reason === 'crash' ? 'warning' : 'error'} sx={{ mt: 2, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{data.detail}</Alert>
      )}
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 1.5, mt: 3 }}>
        <Figure label="Actions done" value={`${data.progress?.actionDone ?? 0} / ${data.progress?.actionTotal ?? 0}`}>
          <Box sx={{ mt: 0.75, display: 'flex' }}><Bar value={data.progress?.actionDone ?? 0} total={data.progress?.actionTotal ?? 0} /></Box>
        </Figure>
        {OUTCOME_LIST.map((key) => <Figure key={key} label={OUTCOME_LABEL[key]} value={count[key] ?? 0} color={count[key] ? OUTCOME_COLOR[key] : undefined} />)}
      </Box>
      <Section title={t('Accounts')} lead={t('What works each side, from the next run on: a pool (every account of it a worker) or one connection. Changed whenever no run goes; each run keeps the accounts it ran with.')}
        action={<ActionButton icon={<SupervisorAccountOutlined />} disabled={isOngoing || isOver || isEarlierVersion} disabledWhy={isEarlierVersion ? earlierVersionText(t) : t(isOngoing ? 'Pause it first: the accounts change between runs' : 'It has exited already.')}
          onClick={() => store.dialogOpen('mig-exec-bind', { id })}>{t('Bind accounts…')}</ActionButton>}>
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1, alignItems: 'center' }}>
          {['source', 'target'].map((side) => {
            const one = data.bindingDescribe?.[side];
            if (!one) return null;
            return <Chip key={side} icon={<ResourceIcon kind={one.pool ? 'pool' : 'connection'} size={18} />} sx={{ pl: 0.5 }} label={bindingText(side, one)}
              onClick={() => store.go(one.pool ? `/pool/${one.pool}` : one.connection ? `/connection/${one.connection}` : `/database/${one.database}`)} />;
          })}
          {data.bindingDescribe && <Chip label={t('{count} actions at once ({from})', { count: data.bindingDescribe.actionAtOnce, from: t({ execution: 'said by the execution', pool: 'the workers of the pool', plan: 'said by the plan' }[data.bindingDescribe.actionAtOnceFrom] ?? '') })} />}
          {isOngoing && <Typography variant="caption" color="text.secondary">{t('Pause it to change them.')}</Typography>}
        </Stack>
      </Section>
      <Section title={t('Actions')} lead={t('A row per group of actions: its status (where it is, then what its actions did so far) and a block per action in its state now; a block opens what the action did. Below, the same actions as the scenes of the plan it runs.')}
        action={scoped && sideScope.chipsOf({ source: shownCountText(scoped.count.table), target: shownCountText(scoped.count.table) })}>
        <Card><CardContent>
          {scoped && !sideScope.isLoading && (scoped.plan.tableList || []).length === 0 && (sideScope.selected.source || sideScope.selected.target)
            ? <Typography variant="body2" color="text.secondary">{t('No table of the plan is in the scopes chosen.')}</Typography>
            : scoped
              ? <BlockMap stateList={ACTION_STATE_LIST} sectionList={actionBlockMap(scoped.plan, data.actionById)} columnTitle={ACTION_BLOCK_COLUMN} onBlockClick={(block) => store.dialogOpen('mig-exec-action', { id, action: block.id })} />
              : <Typography variant="body2" color="text.secondary">{plan?.error ?? t('Reading…')}</Typography>}
        </CardContent></Card>
        {scoped && !(!sideScope.isLoading && (scoped.plan.tableList || []).length === 0 && (sideScope.selected.source || sideScope.selected.target)) && <Box sx={{ mt: 1.5 }}><PlanScenes plan={scoped.plan} actionById={data.actionById}
          scope={{ signature: sideScope.signature, isScoped: Boolean(sideScope.selected.source || sideScope.selected.target), isLoading: sideScope.isLoading, chips: null }} /></Box>}
      </Section>
      {plan && !plan.error && (
        <Section title={t('By table')}>
          {/* the lists of the page follow the scopes its actions are narrowed by: one pair of chips for the page */}
          {(sideScope.selected.source || sideScope.selected.target) && scoped && (
            <Typography variant="caption" color="primary.main" component="div" sx={{ mb: 0.75 }}>
              {t('{count} of {total} shown: narrowed by the scopes chosen beside Actions above.', { count: scoped.count.table.shown, total: scoped.count.table.total })}
            </Typography>
          )}
          <DataTable rowList={tableCountList(scoped?.plan ?? plan, data.actionById)} rowKey={(row) => row.key}
            columnList={[{ key: 'name', title: 'Table', render: (row) => (
              <Box sx={{ minWidth: 150 }}>{row.source}{row.target && <Typography component="div" variant="body2" color="text.secondary">→ {row.target}</Typography>}</Box>
            ) }, { key: 'done', title: 'Ranges done', isNoWrap: true, render: (row) => `${row.done} / ${row.total}` },
              ...OUTCOME_LIST.map((key) => ({ key, title: OUTCOME_HEAD[key], isNum: true, render: (row) => (row[key] ? <Typography component="span" variant="body2" sx={{ color: OUTCOME_COLOR[key] }}>{row[key]}</Typography> : 0) }))]} />
        </Section>
      )}
      <Section title={t('Conflicts and failures')}
        lead={t('A record found in the target with other values is a conflict: logged, never overwritten. A record that could not be converted, or that the target refused, failed, with the reason. Fix them where they are, then run again or make another execution.')}
        action={<ToggleButtonGroup exclusive size="small" value={outcomeShown} onChange={(event, value) => value && setOutcomeShown(value)} aria-label={t('Which records')}>
          <ToggleButton value="conflict">{t('Conflicts ({count})', { count: outcome.conflict?.total ?? '…' })}</ToggleButton>
          <ToggleButton value="failed">{t('Failures ({count})', { count: outcome.failed?.total ?? '…' })}</ToggleButton>
        </ToggleButtonGroup>}>
        <OutcomeTable outcome={outcome[outcomeShown]} kind={outcomeShown} actionMap={actionMap} plan={plan} />
      </Section>
      <Section title={t('Runs')} lead={t('Each run with the accounts it ran with and how it ended; a run opens what each account did.')}>
        <DataTable rowList={(data.runList || []).map((one, index) => ({ ...one, index: index + 1 }))} rowKey={(row) => row.runId} empty="No run yet."
          onRowClick={(row) => store.dialogOpen('mig-exec-run', { id, run: row })}
          columnList={[{ key: 'index', title: 'Run', isNum: true }, { key: 'timeStart', title: 'Started', isNoWrap: true, render: (row) => timeShort(row.timeStart) },
            { key: 'timeEnd', title: 'Ended', isNoWrap: true, render: (row) => timeShort(row.timeEnd) },
            { key: 'reason', title: 'How it ended', isNoWrap: true, render: (row) => <StatusChip status={row.reason || 'running'} label={runEndWord(row.reason)} /> },
            { key: 'binding', title: 'Accounts', render: (row) => <Box sx={{ minWidth: 200 }}>{runBindingText(row.binding)}</Box> },
            { key: 'request', title: 'Requests', isNum: true, render: (row) => Object.values(row.stat || {}).reduce((sum, one) => sum + (one.request || 0), 0) || '' }]} />
      </Section>
      <Section title={t('Report')}
        lead={data.hasReport ? t('Kept as an item of its own once the execution was over: its counts by table, every action, what its runs did, every error.') : t('Built at any moment from what the runs left so far: written as a file of its own, complete or not, with the plan as frozen and the execution as it was as chosen.')}
        action={<>
          {data.hasReport && <ActionButton icon={<ArticleOutlined />} onClick={() => store.go(`${path}/report`)}>{t('Read it')}</ActionButton>}
          <ActionButton icon={<SaveAltOutlined />} onClick={() => store.dialogOpen('mig-report-export', { id, name: data.name })}>{t('Export a report…')}</ActionButton>
        </>} />
      <ErrorSection errorList={data.errorList ?? []} />
      <LogSection logList={data.logList ?? []} />
      <DiagramAttachedSection path={path} />
    </Page>
  );
});

const STATE_BY_ID = Object.fromEntries(ACTION_STATE_LIST.map((one) => [one.id, one]));

// the blocks of the map of actions, as a table (BlockMap columnTitle): a row per group of the plan (its name,
// its status, a block per action)
const ACTION_BLOCK_COLUMN = { name: 'Group of actions', status: 'Status', block: 'Actions' };
export function actionBlockMap(plan, actionById) {
  return [{
    id: 'actions',
    groupList: (plan.groupList || []).filter((group) => !group.isOutside).map((group) => ({
      id: group.id, label: groupLabelOf(plan, group),
      status: (({ label, tone }) => ({ label, tone }))(STATE_BY_ID[groupStateOf({ ...group, actionList: (group.actionIdList || []).map((actionId) => (plan.actionList || []).find((one) => one.id === actionId)).filter(Boolean) }, actionById ?? {}) ?? 'pending']),
      statusPartList: groupStatusPartList(plan, group, actionById),
      blockList: (group.actionIdList || []).map((actionId) => {
        const action = (plan.actionList || []).find((one) => one.id === actionId);
        const info = actionById?.[actionId];
        return {
          id: actionId, state: actionStateOf(info, action) ?? 'pending', title: action ? actionLabelOf(plan, action) : actionId,
          fieldList: [{ label: 'Kind', value: t(ACTION_KIND_LABEL[action?.kind] ?? action?.kind ?? '') }, { label: 'Records', value: actionCountText(info?.count) || undefined },
            { label: 'Attempts', value: info?.attempt > 1 ? info.attempt : undefined }, { label: 'Error', value: info?.error ? String(info.error).slice(0, 200) : undefined }],
        };
      }),
    })),
  }];
}

// the counts by table, from the actions migrating (or associating) its records
function tableCountList(plan, actionById) {
  const out = new Map();
  for (const action of plan.actionList || []) {
    if (!['batch-migrate', 'batch-associate'].includes(action.kind)) continue;
    const key = action.param?.table;
    const table = plan.table?.[key];
    const row = out.get(key) ?? { key, source: table?.source?.name ?? key, target: table?.target?.name ?? '', done: 0, total: 0, created: 0, same: 0, conflict: 0, failed: 0 };
    const info = actionById?.[action.id];
    row.total += 1;
    if (info?.status === 'done') row.done += 1;
    for (const outcome of OUTCOME_LIST) row[outcome] += Number(info?.count?.[outcome] || 0);
    out.set(key, row);
  }
  return [...out.values()];
}

// how a run ended, in words
const RUN_END_WORD = { completed: 'every action done', paused: 'paused', stopped: 'paused', scope: 'did what it was asked', failed: 'an action failed', interrupted: 'crashed' };
const runEndWord = (reason) => t(RUN_END_WORD[reason] ?? (reason || 'going'));

function runBindingText(binding) {
  if (!binding || Object.keys(binding).length === 0) return t('the first connection of each database');
  return Object.entries(binding).map(([side, one]) => {
    const pool = one?.pool && store.poolList.find((item) => item.id === one.pool);
    const connection = one?.connection && store.connectionList.find((item) => item.id === one.connection);
    return `${t(side)}: ${pool ? t('the pool {name}', { name: pool.name }) : connection ? connection.name : (one?.pool ?? one?.connection ?? '')}`;
  }).join(' · ');
}

// the conflicts or the failures, record by record: a conflict says each column that differs
const OutcomeTable = observer(function OutcomeTable({ outcome, kind, actionMap, plan }) {
  if (!outcome) return <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>;
  if (outcome.outcomeList.length === 0) return <Empty>{t(kind === 'conflict' ? 'No conflict.' : 'No failure.')}</Empty>;
  return (
    <Box sx={{ maxHeight: 440, overflowY: 'auto' }}>
      <DataTable rowList={outcome.outcomeList} rowKey={(row) => `${row.action}:${row.id}`}
        columnList={[
          { key: 'action', title: 'Which action', render: (row) => (actionMap.has(row.action) ? actionLabelOf(plan, actionMap.get(row.action)) : row.action) },
          { key: 'id', title: 'Record', isNoWrap: true },
          kind === 'conflict'
            ? { key: 'diff', title: 'What differs: in the target / what the migration would write', render: (row) => (
              <Stack spacing={0.25}>{(row.diff || []).map((one) => (
                <Typography key={one.column} variant="body2" component="div" sx={{ fontSize: 12.5 }}>
                  <b>{one.column}</b>: {String(one.target ?? '–')} <Typography component="span" variant="inherit" color="text.secondary">/</Typography> {String(one.migration ?? '–')}
                </Typography>))}</Stack>) }
            : { key: 'reason', title: 'Why', render: (row) => <Typography variant="body2" component="span" sx={{ fontSize: 12.5, wordBreak: 'break-word' }}>{row.reason}{row.code ? ` (${row.code})` : ''}</Typography> },
        ]} />
      {outcome.total > outcome.outcomeList.length && <Typography variant="caption" color="text.secondary">{t('The first {count} of {total}.', { count: outcome.outcomeList.length, total: outcome.total })}</Typography>}
    </Box>
  );
});

// ---------- forms

// the choices of what works a side: its first connection, a pool or a connection of its database
function bindingOptionList(database) {
  return [
    ...store.poolList.filter((one) => one.database === database).map((one) => ({ value: `pool:${one.id}`, label: t('the pool {name} ({count} workers)', { name: one.name, count: one.workerCount }) })),
    ...store.connectionList.filter((one) => (one.databaseList || []).includes(database)).map((one) => ({ value: `connection:${one.id}`, label: t('the connection {name}', { name: one.name }) })),
  ];
}
const bindingValueOf = (one) => (one?.pool ? `pool:${one.pool}` : one?.connection ? `connection:${one.connection}` : '');
const bindingOf = (value) => (value.startsWith('pool:') ? { pool: value.slice(5) } : value.startsWith('connection:') ? { connection: value.slice(11) } : null);

const BindingFields = observer(function BindingFields({ databaseBySide, value, onChange }) {
  return ['source', 'target'].map((side) => {
    const database = store.databaseList.find((one) => one.id === databaseBySide[side]);
    return (
      <SelectField key={side} label={t(side === 'source' ? 'The source, {name}, worked through' : 'The target, {name}, worked through', { name: database?.name ?? databaseBySide[side] ?? '' })}
        value={value[side] ?? ''} onChange={(next) => onChange({ ...value, [side]: next })} emptyLabel={t('its first connection')} optionList={bindingOptionList(databaseBySide[side])} />
    );
  });
});

const MigExecCreate = observer(function MigExecCreate({ plan: planGiven, onClose }) {
  const planList = store.listShown(store.planList);
  const [plan, setPlan] = useState(planGiven || planList[0]?.id || '');
  const [name, setName] = useState('');
  const [binding, setBinding] = useState({});
  const planItem = store.planList.find((one) => one.id === plan);
  const placeholder = nameDefault('Execution', store.execList);
  const databaseBySide = { source: planItem?.source?.database, target: planItem?.target?.database };
  return (
    <FormDialog title={t('New migration execution')} actionLabel={t('Make')} busyKey="exec-create" isDisabled={!plan} onClose={onClose}
      lead={t('The plan as it is read now frozen into a resource of its own, the version it came from kept as it was: what becomes of the plan later changes nothing of it. It lies where its plan lies: {where}.',
        { where: planItem?.isExample ? t('the example {name}', { name: store.exampleLabel(planItem) }) : t('your data, kept out of git') })}
      onAction={() => act('exec-create', () => store.call('mig-exec/create', {
        plan, name: name.trim() || placeholder,
        binding: Object.fromEntries(Object.entries(binding).map(([side, value]) => [side, bindingOf(value || '')]).filter(([, value]) => value)),
      }), { go: (out) => `/mig-exec/${out.id}` })}>
      {planList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No migration plan yet: make one first.')}</Typography>}
      <SelectField label={t('Migration plan')} value={plan} onChange={setPlan} optionList={planList.map((one) => ({ value: one.id, label: t('{name} ({count} table maps)', { name: one.name, count: one.tableMapCount ?? 0 }) }))} />
      <NameField autoFocus={false} value={name} onChange={setName} placeholder={placeholder} />
      {planItem && <BindingFields databaseBySide={databaseBySide} value={binding} onChange={setBinding} />}
    </FormDialog>
  );
});

const MigExecBind = observer(function MigExecBind({ id, onClose }) {
  const [data, setData] = useState(null);
  const [binding, setBinding] = useState({});
  const [form, setForm] = useState({ maxConcurrency: '', failRate: '', conflictRate: '', minCount: '' });
  useEffect(() => {
    store.call('mig-exec/get', { id }).then((out) => {
      setData(out);
      setBinding({ source: bindingValueOf(out.binding?.source), target: bindingValueOf(out.binding?.target) });
      setForm({ maxConcurrency: out.maxConcurrency ?? '', failRate: out.abnormal?.failRate !== undefined ? Math.round(out.abnormal.failRate * 100) : '',
        conflictRate: out.abnormal?.conflictRate !== undefined ? Math.round(out.abnormal.conflictRate * 100) : '', minCount: out.abnormal?.minCount ?? '' });
    }).catch((error) => { store.errorNote(error); store.dialogClose(); });
  }, [id]);
  if (!data) return null;
  const databaseBySide = { source: data.bindingDescribe?.source?.database, target: data.bindingDescribe?.target?.database };
  const abnormal = ['failRate', 'conflictRate', 'minCount'].every((key) => form[key] === '') ? null
    : { ...(form.failRate !== '' ? { failRate: Number(form.failRate) / 100 } : {}), ...(form.conflictRate !== '' ? { conflictRate: Number(form.conflictRate) / 100 } : {}), ...(form.minCount !== '' ? { minCount: Number(form.minCount) } : {}) };
  const number = (key, label, helperText) => (
    <NumberField label={t(label)} value={form[key]} isEmptyAllowed min={0} max={key.endsWith('Rate') ? 100 : undefined} onChange={(value) => setForm({ ...form, [key]: value })} helperText={helperText ? t(helperText) : undefined} sx={{ flex: 1 }} />
  );
  return (
    <FormDialog title={t('Accounts of {name}', { name: data.name })} actionLabel={t('Save')} busyKey="exec-bind" onClose={onClose}
      lead={t('What works each side from the next run on. A pool works through every account of it at once, each worker as one account; the binding is the execution\'s until it is changed, and every run keeps the one it ran with. A new binding checks its accounts again at the start of the next run.')}
      onAction={() => act('exec-bind', () => store.call('mig-exec/bind', {
        id, binding: Object.fromEntries(Object.entries(binding).map(([side, value]) => [side, bindingOf(value || '')]).filter(([, value]) => value)),
        maxConcurrency: form.maxConcurrency === '' ? 0 : Number(form.maxConcurrency), abnormal: abnormal ?? {},
      }), { success: 'Saved: the next run works through them.' })}>
      <BindingFields databaseBySide={databaseBySide} value={binding} onChange={setBinding} />
      {number('maxConcurrency', 'Actions at once', 'Empty: as many as the accounts of the larger side, else what the plan says.')}
      <Typography variant="body2" color="text.secondary">{t('An action stops and the execution pauses when, among its records, more than these fail or are in conflict (empty: what the plan says):')}</Typography>
      <Stack direction="row" spacing={1.5}>
        {number('failRate', 'Failed, in %')}
        {number('conflictRate', 'In conflict, in %')}
        {number('minCount', 'Counted from (records)')}
      </Stack>
    </FormDialog>
  );
});

function MigExecExit({ id, name, onClose }) {
  const [note, setNote] = useState('');
  return (
    <FormDialog title={t('End {name}?', { name: name ?? id })} actionLabel={t('End it')} actionColor="error" busyKey="exec-exit" onClose={onClose}
      lead={t('No run after it: what was done stays done, what was not stays listed. To go on, make a new execution of the plan: it finds what this one created and calls it the same.')}
      onAction={() => act('exec-exit', () => store.call('mig-exec/exit', { id, note: note.trim() }), { success: 'Ended.' })}>
      <TextField label={t('Why (kept with it)')} value={note} onChange={(e) => setNote(e.target.value)} autoFocus />
    </FormDialog>
  );
}

// what one action did: its state, counts, error, and its records
const MigExecAction = observer(function MigExecAction({ id, action: actionId, onClose }) {
  const [data, setData] = useState(null);
  const [plan, setPlan] = useState(null);
  const [outcome, setOutcome] = useState(null);
  const [shown, setShown] = useState('');
  useEffect(() => {
    store.call('mig-exec/get', { id }).then(setData).catch(() => {});
    store.call('mig-exec/frozen', { id }).then((frozen) => setPlan({ ...frozen.compiled, name: frozen.view?.name ?? '', hash: frozen.hash })).catch(() => {});
  }, [id]);
  useEffect(() => { store.call('mig-exec/outcome/list', { id, action: actionId, ...(shown ? { outcome: shown } : {}), limit: 500 }).then(setOutcome).catch(() => setOutcome({ outcomeList: [], total: 0 })); }, [id, actionId, shown]);
  const action = plan?.actionList?.find((one) => one.id === actionId);
  const info = data?.actionById?.[actionId];
  const state = actionStateOf(info, action);
  return (
    <DetailDialog title={action && plan ? actionLabelOf(plan, action) : actionId} width="md" onClose={onClose}>
      <KeyValue item={[['Kind', t(ACTION_KIND_LABEL[action?.kind] ?? action?.kind ?? '')], ['State', state ? ACTION_STATE_LIST.find((one) => one.id === state)?.label : ''],
        ['Records', actionCountText(info?.count)], ['Attempts', info?.attempt || ''], ['Started', timeShort(info?.timeStart)], ['Ended', timeShort(info?.timeEnd)],
        ['Error', info?.error ? String(info.error) : ''], ['What it found', info?.result ? resultText(info.result) : '']]} />
      <ToggleButtonGroup exclusive size="small" value={shown} onChange={(event, value) => setShown(value ?? '')} aria-label={t('Which records')} sx={{ alignSelf: 'flex-start' }}>
        <ToggleButton value="">{t('All')}</ToggleButton>
        {OUTCOME_LIST.map((key) => <ToggleButton key={key} value={key}>{t(OUTCOME_LABEL[key])}</ToggleButton>)}
      </ToggleButtonGroup>
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
        {outcome && (outcome.outcomeList.length === 0 ? <Empty>{t('No record logged.')}</Empty> : (
          <DataTable rowList={outcome.outcomeList} rowKey={(row, index) => `${row.id}:${index}`}
            columnList={[{ key: 'id', title: 'Record', isNoWrap: true }, { key: 'outcome', title: 'Outcome', isNoWrap: true, render: (row) => <Typography component="span" variant="body2" sx={{ color: OUTCOME_COLOR[row.outcome] }}>{t(row.outcome)}</Typography> },
              { key: 'detail', title: 'Detail', render: (row) => <Typography component="span" variant="body2" sx={{ fontSize: 12.5, wordBreak: 'break-word' }}>{row.reason ?? (row.diff || []).map((one) => `${one.column}: ${one.target ?? '–'} / ${one.migration ?? '–'}`).join(' · ')}</Typography> }]} />
        ))}
      </Box>
    </DetailDialog>
  );
});

// what a check or a count found, in words
function resultText(result) {
  if (result.accountList) return result.accountList.map((one) => `${one.name}: ${one.ok ? t('answers') : one.error}`).join(' · ') + (result.sameUserList?.length ? ` · ${t('one user twice: {list}', { list: result.sameUserList.join(', ') })}` : '');
  if (result.sourceCount !== undefined) return t('{read} read, {accounted} accounted for{missing}', { read: result.sourceCount, accounted: result.accounted, missing: result.missing ? ` · ${t('{count} missing', { count: result.missing })}` : '' });
  if (result.found !== undefined) return t('{found} found, {missing} not found', { found: result.found, missing: result.missing });
  if (result.count !== undefined && typeof result.count === 'number') return t('{count} records there already', { count: result.count });
  if (result.isManual) return t('said done {time}', { time: timeShort(result.time) });
  return '';
}

// what each account did in one run
function MigExecRun({ run, onClose }) {
  const rowList = Object.entries(run.stat || {}).map(([connection, stat]) => ({ connection, ...stat, name: store.connectionList.find((one) => one.id === connection)?.name ?? connection }));
  return (
    <DetailDialog title={t('Run {index}', { index: run.index })} width="md" onClose={onClose}>
      <KeyValue item={[['Started', timeShort(run.timeStart)], ['Ended', timeShort(run.timeEnd)], ['How it ended', runEndWord(run.reason)], ['Accounts', runBindingText(run.binding)],
        ['Error', run.error ? String(run.error).slice(0, 600) : '']]} />
      <DataTable rowList={rowList} rowKey={(row) => row.connection} empty="Nothing counted yet: the stat of a run is written when it ends."
        columnList={[{ key: 'name', title: 'Connection' }, { key: 'request', title: 'Requests', isNum: true }, { key: 'rowRead', title: 'Rows read', isNum: true }, { key: 'rowWritten', title: 'Rows written', isNum: true },
          { key: 'throttled', title: 'Throttled', isNum: true }, { key: 'retried', title: 'Retried', isNum: true }, { key: 'waitSec', title: 'Waited (s)', isNum: true, render: (row) => (row.waitSec ? Number(row.waitSec).toFixed(1) : 0) }]} />
    </DetailDialog>
  );
}

// the menu of the header exports a report on the page of an execution (file/file-act.js exportOfPath)
exportOfPathRegister((path) => {
  const [root, id, sub] = pathSegmentList(path);
  if (root !== 'mig-exec' || !id || sub) return null;
  const name = store.graph.get(`/mig-exec/${id}`)?.label ?? id;
  return { label: t('Export a report of {name}…', { name }), onClick: () => store.dialogOpen('mig-report-export', { id, name }) };
});

const MigReportExport = (props) => <ReportExportDialog kind="mig" {...props} />;

export const migExecDialogs = { 'mig-report-export': MigReportExport, 'mig-exec-create': MigExecCreate, 'mig-exec-bind': MigExecBind, 'mig-exec-exit': MigExecExit, 'mig-exec-action': MigExecAction, 'mig-exec-run': MigExecRun };
