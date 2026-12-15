// The overview of a database (doc/dmt_impl_ui.md#the-overview-of-a-database): everything read from it
// and done to it on one canvas of scenes, as the landing page of a tool stands its resources, and each
// result opened where it stands. Every segment of a path is a scene:
//
//   /database                 a block board (graph/block-board.js): how it is reached, its table scans,
//                             its option set scans, its canvases made by hand, its scopes, its migration
//                             orders, the actions reading from it, what uses it. Two views: the lines of
//                             what is made from what (a scan result and a scope to the orders computed
//                             from them), and the blocks alone
//   /database/scans           its scan results: of tables, of option sets
//   /database/scans/{canvas}  one scan result, mounted: the scenes of a canvas (Canvas.jsx,
//                             canvasProviderBuild) at the version chosen, narrowed to the scope chosen
//   /database/orders          its migration orders
//   /database/orders/{order}  one, mounted: the scenes of a migration order (mig-table-order-scenes.js)
//
// The scenes mounted are read by the page when they are gone to, so a mount is a scene saying that it
// is being read until it is (switchProviderCompose of cloud-dev-vis: SwitchMount.js). What is chosen of a
// scan result (a version, a scope) is remembered (uiState database.readingChosen) and read here as text.
//
//   databaseBoardBuild(view, { word, isLineShown })      the board of the first scene
//   databaseProviderBuild(view, { word, act, signature, mountList })   the provider of the scenes
//     view   what the page read: { database, connectionList, poolList, isReachable, tableNames, choiceNames,
//            actionList, canvasList, scopeList, orderList, useList, chosenByCanvas, runningAction }
//     act    { go(path) (a page of the app), do(what) (an action: scan:{id}, bind, pool-new, canvas-new,
//            order-new, order-of:{canvas}, order-excel:{order}, scope-new:{type}, versions:{canvas}, detail,
//            action-show:{id}: the row of an action marked in the details, not run), tableOpen(logical) }
//     mountList   [{ mount: { path, sourcePath, label }, provider?, message? }] (switchProviderCompose)
import { switchProviderCompose } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/SwitchMount.js';
import { FilePlus2, FileSpreadsheet, Filter, History, LayoutList, Link2, Play, Plus, RefreshCw, Waypoints } from 'lucide-react';
import { timeShort } from '@wwf971/react-comp-misc/mui/time-text.js';
import { KIND } from '../resource.js';
import { BOARD_LINE, blockBoardBuild } from './block-board.js';

export const DATABASE_SCENE_ROOT = '/database';
export const SCANS = '/database/scans';
export const ORDERS = '/database/orders';
// how the board draws the migration orders planned from what the database holds (the plugin Migration order
// planning keeps them: plugins/mig-order-planning; the page gives the board their rows)
const ORDER_LOOK = { many: 'Migration orders', icon: 'waypoints', tone: 'violet' };
export const scanPathOf = (canvas) => `${SCANS}/${canvas}`;
export const orderPathOf = (order) => `${ORDERS}/${order}`;
export const CHOICE_SCAN = 'scan-choice-list';

const wordPlain = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (_, key) => param[key] ?? '') : text);

// a scan result is of option sets when the scan of option sets made it, else of tables: what a scope
// narrowing it is a set of
export const scanTypeOf = (canvas) => (canvas?.action === CHOICE_SCAN ? 'choice' : 'table');

// ---------- what is chosen of a scan result, remembered (uiState database.readingChosen)
//   {database}/{canvas}/version   a version of it; none: its head, which follows every new scan
//   {database}/{canvas}/scope     a scope of the database narrowing it (doc/dmt_core_scope.md#narrowing-a-view):
//                                 {scope id}, or {scope id}/{group id},{group id}... (some of its groups)
// The overview of the database and the page of the canvas show it with what is chosen here, alike

export const readingChosenKeyOf = (database, canvas, what) => `${database}/${canvas}/${what}`;

export function readingChosenRead(map, database, canvas) {
  const value = map ?? {};
  const version = value[readingChosenKeyOf(database, canvas, 'version')] || '';
  const [scope, group] = String(value[readingChosenKeyOf(database, canvas, 'scope')] || '').split('/');
  const groupList = String(group || '').split(',').filter(Boolean);
  return { version, scope: scope ? { holder: database, scope, ...(groupList.length ? { groupList } : {}) } : null };
}

// the map with what is chosen of one scan result: version '' (the head) and scope null are forgotten
export function readingChosenWrite(map, database, canvas, { version, scope }) {
  const next = { ...(map ?? {}) };
  const set = (what, text) => { if (text) next[readingChosenKeyOf(database, canvas, what)] = text; else delete next[readingChosenKeyOf(database, canvas, what)]; };
  if (version !== undefined) set('version', version);
  if (scope !== undefined) set('scope', scope?.scope ? [scope.scope, (scope.groupList ?? []).join(',')].filter(Boolean).join('/') : '');
  return next;
}

// a scope as it is named: its name, with the groups of it named (Members:Core, Members:{Core,Ledgers})
export function scopeRefTextOf(scopeList, ref) {
  if (!ref?.scope) return '';
  const scope = (scopeList ?? []).find((one) => one.id === ref.scope);
  if (!scope) return ref.scope;
  const nameList = (scope.groupList ?? []).filter((one) => (ref.groupList ?? []).includes(one.id)).map((one) => one.name);
  return nameList.length === 0 ? scope.name : nameList.length === 1 ? `${scope.name}:${nameList[0]}` : `${scope.name}:{${nameList.join(',')}}`;
}

// the words saying which reading of a scan result is shown, after how many it holds
export function readingTextOf(chosen, { word = wordPlain, scopeList = [] } = {}) {
  return [chosen?.version ? word('an older version') : '', chosen?.scope ? word('scope {name}', { name: scopeRefTextOf(scopeList, chosen.scope) }) : ''].filter(Boolean).join(' · ');
}

// ---------- the board

const headOf = (title, text, icon, tone, link = '') => ({ data: { title, text, icon, tone }, link });
const countOf = (canvas) => (scanTypeOf(canvas) === 'choice' ? canvas.choiceCount : canvas.tableCount) ?? 0;

function blockListBuild(view, { word }) {
  const canvasList = view.canvasList ?? [];
  const scanList = canvasList.filter((one) => one.origin === 'action');
  const scanRowOf = (canvas) => ({ id: `scan:${canvas.id}`, link: scanPathOf(canvas.id),
    data: { title: word(canvas.name), icon: scanTypeOf(canvas) === 'choice' ? 'list-checks' : 'network', tone: scanTypeOf(canvas) === 'choice' ? 'violet' : 'teal',
      text: [word(scanTypeOf(canvas) === 'choice' ? '{count} option sets' : '{count} tables', { count: countOf(canvas) }),
        readingTextOf(view.chosenByCanvas?.[canvas.id], { word, scopeList: view.scopeList })].filter(Boolean).join(' · ') } });
  const tableNames = view.tableNames ?? {};
  const choiceNames = view.choiceNames ?? {};
  const scopeTypeWord = { table: 'set of tables', choice: 'set of option sets' };
  const actionList = view.actionList ?? [];
  return {
    reach: { id: 'reach', tone: 'amber', moreLink: 'do:detail', head: headOf(word('Connections'), view.connectionList?.length ? word('{count} reaching it', { count: view.connectionList.length }) : word('Reached by no connection yet.'), 'plug', 'amber', 'do:detail'),
      rowList: [
        ...(view.connectionList ?? []).map((one, index) => ({ id: `connection:${one.id}`, link: `go:/connection/${one.id}`,
          data: { title: one.name, text: [index === 0 && view.connectionList.length > 1 ? word('by default') : '', one.text].filter(Boolean).join(' · '), icon: 'plug', tone: 'amber' } })),
        ...(view.poolList ?? []).map((one) => ({ id: `pool:${one.id}`, link: `go:/pool/${one.id}`, data: { title: one.name, text: one.text, icon: 'layers', tone: 'amber' } })),
      ],
      ghostList: [{ id: 'ghost:bind', title: word('Choose connections…'), link: 'do:bind' }, { id: 'ghost:pool', title: word('New pool…'), link: 'do:pool-new' }] },
    table: { id: 'table', tone: 'teal', rowMax: Infinity, head: headOf(word('Table scans'), tableNames.time ? word('{count} table names listed {time}', { count: tableNames.count, time: timeShort(tableNames.time) }) : word('The table names were not listed yet'), 'network', 'teal', SCANS),
      rowList: scanList.filter((one) => scanTypeOf(one) === 'table').map(scanRowOf) },
    choice: { id: 'choice', tone: 'violet', rowMax: Infinity, head: headOf(word('Option set scans'), choiceNames.time ? word('{count} option sets saved {time}', { count: choiceNames.count, time: timeShort(choiceNames.time) }) : word('No option set read yet'), 'list-checks', 'violet', SCANS),
      rowList: scanList.filter((one) => scanTypeOf(one) === 'choice').map(scanRowOf) },
    canvas: { id: 'canvas', tone: 'teal', moreLink: 'do:detail', head: headOf(word('Canvases made by hand'), word('{count} canvases', { count: canvasList.length - scanList.length }), 'network', 'teal', 'do:detail'),
      rowList: canvasList.filter((one) => one.origin !== 'action').map((one) => ({ id: `canvas:${one.id}`, link: `go:/database/${view.database.id}/canvas/${one.id}`,
        data: { title: one.name, text: word('{count} tables', { count: one.tableCount ?? 0 }), icon: 'network', tone: 'teal' } })),
      ghostList: [{ id: 'ghost:canvas', title: word('New canvas…'), link: 'do:canvas-new' }] },
    scope: { id: 'scope', tone: 'blue', moreLink: 'do:detail', head: headOf(word(KIND.scope.many), word('{count} of the database', { count: view.scopeList?.length ?? 0 }), KIND.scope.icon, KIND.scope.tone, 'do:detail'),
      rowList: (view.scopeList ?? []).flatMap((one) => [
        { id: `scope:${one.id}`, link: `go:${one.path}`, data: { title: one.name, icon: 'filter', tone: one.type === 'choice' ? 'violet' : 'blue', statusTone: one.isEmpty ? 'amber' : undefined,
          text: [word(scopeTypeWord[one.type] ?? one.type), word('{count} items', { count: one.itemCount ?? 0 })].join(' · ') } },
        ...(one.groupList ?? []).map((group) => ({ id: `scope:${one.id}:${group.id}`, level: 1, link: `go:${one.path}`, data: { title: group.name, text: word('{count} items', { count: group.itemCount ?? 0 }), icon: 'layers', tone: 'slate' } })),
      ]),
      ghostList: [{ id: 'ghost:scope-table', title: word('New table scope'), link: 'do:scope-new:table' }, { id: 'ghost:scope-choice', title: word('New option set scope'), link: 'do:scope-new:choice' }] },
    order: { id: 'order', tone: ORDER_LOOK.tone, rowMax: Infinity, head: headOf(word(ORDER_LOOK.many), word('{count} planned', { count: view.orderList?.length ?? 0 }), ORDER_LOOK.icon, ORDER_LOOK.tone, ORDERS),
      rowList: (view.orderList ?? []).map((one) => ({ id: `order:${one.id}`, link: orderPathOf(one.id),
        data: { title: one.name, icon: 'waypoints', tone: 'violet', statusTone: one.isOrdered === false ? 'amber' : undefined,
          text: [word('{count} tables', { count: one.count?.table ?? 0 }), one.count?.cycle ? word('{count} cycles', { count: one.count.cycle }) : '', one.scope?.text ?? ''].filter(Boolean).join(' · ') } })),
      ghostList: [{ id: 'ghost:order', title: word('Plan the order…'), link: 'do:order-new' }] },
    action: { id: 'action', tone: 'slate', rowMax: Infinity, head: headOf(word('Actions'), word('What reads from the database: a click shows it in the details, its menu runs it'), 'play', 'slate'),
      rowList: actionList.map((action) => {
        const isRunning = view.runningAction === action.id;
        return { id: `action:${action.id}`, link: `do:action-show:${action.id}`,
          data: { title: word(action.label), icon: action.product ? 'refresh' : 'play', tone: 'slate', statusTone: isRunning ? 'blue' : undefined,
            text: isRunning ? word('running…') : action.product?.time ? word('ran {time}', { time: timeShort(action.product.time) }) : word('never run') } };
      }) },
    use: { id: 'use', tone: 'green', moreLink: 'do:detail', head: headOf(word('In use'), view.useList?.length ? word('{count} naming it', { count: view.useList.length }) : word('Nothing names it yet'), 'link', 'green'),
      rowList: (view.useList ?? []).map((one) => ({ id: `use:${one.path}`, link: `go:${one.path}`, data: { title: one.label, text: one.text ?? '', icon: KIND[one.kind]?.icon, tone: KIND[one.kind]?.tone } })) },
  };
}

// what is made from what: a scan result and a scope to the orders computed from them (an option set scope
// derived from a table scope stands in the same block: the board draws no line within a block)
export function databaseLineList(view) {
  const lineList = [];
  const add = (source, target) => lineList.push({ id: `made:${source}>${target}`, source, target, style: BOARD_LINE });
  for (const order of view.orderList ?? []) {
    for (const canvas of order.canvasList ?? []) add(`scan:${canvas}`, `order:${order.id}`);
    if (order.scopeId) add(`scope:${order.scopeId}`, `order:${order.id}`);
  }
  return lineList;
}

export function databaseBoardBuild(view, { word = wordPlain, isLineShown = true } = {}) {
  const block = blockListBuild(view, { word });
  const blockList = [block.reach, block.action, block.table, block.choice, block.canvas, block.scope, block.order, block.use];
  return blockBoardBuild({ blockList, lineList: isLineShown ? databaseLineList(view) : [], isLineShown });
}

// ---------- the commands: what can be done in a scene, or with a thing of it (a right-click)

function commandListGet(view, { word, act }, path, target) {
  const doing = (what) => () => { act.do(what); };
  // what cannot be done now is shown, greyed out, with why
  const disabledIf = (reason, command) => (reason ? { ...command, isDisabled: true, reason, description: reason, start: () => undefined } : command);
  const busy = view.runningAction ? word('A scan is running on this database: wait for it') : '';
  const reason = view.isReachable ? busy : word('Reached by no connection yet.');
  const scanCommandListOf = (canvasId) => {
    const canvas = (view.canvasList ?? []).find((one) => one.id === canvasId);
    if (!canvas) return [];
    const list = [
      disabledIf(reason, { id: 'scan-again', label: word('Run the scan again'), description: word('A new version, keeping what changed'), icon: RefreshCw, start: doing(`scan:${canvas.action}`) }),
      { id: 'versions', label: word('Versions…'), description: word('Its versions, its head, its data'), icon: History, start: doing(`versions:${canvas.id}`) },
      { id: 'page', label: word('Open as a page'), description: word('The canvas on a page of its own'), icon: LayoutList, start: () => { act.go(`/database/${view.database.id}/canvas/${canvas.id}`); } },
    ];
    if (scanTypeOf(canvas) === 'table') list.splice(1, 0, { id: 'order-of', label: word('Plan the migration order of it'), description: word('Of the tables shown: the version and the scope chosen'), icon: Waypoints, start: doing(`order-of:${canvas.id}`) });
    return list;
  };
  const orderCommandListOf = (orderId) => {
    const order = (view.orderList ?? []).find((one) => one.id === orderId);
    if (!order) return [];
    return [
      { id: 'order-excel', label: word('Export as Excel…'), description: word('Its tables level by level, a row per lookup, its cycles'), icon: FileSpreadsheet, start: doing(`order-excel:${order.id}`) },
      { id: 'page', label: word('Open as a page'), description: word('The migration order on a page of its own'), icon: LayoutList, start: () => { act.go(order.path); } },
    ];
  };
  const scanMatch = String(path ?? '').match(/^\/database\/scans\/([^/@]+)/);
  if (scanMatch) return scanCommandListOf(scanMatch[1]);
  const orderMatch = String(path ?? '').match(/^\/database\/orders\/([^/@]+)/);
  if (orderMatch) return orderCommandListOf(orderMatch[1]);
  const nodeId = target?.node?.id ?? '';
  if (nodeId.startsWith('scan:')) return scanCommandListOf(nodeId.slice(5));
  if (nodeId.startsWith('order:')) return orderCommandListOf(nodeId.slice(6));
  if (nodeId.startsWith('action:')) {
    const action = (view.actionList ?? []).find((one) => one.id === nodeId.slice(7));
    if (!action) return [];
    return [
      disabledIf(reason, { id: 'run', label: word(action.product ? 'Run it again' : 'Run it'), description: word(action.product ? 'A new version, keeping what changed' : 'Read from the database now'), icon: action.product ? RefreshCw : Play, start: doing(`scan:${action.id}`) }),
      { id: 'show', label: word('Show it in the details'), description: word('Its row in the table of the scans, marked'), icon: LayoutList, start: doing(`action-show:${action.id}`) },
    ];
  }
  if (path !== DATABASE_SCENE_ROOT && path !== SCANS && path !== ORDERS) return [];
  return [
    ...(view.actionList ?? []).map((action) => disabledIf(reason, { id: `scan:${action.id}`, label: word(action.label), description: action.description ? word(action.description) : '', icon: action.product ? RefreshCw : Play, start: doing(`scan:${action.id}`) })),
    { id: 'order-new', label: word('Plan the order…'), description: word('The order its tables can be migrated in'), icon: Waypoints, start: doing('order-new') },
    { id: 'canvas-new', label: word('New canvas…'), description: word('A canvas of your own, its tables put on it by hand'), icon: FilePlus2, start: doing('canvas-new') },
    { id: 'scope-table', label: word('New table scope'), icon: Filter, start: doing('scope-new:table') },
    { id: 'scope-choice', label: word('New option set scope'), icon: Filter, start: doing('scope-new:choice') },
    { id: 'bind', label: word('Choose connections…'), icon: Link2, start: doing('bind') },
    { id: 'pool-new', label: word('New pool…'), icon: Plus, start: doing('pool-new') },
  ];
}

// ---------- the provider

export function databaseProviderBuild(view, { word = wordPlain, act, signature, mountList = [] } = {}) {
  const name = view.database?.name ?? view.database?.id ?? '';
  const sceneByPath = new Map();
  const block = blockListBuild(view, { word });
  const sceneOf = (path) => {
    if (sceneByPath.has(path)) return sceneByPath.get(path);
    let scene = null;
    if (path === DATABASE_SCENE_ROOT) {
      scene = { path, label: name, isTitleHidden: true, viewDefault: 'flow', viewList: [
        { id: 'flow', label: word('What is made from what'), description: word('A line from a scan result or a scope to what is computed from it'), diagram: databaseBoardBuild(view, { word, isLineShown: true }) },
        { id: 'blocks', label: word('Blocks'), description: word('Everything of the database, the blocks alone'), diagram: databaseBoardBuild(view, { word, isLineShown: false }) },
      ] };
    }
    if (path === SCANS) scene = { path, label: word('Scan results'), description: word('What the scans of tables and of option sets read'), diagram: blockBoardBuild({ blockList: [block.table, block.choice], isLineShown: false }) };
    if (path === ORDERS) scene = { path, label: word(ORDER_LOOK.many), diagram: blockBoardBuild({ blockList: [block.order], isLineShown: false }) };
    sceneByPath.set(path, scene);
    return scene;
  };
  const own = {
    signature,
    root: DATABASE_SCENE_ROOT,
    title: name,
    labelGet: (path) => sceneOf(path)?.label ?? path,
    childListGet: (path) => (path === DATABASE_SCENE_ROOT
      ? [{ path: SCANS, label: word('Scan results'), description: word('What the scans read') }, { path: ORDERS, label: word(ORDER_LOOK.many) }] : []),
    sceneGet: (path) => sceneOf(path),
    // a link the provider answers: a page of the app (go:), an action (do:), a table of an order (table:)
    linkOpen: (link) => {
      const text = String(link);
      if (!act) return false;
      if (text.startsWith('go:')) { act.go(text.slice(3)); return true; }
      if (text.startsWith('do:')) { act.do(text.slice(3)); return true; }
      if (text.startsWith('table:')) { act.tableOpen?.(text.slice(6)); return true; }
      return false;
    },
    commandListGet: (path, target) => (act ? { list: commandListGet(view, { word, act }, path, target), placeholder: word('What to do') } : []),
  };
  return switchProviderCompose({ own, mountList, signature });
}
