// A plan as a document kept in versions (doc/dmt_core_plan.md#a-document-in-versions), of either kind (a
// migration check plan, a migration plan: view/plan-kind.js): the line under its title saying which
// version is read and whether it has changes not saved, with what saves them (into the version, or as a
// new one), throws them away, and lists the versions (each named by an alias a person gives it, any two
// compared: VersionCompare.jsx); the dialogs of these (planVersionDialogsOf(kind));
// what Run asks when there are changes not saved. The plan of a check read whole, read only, in a large
// dialog (a version of it, or the plan an execution froze: CheckPlanRead) is the check's own; a migration
// plan's is MigPlanRead (MigPlanDialog.jsx).
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import HistoryOutlined from '@mui/icons-material/HistoryOutlined';
import CompareArrowsOutlined from '@mui/icons-material/CompareArrowsOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import LockOutlined from '@mui/icons-material/LockOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import SaveOutlined from '@mui/icons-material/SaveOutlined';
import UndoOutlined from '@mui/icons-material/UndoOutlined';
import LibraryAddOutlined from '@mui/icons-material/LibraryAddOutlined';
import { ActionButton, DataTable, DetailDialog, Empty, FormDialog, RowActions, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { ChoiceCards } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import HubOutlined from '@mui/icons-material/HubOutlined';
import { DiagramScenes } from '../diagram/DiagramHost.jsx';
import { checkPlanProviderBuild } from '../graph/check-plan-scenes.js';
import { uiState } from '../ui-state.js';
import { store } from '../store.js';
import { language, t } from '../i18n.js';
import { CheckPlanDocument } from './CheckPlanDocument.jsx';
import { planFromText, saveWhy, versionText } from './check-data.js';
import { checkExecNew } from './check-act.js';
import { planKindOf } from './plan-kind.js';
import { AliasCell, VersionComparePane } from './VersionCompare.jsx';

// the plan saved, then read again by whoever shows it (reload)
const planSave = (kind, id, isNewVersion, note, reload) => store.run(isNewVersion ? `${planKindOf(kind).dialog}-save-new` : `${planKindOf(kind).dialog}-save`, async () => {
  const out = await store.call(`${planKindOf(kind).api}/save`, { id, isNewVersion, note });
  store.dialogClose();
  await reload?.();
  store.refresh().catch(() => {});
  return out;
}, isNewVersion ? 'Saved as a new version.' : 'Saved.');

// The line under the title of a plan: the version read, when it was saved, whether it has changes not
// saved; Save (into the version), Save as a new version…, Discard…, Versions…
export const PlanVersionBar = observer(function PlanVersionBar({ plan, reload, kind = 'check-plan' }) {
  const K = planKindOf(kind);
  const version = plan.version ?? {};
  const said = [version.time ? t('saved {time}', { time: timeShort(version.time) }) : '', version.note ? `“${version.note}”` : ''].filter(Boolean).join(' · ');
  return (
    <Box sx={{ mt: 1, display: 'flex', flexDirection: 'column', gap: 0.75, minWidth: 0 }}>
      {/* what is read: the version, when it was saved and what it was said to be (cut to one line, whole under the pointer) */}
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 0 }}>
        <Chip size="small" icon={version.isLocked ? <LockOutlined sx={{ fontSize: 15 }} /> : undefined} label={[versionText(version, t), version.alias ? `“${version.alias}”` : ''].filter(Boolean).join(' · ')}
          title={version.isLocked ? t('Kept as it was: an execution was made from it.') : undefined} sx={{ height: 24, flex: 'none', fontVariantNumeric: 'tabular-nums' }} />
        <Typography variant="body2" color="text.secondary" noWrap title={said} sx={{ minWidth: 0, maxWidth: 520, fontVariantNumeric: 'tabular-nums' }}>{said}</Typography>
        {version.isDirty && <Box sx={{ flex: 'none' }}><StatusChip status="warning" label="changes not saved" /></Box>}
      </Stack>
      {/* a plan opened from a file: the file is its one version, saved, saved as and discarded on the bar of the file (file/ExternalBar.jsx) */}
      {plan.isExternal ? (
        <Typography variant="body2" color="text.secondary">{t('Kept in a file, its one version: saved, saved as another file or discarded on the line of the file.')}</Typography>
      ) : (
      /* what saves it, throws its changes away, lists its versions */
      <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5 }}>
        <ActionButton isCompact variant="outlined" icon={<SaveOutlined />} busyKey={`${K.dialog}-save`} disabled={Boolean(saveWhy(version, false, t))} disabledWhy={saveWhy(version, false, t)}
          onClick={() => planSave(kind, plan.id, false, '', reload)}>{t('Save into version {number}', { number: version.number ?? '' })}</ActionButton>
        <ActionButton isCompact variant="outlined" icon={<LibraryAddOutlined />} disabled={Boolean(saveWhy(version, true, t))} disabledWhy={saveWhy(version, true, t)}
          onClick={() => store.dialogOpen(`${K.dialog}-save`, { id: plan.id, number: (version.count ?? 0) + 1, reload })}>Save as a new version…</ActionButton>
        <ActionButton isCompact variant="outlined" icon={<UndoOutlined />} disabled={!version.isDirty} disabledWhy={t('Nothing changed since it was saved.')}
          onClick={() => store.dialogOpen(`${K.dialog}-discard`, { id: plan.id, number: version.number, reload })}>Discard…</ActionButton>
        <ActionButton isCompact variant="outlined" icon={<HistoryOutlined />} onClick={() => store.dialogOpen(`${K.dialog}-versions`, { id: plan.id, reload })}>{t('Versions ({count})', { count: version.count ?? 0 })}</ActionButton>
      </Stack>
      )}
    </Box>
  );
});

// the changes saved as a new version, with what it is said to be
function PlanSave({ kind, id, number, reload, onClose }) {
  const [note, setNote] = useState('');
  return (
    <FormDialog title={t('Save as version {number}', { number })} actionLabel={t('Save as version {number}', { number })} busyKey={`${planKindOf(kind).dialog}-save-new`} onClose={onClose}
      lead={t('The version read now stays as it was; the changes become a new version, the one read and changed from then on.')}
      onAction={() => planSave(kind, id, true, note, reload)}>
      <TextField label={t('What changed (optional)')} value={note} onChange={(event) => setNote(event.target.value)} fullWidth autoFocus multiline minRows={2} />
    </FormDialog>
  );
}

function PlanDiscard({ kind, id, number, reload, onClose }) {
  const K = planKindOf(kind);
  return (
    <FormDialog title={t('Discard the changes?')} actionLabel={t('Discard them')} actionColor="error" busyKey={`${K.dialog}-discard`} onClose={onClose}
      lead={t('Every change made since it was saved is thrown away: the plan is version {number} as it was saved.', { number })}
      onAction={() => store.run(`${K.dialog}-discard`, async () => { await store.call(`${K.api}/discard`, { id }); store.dialogClose(); await reload?.(); store.refresh().catch(() => {}); }, 'Discarded.')} />
  );
}

// the two things the panel of the versions shows: the versions, or two of them compared (uiState version-panel.mode)
const PANEL_MODE_LIST = [
  { value: 'versions', label: 'Versions', icon: HistoryOutlined, tip: 'Its versions: each read whole, named, or checked out' },
  { value: 'compare', label: 'Compare', icon: CompareArrowsOutlined, tip: 'Two of its versions compared' },
];

// the versions of a plan, the latest first: one is read whole, named (its alias), checked out, or compared with another
const PlanVersions = observer(function PlanVersions({ kind, id, reload, onClose }) {
  const K = planKindOf(kind);
  const [data, setData] = useState(null);
  const [mode, setMode] = useState(() => uiState.get('version-panel.mode'));
  const [compareStart, setCompareStart] = useState(null);
  const [removeTarget, setRemoveTarget] = useState(null);
  useEffect(() => { store.call(`${K.api}/version/list`, { id }).then(setData).catch((error) => setData({ error: error.message })); }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const version = data?.version ?? {};
  const modeSet = (next) => { setMode(next); uiState.set('version-panel.mode', next); };
  const aliasSet = (row, alias) => store.run(`${K.dialog}-alias`, async () => {
    const out = await store.call(`${K.api}/version/alias/set`, { id, version: row.versionId, alias });
    setData((before) => ({ ...before, versionList: out.versionList }));
    await reload?.();
    return out;
  }, (out) => (out.version.alias ? t('Version {number} is called “{alias}”.', { number: out.version.number, alias: out.version.alias }) : t('Version {number} has no alias any more.', { number: out.version.number })));
  // the versions to compare, the first first; the plan as read now when it has changes not saved
  const countMax = Math.max(0, ...(data?.versionList ?? []).map((one) => one.number));
  const compareList = [...(data?.versionList ?? [])].reverse().map((one) => ({ value: one.versionId, number: one.number, alias: one.alias, isLatest: one.number === countMax }));
  if (version.isDirty) compareList.push({ value: 'unsaved', number: version.number, isUnsaved: true });
  const compareOpen = (row) => {
    const before = (data?.versionList ?? []).find((one) => one.number === row.number - 1);
    setCompareStart({ before: before?.versionId ?? row.versionId, after: row.versionId });
    modeSet('compare');
  };
  const checkout = (row) => store.run(`${K.dialog}-checkout:${row.versionId}`, async () => {
    await store.call(`${K.api}/version/checkout`, { id, version: row.versionId });
    store.dialogClose();
    await reload?.();
    store.refresh().catch(() => {});
  }, t('Version {number} checked out.', { number: row.number }));
  const checkoutWhy = (row) => (row.isHead ? t('It is the version read already.') : version.isDirty ? t('The plan has changes not saved: save them or discard them first.') : '');
  const removeWhy = (row) => (row.isLocked ? t('Kept as it was: an execution was made from it.') : row.isHead ? t('It is the version read now: check out another version first.') : (data?.versionList?.length ?? 0) <= 1 ? t('The only version cannot be removed.') : '');
  const versionRemove = (row) => store.run(`${K.dialog}-version-remove:${row.versionId}`, async () => {
    const out = await store.call(`${K.api}/version/remove`, { id, version: row.versionId });
    setRemoveTarget(null);
    setData((before) => ({ ...before, versionList: out.versionList, version: out.version }));
    await reload?.();
    store.refresh().catch(() => {});
  }, t('Version {number} removed.', { number: row.number }));
  return (
    <DetailDialog title={t('Versions')} onClose={onClose} isLarge
      lead={t('Each save as a new version is kept: one is read whole as it was, named by an alias, compared with another, or checked out to be read and changed from then on. A version an execution was made from is kept as it was.')}
      headerActions={<PageModeSwitch value={mode} onChange={modeSet} label="What the panel shows" modeList={PANEL_MODE_LIST} />}>
      {!data ? <Empty>{t('Reading…')}</Empty> : data.error ? <Empty>{data.error}</Empty> : mode === 'compare' ? (
        <VersionComparePane key={JSON.stringify(compareStart)} start={compareStart ?? (version.isDirty ? { before: version.id, after: 'unsaved' } : undefined)} versionList={compareList} itemWord={K.who}
          partWord="The plan itself (its name, parameters, tables, mappings, options)"
          load={(before, after, context) => store.call(`${K.api}/version/compare`, { id, before, after, context })} />
      ) : (
        <DataTable tableId="plan-version" rowList={data.versionList} rowKey={(row) => row.versionId}
          columnList={[
            { key: 'number', title: 'Version', isNoWrap: true, isNum: true, render: (row) => row.number },
            { key: 'alias', title: 'Alias', isNoWrap: true, render: (row) => <AliasCell alias={row.alias} busyKey={`${K.dialog}-alias`} onSave={(alias) => aliasSet(row, alias)} /> },
            { key: 'time', title: 'Saved', isNoWrap: true, render: (row) => timeShort(row.time) },
            { key: 'note', title: 'Note', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.note}</Typography> },
            { key: 'state', title: '', isNoWrap: true, render: (row) => (
              <Stack direction="row" spacing={0.5}>
                {row.isHead && <StatusChip status="done" label="read now" />}
                {row.isLocked && <Chip size="small" icon={<LockOutlined sx={{ fontSize: 14 }} />} label={t('kept as it was')} sx={{ height: 22 }} />}
              </Stack>) },
            { key: 'action', title: '', isNoWrap: true, render: (row) => (
              <RowActions slotList={[
                { key: 'read', width: 144, node: <ActionButton size="small" icon={<ArticleOutlined />} onClick={() => store.dialogOpen(`${K.dialog}-read`, { planId: id, version: row.versionId })}>Read the version</ActionButton> },
                { key: 'compare', width: 160, node: <ActionButton size="small" icon={<CompareArrowsOutlined />} disabled={row.number === 1} disabledWhy={t('The first version has none before it.')}
                  onClick={() => compareOpen(row)}>{t('With the one before')}</ActionButton> },
                { key: 'checkout', width: 104, node: <ActionButton size="small" busyKey={`${K.dialog}-checkout:${row.versionId}`} disabled={Boolean(checkoutWhy(row))} disabledWhy={checkoutWhy(row)}
                  onClick={() => checkout(row)}>Check out</ActionButton> },
                { key: 'remove', width: 84, node: <ActionButton size="small" color="error" icon={<DeleteOutline />} busyKey={`${K.dialog}-version-remove:${row.versionId}`} disabled={Boolean(removeWhy(row))} disabledWhy={removeWhy(row)}
                  onClick={() => setRemoveTarget(row)}>Delete</ActionButton> },
              ]} />) },
          ]} />
      )}
      {removeTarget && (
        <FormDialog title={t('Delete version {number}?', { number: removeTarget.number })} actionLabel={t('Delete')} actionColor="error"
          busyKey={`${K.dialog}-version-remove:${removeTarget.versionId}`} onClose={() => setRemoveTarget(null)}
          lead={t('This version is removed for good and cannot be restored.')}
          onAction={() => versionRemove(removeTarget)} />
      )}
    </DetailDialog>
  );
});

// Run, while the plan has changes not saved: an execution says which version it was made from, so they
// are saved first (into the version, or as a new one), or run as they are and said so
function PlanRun({ kind, id, version, reload, execNew, onClose }) {
  const K = planKindOf(kind);
  const lockWhy = saveWhy(version, false, t);
  const [how, setHow] = useState(lockWhy ? 'new' : 'save');
  const run = () => store.run(`${K.dialog}-run`, async () => {
    if (how !== 'unsaved') await store.call(`${K.api}/save`, { id, isNewVersion: how === 'new' });
    store.dialogClose();
    await (execNew ?? checkExecNew)(id);
    await reload?.();
  });
  return (
    <FormDialog title={t('Run the plan with its changes not saved?')} actionLabel={t('Run')} actionIcon={<PlayArrowOutlined />} busyKey={`${K.dialog}-run`} onClose={onClose} width="md"
      lead={t('An execution says which version of the plan it was made from, and keeps that version as it was. The changes are saved first, or run as they are.')}
      onAction={run}>
      <ChoiceCards value={how} onChange={setHow} columnCount={3} label={t('How the changes are run')}
        optionList={[
          { value: 'save', label: t('Save into version {number}', { number: version.number }), description: lockWhy || t('Then run version {number}.', { number: version.number }), isDisabled: Boolean(lockWhy) },
          { value: 'new', label: t('Save as version {number}', { number: (version.count ?? 0) + 1 }), description: t('Then run the new version; version {number} stays as it was.', { number: version.number }) },
          { value: 'unsaved', label: t('Run them as they are'), description: t('Not saved: the execution says it was made from version {number} with changes not saved.', { number: version.number }) },
        ]} />
    </FormDialog>
  );
}

// what Run does: at once when the plan is saved, else what PlanRun asks. execNew: what makes an
// execution of it (the check's checkExecNew; a migration plan gives its own)
export const planRun = (plan, reload, kind = 'check-plan', execNew = checkExecNew) => (plan.version?.isDirty
  ? store.dialogOpen(`${planKindOf(kind).dialog}-run`, { id: plan.id, version: plan.version, reload, execNew }) : execNew(plan.id));

// the two ways a plan read whole is shown (uiState check-plan-read.mode)
const READ_MODE_LIST = [
  { value: 'document', label: 'Document', icon: ArticleOutlined, tip: 'The plan as a document: its parameters, its actions one after another, its mappings' },
  { value: 'scenes', label: 'Scenes', icon: HubOutlined, tip: 'The plan as its scenes, read only' },
];

// A plan read whole, read only, in a large dialog: a version of a plan (planId, version), the plan an
// execution froze (execId: a resource of its own, which says where it came from and follows none of it),
// or that plan as the file of a report holds it (reportKey)
const CheckPlanRead = observer(function CheckPlanRead({ planId, version, execId, reportKey, onClose }) {
  const [data, setData] = useState(null);
  const frozenId = execId ?? reportKey;
  useEffect(() => {
    setData(null);
    const load = execId ? store.call('check/exec/frozen', { id: execId }).then((frozen) => ({ plan: frozen.view, frozen }))
      : reportKey ? store.call('check/report/plan', { key: reportKey }).then((frozen) => ({ plan: frozen.view, frozen }))
        : store.call('check/plan/get', { id: planId, version }).then((plan) => ({ plan }));
    load.then(setData).catch((error) => setData({ error: error.message }));
  }, [planId, version, execId, reportKey]);
  const mode = uiState.get('check-plan-read.mode');
  const plan = data?.plan;
  // its scenes, read only: given nothing to do, they change nothing and open nothing
  const provider = useMemo(() => (plan ? checkPlanProviderBuild(plan, { word: t, act: undefined, shown: null, signature: `read:${frozenId ?? `${planId}:${version}`}:${language.code}` }) : null), [plan, frozenId, planId, version]);
  const title = data?.frozen ? t('{name}, as frozen', { name: plan?.name ?? '' }) : plan ? `${plan.name} · ${versionText(plan.version, t)}` : t('Reading…');
  const checkoutWhy = plan?.version?.isHead ? t('It is the version read already.') : '';
  // this version checked out: what the page of the plan reads and changes from then on (refused, and said, while the plan has changes not saved)
  const checkout = () => store.run(`check-plan-checkout:${version}`, async () => {
    await store.call('check/plan/version/checkout', { id: planId, version });
    store.dialogClose();
    await store.refresh();
  }, t('Version {number} checked out.', { number: plan?.version?.number ?? '' }));
  return (
    <DetailDialog title={title} onClose={onClose} isLarge
      lead={data?.frozen ? t('The plan as the execution froze it, made from {what}: read only. It depends on nothing of the plan, which may have changed since.', { what: planFromText(data.frozen.from, t) })
        : plan ? t('A version of the plan as it was saved: read only.') : ''}
      headerActions={<>
        <PageModeSwitch value={mode} onChange={(next) => uiState.set('check-plan-read.mode', next)} label="How the plan read is shown" modeList={READ_MODE_LIST} />
        {!frozenId && plan && (
          <ActionButton busyKey={`check-plan-checkout:${version}`} disabled={Boolean(checkoutWhy)} disabledWhy={checkoutWhy} onClick={checkout}>Check out this version</ActionButton>
        )}
      </>}>
      {!data ? <Empty>{t('Reading…')}</Empty> : data.error ? <Empty>{data.error}</Empty> : mode === 'scenes' ? (
        <Box sx={{ position: 'relative', flex: 1, minHeight: 420, display: 'flex', flexDirection: 'column' }}>
          {provider && <DiagramScenes provider={provider} title={plan.name} />}
        </Box>
      ) : (
        <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', bgcolor: 'action.hover', borderRadius: 1, py: 2 }}>
          <CheckPlanDocument plan={plan} frozen={data.frozen} />
        </Box>
      )}
    </DetailDialog>
  );
});

// the dialogs of the versions of a plan of a kind: { '{dialog}-save': …, … }
export function planVersionDialogsOf(kind) {
  const prefix = planKindOf(kind).dialog;
  const of = (Component) => function PlanDialog(props) { return <Component kind={kind} {...props} />; };
  return { [`${prefix}-save`]: of(PlanSave), [`${prefix}-discard`]: of(PlanDiscard), [`${prefix}-versions`]: of(PlanVersions), [`${prefix}-run`]: of(PlanRun) };
}

export const checkPlanVersionDialogs = { ...planVersionDialogsOf('check-plan'), 'check-plan-read': CheckPlanRead };
