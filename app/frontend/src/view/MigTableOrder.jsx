// The migration order of the tables of a database (doc/dmt_core_database.md#the-migration-order-of-tables):
// in which order its tables can be migrated, told from their lookups. Computed from what was read (a
// scan result, or the active reading), of every table or of those of a table scope; nothing is read
// from the database. Planning one is an action of the database (a message, database.order); each
// result is kept under the database and has a page of its own.
//
//   TableOrderSection   the orders of a database, on its page, with the button planning one
//   TableOrderDetail    the page of one: what it was computed from, its scenes (the levels left to
//                       right, a cycle with the lookups deferred), its tables in order, its cycles,
//                       the lookups deferred, the tables looked up from outside
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import RouteOutlined from '@mui/icons-material/RouteOutlined';
import { ActionButton, DataTable, Empty, FormDialog, KeyValue, NameCell, Page, PartCard, ResourceLink, RowActions, Section, SelectField, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { CardColumns } from '@wwf971/react-comp-misc/mui/CardColumns.jsx';
import { NameField, nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { DiagramScenes } from '../diagram/DiagramHost.jsx';
import { tableOrderNarrow, tableOrderProviderBuild } from '../graph/mig-table-order-scenes.js';
import { ScopeViewChip, useScopeSelect } from '../scope/ScopeViewChip.jsx';
import { SCOPE_VIEW_ENTRY, scopeViewRead, scopeViewWrite } from '../scope/scope-view.js';
import { uiState } from '../ui-state.js';
import { PluginActionMenu } from '../plugins/index.jsx';
import { ScopeRefField } from '../scope/ScopeRefField.jsx';
import { store } from '../store.js';
import { language, t } from '../i18n.js';
import { act } from './dialog-act.js';

export const tableOrderPathOf = (database, id) => `/database/${database}/order/${id}`;
const TIME_SAMPLE = '0000-00-00 00:00:00 +00';

// what an order was computed from, in a few words
const fromText = (from) => (from?.kind === 'canvas' ? from.name : t('the active reading'));

// ---------- the orders of a database, on its page

export const TableOrderSection = observer(function TableOrderSection({ id }) {
  const [data, setData] = useState(null);
  const load = useCallback(() => store.call('database/order/list', { id }).then(setData).catch(() => setData({ orderList: [], canvasList: [] })), [id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const orderList = data?.orderList ?? [];
  return (
    <Section title={t('Migration order')}
      lead={t('In which order the tables can be migrated: a table after every table its columns look up. Computed from what was read, of every table or of those of a table scope; the tables looking each other up are found as cycles, with the lookups to write in a second pass.')}
      action={<ActionButton icon={<RouteOutlined />} busyKey={`order:${id}`} onClick={() => store.dialogOpen('table-order-run', { database: id })}>Plan the order…</ActionButton>}>
      <Box sx={{ maxHeight: 320, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        <DataTable tableId="table-order" rowList={orderList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)}
          empty="No migration order planned yet."
          columnList={[
            { key: 'name', title: 'Migration order', render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'from', title: 'Computed from', render: (row) => <TwoLine main={fromText(row.from)} sub={row.scope ? t('the scope {name}', { name: row.scope.text ?? row.scope.name }) : t('every table read')} /> },
            { key: 'table', title: 'Tables', isNum: true, widthSample: '0000', render: (row) => row.count?.table ?? '' },
            { key: 'level', title: 'Levels', isNum: true, render: (row) => row.count?.level ?? '' },
            { key: 'cycle', title: 'Cycles', isNoWrap: true, render: (row) => (row.count?.cycle ? <StatusChip status="warning" label={t('{count} cycles', { count: row.count.cycle })} /> : <Typography component="span" variant="inherit" color="text.secondary">{t('none')}</Typography>) },
            { key: 'time', title: 'Planned', isNoWrap: true, widthSample: TIME_SAMPLE, render: (row) => <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>{timeShort(row.time)}</Box> },
            { key: 'do', title: '', isNoWrap: true, render: (row) => (
              <RowActions slotList={[{ key: 'remove', node: (
                <Tooltip title={t('Remove…')} disableInteractive>
                  <IconButton size="small" onClick={() => store.dialogOpen('table-order-remove', { database: id, id: row.id, name: row.name })}><DeleteOutline sx={{ fontSize: 18 }} /></IconButton>
                </Tooltip>) }]} />) },
          ]} />
      </Box>
    </Section>
  );
});

// ---------- planning one: what it is computed from

const TableOrderRun = observer(function TableOrderRun({ database, onClose }) {
  const [data, setData] = useState(null);
  const [form, setForm] = useState({ canvas: '', scope: null, name: '' });
  useEffect(() => {
    Promise.all([store.call('database/order/list', { id: database }), store.call('scope/list', { holder: database })])
      .then(([order, scope]) => setData({ ...order, holderList: [{ holder: database, label: scope.holder?.name ?? '', scopeList: scope.scopeList }] }))
      .catch((error) => setData({ error: error.message, orderList: [], canvasList: [], holderList: [] }));
  }, [database]);
  const path = `/database/${database}`;
  const placeholder = nameDefault('Migration order', data?.orderList ?? []);
  const run = () => act(`order:${database}`, async () => {
    const reply = await store.messageSend('database.order', path, { canvas: form.canvas, name: form.name.trim() || placeholder, ...(form.scope ? { scope: form.scope } : {}) }, 'Plan the migration order of the tables');
    if (reply?.status === 'error') throw new Error(reply.content?.[0]?.text ?? t('The order could not be planned.'));
    return reply;
  }, { go: (reply) => reply?.content?.find((one) => one.name === 'resource-link')?.data?.path });
  return (
    <FormDialog title={t('Plan the migration order of the tables')} busyKey={`order:${database}`} actionLabel={t('Plan the order')} isDisabled={!data || Boolean(data.error)} onClose={onClose}
      lead={t('Nothing is read from the database: the order is told from the lookups of the tables as they were read. A table comes after every table it looks up; tables looking each other up are a cycle, written together with some lookups deferred.')}
      onAction={run}>
      {data?.error && <Alert severity="error">{data.error}</Alert>}
      <NameField value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={placeholder} autoFocus={false} />
      <SelectField label={t('Computed from')} value={form.canvas} onChange={(canvas) => setForm({ ...form, canvas })} emptyLabel={t('the active reading: every table as read last')}
        optionList={(data?.canvasList ?? []).map((one) => ({ value: one.id, label: t('{name}: {count} tables, read {time}', { name: t(one.name), count: one.tableCount, time: timeShort(one.time) }) }))} />
      <ScopeRefField label={t('Tables')} type="table" value={form.scope} onChange={(scope) => setForm({ ...form, scope })} holderList={data?.holderList ?? []} emptyLabel={t('every table read')}
        helperText={t('A table scope of the database, the whole of it or groups of it: made on its page, under Scopes.')} />
      <Typography variant="body2" color="text.secondary">{t('A lookup to a table left out orders nothing: that table is taken to be there already.')}</Typography>
    </FormDialog>
  );
});

function TableOrderRemove({ database, id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the migration order {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="table-order-remove" onClose={onClose}
      lead={t('Only this result goes: it is computed again at any time from what was read.')}
      onAction={() => act('table-order-remove', () => store.call('database/order/remove', { id: database, order: id }), { go: store.path.includes(`/order/${id}`) ? `/database/${database}` : undefined })} />
  );
}

export const tableOrderDialogs = { 'table-order-run': TableOrderRun, 'table-order-remove': TableOrderRemove };

// ---------- the page of one

const LookupList = ({ list }) => (
  <Typography variant="body2" sx={{ fontSize: 12.5 }}>{list.map((one) => `${one.columnName || one.column} → ${one.target}`).join(', ')}</Typography>
);

// The tables of an order narrowed by a table scope of its database (doc/dmt_core_scope.md#narrowing-a-view):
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

export const TableOrderDetail = observer(function TableOrderDetail({ database, id }) {
  const [data, setData] = useState(null);
  const path = tableOrderPathOf(database, id);
  const load = useCallback(() => store.call('database/order/get', { id: database, order: id }).then(setData).catch((error) => setData({ error: error.message })), [database, id]);
  useEffect(() => { setData(null); }, [database, id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const order = data?.order;
  // narrowed by a table scope of the database, in its scenes
  const [selected, setSelected] = useState(null);
  useEffect(() => { setSelected(null); }, [database, id]);
  const onSelected = useCallback((orderId, next) => setSelected(next), []);
  const [scopeList, setScopeList] = useState([]);
  useEffect(() => { store.call('scope/list', { holder: database }).then((out) => setScopeList(out.scopeList ?? [])).catch(() => setScopeList([])); }, [database, store.refreshCount]);
  const provider = useMemo(() => {
    if (!order) return null;
    const logicalSet = selected?.logicalSet ?? null;
    return tableOrderProviderBuild(tableOrderNarrow(order.result, logicalSet), { word: t, title: order.name, signature: JSON.stringify([id, order.time, order.name, language.code, logicalSet ? [...logicalSet].sort() : '*']),
      act: { tableOpen: (logical) => store.dialogOpen('table-detail', { database, table: logical }) } });
  }, [order, id, database, selected]);
  const barTrailing = useCallback(() => (order
    ? <OrderScopeChip database={database} databaseName={data?.database?.name ?? ''} orderId={id} scopeList={scopeList} logicalList={order.result.tableList.map((one) => one.logical)} onSelected={onSelected} />
    : null), [order, database, data, id, scopeList, onSelected]);
  if (!data) return <Page kind="table-order" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="table-order" title={id} lead={data.error} />;
  const { result } = order;
  const count = result.count;
  // the lists of the page follow the scope its diagram is narrowed by: one chip for the page
  const keptSet = selected?.logicalSet ?? null;
  const isKept = (logical) => !keptSet || keptSet.has(logical);
  const cycleList = result.groupList.filter((one) => one.isCycle && one.tableList.some(isKept));
  const selfList = result.groupList.filter((one) => !one.isCycle && one.isSelf && isKept(one.tableList[0]));
  const tableRowList = result.tableList.filter((one) => isKept(one.logical));
  const narrowedText = keptSet ? t('{count} of {total} shown: narrowed by the scope chosen in the bar of the diagram above.', { count: tableRowList.length, total: result.tableList.length }) : '';
  const nameOf = (logical) => result.tableList.find((one) => one.logical === logical)?.name || logical;
  return (
    <Page kind="table-order" path={path} title={order.name} isExample={data.database.isExample} isWide
      badge={<>
        <Chip label={t('{count} tables', { count: count.table })} />
        <Chip label={t('{count} levels', { count: count.level })} />
        {count.cycle ? <StatusChip status="warning" label={t('{count} cycles', { count: count.cycle })} /> : <StatusChip status="done" label={t('no cycle')} />}
      </>}
      lead={result.isOrdered
        ? t('The tables can be migrated in a plain order: level by level, each table after every table it looks up.')
        : t('Some tables look each other up: within such a cycle no table can come first with every lookup written, so the lookups marked deferred are written in a second pass, once the rows of the whole cycle exist.')}
      action={<>
        <PluginActionMenu resource="table-order" slot="order" context={{ database, order: id, name: order.name }} label="Download the migration order" icon={<FileDownloadOutlined fontSize="small" />} />
        <ActionButton icon={<DeleteOutline />} color="error" onClick={() => store.dialogOpen('table-order-remove', { database, id, name: order.name })}>{t('Remove')}</ActionButton>
      </>}>
      {(order.warningList ?? []).map((text) => <Alert key={text} severity="warning" sx={{ mt: 2 }}>{text}</Alert>)}
      <CardColumns minWidth={340} sx={{ mt: 3.5 }}>
        <PartCard title="Computed from">
          <KeyValue item={[
            ['Database', <ResourceLink key="database" path={`/database/${database}`} />],
            ['Reading', order.from?.kind === 'canvas' ? <ResourceLink key="canvas" path={`/database/${database}/canvas/${order.from.canvas}`} /> : t('the active reading: every table as read last')],
            ['Read', order.from?.timeRead ? timeShort(order.from.timeRead) : ''],
            ['Tables', order.scope ? <Box key="scope" sx={{ minWidth: 0 }}><ResourceLink path={order.scope.path} />
              <Typography variant="caption" color="text.secondary" component="div">{[order.scope.groupNameList?.length ? order.scope.text : '', t('{count} of its {total} items found', { count: order.scope.itemCount - order.scope.missingCount, total: order.scope.itemCount })].filter(Boolean).join(' · ')}</Typography></Box> : t('every table read')],
            ['Planned', timeShort(order.time)],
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
          <Box sx={{ height: 560 }}><DiagramScenes provider={provider} height={560} title={order.name} barTrailing={barTrailing} /></Box>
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
          <DataTable tableId="table-order-table" rowList={tableRowList} rowKey={(row) => row.logical} empty="No table of the order is in the scope chosen." onRowClick={(row) => store.dialogOpen('table-detail', { database, table: row.logical })}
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
