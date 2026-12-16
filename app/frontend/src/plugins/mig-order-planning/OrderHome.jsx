// The landing page of the plugin Migration order planning ({root of the tool}/plugin/mig-order-planning): the
// orders it holds (planned from the scan results of any database of the workspace, or of one loaded from a file or
// copied here), the table scan results it plans from (those it holds and those the databases hold, kind/KindParts.jsx
// TakenInTable), and what every resource shows the same way: what was done (its runs, each with what it took and
// gave) and what it wrote for people.
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import RouteOutlined from '@mui/icons-material/RouteOutlined';
import { ActionButton, DataTable, Page, Section } from '@wwf971/react-comp-misc/mui';
import { ExecutionTable, ExportRecordTable, TakeInButtons, TakenInTable, useFoundElsewhere, useKindHome } from '../../kind/KindParts.jsx';
import { store } from '../../store.js';
import { t } from '../../i18n.js';
import { ORDER_KIND, TYPE_ORDER, TYPE_SCAN, orderPathOf, orderRowOf, pluginRef } from './order-act.js';
import { orderColumnList } from './OrderSection.jsx';

// an order loaded is opened
const taken = (item) => { if (item.type === TYPE_ORDER) store.go(orderPathOf(item.id)); };
const SCAN_MORE = [{ id: 'plan', label: 'Plan the order…', icon: <RouteOutlined fontSize="small" />, start: (row) => store.dialogOpen('order-plan', { scanList: [row.ref] }) }];
const SCAN_TYPE_LIST = [TYPE_SCAN];

export const OrderHome = observer(function OrderHome({ ctx }) {
  const home = useKindHome(pluginRef);
  const itemList = home?.itemList ?? [];
  const orderList = itemList.filter((one) => one.type === TYPE_ORDER).map(orderRowOf);
  const found = useFoundElsewhere(pluginRef, SCAN_TYPE_LIST);
  return (
    <Page kind={ORDER_KIND.plugin} path={ctx.path} title={t('Migration order planning')} isWide
      lead={t('In which order tables can be migrated: a table after every table its columns look up. An order is planned from table scan results, those a database of the workspace holds or one loaded from a file or copied here, of every table or of those of a table scope, and kept here. Nothing is read from a database.')}
      action={<>
        <TakeInButtons resource={pluginRef} onTaken={taken} />
        <ActionButton icon={<RouteOutlined />} variant="contained" busyKey="order-plan" onClick={() => store.dialogOpen('order-plan', {})}>Plan the order…</ActionButton>
      </>}>
      {home?.error && <Alert severity="error" sx={{ mt: 2 }}>{home.error}</Alert>}
      <Section title={t('Migration orders')} lead={t('Each says what it was planned from. One is written as an Excel workbook, or saved as a file to be loaded in another workspace, from its page.')}>
        <Box sx={{ maxHeight: 420, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <DataTable tableId="table-order" rowList={orderList} rowKey={(row) => row.id} onRowClick={(row) => store.go(orderPathOf(row.id))}
            empty={home ? 'No migration order planned yet.' : 'Reading…'} columnList={orderColumnList({ isHolderShown: true })} />
        </Box>
      </Section>
      <Section title={t('Table scan results')} lead={t('What an order is planned from: those the databases of the workspace hold, used where they are, and those loaded here from a file or copied here, which stay when the original is removed. An order is planned from one from its menu.')}>
        <Box sx={{ maxHeight: 320, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <TakenInTable resource={pluginRef} heldList={home ? itemList.filter((one) => one.type === TYPE_SCAN) : null} foundList={found ? found[TYPE_SCAN] : null} moreList={SCAN_MORE}
            empty="No table scan result in the workspace yet." />
        </Box>
      </Section>
      <Section title={t('What was done')} lead={t('Each run of Plan the order, with the scan results and the scope it took and the order it gave. What it took is named, never copied: one removed since is said gone.')}>
        <Box sx={{ maxHeight: 320, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <ExecutionTable resource={pluginRef} executionList={home?.executionList ?? []} empty={home ? 'Nothing was done yet.' : 'Reading…'} />
        </Box>
      </Section>
      <Section title={t('Exports written')} lead={t('The Excel workbooks written of orders: when, of which order, under which name. A workbook is for people and is never kept here: it is where you put it.')}>
        <Box sx={{ maxHeight: 240, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <ExportRecordTable resource={pluginRef} recordList={home?.recordList ?? []} empty={home ? 'Nothing was exported yet.' : 'Reading…'} />
        </Box>
      </Section>
    </Page>
  );
});
