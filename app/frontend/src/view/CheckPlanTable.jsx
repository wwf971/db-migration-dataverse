// The tables of a plan (doc/dmt_core_plan.md#the-tables-of-a-plan), of either kind (a migration check plan,
// a migration plan: view/plan-kind.js): what an action checks, what a table map migrates, is a table of the plan's own, copied into it once (from a database as read, from
// another table of the plan, from a file, or written new), saying where it came from and following none
// of it, assumed to be in a database parameter of the plan (where its rows are read when the plan runs,
// whether that database has it yet or not), kept in versions: only the latest is changed, the others are
// kept as they were, and an action reads the version it names.
//
//   PlanTableSection        the section of the details of a plan: its tables, a row opening one
//   CheckPlanTableList      /check/plan/{id}/table, /mig-plan/{id}/table: that section as a page of its own
//   CheckPlanTableDetail    /check/plan/{id}/table/{table}, /mig-plan/{id}/table/{table}: one table: what it is, what it is against its
//                           database as read, its versions, the columns of the version shown, what reads it
//   the dialogs             a table added (a questionnaire: where it comes from, which one, where it is
//                           assumed to be, its names), a column, the actions moved to a version, where it
//                           is assumed to be, removing it
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditNoteOutlined from '@mui/icons-material/EditNoteOutlined';
import LayersOutlined from '@mui/icons-material/LayersOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import StorageOutlined from '@mui/icons-material/StorageOutlined';
import SyncOutlined from '@mui/icons-material/SyncOutlined';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import { ActionButton, ActionMenu, DataTable, Empty, FormDialog, KeyValue, Page, Section, SelectField, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { CheckList } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { typeLabelOf } from '../graph/mig-map-scenes.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { TABLE_STATE_LABEL, tableFromText, tableShownOf, paramShown } from './check-data.js';
import { ParamScopeChip, paramScopeHolderList, useScopeListByHolder } from './CheckPlan.jsx';
import { planKindOf, userListOf } from './plan-kind.js';

const tablePathOf = (planId, tableId, kind) => planKindOf(kind).pathOf(planId, 'table', tableId);
// the types a column of a table of the plan is written in, as the cards say them
const COLUMN_TYPE_LIST = ['String', 'Memo', 'Integer', 'BigInt', 'Decimal', 'Double', 'Money', 'Boolean', 'DateTime', 'Uniqueidentifier', 'Picklist', 'MultiSelectPicklist', 'State', 'Status',
  'Lookup', 'Customer', 'Owner', 'EntityName', 'Virtual'];
const CHOICE_TYPE_SET = new Set(['Picklist', 'MultiSelectPicklist', 'State', 'Status']);
const LOOKUP_TYPE_SET = new Set(['Lookup', 'Customer', 'Owner']);
const STATE_STATUS = { 'as-read': 'done', differs: 'warning', 'not-read': 'pending', unknown: 'pending', unused: 'pending' };

// a change of a table made here: the page read again with the rest of the app
const tableRun = (key, work, success) => store.run(key, async () => {
  const out = await work();
  store.dialogClose();
  await store.refresh();
  return out;
}, success);

function StateChip({ state }) {
  const one = state?.state ?? 'unknown';
  return <StatusChip status={STATE_STATUS[one] ?? 'pending'} label={t(TABLE_STATE_LABEL[one] ?? one)} />;
}

// where a table is assumed to be: the parameter, and the database it is bound to
const InParam = ({ table }) => <TwoLine main={table.databaseName || table.param} sub={table.param} />;

// ---------- the tables of a plan: a section, and a page of its own

export const PlanTableSection = observer(function PlanTableSection({ plan, isReadOnly = false, kind = 'check-plan' }) {
  const K = planKindOf(kind);
  const isMap = K.who === 'map';
  const tableList = plan.tableList ?? [];
  const databaseCount = (plan.paramList ?? []).filter((one) => one.type === 'database').length;
  // narrowed by a table scope per database parameter its tables are assumed to be in (doc/dmt_core_scope.md#narrowing-a-view), remembered per view
  const scopeParamList = useMemo(() => (plan.paramList ?? []).filter((param) => param.type === 'database' && param.database && tableList.some((one) => one.param === param.id)), [plan, tableList]);
  const scopeListByHolder = useScopeListByHolder([plan.id, ...scopeParamList.map((one) => one.database)]);
  const [selectedByParam, setSelectedByParam] = useState({});
  const onSelected = useCallback((param, selected) => setSelectedByParam((old) => (old[param] === selected ? old : { ...old, [param]: selected })), []);
  const shownList = tableShownOf(tableList, selectedByParam);
  const countTextOf = (param) => (selected) => {
    const ofParam = tableList.filter((one) => one.param === param);
    return selected ? `${tableShownOf(ofParam, { [param]: selected }).length}/${ofParam.length}` : '';
  };
  return (
    <Section title={t('Tables')}
      lead={kind === 'mig-plan'
        ? t('What the table maps migrate from and into are tables of the plan\'s own: each copied into it once (from a database as read, from another of its tables, or written new), assumed to be in its source or its target, and kept in versions. A table the target does not have yet is planned all the same.')
        : t('What the actions check are tables of the plan\'s own: each copied into it once (from a database as read, from another of its tables, or written new), assumed to be in one of its databases, and kept in versions. A table its database does not have yet is checked all the same: its rows are read from there when the plan runs.')}
      action={<>
        {scopeParamList.map((param) => <ParamScopeChip key={param.id} viewKey={`${K.dialog}-table:${plan.id}`} param={param} actionList={plan.actionList ?? []} holderList={paramScopeHolderList(param, plan, scopeListByHolder)}
          onSelected={onSelected} countTextOf={countTextOf(param.id)} />)}
        {!isReadOnly && <ActionButton icon={<AddOutlined />} disabled={databaseCount === 0} disabledWhy={t('Give the plan a database first: Parameters › Add a parameter…')}
          onClick={() => store.dialogOpen(`${K.dialog}-table-add`, { id: plan.id })}>Add a table…</ActionButton>}
      </>}>
      <Box sx={{ maxHeight: 420, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        <DataTable tableId={`${K.dialog}-table`} rowList={shownList} rowKey={(row) => row.id} onRowClick={isReadOnly ? undefined : (row) => store.go(tablePathOf(plan.id, row.id, kind))}
          empty={tableList.length ? 'No table of the plan is in the scopes chosen.' : isMap ? 'No table yet: a table is copied into the plan when a table map is made of it, or added here.' : 'No table yet: a table is copied into the plan when an action is made of it, or added here.'}
          columnList={[
            { key: 'name', title: 'Table', render: (row) => <TwoLine main={row.name || row.logical} sub={row.logical} /> },
            { key: 'param', title: 'Assumed to be in', render: (row) => <InParam table={row} /> },
            { key: 'version', title: 'Version', isNoWrap: true, isNum: true, render: (row) => (row.versionList.length > 1 ? t('{number} of {count}', { number: row.version, count: row.versionList.length }) : '1') },
            { key: 'from', title: 'Copied from', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{tableFromText(row.from, t)}</Typography> },
            // how many actions read it (a table read by a lookup alone says so)
            { key: 'action', title: isMap ? 'Table maps reading it' : 'Actions reading it', isNum: true, isNoWrap: true, render: (row) => (userListOf(row, kind).length ? String(new Set(userListOf(row, kind).map((one) => one.id)).size) : row.isReferred ? t('a lookup') : '0') },
            { key: 'state', title: 'Against its database', isNoWrap: true, render: (row) => <StateChip state={row.state} /> },
          ]} />
      </Box>
    </Section>
  );
});

function usePlanOf(id, kind) {
  const K = planKindOf(kind);
  const [plan, setPlan] = useState(null);
  const load = useCallback(() => store.call(`${K.api}/get`, { id }).then(setPlan).catch((error) => setPlan({ error: error.message })), [id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  return plan;
}

export const CheckPlanTableList = observer(function CheckPlanTableList({ id, kind = 'check-plan' }) {
  const K = planKindOf(kind);
  const isMap = K.who === 'map';
  const plan = usePlanOf(id, kind);
  if (!plan) return <Page kind="check-table" title={t('Tables')} lead={t('Reading…')} />;
  if (plan.error) return <Page kind="check-table" title={t('Tables')} lead={plan.error} />;
  return (
    <Page kind="check-table" path={K.pathOf(id, 'table')} title={t('Tables of {plan}', { plan: plan.name })} isExample={plan.isExample} isWide
      lead={isMap ? t('The tables the table maps of the plan migrate from and into: its own copies, each assumed to be in its source or its target.') : t('The tables the actions of the plan check: its own copies, each assumed to be in one of its databases.')}>
      <PlanTableSection plan={plan} kind={kind} />
    </Page>
  );
});

// ---------- one table

export const CheckPlanTableDetail = observer(function CheckPlanTableDetail({ id, table: tableId, kind = 'check-plan' }) {
  const K = planKindOf(kind);
  // what reads a table: a table map of a migration plan, an action of a migration check plan
  const isMap = K.who === 'map';
  const [data, setData] = useState(null);
  // the version shown: its columns (none: the latest)
  const [versionShown, setVersionShown] = useState(null);
  const load = useCallback(() => store.call(`${K.api}/table/get`, { id, table: tableId, ...(versionShown ? { version: versionShown } : {}) })
    .then(setData).catch((error) => setData({ error: error.message })), [id, tableId, versionShown]);
  useEffect(() => { setVersionShown(null); }, [id, tableId]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const path = tablePathOf(id, tableId, kind);
  if (!data) return <Page kind="check-table" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="check-table" title={tableId} lead={data.error} />;
  const definition = data.definition ?? {};
  const isLatest = data.isLatest;
  const latestWhy = t('Only the latest version is changed: the others are kept as they were, as the actions reading them read them.');
  const readWhy = data.state?.state === 'unknown' || data.difference?.state === 'unknown' ? t('Nothing of its database is read: scan its tables first.') : data.difference?.state === 'not-read' ? t('Its database as read has no table {logical}.', { logical: definition.logical }) : '';
  const readerList = userListOf(data, kind);
  const actionIdSet = new Set(readerList.map((one) => one.id));
  const columnOpen = (row) => store.dialogOpen(`${K.dialog}-table-column`, { id, table: tableId, column: row, param: data.param, choiceList: data.choiceList ?? [] });
  return (
    <Page kind="check-table" path={path} title={definition.name || definition.logical} isWide
      sub={<Typography variant="body2" color="text.secondary">{[definition.logical, t('in {database}', { database: data.databaseName }), t('version {number} of {count}', { number: data.versionNumber, count: data.versionList.length })].join(' · ')}</Typography>}
      badge={<StateChip state={data.difference?.state ? data.difference : data.state} />}
      lead={t('A table of the plan\'s own: what its actions check. Copied into the plan once, it follows nothing; its rows are read from the database it is assumed to be in when the plan runs.')}
      action={<>
        <ActionButton icon={<LayersOutlined />} busyKey={`${K.dialog}-table-version`} onClick={() => tableRun(`${K.dialog}-table-version`, () => store.call(`${K.api}/table/version/add`, { id, table: tableId }), t('A new version: its actions read the one before until they are moved.'))}>New version</ActionButton>
        <ActionButton icon={<SyncOutlined />} busyKey={`${K.dialog}-table-read`} disabled={Boolean(readWhy)} disabledWhy={readWhy}
          onClick={() => tableRun(`${K.dialog}-table-read`, () => store.call(`${K.api}/table/version/add`, { id, table: tableId, isRead: true }), t('Copied again as a new version: its actions read the one before until they are moved.'))}>Copy again from its database</ActionButton>
        <ActionMenu label="More" icon={<MoreHoriz />} itemList={[
          { id: 'param', label: 'Assumed to be in another database…', icon: <StorageOutlined fontSize="small" /> },
          { id: 'copy', label: 'Copy it as another table…', icon: <ContentCopyOutlined fontSize="small" /> },
          { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" />, disabled: actionIdSet.size > 0, disabledWhy: t(isMap ? 'Table maps read it: point them at another table first.' : 'Actions read it: point them at another table first.') },
        ]} onChoose={(item) => (item.id === 'param' ? store.dialogOpen(`${K.dialog}-table-set`, { id, table: data })
          : item.id === 'copy' ? store.dialogOpen(`${K.dialog}-table-add`, { id, copyOf: { table: tableId, version: data.versionNumber } })
            : store.dialogOpen(`${K.dialog}-table-remove`, { id, table: data }))} />
      </>}>
      <Section title={t('What it is')}>
        <KeyValue item={[
          ['Logical name', definition.logical],
          ['Display name', definition.name || ''],
          ['Assumed to be in', t('{database} (the parameter {param})', { database: data.databaseName, param: data.param })],
          // where it came from: said, never followed
          ['Copied from', [tableFromText(data.from, t), data.from?.timeRead ? t('read {time}', { time: timeShort(data.from.timeRead) }) : ''].filter(Boolean).join(' · ')],
          ['Entity set', definition.entitySet || ''],
          ['Id column', definition.primaryId || ''],
          ['Name column', definition.primaryName || ''],
          ...(data.note ? [['Note', data.note]] : []),
        ]} />
        <Box sx={{ mt: 1 }}><ActionButton isCompact variant="outlined" icon={<EditNoteOutlined />} disabled={!isLatest} disabledWhy={latestWhy}
          onClick={() => store.dialogOpen(`${K.dialog}-table-set`, { id, table: data, isNameShown: true })}>Change its names…</ActionButton></Box>
      </Section>
      <Section title={t('Against its database as read')}
        lead={t('What the table of the plan is against the table of its name in the database it is assumed to be in, as that was read last. Nothing is left out for a difference: it is said, and copied again when wanted.')}>
        <TableDifference data={data} />
      </Section>
      <Section title={t('Versions')}
        lead={t('Each version kept as it was, the latest the one changed. An action reads the version it names: moved to another, what it expects of its columns is held against it, and what differs is said.')}>
        <DataTable tableId={`${K.dialog}-table-version`} rowList={[...data.versionList].reverse()} rowKey={(row) => String(row.number)} chosenKey={String(data.versionNumber)}
          onRowClick={(row) => setVersionShown(row.number === data.version ? null : row.number)}
          columnList={[
            { key: 'number', title: 'Version', isNoWrap: true, render: (row) => (row.number === data.version ? t('{number} (latest)', { number: row.number }) : String(row.number)) },
            { key: 'time', title: 'Made', isNoWrap: true, render: (row) => timeShort(row.time) },
            // a note the tool wrote (copied, a new version) is a word of its own: translated; a person's stays as written
            { key: 'note', title: 'Note', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{t(row.note)}</Typography> },
            { key: 'columnCount', title: 'Columns', isNum: true },
            { key: 'readerCount', title: isMap ? 'Table maps reading it' : 'Actions reading it', isNum: true, isNoWrap: true },
            { key: 'move', title: '', isNoWrap: true, render: (row) => (
              <ActionButton isCompact variant="outlined" disabled={actionIdSet.size === 0 || row.readerCount === readerList.length} disabledWhy={actionIdSet.size === 0 ? t(isMap ? 'No table map reads the table.' : 'No action reads the table.') : t(isMap ? 'Every table map reads it already.' : 'Every action reads it already.')}
                onClick={(event) => { event.stopPropagation(); store.dialogOpen(`${K.dialog}-table-use`, { id, table: data, version: row.number }); }}>{isMap ? 'Its table maps here…' : 'Its actions here…'}</ActionButton>) },
          ]} />
      </Section>
      <Section title={t('Columns of version {number}', { number: data.versionNumber })}
        lead={isLatest ? t('A row opens its column, changed in the latest version.') : latestWhy}
        action={<ActionButton icon={<AddOutlined />} disabled={!isLatest} disabledWhy={latestWhy} onClick={() => columnOpen(null)}>Add a column…</ActionButton>}>
        <Box sx={{ maxHeight: 520, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <DataTable tableId={`${K.dialog}-table-column`} rowList={definition.columnList ?? []} rowKey={(row) => row.logical} onRowClick={isLatest ? columnOpen : undefined} empty="No column yet."
            columnList={[
              { key: 'name', title: 'Column', render: (row) => <TwoLine main={row.name || row.logical} sub={row.logical} /> },
              { key: 'type', title: 'Type', isNoWrap: true, render: (row) => t(typeLabelOf(row.type)) },
              { key: 'choice', title: 'Option set', render: (row) => (row.choice ? <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}><span>{row.choice}</span>
                {(data.choiceMissingList ?? []).includes(row.choice) && <Chip size="small" variant="outlined" color="warning" label={t('not of the plan')} sx={{ height: 19, fontSize: 11.5 }} />}</Stack> : '') },
              { key: 'targetList', title: 'Refers to', render: (row) => (row.targetList ?? []).join(', ') },
            ]} />
        </Box>
      </Section>
      <Section title={t('Read by')} lead={t(isMap ? 'The table maps reading the table, and the version each reads.' : 'The actions reading the table, and the version each reads.')}>
        <DataTable tableId={`${K.dialog}-table-reader`} rowList={readerList} rowKey={(row) => `${row.id}:${row.side}`} onRowClick={(row) => store.dialogOpen(...K.userDialog(id, row.id))}
          empty={isMap ? 'No table map reads it.' : 'No action reads it.'}
          columnList={[
            { key: 'name', title: isMap ? 'Table map' : 'Check action', render: (row) => row.name },
            { key: 'side', title: 'As its', isNoWrap: true, render: (row) => t(row.side === 'source' ? 'source table' : 'target table') },
            { key: 'version', title: 'Version read', isNoWrap: true, isNum: true, render: (row) => (row.version === data.version ? t('{number} (latest)', { number: row.version }) : String(row.version)) },
            { key: 'state', title: '', isNoWrap: true, render: (row) => (row.isLeftOut ? <StatusChip status="warning" label={t(isMap ? 'left out' : 'cannot run')} /> : '') },
          ]} />
      </Section>
    </Page>
  );
});

// what a table of the plan is against its database as read, in lists
function TableDifference({ data }) {
  const found = data.difference ?? {};
  const database = data.databaseName || data.param;
  if (found.state === 'unknown') return <Empty>{t('Nothing of {database} is read: scan its tables on its page to see whether it has the table.', { database })}</Empty>;
  if (found.state === 'not-read') return <Alert severity="info">{t('{database} as read {time} has no table {logical}: it is not made there yet, or not read since. Its rows are read from there when the plan runs.', { database, time: timeShort(data.readTime), logical: data.definition?.logical })}</Alert>;
  if (found.state === 'as-read') return <Empty>{t('As {database} was read {time}.', { database, time: timeShort(data.readTime) })}</Empty>;
  return (
    <Stack spacing={1}>
      <KeyValue item={[
        ...(found.columnAdded?.length ? [['Columns more there', found.columnAdded.join(', ')]] : []),
        ...(found.columnRemoved?.length ? [['Columns it lacks', found.columnRemoved.join(', ')]] : []),
        ...(found.columnChanged?.length ? [['Columns of another kind', found.columnChanged.map((one) => `${one.logical} (${one.changeList.map((change) => `${t(change.key)} ${change.expected ?? t('none')} → ${change.found ?? t('none')}`).join(', ')})`).join('; ')]] : []),
        ...(found.keyChanged ?? []).map((one) => [one.key, `${one.expected} → ${one.found}`]),
        ['Read', timeShort(data.readTime)],
      ]} />
    </Stack>
  );
}

// ---------- the dialogs

// A table taken into the plan, as a questionnaire (doc/dmt_core_principle.md#leading-a-person): where it
// comes from, which one, the database it is assumed to be in, its names; then what will be made
const CheckPlanTableAdd = observer(function CheckPlanTableAdd({ kind, id, copyOf = null, onClose }) {
  const K = planKindOf(kind);
  const plan = usePlanOf(id, kind);
  const databaseParamList = (plan?.paramList ?? []).filter((one) => one.type === 'database');
  const [answer, setAnswer] = useState({ from: copyOf ? 'table' : 'reading', readParam: '', readTable: '', planTable: copyOf ? `${copyOf.table}@${copyOf.version}` : '', param: '', logical: '', name: '' });
  const answerSet = (patch) => setAnswer((old) => ({ ...old, ...patch }));
  const [offered, setOffered] = useState(null);
  useEffect(() => { if (!answer.readParam && databaseParamList[0]) answerSet({ readParam: databaseParamList[0].id }); }, [plan]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!answer.readParam) return;
    setOffered(null);
    store.call(`${K.api}/table/list`, { id, param: answer.readParam }).then(setOffered).catch((error) => setOffered({ error: error.message, tableList: [] }));
  }, [id, answer.readParam]);
  const [planTableId, planVersion] = answer.planTable.split('@');
  const planTable = (plan?.tableList ?? []).find((one) => one.id === planTableId);
  const readTable = (offered?.tableList ?? []).find((one) => one.logical === answer.readTable);
  // what it is named by default: as its original is
  const logicalDefault = answer.from === 'reading' ? answer.readTable : answer.from === 'table' ? (planTable?.versionList?.find((one) => String(one.number) === planVersion)?.logical || planTable?.logical || '') : '';
  const nameDefault = answer.from === 'reading' ? readTable?.name ?? '' : answer.from === 'table' ? planTable?.name ?? '' : '';
  const param = answer.param || (answer.from === 'reading' ? answer.readParam : answer.from === 'table' ? planTable?.param : databaseParamList[0]?.id) || '';
  const logical = answer.logical || logicalDefault;
  const clash = (plan?.tableList ?? []).find((one) => one.param === param && one.logical === logical);
  const paramOptionList = databaseParamList.map((one) => ({ value: one.id, label: `${one.id} · ${one.name}` }));
  const stepOf = {
    from: {
      title: t('Where does the table come from?'),
      lead: t('A table of the plan is a copy: made once, it follows nothing. It is checked in the database it is assumed to be in, whether that database has it yet or not.'),
      isReady: Boolean(answer.from), why: t('Choose where it comes from.'),
      body: <ChoiceCards label={t('Where the table comes from')} value={answer.from} onChange={(from) => answerSet({ from, logical: '', name: '', param: '' })} columnCount={3}
        optionList={[
          { value: 'reading', label: t('A database, as it was read'), description: t('A table of a scan of one of its databases, copied as it was read.'), icon: <StorageOutlined /> },
          { value: 'table', label: t('Another table of the plan'), description: t('A version of one of its tables copied: a table the migration will make, shaped as one there is.'), icon: <ContentCopyOutlined />,
            isDisabled: !(plan?.tableList ?? []).length, why: t('The plan has no table yet.') },
          { value: 'new', label: t('A new table'), description: t('Written in the plan: its logical name now, its columns on its page.'), icon: <TableChartOutlined /> },
        ]} />,
    },
    which: {
      title: answer.from === 'reading' ? t('Which table of which database?') : answer.from === 'table' ? t('Which table of the plan, and which version?') : t('What is it called?'),
      isReady: answer.from === 'reading' ? Boolean(answer.readTable) : answer.from === 'table' ? Boolean(planTable) : Boolean(answer.logical), why: t('Choose the table.'),
      body: answer.from === 'reading' ? (
        <Stack spacing={1.5}>
          <SelectField label={t('Database')} value={answer.readParam} onChange={(readParam) => answerSet({ readParam, readTable: '' })} optionList={paramOptionList} />
          {offered?.error && <Alert severity="warning">{offered.error}</Alert>}
          <Autocomplete size="small" options={(offered?.tableList ?? []).filter((one) => one.isRead)} value={readTable ?? null} onChange={(event, next) => answerSet({ readTable: next?.logical ?? '' })}
            getOptionLabel={(one) => `${one.name} (${one.logical})${one.isPlan ? ` · ${t('of the plan already')}` : ''}`} isOptionEqualToValue={(one, two) => one.logical === two.logical} noOptionsText={t('No table by these words')}
            renderInput={(params) => <TextField {...params} label={t('Table as read')} slotProps={{ inputLabel: { shrink: true } }} placeholder={t('choose one')} />} />
        </Stack>
      ) : answer.from === 'table' ? (
        <SelectField label={t('Table of the plan')} value={answer.planTable} onChange={(planTable) => answerSet({ planTable })} isSearchable
          optionList={(plan?.tableList ?? []).flatMap((one) => [...one.versionList].reverse().map((version) => ({ value: `${one.id}@${version.number}`, label: `${one.name || one.logical} (${one.param}.${version.logical || one.logical}) v${version.number}` })))} />
      ) : (
        <Stack spacing={1.5}>
          <TextField size="small" label={t('Logical name')} value={answer.logical} onChange={(event) => answerSet({ logical: event.target.value.trim() })} placeholder="new_member" slotProps={{ inputLabel: { shrink: true } }} />
          <TextField size="small" label={t('Display name')} value={answer.name} onChange={(event) => answerSet({ name: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
        </Stack>
      ),
    },
    param: {
      title: t('Which database is it assumed to be in?'),
      lead: t('Its rows are read from the database bound to this parameter when the plan runs. It need not be the database it was copied from, nor have the table yet: a table the migration will make in the target is checked so.'),
      isReady: Boolean(param), why: t('Choose the database.'),
      body: <SelectField label={t('Assumed to be in')} value={param} onChange={(next) => answerSet({ param: next })} optionList={paramOptionList} />,
    },
    name: {
      title: t('What is it called there?'),
      lead: t('The logical name is the name its database knows it by: the rows are read by it. A parameter holds one table of a name.'),
      isReady: Boolean(logical) && !clash, why: clash ? t('The plan has a table {logical} in {param} already: choose it, or give this one another logical name.', { logical, param }) : t('Give it a logical name.'),
      body: (
        <Stack spacing={1.5}>
          <TextField size="small" label={t('Logical name')} value={answer.logical || logicalDefault} onChange={(event) => answerSet({ logical: event.target.value.trim() })} slotProps={{ inputLabel: { shrink: true } }}
            error={Boolean(clash)} helperText={clash ? t('The plan has a table {logical} in {param} already.', { logical, param }) : ' '} />
          <TextField size="small" label={t('Display name')} value={answer.name || nameDefault} onChange={(event) => answerSet({ name: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
        </Stack>
      ),
    },
    review: {
      title: t('Take this table into the plan?'),
      lead: t('It is copied now, once, and follows nothing from then on. Actions are made of it from Add actions…, or pointed at it from their own form.'),
      isReady: Boolean(logical) && !clash, why: t('Go back and choose.'),
      body: <KeyValue item={[
        ['Copied from', answer.from === 'reading' ? `${databaseParamList.find((one) => one.id === answer.readParam)?.name ?? answer.readParam} · ${answer.readTable}` : answer.from === 'table' ? `${planTable?.name || planTable?.logical} v${planVersion}` : t('nothing: a new table')],
        ['Assumed to be in', `${databaseParamList.find((one) => one.id === param)?.name ?? paramShown(param, t)} (${paramShown(param, t)})`],
        ['Logical name', logical], ['Display name', answer.name || nameDefault],
      ]} />,
    },
  };
  const stepIdList = answer.from === 'new' ? ['from', 'which', 'param', 'review'] : ['from', 'which', 'param', 'name', 'review'];
  const stepLabel = { from: 'From where', which: 'Which', param: 'Where', name: 'Names', review: 'Review' };
  const run = () => store.run(`${K.dialog}-table-add`, async () => {
    const copyFrom = answer.from === 'reading' ? { param: answer.readParam, table: answer.readTable } : answer.from === 'table' ? { table: planTableId, version: Number(planVersion) } : null;
    const out = await store.call(`${K.api}/table/add`, { id, param, ...(copyFrom ? { copyFrom } : {}), logical, name: answer.name || nameDefault });
    store.dialogClose();
    await store.refresh();
    store.go(tablePathOf(id, out.id));
    return out;
  }, t('Taken into the plan.'));
  if (plan?.error) return <FormDialog title={t('Add a table')} onClose={onClose}><Alert severity="error">{plan.error}</Alert></FormDialog>;
  return <StepDialog title={t('Add a table to the plan')} stepList={stepIdList.map((one) => ({ id: one, label: t(stepLabel[one]), ...stepOf[one] }))} busyKey={`${K.dialog}-table-add`} onFinish={run} onClose={onClose}
    finishIcon={<AddOutlined />} finishLabel={t('Take it into the plan')} />;
});

// a column of the latest version of a table of the plan: its names, its type, the option set it uses,
// the tables it refers to (picked among those of its database, the plan's and as read)
const CheckPlanTableColumn = observer(function CheckPlanTableColumn({ kind, id, table, column = null, param, choiceList = [], onClose }) {
  const K = planKindOf(kind);
  const [form, setForm] = useState(() => ({ logical: column?.logical ?? '', name: column?.name ?? '', type: column?.type ?? 'String', choice: column?.choice ?? '', targetList: column?.targetList ?? [] }));
  const [offered, setOffered] = useState({ tableList: [], choiceList: [] });
  useEffect(() => { store.call(`${K.api}/table/list`, { id, param }).then(setOffered).catch(() => {}); }, [id, param]);
  const isChoice = CHOICE_TYPE_SET.has(form.type);
  const isLookup = LOOKUP_TYPE_SET.has(form.type);
  const choiceOptionList = useMemo(() => {
    const name = new Set([...choiceList.map((one) => one.name), ...(offered.choiceList ?? []).map((one) => one.name)]);
    return [...name].sort().map((one) => ({ value: one, label: one }));
  }, [choiceList, offered]);
  const why = !/^[A-Za-z_][A-Za-z0-9_]*$/.test(form.logical) ? t('Give it a logical name: letters, digits and "_".') : isChoice && !form.choice ? t('Choose the option set it uses.') : '';
  const save = () => tableRun(`${K.dialog}-table-column`, () => store.call(`${K.api}/table/column/set`, { id, table,
    data: { logical: form.logical, name: form.name, type: form.type, ...(isChoice ? { choice: form.choice } : {}), ...(isLookup ? { targetList: form.targetList } : {}) }, ...(column ? { column: column.logical } : {}) }), t('Written into the latest version.'));
  const remove = () => tableRun(`${K.dialog}-table-column`, () => store.call(`${K.api}/table/column/remove`, { id, table, column: column.logical }), t('Taken out of the latest version.'));
  return (
    <FormDialog title={column ? t('Column {name}', { name: column.name || column.logical }) : t('A new column')} actionLabel={t('Save')} busyKey={`${K.dialog}-table-column`} onClose={onClose}
      isDisabled={Boolean(why)} actionWhy={why} onAction={save}
      lead={t('Written into the latest version of the table; the versions before are kept as they were. An action naming the column holds what it expects of it against what is written here.')}>
      <Stack spacing={1.5}>
        <Stack direction="row" spacing={1.5}>
          <TextField size="small" label={t('Logical name')} value={form.logical} onChange={(event) => setForm({ ...form, logical: event.target.value.trim() })} sx={{ flex: 1 }} slotProps={{ inputLabel: { shrink: true } }} />
          <TextField size="small" label={t('Display name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} sx={{ flex: 1 }} slotProps={{ inputLabel: { shrink: true } }} />
        </Stack>
        <SelectField label={t('Type')} value={form.type} onChange={(type) => setForm({ ...form, type })} optionList={COLUMN_TYPE_LIST.map((one) => ({ value: one, label: t(typeLabelOf(one)) }))} />
        {isChoice && <SelectField label={t('Option set')} value={form.choice} onChange={(choice) => setForm({ ...form, choice })} optionList={choiceOptionList} emptyLabel={t('choose one')} isSearchable />}
        {isLookup && (
          <Autocomplete multiple size="small" options={(offered.tableList ?? []).map((one) => one.logical)} value={form.targetList} onChange={(event, next) => setForm({ ...form, targetList: next })}
            renderInput={(params) => <TextField {...params} label={t('Tables it refers to')} slotProps={{ inputLabel: { shrink: true } }} />} />
        )}
        {column && (
          <Box><ActionButton isCompact color="error" icon={<DeleteOutline />} busyKey={`${K.dialog}-table-column`} onClick={remove}>Take it out of the table</ActionButton></Box>
        )}
      </Stack>
    </FormDialog>
  );
});

// the actions reading a table moved to one of its versions: what each expects is held against it
function CheckPlanTableUse({ kind, id, table, version, onClose }) {
  const K = planKindOf(kind);
  const readerList = userListOf(table, kind).filter((one) => one.version !== version);
  const [chosen, setChosen] = useState(() => [...new Set(readerList.map((one) => one.id))]);
  const optionList = [...new Map(readerList.map((one) => [one.id, { value: one.id, label: one.name, note: t('reads version {number}', { number: one.version }) }])).values()];
  return (
    <FormDialog title={t('Its actions on version {number}', { number: version })} actionLabel={t('Move them')} busyKey={`${K.dialog}-table-use`} onClose={onClose}
      isDisabled={!chosen.length} actionWhy={t('Tick at least one action.')}
      lead={t('The actions ticked read version {number} of {table}. What each expects of its columns is held against it: a column it lacks, or of another kind, is said under What it depends on.', { number: version, table: table.name || table.logical })}
      onAction={() => tableRun(`${K.dialog}-table-use`, () => store.call(`${K.api}/table/use`, { id, table: table.id, version, actionList: chosen }), t('Moved.'))}>
      <CheckList optionList={optionList} valueList={chosen} onChange={setChosen} empty={t('Every action reads it already.')} />
    </FormDialog>
  );
}

// where a table is assumed to be, and (isNameShown) the names of its latest version
function CheckPlanTableSet({ kind, id, table, isNameShown = false, onClose }) {
  const K = planKindOf(kind);
  const plan = usePlanOf(id);
  const [form, setForm] = useState({ param: table.param, logical: table.definition?.logical ?? table.logical, name: table.definition?.name ?? table.name ?? '', entitySet: table.definition?.entitySet ?? '', primaryId: table.definition?.primaryId ?? '', primaryName: table.definition?.primaryName ?? '' });
  const optionList = (plan?.paramList ?? []).filter((one) => one.type === 'database').map((one) => ({ value: one.id, label: `${one.id} · ${one.name}` }));
  const patch = isNameShown ? { logical: form.logical, name: form.name, entitySet: form.entitySet, primaryId: form.primaryId, primaryName: form.primaryName } : { param: form.param };
  return (
    <FormDialog title={isNameShown ? t('The names of {table}', { table: table.name || table.logical }) : t('Where {table} is assumed to be', { table: table.name || table.logical })} actionLabel={t('Save')} busyKey={`${K.dialog}-table-set`} onClose={onClose}
      isDisabled={isNameShown ? !form.logical : !form.param} actionWhy={t('Fill it in first.')}
      lead={isNameShown ? t('Of its latest version; the versions before keep theirs. An action written for another logical name says so until it is taken as it is.')
        : t('Its rows are read from the database bound to the parameter chosen when the plan runs; the actions reading it read it there.')}
      onAction={() => tableRun(`${K.dialog}-table-set`, () => store.call(`${K.api}/table/set`, { id, table: table.id, patch }), t('Saved.'))}>
      {isNameShown ? (
        <Stack spacing={1.5}>
          {['logical', 'name', 'entitySet', 'primaryId', 'primaryName'].map((key) => (
            <TextField key={key} size="small" label={t({ logical: 'Logical name', name: 'Display name', entitySet: 'Entity set', primaryId: 'Id column', primaryName: 'Name column' }[key])} value={form[key]}
              onChange={(event) => setForm({ ...form, [key]: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
          ))}
        </Stack>
      ) : <SelectField label={t('Assumed to be in')} value={form.param} onChange={(param) => setForm({ ...form, param })} optionList={optionList} />}
    </FormDialog>
  );
}

function CheckPlanTableRemove({ kind, id, table, onClose }) {
  const K = planKindOf(kind);
  return (
    <FormDialog title={t('Remove {table} from the plan?', { table: table.name || table.logical })} actionLabel={t('Remove')} actionColor="error" busyKey={`${K.dialog}-table-remove`} onClose={onClose}
      lead={t('The table of the plan is taken out with its versions. Its database is not touched.')}
      onAction={() => store.run(`${K.dialog}-table-remove`, async () => { await store.call(`${K.api}/table/remove`, { id, table: table.id }); store.dialogClose(); store.go(K.pathOf(id)); await store.refresh(); }, t('Removed.'))} />
  );
}

// the dialogs of the tables of a plan of a kind: { '{dialog}-table-add': …, … }
export function planTableDialogsOf(kind) {
  const prefix = planKindOf(kind).dialog;
  const of = (Component) => function PlanDialog(props) { return <Component kind={kind} {...props} />; };
  return { [`${prefix}-table-add`]: of(CheckPlanTableAdd), [`${prefix}-table-column`]: of(CheckPlanTableColumn), [`${prefix}-table-use`]: of(CheckPlanTableUse),
    [`${prefix}-table-set`]: of(CheckPlanTableSet), [`${prefix}-table-remove`]: of(CheckPlanTableRemove) };
}

export const checkPlanTableDialogs = planTableDialogsOf('check-plan');
