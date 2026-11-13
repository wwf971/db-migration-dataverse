<!-- The doc page of a project, through react-doc; the react-doc package of the tool. Parent document: dmt_impl.md -->

# The Doc Page: Design

Every project has a react-doc doc page (`{project}/doc`, alias `migration`): its documents describe the migration, and its frontend object is the migration schema. The tool **wraps** that doc page rather than drawing the schema again: the scenes, the tour and the editors are the components of cloud-dev-vis, and the ui embeds the page.

```text
dmt/docpage/bridge.py
  doc_page_init     react-doc init page {project}/doc --alias migration, then packageList in its entry
  DocServer         react-doc dev {project}/doc --alias migration --port N --package-dir {tool}/react-doc-package
                    --no-backend: a process of its own, found again by doc-server.lock
  DocApi            the asset api of that server (/__doc-asset): object-frontend/create, meta/set,
                    asset/create, item/update
```

## Where react-doc is

`DMT_REACT_DOC` (the folder of a checkout or of an installed copy), else the first folder of `reactDoc.pathCandidateList` in the app's configuration holding its command line (by default `../react-doc`, then `../../react-doc` from the repository: [where react-doc is](dmt_impl_config.md#where-react-doc-is)), else `react-doc` on the PATH. The tool calls react-doc's own command line (`init page`, `dev`), so a doc page of a project is exactly what react-doc makes, and follows it as it changes.

## Serving it

`doc/server/start` starts `react-doc dev` once per project, on a free port of localhost (react-doc's `--host` would open every address, so it is not given), and waits for `/__doc-asset/status`. `doc-server.lock` holds `{ pid, port, url }`, so the next process (the ui, the cli) finds it running; `doc/server/stop` ends it with its process group. The ui shows it in a frame, `?doc=~migration/{document}` opening a document.

## Writing through it

The schema is read from the files (fast, react-doc need not run) and written through the server, so every write goes through the asset layer of react-doc: a version with its hash, the record in the nearest item list, the partition of the type, the checks of `assetKindList`. A write needing the server starts it. A write of an item states the hash of the head it changes (`hashBase`), so a change made meanwhile in the doc page is refused rather than overwritten.

## Objects the tool writes itself

The migration schema is edited by people in the doc page, so the tool writes it through react-doc. **The object of a database** ([dmt_impl_schema.md](dmt_impl_schema.md#the-object-of-a-database)) is different: nobody edits it in the doc page, every item of it is a reading of the database, and the app must work on a machine with no react-doc. **The object of the SQL queries kept** ([s2f_impl.md](s2f_impl_query.md)) is likewise the tool's own: a query is written in the app, each saved change of its text a version. So the tool writes those files itself (`dmt/schema/frontend_object_write.py`), **exactly as the asset layer keeps them** (the storage type file-tree: `object.yaml`, the entry asset, `item-list.yaml` of the partition, `item.yaml` with `versionIdHead` and `versionList [{ versionId, versionIdPrevList, time, note, size, hash }]`, one file per version, sha1 of its text), and react-doc reads them like any object when the doc page is served:

- an asset is never changed in place: a write is a new version, which becomes the head; unchanged text writes nothing;
- the entry alone is rewritten where it is (it is the layer's own record of the object), and a new name renames the folder;
- an asset removed leaves its list and is marked deleted, an object removed says `isDeleted`: the files stay, as the asset layer deletes;
- the object folder may exist before the doc page does (`.doc-page/object-frontend/` made by the first object): `doc/init` takes a folder for a doc page only once it has its `entry.yaml`.

The reader (`dmt/schema/frontend_object.py`) reads an item in json as json and parses a head once per process while its file stays as it is, since the schema of a whole database is one large item.

## The package

`main/react-doc-package/db-migration-tool/` is a react-doc package (`doc-package.yaml`, `type.yaml`, `doc/README.md`) declaring the types **`db-migration.project-real`** ([What the real type adds](dmt_impl_schema.md#what-the-real-type-adds)) and **`db-migration.database`** (one partition `main`; the kinds `table-list`, `choice-list`, `option-set-list`, `canvas`, in json, which nothing but the tool brings in; no mode of its own yet, so the doc page shows it by the built-in overview), and **`db-migration.sql2fetchxml`** (one partition `main`; the kind `sql-query`, whose text is SQL; no mode of its own yet either). The modes of the first are components of cloud-dev-vis, so a doc page imports both, by name:

```yaml
# {project}/doc/.doc-page/entry.yaml, written by doc_page_init
packageList:
  - name: cloud-dev-vis          # the views and editors: found among the packages of react-doc
  - name: db-migration-tool      # the type: found in --package-dir, which the tool passes
```

The doc page carries no path to where the tool lies; served by hand, it needs `--package-dir {tool}/main/react-doc-package`.
