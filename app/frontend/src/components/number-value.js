// What NumberField (components/NumberField.jsx) does with the numbers it is given and typed, pure:
// the value of a field kept on its step and within its bounds, the text typed read, the value a drag
// sideways reaches. The behaviour is the number value of react-comp-misc (NumValue, PropEditorValueNum:
// 2025/react-comp-misc/src/component/button/NumValue.jsx), the look the app's (doc/dmt_impl_ui.md#numbers).

// a drag sideways moves the value one step every this many pixels
export const NUMBER_DRAG_PX_PER_STEP = 8;
// how far the pointer goes before a press is a drag (else a click: the value is typed)
export const NUMBER_DRAG_THRESHOLD = 2;

// a number kept on its step (as many decimals as the step has) and within min and max
export function numberNormalize(valueRaw, { min, max, step = 1 } = {}) {
  let value = Number(valueRaw);
  if (!Number.isFinite(value)) value = 0;
  const stepNum = Number(step);
  if (Number.isFinite(stepNum) && stepNum > 0) {
    const decimalCount = String(stepNum).split('.')[1]?.length ?? 0;
    value = Number((Math.round(value / stepNum) * stepNum).toFixed(decimalCount));
  }
  if (Number.isFinite(min)) value = Math.max(min, value);
  if (Number.isFinite(max)) value = Math.min(max, value);
  return value;
}

// the text typed in a field: a number, '' (emptied, where a field may be: it then takes a default,
// its placeholder), or null (not a number: the field goes back to what it was)
export function numberTextRead(text, { isEmptyAllowed = false } = {}) {
  const trimmed = String(text ?? '').trim().replace(/,/g, '');
  if (trimmed === '') return isEmptyAllowed ? '' : null;
  const value = Number(trimmed);
  return Number.isFinite(value) ? value : null;
}

// what a step or a drag starts from: the value, else (an empty field) the default it shows in grey
// when that is a number, else its least value, else 0
export function numberBaseOf(value, placeholder, min) {
  if (value !== '' && value !== null && value !== undefined && Number.isFinite(Number(value))) return Number(value);
  const shown = Number(placeholder);
  if (placeholder !== undefined && placeholder !== '' && Number.isFinite(shown)) return shown;
  return Number.isFinite(min) ? min : 0;
}

// the value a drag sideways reaches: a step every NUMBER_DRAG_PX_PER_STEP pixels from where it started
export function numberDragValue(start, deltaX, option = {}) {
  const stepNum = Number(option.step ?? 1);
  const step = Number.isFinite(stepNum) && stepNum > 0 ? stepNum : 1;
  return numberNormalize(start + Math.round(deltaX / NUMBER_DRAG_PX_PER_STEP) * step, option);
}
