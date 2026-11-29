// The receipt of a check action, drawn (doc/chk_impl_action.md#the-receipt): what it was asked, its
// counts, the columns that differ most, and its rows by outcome. The same wherever a receipt is
// shown: an action tried from its plan (nothing kept), an action of an execution, of a report.
//
//   <ReceiptView receipt outcomeLoad? />
//     outcomeLoad(outcome, batch?)   the rows of an outcome, read from the execution ({ outcomeList,
//                                    total }); absent, the first rows the receipt itself carries
//   <CountFigureRow count />          the counts of rows as a row of figures
//   <OutcomeTable rowList total />    rows of one outcome, each with what differs
import { useEffect, useState } from 'react';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { DataTable, Empty, KeyValue, StatusChip, timeShort } from '../components/index.jsx';
import { t } from '../i18n.js';
import { ACTION_KIND_LABEL, ACTION_STATE_LABEL, OUTCOME_COLOR, OUTCOME_LABEL, OUTCOME_LIST, OUTCOME_SHORT, OUTCOME_WHAT, diffLineList, filterShownOf, identifyText, outcomeDetailText } from './check-data.js';

const filterShown = (filter, text) => filterShownOf(filter, text, t);

// one count: a word over a number, the number in the tone of its outcome when it is not zero. With
// onClick it is a button choosing its outcome, marked while it is the one chosen
// what the conditions of each side left out of the rows read, under the count of the rows checked
export function leftOutHint(count) {
  if (!count.filtered && !count.filteredTarget) return t('The rows of the source the conditions of both sides keep');
  const part = [count.filtered ? t('{count} left out by the conditions of the source', { count: count.filtered }) : '', count.filteredTarget ? t('{count} left out by the conditions of the target', { count: count.filteredTarget }) : ''].filter(Boolean);
  return `${t('{read} read', { read: count.read })}: ${part.join(', ')}`;
}

function CountFigure({ label, value, color, hint, isChosen, onClick }) {
  const sx = { minWidth: 92, flex: '1 1 92px', px: 1.25, py: 0.75, border: 1, borderColor: isChosen ? 'text.primary' : 'divider', borderRadius: 1.5, textAlign: 'left', display: 'block',
    bgcolor: isChosen ? 'action.selected' : 'transparent', ...(onClick ? { '&:hover': { bgcolor: isChosen ? 'action.selected' : 'action.hover' } } : {}) };
  const body = (
    <>
      <Typography variant="caption" color="text.secondary" noWrap component="div">{t(label)}</Typography>
      <Typography component="div" sx={{ fontSize: 19, fontWeight: 600, lineHeight: 1.3, fontVariantNumeric: 'tabular-nums', color: value ? color : 'text.disabled' }}>{value ?? 0}</Typography>
    </>
  );
  return onClick ? <ButtonBase title={hint || undefined} aria-pressed={Boolean(isChosen)} onClick={onClick} sx={sx}>{body}</ButtonBase> : <Box title={hint || undefined} sx={sx}>{body}</Box>;
}

// outcome, onOutcome: the figures of the outcomes choose which rows are listed under them
export function CountFigureRow({ count, outcome, onOutcome }) {
  if (!count) return null;
  if (count.sourceCount !== undefined) {
    return (
      <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1 }}>
        <CountFigure label="Rows of the source" value={count.sourceCount} color="text.primary" />
        <CountFigure label="Rows of the target" value={count.targetCount} color="text.primary" />
        <CountFigure label="Difference" value={Math.abs(count.sourceCount - count.targetCount)} color="warning.main" />
      </Stack>
    );
  }
  return (
    <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1 }}>
      <CountFigure label="Checked" value={count.checked} color="text.primary" hint={leftOutHint(count)} />
      {OUTCOME_LIST.map((key) => <CountFigure key={key} label={OUTCOME_SHORT[key]} value={count[key]} color={OUTCOME_COLOR[key]} hint={`${t(OUTCOME_LABEL[key])}: ${t(OUTCOME_WHAT[key])}`}
        isChosen={outcome === key} onClick={onOutcome ? () => onOutcome(key) : undefined} />)}
    </Stack>
  );
}

// rows of one outcome: the row, its row of the target when it has one, what differs or why
export function OutcomeTable({ rowList, total, outcome }) {
  if (!rowList) return <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>;
  if (rowList.length === 0) return <Empty>{t('No row of this outcome.')}</Empty>;
  return (
    <Box>
      <DataTable rowList={rowList} rowKey={(row) => `${row.batch}:${row.id}`}
        columnList={[
          { key: 'id', title: 'Row of the source', isNoWrap: true, render: (row) => <Typography component="span" sx={{ fontSize: 12.5 }}>{row.id}</Typography> },
          { key: 'batch', title: 'Batch', isNum: true, render: (row) => (row.batch ?? 0) + 1 },
          ...(outcome === 'same' ? [] : [{ key: 'detail', title: outcome === 'different' ? 'What differs: the source (and what it becomes) / the target' : 'Why', render: (row) => (row.diff?.length
            ? <Stack spacing={0.25}>{diffLineList(row.diff, t).map((one) => (
              <Typography key={one.column} variant="body2" component="div" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>
                <b>{one.column}</b>: {one.source} <Typography component="span" variant="inherit" color="text.secondary">/</Typography> {one.target}
              </Typography>))}</Stack>
            : <Typography variant="body2" component="span" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>{outcomeDetailText(row, t)}</Typography>) }]),
        ]} />
      {total > rowList.length && <Typography variant="caption" color="text.secondary">{t('The first {count} of {total}.', { count: rowList.length, total })}</Typography>}
    </Box>
  );
}

const outcomeFirst = (count) => OUTCOME_LIST.filter((key) => key !== 'same').find((key) => Number(count?.[key] || 0) > 0) ?? 'same';

export function ReceiptView({ receipt, outcomeLoad }) {
  const isCount = receipt.kind === 'row-count';
  const [outcome, setOutcome] = useState(() => outcomeFirst(receipt.count));
  const [loaded, setLoaded] = useState(null);
  const key = `${receipt.action?.id}:${receipt.state}:${JSON.stringify(receipt.count)}`;
  useEffect(() => {
    if (isCount) return undefined;
    if (!outcomeLoad) { setLoaded(outcome === 'same' ? { outcomeList: [], total: receipt.count?.same ?? 0, isSameLeftOut: true } : { outcomeList: receipt.sampleList?.[outcome] ?? [], total: receipt.count?.[outcome] ?? 0 }); return undefined; }
    let isCurrent = true;
    setLoaded(null);
    outcomeLoad(outcome).then((out) => { if (isCurrent) setLoaded(out); }).catch(() => { if (isCurrent) setLoaded({ outcomeList: [], total: 0 }); });
    return () => { isCurrent = false; };
  }, [outcome, key]); // eslint-disable-line react-hooks/exhaustive-deps
  const batchDone = (receipt.batchList ?? []).filter((one) => one.state === 'done').length;
  return (
    <Stack spacing={1.75} sx={{ minHeight: 0 }}>
      <KeyValue item={[
        ['Check', t(ACTION_KIND_LABEL[receipt.kind] ?? receipt.kind)],
        ['Tables', `${receipt.source?.tableName} (${receipt.source?.databaseName}) → ${receipt.target?.tableName} (${receipt.target?.databaseName})`],
        !isCount && ['Rows found by', identifyText(receipt.identify, t)],
        [isCount ? 'Rows of the source counted' : 'Rows of the source checked', filterShown(receipt.filter, receipt.filterText)],
        [isCount ? 'Rows of the target counted' : 'Rows of the target checked', filterShown(receipt.targetFilter, receipt.targetFilterText)],
        ['Result', <Box key="result" sx={{ display: 'inline-flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          {receipt.state === 'done' ? <StatusChip status={receipt.isClean ? 'done' : 'warning'} label={receipt.isClean ? 'clean' : 'not clean'} /> : <StatusChip status={receipt.state === 'failed' ? 'failed' : 'pending'} label={ACTION_STATE_LABEL[receipt.state] ?? receipt.state} />}
          {(receipt.batchList ?? []).length > 0 && <Typography component="span" variant="body2" color="text.secondary">{t('{done} of {count} batches done', { done: batchDone, count: receipt.batchList.length })}</Typography>}
          {receipt.timeEnd && <Typography component="span" variant="body2" color="text.secondary">{timeShort(receipt.timeEnd)}</Typography>}
        </Box>],
        receipt.error && ['Error', String(receipt.error)],
        receipt.keyIndex && ['Keys of the target', t('{rows} rows read: {empty} without a key, {twice} keys several rows have', { rows: receipt.keyIndex.rowCount ?? 0, empty: receipt.keyIndex.emptyCount ?? 0, twice: receipt.keyIndex.duplicateCount ?? 0 })],
      ]} />
      <CountFigureRow count={receipt.count} outcome={isCount ? undefined : outcome} onOutcome={isCount ? undefined : setOutcome} />
      {(receipt.columnDiffList ?? []).length > 0 && (
        <Box>
          <Typography variant="subtitle2" sx={{ mb: 0.5 }}>{t('Columns that differ')}</Typography>
          <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.5 }}>
            {receipt.columnDiffList.map((one) => <Chip key={one.column} size="small" variant="outlined" color="warning" label={`${one.column} ${one.count}`} sx={{ height: 21, fontVariantNumeric: 'tabular-nums' }} />)}
          </Stack>
        </Box>
      )}
      {!isCount && (
        <>
          {/* the rows of the outcome chosen above: its figure is the button */}
          <Typography variant="subtitle2" sx={{ flex: 'none' }}>{t('Rows: {outcome}', { outcome: t(OUTCOME_LABEL[outcome]) })}</Typography>
          <Box sx={{ flex: 1, minHeight: 120, overflowY: 'auto', mt: '6px !important' }}>
            {loaded?.isSameLeftOut ? <Empty>{t('The rows that are the same are not listed by a trial: an execution keeps them.')}</Empty>
              : <OutcomeTable rowList={loaded?.outcomeList} total={loaded?.total ?? 0} outcome={outcome} />}
          </Box>
        </>
      )}
    </Stack>
  );
}
