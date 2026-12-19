<!-- A folder for the Migration check execution tool, prepared by the app: a migration check plan and the connections (pools included) of its two databases written as the config folder that tool looks for beside its executable. What it holds, how a plan is written in the format of the input, what each side is reached through, the passwords, how it is written (a folder, a zip), the questionnaire, the apis, the tests. Parent document: chk_impl.md -->

# A Folder for the Execution Tool: Design

**Whoever runs a check on production copies one folder beside the [Migration check execution tool](chk_impl_exec_tool.md), starts it, and presses *Start*.** The app prepares that folder: a migration check plan, and everything its two databases are reached through, as the [config folder](chk_impl_exec_tool.md#the-config-folder) the tool looks for. No plan is chosen there, and no connection made.

```text
config/
  config.yaml                    mode fixed-run, the plan, the connection files of each side; said in English and Japanese
  check-plan.zip                 the plan: a pack of one versioned plan (dmt.check-input/1), locked
  connection/source-1.yaml       a connection file an account (dmt.resource/1), what Export of a connection writes
  connection/target-1.yaml       a pool is each of its connections, a file of its own
  connection/target-2.yaml
```

`dmt/check/check_run_folder.py` (python; the Rust version of the app [passes it on](dmt_impl_rust.md#what-python-is-ahead-by)). The config format is the tool's as it was: a tool built before reads the folder too, and asks for the passwords.

## The plan, in the format of the input

**The tool reads the fixed format of Migration check input, so the plan is written in it**: the other way round of [what the Migration check makes of an input pack](chk_impl_input.md#read-by-the-migration-check), and beside it the one place where the two meet.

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

**The passwords and keys go with the connections when a person says so** (*Put them in*, chosen to start with, as *Export…* of a pack does: [The secrets of a connection](dmt_impl_pack.md#the-secrets-of-a-connection)). They lie in the connection files **in clear**: said where it is chosen, in *Confirm*, when it is written, and at the top of `config.yaml`; a connection file is readable by its owner alone where the system knows users. Without them, or for a connection keeping none here (one read from an environment variable of this machine among them), whoever runs the tool types them. **The tool uses the secrets of a file a config folder names, and of no other file; what it copies of a connection into the output of a run never holds them** ([Connections](chk_impl_exec_tool.md#connections)).

## Written

| | |
| --- | --- |
| **a folder** | into a folder a person chooses, named `config` unless told otherwise (the name the tool looks for). Whole or not at all. **One there already that holds anything is refused**: it may hold the results of runs |
| **a zip** | holding the folder `config`: extracted beside the executable, it is in its place. In a browser it is downloaded, once: nothing of it is kept in the workspace |

## In the app

`view/CheckRunFolder.jsx`, the dialog `check-run-folder`, a questionnaire ([Leading a person](dmt_core_principle.md#leading-a-person)): *Plan* (when no page said it), *Actions*, *Connections*, *Folder or zip*, *Confirm*; then what to do with it, step by step. Where it is saved is asked last, by the button of *Confirm*.

***Confirm* shows what goes into it, and nothing is written before it**: the plan (its version, whether it has changes not saved, how many of its actions), **read whole over the questionnaire** (*Read the plan…*, the document of [chk_impl_ui.md](chk_impl_ui.md#a-plan-read-as-a-document)); **the connections, chosen otherwise right there** (the same fields as in their step); each file with what it holds and whether a password is in it (`runFolderFileListOf`, the names `check_run_folder.py` writes).

Opened from:

- **Export** of the page of a plan, of the page of the plans, and of the page of an execution: a menu of the two ways a thing is handed on (`CheckHandOnMenu`), each saying what it makes: *As a pack…* (an execution: *Its report…*) and *For the execution tool…*;
- *Prepare a folder for the execution tool…* under **⋯** of the page of a plan;
- *For the execution tool…* of the page of the executions.

## The apis

| api | |
| --- | --- |
| `check/run-folder/preview { plan \| exec, pair? }` | what would be written, nothing written: its actions (`why`: the tool cannot run it), `pairList`, `sideList` (`throughList`, `chosen`, `isMissing`: its database is gone) |
| `check/run-folder/write { plan \| exec, pair?, through?, actionList?, description?, isSecretTaken, container: folder \| zip, path?, folderName? }` | written: `path`, or `exportId` for `check/run-folder/download`; `secretLackList`, the connections whose password is typed in the tool |

## Tests

- `backend/tests/test_check_run_folder.py`: what the folder holds, a pool, the passwords in or nowhere, a folder never written over, the plan of an execution, what is refused.
- **`rust-check-exec/tests/run_folder_test.py`: one plan holding every way an action is said, run by the Migration check, then by the tool from a prepared folder and from a zip of the execution's plan, in its fixed mode: every row the same.** Its mock databases answer nobody without a token, so the run succeeds only with what came in the folder; nothing the run writes holds it.
