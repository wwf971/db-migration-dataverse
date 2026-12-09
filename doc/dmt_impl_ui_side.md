<!-- The side panel of the app: what it draws, and the principles its drawing follows. Parent document: dmt_impl_ui.md -->

# The Side Panel: Design

The side panel is **the tree of every resource, with the one shown marked in it**. It is drawn by the general `IconTree` ([Icon trees](dmt_impl_ui.md#icon-trees)): `view/Side.jsx` hands it the items built from the graph of the resources (`project/graph`) by `sideItemListBuild(graph, rootPath)` (`app/frontend/src/graph/side-diagram.js`), what the reader folded, and the one shown. What is of the resources stays in `side-diagram.js`: which items there are and which fold, how a node is drawn (`sideNodeOf`), the dashed lines of the one shown (`sideRelationFinish`). A click on a node goes to that resource. The width is the one the reader gave the panel (`uiState` `side.width`, dragged at its right edge: [Resizable panes](dmt_impl_ui.md#resizable-panes)), never less than 280px (`SIDE_WIDTH_MIN` of `view/Side.jsx`, the `min` of the entry), so a name under a kind keeps some words beside the lane of the dashed lines; the tree is drawn as wide as the panel really leaves it (measured: less its padding and a classic scrollbar, or the panel lying over a narrow window), never as the width remembered, which would put the trunk of the lines out of sight. The tree is the same at any width, only the right ends of its rows and the dashed lines along the right edge follow it. `rootPath` is the root of the tree drawn: the landing page of [the tool shown](dmt_impl_ui.md#the-tools) (`/`, or `/sql2fetchxml` for the queries kept), so every tool has the same panel over its own resources.

```text
◯ Overview
⊟──◯ API systems                   the first level: the kinds, each folded or open, an icon node each
│   ├─· Dataverse Web API ◂┄┄┄┄┐   under a kind, compact rows: a small mark, the words on one line
│   └─· Local database         ┆
⊟──◯ Connections                ┆
│   ├─· Instances              ┆  a kind made of two sorts: its instances, and the kind under it
│   │   ├─· aa ◂┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┤
│   │   └─· account 1          ┆
│   └─· Pools                  ┆
│       └─· accounts           ┆
⊟──◯ Databases                 ┆
│   └─● bb EXAMPLE 2 tables ┄┄┄┘  the one shown, and dashed lines to what it uses and what uses it,
│       ├─· Scan: every table      along a lane at the right no row reaches into
│       └─· my canvas
⊞──◯ Migration plans
⊟──◯ Migration executions
•──◯ Migration execution reports   a dot: it holds nothing, so there is nothing to fold
```

## Principles

**1. Structural stability: going anywhere moves the mark, never the tree.** A reader finds a thing where it was. What the panel draws is a function of two things only, and neither is the resource shown:

| what | depends on | changes when |
| --- | --- | --- |
| the nodes, their order, their places, the lines of the tree | the resources there are, and what the reader folded | a resource is made, removed or renamed; a kind is folded or opened |
| the mark, the dashed lines, the words under the names they join | the resource shown | the reader goes somewhere |

A resource, a kind, the overview: each is the same tree with another node marked. No node appears, leaves or moves because of what is shown. This is the first thing to keep when the panel is changed, and the reason it is a whole tree: any panel drawing only what is around the one shown has to change when the reader moves.

**2. No line depends on who is shown.** Every place is computed from the level and the row of a node. The mark of the one shown is larger; its node is moved left by half the difference, so its center stays fixed. A branch ends at that center, beneath the circle, with a point endpoint, so it is the same whatever the size of the mark. **The drawing has a frame of its own, from the layout** (`iconTreeFrameOf`: its top left corner is the farthest left a node of the one shown can reach, `-focusShift`, whichever is shown), given to the still diagram (`frame` of `DiagramStatic`), so the larger mark of the root shown moves nothing: drawn from what lies farthest left, the whole tree moved right by a few pixels whenever the overview was shown. The folds and the slots are placed from the origin `DiagramStatic.onSize` gives, never from the corner of the block. The same holds in every tool, since every side panel is this IconTree; the landing pages are canvases with a camera, which a mark does not move.

**3. It is a tree, read downward.** The overview; under it the kinds, in the order a migration goes through them (API systems, connections, databases, migration plans, migration executions, migration execution reports, diagrams); under a kind its resources, in the order they were made, without the example when the config hides it (`store.graphToolShown`, the graph of the tool shown); under a resource what it holds (a database its canvases). A child stands one step to the right of its parent, on a line going down from the mark of the parent and into its own horizontally; the lines of one parent share the way down. The step is wider for children of which one has a fold or a dot, so the branch is seen past it.

**3b. What stands under a kind is a file tree, or icon nodes: the reader's choice** ([What stands under a kind](#what-stands-under-a-kind)). The kinds and the overview are icon nodes either way; the tree is the same tree in both, only drawn otherwise.

**4. A kind made of two sorts says so.** Connections hold connections and pools, which are made of connections: under *Connections* stand two trees, **Accounts** (the connections) and **Pools** (each pool a folder of the accounts it holds) ([The trees of the connections](#the-trees-of-the-connections)). Any other kind with a kind under it shows *Instances* and the kind under it (`parent` in the graph), each with its own.

**5. What folds is said by the panel, not by the tree.** Every kind (an item directly under Overview) has a small square control on the trunk, its middle on the fork where its branch leaves the trunk (one that holds nothing has a dot there: principle 10); so does the tree of a kind (*Queries*: [The tree of a kind](#the-tree-of-a-kind)). Nothing else folds: the overview says so for everything under it (`isDescendantFoldable: false`), and the kinds and the trees of kinds say otherwise for themselves (`isFoldable: true`), which wins ([Icon trees](dmt_impl_ui.md#icon-trees) has the order). What is folded is remembered (`side.foldedList`: a resource by its path, the tree of a kind as `tree:{path}`). Folding is the reader's: going to a resource inside something folded does not open it, and the panel folds nothing the reader opened. **What appears new starts folded**, and only that: a folder of a tree that was not there when the tree was drawn last (a resource holding something, made or added with an example, in a file tree; a pool; a kind or a tree of a kind) is folded as it appears, unless it holds the one shown, so an example added does not unfold its databases with their scans, its check plan with its 60 tables; what the reader opened or folded before stays so. Each tree keeps what it showed last (`knownIdList` of TreeView and IconTree), by workspace and tree (`{workspace id}:{scope}`, the workspace the graph drawn was read of, `store.graphWorkspaceId`: the input mode's workspace has the same kinds): `side.knownList` by tool, `side.file.knownList` by kind, `side.pool.knownList`. A tree that kept nothing yet takes what is there as it is; the panel reads that off the graph of every tool when it is drawn (`sideKnownSeedOf` of `side-diagram.js`), so a kind holding nothing, a kind folded and a tool not shown have theirs before their tree is drawn. In the style of icon nodes what stands under a kind has no fold, so there only the trees of a kind (*Pools*) fold what appears new. The folded item then **stands in** for what it holds: it carries the mark when the one shown is inside it, and a dashed line to something inside it ends on it.

**6. Uses are drawn for the one shown alone**, as dashed lines along the right edge of the panel, the arrow at what is used: from the one shown to each resource it uses, and from each resource using it. Every use of the graph that touches it is drawn, one of many of a kind too: a pool shown sends a line to each of its connections, and a connection shown receives one from each pool holding it, beside the one from its database. Under the name of the other end stands how it is joined (reached through, speaks, account), in the place of what the node says otherwise. The lines of the one shown share that edge, as the rule of lines lets lines of one endpoint do (`@react-doc/.../card-diagram-usage.md#no-lines-on-top-of-each-other`). A kind shown, or the overview, has none.

**7. Lines are horizontal or vertical**, and never lie on each other unless they share an end. A branch of the tree goes down from the mark of the parent and enters the mark of the child horizontally (the IconTree can draw slants of 45° instead, `isSlant`; the panel does not, `SIDE_IS_SLANT`); the dashed lines of the uses turn at right angles.

**8. Every node of a level has one height, and every node and row stops at the same right edge, short of the lane of the dashed lines**, whatever its level. A kind and the overview are icon nodes (36px); what stands under a kind is a row of a file tree (28px, the default style), or, in the style of icon nodes, a compact row (`isCompact` of the icon node and of the IconTree: a mark of 18px, its words on one line, 26px and a gap of 2, the same pitch), so a long list of resources takes little height ([What stands under a kind](#what-stands-under-a-kind), [Icon trees](dmt_impl_ui.md#icon-trees)). **The right of the panel is a lane of the dashed lines** (`SIDE_LANE`: the anchor of the words, `TEXT_ANCHOR_GAP` after them, then a stretch long enough for the arrow, then the trunk, 4px from the edge): no node and no row of a tree reaches into it, so a line leaving words that fill their row still runs left of the trunk and its arrow points at the words, at any width. Dashed relationships meet a node at its words ([a principle of the app](dmt_core_principle.md#the-app): a line meets an item at its words): the framework's measured `text` anchor, just beyond the rendered text, not the full node box, at the height of the title rather than of the title and the line under it (`titleOffsetOf`, `titleRiseOf` of `graph-diagram.js`, from the line heights of the icon node); their shared trunk remains at the panel edge and meets each end at that height. This changes no tree positions or fold geometry. **Nothing of a row stands in the way of a line** ([a principle of the app](dmt_core_principle.md#the-app)): in the trees of a kind what a row says (a count, how it is joined) stands right after its name, the buttons of a head (search, make one) right after its title, the line leaving after them, and the `⋯` of a row hovered stands over the end of the row instead of taking room of its words (`isRightClear` of TreeView: [Trees](dmt_impl_ui.md#trees)). A name too long for its row ends in an ellipsis; what is said after it gives way first, the mark of an example keeps its room, and no word lies over another. Nothing is cut out of the tree ("n more"): the panel uses its height and scrolls, and the one shown is brought into sight when it is out of it.

**9. An example is marked by its name**: under the name of an icon node (a kind; `isBadgeUnder`), right after the name of a compact row and of a row of a tree, before what the row says, which gives way to it; the mark itself is the one of everywhere else ([Example resources](dmt_impl_ui.md#example-resources)).

**10. What cannot be folded does not look as if it could.** A control is drawn only where it does something: an item with nothing under it (a kind with no resource, a page of a tool) has no fold, and nothing shaped like one, neither a box nor a `+` greyed out, which reads as *folded* and invites a click that does nothing. Its fork is marked by a small dot, smaller than a fold and round, in the color of the lines, so the trunk still shows where the item hangs. An item gains its fold when something comes under it, and loses it when the last thing goes. This holds for every fold of the panel, of either tool, and for any fold a panel of the app adds later.

## What stands under a kind

**The resources of a kind and what they hold are drawn in one of two styles**, chosen by the switch at the right of the overview's row (two icons, left of the button hiding the panel; it scrolls with the tree, in the one row no dashed line reaches), and remembered (`uiState` `side.kindStyle`):

```text
file (the default, the compact style)        icon
⊟──◯ Databases                               ⊟──◯ Databases
     ⌄ ◫ M1 Legacy EXAMPLE 36 tables         │   ├─· M1 Legacy EXAMPLE 36 tables
         ⎔ Scan: every table EXAMPLE         │   │   ├─· Scan: every table EXAMPLE
       ◫ bb 894 tables ◂┄┄┄┄┄┄┐              │   └─· bb 894 tables ◂┄┄┄┄┄┄┐
```

- **file**: a file tree (`view/SideFileTree.jsx`, the general `TreeView` without a head, `isRightClear`), filling one slot of the IconTree straight under the kind (`files:{kind}`, `slot.isBranchless`: no branch comes to it, so it has no fork and no fold, and folds with its kind). Its rows are the resources of the kind in the order of the graph, what each holds under it (a resource holding something is a folder of it: its name opens its page, its arrow folds it, `side.file.foldedList`, one list for every kind, each tree applying only what it changed to it; a folder that appears new starts folded, principle 5), then each kind under the kind as a folder of its resources (`sideFileRowListOf` of `side-diagram.js`). Each row has the icon of its kind in its tone (`ResourceIcon` `isPlain`), its name, the mark of an example and what it says, as the rows of *Accounts*; a name is changed in place where the resource can be renamed. **It is what the panel calls compact**, as in every tree of the app: the style of a file manager.
- **icon**: compact icon nodes joined by lines (`isCompact`), a level one step right of its parent ([principle 8](#principles)).
- The first principle holds in both: the style is the reader's, never a function of the one shown; going somewhere moves the mark (a row of a file tree, or the folded folder holding it) and the dashed lines. A dashed line ends at the words of a row (`layout.anchorById` by the path of the resource), at the folder folded that holds it, or at the kind folded; a row says how it is joined after its name (`sideRelationNoteOf`, by its path). The trees of a kind (*Queries*, *Accounts*, *Pools*) are the same in both styles.

## The tree of a kind

**A kind may hold a tree of its own beside its resources**: things a person keeps in folders and puts in order, which a diagram of marks and lines draws badly (many of them, renamed and moved all the time). The queries and the groups of a conversion are one ([s2f_impl_ui.md](s2f_impl_ui.md#the-tree-of-a-conversion)), the T-SQL texts with their versions another. Such a kind says so in the graph (`hasTree`), and what stands in its tree says `isTree`:

```text
⊟──◯ SQL to FetchXML
│   ├──◯ Playground            the resources of the kind, as marks
│   ⊟──🗀 Queries   🔍 ＋ 🗀     ┐ its tree: an item of the IconTree like a resource (a slot), with a
│        ⌄ 🗀 Checks           │ branch into the folder of its head and a fold on its fork; filled
│            🗋 Accounts by owner │ by a general TreeView, given by the kind (view/side-tree.js)
⊟──◯ T-SQL to C#               ┘ the next kind stands under it
```

- **The tree is a slot of the IconTree**: the item `tree:{kind}`, last under the kind, which the IconTree keeps room for (as high as what fills it is, measured) and fills with the TreeView of the kind (`SIDE_TREE_BY_KIND`, by the kind of the node: the panel knows no tool). What is `isTree` is no item of the IconTree.
- **Its head is a folder** (`isHeadFolder` of TreeView): *Queries* with a folder for its mark, standing where the mark of a node would, the branch stopping at its edge. It folds on its fork, like any item, and by a click on the head; folded, only the head is left, marked when the query shown is inside.
- **The first principle holds**: what the tree shows is a function of the things there are and of what the reader folded or searched, never of the one shown, which is only marked in it. Going to a query moves the mark from a node of the diagram to a row of the tree and back; no node, no row and no line moves. A kind folded hides its tree with its resources and stands in for what is shown inside it, as for any resource.
- A kind with a tree folds even when it holds nothing but its playground: its tree is there to make the first thing in.
- **A row of a tree is an end of the dashed lines like a node** (cross-entry lines: a query in the tree of a conversion to the version of a T-SQL text it takes its text from, in the tree of another kind). The IconTree measures where the rows of its slots are, as anchors (`layout.anchorById`: the end of the words of a row, marked by TreeView with `data-tree-anchor`, and the middle of its row; the head of a slot by the id of the slot), once a slot is laid out and again when what it holds changes; `sideRelationFinish` ends a line there, at the same right edge as every other line. **What is folded stands in, nearest first**: a folder folded (a group, a text folded on its versions) for what it holds, the head of the tree for a tree folded, the kind for a kind folded. The row at the other end says how it is joined right after its name, in the place of what it says otherwise (`sideRelationNoteOf`, drawn by `noteOf` of TreeView), so the line never runs through words; of a T-SQL text shown, each version a line reaches says *in use*. A line is drawn from the one shown alone, and only to what touches it, as for nodes; a T-SQL text shown touches what uses its versions.

## The trees of the connections

**The connections are accounts, and are listed as a file manager lists files** (`view/ConnectionTree.jsx`), two trees under *Connections*, each a slot of the IconTree (the kind and the kind under it both say `hasTree`; a connection, the collection of the pools and a pool say `isTree`, with their keys `connection:{id}`, `pool:{id}`):

```text
⊟──◯ Connections
│   ⊟──🗀 Accounts   🔍 ＋            every connection, in the order a person gives them (dragged: its rank,
│        ⏻ aa                         connection/move), the mark of an example after its name
│        ⏻ Example account 1 EXAMPLE ◂┄┐ the same account
│   ⊟──🗀 Pools      🔍 ＋              ┆
│        ⌄ ⧉ Example accounts EXAMPLE 4 ┆ each pool a folder of the accounts it holds, in its own order
│            ⏻ Example account 1 ┄┄┄┄┄┄┘ (dragged inside the pool: pool/update); chosen here, it stays marked
│            ⏻ Example account 2         here, and a line joins it to its row in Accounts
```

- **An account under a pool is the same connection**: a click opens its page. The row a reader chose last is remembered for the page it opened (`store.sideRowChosen`: `pool:{pool}/{connection}`), so while that page is shown **the row under the pool is the one marked**, the dashed lines of the connection leave from it (none to the pool it stands in), and one more joins it to the row of the account in *Accounts*, which says *the same account* (`sideMemberRowOf`, `sideRelationFinish`). Chosen in *Accounts*, its row there is marked, as any resource.
- **Accounts folded**: the line ends at the head *Accounts*, which stands in for every account, as a folded folder stands in for what it holds; a pool folded stands in for its accounts.
- What a menu of a row does: an account opens; an account under a pool is taken out of it; a pool gets accounts made for it (*Add accounts…*). The head of each tree makes one (a connection, a pool).

## What is drawn

| node | id | says |
| --- | --- | --- |
| the overview | `/` | its name |
| a kind | `/{kind}` | its name and how many it has |
| the instances of a kind made of two sorts | `instance:/{kind}` | *Instances*; it opens the list of the kind |
| the tree of a kind | `tree:/{kind}` | a slot: the TreeView of the kind, its head *Queries* |
| a resource, what it holds | `{path}` | its name; under it what the graph says of it (`text`), or how it is joined to the one shown |

| line | drawn |
| --- | --- |
| a parent → a child | down from the mark of the parent, into the mark of the child horizontally (`branch:{id}`); into the tree of a kind, to the edge of the folder of its head |
| a use | dashed, from just beyond the user's text at the height of its title, along the panel edge, to just beyond the used resource's text at the height of its title, an arrow there; to a row of a tree, from just beyond its words (its name and its note) at the middle of its row |

`sideDiagramBuild(graph, path, width, foldedIdList, rootPath, slotHeightById, anchorById)` builds the whole panel without React (for tests): `{ diagram, layout }` of `iconTreeBuild`, where `layout.foldList` says where each fold stands (`{ id, x, y, isFolded, isDot }`) and `layout.slotList` where the tree of each kind is laid. The folds are buttons of the IconTree over the diagram, since a node of the diagram goes to its resource when it is clicked, and a dot where there is nothing to fold (principle 10).

## Showing and hiding

The panel is hidden from its own button (top right, `«`) or the header; hidden, a narrow strip keeps a `»` button to bring it back. A window narrower than 960px (`NARROW_QUERY` of `store.js`) starts with the panel hidden; opened there, the panel lies over the page with a dimmed backdrop instead of narrowing it, and goes again on a click of the backdrop, Escape, or going to a resource from it. Only a wide window remembers whether the panel was shown (`dmt.side`); becoming narrow hides it, becoming wide again restores that choice.

## Changing it

- A new kind of resource is in the panel once it is in the graph ([The resources as a graph](dmt_impl_project.md#the-resources-as-a-graph)); give it a place in `KIND_ORDER`. A kind standing under another says so by its `parent` there, and a kind holding both resources of its own and kinds under it (connections with pools, queries with groups) names the row of its own ones by `labelOwn` (*Instances* without one).
- Before a change, ask what a reader sees when going from one node to another: if anything but the mark, the dashed lines and the words under the names they join moves, the change breaks the first principle.
- Check it in a browser on a pool, on one of its connections and on the kind of pools; on a database and one of its canvases; on the overview; and with a kind folded that holds the one shown. The trees must be the same.
- **Look at the folds and the branches** in screenshots (Playwright, a device scale of 3, the top of the panel), with the overview shown and with a kind or a resource shown, and with kinds folded and open, after every change of the panel, of `DiagramStatic` or of the icon node:
  - each fold's middle is on the trunk, exactly at the fork of its item: where its branch leaves the trunk (principle 5). Compare the middle of each fold (its bounding box) with the corner of the branch in the svg (`M x,y L x,fork L …`), both in the coordinates of the page: they must agree to the pixel;
  - every branch is horizontal from its fork to the mark, the one into the larger mark of the one shown too, and into the tree of a kind it stops at the edge of the folder of *Queries*;
  - the first fold stands clear of the overview's mark and of its ring;
  - an item with nothing under it has a dot on its fork, not a box (principle 10), its middle on the fork as a fold's is;
  - at the least width (280px) and at the default, with a resource shown whose lines reach rows of long names (an account of a pool, a database with its API system): every arrow points left, at the words it ends at, past their end; no line runs through a word, a count or a button; no word lies over another (principle 8).

  The folds are not part of the diagram, so nothing keeps them on the fork but this check: the diagram is drawn from what lies farthest left, which moves with the larger mark of the one shown, and a fold placed from the corner of the block instead of from the origin of the diagram (`onSize`) stands 3px off while the overview is shown.
