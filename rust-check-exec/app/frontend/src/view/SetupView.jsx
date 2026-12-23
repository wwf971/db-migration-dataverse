// The setup (doc/chk_impl_exec_tool.md#the-setup): the three things a run is made of, each a step of one
// short page: the check plan, the connections of the two databases, the output folder. Then Start.
// Nothing else is set here, on purpose: the tool runs on production, and every setting more is a slip more.
//
// **What there is to choose from is listed** (store.library: the files of the folders the config file names,
// read and judged by what they say, and those chosen from elsewhere): a plan is chosen by a click on its row,
// a connection by a tick in the column of its side (several ticked on a side are accounts of one database:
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
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Paper from '@mui/material/Paper';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import PlayArrowRounded from '@mui/icons-material/PlayArrowRounded';
import RadioButtonCheckedOutlined from '@mui/icons-material/RadioButtonCheckedOutlined';
import RadioButtonUncheckedOutlined from '@mui/icons-material/RadioButtonUncheckedOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import { ActionButton, SelectField, WhyDisabled } from '@wwf971/react-comp-misc/mui';
import { filePick, folderPick, isWindow } from '../api.js';
import { said, t } from '../i18n.js';
import { connectionAdd, connectionRemove, connectionSecretSet, connectionTest, libraryScan, outDirSet, planChoose, planOpen, runStart, startWhyList, store } from '../store.js';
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
    </Box>
  );
});

// a connection of the list in the column of a side: ticked, it is chosen for that side (its file read
// again); unticked, taken out. slot: the connection as chosen (its id, what it lacks, who it answered as)
const ConnectionRow = observer(function ConnectionRow({ side, item, slot }) {
  const isChosen = Boolean(slot);
  const toggle = () => (isChosen ? connectionRemove(slot.id) : connectionAdd(side, item.carried ? { carried: item.carried } : { path: item.path }));
  return (
    <Box sx={{ '&:not(:last-child)': { borderBottom: 1, borderColor: 'divider' }, bgcolor: isChosen ? 'action.selected' : 'transparent' }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, pl: 0.25, pr: 1, minHeight: 40 }}>
        <Checkbox size="small" checked={isChosen} onChange={toggle} slotProps={{ input: { 'aria-label': t(side === 'source' ? 'Use {name} for the source' : 'Use {name} for the target', { name: item.name }) } }} sx={{ p: 0.75 }} />
        <Box sx={{ minWidth: 0, flex: 1, py: 0.25 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, minWidth: 0 }}>
            <Typography component="span" noWrap title={item.name} sx={{ fontSize: 13.5, fontWeight: isChosen ? 600 : 400, minWidth: 0 }}>{item.name}</Typography>
            <Chip label={item.authKind} sx={{ height: 18, fontSize: 11, flex: 'none' }} />
            {(item.secretKept ?? []).length > 0 && (
              <Tooltip title={t('Its file carries what it signs in with: nothing is typed')} disableInteractive><Chip label={t('password in the file')} variant="outlined" sx={{ height: 18, fontSize: 11, flex: 'none' }} /></Tooltip>
            )}
          </Box>
          {/* its file first: the name a person gave it tells two connections of one name apart */}
          <Typography color="text.secondary" noWrap title={[item.path || item.file, item.url, item.user].filter(Boolean).join(' · ')} sx={{ fontSize: 12 }}>
            {[item.file, item.url, item.user].filter(Boolean).join(' · ')}
          </Typography>
        </Box>
      </Box>
      {slot && <ConnectionChosen connection={slot} />}
    </Box>
  );
});

const SideColumn = observer(function SideColumn({ side }) {
  const [anchor, setAnchor] = useState(null);
  const chosen = store.setup?.plan?.chosen;
  const slotList = (store.setup?.connectionList ?? []).filter((one) => one.side === side);
  // what there is to choose from: the connection files listed, then those the plan file carries (a pack)
  const carriedList = (store.setup?.plan?.carriedConnectionList ?? []).map((one) => ({ ...one, carried: one.key, path: '', file: t('carried by the plan file') }));
  const itemList = [...store.library.connectionList, ...carriedList];
  const slotOf = (item) => slotList.find((slot) => (item.carried ? !slot.path && slot.key === item.carried : slot.path === item.path));
  const fromFile = async () => {
    setAnchor(null);
    const path = await filePick({ title: t(side === 'source' ? 'The connection file of the source database' : 'The connection file of the target database'), name: t('Connection file'), extensionList: ['yaml', 'yml'] });
    if (path) connectionAdd(side, { path });
  };
  const sideName = chosen?.sideName[side];
  const problem = store.setup?.environmentProblem?.[side];
  return (
    <Box sx={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 0.75 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75, minHeight: 24 }}>
        <Typography sx={{ fontSize: 13, fontWeight: 600 }}>{t(side === 'source' ? 'Source' : 'Target')}</Typography>
        {sideName && <Typography color="text.secondary" sx={{ fontSize: 12.5, minWidth: 0 }} noWrap>{sideName}</Typography>}
        <Box sx={{ flex: 1 }} />
        {/* several ticked: accounts of one database, the batches of a run spread over them */}
        {slotList.length > 1 && <Chip label={t('A pool of {count} accounts', { count: slotList.length })} color={problem ? 'error' : 'default'} sx={{ height: 20, fontSize: 11.5, flex: 'none' }} />}
      </Box>
      {itemList.length > 0 && <ListBox>{itemList.map((item) => <ConnectionRow key={item.carried ? `carried:${item.carried}` : item.path} side={side} item={item} slot={slotOf(item)} />)}</ListBox>}
      {!itemList.length && <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>{t('No connection to choose from yet: make one, or choose a connection file.')}</Typography>}
      {problem && (
        <Typography sx={{ fontSize: 12.5, display: 'flex', alignItems: 'flex-start', gap: 0.5, color: 'error.main' }}>
          <ErrorOutlineOutlined sx={{ fontSize: 15, mt: '1px' }} />
          <Box component="span" sx={{ overflowWrap: 'anywhere' }}>{said(problem)}</Box>
        </Typography>
      )}
      <Box>
        <ActionButton busyKey={`connection-add-${side}`} icon={<AddOutlined />} variant="text" isCompact onClick={(event) => setAnchor(event.currentTarget)}>Add…</ActionButton>
        <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
          <MenuItem onClick={fromFile}>{t('A connection file from elsewhere…')}</MenuItem>
          <MenuItem onClick={() => { setAnchor(null); store.dialogOpen('connection-new', { side }); }}>{t('A new connection…')}</MenuItem>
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
  const folder = store.config?.connectionFolder?.said;
  return (
    <StepCard number={2} title="Database connections" lead={folder ? t('The connection files of {folder}: tick those of each side (several: accounts of one database)', { folder }) : 'A connection of each side; several of one side are accounts of one database'}
      action={<ActionButton variant="text" isCompact icon={<AddOutlined />} onClick={() => store.dialogOpen('connection-new', {})} sx={{ flex: 'none' }}>New connection…</ActionButton>}>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 2 }}>
        <SideColumn side="source" />
        <SideColumn side="target" />
      </Box>
      <Box sx={{ mt: 0.75, display: 'flex' }}><OtherLine folder="connection" /></Box>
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
  return (
    <Box sx={{ mt: 0.75, display: 'flex', flexDirection: 'column', gap: 0.5 }}>
      <Typography color="text.secondary" sx={{ fontSize: 12.5, overflowWrap: 'anywhere', userSelect: 'text' }}>
        {state.planDir
          ? t('A run started now is written into a new folder: {dir}', { dir: `${state.planDir}${separator}${state.runFolderExample}` })
          : t('Each plan has a folder of its own there, each run a new folder of it named by the time it starts.')}
      </Typography>
      {canGoOn && (
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography sx={{ fontSize: 12.5, color: 'info.main', minWidth: 0, flex: 1, overflowWrap: 'anywhere' }}>
            {t('The last run of this plan there is not complete ({name}: {done} of {count} actions done).', { name: last.name, done: last.actionDoneCount, count: last.actionCount })}
          </Typography>
          <ActionButton isCompact busyKey="run-start" disabled={whyList.length > 0} disabledWhy={whyList} onClick={() => runStart(last.path)} sx={{ flex: 'none' }}>Go on with it</ActionButton>
        </Box>
      )}
    </Box>
  );
});

// the workbook of a check item written as it ends: on to start with (the config file may say otherwise)
const AutoExcelTick = observer(function AutoExcelTick() {
  return (
    <FormControlLabel sx={{ ml: -0.75, mr: 0, alignItems: 'flex-start' }}
      control={<Checkbox size="small" checked={store.isAutoExcel} onChange={(event) => { store.autoExcelSaid = event.target.checked; }} sx={{ p: 0.75 }} />}
      label={(
        <Box sx={{ pt: 0.5 }}>
          <Typography sx={{ fontSize: 13.5 }}>{t('Write an Excel workbook of the rows with problems as each check item ends')}</Typography>
          <Typography color="text.secondary" sx={{ fontSize: 12.5 }}>
            {t(store.isAutoExcel ? 'Into the folder the check item names in the plan file, else into export/ of the run. The window is locked while it is written.'
              : 'None is written by itself: Export… of a run writes them when asked.')}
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
            {t('The actions of the plan are then run one at a time: each when you ask for it.')}
          </Typography>
          <ActionButton variant="contained" busyKey="run-start" icon={<PlayArrowRounded />} disabled={whyList.length > 0} disabledWhy={whyList} onClick={() => runStart()} sx={{ minWidth: 150, height: 36 }}>
            Start
          </ActionButton>
        </Box>
      </Box>
    </>
  );
});
