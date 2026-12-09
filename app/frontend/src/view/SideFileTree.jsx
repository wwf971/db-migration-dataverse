// What stands under a kind in the side panel, as a file tree (doc/dmt_impl_ui_side.md#what-stands-under-a-kind):
// the file style of the panel, its default. The general TreeView, without a head, fills the slot of the
// IconTree straight under the kind (files:{kind}, graph/side-diagram.js), tight as a file manager lists:
//
//   ⊟──◯ Databases
//       ⌄ ◫ M1 Legacy  EXAMPLE  36 tables      a resource holding something is a folder of it: its name
//           ⎔ Scan: every table  EXAMPLE  scan  opens its page, its arrow folds it (remembered)
//         ◫ bb  894 tables ◂┄┄┄┄┄┄┄┄┄┄┄┄┐      a dashed line of the one shown ends at the words of a row,
//                                        ┆      or at the folder it is folded in, or at the kind folded
//
// Its rows are the resources of the kind in the order of the graph, what each holds under it, then each
// kind under the kind as a folder of its resources. The one shown is marked, or the folder folded that
// holds it; how a row is joined to the one shown is said after its name (sideRelationNoteOf). A name
// is changed in place where the resource can be renamed (F2, or its menu). A folder that appears new
// starts folded (side.file.knownList), unless it holds the one shown.
import { useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { ExampleMark, ExternalMark, ResourceIcon } from '@wwf971/react-comp-misc/mui';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { SIDE_TREE_HEAD, sideFileRowListOf, sideRelationNoteOf } from '../graph/side-diagram.js';
import { pathIsRenamable } from '../resource.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { t } from '../i18n.js';

const go = (item) => { store.go(item.path); store.sideOverlayClose(); };
const MARK_SX = { fontSize: 8.5, lineHeight: '13px', px: '4px' };
// an example, or a file opened as External (the file under the pointer: its name and where it is)
const exampleBadge = (item) => {
  if (item.isExample) return <ExampleMark sx={MARK_SX} />;
  if (!item.isExternal) return null;
  const file = store.fileOf(item.externalId);
  return <ExternalMark sx={MARK_SX} title={file ? t('Opened as External: {file}{state}', { file: file.path, state: file.isUnsaved ? t(' · changes not saved') : '' }) : undefined} />;
};
const iconOf = (item) => <ResourceIcon kind={item.kind} status={item.status} size={15} isPlain />;

// What a tree of the panel has shown, so what appears new in it starts folded (knownIdList of TreeView and
// IconTree): kept by workspace and by tree (uiState side.knownList: a tool; side.file.knownList: a kind;
// side.pool.knownList: the pools), as {workspace id}:{scope}. The same kind of another workspace (the input
// mode's) holds other things, and each tree drops what it no longer shows. The workspace is the one the graph
// drawn was read of (store.graphWorkspaceId): none while it is being read, and then nothing is kept
export const sideKnownNameOf = (scope = '') => (store.graphWorkspaceId ? `${store.graphWorkspaceId}:${scope}` : null);
export const sideKnownPropsOf = (key, scope) => {
  const name = sideKnownNameOf(scope);
  if (name === null) return {};
  return { knownIdList: uiState.listOf(key, name), onKnownChange: (list) => uiState.listSet(key, name, list) };
};

// node: the kind in the graph of the tool shown; style: the style of the panel (the words of the rows)
export const KindFileTree = observer(function KindFileTree({ node, style }) {
  const graph = store.graphToolShown;
  const shownPath = store.path;
  const foldedIdList = uiState.get('side.file.foldedList');
  const itemList = useMemo(() => sideFileRowListOf(graph, node.path).map(({ id, parentId, resource, isFolder }) => ({ id, parentId, path: resource.path, name: t(resource.label), kind: resource.kind,
    status: resource.status, isExample: resource.isExample, isExternal: resource.isExternal, externalId: resource.externalId, text: resource.text ? t(resource.text) : '', isFolder })), [graph, node.path]);
  // the one shown, or the outermost folder folded that holds it: it stands in, as a folded item of the panel does
  const selectedId = useMemo(() => {
    const idSet = new Set(itemList.map((item) => item.id));
    if (!idSet.has(shownPath)) return null;
    const foldedSet = new Set(foldedIdList);
    return graph.chainOf(shownPath).map((one) => one.path).find((path) => path !== shownPath && idSet.has(path) && foldedSet.has(path)) ?? shownPath;
  }, [itemList, shownPath, foldedIdList, graph]);
  const noteByPath = useMemo(() => sideRelationNoteOf(graph, shownPath, style), [graph, shownPath, style]);
  return (
    <TreeView label={node.label} itemList={itemList} selectedId={selectedId} isRightClear rowHeight={SIDE_TREE_HEAD.rowHeight}
      // one list of folds for every kind, each tree changing only what it changed; the folders it has shown are
      // its own (by workspace and kind), so one that appears new (a resource holding something, made or added
      // with an example) starts folded
      foldedIdList={foldedIdList} onFoldedChange={(list) => uiState.listChange('side.file.foldedList', foldedIdList, list)}
      {...sideKnownPropsOf('side.file.knownList', node.path)}
      onOpen={go} onFolderOpen={go} iconOf={iconOf} badgeOf={exampleBadge} textOf={(item) => item.text} noteOf={(item) => noteByPath.get(item.id) ?? ''}
      titleOf={(item) => (item.text ? `${item.name} · ${item.text}` : item.name)}
      canRename={(item) => pathIsRenamable(item.path)}
      onRename={(item, name) => store.run('rename', () => store.call('resource/rename', { path: item.path, name }).then(() => store.refresh()))}
      menuOf={(item) => [{ label: 'Open', icon: <TuneOutlined fontSize="small" />, onClick: () => go(item) }]} />
  );
});
