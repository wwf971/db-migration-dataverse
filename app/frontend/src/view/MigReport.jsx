// Migration execution reports (doc/dmt_core_mig_exec.md#its-report; as a file:
// doc/dmt_impl_execution.md#a-report-as-a-file): what a migration execution did, at any moment of it.
//
//   /mig-exec/{id}/report       the report of an execution here: an item under it once it is over;
//                               before, built from what its runs left so far (live)        MigReportDetail
//   /mig-report                 the reports read from files (opened as External, or imported) MigReportList
//   /mig-report/{key}           one, as it was written: read only, following nothing         MigReportFileDetail
//   /mig-report/{key}/exec      the execution as it was, when its file holds it               MigReportExec
//
// A report read from a file says which execution it is of, where its plan came from and on which
// databases it ran, and follows none of it: a name is a link while what it names is here (SaidLink).
// What the runs did is drawn by the pieces of the check (CheckRunLog.jsx): the runs, every error, the log.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import { ActionButton, DataTable, Empty, ExportIcon, FormDialog, KeyValue, NameCell, Page, ResourceLink, Section, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { act } from './dialog-act.js';
import { migCountText, planFromText } from './check-data.js';
import { ErrorSection, LogSection, PrintedSection, RunSection, SaidLink } from './CheckRunLog.jsx';

const OUTCOME_LIST = ['created', 'same', 'conflict', 'failed'];
const OUTCOME_HEAD = { created: 'Records created', same: 'Records the same', conflict: 'Records in conflict', failed: 'Records failed' };
const OUTCOME_COLOR = { created: 'success.main', same: 'text.primary', conflict: 'warning.main', failed: 'error.main' };
const reportPath = (key, ...part) => [`/mig-report/${key}`, ...part].join('/');

// what the report says of its execution, in a sentence
function reportSentence(report) {
  if (report.isComplete) return report.isClean ? t('Over: every action done, every record created or the same.') : t('Over: every action done; some records failed or are in conflict.');
  if (report.state === 'exited') return t('Ended by a person before every action was done.');
  if (report.state === 'before') return t('Not run yet when the report was written.');
  return t('{state} when the report was written: what it did so far.', { state: t(report.state ?? '') });
}

// the report itself: where it came from, what it did by table, its runs, every error, the log
function ReportBody({ report, execId, reportKey }) {
  const isLive = Boolean(report.isLive);
  return (
    <>
      {report.problem && <Alert severity="warning" sx={{ mt: 3 }}>{report.problem}</Alert>}
      <Section title={t('What the report is of')}>
        <KeyValue item={[
          ['Execution', execId ? <ResourceLink key="exec" path={`/mig-exec/${execId}`} /> : <SaidLink key="exec" path={`/mig-exec/${report.exec?.key}`} name={report.exec?.name} kind="mig-exec" />],
          ['Made from', planFromText(report.from, t)],
          ['State', `${t(report.state ?? '')}${report.reason ? ` (${t(report.reason)})` : ''}`],
          ['Written', timeShort(report.time) + (isLive ? ` · ${t('live: built now')}` : '')],
          ['Records', migCountText(report.count, t)],
          ['Actions', t('{done} of {total} done', { done: report.progress?.actionDone ?? 0, total: report.progress?.actionTotal ?? 0 })],
          ...((report.paramList ?? []).map((one) => [t(one.id === 'source' ? 'Source' : 'Target'), one.database ? <SaidLink key={one.id} path={`/database/${one.database}`} name={one.name || one.database} kind="database" /> : t('nothing')])),
        ]} />
      </Section>
      <Section title={t('By table')} lead={t('The records of each table map, as the actions migrating or associating them counted them.')}>
        <DataTable tableId="mig-report-table" rowList={report.tableList ?? []} rowKey={(row) => row.key} empty="No table."
          columnList={[
            { key: 'name', title: 'Table', render: (row) => <Box sx={{ minWidth: 150 }}>{row.name}<Typography component="div" variant="body2" color="text.secondary">{`${row.source ?? ''} → ${row.target ?? ''}`}</Typography></Box> },
            ...OUTCOME_LIST.map((key) => ({ key, title: OUTCOME_HEAD[key], isNum: true, render: (row) => (row[key] ? <Typography component="span" variant="body2" sx={{ color: OUTCOME_COLOR[key] }}>{row[key]}</Typography> : 0) })),
          ]} />
      </Section>
      {(report.leftOutList ?? []).length > 0 && (
        <Section title={t('Left out of the plan when it was frozen')}>
          <DataTable rowList={report.leftOutList} rowKey={(row) => row.map}
            columnList={[{ key: 'name', title: 'Table map' }, { key: 'why', title: 'Why', render: (row) => t(row.why) }]} />
        </Section>
      )}
      <RunSection runList={report.runList ?? []} />
      <ErrorSection errorList={report.errorList ?? []} />
      <LogSection logList={report.logList ?? []} />
      {report.processLog && <PrintedSection processLog={report.processLog} />}
      <Typography variant="caption" color="text.disabled" component="div" sx={{ mt: 3 }}>{reportKey ? reportPath(reportKey) : `/mig-exec/${execId}/report`}</Typography>
    </>
  );
}

export const MigReportDetail = observer(function MigReportDetail({ id }) {
  const [report, setReport] = useState(null);
  useEffect(() => { setReport(null); store.call('mig-exec/report', { id }).then(setReport).catch((error) => setReport({ error: error.message })); }, [id, store.refreshCount]);
  const path = `/mig-exec/${id}/report`;
  if (!report) return <Page kind="mig-report" title={t('Report')} lead={t('Reading…')} />;
  if (report.error) return <Page kind="mig-report" title={t('Report')} lead={report.error} />;
  return (
    <Page kind="mig-report" path={path} title={t('Report of {name}', { name: report.exec?.name ?? id })} isWide
      badge={report.isLive ? <StatusChip status="pending" label="not over yet" /> : <StatusChip status={report.isClean ? 'done' : 'warning'} label={report.isClean ? 'clean' : 'not clean'} />}
      lead={reportSentence(report)}
      action={<ActionButton icon={<ExportIcon />} onClick={() => store.dialogOpen('mig-report-export', { id, name: report.exec?.name ?? id })}>{t('Export a report…')}</ActionButton>}>
      <ReportBody report={report} execId={id} />
    </Page>
  );
});

export const MigReportFileDetail = observer(function MigReportFileDetail({ reportKey }) {
  const [report, setReport] = useState(null);
  useEffect(() => { setReport(null); store.call('mig-report/get', { key: reportKey }).then(setReport).catch((error) => setReport({ error: error.message })); }, [reportKey, store.refreshCount]);
  const path = reportPath(reportKey);
  if (!report) return <Page kind="mig-report" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (report.error) return <Page kind="mig-report" title={reportKey} lead={report.error} />;
  return (
    <Page kind="mig-report" path={path} title={report.name} isWide isExample={report.isExample}
      badge={<StatusChip status={report.isClean ? 'done' : report.isComplete ? 'warning' : 'pending'} label={report.isClean ? 'clean' : report.isComplete ? 'not clean' : (report.state ?? '')} />}
      lead={t('A report read from a file: read only. It says which execution it is of and where its plan came from, and follows none of it. {sentence}', { sentence: reportSentence(report) })}
      action={<>
        <ActionButton icon={<ArticleOutlined />} disabled={!report.hasPlan} disabledWhy={t('The file was written without the plan.')} onClick={() => store.dialogOpen('mig-plan-read', { reportKey })}>{t('The plan as frozen')}</ActionButton>
        <ActionButton disabled={!report.hasExec} disabledWhy={t('The file was written without the execution.')} onClick={() => store.go(reportPath(reportKey, 'exec'))}>{t('The execution as it was')}</ActionButton>
        {!report.isExternal && <ActionButton icon={<DeleteOutline />} onClick={() => store.dialogOpen('mig-report-remove', { reportKey, name: report.name })}>{t('Remove…')}</ActionButton>}
      </>}>
      <ReportBody report={report} reportKey={reportKey} />
    </Page>
  );
});

// the execution as it was when its report was written: what its page said then
export const MigReportExec = observer(function MigReportExec({ reportKey }) {
  const [held, setHeld] = useState(null);
  useEffect(() => { setHeld(null); store.call('mig-report/exec', { key: reportKey }).then(setHeld).catch((error) => setHeld({ error: error.message })); }, [reportKey]);
  const path = reportPath(reportKey, 'exec');
  if (!held) return <Page kind="mig-exec" title={t('The execution as it was')} lead={t('Reading…')} />;
  if (held.error) return <Page kind="mig-exec" title={t('The execution as it was')} lead={held.error} />;
  const view = held.view ?? {};
  const actionList = Object.entries(view.actionById ?? {}).map(([id, one]) => ({ id, ...one }));
  return (
    <Page kind="mig-exec" path={path} title={t('{name}, as it was', { name: view.name ?? reportKey })} isWide
      lead={t('The migration execution as it was {time}, read from the file of a report: read only. Every record of it is read from the run folder the file carries.', { time: timeShort(held.time) })}>
      <Section title={t('What it was')}>
        <KeyValue item={[['State', `${t(view.state ?? '')}${view.reason ? ` (${t(view.reason)})` : ''}`], ['Made from', planFromText(view.from, t)], ['Records', migCountText(view.count, t)],
          ['Run folder', held.hasRunFolder ? t('carried by the file') : t('not carried')]]} />
      </Section>
      <Section title={t('Actions')}>
        <Box sx={{ maxHeight: 520, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <DataTable tableId="mig-report-exec-action" rowList={actionList} rowKey={(row) => row.id} empty="No action."
            columnList={[{ key: 'id', title: 'Action' }, { key: 'status', title: 'State', isNoWrap: true, render: (row) => <StatusChip status={row.status === 'done' ? 'done' : row.status === 'failed' ? 'failed' : 'pending'} label={t(row.status)} /> },
              { key: 'count', title: 'Records', render: (row) => (row.count ? migCountText(row.count, t) : '') }]} />
        </Box>
      </Section>
      <RunSection runList={view.runList ?? []} />
      <ErrorSection errorList={view.errorList ?? []} />
    </Page>
  );
});

export const MigReportList = observer(function MigReportList() {
  const list = store.listShown(store.migReportList);
  return (
    <Page kind="mig-report" title={t('Migration execution reports')}
      lead={t('Reports read from files: what a migration execution did when its report was written, complete or not, opened where the file is or imported. Each says which execution it is of and follows none of it. A report of an execution here is under the execution.')}>
      <Section>
        <DataTable tableId="mig-report" rowList={list} rowKey={(row) => row.key} onRowClick={(row) => store.go(reportPath(row.key))}
          empty="No report read from a file yet: drop one on the window, or import it from the menu of the header."
          columnList={[
            { key: 'name', title: 'Report', render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'state', title: 'State', isNoWrap: true, render: (row) => <StatusChip status={row.isClean ? 'done' : row.isComplete ? 'warning' : 'pending'} label={row.isClean ? 'clean' : row.isComplete ? 'not clean' : (row.state ?? '')} /> },
            { key: 'from', title: 'Made from', render: (row) => planFromText(row.from, t) },
            { key: 'count', title: 'Records', render: (row) => migCountText(row.count, t) },
            { key: 'held', title: 'With it', render: (row) => [row.hasPlan ? t('the plan') : '', row.hasExec ? t('the execution') : ''].filter(Boolean).join(', ') || t('the report alone') },
            { key: 'time', title: 'Written', isNoWrap: true, render: (row) => timeShort(row.time) },
          ]} />
      </Section>
    </Page>
  );
});

function MigReportRemove({ reportKey, name, onClose }) {
  return (
    <FormDialog title={t('Remove the report {name}?', { name })} actionLabel={t('Remove')} actionColor="error" busyKey="mig-report-remove" onClose={onClose}
      lead={t('The copy of the report imported here goes, with what it held (the plan, the execution and its records). The file it was imported from stays where it is.')}
      onAction={() => act('mig-report-remove', () => store.call('mig-report/remove', { key: reportKey }), { go: '/mig-report' })} />
  );
}

export const migReportDialogs = { 'mig-report-remove': MigReportRemove };

// the page of a path of the reports: the report of an execution here, the list, a file, the execution as it was
export function MigReportView({ id, sub }) {
  if (id && sub === 'exec') return <MigReportExec reportKey={id} />;
  if (id) return <MigReportFileDetail reportKey={id} />;
  return <MigReportList />;
}

// what Empty would say when a list is missing; kept for the pages that import it
export { Empty };
