// Check plans (doc/chk_impl_ui.md#the-page-of-a-plan): a series of check actions on the databases a
// plan is given. The page of one says what it is given (its parameters: databases with what each is
// reached through and its active reading, migration schemas), lists its actions, then draws the plan
// as scenes (graph/check-plan-scenes.js: the plan as a block board, an action as its tables and
// column rules, an option set mapping), where what the forms do is done too: an action and a mapping
// are edited where they are drawn (a click on a cell, a row, a line, the label of the settings, the
// title), and what makes, orders or removes something is a command (the + of the bar, a right-click).
// Then its own option set mappings, its problems and its executions; every change is a form one
// level down (CheckPlanDialog.jsx). Running it makes an execution at once and shows it.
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
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { ActionButton, ActionMenu, DataTable, Empty, KeyValue, NameCell, Page, ResourceIcon, ResourceLink, SearchField, Section, StatusChip, TwoLine, timeShort } from '../components/index.jsx';
import { CardColumns } from '../components/CardColumns.jsx';
import { DiagramScenes } from '../diagram/DiagramHost.jsx';
import { checkPlanProviderBuild } from '../graph/check-plan-scenes.js';
import { store } from '../store.js';
import { language, t } from '../i18n.js';
import { checkExecNew, checkPlanNew } from './check-act.js';
import { ScopeSection } from '../scope/ScopeSection.jsx';
import { concernCountText, concernScopeText } from '../scope/scope-data.js';
import { ruleCardOf } from './CheckRuleCard.jsx';
import { ACTION_KIND_LABEL, COMPARE_COLOR, COMPARE_LABEL, COMPARE_LIST, RULE_FROM_LABEL, actionListFind, checkExecStateColor, checkExecStateWord, countText, filterShownOf, identifyText } from './check-data.js';

const filterShown = (filter, text) => filterShownOf(filter, text, t);

// a way of comparing in a small outlined chip, with how many columns have it when count is given
export const CompareChip = ({ compare, count }) => (
  <Chip size="small" variant="outlined" color={COMPARE_COLOR[compare ?? 'same']}
    label={count === undefined ? t(COMPARE_LABEL[compare ?? 'same']) : `${t(COMPARE_LABEL[compare ?? 'same'])} ${count}`}
    sx={{ height: 19, maxWidth: '100%', fontSize: 11.5, '& .MuiChip-label': { px: 0.75 }, fontVariantNumeric: 'tabular-nums' }} />
);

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
// schema in an executable holding the check tool alone)
export const ParamResource = observer(function ParamResource({ path, kind, name }) {
  if (store.graph.get(path)) return <ResourceLink path={path} />;
  return <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75 }}><ResourceIcon kind={kind} size={20} /><Typography component="span" noWrap sx={{ fontSize: 'inherit' }}>{name}</Typography></Box>;
});

const ParamSummary = ({ plan }) => (
  <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.25 }}>
    {(plan.paramList ?? []).filter((one) => one.type === 'database').map((one, index) => (
      <Box key={one.id} sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5 }}>
        {index > 0 && <EastOutlined sx={{ fontSize: 15, color: 'text.secondary' }} />}
        <ResourceLink path={`/database/${one.database}`} />
      </Box>
    ))}
  </Stack>
);

export const CheckPlanList = observer(function CheckPlanList() {
  return (
    <Page kind="check-plan" title={t('Check plans')}
      lead={t('A series of check actions on the databases a plan is given: for a pair of tables, which rows of the source are looked for, how each finds its row in the target, how each column is judged the same. Apart from a migration: a plan may take its rules from a migration schema, or say them itself.')}
      action={<>
        <ActionButton icon={<AddOutlined />} variant="contained" busyKey="check-plan-create" onClick={() => checkPlanNew()}>New check plan</ActionButton>
        <ActionButton icon={<PlaylistAddOutlined />} disabled={!store.schemaList.length} onClick={() => store.dialogOpen('check-plan-from-schema')}>From a migration schema…</ActionButton>
      </>}>
      <Section>
        <DataTable tableId="check-plan" rowList={store.listShown(store.checkPlanList)} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/check/plan/${row.id}`)}
          empty="No check plan yet: make one, then give it the databases to check."
          columnList={[
            { key: 'name', title: 'Check plan', isNoWrap: true, render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'database', title: 'Databases', render: (row) => <ParamSummary plan={row} /> },
            { key: 'actionCount', title: 'Actions', isNum: true, render: (row) => (row.actionDisabledCount ? t('{count} ({disabled} switched off)', { count: row.actionCount, disabled: row.actionDisabledCount }) : row.actionCount) },
            { key: 'choiceMapCount', title: 'Option set mappings', isNum: true },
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
const ParamCard = observer(function ParamCard({ plan, param }) {
  const isDatabase = param.type === 'database';
  return (
    <Card><CardContent>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 0.75, minHeight: 32 }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 0 }}>
          <Chip size="small" label={param.id} sx={{ height: 20, fontWeight: 600 }} />
          <Typography variant="subtitle2" noWrap>{t(isDatabase ? 'Database' : 'Migration schema')}</Typography>
        </Stack>
        <ActionButton onClick={() => store.dialogOpen('check-plan-param', { id: plan.id, param })}>Change…</ActionButton>
      </Stack>
      {isDatabase ? (
        <KeyValue item={[
          ['Database', param.isMissing ? param.name : <ParamResource path={`/database/${param.database}`} kind="database" name={param.name} />],
          ['Reached through', param.throughPath ? <Box sx={{ minWidth: 0 }}><ResourceLink path={param.throughPath} />{param.isConnectionDefault && <Typography component="div" variant="caption" color="text.secondary">{t('its first connection')}</Typography>}</Box> : ''],
          ['Active reading', param.reading?.time ? t('read {time}: {tables} tables, {choices} option sets', { time: timeShort(param.reading.time), tables: param.concern?.tableTotal ?? param.reading.tableCount ?? 0, choices: param.concern?.choiceTotal ?? param.reading.choiceCount ?? 0 }) : t('nothing read yet')],
          // what is of concern of it: everything read, or what its scopes keep (doc/chk_impl.md#of-concern)
          ['Tables of concern', <ConcernLine key="table" concern={param.concern} type="table" />],
          ['Option sets of concern', <ConcernLine key="choice" concern={param.concern} type="choice" />],
        ]} />
      ) : (
        <KeyValue item={[
          ['Migration schema', param.isMissing ? param.name : <ParamResource path={`/mig-schema/${param.schema}`} kind="mig-schema" name={param.name} />],
          ['Offers', param.isMissing ? '' : t('{tables} table maps, {choices} option set mappings', { tables: param.tableMapCount ?? 0, choices: param.choiceMapCount ?? 0 })],
        ]} />
      )}
    </CardContent></Card>
  );
});

const LEVEL_COLOR = { error: 'error', warning: 'warning', note: 'default' };

// where the rules of an action come from, in a few words
// where the rules of an action come from, short: the migration schema it takes them from, its mark and
// its name on one line (the table map named only when it is of another table than the source), or
// written in the action; the whole sentence is its tooltip
function RuleFrom({ plan, action }) {
  const said = action.column ?? {};
  if (action.kind === 'row-count') return null;
  if (said.from !== 'table-map') return <Typography variant="body2" color="text.secondary" sx={{ fontSize: 12.5 }}>{t(RULE_FROM_LABEL.inline)}</Typography>;
  const schema = plan.paramList.find((one) => one.id === said.param);
  return (
    <Tooltip title={ruleFromText(plan, action)} disableInteractive>
      <Box sx={{ minWidth: 0 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, minWidth: 0 }}>
          <ResourceIcon kind="mig-schema" size={16} />
          <Typography noWrap sx={{ fontSize: 12.5, minWidth: 0 }}>{schema?.name ?? said.param}</Typography>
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
  const schema = plan.paramList.find((one) => one.id === said.param);
  return t('the table map {table} of {schema}', { table: said.table, schema: schema?.name ?? said.param });
}

export const CheckPlanDetail = observer(function CheckPlanDetail({ id }) {
  const [data, setData] = useState(null);
  const path = `/check/plan/${id}`;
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
    execNew: () => checkExecNew(id),
    // the card of a line of an action edited in its scene: how its column is compared
    ruleCard: ruleCardOf,
    // what a parameter may name: of the data folder of the plan (an example relates only to its instance)
    listOf: (kind) => store.listShown(store.listOfFolder(kind === 'database' ? store.databaseList : store.schemaList, store.folderOf(store.checkPlanList.find((one) => one.id === id))))
      .map((one) => ({ id: one.id, name: one.name, isExample: one.isExample })),
    // what a database is reached through when the plan runs: a pool of it, or a connection of it
    throughListOf: (database) => [
      ...store.poolList.filter((one) => one.database === database).map((one) => ({ id: `pool:${one.id}`, label: t('the pool {name} ({count} workers)', { name: one.name, count: one.workerCount }) })),
      ...store.connectionList.filter((one) => (one.databaseList || []).includes(database)).map((one) => ({ id: `connection:${one.id}`, label: t('the connection {name}', { name: one.name }) })),
    ],
  }), [id, load]);
  const provider = useMemo(() => {
    if (!data || data.error) return null;
    // what the scenes say by name or state is in it too: the plan, a parameter, an action, a mapping or an
    // execution renamed (resource/rename writes no version) is drawn anew
    const nameList = [data.name, (data.paramList ?? []).map((one) => [one.id, one.name, one.throughName, one.isMissing]), data.actionList.map((one) => [one.resolved?.name, one.name, one.isDisabled]),
      (data.choiceMapList ?? []).map((one) => one.name), (data.execList ?? []).map((one) => [one.id, one.name, one.state])];
    const signature = `${id}:${JSON.stringify(data.versionByKey)}:${JSON.stringify(data.paramList.map((one) => [one.reading?.hash, one.concern?.tableCount, one.concern?.choiceCount]))}:${JSON.stringify(data.actionList.map((one) => one.id))}:${JSON.stringify(nameList)}:${language.code}`;
    return checkPlanProviderBuild(data, { word: t, act, signature });
  }, [data, id, act]);
  useEffect(() => {
    if (!switchStore || !provider || !pathWanted.current) return;
    const to = pathWanted.current;
    pathWanted.current = '';
    // the viewport takes the new provider in an effect of its own: the scene asked for is gone to after it
    requestAnimationFrame(() => { void switchStore.pathSet(to); });
  }, [switchStore, provider]);
  if (!data) return <Page kind="check-plan" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="check-plan" title={id} lead={data.error} />;
  const problemCount = { error: 0, warning: 0, note: 0 };
  for (const one of data.problemList ?? []) problemCount[one.level] += 1;
  const paramDatabaseCount = data.paramList.filter((one) => one.type === 'database').length;
  const actionOpen = (row) => store.dialogOpen('check-plan-action', { id, action: row.id });
  // the actions found by the words typed: a name, a table of either side
  const actionShownList = actionListFind(data.actionList, actionText, t);
  // the action chosen, while it is there and shown
  const actionChosen = actionShownList.find((one) => one.id === actionChosenId) ?? null;
  const actionNameOf = (row) => row.resolved?.name || row.name || `${row.resolved?.source?.table?.name || row.source.table} → ${row.resolved?.target?.table?.name || row.target.table}`;
  const actionRemove = () => store.dialogOpen('check-plan-action-remove', { id, action: actionChosen.id, name: actionNameOf(actionChosen) });
  return (
    <Page kind="check-plan" path={path} title={data.name} isExample={data.isExample} isWide
      badge={problemCount.error ? <StatusChip status="error" label={t('{count} errors', { count: problemCount.error })} />
        : !data.actionList.length ? <StatusChip status="pending" label={t('no action yet')} />
          : problemCount.warning ? <StatusChip status="warning" label={t('{count} warnings', { count: problemCount.warning })} /> : <StatusChip status="done" label={t('ready to run')} />}
      lead={data.description || t('What is checked between the databases it is given, action by action. Nothing is read from a database until it runs.')}
      action={<>
        <ActionButton icon={<PlaylistAddOutlined />} disabled={paramDatabaseCount === 0} onClick={() => store.dialogOpen('check-plan-action-add', { id })}>Add actions…</ActionButton>
        <ActionButton icon={<PlayArrowOutlined />} variant="contained" busyKey="check-exec-create" disabled={!data.isRunnable} title={data.isRunnable ? undefined : t('It cannot run yet: see its problems')}
          onClick={() => checkExecNew(id)}>Run</ActionButton>
        <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'option', label: 'Options…', icon: <TuneOutlined fontSize="small" /> }, { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]}
          onChoose={(item) => store.dialogOpen(item.id === 'option' ? 'check-plan-option' : 'check-plan-remove', { id, name: data.name })} />
      </>}>
      <Section title={t('Parameters')}
        lead={t('What the plan is given: the database instances its actions name tables of, each with the connection it is reached through when the plan runs; and, when wanted, migration schemas whose table maps and option set mappings the actions take their rules from. A table and an option set are those of concern of their database: its active reading, narrowed by the scopes the parameter names.')}
        action={<ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('check-plan-param', { id })}>Add a parameter…</ActionButton>}>
        {data.paramList.length === 0 ? <Empty>{t('No parameter yet: give the plan the database to read from and the database to look into (the same one may be both).')}</Empty> : (
          <CardColumns minWidth={340}>
            {data.paramList.map((param) => <ParamCard key={param.id} plan={data} param={param} />)}
          </CardColumns>
        )}
      </Section>
      <Section title={t('Actions')} lead={t('One per pair of tables: which rows of the source are checked, how each finds its row in the target, how each column is judged the same. A row opens it; its round mark chooses it, to be removed from here. They run in batches, cut when a table is about to be checked.')}
        action={<ActionButton icon={<PlaylistAddOutlined />} disabled={paramDatabaseCount === 0} onClick={() => store.dialogOpen('check-plan-action-add', { id })}>Add actions…</ActionButton>}>
        {/* found by a name or a table of either side: the order they run in is kept */}
        {data.actionList.length > 0 && (
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1 }}>
            <SearchField value={actionText} onChange={setActionText} placeholder={t('Find an action: a name, a table')} sx={{ width: 340, flex: 'none' }} />
            <Typography variant="caption" color="text.secondary" noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>{t('{count} of {total}', { count: actionShownList.length, total: data.actionList.length })}</Typography>
            <Box sx={{ flex: 1 }} />
            <ActionButton icon={<DeleteOutline />} disabled={!actionChosen} onClick={actionRemove}
              title={actionChosen ? t('Remove {name} from the plan…', { name: actionNameOf(actionChosen) }) : t('Choose an action by its round mark first')}>Remove…</ActionButton>
          </Stack>
        )}
        <Box sx={{ maxHeight: 520, overflowY: 'auto' }}>
          <DataTable tableId="check-plan-action" rowList={actionShownList} rowKey={(row) => row.id} onRowClick={actionOpen} chosenKey={actionChosen?.id ?? ''}
            empty={paramDatabaseCount === 0 ? 'No action yet: add the database parameters first.' : data.actionList.length === 0 ? 'No action yet.' : 'No action by these words.'}
            columnList={[
              // chosen by its mark, opened by the rest of its row
              { key: 'choose', title: '', isNoWrap: true, render: (row) => (
                <Radio size="small" checked={actionChosen?.id === row.id} onClick={(event) => { event.stopPropagation(); setActionChosenId(actionChosen?.id === row.id ? '' : row.id); }}
                  slotProps={{ input: { 'aria-label': t('Choose {name}', { name: actionNameOf(row) }) } }} sx={{ p: 0.25, my: -0.5 }} />) },
              { key: 'table', title: 'Source table → target table', render: (row) => (
                <TwoLine main={`${row.resolved?.source?.table?.name || row.source.table} → ${row.resolved?.target?.table?.name || row.target.table}`}
                  sub={`${row.source.param}.${row.source.table} → ${row.target.param}.${row.target.table}`} />) },
              { key: 'kind', title: 'Check', isNoWrap: true, render: (row) => (
                <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
                  <span>{t(ACTION_KIND_LABEL[row.kind] ?? row.kind)}</span>
                  {row.isDisabled && <Chip size="small" variant="outlined" label={t('switched off')} sx={{ height: 19, fontSize: 11.5 }} />}
                </Stack>) },
              { key: 'identify', title: 'Rows found by', render: (row) => (row.kind === 'row-count' ? '' : <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.resolved ? identifyText(row.resolved.identify, t) : ''}</Typography>) },
              { key: 'filter', title: 'Rows checked', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{filterShown(row.resolved?.filter ?? row.filter, row.resolved?.filterText)}</Typography> },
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
      <ScopeSection holder={id} title="Scopes of the plan"
        lead={t('Sets of tables and of option sets kept with the plan: a database parameter takes its tables or option sets of concern from one of these, or from a scope of its database (Parameters › Change…). The same scope may serve both sides: each side keeps what it finds of it.')} />
      {provider && (
        <Section title={t('The plan in scenes')}
          lead={t('The plan as a board: its parameters, its actions in the order they run, its option set mappings. An action opens its two tables, each column of the source saying how it is compared, a line to the column it is held against, and how a row finds its row as lines of their own; a mapping, its two option sets. Both are changed where they are drawn: click a cell, a row, a line, the label Settings or the title, draw a line between two rows, then Save. The labels Rows found by and Rows checked open their form. What makes, orders or removes something is under the + of the bar and a right-click.')}>
          <Box sx={{ height: 600 }}><DiagramScenes provider={provider} height={600} onStore={setSwitchStore} title={data.name} /></Box>
        </Section>
      )}
      <Section title={t('Option set mappings')} lead={t('Option set mappings of the plan itself: an option set of one database parameter written as one of another, value to value. A column of an option set is compared through one of these, through a mapping of a migration schema given to the plan, or through a mapping of its own.')}
        action={<ActionButton icon={<AddOutlined />} disabled={paramDatabaseCount === 0} onClick={() => store.dialogOpen('check-plan-choice', { id })}>New option set mapping</ActionButton>}>
        <DataTable rowList={data.choiceMapList ?? []} rowKey={(row) => row.key} onRowClick={(row) => store.dialogOpen('check-plan-choice', { id, mapKey: row.key })} empty="No option set mapping of its own."
          columnList={[
            { key: 'name', title: 'Map', isNoWrap: true },
            { key: 'pair', title: 'Source → target', render: (row) => `${row.source?.param} · ${row.source?.choice} → ${row.target?.param} · ${row.target?.choice}` },
            { key: 'option', title: 'Options paired', isNum: true, render: (row) => t('{mapped} of {count} paired', { mapped: (row.optionList ?? []).filter((one) => one.target !== null && one.target !== undefined).length, count: (row.optionList ?? []).length }) },
          ]} />
      </Section>
      <Section title={t('Problems')} lead={t('What cannot be resolved against what the plan is given, and what may not fit. An error keeps the plan from running.')}>
        {(data.problemList ?? []).length === 0 ? <Empty>{t('No problem: everything the plan names is found.')}</Empty> : (
          <Box sx={{ maxHeight: 320, overflowY: 'auto' }}>
            <DataTable rowList={data.problemList}
              columnList={[
                { key: 'level', title: 'Level', isNoWrap: true, render: (row) => <Chip size="small" color={LEVEL_COLOR[row.level]} label={t(row.level)} sx={{ height: 20 }} /> },
                { key: 'where', title: 'Where', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.where}</Typography> },
                { key: 'message', title: 'What', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.message}</Typography> },
              ]} />
          </Box>
        )}
      </Section>
      <Section title={t('Executions')} lead={t('Each execution froze the plan as it was when it was made: a change of the plan changes nothing of them.')}>
        <DataTable rowList={store.listShown(data.execList ?? [])} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/check/exec/${row.id}`)} empty="Not run yet."
          columnList={[
            { key: 'name', title: 'Execution', render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'state', title: 'State', isNoWrap: true, render: (row) => <StatusChip label={checkExecStateWord(row, t)} color={checkExecStateColor(row)} /> },
            { key: 'count', title: 'Rows', render: (row) => countText(row.count, t) },
            { key: 'timeCreated', title: 'Made', isNoWrap: true, render: (row) => timeShort(row.timeCreated) },
          ]} />
      </Section>
    </Page>
  );
});
