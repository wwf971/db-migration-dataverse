// A pack of Migration check input read by the Migration check (doc/chk_impl_ui.md#a-pack-of-the-input-tool;
// backend dmt/check/check_input_import.py): what other people wrote with the input tool made migration
// check plans here. What the pack holds is shown first, nothing written; then one of two things is done
// with it: a new plan for each plan of the pack (its two databases bound to nothing: bound on its page),
// or its actions added to a plan here. What was left out or decided on the way is said afterwards.
import { observer } from 'mobx-react-lite';
import { useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import Inventory2Outlined from '@mui/icons-material/Inventory2Outlined';
import { ActionButton, FormDialog, KeyValue, SelectField, timeShort } from '@wwf971/react-comp-misc/mui';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { PackLock } from '@wwf971/react-comp-misc/mui/PackLock.jsx';
import { ChoiceCards } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { isApp } from '../api.js';
import { base64Of, fileTakerRegister } from '../file/file-act.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { INPUT_KIND_LABEL_MANY, INPUT_KIND_LIST } from './check-input-data.js';

// what a base resource a pack carries is to this workspace
const CARRIED_STATE_LABEL = { new: 'New here', same: 'The same as here', differs: 'Here already, and different: taken in beside it' };

// what a pack holds, shown before anything is made of it. into: the plan whose page asked (its actions are added there)
const packInspect = (source, into = '') => store.run('check-input-inspect', async () => {
  const seen = await store.call('check/input/inspect', source);
  store.dialogOpen('check-input-import', { seen, source, into });
  return seen;
});

// a pack asked for: what it is said first, the file after (into: the plan whose page asked)
export const checkInputPackPick = (into = '') => store.dialogOpen('check-input-pack-ask', { into });

function CheckInputPackAsk({ into, onClose }) {
  return (
    <FormDialog title={t(into ? 'Add actions from an input pack' : 'A plan from an input pack')} onClose={onClose} actionLabel={t('Choose the pack…')} actionIcon={<Inventory2Outlined />} busyKey="check-input-inspect" onAction={() => packFilePick(into)}
      lead={t('An input pack is one zip file, written with the tool Migration check input by whoever knows the tables. What it holds is shown next, and nothing is added before you say so.')} />
  );
}

async function packFilePick(into = '') {
  if (isApp()) {
    const picked = (await window.dmtApp.fileOpenPick({ title: t('Import a pack of the input tool'), filterList: [{ name: t('A pack of Migration check input (zip)'), extensions: ['zip'] }] })).data?.path;
    if (picked) await packInspect({ path: picked }, into);
    return;
  }
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = '.zip';
  input.onchange = async () => {
    const file = input.files?.[0];
    if (!file) return;
    const content = await base64Of(file).catch(() => null);
    if (content === null) store.noticeSet('error', t('{file} could not be read', { file: file.name }));
    else await packInspect({ content, name: file.name }, into);
  };
  input.click();
}

// a pack dropped on the window, or chosen to import, while the Migration check is shown: what it holds is shown
fileTakerRegister(async (source) => {
  if (store.tool !== 'check' || !/\.zip$/i.test(source.path ?? source.name ?? '')) return false;
  const seen = await store.call('check/input/inspect', source).catch(() => null);
  // a pack holding no resource of the input tool is the main mode's: read as any pack (file/PackDialog.jsx)
  if (!seen || !seen.resourceList?.length) return false;
  const [, , kind, id] = store.path.split('/');
  store.dialogOpen('check-input-import', { seen, source, into: kind === 'plan' && id ? id : '' });
  return true;
});

export function CheckInputPackButton({ into = '', children = 'From an input pack…' }) {
  return <ActionButton icon={<Inventory2Outlined />} busyKey="check-input-inspect" onClick={() => checkInputPackPick(into)}>{children}</ActionButton>;
}

const databaseParamListOf = (plan) => (plan?.paramList ?? []).filter((one) => one.type === 'database').map((one) => one.id);

const CheckInputImport = observer(function CheckInputImport({ seen, source, into = '', onClose }) {
  const planList = store.checkPlanList.filter((one) => !one.isExample && !one.problem);
  // what can be added to a plan here: the actions of the pack, and every action a versioned plan of it holds in its
  // latest version (picked by the plan: vp:{id})
  const versionedList = seen.planList.filter((one) => one.kind === 'versioned-plan');
  const actionList = [...seen.resourceList.filter((one) => one.kind === 'action'),
    ...versionedList.map((one) => ({ id: `vp:${one.id}`, name: t('The actions of {name}', { name: one.name }), summary: t('{count} actions, of its version {number}', { count: one.actionCount, number: one.versionCount }), error: 0 }))];
  const [mode, setMode] = useState(into || !seen.planList.length ? 'into' : 'plan');
  const [planPickList, setPlanPickList] = useState(() => seen.planList.map((one) => one.id));
  const [actionPickList, setActionPickList] = useState(() => (seen.looseActionList.length ? seen.looseActionList : actionList).map((one) => one.id));
  const [target, setTarget] = useState(into || planList[0]?.id || '');
  const targetPlan = store.checkPlanList.find((one) => one.id === target) ?? null;
  const paramList = databaseParamListOf(targetPlan);
  const [paramBySide, setParamBySide] = useState({ source: '', target: '' });
  // the base resources the pack carries (a database with what was read of it, a connection, a pool): those
  // this workspace lacks are taken in with the rest, ticked to start with; a thing of a plugin is said and left
  const carriedList = (seen.carriedList ?? []).filter((one) => one.type === 'resource');
  const pluginCarriedList = (seen.carriedList ?? []).filter((one) => one.type === 'plugin');
  const [carriedPickList, setCarriedPickList] = useState(() => carriedList.filter((one) => !one.why && one.state === 'new').map((one) => one.id));
  const isBaseOnly = !seen.planList.length && !actionList.length;
  const paramOf = (side) => paramBySide[side] || (paramList.includes(side) ? side : paramList[side === 'source' ? 0 : 1] ?? '');
  const written = seen.manifest?.written ?? {};
  const why = isBaseOnly ? (!carriedPickList.length ? t('Tick what to take in.') : '') : mode === 'plan' ? (!planPickList.length ? t('Tick the plans to make.') : '')
    : !target ? t('Choose the plan the actions are added to.') : paramList.length < 2 ? t('That plan has fewer than two database parameters: an action reads a table of each side.') : !actionPickList.length ? t('Tick the actions to add.') : '';
  const run = () => store.run('check-input-import', async () => {
    const carried = carriedPickList.length ? { carriedList: carriedPickList } : {};
    const out = await store.call('check/input/import', isBaseOnly ? { ...source, mode: 'base', ...carried } : mode === 'plan'
      ? { ...source, mode: 'plan', pickList: planPickList.map((id) => ({ kind: seen.planList.find((one) => one.id === id)?.kind ?? 'plan', id })), ...carried }
      : { ...source, mode: 'into', into: target, pickList: actionPickList.map((id) => (id.startsWith('vp:') ? { kind: 'versioned-plan', id: id.slice(3) } : { kind: 'action', id })),
        paramBySide: { source: paramOf('source'), target: paramOf('target') }, ...carried });
    await store.refresh();
    const path = out.into?.path ?? out.planList[0]?.path ?? out.carriedList?.find((one) => one.path)?.path;
    if (out.noteList?.length) store.dialogOpen('check-input-import-note', { result: out, path });
    else store.dialogClose();
    if (path) store.go(path);
    return out;
  }, (out) => (out.into ? t('{count} actions added to {name}', { count: out.into.addedList.length, name: out.into.name })
    : out.planList.length ? t('{count} migration check plans made', { count: out.planList.length }) : t('{count} resources taken in', { count: (out.carriedList ?? []).filter((one) => one.state === 'added' || one.state === 'copied').length })));
  return (
    <FormDialog title={t('Import a pack of the input tool')} width="md" actionLabel={t(isBaseOnly ? 'Import' : mode === 'plan' ? 'Make the plans' : 'Add the actions')} actionIcon={<Inventory2Outlined />} busyKey="check-input-import"
      isDisabled={Boolean(why)} actionWhy={why} onAction={run} onClose={onClose}
      lead={[seen.manifest?.name || seen.fileName, written.time ? t('written {time}', { time: timeShort(written.time) }) : '', seen.manifest?.description].filter(Boolean).join(' · ')}>
      {/* a locked pack: its lock, or the red warning of one changed since it was locked (doc/dmt_impl_pack.md#the-check) */}
      <PackLock integrity={seen.integrity} />
      <KeyValue item={INPUT_KIND_LIST.map((kind) => [INPUT_KIND_LABEL_MANY[kind], String(seen.countByKind?.[kind] ?? 0)])} />
      {seen.refusedList.map((one) => <Alert key={one.file} severity="warning" sx={{ py: 0 }}>{t('{file} is not read: {why}', { file: one.file, why: one.why })}</Alert>)}
      {carriedList.length > 0 && (
        <>
          <Typography variant="subtitle2">{t('The databases and connections the pack carries')}</Typography>
          <NameTickList itemList={carriedList.map((one) => ({ id: one.id, name: one.name, badge: one.kindLabel, isDisabled: Boolean(one.why) || one.state === 'same',
            note: one.why ? t(one.why) : t(CARRIED_STATE_LABEL[one.state] ?? '') }))} valueList={carriedPickList} onChange={setCarriedPickList} height={Math.min(150, 46 + carriedList.length * 30)} placeholder="Find by name" />
        </>
      )}
      {pluginCarriedList.length > 0 && (
        <Typography variant="caption" color="text.secondary" component="div">
          {t('It also carries things of the plugins of the input tool, which this tool does not take: {names}', { names: pluginCarriedList.map((one) => one.name).join(', ') })}
        </Typography>
      )}
      {!isBaseOnly && <ChoiceCards label={t('What is made of it')} value={mode} onChange={setMode} columnCount={2} optionList={[
        { value: 'plan', label: t('New plans'), description: t('A new migration check plan for each plan of the pack, with its actions, tables, option set mappings and scopes, and its versions when it has some. Its two databases are bound on its page.'),
          isDisabled: !seen.planList.length, why: t('The pack holds no plan: its actions are added to a plan here.') },
        { value: 'into', label: t('Actions into a plan here'), description: t('The actions of the pack added to a migration check plan of this workspace, with the option set mappings they go through. A table the plan holds already is reused.'),
          isDisabled: !planList.length || !actionList.length, why: t(!actionList.length ? 'The pack holds no action.' : 'There is no migration check plan here yet: make the plans of the pack, or a plan first.') },
      ]} />}
      {isBaseOnly ? null : mode === 'plan' ? (
        <NameTickList itemList={seen.planList.map((one) => ({ id: one.id, name: one.name,
          note: one.kind === 'versioned-plan' ? t('{count} actions · {versions} versions, each a version of the plan made', { count: one.actionCount, versions: one.versionCount }) : t('{count} check actions', { count: one.actionCount }) }))}
          valueList={planPickList} onChange={setPlanPickList} height={150} placeholder="Find a plan" />
      ) : (
        <Stack spacing={1.5}>
          <SelectField label={t('Added to')} value={target} onChange={(next) => { setTarget(next); setParamBySide({ source: '', target: '' }); }} emptyLabel={t('choose a plan')} optionList={planList.map((one) => ({ value: one.id, label: one.name }))} />
          {paramList.length >= 2 && (
            <Stack direction="row" spacing={1.5}>
              {['source', 'target'].map((side) => (
                <SelectField key={side} label={t(side === 'source' ? 'The source tables are assumed to be in' : 'The target tables are assumed to be in')} value={paramOf(side)} onChange={(value) => setParamBySide({ ...paramBySide, [side]: value })}
                  optionList={paramList.map((one) => ({ value: one, label: one }))} sx={{ flex: 1, minWidth: 0 }} />
              ))}
            </Stack>
          )}
          <NameTickList itemList={actionList.map((one) => ({ id: one.id, name: one.name, sub: t(one.summary), note: one.error ? t('{count} to put right', { count: one.error }) : '' }))} valueList={actionPickList} onChange={setActionPickList} height={180} placeholder="Find an action" />
        </Stack>
      )}
      <Box />
    </FormDialog>
  );
});

// what the import left out or decided on the way, said once it is done
function CheckInputImportNote({ result, path, onClose }) {
  return (
    <FormDialog title={t('Imported, with notes')} width="md" onClose={onClose}
      lead={result.into ? t('{count} actions added to {name}.', { count: result.into.addedList.length, name: result.into.name }) : t('{count} migration check plans made.', { count: result.planList.length })}>
      <Box sx={{ maxHeight: 360, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        <Stack spacing={0.75}>{result.noteList.map((note, index) => <Typography key={index} variant="body2" sx={{ overflowWrap: 'anywhere' }}>· {note}</Typography>)}</Stack>
      </Box>
      {path && <Typography variant="body2" color="text.secondary">{t('What is not found as expected is said on the page of the plan, under What it depends on.')}</Typography>}
    </FormDialog>
  );
}

export const checkInputImportDialogs = { 'check-input-pack-ask': CheckInputPackAsk, 'check-input-import': CheckInputImport, 'check-input-import-note': CheckInputImportNote };
