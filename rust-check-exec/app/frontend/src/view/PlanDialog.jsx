// The plan read, before it is run and while it is (doc/chk_impl_exec_tool.md#the-setup), in a large dialog
// that changes nothing, three ways (the switch at its top right, kept for as long as the window is open):
//
//   document   the plan as a document, as the Migration check shows one: its parameters, which table is
//              checked against which, each check item with how its rows are found and how each column is
//              compared, its option set mappings
//   scenes     the plan as its scenes on the card diagram framework, read only: the plan, a check item with
//              its two tables and a line per column compared, a column through its steps, a mapping
//   run        what the tool runs of it: the check items that run, each with what it checks; those left out
//              and why; what the plan was told when it was compiled
//
// The first two are the views of the Migration check themselves (plan-read/PlanRead.jsx, loaded when one is
// first shown), drawing what the core describes of the plan (plan/view: src/plan-view.js). With actionOrder,
// one check item alone in every mode: its part of the document, its scene, what the tool runs of it.
import { Component, Suspense, lazy, useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import HubOutlined from '@mui/icons-material/HubOutlined';
import PlaylistPlayOutlined from '@mui/icons-material/PlaylistPlayOutlined';
import { DataTable, DetailDialog } from '@wwf971/react-comp-misc/mui';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { said, t } from '../i18n.js';
import { planView, planViewDrop, planViewRead } from '../plan-view.js';
import { orderShownOf, store } from '../store.js';
import { identifyText } from './ActionPanel.jsx';
import { KIND_LABEL, hashShort, numberText } from './words.js';

// the views of the Migration check and the card diagram framework under them: loaded when the plan is first read so
const PlanRead = lazy(() => import('../plan-read/PlanRead.jsx'));

const LEVEL_COLOR = { error: 'error.main', warning: 'warning.main', note: 'text.secondary' };
const LEVEL_LABEL = { error: 'Error', warning: 'Warning', note: 'Note' };

const MODE_LIST = [
  { value: 'document', label: 'Document', icon: ArticleOutlined, tip: 'The plan as a document: its parameters, its check items one after another, its mappings' },
  { value: 'scenes', label: 'Scenes', icon: HubOutlined, tip: 'The plan as its scenes, read only' },
  { value: 'run', label: 'What runs', icon: PlaylistPlayOutlined, tip: 'What the tool runs of it: its check items in their order, those left out and why, what the plan was told' },
];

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

// what is read of the plan as the tool runs it: of a run (or a folder examined) what it holds, else the plan chosen in the setup
function planRunOf() {
  const chosen = store.setup?.plan?.chosen;
  const view = store.mode === 'setup' ? null : store.view;
  return {
    // (each under its place in the plan: one run alone is the first of its run, and not of its plan)
    actionList: view ? view.actionList.filter((action) => action.spec).map((action) => ({ ...action.spec, order: orderShownOf(action) })) : chosen?.actionList ?? [],
    leftOutList: view ? view.leftOutList ?? [] : chosen?.leftOutList ?? [],
    problemList: view ? view.problemList ?? [] : chosen?.problemList ?? [],
    name: view ? view.plan.name : chosen?.name,
  };
}

// what the tool runs of the plan: what it was told, what is left out, the check items that run; or one of them alone
const RunBody = observer(function RunBody({ actionOrder, onAction }) {
  const { actionList, leftOutList, problemList } = planRunOf();
  if (actionOrder) {
    const spec = actionList.find((one) => one.order === actionOrder);
    return spec ? <ActionBody spec={spec} /> : <Typography color="text.secondary">{t('What this action checks was not kept with its result.')}</Typography>;
  }
  return (
    <>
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
        <DataTable rowKey={(one) => one.id} rowList={actionList} onRowClick={(spec) => onAction(spec.order)}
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
    </>
  );
});

// what could not be shown of the plan, said in its place with where it is still read: the tables of What runs
const ReadFailed = observer(function ReadFailed({ lead, why }) {
  return (
    <Alert severity="warning" sx={{ flex: 'none', '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}>
      <Box sx={{ fontWeight: 600 }}>{t(lead)}</Box>
      {why && <Box>{said(why)}</Box>}
      <Box sx={{ mt: 0.5 }}>{t('What runs still shows the plan, as the tool compiled it.')}</Box>
    </Alert>
  );
});

// the views of the plan that could not be loaded or drawn are said in their place: the dialog stays, and What runs with it
class ReadGuard extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return <ReadFailed lead="The plan could not be drawn this way." why={String(this.state.error?.message ?? this.state.error)} />;
  }
}

const Waiting = observer(function Waiting() {
  return <Typography color="text.secondary" sx={{ fontSize: 13 }}>{t('Reading the plan…')}</Typography>;
});

// the plan as a document or as its scenes: what the core described of it, drawn by the views of the Migration check
const ReadBody = observer(function ReadBody({ mode, actionOrder }) {
  if (planView.state === 'failed') return <ReadFailed lead="The plan could not be read this way." why={planView.error} />;
  if (planView.state !== 'read') return <Waiting />;
  return (
    <ReadGuard key={mode}>
      <Suspense fallback={<Waiting />}>
        <PlanRead mode={mode} plan={planView.data.plan} actionId={actionOrder ? planView.actionIdOf(actionOrder) : null} />
      </Suspense>
    </ReadGuard>
  );
});

export const PlanDialog = observer(function PlanDialog({ actionOrder, tab }) {
  // what the plan was told is under What runs: asked for by its place (See them…), it opens there
  const [mode, setMode] = useState(tab === 'problem' ? 'run' : planView.mode);
  const { actionList, leftOutList, problemList, name } = planRunOf();
  useEffect(() => {
    planViewRead();
    return planViewDrop;
  }, []);
  const close = () => store.dialogClose();
  const spec = actionOrder ? actionList.find((one) => one.order === actionOrder) : null;
  const errorCount = problemList.filter((one) => one.level === 'error').length;
  // what the document and the scenes do not say of the plan (they are the plan itself), said in a line over them
  const lead = actionOrder || mode === 'run' ? '' : [
    errorCount > 0 ? t('The plan cannot run as it is: what it was told is under What runs.') : '',
    leftOutList.length > 0 ? t('{count} of its check items are left out of the run: which, and why, is under What runs.', { count: leftOutList.length }) : '',
  ].filter(Boolean).join(' ');
  return (
    <DetailDialog isLarge title={actionOrder ? (spec ? `${spec.order} · ${spec.name}` : t('Action')) : name ?? t('Check plan')} lead={lead} onClose={close}
      headerActions={<PageModeSwitch value={mode} onChange={(next) => { setMode(next); planView.modeSet(next); }} label="How the plan is shown" modeList={MODE_LIST} />}>
      {mode === 'run' ? (
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', display: 'flex', flexDirection: 'column', gap: 2, pr: 0.5 }}>
          <RunBody actionOrder={actionOrder} onAction={(order) => store.dialogOpen('plan', { actionOrder: order })} />
        </Box>
      ) : (
        <Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
          <ReadBody mode={mode} actionOrder={actionOrder} />
        </Box>
      )}
    </DetailDialog>
  );
});
