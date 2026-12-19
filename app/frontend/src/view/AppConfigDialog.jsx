// The settings (doc/dmt_impl_ui.md#the-settings), a dialog from the menu of the header line, in
// sections listed at its left:
//
//   General        what every tool shares (the language at the start)
//   Example data   the examples shown or hidden; the types an example is added of; the instances the
//                  workspace holds, each reset or removed on its own
//   Data folders   the workspace worked in, and the folders its resources are kept in (your data, each
//                  example instance, managed by the app); another workspace
//   {a tool}       the keys of one tool, for each tool the executable holds (Migration, Migration check)
//   Layers         the layers the values come from, in the order of the stack, and the one a change
//                  goes into
//
// A key says the section it is in (group, backend/dmt/core/app_config_declare.yaml). The config is a
// frontend object of layers (react-doc package app-config): the backend stacks them (app-config/get)
// and writes a value into the layer chosen (app-config/set). The example and the folders are asked of
// the workspace (example/list, data/folder/list) and changed through their apis.
import { useCallback, useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import FolderOutlined from '@mui/icons-material/FolderOutlined';
import FileOpenOutlined from '@mui/icons-material/FileOpenOutlined';
import LayersOutlined from '@mui/icons-material/LayersOutlined';
import RestartAltOutlined from '@mui/icons-material/RestartAltOutlined';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import SwapHorizOutlined from '@mui/icons-material/SwapHorizOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import VisibilityOffOutlined from '@mui/icons-material/VisibilityOffOutlined';
import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import { ActionButton, COMPACT_FIELD_SX, DataTable, DetailDialog, ExternalMark, SelectField, StatusChip, StickyHead, timeShort } from '@wwf971/react-comp-misc/mui';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { isApp } from '../api.js';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { MODE, TOOL } from '../tool.js';
import { CARD_ICON_BY_NAME } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CompactCard.jsx';

const PARTITION_TEXT = { shared: 'shared, kept by git', local: 'local, this checkout only' };
const layerLabel = (layer) => `${layer.label} (${t(layer.partition)})`;

// the sections: shared ones, then one per tool the executable holds (its keys of that group), then the layers
const SECTION_SHARED = [
  { id: 'general', label: 'General', what: 'What every tool of the app shares.', icon: TuneOutlined },
  { id: 'example', label: 'Example data', what: 'Resources made by the app to try it with no Dataverse at hand: examples of several types, each added as many times as wanted, reset or removed on its own, shown or hidden together.', icon: ScienceOutlined },
  { id: 'data', label: 'Data folders', what: 'The workspace the app works in, and the folders its resources are kept in.', icon: FolderOutlined },
];
const SECTION_LAYER = { id: 'layers', label: 'Layers', what: 'The values come from layers stacked in order, a later layer winning: shared layers (kept with the workspace by git), then local ones (this checkout only).', icon: LayersOutlined };
const toolSectionOf = (tool) => ({ id: tool.id, label: tool.label, what: 'The settings of this tool alone.', toolId: tool.id });

// a number typed is sent when it is left or Enter is pressed, and only when it is one
// a list of texts changed where it stands: each a tag, added by typing it then Enter, taken away by its
// cross. The default comes back by taking the value out of its layer (the cross of the column From)
function StringListCell({ value, label, onCommit }) {
  return (
    <Autocomplete multiple freeSolo size="small" options={[]} value={Array.isArray(value) ? value : []} sx={{ width: 300, whiteSpace: 'normal' }}
      onChange={(event, next) => onCommit([...new Set(next.map((one) => String(one).trim()).filter(Boolean))])}
      renderValue={(list, getItemProps) => list.map((option, index) => {
        const { key, ...itemProps } = getItemProps({ index });
        return <Chip key={key} size="small" label={option} {...itemProps} sx={{ height: 21, fontSize: 12 }} />;
      })}
      renderInput={(params) => <TextField {...params} placeholder={t('type, then Enter')} slotProps={{ htmlInput: { ...params.inputProps, 'aria-label': label } }} />} />
  );
}

function NumberCell({ value, declare, disabled, onCommit }) {
  return (
    <NumberField size="small" value={value ?? ''} disabled={disabled} min={declare.min} max={declare.max} onChange={onCommit}
      ariaLabel={t(declare.label || declare.key)} sx={{ width: 130, ...COMPACT_FIELD_SX }} />
  );
}

// the mark of a tool, as the strip at the left of the window draws it
function ToolIcon({ toolId }) {
  const Icon = CARD_ICON_BY_NAME[TOOL[toolId]?.icon];
  return Icon ? <Icon size={16} aria-hidden="true" /> : null;
}

// a section's head: its title and what it is about
// the head of a section of the settings: its title and what is done to it stay while the section scrolls
// (StickyHead: doc/dmt_core_principle.md#the-app); what it is about scrolls with it
function SectionHead({ section, children }) {
  return (
    <>
      {/* in a dialog: the paper's background */}
      <StickyHead sx={{ pb: 0.5, bgcolor: 'background.paper' }}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', minHeight: 32 }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 650, flex: 1, minWidth: 0 }}>{t(section.label)}</Typography>
          {children}
        </Stack>
      </StickyHead>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25, mb: 1.5 }}>{t(section.what)}</Typography>
    </>
  );
}

// a path of the disk, in the words of the app (never monospace), with a button showing it in the file browser
function PathLine({ label, path }) {
  if (!path) return null;
  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 0 }}>
      <Typography variant="caption" color="text.secondary" sx={{ flex: 'none', minWidth: 72 }}>{t(label)}</Typography>
      <Typography variant="body2" sx={{ flex: 1, minWidth: 0, fontSize: 12.5, overflowWrap: 'anywhere' }}>{path}</Typography>
      <Tooltip title={isApp() ? t('Show it in the file browser') : t('Only the app shows a folder in the file browser')} disableInteractive>
        <span><IconButton size="small" disabled={!isApp()} aria-label={t('Show it in the file browser')} onClick={() => window.dmtApp.pathOpen(path)}><FolderOpenOutlined sx={{ fontSize: 17 }} /></IconButton></span>
      </Tooltip>
    </Stack>
  );
}

// the keys of a group as a table: a value changed where it stands, the layer it came from beside it
const KeyTable = observer(function KeyTable({ groupId, layer, onLayerFirst }) {
  const config = store.appConfig;
  const layerList = config?.layerList ?? [];
  const chosen = layerList.find((one) => one.key === layer);
  const rowList = (config?.declareList ?? []).filter((declare) => (declare.group ?? 'general') === groupId)
    .map((declare) => ({ key: declare.key, declare, value: config.value?.[declare.key], source: config.sourceByKey?.[declare.key] ?? { isDefault: true },
      held: chosen ? declare.key.split('.').reduce((node, part) => (node && typeof node === 'object' ? node[part] : undefined), chosen.value) : undefined }));
  const set = (key, value) => store.run(`config:${key}`, async () => {
    await store.configSet(key, value, layer || undefined);
    if (!layer) onLayerFirst();
  });
  const sourceText = (source) => {
    if (source.isDefault) return t('default');
    const one = layerList.find((item) => item.key === source.layer);
    return one ? layerLabel(one) : source.layer;
  };
  if (rowList.length === 0) return <Typography variant="body2" color="text.secondary">{t('Nothing to set here yet.')}</Typography>;
  return (
    <DataTable tableId="app-config" rowList={rowList} rowKey={(row) => row.key}
      columnList={[
        { key: 'label', title: 'Setting', render: (row) => (
          <Box>
            <Typography variant="body2">{t(row.declare.label || row.key)}</Typography>
            <Typography variant="caption" color="text.secondary" component="div">{t(row.declare.description || '')}</Typography>
          </Box>
        ) },
        { key: 'value', title: 'Value', isNoWrap: true, render: (row) => (row.declare.type === 'boolean'
          ? <Switch size="small" checked={Boolean(row.value)} onChange={(event) => set(row.key, event.target.checked)} slotProps={{ input: { 'aria-label': t(row.declare.label || row.key) } }} />
          : row.declare.type === 'number'
            ? <NumberCell value={row.value} declare={row.declare} onCommit={(value) => set(row.key, value)} />
            : row.declare.type === 'enum'
              ? <SelectField isCompact label={t(row.declare.label || row.key)} value={row.value} onChange={(value) => set(row.key, value)} sx={{ minWidth: 120 }}
                optionList={(row.declare.valueList ?? []).map((one) => ({ value: one, label: String(one) }))} />
              : row.declare.type === 'string-list'
                ? <StringListCell value={row.value} label={t(row.declare.label || row.key)} onCommit={(value) => set(row.key, value)} />
                : <Typography variant="body2">{JSON.stringify(row.value)}</Typography>) },
        { key: 'source', title: 'From', isNoWrap: true, render: (row) => (
          <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
            <Typography variant="caption" color={row.source.isDefault ? 'text.secondary' : 'text.primary'}>{sourceText(row.source)}</Typography>
            {row.held !== undefined && (
              <Tooltip title={t('Take it out of this layer: the layer below, or the default, gives it')} disableInteractive>
                <IconButton size="small" aria-label={t('Take it out of this layer')} onClick={() => set(row.key, null)}><CloseOutlined sx={{ fontSize: 15 }} /></IconButton>
              </Tooltip>
            )}
          </Stack>
        ) },
      ]} />
  );
});

// what the example holds, by kind, in a few words: "6 connections · 2 databases"
const COUNT_WORD = {
  connection: ['{count} connection', '{count} connections'], pool: ['{count} pool', '{count} pools'], database: ['{count} database', '{count} databases'],
  canvas: ['{count} canvas', '{count} canvases'], 'mig-plan': ['{count} migration plan', '{count} migration plans'],
  'mig-exec': ['{count} migration execution', '{count} migration executions'], diagram: ['{count} diagram', '{count} diagrams'], 'diagram-source': ['{count} place diagrams come from', '{count} places diagrams come from'],
  'check-plan': ['{count} migration check plan', '{count} migration check plans'], 'check-exec': ['{count} migration check execution', '{count} migration check executions'],
};
function exampleCountText(countByKind = {}) {
  return Object.entries(countByKind).filter(([kind]) => COUNT_WORD[kind]).map(([kind, count]) => t(COUNT_WORD[kind][count === 1 ? 0 : 1], { count })).join(' · ');
}

// The example data (doc/dmt_impl_example.md): whether examples are shown, the types an example is added
// of (as many times as wanted), and the instances the workspace holds, each reset or removed on its own.
// Reset and remove ask once more in the row: what was changed or made in the instance goes with it
const ExampleSection = observer(function ExampleSection({ section, state, onChanged }) {
  const [sure, setSure] = useState('');
  const isHidden = Boolean(store.configValue('example.isHidden'));
  // answers what the api answered: the success said of it reads it (the instance added)
  const act = (key, name, arg, success) => store.run(key, async () => {
    const out = await store.call(name, arg);
    setSure('');
    await store.refresh();
    await onChanged();
    return out;
  }, success);
  if (!state) return <Box><SectionHead section={section} /><Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography></Box>;
  const instanceList = state.instanceList ?? [];
  return (
    <Box>
      <SectionHead section={section} />
      <Stack spacing={2}>
        <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 2 }}>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
            <StatusChip status={!instanceList.length ? '' : isHidden ? 'paused' : 'done'} label={t(!instanceList.length ? 'none' : isHidden ? 'there, hidden' : 'there, shown')} />
            <Typography variant="body2" sx={{ flex: '1 1 240px' }}>{t(instanceList.length === 1 ? '{count} example in this workspace' : '{count} examples in this workspace', { count: instanceList.length })}</Typography>
            <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
              {isHidden ? <VisibilityOffOutlined sx={{ fontSize: 18, color: 'text.secondary' }} /> : <VisibilityOutlined sx={{ fontSize: 18, color: 'text.secondary' }} />}
              <Typography variant="body2">{t('Shown')}</Typography>
              <Switch size="small" checked={!isHidden} onChange={(event) => store.exampleShownSet(event.target.checked)} slotProps={{ input: { 'aria-label': t('Show the example data') } }} />
            </Stack>
          </Stack>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.75 }}>{t('Hidden, it is left out of the side panel, the landing pages and the lists of every tool; a link to one of its resources still opens it.')}</Typography>
          <Typography variant="caption" color="text.secondary" component="div">{t('Each example relates only to itself: nothing of your data, nor of another example, can name its resources, so it is reset or removed whole, whatever was changed in it.')}</Typography>
        </Box>
        <Box>
          <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Add an example')}</Typography>
          <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 1.5 }}>
            {(state.typeList ?? []).map((type) => (
              <Box key={type.id} sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 2, display: 'flex', flexDirection: 'column', gap: 1 }}>
                <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                  <ScienceOutlined sx={{ fontSize: 20, color: 'text.secondary' }} />
                  <Typography variant="body2" sx={{ fontWeight: 600, flex: 1 }}>{t(type.label)}</Typography>
                  <ActionButton icon={<AddOutlined />} busyKey={`example-add:${type.id}`} disabled={Object.keys(store.busy).some((key) => key.startsWith('example-'))} disabledWhy={t('An example is being made or removed: wait until it is done.')}
                    onClick={() => act(`example-add:${type.id}`, 'example/add', { type: type.id }, (out) => t('The example {name} is added.', { name: store.exampleLabel({ example: { type: out.type, number: out.instance.split('-')[1] } }) }))}>Add</ActionButton>
                </Stack>
                <Typography variant="caption" color="text.secondary" component="div">{t(type.what)}</Typography>
              </Box>
            ))}
          </Box>
        </Box>
        <Box>
          <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('The examples in this workspace')}</Typography>
          {!instanceList.length && <Typography variant="body2" color="text.secondary">{t('No example yet: add one of a type above. Each is a data folder of its own.')}</Typography>}
          <Stack spacing={1.5}>
            {instanceList.map((one) => {
              const name = store.exampleLabel({ example: one });
              // while an example is being made, made again or removed, no other is touched: one being
              // made is not finished, so its card is there before it is (its buttons greyed out, saying why)
              const workingKey = Object.keys(store.busy).find((key) => key.startsWith('example-') && store.busy[key]);
              const workingWhy = !workingKey ? '' : !one.isComplete && workingKey.startsWith('example-add:') ? t('It is being made: wait until it is done.')
                : workingKey === `example-reset:${one.instance}` ? t('It is being made again: wait until it is done.')
                  : workingKey === `example-remove:${one.instance}` ? t('It is being removed.') : t('An example is being made or removed: wait until it is done.');
              return (
                <Box key={one.instance} sx={{ border: 1, borderColor: 'divider', borderStyle: 'dashed', borderRadius: 2, p: 2 }}>
                  <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
                    <ScienceOutlined sx={{ fontSize: 20, color: 'text.secondary' }} />
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>{name}</Typography>
                    <Typography variant="body2" color="text.secondary">{one.instance}</Typography>
                    {!one.isComplete && <StatusChip status="warning" label={t('not finished')} />}
                    {!one.isTypeKnown && <StatusChip status="warning" label={t('a type this version does not make')} />}
                    <Typography variant="body2" color="text.secondary" sx={{ flex: '1 1 200px' }}>
                      {t('{count} resources, made {time}', { count: one.resourceCount, time: one.timeMade ? timeShort(one.timeMade) : '–' })}
                    </Typography>
                    {sure !== `reset:${one.instance}` && sure !== `remove:${one.instance}` && (
                      <Stack direction="row" spacing={0.5}>
                        <ActionButton size="small" icon={<RestartAltOutlined />} disabled={Boolean(workingWhy) || !one.isTypeKnown}
                          disabledWhy={workingWhy || t('This version of the app makes no example of its type: it can only be removed.')} onClick={() => setSure(`reset:${one.instance}`)}>Reset…</ActionButton>
                        <ActionButton size="small" color="error" icon={<DeleteOutline />} disabled={Boolean(workingWhy)} disabledWhy={workingWhy} onClick={() => setSure(`remove:${one.instance}`)}>Remove…</ActionButton>
                      </Stack>
                    )}
                  </Stack>
                  <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>{exampleCountText(one.countByKind)}</Typography>
                  {sure === `reset:${one.instance}` && (
                    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1, mt: 1 }}>
                      <Typography variant="body2" sx={{ flex: '1 1 260px' }}>{t('Reset {name}: what was changed or made in it is gone, and it is made again as it was made.', { name })}</Typography>
                      <Button onClick={() => setSure('')}>{t('Cancel')}</Button>
                      <ActionButton variant="contained" icon={<RestartAltOutlined />} busyKey={`example-reset:${one.instance}`}
                        onClick={() => act(`example-reset:${one.instance}`, 'example/reset', { instance: one.instance }, t('The example {name} is made again.', { name }))}>Reset it</ActionButton>
                    </Stack>
                  )}
                  {sure === `remove:${one.instance}` && (
                    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1, mt: 1 }}>
                      <Typography variant="body2" sx={{ flex: '1 1 260px' }}>{t('Remove {name}: every resource of it, what was made in it, its files and what its runs left are gone. Your data and the other examples stay as they are.', { name })}</Typography>
                      <Button onClick={() => setSure('')}>{t('Cancel')}</Button>
                      <ActionButton variant="contained" color="error" icon={<DeleteOutline />} busyKey={`example-remove:${one.instance}`}
                        onClick={() => act(`example-remove:${one.instance}`, 'example/remove', { instance: one.instance }, t('The example {name} is removed.', { name }))}>Remove it</ActionButton>
                    </Stack>
                  )}
                  <Box sx={{ mt: 0.75 }}>
                    <PathLine label="Resources" path={one.itemDir} />
                    <PathLine label="Its files" path={one.fileDir} />
                  </Box>
                </Box>
              );
            })}
          </Stack>
        </Box>
      </Stack>
    </Box>
  );
});

// The workspace and its data folders: where what is shown is kept. The example is managed by the app
// (it has no actions of its own here: Example data has them); your data is where what you make goes
const DataSection = observer(function DataSection({ section, folder, onSection }) {
  return (
    <Box>
      <SectionHead section={section}>
        {/* the input mode works in its own folder alone (doc/chk_impl_input.md#the-input-workspace) */}
        <ActionButton icon={<SwapHorizOutlined />} disabled={store.mode !== 'main'} disabledWhy={t('Migration check input keeps everything in its own folder: another workspace is opened in the main mode.')}
          onClick={() => store.dialogOpen('workspace-open')}>Use another workspace…</ActionButton>
      </SectionHead>
      {!folder ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography> : (
        <Stack spacing={1.5}>
          <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 2 }}>
            <Typography variant="subtitle2">{t('Workspace')}</Typography>
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.75 }}>{t('The folder the app works in: it holds the data folders below, and what is never a resource (secrets, what runs leave, the messages). Every tool works in it.')}</Typography>
            <PathLine label="Folder" path={folder.workspace.root} />
          </Box>
          <Typography variant="subtitle2" sx={{ pt: 0.5 }}>{t('Where the resources are kept')}</Typography>
          {folder.folderList.map((one) => (
            <Box key={one.id} sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 2, ...(one.isManaged ? { borderStyle: 'dashed' } : {}) }}>
              <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5 }}>
                {one.isManaged ? <ScienceOutlined sx={{ fontSize: 20, color: 'text.secondary' }} /> : one.isExternal ? <FileOpenOutlined sx={{ fontSize: 20, color: 'text.secondary' }} /> : <FolderOutlined sx={{ fontSize: 20, color: 'text.secondary' }} />}
                <Typography variant="body2" sx={{ fontWeight: 600 }}>{one.example ? store.exampleLabel(one) : one.isExternal ? one.label : t(one.label)}</Typography>
                {/* a file opened as External: its items lie here while it is open (doc/dmt_impl_file.md#external) */}
                {one.isExternal && <ExternalMark />}
                {one.isManaged && <StatusChip label={t('managed by the app')} />}
                {one.isDefault && <StatusChip status="done" label={t('new resources go here')} />}
                {one.isManaged && one.isHidden && <StatusChip status="paused" label={t('hidden')} />}
                <Box sx={{ flex: 1 }} />
                <Typography variant="body2" color="text.secondary">{t(one.resourceCount === 1 ? '{count} resource' : '{count} resources', { count: one.resourceCount })}</Typography>
                {one.isManaged && <Button size="small" onClick={() => onSection('example')}>{t('Example data…')}</Button>}
              </Stack>
              <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5, mb: 0.5 }}>{t(one.what)}</Typography>
              <PathLine label="Resources" path={one.dir} />
              {one.fileDir && <PathLine label="Its files" path={one.fileDir} />}
              {one.isExternal && <PathLine label="Its file" path={one.external?.path} />}
            </Box>
          ))}
          {!folder.folderList.some((one) => one.isManaged) && (
            <Typography variant="body2" color="text.secondary">{t('No example yet: each one added is a data folder of its own.')} <Button size="small" onClick={() => onSection('example')}>{t('Example data…')}</Button></Typography>
          )}
        </Stack>
      )}
    </Box>
  );
});

const LayerSection = observer(function LayerSection({ section, layer, setLayer }) {
  const config = store.appConfig;
  const layerList = config?.layerList ?? [];
  const chosen = layerList.find((one) => one.key === layer);
  const [layerNew, setLayerNew] = useState(null);
  const layerUpdate = (one, patch) => store.run(`config-layer:${one.key}`, async () => {
    store.appConfigPut(await store.call('app-config/layer/update', { layer: one.key, ...patch }));
  });
  const layerCreate = () => store.run('config-layer-create', async () => {
    store.appConfigPut(await store.call('app-config/layer/create', { partition: layerNew.partition, label: layerNew.label.trim() || t('Layer'), order: Number(layerNew.order) || 0 }));
    setLayerNew(null);
  });
  return (
    <Stack spacing={2}>
      <SectionHead section={section}>
        {!layerNew && <ActionButton isCompact icon={<AddOutlined />} onClick={() => setLayerNew({ partition: 'shared', label: '', order: 0 })}>New layer…</ActionButton>}
      </SectionHead>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <SelectField label={t('A change goes into')} value={layer} onChange={setLayer} size="small" sx={{ minWidth: 320 }}
          emptyLabel={t('Local (made by the first change)')} optionList={layerList.filter((one) => !one.isDisabled).map((one) => ({ value: one.key, label: layerLabel(one) }))} />
        <Typography variant="caption" color="text.secondary">{chosen ? t(PARTITION_TEXT[chosen.partition] ?? chosen.partition) : t(PARTITION_TEXT.local)}</Typography>
      </Stack>
      {layerNew && (
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
          <SelectField label={t('Partition')} value={layerNew.partition} onChange={(partition) => setLayerNew({ ...layerNew, partition })} isCompact sx={{ minWidth: 220 }}
            optionList={['shared', 'local'].map((one) => ({ value: one, label: t(PARTITION_TEXT[one]) }))} />
          <TextField size="small" label={t('Name')} value={layerNew.label} placeholder={t('Layer')} onChange={(event) => setLayerNew({ ...layerNew, label: event.target.value })} sx={COMPACT_FIELD_SX} />
          <NumberField size="small" label={t('Order in its partition')} value={layerNew.order} onChange={(value) => setLayerNew({ ...layerNew, order: value })} sx={{ width: 170, ...COMPACT_FIELD_SX }} />
          <ActionButton variant="contained" busyKey="config-layer-create" onClick={layerCreate}>Make</ActionButton>
          <ActionButton onClick={() => setLayerNew(null)}>Cancel</ActionButton>
        </Stack>
      )}
      <DataTable tableId="app-config-layer" rowList={layerList} rowKey={(row) => row.key} empty="No layer yet: the first change makes the local one."
        columnList={[
          { key: 'label', title: 'Layer', isNoWrap: true },
          { key: 'partition', title: 'Partition', isNoWrap: true, render: (row) => t(PARTITION_TEXT[row.partition] ?? row.partition) },
          { key: 'order', title: 'Order', isNoWrap: true },
          { key: 'count', title: 'Values', isNoWrap: true, render: (row) => Object.keys(flatOf(row.value)).length },
          { key: 'isDisabled', title: 'In use', isNoWrap: true, render: (row) => (
            <Switch size="small" checked={!row.isDisabled} onChange={(event) => layerUpdate(row, { isDisabled: !event.target.checked })}
              slotProps={{ input: { 'aria-label': t('{name} in use', { name: row.label }) } }} />
          ) },
        ]} />
      {(config?.problemList ?? []).length > 0 && (
        <Box>
          <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Not taken')}</Typography>
          <DataTable tableId="app-config-problem" rowList={config.problemList} rowKey={(row) => `${row.layer}:${row.key}`}
            columnList={[
              { key: 'kind', title: 'Why', isNoWrap: true, render: (row) => <StatusChip status="warning" label={t(row.kind)} /> },
              { key: 'layer', title: 'Layer', isNoWrap: true },
              { key: 'message', title: 'What it holds' },
            ]} />
        </Box>
      )}
    </Stack>
  );
});

// section: the one shown first (the menu opens Data folders directly)
// **The mode the app opens in** (doc/dmt_impl_ui.md#modes), in an executable holding tools of both: a setting of
// the machine (config.yaml, app.modeDefault), above any workspace, so it is no key of the layers. A state: both
// modes are said and the one set is marked; it is read at the next start
const ModeDefaultSetting = observer(function ModeDefaultSetting() {
  const [value, setValue] = useState(null);
  useEffect(() => { store.call('config/get', {}, { isProjectless: true }).then((out) => setValue(store.modeList.includes(out.app?.modeDefault) ? out.app.modeDefault : store.modeList[0])).catch(() => {}); }, []);
  if (store.modeList.length < 2 || value === null) return null;
  const set = (mode) => store.run('mode-default', async () => {
    const out = await store.call('config/update', { patch: { app: { modeDefault: mode } } }, { isProjectless: true });
    setValue(out.app.modeDefault);
  }, 'Saved: the app opens in this mode from its next start.');
  return (
    <Box sx={{ mt: 3 }}>
      <Typography variant="subtitle2">{t('Mode the app opens in')}</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25, mb: 1, maxWidth: 720 }}>
        {t('Main: the tools that run something. Input: Migration check input, whose data is a folder of its own. The header line switches between the two at any time; this is where the app starts. A setting of this machine.')}
      </Typography>
      <ToggleButtonGroup exclusive size="small" value={value} aria-label={t('Mode the app opens in')} onChange={(event, next) => { if (next) set(next); }}>
        {store.modeList.map((id) => <ToggleButton key={id} value={id} sx={{ textTransform: 'none', px: 1.75 }}>{t(MODE[id].label)}</ToggleButton>)}
      </ToggleButtonGroup>
    </Box>
  );
});

export const AppConfigDialog = observer(function AppConfigDialog({ section: sectionGiven = 'general', onClose }) {
  const config = store.appConfig;
  const layerList = config?.layerList ?? [];
  // the layer a change goes into: the top one of the local partition (made by the first change when there is none)
  const layerTop = [...layerList].reverse().find((one) => one.partition === 'local' && !one.isDisabled);
  const [layer, setLayer] = useState(layerTop?.key ?? '');
  const [sectionId, setSectionId] = useState(sectionGiven);
  const [example, setExample] = useState(null);
  const [folder, setFolder] = useState(null);
  const read = useCallback(async () => {
    const [exampleNext, folderNext] = await Promise.all([store.call('example/list').catch(() => null), store.call('data/folder/list').catch(() => null)]);
    setExample(exampleNext);
    setFolder(folderNext);
  }, []);
  useEffect(() => { store.call('app-config/get').then(store.appConfigPut).catch(() => {}); read(); }, [read, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!config) return null;
  // the tools of this executable with keys of their own
  const toolSectionList = store.toolList.map((id) => TOOL[id]).filter((tool) => (config.declareList ?? []).some((declare) => declare.group === tool.id)).map(toolSectionOf);
  const sectionList = [...SECTION_SHARED, ...toolSectionList, SECTION_LAYER];
  const section = sectionList.find((one) => one.id === sectionId) ?? sectionList[0];
  const layerChosen = layerList.find((one) => one.key === layer);
  const keyLayerLine = (
    <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
      {t('A change goes into {layer}.', { layer: layerChosen ? layerLabel(layerChosen) : t('Local (made by the first change)') })} <Button size="small" onClick={() => setSectionId('layers')}>{t('Layers…')}</Button>
    </Typography>
  );
  return (
    <DetailDialog title={t('Settings')} width="lg" onClose={onClose}>
      <Stack direction="row" spacing={3} sx={{ minHeight: 0, flex: 1, alignItems: 'stretch' }}>
        <List dense component="nav" aria-label={t('Settings')} sx={{ width: 210, flex: 'none', py: 0, borderRight: 1, borderColor: 'divider', pr: 1.5, alignSelf: 'flex-start' }}>
          {sectionList.map((one, index) => {
            const Icon = one.icon;
            const isFirstTool = one.toolId && !sectionList[index - 1]?.toolId;
            return (
              <Box key={one.id}>
                {(isFirstTool || one.id === 'layers') && <Typography variant="caption" color="text.secondary" component="div" sx={{ px: 1.5, pt: 1.5, pb: 0.5 }}>{t(one.id === 'layers' ? 'Where the values come from' : 'Of one tool')}</Typography>}
                {index === 0 && <Typography variant="caption" color="text.secondary" component="div" sx={{ px: 1.5, pb: 0.5 }}>{t('Shared by every tool')}</Typography>}
                <ListItemButton selected={one.id === section.id} onClick={() => setSectionId(one.id)} sx={{ borderRadius: 1.5, mb: 0.25 }}>
                  <ListItemIcon sx={{ minWidth: 32 }}>{Icon ? <Icon sx={{ fontSize: 18 }} /> : <ToolIcon toolId={one.toolId} />}</ListItemIcon>
                  <ListItemText primary={t(one.label)} />
                </ListItemButton>
              </Box>
            );
          })}
        </List>
        <Box sx={{ flex: 1, minWidth: 0, overflowY: 'auto', pr: 0.5 }}>
          {section.id === 'example' ? <ExampleSection section={section} state={example} onChanged={read} />
            : section.id === 'data' ? <DataSection section={section} folder={folder} onSection={setSectionId} />
              : section.id === 'layers' ? <LayerSection section={section} layer={layer} setLayer={setLayer} />
                : (
                  <Box>
                    <SectionHead section={section} />
                    <KeyTable groupId={section.toolId ?? section.id} layer={layer} onLayerFirst={() => setLayer('local.main')} />
                    {keyLayerLine}
                    {section.id === 'general' && <ModeDefaultSetting />}
                  </Box>
                )}
        </Box>
      </Stack>
    </DetailDialog>
  );
});

function flatOf(value, prefix = '', out = {}) {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    for (const [key, sub] of Object.entries(value)) flatOf(sub, prefix ? `${prefix}.${key}` : key, out);
  } else if (prefix && value !== null && value !== undefined) out[prefix] = value;
  return out;
}
