// A text of code written or read, with its words colored by what they are (doc/dmt_impl_ui.md#pieces):
// SQL, XML, C#, JSON, settings. It is CodeMirror 6 inside a box of the page: the text is the page's (value, onChange),
// like the value of a field; the colors are the theme's, light and dark.
//
//   <CodeEditor value onChange? lang="sql|xml|csharp|javascript|json|settings|text" isReadOnly? problemList? selection? placeholder? onSave? label />
//     problemList   [{ level: error | warning | note, text, offset, length }]: underlined where they
//                   stand, said when the pointer rests on one
//     selection     { offset, length, nonce, isTop?, isFocus? }: the place the editor is asked to go to and
//                   show, selected; a new nonce asks again. isTop: shown at the top of the box (the start of
//                   something to read on from). isFocus false: the keyboard stays where it is (the place is
//                   shown because something else was chosen)
//     onSave        what Ctrl/⌘+S does
//     onRun         what Ctrl/⌘+Enter does
import { useEffect, useRef } from 'react';
import Box from '@mui/material/Box';
import { basicSetup } from 'codemirror';
import { Annotation, Compartment, EditorState, Prec } from '@codemirror/state';
import { EditorView, keymap, placeholder as placeholderOf } from '@codemirror/view';
import { StreamLanguage, syntaxHighlighting } from '@codemirror/language';
import { MSSQL, sql } from '@codemirror/lang-sql';
import { xml } from '@codemirror/lang-xml';
import { csharp } from '@codemirror/legacy-modes/mode/clike';
import { javascript, json } from '@codemirror/legacy-modes/mode/javascript';
import { properties } from '@codemirror/legacy-modes/mode/properties';
import { setDiagnostics } from '@codemirror/lint';
import { classHighlighter } from '@lezer/highlight';
import { sqlInText } from './code-sql-text.js';

export function CodeEditor({ value = '', onChange, lang = 'sql', isReadOnly = false, problemList, selection, placeholder, onSave, onRun, label }) {
  const hostRef = useRef(null);
  const viewRef = useRef(null);
  // what the page handed last: a change the editor is told is not reported back as one typed
  const propRef = useRef({ onChange, onSave, onRun });
  propRef.current = { onChange, onSave, onRun };
  const compartmentRef = useRef({ readOnly: new Compartment(), dark: new Compartment() });

  useEffect(() => {
    const { readOnly, dark } = compartmentRef.current;
    const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
    const view = new EditorView({
      parent: hostRef.current,
      state: EditorState.create({
        doc: value,
        extensions: [
          basicSetup,
          LANGUAGE[lang]?.() ?? [],
          syntaxHighlighting(classHighlighter),
          // before the keys of the editor itself, which give Mod-Enter a new line
          Prec.highest(keymap.of([{ key: 'Mod-s', run: () => { propRef.current.onSave?.(); return true; } }, { key: 'Mod-Enter', run: () => { propRef.current.onRun?.(); return Boolean(propRef.current.onRun); } }])),
          EditorView.contentAttributes.of({ 'aria-label': label ?? lang, spellcheck: 'false' }),
          placeholder ? placeholderOf(placeholder) : [],
          readOnly.of(EditorState.readOnly.of(isReadOnly)),
          dark.of(EditorView.theme({}, { dark: darkQuery.matches })),
          EditorView.updateListener.of((update) => {
            if (update.docChanged && !update.transactions.some((one) => one.annotation(externalChange))) propRef.current.onChange?.(update.state.doc.toString());
          }),
        ],
      }),
    });
    viewRef.current = view;
    const darkApply = () => view.dispatch({ effects: dark.reconfigure(EditorView.theme({}, { dark: darkQuery.matches })) });
    darkQuery.addEventListener('change', darkApply);
    return () => { darkQuery.removeEventListener('change', darkApply); view.destroy(); viewRef.current = null; };
  }, [lang]); // eslint-disable-line react-hooks/exhaustive-deps

  // the text of the page, when it is not what the editor holds (another query shown, a version taken back)
  useEffect(() => {
    const view = viewRef.current;
    if (view && view.state.doc.toString() !== value) view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value }, annotations: externalChange.of(true) });
  }, [value]);

  useEffect(() => {
    viewRef.current?.dispatch({ effects: compartmentRef.current.readOnly.reconfigure(EditorState.readOnly.of(isReadOnly)) });
  }, [isReadOnly]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    const size = view.state.doc.length;
    view.dispatch(setDiagnostics(view.state, (problemList ?? []).map((problem) => {
      const from = Math.min(problem.offset, size);
      return { from, to: Math.min(Math.max(from + (problem.length || 1), from), size), severity: SEVERITY_BY_LEVEL[problem.level] ?? 'info', message: problem.text };
    })));
  }, [problemList, value]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view || !selection) return;
    const size = view.state.doc.length;
    const from = Math.min(selection.offset, size);
    view.dispatch({ selection: { anchor: from, head: Math.min(from + (selection.length || 0), size) }, scrollIntoView: !selection.isTop,
      effects: selection.isTop ? EditorView.scrollIntoView(from, { y: 'start', yMargin: 6 }) : [] });
    if (selection.isFocus !== false) view.focus();
  }, [selection?.nonce]); // eslint-disable-line react-hooks/exhaustive-deps

  return <Box ref={hostRef} sx={EDITOR_SX} />;
}

// the words of a language, by its name; a text of another kind is shown plain
const LANGUAGE = {
  // SQL held in a text of SQL (the statement a batch runs by EXEC) is colored as SQL too: code-sql-text.js
  sql: () => [sql({ dialect: MSSQL, upperCaseKeywords: true }), sqlInText],
  xml: () => xml(),
  csharp: () => StreamLanguage.define(csharp),
  javascript: () => StreamLanguage.define(javascript),
  json: () => StreamLanguage.define(json),
  settings: () => StreamLanguage.define(properties),
};

// marks a change the page made to the text, so it is not reported back as one typed
const externalChange = Annotation.define();
const SEVERITY_BY_LEVEL = { error: 'error', warning: 'warning', note: 'info' };
const MONO = "ui-monospace, 'SF Mono', SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace";

// the look of the editor: the colors of the theme of the app, and the words of code in a few quiet
// colors, light and dark (the classes are those of the highlighter: tok-keyword, tok-string ...)
const EDITOR_SX = (theme) => ({
  height: '100%',
  minHeight: 0,
  '& .cm-editor': { height: '100%', fontSize: 13, bgcolor: 'transparent', color: 'text.primary' },
  '& .cm-editor.cm-focused': { outline: 'none' },
  '& .cm-scroller': { fontFamily: MONO, lineHeight: 1.55 },
  '& .cm-content': { caretColor: theme.vars.palette.text.primary, py: 1 },
  // the color of the box it stands in, not none: a long line scrolled sideways goes under the numbers
  '& .cm-gutters': { bgcolor: 'background.paper', color: 'text.disabled', border: 'none' },
  '& .cm-activeLine, & .cm-activeLineGutter': { bgcolor: 'action.hover' },
  // a selection is seen when the keyboard is elsewhere too: a place gone to from another pane
  '& .cm-selectionBackground': { background: 'rgba(43, 127, 255, 0.16) !important' },
  '& .cm-editor.cm-focused .cm-selectionBackground, & .cm-content ::selection': { background: 'rgba(43, 127, 255, 0.26) !important' },
  '& .cm-placeholder': { color: 'text.disabled' },
  '& .cm-tooltip': { bgcolor: 'background.paper', color: 'text.primary', border: 1, borderColor: 'divider', borderRadius: 1, fontFamily: theme.typography.fontFamily, fontSize: 12.5 },
  '& .cm-tooltip-autocomplete ul li[aria-selected]': { bgcolor: 'action.selected', color: 'text.primary' },
  '& .cm-panels': { bgcolor: 'background.paper', color: 'text.primary', fontFamily: theme.typography.fontFamily },
  '& .cm-panels-bottom': { borderTop: 1, borderColor: 'divider' },
  // the search of the text (Ctrl+F): fields and buttons of the size of the app's own, every part on
  // one middle line. One class more than the editor's own look, which is written after this one
  '& .cm-panel.cm-search': { position: 'relative', py: 0.75, pl: 1.25, pr: 5, fontSize: 13, lineHeight: 1.4 },
  '& .cm-panel.cm-search input, & .cm-panel.cm-search button, & .cm-panel.cm-search label': { m: '3px 6px 3px 0', verticalAlign: 'middle' },
  '& .cm-panel.cm-search .cm-textfield': {
    boxSizing: 'border-box', height: 28, width: 200, px: 1, fontSize: 13, fontFamily: theme.typography.fontFamily, color: 'text.primary', bgcolor: 'background.paper',
    border: 1, borderColor: 'divider', borderRadius: '6px', outline: 'none',
    '&:focus': { borderColor: 'text.secondary' },
  },
  '& .cm-panel.cm-search .cm-button': {
    boxSizing: 'border-box', height: 28, px: 1.25, fontSize: 12.5, fontFamily: theme.typography.fontFamily, color: 'text.primary', bgcolor: 'background.paper', backgroundImage: 'none',
    border: 1, borderColor: 'divider', borderRadius: '6px', cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' }, '&:active': { bgcolor: 'action.selected', backgroundImage: 'none' },
  },
  '& .cm-panel.cm-search label': { display: 'inline-flex', alignItems: 'center', gap: '5px', height: 28, fontSize: 13, color: 'text.secondary', cursor: 'pointer', whiteSpace: 'nowrap' },
  '& .cm-panel.cm-search input[type=checkbox]': { m: 0, width: 14, height: 14, flex: 'none', accentColor: theme.vars.palette.primary.main, cursor: 'pointer' },
  '& .cm-panel.cm-search button[name=close]': {
    position: 'absolute', top: 8, right: 8, m: 0, width: 24, height: 24, p: 0, border: 'none', borderRadius: '6px', bgcolor: 'transparent', color: 'text.secondary',
    fontSize: 18, lineHeight: '24px', cursor: 'pointer', '&:hover': { bgcolor: 'action.hover', color: 'text.primary' },
  },
  '& .cm-diagnostic': { py: 0.5, px: 1 },
  // a comment is green, as in the tools of SQL Server and of .NET, and nothing else is: a text is red-brown
  '& .tok-keyword': { color: '#7c3aed' },
  '& .tok-string, & .tok-string2': { color: '#a31515' },
  // SQL inside a text (code-sql-text.js): the color of code, on a faint tint saying it is a text. The
  // editor may draw the span of the text (.tok-string) inside the span of the SQL or around it: the
  // color of the text is let go inside, and each part colors whatever is drawn within it
  '& .cm-sql-text': { color: theme.vars.palette.text.primary, bgcolor: 'rgba(163, 21, 21, 0.035)' },
  '& .cm-sql-text .tok-string, & .tok-string .cm-sql-text': { color: theme.vars.palette.text.primary },
  '& .cm-sql-keyword, & .cm-sql-keyword *': { color: '#7c3aed !important' },
  '& .cm-sql-comment, & .cm-sql-comment *': { color: '#3f8f3a !important', fontStyle: 'italic' },
  '& .cm-sql-string, & .cm-sql-string *': { color: '#a31515 !important' },
  '& .cm-sql-number, & .cm-sql-number *': { color: '#b45309 !important' },
  '& .cm-sql-variable, & .cm-sql-variable *': { color: '#0b61c9 !important' },
  '& .tok-variableName': { color: '#0b61c9' },
  '& .tok-number, & .tok-bool, & .tok-atom': { color: '#b45309' },
  '& .tok-comment': { color: '#3f8f3a', fontStyle: 'italic' },
  '& .tok-typeName': { color: '#0b61c9' },
  '& .tok-propertyName': { color: '#9a5b00' },
  '& .tok-punctuation, & .tok-operator, & .tok-meta': { color: theme.vars.palette.text.secondary },
  ...theme.applyStyles('dark', {
    '& .tok-keyword': { color: '#c4a7ff' },
    '& .tok-string, & .tok-string2': { color: '#f0a07a' },
    '& .cm-sql-text': { bgcolor: 'rgba(240, 160, 122, 0.05)' },
    '& .cm-sql-keyword, & .cm-sql-keyword *': { color: '#c4a7ff !important' },
    '& .cm-sql-comment, & .cm-sql-comment *': { color: '#7fbf6e !important' },
    '& .cm-sql-string, & .cm-sql-string *': { color: '#f0a07a !important' },
    '& .cm-sql-number, & .cm-sql-number *': { color: '#ffb86b !important' },
    '& .cm-sql-variable, & .cm-sql-variable *': { color: '#7ab7ff !important' },
    '& .tok-variableName': { color: '#7ab7ff' },
    '& .tok-number, & .tok-bool, & .tok-atom': { color: '#ffb86b' },
    '& .tok-comment': { color: '#7fbf6e', fontStyle: 'italic' },
    '& .tok-typeName': { color: '#7ab7ff' },
    '& .tok-propertyName': { color: '#e3b341' },
  }),
});
