// A file dropped on the window (doc/dmt_impl_file.md#in-the-app): while one is dragged over it, a cover
// says what a drop does in the tool shown; dropped, it is opened as External (file-act.js fileDropped),
// what the tool does not take refused with the tool that takes it. Only files are taken: a text or a
// row dragged inside a page is no drop of a file, and nothing covers it.
import { observer } from 'mobx-react-lite';
import { useEffect, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import FileOpenOutlined from '@mui/icons-material/FileOpenOutlined';
import { isApp } from '../api.js';
import { store } from '../store.js';
import { TOOL } from '../tool.js';
import { t } from '../i18n.js';
import { fileDropped } from './file-act.js';

const isFileDrag = (event) => Array.from(event.dataTransfer?.types ?? []).includes('Files');

export const FileDrop = observer(function FileDrop() {
  const [isOver, setOver] = useState(false);
  // dragenter and dragleave come for every element passed over: counted, the cover goes when the last leaves
  const depth = useRef(0);
  useEffect(() => {
    const enter = (event) => {
      if (!isFileDrag(event) || !store.workspace) return;
      depth.current += 1;
      setOver(true);
    };
    const over = (event) => {
      if (!isFileDrag(event) || !store.workspace) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'copy';
    };
    const leave = (event) => {
      if (!isFileDrag(event)) return;
      depth.current = Math.max(0, depth.current - 1);
      if (depth.current === 0) setOver(false);
    };
    const drop = (event) => {
      if (!isFileDrag(event)) return;
      event.preventDefault();
      depth.current = 0;
      setOver(false);
      if (store.workspace) fileDropped(event.dataTransfer.files);
    };
    window.addEventListener('dragenter', enter);
    window.addEventListener('dragover', over);
    window.addEventListener('dragleave', leave);
    window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragenter', enter);
      window.removeEventListener('dragover', over);
      window.removeEventListener('dragleave', leave);
      window.removeEventListener('drop', drop);
    };
  }, []);
  if (!isOver) return null;
  const tool = t(TOOL[store.tool]?.label ?? '');
  return (
    <Box aria-live="polite" sx={{ position: 'fixed', inset: 0, zIndex: (theme) => theme.zIndex.modal + 2, pointerEvents: 'none', display: 'grid', placeItems: 'center', p: 4,
      bgcolor: 'rgba(0, 0, 0, 0.28)' }}>
      <Box sx={{ maxWidth: 520, p: 3, borderRadius: 2, border: 2, borderStyle: 'dashed', borderColor: 'primary.main', bgcolor: 'background.paper', textAlign: 'center', boxShadow: 6 }}>
        <FileOpenOutlined sx={{ fontSize: 34, color: 'primary.main' }} />
        <Typography sx={{ mt: 1, fontSize: 16, fontWeight: 600 }}>
          {isApp() ? t('Drop to open it as External in {tool}', { tool }) : t('Drop to import it into {tool}', { tool })}
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>
          {isApp() ? t('The file stays the truth: what is changed is kept beside it in its temp file until it is saved.')
            : t('A browser gives no path of a file: a copy of what it holds is made in the workspace.')}
        </Typography>
      </Box>
    </Box>
  );
});
