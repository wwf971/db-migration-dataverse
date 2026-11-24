// What the page of a database does at once, in either of its modes (view/Database.jsx,
// view/DatabaseOverview.jsx): a scan run is a request sent to the database (database.scan), its reply
// kept under Activity; one database runs one scan at a time, so the busy key names both
// (scan:{database}:{action}).
import { store } from '../store.js';

export const scanBusyKeyOf = (database, action) => `scan:${database}:${action}`;

// the scan running on a database, as its id: '' for none
export const scanRunningOf = (database, actionList) => (actionList ?? []).find((action) => Boolean(store.busy[scanBusyKeyOf(database, action.id)]))?.id ?? '';

export const databaseScan = (database, action, { param, label, onStart, onEnd } = {}) => store.run(scanBusyKeyOf(database, action), async () => {
  onStart?.();
  try {
    await store.messageSend('database.scan', `/database/${database}`, param ? { action, param } : { action }, label ?? 'Scan the database');
  } finally {
    onEnd?.();
  }
  await store.refresh();
});
