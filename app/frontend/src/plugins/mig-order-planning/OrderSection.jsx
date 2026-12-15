// The migration orders planned from what a database holds, on its page: a section of the plugin Migration order
// planning standing among the database's own (plugins/index.jsx PluginSectionList). The orders are the plugin's,
// of the workspace: here are those planned from a scan result of this database.
import { useCallback, useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import RouteOutlined from '@mui/icons-material/RouteOutlined';
import { ActionButton, DataTable, NameCell, RowActions, Section, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { store } from '../../store.js';
import { t } from '../../i18n.js';
import { orderListGet, orderPathOf } from './order-act.js';

const TIME_SAMPLE = '0000-00-00 00:00:00 +00';

// the columns of a list of orders, the same on the page of a database and on the plugin's own
export const orderColumnList = ({ isHolderShown = false } = {}) => [
  { key: 'name', title: 'Migration order', render: (row) => <NameCell name={row.name} /> },
  { key: 'from', title: 'Planned from', render: (row) => (
    <TwoLine main={[row.source.name, isHolderShown ? [...new Set(row.scanList.map((scan) => scan.heldBy?.name).filter(Boolean))].join(', ') : ''].filter(Boolean).join(' · ')}
      sub={row.scope ? t('the scope {name}', { name: row.scope.text ?? row.scope.name }) : t('every table read')} />) },
  { key: 'table', title: 'Tables', isNum: true, widthSample: '0000', render: (row) => row.count?.table ?? '' },
  { key: 'level', title: 'Levels', isNum: true, render: (row) => row.count?.level ?? '' },
  { key: 'cycle', title: 'Cycles', isNoWrap: true, render: (row) => (row.count?.cycle ? <StatusChip status="warning" label={t('{count} cycles', { count: row.count.cycle })} /> : <Typography component="span" variant="inherit" color="text.secondary">{t('none')}</Typography>) },
  { key: 'time', title: 'Planned', isNoWrap: true, widthSample: TIME_SAMPLE, render: (row) => <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>{timeShort(row.time)}</Box> },
  { key: 'do', title: '', isNoWrap: true, render: (row) => (
    <RowActions slotList={[{ key: 'remove', node: (
      <Tooltip title={t('Remove…')} disableInteractive>
        <IconButton size="small" onClick={() => store.dialogOpen('order-remove', { id: row.id, name: row.name })}><DeleteOutline sx={{ fontSize: 18 }} /></IconButton>
      </Tooltip>) }]} />) },
];

export const OrderSection = observer(function OrderSection({ database }) {
  const [orderList, setOrderList] = useState([]);
  const load = useCallback(() => orderListGet(database).then(setOrderList).catch(() => setOrderList([])), [database]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  return (
    <Section title={t('Migration order')}
      lead={t('In which order the tables can be migrated: a table after every table its columns look up. Planned from the scan results of this database, of every table or of those of a table scope; the tables looking each other up are found as cycles, with the lookups to write in a second pass.')}
      action={<ActionButton icon={<RouteOutlined />} busyKey="order-plan" onClick={() => store.dialogOpen('order-plan', { database })}>Plan the order…</ActionButton>}>
      <Box sx={{ maxHeight: 320, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        <DataTable tableId="table-order" rowList={orderList} rowKey={(row) => row.id} onRowClick={(row) => store.go(orderPathOf(row.id))}
          empty="No migration order planned yet." columnList={orderColumnList()} />
      </Box>
    </Section>
  );
});
