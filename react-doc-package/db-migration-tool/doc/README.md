# db-migration-tool

The react-doc package of db-migration-tool: it declares the type of a migration schema the tool can execute, **`db-migration.project-real`** (`type.yaml`). It has no components: the modes of the type are those of the package **cloud-dev-vis** (`MigrationExplorer`, `MigrationTour`, the editors: `doc/power-platform-migration.md` there), so a doc page imports both.

```yaml
# .doc-page/entry.yaml of the doc page of a project
packageList:
  - name: cloud-dev-vis
  - name: db-migration-tool     # found through --package-dir {db-migration-tool}/main/react-doc-package
```

## What the real type adds

It started as a copy of `db-migration.project`, the type of the illustration in react-doc-db-migration (same partitions, same modes), and moves ahead of it. What it adds is in the data, as optional keys of the kinds of power-platform-migration.md, so the views draw an object of either type alike:

- `schema-table`: `entitySet`, `primaryId`, `isIntersect`, `relationship`, `keyList`; a column's `maxLength`;
- `mapping-table`: `write` (`upsert`, `create-missing`, `none`, `associate`), `matchColumnList` (the columns finding a row of a table matched by key, through operators), `isSkipped`;
- `mapping-column`: operators that do something in `stepList` (`digits`, `check-length`, `upn`, `trim`, `replace`, `format` …), `value` of a default, `onMissing`;
- `plan`: `option`, the options of the plans derived from the schema.

The whole of it, and how a plan is derived from it: db-migration-tool `main/doc/dmt_impl_schema.md#what-the-real-type-adds` and `main/doc/dmt_impl_plan.md`.

## What was read from a database

The second type, **`db-migration.database`**, is what the tool read from one database: a project's doc page has one object of it per database. Its items are readings, each a new version when the database is read again, in one partition (`main`):

- `table-list`, `choice-list` (json, under `/name-list/`): the names of the tables and of the global option sets;
- `canvas` (json, under `/canvas/`): a canvas of tables, made by a scan or by hand in the app.

The tool writes these items itself, in the files of the asset layer, so it needs no react-doc for them, and nobody edits them in the doc page (`isIncomingRefused`: no other item refers into them). The type has no mode of its own yet; the doc page lists its items in the built-in overview, and the app is where its canvases are drawn. How it is read and written: db-migration-tool `main/doc/dmt_impl_schema.md#the-object-of-a-database`.
