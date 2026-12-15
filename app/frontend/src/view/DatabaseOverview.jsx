// The overview of a database (doc/dmt_impl_ui.md#the-overview-of-a-database): one mode of its page,
// the other being its details (Database.jsx). Everything read from it and done to it on one canvas of
// scenes, its first scene a board as the landing page of a tool is (graph/database-scenes.js): a scan
// result or a migration order opens where it stands, its scenes mounted under the board's.
//
// A scan result is read when it is gone to (canvas/get), at the version chosen of it (its head unless
// another is chosen) and narrowed to the scope chosen (a scope of the database, or a group of it): both
// are chosen in the bar of the viewport while it is shown, and remembered (uiState
// database.readingChosen). What was read stays drawn while another reading of it is read, so choosing
// moves nothing until it is there.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import CircularProgress from '@mui/material/CircularProgress';
import Divider from '@mui/material/Divider';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import CheckOutlined from '@mui/icons-material/CheckOutlined';
import HistoryOutlined from '@mui/icons-material/HistoryOutlined';
import { BarChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { DiagramScenes } from '../diagram/DiagramHost.jsx';
import {
  DATABASE_SCENE_ROOT, databaseProviderBuild, orderPathOf, readingChosenRead, readingChosenWrite, scanPathOf, scanTypeOf, scopeRefTextOf,
} from '../graph/database-scenes.js';
import { tableOrderNarrow, tableOrderProviderBuild } from '../graph/mig-table-order-scenes.js';
import { OrderScopeChip } from '../plugins/mig-order-planning/OrderPage.jsx';
import { orderGet, orderListGet, orderPathOf as orderPagePathOf, orderPlan, scanCanvasOf, scopeIdOf } from '../plugins/mig-order-planning/order-act.js';
import { scopeNew } from '../scope/scope-act.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { language, t } from '../i18n.js';
import { canvasProviderBuild } from './Canvas.jsx';
import { ScopeViewChip } from '../scope/ScopeViewChip.jsx';
import { databaseScan, scanRunningOf } from './database-act.js';

const CHOSEN = 'database.readingChosen';
const CANVAS_ROOT = '/canvas';
const ORDER_ROOT = '/order';

// the mount a path of the viewport is in: { kind: scan | order, id, path }, or null
function mountOfPath(path) {
  const match = String(path ?? '').match(/^\/database\/(scans|orders)\/([^/@]+)/);
  return match ? { kind: match[1] === 'scans' ? 'scan' : 'order', id: match[2], path: match[1] === 'scans' ? scanPathOf(match[2]) : orderPathOf(match[2]) } : null;
}

// what a scan result is read as: which version, which scope, and when its head last changed
const readingKeyOf = (canvas, chosen, refreshCount) => JSON.stringify([canvas.id, chosen.version || `head:${canvas.time}:${canvas.versionCount}`, chosen.scope ?? null, refreshCount]);

// the version and the scope a scan result is shown with, in the bar while it is shown
const ReadingChips = observer(function ReadingChips({ database, databaseName, canvas, reading, scopeList, isLoading, onChoose }) {
  const [versionAnchor, setVersionAnchor] = useState(null);
  const [versionList, setVersionList] = useState(null);
  const chosen = readingChosenRead(uiState.get(CHOSEN), database, canvas.id);
  const type = scanTypeOf(canvas);
  const versionOpen = (event) => {
    setVersionAnchor(event.currentTarget);
    store.call('database/item/version/list', { id: database, key: `canvas.${canvas.id}` }).then((out) => setVersionList(out.versionList)).catch(() => setVersionList([]));
  };
  const versionShown = reading?.reading;
  // short, so the path before them keeps its room: the day and the minute; the whole time in the menu
  const versionLabel = !chosen.version ? t('Head') : versionShown?.versionTime ? t('Version {time}', { time: timeShort(versionShown.versionTime).slice(5, 16) }) : t('An older version');
  const choose = (patch) => { setVersionAnchor(null); onChoose(patch); };
  const mark = (isOn) => <ListItemIcon>{isOn ? <CheckOutlined sx={{ fontSize: 17 }} /> : null}</ListItemIcon>;
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mr: 0.5 }}>
      <BarChip icon={<HistoryOutlined sx={{ fontSize: 15 }} />} label={versionLabel} isBusy={isLoading} title={t('Which version of the scan result is shown')} onClick={versionOpen} />
      {/* the scope it is narrowed by: a table scope for a scan of tables, an option set scope for one of option sets alone */}
      <ScopeViewChip type={type} holderList={[{ holder: database, label: databaseName, scopeList, path: `/database/${database}` }]} value={chosen.scope}
        countText={concernCountOf(reading?.concern, type)} selected={reading?.concern ? { missingCount: (reading.problemList ?? []).filter((one) => one.level === 'warning').length } : null}
        onChange={(scope) => onChoose({ scope })} />
      <Menu anchorEl={versionAnchor} open={Boolean(versionAnchor)} onClose={() => setVersionAnchor(null)} slotProps={{ paper: { sx: { maxHeight: 420, minWidth: 300 } } }}>
        <MenuItem dense onClick={() => choose({ version: '' })}>{mark(!chosen.version)}<ListItemText primary={t('Head')} secondary={t('The latest reading, following every new scan')} /></MenuItem>
        <Divider />
        {versionList === null && <MenuItem dense disabled><ListItemIcon><CircularProgress size={14} thickness={5} /></ListItemIcon>{t('Reading…')}</MenuItem>}
        {(versionList ?? []).map((one) => (
          <MenuItem key={one.versionId} dense onClick={() => choose({ version: one.isHead ? '' : one.versionId })}>
            {mark(chosen.version === one.versionId)}
            <ListItemText primary={one.isHead ? t('{time} · the head', { time: timeShort(one.time) }) : timeShort(one.time)} secondary={one.note || null}
              slotProps={{ primary: { sx: { fontVariantNumeric: 'tabular-nums' } }, secondary: { noWrap: true, sx: { maxWidth: 320 } } }} />
          </MenuItem>
        ))}
      </Menu>
    </Box>
  );
});

// how many of how many a scope keeps of a reading, as the chip says it: 6/36
export const concernCountOf = (concern, type) => (!concern ? '' : type === 'choice' ? `${concern.choiceCount}/${concern.choiceTotal}` : `${concern.tableCount}/${concern.tableTotal}`);

// detail, actionList: what the page read (database/get, database/action/list); onMode: the other mode
export const DatabaseOverview = observer(function DatabaseOverview({ id, detail, actionList, onMode }) {
  const [extra, setExtra] = useState({ scopeList: [], orderList: [] });
  // an order mounted, narrowed by a table scope (doc/dmt_core_scope.md#narrowing-a-view): what the scope chosen keeps, by order
  const [orderSelectedById, setOrderSelectedById] = useState({});
  const onOrderSelected = useCallback((orderId, selected) => setOrderSelectedById((old) => (old[orderId] === selected ? old : { ...old, [orderId]: selected })), []);
  const [switchStore, setSwitchStore] = useState(null);
  // what was read of each mount: { [mount path]: { key, data?, order?, message } }, kept while another reading of it is read
  const [readingByPath, setReadingByPath] = useState({});
  const [loadingKey, setLoadingKey] = useState('');
  // a scene gone to once what it shows is there (an order just planned)
  const [pendingPath, setPendingPath] = useState('');
  const providerCache = useRef(new Map());
  useEffect(() => {
    let isLive = true;
    // the migration orders planned from what this database holds (the plugin Migration order planning keeps them):
    // each with its page, and the scan results and the scope of this database it was planned from
    const orderListRead = orderListGet(id).then((list) => list.map((row) => ({ ...row, path: orderPagePathOf(row.id), canvasList: row.scanList.map((scan) => scanCanvasOf(scan, id)).filter(Boolean),
      scopeId: scopeIdOf(row.scope, id) }))).catch(() => []);
    Promise.all([store.call('scope/list', { holder: id }).catch(() => ({ scopeList: [] })), orderListRead])
      .then(([scope, orderList]) => { if (isLive) setExtra({ scopeList: scope.scopeList ?? [], orderList }); });
    return () => { isLive = false; };
  }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setReadingByPath({}); providerCache.current.clear(); }, [id]);
  const chosenMap = uiState.get(CHOSEN);
  const canvasList = detail.canvasList ?? [];
  const canvasOf = (canvasId) => canvasList.find((one) => one.id === canvasId);
  const runningAction = scanRunningOf(id, actionList);
  const path = `/database/${id}`;
  // what the board says: everything of the database the page knows, and what is chosen of each scan result
  const view = useMemo(() => {
    const connectionList = (detail.connectionList ?? []).map((one) => store.connectionList.find((connection) => connection.id === one)).filter(Boolean)
      .map((one) => ({ id: one.id, name: one.name, text: [one.method, one.url].filter(Boolean).join(' · ') }));
    const poolList = store.poolList.filter((one) => one.database === id).map((one) => ({ id: one.id, name: one.name, text: t('{count} workers', { count: one.workerCount }) }));
    const graph = store.graphToolShown;
    const useList = (graph?.usedByListOf(path) ?? []).filter(({ node }) => node.kind !== 'pool')
      .map(({ node, label }) => ({ path: node.path, kind: node.kind, label: node.label, text: label ? t(label) : '' }));
    const chosenByCanvas = Object.fromEntries(canvasList.map((one) => [one.id, readingChosenRead(chosenMap, id, one.id)]));
    return { database: { id, name: detail.name }, connectionList, poolList, isReachable: Boolean(detail.connection), tableNames: detail.tableList, choiceNames: detail.choiceList,
      actionList, canvasList, scopeList: extra.scopeList, orderList: extra.orderList, useList, chosenByCanvas, runningAction };
  }, [detail, actionList, extra, chosenMap, runningAction, store.connectionList, store.poolList, store.graphByTool, language.code]); // eslint-disable-line react-hooks/exhaustive-deps
  // the mount shown, and what it should be read as: the path is said by the bar of the viewport showing
  // it (the page's, or the one as large as the window)
  const [pathShown, setPathShown] = useState(DATABASE_SCENE_ROOT);
  const mountShown = mountOfPath(pathShown);
  const wanted = useMemo(() => {
    if (!mountShown) return null;
    if (mountShown.kind === 'scan') {
      const canvas = canvasOf(mountShown.id);
      if (!canvas) return null;
      const chosen = readingChosenRead(chosenMap, id, canvas.id);
      return { ...mountShown, canvas, chosen, key: readingKeyOf(canvas, chosen, store.refreshCount) };
    }
    const order = extra.orderList.find((one) => one.id === mountShown.id);
    return order ? { ...mountShown, order, key: JSON.stringify([order.id, order.time, order.name]) } : null;
  }, [mountShown?.path, chosenMap, canvasList, extra.orderList, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!wanted || readingByPath[wanted.path]?.key === wanted.key) return undefined;
    let isLive = true;
    setLoadingKey(wanted.key);
    const done = (entry) => { if (!isLive) return; setReadingByPath((before) => ({ ...before, [wanted.path]: { key: wanted.key, ...entry } })); setLoadingKey(''); };
    if (wanted.kind === 'order') {
      orderGet(wanted.id).then((out) => done({ order: out.order })).catch((error) => done({ message: error.message }));
    } else {
      const { chosen, canvas } = wanted;
      const scope = chosen.scope ? { [scanTypeOf(canvas) === 'choice' ? 'choiceScope' : 'tableScope']: chosen.scope } : {};
      store.call('canvas/get', { database: id, id: canvas.id, ...(chosen.version ? { version: chosen.version } : {}), ...scope })
        .then((data) => done({ data }))
        .catch((error) => {
          // a version removed since it was chosen: the head is shown again
          if (chosen.version && /no version/.test(error.message)) { uiState.set(CHOSEN, readingChosenWrite(uiState.get(CHOSEN), id, canvas.id, { version: '' })); if (isLive) setLoadingKey(''); return; }
          done({ message: error.message });
        });
    }
    return () => { isLive = false; };
  }, [wanted?.key]); // eslint-disable-line react-hooks/exhaustive-deps
  // the mounts: a scan result drawn as its canvas, an order as its scenes; one not read yet says so
  const mountList = useMemo(() => {
    const usedKeySet = new Set();
    const cached = (key, build) => {
      usedKeySet.add(key);
      if (!providerCache.current.has(key)) providerCache.current.set(key, build());
      return providerCache.current.get(key);
    };
    const scanMountList = canvasList.filter((one) => one.origin === 'action').map((canvas) => {
      const mount = { path: scanPathOf(canvas.id), sourcePath: CANVAS_ROOT, label: t(canvas.name) };
      const entry = readingByPath[mount.path];
      if (!entry) return { mount, message: t('Reading the scan result…') };
      if (entry.message) return { mount, message: t(entry.message) };
      const { data } = entry;
      if (!data.itemList.length) {
        const problem = (data.problemList ?? []).find((one) => one.level === 'error');
        return { mount, message: problem ? t(problem.message) : t('This scan found nothing.') };
      }
      return { mount, provider: cached(`${mount.path}|${entry.key}|${language.code}`, () => canvasProviderBuild(data, { root: CANVAS_ROOT, label: mount.label, signature: `${entry.key}:${language.code}` })) };
    });
    const orderMountList = extra.orderList.map((order) => {
      const mount = { path: orderPathOf(order.id), sourcePath: ORDER_ROOT, label: order.name };
      const entry = readingByPath[mount.path];
      if (!entry) return { mount, message: t('Reading the migration order…') };
      if (entry.message) return { mount, message: t(entry.message) };
      const logicalSet = orderSelectedById[order.id]?.logicalSet ?? null;
      const narrowKey = logicalSet ? [...logicalSet].sort().join(',') : '*';
      return { mount, provider: cached(`${mount.path}|${entry.key}|${narrowKey}|${language.code}`, () => tableOrderProviderBuild(tableOrderNarrow(entry.order.result, logicalSet), { word: t, title: order.name, signature: `${entry.key}|${narrowKey}`,
        act: { tableOpen: (logical) => store.dialogOpen('table-detail', { database: id, table: logical }) } })) };
    });
    // only the providers of what is mounted now are kept
    for (const key of [...providerCache.current.keys()]) if (!usedKeySet.has(key)) providerCache.current.delete(key);
    return [...scanMountList, ...orderMountList];
  }, [canvasList, extra.orderList, readingByPath, orderSelectedById, language.code]); // eslint-disable-line react-hooks/exhaustive-deps
  const chooseOf = useCallback((canvasId) => (patch) => uiState.set(CHOSEN, readingChosenWrite(uiState.get(CHOSEN), id, canvasId, patch)), [id]);
  // what a link or a command of the scenes does
  const act = useMemo(() => ({
    go: (to) => store.go(to),
    tableOpen: (logical) => store.dialogOpen('table-detail', { database: id, table: logical }),
    do: (what) => {
      const [kind, ...rest] = String(what).split(':');
      const arg = rest.join(':');
      if (kind === 'scan') { const action = actionList.find((one) => one.id === arg); databaseScan(id, arg, { label: action?.label }); }
      if (kind === 'bind') store.dialogOpen('database-bind', { id });
      if (kind === 'pool-new') store.dialogOpen('pool-create', { database: id });
      if (kind === 'canvas-new') store.dialogOpen('canvas-create', { database: id });
      if (kind === 'order-new') store.dialogOpen('order-plan', { database: id });
      if (kind === 'scope-new') scopeNew(id, arg);
      if (kind === 'versions') store.dialogOpen('item-version', { database: id, itemKey: `canvas.${arg}`, name: t(canvasOf(arg)?.name ?? arg) });
      if (kind === 'detail') onMode('detail');
      // an action of the overview shown in the details: its row of the scans marked there, not run
      if (kind === 'action-show') { store.rowShow(`database-scan:${id}`, arg); onMode('detail'); }
      if (kind === 'order-excel') store.dialogOpen('order-workbook', { id: arg, name: extra.orderList.find((one) => one.id === arg)?.name ?? '' });
      if (kind === 'order-of') {
        // of the scan result shown, as it is shown: the version and the scope chosen in its bar
        const chosen = readingChosenRead(uiState.get(CHOSEN), id, arg);
        store.run('order-plan', async () => {
          const made = await orderPlan({ scanList: [{ resource: { kind: 'database', id }, item: `canvas.${arg}`, ...(chosen.version ? { version: chosen.version } : {}) }],
            scope: chosen.scope ? { ...chosen.scope, holder: chosen.scope.holder ?? id } : null });
          await store.refresh();
          if (made) setPendingPath(orderPathOf(made));
        });
      }
    },
  }), [id, actionList, canvasList, extra.orderList, onMode]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (pendingPath && switchStore && extra.orderList.some((one) => orderPathOf(one.id) === pendingPath)) { void switchStore.pathSet(pendingPath); setPendingPath(''); }
  }, [pendingPath, switchStore, extra.orderList]);
  const signature = useMemo(() => JSON.stringify([language.code, view, mountList.map((one) => [one.mount.path, one.provider?.signature ?? one.message])]), [view, mountList]);
  const provider = useMemo(() => databaseProviderBuild(view, { word: t, act, signature, mountList }), [signature]); // eslint-disable-line react-hooks/exhaustive-deps
  // what the bar of a viewport holds: the scene it shows said to the page, and while that is a scan result,
  // the version and the scope it is shown with
  const barTrailing = useCallback((viewStore) => (
    <OverviewBar viewStore={viewStore} database={id} databaseName={detail.name} canvasList={canvasList} readingByPath={readingByPath} scopeList={extra.scopeList} loadingKey={loadingKey} onOrderSelected={onOrderSelected}
      wantedKey={wanted?.key ?? ''} onPath={setPathShown} onChooseOf={chooseOf} />
  ), [id, canvasList, readingByPath, extra.scopeList, loadingKey, wanted?.key, chooseOf, onOrderSelected]);
  return (
    <Box sx={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <DiagramScenes provider={provider} pathInitial={DATABASE_SCENE_ROOT} onStore={setSwitchStore} barTrailing={barTrailing} title={detail.name} />
    </Box>
  );
});

const OverviewBar = observer(function OverviewBar({ viewStore, database, databaseName, canvasList, readingByPath, scopeList, loadingKey, wantedKey, onPath, onChooseOf, onOrderSelected }) {
  const pathCurrent = viewStore.pathCurrent;
  useEffect(() => { onPath(pathCurrent); }, [pathCurrent, onPath]);
  const mount = mountOfPath(pathCurrent);
  // an order: the table scope it is narrowed by, as on its page
  const orderRead = mount?.kind === 'order' ? readingByPath[mount.path]?.order : null;
  if (orderRead) return <OrderScopeChip database={database} databaseName={databaseName} orderId={mount.id} scopeList={scopeList} logicalList={orderRead.result.tableList.map((one) => one.logical)} onSelected={onOrderSelected} />;
  const canvas = mount?.kind === 'scan' ? canvasList.find((one) => one.id === mount.id) : null;
  if (!canvas) return null;
  return <ReadingChips database={database} databaseName={databaseName} canvas={canvas} reading={readingByPath[mount.path]?.data} scopeList={scopeList} isLoading={Boolean(wantedKey) && loadingKey === wantedKey} onChoose={onChooseOf(canvas.id)} />;
});
