<!-- Resource files: a resource written as a file a person keeps, sends and opens again. The pack (one YAML file, or a zip of a folder of YAML files), what each kind puts into its file, exporting, importing, a file opened as External (worked on where it is, the file staying the truth: its temp and back files, Save, Save As, Discard, Close, a file changed on the disk), the rule of the data folders for it, the apis, the command line, the app (a drop on the window, the bar of an External resource, the menu of the header). Parent document: dmt_impl.md -->

# Resource Files: Design

**Every major resource can be a file**: written out (exported), read in as a copy (imported), or **opened as External**, worked on where the file is, the file staying the truth. A file is YAML a person can read, keep in git and send; a resource too large for one text is a zip of a folder of YAML files. The tool takes a file of a kind it shows and says which tool takes any other.

| part | where |
| --- | --- |
| what each kind puts into its file, the tools taking it | `backend/dmt/file/file_kind.py` (`FILE_KIND`) |
| the pack: built from the workspace, read, written in either container | `backend/dmt/file/file_pack.py` |
| a pack written into the workspace: imported, or materialized for External | `backend/dmt/file/file_import.py` |
| a file opened as External: its data folder, its temp and back files, Save, Discard, Close | `backend/dmt/file/file_external.py`; the workspace object answers for a key (`is_external`, `external_of`, `external_save`, `external_discard`, `external_close`, `external_sync`) |
| the YAML text, a person's comments kept | `backend/dmt/util/yaml_text.py` ([dmt_impl_yaml_text.md](dmt_impl_yaml_text.md)) |
| the apis, the command line | `backend/dmt/api/api_file.py`, `dmt file …` |
| the app | `app/frontend/src/file/` (`file-act.js`, `ExternalBar.jsx`, `FileDrop.jsx`, `FileDialog.jsx`), `ExternalMark` of `@wwf971/react-comp-misc/mui/index.jsx`, the preload's `pathOfFile`, `fileOpenPick`, `fileSavePick` |

## What a file holds

**A resource is its main item and the parts its kind declares, each at its head** (`FILE_KIND`): never another version, never a secret, never run data (but the run folder a kind says goes with it: `isRunFile`), never what was made from it (an execution, a frozen plan, a report: resources of their own).

| kind | the parts with it | container | tools taking it |
| --- | --- | --- | --- |
| `connection` | — (no secret ever: they lie in `secret/{id}.yaml` and are no items; where one is read on this machine, `auth.password: env:…`, is cut too) | yaml | Migration, Migration check |
| `pool` | — | yaml | Migration, Migration check |
| `database` | **its active reading**: the heads of its name lists (`.table-list`, `.choice-list`) and canvases (`.canvas.*`: every table as read last), its scopes (`.scope.*`), its migration orders (`.table-order.*`) | zip | Migration, Migration check |
| `mig-plan` | its scopes (`.scope.*`); **as a person works on it**: what its draft holds (`.draft`, not saved yet) folded into it. Its tables, table maps and option set mappings are in its document; what it compiles to is never written (computed when it is read) | yaml | Migration |
| `check-plan` | its scopes (`.scope.*`); **as a person works on it**: what its draft holds (`.draft`, not saved yet) folded into it. Its tables and actions are in its document | yaml | Migration check |
| `diagram` | — | yaml | Migration |
| `scope` | — **a held kind**: a part of a database or of a plan (`{holder}.scope.{id}`), written alone, its file saying what held it (`heldBy`); **imported into a holder a person chooses** (`holder`), never under the key it had, never opened as External ([A scope as a file](dmt_core_scope.md#a-scope-as-a-file)) | yaml | Migration, Migration check |
| `mig-report` | what a migration execution did, written by `mig-exec/export` ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#its-report)): the plan as frozen (`.plan`), the execution as it was (`.exec`) **and its run folder as files** (`isRunFile`), each as chosen. **Read only** (`isReadOnly`): opened, never saved into, only saved as another file | zip (YAML without the execution) | Migration |
| `check-report` | what a migration check execution found, written by `check/exec/export` ([chk_impl.md](chk_impl.md#a-report-as-a-file)): the plan as frozen (`.plan`), the execution as it was (`.exec`) **and its run folder as files** (`isRunFile`), each as chosen. **Read only** (`isReadOnly`): opened, never saved into, only saved as another file | zip (YAML without the execution) | Migration check |

**Migration check input takes the files of the base resources** (a connection, a pool, a database, a scope: `TOOL_BASE_LIST`) into its own workspace, to find tables by ([Tables from a database](chk_impl_input.md#tables-from-a-database)). Its own resources are no kinds of this table: they are files of a format of their own, sent as packs of their own ([chk_impl_input_format.md](chk_impl_input_format.md)). **A pack of it may carry resource files too**: a base resource chosen for a pack is written into it as the very file its Export writes here (`resource/{kind}/{key}.yaml|.zip`), and read out of it by `pack_from_bytes` and `pack_import` as any file is ([Entries](chk_impl_input.md#entries)); a tool shown may take a dropped or chosen file before it is read as a resource file (`fileTakerRegister` of `file-act.js`: a pack of the input tool, in that tool and in the Migration check).

A new kind a person makes gets its line in `FILE_KIND`, its tool, and a round trip in `tests/test_file.py`. **A kind held by another resource** (`heldUnder`: its key `{holder}{heldUnder}{id}`, its path the holder's and `pathPart`, the kinds that may hold it `holderKindList`) has no path prefix of its own: `kind_of_path` finds it under its holder first (the page of a scope exports the scope), and it is imported by the function its module registers (`held_import_register`: the scope's `scope_import_pack`) into the holder named. A file of a kind the tool does not declare is refused, saying what a file may hold. **A file holding a main item alone**, of a format a kind declares (`bareFormat`: `dmt.mig-report/`, `dmt.check-report/`, for a report written as JSON or YAML alone), is read as a pack of that kind under a new key (`pack_of_bare`); JSON text is read as JSON.

## The pack

```yaml
# A resource of db-migration-tool (doc/dmt_impl_file.md) …
format: dmt.resource/1
kind: check-plan
name: Legacy against Cloud
key: ho93…                  # its id where it was written
toolList: [check]
written: { time: 2026-11-30T…+09:00, by: db-migration-tool, version: 0.1.0, folder: real }
needList:                   # what it names outside itself, by key, with what it was then
  - { key: ho94…, kind: database, name: Legacy }
fileList:                   # of a kind whose run folder goes with it (isRunFile): its files, by their path there
  - { path: journal.jsonl, size: 18234 }
itemList:                   # the main item first; part: the suffix of its key under the main key
  - { part: '', kind: check-plan, name: …, lang: json, pathList: [/check/plan/ho93…], data: { … } }
  - { part: .scope.ho9a…, kind: scope, name: …, lang: yaml, pathList: […], data: { … } }
```

**Two containers of one layout** (`CONTAINER_LIST`), chosen by the extension of the path, else the kind's own, and offered on Export and Save As:

| container | | |
| --- | --- | --- |
| `.yaml` | one file, every item inline (`data`) | what a person reads and changes in any editor: a small resource |
| `.zip` | a folder of files: `resource.yaml` (the manifest above, each item saying its `file` instead of its `data`), `item/{kind}.yaml` the main item, `item/scope/{id}.yaml` a part; **what was read from a database** (name lists, canvases) `item/…/{id}.json`, as the tool keeps it; **the files of a run folder** (`fileList`) `run/{path}` | a resource holding readings, or a run folder: thousands of tables, or every row's outcome, are still files a person can open |

- **A text is written over the text the file had** (`yaml_text_write(value, text_before)`, [dmt_impl_yaml_text.md](dmt_impl_yaml_text.md)): only what changed is rewritten, so the comments, order and quoting a person wrote stay. When they cannot be kept (no runtime for react-doc's YAML utilities, a text that does not parse), the file is the tool's own dump and the answer says so (`isCommentLost`, `why`); a new file starts with a comment saying what it is.
- **Read**, a file is checked (`pack_check`): a file of another format, a kind no file holds, no main item, a part said twice is refused with what is wrong; a zip says which entry it lacks.
- **The files of a run folder** (`fileList`, a kind `isRunFile`): written into a zip from where they lie (`run_file_list`: the lock, a request to a run and the keys of the target left out), never into one YAML file (refused, said). Read, **a path climbing out of its folder or naming the disk is refused** (`FILE_PATH_REGEX`: words joined by `/`, none `..`); they are read from the zip only when placed: imported or opened, into the run folder of the key in its data folder (`run/{folder}/{key}/`, `pack_file_place`, never outside it), taken away with the folder of a file closed.
- **What it names is a need, never a requirement** (the principle: [dmt_core_principle.md](dmt_core_principle.md#the-model), *Depend by name*). `needList` says each resource by key with its kind and name as it was; a workspace finds it by key or not (`need_resolve`: `isFound`, the name it has here). An item held under another (the reading a plan copied a table from) is named by its holder: what a person binds anew is a database, never one of its readings. Not found, it is what the resource meets once it is in (a parameter bound to what is not here, a connection gone): an abnormality on its page, processed there, never an error of the file.
- `pack_hash` is what a pack holds, whenever and from wherever it was written: two packs of one hash are the resource as it was. It decides whether an External resource has changes not saved.

## Exporting, importing

| | api | does |
| --- | --- | --- |
| **Export** | `file/export { key, path?, container?, fileName? }` | the resource written as a file: to `path` (a file there before kept beside it as `{stem}-back{ext}`), or, for a browser, into `export/resource/` and downloaded (`file/download { exportId }`, [dmt_impl_export_file.md](dmt_impl_export_file.md)) |
| **Import** | `file/import { path? \| content+name, tool?, holder?, newName? }` (of a held kind: into `holder`, refused without one) | a copy in the workspace: **its key kept when it is free** (no item is it, none lies under it), else a new id, every place of its items naming the old one naming the new one (`pack_rekey`: a key, a key under it, a path through it); answers `{ key, path, folder, keyBefore?, needList }` |
| what it holds | `file/inspect { path? \| content+name, tool? }` | its kind, name, items, what it names and whether that is here, whether its id is taken, whether `tool` takes it and why not (`takenWhy`); nothing written |

**The data folder of an import is that of what it names** (`folder_for` of `dmt/core/isolation.py`): your data when it names nothing here, or your data; an example instance when it names only that instance's resources (a file exported from an example, imported into the same workspace, joins it again). Relations follow the rule of the data folders as every write does: a file naming an example and your data at once is refused, saying so. A local connection names a folder of the workspace it was made in (`url`): carried into another workspace it is that folder there, and an example's is refused.

## External

**A file opened as External is worked on where it is, and the file stays the truth** (`file_external.py`). The workspace keeps only that it is open, and a working copy of its items:

```text
{dir}/plan.yaml                the file: what is saved, written by Save alone
{dir}/plan-temp.yaml           the changes not saved yet: there while there are some, written after every
                               call that changed the resource; opened again later (or in another
                               workspace) it is taken up
{dir}/plan-back.yaml           what the file held before the last Save
{dir}/plan-temp-stale.yaml     a temp made on another version of the file, put aside, never taken up
{workspace}/external/{id}.yaml that the file is open here: where it is, what it holds, the file and the
                               temp as last read or written (the registry; out of git)
item/external/{id}/            its data folder in the workspace object (partition external, out of git)
```

- **Its items lie in a data folder of their own, `external/{id}`**, as an example instance's lie in `example/{instance}`: every store, the graph, the side panel and every choice take it with no code of their own, and every answer says it (`folder_describe`: `isExternal`, `external: { id }`; a node of the graph `isExternal`, `externalId`). Nothing in a store knows it is a file.
- **The folder holds the resource of the file alone**: its main item and the parts its kind declares (its draft too). Whatever else is written into it (an execution made from a plan, of either tool) lies in your data (`WorkspaceObject.put` sends it there, `folder_for` takes the folder of a file as yours), so closing the file takes nothing else away.
- **After every call that wrote** (the api registry, whatever transport carried it: `api_call`), the temp of every open file whose folder changed is written, or removed when the folder holds what the file holds again (`external_sync`; what changed is told by the item files of the folder, `_folder_signature`, before any pack is built). A failure is said by the file (`syncError`), never by the call.
- **Opening** (`file/open { path, tool? }`): a file open already is shown, not opened twice; its key kept when free, else a new id; its items read from the file, then, **when a temp lies beside it made on the file as it is** (its `base.hash` the hash of the file), from the temp (`isRecovered`); a temp made on another version is put aside as `{stem}-temp-stale{ext}` (`staleTempPath`). A kind the tool does not show is refused, saying which tool takes it; **a file naming an example is refused** (an External resource is your data; import it instead, and it joins the example).
- **Save** (`file/save { key }`): a draft folded into the main item (what the kind's own Save does: a plan's, of either kind), the file before kept as `{stem}-back{ext}`, the file written over its own text, the temp removed. **Save As** (`path`, `container`): another file written, the file it was left as it was, and the resource follows the new file from then on.
- **A file changed on the disk** since it was read (`isChangedOnDisk`: its size and time, then its hash) or gone (`isMissing`) is never written over unless asked (`isOverwrite`); **Discard** (`file/discard`) reads it again as it is, what was not saved lost and the temp removed.
- **Close** (`file/close { key, isDiscarded? }`): refused with changes not saved unless they are thrown away (the temp removed too); the data folder taken away whole (`folder_clear`), what the entry kept of a database forgotten, the file left as it is.
- **A resource of a kind read only** (`isReadOnly`: a report of an execution, of either tool) is never saved into its file (refused, said: there is nothing to save); *Save As* writes a copy and follows it. Its bar says *Read only* and offers no Save nor Discard (`isReadOnly` of the state of a file).
- A resource of a kind with its own Save (a migration plan, a migration check plan: [A document in versions](dmt_core_plan.md#a-document-in-versions)) keeps it: its Save calls `external_save` for a key that `is_external`; the file holds one version, the head, so a new version is refused (save as another file, or import it to keep versions), an execution made from it locks nothing, and the line of its version on its page defers to the bar of the file. A plan holds its own tables ([The tables of a plan](dmt_core_plan.md#the-tables-of-a-plan)): its file is a plan on its own, whatever databases are bound where it is opened.

What the workspace object answers for a key of the resource or of a part of it:

| | |
| --- | --- |
| `is_external(key)` | whether it lies in a file opened as External (a key not written yet is of the file of the resource it is under) |
| `external_of(key)` | the file as it is now: `{ id, path, fileName, dir, folder, container, kind, key, name, resourcePath, isUnsaved, isChangedOnDisk, isMissing, tempPath, backPath, hasBack, timeOpened, timeSaved }`, synced first; `None` for none |
| `external_save(key, path?, container?, is_overwrite?)`, `external_discard(key)`, `external_close(key, is_discarded?)` | the file written, read again, closed (above) |
| `external_sync()` | the temp files of the files open, after writes |

### The rule of the data folders

| between | a relation is |
| --- | --- |
| a file open and your data, either way | allowed: what names an External resource meets it gone once it is closed, by name (an abnormality, never an error) |
| two files open | allowed |
| a file open and an example, either way | refused (`isolation_check`): an example relates only to its own instance |

## The apis

| | |
| --- | --- |
| the kinds | `file/kind/list` (not of a project): each kind with its label, path prefix, tools, container, whether it opens as External |
| a file | `file/inspect`, `file/export`, `file/download { exportId }`, `file/import` |
| External | `file/open { path, tool? }`, `file/list` (each file open, synced), `file/get { key }`, `file/save { key, path?, container?, isOverwrite? }`, `file/discard { key }`, `file/close { key, isDiscarded? }` |

Every answer is `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)); the data folders list each file open as a folder of its own (`data/folder/list`: `isExternal`, `external`). A kind's own export that is no copy of a resource of the workspace (a report of an execution: `mig-exec/export`, `check/exec/export`; [A report as a file](dmt_impl_execution.md#a-report-as-a-file)) writes the same pack with the same helpers, into `export/resource/` for `file/download` too.

## In the app

- **A file dropped on the window** (`FileDrop.jsx`): while one is dragged over it, a cover says what a drop does in the tool shown; dropped, **in the app it is opened as External** (a kind never opened so, a scope, is shown to import instead: `file/inspect` first) (its path from Electron's `webUtils.getPathForFile`, the preload's `pathOfFile`) and its page shown; a kind the tool does not take is refused with the tool that takes it. **A browser gives no path of a file**: what it holds is shown (`file-import`), with the reason a copy is made instead, and *Import* (greyed out, saying why, when the tool does not take it). **A scope file asks which database or plan takes it** (*Held by*: the one whose page is shown, else the one it was written from when it is here, else the first; `scope/holder/list`) and its name there.
- **A button on the page** (`file/FileAction.jsx`; [What is handed on says so on its page](dmt_core_principle.md#leading-a-person)): **the page of a resource written as a file has *Export…*** (`ResourceExportButton`: a connection, a pool, a database, a scope, a migration plan, a migration check plan, a diagram; a report has its own) **and the page of its kind *Import…*** (`ResourceImportButton`: a file chosen, what it holds shown before anything is written). *Export…* writes the resource as its own file (the dialog `file-export`), unless the tool shown exports its own way: a tool registers `exportOpenerRegister({ isShown, open(list, name) })`, and Migration check input opens its panel preparing a pack with the resource in it ([Export and Import, everywhere](chk_impl_input_ui.md#export-and-import-everywhere)); given `resourceList` (the page of a kind), the button is drawn only in such a tool.
- **The menu of the header** (⋯): *Open a file as External…* (the system's dialog; in a browser greyed out, saying why), *Import a file…*, *Export {name}…* of the resource the page shown is of (`kindOfPath`, pure in `file/file-kind.js`: a held one before its holder, so the page of a scope exports the scope), or what a tool writes from a page whose resource is no file of its own (`exportOfPath`, registered by the tool: *Export a report of {name}…* on the page of an execution, of either tool), greyed out elsewhere saying which resources are written as files. *Export* and *Save as…* grey out one YAML file, saying why, for a resource carrying the files of its run (`hasRunFile` of its node). *Export* asks for the container (`file-export`: one YAML file, or a zip of YAML files, each card saying what it is for), then where (the system's dialog), or downloads in a browser.
- **The bar of an External resource** (`ExternalBar.jsx`), over every page of the resource and of what it holds (a canvas of a database opened so), on one line: the mark *External*, the file's name, its folder (cut at its start), what it is to what is shown (*Saved in the file*, *Changes not saved*, *Changed on the disk*, *Gone from the disk*, each saying more under the pointer), then *Show the folder* (the app), *Discard…*, *Save* (greyed out with nothing to save, saying why), *Save as…*, *Close…*; a file changed on the disk offers *Read it again…* and *Save over it* instead. *Close…* asks what becomes of changes not saved (saved into the file, or thrown away) as two cards. The bar reads the files open again every few seconds while it is shown, since a page changes its resource without reading them.
- **The mark External** (`ExternalMark`, solid where the example's is dashed) stands where the example's does: in the side panel (the file and whether it has changes not saved under the pointer), on the icon nodes of the overview and the side panel (`badge`), on an icon of `ItemGallery` (the migration check plans), in `NameCell`.
- Its words are in `i18n-ja-file.js` (and the backend's messages of files in `JA_FILE_PATTERN_LIST`).

## Tests

`backend/tests/test_file.py`: every kind of an example through both containers, imported into another workspace as it was written; a database carrying its active reading; an import with its id taken (a new id, its paths following, joining its example); a tool refusing what it does not take; a connection file never holding a secret nor where one is read; a file opened as External (its own key, its folder, marked in the graph), a change into its temp, Save with its back and the person's comment kept (when react-doc's runner runs), a file changed on the disk refused and read again, Close refused with changes and thrown away; a temp taken up when the file is opened again, one of another version put aside; Save As followed; what is made from it lying in your data while its scope is of its file; an example never relating to it; a file naming an example imported, not opened; a database file opened with its canvases in the graph, its folder listed, its summaries forgotten on Close; a migration check execution report imported from its file (both containers); a scope written alone and imported into a holder chosen (`test_a_scope_file_is_imported_into_a_holder_chosen`). A report carrying its run folder, read only, a bare file of the format before, and a zip naming a file outside its folder: `tests/test_check_report.py`; a migration execution report as a file: `tests/test_mig_report.py`.
