// Everything Migration check input holds, managed in one panel (doc/chk_impl_input_ui.md#managing-everything):
// the tree of the side panel, compact and whole, with what the side panel only shows done from it. A kind is a
// folder folded and opened; a thing of it is made there (the + of its folder), named in its place, dragged to
// another place among those of its kind, removed; several ticked are removed, or put into a pack, at once.
//
// It is the tree of the panel a pack is prepared in (TreeView of the kit with its boxes: the left pane of
// TreePick), over the same entries (check-input-entry.js): what is ticked here is what is in the pack there.
import { observer } from 'mobx-react-lite';
import { useEffect, useMemo, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import OpenInNewOutlined from '@mui/icons-material/OpenInNewOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { ActionButton, DetailDialog, ExampleMark, FormDialog, ResourceIcon } from '@wwf971/react-comp-misc/mui';
import { nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { leafListUnder, tickOfFolder } from '@wwf971/react-comp-misc/mui/tree-pick-data.js';
import { pathIsRenamable } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { INPUT_NAME_WORD, INPUT_NEW_LABEL } from './check-input-data.js';
import { entryIsMadeAtOnce, entryKindLabel, entryMake, entryMakeDialogOf, entryMove, entryNameOf, entryRemove, entryRename, entryTextOf, entryTreeRead } from './check-input-entry.js';

const MANAGE_KEY = 'check-input-manage';
const ROW_BUTTON_SX = { p: 0.25, color: 'text.secondary' };
const entryIcon = (item, state) => <ResourceIcon kind={item.nodeKind} status={item.errorCount ? 'failed' : item.warningCount ? 'warning' : ''} size={15} isPlain={!item.isFolder || !state?.isOpen} />;

// what the + of a folder says it makes
const makeLabelOf = (folder) => (folder.make.type === 'input' ? INPUT_NEW_LABEL[folder.make.kind]
  : folder.make.type === 'plugin' ? folder.make.labelNew : { connection: 'New connection', pool: 'New pool', database: 'New database' }[folder.make.kind] ?? 'New');

export const CheckInputManage = observer(function CheckInputManage({ onClose }) {
  const [itemList, setItemList] = useState(null);
  const [error, setError] = useState('');
  const [tickList, setTickList] = useState([]);
  const [foldedIdList, setFoldedIdList] = useState([]);
  const [renameAskId, setRenameAskId] = useState(null);
  const [removeList, setRemoveList] = useState(null);
  // read again whenever anything of the workspace changed (every act here reads everything again)
  useEffect(() => {
    let isCurrent = true;
    entryTreeRead().then((list) => { if (isCurrent) { setItemList(list); setError(''); } }).catch((failed) => { if (isCurrent) setError(failed.message); });
    return () => { isCurrent = false; };
  }, [store.refreshCount]);
  const shownList = useMemo(() => (itemList ?? []).map((item) => ({ ...item, name: entryNameOf(item, t) })), [itemList]);
  const itemById = useMemo(() => new Map(shownList.map((item) => [item.id, item])), [shownList]);
  const tickSet = useMemo(() => new Set(tickList.filter((id) => itemById.has(id))), [tickList, itemById]);
  const tickedList = shownList.filter((item) => tickSet.has(item.id));
  const act = (run, success) => store.run(MANAGE_KEY, async () => { try { return await run(); } finally { await store.refresh(); } }, success);

  const tick = (item, isTicked) => {
    const idList = item.isFolder ? leafListUnder(shownList, item.id).map((one) => one.id) : [item.id];
    setTickList(isTicked ? [...new Set([...tickList, ...idList])] : tickList.filter((id) => !idList.includes(id)));
  };
  const open = (item) => { store.dialogClose(); store.go(item.path); };
  const packOpen = (list) => store.dialogOpen('check-input-pack-export', { chosenList: list.map((item) => item.id) });
  // a thing made in a folder: at once and named in its place, or through the form of its kind
  const make = (folder) => {
    if (!entryIsMadeAtOnce(folder)) { store.dialogOpen(entryMakeDialogOf(folder)); return; }
    const siblingList = shownList.filter((item) => item.parentId === folder.id);
    const name = folder.make.type === 'input' && folder.make.kind === 'action' ? '' : nameDefault(folder.make.type === 'input' ? INPUT_NAME_WORD[folder.make.kind] ?? entryKindLabel(folder.make) : folder.make.label, siblingList);
    setFoldedIdList(foldedIdList.filter((id) => id !== folder.id && id !== folder.parentId));
    act(async () => { setRenameAskId(await entryMake(folder, name)); });
  };
  const move = (item, { beforeId, afterId }) => act(() => entryMove(item, { before: itemById.get(beforeId)?.key ?? '', after: itemById.get(afterId)?.key ?? '' }));
  const folderMakeList = shownList.filter((item) => item.isFolder && item.make);
  const menuOf = (item) => (item.isFolder
    ? (item.make ? [{ label: makeLabelOf(item), icon: <AddOutlined fontSize="small" />, onClick: () => make(item) }] : [])
    : [
      { label: 'Open its page', icon: <OpenInNewOutlined fontSize="small" />, onClick: () => open(item) },
      ...(item.type === 'input' ? [{ label: 'Duplicate', icon: <ContentCopyOutlined fontSize="small" />, onClick: () => act(() => store.call('check-input/resource/duplicate', { kind: item.kind, id: item.key })) }] : []),
      { label: 'Export…', icon: <SaveAltOutlined fontSize="small" />, onClick: () => packOpen([item]) },
      'divider',
      { label: 'Remove…', icon: <DeleteOutline fontSize="small" />, color: 'error', onClick: () => setRemoveList([item]) },
    ]);
  const countText = itemList ? t('{count} things, {ticked} ticked', { count: shownList.filter((item) => !item.isFolder).length, ticked: tickedList.length }) : t('Reading…');
  return (
    <DetailDialog title={t('Manage resources')} width="md" onClose={onClose}
      lead={t('Everything this tool holds, as the side panel lists it. Make a thing with the + of its kind, name it in its place, drag it to another place among those of its kind, or tick several to remove them or put them into a pack.')}
      headerActions={<>
        <ActionButton icon={<SaveAltOutlined />} disabled={!tickedList.length} disabledWhy={t('Tick what goes into the pack first.')} onClick={() => packOpen(tickedList)}>
          {tickedList.length ? t('Export {count}…', { count: tickedList.length }) : t('Export…')}
        </ActionButton>
        <ActionButton icon={<DeleteOutline />} color="error" disabled={!tickedList.length} disabledWhy={t('Tick what is removed first.')} onClick={() => setRemoveList(tickedList)}>
          {tickedList.length ? t('Remove {count}…', { count: tickedList.length }) : t('Remove…')}
        </ActionButton>
      </>}>
      {error && <Alert severity="error" sx={{ py: 0, flex: 'none' }}>{error}</Alert>}
      <Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', border: 1, borderColor: 'divider', borderRadius: 1.5, bgcolor: 'background.default', overflow: 'hidden' }}>
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', p: 0.5, display: 'flex', flexDirection: 'column' }}>
          <TreeView itemList={shownList} selectedId={null} foldedIdList={foldedIdList} onFoldedChange={setFoldedIdList} title={countText} isHeadSticky isSearchable searchPlaceholder="Find by name" label="Resources"
            empty={itemList ? 'Nothing is written yet.' : 'Reading…'} sx={{ flex: 1 }}
            iconOf={entryIcon} badgeOf={(item) => (item.isExample ? <ExampleMark sx={{ ml: 0.25 }} /> : null)} textOf={(item) => entryTextOf(item, t)}
            tickOf={(item) => (item.isFolder ? tickOfFolder(shownList, item.id, tickSet) : tickSet.has(item.id))} onTick={tick}
            onOpen={(item) => tick(item, !tickSet.has(item.id))}
            menuOf={menuOf} spaceMenuOf={() => folderMakeList.map((folder) => ({ label: makeLabelOf(folder), icon: <AddOutlined fontSize="small" />, onClick: () => make(folder) }))}
            canRename={(item) => !item.isFolder && pathIsRenamable(item.path)} onRename={(item, name) => act(() => entryRename(item, name))} renameAskId={renameAskId} onRenameEnd={() => setRenameAskId(null)}
            canDrag={(item) => Boolean(item.isOrdered) && !store.busy[MANAGE_KEY]} canDrop={(item, { parentId, position }) => parentId === item.parentId && position !== 'inside'} onMove={move}
            actionOf={(item) => (item.isFolder
              ? item.make && (
                <Tooltip title={t(makeLabelOf(item))} disableInteractive>
                  <IconButton size="small" tabIndex={-1} aria-label={t(makeLabelOf(item))} onClick={() => make(item)} sx={ROW_BUTTON_SX}><AddOutlined sx={{ fontSize: 16 }} /></IconButton>
                </Tooltip>
              )
              : (
                <>
                  {pathIsRenamable(item.path) && (
                    <Tooltip title={t('Rename')} disableInteractive>
                      <IconButton size="small" tabIndex={-1} aria-label={t('Rename {name}', { name: item.name })} onClick={() => setRenameAskId(item.id)} sx={ROW_BUTTON_SX}><EditOutlined sx={{ fontSize: 14 }} /></IconButton>
                    </Tooltip>
                  )}
                  <Tooltip title={t('Remove…')} disableInteractive>
                    <IconButton size="small" tabIndex={-1} aria-label={t('Remove {name}…', { name: item.name })} onClick={() => setRemoveList([item])} sx={ROW_BUTTON_SX}><DeleteOutline sx={{ fontSize: 15 }} /></IconButton>
                  </Tooltip>
                </>
              ))} />
        </Box>
      </Box>
      {removeList && <ManageRemove itemList={removeList} onClose={() => setRemoveList(null)} onDone={(goneList) => setTickList(tickList.filter((id) => !goneList.includes(id)))} />}
    </DetailDialog>
  );
});

// several things removed for good, asked first: each by the api of its kind, one refused said with why and
// the others removed all the same
function ManageRemove({ itemList, onClose, onDone }) {
  const [failedList, setFailedList] = useState([]);
  const run = () => store.run('check-input-manage-remove', async () => {
    const gone = [];
    const failed = [];
    for (const item of itemList) {
      try {
        await entryRemove(item);
        gone.push(item.id);
      } catch (refused) {
        failed.push({ name: item.name, why: refused.message });
      }
    }
    await store.refresh();
    onDone(gone);
    if (failed.length) setFailedList(failed);
    else onClose();
    return gone;
  }, (gone) => t('{count} removed', { count: gone.length }));
  if (failedList.length) {
    return (
      <FormDialog title={t('Not everything was removed')} onClose={onClose} lead={t('What could not be removed stays as it is:')}>
        <Stack spacing={0.75}>{failedList.map((one) => <Typography key={one.name} variant="body2" sx={{ overflowWrap: 'anywhere' }}>· {one.name}: {one.why}</Typography>)}</Stack>
      </FormDialog>
    );
  }
  return (
    <FormDialog title={itemList.length === 1 ? t('Remove {name}?', { name: itemList[0].name }) : t('Remove {count} things?', { count: itemList.length })} actionLabel={t('Remove')} actionColor="error"
      actionIcon={<DeleteOutline />} busyKey="check-input-manage-remove" onAction={run} onClose={onClose}
      lead={t('They are taken away for good. What names one of them says it is not here from then on, and goes on without it.')}>
      {itemList.length > 1 && (
        <Box sx={{ maxHeight: 220, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <Stack spacing={0.5}>
            {itemList.map((item) => (
              <Stack key={item.id} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                <ResourceIcon kind={item.nodeKind} size={18} isPlain />
                <Typography variant="body2" noWrap sx={{ minWidth: 0 }}>{item.name}</Typography>
                <Typography variant="caption" color="text.secondary" noWrap sx={{ flex: 'none' }}>{t(entryKindLabel(item))}</Typography>
              </Stack>
            ))}
          </Stack>
        </Box>
      )}
    </FormDialog>
  );
}

export const checkInputManageDialogs = { 'check-input-manage': CheckInputManage };
