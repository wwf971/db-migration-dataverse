// A result of the plugin Table comparison (doc/dmt_impl_plugin_table_compare.md#in-the-app): what a run found,
// read a page of rows at a time. Shown under the comparison that was run and on the page of a result kept.
//
//   <ResultView ctx resultId isKeptPage? />   its state (running: how far it is, Stop), what it found as a
//                                             count per outcome (a click shows the rows of that outcome), the
//                                             rows in columns, the cells that differ marked, a row read whole by a click
//   useResult(ctx, resultId)                  a result read, and read again while it runs
//   dialogs                                   plugin-compare-row (a row read whole), plugin-compare-keep,
//                                             plugin-compare-excel, plugin-compare-result-remove
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import BookmarkAddOutlined from '@mui/icons-material/BookmarkAddOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import StopOutlined from '@mui/icons-material/StopOutlined';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import { ActionButton, DataTable, DetailDialog, Empty, FormDialog, FormStack, StatusChip, TwoLine, timeShort, useInterval } from '@wwf971/react-comp-misc/mui';
import { FactTile, FactTileGrid } from '@wwf971/react-comp-misc/mui/FactTile.jsx';
import { PagerBar } from '@wwf971/react-comp-misc/mui/PagerBar.jsx';
import { store } from '../../store.js';
import { t } from '../../i18n.js';
import { uiState } from '../../ui-state.js';
import { ExcelLanguageField } from '../export-file.jsx';
import { resultCancel, resultExcel, resultKeep, resultRemove } from './compare-act.js';
import {
  SET_COLOR, SET_EMPTY, SET_LABEL, SET_LIST, SET_WHAT, SIDE_LIST, STATE_LABEL, STATE_STATUS, countOf, identifyTextOf, problemCountOf, progressText, resultSummaryText, rowCellOf, rowColumnList, rowDetailList, rowIsDiff,
  setFirstOf, tableLabelOf,
} from './compare-data.js';

const POLL_MS = 700;
const numberText = (value) => Number(value ?? 0).toLocaleString('en-US');
// a cell that differs, marked: the amber of something to look at, as the workbook fills it
const DIFF_SX = { bgcolor: 'rgba(237, 108, 2, 0.16)', borderRadius: 0.5, px: 0.5, mx: -0.5 };
const cellSx = { display: 'inline-block', maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', verticalAlign: 'bottom', fontVariantNumeric: 'tabular-nums' };

// a result as the backend holds it now; while it runs it is asked again, and once more when it is over
export function useResult(ctx, resultId) {
  const [result, setResult] = useState(null);
  const read = () => {
    if (!resultId) return Promise.resolve();
    return ctx.call('plugin/table-compare/result/get', { id: resultId }).then((out) => setResult(out)).catch((error) => setResult({ id: resultId, state: 'failed', error: error.message, isGone: true }));
  };
  useEffect(() => { setResult(null); read(); }, [resultId, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  useInterval(read, POLL_MS, Boolean(resultId) && (!result || result.state === 'running'));
  return resultId ? result : null;
}

// the heading of a column of the rows: its column, the side it is of under it when both sides are shown
function ColumnHead({ column }) {
  return (
    <Box sx={{ minWidth: 0 }}>
      <Box component="span" sx={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{column.kind === 'value' ? column.title : t(column.title)}</Box>
      {column.sub && <Box component="span" sx={{ display: 'block', fontSize: 11, fontWeight: 400, color: 'text.secondary' }}>{t(column.sub)}</Box>}
    </Box>
  );
}

// which outcome is shown: one button an outcome, its count beside its word (in its color when there are rows of it)
function SetSwitch({ result, value, onChange }) {
  return (
    <ToggleButtonGroup exclusive size="small" value={value} onChange={(event, next) => { if (next) onChange(next); }} aria-label={t('Which rows are shown')} sx={{ flexWrap: 'wrap' }}>
      {SET_LIST.map((set) => {
        const count = countOf(result, set);
        return (
          <ToggleButton key={set} value={set} title={t(SET_WHAT[set])} sx={{ px: 1.25, py: 0.375, gap: 0.75, textTransform: 'none', fontSize: 13 }}>
            {t(SET_LABEL[set])}
            <Box component="span" sx={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums', color: count ? SET_COLOR[set] : 'text.disabled' }}>{numberText(count)}</Box>
          </ToggleButton>
        );
      })}
    </ToggleButtonGroup>
  );
}

// the rows of one outcome of a result, a page at a time
const ResultRows = observer(function ResultRows({ ctx, result, set }) {
  const limit = uiState.get('plugin.pageLimit');
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState(null);
  const [isBusy, setBusy] = useState(false);
  const isRunning = result.state === 'running';
  useEffect(() => { setOffset(0); setPage(null); }, [result.id, set]);
  const read = () => {
    setBusy(true);
    return ctx.call('plugin/table-compare/result/rows', { id: result.id, set, offset, limit })
      .then((out) => setPage(out)).catch(() => setPage({ set, rowList: [], offset, total: 0 })).finally(() => setBusy(false));
  };
  useEffect(() => { read(); }, [result.id, set, offset, limit, result.state]); // eslint-disable-line react-hooks/exhaustive-deps
  // while it runs, the first page fills as the rows are judged
  useInterval(read, POLL_MS * 2, isRunning && offset === 0);
  const columnList = useMemo(() => [
    { key: '#', title: 'No.', isNum: true, isTight: true, render: (row) => numberText(row.index + 1) },
    ...rowColumnList(result, set).map((column) => ({ key: column.key, title: column.title, titleNode: <ColumnHead column={column} />, isNoWrap: true,
      render: (row) => { const text = rowCellOf(row.row, column); return <Box component="span" sx={{ ...cellSx, ...(rowIsDiff(row.row, column) ? DIFF_SX : {}) }} title={text}>{text}</Box>; } })),
  ], [result, set]);
  if (!page || page.set !== set) return <LinearProgress />;
  const total = isRunning ? page.total ?? 0 : countOf(result, set) || page.total || 0;
  if (total === 0) return <Empty>{t(isRunning ? 'No row of this outcome so far.' : SET_EMPTY[set])}</Empty>;
  const rowList = page.rowList.map((row, index) => ({ index: page.offset + index, row }));
  return (
    <Stack spacing={1}>
      <Stack direction="row" spacing={2} sx={{ alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', rowGap: 0.5 }}>
        <Typography variant="body2" color="text.secondary">{t('A click on a row shows both of its sides, column by column.')}</Typography>
        <PagerBar offset={page.offset} limit={limit} total={total} isBusy={isBusy} label="Rows of the result"
          onChange={(next) => { if (next.limit !== limit) uiState.set('plugin.pageLimit', next.limit); setOffset(next.offset); }} />
      </Stack>
      <DataTable columnList={columnList} rowList={rowList} rowKey={(row) => `${set}:${row.index}`} empty="No row on this page."
        onRowClick={(row) => store.dialogOpen('plugin-compare-row', { result, set, row: row.row, index: row.index })} />
    </Stack>
  );
});

// what was compared, as a result froze it: its two sides alike, and how a row found its row
export function ResultBasics({ result }) {
  return (
    <FactTileGrid columnCount={2}>
      {SIDE_LIST.map((side) => (
        <FactTile key={side} caption={t(side === 'source' ? 'Source table' : 'Target table')} icon={<TableChartOutlined />} tone={side === 'source' ? 'info.main' : 'success.main'}
          main={tableLabelOf(result.table?.[side])} sub={[result.database?.[side]?.name, side === 'source' ? result.spec?.filterText : result.spec?.targetFilterText].filter(Boolean).join(' · ')} />
      ))}
      <FactTile isWide caption={t('Rows found by')} icon={<KeyOutlined />} main={identifyTextOf(result, t)}
        sub={t('Columns compared: {count}', { count: (result.spec?.columnList ?? []).filter((one) => one.judge !== 'ignore').length })} />
    </FactTileGrid>
  );
}

// what a result is, said in a line, with what is done to it; then its rows, an outcome at a time
export const ResultView = observer(function ResultView({ ctx, resultId, isKeptPage = false }) {
  const result = useResult(ctx, resultId);
  const [chosen, setChosen] = useState('');
  useEffect(() => { setChosen(''); }, [resultId]);
  if (!resultId) return <Empty>{t('Not run yet. Run compares the two tables and shows what it found here.')}</Empty>;
  if (!result) return <LinearProgress />;
  if (result.isGone) return <Empty>{t('This result is not here any more.')}</Empty>;
  const isRunning = result.state === 'running';
  const set = chosen || setFirstOf(result);
  const isCounted = result.count?.read !== undefined;
  const whyNot = isRunning ? t('It is still running: a moment.') : t('A run that failed holds nothing to export.');
  return (
    <Stack spacing={1.5}>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <StatusChip status={STATE_STATUS[result.state] ?? 'pending'} label={STATE_LABEL[result.state] ?? result.state} />
        <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums', flex: 1, minWidth: 200 }}>
          {isRunning ? progressText(result, t) : result.state === 'failed' ? '' : result.isClean ? t('Every row compared is the same, and neither table holds a row the other lacks.') : t('{count} rows are not the same', { count: numberText(problemCountOf(result)) })}
          {!isRunning && result.timeStart ? ` · ${t('run {time}', { time: timeShort(result.timeStart) })}` : ''}
        </Typography>
        {isRunning && <ActionButton size="small" icon={<StopOutlined />} busyKey="plugin-compare-cancel" onClick={() => resultCancel(ctx, result.id)}>Stop</ActionButton>}
        {!isKeptPage && !result.isKept && (
          <ActionButton size="small" icon={<BookmarkAddOutlined />} disabled={isRunning || result.state === 'failed'} disabledWhy={isRunning ? t('It is still running: a moment.') : t('A run that failed holds nothing to keep.')}
            onClick={() => store.dialogOpen('plugin-compare-keep', { ctx, result })}>Keep this result…</ActionButton>
        )}
        <ActionButton size="small" icon={<FileDownloadOutlined />} disabled={isRunning || result.state === 'failed'} disabledWhy={whyNot} onClick={() => store.dialogOpen('plugin-compare-excel', { ctx, result })}>Excel…</ActionButton>
      </Stack>
      {isRunning && <LinearProgress variant={result.progress?.total ? 'determinate' : 'indeterminate'} value={result.progress?.total ? Math.min(100, (100 * (result.progress.done ?? 0)) / result.progress.total) : undefined} />}
      {result.state === 'failed' && <Typography variant="body2" color="error" sx={{ overflowWrap: 'anywhere' }}>{t('The run failed: {why}', { why: result.error ?? '' })}</Typography>}
      {result.state === 'interrupted' && <Typography variant="body2" color="warning.main">{t('The run was cut short (the app was closed while it ran): what it found until then is here.')}</Typography>}
      {result.state === 'cancelled' && <Typography variant="body2" color="text.secondary">{t('Stopped: what it found until then is here.')}</Typography>}
      {isKeptPage && <ResultBasics result={result} />}
      {(isCounted || isRunning) && result.state !== 'failed' && (
        <>
          <Typography variant="body2" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{resultSummaryText(isRunning ? { count: result.progress?.count } : result, t)}</Typography>
          <SetSwitch result={isRunning ? { count: result.progress?.count ?? {} } : result} value={set} onChange={setChosen} />
          {/* a line there whatever is chosen: what the outcome means */}
          <Typography variant="body2" color="text.secondary" sx={{ minHeight: 20 }}>{t(SET_WHAT[set])}</Typography>
          <ResultRows ctx={ctx} result={result} set={set} />
        </>
      )}
      {(result.columnDiffList ?? []).length > 0 && (
        <Typography variant="body2" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums', overflowWrap: 'anywhere' }}>
          {t('Columns that differ: {columns}', { columns: result.columnDiffList.map((one) => `${one.column} (${numberText(one.count)})`).join(', ') })}
        </Typography>
      )}
      {[...(result.noteList ?? []), ...(result.spec?.leftOutList ?? []).map((one) => t('{column} is not compared: {why}', { column: one.source ?? one.target ?? '', why: one.why ?? '' }))].map((note, index) => (
        <Typography key={index} variant="body2" color="warning.main" sx={{ overflowWrap: 'anywhere' }}>{note}</Typography>
      ))}
    </Stack>
  );
});

// ---------- the forms

// a row read whole: both of its sides, column by column, the columns that differ marked
function RowDetail({ result, set, row, index, onClose }) {
  const lineList = rowDetailList(result, row);
  const hasBoth = Boolean(row.source && row.target);
  // the column of a line: of one side alone, or the pair (the column of the target under that of the source when its name is another)
  const columnOf = (line) => {
    const main = line.source ?? line.target ?? '';
    const sub = hasBoth && line.source && line.target && line.source !== line.target ? `→ ${line.target}` : hasBoth && !line.target ? t('of the source alone') : hasBoth && !line.source ? t('of the target alone') : '';
    return <TwoLine main={<Box component="span" sx={{ overflowWrap: 'anywhere' }}>{main}</Box>} sub={sub} />;
  };
  const valueOf = (text, isDiff) => <Box component="span" sx={{ overflowWrap: 'anywhere', whiteSpace: 'pre-wrap', fontVariantNumeric: 'tabular-nums', ...(isDiff ? DIFF_SX : {}) }}>{text}</Box>;
  return (
    <DetailDialog title={t('{outcome}: row {number}', { outcome: t(SET_LABEL[set]), number: numberText(index + 1) })} width="md" onClose={onClose}>
      <Stack spacing={0.5} sx={{ mb: 1.5 }}>
        {row.source && <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{t('Row of the source: {id}', { id: row.id })}</Typography>}
        {row.target && <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{t('Row of the target: {id}', { id: row.targetId ?? row.id })}</Typography>}
        {row.key && <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{t('Key: {columns}', { columns: row.key })}</Typography>}
        {row.targetCount && <Typography variant="body2">{t('{count} rows of the target have this key', { count: numberText(row.targetCount) })}</Typography>}
        {row.reason && <Typography variant="body2" color={set === 'failed' ? 'error' : 'text.secondary'} sx={{ overflowWrap: 'anywhere' }}>{row.reason}</Typography>}
      </Stack>
      <DataTable rowList={lineList} rowKey={(line) => line.key} empty="No column was read of this row." columnList={[
        { key: 'column', title: 'Column', render: columnOf },
        ...(row.source ? [{ key: 'sourceText', title: 'In the source', render: (line) => valueOf(line.sourceText, line.isDiff) }] : []),
        ...(row.target ? [{ key: 'targetText', title: 'In the target', render: (line) => valueOf(line.targetText, line.isDiff) }] : []),
        ...(hasBoth ? [{ key: 'said', title: 'Outcome', isNoWrap: true, render: (line) => (!line.isCompared ? <Typography component="span" variant="body2" color="text.disabled">{t('not compared')}</Typography>
          : line.isDiff ? <TwoLine main={<StatusChip status="warning" label="Differs" />} sub={line.expected || line.actual ? t('held together as {expected} and {actual}', { expected: line.expected || '—', actual: line.actual || '—' }) : line.part === 'name' ? t('the names of the records differ') : line.part === 'record' ? t('the records referred to differ') : ''} />
            : set === 'failed' ? '' : <StatusChip status="completed" label="The same" />) }] : []),
      ]} />
    </DetailDialog>
  );
}

function ResultKeep({ ctx, result, onClose }) {
  const [name, setName] = useState(() => `${result.name} ${timeShort(result.timeStart)}`);
  return (
    <FormDialog title={t('Keep this result')} actionLabel={t('Keep')} actionIcon={<BookmarkAddOutlined />} busyKey="plugin-compare-keep" isDisabled={!name.trim()} actionWhy={t('Give it a name.')}
      onAction={() => resultKeep(ctx, result.id, name.trim())} onClose={onClose}
      lead={t('It is kept with the comparison as it was when it ran, and every row it found: looked at later, and written as Excel, whatever becomes of the comparison. The next run does not replace it.')}>
      <FormStack>
        <TextField label={t('Name')} value={name} autoFocus onChange={(event) => setName(event.target.value)} />
      </FormStack>
    </FormDialog>
  );
}

const ResultExcel = observer(function ResultExcel({ ctx, result, onClose }) {
  const language = uiState.get('plugin.excelLanguage');
  return (
    <FormDialog title={t('Export as Excel')} actionLabel={t('Export')} actionIcon={<FileDownloadOutlined />} busyKey="plugin-compare-excel" onAction={() => resultExcel(ctx, result, language)} onClose={onClose}
      lead={t('A workbook of this result: what was compared and found, a sheet of rows per outcome (the cells that differ filled), and the comparison as it was when it ran.')}>
      <FormStack>
        <ExcelLanguageField value={language} onChange={(next) => uiState.set('plugin.excelLanguage', next)} />
      </FormStack>
    </FormDialog>
  );
});

function ResultRemove({ ctx, result, onClose }) {
  return (
    <FormDialog title={t('Remove {name}?', { name: result.name })} actionLabel={t('Remove')} actionColor="error" actionIcon={<DeleteOutline />} busyKey="plugin-compare-result-remove"
      onAction={() => resultRemove(ctx, result.id)} onClose={onClose} lead={t('Its rows and the comparison it kept are taken away for good.')} />
  );
}

export const compareResultDialogs = { 'plugin-compare-row': RowDetail, 'plugin-compare-keep': ResultKeep, 'plugin-compare-excel': ResultExcel, 'plugin-compare-result-remove': ResultRemove };
