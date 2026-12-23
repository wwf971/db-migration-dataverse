// What is done to a connection file of the list from its menu, each in a small dialog of its own
// (doc/chk_impl_exec_tool.md#the-connection-files): renamed (its name, and the name of its file), copied (a
// second connection file of the same, under another name), removed (its file deleted; one chosen from
// elsewhere is only taken off the list). Changing what it reaches and how it signs in is the dialog of a
// connection (ConnectionNewDialog, opened for its file).
import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { FormDialog } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { connectionFileCopy, connectionFileDelete, connectionFileUpdate, store } from '../store.js';
import { fileNameOf, fileNameProblem } from './ConnectionNewDialog.jsx';

const stemOf = (file) => String(file ?? '').replace(/\.ya?ml$/i, '');
const yamlAfter = { input: { endAdornment: <Typography color="text.secondary" sx={{ fontSize: 13, pl: 0.5 }}>.yaml</Typography> } };

// its name and the name of its file: the file follows the name while it was named by it and is not typed over
export const ConnectionRenameDialog = observer(function ConnectionRenameDialog({ path, name, file }) {
  const [said, setSaid] = useState(name ?? '');
  const isFollowing = stemOf(file) === fileNameOf(name);
  const [fileSaid, setFileSaid] = useState(null);
  const fileShown = fileSaid ?? (isFollowing ? fileNameOf(said) : stemOf(file));
  const whyList = [!said.trim() && t('Give the connection a name.'), fileNameProblem(fileShown) && t(fileNameProblem(fileShown)),
    said.trim() === (name ?? '') && fileShown === stemOf(file) && t('Nothing is changed yet.')].filter(Boolean);
  const save = async () => {
    const done = await connectionFileUpdate({ path, connection: { name: said.trim() }, ...(fileShown !== stemOf(file) ? { fileName: fileShown } : {}) });
    if (done) store.dialogClose();
  };
  return (
    <FormDialog title={t('Rename {name}', { name })} width="xs" actionLabel="Rename" busyKey="connection-file" onAction={save} onClose={() => store.dialogClose()} isDisabled={whyList.length > 0} actionWhy={whyList}
      lead={t('The name it is listed under, and the name of its file. The tool tells a connection file by what it holds, so either may be anything.')}>
      <TextField label={t('Name')} value={said} onChange={(event) => setSaid(event.target.value)} autoFocus spellCheck={false} onFocus={(event) => event.target.select()} />
      <TextField label={t('File name')} value={fileShown} onChange={(event) => setFileSaid(event.target.value)} spellCheck={false} slotProps={yamlAfter} />
    </FormDialog>
  );
});

// a second connection file of the same: the same database, the same sign-in (what the file keeps of it too)
export const ConnectionCopyDialog = observer(function ConnectionCopyDialog({ path, name }) {
  const [said, setSaid] = useState(t('{name} (2)', { name: name ?? '' }));
  const [fileSaid, setFileSaid] = useState(null);
  const fileShown = fileSaid ?? fileNameOf(said);
  const whyList = [!said.trim() && t('Give the connection a name.'), fileNameProblem(fileShown) && t(fileNameProblem(fileShown))].filter(Boolean);
  const save = async () => {
    const done = await connectionFileCopy({ path, name: said.trim(), fileName: fileShown });
    if (!done) return;
    store.noticeSet('success', t('The connection is saved: {path}', { path: done.path }));
    store.dialogClose();
  };
  return (
    <FormDialog title={t('Copy {name}', { name })} width="xs" actionLabel="Copy" busyKey="connection-file" onAction={save} onClose={() => store.dialogClose()} isDisabled={whyList.length > 0} actionWhy={whyList}
      lead={t('A second connection file beside it: the same database and the same sign-in, with what its file keeps of it, under another name. Edit it afterwards to make it another account.')}>
      <TextField label={t('Name')} value={said} onChange={(event) => setSaid(event.target.value)} autoFocus spellCheck={false} onFocus={(event) => event.target.select()} />
      <TextField label={t('File name')} value={fileShown} onChange={(event) => setFileSaid(event.target.value)} spellCheck={false} slotProps={yamlAfter} />
    </FormDialog>
  );
});

// its file removed (asked first: it cannot be taken back); one chosen from elsewhere stays where it is
export const ConnectionDeleteDialog = observer(function ConnectionDeleteDialog({ path, name, isExtra }) {
  const isPlaced = (store.setup?.connectionList ?? []).some((one) => one.path === path);
  const remove = async () => {
    const done = await connectionFileDelete({ path, isForgotten: Boolean(isExtra) });
    if (done) store.dialogClose();
  };
  return (
    <FormDialog title={t(isExtra ? 'Take {name} off the list?' : 'Delete {name}?', { name })} width="xs" actionLabel={isExtra ? 'Take off the list' : 'Delete'} actionColor="error" busyKey="connection-file" onAction={remove} onClose={() => store.dialogClose()}
      lead={isExtra ? t('It was chosen from elsewhere: it is no longer listed here, and its file stays where it is.') : t('Its file is removed from the folder. This cannot be taken back.')}>
      <Typography sx={{ fontSize: 13, overflowWrap: 'anywhere', userSelect: 'text' }}>{path}</Typography>
      {isPlaced && <Alert severity="warning" sx={{ py: 0 }}>{t('It is under a side now: it is taken out there too.')}</Alert>}
    </FormDialog>
  );
});
