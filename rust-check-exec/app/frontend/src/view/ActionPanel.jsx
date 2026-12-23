// One action of a run (doc/chk_impl_exec_tool.md#an-action-in-the-window): what it checks, where it
// stands, and once it is done what it found: its counts, the columns that differ, its rows that are not
// the same (a page at a time; a click on a row shows the row whole), as a list or side by side (the row
// of the source at the left, the rows of the target it found at the right, only the columns something is
// wrong in: view/sides.js).
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Typography from '@mui/material/Typography';
import DescriptionOutlined from '@mui/icons-material/DescriptionOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import ViewListOutlined from '@mui/icons-material/ViewListOutlined';
import VerticalSplitOutlined from '@mui/icons-material/VerticalSplitOutlined';
import { ActionButton, DataTable, Empty, FilterChipSet, countPad } from '@wwf971/react-comp-misc/mui';
import { BlockMap } from '@wwf971/react-comp-misc/mui/BlockMap.jsx';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { PagerBar } from '@wwf971/react-comp-misc/mui/PagerBar.jsx';
import { PairedTables } from '@dmt-shared/PairedTables.jsx';
import { timeShort } from '@wwf971/react-comp-misc/mui/time-text.js';
import { isWindow, pathReveal } from '../api.js';
import { said, t } from '../i18n.js';
import { orderShownOf, rowsRead, store } from '../store.js';
import { sidesTablesOf } from './sides.js';
import { diffWhyText } from '@dmt-shared/diff-why.js';
import { BATCH_STATE_LIST, KIND_LABEL, OUTCOME_BY_ID, OUTCOME_LIST, OUTCOME_PROBLEM_LIST, PHASE_LABEL, STATE_LABEL, batchStateOf, columnNameOf, columnText, notJudgedSaid, numberText } from './words.js';

const STATE_COLOR = { pending: 'default', running: 'info', done: 'success', failed: 'error', stopped: 'default' };

// a count with its word under it, in the color of what it counts when it is not zero
const CountTile = observer(function CountTile({ label, value, color, isStrong = false }) {
  const isZero = !value;
  return (
    <Box sx={{ minWidth: 0, border: 1, borderColor: 'divider', borderRadius: 1.5, px: 1.25, py: 0.75 }}>
      <Typography color="text.secondary" sx={{ fontSize: 11.5, fontWeight: 600, lineHeight: 1.3 }} noWrap>{t(label)}</Typography>
      <Typography sx={{ fontSize: isStrong ? 20 : 18, fontWeight: 600, lineHeight: 1.3, color: isZero ? 'text.disabled' : color ?? 'text.primary' }}>{numberText(value)}</Typography>
    </Box>
  );
});

// how a row of the source finds its row, in a few words
export function identifyText(identify) {
  const by = identify?.by ?? 'guid';
  const pairText = (pair) => (pair.source === pair.target ? pair.source : `${pair.source} = ${pair.target}`);
  if (by === 'guid') return t('The same id (GUID)');
  if (by === 'key') return t('The same values of: {columns}', { columns: (identify.columnList ?? []).map(pairText).join(', ') });
  return t('An expression of pairs of columns (AND, OR, NOT)');
}

// what an action checks: its rows, how they are found, how many columns are compared
const SpecLines = observer(function SpecLines({ spec }) {
  if (!spec) return null;
  const compared = (spec.columnList ?? []).filter((column) => column.judge === 'equal').length;
  const ignored = (spec.columnList ?? []).length - compared;
  const lineList = [
    spec.kind === 'row-compare' && ['How a row finds its row', identifyText(spec.identify)],
    ['Rows of the source', spec.rowSetCount ? t('A set of {count} rows, given by their ids', { count: spec.rowSetCount }) + (spec.filterText ? ` · ${spec.filterText}` : '') : spec.filterText || t('Every row')],
    ['Rows of the target', spec.targetFilterText || t('Every row')],
    spec.kind === 'row-compare' && ['Columns compared', t('{compared} compared, {ignored} not compared', { compared, ignored }) + (spec.leftOutList?.length ? ` · ${t('{count} rules left out', { count: spec.leftOutList.length })}` : '')],
    spec.kind === 'row-compare' && ['Rows per batch', numberText(spec.batchSize)],
  ].filter(Boolean);
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', columnGap: 2, rowGap: 0.5, fontSize: 13 }}>
      {lineList.map(([label, value]) => (
        <Box key={label} sx={{ display: 'contents' }}>
          <Typography color="text.secondary" sx={{ fontSize: 13 }}>{t(label)}</Typography>
          <Typography sx={{ fontSize: 13, overflowWrap: 'anywhere' }}>{value}</Typography>
        </Box>
      ))}
    </Box>
  );
});

// ---------- the rows that are not the same

// what a row that is not the same says of itself, in one line
function rowSaid(row, action) {
  if (row.outcome === 'different') return (row.diff ?? []).map((one) => `${columnText(action, one.column)} (${diffWhyText(one, t)})`).join(', ');
  if (row.outcome === 'missing') return row.key ? t('No row of the target for the key {key}', { key: row.key }) : t('No row of the target has this id');
  if (row.outcome === 'ambiguous') return t('{count} rows of the target for the key {key}', { count: row.targetCount, key: row.key });
  return notJudgedSaid(row, action);
}

// the two ways the rows are shown: side by side first, the way they start in
const ROW_VIEW_LIST = [
  { value: 'sides', label: 'Side by side', icon: VerticalSplitOutlined, tip: 'The source at the left, the rows of the target it found at the right, only the columns something is wrong in' },
  { value: 'list', label: 'List', icon: ViewListOutlined, tip: 'One row a line, with what differs or why' },
];

const RowList = observer(function RowList({ action }) {
  const [chosenList, setChosenList] = useState([]);
  const [page, setPage] = useState({ offset: 0, limit: 50 });
  const [found, setFound] = useState(null);
  const [isBusy, setIsBusy] = useState(false);
  const outcomeKey = chosenList.join(',');
  const isSides = store.rowView === 'sides';
  useEffect(() => {
    let isLive = true;
    setIsBusy(true);
    rowsRead(action.order, { outcomeList: chosenList, offset: page.offset, limit: page.limit, isSideBySide: isSides })
      .then((answer) => { if (isLive) setFound(answer); })
      .catch((error) => { if (isLive) store.noticeSet('error', error.message); })
      .finally(() => { if (isLive) setIsBusy(false); });
    return () => { isLive = false; };
  }, [action.order, action.timeEnd, outcomeKey, page.offset, page.limit, isSides]);
  const count = action.count ?? {};
  const problemList = OUTCOME_PROBLEM_LIST.map((one) => ({ id: one.id, label: one.label, count: count[one.id] ?? 0, color: one.color }));
  const problem = problemList.reduce((sum, one) => sum + one.count, 0);
  if (!problem) return null;
  // the rows that are the same, beside those that are not: their number alone (they are counted, never listed)
  const same = OUTCOME_LIST.find((one) => one.id === 'same');
  const itemList = [...problemList, { id: same.id, label: same.label, count: count.same ?? 0, color: same.color,
    disabledWhy: t('Rows that are the same are counted, not listed here: only their ids are kept, in rows.jsonl of the check item.') }];
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
        <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>{t('Rows that are not the same')}</Typography>
        <FilterChipSet itemList={itemList} chosenList={chosenList} allCount={problem} onChange={(next) => { setChosenList(next); setPage((before) => ({ ...before, offset: 0 })); }} />
        <Box sx={{ flex: 1 }} />
        <PagerBar offset={page.offset} limit={page.limit} total={found?.total ?? null} isBusy={isBusy} limitList={[50, 100, 200]} onChange={setPage} label={t('Rows that are not the same')} />
        <PageModeSwitch value={store.rowView} onChange={(next) => store.rowViewSet(next)} label="How the rows are shown" modeList={ROW_VIEW_LIST} />
      </Box>
      {isSides ? (
        <>
          <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>
            {t('Red: a value that differs (what it became after its steps under it). Amber: a value a step refused, a record not there. ＝: the same.')}
          </Typography>
          {found?.sideBySide?.groupList?.length ? <PairedTables {...sidesTablesOf(found.sideBySide)} chosenId={store.dialog?.kind === 'row' ? store.dialog.param.row?.id : undefined}
            onGroupClick={(group) => store.dialogOpen('row', { row: { id: group.id }, action })} />
            : <Empty>{isBusy || (found && !found.sideBySide) ? t('Reading the rows…') : t('No row of these outcomes.')}</Empty>}
        </>
      ) : (
      <DataTable rowKey={(one) => one.id} empty={isBusy ? t('Reading the rows…') : t('No row of these outcomes.')}
        onRowClick={(row) => store.dialogOpen('row', { row, action })}
        columnList={[
          { key: 'id', title: 'Source row id', isNoWrap: true, widthSample: '00000000-0000-0000-0000-000000000000' },
          { key: 'outcome', title: 'Outcome', isNoWrap: true, widthSample: t('Not judged'),
            render: (row) => <Box component="span" sx={{ color: OUTCOME_BY_ID[row.outcome]?.color, fontWeight: 600 }}>{t(OUTCOME_BY_ID[row.outcome]?.label ?? row.outcome)}</Box> },
          { key: 'said', title: 'What differs', render: (row) => rowSaid(row, action) },
        ]}
        rowList={found?.rowList ?? []} />
      )}
    </Box>
  );
});

// ---------- the panel

const Running = observer(function Running({ action }) {
  const batchTotal = action.batchList.length;
  const goingList = action.batchList.filter((batch) => batch.state === 'running');
  const failedAttempt = action.batchList.reduce((sum, batch) => sum + batch.attemptList.filter((one) => one.state === 'failed').length, 0);
  const isCount = action.kind === 'row-count';
  const of = action.countOfTables;
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
      <Typography sx={{ fontSize: 13.5 }}>{t(PHASE_LABEL[action.phase] ?? 'Running')}…</Typography>
      {(action.phase === 'batches' || batchTotal > 0) && !isCount && <BatchMap action={action} />}
      {isCount && of && (
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 1 }}>
          <CountTile label="Rows of the source counted so far" value={of.sourceRead} />
          <CountTile label="Rows of the target counted so far" value={of.targetRead} />
        </Box>
      )}
      {!isCount && action.phase === 'batches' && (
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 1 }}>
          <CountTile label="Rows handed on" value={action.rowNow} />
          <CountTile label="Rows of the table" value={action.rowCount} />
          <CountTile label="Batches going" value={goingList.length} />
          <CountTile label="Attempts failed, tried again" value={failedAttempt} color="warning.main" />
        </Box>
      )}
      {goingList.length > 0 && !isCount && (
        <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>
          {goingList.slice(0, 8).map((batch) => t('batch {index} by worker {worker}', { index: batch.index + 1, worker: batch.worker })).join(' · ')}
        </Typography>
      )}
    </Box>
  );
});

// the batches of an action, a block each in the color of where it stands (as the Migration check draws
// them): waiting, going (with the number of the worker on it), done with every row the same or not,
// failed; under the pointer what it found, which worker, how many attempts
const BatchMap = observer(function BatchMap({ action }) {
  const total = action.batchList.length;
  const done = action.batchList.filter((batch) => batch.state === 'done').length;
  const block = (batch) => {
    const count = batch.count ?? {};
    const failed = batch.attemptList.filter((one) => one.state === 'failed').length;
    return {
      // the worker on a batch going is drawn on its block: which of them works where, at a glance
      id: String(batch.index), state: batchStateOf(batch), mark: batch.state === 'running' && batch.worker ? String(batch.worker) : undefined,
      title: t('Batch {index} of {count}', { index: countPad(batch.index + 1, total), count: total }),
      fieldList: [
        { label: 'Rows', value: numberText(batch.rowCount) },
        { label: 'Worker', value: batch.worker || undefined },
        { label: 'Attempts', value: batch.attemptList.length > 1 || failed ? t('{count}, {failed} of them failed', { count: batch.attemptList.length, failed }) : undefined },
        ...OUTCOME_LIST.map((one) => ({ label: one.label, value: count[one.id] ? numberText(count[one.id]) : undefined })),
        { label: 'Error', value: batch.error ? String(batch.error).slice(0, 200) : undefined },
      ],
    };
  };
  const sectionList = [{
    id: 'batches',
    groupList: [{
      id: action.id, label: t('Batches'), note: total ? t('{done} of {total} done', { done, total }) : undefined,
      emptyText: action.phase === 'prepare' ? 'cutting its batches' : 'not started', blockList: action.batchList.map(block),
    }],
  }];
  return <BlockMap stateList={BATCH_STATE_LIST} sectionList={sectionList} />;
});

const BatchSummary = observer(function BatchSummary({ action }) {
  const total = action.batchList.length;
  if (!total || action.kind === 'row-count') return null;
  const attempts = action.batchList.reduce((sum, batch) => sum + batch.attemptList.length, 0);
  const failed = action.batchList.reduce((sum, batch) => sum + batch.attemptList.filter((one) => one.state === 'failed').length, 0);
  // how many are done is the map's to say; under it, what it does not: the attempts, the time
  const partList = [
    attempts > total || failed ? t('{attempts} attempts, {failed} of them failed and tried again', { attempts, failed }) : '',
    action.timeStart ? `${timeShort(action.timeStart)}${action.timeEnd ? ` – ${timeShort(action.timeEnd)}` : ''}` : '',
  ].filter(Boolean);
  return (
    <>
      <BatchMap action={action} />
      {partList.length > 0 && <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{partList.join(' · ')}</Typography>}
    </>
  );
});

const Done = observer(function Done({ action }) {
  const of = action.countOfTables;
  if (of) {
    const isSame = of.sourceCount === of.targetCount;
    return (
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 1 }}>
          <CountTile label="Rows of the source" value={of.sourceCount} isStrong />
          <CountTile label="Rows of the target" value={of.targetCount} isStrong color={isSame ? undefined : 'warning.main'} />
          <CountTile label="Difference" value={Math.abs(of.sourceCount - of.targetCount)} isStrong color="warning.main" />
        </Box>
        <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>
          {t('Counted of the rows read: {source} of the source, {target} of the target', { source: numberText(of.sourceRead), target: numberText(of.targetRead) })}
          {action.timeStart ? ` · ${timeShort(action.timeStart)} – ${timeShort(action.timeEnd)}` : ''}
        </Typography>
      </Box>
    );
  }
  const count = action.count;
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(6, minmax(0, 1fr))', gap: 1 }}>
        <CountTile label="Checked" value={count.checked} isStrong />
        {OUTCOME_LIST.map((one) => <CountTile key={one.id} label={one.label} value={count[one.id]} color={one.color} isStrong />)}
      </Box>
      <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>
        {t('{read} rows read', { read: numberText(count.read) })}
        {count.filtered ? ` · ${t('{count} left out by the conditions of the source', { count: numberText(count.filtered) })}` : ''}
        {count.filteredTarget ? ` · ${t('{count} left out by the conditions of the target', { count: numberText(count.filteredTarget) })}` : ''}
        {action.keyIndex ? ` · ${t('target: {rows} rows, {empty} without a key, {duplicate} keys shared by several rows', { rows: numberText(action.keyIndex.rowCount), empty: numberText(action.keyIndex.emptyCount), duplicate: numberText(action.keyIndex.duplicateCount) })}` : ''}
      </Typography>
      <BatchSummary action={action} />
      {action.columnDiffList.length > 0 && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
          <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{t('Columns that differ')}</Typography>
          {action.columnDiffList.map((one) => {
            const name = columnNameOf(action, one.column);
            return (
              <Chip key={one.column} title={one.column} sx={{ height: 22 }}
                label={<span>{name || one.column}{name && <Box component="span" sx={{ color: 'text.secondary' }}> {one.column}</Box>} <b>{numberText(one.count)}</b></span>} />
            );
          })}
        </Box>
      )}
      <RowList action={action} />
    </Box>
  );
});

// the workbook written of the action as it ended (the run's autoExport): where it is, shown in the file
// manager by a press; why it could not be written
const AutoExport = observer(function AutoExport({ action }) {
  const written = action.autoExport;
  if (!written) return null;
  if (written.error) {
    return (
      <Alert severity="warning" sx={{ py: 0, '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}>
        {t('The Excel workbook of this check item could not be written into {dir}: {why}. Its result is kept: Export… writes it when asked.', { dir: written.dir, why: said(written.error) })}
      </Alert>
    );
  }
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0 }}>
      <DescriptionOutlined sx={{ fontSize: 17, color: 'success.main', flex: 'none' }} />
      <Typography sx={{ fontSize: 12.5, minWidth: 0, overflowWrap: 'anywhere', userSelect: 'text' }} title={written.path}>
        {action.kind === 'row-count' ? t('Excel workbook written: {name}', { name: written.name }) : t('Excel workbook written: {name} ({count} rows with problems)', { name: written.name, count: numberText(written.rowCount ?? 0) })}
        <Box component="span" sx={{ color: 'text.secondary' }}> · {written.dir}</Box>
      </Typography>
      <Box sx={{ flex: 1 }} />
      {isWindow && <ActionButton variant="text" isCompact icon={<FolderOpenOutlined />} onClick={() => pathReveal(written.path)}>Show the file</ActionButton>}
    </Box>
  );
});

export const ActionPanel = observer(function ActionPanel({ action, count }) {
  const isExamined = store.mode === 'examine';
  const verdict = action.state === 'done' ? (action.isClean ? { label: 'Clean', color: 'success' } : { label: 'With differences', color: 'warning' }) : null;
  return (
    <Box sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      <Box>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0 }}>
          <Typography color="text.secondary" sx={{ fontSize: 13, flex: 'none', whiteSpace: 'pre' }}>{countPad(orderShownOf(action), count)} / {count}</Typography>
          <Chip label={t(KIND_LABEL[action.kind] ?? action.kind)} sx={{ height: 22, flex: 'none' }} />
          <Typography component="h3" sx={{ fontSize: 15.5, fontWeight: 600, minWidth: 0 }} noWrap title={action.name}>{action.name}</Typography>
          <Box sx={{ flex: 1 }} />
          <ActionButton variant="text" isCompact onClick={() => store.dialogOpen('plan', { actionOrder: orderShownOf(action) })}>What it checks…</ActionButton>
          <Chip label={t(STATE_LABEL[action.state])} color={STATE_COLOR[action.state]} variant={action.state === 'pending' || action.state === 'stopped' ? 'outlined' : 'filled'} sx={{ height: 22, flex: 'none' }} />
          {verdict && <Chip label={t(verdict.label)} color={verdict.color} sx={{ height: 22, flex: 'none', fontWeight: 600 }} />}
        </Box>
        <Typography color="text.secondary" sx={{ mt: 0.25, fontSize: 12.5, overflowWrap: 'anywhere' }}>
          {action.sourceTableName} ({action.sourceTable}) → {action.targetTableName} ({action.targetTable})
        </Typography>
      </Box>
      {action.state === 'pending' && (
        <>
          <SpecLines spec={action.spec} />
          <Empty>{t(isExamined ? 'This action was not run.' : 'Not run yet. It runs when you ask for it, below.')}</Empty>
        </>
      )}
      {action.state === 'running' && <Running action={action} />}
      {action.state === 'failed' && (
        <>
          <Alert severity="error" sx={{ '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}>
            <Box sx={{ fontWeight: 600 }}>{t('The action did not end. What its batches found so far is kept: run again, it does only what is not done.')}</Box>
            {action.error}
          </Alert>
          <BatchSummary action={action} />
        </>
      )}
      {action.state === 'stopped' && (
        <>
          <Alert severity="info">{t('Stopped. What its batches found so far is kept: run again, it does only what is not done.')}</Alert>
          <BatchSummary action={action} />
        </>
      )}
      {action.state === 'done' && <AutoExport action={action} />}
      {action.state === 'done' && <Done action={action} />}
      {action.noteList.length > 0 && (
        <Alert severity="warning" sx={{ py: 0, '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}>
          {action.noteList.map((note, index) => <Box key={index}>{note}</Box>)}
        </Alert>
      )}
    </Box>
  );
});
