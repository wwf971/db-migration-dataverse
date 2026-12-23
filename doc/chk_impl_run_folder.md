<!-- A folder for the Migration check execution tool, prepared by the app: a migration check plan and the connections (pools included) of its two databases written as plain YAML files into the folder that tool works in (its config.yaml, a folder of connection files, a folder of plan files, a folder of results). What it holds and under which names, how a plan is written in the format of the input, what each side is reached through, the passwords, how it is written (a folder of its own, into one there is, a zip), the questionnaire, the apis, the tests. Parent document: chk_impl.md -->

# A Folder for the Execution Tool: Design

**Whoever runs a check on production puts the [Migration check execution tool](chk_impl_exec_tool.md) into one folder, starts it, chooses the plan, ticks the connections of each side and presses *Start*.** The app prepares that folder: a migration check plan, and everything its two databases are reached through, as **plain YAML files** in the folders the tool's [config file](chk_impl_exec_tool.md#the-config-file) names. Nothing is made there; every file may be renamed and changed by hand, as the tool tells what a file is by what it holds.

```text
{folder}/                          named by the plan, unless told otherwise; the tool is put into it
  config.yaml                      which folders (dmt.check-exec-config/2); every key said in English and Japanese
  01.コネクション/
    移行元-本番.yaml                a connection file an account (dmt.resource/1), what Export of a connection writes,
    移行先-本番-A.yaml              named by its connection; a pool is each of its connections, a file of its own
    移行先-本番-B.yaml
  02.検証計画/
    マスタ比較.yaml                 the plan: one versioned plan of the fixed format (dmt.check-input/1), a YAML file
  03.アウトプット/                  where the tool writes: {folder of the plan}/{time of the run}
```

`dmt/check/check_run_folder.py` (python; the Rust version of the app [passes it on](dmt_impl_rust.md#what-python-is-ahead-by)).

- **No file is a pack, and no name is an id.** The plan is one YAML file (`resource_text` of `dmt/check_input/input_store.py`: the very text a pack of the input would carry for it), under the name of the plan or one a person types; a connection file is named by its connection. A name a file system would not take is refused (never changed unsaid); two connection files of one name are told apart, a connection of both sides is one file.
- **`config.yaml` is the very text the tool writes when it prepares a folder itself** (`config_text`; `rust-check-exec/core/src/config.rs` `config_text`, held together by `run_folder_test.py`): the names of the three folders (`folder`: those above when none is said), how the output folder is shown (`outputFolderField`), what a cell with nothing wrong says in an exported workbook (`excelSameCell`).
- **Where the results of this plan go under the output folder** is a key of the plan file (`outputFolder`, optional: a path such as `01.マスタ比較`; none: a folder named as the plan), read by the tool beside the resource ([Where a run is written](chk_impl_exec_tool.md#where-a-run-is-written)). **Each check item may name a folder of its own likewise** (`outputFolder` of the action, beside its name; `actionOutputFolder` of the api): the Excel workbook the tool writes of the item as it ends goes there ([Written as a check item ends](chk_impl_exec_tool.md#written-as-a-check-item-ends)), else into `export/` of the run. Whether those workbooks are written is a key of `config.yaml` (`autoExcel`, on unless said otherwise). **A folder may be said once for every check item** (`actionOutputFolder` at the top of the plan file; `actionOutputFolderDefault` of the api), **and every one of these folders may hold placeholders the tool fills in when a run starts** (`${index:02}.${name}`: [Placeholders of a path](chk_impl_exec_tool.md#placeholders-of-a-path)); one the tool would not fill in is refused here, in the tool's words (`placeholder_check`, `PLACEHOLDER_BY`: held against the tool's list by `rust-check-exec/tests/format_test.py`).
- **The folder says nothing of which connection is which side**: whoever runs the check ticks them in the tool, which holds several of a side together as accounts of one environment.

## The plan, in the format of the input

**The tool reads the fixed format of Migration check input, so the plan is written in it**: the other way round of [what the Migration check makes of an input pack](chk_impl_input.md#read-by-the-migration-check), and beside it the one place where the two meet.

- **The tool also reads a plan exported as it is** (*Export… › YAML files* of a plan: a `dmt.resource/1` file), making the same actions of it itself ([A plan of the app](chk_impl_exec_tool.md#a-plan-of-the-app)): `rust-check/src/plan_input.rs` is a second writing of `action_format` below, held to it by `rust-check-exec/tests/plan_resource_test.py`, so **a change of `action_format` is made in both**. What differs: that file holds no migration plan, so an action taking its rules from a table map is left out there, while the folder written here holds them resolved; and it holds no connection.
- **It is made of the specs of the actions** (the plan resolved, or the plan an execution froze), never of their text: the rules a table map of a migration plan gives are written into the action, its mappings into the rule, a column left out of the check here is *not compared* there, with the same reason. So both tools judge every row the same ([Tests](#tests)).
- **Of a plan as it is now** (its changes not saved included, said so), **or of the plan an execution froze**, as it was, whatever became of the plan.
- **An action the format has no words for is never written otherwise than it is** (a step of a pipeline the tool lacks): it is left out, saying why, and a person may go on without it.
- **The tool runs one pair of databases.** A plan whose actions read several pairs asks which; the actions of the others are not in the folder.
- The options go with it: `batchSize`, `pageSize`, `retryMax`, and `maxConcurrency` when the plan itself says one (else the tool follows what the connections carry).

## What each side is reached through

| | |
| --- | --- |
| **offered** (`through_list`) | the pools and connections of the database of the side, then every other of the workspace, said to be of another database: a plan tried on one database is handed on to run on another |
| **chosen to start with** | **what the plan reaches the side through, as its *Parameters* show it**, each side by itself (one side whose database is gone leaves the other chosen). One the tool cannot use is shown all the same, said why, and the next step waits for another: it is never replaced unsaid. Only when the plan's own is gone, the first of its database the tool can use; **never one of another database**, which a person chooses |
| **a pool** | each of its connections, working as many times at once as the pool says (`workerPerConnection`, or as the plan says of it) |
| **cannot be used**, said why | a local database (the tool reaches a database through the Web API alone); a connection whose environment is not chosen |

**The passwords and keys go with the connections when a person says so** (*Put them in*, chosen to start with, as *Export…* of a pack does: [The secrets of a connection](dmt_impl_pack.md#the-secrets-of-a-connection)). They lie in the connection files **in clear**: said where it is chosen, in *Confirm* and when it is written; a connection file is readable by its owner alone where the system knows users. Without them, or for a connection keeping none here (one read from an environment variable of this machine among them), whoever runs the tool types them. **The tool uses the secrets of the files of the folder of connections its config file names, and of no other file; what it copies of a connection into the output of a run never holds them** ([Connections](chk_impl_exec_tool.md#connections)).

## Written

| | |
| --- | --- |
| **a new folder** (`container: folder`) | a folder of the tool of its own, made in a folder a person chooses, named by the plan unless told otherwise: its config file, its three folders (the one of the results empty), its files. Whole or not at all. **One there already that holds anything is refused**: it may hold the results of runs |
| **into a folder of the tool there is** (`container: into`) | the plan, and its connections unless told otherwise (`isConnectionTaken`), added to the folders the `config.yaml` of that folder names (relative to it, or whole): so one folder holds the plans of a whole migration, each run from the same connections. **No file there is replaced**: a connection file of the same name holding the same connection is kept as it is (said: `keptList`); any other file of a name wanted is refused, and nothing is written. A folder holding no `config.yaml`, or one of the earlier format, is said so |
| **a zip** (`container: zip`) | the new folder as one file (plain files in it, no pack): extracted, it is the folder. In a browser it is downloaded, once: nothing of it is kept in the workspace |

## In the app

`view/CheckRunFolder.jsx`, the dialog `check-run-folder`, a questionnaire ([Leading a person](dmt_core_principle.md#leading-a-person)): *Plan* (when no page said it), *Check items*, *Connections*, *Folder* (a new folder, one of the tool there is, or a zip; the name of the folder and of the plan file, what the folder is for), *Results* (the folder of the results of the plan; whether the tool writes the workbook of each check item as it ends; **the folder of the workbook of every check item**, one field with placeholders (a button fills it: a folder each, by its number and name), and under it a folder of its own for one check item, typed in a list of the items ticked; the placeholders there are stand under each field), *Confirm*; then what to do with it, step by step. Where it is saved is asked last, by the button of *Confirm*.

***Confirm* shows what goes into it, and nothing is written before it**: the plan (its version, whether it has changes not saved, how many of its actions), **read whole over the questionnaire** (*Read the plan…*, the document of [chk_impl_ui.md](chk_impl_ui.md#a-plan-read-as-a-document)); **the connections, chosen otherwise right there** (the same fields as in their step); each file with what it holds and whether a password is in it (`runFolderFileListOf`, the names `check_run_folder.py` writes), **the name of each connection file typed over right in the list**; a name that cannot be one, and two files of one name, are said where they are typed and where the last button is greyed.

Opened from:

- **Export** of the page of a plan, of the page of the plans, and of the page of an execution: a menu of the two ways a thing is handed on (`CheckHandOnMenu`), each saying what it makes: *As a pack…* (an execution: *Its report…*) and *For the execution tool…*;
- *Prepare a folder for the execution tool…* under **⋯** of the page of a plan;
- *For the execution tool…* of the page of the executions.

## The apis

| api | |
| --- | --- |
| `check/run-folder/preview { plan \| exec, pair? }` | what would be written, nothing written: its actions (`why`: the tool cannot run it), `pairList`, `sideList` (`throughList`, `chosen`, `isMissing`: its database is gone) |
| `check/run-folder/preview` also says | the names used when none is typed: `planFileName`, `folderName`, `folder { connection, plan, output }`, and of each connection its `fileName` |
| `check/run-folder/write { plan \| exec, pair?, through?, actionList?, description?, isSecretTaken, container: folder \| into \| zip, path?, folderName?, planFileName?, connectionFileName?: { connection id: name }, folder?, outputFolder?, actionOutputFolderDefault?, actionOutputFolder?: { action id: folder }, outputFolderField?, excelSameCell?, autoExcel?, isConnectionTaken? }` | written: `path`, or `exportId` for `check/run-folder/download`; `fileList`, `planFile`, `connectionFileList: [{ id, name, file, sideList }]`, `folder`; of `into`: `writtenList`, `keptList`; `secretLackList`, the connections whose password is typed in the tool |

## Tests

- `backend/tests/test_check_run_folder.py`: what the folder holds (its config file, its folders, a plan file of the fixed format, a file a connection of a pool), the names a person gives and what is refused of them, the folder a check item names for its workbook (beside its name, nothing of the format), a plan added to a folder there is (nothing replaced, the same connections kept, the folders its config file names), the passwords in or nowhere, a folder never written over, a zip, the plan of an execution, what the tool cannot run.
- **`rust-check-exec/tests/run_folder_test.py`: one plan holding every way an action is said, run by the Migration check, then by the tool in a prepared folder, in a zip of the execution's plan extracted, and added to the first folder under another name: every row the same.** The tool lists the plan and the three connections by what the files hold, the two of the target ticked as a pool; the run is written into `{output folder}/{folder the plan names}/{time}`; the config file of the app is the text the tool writes itself. Its mock databases answer nobody without a token, so the run succeeds only with what came in the files; nothing the run writes holds it.
