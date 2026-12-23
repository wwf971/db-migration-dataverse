// The receipt of a check action, drawn (doc/chk_impl_action.md#the-receipt): what it compares (the two
// tables, as database.table with the logical name light), how its rows are found and which are checked,
// its result; then its rows, the main of it: a table of every row (the id of its row of the source, of
// the target when it differs, its outcome, what differs column by column or why), chosen by outcome with
// small filters, several at once; as a list, or side by side (the rows that are not the same: the row of
// the source at the left, the rows of the target it found at the right, only the columns something is
// wrong in, shared/PairedTables.jsx: doc/chk_impl_ui.md#side-by-side, uiState check-receipt.rowView). The same wherever a receipt
// is shown: an action tried from its plan (nothing kept), an action of an execution or of a report, one
// batch of it.
//
//   <ReceiptView receipt rowLoad? rowRead? batch? />
//     rowLoad(outcomeList, more?)   the rows of those outcomes ([]: every row), read from the run folder
//                            ({ outcomeList, total, countByOutcome }); more: { isSideBySide, limit, offset }
//                            (sideBySide: what the backend answers of them side by side); absent, the
//                            first rows of each outcome the receipt itself carries (a trial, a report
//                            written without the execution), as a list alone
//     rowRead(rowId)         one row whole (check/exec/row, check/report/row): a click on a row of the list, or on a
//                            group of the rows side by side, opens it (CheckRowDialog.jsx); absent, nothing opens
//     batch                  the index of one batch: its rows alone, its counts
//   <TablePair source target />   the two tables an action compares
//   <RowTable rowList total isBatchShown isTargetShown />   rows of a check, each with what differs or why
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import IconButton from '@mui/material/IconButton';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import ViewColumnOutlined from '@mui/icons-material/ViewColumnOutlined';
import ViewListOutlined from '@mui/icons-material/ViewListOutlined';
import VerticalSplitOutlined from '@mui/icons-material/VerticalSplitOutlined';
import ZoomInOutlined from '@mui/icons-material/ZoomInOutlined';
import ZoomOutOutlined from '@mui/icons-material/ZoomOutOutlined';
import { ActionButton, BarChip, DataTable, Empty, ExportIcon, FilterChipSet, KeyValue, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { PagerBar } from '@wwf971/react-comp-misc/mui/PagerBar.jsx';
import { t } from '../i18n.js';
import { PairedTables } from '../shared/PairedTables.jsx';
import { uiState } from '../ui-state.js';
import { sidesTablesOf } from './check-sides.js';
import { CheckRowDialog } from './CheckRowDialog.jsx';
import { ACTION_KIND_LABEL, ACTION_STATE_LABEL, OUTCOME_COLOR, OUTCOME_LABEL, OUTCOME_LIST, OUTCOME_PROBLEM_LIST, OUTCOME_SHORT, OUTCOME_WHAT, diffLineList, filterShownOf, identifyText, notJudgedOf, sourceRowsShownOf, outcomeDetailText } from './check-data.js';

const filterShown = (filter, text) => filterShownOf(filter, text, t);
// how many rows are listed at once
const ROW_MAX = 300;

// what the conditions of each side left out of the rows read, under the count of the rows checked
export function leftOutHint(count) {
  if (!count.filtered && !count.filteredTarget) return t('The rows of the source the conditions of both sides keep');
  const part = [count.filtered ? t('{count} left out by the conditions of the source', { count: count.filtered }) : '', count.filteredTarget ? t('{count} left out by the conditions of the target', { count: count.filteredTarget }) : ''].filter(Boolean);
  return `${t('{read} read', { read: count.read })}: ${part.join(', ')}`;
}

// one side of an action: database.table, the logical name light after it (when it is not the name)
function TableSide({ side }) {
  if (!side) return <Typography component="span" variant="inherit" color="text.disabled">–</Typography>;
  const name = side.tableName || side.table;
  return (
    <Box component="span" sx={{ display: 'inline-flex', alignItems: 'baseline', gap: 0.75, flexWrap: 'wrap', minWidth: 0 }}>
      <span>{side.databaseName ? `${side.databaseName}.` : ''}{name}</span>
      {side.table && side.table !== name && <Typography component="span" sx={{ fontSize: 11.5, color: 'text.disabled' }}>{side.table}</Typography>}
    </Box>
  );
}

export function TablePair({ source, target }) {
  return (
    <Box component="span" sx={{ display: 'inline-flex', alignItems: 'baseline', columnGap: 1, rowGap: 0.25, flexWrap: 'wrap' }}>
      <TableSide side={source} />
      <Typography component="span" variant="inherit" color="text.secondary">→</Typography>
      <TableSide side={target} />
    </Box>
  );
}

// what differs of a row, column by column: the value of the source (and what it becomes) / of the target
// why a row was not judged: its cause, its reason, and what the cause concerns (column, value, step...)
function NotJudged({ row }) {
  const one = notJudgedOf(row, t);
  const small = { fontSize: 12.5, overflowWrap: 'anywhere' };
  return (
    <Stack spacing={0.25}>
      {one.cause && <Typography variant="body2" component="div" sx={{ ...small, fontWeight: 600 }}>{one.cause}</Typography>}
      {one.reason && <Typography variant="body2" component="div" sx={{ ...small, color: 'text.secondary' }}>{one.reason}</Typography>}
      {one.lineList.map((line) => (
        <Typography key={line.label} variant="body2" component="div" sx={small}>
          <Box component="span" sx={{ color: 'text.secondary', mr: 0.75 }}>{line.label}</Box>{line.text}
        </Typography>
      ))}
    </Stack>
  );
}

function DiffList({ diff }) {
  return (
    <Stack spacing={0.25}>
      {diffLineList(diff, t).map((one, at) => (
        <Typography key={at} variant="body2" component="div" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>
          <Box component="span" sx={{ fontWeight: 600 }}>{one.column}</Box>
          <Box component="span" sx={{ color: 'text.secondary', mx: 0.75 }}>·</Box>
          {one.source}
          <Box component="span" sx={{ color: 'text.disabled', mx: 0.75 }}>/</Box>
          <Box component="span" sx={{ color: 'warning.main' }}>{one.target}</Box>
          {/* the kind of the difference, said alike whichever way the column is compared */}
          <Box component="span" sx={{ ml: 1, px: 0.75, borderRadius: 0.75, bgcolor: 'action.hover', color: 'text.secondary', fontSize: 11.5, whiteSpace: 'nowrap' }}>{one.why}</Box>
          {/* several comparisons: each, held or not */}
          {(one.testList ?? []).map((test, index) => (
            <Box key={index} sx={{ pl: 1.5, color: test.isSame === false ? 'text.primary' : 'text.secondary' }}>
              <Box component="span" sx={{ display: 'inline-block', width: 16, fontWeight: 700, color: test.isSame === null || test.isSame === undefined ? 'warning.main' : test.isSame ? 'success.main' : 'error.main' }}>{test.isSame === null || test.isSame === undefined ? '?' : test.isSame ? '＝' : '≠'}</Box>
              {test.text}<Box component="span" sx={{ color: 'text.disabled', mx: 0.75 }}>·</Box>{test.detail}{test.why ? ` (${test.why})` : ''}
            </Box>
          ))}
        </Typography>
      ))}
    </Stack>
  );
}

// rows of a check: the id of its row of the source, of its row of the target (isTargetShown: rows found
// by a key, whose row of the target has another id), its outcome, its batch (isBatchShown), what differs
// or why
export function RowTable({ rowList, total, isBatchShown = true, isTargetShown = false, empty, onRowClick }) {
  if (!rowList) return <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>;
  if (rowList.length === 0) return <Empty>{t(empty ?? 'No row of the outcomes chosen.')}</Empty>;
  const cell = (text) => <Typography component="span" sx={{ fontSize: 12.5, fontVariantNumeric: 'tabular-nums' }}>{text}</Typography>;
  return (
    <Box>
      <DataTable rowList={rowList} rowKey={(row) => `${row.batch}:${row.id}`} tableId="check-row" onRowClick={onRowClick}
        columnList={[
          { key: 'id', title: 'Row of the source', isNoWrap: true, render: (row) => cell(row.id) },
          ...(isTargetShown ? [{ key: 'targetId', title: 'Row of the target', isNoWrap: true, render: (row) => (row.targetId ? cell(row.targetId) : (row.targetIdList ?? []).length ? cell(t('{count} rows', { count: row.targetIdList.length })) : cell('–')) }] : []),
          { key: 'outcome', title: 'Outcome', isNoWrap: true, render: (row) => <Typography component="span" variant="body2" title={t(OUTCOME_WHAT[row.outcome] ?? '')} sx={{ color: OUTCOME_COLOR[row.outcome] }}>{t(OUTCOME_LABEL[row.outcome] ?? row.outcome)}</Typography> },
          ...(isBatchShown ? [{ key: 'batch', title: 'Batch', isNum: true, isNoWrap: true, render: (row) => (row.batch ?? 0) + 1 }] : []),
          { key: 'detail', title: 'What differs (the source / the target), or why', render: (row) => (row.diff?.length ? <DiffList diff={row.diff} /> : row.outcome === 'failed' ? <NotJudged row={row} />
            : <Typography variant="body2" component="span" sx={{ fontSize: 12.5, overflowWrap: 'anywhere', color: 'text.secondary' }}>{outcomeDetailText(row, t)}</Typography>) },
        ]} />
      {total > rowList.length && <Typography variant="caption" color="text.secondary">{t('The first {count} of {total}.', { count: rowList.length, total })}</Typography>}
    </Box>
  );
}

// the outcomes listed at first: those of a problem there are rows of, else every row
const chosenFirst = (count) => OUTCOME_PROBLEM_LIST.filter((key) => Number(count?.[key] || 0) > 0);

// how the rows are shown (uiState check-receipt.rowView): a list of every row chosen, or those that are not
// the same side by side; side by side needs the rows kept by an execution
const rowViewListOf = (isKept) => [
  { value: 'list', label: 'List', icon: ViewListOutlined, tip: 'Every row of the outcomes chosen, one a row' },
  { value: 'sides', label: 'Side by side', icon: VerticalSplitOutlined, tip: 'The rows that are not the same: the source at the left, the rows of the target it found at the right, only the columns something is wrong in',
    disabledWhy: isKept ? undefined : 'Only an execution keeps every row: an action tried, or a report written without its execution, lists the first rows of each outcome' },
];

// the widths of the columns of the two tables, all at once
const SCALE_STEP = 0.15;
const SCALE_MIN = 0.55;
const SCALE_MAX = 1.3;

// the columns shown, chosen among those of the page read: null means all columns are selected and ticked;
// an array means only those column ids are ticked (empty array = no columns shown).
function ColumnFilterChip({ columnList, selectedIds, onChange }) {
  const [anchor, setAnchor] = useState(null);
  const [search, setSearch] = useState('');
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return columnList;
    return columnList.filter((col) => [col.left?.title, col.left?.sub, col.right?.title, col.right?.sub, col.id].some((s) => String(s || '').toLowerCase().includes(q)));
  }, [columnList, search]);
  const isAll = selectedIds === null;
  const selectedSet = useMemo(() => new Set(isAll ? columnList.map((col) => col.id) : selectedIds), [isAll, columnList, selectedIds]);
  const count = isAll ? columnList.length : columnList.filter((col) => selectedSet.has(col.id)).length;
  const isFiltered = !isAll && count < columnList.length;
  const toggle = (id) => {
    const next = selectedSet.has(id)
      ? Array.from(selectedSet).filter((x) => x !== id)
      : [...selectedSet, id];
    const nextSet = new Set(next);
    if (columnList.every((col) => nextSet.has(col.id))) onChange(null);
    else onChange(next);
  };
  return (
    <>
      <BarChip icon={<ViewColumnOutlined sx={{ fontSize: 15 }} />} isActive={isFiltered}
        label={isFiltered ? t('Columns ({count}/{total})', { count, total: columnList.length }) : t('Columns ({total})', { total: columnList.length })}
        title={t('Filter columns shown')} onClick={(e) => setAnchor(e.currentTarget)} />
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)} slotProps={{ paper: { sx: { width: 320, maxHeight: 420 } } }}>
        <Box sx={{ px: 1.5, pt: 1, pb: 0.75 }} onKeyDown={(e) => { if (e.key !== 'Escape') e.stopPropagation(); }}>
          <TextField size="small" fullWidth placeholder={t('Search columns…')} value={search} onChange={(e) => setSearch(e.target.value)} autoFocus />
          <Stack direction="row" spacing={1} sx={{ mt: 0.75 }}>
            <ActionButton size="small" variant="text" disabled={isAll} disabledWhy={t('Every column is shown already.')} onClick={() => onChange(null)}>Show all</ActionButton>
            <ActionButton size="small" variant="text" disabled={count === 0} disabledWhy={t('No column is shown already.')} onClick={() => onChange([])}>Unselect all</ActionButton>
          </Stack>
        </Box>
        <Divider />
        {filtered.map((col) => (
          <MenuItem key={col.id} dense onClick={() => toggle(col.id)}>
            <Checkbox size="small" checked={selectedSet.has(col.id)} sx={{ p: 0.25, mr: 1 }} />
            <ListItemText primary={col.left?.title || col.right?.title || col.id} secondary={[col.left?.sub, col.right?.sub].filter(Boolean).join(' ↔ ')}
              slotProps={{ primary: { noWrap: true, sx: { fontSize: 13 } }, secondary: { noWrap: true, sx: { fontSize: 11 } } }} />
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}

// the rows that are not the same of the outcomes chosen, side by side, a page at a time
const RowSides = observer(function RowSides({ rowLoad, chosenList, reloadKey, openId, onOpen }) {
  const outcomeList = chosenList.length ? chosenList.filter((one) => OUTCOME_PROBLEM_LIST.includes(one)) : OUTCOME_PROBLEM_LIST;
  const isSameChosen = chosenList.includes('same');
  const [page, setPage] = useState({ offset: 0, limit: 50 });
  const [loaded, setLoaded] = useState(null);
  const [columnScale, setColumnScale] = useState(1);
  const [selectedColumns, setSelectedColumns] = useState(null);
  const outcomeKey = outcomeList.join(',');
  useEffect(() => { setPage((before) => ({ ...before, offset: 0 })); }, [outcomeKey, reloadKey]);
  useEffect(() => {
    let isCurrent = true;
    setLoaded(null);
    if (!outcomeList.length) { setLoaded({ outcomeList: [], total: 0, sideBySide: null }); return undefined; }
    rowLoad(outcomeList, { isSideBySide: true, limit: page.limit, offset: page.offset })
      .then((out) => { if (isCurrent) setLoaded(out); })
      .catch((error) => { if (isCurrent) setLoaded({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [outcomeKey, reloadKey, page.offset, page.limit]); // eslint-disable-line react-hooks/exhaustive-deps
  const rawTables = loaded?.sideBySide ? sidesTablesOf(loaded.sideBySide, t) : null;
  const columnShownList = selectedColumns === null ? rawTables?.columnList : rawTables?.columnList.filter((column) => selectedColumns.includes(column.id)) ?? [];
  const tables = rawTables ? { ...rawTables, columnList: columnShownList } : null;
  return (
    <Stack spacing={1} sx={{ flex: 1, minHeight: 0 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap', flex: 'none' }}>
        <Typography variant="caption" color="text.secondary" sx={{ flex: 1, minWidth: 240 }}>
          {t('Red: a value that differs (what it became after its steps under it). Amber: a value a step refused, a record not there. ＝: the same. ␣: space.')}
          {isSameChosen ? ` ${t('The rows that are the same are not shown side by side.')}` : ''}
        </Typography>
        {rawTables?.columnList?.length > 0 && (
          <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
            <ColumnFilterChip columnList={rawTables.columnList} selectedIds={selectedColumns} onChange={setSelectedColumns} />
            <Tooltip title={t('Narrower columns')} disableInteractive>
              <span><IconButton size="small" aria-label={t('Narrower columns')} disabled={columnScale <= SCALE_MIN + 0.01} onClick={() => setColumnScale((s) => Math.max(SCALE_MIN, +(s - SCALE_STEP).toFixed(2)))}><ZoomOutOutlined fontSize="small" /></IconButton></span>
            </Tooltip>
            <Button size="small" variant="text" onClick={() => setColumnScale(1)} sx={{ minWidth: 44, px: 0.5, fontSize: 12, color: 'text.secondary' }}>{Math.round(columnScale * 100)}%</Button>
            <Tooltip title={t('Wider columns')} disableInteractive>
              <span><IconButton size="small" aria-label={t('Wider columns')} disabled={columnScale >= SCALE_MAX - 0.01} onClick={() => setColumnScale((s) => Math.min(SCALE_MAX, +(s + SCALE_STEP).toFixed(2)))}><ZoomInOutlined fontSize="small" /></IconButton></span>
            </Tooltip>
          </Stack>
        )}
        <PagerBar offset={page.offset} limit={page.limit} total={loaded?.total ?? null} isBusy={!loaded} limitList={[20, 50, 100]} onChange={setPage} label={t('Rows that are not the same')} />
      </Box>
      {loaded?.error && <Typography variant="body2" color="error.main">{loaded.error}</Typography>}
      {!loaded ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>
        : tables?.groupList.length ? <PairedTables {...tables} columnScale={columnScale} stickyHeader chosenId={openId} onGroupClick={onOpen ? (group) => onOpen(group.id) : undefined} /> : <Empty>{t('No row of the outcomes chosen.')}</Empty>}
    </Stack>
  );
});

// an observer: the way its rows are shown is remembered (uiState) and followed here
export const ReceiptView = observer(function ReceiptView({ receipt, rowLoad, rowRead, batch = null, onExportExcel }) {
  const isCount = receipt.kind === 'row-count';
  const batchOne = batch === null || batch === undefined ? null : (receipt.batchList ?? []).find((one) => one.index === Number(batch)) ?? { index: Number(batch), state: 'pending' };
  // the counts of the rows shown: of the batch, else of the action
  const count = batchOne ? batchOne.count ?? null : receipt.count;
  const [chosenList, setChosenList] = useState(() => chosenFirst(count));
  const [loaded, setLoaded] = useState(null);
  // the row opened whole (a click on a row of the list or on a group side by side)
  const [openId, setOpenId] = useState(null);
  const key = `${receipt.action?.id}:${batch}:${receipt.state}:${JSON.stringify(count)}`;
  useEffect(() => {
    if (isCount) return undefined;
    if (!rowLoad) {
      // the first rows of each outcome the receipt carries; the rows that are the same are not among them
      const list = (chosenList.length ? chosenList : OUTCOME_LIST).filter((one) => one !== 'same')
        .flatMap((one) => (receipt.sampleList?.[one] ?? []).filter((row) => !batchOne || row.batch === batchOne.index));
      const total = (chosenList.length ? chosenList : OUTCOME_LIST).filter((one) => one !== 'same').reduce((sum, one) => sum + Number(count?.[one] || 0), 0);
      setLoaded({ outcomeList: list, total, isSameLeftOut: chosenList.length === 0 || chosenList.includes('same') });
      return undefined;
    }
    let isCurrent = true;
    setLoaded(null);
    rowLoad(chosenList).then((out) => { if (isCurrent) setLoaded(out); }).catch((error) => { if (isCurrent) setLoaded({ outcomeList: [], total: 0, error: error.message }); });
    return () => { isCurrent = false; };
  }, [chosenList, key]); // eslint-disable-line react-hooks/exhaustive-deps
  const countOf = (outcome) => count?.[outcome] ?? loaded?.countByOutcome?.[outcome] ?? 0;
  const rowView = rowLoad ? uiState.get('check-receipt.rowView') : 'list';
  const batchDone = (receipt.batchList ?? []).filter((one) => one.state === 'done').length;
  // the row of the target is said when rows are found by a key, or when one of them has another id
  const isTargetShown = useMemo(() => receipt.identify?.by === 'key' || (loaded?.outcomeList ?? []).some((row) => (row.targetId && row.targetId !== row.id) || (row.targetIdList ?? []).length), [receipt.identify, loaded]);
  const resultChip = receipt.state === 'done' ? <StatusChip status={receipt.isClean ? 'done' : 'warning'} label={receipt.isClean ? 'clean' : 'not clean'} />
    : <StatusChip status={receipt.state === 'failed' ? 'failed' : 'pending'} label={ACTION_STATE_LABEL[receipt.state] ?? receipt.state} />;
  return (
    <Stack spacing={1.5} sx={{ minHeight: 0, flex: 1 }}>
      <KeyValue item={[
        ['Tables', <TablePair key="tables" source={receipt.source} target={receipt.target} />],
        ['Check', t(ACTION_KIND_LABEL[receipt.kind] ?? receipt.kind)],
        !isCount && ['Rows found by', identifyText(receipt.identify, t)],
        [isCount ? 'Rows of the source counted' : 'Rows of the source checked', sourceRowsShownOf(receipt.rowSet, receipt.filter, receipt.filterText, t)],
        [isCount ? 'Rows of the target counted' : 'Rows of the target checked', filterShown(receipt.targetFilter, receipt.targetFilterText)],
        batchOne
          ? ['Batch', <Box key="batch" sx={{ display: 'inline-flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
            <span>{t('{index} of {count}', { index: batchOne.index + 1, count: (receipt.batchList ?? []).length })}</span>
            {(batchOne.lo || batchOne.hi) && <Typography component="span" variant="body2" color="text.secondary">{t('ids {lo} – {hi}', { lo: batchOne.lo ?? t('the first'), hi: batchOne.hi ?? t('the last') })}</Typography>}
            <StatusChip status={batchOne.state === 'done' ? 'done' : batchOne.state === 'failed' ? 'failed' : 'pending'} label={ACTION_STATE_LABEL[batchOne.state] ?? batchOne.state} />
            {batchOne.timeEnd && <Typography component="span" variant="body2" color="text.secondary">{timeShort(batchOne.timeEnd)}</Typography>}
          </Box>]
          : ['Result', <Box key="result" sx={{ display: 'inline-flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
            {resultChip}
            {(receipt.batchList ?? []).length > 0 && <Typography component="span" variant="body2" color="text.secondary">{t('{done} of {count} batches done', { done: batchDone, count: receipt.batchList.length })}</Typography>}
            {receipt.timeEnd && <Typography component="span" variant="body2" color="text.secondary">{timeShort(receipt.timeEnd)}</Typography>}
          </Box>],
        isCount && count && ['Rows', t('{source} in the source, {target} in the target: a difference of {difference}', { source: count.sourceCount ?? 0, target: count.targetCount ?? 0, difference: Math.abs((count.sourceCount ?? 0) - (count.targetCount ?? 0)) })],
        (batchOne?.error || receipt.error) && ['Error', String(batchOne?.error ?? receipt.error)],
        receipt.keyIndex && ['Keys of the target', t('{rows} rows read: {empty} without a key, {twice} keys several rows have', { rows: receipt.keyIndex.rowCount ?? 0, empty: receipt.keyIndex.emptyCount ?? 0, twice: receipt.keyIndex.duplicateCount ?? 0 })],
        !batchOne && (receipt.columnDiffList ?? []).length > 0 && ['Columns that differ', <Stack key="columns" direction="row" sx={{ flexWrap: 'wrap', gap: 0.5 }}>
          {receipt.columnDiffList.map((one) => <Chip key={one.column} size="small" variant="outlined" color="warning" label={`${one.column} ${one.count}`} sx={{ height: 21, fontVariantNumeric: 'tabular-nums' }} />)}
        </Stack>],
      ]} />
      {!isCount && (
        <>
          {/* the rows: chosen by outcome, several at once; none chosen, every row */}
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <FilterChipSet chosenList={chosenList} onChange={setChosenList} allLabel="Checked" allCount={count?.checked ?? loaded?.total} allHint={count ? leftOutHint(count) : ''}
                itemList={OUTCOME_LIST.map((one) => ({ id: one, label: OUTCOME_SHORT[one], count: countOf(one), color: OUTCOME_COLOR[one], hint: `${t(OUTCOME_LABEL[one])}: ${t(OUTCOME_WHAT[one])}` }))} />
            </Box>
            {onExportExcel && <ActionButton size="small" icon={<ExportIcon />} onClick={onExportExcel}>Export to Excel…</ActionButton>}
            <PageModeSwitch value={rowView} onChange={(next) => uiState.set('check-receipt.rowView', next)} label="How the rows are shown" modeList={rowViewListOf(Boolean(rowLoad))} />
          </Box>
          {rowView === 'sides' ? (
            <Box sx={{ flex: 1, minHeight: 200, display: 'flex', flexDirection: 'column', mt: '8px !important' }}>
              <RowSides rowLoad={rowLoad} chosenList={chosenList} reloadKey={key} openId={openId} onOpen={rowRead ? setOpenId : undefined} />
            </Box>
          ) : (
          <Box sx={{ flex: 1, minHeight: 160, overflowY: 'auto', mt: '8px !important' }}>
            {loaded?.error && <Typography variant="body2" color="error.main" sx={{ mb: 1 }}>{loaded.error}</Typography>}
            {loaded?.isSameLeftOut && !rowLoad && <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.75 }}>{t('The rows that are the same are not listed here: only an execution keeps them.')}</Typography>}
            <RowTable rowList={loaded?.outcomeList} total={loaded?.total ?? 0} isBatchShown={!batchOne} isTargetShown={isTargetShown}
              empty={batchOne && batchOne.state !== 'done' ? 'No row: the batch is not done yet.' : undefined} onRowClick={rowRead ? (row) => setOpenId(row.id) : undefined} />
          </Box>
          )}
          {openId && rowRead && <CheckRowDialog rowRead={rowRead} rowId={openId} title={receipt.action?.name} onClose={() => setOpenId(null)} />}
        </>
      )}
    </Stack>
  );
});
