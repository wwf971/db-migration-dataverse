// What the pages of the scopes compute (doc/dmt_core_scope.md#in-the-app): the words of a scope and of
// its items, the names a person types read as items, a scope named by a field. Pure: nothing here
// reads the store, and every function takes the word of the app (t) where it says something.
const same = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text);

export const SCOPE_TYPE_LIST = ['table', 'choice'];
export const SCOPE_TYPE_LABEL = { table: 'Table scope', choice: 'Option set scope' };
// what a scope is a set of, counted: '{count} tables'
export const SCOPE_COUNT_TEXT = { table: '{count} tables', choice: '{count} option sets' };
export const SCOPE_THING_LABEL = { table: 'Tables', choice: 'Option sets' };
export const SCOPE_STATE_LABEL = { matched: 'found', ambiguous: 'several found', missing: 'not found' };
export const SCOPE_STATE_COLOR = { matched: 'success', ambiguous: 'warning', missing: 'error' };
// the option sets derived from tables (backend dmt/suggest/suggest_choice.py)
export const CHOICE_KIND_LIST = ['both', 'local', 'global'];
export const CHOICE_KIND_LABEL = { both: 'Local and global', local: 'Local only', global: 'Global only' };

// where a scope stands in the path system: under its holder
export const scopePathOf = (holderPath, id) => `${holderPath}/scope/${id}`;

// what a path of a scope names: { holder (the id of the database or of the check plan), id }; null for any other
export function scopePathRead(path) {
  const part = String(path || '').split('/').filter(Boolean);
  if (part[0] === 'database' && part[2] === 'scope' && part[3]) return { holder: part[1], id: part[3], holderPath: `/database/${part[1]}` };
  if (part[0] === 'check' && part[1] === 'plan' && part[3] === 'scope' && part[4]) return { holder: part[2], id: part[4], holderPath: `/check/plan/${part[2]}` };
  return null;
}

// an item as a person reads it: its display name, its logical name
export const scopeItemText = (item) => [item.name, item.logical].filter(Boolean).join(' · ');

// a logical name of Dataverse: lower-case letters, digits and "_"
const LOGICAL_REGEX = /^[a-z][a-z0-9_]*$/;

// The names a person typed or pasted, read as items. One per line; a line is a logical name
// (new_member), a display name (会員情報), or both, the logical name first, set apart by a tab, a
// comma or " | " (a row copied from a sheet). What is no logical name is taken as a display name.
// Answers { itemList, lineCount }; an empty line and a line said twice count for nothing
export function scopeItemListParse(text) {
  const itemList = [];
  const seen = new Set();
  let lineCount = 0;
  for (const raw of String(text ?? '').split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    lineCount += 1;
    const cellList = line.split(/\t|\s\|\s|,|、/).map((one) => one.trim()).filter(Boolean);
    let item;
    if (cellList.length >= 2 && (LOGICAL_REGEX.test(cellList[0]) || LOGICAL_REGEX.test(cellList[1]))) {
      const [logical, name] = LOGICAL_REGEX.test(cellList[0]) ? cellList : [cellList[1], cellList[0]];
      item = { logical, name };
    } else {
      item = LOGICAL_REGEX.test(line) ? { logical: line } : { name: line };
    }
    const key = (item.logical ?? `name:${item.name}`).toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    itemList.push(item);
  }
  return { itemList, lineCount };
}

// ---------- groups, and a scope named by something using it (doc/dmt_core_scope.md#groups)

// a scope named with its groups, as a text: Members, Members:Masters, Members:{Masters,Ledgers}
export function scopeRefText(scopeName, groupNameList = []) {
  const list = groupNameList.filter(Boolean);
  if (list.length === 0) return scopeName;
  return list.length === 1 ? `${scopeName}:${list[0]}` : `${scopeName}:{${list.join(',')}}`;
}

// the names of the groups a reference names, in the order of the scope; a group the scope lacks is left out
export const scopeGroupNameList = (scope, groupIdList = []) => (scope?.groupList ?? []).filter((one) => groupIdList.includes(one.id)).map((one) => one.name);

// what may not stand in the name of a group: the marks of the text naming a scope with its groups
export const GROUP_NAME_FORBIDDEN = /[:{},]/;
export function groupNameProblem(name, groupList = [], groupId = '') {
  const text = String(name ?? '').trim();
  if (!text) return 'A group has a name.';
  if (GROUP_NAME_FORBIDDEN.test(text)) return 'A name holds none of : { } ,';
  if (text.toLowerCase() === 'all') return '"all" names the whole scope: a group has another name.';
  if (groupList.some((one) => one.id !== groupId && one.name.trim().toLowerCase() === text.toLowerCase())) return 'The scope has a group of this name already.';
  return '';
}

// the scope a reference names, as the value of the field choosing it (its groups are chosen beside it), and back
export const scopeRefKeyOf = (ref) => (!ref ? '' : ref.from === 'tables' ? `tables:${ref.kind ?? 'both'}` : `scope:${ref.holder ?? ''}:${ref.scope}`);
export function scopeRefOfKey(key) {
  if (!key) return null;
  if (key.startsWith('tables:')) return { from: 'tables', kind: key.slice(7) };
  const [, holder, scope] = key.split(':');
  return holder ? { holder, scope } : { scope };
}

// the scope a reference names among those offered: { holder, label, scope } or null
export function scopeOfRef(ref, holderList = []) {
  if (!ref?.scope) return null;
  for (const holder of holderList) {
    const scope = (holder.scopeList ?? []).find((one) => one.id === ref.scope && (!ref.holder || ref.holder === holder.holder));
    if (scope) return { holder: holder.holder, label: holder.label, scope };
  }
  return null;
}

// What a field choosing a scope offers: nothing (everything read), then, for option sets, those derived
// from the tables of concern, then the scopes of each holder under the name of the holder.
//   holderList: [{ holder, label, scopeList }]: the holders whose scopes may be named (the database, the plan)
// Answers [{ value, label }]
export function scopeOptionListBuild({ type, holderList = [], isDerivedOffered = false, word = same }) {
  const out = [];
  if (type === 'choice' && isDerivedOffered) {
    for (const kind of CHOICE_KIND_LIST) out.push({ value: `tables:${kind}`, label: word('Those its tables of concern use: {kind}', { kind: word(CHOICE_KIND_LABEL[kind]).toLowerCase() }) });
  }
  for (const holder of holderList) {
    for (const scope of (holder.scopeList ?? []).filter((one) => one.type === type)) {
      out.push({ value: `scope:${holder.holder}:${scope.id}`, label: word('{name} ({count}) · of {holder}', { name: scope.name, count: scope.itemCount, holder: holder.label }) });
    }
  }
  return out;
}

// what is of concern of a database parameter, in a few words: "12 of 340 tables"
export function concernCountText(concern, type, word = same) {
  if (!concern) return '';
  const [count, total] = type === 'table' ? [concern.tableCount, concern.tableTotal] : [concern.choiceCount, concern.choiceTotal];
  const scope = type === 'table' ? concern.tableScope : concern.choiceScope;
  if (!scope) return word(type === 'table' ? 'every table read ({count})' : 'every option set read ({count})', { count: total ?? 0 });
  return word(type === 'table' ? '{count} of {total} tables' : '{count} of {total} option sets', { count: count ?? 0, total: total ?? 0 });
}

// the scope something of concern comes from, in a few words
export function concernScopeText(scope, word = same) {
  if (!scope) return '';
  if (scope.from === 'tables') return word('those its tables of concern use: {kind}', { kind: word(CHOICE_KIND_LABEL[scope.kind ?? 'both']).toLowerCase() });
  if (scope.isMissing) return word('a scope that is gone');
  return word('the scope {name} of {holder}', { name: scope.text ?? scope.name ?? scope.scope, holder: scope.holderName ?? '' });
}

// where a scope came from, in a few words: imported, derived, or made here ('')
export function scopeOriginText(scope, word = same, nameOf = () => '') {
  if (scope.derive) return word('derived from {name}: {kind}', { name: nameOf(scope.derive.scope) || word('a table scope'), kind: word(CHOICE_KIND_LABEL[scope.derive.kind] ?? scope.derive.kind).toLowerCase() });
  if (scope.from?.file) return word('imported from {file}', { file: scope.from.file });
  if (scope.from) return word('imported');
  return '';
}

// a scope imported from a file, said where it came from: the file, and what held it where the file was
// written (by name alone: it is no resource here)
export function scopeFileOriginText(from, word = same, kindLabelOf = (kind) => kind) {
  if (!from?.file) return '';
  return from.holderName ? word('the file {file}, written from {holder} ({kind})', { file: from.file, holder: from.holderName, kind: word(kindLabelOf(from.holderKind)) })
    : word('the file {file}', { file: from.file });
}

// the kinds a list of names is narrowed to, by what its things are (components/NameTickList filterList)
export const SCOPE_FILTER_LIST = {
  table: [{ id: 'custom', label: 'Custom', test: (item) => Boolean(item.entry.isCustom && !item.entry.isIntersect) }, { id: 'system', label: 'System', test: (item) => !item.entry.isCustom && !item.entry.isIntersect },
    { id: 'intersect', label: 'N:N', test: (item) => Boolean(item.entry.isIntersect) }, { id: 'read', label: 'With columns read', test: (item) => Boolean(item.entry.isRead) }],
  choice: [{ id: 'global', label: 'Global', test: (item) => Boolean(item.entry.isGlobal) }, { id: 'local', label: 'Local', test: (item) => !item.entry.isGlobal }],
};

// an entry of a reading as a row of a tick list
export function scopeEntryItemOf(type, entry, word = same) {
  const note = type === 'table'
    ? [entry.isIntersect ? word('N:N') : word(entry.isCustom ? 'custom' : 'system'), entry.isRead ? word('{count} columns', { count: entry.columnCount ?? 0 }) : word('columns not read yet')].join(' · ')
    : [word(entry.isGlobal ? 'global' : 'local'), word('{count} options', { count: entry.optionCount ?? 0 })].join(' · ');
  return { id: entry.logical, name: entry.name || entry.logical, sub: entry.logical, note, entry };
}
