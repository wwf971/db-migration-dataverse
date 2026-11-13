<!-- The side panel of the app: what it draws, and the principles its drawing follows. Parent document: dmt_impl_ui.md -->

# The Side Panel: Design

The side panel is **the tree of every resource, with the one shown marked in it**. It is one still diagram of the card diagram framework (icon nodes, lines), built by `sideDiagramBuild(graph, path, width, collapsedSet, rootPath)` (`app/frontend/src/graph/side-diagram.js`) from the graph of the resources (`project/graph`) and from what its reader folded, drawn by `view/Side.jsx`. A click on a node goes to that resource. `width` is the width the reader gave the panel (`uiState` `side.width`, dragged at its right edge: [Resizable panes](dmt_impl_ui.md#resizable-panes)); the tree is the same at any width, only the right ends of its rows and the dashed lines along the right edge follow it. `rootPath` is the root of the tree drawn: the landing page of [the tool shown](dmt_impl_ui.md#the-tools) (`/`, or `/sql2fetchxml` for the queries kept), so every tool has the same panel over its own resources.

```text
◯ Overview
⊟╲◯ API systems                    the first level: the kinds, each folded or open
│   ├─◯ Dataverse Web API ◂┄┄┄┄┄┐
│   └─◯ Local database          ┆
⊟╲◯ Connections                 ┆
│   ├─◯ Instances               ┆  a kind made of two sorts: its instances, and the kind under it
│   │   ├─◯ aa ◂┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┤
│   │   └─◯ account 1           ┆
│   └─◯ Pools                   ┆
│       └─◯ accounts            ┆
⊟╲◯ Databases                   ┆
│   └─◉ bb ┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┘  the one shown, and dashed lines to what it uses and what uses it
│       ├─◯ Scan: every table
│       └─◯ my canvas
├─◯ Migration schema
⊞─◯ Plans
⊟╲◯ Executions
```

## Principles

**1. Structural stability: going anywhere moves the mark, never the tree.** A reader finds a thing where it was. What the panel draws is a function of two things only, and neither is the resource shown:

| what | depends on | changes when |
| --- | --- | --- |
| the nodes, their order, their places, the lines of the tree | the resources there are, and what the reader folded | a resource is made, removed or renamed; a kind is folded or opened |
| the mark, the dashed lines, the words under the names they join | the resource shown | the reader goes somewhere |

A resource, a kind, the overview: each is the same tree with another node marked. No node appears, leaves or moves because of what is shown. This is the first thing to keep when the panel is changed, and the reason it is a whole tree: any panel drawing only what is around the one shown has to change when the reader moves.

**2. No line depends on who is shown.** Every place is computed from the level and the row of a node. The mark of the one shown is larger; its node is moved left by half the difference, so its center stays fixed. A branch's diagonal continues to that center, beneath the circle, rather than turning horizontally at the circle's bounding box. This static tree uses a point endpoint for that center, independent of the focus size. The diagram is drawn from what lies farthest left, which is the larger mark when the overview is shown. The app host uses the origin from `DiagramStatic.onSize` when provided, otherwise reads the rendered world's translation for older react-doc checkouts; folds are never placed from the corner of the block or from undefined coordinates.

**3. It is a tree, read downward.** The overview; under it the kinds, in the order a migration goes through them (API systems, connections, databases, the migration schema, plans, executions); under a kind its resources, in the order they were made; under a resource what it holds (a database its canvases, an execution its plan and its verifications). A child stands one step to the right of its parent, on a line going down from the mark of the parent and into its own on a slant; the lines of one parent share the way down.

**4. A kind made of two sorts says so.** Connections hold connections and pools, which are made of connections: under *Connections* stand **Instances** (the connections) and **Pools** (the kind under it, `parent` in the graph), each with its own. Any kind with a kind under it is drawn so.

**5. The first level folds.** Every item directly under Overview has a small square control on the trunk; it is disabled when the item has nothing to fold. Its middle is the fork: the point where the slant into the kind leaves the trunk (`⊟╲◯`), so the slant leaves the button through its corner. The kinds stand farther right than a step (`KIND_X`), so the slant is seen between the button and the mark, and the first kind stands a little lower (`ROOT_GAP`), so its button is clear of the overview's mark; what is folded is remembered (`dmt.side.collapsed`). Folding is the reader's, never the panel's: going to a resource of a folded kind does not open it. The folded kind then **stands in** for what it holds: it carries the mark when the one shown is inside it, and a dashed line to something inside it ends on it.

**6. Uses are drawn for the one shown alone**, as dashed lines along the right edge of the panel, the arrow at what is used: from the one shown to each resource it uses, and from each resource using it. Every use of the graph that touches it is drawn, one of many of a kind too: a pool shown sends a line to each of its connections, and a connection shown receives one from each pool holding it, beside the one from its database. Under the name of the other end stands how it is joined (reached through, speaks, account), in the place of what the node says otherwise. The lines of the one shown share that edge, as [the rule of lines](../../../react-doc/package/cloud-dev-vis/doc/card-diagram-usage.md#no-lines-on-top-of-each-other) lets lines of one endpoint do. A kind shown, or the overview, has none.

**7. Lines are horizontal, vertical, or at 45°**, and never lie on each other unless they share an end. A branch of the tree goes down from the mark of the parent and enters the mark of the child on a slant of 45°, a kind's from the middle of its fold; the dashed lines of the uses turn at right angles.

**8. Every node has one height and reserves space to the same right edge**, whatever its level. Dashed relationships use the framework's measured `text` anchor, just beyond the rendered text, not the full node box, at the height of the title rather than of the title and the line under it (`titleOffsetOf`, `titleRiseOf` of `graph-diagram.js`, from the line heights of the icon node); their shared trunk remains at the panel edge and meets each end at that height. This changes no tree positions or fold geometry. Nothing is cut out of the tree ("n more"): the panel uses its height and scrolls, and the one shown is brought into sight when it is out of it.

**9. An example is marked under its name**, not after it (`isBadgeUnder` of the icon node), so a node keeps its width for its name; the mark itself is the one of everywhere else ([Example resources](dmt_impl_ui.md#example-resources)).

## What is drawn

| node | id | says |
| --- | --- | --- |
| the overview | `r:/` | its name |
| a kind | `r:/{kind}` | its name and how many it has; the migration schema, which is one resource, stands at the first level itself |
| the instances of a kind made of two sorts | `instance:/{kind}` | *Instances*; it opens the list of the kind |
| a resource, what it holds | `r:{path}` | its name; under it what the graph says of it (`text`), or how it is joined to the one shown |

| line | drawn |
| --- | --- |
| a parent → a child | down from the mark of the parent, into the mark of the child on a slant of 45° (`branch`); from the overview to a kind, out of the middle of its fold |
| a use | dashed, from just beyond the user's text at the height of its title, along the panel edge, to just beyond the used resource's text at the height of its title, an arrow there |

`sideDiagramBuild` answers the diagram and `toggleList` (`{ path, x, y, isCollapsed, isDisabled }`: where the fold of each kind stands in the diagram); `Side.jsx` draws the folds as buttons of its own over the diagram, since a node of the diagram goes to its resource when it is clicked.

## Showing and hiding

The panel is hidden from its own button (top right, `«`) or the header; hidden, a narrow strip keeps a `»` button to bring it back. A window narrower than 960px (`NARROW_QUERY` of `store.js`) starts with the panel hidden; opened there, the panel lies over the page with a dimmed backdrop instead of narrowing it, and goes again on a click of the backdrop, Escape, or going to a resource from it. Only a wide window remembers whether the panel was shown (`dmt.side`); becoming narrow hides it, becoming wide again restores that choice.

## Changing it

- A new kind of resource is in the panel once it is in the graph ([The resources as a graph](dmt_impl_project.md#the-resources-as-a-graph)); give it a place in `KIND_ORDER`. A kind standing under another says so by its `parent` there, and a kind holding both resources of its own and kinds under it (connections with pools, queries with groups) names the row of its own ones by `labelOwn` (*Instances* without one).
- Before a change, ask what a reader sees when going from one node to another: if anything but the mark, the dashed lines and the words under the names they join moves, the change breaks the first principle.
- Check it in a browser on a pool, on one of its connections and on the kind of pools; on a database and one of its canvases; on the overview; and with a kind folded that holds the one shown. The trees must be the same.
- **Look at the folds and the branches** in screenshots (Playwright, a device scale of 3, the top of the panel), with the overview shown and with a kind or a resource shown, and with kinds folded and open, after every change of the panel, of `DiagramStatic` or of the icon node:
  - each fold's middle is on the trunk, exactly at the fork of its kind: where the slant into the kind leaves the trunk (principle 5). Compare the middle of each fold (its bounding box) with the corner of the branch in the svg (`M x,y L x,fork L …`), both in the coordinates of the page: they must agree to the pixel;
  - every branch is at 45° from its fork to the edge of the mark, the one into the larger mark of the one shown too, and the slant leaves the fold through its corner;
  - the first fold stands clear of the overview's mark and of its ring.

  The folds are not part of the diagram, so nothing keeps them on the fork but this check: the diagram is drawn from what lies farthest left, which moves with the larger mark of the one shown, and a fold placed from the corner of the block instead of from the origin of the diagram (`onSize`) stands 3px off while the overview is shown.
