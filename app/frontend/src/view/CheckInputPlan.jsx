// A single migration check plan of Migration check input (doc/chk_impl_input_ui.md#a-plan): the names of its
// two sides, its options, and its actions in the order they run. **Its actions are resources of their own**:
// the plan names them (by id, with the name each had), so one action stands in several plans and a plan is put
// together from what is there. A reference that finds nothing is said, never an error: the rest goes on.
//
// The forms of its basics, its options and its scopes serve a versioned plan too (CheckInputVersionedPlan.jsx):
// opened with { id, kind }, they read and write the plan of that kind (a versioned plan: its latest version).
import { observer } from 'mobx-react-lite';
import { useEffect, useState } from 'react';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloudOutlined from '@mui/icons-material/CloudOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import FilterAltOutlined from '@mui/icons-material/FilterAltOutlined';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import RemoveCircleOutline from '@mui/icons-material/RemoveCircleOutline';
import StorageOutlined from '@mui/icons-material/StorageOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import { ActionButton, FormDialog, KeyValue, Page, RowActions, Section, SelectField, StatusChip, TwoLine } from '@wwf971/react-comp-misc/mui';
import { FactTile, FactTileGrid } from '@wwf971/react-comp-misc/mui/FactTile.jsx';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { InputName, InputPageAction, InputPageState, ProblemChip, ProblemLines, useInputDetail } from './CheckInputPiece.jsx';
import { INPUT_SAVE_KEY, inputResourceNew, inputUpdate } from './check-input-act.js';
import { CHECK_LABEL, PLAN_OPTION_LIST, SCOPE_TYPE_LABEL, SIDE_LABEL, SIDE_LIST, inputIdentifyText, inputNameOf, inputPath, problemListOfPart } from './check-input-data.js';

const SIDE_ICON = { source: <StorageOutlined />, target: <CloudOutlined /> };
const NONE = '';

// the scopes a side of a plan names, in a line
export const scopeLineOf = (plan, side) => ['table', 'choice'].map((type) => (plan.scope?.[side]?.[type] ? `${t(SCOPE_TYPE_LABEL[type])}: ${plan.scope[side][type].name || plan.scope[side][type].id}` : '')).filter(Boolean).join(' · ');

export const CheckInputPlanDetail = observer(function CheckInputPlanDetail({ id }) {
  const detail = useInputDetail('plan', id);
  if (!detail || detail.error) return <InputPageState kind="plan" id={id} detail={detail} />;
  const plan = detail.resource;
  const { problemList } = detail;
  const open = (name, param = {}) => store.dialogOpen(name, { id, ...param });
  // the actions as the plan names them: each found here (its summary) or not (the name it had)
  const actionRowList = (plan.actionList ?? []).map((ref, index) => {
    const named = detail.namedList.find((one) => one.kind === 'action' && one.id === ref.id);
    return { ...ref, index, isFound: Boolean(named?.isFound), summary: named?.summary ?? null };
  });
  const actionListSet = (next, success) => inputUpdate('plan', id, { actionList: next.map((one) => ({ id: one.id, name: one.name })) }, { success, isDialogKept: true });
  const option = plan.option ?? {};
  return (
    <Page kind="input-plan" path={inputPath('plan', id)} title={inputNameOf({ ...plan, nameShown: detail.nameShown }, t)} status={problemList.some((one) => one.level === 'error') ? 'failed' : ''}
      lead={plan.description || t('What the migration check runs: its two sides by their names, its options, and its actions in the order they run. Whoever runs the check binds the two sides to databases there.')}
      action={<InputPageAction detail={detail} />}>
      <Section title={t('Basics')} action={<ActionButton icon={<EditOutlined />} onClick={() => open('check-input-plan-edit')}>{t('Change…')}</ActionButton>}>
        <FactTileGrid columnCount={2}>
          {SIDE_LIST.map((side) => (
            <FactTile key={side} caption={t(side === 'source' ? 'Source: where the rows came from' : 'Target: where the rows went')} icon={SIDE_ICON[side]} tone={side === 'source' ? 'info.main' : 'success.main'}
              main={plan[side]?.name || t('Not named yet')} sub={[plan[side]?.note, scopeLineOf(plan, side)].filter(Boolean).join(' · ')} onClick={() => open('check-input-plan-edit')} actionLabel={t('Change')} />
          ))}
          <FactTile isWide caption={t('Options')} icon={<TuneOutlined />}
            main={PLAN_OPTION_LIST.filter(([key]) => option[key] !== undefined).map(([key, label]) => `${t(label)}: ${option[key]}`).join(' · ') || t('As the tool running it says')}
            sub={plan.note ?? ''} onClick={() => open('check-input-plan-option')} actionLabel={t('Change the options')} />
        </FactTileGrid>
      </Section>
      <Section title={t('Check actions')} lead={t('In the order they run. An action is a resource of its own: put here, it is not copied, so a change of it is a change in every plan naming it.')}
        action={<>
          <ActionButton icon={<PlaylistAddOutlined />} onClick={() => open('check-input-plan-action-add')}>{t('Add actions…')}</ActionButton>
          <ActionButton icon={<AddOutlined />} variant="contained" busyKey="check-input-create"
            onClick={async () => { const made = await inputResourceNew('action', {}, { isStaying: true }); if (made) { await actionListSet([...plan.actionList, { id: made.resource.id, name: '' }], ''); store.go(inputPath('action', made.resource.id)); } }}>
            {t('New action in this plan')}
          </ActionButton>
        </>}>
        <ProblemLines problemList={problemListOfPart(problemList, 'action').concat(problemList.filter((one) => one.code === 'reference-missing' && one.kind === 'action'))} />
        <ReorderTable tableId="check-input-plan-action" rowList={actionRowList} rowKey={(row) => row.id} labelOf={(row) => row.name || row.id} disabledWhy={store.busy[INPUT_SAVE_KEY] ? t('The last change is being saved: a moment.') : ''}
          onReorder={(next) => actionListSet(next, '')} onRowClick={(row) => (row.isFound ? store.go(inputPath('action', row.id)) : undefined)} empty="No action yet: add some, or make a new one in this plan."
          columnList={[
            { key: 'no', title: 'No.', isNum: true, isTight: true, render: (row) => row.index + 1 },
            { key: 'name', title: 'Check action', render: (row) => (row.isFound ? <InputName resource={row.summary} /> : <TwoLine main={row.name || row.id} sub={t('not here: left out')} />) },
            { key: 'check', title: 'Checks', isNoWrap: true, render: (row) => (row.isFound ? t(CHECK_LABEL[row.summary.check]) : '') },
            { key: 'source', title: 'Source table', render: (row) => row.summary?.tableBySide?.source?.logical ?? '' },
            { key: 'target', title: 'Target table', render: (row) => row.summary?.tableBySide?.target?.logical ?? '' },
            { key: 'identify', title: 'Rows found by', isNoWrap: true, render: (row) => (row.isFound && row.summary.check === 'row-compare' ? inputIdentifyText({ by: row.summary.identifyBy }, t).split(':')[0] : '') },
            { key: 'problem', title: 'To put right', isNoWrap: true, render: (row) => (row.isFound ? <Stack direction="row" spacing={0.5}>{row.summary.isDisabled && <StatusChip status="warning" label="Switched off" />}<ProblemChip one={row.summary} /></Stack> : <StatusChip status="warning" label="Not here" />) },
            { key: 'out', title: '', isTight: true, render: (row) => (
              <RowActions slotList={[{ key: 'out', node: (
                <Tooltip title={t('Take it out of this plan (the action itself stays)')} disableInteractive>
                  <IconButton size="small" aria-label={t('Take it out of this plan (the action itself stays)')} onClick={() => actionListSet(plan.actionList.filter((one) => one.id !== row.id), 'Taken out of the plan.')}><RemoveCircleOutline sx={{ fontSize: 17 }} /></IconButton>
                </Tooltip>
              ) }]} />
            ) },
          ]} />
      </Section>
      <Section title={t('Scopes')} lead={t('Which tables and option sets of each side are of concern: a scope narrows what the tool running the check offers and proposes. None named: everything.')}
        action={<ActionButton icon={<FilterAltOutlined />} onClick={() => open('check-input-plan-scope')}>{t('Choose the scopes…')}</ActionButton>}>
        <ProblemLines problemList={problemListOfPart(problemList, 'scope').concat(problemList.filter((one) => one.code === 'reference-missing' && one.kind === 'scope'))} />
        <KeyValue item={SIDE_LIST.map((side) => [SIDE_LABEL[side], scopeLineOf(plan, side) || t('No scope: everything')])} />
      </Section>
    </Page>
  );
});

// ---------- forms

function usePlan(id, kind = 'plan') {
  const [plan, setPlan] = useState(null);
  useEffect(() => { store.call('check-input/resource/get', { kind, id }).then((out) => setPlan(out.resource)).catch((error) => { store.errorNote(error, { action: 'check-input-plan-read' }); store.dialogClose(); }); }, [id, kind]);
  return plan;
}

// its name, what it is for, and what its two sides are called
function PlanEdit({ id, kind = 'plan', onClose }) {
  const plan = usePlan(id, kind);
  const [form, setForm] = useState(null);
  useEffect(() => { if (plan && !form) setForm({ name: plan.name ?? '', description: plan.description ?? '', note: plan.note ?? '', source: { name: plan.source?.name ?? '', note: plan.source?.note ?? '' }, target: { name: plan.target?.name ?? '', note: plan.target?.note ?? '' } }); }, [plan, form]);
  if (!form) return null;
  const sideSet = (side, patch) => setForm({ ...form, [side]: { ...form[side], ...patch } });
  return (
    <FormDialog title={t('The basics of the plan')} width="md" actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} isDisabled={!form.name.trim()} actionWhy={t('A plan has a name.')} onClose={onClose}
      lead={t('The two sides are said by name only: the databases themselves are bound where the check is run.')}
      onAction={() => inputUpdate(kind, id, { name: form.name.trim(), description: form.description || null, note: form.note || null,
        ...Object.fromEntries(SIDE_LIST.map((side) => [side, { name: form[side].name.trim(), ...(form[side].note ? { note: form[side].note } : {}) }])) })}>
      <TextField autoFocus label={t('Name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
      <TextField label={t('Description')} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} multiline minRows={2} />
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        {SIDE_LIST.map((side) => (
          <Stack key={side} spacing={1.25} sx={{ flex: 1, minWidth: 0 }}>
            <TextField label={t(side === 'source' ? 'Name of the source' : 'Name of the target')} value={form[side].name} onChange={(event) => sideSet(side, { name: event.target.value })}
              placeholder={t(side === 'source' ? 'the system the rows came from' : 'the system the rows went to')} slotProps={{ inputLabel: { shrink: true } }} />
            <TextField label={t('Note')} value={form[side].note} onChange={(event) => sideSet(side, { note: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
          </Stack>
        ))}
      </Stack>
      <TextField label={t('Note of the plan')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} multiline minRows={2} />
    </FormDialog>
  );
}

function PlanOption({ id, kind = 'plan', onClose }) {
  const plan = usePlan(id, kind);
  const [option, setOption] = useState(null);
  const [limit, setLimit] = useState({});
  useEffect(() => { if (plan && !option) setOption({ ...(plan.option ?? {}) }); }, [plan, option]);
  useEffect(() => { store.call('check-input/format', {}, { isProjectless: true }).then((out) => setLimit(out.planOptionLimit)).catch(() => {}); }, []);
  if (!option) return null;
  return (
    <FormDialog title={t('Options of the plan')} actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} onClose={onClose} lead={t('Each left empty is decided by the tool running the check.')}
      onAction={() => inputUpdate(kind, id, { option: Object.fromEntries(Object.entries(option).filter(([, value]) => value !== null && value !== undefined && value !== '')) })}>
      {PLAN_OPTION_LIST.map(([key, label, what]) => (
        <NumberField key={key} label={t(label)} value={option[key] ?? null} onChange={(value) => setOption({ ...option, [key]: value })} min={limit[key]?.min} max={limit[key]?.max} isEmptyAllowed
          placeholder={t('as the tool says')} helperText={t(what)} />
      ))}
    </FormDialog>
  );
}

// actions there already put into the plan: ticked under a search, added after those it has
const PlanActionAdd = observer(function PlanActionAdd({ id, onClose }) {
  const plan = usePlan(id);
  const [chosenList, setChosenList] = useState([]);
  if (!plan) return null;
  const inPlan = new Set(plan.actionList.map((one) => one.id));
  const itemList = store.inputResourceList.filter((one) => one.kind === 'action').map((one) => ({ id: one.id, name: inputNameOf(one, t), sub: [one.tableBySide?.source?.logical, one.tableBySide?.target?.logical].filter(Boolean).join(' → '),
    note: inPlan.has(one.id) ? t('in the plan already') : t(CHECK_LABEL[one.check] ?? ''), isDisabled: inPlan.has(one.id) }));
  return (
    <FormDialog title={t('Add actions to the plan')} width="md" actionLabel={t('Add {count}', { count: chosenList.length })} busyKey={INPUT_SAVE_KEY} isDisabled={!chosenList.length} actionWhy={t('Tick the actions to add.')} onClose={onClose}
      lead={t('The actions written in this tool. Those ticked are put at the end of the plan, in the order they stand here; drag them into place afterwards.')}
      onAction={() => inputUpdate('plan', id, { actionList: [...plan.actionList, ...itemList.filter((one) => chosenList.includes(one.id)).map((one) => ({ id: one.id, name: one.name }))] }, { success: 'Added.' })}>
      <NameTickList itemList={itemList} valueList={chosenList} onChange={setChosenList} height={340} placeholder="Find an action by its name or its tables" empty="No action is written yet: make one with New action in this plan." />
    </FormDialog>
  );
});

// the scopes of each side: a table scope and an option set scope, each one of those written here, or none
const PlanScope = observer(function PlanScope({ id, kind = 'plan', onClose }) {
  const plan = usePlan(id, kind);
  const [scope, setScope] = useState(null);
  useEffect(() => { if (plan && !scope) setScope(Object.fromEntries(SIDE_LIST.map((side) => [side, { table: plan.scope?.[side]?.table?.id ?? NONE, choice: plan.scope?.[side]?.choice?.id ?? NONE }]))); }, [plan, scope]);
  if (!scope) return null;
  const scopeList = store.inputResourceList.filter((one) => one.kind === 'scope');
  const optionListOf = (type, side) => {
    const found = scopeList.filter((one) => one.type === type).map((one) => ({ value: one.id, label: `${inputNameOf(one, t)} · ${t(type === 'table' ? '{count} tables' : '{count} option sets', { count: one.itemCount })}` }));
    // a scope the plan names that is not here stays named until another is chosen
    const named = plan.scope?.[side]?.[type];
    const missing = named && !found.some((one) => one.value === named.id) ? [{ value: named.id, label: `${named.name || named.id} · ${t('not here')}` }] : [];
    return [{ value: NONE, label: t('No scope: everything') }, ...missing, ...found];
  };
  const refOf = (side, type) => { const found = scopeList.find((one) => one.id === scope[side][type]); return found ? { id: found.id, name: inputNameOf(found, t) } : plan.scope?.[side]?.[type]?.id === scope[side][type] ? plan.scope[side][type] : null; };
  const written = Object.fromEntries(SIDE_LIST.map((side) => [side, Object.fromEntries(['table', 'choice'].map((type) => [type, refOf(side, type)]).filter(([, ref]) => ref))]).filter(([, said]) => Object.keys(said).length));
  return (
    <FormDialog title={t('Scopes of the plan')} width="md" actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} onClose={onClose}
      lead={t('A scope is a set of names written in this tool (Scopes). Both sides may name the same one: each keeps what it finds of it.')}
      onAction={() => inputUpdate(kind, id, { scope: Object.keys(written).length ? written : null })}>
      {scopeList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No scope is written yet: make one under Scopes, then name it here.')}</Typography>}
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        {SIDE_LIST.map((side) => (
          <Stack key={side} spacing={1.5} sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="subtitle2">{t(SIDE_LABEL[side])}{plan[side]?.name ? ` · ${plan[side].name}` : ''}</Typography>
            {['table', 'choice'].map((type) => (
              <SelectField key={type} label={t(type === 'table' ? 'Tables of concern' : 'Option sets of concern')} value={scope[side][type]} onChange={(value) => setScope({ ...scope, [side]: { ...scope[side], [type]: value } })} optionList={optionListOf(type, side)} />
            ))}
          </Stack>
        ))}
      </Stack>
      <Box />
    </FormDialog>
  );
});

export const checkInputPlanDialogs = { 'check-input-plan-edit': PlanEdit, 'check-input-plan-option': PlanOption, 'check-input-plan-action-add': PlanActionAdd, 'check-input-plan-scope': PlanScope };
