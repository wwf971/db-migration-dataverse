// The dialogs of resource files (doc/dmt_impl_file.md#in-the-app):
//
//   file-import    what a file holds (its kind, its name, what it names and whether that is here), and
//                  importing a copy of it; also where a browser lands a file dropped on it (no path:
//                  nothing can be opened where it is). A file of a held kind (a scope) asks which
//                  database or plan takes it, and its name there
//   file-export    a resource written as a file, in one of the two containers: Export (the menu of the
//                  header), or Save as… of a file opened as External (the resource follows the new file)
//   file-discard   what is not saved thrown away (or a file changed on the disk read again)
//   file-close     an External file closed: what becomes of its changes not saved, asked
import { useEffect, useState } from 'react';
import TextField from '@mui/material/TextField';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { DataTable, FormDialog, KeyValue, SelectField, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { ChoiceCards } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { isApp } from '../api.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { fileClose, fileDiscard, fileImport, fileKindList, fileSave, fileSaveAs, kindOfPath, resourceExport } from './file-act.js';

const TOOL_LABEL = { migration: 'Migration', check: 'Migration check', sql2fetchxml: 'SQL to FetchXML' };

// what a file names outside itself, each said found here or not
function NeedTable({ needList }) {
  if (!needList?.length) return <Typography variant="body2" color="text.secondary">{t('It names nothing outside itself.')}</Typography>;
  return (
    <DataTable rowList={needList} rowKey={(row) => row.key} tableId="file-need"
      columnList={[
        { key: 'name', title: 'What it names', render: (row) => <TwoLine main={row.nameHere || row.name || row.key} sub={row.kindHere || row.kind} /> },
        { key: 'isFound', title: 'Here', isNoWrap: true, render: (row) => <StatusChip status={row.isFound ? 'done' : 'warning'} label={row.isFound ? 'found' : 'not found'} /> },
      ]} />
  );
}

// the label of a kind of resource (a database, a migration check plan), as the kinds of files say it
const kindLabelOf = (kind) => fileKindList.list.find((one) => one.kind === kind)?.label ?? kind;
// what a scope file holds, in words: tables or option sets
const SCOPE_TYPE_WORD = { table: 'Tables', choice: 'Option sets' };

// a file of a held kind (a scope) goes into a holder chosen: the one whose page is shown (or what it holds),
// else the one it was written from when it is here, else the first; its name there, else its own
function useHolderChoice(seen) {
  const [holderList, setHolderList] = useState(null);
  const [holder, setHolder] = useState('');
  useEffect(() => {
    if (!seen.isHeld) return;
    store.call('scope/holder/list', { tool: store.tool }).then((out) => {
      const list = out.holderList ?? [];
      setHolderList(list);
      const shown = kindOfPath(store.path);
      const shownHolder = shown?.holder ?? shown?.key;
      setHolder([shownHolder, seen.heldBy?.key].find((one) => one && list.some((each) => each.id === one)) ?? list[0]?.id ?? '');
    }).catch(() => setHolderList([]));
  }, [seen]);
  return { holderList, holder, setHolder };
}

function FileImport({ seen, path, content, name, onClose }) {
  const isTaken = seen.isTaken !== false;
  const { holderList, holder, setHolder } = useHolderChoice(seen);
  const [newName, setNewName] = useState('');
  if (seen.isHeld) {
    const why = !isTaken ? t(seen.takenWhy) : !holderList ? t('Reading…') : !holderList.length ? t('Nothing here may hold it yet: make a database or a plan first.') : !holder ? t('Choose where it goes first.') : '';
    return (
      <FormDialog title={t('Import {name}', { name: seen.name || seen.fileName })} actionLabel={t('Import')} busyKey="file-import" onClose={onClose}
        lead={t('A scope is held by a database or a plan: a copy of it is made in the one you choose, saying the file it came from. The file is left as it is.')}
        isDisabled={Boolean(why)} actionWhy={why}
        onAction={() => fileImport({ ...(path ? { path } : { content, name }), holder, newName: newName.trim() })}>
        <KeyValue item={[
          ['File', seen.fileName],
          ['What it is', t(seen.kindLabel)],
          ['Of', t(SCOPE_TYPE_WORD[seen.summary?.type] ?? seen.summary?.type ?? '')],
          ['Items', String(seen.summary?.itemCount ?? 0)],
          ['Groups', String(seen.summary?.groupCount ?? 0)],
          ['Held where it was written', seen.heldBy ? `${seen.heldBy.name} (${t(kindLabelOf(seen.heldBy.kind))})` : ''],
          ['When it was written', seen.written?.time ? timeShort(seen.written.time) : ''],
        ]} />
        {!isTaken && <Typography variant="body2" color="warning.main" sx={{ fontWeight: 600 }}>{t(seen.takenWhy)}</Typography>}
        <SelectField label={t('Held by')} value={holder} onChange={setHolder} isSearchable emptyLabel={t('choose one')}
          optionList={(holderList ?? []).map((one) => ({ value: one.id, label: `${one.name} · ${t(kindLabelOf(one.kind))}` }))} />
        <TextField label={t('Name')} value={newName} onChange={(event) => setNewName(event.target.value)} placeholder={seen.name} slotProps={{ inputLabel: { shrink: true } }} />
      </FormDialog>
    );
  }
  const lead = path
    ? t('A copy of what the file holds is made in the workspace; the file is left as it is. To work on it where it is, open it instead.')
    : t('A browser gives no path of a file, so it cannot be opened where it is: a copy of what it holds is made in the workspace instead.');
  return (
    <FormDialog title={t('Import {name}', { name: seen.name || seen.fileName })} lead={lead} actionLabel={t('Import')} busyKey="file-import" onClose={onClose}
      isDisabled={!isTaken} actionWhy={seen.takenWhy ? t(seen.takenWhy) : ''}
      onAction={() => fileImport(path ? { path } : { content, name })}>
      <KeyValue item={[
        ['File', seen.fileName],
        ['What it is', t(seen.kindLabel)],
        ['Name', seen.name],
        ['Taken by', (seen.toolList ?? []).map((one) => t(TOOL_LABEL[one] ?? one)).join(', ')],
        ['When it was written', seen.written?.time ? timeShort(seen.written.time) : ''],
        ['Items', String(seen.itemList?.length ?? 0)],
      ]} />
      {!isTaken && <Typography variant="body2" color="warning.main" sx={{ fontWeight: 600 }}>{t(seen.takenWhy)}</Typography>}
      {seen.isKeyTaken && <Typography variant="body2" color="text.secondary">{t('The workspace has a resource of its id already: the copy gets an id of its own.')}</Typography>}
      <Typography variant="subtitle2">{t('What it names')}</Typography>
      <Typography variant="body2" color="text.secondary">{t('What is not found here is said by the resource once it is in, and bound anew there: never an error of the file.')}</Typography>
      <NeedTable needList={seen.needList} />
    </FormDialog>
  );
}

// export: a resource of the workspace ({ resourceKey, name, path }: never a param named key, which React keeps
// for itself); save-as: an open file ({ file }). A resource
// carrying the files of its run (a check report holding the execution as it was: hasRunFile of its node)
// is a zip: one YAML file greyed out, saying why
function FileExport({ mode = 'export', resourceKey, name, container: containerStart, path, file, onClose }) {
  const isSaveAs = mode === 'save-as';
  const isFileCarried = Boolean(store.graph.get(isSaveAs ? file.resourcePath : path)?.hasRunFile);
  const [container, setContainer] = useState(isFileCarried ? 'zip' : isSaveAs ? file.container : containerStart ?? 'yaml');
  const title = isSaveAs ? t('Save {file} as', { file: file.fileName }) : t('Export {name}', { name });
  const lead = isSaveAs
    ? t('The resource is written to another file, and follows it from then on; the file it was is left as it is.')
    : isApp() ? t('The resource is written as a file where you choose: to keep, to send, to open again.') : t('The resource is written as a file and downloaded.');
  return (
    <FormDialog title={title} lead={lead} actionLabel={isSaveAs ? t('Choose where…') : isApp() ? t('Choose where…') : t('Download')} busyKey={isSaveAs ? 'file-save' : 'file-export'} onClose={onClose}
      onAction={async () => { if (isSaveAs) { if (await fileSaveAs({ ...file, container })) onClose(); } else await resourceExport({ key: resourceKey, name, container }); }}>
      <Typography variant="subtitle2">{t('What the file is')}</Typography>
      <ChoiceCards value={container} onChange={setContainer} label={t('What the file is')} optionList={[
        { value: 'yaml', label: t('One YAML file'), description: t('Everything the resource holds in one text, read and changed in any editor: for what is small'),
          isDisabled: isFileCarried, why: t('It carries the files of its run (the outcome of every row): only a zip holds files.') },
        { value: 'zip', label: t('A zip of YAML files'), description: t('A folder of files, one per item, packed: for a resource holding what was read from a database') },
      ]} />
    </FormDialog>
  );
}

function FileDiscard({ file, isChangedOnDisk = false, onClose }) {
  return (
    <FormDialog title={isChangedOnDisk ? t('Read {file} again?', { file: file.fileName }) : t('Throw away what is not saved in {file}?', { file: file.fileName })}
      lead={isChangedOnDisk ? t('The resource is read again from the file as it is on the disk now. What was changed here and not saved is lost.')
        : t('The resource is read again from the file: what was changed since it was saved is lost, and its temp file removed.')}
      actionLabel={isChangedOnDisk ? t('Read it again') : t('Throw away')} actionColor="error" busyKey="file-discard" onClose={onClose} onAction={() => fileDiscard(file.key)} />
  );
}

function FileClose({ file, onClose }) {
  const [then, setThen] = useState('save');
  if (!file.isUnsaved) {
    return (
      <FormDialog title={t('Close {file}?', { file: file.fileName })} lead={t('Its resource goes from the app; the file stays as it is on the disk, and is opened again by dropping it on the window.')}
        actionLabel={t('Close')} busyKey="file-close" onClose={onClose} onAction={() => fileClose(file)} />
    );
  }
  return (
    <FormDialog title={t('Close {file}?', { file: file.fileName })} lead={t('It has changes not saved. Its resource goes from the app; the file stays on the disk.')}
      actionLabel={then === 'save' ? t('Save and close') : t('Close, throwing them away')} actionColor={then === 'save' ? undefined : 'error'} busyKey="file-close" onClose={onClose}
      isDisabled={then === 'save' && (file.isChangedOnDisk || file.isMissing)}
      actionWhy={file.isMissing ? t('The file is gone from the disk: save it as another file first') : t('The file changed on the disk since it was read here: read it again, or save over it first')}
      onAction={async () => {
        if (then === 'save') {
          const saved = await fileSave(file.key);
          if (!saved) return;
          await fileClose(saved);
        } else {
          await fileClose(file, true);
        }
      }}>
      <Box>
        <ChoiceCards value={then} onChange={setThen} label={t('What becomes of the changes not saved')} optionList={[
          { value: 'save', label: t('Saved into the file'), description: t('The file is written first (what it held kept beside it as its back file), then closed') },
          { value: 'discard', label: t('Thrown away'), description: t('The file stays as it was saved; the temp file holding the changes is removed') },
        ]} />
      </Box>
    </FormDialog>
  );
}

export const fileDialogs = { 'file-import': FileImport, 'file-export': FileExport, 'file-discard': FileDiscard, 'file-close': FileClose };
