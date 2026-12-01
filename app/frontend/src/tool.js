// The tools of the app (doc/dmt_impl_ui.md#the-tools): each a user interface of its own over the
// same backend, workspace and configuration, with a root in the path system. The resources of a tool
// are a graph of its own under its root, so the header line and the side panel draw every tool the
// same way; which tools an executable holds is its build target's to say (target.js).
//
//   root          the path of its landing page; every path of its own starts with it
//   label         on the switch of the header line
//   icon          a word of the icon nodes (CARD_ICON_BY_NAME)
//   isBaseShown   it works on databases: its graph holds the base resources too (the API systems, the
//                 connections and pools, the databases with their canvases), under its own root
export const TOOL = {
  migration: { id: 'migration', root: '/', label: 'Migration', what: 'The databases, the migration plans, their executions and reports', icon: 'database', isBaseShown: true },
  check: { id: 'check', root: '/check', label: 'Migration check', what: 'Whether the rows of a source table are in a target table, and the same: migration check plans, their executions and their reports', icon: 'shield', isBaseShown: true },
  'sql2fetchxml': { id: 'sql2fetchxml', root: '/sql2fetchxml', label: 'SQL to FetchXML', what: 'A SELECT statement written as a FetchXML query; the queries kept', icon: 'arrow-right-left' },
};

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
