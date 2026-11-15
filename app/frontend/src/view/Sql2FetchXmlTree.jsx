// The queries kept of a conversion, in the side panel under its playground (doc/s2f_impl_ui.md#the-tree-of-a-conversion):
// a tree of folders and files, the groups as folders, drawn by the general TreeView. What it says
// here is what its things mean: a click goes to the page of a query or a group, a name is changed
// by the path of the resource, a thing dragged is put in order by the backend (its rank), and the
// folders folded are remembered.
import { useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import CreateNewFolderOutlined from '@mui/icons-material/CreateNewFolderOutlined';
import DeleteOutlined from '@mui/icons-material/DeleteOutlined';
import NoteAddOutlined from '@mui/icons-material/NoteAddOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { TreeView } from '../components/TreeView.jsx';
import { SIDE_TREE_HEAD } from '../graph/side-diagram.js';
import { store } from '../store.js';
import { sqlStore } from '../sql2fetchxml-store.js';
import { uiState } from '../ui-state.js';
import { t } from '../i18n.js';

const idOf = (key) => key.split(':')[1];

// node: the conversion in the graph of the resources (its target says what its queries are written as).
// isFolded, onFoldedChange: its head (Queries) is a folder, folded by the side panel (on the fork
// of its branch, or by a click on the head)
export const QueryTree = observer(function QueryTree({ node, isFolded = false, onFoldedChange }) {
  const { graph } = store;
  const target = node.target ?? 'fetchxml';
  const isCsharp = target === 'csharp';
  // the groups and the queries of the conversion, in the order the graph has them: a group, then what it holds
  const itemList = useMemo(() => {
    const out = [];
    for (const one of graph.childListOf(node.path).filter((item) => item.isTree)) {
      out.push({ id: one.treeKey, parentId: null, name: one.label, isFolder: Boolean(one.isGroup), path: one.path, text: one.isGroup ? String(graph.childListOf(one.path).length) : '' });
      if (one.isGroup) for (const held of graph.childListOf(one.path)) out.push({ id: held.treeKey, parentId: one.treeKey, name: held.label, isFolder: false, path: held.path, text: '' });
    }
    return out;
  }, [graph, node.path]);
  const go = (item) => { store.go(item.path); store.sideOverlayClose(); };
  const newQuery = (group = null) => sqlStore.queryNew(target, group);
  return (
    <TreeView label={isCsharp ? 'The C# programs kept' : 'The FetchXML queries kept'} title={t('Queries')} itemList={itemList} selectedId={graph.get(store.path)?.treeKey ?? null}
      foldedIdList={uiState.get('s2f.tree.foldedList')} onFoldedChange={(list) => uiState.set('s2f.tree.foldedList', list)}
      isHeadFolder isHeadFolded={isFolded} onHeadFoldedChange={onFoldedChange} isHeadArrowShown={SIDE_TREE_HEAD.isHeadArrowShown} rowHeight={SIDE_TREE_HEAD.rowHeight}
      isSearchable searchPlaceholder="Search the queries" empty="No query is kept yet."
      onOpen={go} onFolderOpen={go} textOf={(item) => item.text} titleOf={(item) => item.name}
      onRename={(item, name) => sqlStore.treeRename(item.path, name)}
      onMove={(item, place) => sqlStore.treeMove(item.id, place)}
      // a group stands among the groups; a query among them, or in a group
      canDrop={(item, { parentId }) => (item.isFolder ? parentId === null : true)}
      menuOf={(item) => (item.isFolder ? [
        { label: isCsharp ? 'New C# program in it' : 'New FetchXML query in it', icon: <NoteAddOutlined fontSize="small" />, onClick: () => newQuery(idOf(item.id)) },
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
          <Tooltip title={t(isCsharp ? 'New C# program' : 'New FetchXML query')} disableInteractive>
            <IconButton size="small" aria-label={t(isCsharp ? 'New C# program' : 'New FetchXML query')} onClick={() => newQuery()} sx={{ p: 0.375, color: 'text.secondary' }}><NoteAddOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Tooltip>
          <Tooltip title={t('New group')} disableInteractive>
            <IconButton size="small" aria-label={t('New group')} onClick={() => sqlStore.groupNew(target, false)} sx={{ p: 0.375, color: 'text.secondary' }}><CreateNewFolderOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Tooltip>
        </>
      )} />
  );
});
