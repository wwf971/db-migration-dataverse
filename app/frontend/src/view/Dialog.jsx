// The forms of the app (doc/dmt_impl_ui.md#the-forms): every one is a dialog over the page, opened
// by store.dialogOpen(name, param) from a button or from a dashed node of a diagram. A page shows
// what there is and how it hangs together; what is typed is typed here.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemText from '@mui/material/ListItemText';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import ChevronRight from '@mui/icons-material/ChevronRight';
import OpenInNewOutlined from '@mui/icons-material/OpenInNewOutlined';
import { apiCall } from '../api.js';
import { ActionButton, DataTable, DetailDialog, FormDialog, KeyValue, SelectField, StatusChip, TwoLine, sizeText, timeShort } from '@wwf971/react-comp-misc/mui';
import { CheckList, FolderField, NameField, nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { sql2FetchXmlDialogs } from './Sql2FetchXmlDialog.jsx';
import { MessageClear } from './Message.jsx';
import { UiStateDetail } from './UiStateDialog.jsx';
import { environmentRead } from '../environment.js';
import { KIND } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { pluginPanelDialogs } from '../plugins/plugin-host.jsx';
import { act } from './dialog-act.js';
import { AppConfigDialog } from './AppConfigDialog.jsx';
import { diagramDialogs } from './Diagram.jsx';
import { migExecDialogs } from './MigExec.jsx';
import { migPlanDialogs } from './MigPlan.jsx';
import { migReportDialogs } from './MigReport.jsx';
import { checkDialogs } from './Check.jsx';
import { checkInputDialogs } from './CheckInput.jsx';
import { scopeDialogs } from '../scope/ScopeDialog.jsx';
import { kindDialogs } from '../kind/KindParts.jsx';
import { fileDialogs } from '../file/FileDialog.jsx';
import { packDialogs } from '../file/PackDialog.jsx';
import { TutorialDialog } from './Tutorial.jsx';

// does it, reads everything again, closes, and goes to what was made (dialog-act.js)

// ---------- the workspace (the folder the app works in: its data folders, secrets, run data; reached
// from the section Data folders of the settings, doc/dmt_impl_ui.md#the-settings)

// Another workspace: one the app knows (in the data folder, or worked in before), or any folder (one
// that is no workspace yet becomes one). Every tool works in the workspace chosen
const WorkspaceOpen = observer(function WorkspaceOpen({ onClose }) {
  const [dir, setDir] = useState('');
  const [home, setHome] = useState(null);
  useEffect(() => { apiCall('home/get').then(setHome).catch(() => setHome({ projectList: [] })); }, []);
  const current = store.workspace?.root;
  const open = (folder) => store.run('workspace-open', async () => { await store.workspaceOpen(folder); store.dialogClose(); });
  return (
    <FormDialog title={t('Use another workspace')} width="md" onClose={onClose}
      lead={t('A workspace is the folder the app works in, now {folder}: it holds the data folders (your data, and the example data while there is one) and what is never a resource. Every tool works in the one chosen.', { folder: current })}
      actionLabel={t('Open')} busyKey="workspace-open" isDisabled={!dir} onAction={() => open(dir)}>
      <Box>
        <Typography variant="subtitle2" sx={{ mb: 0.5 }}>{t('Workspaces the app knows')}</Typography>
        {!home ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography> : (
          <List dense disablePadding sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, maxHeight: 260, overflowY: 'auto' }}>
            {home.projectList.map((one) => (
              <ListItemButton key={one.root} disabled={one.root === current} onClick={() => open(one.root)}>
                <ListItemText primary={one.name || one.root} secondary={`${one.root}${one.root === current ? ` · ${t('worked in now')}` : ''}`}
                  slotProps={{ secondary: { sx: { fontSize: 11.5, overflowWrap: 'anywhere' } } }} />
                <ChevronRight sx={{ fontSize: 18, color: 'text.secondary' }} />
              </ListItemButton>
            ))}
          </List>
        )}
      </Box>
      <FolderField label={t('Another folder')} value={dir} onChange={setDir} />
    </FormDialog>
  );
});

// ---------- names


// ---------- connections

const authInfoOf = (kind) => store.methodInfo?.authList?.find((one) => one.id === (kind || 'none')) || { fieldList: [], secretList: [] };
const authIsFilled = (form) => {
  if (form.method !== 'webapi') return Boolean(form.url);
  const info = authInfoOf(form.auth.kind);
  if (info.isSignin && environmentRead(form.url).kind === 'unknown') return false;
  return (!info.url?.isRequired || Boolean(form.url)) && (info.fieldList || []).every((field) => !field.isRequired || form.auth[field.id]);
};

// the environment of a Microsoft account, in whatever form a person has it: its id, the address of
// a portal holding the id, the url of its database, or nothing. Under the field the form says what
// it took the text for, with the id it found set apart
function EnvironmentField({ value, onChange }) {
  const read = environmentRead(value);
  const tone = read.kind === 'unknown' ? 'warning.main' : read.kind === 'empty' ? 'text.secondary' : 'success.main';
  return (
    <Box>
      <TextField label={t('Environment')} value={value} error={read.kind === 'unknown'} placeholder={t('its id, the address of its page in a portal, or the url of its database')} slotProps={{ inputLabel: { shrink: true } }} onChange={(e) => onChange(e.target.value)} />
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5, mt: 0.75, px: 0.25 }}>
        <Box sx={{ width: 7, height: 7, borderRadius: '50%', bgcolor: tone, flex: 'none' }} />
        <Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>{t(read.label)}</Typography>
        {read.id && <Typography component="span" sx={{ fontSize: 12.5, fontWeight: 600, px: 0.75, py: 0.125, borderRadius: 1, color: 'success.main', bgcolor: 'color-mix(in srgb, currentColor 12%, transparent)', fontVariantNumeric: 'tabular-nums', wordBreak: 'break-all' }}>{read.id}</Typography>}
      </Stack>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ px: 0.25, mt: 0.25 }}>{read.kind === 'url' ? t('Kept as {url}.', { url: read.value }) : t(read.note)}</Typography>
    </Box>
  );
}

// what a connection is asked, by its method and its authentication: only what means something for
// that kind (connection/method/list says which). What is seldom needed stands behind "More options".
// secret: the secrets typed with it, when the form takes them (a new connection)
function ConnectionFields({ form, setForm, secret, setSecret, isMethodFixed = false }) {
  const [isMore, setIsMore] = useState(false);
  const methodList = store.methodInfo?.methodList || [];
  const authList = store.methodInfo?.authList || [];
  const info = authInfoOf(form.auth.kind);
  const authSet = (key, value) => setForm({ ...form, auth: { ...form.auth, [key]: value } });
  const field = (one) => (
    <TextField key={one.id} label={t(one.label)} required={Boolean(one.isRequired)} value={form.auth[one.id] || ''} helperText={t(one.hint)} onChange={(e) => authSet(one.id, e.target.value)} />
  );
  if (form.method !== 'webapi') {
    return (
      <>
        {!isMethodFixed && <SelectField label={t('Method')} value={form.method} onChange={(method) => setForm({ ...form, method })} optionList={methodList.map((one) => ({ value: one.id, label: t(one.label) }))} />}
        <TextField label={t('Folder')} required value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} helperText={t(methodList.find((one) => one.id === form.method)?.url)} />
      </>
    );
  }
  return (
    <>
      {!isMethodFixed && <SelectField label={t('Method')} value={form.method} onChange={(method) => setForm({ ...form, method })} optionList={methodList.map((one) => ({ value: one.id, label: t(one.label) }))} />}
      <SelectField label={t('Authentication')} value={form.auth.kind || 'none'} onChange={(kind) => setForm({ ...form, auth: { kind } })} optionList={authList.map((one) => ({ value: one.id, label: t(one.label) }))} />
      {(info.fieldList || []).map(field)}
      {setSecret && (info.secretList || []).map((one) => (
        <TextField key={one.id} label={t(one.label)} type="password" autoComplete="new-password" value={secret[one.id] || ''} helperText={t(one.hint)} onChange={(e) => setSecret({ ...secret, [one.id]: e.target.value })} />
      ))}
      {info.isSignin
        ? <EnvironmentField value={form.url || ''} onChange={(url) => setForm({ ...form, url })} />
        : <TextField label={t(info.url?.label || 'Url')} required={Boolean(info.url?.isRequired)} value={form.url || ''} helperText={t(info.url?.hint)} onChange={(e) => setForm({ ...form, url: e.target.value })} />}
      {/* the version of the Web API its database is asked in: with the rest, as a database on premises often answers an earlier one */}
      <TextField label={t('Api version')} value={form.apiVersion || ''} placeholder="9.2" slotProps={{ inputLabel: { shrink: true }, htmlInput: { list: 'dmt-api-version-list' } }}
        helperText={t('9.2 for Dataverse online. On premises, as its server has it: often 9.1, 9.0 or 8.2. A test that fails says which one the database answers.')}
        onChange={(e) => setForm({ ...form, apiVersion: e.target.value })} />
      <datalist id="dmt-api-version-list">{['9.2', '9.1', '9.0', '8.2'].map((one) => <option key={one} value={one} />)}</datalist>
      {(info.advancedList || []).length > 0 && (
        <Box>
          <Button variant="text" size="small" onClick={() => setIsMore(!isMore)} startIcon={<ChevronRight sx={{ transform: isMore ? 'rotate(90deg)' : 'none' }} />} sx={{ color: 'text.secondary', ml: -0.75 }}>{t('More options')}</Button>
        </Box>
      )}
      {isMore && (info.advancedList || []).map(field)}
    </>
  );
}

// a Microsoft account, connected: with user and password at once; else on Microsoft's own page. The
// environment is the one named, the only one the account sees, or one chosen from those it sees
async function connectionConnect(id, { isByPassword }) {
  if (!isByPassword) {
    store.dialogOpen('connection-signin', { id });
    return;
  }
  try {
    const settled = await store.call('connection/environment/list', { id });
    await store.refresh();
    if (settled.connection.url) store.noticeSet('success', t('Connected: {url}', { url: settled.connection.url }));
    else store.dialogOpen('connection-environment', { id, environmentList: settled.environmentList });
  } catch (error) {
    store.errorNote(error);
  }
}

function ConnectionCreate({ onClose }) {
  const [form, setForm] = useState({ name: '', method: 'webapi', url: '', auth: { kind: 'entra-user' } });
  const [secret, setSecret] = useState({});
  const placeholder = nameDefault('Connection', store.connectionList);
  const info = authInfoOf(form.auth.kind);
  return (
    <FormDialog title={t('New connection')} lead={t('How a database is reached and as whom. A secret typed here goes to the secret file of the connection, never into the connection itself.')} actionLabel={info.isSignin ? (secret.password ? t('Add and connect') : t('Add and sign in')) : t('Add')}
      busyKey="conn-create" isDisabled={!authIsFilled(form)} onClose={onClose}
      onAction={() => store.run('conn-create', async () => {
        const secretGiven = Object.fromEntries(Object.entries(secret).filter(([key, value]) => value && (info.secretList || []).some((one) => one.id === key)));
        const made = await store.call('connection/create', { ...form, url: info.isSignin ? environmentRead(form.url).value : form.url, name: form.name.trim() || placeholder, apiVersion: form.apiVersion || '9.2', secret: secretGiven });
        await store.refresh();
        store.dialogClose();
        store.go(`/connection/${made.id}`);
        if (form.method === 'webapi' && info.isSignin) await connectionConnect(made.id, { isByPassword: Boolean(secretGiven.password && form.auth.user) });
      })}>
      <NameField value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={placeholder} />
      <ConnectionFields form={form} setForm={setForm} secret={secret} setSecret={setSecret} />
    </FormDialog>
  );
}

// signing in with a Microsoft account: a code to type on Microsoft's own page, which opens in a
// small window; the dialog waits until the person is through
function ConnectionSignin({ id, onClose }) {
  const [start, setStart] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => { store.call('connection/signin/start', { id }).then(setStart).catch((e) => setError(e.message)); }, [id]);
  useEffect(() => {
    if (!start) return undefined;
    let isOver = false;
    const timer = setInterval(async () => {
      try {
        const answer = await store.call('connection/signin/poll', { id, deviceCode: start.deviceCode });
        if (isOver || answer.status !== 'done') return;
        isOver = true;
        clearInterval(timer);
        await store.refresh();
        if (answer.connection.url) {
          store.dialogClose();
          store.noticeSet('success', t('Signed in. The database is {url}.', { url: answer.connection.url }));
        } else store.dialogOpen('connection-environment', { id, environmentList: answer.environmentList });
      } catch (e) {
        isOver = true;
        clearInterval(timer);
        setError(e.message);
      }
    }, Math.max(2, start.interval) * 1000);
    return () => { isOver = true; clearInterval(timer); };
  }, [start, id]);
  return (
    <FormDialog title={t('Sign in with a Microsoft account')} lead={t('The user and password are typed on Microsoft\'s own page, never here. The tool keeps what the sign-in leaves (a refresh token) among the secrets of the connection.')} onClose={onClose}>
      {error && <Typography variant="body2" color="error" sx={{ whiteSpace: 'pre-wrap' }}>{error}</Typography>}
      {!start && !error && <Typography variant="body2" color="text.secondary">{t('Asking Microsoft for a code…')}</Typography>}
      {start && !error && (
        <>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
            <Typography sx={{ fontSize: 26, fontWeight: 600, letterSpacing: '0.12em', px: 2, py: 0.5, border: 1, borderColor: 'divider', borderRadius: 1.5, userSelect: 'all' }}>{start.userCode}</Typography>
            <Button onClick={() => navigator.clipboard?.writeText(start.userCode)}>{t('Copy')}</Button>
            <Button variant="contained" startIcon={<OpenInNewOutlined />} onClick={() => { navigator.clipboard?.writeText(start.userCode); window.open(start.verificationUri, '_blank', 'width=520,height=720'); }}>{t('Open the sign-in page')}</Button>
          </Stack>
          <Typography variant="body2" color="text.secondary">{t('Type this code on the page, then sign in with your user and password. This dialog goes on by itself once you are through (the code is good for {minutes} minutes).', { minutes: Math.round(start.expiresIn / 60) })}</Typography>
        </>
      )}
    </FormDialog>
  );
}

// the environments the account of a connection sees: one is chosen, and is where the connection goes
function ConnectionEnvironment({ id, environmentList: listGiven, onClose }) {
  const [list, setList] = useState(listGiven || null);
  const [error, setError] = useState('');
  const current = store.connectionList.find((one) => one.id === id)?.url;
  useEffect(() => {
    if (listGiven) return;
    store.call('connection/environment/list', { id }).then((data) => { setList(data.environmentList); store.refresh(); }).catch((e) => setError(e.message));
  }, [id, listGiven]);
  return (
    <FormDialog title={t('Which environment')} lead={t('The environments this account sees. The connection reaches the database of the one chosen.')} onClose={onClose}>
      {error && <Typography variant="body2" color="error" sx={{ whiteSpace: 'pre-wrap' }}>{error}</Typography>}
      {!list && !error && <Typography variant="body2" color="text.secondary">{t('Asking what the account sees…')}</Typography>}
      {list?.length === 0 && <Typography variant="body2" color="text.secondary">{t('The account sees no environment with a database.')}</Typography>}
      {list?.length > 0 && (
        <List dense disablePadding sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, maxHeight: 380, overflowY: 'auto', p: 0.5 }}>
          {list.map((one) => (
            <ListItemButton key={one.id || one.url} selected={one.url === current} onClick={() => act('conn-environment', () => store.call('connection/update', { id, patch: { url: one.url } }), { success: t('The connection goes to {name}.', { name: one.name }) })}>
              <ListItemText primary={one.name} secondary={`${one.url.replace(/^https:\/\//, '')}${one.region ? ` · ${one.region}` : ''}`} slotProps={{ primary: { sx: { fontSize: 13.5, fontWeight: 500 } }, secondary: { sx: { fontSize: 12 } } }} />
            </ListItemButton>
          ))}
        </List>
      )}
    </FormDialog>
  );
}

function useConnection(id) {
  const [detail, setDetail] = useState(null);
  useEffect(() => { store.call('connection/get', { id }).then(setDetail).catch((error) => { store.errorNote(error); store.dialogClose(); }); }, [id]);
  return detail;
}

function ConnectionEdit({ id, onClose }) {
  const detail = useConnection(id);
  const [draft, setDraft] = useState(null);
  useEffect(() => { if (detail) setDraft({ name: detail.name, method: detail.method, url: detail.url, apiVersion: detail.apiVersion, auth: detail.auth }); }, [detail]);
  if (!draft) return null;
  return (
    <FormDialog title={t('Where and as whom: {name}', { name: detail.name })} actionLabel={t('Save')} busyKey="conn-save" isDisabled={!draft.name || !authIsFilled(draft)} onClose={onClose}
      onAction={() => act('conn-save', () => {
        const authPatch = { ...draft.auth };
        for (const key of Object.keys(detail.auth)) if (!(key in authPatch) || authPatch[key] === '') authPatch[key] = null;
        const { method, ...patch } = draft;
        if (authInfoOf(draft.auth.kind).isSignin) patch.url = environmentRead(draft.url).value;
        return store.call('connection/update', { id, patch: { ...patch, auth: authPatch } });
      }, { success: 'Saved.' }).then(() => {
        // an environment named anew by its id: its database is found at once, where the account can be asked
        if (authInfoOf(draft.auth.kind).isSignin && ['id', 'portal'].includes(environmentRead(draft.url).kind) && draft.url !== detail.url) connectionConnect(id, { isByPassword: true });
      })}>
      <TextField label={t('Name')} value={draft.name || ''} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
      <ConnectionFields form={draft} setForm={setDraft} isMethodFixed />
    </FormDialog>
  );
}

function ConnectionSecret({ id, onClose }) {
  const detail = useConnection(id);
  const [secret, setSecret] = useState({});
  if (!detail) return null;
  const secretList = authInfoOf(detail.auth.kind).secretList || [];
  return (
    <FormDialog title={t('Secrets: {name}', { name: detail.name })} lead={t('Written to the secret file of the connection (mode 600, out of git). Never shown again; a field left empty changes nothing.')} actionLabel={t('Store')} busyKey="secret" isDisabled={Object.values(secret).every((value) => !value)} onClose={onClose}
      onAction={() => act('secret', () => store.call('connection/secret/set', { id, secret }), { success: 'Stored.' })}>
      {secretList.length === 0 && <Typography variant="body2" color="text.secondary">{t('Its authentication needs no secret.')}</Typography>}
      {secretList.map((one) => (
        <Stack key={one.id} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
          <TextField label={one.label} type="password" autoComplete="new-password" value={secret[one.id] || ''} onChange={(e) => setSecret({ ...secret, [one.id]: e.target.value })} placeholder={detail.secretState[one.id] ? `(${detail.secretState[one.id]})` : 'not stored'} slotProps={{ inputLabel: { shrink: true } }} />
          <StatusChip color={detail.secretState[one.id] ? 'success' : 'default'} label={detail.secretState[one.id] || 'not stored'} />
        </Stack>
      ))}
    </FormDialog>
  );
}

function ConnectionOption({ id, onClose }) {
  const detail = useConnection(id);
  const [option, setOption] = useState(null);
  useEffect(() => { if (detail) setOption(detail.option || {}); }, [detail]);
  if (!option) return null;
  const optionDefault = store.methodInfo?.optionDefault || option;
  return (
    <FormDialog title={t('Options: {name}', { name: detail.name })} lead={t('Requests in flight at once, rows per read, retries of what fails for a reason that passes (429, 5xx, the network), writes grouped into $batch requests, custom plugins bypassed.')}
      actionLabel={t('Save')} busyKey="option-save" onClose={onClose} onAction={() => act('option-save', () => store.call('connection/update', { id, patch: { option } }), { success: 'Saved.' })}>
      <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.75 }}>
        {Object.keys(optionDefault).map((key) => (typeof optionDefault[key] === 'boolean' ? (
          <SelectField key={key} label={key} value={String(option[key])} optionList={[{ value: 'true', label: 'yes' }, { value: 'false', label: 'no' }]} onChange={(value) => setOption({ ...option, [key]: value === 'true' })} />
        ) : (
          <NumberField key={key} label={key} value={option[key] ?? ''} onChange={(value) => setOption({ ...option, [key]: value })} />
        )))}
      </Box>
    </FormDialog>
  );
}

// ---------- databases

const connectionOptionList = () => store.connectionList.map((one) => ({ value: one.id, label: `${one.name} (${one.method}, ${one.url})` }));

// connection: made from the page of a connection, and bound to it. api: made from the page of an
// API system. The API system is chosen here and kept for good: with a connection, it is the one the
// connection speaks
function DatabaseCreate({ connection: connectionGiven = '', api: apiGiven = '', onClose }) {
  const methodOf = (connection) => store.connectionList.find((one) => one.id === connection)?.method;
  const [form, setForm] = useState({ name: '', connection: connectionGiven, api: methodOf(connectionGiven) || apiGiven || 'webapi' });
  const placeholder = nameDefault('Database', store.databaseList);
  const apiSet = (api) => setForm({ ...form, api, connection: methodOf(form.connection) === api ? form.connection : '' });
  return (
    <FormDialog title={t('New database')} lead={t('A database instance. Whether it is migrated from or to is said by a migration plan, not by the database. It speaks one API system, chosen now and kept for good, and is reached by connections of it: a rehearsal and the production run are the same database, reached otherwise.')} actionLabel={t('Register')} busyKey="db-create" onClose={onClose}
      onAction={() => act('db-create', () => store.call('database/create', { ...form, name: form.name.trim() || placeholder }), { success: 'Registered.', go: (out) => `/database/${out.id}` })}>
      <NameField value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={placeholder} />
      <TextField select label={t('API system')} value={form.api} onChange={(e) => apiSet(e.target.value)} helperText={t('How the tool speaks to it. It cannot be changed afterwards.')}>
        {store.apiList.map((one) => <MenuItem key={one.id} value={one.id} disabled={!one.isAvailable}>{t(one.name)}{one.isAvailable ? '' : ` — ${t('not available yet')}`}</MenuItem>)}
      </TextField>
      <SelectField label={t('Connection')} value={form.connection} onChange={(connection) => setForm({ ...form, connection })} emptyLabel={t('none yet')} optionList={connectionOptionList().filter((one) => methodOf(one.value) === form.api)} />
    </FormDialog>
  );
}

function DatabaseRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the database {name}?', { name: name ?? id })} lead={t('The database leaves the workspace with its canvases and its lists of names. What was read from it stays on disk, marked deleted; its connections and the migration plans are left as they are.')}
      actionLabel={t('Remove')} actionColor="error" busyKey="db-remove" onClose={onClose}
      onAction={() => act('db-remove', () => store.call('database/remove', { id }), { go: '/database' })} />
  );
}

// ---------- names: every resource is renamed the same way, by its path

function Rename({ path, name: nameGiven, onClose }) {
  const node = store.graph.get(path);
  const [name, setName] = useState(nameGiven ?? node?.label ?? '');
  const kind = node?.kind ?? path.split('/')[1];
  return (
    <FormDialog title={t('Rename')} lead={t('A name is for people: its id and its path stay, so nothing naming it has to follow.')} actionLabel={t('Rename')} busyKey="rename" isDisabled={!name.trim() || name.trim() === (nameGiven ?? node?.label)} onClose={onClose}
      onAction={() => act('rename', () => store.call('resource/rename', { path, name: name.trim() }), { success: 'Renamed.' })}>
      <TextField autoFocus label={t('Name of the {kind}', { kind: t(KIND[kind]?.one ?? kind).toLowerCase() })} value={name} onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && name.trim() && !e.nativeEvent.isComposing) act('rename', () => store.call('resource/rename', { path, name: name.trim() }), { success: 'Renamed.' }); }} />
    </FormDialog>
  );
}

// a list of things to tick, for a choice of several of many (the connections of a database, of a pool)
// folder: only the connections of that data folder (an example's database or pool takes those of its instance)
const connectionCheckList = (folder) => store.listOfFolder(store.connectionList, folder).map((one) => ({ value: one.id, label: one.name, note: [one.method === 'webapi' ? one.auth?.user : '', one.url].filter(Boolean).join(' · ') }));

// the connections reaching a database: several may (other accounts, another method), and one is
// the one it is reached through when nothing says otherwise
function DatabaseBind({ id, onClose }) {
  const database = store.databaseList.find((one) => one.id === id);
  const [list, setList] = useState(database?.connectionList || []);
  const [first, setFirst] = useState(database?.connection || '');
  const firstNow = list.includes(first) ? first : list[0] || '';
  return (
    <FormDialog title={t('Connections of {name}', { name: database?.name ?? id })} lead={t('A database may be reached by several connections: other accounts, another method. One is the one it is reached through by default; an execution may work through a pool of them instead. Changing them changes no plan: an execution checks the schema it meets before it writes.')}
      actionLabel={t('Save')} busyKey="bind" onClose={onClose}
      onAction={() => act('bind', () => store.call('database/update', { id, patch: { connectionList: [firstNow, ...list.filter((one) => one !== firstNow)].filter(Boolean) } }), { success: 'Saved.' })}>
      <CheckList optionList={connectionCheckList(store.folderOf(database)).filter((one) => store.connectionList.find((connection) => connection.id === one.value)?.method === database?.api)} valueList={list} onChange={setList}
        empty={t('No connection of its API system ({api}) yet.', { api: store.apiList.find((one) => one.id === database?.api)?.name ?? database?.api })} />
      {list.length > 1 && <SelectField label={t('Reached through by default')} value={firstNow} onChange={setFirst} optionList={store.connectionList.filter((one) => list.includes(one.id)).map((one) => ({ value: one.id, label: one.name }))} />}
    </FormDialog>
  );
}

// ---------- connection pools

function PoolCreate({ database: databaseGiven, onClose }) {
  const [form, setForm] = useState({ name: '', database: databaseGiven || store.databaseList.find((one) => one.side === 'target')?.id || store.databaseList[0]?.id || '' });
  const placeholder = nameDefault('Pool', store.poolList);
  return (
    <FormDialog title={t('New pool')} lead={t('A pool is several connections reaching one database, each an account of its own, for an execution to work through side by side. Its accounts are added on its page.')} actionLabel={t('Create')} busyKey="pool-create" isDisabled={!form.database} onClose={onClose}
      onAction={() => act('pool-create', () => store.call('pool/create', { ...form, name: form.name.trim() || placeholder }), { go: (out) => `/pool/${out.id}` })}>
      <NameField value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={placeholder} />
      <SelectField label={t('Database')} value={form.database} onChange={(database) => setForm({ ...form, database })} optionList={store.databaseList.map((one) => ({ value: one.id, label: one.name }))} />
    </FormDialog>
  );
}

function PoolEdit({ id, onClose }) {
  const pool = store.poolList.find((one) => one.id === id);
  const [form, setForm] = useState({ name: pool?.name || '', connectionList: pool?.connectionList || [], workerPerConnection: pool?.workerPerConnection || 1 });
  return (
    <FormDialog title={t('Pool: {name}', { name: pool?.name ?? id })} actionLabel={t('Save')} busyKey="pool-edit" isDisabled={!form.name} onClose={onClose}
      onAction={() => act('pool-edit', () => store.call('pool/update', { id, ...form, workerPerConnection: Math.max(1, Math.min(16, Number(form.workerPerConnection) || 1)) }), { success: 'Saved.' })}>
      <TextField label={t('Name')} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
      <NumberField label={t('At once through each connection')} value={form.workerPerConnection} min={1} max={16} onChange={(value) => setForm({ ...form, workerPerConnection: value })}
        helperText={t('How many tasks may be in flight through one account at a time: 1 keeps every account within its own limits. The pool carries {count} at once.', { count: form.connectionList.length * (Number(form.workerPerConnection) || 1) })} />
      <Typography variant="body2" color="text.secondary">{t('Its connections')}</Typography>
      <CheckList optionList={connectionCheckList(store.folderOf(pool))} valueList={form.connectionList} onChange={(connectionList) => setForm({ ...form, connectionList })} empty={t('No connection yet.')} />
    </FormDialog>
  );
}

// many accounts at once: a line each, the user and its password; a connection is made for each,
// like one the pool or its database already has
function PoolAccountAdd({ id, onClose }) {
  const pool = store.poolList.find((one) => one.id === id);
  const database = store.databaseList.find((one) => one.id === pool?.database);
  const templateList = [...new Set([...(pool?.connectionList || []), ...(database?.connectionList || [])])].map((one) => store.connectionList.find((connection) => connection.id === one)).filter(Boolean);
  const [template, setTemplate] = useState(templateList[0]?.id || '');
  const [text, setText] = useState('');
  const accountList = text.split('\n').map((line) => line.trim()).filter(Boolean).map((line) => { const [user, ...rest] = line.split(/[\s,;\t]+/); return { user, password: rest.join(' ') }; });
  return (
    <FormDialog title={t('Add accounts to {name}', { name: pool?.name ?? id })} lead={t('One account per line: its user, then its password, apart by a space, a tab or a comma. A connection is made for each, like the one chosen below (same database, same way of signing in); the passwords go to the secret files of those connections.')}
      actionLabel={t('Add {count} accounts', { count: accountList.length })} busyKey="pool-account" isDisabled={!template || accountList.length === 0} onClose={onClose}
      onAction={() => act('pool-account', () => store.call('pool/account/add', { id, accountList, template }), { success: (out) => t('{created} connections added, {skipped} already there.', { created: out.createdList.length, skipped: out.skippedList.length }) })}>
      {templateList.length === 0 && <Typography variant="body2" color="error">{t('The pool and its database have no connection yet to make the others like: add one to the database first.')}</Typography>}
      <SelectField label={t('Like the connection')} value={template} onChange={setTemplate} optionList={templateList.map((one) => ({ value: one.id, label: one.name }))} />
      <TextField label={t('Accounts')} multiline minRows={6} maxRows={14} value={text} onChange={(e) => setText(e.target.value)} placeholder={'worker01@company.com  password\nworker02@company.com  password'} slotProps={{ inputLabel: { shrink: true } }} />
    </FormDialog>
  );
}

// ---------- canvases, and what was read from a database

function CanvasCreate({ database: databaseGiven, onClose }) {
  const [form, setForm] = useState({ name: '', database: databaseGiven || store.databaseList[0]?.id || '' });
  const canvasList = store.databaseList.find((db) => db.id === form.database)?.canvasList || [];
  return (
    <FormDialog title={t('New canvas')} lead={t('A canvas of your own on one database: double-click it to search for a table and add it, read from the database then. Cards stand where you put them, and the lookups between the tables are drawn.')} actionLabel={t('Create')} busyKey="canvas-create" isDisabled={!form.database} onClose={onClose}
      onAction={() => act('canvas-create', () => store.call('canvas/create', { ...form, name: form.name.trim() || nameDefault('Canvas', canvasList) }), { go: (out) => `/database/${out.database}/canvas/${out.id}` })}>
      <NameField value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={nameDefault('Canvas', canvasList)} />
      <SelectField label={t('Database')} value={form.database} onChange={(database) => setForm({ ...form, database })} optionList={store.databaseList.map((db) => ({ value: db.id, label: db.name }))} />
    </FormDialog>
  );
}

function CanvasRemove({ database, id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the canvas {name}?', { name: name ?? id })} lead={t('Only the canvas goes: the database, its other canvases and the migration plans are left as they are. What a plan knows of the tables this canvas alone read goes with it.')} actionLabel={t('Remove')} actionColor="error" busyKey="canvas-remove" onClose={onClose}
      onAction={() => act('canvas-remove', () => store.call('canvas/remove', { database, id }), { go: store.path.includes(`/canvas/${id}`) ? `/database/${database}` : undefined })} />
  );
}

const diffText = (pair) => `${pair[0] ?? '–'} → ${pair[1] ?? '–'}`;

// what changed between the readings of a canvas, the latest first
function CanvasChange({ name, changeList = [], versionList = [], onClose }) {
  const rowListOf = (change) => [
    ...(change.tableAdded || []).map((table) => ({ what: 'table added', where: table, detail: '' })),
    ...(change.tableRemoved || []).map((table) => ({ what: 'table gone', where: table, detail: '' })),
    ...(change.tableChange || []).map((one) => ({ what: 'table changed', where: one.table, detail: Object.entries(one.diff).map(([key, pair]) => `${key}: ${diffText(pair)}`).join('; ') })),
    ...(change.columnChange || []).map((one) => ({ what: `column ${one.change}`, where: `${one.table}.${one.column}`, detail: one.diff ? Object.entries(one.diff).map(([key, pair]) => `${key}: ${diffText(pair)}`).join('; ') : '' })),
    ...(change.choiceAdded || []).map((choice) => ({ what: 'option set added', where: choice, detail: '' })),
    ...(change.choiceRemoved || []).map((choice) => ({ what: 'option set gone', where: choice, detail: '' })),
    ...(change.choiceChange || []).map((one) => ({ what: 'option set changed', where: one.choice,
      detail: [...one.optionAdded.map((option) => `+ ${option.value} ${option.label}`), ...one.optionRemoved.map((option) => `− ${option.value} ${option.label}`), ...one.optionRenamed.map((option) => `${option.value}: ${diffText(option.label)}`)].join('; ') })),
  ];
  return (
    <DetailDialog title={t('Changes of {name}', { name })} width="md" lead={t('Every reading of a canvas is a version of it. What a reading found changed since the one before is kept: tables gone or new, columns added, removed or changed, options of an option set.')} onClose={onClose}>
      {changeList.length === 0 && <Typography variant="body2" color="text.secondary">{t('Read once so far: nothing to compare yet. {count} versions.', { count: versionList.length })}</Typography>}
      {changeList.map((change) => (
        <Box key={change.time}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 0.75 }}>
            <Typography variant="subtitle2">{timeShort(change.time)}</Typography>
            <Typography variant="caption" color="text.secondary">{t('since {time}', { time: timeShort(change.timeFrom) })}</Typography>
            <StatusChip label={change.count ? t('{count} changes', { count: change.count }) : 'nothing changed'} color={change.count ? 'warning' : 'default'} />
          </Stack>
          {change.count > 0 && <DataTable rowList={rowListOf(change)} columnList={[{ key: 'what', title: 'What' }, { key: 'where', title: 'Where' }, { key: 'detail', title: 'From → to' }]} />}
        </Box>
      ))}
    </DetailDialog>
  );
}

// a data item of a database (its table names, its option sets, a canvas), as the asset panel of a
// doc page shows an asset item: what it is and where it lies, its versions (the latest first, the head
// marked), the data of the version chosen, what happened to it. A version is chosen, then made the
// head or removed. The rules are the asset layer's: the head and the only version are never removed
function ItemDetail({ database, itemKey, name, onClose }) {
  const [detail, setDetail] = useState(null);
  const [chosen, setChosen] = useState('');
  const [error, setError] = useState('');
  const load = (version) => store.call('database/item/get', { id: database, key: itemKey, ...(version ? { version } : {}) }).then(setDetail).catch((failure) => setError(failure.message));
  useEffect(() => { load(chosen); }, [database, itemKey, chosen]); // eslint-disable-line react-hooks/exhaustive-deps
  const version = detail?.versionList.find((one) => one.versionId === chosen);
  const run = (busyKey, api) => store.run(busyKey, async () => {
    await store.call(api, { id: database, key: itemKey, version: chosen });
    setChosen('');
    await load('');
    await store.refresh();
  });
  const removeReason = !version ? '' : version.isHead ? 'The head cannot be removed: make another version the head first.' : detail.versionList.length === 1 ? 'The only version of an item cannot be removed.' : '';
  const shown = detail?.versionList.find((one) => one.versionId === detail.version);
  return (
    <DetailDialog title={t('Data item: {name}', { name: t(name) })} width="md" onClose={onClose}
      headerActions={detail && <>
        <ActionButton variant="contained" busyKey="version-head" disabled={!version || version.isHead} disabledWhy={t(!version ? 'Choose a version first.' : 'It is the head already.')} onClick={() => run('version-head', 'database/item/head/set')}>{t('Make it the head')}</ActionButton>
        <ActionButton color="error" busyKey="version-remove" disabled={!version || Boolean(removeReason)} disabledWhy={t(!version ? 'Choose a version first.' : removeReason)} onClick={() => run('version-remove', 'database/item/version/remove')}>{t('Remove the version')}</ActionButton>
      </>}
      lead={error || t('What was read is kept as a data item of the frontend object of the database. Every reading (and every saved drawing) is a version of it; the head is the one read from now on: what is searched, drawn and planned against.')}>
      {detail && (
        <>
          <KeyValue item={[['Key', detail.key], ['Kind', detail.kind], ['Object', `${detail.objectName} (${detail.object})`], ['Item id', detail.itemId], ['Language', detail.lang],
            ['Created', timeShort(detail.timeCreated)], ['Head', detail.versionIdHead], ['Folder', detail.dir]]} />
          <Box>
            <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Versions ({count}, the latest first)', { count: detail.versionList.length })}</Typography>
            <Box sx={{ height: 240, overflowY: 'auto' }}>
              <DataTable rowList={detail.versionList} rowKey={(row) => row.versionId} chosenKey={chosen} onRowClick={(row) => setChosen(row.versionId === chosen ? '' : row.versionId)}
                columnList={[
                  { key: 'time', title: 'Written', isNoWrap: true, render: (row) => timeShort(row.time) },
                  { key: 'isHead', title: '', isNoWrap: true, render: (row) => (row.isHead ? <StatusChip label="head" color="primary" /> : '') },
                  { key: 'note', title: 'What' }, { key: 'size', title: 'Size', isNum: true, render: (row) => sizeText(row.size) },
                  { key: 'versionId', title: 'Version', isNoWrap: true, render: (row) => <Typography component="span" variant="inherit" color="text.secondary">{row.versionId}</Typography> },
                ]} />
            </Box>
            {/* one line in every state, so choosing a row moves nothing */}
            <Typography variant="caption" color="text.secondary" component="div" noWrap sx={{ mt: 1, minHeight: 20 }}>{!version ? t('Choose a version in the table to make it the head or to remove it.') : t(removeReason || 'This version can be made the head, or removed.')}</Typography>
          </Box>
          <Box>
            <Typography variant="subtitle2" sx={{ mb: 0.75 }}>
              {t('Data of the version {version}', { version: detail.version })}{shown?.isHead ? ` (${t('head')})` : ''} · {sizeText(detail.dataSize)}
            </Typography>
            <Box component="pre" sx={{ m: 0, p: 1.25, maxHeight: 200, overflow: 'auto', fontSize: 11.5, lineHeight: 1.45, borderRadius: 1, border: 1, borderColor: 'divider', bgcolor: 'action.hover' }}>
              {detail.dataPreview}{detail.isDataCut ? `\n… ${t('the rest is not shown')}` : ''}
            </Box>
          </Box>
          <Box>
            <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('What happened to it (the latest first)')}</Typography>
            <Box sx={{ maxHeight: 150, overflowY: 'auto' }}>
              <DataTable rowList={detail.eventList} columnList={[{ key: 'time', title: 'Time', isNoWrap: true, render: (row) => timeShort(row.time) }, { key: 'eventType', title: 'Event', isNoWrap: true },
                { key: 'versionId', title: 'Version', render: (row) => <Typography component="span" variant="inherit" color="text.secondary">{row.versionId ?? ''}</Typography> }]} />
            </Box>
          </Box>
        </>
      )}
    </DetailDialog>
  );
}


// one table of a database: as it was read last, or, never read, read from the database now (and
// kept nowhere: putting it on a canvas keeps it)
function TableDetail({ database, table, onClose }) {
  const [data, setData] = useState(null);
  const [canvas, setCanvas] = useState('new');
  const load = (isLive) => { setData(null); store.call('database/table/get', { id: database, table, isLive }).then(setData).catch((error) => setData({ error: error.message })); };
  useEffect(() => { load(false); }, [database, table]); // eslint-disable-line react-hooks/exhaustive-deps
  const canvasList = (store.databaseList.find((db) => db.id === database)?.canvasList || []).filter((one) => one.origin === 'user');
  const info = data?.table;
  const put = () => act('table-put', () => (canvas === 'new'
    ? store.call('canvas/create', { database, tableList: [table], name: info?.name || table })
    : store.call('canvas/table/add', { database, id: canvas, tableList: [table] }).then(() => ({ database, id: canvas }))), { go: (out) => `/database/${out.database}/canvas/${out.id}` });
  return (
    <DetailDialog title={info ? `${info.name || info.logical}` : table} width="md" actionLabel={t('Put it on the canvas')} busyKey="table-put" isDisabled={!info} onAction={put} onClose={onClose}
      headerActions={info && !data.isLive && <Button onClick={() => load(true)}>{t('Read it again now')}</Button>}
      lead={!data ? t('Reading…') : data.error ? data.error : data.isLive ? t('{logical} · read from the database just now, and kept nowhere: put it on a canvas to keep it.', { logical: info.logical }) : t('{logical} · as read {time}. The database may have changed since.', { logical: info.logical, time: timeShort(data.timeRead) })}>
      {info && (
        <>
          <KeyValue item={[['Entity set', info.entitySet], ['Primary id', info.primaryId], ['Primary name', info.primaryName], ['Kind', info.isIntersect ? 'intersect table of an N:N relationship' : info.isCustom ? 'custom table' : 'system table'],
            info.keyList?.length ? ['Alternate keys', info.keyList.map((key) => key.columnList.join('+')).join(', ')] : null]} />
          <Box sx={{ maxHeight: 340, overflowY: 'auto' }}>
            <DataTable rowList={info.columnList} rowKey={(row) => row.logical}
              columnList={[
                { key: 'logical', title: 'Column', render: (row) => <TwoLine main={row.name || row.logical} sub={row.logical} /> },
                { key: 'type', title: 'Type' }, { key: 'isRequired', title: 'Required' }, { key: 'maxLength', title: 'Length', isNum: true },
                { key: 'refer', title: 'Refers to', render: (row) => (row.targetList ? `${row.targetList.join(', ')}${row.navigation ? ` (${row.navigation})` : ''}` : row.choice || '') },
              ]} />
          </Box>
          {data.choiceList.length > 0 && (
            <Box>
              <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Option sets')}</Typography>
              <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(230px, 1fr))', gap: 1 }}>
                {data.choiceList.map((choice) => (
                  <Box key={choice.name} sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, p: 1.25 }}>
                    <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 0.5 }}>
                      <Typography noWrap sx={{ fontSize: 13, fontWeight: 600 }}>{choice.displayName || choice.name}</Typography>
                      <StatusChip label={choice.isGlobal ? 'global' : 'local'} />
                    </Stack>
                    <Typography noWrap variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{choice.name}</Typography>
                    {choice.optionList.slice(0, 8).map((option) => <Typography key={option.value} noWrap sx={{ fontSize: 12.5 }}><Box component="span" sx={{ color: 'text.secondary', fontVariantNumeric: 'tabular-nums', mr: 1 }}>{option.value}</Box>{option.label}</Typography>)}
                    {choice.optionList.length > 8 && <Typography variant="caption" color="text.secondary">{t('{count} more', { count: choice.optionList.length - 8 })}</Typography>}
                  </Box>
                ))}
              </Box>
            </Box>
          )}
          <SelectField label={t('Canvas')} value={canvas} onChange={setCanvas} optionList={[{ value: 'new', label: t('A new canvas') }, ...canvasList.map((one) => ({ value: one.id, label: one.name }))]} />
        </>
      )}
    </DetailDialog>
  );
}

// one option set: its values and labels, and the columns of the tables read that use it
function ChoiceDetail({ database, name, onClose }) {
  const [data, setData] = useState(null);
  useEffect(() => { store.call('database/choice/get', { id: database, name }).then(setData).catch((error) => setData({ error: error.message })); }, [database, name]);
  const choice = data?.choice;
  return (
    <DetailDialog title={choice ? choice.displayName || choice.name : name} lead={!data ? t('Reading…') : data.error ? data.error : `${choice.name} · ${t(choice.isGlobal ? 'global: tables share it' : 'local: of one column')}`} onClose={onClose}>
      {choice && (
        <>
          <Box sx={{ maxHeight: 320, overflowY: 'auto' }}>
            <DataTable rowList={choice.optionList} rowKey={(row) => row.value} columnList={[{ key: 'value', title: 'Value', isNum: true }, { key: 'label', title: 'Label' }]} empty="No option." />
          </Box>
          <Typography variant="subtitle2">{t('Used by')}</Typography>
          {data.useList.length === 0
            ? <Typography variant="body2" color="text.secondary">{t('No column of the tables read so far uses it.')}</Typography>
            : <Box sx={{ maxHeight: 200, overflowY: 'auto' }}><DataTable rowList={data.useList} rowKey={(row) => `${row.table}.${row.column}`} columnList={[{ key: 'table', title: 'Table', render: (row) => <TwoLine main={row.tableName || row.table} sub={row.table} /> }, { key: 'column', title: 'Column', render: (row) => <TwoLine main={row.columnName || row.column} sub={row.column} /> }]} /></Box>}
        </>
      )}
    </DetailDialog>
  );
}

// ---------- plans and executions

const DIALOG_BY_ID = {
  ...pluginPanelDialogs,
  ...fileDialogs,
  ...packDialogs,
  ...sql2FetchXmlDialogs,
  'ui-state': UiStateDetail, 'message-clear': MessageClear,
  'workspace-open': WorkspaceOpen,
  'connection-create': ConnectionCreate, 'connection-edit': ConnectionEdit, 'connection-secret': ConnectionSecret, 'connection-signin': ConnectionSignin, 'connection-environment': ConnectionEnvironment, 'connection-option': ConnectionOption,
  'database-create': DatabaseCreate, 'database-bind': DatabaseBind, 'database-remove': DatabaseRemove, rename: Rename,
  'canvas-create': CanvasCreate, 'canvas-remove': CanvasRemove, 'canvas-change': CanvasChange, 'item-version': ItemDetail, 'table-detail': TableDetail, 'choice-detail': ChoiceDetail,
  'pool-create': PoolCreate, 'pool-edit': PoolEdit, 'pool-account-add': PoolAccountAdd,
  'app-config': AppConfigDialog, tutorial: TutorialDialog,
  ...migPlanDialogs, ...migExecDialogs, ...migReportDialogs, ...diagramDialogs, ...checkDialogs, ...checkInputDialogs, ...scopeDialogs, ...kindDialogs,
};

export const DialogHost = observer(function DialogHost() {
  const dialog = store.dialog;
  const Comp = dialog ? DIALOG_BY_ID[dialog.name] : null;
  if (!Comp) return null;
  return <Comp key={dialog.name} {...dialog.param} onClose={store.dialogClose} />;
});
