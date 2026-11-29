// A view narrowed by a scope (doc/dmt_core_scope.md#narrowing-a-view): what a diagram of tables, or of
// option sets, draws of what it would draw, the scope it is narrowed by remembered per view. Pure.
//
//   a view that draws tables takes a table scope alone; one that draws option sets alone, an option set
//   scope. What is out of the scope is not drawn (a lookup leaving it is drawn as the table it reaches)
//
//   scopeViewRefText(ref) / scopeViewRefOf(text)   a reference as the remembered map keeps it:
//                                                  {holder}/{scope}, {holder}/{scope}/{g1},{g2}
//   scopeViewRead(map, view) / scopeViewWrite(map, view, ref)   uiState scope.viewChosen
//   scopeViewIsIn(selected, logical)               whether a table is drawn: no scope, or one it finds
//   scopeViewCountText(selected, shown, total)     how many of how many are drawn: 6/36
import { SCOPE_THING_LABEL, scopeGroupNameList, scopeRefText } from './scope-data.js';

const same = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text);

export const SCOPE_VIEW_ENTRY = 'scope.viewChosen';

export function scopeViewRefText(ref) {
  if (!ref?.scope) return '';
  return [ref.holder ?? '', ref.scope, (ref.groupList ?? []).join(',')].filter((part, index) => index < 2 || part).join('/');
}

export function scopeViewRefOf(text) {
  const [holder, scope, group] = String(text || '').split('/');
  if (!scope) return null;
  const groupList = String(group || '').split(',').filter(Boolean);
  return { holder, scope, ...(groupList.length ? { groupList } : {}) };
}

export const scopeViewRead = (map, view) => scopeViewRefOf((map ?? {})[view]);

// the map with the scope of one view: none is forgotten
export function scopeViewWrite(map, view, ref) {
  const next = { ...(map ?? {}) };
  const text = scopeViewRefText(ref);
  if (text) next[view] = text; else delete next[view];
  return next;
}

// the same reference: the same scope, the same groups in any order
export const scopeViewRefSame = (one, two) => (one?.scope ?? '') === (two?.scope ?? '') && (one?.holder ?? '') === (two?.holder ?? '')
  && [...(one?.groupList ?? [])].sort().join(',') === [...(two?.groupList ?? [])].sort().join(',');

// selected: what scope/select answered ({ logicalList }), null without a scope
export const scopeViewIsIn = (selected, logical) => !selected || (selected.logicalSet ?? new Set(selected.logicalList ?? [])).has(logical);

// the scope as a view says it: its name and the groups named (Members:{Masters,Ledgers}); none: ''
export function scopeViewText(ref, holderList = []) {
  if (!ref?.scope) return '';
  for (const holder of holderList) {
    if (ref.holder && holder.holder !== ref.holder) continue;
    const scope = (holder.scopeList ?? []).find((one) => one.id === ref.scope);
    if (scope) return scopeRefText(scope.name, scopeGroupNameList(scope, ref.groupList ?? []));
  }
  return ref.scope;
}

// how many are drawn of how many: '6/36'
export const scopeViewCountText = (shown, total) => (Number.isFinite(shown) && Number.isFinite(total) ? `${shown}/${total}` : '');

// the words of the chip of a view: what it is narrowed to, or that every one is drawn
export function scopeViewChipText(ref, holderList, { type = 'table', count = '', word = same } = {}) {
  const text = scopeViewText(ref, holderList);
  if (!text) return word(type === 'choice' ? 'Every option set' : 'Every table');
  return [text, count].filter(Boolean).join(' · ');
}

export const scopeViewThingOf = (type) => SCOPE_THING_LABEL[type] ?? SCOPE_THING_LABEL.table;
