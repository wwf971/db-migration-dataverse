// The forms of the scopes (doc/dmt_core_scope.md#in-the-app), one level under the pages: items added
// from what was read (a tick list), items added by names typed or pasted, a scope imported (from another
// holder, or from a scope file: a questionnaire), an option set scope derived from a table scope, a scope removed. Gathered in
// scopeDialogs, which Dialog.jsx hands to the dialogs of the app; each is given the holder of the
// scope (the id of the database or of the check plan) and nothing else of where it stands.
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Checkbox from '@mui/material/Checkbox';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import { ActionButton, DataTable, FormDialog, KeyValue, SelectField, TwoLine } from '@wwf971/react-comp-misc/mui';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { isApp } from '../api.js';
import { base64Of, fileKindList, filterOpenList } from '../file/file-act.js';
import { PackLock } from '@wwf971/react-comp-misc/mui/PackLock.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { act } from '../view/dialog-act.js';
import { CHOICE_KIND_LABEL, CHOICE_KIND_LIST, SCOPE_COUNT_TEXT, SCOPE_FILTER_LIST, SCOPE_THING_LABEL, groupNameProblem, scopeEntryItemOf, scopeGroupNameList, scopeItemListParse, scopeRefText } from './scope-data.js';

// how the things ticked are written into the scope
const KEEP_LIST = [['both', 'Logical name, with the display name beside it'], ['logical', 'Logical name alone'], ['name', 'Display name alone']];
const itemOfEntry = (entry, keep) => (keep === 'logical' ? { logical: entry.logical } : keep === 'name' && entry.name ? { name: entry.name } : { logical: entry.logical, ...(entry.name ? { name: entry.name } : {}) });

// the group of the scope the items added are put into, beside being in the scope: none, or one of its groups
function useScopeGroupList(holder, id) {
  const [groupList, setGroupList] = useState([]);
  useEffect(() => { store.call('scope/get', { holder, id }).then((out) => setGroupList(out.scope.groupList ?? [])).catch(() => setGroupList([])); }, [holder, id]);
  return groupList;
}

function GroupIntoField({ groupList, value, onChange }) {
  if (groupList.length === 0) return null;
  return <SelectField label={t('Also put into the group')} value={value} onChange={onChange} emptyLabel={t('no group')} optionList={groupList.map((one) => ({ value: one.id, label: one.name }))} />;
}

// ---------- items added from what was read

function ScopeItemAdd({ holder, id, database = '', type, group: groupGiven = '', onClose }) {
  const [data, setData] = useState(null);
  const [valueList, setValueList] = useState([]);
  const [keep, setKeep] = useState('both');
  const [group, setGroup] = useState(groupGiven);
  useEffect(() => {
    Promise.all([store.call('scope/candidate/list', { holder, type, database }), store.call('scope/get', { holder, id, database })])
      .then(([candidate, scope]) => setData({ entryList: candidate.entryList, database: candidate.database, groupList: scope.scope.groupList ?? [],
        // what each item of the scope finds, with the groups it is in
        groupByLogical: new Map((scope.scope.itemList ?? []).flatMap((item) => (item.matchList ?? []).map((logical) => [logical, item.groupList ?? []]))) }))
      .catch((error) => setData({ error: error.message, entryList: [], groupList: [], groupByLogical: new Map() }));
  }, [holder, id, database, type]);
  // what the scope holds already is said, and not ticked again; into a group, what is in that group already
  const itemList = useMemo(() => (data?.entryList ?? []).map((entry) => {
    const item = scopeEntryItemOf(type, entry, t);
    const held = data.groupByLogical.get(entry.logical);
    if (!held) return item;
    if (group && !held.includes(group)) return { ...item, note: t('in the scope: not in this group yet') };
    return { ...item, isDisabled: true, note: t(group ? 'in this group already' : 'in the scope already') };
  }), [data, type, group]);
  const entryBy = useMemo(() => new Map((data?.entryList ?? []).map((entry) => [entry.logical, entry])), [data]);
  const isTable = type === 'table';
  return (
    <FormDialog title={t(isTable ? 'Add tables to the scope' : 'Add option sets to the scope')} width="md" busyKey="scope-item-add" isDisabled={!valueList.length} actionWhy={t('Tick at least one first.')} onClose={onClose}
      actionLabel={t(isTable ? 'Add {count} tables' : 'Add {count} option sets', { count: valueList.length })}
      lead={data?.database ? t(isTable
        ? 'The tables of {database}: every table whose name was listed, and those read with their columns. Tick those of concern.'
        : 'The option sets read of {database}: those of the option-set scan, and those of the tables read. Tick those of concern.', { database: data.database.name }) : ''}
      onAction={() => act('scope-item-add', () => store.call('scope/item/add', { holder, id, itemList: valueList.map((logical) => itemOfEntry(entryBy.get(logical), keep)), ...(group ? { groupList: [group] } : {}) }),
        { success: (out) => t('{count} items added.', { count: out.scope.addedCount }) })}>
      {data?.error && <Alert severity="error">{data.error}</Alert>}
      {!data ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography> : (
        <NameTickList itemList={itemList} valueList={valueList} onChange={setValueList} height={340} placeholder={isTable ? 'Find a table' : 'Find an option set'} filterList={SCOPE_FILTER_LIST[type]}
          empty={isTable ? 'No table was listed or read yet: run a scan on the page of the database.' : 'No option set was read yet: run the option-set scan on the page of the database.'}
          countText={(count, total) => t(isTable ? '{count} of {total} tables ticked' : '{count} of {total} option sets ticked', { count, total })} />
      )}
      <Stack direction="row" spacing={1.5}>
        <SelectField label={t('Written into the scope as')} value={keep} onChange={setKeep} optionList={KEEP_LIST.map(([value, label]) => ({ value, label: t(label) }))} />
        <GroupIntoField groupList={data?.groupList ?? []} value={group} onChange={(next) => { setGroup(next); setValueList([]); }} />
      </Stack>
    </FormDialog>
  );
}

// ---------- items added by names typed or pasted

function ScopeItemType({ holder, id, type, group: groupGiven = '', onClose }) {
  const [text, setText] = useState('');
  const [group, setGroup] = useState(groupGiven);
  const groupList = useScopeGroupList(holder, id);
  const parsed = useMemo(() => scopeItemListParse(text), [text]);
  const logicalCount = parsed.itemList.filter((one) => one.logical).length;
  return (
    <FormDialog title={t('Add items by their names')} width="sm" busyKey="scope-item-add" isDisabled={!parsed.itemList.length} actionWhy={t('Paste or type at least one name first.')} onClose={onClose}
      actionLabel={t('Add {count} items', { count: parsed.itemList.length })}
      lead={t('One name per line: a logical name (new_member), a display name (会員情報), or both on one line, set apart by a tab or a comma (a row copied from a sheet). A name need not be read yet: it is found once the database is read.')}
      onAction={() => act('scope-item-add', () => store.call('scope/item/add', { holder, id, itemList: parsed.itemList, ...(group ? { groupList: [group] } : {}) }), { success: (out) => t('{count} items added.', { count: out.scope.addedCount }) })}>
      <TextField autoFocus multiline minRows={9} maxRows={16} label={t(SCOPE_THING_LABEL[type] ?? 'Names')} value={text} onChange={(event) => setText(event.target.value)}
        placeholder={type === 'table' ? 'new_member\nnew_area\tエリア\n会員情報' : 'new_contactmethod\n連絡方法'} slotProps={{ inputLabel: { shrink: true } }} />
      {/* one line whatever is typed, so the form keeps its height */}
      <Typography variant="body2" color="text.secondary" sx={{ minHeight: 20 }}>
        {parsed.itemList.length ? t('{count} items: {logical} by logical name, {name} by display name alone', { count: parsed.itemList.length, logical: logicalCount, name: parsed.itemList.length - logicalCount }) : t('Nothing typed yet.')}
      </Typography>
      <GroupIntoField groupList={groupList} value={group} onChange={setGroup} />
    </FormDialog>
  );
}

// ---------- a scope imported: from another holder here, or from a scope file (doc/dmt_core_scope.md#a-scope-as-a-file).
// Where it comes from decides what is asked next: a questionnaire (StepDialog)

const SCOPE_TYPE_WORD = { table: 'Tables', choice: 'Option sets' };
const kindLabelOf = (kind) => fileKindList.list.find((one) => one.kind === kind)?.label ?? kind;

// a pack chosen: in the app by the dialog of the system (its path), in a browser by a field of files (its
// bytes); what it holds read (pack/inspect: its scopes, said taken into this holder; a scope file of a version
// before packs is a pack of one)
async function scopeFilePick(holder) {
  const inspect = (source) => store.call('pack/inspect', { ...source, toolList: store.toolList, holder });
  if (isApp()) {
    const picked = (await window.dmtApp.fileOpenPick({ title: t('Choose a pack holding a scope'), filterList: filterOpenList() })).data?.path;
    if (!picked) return null;
    return { path: picked, name: picked.split(/[\\/]/).pop(), seen: await inspect({ path: picked }) };
  }
  const file = await new Promise((resolve) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.zip,.yaml,.yml';
    input.onchange = () => resolve(input.files?.[0] ?? null);
    input.click();
  });
  if (!file) return null;
  const content = await base64Of(file);
  return { content, name: file.name, seen: await inspect({ content, name: file.name }) };
}

function ScopeImport({ holder, onClose }) {
  const [from, setFrom] = useState('holder');
  const [data, setData] = useState(null);
  const [chosen, setChosen] = useState('');
  const [file, setFile] = useState(null);
  const [fileError, setFileError] = useState('');
  const [name, setName] = useState('');
  useEffect(() => { store.call('scope/import/candidate/list', { holder }).then(setData).catch((error) => setData({ error: error.message, scopeList: [] })); }, [holder]);
  const rowList = data?.scopeList ?? [];
  const one = rowList.find((row) => `${row.holder}:${row.id}` === chosen);
  // the scopes the pack holds; of several, the one chosen
  const scopeList = (file?.seen?.entryList ?? []).filter((entry) => entry.type === 'resource' && entry.kind === 'scope');
  const [entry, setEntry] = useState('');
  const scope = scopeList.find((one) => one.id === entry) ?? scopeList[0] ?? null;
  const isScopeFile = Boolean(scope);
  const pick = () => store.run('scope-file-pick', async () => {
    setFileError('');
    try {
      const picked = await scopeFilePick(holder);
      if (picked) setFile(picked);
    } catch (error) {
      setFile(null);
      setFileError(error.message);
    }
  });
  // what is imported, as the last step says it
  const what = from === 'file' ? (isScopeFile ? { name: scope.name, type: scope.scope?.type, count: scope.scope?.itemCount, from: t('the file {file}', { file: file.name }) } : null)
    : one ? { name: one.name, type: one.type, count: one.itemCount, from: one.holderName } : null;
  const stepList = [
    { id: 'from', label: t('From where'), title: t('Where does the scope come from?'), isReady: true,
      body: <ChoiceCards value={from} onChange={setFrom} label={t('From where')} optionList={[
        { value: 'holder', label: t('A scope of a resource here'), description: t('Of a database into a migration check plan given that database, of a migration check plan into its database: copied, following nothing of it afterwards.') },
        { value: 'file', label: t('A pack holding a scope'), description: t('A scope handed on in a pack (Export… of a scope), wherever it was written: copied, saying the file it came from.') },
      ]} /> },
    from === 'holder' ? {
      id: 'scope', label: t('The scope'), title: t('Which scope?'), isReady: Boolean(one), why: t('Choose a scope first.'),
      body: (
        <>
          {data?.error && <Alert severity="error">{data.error}</Alert>}
          {!data ? <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography> : (
            <DataTable rowList={rowList} rowKey={(row) => `${row.holder}:${row.id}`} chosenKey={chosen} onRowClick={(row) => setChosen(`${row.holder}:${row.id}`)}
              empty="No scope to import: nothing this one has to do with holds a scope yet."
              columnList={[
                { key: 'name', title: 'Scope', render: (row) => <TwoLine main={row.name} sub={row.description} /> },
                { key: 'type', title: 'Of', isNoWrap: true, render: (row) => t(SCOPE_THING_LABEL[row.type] ?? row.type) },
                { key: 'itemCount', title: 'Items', isNum: true },
                { key: 'holderName', title: 'Kept under', isNoWrap: true },
              ]} />
          )}
        </>
      ) } : {
      id: 'file', label: t('The file'), title: t('Which pack?'), isReady: isScopeFile, why: file ? t('It holds no scope: choose a pack holding one.') : t('Choose a file first.'),
      lead: t('A scope handed on in a pack, by Export… of a scope here or elsewhere. Whatever held it there, it is copied into this one.'),
      body: (
        <Stack spacing={1.5}>
          <ActionButton icon={<FolderOpenOutlined />} busyKey="scope-file-pick" onClick={pick} sx={{ alignSelf: 'flex-start' }}>{file ? 'Choose another file…' : 'Choose a file…'}</ActionButton>
          {fileError && <Alert severity="error">{fileError}</Alert>}
          {file && <PackLock integrity={file.seen.integrity} />}
          {file && !isScopeFile && <Alert severity="warning">{t('{file} holds no scope.', { file: file.name })}</Alert>}
          {scopeList.length > 1 && (
            <SelectField label={t('The scope taken in')} value={scope?.id ?? ''} onChange={setEntry} optionList={scopeList.map((one) => ({ value: one.id, label: one.name }))} />
          )}
          {isScopeFile && (
            <KeyValue item={[
              ['File', file.name],
              ['Name', scope.name],
              ['Of', t(SCOPE_TYPE_WORD[scope.scope?.type] ?? scope.scope?.type ?? '')],
              ['Items', String(scope.scope?.itemCount ?? 0)],
              ['Groups', String(scope.scope?.groupCount ?? 0)],
              ['Held where it was written', scope.heldBy ? `${scope.heldBy.name} (${t(kindLabelOf(scope.heldBy.kind))})` : ''],
            ]} />
          )}
        </Stack>
      ) },
    { id: 'review', label: t('Review'), title: t('Import this scope?'), isReady: Boolean(what),
      lead: t('A copy, saying where it came from: what becomes of what it was taken from changes nothing of it.'),
      body: (
        <Stack spacing={2}>
          <KeyValue item={[
            ['From', what?.from ?? ''],
            ['Of', t(SCOPE_TYPE_WORD[what?.type] ?? what?.type ?? '')],
            ['Items', String(what?.count ?? 0)],
          ]} />
          <TextField label={t('Name')} value={name} onChange={(event) => setName(event.target.value)} placeholder={what?.name ?? t('its own name')} slotProps={{ inputLabel: { shrink: true } }} />
        </Stack>
      ) },
  ];
  const source = from === 'file' ? { ...(file?.path ? { path: file.path } : { content: file?.content, name: file?.name }), ...(scope ? { entry: scope.id } : {}) } : { holder: one?.holder, scope: one?.id };
  return (
    <StepDialog title={t('Import a scope')} stepList={stepList} finishLabel={t('Import')} busyKey="scope-import" onClose={onClose}
      onFinish={() => act('scope-import', () => store.call('scope/import', { holder, source, name: name.trim() }), { go: (out) => out.scope.path })} />
  );
}

// ---------- an option set scope derived from a table scope

function ScopeDerive({ holder, id, name, groupList: groupGiven = [], onClose }) {
  const [kind, setKind] = useState('both');
  const [database, setDatabase] = useState('');
  const [groupIdList, setGroupIdList] = useState(groupGiven);
  const [info, setInfo] = useState(null);
  useEffect(() => { store.call('scope/get', { holder, id }).then(setInfo).catch((error) => setInfo({ error: error.message })); }, [holder, id]);
  const databaseList = info?.databaseList ?? [];
  const against = database || (info?.database?.param ?? info?.database?.id ?? '');
  return (
    <FormDialog title={t('Derive an option set scope from {name}', { name: name ?? info?.scope?.name ?? '' })} busyKey="scope-derive" actionLabel={t('Derive')} isDisabled={!info || Boolean(info.error) || !against} actionWhy={t(!against ? 'There is no database to take its names from yet.' : info?.error ? 'It cannot be derived: see the error.' : 'Reading…')} onClose={onClose}
      lead={t('A new option set scope holding the option sets the columns of these tables use, as the database was read. It remembers what it was derived from, and is derived again from its page when the tables change.')}
      onAction={() => act('scope-derive', () => store.call('scope/derive', { holder, id, kind, database: against, groupList: groupIdList }), { go: (out) => out.scope.path, success: (out) => t(SCOPE_COUNT_TEXT.choice, { count: out.scope.itemCount }) })}>
      {info?.error && <Alert severity="error">{info.error}</Alert>}
      <SelectField label={t('Which option sets')} value={kind} onChange={setKind} optionList={CHOICE_KIND_LIST.map((value) => ({ value, label: t(CHOICE_KIND_LABEL[value]) }))} />
      {(info?.scope?.groupList ?? []).length > 0 && (
        <TextField select label={t('Of the tables of')} value={groupIdList} onChange={(event) => setGroupIdList(event.target.value)}
          slotProps={{ inputLabel: { shrink: true }, select: { multiple: true, displayEmpty: true,
            renderValue: (chosen) => (chosen.length ? scopeRefText(info.scope.name, scopeGroupNameList(info.scope, chosen)) : t('the whole scope')) } }}>
          {info.scope.groupList.map((group) => <MenuItem key={group.id} value={group.id} sx={{ py: 0.25 }}><Checkbox size="small" checked={groupIdList.includes(group.id)} sx={{ p: 0.5, mr: 0.5 }} />{group.name}</MenuItem>)}
        </TextField>
      )}
      {databaseList.length > 1 && <SelectField label={t('As read of')} value={against} onChange={setDatabase} optionList={databaseList.map((one) => ({ value: one.param ?? one.id, label: one.param ? `${one.param} · ${one.name}` : one.name }))} />}
      <Typography variant="body2" color="text.secondary">{t('Local: an option set of one column. Global: one that tables share. Only tables read with their columns say which option sets they use.')}</Typography>
    </FormDialog>
  );
}

// ---------- a scope removed

const ScopeRemove = observer(function ScopeRemove({ holder, id, name, back = '', onClose }) {
  return (
    <FormDialog title={t('Remove the scope {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="scope-remove" onClose={onClose}
      lead={t('Only the scope goes: the tables and option sets it names are left as they are. A scope a migration check plan takes its tables or option sets of concern from is not removed: choose another there first.')}
      onAction={() => act('scope-remove', () => store.call('scope/remove', { holder, id }), { go: back && store.path.includes(`/scope/${id}`) ? back : undefined })} />
  );
});

// ---------- a group of a scope: its name and what it is for; removing it

function ScopeGroup({ holder, id, group, onClose }) {
  const groupList = useScopeGroupList(holder, id);
  const found = groupList.find((one) => one.id === group);
  const [form, setForm] = useState(null);
  useEffect(() => { if (found && !form) setForm({ name: found.name, description: found.description ?? '' }); }, [found, form]);
  const problem = form ? groupNameProblem(form.name, groupList, group) : '';
  return (
    <FormDialog title={t('Group {name}', { name: found?.name ?? '' })} busyKey="scope-group" actionLabel={t('Save')} isDisabled={!form || Boolean(problem)} actionWhy={problem ? t(problem) : t('Reading…')} onClose={onClose}
      lead={t('A group is a subset of the items of its scope, with a name: a way of sorting what is of concern. What names the scope may name the group alone, or several groups together.')}
      onAction={() => act('scope-group', () => store.call('scope/group/update', { holder, id, group, name: form.name.trim(), description: form.description }), { success: 'Saved.' })}>
      <TextField autoFocus label={t('Name')} value={form?.name ?? ''} onChange={(event) => setForm({ ...form, name: event.target.value })} error={Boolean(form && problem)}
        helperText={form && problem ? t(problem) : t('Its own in the scope, without : { } ,')} slotProps={{ inputLabel: { shrink: true } }} />
      <TextField label={t('What it is for')} value={form?.description ?? ''} onChange={(event) => setForm({ ...form, description: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
    </FormDialog>
  );
}

function ScopeGroupRemove({ holder, id, group, name, onClose }) {
  return (
    <FormDialog title={t('Remove the group {name}?', { name: name ?? group })} actionLabel={t('Remove')} actionColor="error" busyKey="scope-group-remove" onClose={onClose}
      lead={t('Only the group goes: its items stay in the scope, and in their other groups. A group something names (the tables of concern of a migration check plan) is not removed: choose another there first.')}
      onAction={() => act('scope-group-remove', () => store.call('scope/group/remove', { holder, id, group }))} />
  );
}

export const scopeDialogs = { 'scope-group': ScopeGroup, 'scope-group-remove': ScopeGroupRemove, 'scope-item-add': ScopeItemAdd, 'scope-item-type': ScopeItemType, 'scope-import': ScopeImport, 'scope-derive': ScopeDerive, 'scope-remove': ScopeRemove };
