// The forms of the tool SQL to FetchXML (doc/s2f_impl_ui.md), each a dialog
// over the page as every form of the app is (Dialog.jsx): what is said of a query (name, description,
// group, metadata), its versions; the version of a T-SQL text a text is taken from; what is said of a
// T-SQL text, a version of it removed; a group. A query, a T-SQL text and a group are made without a
// form: at once, with a name of their own, on their page (sql2fetchxml-store.js queryNew, tsqlNew, groupNew).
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
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import { CodeEditor } from '@wwf971/react-comp-misc/mui/CodeEditor.jsx';
import { NameField, nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { ActionButton, DataTable, DetailDialog, FormDialog, SelectField, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { isScratch, sqlStore } from '../sql2fetchxml-store.js';
import { store } from '../store.js';
import { TOOL } from '../tool.js';

// ---------- the group of a query: one there is, none, or a new one made with the query

const GROUP_NEW = 'group-new';

// the group chosen, as the form holds it: { choice: '' (none) | a group id | GROUP_NEW, name }; the
// name is of a new group. The field of the name stands beside the choice, so choosing a new group
// adds nothing below it. target: what the query is written as: a group is of one conversion, and
// holds the queries written as it
function GroupField({ value, onChange, target }) {
  const placeholder = nameDefault('Group', store.sqlGroupList);
  const optionList = [...store.sqlGroupList.filter((one) => one.target === target).map((one) => ({ value: one.id, label: one.name })), { value: GROUP_NEW, label: t('New group…') }];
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
const groupOfField = (value, target) => (value.choice === GROUP_NEW ? { name: value.name.trim() || nameDefault('Group', store.sqlGroupList), target } : value.choice || null);

// ---------- a query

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
      onAction={() => sqlStore.queryUpdate(id, { name: name.trim(), description, metadata: metadata.value }, groupOfField(group, query.target ?? 'fetchxml'))}>
      <NameField value={name} onChange={setName} />
      <TextField label={t('Description')} value={description} onChange={(event) => setDescription(event.target.value)} multiline minRows={2} />
      <GroupField value={group} onChange={setGroup} target={query.target ?? 'fetchxml'} />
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
    if (shownId) store.call('sql2fetchxml/query/get', { id, version: shownId }).then((one) => { if (isCurrent) setText({ version: shownId, sql: one.sql }); }).catch((error) => store.errorNote(error));
    return () => { isCurrent = false; };
  }, [id, shownId]);
  if (!query) return null;
  const version = query.versionList.find((one) => one.versionId === chosen);
  const removeReason = !version ? '' : version.isHead ? 'The text of the query is this version: make another one its text first.' : query.versionList.length === 1 ? 'The only version of a query cannot be removed.' : '';
  // a query taking its text from a T-SQL text has none of its own versions as its text
  const headReason = query.isFrozen ? 'The query takes its text from a T-SQL text: let it go first to make one of its own versions its text.' : '';
  const run = async (api) => { if (await sqlStore.versionAct(id, api, chosen)) setChosen(''); };
  return (
    <DetailDialog title={t('Versions of {name}', { name: query.name })} width="md" onClose={onClose}
      headerActions={<>
        <ActionButton variant="contained" busyKey="sql-version-head" disabled={!version || version.isHead || Boolean(headReason)} disabledWhy={t(!version ? 'Choose a version first.' : version.isHead ? 'It is the text of the query already.' : headReason)} onClick={() => run('sql2fetchxml/query/head/set')}>Make it the text of the query</ActionButton>
        <ActionButton color="error" busyKey="sql-version-remove" disabled={!version || Boolean(removeReason)} disabledWhy={t(!version ? 'Choose a version first.' : removeReason)} onClick={() => run('sql2fetchxml/query/version/remove')}>Remove the version</ActionButton>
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
        <Typography variant="caption" color="text.secondary" component="div" noWrap sx={{ mt: 1, minHeight: 20 }}>{!version ? t(headReason || 'Choose a version in the table to read it, to make it the text of the query, or to remove it.') : t(removeReason || headReason || 'This version can be made the text of the query, or removed.')}</Typography>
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
  const isTsql = store.sqlGroupList.find((one) => one.id === id)?.target === 'tsql';
  return (
    <FormDialog title={t('Remove the group {name}', { name })} lead={t(isTsql ? 'The group goes; its T-SQL texts stay, in no group.' : 'The group goes; its queries stay, in no group.')} actionLabel={t('Remove')} actionColor="error" busyKey="sql-group-remove" onClose={onClose}
      onAction={() => {
        const group = store.sqlGroupList.find((one) => one.id === id);
        // from its own page, the reader goes to the conversion it was of; from anywhere else they stay
        const isShown = store.path === group?.path;
        return sqlStore.groupAct('sql-group-remove', 'sql2fetchxml/group/remove', { id }, { success: 'Removed.', go: isShown ? `${TOOL['sql2fetchxml'].root}/${group?.target ?? 'fetchxml'}` : null });
      }} />
  );
}

// ---------- the T-SQL texts (doc/s2f_impl_tsql.md)

// Where a text comes from: a version of a T-SQL text, chosen here; the text is then that version,
// frozen. The texts stand as their tree (groups as folders), the versions of the one chosen beside it,
// the text of the version chosen under them. The text written here can also be kept as a new T-SQL
// text instead, the text bound to its version 1
function SourcePick({ draftKey, onClose }) {
  const draft = sqlStore.draftById[draftKey];
  const [tsqlId, setTsqlId] = useState(draft?.source?.tsql ?? store.sqlTsqlList[0]?.id ?? '');
  const [tsql, setTsql] = useState(null);
  const [version, setVersion] = useState(draft?.source?.version ?? '');
  const [text, setText] = useState({ version: '', sql: '' });
  useEffect(() => {
    let isCurrent = true;
    if (tsqlId) store.call('sql2fetchxml/tsql/get', { id: tsqlId }).then((one) => { if (isCurrent) { setTsql(one); setVersion((old) => (one.versionList.some((row) => row.versionId === old) ? old : one.versionHead)); } }).catch((error) => store.errorNote(error));
    return () => { isCurrent = false; };
  }, [tsqlId]);
  useEffect(() => {
    let isCurrent = true;
    if (tsqlId && version) store.call('sql2fetchxml/tsql/get', { id: tsqlId, version }).then((one) => { if (isCurrent) setText({ version, sql: one.sql }); }).catch(() => {});
    return () => { isCurrent = false; };
  }, [tsqlId, version]);
  if (!draft) return null;
  const itemList = [
    ...store.sqlGroupList.filter((one) => one.target === 'tsql').map((one) => ({ id: `group:${one.id}`, parentId: null, name: one.name, isFolder: true })),
    ...store.sqlTsqlList.map((one) => ({ id: one.id, parentId: one.group ? `group:${one.group}` : null, name: one.name, text: `v${one.headNumber}` })),
  ];
  const chosen = tsql?.versionList.find((one) => one.versionId === version);
  const isSame = draft.source?.tsql === tsqlId && draft.source?.version === version;
  const keepNew = () => (isScratch(draftKey)
    ? store.run(`sql-source:${draftKey}`, async () => { const made = await store.call('sql2fetchxml/tsql/create', { sql: draft.sql }); await store.refresh(); await sqlStore.sourceSet(draftKey, made.id, made.versionHead); })
    : sqlStore.tsqlFromQuery(draftKey));
  return (
    <DetailDialog title={t('Take the text from a T-SQL text')} width="md" onClose={onClose}
      lead={t('The text becomes the version chosen, frozen here: it is read, not typed. A later version of the T-SQL text changes nothing here until it is taken instead.')}
      headerActions={<>
        <ActionButton variant="contained" icon={<LockOutlined />} busyKey={`sql-source:${draftKey}`} disabled={!chosen || isSame} disabledWhy={t(!chosen ? 'Choose a T-SQL text first.' : 'It takes its text from that one already.')} onClick={() => sqlStore.sourceSet(draftKey, tsqlId, version)}>
          {chosen ? t('Take v{number}', { number: chosen.number }) : t('Take a version')}
        </ActionButton>
        {!draft.source && (
          <ActionButton icon={<ArticleOutlined />} busyKey={`sql-source:${draftKey}`} disabled={!draft.sql.trim()} disabledWhy={t('Write a text first.')} onClick={keepNew}>{t('Keep the text written here as a new T-SQL text')}</ActionButton>
        )}
      </>}>
      <Stack direction="row" spacing={1.5} sx={{ flex: 'none', height: 230 }}>
        <Box sx={{ width: 240, flex: 'none', overflowY: 'auto', border: 1, borderColor: 'divider', borderRadius: 1.5, p: 0.5 }}>
          <TreeView label="The T-SQL texts" title={t('T-SQL texts')} itemList={itemList} selectedId={tsqlId} isSearchable searchPlaceholder="Search the texts" empty="No T-SQL text is kept yet."
            onOpen={(item) => setTsqlId(item.id)} textOf={(item) => item.text ?? ''} />
        </Box>
        <Box sx={{ flex: 1, minWidth: 0, overflowY: 'auto', border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
          <DataTable rowList={tsql?.versionList ?? []} rowKey={(row) => row.versionId} chosenKey={version} onRowClick={(row) => setVersion(row.versionId)} empty="Choose a T-SQL text at the left."
            columnList={[
              { key: 'number', title: 'Version', isNoWrap: true, render: (row) => `v${row.number}` },
              { key: 'isHead', title: '', isNoWrap: true, render: (row) => (row.isHead ? <StatusChip label="current" color="primary" /> : '') },
              { key: 'time', title: 'Saved', isNoWrap: true, render: (row) => timeShort(row.time) },
              { key: 'note', title: 'Note', render: (row) => (row.note === 'made' ? t('made') : row.note) },
              { key: 'useList', title: 'Uses', isNum: true, render: (row) => row.useList.length },
            ]} />
        </Box>
      </Stack>
      <Box sx={{ flex: 1, minHeight: 160, display: 'flex', flexDirection: 'column' }}>
        <Typography variant="subtitle2" sx={{ mb: 0.75, flex: 'none' }}>{chosen ? t('Text of v{number} of {name}', { number: chosen.number, name: tsql.name }) : t('Text of the version')}</Typography>
        <Box sx={{ flex: 1, minHeight: 0, border: 1, borderColor: 'divider', borderRadius: 1.5, overflow: 'hidden' }}>
          <CodeEditor lang="sql" label={t('Text of the version')} value={text.version === version ? text.sql : ''} isReadOnly />
        </Box>
      </Box>
    </DetailDialog>
  );
}

// what is said of a T-SQL text as a whole: none of it is a version
function TsqlEdit({ id, onClose }) {
  const tsql = sqlStore.tsqlById[id] ?? store.sqlTsqlList.find((one) => one.id === id);
  const [name, setName] = useState(tsql?.name ?? '');
  const [description, setDescription] = useState(tsql?.description ?? '');
  const [group, setGroup] = useState(tsql?.group ?? '');
  if (!tsql) return null;
  const optionList = store.sqlGroupList.filter((one) => one.target === 'tsql').map((one) => ({ value: one.id, label: one.name }));
  return (
    <FormDialog title={t('Details of the T-SQL text')} lead={t('What is said of the text as a whole. Its text is changed on its page, saved in its version or as a new one.')} actionLabel={t('Save')} busyKey="tsql-edit"
      isDisabled={!name.trim()} onClose={onClose} onAction={() => sqlStore.tsqlUpdate(id, { name: name.trim(), description, group: group || null })}>
      <NameField value={name} onChange={setName} />
      <TextField label={t('Description')} value={description} onChange={(event) => setDescription(event.target.value)} multiline minRows={2} />
      <SelectField label={t('Group')} value={group} onChange={setGroup} optionList={optionList} emptyLabel={t('In no group')} />
    </FormDialog>
  );
}

function TsqlRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the T-SQL text {name}', { name })} lead={t('The text leaves the list with every one of its versions. No query is bound to any of them.')} actionLabel={t('Remove')} actionColor="error" busyKey="tsql-remove"
      onClose={onClose} onAction={() => sqlStore.tsqlRemove(id)} />
  );
}

function TsqlVersionRemove({ id, version, number, name, onClose }) {
  return (
    <FormDialog title={t('Remove version {number} of {name}', { number, name })} lead={t('The version goes for good; its number is never given again. No query is bound to it.')} actionLabel={t('Remove')} actionColor="error"
      busyKey="tsql-version-remove" onClose={onClose}
      onAction={async () => { const tsql = await sqlStore.tsqlVersionAct(id, 'sql2fetchxml/tsql/version/remove', version); if (tsql) { store.dialogClose(); store.go(tsql.path); } }} />
  );
}

export const sql2FetchXmlDialogs = {
  'sql-query-edit': QueryEdit, 'sql-query-remove': QueryRemove, 'sql-query-version': QueryVersion,
  'sql-group-edit': GroupEdit, 'sql-group-remove': GroupRemove,
  'sql-source-pick': SourcePick, 'sql-tsql-edit': TsqlEdit, 'sql-tsql-remove': TsqlRemove, 'sql-tsql-version-remove': TsqlVersionRemove,
};
