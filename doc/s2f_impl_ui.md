<!-- sql2fetchxml: the tool in the app: its pages, the two texts and what the translation says, when a text is translated, the hints, the panes resized. Parent document: s2f_impl.md -->

# sql2fetchxml, the Tool in the App: Design

One of [the tools of the app](dmt_impl_ui.md#the-tools), under the root `/sql2fetchxml`; the executable `Sql2FetchXml` holds it alone, `DbMigrationTool` beside the migration ([Build targets](dmt_impl_build.md#build-targets)). It is the same in both.

```text
app/frontend/src/
  view/Sql2FetchXml.jsx         the pages, and the pieces of a page where a text is written
  view/Sql2FetchXmlDialog.jsx   the forms: a query kept, its details and versions, a group
  sql2fetchxml-store.js         the text written, its translation, the queries opened, the mode
  components/CodeEditor.jsx     a text of code with its words colored (general purpose)
  components/PanelSplit.jsx     two panes with the edge between them dragged (general purpose)
```

## The pages

```text
/sql2fetchxml              ┌ SQL ─────────────────┬ FetchXML ─────────────┐
                           │ SELECT ...           ┃ <fetch> ...           │   ┃ ━  edges that are dragged
                           └━━━━━━━━━━━━━━━━━━━━━━┴━━━━━━━━━━━━━━━━━━━━━━━┘
                           what the translation says: each line goes to its place in the text
                           [Keep as a query…] [Clear]   Translation (Automatic | Manual) [Translate]   [Names from ▾]
/sql2fetchxml/query        the queries kept and the groups
/sql2fetchxml/query/{id}   the same two texts, of a query: [Save] makes a version (Ctrl/⌘+S), with a note;
                           [Versions] its versions; [Details…] name, description, group, metadata
/sql2fetchxml/group/{id}   the queries of a group
```

- Both texts are colored by what their words are (`CodeEditor`), and a problem is underlined in the SQL where it stands.
- The statement written with nothing kept stays in the browser of the app (it is a scratch, not data); kept, it becomes a query ([s2f_impl_query.md](s2f_impl_query.md)). The form keeping it, like the details of a query, chooses its group: one there is, none, or **New group…**, whose name is typed beside the choice and which is made with the query.
- A text being changed is not lost by looking elsewhere: the page of a query shows what was typed until it is saved or reverted.
- The side panel is the tree of the queries: in no group, then each group with its own.

## When a text is translated

**The reader decides**, with the switch labelled **Translation** beside the button **Translate** (remembered: `s2f.translateMode`, [Remembered state](dmt_impl_config.md#remembered-state)). The label says what the switch is about, and each option says when it acts in its tooltip: options that read naturally alone (*As I type*) leave the reader to guess what they are about.

| mode | a text is translated |
| --- | --- |
| **Automatic** (the first) | a moment after the last edit |
| **Manual** | when **Translate** is pressed, or Ctrl/⌘+Enter in the SQL. Until then the FetchXML shown is the one of the text translated last: it is dimmed and marked *out of date*, and so is what the translation said of it |

A query opened is shown with its FetchXML in either mode. What changes a text other than typing (a version made its text again, *Revert*, another database chosen for the names) follows the mode. Going back to *Automatic* translates what was typed meanwhile.

## The hints

**What cannot be translated is said in three places at once**, and a statement that is valid SQL is told apart from one that is not SQL ([Problems](s2f_impl_translate.md#problems)):

| where | valid SQL that FetchXML cannot say (`HAVING`, a computed column) | the SQL itself is wrong |
| --- | --- | --- |
| the mark beside *FetchXML* | *beyond FetchXML* | *SQL error* |
| in place of the FetchXML | *Valid SQL, beyond what FetchXML can say*: the statement is fine as SQL, FetchXML has no way to say so many of its parts, each listed below with what to do instead | *The SQL has an error*: how many, listed below |
| each line under the texts | the place (line:column), the tag *not in FetchXML*, the reason and what to do instead | the place, the tag *SQL*, the reason |
| in the SQL | the part underlined: `HAVING` itself, the computed expression | the place where reading stopped |

A warning and a note are listed the same way, with their own marks, under a FetchXML that was written. A line goes to its place in the text when it is clicked. The words are the backend's, in English, like the reasons of errors everywhere in the app.

## The panes

The edges between the panes are dragged ([Resizable panes](dmt_impl_ui.md#resizable-panes)); what a reader gave them is remembered as entries of the shape of the app ([Remembered state](dmt_impl_config.md#remembered-state)):

| edge | what it changes | kept as |
| --- | --- | --- |
| between the SQL and the FetchXML | the part of the width each has: a proportion, so both follow the window | `s2f.textRatio` |
| between the two texts and what the translation says | the height of what the translation says, in pixels: the texts take the rest | `s2f.problemHeight` |
| between the side panel and the page | the width of the side panel, for every tool | `side.width` |

In a narrow window the two texts stand one over the other, and the same edge between them changes their heights.
