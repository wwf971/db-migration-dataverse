// The state of the tool SQL to FetchXML (doc/s2f_impl_ui.md): the text being
// written, what it translates to, the queries opened. The backend translates and keeps
// (sql2fetchxml/*): a text typed is sent to it a moment after the last key, or when the reader asks
// (translateMode), and a query kept is read again after every write, never patched here.
//
// A text is named by what it is the text of: SCRATCH, the playground of SQL to FetchXML (a text
// written with nothing kept: it stays in this browser), SCRATCH_CSHARP, the playground of T-SQL to
// C#, or the id of a query. Saved, a playground becomes a query and starts again from its example.
//
// What a text is written as is its target (doc/s2f_impl_tsql2csharp.md): fetchxml, one FetchXML
// query (sql2fetchxml/translate); csharp, a C# program running the queries it needs
// (sql2fetchxml/tsql2csharp/convert). Either way what the backend answered is the translation of
// the text: { isDone, problemList } and what its target adds.
import { makeAutoObservable, runInAction } from 'mobx';
import { t } from './i18n.js';
import { store } from './store.js';
import { contextTextOf, problemCountText, problemTextOf } from './sql2fetchxml-context.js';
import { uiState } from './ui-state.js';
import { TOOL } from './tool.js';

export const SCRATCH = 'scratch';
export const SCRATCH_CSHARP = 'scratch-csharp';
// each conversion is a node of the side panel holding its playground first; the overview of the
// playgrounds holds none and points at each (query_store.py FEATURE_LIST)
export const FEATURE_PATH = { fetchxml: '/sql2fetchxml/fetchxml', csharp: '/sql2fetchxml/csharp' };
export const PLAYGROUND_PATH = { fetchxml: `${FEATURE_PATH.fetchxml}/playground`, csharp: `${FEATURE_PATH.csharp}/playground` };
export const PLAYGROUND_OVERVIEW_PATH = '/sql2fetchxml/playground';
export const TARGET_LIST = ['fetchxml', 'csharp'];
// what is decided of a conversion to C#, as the backend takes it (tsql2csharp.py OPTION_DEFAULT)
// what a program can show of itself, in the order they stand
export const PANE_LIST = ['plan', 'file'];
export const CSHARP_OPTION_DEFAULT = { sdk: 'dataverse-client', isKeyedRead: true, isLinkMany: false, linkEntityMax: 10, nameColumn: {} };
const optionOf = (option) => ({ ...CSHARP_OPTION_DEFAULT, ...(option ?? {}) });
// only what differs from the defaults is said: the rest follows the backend
const optionSaid = (option) => Object.fromEntries(Object.entries(option).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify(CSHARP_OPTION_DEFAULT[key])));
const TRANSLATE_DELAY = 250;
// a conversion that failed while typing is kept in the messages once the text rests this long: what
// is typed on the way to a statement fails at every key, and none of that is worth keeping
const FAIL_REST = 4000;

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
  // the text being written: { sql, sqlSaved, database, target, name, option }. sqlSaved: the text of
  // the head of a query (what Save compares with); database: the database whose names are looked up;
  // target: what it is written as; name, option: of a C# program, what it is called and what is decided of it
  draftById = {};
  // what a text translates to: { sql, said, result, error }: result is the answer of the backend for
  // that sql and for what else was said with it (said: the database, the target, the name, the
  // options); the one before stays until the next arrives
  translationById = {};
  // of a C# program shown: the step chosen in its plan, the file shown, the folders folded
  // (by the path of each), and where the file shown is asked to go: { offset, length, nonce }
  stepById = {};
  fileById = {};
  folderFoldedById = {};
  fileCursorById = {};
  // the step whose card stands beside it in the plan
  stepCardById = {};
  // the text whose files are shown in a window of their own, '' when none
  popoutKey = '';
  // the examples, of both targets: [{ id, target, name, description, sql }]
  exampleList = [];
  // the queries opened, as sql2fetchxml/query/get answered them; why one could not be read
  queryById = {};
  errorById = {};
  // the note of the next version of a query, typed beside Save
  noteById = {};
  // where the editor of a text is asked to go: { offset, length, nonce }
  cursorById = {};

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true });
    // the window a program is shown in (a Window: not observable)
    this.popoutWindow = null;
    this.timerById = {};
    this.sequenceById = {};
    this.failTimerById = {};
    // the text and what was said with it of the failure kept last, by draft: the same one is kept once
    this.failSaidById = {};
  }

  translateModeSet(mode) {
    if (!TRANSLATE_MODE_LIST.includes(mode)) return;
    uiState.set('s2f.translateMode', mode);
    // back to translating as typed: what was typed meanwhile is translated now
    if (mode === 'auto') for (const key of Object.keys(this.draftById)) if (this.isStale(key)) this.translate(key);
  }

  // the translation shown is of another text than the one written (typed since, or another database, target or option chosen)
  isStale(key) {
    const draft = this.draftById[key];
    const translation = this.translationById[key];
    return Boolean(draft) && (!translation || translation.sql !== draft.sql || translation.said !== saidOf(draft));
  }

  targetOf(key) {
    return this.draftById[key]?.target ?? (key === SCRATCH_CSHARP ? 'csharp' : 'fetchxml');
  }

  // whether the text has a translation with nothing wrong: a FetchXML query, or a C# program
  isDone(key) {
    const result = this.translationById[key]?.result;
    return Boolean(result) && (this.targetOf(key) === 'csharp' ? result.isConverted : result.isOk);
  }

  isDirty(key) {
    const draft = this.draftById[key];
    return Boolean(draft) && key !== SCRATCH && key !== SCRATCH_CSHARP && draft.sql !== draft.sqlSaved;
  }

  // ---------- the text written with nothing kept
  scratchOpen() {
    if (this.draftById[SCRATCH]) return;
    const database = kept('dmt.s2f.scratch.database');
    const sql = kept('dmt.s2f.scratch', null);
    this.draftById[SCRATCH] = { sql: sql ?? '', sqlSaved: '', database: store.databaseList.some((one) => one.id === database) ? database : '', target: 'fetchxml', name: '', option: optionOf() };
    // the first time, the first example of FetchXML
    if (sql === null) this.exampleListLoad().then(() => this.exampleApply(SCRATCH, this.exampleListOf('fetchxml')[0]?.id));
    else this.translate(SCRATCH);
  }

  // the T-SQL written with nothing kept, for a C# program: the first time, the example of the backend
  async csharpScratchOpen() {
    if (this.draftById[SCRATCH_CSHARP]) return;
    let option = {};
    try { option = JSON.parse(kept('dmt.s2f.scratch-csharp.option', '{}')); } catch { /* the defaults */ }
    const sql = kept('dmt.s2f.scratch-csharp', null);
    this.draftById[SCRATCH_CSHARP] = { sql: sql ?? '', sqlSaved: '', database: '', target: 'csharp', name: kept('dmt.s2f.scratch-csharp.name'), option: optionOf(option) };
    if (sql === null) await this.exampleListLoad().then(() => this.exampleApply(SCRATCH_CSHARP, this.exampleListOf('csharp')[0]?.id));
    else this.translate(SCRATCH_CSHARP);
  }

  // ---------- the examples (sql2fetchxml/example/list): what a new query starts with, and what any text can be filled with
  exampleListLoad() {
    this.examplePromise ??= store.call('sql2fetchxml/example/list')
      .then((out) => runInAction(() => { this.exampleList = out.exampleList; }))
      .catch((error) => { this.examplePromise = null; store.noticeSet('error', error.message); });
    return this.examplePromise;
  }

  exampleListOf(target) {
    return this.exampleList.filter((one) => one.target === target);
  }

  // a text filled with an example. Of a query it is a change like any other, saved or reverted; the
  // program of the T-SQL written with nothing kept is called by the example
  exampleApply(key, id) {
    const draft = this.draftById[key];
    const example = this.exampleList.find((one) => one.id === id);
    if (!draft || !example) return;
    this.draftById[key] = { ...draft, sql: example.sql, ...(key === SCRATCH_CSHARP ? { name: example.name } : {}) };
    if (key === SCRATCH) keep('dmt.s2f.scratch', example.sql);
    if (key === SCRATCH_CSHARP) { keep('dmt.s2f.scratch-csharp', example.sql); keep('dmt.s2f.scratch-csharp.name', example.name); }
    clearTimeout(this.timerById[key]);
    this.translateIfAuto(key);
    // what was there before is gone: said, so a query can be reverted
    if (key !== SCRATCH && key !== SCRATCH_CSHARP) store.noticeSet('success', t('Filled with the example "{name}": Revert gives the saved text back.', { name: t(example.name) }));
  }

  // a text written for one FetchXML query that turned out to be a batch: written again as a C# program
  csharpScratchTake(sql) {
    this.draftById[SCRATCH_CSHARP] = { sql, sqlSaved: '', database: '', target: 'csharp', name: '', option: optionOf() };
    keep('dmt.s2f.scratch-csharp', sql);
    keep('dmt.s2f.scratch-csharp.name', '');
    this.translate(SCRATCH_CSHARP);
    store.go(PLAYGROUND_PATH.csharp);
  }

  // ---------- typing
  sqlSet(key, sql) {
    const draft = this.draftById[key];
    if (!draft || draft.sql === sql) return;
    this.draftById[key] = { ...draft, sql };
    if (key === SCRATCH) keep('dmt.s2f.scratch', sql);
    if (key === SCRATCH_CSHARP) keep('dmt.s2f.scratch-csharp', sql);
    clearTimeout(this.timerById[key]);
    clearTimeout(this.failTimerById[key]);
    if (this.translateMode === 'auto') this.timerById[key] = setTimeout(() => this.translate(key), TRANSLATE_DELAY);
  }

  async translate(key) {
    const draft = this.draftById[key];
    if (!draft) return;
    const { sql } = draft;
    const said = saidOf(draft);
    const sequence = (this.sequenceById[key] ?? 0) + 1;
    this.sequenceById[key] = sequence;
    let next;
    try {
      next = { sql, said, result: await store.call(...callOf(draft)), error: '', time: Date.now() };
    } catch (error) {
      next = { sql, said, result: this.translationById[key]?.result ?? null, error: error.message };
    }
    // an answer to a text that was typed over since is dropped
    if (this.sequenceById[key] !== sequence) return;
    runInAction(() => { this.translationById[key] = next; this.csharpShownCheck(key); });
    // a conversion that failed is kept in the messages: at once when the reader asked for it (Manual),
    // else once the text has rested
    clearTimeout(this.failTimerById[key]);
    if (this.isFailed(key)) {
      if (this.translateMode === 'manual') this.failNote(key);
      else this.failTimerById[key] = setTimeout(() => this.failNote(key), FAIL_REST);
    }
  }

  // ---------- the context of a conversion (doc/s2f_impl_ui.md#the-context-of-a-conversion)
  // where a text is: its page, and what it is called
  whereOf(key) {
    if (key === SCRATCH || key === SCRATCH_CSHARP) return { path: PLAYGROUND_PATH[key === SCRATCH ? 'fetchxml' : 'csharp'], name: 'the playground' };
    return { path: `/sql2fetchxml/query/${key}`, name: `the query ${this.queryById[key]?.name ?? key}` };
  }

  contextOf(key) {
    const draft = this.draftById[key];
    return draft ? contextTextOf({ draft, translation: this.translationById[key], where: this.whereOf(key) }) : '';
  }

  // the conversion of the text as it stands said no: the backend failed, or it answered errors
  isFailed(key) {
    const draft = this.draftById[key];
    const translation = this.translationById[key];
    if (!draft?.sql.trim() || !translation || translation.sql !== draft.sql) return false;
    if (translation.error) return true;
    return Boolean(translation.result) && !(draft.target === 'csharp' ? translation.result.isConverted : translation.result.isOk);
  }

  // a failed conversion left in the messages of the tool, with its context, so it can be looked at
  // again and sent to whoever maintains the tool. The same text failing the same way is kept once
  failNote(key) {
    if (!this.isFailed(key)) return;
    const draft = this.draftById[key];
    const translation = this.translationById[key];
    const said = JSON.stringify([draft.sql, translation.said, translation.error]);
    if (this.failSaidById[key] === said) return;
    this.failSaidById[key] = said;
    const errorList = (translation.result?.problemList ?? []).filter((one) => one.level === 'error');
    const first = translation.error || (errorList[0] ? problemTextOf(errorList[0]) : '');
    const where = this.whereOf(key);
    store.messageNote({
      kind: 'sql2fetchxml.convert', status: 'error', target: where.path, title: draft.target === 'csharp' ? 'The conversion to a C# program failed' : 'The translation to FetchXML failed',
      content: [
        { type: 'text', tone: 'error', text: first + (errorList.length > 1 ? ` (+${errorList.length - 1})` : '') },
        { type: 'fields', itemList: [{ label: 'Text', value: where.name }, { label: 'Lines', value: String(draft.sql.split('\n').length) },
          { label: 'Says', value: translation.error ? 'the backend failed' : problemCountText(translation.result.problemList) }] },
        { type: 'code', text: this.contextOf(key) },
      ],
    }).catch(() => { delete this.failSaidById[key]; });
  }

  // ---------- a C# program shown: its plan, its files
  // what is chosen stays chosen while the program still has it; else the first step, the file of the steps
  csharpShownCheck(key) {
    const result = this.translationById[key]?.result;
    if (!result?.isConverted) return;
    if (!result.plan.stepList.some((one) => one.id === this.stepById[key])) this.stepById[key] = result.plan.stepList[0]?.id ?? '';
    if (!result.fileList.some((one) => one.path === this.fileById[key])) this.fileById[key] = 'Batch.cs';
  }

  stepSelect(key, id) {
    this.stepById[key] = id;
  }

  // A step chosen in the plan: marked, its card shown beside it, and, unless the reader turned it
  // off (uiState s2f.csharp.isFollow), its code gone to: its place in the T-SQL and its method in
  // the files, each selected whole, wherever the reader is typing
  stepChoose(key, id) {
    this.stepById[key] = id;
    this.stepCardById[key] = id;
    if (uiState.get('s2f.csharp.isFollow')) this.stepFollow(key, id);
  }

  stepCardClose(key) {
    this.stepCardById[key] = '';
  }

  stepFollow(key, id) {
    const step = this.translationById[key]?.result?.plan?.stepList.find((one) => one.id === id);
    if (!step) return;
    this.cursorById[key] = { offset: step.offset, length: step.length, nonce: Date.now(), isTop: true, isFocus: false };
    if (step.fileLine > 0) this.fileShow(key, step.file, step.fileLine, step.fileLineEnd, false);
  }

  // A file of the program shown. line, lineEnd: the lines selected in it (the first line is 1).
  // The files are shown beside the plan when they were not: what is gone to is seen
  fileShow(key, path, line = 0, lineEnd = 0, isFocus = true) {
    const file = this.translationById[key]?.result?.fileList.find((one) => one.path === path);
    if (!file) return;
    this.fileById[key] = path;
    // the folders holding it are opened
    const folded = new Set(this.folderFoldedById[key] ?? []);
    path.split('/').slice(0, -1).forEach((part, index, list) => folded.delete(list.slice(0, index + 1).join('/')));
    this.folderFoldedById[key] = [...folded];
    if (line > 0) {
      const lineList = file.text.split('\n');
      const offset = lineList.slice(0, line - 1).reduce((sum, one) => sum + one.length + 1, 0);
      const end = lineEnd >= line ? lineList.slice(0, lineEnd).reduce((sum, one) => sum + one.length + 1, 0) - 1 : offset;
      this.fileCursorById[key] = { offset, length: end - offset, nonce: Date.now(), isTop: true, isFocus };
    }
    this.paneShow('file');
  }

  // ---------- what is shown of a program: its plan, its files, or both, side by side or one over the other
  paneToggle(pane) {
    const list = uiState.get('s2f.csharp.paneList') ?? ['plan'];
    const next = list.includes(pane) ? list.filter((one) => one !== pane) : [...list, pane];
    // one of them at least
    if (next.length > 0) uiState.set('s2f.csharp.paneList', PANE_LIST.filter((one) => next.includes(one)));
  }

  paneShow(pane) {
    const list = uiState.get('s2f.csharp.paneList') ?? ['plan'];
    if (!list.includes(pane)) this.paneToggle(pane);
  }

  // ---------- the files of a program shown in a window of their own (view/Tsql2CsharpWindow.jsx), of
  // one text at a time. The main window shows the text and the steps meanwhile; the window closed,
  // the files are back where they stood
  popoutOpen(key) {
    if (this.popoutKey && this.popoutKey !== key) this.popoutWindow?.close();
    // the steps stay in the main window, and are shown there
    this.paneShow('plan');
    this.popoutKey = key;
  }

  popoutClose() {
    this.popoutKey = '';
  }

  // whether the files of a text's program are in a window of their own
  isFileElsewhere(key) {
    return this.popoutKey === key;
  }

  folderFoldedSet(key, list) {
    this.folderFoldedById[key] = [...list];
  }

  // what is decided of the program: of the T-SQL written with nothing kept it stays in this browser,
  // of a query it is said of the query. name: what the program is called (a query is called by its own name)
  async csharpOptionSet(key, option, name) {
    const draft = this.draftById[key];
    if (!draft) return;
    this.draftById[key] = { ...draft, option: optionOf(option), ...(name === undefined ? {} : { name }) };
    if (key === SCRATCH_CSHARP) {
      keep('dmt.s2f.scratch-csharp.option', JSON.stringify(optionSaid(optionOf(option))));
      if (name !== undefined) keep('dmt.s2f.scratch-csharp.name', name);
    } else if (key !== SCRATCH) {
      await store.run(`sql-query:${key}`, async () => {
        const query = await store.call('sql2fetchxml/query/update', { id: key, csharpOption: optionSaid(optionOf(option)) });
        runInAction(() => { this.queryById[key] = query; });
      });
    }
    this.translateIfAuto(key);
  }

  // what a query is written as, said of the query
  async targetSet(key, target) {
    const draft = this.draftById[key];
    if (!draft || !TARGET_LIST.includes(target) || draft.target === target || key === SCRATCH || key === SCRATCH_CSHARP) return;
    this.draftById[key] = { ...draft, target };
    await store.run(`sql-query:${key}`, async () => {
      const query = await store.call('sql2fetchxml/query/update', { id: key, target });
      runInAction(() => { this.queryById[key] = query; });
      await store.refresh();
    });
    // another target is another translation: it is asked for at once, whatever the mode
    this.translate(key);
  }

  // the program written as a folder: in a folder a person picks (the app), or as a zip handed to the browser
  programSave(key) {
    const draft = this.draftById[key];
    if (!draft) return undefined;
    const [, param] = callOf(draft);
    return store.run(`csharp-save:${key}`, async () => {
      if (window.dmtApp?.folderPick) {
        const dir = (await window.dmtApp.folderPick()).data?.path;
        if (!dir) return;
        const done = await store.call('sql2fetchxml/tsql2csharp/export', { ...param, dir });
        store.noticeSet('success', t('{count} files written to {dir}', { count: done.fileCount, dir: done.dir }));
        return;
      }
      const file = await store.call('sql2fetchxml/tsql2csharp/zip', param);
      const url = URL.createObjectURL(new Blob([Uint8Array.from(atob(file.base64), (char) => char.charCodeAt(0))], { type: file.mimeType }));
      const link = document.createElement('a');
      link.href = url;
      link.download = file.fileName;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    });
  }

  // the database whose names are looked up: of the text written with nothing kept it stays in this
  // browser, of a query it is said of the query
  async databaseSet(key, database) {
    const draft = this.draftById[key];
    if (!draft) return;
    this.draftById[key] = { ...draft, database };
    if (key === SCRATCH) keep('dmt.s2f.scratch.database', database);
    else if (key !== SCRATCH_CSHARP) {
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

  // a new translation came: the time it came, said where the reader asked for it (Manual), so a
  // translation as fast as a key press is still seen to have happened
  isFlashed(key) {
    return this.translateMode === 'manual' && Boolean(this.translationById[key]?.time);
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
        this.draftById[id] = { sql: draft && draft.sql !== draft.sqlSaved ? draft.sql : query.sql, sqlSaved: query.sql, ...draftOfQuery(query) };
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
    return (await store.call('sql2fetchxml/group/create', { name: group.name, target: group.target ?? 'fetchxml' })).id;
  }

  // ---------- a query made at once: no form first. It is given the next free name and, unless it
  // keeps a text written here, the first example of its target; its page is shown, where it is
  // changed and renamed (doc/s2f_impl_ui.md#the-pages)
  queryNew(target = 'fetchxml', group = null) {
    return store.run('sql-query-create', async () => {
      const query = await store.call('sql2fetchxml/query/create', { target, ...(group ? { group } : {}) });
      await store.refresh();
      store.go(query.path);
    });
  }

  // A playground saved as a query (doc/s2f_impl_ui.md#the-playgrounds): the query is made of what it
  // holds (its text, what it is written as and with what), and shown: the same text, now a query
  // marked in the side panel. The playground starts again from its first example meanwhile, out of sight
  queryKeep(key) {
    const draft = this.draftById[key];
    if (!draft?.sql.trim()) return undefined;
    const isCsharp = draft.target === 'csharp';
    return store.run('sql-query-create', async () => {
      const query = await store.call('sql2fetchxml/query/create', {
        sql: draft.sql, target: draft.target, ...(isCsharp ? { csharpOption: optionSaid(draft.option), name: draft.name ?? '' } : {}), ...(draft.database ? { database: draft.database } : {}),
      });
      // what was found of the program goes with it: the step chosen, the file shown
      for (const byId of [this.stepById, this.fileById, this.folderFoldedById]) if (byId[key] !== undefined) byId[query.id] = byId[key];
      await store.refresh();
      store.go(query.path);
      this.playgroundReset(key);
    }, 'Saved as a query.');
  }

  // a playground as it starts: its first example, the options of a conversion as they are by default
  async playgroundReset(key) {
    await this.exampleListLoad();
    runInAction(() => {
      if (key === SCRATCH_CSHARP) {
        this.draftById[key] = { ...this.draftById[key], option: optionOf() };
        keep('dmt.s2f.scratch-csharp.option', '{}');
      }
      for (const byId of [this.stepById, this.stepCardById, this.fileById, this.fileCursorById, this.cursorById]) delete byId[key];
    });
    this.exampleApply(key, this.exampleListOf(this.targetOf(key))[0]?.id);
    // a playground is never left with the translation of another text, whatever the mode
    if (this.translateMode !== 'auto') this.translate(key);
  }

  // a group of the queries written as target, made at once; isShown: its page is shown (from the
  // side panel it is not: the reader stays where they are, and names it in its place)
  groupNew(target = 'fetchxml', isShown = true) {
    return store.run('sql-group-create', async () => {
      const group = await store.call('sql2fetchxml/group/create', { target });
      await store.refresh();
      if (isShown) store.go(group.path);
    });
  }

  // ---------- the tree of a conversion (doc/s2f_impl_ui.md#the-tree-of-a-conversion): a query or a
  // group (key: query:{id}, group:{id}) put where it was dropped: in a group or among the groups
  // (parentId), right before or right after another, the last there with neither
  treeMove(key, { parentId = null, beforeId, afterId }) {
    return store.run('sql-tree-move', async () => {
      await store.call('sql2fetchxml/tree/move', { key, ...(parentId ? { parent: parentId } : {}), ...(beforeId ? { before: beforeId } : afterId ? { after: afterId } : {}) });
      await store.refresh();
    });
  }

  // a query or a group renamed in its place, by its path as every resource is
  treeRename(path, name) {
    return store.run('rename', async () => {
      await store.call('resource/rename', { path, name });
      await store.refresh();
    });
  }

  // what is said of a query changed: name, description, metadata, and with group (as groupResolve takes it) its group
  queryUpdate(id, patch, group) {
    return store.run('sql-query-edit', async () => {
      const groupPatch = group === undefined ? {} : { group: await this.groupResolve(group) };
      const query = await store.call('sql2fetchxml/query/update', { id, ...patch, ...groupPatch });
      runInAction(() => {
        this.queryById[id] = query;
        // a program is called by the name of its query
        if (this.draftById[id]) this.draftById[id] = { ...this.draftById[id], ...draftOfQuery(query) };
      });
      this.translateIfAuto(id);
      await store.refresh();
      store.dialogClose();
    }, 'Changed.');
  }

  queryRemove(id) {
    const target = store.sqlQueryList.find((one) => one.id === id)?.target;
    return store.run('sql-query-remove', async () => {
      await store.call('sql2fetchxml/query/remove', { id });
      runInAction(() => { delete this.draftById[id]; delete this.queryById[id]; delete this.translationById[id]; });
      await store.refresh();
      store.dialogClose();
      // where it stood: the conversion it was written as (when it was the one shown)
      if (store.path === `${TOOL['sql2fetchxml'].root}/query/${id}`) store.go(FEATURE_PATH[target] ?? FEATURE_PATH.fetchxml);
    }, 'Removed.');
  }

  // the head of a query moved to a version, or a version removed: the text of the query follows its head
  versionAct(id, api, version) {
    return store.run(api === 'sql2fetchxml/query/head/set' ? 'sql-version-head' : 'sql-version-remove', async () => {
      const query = await store.call(api, { id, version });
      runInAction(() => {
        this.queryById[id] = query;
        this.draftById[id] = { sql: query.sql, sqlSaved: query.sql, ...draftOfQuery(query) };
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

// what a draft has of its query, beside its text
const draftOfQuery = (query) => ({ database: query.database ?? '', target: query.target ?? 'fetchxml', name: query.name, option: optionOf(query.csharpOption) });

// what is said to the backend with the text of a draft, as one text: a translation made of another one is out of date
const saidOf = (draft) => JSON.stringify([draft.database, draft.target, draft.target === 'csharp' ? [draft.name, optionSaid(draft.option)] : null]);

// the api translating a draft, and what it is given
function callOf(draft) {
  const database = draft.database ? { database: draft.database } : {};
  if (draft.target === 'csharp') return ['sql2fetchxml/tsql2csharp/convert', { sql: draft.sql, name: draft.name ?? '', option: optionSaid(draft.option), ...database }];
  return ['sql2fetchxml/translate', { sql: draft.sql, ...database }];
}

export const sqlStore = new Sql2FetchXmlStore();
