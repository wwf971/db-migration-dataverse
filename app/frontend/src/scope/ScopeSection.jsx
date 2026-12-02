// The scopes of a holder, as a section of its page (doc/dmt_core_scope.md#in-the-app): a database, a
// check plan, whatever holds scopes. It knows nothing of its holder but its id: what a scope matches is
// answered by the backend against the database the holder has (one of them, chosen here when it has several).
//
//   <ScopeSection holder title? lead? />
//
// A scope is made at once and opened (scope-act.js); a row opens its page; what a row can do stands in
// places of its own at its end (derive option sets, duplicate, remove). The scopes of tables stand first,
// those of option sets after them, each in the order a person drags them into (scope/move).
import { useCallback, useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import { ActionButton, RowActions, Section, SelectField, StatusChip, TwoLine } from '@wwf971/react-comp-misc/mui';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { listPlace } from '../list-place.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { scopeDuplicate, scopeNew } from './scope-act.js';
import { SCOPE_COUNT_TEXT, SCOPE_THING_LABEL, scopeOriginText } from './scope-data.js';

export const ScopeSection = observer(function ScopeSection({ holder, title = 'Scopes', lead }) {
  const [data, setData] = useState(null);
  const [database, setDatabase] = useState('');
  const load = useCallback(() => store.call('scope/list', { holder, database }).then(setData).catch((error) => setData({ error: error.message, scopeList: [], databaseList: [] })), [holder, database]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const scopeList = data?.scopeList ?? [];
  const databaseList = data?.databaseList ?? [];
  const nameOf = (id) => scopeList.find((one) => one.id === id)?.name ?? '';
  const against = data?.database;
  return (
    <Section title={t(title)}
      lead={lead ?? t('Sets of tables and sets of option sets: what is of concern, named by logical name, display name, or both. Held against what was read, each item finds what it names, or is said not found. A scope may sort its items into groups, named alone or together by what uses it.')}
      action={<>
        {databaseList.length > 1 && (
          <SelectField isCompact label={t('Held against')} value={against?.param ?? against?.id ?? ''} onChange={setDatabase} fullWidth={false} sx={{ width: 220, flex: 'none' }}
            optionList={databaseList.map((one) => ({ value: one.param ?? one.id, label: one.param ? `${one.param} · ${one.name}` : one.name }))} />
        )}
        <ActionButton icon={<FileDownloadOutlined />} onClick={() => store.dialogOpen('scope-import', { holder })}>Import a scope…</ActionButton>
        <ActionButton icon={<AddOutlined />} busyKey="scope-create:choice" onClick={() => scopeNew(holder, 'choice')}>New option set scope</ActionButton>
        <ActionButton icon={<AddOutlined />} busyKey="scope-create:table" onClick={() => scopeNew(holder, 'table')}>New table scope</ActionButton>
      </>}>
      {data?.error && <Typography variant="body2" color="error" sx={{ mb: 1 }}>{data.error}</Typography>}
      <Box sx={{ maxHeight: 360, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        {/* those of tables, then those of option sets; within each, in the order a person gives them (doc/dmt_core_scope.md#in-the-app) */}
        <ReorderTable tableId="scope" rowList={scopeList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)}
          empty="No scope yet: everything read is of concern."
          onReorder={(next, { row, to }) => store.orderMove('scope/move', {
            next, to, row, param: { holder }, isSibling: (one) => one.type === row.type,
            whyNot: 'A scope is put in order among the scopes of its own kind only (of tables, or of option sets): drop it beside one of them.',
            onPlace: (beside) => setData({ ...data, scopeList: listPlace(scopeList, row.id, beside) }),
          })} disabledWhy={store.orderWhy} labelOf={(row) => row.name}
          columnList={[
            { key: 'name', title: 'Scope', render: (row) => <TwoLine main={<Typography component="span" sx={{ fontSize: 13.5, fontWeight: 500 }}>{row.name}</Typography>} sub={row.description || scopeOriginText(row, t, nameOf)} /> },
            { key: 'type', title: 'Of', isNoWrap: true, render: (row) => t(SCOPE_THING_LABEL[row.type] ?? row.type) },
            { key: 'itemCount', title: 'Items', isNum: true, widthSample: '0000' },
            { key: 'group', title: 'Groups', render: (row) => ((row.groupList ?? []).length === 0 ? '' : (
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                {row.groupList.slice(0, 4).map((group) => <Chip key={group.id} size="small" variant="outlined" label={`${group.name} ${group.itemCount}`} sx={{ height: 19, fontSize: 11.5, '& .MuiChip-label': { px: 0.75 } }} />)}
                {row.groupList.length > 4 && <Typography variant="caption" color="text.secondary">{t('{count} more', { count: row.groupList.length - 4 })}</Typography>}
              </Box>)) },
            { key: 'match', title: 'Found', isNoWrap: true, render: (row) => (row.matchCount === undefined ? '' : (
              <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
                <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>{t(SCOPE_COUNT_TEXT[row.type] ?? '{count}', { count: row.matchCount })}</Box>
                {row.missingCount > 0 && <StatusChip status="warning" label={t('{count} not found', { count: row.missingCount })} />}
                {row.isEmpty && row.itemCount === 0 && <StatusChip status="pending" label={t('empty')} />}
              </Stack>)) },
            { key: 'do', title: '', isNoWrap: true, render: (row) => (
              <RowActions slotList={[
                { key: 'derive', node: row.type === 'table' && (
                  <Tooltip title={t('Derive an option set scope: the option sets its tables use')} disableInteractive>
                    <IconButton size="small" onClick={() => store.dialogOpen('scope-derive', { holder, id: row.id, name: row.name })}><AccountTreeOutlined sx={{ fontSize: 17 }} /></IconButton>
                  </Tooltip>) },
                { key: 'duplicate', node: (
                  <Tooltip title={t('Duplicate')} disableInteractive>
                    <IconButton size="small" onClick={() => scopeDuplicate(holder, row.id)}><ContentCopyOutlined sx={{ fontSize: 16 }} /></IconButton>
                  </Tooltip>) },
                { key: 'remove', node: (
                  <Tooltip title={t('Remove…')} disableInteractive>
                    <IconButton size="small" onClick={() => store.dialogOpen('scope-remove', { holder, id: row.id, name: row.name })}><DeleteOutline sx={{ fontSize: 18 }} /></IconButton>
                  </Tooltip>) },
              ]} />) },
          ]} />
      </Box>
    </Section>
  );
});
