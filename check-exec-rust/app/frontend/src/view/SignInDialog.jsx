// A person's Microsoft account signed in for a connection (doc/dmt_impl_connection.md#signing-in-with-a-microsoft-account):
// a code typed on Microsoft's own page, where the account signs in with whatever it asks. The tool never
// sees the password; what the sign-in leaves is kept in memory until the window closes.
import { useEffect, useRef, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import CircularProgress from '@mui/material/CircularProgress';
import Typography from '@mui/material/Typography';
import { observer } from 'mobx-react-lite';
import { ActionButton, FormDialog } from '@wwf971/react-comp-misc/mui';
import { call, urlOpen } from '../api.js';
import { t } from '../i18n.js';
import { store } from '../store.js';

export const SignInDialog = observer(function SignInDialog({ id, name }) {
  const [started, setStarted] = useState(null);
  const [problem, setProblem] = useState('');
  const isLive = useRef(true);
  useEffect(() => {
    isLive.current = true;
    let timer = null;
    const poll = async (said) => {
      if (!isLive.current) return;
      try {
        const answer = await call('connection/signin/poll', { id, deviceCode: said.deviceCode });
        if (!isLive.current) return;
        if (answer.status === 'done') {
          store.setup = answer.setup;
          store.dialogClose();
          store.noticeSet('success', t('{name} is signed in.', { name }));
          return;
        }
        timer = setTimeout(() => poll(said), Math.max(2, said.interval ?? 5) * 1000);
      } catch (error) {
        if (isLive.current) setProblem(error.message);
      }
    };
    call('connection/signin/start', { id })
      .then((said) => {
        if (!isLive.current) return;
        setStarted(said);
        timer = setTimeout(() => poll(said), Math.max(2, said.interval ?? 5) * 1000);
      })
      .catch((error) => { if (isLive.current) setProblem(error.message); });
    return () => {
      isLive.current = false;
      if (timer) clearTimeout(timer);
    };
  }, [id]);
  return (
    <FormDialog title={t('Sign in: {name}', { name })} onClose={() => store.dialogClose()} width="xs"
      lead={t('Type this code on the sign-in page of Microsoft, and sign in there with the account of the connection.')}>
      <Box sx={{ minHeight: 132, display: 'flex', flexDirection: 'column', gap: 1.5, alignItems: 'center', justifyContent: 'center' }}>
        {problem && <Alert severity="error" sx={{ alignSelf: 'stretch', '& .MuiAlert-message': { overflowWrap: 'anywhere', userSelect: 'text' } }}>{problem}</Alert>}
        {!problem && !started && <CircularProgress size={22} />}
        {!problem && started && (
          <>
            <Typography sx={{ fontSize: 28, fontWeight: 600, letterSpacing: 3, userSelect: 'all' }}>{started.userCode}</Typography>
            <ActionButton variant="contained" onClick={() => urlOpen(started.verificationUri)}>Open the sign-in page</ActionButton>
            <Typography color="text.secondary" sx={{ fontSize: 12.5, display: 'flex', alignItems: 'center', gap: 1 }}>
              <CircularProgress size={12} /> {t('Waiting for the sign-in to finish…')}
            </Typography>
          </>
        )}
      </Box>
    </FormDialog>
  );
});
