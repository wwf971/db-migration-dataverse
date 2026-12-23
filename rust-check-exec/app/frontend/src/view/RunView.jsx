// A run, worked action by action (doc/chk_impl_exec_tool.md#a-run-in-the-window), and an output folder
// examined (the same page, read only): the head saying which plan it is of, the bar of its actions (a
// segment an action, in the color of where it stands), the one action shown, and at the foot the one
// thing to do next. A click on a segment shows that action: what is done stays to be looked at.
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Backdrop from '@mui/material/Backdrop';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import ChevronLeftRounded from '@mui/icons-material/ChevronLeftRounded';
import ChevronRightRounded from '@mui/icons-material/ChevronRightRounded';
import FolderOpenOutlined from '@mui/icons-material/FolderOpenOutlined';
import IosShareOutlined from '@mui/icons-material/IosShareOutlined';
import PlayArrowRounded from '@mui/icons-material/PlayArrowRounded';
import StopRounded from '@mui/icons-material/StopRounded';
import { ActionButton, useInterval } from '@wwf971/react-comp-misc/mui';
import { isWindow, pathReveal } from '../api.js';
import { t } from '../i18n.js';
import { actionStart, actionStop, countShown, orderShownOf, runRefresh, store } from '../store.js';
import { ActionPanel } from './ActionPanel.jsx';
import { KIND_LABEL, STATE_LABEL, TONE_COLOR, actionTone, hashShort, numberText } from './words.js';
import { PackLockAlert, PackLockLine } from './PackLock.jsx';

const folderShow = async (path) => {
  if (!(await pathReveal(path))) store.noticeSet('info', path);
};

// ---------- the head: which plan, where it is written, how it stands

const RunHead = observer(function RunHead() {
  const view = store.view;
  const plan = view.plan;
  // how the run stands as a whole, once that says more than the bar under it does
  const state = view.going ? { label: 'Running', color: 'info' }
    : view.isComplete ? (view.isClean ? { label: 'Complete: clean', color: 'success' } : { label: 'Complete: with differences', color: 'warning' })
      : null;
  const side = (name) => (view.side?.[name]?.connectionList ?? []).map((one) => one.name).join(', ');
  return (
    <Box sx={{ flex: 'none', px: 2, pt: 1.25, pb: 1, display: 'flex', flexDirection: 'column', gap: 0.25 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0 }}>
        <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600, minWidth: 0 }} noWrap title={plan.name}>{plan.name}</Typography>
        {plan.version != null && <Chip label={`${t('Version {number}', { number: plan.version })}${plan.alias ? ` · ${plan.alias}` : ''}`} sx={{ height: 22, flex: 'none' }} />}
        <Tooltip title={`${t('Hash of the plan')}: ${plan.hash}`} disableInteractive>
          <Typography color="text.secondary" sx={{ fontSize: 12.5, flex: 'none', userSelect: 'all' }}>{hashShort(plan.hash)}</Typography>
        </Tooltip>
        <Box sx={{ flex: 1 }} />
        {/* one check item run alone: which one of the plan */}
        {view.only && <Chip variant="outlined" label={t('Check item {order} of {count}, run alone', { order: view.only.order, count: view.only.count })} sx={{ height: 24, flex: 'none' }} />}
        {state && <Chip label={t(state.label)} color={state.color} sx={{ height: 24, flex: 'none', fontWeight: 600 }} />}
      </Box>
      <Typography color="text.secondary" sx={{ fontSize: 12.5, display: 'flex', gap: 1, minWidth: 0 }}>
        <Box component="span" sx={{ flex: 'none' }}>{side('source')} → {side('target')}</Box>
        <Box component="span" sx={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', direction: 'rtl', textAlign: 'left' }} title={view.outDir}>
          <bdi>{view.outDir}</bdi>
        </Box>
      </Typography>
      {/* the pack the run was made of, locked and intact: when, and its hash */}
      <PackLockLine integrity={plan.file?.integrity} />
    </Box>
  );
});

// ---------- the bar of the actions

// the width of the segment of an action in the bar of the run
const SEGMENT_WIDTH = 168;

const PULSE = { '@keyframes chk-pulse': { '0%, 100%': { opacity: 1 }, '50%': { opacity: 0.45 } } };

const ActionStrip = observer(function ActionStrip() {
  const view = store.view;
  const count = view.actionList.length;
  const shown = store.shownAction;
  // each segment of one width, its number at its left and the name of its action after it (the user, 2026-12-16:
  // never stretched over the whole width); more than a line holds wrap onto the next
  return (
    <Box sx={{ flex: 'none', px: 2, pb: 1, ...PULSE }}>
      <Box role="tablist" aria-label={t('The actions of the run')} sx={{ display: 'flex', flexWrap: 'wrap', gap: '3px', maxHeight: 26 * 3 + 6, overflowY: 'auto' }}>
        {view.actionList.map((action) => {
          const tone = actionTone(action);
          const isShown = shown?.order === action.order;
          const isFilled = tone !== 'pending';
          return (
            <Tooltip key={action.order} disableInteractive enterDelay={150}
              title={<Box><Box sx={{ fontWeight: 600 }}>{orderShownOf(action)} · {action.name}</Box><Box>{t(KIND_LABEL[action.kind])} · {t(STATE_LABEL[action.state])}{action.state === 'done' ? ` · ${t(action.isClean ? 'clean' : 'with differences')}` : ''}</Box></Box>}>
              <ButtonBase role="tab" aria-selected={isShown} aria-label={`${orderShownOf(action)} ${action.name}: ${t(STATE_LABEL[action.state])}`} onClick={() => { store.shownOrder = action.order; }}
                sx={{ flex: 'none', width: SEGMENT_WIDTH, height: 26, px: 0.75, gap: 0.75, justifyContent: 'flex-start', borderRadius: '4px', bgcolor: TONE_COLOR[tone], color: isFilled ? '#fff' : 'text.secondary', fontSize: 11.5,
                  ...(tone === 'running' ? { animation: 'chk-pulse 1.2s ease-in-out infinite' } : {}),
                  // the action shown: a frame exactly on its segment
                  outline: isShown ? '2px solid' : 'none', outlineColor: 'text.primary', outlineOffset: 1,
                  '&:hover': { filter: 'brightness(0.92)' } }}>
                <Box component="span" sx={{ flex: 'none', fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>{orderShownOf(action)}</Box>
                <Box component="span" sx={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{action.name}</Box>
              </ButtonBase>
            </Tooltip>
          );
        })}
      </Box>
      <Box sx={{ mt: 0.75, display: 'flex', gap: 1.5, fontSize: 12.5, color: 'text.secondary', whiteSpace: 'nowrap' }}>
        <span>{t('{done} of {count} actions done', { done: view.actionDoneCount, count })}</span>
        {view.actionDoneCount > 0 && <span>{t('{clean} clean', { clean: view.actionCleanCount })}</span>}
        {view.actionDoneCount - view.actionCleanCount > 0 && <Box component="span" sx={{ color: 'warning.main' }}>{t('{count} with differences', { count: view.actionDoneCount - view.actionCleanCount })}</Box>}
        <Box sx={{ flex: 1 }} />
        {view.count.checked > 0 && <span>{t('{checked} rows checked · {same} the same · {problem} not', { checked: numberText(view.count.checked), same: numberText(view.count.same), problem: numberText(view.count.checked - view.count.same) })}</span>}
      </Box>
    </Box>
  );
});

// ---------- an output folder examined: whether its results came from its plan

const Integrity = observer(function Integrity() {
  const integrity = store.examine?.integrity;
  if (!integrity) return null;
  const badList = integrity.checkList.filter((one) => one.level !== 'ok');
  return (
    <Box sx={{ flex: 'none', px: 2, pb: 1 }}>
      <Alert severity={integrity.isSound ? (badList.length ? 'warning' : 'success') : 'error'} sx={{ py: 0, '& .MuiAlert-message': { minWidth: 0, width: '100%' } }}>
        <Box sx={{ fontWeight: 600 }}>
          {t(integrity.isSound ? 'Every result of this folder came from the plan it holds: the plan, the result of each action, its rows and its batch files say the same hashes.'
            : 'Some results of this folder did not come from its plan, or were changed since they were written:')}
        </Box>
        {badList.length > 0 && (
          <Box component="ul" sx={{ m: 0, mt: 0.5, pl: 2.5, maxHeight: 96, overflowY: 'auto', overscrollBehaviorY: 'contain', userSelect: 'text' }}>
            {badList.map((one, index) => <li key={index}>{one.where}: {one.message}</li>)}
          </Box>
        )}
      </Alert>
    </Box>
  );
});

// ---------- the foot: the action shown moved, and the one thing to do next

const RunFoot = observer(function RunFoot() {
  const view = store.view;
  const shown = store.shownAction;
  const count = view.actionList.length;
  const isExamined = store.mode === 'examine';
  const next = view.nextOrder ? view.actionList[view.nextOrder - 1] : null;
  const going = view.going;
  const move = (step) => { store.shownOrder = Math.min(count, Math.max(1, (shown?.order ?? 1) + step)); };
  const exportOpen = () => store.dialogOpen('export');
  const isGoing = !isExamined && Boolean(going);
  const goingWhy = t('An action is running: wait until it ends, or stop it.');
  return (
    <Box component="footer" sx={{ flex: 'none', px: 2, py: 1, display: 'flex', alignItems: 'center', gap: 1, borderTop: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
      <ActionButton aria-label={t('The action before')} disabled={!shown || shown.order <= 1} disabledWhy={t('This is the first action.')} onClick={() => move(-1)} sx={{ minWidth: 34, px: 0 }}><ChevronLeftRounded /></ActionButton>
      <ActionButton aria-label={t('The action after')} disabled={!shown || shown.order >= count} disabledWhy={t('This is the last action.')} onClick={() => move(1)} sx={{ minWidth: 34, px: 0 }}><ChevronRightRounded /></ActionButton>
      <Typography color="text.secondary" sx={{ fontSize: 12.5, whiteSpace: 'nowrap' }}>{shown ? t('Action {order} of {count} shown', { order: orderShownOf(shown), count: countShown() }) : ''}</Typography>
      <Box sx={{ flex: 1 }} />
      {/* always there, so they are found where they were: greyed out while an action runs, saying why */}
      <ActionButton icon={<FolderOpenOutlined />} disabled={isGoing} disabledWhy={goingWhy} onClick={() => folderShow(view.outDir)}>{isWindow ? 'Show the folder' : 'The folder'}</ActionButton>
      <ActionButton icon={<IosShareOutlined />} variant={view.isComplete ? 'contained' : 'outlined'} disabled={isGoing || view.actionDoneCount === 0}
        disabledWhy={isGoing ? goingWhy : t('No action is done yet: there is nothing to export.')} onClick={exportOpen}>Export…</ActionButton>
      {!isExamined && going && (
        <>
          <Typography color="text.secondary" sx={{ fontSize: 12.5, minWidth: 0 }} noWrap>{t('Action {order} is running', { order: orderShownOf(going) })}</Typography>
          <ActionButton color="warning" icon={<StopRounded />} busyKey="action-stop" disabled={going.isStopping} disabledWhy={t('It is stopping: its batches end at their next page.')} onClick={actionStop} sx={{ minWidth: 110 }}>
            {going.isStopping ? 'Stopping…' : 'Stop'}
          </ActionButton>
        </>
      )}
      {!isExamined && !going && next && (
        <>
          <Typography color="text.secondary" sx={{ fontSize: 12.5, minWidth: 0, maxWidth: 300 }} noWrap title={next.name}>{t('Next action')}: {orderShownOf(next)} · {next.name}</Typography>
          <ActionButton variant="contained" busyKey="action" icon={<PlayArrowRounded />} onClick={() => actionStart(next.order)} sx={{ minWidth: 170, height: 36 }}>
            {t(next.state === 'pending' ? 'Run action {order}' : 'Run action {order} again', { order: orderShownOf(next) })}
          </ActionButton>
        </>
      )}
    </Box>
  );
});

// The workbook of a check item is being written as the item ended: the whole window is locked until it is,
// so nothing is started and nothing closed over a file half written (it is short: a workbook of the rows
// with problems). Over everything, the head included; it takes the focus, and no key or press goes under it
const ExportLock = observer(function ExportLock() {
  const going = store.mode === 'run' ? store.run?.going : null;
  const action = going ? store.run.actionList[going.order - 1] : null;
  const isOpen = action?.phase === 'export';
  return (
    <Backdrop open={isOpen} sx={{ zIndex: (theme) => theme.zIndex.modal + 10, flexDirection: 'column', gap: 1.5, bgcolor: 'rgba(0, 0, 0, 0.68)', color: 'common.white', cursor: 'progress' }}
      role="alertdialog" aria-modal="true" aria-live="assertive" tabIndex={-1} ref={(node) => { if (node && isOpen) node.focus(); }}
      onKeyDown={(event) => { event.preventDefault(); event.stopPropagation(); }}>
      <CircularProgress color="inherit" size={34} />
      <Typography sx={{ fontSize: 15, fontWeight: 600 }}>{t('Writing the Excel workbook of check item {order}…', { order: orderShownOf(going) ?? '' })}</Typography>
      <Typography sx={{ fontSize: 13, opacity: 0.85, maxWidth: 560, textAlign: 'center', px: 2 }}>{action?.name}</Typography>
      <Typography sx={{ fontSize: 12.5, opacity: 0.75 }}>{t('The window is locked until the workbook is written.')}</Typography>
    </Backdrop>
  );
});

export const RunView = observer(function RunView() {
  // while an action goes, where it stands is read again and again
  useInterval(runRefresh, 400, store.mode === 'run' && store.isGoing);
  const view = store.view;
  if (!view) return null;
  const shown = store.shownAction;
  return (
    <Box sx={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
      <RunHead />
      {/* the pack the run was made of, changed since it was locked: in red, above the rest (the manifest keeps it among its problems) */}
      <PackLockAlert integrity={view.plan.file?.integrity} sx={{ mx: 2, mb: 1, flex: 'none' }} />
      <ActionStrip />
      <Integrity />
      <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', borderTop: 1, borderColor: 'divider' }}>
        {shown ? <ActionPanel key={`${view.runId}-${shown.order}`} action={shown} count={countShown()} /> : null}
      </Box>
      <RunFoot />
      <ExportLock />
    </Box>
  );
});
