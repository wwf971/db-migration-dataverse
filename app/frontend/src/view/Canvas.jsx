// Canvases (doc/dmt_impl_ui.md#canvases): tables of a database as they were read, looked at together.
// A canvas is a data item of the object of its database, and one of two sorts:
//
//   made by a scan     read-only: a viewport of scenes with a path system of its own (the canvas,
//                      a table, a lookup, an option set), the scenes the migration schema draws of a
//                      database (cloud-dev-vis: migrationDbProviderBuild). Run again, it is read again
//   made by a person   one diagram in the visual editor of the card diagram framework: a double
//                      click on empty canvas searches the tables of the database and adds one, read
//                      from the database then; cards stand where they are put; notes and lines may be
//                      added by hand. What is drawn is saved as a new version
//
// Either way a canvas says when it was read: the database may have drifted since, and reading it
// again keeps what changed.
import { startTransition, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import { alpha } from '@mui/material/styles';
import Alert from '@mui/material/Alert';
import Badge from '@mui/material/Badge';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import Divider from '@mui/material/Divider';
import IconButton from '@mui/material/IconButton';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import CheckOutlined from '@mui/icons-material/CheckOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import HistoryOutlined from '@mui/icons-material/HistoryOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import TableRowsOutlined from '@mui/icons-material/TableRowsOutlined';
import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import { ListPlus, Table2 } from 'lucide-react';
import { parse as yamlParse } from 'yaml';
import { migrationModelBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationData.js';
import { MIGRATION_RELATION_SHAPE_LIST, MIGRATION_RELATION_SHAPE_MAX, migrationDbProviderBuild, migrationRelationCountOf, migrationRelationIsHeavy, migrationRelationShapeOf } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationScenes.js';
import { switchPathViewRead } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/SwitchData.js';
import { migrationCanvasSync, migrationCanvasTableListOf } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationCanvas.js';
import { ActionButton, BarChip, ExampleMark, FormDialog, Page, RenameButton, ResourceIcon, timeShort } from '../components/index.jsx';
import { DiagramEdit, DiagramScenes, DiagramView } from '../diagram/DiagramHost.jsx';
import { canvasArrangeAfterAdd } from '../graph/canvas-diagram.js';
import { readingChosenRead, readingChosenWrite, scanTypeOf } from '../graph/database-scenes.js';
import { ScopeViewChip } from '../scope/ScopeViewChip.jsx';
import { uiState } from '../ui-state.js';
import { store } from '../store.js';
import { language, t } from '../i18n.js';
import { nameMatch, wordListOf } from '../components/NameTag.jsx';

const ROOT = '/canvas';
// a table of more columns shows its key and the columns a line leaves; a database of more tables
// than fit one diagram opens on an index of them
const COLUMN_COUNT_MAX = 12;
const TABLE_COUNT_MAX = 40;
const SEARCH_ENTRY_MAX = 40;

export const canvasPathOf = (database, id) => `/database/${database}/canvas/${id}`;

// the words of the scenes of a canvas, in the language of the app (system.labels of the model)
function sceneLabels() {
  return {
    viewDiagram: t('ER diagram'), viewLookupMatrix: t('Lookup matrix'), viewIndex: t('Tables'), indexMore: t('more: open one by its name in the path bar'), legend: t('Legend'),
    viewRelation: t('Relationships'), viewRelationGlobal: t('Relationships and global option sets'), viewRelationAll: t('Relationships and all option sets'),
    tableSystem: t('System tables'), tableCustom: t('Custom tables'), tableIntersect: t('N:N relationship tables'), tableExternal: t('Looked up, not on this canvas'),
    choiceGlobal: t('Global option sets'), choiceLocal: t('Local option sets'), legendTable: t('Kinds of table'), legendLine: t('Kinds of line'),
    lineLookup: t('Lookup (to the table looked up)'), lineManyToMany: t('N:N relationship'), lineChoice: t('Uses the option set'), lineHub: t('Lookup of a table most tables look up'),
    relationCardUnit: t('cards'), relationTooMany: t('Too many to draw at once. Open a table from the index: its scene shows what it looks up and what looks it up.'),
    lookupFrom: t('Looks up'), lookupTo: t('Is looked up'), columnUnit: t('columns'), tableUnit: t('tables'), choiceUnit: t('option sets'), columnValue: t('Value'), columnLabel: t('Label'),
  };
}

// the model the views of cloud-dev-vis draw, from the items of a canvas
function canvasModelOf(data) {
  const model = migrationModelBuild('canvas', data.itemList);
  const db = data.database.id;
  model.system = { ...model.system, source: { id: db, name: data.database.name }, labels: sceneLabels() };
  return { model, db };
}

// what a canvas made by hand draws: its diagram as saved, with its tables made again from what the
// canvas holds now (one read again is drawn as it is now where it stood)
export function canvasDiagramOf(data) {
  const { model, db } = canvasModelOf(data);
  return migrationCanvasSync(data.diagram, model, db, { erColumnCountMax: COLUMN_COUNT_MAX }).diagram;
}

// what a scan made, as the scenes of the framework (migrationDbProviderBuild): under root, named label
// relationShape: how the views Relationships draw its tables (the reader's, remembered per canvas: relationShapeOf)
export function canvasProviderBuild(data, { root = ROOT, label, title, signature, relationShape = 'auto' } = {}) {
  const { model, db } = canvasModelOf(data);
  const name = label ?? t(data.canvas.name);
  return migrationDbProviderBuild(model, db, { root, label: name, title: title ?? `${name} — ${data.database.name}`, erColumnCountMax: COLUMN_COUNT_MAX,
    erTableCountMax: TABLE_COUNT_MAX, isChoiceLocalShown: true, relationShape, signature });
}

// How the views Relationships of a canvas draw its tables (doc/dmt_impl_ui.md#the-relationships-of-a-canvas): the
// reader's choice, remembered per canvas (uiState canvas.relationShape), automatic until one is made (cards for a
// few, labels for many, squares for very many: the framework's migrationRelationShapeOf)
const relationShapeOf = (canvasId) => uiState.get('canvas.relationShape')?.[canvasId] ?? 'auto';
const relationShapeWrite = (canvasId, shape) => {
  const next = { ...(uiState.get('canvas.relationShape') ?? {}) };
  if (shape === 'auto') delete next[canvasId]; else next[canvasId] = shape;
  uiState.set('canvas.relationShape', Object.keys(next).length ? next : null);
};
const RELATION_SHAPE_WORD = { auto: 'Automatic', card: 'Cards', label: 'Labels', square: 'Squares' };
// what each choice draws, said under it; past what a shape draws well, that it is slow
const relationShapeHintOf = (shape, count) => {
  if (shape === 'auto') return t('By how many there are: cards up to {card}, labels up to {label}, then squares', { card: MIGRATION_RELATION_SHAPE_MAX.card, label: MIGRATION_RELATION_SHAPE_MAX.label });
  if (migrationRelationIsHeavy(count, shape)) return t('Slow with {count} tables: drawn well up to {max}', { count, max: MIGRATION_RELATION_SHAPE_MAX[shape] });
  return t({ card: 'A card of its two names each', label: 'A label of its name each, lighter', square: 'A small square each, its names under the pointer' }[shape]);
};

// the chip in the bar of the views Relationships: what the tables are drawn as, and the choice of it. A shape past
// what it draws well (cards for more than 150 things) is asked once more before it is drawn
const RelationShapeChip = observer(function RelationShapeChip({ canvasId, count }) {
  const [anchor, setAnchor] = useState(null);
  const [asked, setAsked] = useState(null);
  const chosen = relationShapeOf(canvasId);
  const drawn = migrationRelationShapeOf(count, chosen);
  const choose = (shape) => {
    setAnchor(null);
    if (shape !== 'auto' && shape !== chosen && migrationRelationIsHeavy(count, shape)) setAsked(shape);
    else relationShapeWrite(canvasId, shape);
  };
  const label = chosen === 'auto' ? t('Tables as: automatic ({shape})', { shape: t(RELATION_SHAPE_WORD[drawn]).toLowerCase() }) : t('Tables as: {shape}', { shape: t(RELATION_SHAPE_WORD[chosen]).toLowerCase() });
  return (
    <>
      <BarChip icon={<TableRowsOutlined sx={{ fontSize: 15 }} />} label={label} isActive={chosen !== 'auto'} title={t('How the tables of the relationships are drawn')} onClick={(event) => setAnchor(event.currentTarget)} />
      <Menu open={Boolean(anchor)} anchorEl={anchor} onClose={() => setAnchor(null)} slotProps={{ list: { dense: true }, paper: { sx: { maxWidth: 360 } } }}>
        {MIGRATION_RELATION_SHAPE_LIST.map((shape) => {
          const isHeavy = shape !== 'auto' && migrationRelationIsHeavy(count, shape);
          return (
            <MenuItem key={shape} selected={shape === chosen} onClick={() => choose(shape)}>
              <ListItemIcon>{shape === chosen ? <CheckOutlined sx={{ fontSize: 17 }} /> : null}</ListItemIcon>
              <ListItemText primary={t(RELATION_SHAPE_WORD[shape])} secondary={relationShapeHintOf(shape, count)}
                slotProps={{ primary: { sx: { fontSize: 13 } }, secondary: { sx: { fontSize: 11.5, whiteSpace: 'normal', color: isHeavy ? 'warning.main' : undefined } } }} />
            </MenuItem>
          );
        })}
      </Menu>
      {asked && (
        <FormDialog title={asked === 'card' ? t('Draw {count} tables as cards?', { count }) : t('Draw {count} tables as labels?', { count })}
          lead={t('More than {max} of them are slow to draw and to move: the page may hold a moment while they are drawn, and zooming and dragging are slow. The choice is kept for this canvas, and Automatic gives it back.', { max: MIGRATION_RELATION_SHAPE_MAX[asked] })}
          actionLabel={asked === 'card' ? t('Draw as cards') : t('Draw as labels')} actionColor="warning"
          onAction={() => { relationShapeWrite(canvasId, asked); setAsked(null); }} onClose={() => setAsked(null)} />
      )}
    </>
  );
});
// the bar of the scenes of a scan: the chip of the shape while a view Relationships is shown
const relationBarOf = (canvasId, count) => (store) => (switchPathViewRead(store.pathCurrent).view.startsWith('relation') ? <RelationShapeChip canvasId={canvasId} count={count} /> : null);

// what covers a canvas while another is read or drawn: the canvas under it takes nothing, the rest of
// the page goes on
export function CanvasCover({ text }) {
  return (
    <Box role="status" aria-live="polite" sx={(theme) => ({ position: 'absolute', inset: 0, zIndex: 5, display: 'flex', alignItems: 'center', justifyContent: 'center', borderRadius: 2, cursor: 'progress',
      bgcolor: alpha(theme.palette.background.default, 0.62), backdropFilter: 'blur(1.5px)' })}>
      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', px: 2, py: 1.25, bgcolor: 'background.paper', borderRadius: 2, boxShadow: 3 }}>
        <CircularProgress size={18} thickness={5} />
        <Typography variant="body2">{text}</Typography>
      </Stack>
    </Box>
  );
}

// a canvas only looked at: the scenes of what a scan read, or what a person drew
// isFill: a drawing of a person as high as its place. A canvas given is drawn once the cover over
// the one before is on the screen (drawing a large one holds the page a moment), and the cover goes
// when it is drawn. isLoading: a canvas is being read, the cover says so meanwhile
export const CanvasLook = observer(function CanvasLook({ data, height, onStore, isFill = false, isLoading = false, loadingText = '' }) {
  const [shown, setShown] = useState(null);
  useEffect(() => {
    if (!data) { setShown(null); return undefined; }
    let isLive = true;
    // two frames: the cover is painted before the new drawing takes the page
    const frame = requestAnimationFrame(() => requestAnimationFrame(() => { if (isLive) startTransition(() => setShown(data)); }));
    return () => { isLive = false; cancelAnimationFrame(frame); };
  }, [data]);
  const isDrawing = Boolean(data) && shown !== data;
  const relationShape = shown ? relationShapeOf(shown.canvas.id) : 'auto';
  const provider = useMemo(() => {
    if (!shown?.itemList?.length || shown.canvas.origin === 'user') return null;
    // what the scenes say by name is in their signature too: a canvas or its database renamed is drawn anew; so is the shape chosen
    return canvasProviderBuild(shown, { relationShape, signature: JSON.stringify([shown.canvas.id, shown.canvas.time, shown.canvas.isSystemColumnShown, shown.canvas.name, shown.database.name, language.code, relationShape]) });
  }, [shown, language.code, relationShape]); // eslint-disable-line react-hooks/exhaustive-deps
  // how many things its relationships draw, for the warning of a shape past what it draws well
  const relationCount = useMemo(() => {
    if (!provider) return 0;
    const { model, db } = canvasModelOf(shown);
    return migrationRelationCountOf(model, db);
  }, [provider]); // eslint-disable-line react-hooks/exhaustive-deps
  const barTrailing = useMemo(() => (provider ? relationBarOf(shown.canvas.id, relationCount) : undefined), [provider, relationCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const source = useMemo(() => (shown?.canvas.origin === 'user' && shown.itemList.length ? JSON.stringify(canvasDiagramOf(shown)) : ''), [shown]);
  const look = provider ? <DiagramScenes provider={provider} onStore={onStore} height={height} barTrailing={barTrailing} />
    : source ? <DiagramView key={`${shown.canvas.id}:${shown.versionList?.[0]?.versionId}`} source={source} viewKey={`canvas:${shown.canvas.id}`} height={height} isFill={isFill} />
      : null;
  return (
    <Box sx={{ position: 'relative', height: isFill || !height ? '100%' : height, minHeight: 0 }}>
      {look}
      {(isLoading || isDrawing) && <CanvasCover text={isLoading ? loadingText || t('Loading the canvas…') : t('Drawing the canvas…')} />}
    </Box>
  );
});

const originLabel = (canvas) => (canvas.origin === 'action' ? 'made by a scan' : 'made by hand');

// the tables of the database a canvas does not hold, found by words: what the panel of a double
// click offers (a source of the create panel of the card diagram framework). The names are those
// listed last; a table chosen is read from the database then, so one that is gone is refused there
function useTableSource({ database, dataRef, onAdded }) {
  const listRef = useRef(null);
  return useMemo(() => {
    const listRead = async (isForced) => {
      if (!listRef.current || isForced) {
        let listed = await store.call('database/table/list', { id: database, isRead: false });
        // never listed, or asked for again: the names are read from the database now
        if (!listed.time || isForced) {
          await store.call('database/action/run', { id: database, action: 'scan-table-list' });
          listed = await store.call('database/table/list', { id: database, isRead: false });
        }
        listRef.current = listed;
      }
      return listRef.current;
    };
    const again = { id: 'again', label: t('Read the table names again'), run: () => listRead(true) };
    // the tables the canvas does not hold, found by words: for the entries of the list, and for the state of the action
    const tableSearch = async (text, max) => {
      const listed = await listRead(false);
      const held = new Set((dataRef.current?.tableList ?? []).map((one) => one.logical));
      const wordList = wordListOf(text);
      const found = listed.tableList.filter((one) => !held.has(one.logical) && nameMatch({ name: one.name, sub: one.logical }, wordList));
      const entryList = found.slice(0, max).map((one) => ({ id: one.logical, label: one.name || one.logical, description: one.logical, icon: Table2 }));
      const time = timeShort(listed.time);
      if (found.length === 0) return { entryList, note: t('No table by these words among the {count} names listed {time}.', { count: listed.tableList.length, time }), actionList: [again] };
      return { entryList, note: found.length > entryList.length ? t('{count} more: type to narrow them. Names listed {time}.', { count: found.length - entryList.length, time }) : t('Names listed {time}.', { time }), actionList: [again] };
    };
    // tables read from the database now and put into the drawing being edited, at a place
    const tableAdd = async (logicalList, position, editor) => {
      const next = await store.call('canvas/table/add', { database, id: dataRef.current.canvas.id, tableList: logicalList });
      onAdded(next);
      const { model, db } = canvasModelOf(next);
      const synced = migrationCanvasSync(editor.store.value, model, db, { position, erColumnCountMax: COLUMN_COUNT_MAX });
      const { diagram, reportList } = canvasArrangeAfterAdd(synced.diagram, db);
      editor.change(() => {
        const changed = editor.store.graphSet({ nodes: diagram.nodes, connections: diagram.connections });
        if (changed && reportList.length) editor.store.message = reportList.map((item) => item.message).join(' · ');
        return changed;
      });
    };
    const sourceList = [{
      id: 'table',
      label: t('Tables of the database'),
      placeholder: t('Search for a table of the database, or a node to add'),
      isBeforeKinds: true,
      search: (text) => tableSearch(text, SEARCH_ENTRY_MAX),
      choose: (entry, position, editor) => tableAdd([entry.entryId], position, editor).catch((error) => store.errorNote(error)),
    }];
    // an action of the panel: several tables at once. The panel goes into a state where tables are
    // found and ticked, then taken together
    const actionList = [{
      id: 'table-add',
      label: t('Add tables'),
      description: t('Several tables of the database at once'),
      icon: ListPlus,
      keywordList: ['table', 'several', 'many', 'list'],
      start: () => ({
        id: 'table-add',
        label: t('Add tables'),
        placeholder: t('Find tables to tick'),
        isMulti: true,
        search: (text) => tableSearch(text, 200),
        commitLabel: (count) => t('Add {count} tables', { count }),
        commit: (entryList, api) => tableAdd(entryList.map((entry) => entry.id), api.position, api.editor),
      }),
    }];
    return { sourceList, actionList };
  }, [database, dataRef, onAdded]);
}

// a canvas of a person, in the editor
const CanvasEditor = observer(function CanvasEditor({ data, loadKey, barElement, createRequest, onData, onDone }) {
  const database = data.canvas.database;
  const dataRef = useRef(data);
  dataRef.current = data;
  const [status, setStatus] = useState({ status: 'editing', message: '' });
  // read once per load: the editor holds the draft from then on
  const source = useMemo(() => JSON.stringify(canvasDiagramOf(dataRef.current)), [loadKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const { sourceList: createSourceList, actionList: createActionList } = useTableSource({ database, dataRef, onAdded: onData });
  const save = useCallback(async (report) => {
    setStatus({ status: 'submitting', message: '' });
    try {
      const diagram = yamlParse(report.raw);
      const next = await store.call('canvas/save', { database, id: dataRef.current.canvas.id, diagram, tableList: migrationCanvasTableListOf(diagram, dataRef.current.database.id) });
      setStatus({ status: 'editing', message: '' });
      onDone(next);
      store.refresh();
    } catch (error) {
      setStatus({ status: 'error', message: error.message });
    }
  }, [database, onDone]);
  return (
    <Box sx={{ position: 'relative', height: '100%', minHeight: 0 }}>
      <DiagramEdit key={loadKey} source={source} viewKey={`canvas:${data.canvas.id}`} barElement={barElement} createSourceList={createSourceList} createActionList={createActionList} createRequest={createRequest}
        status={status.status} message={status.message} onSave={save} onCancel={() => onDone(null)} />
    </Box>
  );
});

// what a scan result or a canvas is shown with, remembered (ui_state_entry.yaml database.readingChosen)
const READING_CHOSEN = 'database.readingChosen';

export const CanvasDetail = observer(function CanvasDetail({ database: databaseId, id }) {
  const [data, setData] = useState(null);
  const [loadKey, setLoadKey] = useState(0);
  const [switchStore, setSwitchStore] = useState(null);
  const [menuAnchor, setMenuAnchor] = useState(null);
  const [tableAnchor, setTableAnchor] = useState(null);
  const [barElement, setBarElement] = useState(null);
  // a canvas of a person is looked at, and changed only while it is being edited: Edit (or a double
  // click on it) starts, Save and Cancel end
  const [isEditing, setIsEditing] = useState(false);
  // the panel of the editor asked for in the state of an action (Add tables… of the header)
  const [createRequest, setCreateRequest] = useState(null);
  const path = canvasPathOf(databaseId, id);
  const load = useCallback(async () => {
    const next = await store.call('canvas/get', { database: databaseId, id }).catch((error) => ({ error: error.message }));
    setData(next);
    setLoadKey((count) => count + 1);
  }, [databaseId, id]);
  useEffect(() => { setData(null); setSwitchStore(null); setIsEditing(false); load(); }, [load]);
  // the scope it is looked at through (doc/dmt_core_scope.md#narrowing-a-view): remembered with the
  // overview of the database, alike; the canvas as narrowed is read beside the whole of it, which an
  // edit works on
  const chosenScope = readingChosenRead(uiState.get(READING_CHOSEN), databaseId, id).scope;
  const [scopeList, setScopeList] = useState([]);
  useEffect(() => { store.call('scope/list', { holder: databaseId }).then((out) => setScopeList(out.scopeList ?? [])).catch(() => setScopeList([])); }, [databaseId, store.refreshCount]);
  const [scoped, setScoped] = useState(null);
  const scopeType = scanTypeOf(data?.canvas);
  const scopeKey = chosenScope && data?.canvas ? JSON.stringify([chosenScope, data.canvas.time, loadKey]) : '';
  useEffect(() => {
    if (!scopeKey) { setScoped(null); return undefined; }
    let isLive = true;
    setScoped((old) => (old ? { ...old, isLoading: true } : { isLoading: true }));
    store.call('canvas/get', { database: databaseId, id, [scopeType === 'choice' ? 'choiceScope' : 'tableScope']: chosenScope })
      .then((next) => { if (isLive) setScoped({ data: next }); }).catch((error) => { if (isLive) setScoped({ error: error.message }); });
    return () => { isLive = false; };
  }, [scopeKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const scopeChoose = (scope) => uiState.set(READING_CHOSEN, readingChosenWrite(uiState.get(READING_CHOSEN), databaseId, id, { scope }));
  // a name changed elsewhere (the rename form) is read with everything else
  const nameNow = store.graph.get(path)?.label;
  useEffect(() => { if (data?.canvas && nameNow && nameNow !== data.canvas.name) setData({ ...data, canvas: { ...data.canvas, name: nameNow } }); }, [nameNow]); // eslint-disable-line react-hooks/exhaustive-deps
  // made the head elsewhere, or a version removed (the versions form): what the canvas is now is read again
  const summary = store.canvasList.find((one) => one.id === id);
  useEffect(() => { if (data?.canvas && summary && (summary.time !== data.canvas.time || summary.versionCount !== data.versionList.length)) load(); }, [summary?.time, summary?.versionCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const onReload = useCallback((next) => { if (next) { setData(next); setLoadKey((count) => count + 1); } else load(); }, [load]);
  if (!data) return <Page kind="canvas" title={store.graph.get(path)?.label ?? id} lead={t('Reading…')} />;
  if (data.error) return <Page kind="canvas" title={id} lead={data.error} />;
  const { canvas, database } = data;
  const isUser = canvas.origin === 'user';
  const act = (key, name, param, success) => store.run(key, async () => { onReload(await store.call(name, { database: databaseId, id, ...param })); store.refresh(); }, success);
  // what the scene shown is about: a table of the canvas (the canvases of scans have scenes)
  const logical = switchStore?.pathCurrent?.startsWith(`${ROOT}/`) ? switchStore.pathCurrent.slice(ROOT.length + 1).split('/')[0].split('@')[0] : '';
  // what is drawn: the canvas as narrowed by its scope, else the whole of it (the chip of its tables lists it)
  const drawn = chosenScope && scoped?.data ? scoped.data : data;
  const tableShown = drawn.tableList.find((one) => one.logical === logical);
  const notInSchemaList = drawn.tableList.filter((one) => !one.isInSchema).map((one) => one.logical);
  const schemaReason = data.isSchemaBound ? '' : 'The workspace has no migration schema yet.';
  const changeLast = data.changeList[0];
  const refresh = () => store.run('canvas-refresh', async () => {
    const next = await store.call('canvas/refresh', { database: databaseId, id });
    onReload(next);
    await store.refresh();
    return next;
  }, (next) => (next.changeList[0]?.count ? t('Read again: {count} changes since {time}.', { count: next.changeList[0].count, time: timeShort(next.changeList[0].timeFrom) }) : t('Read again: nothing changed.')));
  return (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', px: 3, py: 1.5, flex: 'none', flexWrap: 'wrap', rowGap: 1 }}>
        <ResourceIcon kind="canvas" size={30} />
        <Box sx={{ minWidth: 0 }}>
          <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
            <Typography noWrap sx={{ fontSize: 17, fontWeight: 600, lineHeight: 1.25 }}>{canvas.name}</Typography>
            {(canvas.isExample || database.isExample) && <ExampleMark />}
            <RenameButton path={path} name={canvas.name} size={15} />
          </Stack>
          <Typography noWrap variant="caption" color="text.secondary" component="div">
            {canvas.time ? t('{origin} · read {time}', { origin: t(originLabel(canvas)), time: timeShort(canvas.time) }) : t(originLabel(canvas))}
          </Typography>
        </Box>
        <Chip icon={<ResourceIcon kind="database" size={18} />} label={database.name} onClick={() => store.go(`/database/${database.id}`)} sx={{ pl: 0.5 }} />
        <Chip icon={<TableRowsOutlined sx={{ fontSize: 15 }} />} label={drawn.tableList.length === 0 && drawn.canvas.choiceCount ? t('{count} option sets', { count: drawn.canvas.choiceCount }) : t('{count} tables', { count: drawn.tableList.length })} onClick={(event) => setTableAnchor(event.currentTarget)} disabled={drawn.tableList.length === 0} />
        {/* the scope it is looked at through: a table scope, an option set scope for a scan of option sets alone */}
        <ScopeViewChip type={scopeType} holderList={[{ holder: databaseId, label: database.name, scopeList, path: `/database/${databaseId}` }]} value={chosenScope} onChange={scopeChoose}
          countText={scoped?.data?.concern ? (scopeType === 'choice' ? `${scoped.data.concern.choiceCount}/${scoped.data.concern.choiceTotal}` : `${scoped.data.concern.tableCount}/${scoped.data.concern.tableTotal}`) : ''}
          selected={scoped?.data ? { missingCount: (scoped.data.problemList ?? []).filter((one) => one.level === 'warning').length } : null} isLoading={Boolean(scoped?.isLoading)}
          disabled={isUser && isEditing} disabledWhy={t('While it is edited, the whole canvas is drawn: save or cancel to look at it through a scope.')} />
        <Box sx={{ flex: 1 }} />
        {tableShown && (tableShown.isInSchema
          ? <Chip icon={<CheckOutlined sx={{ fontSize: 15 }} />} color="success" label={t('in the migration schema')} />
          : <Tooltip title={t(schemaReason)} disableInteractive><span><ActionButton icon={<PlaylistAddOutlined />} disabled={Boolean(schemaReason)} onClick={() => store.dialogOpen('schema-import', { database: databaseId, tableList: [tableShown.logical] })}>{t('Add to the migration schema')}</ActionButton></span></Tooltip>)}
        {/* the bar of the editor of a canvas made by hand stands here: unsaved or not, undo, redo, add, arrange, save */}
        {isUser && <Box ref={setBarElement} className="dmt-diagram dmt-edit-bar" sx={{ flex: 'none', display: isEditing ? 'block' : 'none' }} />}
        {isUser && !isEditing && (
          <>
            <ActionButton icon={<PlaylistAddOutlined />} disabled={!database.connection} disabledWhy={t('The database is reached by no connection yet: bind one on its page.')} onClick={() => { setCreateRequest({ actionId: 'table-add', key: Date.now() }); setIsEditing(true); }}>{t('Add tables…')}</ActionButton>
            <Tooltip title={t('Move its cards, add notes and lines, add a table where you double-click, take one off')} disableInteractive>
              <span><ActionButton icon={<EditOutlined />} variant="contained" onClick={() => { setCreateRequest(null); setIsEditing(true); }}>{t('Edit')}</ActionButton></span>
            </Tooltip>
          </>
        )}
        <Tooltip title={t('Read its tables from the database again: a new version, keeping what changed')} disableInteractive>
          <span><IconButton size="small" disabled={!database.connection || (isUser && data.tableList.length === 0) || Boolean(store.busy['canvas-refresh'])} onClick={refresh} sx={{ borderRadius: 1.5 }}>
            {store.busy['canvas-refresh'] ? <CircularProgress size={16} thickness={5} /> : <RefreshOutlined sx={{ fontSize: 19 }} />}
          </IconButton></span>
        </Tooltip>
        <Tooltip title={t('What changed between the readings of this canvas')} disableInteractive>
          <IconButton size="small" onClick={() => store.dialogOpen('canvas-change', { name: canvas.name, changeList: data.changeList, versionList: data.versionList })} sx={{ borderRadius: 1.5 }}>
            <Badge color="warning" variant="dot" invisible={!changeLast?.count}><HistoryOutlined sx={{ fontSize: 19 }} /></Badge>
          </IconButton>
        </Tooltip>
        <IconButton size="small" onClick={(event) => setMenuAnchor(event.currentTarget)} sx={{ borderRadius: 1.5 }}><MoreHoriz sx={{ fontSize: 20 }} /></IconButton>
      </Stack>
      <Box sx={{ flex: 1, minHeight: 0, px: 3, pb: 3 }}>
        {isUser && isEditing
          ? (barElement && <CanvasEditor data={data} loadKey={loadKey} barElement={barElement} createRequest={createRequest} onData={setData} onDone={(next) => { setIsEditing(false); setCreateRequest(null); onReload(next); }} />)
          : isUser && data.itemList.length === 0
            ? (
              <Stack spacing={0.75} sx={{ height: '100%', alignItems: 'center', justifyContent: 'center', textAlign: 'center', border: 1, borderStyle: 'dashed', borderColor: 'divider', borderRadius: 2 }}>
                <Typography sx={{ fontSize: 15, fontWeight: 600 }}>{t('An empty canvas')}</Typography>
                <Typography variant="body2" color="text.secondary">{t('Add tables of {name} to it: several at once with "Add tables…", or one by one while editing, by a double click where it should stand.', { name: database.name })}</Typography>
              </Stack>
            )
          : scoped?.error
            ? <Alert severity="error">{scoped.error}</Alert>
          : chosenScope && scoped?.data && scoped.data.itemList.length === 0
            ? (
              <Box sx={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', border: 1, borderStyle: 'dashed', borderColor: 'divider', borderRadius: 2 }}>
                <Typography variant="body2" color="text.secondary">{t('Nothing of the canvas is in the scope chosen.')}</Typography>
              </Box>
            )
          : isUser
            ? <Box sx={{ height: '100%' }} onDoubleClick={() => { setCreateRequest(null); setIsEditing(true); }} title={t('Double-click to edit')}><CanvasLook data={chosenScope ? scoped?.data ?? null : data} isLoading={Boolean(chosenScope && !scoped?.data)} loadingText={t('Narrowing it to the scope…')} isFill /></Box>
          : data.itemList.length > 0
            ? <CanvasLook data={chosenScope ? scoped?.data ?? null : data} isLoading={Boolean(chosenScope && !scoped?.data)} loadingText={t('Narrowing it to the scope…')} onStore={setSwitchStore} />
            : (
              <Box sx={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', border: 1, borderStyle: 'dashed', borderColor: 'divider', borderRadius: 2 }}>
                <Typography variant="body2" color="text.secondary">{t('This scan found no table.')}</Typography>
              </Box>
            )}
      </Box>
      <Menu anchorEl={tableAnchor} open={Boolean(tableAnchor)} onClose={() => setTableAnchor(null)} slotProps={{ paper: { sx: { maxHeight: 440, minWidth: 320 } } }}>
        {drawn.tableList.slice(0, 200).map((one) => (
          <MenuItem key={one.logical} dense selected={one.logical === logical} onClick={() => { setTableAnchor(null); if (switchStore) switchStore.pathSet(`${ROOT}/${one.logical}`); else store.dialogOpen('table-detail', { database: databaseId, table: one.logical }); }}>
            <ListItemText primary={one.name} secondary={`${one.logical} · ${timeShort(one.timeRead)}`} slotProps={{ primary: { noWrap: true, sx: { fontSize: 13 } }, secondary: { noWrap: true, sx: { fontSize: 11.5 } } }} />
            {one.isInSchema && <Tooltip title={t('In the migration schema')} disableInteractive><CheckOutlined sx={{ fontSize: 15, color: 'success.main', ml: 2 }} /></Tooltip>}
          </MenuItem>
        ))}
        {drawn.tableList.length > 200 && <MenuItem dense disabled>{t('{count} more', { count: drawn.tableList.length - 200 })}</MenuItem>}
        {notInSchemaList.length > 0 && notInSchemaList.length <= 60 && <Divider />}
        {notInSchemaList.length > 0 && notInSchemaList.length <= 60 && (
          <MenuItem dense disabled={Boolean(schemaReason)} onClick={() => { setTableAnchor(null); store.dialogOpen('schema-import', { database: databaseId, tableList: notInSchemaList }); }}>
            <ListItemIcon><PlaylistAddOutlined sx={{ fontSize: 18 }} /></ListItemIcon>
            <ListItemText primary={t('Add the {count} not in the migration schema…', { count: notInSchemaList.length })} slotProps={{ primary: { sx: { fontSize: 13 } } }} />
          </MenuItem>
        )}
      </Menu>
      <Menu anchorEl={menuAnchor} open={Boolean(menuAnchor)} onClose={() => setMenuAnchor(null)} onClick={() => setMenuAnchor(null)}>
        <MenuItem dense onClick={() => store.run('canvas-duplicate', async () => { const out = await store.call('canvas/duplicate', { database: databaseId, id }); await store.refresh(); store.go(canvasPathOf(databaseId, out.id)); })}>
          <ListItemIcon><ContentCopyOutlined sx={{ fontSize: 18 }} /></ListItemIcon>{isUser ? t('Duplicate') : t('Duplicate as a canvas of my own')}
        </MenuItem>
        <MenuItem dense onClick={() => act('canvas-system', 'canvas/update', { isSystemColumnShown: !canvas.isSystemColumnShown })}>
          <ListItemIcon><VisibilityOutlined sx={{ fontSize: 18 }} /></ListItemIcon>{canvas.isSystemColumnShown ? t('Leave out the system columns') : t('Draw the system columns too')}
        </MenuItem>
        <MenuItem dense onClick={() => store.dialogOpen('item-version', { database: databaseId, itemKey: `canvas.${id}`, name: canvas.name })}>
          <ListItemIcon><HistoryOutlined sx={{ fontSize: 18 }} /></ListItemIcon>{t('Versions…')}
        </MenuItem>
        <Divider />
        <MenuItem dense onClick={() => store.dialogOpen('canvas-remove', { database: databaseId, id, name: canvas.name })} sx={{ color: 'error.main' }}><ListItemIcon><DeleteOutline sx={{ fontSize: 18, color: 'error.main' }} /></ListItemIcon>{t('Remove…')}</MenuItem>
      </Menu>
    </Box>
  );
});
