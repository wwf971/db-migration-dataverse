// The trees of the tool SQL to FetchXML in the side panel (doc/s2f_impl_ui.md#the-tree-of-a-conversion),
// drawn by the general TreeView:
//
//   QueryTree   the queries kept of a conversion, under its playground: the groups as folders, the queries as files
//   TsqlTree    the T-SQL texts kept on their own: the groups as folders, each text a folder of its versions
//
// What they say here is what their things mean: a click goes to the page of a thing, a name is
// changed by the path of the resource, a thing dragged is put in order by the backend (its rank), and
// the folders folded are remembered. A row joined to the one shown (a query to the version it takes
// its text from) says how, right after its name, where the dashed line of the panel ends.
import { useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import CallSplitOutlined from '@mui/icons-material/CallSplitOutlined';
import CommitOutlined from '@mui/icons-material/CommitOutlined';
import CreateNewFolderOutlined from '@mui/icons-material/CreateNewFolderOutlined';
import DeleteOutlined from '@mui/icons-material/DeleteOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import FolderOutlined from '@mui/icons-material/FolderOutlined';
import InsertDriveFileOutlined from '@mui/icons-material/InsertDriveFileOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import NoteAddOutlined from '@mui/icons-material/NoteAddOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { SIDE_TREE_HEAD, sideRelationNoteOf } from '../graph/side-diagram.js';
import { store } from '../store.js';
import { sqlStore } from '../sql2fetchxml-store.js';
import { uiState } from '../ui-state.js';
import { t } from '../i18n.js';

const idOf = (key) => key.split(':')[1];
const WORD = {
  fetchxml: { label: 'The FetchXML queries kept', newOne: 'New FetchXML query', newIn: 'New FetchXML query in it' },
  csharp: { label: 'The C# programs kept', newOne: 'New C# program', newIn: 'New C# program in it' },
  javascript: { label: 'The JavaScript programs kept', newOne: 'New JavaScript program', newIn: 'New JavaScript program in it' },
};

// the things of a place in the order the graph has them: a group, then what it holds (and, of a T-SQL text, its versions)
function itemListOf(graph, path) {
  const out = [];
  const add = (one, parentId) => {
    const isText = one.kind === 'tsql-text';
    out.push({ id: one.treeKey, parentId, name: one.label, isFolder: Boolean(one.isGroup) || isText, path: one.path, kind: one.kind, isFrozen: one.isFrozen, isHead: one.isHead, isBound: one.isBound,
      text: one.isGroup ? String(graph.childListOf(one.path).length) : one.kind === 'tsql-version' ? t(one.text) : '' });
    if (one.isGroup || isText) for (const held of graph.childListOf(one.path).filter((item) => item.isTree)) add(held, one.treeKey);
  };
  for (const one of graph.childListOf(path).filter((item) => item.isTree)) add(one, null);
  return out;
}

// node: the conversion in the graph of the resources (its target says what its queries are written as).
// isFolded, onFoldedChange: its head (Queries) is a folder, folded by the side panel (on the fork
// of its branch, or by a click on the head)
export const QueryTree = observer(function QueryTree({ node, isFolded = false, onFoldedChange }) {
  const { graph } = store;
  const target = node.target ?? 'fetchxml';
  const word = WORD[target] ?? WORD.fetchxml;
  const itemList = useMemo(() => itemListOf(graph, node.path), [graph, node.path]);
  const noteByKey = useMemo(() => sideRelationNoteOf(graph, store.path), [graph, store.path]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = (item) => { store.go(item.path); store.sideOverlayClose(); };
  const newQuery = (group = null) => sqlStore.queryNew(target, group);
  return (
    <TreeView label={word.label} title={t('Queries')} itemList={itemList} selectedId={graph.get(store.path)?.treeKey ?? null}
      foldedIdList={uiState.get('s2f.tree.foldedList')} onFoldedChange={(list) => uiState.set('s2f.tree.foldedList', list)}
      isHeadFolder isHeadFolded={isFolded} onHeadFoldedChange={onFoldedChange} isHeadArrowShown={SIDE_TREE_HEAD.isHeadArrowShown} isRightClear={SIDE_TREE_HEAD.isRightClear} rowHeight={SIDE_TREE_HEAD.rowHeight}
      isSearchable searchPlaceholder="Search the queries" empty="No query is kept yet."
      onOpen={go} onFolderOpen={go} textOf={(item) => item.text} noteOf={(item) => noteByKey.get(item.id) ?? ''} titleOf={(item) => item.name}
      // a query taking its text from a T-SQL text says so by its mark
      iconOf={(item, { isOpen }) => (item.isFolder ? (isOpen ? <FolderOpenOutlined sx={{ fontSize: 16 }} /> : <FolderOutlined sx={{ fontSize: 16 }} />)
        : item.isBound ? <LockOutlined sx={{ fontSize: 15 }} /> : <InsertDriveFileOutlined sx={{ fontSize: 15 }} />)}
      onRename={(item, name) => sqlStore.treeRename(item.path, name)}
      onMove={(item, place) => sqlStore.treeMove(item.id, place)}
      // a group stands among the groups; a query among them, or in a group
      canDrop={(item, { parentId }) => (item.isFolder ? parentId === null : true)}
      menuOf={(item) => (item.isFolder ? [
        { label: word.newIn, icon: <NoteAddOutlined fontSize="small" />, onClick: () => newQuery(idOf(item.id)) },
        { label: 'Details…', icon: <TuneOutlined fontSize="small" />, onClick: () => store.dialogOpen('sql-group-edit', { id: idOf(item.id) }) },
        'divider',
        { label: 'Remove…', icon: <DeleteOutlined fontSize="small" />, color: 'error', onClick: () => store.dialogOpen('sql-group-remove', { id: idOf(item.id), name: item.name }) },
      ] : [
        { label: 'Details…', icon: <TuneOutlined fontSize="small" />, onClick: () => store.dialogOpen('sql-query-edit', { id: idOf(item.id) }) },
        'divider',
        { label: 'Remove…', icon: <DeleteOutlined fontSize="small" />, color: 'error', onClick: () => store.dialogOpen('sql-query-remove', { id: idOf(item.id), name: item.name }) },
      ])}
      action={(
        <>
          <Tooltip title={t(word.newOne)} disableInteractive>
            <IconButton size="small" aria-label={t(word.newOne)} onClick={() => newQuery()} sx={{ p: 0.375, color: 'text.secondary' }}><NoteAddOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Tooltip>
          <Tooltip title={t('New group')} disableInteractive>
            <IconButton size="small" aria-label={t('New group')} onClick={() => sqlStore.groupNew(target, false)} sx={{ p: 0.375, color: 'text.secondary' }}><CreateNewFolderOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Tooltip>
        </>
      )} />
  );
});

// The T-SQL texts: groups as folders, each text a folder of its versions, the latest first. A version a
// query is bound to is frozen: its mark is a lock. A text is renamed and put in order like a query;
// a version is neither (its number is its name)
export const TsqlTree = observer(function TsqlTree({ node, isFolded = false, onFoldedChange }) {
  const { graph } = store;
  const itemList = useMemo(() => itemListOf(graph, node.path), [graph, node.path]);
  const noteByKey = useMemo(() => sideRelationNoteOf(graph, store.path), [graph, store.path]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = (item) => { store.go(item.path); store.sideOverlayClose(); };
  const isVersion = (item) => item.kind === 'tsql-version';
  const isText = (item) => item.kind === 'tsql-text';
  return (
    <TreeView label="The T-SQL texts kept" title={t('Texts')} itemList={itemList} selectedId={graph.get(store.path)?.treeKey ?? null}
      foldedIdList={uiState.get('s2f.tree.foldedList')} onFoldedChange={(list) => uiState.set('s2f.tree.foldedList', list)}
      isHeadFolder isHeadFolded={isFolded} onHeadFoldedChange={onFoldedChange} isHeadArrowShown={SIDE_TREE_HEAD.isHeadArrowShown} isRightClear={SIDE_TREE_HEAD.isRightClear} rowHeight={SIDE_TREE_HEAD.rowHeight}
      isSearchable searchPlaceholder="Search the texts" empty="No T-SQL text is kept yet."
      onOpen={go} onFolderOpen={go} textOf={(item) => item.text} noteOf={(item) => noteByKey.get(item.id) ?? ''} titleOf={(item) => item.name}
      iconOf={(item, { isOpen }) => (isVersion(item) ? (item.isFrozen ? <LockOutlined sx={{ fontSize: 14 }} /> : <CommitOutlined sx={{ fontSize: 15 }} />)
        : isText(item) ? <ArticleOutlined sx={{ fontSize: 15 }} /> : isOpen ? <FolderOpenOutlined sx={{ fontSize: 16 }} /> : <FolderOutlined sx={{ fontSize: 16 }} />)}
      onRename={(item, name) => sqlStore.treeRename(item.path, name)} canRename={(item) => !isVersion(item)}
      onMove={(item, place) => sqlStore.treeMove(item.id, place)} canDrag={(item) => !isVersion(item)}
      // a group stands among the groups; a text among them, or in a group (never in another text)
      canDrop={(item, { parentId }) => (isVersion(item) ? false : item.kind === 'sql-group' ? parentId === null : parentId === null || parentId.startsWith('group:'))}
      menuOf={(item) => (isVersion(item) ? [
        { label: 'New conversion bound to it…', icon: <CallSplitOutlined fontSize="small" />, onClick: () => go(item) },
      ] : isText(item) ? [
        { label: 'Details…', icon: <TuneOutlined fontSize="small" />, onClick: () => store.dialogOpen('sql-tsql-edit', { id: idOf(item.id) }) },
        'divider',
        { label: 'Remove…', icon: <DeleteOutlined fontSize="small" />, color: 'error', isDisabled: graph.childListOf(item.path).some((one) => one.isFrozen),
          onClick: () => store.dialogOpen('sql-tsql-remove', { id: idOf(item.id), name: item.name }) },
      ] : [
        { label: 'New T-SQL text in it', icon: <NoteAddOutlined fontSize="small" />, onClick: () => sqlStore.tsqlNew(idOf(item.id)) },
        { label: 'Details…', icon: <TuneOutlined fontSize="small" />, onClick: () => store.dialogOpen('sql-group-edit', { id: idOf(item.id) }) },
        'divider',
        { label: 'Remove…', icon: <DeleteOutlined fontSize="small" />, color: 'error', onClick: () => store.dialogOpen('sql-group-remove', { id: idOf(item.id), name: item.name }) },
      ])}
      action={(
        <>
          <Tooltip title={t('New T-SQL text')} disableInteractive>
            <IconButton size="small" aria-label={t('New T-SQL text')} onClick={() => sqlStore.tsqlNew()} sx={{ p: 0.375, color: 'text.secondary' }}><NoteAddOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Tooltip>
          <Tooltip title={t('New group')} disableInteractive>
            <IconButton size="small" aria-label={t('New group')} onClick={() => sqlStore.groupNew('tsql', false)} sx={{ p: 0.375, color: 'text.secondary' }}><CreateNewFolderOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Tooltip>
        </>
      )} />
  );
});
