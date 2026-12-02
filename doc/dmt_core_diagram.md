<!-- Diagrams: explanatory card diagrams, held or imported, attached to any resource. Parent document: dmt_core.md -->

# Diagram

A **diagram** (`/diagram/{id}`) is an explanation drawn with react-doc's card diagram framework: one diagram, scenes of the flexible switch, an animation, or the scenes a migration object of cloud-dev-vis generates. It is a resource of its own, and **any resource may have diagrams attached** to it, as an explanation: a database, a migration plan, an execution. A diagram is never needed: nothing reads it but a person.

```text
/mig-plan/abc    ◀── explains ── diagram "how a row is found"      held: the diagram is its data
/mig-plan/def    ◀── explains ── diagram "verification flow"  ◀── imported: source "doc page of the project"
                                 diagram "post-processing"    ◀──           (one source, several diagrams)
```

## Its items

| kind | key | holds |
| --- | --- | --- |
| `diagram` | `{id}` | `{ name, description, attachList: [resource path], format, data, import?, rank? }` |
| `diagram-source` | `{id}` | an external place diagrams are imported from: `{ name, kind: doc-page \| file, path, status, timeChecked, rank? }` |

The diagrams, and the places they are imported from, stand in the order a person drags them into on the page *Diagrams*, those of each data folder among themselves (`rank`, written in place, never a version of the diagram; absent until it is first moved: [The order of a list](dmt_core.md#the-order-of-a-list)).

**`format`** says how `data` is drawn, each by the component of cloud-dev-vis that draws it in a doc page:

| format | data | drawn as |
| --- | --- | --- |
| `card-diagram` | `{ nodes, connections, defaults? }` | one diagram, panned and zoomed |
| `card-diagram-switch` | `{ version, sceneList }` | scenes by path, with the path bar |
| `card-diagram-animation` | the source of an animation block | the animation with its controls |
| `migration-scenes` | `{ category, itemList }`: the items of a migration object of cloud-dev-vis | the scenes cloud-dev-vis generates from them (`migrationProviderBuild`) |

A **held** diagram (no `import`) is its own data, made in the app or pasted. An **imported** one keeps the last content it took as its data (a snapshot), so it is drawn whatever became of its source.

## Importing

```yaml
import:
  source: s1                          # a diagram-source of the workspace
  locator: { document: overview.md, block: 3, title: 検証の流れ }   # a block of a document
         | { object: frontend:w5k6yqs13fx, category: example }       # a migration object of the doc page
         | { file: diagrams/flow.yaml }                               # a file under a folder source
  hash: …, timeImported: …            # what the data was taken from
  status: found | changed | missing | not-found
  timeChecked: …
```

- **A source is named once, and gives many diagrams.** A doc page is a source; several of its blocks and objects are several diagrams naming it. Its `path` is **relative to the folder of the workspace** (what travels with it) or absolute (what stays on one machine); moving the doc page is changing one path.
- **What inside a source is a diagram is said by a locator.** `diagram/source/scan` lists what a source offers: every block of a document whose component draws a card diagram (`CardDiagram`, `DiagramER`, `CardDiagramSwitch`, `DiagramERSwitch`, `CardDiagramAnimation`: a `<!--renderComp=…-->` line before a code block), as `{ document, block }` (the block counted among those of the document, its `title` kept to find it again when blocks move), and every frontend object of a migration type of cloud-dev-vis (`db-migration.project`, `db-migration.project-real`) per category. A person picks; each pick is a diagram.
- **Missing is a state, not an error.** Looking at a diagram checks its source without changing it: `found` (the same as taken), `changed` (the source has another content: *Update* takes it), `missing` (the source path is gone: the doc page moved, another machine), `not-found` (the source is there, the block or object is not). A diagram whose source is missing or lacks it is drawn from what it took, with a line saying since when and from where, and offers **Relink** (another path for the source, which every diagram of that source follows; another locator for this one) and **Keep as held** (the import dropped, the snapshot its own data from then on).
- What is taken is the text of the block as written; an animation block naming files of its doc page (`cards.yaml`, `scene-*.yaml`) is taken without them for now ([TODO](dmt_impl_TODO.md#core-model)).

## Attached

`attachList` lists the paths of the resources the diagram explains; the diagram stands under each in the side panel's sense of "what it holds" only on their pages, folded, under **Diagrams**: *Attach a diagram…* there makes or chooses one. The graph has an edge `explains` from the diagram to each.

## The apis

`diagram/list`, `diagram/get { id }` (with the state of its import, checked now), `diagram/create { name, format, data, attachList? }`, `diagram/update { id, name?, description?, data? }`, `diagram/remove`, `diagram/move { id, before?, after? }` (its place among the diagrams), `diagram/attach { id, path }`, `diagram/detach { id, path }`, `diagram/source/list`, `diagram/source/create { path, name? }`, `diagram/source/update { id, path?, name? }` (relink), `diagram/source/move { id, before?, after? }`, `diagram/source/scan { id }`, `diagram/import { source, locatorList, attachList? }`, `diagram/import/refresh { id }`, `diagram/import/locate { id, locator }`, `diagram/import/drop { id }` (keep as held). Implementation: `backend/dmt/mig/diagram.py`.
