// T-SQL to C# and T-SQL to JavaScript (doc/s2f_impl_ui.md#a-program): what a T-SQL text is written as
// when one FetchXML query cannot say it: a program that runs the queries it needs and computes the
// rest, in C# (sql2fetchxml/tsql2csharp/convert) or in JavaScript (sql2fetchxml/tsql2javascript/convert):
// the same plan, another language and another API. It stands where the FetchXML of a statement stands, beside the
// text (view/Sql2FetchXml.jsx), and shows the program two ways, one or both at once, side by side
// or one over the other, the files in a window of their own if the reader wants (Tsql2CsharpWindow.jsx):
//
//   Steps    the plan: the reads and the steps in the order they run, as a diagram on a canvas the
//            reader pans and zooms. A step chosen has a card beside it (where its code is, as links),
//            its code is gone to (unless Go to the code is off), and under the diagram is all that
//            is said of it, folded to its title line when the reader wants the room
//   Files    the folder of the program, and the file chosen
//
// Everything here may be drawn in another window: what listens to the pointer, measures or opens a
// popup does it in the window it is drawn in (ownerDocument), never in the global one.
import { useEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import ClickAwayListener from '@mui/material/ClickAwayListener';
import Divider from '@mui/material/Divider';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import Popper from '@mui/material/Popper';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import CenterFocusStrongOutlined from '@mui/icons-material/CenterFocusStrongOutlined';
import ChevronRightOutlined from '@mui/icons-material/ChevronRightOutlined';
import CloseFullscreenOutlined from '@mui/icons-material/CloseFullscreenOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import ExpandMoreOutlined from '@mui/icons-material/ExpandMoreOutlined';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import FolderOutlined from '@mui/icons-material/FolderOutlined';
import InsertDriveFileOutlined from '@mui/icons-material/InsertDriveFileOutlined';
import OpenInNewOutlined from '@mui/icons-material/OpenInNewOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import ViewAgendaOutlined from '@mui/icons-material/ViewAgendaOutlined';
import ViewColumnOutlined from '@mui/icons-material/ViewColumnOutlined';
import { isApp } from '../api.js';
import { CodeEditor } from '@wwf971/react-comp-misc/mui/CodeEditor.jsx';
import { PanelSplit } from '@wwf971/react-comp-misc/mui/PanelSplit.jsx';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { ActionButton, FormDialog, SelectField, StatusChip } from '@wwf971/react-comp-misc/mui';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { DiagramPan } from '../diagram/DiagramHost.jsx';
import { planDiagramBuild, planNodeId } from '../graph/tsql2csharp-diagram.js';
import { language, t } from '../i18n.js';
import { OPTION_DEFAULT, PANE_LIST, PROGRAM, PROGRAM_TARGET_LIST, isScratch, sqlStore } from '../sql2fetchxml-store.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';

const VIEW_BUTTON_SX = { px: 1.25, py: 0, height: 24, fontSize: 12, textTransform: 'none', whiteSpace: 'nowrap' };
const PANE_LABEL = { plan: 'Steps', file: 'Files' };
const PANE_WHAT = { plan: 'The reads and the steps, in the order they run', file: 'The files of the program' };

// ---------- what stands in the panel of the program: its state, its controls, its body

// A translation the reader asked for (Manual) is seen to have come, however fast: the time it came,
// beside the state of the panel, and its result lit a moment, fading. A new time lights it again
export function TranslatedAt({ time }) {
  const clock = new Date(time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  return (
    <Tooltip title={t('Translated at {time}', { time: clock })} disableInteractive>
      <Typography key={time} component="span" color="text.secondary"
        sx={{ fontSize: 11.5, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', '@keyframes dmtTimeCome': { from: { color: 'var(--mui-palette-success-main)' } }, animation: 'dmtTimeCome 1.6s ease-out' }}>
        {clock}
      </Typography>
    </Tooltip>
  );
}

export function FlashLayer() {
  return (
    <Box aria-hidden sx={{ position: 'absolute', inset: 0, pointerEvents: 'none', bgcolor: 'success.main', opacity: 0,
      '@keyframes dmtFlash': { '0%': { opacity: 0.13 }, '100%': { opacity: 0 } }, animation: 'dmtFlash 0.9s ease-out' }} />
  );
}

// whether the text has a program: said beside the title of the panel
export function csharpStateOf(result, isStaleSaid) {
  if (!result) return null;
  if (isStaleSaid) return <StatusChip label="out of date" color="warning" />;
  if (result.isConverted) return <StatusChip label="converted" color="success" />;
  return result.isSqlValid ? <StatusChip label="no rule yet" color="warning" /> : <StatusChip label="SQL error" color="error" />;
}

// The controls of the program, in the head of its panel: what is shown of it (one pane, or both,
// and how both stand), its options, its folder saved, the window it is shown in
export const CsharpAction = observer(function CsharpAction({ draftKey, isWindow = false }) {
  const result = sqlStore.translationById[draftKey]?.result;
  const paneList = uiState.get('s2f.csharp.paneList') ?? ['plan'];
  const elsewhere = !isWindow && sqlStore.isFileElsewhere(draftKey) ? 'file' : '';
  const isBoth = paneList.filter((pane) => pane !== elsewhere).length > 1;
  const isRow = uiState.get('s2f.csharp.layout') !== 'column';
  const [isOptionOpen, setOptionOpen] = useState(false);
  const saveLabel = isApp() ? t('Save the program as a folder…') : t('Download the program as a zip');
  return (
    <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
      <Typography component="span" id={`csharp-view-${draftKey}`} color="text.secondary" sx={{ fontSize: 12, whiteSpace: 'nowrap', pr: 0.5 }}>{t('Show')}</Typography>
      {/* not exclusive: either, or both at once. The files shown in a window of their own are there, not here */}
      <ToggleButtonGroup size="small" value={paneList} aria-labelledby={`csharp-view-${draftKey}`}>
        {PANE_LIST.map((pane) => (
          <Tooltip key={pane} describeChild title={pane === elsewhere ? t('Shown in a window of their own') : t(PANE_WHAT[pane])} disableInteractive placement="top">
            <span><ToggleButton value={pane} disabled={pane === elsewhere} selected={paneList.includes(pane) && pane !== elsewhere} onChange={() => sqlStore.paneToggle(pane)} sx={VIEW_BUTTON_SX}>{t(PANE_LABEL[pane])}</ToggleButton></span>
          </Tooltip>
        ))}
      </ToggleButtonGroup>
      {/* the files shown in a window of their own: brought back from here as from that window */}
      {elsewhere && (
        <Tooltip title={t('The files are in a window of their own: bring them back')} disableInteractive>
          <IconButton size="small" aria-label={t('Bring it back')} onClick={() => sqlStore.popoutWindow?.close()}><CloseFullscreenOutlined sx={{ fontSize: 16 }} /></IconButton>
        </Tooltip>
      )}
      <Tooltip title={isBoth ? t(isRow ? 'Side by side: show one over the other' : 'One over the other: show side by side') : t('How the steps and the files stand when both are shown')} disableInteractive>
        <span><IconButton size="small" disabled={!isBoth} aria-label={t('How the steps and the files stand')} onClick={() => uiState.set('s2f.csharp.layout', isRow ? 'column' : 'row')}>
          {isRow ? <ViewColumnOutlined sx={{ fontSize: 16 }} /> : <ViewAgendaOutlined sx={{ fontSize: 16 }} />}
        </IconButton></span>
      </Tooltip>
      <Divider orientation="vertical" flexItem sx={{ my: 0.75, mx: 0.25 }} />
      <Tooltip title={t('Options of the conversion…')} disableInteractive>
        <IconButton size="small" aria-label={t('Options of the conversion…')} onClick={() => setOptionOpen(true)}><TuneOutlined sx={{ fontSize: 16 }} /></IconButton>
      </Tooltip>
      <Tooltip title={saveLabel} disableInteractive>
        <span><IconButton size="small" aria-label={saveLabel} disabled={!result?.isConverted || Boolean(store.busy[`csharp-save:${draftKey}`])} onClick={() => sqlStore.programSave(draftKey)}><FileDownloadOutlined sx={{ fontSize: 16 }} /></IconButton></span>
      </Tooltip>
      {isOptionOpen && <CsharpOption draftKey={draftKey} onClose={() => setOptionOpen(false)} />}
    </Stack>
  );
});

// the button showing the files in a window of their own, beside the name of their folder
function WindowButton({ draftKey, sx }) {
  const label = t('Show the files in a window of their own');
  return (
    <Tooltip title={label} disableInteractive>
      <IconButton size="small" aria-label={label} onClick={() => sqlStore.popoutOpen(draftKey)} sx={sx}><OpenInNewOutlined sx={{ fontSize: 16 }} /></IconButton>
    </Tooltip>
  );
}

// The panes chosen, but the files when they are in a window of their own: one, or both side by side or one over
// the other. The edge between them is the major one of the panel: a thick bar, dragged
export const CsharpBody = observer(function CsharpBody({ draftKey, isStaleSaid, isEmpty }) {
  const translation = sqlStore.translationById[draftKey];
  const result = translation?.result;
  if (!result?.isConverted) return <CsharpHint result={result} error={translation?.error} isEmpty={isEmpty} target={sqlStore.targetOf(draftKey)} />;
  const paneList = (uiState.get('s2f.csharp.paneList') ?? ['plan']).filter((pane) => !(pane === 'file' && sqlStore.isFileElsewhere(draftKey)));
  const isRow = uiState.get('s2f.csharp.layout') !== 'column';
  const plan = <PlanView draftKey={draftKey} result={result} />;
  const file = <FileView draftKey={draftKey} result={result} />;
  let body;
  if (paneList.length === 0) {
    body = (
      <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 1 }}>
        <Typography variant="body2" color="text.secondary">{t('The files are shown in a window of their own.')}</Typography>
        <ActionButton onClick={() => sqlStore.paneShow('plan')}>Show the steps here</ActionButton>
      </Box>
    );
  } else if (paneList.length < 2) body = paneList[0] === 'file' ? file : plan;
  else {
    body = (
      <PanelSplit direction={isRow ? 'row' : 'column'} sizeOf="first" isRatio size={uiState.get('s2f.csharp.paneRatio')} sizeMin={isRow ? 220 : 120} otherMin={isRow ? 240 : 120} gap={MAJOR_GAP}
        sizeDefault={uiState.defaultOf('s2f.csharp.paneRatio')} onSizeChange={(ratio) => uiState.set('s2f.csharp.paneRatio', ratio)} label="Room of the steps beside the files" sx={{ flex: 1, bgcolor: 'divider' }}
        first={<Box sx={PANE_SX}>{plan}</Box>}
        second={<Box sx={PANE_SX}>{file}</Box>} />
    );
  }
  return <Box sx={{ height: '100%', display: 'flex', opacity: isStaleSaid ? 0.5 : 1 }}>{body}</Box>;
});

// the bar between the steps and the files: thicker than the line between the parts of a pane, so the
// two areas read as the two of the panel, side by side or one over the other
const MAJOR_GAP = 6;
const PANE_SX = { flex: 1, minWidth: 0, minHeight: 0, display: 'flex', bgcolor: 'background.paper' };

// In place of the program, when there is none: why. T-SQL that is valid and has a part with no rule
// is told apart from a text that is not T-SQL yet
function CsharpHint({ result, error, isEmpty, target = 'csharp' }) {
  const errorList = (result?.problemList ?? []).filter((one) => one.level === 'error');
  const ruleList = errorList.filter((one) => one.kind !== 'sql');
  let title = '';
  let text = error || '';
  if (!error && result && isEmpty) text = t(target === 'javascript' ? 'The JavaScript program is written here.' : 'The C# program is written here.');
  else if (!error && result && result.isSqlValid) {
    title = t('Valid T-SQL, with parts that have no rule yet');
    text = t('Some of the text has no rule for writing it as a program ({count} places). Nothing is guessed: each is listed below with its place and what to do, and the program is written once none is left.', { count: ruleList.length });
  } else if (!error && result) {
    title = t('The T-SQL has an error');
    text = t('The text cannot be read as T-SQL yet: what is wrong is listed below, with its place.');
  }
  return (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 0.75, p: 3, textAlign: 'center' }}>
      {title && <Typography variant="subtitle2">{title}</Typography>}
      <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 420 }}>{text}</Typography>
    </Box>
  );
}

// ---------- the plan

const PLAN_ROOT = '/plan';

// The steps on a canvas the reader pans and zooms, as the landing page of the app is, and under it
// what is said of the step chosen, folded to its title line when the reader wants the room
export const PlanView = observer(function PlanView({ draftKey, result }) {
  const isDetailShown = uiState.get('s2f.csharp.isDetailShown');
  const canvas = <PlanCanvas draftKey={draftKey} result={result} />;
  const step = result.plan.stepList.find((one) => one.id === sqlStore.stepById[draftKey]);
  if (!isDetailShown) {
    return (
      <Box sx={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column' }}>
        {canvas}
        <StepDetail draftKey={draftKey} result={result} step={step} isFolded />
      </Box>
    );
  }
  return (
    <PanelSplit direction="column" sizeOf="second" size={uiState.get('s2f.csharp.detailHeight')} sizeMin={80} otherMin={96} sizeDefault={uiState.defaultOf('s2f.csharp.detailHeight')}
      onSizeChange={(height) => uiState.set('s2f.csharp.detailHeight', height)} label="Height of what is said of the step chosen" sx={{ flex: 1 }}
      first={canvas}
      second={<StepDetail draftKey={draftKey} result={result} step={step} />} />
  );
});

// The diagram of the plan on the canvas of the card diagram framework (DiagramPan): dragged to move
// it, the wheel to zoom, the controls at its top right to go back to all of it in sight and to follow
// a step to its code. The step chosen is marked where it stands, and its card stands beside it
const PlanCanvas = observer(function PlanCanvas({ draftKey, result }) {
  const plan = result.plan;
  const hostRef = useRef(null);
  const [switchStore, setSwitchStore] = useState(null);
  // the same plan gives the same scene: the camera the reader left stays while the program does not change
  const provider = useMemo(() => ({
    signature: JSON.stringify([language.code, plan.stepList.map((one) => [one.id, one.title, one.lane, one.inputList, one.keyInput])]),
    root: PLAN_ROOT,
    title: '',
    labelGet: () => t('Steps'),
    childListGet: () => [],
    sceneGet: (path) => (path !== PLAN_ROOT ? null : { path, label: t('Steps'), isTitleHidden: true, viewDefault: 'plan', viewList: [{ id: 'plan', label: t('Steps'), diagram: planDiagramBuild(plan) }] }),
    // a step is chosen, nothing is entered
    linkOpen: (link) => { sqlStore.stepChoose(draftKey, link); return true; },
  }), [plan, draftKey]);
  // a new plan is seen whole: the camera fits it once the canvas has its size (the first fit of the
  // canvas may be made before its place is laid out)
  useEffect(() => {
    if (!switchStore) return undefined;
    const view = hostRef.current?.ownerDocument.defaultView ?? window;
    let frame = view.requestAnimationFrame(() => { frame = view.requestAnimationFrame(() => switchStore.cameraReset()); });
    return () => view.cancelAnimationFrame(frame);
  }, [switchStore, plan]);
  const stepId = sqlStore.stepById[draftKey];
  const cardId = sqlStore.stepCardById[draftKey];
  const mark = `& [data-node-id="${planNodeId(stepId)}"]`;
  return (
    // a block, not a flex box: the canvas is as wide as its place and as high (DiagramPan fills its parent)
    <Box ref={hostRef} sx={{ flex: 1, minWidth: 0, minHeight: 0, position: 'relative', overflow: 'hidden',
      [`${mark} .doc-card-icon-mark`]: { outline: '2px solid', outlineColor: 'primary.main', outlineOffset: '2px' }, [`${mark} .doc-card-icon-title`]: { fontWeight: 700 } }}>
      <DiagramPan provider={provider} pathInitial={`${PLAN_ROOT}@plan`} onStore={setSwitchStore} />
      <Paper variant="outlined" sx={{ position: 'absolute', top: 8, right: 10, display: 'flex', alignItems: 'center', gap: 0.25, pl: 1, pr: 0.25, py: 0.25, borderRadius: 2 }}>
        <FollowSwitch />
        <Tooltip title={t('Back to where the view started: all of it in sight')} disableInteractive>
          <IconButton size="small" aria-label={t('Back to where the view started: all of it in sight')} onClick={() => switchStore?.cameraReset()}><CenterFocusStrongOutlined sx={{ fontSize: 16 }} /></IconButton>
        </Tooltip>
      </Paper>
      {cardId && <StepCard key={cardId} draftKey={draftKey} result={result} hostRef={hostRef} step={plan.stepList.find((one) => one.id === cardId)} />}
    </Box>
  );
});

// whether choosing a step goes to its code, among the controls of the plan
const FollowSwitch = observer(function FollowSwitch() {
  const isFollow = uiState.get('s2f.csharp.isFollow');
  return (
    <Tooltip title={t('Choosing a step selects its T-SQL and its method in the files')} disableInteractive placement="bottom">
      <FormControlLabel control={<Switch size="small" checked={isFollow} onChange={(event) => uiState.set('s2f.csharp.isFollow', event.target.checked)} />}
        label={t('Go to the code')} slotProps={{ typography: { sx: { fontSize: 12, color: 'text.secondary', whiteSpace: 'nowrap' } } }} sx={{ m: 0, mr: 0.5, gap: 0.25 }} />
    </Tooltip>
  );
});

// The card of a step chosen, beside its node: what the step is, in a line, and where its code is, as
// links: its place in the T-SQL, its method in the files, the query it sends. What it holds is shown
// in full under the diagram, not here. Closed by a click elsewhere, Escape, or its ×; it follows its
// node while the canvas is moved
const StepCard = observer(function StepCard({ draftKey, result, hostRef, step }) {
  const [anchor, setAnchor] = useState(null);
  const popperRef = useRef(null);
  // its node, found where the canvas drew it (in the window it is drawn in), once it is drawn
  useEffect(() => {
    const view = hostRef.current?.ownerDocument.defaultView ?? window;
    let frame = 0;
    let count = 0;
    const find = () => {
      const found = hostRef.current?.querySelector(`[data-node-id="${planNodeId(step?.id)}"] .doc-card-icon-text`) ?? null;
      if (found || count > 60) setAnchor(found);
      else { count += 1; frame = view.requestAnimationFrame(find); }
    };
    find();
    return () => view.cancelAnimationFrame(frame);
  }, [step?.id, hostRef]);
  // the canvas moves its node without telling: the card is placed again at every frame it is open
  useEffect(() => {
    if (!anchor) return undefined;
    const view = anchor.ownerDocument.defaultView ?? window;
    let frame = 0;
    const follow = () => { popperRef.current?.update(); frame = view.requestAnimationFrame(follow); };
    frame = view.requestAnimationFrame(follow);
    return () => view.cancelAnimationFrame(frame);
  }, [anchor]);
  useEffect(() => {
    const view = hostRef.current?.ownerDocument.defaultView;
    const onKey = (event) => { if (event.key === 'Escape') sqlStore.stepCardClose(draftKey); };
    view?.addEventListener('keydown', onKey);
    return () => view?.removeEventListener('keydown', onKey);
  }, [draftKey, hostRef]);
  if (!step || !anchor) return null;
  const read = result.plan.readList.find((one) => one.id === step.read);
  return (
    <Popper open anchorEl={anchor} placement="right-start" container={anchor.ownerDocument.body} popperRef={popperRef} sx={{ zIndex: 1300 }}
      modifiers={[{ name: 'offset', options: { offset: [-6, 14] } }, { name: 'preventOverflow', options: { padding: 8 } }, { name: 'flip', options: { fallbackPlacements: ['bottom-start', 'left-start'] } }]}>
      <ClickAwayListener onClickAway={(event) => { if (!event.target.closest?.('[data-node-id^="step:"]')) sqlStore.stepCardClose(draftKey); }}>
        <Paper elevation={6} sx={{ width: 300, maxWidth: 'calc(100vw - 24px)', border: 1, borderColor: 'divider', pb: 0.75 }}>
          <Stack direction="row" sx={{ alignItems: 'center', gap: 1, pl: 1.5, pr: 0.5, pt: 0.5 }}>
            <Typography variant="subtitle2" noWrap sx={{ fontSize: 13, minWidth: 0, flex: 1 }}>{t('Step {index}: {title}', { index: step.index, title: t(step.title) })}</Typography>
            <IconButton size="small" aria-label={t('Close')} onClick={() => sqlStore.stepCardClose(draftKey)}><CloseOutlined sx={{ fontSize: 14 }} /></IconButton>
          </Stack>
          <Typography color="text.secondary" sx={{ px: 1.5, pb: 0.5, fontSize: 12, overflowWrap: 'anywhere', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{step.text}</Typography>
          <StepLinkList draftKey={draftKey} step={step} read={read} isColumn />
        </Paper>
      </ClickAwayListener>
    </Popper>
  );
});

// where the code of a step is, each a link going there: its place in the T-SQL, its method, its query
function StepLinkList({ draftKey, step, read, isColumn = false }) {
  const linkList = [
    { key: 'sql', label: t('T-SQL, line {line}', { line: step.line }), title: t('Go to its place in the T-SQL'), go: () => sqlStore.cursorGo(draftKey, step) },
    step.fileLine > 0 && { key: 'method', label: `${step.file}: ${step.method}`, title: t('Show it in the files'), go: () => sqlStore.fileShow(draftKey, step.file, step.fileLine, step.fileLineEnd) },
    read && { key: 'query', label: read.file, title: t('Show the file'), go: () => sqlStore.fileShow(draftKey, read.file, 1, read.fetchXml.split('\n').length) },
  ].filter(Boolean);
  return (
    <Stack direction={isColumn ? 'column' : 'row'} sx={{ alignItems: isColumn ? 'flex-start' : 'baseline', flexWrap: 'wrap', columnGap: 0.75, px: isColumn ? 1 : 0, ml: isColumn ? 0 : -0.5 }}>
      {linkList.map((one) => <PlaceLink key={one.key} title={one.title} onClick={one.go}>{one.label}</PlaceLink>)}
    </Stack>
  );
}

const KIND_LABEL = { read: 'read', filter: 'filter', join: 'join', exists: 'exists', split: 'split', window: 'window', group: 'group', pivot: 'pivot', select: 'select', distinct: 'distinct', order: 'order', top: 'top', prefix: 'name',
  output: 'output' };

// Under the diagram, all that is said of the step chosen: its title line (always), then where its
// code is, what it does, and its text: the FetchXML of a read, the C# of any other step. Folded, the
// title line alone stays, so the canvas has the room
const StepDetail = observer(function StepDetail({ draftKey, result, step, isFolded = false }) {
  const read = step && result.plan.readList.find((one) => one.id === step.read);
  const code = step && !read ? stepCodeOf(result, step) : '';
  // the code of a step is in the language of the program
  const program = PROGRAM[sqlStore.targetOf(draftKey)] ?? PROGRAM.csharp;
  const toggleLabel = isFolded ? t('Show what is said of the step') : t('Fold what is said of the step');
  return (
    <Box sx={{ flex: isFolded ? 'none' : 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column', borderTop: 1, borderColor: 'divider' }}>
      <Stack direction="row" sx={{ flex: 'none', alignItems: 'center', columnGap: 1, minHeight: 32, pl: 0.5, pr: 1.5 }}>
        <Tooltip title={toggleLabel} disableInteractive>
          <IconButton size="small" aria-label={toggleLabel} aria-expanded={!isFolded} onClick={() => uiState.set('s2f.csharp.isDetailShown', isFolded)}>
            {isFolded ? <ChevronRightOutlined sx={{ fontSize: 18 }} /> : <ExpandMoreOutlined sx={{ fontSize: 18 }} />}
          </IconButton>
        </Tooltip>
        {step ? (
          <>
            <Typography variant="subtitle2" noWrap sx={{ fontSize: 13.5, minWidth: 0 }}>{t('Step {index}: {title}', { index: step.index, title: t(step.title) })}</Typography>
            <Tag>{t(KIND_LABEL[step.kind] ?? step.kind)}</Tag>
          </>
        ) : <Typography variant="body2" color="text.secondary" sx={{ fontSize: 12.5 }}>{t('Choose a step to see what is said of it.')}</Typography>}
      </Stack>
      {!isFolded && step && (
        <>
          <Box sx={{ flex: 'none', px: 1.5, pb: 0.75, userSelect: 'text' }}>
            <StepLinkList draftKey={draftKey} step={step} read={read} />
            <Typography color="text.secondary" sx={{ mt: 0.25, fontSize: 12.5, overflowWrap: 'anywhere' }}>{step.text}</Typography>
            {read && (read.parameterList.length > 0 || read.key || !read.isPagingCookie) && (
              <Typography color="text.secondary" sx={{ mt: 0.25, fontSize: 12.5 }}>
                {[read.parameterList.length > 0 && t('{names}: computed when the program runs', { names: read.parameterList.map((name) => `{${name}}`).join(', ') }),
                  read.key && t('{keys}: the values of {column} the rows of {rows} have, some at a time', { keys: '{keys}', column: read.key.attribute, rows: read.key.fromVar }),
                  !read.isPagingCookie && t('paged by page number, without the paging cookie')].filter(Boolean).join(' · ')}
              </Typography>
            )}
          </Box>
          {(read || code) && (
            <Box sx={{ flex: 1, minHeight: 0, borderTop: 1, borderColor: 'divider' }}>
              <CodeEditor key={read ? 'xml' : program.lang} lang={read ? 'xml' : program.lang} label={read ? 'FetchXML' : t(program.label)} value={read ? read.fetchXml : code} isReadOnly />
            </Box>
          )}
        </>
      )}
    </Box>
  );
});

// the method of a step in Batch.cs (the function in batch.js), from its comment to its closing brace
function stepCodeOf(result, step) {
  if (!step.fileLine) return '';
  const lineList = (result.fileList.find((one) => one.path === step.file)?.text ?? '').split('\n');
  const part = lineList.slice(step.fileLine - 1, step.fileLineEnd || step.fileLine);
  // without the indent every line of the method shares
  const indent = Math.min(...part.filter((line) => line.trim()).map((line) => line.length - line.trimStart().length));
  return part.map((line) => line.slice(indent)).join('\n');
}

function Tag({ children }) {
  return <Box component="span" sx={{ px: 0.75, border: 1, borderColor: 'divider', borderRadius: 1, color: 'text.secondary', fontSize: 11.5, lineHeight: '17px', whiteSpace: 'nowrap' }}>{children}</Box>;
}

function PlaceLink({ title, onClick, children }) {
  return (
    // the color of a link: these go somewhere
    <ButtonBase onClick={onClick} title={title} sx={{ px: 0.5, borderRadius: 0.75, fontSize: 12.5, color: 'info.main', whiteSpace: 'nowrap', '&:hover': { bgcolor: 'action.hover', textDecoration: 'underline' } }}>{children}</ButtonBase>
  );
}

// ---------- the files

// the folder of the program at the left, the file chosen at the right
export const FileView = observer(function FileView({ draftKey, result, isWindow = false }) {
  const file = result.fileList.find((one) => one.path === sqlStore.fileById[draftKey]) ?? result.fileList[0];
  return (
    <PanelSplit direction="row" sizeOf="first" size={uiState.get('s2f.csharp.treeWidth')} sizeMin={140} otherMin={200} sizeDefault={uiState.defaultOf('s2f.csharp.treeWidth')}
      onSizeChange={(width) => uiState.set('s2f.csharp.treeWidth', width)} label="Width of the folder of the program" sx={{ flex: 1 }}
      first={<FileTree draftKey={draftKey} result={result} pathShown={file.path} isWindow={isWindow} />}
      second={(
        <Box sx={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column', borderLeft: 1, borderColor: 'divider' }}>
          <Stack direction="row" spacing={1} sx={{ flex: 'none', alignItems: 'center', minHeight: 30, pl: 1.5, pr: 0.5, borderBottom: 1, borderColor: 'divider' }}>
            <Typography noWrap sx={{ flex: 'none', fontSize: 12.5, fontWeight: 600 }}>{file.path}</Typography>
            <Typography noWrap color="text.secondary" title={file.what} sx={{ flex: 1, minWidth: 0, fontSize: 12 }}>{file.what}</Typography>
            <Tooltip title={t('Copy the file')} disableInteractive>
              <IconButton size="small" aria-label={t('Copy the file')} onClick={(event) => (event.currentTarget.ownerDocument.defaultView ?? window).navigator.clipboard.writeText(file.text).then(() => store.noticeSet('success', 'Copied.'), () => store.noticeSet('error', 'The text could not be copied.'))}>
                <ContentCopyOutlined sx={{ fontSize: 15 }} />
              </IconButton>
            </Tooltip>
          </Stack>
          <Box sx={{ flex: 1, minHeight: 0 }}>
            <CodeEditor key={file.lang} lang={LANG_OF[file.lang] ?? 'text'} label={file.path} value={file.text} isReadOnly selection={sqlStore.fileCursorById[draftKey]} />
          </Box>
        </Box>
      )} />
  );
});

// the language of a file as the editor colors it
const LANG_OF = { csharp: 'csharp', javascript: 'javascript', xml: 'xml', sql: 'sql', json: 'json', text: 'settings' };
// The folder of the program: its folders, each folded or open, and its files, drawn by the general
// tree of the app (components/TreeView.jsx): the same tree as the queries kept of the side panel,
// here with nothing to rename or to move. A file is shown by a click; the words under the pointer
// say what it is; its names are searched from the head line
const FileTree = observer(function FileTree({ draftKey, result, pathShown, isWindow }) {
  const itemList = useMemo(() => fileItemList(result.fileList), [result.fileList]);
  return (
    <Box sx={{ flex: 1, minWidth: 0, overflow: 'auto', py: 0.5, px: 0.5 }}>
      <TreeView label="The files of the program" title={result.name} itemList={itemList} selectedId={pathShown} isSearchable searchPlaceholder="Search the files"
        foldedIdList={sqlStore.folderFoldedById[draftKey] ?? []} onFoldedChange={(list) => sqlStore.folderFoldedSet(draftKey, list)}
        onOpen={(item) => sqlStore.fileShow(draftKey, item.id)} titleOf={(item) => item.what}
        action={!isWindow && <WindowButton draftKey={draftKey} sx={{ my: -0.5 }} />} />
    </Box>
  );
});

// the things of the tree, from the paths of the files: the files of the folder itself first, as they
// come, then each folder with its own
function fileItemList(fileList) {
  const itemList = [];
  const walk = (prefix, parentId) => {
    const inside = fileList.filter((file) => file.path.startsWith(prefix));
    for (const file of inside) if (!file.path.slice(prefix.length).includes('/')) itemList.push({ id: file.path, parentId, name: file.path.slice(prefix.length), what: file.what, isFolder: false });
    const folderList = [...new Set(inside.map((file) => file.path.slice(prefix.length)).filter((rest) => rest.includes('/')).map((rest) => rest.split('/')[0]))];
    for (const folder of folderList) {
      const path = `${prefix}${folder}`;
      itemList.push({ id: path, parentId, name: folder, isFolder: true });
      walk(`${path}/`, path);
    }
  };
  walk('', null);
  return itemList;
}

// ---------- what is decided of a conversion

const SDK_LIST = [
  { value: 'dataverse-client', label: '.NET 8, Dataverse ServiceClient: online' },
  { value: 'xrm-tooling', label: '.NET Framework 4.8, CrmServiceClient: on-premises and online' },
];
// where a program in JavaScript runs, and with what it reads Dataverse (tsql_javascript.py RUNTIME)
const JAVASCRIPT_RUNTIME_LIST = [
  { value: 'node-webapi', label: 'Node.js 18 or later, Dataverse Web API v9.2 (fetch): online' },
];

// The options of the conversion of a text: asked once, applied together. A column whose name ends in
// "name" is listed with what it was taken for, since only a person knows a guess is wrong
const CsharpOption = observer(function CsharpOption({ draftKey, onClose }) {
  const draft = sqlStore.draftById[draftKey];
  const result = sqlStore.translationById[draftKey]?.result;
  const target = PROGRAM_TARGET_LIST.includes(draft?.target) ? draft.target : 'csharp';
  const [option, setOption] = useState(() => ({ ...OPTION_DEFAULT[target], ...(draft?.option ?? {}) }));
  const [name, setName] = useState(draft?.name ?? '');
  const [inputText, setInputText] = useState(() => (option.inputList ?? []).map((one) => `@${one}`).join(', '));
  if (!draft) return null;
  const isScratchDraft = isScratch(draftKey);
  const nameColumnList = result?.plan?.nameColumnList ?? [];
  const set = (patch) => setOption((old) => ({ ...old, ...patch }));
  const linkMax = Number(option.linkEntityMax);
  const inputList = inputText.split(/[\s,;]+/).filter(Boolean);
  const isInputValid = inputList.every((one) => /^@?[A-Za-z_#][\w#$@]*$/.test(one) && !one.startsWith('@@'));
  return (
    <FormDialog title={t('Options of the conversion')} lead={t(target === 'javascript' ? 'What is decided when the T-SQL is written as a JavaScript program. The program is written again with them.'
      : 'What is decided when the T-SQL is written as a C# program. The program is written again with them.')} actionLabel={t('Apply')}
      isDisabled={!Number.isInteger(linkMax) || linkMax < 0 || linkMax > 15 || !isInputValid} onClose={onClose}
      onAction={async () => { await sqlStore.programOptionSet(draftKey, { ...option, linkEntityMax: linkMax, inputList: inputList.map((one) => one.replace(/^@/, '')) }, isScratchDraft ? name.trim() : undefined); onClose(); }}>
      {isScratchDraft && (
        <TextField label={t('Name of the program')} value={name} onChange={(event) => setName(event.target.value)} placeholder="TsqlBatch"
          helperText={t('Its folder, its project and its namespace are called by it, in letters and digits.')} slotProps={{ inputLabel: { shrink: true } }} />
      )}
      {target === 'javascript' ? (
        <SelectField label={t('Where the program runs, and the API it reads Dataverse with')} value={option.runtime} onChange={(runtime) => set({ runtime })}
          optionList={JAVASCRIPT_RUNTIME_LIST.map((one) => ({ value: one.value, label: t(one.label) }))} />
      ) : <SelectField label={t('SDK the program connects with')} value={option.sdk} onChange={(sdk) => set({ sdk })} optionList={SDK_LIST.map((one) => ({ value: one.value, label: t(one.label) }))} />}
      <OptionSwitch label={t('Read only the rows a join needs')} isOn={option.isKeyedRead} onChange={(isKeyedRead) => set({ isKeyedRead })}
        text={t('A table joined to rows already read is asked for the rows of their keys, some keys at a time. Off: the whole table is read, in one go.')} />
      <OptionSwitch label={t('Join a table that may have several rows as a link-entity')} isOn={option.isLinkMany} onChange={(isLinkMany) => set({ isLinkMany })}
        text={t('Off: only a table joined on its own key (one row at most) is a link-entity of the query; any other is a read of its own. On: fewer queries, paged by page number, since a paging cookie can lose rows there.')} />
      <NumberField label={t('Link-entities in one query, at most')} value={option.linkEntityMax} min={0} max={15} onChange={(value) => set({ linkEntityMax: value })}
        helperText={t('From 0 to 15. Dataverse online takes 15; an older on-premises server may take 10.')} />
      <TextField label={t('Inputs given from outside the text')} value={inputText} onChange={(event) => setInputText(event.target.value)} placeholder="@from, @to" error={!isInputValid}
        helperText={t('The variables a report screen gives, which the T-SQL names but never declares, separated by commas. Each is a setting of the program; any other variable never declared is an error.')}
        slotProps={{ inputLabel: { shrink: true } }} />
      {nameColumnList.length > 0 && (
        <Box>
          <Typography variant="subtitle2" sx={{ fontSize: 13 }}>{t('Columns whose name ends in "name"')}</Typography>
          <Typography color="text.secondary" sx={{ fontSize: 12.5, mb: 1 }}>{t('In the views of the database, new_xname is the label of the column new_x (a choice, a lookup). The API has no such column: it answers the label with new_x.')}</Typography>
          <Stack spacing={1}>
            {nameColumnList.map((one) => {
              const key = `${one.table}.${one.column}`;
              return (
                <Stack key={key} direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                  <Typography sx={{ flex: 1, minWidth: 0, fontSize: 13, overflowWrap: 'anywhere' }}>{key}{one.isGuess && !option.nameColumn[key] ? <Typography component="span" color="text.secondary" sx={{ fontSize: 12 }}> · {t('guessed')}</Typography> : null}</Typography>
                  <SelectField isCompact label={t('Read as')} value={option.nameColumn[key] ?? one.as} onChange={(value) => set({ nameColumn: { ...option.nameColumn, [key]: value } })} sx={{ width: 250, flex: 'none' }}
                    optionList={[{ value: 'label', label: t('The label of {column}', { column: one.base }) }, { value: 'column', label: t('A column of its own') }]} />
                </Stack>
              );
            })}
          </Stack>
        </Box>
      )}
    </FormDialog>
  );
});

function OptionSwitch({ label, text, isOn, onChange }) {
  return (
    <Box>
      <FormControlLabel control={<Switch size="small" checked={isOn} onChange={(event) => onChange(event.target.checked)} />} label={label} slotProps={{ typography: { sx: { fontSize: 14 } } }} sx={{ ml: -0.5 }} />
      <Typography color="text.secondary" sx={{ fontSize: 12.5, pl: 4.75 }}>{text}</Typography>
    </Box>
  );
}

// the buttons of a text refused as one FetchXML query because it is a batch: written as a program instead, in either language
export function CsharpTakeButton({ sql }) {
  return (
    <Stack direction="row" spacing={1}>
      <ActionButton variant="contained" onClick={() => sqlStore.programScratchTake(sql, 'csharp')}>Write it as a C# program</ActionButton>
      <ActionButton onClick={() => sqlStore.programScratchTake(sql, 'javascript')}>As a JavaScript program</ActionButton>
    </Stack>
  );
}
