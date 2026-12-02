// The canvas of a migration plan (doc/dmt_core_mig_plan.md#in-the-app): everything the plan is on one canvas
// of scenes, the way the overview of a database stands what was read of it (graph/database-scenes.js), and
// each part opened where it stands. Every segment of a path is a scene:
//
//   /plan              a block board (graph/block-board.js): its source and target, each with the tables
//                      of the plan assumed to be in it; its table maps between them; its option set
//                      mappings; how it runs (its groups of actions); its steps by hand; what it depends
//                      on and is not found as expected; the executions made of it. Two views: the lines of
//                      what reads what (a source table to the maps reading it, a map to the table it writes),
//                      and the blocks alone
//   /plan/maps         mounted: the scenes of its table maps (graph/mig-map-scenes.js: both sides, a line
//                      per map, a pair of tables, a column through its steps, the option set mappings)
//   /plan/run          mounted: the scenes of how it runs (graph/mig-plan-scenes.js: the groups by their
//                      dependencies, a group's actions, an action's chain of operator nodes)
//
// What is edited is edited where it is drawn: a click on a table, a map, a mapping, a step opens its form;
// what makes something is a dashed row of its block and a command of the bar (the + and a right-click).
//
//   migPlanBoardBuild(plan, { word, isLineShown, execList })   the board of the first scene
//   migPlanBoardScoped(plan, setBySide)   the plan narrowed by a table scope of each side (logical names, null: none):
//                                         its tables of that side, the maps between what is kept; { plan, count }
//   migPlanProviderBuild(plan, { word, act, signature, execList, mountList })   the provider of the scenes
//     act    { go(path) (a page of the app), do(what): param:{side}, table:{id}, table-add:{side}, map:{id},
//            map-add, choice:{key}, choice-new, manual, option, exec-new, depend }
import { switchProviderCompose } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/SwitchMount.js';
import { Database, FilePlus2, ListChecks, Play, Plus, Settings2, Table2 } from 'lucide-react';
import { timeShort } from '@wwf971/react-comp-misc/mui/time-text.js';
import { KIND } from '../resource.js';
import { BOARD_LINE, blockBoardBuild } from './block-board.js';

export const MIG_PLAN_SCENE_ROOT = '/plan';
export const MAPS = '/plan/maps';
export const RUN = '/plan/run';

const wordPlain = (text, param) => (param ? String(text).replace(/\{(\w+)\}/g, (found, key) => param[key] ?? found) : text);
const headOf = (title, text, icon, tone, link = '') => ({ data: { title, text, icon, tone }, link });
const STATE_TONE = { 'as-read': undefined, differs: 'amber', 'not-read': 'violet', unknown: undefined, unused: undefined };
const MAP_STATE_TONE = { ready: undefined, skipped: 'slate', undecided: 'amber', 'left-out': 'red' };

// the words saying how many columns a map migrates, and what is still to decide
function mapText(map, word) {
  const count = map.count ?? {};
  const part = [word('{count} columns', { count: (count.copy ?? 0) + (count.choice ?? 0) + (count.const ?? 0) })];
  if (count.undecided) part.push(word('{count} undecided', { count: count.undecided }));
  if (map.state === 'skipped') return word('not migrated');
  if (map.state === 'undecided') return word('no target table yet');
  if (map.state === 'left-out') return word('left out: {why}', { why: map.leftOutWhy ?? '' });
  return part.join(' · ');
}

// A plan narrowed by a table scope of each side (doc/dmt_core_scope.md#narrowing-a-view): the tables of a side
// in its scope, the table maps whose source table is kept and, with a scope of the target, whose target
// table is too. Answers { plan, count: { source, target: { shown, total } } }
export function migPlanBoardScoped(plan, setBySide = {}) {
  const tableList = plan?.tableList ?? [];
  const totalOf = (side) => tableList.filter((one) => one.param === side).length;
  const count = { source: { shown: totalOf('source'), total: totalOf('source') }, target: { shown: totalOf('target'), total: totalOf('target') } };
  if (!plan || (!setBySide.source && !setBySide.target)) return { plan, count };
  const isIn = (side, logical) => !setBySide[side] || (Boolean(logical) && setBySide[side].has(logical));
  const tableKept = tableList.filter((one) => !['source', 'target'].includes(one.param) || isIn(one.param, one.logical));
  for (const side of ['source', 'target']) count[side].shown = tableKept.filter((one) => one.param === side).length;
  const mapKept = (plan.tableMapList ?? []).filter((map) => isIn('source', map.tableBySide?.source?.logical)
    && (!setBySide.target || isIn('target', map.tableBySide?.target?.logical)));
  return { plan: { ...plan, tableList: tableKept, tableMapList: mapKept }, count };
}

function blockListBuild(plan, { word, execList = [] }) {
  const tableList = plan.tableList ?? [];
  const sideOf = (side) => (plan.paramList ?? []).find((one) => one.id === side) ?? {};
  const tableBlock = (side) => {
    const param = sideOf(side);
    const name = param.name || word('bound to no database');
    return { id: side, tone: side === 'source' ? 'teal' : 'blue', rowMax: 12, moreLink: `do:tables:${side}`,
      head: headOf(word(side === 'source' ? 'Source: {name}' : 'Target: {name}', { name }),
        param.reading?.time ? word('{count} tables of the plan · read {time}', { count: tableList.filter((one) => one.param === side).length, time: timeShort(param.reading.time) })
          : word('{count} tables of the plan', { count: tableList.filter((one) => one.param === side).length }), 'database', side === 'source' ? 'teal' : 'blue', `do:param:${side}`),
      rowList: tableList.filter((one) => one.param === side).map((one) => ({ id: `table:${one.id}`, link: `do:table:${one.id}`,
        data: { title: one.name || one.logical, icon: 'table', tone: side === 'source' ? 'teal' : 'blue', statusTone: STATE_TONE[one.state?.state],
          text: [one.logical, one.versionList?.length > 1 ? `v${one.version}` : '', one.state?.state === 'not-read' ? word('not in its database yet') : one.state?.state === 'differs' ? word('differs from its database') : ''].filter(Boolean).join(' · ') } })),
      ghostList: [{ id: `ghost:table-${side}`, title: word('Add a table…'), link: `do:table-add:${side}` }] };
  };
  const mapList = plan.tableMapList ?? [];
  const compiled = plan.compiled ?? {};
  const actionCountOf = (group) => (group.actionIdList ?? []).length;
  return {
    source: tableBlock('source'),
    target: tableBlock('target'),
    map: { id: 'map', tone: 'violet', rowMax: 16, moreLink: 'do:maps',
      head: headOf(word('Table maps'), word('{count} tables of the source, how each is written into the target', { count: mapList.length }), 'arrow-right-left', 'violet', MAPS),
      rowList: mapList.map((one) => ({ id: `map:${one.id}`, link: `do:map:${one.id}`,
        data: { title: one.name || `${one.tableBySide?.source?.name || one.tableBySide?.source?.logical || one.id} → ${one.tableBySide?.target?.name || one.tableBySide?.target?.logical || '?'}`,
          icon: 'arrow-right-left', tone: 'violet', statusTone: MAP_STATE_TONE[one.state] ?? ((one.problemList ?? []).some((problem) => problem.level === 'error') ? 'red' : undefined), text: mapText(one, word) } })),
      ghostList: [{ id: 'ghost:map', title: word('Add table maps…'), link: 'do:map-add' }] },
    choice: { id: 'choice', tone: 'violet', moreLink: 'do:choices',
      head: headOf(word('Option set mappings'), word('{count} of the plan', { count: (plan.choiceMapList ?? []).length }), 'list-checks', 'violet', `${MAPS}/choice`),
      rowList: (plan.choiceMapList ?? []).map((one) => ({ id: `choice:${one.key}`, link: `do:choice:${one.key}`,
        data: { title: one.name || one.key, icon: 'list-checks', tone: 'violet', text: `${one.source?.choice ?? '?'} → ${one.target?.choice ?? '?'}` } })),
      ghostList: [{ id: 'ghost:choice', title: word('New option set mapping…'), link: 'do:choice-new' }] },
    run: { id: 'run', tone: 'slate', rowMax: 14, moreLink: RUN,
      head: headOf(word('How it runs'), compiled.actionList?.length ? word('{count} actions in {groups} groups, computed from the plan', { count: compiled.actionList.length, groups: (compiled.groupList ?? []).length })
        : word('Nothing to run yet: no table map is ready'), 'play', 'slate', RUN),
      rowList: (compiled.groupList ?? []).map((group) => ({ id: `group:${group.id}`, link: `${RUN}/${group.id}`,
        data: { title: group.label, icon: 'layers', tone: 'slate', text: word('{count} actions', { count: actionCountOf(group) }) } })) },
    manual: { id: 'manual', tone: 'amber', moreLink: 'do:manual',
      head: headOf(word('Steps by hand'), word('{count} steps a person does and says done', { count: (plan.manualList ?? []).length }), 'list-todo', 'amber', 'do:manual'),
      rowList: (plan.manualList ?? []).map((one) => ({ id: `manual:${one.id}`, link: 'do:manual',
        data: { title: one.label, icon: 'list-todo', tone: 'amber', text: word(one.place === 'after' ? 'after the migration' : 'before the migration') } })),
      ghostList: [{ id: 'ghost:manual', title: word('Add a step…'), link: 'do:manual' }, { id: 'ghost:option', title: word('Options…'), link: 'do:option' }] },
    depend: { id: 'depend', tone: 'red', rowMax: 8, moreLink: 'do:depend',
      head: headOf(word('Not found as expected'), (plan.dependList ?? []).length ? word('{count} things it names', { count: plan.dependList.length }) : word('Everything it names is found as expected'), 'warning', 'red', 'do:depend'),
      rowList: (plan.dependList ?? []).map((one) => ({ id: `depend:${one.id}`, link: 'do:depend',
        data: { title: [one.param, one.table, one.column].filter(Boolean).join('.') || one.kind, icon: 'warning', tone: one.effect === 'none' ? 'slate' : 'red', text: word(one.message ?? one.kind) } })) },
    exec: { id: 'exec', tone: 'green', rowMax: 8,
      head: headOf(word(KIND['mig-exec'].many), word('{count} made of it', { count: execList.length }), KIND['mig-exec'].icon, KIND['mig-exec'].tone),
      rowList: execList.map((one) => ({ id: `exec:${one.id}`, link: `go:/mig-exec/${one.id}`,
        data: { title: one.name, icon: KIND['mig-exec'].icon, tone: 'green', text: [word('version {number}', { number: one.from?.versionNumber ?? '?' }), word(one.state ?? '')].filter(Boolean).join(' · ') } })),
      ghostList: [{ id: 'ghost:exec', title: word('Execute…'), link: 'do:exec-new' }] },
  };
}

// what reads what: a source table to the maps reading it, a map to the target table it writes into
export function migPlanLineList(plan) {
  const lineList = [];
  for (const one of plan.tableMapList ?? []) {
    const source = one.tableBySide?.source?.id;
    const target = one.tableBySide?.target?.id;
    if (source && !one.tableBySide.source.isMissing) lineList.push({ id: `read:${source}>${one.id}`, source: `table:${source}`, target: `map:${one.id}`, style: BOARD_LINE });
    if (target && !one.tableBySide.target.isMissing) lineList.push({ id: `write:${one.id}>${target}`, source: `map:${one.id}`, target: `table:${target}`, style: BOARD_LINE });
  }
  return lineList;
}

export function migPlanBoardBuild(plan, { word = wordPlain, isLineShown = true, execList = [] } = {}) {
  const block = blockListBuild(plan, { word, execList });
  // its columns mean something: what is read, how it is written, what is written into; then the rest
  const column = { source: 0, choice: 0, map: 1, manual: 1, target: 2, run: 2, depend: 3, exec: 3 };
  const blockList = ['source', 'choice', 'map', 'manual', 'target', 'run', 'depend', 'exec'].map((id) => ({ ...block[id], column: column[id] }));
  return blockBoardBuild({ blockList, lineList: isLineShown ? migPlanLineList(plan) : [], isLineShown });
}

// ---------- the commands: what can be done in a scene, or with a thing of it (a right-click)

function commandListGet(plan, { word, act }, path, target) {
  const doing = (what) => () => act.do(what);
  const readOnly = plan.isFrozen || plan.version?.isView;
  if (readOnly) return [];
  if (target?.id?.startsWith('table:')) return [{ id: 'table-open', label: word('Open the table'), icon: Table2, start: doing(target.id) }];
  if (target?.id?.startsWith('map:')) return [{ id: 'map-open', label: word('Open the table map'), icon: Settings2, start: doing(target.id) }];
  if (path !== MIG_PLAN_SCENE_ROOT) return [];
  return [
    { id: 'map-add', label: word('Add table maps…'), description: word('Tables of the source, each written into a table of the target'), icon: Plus, start: doing('map-add') },
    { id: 'table-add', label: word('Add a table…'), description: word('A table of the plan\'s own: copied from a database, from another of its tables, or written new'), icon: FilePlus2, start: doing('table-add:target') },
    { id: 'choice-new', label: word('New option set mapping…'), icon: ListChecks, start: doing('choice-new') },
    { id: 'param', label: word('Bind the databases…'), icon: Database, start: doing('param:source') },
    { id: 'option', label: word('Options…'), icon: Settings2, start: doing('option') },
    { id: 'exec-new', label: word('Execute…'), description: word('The plan frozen into an execution of its own, then run'), icon: Play, start: doing('exec-new') },
  ];
}

// ---------- the provider

export function migPlanProviderBuild(plan, { word = wordPlain, act, signature, execList = [], mountList = [] } = {}) {
  const name = plan.name ?? '';
  const sceneOf = (path) => {
    if (path !== MIG_PLAN_SCENE_ROOT) return null;
    return { path, label: name, isTitleHidden: true, viewDefault: 'flow', viewList: [
      { id: 'flow', label: word('What reads what'), description: word('A line from a source table to the maps reading it, and from a map to the table it writes into'), diagram: migPlanBoardBuild(plan, { word, isLineShown: true, execList }) },
      { id: 'blocks', label: word('Blocks'), description: word('Everything of the plan, the blocks alone'), diagram: migPlanBoardBuild(plan, { word, isLineShown: false, execList }) },
    ] };
  };
  const own = {
    signature,
    root: MIG_PLAN_SCENE_ROOT,
    title: name,
    labelGet: (path) => sceneOf(path)?.label ?? path,
    childListGet: (path) => (path === MIG_PLAN_SCENE_ROOT ? [{ path: MAPS, label: word('Table maps') }, { path: RUN, label: word('How it runs') }] : []),
    sceneGet: (path) => sceneOf(path),
    // a link the provider answers: a page of the app (go:), something to do (do:)
    linkOpen: (link) => {
      const text = String(link);
      if (!act) return false;
      if (text.startsWith('go:')) { act.go(text.slice(3)); return true; }
      if (text.startsWith('do:')) { act.do(text.slice(3)); return true; }
      return false;
    },
    commandListGet: (path, target) => (act ? { list: commandListGet(plan, { word, act }, path, target), placeholder: word('What to do') } : []),
  };
  return switchProviderCompose({ own, mountList, signature });
}
