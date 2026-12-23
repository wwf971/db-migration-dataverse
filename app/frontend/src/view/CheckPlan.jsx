// Check plans (doc/chk_impl_ui.md#the-page-of-a-plan): a series of check actions on the databases a
// plan is given. The page of one is shown in one of two modes, switched at its top right and remembered
// (uiState check-plan.mode), as the page of a database is (PageModeSwitch):
//   overview   the plan as scenes filling the page (graph/check-plan-scenes.js: the plan as a block board,
//              an action as its tables and column rules, an option set mapping), where what the forms do
//              is done too: an action and a mapping are edited where they are drawn (a click on a cell, a
//              row, a line, the label of the settings, the title), and what makes, orders or removes
//              something is a command (the + of the bar, a right-click)
//   details    its sections, without the scenes: what it is given (its parameters: databases with what
//              each is reached through and its active reading, migration plans), its actions, its
//              scopes, its own option set mappings, its problems and its executions
//   document   the plan read as a document (CheckPlanDocument.jsx), nothing changed on it, its parts folded
// Every change is a form one level down (CheckPlanDialog.jsx). A plan is a document kept in versions: the
// line under its title says which version is read and whether it has changes not saved, and saves them
// (CheckPlanVersion.jsx); what it depends on, and what is not found as expected, is a section of its
// details (CheckPlanDepend.jsx). Running it makes an execution at once and shows it (with changes not
// saved, it asks first whether to save them). The list of plans shows them as documents, as icons or as
// a list (ItemGallery, uiState check-plan-list.mode).
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Tooltip from '@mui/material/Tooltip';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Radio from '@mui/material/Radio';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EastOutlined from '@mui/icons-material/EastOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import Inventory2Outlined from '@mui/icons-material/Inventory2Outlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import CreateNewFolderOutlined from '@mui/icons-material/CreateNewFolderOutlined';
import LibraryAddOutlined from '@mui/icons-material/LibraryAddOutlined';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { ResourceImportButton, resourceExportOpen, resourceListExportOpen } from '../file/FileAction.jsx';
import { checkInputPackPick } from './CheckInputImport.jsx';
import { CheckHandOnMenu } from './CheckRunFolder.jsx';
import { CheckPlanDocument } from './CheckPlanDocument.jsx';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { FOLD_NONE } from '@wwf971/react-comp-misc/mui/document-fold-data.js';
import { ActionButton, ActionMenu, DataTable, Empty, KeyValue, NameCell, Page, ResourceIcon, ResourceLink, SearchField, Section, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { CardColumns } from '@wwf971/react-comp-misc/mui/CardColumns.jsx';
import { ItemGallery, viewModeListOf } from '@wwf971/react-comp-misc/mui/ItemGallery.jsx';
import { PageModeSwitch, pageModeListOf } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { CompareChip } from './CheckPlanDocument.jsx';
import { DependSection } from './CheckPlanDepend.jsx';
import { PlanVersionBar, planRun } from './CheckPlanVersion.jsx';
import { DiagramScenes } from '../diagram/DiagramHost.jsx';
import { checkPlanProviderBuild, checkPlanSceneSignatureOf, checkPlanShownOf } from '../graph/check-plan-scenes.js';
import { ScopeViewChip, useScopeSelect } from '../scope/ScopeViewChip.jsx';
import { SCOPE_VIEW_ENTRY, scopeViewRead, scopeViewWrite } from '../scope/scope-view.js';
import { uiState } from '../ui-state.js';
import { store } from '../store.js';
import { language, t } from '../i18n.js';
import { checkExecNew, checkPlanNew } from './check-act.js';
import { ScopeSection } from '../scope/ScopeSection.jsx';
import { concernCountText, concernScopeText } from '../scope/scope-data.js';
import { columnCardOf, ruleCardOf } from './CheckRuleCard.jsx';
import { actionParamListOf, actionShownSetOf, paramTableCountText, sideOf, sideText, paramShown } from './check-data.js';
import { PlanTableSection } from './CheckPlanTable.jsx';
import { ACTION_KIND_LABEL, COMPARE_LIST, RULE_FROM_LABEL, actionBlockedText, actionListFind, filterShownOf, identifyText, planRunWhy, sourceRowsShownOf, versionText } from './check-data.js';

const filterShown = (filter, text) => filterShownOf(filter, text, t);

// a way of comparing in a small outlined chip (CheckPlanDocument.jsx), for whoever took it from here
export { CompareChip };

// how many columns are compared each way: chips side by side, wrapping as the cell is narrow (a gap,
// not a margin, so a line that wraps starts where the first did), never wider than the cell
function CompareCount({ count }) {
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5, minWidth: 0 }}>
      {COMPARE_LIST.filter((compare) => count?.[compare]).map((compare) => <CompareChip key={compare} compare={compare} count={count[compare]} />)}
    </Box>
  );
}

// a resource a parameter stands for: its link where the graph knows it, else its name (a migration
// plan in an executable holding the check tool alone)
export const ParamResource = observer(function ParamResource({ path, kind, name }) {
  if (store.graph.get(path)) return <ResourceLink path={path} />;
  return <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}><ResourceIcon kind={kind} size={20} /><Typography component="span" noWrap sx={{ fontSize: 'inherit' }}>{name}</Typography></Box>;
});

// the databases of a plan, the one read from and the one looked into: links in a list, names on an icon
const ParamSummary = ({ plan, isPlain = false }) => (
  <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.25 }}>
    {(plan.paramList ?? []).filter((one) => one.type === 'database').map((one, index) => (
      <Box key={one.id} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
        {index > 0 && <EastOutlined sx={{ fontSize: 15, color: 'text.secondary' }} />}
        {!one.database ? <Typography component="span" variant="inherit" color="text.disabled">{t('{param}: nothing', { param: one.id })}</Typography>
          : isPlain ? <Typography component="span" variant="inherit">{store.graph.get(`/database/${one.database}`)?.label ?? one.database}</Typography> : <ResourceLink path={`/database/${one.database}`} />}
      </Box>
    ))}
  </Stack>
);

// the version of a plan in a list: Version 2 of 3, and whether it has changes not saved
const PlanVersionCell = ({ plan }) => (
  <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
    <span>{versionText(plan.version, t)}</span>
    {plan.version?.isDirty && <StatusChip status="warning" label="changes not saved" />}
  </Stack>
);

// the two ways the plans are shown (uiState check-plan-list.mode)
const CHECK_PLAN_LIST_MODE_LIST = viewModeListOf('Each plan as a document', 'One plan a row, in columns');

export const CheckPlanList = observer(function CheckPlanList() {
  const mode = uiState.get('check-plan-list.mode');
  const planList = store.listShown(store.checkPlanList);
  return (
    <Page kind="check-plan" title={t('Migration check plans')}
      lead={t('A series of check actions on the databases a plan is given: for a pair of tables, which rows of the source are looked for, how each finds its row in the target, how each column is judged the same. Apart from a migration: a plan may take its rules from a migration plan, or say them itself.')}
      action={<>
        <PageModeSwitch value={mode} onChange={(next) => uiState.set('check-plan-list.mode', next)} label="How the migration check plans are shown" modeList={CHECK_PLAN_LIST_MODE_LIST} />
        {/* an empty plan at once; what a plan may be made of, each said in its entry */}
        <ActionMenu label="Every way to make a plan" primary={{ label: 'New migration check plan', icon: <AddOutlined />, busyKey: 'check-plan-create', onClick: () => checkPlanNew() }} variant="contained" itemList={[
          { id: 'compose', label: 'From existing plans…', icon: <LibraryAddOutlined fontSize="small" />, detail: t('Actions picked from any of the plans here, in an order of your own'),
            disabled: !planList.length, disabledWhy: t('There is no migration check plan to take actions from yet.') },
          { id: 'migration', label: 'From a migration plan…', icon: <PlaylistAddOutlined fontSize="small" />, detail: t('An action per table map, checking what the migration writes'),
            disabled: !store.planList.length, disabledWhy: t('There is no migration plan yet: make one in the migration tool, or start a plan with New migration check plan.') },
          { id: 'input', label: 'From an input pack…', icon: <Inventory2Outlined fontSize="small" />, detail: t('What other people wrote with Migration check input') },
        ]} onChoose={(item) => (item.id === 'input' ? checkInputPackPick('') : store.dialogOpen(item.id === 'compose' ? 'check-plan-compose' : 'check-plan-from-mig-plan'))} />
        <ResourceImportButton />
        <CheckHandOnMenu packWhy={planList.length ? '' : t('There is none to export yet.')} folderWhy={planList.length ? '' : t('There is none to export yet.')} packLabel="As a pack or YAML files…"
          onPack={() => resourceListExportOpen(planList.map((one) => ({ kind: 'check-plan', key: one.id, name: one.name, path: `/check/plan/${one.id}` })))} onFolder={() => store.dialogOpen('check-run-folder')} />
      </>}>
      <Section>
        {/* in the order a person gives them, those of each data folder among themselves (doc/dmt_core.md#the-order-of-a-list) */}
        <ItemGallery mode={mode} look="document" itemList={planList} itemKey={(row) => row.id} onOpen={(row) => store.go(`/check/plan/${row.id}`)}
          onReorder={(next, { item, to }) => store.orderMove('check/plan/move', { next, to, row: item, listKey: 'checkPlanList', ...store.orderInFolderOf(item) })} reorderDisabledWhy={store.orderWhy} tableId="check-plan"
          empty="No migration check plan yet: make one, then give it the databases to check."
          tileOf={(row) => ({
            title: row.name, isExample: row.isExample, mark: <ResourceIcon kind="check-plan" size={26} />,
            badge: row.problem ? <StatusChip status="error" label="cannot be read" /> : row.version?.isDirty ? <StatusChip status="warning" label="changes not saved" /> : null,
            lineList: [<ParamSummary key="db" plan={row} isPlain />,
              t('{count} actions, {maps} option set mappings', { count: row.actionCount ?? 0, maps: row.choiceMapCount ?? 0 }),
              row.localCount?.table ? t('{count} tables local', { count: row.localCount.table }) : ''],
            foot: [versionText(row.version, t), row.version?.time ? t('saved {time}', { time: timeShort(row.version.time) }) : ''].filter(Boolean).join(' · '),
          })}
          columnList={[
            { key: 'name', title: 'Migration check plan', isNoWrap: true, render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'database', title: 'Databases', render: (row) => <ParamSummary plan={row} /> },
            { key: 'actionCount', title: 'Check actions', isNum: true, render: (row) => (row.actionDisabledCount ? t('{count} ({disabled} switched off)', { count: row.actionCount, disabled: row.actionDisabledCount }) : row.actionCount) },
            { key: 'choiceMapCount', title: 'Option set mappings', isNum: true },
            { key: 'version', title: 'Version', isNoWrap: true, render: (row) => <PlanVersionCell plan={row} /> },
            { key: 'timeSaved', title: 'Saved', isNoWrap: true, render: (row) => timeShort(row.version?.time) },
            { key: 'timeCreated', title: 'Made', isNoWrap: true, render: (row) => timeShort(row.timeCreated) },
          ]} />
      </Section>
    </Page>
  );
});

// what is of concern of a database parameter, of one kind: how many of what was read, and the scope
// saying so as it is written (Members:{Masters,Ledgers}), opening it
const ConcernLine = observer(function ConcernLine({ concern, type }) {
  const scope = type === 'table' ? concern?.tableScope : concern?.choiceScope;
  return (
    <Box sx={{ minWidth: 0 }}>
      <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>{concernCountText(concern, type, t)}</Box>
      {scope && (
        <Typography component="div" variant="caption" color={scope.isMissing ? 'error' : 'text.secondary'} noWrap
          onClick={scope.path ? () => store.go(scope.path) : undefined} sx={scope.path ? { cursor: 'pointer', '&:hover': { color: 'text.primary', textDecoration: 'underline' } } : undefined}>
          {concernScopeText(scope, t)}
        </Typography>
      )}
    </Box>
  );
});

// one parameter of a plan: what it stands for, and for a database what it is reached through, what
// its active reading holds and what of it is of concern
const ParamCard = observer(function ParamCard({ plan, param, reload }) {
  const isDatabase = param.type === 'database';
  return (
    <Card><CardContent>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 0.75, minHeight: 32 }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 0 }}>
          <Chip size="small" label={paramShown(param.id, t)} sx={{ height: 20, fontWeight: 600 }} />
          <Typography variant="subtitle2" noWrap>{t(isDatabase ? 'Database' : 'Migration plan')}</Typography>
        </Stack>
        <Stack direction="row" spacing={0.5}>
          <ActionButton disabled={param.binding !== 'bound'} disabledWhy={t('It is bound to nothing that is there: there is nothing to copy.')}
            onClick={() => store.dialogOpen('check-plan-localize', { id: plan.id, param: param.id, reload })}>Localize…</ActionButton>
          <ActionButton onClick={() => store.dialogOpen('check-plan-param', { id: plan.id, param })}>Change…</ActionButton>
        </Stack>
      </Stack>
      {isDatabase ? (
        <KeyValue item={[
          ['Database', param.binding === 'none' ? <Typography key="none" variant="body2" color="warning.main">{t('bound to nothing')}</Typography>
            : param.isMissing ? <Typography key="gone" variant="body2" color="warning.main">{t('{name}: gone', { name: param.name })}</Typography>
              : <ParamResource path={`/database/${param.database}`} kind="database" name={param.name} />],
          ['Reached through', param.throughPath ? <Box sx={{ minWidth: 0 }}><ResourceLink path={param.throughPath} />{param.isConnectionDefault && <Typography component="div" variant="caption" color="text.secondary">{t('its first connection')}</Typography>}</Box> : ''],
          // its workers when it runs: how many batches may read it at once (doc/chk_impl.md#workers)
          ['Workers', param.worker ? t('{count} ({each} at once on each connection, {connections} in all)', { count: param.worker.count, connections: param.worker.connectionCount, each: param.worker.perConnection }) : ''],
          ['Active reading', param.reading?.time ? t('read {time}: {tables} tables, {choices} option sets', { time: timeShort(param.reading.time), tables: param.reading.readTableCount ?? 0, choices: param.reading.readChoiceCount ?? 0 }) : t('nothing read yet')],
          // the tables of the plan assumed to be in it: copied once, following nothing (doc/chk_impl.md#the-tables-of-a-plan)
          ['Tables of the plan', t('{tables} tables, {choices} option sets assumed to be in it', { tables: param.planTable?.tableCount ?? 0, choices: param.planTable?.choiceCount ?? 0 })],
          // what is of concern of it: everything read, or what its scopes keep (doc/chk_impl.md#of-concern)
          ['Tables of concern', <ConcernLine key="table" concern={param.concern} type="table" />],
          ['Option sets of concern', <ConcernLine key="choice" concern={param.concern} type="choice" />],
        ]} />
      ) : (
        <KeyValue item={[
          ['Migration plan', param.binding === 'none' ? t('bound to nothing') : param.isMissing ? t('{name}: gone', { name: param.name }) : <ParamResource path={`/mig-plan/${param.plan}`} kind="mig-plan" name={param.name} />],
          ['Offers', param.isMissing ? '' : t('{tables} table maps, {choices} option set mappings', { tables: param.tableMapCount ?? 0, choices: param.choiceMapCount ?? 0 })],
        ]} />
      )}
    </CardContent></Card>
  );
});

const LEVEL_COLOR = { error: 'error', warning: 'warning', note: 'default' };

// where the rules of an action come from, in a few words
// where the rules of an action come from, short: the migration plan it takes them from, its mark and
// its name on one line (the table map named only when it is of another table than the source), or
// written in the action; the whole sentence is its tooltip
function RuleFrom({ plan, action }) {
  const said = action.column ?? {};
  if (action.kind === 'row-count') return null;
  if (said.from !== 'table-map') return <Typography variant="body2" color="text.secondary" sx={{ fontSize: 12.5 }}>{t(RULE_FROM_LABEL.inline)}</Typography>;
  const migPlan = plan.paramList.find((one) => one.id === said.param);
  return (
    <Tooltip title={ruleFromText(plan, action)} disableInteractive>
      <Box sx={{ minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, minWidth: 0 }}>
          <ResourceIcon kind="mig-plan" size={16} />
          <Typography noWrap sx={{ fontSize: 12.5, minWidth: 0 }}>{migPlan?.name ?? said.param}</Typography>
        </Box>
        {said.table && said.table !== action.source?.table && (
          <Typography variant="caption" color="text.secondary" component="div" noWrap>{t('its table map of {table}', { table: said.table })}</Typography>
        )}
      </Box>
    </Tooltip>
  );
}

function ruleFromText(plan, action) {
  const said = action.column ?? {};
  if (action.kind === 'row-count') return '';
  if (said.from !== 'table-map') return t(RULE_FROM_LABEL.inline);
  const migPlan = plan.paramList.find((one) => one.id === said.param);
  return t('the table map {table} of {plan}', { table: said.map ?? said.table, plan: migPlan?.name ?? said.param });
}

// The tables of one database parameter narrowed by a scope (doc/dmt_core_scope.md#narrowing-a-view): a
// chip in the bar of a viewport, offering the scopes of the parameter's database and the plan's own,
// remembered per view (scope.viewChosen, view: {viewKey}:{param}); what the scope keeps of the
// database is given back (onSelected), the drawing narrowed by the page
// countText: how many of what the view draws the scope keeps (not said: of the tables the actions name)
export const ParamScopeChip = observer(function ParamScopeChip({ viewKey, param, actionList, holderList, onSelected, countTextOf = null }) {
  const view = `${viewKey}:${param.id}`;
  const ref = scopeViewRead(uiState.get(SCOPE_VIEW_ENTRY), view);
  const { selected, isLoading } = useScopeSelect(ref, param.database);
  // while the scope chosen is read, the drawing stays as it was; once read, what it keeps narrows it
  const key = ref ? JSON.stringify([ref, selected ? selected.logicalList?.length ?? -1 : 'reading', selected?.error ?? '']) : '';
  useEffect(() => { if (!ref || selected) onSelected(param.id, ref ? selected : null); }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <ScopeViewChip type="table" label={t('Tables of {param}', { param: paramShown(param.id, t) })} holderList={holderList} value={ref} isLoading={isLoading} selected={selected}
      countText={countTextOf ? countTextOf(selected) : paramTableCountText(actionList, param.id, selected)} onChange={(next) => uiState.set(SCOPE_VIEW_ENTRY, scopeViewWrite(uiState.get(SCOPE_VIEW_ENTRY), view, next))} />
  );
});

// the scopes a parameter's tables may be narrowed by: those of its database, and the plan's own
export function paramScopeHolderList(param, plan, scopeListByHolder) {
  return [
    { holder: param.database, label: param.name || param.database, scopeList: scopeListByHolder[param.database] ?? [], path: `/database/${param.database}` },
    ...(plan?.id ? [{ holder: plan.id, label: plan.name || plan.id, scopeList: scopeListByHolder[plan.id] ?? [], path: `/check/plan/${plan.id}` }] : []),
  ];
}

// the scopes of the holders given, read once each (scope/list), again when the app reads everything again
export function useScopeListByHolder(holderIdList) {
  const [byHolder, setByHolder] = useState({});
  const key = JSON.stringify([...new Set(holderIdList.filter(Boolean))].sort());
  useEffect(() => {
    let isLive = true;
    Promise.all(JSON.parse(key).map((holder) => store.call('scope/list', { holder }).then((out) => [holder, out.scopeList ?? []]).catch(() => [holder, []])))
      .then((list) => { if (isLive) setByHolder(Object.fromEntries(list)); });
    return () => { isLive = false; };
  }, [key, store.refreshCount]);
  return byHolder;
}

// while a move of an action is kept, no other is begun
const ACTION_ORDER_KEY = 'check-plan-action-order';

// the modes of the page of a check plan (PageModeSwitch, uiState check-plan.mode)
const CHECK_PLAN_MODE_LIST = [...pageModeListOf('The plan on one canvas: its parameters, its actions, its mappings, changed where they are drawn',
  'Its sections: parameters, what it depends on, actions, scopes, option set mappings, problems'),
  { value: 'document', label: 'Document', icon: ArticleOutlined, tip: 'The plan to be read: which table is checked against which, its actions one after another, its mappings' }];

export const CheckPlanDetail = observer(function CheckPlanDetail({ id }) {
  const [data, setData] = useState(null);
  // the plan as read last, for what the scenes do (Run asks about changes not saved)
  const dataRef = useRef(null);
  dataRef.current = data && !data.error ? data : null;
  const path = `/check/plan/${id}`;
  // the mode the page is shown in, the same for every plan (uiState check-plan.mode)
  const mode = uiState.get('check-plan.mode');
  const modeSet = useCallback((next) => uiState.set('check-plan.mode', next), []);
  const load = useCallback(() => store.call('check/plan/get', { id }).then(setData).catch((error) => setData({ error: error.message })), [id]);
  useEffect(() => { setData(null); }, [id]);
  // read again when the app is (store.refreshCount), but for a refresh this page asked for itself
  // after reading the plan (reload, below): that one would only read the same plan twice
  const refreshOwn = useRef(0);
  useEffect(() => {
    if (refreshOwn.current > 0) { refreshOwn.current -= 1; return; }
    load();
  }, [load, store.refreshCount]);
  // the viewport of the scenes, and the scene to go to once the plan is read again (a command that made it)
  const [switchStore, setSwitchStore] = useState(null);
  const pathWanted = useRef('');
  // what the list of its actions is searched by, and the action chosen in it (removed from the list)
  const [actionText, setActionText] = useState('');
  const [actionChosenId, setActionChosenId] = useState('');
  useEffect(() => { setActionText(''); setActionChosenId(''); }, [id]);
  // which parts of the document are folded: as left while the page is open, whichever mode is shown between
  const [fold, setFold] = useState(FOLD_NONE);
  useEffect(() => { setFold(FOLD_NONE); }, [id]);
  // what the commands of the scenes do: the store stays here
  const act = useMemo(() => ({
    dialogOpen: (dialog, param) => store.dialogOpen(dialog, param),
    call: (name, param) => store.call(name, param),
    run: (key, work, message) => store.run(key, work, message),
    go: (to) => store.go(to),
    // the plan read again at once, alone: the scenes are drawn anew as soon as it answers. What else
    // shows the plan (the side panel, the lists of the app) is read after it, without being waited for
    reload: async () => {
      await load();
      refreshOwn.current += 1;
      store.refresh().catch(() => { refreshOwn.current = Math.max(0, refreshOwn.current - 1); });
    },
    sceneGo: async (to) => { pathWanted.current = to; await act.reload(); },
    // Run: with changes not saved, it asks first whether to save them (CheckPlanVersion.jsx)
    execNew: () => (dataRef.current ? planRun(dataRef.current, load) : checkExecNew(id)),
    // the card of a line of an action edited in its scene: how its column is compared
    ruleCard: ruleCardOf,
    // the card of a card of the scene of a column, in its edit: the fields of what it stands for
    columnCard: columnCardOf,
    // what a parameter may name: of the data folder of the plan (an example relates only to its instance)
    listOf: (kind) => store.listShown(store.listOfFolder(kind === 'database' ? store.databaseList : store.planList, store.folderOf(store.checkPlanList.find((one) => one.id === id))))
      .map((one) => ({ id: one.id, name: one.name, isExample: one.isExample })),
    // what a database is reached through when the plan runs: a pool of it, or a connection of it
    throughListOf: (database) => [
      ...store.poolList.filter((one) => one.database === database).map((one) => ({ id: `pool:${one.id}`, label: t('the pool {name} ({count} workers)', { name: one.name, count: one.workerCount }) })),
      ...store.connectionList.filter((one) => (one.databaseList || []).includes(database)).map((one) => ({ id: `connection:${one.id}`, label: t('the connection {name}', { name: one.name }) })),
    ],
  }), [id, load]);
  // the tables of each database parameter narrowed by a scope, in the scenes (doc/dmt_core_scope.md#narrowing-a-view)
  const [selectedByParam, setSelectedByParam] = useState({});
  useEffect(() => { setSelectedByParam({}); }, [id]);
  const onSelected = useCallback((param, selected) => setSelectedByParam((old) => (old[param] === selected ? old : { ...old, [param]: selected })), []);
  const scopeParamList = useMemo(() => (data && !data.error ? actionParamListOf(data.paramList, data.actionList) : []), [data]);
  const scopeListByHolder = useScopeListByHolder([id, ...scopeParamList.map((one) => one.database)]);
  const actionShownSet = useMemo(() => (data && !data.error ? actionShownSetOf(data.actionList, Object.fromEntries(scopeParamList.map((one) => [one.id, selectedByParam[one.id] ?? null]))) : null), [data, scopeParamList, selectedByParam]);
  const shown = useMemo(() => (data && !data.error ? checkPlanShownOf(data, actionShownSet) : null), [data, actionShownSet]);
  // the chips stand in the bar of the viewport, in its window too
  const barTrailing = useCallback(() => (
    <Stack direction="row" spacing={0.75} sx={{ mr: 0.5 }}>
      {scopeParamList.map((param) => <ParamScopeChip key={param.id} viewKey={`check-plan:${id}`} param={param} actionList={data?.actionList ?? []} holderList={paramScopeHolderList(param, data, scopeListByHolder)} onSelected={onSelected} />)}
    </Stack>
  ), [scopeParamList, id, data, scopeListByHolder, onSelected]);
  const provider = useMemo(() => {
    if (!data || data.error) return null;
    // what the scenes say by name or state is in it too: the plan, a parameter, an action, a mapping or an
    // execution renamed (resource/rename writes no version) is drawn anew
    const signature = checkPlanSceneSignatureOf(data, language.code);
    return checkPlanProviderBuild(data, { word: t, act, shown, signature: `${signature}:${shown ? [...shown.actionIdSet].sort().join(',') : '*'}` });
  }, [data, id, act, shown]);
  useEffect(() => {
    if (!switchStore || !provider || !pathWanted.current) return;
    const to = pathWanted.current;
    pathWanted.current = '';
    // the viewport takes the new provider in an effect of its own: the scene asked for is gone to after it
    requestAnimationFrame(() => { void switchStore.pathSet(to); });
  }, [switchStore, provider]);
  if (!data) return <Page kind="check-plan" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} isWide isFill={mode === 'overview'} />;
  if (data.error) return <Page kind="check-plan" title={id} lead={data.error} />;
  const problemCount = { error: 0, warning: 0, note: 0 };
  for (const one of data.problemList ?? []) problemCount[one.level] += 1;
  // the problems of the plan itself: what is not found as expected is said with what it depends on
  const problemOwnList = (data.problemList ?? []).filter((one) => !one.abnormal);
  const paramDatabaseCount = data.paramList.filter((one) => one.type === 'database').length;
  // what keeps the buttons needing a database from being used
  const noDatabaseWhy = t('Give the plan a database first: Parameters › Add a parameter…');
  const actionOpen = (row) => store.dialogOpen('check-plan-action', { id, action: row.id });
  // the actions found by the words typed: a name, a table of either side
  const actionShownList = actionListFind(data.actionList, actionText, t);
  // the action chosen, while it is there and shown
  const actionChosen = actionShownList.find((one) => one.id === actionChosenId) ?? null;
  const actionNameOf = (row) => row.resolved?.name || row.name || `${sideText(row, 'source')} → ${sideText(row, 'target')}`;
  // an action put in another place among the others: shown there at once, kept by the plan (a change not saved yet, as any)
  const actionReorder = (next) => store.run(ACTION_ORDER_KEY, async () => {
    setData((before) => ({ ...before, actionList: next }));
    try {
      await store.call('check/plan/update', { id, actionIdList: next.map((one) => one.id) });
    } finally {
      await act.reload();
    }
  });
  const orderWhy = actionText.trim() ? t('Clear the search first: an action is put in its place among all of them.') : store.busy[ACTION_ORDER_KEY] ? t('The last move is being kept: a moment.') : '';
  const actionRemove = () => store.dialogOpen('check-plan-action-remove', { id, action: actionChosen.id, name: actionNameOf(actionChosen) });
  const pageProp = {
    kind: 'check-plan', path, title: data.name, isExample: data.isExample, isWide: true,
    // the plan as a document: the version read, whether it has changes not saved, what saves them
    sub: <PlanVersionBar plan={data} reload={load} />,
    badge: problemCount.error ? <StatusChip status="error" label={t('{count} errors', { count: problemCount.error })} />
      : !data.actionList.length ? <StatusChip status="pending" label={t('no action yet')} />
        : problemCount.warning ? <StatusChip status="warning" label={t('{count} warnings', { count: problemCount.warning })} /> : <StatusChip status="done" label={t('ready to run')} />,
    lead: data.description || t('What is checked between the databases it is given, action by action. Nothing is read from a database until it runs.'),
    action: <>
        <PageModeSwitch value={mode} onChange={modeSet} label="How the migration check plan is shown" modeList={CHECK_PLAN_MODE_LIST} />
        <ActionButton icon={<PlaylistAddOutlined />} disabled={paramDatabaseCount === 0} disabledWhy={noDatabaseWhy} onClick={() => store.dialogOpen('check-plan-action-add', { id })}>Add actions…</ActionButton>
        <ActionButton icon={<PlayArrowOutlined />} variant="contained" busyKey="check-exec-create" disabled={!data.isRunnable} disabledWhy={planRunWhy(data, t)}
          onClick={() => planRun(data, load)}>Run</ActionButton>
        <CheckHandOnMenu onPack={() => resourceExportOpen({ kind: 'check-plan', key: id, name: data.name, path })} onFolder={() => store.dialogOpen('check-run-folder', { plan: id, name: data.name })}
          folderWhy={data.actionList.length ? '' : t('The plan has no action yet.')} />
        <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'option', label: 'Options…', icon: <TuneOutlined fontSize="small" /> },
          { id: 'folder', label: 'Prepare a folder for the execution tool…', icon: <CreateNewFolderOutlined fontSize="small" />, detail: t('What goes into it is shown before anything is written'), isDividerBefore: true, disabled: !data.actionList.length, disabledWhy: t('The plan has no action yet.') },
          { id: 'compose', label: 'New plan from this one…', icon: <LibraryAddOutlined fontSize="small" />, isDividerBefore: true, disabled: !data.actionList.length, disabledWhy: t('The plan has no action yet.') },
          { id: 'input-pack', label: 'Add actions from an input pack…', icon: <Inventory2Outlined fontSize="small" />, detail: t('Actions other people wrote with Migration check input') }, { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" />, isDividerBefore: true }]}
          onChoose={(item) => (item.id === 'input-pack' ? checkInputPackPick(id)
            : item.id === 'compose' ? store.dialogOpen('check-plan-compose', { planList: [id] })
            : item.id === 'folder' ? store.dialogOpen('check-run-folder', { plan: id, name: data.name })
              : store.dialogOpen(item.id === 'option' ? 'check-plan-option' : 'check-plan-remove', { id, name: data.name }))} />
      </>,
  };
  // the overview: the plan as scenes, as large as the page leaves them; changed where it is drawn
  if (mode === 'overview') {
    return (
      <Page {...pageProp} isFill>
        {provider && (
          <Box sx={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
            <DiagramScenes provider={provider} onStore={setSwitchStore} title={data.name} barTrailing={scopeParamList.length ? barTrailing : undefined} />
          </Box>
        )}
      </Page>
    );
  }
  // the plan to be read: nothing on it is changed; what changes it is the other two modes. Its description is the document's
  if (mode === 'document') {
    return (
      <Page {...pageProp} lead={undefined}>
        <Box sx={{ mt: 2, bgcolor: 'action.hover', borderRadius: 1, py: 2 }}><CheckPlanDocument plan={data} fold={fold} onFoldChange={setFold} /></Box>
      </Page>
    );
  }
  // the details: its sections, its actions first (the user, 2026-12-16), then what they stand on; the scenes are the overview's
  return (
    <Page {...pageProp}>
      <Section title={t('Check actions')} lead={t('One per pair of tables: which rows of the source are checked, how each finds its row in the target, how each column is judged the same. They run in this order: drag one by its handle, or move it with its arrows. A row opens it; its round mark chooses it, to be removed from here.')}
        action={<ActionButton icon={<PlaylistAddOutlined />} disabled={paramDatabaseCount === 0} disabledWhy={noDatabaseWhy} onClick={() => store.dialogOpen('check-plan-action-add', { id })}>Add actions…</ActionButton>}>
        {/* found by a name or a table of either side: the order they run in is kept */}
        {data.actionList.length > 0 && (
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1 }}>
            <SearchField value={actionText} onChange={setActionText} placeholder={t('Find an action: a name, a table')} sx={{ width: 340, flex: 'none' }} />
            <Typography variant="caption" color="text.secondary" noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>{t('{count} of {total}', { count: actionShownList.length, total: data.actionList.length })}</Typography>
            <Box sx={{ flex: 1 }} />
            <ActionButton icon={<DeleteOutline />} disabled={!actionChosen} onClick={actionRemove} disabledWhy={t('Choose an action by its round mark first')}
              title={actionChosen ? t('Remove {name} from the plan…', { name: actionNameOf(actionChosen) }) : undefined}>Remove…</ActionButton>
          </Stack>
        )}
        <Box sx={{ maxHeight: 520, overflowY: 'auto' }}>
          <ReorderTable tableId="check-plan-action" rowList={actionShownList} rowKey={(row) => row.id} onRowClick={actionOpen} chosenKey={actionChosen?.id ?? ''} onReorder={actionReorder} labelOf={actionNameOf} disabledWhy={orderWhy}
            empty={paramDatabaseCount === 0 ? 'No action yet: add the database parameters first.' : data.actionList.length === 0 ? 'No action yet.' : 'No action by these words.'}
            columnList={[
              // chosen by its mark, opened by the rest of its row
              { key: 'choose', title: '', isNoWrap: true, render: (row) => (
                <Radio size="small" checked={actionChosen?.id === row.id} onClick={(event) => { event.stopPropagation(); setActionChosenId(actionChosen?.id === row.id ? '' : row.id); }}
                  slotProps={{ input: { 'aria-label': t('Choose {name}', { name: actionNameOf(row) }) } }} sx={{ p: 0.25, my: -0.5 }} />) },
              { key: 'table', title: 'Source table → target table', render: (row) => (
                <TwoLine main={`${sideText(row, 'source')} → ${sideText(row, 'target')}`}
                  sub={`${paramShown(sideOf(row, 'source').param, t)}.${sideOf(row, 'source').table} → ${paramShown(sideOf(row, 'target').param, t)}.${sideOf(row, 'target').table}`} />) },
              { key: 'kind', title: 'Check', isNoWrap: true, render: (row) => (
                <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
                  <span>{t(ACTION_KIND_LABEL[row.kind] ?? row.kind)}</span>
                  {row.isDisabled && <Chip size="small" variant="outlined" label={t('switched off')} sx={{ height: 19, fontSize: 11.5 }} />}
                  {!row.isDisabled && row.isLeftOut && <Tooltip title={actionBlockedText(data, row, t)}><span><StatusChip status="warning" label="cannot run" /></span></Tooltip>}
                </Stack>) },
              { key: 'identify', title: 'Rows found by', render: (row) => (row.kind === 'row-count' ? '' : <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.resolved ? identifyText(row.resolved.identify, t) : ''}</Typography>) },
              { key: 'filter', title: 'Rows of the source checked', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{sourceRowsShownOf(row.resolved?.rowSet ?? row.rowSet, row.resolved?.filter ?? row.filter, row.resolved?.filterText, t)}</Typography> },
              { key: 'targetFilter', title: 'Rows of the target checked', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{filterShown(row.resolved?.targetFilter ?? row.targetFilter, row.resolved?.targetFilterText)}</Typography> },
              // as wide as three chips in a line when the table lays itself out; in widths a reader gave, they wrap
              { key: 'column', title: 'Columns', widthSample: 'The same value 00 · Lookup 00 · Option set 00', render: (row) => <CompareCount count={row.resolved?.compareCount} /> },
              { key: 'from', title: 'Rules from', render: (row) => <RuleFrom plan={data} action={row} /> },
              { key: 'problem', title: 'Problems', isNoWrap: true, render: (row) => {
                const error = row.problemList.filter((one) => one.level === 'error').length;
                const warning = row.problemList.filter((one) => one.level === 'warning').length;
                return error || warning ? <Stack direction="row" spacing={0.5}>{error > 0 && <StatusChip status="error" label={String(error)} />}{warning > 0 && <StatusChip status="warning" label={String(warning)} />}</Stack> : '';
              } },
            ]} />
        </Box>
      </Section>
      <Section title={t('Parameters')}
        lead={t('What the plan is given: the database instances its actions name tables of, each with the connection it is reached through when the plan runs; and, when wanted, migration plans whose table maps and option set mappings the actions take their rules from. A table and an option set are those of concern of their database: its active reading, narrowed by the scopes the parameter names.')}
        action={<ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('check-plan-param', { id })}>Add a parameter…</ActionButton>}>
        {data.paramList.length === 0 ? <Empty>{t('No parameter yet: give the plan the database to read from and the database to look into (the same one may be both).')}</Empty> : (
          <CardColumns minWidth={340}>
            {data.paramList.map((param) => <ParamCard key={param.id} plan={data} param={param} reload={load} />)}
          </CardColumns>
        )}
      </Section>
      <PlanTableSection plan={data} />
      <DependSection plan={data} reload={load} />
      <ScopeSection holder={id} title="Scopes of the plan"
        lead={t('Sets of tables and of option sets kept with the plan: a database parameter takes its tables or option sets of concern from one of these, or from a scope of its database (Parameters › Change…). The same scope may serve both sides: each side keeps what it finds of it.')} />
      <Section title={t('Option set mappings')} lead={t('Option set mappings of the plan itself: an option set of one database parameter written as one of another, value to value. A column of an option set is compared through one of these, through a mapping of a migration plan given to the plan, or through a mapping of its own.')}
        action={<ActionButton icon={<AddOutlined />} disabled={paramDatabaseCount === 0} disabledWhy={noDatabaseWhy} onClick={() => store.dialogOpen('check-plan-choice', { id })}>New option set mapping</ActionButton>}>
        <DataTable rowList={data.choiceMapList ?? []} rowKey={(row) => row.key} onRowClick={(row) => store.dialogOpen('check-plan-choice', { id, mapKey: row.key })} empty="No option set mapping of its own."
          columnList={[
            { key: 'name', title: 'Map', isNoWrap: true },
            { key: 'pair', title: 'Source → target', render: (row) => `${row.source?.param} · ${row.source?.choice} → ${row.target?.param} · ${row.target?.choice}` },
            { key: 'option', title: 'Options paired', isNum: true, render: (row) => t('{mapped} of {count} paired', { mapped: (row.optionList ?? []).filter((one) => one.target !== null && one.target !== undefined).length, count: (row.optionList ?? []).length }) },
          ]} />
      </Section>
      <Section title={t('Problems')} lead={t('What the plan says wrongly, and what may not fit. An error keeps the plan from running; what is not found as expected is said under What it depends on.')}>
        {problemOwnList.length === 0 ? <Empty>{t('No problem.')}</Empty> : (
          <Box sx={{ maxHeight: 320, overflowY: 'auto' }}>
            <DataTable rowList={problemOwnList}
              columnList={[
                { key: 'level', title: 'Level', isNoWrap: true, render: (row) => <Chip size="small" color={LEVEL_COLOR[row.level]} label={t(row.level)} sx={{ height: 20 }} /> },
                { key: 'where', title: 'Where', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.where}</Typography> },
                { key: 'message', title: 'What', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.message}</Typography> },
              ]} />
          </Box>
        )}
      </Section>
    </Page>
  );
});
