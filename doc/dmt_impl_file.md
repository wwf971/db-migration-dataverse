<!-- Resource files: what a major resource of the tools is as a file: an entry of a pack (dmt_impl_pack.md: whatever is handed on is a pack), or, where an export is written as YAML files instead, a file on its own. What each kind puts into its file (one YAML file, or a zip of a folder of YAML files), the resource file itself, a pack opened as External (worked on where it is, the file staying the truth: its temp and back files, Save, Save As, Lock, Discard, Close, a file changed on the disk; a locked pack read only), the rule of the data folders for it, the apis, the command line, the app (a drop on the window, the bar of an External pack, the menu of the header). Parent document: dmt_impl.md -->

# Resource Files: Design

**Every major resource can be handed on as a file, and the file is always a pack** ([dmt_impl_pack.md](dmt_impl_pack.md)): written out (*Export…*, the panel preparing a pack), read in as a copy (*Import…*, the panel reading one), or **opened as External**, its resources worked on where the pack is, the file staying the truth. In the pack, a resource is **its resource file**, described here: YAML a person can read, keep in git and send; a resource too large for one text is a zip of a folder of YAML files. The tool takes what it shows and says which tool takes the rest. **A resource file on its own is written only by an export asked for as YAML files** ([YAML files instead of a pack](dmt_impl_pack.md#yaml-files-instead-of-a-pack): each resource chosen its file in the YAML container, under a file name the person gives, no zip), and **read alone it is a pack of one** ([A file holding one thing alone](dmt_impl_pack.md#a-file-holding-one-thing-alone)), whether such an export or a version before packs wrote it.

| part | where |
| --- | --- |
| what each kind puts into its file, the tools taking it | `backend/dmt/file/file_kind.py` (`FILE_KIND`) |
| the resource file: built from the workspace, read, written in either container (an entry of a pack) | `backend/dmt/file/file_pack.py` |
| a resource file written into the workspace: imported, or materialized for External | `backend/dmt/file/file_import.py` |
| the pack around it: written, read, locked, checked; the entries; the main mode's packs | `backend/dmt/pack/` ([dmt_impl_pack.md](dmt_impl_pack.md)) |
| a pack opened as External: its data folder, its temp and back files, Save, Lock, Discard, Close | `backend/dmt/file/file_external.py`; the workspace object answers for a key (`is_external`, `external_of`, `external_save`, `external_discard`, `external_close`, `external_sync`) |
| the YAML text, a person's comments kept | `backend/dmt/util/yaml_text.py` ([dmt_impl_yaml_text.md](dmt_impl_yaml_text.md)) |
| the apis, the command line | `backend/dmt/api/api_pack.py` (`pack/*`), `api_file.py` (External: `file/*`), `dmt pack …`, `dmt file …` |
| the app | `app/frontend/src/file/` (`pack-act.js`, `PackDialog.jsx`, `file-act.js`, `ExternalBar.jsx`, `FileDrop.jsx`, `FileDialog.jsx`), `ExternalMark` and `PackLock` of the kit, the preload's `pathOfFile`, `fileOpenPick`, `fileSavePick` |

## What a file holds

**A resource is its main item and the parts its kind declares, each at its head** (`FILE_KIND`): never another version, never a secret, never run data (but the run folder a kind says goes with it: `isRunFile`), never what was made from it (an execution, a frozen plan, a report: resources of their own).

| kind | the parts with it | container | tools taking it |
| --- | --- | --- | --- |
| `connection` | — (no secret among its items, ever: they lie in `secret/{id}.yaml` and are no items; where one is read on this machine, `auth.password: env:…`, is cut too). **A pack exported with *Include connection secrets* carries them beside its items** (`secret`), and they are kept as the secrets of the connection where it is imported ([The secrets of a connection](dmt_impl_pack.md#the-secrets-of-a-connection)) | yaml | Migration, Migration check |
| `pool` | — | yaml | Migration, Migration check |
| `database` | **its active reading**: the heads of its name lists (`.table-list`, `.choice-list`) and canvases (`.canvas.*`: every table as read last), its scopes (`.scope.*`). (A migration order is a plugin's since 2026-12-15: the part `.table-order.*` a file written before carries is loaded as an order of *Migration order planning*, saying the file, and is not written back: [What was there before](dmt_core_resource.md#what-was-there-before)) | zip | Migration, Migration check |
| `mig-plan` | its scopes (`.scope.*`); **as a person works on it**: what its draft holds (`.draft`, not saved yet) folded into it. Its tables, table maps and option set mappings are in its document; what it compiles to is never written (computed when it is read) | yaml | Migration |
| `check-plan` | its scopes (`.scope.*`); **as a person works on it**: what its draft holds (`.draft`, not saved yet) folded into it. Its tables and actions are in its document | yaml | Migration check |
| `diagram` | — | yaml | Migration |
| `scope` | — **a held kind**: a part of a database or of a plan (`{holder}.scope.{id}`), written alone, its file saying what held it (`heldBy`); **imported into a holder a person chooses** (`holder`), never under the key it had, never opened as External ([A scope as a file](dmt_core_scope.md#a-scope-as-a-file)) | yaml | Migration, Migration check |
| `mig-report` | what a migration execution did, written by `mig-exec/export` ([dmt_core_mig_exec.md](dmt_core_mig_exec.md#its-report)): the plan as frozen (`.plan`), the execution as it was (`.exec`) **and its run folder as files** (`isRunFile`), each as chosen. **Read only** (`isReadOnly`): opened, never saved into, only saved as another file | zip (YAML without the execution) | Migration |
| `check-report` | what a migration check execution found, written by `check/exec/export` ([chk_impl.md](chk_impl.md#a-report-as-a-file)): the plan as frozen (`.plan`), the execution as it was (`.exec`) **and its run folder as files** (`isRunFile`), each as chosen. **Read only** (`isReadOnly`): opened, never saved into, only saved as another file | zip (YAML without the execution) | Migration check |

**Migration check input takes the files of the base resources** (a connection, a pool, a database, a scope: `TOOL_BASE_LIST`) into its own workspace, to find tables by ([Tables from a database](chk_impl_input.md#tables-from-a-database)). Its own resources are no kinds of this table: they are files of a format of their own, sent as packs of their own ([chk_impl_input_format.md](chk_impl_input_format.md)). **A pack of it may carry resource files too**: a base resource chosen for a pack is written into it as the very file its Export writes here (`resource/{kind}/{key}.yaml|.zip`), and read out of it by `pack_from_bytes` and `pack_import` as any file is ([Entries](chk_impl_input.md#entries)); a tool shown may take a dropped or chosen file before it is read as a resource file (`fileTakerRegister` of `file-act.js`: a pack of the input tool, in that tool and in the Migration check).

A new kind a person makes gets its line in `FILE_KIND`, its tool, and a round trip in `tests/test_file.py`. **A kind held by another resource** (`heldUnder`: its key `{holder}{heldUnder}{id}`, its path the holder's and `pathPart`, the kinds that may hold it `holderKindList`) has no path prefix of its own: `kind_of_path` finds it under its holder first (the page of a scope exports the scope), and it is imported by the function its module registers (`held_import_register`: the scope's `scope_import_pack`) into the holder named. A file of a kind the tool does not declare is refused, saying what a file may hold. **A file holding a main item alone**, of a format a kind declares (`bareFormat`: `dmt.mig-report/`, `dmt.check-report/`, for a report written as JSON or YAML alone), is read as a pack of that kind under a new key (`pack_of_bare`); JSON text is read as JSON.

## The resource file

**A resource file is an entry of a pack** (`resource/{kind}/{key}.yaml|.zip`, [The layout](dmt_impl_pack.md#the-layout)): what follows is what that entry holds. Its format is `dmt.resource/1`, as every version wrote it.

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

**Two containers of one layout** (`CONTAINER_LIST`): the kind's own in a pack (`resource_file_build`), **the YAML one whatever the kind where an export is written as YAML files** (a database too: one text, large, but a file a person names and places), and for a file opened as External the one its path says by its extension:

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

**Export and import are of packs** ([dmt_impl_pack.md](dmt_impl_pack.md#the-panels)): `pack/export` writes the resources chosen, each its resource file as an entry, locked or not (or, `isYaml`, each as a YAML file of its own in a folder, no pack: [YAML files instead of a pack](dmt_impl_pack.md#yaml-files-instead-of-a-pack)); `pack/inspect` says what a pack holds against the workspace (a resource file on its own: a pack of one); `pack/import` takes in what is picked. What happens to one resource file taken in is what `pack_import` of `file_import.py` does:

- **its key kept when it is free** (no item is it, none lies under it), else a new id, every place of its items naming the old one naming the new one (`pack_rekey`: a key, a key under it, a path through it); the main mode never replaces a resource here: one here and different is taken in beside it;
- **one refused** (a connection of an example's local database carried into another workspace: it names a folder of the workspace it was made in) **is said, and the others are taken in**;
- a scope is taken into the database or plan that held it in the pack, or the one named (`holder`: *Import a scope…* of its page).

**The data folder of an import is that of what it names** (`folder_for` of `dmt/core/isolation.py`): your data when it names nothing here, or your data; an example instance when it names only that instance's resources (a resource exported from an example, imported into the same workspace, joins it again). Relations follow the rule of the data folders as every write does.

## External

**A pack opened as External is worked on where it is, and the file stays the truth** (`file_external.py`): every resource it holds lies in the data folder of the file while it is open. The workspace keeps only that it is open, and a working copy of its items:

```text
{dir}/plan.zip                 the pack: what is saved, written by Save alone
{dir}/plan-temp.zip            the changes not saved yet: there while there are some, written after every
                               call that changed the resource; opened again later (or in another
                               workspace) it is taken up
{dir}/plan-back.zip            what the file held before the last Save
{dir}/plan-temp-stale.zip      a temp made on another version of the file, put aside, never taken up
{workspace}/external/{id}.yaml that the file is open here: where it is, what it holds, the file and the
                               temp as last read or written (the registry; out of git)
item/external/{id}/            its data folder in the workspace object (partition external, out of git)
```

- **A locked pack is opened read only** ([Never unlocked](dmt_impl_pack.md#never-unlocked)): what is changed of it stays in the workspace, *Save* refuses, *Make an unlocked copy…* (`file/save` with a path) writes an unlocked pack holding what is open, saying the locked pack it was copied from, and the resources follow it. *Lock…* (`file/lock`) locks an unlocked pack where it lies, what is not saved saved first; it is read only from then on.
- **A resource file on its own** (`dmt.resource/1`: what an export as YAML files writes, and what a version before packs wrote) is opened too; *Save* refuses to write it over where it lies, and *Save as…* writes it as a pack, which the resource follows.
- **A pack holding what the main mode does not work on** (a resource of Migration check input, a thing of a plugin, a scope alone) is imported, not opened (`pack/inspect` says `isOpenable`).
- **Its items lie in a data folder of their own, `external/{id}`**, as an example instance's lie in `example/{instance}`: every store, the graph, the side panel and every choice take it with no code of their own, and every answer says it (`folder_describe`: `isExternal`, `external: { id }`; a node of the graph `isExternal`, `externalId`). Nothing in a store knows it is a file.
- **The folder holds the resources of the pack alone**: their main items and the parts their kinds declare (drafts too). Whatever else is written into it (an execution made from a plan, of either tool) lies in your data (`WorkspaceObject.put` sends it there, `folder_for` takes the folder of a file as yours), so closing the file takes nothing else away.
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
| a pack | `pack/tree`, `pack/export`, `pack/download { exportId }`, `pack/inspect`, `pack/import`, `pack/integrity`, `pack/lock`, `pack/unlocked-copy` ([dmt_impl_pack.md](dmt_impl_pack.md#the-apis)) |
| External | `file/open { path, toolList? }`, `file/list` (each file open, synced), `file/get { key }`, `file/save { key, path?, isOverwrite? }`, `file/lock { key }`, `file/discard { key }`, `file/close { key, isDiscarded? }` |

Every answer is `{ code, message, data }` ([Answers](dmt_impl_api.md#answers)); the data folders list each file open as a folder of its own (`data/folder/list`: `isExternal`, `external`). A report of an execution (`mig-exec/export`, `check/exec/export`; [A report as a file](dmt_impl_execution.md#a-report-as-a-file)) is written as a pack of one, locked when asked, into `export/pack/` for `pack/download` too.

## In the app

- **A file dropped on the window** (`FileDrop.jsx`): while one is dragged over it, a cover says what a drop does in the tool shown; dropped, **in the app a pack the main mode opens where it lies is opened as External** (`pack/inspect` says `isOpenable`; its path from Electron's `webUtils.getPathForFile`, the preload's `pathOfFile`) and its page shown; any other file, and **every file in a browser** (which gives no path), is read in the panel taking a pack in ([The panels](dmt_impl_pack.md#the-panels)). A tool shown may take a file first (`fileTakerRegister`: a pack of the input tool, in that tool and, holding its resources, in the Migration check).
- **A button on the page** (`file/FileAction.jsx`; [What is handed on says so on its page](dmt_core_principle.md#leading-a-person)): **the page of a resource has *Export…*** (`ResourceExportButton`: a connection, a pool, a database, a scope, a migration plan, a migration check plan, a diagram; a report has its own, *Export a report…*) **and the page of its kind *Import…* and *Export…* of every one of it**. *Export…* opens the panel preparing a pack with the resource in it ([The panels](dmt_impl_pack.md#the-panels)), where the same things are written as YAML files of their own instead when asked (*Written as*); in Migration check input, that tool's panel (`exportOpenerRegister`).
- **The menu of the header** (⋯): *Open a pack as External…* (the main mode; the system's dialog; in a browser greyed out, saying why), *Import a pack…*, *Export…* (the panel, nothing chosen: a pack, or a YAML file each). **No entry exports what the page shows**: its page has *Export…*.
- **The bar of an External pack** (`ExternalBar.jsx`), over every page of its resources and of what they hold (a canvas of a database opened so), on one line: the mark *External*, the file's name (and *and {count} more* when it holds several, named under the pointer), its folder (cut at its start), what it is to what is shown (*Saved in the file*, *Changes not saved*, *Changed on the disk*, *Gone from the disk*, *Locked: read only*, each saying more under the pointer), then *Show the folder* (the app), *Lock…*, *Discard…*, *Save* (greyed out with nothing to save, saying why), *Save as…* (of a locked pack *Make an unlocked copy…*), *Close…*; a file changed on the disk offers *Read it again…* and *Save over it* instead. Under it, **a locked pack's lock, or the red warning of one changed since it was locked** (`PackLock` of the kit). *Lock…* asks first, saying it is for good; *Close…* asks what becomes of changes not saved (saved into the file, or thrown away) as two cards. The bar reads the files open again every few seconds while it is shown, since a page changes its resource without reading them.
- **The mark External** (`ExternalMark`, solid where the example's is dashed) stands where the example's does: in the side panel (the file and whether it has changes not saved under the pointer), on the icon nodes of the overview and the side panel (`badge`), on an icon of `ItemGallery` (the migration check plans), in `NameCell`.
- Its words are in `i18n-ja-file.js` (and the backend's messages of files and packs in `JA_FILE_PATTERN_LIST`).

## Tests

`backend/tests/test_file.py`: every kind of an example as a pack (its entry in the kind's own container), imported into another workspace as it was written, the same the second time (`test_every_kind_as_a_pack`); several kinds in one pack, in the person's order and under the names given, what they name and the pack lacks said, a scope whose database is in the pack taken in once, an example's local connection said not taken and the rest taken (`test_several_kinds_in_one_pack`); a database carrying its active reading; an import with its id taken (copied beside, what names it following, joining its example); a tool refusing what it does not take; a connection never carrying a secret nor where one is read, locked or not; a pack opened as External (its own key, its folder, marked in the graph), a change into its temp, Save with its back and the pack's name, description and order kept, a file changed on the disk refused and read again, Close refused with changes and thrown away; a temp taken up when the pack is opened again, one of another version put aside; Save As followed; what is made from it lying in your data; an example never relating to it; a pack naming an example imported, not opened; a database pack opened with its canvases in the graph, its folder listed, its summaries forgotten on Close; a scope taken into a holder chosen (`test_a_scope_pack_is_imported_into_a_holder_chosen`). A locked pack, a resource file on its own, and an export written as YAML files: `tests/test_pack.py` ([dmt_impl_pack.md](dmt_impl_pack.md#tests)). A report carrying its run folder, read only, a bare file of the format before, and a zip naming a file outside its folder: `tests/test_check_report.py`; a migration execution report as a pack: `tests/test_mig_report.py`.
