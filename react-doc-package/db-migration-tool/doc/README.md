# db-migration-tool

The react-doc package of db-migration-tool: it declares the types of the frontend objects the tool writes in the doc page of a workspace (`type.yaml`). It has no components: the tool writes these objects itself, in the files of react-doc's asset layer, and draws them in its app; a doc page shows them in the built-in overview of an object.

```yaml
# .doc-page/entry.yaml of the doc page of a workspace
packageList:
  - name: cloud-dev-vis
  - name: app-config             # the config layers of the tool (type app-config.config)
  - name: db-migration-tool      # found through --package-dir {db-migration-tool}/main/react-doc-package
```

## The workspace

**`db-migration.workspace`** is every resource of a workspace (db-migration-tool `main/doc/dmt_core.md`): databases, connections, connection pools, what was read from each database (table lists, option-set lists, canvases, a version per reading), migration schemas with their frozen readings and maps, migration plans, migration executions, the check plans of the migration check with their actions and option set maps, their executions and reports (`main/doc/chk_impl.md#as-resources`), diagrams and the places they are imported from. One object per workspace; a resource is one item, or a few under its key (`{db}.canvas.{id}`, `{schema}.table.{t}`, `{check plan}.action.{id}`, `{check execution}.report`), and relations are written by key. An option set map is one kind (`mig-choice-map`) whether a migration schema or a check plan holds it.

Its two partitions split the resources by where they come from: **`example`** (what the example made, kept by git) and **`real`** (what a person made, kept out of git, the default). An item made from another lies in its partition.

Nothing else is ever written into it (`isIncomingRefused`): no item of another object refers into it, and nobody edits it in the doc page. Secrets and the run data of executions are not items: the tool keeps them beside the doc page (`main/doc/dmt_core.md#where-it-is-kept`).

## The SQL queries

**`db-migration.sql2fetchxml`** is the SQL queries kept by the SQL to FetchXML tool (`main/doc/s2f_impl_query.md`).
