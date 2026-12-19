---
title: DB Migration Tool
---

DB Migration Tool moves data from one database to another, from a description of what should happen that is kept as data. It works on a few kinds of **resources**. Nothing is started from a project or a wizard: you make resources, and each says how it hangs together with the others.

## The resources and how they relate

Each card below is a kind of resource; a line says what one is to the other. **Click a card** to see that kind closer: what it holds, what it needs, what is made from it. The path over the diagram says where you are, and leads back.

<!--renderComp=CardDiagramSwitch,height=520,title=The resources of DB Migration Tool-->
```yaml
version: 1
sceneList:
- path: /overview
  label: Resources
  diagram:
    nodes:
    - id: api
      renderer: {type: card-brief}
      position: {x: 360, y: 0}
      size: {width: 230, height: auto}
      data:
        title: API systems
        icon: zap
        tone: amber
        statList: ['how the tool speaks to a database']
      handles:
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: connection
      renderer: {type: card-brief}
      position: {x: 0, y: 150}
      size: {width: 230, height: auto}
      link: /overview/connection
      data:
        title: Connections
        icon: plug
        tone: amber
        statList: ['one account, one way in']
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: database
      renderer: {type: card-brief}
      position: {x: 360, y: 150}
      size: {width: 230, height: auto}
      link: /overview/database
      data:
        title: Databases
        icon: database
        tone: blue
        statList: ['database instances, neither source nor target']
      handles:
      - {id: top, direction: out, anchor: {side: top}, isMarkerHidden: true}
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: in, anchor: {side: right}, isMarkerHidden: true}
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: plan
      renderer: {type: card-brief}
      position: {x: 720, y: 150}
      size: {width: 230, height: auto}
      link: /overview/plan
      data:
        title: Migration plans
        icon: book
        tone: violet
        statList: ['what should happen, and how; in versions']
      handles:
      - {id: left, direction: out, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: in, anchor: {side: right}, isMarkerHidden: true}
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: execution
      renderer: {type: card-brief}
      position: {x: 1080, y: 150}
      size: {width: 230, height: auto}
      link: /overview/execution
      data:
        title: Migration executions
        icon: play
        tone: green
        statList: ['a plan frozen, run, paused, resumed']
      handles:
      - {id: left, direction: out, anchor: {side: left}, isMarkerHidden: true}
      - {id: top, direction: in, anchor: {side: top}, isMarkerHidden: true}
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: report
      renderer: {type: card-brief}
      position: {x: 1080, y: 0}
      size: {width: 230, height: auto}
      link: /overview/execution
      data:
        title: Migration execution reports
        icon: file-check
        tone: green
        statList: ['what an execution did; a file, read again']
      handles:
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: pool
      renderer: {type: card-brief}
      position: {x: 0, y: 330}
      size: {width: 230, height: auto}
      link: /overview/pool
      data:
        title: Connection pools
        icon: layers
        tone: amber
        statList: ['many accounts, worked side by side']
      handles:
      - {id: top, direction: out, anchor: {side: top}, isMarkerHidden: true}
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: reading
      renderer: {type: card-brief}
      position: {x: 360, y: 330}
      size: {width: 230, height: auto}
      link: /overview/canvas
      data:
        title: Readings, canvases
        icon: network
        tone: teal
        statList: ['what was read, a version each time']
      handles:
      - {id: top, direction: in, anchor: {side: top}, isMarkerHidden: true}
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: scope
      renderer: {type: card-brief}
      position: {x: 360, y: 470}
      size: {width: 230, height: auto}
      link: /overview/database
      data:
        title: Scopes
        icon: filter
        tone: blue
        statList: ['the tables and option sets of concern']
      handles:
      - {id: top, direction: out, anchor: {side: top}, isMarkerHidden: true}
    - id: diagram
      renderer: {type: card-brief}
      position: {x: 720, y: 330}
      size: {width: 230, height: auto}
      link: /overview/diagram
      data:
        title: Diagrams
        icon: workflow
        tone: teal
        statList: ['explain any resource']
      handles:
      - {id: top, direction: out, anchor: {side: top}, isMarkerHidden: true}
    - id: settings
      renderer: {type: card-brief}
      position: {x: 720, y: 470}
      size: {width: 230, height: auto}
      link: /overview/settings
      data:
        title: Settings
        icon: settings
        tone: slate
        statList: ['layers, stacked; the example shown or not']
    connections:
    - id: database-api
      source: {nodeId: database, handleId: top}
      target: {nodeId: api, handleId: bottom}
      label: {text: speaks}
    - id: connection-database
      source: {nodeId: connection, handleId: right}
      target: {nodeId: database, handleId: left}
      label: {text: reaches}
    - id: pool-connection
      source: {nodeId: pool, handleId: top}
      target: {nodeId: connection, handleId: bottom}
      label: {text: accounts are}
    - id: database-reading
      source: {nodeId: database, handleId: bottom}
      target: {nodeId: reading, handleId: top}
      label: {text: read into}
    - id: scope-reading
      source: {nodeId: scope, handleId: top}
      target: {nodeId: reading, handleId: bottom}
      label: {text: narrows}
    - id: plan-database
      source: {nodeId: plan, handleId: left}
      target: {nodeId: database, handleId: right}
      label: {text: 'source, target'}
    - id: execution-plan
      source: {nodeId: execution, handleId: left}
      target: {nodeId: plan, handleId: right}
      label: {text: 'freezes, runs'}
    - id: execution-pool
      source: {nodeId: execution, handleId: bottom}
      target: {nodeId: pool, handleId: bottom}
      label: {text: bound run by run}
    - id: report-execution
      source: {nodeId: report, handleId: bottom}
      target: {nodeId: execution, handleId: top}
      label: {text: what it did}
    - id: diagram-plan
      source: {nodeId: diagram, handleId: top}
      target: {nodeId: plan, handleId: bottom}
      label: {text: explains}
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
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: connection
      renderer: {type: card-note}
      position: {x: 320, y: 0}
      size: {width: 230, height: auto}
      data: {title: Connection, text: 'How a database is reached and as whom: a method (the Dataverse Web API), an authentication (a Microsoft account, an app, NTLM), one account.', tone: amber}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: environment
      renderer: {type: card-note}
      position: {x: 320, y: 200}
      size: {width: 230, height: auto}
      data: {title: Environment, text: 'For a Microsoft account the environment may be left unnamed, or named by its id: the url of its database is found when the account connects.', tone: slate}
      handles:
      - {id: top, direction: in, anchor: {side: top}, isMarkerHidden: true}
    - id: database
      renderer: {type: card-note}
      position: {x: 640, y: 0}
      size: {width: 230, height: auto}
      data: {title: Database, text: 'A database is reached by one connection or by several: other accounts, another method. The first is the one used by default.', tone: blue}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 360}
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
      source: {nodeId: connection, handleId: bottom}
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
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: a2
      renderer: {type: card-note}
      position: {x: 0, y: 120}
      size: {width: 170, height: auto}
      data: {title: Account 2, text: A connection, tone: amber}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: a3
      renderer: {type: card-note}
      position: {x: 0, y: 240}
      size: {width: 170, height: auto}
      data: {title: Account 30, text: A connection, tone: amber}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: pool
      renderer: {type: card-note}
      position: {x: 280, y: 100}
      size: {width: 230, height: auto}
      data: {title: Pool, text: 'Connections to one database, each an account of its own. A database limits what one account may ask; thirty accounts are allowed thirty times as much.', tone: amber}
      handles:
      - {id: in1, direction: in, anchor: {side: left, offset: 0.2}, isMarkerHidden: true}
      - {id: in2, direction: in, anchor: {side: left, offset: 0.5}, isMarkerHidden: true}
      - {id: in3, direction: in, anchor: {side: left, offset: 0.8}, isMarkerHidden: true}
      - {id: out1, direction: out, anchor: {side: right, offset: 0.3}, isMarkerHidden: true}
      - {id: out2, direction: out, anchor: {side: right, offset: 0.7}, isMarkerHidden: true}
    - id: database
      renderer: {type: card-note}
      position: {x: 640, y: 20}
      size: {width: 230, height: auto}
      data: {title: Database, text: Every connection of a pool reaches the same database., tone: blue}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: execution
      renderer: {type: card-note}
      position: {x: 640, y: 200}
      size: {width: 230, height: auto}
      data: {title: Migration execution, text: 'A pool is bound to a side of an execution, run by run: after a pause, other accounts may take over. Each worker works as one account, and every account is checked again when a run starts.', tone: green}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 400}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: a1-pool
      source: {nodeId: a1, handleId: right}
      target: {nodeId: pool, handleId: in1}
    - id: a2-pool
      source: {nodeId: a2, handleId: right}
      target: {nodeId: pool, handleId: in2}
    - id: a3-pool
      source: {nodeId: a3, handleId: right}
      target: {nodeId: pool, handleId: in3}
    - id: pool-database
      source: {nodeId: pool, handleId: out1}
      target: {nodeId: database, handleId: left}
      label: {text: accounts of}
    - id: pool-execution
      source: {nodeId: pool, handleId: out2}
      target: {nodeId: execution, handleId: left}
      label: {text: bound run by run}
- path: /overview/database
  label: A database
  diagram:
    nodes:
    - id: connection
      renderer: {type: card-note}
      position: {x: 0, y: 60}
      size: {width: 230, height: auto}
      data: {title: Connections, text: 'One or several, all of the API system the database speaks. Reaching it otherwise changes nothing that was built on it.', tone: amber}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: database
      renderer: {type: card-note}
      position: {x: 320, y: 60}
      size: {width: 230, height: auto}
      data: {title: Database, text: 'A database instance, speaking one API system for good. It is neither source nor target: a migration plan says which, and one database may be the source of one plan and the target of another.', tone: blue}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: right1, direction: out, anchor: {side: right, offset: 0.2}, isMarkerHidden: true}
      - {id: right2, direction: out, anchor: {side: right, offset: 0.5}, isMarkerHidden: true}
      - {id: right3, direction: out, anchor: {side: right, offset: 0.8}, isMarkerHidden: true}
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: reading
      renderer: {type: card-note}
      position: {x: 640, y: 0}
      size: {width: 230, height: auto}
      data: {title: Scans, text: 'What was read from it, and when: the names of its tables, its option sets, tables with their columns. Nothing is read by looking. Run again, a scan makes a new version and says what changed.', tone: slate}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: canvas
      renderer: {type: card-note}
      position: {x: 640, y: 170}
      size: {width: 230, height: auto}
      link: /overview/canvas
      data: {title: Canvases, text: 'Tables as they were read, with the lookups between them and every option set a card: made by a scan, or by hand, adding tables found by a search.', tone: teal}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: er
      renderer: {type: card-note}
      position: {x: 960, y: 0}
      size: {width: 230, height: auto}
      data: {title: ER diagram, text: 'One version of a scan of tables and one of the option sets, drawn as one HTML file: the tables and their lookups, a click into a table or an option set, offline. It says which versions it was made from.', tone: teal}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: scope
      renderer: {type: card-note}
      position: {x: 640, y: 350}
      size: {width: 230, height: auto}
      data: {title: Scopes, text: 'A real database holds thousands of tables. A scope is a set of its tables, or of its option sets, named by logical name, display name, or both: what is of concern. Groups sort its items, and are named alone or together (Facility:{Masters,Ledgers}).', tone: blue}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: order
      renderer: {type: card-note}
      position: {x: 960, y: 350}
      size: {width: 230, height: auto}
      data: {title: Migration order, text: 'In which order its tables can be migrated, told from their lookups as they were read: level after level, the tables looking each other up as cycles with the lookups to write in a second pass. For every table, or for those of a scope.', tone: violet}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: plan
      renderer: {type: card-note}
      position: {x: 320, y: 290}
      size: {width: 230, height: auto}
      link: /overview/plan
      data: {title: Migration plans, text: 'They make it their source, or their target, and copy in once the tables they work on, as it was read.', tone: violet}
      handles:
      - {id: top, direction: out, anchor: {side: top}, isMarkerHidden: true}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 420}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: connection-database
      source: {nodeId: connection, handleId: right}
      target: {nodeId: database, handleId: left}
      label: {text: reach}
    - id: database-reading
      source: {nodeId: database, handleId: right1}
      target: {nodeId: reading, handleId: left}
      label: {text: read into}
    - id: database-canvas
      source: {nodeId: database, handleId: right2}
      target: {nodeId: canvas, handleId: left}
      label: {text: looked at on}
    - id: reading-er
      source: {nodeId: reading, handleId: right}
      target: {nodeId: er, handleId: left}
      label: {text: drawn as}
    - id: database-scope
      source: {nodeId: database, handleId: right3}
      target: {nodeId: scope, handleId: left}
      label: {text: narrowed by}
    - id: scope-order
      source: {nodeId: scope, handleId: right}
      target: {nodeId: order, handleId: left}
      label: {text: ordered for}
    - id: plan-database
      source: {nodeId: plan, handleId: top}
      target: {nodeId: database, handleId: bottom}
      label: {text: 'source, target'}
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
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: canvas
      renderer: {type: card-note}
      position: {x: 320, y: 0}
      size: {width: 230, height: auto}
      data: {title: Canvas, text: 'Search for a table, add it. The lookups between its tables are drawn; a table looked up from outside is a small card of its name. It keeps what it read and when: read again, it says what changed.', tone: teal}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: plan
      renderer: {type: card-note}
      position: {x: 650, y: 40}
      size: {width: 230, height: auto}
      link: /overview/plan
      data: {title: Migration plan, text: 'A table of the database as it was read is what a migration plan copies in once, as a table of its own: a newer reading changes nothing of it until a person takes it.', tone: violet}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 300}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: database-canvas
      source: {nodeId: database, handleId: right}
      target: {nodeId: canvas, handleId: left}
      label: {text: tables of}
    - id: canvas-plan
      source: {nodeId: canvas, handleId: right}
      target: {nodeId: plan, handleId: left}
      label: {text: copied into}
- path: /overview/plan
  label: A migration plan
  diagram:
    nodes:
    - id: source
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      data: {title: Source database, text: 'The parameter source: bound to a database, Legacy, and bound to another at any time.', tone: blue}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: target
      renderer: {type: card-note}
      position: {x: 0, y: 230}
      size: {width: 230, height: auto}
      data: {title: Target database, text: 'The parameter target: Cloud. It may be the same database as the source.', tone: blue}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: tables
      renderer: {type: card-note}
      position: {x: 320, y: 90}
      size: {width: 240, height: auto}
      data: {title: Tables of its own, text: 'Copied in once from a database as it was read, each assumed to be in the source or the target, kept in versions. A newer reading changes nothing until a person takes it; a table the target does not have yet is planned all the same.', tone: slate}
      handles:
      - {id: in1, direction: in, anchor: {side: left, offset: 0.25}, isMarkerHidden: true}
      - {id: in2, direction: in, anchor: {side: left, offset: 0.75}, isMarkerHidden: true}
      - {id: out1, direction: out, anchor: {side: right, offset: 0.25}, isMarkerHidden: true}
      - {id: out2, direction: out, anchor: {side: right, offset: 0.75}, isMarkerHidden: true}
    - id: map
      renderer: {type: table}
      position: {x: 660, y: 0}
      size: {width: 330, height: auto}
      data:
        name: 'Table map: 会員基本情報 → 会員情報'
        fields: [{id: name, label: Column}, {id: process, label: Process}]
        rows:
        - {id: town, name: new_town, process: 'copy · check-length 50'}
        - {id: phone, name: new_phone, process: 'copy · digits'}
        - {id: contact, name: new_contactmethod, process: 'choice · a mapping of its own'}
        - {id: master, name: new_desiredmasterid, process: 'copy · through the id map'}
        - {id: webjoin, name: new_webjoin, process: 'skip · 移管対象外'}
        - {id: createdby, name: createdby, process: 'skip · the platform writes it'}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: choice
      renderer: {type: card-note}
      position: {x: 660, y: 360}
      size: {width: 330, height: auto}
      data: {title: Option set mappings, text: 'An option set of the source written as one of the target, value to value (1 → 10, a value to nothing). A column names a mapping of the plan, or has one of its own: a local option set usually does.', tone: violet}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: top, direction: out, anchor: {side: top}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: run
      renderer: {type: card-note}
      position: {x: 1100, y: 150}
      size: {width: 230, height: auto}
      link: /overview/plan/run
      data: {title: How it runs, text: 'Computed from it whenever it is read, never kept. What it leaves undecided or says wrongly is a problem; what it names and does not find is said, and left out.', tone: slate}
      handles:
      - {id: in1, direction: in, anchor: {side: left, offset: 0.3}, isMarkerHidden: true}
      - {id: in2, direction: in, anchor: {side: left, offset: 0.7}, isMarkerHidden: true}
    - id: version
      renderer: {type: card-note}
      position: {x: 1100, y: 400}
      size: {width: 230, height: auto}
      data: {title: 'One document, in versions', text: 'All of it saved together: Save, Save as a new version…, Discard…, Check out. The version an execution was made from is kept as it was.', tone: violet}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 480}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: source-tables
      source: {nodeId: source, handleId: right}
      target: {nodeId: tables, handleId: in1}
      label: {text: copied once}
    - id: target-tables
      source: {nodeId: target, handleId: right}
      target: {nodeId: tables, handleId: in2}
      label: {text: copied once}
    - id: tables-map
      source: {nodeId: tables, handleId: out1}
      target: {nodeId: map, handleId: left}
      label: {text: a map each}
    - id: tables-choice
      source: {nodeId: tables, handleId: out2}
      target: {nodeId: choice, handleId: left}
      label: {text: option sets}
    - id: choice-map
      source: {nodeId: choice, handleId: top}
      target: {nodeId: map, handleId: bottom}
      label: {text: named by a column}
    - id: map-run
      source: {nodeId: map, handleId: right}
      target: {nodeId: run, handleId: in1}
    - id: choice-run
      source: {nodeId: choice, handleId: right}
      target: {nodeId: run, handleId: in2}
- path: /overview/plan/run
  label: How it runs
  diagram:
    nodes:
    - id: plan
      renderer: {type: card-note}
      position: {x: 0, y: 20}
      size: {width: 230, height: auto}
      link: /overview/plan
      data: {title: The migration plan, text: 'Its table maps and option set mappings, as the version read says them.', tone: violet}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: read
      renderer: {type: operator}
      position: {x: 340, y: 0}
      size: {width: 200, height: auto}
      data: {label: Read, description: 'a range of ids of 会員基本情報, a page at a time, in the order of the ids'}
      handles:
      - {id: in, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: out, direction: out, anchor: {side: right}, isMarkerHidden: true}
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: convert
      renderer: {type: operator}
      position: {x: 600, y: 0}
      size: {width: 200, height: auto}
      data: {label: Convert, description: 'each column by its map: steps, option set mappings, lookups'}
      handles:
      - {id: in, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: out, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: write
      renderer: {type: operator}
      position: {x: 860, y: 0}
      size: {width: 200, height: auto}
      data: {label: Write, description: 'into 会員情報: the same id asked for first, never overwritten'}
      handles:
      - {id: in, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: preflight
      renderer: {type: card-note}
      position: {x: 340, y: 170}
      size: {width: 302, height: auto}
      data: {title: Preflight, text: 'The connections answer, every account bound answers (again at every run), the tables of the plan are what the databases have, what the target holds already.', tone: amber}
      handles:
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: manual
      renderer: {type: card-note}
      position: {x: 340, y: 300}
      size: {width: 302, height: auto}
      data: {title: A step by hand, text: 'Something a person does, such as switching off the plugins of the target, and says done. What follows waits.', tone: slate}
      handles:
      - {id: top, direction: in, anchor: {side: top}, isMarkerHidden: true}
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: migrate
      renderer: {type: card-matrix}
      position: {x: 340, y: 430}
      size: {width: 302, height: auto}
      data:
        title: Migrate 会員情報
        rowHeadWidth: 110
        cellSize: 24
        columnHeadDirection: horizontal
        rowAxisLabel: ranges
        rowList: [{id: r1, label: '1 – 8'}, {id: r2, label: '9 – 16'}]
        columnList: [{id: c1, label: '1'}, {id: c2, label: '2'}, {id: c3, label: '3'}, {id: c4, label: '4'}, {id: c5, label: '5'}, {id: c6, label: '6'}, {id: c7, label: '7'}, {id: c8, label: '8'}]
        cellList:
        - {row: r1, column: c1, tone: green, title: done}
        - {row: r1, column: c2, tone: green, title: done}
        - {row: r1, column: c3, tone: green, title: done}
        - {row: r1, column: c4, tone: green, title: done}
        - {row: r1, column: c5, tone: green, title: done}
        - {row: r1, column: c6, tone: blue, title: ongoing}
        - {row: r1, column: c7, tone: blue, title: ongoing}
        - {row: r1, column: c8, tone: blue, title: ongoing}
        - {row: r2, column: c1, tone: blue, title: ongoing}
        - {row: r2, column: c2, tone: slate, title: waiting}
        - {row: r2, column: c3, tone: slate, title: waiting}
        - {row: r2, column: c4, tone: slate, title: waiting}
        - {row: r2, column: c5, tone: slate, title: waiting}
        - {row: r2, column: c6, tone: slate, title: waiting}
        - {row: r2, column: c7, tone: slate, title: waiting}
        - {row: r2, column: c8, tone: slate, title: waiting}
      handles:
      - {id: top, direction: in, anchor: {side: top}, isMarkerHidden: true}
      - {id: left, direction: out, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: wrong
      renderer: {type: card-note}
      position: {x: 740, y: 440}
      size: {width: 300, height: auto}
      data: {title: When something goes wrong, text: 'A record refused: failed, logged with the reason. A record different in the target: a conflict, logged, never overwritten. An action failing, or too many records failing: the execution pauses.', tone: red}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: post
      renderer: {type: card-note}
      position: {x: 340, y: 620}
      size: {width: 302, height: auto}
      data: {title: Counts after, text: 'Every record read accounted for: created, the same, a conflict or failed.', tone: green}
      handles:
      - {id: top, direction: in, anchor: {side: top}, isMarkerHidden: true}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 720}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: plan-read
      source: {nodeId: plan, handleId: right}
      target: {nodeId: read, handleId: in}
      label: {text: compiled into}
    - id: read-convert
      source: {nodeId: read, handleId: out}
      target: {nodeId: convert, handleId: in}
    - id: convert-write
      source: {nodeId: convert, handleId: out}
      target: {nodeId: write, handleId: in}
    - id: preflight-manual
      source: {nodeId: preflight, handleId: bottom}
      target: {nodeId: manual, handleId: top}
      label: {text: then}
    - id: manual-migrate
      source: {nodeId: manual, handleId: bottom}
      target: {nodeId: migrate, handleId: top}
      label: {text: 'then, a range of ids each, side by side'}
    - id: migrate-read
      source: {nodeId: migrate, handleId: left}
      target: {nodeId: read, handleId: bottom}
      label: {text: each action does}
      route:
        anchorList:
        - {id: a1, along: 0, x: -50, y: 0}
        - {id: a2, along: 1, x: -50, y: 40}
    - id: migrate-wrong
      source: {nodeId: migrate, handleId: right}
      target: {nodeId: wrong, handleId: left}
    - id: migrate-post
      source: {nodeId: migrate, handleId: bottom}
      target: {nodeId: post, handleId: top}
      label: {text: then}
- path: /overview/execution
  label: A migration execution
  diagram:
    nodes:
    - id: plan
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      link: /overview/plan
      data: {title: 'The plan, frozen', text: 'Frozen into a resource of its own when the execution is made: it says which version of which plan it came from and follows none of it; its hash is checked at every run.', tone: slate}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: account
      renderer: {type: card-note}
      position: {x: 0, y: 230}
      size: {width: 230, height: auto}
      link: /overview/pool
      data: {title: Accounts, text: 'A pool or a connection per side, bound run by run: changed while no run goes. Every run checks them first (the preflight), and says which it ran with.', tone: amber}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: execution
      renderer: {type: card-note}
      position: {x: 320, y: 80}
      size: {width: 250, height: auto}
      data: {title: Execution, text: 'Before, ongoing, paused, exited (finished, or ended by a person). Paused by a person, a failure, an abnormality or a crash, it goes on from where it was.', tone: green}
      handles:
      - {id: in1, direction: in, anchor: {side: left, offset: 0.25}, isMarkerHidden: true}
      - {id: in2, direction: in, anchor: {side: left, offset: 0.75}, isMarkerHidden: true}
      - {id: out1, direction: out, anchor: {side: right, offset: 0.25}, isMarkerHidden: true}
      - {id: out2, direction: out, anchor: {side: right, offset: 0.75}, isMarkerHidden: true}
      - {id: bottom, direction: in, anchor: {side: bottom}, isMarkerHidden: true}
    - id: report
      renderer: {type: card-note}
      position: {x: 320, y: 330}
      size: {width: 250, height: auto}
      data: {title: Its report, text: 'What it did, at any moment: counts by table, every action, the runs, the log, the errors met. Kept under it once it is over; written as a file at any time, with the plan as frozen and the execution as it was if wanted, and read again, read only.', tone: green}
      handles:
      - {id: top, direction: out, anchor: {side: top}, isMarkerHidden: true}
    - id: record
      renderer: {type: card-note}
      position: {x: 680, y: 0}
      size: {width: 270, height: auto}
      data: {title: A record, text: 'The target is asked for the same id. None: created. Every column equal: the same, nothing done. A column different: a conflict, logged with each column, never overwritten. Refused: failed, with the reason.', tone: blue}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: log
      renderer: {type: card-note}
      position: {x: 680, y: 260}
      size: {width: 270, height: auto}
      data: {title: The log, text: 'Runs and actions as a journal, the outcome of every record. A pause ends each action at its next page; the next run goes on from there, and a record done twice is the same.', tone: teal}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: heatmap
      renderer: {type: card-matrix}
      position: {x: 664, y: 440}
      size: {width: 302, height: auto}
      data:
        title: Migrate 会員情報
        rowHeadWidth: 110
        cellSize: 24
        columnHeadDirection: horizontal
        rowAxisLabel: ranges
        rowList: [{id: r1, label: '1 – 8'}, {id: r2, label: '9 – 16'}]
        columnList: [{id: c1, label: '1'}, {id: c2, label: '2'}, {id: c3, label: '3'}, {id: c4, label: '4'}, {id: c5, label: '5'}, {id: c6, label: '6'}, {id: c7, label: '7'}, {id: c8, label: '8'}]
        cellList:
        - {row: r1, column: c1, tone: green, title: done}
        - {row: r1, column: c2, tone: green, title: done}
        - {row: r1, column: c3, tone: green, title: done}
        - {row: r1, column: c4, tone: red, title: 'done, with records failed'}
        - {row: r1, column: c5, tone: green, title: done}
        - {row: r1, column: c6, tone: green, title: done}
        - {row: r1, column: c7, tone: amber, title: 'paused at a page'}
        - {row: r1, column: c8, tone: amber, title: 'paused at a page'}
        - {row: r2, column: c1, tone: slate, title: waiting}
        - {row: r2, column: c2, tone: slate, title: waiting}
        - {row: r2, column: c3, tone: slate, title: waiting}
        - {row: r2, column: c4, tone: slate, title: waiting}
        - {row: r2, column: c5, tone: slate, title: waiting}
        - {row: r2, column: c6, tone: slate, title: waiting}
        - {row: r2, column: c7, tone: slate, title: waiting}
        - {row: r2, column: c8, tone: slate, title: waiting}
      handles:
      - {id: top, direction: in, anchor: {side: top}, isMarkerHidden: true}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 460}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: plan-execution
      source: {nodeId: plan, handleId: right}
      target: {nodeId: execution, handleId: in1}
      label: {text: runs}
    - id: account-execution
      source: {nodeId: account, handleId: right}
      target: {nodeId: execution, handleId: in2}
      label: {text: worked through}
    - id: execution-record
      source: {nodeId: execution, handleId: out1}
      target: {nodeId: record, handleId: left}
      label: {text: every record}
    - id: execution-log
      source: {nodeId: execution, handleId: out2}
      target: {nodeId: log, handleId: left}
      label: {text: kept in}
    - id: log-heatmap
      source: {nodeId: log, handleId: bottom}
      target: {nodeId: heatmap, handleId: top}
      label: {text: drawn as}
    - id: report-execution
      source: {nodeId: report, handleId: top}
      target: {nodeId: execution, handleId: bottom}
      label: {text: what it did}
- path: /overview/diagram
  label: A diagram
  diagram:
    nodes:
    - id: source
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      data: {title: A doc page, text: 'Or a file, named by a path relative to the workspace or absolute: its diagram blocks, its migration objects. One source gives many diagrams.', tone: slate}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: imported
      renderer: {type: card-note}
      position: {x: 380, y: 0}
      size: {width: 250, height: auto}
      data: {title: Imported, text: 'It keeps what it took. Looked at, it checks its source: the same; changed (Update); missing or not found: drawn from what it took, and relinked to another path.', tone: teal}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: held
      renderer: {type: card-note}
      position: {x: 380, y: 200}
      size: {width: 250, height: auto}
      data: {title: Held, text: 'Its own data: written in the app, or an import let go.', tone: teal}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: resource
      renderer: {type: card-note}
      position: {x: 740, y: 90}
      size: {width: 240, height: auto}
      data: {title: Any resource, text: 'A plan, a database, an execution: shown under Diagrams on its page. A diagram is never needed: nothing reads it but a person.', tone: violet}
      handles:
      - {id: in1, direction: in, anchor: {side: left, offset: 0.3}, isMarkerHidden: true}
      - {id: in2, direction: in, anchor: {side: left, offset: 0.7}, isMarkerHidden: true}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 380}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: source-imported
      source: {nodeId: source, handleId: right}
      target: {nodeId: imported, handleId: left}
      label: {text: imported from}
    - id: imported-resource
      source: {nodeId: imported, handleId: right}
      target: {nodeId: resource, handleId: in1}
      label: {text: explains}
    - id: held-resource
      source: {nodeId: held, handleId: right}
      target: {nodeId: resource, handleId: in2}
      label: {text: explains}
- path: /overview/settings
  label: The settings
  diagram:
    nodes:
    - id: shared
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 230, height: auto}
      data: {title: Shared layers, text: 'Kept with the workspace by git: what everyone working on it shares. Any number of them, in order.', tone: slate}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: local
      renderer: {type: card-note}
      position: {x: 0, y: 220}
      size: {width: 230, height: auto}
      data: {title: Local layer, text: 'This checkout''s own, kept out of git: made by the first change.', tone: amber}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: final
      renderer: {type: card-note}
      position: {x: 320, y: 90}
      size: {width: 250, height: auto}
      data: {title: The settings as they are, text: 'The defaults, then each layer in order, a later one winning. Each value says which layer gave it.', tone: green}
      handles:
      - {id: in1, direction: in, anchor: {side: left, offset: 0.3}, isMarkerHidden: true}
      - {id: in2, direction: in, anchor: {side: left, offset: 0.7}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: hide
      renderer: {type: card-note}
      position: {x: 680, y: 90}
      size: {width: 240, height: auto}
      data: {title: Hide the example, text: 'The resources of the example leave the side panel, the overview and the lists. A path to one still opens it.', tone: violet}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
    - id: back
      renderer: {type: scene-link}
      position: {x: 0, y: 400}
      link: /overview
      data: {title: Back to all the resources, icon: arrow-right-left, tone: slate}
    connections:
    - id: shared-final
      source: {nodeId: shared, handleId: right}
      target: {nodeId: final, handleId: in1}
      label: {text: first}
    - id: local-final
      source: {nodeId: local, handleId: right}
      target: {nodeId: final, handleId: in2}
      label: {text: 'then, winning'}
    - id: final-hide
      source: {nodeId: final, handleId: right}
      target: {nodeId: hide, handleId: left}
      label: {text: for one}
```

## In the order you would meet them

| | Resource | What you do with it |
| --- | --- | --- |
| 1 | **Connection** | Say how a database is reached and as whom. For Dataverse online: a Microsoft account, by user and password or by signing in on Microsoft's page. |
| 2 | **Database** | Register a database instance, choosing the API system the tool speaks to it (kept for good), and read from it what is needed: the names of its tables, its option sets, its tables with their columns (a scan). It is neither source nor target: that is said by a migration plan. |
| 3 | **Canvas** | Look at tables of a database together; download its ER diagram as one HTML file. |
| 4 | **Scope** | Say which tables and option sets of a database are of concern, sorted into groups when wanted; plan the order its tables are migrated in, from their lookups. **Every view of tables can be narrowed to a scope**: the filter chip in the bar of the view (a scan, a canvas, a migration plan or execution, a migration check plan, a migration order, the ER diagram exported) chooses a scope or some of its groups, and only their tables are drawn; it is filled while it narrows, and says how many of how many are drawn. |
| 5 | **Migration plan** | Make it from two databases (the same one may be both), one question at a time: which databases, which tables of the source; its table maps are proposed from the names. Its tables are its own, copied in once from what was read. Then decide what the names could not tell: the target table of each source table, how each column is processed (copied, through an option set mapping, a constant, or left out: 移管対象外), how each option set maps; add steps by hand. How it runs is computed from it as you go (the preflight, batches of records by ranges of ids, the counts after), and its problems are read before anything runs. It is one document kept in versions: **Save**, **Save as a new version…**, **Discard…**, **Check out**. |
| 6 | **Connection pool** | When one account is too slow: many accounts, worked side by side. |
| 7 | **Migration execution** | *Execute…* a plan: the plan frozen as it is, run bound to accounts; pause it, bind other accounts, run it again; read its conflicts and what failed, record by record. |
| 8 | **Migration execution report** | What an execution did, at any moment: kept under it once it is over, written as a file whenever wanted (*Export a report…*), with the plan as frozen and the execution as it was if wanted; dropped on the window, it is read again, read only. |
| 9 | **Diagram** | Attach an explanation to any resource, drawn in the app or imported from a doc page. |

To try all of it without a Dataverse: the menu **⋯** of the app, *Example data…*, and *Add* beside a type of example. **Small** adds a few dozen rows of made-up data: two databases read, a migration plan of them with a step by hand, an execution of it bound to a pool of four accounts, a migration check plan with an execution already run and its report, diagrams held and imported. **Medium** adds thirty-six tables and some seven thousand rows, with what a real database has: hierarchies, a cycle between two tables, N:N relationships, tables renamed, masters found by code; and, on its source database, a scope of the lease business sorted into two groups, with the order its tables are migrated in. A type can be added as many times as wanted; each time is an example of its own (*Small 1*, *Small 2*), its resources named after it (*S1 Legacy*). Everything of an example is marked as an example and kept apart, in a data folder the app manages: **an example relates only to itself**, so nothing of your data, nor of another example, can use its resources (the app offers only what may be chosen), and *Example data…* makes one again as it was (*Reset…*) or takes it away (*Remove…*) whatever was changed in it, leaving your data and the other examples as they are. The button *Example data* at the top right of a landing page hides every example (or shows them again) in every tool, side panel included.

## Another tool: Migration check

After a migration, or between any two databases, one question is left: **is every row of the source in the target, and the same?** The tool **Migration check** (the post-migration check), reached by its icon in the strip at the left edge of the window (and opened directly by the executable `MigrationCheck`), answers it. It only reads the two databases; what it finds is a report you can export.

<!--renderComp=CardDiagramSwitch,height=600,title=The resources of Migration check-->
```yaml
version: 1
sceneList:
- path: /check
  label: Migration check
  diagram:
    nodes:
    - id: source
      renderer: {type: card-note}
      position: {x: 0, y: 0}
      size: {width: 240, height: auto}
      data: {title: 'Database: the source', text: 'A parameter of the plan: a name and a type, bound to a database, bound to another at any time. Its tables are those read of it last, or those copied into the plan; the plan also says which connection or pool reaches it when it runs.', tone: blue}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: target
      renderer: {type: card-note}
      position: {x: 0, y: 180}
      size: {width: 240, height: auto}
      data: {title: 'Database: the target', text: 'Another parameter: where the rows are looked for. The same database may be both.', tone: blue}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: migplan
      renderer: {type: card-note}
      position: {x: 0, y: 340}
      size: {width: 240, height: auto}
      data: {title: Migration plan (optional), text: 'Given to a migration check plan, its table maps say how records were found and how every column was written: an action takes them as its rules, by reference.', tone: violet}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: scope
      renderer: {type: card-note}
      position: {x: 0, y: 510}
      size: {width: 240, height: auto}
      data: {title: Scopes (optional), text: 'Which tables and option sets of each side are of concern: a scope of the database or of the plan, the whole of it or groups of it. Everything the plan offers, names and suggests is then of concern alone.', tone: blue}
      handles:
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: plan
      renderer: {type: card-note}
      position: {x: 400, y: 190}
      size: {width: 270, height: auto}
      data: {title: Migration check plan, text: 'A document kept in versions: a series of check actions, each about one source table and one target table (which rows are checked, how a row finds its row, how each column is judged the same), each naming its tables and columns and saying what it expects of them.', tone: teal}
      handles:
      - {id: in1, direction: in, anchor: {side: left, offset: 0.14}, isMarkerHidden: true}
      - {id: in2, direction: in, anchor: {side: left, offset: 0.38}, isMarkerHidden: true}
      - {id: in3, direction: in, anchor: {side: left, offset: 0.62}, isMarkerHidden: true}
      - {id: in4, direction: in, anchor: {side: left, offset: 0.86}, isMarkerHidden: true}
      - {id: right, direction: out, anchor: {side: right}, isMarkerHidden: true}
    - id: execution
      renderer: {type: card-note}
      position: {x: 830, y: 40}
      size: {width: 260, height: auto}
      data: {title: Migration check execution, text: 'The plan as it was when the execution was made, frozen into a resource of its own: it says which version of which plan it came from, and follows none of it. Run table by table in batches of rows; paused and resumed; a batch is done whole or done again.', tone: green}
      handles:
      - {id: left, direction: in, anchor: {side: left}, isMarkerHidden: true}
      - {id: bottom, direction: out, anchor: {side: bottom}, isMarkerHidden: true}
    - id: report
      renderer: {type: card-note}
      position: {x: 830, y: 300}
      size: {width: 260, height: auto}
      data: {title: Migration check execution report, text: 'For every action: how many rows are the same, different, missing, found several times; the columns that differ; the first rows of each; the runs, their log, the errors met. Written as a file at any moment, with the plan and the execution if wanted, and read again.', tone: green}
      handles:
      - {id: top, direction: in, anchor: {side: top}, isMarkerHidden: true}
    connections:
    - id: source-plan
      source: {nodeId: source, handleId: right}
      target: {nodeId: plan, handleId: in1}
      label: {text: source}
    - id: target-plan
      source: {nodeId: target, handleId: right}
      target: {nodeId: plan, handleId: in2}
      label: {text: target}
    - id: migplan-plan
      source: {nodeId: migplan, handleId: right}
      target: {nodeId: plan, handleId: in3}
      label: {text: rules from}
    - id: scope-plan
      source: {nodeId: scope, handleId: right}
      target: {nodeId: plan, handleId: in4}
      label: {text: of concern}
    - id: plan-execution
      source: {nodeId: plan, handleId: right}
      target: {nodeId: execution, handleId: left}
      label: {text: 'frozen by (a copy)'}
    - id: execution-report
      source: {nodeId: execution, handleId: bottom}
      target: {nodeId: report, handleId: top}
      label: {text: when complete}
```

| | What you do there |
| --- | --- |
| **Make a plan** | *New migration check plan* makes one at once; *From a migration plan…* makes one with the two databases of the migration plan, the migration plan itself, and an action for every table map that can be checked. On its page, **Parameters** says which databases it works on and through what each is reached. The tables an action checks are **the plan's own**: copied into the plan when the action is made (from a database as it was read), they follow the database no more. **Tables** lists them: where each is assumed to be, its versions, and whether its database as read has it as the plan does. |
| **Say what is of concern** | A database of thousands of tables is narrowed first: on the page of the database (or of the plan), **Scopes** makes a set of tables or of option sets (*Add tables…* ticks them under a search, or names are pasted), sorted into **groups** when wanted. *Change…* of a parameter then chooses its tables and option sets of concern: a scope, the whole of it or some of its groups (*Facility:{Masters,Ledgers}*). From then on the plan offers, names and suggests those alone. A scope is also **a file of its own**: *Export…* in the ⋯ of its page writes it, and *Import a scope…* (choose *A scope file*) or a drop on the window brings it into any database or plan, as a copy saying the file it came from. |
| **Add actions** | *Add actions…* asks one question at a time, the steps shown at its top: what the action checks (rows compared, or rows counted), one pair of tables or several at once, and then for several where they come from: **the tables of concern, paired** (every source table with the target table it most likely corresponds to, by their names, also without the prefix of their publisher, and their columns, each pair ticked or changed, with how likely it is) or the table maps of a migration plan given to the plan; the databases, the tables, how the columns are compared at first, and a last look at what will be added. The columns of each pair are matched and compared the way their types call for, but the columns left out (作成者, 作成日, 更新者, 更新日 unless you say otherwise). The diagram **Check mapping** draws every action as a line from its source table to its target table; a line opens its columns. |
| **Say which rows** | In an action, **Rows of the source checked** and **Rows of the target checked** (their tiles at the top of the form of the action, or their labels in the scene of the action): a condition on a column (`state is 0`), or conditions joined by *All of*, *Any of*, *Not* (one item: to negate several, a group inside it), nested as deep as needed, drawn under them as you write them. *Common conditions* adds the usual ones at once: changed after a time, not changed since a time, made after a time, active rows only. A row of the source whose row in the target the target's conditions leave out is not checked; a row with no row in the target is still missing. The source may also read **a set of rows given by their ids** instead of its whole table (*Which rows are read* at the top of that form: the ids one a line); its conditions then keep or leave out the rows of the set. |
| **Say how a row is found** | **Rows found by**, beside it: *The same id* (the default), or *Found by key*: the columns whose values name the row. A row with no row of that key is **missing**; several rows of one key are **ambiguous**, an abnormality of the target. The scene of the action draws it in amber: a line from the id of the source table to the id of the target table, or from the columns of the key, through **AND** when there are several. |
| **Keep versions** | Under the title of a plan, the line of its version: a change is kept as *not saved* until **Save into version N** or **Save as a new version…**; **Discard…** throws it away; **Versions** lists them, each read whole or checked out. A version an execution was made from is kept as it was (a lock): the changes after it are saved as a new version. *Run* with changes not saved asks first whether to save them. The list of the plans shows them as documents, as icons or as a list. |
| **A table not there yet** | A plan can check a table before the migration makes it. In *Add actions…*, the target table may be **a copy of the source table, made for the target**: the copy is a table of the plan, assumed to be in the target database, and its rows are read there when the plan runs. On its page (**Tables** › the table) its names and columns are changed to what the target will have: **New version** keeps the version the actions read as it was; **Its actions here…** moves them to another version. Once the target is made and read again, **Copy again from its database** takes the table as it is there, as a new version. |
| **When a table or a column is gone** | A plan names what it takes: an action names a table of the plan and the version it reads, a column by its name with what it expects of it (its type, its option set). Moved to another table or version, or when a column is changed in its table, what is not found is listed under **What it depends on** (the details of the plan): the action or the rule that needs it is left out, the rest runs. **Another table…**, **Another column…** point the actions at another table of the plan (or version) or another column; **Take it as it is** accepts a change; **The table…** opens the table to put a column back; **Copy it again** takes a table again from its database as read; **Bind…** binds the parameter to another database. A table its database does not have (yet), or has otherwise, is said too, and nothing is left out for it. |
| **Put the actions in order** | On the page of a plan, *Details*: drag an action by the handle at the start of its row, or move it with its arrows. They run in that order |
| **Read a plan** | *Document* at the top right of its page: what it is given, which table is checked against which, every action with its rules. A title folds its part; *Fold all* leaves the contents. An earlier version is read the same: *Versions*, *Read the version* |
| **Read what an execution ran** | On the page of an execution, the badge *Plan: …, version N* opens the plan as it was frozen, read only, as a document or as its scenes: never the plan itself, which may have changed since. |
| **Find an action, a table, a column** | The list **Actions** is searched by a name or a table; in the scenes, *Find an action…* (the **+** of the bar) goes to the scene of the one chosen. A dropdown of many tables, columns or options has a search at its top. |
| **Say when a column is the same** | A row of the table of rules opens it. *The same value*; *Through steps* (the source value is first trimmed, made half-width, cut to digits …: the same operators a migration plan writes a column through, with a value to try and the steps drawn); *Lookup* (the same record by its id, or by its name when the ids differ on purpose, or **the same values in the records referred to**: the columns of the two records said the same, one, several, any of them, as deep as needed, with the conditions drawn); *Option set* (the same value, the same label, or through an option set mapping); *Not compared* (廃棄). |
| **Compare a column through steps** | *Through steps* answers one question, is it the same, and says why when it is not. Under a value that is a lookup, **A column of its record** goes on to what the record it refers to holds (and on again, when that is a lookup); under an option, **The label of the option**. The two sides may be of different types: a text `10.0` is the number 10. *Tested as* asks for the same value, or for one containing the other. *Another, both to hold (AND)* or *either enough (OR)* adds a comparison of other columns |
| **See how a row was judged** | In an execution, open an action, then a row. Each column compared through steps is drawn with the values of that row on its lines, green where a comparison holds, red where it does not, down to the answer |
| **Change it where it is drawn** | **The plan in scenes** draws the plan; an action opens as its two tables, each column of the source saying how it is compared. Click the cell *Compared as* of a column to choose its way; drag from a row to a row of the other table to say which column it is held against (pull a line off to drop the rule); click **Settings** for its name, its batch and whether it runs; click its title to rename it; then *Save*. An option set mapping the same way, by the cell *Paired with* of an option or its line. What makes, orders or removes something is under the **+** of the bar and a right-click. |
| **Try it** | *Try it* in an action runs it on its first rows and shows what it would report, keeping nothing. |
| **Run it** | *Run* makes an **execution**: the plan frozen as it is, then checked table by table, each cut into batches of rows (the size is an option of the plan). Its page shows every batch as a block in its state; *Pause* and *Resume* at any time. |
| **Read the result** | The figures of the execution (the same, different, missing, ambiguous, not judged), each action with its counts, and in an action the columns that differ and the rows themselves, with both values. Below them, what its runs did: the **errors** met (a row opens one whole), the **runs** (when each started and stopped, how it ended) and the **log**. Once complete the execution holds its **report**. **A row *the same* is the same in the columns compared**, and the result does not list the others yet: the plan does, with a warning for each column Dataverse never answers in a row. Such columns are never compared: a party list (the to, cc, bcc of an email) among them, so who an email went to is not checked; check its parties with an action of their own on the table `activityparty`. |
| **Keep a report** | *Export a report…* writes the report as a file at any moment, complete or not (a failed or paused execution says why it stopped), asked step by step: with the plan as the execution froze it or not, with the execution as it was (every row) or not, as one YAML file or a zip. Drop the file on the window to read it again: it is listed under **Migration check execution reports**, read only, and opens the plan and the execution it holds. |
| **Make a plan from plans there are** | On the page of the plans, the caret beside *New migration check plan*, **From existing plans…**: tick actions of any of them, look into one with its eye, drag them into the order they should run, rename them. The plans they come from stay as they are |
| **Hand a check on to be run elsewhere** | *Export*, **For the execution tool…** on the page of a plan: a folder (or a zip) holding the plan and the connections of its two databases, a pool with all of its accounts, their passwords when you say so. The last step shows everything that goes into it, and the connections can still be changed there. Put beside the *Migration check execution tool* it runs as it is: whoever runs it presses *Start*. A folder with passwords in it is handed only to who may use them |
| **Check again what did not pass** | On the page of an execution, *Derive an execution…* makes a new execution of **the rows it found of some outcomes**: different, missing, ambiguous or not judged at first, any of them as you choose, gathered across its batches into a set of rows per action, by the actions you tick. It runs the plan the first one froze, narrowed to those rows, and says what it was derived from without following it: run it once the cause is fixed, to see what still differs. It can be derived from in its turn. |

It writes nothing into either database, and it is neither the preflight nor the counts after of a migration plan, nor the comparison a migration execution makes of the records it writes: those say what a run is about to do and did; this one reads both sides afterwards, whoever wrote them.

## Another tool: SQL to FetchXML

The app also holds a tool that has nothing to do with rows, reached in the same strip (and opened directly by the executable `Sql2FetchXml`). It writes a SQL `SELECT` statement as the **FetchXML** query asking for the same rows, which is the form a Dataverse database is asked in.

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
| **Keep** | The page is a **playground**: *Save as a query* makes a query of what it holds and shows it, named *Query 1*, *Query 2* …, while the playground starts again from its example; *New FetchXML query* in the list of queries makes one with an example in it. A query kept is renamed by the pencil beside its name and changed on its own page: **Save** makes a version, with a note of what changed, **Versions** reads an older one or makes it the text again, and **Example…** fills it with an example (*Revert* gives the saved text back). |
| **Describe** | *Details…* of a query: its description, its group, and metadata of your own (names with values, or JSON). |
| **Group** | Queries that belong together are put in a group; a query is in one group or in none. |
| **Look names up** | *Names from…* chooses a database of the workspace: the translation then checks table and column names against what was read of it, and `COUNT(*)` counts its real primary key. Nothing is read from the database for this. |

It only translates: the query is sent by whatever you paste it into. It is not the *TDS endpoint* listed among the API systems, which is real SQL run by an online database.

### When one query is not enough: T-SQL to C#

A script that ran on the SQL Server of an on-premises database often says more than one FetchXML query can: it is a **batch** (a statement put together as text in variables and run by `EXEC`), it computes columns, turns rows into columns, joins the result of another query. The page **T-SQL to C#** of the same tool writes such a script as a **C# program** that asks Dataverse the FetchXML queries it needs and computes the rest itself, to be built and scheduled as a batch.

```text
declare @sql nvarchar(max) = N'select …'          1 Read answers ┄┄┄┄┄┄┄┄┄┄┄┐      Batch.cs
exec(@sql)                                 ──▶    2 Keep the rows of WHERE   ▼      Query/01-a.fetchxml
                                                  │            3 Read details       Query/02-….fetchxml
                                                  4 Join ◀─────┘                    Program.cs, Runtime/…
T-SQL, as it ran on the database                  the steps, in the order they run   the files of the program
```

| | What you do there |
| --- | --- |
| **Write** | Paste the T-SQL at the left (**Example…** puts one there, from a single statement to a batch run by `EXEC`). At the right, **Show** *Steps*, *Files*, or both, side by side or one over the other: the reads and the steps as a diagram in the order they run, and the folder of the program. |
| **Follow a step** | Drag the steps to move them, the wheel to zoom. Click a step: a small card beside it links to its T-SQL and its C#, and both are selected in the T-SQL and in the files (*Go to the code* at the top right of the steps turns that off). All that is said of the step, its code with it, stands under the steps, and folds away by its title line. |
| **Another window** | The files of the program can be shown in a window of their own, beside or on another screen (the button beside the folder's name); the T-SQL and the steps stay in the main window, and closing that window brings the files back. |
| **Read the hints** | What the conversion decided is listed under the texts: a column taken for a label, a view of the database left out. A part that has no rule yet is an error with its place: nothing is guessed, and the program is written once none is left. |
| **Decide** | The options (the button beside *Show*): the SDK the program connects with, how joined tables are read, and which columns ending in `name` are labels. |
| **Save** | The button at the right of the panel writes the program as a folder (a zip in a browser). Its `README.md` says how to build, set and schedule it, and what to check. |
| **Keep** | *Save as a query*, as for a statement (this page is a playground too): a query kept says what it is **written as**, a FetchXML query or a C# program. *New C# program* in the list of queries makes one at once, with an example in it. |

The program has not run against your data when it is written: build it and run it beside the original on the same data, and compare the rows, before it replaces the original.
