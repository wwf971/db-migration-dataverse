<!-- The migration plan: operator nodes and actions with dependencies, derived from a migration schema. Parent document: dmt_core.md -->

# Migration Plan

A **migration plan** (`/mig-plan/{id}`) says **how** a migration happens, completely: every check before it, every batch of records, what is done when something goes wrong, what is checked after it. It is derived from one migration schema and is data: nothing an execution does is decided while it runs.

A plan is made of two things:

- **operator nodes**: what records go through: read a table of the source, convert a row by its table map, write a row into the target, find rows by key, check a connection;
- **actions**: the units of work an execution runs, each using operator nodes, each **depending** on other actions. What depends on nothing left undone may run, so **the dependencies decide what runs side by side**.

```text
group: checks              check-connection ×2   check-account ×2   check-schema ×2
          │
group: idmap               idmap-build systemuser          (a table found by key, before what looks it up)
          │
group: migrate new_area    batch ×16  ▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦    one action per range of ids: read → convert → write
          │
group: migrate new_member  batch ×16  ▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦    after the tables it looks up
          │
group: fixup new_member    batch ×16  ▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦▦    status, lookups closing a cycle: by update
          │
group: post                count-compare per table
```

## Operator nodes

`{ id, kind, label, side?, table?, ... }`, one per thing a record goes through, shared by the actions that use it:

| kind | id | holds |
| --- | --- | --- |
| `read` | `read.{table}` | a table of the source: entity set, primary id, the columns read (the union of what its map reads) |
| `convert` | `convert.{table}` | a table map compiled: per column the target, the type, the steps, an option set map inlined, a lookup with how its target id is found (`same-id`, or `idmap` naming its operator), the phase (`main`, or `fixup`: written after) |
| `write` | `write.{table}` | a table of the target: entity set, primary id, the columns written, the columns compared, `create` under [the rule of a record](dmt_core_mig_exec.md#a-record) |
| `idmap` | `idmap.{table}` | a table found by key: the match columns of both sides and their steps |
| `associate` | `associate.{table}` | an intersect table: the N:N relationship of the target, both navigation properties |
| `check` | `check.{what}.{side}` | a connection answers; every account bound answers and as whom; the frozen tables are still what the database has; how many rows a target table holds already |

### Operators

The steps of a column (`stepList`), applied in order to the value read; a step refusing a value fails the record (it is logged with the reason). **They are the ETL operators, a module of their own that the check actions use too** ([dmt_impl_etl_ops.md](dmt_impl_etl_ops.md#the-operators): the full list, each with its parameters and an example): of a text (`trim`, `lower`, `upper`, `half-width` 全角→半角, `full-width`, `nfkc`, `digits`, `replace`, `truncate`, `format`, `upn`), of a number or a time (`round`, `date-only`), of any value (`string`, `number`, `integer`, `null-if-empty`, `default`, `const`), refusing a value (`check-length`, `check-required`), and `map`, what an option set map becomes, inlined (`optionList`, `onMissing`).

## Actions

```text
{ id, kind, label, group, dependsOn: [action or group ids], operatorList: [operator ids], param,
  isPerRun?, onError: { retryMax, then: pause } }
```

| kind | param | does |
| --- | --- | --- |
| `check-connection` | `side` | the first connection of a side answers |
| `check-account` | `side` | every account bound to the side answers, as whom; two accounts as one user is a warning. **Done again by every run** (`isPerRun`), since the accounts bound may change between runs |
| `check-schema` | `side` | the tables and columns the plan names are still what the database has (read now): a difference fails it |
| `check-target` | `table` | how many rows the target table holds already (records of the same id will be compared, never overwritten) |
| `manual` | `text` | something a person does and says done (switching off the plugins of the target, telling the users): the actions after it wait |
| `idmap-build` | `table` | reads the match columns of every row of the target and of the source: the id map of a table found by key |
| `batch-migrate` | `table`, `range { index, count, lo, hi }` | the records of one range of ids: read → convert → write, a page at a time |
| `batch-associate` | `table`, `range` | the rows of an intersect table, as associations |
| `batch-fixup` | `table`, `range` | the columns of phase `fixup` of the records its batch created, by update |
| `count-compare` | `table` | the records read against their outcomes: every one created, the same, a conflict or failed, none lost |

### Batches

A table is cut into `rangeCount` **ranges of ids** (config `migPlan.rangeCount`, 16 by default), in the order the database keeps ids, so the plan cuts without reading a row; each range is one action. (`range_list_fixed` of `dmt/run/id_range.py`; a check cuts by the same module, by scanning the ids when it is about to check a table: [Batches](chk_impl.md#batches).) Records of one range are read and written `pageSize` at a time; a page is the unit an action [stops and resumes at](dmt_core_mig_exec.md#pausing-in-the-middle-of-an-action).

### Groups

The actions doing one thing to one table are one **group** (`{ id, kind, label, table?, actionIdList }`): its 16 batches, drawn compact, a cell each (a heatmap of their states). A dependency may name a group: every action of it. Groups are `checks`, `manual`, `idmap`, `migrate.{table}`, `associate.{table}`, `fixup.{table}`, `post`.

### Dependencies

| an action | waits for |
| --- | --- |
| everything | the `checks` (and the `manual` actions placed before the migration) |
| a batch of a table | the `idmap-build` of every table found by key it looks up; the `migrate` group of every table it looks up by the same id (a lower rank) |
| a fixup batch | its own batch, and the groups of the tables its deferred lookups refer to |
| an association batch | the `migrate` groups of both tables |
| `count-compare` | the groups of its table |

A lookup closing a cycle, or of a table to itself, does not order the tables: its column is written by the fixup. The rank of a table is one past the highest rank of the tables it looks up.

## When something goes wrong

| what | what happens |
| --- | --- |
| a record a step refuses, the target refuses, whose lookup is not found | the record **fails**: logged with the reason; the action goes on |
| a record found in the target with other values | a **conflict**: logged with every column that differs, never overwritten; the action goes on |
| an action failing as a whole (the network, throttling beyond the retries) | tried again up to `retryMax`; then it fails and the execution **pauses** |
| too many records failing or in conflict (`abnormal: { failRate, conflictRate, minCount }`) | the action stops after its page, the execution pauses saying so: an abnormality is a person's decision |
| a check failing | the execution pauses before anything is written |

## Options

`{ rangeCount, pageSize, maxConcurrency, retryMax, abnormal: { failRate: 0.05, conflictRate: 0.5, minCount: 50 }, stateSeparate: true, bypassPlugin: false, manualList: [{ id, label, text, place: before | after }] }`: defaults from the config ([dmt_core_config.md](dmt_core_config.md#the-keys)), given when a plan is derived, kept by it. `manualList` is how a person adds a manual action; derived again, the plan keeps them.

## Deriving, problems

`mig-plan/derive { schema, name?, option? }` reads the schema (each item at its head, recorded with its version) and compiles it: names resolved in the frozen readings, lookups ordered, columns of phase `fixup` set apart (`statecode`, `statuscode` when `stateSeparate`; cyclic lookups), `createdon` written as `overriddencreatedon`. What cannot be resolved is a problem of the plan (`{ level: error | warning | note, where, message }`); a plan with an error is not executable. Derived again, the plan is a new version of its item; the executions made from an earlier one keep it.

## In the app

The page of a plan: the **scenes of its actions** (card diagram flexible switch): the groups laid out by their dependencies, each batch group a heatmap of its actions; a group opens on its actions, an action on the chain of its operator nodes (read → convert → write, the steps of each column). **The scenes are narrowed by a table scope of each side** ([dmt_core_scope.md](dmt_core_scope.md#narrowing-a-view): the chips *Source* and *Target* in the bar of the viewport, remembered as the view `mig-plan:{id}:source` / `:target`; `migPlanScoped` of `graph/mig-plan-scenes.js`): a table of the plan is kept when its source table is of the source scope and its target table of the target scope; its groups and actions are kept with it, the actions of no table (the checks of a connection) always; a group that a kept table's group or action waits for and that is outside the scopes stands as a card saying so (*outside the scope: waited for*), so what a kept group waits for is never hidden; what a group of no table waits for in general (the checks after the migration wait for every table) goes with the tables. Beside it: the options, the problems, *Derive again*, *Execute*.

## The apis

`mig-plan/list`, `mig-plan/get { id }`, `mig-plan/derive { schema, name?, option?, id? }` (with `id`: derived again into that plan), `mig-plan/update { id, name?, note? }`, `mig-plan/remove`. Implementation: `backend/dmt/mig/mig_plan.py`.
