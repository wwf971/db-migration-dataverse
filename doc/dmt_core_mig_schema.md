<!-- The migration schema: what should happen between a source and a target database, on frozen readings of both. Parent document: dmt_core.md -->

# Migration Schema

A **migration schema** (`/mig-schema/{id}`) says what should happen to the data of one database (its **source**) going into another (its **target**): which tables and option sets of the source are of concern, which table of the target each goes to, how every column is processed, how every option set maps. It is made **from two database instances**, which may be the same one, and **freezes** what was read of both: the schema is built on readings, never on the databases as they are now.

```text
database legacy ──reading (canvas @v, option sets @v)──┐
                                                       ├─ freeze ─▶ mig-schema
database cloud  ──reading (canvas @v, option sets @v)──┘              frozen source, frozen target
                                                                      table maps: source table → target table
                                                                        columns: copy | choice | const | skip | undecided
                                                                      option set maps: value → value
```

Source and target are **the schema's words**, not properties of the databases: a database is migrated from by one schema and to by another, or both by one (a migration inside one database).

## Its items

All in the workspace object, in the partition of its source database ([dmt_core.md](dmt_core.md#where-it-is-kept)):

| kind | key | what it holds |
| --- | --- | --- |
| `mig-schema` | `{id}` | `{ name, description, source: { database }, target: { database }, note }` |
| `mig-schema-frozen` | `{id}.frozen.source`, `{id}.frozen.target` | what was read of one side, copied: [Frozen readings](#frozen-readings) |
| `mig-table-map` | `{id}.table.{source table}` | one source table of concern: its target, how its rows are found, how each column is processed ([Table maps](#table-maps)) |
| `mig-choice-map` | `{id}.choice.{map}` | one option set of the source mapped to one of the target ([Option set maps](#option-set-maps)) |

Each is versioned as any item: every change is a version, so what a plan was derived from is named exactly (item and version).

## Frozen readings

```text
{ format: dmt.mig-frozen/1, side, database, time,
  readingList: [{ item: {db}.canvas.{c} | {db}.choice-list, versionId, timeRead, action?, scan? }],
  tableList:   the tables of concern in the neutral form (dmt_core_database.md#readings), each with
               from: { item, versionId, timeRead }
  choiceList:  the option sets their columns use, and those a map names; each with from
  relationshipManyToManyList }
```

- **What a side freezes**: on the source, the tables of concern and the tables they look up; on the target, the tables mapped to and those they look up; on both, the option sets their columns use. Not the whole reading: a schema holds what it is about.
- **Where it is read from**: a canvas made by a scan (with columns) and an option-set list, each at a version, chosen when the schema is made (by default the newest canvas of a scan holding the tables, and the head of the option-set list). A table added later is read from the same versions while they exist, else from the heads, and its `from` says which.
- **Freezing again** (`mig-schema/freeze`) takes the tables of a side from newer readings: a new version of the frozen item, its differences answered (tables, columns, types, options added, removed, changed). A map naming a column that is gone is then a problem of the schema, never changed silently.

## Table maps

One per source table of concern:

```yaml
source: new_memberbasic           # a table of the frozen source
target: new_member                # a table of the frozen target; absent: not decided yet
isSkipped: false                  # the whole table is not migrated (移管対象外); reason says why
match: guid                       # how a row is found in the target: guid | key | pair
matchColumnList: []               # match key: [{ source, target, stepList? }]
write: create                     # guid: create; key: none (only found) | create; pair: associate
columnList:                       # one entry per column of the source, and per target column fed by none
  - { source: new_name, target: new_name, process: copy }
  - { source: new_phone, target: new_phone, process: copy, stepList: [{ op: digits }] }
  - { source: new_contactmethod, target: new_preferredcontact, process: choice, choiceMap: contact }
  - { source: new_layout, target: new_layout, process: choice, choiceMapInline: { optionList: [{ source: 1, target: 100 }] } }
  - { source: new_importsequence, process: skip, reason: not used in the target }
  - { target: new_origin, process: const, value: legacy }
  - { source: new_webjoin, process: undecided }
note: ''
```

| `process` | the column | the plan |
| --- | --- | --- |
| `copy` | its value goes to `target`, through `stepList` ([operators](dmt_core_mig_plan.md#operators)) when there is one; a lookup goes through the map of the table it refers to | written |
| `choice` | through an option set map: one of the schema (`choiceMap`, its key) or its own (`choiceMapInline`, the shape of a map without source and target): a local option set usually has its own | written |
| `const` | the target gets `value` (with no `source`: a target column fed by none) | written |
| `skip` | not migrated (移管対象外); `reason` says why | left out, listed |
| `undecided` | nobody decided yet | left out, a warning |

**How a row is found** decides what a write does, always under [the rule of a record](dmt_core_mig_exec.md#a-record) (never overwrite): `guid` creates the row with the id of the source (a row already there is compared); `key` finds rows by `matchColumnList` (users by their sign-in name) and creates nothing unless `write: create`; `pair` is an intersect table of an N:N relationship, written as associations.

## Option set maps

```yaml
name: Listing status
source: { choice: new_listingstatus }     # an option set of the frozen source (a global name, or a local one)
target: { choice: new_status }            # one of the frozen target
optionList:                               # value of the source → value of the target; null: written empty
  - { source: 1, target: 10 }
  - { source: 3, target: null }
onMissing: fail                           # a value the list lacks: fail (the record fails) | null | keep
```

A global option set is usually mapped once, by a map of the schema, and every column using it names that map; a local one, by the column itself (`choiceMapInline`). A column of `process: choice` naming no map is a problem.

## Making one

`mig-schema/create { source, target, name?, reading?, tableList? }` makes the schema and **proposes** what it can tell from names: for each source table of concern (named, else the custom tables of the source found by name in the target), the target table of the same logical name; for each column, `copy` to the column of the same name and type, `choice` with a proposed map for an option set column (options paired by value, then by label), `skip` for the columns the platform writes itself (`createdby`, `modifiedon`, `versionnumber` …, with the reason), `undecided` for the rest. A person then decides what the names could not.

## Checking it

`mig-schema/check { id }` reads only the schema: a table or a column a map names and its frozen side lacks (error), a target column of another type (warning), an option value the target option set lacks (error), a required target column fed by nothing (warning), a column `undecided` (warning), a lookup to a table neither mapped nor matched by key (warning: its rows must exist in the target with the same ids). Every problem names where it is (`{ level, where, message }`). The plan derived from a schema carries its problems too.

## Explained by diagrams

A schema holds no illustration. Diagrams explaining it are resources of their own, attached to it ([dmt_core_diagram.md](dmt_core_diagram.md)); its page shows them, folded, under what it holds.

## In the app

The page of a schema: its two databases with the readings frozen (when, which versions); the **scenes of its maps** (the frozen tables of both sides, a line from each source table to its target, a click into a pair showing its columns and their processing: the views of cloud-dev-vis drawing the maps), **narrowed by a table scope of each side** ([dmt_core_scope.md](dmt_core_scope.md#narrowing-a-view): the chips *Source* and *Target* in the bar of the viewport, each offering the scopes of that side's database and their groups, remembered as the view `mig-schema:{id}:source` / `:target`; `migSchemaScoped` of `graph/mig-schema-scenes.js`): a side with a scope draws the tables of the scope, a side without draws the tables the maps kept name there; a map is kept between what is drawn, and one whose other table is outside the scope is said on the card of its table (*→ cr_room: outside the scope*); the option sets drawn are those the columns of the tables drawn use, their maps with them; a lookup to a table not drawn is drawn as the table it reaches; the table maps as a tight list (source → target, how many columns of each process, problems), each opening its columns in a dialog where a column's process is chosen; the option set maps likewise. Actions: *Add tables*, *Freeze again*, *Check*, *Derive a plan*.

## The apis

`mig-schema/list`, `mig-schema/get { id }` (the schema with its maps and frozen sides), `mig-schema/create`, `mig-schema/update { id, name?, description?, note? }`, `mig-schema/remove`, `mig-schema/table/add { id, tableList }`, `mig-schema/table/set { id, source, map }` (the map of a table, whole), `mig-schema/table/column/set { id, source, column, entry }` (one entry of its columns), `mig-schema/table/remove`, `mig-schema/choice/set { id, key?, map }`, `mig-schema/choice/remove`, `mig-schema/freeze { id, side, reading? }`, `mig-schema/check { id }`. Implementation: `backend/dmt/mig/mig_schema.py`.
