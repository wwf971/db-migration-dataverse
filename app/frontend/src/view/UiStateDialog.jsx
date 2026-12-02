// The shape the app was left in, as a dialog from the menu of the header line
// (doc/dmt_impl_config.md#remembered-state): what is remembered for this executable, and what the
// file holds that the app no longer knows (stale), with the way to remove it.
import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { ActionButton, DataTable, DetailDialog } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { target } from '../target.js';
import { UI_STATE_ENTRY_LIST, uiState, uiStateEntryOf } from '../ui-state.js';

const valueText = (value) => (value === null || value === undefined ? '' : typeof value === 'object' ? JSON.stringify(value) : String(value));

export const UiStateDetail = observer(function UiStateDetail({ onClose }) {
  const [isResetAsked, setIsResetAsked] = useState(false);
  // every declared entry, with what is remembered of it or its default; then what is remembered
  // under a key with an id (the widths of a table)
  const rowList = [
    ...UI_STATE_ENTRY_LIST.filter((entry) => !entry.key.includes('{id}')).map((entry) => ({ key: entry.key, entry, value: uiState.valueByKey[entry.key], isSet: entry.key in uiState.valueByKey })),
    ...Object.keys(uiState.valueByKey).filter((key) => uiStateEntryOf(key)?.key.includes('{id}')).sort().map((key) => ({ key, entry: uiStateEntryOf(key), value: uiState.valueByKey[key], isSet: true })),
  ];
  const prune = () => store.run('ui-state-prune', async () => uiState.prune(), (removedList) => t('{count} stale entries removed.', { count: removedList.length }));
  const reset = () => store.run('ui-state-reset', async () => { await uiState.reset(); setIsResetAsked(false); }, 'The layout of this window is back to its defaults.');
  return (
    <DetailDialog title={t('Remembered layout')} width="md" onClose={onClose}
      headerActions={<>
        <ActionButton busyKey="ui-state-prune" disabled={uiState.staleList.length === 0} disabledWhy={t('No entry is stale.')} onClick={prune}>{t('Remove stale entries ({count})', { count: uiState.staleList.length })}</ActionButton>
        {isResetAsked
          ? <ActionButton color="error" variant="contained" busyKey="ui-state-reset" onClick={reset}>Forget it all</ActionButton>
          : <ActionButton color="error" onClick={() => setIsResetAsked(true)}>Reset the layout…</ActionButton>}
      </>}
      lead={t('How {name} was left: the size of its window and panes, what is folded, the widths of table columns, the modes chosen. Kept in the data folder for each executable, against a list of valid entries. An entry the app no longer knows (left by an earlier version) is stale: it is not used, and can be removed here.', { name: target.name })}>
      <Typography variant="caption" color={isResetAsked ? 'error' : 'text.secondary'} component="div" sx={{ minHeight: 20 }}>
        {isResetAsked ? t('Forget it all: the panes take their defaults now, the window its default size at the next start.') : uiState.file}
      </Typography>
      <Box>
        <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('This executable ({id})', { id: target.id })}</Typography>
        <DataTable rowList={rowList} rowKey={(row) => row.key}
          columnList={[
            { key: 'key', title: 'Entry', isNoWrap: true },
            { key: 'value', title: 'Value', render: (row) => (row.isSet ? valueText(row.value) : <Typography component="span" variant="inherit" color="text.secondary">{t('default')}{row.entry.default !== null ? `: ${valueText(row.entry.default)}` : ''}</Typography>) },
            { key: 'description', title: 'What it is', render: (row) => row.entry.description },
          ]} />
      </Box>
      <Box>
        <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Stale entries')}</Typography>
        <DataTable rowList={uiState.staleList} rowKey={(row) => `${row.target}:${row.key}`} empty="Nothing stale: every entry is one the app knows."
          columnList={[
            { key: 'target', title: 'Executable', isNoWrap: true },
            { key: 'key', title: 'Entry', isNoWrap: true, render: (row) => row.key ?? t('(everything of it)') },
            { key: 'reason', title: 'Why it is stale' },
          ]} />
      </Box>
    </DetailDialog>
  );
});
