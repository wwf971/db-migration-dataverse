// Connections: how a database is reached and as whom; a resource of its own, bound to databases.
// The pages say what a connection is and what it is bound to; what is typed (where, as whom, the
// secrets, the options) is a form a level below (view/Dialog.jsx).
import { useEffect, useState } from 'react';
import { CardColumns } from '@wwf971/react-comp-misc/mui/CardColumns.jsx';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import LoginOutlined from '@mui/icons-material/LoginOutlined';
import PowerOutlined from '@mui/icons-material/PowerOutlined';
import PublicOutlined from '@mui/icons-material/PublicOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import ButtonBase from '@mui/material/ButtonBase';
import { ActionButton, KeyValue, NameCell, Page, PartCard, ResourceIcon, ResourceLinkList, Section, StatusChip } from '@wwf971/react-comp-misc/mui';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { ResourceExportButton, ResourceImportButton } from '../file/FileAction.jsx';
import { t } from '../i18n.js';
import { MessageSection } from './Message.jsx';
import { KindLists } from '../kind/KindParts.jsx';
import { store } from '../store.js';

const authLabelOf = (kind) => store.methodInfo?.authList?.find((one) => one.id === (kind || 'none'))?.label ?? kind;

export const ConnectionList = observer(function ConnectionList() {
  return (
    <Page kind="connection" title={t('Connections')}
      lead={t('How a database is reached and as whom. A connection is a resource of its own, bound to a database; its secrets are kept apart from it: they lie in secret/ (out of git), or it names env:NAME / file:/path. A pack carries them only when it is exported with them.')}
      action={<>
        <ActionButton icon={<AddOutlined />} variant="contained" onClick={() => store.dialogOpen('connection-create')}>{t('New connection')}</ActionButton>
        <ResourceImportButton />
        <ResourceExportButton resourceList={store.listShown(store.connectionList).map((one) => ({ kind: 'connection', key: one.id, name: one.name, path: `/connection/${one.id}` }))} />
      </>}>
      <Section>
        {/* in the order a person gives them (doc/dmt_core_connection.md): dragged here or in the side panel's Accounts */}
        <ReorderTable tableId="connection" rowList={store.listShown(store.connectionList)} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/connection/${row.id}`)} empty={t('No connection yet.')}
          onReorder={(next, { row, to }) => store.orderMove('connection/move', { next, to, row, listKey: 'connectionList' })} disabledWhy={store.orderWhy} labelOf={(row) => row.name}
          columnList={[{ key: 'name', title: 'Connection', isNoWrap: true, render: (row) => <NameCell name={row.name} isExample={row.isExample} /> }, { key: 'method', title: 'Method', isNoWrap: true }, { key: 'url', title: 'Url' },
            { key: 'auth', title: 'Authentication', render: (row) => (row.method === 'webapi' ? authLabelOf(row.auth?.kind) : '') }, { key: 'databaseList', title: 'Reaches', render: (row) => <ResourceLinkList pathList={row.databaseList.map((one) => `/database/${one}`)} /> }]} />
      </Section>
    </Page>
  );
});

export const ConnectionDetail = observer(function ConnectionDetail({ id }) {
  const [detail, setDetail] = useState(null);
  useEffect(() => { setDetail(null); }, [id]);
  useEffect(() => { store.call('connection/get', { id }).then(setDetail).catch((error) => setDetail({ error: error.message })); }, [id, store.refreshCount]);
  if (!detail) return <Page kind="connection" title={store.graph.get(`/connection/${id}`)?.label ?? id} lead={t('Reading…')} />;
  if (detail.error) return <Page kind="connection" title={id} lead={detail.error} />;
  const authInfo = store.methodInfo?.authList?.find((one) => one.id === (detail.auth.kind || 'none')) || {};
  const secretList = authInfo.secretList || [];
  const isSignedIn = Boolean(detail.secretState.refreshToken);
  const fieldLabel = Object.fromEntries([...(authInfo.fieldList || []), ...(authInfo.advancedList || [])].map((one) => [one.id, one.label]));
  const authFieldList = Object.entries(detail.auth || {}).filter(([key]) => key !== 'kind');
  const isWebApi = detail.method === 'webapi';
  const databaseList = store.databaseList.filter((one) => (one.connectionList || []).includes(id));
  return (
    <Page kind="connection" path={`/connection/${id}`} title={detail.name} isExample={detail.isExample} badge={<StatusChip label={detail.method} />} lead={detail.description || (databaseList.length ? t('Reaches {names}.', { names: databaseList.map((one) => one.name).join(', ') }) : t('Reaches no database yet.'))}
      action={<>
        <ActionButton icon={<PowerOutlined />} variant="contained" busyKey="test" onClick={() => store.run('test', () => store.messageSend('connection.test', `/connection/${id}`, {}, 'Test the connection'))}>{t('Test')}</ActionButton>
        <ResourceExportButton kind="connection" resourceKey={id} name={detail.name} path={`/connection/${id}`} />
        <ActionButton icon={<DeleteOutline />} color="error" busyKey="conn-remove" onClick={() => store.run('conn-remove', async () => { await store.call('connection/remove', { id }); await store.refresh(); store.go('/connection'); })}>{t('Remove')}</ActionButton>
      </>}>
      <CardColumns minWidth={380} sx={{ mt: 3.5 }}>
        <PartCard title={t('Where and as whom')} action={<Stack direction="row" spacing={1}>
          {isWebApi && authInfo.isSignin && <ActionButton icon={<PublicOutlined />} variant={detail.url ? 'outlined' : 'contained'} onClick={() => store.dialogOpen('connection-environment', { id })}>{detail.url ? 'Environment' : 'Choose the environment'}</ActionButton>}
          <ActionButton icon={<EditOutlined />} onClick={() => store.dialogOpen('connection-edit', { id })}>{t('Edit')}</ActionButton>
        </Stack>}>
          <KeyValue item={[[isWebApi ? authInfo.url?.label || 'Url' : 'Folder', detail.url || (authInfo.isSignin ? 'not chosen yet' : '')], isWebApi ? ['Authentication', authInfo.label || detail.auth?.kind] : null,
            ...(isWebApi ? authFieldList.map(([key, value]) => [fieldLabel[key] || key, String(value)]) : []), isWebApi && detail.apiVersion !== '9.2' ? ['Api version', detail.apiVersion] : null]} />
        </PartCard>
        <PartCard title={authInfo.isSignin ? 'Sign-in and secrets' : 'Secrets'} action={<Stack direction="row" spacing={1}>
          {authInfo.isSignin && <ActionButton icon={<LoginOutlined />} variant={isSignedIn || detail.secretState.password ? 'outlined' : 'contained'} onClick={() => store.dialogOpen('connection-signin', { id })}>{isSignedIn ? 'Sign in again' : 'Sign in'}</ActionButton>}
          <ActionButton icon={<KeyOutlined />} disabled={secretList.length === 0} disabledWhy={t('Its way of signing in takes no secret.')} onClick={() => store.dialogOpen('connection-secret', { id })}>{t('Store')}</ActionButton>
        </Stack>}>
          {secretList.length === 0 && <Typography variant="body2" color="text.secondary">{t('Its authentication needs none.')}</Typography>}
          <Stack spacing={0.75}>
            {authInfo.isSignin && (
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
                <Typography variant="body2">{t('Microsoft account')}</Typography>
                <StatusChip color={isSignedIn ? 'success' : detail.secretState.password ? 'default' : 'warning'} label={isSignedIn ? 'signed in' : detail.secretState.password ? 'by password' : 'not signed in'} />
              </Stack>
            )}
            {secretList.map(({ id: key, label }) => (
              <Stack key={key} direction="row" spacing={1} sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
                <Typography variant="body2">{label}</Typography>
                <StatusChip color={detail.secretState[key] ? 'success' : authInfo.isSignin ? 'default' : 'warning'} label={detail.secretState[key] || (authInfo.isSignin ? 'not stored' : 'missing')} />
              </Stack>
            ))}
          </Stack>
        </PartCard>
        <PartCard title={t('Options')} action={<ActionButton icon={<TuneOutlined />} onClick={() => store.dialogOpen('connection-option', { id })}>{t('Change')}</ActionButton>}>
          <KeyValue item={Object.entries(detail.option || {}).map(([key, value]) => [key, typeof value === 'boolean' ? (value ? 'yes' : 'no') : String(value)])} />
        </PartCard>
        <PartCard title={t('Databases')} action={<ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('database-create', { connection: id })}>{t('New database')}</ActionButton>}>
          {databaseList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No database is reached through it yet.')}</Typography>}
          <Stack spacing={0.25} sx={{ mx: -0.75 }}>
            {databaseList.map((database) => (
              <ButtonBase key={database.id} onClick={() => store.go(`/database/${database.id}`)} sx={{ justifyContent: 'flex-start', gap: 1, px: 0.75, py: 0.5, borderRadius: 1, textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
                <ResourceIcon kind="database" status={database.tableList?.time ? '' : 'pending'} size={24} />
                <Box sx={{ minWidth: 0 }}>
                  <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 500 }}>{database.name}</Typography>
                  <Typography noWrap variant="caption" color="text.secondary" component="div">{database.tableList?.time ? t('{count} tables', { count: database.tableList.count }) : t('schema not read')}</Typography>
                </Box>
              </ButtonBase>
            ))}
          </Stack>
        </PartCard>
      </CardColumns>
      <KindLists resource={{ kind: 'connection', id }} />
      <MessageSection target={`/connection/${id}`} />
    </Page>
  );
});
