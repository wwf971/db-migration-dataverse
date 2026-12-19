<!-- Packs: whatever leaves a workspace as a file is a pack (one zip, of one thing or many), of every tool and every mode: Migration, Migration check, Migration check input, read by the Migration check execution tool. Its layout and manifest, its entries (a resource of the input tool, a resource of the tools, a thing of a plugin), the files of earlier versions read, a locked pack (lock.yaml: the hash of every file; never unlocked, only copied unlocked) and how every tool checks it, the two panels preparing and reading one, a pack opened as External (edited where it lies), the apis, the tests. What a resource puts into its entry: dmt_impl_file.md. The format of the input tool's resources: chk_impl_input_format.md. Parent document: dmt_impl.md -->

# Packs: Design

**Whatever leaves a workspace as a file is a pack: one zip, holding one thing or many.** Every tool writes it and reads it the same way: Migration and the Migration check (the main mode), Migration check input, and the Migration check execution tool, which reads it where a check is run. There is no other format of a file a person hands on: a resource written alone is a pack of one.

| | |
| --- | --- |
| **One container** | a zip holding `pack.yaml` (what it is and what it holds, in the order the person put it) and an entry per thing |
| **Any thing, in any number** | the resources of the input tool, the resources of the tools (a connection, a database with what was read of it, a migration plan, a migration check plan, a diagram, a report), the things of plugins |
| **Prepared and read in one panel** | *Export…* and *Import…* everywhere open the panel of two panes ([The panels](#the-panels)): on the left what there is, on the right what goes, in its order, each under the name given |
| **Edited where it lies, or locked** | a pack is opened as External and its resources saved back into it ([Opened as External](#opened-as-external)); **a locked pack is never changed again**: the hash of every file it holds is kept in it, every tool reading it checks them and warns, in red, when one does not hold, and **it is never unlocked, only copied unlocked** ([A locked pack](#a-locked-pack)) |

| part | where |
| --- | --- |
| the container: written, read, locked, checked, copied unlocked | `backend/dmt/pack/pack_container.py`, shared with the other apps, each with its own format (`PackForm`; this tool's: `DMT_FORM`) |
| the entries of the tools' resources and of plugins (built, read, said against a workspace, taken in) | `backend/dmt/pack/pack_entry.py` |
| the main mode: the tree a pack is prepared from, a pack built, described, taken in | `backend/dmt/pack/pack_main.py` |
| the input tool's resources in a pack | `backend/dmt/check_input/input_pack.py` ([chk_impl_input_format.md](chk_impl_input_format.md#a-pack)) |
| a pack opened as External | `backend/dmt/file/file_external.py` ([dmt_impl_file.md](dmt_impl_file.md#external)) |
| the apis | `backend/dmt/api/api_pack.py` (`pack/*`), `api_check_input.py` (`check-input/pack/*`), `api_file.py` (External) |
| the panels | `PackPanel.jsx` of react-comp-misc's Material UI kit, shared with the other apps; `app/frontend/src/file/PackDialog.jsx` gives them what both modes have in common (both modes, each through its adapter: `file/pack-act.js` the main mode's, `view/check-input-act.js` the input tool's) |
| the Migration check execution tool | `rust-common/pack/src/lib.rs`, `plan.rs` ([chk_impl_exec_tool.md](chk_impl_exec_tool.md#the-plan-file)) |

## The layout

```text
{name}.zip
  pack.yaml                             the manifest
  lock.yaml                             of a locked pack alone: the hash of every other file
  {kind}/{id}.yaml                      a resource of the input tool (versioned-plan, plan, action, scope,
                                        choice-map), in its fixed format (dmt.check-input/1)
  resource/{kind}/{key}.yaml | .zip     a resource of the tools, as its resource file (dmt.resource/1:
                                        dmt_impl_file.md#what-a-file-holds), the zip for one holding
                                        readings or a run folder
  plugin/{plugin}/{what}/{id}.yaml      a thing a plugin keeps (a query, a comparison)
```

```yaml
# pack.yaml
format: dmt.pack/1
name: Legacy against Cloud            # what the person called the pack (its file is named after it)
description: for the review of 12-18
written: { time: 2026-12-13T10:02:11+09:00, by: db-migration-tool, version: 0.1.0 }
entryList:                            # everything it holds, in the order the person put it, each under
  - { type: resource, kind: check-plan, id: hoa1…, name: Legacy against Cloud, file: resource/check-plan/hoa1….yaml }
  - { type: resource, kind: database, id: ho94…, name: Legacy, file: resource/database/ho94….zip }
  - { type: input, kind: versioned-plan, id: hob2…, name: …, file: versioned-plan/hob2….yaml }
lock: { time: 2026-12-13T10:02:11+09:00, by: db-migration-tool, version: 0.1.0 }   # a locked pack alone
copiedFrom: { packHash: 3f9a…, name: …, lockTime: … }   # an unlocked copy of a locked pack alone
```

- **The files are the truth; `entryList` is their order and their names.** An entry the list does not name is read after those it names; one it names and the zip lacks is said, never an error.
- **Read entry by entry**: an entry its format refuses is said with why, the others are read. A pack naming a file outside itself (`..`, a leading `/`, a `\`, a `:`), a pack of a later format, no `pack.yaml`: refused whole, in words.
- **An entry is the very file its thing is written as alone**: a resource of the tools is its resource file, so what reads a resource file reads an entry ([dmt_impl_file.md](dmt_impl_file.md#what-a-file-holds)).

### Files of earlier versions

What was written before packs is still read, never written:

| file | read as |
| --- | --- |
| a pack of Migration check input (`dmt.check-input-pack/1`) | a pack: the same layout, its `resourceList` a list of input entries |
| a resource file (`dmt.resource/1`, YAML or zip), a report written as JSON (`dmt.check-report/1`) | **a pack of one**, its entry the file itself; imported through the same panel. Opened as External it is worked on, but **never written over in its old format**: *Save* and *Lock…* say why they cannot, *Save as…* writes it as a pack, and the resource follows the pack from then on |

## A locked pack

**A pack is locked when it is written so (the box *Lock the pack* of *Export…*, or *Lock…* of a pack opened as External), and from then on it is never changed: the hash of every file it holds is kept in it, and a pack whose files do not hold to them is said, in red, by every tool reading it.** A locked pack is never unlocked; *Make an unlocked copy…* writes another pack holding the same, unlocked, saying which pack it was copied from.

```yaml
# lock.yaml (written last, over everything else)
format: dmt.pack-lock/1
algorithm: sha-256
fileList:                    # every file of the zip but lock.yaml, by its path in the zip, ordered by path
  - { path: pack.yaml, size: 812, sha256: 9c1e… }
  - { path: resource/check-plan/hoa1….yaml, size: 20311, sha256: 41b7… }
packHash: 3f9a…              # the hash of the pack: sha-256 of the lines "{sha256}  {path}\n" of fileList, in its order
```

- **The hash of the pack** is what `sha256sum` prints of its files, hashed: the same text in every language, which a person can work out by hand from the files of the zip. It names the pack wherever a pack is shown (its first 12 characters, the whole under the pointer and copied by a click), so the pack a person was sent can be held against the hash they were told.
- **Locking writes `lock` into `pack.yaml` first**, then hashes every file (`pack.yaml` among them), then writes `lock.yaml`: so taking `lock.yaml` away, or the line saying it is locked, is itself a change the check finds.
- **What the hashes prove**: that the files are those that were locked. They prove nothing of who locked them (there is no signature): whoever writes the pack anew can write new hashes too, and the pack then has another hash. Hold the hash of the pack against the one you were told.

### The check

**Every tool reading a pack checks it** (`pack_integrity`; the Rust tool `pack_lock.rs` the same): the Migration check and Migration (*Import…*, a pack opened as External), Migration check input (*Import…*), the Migration check reading a pack of the input tool (*From an input pack…*), the Migration check execution tool (the check plan file).

A pack is **locked** when `pack.yaml` says `lock` or the zip holds `lock.yaml`. A locked pack is **intact** when every one of these holds, else **broken**, each failure said in words:

| | said |
| --- | --- |
| `lock.yaml` is there, reads, says `dmt.pack-lock/1` and `sha-256` | *its list of hashes (lock.yaml) is gone* / *does not read* |
| `pack.yaml` says `lock` | *pack.yaml no longer says it is locked* |
| every file listed is in the zip, of its size and its sha-256 | *{path} was changed* / *{path} was taken out* |
| every file of the zip but `lock.yaml` is listed (folders are no files) | *{path} was added* |
| `packHash` is what the lines of `fileList` hash to | *the hash of the pack in lock.yaml is not that of its list* |

The answer: `{ isLocked, isIntact, packHash (of the files as they are), packHashLocked (what lock.yaml says), lockTime, problemList }`; an unlocked pack `{ isLocked: false, packHash }`.

**What is said**: a locked pack intact, *Locked {time} · hash {packHash}* with a lock, quietly; **a locked pack broken, a red warning above everything else the tool shows of it**: *This pack was locked {time} and has been changed since: {problems}. What it holds is not what was locked.* What is read of it is still shown and may still be taken, the warning beside it all the way (a run of the Migration check execution tool keeps it in the problems of its manifest, at the level *error*, and in its export).

### Never unlocked

- A locked pack is never written into: opened as External it is **read only** (what is changed in the workspace stays there: *Save* says why it cannot, and *Make an unlocked copy…* writes what is open as a new pack, which the resources follow from then on).
- **An unlocked copy** (`pack/unlocked-copy`): the same entries, byte for byte, `pack.yaml` without `lock` and with `copiedFrom { packHash, name, lockTime }`, no `lock.yaml`. Copied from a broken pack, it says so too (`copiedFrom.isIntact: false`).
- An unlocked pack is locked by writing it locked: *Lock the pack* when it is exported, *Lock…* of a pack opened as External (asked first, saying it is for good; what is not saved is saved first).

## The secrets of a connection

**A pack of the main mode carries the secrets of its connections when it is exported with them** (the box *Include connection secrets* of *Export…*, ticked at first; `pack/export { includeSecret }`, true unless said), so a connection taken into another workspace works there: without them it is there and fails its test (*the connection has no password*).

```yaml
# resource/connection/{key}.yaml (dmt.resource/1)
kind: connection
itemList: [ … ]              # its items: never a secret among them (dmt_impl_file.md#what-a-file-holds)
secret:                      # what secret/{id}.yaml holds of it: password, clientSecret, token, refreshToken, those there are
  password: …
```

- **They are no item, and no part of what the pack holds**: the hash of a resource file (`pack_hash`) is the same with or without them, so a connection is *the same* as one here whatever its secrets.
- **Taken in** (`pack/import`): a connection added, or taken in beside one here, gets them as its secrets (`secret/{id}.yaml`, mode 600, never in git). A connection that is here already, the same, gets **the secrets it lacks**; one it has is never replaced.
- **Whoever holds the file reads them.** A pack handed to others is exported with the box cleared; a pack of Migration check input never carries them, nor does a pack saved where it lies (a file opened as External) or its temp file.
- Where a secret is read on a machine (`auth.password: env:NAME`, `file:/path`) is cut as before: it names that machine.

## The panels

**Every *Export…* and every *Import…*, in every tool, opens one of two panels of two panes** (`TreePick` of the kit, in `file/PackDialog.jsx`), as Migration check input opened them first ([chk_impl_input_ui.md](chk_impl_input_ui.md#packs-and-excel)):

- **Export a pack**: on the left everything the workspace holds, as the tree of the side panel (the main mode: `pack/tree`, its connections, pools, databases with their scopes, plans with theirs, diagrams, reports; the input tool: `check-input/entry/tree`); on the right what goes into the pack, dragged into its order, each renamed for the pack. What the page that asked is of is in it to start with, the pack named after it. Under the panes: what the things chosen name that is not in the pack (*Add them*), and **the box *Lock the pack***, which says that a locked pack is never changed again and that only an unlocked copy of it can be.
- **Import a pack**: the pack said first (its name, when it was written, and, locked, its lock and hash, **or the red warning**); on the left what it holds, each said against the workspace (*New here*, *The same as here*, *Here already, and different*), what cannot be taken saying why; on the right what is taken in, under the name it gets here. A locked pack offers *Make an unlocked copy…* beside its lock.
- **A scope** is taken into the database or plan holding it in the pack, or, from *Import a scope…* of the page of one, into that one.
- In the main mode **a resource here is never replaced by a pack**: one here and different is taken in beside it, under a key of its own (what the pack's other resources name of it follows). **A scope whose holder is in the pack too comes in the holder's own file**, never a second time.
- **A pack is always a zip**: a path given another extension is written as `.zip` (`plan.yaml` becomes `plan.zip`).

## Opened as External

**A pack of the tools' resources is opened where it lies and saved back into it** ([dmt_impl_file.md](dmt_impl_file.md#external)): every resource it holds lies in the data folder of the file while it is open, and *Save* writes the pack again, each entry over its text before (its comments kept), the pack's name, description and order kept. A pack holding something the main mode does not work on (a resource of the input tool, a thing of a plugin) is imported, not opened. A locked pack is opened read only ([Never unlocked](#never-unlocked)).

## The apis

| api | |
| --- | --- |
| `pack/tree { toolList? }` | what the main mode holds, as the tree a pack is prepared from: a folder a kind, each resource with what it names (`needList`) |
| `pack/export { entryList, name, description, isLocked, includeSecret?, path? \| fileName? }` | a pack of the main mode's resources, exactly those, in that order, each under the name given; `includeSecret` (true unless said): [the secrets of its connections](#the-secrets-of-a-connection) go with them; to a path, or into the export folder for a browser (`pack/download`) |
| `pack/inspect { path? \| content+name, toolList? }` | what a pack holds, each entry said against the workspace, and `integrity`; nothing written. A file of an earlier version is said as a pack of one |
| `pack/import { path? \| content+name, pickList, nameBy, holder?, toolList? }` | what is picked taken in |
| `pack/lock { path }` | an unlocked pack locked where it lies (never one open as External with changes not saved) |
| `pack/unlocked-copy { path? \| content+name, targetPath? \| fileName? }` | an unlocked copy of a locked pack, written beside, or for a browser to download |
| `check-input/pack/export { …, isLocked }`, `check-input/pack/inspect`, `check/input/inspect` | the input tool's, and the Migration check reading it: each answers `integrity` |

## Tests

`backend/tests/test_pack.py` (the container: locked, checked, broken each way, copied unlocked; the main mode's packs through the apis; files of earlier versions); `test_file.py` (a pack opened as External, saved, locked, read only); `test_check_input.py` (the input tool's packs, locked); `rust-common/pack/src/lib.rs` (the same checks, and the hash of the pack the same as Python's for the same files: `tests/format_test.py`).
