// The forms of the tool SQL to FetchXML (doc/s2f_impl_ui.md), each a dialog
// over the page as every form of the app is (Dialog.jsx): a query kept, what is said of it (name,
// description, group, metadata), its versions; a group.
import { useEffect, useState } from 'react';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import { CodeEditor } from '../components/CodeEditor.jsx';
import { NameField, nameDefault } from '../components/FormFields.jsx';
import { ActionButton, DataTable, DetailDialog, FormDialog, SelectField, StatusChip, timeShort } from '../components/index.jsx';
import { t } from '../i18n.js';
import { sqlStore } from '../sql2fetchxml-store.js';
import { store } from '../store.js';
import { TOOL } from '../tool.js';

// ---------- the group of a query: one there is, none, or a new one made with the query

const GROUP_NEW = 'group-new';

// the group chosen, as the form holds it: { choice: '' (none) | a group id | GROUP_NEW, name }; the
// name is of a new group. The field of the name stands beside the choice, so choosing a new group
// adds nothing below it
function GroupField({ value, onChange }) {
  const placeholder = nameDefault('Group', store.sqlGroupList);
  const optionList = [...store.sqlGroupList.map((one) => ({ value: one.id, label: one.name })), { value: GROUP_NEW, label: t('New group…') }];
  const isNew = value.choice === GROUP_NEW;
  return (
    <Stack direction="row" spacing={1.5}>
      <SelectField label={t('Group')} value={value.choice} onChange={(choice) => onChange({ ...value, choice })} optionList={optionList} emptyLabel={t('In no group')} sx={{ flex: 1, minWidth: 0 }} />
      {isNew && (
        <TextField autoFocus label={t('Name of the new group')} value={value.name} placeholder={placeholder} onChange={(event) => onChange({ ...value, name: event.target.value })}
          slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: 1, minWidth: 0 }} />
      )}
    </Stack>
  );
}

// what the form sends: the id of the group, made first when it is a new one
const groupOfField = (value) => (value.choice === GROUP_NEW ? { name: value.name.trim() || nameDefault('Group', store.sqlGroupList) } : value.choice || null);

// ---------- a query

// a query kept: of the text given (the one written with nothing kept), or empty, to be written
function QueryCreate({ sql = '', database = '', group: groupGiven = '', onClose }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [group, setGroup] = useState({ choice: groupGiven, name: '' });
  const placeholder = nameDefault('Query', store.sqlQueryList);
  return (
    <FormDialog title={t(sql ? 'Keep as a query' : 'New query')} lead={t('A query is kept with a name and a description; every saved change of its text is a version of it, and it can be put in a group.')}
      actionLabel={t(sql ? 'Keep' : 'Make')} busyKey="sql-query-create" onClose={onClose}
      onAction={() => sqlStore.queryCreate({ sql, name: name.trim() || placeholder, description, ...(database ? { database } : {}) }, groupOfField(group))}>
      <NameField value={name} onChange={setName} placeholder={placeholder} />
      <TextField label={t('Description')} value={description} onChange={(event) => setDescription(event.target.value)} multiline minRows={2} />
      <GroupField value={group} onChange={setGroup} />
    </FormDialog>
  );
}

// what is said of a query as a whole: none of it is a version
function QueryEdit({ id, onClose }) {
  const query = sqlStore.queryById[id] ?? store.sqlQueryList.find((one) => one.id === id);
  const [name, setName] = useState(query?.name ?? '');
  const [description, setDescription] = useState(query?.description ?? '');
  const [group, setGroup] = useState({ choice: query?.group ?? '', name: '' });
  const [metadata, setMetadata] = useState({ value: query?.metadata ?? {}, error: '' });
  if (!query) return null;
  return (
    <FormDialog title={t('Details of the query')} lead={t('What is said of the query as a whole. Its text is changed on its page, where every saved change is a version.')} actionLabel={t('Save')} busyKey="sql-query-edit"
      isDisabled={!name.trim() || Boolean(metadata.error)} onClose={onClose}
      onAction={() => sqlStore.queryUpdate(id, { name: name.trim(), description, metadata: metadata.value }, groupOfField(group))}>
      <NameField value={name} onChange={setName} />
      <TextField label={t('Description')} value={description} onChange={(event) => setDescription(event.target.value)} multiline minRows={2} />
      <GroupField value={group} onChange={setGroup} />
      <MetadataField value={query.metadata ?? {}} onChange={setMetadata} />
    </FormDialog>
  );
}

function QueryRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the query {name}', { name })} lead={t('The query leaves the list with every version of its text.')} actionLabel={t('Remove')} actionColor="error" busyKey="sql-query-remove" onClose={onClose}
      onAction={() => sqlStore.queryRemove(id)} />
  );
}

// the versions of the text of a query: one chosen is read, made the text of the query again, or removed
function QueryVersion({ id, onClose }) {
  const query = sqlStore.queryById[id];
  const [chosen, setChosen] = useState('');
  const [text, setText] = useState({ version: '', sql: '' });
  const shownId = chosen || query?.versionIdHead;
  useEffect(() => {
    let isCurrent = true;
    if (shownId) store.call('sql2fetchxml/query/get', { id, version: shownId }).then((one) => { if (isCurrent) setText({ version: shownId, sql: one.sql }); }).catch((error) => store.noticeSet('error', error.message));
    return () => { isCurrent = false; };
  }, [id, shownId]);
  if (!query) return null;
  const version = query.versionList.find((one) => one.versionId === chosen);
  const removeReason = !version ? '' : version.isHead ? 'The text of the query is this version: make another one its text first.' : query.versionList.length === 1 ? 'The only version of a query cannot be removed.' : '';
  const run = async (api) => { if (await sqlStore.versionAct(id, api, chosen)) setChosen(''); };
  return (
    <DetailDialog title={t('Versions of {name}', { name: query.name })} width="md" onClose={onClose}
      headerActions={<>
        <ActionButton variant="contained" busyKey="sql-version-head" disabled={!version || version.isHead} onClick={() => run('sql2fetchxml/query/head/set')}>Make it the text of the query</ActionButton>
        <ActionButton color="error" busyKey="sql-version-remove" disabled={!version || Boolean(removeReason)} onClick={() => run('sql2fetchxml/query/version/remove')}>Remove the version</ActionButton>
      </>}
      lead={t('Every saved change of the text is a version. The text of the query is one of them (current): a version made its text again stays where it is in the list, and the next save is made from it.')}>
      <Box>
        <Box sx={{ height: 220, overflowY: 'auto' }}>
          <DataTable rowList={query.versionList} rowKey={(row) => row.versionId} chosenKey={chosen} onRowClick={(row) => setChosen(row.versionId === chosen ? '' : row.versionId)}
            columnList={[
              { key: 'time', title: 'Saved', isNoWrap: true, render: (row) => timeShort(row.time) },
              { key: 'isHead', title: '', isNoWrap: true, render: (row) => (row.isHead ? <StatusChip label="current" color="primary" /> : '') },
              { key: 'note', title: 'Note', render: (row) => (row.note === 'made' ? t('made') : row.note) },
              { key: 'versionId', title: 'Version', isNoWrap: true, render: (row) => <Typography component="span" variant="inherit" color="text.secondary">{row.versionId}</Typography> },
            ]} />
        </Box>
        {/* one line in every state, so choosing a row moves nothing */}
        <Typography variant="caption" color="text.secondary" component="div" noWrap sx={{ mt: 1, minHeight: 20 }}>{!version ? t('Choose a version in the table to read it, to make it the text of the query, or to remove it.') : t(removeReason || 'This version can be made the text of the query, or removed.')}</Typography>
      </Box>
      <Box sx={{ flex: 1, minHeight: 180, display: 'flex', flexDirection: 'column' }}>
        <Typography variant="subtitle2" sx={{ mb: 0.75, flex: 'none' }}>{t('Text of the version {version}', { version: text.version })}{query.versionList.find((one) => one.versionId === text.version)?.isHead ? ` (${t('current')})` : ''}</Typography>
        <Box sx={{ flex: 1, minHeight: 0, border: 1, borderColor: 'divider', borderRadius: 1.5, overflow: 'hidden' }}>
          <CodeEditor lang="sql" label={t('Text of the version {version}', { version: text.version })} value={text.sql} isReadOnly />
        </Box>
      </Box>
    </DetailDialog>
  );
}

// ---------- the metadata of a query: any JSON object, typed as names with their values, or as JSON

// the value of a row as JSON keeps it: a number, true, false, null, a list or an object when the
// text is one, else the text itself
function valueRead(text) {
  const trimmed = text.trim();
  if (trimmed !== '' && /^(-?\d|true$|false$|null$|\[|\{|")/.test(trimmed)) {
    try {
      return JSON.parse(trimmed);
    } catch {
      return text;
    }
  }
  return text;
}

const valueWrite = (value) => (typeof value === 'string' ? value : JSON.stringify(value));
const rowListOf = (value) => Object.entries(value).map(([key, one]) => ({ key, text: valueWrite(one) }));

// reports { value, error }: the object as typed so far, and why it cannot be kept
function MetadataField({ value, onChange }) {
  const [isJson, setIsJson] = useState(false);
  const [rowList, setRowList] = useState(() => rowListOf(value));
  const [json, setJson] = useState('');
  const [error, setError] = useState('');

  const report = (next, problem) => { setError(problem); onChange({ value: next, error: problem }); };
  const rowsApply = (next) => {
    setRowList(next);
    const filled = next.filter((row) => row.key.trim() !== '' || row.text !== '');
    const keyList = filled.map((row) => row.key.trim());
    const problem = keyList.some((key) => key === '') ? 'A value needs a name.' : new Set(keyList).size !== keyList.length ? 'A name is used twice.' : '';
    report(Object.fromEntries(filled.map((row) => [row.key.trim(), valueRead(row.text)])), problem);
  };
  const jsonApply = (next) => {
    setJson(next);
    try {
      const parsed = next.trim() === '' ? {} : JSON.parse(next);
      if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) report({}, 'The metadata is a JSON object: { "name": value }.');
      else report(parsed, '');
    } catch (failure) {
      report({}, failure.message);
    }
  };
  const modeSet = (next) => {
    if (next === null || next === isJson) return;
    // the other way of typing starts from what was typed so far, when it can be read
    const current = isJson ? (() => { try { return JSON.parse(json || '{}'); } catch { return null; } })() : Object.fromEntries(rowList.filter((row) => row.key.trim()).map((row) => [row.key.trim(), valueRead(row.text)]));
    if (current === null || typeof current !== 'object' || Array.isArray(current)) return;
    setIsJson(next);
    if (next) jsonApply(JSON.stringify(current, null, 2));
    else rowsApply(rowListOf(current));
  };

  return (
    <Box>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
        <Typography variant="subtitle2">{t('Metadata')}</Typography>
        <ToggleButtonGroup size="small" exclusive value={isJson} onChange={(event, next) => modeSet(next)} aria-label={t('How the metadata is typed')}>
          <ToggleButton value={false} sx={{ py: 0.125, px: 1, fontSize: 12, textTransform: 'none' }}>{t('Names and values')}</ToggleButton>
          <ToggleButton value sx={{ py: 0.125, px: 1, fontSize: 12, textTransform: 'none' }}>JSON</ToggleButton>
        </ToggleButtonGroup>
      </Stack>
      {isJson ? (
        <Box sx={{ height: 180, border: 1, borderColor: error ? 'error.main' : 'divider', borderRadius: 1.5, overflow: 'hidden' }}>
          <CodeEditor lang="text" label={t('Metadata')} value={json} onChange={jsonApply} />
        </Box>
      ) : (
        <Stack spacing={0.75}>
          {rowList.map((row, index) => (
            <Stack key={index} direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
              <TextField value={row.key} placeholder={t('name')} onChange={(event) => rowsApply(rowList.map((one, at) => (at === index ? { ...one, key: event.target.value } : one)))} slotProps={{ htmlInput: { 'aria-label': t('name') } }} sx={{ flex: '0 0 34%' }} />
              <TextField value={row.text} placeholder={t('value')} onChange={(event) => rowsApply(rowList.map((one, at) => (at === index ? { ...one, text: event.target.value } : one)))} slotProps={{ htmlInput: { 'aria-label': t('value') } }} />
              <IconButton size="small" aria-label={t('Remove')} onClick={() => rowsApply(rowList.filter((one, at) => at !== index))}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
            </Stack>
          ))}
          <Box><Button size="small" startIcon={<AddOutlined />} onClick={() => rowsApply([...rowList, { key: '', text: '' }])}>{t('Add a value')}</Button></Box>
        </Stack>
      )}
      <Typography variant="caption" color={error ? 'error' : 'text.secondary'} component="div" sx={{ mt: 0.75, minHeight: 18 }}>
        {error ? t(error) : t('Anything to keep with the query: a ticket, an owner, tags. A value that reads as a number, true, false, a list or an object is kept as one.')}
      </Typography>
    </Box>
  );
}

// ---------- a group

function GroupCreate({ onClose }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const placeholder = nameDefault('Group', store.sqlGroupList);
  return (
    <FormDialog title={t('New group')} lead={t('A group keeps queries together. A query is in one group, or in none.')} actionLabel={t('Make')} busyKey="sql-group-create" onClose={onClose}
      onAction={() => sqlStore.groupAct('sql-group-create', 'sql2fetchxml/group/create', { name: name.trim() || placeholder, description }, { go: (group) => group.path })}>
      <NameField value={name} onChange={setName} placeholder={placeholder} />
      <TextField label={t('Description')} value={description} onChange={(event) => setDescription(event.target.value)} multiline minRows={2} />
    </FormDialog>
  );
}

function GroupEdit({ id, onClose }) {
  const group = store.sqlGroupList.find((one) => one.id === id);
  const [name, setName] = useState(group?.name ?? '');
  const [description, setDescription] = useState(group?.description ?? '');
  if (!group) return null;
  return (
    <FormDialog title={t('Details of the group')} actionLabel={t('Save')} busyKey="sql-group-edit" isDisabled={!name.trim()} onClose={onClose}
      onAction={() => sqlStore.groupAct('sql-group-edit', 'sql2fetchxml/group/update', { id, name: name.trim(), description }, { success: 'Changed.' })}>
      <NameField value={name} onChange={setName} />
      <TextField label={t('Description')} value={description} onChange={(event) => setDescription(event.target.value)} multiline minRows={2} />
    </FormDialog>
  );
}

function GroupRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the group {name}', { name })} lead={t('The group goes; its queries stay, in no group.')} actionLabel={t('Remove')} actionColor="error" busyKey="sql-group-remove" onClose={onClose}
      onAction={() => sqlStore.groupAct('sql-group-remove', 'sql2fetchxml/group/remove', { id }, { success: 'Removed.', go: `${TOOL['sql2fetchxml'].root}/query` })} />
  );
}

export const sql2FetchXmlDialogs = {
  'sql-query-create': QueryCreate, 'sql-query-edit': QueryEdit, 'sql-query-remove': QueryRemove, 'sql-query-version': QueryVersion,
  'sql-group-create': GroupCreate, 'sql-group-edit': GroupEdit, 'sql-group-remove': GroupRemove,
};
