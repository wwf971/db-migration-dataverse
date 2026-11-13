// The tools of the app (doc/dmt_impl_ui.md#the-tools): each a user interface of its own over the
// same backend, workspace and configuration, with a root in the path system. The resources of a tool
// are the graph below its root, so the header line and the side panel draw every tool the same way;
// which tools an executable holds is its build target's to say (target.js).
//
//   root    the path of its landing page; every path of the tool starts with it
//   label   on the switch of the header line
//   icon    a word of the icon nodes (CARD_ICON_BY_NAME)
export const TOOL = {
  migration: { id: 'migration', root: '/', label: 'Migration', what: 'The databases, the migration schema, plans and executions', icon: 'database' },
  'sql2fetchxml': { id: 'sql2fetchxml', root: '/sql2fetchxml', label: 'SQL to FetchXML', what: 'A SELECT statement written as a FetchXML query; the queries kept', icon: 'arrow-right-left' },
};

// the tool a path is of: the one whose root it stands under; the migration tool has the rest
export function toolOfPath(path) {
  const found = Object.values(TOOL).find((tool) => tool.root !== '/' && (path === tool.root || path.startsWith(`${tool.root}/`)));
  return (found ?? TOOL.migration).id;
}
