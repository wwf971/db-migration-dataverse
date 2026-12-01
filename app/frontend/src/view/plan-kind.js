// The kinds of plan kept as one document in versions (doc/dmt_core_plan.md): a migration check plan and a
// migration plan. What their pages share (the line of the version read and what saves it, what a plan
// depends on and what is not found as expected, its own tables: CheckPlanVersion.jsx, CheckPlanDepend.jsx,
// CheckPlanTable.jsx) is written once and given the kind it shows; this says what differs between them.
//
//   api        the prefix of its apis (check/plan/save, mig-plan/save)
//   pathOf     its path in the path system, and of what it holds (its tables)
//   dialog     the prefix of its dialogs (check-plan-save, mig-plan-save)
//   who        how what reads its tables is named in what the backend answers: action (actionList of an
//              abnormality, of a table) or map (mapList); whoWord, whoWords: how a person reads it
//   userDialog the dialog of one of those, given its id; paramDialog the dialog of a parameter
export const PLAN_KIND = {
  'check-plan': {
    kind: 'check-plan', api: 'check/plan', pathOf: (id, ...part) => ['/check/plan', id, ...part].join('/'), dialog: 'check-plan', word: 'migration check plan',
    who: 'action', whoWord: 'action', whoWords: 'actions', userDialog: (id, userId) => ['check-plan-action', { id, action: userId }],
    paramDialog: (id, param) => ['check-plan-param', { id, param }], readKind: 'check-table', execNew: 'check',
  },
  'mig-plan': {
    kind: 'mig-plan', api: 'mig-plan', pathOf: (id, ...part) => ['/mig-plan', id, ...part].join('/'), dialog: 'mig-plan', word: 'migration plan',
    who: 'map', whoWord: 'table map', whoWords: 'table maps', userDialog: (id, userId) => ['mig-plan-map', { id, map: userId }],
    paramDialog: (id, param) => ['mig-plan-param', { id, param }], readKind: 'mig-plan', execNew: 'mig',
  },
};

export const planKindOf = (kind) => PLAN_KIND[kind] ?? PLAN_KIND['check-plan'];

// what reads the tables of a plan, as an entry of the backend lists it: the actions or the table maps
export const userListOf = (one, kind) => one?.[`${planKindOf(kind).who}List`] ?? one?.actionList ?? one?.mapList ?? [];
