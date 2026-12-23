// A migration check plan of Migration check input kept in versions (doc/chk_impl_input_ui.md#a-versioned-plan):
// the plan a person makes. Its page reads as the page of a single plan does (its two sides, its options, its
// actions in the order they run, its scopes), with two differences:
//
//   - **it holds its actions**: each is its own, made in it or copied into it from a check action written alone,
//     and opened on a page of its own under the plan (/check-input/versioned-plan/{id}/action/{action}: the
//     sections and forms of an action, through the holder of a plan's action: CheckInputAction.jsx)
//   - **it keeps its history**: the line under its title says which version is read (the latest, the one
//     changed: being written, or kept as it is) and the button at the top right, Versions…, opens the panel of
//     its versions (CheckInputVersions: each version, its alias and note, Save as a new version, a version read,
//     any two compared)
//
// The history is linear: a change goes into the latest version; once kept as it is (Save as a new version),
// the next change makes the version after it. A version before the latest is never changed.
import { observer } from 'mobx-react-lite';
import { useEffect, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloudOutlined from '@mui/icons-material/CloudOutlined';
import CompareArrowsOutlined from '@mui/icons-material/CompareArrowsOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import FilterAltOutlined from '@mui/icons-material/FilterAltOutlined';
import HistoryOutlined from '@mui/icons-material/HistoryOutlined';
import LibraryAddOutlined from '@mui/icons-material/LibraryAddOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import RemoveCircleOutline from '@mui/icons-material/RemoveCircleOutline';
import StorageOutlined from '@mui/icons-material/StorageOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import { ActionButton, DataTable, DetailDialog, Empty, FormDialog, KeyValue, Page, RowActions, Section, StatusChip, TimeText } from '@wwf971/react-comp-misc/mui';
import { CodeEditor } from '@wwf971/react-comp-misc/mui/CodeEditor.jsx';
import { FactTile, FactTileGrid } from '@wwf971/react-comp-misc/mui/FactTile.jsx';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { uiState } from '../ui-state.js';
import { InputName, InputPageAction, InputPageState, ProblemChip, ProblemLines, useInputDetail } from './CheckInputPiece.jsx';
import { scopeLineOf } from './CheckInputPlan.jsx';
import { AliasCell, VersionComparePane, versionLabel } from './VersionCompare.jsx';
import { INPUT_SAVE_KEY, planActionCall, planActionNew, planVersionAliasSet, planVersionSave } from './check-input-act.js';
import { CHECK_LABEL, PLAN_OPTION_LIST, SIDE_LIST, SIDE_LABEL, inputIdentifyText, inputNameOf, inputPath, inputPlanActionPath, problemListOfPart } from './check-input-data.js';

const SIDE_ICON = { source: <StorageOutlined />, target: <CloudOutlined /> };
const KIND = 'versioned-plan';

// the version read now, in words: Version 3 · “after review” · being written | kept as it is
export function VersionLine({ version, onOpen }) {
  if (!version) return null;
  const isKept = Boolean(version.isLocked);
  return (
    <Stack direction="row" spacing={1} sx={{ mt: 1, alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5 }}>
      <Chip size="small" icon={isKept ? <LockOutlined sx={{ fontSize: 15 }} /> : <EditOutlined sx={{ fontSize: 15 }} />} onClick={onOpen}
        label={[t('Version {number}', { number: version.number }), version.alias ? `“${version.alias}”` : ''].filter(Boolean).join(' · ')}
        sx={{ height: 24, fontVariantNumeric: 'tabular-nums' }} />
      <Typography variant="body2" color="text.secondary">
        {isKept ? t('The latest, kept as it is: the next change makes version {next}.', { next: version.number + 1 })
          : t('The latest, being written: every change goes into it.')}
      </Typography>
    </Stack>
  );
}

export const CheckInputVersionedPlanDetail = observer(function CheckInputVersionedPlanDetail({ id }) {
  const detail = useInputDetail(KIND, id);
  if (!detail || detail.error) return <InputPageState kind={KIND} id={id} detail={detail} />;
  const plan = detail.resource;
  const { problemList, version } = detail;
  const open = (name, param = {}) => store.dialogOpen(name, { id, kind: KIND, ...param });
  const versionsOpen = (mode) => store.dialogOpen('check-input-versions', { id, mode });
  const actionRowList = (detail.actionList ?? []).map((one, index) => ({ ...one, index }));
  const option = plan.option ?? {};
  const isLocked = Boolean(version?.isLocked);
  return (
    <Page kind="input-versioned-plan" path={inputPath(KIND, id)} title={inputNameOf({ ...plan, nameShown: detail.nameShown }, t)} status={problemList.some((one) => one.level === 'error') ? 'failed' : ''}
      isExample={detail.isExample}
      sub={<VersionLine version={version} onOpen={() => versionsOpen('versions')} />}
      lead={plan.description || t('What the migration check runs: its two sides by their names, its options, and the actions it holds, in the order they run. Whoever runs the check binds the two sides to databases there.')}
      action={<>
        {/* its versions: what they are, one saved as a new one, any two compared (a panel of its own) */}
        <ActionButton icon={<HistoryOutlined />} variant="contained" onClick={() => versionsOpen('versions')}>{t('Versions ({count})', { count: version?.number ?? 1 })}</ActionButton>
        <InputPageAction detail={detail} />
      </>}>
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
      <Section title={t('Check actions')} lead={t('In the order they run. The plan holds its actions: one made here, or copied in from a check action written alone, is its own, and changes with its versions.')}
        action={<>
          <ActionButton icon={<PlaylistAddOutlined />} onClick={() => open('check-input-plan-action-take')}>{t('Copy actions in…')}</ActionButton>
          <ActionButton icon={<AddOutlined />} variant="contained" busyKey="check-input-create" onClick={() => planActionNew(id)}>{t('New action in this plan')}</ActionButton>
        </>}>
        <ProblemLines problemList={problemListOfPart(problemList, 'action')} />
        <ReorderTable tableId="check-input-plan-action" rowList={actionRowList} rowKey={(row) => row.id} labelOf={(row) => row.nameShown || row.id}
          disabledWhy={store.busy[INPUT_SAVE_KEY] ? t('The last change is being saved: a moment.') : ''}
          onReorder={(next) => planActionCall('order', { id, idList: next.map((one) => one.id) }, { success: '', isDialogKept: true })}
          onRowClick={(row) => store.go(inputPlanActionPath(id, row.id))} empty="No action yet: make one in this plan, or copy one in."
          columnList={[
            { key: 'no', title: 'No.', isNum: true, isTight: true, render: (row) => row.index + 1 },
            { key: 'name', title: 'Check action', render: (row) => <InputName resource={row} /> },
            { key: 'check', title: 'Checks', isNoWrap: true, render: (row) => t(CHECK_LABEL[row.check] ?? '') },
            { key: 'source', title: 'Source table', render: (row) => row.tableBySide?.source?.logical ?? '' },
            { key: 'target', title: 'Target table', render: (row) => row.tableBySide?.target?.logical ?? '' },
            { key: 'identify', title: 'Rows found by', isNoWrap: true, render: (row) => (row.check === 'row-compare' ? inputIdentifyText({ by: row.identifyBy }, t).split(':')[0] : '') },
            { key: 'problem', title: 'To put right', isNoWrap: true, render: (row) => <Stack direction="row" spacing={0.5}>{row.isDisabled && <StatusChip status="warning" label="Switched off" />}<ProblemChip one={row} /></Stack> },
            { key: 'out', title: '', isTight: true, render: (row) => (
              <RowActions slotList={[{ key: 'out', node: (
                <Tooltip title={t('Take it out of this plan')} disableInteractive>
                  <IconButton size="small" aria-label={t('Take it out of this plan')} onClick={(event) => { event.stopPropagation(); planActionCall('remove', { id, action: row.id }, { success: 'Taken out of the plan.', isDialogKept: true }); }}>
                    <RemoveCircleOutline sx={{ fontSize: 17 }} />
                  </IconButton>
                </Tooltip>
              ) }]} />
            ) },
          ]} />
        {isLocked && <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>{t('Version {number} is kept as it is: a change here makes version {next}.', { number: version.number, next: version.number + 1 })}</Typography>}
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

// check actions written alone, copied into the plan (each its own afterwards, following nothing)
const PlanActionTake = observer(function PlanActionTake({ id, onClose }) {
  const [chosenList, setChosenList] = useState([]);
  const itemList = store.inputResourceList.filter((one) => one.kind === 'action').map((one) => ({ id: one.id, name: inputNameOf(one, t),
    sub: [one.tableBySide?.source?.logical, one.tableBySide?.target?.logical].filter(Boolean).join(' → '), note: t(CHECK_LABEL[one.check] ?? '') }));
  return (
    <FormDialog title={t('Copy actions into the plan')} width="md" actionLabel={t('Copy {count}', { count: chosenList.length })} busyKey={INPUT_SAVE_KEY} isDisabled={!chosenList.length}
      actionWhy={t('Tick the actions to copy in.')} onClose={onClose}
      lead={t('The check actions written alone in this tool. Those ticked are copied to the end of the plan, in the order they stand here: each is the plan\'s own from then on, and follows nothing of the action it was copied from.')}
      onAction={() => planActionCall('take', { id, actionList: itemList.filter((one) => chosenList.includes(one.id)).map((one) => one.id) }, { success: 'Copied in.' })}>
      <NameTickList itemList={itemList} valueList={chosenList} onChange={setChosenList} height={340} placeholder="Find an action by its name or its tables" empty="No check action is written alone yet." />
    </FormDialog>
  );
});

// ---------- the panel of its versions

const MODE_LIST = [
  { value: 'versions', label: 'Versions', icon: HistoryOutlined, tip: 'Its versions: each with its alias and note, one read, the latest saved as a new version' },
  { value: 'compare', label: 'Compare', icon: CompareArrowsOutlined, tip: 'Two of its versions compared' },
];

// the latest version kept as it is, with what is said of it: a draft until Save as a new version
function VersionSaveCard({ id, latest }) {
  const [form, setForm] = useState({ alias: latest.alias ?? '', note: '' });
  const isKept = Boolean(latest.isLocked);
  return (
    <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 1.5, bgcolor: 'background.paper' }}>
      <Stack spacing={1.25}>
        <Typography variant="subtitle2">{isKept ? t('Version {number} is kept as it is', { number: latest.number }) : t('Version {number} is being written', { number: latest.number })}</Typography>
        <Typography variant="body2" color="text.secondary">
          {isKept ? t('Every version is kept as it is. The next change of the plan makes version {next}, from this one.', { next: latest.number + 1 })
            : t('Every change of the plan goes into it. Saved as a new version, it is kept as it is from then on, read and compared, never changed; the next change makes version {next}.', { next: latest.number + 1 })}
        </Typography>
        {!isKept && (
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.25} sx={{ alignItems: { md: 'flex-start' } }}>
            <TextField size="small" label={t('Alias (optional)')} value={form.alias} onChange={(event) => setForm({ ...form, alias: event.target.value })} placeholder={t('as sent, after review…')}
              slotProps={{ inputLabel: { shrink: true }, htmlInput: { maxLength: 64 } }} sx={{ width: { md: 220 } }} />
            <TextField size="small" label={t('What it is (optional)')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })}
              slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: 1 }} />
            <ActionButton icon={<LibraryAddOutlined />} variant="contained" busyKey="check-input-version-save" sx={{ flex: 'none' }}
              onClick={() => planVersionSave(id, { note: form.note.trim(), alias: form.alias.trim() })}>{t('Save as a new version')}</ActionButton>
          </Stack>
        )}
      </Stack>
    </Box>
  );
}

const CheckInputVersions = observer(function CheckInputVersions({ id, mode: modeStart, onClose }) {
  const [data, setData] = useState(null);
  const [mode, setMode] = useState(() => modeStart ?? uiState.get('version-panel.mode'));
  const [chosen, setChosen] = useState(null);
  const [read, setRead] = useState(null);
  const [compareStart, setCompareStart] = useState(null);
  useEffect(() => {
    let isCurrent = true;
    store.call('check-input/versioned-plan/version/list', { id }).then((out) => { if (isCurrent) setData(out); }).catch((error) => { if (isCurrent) setData({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [id, store.refreshCount]);
  useEffect(() => {
    if (!chosen) { setRead(null); return undefined; }
    let isCurrent = true;
    store.call('check-input/versioned-plan/version/get', { id, version: chosen }).then((out) => { if (isCurrent) setRead(out); }).catch((error) => { if (isCurrent) setRead({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [id, chosen, store.refreshCount]);
  const modeSet = (next) => { setMode(next); uiState.set('version-panel.mode', next); };
  const versionList = data?.versionList ?? [];
  const latest = data?.latest;
  const compareOpen = (before, after) => { setCompareStart({ before, after }); modeSet('compare'); };
  const rowList = [...versionList].reverse();
  return (
    <DetailDialog title={t('Versions of {name}', { name: latest?.name ?? '' })} onClose={onClose} isLarge
      lead={t('The history of the plan, the latest first. It is linear: only the latest version is changed; once saved as a new version it is kept as it is, and the next change makes the version after it.')}
      headerActions={<PageModeSwitch value={mode} onChange={modeSet} label="What the panel shows" modeList={MODE_LIST} />}>
      {!data ? <Empty>{t('Reading…')}</Empty> : data.error ? <Empty>{data.error}</Empty> : mode === 'compare' ? (
        <VersionComparePane key={JSON.stringify(compareStart)} start={compareStart}
          versionList={versionList.map((one) => ({ value: String(one.number), number: one.number, alias: one.alias, isLatest: one.isLatest }))}
          load={(before, after, context) => store.call('check-input/versioned-plan/version/compare', { id, before, after, context })} />
      ) : (
        <Stack spacing={1.5} sx={{ flex: 1, minHeight: 0 }}>
          <VersionSaveCard key={`${latest.versionId}:${latest.isLocked}`} id={id} latest={latest} />
          <Box sx={{ flex: '0 1 auto', maxHeight: read ? '42%' : 'none', minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
            <DataTable tableId="check-input-version" rowList={rowList} rowKey={(row) => row.versionId} chosenKey={chosen ? rowList.find((one) => String(one.number) === chosen)?.versionId : null}
              onRowClick={(row) => setChosen(String(row.number))}
              columnList={[
                { key: 'number', title: 'Version', isNoWrap: true, isNum: true, render: (row) => row.number },
                { key: 'alias', title: 'Alias', isNoWrap: true, render: (row) => <AliasCell alias={row.alias} busyKey="check-input-version-alias" onSave={(alias) => planVersionAliasSet(id, row.number, alias)} /> },
                { key: 'time', title: 'Last written', isNoWrap: true, render: (row) => <TimeText value={row.timeWritten ?? row.time} /> },
                { key: 'state', title: 'State', isNoWrap: true, render: (row) => (row.isLocked ? <Chip size="small" icon={<LockOutlined sx={{ fontSize: 14 }} />} label={t('kept as it is')} sx={{ height: 22 }} />
                  : <StatusChip status="running" label="being written" />) },
                { key: 'actionCount', title: 'Check actions', isNum: true, render: (row) => row.actionCount },
                { key: 'note', title: 'Note', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.note}</Typography> },
                { key: 'act', title: '', isNoWrap: true, render: (row) => (
                  <RowActions slotList={[
                    { key: 'read', width: 128, node: <ActionButton size="small" icon={<ArticleOutlined />} onClick={(event) => { event.stopPropagation(); setChosen(String(row.number)); }}>Read the version</ActionButton> },
                    { key: 'compare', width: 150, node: <ActionButton size="small" icon={<CompareArrowsOutlined />} disabled={row.number === 1} disabledWhy={t('The first version has none before it.')}
                      onClick={(event) => { event.stopPropagation(); compareOpen(String(row.number - 1), String(row.number)); }}>{t('With the one before')}</ActionButton> },
                  ]} />) },
              ]} />
          </Box>
          {read && (
            <Stack spacing={0.75} sx={{ flex: 1, minHeight: 0 }}>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                <Typography variant="subtitle2">{read.error ? read.error : t('{version}, as it was: read only', { version: versionLabel({ ...read.version }) })}</Typography>
                <Box sx={{ flex: 1 }} />
                <ActionButton size="small" onClick={() => setChosen(null)}>{t('Close')}</ActionButton>
              </Stack>
              {!read.error && <Box sx={{ flex: 1, minHeight: 160, display: 'flex', flexDirection: 'column' }}><CodeEditor value={read.text} lang="text" isReadOnly label={t('The plan of the version')} /></Box>}
            </Stack>
          )}
        </Stack>
      )}
    </DetailDialog>
  );
});

export const checkInputVersionedPlanDialogs = { 'check-input-plan-action-take': PlanActionTake, 'check-input-versions': CheckInputVersions };

// what the page of an action a versioned plan holds says of the version a change of it goes into
export const PlanActionVersionNote = ({ version }) => (version?.isLocked
  ? <Alert severity="info" sx={{ py: 0 }}>{t('Version {number} of the plan is kept as it is: a change here makes version {next}.', { number: version.number, next: version.number + 1 })}</Alert>
  : null);
