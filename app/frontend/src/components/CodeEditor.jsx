// A text of code written or read, with its words colored by what they are (doc/dmt_impl_ui.md#pieces):
// SQL, XML. It is CodeMirror 6 inside a box of the page: the text is the page's (value, onChange),
// like the value of a field; the colors are the theme's, light and dark.
//
//   <CodeEditor value onChange? lang="sql|xml|text" isReadOnly? problemList? selection? placeholder? onSave? label />
//     problemList   [{ level: error | warning | note, text, offset, length }]: underlined where they
//                   stand, said when the pointer rests on one
//     selection     { offset, length, nonce }: the place the editor is asked to go to and show; a new
//                   nonce asks again
//     onSave        what Ctrl/⌘+S does
//     onRun         what Ctrl/⌘+Enter does
import { useEffect, useRef } from 'react';
import Box from '@mui/material/Box';
import { basicSetup } from 'codemirror';
import { Annotation, Compartment, EditorState, Prec } from '@codemirror/state';
import { EditorView, keymap, placeholder as placeholderOf } from '@codemirror/view';
import { syntaxHighlighting } from '@codemirror/language';
import { MSSQL, sql } from '@codemirror/lang-sql';
import { xml } from '@codemirror/lang-xml';
import { setDiagnostics } from '@codemirror/lint';
import { classHighlighter } from '@lezer/highlight';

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
          lang === 'xml' ? xml() : lang === 'sql' ? sql({ dialect: MSSQL, upperCaseKeywords: true }) : [],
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
    view.dispatch({ selection: { anchor: from, head: Math.min(from + (selection.length || 0), size) }, scrollIntoView: true });
    view.focus();
  }, [selection?.nonce]); // eslint-disable-line react-hooks/exhaustive-deps

  return <Box ref={hostRef} sx={EDITOR_SX} />;
}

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
  '& .cm-gutters': { bgcolor: 'transparent', color: 'text.disabled', border: 'none' },
  '& .cm-activeLine, & .cm-activeLineGutter': { bgcolor: 'action.hover' },
  '& .cm-placeholder': { color: 'text.disabled' },
  '& .cm-tooltip': { bgcolor: 'background.paper', color: 'text.primary', border: 1, borderColor: 'divider', borderRadius: 1, fontFamily: theme.typography.fontFamily, fontSize: 12.5 },
  '& .cm-tooltip-autocomplete ul li[aria-selected]': { bgcolor: 'action.selected', color: 'text.primary' },
  '& .cm-panels': { bgcolor: 'background.paper', color: 'text.primary', fontFamily: theme.typography.fontFamily },
  '& .cm-diagnostic': { py: 0.5, px: 1 },
  '& .tok-keyword': { color: '#7c3aed' },
  '& .tok-string, & .tok-string2': { color: '#0a7a3e' },
  '& .tok-number, & .tok-bool, & .tok-atom': { color: '#b45309' },
  '& .tok-comment': { color: '#8a8a8a', fontStyle: 'italic' },
  '& .tok-typeName': { color: '#0b61c9' },
  '& .tok-propertyName': { color: '#9a5b00' },
  '& .tok-punctuation, & .tok-operator, & .tok-meta': { color: theme.vars.palette.text.secondary },
  ...theme.applyStyles('dark', {
    '& .tok-keyword': { color: '#c4a7ff' },
    '& .tok-string, & .tok-string2': { color: '#7ee2a8' },
    '& .tok-number, & .tok-bool, & .tok-atom': { color: '#ffb86b' },
    '& .tok-comment': { color: '#7d7d7d', fontStyle: 'italic' },
    '& .tok-typeName': { color: '#7ab7ff' },
    '& .tok-propertyName': { color: '#e3b341' },
  }),
});
