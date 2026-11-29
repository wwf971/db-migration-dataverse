import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import InputAdornment from '@mui/material/InputAdornment';
import TextField from '@mui/material/TextField';
import AddOutlined from '@mui/icons-material/AddOutlined';
import RemoveOutlined from '@mui/icons-material/RemoveOutlined';
import { t } from '../i18n.js';
import { WhyDisabled } from './index.jsx';
import { NUMBER_DRAG_THRESHOLD, numberBaseOf, numberDragValue, numberNormalize, numberTextRead } from './number-value.js';

// A number typed, stepped or dragged (doc/dmt_impl_ui.md#numbers): the field of every number of the
// app. Its behaviour is the number value of react-comp-misc (NumValue, the numbers of PropEditor, as
// Blender's), its look Material UI's, as the other fields of a form:
//
//   a drag sideways        the value follows, a step every 8 pixels; let go, it is kept. While it is
//                          dragged a Cancel stands under the field: let go there, nothing changes
//   a click (no drag)      the value is typed, all of it chosen: Enter or leaving keeps it, Escape
//                          puts it back (and does not close the dialog around it)
//   − and +                a step down or up; ArrowDown / ArrowUp too while typing (Shift: ten)
//   Tab into it            typed, as a click
// It keeps its step (its decimals) and its bounds, whatever is typed or dragged. A field that may be
// left empty (isEmptyAllowed: it then takes a default, shown in grey as its placeholder) is emptied
// by typing nothing; a step or a drag from empty starts at that default.
//
//   value            a number, or '' (empty); a text of a number is read as one
//   onChange(next)   a number, or '' when emptied; told only when it changes
//   min, max, step   its bounds and its step (1 when absent)
//   disabledWhy      what keeps it from being changed, while disabled (doc/dmt_core_principle.md: a
//                    control that cannot be used says why), under the pointer (WhyDisabled)
//   placeholder, isEmptyAllowed, label, helperText, disabled, error, size, sx, ariaLabel   as a TextField
export function NumberField({ value, onChange, min, max, step = 1, placeholder, isEmptyAllowed = false, label, helperText, disabled = false, disabledWhy, error, size, sx, ariaLabel }) {
  const option = { min, max, step };
  const isEmpty = value === '' || value === null || value === undefined;
  const valueNum = isEmpty ? null : Number(value);
  // the text being typed (null: not typing), the value a drag has reached (null: no drag)
  // (typedRef: the same, read where an event follows another before a render: the blur after Escape)
  const [typed, setTypedState] = useState(null);
  const typedRef = useRef(null);
  const setTyped = (next) => { typedRef.current = next; setTypedState(next); };
  const [dragValue, setDragValue] = useState(null);
  const [cancel, setCancel] = useState(null);
  const inputRef = useRef(null);
  const rootRef = useRef(null);
  const pressRef = useRef(null);
  // a drag just ended: the click the browser sends after it (on the field, which Material UI answers
  // by focusing its input) is not a click on the value
  const dragEndedRef = useRef(false);
  const base = numberBaseOf(valueNum, placeholder, min);
  const shown = typed ?? (dragValue !== null ? String(dragValue) : isEmpty ? '' : String(valueNum));

  const emit = (next) => {
    if (next === '' ? isEmpty : next === valueNum) return;
    onChange(next);
  };
  const stepBy = (count) => {
    const next = numberNormalize(numberBaseOf(typed !== null ? numberTextRead(typed) ?? valueNum : valueNum, placeholder, min) + count * Number(step || 1), option);
    if (typed !== null) setTyped(String(next));
    emit(next);
  };
  const typingStart = () => {
    if (disabled || typedRef.current !== null) return;
    setTyped(isEmpty ? '' : String(valueNum));
  };
  const typingEnd = (isKept) => {
    const text = typedRef.current;
    if (text === null) return;
    setTyped(null);
    if (!isKept) return;
    const read = numberTextRead(text, { isEmptyAllowed });
    if (read === null) return;
    emit(read === '' ? '' : numberNormalize(read, option));
  };
  // typing: the focus in the field, every figure chosen
  useEffect(() => {
    if (typed === null) return;
    const input = inputRef.current;
    if (input && document.activeElement !== input) input.focus({ preventScroll: true });
    input?.select();
  }, [typed === null]); // eslint-disable-line react-hooks/exhaustive-deps

  // a press on the value while it is not typed: a drag sideways, or a click (then typed)
  const pressBegin = (event) => {
    if (disabled || typed !== null || ![0, 1].includes(event.button)) return;
    event.preventDefault();
    const press = { pointerId: event.pointerId, xStart: event.clientX, start: base, valueNow: base, isMoved: false };
    pressRef.current = press;
    const isOverCancel = (x, y) => Boolean(document.elementFromPoint(x, y)?.closest('.dmt-number-drag-cancel'));
    const move = (moveEvent) => {
      if (moveEvent.pointerId !== press.pointerId) return;
      const deltaX = moveEvent.clientX - press.xStart;
      if (!press.isMoved && Math.abs(deltaX) <= NUMBER_DRAG_THRESHOLD) return;
      moveEvent.preventDefault();
      if (!press.isMoved) {
        press.isMoved = true;
        document.body.style.cursor = 'ew-resize';
        const rect = rootRef.current?.getBoundingClientRect();
        if (rect) setCancel({ left: rect.left, top: rect.bottom + 4, width: Math.max(80, Math.min(120, rect.width)), isHover: false });
      }
      press.valueNow = numberDragValue(press.start, deltaX, option);
      setDragValue(press.valueNow);
      const isHover = isOverCancel(moveEvent.clientX, moveEvent.clientY);
      setCancel((before) => (before && before.isHover !== isHover ? { ...before, isHover } : before));
    };
    const end = (upEvent) => {
      if (upEvent.pointerId !== press.pointerId) return;
      document.removeEventListener('pointermove', move, true);
      document.removeEventListener('pointerup', end, true);
      document.removeEventListener('pointercancel', end, true);
      pressRef.current = null;
      if (press.isMoved) {
        document.body.style.cursor = '';
        dragEndedRef.current = true;
        window.setTimeout(() => { dragEndedRef.current = false; }, 0);
        const isCancelled = upEvent.type === 'pointercancel' || isOverCancel(upEvent.clientX, upEvent.clientY);
        setDragValue(null);
        setCancel(null);
        if (!isCancelled) emit(press.valueNow);
      } else if (upEvent.type !== 'pointercancel') typingStart();
    };
    document.addEventListener('pointermove', move, true);
    document.addEventListener('pointerup', end, true);
    document.addEventListener('pointercancel', end, true);
  };

  const keyDown = (event) => {
    if (typed === null) return;
    if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
      event.preventDefault();
      typingEnd(true);
      inputRef.current?.blur();
    } else if (event.key === 'Escape') {
      // the typing ends; a dialog around it stays open
      event.preventDefault();
      event.stopPropagation();
      typingEnd(false);
      inputRef.current?.blur();
    } else if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      event.preventDefault();
      stepBy((event.key === 'ArrowUp' ? 1 : -1) * (event.shiftKey ? 10 : 1));
    }
  };

  const stepButton = (count, Icon, name) => (
    <InputAdornment position={count < 0 ? 'start' : 'end'} sx={{ mx: 0 }}>
      <IconButton size="small" edge={count < 0 ? 'start' : 'end'} tabIndex={-1} disabled={disabled} aria-label={name}
        onPointerDown={(event) => event.preventDefault()} onClick={() => stepBy(count)} sx={{ p: 0.25 }}>
        <Icon sx={{ fontSize: size === 'small' ? 15 : 17 }} />
      </IconButton>
    </InputAdornment>
  );

  const field = (
    <>
      <TextField ref={rootRef} label={label} value={shown} placeholder={placeholder} helperText={helperText} disabled={disabled} error={error} size={size} sx={sx}
        onChange={(event) => { if (typed !== null) setTyped(event.target.value); }}
        onClickCapture={(event) => { if (!dragEndedRef.current) return; event.preventDefault(); event.stopPropagation(); }}
        // the focus from the keyboard (Tab): typed; a press decides itself (a drag, or a click typing it)
        onFocus={() => { if (!pressRef.current && !dragEndedRef.current) typingStart(); }}
        onBlur={() => typingEnd(true)} onKeyDown={keyDown}
        slotProps={{
          inputLabel: { shrink: true },
          input: { readOnly: typed === null, startAdornment: stepButton(-1, RemoveOutlined, t('One step less')), endAdornment: stepButton(1, AddOutlined, t('One step more')) },
          htmlInput: {
            ref: inputRef,
            inputMode: 'decimal',
            'aria-label': ariaLabel ?? (typeof label === 'string' ? label : undefined),
            onPointerDownCapture: pressBegin,
            style: { textAlign: 'center', fontVariantNumeric: 'tabular-nums', cursor: disabled ? 'default' : typed === null ? 'ew-resize' : 'text', userSelect: typed === null ? 'none' : 'text' },
          },
        }} />
      {cancel ? createPortal(
        <Box className="dmt-number-drag-cancel" sx={(theme) => ({
          position: 'fixed', left: cancel.left, top: cancel.top, width: cancel.width, zIndex: theme.zIndex.tooltip, py: 0.5, textAlign: 'center', borderRadius: 1,
          border: 1, borderColor: cancel.isHover ? 'error.main' : 'divider', bgcolor: cancel.isHover ? 'error.main' : 'background.paper', color: cancel.isHover ? 'error.contrastText' : 'text.secondary',
          fontSize: 12, boxShadow: 2, cursor: 'ew-resize', userSelect: 'none',
        })}>
          {t('Cancel')}
        </Box>,
        document.body,
      ) : null}
    </>
  );
  return disabled && disabledWhy ? <WhyDisabled why={disabledWhy} sx={{ display: 'flex', flexDirection: 'column' }}>{field}</WhyDisabled> : field;
}
