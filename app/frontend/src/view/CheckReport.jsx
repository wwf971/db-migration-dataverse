// Check reports (doc/chk_impl_ui.md#the-report): what an execution found, at any moment of it.
//
//   /check/exec/{id}/report    the report of an execution here: an item under it once it is complete;
//                              before, what it found so far                       CheckReportDetail
//   /check/report              the reports read from files (opened as External, or imported)  CheckReportList
//   /check/report/{key}        one, as it was written: read only, following nothing     CheckReportFileDetail
//   /check/report/{key}/exec   the execution as it was, when its file holds it          CheckReportExec
//   check-report-export        a report of an execution written as a file, whatever its state: what goes
//                              in (the plan as frozen, the execution as it was) asked one question a step
//   check-report-remove        a report imported taken out (one opened from its file is closed instead)
//
// A report shows the figures, what it was made on, the errors met, the receipt of every action, the
// batches, the runs (when each started and stopped), the log and what the runs printed
// (CheckRunLog.jsx). Read from a file, it also says what the file holds with it: the plan, opened read
// only in the dialog a frozen plan opens in, and the execution as it was, the page of an execution read
// only (ExecBody of CheckExec.jsx).
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FileOpenOutlined from '@mui/icons-material/FileOpenOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PlayCircleOutline from '@mui/icons-material/PlayCircleOutline';
import { isApp } from '../api.js';
import { ActionButton, ActionMenu, DataTable, ExportIcon, FormDialog, KeyValue, NameCell, Page, ResourceLink, Section, StatusChip, sizeText, timeShort } from '@wwf971/react-comp-misc/mui';
import { BlockMap } from '@wwf971/react-comp-misc/mui/BlockMap.jsx';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { fileImportPick, fileNameOfResource, fileOpenPick, filterListOf } from '../file/file-act.js';
import { exportFileDownload } from '../plugins/export-file.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { BATCH_STATE_LIST, checkBlockMap, checkExecStatusOf, countText, planFromText, reportHeldWhy } from './check-data.js';
import { ActionTable, CheckExecStateChip, DerivedFromChip, ExecBody, FigureRow, FrozenPlanChip, ReportExportButton, ScopeShownNote, stateSentence, useExecShown } from './CheckExec.jsx';
import { ErrorSection, LogSection, PrintedSection, RunSection, SaidLink } from './CheckRunLog.jsx';
import { CheckExcelExportDialog } from './CheckExcelExport.jsx';
import { act } from './dialog-act.js';

const reportPath = (key, ...part) => [`/check/report/${key}`, ...part].join('/');

// The body of a report: of an execution here (execId), or read from a file (reportKey: its receipts,
// its rows when the file holds the execution, the plan it holds)
function ReportBody({ report, execId, reportKey }) {
  const receiptList = useMemo(() => (report?.actionList ?? []).map((one) => ({ ...one, id: one.action.id, name: one.action.name })), [report]);
  const { shownSet, chips: scopeChips } = useExecShown(execId ?? report.exec?.key, report.paramList, report.from, receiptList);
  const dialogOf = (param) => (reportKey ? { ...param, reportKey } : { ...param, id: execId });
  // the rows of a batch: of an execution here, or of the run folder the file carries
  const isRowRead = !reportKey || report.hasExec;
  const batchList = receiptList.flatMap((one) => one.batchList ?? []);
  const batchDone = report.progress?.batchDone ?? batchList.filter((batch) => batch.state === 'done').length;
  const isBefore = report.isFormatBefore || !report.runList;
  return (
    <>
      {report.problem && <Alert severity="error" sx={{ mt: 2 }}>{report.problem}</Alert>}
      {report.state === 'paused' && report.detail && <Alert severity={report.reason === 'crash' ? 'warning' : 'error'} sx={{ mt: 2, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{report.detail}</Alert>}
      {isBefore && <Alert severity="info" sx={{ mt: 2 }}>{t('Written by a version before: it says nothing of the runs, of what they did, or of the errors they met.')}</Alert>}
      <FigureRow actionText={`${report.progress?.actionDone ?? report.actionCount ?? 0} / ${report.actionCount ?? 0}`} actionNote={report.isComplete ? t('{count} of them clean', { count: report.actionCleanCount ?? 0 }) : ''}
        batchDone={batchDone} batchTotal={report.batchCount ?? batchList.length} count={report.count} />
      <Section title={t('What it was made on')}>
        <KeyValue item={[
          ['Execution', execId ? <ResourceLink key="exec" path={`/check/exec/${execId}`} /> : <SaidLink key="exec" path={`/check/exec/${report.exec?.key}`} name={report.exec?.name} kind="check-exec" />],
          ['State', <Stack key="state" direction="row" spacing={1} sx={{ alignItems: 'center' }}><CheckExecStateChip exec={report} />
            <Typography component="span" variant="body2" color="text.secondary">{reportKey ? t('when the report was written') : ''}</Typography></Stack>],
          ['Plan', <FrozenPlanChip key="plan" id={execId} from={report.from} reportKey={reportKey} why={reportKey ? reportHeldWhy(report, 'plan', t) : ''} />],
          ...(report.exec?.derivedFrom ? [['Derived from the execution', <DerivedFromChip key="derived" derivedFrom={report.exec.derivedFrom} />]] : []),
          ['Run time', report.timeStart ? `${timeShort(report.timeStart)} – ${report.timeEnd ? timeShort(report.timeEnd) : t('going')}` : t('not run yet')],
          ['Report written', timeShort(report.time)],
          ...(report.paramList ?? []).filter((one) => one.type === 'database').map((one) => [`${one.id}`, <Box key={one.id} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
            <SaidLink path={`/database/${one.database}`} name={one.name} />
            <Typography component="span" variant="body2" color="text.secondary">{[one.throughName ? t('through {name}', { name: one.throughName }) : '', one.reading?.time ? t('as read {time}', { time: timeShort(one.reading.time) }) : ''].filter(Boolean).join(' · ')}</Typography>
          </Box>]),
          ['Batches', t('{count} batches of up to {size} rows', { count: report.batchCount ?? 0, size: report.option?.batchSize ?? '' })],
        ]} />
      </Section>
      {reportKey && <HeldSection report={report} reportKey={reportKey} />}
      {!isBefore && <ErrorSection errorList={report.errorList} />}
      <Section title={t('By action')} lead={t('The receipt of each action: a row opens it.')} action={scopeChips}>
        <ScopeShownNote shownSet={shownSet} total={receiptList.length} />
        <ActionTable actionList={receiptList.filter((one) => !shownSet || shownSet.has(one.id))}
          onOpen={(row) => store.dialogOpen('check-exec-action', dialogOf({ action: row.id }))}
          onExportExcel={isRowRead ? (row) => store.dialogOpen('check-excel-export', dialogOf({ name: execId ? report.exec?.name ?? execId : report.name, actionId: row.id })) : undefined} />
      </Section>
      <Section title={t('Batches')} lead={isRowRead ? t('A block per batch, by action, in its state: a block opens the rows of its batch.')
        : t('A block per batch, by action, in its state. The file was written without the execution, so the rows of a batch are not in it: a receipt carries the first rows of each outcome.')}>
        <Card><CardContent>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>{t('Status counts: checked (same / with differences or issues) / total source rows')}</Typography>
          <BlockMap stateList={BATCH_STATE_LIST} sectionList={checkBlockMap(receiptList.filter((one) => !shownSet || shownSet.has(one.id)), t)}
            onBlockClick={isRowRead ? (block, group) => store.dialogOpen('check-exec-batch', dialogOf({ action: group.id, batch: Number(block.id), name: group.label })) : undefined} />
        </CardContent></Card>
      </Section>
      {!isBefore && <RunSection runList={report.runList} />}
      {!isBefore && <LogSection logList={report.logList} />}
      <PrintedSection processLog={report.processLog} />
      <Typography variant="caption" color="text.disabled" component="div" sx={{ mt: 3 }}>{reportKey ? reportPath(reportKey) : `/check/exec/${execId}/report`} · {report.format}{report.versionId ? ` · ${report.versionId}` : ''}</Typography>
    </>
  );
}

// what the file of a report holds with it: the plan as frozen, the execution as it was; each opened, or
// greyed out saying why
function HeldSection({ report, reportKey }) {
  const planWhy = reportHeldWhy(report, 'plan', t);
  const execWhy = reportHeldWhy(report, 'exec', t);
  const card = (title, what, button) => (
    <Card><CardContent sx={{ display: 'flex', flexDirection: 'column', gap: 1, height: '100%', boxSizing: 'border-box' }}>
      <Typography sx={{ fontSize: 14.5, fontWeight: 600 }}>{title}</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{what}</Typography>
      <Box>{button}</Box>
    </CardContent></Card>
  );
  return (
    <Section title={t('In its file')} lead={t('What the file of the report holds with it, as it was when the report was written: it follows none of it.')}>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))' }, gap: 1.25 }}>
        {card(t('The plan, as frozen'), t('Its parameters, its tables and its actions as the execution ran them, read as a document or as its scenes.'),
          <ActionButton icon={<ArticleOutlined />} disabled={Boolean(planWhy)} disabledWhy={planWhy} onClick={() => store.dialogOpen('check-plan-read', { reportKey })}>Read the plan</ActionButton>)}
        {card(t('The execution, as it was'), t('Its state, its workers, its batches and its runs, and the outcome of every row.'),
          <ActionButton icon={<PlayCircleOutline />} disabled={Boolean(execWhy)} disabledWhy={execWhy} onClick={() => store.go(reportPath(reportKey, 'exec'))}>Open the execution</ActionButton>)}
      </Box>
    </Section>
  );
}

// the report of an execution here: the item written when it completed, else what it found so far
export const CheckReportDetail = observer(function CheckReportDetail({ id }) {
  const [report, setReport] = useState(null);
  useEffect(() => { setReport(null); store.call('check/exec/report', { id }).then(setReport).catch((error) => setReport({ error: error.message })); }, [id, store.refreshCount]);
  if (!report) return <Page kind="check-report" title={t('Report')} lead={t('Reading…')} />;
  if (report.error) return <Page kind="check-report" title={t('Report')} lead={report.error} />;
  const notClean = report.actionCount - report.actionCleanCount;
  return (
    <Page kind="check-report" status={report.isClean ? 'completed' : 'warning'} title={t('Report of {name}', { name: report.exec?.name ?? id })}
      badge={report.isLive ? <StatusChip status="pending" label="not complete yet" /> : <StatusChip status={report.isClean ? 'done' : 'warning'} label={report.isClean ? 'clean' : 'not clean'} />}
      lead={report.isLive ? t('The execution is not complete: this is what it found so far, not kept as an item yet.')
        : report.isClean ? t('Every action is clean: every row checked has its row in the target, the same.') : t('{count} of {total} actions are not clean: rows missing in the target, or not the same.', { count: notClean, total: report.actionCount })}
      action={<ReportExportButton id={id} name={report.exec?.name ?? id} variant="contained" />}>
      <ReportBody report={report} execId={id} />
    </Page>
  );
});

// what a report says of its state, in a sentence: as it was when it was written
function reportSentence(report) {
  const time = timeShort(report.time);
  if (report.state === 'complete') return report.isClean ? t('Written {time}, complete: every row checked has its row in the target, the same.', { time })
    : t('Written {time}, complete: {count} of {total} actions are not clean.', { time, count: report.actionCount - report.actionCleanCount, total: report.actionCount });
  return `${t('Written {time}, before the execution was complete.', { time })} ${stateSentence(report)}`;
}

// a report read from a file: as it was written, read only
export const CheckReportFileDetail = observer(function CheckReportFileDetail({ reportKey }) {
  const [report, setReport] = useState(null);
  useEffect(() => { setReport(null); store.call('check/report/get', { key: reportKey }).then(setReport).catch((error) => setReport({ error: error.message })); }, [reportKey, store.refreshCount]);
  const path = reportPath(reportKey);
  if (!report) return <Page kind="check-report" title={store.graph.get(path)?.label ?? t('Report')} lead={t('Reading…')} />;
  if (report.error) return <Page kind="check-report" title={t('Report')} lead={report.error} />;
  return (
    <Page kind="check-report" path={path} status={checkExecStatusOf(report)} title={t('Report of {name}', { name: report.name })} isExample={report.isExample}
      badge={<CheckExecStateChip exec={report} />} lead={reportSentence(report)}
      action={<>
        <ActionButton icon={<ExportIcon />} variant="contained" disabled={!report.hasExec} disabledWhy={t('The file of the report was written without the execution: the rows to write are not in it.')}
          onClick={() => store.dialogOpen('check-excel-export', { reportKey, name: report.name })}>Export to Excel…</ActionButton>
        {!report.isExternal && (
          <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]}
            onChoose={() => store.dialogOpen('check-report-remove', { reportKey, name: report.name })} />
        )}
      </>}>
      <ReportBody report={report} reportKey={reportKey} />
    </Page>
  );
});

// the execution as it was when the report was written, as its file holds it: the page of an execution, read only
export const CheckReportExec = observer(function CheckReportExec({ reportKey }) {
  const [held, setHeld] = useState(null);
  useEffect(() => { setHeld(null); store.call('check/report/exec', { key: reportKey }).then(setHeld).catch((error) => setHeld({ error: error.message })); }, [reportKey, store.refreshCount]);
  const node = store.graph.get(reportPath(reportKey));
  if (!held) return <Page kind="check-exec" title={t('The execution as it was')} lead={t('Reading…')} />;
  if (held.error) return <Page kind="check-exec" title={t('The execution as it was')} lead={held.error} />;
  const view = held.view;
  const planWhy = node && !node.hasPlan ? reportHeldWhy({ hasPlan: false }, 'plan', t) : '';
  return (
    <Page kind="check-exec" path={reportPath(reportKey, 'exec')} status={checkExecStatusOf(view)} title={t('{name}, as it was', { name: view.name })} badge={<CheckExecStateChip exec={view} />}
      lead={`${t('As it was when its report was written, {time}: read only. It follows nothing of the execution, which may have gone on since.', { time: timeShort(held.time) })} ${stateSentence(view)}`}
      action={<ActionButton icon={<ArticleOutlined />} onClick={() => store.go(reportPath(reportKey))}>The report</ActionButton>}>
      <ExecBody data={view} id={view.id} reportKey={reportKey} planWhy={planWhy} />
    </Page>
  );
});

// what a file of a report holds with it, in a few words
const heldText = (row) => [row.hasPlan ? t('the plan') : '', row.hasExec ? t('the execution') : ''].filter(Boolean).join(', ') || t('the report alone');

// the reports read from files: opened where they are (External), or imported
export const CheckReportList = observer(function CheckReportList() {
  const [list, setList] = useState(null);
  useEffect(() => { store.call('check/report/list').then((out) => setList(out.reportList)).catch(() => setList([])); }, [store.refreshCount]);
  const open = () => (isApp() ? fileOpenPick() : fileImportPick());
  return (
    <Page kind="check-report" title={t('Migration check execution reports')}
      lead={t('Reports read from files: what an execution found when its report was written, complete or not, opened where the file is or imported. Each says which execution it is of and follows none of it. The report of an execution here is under that execution.')}
      action={<ActionButton icon={<FileOpenOutlined />} variant="contained" onClick={open}>{isApp() ? 'Open a report file…' : 'Import a report file…'}</ActionButton>}>
      <Section>
        <DataTable tableId="check-report" rowList={list ?? []} rowKey={(row) => row.key} onRowClick={(row) => store.go(reportPath(row.key))}
          empty={list ? 'No report read from a file yet: drop one on the window, or open it here. An execution writes one at any moment: Export a report….' : 'Reading…'}
          columnList={[
            { key: 'name', title: 'Report', render: (row) => <NameCell name={row.name} isExample={row.isExample} isExternal={row.isExternal} /> },
            { key: 'state', title: 'State', isNoWrap: true, render: (row) => <CheckExecStateChip exec={row} /> },
            { key: 'count', title: 'Rows', render: (row) => countText(row.count, t) },
            { key: 'error', title: 'Errors', isNum: true, render: (row) => row.errorCount || '' },
            { key: 'plan', title: 'Made from', render: (row) => <Typography variant="body2" sx={{ fontSize: 13 }}>{planFromText(row.from, t)}</Typography> },
            { key: 'held', title: 'With it', render: (row) => heldText(row) },
            { key: 'time', title: 'Written', isNoWrap: true, render: (row) => timeShort(row.time) },
          ]} />
      </Section>
    </Page>
  );
});

// ---------- writing a report as a file

// A report of an execution written as a file, at any moment of it: one question a step (the plan, the
// execution, the file, then what will be written), then where (the system's dialog), or a download
// A report of an execution written as a file (doc/dmt_impl_execution.md#a-report-as-a-file), of either
// tool: kind check (a migration check execution: check/exec/export) or mig (a migration execution:
// mig-exec/export). A questionnaire: the plan with it, the execution with it, one YAML file or a zip
const EXPORT_KIND = {
  check: { api: 'check/exec', busy: 'check-report-export', stateOf: (exec) => <CheckExecStateChip key="state" exec={exec} />, isComplete: (exec) => exec.state === 'complete',
    noExecText: 'Each receipt carries the first rows of each outcome; the rest stays with the execution here.', what: 'the report: its receipts, its runs, its log, its errors',
    planText: 'Its parameters, its tables and its actions as the execution ran them: read with the report as a document or as its scenes, whatever becomes of the plan.' },
  mig: { api: 'mig-exec', busy: 'mig-report-export', stateOf: (exec) => <StatusChip key="state" status={exec.state === 'exited' ? 'done' : exec.state === 'ongoing' ? 'running' : 'pending'} label={t(exec.state ?? '')} />,
    isComplete: (exec) => exec.state === 'exited', noExecText: 'The report carries the counts of every table and action, and the first record of each failure; every record stays with the execution here.',
    what: 'the report: its counts by table, its actions, its runs, its log, its errors',
    planText: 'Its databases, its tables, its table maps and the actions it compiled to as the execution froze them: read with the report, whatever becomes of the plan.' },
};

export function ReportExportDialog({ id, name, onClose, kind = 'check' }) {
  const K = EXPORT_KIND[kind];
  const [exportFormat, setExportFormat] = useState('pack');
  const [isPlan, setPlan] = useState('with');
  const [isExec, setExec] = useState('without');
  const [lock, setLock] = useState('unlocked');
  const [exec, setExecData] = useState(null);
  const [size, setSize] = useState(null);
  useEffect(() => {
    store.call(`${K.api}/get`, { id }).then(setExecData).catch(() => setExecData(null));
    store.call(`${K.api}/export/size`, { id }).then(setSize).catch(() => setSize(null));
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (kind === 'check' && exportFormat === 'excel') {
    return <CheckExcelExportDialog id={id} name={name} onClose={onClose} />;
  }
  const isExecHeld = isExec === 'with';
  const isLocked = lock === 'locked';
  // a report is written as a pack of one (doc/dmt_impl_pack.md), locked when a person hands it on as what was found
  const write = () => store.run(K.busy, async () => {
    const param = { id, isPlan: isPlan === 'with', isExec: isExecHeld, isLocked };
    const fileName = fileNameOfResource(t('{name} report', { name }));
    if (isApp()) {
      const picked = (await window.dmtApp.fileSavePick({ title: t('Write the report of {name}', { name }), defaultPath: fileName, filterList: filterListOf() })).data?.path;
      if (!picked) return null;
      const out = await store.call(`${K.api}/export`, { ...param, path: picked });
      store.dialogClose();
      return out;
    }
    const out = await store.call(`${K.api}/export`, { ...param, fileName });
    await exportFileDownload('pack/download', out.exportId);
    store.dialogClose();
    return out;
  }, (out) => (out ? t('The report of {name} written to {file}', { name, file: out.path ?? out.fileName }) : t('Nothing was written')));
  const rowCount = size?.rowCount ?? 0;
  const stepList = [
    ...(kind === 'check' ? [{
      id: 'format', label: t('File format'), title: t('What format do you want to export?'), isReady: true,
      lead: t('Choose between a portable report pack (.zip / .yaml) for reopening in this tool, or an Excel workbook (.xlsx) laid out side by side.'),
      body: <ChoiceCards value={exportFormat} onChange={(val) => { setExportFormat(val); }} label={t('File format')} optionList={[
        { value: 'pack', label: t('Report pack (.zip / .yaml)'), description: t('The report, optionally with its frozen plan and execution rows, to open or share in this tool.') },
        { value: 'excel', label: t('Excel workbook (.xlsx)'), description: t('Guided export: choose check items, sheet order, and row outcomes, laid out side by side with problem cells highlighted.') },
      ]} />,
    }] : []),
    { id: 'plan', label: t('The plan'), title: t('Should the file hold the plan the execution ran?'), isReady: true,
      lead: t('The report says which version of which plan it ran either way.'),
      body: <ChoiceCards value={isPlan} onChange={setPlan} label={t('The plan')} optionList={[
        { value: 'with', label: t('With the plan, as frozen'), description: t(K.planText) },
        { value: 'without', label: t('Without it'), description: t('The report says where its plan came from, and nothing more of it.') },
      ]} /> },
    { id: 'exec', label: t('The execution'), title: t('Should the file hold the execution as it was?'), isReady: true,
      lead: t('The execution as it is now: its state, its workers, its batches, its runs, and its run folder with the outcome of every row.'),
      body: <ChoiceCards value={isExec} onChange={setExec} label={t('The execution')} optionList={[
        { value: 'with', label: t('With the execution, as it was'), description: size ? t('Every row can be read from the file: {rows} rows, {count} files, {size} before they are packed.', { rows: rowCount, count: size.fileCount, size: sizeText(size.size) }) : t('Every row can be read from the file.') },
        { value: 'without', label: t('Without it'), description: t(K.noExecText) },
      ]} /> },
    { id: 'lock', label: t('The lock'), title: t('Should the pack be locked?'), isReady: true,
      lead: t('The report is written as a pack. Locked, the hash of every file is kept in it: every tool reading it checks them, and says in red when one does not hold.'),
      body: <ChoiceCards value={lock} onChange={setLock} label={t('The lock')} optionList={[
        { value: 'unlocked', label: t('Not locked'), description: t('A pack like any other: opened, it is read; what it holds can be written again as another pack.') },
        { value: 'locked', label: t('Locked'), description: t('Never changed again, and never unlocked: only an unlocked copy of it can be made. For a report handed on as what was found.') },
      ]} /> },
    { id: 'review', label: t('Review'), title: t('Write this report?'), isReady: true,
      lead: exec && !K.isComplete(exec) ? t('It is not complete: the report says what it found so far, the runs and why they stopped, and the errors met.') : undefined,
      body: (
        <KeyValue item={[
          ['Execution', name],
          ['State now', exec ? K.stateOf(exec) : ''],
          ['What goes in', [t(K.what), isPlan === 'with' ? t('the plan, as frozen') : '', isExecHeld ? t('the execution, as it was, with every row') : ''].filter(Boolean).join(' · ')],
          ['The file', isLocked ? t('A pack, locked') : t('A pack')],
          ['Where', isApp() ? t('Chosen next, in the dialog of the system') : t('Downloaded by the browser')],
        ]} />
      ) },
  ];
  return <StepDialog title={t('Write a report of {name}', { name })} stepList={stepList} finishLabel={isApp() ? t('Choose where…') : t('Download')} finishIcon={<ExportIcon />} busyKey={K.busy} onFinish={write} onClose={onClose} />;
}

const CheckReportExport = (props) => <ReportExportDialog kind="check" {...props} />;

function CheckReportRemove({ reportKey, name, onClose }) {
  return (
    <FormDialog title={t('Remove the report {name}?', { name })} actionLabel={t('Remove')} actionColor="error" busyKey="check-report-remove" onClose={onClose}
      lead={t('The copy of the report imported here goes, with what it held (the plan, the execution and its rows). The file it was imported from stays where it is.')}
      onAction={() => act('check-report-remove', () => store.call('check/report/remove', { key: reportKey }), { go: '/check/report' })} />
  );
}

export const checkReportDialogs = { 'check-report-export': CheckReportExport, 'check-report-remove': CheckReportRemove };

export function CheckReportView({ kind, id, sub }) {
  if (kind === 'exec' && id && sub === 'report') return <CheckReportDetail id={id} />;
  if (kind === 'report' && id && sub === 'exec') return <CheckReportExec reportKey={id} />;
  if (kind === 'report' && id) return <CheckReportFileDetail reportKey={id} />;
  return <CheckReportList />;
}
