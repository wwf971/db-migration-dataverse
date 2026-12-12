// The dialogs of a pack opened as External (doc/dmt_impl_file.md#in-the-app): what a pack holds and taking it in are
// the panels of file/PackDialog.jsx, as every Import… and Export… are.
//
//   file-discard   what is not saved thrown away (or a file changed on the disk read again)
//   file-close     an External pack closed: what becomes of its changes not saved, asked
//   file-lock      an External pack locked where it lies, for good: asked first
import { useState } from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import LockOutlined from '@mui/icons-material/LockOutlined';
import { FormDialog } from '@wwf971/react-comp-misc/mui';
import { ChoiceCards } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { t } from '../i18n.js';
import { fileClose, fileDiscard, fileLock, fileSave } from './file-act.js';

// Lock…: said first that it is for good, and what is not saved is saved before
function FileLock({ file, onClose }) {
  return (
    <FormDialog title={t('Lock {file}?', { file: file.fileName })} actionLabel={t('Lock it for good')} actionIcon={<LockOutlined />} busyKey="file-lock" onClose={onClose}
      isDisabled={file.isChangedOnDisk || file.isMissing}
      actionWhy={file.isMissing ? t('The file is gone from the disk: save it as another file first') : t('The file changed on the disk since it was read here: read it again first')}
      lead={t('The hash of every file of the pack is written into it: every tool reading it checks them, and says in red when one does not hold. A locked pack is never changed again and never unlocked; only an unlocked copy of it can be made.')}
      onAction={() => fileLock(file)}>
      {file.isUnsaved && <Typography variant="body2">{t('What is not saved is saved into it first.')}</Typography>}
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

export const fileDialogs = { 'file-discard': FileDiscard, 'file-close': FileClose, 'file-lock': FileLock };
