// The shape the app was left in (doc/dmt_impl_config.md#remembered-state): the size of the window,
// of the panes, what is folded, the widths of the columns of tables, the modes chosen. Kept by the
// backend in the data folder (ui-state.json), per build target, against the list of valid entries
// declared once (backend/dmt/core/ui_state_entry.yaml), which this module reads for the defaults.
//
//   uiState.get(key)          the value, else the default of its entry
//   uiState.set(key, value)   shown at once, written a moment later (writes are gathered); null
//                             forgets it. A key the list does not declare is kept for this visit
//                             only, and said in the console: declare it there
//   uiState.listOf(key, name), listSet(key, name, list)   one list of an entry of lists by name
//   uiState.listChange(key, before, after)   a list shared by several trees, changed by one of them
//   uiState.flush()           what is not written yet, written now (the window is about to close)
//   uiState.staleList         what the file holds that the app no longer knows (ui-state/prune)
import { makeAutoObservable, runInAction } from 'mobx';
import YAML from 'yaml';
import entryText from '../../../backend/dmt/core/ui_state_entry.yaml?raw';
import { apiCall } from './api.js';
import { target } from './target.js';

const WRITE_DELAY = 400;
export const UI_STATE_ENTRY_LIST = YAML.parse(entryText).entryList;

// the declared entry a key is: a key with {id} is one of its listed ids
export function uiStateEntryOf(key) {
  for (const entry of UI_STATE_ENTRY_LIST) {
    if (!entry.key.includes('{id}')) {
      if (entry.key === key) return entry;
      continue;
    }
    const [head, tail] = entry.key.split('{id}');
    if (key.startsWith(head) && key.endsWith(tail) && key.length > head.length + tail.length) {
      return entry.idList.includes(key.slice(head.length, key.length - tail.length)) ? entry : null;
    }
  }
  return null;
}

class UiState {
  // the valid entries of this build target, as the backend answered them and as set since
  valueByKey = {};
  staleList = [];
  file = '';
  isLoaded = false;

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true });
    this.patch = {};
    this.timer = null;
    this.writing = Promise.resolve();
  }

  get(key) {
    if (key in this.valueByKey) return this.valueByKey[key];
    return uiStateEntryOf(key)?.default ?? null;
  }

  defaultOf(key) {
    return uiStateEntryOf(key)?.default ?? null;
  }

  // an entry of lists by name (string-list-map): the list of one name, null while nothing is kept for it
  listOf(key, name) {
    const list = this.get(key)?.[name];
    return Array.isArray(list) ? list : null;
  }

  // the list of one name set, the others as they are now
  listSet(key, name, list) {
    this.set(key, { ...(this.get(key) ?? {}), [name]: list });
  }

  // A list (string-list) that several trees fold in, changed by one of them from the list it was given
  // (before) to the one it says (after): what it added and took away is applied to the list as it is now,
  // so two trees changing it in one moment (each folding what appeared new in it) lose nothing of each other
  listChange(key, before, after) {
    const beforeSet = new Set(before ?? []);
    const afterSet = new Set(after ?? []);
    const now = this.get(key) ?? [];
    const kept = now.filter((one) => !beforeSet.has(one) || afterSet.has(one));
    const keptSet = new Set(kept);
    this.set(key, [...kept, ...[...afterSet].filter((one) => !beforeSet.has(one) && !keptSet.has(one))]);
  }

  set(key, value) {
    if (value === null || value === undefined) delete this.valueByKey[key];
    else this.valueByKey[key] = value;
    if (!uiStateEntryOf(key)) {
      console.warn(`ui state ${key} is not a valid entry (backend/dmt/core/ui_state_entry.yaml): kept for this visit only`);
      return;
    }
    this.patch[key] = value ?? null;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.flush(), WRITE_DELAY);
  }

  // read once the backend is up, before the first page is shown, so nothing moves after it
  async load() {
    try {
      const out = await apiCall('ui-state/get', { target: target.id, targetIdList: targetIdList() });
      runInAction(() => {
        // what was set while it was read stays
        this.valueByKey = { ...out.state, ...this.valueByKey };
        this.staleList = out.staleList;
        this.file = out.file;
        this.isLoaded = true;
      });
      if (Object.keys(out.state).length === 0) this.legacyAdopt();
    } catch (error) {
      console.warn(`the shape of the app could not be read, the defaults are used: ${error.message}`);
    }
  }

  async flush() {
    clearTimeout(this.timer);
    const patch = this.patch;
    this.patch = {};
    if (Object.keys(patch).length === 0) return this.writing;
    this.writing = this.writing.then(() => apiCall('ui-state/update', { target: target.id, patch })).catch((error) => console.warn(`the shape of the app could not be kept: ${error.message}`));
    return this.writing;
  }

  async prune() {
    const out = await apiCall('ui-state/prune', { targetIdList: targetIdList() });
    await this.load();
    return out.removedList;
  }

  // everything of this build target forgotten: the panes take their defaults now, the window its
  // default size when the app is started again
  async reset() {
    clearTimeout(this.timer);
    this.patch = {};
    await this.writing;
    await apiCall('ui-state/reset', { target: target.id });
    runInAction(() => { this.valueByKey = {}; });
    await this.load();
  }

  // Before the data folder kept the shape, the browser of the app did (its localStorage). Taken over
  // once, when the data folder has nothing for this target, then removed there
  legacyAdopt() {
    const read = (key) => { try { return window.localStorage.getItem(key); } catch { return null; } };
    const json = (text) => { try { return JSON.parse(text); } catch { return null; } };
    const adopted = {};
    const layout = json(read('dmt.layout')) ?? {};
    const pairList = [
      ['side.isShown', read('dmt.side') === null ? null : read('dmt.side') !== '0'],
      ['side.width', layout.side], ['s2f.textRatio', layout['s2f.text']], ['s2f.problemHeight', layout['s2f.problem']],
      ['side.foldedList', json(read('dmt.side.collapsed'))], ['overview.view', read('dmt.overview.view')], ['s2f.translateMode', read('dmt.s2f.translate-mode')],
    ];
    const legacyKeyList = ['dmt.side', 'dmt.layout', 'dmt.side.collapsed', 'dmt.overview.view', 'dmt.s2f.translate-mode'];
    try {
      for (let index = 0; index < window.localStorage.length; index += 1) {
        const key = window.localStorage.key(index);
        if (key?.startsWith('dmt.table-width.')) {
          pairList.push([`table.width.${key.slice('dmt.table-width.'.length)}`, json(read(key))]);
          legacyKeyList.push(key);
        }
      }
    } catch {
      // nothing to take over
    }
    for (const [key, value] of pairList) if (value !== null && value !== undefined && uiStateEntryOf(key)) adopted[key] = value;
    if (Object.keys(adopted).length === 0) return;
    for (const [key, value] of Object.entries(adopted)) this.set(key, value);
    this.flush().then(() => { for (const key of legacyKeyList) { try { window.localStorage.removeItem(key); } catch { /* left there */ } } });
  }
}

const targetIdList = () => (window.dmtTargetList ?? [target]).map((one) => one.id);

export const uiState = new UiState();

// in the app: the size of the window, as the main process reports it; and when it closes, what is
// not written yet written first, with its last size
window.dmtApp?.onWindowBounds?.((bounds) => uiState.set('window', bounds));
window.dmtApp?.onFlush?.(async (last) => {
  if (last?.window) uiState.set('window', last.window);
  await uiState.flush();
});
