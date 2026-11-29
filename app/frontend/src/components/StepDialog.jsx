// Something made step by step, as a questionnaire (doc/dmt_core_principle.md: making something is
// asked one question at a time). One question a step, in a dialog of one size whatever the step holds,
// the steps drawn as segments at its top (how many there are, which one this is, which are answered);
// Back and Next under it, each said why when it cannot be used, the last step making it. Only Cancel
// and Escape close it: a click beside it is no answer, and closing would lose every answer given
//
//   <StepDialog title stepList finishLabel busyKey onFinish onClose width? />
//     stepList   the steps of the path the answers so far lead along (an answer may change the steps
//                after it): [{ id, label (a word or two, in the bar), title (the question), lead?, body,
//                isReady, why? (what the step still lacks, said on Next) }]
//     onFinish   what the last step does (a promise: the dialog stays while it runs, busyKey)
//
//   <ChoiceCards value onChange optionList columnCount? label? />
//     one answer among a few, each a card saying what it means: [{ value, label, description, icon?,
//     isDisabled?, why? }]. A card that cannot be chosen says why on itself
import { useEffect, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import ButtonBase from '@mui/material/ButtonBase';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import CheckOutlined from '@mui/icons-material/CheckOutlined';
import { t } from '../i18n.js';
import { ActionButton, DIALOG_TOP } from './index.jsx';
import { SteadyText } from './SteadyText.jsx';

// one height for every step: the dialog never jumps between them
const STEP_DIALOG_HEIGHT = `min(720px, calc(100% - ${DIALOG_TOP * 2}px))`;

export function StepDialog({ title, stepList, finishLabel, finishIcon, busyKey, onFinish, onClose, width = 'md' }) {
  const [at, setAt] = useState(0);
  const contentRef = useRef(null);
  const index = Math.max(0, Math.min(at, stepList.length - 1));
  const step = stepList[index];
  const isLast = index === stepList.length - 1;
  // a step may be gone to when every step before it is answered
  const isReachable = (target) => stepList.slice(0, target).every((one) => one.isReady);
  useEffect(() => { contentRef.current?.scrollTo?.({ top: 0 }); }, [index]);
  return (
    <Dialog open onClose={(event, reason) => { if (reason !== 'backdropClick') onClose(); }} maxWidth={width} fullWidth aria-labelledby="step-dialog-title"
      sx={{ '& .MuiDialog-container': { alignItems: 'flex-start' } }}
      slotProps={{ paper: { sx: { mt: `${DIALOG_TOP}px`, mb: `${DIALOG_TOP}px`, height: STEP_DIALOG_HEIGHT, maxHeight: `calc(100% - ${DIALOG_TOP * 2}px)` } } }}>
      <DialogTitle id="step-dialog-title" component="h2" variant="h6" sx={{ pb: 1 }}>{title}</DialogTitle>
      <Box sx={{ px: 3, pb: 1.5, flex: 'none' }}>
        <StepBar stepList={stepList} index={index} isReachable={isReachable} onGo={setAt} />
      </Box>
      <DialogContent ref={contentRef} dividers sx={{ display: 'flex', flexDirection: 'column', gap: 1.75, borderBottom: 'none' }}>
        <Box sx={{ flex: 'none' }}>
          <Typography component="h3" sx={{ fontSize: 17, fontWeight: 600 }}>{step.title}</Typography>
          {step.lead && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{step.lead}</Typography>}
        </Box>
        {step.body}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 1.5, borderTop: 1, borderColor: 'divider' }}>
        <Button variant="text" onClick={onClose}>{t('Cancel')}</Button>
        <Box sx={{ flex: 1 }} />
        <ActionButton variant="outlined" disabled={index === 0} disabledWhy={t('This is the first question: nothing before it to go back to.')} onClick={() => setAt(index - 1)}>Back</ActionButton>
        {isLast
          ? <ActionButton variant="contained" icon={finishIcon} busyKey={busyKey} disabled={!step.isReady} disabledWhy={step.why} onClick={onFinish}>{finishLabel}</ActionButton>
          : <ActionButton variant="contained" disabled={!step.isReady} disabledWhy={step.why} onClick={() => setAt(index + 1)}>Next</ActionButton>}
      </DialogActions>
    </Dialog>
  );
}

// The steps as segments, as wide as one another whatever their words: a bar each, its number and
// word under it. Answered ones are filled and marked, the one shown filled and bold, those after it
// empty; one answered (or reachable) is gone back to by a click
function StepBar({ stepList, index, isReachable, onGo }) {
  return (
    <Box role="list" aria-label={t('Steps')} sx={{ display: 'grid', gridTemplateColumns: `repeat(${stepList.length}, minmax(0, 1fr))`, gap: 0.75 }}>
      {stepList.map((one, at) => {
        const isCurrent = at === index;
        const isDone = at < index;
        const canGo = !isCurrent && isReachable(at);
        return (
          <ButtonBase key={one.id} role="listitem" disabled={!canGo} onClick={() => onGo(at)} aria-current={isCurrent ? 'step' : undefined}
            aria-label={`${t('Step {at} of {count}', { at: at + 1, count: stepList.length })}: ${one.label}`}
            sx={{ display: 'block', textAlign: 'left', borderRadius: 1, p: 0.25, '&:hover .step-bar': canGo ? { bgcolor: 'primary.light' } : undefined }}>
            <Box className="step-bar" sx={{ height: 4, borderRadius: 2, bgcolor: isCurrent || isDone ? 'primary.main' : 'divider', opacity: isDone ? 0.55 : 1 }} />
            <Stack direction="row" spacing={0.5} sx={{ mt: 0.75, alignItems: 'center', minWidth: 0 }}>
              {isDone ? <CheckOutlined sx={{ fontSize: 14, color: 'primary.main', flex: 'none' }} />
                : <Typography component="span" sx={{ fontSize: 12, fontWeight: 600, color: isCurrent ? 'primary.main' : 'text.disabled', flex: 'none', fontVariantNumeric: 'tabular-nums' }}>{at + 1}</Typography>}
              <Typography component="span" sx={{ display: 'flex', minWidth: 0, fontSize: 12.5, color: isCurrent ? 'text.primary' : isDone ? 'text.secondary' : 'text.disabled' }}><SteadyText isBold={isCurrent}>{one.label}</SteadyText></Typography>
            </Stack>
          </ButtonBase>
        );
      })}
    </Box>
  );
}

export function ChoiceCards({ value, onChange, optionList, columnCount = 2, label }) {
  return (
    <Box role="radiogroup" aria-label={label} sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: `repeat(${columnCount}, minmax(0, 1fr))` }, gap: 1.25 }}>
      {optionList.map((option) => {
        const isChosen = option.value === value;
        return (
          <ButtonBase key={option.value} role="radio" aria-checked={isChosen} disabled={option.isDisabled} onClick={() => onChange(option.value)}
            sx={{ display: 'flex', alignItems: 'flex-start', gap: 1.5, textAlign: 'left', p: 1.75, borderRadius: 1.5, border: 1.5, height: '100%',
              borderColor: isChosen ? 'primary.main' : 'divider', bgcolor: isChosen ? 'action.selected' : 'transparent', opacity: option.isDisabled ? 0.6 : 1,
              transition: 'border-color 120ms, background-color 120ms', '&:hover': { borderColor: isChosen ? 'primary.main' : 'text.secondary' },
              '&.Mui-focusVisible': { boxShadow: (theme) => `0 0 0 2px ${theme.palette.primary.main}55` } }}>
            {/* the mark of a choice: a round one, filled when chosen */}
            <Box sx={{ flex: 'none', mt: 0.25, width: 18, height: 18, borderRadius: '50%', border: 2, borderColor: isChosen ? 'primary.main' : 'text.disabled', display: 'grid', placeItems: 'center' }}>
              {isChosen && <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: 'primary.main' }} />}
            </Box>
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                {option.icon && <Box sx={{ display: 'flex', color: isChosen ? 'primary.main' : 'text.secondary', '& svg': { fontSize: 20 } }}>{option.icon}</Box>}
                <Typography sx={{ fontSize: 14.5, fontWeight: 600 }}>{option.label}</Typography>
              </Stack>
              {option.description && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{option.description}</Typography>}
              {option.isDisabled && option.why && <Typography variant="body2" color="warning.main" sx={{ mt: 0.75 }}>{option.why}</Typography>}
            </Box>
          </ButtonBase>
        );
      })}
    </Box>
  );
}
