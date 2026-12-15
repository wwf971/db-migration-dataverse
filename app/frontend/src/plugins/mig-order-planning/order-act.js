// The acts of the plugin Migration order planning (plugins/mig-order-planning/README.md of the repository), over
// the one api every kind answers (kind/kind-act.js): its orders listed, one read, one planned, removed, written
// as an Excel workbook. Nothing is drawn here.
//
//   orderRowOf(item)              an order as a list draws it, of the record of its item (no data read): { id,
//                                 name, time, count, isOrdered, scanList, scope, source, origin, isOriginThere }
//   orderIsOf(row, database)      whether an order was planned from a scan result of a database
//   orderListGet(database?)       the orders the plugin holds, the latest first; of a database: those planned
//                                 from what it holds
//   orderPathOf(id)               the page of an order, in the tool shown
import { store } from '../../store.js';
import { actionRun, itemGet, itemList, itemRead, pluginRefOf } from '../../kind/kind-act.js';
import { pluginBaseOf } from '../plugin-act.js';

export const PLUGIN = 'mig-order-planning';
export const TYPE_ORDER = 'dmt.table-order/1';
export const TYPE_SCAN = 'dmt.table-scan/1';
export const ORDER_KIND = { plugin: `plugin.${PLUGIN}`, order: `plugin.${PLUGIN}.order` };
export const pluginRef = pluginRefOf(PLUGIN);

export const orderHomePath = () => `${pluginBaseOf(store.tool)}/${PLUGIN}`;
export const orderPathOf = (id) => `${orderHomePath()}/order/${id}`;

// what a scan result or a scope is of a database: the id of its canvas, of its scope (how a database names its items)
const heldIdOf = (said, database, prefix) => (said?.heldBy?.kind === 'database' && said.heldBy.id === database && String(said.item ?? '').startsWith(prefix) ? said.item.slice(prefix.length) : '');
export const scanCanvasOf = (scan, database) => heldIdOf(scan, database, 'canvas.');
export const scopeIdOf = (scope, database) => heldIdOf(scope, database, 'scope.');

export function orderRowOf(item) {
  const summary = item.summary ?? {};
  return { id: item.id, name: item.name, time: item.time, count: summary.count ?? null, isOrdered: summary.isOrdered, source: summary.source ?? { name: '', scanList: [] },
    scanList: summary.source?.scanList ?? [], scope: summary.scope ?? null, origin: item.origin, isOriginThere: item.isOriginThere };
}

export const orderIsOf = (row, database) => row.scanList.some((scan) => scan.heldBy?.kind === 'database' && scan.heldBy.id === database);

export async function orderListGet(database = '') {
  const rowList = (await itemList(pluginRef, TYPE_ORDER)).map(orderRowOf);
  return database ? rowList.filter((row) => orderIsOf(row, database)) : rowList;
}

// one order: the record of its item and its data
export async function orderGet(id) {
  const [item, order] = await Promise.all([itemGet(pluginRef, id), itemRead(pluginRef, id)]);
  return { item, order };
}

// an order planned: scanList, the references of the scan results; scope, { holder, scope, groupList? } of a table
// scope of a database (scope/ScopeRefField.jsx). Answers the id of the order made
export async function orderPlan({ scanList, scope, name }) {
  const input = { scan: scanList, ...(scope?.scope ? { scope: { resource: { kind: 'database', id: scope.holder }, item: `scope.${scope.scope}` } } : {}) };
  const param = { ...(name ? { name } : {}), ...(scope?.groupList?.length ? { groupList: scope.groupList } : {}) };
  const execution = await actionRun(pluginRef, 'plan', { input, param });
  return execution.outputList?.[0]?.ref?.item ?? '';
}
