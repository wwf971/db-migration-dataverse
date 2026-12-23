<!-- The fixed format of the resources of Migration check input: dmt.check-input/1. What a file of each kind (a migration check plan kept in versions, a single one, a check action, a scope, an option set mapping) may hold, key by key; how a resource names another; a pack (dmt.pack/1, the container of every tool; dmt.check-input-pack/1 before); the rules a change of the format keeps, so a file written once is read by every version after it. The tool writing them: chk_impl_input.md. Parent document: chk_impl.md -->

# The Input Format: `dmt.check-input/1`

**This is the format other people write the resources of a migration check in, and it is fixed.** The tools behind it are refactored from time to time; a file of this format is not. It is declared in one module that imports nothing of those tools (`backend/dmt/check_input/input_format.py`), and translated into what the Migration check keeps today in one other (`backend/dmt/check/check_input_import.py`). When a plan, an action or a rule of the tool changes shape, the second module follows; the first, and every file written, stay.

| | |
| --- | --- |
| a resource | one YAML file: `{kind}/{id}.yaml`, in the input workspace (`input/`) and in a pack alike: **the same text** |
| kinds | `versioned-plan` · `plan` · `action` · `scope` · `choice-map` (`versioned-plan`: an addition of `/1`) |
| a pack | a zip of resource files and a manifest, `pack.yaml`; beside them what else the tool holds, each as its own file ([A pack](#a-pack)) |
| checked by | `resource_check` (a resource put in its form, refused where no list of the format holds what it says), `pack_read` (`input_pack.py`) |

## How the format changes

**A file written by any version is read by every later one.**

- **A key added** is optional, and its absence means what it meant before: still `/1`. A reader meeting a key it does not know leaves it out and says so (a note of the import: a file of a later tool, or a slip of the hand).
- **Anything else** (a key renamed, a meaning changed, a value taken out of a list) is a new number, `dmt.check-input/2`, and `resource_upgrade` reads `/1` into it. A reader meeting a number later than its own refuses the file, saying to update the tool; it never guesses.
- **The lists below are part of the format.** `backend/tests/test_check_input_import.py` holds each against the tool's own (the operators of a step with their parameters, the conditions of a filter, the ways a column is compared, a row found, a lookup and an option set compared, the kinds of action, `onMissing`): a change of the tool that the format does not say fails there, and is decided: translated in `check_input_import.py`, or the format given a new number.
- A file saying no `format` is read as this one (a file written by hand from this document).
- **The format has two readers, and both follow it.** The Migration check translates it into what it keeps (`dmt/check/check_input_import.py`); the [Migration check execution tool](chk_impl_exec_tool.md#the-plan-file) reads it by itself, in Rust (`rust-common/check/src/format.rs`: the same lists, the same refusals), and runs it without the Migration check. `rust-check-exec/tests/format_test.py` holds the lists of the second against `input_format.py`: a list changed here fails there until the tool follows.

## Every resource

```yaml
format: dmt.check-input/1
kind: action                 # versioned-plan | plan | action | scope | choice-map
id: hotl94n1rs               # given by the tool, never typed: lowercase letters, digits, "-"
name: Members                # a person's; may be empty (an action is then shown by its two tables)
description: ''              # optional
note: ''                     # optional
timeCreated: '2026-12-06T17:12:06.110+09:00'
timeUpdated: '2026-12-06T17:20:41.007+09:00'
# … then the keys of its kind, in the order written below
```

**A resource names another by its id, with the name it had**: `{ id, name }` (an option set mapping a rule goes through: `{ ref, name }`). The id finds it; the name is what is said when it is not found. What is not found is never an error of the file: it is said, what needs it is left out, the rest goes on (the principle: [dmt_core_principle.md](dmt_core_principle.md#the-model), *Depend by name*).

## A check action: `action`

One check of one pair of tables. **It carries its two tables**: each a description copied in once, so an action is read with nothing beside it.

```yaml
check: row-compare           # row-compare (the default) | row-count
source:                      # the table read from; {} while none is chosen
  table:
    logical: new_memberbasic
    name: 会員基本情報
    entitySet: new_memberbasics   # optional, as are primaryId, primaryName
    primaryId: new_memberbasicid
    primaryName: new_name
    columnList:
      - { logical: new_name, name: 名前, type: String }
      - { logical: new_contactmethod, name: 連絡方法, type: Picklist, choice: new_contactmethod }
      - { logical: new_areaid, name: エリア, type: Lookup, targetList: [new_area] }
  referredList: [ {table}, … ]    # optional: the tables its lookups compared by their records refer to
  choiceList:                     # optional: the option sets its columns use, copied with it
    - { name: new_contactmethod, displayName: 連絡方法, isGlobal: false, optionList: [{ value: 1, label: 電話 }] }
  from: { kind: database, databaseName: Legacy, time: '…' }   # where it was copied from: said, never followed
target: { table: …, referredList: …, choiceList: …, from: … }
rowSet: { idList: [3f2a…, 9c1e…] }     # row-compare, optional: the source rows read, by their ids; absent: every row
filter: {condition or group}            # optional: which source rows are checked (counted, of a row count)
targetFilter: {condition or group}      # optional: which target rows they are checked against (counted)
identify: { by: guid }                  # row-compare: how a source row finds its row in the target (one row)
columnList: [ {rule}, … ]               # row-compare: how each column of the pair is judged the same
batchSize: 500                          # row-compare, optional: its own batch size (1 to 100000)
isDisabled: true                        # optional: left out when a plan runs
```

| part | form |
| --- | --- |
| a column | `{ logical, name?, type?, choice?, targetList?, isRequired?, maxLength?, isValidForRead? }`. `type`: an attribute type as Dataverse names it; those the tools know: `Uniqueidentifier String Memo Integer BigInt Decimal Double Money Boolean DateTime Picklist MultiSelectPicklist State Status Lookup Customer Owner EntityName Virtual PartyList CalendarRules ManagedProperty`; another one is kept as it is said. `isValidForRead` is written only when false |
| `from` | `{ kind: database \| typed \| file, databaseName?, file?, time? }` |
| a condition | `{ column, op, value? }`, `op` one of `eq ne gt ge lt le contains starts-with ends-with in is-empty is-not-empty`; `in` takes a list, `is-empty` and `is-not-empty` no value |
| a group | `{ op: and \| or \| not, itemList: [condition or group] }`, nested 12 deep at most; `not` has exactly one item and holds when it does not (several are refused: put them in a group inside it). A group of no items is nothing: every row |
| `identify` | **a query answering exactly one row of the target for each source row** (none: missing, several: ambiguous, its values empty: not judged; [How a row finds its row](chk_impl_action.md#how-a-row-finds-its-row)). `{ by: guid }` the row of the same id; `{ by: key, columnList: [{ source, target, stepList? }] }` the row holding the same values in these columns (one, or several all of them), the source value through its steps first; `{ by: expression, expression }` (an addition of `/1`) the row the pairs of columns `{ source, target, stepList? }` joined in a group (`and`, `or`, `not` of one item, as a condition is) find. A key of no column and an expression of no pair are kept, half written: a problem of the action |
| a rule | `{ source?, target?, compare, … }`, one of the two columns at least; `compare` one of the five below; `note?` on any |
| `same` | nothing more: the two values the same as their type means it |
| `pipeline` | `stepList?`, `targetStepList?`: the target holds what the source value becomes through its steps (no `source`: a constant expected in the target). Additions of `/1`: `test?` (`same`, `contains`, `contained`), `as?` (`text`, `number`, `time`, `boolean`, `id`: what the two values are read as), or, in the place of all of these, `match`: a group whose leaves are comparisons `{ source?, target, stepList?, test?, as?, targetStepList? }` ([chk_impl_pipeline.md](chk_impl_pipeline.md)) |
| `lookup` | `lookup: { by: id, isNameChecked? }` · `{ by: name }` · `{ by: record, table?: { source?, target? }, match }`, `match` a group whose leaves are `{ source, target }`: columns of the two records referred to |
| `choice` | `choice: { by: value }` · `{ by: label }` · `{ by: map, map }`, `map` an option set mapping kept as a resource, `{ ref, name }`, or its own, `{ optionList: [{ source, target }], onMissing }` |
| `ignore` | `reason?`: the column is not compared |
| a step | `{ op, …its parameters }` (a parameter marked `!` is needed): `trim` · `collapse-space` · `lower` · `upper` · `half-width` (`isKana`) · `full-width` (`isAscii`) · `nfkc` · `digits` · `replace` (`pattern!`, `with`, `isRegex`) · `truncate` (`length!`) · `format` (`template`) · `upn` (`domain`, `domainMap`) · `round` (`digits`) · `date-only` (`zone`) · `string` · `number` · `integer` · `null-if-empty` · `default` (`value!`) · `const` (`value!`) · `check-length` (`max!`) · `check-required`; of a rule compared through steps alone (additions of `/1`): `lookup` (`column!`, `table`) · `option-label` |

What each of these means when it runs is the Migration check's to say ([chk_impl_action.md](chk_impl_action.md), [dmt_impl_etl_ops.md](dmt_impl_etl_ops.md)); the format fixes how it is written.

## A versioned migration check plan: `versioned-plan`

**A plan holding its history: the plan a person makes** (an addition of `/1`: a reader that does not know the kind leaves its file out with a note, and reads the rest). It holds its actions, each whole, in every version, so a version is the plan as it was and nothing beside it.

```yaml
format: dmt.check-input/1
kind: versioned-plan
id: hozamh69rt
name: Members and areas            # what its latest version calls it (description, note: the same)
timeCreated: '…'
timeUpdated: '…'                   # when its latest version was written last
versionList:                       # its history, the first first: linear, each made from the one before it
  - time: '…'                      # when it was written last
    alias: first draft             # optional: a name people give it, 1 to 64 characters, one version each, never "head"
    note: ''                       # optional: what it is, said when it was kept as it is
    isLocked: true                 # kept as it is: every version but the last is (a file saying otherwise is put so);
                                   #   the last too once it is kept, until a change makes the next one
    plan:                          # the plan as it was then
      name: Members and areas
      description: ''              # optional, as is note
      source: { name: Legacy }     # as a single plan says them: its two sides, its options, its scopes
      target: { name: Cloud }
      option: { batchSize: 1000 }
      actionList:                  # its actions, in the order they run, each whole
        - { id: hozamh6abc, name: Members, check: row-compare, source: {…}, target: {…}, identify: {…}, columnList: […] }
      scope: { source: { table: { id: …, name: … } } }
  - …
```

- **An action of a version is an action of the format** ([A check action](#a-check-action-action)) with its `id`, its `name`, `description?`, `note?` beside its keys: an id its own within the plan, given by the tool, and the same from version to version (what two versions are matched by). A plan holds an id once.
- **The history is linear and only its last version is ever changed**: what the format says of it, so whoever reads the file knows the versions before the last as they were kept. How a tool keeps them is its own (Migration check input: the general version system, [A versioned plan](chk_impl_input.md#a-versioned-plan)).
- What it names (its scopes, the mappings its rules go through) is what any of its versions names.

## A migration check plan: `plan`

**A single plan** (*Migration check plan (single)*): one version, naming the actions it runs, each kept as a resource of its own.

```yaml
source: { name: Legacy, note: '' }       # what each side is called: words only
target: { name: Cloud }
option: { batchSize: 1000, pageSize: 500, maxConcurrency: 4, sampleMax: 100, retryMax: 3 }   # each optional
actionList:                              # in the order they run: actions kept as resources of their own
  - { id: hotl94nio5, name: エリアの件数 }
  - { id: hotl94n1rs, name: 会員基本情報 → 会員情報 }
scope:                                   # optional: what is of concern on each side
  source: { table: { id: hotl94onqv, name: 会員まわり }, choice: { id: …, name: … } }
  target: { table: { id: …, name: … } }
```

- **A plan holds no database**: its two sides are names. Whoever runs the check binds each to a database there.
- **Its actions are not in it**: it names them, so one action stands in several plans. An action it names twice is refused.
- Options: `batchSize` 1 to 100000, `pageSize` 1 to 5000, `maxConcurrency` 1 to 64, `sampleMax` 0 to 5000, `retryMax` 1 to 10; one left out is decided by the tool running the plan.

## A scope: `scope`

```yaml
type: table                  # table | choice (option sets)
itemList:
  - { logical: new_building, name: 建物, groupList: [g1] }   # by logical name, the display name beside it
  - { name: 設備 }                                            # by display name alone
groupList:
  - { id: g1, name: Masters, description: '' }
```

An item names a logical name, a display name, or both. A group is a subset: what an item is in is kept on the item; the name of a group is its own in its scope, never `all`, and holds none of `: { } ,` (the model: [dmt_core_scope.md](dmt_core_scope.md)).

## An option set mapping: `choice-map`

```yaml
source: { choice: new_contactmethod, displayName: 連絡方法, table: new_memberbasic, column: new_contactmethod,
          optionList: [{ value: 1, label: 電話 }, { value: 2, label: メール }] }     # all but `choice` optional
target: { choice: new_preferredcontact, optionList: [{ value: 10, label: 電話 }] }
optionList:                  # value of the source → value of the target; null: written as nothing
  - { source: 1, target: 10 }
  - { source: 3, target: null }
onMissing: fail              # a source value the list lacks: fail (the row cannot be judged) | null | keep
```

`table` and `column` say where an option set was copied from, for a reader; nothing follows them.

## A pack

**What a person chose of the input workspace, written as one zip they send: a pack, the container every tool writes** (`dmt.pack/1`, [dmt_impl_pack.md](dmt_impl_pack.md); its resources of the tool written by `input_pack.py`):

```text
{name}.zip
  pack.yaml               { format: dmt.pack/1, name, description, written: { time, by, version },
                            entryList: [{ type, kind, id, name, file }], lock? }
  lock.yaml               a locked pack: the hash of every other file (dmt_impl_pack.md#a-locked-pack)
  versioned-plan/{id}.yaml  a versioned plan, its history in it
  plan/{id}.yaml          each resource as its file in the input workspace
  action/{id}.yaml
  scope/{id}.yaml
  choice-map/{id}.yaml
  resource/{kind}/{key}.yaml|.zip      a base resource: its resource file (dmt.resource/1, dmt_impl_file.md)
  plugin/{plugin}/{what}/{id}.yaml     a thing a plugin of the tool keeps: its file (dmt_core_plugin.md)
```

- **The files are the truth, the manifest a table of contents**: a resource the manifest names and the zip lacks (or the reverse) is a note, never a refusal.
- **`entryList` says everything the pack holds, in the order the person put it, each under the name it was given for the pack** (`type`: `input`, a resource of the tool; `resource`, a base resource; `plugin`, a thing of a plugin: [Entries](chk_impl_input.md#entries)). A pack without `entryList` is read in the order of its kinds.
- **A pack of the format before, `dmt.check-input-pack/1`**, has the same layout (its `resourceList` the resources of the tool alone) and is read as one; a later number of either is refused, saying to update the tool. The resources of the tool inside keep their fixed format, `dmt.check-input/1`, whatever the container.
- **Beside the resources of the tool it may carry files of two other formats**, each read by what owns the format and never by this one: a base resource under `resource/` (a connection, a pool, a database with what was read of it, a scope of a database), a thing of a plugin under `plugin/`. A reader that does not know them leaves them out with a note, as it does any entry that is no resource.
- **A pack may be locked** (`isLocked` of `check-input/pack/export`): then every reader checks the hash of every file and says, in red, when one does not hold: the input tool, the Migration check (*From an input pack…*), the Migration check execution tool ([The check](dmt_impl_pack.md#the-check)). A locked pack is never changed; only an unlocked copy of it is made.
- **Read entry by entry**: a file the format refuses is said with why and the others are read; an entry that is no resource is a note.
- **A resource of the tool is also written, and read, as a file on its own**: an export asked for as YAML files writes each resource chosen as its file, under a file name the person gives ([YAML files instead of a pack](dmt_impl_pack.md#yaml-files-instead-of-a-pack)), and a YAML file saying this format and its kind is read as a pack of one (`pack_read`); what the format refuses of it is refused in words.
- **Refused whole**: no zip, no `pack.yaml`, a manifest of another format or of a later number, an entry naming a place outside the pack.
- What a resource of a pack names and the pack lacks is said by whoever reads it, and nothing is refused for it.

## Tests

`backend/tests/test_check_input.py` (`TestFormat`: a resource put in its form and staying so when read and written again, what no list holds refused, a later format said, the other kinds; `TestPack`: what a pack may not be; `TestEntry`: a pack carrying base resources and things of plugins) and `backend/tests/test_check_input_import.py` (the lists of the format held against the tool's); `backend/tests/test_check_input_version.py` (`TestHistory`: a versioned plan put in its form, every version but the last kept, an alias one version's; `TestPackOfHistory`: its history carried by a pack). `rust-check-exec/tests/format_test.py` (the lists as the Migration check execution tool reads them, against this module) and `rust-check-exec/tests/reference_test.py` (a plan of this format run by that tool and by the Migration check: every row judged the same).
