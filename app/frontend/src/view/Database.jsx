// Databases (doc/dmt_impl_ui.md#the-page-of-a-database, doc/dmt_core_database.md): database instances.
// The page of one is shown in one of two modes, switched at its top right and remembered (uiState
// database.mode): its overview, a canvas of scenes of everything read from it and done to it
// (DatabaseOverview.jsx), or its details, which say what it is (its API system, its connections, the
// migration plans it is the source or the target of: a role of the plan, not of the database) and
// what was read from it: the names of its tables and its option sets as tags under a search, and its
// scans and canvases as a table; then its scopes (scope/ScopeSection.jsx) and what the plugins of the
// workspace add to it (plugins/index.jsx: the migration orders planned from what it holds, entries of
// its menus). Nothing is read from the database by opening the page: reading is
// an action, and everything read says when it was.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { CardColumns } from '@wwf971/react-comp-misc/mui/CardColumns.jsx';
import { PluginActionMenu, PluginSectionList } from '../plugins/index.jsx';
import { KindLists } from '../kind/KindParts.jsx';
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
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import { ActionButton, ActionMenu, CellFill, DataTable, ExampleMark, KeyValue, NameCell, Page, ResourceIcon, ResourceLink, ResourceLinkList, RowActions, Section, SelectField, StatusChip, TwoLine, countPad, timeShort, TimeText, useInterval } from '@wwf971/react-comp-misc/mui';
import { ResourceExportButton, ResourceImportButton } from '../file/FileAction.jsx';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { t } from '../i18n.js';
import { canvasPathOf } from './Canvas.jsx';
import { DatabaseOverview } from './DatabaseOverview.jsx';
import { PageModeSwitch, pageModeListOf } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';

// the two modes of the page of a database (PageModeSwitch, uiState database.mode)
const DATABASE_MODE_LIST = pageModeListOf('Everything read from it and done to it, on one canvas', 'Its sections: connections, names read, scans, scopes, orders, activity');
import { databaseScan, scanBusyKeyOf, scanRunningOf } from './database-act.js';
import { DiagramAttachedSection } from './Diagram.jsx';
import { MessageSection } from './Message.jsx';
import { NameTagSearch } from '@wwf971/react-comp-misc/mui/NameTag.jsx';
import { SteadyText } from '@wwf971/react-comp-misc/mui/SteadyText.jsx';
import { ScopeSection } from '../scope/ScopeSection.jsx';

const Never = () => <Typography component="span" variant="inherit" color="text.secondary">{t('never')}</Typography>;

// the migration plans a database is the source or the target of: a role each plan gives it
const planListOf = (id) => store.planList.filter((one) => one.source?.database === id || one.target?.database === id);
const roleOf = (plan, id) => (plan.source?.database === id && plan.target?.database === id ? 'source and target' : plan.source?.database === id ? 'source' : 'target');

export const DatabaseList = observer(function DatabaseList() {
  return (
    <Page kind="database" title={t('Databases')}
      lead={t('What is migrated from and to. A database speaks one API system, chosen when it is made, and is reached by one or several connections of it: a rehearsal and the production run are the same database, reached otherwise.')}
      action={<>
        <ActionButton icon={<AddOutlined />} variant="contained" onClick={() => store.dialogOpen('database-create')}>{t('New database')}</ActionButton>
        <ResourceImportButton />
        <ResourceExportButton resourceList={store.listShown(store.databaseList).map((one) => ({ kind: 'database', key: one.id, name: one.name, path: `/database/${one.id}` }))} />
      </>}>
      <Section>
        {/* in the order a person gives them, those of each data folder among themselves (doc/dmt_core.md#the-order-of-a-list) */}
        <ReorderTable tableId="database" rowList={store.listShown(store.databaseList)} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/database/${row.id}`)} empty={t('No database yet.')}
          onReorder={(next, { row, to }) => store.orderMove('database/move', { next, to, row, listKey: 'databaseList', ...store.orderInFolderOf(row) })} disabledWhy={store.orderWhy} labelOf={(row) => row.name}
          columnList={[
            { key: 'name', title: 'Database', isNoWrap: true, render: (row) => <NameCell name={row.name} isExample={row.isExample} /> }, { key: 'api', title: 'API system', isNoWrap: true, render: (row) => <ResourceLink path={`/api/${row.api}`} /> },
            { key: 'plan', title: 'In migration plans', render: (row) => <ResourceLinkList pathList={planListOf(row.id).map((one) => `/mig-plan/${one.id}`)} /> },
            { key: 'connection', title: 'Connections', render: (row) => <ResourceLinkList pathList={(row.connectionList || []).slice(0, 3).map((one) => `/connection/${one}`)} /> },
            { key: 'tableList', title: 'Tables listed', isNum: true, render: (row) => (row.tableList?.time ? row.tableList.count : <Never />) },
            // a time breaking between its date and its clock where the table is short of room
            { key: 'timeRead', title: 'Read last', render: (row) => (row.timeRead ? <TimeText value={row.timeRead} /> : <Never />) },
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
// Its buttons stand each in a place of its own (RowActions): remove, its versions, then the run of
// the scan, with the caret of its other parameters after it when a scan has some, so every run
// button stands in one line down the table
export const ProductTable = observer(function ProductTable({ id, detail, actionList, progress, onScan }) {
  const isBusy = Boolean(scanRunningOf(id, actionList));
  const hasParam = actionList.some((action) => scanParamOtherList(action).length > 0);
  // the row the app was asked to show (an action of the overview): marked and scrolled to, never chosen by a click
  const rowShown = store.rowShownOf(`database-scan:${id}`);
  const boxRef = useRef(null);
  useEffect(() => {
    if (rowShown) boxRef.current?.querySelector('tbody tr.Mui-selected')?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [rowShown]);
  useEffect(() => () => { if (store.rowShownOf(`database-scan:${id}`)) store.rowShow(null); }, [id]);
  const canvasUserList = (detail.canvasList || []).filter((one) => one.origin === 'user');
  const rowList = [
    ...actionList.map((action) => ({ key: action.id, action, product: action.product, canvas: action.product?.kind === 'canvas' ? action.product : action.canvas ?? null })),
    ...canvasUserList.map((canvas) => ({ key: `canvas:${canvas.id}`, canvas: { ...canvas, count: canvas.tableCount }, product: { kind: 'canvas', ...canvas, count: canvas.tableCount } })),
  ];
  const reason = detail.connection ? '' : 'Reached by no connection yet.';
  return (
    <Box ref={boxRef}>
    <DataTable tableId="database-scan" rowList={rowList} rowKey={(row) => row.key} chosenKey={rowShown}
      onRowClick={(row) => { if (row.canvas) store.go(canvasPathOf(id, row.canvas.id)); }}
      columnList={[
        { key: 'name', title: 'What', render: (row) => (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <TwoLine main={<Typography component="span" sx={{ display: 'flex', minWidth: 0, fontSize: 13.5, color: row.product ? 'text.primary' : 'text.secondary' }}><SteadyText isBold={Boolean(row.product)} weight={500}>{row.action ? t(row.action.label) : row.canvas.name}</SteadyText></Typography>}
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
  const isScanning = Boolean(scanRunningOf(id, actionList));
  useInterval(() => { store.call('database/action/progress', { id }).then((out) => setProgress(out.progress)).catch(() => {}); }, 900, isScanning);
  const tableItemList = useMemo(() => (tableData?.tableList || []).map((one) => ({ id: one.logical, name: one.name || one.logical, sub: one.logical, isMarked: Boolean(one.timeRead),
    title: one.timeRead ? `${one.logical} · ${t('columns read {time}', { time: timeShort(one.timeRead) })}` : `${one.logical} · ${t('columns not read yet')}` })), [tableData]);
  const choiceItemList = (choiceData?.choiceList || []).filter((one) => choiceType === 'all' || (one.isGlobal ? 'global' : 'local') === choiceType)
    .map((one) => ({ id: one.name, name: one.displayName || one.name, sub: one.name, badge: one.isGlobal ? 'global' : 'local',
      title: `${one.name} · ${t(one.isGlobal ? 'global' : 'local')} · ${t('{count} options', { count: one.optionCount })}` }));
  // the mode the page is shown in, the same for every database (uiState database.mode)
  const mode = uiState.get('database.mode');
  const modeSet = useCallback((next) => { if (next) uiState.set('database.mode', next); }, []);
  if (!detail) return <Page kind="database" title={store.graph.get(path)?.label ?? id} lead={t('Reading…')} isWide isFill={mode === 'overview'} />;
  if (detail.error) return <Page kind="database" title={id} lead={detail.error} />;
  const connectionList = (detail.connectionList || []).map((one) => store.connectionList.find((connection) => connection.id === one)).filter(Boolean);
  const poolList = store.poolList.filter((one) => one.database === id);
  const api = store.apiList.find((one) => one.id === detail.api);
  // a scan is a request sent to the database: its reply stays under Activity
  const scan = (action, param) => databaseScan(id, action, { param, label: actionList.find((one) => one.id === action)?.label,
    onStart: () => setProgress({ action, done: 0, total: 0, table: '' }), onEnd: () => setProgress(null) });
  const reason = detail.connection ? '' : 'Reached by no connection yet.';
  const listButton = (action, label) => (
    <Tooltip title={t(reason)} disableInteractive>
      <Stack direction="row" sx={{ alignItems: 'center' }}>
        <ActionButton icon={<RefreshOutlined />} busyKey={scanBusyKeyOf(id, action)} disabled={Boolean(reason) || isScanning} disabledWhy={t(reason || 'It is being read.')} onClick={() => scan(action)}>{label}</ActionButton>
        <ScanParamMenu action={actionList.find((one) => one.id === action)} disabled={Boolean(reason) || isScanning} onScan={scan} />
      </Stack>
    </Tooltip>
  );
  const modeSwitch = <PageModeSwitch value={mode} onChange={modeSet} label="How the database is shown" modeList={DATABASE_MODE_LIST} />;
  const pageProp = {
    kind: 'database', path, title: detail.name, isExample: detail.isExample, isWide: true, lead: detail.description,
    badge: <Chip icon={<ResourceIcon kind="api" size={18} />} label={api?.name ?? detail.api} onClick={() => store.go(`/api/${detail.api}`)} sx={{ pl: 0.5 }} />,
    action: <>{modeSwitch}<ResourceExportButton kind="database" resourceKey={id} name={detail.name} path={path} /><ActionButton icon={<DeleteOutline />} color="error" busyKey="db-remove" onClick={() => store.dialogOpen('database-remove', { id, name: detail.name })}>{t('Remove')}</ActionButton></>,
  };
  if (mode === 'overview') {
    return (
      <Page {...pageProp} isFill>
        <DatabaseOverview id={id} detail={detail} actionList={actionList} onMode={modeSet} />
      </Page>
    );
  }
  return (
    <Page {...pageProp}>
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
            <ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('mig-plan-create', { source: id })}>{t('New migration plan…')}</ActionButton>
          </Stack>
          {planListOf(id).length === 0 && <Typography variant="body2" color="text.secondary">{t('No migration plan names it yet: a plan makes a database its source or its target.')}</Typography>}
          <Stack spacing={0.25} sx={{ mx: -0.75, maxHeight: 180, overflowY: 'auto' }}>
            {planListOf(id).map((one) => (
              <ButtonBase key={one.id} onClick={() => store.go(`/mig-plan/${one.id}`)} sx={{ justifyContent: 'flex-start', gap: 1, px: 0.75, py: 0.5, borderRadius: 1, textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
                <ResourceIcon kind="mig-plan" size={24} />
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
      <Section title={t('Option sets')} titleAction={<PluginActionMenu resource="database" place="option-sets" context={{ database: id }}
        label="Download option sets" icon={<FileDownloadOutlined fontSize="small" />} disabled={isScanning} />}
        lead={t('Saved option sets, tagged global or local. The button reads the global ones; its menu reads local ones too, or the table columns using each set.')}>
        <NameTagSearch itemList={choiceItemList} placeholder={t('Find an option set')} rowCount={2} onChoose={(item) => store.dialogOpen('choice-detail', { database: id, name: item.id })}
          filter={<SelectField isCompact label={t('Option-set type')} value={choiceType} onChange={setChoiceType} fullWidth={false}
            optionList={['all', 'global', 'local'].map((value) => ({ value, label: t(value === 'all' ? 'All types' : value) }))} sx={{ width: 130, flex: 'none' }} />}
          empty={t('No option set of this type.')} emptySearch={listButton('scan-choice-list', 'Read the option sets again')}
          trailing={listButton('scan-choice-list', 'Read global option sets')} />
      </Section>
      <Section title={t('Scans and canvases')} titleAction={<PluginActionMenu resource="database" place="canvas" context={{ database: id }} label="Download the ER diagram" icon={<FileDownloadOutlined fontSize="small" />} disabled={isScanning} />}
        lead={t('A scan reads from the database and keeps what it read: a list of names, or a canvas of tables, read-only. Run again, it makes a new version and says what changed. A canvas made by hand holds the tables put on it.')}
        action={<ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('canvas-create', { database: id })}>{t('New canvas')}</ActionButton>}>
        <ProductTable id={id} detail={detail} actionList={actionList} progress={progress} onScan={scan} />
      </Section>
      <ScopeSection holder={id} />
      {/* what the plugins of the workspace add to the page of a database: the migration orders planned from what it holds */}
      <PluginSectionList resource="database" context={{ database: id }} />
      <DiagramAttachedSection path={path} />
      {/* what every resource shows the same way: what it holds, what was done */}
      <KindLists resource={{ kind: 'database', id }} />
      <MessageSection target={path} />
    </Page>
  );
});
