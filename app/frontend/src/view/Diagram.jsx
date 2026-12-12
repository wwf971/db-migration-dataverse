// Diagrams (doc/dmt_core_diagram.md): explanations drawn with the card diagram framework, held by the
// workspace or imported from a doc page or a file, attached to any resource. The list of them and of
// the places they are imported from; the page of one, drawn by its format, with the state of its
// import (found, changed, missing, not found) and what it explains; the section of the diagrams
// attached to a resource, on the page of that resource; the forms making, editing, relinking,
// attaching one.
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import ButtonBase from '@mui/material/ButtonBase';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddLinkOutlined from '@mui/icons-material/AddLinkOutlined';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import ExpandMoreOutlined from '@mui/icons-material/ExpandMoreOutlined';
import LinkOffOutlined from '@mui/icons-material/LinkOffOutlined';
import LinkOutlined from '@mui/icons-material/LinkOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import SyncOutlined from '@mui/icons-material/SyncOutlined';
import { parse as yamlParse, stringify as yamlStringify } from 'yaml';
import { switchDocNormalize, switchProviderFromDoc } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/SwitchData.js';
import { migrationModelBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationData.js';
import { migrationProviderBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationScenes.js';
import { ActionButton, ActionMenu, DataTable, DetailDialog, Empty, FormDialog, KeyValue, NameCell, Page, ResourceIcon, ResourceLink, Section, SelectField, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { CheckList, NameField, nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { CodeEditor } from '@wwf971/react-comp-misc/mui/CodeEditor.jsx';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { listPlace } from '../list-place.js';
import { DiagramScenes, DiagramView } from '../diagram/DiagramHost.jsx';
import { act } from './dialog-act.js';
import { KIND } from '../resource.js';
import { ResourceExportButton, ResourceImportButton } from '../file/FileAction.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';

export const DIAGRAM_FORMAT_LIST = [
  { value: 'card-diagram', label: 'One diagram' },
  { value: 'card-diagram-switch', label: 'Scenes of the flexible switch' },
  { value: 'card-diagram-animation', label: 'An animation' },
  { value: 'migration-scenes', label: 'Scenes of a migration object' },
];
const formatLabelOf = (format) => t(DIAGRAM_FORMAT_LIST.find((one) => one.value === format)?.label ?? format ?? '');
const IMPORT_STATE = {
  found: { severity: 'success', status: 'done', label: 'found' },
  changed: { severity: 'info', status: 'warning', label: 'changed at its source' },
  missing: { severity: 'warning', status: 'failed', label: 'source missing' },
  'not-found': { severity: 'warning', status: 'failed', label: 'not found in its source' },
};
// what a new held diagram starts from, by its format
const TEMPLATE = {
  'card-diagram': { version: 1, nodes: [{ id: 'a', renderer: { type: 'card-note' }, position: { x: 0, y: 0 }, size: { width: 200, height: 'auto' }, data: { title: 'A step', tone: 'blue' }, handles: [{ id: 'out', direction: 'out', anchor: { side: 'right' } }] },
    { id: 'b', renderer: { type: 'card-note' }, position: { x: 300, y: 0 }, size: { width: 200, height: 'auto' }, data: { title: 'The next', tone: 'green' }, handles: [{ id: 'in', direction: 'in', anchor: { side: 'left' } }] }],
  connections: [{ id: 'a-b', source: { nodeId: 'a', handleId: 'out' }, target: { nodeId: 'b', handleId: 'in' } }] },
  'card-diagram-switch': { version: 1, sceneList: [{ path: '/overview', label: 'Overview', diagram: { nodes: [{ id: 'a', renderer: { type: 'card-note' }, position: { x: 0, y: 0 }, size: { width: 200, height: 'auto' }, data: { title: 'A scene', tone: 'blue' } }] } }] },
  'card-diagram-animation': { version: 1, diagram: { nodes: [{ id: 'a', renderer: { type: 'operator' }, position: { x: 0, y: 0 }, data: { label: 'From' } }], connections: [] }, stateList: [{ id: 'start', name: 'Start' }] },
};

// ---------- drawing one, by its format

// the scenes of a document of the flexible switch, or of the items of a migration object; null when it cannot be read
function providerOf(format, data, signature) {
  if (format === 'card-diagram-switch') return switchProviderFromDoc(switchDocNormalize(data), { signature });
  if (format === 'migration-scenes') return migrationProviderBuild(migrationModelBuild(data.category || 'example', data.itemList || []), { signature });
  return null;
}

// the text of one diagram as its block reads it: of version 1 when it does not say
const sourceOf = (data) => JSON.stringify({ version: 1, nodes: [], ...(data || {}) });

export const DiagramBody = observer(function DiagramBody({ diagram, height = 560 }) {
  const signature = `${diagram.id}:${diagram.versionList?.[0]?.versionId ?? ''}:${diagram.import?.hash ?? ''}`;
  const drawn = useMemo(() => {
    try {
      const provider = providerOf(diagram.format, diagram.data, signature);
      return { provider };
    } catch (error) {
      return { error: error.message };
    }
  }, [diagram.format, diagram.data, signature]);
  if (!diagram.data) return <Empty>{t('Nothing to draw.')}</Empty>;
  if (drawn.error) return <Alert severity="error">{t('It cannot be drawn: {reason}', { reason: drawn.error })}</Alert>;
  // the host of the scenes is as high as its place
  if (drawn.provider) return <Box sx={{ height }}><DiagramScenes provider={drawn.provider} height={height} /></Box>;
  if (diagram.format === 'card-diagram-animation') {
    return (
      <Stack spacing={1}>
        <Alert severity="info">{t('An animation is drawn here as its diagram, every card shown, without its states: the app has no player of animations. Open it in a doc page to play it.')}</Alert>
        <DiagramView key={signature} source={sourceOf(diagram.data.diagram)} viewKey={`diagram:${diagram.id}`} height={height} />
      </Stack>
    );
  }
  return <DiagramView key={signature} source={sourceOf(diagram.data)} viewKey={`diagram:${diagram.id}`} height={height} />;
});

// where an imported diagram came from, in words
function locatorText(locator) {
  if (!locator) return '';
  if (locator.object) return t('the object {object}{category}', { object: locator.object, category: locator.category ? ` · ${locator.category}` : '' });
  if (locator.file) return locator.file;
  return t('{document}, block {index}{title}', { document: locator.document, index: (locator.block ?? 0) + 1, title: locator.title ? ` (${locator.title})` : '' });
}

// ---------- the list

const useImportState = (diagramList) => {
  const [stateById, setStateById] = useState({});
  useEffect(() => {
    let isLive = true;
    const imported = diagramList.filter((one) => one.origin === 'import');
    Promise.all(imported.map((one) => store.call('diagram/get', { id: one.id }).then((out) => [one.id, out.import?.status]).catch(() => [one.id, null])))
      .then((pairList) => { if (isLive) setStateById(Object.fromEntries(pairList)); });
    return () => { isLive = false; };
  }, [diagramList]);
  return stateById;
};

export const DiagramList = observer(function DiagramList() {
  const diagramList = store.listShown(store.diagramList);
  const stateById = useImportState(diagramList);
  const [sourceList, setSourceList] = useState(null);
  useEffect(() => { store.call('diagram/source/list').then((out) => setSourceList(out.sourceList)).catch(() => setSourceList([])); }, [store.refreshCount]);
  return (
    <Page kind="diagram" title={t('Diagrams')}
      lead={t('Explanations drawn as card diagrams, each attached to the resources it explains: held by the workspace, or imported from a doc page or a file, keeping what it took last so it is drawn whatever became of its source. A diagram is never needed: nothing reads it but a person.')}
      action={<>
        <ActionButton icon={<AddOutlined />} variant="contained" onClick={() => store.dialogOpen('diagram-create')}>{t('New diagram')}</ActionButton>
        <ResourceImportButton />
        <ResourceExportButton resourceList={diagramList.map((one) => ({ kind: 'diagram', key: one.id, name: one.name, path: `/diagram/${one.id}` }))} />
      </>}>
      <Section>
        {/* in the order a person gives them, those of each data folder among themselves (doc/dmt_core.md#the-order-of-a-list) */}
        <ReorderTable rowList={diagramList} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/diagram/${row.id}`)} empty="No diagram yet."
          onReorder={(next, { row, to }) => store.orderMove('diagram/move', { next, to, row, listKey: 'diagramList', ...store.orderInFolderOf(row) })} disabledWhy={store.orderWhy} labelOf={(row) => row.name}
          columnList={[
            // a long name (a document and its scene) breaks between its words where the table is short of room
            { key: 'name', title: 'Diagram', render: (row) => <NameCell name={row.name} isExample={row.isExample} isWrapAllowed /> },
            { key: 'format', title: 'Drawn as', isNoWrap: true, render: (row) => formatLabelOf(row.format) },
            { key: 'origin', title: 'Held or imported', render: (row) => (row.origin === 'import'
              ? <Stack direction="row" spacing={1} useFlexGap sx={{ alignItems: 'center', flexWrap: 'wrap', minWidth: 200 }}><span>{t('from {source}', { source: row.import?.sourceName ?? '' })}</span>
                {stateById[row.id] && <StatusChip status={IMPORT_STATE[stateById[row.id]]?.status} label={IMPORT_STATE[stateById[row.id]]?.label} />}</Stack>
              : t('held')) },
            { key: 'attachList', title: 'Explains', render: (row) => <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.25 }}>{(row.attachList || []).map((path) => <ResourceLink key={path} path={path} />)}</Box> },
          ]} />
      </Section>
      <Section title={t('Where they are imported from')} lead={t('A doc page (a folder) or a file, named once by a path relative to the workspace or absolute: every diagram imported from it follows when it is relinked.')}>
        {sourceList === null ? null : (
          <ReorderTable rowList={sourceList} rowKey={(row) => row.id} empty="No source yet: import a diagram to name one."
            onReorder={(next, { row, to }) => store.orderMove('diagram/source/move', { next, to, row, ...store.orderInFolderOf(row), onPlace: (beside) => setSourceList(listPlace(sourceList, row.id, beside)) })}
            disabledWhy={store.orderWhy} labelOf={(row) => row.name}
            columnList={[
              { key: 'name', title: 'Import source', render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
              { key: 'path', title: 'Path', render: (row) => <Tooltip title={row.pathResolved} disableInteractive><Box component="span" sx={{ whiteSpace: 'nowrap' }}>{row.path}</Box></Tooltip> },
              { key: 'status', title: 'State', isNoWrap: true, render: (row) => <StatusChip status={row.status === 'found' ? 'done' : 'failed'} label={row.status === 'found' ? 'found' : 'not there'} /> },
              { key: 'diagramCount', title: 'Diagrams', isNum: true },
              { key: 'relink', title: '', isNoWrap: true, render: (row) => <ActionButton isCompact icon={<LinkOutlined />} onClick={() => store.dialogOpen('diagram-source-relink', { id: row.id })}>{t('Relink…')}</ActionButton> },
            ]} />
        )}
      </Section>
    </Page>
  );
});

// ---------- the page of one

export const DiagramDetail = observer(function DiagramDetail({ id }) {
  const [data, setData] = useState(null);
  useEffect(() => { setData(null); }, [id]);
  useEffect(() => { store.call('diagram/get', { id }).then(setData).catch((error) => setData({ error: error.message })); }, [id, store.refreshCount]);
  const path = `/diagram/${id}`;
  if (!data) return <Page kind="diagram" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="diagram" title={id} lead={data.error} />;
  const imported = data.import;
  const state = imported ? IMPORT_STATE[imported.status] : null;
  const reload = () => store.call('diagram/get', { id }).then(setData);
  const moreList = [
    ...(imported ? [{ id: 'locate', label: 'Take another place of its source…', icon: <LinkOutlined fontSize="small" /> }, { id: 'drop', label: 'Keep as held', icon: <LinkOffOutlined fontSize="small" /> }] : []),
    { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> },
  ];
  const onMore = (item) => {
    if (item.id === 'remove') store.dialogOpen('diagram-remove', { id, name: data.name });
    else if (item.id === 'drop') store.run('diagram-drop', async () => { await store.call('diagram/import/drop', { id }); await store.refresh(); }, 'It is held now: what it took last is its own.');
    else if (item.id === 'locate') store.dialogOpen('diagram-locate', { id, source: imported.source });
  };
  return (
    <Page kind="diagram" path={path} title={data.name} isExample={data.isExample}
      lead={data.description || t('{format}, {origin}.', { format: formatLabelOf(data.format), origin: imported ? t('imported from {source}', { source: imported.sourceName ?? '' }) : t('held by the workspace') })}
      action={<>
        {!imported && <ActionButton icon={<EditOutlined />} onClick={() => store.dialogOpen('diagram-edit', { id })}>{t('Edit…')}</ActionButton>}
        <ActionButton icon={<AddLinkOutlined />} onClick={() => store.dialogOpen('diagram-attach', { id })}>{t('Attach…')}</ActionButton>
        <ResourceExportButton kind="diagram" resourceKey={id} name={data.name} path={path} />
        <ActionMenu label="More" icon={<MoreHoriz />} itemList={moreList} onChoose={onMore} />
      </>}>
      {imported && (
        <Alert severity={state?.severity ?? 'info'} sx={{ mt: 3, alignItems: 'center' }}
          action={<Stack direction="row" spacing={1}>
            {imported.status === 'changed' && <ActionButton isCompact icon={<SyncOutlined />} busyKey="diagram-update" color="inherit" onClick={() => store.run('diagram-update', async () => { await store.call('diagram/import/refresh', { id }); await store.refresh(); await reload(); }, 'Taken again from its source.')}>{t('Update')}</ActionButton>}
            {(imported.status === 'missing' || imported.status === 'not-found') && <ActionButton isCompact icon={<LinkOutlined />} color="inherit" onClick={() => (imported.status === 'missing' ? store.dialogOpen('diagram-source-relink', { id: imported.source }) : store.dialogOpen('diagram-locate', { id, source: imported.source }))}>{t('Relink…')}</ActionButton>}
          </Stack>}>
          {imported.status === 'missing' && t('Its source is missing at {path}: drawn from what it took {time}.', { path: imported.sourcePath ?? '', time: timeShort(imported.timeImported) })}
          {imported.status === 'not-found' && t('Its source is there, but holds nothing at {place} any more: drawn from what it took {time}.', { place: locatorText(imported.locator), time: timeShort(imported.timeImported) })}
          {imported.status === 'changed' && t('Its source has another content now than what it took {time} from {place}.', { time: timeShort(imported.timeImported), place: locatorText(imported.locator) })}
          {imported.status === 'found' && t('As its source holds it: {place} of {source}, taken {time}.', { place: locatorText(imported.locator), source: imported.sourceName ?? '', time: timeShort(imported.timeImported) })}
        </Alert>
      )}
      <Box sx={{ mt: imported ? 2 : 3 }}>
        <DiagramBody diagram={data} height={620} />
      </Box>
      <Section title={t('What it explains')} action={<ActionButton isCompact icon={<AddLinkOutlined />} onClick={() => store.dialogOpen('diagram-attach', { id })}>{t('Attach…')}</ActionButton>}>
        {(data.attachList || []).length === 0 ? <Empty>{t('Attached to nothing yet.')}</Empty> : (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
            {data.attachList.map((one) => (
              <Card key={one} variant="outlined" sx={{ display: 'flex', alignItems: 'center', pr: 0.5 }}>
                <Box sx={{ px: 0.75, py: 0.5 }}><ResourceLink path={one} /></Box>
                <Tooltip title={t('Detach')} disableInteractive>
                  <IconButton size="small" aria-label={t('Detach')} onClick={() => store.run('diagram-detach', async () => { await store.call('diagram/detach', { id, path: one }); await store.refresh(); })}><CloseOutlined sx={{ fontSize: 15 }} /></IconButton>
                </Tooltip>
              </Card>
            ))}
          </Box>
        )}
      </Section>
      <Section title={t('Versions')} lead={t('Every change of the diagram, an import taken again too, is a version of its data item.')}>
        <DataTable rowList={data.versionList || []} rowKey={(row) => row.versionId}
          columnList={[{ key: 'time', title: 'When', isNoWrap: true, render: (row) => timeShort(row.time) }, { key: 'note', title: 'What', render: (row) => t(row.note) },
            { key: 'isHead', title: '', isNoWrap: true, render: (row) => (row.isHead ? <StatusChip status="done" label="what is drawn" /> : '') }]} />
      </Section>
    </Page>
  );
});

// ---------- attached to a resource, on its page

export const DiagramAttachedSection = observer(function DiagramAttachedSection({ path }) {
  const [isOpen, setIsOpen] = useState(false);
  const [detail, setDetail] = useState({});
  const attached = store.diagramList.filter((one) => (one.attachList || []).includes(path));
  useEffect(() => {
    if (!isOpen) return;
    for (const one of attached) {
      if (detail[one.id]) continue;
      store.call('diagram/get', { id: one.id }).then((out) => setDetail((before) => ({ ...before, [one.id]: out }))).catch(() => {});
    }
  }, [isOpen, attached.map((one) => one.id).join(',')]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Section title={t('Diagrams')}
      titleAction={attached.length > 0 && (
        <Tooltip title={isOpen ? t('Fold them') : t('Draw them here')} disableInteractive>
          <IconButton size="small" aria-expanded={isOpen} aria-label={isOpen ? t('Fold them') : t('Draw them here')} onClick={() => setIsOpen(!isOpen)}>
            <ExpandMoreOutlined sx={{ fontSize: 20, transform: isOpen ? 'rotate(180deg)' : 'none', transition: 'transform 120ms' }} />
          </IconButton>
        </Tooltip>
      )}
      action={<ActionButton isCompact icon={<AddLinkOutlined />} onClick={() => store.dialogOpen('diagram-attach', { path })}>{t('Attach a diagram…')}</ActionButton>}>
      {attached.length === 0 ? (
        <Typography variant="body2" color="text.secondary">{t('No diagram explains it. A diagram is never needed: attach one to explain it to a person.')}</Typography>
      ) : (
        <Stack spacing={1.5}>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
            {attached.map((one) => (
              <ButtonBase key={one.id} onClick={() => store.go(`/diagram/${one.id}`)} sx={{ gap: 1, px: 1.25, py: 0.75, border: 1, borderColor: 'divider', borderRadius: 1.5, '&:hover': { bgcolor: 'action.hover' } }}>
                <ResourceIcon kind="diagram" size={22} />
                <Box sx={{ textAlign: 'left', minWidth: 0 }}>
                  <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 500, maxWidth: 320 }}>{one.name}</Typography>
                  <Typography variant="caption" color="text.secondary" component="div">{formatLabelOf(one.format)}{one.origin === 'import' ? ` · ${t('imported')}` : ''}</Typography>
                </Box>
              </ButtonBase>
            ))}
          </Box>
          {isOpen && attached.map((one) => (
            <Card key={one.id} variant="outlined"><CardContent>
              <Typography variant="subtitle2" sx={{ mb: 1 }}>{one.name}</Typography>
              {detail[one.id] ? <DiagramBody diagram={detail[one.id]} height={420} /> : <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>}
            </CardContent></Card>
          ))}
        </Stack>
      )}
    </Section>
  );
});

// ---------- forms

// the box of the yaml of a diagram in a form: framed, as wide as the form
const EDITOR_BOX_SX = { border: 1, borderColor: 'divider', borderRadius: 1.5, overflow: 'hidden' };

const textOf = (data) => (data === undefined ? '' : yamlStringify(data, { lineWidth: 0 }));
const dataOf = (text) => {
  try {
    const data = yamlParse(text);
    return data && typeof data === 'object' ? { data } : { error: t('The text is no mapping.') };
  } catch (error) {
    return { error: error.message };
  }
};

// a new diagram: held (its yaml written here) or imported (a place a source offers)
const DiagramCreate = observer(function DiagramCreate({ attachPath, onClose }) {
  const [origin, setOrigin] = useState('held');
  const [name, setName] = useState('');
  const [format, setFormat] = useState('card-diagram');
  const [text, setText] = useState(textOf(TEMPLATE['card-diagram']));
  const [sourceListAll, setSourceList] = useState([]);
  // what it explains decides where it lies: the sources it may be imported from are of that data folder
  const attachNode = attachPath ? store.graph.get(attachPath) : null;
  const sourceList = attachPath ? store.listOfFolder(sourceListAll, store.folderOf(attachNode)) : sourceListAll;
  const [source, setSource] = useState('');
  const [path, setPath] = useState('');
  const [offer, setOffer] = useState(null);
  const [chosen, setChosen] = useState([]);
  useEffect(() => {
    store.call('diagram/source/list').then((out) => {
      setSourceList(out.sourceList);
      const first = attachPath ? store.listOfFolder(out.sourceList, store.folderOf(store.graph.get(attachPath)))[0] : out.sourceList[0];
      if (first) setSource(first.id);
    }).catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setOffer(null);
    setChosen([]);
    if (origin === 'import' && source) store.call('diagram/source/scan', { id: source }).then(setOffer).catch((error) => setOffer({ error: error.message }));
  }, [origin, source]);
  const placeholder = nameDefault('Diagram', store.diagramList);
  const parsed = origin === 'held' ? dataOf(text) : null;
  const attachList = attachPath ? [attachPath] : [];
  const sourceMake = () => store.run('diagram-source-make', async () => {
    const made = await store.call('diagram/source/create', { path: path.trim() });
    const out = await store.call('diagram/source/list');
    setSourceList(out.sourceList);
    setSource(made.id);
    setPath('');
  });
  const candidateList = (offer?.candidateList || []).map((one, index) => ({ ...one, key: String(index) }));
  return (
    <FormDialog title={t('New diagram')} width="md" busyKey="diagram-create" onClose={onClose}
      lead={!attachPath ? t('It lies in your data, kept out of git.') : attachNode?.isExample
        ? t('It will explain {name}, and lies in the example {example} with it: an example relates only to itself.', { name: t(attachNode.label), example: store.exampleLabel(attachNode) })
        : t('It will explain {name}. It lies in your data, kept out of git.', { name: attachNode ? t(attachNode.label) : attachPath })}
      actionLabel={origin === 'held' ? t('Make') : t('Import {count}', { count: chosen.length })} isDisabled={origin === 'held' ? Boolean(parsed?.error) : chosen.length === 0}
      onAction={() => (origin === 'held'
        ? act('diagram-create', () => store.call('diagram/create', { name: name.trim() || placeholder, format, data: parsed.data, attachList }), { go: (out) => `/diagram/${out.id}` })
        : act('diagram-create', () => store.call('diagram/import', { source, locatorList: candidateList.filter((one) => chosen.includes(one.key)).map((one) => one.locator), attachList }),
          { go: (out) => (out.diagramList.length === 1 ? `/diagram/${out.diagramList[0].id}` : '/diagram') }))}>
      <ToggleButtonGroup exclusive size="small" value={origin} onChange={(event, value) => value && setOrigin(value)} aria-label={t('Where the diagram comes from')}>
        <ToggleButton value="held">{t('Held: written here')}</ToggleButton>
        <ToggleButton value="import">{t('Imported from a doc page or a file')}</ToggleButton>
      </ToggleButtonGroup>
      {origin === 'held' ? (<>
        <NameField value={name} onChange={setName} placeholder={placeholder} />
        <SelectField label={t('Drawn as')} value={format} onChange={(value) => { setFormat(value); setText(textOf(TEMPLATE[value])); }} optionList={DIAGRAM_FORMAT_LIST.filter((one) => one.value !== 'migration-scenes').map((one) => ({ value: one.value, label: t(one.label) }))} />
        <Box sx={{ ...EDITOR_BOX_SX, height: 300 }}><CodeEditor value={text} onChange={setText} lang="text" label={t('The diagram, in yaml')} /></Box>
        {parsed?.error && <Typography variant="caption" color="error">{parsed.error}</Typography>}
      </>) : (<>
        <SelectField label={t('Import source')} value={source} onChange={setSource} emptyLabel={t('none yet: name one below')}
          optionList={sourceList.map((one) => ({ value: one.id, label: `${one.name} (${one.path})${one.status === 'missing' ? ` — ${t('not there')}` : ''}` }))} />
        <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
          <TextField label={t('Another source: its path')} value={path} onChange={(e) => setPath(e.target.value)} placeholder="./doc" sx={{ flex: 1 }}
            helperText={t('A doc page (its folder) or a yaml file, relative to the folder of the workspace, or absolute.')} />
          <ActionButton busyKey="diagram-source-make" variant="outlined" disabled={!path.trim()} disabledWhy={t('Type a path first.')} onClick={sourceMake} sx={{ height: 32, flex: 'none' }}>{t('Name it')}</ActionButton>
        </Stack>
        {offer?.error && <Alert severity="error">{offer.error}</Alert>}
        {offer && !offer.error && offer.status === 'missing' && <Alert severity="warning">{t('Nothing is at {path}.', { path: offer.pathResolved })}</Alert>}
        {offer && !offer.error && offer.status === 'found' && (
          <CheckList valueList={chosen} onChange={setChosen} empty={t('It offers no diagram: no block of a card diagram, no migration object.')}
            optionList={candidateList.map((one) => ({ value: one.key, label: one.label, note: `${formatLabelOf(one.format)}${one.isImported ? ` · ${t('imported already')}` : ''}` }))} />
        )}
      </>)}
    </FormDialog>
  );
});

const DiagramEdit = observer(function DiagramEdit({ id, onClose }) {
  const [data, setData] = useState(null);
  const [text, setText] = useState('');
  useEffect(() => { store.call('diagram/get', { id }).then((out) => { setData(out); setText(textOf(out.data)); }).catch((error) => { store.errorNote(error); onClose(); }); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  const parsed = dataOf(text);
  return (
    <DetailDialog title={t('Edit {name}', { name: data?.name ?? '' })} width="lg" actionLabel={t('Save')} busyKey="diagram-save" isDisabled={!data || Boolean(parsed.error)} onClose={onClose}
      onAction={() => act('diagram-save', () => store.call('diagram/update', { id, data: parsed.data }), { success: 'Saved: a new version.' })}>
      <Typography variant="body2" color="text.secondary">{t('{format}, in yaml: a new version of its data item when saved.', { format: formatLabelOf(data?.format) })}</Typography>
      <Box sx={{ ...EDITOR_BOX_SX, flex: 1, minHeight: 0 }}><CodeEditor value={text} onChange={setText} lang="text" label={t('The diagram, in yaml')} onSave={() => !parsed.error && act('diagram-save', () => store.call('diagram/update', { id, data: parsed.data }))} /></Box>
      {parsed.error && <Typography variant="caption" color="error">{parsed.error}</Typography>}
    </DetailDialog>
  );
});

const DiagramSourceRelink = observer(function DiagramSourceRelink({ id, onClose }) {
  const [source, setSource] = useState(null);
  const [path, setPath] = useState('');
  useEffect(() => { store.call('diagram/source/list').then((out) => { const one = out.sourceList.find((item) => item.id === id); setSource(one); setPath(one?.path ?? ''); }).catch(() => {}); }, [id]);
  return (
    <FormDialog title={t('Relink {name}', { name: source?.name ?? '' })} actionLabel={t('Relink')} busyKey="diagram-relink" isDisabled={!path.trim()} onClose={onClose}
      lead={t('Where the source is now: every diagram imported from it is looked for there. A path relative to the workspace travels with it; an absolute one stays on this machine.')}
      onAction={() => act('diagram-relink', () => store.call('diagram/source/update', { id, path: path.trim() }), { success: 'Relinked.' })}>
      {source && <KeyValue item={[['Now', source.path], ['Resolved to', source.pathResolved], ['State', source.status === 'found' ? 'found' : 'not there']]} />}
      <TextField label={t('Path')} value={path} onChange={(e) => setPath(e.target.value)} autoFocus />
    </FormDialog>
  );
});

// another place of the source of an imported diagram, or of another source
const DiagramLocate = observer(function DiagramLocate({ id, source: sourceGiven, onClose }) {
  const [sourceList, setSourceList] = useState([]);
  const [source, setSource] = useState(sourceGiven || '');
  const [offer, setOffer] = useState(null);
  const [chosen, setChosen] = useState('');
  useEffect(() => { store.call('diagram/source/list').then((out) => setSourceList(out.sourceList)).catch(() => {}); }, []);
  useEffect(() => { setOffer(null); setChosen(''); if (source) store.call('diagram/source/scan', { id: source }).then(setOffer).catch((error) => setOffer({ error: error.message })); }, [source]);
  const candidateList = (offer?.candidateList || []).map((one, index) => ({ ...one, key: String(index) }));
  const picked = candidateList.find((one) => one.key === chosen);
  return (
    <FormDialog title={t('Take another place')} actionLabel={t('Take it')} busyKey="diagram-locate" isDisabled={!picked} onClose={onClose}
      lead={t('The diagram takes what this place holds now: a new version.')}
      onAction={() => act('diagram-locate', () => store.call('diagram/import/locate', { id, locator: picked.locator, source }), { success: 'Taken.' })}>
      <SelectField label={t('Import source')} value={source} onChange={setSource} optionList={sourceList.map((one) => ({ value: one.id, label: `${one.name} (${one.path})` }))} />
      {offer?.status === 'missing' && <Alert severity="warning">{t('Nothing is at {path}.', { path: offer.pathResolved })}</Alert>}
      <SelectField label={t('Place')} value={chosen} onChange={setChosen} optionList={candidateList.map((one) => ({ value: one.key, label: `${one.label} — ${formatLabelOf(one.format)}` }))} />
    </FormDialog>
  );
});

// a diagram attached to a resource: from the page of the diagram (a resource chosen) or of the resource (a diagram chosen)
const DiagramAttach = observer(function DiagramAttach({ id, path, onClose }) {
  const [diagram, setDiagram] = useState(id || '');
  const [target, setTarget] = useState(path || '');
  // a diagram explains what lies in its own data folder (an example's diagram, its instance)
  const diagramFolder = diagram ? store.folderOf(store.diagramList.find((one) => one.id === diagram)) : '';
  const targetFolder = target ? store.folderOf(store.graph.get(target)) : '';
  const resourceList = store.listOfFolder(store.graph.nodeList.filter((node) => node.path !== '/' && !node.isCollection && !node.isBuiltIn && node.kind !== 'diagram' && !node.path.startsWith('/sql2fetchxml')), diagramFolder);
  const diagramList = store.listOfFolder(store.diagramList.filter((one) => !(one.attachList || []).includes(target)), targetFolder);
  return (
    <FormDialog title={id ? t('Attach to a resource') : t('Attach a diagram')} actionLabel={t('Attach')} busyKey="diagram-attach" isDisabled={!diagram || !target} onClose={onClose}
      lead={t('The diagram explains the resource: it is listed on its page, under Diagrams. Nothing else reads it.')}
      onAction={() => act('diagram-attach', () => store.call('diagram/attach', { id: diagram, path: target }), { success: 'Attached.' })}>
      {!id && <SelectField label={t('Diagram')} value={diagram} onChange={setDiagram} emptyLabel={t('none chosen')} optionList={diagramList.map((one) => ({ value: one.id, label: one.name }))} />}
      {!id && <Button variant="text" startIcon={<AddOutlined />} sx={{ alignSelf: 'flex-start' }} onClick={() => store.dialogOpen('diagram-create', { attachPath: target })}>{t('A new diagram, attached to it…')}</Button>}
      {!path && <SelectField label={t('Resource')} value={target} onChange={setTarget} emptyLabel={t('none chosen')}
        optionList={resourceList.map((node) => ({ value: node.path, label: `${t(KIND[node.kind]?.one ?? node.kind)} · ${t(node.label)}` }))} />}
    </FormDialog>
  );
});

function DiagramRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the diagram {name}?', { name: name ?? id })} lead={t('It leaves the workspace and the pages it is attached to; its files stay, marked deleted. Its source, if it was imported, is left as it is.')}
      actionLabel={t('Remove')} actionColor="error" busyKey="diagram-remove" onClose={onClose}
      onAction={() => act('diagram-remove', () => store.call('diagram/remove', { id }), { go: '/diagram' })} />
  );
}

export const diagramDialogs = {
  'diagram-create': DiagramCreate, 'diagram-edit': DiagramEdit, 'diagram-source-relink': DiagramSourceRelink, 'diagram-locate': DiagramLocate,
  'diagram-attach': DiagramAttach, 'diagram-remove': DiagramRemove,
};
