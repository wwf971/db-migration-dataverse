// The tool Migration check input (doc/chk_impl_input_ui.md): what a migration check runs, written by the
// people who know the tables, and sent as a pack to whoever runs the check. Its pages stand under
// /check-input, in the input mode (a workspace of its own); the databases and connections imported to find
// tables by are the base resources, drawn by the pages every tool has for them (App.jsx).
//
//   /check-input                     the landing page: the kinds, managing everything, sending and receiving,
//                                    where tables come from
//   /check-input/versioned-plan      the migration check plans, kept in versions (the plan a person makes)
//                                    /check-input/versioned-plan/{id}   one (CheckInputVersionedPlan.jsx), its versions a panel of it
//                                    /check-input/versioned-plan/{id}/action/{action}   an action it holds (CheckInputAction.jsx)
//   /check-input/plan                the single migration check plans /check-input/plan/{id}         one (CheckInputPlan.jsx)
//   /check-input/action              the check actions                /check-input/action/{id}       one (CheckInputAction.jsx)
//   /check-input/scope               the scopes                       /check-input/scope/{id}        one (CheckInputScope.jsx)
//   /check-input/choice-map          the option set mappings          /check-input/choice-map/{id}   one (CheckInputChoiceMap.jsx)
//
// It is kept simple on purpose: a kind is a list, a resource is a page of a few sections, each changed in a
// form of its own and saved at once. No canvas: what is written here is run elsewhere. A plan keeps its
// versions (a single plan does not): linear, the latest changed, any two compared.
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { ActionButton, Empty, ExampleMark, FormDialog, NameCell, Page, ResourceIcon, RowActions, Section, TimeText } from '@wwf971/react-comp-misc/mui';
import { ItemGallery, viewModeListOf } from '@wwf971/react-comp-misc/mui/ItemGallery.jsx';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { isApp } from '../api.js';
import { fileImportPick, fileTakerRegister } from '../file/file-act.js';
import { ResourceImportButton, exportOpenerRegister } from '../file/FileAction.jsx';
import { pluginHostActRegister } from '../plugins/plugin-act.js';
import { pathSegmentList } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { uiState } from '../ui-state.js';
import { CheckInputActionDetail, CheckInputPlanActionDetail, checkInputActionDialogs } from './CheckInputAction.jsx';
import { CheckInputVersionedPlanDetail, checkInputVersionedPlanDialogs } from './CheckInputVersionedPlan.jsx';
import { CheckInputChoiceMapDetail, checkInputChoiceMapDialogs } from './CheckInputChoiceMap.jsx';
import { checkInputManageDialogs } from './CheckInputManage.jsx';
import { checkInputPackDialogs } from './CheckInputPack.jsx';
import { CheckInputPlanDetail, checkInputPlanDialogs } from './CheckInputPlan.jsx';
import { CheckInputScopeDetail, checkInputScopeDialogs } from './CheckInputScope.jsx';
import { InputMoreMenu, InputName, ProblemChip } from './CheckInputPiece.jsx';
import { inputPackTry, inputRemove, inputResourceNew } from './check-input-act.js';
import { entryIdOf } from './check-input-entry.js';
import {
  INPUT_KIND_EMPTY, INPUT_KIND_LABEL, INPUT_KIND_LABEL_MANY, INPUT_KIND_LIST, INPUT_KIND_WHAT, INPUT_NEW_LABEL, INPUT_NODE_KIND, SCOPE_TYPE_LABEL, inputNameOf, inputPath, inputSummaryText,
  problemStatusOf,
} from './check-input-data.js';

// a pack dropped on the window, or chosen to import, while this tool is shown: what it holds is shown, to take in
fileTakerRegister((source) => (store.tool === 'check-input' ? inputPackTry(source) : false));

// Export… on the page of a base resource (a connection, a pool, a database, a scope of one) while this tool
// is shown: the panel preparing a pack, with that resource in it to start with and the pack named after it
exportOpenerRegister({
  isShown: () => store.tool === 'check-input',
  open: (list, name) => store.dialogOpen('check-input-pack-export', { chosenList: list.map((one) => entryIdOf('resource', one.kind, one.key)), name }),
});

// Export… and Import… on the pages of the plugins this tool holds (plugins/plugin-item.jsx): a query or a
// comparison goes into a pack as anything else of the tool does, and comes out of one
pluginHostActRegister('check-input', {
  itemExport: (kind, id, name) => store.dialogOpen('check-input-pack-export', { chosenList: [entryIdOf('plugin', kind, id)], name }),
  itemImport: () => fileImportPick(),
});

// what the + of a kind does: a scope is asked what it is a set of first, the others are made at once
export const inputNewOf = (kind) => (kind === 'scope' ? store.dialogOpen('check-input-scope-new') : inputResourceNew(kind));

// ---------- the landing page

const KindTile = observer(function KindTile({ kind }) {
  const list = store.inputResourceList.filter((one) => one.kind === kind);
  const problemCount = list.filter((one) => one.errorCount).length;
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', minWidth: 0, border: 1, borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', overflow: 'hidden' }}>
      <ButtonBase onClick={() => store.go(inputPath(kind))} aria-label={t(INPUT_KIND_LABEL_MANY[kind])}
        sx={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'stretch', textAlign: 'left', p: 2, gap: 0.75, '&:hover': { bgcolor: 'action.hover' } }}>
        <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center' }}>
          <ResourceIcon kind={INPUT_NODE_KIND[kind]} size={30} />
          <Typography sx={{ flex: 1, minWidth: 0, fontSize: 15.5, fontWeight: 600 }}>{t(INPUT_KIND_LABEL_MANY[kind])}</Typography>
          <Typography sx={{ fontSize: 22, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{list.length}</Typography>
        </Stack>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{t(INPUT_KIND_WHAT[kind])}</Typography>
        {/* a line there in every state, so the tiles keep one height */}
        <Typography variant="caption" color={problemCount ? 'error' : 'text.secondary'} sx={{ minHeight: 18 }}>{problemCount ? t('{count} not complete yet', { count: problemCount }) : ''}</Typography>
      </ButtonBase>
      <Box sx={{ borderTop: 1, borderColor: 'divider', px: 1, py: 0.75 }}>
        <ActionButton size="small" icon={<AddOutlined />} busyKey="check-input-create" onClick={() => inputNewOf(kind)}>{INPUT_NEW_LABEL[kind]}</ActionButton>
      </Box>
    </Box>
  );
});

const DatabaseRow = observer(function DatabaseRow({ database }) {
  const isListed = Boolean(database.tableList?.time);
  return (
    <ButtonBase onClick={() => store.go(`/database/${database.id}`)} sx={{ justifyContent: 'flex-start', gap: 1.25, px: 1, py: 0.75, borderRadius: 1, textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
      <ResourceIcon kind="database" status={isListed ? '' : 'pending'} size={26} />
      <Box sx={{ minWidth: 0 }}>
        <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 500 }}>{database.name}</Typography>
        <Typography noWrap variant="caption" color="text.secondary" component="div" sx={{ fontVariantNumeric: 'tabular-nums' }}>
          {isListed ? t('{count} table names listed', { count: database.tableList.count }) : t('Its table names are not listed yet: open it and scan them')}
        </Typography>
      </Box>
    </ButtonBase>
  );
});

const CheckInputHome = observer(function CheckInputHome() {
  const databaseList = store.listShown(store.databaseList);
  const workspace = store.workspace;
  return (
    <Page kind="check-input" title={t('Migration check input')}
      lead={t('Write here what a migration check runs: its plans (kept in versions), the actions they are made of, the scopes and the option set mappings they use. What is written is sent as a pack (one zip file) to whoever runs the check, and each resource can be written as an Excel workbook.')}
      action={<>
        <ActionButton icon={<TuneOutlined />} onClick={() => store.dialogOpen('check-input-manage')}>Manage…</ActionButton>
        <ResourceImportButton busyKey="check-input-pack-inspect" />
        <ActionButton icon={<SaveAltOutlined />} variant="contained" onClick={() => store.dialogOpen('check-input-pack-export')}>Export…</ActionButton>
      </>}>
      <Section title={t('What is written here')}>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(3, minmax(0, 1fr))', xl: 'repeat(5, minmax(0, 1fr))' }, gap: 1.5 }}>
          {INPUT_KIND_LIST.map((kind) => <KindTile key={kind} kind={kind} />)}
        </Box>
      </Section>
      <Section title={t('Where tables are found')}
        lead={t('To find a table by its name and copy its columns into an action, import a file the Migration check wrote: a database (with what was read of it: nothing more is needed), or a connection to read a database with. What is copied into an action follows nothing afterwards.')}
        action={<>
          <ActionButton icon={<FileUploadOutlined />} onClick={fileImportPick}>Import a database or a connection…</ActionButton>
        </>}>
        {databaseList.length === 0
          ? <Empty>{t('No database yet. Tables can still be written by hand: their logical name, their display name, their columns.')}</Empty>
          : <Stack spacing={0.25} sx={{ alignItems: 'stretch', maxWidth: 560 }}>{databaseList.map((one) => <DatabaseRow key={one.id} database={one} />)}</Stack>}
      </Section>
      <Section title={t('Where it is kept')} lead={t('Everything of this tool lies in a folder of its own, apart from the workspaces of the tools that run something. The two exchange files and nothing else.')}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
          <Typography variant="body2" sx={{ overflowWrap: 'anywhere', minWidth: 0 }}>{workspace?.root}</Typography>
          {isApp() && workspace?.root && <ActionButton size="small" icon={<FolderOpenOutlined />} onClick={() => window.dmtApp.pathOpen(workspace.root)}>Show the folder</ActionButton>}
        </Stack>
      </Section>
    </Page>
  );
});

// ---------- the list of a kind

const LIST_MODE_LIST = viewModeListOf('Each as an icon', 'One a row, in columns');

// the columns of the list of each kind, after the name
const PLAN_SIDE_COLUMN = { key: 'side', title: 'Source → target', render: (row) => ([row.sideName?.source, row.sideName?.target].some(Boolean) ? `${row.sideName.source || '…'} → ${row.sideName.target || '…'}` : '') };
const COLUMN_BY_KIND = {
  'versioned-plan': [
    PLAN_SIDE_COLUMN,
    { key: 'actionCount', title: 'Actions', isNum: true },
    { key: 'version', title: 'Version', isNoWrap: true, render: (row) => [String(row.versionCount ?? 1), row.version?.alias ? `“${row.version.alias}”` : '', t(row.version?.isLocked ? 'kept as it is' : 'being written')].filter(Boolean).join(' · ') },
  ],
  plan: [
    { key: 'side', title: 'Source → target', render: (row) => ([row.sideName?.source, row.sideName?.target].some(Boolean) ? `${row.sideName.source || '…'} → ${row.sideName.target || '…'}` : '') },
    { key: 'actionCount', title: 'Actions', isNum: true },
  ],
  action: [
    { key: 'check', title: 'Checks', isNoWrap: true, render: (row) => t(row.check === 'row-count' ? 'Row count' : 'Row comparison') },
    { key: 'source', title: 'Source table', render: (row) => row.tableBySide?.source?.logical ?? '' },
    { key: 'target', title: 'Target table', render: (row) => row.tableBySide?.target?.logical ?? '' },
    { key: 'comparedCount', title: 'Columns compared', isNum: true, render: (row) => (row.check === 'row-count' ? '' : row.comparedCount) },
  ],
  scope: [
    { key: 'type', title: 'Set of', isNoWrap: true, render: (row) => t(SCOPE_TYPE_LABEL[row.type] ?? row.type) },
    { key: 'itemCount', title: 'Items', isNum: true },
    { key: 'groupCount', title: 'Groups', isNum: true },
  ],
  'choice-map': [
    { key: 'source', title: 'Source option set', render: (row) => row.choiceBySide?.source ?? '' },
    { key: 'target', title: 'Target option set', render: (row) => row.choiceBySide?.target ?? '' },
    { key: 'pairCount', title: 'Pairs', isNum: true },
  ],
};

const CheckInputList = observer(function CheckInputList({ kind }) {
  const mode = uiState.get('check-input-list.mode');
  const list = store.inputResourceList.filter((one) => one.kind === kind);
  return (
    <Page kind={INPUT_NODE_KIND[kind]} title={t(INPUT_KIND_LABEL_MANY[kind])} lead={t(INPUT_KIND_WHAT[kind])}
      action={<>
        <PageModeSwitch value={mode} onChange={(next) => uiState.set('check-input-list.mode', next)} label="How they are shown" modeList={LIST_MODE_LIST} />
        <ActionButton icon={<AddOutlined />} variant="contained" busyKey="check-input-create" onClick={() => inputNewOf(kind)}>{INPUT_NEW_LABEL[kind]}</ActionButton>
        <ResourceImportButton />
        <ActionButton icon={<SaveAltOutlined />} disabled={!list.length} disabledWhy={t('There is none to export yet.')}
          onClick={() => store.dialogOpen('check-input-pack-export', { chosenList: list.map((one) => ({ kind: one.kind, id: one.id })) })}>Export…</ActionButton>
      </>}>
      <Section>
        <ItemGallery mode={mode} look={kind === 'plan' || kind === 'versioned-plan' ? 'document' : 'card'} itemList={list} itemKey={(row) => row.id} onOpen={(row) => store.go(inputPath(kind, row.id))} tableId={`check-input-${kind}`}
          empty={INPUT_KIND_EMPTY[kind]}
          tileOf={(row) => ({
            title: inputNameOf(row, t), mark: <ResourceIcon kind={INPUT_NODE_KIND[kind]} status={problemStatusOf(row)} size={26} />,
            badge: <Stack direction="row" spacing={0.5}>{row.isExample && <ExampleMark />}<ProblemChip one={row} /></Stack>,
            lineList: [inputSummaryText(row, t), row.description, row.usedByList?.length ? t('Used by {names}', { names: row.usedByList.map((one) => one.name).join(', ') }) : ''],
            foot: row.timeUpdated ? <TimeText value={row.timeUpdated} /> : '',
          })}
          columnList={[
            { key: 'name', title: INPUT_KIND_LABEL[kind], render: (row) => <NameCell name={<InputName resource={row} />} isExample={row.isExample} isWrapAllowed /> },
            ...COLUMN_BY_KIND[kind],
            { key: 'problem', title: 'To put right', isNoWrap: true, render: (row) => <ProblemChip one={row} /> },
            { key: 'usedBy', title: 'Used by', isNoWrap: true, render: (row) => ((row.usedByList ?? []).length > 1 ? t('{name} and {count} more', { name: row.usedByList[0].name, count: row.usedByList.length - 1 }) : row.usedByList?.[0]?.name ?? '') },
            { key: 'timeUpdated', title: 'Changed', isNoWrap: true, render: (row) => <TimeText value={row.timeUpdated} /> },
            { key: 'more', title: '', isTight: true, render: (row) => <RowActions slotList={[{ key: 'more', node: <InputMoreMenu kind={kind} id={row.id} name={inputNameOf(row, t)} usedByList={row.usedByList} /> }]} /> },
          ]} />
      </Section>
    </Page>
  );
});

// ---------- removing a resource: asked first, saying what names it

function CheckInputRemove({ kind, id, name, usedByList = [], onClose }) {
  return (
    <FormDialog title={t('Remove {name}?', { name })} actionLabel={t('Remove')} actionColor="error" actionIcon={<DeleteOutline />} busyKey="check-input-remove" onAction={() => inputRemove(kind, id)} onClose={onClose}
      lead={t(kind === 'versioned-plan' ? 'The plan is taken away with every version of it.' : 'Its file is taken away for good: it has no versions.')}>
      {usedByList.length > 0 && (
        <Typography variant="body2">
          {t('{names} name it: they will say it is not here, and go on without it.', { names: usedByList.map((one) => one.name).join(', ') })}
        </Typography>
      )}
    </FormDialog>
  );
}

export const checkInputDialogs = { 'check-input-remove': CheckInputRemove, ...checkInputPlanDialogs, ...checkInputVersionedPlanDialogs, ...checkInputActionDialogs, ...checkInputScopeDialogs, ...checkInputChoiceMapDialogs, ...checkInputPackDialogs, ...checkInputManageDialogs };

export const CheckInputView = observer(function CheckInputView() {
  const [, kind, id, sub, subId] = pathSegmentList(store.path);
  if (kind === 'versioned-plan') return id ? (sub === 'action' && subId ? <CheckInputPlanActionDetail planId={id} id={subId} /> : <CheckInputVersionedPlanDetail id={id} />) : <CheckInputList kind="versioned-plan" />;
  if (kind === 'plan') return id ? <CheckInputPlanDetail id={id} /> : <CheckInputList kind="plan" />;
  if (kind === 'action') return id ? <CheckInputActionDetail id={id} /> : <CheckInputList kind="action" />;
  if (kind === 'scope') return id ? <CheckInputScopeDetail id={id} /> : <CheckInputList kind="scope" />;
  if (kind === 'choice-map') return id ? <CheckInputChoiceMapDetail id={id} /> : <CheckInputList kind="choice-map" />;
  return <CheckInputHome />;
});
