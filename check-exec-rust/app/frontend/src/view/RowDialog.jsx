// One row that is not the same, whole (doc/chk_impl_exec_tool.md#an-action-in-the-window): which row of
// the source, which row of the target it was held against, and what differs column by column, or why it
// could not be judged.
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { observer } from 'mobx-react-lite';
import { DataTable, DetailDialog } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { OUTCOME_BY_ID, columnText, notJudgedSaid } from './words.js';

// a value of a database as a person reads it: nothing is said so, a text as it is
const valueText = (value) => (value === null || value === undefined ? t('(nothing)') : value === '' ? t('(empty text)') : typeof value === 'object' ? JSON.stringify(value) : String(value));

const Line = observer(function Line({ label, children }) {
  if (children === undefined || children === null || children === '') return null;
  return (
    <Box sx={{ display: 'contents' }}>
      <Typography color="text.secondary" sx={{ fontSize: 13 }}>{t(label)}</Typography>
      <Typography component="div" sx={{ fontSize: 13, overflowWrap: 'anywhere', userSelect: 'text' }}>{children}</Typography>
    </Box>
  );
});

export const RowDialog = observer(function RowDialog({ row, action }) {
  const outcome = OUTCOME_BY_ID[row.outcome];
  const step = row.step ? `${t('step {index}', { index: row.step.index + 1 })} · ${row.step.name || row.step.op}` : '';
  return (
    <DetailDialog width="md" onClose={() => store.dialogClose()}
      title={<Box component="span"><Box component="span" sx={{ color: outcome?.color }}>{t(outcome?.label ?? row.outcome)}</Box> · {action.name}</Box>}>
      <Box sx={{ flex: 'none', display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', columnGap: 2, rowGap: 0.5 }}>
        <Line label="Source row id">{row.id}</Line>
        <Line label="Target row id">{row.targetId}</Line>
        <Line label="Key it was looked for with">{row.key}</Line>
        <Line label="Rows of the target found">{row.targetCount ? `${row.targetCount}: ${(row.targetIdList ?? []).join(', ')}${row.targetCount > (row.targetIdList ?? []).length ? ' …' : ''}` : ''}</Line>
        <Line label="Why it was not judged">{row.outcome === 'failed' ? notJudgedSaid(row, action) : ''}</Line>
        <Line label="As the tool wrote it">{row.outcome === 'failed' && notJudgedSaid(row, action) !== row.reason ? row.reason : ''}</Line>
        <Line label="Column">{row.column ? columnText(action, row.column) : (row.columnList ?? []).map((one) => columnText(action, one)).join(', ')}</Line>
        <Line label="Side">{row.side ? t(row.side === 'target' ? 'Target' : 'Source') : ''}</Line>
        <Line label="Value the step was given">{row.value !== undefined ? valueText(row.value) : ''}</Line>
        <Line label="Step that refused it">{step}</Line>
        <Line label="Record referred to">{row.record ? `${row.record} (${row.table})` : ''}</Line>
      </Box>
      {(row.diff ?? []).length > 0 && (
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <DataTable rowKey={(one) => one.column} rowList={row.diff}
            columnList={[
              { key: 'column', title: 'Column', isNoWrap: true, render: (one) => columnText(action, one.column) + (one.part ? ` (${t(one.part)})` : '') },
              { key: 'source', title: 'Source value', render: (one) => valueText(one.source) },
              { key: 'expected', title: 'Expected in the target', render: (one) => ('expected' in one ? valueText(one.expected) : '') },
              { key: 'target', title: 'Target value', render: (one) => valueText(one.target) },
              { key: 'actual', title: 'Target value, through its steps', render: (one) => ('actual' in one ? valueText(one.actual) : '') },
            ]} />
        </Box>
      )}
    </DetailDialog>
  );
});
