// The pages of the plugin Table comparison (doc/dmt_impl_plugin_table_compare.md#in-the-app), under the path of
// its instance (ctx.path: plugins/plugin-act.js):
//
//   {path}                    its landing page: the comparisons, the results kept, where it keeps them
//   {path}/comparison/{id}    a comparison: its two sides (each a database and a table), the rows compared, how a
//                             row finds its row, the column rules; Run, and what the last run found
//   {path}/result             the results kept          {path}/result/{id}   one, read only
//
// **What is compared and how is said with the sections and the forms of a check action of the input tool**
// (view/CheckInputAction.jsx: ActionRowSection, ActionIdentifySection, ActionRuleSection, and the forms they
// open), working here on the action a comparison holds (the action holder registered below). Nothing of a
// filter, a key or a rule is drawn twice.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import FileCopyOutlined from '@mui/icons-material/FileCopyOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import StorageOutlined from '@mui/icons-material/StorageOutlined';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import { ActionButton, ActionMenu, DataTable, Empty, FormDialog, FormStack, NameCell, Page, RowActions, Section, SelectField, StatusChip, TimeText } from '@wwf971/react-comp-misc/mui';
import { FactTile, FactTileGrid } from '@wwf971/react-comp-misc/mui/FactTile.jsx';
import { store } from '../../store.js';
import { t } from '../../i18n.js';
import { ActionColumnButtons, ActionIdentifySection, ActionRowSection, ActionRuleSection, actionFromText, actionHolderOf, actionHolderRegister } from '../../view/CheckInputAction.jsx';
import { ProblemLines } from '../../view/CheckInputPiece.jsx';
import { problemListOfPart } from '../../view/check-input-data.js';
import { pluginCtxOf, pluginDatabaseOptionList } from '../plugin-act.js';
import { PluginItemExportButton, PluginItemImportButton } from '../plugin-item.jsx';
import { ResultView } from './CompareResult.jsx';
import { comparisonDuplicate, comparisonNew, comparisonRemove, comparisonRun, comparisonSave } from './compare-act.js';
import {
  COMPARE_KIND, SIDE_LIST, STATE_LABEL, STATE_STATUS, comparisonNameOf, comparisonStatusOf, databaseProblemText, errorCountOf, problemCountOf, problemIsOfDatabase, resultSummaryText, tableLabelOf,
} from './compare-data.js';

const HOLDER_KEY = 'table-compare';
const HOLDER_WORD = {
  tableTitle: 'The tables of the comparison', databaseLabel: 'Database',
  tableLead: 'For each side, the database it is read from, then its table: type a part of its name. The columns of the table are copied into the comparison, once; the database is read when the comparison runs.',
};

// The action a comparison holds, for the sections and the forms of a check action (view/CheckInputAction.jsx): read
// and written through the apis of the plugin, its tables found in the databases of the host. The database a table
// was found in is the database its side is read from: written with it
actionHolderRegister(HOLDER_KEY, ({ host, instance, id, databaseBySide }) => {
  const ctx = pluginCtxOf(host, instance);
  const database = { source: databaseBySide?.source ?? '', target: databaseBySide?.target ?? '' };
  return {
    param: { holder: HOLDER_KEY, host, instance, id, databaseBySide: database },
    read: () => ctx.call('plugin/table-compare/get', { id }).then((out) => out.action),
    write: async (patch, more = {}) => {
      const found = Object.entries(more.databaseBySide ?? {}).filter(([, value]) => value);
      const out = await ctx.call('plugin/table-compare/update', { id, patch: { action: patch, ...(found.length ? { database: Object.fromEntries(found.map(([side, value]) => [side, { type: 'database', id: value }])) } : {}) } });
      await store.refresh();
      return out;
    },
    tableSearch: (databaseId, text, limit) => ctx.call('plugin/table-compare/table/search', { database: databaseId, text, limit }),
    tableTake: (databaseId, table, isLive) => ctx.call('plugin/table-compare/table/take', { database: databaseId, table, isLive }),
    tableReferred: (side, logical) => (database[side] ? ctx.call('plugin/table-compare/table/referred', { database: database[side], table: logical })
      : Promise.reject(new Error(t('No database to read {table} from: choose the database of this side first.', { table: logical })))),
    rulePropose: (source, target) => ctx.call('plugin/table-compare/rule/propose', { source, target }),
    columnTypeList: () => ctx.call('plugin/table-compare/format').then((out) => out.columnTypeList),
    databaseStart: (side) => database[side],
    // a table of a comparison is read when it runs: it is of a database
    isByHandOffered: false,
    isRowSetOffered: false,
    // a comparison holds its mappings itself: a rule writes its own
    mappingList: () => [],
    mappingNameOf: () => '',
    word: HOLDER_WORD,
  };
});

// what the instance holds, read again whenever everything is (after any write)
function useHome(ctx) {
  const [home, setHome] = useState(null);
  useEffect(() => {
    let isCurrent = true;
    ctx.call('plugin/table-compare/home').then((out) => { if (isCurrent) setHome(out); }).catch((error) => { if (isCurrent) setHome({ error: error.message, comparisonList: [], resultList: [], databaseList: [] }); });
    return () => { isCurrent = false; };
  }, [ctx.host, ctx.instance, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  return home;
}

const numberText = (value) => Number(value ?? 0).toLocaleString('en-US');
const comparedCountOf = (comparison) => (comparison.action?.columnList ?? []).filter((rule) => rule.compare !== 'ignore').length;
// the check actions of the workspace a comparison can be made from (those the input tool holds, where this tool is it)
const inputActionList = () => (store.inputResourceList ?? []).filter((one) => one.kind === 'action' && one.check === 'row-compare' && !one.problem);

// ---------- the lists

function ComparisonMore({ ctx, comparison }) {
  return (
    <ActionMenu label="More" icon={<MoreHoriz />} itemList={[
      { id: 'edit', label: 'Name and description…', icon: <EditOutlined fontSize="small" /> },
      { id: 'duplicate', label: 'Duplicate', icon: <ContentCopyOutlined fontSize="small" /> },
      { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> },
    ]} onChoose={(item) => (item.id === 'duplicate' ? comparisonDuplicate(ctx, comparison.id)
      : store.dialogOpen(item.id === 'edit' ? 'plugin-compare-edit' : 'plugin-compare-remove', { ctx, comparison }))} />
  );
}

// what the last run of a comparison found, in a few words
const lastRunText = (comparison) => {
  const result = comparison.resultLatest ?? comparison.resultKeptList?.[0];
  if (!result) return t('Not run yet');
  if (result.state !== 'done') return t(STATE_LABEL[result.state] ?? result.state);
  return result.isClean ? t('every row the same') : t('{count} rows are not the same', { count: numberText(problemCountOf(result)) });
};

function ComparisonTable({ ctx, comparisonList }) {
  return (
    <DataTable tableId="plugin-table-compare" rowList={comparisonList} rowKey={(row) => row.id} onRowClick={(row) => ctx.go('comparison', row.id)}
      empty="No comparison yet. New comparison makes one: choose its two tables, and run it."
      columnList={[
        { key: 'name', title: 'Name', render: (row) => <NameCell name={comparisonNameOf(row, t)} isWrapAllowed /> },
        { key: 'source', title: 'Source table', render: (row) => [row.database?.source?.name, row.action?.source?.table?.logical].filter(Boolean).join(' · ') },
        { key: 'target', title: 'Target table', render: (row) => [row.database?.target?.name, row.action?.target?.table?.logical].filter(Boolean).join(' · ') },
        { key: 'compared', title: 'Columns compared', isNum: true, render: (row) => comparedCountOf(row) },
        { key: 'problem', title: 'To put right', isNoWrap: true, render: (row) => (errorCountOf(row) ? <StatusChip status="error" label={t('{count} to put right', { count: errorCountOf(row) })} /> : '') },
        { key: 'last', title: 'Last run', isNoWrap: true, render: (row) => lastRunText(row) },
        { key: 'timeUpdated', title: 'Changed', isNoWrap: true, render: (row) => <TimeText value={row.timeUpdated} /> },
        { key: 'more', title: '', isTight: true, render: (row) => <RowActions slotList={[{ key: 'more', node: <ComparisonMore ctx={ctx} comparison={row} /> }]} /> },
      ]} />
  );
}

const KEPT_EMPTY = 'No result kept yet. Run a comparison, then keep what it found.';

function ResultTable({ ctx, resultList, empty = KEPT_EMPTY }) {
  return (
    <DataTable tableId="plugin-table-compare-result" rowList={resultList} rowKey={(row) => row.id} onRowClick={(row) => ctx.go('result', row.id)} empty={empty}
      columnList={[
        { key: 'name', title: 'Result', render: (row) => <NameCell name={row.name} isWrapAllowed /> },
        { key: 'state', title: 'State', isNoWrap: true, render: (row) => <StatusChip status={STATE_STATUS[row.state] ?? 'pending'} label={STATE_LABEL[row.state] ?? row.state} /> },
        { key: 'table', title: 'Tables', render: (row) => [row.table?.source?.logical, row.table?.target?.logical].filter(Boolean).join(' → ') },
        { key: 'found', title: 'What it found', render: (row) => (row.state === 'failed' ? '' : row.isClean ? t('every row the same') : resultSummaryText(row, t)) },
        { key: 'timeStart', title: 'Run', isNoWrap: true, render: (row) => <TimeText value={row.timeStart} /> },
        { key: 'more', title: '', isTight: true, render: (row) => <RowActions slotList={[{ key: 'more', node: (
          <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]} onChoose={() => store.dialogOpen('plugin-compare-result-remove', { ctx, result: row })} />
        ) }]} /> },
      ]} />
  );
}

const CompareHome = observer(function CompareHome({ ctx }) {
  const home = useHome(ctx);
  const comparisonList = home?.comparisonList ?? [];
  const keptList = (home?.resultList ?? []).filter((one) => one.isKept);
  const actionList = inputActionList();
  return (
    <Page kind={COMPARE_KIND.plugin} title={t('Table comparison')}
      lead={t('Compare two tables row by row: which rows are in one alone, which are in both and the same, which are in both and differ. A comparison is kept to run again; what a run found can be kept with the comparison as it was, to look at later and to hand on as an Excel workbook.')}
      action={<>
        {actionList.length > 0 && <ActionButton icon={<FileCopyOutlined />} disabled={!home} disabledWhy={t('Reading…')} onClick={() => store.dialogOpen('plugin-compare-from-action', { ctx, comparisonList })}>From a check action…</ActionButton>}
        <ActionButton icon={<AddOutlined />} variant="contained" busyKey="plugin-compare-create" disabled={!home} disabledWhy={t('Reading…')} onClick={() => comparisonNew(ctx, comparisonList)}>New comparison</ActionButton>
        <PluginItemImportButton ctx={ctx} />
      </>}>
      {!home ? <LinearProgress sx={{ mt: 4 }} /> : (
        <>
          {home.error && <Typography color="error" variant="body2" sx={{ mt: 2 }}>{home.error}</Typography>}
          <Section title={t('Comparisons')}><ComparisonTable ctx={ctx} comparisonList={comparisonList} /></Section>
          <Section title={t('Results kept')} lead={t('What a run found, kept with the comparison as it was: each stays until it is removed, whatever becomes of its comparison.')}>
            <ResultTable ctx={ctx} resultList={keptList} />
          </Section>
          <Section title={t('Where it is kept')} lead={t('Everything of this plugin lies in a folder of its own: its comparisons as files, its results with their rows.')}>
            <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{home.instance?.dir}</Typography>
          </Section>
        </>
      )}
    </Page>
  );
});

const ResultListPage = observer(function ResultListPage({ ctx }) {
  const home = useHome(ctx);
  return (
    <Page kind={COMPARE_KIND.result} title={t('Results kept')} lead={t('What a run found, kept with the comparison as it was: each stays until it is removed, whatever becomes of its comparison.')}>
      <Section>{!home ? <LinearProgress /> : <ResultTable ctx={ctx} resultList={home.resultList.filter((one) => one.isKept)} />}</Section>
    </Page>
  );
});

// ---------- a comparison

// one comparison read from the backend, again whenever everything is read again: the comparison | { error }
function useComparison(ctx, id) {
  const [comparison, setComparison] = useState(null);
  useEffect(() => { setComparison(null); }, [id]);
  useEffect(() => {
    let isCurrent = true;
    ctx.call('plugin/table-compare/get', { id }).then((out) => { if (isCurrent) setComparison(out); }).catch((error) => { if (isCurrent) setComparison({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [ctx.host, ctx.instance, id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  return comparison;
}

const ComparisonDetail = observer(function ComparisonDetail({ ctx, id }) {
  const comparison = useComparison(ctx, id);
  const [resultId, setResultId] = useState('');
  useEffect(() => { setResultId(''); }, [id]);
  if (!comparison) return <Page kind={COMPARE_KIND.comparison} title={t(store.graph.get(ctx.pathOf('comparison', id))?.label ?? '…')} lead={t('Reading…')} />;
  if (comparison.error) return <Page kind={COMPARE_KIND.comparison} title={t('Table comparison')} lead={comparison.error} action={<ActionButton onClick={() => ctx.go()}>{t('Table comparison')}</ActionButton>} />;
  const { action, problemList } = comparison;
  const databaseBySide = Object.fromEntries(SIDE_LIST.map((side) => [side, comparison.databaseFound?.[side]?.isFound ? comparison.database[side].id : '']));
  const holder = actionHolderOf({ holder: HOLDER_KEY, host: ctx.host, instance: ctx.instance, id, databaseBySide });
  const open = (name, param = {}) => store.dialogOpen(name, { ...holder.param, ...param });
  const errorCount = errorCountOf(comparison);
  // what is said of the databases: a side with no table yet says that alone (its database is chosen with its table)
  const databaseProblemList = problemList.filter((one) => problemIsOfDatabase(one) && !(one.code === 'database-none' && !action[one.side]?.table));
  const shownId = resultId || comparison.resultLatest?.id || '';
  const sideTile = (side) => {
    const said = action[side] ?? {};
    const found = comparison.databaseFound?.[side];
    const databaseText = !found ? t('No database yet') : found.isFound ? found.name : t('{name} (not here any more)', { name: found.name || found.id });
    return (
      <FactTile key={side} caption={t(side === 'source' ? 'Source table' : 'Target table')} icon={<TableChartOutlined />} tone={side === 'source' ? 'info.main' : 'success.main'}
        main={said.table ? tableLabelOf(said.table) : t('Not chosen yet')}
        sub={[databaseText, said.table ? t('{count} columns', { count: said.table.columnList?.length ?? 0 }) : t('Choose its database and its table'), said.table ? actionFromText(said) : ''].filter(Boolean).join(' · ')}
        onClick={() => open('check-input-action-table', { side })} actionLabel={t('Choose the database and the table')} />
    );
  };
  return (
    <Page kind={COMPARE_KIND.comparison} path={ctx.pathOf('comparison', id)} title={comparisonNameOf(comparison, t)} status={comparisonStatusOf(comparison)}
      lead={comparison.description || t('Every row of the source table is looked for in the target table and the two are held together, column by column; the rows of the target no row of the source found are said too.')}
      action={<>
        <ActionButton icon={<PlayArrowOutlined />} variant="contained" busyKey="plugin-compare-run" disabled={errorCount > 0} disabledWhy={t('It cannot be run yet: put right what its sections say first.')}
          onClick={() => comparisonRun(ctx, id).then((out) => { if (out?.id) setResultId(out.id); })}>Run</ActionButton>
        <PluginItemExportButton ctx={ctx} what="comparison" id={id} name={comparisonNameOf(comparison, t)} />
        <ComparisonMore ctx={ctx} comparison={comparison} />
      </>}>
      <Section title={t('Basics')} lead={t('The two tables compared, each read from a database of this tool. A table is a description copied in once (its columns, the option sets they use); its rows are read when the comparison runs.')}
        action={<ActionButton icon={<StorageOutlined />} onClick={() => store.dialogOpen('plugin-compare-database', { ctx, comparison })}>{t('Databases…')}</ActionButton>}>
        {databaseProblemList.length > 0 && (
          <Stack spacing={0.5} sx={{ mb: 1.25 }}>
            {databaseProblemList.map((one, index) => <Alert key={index} severity={one.code === 'database-none' ? 'warning' : 'error'} sx={{ py: 0 }}>{databaseProblemText(one, t)}</Alert>)}
          </Stack>
        )}
        <ProblemLines problemList={problemListOfPart(problemList, 'table')} />
        <FactTileGrid columnCount={2}>{SIDE_LIST.map(sideTile)}</FactTileGrid>
        <ActionColumnButtons action={action} holder={holder} />
      </Section>
      <ActionRowSection action={action} problemList={problemList} holder={holder} />
      <ActionIdentifySection action={action} problemList={problemList} holder={holder} />
      <ActionRuleSection action={action} problemList={problemList} holder={holder} tableId="plugin-table-compare-rule" />
      <Section title={t('What the last run found')} lead={t('Every run leaves its result here until the next one replaces it. Keep the ones worth keeping: a result kept holds the comparison as it was, and stays.')}>
        <ResultView ctx={ctx} resultId={shownId} />
      </Section>
      {comparison.resultKeptList?.length > 0 && (
        <Section title={t('Results kept')}><ResultTable ctx={ctx} resultList={comparison.resultKeptList} /></Section>
      )}
    </Page>
  );
});

// ---------- a result kept

const ResultPage = observer(function ResultPage({ ctx, id }) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    let isCurrent = true;
    setResult(null);
    ctx.call('plugin/table-compare/result/get', { id }).then((out) => { if (isCurrent) setResult(out); }).catch((error) => { if (isCurrent) setResult({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [ctx.host, ctx.instance, id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!result) return <Page kind={COMPARE_KIND.result} title={t(store.graph.get(ctx.pathOf('result', id))?.label ?? '…')} lead={t('Reading…')} />;
  if (result.error) return <Page kind={COMPARE_KIND.result} title={t('Result')} lead={result.error} action={<ActionButton onClick={() => ctx.go('result')}>{t('Results kept')}</ActionButton>} />;
  const ruleList = result.spec?.columnList ?? [];
  return (
    <Page kind={COMPARE_KIND.result} path={ctx.pathOf('result', id)} title={result.name}
      lead={t('What a run of {name} found, kept with the comparison as it was then. Read only: it follows nothing, whatever becomes of the comparison or of the databases.', { name: comparisonNameOf(result.comparison ?? {}, t) })}
      action={<ActionButton icon={<DeleteOutline />} onClick={() => store.dialogOpen('plugin-compare-result-remove', { ctx, result })}>Remove…</ActionButton>}>
      <Section title={t('What it found')}><ResultView ctx={ctx} resultId={id} isKeptPage /></Section>
      <Section title={t('The comparison as it was')} lead={t('The column rules the run compared by. The whole of the comparison (its tables, the rows compared, every rule) is a sheet of the Excel workbook of this result.')}>
        <DataTable rowList={ruleList} rowKey={(row) => row.id} empty="No column was compared: a row was only looked for in the other table."
          columnList={[
            { key: 'source', title: 'Column of the source', render: (row) => row.source ?? '' },
            { key: 'target', title: 'Column of the target', render: (row) => row.target ?? '' },
            { key: 'label', title: 'How compared', render: (row) => t(row.label ?? '') },
          ]} />
      </Section>
    </Page>
  );
});

// ---------- the forms

// the name of a comparison and what it is for
function ComparisonEdit({ ctx, comparison, onClose }) {
  const [form, setForm] = useState({ name: comparison.name ?? '', description: comparison.description ?? '' });
  return (
    <FormDialog title={t('Name and description')} actionLabel={t('Save')} busyKey="plugin-compare-save" onClose={onClose}
      onAction={() => comparisonSave(ctx, comparison.id, { name: form.name.trim(), description: form.description })}>
      <FormStack>
        <TextField label={t('Name')} value={form.name} autoFocus onChange={(event) => setForm({ ...form, name: event.target.value })} helperText={t('Left empty, it is shown by its two tables.')} slotProps={{ inputLabel: { shrink: true } }} />
        <TextField label={t('Description')} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} multiline minRows={2} />
      </FormStack>
    </FormDialog>
  );
}

// the database each side is read from: changed without choosing the table again (the same table in another database)
const ComparisonDatabase = observer(function ComparisonDatabase({ ctx, comparison, onClose }) {
  const [home, setHome] = useState(null);
  const [choice, setChoice] = useState({ source: comparison.database?.source?.id ?? '', target: comparison.database?.target?.id ?? '' });
  useEffect(() => { ctx.call('plugin/table-compare/home').then(setHome).catch(() => setHome({ databaseList: [] })); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const isGone = (side) => Boolean(choice[side]) && Boolean(home) && !home.databaseList.some((one) => one.id === choice[side]);
  const why = SIDE_LIST.some(isGone) ? t('A database chosen is not here any more: choose another.') : '';
  return (
    <FormDialog title={t('The databases of the comparison')} actionLabel={t('Save')} busyKey="plugin-compare-save" isDisabled={!home || Boolean(why)} actionWhy={why || t('Reading…')} onClose={onClose}
      lead={t('The database each table is read from when the comparison runs. The tables stay as they are: the same table is then read from another database.')}
      onAction={() => comparisonSave(ctx, comparison.id, { database: Object.fromEntries(SIDE_LIST.map((side) => [side, choice[side] ? { type: 'database', id: choice[side] } : null])) })}>
      <FormStack>
        {SIDE_LIST.map((side) => (
          <SelectField key={side} label={t(side === 'source' ? 'Database of the source table' : 'Database of the target table')} value={choice[side]} emptyLabel={t('None yet')}
            onChange={(value) => setChoice({ ...choice, [side]: value })} optionList={pluginDatabaseOptionList(home?.databaseList, comparison.database?.[side])} />
        ))}
      </FormStack>
      <Typography variant="body2" color="warning.main" sx={{ minHeight: 20 }}>{why}</Typography>
    </FormDialog>
  );
});

function ComparisonRemove({ ctx, comparison, onClose }) {
  const keptCount = comparison.resultKeptList?.length ?? 0;
  return (
    <FormDialog title={t('Remove {name}?', { name: comparisonNameOf(comparison, t) })} actionLabel={t('Remove')} actionColor="error" actionIcon={<DeleteOutline />} busyKey="plugin-compare-remove"
      onAction={() => comparisonRemove(ctx, comparison.id)} onClose={onClose} lead={t('Its file is taken away for good, with what its last run found.')}>
      {keptCount > 0 && <Typography variant="body2">{t('Its {count} results kept stay: each holds the comparison as it was.', { count: keptCount })}</Typography>}
    </FormDialog>
  );
}

// a comparison made from a check action of the workspace: the action taken in as it is, once (nothing follows it afterwards)
const ComparisonFromAction = observer(function ComparisonFromAction({ ctx, comparisonList, onClose }) {
  const actionList = inputActionList();
  const [chosen, setChosen] = useState(actionList[0]?.id ?? '');
  const make = () => store.run('plugin-compare-create', async () => {
    const found = await store.call('check-input/resource/get', { kind: 'action', id: chosen });
    const { check, source, target, filter, targetFilter, identify, columnList, batchSize } = found.resource;
    return { name: found.resource.name ?? '', action: { check, source, target, filter, targetFilter, identify, columnList, batchSize } };
  }).then((out) => (out ? comparisonNew(ctx, comparisonList, { action: Object.fromEntries(Object.entries(out.action).filter(([, value]) => value !== undefined)) }, out.name) : null));
  return (
    <FormDialog title={t('A comparison from a check action')} actionLabel={t('Make the comparison')} actionIcon={<FileCopyOutlined />} busyKey="plugin-compare-create" isDisabled={!chosen} actionWhy={t('Choose a check action.')}
      onAction={make} onClose={onClose}
      lead={t('A row comparison written as a check action is copied into a new comparison, once: its two tables, the rows compared, how a row finds its row, its column rules. Then choose the database of each side.')}>
      <FormStack>
        <SelectField label={t('Check action')} value={chosen} onChange={setChosen} isSearchable optionList={actionList.map((one) => ({ value: one.id, label: one.nameShown || one.name || one.id }))} />
      </FormStack>
    </FormDialog>
  );
});

export const comparePageDialogs = {
  'plugin-compare-edit': ComparisonEdit, 'plugin-compare-database': ComparisonDatabase, 'plugin-compare-remove': ComparisonRemove, 'plugin-compare-from-action': ComparisonFromAction,
};

// the page of a path of the plugin: what stands after its instance (partList)
export const CompareView = observer(function CompareView({ ctx, partList }) {
  const [kind, id] = partList;
  if (kind === 'comparison' && id) return <ComparisonDetail ctx={ctx} id={id} />;
  if (kind === 'result') return id ? <ResultPage ctx={ctx} id={id} /> : <ResultListPage ctx={ctx} />;
  return <CompareHome ctx={ctx} />;
});
