// What the runs of a check execution did (doc/chk_impl_ui.md#what-the-runs-did), as the page of an
// execution and a report show it, from what the backend tells of its journal (dmt/check/check_log.py):
//
//   RunSection     every run: when it started and stopped, where, how it ended, its requests, its error
//   ErrorSection   every error met (a batch failing, tried again or given up; a worker not answering; a
//                  batch given back; a crash; rows that could not be judged): a row opens it whole
//   LogSection     the log of what the runs did, line by line (the general LogList: picked, copied),
//                  narrowed to the warnings and errors by a chip
//   PrintedSection what the detached runs printed (run.log), its end
//   SaidLink       a resource a report names: a link while it is here, else its name as said
import { useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import InfoOutlined from '@mui/icons-material/InfoOutlined';
import WarningAmberOutlined from '@mui/icons-material/WarningAmberOutlined';
import { DataTable, DetailDialog, Empty, ResourceIcon, ResourceLink, Section, StatusChip, sizeText, timeShort } from '@wwf971/react-comp-misc/mui';
import { LogList } from '@wwf971/react-comp-misc/mui/LogList.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { ERROR_KIND_LABEL, LOG_LEVEL_COLOR, LOG_LEVEL_LABEL, levelCountText, logLineText, logWhereText, runEndLabel } from './check-data.js';

const LEVEL_ICON = {
  info: <InfoOutlined sx={{ fontSize: 16, color: LOG_LEVEL_COLOR.info }} />,
  warning: <WarningAmberOutlined sx={{ fontSize: 16, color: LOG_LEVEL_COLOR.warning }} />,
  error: <ErrorOutline sx={{ fontSize: 16, color: LOG_LEVEL_COLOR.error }} />,
};
const RUN_STATUS = { completed: 'done', paused: 'paused', stopped: 'paused', scope: 'paused', breakpoint: 'paused', failed: 'failed', interrupted: 'interrupted' };
const firstLine = (text) => String(text ?? '').trim().split('\n')[0];

// a resource a report or an execution as it was names: a link while it is here; else its name as the
// report says it (it relates to nothing: what it ran on may be elsewhere, or gone)
export const SaidLink = observer(function SaidLink({ path, name, kind }) {
  if (path && store.graph.get(path)) return <ResourceLink path={path} />;
  return (
    <Box component="span" title={t('Not here: the report says it, and follows none of it')}
      sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, pl: 0.25, pr: 0.75, py: 0.125, verticalAlign: 'middle', color: 'text.secondary' }}>
      <ResourceIcon kind={kind ?? path?.split('/')[1]} size={20} />
      <Typography component="span" noWrap sx={{ fontSize: 'inherit' }}>{name || path?.split('/').pop() || ''}</Typography>
    </Box>
  );
});

export function RunSection({ runList }) {
  return (
    <Section title={t('Runs')} lead={t('When each run started and stopped, where it ran, and how it ended. A run goes on from where the one before stopped.')}>
      <DataTable rowList={runList ?? []} rowKey={(row) => row.runId ?? row.index} empty="No run yet." tableId="check-run"
        columnList={[{ key: 'index', title: 'Run', isNum: true },
          { key: 'timeStart', title: 'Started', isNoWrap: true, render: (row) => timeShort(row.timeStart) },
          { key: 'timeEnd', title: 'Stopped', isNoWrap: true, render: (row) => (row.timeEnd ? timeShort(row.timeEnd) : '') },
          { key: 'reason', title: 'How it ended', isNoWrap: true, render: (row) => <StatusChip status={RUN_STATUS[row.reason] ?? 'running'} label={runEndLabel(row.reason)} /> },
          { key: 'host', title: 'Where', isNoWrap: true, render: (row) => (row.host ? `${row.host}${row.pid ? ` · ${row.pid}` : ''}` : '') },
          { key: 'request', title: 'Requests', isNum: true, render: (row) => row.requestCount || (Object.values(row.stat ?? {}).reduce((sum, one) => sum + (one?.request || 0), 0) || '') },
          { key: 'error', title: 'Error', render: (row) => <Typography variant="body2" component="span" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>{row.error ? firstLine(row.error).slice(0, 200) : ''}</Typography> }]} />
    </Section>
  );
}

// where an error is, what it is about, and its first line; a row opens it whole
export function ErrorSection({ errorList }) {
  const list = errorList ?? [];
  return (
    <Section title={t('Errors')} lead={list.length ? t('Every error the runs met, in the order they met them: a row opens it whole, with where it was raised.') : undefined}
      action={list.length ? <Typography variant="body2" color="text.secondary">{levelCountText(list, t)}</Typography> : null}>
      {list.length === 0 ? <Empty>{t('No error met.')}</Empty> : (
        <DataTable rowList={list} rowKey={(row) => `${row.index ?? ''}:${row.kind}:${row.time ?? ''}:${row.action ?? row.table ?? ''}:${row.outcome ?? ''}`} tableId="check-error" onRowClick={(row) => store.dialogOpen('check-error', { error: row })}
          columnList={[
            { key: 'level', title: '', width: 28, render: (row) => <Box sx={{ display: 'flex' }} aria-label={t(LOG_LEVEL_LABEL[row.level] ?? row.level)}>{LEVEL_ICON[row.level] ?? LEVEL_ICON.info}</Box> },
            { key: 'time', title: 'When', isNoWrap: true, render: (row) => (row.time ? timeShort(row.time) : '') },
            { key: 'run', title: 'Run', isNum: true, render: (row) => row.run ?? '' },
            { key: 'kind', title: 'What', isNoWrap: true, render: (row) => t(ERROR_KIND_LABEL[row.kind] ?? row.kind) },
            { key: 'where', title: 'Where', render: (row) => <Typography variant="body2" component="span" sx={{ fontSize: 13 }}>{logWhereText(row, t)}</Typography> },
            { key: 'attempt', title: 'Attempt', isNoWrap: true, render: (row) => (row.attempt ? (row.isFinal ? t('{attempt}, given up', { attempt: row.attempt }) : t('{attempt}, tried again', { attempt: row.attempt })) : row.count ? t('{count} rows', { count: row.count }) : '') },
            { key: 'message', title: 'Message', render: (row) => <Typography variant="body2" component="span" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>{firstLine(row.message).slice(0, 240)}</Typography> },
          ]} />
      )}
    </Section>
  );
}

// one error whole: what it is about, its message and where it was raised (lines picked and copied)
function CheckError({ error, onClose }) {
  const lineList = useMemo(() => [...String(error.message ?? '').split('\n'), ...(error.trace ? ['', ...String(error.trace).split('\n')] : [])]
    .map((text, index) => ({ index, text })), [error]);
  return (
    <DetailDialog title={`${t(ERROR_KIND_LABEL[error.kind] ?? error.kind)}: ${logWhereText(error, t)}`} width="lg" onClose={onClose}
      lead={[error.time ? timeShort(error.time) : '', error.run ? t('run {run}', { run: error.run }) : '', error.attempt ? (error.isFinal ? t('attempt {attempt}, given up', { attempt: error.attempt }) : t('attempt {attempt}, tried again', { attempt: error.attempt })) : ''].filter(Boolean).join(' · ')}>
      <LogList label="The error" rowList={lineList} rowKey={(row) => row.index} textOf={(row) => row.text}
        sx={{ flex: 1, minHeight: 0, border: 1, borderColor: 'divider', borderRadius: 1.5, overflow: 'hidden', bgcolor: 'background.paper' }}
        renderRow={(row) => <Typography component="span" sx={{ fontFamily: 'ui-monospace, Menlo, Consolas, monospace', fontSize: 12, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', minWidth: 0 }}>{row.text || ' '}</Typography>} />
    </DetailDialog>
  );
}

// the log: a line per thing the runs did, in their order; the warnings and errors alone at a click
export function LogSection({ logList }) {
  const [isProblemOnly, setProblemOnly] = useState(false);
  const all = logList ?? [];
  const shown = isProblemOnly ? all.filter((line) => line.level !== 'info') : all;
  const textOf = (line) => [line.time ?? '', t(LOG_LEVEL_LABEL[line.level] ?? line.level), line.run ? t('run {run}', { run: line.run }) : '', logLineText(line, t)].filter(Boolean).join('  ');
  return (
    <Section title={t('Log')} lead={t('What the runs did, line by line: when each started and stopped, the workers asked, the batches cut, what failed. Lines are picked and copied as files are in a file manager.')}
      action={(
        <Stack direction="row" spacing={0.75}>
          <Chip size="small" label={t('Every line')} color={isProblemOnly ? 'default' : 'primary'} variant={isProblemOnly ? 'outlined' : 'filled'} onClick={() => setProblemOnly(false)} />
          <Chip size="small" label={t('Warnings and errors')} color={isProblemOnly ? 'primary' : 'default'} variant={isProblemOnly ? 'filled' : 'outlined'} onClick={() => setProblemOnly(true)} />
        </Stack>
      )}>
      <LogList label="Log" rowList={shown} rowKey={(line) => line.index} textOf={textOf} summary={levelCountText(all, t)} empty={isProblemOnly ? 'No warning, no error.' : 'Nothing yet: the log starts when the execution is made.'}
        sx={{ maxHeight: 420, border: 1, borderColor: 'divider', borderRadius: 1.5, overflow: 'hidden', bgcolor: 'background.paper' }}
        renderRow={(line) => (
          <>
            <Box sx={{ flex: 'none', display: 'flex', pt: '2px' }} aria-label={t(LOG_LEVEL_LABEL[line.level] ?? line.level)}>{LEVEL_ICON[line.level] ?? LEVEL_ICON.info}</Box>
            <Typography component="span" color="text.secondary" sx={{ flex: 'none', fontSize: 12.5, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>{line.time ? timeShort(line.time) : ''}</Typography>
            <Typography component="span" color="text.secondary" sx={{ flex: 'none', width: '4.5em', fontSize: 12.5, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>{line.run ? t('run {run}', { run: line.run }) : ''}</Typography>
            <Typography component="span" sx={{ fontSize: 13, minWidth: 0, overflowWrap: 'anywhere', color: line.level === 'info' ? 'text.primary' : LOG_LEVEL_COLOR[line.level] }}>{logLineText(line, t)}</Typography>
          </>
        )} />
    </Section>
  );
}

// what the detached runs printed (run.log), its end: where a crash says what happened
export function PrintedSection({ processLog }) {
  const lineList = useMemo(() => String(processLog?.text ?? '').replace(/\n$/, '').split('\n').map((text, index) => ({ index, text })), [processLog]);
  if (!processLog?.text) return null;
  return (
    <Section title={t('What the runs printed')} lead={processLog.isCut ? t('The end of what the runs printed ({size} in all): what a run that crashed says of itself is here.', { size: sizeText(processLog.size) })
      : t('Everything the runs printed: what a run that crashed says of itself is here.')}>
      <LogList label="What the runs printed" rowList={lineList} rowKey={(row) => row.index} textOf={(row) => row.text}
        sx={{ maxHeight: 320, border: 1, borderColor: 'divider', borderRadius: 1.5, overflow: 'hidden', bgcolor: 'background.paper' }}
        renderRow={(row) => <Typography component="span" sx={{ fontFamily: 'ui-monospace, Menlo, Consolas, monospace', fontSize: 12, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', minWidth: 0 }}>{row.text || ' '}</Typography>} />
    </Section>
  );
}

export const checkRunLogDialogs = { 'check-error': CheckError };
