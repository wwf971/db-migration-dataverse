// The plugin Migration order planning in the app (plugins/mig-order-planning/README.md of the repository): what
// plugins/plugin-host.jsx takes of it. Its pages: OrderHome.jsx (what it holds, what was done), OrderPage.jsx
// (one order); its forms: OrderDialogs.jsx; its section on the page of a database: OrderSection.jsx; its acts:
// order-act.js; its Japanese: i18n-ja.js. The drawing of an order: graph/mig-table-order-scenes.js.
import { observer } from 'mobx-react-lite';
import { OrderHome } from './OrderHome.jsx';
import { OrderPage } from './OrderPage.jsx';
import { orderDialogs } from './OrderDialogs.jsx';
import { OrderSection } from './OrderSection.jsx';
import { ORDER_KIND, PLUGIN } from './order-act.js';

const OrderView = observer(function OrderView({ ctx, partList }) {
  const [what, id] = partList;
  if (what === 'order' && id) return <OrderPage key={id} id={id} />;
  return <OrderHome ctx={ctx} />;
});

export const migOrderPlanningPlugin = {
  id: PLUGIN,
  label: 'Migration order planning',
  what: 'The order the tables of a database can be migrated in, told from their lookups: levels, cycles, the lookups deferred. Planned from table scan results, kept here, written as an Excel workbook.',
  kindBy: {
    [ORDER_KIND.plugin]: { icon: 'waypoints', tone: 'violet', one: 'Migration order planning', what: 'The order tables can be migrated in, told from their lookups.' },
    [ORDER_KIND.order]: { icon: 'waypoints', tone: 'violet', one: 'Migration order', many: 'Migration orders', what: 'Tables in the order they can be migrated in, told from their lookups.' },
  },
  View: OrderView,
  dialogs: orderDialogs,
  // an order is named by a person
  isRenamable: (partList) => partList.length === 2 && partList[0] === 'order',
  // what it adds to the page of another resource: a section among the database's own
  sectionList: [{ resource: 'database', place: 'order', Section: OrderSection }],
};
