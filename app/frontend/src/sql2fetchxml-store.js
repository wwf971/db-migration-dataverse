// The state of the tool SQL to FetchXML (doc/s2f_impl_ui.md): the text being
// written, what it translates to, the queries opened. The backend translates and keeps
// (sql2fetchxml/*): a text typed is sent to it a moment after the last key, or when the reader asks
// (translateMode), and a query kept is read again after every write, never patched here.
//
// A text is named by what it is the text of: SCRATCH, the text written with nothing kept (it stays
// in this browser), or the id of a query.
import { makeAutoObservable, runInAction } from 'mobx';
import { store } from './store.js';
import { uiState } from './ui-state.js';
import { TOOL } from './tool.js';

export const SCRATCH = 'scratch';
const TRANSLATE_DELAY = 250;
const SQL_EXAMPLE = `SELECT TOP 50 a.name, a.revenue, c.fullname
FROM account AS a
LEFT JOIN contact AS c ON c.contactid = a.primarycontactid
WHERE a.statecode = 0
  AND a.createdon = lastxdays(30)
ORDER BY a.revenue DESC`;

function kept(key, fallback = '') {
  try {
    return window.localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function keep(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // for this visit only
  }
}

// when a text is translated: after every edit (auto), or when the reader asks (manual: the button,
// Ctrl/⌘+Enter). Remembered with the shape of the app (uiState s2f.translateMode)
export const TRANSLATE_MODE_LIST = ['auto', 'manual'];

class Sql2FetchXmlStore {
  get translateMode() {
    return uiState.get('s2f.translateMode');
  }
  // the text being written: { sql, sqlSaved, database }. sqlSaved: the text of the head of a query
  // (what Save compares with); database: the database whose names are looked up
  draftById = {};
  // what a text translates to: { sql, database, result, error }: result is the answer of
  // sql2fetchxml/translate for that sql and database; the one before stays until the next arrives
  translationById = {};
  // the queries opened, as sql2fetchxml/query/get answered them; why one could not be read
  queryById = {};
  errorById = {};
  // the note of the next version of a query, typed beside Save
  noteById = {};
  // where the editor of a text is asked to go: { offset, length, nonce }
  cursorById = {};

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true });
    this.timerById = {};
    this.sequenceById = {};
  }

  translateModeSet(mode) {
    if (!TRANSLATE_MODE_LIST.includes(mode)) return;
    uiState.set('s2f.translateMode', mode);
    // back to translating as typed: what was typed meanwhile is translated now
    if (mode === 'auto') for (const key of Object.keys(this.draftById)) if (this.isStale(key)) this.translate(key);
  }

  // the translation shown is of another text than the one written (typed since, or another database chosen)
  isStale(key) {
    const draft = this.draftById[key];
    const translation = this.translationById[key];
    return Boolean(draft) && (!translation || translation.sql !== draft.sql || translation.database !== draft.database);
  }

  isDirty(key) {
    const draft = this.draftById[key];
    return Boolean(draft) && key !== SCRATCH && draft.sql !== draft.sqlSaved;
  }

  // ---------- the text written with nothing kept
  scratchOpen() {
    if (this.draftById[SCRATCH]) return;
    const database = kept('dmt.s2f.scratch.database');
    this.draftById[SCRATCH] = { sql: kept('dmt.s2f.scratch', SQL_EXAMPLE), sqlSaved: '', database: store.databaseList.some((one) => one.id === database) ? database : '' };
    this.translate(SCRATCH);
  }

  // ---------- typing
  sqlSet(key, sql) {
    const draft = this.draftById[key];
    if (!draft || draft.sql === sql) return;
    this.draftById[key] = { ...draft, sql };
    if (key === SCRATCH) keep('dmt.s2f.scratch', sql);
    clearTimeout(this.timerById[key]);
    if (this.translateMode === 'auto') this.timerById[key] = setTimeout(() => this.translate(key), TRANSLATE_DELAY);
  }

  async translate(key) {
    const draft = this.draftById[key];
    if (!draft) return;
    const { sql, database } = draft;
    const sequence = (this.sequenceById[key] ?? 0) + 1;
    this.sequenceById[key] = sequence;
    let next;
    try {
      next = { sql, database, result: await store.call('sql2fetchxml/translate', { sql, ...(database ? { database } : {}) }), error: '' };
    } catch (error) {
      next = { sql, database, result: this.translationById[key]?.result ?? null, error: error.message };
    }
    // an answer to a text that was typed over since is dropped
    if (this.sequenceById[key] === sequence) runInAction(() => { this.translationById[key] = next; });
  }

  // the database whose names are looked up: of the text written with nothing kept it stays in this
  // browser, of a query it is said of the query
  async databaseSet(key, database) {
    const draft = this.draftById[key];
    if (!draft) return;
    this.draftById[key] = { ...draft, database };
    if (key === SCRATCH) keep('dmt.s2f.scratch.database', database);
    else {
      await store.run(`sql-query:${key}`, async () => {
        const query = await store.call('sql2fetchxml/query/update', { id: key, database: database || null });
        runInAction(() => { this.queryById[key] = query; });
        await store.refresh();
      });
    }
    this.translateIfAuto(key);
  }

  // what changed the text or what it is read with, other than typing: translated at once when texts
  // are translated as typed; else the translation shown is out of date until the reader asks
  translateIfAuto(key) {
    if (this.translateMode === 'auto') this.translate(key);
  }

  cursorGo(key, problem) {
    this.cursorById[key] = { offset: problem.offset, length: problem.length, nonce: Date.now() };
  }

  // ---------- a query kept
  async queryOpen(id) {
    try {
      const query = await store.call('sql2fetchxml/query/get', { id });
      runInAction(() => {
        this.queryById[id] = query;
        this.errorById[id] = '';
        const draft = this.draftById[id];
        // a text being changed here stays as it is typed; else it is the text of the query
        this.draftById[id] = { sql: draft && draft.sql !== draft.sqlSaved ? draft.sql : query.sql, sqlSaved: query.sql, database: query.database ?? '' };
      });
      // a query opened is shown with its FetchXML; read again later, it follows the mode
      if (!this.translationById[id]) this.translate(id);
      else if (this.isStale(id)) this.translateIfAuto(id);
    } catch (error) {
      runInAction(() => { this.errorById[id] = error.message; });
    }
  }

  noteSet(id, note) {
    this.noteById[id] = note;
  }

  // the text typed becomes a version of the query, its head
  querySave(id) {
    if (!this.isDirty(id)) return undefined;
    return store.run(`sql-query-save:${id}`, async () => {
      await store.call('sql2fetchxml/query/update', { id, sql: this.draftById[id].sql, note: (this.noteById[id] ?? '').trim() });
      runInAction(() => { this.noteById[id] = ''; this.draftById[id] = { ...this.draftById[id], sqlSaved: this.draftById[id].sql }; });
      await Promise.all([this.queryOpen(id), store.refresh()]);
    }, 'Saved as a new version.');
  }

  queryRevert(id) {
    const draft = this.draftById[id];
    if (!draft) return;
    this.draftById[id] = { ...draft, sql: draft.sqlSaved };
    this.translateIfAuto(id);
  }

  // the group a form chose: an id, none (null), or { name } of a new group, which is made now
  async groupResolve(group) {
    if (!group || typeof group === 'string') return group ?? null;
    return (await store.call('sql2fetchxml/group/create', { name: group.name })).id;
  }

  // a query made of a text (of the one written with nothing kept, or empty), then shown. group: as groupResolve takes it
  queryCreate(form, group = null) {
    return store.run('sql-query-create', async () => {
      const groupId = await this.groupResolve(group);
      const query = await store.call('sql2fetchxml/query/create', { ...form, ...(groupId ? { group: groupId } : {}) });
      await store.refresh();
      store.dialogClose();
      store.go(query.path);
    }, 'Kept as a query.');
  }

  // what is said of a query changed: name, description, metadata, and with group (as groupResolve takes it) its group
  queryUpdate(id, patch, group) {
    return store.run('sql-query-edit', async () => {
      const groupPatch = group === undefined ? {} : { group: await this.groupResolve(group) };
      const query = await store.call('sql2fetchxml/query/update', { id, ...patch, ...groupPatch });
      runInAction(() => { this.queryById[id] = query; });
      await store.refresh();
      store.dialogClose();
    }, 'Changed.');
  }

  queryRemove(id) {
    return store.run('sql-query-remove', async () => {
      await store.call('sql2fetchxml/query/remove', { id });
      runInAction(() => { delete this.draftById[id]; delete this.queryById[id]; delete this.translationById[id]; });
      await store.refresh();
      store.dialogClose();
      store.go(`${TOOL['sql2fetchxml'].root}/query`);
    }, 'Removed.');
  }

  // the head of a query moved to a version, or a version removed: the text of the query follows its head
  versionAct(id, api, version) {
    return store.run(api === 'sql2fetchxml/query/head/set' ? 'sql-version-head' : 'sql-version-remove', async () => {
      const query = await store.call(api, { id, version });
      runInAction(() => {
        this.queryById[id] = query;
        this.draftById[id] = { sql: query.sql, sqlSaved: query.sql, database: query.database ?? '' };
      });
      this.translateIfAuto(id);
      await store.refresh();
      return query;
    });
  }

  // ---------- groups
  groupAct(busyKey, api, param, { success, go } = {}) {
    return store.run(busyKey, async () => {
      const out = await store.call(api, param);
      await store.refresh();
      store.dialogClose();
      const target = typeof go === 'function' ? go(out) : go;
      if (target) store.go(target);
    }, success);
  }
}

export const sqlStore = new Sql2FetchXmlStore();
