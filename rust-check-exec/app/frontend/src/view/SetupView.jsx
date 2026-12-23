// The setup (doc/chk_impl_exec_tool.md#the-setup): the three things a run is made of, each a step of one
// short page: the check plan, the connections of the two databases, the output folder. Then Start.
// Nothing else is set here, on purpose: the tool runs on production, and every setting more is a slip more.
//
// **What there is to choose from is listed** (store.library: the files of the folders the config file names,
// read and judged by what they say, and those chosen from elsewhere): a plan is chosen by a click on its row,
// a connection by putting it under its side from the one list of them (several under a side are accounts of one database:
// a pool for this run). With no config file the lists start empty and each file is chosen through the
// system's dialog. The output folder is as the config file says: shown, fixed (greyed out, saying why) or hidden.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ArrowDownwardOutlined from '@mui/icons-material/ArrowDownwardOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutlineOutlined from '@mui/icons-material/DeleteOutlineOutlined';
import DragIndicatorOutlined from '@mui/icons-material/DragIndicatorOutlined';
import DriveFileRenameOutlineOutlined from '@mui/icons-material/DriveFileRenameOutlineOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import MoreHorizOutlined from '@mui/icons-material/MoreHorizOutlined';
import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import LooksOneOutlined from '@mui/icons-material/LooksOneOutlined';
import PlayArrowRounded from '@mui/icons-material/PlayArrowRounded';
import PlaylistPlayOutlined from '@mui/icons-material/PlaylistPlayOutlined';
import RadioButtonCheckedOutlined from '@mui/icons-material/RadioButtonCheckedOutlined';
import RadioButtonUncheckedOutlined from '@mui/icons-material/RadioButtonUncheckedOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import { ActionButton, ActionMenu, SelectField, WhyDisabled } from '@wwf971/react-comp-misc/mui';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { filePick, folderPick, isWindow } from '../api.js';
import { said, t } from '../i18n.js';
import { connectionAdd, connectionFileUpdate, connectionListAdd, connectionRemove, connectionSecretSet, connectionTest, libraryScan, outDirSet, planChoose, planOpen, runActionSet, runStart, runWhatSet, startWhyList, store } from '../store.js';
import { hashShort, numberText, workerFromSaid } from './words.js';
import { PackLockAlert, PackLockLine } from './PackLock.jsx';

// a step of the setup: its number, what it is, what is set of it
const StepCard = observer(function StepCard({ number, title, lead, action, children }) {
  return (
    <Paper variant="outlined" component="section" sx={{ px: 2, pt: 1.25, pb: 1.5 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, mb: 1 }}>
        <Box sx={{ flex: 'none', width: 22, height: 22, borderRadius: '50%', display: 'grid', placeItems: 'center', bgcolor: 'text.primary', color: 'background.paper', fontSize: 12.5, fontWeight: 600 }}>{number}</Box>
        <Typography component="h2" sx={{ flex: 'none', fontSize: 15, fontWeight: 600, whiteSpace: 'nowrap' }}>{t(title)}</Typography>
        {lead && <Typography color="text.secondary" title={t(lead)} sx={{ flex: '1 1 0', fontSize: 12.5, minWidth: 0 }} noWrap>{t(lead)}</Typography>}
        {!lead && <Box sx={{ flex: 1 }} />}
        {action}
      </Box>
      {children}
    </Paper>
  );
});

// A path of the disk: typed (or pasted) and taken when the field is left or Enter is pressed, or chosen
// through the system's dialog. What is typed is a draft until then: nothing is asked letter by letter
const PathField = observer(function PathField({ value, onCommit, label, placeholder, chooseLabel = 'Choose…', onChoose, busyKey, disabled, disabledWhy }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => { setDraft(value); }, [value]);
  const commit = () => { if (draft.trim() !== value) onCommit(draft.trim()); };
  const field = (
    <TextField value={draft} label={t(label)} placeholder={placeholder} disabled={disabled} spellCheck={false} autoComplete="off"
      onChange={(event) => setDraft(event.target.value)} onBlur={commit}
      onKeyDown={(event) => { if (event.key === 'Enter') commit(); if (event.key === 'Escape') setDraft(value); }}
      slotProps={{ htmlInput: { 'aria-label': t(label), style: { textOverflow: 'ellipsis' } } }} />
  );
  return (
    <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
      {/* greyed out, it says why under the pointer (a field takes no pointer while it is disabled) */}
      {disabled && disabledWhy ? <WhyDisabled why={disabledWhy} sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>{field}</WhyDisabled> : field}
      {isWindow && <ActionButton busyKey={busyKey} disabled={disabled} disabledWhy={disabledWhy} onClick={onChoose} sx={{ flex: 'none' }}>{chooseLabel}</ActionButton>}
    </Box>
  );
});

const countChip = (count, word, color) => (count > 0 ? <Chip key={word} label={t(word, { count })} color={color} sx={{ height: 22 }} /> : null);

// the file a thing of a list lies in, said after its name: its path inside its folder; one chosen from
// elsewhere said so, its whole path under the pointer
const FileSaid = observer(function FileSaid({ item }) {
  return (
    <Typography component="span" color="text.secondary" title={item.path} noWrap sx={{ fontSize: 12, minWidth: 0, flexShrink: 2 }}>
      {item.file}{item.isExtra ? ` · ${t('chosen from elsewhere')}` : ''}
    </Typography>
  );
});

// the files of a folder that are not listed, said in one line; each with why under the pointer
const OtherLine = observer(function OtherLine({ folder }) {
  const list = store.library.otherList.filter((one) => one.folder === folder);
  if (!list.length) return null;
  const why = (one) => (one.misplaced ? t(one.kind === 'plan' ? 'a check plan file, in the folder of the connections' : 'a connection file, in the folder of the check plans') : said(one.why));
  return (
    <Tooltip disableInteractive title={<Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>{list.slice(0, 12).map((one) => <Box key={one.path}>{one.file}: {why(one)}</Box>)}</Box>}>
      <Typography color="text.secondary" tabIndex={0} sx={{ fontSize: 12, alignSelf: 'flex-start', textDecoration: 'underline dotted', cursor: 'help' }}>
        {t('{count} more files of the folder are not listed', { count: list.length })}
      </Typography>
    </Tooltip>
  );
});

// the rows of a list, in a box that scrolls once they are many
const ListBox = ({ children }) => (
  <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, maxHeight: 220, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>{children}</Box>
);

// ---------- 1 · the check plan

// a plan of the list: a click chooses it (its file read again, so what was changed by hand since is what runs)
const PlanRow = observer(function PlanRow({ file, plan, isChosen }) {
  const Mark = isChosen ? RadioButtonCheckedOutlined : RadioButtonUncheckedOutlined;
  return (
    <ButtonBase onClick={() => { if (!isChosen) planOpen(file.path, { id: plan.id, kind: plan.kind }); }} aria-pressed={isChosen}
      sx={{ width: '100%', justifyContent: 'flex-start', textAlign: 'left', gap: 1, px: 1, py: 0.5, minHeight: 34, bgcolor: isChosen ? 'action.selected' : 'transparent',
        '&:hover': { bgcolor: isChosen ? 'action.selected' : 'action.hover' }, '&:not(:last-child)': { borderBottom: 1, borderColor: 'divider' } }}>
      <Mark sx={{ fontSize: 17, flex: 'none', color: isChosen ? 'text.primary' : 'text.disabled' }} />
      <Typography component="span" noWrap sx={{ fontSize: 13.5, fontWeight: isChosen ? 600 : 400, minWidth: 0, flexShrink: 1 }}>{plan.name || plan.id}</Typography>
      <FileSaid item={file} />
      <Box sx={{ flex: 1 }} />
      {/* a plan as the app keeps it, exported as a YAML file: run as written, what its file alone cannot say left out */}
      {file.source === 'check-plan' && (
        <Tooltip disableInteractive title={t('A migration check plan exported from the app as a YAML file: run as it is written. What needs something the file does not hold is left out, and said.')}>
          <Chip label={t('app plan')} variant="outlined" sx={{ height: 18, fontSize: 11, flex: 'none' }} />
        </Tooltip>
      )}
      <Typography component="span" color="text.secondary" noWrap sx={{ fontSize: 12, flex: 'none' }}>
        {t('{count} actions', { count: plan.actionCount })}{(file.leftOutList ?? []).length > 0 ? ` · ${t('{count} left out', { count: file.leftOutList.length })}` : ''}{plan.versionList.length > 1 ? ` · ${t('{count} versions', { count: plan.versionList.length })}` : ''}
      </Typography>
    </ButtonBase>
  );
});

// What a run started now runs of the plan chosen: every check item in turn, or one of them alone (its results
// into a folder of its own: step 3 says which). A state of two sides, both in sight; one alone: which one
const RUN_WHAT_LIST = [
  { value: 'all', label: 'Every check item', icon: PlaylistPlayOutlined, tip: 'Every check item of the plan, one at a time, each when you ask for it: all into one folder of the run' },
  { value: 'one', label: 'One check item', icon: LooksOneOutlined, tip: 'One check item chosen here, run alone: its results into a folder of its own' },
];

const RunWhat = observer(function RunWhat({ chosen }) {
  const isOne = store.runWhat === 'one';
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', rowGap: 0.75, minHeight: 34 }}>
      <Typography sx={{ fontSize: 13.5, flex: 'none' }}>{t('What is run')}</Typography>
      <PageModeSwitch value={store.runWhat} onChange={runWhatSet} label="What is run" modeList={RUN_WHAT_LIST} />
      {isOne && (
        <SelectField label={t('Check item')} isCompact fullWidth={false} sx={{ minWidth: 300, flex: '1 1 300px', maxWidth: 460 }} value={store.runAction?.id ?? ''}
          optionList={chosen.actionList.map((one) => ({ value: one.id, label: `${one.order} · ${one.name}` }))}
          onChange={runActionSet} />
      )}
      {!isOne && <Typography color="text.secondary" sx={{ fontSize: 12.5, minWidth: 0 }}>{t('one at a time, in their order')}</Typography>}
    </Box>
  );
});

const PlanStep = observer(function PlanStep() {
  const plan = store.setup?.plan;
  const chosen = plan?.chosen;
  const config = store.config;
  const rowList = store.library.planList.flatMap((file) => (file.planList ?? []).map((one) => ({ file, plan: one })));
  const choose = async () => {
    const path = await filePick({ title: t('The check plan file'), name: t('Check plan (a plan file, or a pack of Migration check input)'), extensionList: ['yaml', 'yml', 'zip'] });
    if (path) planOpen(path);
  };
  const described = plan?.planList.find((one) => one.kind === chosen?.kind && one.id === chosen?.id);
  const versionList = described?.versionList ?? [];
  // the folder as its config file says it: short, and what a person finds in config.yaml
  const folder = config?.planFolder?.said;
  return (
    <StepCard number={1} title="Check plan" lead={folder ? t('The plan files of {folder}: choose the one to run', { folder }) : 'The plan file the app writes: Export › For the execution tool…'}
      action={(
        <Box sx={{ display: 'flex', gap: 0.5, flex: 'none' }}>
          {config?.state === 'sound' && (
            <Tooltip title={t('Read the folders again')} disableInteractive>
              <IconButton size="small" aria-label={t('Read the folders again')} onClick={libraryScan}><RefreshOutlined sx={{ fontSize: 17 }} /></IconButton>
            </Tooltip>
          )}
          <ActionButton variant="text" isCompact busyKey="plan" icon={<AddOutlined />} onClick={choose}>{rowList.length ? 'Another file…' : 'Choose a plan file…'}</ActionButton>
        </Box>
      )}>
      {rowList.length > 0 && (
        <ListBox>
          {rowList.map(({ file, plan: one }) => (
            <PlanRow key={`${file.path}:${one.kind}:${one.id}`} file={file} plan={one} isChosen={plan?.file.path === file.path && chosen?.id === one.id && chosen?.kind === one.kind} />
          ))}
        </ListBox>
      )}
      {!rowList.length && (
        <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>
          {folder ? t('The folder holds no check plan file yet. Put one there (the app writes it: Export › For the execution tool…) and read the folders again, or choose one elsewhere.')
            : t('No plan is chosen yet.')}
        </Typography>
      )}
      <Box sx={{ mt: 0.5, display: 'flex' }}><OtherLine folder="plan" /></Box>
      {plan && (
        <Box sx={{ mt: 1, display: 'flex', flexDirection: 'column', gap: 1 }}>
          {/* a pack and its lock: changed since it was locked, a red warning above the rest; intact, a quiet line */}
          <PackLockAlert integrity={plan.file.integrity} />
          <PackLockLine integrity={plan.file.integrity} />
          {chosen && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', rowGap: 0.75 }}>
              <Typography sx={{ fontSize: 14, fontWeight: 600, minWidth: 0, overflowWrap: 'anywhere' }}>{chosen.name}</Typography>
              {versionList.length > 1 && (
                <SelectField label={t('Version')} isCompact fullWidth={false} sx={{ minWidth: 190 }} value={chosen.version?.number ?? ''}
                  optionList={versionList.map((one) => ({
                    value: one.number,
                    label: `${t('Version {number}', { number: one.number })}${one.alias ? ` · ${one.alias}` : ''}${one.number === versionList.length ? ` · ${t('latest')}` : ''}`,
                  })).reverse()}
                  onChange={(number) => planChoose(chosen.kind, chosen.id, Number(number))} />
              )}
              {versionList.length === 1 && <Chip label={t('Version {number}', { number: 1 })} sx={{ height: 22 }} />}
              <Chip label={t('{count} actions', { count: chosen.actionList.length })} sx={{ height: 22 }} />
              {countChip(chosen.leftOutList.length, '{count} left out', 'warning')}
              {countChip(chosen.errorCount, '{count} errors', 'error')}
              {countChip(chosen.warningCount, '{count} warnings', 'warning')}
              <Box sx={{ flex: 1 }} />
              <ActionButton variant="text" isCompact onClick={() => store.dialogOpen('plan')}>Read the plan…</ActionButton>
            </Box>
          )}
          {chosen && (
            <Typography color="text.secondary" sx={{ fontSize: 12.5, overflowWrap: 'anywhere' }}>
              {t('{source} → {target}', { source: chosen.sideName.source || t('Source'), target: chosen.sideName.target || t('Target') })}
              {' · '}{t('Hash of the plan')}: <Box component="span" sx={{ userSelect: 'all' }}>{hashShort(chosen.hash)}</Box>
              {chosen.version && !chosen.version.isLocked && ` · ${t('this version is still being written in Migration check input')}`}
            </Typography>
          )}
          {chosen && chosen.actionList.length > 0 && <RunWhat chosen={chosen} />}
          {chosen?.errorCount > 0 && (
            <Alert severity="error" sx={{ py: 0 }} action={<ActionButton variant="text" isCompact onClick={() => store.dialogOpen('plan', { tab: 'problem' })}>See them…</ActionButton>}>
              {t('The plan has errors: it does not run until it has none. Correct it in the app, and write its file again.')}
            </Alert>
          )}
          {plan.refusedList.length > 0 && (
            <Alert severity="warning" sx={{ py: 0 }}>
              {t('{count} files of the pack could not be read and are left out: {first}', { count: plan.refusedList.length, first: `${plan.refusedList[0].file}: ${plan.refusedList[0].why}` })}
            </Alert>
          )}
        </Box>
      )}
    </StepCard>
  );
});

// ---------- 2 · the two databases

// the secret a connection asks for, typed here and kept in memory: taken when the field is left or Enter is pressed
const SecretField = observer(function SecretField({ connection, name }) {
  const [draft, setDraft] = useState('');
  const isGiven = connection.secretGiven.includes(name);
  const label = name === 'password' ? 'Password' : name === 'clientSecret' ? 'Client secret' : 'Token';
  const commit = () => {
    if (!draft) return;
    connectionSecretSet(connection.id, { [name]: draft });
    setDraft('');
  };
  return (
    <TextField type="password" value={draft} label={t(label)} placeholder={isGiven ? t('given (type to change it)') : ''} autoComplete="off" sx={{ maxWidth: 260 }}
      onChange={(event) => setDraft(event.target.value)} onBlur={commit} onKeyDown={(event) => { if (event.key === 'Enter') commit(); }}
      slotProps={{ inputLabel: { shrink: true }, htmlInput: { 'aria-label': `${connection.name}: ${t(label)}` } }} />
  );
});

// how much a run asks of the connection's database: the batches it carries at once, the rows a request
// reads; changed in a dialog
const ThroughputLine = observer(function ThroughputLine({ connection }) {
  const throughput = connection.throughput ?? {};
  const workers = connection.workers;
  const rows = throughput.rowsPerRequest === 'auto' ? t('auto') : numberText(throughput.rowsPerRequest);
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, minWidth: 0 }}>
      <Typography color="text.secondary" sx={{ fontSize: 12.5, minWidth: 0, flex: 1 }}>
        {workers ? t('{count} batches at once ({from})', { count: workers.workerCount, from: t(workerFromSaid(workers.from)) }) : t('Batches at once: {said}', { said: throughput.workerPerConnection === 'auto' ? t('auto') : throughput.workerPerConnection })}
        {' · '}{t('rows per request: {said}', { said: rows })}
      </Typography>
      <ActionButton variant="text" isCompact onClick={() => store.dialogOpen('connection-option', { id: connection.id })} sx={{ flex: 'none' }}>Change…</ActionButton>
    </Box>
  );
});

// what is asked of a connection chosen for a side, under its row: what it signs in with (typed here, or
// carried by its file), a test, how much a run asks of it, who it answered as
const ConnectionChosen = observer(function ConnectionChosen({ connection }) {
  const who = connection.who;
  return (
    <Box sx={{ pl: 4.25, pr: 1, pb: 0.75, display: 'flex', flexDirection: 'column', gap: 0.5 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', pt: 0.5 }}>
        {connection.secretList.map((name) => <SecretField key={name} connection={connection} name={name} />)}
        {connection.isSignIn && <ActionButton onClick={() => store.dialogOpen('signin', { id: connection.id, name: connection.name })}>{connection.secretGiven.includes('refreshToken') ? 'Sign in again…' : 'Sign in…'}</ActionButton>}
        <Box sx={{ flex: 1 }} />
        <ActionButton isCompact busyKey={`connection-test-${connection.id}`} disabled={Boolean(connection.lack)} disabledWhy={connection.lack ? t(connection.lack) : ''} onClick={() => connectionTest(connection.id)} sx={{ flex: 'none' }}>Test</ActionButton>
      </Box>
      <ThroughputLine connection={connection} />
      {who && (
        <Typography sx={{ fontSize: 12.5, display: 'flex', alignItems: 'flex-start', gap: 0.5, color: 'success.main' }}>
          <CheckCircleOutlined sx={{ fontSize: 15, mt: '1px' }} />
          <Box component="span" sx={{ color: 'text.secondary', overflowWrap: 'anywhere' }}>{t('It answers: user {user}{version}', { user: who.userId, version: who.version ? ` · Dataverse ${who.version}` : '' })}</Box>
        </Typography>
      )}
      {connection.error && (
        <Typography sx={{ fontSize: 12.5, display: 'flex', alignItems: 'flex-start', gap: 0.5, color: 'error.main' }}>
          <ErrorOutlineOutlined sx={{ fontSize: 15, mt: '1px' }} />
          <Box component="span" sx={{ overflowWrap: 'anywhere', userSelect: 'text' }}>{connection.error}</Box>
        </Typography>
      )}
      {/* its database does not answer the version of the Web API its file says, and answers another: taken by a press */}
      {connection.apiVersionFound && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          <Typography sx={{ fontSize: 12.5, color: 'warning.main', minWidth: 0, flex: 1 }}>
            {t('Its database does not answer the Web API {said}, but answers {found}.', { said: connection.apiVersion, found: connection.apiVersionFound })}
          </Typography>
          <ActionButton isCompact busyKey="connection-file" disabled={!connection.path} disabledWhy={t('It is carried by the plan file: it has no file of its own to change.')}
            onClick={async () => { const done = await connectionFileUpdate({ path: connection.path, connection: { apiVersion: connection.apiVersionFound } }); if (done) connectionTest(connection.id); }} sx={{ flex: 'none' }}>
            {t('Use {version}', { version: connection.apiVersionFound })}
          </ActionButton>
        </Box>
      )}
    </Box>
  );
});

// what is dragged of a connection: a file of the list ({ path } | { carried }), or one under a side ({ slotId, path, carried })
const DRAG_TYPE = 'application/x-chk-connection';
const dragStart = (payload) => (event) => {
  event.dataTransfer.setData(DRAG_TYPE, JSON.stringify(payload));
  event.dataTransfer.effectAllowed = 'move';
};
const dragRead = (event) => { try { return JSON.parse(event.dataTransfer.getData(DRAG_TYPE) || 'null'); } catch { return null; } };
const isConnectionDragged = (event) => [...(event.dataTransfer?.types ?? [])].includes(DRAG_TYPE);

// a connection put under a side: one of the list, or one under the other side (taken out there first)
async function connectionPut(side, payload) {
  if (!payload) return;
  if (payload.slotId) {
    const slot = (store.setup?.connectionList ?? []).find((one) => one.id === payload.slotId);
    if (!slot || slot.side === side) return;
    await connectionRemove(slot.id);
  }
  await connectionAdd(side, payload.carried ? { carried: payload.carried } : { path: payload.path });
}

// What is done to a connection file, the same wherever the connection is shown (in the list, under a side):
// renamed, changed, copied, removed. One a plan file carries, or one under a side with no file, has none of it
const ConnectionMenu = observer(function ConnectionMenu({ item }) {
  const noFileWhy = item.path ? '' : t('It is carried by the plan file: it has no file of its own to change.');
  const runWhy = store.setup?.isRunOpen ? t('A run is open: close it first.') : '';
  const why = noFileWhy || runWhy;
  const said = { path: item.path, name: item.name, file: item.file ?? item.path?.split(/[\\/]/).pop(), isExtra: Boolean(item.isExtra) };
  return (
    <ActionMenu label={t('What can be done with {name}', { name: item.name })} icon={<MoreHorizOutlined sx={{ fontSize: 18 }} />} sx={{ flex: 'none' }}
      itemList={[
        { id: 'rename', label: 'Rename…', detail: t('Its name, and the name of its file'), icon: <DriveFileRenameOutlineOutlined fontSize="small" />, disabled: Boolean(why), disabledWhy: why },
        { id: 'edit', label: 'Edit…', detail: t('Its database, the version of the Web API, how it signs in'), icon: <EditOutlined fontSize="small" />, disabled: Boolean(why), disabledWhy: why },
        { id: 'copy', label: 'Copy…', detail: t('A second connection file of the same, under another name'), icon: <ContentCopyOutlined fontSize="small" />, disabled: Boolean(noFileWhy), disabledWhy: noFileWhy },
        { id: 'delete', label: said.isExtra ? 'Take off the list…' : 'Delete…', detail: t(said.isExtra ? 'It was chosen from elsewhere: its file stays where it is' : 'Its file is removed from the folder'), icon: <DeleteOutlineOutlined fontSize="small" />,
          isDividerBefore: true, disabled: Boolean(why), disabledWhy: why },
      ]}
      onChoose={(chosen) => store.dialogOpen(chosen.id === 'edit' ? 'connection-new' : `connection-${chosen.id}`, chosen.id === 'edit' ? { path: said.path } : said)} />
  );
});

// what a connection is, in two lines: its name and how it signs in; its file, its database, its account
const ConnectionSaid = observer(function ConnectionSaid({ item, isBold = false }) {
  const file = item.file ?? (item.path ? item.path.split(/[\\/]/).pop() : t('carried by the plan file'));
  return (
    <Box sx={{ minWidth: 0, flex: 1, py: 0.25 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, minWidth: 0 }}>
        <Typography component="span" noWrap title={item.name} sx={{ fontSize: 13.5, fontWeight: isBold ? 600 : 400, minWidth: 0 }}>{item.name}</Typography>
        <Chip label={item.authKind} sx={{ height: 18, fontSize: 11, flex: 'none' }} />
        {item.apiVersion && item.apiVersion !== '9.2' && <Tooltip title={t('The version of the Web API its database is asked in')} disableInteractive><Chip label={`API ${item.apiVersion}`} variant="outlined" sx={{ height: 18, fontSize: 11, flex: 'none' }} /></Tooltip>}
        {(item.secretKept ?? []).length > 0 && (
          <Tooltip title={t('Its file carries what it signs in with: nothing is typed')} disableInteractive><Chip label={t('password in the file')} variant="outlined" sx={{ height: 18, fontSize: 11, flex: 'none' }} /></Tooltip>
        )}
        {item.isExtra && <Chip label={t('chosen from elsewhere')} variant="outlined" sx={{ height: 18, fontSize: 11, flex: 'none' }} />}
      </Box>
      {/* its file first: the name a person gave it tells two connections of one name apart */}
      <Typography color="text.secondary" noWrap title={[item.path || file, item.url, item.user].filter(Boolean).join(' · ')} sx={{ fontSize: 12 }}>
        {[file, item.url, item.user].filter(Boolean).join(' · ')}
      </Typography>
    </Box>
  );
});

// A connection of the list, not under a side yet: put under one by a button of its row, or dragged there
const ConnectionAvailable = observer(function ConnectionAvailable({ item }) {
  const from = item.carried ? { carried: item.carried } : { path: item.path };
  const runWhy = store.setup?.isRunOpen ? t('A run is open: close it first.') : '';
  return (
    <Box draggable={!runWhy} onDragStart={dragStart(from)}
      sx={{ display: 'flex', alignItems: 'center', gap: 0.75, pl: 1, pr: 0.5, minHeight: 42, cursor: runWhy ? 'default' : 'grab', '&:not(:last-child)': { borderBottom: 1, borderColor: 'divider' }, '&:hover': { bgcolor: 'action.hover' } }}>
      <DragIndicatorOutlined sx={{ fontSize: 16, color: 'text.disabled', flex: 'none' }} />
      <ConnectionSaid item={item} />
      <ActionButton variant="text" isCompact icon={<ArrowDownwardOutlined />} busyKey="connection-add-source" disabled={Boolean(runWhy)} disabledWhy={runWhy} onClick={() => connectionPut('source', from)} sx={{ flex: 'none' }}>Source</ActionButton>
      <ActionButton variant="text" isCompact icon={<ArrowDownwardOutlined />} busyKey="connection-add-target" disabled={Boolean(runWhy)} disabledWhy={runWhy} onClick={() => connectionPut('target', from)} sx={{ flex: 'none' }}>Target</ActionButton>
      <ConnectionMenu item={item} />
    </Box>
  );
});

// A connection under a side: what it is, what it still lacks, who it answered as; taken out by its cross
// (back into the list), or dragged out; dragged under the other side, it moves there
const ConnectionPlaced = observer(function ConnectionPlaced({ slot, item }) {
  const shown = { ...slot, file: item?.file, isExtra: item?.isExtra, secretKept: item?.secretKept };
  return (
    <Box draggable onDragStart={dragStart({ slotId: slot.id, path: slot.path, carried: slot.path ? undefined : slot.key })}
      sx={{ '&:not(:last-child)': { borderBottom: 1, borderColor: 'divider' }, bgcolor: 'action.selected' }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, pl: 1, pr: 0.5, minHeight: 42, cursor: 'grab' }}>
        <DragIndicatorOutlined sx={{ fontSize: 16, color: 'text.disabled', flex: 'none' }} />
        <ConnectionSaid item={shown} isBold />
        <ConnectionMenu item={shown} />
        <Tooltip title={t('Take it out: back into the list')} disableInteractive>
          <IconButton size="small" aria-label={t('Take {name} out', { name: slot.name })} onClick={() => connectionRemove(slot.id)}><CloseOutlined sx={{ fontSize: 17 }} /></IconButton>
        </Tooltip>
      </Box>
      <ConnectionChosen connection={slot} />
    </Box>
  );
});

// a place a connection is dropped into: marked while one is dragged over it
function useDrop(onDrop) {
  const [isOver, setIsOver] = useState(false);
  return {
    isOver,
    dropProps: {
      onDragOver: (event) => { if (isConnectionDragged(event)) { event.preventDefault(); event.dataTransfer.dropEffect = 'move'; setIsOver(true); } },
      onDragLeave: (event) => { if (!event.currentTarget.contains(event.relatedTarget)) setIsOver(false); },
      onDrop: (event) => { setIsOver(false); if (isConnectionDragged(event)) { event.preventDefault(); onDrop(dragRead(event)); } },
    },
  };
}

// A side: the connections put under it (several: accounts of one database, a pool for this run)
const SideBox = observer(function SideBox({ side, itemOf }) {
  const chosen = store.setup?.plan?.chosen;
  const slotList = (store.setup?.connectionList ?? []).filter((one) => one.side === side);
  const sideName = chosen?.sideName[side];
  const problem = store.setup?.environmentProblem?.[side];
  const { isOver, dropProps } = useDrop((payload) => connectionPut(side, payload));
  return (
    <Box sx={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 0.75 }} {...dropProps}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75, minHeight: 24 }}>
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t(side === 'source' ? 'Source' : 'Target')}</Typography>
        {sideName && <Typography color="text.secondary" sx={{ fontSize: 12.5, minWidth: 0 }} noWrap>{sideName}</Typography>}
        <Box sx={{ flex: 1 }} />
        {/* several under a side: accounts of one database, the batches of a run spread over them */}
        {slotList.length > 1 && <Chip label={t('A pool of {count} accounts', { count: slotList.length })} color={problem ? 'error' : 'default'} sx={{ height: 20, fontSize: 11.5, flex: 'none' }} />}
      </Box>
      <Box sx={{ border: 1, borderStyle: slotList.length ? 'solid' : 'dashed', borderColor: isOver ? 'primary.main' : 'divider', borderRadius: 1.5, minHeight: 64, overflow: 'hidden',
        bgcolor: isOver ? 'action.hover' : 'transparent', display: 'flex', flexDirection: 'column', justifyContent: slotList.length ? 'flex-start' : 'center' }}>
        {slotList.map((slot) => <ConnectionPlaced key={slot.id} slot={slot} item={itemOf(slot)} />)}
        {!slotList.length && (
          <Typography color="text.secondary" sx={{ fontSize: 12.5, px: 1.5, py: 1, textAlign: 'center' }}>
            {t(side === 'source' ? 'No connection of the source yet: press Source on one of the list, or drag it here.' : 'No connection of the target yet: press Target on one of the list, or drag it here.')}
          </Typography>
        )}
      </Box>
      {problem && (
        <Typography sx={{ fontSize: 12.5, display: 'flex', alignItems: 'flex-start', gap: 0.5, color: 'error.main' }}>
          <ErrorOutlineOutlined sx={{ fontSize: 15, mt: '1px' }} />
          <Box component="span" sx={{ overflowWrap: 'anywhere' }}>{said(problem)}</Box>
        </Typography>
      )}
    </Box>
  );
});

// what the batches at once of a run are held to
const LIMIT_SAID = {
  source: 'what the connections of the source carry',
  target: 'what the connections of the target carry',
  plan: 'the maximum the plan says',
  asked: 'the number asked for',
};

// The connections: **listed once, in a place of their own** (the connection files of the folder, those chosen
// from elsewhere, those the plan file carries), and put from there under the source or under the target, where
// one put is no longer in the list; taken out, it is back. Read again (Refresh): a file added is listed, one
// that is gone is taken out of its side too
const DatabaseStep = observer(function DatabaseStep() {
  const plan = store.setup?.workerPlan;
  const folder = store.config?.connectionFolder?.said;
  const slotList = store.setup?.connectionList ?? [];
  const carriedList = (store.setup?.plan?.carriedConnectionList ?? []).map((one) => ({ ...one, carried: one.key, path: '', file: t('carried by the plan file') }));
  const itemList = [...store.library.connectionList, ...carriedList];
  const slotOf = (item) => slotList.find((slot) => (item.carried ? !slot.path && slot.key === item.carried : slot.path === item.path));
  const itemOf = (slot) => itemList.find((item) => (slot.path ? item.path === slot.path : item.carried === slot.key));
  const freeList = itemList.filter((item) => !slotOf(item));
  const { isOver, dropProps } = useDrop((payload) => { if (payload?.slotId) connectionRemove(payload.slotId); });
  const fromFile = async () => {
    const path = await filePick({ title: t('A connection file'), name: t('Connection file'), extensionList: ['yaml', 'yml'] });
    if (!path) return;
    // listed with the others: put under a side like any of them (it is added to the list by being read once)
    await connectionListAdd(path);
  };
  return (
    <StepCard number={2} title="Database connections" lead={folder ? t('The connection files of {folder}: put those of each side under it (several: accounts of one database)', { folder }) : 'Put a connection under each side; several of one side are accounts of one database'}
      action={(
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.25, flex: 'none' }}>
          <Tooltip title={t('Read the folders again: a file added is listed, one that is gone is taken out')} disableInteractive>
            <IconButton size="small" aria-label={t('Read the folders again')} onClick={libraryScan}><RefreshOutlined sx={{ fontSize: 17 }} /></IconButton>
          </Tooltip>
          <ActionButton variant="text" isCompact icon={<AddOutlined />} onClick={fromFile}>A file from elsewhere…</ActionButton>
          <ActionButton variant="text" isCompact icon={<AddOutlined />} onClick={() => store.dialogOpen('connection-new', {})}>New connection…</ActionButton>
        </Box>
      )}>
      <Box {...dropProps} sx={{ display: 'flex', flexDirection: 'column', gap: 0.5, mb: 1.5 }}>
        <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75, minHeight: 22 }}>
          <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t('Connections')}</Typography>
          <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{t('{count} not under a side', { count: freeList.length })}</Typography>
        </Box>
        <Box sx={{ border: 1, borderColor: isOver ? 'primary.main' : 'divider', borderStyle: freeList.length ? 'solid' : 'dashed', borderRadius: 1.5, maxHeight: 216, overflowY: 'auto', overscrollBehaviorY: 'contain', bgcolor: isOver ? 'action.hover' : 'transparent' }}>
          {freeList.map((item) => <ConnectionAvailable key={item.carried ? `carried:${item.carried}` : item.path} item={item} />)}
          {!freeList.length && (
            <Typography color="text.secondary" sx={{ fontSize: 12.5, px: 1.5, py: 1.25, textAlign: 'center' }}>
              {t(itemList.length ? 'Every connection is under a side. One taken out comes back here.' : 'No connection yet: make one, or choose a connection file.')}
            </Typography>
          )}
        </Box>
        <Box sx={{ display: 'flex' }}><OtherLine folder="connection" /></Box>
      </Box>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 2 }}>
        <SideBox side="source" itemOf={itemOf} />
        <SideBox side="target" itemOf={itemOf} />
      </Box>
      {plan && (
        <Typography color="text.secondary" sx={{ mt: 1, fontSize: 12.5 }}>
          {t('Batches at once in the run: {count}, held to {limit}.', { count: plan.count, limit: t(LIMIT_SAID[plan.limitBy] ?? plan.limitBy) })}
        </Typography>
      )}
    </StepCard>
  );
});

// ---------- 3 · the output folder

// where a run started now would be written, and the last run of the plan there (gone on with when it is
// of this plan and not complete)
const OutputSaid = observer(function OutputSaid() {
  const state = store.outState;
  if (!state) return null;
  if (state.error) return <Typography sx={{ mt: 0.75, fontSize: 12.5, color: 'error.main', overflowWrap: 'anywhere' }}>{state.error}</Typography>;
  const last = state.lastRun;
  const canGoOn = last && last.isSamePlan && !last.isComplete;
  const whyList = startWhyList();
  const separator = (state.planDir ?? '').includes('\\') ? '\\' : '/';
  // one check item run alone (the folder said is of that one: state.actionId)
  const one = state.actionId ? store.runAction : null;
  return (
    <Box sx={{ mt: 0.75, display: 'flex', flexDirection: 'column', gap: 0.5 }}>
      <Typography color="text.secondary" sx={{ fontSize: 12.5, overflowWrap: 'anywhere', userSelect: 'text' }}>
        {one
          ? t(one.outputFolder ? 'Check item {order} alone is written into the folder it names in the plan file, each run a new folder of it: {dir}'
            : 'Check item {order} alone is written into a folder of its own in the folder of the plan (none is named for it in the plan file), each run a new folder of it: {dir}',
          { order: one.order, dir: `${state.planDir}${separator}${state.runFolderExample}` })
          : state.planDir
            ? t('A run started now is written into a new folder: {dir}', { dir: `${state.planDir}${separator}${state.runFolderExample}` })
            : t('Each plan has a folder of its own there, each run a new folder of it named by the time it starts.')}
      </Typography>
      {canGoOn && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography sx={{ fontSize: 12.5, color: 'info.main', minWidth: 0, flex: 1, overflowWrap: 'anywhere' }}>
            {one ? t('The last run of this check item there is not complete ({name}).', { name: last.name })
              : t('The last run of this plan there is not complete ({name}: {done} of {count} actions done).', { name: last.name, done: last.actionDoneCount, count: last.actionCount })}
          </Typography>
          <ActionButton isCompact busyKey="run-start" disabled={whyList.length > 0} disabledWhy={whyList} onClick={() => runStart(last.path)} sx={{ flex: 'none' }}>Go on with it</ActionButton>
        </Box>
      )}
    </Box>
  );
});

// the workbook of a check item written as it ends: on to start with (the config file may say otherwise)
const AutoExcelTick = observer(function AutoExcelTick() {
  const isOne = store.runWhat === 'one';
  return (
    <FormControlLabel sx={{ ml: -0.75, mr: 0, alignItems: 'flex-start' }}
      control={<Checkbox size="small" checked={store.isAutoExcel} onChange={(event) => { store.autoExcelSaid = event.target.checked; }} sx={{ p: 0.75 }} />}
      label={(
        <Box sx={{ pt: 0.5 }}>
          <Typography sx={{ fontSize: 13.5 }}>{t('Write an Excel workbook of the rows with problems as each check item ends')}</Typography>
          <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>
            {!store.isAutoExcel ? t('None is written by itself: Export… of a run writes them when asked.')
              : isOne ? t('Into the folder of the check item, beside the folder of its run. The window is locked while it is written.')
                : t('Into the folder the check item names in the plan file, else into export/ of the run. The window is locked while it is written.')}
          </Typography>
        </Box>
      )} />
  );
});

const OutputStep = observer(function OutputStep() {
  const field = store.outputField;
  // hidden: where the results go is the config file's, and not shown
  if (field === 'hidden') {
    return (
      <StepCard number={3} title="Results" lead="Where the results go is said by the config file">
        <AutoExcelTick />
      </StepCard>
    );
  }
  const choose = async () => {
    const path = await folderPick({ title: t('The folder the results are written under') });
    if (path) outDirSet(path);
  };
  const isFixed = field === 'fixed';
  return (
    <StepCard number={3} title="Output folder" lead="The folder the results are written under: a folder a plan, a new folder a run">
      <PathField value={isFixed ? store.setup?.output?.dir ?? '' : store.outDir} label="Output folder" onCommit={outDirSet} onChoose={choose} disabled={isFixed} disabledWhy={store.outputFixedWhy} />
      <OutputSaid />
      <AutoExcelTick />
    </StepCard>
  );
});

export const SetupView = observer(function SetupView() {
  const whyList = startWhyList();
  const isOne = store.runWhat === 'one';
  return (
    <>
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        <Box sx={{ maxWidth: 900, mx: 'auto', px: 2, py: 1.5, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
          <PlanStep />
          <DatabaseStep />
          <OutputStep />
        </Box>
      </Box>
      {/* the one thing to do next stays in sight, as at the foot of a run */}
      <Box component="footer" sx={{ flex: 'none', borderTop: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
        <Box sx={{ maxWidth: 900, mx: 'auto', px: 2, py: 1, display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <Typography color="text.secondary" sx={{ fontSize: 12.5, flex: 1, minWidth: 0 }}>
            {t(isOne ? 'The check item chosen is run at once, alone: what it finds goes into its own folder.' : 'The actions of the plan are then run one at a time: each when you ask for it.')}
          </Typography>
          <ActionButton variant="contained" busyKey="run-start" icon={<PlayArrowRounded />} disabled={whyList.length > 0} disabledWhy={whyList} onClick={() => runStart()} sx={{ minWidth: 150, height: 36 }}>
            {isOne ? 'Run this check item' : 'Start'}
          </ActionButton>
        </Box>
      </Box>
    </>
  );
});
