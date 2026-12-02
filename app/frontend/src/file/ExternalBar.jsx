// The bar over the page of a resource opened as External (doc/dmt_impl_file.md#in-the-app): which file
// it is, whether what is shown is saved in it, and what is done with the file. It stands over every page
// of the resource and of what it holds (a canvas of a database opened so), as the line of the window a
// document is open in; the page under it is the resource's as ever.
//
//   saved                 Save greyed out (nothing changed), Save as…, Discard greyed out, Close
//   changes not saved     Save, Save as…, Discard…, Close… (asks what becomes of them)
//   changed on the disk   someone else wrote the file: Read it again… (what is not saved is lost) or
//                         Save over it; never written over without being asked
//   gone from the disk    Save as… keeps what is open; Close
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import ReplayOutlined from '@mui/icons-material/ReplayOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import SaveOutlined from '@mui/icons-material/SaveOutlined';
import { isApp } from '../api.js';
import { ActionButton, ExternalMark, timeShort, useInterval } from '@wwf971/react-comp-misc/mui';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { fileListRead, fileSave } from './file-act.js';

// what the file is to what is shown, in a few words, and the tone it is said in
export function fileStateOf(file) {
  if (file.isMissing) return { text: 'Gone from the disk', tone: 'error.main', why: 'The file is no longer where it was opened from: save it as another file to keep what is open.' };
  if (file.isChangedOnDisk) return { text: 'Changed on the disk', tone: 'warning.main', why: 'Someone else wrote the file since it was read here: read it again, or save over it.' };
  if (file.isUnsaved) return { text: 'Changes not saved', tone: 'warning.main', why: 'What is shown is kept in the temp file beside it until it is saved.' };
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
  return (
    <Box role="region" aria-label={t('The file of {name}', { name: file.name })}
      sx={{ flex: 'none', display: 'flex', alignItems: 'center', gap: 1.5, px: 4.5, py: 0.625, minHeight: 36, boxSizing: 'border-box', borderBottom: 1, borderColor: 'divider', bgcolor: 'action.hover' }}>
      <Box sx={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 1 }}>
        <ExternalMark title={t('Opened as External: {file}{state}', { file: file.path, state: '' })} />
        <Typography component="span" title={file.path} sx={{ flex: 'none', maxWidth: '45%', fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{file.fileName}</Typography>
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
        {/* a file of a kind read only (a check report): nothing to save into it, nothing to throw away */}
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
            <ActionButton {...button} variant={file.isUnsaved ? 'contained' : 'outlined'} icon={<SaveOutlined />} busyKey="file-save" disabled={!file.isUnsaved || file.isMissing}
              disabledWhy={file.isMissing ? t('The file is gone from the disk: save it as another file') : t('Nothing changed since the file was saved')}
              onClick={() => fileSave(file.key)}>{t('Save')}</ActionButton>
          </>
        )}
        <ActionButton {...button} icon={<SaveAltOutlined />} disabled={!isApp()} disabledWhy={noPath} onClick={() => store.dialogOpen('file-export', { file, mode: 'save-as' })}>{t('Save as…')}</ActionButton>
        <ActionButton {...button} icon={<CloseOutlined />} busyKey="file-close" onClick={() => store.dialogOpen('file-close', { file })}>{t('Close…')}</ActionButton>
      </Box>
    </Box>
  );
});
