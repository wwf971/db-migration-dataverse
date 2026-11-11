<!-- Deriving a plan from the migration schema and what was read of the two databases. Parent document: dmt_impl.md -->

# Plans: Design

A **plan** is the migration schema joined with what the two databases really are: everything an execution does, with nothing left to look up. It is derived (`plan/derive { source, target, category?, option?, name? }`, `dmt plan derive legacy cloud`), kept, and derived again when the schema or a database changes; an execution makes a locked copy of it ([The plan of an execution](dmt_impl_execution.md#the-plan-of-an-execution)).

```text
the migration schema (a category)   tables, mappings of tables / columns / option sets, how rows are found
what was read of both databases     entity sets, primary ids, navigation properties, what may be written;
                                    without one, what the items say (a warning: names guessed)
the options                         PLAN_OPTION_DEFAULT < the plan item of the schema < the call
        │ plan_derive (dmt/plan/derive.py)
        ▼
plan.yaml
  schema       { object, type, category, itemList: [{ key, itemId, versionId, hash }] }   what it was derived from
  source, target  { database, schemaDb, schemaRead: { hash, time, tableCount, isFromSchema?,
                    tableNameList: { time, itemList: [{ logical, name }] } } }
  option
  tableList    per mapping of tables: names resolved, match, write, rank, matchColumnList, relationship,
               columnList [{ source, target, kind, type, stepList, value?, lookup?, phase }], abandonList
  phaseList    prepare → extract → map → load → fixup, each a list of steps with dependsOn
  problemList  [{ level: error | warning | note, where, message }]
  isExecutable no error
  hash         of everything but id, name, note, time
```

## A table

**What a plan is derived against** is [what is known of each database](dmt_impl_schema.md#what-is-known-of-a-schema): every canvas of it joined, each table as it was read last. A side whose tables were not all read is planned against what the migration schema says (a warning naming them, `isFromSchema`): *Scan: tables of the migration schema* reads exactly what a plan needs. **The names of every table of each database, as they were listed last, are copied into the plan** (`schemaRead.tableNameList`) and stay as they are there, whatever the list of the database becomes; the copy of the plan an execution owns holds them too.

For each mapping of tables (not `isSkipped`), both tables are resolved in what was read of their database (`entitySet`, `primaryId`), and:

| `match` | rows found by | `write` (default) | |
| --- | --- | --- | --- |
| `guid` | the same id as the source | `upsert` | loaded with the ids of the source; the column mapped to the primary id gives it |
| `key` | `matchColumnList`, the source's columns through their operators | `none`, or `create-missing` | `none`: the rows exist in the target (users), only found to give an [id map](dmt_impl_execution.md#the-steps); `create-missing`: what is not found is created (a master table loaded without its ids) |
| `pair` | the ids of both sides | `associate` | an intersect table: one association per row, through the N:N relationship of the target whose intersect it is |

A table `isTableLevel` with no column mappings copies every column of the same name, except the system ones. A required column of the target mapped by nothing is a warning.

## A column

Each column mapping not abandoned (`kind: abandon`, no target, an `abandon` step) becomes `{ source, target, kind, type, stepList, phase }`, with both columns checked in what was read.

- **`createdon`** is written as `overriddencreatedon`, the one way to keep it (a note); **`createdby`, `modifiedby`, `modifiedon`**, and any column not valid for create, are left out (a note for the audit columns, restored after the migration: `plan-post`; a warning for others).
- **`statecode`, `statuscode`** are written after the load, by update (`phase: fixup`, option `stateSeparate`).
- **A default** writes its `value`; one without is an error.
- **A source longer than its target** with no `check-length` or `truncate` is a warning.

### Operators

`stepList` is applied in order to the value read (`dmt/plan/transform.py`); a step refusing a value raises a row error: the row is a dead letter with the reason.

| op | parameters | does |
| --- | --- | --- |
| `text` | `name`, `description` | nothing: a description, listed as a note ("described, not executed") |
| `choice` | `mapping` (key of a mapping-choice), `onMissing` | maps by the option set mapping, which the plan inlines as `map`; the values mapped to are checked against the option set of the target |
| `mapping` | `rows: [{ key, value }]`, `onMissing` | maps by the rows of the step |
| `digits` | | keeps the digits (`090-1234-5678` → `09012345678`) |
| `trim`, `lower`, `upper`, `null-if-empty`, `string`, `number`, `integer` | | as named |
| `replace` | `pattern`, `with`, `isRegex` | |
| `truncate` | `length` | |
| `check-length` | `max` | refuses a longer text |
| `check-required` | | refuses an empty value |
| `format` | `template` (`{value}`, `{column}` of the source row) | the columns named are read from the source too |
| `default`, `const` | `value` | a value when empty; always |
| `upn` | `domainMap { DOMAIN: domain }` or `domain` | `DOMAIN\user` → `user@domain` |
| `abandon` | | the column is not written |

`onMissing`: `fail` (a dead letter, the default), `null`; for `choice` and `mapping` also `keep` (the value as it is).

### Lookups

A column whose target is a lookup (or `kind: lookup`, or a column of the item naming `lookup`) refers to a table of the target: the item's `lookup`, else the targets the database names. Its target id is found by the **strategy** of the table mapping carrying that table:

| strategy | when | the target id |
| --- | --- | --- |
| `same-id` | the table is loaded with its ids (`match: guid`), or no mapping carries it (a warning: its rows must exist with the same ids) | the source value |
| `idmap` | the table is found by columns (`match: key`) | through its id map, made by its `map` step |

The navigation property (`{navigation}@odata.bind`) comes from what was read of the target; a lookup without one is an error.

## The order of loading

The rank of a table is one past the highest rank of the tables it looks up; a table looking up nothing has rank 1 (`rank_build`, as `migrationRankBuild` of cloud-dev-vis). A lookup closing a cycle, or of a table to itself, is not ranked: its column is written after the loads (`phase: fixup`) with a note.

## Phases and steps

```text
prepare   check.source, check.target       the connections answer (WhoAmI)
          check.schema                      the tables and columns the plan names are still what it resolved
extract   extract.{source table}            one per table of the source, its columns the union of what its
                                            mappings read; all side by side
map       map.{pair}                        a table found by columns: after its extract (write none) or its load
                                            (create-missing)
load      load.{pair}                       after its extract and what its lookups need: the load of a same-id
                                            table, the map of an idmap table; tables of one rank side by side
fixup     fixup.{pair}                      the columns of phase fixup, by update, after the load
```

The engine starts a step as soon as what it depends on is done, whatever its phase: the phases group the steps for people (and for `untilPhase`), the dependencies order them ([The engine](dmt_impl_execution.md#the-engine)).

## Options

| option | default | |
| --- | --- | --- |
| `batchSize` | 500 | rows per batch file, the task of a load |
| `extractPartitionCount` | 4 | id ranges of a table read side by side (1, 2, 4, 8, 16) |
| `maxConcurrency` | 8 | tasks in flight at once in an execution (each connection limits its own requests besides) |
| `taskRetryMax` | 3 | attempts of a task failing as a whole |
| `onLookupMissing` | fail | a lookup whose target is not found |
| `stateSeparate` | true | statecode / statuscode after the load |
| `sampleRate` | 1.0 | the share of the loaded rows a verification reads back |

## Where a plan lies

`plan/{id}/plan.yaml`. A plan is derived, not edited: `plan/update` changes its name and note only (outside its hash). `plan/list`, `plan/get`, `plan/remove` (the executions made from it keep their copies). `plan/derive { isSaved: false }` derives without keeping (`dmt plan derive --dry-run`).
