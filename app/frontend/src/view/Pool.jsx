// Connection pools (doc/dmt_impl_connection.md#connection-pools): several connections reaching one
// database, each an account of its own, which an execution works through side by side. The page of
// a pool draws its connections as a block map, in the state its last test found them.
import { useEffect, useState } from 'react';
import { CardColumns } from '@wwf971/react-comp-misc/mui/CardColumns.jsx';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Card from '@mui/material/Card';
import CardActionArea from '@mui/material/CardActionArea';
import CardContent from '@mui/material/CardContent';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import GroupAddOutlined from '@mui/icons-material/GroupAddOutlined';
import PowerOutlined from '@mui/icons-material/PowerOutlined';
import { BlockMap } from '@wwf971/react-comp-misc/mui/BlockMap.jsx';
import { POOL_STATE_LIST, poolBlockMap } from '../blockmap/block-data.js';
import { ActionButton, Empty, Page, ResourceIcon, Section, StatusChip } from '@wwf971/react-comp-misc/mui';
import { ResourceExportButton, ResourceImportButton } from '../file/FileAction.jsx';
import { t } from '../i18n.js';
import { KindLists } from '../kind/KindParts.jsx';
import { store } from '../store.js';
import { MessageSection } from './Message.jsx';

const databaseOf = (id) => store.databaseList.find((one) => one.id === id);

export const PoolList = observer(function PoolList() {
  return (
    <Page kind="pool" title={t('Connection pools')}
      lead={t('A pool is several connections reaching one database, each an account of its own. An execution bound to a pool works through all of them side by side, so it goes as fast as the accounts together are allowed to, not as one is.')}
      action={<>
        <ActionButton icon={<AddOutlined />} variant="contained" disabled={store.databaseList.length === 0} disabledWhy={t('There is no database yet: a pool works for one database.')} onClick={() => store.dialogOpen('pool-create')}>{t('New pool')}</ActionButton>
        <ResourceImportButton />
        <ResourceExportButton resourceList={store.listShown(store.poolList).map((one) => ({ kind: 'pool', key: one.id, name: one.name, path: `/pool/${one.id}` }))} />
      </>}>
      <Section>
        {store.listShown(store.poolList).length === 0 && <Empty>{t('No pool yet.')}</Empty>}
        <CardColumns minWidth={300}>
          {store.listShown(store.poolList).map((pool) => (
            <Card key={pool.id}>
              <CardActionArea onClick={() => store.go(`/pool/${pool.id}`)} sx={{ p: 2, height: '100%', display: 'flex', alignItems: 'flex-start', justifyContent: 'flex-start', gap: 1.5 }}>
                <ResourceIcon kind="pool" size={34} />
                <Box sx={{ minWidth: 0 }}>
                  <Typography variant="subtitle2" noWrap sx={{ fontSize: 14.5 }}>{pool.name}</Typography>
                  <Typography variant="caption" color="text.secondary" component="div">{t('{count} connections to {name}', { count: pool.connectionList.length, name: databaseOf(pool.database)?.name ?? pool.database })}</Typography>
                  <Typography variant="caption" color="text.disabled" component="div" sx={{ mt: 0.25 }}>{t('{count} workers', { count: pool.workerCount })}</Typography>
                </Box>
              </CardActionArea>
            </Card>
          ))}
        </CardColumns>
      </Section>
    </Page>
  );
});

// what the last test of the pool found, from the messages: the rows of its reply
function testRowListOf(path) {
  for (let index = store.messageList.length - 1; index >= 0; index -= 1) {
    const message = store.messageList[index];
    if (message.target === path && message.kind === 'pool.test' && message.role === 'reply') return message.content?.[0]?.data?.rowList ?? null;
  }
  return null;
}

export const PoolDetail = observer(function PoolDetail({ id }) {
  const [detail, setDetail] = useState(null);
  useEffect(() => { setDetail(null); }, [id]);
  useEffect(() => { store.call('pool/get', { id }).then(setDetail).catch((error) => setDetail({ error: error.message })); }, [id, store.refreshCount]);
  const path = `/pool/${id}`;
  if (!detail) return <Page kind="pool" title={store.graph.get(path)?.label ?? ''} lead={t('Reading…')} />;
  if (detail.error) return <Page kind="pool" title={id} lead={detail.error} />;
  const database = databaseOf(detail.database);
  // the executions binding it to a side, for their next run (doc/dmt_core_mig_exec.md#accounts-bound-run-by-run)
  const executionList = store.execList.filter((one) => Object.values(one.binding || {}).some((bound) => bound?.pool === id));
  return (
    <Page kind="pool" path={`/pool/${id}`} title={detail.name} isExample={detail.isExample}
      lead={detail.description || t('{count} connections to {name}', { count: detail.connectionList.length, name: database?.name ?? detail.database })}
      action={<>
        <ActionButton icon={<PowerOutlined />} variant="contained" busyKey="pool-test" disabled={detail.connectionList.length === 0} disabledWhy={t('The pool holds no connection yet.')} onClick={() => store.run('pool-test', () => store.messageSend('pool.test', path, {}, 'Test every connection of the pool'))}>{t('Test all')}</ActionButton>
        <ActionButton icon={<GroupAddOutlined />} onClick={() => store.dialogOpen('pool-account-add', { id })}>{t('Add accounts')}</ActionButton>
        <ActionButton icon={<EditOutlined />} onClick={() => store.dialogOpen('pool-edit', { id })}>{t('Edit')}</ActionButton>
        <ResourceExportButton kind="pool" resourceKey={id} name={detail.name} path={path} />
        <ActionButton icon={<DeleteOutline />} color="error" busyKey="pool-remove" disabled={executionList.length > 0} disabledWhy={t('An execution uses it: it is removed once none does.')} onClick={() => store.run('pool-remove', async () => { await store.call('pool/remove', { id }); await store.refresh(); store.go('/pool'); })}>{t('Remove')}</ActionButton>
      </>}>
      <CardColumns minWidth={300} sx={{ mt: 3.5 }}>
        <Card><CardContent>
          <Typography variant="subtitle2" sx={{ lineHeight: '32px', mb: 0.75 }}>{t('Reaches')}</Typography>
          <ButtonBase onClick={() => store.go(`/database/${detail.database}`)} sx={{ gap: 1, px: 0.75, py: 0.5, mx: -0.75, borderRadius: 1, '&:hover': { bgcolor: 'action.hover' } }}>
            <ResourceIcon kind="database" size={24} />
            <Typography sx={{ fontSize: 13.5, fontWeight: 500 }}>{database?.name ?? detail.database}</Typography>
          </ButtonBase>
        </CardContent></Card>
        <Card><CardContent>
          <Typography variant="subtitle2" sx={{ lineHeight: '32px', mb: 0.75 }}>{t('Workers')}</Typography>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline' }}>
            <Typography sx={{ fontSize: 26, fontWeight: 600, lineHeight: 1.1 }}>{detail.workerCount}</Typography>
            <Typography variant="body2" color="text.secondary">{t('{connections} connections × {each} at once through each', { connections: detail.connectionList.length, each: detail.workerPerConnection })}</Typography>
          </Stack>
        </CardContent></Card>
        <Card><CardContent>
          <Typography variant="subtitle2" sx={{ lineHeight: '32px', mb: 0.75 }}>{t('Used by')}</Typography>
          {executionList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No execution works through it yet: bind it on the page of an execution.')}</Typography>}
          <Stack spacing={0.25} sx={{ mx: -0.75 }}>
            {executionList.map((one) => (
              <ButtonBase key={one.id} onClick={() => store.go(`/mig-exec/${one.id}`)} sx={{ justifyContent: 'flex-start', gap: 1, px: 0.75, py: 0.5, borderRadius: 1, '&:hover': { bgcolor: 'action.hover' } }}>
                <ResourceIcon kind="mig-exec" size={24} />
                <Typography noWrap sx={{ fontSize: 13.5, fontWeight: 500 }}>{one.name}</Typography>
              </ButtonBase>
            ))}
          </Stack>
        </CardContent></Card>
      </CardColumns>
      <Section title={t('Connections')} lead={t('Each block is a connection, an account of its own, in the state its last test found it. A block opens its connection.')}>
        <Card><CardContent>
          <BlockMap stateList={POOL_STATE_LIST} sectionList={poolBlockMap(detail, detail.connectionDetailList, testRowListOf(path))} onBlockClick={(block) => store.go(`/connection/${block.id}`)} />
        </CardContent></Card>
      </Section>
      <KindLists resource={{ kind: 'pool', id }} />
      <MessageSection target={path} />
    </Page>
  );
});
