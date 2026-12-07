// A result of the plugin Query (doc/dmt_impl_plugin_query.md#in-the-app): what a run answered, read a page
// of rows at a time. Shown under the query that was run and on the page of a result kept.
//
//   <ResultView ctx resultId onChange? />     its state (running: how far it is, Stop), what it says of
//                                             itself, its rows in columns, a row read whole by a click
//   useResult(ctx, resultId)                  a result read, and read again while it runs
//   dialogs                                   plugin-query-row (a row read whole), plugin-query-keep,
//                                             plugin-query-excel, plugin-query-result-remove, plugin-query-fetchxml
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import BookmarkAddOutlined from '@mui/icons-material/BookmarkAddOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import StopOutlined from '@mui/icons-material/StopOutlined';
import { ActionButton, DataTable, DetailDialog, Empty, FormDialog, FormStack, StatusChip, timeShort, useInterval } from '@wwf971/react-comp-misc/mui';
import { CodeEditor } from '@wwf971/react-comp-misc/mui/CodeEditor.jsx';
import { PagerBar } from '@wwf971/react-comp-misc/mui/PagerBar.jsx';
import { store } from '../../store.js';
import { t } from '../../i18n.js';
import { uiState } from '../../ui-state.js';
import { ExcelLanguageField } from '../export-file.jsx';
import { resultCancel, resultExcel, resultKeep, resultRemove } from './query-act.js';
import { STATE_LABEL, STATE_STATUS, cellHeld, cellIsLabelled, cellShown, columnIsNumber, progressText, resultCountText } from './query-data.js';

const POLL_MS = 700;

// a result as the backend holds it now; while it runs it is asked again, and once more when it is over
export function useResult(ctx, resultId) {
  const [result, setResult] = useState(null);
  const read = () => {
    if (!resultId) return Promise.resolve();
    return ctx.call('plugin/query/result/get', { id: resultId }).then((out) => setResult(out)).catch((error) => setResult({ id: resultId, state: 'failed', error: error.message, isGone: true }));
  };
  useEffect(() => { setResult(null); read(); }, [resultId, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  useInterval(read, POLL_MS, Boolean(resultId) && (!result || result.state === 'running'));
  return resultId ? result : null;
}

// the heading of a column: its display name, its key under it when the two differ
function ColumnHead({ column }) {
  const isNamed = column.name && column.name !== column.key;
  return (
    <Box sx={{ minWidth: 0, textAlign: columnIsNumber(column) ? 'right' : 'left' }}>
      <Box component="span" sx={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{isNamed ? column.name : column.key}</Box>
      {isNamed && <Box component="span" sx={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 11, fontWeight: 400, color: 'text.secondary' }}>{column.key}</Box>}
    </Box>
  );
}

const cellSx = { display: 'block', maxWidth: 360, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' };

// the rows of a result, a page at a time
const ResultRows = observer(function ResultRows({ ctx, result }) {
  const limit = uiState.get('plugin.pageLimit');
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState(null);
  const [isBusy, setBusy] = useState(false);
  const isRunning = result.state === 'running';
  const read = () => {
    setBusy(true);
    return ctx.call('plugin/query/result/rows', { id: result.id, offset, limit })
      .then((out) => setPage(out)).catch(() => setPage({ rowList: [], offset, total: 0 })).finally(() => setBusy(false));
  };
  useEffect(() => { read(); }, [result.id, offset, limit, result.state]); // eslint-disable-line react-hooks/exhaustive-deps
  // while it runs, the first page fills as the rows arrive
  useInterval(read, POLL_MS * 2, isRunning && offset === 0);
  const columnList = useMemo(() => {
    // of a result still running the columns are not decided yet: those the rows read so far hold
    const known = result.columnList?.length ? result.columnList : [...new Set((page?.rowList ?? []).flatMap((row) => Object.keys(row.v ?? {})))].map((key) => ({ key }));
    return [
      { key: '#', title: 'No.', isNum: true, isTight: true, render: (row) => (row.index + 1).toLocaleString('en-US') },
      ...known.map((column) => ({ key: `c:${column.key}`, title: column.key, titleNode: <ColumnHead column={column} />, isNum: columnIsNumber(column), isNoWrap: true,
        render: (row) => <Box component="span" sx={cellSx} title={cellShown(row.row, column)}>{cellShown(row.row, column)}</Box> })),
    ];
  }, [result.columnList, page]);
  const rowList = (page?.rowList ?? []).map((row, index) => ({ index: (page?.offset ?? 0) + index, row }));
  const total = isRunning ? (page?.total ?? 0) : Number(result.rowCount ?? page?.total ?? 0);
  if (!page) return <LinearProgress />;
  if (total === 0 && !isRunning) return <Empty>{t('The query answered no row.')}</Empty>;
  return (
    <Stack spacing={1}>
      <Stack direction="row" spacing={2} sx={{ alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', rowGap: 0.5 }}>
        <Typography variant="body2" color="text.secondary">{t('A click on a row shows it whole.')}</Typography>
        <PagerBar offset={page.offset} limit={limit} total={total} isBusy={isBusy} label="Rows of the result"
          onChange={(next) => { if (next.limit !== limit) uiState.set('plugin.pageLimit', next.limit); setOffset(next.offset); }} />
      </Stack>
      <DataTable columnList={columnList} rowList={rowList} rowKey={(row) => row.index} empty="No row on this page."
        onRowClick={(row) => store.dialogOpen('plugin-query-row', { result, row: row.row, index: row.index })} />
    </Stack>
  );
});

// what a result is, said in a line, with what is done to it
export const ResultView = observer(function ResultView({ ctx, resultId, isKeptPage = false }) {
  const result = useResult(ctx, resultId);
  if (!resultId) return <Empty>{t('Not run yet. Run shows its rows here.')}</Empty>;
  if (!result) return <LinearProgress />;
  if (result.isGone) return <Empty>{t('This result is not here any more.')}</Empty>;
  const isRunning = result.state === 'running';
  const isReadable = !isRunning && Number(result.rowCount ?? 0) > 0;
  const whyNot = isRunning ? t('It is still running: a moment.') : t('It holds no row.');
  return (
    <Stack spacing={1.5}>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <StatusChip status={STATE_STATUS[result.state] ?? 'pending'} label={STATE_LABEL[result.state] ?? result.state} />
        <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums', flex: 1, minWidth: 200 }}>
          {isRunning ? progressText(result, t) : result.state === 'failed' ? '' : resultCountText(result, t)}
          {!isRunning && result.timeStart ? ` · ${t('run {time}', { time: timeShort(result.timeStart) })}` : ''}
          {result.database?.name ? ` · ${result.database.name}` : ''}
        </Typography>
        {isRunning && <ActionButton size="small" icon={<StopOutlined />} busyKey="plugin-query-cancel" onClick={() => resultCancel(ctx, result.id)}>Stop</ActionButton>}
        {!isKeptPage && !result.isKept && (
          <ActionButton size="small" icon={<BookmarkAddOutlined />} disabled={isRunning || result.state === 'failed'} disabledWhy={isRunning ? t('It is still running: a moment.') : t('A run that failed holds nothing to keep.')}
            onClick={() => store.dialogOpen('plugin-query-keep', { ctx, result })}>Keep this result…</ActionButton>
        )}
        <ActionButton size="small" icon={<FileDownloadOutlined />} disabled={!isReadable} disabledWhy={whyNot} onClick={() => store.dialogOpen('plugin-query-excel', { ctx, result })}>Excel…</ActionButton>
      </Stack>
      {isRunning && <LinearProgress variant={result.progress?.total ? 'determinate' : 'indeterminate'} value={result.progress?.total ? Math.min(100, (100 * (result.progress.done ?? 0)) / result.progress.total) : undefined} />}
      {result.state === 'failed' && <Typography variant="body2" color="error" sx={{ overflowWrap: 'anywhere' }}>{t('The database refused the query: {why}', { why: result.error ?? '' })}</Typography>}
      {result.state === 'interrupted' && <Typography variant="body2" color="warning.main">{t('The run was cut short (the app was closed while it ran): the rows read until then are here.')}</Typography>}
      {result.state === 'cancelled' && <Typography variant="body2" color="text.secondary">{t('Stopped: the rows read until then are here.')}</Typography>}
      {result.state !== 'failed' && <ResultRows ctx={ctx} result={result} />}
    </Stack>
  );
});

// ---------- the forms

// a row read whole: every column with what is shown of it, and what the database holds when that differs
function RowDetail({ result, row, index, onClose }) {
  const columnList = result.columnList?.length ? result.columnList : Object.keys(row.v ?? {}).map((key) => ({ key }));
  const isAnyLabelled = columnList.some((column) => cellIsLabelled(row, column));
  return (
    <DetailDialog title={t('Row {number}', { number: (index + 1).toLocaleString('en-US') })} onClose={onClose}>
      <DataTable rowList={columnList} rowKey={(column) => column.key} columnList={[
        { key: 'column', title: 'Column', render: (column) => <ColumnHead column={{ ...column, type: '', aggregate: '' }} /> },
        { key: 'value', title: 'Value', render: (column) => <Box component="span" sx={{ overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }}>{cellShown(row, column)}</Box> },
        ...(isAnyLabelled ? [{ key: 'held', title: 'As the database holds it', render: (column) => (cellIsLabelled(row, column) ? <Box component="span" sx={{ overflowWrap: 'anywhere', color: 'text.secondary' }}>{cellHeld(row, column)}</Box> : '') }] : []),
      ]} />
    </DetailDialog>
  );
}

function ResultKeep({ ctx, result, onClose }) {
  const [name, setName] = useState(() => `${result.name} ${timeShort(result.timeStart)}`);
  return (
    <FormDialog title={t('Keep this result')} actionLabel={t('Keep')} actionIcon={<BookmarkAddOutlined />} busyKey="plugin-query-keep" isDisabled={!name.trim()} actionWhy={t('Give it a name.')}
      onAction={() => resultKeep(ctx, result.id, name.trim())} onClose={onClose}
      lead={t('It is kept with the query as it was when it ran, and its rows: looked at later, and written as Excel, whatever becomes of the query. The next run does not replace it.')}>
      <FormStack>
        <TextField label={t('Name')} value={name} autoFocus onChange={(event) => setName(event.target.value)} />
      </FormStack>
    </FormDialog>
  );
}

const ResultExcel = observer(function ResultExcel({ ctx, result, onClose }) {
  const language = uiState.get('plugin.excelLanguage');
  return (
    <FormDialog title={t('Export as Excel')} actionLabel={t('Export')} actionIcon={<FileDownloadOutlined />} busyKey="plugin-query-excel" onAction={() => resultExcel(ctx, result, language)} onClose={onClose}
      lead={t('A workbook of this result: what was asked (the query as written, the FetchXML sent), then its {count} rows as the database shows them, and as it holds them.', { count: Number(result.rowCount ?? 0).toLocaleString('en-US') })}>
      <FormStack>
        <ExcelLanguageField value={language} onChange={(next) => uiState.set('plugin.excelLanguage', next)} />
      </FormStack>
    </FormDialog>
  );
});

function ResultRemove({ ctx, result, onClose }) {
  return (
    <FormDialog title={t('Remove {name}?', { name: result.name })} actionLabel={t('Remove')} actionColor="error" actionIcon={<DeleteOutline />} busyKey="plugin-query-result-remove"
      onAction={() => resultRemove(ctx, result.id)} onClose={onClose} lead={t('Its rows and the query it kept are taken away for good.')} />
  );
}

// the FetchXML a query is sent as, read only
function FetchXmlShown({ fetchXml, onClose }) {
  return (
    <DetailDialog title={t('The FetchXML sent')} onClose={onClose} isLarge>
      <Box sx={{ height: '100%', minHeight: 320, border: 1, borderColor: 'divider', borderRadius: 1, overflow: 'hidden' }}>
        <CodeEditor lang="xml" label="FetchXML" value={fetchXml} isReadOnly />
      </Box>
    </DetailDialog>
  );
}

export const queryResultDialogs = { 'plugin-query-row': RowDetail, 'plugin-query-keep': ResultKeep, 'plugin-query-excel': ResultExcel, 'plugin-query-result-remove': ResultRemove, 'plugin-query-fetchxml': FetchXmlShown };
