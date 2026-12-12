// The bar over the page of a resource of a pack opened as External (doc/dmt_impl_file.md#in-the-app): which pack
// it is (and how many things it holds), whether what is shown is saved in it, what is done with the file, and
// under it, a locked pack's lock, or the red warning of one changed since it was locked. It stands over every
// page of the resources of the pack and of what they hold (a canvas of a database opened so), as the line of the
// window a document is open in; the page under it is the resource's as ever.
//
//   saved                 Save greyed out (nothing changed), Lock…, Save as…, Discard greyed out, Close
//   changes not saved     Save, Lock… (saves first), Save as…, Discard…, Close… (asks what becomes of them)
//   changed on the disk   someone else wrote the file: Read it again… (what is not saved is lost) or
//                         Save over it; never written over without being asked
//   gone from the disk    Save as… keeps what is open; Close
//   locked                read only: no Save, no Lock; Make an unlocked copy… (Save As, unlocked) keeps what is
//                         changed here, and the resources follow the copy
//   a file before packs   read: Save says why it cannot (Save as… writes it as a pack)
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import LockOpenOutlined from '@mui/icons-material/LockOpenOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import ReplayOutlined from '@mui/icons-material/ReplayOutlined';
import SaveAsOutlined from '@mui/icons-material/SaveAsOutlined';
import SaveOutlined from '@mui/icons-material/SaveOutlined';
import { isApp } from '../api.js';
import { ActionButton, ExternalMark, timeShort, useInterval } from '@wwf971/react-comp-misc/mui';
import { PackLock } from '@wwf971/react-comp-misc/mui/PackLock.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { fileListRead, fileSave, fileSaveAs } from './file-act.js';

// what the file is to what is shown, in a few words, and the tone it is said in
export function fileStateOf(file) {
  if (file.isMissing) return { text: 'Gone from the disk', tone: 'error.main', why: 'The file is no longer where it was opened from: save it as another file to keep what is open.' };
  if (file.isChangedOnDisk) return { text: 'Changed on the disk', tone: 'warning.main', why: 'Someone else wrote the file since it was read here: read it again, or save over it.' };
  if (file.isUnsaved) return { text: 'Changes not saved', tone: 'warning.main', why: 'What is shown is kept in the temp file beside it until it is saved.' };
  if (file.isLocked) return { text: 'Locked: read only', tone: 'text.secondary', why: 'A locked pack is never changed: what is changed here stays here until an unlocked copy of it is made.' };
  if (file.isReadOnly) return { text: 'Read only', tone: 'text.secondary', why: 'What is shown is what the file holds, and nothing of it is changed here: save it as another file to write a copy.' };
  return { text: 'Saved in the file', tone: 'text.secondary', why: 'What is shown is what the file holds.' };
}

export const ExternalBar = observer(function ExternalBar() {
  const file = store.fileOfPath(store.path);
  // a page changes its resource without reading the files again: what the bar says follows it
  useInterval(fileListRead, 2500, Boolean(file));
  if (!file) return null;
  const state = fileStateOf(file);
  const noPath = t('A browser gives no path to write a file into: open the app, or export the resource instead');
  // one line: what the file is at the left (its folder giving way first), what is done with it at the right
  const button = { size: 'small', isCompact: true, variant: 'text', sx: { flex: 'none', whiteSpace: 'nowrap' } };
  const others = (file.resourceList?.length ?? 1) - 1;
  const integrity = file.integrity ?? { isLocked: false };
  return (
    <Box sx={{ flex: 'none', borderBottom: 1, borderColor: 'divider', bgcolor: 'action.hover' }}>
    <Box role="region" aria-label={t('The file of {name}', { name: file.name })}
      sx={{ display: 'flex', alignItems: 'center', gap: 1.5, px: 4.5, py: 0.625, minHeight: 36, boxSizing: 'border-box' }}>
      <Box sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 1 }}>
        <ExternalMark title={t('Opened as External: {file}{state}', { file: file.path, state: '' })} />
        <Typography component="span" title={file.path} sx={{ flex: 'none', maxWidth: '45%', fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{file.fileName}</Typography>
        {others > 0 && (
          <Typography component="span" title={(file.resourceList ?? []).map((one) => `${one.name} (${t(one.kindLabel)})`).join('\n')} sx={{ flex: 'none', fontSize: 12, color: 'text.secondary', whiteSpace: 'nowrap' }}>
            {t('and {count} more', { count: others })}
          </Typography>
        )}
        <Typography component="span" title={file.dir} sx={{ flex: '0 100 auto', fontSize: 12, color: 'text.secondary', minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', direction: 'rtl', textAlign: 'left' }}>
          {/* the end of the folder is what tells it apart: cut at its start (the marks keep the text left to right) */}
          <bdi>{file.dir}</bdi>
        </Typography>
        <Typography component="span" title={t(state.why)} sx={{ flex: 'none', fontSize: 12.5, color: state.tone, fontWeight: 600, whiteSpace: 'nowrap' }}>
          {t(state.text)}{file.timeSaved && !file.isUnsaved && !file.isChangedOnDisk ? ` · ${timeShort(file.timeSaved)}` : ''}
        </Typography>
      </Box>
      <Box sx={{ flex: 'none', display: 'flex', alignItems: 'center', gap: 0.5 }}>
        {isApp() && <ActionButton {...button} icon={<FolderOpenOutlined />} onClick={() => window.dmtApp.pathOpen(file.dir)}>{t('Show the folder')}</ActionButton>}
        {/* a pack that is not locked is locked from here, for good */}
        {!file.isReadOnly && !file.isResourceFile && (
          <ActionButton {...button} icon={<LockOutlined />} disabled={file.isMissing || (file.isChangedOnDisk && !file.isMissing)}
            disabledWhy={file.isMissing ? t('The file is gone from the disk: save it as another file') : t('The file changed on the disk since it was read here: read it again first')}
            onClick={() => store.dialogOpen('file-lock', { file })}>{t('Lock…')}</ActionButton>
        )}
        {/* a pack read only (locked, or of a kind read only: a check report): nothing to save into it, nothing to throw away */}
        {file.isReadOnly && !(file.isChangedOnDisk && !file.isMissing) ? null : file.isChangedOnDisk && !file.isMissing ? (
          <>
            <ActionButton {...button} icon={<ReplayOutlined />} onClick={() => store.dialogOpen('file-discard', { file, isChangedOnDisk: true })}>{t('Read it again…')}</ActionButton>
            {!file.isReadOnly && <ActionButton {...button} variant="outlined" icon={<SaveOutlined />} busyKey="file-save" onClick={() => fileSave(file.key, { isOverwrite: true })}>{t('Save over it')}</ActionButton>}
          </>
        ) : (
          <>
            <ActionButton {...button} icon={<ReplayOutlined />} disabled={!file.isUnsaved || file.isMissing}
              disabledWhy={file.isMissing ? t('The file is gone from the disk: there is nothing to read again') : t('Nothing changed since the file was saved: there is nothing to throw away')}
              onClick={() => store.dialogOpen('file-discard', { file })}>{t('Discard…')}</ActionButton>
            <ActionButton {...button} variant={file.isUnsaved ? 'contained' : 'outlined'} icon={<SaveOutlined />} busyKey="file-save" disabled={!file.isUnsaved || file.isMissing || file.isResourceFile}
              disabledWhy={file.isResourceFile ? t('A file of a version before packs is never written over: save it as a pack (Save as…), and its resource follows the pack')
                : file.isMissing ? t('The file is gone from the disk: save it as another file') : t('Nothing changed since the file was saved')}
              onClick={() => fileSave(file.key)}>{t('Save')}</ActionButton>
          </>
        )}
        {file.isLocked
          ? <ActionButton {...button} icon={<LockOpenOutlined />} busyKey="file-save" disabled={!isApp()} disabledWhy={noPath} onClick={() => fileSaveAs(file)}>{t('Make an unlocked copy…')}</ActionButton>
          : <ActionButton {...button} icon={<SaveAsOutlined />} busyKey="file-save" disabled={!isApp()} disabledWhy={noPath} onClick={() => fileSaveAs(file)}>{t('Save as…')}</ActionButton>}
        <ActionButton {...button} icon={<CloseOutlined />} busyKey="file-close" onClick={() => store.dialogOpen('file-close', { file })}>{t('Close…')}</ActionButton>
      </Box>
    </Box>
    {/* a locked pack: its lock, quietly; changed since it was locked, the red warning, above the page */}
    {integrity.isLocked && <PackLock integrity={integrity} sx={{ mx: 4.5, mb: 0.75 }} />}
    </Box>
  );
});
