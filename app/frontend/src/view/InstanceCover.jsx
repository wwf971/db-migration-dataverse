// One window changes an area of the data folder at a time (doc/dmt_impl_config.md#several-windows-on-one-data-folder):
// every executable of the app (and every window of one) has a backend of its own on the same data
// folder, and the one holding the lease of an area writes there. The areas are the workspaces of the
// tools and the workspace of Migration check input, worked on apart: a window is asked about the area of
// the workspace it shows (the project of its calls), so it asks only once that workspace is known, and
// again when the mode changes it. A window that does not hold the lease of its area is covered, half
// transparent, saying which windows show that area too; a click on the cover takes the lease, everything
// is read again (the other window may have changed it), and the window that had the lease is covered in
// turn. The backend asks for the lease before every write as well (dmt/core/app_instance.py): the cover
// is what a person sees, the refusal what keeps the files whole.
import { useCallback, useEffect, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import LockOutlined from '@mui/icons-material/LockOutlined';
import TouchAppOutlined from '@mui/icons-material/TouchAppOutlined';
import { store } from '../store.js';
import { target } from '../target.js';
import { t } from '../i18n.js';

// how often the backend is asked; and at once when the window is looked at again
const POLL_MS = 2000;

export const InstanceCover = observer(function InstanceCover() {
  const [state, setState] = useState(null);
  const [isTaking, setIsTaking] = useState(false);
  const wasHolder = useRef(true);
  const ask = useCallback(async () => {
    // the area is that of the workspace shown: none asked before it is known
    if (!store.isBackendUp || !store.projectRoot) return;
    const next = await store.call('instance/state', { target: target.id, name: target.name }).catch(() => null);
    if (!next) return;
    // the lease came back from another window (it ended, or it was taken here): what it changed is read
    if (next.isHolder && !wasHolder.current) store.refresh();
    wasHolder.current = next.isHolder;
    setState(next);
  }, []);
  useEffect(() => {
    ask();
    const timer = setInterval(ask, POLL_MS);
    window.addEventListener('focus', ask);
    return () => { clearInterval(timer); window.removeEventListener('focus', ask); };
  }, [ask, store.isBackendUp, store.projectRoot]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!state || state.isHolder || !(state.otherList ?? []).length) return null;
  const take = async () => {
    if (isTaking) return;
    setIsTaking(true);
    try {
      const next = await store.call('instance/take');
      wasHolder.current = true;
      setState(next);
      await store.refresh();
    } finally {
      setIsTaking(false);
    }
  };
  const nameList = [...new Set(state.otherList.map((one) => t(one.name || one.target || 'another window')))];
  return (
    <Box role="button" tabIndex={0} aria-label={t('Work in this window')} onClick={take} onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') take(); }}
      sx={{ position: 'fixed', inset: 0, zIndex: 2000, cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
        bgcolor: 'rgba(245, 245, 245, 0.62)', backdropFilter: 'blur(1.5px)', '@media (prefers-color-scheme: dark)': { bgcolor: 'rgba(10, 10, 10, 0.6)' } }}>
      <Paper elevation={6} sx={{ maxWidth: 440, mx: 2, px: 3, py: 2.5, borderRadius: 3, pointerEvents: 'none' }}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: 'flex-start' }}>
          <LockOutlined sx={{ fontSize: 22, color: 'text.secondary', mt: 0.25 }} />
          <Box>
            <Typography variant="subtitle1" sx={{ fontWeight: 650 }}>{t('Another window works on this data now')}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              {t('The same data folder is open in {name} too. One window changes it at a time, so no change is lost and no file is left half written.', { name: nameList.join(', ') })}
            </Typography>
            <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', mt: 1.5, color: 'primary.main' }}>
              <TouchAppOutlined sx={{ fontSize: 18 }} />
              <Typography variant="body2" sx={{ fontWeight: 600 }}>{t(isTaking ? 'Taking it over…' : 'Click anywhere to work in this window: the other one is covered instead')}</Typography>
            </Stack>
          </Box>
        </Stack>
      </Paper>
    </Box>
  );
});
