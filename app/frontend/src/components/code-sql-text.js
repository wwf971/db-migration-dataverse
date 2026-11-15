// SQL held in a text of SQL, colored as SQL (CodeEditor.jsx, lang="sql"). A T-SQL batch puts its
// statement together as texts in variables and runs it by EXEC:
//
//   declare @sql nvarchar(max) = N'
//   select a.name, --the name           <- a text of the batch, and SQL of the statement it runs
//   from account a where a.code = ''x''
//   '
//
// The parser of the editor sees one text there, and would color it all as one: a page of a single
// color that reads as a comment. Here, a text that reads as SQL is colored again inside: its words,
// its comments, its texts (written with doubled quotes) and numbers, each as they are colored
// outside, on the neutral color of code. Only the quotes around it keep the color of a text.
//
// The parser cuts such a text at every doubled quote (''x''), so the pieces that touch are put
// together first, as the one text they are.
import { syntaxTree } from '@codemirror/language';
import { Prec, RangeSetBuilder } from '@codemirror/state';
import { Decoration, EditorView, ViewPlugin } from '@codemirror/view';

// a text is taken for SQL when it holds one of these words
const SQL_LIKE = /\b(select|from|where|join|union|insert|update|delete|group\s+by|order\s+by)\b/i;
// the parts of the SQL inside: a comment, a text (its quotes doubled), a number, a word
const TOKEN = /(--[^\n]*)|(\/\*[\s\S]*?(?:\*\/|$))|(''(?:(?!'')[\s\S])*'')|(\b\d+(?:\.\d+)?\b)|(@@?[A-Za-z_][\w@#$]*)|([A-Za-z_][\w$#]*)/g;
const KEYWORD = new Set(`select from where and or not join inner left right full outer cross apply on as case when then else end group by order having with distinct top
union all except intersect in is null like between exists over partition declare set exec execute into values insert update delete merge asc desc nolock offset fetch
next rows only percent ties cast convert`.split(/\s+/));

const markText = Decoration.mark({ class: 'cm-sql-text' });
// classes of their own, not those of the highlighter: whichever span the editor draws inside the
// other, the colors of CodeEditor.jsx (.cm-sql-text …) win over the color of the text around them
const markOf = { comment: Decoration.mark({ class: 'cm-sql-comment' }), string: Decoration.mark({ class: 'cm-sql-string' }), number: Decoration.mark({ class: 'cm-sql-number' }),
  keyword: Decoration.mark({ class: 'cm-sql-keyword' }), variable: Decoration.mark({ class: 'cm-sql-variable' }) };

// the texts of the visible part that read as SQL: [{ from, to }] of what stands between their quotes
function sqlTextList(view) {
  const out = [];
  const tree = syntaxTree(view.state);
  for (const { from, to } of view.visibleRanges) {
    let run = null;
    const close = () => {
      if (run && run.to - run.from > 2) {
        const inner = { from: run.from + 1, to: run.to - 1 };
        if (SQL_LIKE.test(view.state.sliceDoc(inner.from, inner.to))) out.push(inner);
      }
      run = null;
    };
    tree.iterate({
      from, to,
      enter: (node) => {
        if (node.name !== 'String') return;
        if (run && node.from === run.to) run.to = node.to;
        else { close(); run = { from: node.from, to: node.to }; }
      },
    });
    close();
  }
  return out;
}

function decorationBuild(view) {
  const text = new RangeSetBuilder();
  const token = new RangeSetBuilder();
  for (const range of sqlTextList(view)) {
    text.add(range.from, range.to, markText);
    const inner = view.state.sliceDoc(range.from, range.to);
    for (const found of inner.matchAll(TOKEN)) {
      const kind = found[1] || found[2] ? 'comment' : found[3] ? 'string' : found[4] ? 'number' : found[5] ? 'variable' : KEYWORD.has(found[6].toLowerCase()) ? 'keyword' : '';
      if (kind) token.add(range.from + found.index, range.from + found.index + found[0].length, markOf[kind]);
    }
  }
  return { text: text.finish(), token: token.finish() };
}

// two layers: the neutral color over the whole text, and inside it the color of each part. A
// layer of a lower precedence is drawn inside one of a higher, so the parts win over the text,
// and both win over the color the parser gave the text
const plugin = ViewPlugin.fromClass(class {
  constructor(view) {
    this.set = decorationBuild(view);
  }

  update(update) {
    if (update.docChanged || update.viewportChanged || syntaxTree(update.state) !== syntaxTree(update.startState)) this.set = decorationBuild(update.view);
  }
});

export const sqlInText = [
  plugin,
  Prec.low(EditorView.decorations.of((view) => view.plugin(plugin)?.set.text ?? Decoration.none)),
  Prec.lowest(EditorView.decorations.of((view) => view.plugin(plugin)?.set.token ?? Decoration.none)),
];
