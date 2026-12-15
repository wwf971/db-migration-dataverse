// The page of one migration order (plugins/mig-order-planning/README.md of the repository): what it was planned
// from (the scan results and the scope its execution took, each held against what is there: found, changed,
// gone), its scenes (the levels left to right, a cycle with the lookups deferred), its tables in order, its
// cycles, the lookups deferred, the tables looked up from outside.
//
//   OrderPage        {the plugin}/order/{id}
//   OrderScopeChip   the tables of an order narrowed by a table scope of a database, in the bar of its scenes
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { ActionButton, ActionMenu, DataTable, Empty, ExportIcon, KeyValue, Page, PartCard, Section, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { CardColumns } from '@wwf971/react-comp-misc/mui/CardColumns.jsx';
import { DiagramScenes } from '../../diagram/DiagramHost.jsx';
import { tableOrderNarrow, tableOrderProviderBuild } from '../../graph/mig-table-order-scenes.js';
import { RefText, originTextOf } from '../../kind/KindParts.jsx';
import { executionGet, itemFileSave } from '../../kind/kind-act.js';
import { ScopeViewChip, useScopeSelect } from '../../scope/ScopeViewChip.jsx';
import { SCOPE_VIEW_ENTRY, scopeViewRead, scopeViewWrite } from '../../scope/scope-view.js';
import { uiState } from '../../ui-state.js';
import { store } from '../../store.js';
import { language, t } from '../../i18n.js';
import { ORDER_KIND, TYPE_SCAN, orderGet, orderPathOf, pluginRef } from './order-act.js';

const LookupList = ({ list }) => (
  <Typography variant="body2" sx={{ fontSize: 12.5 }}>{list.map((one) => `${one.columnName || one.column} → ${one.target}`).join(', ')}</Typography>
);

// The tables of an order narrowed by a table scope of a database (doc/dmt_core_scope.md#narrowing-a-view):
// a chip in the bar of its scenes, remembered per order (scope.viewChosen, order:{database}/{order}), on
// its page and in the overview of the database alike; what the scope keeps is given back (onSelected)
export const OrderScopeChip = observer(function OrderScopeChip({ database, databaseName, orderId, scopeList, logicalList, onSelected }) {
  const view = `order:${database}/${orderId}`;
  const ref = scopeViewRead(uiState.get(SCOPE_VIEW_ENTRY), view);
  const { selected, isLoading } = useScopeSelect(ref, database);
  // while the scope chosen is read, the drawing stays as it was; once read, what it keeps narrows it
  const key = ref ? JSON.stringify([ref, selected ? selected.logicalList?.length ?? -1 : 'reading', selected?.error ?? '']) : '';
  useEffect(() => { if (!ref || selected) onSelected(orderId, ref ? selected : null); }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const countText = selected?.logicalSet ? `${(logicalList ?? []).filter((one) => selected.logicalSet.has(one)).length}/${(logicalList ?? []).length}` : '';
  return (
    <ScopeViewChip type="table" label="Tables" holderList={[{ holder: database, label: databaseName, scopeList, path: `/database/${database}` }]} value={ref} isLoading={isLoading} selected={selected}
      countText={countText} onChange={(next) => uiState.set(SCOPE_VIEW_ENTRY, scopeViewWrite(uiState.get(SCOPE_VIEW_ENTRY), view, next))} />
  );
});

// what an order was planned from, as its execution names it (each held against what is there); when the execution
// is gone, or the order was loaded from a file, as the order itself says it: names, followed nowhere
function takenListOf(order, execution) {
  if (execution) return { scanList: execution.inputList.filter((one) => one.name === 'scan'), scope: execution.inputList.find((one) => one.name === 'scope') ?? null, isHeld: true };
  const said = (one, type) => ({ ref: { resource: one.heldBy ?? {}, item: one.item, name: one.name, type, ...(one.version ? { version: one.version } : {}) } });
  return { scanList: (order.source?.scanList ?? []).map((one) => said(one, TYPE_SCAN)), scope: order.scope?.item ? said({ ...order.scope, name: order.scope.text ?? order.scope.name }, 'dmt.table-scope/1') : null, isHeld: false };
}

export const OrderPage = observer(function OrderPage({ id }) {
  const [data, setData] = useState(null);
  const path = orderPathOf(id);
  const load = useCallback(() => orderGet(id)
    .then(async (out) => ({ ...out, execution: out.item.origin?.by === 'execution' && out.item.isOriginThere !== false ? await executionGet(pluginRef, out.item.origin.execution).catch(() => null) : null }))
    .then(setData).catch((error) => setData({ error: error.message })), [id]);
  useEffect(() => { setData(null); }, [id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const order = data?.order;
  const name = data?.item?.name ?? '';
  // the database the order is of, when it was planned from what one database holds and that database is here:
  // its tables are opened from the lists, and its table scopes narrow the scenes
  const heldBy = order?.source?.heldBy;
  const database = heldBy?.kind === 'database' && store.graph.get(`/database/${heldBy.id}`) ? heldBy.id : '';
  const [selected, setSelected] = useState(null);
  useEffect(() => { setSelected(null); }, [id]);
  const onSelected = useCallback((orderId, next) => setSelected(next), []);
  const [scopeList, setScopeList] = useState([]);
  useEffect(() => {
    if (!database) { setScopeList([]); return; }
    store.call('scope/list', { holder: database }).then((out) => setScopeList(out.scopeList ?? [])).catch(() => setScopeList([]));
  }, [database, store.refreshCount]);
  const tableOpen = database ? (logical) => store.dialogOpen('table-detail', { database, table: logical }) : undefined;
  const provider = useMemo(() => {
    if (!order) return null;
    const logicalSet = selected?.logicalSet ?? null;
    return tableOrderProviderBuild(tableOrderNarrow(order.result, logicalSet), { word: t, title: name, signature: JSON.stringify([id, order.time, name, language.code, logicalSet ? [...logicalSet].sort() : '*']),
      act: { tableOpen: tableOpen ?? (() => {}) } });
  }, [order, id, name, database, selected]); // eslint-disable-line react-hooks/exhaustive-deps
  const barTrailing = useCallback(() => (order && database
    ? <OrderScopeChip database={database} databaseName={heldBy?.name ?? ''} orderId={id} scopeList={scopeList} logicalList={order.result.tableList.map((one) => one.logical)} onSelected={onSelected} />
    : null), [order, database, id, scopeList, onSelected]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return <Page kind={ORDER_KIND.order} title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind={ORDER_KIND.order} title={id} lead={data.error} />;
  const { result } = order;
  const count = result.count;
  const taken = takenListOf(order, data.execution);
  // the lists of the page follow the scope its diagram is narrowed by: one chip for the page
  const keptSet = selected?.logicalSet ?? null;
  const isKept = (logical) => !keptSet || keptSet.has(logical);
  const cycleList = result.groupList.filter((one) => one.isCycle && one.tableList.some(isKept));
  const selfList = result.groupList.filter((one) => !one.isCycle && one.isSelf && isKept(one.tableList[0]));
  const tableRowList = result.tableList.filter((one) => isKept(one.logical));
  const narrowedText = keptSet ? t('{count} of {total} shown: narrowed by the scope chosen in the bar of the diagram above.', { count: tableRowList.length, total: result.tableList.length }) : '';
  const nameOf = (logical) => result.tableList.find((one) => one.logical === logical)?.name || logical;
  const scopeSaid = order.scope;
  return (
    <Page kind={ORDER_KIND.order} path={path} title={name} isWide
      badge={<>
        <Chip label={t('{count} tables', { count: count.table })} />
        <Chip label={t('{count} levels', { count: count.level })} />
        {count.cycle ? <StatusChip status="warning" label={t('{count} cycles', { count: count.cycle })} /> : <StatusChip status="done" label={t('no cycle')} />}
      </>}
      lead={result.isOrdered
        ? t('The tables can be migrated in a plain order: level by level, each table after every table it looks up.')
        : t('Some tables look each other up: within such a cycle no table can come first with every lookup written, so the lookups marked deferred are written in a second pass, once the rows of the whole cycle exist.')}
      action={<>
        <ActionMenu label="Download the migration order" icon={<FileDownloadOutlined fontSize="small" />} itemList={[
          { id: 'workbook', label: 'Export as Excel…', icon: <ExportIcon fontSize="small" /> },
          { id: 'file', label: 'Save as a file, to load again…', icon: <SaveAltOutlined fontSize="small" /> },
        ]} onChoose={(chosen) => {
          if (chosen.id === 'workbook') store.dialogOpen('order-workbook', { id, name });
          if (chosen.id === 'file') store.run(`kind-item-file:${id}`, () => itemFileSave(pluginRef, id, name));
        }} />
        <ActionButton icon={<DeleteOutline />} color="error" onClick={() => store.dialogOpen('order-remove', { id, name })}>{t('Remove')}</ActionButton>
      </>}>
      {(order.warningList ?? []).map((text) => <Alert key={text} severity="warning" sx={{ mt: 2 }}>{text}</Alert>)}
      <CardColumns minWidth={340} sx={{ mt: 3.5 }}>
        <PartCard title="Planned from">
          <KeyValue item={[
            ['Scan results', <Box key="scan" sx={{ display: 'flex', flexDirection: 'column', gap: 0.25, minWidth: 0 }}>{taken.scanList.map((one, index) => <RefText key={index} said={one} owner={pluginRef} />)}</Box>],
            ['Read', order.source?.timeRead ? timeShort(order.source.timeRead) : ''],
            ['Tables', scopeSaid ? <Box key="scope" sx={{ minWidth: 0 }}>{taken.scope ? <RefText said={{ ...taken.scope, ref: { ...taken.scope.ref, name: scopeSaid.text ?? scopeSaid.name } }} /> : (scopeSaid.text ?? scopeSaid.name)}
              <Typography variant="caption" color="text.secondary" component="div">{t('{count} of its {total} items found', { count: scopeSaid.itemCount - scopeSaid.missingCount, total: scopeSaid.itemCount })}</Typography></Box> : t('every table read')],
            ['Planned', timeShort(order.time)],
            ['How it came to be', originTextOf(data.item)],
          ]} />
        </PartCard>
        <PartCard title="What it found">
          <KeyValue item={[
            ['Tables', count.table], ['Levels', count.level], ['Lookups between them', count.edge],
            ['Cycles', count.cycle ? t('{count} ({tables} tables)', { count: count.cycle, tables: count.cycleTable }) : t('none')],
            ['Tables looking themselves up', count.self], ['Lookups deferred', count.deferred], ['Tables looked up from outside', count.external],
          ]} />
        </PartCard>
      </CardColumns>
      {provider && (
        <Section title={t('The order in scenes')}
          lead={t('A block per level, in the order they are migrated in: the tables of one level wait for nothing of their own level, so they go in any order, or side by side. The view With lookups draws what each table waits for; the view Swimlanes stands the levels top to bottom, a line from each table to what it looks up above it, a cycle a group of its own; the view Matrix gives a row and a column to each table, a dot where one looks up another. A cycle opens its tables with the lookups between them, the deferred ones dashed.')}>
          <Box sx={{ height: 560 }}><DiagramScenes provider={provider} height={560} title={name} barTrailing={barTrailing} /></Box>
        </Section>
      )}
      {cycleList.length > 0 && (
        <Section title={t('Cycles')} lead={t('Tables that reach each other along lookups. Each is written in the order given, without the lookups deferred; those are written once every row of the cycle exists. A lookup that may be empty is deferred rather than one that must be filled.')}>
          <DataTable rowList={cycleList} rowKey={(row) => row.id}
            columnList={[
              { key: 'level', title: 'Level', isNum: true, render: (row) => row.level + 1 },
              { key: 'table', title: 'Tables, in the order written', render: (row) => <Typography variant="body2" sx={{ fontSize: 13 }}>{row.tableList.map((logical, index) => `${index + 1}. ${nameOf(logical)}`).join('   ')}</Typography> },
              { key: 'defer', title: 'Lookups deferred', render: (row) => <LookupList list={row.deferList.map((one) => ({ ...one, columnName: `${nameOf(one.table)}.${one.columnName || one.column}${one.isRequired ? ` (${t('required')})` : ''}`, target: nameOf(one.target) }))} /> },
            ]} />
        </Section>
      )}
      <Section title={t('Tables in order')} lead={t('Every table with its level, what it looks up among the tables ordered and what looks it up. A table looking itself up (a parent of the same table) orders nothing between tables: its own lookup is deferred.')}>
        <Box sx={{ maxHeight: 520, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          {narrowedText && <Typography variant="caption" color="primary.main" component="div" sx={{ mb: 0.75 }}>{narrowedText}</Typography>}
          <DataTable tableId="table-order-table" rowList={tableRowList} rowKey={(row) => row.logical} empty="No table of the order is in the scope chosen." onRowClick={tableOpen ? (row) => tableOpen(row.logical) : undefined}
            columnList={[
              { key: 'order', title: '#', isNum: true, widthSample: '0000' },
              { key: 'table', title: 'Table', render: (row) => <TwoLine main={row.name || row.logical} sub={row.name ? row.logical : ''} /> },
              { key: 'level', title: 'Level', isNum: true, render: (row) => row.level + 1 },
              { key: 'lookupCount', title: 'Tables looked up', isNum: true },
              { key: 'lookedUpCount', title: 'Looked up by', isNum: true },
              { key: 'mark', title: 'Marks', render: (row) => (
                <Stack direction="row" spacing={0.5}>
                  {row.isInCycle && <StatusChip status="warning" label={t('in a cycle')} />}
                  {row.isSelf && <StatusChip label={t('looks itself up')} />}
                  {row.isIntersect && <StatusChip label={t('N:N')} />}
                </Stack>) },
            ]} />
        </Box>
      </Section>
      {selfList.length > 0 && (
        <Section title={t('Tables looking themselves up')} lead={t('A column of the table refers to rows of the same table. The rows are written first without it, then the column is written.')}>
          <DataTable rowList={selfList} rowKey={(row) => row.id}
            columnList={[
              { key: 'table', title: 'Table', render: (row) => <TwoLine main={nameOf(row.tableList[0])} sub={row.tableList[0]} /> },
              { key: 'defer', title: 'Lookups deferred', render: (row) => <LookupList list={row.deferList.map((one) => ({ ...one, target: nameOf(one.target) }))} /> },
            ]} />
        </Section>
      )}
      <Section title={t('Looked up from outside')} lead={t('Tables the tables ordered look up that are not among them: taken to be there already (the users of the platform, a table left out of the scope).')}>
        {result.externalList.length === 0 ? <Empty>{t('Every table looked up is among the tables ordered.')}</Empty> : (
          <Box sx={{ maxHeight: 280, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
            <DataTable rowList={result.externalList} rowKey={(row) => row.logical}
              columnList={[
                { key: 'table', title: 'Table', render: (row) => <TwoLine main={row.name || row.logical} sub={row.name ? row.logical : ''} /> },
                { key: 'by', title: 'Looked up by', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.byList.slice(0, 12).map(nameOf).join(', ')}{row.byList.length > 12 ? ` ${t('and {count} more', { count: row.byList.length - 12 })}` : ''}</Typography> },
              ]} />
          </Box>
        )}
      </Section>
    </Page>
  );
});
