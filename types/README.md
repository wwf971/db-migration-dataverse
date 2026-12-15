<!-- The type system (types/: python/ and rust/ built, case/ the cases both run): what a type is and how it is declared (one file a version), what an item of it must hold (a schema, checks given by code), how data says its type, the types a type is made of and how one type is given where another is asked for, a type narrowed by a condition, versions and what each version still reads, the check of a value (problems, never an exception), the set of types of a program, the same functions in each language held together by shared cases, what it is not. General: it knows nothing of the program using it. -->

# The type system

**A type says what a piece of data is**: its format, how it is checked, its versions and what each still reads, and the types it is made of. A program declares its types once, in files; whatever writes, reads, hands on or asks for data then goes by the declaration, in any language the program is written in.

> **Status: built in python; Rust to come.** What is built is said in [Status](#status), and this line goes when the table there is all *built*.

```text
a type ── declared in one file a version ──────────▶  shop.order/2
   │  format    what data of it must hold (a schema), what code checks beyond it
   │  made of   the types inside it, each at a place of its data          shop.address/1, shop.order-line/1
   │  versions  what this version still reads of the ones before          /1, through an upgrade
   ▼
a value ── says its type itself (format: shop.order/2)
   checked against it: problems said, each at its place, never an exception
   given where another type is asked for: the same type, an older version it reads,
   a part of it (the type asked for is inside it), a type narrowed from it
```

| concept | what it is | where |
| --- | --- | --- |
| **type** | a name and a version, with what data of it holds | [A type](#a-type) |
| **form** | what a value of it is: data, a text, bytes, a folder of files | [A type](#a-type) |
| **schema** | what data of a type must hold, in a small fixed language | [The schema](#the-schema) |
| **check** | what a schema cannot say, given by code under a name | [Checks given by code](#checks-given-by-code) |
| **made of** | the types inside a type, each at a place of its data | [Made of](#made-of) |
| **narrowed type** | another type, under a condition its data says | [A type narrowed](#a-type-narrowed) |
| **version** | a whole number, raised when a reader of the version before would read it wrongly | [Versions](#versions) |
| **given where asked** | whether, and how, a value of one type serves where another type is asked for | [Given where asked](#given-where-asked) |
| **type set** | the types a program has declared, read from its folders | [The type set](#the-type-set) |

## Principles

**1. A type is declared, never implied.** What data of a type holds is a file anyone reads, not what the code that happens to write it does. Code that writes a value and code that reads one are both held to the declaration.

**2. Data says its type.** A value kept or handed on as a thing of its own carries `format: {id}/{version}`. Nobody guesses a type from where a value lies or from what its keys look like.

**3. What does not hold is a problem, never an exception.** A check answers what is wrong and where, in words, and goes on to the rest of the value. Whoever asked decides what a problem means for it.

**4. A version is a promise to readers.** A change that an older reader would read wrongly is a new version, and the new version says what it still reads of the ones before. Nothing else decides whether two programs understand each other.

**5. What a type is made of is said once.** The schema says where another type stands inside; what a type is made of is read from there, never listed a second time beside it.

**6. The same in every language.** A declaration is a file; the functions over it have the same names and the same answers in each language, held together by cases both run.

**7. It knows nothing of the program.** No word of what the program is about, no item, no store, no file layout of an application. A type id is a text to it, and so is whoever declared it.

## A type

**A type is declared in one file a version** (`{name}.{version}.yaml`, in a folder the program names: [The type set](#the-type-set)):

```yaml
format: types.type/1
id: shop.order                  # lowercase words joined by dots and hyphens; its first word is whoever declares it
version: 2
label: Order
description: what a customer ordered, line by line
form: data                      # data | text | bytes | folder
lang: [yaml, json]              # data, text: the languages a file of it is written in
schema:                         # form data: what it holds (below)
  type: object
  required: [id, lineList]
  properties:
    id: { type: string, pattern: "^[a-z0-9]{10}$" }
    state: { enum: [open, paid, sent] }
    address: { $type: shop.address/1 }
    lineList: { type: array, items: { $type: shop.order-line/1 } }
checkList: [shop.order.total]   # what a schema cannot say: checks given by code under these names
reads:                          # the versions before that a reader of this one still reads
  - { version: 1, by: upgrade, note: "a line had no unit: taken as piece" }
readBy: []                      # the versions before whose readers read data of this one correctly
file: { extension: .order.yaml }
```

| key | |
| --- | --- |
| `id`, `version` | its name and its version; `{id}/{version}` names it everywhere (`shop.order/2`) |
| `label`, `description` | how a person names it; a sentence saying what it is |
| `form` | `data`: structured data (maps, lists, texts, numbers), written as YAML or JSON. `text`: a text in a language of its own (`lang: [sql]`). `bytes`: anything else in one file (`mediaType`). `folder`: files under one folder, each of a type ([Made of](#made-of)) |
| `schema` | of `data`: what it must hold |
| `checkList` | checks beyond the schema, by name |
| `reads`, `readBy` | what it has in common with the versions before ([Versions](#versions)) |
| `file` | how one value of it is written as a file of its own: its extension; a folder as one archive |

**How a value says its type:**

| form | |
| --- | --- |
| `data` | the key `format` at its top: `format: shop.order/2`. A value without it is of no type until whoever holds it says one |
| `text`, `bytes`, `folder` | it cannot say it itself: whoever holds it says its type beside it |
| a part of a value | it says nothing: the type holding it says what it is (`address` of an order is a `shop.address/1` because the schema of the order says so) |

## The schema

**What data of a type must hold is written in a small part of JSON Schema, fixed, and one keyword of its own:**

| keyword | |
| --- | --- |
| `type` | `object`, `array`, `string`, `number`, `integer`, `boolean`, `null`, or a list of them |
| `properties`, `required`, `additionalProperties` | the keys of a map. A key the schema does not name is allowed unless `additionalProperties` is `false`: what a later version adds is still read |
| `items`, `minItems`, `maxItems` | the elements of a list |
| `enum`, `const`, `pattern`, `minLength`, `maxLength`, `minimum`, `maximum` | a value |
| `anyOf` | one of several shapes |
| `description` | words for a reader; checks nothing |
| **`$type`** | **the value at this place is of another type**: `{ $type: shop.address/1 }`. It is checked as that type says, and it is how a type is made of others |

**A keyword outside this table is refused when the declaration is read**, in every language alike: a keyword one implementation checks and another passes over would make them answer differently for the same value.

## Checks given by code

**What a schema cannot say is a check with a name, given by code** (`checkList`: a total that must be the sum of its lines, a key that must name a line there is). A check is a function of the value alone: it reads nothing else, changes nothing, and answers problems.

- It is given to the type set under its name, in each language that has it (`check_give(name, fn)`).
- **A check a program was not given is said, never passed in silence**: the answer holds a problem `check-not-given` naming it, so a value checked where a check is missing is never taken as checked whole.

## Made of

**A type is made of the types its schema names by `$type`, each at the place it stands** (a folder: of the types of its files, `fileList: [{ path: "line/*.yaml", type: shop.order-line/1 }]`). It is read from the declaration, and it nests: an order holds lines, a line holds a product.

```text
shop.order/2
  /address          shop.address/1
  /lineList/*       shop.order-line/1          * : every element of a list, every value of a map
      /product      shop.product/1             so  /lineList/*/product  reaches shop.product/1 from an order
```

| | |
| --- | --- |
| `made_of(type)` | the types directly inside it, each with its place: `[{ at, type, isMany }]` |
| `reach(from, to)` | every way from one type to another inside it, through the types between: `[{ at, isMany }]`; none: not inside it. A type naming itself somewhere inside (a tree) is walked once |
| `part_list(value, to)` | the parts of a value that are of the type asked for: `[{ at, value }]`, the places said as they are in this value (`/lineList/3/product`) |

A part is checked with the value holding it: a problem inside a part is said at its place in the whole.

## A type narrowed

**A narrowed type is another type under a condition its data says.** It has no format of its own: its values are values of the type it narrows, and say that type in `format`.

```yaml
format: types.type/1
id: shop.order-paid
version: 1
label: Paid order
narrows: shop.order/2
where:
  - { at: /state, equals: paid }     # equals | in: [..] | exists: true | false, each at a place of the data
```

- A value is of the narrowed type when it is of the type narrowed **and** its data meets every condition (`is_of(value, type)`).
- A narrowed type has no schema, no versions and no file of its own; it follows the type it narrows.
- It is for whoever asks: *an order* and *a paid order* are the same data, and something that only works on paid ones asks for the narrowed type, so what does not qualify is never offered to it.

## Versions

**The version of a type is a whole number, and it is raised only when a reader of the version before would read the data wrongly.**

| a change | |
| --- | --- |
| a key added that may be absent, its absence meaning what it meant before | the same version |
| anything else (a key required, renamed, removed, a value meaning something else, a list becoming a map) | a new version, declared in a file of its own beside the one before |

**A new version says what it has in common with the ones before:**

| key | says | so |
| --- | --- | --- |
| `reads: [{ version, by, note }]` | a reader of this version reads data of that one | old data stays usable. `by: same`: as it is. `by: upgrade`: through a function given by code (`upgrade_give(id, from, to, fn)`: data in, data out, nothing else read or changed), one step at a time, chained over several versions |
| `readBy: [version]` | a reader of that older version reads data of this one correctly (it passes over what it does not know, and nothing it knows changed its meaning) | a program not yet moved to the new version still works on new data |

**The declarations of the versions before stay** for as long as some version reads them: old data is checked against what it was declared as, then upgraded.

## Given where asked

**Whether a value of one type serves where another type is asked for is one question with one answer** (`given_where_asked(given, asked)`), which whoever joins a provider and a consumer asks before anything runs:

| how | when | what is handed over |
| --- | --- | --- |
| `same` | the same id and version | the value |
| `upgrade` | the same id, an older version the asked one `reads` | the value as it is (`same`), or upgraded |
| `as-older` | the same id, a newer version that is `readBy` the asked one | the value as it is |
| `part` | the asked type is reached inside the given one ([Made of](#made-of)) | its parts of that type, with their places; `isMany` when a place holds several |
| `narrowed` | the asked type narrows the given one | the value, when its data meets the condition: decided on the value (`is_of`), not on the types |
| `no` | none of these | nothing, with why in words (*shop.order/3 is newer than the shop.order/2 asked for, and says no older reader reads it*) |

They combine: a part of an older version, a narrowed type reached inside another. The answer says the whole way, so a reader is told *the address of order ab12, read as shop.address/1 from /2*.

## Checking a value

**`check(value, type)` answers problems, each at its place; an empty list is a value that holds.**

```text
{ at: /lineList/2/quantity, code: schema, type: shop.order-line/1, message: "quantity is -3: it is at least 1" }
```

| code | |
| --- | --- |
| `format-missing`, `format-other` | data says no type, or another one than asked |
| `version-newer`, `version-unread` | a version this program does not know; one it knows and no longer reads |
| `schema` | the schema does not hold at this place |
| `check`, `check-not-given` | a check given by code found something; a check named was not given here |
| `where` | it is of the type narrowed, and its data does not meet a condition of the narrowed type asked for |
| `type-unknown` | the schema names a type not declared here: its part is not checked, and says so |

A value of an older version is checked as that version declares it. Nothing is repaired, upgraded or written by a check. `upgrade(value, to)` answers the value with its own problems: `upgrade-not-given` (an upgrade named was not given here), `version-unread` (no way is declared from its version).

## The type set

**The types of a program are the declarations in the folders it names** (`TypeSet`): each folder read with who declares it, a text the type system only hands back.

| | |
| --- | --- |
| `load(folder, by)` | every declaration of a folder; refused in words: a file that is no declaration, a keyword outside [the schema](#the-schema), two declarations of one id and version |
| `get(ref)`, `list()` | a type by `{id}/{version}`; all of them, with who declared each |
| `problems()` | what the set as a whole lacks: a type named by `$type`, `narrows`, `reads` that no folder declares. Said, never refused: a program without one of its parts still works on the rest |
| `type_of(value)` | the type data says it is, or none |

Nothing is global: a program makes its set, and gives it to what needs it.

## In each language

```text
types/
  README.md          this document
  python/            the package type_system (python 3.8, no dependency but a YAML reader), its tests
  rust/              the crate type-system (serde_json values, YAML read by serde_yaml, a pattern by fancy-regex), its tests
  case/              cases both run: declarations, a value, a question, the answer expected (case/README.md)
```

**The two implementations are held together by the cases**, not by reading each other (run: `cd types/python && python3 -m unittest discover -s tests -t .`; `cargo test -p type-system`): each case is a file (declarations, a value, a question, the answer), and the tests of each language run every one. A question a case does not hold is added as a case before it is answered in code.

| function | answers |
| --- | --- |
| `load`, `get`, `list`, `problems`, `type_of` | [The type set](#the-type-set) |
| `check(value, type)` | [problems](#checking-a-value) |
| `made_of`, `reach`, `part_list` | [Made of](#made-of) |
| `is_of(value, type)` | whether a value is of a type, a narrowed one included |
| `base_of(type)` | the type whose format its values say: itself, or the one a narrowed type follows |
| `given_where_asked(given, asked)` | [how one serves for the other](#given-where-asked) |
| `upgrade(value, to)` | the value in a newer version, through the upgrades given |
| `check_give`, `upgrade_give` | code given to the set under a name |

## What it is not

- **No store.** It keeps no value, gives no id, knows no version of a thing kept (the version here is of a format, never of a piece of data).
- **No file handling beyond one value.** How several values travel together, who wrote a file and whether it was changed are the program's.
- **No resource, no action, no plugin.** Whoever provides a type and whoever asks for one are the program's to join; the type system answers whether they fit.

## Status

| part | python (`python/type_system/`) | Rust (`rust/`) |
| --- | --- | --- |
| declarations read, the schema, the type set | built | built |
| check of a value, checks given by code | built (a folder is declared and not checked file by file yet) | built (the same) |
| made of, reach, parts | built | built |
| narrowed types | built | built |
| versions, upgrades, given where asked | built | built |
| the cases (`case/`, [case/README.md](case/README.md)) | run: `cd types/python && python3 -m unittest discover -s tests -t .` | run: `cargo test -p type-system` (`rust/tests/case.rs`) |

Where the two can part, beyond the cases: a YAML file is read as YAML 1.1 by python (PyYAML: `yes` is true) and as YAML 1.2 by Rust (serde_yaml: `yes` is a text), so a declaration says `true` and `false`; a `pattern` is read by python's `re` and by fancy-regex, which agree on the patterns declarations use; a number in a message is said as python says it for the numbers a schema holds (3, 2.5, 2.0), not for every float.
