// Databases (doc/dmt_impl_ui.md#the-page-of-a-database, doc/dmt_core_database.md): database instances.
// The page of one says what it is (its API system, its connections, the migration schemas it is the
// source or the target of: a role of the schema, not of the database) and what was
// read from it: the names of its tables and its option sets as tags under a search, its main
// canvas, and its scans and canvases as a table; then its scopes (scope/ScopeSection.jsx) and the
// migration orders computed for it (TableOrder.jsx). Nothing is read from the database by opening the
// page: reading is an action, and everything read says when it was.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { CardColumns } from '../components/CardColumns.jsx';
import { PluginActionMenu } from '../plugins/index.jsx';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ArrowDropDown from '@mui/icons-material/ArrowDropDown';
import CableOutlined from '@mui/icons-material/CableOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import HistoryOutlined from '@mui/icons-material/HistoryOutlined';
import LayersOutlined from '@mui/icons-material/LayersOutlined';
import OpenInFullOutlined from '@mui/icons-material/OpenInFullOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import PushPin from '@mui/icons-material/PushPin';
import PushPinOutlined from '@mui/icons-material/PushPinOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import { ActionButton, ActionMenu, CellFill, DataTable, Empty, ExampleMark, KeyValue, NameCell, Page, ResourceIcon, ResourceLink, ResourceLinkList, RowActions, Section, SelectField, StatusChip, TwoLine, countPad, timeShort, useInterval } from '../components/index.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { CanvasCover, CanvasLook, canvasPathOf } from './Canvas.jsx';
import { DiagramAttachedSection } from './Diagram.jsx';
import { MessageSection } from './Message.jsx';
import { NameTagSearch } from '../components/NameTag.jsx';
import { ScopeSection } from '../scope/ScopeSection.jsx';
import { TableOrderSection } from './TableOrder.jsx';

const Never = () => <Typography component="span" variant="inherit" color="text.secondary">{t('never')}</Typography>;

// the migration schemas a database is the source or the target of: a role each schema gives it
const schemaListOf = (id) => store.schemaList.filter((one) => one.source?.database === id || one.target?.database === id);
const roleOf = (schema, id) => (schema.source?.database === id && schema.target?.database === id ? 'source and target' : schema.source?.database === id ? 'source' : 'target');

export const DatabaseList = observer(function DatabaseList() {
  return (
    <Page kind="database" title={t('Databases')}
      lead={t('What is migrated from and to. A database speaks one API system, chosen when it is made, and is reached by one or several connections of it: a rehearsal and the production run are the same database, reached otherwise.')}
      action={<ActionButton icon={<AddOutlined />} variant="contained" onClick={() => store.dialogOpen('database-create')}>{t('New database')}</ActionButton>}>
      <Section>
        <DataTable tableId="database" rowList={store.listShown(store.databaseList)} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/database/${row.id}`)} empty={t('No database yet.')}
          columnList={[
            { key: 'name', title: 'Database', isNoWrap: true, render: (row) => <NameCell name={row.name} isExample={row.isExample} /> }, { key: 'api', title: 'API system', isNoWrap: true, render: (row) => <ResourceLink path={`/api/${row.api}`} /> },
            { key: 'schema', title: 'In migration schemas', render: (row) => <ResourceLinkList pathList={schemaListOf(row.id).map((one) => `/mig-schema/${one.id}`)} /> },
            { key: 'connection', title: 'Connections', render: (row) => <ResourceLinkList pathList={(row.connectionList || []).slice(0, 3).map((one) => `/connection/${one}`)} /> },
            { key: 'tableList', title: 'Tables listed', isNum: true, render: (row) => (row.tableList?.time ? row.tableList.count : <Never />) },
            { key: 'timeRead', title: 'Read last', isNoWrap: true, render: (row) => (row.timeRead ? timeShort(row.timeRead) : <Never />) },
          ]} />
      </Section>
    </Page>
  );
});

// a scan with parameters runs with its first (default) choice from its own button; this menu beside
// it runs it with one of the others: a narrow caret, so the button and its menu read as one
const scanParamOtherList = (action) => (action?.paramChoiceList || []).slice(1);
function ScanParamMenu({ action, disabled, onScan }) {
  const otherList = scanParamOtherList(action).map((one, index) => ({ id: String(index), label: one.label, param: one.param }));
  if (!otherList.length) return null;
  return <ActionMenu isNarrow label="Scan with other parameters" icon={<ArrowDropDown sx={{ fontSize: 20 }} />} disabled={disabled} itemList={otherList}
    onChoose={(item) => onScan(action.id, item.param)} />;
}

// the column Read is as wide as a time, whatever its cells hold: never read, a time, a progress
const TIME_SAMPLE = '0000-00-00 00:00:00 +00';

// what a scan running is at, in its cell: as wide as the time it will be replaced by, the count padded
// to the digits of the total, the table read ending in an ellipsis
function ScanProgress({ progress }) {
  return (
    <CellFill>
      <Typography variant="caption" color="text.secondary" component="div" noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>
        {progress.total ? t('{done} of {total}: {table}', { ...progress, done: countPad(progress.done, progress.total) }) : t('Reading…')}
      </Typography>
      <LinearProgress variant={progress.total ? 'determinate' : 'indeterminate'} value={progress.total ? Math.round((100 * progress.done) / progress.total) : undefined} sx={{ mt: 0.5 }} />
    </CellFill>
  );
}

// the scans and the canvases of a database, as one table: what can be read, what it made, when.
// Its buttons stand each in a place of its own (RowActions): remove, make it the main canvas, its
// versions, then the run of the scan, with the caret of its other parameters after it when a scan
// has some, so every run button stands in one line down the table
export const ProductTable = observer(function ProductTable({ id, detail, actionList, progress, onScan, onMain }) {
  const isBusy = actionList.some((action) => Boolean(store.busy[`scan:${id}:${action.id}`]));
  const hasParam = actionList.some((action) => scanParamOtherList(action).length > 0);
  const canvasUserList = (detail.canvasList || []).filter((one) => one.origin === 'user');
  const rowList = [
    ...actionList.map((action) => ({ key: action.id, action, product: action.product, canvas: action.product?.kind === 'canvas' ? action.product : action.canvas ?? null })),
    ...canvasUserList.map((canvas) => ({ key: `canvas:${canvas.id}`, canvas: { ...canvas, count: canvas.tableCount }, product: { kind: 'canvas', ...canvas, count: canvas.tableCount } })),
  ];
  const reason = detail.connection ? '' : 'Reached by no connection yet.';
  return (
    <DataTable tableId="database-scan" rowList={rowList} rowKey={(row) => row.key}
      onRowClick={(row) => { if (row.canvas) store.go(canvasPathOf(id, row.canvas.id)); }}
      columnList={[
        { key: 'name', title: 'What', render: (row) => (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <TwoLine main={<Typography component="span" sx={{ fontSize: 13.5, fontWeight: row.product ? 500 : 400, color: row.product ? 'text.primary' : 'text.secondary' }}>{row.action ? t(row.action.label) : row.canvas.name}</Typography>}
              sub={row.action ? t(row.action.description) : row.canvas.description} />
            {!row.action && row.canvas.isExample && <ExampleMark />}
          </Stack>
        ) },
        { key: 'kind', title: 'Kind', isNoWrap: true, render: (row) => <Typography component="span" variant="inherit" color="text.secondary">{t(row.action ? (row.action.productKind === 'canvas' ? 'Scan, into a canvas' : row.action.productAlso === 'canvas' || row.canvas ? 'Scan, into a list and a canvas' : 'Scan, into a list') : 'Canvas made by hand')}</Typography> },
        { key: 'count', title: 'Count', isNum: true, widthSample: '0000', render: (row) => (row.product ? row.product.count : '') },
        { key: 'time', title: 'Read', isNoWrap: true, widthSample: TIME_SAMPLE, render: (row) => {
          if (isBusy && progress && row.action && progress.action === row.action.id) return <ScanProgress progress={progress} />;
          // digits of one width: every time as wide as the sample, the digits in line down the column
          return row.product?.time ? <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>{timeShort(row.product.time)}</Box> : row.product ? '' : <Never />;
        } },
        { key: 'versionCount', title: 'Versions', isNum: true, render: (row) => row.product?.versionCount ?? '' },
        { key: 'do', title: '', isNoWrap: true, render: (row) => (
          <RowActions slotList={[
            { key: 'remove', node: row.canvas && (
              <Tooltip title={t('Remove…')} disableInteractive>
                <IconButton size="small" onClick={() => store.dialogOpen('canvas-remove', { database: id, id: row.canvas.id, name: row.canvas.name })}><DeleteOutline sx={{ fontSize: 18 }} /></IconButton>
              </Tooltip>
            ) },
            { key: 'main', node: row.canvas && (
              <Tooltip title={t(row.canvas.isMain ? 'The main canvas: the one this page shows' : 'Make it the main canvas')} disableInteractive>
                <span><IconButton size="small" disabled={row.canvas.isMain} onClick={() => onMain(row.canvas.id)}>{row.canvas.isMain ? <PushPin sx={{ fontSize: 17, color: 'primary.main' }} /> : <PushPinOutlined sx={{ fontSize: 17 }} />}</IconButton></span>
              </Tooltip>
            ) },
            { key: 'version', node: row.product && (
              <Tooltip title={t('The data item: its versions, its head, its data')} disableInteractive>
                <IconButton size="small" onClick={() => store.dialogOpen('item-version', { database: id, itemKey: row.product.kind === 'canvas' ? `canvas.${row.canvas.id}` : row.product.kind, name: row.action ? row.action.label : row.canvas.name })}><HistoryOutlined sx={{ fontSize: 18 }} /></IconButton>
              </Tooltip>
            ) },
            { key: 'run', node: row.action && (
              <Tooltip title={t(reason || (row.product ? 'Run it again: a new version' : 'Run it'))} disableInteractive>
                <span><IconButton size="small" disabled={Boolean(reason) || isBusy} onClick={() => onScan(row.action.id)}>{row.product ? <RefreshOutlined sx={{ fontSize: 18 }} /> : <PlayArrowOutlined sx={{ fontSize: 19 }} />}</IconButton></span>
              </Tooltip>
            ) },
            ...(hasParam ? [{ key: 'param', width: 18, node: row.action && scanParamOtherList(row.action).length > 0 && <ScanParamMenu action={row.action} disabled={Boolean(reason) || isBusy} onScan={onScan} /> }] : []),
          ]} />
        ) },
      ]} />
  );
});

// the main canvas of a database, on its page: looked at here, opened to work on it. A canvas chosen
// is read at once; until it is drawn the one before stays under a cover saying so, and nothing
// else of the page waits for it
const MainCanvas = observer(function MainCanvas({ id, detail, onMain }) {
  const [data, setData] = useState(null);
  const canvasList = detail.canvasList || [];
  const main = detail.canvasMain;
  const [wanted, setWanted] = useState(main);
  useEffect(() => { setWanted(main); }, [main]);
  const stamp = canvasList.find((one) => one.id === wanted)?.time;
  const [loadedKey, setLoadedKey] = useState('');
  const wantedKey = `${id}:${wanted}:${stamp}`;
  useEffect(() => {
    if (!wanted) { setData(null); setLoadedKey(wantedKey); return undefined; }
    let isLive = true;
    store.call('canvas/get', { database: id, id: wanted })
      .then((next) => { if (isLive) { setData(next); setLoadedKey(wantedKey); } })
      .catch(() => { if (isLive) { setData(null); setLoadedKey(wantedKey); } });
    return () => { isLive = false; };
  }, [wantedKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const isLoading = loadedKey !== wantedKey;
  const choose = (next) => { setWanted(next); onMain(next); };
  if (canvasList.length === 0) return <Empty>{t('No canvas yet: run a scan below, or make a canvas of your own and add tables to it.')}</Empty>;
  const wantedName = canvasList.find((one) => one.id === wanted)?.name;
  const countText = data && (data.tableList.length === 0 && data.canvas.choiceCount
    ? (data.canvas.time ? t('{count} option sets · read {time}', { count: data.canvas.choiceCount, time: timeShort(data.canvas.time) }) : t('{count} option sets', { count: data.canvas.choiceCount }))
    : (data.canvas.time ? t('{count} tables · read {time}', { count: data.tableList.length, time: timeShort(data.canvas.time) }) : t('{count} tables', { count: data.tableList.length })));
  return (
    <Box>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1.25 }}>
        <SelectField isCompact label={t('Canvas')} value={wanted} onChange={choose} fullWidth={false} sx={{ width: 300, flex: 'none' }} optionList={canvasList.map((one) => ({ value: one.id, label: t(one.name) }))} />
        {data && !isLoading && <Typography variant="caption" color="text.secondary" noWrap sx={{ minWidth: 0 }}>{countText}</Typography>}
        <Box sx={{ flex: 1 }} />
        <ActionButton icon={<OpenInFullOutlined />} sx={{ flex: 'none' }} disabled={!wanted} onClick={() => store.go(canvasPathOf(id, wanted))}>{t('Open the canvas')}</ActionButton>
      </Stack>
      <Box sx={{ height: 520, position: 'relative' }}>
        {data && data.itemList.length > 0
          ? <CanvasLook data={data} height={520} isLoading={isLoading} loadingText={wantedName ? t('Switching to {name}…', { name: t(wantedName) }) : ''} />
          : (
            <Box sx={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', border: 1, borderStyle: 'dashed', borderColor: 'divider', borderRadius: 2 }}>
              <Typography variant="body2" color="text.secondary">{data && !isLoading ? t('This canvas holds no table yet: open it and add some.') : ''}</Typography>
              {isLoading && <CanvasCover text={wantedName ? t('Switching to {name}…', { name: t(wantedName) }) : t('Loading the canvas…')} />}
            </Box>
          )}
      </Box>
    </Box>
  );
});

export const DatabaseDetail = observer(function DatabaseDetail({ id }) {
  const [detail, setDetail] = useState(null);
  const [tableData, setTableData] = useState(null);
  const [choiceData, setChoiceData] = useState(null);
  const [choiceType, setChoiceType] = useState('all');
  const [actionList, setActionList] = useState([]);
  const [progress, setProgress] = useState(null);
  const path = `/database/${id}`;
  const load = useCallback(async () => {
    const [data, table, choice, action] = await Promise.all([
      store.call('database/get', { id }).catch((error) => ({ error: error.message })),
      store.call('database/table/list', { id }).catch(() => null),
      store.call('database/choice/list', { id }).catch(() => null),
      store.call('database/action/list', { id }).catch(() => ({ actionList: [] })),
    ]);
    setDetail(data);
    setTableData(table);
    setChoiceData(choice);
    setActionList(action.actionList);
  }, [id]);
  useEffect(() => { setDetail(null); }, [id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const isScanning = actionList.some((action) => Boolean(store.busy[`scan:${id}:${action.id}`]));
  useInterval(() => { store.call('database/action/progress', { id }).then((out) => setProgress(out.progress)).catch(() => {}); }, 900, isScanning);
  const tableItemList = useMemo(() => (tableData?.tableList || []).map((one) => ({ id: one.logical, name: one.name || one.logical, sub: one.logical, isMarked: Boolean(one.timeRead),
    title: one.timeRead ? `${one.logical} · ${t('columns read {time}', { time: timeShort(one.timeRead) })}` : `${one.logical} · ${t('columns not read yet')}` })), [tableData]);
  const choiceItemList = (choiceData?.choiceList || []).filter((one) => choiceType === 'all' || (one.isGlobal ? 'global' : 'local') === choiceType)
    .map((one) => ({ id: one.name, name: one.displayName || one.name, sub: one.name, badge: one.isGlobal ? 'global' : 'local',
      title: `${one.name} · ${t(one.isGlobal ? 'global' : 'local')} · ${t('{count} options', { count: one.optionCount })}` }));
  if (!detail) return <Page kind="database" title={store.graph.get(path)?.label ?? id} lead={t('Reading…')} />;
  if (detail.error) return <Page kind="database" title={id} lead={detail.error} />;
  const connectionList = (detail.connectionList || []).map((one) => store.connectionList.find((connection) => connection.id === one)).filter(Boolean);
  const poolList = store.poolList.filter((one) => one.database === id);
  const api = store.apiList.find((one) => one.id === detail.api);
  // a scan is a request sent to the database: its reply stays under Activity
  const scan = (action, param) => store.run(`scan:${id}:${action}`, async () => {
    setProgress({ action, done: 0, total: 0, table: '' });
    await store.messageSend('database.scan', path, param ? { action, param } : { action }, actionList.find((one) => one.id === action)?.label ?? 'Scan the database');
    setProgress(null);
    await store.refresh();
  });
  const mainSet = (canvas) => store.run('canvas-main', async () => { await store.call('canvas/main/set', { database: id, id: canvas }); await store.refresh(); });
  const reason = detail.connection ? '' : 'Reached by no connection yet.';
  const listButton = (action, label) => (
    <Tooltip title={t(reason)} disableInteractive>
      <Stack direction="row" sx={{ alignItems: 'center' }}>
        <ActionButton icon={<RefreshOutlined />} busyKey={`scan:${id}:${action}`} disabled={Boolean(reason) || isScanning} onClick={() => scan(action)}>{label}</ActionButton>
        <ScanParamMenu action={actionList.find((one) => one.id === action)} disabled={Boolean(reason) || isScanning} onScan={scan} />
      </Stack>
    </Tooltip>
  );
  return (
    <Page kind="database" path={path} title={detail.name} isExample={detail.isExample} isWide
      badge={<>
        <Chip icon={<ResourceIcon kind="api" size={18} />} label={api?.name ?? detail.api} onClick={() => store.go(`/api/${detail.api}`)} sx={{ pl: 0.5 }} />
      </>}
      lead={detail.description}
      action={<ActionButton icon={<DeleteOutline />} color="error" busyKey="db-remove" onClick={() => store.dialogOpen('database-remove', { id, name: detail.name })}>{t('Remove')}</ActionButton>}>
      <CardColumns minWidth={320} sx={{ mt: 3.5 }}>
        <Card><CardContent>
          <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 0.75, minHeight: 32 }}>
            <Typography variant="subtitle2">{t('Connections')}</Typography>
            <Stack direction="row" spacing={1}>
              <ActionButton icon={<LayersOutlined />} onClick={() => store.dialogOpen('pool-create', { database: id })}>{t('New pool')}</ActionButton>
              <ActionButton icon={<CableOutlined />} onClick={() => store.dialogOpen('database-bind', { id })}>{t('Choose')}</ActionButton>
            </Stack>
          </Stack>
          {connectionList.length === 0 && <Typography variant="body2" color="text.secondary">{t('Reached by no connection yet.')}</Typography>}
          <Stack spacing={0.25} sx={{ mx: -0.75, maxHeight: 220, overflowY: 'auto' }}>
            {connectionList.map((one, index) => (
              <ButtonBase key={one.id} onClick={() => store.go(`/connection/${one.id}`)} sx={{ justifyContent: 'flex-start', gap: 1, px: 0.75, py: 0.5, borderRadius: 1, textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
                <ResourceIcon kind="connection" size={24} />
                <Box sx={{ minWidth: 0, flex: 1 }}>
                  <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 500 }}>{one.name}</Typography>
                  <Typography noWrap variant="caption" color="text.secondary" component="div">{[one.method, one.url].filter(Boolean).join(' · ')}</Typography>
                </Box>
                {index === 0 && connectionList.length > 1 && <StatusChip label="by default" />}
              </ButtonBase>
            ))}
          </Stack>
          {poolList.length > 0 && (
            <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 0.75, mt: 1.25 }}>
              {poolList.map((pool) => <Chip key={pool.id} icon={<ResourceIcon kind="pool" size={18} />} sx={{ pl: 0.5 }} label={t('{name}: {count} workers', { name: pool.name, count: pool.workerCount })} onClick={() => store.go(`/pool/${pool.id}`)} />)}
            </Stack>
          )}
        </CardContent></Card>
        <Card><CardContent>
          <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 0.75, minHeight: 32 }}>
            <Typography variant="subtitle2">{t('In the migration')}</Typography>
            <ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('mig-schema-create', { source: id })}>{t('New migration schema')}</ActionButton>
          </Stack>
          {schemaListOf(id).length === 0 && <Typography variant="body2" color="text.secondary">{t('No migration schema names it yet: a schema makes a database its source or its target.')}</Typography>}
          <Stack spacing={0.25} sx={{ mx: -0.75, maxHeight: 180, overflowY: 'auto' }}>
            {schemaListOf(id).map((one) => (
              <ButtonBase key={one.id} onClick={() => store.go(`/mig-schema/${one.id}`)} sx={{ justifyContent: 'flex-start', gap: 1, px: 0.75, py: 0.5, borderRadius: 1, textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
                <ResourceIcon kind="mig-schema" size={24} />
                <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 500, minWidth: 0, flex: 1 }}>{one.name}</Typography>
                <StatusChip label={t(roleOf(one, id))} />
              </ButtonBase>
            ))}
          </Stack>
          <Box sx={{ mt: 1.25 }}>
            <KeyValue item={[['API system', <span key="api">{api?.name ?? detail.api} <Typography component="span" variant="inherit" color="text.secondary">· {t('chosen when the database was made')}</Typography></span>],
              ['Read last', detail.timeRead ? timeShort(detail.timeRead) : 'never']]} />
          </Box>
        </CardContent></Card>
      </CardColumns>
      <Section title={t('Tables')}
        lead={tableData?.time ? t('The names of every table as they were listed {time}. A dot marks a table whose columns were read; a click shows it. The database may have changed since.', { time: timeShort(tableData.time) }) : t('The names of its tables were not listed yet: one request reads them all, without their columns.')}>
        <NameTagSearch itemList={tableItemList} placeholder={t('Find a table')} onChoose={(item) => store.dialogOpen('table-detail', { database: id, table: item.id })}
          empty={t('No table listed yet.')} emptySearch={listButton('scan-table-list', 'Read the table names again')}
          trailing={listButton('scan-table-list', tableData?.time ? 'Read the names again' : 'Read the table names')} />
      </Section>
      <Section title={t('Option sets')} titleAction={<PluginActionMenu resource="database" slot="option-sets" context={{ database: id }}
        label="Download option sets" icon={<FileDownloadOutlined fontSize="small" />} disabled={isScanning} />}
        lead={t('Saved option sets, tagged global or local. The button reads the global ones; its menu reads local ones too, or the table columns using each set.')}>
        <NameTagSearch itemList={choiceItemList} placeholder={t('Find an option set')} rowCount={2} onChoose={(item) => store.dialogOpen('choice-detail', { database: id, name: item.id })}
          filter={<SelectField isCompact label={t('Option-set type')} value={choiceType} onChange={setChoiceType} fullWidth={false}
            optionList={['all', 'global', 'local'].map((value) => ({ value, label: t(value === 'all' ? 'All types' : value) }))} sx={{ width: 130, flex: 'none' }} />}
          empty={t('No option set of this type.')} emptySearch={listButton('scan-choice-list', 'Read the option sets again')}
          trailing={listButton('scan-choice-list', 'Read global option sets')} />
      </Section>
      <Section title={t('Main canvas')} titleAction={<PluginActionMenu resource="database" slot="canvas" context={{ database: id }} label="Download the ER diagram" icon={<FileDownloadOutlined fontSize="small" />} disabled={isScanning} />}
        lead={t('The canvas this page shows: tables with their columns, the lookups between them, every option set a card of its own.')}>
        <MainCanvas id={id} detail={detail} onMain={mainSet} />
      </Section>
      <Section title={t('Scans and canvases')}
        lead={t('A scan reads from the database and keeps what it read: a list of names, or a canvas of tables, read-only. Run again, it makes a new version and says what changed. A canvas made by hand holds the tables put on it.')}
        action={<ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('canvas-create', { database: id })}>{t('New canvas')}</ActionButton>}>
        <ProductTable id={id} detail={detail} actionList={actionList} progress={progress} onScan={scan} onMain={mainSet} />
      </Section>
      <ScopeSection holder={id} />
      <TableOrderSection id={id} />
      <DiagramAttachedSection path={path} />
      <MessageSection target={path} />
    </Page>
  );
});
