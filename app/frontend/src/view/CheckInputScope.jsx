// A scope of Migration check input (doc/chk_impl_input_ui.md#a-scope): a set of tables, or of option sets,
// named by logical name, display name or both, with groups as subsets of it. What a side of a plan names
// to say what is of concern. Its items are typed, or ticked among the names of a database of this tool.
import { observer } from 'mobx-react-lite';
import { useEffect, useState } from 'react';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import PlaylistAddCheckOutlined from '@mui/icons-material/PlaylistAddCheckOutlined';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { ActionButton, DataTable, FormDialog, Page, RowActions, Section, SelectField, StatusChip } from '@wwf971/react-comp-misc/mui';
import { CheckList } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { ChoiceCards } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { InputPageAction, InputPageState, ProblemLines, UsedBySection, useInputDetail } from './CheckInputPiece.jsx';
import { INPUT_SAVE_KEY, inputResourceNew, inputUpdate } from './check-input-act.js';
import { SCOPE_TYPE_LABEL, inputNameOf, inputPath } from './check-input-data.js';

const SCOPE_TYPE_WHAT = { table: 'The tables of concern: named by their logical name, their display name, or both.', choice: 'The option sets of concern, by name.' };
const itemKeyOf = (item) => `${item.logical ?? ''}|${item.name ?? ''}`;
const idNew = () => `g${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;

export const CheckInputScopeDetail = observer(function CheckInputScopeDetail({ id }) {
  const detail = useInputDetail('scope', id);
  if (!detail || detail.error) return <InputPageState kind="scope" id={id} detail={detail} />;
  const scope = detail.resource;
  const groupName = Object.fromEntries((scope.groupList ?? []).map((one) => [one.id, one.name]));
  const open = (name, param = {}) => store.dialogOpen(name, { id, ...param });
  const itemListSet = (next, success) => inputUpdate('scope', id, { itemList: next }, { success, isDialogKept: true });
  return (
    <Page kind="input-scope" path={inputPath('scope', id)} title={inputNameOf({ ...scope, nameShown: detail.nameShown }, t)} badge={<StatusChip label={SCOPE_TYPE_LABEL[scope.type]} />}
      lead={scope.description || t(SCOPE_TYPE_WHAT[scope.type])} action={<InputPageAction detail={detail} />}>
      <Section title={t(scope.type === 'table' ? 'Tables' : 'Option sets')}
        action={<>
          <ActionButton icon={<TuneOutlined />} onClick={() => open('check-input-scope-edit')}>{t('Name, description…')}</ActionButton>
          <ActionButton icon={<PlaylistAddCheckOutlined />} disabled={!store.databaseList.length} disabledWhy={t('No database in this tool yet: import one on its landing page, or type the names.')} onClick={() => open('check-input-scope-pick')}>{t('Tick names of a database…')}</ActionButton>
          <ActionButton icon={<AddOutlined />} variant="contained" onClick={() => open('check-input-scope-item')}>{t('Add names…')}</ActionButton>
        </>}>
        <ProblemLines problemList={detail.problemList} />
        <DataTable tableId="check-input-item" rowList={scope.itemList ?? []} rowKey={itemKeyOf} onRowClick={(row) => open('check-input-scope-item', { itemKey: itemKeyOf(row) })} empty="It names nothing yet."
          columnList={[
            { key: 'logical', title: 'Logical name', render: (row) => row.logical ?? '' },
            { key: 'name', title: 'Display name', render: (row) => row.name ?? '' },
            { key: 'group', title: 'Groups', render: (row) => <Stack direction="row" spacing={0.5} useFlexGap sx={{ flexWrap: 'wrap' }}>{(row.groupList ?? []).map((gid) => <Chip key={gid} size="small" label={groupName[gid] ?? gid} />)}</Stack> },
            { key: 'out', title: '', isTight: true, render: (row) => (
              <RowActions slotList={[{ key: 'out', node: (
                <Tooltip title={t('Take it out of the scope')} disableInteractive>
                  <IconButton size="small" aria-label={t('Take it out of the scope')} onClick={() => itemListSet(scope.itemList.filter((one) => itemKeyOf(one) !== itemKeyOf(row)), 'Taken out.')}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
                </Tooltip>
              ) }]} />
            ) },
          ]} />
      </Section>
      <Section title={t('Groups')} lead={t('A group is a subset of the items: what names the scope may name the whole of it, or some of its groups.')}
        action={<ActionButton icon={<AddOutlined />} onClick={() => open('check-input-scope-group')}>{t('New group…')}</ActionButton>}>
        <DataTable rowList={scope.groupList ?? []} rowKey={(row) => row.id} onRowClick={(row) => open('check-input-scope-group', { group: row.id })} empty="No group: the scope is named whole."
          columnList={[
            { key: 'name', title: 'Group', isNoWrap: true },
            { key: 'description', title: 'Description', render: (row) => row.description ?? '' },
            { key: 'count', title: 'Items', isNum: true, render: (row) => (scope.itemList ?? []).filter((one) => (one.groupList ?? []).includes(row.id)).length },
          ]} />
      </Section>
      <UsedBySection usedByList={detail.usedByList} />
    </Page>
  );
});

// ---------- forms

function useScope(id) {
  const [scope, setScope] = useState(null);
  useEffect(() => { store.call('check-input/resource/get', { kind: 'scope', id }).then((out) => setScope(out.resource)).catch((error) => { store.errorNote(error, { action: 'check-input-scope-read' }); store.dialogClose(); }); }, [id]);
  return scope;
}

// a new scope: what it is a set of is asked first (it is never changed afterwards), then it is made and shown
function ScopeNew({ onClose }) {
  const [type, setType] = useState('table');
  return (
    <FormDialog title={t('New scope')} actionLabel={t('Make it')} busyKey="check-input-create" onAction={() => inputResourceNew('scope', { type })} onClose={onClose} lead={t('What is it a set of? A scope keeps what it was made as.')}>
      <ChoiceCards label={t('What it is a set of')} value={type} onChange={setType} columnCount={2}
        optionList={['table', 'choice'].map((one) => ({ value: one, label: t(SCOPE_TYPE_LABEL[one]), description: t(SCOPE_TYPE_WHAT[one]), icon: <TableChartOutlined /> }))} />
    </FormDialog>
  );
}

function ScopeEdit({ id, onClose }) {
  const scope = useScope(id);
  const [form, setForm] = useState(null);
  useEffect(() => { if (scope && !form) setForm({ name: scope.name ?? '', description: scope.description ?? '', note: scope.note ?? '' }); }, [scope, form]);
  if (!form) return null;
  return (
    <FormDialog title={t('Name and description')} actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} isDisabled={!form.name.trim()} actionWhy={t('A scope has a name.')} onClose={onClose}
      onAction={() => inputUpdate('scope', id, { name: form.name.trim(), description: form.description || null, note: form.note || null })}>
      <TextField autoFocus label={t('Name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
      <TextField label={t('Description')} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} multiline minRows={2} />
      <TextField label={t('Note')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} multiline minRows={2} />
    </FormDialog>
  );
}

// the lines typed as items: a logical name, then (after a comma or a tab) a display name; a line that is no
// logical name is a display name alone
const LOGICAL = /^[A-Za-z_][A-Za-z0-9_]*$/;
function itemListOfText(text) {
  return String(text ?? '').split(/\r?\n/).map((line) => line.trim()).filter(Boolean).map((line) => {
    const [first, ...rest] = line.split(/[\t,]/).map((part) => part.trim());
    const name = rest.join(', ').trim();
    if (LOGICAL.test(first)) return { logical: first, ...(name ? { name } : {}) };
    return { name: line };
  });
}

// names added by typing them (itemKey not given), or one item changed (its names, the groups it is in)
function ScopeItem({ id, itemKey = '', onClose }) {
  const scope = useScope(id);
  const [text, setText] = useState('');
  const [form, setForm] = useState(null);
  const [groupList, setGroupList] = useState([]);
  const existing = scope?.itemList?.find((one) => itemKeyOf(one) === itemKey) ?? null;
  useEffect(() => { if (existing && !form) { setForm({ logical: existing.logical ?? '', name: existing.name ?? '' }); setGroupList(existing.groupList ?? []); } }, [existing, form]);
  if (!scope || (itemKey && !form)) return null;
  const groupOptionList = (scope.groupList ?? []).map((one) => ({ value: one.id, label: one.name }));
  const typedList = itemKey ? [] : itemListOfText(text);
  const has = new Set((scope.itemList ?? []).map(itemKeyOf));
  const addedList = typedList.filter((one, index) => !has.has(itemKeyOf(one)) && typedList.findIndex((other) => itemKeyOf(other) === itemKeyOf(one)) === index);
  const isOpen = itemKey ? !(form.logical.trim() || form.name.trim()) : addedList.length === 0;
  const save = () => {
    const withGroup = (one) => ({ ...one, ...(groupList.length ? { groupList } : {}) });
    const next = itemKey
      ? scope.itemList.map((one) => (itemKeyOf(one) === itemKey ? withGroup({ ...(form.logical.trim() ? { logical: form.logical.trim() } : {}), ...(form.name.trim() ? { name: form.name.trim() } : {}) }) : one))
      : [...scope.itemList, ...addedList.map(withGroup)];
    return inputUpdate('scope', id, { itemList: next }, { success: itemKey ? 'Saved.' : t('{count} added', { count: addedList.length }) });
  };
  return (
    <FormDialog title={t(itemKey ? 'An item of the scope' : 'Add names')} width="md" actionLabel={t(itemKey ? 'Save' : 'Add')} busyKey={INPUT_SAVE_KEY} isDisabled={isOpen}
      actionWhy={t(itemKey ? 'An item names a logical name, a display name, or both.' : 'Type at least one name the scope does not hold yet.')} onAction={save} onClose={onClose}
      lead={itemKey ? '' : t('One a line: a logical name, and after a comma its display name if wanted. A line that is no logical name is taken as a display name alone.')}>
      {itemKey ? (
        <>
          <TextField label={t('Logical name')} value={form.logical} onChange={(event) => setForm({ ...form, logical: event.target.value })} slotProps={{ inputLabel: { shrink: true }, htmlInput: { spellCheck: false } }} />
          <TextField label={t('Display name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
        </>
      ) : (
        <>
          <TextField multiline minRows={6} maxRows={14} label={t('Names')} value={text} onChange={(event) => setText(event.target.value)} placeholder={'new_member, 会員\nnew_property'} slotProps={{ inputLabel: { shrink: true }, htmlInput: { spellCheck: false } }} />
          <Typography variant="body2" color="text.secondary" sx={{ minHeight: 20, fontVariantNumeric: 'tabular-nums' }}>
            {typedList.length ? t('{added} to add, {known} in the scope already', { added: addedList.length, known: typedList.length - addedList.length }) : ''}
          </Typography>
        </>
      )}
      {groupOptionList.length > 0 && (
        <>
          <Typography variant="subtitle2">{t('In the groups')}</Typography>
          <CheckList optionList={groupOptionList} valueList={groupList} onChange={setGroupList} empty="" />
        </>
      )}
    </FormDialog>
  );
}

// names ticked among those of a database of this tool: its tables as listed last, or its option sets as read
const ScopePick = observer(function ScopePick({ id, onClose }) {
  const scope = useScope(id);
  const databaseList = store.listShown(store.databaseList);
  const [database, setDatabase] = useState(databaseList[0]?.id ?? '');
  const [found, setFound] = useState(null);
  const [chosenList, setChosenList] = useState([]);
  useEffect(() => {
    if (!scope || !database) return undefined;
    let isCurrent = true;
    setFound(null);
    setChosenList([]);
    const reading = scope.type === 'table'
      ? store.call('database/table/list', { id: database, isRead: false }).then((out) => (out.tableList ?? []).map((one) => ({ logical: one.logical, name: one.name ?? '' })))
      : store.call('database/choice/list', { id: database }).then((out) => (out.choiceList ?? []).map((one) => ({ logical: one.name, name: one.displayName ?? '' })));
    reading.then((list) => { if (isCurrent) setFound(list); }).catch((error) => { if (isCurrent) setFound({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [scope, database]);
  if (!scope) return null;
  const has = new Set((scope.itemList ?? []).map((one) => one.logical).filter(Boolean));
  const itemList = Array.isArray(found) ? found.map((one) => ({ id: one.logical, name: one.name || one.logical, sub: one.logical, isDisabled: has.has(one.logical), note: has.has(one.logical) ? t('in the scope already') : '' })) : [];
  return (
    <FormDialog title={t('Tick names of a database')} width="md" actionLabel={t('Add {count}', { count: chosenList.length })} busyKey={INPUT_SAVE_KEY} isDisabled={!chosenList.length} actionWhy={t('Tick the names to add.')} onClose={onClose}
      lead={t('The names are copied into the scope: it follows nothing of the database afterwards.')}
      onAction={() => inputUpdate('scope', id, { itemList: [...scope.itemList, ...found.filter((one) => chosenList.includes(one.logical)).map((one) => ({ logical: one.logical, ...(one.name ? { name: one.name } : {}) }))] }, { success: t('{count} added', { count: chosenList.length }) })}>
      <SelectField label={t('Database')} value={database} onChange={setDatabase} optionList={databaseList.map((one) => ({ value: one.id, label: one.name }))} />
      {found?.error ? <Typography variant="body2" color="warning.main">{found.error}</Typography>
        : <NameTickList itemList={itemList} valueList={chosenList} onChange={setChosenList} height={320} empty={found ? (scope.type === 'table' ? 'Its table names are not listed yet: open the database and scan them.' : 'No option set was read from it yet.') : 'Reading…'} />}
    </FormDialog>
  );
});

// a group made (group not given) or changed: its name, its description; removed, it takes nothing out of the scope
function ScopeGroup({ id, group = '', onClose }) {
  const scope = useScope(id);
  const [form, setForm] = useState(null);
  const existing = scope?.groupList?.find((one) => one.id === group) ?? null;
  useEffect(() => { if (scope && !form) setForm({ name: existing?.name ?? '', description: existing?.description ?? '' }); }, [scope, existing, form]);
  if (!form) return null;
  const name = form.name.trim();
  const problem = !name ? t('A group has a name.') : name.toLowerCase() === 'all' || /[:{},]/.test(name) ? t('The name of a group is never "all", and holds none of : { } ,')
    : scope.groupList.some((one) => one.id !== group && one.name.toLowerCase() === name.toLowerCase()) ? t('Another group of the scope has this name.') : '';
  const written = { name, ...(form.description ? { description: form.description } : {}) };
  const remove = () => inputUpdate('scope', id, { groupList: scope.groupList.filter((one) => one.id !== group),
    itemList: scope.itemList.map((one) => ({ ...one, groupList: (one.groupList ?? []).filter((gid) => gid !== group) })) }, { success: 'Removed.' });
  return (
    <FormDialog title={t(existing ? 'A group of the scope' : 'New group')} actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} isDisabled={Boolean(problem)} actionWhy={problem} onClose={onClose}
      onAction={() => inputUpdate('scope', id, { groupList: existing ? scope.groupList.map((one) => (one.id === group ? { ...one, ...written, id: group } : one)) : [...scope.groupList, { id: idNew(), ...written }] })}>
      <TextField autoFocus label={t('Name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
      <TextField label={t('Description')} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} multiline minRows={2} />
      <Typography variant="body2" color="warning.main" sx={{ minHeight: 20 }}>{form.name ? problem : ''}</Typography>
      {existing && <Stack direction="row"><ActionButton color="error" icon={<DeleteOutline />} busyKey={INPUT_SAVE_KEY} onClick={remove}>{t('Remove the group')}</ActionButton></Stack>}
    </FormDialog>
  );
}

export const checkInputScopeDialogs = { 'check-input-scope-new': ScopeNew, 'check-input-scope-edit': ScopeEdit, 'check-input-scope-item': ScopeItem, 'check-input-scope-pick': ScopePick, 'check-input-scope-group': ScopeGroup };
