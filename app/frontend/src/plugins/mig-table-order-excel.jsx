// A migration order of tables written as an Excel workbook (doc/dmt_impl_plugin_mig_table_order_excel.md):
// a request sent to the database (database.order.export) naming the order, its reply a file kept in the
// export folder of the workspace and downloaded at once. The workbook: a summary, the tables in order
// with a row per lookup, the cycles with their lookups deferred, the tables looked up from outside;
// every table and column by both its names. Nothing is read from the database.
import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import { ActionButton, FormDialog, timeShort } from '@wwf971/react-comp-misc/mui';
import { tableOrderPictureListBuild } from '../graph/mig-table-order-scenes.js';
import { language, t, tOf } from '../i18n.js';
import { store } from '../store.js';
import { ExcelLanguageField, ExportFileNameField, exportFileDownload, fileNameOf, fileNameProblem } from './export-file.jsx';

const TITLE = 'Export: migration order as Excel';
const PLUGIN = 'mig-table-order-excel';

const orderExcelDownload = (exportId) => exportFileDownload(`${PLUGIN}/download`, exportId);

const OrderExcelResult = observer(function OrderExcelResult({ data }) {
  return (
    <Stack spacing={1}>
      <Typography variant="body2">{t('{tables} tables · {levels} levels · {cycles} cycles · {rows} Excel rows', { tables: data.tableCount, levels: data.levelCount, cycles: data.cycleCount, rows: data.rowCount })}</Typography>
      <Typography variant="caption" color="text.secondary">{t('{name} · planned {time}', { name: data.name, time: timeShort(data.time) })}</Typography>
      <Stack direction="row">
        <ActionButton icon={<FileDownloadOutlined />} busyKey={`excel-download:${data.exportId}`}
          onClick={() => store.run(`excel-download:${data.exportId}`, () => orderExcelDownload(data.exportId))}>{t('Download Excel')}</ActionButton>
      </Stack>
    </Stack>
  );
});

const OrderExcelDialog = observer(function OrderExcelDialog({ database, order, name, onClose }) {
  const [locale, setLocale] = useState(language.code);
  // the name a file gets at first: the order's own
  const [fileName, setFileName] = useState(() => fileNameOf(name, 'migration-order'));
  const [error, setError] = useState('');
  const busyKey = `order-excel:${order}`;
  const submit = () => store.run(busyKey, async () => {
    setError('');
    // the views as the app draws them, in the language of the file: drawn on its sheet Visualization
    const kept = (await store.call('database/order/get', { id: database, order })).order;
    const pictureList = tableOrderPictureListBuild(kept.result, { word: tOf(locale) });
    const reply = await store.messageSend('database.order.export', `/database/${database}`, { order, language: locale, fileName: fileName.trim(), pictureList }, TITLE);
    if (!reply || reply.status !== 'ok') {
      setError(t('Export failed. See Activity for details.'));
      return;
    }
    const result = reply.content.find((block) => block.name === PLUGIN)?.data;
    if (!result) throw new Error(t('The export returned no file.'));
    await orderExcelDownload(result.exportId);
    onClose();
  });
  return (
    <FormDialog title={t(TITLE)} onClose={onClose} isCloseDisabled={Boolean(store.busy[busyKey])} busyKey={busyKey} actionLabel={t('Export Excel')} actionIcon={<FileDownloadOutlined />}
      onAction={submit} isDisabled={Boolean(fileNameProblem(fileName))}
      lead={t('The tables in the order they are migrated in, level by level, a row per lookup: the column, the table it looks up, where that table stands and whether the lookup is deferred; then the cycles and the tables looked up from outside. Tables and columns by both their names. A sheet Visualization draws the views of the order as shapes of Excel, and its lookups as a matrix.')}>
      {error && <Alert severity="error">{error}</Alert>}
      <ExcelLanguageField value={locale} onChange={setLocale} helperText={t('The words of the sheets; the names of tables and columns are as they were read.')} />
      <ExportFileNameField value={fileName} onChange={setFileName} />
    </FormDialog>
  );
});

export const migTableOrderExcel = {
  id: PLUGIN,
  actions: [{ id: 'database.order.export', resource: 'table-order', slot: 'order', label: 'Export as Excel', dialog: PLUGIN, icon: <FileDownloadOutlined /> }],
  dialogs: { [PLUGIN]: OrderExcelDialog },
  messageComponents: { [PLUGIN]: OrderExcelResult },
};
