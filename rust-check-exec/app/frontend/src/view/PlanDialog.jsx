// The plan read, before it is run and while it is (doc/chk_impl_exec_tool.md#the-setup): the actions that
// run, each with what it checks; those left out and why; what the plan was told when it was compiled.
// With actionOrder, one action alone: its rows, how they are found, every column rule.
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { DataTable, DetailDialog } from '@wwf971/react-comp-misc/mui';
import { said, t } from '../i18n.js';
import { store } from '../store.js';
import { identifyText } from './ActionPanel.jsx';
import { KIND_LABEL, hashShort, numberText } from './words.js';

const LEVEL_COLOR = { error: 'error.main', warning: 'warning.main', note: 'text.secondary' };
const LEVEL_LABEL = { error: 'Error', warning: 'Warning', note: 'Note' };

const Part = observer(function Part({ title, children }) {
  return (
    <Box sx={{ flex: 'none' }}>
      <Typography sx={{ fontSize: 13.5, fontWeight: 600, mb: 0.75 }}>{t(title)}</Typography>
      {children}
    </Box>
  );
});

// one action: what it checks, column by column
const ActionBody = observer(function ActionBody({ spec }) {
  const lineList = [
    ['Kind', t(KIND_LABEL[spec.kind] ?? spec.kind)],
    ['Source table', `${spec.source.tableName} (${spec.source.table})`],
    ['Target table', `${spec.target.tableName} (${spec.target.table})`],
    spec.kind === 'row-compare' && ['How a row finds its row', identifyText(spec.identify)],
    ['Rows of the source', spec.rowSetCount ? t('A set of {count} rows, given by their ids', { count: spec.rowSetCount }) + (spec.filterText ? ` · ${spec.filterText}` : '') : spec.filterText || t('Every row')],
    ['Rows of the target', spec.targetFilterText || t('Every row')],
    spec.kind === 'row-compare' && ['Rows per batch', numberText(spec.batchSize)],
    spec.note && ['Note', spec.note],
    ['Hash of the action', hashShort(spec.hash)],
  ].filter(Boolean);
  return (
    <>
      <Box sx={{ flex: 'none', display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', columnGap: 2, rowGap: 0.5 }}>
        {lineList.map(([label, value]) => (
          <Box key={label} sx={{ display: 'contents' }}>
            <Typography color="text.secondary" sx={{ fontSize: 13 }}>{t(label)}</Typography>
            <Typography sx={{ fontSize: 13, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }}>{value}</Typography>
          </Box>
        ))}
      </Box>
      {spec.kind === 'row-compare' && (
        <Part title="How each column is judged the same">
          <DataTable rowKey={(one) => one.id} empty="No column is compared: a row is only looked for in the target." rowList={spec.columnList}
            columnList={[
              { key: 'source', title: 'Source column', render: (one) => (one.source ? `${one.sourceName} (${one.source})` : '') },
              { key: 'target', title: 'Target column', render: (one) => (one.target ? `${one.targetName} (${one.target})` : '') },
              { key: 'label', title: 'Compared', render: (one) => <Box component="span" sx={{ color: one.judge === 'ignore' ? 'text.disabled' : undefined }}>{said(one.label)}</Box> },
            ]} />
        </Part>
      )}
      {(spec.leftOutList ?? []).length > 0 && (
        <Part title="Rules left out: what they need is not there">
          <DataTable rowKey={(one) => one.index} rowList={spec.leftOutList}
            columnList={[
              { key: 'source', title: 'Source column' },
              { key: 'target', title: 'Target column' },
              { key: 'why', title: 'Why' },
            ]} />
        </Part>
      )}
    </>
  );
});

export const PlanDialog = observer(function PlanDialog({ actionOrder }) {
  const chosen = store.setup?.plan?.chosen;
  const view = store.mode === 'setup' ? null : store.view;
  // what is read: of a run (or a folder examined) what it holds, else the plan chosen in the setup
  const actionList = view ? view.actionList.map((action) => action.spec).filter(Boolean) : chosen?.actionList ?? [];
  const leftOutList = view ? view.leftOutList ?? [] : chosen?.leftOutList ?? [];
  const problemList = view ? view.problemList ?? [] : chosen?.problemList ?? [];
  const name = view ? view.plan.name : chosen?.name;
  const close = () => store.dialogClose();
  if (actionOrder) {
    const spec = actionList.find((one) => one.order === actionOrder);
    return (
      <DetailDialog width="md" title={spec ? `${spec.order} · ${spec.name}` : t('Action')} onClose={close}>
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', display: 'flex', flexDirection: 'column', gap: 2, pr: 0.5 }}>
          {spec ? <ActionBody spec={spec} /> : <Typography color="text.secondary">{t('What this action checks was not kept with its result.')}</Typography>}
        </Box>
      </DetailDialog>
    );
  }
  return (
    <DetailDialog width="md" title={name ?? t('Check plan')} onClose={close}>
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', display: 'flex', flexDirection: 'column', gap: 2, pr: 0.5 }}>
        {problemList.length > 0 && (
          <Part title="What the plan was told">
            <DataTable rowKey={(one) => `${one.where}:${one.message}`} rowList={problemList}
              columnList={[
                { key: 'level', title: 'Level', isNoWrap: true, render: (one) => <Box component="span" sx={{ color: LEVEL_COLOR[one.level], fontWeight: 600 }}>{t(LEVEL_LABEL[one.level] ?? one.level)}</Box> },
                { key: 'where', title: 'Where' },
                { key: 'message', title: 'What' },
              ]} />
          </Part>
        )}
        {leftOutList.length > 0 && (
          <Part title="Actions left out of the run">
            <DataTable rowKey={(one) => one.id} rowList={leftOutList}
              columnList={[
                { key: 'kind', title: 'Kind', isNoWrap: true, render: (one) => t(KIND_LABEL[one.kind] ?? one.kind) },
                { key: 'name', title: 'Action' },
                { key: 'why', title: 'Why', render: (one) => said(one.why) },
              ]} />
          </Part>
        )}
        <Part title="Actions that run, in their order">
          <DataTable rowKey={(one) => one.id} rowList={actionList} onRowClick={(spec) => store.dialogOpen('plan', { actionOrder: spec.order })}
            columnList={[
              { key: 'order', title: 'No.', isNum: true, isTight: true },
              { key: 'kind', title: 'Kind', isNoWrap: true, render: (one) => t(KIND_LABEL[one.kind] ?? one.kind) },
              { key: 'name', title: 'Action' },
              { key: 'table', title: 'Source table → target table', render: (one) => `${one.source.table} → ${one.target.table}` },
              { key: 'column', title: 'Columns compared', isNum: true, render: (one) => (one.kind === 'row-compare' ? one.columnList.filter((column) => column.judge === 'equal').length : '') },
              // where the workbook of each goes, when the plan file names a folder for one of them
              ...(actionList.some((one) => one.outputFolder) ? [{ key: 'outputFolder', title: 'Folder of its workbook', render: (one) => one.outputFolder || t('export/ of the run') }] : []),
            ]} />
        </Part>
      </Box>
    </DetailDialog>
  );
});
