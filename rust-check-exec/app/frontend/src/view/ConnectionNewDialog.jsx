// A connection made in the tool, or one of the list changed (doc/chk_impl_exec_tool.md#a-connection-made-here):
// what it reaches and as whom typed, tried before it is written (who it reaches its database as), and saved as a
// connection file: into the connection folder of the config file under a file name of the person's own, or
// anywhere else through the system's dialog. What it signs in with is kept in the file only when said so (in
// clear: said where it is ticked); else it is typed each time. Opened for a side, it is put under that side
// once it is saved; opened for a file of the list (path), it shows what the file says and writes it again.
//
// **It always names its database**: a url typed, or, of a Microsoft account, one of the environments the
// account sees, asked of Microsoft as that account (its password, or a sign-in on Microsoft's page) and chosen
// from the list; when they cannot be asked, the url is typed all the same. **The version of the Web API** its
// database is asked in stands with the rest (a database on premises often answers an earlier one than 9.2):
// when the one said is not answered and another is, the test says so, and a press takes it.
import { useEffect, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import CircularProgress from '@mui/material/CircularProgress';
import FormControlLabel from '@mui/material/FormControlLabel';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { ActionButton, FormDialog, SelectField } from '@wwf971/react-comp-misc/mui';
import { call, isWindow, savePick, urlOpen } from '../api.js';
import { said as saidOf, t } from '../i18n.js';
import { connectionAdd, connectionCreate, connectionDraftTest, connectionFileGet, connectionFileUpdate, connectionSecretSet, draftEnvironmentList, store } from '../store.js';

// how a connection signs in: what it asks beside its url, and the secret typed for it
const AUTH_LIST = [
  { id: 'entra-user', label: 'Microsoft account (Dataverse online)', fieldList: ['user'], secret: 'password' },
  { id: 'oauth-client-credentials', label: 'App registration (client secret)', fieldList: ['tenant', 'clientId'], secret: 'clientSecret' },
  { id: 'ntlm', label: 'Windows account (on-premises, NTLM)', fieldList: ['domain', 'user'], secret: 'password' },
  { id: 'basic', label: 'User and password (basic)', fieldList: ['user'], secret: 'password' },
  { id: 'bearer', label: 'A token', fieldList: [], secret: 'token' },
  { id: 'none', label: 'Nothing (no sign-in)', fieldList: [], secret: null },
];
const FIELD_LABEL = { user: 'User', domain: 'Domain', tenant: 'Tenant ID', clientId: 'Client ID' };
const SECRET_LABEL = { password: 'Password', clientSecret: 'Client secret', token: 'Token' };
// the versions of the Web API offered where one is typed (any other may be typed)
const API_VERSION_LIST = ['9.2', '9.1', '9.0', '8.2'];
const API_VERSION_DEFAULT = '9.2';

// a name as a file takes it
export const fileNameOf = (name) => String(name ?? '').replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_').trim().replace(/^\.+|\.+$/g, '').slice(0, 80);
export const fileNameProblem = (name) => (!name.trim() ? 'The file has a name.' : /[<>:"/\\|?*]/.test(name) ? 'A file name holds none of < > : " / \\ | ? *' : /[. ]$/.test(name.trim()) ? 'A file name does not end with a dot or a space.' : '');

// The Microsoft account of the connection being made signed in on Microsoft's own page: a code to type there.
// The tool never sees the password; what the sign-in leaves is kept in memory, to ask the environments with
const DraftSignIn = observer(function DraftSignIn({ said, onDone, onClose }) {
  const [started, setStarted] = useState(null);
  const [problem, setProblem] = useState('');
  const isLive = useRef(true);
  useEffect(() => {
    isLive.current = true;
    let timer = null;
    const poll = async (code) => {
      if (!isLive.current) return;
      try {
        const answer = await call('connection/draft/signin/poll', { deviceCode: code.deviceCode });
        if (!isLive.current) return;
        if (answer.status === 'done') { onDone(); return; }
        timer = setTimeout(() => poll(code), Math.max(2, code.interval ?? 5) * 1000);
      } catch (error) {
        if (isLive.current) setProblem(saidOf(error.message));
      }
    };
    call('connection/draft/signin/start', { connection: said.connection })
      .then((code) => {
        if (!isLive.current) return;
        setStarted(code);
        timer = setTimeout(() => poll(code), Math.max(2, code.interval ?? 5) * 1000);
      })
      .catch((error) => { if (isLive.current) setProblem(saidOf(error.message)); });
    return () => { isLive.current = false; if (timer) clearTimeout(timer); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Alert severity={problem ? 'error' : 'info'} onClose={onClose} sx={{ py: 0.25, '& .MuiAlert-message': { flex: 1, minWidth: 0, overflowWrap: 'anywhere' } }}>
      {problem || (started ? (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
          <Typography sx={{ fontSize: 13 }}>{t('Type this code on the sign-in page of Microsoft, and sign in there with the account of the connection.')}</Typography>
          <Typography sx={{ fontSize: 20, fontWeight: 600, letterSpacing: 2, userSelect: 'all' }}>{started.userCode}</Typography>
          <ActionButton isCompact variant="contained" onClick={() => urlOpen(started.verificationUri)}>Open the sign-in page</ActionButton>
          <Typography color="text.secondary" sx={{ fontSize: 12.5, display: 'flex', alignItems: 'center', gap: 0.75 }}><CircularProgress size={12} /> {t('Waiting for the sign-in to finish…')}</Typography>
        </Box>
      ) : <CircularProgress size={16} />)}
    </Alert>
  );
});

export const ConnectionNewDialog = observer(function ConnectionNewDialog({ side, path }) {
  const isEdit = Boolean(path);
  const folder = store.config?.state === 'sound' ? store.config.connectionFolder?.path : null;
  const [form, setForm] = useState({ name: '', url: '', apiVersion: API_VERSION_DEFAULT, kind: 'entra-user', user: '', domain: '', tenant: '', clientId: '', secret: '' });
  const [fileName, setFileName] = useState(null);
  const [place, setPlace] = useState(folder ? 'folder' : 'elsewhere');
  const [isSecretKept, setIsSecretKept] = useState(false);
  // what the last test met: { who } | { found, error }: the version of the Web API its database answers instead
  const [tried, setTried] = useState(null);
  // of a file changed: what it was read as ({ file, secretKept }); null while it is read
  const [read, setRead] = useState(isEdit ? null : {});
  // of a Microsoft account: the environments it sees, once asked; whether its sign-in is shown
  const [environmentList, setEnvironmentList] = useState(null);
  const [isSigningIn, setIsSigningIn] = useState(false);
  // in a browser (the page developed) the system has no dialog: where is typed
  const [elsePath, setElsePath] = useState('');
  useEffect(() => {
    if (!isEdit) return;
    connectionFileGet(path).then((got) => {
      if (!got) { store.dialogClose(); return; }
      const auth = got.connection.auth ?? {};
      setForm({ name: got.connection.name ?? '', url: got.connection.url ?? '', apiVersion: String(got.connection.apiVersion ?? API_VERSION_DEFAULT), kind: auth.kind ?? 'none',
        user: auth.user ?? '', domain: auth.domain ?? '', tenant: auth.tenant ?? '', clientId: auth.clientId ?? '', secret: '' });
      setFileName(String(got.file ?? '').replace(/\.ya?ml$/i, ''));
      setIsSecretKept(got.secretKept.length > 0);
      setRead({ file: String(got.file ?? '').replace(/\.ya?ml$/i, ''), secretKept: got.secretKept });
    });
  }, [isEdit, path]);
  const set = (key) => (event) => { setForm((before) => ({ ...before, [key]: event.target.value })); setTried(null); };
  const auth = AUTH_LIST.find((one) => one.id === form.kind) ?? AUTH_LIST[AUTH_LIST.length - 1];
  const isAccount = form.kind === 'entra-user';
  const said = () => ({
    connection: { name: form.name, url: form.url, apiVersion: form.apiVersion.trim() || API_VERSION_DEFAULT, auth: { kind: form.kind, ...Object.fromEntries(auth.fieldList.map((key) => [key, form[key]])) } },
    ...(auth.secret && form.secret ? { secret: { [auth.secret]: form.secret } } : {}),
  });
  // the name of its file: what was typed, else made of the name of the connection as it is typed
  const fileShown = fileName ?? fileNameOf(form.name);
  const versionWhy = /^\d+(\.\d+)?$/.test(form.apiVersion.trim() || API_VERSION_DEFAULT) ? '' : t('The version of the Web API is a number as 9.2.');
  const lackList = [
    !form.name.trim() && t('Give the connection a name.'),
    !/^https?:\/\/.+/.test(form.url.trim()) && t(isAccount ? 'Say its environment: choose one of those of the account, or type its url (https://<org>.crm7.dynamics.com).' : 'Say the url of the database: https://<org>.crm7.dynamics.com, or http://<server>/<org>.'),
    versionWhy,
    ...auth.fieldList.filter((key) => key !== 'domain' && !(isAccount && key === 'user') && !form[key].trim()).map((key) => t('Say its {field}.', { field: t(FIELD_LABEL[key]) })),
  ].filter(Boolean);
  const isFileNamed = isEdit || place === 'folder';
  const saveWhyList = [...lackList, isFileNamed && fileNameProblem(fileShown) && t(fileNameProblem(fileShown)), !isEdit && place === 'elsewhere' && !isWindow && !elsePath.trim() && t('Say where it is written.')].filter(Boolean);
  const test = async (version) => {
    setTried(null);
    const asked = said();
    if (version) asked.connection.apiVersion = version;
    // of a file changed: what its file keeps to sign in with stands for what is not typed here
    const answer = await connectionDraftTest({ ...asked, ...(isEdit ? { path } : {}) });
    if (answer) setTried(answer.who ? { who: answer.who } : { found: answer.apiVersionFound, error: answer.error });
  };
  const versionTake = (version) => { setForm((before) => ({ ...before, apiVersion: version })); test(version); };
  const environmentFind = async () => {
    const answer = await draftEnvironmentList(said());
    if (!answer) return;
    setEnvironmentList(answer.environmentList);
    // the only one there is, is the one
    if (answer.environmentList.length === 1 && !form.url.trim()) setForm((before) => ({ ...before, url: answer.environmentList[0].url }));
  };
  const save = async () => {
    if (isEdit) {
      const done = await connectionFileUpdate({ path, ...said(), ...(fileShown !== read.file ? { fileName: fileShown } : {}), ...(auth.secret ? { isSecretKept } : {}) });
      if (!done) return;
      store.noticeSet('success', t('The connection is saved: {path}', { path: done.path }));
      store.dialogClose();
      return;
    }
    let where = { fileName: fileShown };
    if (place === 'elsewhere') {
      const chosen = isWindow ? await savePick({ title: t('Save the connection file'), defaultPath: `${fileShown || 'connection'}.yaml`, name: t('Connection file'), extensionList: ['yaml'] }) : elsePath.trim();
      if (!chosen) return;
      where = { path: chosen };
    }
    const made = await connectionCreate({ ...said(), isSecretKept, ...where });
    if (!made) return;
    store.noticeSet('success', t('The connection is saved: {path}', { path: made.path }));
    // made for a side: put under it; what was typed and not kept in the file is given to it, so it is not typed twice
    if (side) {
      await connectionAdd(side, { path: made.path });
      const slot = (store.setup?.connectionList ?? []).find((one) => one.side === side && one.path === made.path);
      if (slot && auth.secret && form.secret && !slot.secretGiven.includes(auth.secret)) await connectionSecretSet(slot.id, { [auth.secret]: form.secret });
    }
    store.dialogClose();
  };
  const title = isEdit ? t('Edit the connection') : t(side === 'source' ? 'New connection of the source' : side === 'target' ? 'New connection of the target' : 'New connection');
  const accountWhy = !form.user.trim() || !form.secret ? t('Type its user and its password, or sign in, and the environments of the account are listed.') : '';
  return (
    <FormDialog title={title} width="md" actionLabel={!isEdit && place === 'elsewhere' ? 'Save as…' : 'Save'}
      busyKey={isEdit ? 'connection-file' : 'connection-create'} onAction={save} onClose={() => store.dialogClose()} isDisabled={!read || saveWhyList.length > 0} actionWhy={read ? saveWhyList : [t('Reading its file…')]}
      lead={t('How a database is reached and as whom, through the Dataverse Web API. It is saved as a connection file, as the other tools write one.')}>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 1.5 }}>
        <TextField label={t('Name')} value={form.name} onChange={set('name')} autoFocus={!isEdit} spellCheck={false} />
        <SelectField label={t('Sign-in')} value={form.kind} optionList={AUTH_LIST.map((one) => ({ value: one.id, label: t(one.label) }))} onChange={(kind) => { setForm((before) => ({ ...before, kind, secret: '' })); setTried(null); setEnvironmentList(null); }} />
        {auth.fieldList.map((key) => <TextField key={key} label={t(FIELD_LABEL[key])} value={form[key]} onChange={set(key)} spellCheck={false} autoComplete="off" />)}
        {auth.secret && (
          <TextField type="password" label={t(SECRET_LABEL[auth.secret])} value={form.secret} onChange={set('secret')} autoComplete="off"
            placeholder={isEdit && read?.secretKept?.length ? t('kept in its file (type to change it)') : isEdit ? t('not kept in its file') : undefined} slotProps={isEdit ? { inputLabel: { shrink: true } } : undefined} />
        )}
        <TextField sx={{ gridColumn: '1 / -1' }} label={t(isAccount ? 'Environment (the url of its database)' : 'Url of the database')} value={form.url} onChange={set('url')}
          placeholder={isAccount ? 'https://org.crm7.dynamics.com' : 'https://org.crm7.dynamics.com, http://server/org'} spellCheck={false} autoComplete="off"
          helperText={isAccount ? t('A connection always names one environment: chosen from those of the account below, or typed.') : undefined} />
        {isAccount && (
          <Box sx={{ gridColumn: '1 / -1', display: 'flex', flexDirection: 'column', gap: 1, mt: -0.5 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
              <ActionButton isCompact busyKey="connection-environment" onClick={environmentFind}>Find its environments</ActionButton>
              <ActionButton isCompact variant="text" onClick={() => setIsSigningIn(true)} disabled={isSigningIn} disabledWhy={t('The sign-in is shown below.')}>Sign in…</ActionButton>
              <Typography color="text.secondary" sx={{ fontSize: 12.5, flex: 1, minWidth: 0 }}>
                {environmentList ? t('{count} environments of the account', { count: environmentList.length }) : accountWhy || t('Asked of Microsoft as this account. When they cannot be asked, type the url above.')}
              </Typography>
            </Box>
            {isSigningIn && <DraftSignIn said={said()} onClose={() => setIsSigningIn(false)} onDone={() => { setIsSigningIn(false); environmentFind(); }} />}
            {environmentList && environmentList.length > 0 && (
              <SelectField label={t('Environments of the account')} value={environmentList.some((one) => one.url === form.url.trim().replace(/\/+$/, '')) ? form.url.trim().replace(/\/+$/, '') : ''} emptyLabel={t('choose one')}
                optionList={environmentList.map((one) => ({ value: one.url, label: [one.name, one.url, one.region].filter(Boolean).join(' · ') }))}
                onChange={(url) => { setForm((before) => ({ ...before, url })); setTried(null); }} />
            )}
            {environmentList && environmentList.length === 0 && <Typography color="warning.main" sx={{ fontSize: 12.5 }}>{t('The account sees no environment: type the url of the database above.')}</Typography>}
          </Box>
        )}
        <TextField label={t('Version of the Web API')} value={form.apiVersion} onChange={set('apiVersion')} error={Boolean(versionWhy)} spellCheck={false} autoComplete="off"
          slotProps={{ htmlInput: { list: 'chk-api-version-list' } }}
          helperText={versionWhy || t('9.2 for Dataverse online. On premises, as its server has it: often 9.1, 9.0 or 8.2.')} />
        <datalist id="chk-api-version-list">{API_VERSION_LIST.map((one) => <option key={one} value={one} />)}</datalist>
      </Box>
      {/* tried before it is written: who it reaches its database as; its room kept, so nothing moves */}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, minHeight: 40 }}>
        <ActionButton busyKey="connection-draft-test" disabled={lackList.length > 0} disabledWhy={lackList} onClick={() => test()} sx={{ flex: 'none' }}>Test</ActionButton>
        {tried?.who && (
          <Alert severity="success" sx={{ py: 0, flex: 1, minWidth: 0, '& .MuiAlert-message': { overflowWrap: 'anywhere' } }}>
            {t('It answers: user {user}{version}', { user: tried.who.userId, version: tried.who.version ? ` · Dataverse ${tried.who.version}` : '' })}
          </Alert>
        )}
        {tried?.found && (
          <Alert severity="warning" sx={{ py: 0, flex: 1, minWidth: 0, '& .MuiAlert-message': { overflowWrap: 'anywhere' } }}
            action={<ActionButton isCompact onClick={() => versionTake(tried.found)}>{t('Use {version}', { version: tried.found })}</ActionButton>}>
            {t('Its database does not answer the Web API {said}, but answers {found}.', { said: form.apiVersion.trim() || API_VERSION_DEFAULT, found: tried.found })}
          </Alert>
        )}
        {!tried && <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{t('Asks the database who the connection is. Nothing is written.')}</Typography>}
      </Box>
      <Box sx={{ borderTop: 1, borderColor: 'divider', pt: 1.5, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
        {!isEdit && (
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t('Where it is saved')}</Typography>
            <ToggleButtonGroup exclusive size="small" value={place} onChange={(event, next) => next && setPlace(next)} aria-label={t('Where it is saved')}>
              <ToggleButton value="folder" disabled={!folder}>{t('The connection folder')}</ToggleButton>
              <ToggleButton value="elsewhere">{t('Elsewhere…')}</ToggleButton>
            </ToggleButtonGroup>
            {!folder && <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{t('No config file names a connection folder: the system asks where.')}</Typography>}
          </Box>
        )}
        {(isEdit || (place === 'folder' && folder)) && (
          <TextField label={t('File name')} value={fileShown} onChange={(event) => setFileName(event.target.value)} spellCheck={false}
            helperText={isEdit ? t('Its file, where it lies; .yaml is added. Another name renames the file.') : t('In {folder}; .yaml is added. Any name: the tool reads what the file says, not its name.', { folder })}
            slotProps={{ input: { endAdornment: <Typography color="text.secondary" sx={{ fontSize: 13, pl: 0.5 }}>.yaml</Typography> } }} />
        )}
        {!isEdit && place === 'elsewhere' && !isWindow && <TextField label={t('File')} value={elsePath} onChange={(event) => setElsePath(event.target.value)} spellCheck={false} />}
        {auth.secret && (
          <FormControlLabel sx={{ alignItems: 'flex-start', m: 0, gap: 0.5 }}
            control={<Checkbox size="small" checked={isSecretKept} onChange={(event) => setIsSecretKept(event.target.checked)} sx={{ p: 0.5 }} />}
            label={(
              <Box>
                <Typography sx={{ fontSize: 13 }}>{t('Keep what it signs in with in the file')}</Typography>
                <Typography color={isSecretKept ? 'warning.main' : 'text.secondary'} sx={{ fontSize: 12 }}>
                  {isSecretKept ? t('Written in clear: whoever reads the file reads it. Nobody types it again.') : t('Not written: it is typed each time the tool is opened.')}
                </Typography>
              </Box>
            )} />
        )}
      </Box>
    </FormDialog>
  );
});
