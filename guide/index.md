---
title: DB Migration Tool
---

DB Migration Tool moves data from one database to another, from a description of what should happen that is kept as data. It works on a few kinds of **resources**. Nothing is started from a project or a wizard: you make resources, and each says how it hangs together with the others.

## The resources and how they relate

Each card below is a kind of resource; a line says what one is to the other. **Click a card** to see that kind closer: what it holds, what it needs, what is made from it. The path over the diagram says where you are, and leads back.

<!--renderComp=CardDiagramSwitch,height=460,title=The resources of DB Migration Tool-->
```yaml
version: 1
sceneList:
- path: /overview
  label: Resources
  diagram:
    nodes:
    - id: connection
      renderer: {type: card-brief}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      link: /overview/connection
      data:
        title: Connections
        icon: plug
        tone: amber
        statList: ['one account, one way in']
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: pool
      renderer: {type: card-brief}
      position: {x: 0, y: 230}
      size: {width: 230, height: auto}
      link: /overview/pool
      data:
        title: Connection pools
        icon: layers
        tone: amber
        statList: ['many accounts, worked side by side']
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: database
      renderer: {type: card-brief}
      position: {x: 330, y: 0}
      size: {width: 230, height: auto}
      link: /overview/database
      data:
        title: Databases
        icon: database
        tone: blue
        statList: [what is migrated from and to]
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
      - id: bottom
        direction: out
        anchor: {side: bottom}
        isMarkerHidden: true
    - id: schema
      renderer: {type: card-brief}
      position: {x: 660, y: 230}
      size: {width: 230, height: auto}
      link: /overview/schema
      data:
        title: Migration schema
        icon: book
        tone: violet
        statList: ['what should happen, as data']
      handles:
      - id: top
        direction: out
        anchor: {side: top}
        isMarkerHidden: true
    - id: plan
      renderer: {type: card-brief}
      position: {x: 660, y: 0}
      size: {width: 230, height: auto}
      link: /overview/plan
      data:
        title: Plans
        icon: list-checks
        tone: slate
        statList: [the schema joined with the databases]
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
      - id: bottom
        direction: in
        anchor: {side: bottom}
        isMarkerHidden: true
    - id: canvas
      renderer: {type: card-brief}
      position: {x: 330, y: 230}
      size: {width: 230, height: auto}
      link: /overview/canvas
      data:
        title: Canvases
        icon: network
        tone: teal
        statList: [tables looked at together]
      handles:
      - id: top
        direction: in
        anchor: {side: top}
        isMarkerHidden: true
    - id: execution
      renderer: {type: card-brief}
      position: {x: 990, y: 0}
      size: {width: 230, height: auto}
      link: /overview/execution
      data:
        title: Executions
        icon: play
        tone: green
        statList: ['a plan run, journaled, resumable']
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: bottom
        direction: out
        anchor: {side: bottom}
        isMarkerHidden: true
    - id: verification
      renderer: {type: card-brief}
      position: {x: 990, y: 230}
      size: {width: 230, height: auto}
      link: /overview/execution
      data:
        title: Verifications
        icon: shield
        tone: green
        statList: ['what was written, read back']
      handles:
      - id: top
        direction: in
        anchor: {side: top}
        isMarkerHidden: true
    connections:
    - id: connection-database
      source: {nodeId: connection, handleId: right}
      target: {nodeId: database, handleId: left}
      label: {text: reaches}
    - id: pool-database
      source: {nodeId: pool, handleId: right}
      target: {nodeId: database, handleId: left}
      label: {text: accounts of}
    - id: database-canvas
      source: {nodeId: database, handleId: bottom}
      target: {nodeId: canvas, handleId: top}
      label: {text: tables of}
    - id: database-plan
      source: {nodeId: database, handleId: right}
      target: {nodeId: plan, handleId: left}
      label: {text: 'source, target'}
    - id: schema-plan
      source: {nodeId: schema, handleId: top}
      target: {nodeId: plan, handleId: bottom}
      label: {text: derived from}
    - id: plan-execution
      source: {nodeId: plan, handleId: right}
      target: {nodeId: execution, handleId: left}
      label: {text: 'copied, frozen'}
    - id: execution-verification
      source: {nodeId: execution, handleId: bottom}
      target: {nodeId: verification, handleId: top}
      label: {text: holds}
- path: /overview/connection
  label: A connection
  diagram:
    nodes:
    - id: secret
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      data: {title: Secrets, text: 'A password, a client secret, the token a sign-in leaves. In a file of their own, out of git; never in the connection, never in an answer.', tone: red}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: connection
      renderer: {type: card-note}
      position: {x: 320, y: 0}
      size: {width: 230, height: auto}
      data: {title: Connection, text: 'How a database is reached and as whom: a method (the Dataverse Web API), an authentication (a Microsoft account, an app, NTLM), one account.', tone: amber}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: environment
      renderer: {type: card-note}
      position: {x: 320, y: 220}
      size: {width: 230, height: auto}
      data: {title: Environment, text: 'For a Microsoft account the environment may be left unnamed, or named by its id: the url of its database is found when the account connects.', tone: slate}
      handles:
      - id: top
        direction: in
        anchor: {side: top}
        isMarkerHidden: true
    - id: database
      renderer: {type: card-note}
      position: {x: 640, y: 0}
      size: {width: 230, height: auto}
      data: {title: Database, text: 'A database is reached by one connection or by several: other accounts, another method. The first is the one used by default.', tone: blue}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 380}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: secret-connection
      source: {nodeId: secret, handleId: right}
      target: {nodeId: connection, handleId: left}
      label: {text: kept apart}
    - id: connection-database
      source: {nodeId: connection, handleId: right}
      target: {nodeId: database, handleId: left}
      label: {text: reaches}
    - id: connection-environment
      source: {nodeId: connection, handleId: right}
      target: {nodeId: environment, handleId: top}
      label: {text: names}
- path: /overview/pool
  label: A connection pool
  diagram:
    nodes:
    - id: a1
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 170, height: auto}
      data: {title: Account 1, text: A connection, tone: amber}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: a2
      renderer: {type: card-note}
      position: {x: 0, y: 110}
      size: {width: 170, height: auto}
      data: {title: Account 2, text: A connection, tone: amber}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: a3
      renderer: {type: card-note}
      position: {x: 0, y: 220}
      size: {width: 170, height: auto}
      data: {title: Account 30, text: A connection, tone: amber}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: pool
      renderer: {type: card-note}
      position: {x: 280, y: 80}
      size: {width: 230, height: auto}
      data: {title: Pool, text: 'Connections to one database, each an account of its own. A database limits what one account may ask; thirty accounts are allowed thirty times as much.', tone: amber}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: database
      renderer: {type: card-note}
      position: {x: 610, y: 0}
      size: {width: 230, height: auto}
      data: {title: Database, text: Every connection of a pool reaches the same database., tone: blue}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: execution
      renderer: {type: card-note}
      position: {x: 610, y: 190}
      size: {width: 230, height: auto}
      data: {title: Execution, text: 'A pool is bound to a side of an execution (its source, its target). Each worker works as one account, so the limits are met by each apart.', tone: green}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 400}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: a1-pool
      source: {nodeId: a1, handleId: right}
      target: {nodeId: pool, handleId: left}
    - id: a2-pool
      source: {nodeId: a2, handleId: right}
      target: {nodeId: pool, handleId: left}
    - id: a3-pool
      source: {nodeId: a3, handleId: right}
      target: {nodeId: pool, handleId: left}
    - id: pool-database
      source: {nodeId: pool, handleId: right}
      target: {nodeId: database, handleId: left}
      label: {text: accounts of}
    - id: pool-execution
      source: {nodeId: pool, handleId: right}
      target: {nodeId: execution, handleId: left}
      label: {text: worked through by}
- path: /overview/database
  label: A database
  diagram:
    nodes:
    - id: connection
      renderer: {type: card-note}
      position: {x: 0, y: 60}
      size: {width: 230, height: auto}
      data: {title: Connections, text: 'One or several. Rebinding changes no plan: an execution checks the schema it meets before it writes.', tone: amber}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: database
      renderer: {type: card-note}
      position: {x: 320, y: 60}
      size: {width: 230, height: auto}
      data: {title: Database, text: 'What is migrated from or to: a side (source, target), and its name in the migration schema.', tone: blue}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: snapshot
      renderer: {type: card-note}
      position: {x: 640, y: 0}
      size: {width: 230, height: auto}
      data: {title: Scans, text: 'What was read from it, and when: the names of its tables, its option sets, tables with their columns. Run again, a scan makes a new version and says what changed. A plan is derived against what was read.', tone: slate}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: canvas
      renderer: {type: card-note}
      position: {x: 640, y: 190}
      size: {width: 230, height: auto}
      data: {title: Canvases, text: 'Tables as they were read, with the lookups between them and every option set a card: made by a scan, or by hand, adding tables found by a search.', tone: teal}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 380}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: connection-database
      source: {nodeId: connection, handleId: right}
      target: {nodeId: database, handleId: left}
      label: {text: reach}
    - id: database-snapshot
      source: {nodeId: database, handleId: right}
      target: {nodeId: snapshot, handleId: left}
      label: {text: read into}
    - id: database-canvas
      source: {nodeId: database, handleId: right}
      target: {nodeId: canvas, handleId: left}
      label: {text: looked at on}
- path: /overview/schema
  label: The migration schema
  diagram:
    nodes:
    - id: snapshot
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      data: {title: What was read, text: Tables as a database really has them., tone: slate}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: canvas
      renderer: {type: card-note}
      position: {x: 0, y: 150}
      size: {width: 230, height: auto}
      data: {title: Canvas, text: A table seen on a canvas can be written into the schema., tone: teal}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: schema
      renderer: {type: card-note}
      position: {x: 320, y: 40}
      size: {width: 230, height: auto}
      data: {title: Migration schema, text: 'The tables of both databases; how tables, columns and option sets map; how a row is found in the target. Kept in a doc page, drawn and edited there, every write
          a version.', tone: violet}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: plan
      renderer: {type: card-note}
      position: {x: 650, y: 70}
      size: {width: 230, height: auto}
      data: {title: Plan, text: 'Derived from it, again whenever it changes.', tone: slate}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 330}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: snapshot-schema
      source: {nodeId: snapshot, handleId: right}
      target: {nodeId: schema, handleId: left}
      label: {text: tables from}
    - id: canvas-schema
      source: {nodeId: canvas, handleId: right}
      target: {nodeId: schema, handleId: left}
      label: {text: add a table}
    - id: schema-plan
      source: {nodeId: schema, handleId: right}
      target: {nodeId: plan, handleId: left}
      label: {text: derived from}
- path: /overview/plan
  label: A plan
  diagram:
    nodes:
    - id: schema
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      data: {title: Migration schema, text: What should happen., tone: violet}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: source
      renderer: {type: card-note}
      position: {x: 0, y: 130}
      size: {width: 230, height: auto}
      data: {title: Source database, text: 'As it was read: what there really is.', tone: blue}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: target
      renderer: {type: card-note}
      position: {x: 0, y: 260}
      size: {width: 230, height: auto}
      data: {title: Target database, text: 'As it was read: where it goes.', tone: blue}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: plan
      renderer: {type: card-note}
      position: {x: 330, y: 90}
      size: {width: 230, height: auto}
      data: {title: Plan, text: 'Every name resolved, every lookup with how its target id is found, the order of loading, the steps in phases. What cannot be resolved is a problem of the plan: an error,
          a warning, a note.', tone: slate}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: execution
      renderer: {type: card-note}
      position: {x: 670, y: 110}
      size: {width: 230, height: auto}
      data: {title: Execution, text: Takes a copy of the plan when it is made. The plan itself can be derived again; the copy never changes., tone: green}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 430}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: schema-plan
      source: {nodeId: schema, handleId: right}
      target: {nodeId: plan, handleId: left}
    - id: source-plan
      source: {nodeId: source, handleId: right}
      target: {nodeId: plan, handleId: left}
    - id: target-plan
      source: {nodeId: target, handleId: right}
      target: {nodeId: plan, handleId: left}
    - id: plan-execution
      source: {nodeId: plan, handleId: right}
      target: {nodeId: execution, handleId: left}
      label: {text: 'copied, frozen'}
- path: /overview/canvas
  label: A canvas
  diagram:
    nodes:
    - id: database
      renderer: {type: card-note}
      position: {x: 0, y: 40}
      size: {width: 230, height: auto}
      data: {title: Database, text: 'One database, which speaks one API system for good.', tone: blue}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: canvas
      renderer: {type: card-note}
      position: {x: 320, y: 0}
      size: {width: 230, height: auto}
      data: {title: Canvas, text: 'Search for a table, add it. The lookups between its tables are drawn; a table looked up from outside is a small card of its name. It keeps what it read and when: read again, it says what changed.', tone: teal}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: schema
      renderer: {type: card-note}
      position: {x: 650, y: 40}
      size: {width: 230, height: auto}
      data: {title: Migration schema, text: A table found here is written into the schema from here., tone: violet}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 280}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: database-canvas
      source: {nodeId: database, handleId: right}
      target: {nodeId: canvas, handleId: left}
      label: {text: tables of}
    - id: canvas-schema
      source: {nodeId: canvas, handleId: right}
      target: {nodeId: schema, handleId: left}
      label: {text: add a table}
- path: /overview/execution
  label: An execution
  diagram:
    nodes:
    - id: plan
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      data: {title: Plan, text: Where the execution came from., tone: slate}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: pool
      renderer: {type: card-note}
      position: {x: 0, y: 160}
      size: {width: 230, height: auto}
      data: {title: Connection pools, text: 'Bound per side, changed between runs. Without one, a side is worked through the one connection of its database.', tone: amber}
      handles:
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: execution
      renderer: {type: card-note}
      position: {x: 330, y: 40}
      size: {width: 230, height: auto}
      data: {title: Execution, text: 'Owns its plan: a frozen copy in its own folder. Runs it in phases, journals everything, and can be paused, stopped, killed and resumed from where the journal says it
          was.', tone: green}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
      - id: right
        direction: out
        anchor: {side: right}
        isMarkerHidden: true
    - id: task
      renderer: {type: card-note}
      position: {x: 670, y: 0}
      size: {width: 230, height: auto}
      data: {title: Tasks, text: 'A step is tasks: a range read from the source, a batch written to the target. Each is drawn as a block in its state.', tone: green}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: verification
      renderer: {type: card-note}
      position: {x: 670, y: 190}
      size: {width: 230, height: auto}
      data: {title: Verifications, text: 'Under the execution: what it wrote is read back and compared with what its plan computes again.', tone: green}
      handles:
      - id: left
        direction: in
        anchor: {side: left}
        isMarkerHidden: true
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 400}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: plan-execution
      source: {nodeId: plan, handleId: right}
      target: {nodeId: execution, handleId: left}
      label: {text: 'copied, frozen'}
    - id: pool-execution
      source: {nodeId: pool, handleId: right}
      target: {nodeId: execution, handleId: left}
      label: {text: worked through}
    - id: execution-task
      source: {nodeId: execution, handleId: right}
      target: {nodeId: task, handleId: left}
      label: {text: runs}
    - id: execution-verification
      source: {nodeId: execution, handleId: right}
      target: {nodeId: verification, handleId: left}
      label: {text: holds}
```

## In the order you would meet them

| | Resource | What you do with it |
| --- | --- | --- |
| 1 | **Connection** | Say how a database is reached and as whom. For Dataverse online: a Microsoft account, by user and password or by signing in on Microsoft's page. |
| 2 | **Database** | Register what is migrated from and to, choosing the API system the tool speaks to it (kept for good), and read from it what is needed: the names of its tables, the tables of the migration schema (a scan), or tables one by one on a canvas. |
| 3 | **Canvas** | Look at tables of a database together; write the ones that matter into the migration schema. |
| 4 | **Migration schema** | Describe what should happen: how tables, columns and option sets map, how a row is found in the target. |
| 5 | **Plan** | Derive it from the schema and the two databases; read its problems before anything runs. |
| 6 | **Connection pool** | When one account is too slow: many accounts of the target, worked side by side. |
| 7 | **Execution** | Run a frozen copy of a plan, in phases; pause, resume; watch its tasks as blocks. |
| 8 | **Verification** | Read back what an execution wrote and compare it. |

To try all of it without a Dataverse: the menu **⋯** of the app, *Example resources…*.

## The other tool: SQL to FetchXML

The app holds a second tool beside the migration, reached by the switch at the left of the header line (and opened directly by the executable `Sql2FetchXml`). It writes a SQL `SELECT` statement as the **FetchXML** query asking for the same rows, which is the form a Dataverse database is asked in.

```text
SELECT name FROM account            <fetch>
WHERE statecode = 0          ──▶      <entity name="account">
                                        <attribute name="name" />
                                        <filter type="and">
                                          <condition attribute="statecode" operator="eq" value="0" />
                                        </filter>
                                      </entity>
                                    </fetch>
```

| | What you do there |
| --- | --- |
| **Write** | Type the statement at the left; the FetchXML appears at the right as you type, or, with **Translation** set to *Manual*, when you press **Translate** (Ctrl/⌘+Enter). Under them, what the translation has to say, each line going to its place in the text. |
| **Read the hints** | A statement that is valid SQL but says something FetchXML has no way to say (for example `HAVING`, a computed column) is marked *beyond FetchXML*: the part is underlined, and its line says what to do instead. A statement that is not SQL yet is marked *SQL error*. |
| **Make room** | Drag the edge between the SQL and the FetchXML, the edge above the hints, or the right edge of the side panel; a double click on an edge gives its default back. The app is as you left it the next time: the sizes, the window, what is folded (**⋯** › *Remembered layout…* shows it, and resets it). |
| **Group** | When keeping a query, choose its group, or *New group…* to make one with it. |
| **Keep** | *Keep as a query…* gives the statement a name and a description. A query kept is changed on its own page: **Save** makes a version, with a note of what changed, and **Versions** reads an older one or makes it the text again. |
| **Describe** | *Details…* of a query: its description, its group, and metadata of your own (names with values, or JSON). |
| **Group** | Queries that belong together are put in a group; a query is in one group or in none. |
| **Look names up** | *Names from…* chooses a database of the workspace: the translation then checks table and column names against what was read of it, and `COUNT(*)` counts its real primary key. Nothing is read from the database for this. |

It only translates: the query is sent by whatever you paste it into. It is not the *TDS endpoint* listed among the API systems, which is real SQL run by an online database.
