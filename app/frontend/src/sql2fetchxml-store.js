// The state of the tool SQL to FetchXML (doc/s2f_impl_ui.md): the text being
// written, what it translates to, the queries opened, the T-SQL texts opened. The backend translates
// and keeps (sql2fetchxml/*): a text typed is sent to it a moment after the last key, or when the
// reader asks (translateMode), and a query or a text kept is read again after every write, never
// patched here.
//
// A text is named by what it is the text of: a playground (SCRATCH of SQL to FetchXML, SCRATCH_CSHARP
// of T-SQL to C#, SCRATCH_JAVASCRIPT of T-SQL to JavaScript: a text written with nothing kept, it
// stays in this browser), or the id of a query. Saved, a playground becomes a query and starts again
// from its example.
//
// What a text is written as is its target: fetchxml, one FetchXML query (sql2fetchxml/translate);
// csharp or javascript, a program running the queries it needs (sql2fetchxml/tsql2csharp/convert,
// sql2fetchxml/tsql2javascript/convert: the same plan, another language). Either way what the backend
// answered is the translation of the text: { isDone, problemList } and what its target adds.
//
// A text may be taken from a version of a T-SQL text kept on its own (its source, doc/s2f_impl_tsql.md):
// it is then frozen, the text of that version, until it is let go. A T-SQL text has a page of its own,
// where its text is changed and saved: in place while no query is bound to its head, else as a new version.
import { makeAutoObservable, runInAction } from 'mobx';
import { t } from './i18n.js';
import { store } from './store.js';
import { contextTextOf, problemCountText, problemTextOf } from './sql2fetchxml-context.js';
import { uiState } from './ui-state.js';
import { TOOL } from './tool.js';
import { besideOf, treeBesideOf } from './list-place.js';

// why a row of a flat list of a tree dropped among the rows of another group moves nothing (rowMove)
const ROW_MOVE_WHY = {
  query: 'A query is put in order among those of its own group only: drop it beside one of them, or put it into another group in the tree of the side panel.',
  tsql: 'A T-SQL text is put in order among those of its own group only: drop it beside one of them, or put it into another group in the tree of the side panel.',
};

export const SCRATCH = 'scratch';
export const SCRATCH_CSHARP = 'scratch-csharp';
export const SCRATCH_JAVASCRIPT = 'scratch-javascript';
// each conversion is a node of the side panel holding its playground first; the overview of the
// playgrounds holds none and points at each (query_store.py FEATURE_LIST)
export const FEATURE_PATH = { fetchxml: '/sql2fetchxml/fetchxml', csharp: '/sql2fetchxml/csharp', javascript: '/sql2fetchxml/javascript' };
export const PLAYGROUND_PATH = Object.fromEntries(Object.entries(FEATURE_PATH).map(([target, path]) => [target, `${path}/playground`]));
export const PLAYGROUND_OVERVIEW_PATH = '/sql2fetchxml/playground';
export const TSQL_PATH = '/sql2fetchxml/tsql';
export const RUNTIME_PATH = '/sql2fetchxml/runtime';
export const TARGET_LIST = ['fetchxml', 'csharp', 'javascript'];
// the targets written as a program: a plan of reads and steps, and the files of a folder
export const PROGRAM_TARGET_LIST = ['csharp', 'javascript'];
export const isProgram = (target) => PROGRAM_TARGET_LIST.includes(target);
// the playground of each target, and its key
export const SCRATCH_BY_TARGET = { fetchxml: SCRATCH, csharp: SCRATCH_CSHARP, javascript: SCRATCH_JAVASCRIPT };
const TARGET_BY_SCRATCH = Object.fromEntries(Object.entries(SCRATCH_BY_TARGET).map(([target, key]) => [key, target]));
export const isScratch = (key) => Boolean(TARGET_BY_SCRATCH[key]);
// what a program is called, by its target: the words for people, and the file of its steps
export const PROGRAM = {
  csharp: { label: 'C# program', lang: 'csharp', batchFile: 'Batch.cs', api: 'sql2fetchxml/tsql2csharp', optionKey: 'csharpOption', storeKey: 'dmt.s2f.scratch-csharp' },
  javascript: { label: 'JavaScript program', lang: 'javascript', batchFile: 'batch.js', api: 'sql2fetchxml/tsql2javascript', optionKey: 'javascriptOption', storeKey: 'dmt.s2f.scratch-javascript' },
};
// what is decided of a conversion to a program, as the backend takes it (tsql2csharp.py, tsql2javascript.py OPTION_DEFAULT)
export const OPTION_DEFAULT = {
  csharp: { sdk: 'dataverse-client', isKeyedRead: true, isLinkMany: false, linkEntityMax: 10, nameColumn: {}, inputList: [] },
  javascript: { runtime: 'node-webapi', isKeyedRead: true, isLinkMany: false, linkEntityMax: 10, nameColumn: {}, inputList: [] },
};
export const CSHARP_OPTION_DEFAULT = OPTION_DEFAULT.csharp;
// what a program can show of itself, in the order they stand
export const PANE_LIST = ['plan', 'file'];
const optionOf = (target, option) => ({ ...(OPTION_DEFAULT[target] ?? {}), ...(option ?? {}) });
// only what differs from the defaults is said: the rest follows the backend
const optionSaid = (target, option) => Object.fromEntries(Object.entries(option ?? {}).filter(([key, value]) => JSON.stringify(value) !== JSON.stringify((OPTION_DEFAULT[target] ?? {})[key])));
// the runtime a conversion runs on (runtime.py runtime_of): of its target and the option choosing it
export const runtimeOf = (target, option = {}) => (target === 'csharp' ? `csharp-${option.sdk ?? 'dataverse-client'}` : target === 'javascript' ? `javascript-${option.runtime ?? 'node-webapi'}` : 'fetchxml');
const TRANSLATE_DELAY = 250;
// a conversion that failed while typing is kept in the messages once the text rests this long: what
// is typed on the way to a statement fails at every key, and none of that is worth keeping
const FAIL_REST = 4000;
// the key of a playground's text in this browser
const scratchStoreKey = (key) => (key === SCRATCH ? 'dmt.s2f.scratch' : PROGRAM[TARGET_BY_SCRATCH[key]].storeKey);

function kept(key, fallback = '') {
  try {
    return window.localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function keep(key, value) {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // for this visit only
  }
}

function keptJson(key, fallback) {
  try {
    return JSON.parse(kept(key, '')) ?? fallback;
  } catch {
    return fallback;
  }
}

// when a text is translated: after every edit (auto), or when the reader asks (manual: the button,
// Ctrl/⌘+Enter). Remembered with the shape of the app (uiState s2f.translateMode)
export const TRANSLATE_MODE_LIST = ['auto', 'manual'];

class Sql2FetchXmlStore {
  get translateMode() {
    return uiState.get('s2f.translateMode');
  }
  // the text being written: { sql, sqlSaved, database, target, name, option, source }. sqlSaved: the
  // text of the head of a query (what Save compares with); database: the database whose names are
  // looked up; target: what it is written as; name, option: of a program, what it is called and what
  // is decided of it; source: the version of a T-SQL text it is taken from, frozen ({ tsql, version,
  // number, name, isHead, headNumber }), or null
  draftById = {};
  // what a text translates to: { sql, said, result, error }: result is the answer of the backend for
  // that sql and for what else was said with it (said: the database, the target, the name, the
  // options); the one before stays until the next arrives
  translationById = {};
  // of a program shown: the step chosen in its plan, the file shown, the folders folded
  // (by the path of each), and where the file shown is asked to go: { offset, length, nonce }
  stepById = {};
  fileById = {};
  folderFoldedById = {};
  fileCursorById = {};
  // the step whose card stands beside it in the plan
  stepCardById = {};
  // the text whose files are shown in a window of their own, '' when none
  popoutKey = '';
  // the examples: [{ id, target, name, description, sql }]
  exampleList = [];
  // the queries opened, as sql2fetchxml/query/get answered them; why one could not be read
  queryById = {};
  errorById = {};
  // the note of the next version of a query, typed beside Save
  noteById = {};
  // where the editor of a text is asked to go: { offset, length, nonce }
  cursorById = {};
  // the T-SQL texts opened (sql2fetchxml/tsql/get, of their head), why one could not be read; the text
  // typed on the page of each ({ sql, sqlSaved }), the note of its next save; the version shown
  // when another than the head is (by its number), with its text
  tsqlById = {};
  tsqlErrorById = {};
  tsqlDraftById = {};
  tsqlNoteById = {};
  tsqlShownById = {};
  // what each runtime is (sql2fetchxml/runtime/list)
  runtimeList = [];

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
    return this.draftById[key]?.target ?? TARGET_BY_SCRATCH[key] ?? 'fetchxml';
  }

  // whether the text has a translation with nothing wrong: a FetchXML query, or a program
  isDone(key) {
    const result = this.translationById[key]?.result;
    return Boolean(result) && (isProgram(this.targetOf(key)) ? result.isConverted : result.isOk);
  }

  isDirty(key) {
    const draft = this.draftById[key];
    return Boolean(draft) && !isScratch(key) && !draft.source && draft.sql !== draft.sqlSaved;
  }

  // the text is a version of a T-SQL text: it is read, not typed
  isFrozen(key) {
    return Boolean(this.draftById[key]?.source);
  }

  // ---------- a playground: a text written with nothing kept. The first time, the first example of what it writes
  scratchOpen(target = 'fetchxml') {
    const key = SCRATCH_BY_TARGET[target];
    if (this.draftById[key]) return undefined;
    const storeKey = scratchStoreKey(key);
    const database = kept(`${storeKey}.database`);
    const sql = kept(storeKey, null);
    this.draftById[key] = {
      sql: sql ?? '', sqlSaved: '', database: store.databaseList.some((one) => one.id === database) ? database : '', target,
      name: isProgram(target) ? kept(`${storeKey}.name`) : '', option: optionOf(target, isProgram(target) ? keptJson(`${storeKey}.option`, {}) : {}), source: keptJson(`${storeKey}.source`, null),
    };
    if (sql === null) return this.exampleListLoad().then(() => this.exampleApply(key, this.exampleListOf(target)[0]?.id));
    // a playground taken from a version follows it: a version gone, it keeps the text as its own
    if (this.draftById[key].source) this.sourceRead(key);
    return this.translate(key);
  }

  csharpScratchOpen() {
    return this.scratchOpen('csharp');
  }

  // ---------- the examples (sql2fetchxml/example/list): what a new query starts with, and what any text can be filled with
  exampleListLoad() {
    this.examplePromise ??= store.call('sql2fetchxml/example/list')
      .then((out) => runInAction(() => { this.exampleList = out.exampleList; }))
      .catch((error) => { this.examplePromise = null; store.errorNote(error); });
    return this.examplePromise;
  }

  // a program in JavaScript is written from the same T-SQL as one in C#: their examples are the same
  exampleListOf(target) {
    const wanted = target === 'javascript' ? 'csharp' : target;
    return this.exampleList.filter((one) => one.target === wanted);
  }

  // a text filled with an example. Of a query it is a change like any other, saved or reverted; the
  // program of a playground is called by the example. A frozen text is not filled
  exampleApply(key, id) {
    const draft = this.draftById[key];
    const example = this.exampleList.find((one) => one.id === id);
    if (!draft || !example || draft.source) return;
    const isNamed = isScratch(key) && isProgram(draft.target);
    this.draftById[key] = { ...draft, sql: example.sql, ...(isNamed ? { name: example.name } : {}) };
    if (isScratch(key)) {
      keep(scratchStoreKey(key), example.sql);
      if (isNamed) keep(`${scratchStoreKey(key)}.name`, example.name);
    }
    clearTimeout(this.timerById[key]);
    this.translateIfAuto(key);
    // what was there before is gone: said, so a query can be reverted
    if (!isScratch(key)) store.noticeSet('success', t('Filled with the example "{name}": Revert gives the saved text back.', { name: t(example.name) }));
  }

  // a text written for one FetchXML query that turned out to be a batch: written again as a program (C# unless said)
  programScratchTake(sql, target = 'csharp') {
    const key = SCRATCH_BY_TARGET[target];
    this.draftById[key] = { sql, sqlSaved: '', database: '', target, name: '', option: optionOf(target), source: null };
    keep(scratchStoreKey(key), sql);
    keep(`${scratchStoreKey(key)}.name`, '');
    keep(`${scratchStoreKey(key)}.source`, null);
    this.translate(key);
    store.go(PLAYGROUND_PATH[target]);
  }

  csharpScratchTake(sql) {
    this.programScratchTake(sql, 'csharp');
  }

  // ---------- typing
  sqlSet(key, sql) {
    const draft = this.draftById[key];
    if (!draft || draft.sql === sql || draft.source) return;
    this.draftById[key] = { ...draft, sql };
    if (isScratch(key)) keep(scratchStoreKey(key), sql);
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
    runInAction(() => { this.translationById[key] = next; this.programShownCheck(key); });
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
    if (isScratch(key)) return { path: PLAYGROUND_PATH[TARGET_BY_SCRATCH[key]], name: 'the playground' };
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
    return Boolean(translation.result) && !(isProgram(draft.target) ? translation.result.isConverted : translation.result.isOk);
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
    const title = { csharp: 'The conversion to a C# program failed', javascript: 'The conversion to a JavaScript program failed' }[draft.target] ?? 'The translation to FetchXML failed';
    store.messageNote({
      kind: 'sql2fetchxml.convert', status: 'error', target: where.path, title,
      content: [
        { type: 'text', tone: 'error', text: first + (errorList.length > 1 ? ` (+${errorList.length - 1})` : '') },
        { type: 'fields', itemList: [{ label: 'Text', value: where.name }, { label: 'Lines', value: String(draft.sql.split('\n').length) },
          { label: 'Says', value: translation.error ? 'the backend failed' : problemCountText(translation.result.problemList) }] },
        { type: 'code', text: this.contextOf(key) },
      ],
    }).catch(() => { delete this.failSaidById[key]; });
  }

  // ---------- a program shown: its plan, its files
  // what is chosen stays chosen while the program still has it; else the first step, the file of the steps
  programShownCheck(key) {
    const result = this.translationById[key]?.result;
    if (!result?.isConverted) return;
    if (!result.plan.stepList.some((one) => one.id === this.stepById[key])) this.stepById[key] = result.plan.stepList[0]?.id ?? '';
    if (!result.fileList.some((one) => one.path === this.fileById[key])) this.fileById[key] = PROGRAM[this.targetOf(key)]?.batchFile ?? result.fileList[0]?.path;
  }

  stepSelect(key, id) {
    this.stepById[key] = id;
  }

  // A step chosen in the plan: marked, its card shown beside it, and, unless the reader turned it
  // off (uiState s2f.csharp.isFollow), its code gone to: its place in the T-SQL and its function in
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

  // what is decided of the program: of a playground it stays in this browser, of a query it is said of
  // the query. name: what the program is called (a query's program is called by the query)
  async programOptionSet(key, option, name) {
    const draft = this.draftById[key];
    if (!draft || !isProgram(draft.target)) return;
    const target = draft.target;
    this.draftById[key] = { ...draft, option: optionOf(target, option), ...(name === undefined ? {} : { name }) };
    if (isScratch(key)) {
      keep(`${scratchStoreKey(key)}.option`, JSON.stringify(optionSaid(target, optionOf(target, option))));
      if (name !== undefined) keep(`${scratchStoreKey(key)}.name`, name);
    } else {
      await store.run(`sql-query:${key}`, async () => {
        const query = await store.call('sql2fetchxml/query/update', { id: key, [PROGRAM[target].optionKey]: optionSaid(target, optionOf(target, option)) });
        runInAction(() => { this.queryById[key] = query; });
        await store.refresh();
      });
    }
    this.translateIfAuto(key);
  }

  csharpOptionSet(key, option, name) {
    return this.programOptionSet(key, option, name);
  }

  // what a query is written as, said of the query; the options of that target are the query's own
  async targetSet(key, target) {
    const draft = this.draftById[key];
    if (!draft || !TARGET_LIST.includes(target) || draft.target === target || isScratch(key)) return;
    this.draftById[key] = { ...draft, target, option: optionOf(target, this.queryById[key]?.[PROGRAM[target]?.optionKey]) };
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
    if (!draft || !isProgram(draft.target)) return undefined;
    const [, param] = callOf(draft);
    const api = PROGRAM[draft.target].api;
    return store.run(`csharp-save:${key}`, async () => {
      if (window.dmtApp?.folderPick) {
        const dir = (await window.dmtApp.folderPick()).data?.path;
        if (!dir) return;
        const done = await store.call(`${api}/export`, { ...param, dir });
        store.noticeSet('success', t('{count} files written to {dir}', { count: done.fileCount, dir: done.dir }));
        return;
      }
      const file = await store.call(`${api}/zip`, param);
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

  // the database whose names are looked up: of a playground it stays in this browser, of a query it is said of the query
  async databaseSet(key, database) {
    const draft = this.draftById[key];
    if (!draft) return;
    this.draftById[key] = { ...draft, database };
    if (isScratch(key)) keep(`${scratchStoreKey(key)}.database`, database);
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

  // a new translation came: the time it came, said where the reader asked for it (Manual), so a
  // translation as fast as a key press is still seen to have happened
  isFlashed(key) {
    return this.translateMode === 'manual' && Boolean(this.translationById[key]?.time);
  }

  // ---------- the source of a text: a version of a T-SQL text (doc/s2f_impl_tsql.md#taking-a-text)
  // A text bound to a version: of a query it is said of the query (sql2fetchxml/query/update source),
  // of a playground it stays in this browser. The text is the text of the version, frozen
  sourceSet(key, tsqlId, version) {
    const draft = this.draftById[key];
    if (!draft) return undefined;
    return store.run(`sql-source:${key}`, async () => {
      if (isScratch(key)) {
        const tsql = await store.call('sql2fetchxml/tsql/get', { id: tsqlId, version });
        const source = sourceOfTsql(tsql);
        runInAction(() => { this.draftById[key] = { ...this.draftById[key], sql: tsql.sql, source }; });
        keep(scratchStoreKey(key), tsql.sql);
        keep(`${scratchStoreKey(key)}.source`, JSON.stringify(source));
      } else {
        const query = await store.call('sql2fetchxml/query/update', { id: key, source: { tsql: tsqlId, version } });
        runInAction(() => { this.queryById[key] = query; this.draftById[key] = { ...this.draftById[key], sql: query.sql, sqlSaved: query.sql, ...draftOfQuery(query) }; });
        await store.refresh();
      }
      store.dialogClose();
      this.translate(key);
    }, 'The text is taken from the T-SQL text, frozen.');
  }

  // let go: the text stays what it is, now the text's own, typed and saved again
  sourceRelease(key) {
    const draft = this.draftById[key];
    if (!draft?.source) return undefined;
    return store.run(`sql-source:${key}`, async () => {
      if (isScratch(key)) {
        runInAction(() => { this.draftById[key] = { ...this.draftById[key], source: null }; });
        keep(`${scratchStoreKey(key)}.source`, null);
      } else {
        const query = await store.call('sql2fetchxml/query/update', { id: key, source: null });
        runInAction(() => { this.queryById[key] = query; this.draftById[key] = { ...this.draftById[key], sql: query.sql, sqlSaved: query.sql, ...draftOfQuery(query) }; });
        await store.refresh();
      }
    }, 'Let go: the text is written here again, as it was.');
  }

  // a playground taken from a version reads it again: what it says of it (its number, whether it is still the head)
  async sourceRead(key) {
    const source = this.draftById[key]?.source;
    if (!source) return;
    try {
      const tsql = await store.call('sql2fetchxml/tsql/get', { id: source.tsql, version: source.version });
      runInAction(() => { this.draftById[key] = { ...this.draftById[key], sql: tsql.sql, source: sourceOfTsql(tsql) }; });
    } catch {
      // the version is gone: the playground keeps the text it took, as its own
      runInAction(() => { this.draftById[key] = { ...this.draftById[key], source: null }; });
      keep(`${scratchStoreKey(key)}.source`, null);
    }
  }

  // the text of a query kept as a T-SQL text of its own, the query bound to it: made at once
  tsqlFromQuery(id) {
    return store.run(`sql-source:${id}`, async () => {
      const tsql = await store.call('sql2fetchxml/tsql/from-query', { query: id });
      await Promise.all([this.queryOpen(id), store.refresh()]);
      store.dialogClose();
      store.noticeSet('success', t('Kept as {name}: the query takes its text from its version 1.', { name: tsql.name }));
    });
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
        const isTyped = draft && !draft.source && !query.isFrozen && draft.sql !== draft.sqlSaved;
        this.draftById[id] = { sql: isTyped ? draft.sql : query.sql, sqlSaved: query.sql, ...draftOfQuery(query) };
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
  // changed and renamed (doc/s2f_impl_ui.md#the-pages). source: a version of a T-SQL text it is bound to
  queryNew(target = 'fetchxml', group = null, source = null) {
    return store.run('sql-query-create', async () => {
      const query = await store.call('sql2fetchxml/query/create', { target, ...(group ? { group } : {}), ...(source ? { source } : {}) });
      await store.refresh();
      store.go(query.path);
    });
  }

  // A playground saved as a query (doc/s2f_impl_ui.md#the-playgrounds): the query is made of what it
  // holds (its text or the version it is taken from, what it is written as and with what), and shown:
  // the same text, now a query marked in the side panel. The playground starts again from its first
  // example meanwhile, out of sight
  queryKeep(key) {
    const draft = this.draftById[key];
    if (!draft?.sql.trim()) return undefined;
    const program = PROGRAM[draft.target];
    return store.run('sql-query-create', async () => {
      const query = await store.call('sql2fetchxml/query/create', {
        sql: draft.sql, target: draft.target, ...(program ? { [program.optionKey]: optionSaid(draft.target, draft.option), name: draft.name ?? '' } : {}),
        ...(draft.database ? { database: draft.database } : {}), ...(draft.source ? { source: { tsql: draft.source.tsql, version: draft.source.version } } : {}),
      });
      // what was found of the program goes with it: the step chosen, the file shown
      for (const byId of [this.stepById, this.fileById, this.folderFoldedById]) if (byId[key] !== undefined) byId[query.id] = byId[key];
      await store.refresh();
      store.go(query.path);
      this.playgroundReset(key);
    }, 'Saved as a query.');
  }

  // a playground as it starts: its first example, the options of a conversion as they are by default, its own text
  async playgroundReset(key) {
    await this.exampleListLoad();
    const target = TARGET_BY_SCRATCH[key];
    runInAction(() => {
      this.draftById[key] = { ...this.draftById[key], source: null, ...(isProgram(target) ? { option: optionOf(target) } : {}) };
      keep(`${scratchStoreKey(key)}.source`, null);
      if (isProgram(target)) keep(`${scratchStoreKey(key)}.option`, '{}');
      for (const byId of [this.stepById, this.stepCardById, this.fileById, this.fileCursorById, this.cursorById]) delete byId[key];
    });
    this.exampleApply(key, this.exampleListOf(target)[0]?.id);
    // a playground is never left with the translation of another text, whatever the mode
    if (this.translateMode !== 'auto') this.translate(key);
  }

  // a group of the things of a place (a conversion, or the T-SQL texts: tsql), made at once; isShown:
  // its page is shown (from the side panel it is not: the reader stays where they are, and names it in its place)
  groupNew(target = 'fetchxml', isShown = true) {
    return store.run('sql-group-create', async () => {
      const group = await store.call('sql2fetchxml/group/create', { target });
      await store.refresh();
      if (isShown) store.go(group.path);
    });
  }

  // ---------- the trees (doc/s2f_impl_ui.md#the-tree-of-a-conversion): a query, a T-SQL text or a
  // group (key: query:{id}, tsql:{id}, group:{id}) put where it was dropped: in a group or among the
  // groups (parentId), right before or right after another, the last there with neither
  treeMove(key, { parentId = null, beforeId, afterId }) {
    return store.run('sql-tree-move', async () => {
      await store.call('sql2fetchxml/tree/move', { key, ...(parentId ? { parent: parentId } : {}), ...(beforeId ? { before: beforeId } : afterId ? { after: afterId } : {}) });
      await store.refresh();
    });
  }

  // A row of a list of the page dragged (ReorderTable: next, where it went, the row): put at its place in the
  // tree (treeMove), among its own siblings. kind query or tsql: a flat list of the tree read top to bottom
  // (the queries of a conversion, of a group; the T-SQL texts), a row staying in its group, one in no group
  // put among the groups too (treeBesideOf); kind group: the groups of a place. A drop among the rows of
  // another group moves nothing and says why
  rowMove(kind, { next, to, row }) {
    const beside = kind === 'group' ? besideOf(next, to, (one) => one.id !== row.id, (one) => `group:${one.id}`) : treeBesideOf(next, to, kind);
    if (!beside) {
      store.noticeSet('info', ROW_MOVE_WHY[kind]);
      return Promise.resolve();
    }
    return this.treeMove(`${kind}:${row.id}`, { parentId: beside.parent ?? null, beforeId: beside.before, afterId: beside.after });
  }

  // why the rows of the lists of the trees are not dragged now ('' when they are): a move is being kept
  get rowMoveWhy() {
    return store.busy['sql-tree-move'] ? t('The last move is being kept: a moment.') : '';
  }

  // a thing renamed in its place, by its path as every resource is
  treeRename(path, name) {
    return store.run('rename', async () => {
      await store.call('resource/rename', { path, name });
      await store.refresh();
      // a T-SQL text shown keeps its name in the page
      for (const id of Object.keys(this.tsqlById)) if (path === `${TSQL_PATH}/${id}`) this.tsqlOpen(id);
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

  // ---------- the runtimes (sql2fetchxml/runtime/list): what each conversion runs on, with the versions
  runtimeListLoad() {
    this.runtimePromise ??= store.call('sql2fetchxml/runtime/list')
      .then((out) => runInAction(() => { this.runtimeList = out.runtimeList; }))
      .catch((error) => { this.runtimePromise = null; store.errorNote(error); });
    return this.runtimePromise;
  }

  runtimeOf(id) {
    return this.runtimeList.find((one) => one.id === id) ?? null;
  }

  // ---------- the T-SQL texts (doc/s2f_impl_tsql.md): each with its versions, numbered once
  async tsqlOpen(id) {
    try {
      const tsql = await store.call('sql2fetchxml/tsql/get', { id });
      runInAction(() => {
        this.tsqlById[id] = tsql;
        this.tsqlErrorById[id] = '';
        const draft = this.tsqlDraftById[id];
        // a text being changed here stays as it is typed; else it is the text of the head
        const isTyped = draft && draft.sql !== draft.sqlSaved && draft.version === tsql.versionHead;
        this.tsqlDraftById[id] = { sql: isTyped ? draft.sql : tsql.sql, sqlSaved: tsql.sql, version: tsql.versionHead };
      });
      const shown = this.tsqlShownById[id];
      if (shown) this.tsqlShow(id, shown.number);
    } catch (error) {
      runInAction(() => { this.tsqlErrorById[id] = error.message; });
    }
  }

  // the version shown on the page of a text: its head (number 0 or that of the head), or another, read only
  async tsqlShow(id, number = 0) {
    const tsql = this.tsqlById[id];
    if (!tsql || !number || number === tsql.headNumber) {
      this.tsqlShownById[id] = null;
      return;
    }
    try {
      const one = await store.call('sql2fetchxml/tsql/get', { id, version: `v${number}` });
      runInAction(() => { this.tsqlShownById[id] = { number, version: one.version, sql: one.sql }; });
    } catch (error) {
      runInAction(() => { this.tsqlShownById[id] = null; });
      store.errorNote(error);
    }
  }

  tsqlSqlSet(id, sql) {
    const draft = this.tsqlDraftById[id];
    if (!draft || draft.sql === sql) return;
    this.tsqlDraftById[id] = { ...draft, sql };
  }

  tsqlIsDirty(id) {
    const draft = this.tsqlDraftById[id];
    return Boolean(draft) && draft.sql !== draft.sqlSaved;
  }

  // the head is frozen when a query is bound to it: it is saved only as a new version
  tsqlIsHeadFrozen(id) {
    const tsql = this.tsqlById[id];
    return Boolean(tsql?.versionList.find((one) => one.versionId === tsql.versionHead)?.isFrozen);
  }

  tsqlNoteSet(id, note) {
    this.tsqlNoteById[id] = note;
  }

  // saved: in place on the head (isNewVersion false, while nothing is bound to it), or as the next version
  tsqlSave(id, isNewVersion = false) {
    const draft = this.tsqlDraftById[id];
    if (!draft) return undefined;
    return store.run(isNewVersion ? `tsql-save-version:${id}` : `tsql-save:${id}`, async () => {
      const tsql = await store.call('sql2fetchxml/tsql/save', { id, sql: draft.sql, isNewVersion, note: (this.tsqlNoteById[id] ?? '').trim() });
      runInAction(() => {
        this.tsqlById[id] = tsql;
        this.tsqlNoteById[id] = '';
        this.tsqlShownById[id] = null;
        this.tsqlDraftById[id] = { sql: tsql.sql, sqlSaved: tsql.sql, version: tsql.versionHead };
      });
      await store.refresh();
      store.noticeSet('success', tsql.saved === 'version' ? t('Saved as version {number}.', { number: tsql.headNumber }) : tsql.saved === 'in-place' ? t('Saved in version {number}.', { number: tsql.headNumber }) : t('Nothing changed.'));
    });
  }

  tsqlRevert(id) {
    const draft = this.tsqlDraftById[id];
    if (draft) this.tsqlDraftById[id] = { ...draft, sql: draft.sqlSaved };
  }

  // a T-SQL text made at once: the next free name, an example of a program, its page shown
  tsqlNew(group = null) {
    return store.run('tsql-create', async () => {
      const tsql = await store.call('sql2fetchxml/tsql/create', group ? { group } : {});
      await store.refresh();
      store.go(tsql.path);
    });
  }

  // the head moved to a version, or a version removed (only one no query is bound to)
  tsqlVersionAct(id, api, version) {
    return store.run(api === 'sql2fetchxml/tsql/head/set' ? 'tsql-version-head' : 'tsql-version-remove', async () => {
      const tsql = await store.call(api, { id, version });
      runInAction(() => {
        this.tsqlById[id] = tsql;
        this.tsqlShownById[id] = null;
        this.tsqlDraftById[id] = { sql: tsql.sql, sqlSaved: tsql.sql, version: tsql.versionHead };
      });
      await store.refresh();
      return tsql;
    });
  }

  tsqlUpdate(id, patch) {
    return store.run('tsql-edit', async () => {
      const tsql = await store.call('sql2fetchxml/tsql/update', { id, ...patch });
      runInAction(() => { this.tsqlById[id] = { ...(this.tsqlById[id] ?? {}), ...tsql }; });
      await store.refresh();
      store.dialogClose();
    }, 'Changed.');
  }

  tsqlRemove(id) {
    return store.run('tsql-remove', async () => {
      await store.call('sql2fetchxml/tsql/remove', { id });
      runInAction(() => { delete this.tsqlById[id]; delete this.tsqlDraftById[id]; delete this.tsqlShownById[id]; });
      await store.refresh();
      store.dialogClose();
      if (store.path.startsWith(`${TSQL_PATH}/${id}`)) store.go(TSQL_PATH);
    }, 'Removed.');
  }
}

// what a draft has of its query, beside its text
const draftOfQuery = (query) => {
  const target = query.target ?? 'fetchxml';
  return { database: query.database ?? '', target, name: query.name, option: optionOf(target, query[PROGRAM[target]?.optionKey]), source: query.source ?? null };
};

// the source of a playground, of what sql2fetchxml/tsql/get answered for one of its versions
const sourceOfTsql = (tsql) => ({ tsql: tsql.id, version: tsql.version, number: tsql.number, name: tsql.name, path: tsql.path, versionPath: `${tsql.path}/v${tsql.number}`,
  isHead: tsql.version === tsql.versionHead, headNumber: tsql.headNumber });

// what is said to the backend with the text of a draft, as one text: a translation made of another one is out of date
const saidOf = (draft) => JSON.stringify([draft.database, draft.target, isProgram(draft.target) ? [draft.name, optionSaid(draft.target, draft.option)] : null]);

// the api translating a draft, and what it is given
function callOf(draft) {
  const database = draft.database ? { database: draft.database } : {};
  if (isProgram(draft.target)) return [`${PROGRAM[draft.target].api}/convert`, { sql: draft.sql, name: draft.name ?? '', option: optionSaid(draft.target, draft.option), ...database }];
  return ['sql2fetchxml/translate', { sql: draft.sql, ...database }];
}

export const sqlStore = new Sql2FetchXmlStore();
