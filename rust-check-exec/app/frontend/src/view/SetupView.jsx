// The setup (doc/chk_impl_exec_tool.md#the-setup): the three things a run is made of, each a step of
// one short page: the check plan file, the connections of the two databases, the output folder. Then Start.
// Nothing else is set here, on purpose: the tool runs on production, and every setting more is a slip more.
// A config folder found at launch fixes them (doc/chk_impl_exec_tool.md#the-config-folder): shown filled,
// every control changing them greyed out saying why (store.fixedWhy); a secret is still typed here.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Paper from '@mui/material/Paper';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import PlayArrowRounded from '@mui/icons-material/PlayArrowRounded';
import { ActionButton, SelectField, WhyDisabled } from '@wwf971/react-comp-misc/mui';
import { filePick, folderPick, isWindow } from '../api.js';
import { t } from '../i18n.js';
import { connectionAdd, connectionRemove, connectionSecretSet, connectionTest, outDirSet, planChoose, planOpen, runStart, startWhyList, store } from '../store.js';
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

// a control that changes what a config folder fixes, greyed out in its mode, saying why (sx: the box's own,
// where it takes the control's place)
const fixedWrap = (control, sx) => (store.isFixed ? <WhyDisabled why={store.fixedWhy} sx={sx}>{control}</WhyDisabled> : control);

// ---------- 1 · the check plan

const PlanStep = observer(function PlanStep() {
  const plan = store.setup?.plan;
  const chosen = plan?.chosen;
  const choose = async () => {
    const path = await filePick({ title: t('The check plan file'), name: t('Check plan (a pack of Migration check input, or a plan file)'), extensionList: ['zip', 'yaml', 'yml'] });
    if (path) planOpen(path);
  };
  const described = plan?.planList.find((one) => one.kind === chosen?.kind && one.id === chosen?.id);
  const versionList = described?.versionList ?? [];
  return (
    <StepCard number={1} title="Check plan" lead="The file written by Migration check input: a pack (zip), or a plan file (yaml)">
      <PathField value={plan?.file.path ?? ''} label="Check plan file" busyKey="plan" onCommit={(path) => path && planOpen(path)} onChoose={choose} disabled={store.isFixed} disabledWhy={store.fixedWhy} />
      {plan && (
        <Box sx={{ mt: 1.5, display: 'flex', flexDirection: 'column', gap: 1 }}>
          {/* a pack and its lock: changed since it was locked, a red warning above the rest; intact, a quiet line */}
          <PackLockAlert integrity={plan.file.integrity} />
          <PackLockLine integrity={plan.file.integrity} />
          {plan.planList.length > 1 && fixedWrap(
            <SelectField label={t('Plan of the file')} value={chosen ? `${chosen.kind}:${chosen.id}` : ''} emptyLabel={t('Choose a plan')} disabled={store.isFixed}
              optionList={plan.planList.map((one) => ({ value: `${one.kind}:${one.id}`, label: `${one.name || one.id}${one.kind === 'plan' ? ` (${t('single')})` : ''}` }))}
              onChange={(value) => { const [kind, id] = String(value).split(':'); if (id) planChoose(kind, id); }} />,
            { display: 'flex', flexDirection: 'column' },
          )}
          {chosen && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', rowGap: 0.75 }}>
              <Typography sx={{ fontSize: 14, fontWeight: 600, minWidth: 0, overflowWrap: 'anywhere' }}>{chosen.name}</Typography>
              {versionList.length > 1 && fixedWrap(
                <SelectField label={t('Version')} isCompact fullWidth={false} sx={{ minWidth: 190 }} value={chosen.version?.number ?? ''} disabled={store.isFixed}
                  optionList={versionList.map((one) => ({
                    value: one.number,
                    label: `${t('Version {number}', { number: one.number })}${one.alias ? ` · ${one.alias}` : ''}${one.number === versionList.length ? ` · ${t('latest')}` : ''}`,
                  })).reverse()}
                  onChange={(number) => planChoose(chosen.kind, chosen.id, Number(number))} />,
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
          {chosen?.errorCount > 0 && (
            <Alert severity="error" sx={{ py: 0 }} action={<ActionButton variant="text" isCompact onClick={() => store.dialogOpen('plan', { tab: 'problem' })}>See them…</ActionButton>}>
              {t('The plan has errors: it does not run until it has none. Correct it in Migration check input, and write the file again.')}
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
      <ActionButton variant="text" isCompact disabled={store.isFixed} disabledWhy={store.fixedWhy} onClick={() => store.dialogOpen('connection-option', { id: connection.id })} sx={{ flex: 'none' }}>Change…</ActionButton>
    </Box>
  );
});

const ConnectionRow = observer(function ConnectionRow({ connection }) {
  const who = connection.who;
  const hasSecret = connection.secretList.length > 0 || connection.isSignIn;
  return (
    <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, px: 1.25, py: 1, display: 'flex', flexDirection: 'column', gap: 0.5 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
        <Typography sx={{ fontSize: 13.5, fontWeight: 600, minWidth: 0 }} noWrap title={connection.name}>{connection.name}</Typography>
        <Chip label={connection.authKind} sx={{ height: 20, fontSize: 11.5, flex: 'none' }} />
        <Box sx={{ flex: 1 }} />
        <ActionButton isCompact busyKey={`connection-test-${connection.id}`} disabled={Boolean(connection.lack)} disabledWhy={connection.lack ? t(connection.lack) : ''} onClick={() => connectionTest(connection.id)} sx={{ flex: 'none' }}>Test</ActionButton>
        {store.isFixed ? fixedWrap(
          <IconButton size="small" disabled aria-label={t('Take {name} out', { name: connection.name })} sx={{ m: -0.5, ml: 0 }}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>,
        ) : (
          <Tooltip title={t('Take this connection out')} disableInteractive>
            <IconButton size="small" aria-label={t('Take {name} out', { name: connection.name })} onClick={() => connectionRemove(connection.id)} sx={{ m: -0.5, ml: 0 }}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
          </Tooltip>
        )}
      </Box>
      <Typography color="text.secondary" sx={{ fontSize: 12.5, overflowWrap: 'anywhere', userSelect: 'text' }}>
        {connection.url}{connection.user ? ` · ${connection.user}` : ''}
      </Typography>
      {hasSecret && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', pt: 0.75 }}>
          {connection.secretList.map((name) => <SecretField key={name} connection={connection} name={name} />)}
          {connection.isSignIn && <ActionButton onClick={() => store.dialogOpen('signin', { id: connection.id, name: connection.name })}>{connection.secretGiven.includes('refreshToken') ? 'Sign in again…' : 'Sign in…'}</ActionButton>}
        </Box>
      )}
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
    </Box>
  );
});

const SideColumn = observer(function SideColumn({ side }) {
  const [anchor, setAnchor] = useState(null);
  const chosen = store.setup?.plan?.chosen;
  const list = (store.setup?.connectionList ?? []).filter((one) => one.side === side);
  const carriedList = store.setup?.plan?.carriedConnectionList ?? [];
  const fromFile = async () => {
    setAnchor(null);
    const path = await filePick({ title: t(side === 'source' ? 'The connection file of the source database' : 'The connection file of the target database'), name: t('Connection file'), extensionList: ['yaml', 'yml'] });
    if (path) connectionAdd(side, { path });
  };
  const sideName = chosen?.sideName[side];
  return (
    <Box sx={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75 }}>
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t(side === 'source' ? 'Source' : 'Target')}</Typography>
        {sideName && <Typography color="text.secondary" sx={{ fontSize: 12.5 }} noWrap>{sideName}</Typography>}
      </Box>
      {list.map((connection) => <ConnectionRow key={connection.id} connection={connection} />)}
      <Box>
        <ActionButton busyKey={`connection-add-${side}`} icon={<AddOutlined />} variant={list.length ? 'text' : 'outlined'} disabled={store.isFixed} disabledWhy={store.fixedWhy}
          onClick={(event) => (carriedList.length ? setAnchor(event.currentTarget) : fromFile())}>
          {list.length ? 'Add another account…' : 'Choose the connection file…'}
        </ActionButton>
        <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
          <MenuItem onClick={fromFile}>{t('A connection file…')}</MenuItem>
          {carriedList.map((one) => (
            <MenuItem key={one.key} onClick={() => { setAnchor(null); connectionAdd(side, { carried: one.key }); }}>
              {t('{name}, carried by the plan file', { name: one.name })}
            </MenuItem>
          ))}
        </Menu>
      </Box>
    </Box>
  );
});

// what holds the batches at once of a run to their number
const LIMIT_SAID = {
  source: 'what the connections of the source carry',
  target: 'what the connections of the target carry',
  plan: 'the most the plan allows (maxConcurrency)',
  asked: 'as asked',
};

const DatabaseStep = observer(function DatabaseStep() {
  const plan = store.setup?.workerPlan;
  return (
    <StepCard number={2} title="Database connections" lead="A connection file of each side, as the other tools export it; its secret is typed here and kept nowhere">
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 2 }}>
        <SideColumn side="source" />
        <SideColumn side="target" />
      </Box>
      {plan && (
        <Typography color="text.secondary" sx={{ mt: 1.25, fontSize: 12.5 }}>
          {t('Batches at once in the run: {count}, held to {limit}.', { count: plan.count, limit: t(LIMIT_SAID[plan.limitBy] ?? plan.limitBy) })}
        </Typography>
      )}
    </StepCard>
  );
});

// ---------- 3 · the output folder

// the output folder of the mode of a config folder: a new folder of it each Start, named by the time
const OutputFixed = observer(function OutputFixed() {
  const config = store.config;
  return (
    <StepCard number={3} title="Output folder" lead="A new folder of the config folder each Start: runs never meet">
      <PathField value={config.dir} label="Output folder" onCommit={() => {}} disabled disabledWhy={store.fixedWhy} />
      <Typography color="text.secondary" sx={{ mt: 0.75, fontSize: 12.5, overflowWrap: 'anywhere' }}>
        {t('Each Start writes its run into a new folder here, named by the time it starts.')}{' '}
        {/* the name kept on one line */}
        <Box component="span" sx={{ whiteSpace: 'nowrap' }}>{t('One started now: {name}', { name: config.runFolderExample })}</Box>
      </Typography>
    </StepCard>
  );
});

const OutputStep = observer(function OutputStep() {
  const state = store.outState;
  if (store.isFixed) return <OutputFixed />;
  const choose = async () => {
    const path = await folderPick({ title: t('The output folder of the run') });
    if (path) outDirSet(path);
  };
  const run = state?.run;
  const line = !state ? null
    : state.error ? { tone: 'error.main', text: state.error }
      : state.state === 'new' ? { tone: 'text.secondary', text: t('Not there yet: the tool makes it when the run starts.') }
        : state.state === 'empty' ? { tone: 'text.secondary', text: t('Empty: the run is written into it.') }
          : state.state === 'taken' ? { tone: 'error.main', text: t('Not empty: a run is written into a folder that is empty, or not there yet.') }
            : run?.isSamePlan ? { tone: 'info.main', text: t('It holds a run of this plan, {done} of {count} actions done: the run is gone on with, what is done is kept.', { done: run.actionDoneCount, count: run.actionCount }) }
              : { tone: 'error.main', text: t('It holds a run of another plan: {name} · {hash}.', { name: run?.planName, hash: hashShort(run?.planHash) }) };
  return (
    <StepCard number={3} title="Output folder" lead="Where the results are written: empty, or not there yet">
      <PathField value={store.outDir} label="Output folder" onCommit={outDirSet} onChoose={choose} />
      {line && <Typography sx={{ mt: 0.75, fontSize: 12.5, color: line.tone, overflowWrap: 'anywhere' }}>{line.text}</Typography>}
    </StepCard>
  );
});

export const SetupView = observer(function SetupView() {
  const whyList = startWhyList();
  // fixed by a config folder, every Start is a new folder: never a run gone on with
  const isResume = !store.isFixed && store.outState?.state === 'run' && store.outState.run?.isSamePlan;
  return (
    <>
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        <Box sx={{ maxWidth: 860, mx: 'auto', px: 2, py: 1.5, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
          <PlanStep />
          <DatabaseStep />
          <OutputStep />
        </Box>
      </Box>
      {/* the one thing to do next stays in sight, as at the foot of a run */}
      <Box component="footer" sx={{ flex: 'none', borderTop: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
        <Box sx={{ maxWidth: 860, mx: 'auto', px: 2, py: 1, display: 'flex', alignItems: 'center', gap: 1.5 }}>
          <Typography color="text.secondary" sx={{ fontSize: 12.5, flex: 1, minWidth: 0 }}>
            {t('The actions of the plan are then run one at a time: each when you ask for it.')}
          </Typography>
          <ActionButton variant="contained" busyKey="run-start" icon={<PlayArrowRounded />} disabled={whyList.length > 0} disabledWhy={whyList} onClick={runStart} sx={{ minWidth: 150, height: 36 }}>
            {isResume ? 'Go on with the run' : 'Start'}
          </ActionButton>
        </Box>
      </Box>
    </>
  );
});
