// The forms of the app (doc/dmt_impl_ui.md#the-forms): every one is a dialog over the page, opened
// by store.dialogOpen(name, param) from a button or from a dashed node of a diagram. A page shows
// what there is and how it hangs together; what is typed is typed here.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import Checkbox from '@mui/material/Checkbox';
import ListItemText from '@mui/material/ListItemText';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import ChevronRight from '@mui/icons-material/ChevronRight';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import OpenInNewOutlined from '@mui/icons-material/OpenInNewOutlined';
import { apiCall, isApp } from '../api.js';
import { ActionButton, DataTable, FormDialog, KeyValue, SelectField, StatusChip, TwoLine, timeShort } from '../comp.jsx';
import { environmentRead } from '../environment.js';
import { KIND } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';

// a folder: typed, or chosen in the app. the button has the height of the field and stands on its line
function FolderField({ label, value, onChange, placeholder, helperText }) {
  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
      <TextField label={label} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} helperText={helperText} />
      {isApp() && <Button sx={{ flex: 'none' }} startIcon={<FolderOpenOutlined />} onClick={async () => { const picked = await window.dmtApp.folderPick(); if (picked) onChange(picked); }}>{t('Choose…')}</Button>}
    </Stack>
  );
}

// does it, reads everything again, closes, and goes to what was made
const act = (key, fn, { success, go } = {}) => store.run(key, async () => {
  const out = await fn();
  await store.refresh();
  store.dialogClose();
  const target = typeof go === 'function' ? go(out) : go;
  if (target) store.go(target);
  return out;
}, success);

// ---------- the workspace (the folder the resources lie in; reached from the menu of the header)

function WorkspaceOpen({ onClose }) {
  const [dir, setDir] = useState('');
  return (
    <FormDialog title={t('Work in another folder')} lead={t('The resources lie in one folder (now {folder}). Another folder holds other resources; an empty one starts with none.', { folder: store.workspace?.root })}
      actionLabel={t('Open')} busyKey="workspace-open" isDisabled={!dir} onClose={onClose}
      onAction={() => store.run('workspace-open', async () => { await store.workspaceOpen(dir); store.dialogClose(); })}>
      <FolderField label={t('Folder')} value={dir} onChange={setDir} />
    </FormDialog>
  );
}

function WorkspaceExample({ onClose }) {
  return (
    <FormDialog title={t('Example resources')} lead={t('A folder of its own with everything to try the tool without a Dataverse: the migration schema of the illustration (react-doc-db-migration) made executable, two local databases of example rows, their connections. It needs react-doc on this machine.')}
      actionLabel={t('Make the example and work in it')} busyKey="workspace-example" onClose={onClose}
      onAction={() => store.run('workspace-example', async () => {
        const out = await apiCall('example/create', {});
        await store.workspaceOpen(out.project.root);
        store.dialogClose();
      }, 'The example is made.')} />
  );
}

// ---------- names

// the name a resource gets when none is typed: its kind and a number no other has, as the backend
// gives it (dmt/util/ids.py name_default). Shown in grey in the field, and sent when it is left empty
export function nameDefault(word, list) {
  const taken = new Set(list.map((one) => one.name));
  let count = taken.size + 1;
  while (taken.has(`${t(word)} ${count}`)) count += 1;
  return `${t(word)} ${count}`;
}

// the name of a new resource: never mandatory, and never an id (the tool gives the id)
function NameField({ value, onChange, placeholder, autoFocus = true }) {
  return <TextField autoFocus={autoFocus} label={t('Name')} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} slotProps={{ inputLabel: { shrink: true } }} />;
}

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
      <Box>
        <Button variant="text" size="small" onClick={() => setIsMore(!isMore)} startIcon={<ChevronRight sx={{ transform: isMore ? 'rotate(90deg)' : 'none' }} />} sx={{ color: 'text.secondary', ml: -0.75 }}>{t('More options')}</Button>
      </Box>
      {isMore && (
        <>
          {(info.advancedList || []).map(field)}
          <TextField label={t('Api version')} value={form.apiVersion || ''} placeholder="9.2" slotProps={{ inputLabel: { shrink: true } }} onChange={(e) => setForm({ ...form, apiVersion: e.target.value })} />
        </>
      )}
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
    store.noticeSet('error', error.message);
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
  useEffect(() => { store.call('connection/get', { id }).then(setDetail).catch((error) => { store.noticeSet('error', error.message); store.dialogClose(); }); }, [id]);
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
          <TextField key={key} label={key} type="number" value={option[key] ?? ''} onChange={(e) => setOption({ ...option, [key]: Number(e.target.value) })} />
        )))}
      </Box>
    </FormDialog>
  );
}

// ---------- databases

const SIDE_OPTION = [{ value: 'source', label: 'source' }, { value: 'target', label: 'target' }];
const connectionOptionList = () => store.connectionList.map((one) => ({ value: one.id, label: `${one.name} (${one.method}, ${one.url})` }));

// connection: made from the page of a connection, and bound to it. api: made from the page of an
// API system. The API system is chosen here and kept for good: with a connection, it is the one the
// connection speaks
function DatabaseCreate({ connection: connectionGiven = '', api: apiGiven = '', onClose }) {
  const methodOf = (connection) => store.connectionList.find((one) => one.id === connection)?.method;
  const [form, setForm] = useState({ name: '', side: '', connection: connectionGiven, schemaDb: '', api: methodOf(connectionGiven) || apiGiven || 'webapi' });
  const placeholder = nameDefault('Database', store.databaseList);
  // the databases the migration schema speaks of: the one of the side chosen is proposed
  const system = store.schema?.model?.system || {};
  const schemaDbList = ['source', 'target'].filter((side) => system[side]?.id).map((side) => ({ value: system[side].id, label: t('{name} ({id}), the {side} of the migration schema', { name: system[side].name || system[side].id, id: system[side].id, side: t(side) }) }));
  const sideSet = (side) => setForm({ ...form, side, schemaDb: system[side]?.id || form.schemaDb });
  const apiSet = (api) => setForm({ ...form, api, connection: methodOf(form.connection) === api ? form.connection : '' });
  return (
    <FormDialog title={t('New database')} lead={t('What is migrated from or to. It speaks one API system, chosen now and kept for good, and is reached by connections of it: a rehearsal and the production run are the same database, reached otherwise.')} actionLabel={t('Register')} busyKey="db-create" onClose={onClose}
      onAction={() => act('db-create', () => store.call('database/create', { ...form, name: form.name.trim() || placeholder }), { success: 'Registered.', go: (out) => `/database/${out.id}` })}>
      <NameField value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={placeholder} />
      <TextField select label={t('API system')} value={form.api} onChange={(e) => apiSet(e.target.value)} helperText={t('How the tool speaks to it. It cannot be changed afterwards.')}>
        {store.apiList.map((one) => <MenuItem key={one.id} value={one.id} disabled={!one.isAvailable}>{t(one.name)}{one.isAvailable ? '' : ` — ${t('not available yet')}`}</MenuItem>)}
      </TextField>
      <SelectField label={t('Side')} value={form.side} onChange={sideSet} optionList={SIDE_OPTION} emptyLabel={t('none')} />
      {schemaDbList.length > 0
        ? <SelectField label={t('In the migration schema')} value={form.schemaDb} onChange={(schemaDb) => setForm({ ...form, schemaDb })} emptyLabel={t('not in it')} optionList={schemaDbList} />
        : <TextField label={t('In the migration schema')} value={form.schemaDb} onChange={(e) => setForm({ ...form, schemaDb: e.target.value })} helperText={t('the name its tables are written under in the migration schema (the db of its schema-table items); may be given later')} />}
      <SelectField label={t('Connection')} value={form.connection} onChange={(connection) => setForm({ ...form, connection })} emptyLabel={t('none yet')} optionList={connectionOptionList().filter((one) => methodOf(one.value) === form.api)} />
    </FormDialog>
  );
}

function DatabaseRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the database {name}?', { name: name ?? id })} lead={t('The database leaves the workspace with its canvases and its lists of names. What was read from it stays on disk, marked deleted; its connections and the migration schema are left as they are.')}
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
function CheckList({ optionList, valueList, onChange, empty }) {
  const toggle = (value) => onChange(valueList.includes(value) ? valueList.filter((one) => one !== value) : [...valueList, value]);
  if (optionList.length === 0) return <Typography variant="body2" color="text.secondary">{empty}</Typography>;
  return (
    <List dense disablePadding sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, maxHeight: 260, overflowY: 'auto', p: 0.5 }}>
      {optionList.map((one) => (
        <ListItemButton key={one.value} onClick={() => toggle(one.value)} sx={{ py: 0.25, gap: 1 }}>
          <Checkbox size="small" edge="start" tabIndex={-1} disableRipple checked={valueList.includes(one.value)} sx={{ p: 0.5 }} />
          <ListItemText primary={one.label} secondary={one.note} slotProps={{ primary: { noWrap: true, sx: { fontSize: 13 } }, secondary: { noWrap: true, sx: { fontSize: 11.5 } } }} />
        </ListItemButton>
      ))}
    </List>
  );
}

const connectionCheckList = () => store.connectionList.map((one) => ({ value: one.id, label: one.name, note: [one.method === 'webapi' ? one.auth?.user : '', one.url].filter(Boolean).join(' · ') }));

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
      <CheckList optionList={connectionCheckList().filter((one) => store.connectionList.find((connection) => connection.id === one.value)?.method === database?.api)} valueList={list} onChange={setList}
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
      <TextField label={t('At once through each connection')} type="number" value={form.workerPerConnection} onChange={(e) => setForm({ ...form, workerPerConnection: e.target.value })}
        helperText={t('How many tasks may be in flight through one account at a time: 1 keeps every account within its own limits. The pool carries {count} at once.', { count: form.connectionList.length * (Number(form.workerPerConnection) || 1) })} />
      <Typography variant="body2" color="text.secondary">{t('Its connections')}</Typography>
      <CheckList optionList={connectionCheckList()} valueList={form.connectionList} onChange={(connectionList) => setForm({ ...form, connectionList })} empty={t('No connection yet.')} />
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

// how an execution works side by side: the pool of each side, and how many tasks at once
function ExecutionParallel({ id, onClose }) {
  const [data, setData] = useState(null);
  const [pool, setPool] = useState({});
  const [taskAtOnce, setTaskAtOnce] = useState('');
  useEffect(() => {
    store.call('execution/get', { id }).then((out) => {
      setData(out);
      setPool({ source: out.parallel.sideBy.source.pool || '', target: out.parallel.sideBy.target.pool || '' });
      setTaskAtOnce(out.option?.maxConcurrency ?? '');
    }).catch((error) => { store.noticeSet('error', error.message); store.dialogClose(); });
  }, [id]);
  if (!data) return null;
  const workerCount = Math.max(0, ...['source', 'target'].map((side) => store.poolList.find((one) => one.id === pool[side])?.workerCount || 0));
  return (
    <FormDialog title={t('Parallelism of {name}', { name: data.name })} lead={t('A side worked through a pool is worked through all its accounts side by side, each worker as one account, so the limits of an account are met by each apart. It can be changed between runs; the plan never changes.')}
      actionLabel={t('Save')} busyKey="exec-parallel" onClose={onClose}
      onAction={() => act('exec-parallel', () => store.call('execution/update', { id, pool: { source: pool.source || null, target: pool.target || null }, option: { maxConcurrency: taskAtOnce === '' ? null : Math.max(1, Number(taskAtOnce) || 1) } }), { success: 'Saved.' })}>
      {['source', 'target'].map((side) => {
        const databaseId = data.parallel.sideBy[side].database;
        const database = store.databaseList.find((one) => one.id === databaseId);
        return (
          <SelectField key={side} label={t(side === 'source' ? 'The source, {name}, through' : 'The target, {name}, through', { name: database?.name ?? databaseId })} value={pool[side]} onChange={(value) => setPool({ ...pool, [side]: value })}
            emptyLabel={t('its one connection')} optionList={store.poolList.filter((one) => one.database === databaseId).map((one) => ({ value: one.id, label: t('the pool {name} ({count} workers)', { name: one.name, count: one.workerCount }) }))} />
        );
      })}
      <TextField label={t('Tasks at once')} type="number" value={taskAtOnce} onChange={(e) => setTaskAtOnce(e.target.value)} placeholder={String(workerCount || data.parallel.taskAtOnce)} slotProps={{ inputLabel: { shrink: true } }}
        helperText={workerCount ? t('Empty: as many as the pools have workers ({count}).', { count: workerCount }) : t('Empty: what the plan says.')} />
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
    <FormDialog title={t('Remove the canvas {name}?', { name: name ?? id })} lead={t('Only the canvas goes: the database, its other canvases and the migration schema are left as they are. What a plan knows of the tables this canvas alone read goes with it.')} actionLabel={t('Remove')} actionColor="error" busyKey="canvas-remove" onClose={onClose}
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
    <FormDialog title={t('Changes of {name}', { name })} width="md" lead={t('Every reading of a canvas is a version of it. What a reading found changed since the one before is kept: tables gone or new, columns added, removed or changed, options of an option set.')} onClose={onClose}>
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
    </FormDialog>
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
    <FormDialog title={t('Data item: {name}', { name: t(name) })} width="md" onClose={onClose}
      lead={error || t('What was read is kept as a data item of the frontend object of the database. Every reading (and every saved drawing) is a version of it; the head is the one read from now on: what is searched, drawn and planned against.')}>
      {detail && (
        <>
          <KeyValue item={[['Key', detail.key], ['Kind', detail.kind], ['Object', `${detail.objectName} (${detail.object})`], ['Item id', detail.itemId], ['Language', detail.lang],
            ['Created', timeShort(detail.timeCreated)], ['Head', detail.versionIdHead], ['Folder', detail.dir]]} />
          <Box>
            <Typography variant="subtitle2" sx={{ mb: 0.75 }}>{t('Versions ({count}, the latest first)', { count: detail.versionList.length })}</Typography>
            <Box sx={{ maxHeight: 240, overflowY: 'auto' }}>
              <DataTable rowList={detail.versionList} rowKey={(row) => row.versionId} chosenKey={chosen} onRowClick={(row) => setChosen(row.versionId === chosen ? '' : row.versionId)}
                columnList={[
                  { key: 'time', title: 'Written', isNoWrap: true, render: (row) => timeShort(row.time) },
                  { key: 'isHead', title: '', isNoWrap: true, render: (row) => (row.isHead ? <StatusChip label="head" color="primary" /> : '') },
                  { key: 'note', title: 'What' }, { key: 'size', title: 'Size', isNum: true, render: (row) => sizeText(row.size) },
                  { key: 'versionId', title: 'Version', isNoWrap: true, render: (row) => <Typography component="span" variant="inherit" color="text.secondary">{row.versionId}</Typography> },
                ]} />
            </Box>
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minHeight: 32, mt: 1 }}>
              <ActionButton variant="contained" busyKey="version-head" disabled={!version || version.isHead} onClick={() => run('version-head', 'database/item/head/set')}>{t('Make it the head')}</ActionButton>
              <ActionButton color="error" busyKey="version-remove" disabled={!version || Boolean(removeReason)} onClick={() => run('version-remove', 'database/item/version/remove')}>{t('Remove the version')}</ActionButton>
              <Typography variant="caption" color="text.secondary">{version ? t(removeReason) : t('Choose a version in the table to make it the head or to remove it.')}</Typography>
            </Stack>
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
    </FormDialog>
  );
}

const sizeText = (size) => (size >= 1048576 ? `${(size / 1048576).toFixed(1)} MB` : size >= 1024 ? `${Math.round(size / 1024)} KB` : `${size ?? 0} B`);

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
    <FormDialog title={info ? `${info.name || info.logical}` : table} width="md" actionLabel={t('Put it on the canvas')} busyKey="table-put" isDisabled={!info} onAction={put} onClose={onClose}
      lead={!data ? t('Reading…') : data.error ? data.error : data.isLive ? t('{logical} · read from the database just now, and kept nowhere: put it on a canvas to keep it.', { logical: info.logical }) : t('{logical} · as read {time}. The database may have changed since.', { logical: info.logical, time: timeShort(data.timeRead) })}>
      {info && (
        <>
          <Stack direction="row" spacing={2} sx={{ alignItems: 'flex-start', justifyContent: 'space-between' }}>
            <KeyValue item={[['Entity set', info.entitySet], ['Primary id', info.primaryId], ['Primary name', info.primaryName], ['Kind', info.isIntersect ? 'intersect table of an N:N relationship' : info.isCustom ? 'custom table' : 'system table'],
              info.keyList?.length ? ['Alternate keys', info.keyList.map((key) => key.columnList.join('+')).join(', ')] : null]} />
            {!data.isLive && <Button sx={{ flex: 'none' }} onClick={() => load(true)}>{t('Read it again now')}</Button>}
          </Stack>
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
    </FormDialog>
  );
}

// one option set: its values and labels, and the columns of the tables read that use it
function ChoiceDetail({ database, name, onClose }) {
  const [data, setData] = useState(null);
  useEffect(() => { store.call('database/choice/get', { id: database, name }).then(setData).catch((error) => setData({ error: error.message })); }, [database, name]);
  const choice = data?.choice;
  return (
    <FormDialog title={choice ? choice.displayName || choice.name : name} lead={!data ? t('Reading…') : data.error ? data.error : `${choice.name} · ${t(choice.isGlobal ? 'global: tables share it' : 'local: of one column')}`} onClose={onClose}>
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
    </FormDialog>
  );
}

// ---------- plans and executions

const PLAN_OPTION_LIST = [['batchSize', 'rows per batch'], ['extractPartitionCount', 'id ranges read side by side (1, 2, 4, 8, 16)'], ['maxConcurrency', 'tasks at once'],
  ['taskRetryMax', 'attempts of a task'], ['onLookupMissing', 'fail or null'], ['sampleRate', 'share a verification reads back']];

function PlanDerive({ onClose }) {
  const [form, setForm] = useState({ source: store.databaseList.find((db) => db.side === 'source')?.id || '', target: store.databaseList.find((db) => db.side === 'target')?.id || '', name: '' });
  const [option, setOption] = useState({});
  const databaseOption = store.databaseList.map((db) => ({ value: db.id, label: `${db.name} (${db.id})` }));
  return (
    <FormDialog title={t('Derive a plan')} width="md" lead={t('The migration schema joined with what the two databases really are (as they were read): every name resolved, every lookup with how its target id is found, the steps of an execution in phases.')}
      actionLabel={t('Derive')} busyKey="derive" isDisabled={!form.source || !form.target} onClose={onClose}
      onAction={() => act('derive', () => {
        const clean = {};
        for (const [key, value] of Object.entries(option)) if (value !== '') clean[key] = Number.isNaN(Number(value)) ? value : Number(value);
        return store.call('plan/derive', { ...form, name: form.name.trim() || nameDefault('Plan', store.planList), option: clean });
      }, { go: (out) => `/plan/${out.summary.id}` })}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <SelectField label={t('From')} value={form.source} onChange={(value) => setForm({ ...form, source: value })} optionList={databaseOption} />
        <ChevronRight color="action" />
        <SelectField label={t('To')} value={form.target} onChange={(value) => setForm({ ...form, target: value })} optionList={databaseOption} />
      </Stack>
      <NameField autoFocus={false} value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={nameDefault('Plan', store.planList)} />
      <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.5 }}>
        {PLAN_OPTION_LIST.map(([key, hint]) => <TextField key={key} label={key} value={option[key] ?? ''} helperText={hint} onChange={(e) => setOption({ ...option, [key]: e.target.value })} />)}
      </Box>
      <Typography variant="caption" color="text.secondary">{t('An option left empty comes from the plan item of the schema, else its default.')}</Typography>
    </FormDialog>
  );
}

function ExecutionCreate({ plan: planGiven, onClose }) {
  const planList = store.planList.filter((one) => one.isExecutable);
  const [form, setForm] = useState({ plan: planGiven || planList[0]?.id || '', name: '' });
  // named after its plan, with a number when that plan has executions already
  const planName = store.planList.find((one) => one.id === form.plan)?.name || 'Execution';
  const executionName = store.executionList.some((one) => one.name === planName) ? nameDefault(planName, store.executionList) : planName;
  return (
    <FormDialog title={t('New execution')} lead={t('An execution runs one plan: a locked copy of it in a folder of its own, with a journal of everything it does. It starts nothing until it is run.')} actionLabel={t('Create')} busyKey="exec-create" isDisabled={!form.plan} onClose={onClose}
      onAction={() => act('exec-create', () => store.call('execution/create', { ...form, name: form.name.trim() || executionName }), { go: (out) => `/execution/${out.id}` })}>
      {planList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No executable plan yet: derive one first.')}</Typography>}
      <SelectField label={t('Plan')} value={form.plan} onChange={(plan) => setForm({ ...form, plan })} optionList={planList.map((one) => ({ value: one.id, label: `${one.name} (${one.tableCount} tables)` }))} />
      <NameField autoFocus={false} value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={executionName} />
    </FormDialog>
  );
}

// ---------- the migration schema

function SchemaCreate({ onClose }) {
  const [name, setName] = useState('');
  return (
    <FormDialog title={t('New migration schema')} lead={t('A new frontend object of the type db-migration.project-real on the doc page of the workspace, made by react-doc, and bound.')} actionLabel={t('Create')} busyKey="schema-create" isDisabled={!name} onClose={onClose}
      onAction={() => act('schema-create', () => store.call('schema/create', { name }), { success: 'Made by react-doc, and bound.' })}>
      <TextField autoFocus label={t('Name')} value={name} onChange={(e) => setName(e.target.value)} />
    </FormDialog>
  );
}

function SchemaImport({ database: databaseGiven, tableList: tableListGiven, onClose }) {
  const [database, setDatabase] = useState(databaseGiven || '');
  const [tableList, setTableList] = useState(tableListGiven || []);
  const [readList, setReadList] = useState([]);
  useEffect(() => {
    if (!database) { setReadList([]); return; }
    // the tables whose columns were read: only those can be written
    store.call('database/table/list', { id: database }).then((data) => setReadList(data.tableList.filter((one) => one.timeRead))).catch(() => setReadList([]));
  }, [database]);
  return (
    <FormDialog title={t('Tables into the migration schema')} lead={t('Tables as a database really has them (as they were read last), written into the migration schema as schema-table items (and their option sets): new ones created, existing ones updated. Through react-doc, so each write is a version.')}
      actionLabel={t('Write into the schema')} busyKey="import" isDisabled={!database || !tableList.length} onClose={onClose}
      onAction={() => act('import', () => store.call('schema/import', { database, tableList }), { success: (out) => t('{created} created, {updated} updated, {skipped} unchanged.', { created: out.created.length, updated: out.updated.length, skipped: out.skipped.length }) })}>
      <SelectField label={t('Database')} value={database} onChange={(value) => { setDatabase(value); setTableList([]); }} emptyLabel={t('choose')}
        optionList={store.databaseList.filter((db) => db.timeRead).map((db) => ({ value: db.id, label: t('{name} (read {time})', { name: db.name, time: timeShort(db.timeRead) }) }))} />
      <TextField select label={t('Tables')} value={tableList} disabled={!readList.length} helperText={database && !readList.length ? t('No table of this database was read yet: run a scan, or put tables on a canvas.') : undefined}
        slotProps={{ select: { multiple: true, renderValue: (value) => value.join(', ') } }} onChange={(e) => setTableList(e.target.value)}>
        {readList.map((one) => <MenuItem key={one.logical} value={one.logical}>{one.logical} — {one.name}</MenuItem>)}
      </TextField>
    </FormDialog>
  );
}

function SchemaCopy({ onClose }) {
  const [copy, setCopy] = useState({ fromDocPage: '', fromObject: '', fromCategory: 'example', toCategory: 'example' });
  return (
    <FormDialog title={t('Items from another object')} lead={t('The items of a category of another frontend object (the illustration of react-doc-db-migration) copied into the migration schema.')} actionLabel={t('Copy')} busyKey="copy" isDisabled={!copy.fromDocPage || !copy.fromObject} onClose={onClose}
      onAction={() => act('copy', () => store.call('schema/copy', copy), { success: (out) => t('{created} copied, {skipped} there already.', { created: out.created.length, skipped: out.skipped.length }) })}>
      <FolderField label={t('Doc page')} value={copy.fromDocPage} onChange={(fromDocPage) => setCopy({ ...copy, fromDocPage })} placeholder={t('/…/react-doc-db-migration')} />
      <TextField label={t('Object')} value={copy.fromObject} onChange={(e) => setCopy({ ...copy, fromObject: e.target.value })} placeholder={t('frontend:w5k6yqs13fx')} />
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <TextField label={t('From the category')} value={copy.fromCategory} onChange={(e) => setCopy({ ...copy, fromCategory: e.target.value })} />
        <Typography color="text.secondary">→</Typography>
        <TextField label={t('Into the category')} value={copy.toCategory} onChange={(e) => setCopy({ ...copy, toCategory: e.target.value })} />
      </Stack>
    </FormDialog>
  );
}

const DIALOG_BY_ID = {
  'workspace-open': WorkspaceOpen, 'workspace-example': WorkspaceExample,
  'connection-create': ConnectionCreate, 'connection-edit': ConnectionEdit, 'connection-secret': ConnectionSecret, 'connection-signin': ConnectionSignin, 'connection-environment': ConnectionEnvironment, 'connection-option': ConnectionOption,
  'database-create': DatabaseCreate, 'database-bind': DatabaseBind, 'database-remove': DatabaseRemove, rename: Rename,
  'canvas-create': CanvasCreate, 'canvas-remove': CanvasRemove, 'canvas-change': CanvasChange, 'item-version': ItemDetail, 'table-detail': TableDetail, 'choice-detail': ChoiceDetail,
  'plan-derive': PlanDerive, 'execution-create': ExecutionCreate, 'execution-parallel': ExecutionParallel,
  'pool-create': PoolCreate, 'pool-edit': PoolEdit, 'pool-account-add': PoolAccountAdd,
  'schema-create': SchemaCreate, 'schema-import': SchemaImport, 'schema-copy': SchemaCopy,
};

export const DialogHost = observer(function DialogHost() {
  const dialog = store.dialog;
  const Comp = dialog ? DIALOG_BY_ID[dialog.name] : null;
  if (!Comp) return null;
  return <Comp key={dialog.name} {...dialog.param} onClose={store.dialogClose} />;
});
