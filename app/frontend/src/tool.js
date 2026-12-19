// The tools of the app (doc/dmt_impl_ui.md#the-tools): each a user interface of its own over the
// same backend, workspace and configuration, with a root in the path system. The resources of a tool
// are a graph of its own under its root, so the header line and the side panel draw every tool the
// same way; which tools an executable holds is its build target's to say (target.js).
//
//   root          the path of its landing page; every path of its own starts with it
//   label         its name, under the pointer in the strip at the left of the window (view/ModeRail.jsx)
//   icon          a word of the icon nodes (CARD_ICON_BY_NAME)
//   isBaseShown   it works on databases: its graph holds the base resources too (the API systems, the
//                 connections and pools, the databases with their canvases), under its own root
//   mode          the mode it is of (MODE; not said: main). The tools of one mode work in one workspace
export const TOOL = {
  migration: { id: 'migration', root: '/', label: 'Migration', what: 'The databases, the migration plans, their executions and reports', icon: 'database', isBaseShown: true },
  check: { id: 'check', root: '/check', label: 'Migration check', what: 'Whether the rows of a source table are in a target table, and the same: migration check plans, their executions and their reports', icon: 'shield', isBaseShown: true },
  'sql2fetchxml': { id: 'sql2fetchxml', root: '/sql2fetchxml', label: 'SQL to FetchXML', what: 'A SELECT statement written as a FetchXML query; the queries kept', icon: 'arrow-right-left' },
  // Migration check input (doc/chk_impl_input.md): what a migration check runs is written here by the people who
  // know the tables, and sent as a pack. A mode of its own: a workspace of its own, apart from the other tools'
  'check-input': { id: 'check-input', root: '/check-input', label: 'Migration check input', what: 'The plans, actions, scopes and option set mappings of a migration check, written here and sent as a pack to whoever runs the check', icon: 'file', isBaseShown: true, mode: 'input' },
};

// The modes of the app (doc/dmt_impl_ui.md#modes): **a mode is a workspace of its own, with the tools working in
// it.** main: the tools that run something, in the workspace of the data folder. input: Migration check input, in
// the input workspace, a folder apart; the two exchange files and nothing else. An executable holding tools of both
// has them all in the strip at the left of the window, and opens in the one the configuration names (app.modeDefault)
//   workspaceApi   the api answering the workspace of the mode (made the first time it is asked for)
export const MODE = {
  main: { id: 'main', label: 'Main', what: 'The tools that run something: the migration, the migration check, SQL to FetchXML. They work in the workspace of the data folder.', workspaceApi: 'home/workspace' },
  input: { id: 'input', label: 'Input', what: 'Migration check input: what a check runs is written here and sent as a pack. Its data is a folder of its own, apart from the main tools.', workspaceApi: 'check-input/workspace' },
};
export const MODE_ID_LIST = Object.keys(MODE);
export const modeOfTool = (id) => TOOL[id]?.mode ?? 'main';
// the modes an executable holding these tools has, in the order of MODE
export const modeListOf = (toolList) => MODE_ID_LIST.filter((mode) => toolList.some((id) => modeOfTool(id) === mode));
// the tools of a mode, among those an executable holds
export const toolListOfMode = (toolList, mode) => toolList.filter((id) => modeOfTool(id) === mode);

// The base resources: what every tool working on databases stands on. Their paths are the same in
// each of those tools (/database/{id}), so a path of them says nothing of the tool it is shown in
export const BASE_KIND_LIST = ['api', 'connection', 'pool', 'database'];
export const pathIsBase = (path) => BASE_KIND_LIST.includes(String(path || '').split('/')[1]);

// the tool a path is of: the one whose root it stands under; the migration tool has the rest
export function toolOfPath(path) {
  const found = Object.values(TOOL).find((tool) => tool.root !== '/' && (path === tool.root || path.startsWith(`${tool.root}/`)));
  return (found ?? TOOL.migration).id;
}

// The tool a path is shown in, among those an executable holds: the one it is of; a base resource
// stays in the tool the reader is in (toolNow) when that tool shows them, else goes to the first that does
export function toolShownOf(path, toolNow, toolList) {
  if (!pathIsBase(path)) return toolOfPath(path);
  if (TOOL[toolNow]?.isBaseShown && toolList.includes(toolNow)) return toolNow;
  return toolList.find((id) => TOOL[id].isBaseShown) ?? toolOfPath(path);
}

// whether an executable holding these tools can show a path at all
export const pathIsShown = (path, toolList) => toolList.includes(pathIsBase(path) ? toolShownOf(path, '', toolList) : toolOfPath(path));
