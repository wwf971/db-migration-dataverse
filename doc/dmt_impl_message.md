<!-- The messages: what was asked of the tool and what it answered, kept as one log. Parent document: dmt_impl.md -->

# Messages: Design

**Something done on a resource is a message sent to it, and what came of it is a message replying to the first.** Testing a connection is a request sent to that connection; the result of the test is a reply under the request. Both are kept, in one log of the project, so what happened can always be looked at again: the log is the history of the tool as well as the place a result is shown.

```text
/connection/{id}    ◀── request   connection.test    "Test the connection"
                        └─ reply   ok · 132 ms        "The connection answers"   content: who it is
```

## A message

```text
{ id, time, role, kind, target, thread, replyTo?, status?, title, content, elapsedMs?, param? }
```

| field | |
| --- | --- |
| `role` | `request` (something asked), `reply` (what came of a request), `note` (something worth keeping that nobody asked for) |
| `kind` | what it is about, dotted: `connection.test` |
| `target` | the path of the resource it is sent to ([The resources as a graph](dmt_impl_project.md#the-resources-as-a-graph)): `/connection/{id}` |
| `thread` | the id of the request a conversation starts with; a request's own id |
| `status` | of a reply or a note: `ok`, `error`, `info`. A request has none: its thread is pending until a reply stands under it, and a request never answered (its process died) is seen as such |
| `title` | a few words, for a list |
| `content` | a list of blocks, below |

**The standard fields are few, and the content is free.** A content is a list of blocks; a client draws the types it knows:

| block | |
| --- | --- |
| `{ type: text, text, tone? }` | words; `tone`: `error`, `warning`, `muted` |
| `{ type: fields, itemList: [{ label, value }] }` | pairs |
| `{ type: table, columnList: [{ key, title }], rowList }` | rows |
| `{ type: code, text }` | as it is |
| `{ type: component, name, data }` | drawn by a component of the client registered under that name; `data` is all it needs, so a client without the component still lists what `data` holds |

## The log

`message/message.jsonl` of the project (`dmt/core/message.py`, `MessageStore`): one message per line, appended, never rewritten; a line cut short by a process that died is passed over. `message/list { target?, thread?, limit }` answers the latest, oldest first: all of them, those sent to a resource and to what it holds (a path and the paths under it), or those of one thread.

## Actions

An action is what a request of a kind does, registered by that kind:

```python
@message_action('connection.test', 'Test the connection', 'connection')
def _connection_test(project, target, param):
    ...
    return {'title': 'The connection answers', 'content': [{'type': 'component', 'name': 'connection-identity', 'data': who}]}
```

`message/send { kind, target, param }` writes the request, runs the action, and writes the reply whatever became of it: an action that raises is answered with `status: error` and its reason, so a request is never left without an answer by the tool itself. It answers `{ request, reply }`. `message/action/list` names the kinds there are, `message/note` writes a note. The apis a request stands for stay (`connection/test` answers the same without keeping anything), for a script that wants no history.

| kind | sent to | does | reply |
| --- | --- | --- | --- |
| `connection.test` | a connection | WhoAmI and the version of the database | `connection-identity`: the url, the version, the ids of the user, the organization, the business unit |
| `pool.test` | a connection pool | WhoAmI through every connection of the pool, side by side | `pool-test`: a row per connection (answers or why not, as which user), and how many answer as a user another also is |
| `database.option-sets.export` | a database | export one saved option-set scan version (`itemKey`, `version`), or scan first with the parameters the export needs | `option-set-excel`: download id, counts, language, exact source item/version and its scan parameters; the plugin renders its download control ([dmt_impl_plugin_option_set_export_excel.md](dmt_impl_plugin_option_set_export_excel.md)) |

Other things done on a resource (reading the schema of a database, checking the migration schema against it, deriving a plan) are to become actions the same way ([TODO](dmt_impl_TODO.md#ui)); a run of an execution has its own journal and stays there.

## In the app

`view/Message.jsx` ([dmt_impl_ui.md](dmt_impl_ui.md#the-messages)): a request and what stands under it are drawn as one thread, a card with one standard line (the state, the title of the request, the title of the reply, the time it took, when) and the content of the reply under it. The threads of a resource stand on its page; all of them in the panel opened from the header line. A component a content names is looked up in `MESSAGE_COMPONENT`.
