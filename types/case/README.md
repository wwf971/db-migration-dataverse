<!-- The cases of the type system: what a case file holds, how a runner of a language reads one, the code a runner gives under names. Parent document: ../README.md -->

# Cases

**A case is a file of questions with the answers expected, run by the tests of every language** (`../README.md#in-each-language`): the implementations are held together by them, not by reading each other.

```yaml
format: types.case/1
name: what the case is about
typeList: [ {declaration}, … ]       # declared in this order (../README.md#a-type)
giveList: [case.total-is-sum]        # code the runner gives under these names (below)
askList:
  - { ask: check, value: {…}, type: shop.order/2, answer: [{ at: /lineList/1/quantity, code: schema }] }
```

| `ask` | asked with | `answer` |
| --- | --- | --- |
| `check` | `value`, `type?` | the problems |
| `type_of`, `is_of` | `value`, `type` (of `is_of`) | the type, or null; true or false |
| `made_of` | `type` | the types directly inside |
| `reach` | `given`, `asked` | the ways from one into the other |
| `part_list` | `value`, `asked`, `type?` | the parts |
| `given_where_asked` | `given`, `asked` | how one serves for the other |
| `upgrade` | `value`, `to` | `{ value, problems }` |
| `problems` | | what the set lacks |
| `declare` | `declaration` | `refused`: words the refusal holds; without it, the declaration is taken |

**An answer is held as far as the case says it**: every key the case writes is equal in what the implementation answers, a list has as many elements as the case writes, each held the same way. What the case leaves out (the words of a message) is not compared, so a message may be reworded without touching the cases; a case that cares writes the key.

**The code a runner gives** (`giveList`), the same in every language:

| name | |
| --- | --- |
| `case.total-is-sum` | a check: `/total` is the sum of `/lineList/*/amount`; else a problem at `/total` |
| `case.unit-default` | the upgrade of `shop.order` from 1 to 2: every line without `unit` gets `unit: piece` |
