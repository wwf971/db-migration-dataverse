<!-- The semantic config of the app: a frontend object of layers, stacked. Parent document: dmt_core.md. The general design of config objects is react-doc's package app-config (package/app-config/doc/README.md); machine settings and the remembered shape of the app are dmt_impl_config.md. -->

# Config

**What the app is set to, about what it does**: whether the example is shown, how a migration plan cuts a table into ranges. It is a **config object**: a frontend object of the type `app-config.config` of react-doc's package `app-config`, in the doc page of the workspace, beside the workspace object. Its items are **config layers**; the layers are **stacked**, and the stack gives the final config.

Three kinds of configuration, kept apart because they answer to different things:

| | what | where | document |
| --- | --- | --- | --- |
| **config** (this one) | the semantics of the app: what is shown, the defaults of what is made | the config object of the workspace | this document |
| machine settings | what a machine needs before any workspace is open: certificate trust, where react-doc is | `{data}/config.yaml` | [dmt_impl_config.md](dmt_impl_config.md#settings) |
| remembered shape | the size of the window and panes, what is folded | `{data}/ui-state.json` | [dmt_impl_config.md](dmt_impl_config.md#remembered-state) |

## Layers, partitions, the stack

```text
config object (type app-config.config)
  item/shared/   partition shared: tracked by git, what everyone working on the workspace shares
    layer team         { label, order: 0, value: { migPlan: { rangeCount: 32 } } }
  item/local/    partition local: kept out of git, this checkout's own (the default)
    layer main         { label: Local, order: 0, value: { example: { isHidden: true } } }

final = the declared defaults ◀ shared/team ◀ local/main           (later wins)
```

- A **layer** is one item (`config-layer`, yaml): `{ label, order, isDisabled?, value }`, `value` a nested mapping (`example: { isHidden: true }` sets `example.isHidden`).
- A **partition holds any number of layers**; within it they stack by `order`, then by key.
- **Partitions stack in the order of the object** (`partitionOrder` in the metadata of its entry), else the order of the type (`shared`, then `local`).
- **The simple case is one layer**: `local/main`, made by the first value a person sets. Nothing else need exist; with no object at all the config is its defaults.
- A value is taken only for a **declared key**, of its type; anything else is a problem of the layer (stale, wrong type), shown and never used, so the layer below gives the value.
- **What each key is and where its value came from** is answered with the value (`sourceByKey`: the layer, or the default).

The rules are react-doc's (package `app-config`, `doc/README.md`): the page and the tool stack alike; the tool mirrors them in `dmt/core/app_config.py`, checked against the cases the package ships with (`app-config-case.json`); its Rust version (`rust-core/src/app_config.rs`) takes them from react-doc's Rust core, held to the same cases, so a problem of a layer is said in react-doc's words there.

## The keys

Declared once, in `backend/dmt/core/app_config_declare.yaml` (key, type, default, label, description, group). **The group of a key is the section of the settings it is shown in** ([The settings](dmt_impl_ui.md#the-settings)): `general` and `example` are shared by every tool; a group named after a tool (`migration`, `check`) is that tool's own, listed apart and only by an executable holding it. The tool writes the declaration into the object too (a `config-declare` item), so the object explains itself in a doc page.

| key | type | default | |
| --- | --- | --- | --- |
| `language.default` | enum (`system`, `en`, `ja`) | `system` | the language the app is shown in until a person chooses one in the header line, which is then remembered: `system` is the language of the system, and Japanese when the system's is neither English nor Japanese or cannot be told ([dmt_impl_ui.md](dmt_impl_ui.md#languages)) |
| `example.isHidden` | boolean | `false` | every resource of every example instance (the partition `example`) is left out of the side panel, the landing pages and the lists of every tool; a path to one still opens it. Switched by *Example data* on a landing page and in *Settings › Example data* |
| `migPlan.rangeCount` | number (1–256) | `16` | the ranges of ids a migration plan cuts each table into, unless it says another: one batch action each ([dmt_core_mig_plan.md](dmt_core_mig_plan.md#batches)) |
| `migPlan.pageSize` | number (1–5000) | `500` | the records a batch action reads and writes at once |
| `migPlan.maxConcurrency` | number (1–64) | `8` | the actions run at once when nothing binds accounts |
| `check.batchSize` | number (1–100000) | `1000` | the rows of a batch when a migration check cuts a table into batches, as it is about to check it; a migration check plan and an action may say another ([chk_impl.md](chk_impl.md#batches)) |
| `check.maxConcurrency` | number (1–64) | `4` | the batches of a migration check execution going at once; a migration check plan may say another |
| `check.columnMatchExcludeList` | string-list | `[createdby, createdon, modifiedby, modifiedon]` | the columns never proposed for comparison when the columns of a pair of tables are matched, by logical or display name ([dmt_impl_suggest.md](dmt_impl_suggest.md#columns)); the value taken out of a layer gives the default back |

## The apis

`app-config/get` (`{ value, sourceByKey, layerList, declareList, problemList }`), `app-config/set { key, value, layer? }` (into the layer named, else the top layer of the default partition, made when there is none; `null` removes the value from that layer), `app-config/layer/create { partition, label, order }`, `app-config/layer/update { layer, label?, order?, isDisabled? }`. In the app: **Settings…** in the menu of the header line: every key with its value and where it came from, changed in the layer chosen.
