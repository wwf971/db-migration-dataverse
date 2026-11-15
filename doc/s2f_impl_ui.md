<!-- sql2fetchxml: the tool in the app: its pages, the text and what it is written as (a FetchXML query, a C# program with its plan and its files), when a text is translated, the hints, the panes resized. Parent document: s2f_impl.md -->

# sql2fetchxml, the Tool in the App: Design

One of [the tools of the app](dmt_impl_ui.md#the-tools), under the root `/sql2fetchxml`; the executable `Sql2FetchXml` holds it alone, `DbMigrationTool` beside the migration ([Build targets](dmt_impl_build.md#build-targets)). It is the same in both.

```text
app/frontend/src/
  view/Sql2FetchXml.jsx         the pages, and the pieces of a page where a text is written
  view/Sql2FetchXmlDialog.jsx   the forms: a query kept, its details and versions, a group
  view/Sql2FetchXmlTree.jsx     the queries kept of a conversion, as a tree in the side panel
  view/Tsql2Csharp.jsx          a C# program shown: its plan, its files; the card of a step; the options of its conversion
  view/Tsql2CsharpWindow.jsx    the files of a C# program shown in a window of their own
  graph/tsql2csharp-diagram.js  the plan of a program as a diagram of the card diagram framework
  sql2fetchxml-store.js         the text written, its translation, the queries opened, the mode
  sql2fetchxml-context.js       the context of a conversion as one text: copied, saved, kept in the messages
  components/TreeView.jsx       folders and what they hold, searched, renamed and put in order (general purpose)
  components/LogList.jsx        lines picked and copied (general purpose)
  components/CodeEditor.jsx     a text of code with its words colored (general purpose); code-sql-text.js: SQL held in a text of SQL
  components/PanelSplit.jsx     two panes with the edge between them dragged (general purpose)
```

## The pages

```text
/sql2fetchxml                        the root of the tool: the first playground is shown
/sql2fetchxml/playground             the overview of the playgrounds: each, with its conversion
/sql2fetchxml/{fetchxml|csharp}      a conversion: its playground, the queries written as it and their groups [New …] [New group]
/sql2fetchxml/fetchxml/playground    ┌ SQL ─────────────────┬ FetchXML ─────────────┐
                                     │ SELECT ...           ┃ <fetch> ...           │   ┃ ━  edges that are dragged
                                     └━━━━━━━━━━━━━━━━━━━━━━┴━━━━━━━━━━━━━━━━━━━━━━━┘
                                     what the translation says: each line goes to its place in the text
                                     [Save as a query] [Clear] [Example…]   Translation (Automatic | Manual) [Translate]   [Names from ▾]
/sql2fetchxml/csharp/playground      ┌ T-SQL ──────────┬ C# program ── Show (Steps ✓ Files ✓) ─┐   the same page for T-SQL that one
                                     │ declare @sql …  ┃ the plan, the folder, or both         │   query cannot say: a C# program
                                     └━━━━━━━━━━━━━━━━━┴━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┘   stands where the FetchXML stands
                                     [Save as a query] [Clear] [Example…]   Conversion (Automatic | Manual) [Convert]
/sql2fetchxml/query/{id}             the same two panes, of a query: [Save] makes a version (Ctrl/⌘+S), with a note; [Revert];
                                     [Example…]; Written as (FetchXML | C# program); [Versions] its versions;
                                     [Details…] name, description, group, metadata
/sql2fetchxml/group/{id}             the queries of a group, of one conversion: [New …]
```

The queries and the groups **stand under the conversion they are written as** ([The tree of a conversion](#the-tree-of-a-conversion)); there is no page of every query (its old path goes to the first conversion).

- **What a text is written as is its target** ([s2f_impl.md](s2f_impl.md)): a FetchXML query, or a C# program. The two playgrounds each have one; a query kept says which (the switch *Written as* on its page), so it opens the same way next time. The store works on both the same way: a text, what the backend answered for it, whether that is out of date.
- A statement refused as one FetchXML query although it is valid SQL is offered the other target where it stands: **Write it as a C# program** takes the text to the playground of T-SQL to C#.

- **Something new is made at once, with no form first**: a query, a program, a group. It is given the next free name (*Query 3*, *Group 2*), a new query the first example of what it is written as, and its page is shown, where it is changed and renamed (the pencil beside its name; its group and description in *Details…*). Nothing is asked before there is something to look at.
- **Any text can be filled with an example** (*Example…*: [Examples](s2f_impl.md#examples)), of what it is written as, each listed with what it shows. Of a query, filling is a change like typing: *Revert* gives the saved text back, and a notice says so.
- **Each of the two texts says what it is**, beside its title and on the same line: the text written, *source*, and what it becomes, its state (*translated*, *converted*, *out of date* …), so the two heads read as one pair. (*source* is told from the source of a migration by a context of its wording: `tc` of `i18n.js`.)
- Both texts are colored by what their words are (`CodeEditor`), and a problem is underlined in the SQL where it stands. **Only a comment is green**, as in the tools of SQL Server and of .NET; a text is red-brown. SQL held in a text of the batch (`N'select …'`, run by `EXEC`) is colored as SQL, on a faint tint saying it is inside a text: the editor's parser sees one text there, which, drawn in one color, would read as a page of comment (`code-sql-text.js`).

### The playgrounds

There are two **playgrounds**, one per conversion: SQL to FetchXML and T-SQL to C#. **They are items of the tree of the side panel**, each **under its conversion and always first there**, so where the reader is reads the same way whether it is a playground or a query; the root of the tool opens the first of them. **The overview of the playgrounds** (*Playgrounds*, a page listing each with its conversion) is an item of the tree too, and holds none of them: it **points at each**, so when a playground is shown, a dashed line goes from the overview to it, saying *lists it* under the overview's name. A playground says what it is beside its title: a text is written and tried there, and kept in the browser of the app only (it is a scratch, not data). It starts from the first example of what it writes.

```text
◯ SQL to FetchXML
•╲◯ Playgrounds  lists it ┄┄┄┄┐   the overview: nothing under it, a line to the playground shown
⊟╲◯ SQL to FetchXML           ┆   a conversion: its playground first, then the queries kept that are written as it
│   └─◉ Playground ◂┄┄┄┄┄┄┄┄┄┄┘
│   Queries        🔍 ＋ 🗀         the tree of the conversion: its groups as folders, its queries as files
│     ▾ 🗀 Checks
│         🗋 Accounts by owner
│       🗋 Survey answers          ← where Save as a query brings the reader, marked
⊟╲◯ T-SQL to C#
│   └─◯ Playground
│   Queries        🔍 ＋ 🗀
```

**Saving turns the playground into a query, and starts the playground again.** *Save as a query* makes a query of what the playground holds (its text, what it is written as, the options of its conversion, the database of its names), and shows it: the page holds the same text and the same result, now a query with a name, and the mark of the side panel moves from the playground to it, and what was chosen of the program (the step, the file) is chosen there too. Meanwhile, out of sight, the playground starts again from its first example, its options at their defaults, so it is ready the next time it is opened ([s2f_impl_query.md](s2f_impl_query.md)).

- A text being changed is not lost by looking elsewhere: the page of a query shows what was typed until it is saved or reverted.
- The side panel is the tree of the tool: the overview of the playgrounds, then each conversion with its playground and the queries kept that are written as it.

### The tree of a conversion

**The queries kept of a conversion stand under its playground as a tree of folders and files** (`view/Sql2FetchXmlTree.jsx`, an item of the side panel's tree: [The tree of a kind](dmt_impl_ui_side.md#the-tree-of-a-kind)): the whole is the folder *Queries*, joined to the conversion by a branch, a group is a folder in it, a query a file. It is the general tree of the app (`TreeView`, [Trees](dmt_impl_ui.md#trees)), which draws and says what the reader did; what that means here:

| the reader | what happens |
| --- | --- |
| clicks a query, or the name of a group | its page is shown; the row is marked while it is |
| folds a group (its arrow) | remembered (`s2f.tree.foldedList`) |
| searches (the magnifier, Ctrl/⌘+F, `/`) | the names holding the words are lit, the others left out, the group of a match stands open |
| renames (F2, or *Rename* of the menu) | the resource is renamed by its path, as its pencil does on its page |
| drags a row | the query or the group is put there by its rank (`sql2fetchxml/tree/move`, [s2f_impl_query.md](s2f_impl_query.md#the-tree-of-a-conversion)): right before or right after the row it is dropped on the edge of, the last of a group it is dropped on. A group stands among the groups only; a query among them or in a group |
| opens the menu of a row (`⋯`, the right button) | of a query: *Rename*, *Details…*, *Remove…*; of a group also a new query in it |
| clicks *Queries*, or the fold on its branch | the tree folds or opens (remembered: `side.foldedList`); folded, *Queries* is marked when the query shown is inside |
| the buttons of *Queries* | a new query written as the conversion, a new group (made at once, named in its place) |

A query written as something else (*Written as* on its page) moves to the tree of the other conversion, the last there, out of its group.

## When a text is translated

**The reader decides**, with the switch labelled **Translation** beside the button **Translate** (remembered: `s2f.translateMode`, [Remembered state](dmt_impl_config.md#remembered-state)). The label says what the switch is about, and each option says when it acts in its tooltip: options that read naturally alone (*As I type*) leave the reader to guess what they are about.

| mode | a text is translated |
| --- | --- |
| **Automatic** (the first) | a moment after the last edit |
| **Manual** | when **Translate** is pressed, or Ctrl/⌘+Enter in the SQL. Until then the FetchXML shown is the one of the text translated last: it is dimmed and marked *out of date*, and so is what the translation said of it |

**A translation the reader asked for is seen to have come**, however fast it is: in *Manual*, the time it came stands beside the mark of the result, and the result is lit a moment, fading; a new one lights it again. (In *Automatic* a translation follows every key, and lighting each would be noise.)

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

**The lines are picked and copied as files are picked in a file manager** (`LogList`, [Lists picked and copied](dmt_impl_ui.md#lists-picked-and-copied)): a click picks one (and goes to its place), Ctrl/⌘+click adds or takes away, Shift+click picks a range, Ctrl/⌘+A all; Ctrl/⌘+C or *Copy* of the head line copies what is picked (every line when none is), and the button at the end of a line that line alone. A line is copied as `[error] 126:1 (no rule yet) the reason`. The head line says how many there are of each level.

### The context of a conversion

**Everything a developer needs to see what the reader saw is one text** (`sql2fetchxml-context.js`, Markdown): when, the version of the backend, which conversion, which text (a playground, a query), the outcome, the database of the names, the options, every line the conversion said, the text as it was given, and what came of it (the statement a batch runs, the FetchXML, the steps of a program).

| | |
| --- | --- |
| *Copy context*, in the head line of what the conversion says (red after a failed conversion) | the context on the clipboard |
| the button beside it | the context saved as a file (`sql2fetchxml-context-{time}.md`) |
| **a conversion that failed** (the backend failed, or it answered errors) | the context is kept in [the messages](dmt_impl_message.md) of the workspace, as a note sent to the page of the text: at once when the reader asked for the conversion (*Manual*), else once the text has rested four seconds, since what is typed on the way to a statement fails at every key. The same text failing the same way is kept once. From the panel of the messages it is copied out again, and the log is emptied when it takes too much room |

## A C# program

The panel of the program shows it two ways, one or both at once, chosen by **Show** in its head ([Steps and files together](#steps-and-files-together)), beside how both stand, the options of the conversion and the button that saves the program (a folder a person picks in the app; a zip in a browser); the files can be shown in [a window of their own](#the-files-in-a-window-of-their-own):

```text
Steps   ◯ 1 Read answers ┄┄┄┄┄┄┄┄┄┐              the plan as a diagram: a row per step in the order they
        ◯ 2 Keep the rows of WHERE ▼              run, a step under the one whose rows it takes; the rows
        │                  ◯ 3 Read details       joined to them stand a column to the right, from their
        │                  ◯ 4 Group              read down to the join; a dashed line is a read taking
        ◯ 5 Join ◀─────────┘                      the keys of an earlier step
        ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        Step 3: Read details   [read]             the step chosen: where it comes from (T-SQL, line 16:
        T-SQL, line 16 · Batch.cs: Step03Read     the cursor goes there), where it stands in the program
        <fetch> … </fetch>                        (the file opens there), and its text: the FetchXML of a
                                                  read, the C# of any other step
Files   ▾ CourseSurveyAnswers    │ Batch.cs  The statement as steps …
            Batch.cs             │ // Step 6, join: …
          ▾ Query                │ private static List<Row> Step06Join(…)
              01-r.fetchxml      │
```

- **Where the steps stand and how the lines run is an arranger's**: `planDiagramBuild` says only the structure (the column of a step, which side of a step each line ends on) and applies the rows arranger of the framework (`diagramArrangerRows`, react-doc's `package/cloud-dev-vis/doc/card-diagram-arrange.md#the-rows-arranger`). Rows used again further down, in another column, run on a track of their own in the channel between two columns and come in at the mark of the step; a column stands as far from the one at its left as those tracks need, so no line runs along a step. The keys of a read leave from the line under the title, which names the rows they are of, and the rows of the column to the right arrive at the title: the two lines of a join do not lie on each other. No two lines of a plan lie on each other (the check of the framework, `routeOverlapListGet`, on the plans of the examples).
- **The diagram is the structure of the program**, built by `planDiagramBuild` from the plan the backend answered and drawn by the framework on **a canvas the reader pans and zooms**, as the landing page of the app is (`DiagramPan`: dragged to move, the wheel to zoom, the buttons of the framework at its bottom left). At its top right: *Go to the code*, and the camera back to all of the plan in sight. A new plan is fitted to the canvas once the canvas has its place, and a canvas that changes size fits it again; a column is as wide as its titles need, so a fit fills the room with words. Choosing a step marks it where it stands, opens its card and changes the detail under it, nothing else: the diagram is built once per plan.
- **Under the diagram, all that is said of the step chosen**: its title line, then the links to its code, what it does, and its text (the FetchXML of a read, the C# of any other step). The title line folds the rest away and opens it again (`s2f.csharp.isDetailShown`), so the canvas has the room when the reader wants it; the title line stays, saying which step is chosen.
- **A step, its T-SQL and its C# are one click apart**: every step knows its place in the text given (also inside the text of a variable of a batch) and the lines its method stands on in `Batch.cs`, so either is selected whole.
- The folder is the virtual one the backend answered (`fileList`): nothing is written until it is saved. A file says what it is beside its name.
- **The options are a dialog**, opened in the window the program is shown in: the name of the program (of a text with nothing kept; a query's program is called by the query), the SDK, how joins are read, and each column ending in `name` with what it was taken for, since only a person knows a guess is wrong ([Options](s2f_impl_tsql2csharp.md#options)). Applied, the program is written again; of a query they are said of the query.
- What cannot be converted is said as for a translation ([The hints](#the-hints)), with its own words: the mark *no rule yet*, the tag *no rule yet* on a line, and in place of the program *Valid T-SQL, with parts that have no rule yet*.

### The card of a step, and going to its code

A click on a step of the plan marks it and opens its **card** beside it, small on purpose: the title of the step, what it does in two lines at most, and **links to where its code is**: its place in the T-SQL, its method in `Batch.cs`, the FetchXML file of a read. No code is shown in a card: the code of the step chosen is shown in full under the diagram. The card stands at the right of its node, under it when there is no room there (never over the T-SQL at the left, where its place is selected), and follows the node while the canvas is moved. A click elsewhere, Escape or its × closes it.

Choosing a step also **goes to its code**, unless the switch *Go to the code* in the corner of the plan is off (remembered: `s2f.csharp.isFollow`): its place in the T-SQL and its method in `Batch.cs` are selected whole and scrolled to their top, the files shown beside the plan if they were not. The keyboard stays where it was: the places are shown, not typed into, and a selection is seen in an editor that has not the keyboard too.

### Steps and files together

*Show* is not a choice of one: **Steps**, **Files**, or both at once (`s2f.csharp.paneList`). Shown both, they stand side by side or one over the other, by the button beside them (`s2f.csharp.layout`), with the edge between them dragged (`s2f.csharp.paneRatio`). **That edge is the major one of the panel**: a bar thicker than the lines between the parts of a pane (6px of the color of the lines), side by side or one over the other, so the two areas read as the two halves of the program.

### The files in a window of their own

The files of the program can be shown in **a window of their own** (the button beside the name of their folder), to be read on another screen while the T-SQL and the steps stay in the main window (`Tsql2CsharpWindow.jsx`):

```text
main window                                                  its own window
┌ T-SQL [source] ┬ C# program ── Show (Steps ✓ Files ◌) [⤡] ┐     ┌ Files of the C# program ───────────┐
│ declare @sql … │ the steps, their cards, the detail        │     │ the folder, the file chosen        │
└────────────────┴───────────────────────────────────────────┘     └────────────────────────────────────┘
```

- **They are the same files, not a copy.** The window holds a part of the page of the main window (a portal of React), so it follows the T-SQL as it is typed there, and a step chosen in the main window selects its method there. Nothing passes between the two windows; the window is given what a part of the page needs: the styles of the page, its own cache of the styles of Material UI, and the popups of Material UI opened in it.
- **The main window keeps the T-SQL and the steps meanwhile**: *Files* of *Show* is greyed out, with a button beside it bringing them back. Closed (its own close, *Back to the main window*, or that button), the window lets the files go back where they stood. Leaving the page of the text does not close it; closing the main window does.
- The files of one program at a time have a window (`sqlStore.popoutKey`). Its size and place are remembered (`s2f.csharp.popupWindow`). In the app the window has the frame of the system (`electron/main.js` lets the page open it by its name, `dmt-csharp`); in a browser it is a popup of the page.
- **What may be drawn in another window listens there**: what follows the pointer or the keyboard, measures itself or opens a popup does it in the window of its element (`ownerDocument.defaultView`), never in the global `window` (`PanelSplit`, `FormDialog`, the files).

## The panes

The edges between the panes are dragged ([Resizable panes](dmt_impl_ui.md#resizable-panes)); what a reader gave them is remembered as entries of the shape of the app ([Remembered state](dmt_impl_config.md#remembered-state)):

| edge | what it changes | kept as |
| --- | --- | --- |
| between the SQL and the FetchXML | the part of the width each has: a proportion, so both follow the window | `s2f.textRatio` |
| between the T-SQL and the C# program | the same, kept apart: a program needs more room than a query | `s2f.csharp.textRatio` |
| in a program, between its steps and its files, both shown | the part each has, side by side or one over the other: the thick bar | `s2f.csharp.paneRatio` |
| in a program, between its plan and the step chosen | the height of what is said of the step, in pixels | `s2f.csharp.detailHeight` |
| in a program, between its folder and the file shown | the width of the folder, in pixels | `s2f.csharp.treeWidth` |
| between the two texts and what the translation says | the height of what the translation says, in pixels: the texts take the rest | `s2f.problemHeight` |
| between the side panel and the page | the width of the side panel, for every tool | `side.width` |

In a narrow window the two texts stand one over the other, and the same edge between them changes their heights.
