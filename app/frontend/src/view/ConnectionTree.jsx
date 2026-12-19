// The connections in the side panel (doc/dmt_impl_ui_side.md#the-tree-of-a-kind), drawn by the general
// TreeView as folders and files, tight as a file manager lists them:
//
//   AccountTree   Accounts: every connection (an account: one way into one database, as one user), in
//                 the order a person gives them by dragging (its rank: connection/move)
//   PoolTree      Pools: each pool a folder of the accounts it holds, in its own order (dragged inside
//                 the pool); Add accounts… of its menu makes accounts for it
//
// An account stands in Accounts once, and under every pool holding it again: a row under a pool is
// the same connection. Chosen there, it is marked there, and a dashed line of the panel joins it to its
// own row in Accounts (or to the folder Accounts, folded): graph/side-diagram.js sideRelationFinish.
import { useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import AddLinkOutlined from '@mui/icons-material/AddLinkOutlined';
import LayersOutlined from '@mui/icons-material/LayersOutlined';
import LinkOffOutlined from '@mui/icons-material/LinkOffOutlined';
import PersonAddAltOutlined from '@mui/icons-material/PersonAddAltOutlined';
import PowerOutlined from '@mui/icons-material/PowerOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { ExampleMark } from '@wwf971/react-comp-misc/mui';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { SIDE_TREE_HEAD, sideRelationNoteOf } from '../graph/side-diagram.js';
import { sideKnownPropsOf } from './SideFileTree.jsx';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { t } from '../i18n.js';

const go = (item) => { store.sideRowChoose(item.id); store.go(item.path); store.sideOverlayClose(); };
const accountIcon = <PowerOutlined sx={{ fontSize: 15 }} />;
const exampleBadge = (item) => (item.isExample ? <ExampleMark sx={{ fontSize: 8.5, lineHeight: '13px', px: '4px' }} /> : null);

// the account rows of each pool: pool:{pool}/{connection}
const memberKeyOf = (poolId, connectionId) => `pool:${poolId}/${connectionId}`;
const memberOf = (key) => { const found = /^pool:([^/]+)\/(.+)$/.exec(String(key ?? '')); return found ? { poolId: found[1], connectionId: found[2] } : null; };
// the row of a pool a reader chose last, when it stands for the connection shown
const memberChosenOf = (graph) => {
  const member = memberOf(store.sideRowChosen);
  return member && store.path === `/connection/${member.connectionId}` ? store.sideRowChosen : null;
};

// node: the kind Connections in the graph. isFolded, onFoldedChange: its head (Accounts), folded by the
// side panel (on the fork of its branch, or by a click on the head)
export const AccountTree = observer(function AccountTree({ node, isFolded = false, onFoldedChange }) {
  const graph = store.graphToolShown;
  const itemList = useMemo(() => graph.childListOf(node.path).filter((one) => one.kind === 'connection' && !one.isCollection)
    .map((one) => ({ id: one.treeKey, parentId: null, name: t(one.label), path: one.path, isExample: one.isExample, method: one.text })), [graph, node.path]);
  const noteByKey = useMemo(() => sideRelationNoteOf(graph, store.path), [graph, store.path]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <TreeView label="The accounts" title={t('Accounts')} itemList={itemList} selectedId={memberChosenOf(graph) ? null : graph.get(store.path)?.treeKey ?? null}
      isHeadFolder isHeadFolded={isFolded} onHeadFoldedChange={onFoldedChange} isHeadArrowShown={SIDE_TREE_HEAD.isHeadArrowShown} isRightClear={SIDE_TREE_HEAD.isRightClear} rowHeight={SIDE_TREE_HEAD.rowHeight}
      isSearchable searchPlaceholder="Search the accounts" empty="No connection yet."
      // the row of the account chosen under its pool says it is the same one, where the line from there ends
      onOpen={go} noteOf={(item) => (memberChosenOf(graph) && graph.get(store.path)?.treeKey === item.id ? t('the same account') : noteByKey.get(item.id) ?? '')}
      badgeOf={exampleBadge} titleOf={(item) => `${item.name} · ${t(item.method)}`}
      iconOf={() => accountIcon}
      onRename={(item, name) => store.run('rename', () => store.call('resource/rename', { path: item.path, name }).then(() => store.refresh()))}
      // dragged among the accounts: its rank. Its place is the only thing that changes
      onMove={(item, place) => store.run('connection-move', async () => {
        await store.call('connection/move', { id: item.path.split('/').pop(), before: place.beforeId?.split(':')[1] ?? '', after: place.afterId?.split(':')[1] ?? '' });
        await store.refresh();
      })}
      canDrop={(item, { parentId }) => parentId === null}
      menuOf={(item) => [
        { label: 'Open', icon: <TuneOutlined fontSize="small" />, onClick: () => go(item) },
      ]}
      action={(
        <Tooltip title={t('New connection')} disableInteractive>
          <IconButton size="small" aria-label={t('New connection')} onClick={() => store.dialogOpen('connection-create')} sx={{ p: 0.375, color: 'text.secondary' }}><AddLinkOutlined sx={{ fontSize: 16 }} /></IconButton>
        </Tooltip>
      )} />
  );
});

// node: the kind Connection pools in the graph (under Connections)
export const PoolTree = observer(function PoolTree({ node, isFolded = false, onFoldedChange }) {
  const graph = store.graphToolShown;
  const itemList = useMemo(() => {
    const out = [];
    for (const pool of graph.childListOf(node.path).filter((one) => one.kind === 'pool' && !one.isCollection)) {
      const memberList = pool.connectionList ?? [];
      out.push({ id: pool.treeKey, parentId: null, name: t(pool.label), path: pool.path, isFolder: true, isExample: pool.isExample, text: String(memberList.length), poolId: pool.path.split('/').pop() });
      for (const connectionId of memberList) {
        const connection = graph.get(`/connection/${connectionId}`);
        out.push({ id: memberKeyOf(pool.path.split('/').pop(), connectionId), parentId: pool.treeKey, name: t(connection?.label ?? connectionId), path: `/connection/${connectionId}`,
          isExample: connection?.isExample, isMember: true, poolId: pool.path.split('/').pop(), connectionId });
      }
    }
    return out;
  }, [graph, node.path]);
  const noteByKey = useMemo(() => sideRelationNoteOf(graph, store.path), [graph, store.path]); // eslint-disable-line react-hooks/exhaustive-deps
  const poolOf = (poolId) => graph.get(`/pool/${poolId}`);
  // the accounts of a pool written in a new order, or with one more
  const poolWrite = (poolId, connectionList) => store.run('pool-update', async () => {
    await store.call('pool/update', { id: poolId, connectionList });
    await store.refresh();
  });
  const memberListOf = (poolId) => [...(poolOf(poolId)?.connectionList ?? [])];
  const placeIn = (list, connectionId, { beforeId, afterId }) => {
    const rest = list.filter((one) => one !== connectionId);
    const before = memberOf(beforeId)?.connectionId;
    const after = memberOf(afterId)?.connectionId;
    const at = before ? rest.indexOf(before) : after ? rest.indexOf(after) + 1 : rest.length;
    rest.splice(at < 0 ? rest.length : at, 0, connectionId);
    return rest;
  };
  return (
    <TreeView label="The connection pools" title={t('Pools')} itemList={itemList}
      selectedId={memberChosenOf(graph) ?? graph.get(store.path)?.treeKey ?? null}
      foldedIdList={uiState.get('side.pool.foldedList')} onFoldedChange={(list) => uiState.set('side.pool.foldedList', list)}
      // a pool that appears new (made, or added with an example) starts folded
      {...sideKnownPropsOf('side.pool.knownList')}
      isHeadFolder isHeadFolded={isFolded} onHeadFoldedChange={onFoldedChange} isHeadArrowShown={SIDE_TREE_HEAD.isHeadArrowShown} isRightClear={SIDE_TREE_HEAD.isRightClear} rowHeight={SIDE_TREE_HEAD.rowHeight}
      isSearchable searchPlaceholder="Search the pools and their accounts" empty="No pool yet."
      // the pool of the account chosen under it holds it: no word says so beside it
      onOpen={go} onFolderOpen={go} textOf={(item) => item.text} noteOf={(item) => (memberOf(memberChosenOf(graph))?.poolId === item.poolId && !item.isMember ? '' : noteByKey.get(item.id) ?? '')}
      badgeOf={(item) => (item.isMember ? null : exampleBadge(item))} titleOf={(item) => item.name}
      iconOf={(item) => (item.isMember ? accountIcon : <LayersOutlined sx={{ fontSize: 15 }} />)}
      onRename={(item, name) => store.run('rename', () => store.call('resource/rename', { path: item.path, name }).then(() => store.refresh()))}
      canRename={(item) => !item.isMember}
      // an account of a pool is put in order among the accounts of its pool; a pool keeps its place
      canDrag={(item) => item.isMember}
      canDrop={(item, { parentId }) => item.isMember && parentId === `pool:${item.poolId}`}
      onMove={(item, place) => poolWrite(item.poolId, placeIn(memberListOf(item.poolId), item.connectionId, place))}
      menuOf={(item) => (item.isMember ? [
        { label: 'Open', icon: <TuneOutlined fontSize="small" />, onClick: () => go(item) },
        'divider',
        { label: 'Take it out of the pool', icon: <LinkOffOutlined fontSize="small" />, onClick: () => poolWrite(item.poolId, memberListOf(item.poolId).filter((one) => one !== item.connectionId)) },
      ] : [
        { label: 'Add accounts…', icon: <PersonAddAltOutlined fontSize="small" />, onClick: () => store.dialogOpen('pool-account-add', { id: item.poolId }) },
        { label: 'Open', icon: <TuneOutlined fontSize="small" />, onClick: () => go(item) },
      ])}
      action={(
        <Tooltip title={t('New pool')} disableInteractive>
          <IconButton size="small" aria-label={t('New pool')} onClick={() => store.dialogOpen('pool-create')} sx={{ p: 0.375, color: 'text.secondary' }}><LayersOutlined sx={{ fontSize: 16 }} /></IconButton>
        </Tooltip>
      )} />
  );
});
