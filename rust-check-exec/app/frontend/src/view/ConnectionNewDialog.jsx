// A connection made in the tool (doc/chk_impl_exec_tool.md#a-connection-made-here): what it reaches and as
// whom typed, tried before it is written (who it reaches its database as), and saved as a connection file:
// into the connection folder of the config file under a file name of the person's own, or anywhere else
// through the system's dialog. What it signs in with is kept in the file only when said so (in clear: said
// where it is ticked); else it is typed each time. Opened from the column of a side, it is chosen for that
// side once it is saved.
import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import { ActionButton, FormDialog, SelectField } from '@wwf971/react-comp-misc/mui';
import { isWindow, savePick } from '../api.js';
import { t } from '../i18n.js';
import { connectionAdd, connectionCreate, connectionDraftTest, connectionSecretSet, store } from '../store.js';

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

// a name as a file takes it
const fileNameOf = (name) => String(name ?? '').replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_').trim().replace(/^\.+|\.+$/g, '').slice(0, 80);
const fileNameProblem = (name) => (!name.trim() ? 'The file has a name.' : /[<>:"/\\|?*]/.test(name) ? 'A file name holds none of < > : " / \\ | ? *' : /[. ]$/.test(name.trim()) ? 'A file name does not end with a dot or a space.' : '');

export const ConnectionNewDialog = observer(function ConnectionNewDialog({ side }) {
  const folder = store.config?.state === 'sound' ? store.config.connectionFolder?.path : null;
  const [form, setForm] = useState({ name: '', url: '', kind: 'entra-user', user: '', domain: '', tenant: '', clientId: '', secret: '' });
  const [fileName, setFileName] = useState(null);
  const [place, setPlace] = useState(folder ? 'folder' : 'elsewhere');
  const [isSecretKept, setIsSecretKept] = useState(false);
  const [tried, setTried] = useState(null);
  // in a browser (the page developed) the system has no dialog: where is typed
  const [elsePath, setElsePath] = useState('');
  const set = (key) => (event) => { setForm((before) => ({ ...before, [key]: event.target.value })); setTried(null); };
  const auth = AUTH_LIST.find((one) => one.id === form.kind);
  const said = () => ({
    connection: { name: form.name, url: form.url, auth: { kind: form.kind, ...Object.fromEntries(auth.fieldList.map((key) => [key, form[key]])) } },
    ...(auth.secret && form.secret ? { secret: { [auth.secret]: form.secret } } : {}),
  });
  // the name of its file: what was typed, else made of the name of the connection as it is typed
  const fileShown = fileName ?? fileNameOf(form.name);
  const lackList = [
    !form.name.trim() && t('Give the connection a name.'),
    !/^https?:\/\/.+/.test(form.url.trim()) && t('Say the url of the database: https://<org>.crm7.dynamics.com, or http://<server>/<org>.'),
    ...auth.fieldList.filter((key) => key !== 'domain' && !(form.kind === 'entra-user' && key === 'user') && !form[key].trim()).map((key) => t('Say its {field}.', { field: t(FIELD_LABEL[key]) })),
  ].filter(Boolean);
  const saveWhyList = [...lackList, place === 'folder' && fileNameProblem(fileShown) && t(fileNameProblem(fileShown)), place === 'elsewhere' && !isWindow && !elsePath.trim() && t('Say where it is written.')].filter(Boolean);
  const test = async () => {
    setTried(null);
    const answer = await connectionDraftTest(said());
    if (answer) setTried(answer.who);
  };
  const save = async () => {
    let where = { fileName: fileShown };
    if (place === 'elsewhere') {
      const path = isWindow ? await savePick({ title: t('Save the connection file'), defaultPath: `${fileShown || 'connection'}.yaml`, name: t('Connection file'), extensionList: ['yaml'] }) : elsePath.trim();
      if (!path) return;
      where = { path };
    }
    const made = await connectionCreate({ ...said(), isSecretKept, ...where });
    if (!made) return;
    store.noticeSet('success', t('The connection is saved: {path}', { path: made.path }));
    // made for a side: chosen for it; what was typed and not kept in the file is given to it, so it is not typed twice
    if (side) {
      await connectionAdd(side, { path: made.path });
      const slot = (store.setup?.connectionList ?? []).find((one) => one.side === side && one.path === made.path);
      if (slot && auth.secret && form.secret && !slot.secretGiven.includes(auth.secret)) await connectionSecretSet(slot.id, { [auth.secret]: form.secret });
    }
    store.dialogClose();
  };
  return (
    <FormDialog title={t(side === 'source' ? 'New connection of the source' : side === 'target' ? 'New connection of the target' : 'New connection')} width="md" actionLabel={place === 'elsewhere' ? 'Save as…' : 'Save'}
      busyKey="connection-create" onAction={save} onClose={() => store.dialogClose()} isDisabled={saveWhyList.length > 0} actionWhy={saveWhyList}
      lead={t('How a database is reached and as whom, through the Dataverse Web API. It is saved as a connection file, as the other tools write one.')}>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 1.5 }}>
        <TextField label={t('Name')} value={form.name} onChange={set('name')} autoFocus spellCheck={false} />
        <TextField label={t('Url of the database')} value={form.url} onChange={set('url')} placeholder="https://org.crm7.dynamics.com" spellCheck={false} autoComplete="off" />
        <SelectField label={t('Sign-in')} value={form.kind} optionList={AUTH_LIST.map((one) => ({ value: one.id, label: t(one.label) }))} onChange={(kind) => { setForm((before) => ({ ...before, kind, secret: '' })); setTried(null); }} />
        {auth.fieldList.map((key) => <TextField key={key} label={t(FIELD_LABEL[key])} value={form[key]} onChange={set(key)} spellCheck={false} autoComplete="off" />)}
        {auth.secret && <TextField type="password" label={t(SECRET_LABEL[auth.secret])} value={form.secret} onChange={set('secret')} autoComplete="off" />}
      </Box>
      {/* tried before it is written: who it reaches its database as; its room kept, so nothing moves */}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, minHeight: 40 }}>
        <ActionButton busyKey="connection-draft-test" disabled={lackList.length > 0} disabledWhy={lackList} onClick={test} sx={{ flex: 'none' }}>Test</ActionButton>
        {tried && (
          <Alert severity="success" sx={{ py: 0, flex: 1, minWidth: 0, '& .MuiAlert-message': { overflowWrap: 'anywhere' } }}>
            {t('It answers: user {user}{version}', { user: tried.userId, version: tried.version ? ` · Dataverse ${tried.version}` : '' })}
          </Alert>
        )}
        {!tried && <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{t('Asks the database who the connection is. Nothing is written.')}</Typography>}
      </Box>
      <Box sx={{ borderTop: 1, borderColor: 'divider', pt: 1.5, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
          <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t('Where it is saved')}</Typography>
          <ToggleButtonGroup exclusive size="small" value={place} onChange={(event, next) => next && setPlace(next)} aria-label={t('Where it is saved')}>
            <ToggleButton value="folder" disabled={!folder}>{t('The connection folder')}</ToggleButton>
            <ToggleButton value="elsewhere">{t('Elsewhere…')}</ToggleButton>
          </ToggleButtonGroup>
          {!folder && <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{t('No config file names a connection folder: the system asks where.')}</Typography>}
        </Box>
        {place === 'folder' && folder && (
          <TextField label={t('File name')} value={fileShown} onChange={(event) => setFileName(event.target.value)} spellCheck={false}
            helperText={t('In {folder}; .yaml is added. Any name: the tool reads what the file says, not its name.', { folder })}
            slotProps={{ input: { endAdornment: <Typography color="text.secondary" sx={{ fontSize: 13, pl: 0.5 }}>.yaml</Typography> } }} />
        )}
        {place === 'elsewhere' && !isWindow && <TextField label={t('File')} value={elsePath} onChange={(event) => setElsePath(event.target.value)} spellCheck={false} />}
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
