<!-- How a YAML file the tool writes keeps what a person wrote in it: the text before with only what changed rewritten, by react-doc's YAML utilities run through their runner (Node.js, or the app's own Electron run as Node), else the backend's own dump, said. The bridge in the backend, the runner bundled by the build, where it is found, how it is tested. Parent document: dmt_impl.md. Its users: the resource files (dmt/file/), every YAML file a person may open and edit -->

# A YAML File a Person Edits

**A YAML file the tool writes and a person may open, comment and keep in git is written so that what the person wrote around the values stays as it was**: their comments, the order of their keys, their quoting, their blank lines. Parsing the file, changing the value and dumping it again would lose all of it, and the diff of a save would cover the whole file. So a file that is there already is written as **the text before, with only the lines of what changed rewritten**.

That is what react-doc's YAML utilities do (`@react-doc/main/doc_page_impl_yaml_utils.md`, *A whole value*: `yamlTextUpdateBuild`), and the tool uses them, never a second implementation: they are TypeScript on the `yaml` parser of npm, and the backend is python, so it runs them as **a process of its own**, react-doc's runner (`main/frontend/plugin/doc-yaml-runner.ts`: one request as JSON on stdin, one answer on stdout).

```text
backend/dmt/util/yaml_text.py        yaml_text_write(value, text_before) → { text, isKept, why }; yaml_text_read(text)
app/script-build/yaml-runner-build.js   the runner bundled by esbuild, yaml inside: build/yaml-runner/yaml-runner.cjs
app/electron/main.js                 gives the backend its runtime and its runner (DMT_NODE_RUNTIME, DMT_YAML_RUNNER)
```

## Writing

**`yaml_text_write(value, text_before=None)`** answers `{ text, isKept, why }`:

| given | text | isKept |
| --- | --- | --- |
| `text_before`, and the runner runs | the text before, only what differs rewritten: a scalar on its line (its comment kept), a key added after the key before it, a key gone with its comments, an item of a list matched by its `id` (else `key`, else its place) and moved with its comments; what cannot change by lines (another type, a string of several lines) rewritten whole where it stands | true |
| no `text_before` (a new file) | the backend's own dump (`yaml_dump`: block style, unicode, the keys in the order given) | false, `why`: there was no text before |
| no runner, no runtime, a runner taking longer than 20 s or answering nothing readable | the dump | false, `why` says which |
| a text before that does not parse, a refusal of the runner | the dump | false, `why`: the reason of the runner |
| what the runner wrote does not read back as the value | the dump | false, `why` says so |

- **Nothing raises for a missing runtime**: a machine without Node.js writes the file as before, and says so; whoever writes the file passes `why` on (a save saying the comments were not kept).
- **What is written always reads back as the value**: the runner checks its text, and the backend reads it again (`yaml_text_read`) before it is taken; otherwise the dump.
- **Read and written as the backend reads**: the runner is asked for YAML 1.1 with times as text (`RUNNER_OPTION`), what PyYAML's safe loader reads, so a string `yes` or `12` is written quoted, and a date the person wrote unquoted stays as it was. `yaml_text_read` is that loader, a time read as the text it is (the tool keeps times as strings): read every file a person may edit with it.
- `value` is plain data (what JSON holds); a mapping's keys are strings.

## Where the runner is

| | the runner | the runtime |
| --- | --- | --- |
| the app, packaged | `resources/yaml-runner/yaml-runner.cjs` (`DMT_YAML_RUNNER`, set by the main process) | the app's own executable, run as Node (`DMT_NODE_RUNTIME` = its path, started with `ELECTRON_RUN_AS_NODE=1`) |
| the app from the source | `app/build/yaml-runner/yaml-runner.cjs` | the Electron of `app/node_modules`, the same way |
| the cli, a test, `dmt serve` started by hand | `DMT_YAML_RUNNER`, else `app/build/yaml-runner/yaml-runner.cjs` | `DMT_NODE_RUNTIME`, else `DMT_NODE`, else `node` on the path (Node.js 18 or later) |

The runner is made by every build of the app (`run-build.js`, before packaging: [dmt_impl_build.md](dmt_impl_build.md)) and by hand with `npm run build:yaml-runner` in `app/` (`node script-build/yaml-runner-build.js`): esbuild bundles react-doc's `doc-yaml-runner.ts` (react-doc found as the renderer's build finds it: `DMT_REACT_DOC`, then `reactDoc.pathCandidateList`) with the app's own copy of `yaml` into one CommonJS file, which needs neither react-doc nor `node_modules` where it runs. It is not kept in git (`build/`). A change of react-doc's utilities reaches the app by building the runner again.

The process is started through `dmt/util/process.py` (`windowless_kwargs`: no console window on Windows), waited for at most `RUNNER_TIMEOUT_SEC`, one per file written.

## Tests

`backend/tests/test_yaml_text.py`: without a runner, the dump and why (no text before, no runner, no runtime), times read as text; with Node.js and the runner (the one built, else one bundled into a folder of the test from react-doc and the app's `node_modules`; skipped without them): comments, blank lines and the order kept while a scalar changes and items move and are added, the text unchanged for the same value, written as PyYAML reads it (`yes`, `12` quoted, a date kept), a text that does not parse giving the dump, and the app's own Electron running it as Node. The utilities themselves are tested in react-doc (`main/frontend/plugin/doc-yaml-edit.test.js`, the runner included).
