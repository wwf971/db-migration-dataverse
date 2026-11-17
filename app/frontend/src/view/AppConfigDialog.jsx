// The settings of the workspace (doc/dmt_core_config.md), a dialog from the menu of the header line:
// every key with its final value and the layer it came from (or its default), the layer a change is
// written into, the layers in the order of the stack, and what a layer holds that is not taken.
// The config is a frontend object of layers (react-doc package app-config): the backend stacks them
// (app-config/get) and writes a value into the layer chosen (app-config/set).
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import { ActionButton, COMPACT_FIELD_SX, DataTable, DetailDialog, SelectField, StatusChip } from '../components/index.jsx';
import { t } from '../i18n.js';
import { store } from '../store.js';

const PARTITION_TEXT = { shared: 'shared, kept by git', local: 'local, this checkout only' };
const layerLabel = (layer) => `${layer.label} (${t(layer.partition)})`;

// a number typed is sent when it is left or Enter is pressed, and only when it is one
function NumberCell({ value, declare, disabled, onCommit }) {
  const [text, setText] = useState(String(value ?? ''));
  useEffect(() => { setText(String(value ?? '')); }, [value]);
  const commit = () => {
    const number = Number(text);
    if (text.trim() === '' || !Number.isFinite(number)) { setText(String(value ?? '')); return; }
    if (number !== value) onCommit(number);
  };
  return (
    <TextField size="small" type="number" value={text} disabled={disabled} onChange={(event) => setText(event.target.value)} onBlur={commit}
      onKeyDown={(event) => { if (event.key === 'Enter') event.currentTarget.blur(); }} sx={{ width: 110, ...COMPACT_FIELD_SX }}
      slotProps={{ htmlInput: { min: declare.min, max: declare.max, 'aria-label': t(declare.label || declare.key) } }} />
  );
}

export const AppConfigDialog = observer(function AppConfigDialog({ onClose }) {
  const config = store.appConfig;
  const layerList = config?.layerList ?? [];
  // the layer a change goes into: the top one of the local partition (made by the first change when there is none)
  const layerTop = [...layerList].reverse().find((one) => one.partition === 'local' && !one.isDisabled);
  const [layer, setLayer] = useState(layerTop?.key ?? '');
  const [layerNew, setLayerNew] = useState(null);
  useEffect(() => { store.call('app-config/get').then(store.appConfigPut).catch(() => {}); }, []);
  if (!config) return null;
  const chosen = layerList.find((one) => one.key === layer);
  const set = (key, value) => store.run(`config:${key}`, async () => {
    await store.configSet(key, value, layer || undefined);
    if (!layer) setLayer('local.main');
  });
  const layerUpdate = (one, patch) => store.run(`config-layer:${one.key}`, async () => {
    store.appConfigPut(await store.call('app-config/layer/update', { layer: one.key, ...patch }));
  });
  const layerCreate = () => store.run('config-layer-create', async () => {
    store.appConfigPut(await store.call('app-config/layer/create', { partition: layerNew.partition, label: layerNew.label.trim() || t('Layer'), order: Number(layerNew.order) || 0 }));
    setLayerNew(null);
  });
  const rowList = (config.declareList ?? []).map((declare) => ({ key: declare.key, declare, value: config.value?.[declare.key], source: config.sourceByKey?.[declare.key] ?? { isDefault: true },
    held: chosen ? declare.key.split('.').reduce((node, part) => (node && typeof node === 'object' ? node[part] : undefined), chosen.value) : undefined }));
  const sourceText = (source) => {
    if (source.isDefault) return t('default');
    const one = layerList.find((item) => item.key === source.layer);
    return one ? layerLabel(one) : source.layer;
  };
  return (
    <DetailDialog title={t('Settings')} width="md" onClose={onClose}
      lead={t('What the app is set to, about what it does. The settings are layers stacked in order, a later layer winning: shared layers (kept with the workspace by git), then local ones (this checkout only). Each value says which layer gave it.')}>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <SelectField label={t('A change goes into')} value={layer} onChange={setLayer} size="small" sx={{ minWidth: 320 }}
          emptyLabel={t('Local (made by the first change)')} optionList={layerList.filter((one) => !one.isDisabled).map((one) => ({ value: one.key, label: layerLabel(one) }))} />
        <Typography variant="caption" color="text.secondary">{chosen ? t(PARTITION_TEXT[chosen.partition] ?? chosen.partition) : t(PARTITION_TEXT.local)}</Typography>
      </Stack>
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
      <Box>
        <Stack direction="row" sx={{ alignItems: 'center', mb: 0.75 }}>
          <Typography variant="subtitle2" sx={{ flex: 1 }}>{t('Layers, in the order of the stack')}</Typography>
          {!layerNew && <ActionButton isCompact icon={<AddOutlined />} onClick={() => setLayerNew({ partition: 'shared', label: '', order: 0 })}>{t('New layer…')}</ActionButton>}
        </Stack>
        {layerNew && (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1, flexWrap: 'wrap', rowGap: 1 }}>
            <SelectField label={t('Partition')} value={layerNew.partition} onChange={(partition) => setLayerNew({ ...layerNew, partition })} isCompact sx={{ minWidth: 220 }}
              optionList={['shared', 'local'].map((one) => ({ value: one, label: t(PARTITION_TEXT[one]) }))} />
            <TextField size="small" label={t('Name')} value={layerNew.label} placeholder={t('Layer')} onChange={(event) => setLayerNew({ ...layerNew, label: event.target.value })} sx={COMPACT_FIELD_SX} />
            <TextField size="small" type="number" label={t('Order in its partition')} value={layerNew.order} onChange={(event) => setLayerNew({ ...layerNew, order: event.target.value })} sx={{ width: 150, ...COMPACT_FIELD_SX }} />
            <ActionButton variant="contained" busyKey="config-layer-create" onClick={layerCreate}>{t('Make')}</ActionButton>
            <ActionButton onClick={() => setLayerNew(null)}>{t('Cancel')}</ActionButton>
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
      </Box>
      {(config.problemList ?? []).length > 0 && (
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
    </DetailDialog>
  );
});

function flatOf(value, prefix = '', out = {}) {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    for (const [key, sub] of Object.entries(value)) flatOf(sub, prefix ? `${prefix}.${key}` : key, out);
  } else if (prefix && value !== null && value !== undefined) out[prefix] = value;
  return out;
}
