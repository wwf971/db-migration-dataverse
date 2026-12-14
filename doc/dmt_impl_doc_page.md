<!-- The doc page of a workspace, through react-doc; the objects the tool writes in its files; the react-doc package of the tool. Parent document: dmt_impl.md -->

# The Doc Page: Design

Every workspace has a react-doc doc page (`{project}/doc`, alias `migration`). It is **where the objects of the workspace lie**: the workspace object (every resource, [dmt_core.md](dmt_core.md#where-it-is-kept)), the config object ([dmt_core_config.md](dmt_core_config.md)), the object of the SQL queries kept ([s2f_impl_query.md](s2f_impl_query.md)). Its documents may explain the migration, and its diagram blocks may be imported as diagrams of the workspace ([dmt_core_diagram.md](dmt_core_diagram.md)): the example writes one, `explain.md`.

```text
dmt/docpage/bridge.py
  doc_page_init     react-doc init page {project}/doc --alias migration, then packageList in its entry
  DocServer         react-doc dev {project}/doc --alias migration --port N --package-dir {tool}/react-doc-package
                    --no-backend: a process of its own, found again by doc-server.lock
```

## Where react-doc is

`DMT_REACT_DOC` (the folder of a checkout or of an installed copy), else the first folder of `reactDoc.pathCandidateList` in the app's configuration holding its command line (by default `../react-doc`, then `../../react-doc` from the repository: [where react-doc is](dmt_impl_config.md#where-react-doc-is)), else `react-doc` on the PATH. The tool calls react-doc's own command line (`init page`, `dev`), so a doc page is exactly what react-doc makes. **Nothing of the tool needs react-doc to run**: a workspace made where react-doc is not found has a doc page folder holding only its objects, which react-doc reads once it is made a doc page (`doc/init`).

## Serving it

`doc/server/start` starts `react-doc dev` once per workspace, on a free port of localhost (react-doc's `--host` would open every address, so it is not given), and waits for `/__doc-asset/status`. `doc-server.lock` holds `{ pid, port, url }`, so the next process (the ui, the cli) finds it running; `doc/server/stop` ends it with its process group: asked to end (TERM), and ended for good after five seconds when it has not (react-doc's server may not close while vite is busy). The Rust version of the app does the same (rust-core `docpage.rs`). The objects of the workspace are then drawn by react-doc as any frontend object (the built-in overview: their items, their partitions, their versions).

## Objects the tool writes itself

**Every object of a workspace is written by the tool itself** (`dmt/schema/frontend_object_write.py`), **exactly as the asset layer keeps them** (the storage type file-tree: `object.yaml`, the entry asset, `item-list.yaml` of each partition, `item.yaml` with `versionIdHead` and `versionList [{ versionId, versionIdPrevList, time, note, size, hash }]`, one file per version, sha1 of its text), and react-doc reads them like any object when the doc page is served. Nobody edits them in the doc page: what they hold is edited in the app, through the apis, and each type refuses items coming in from elsewhere (`isIncomingRefused`).

- an item of the tool is never changed in place: a write is a new version, which becomes the head (`asset_update`); unchanged text writes nothing. The writer also saves as the asset layer does by default (`asset_write`: the head rewritten in place unless it is locked, then a new version) and sets the lock of a version (`asset_version_lock_set`), for a program keeping drafts and kept versions; a write may name what the data depends on (`dependency_list`, react-doc's `dependencyList`; absent: the head's kept), and a file is written as an item of its bytes, in no language (`asset_file_create`: its content type and extension), for a program keeping files;
- the entry alone is rewritten where it is (it is the layer's own record of the object, holding the summaries a list needs), and a new name renames the folder;
- an item removed leaves its list and is marked deleted, an object removed says `isDeleted`: the files stay, as the asset layer deletes;
- each partition has its item list at its top (`partition_ensure` makes it with the partition), so a record never lands above it and a partition kept out of git is kept out whole;
- the object folder may exist before the doc page does (`.doc-page/object-frontend/` made by the first object): `doc/init` takes a folder for a doc page only once it has its `entry.yaml`.

**The reader and the writer are shared** with another program beside this repository (zatelier-drawboard, `@react-doc-apps/AGENTS.md`), which imports them with `dmt/core/error.py` and `dmt/util/` (`fileio`, `ids`, `rank`, `process`) and packages those files alone: they import nothing else of `dmt`, and a change of what they answer is a change for both.

The reader (`dmt/schema/frontend_object.py`) reads an item in json as json and parses a head once per process while its file stays as it is, since a reading of a whole database is one large item.

## The package

`db-migration/react-doc-package/db-migration-tool/` is a react-doc package (`doc-package.yaml`, `type.yaml`, `doc/README.md`) declaring the types **`db-migration.workspace`** (partitions `example`, `real`; the kinds of every resource and reading, [dmt_core.md](dmt_core.md)) and **`db-migration.sql2fetchxml`** (the queries kept). Neither has a mode of its own: the doc page shows them by the built-in overview. The config object is of the type `app-config.config` of react-doc's package `app-config`, which draws it (`AppConfigView`). A doc page imports the packages by name:

```yaml
# {project}/doc/.doc-page/entry.yaml, written by doc_page_init
packageList:
  - name: cloud-dev-vis          # the card diagrams: found among the packages of react-doc
  - name: app-config             # the config layers: found among the packages of react-doc
  - name: db-migration-tool      # the types of the tool: found in --package-dir, which the tool passes
```

The doc page carries no path to where the tool lies; served by hand, it needs `--package-dir {tool}/main/react-doc-package`.
