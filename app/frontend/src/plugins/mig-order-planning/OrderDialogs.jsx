// The forms of the plugin Migration order planning: an order planned (what it is planned from, chosen among the
// table scan results found in the workspace or loaded from a file; a table scope to narrow by), removed, written
// as an Excel workbook (a special export: for people, never loaded again).
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Typography from '@mui/material/Typography';
import { ExportIcon, FormDialog } from '@wwf971/react-comp-misc/mui';
import { NameField, nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { isApp } from '../../api.js';
import { tableOrderPictureListBuild } from '../../graph/mig-table-order-scenes.js';
import { language, t, tOf } from '../../i18n.js';
import { ItemPickField } from '../../kind/ItemPickField.jsx';
import { exportRun, itemRead } from '../../kind/kind-act.js';
import { ScopeRefField } from '../../scope/ScopeRefField.jsx';
import { store } from '../../store.js';
import { act } from '../../view/dialog-act.js';
import { ExcelLanguageField, ExportFileNameField, fileNameOf, fileNameProblem } from '../export-file.jsx';
import { TYPE_ORDER, TYPE_SCAN, orderHomePath, orderListGet, orderPathOf, orderPlan, pluginRef } from './order-act.js';

// database: the database whose page the form was opened from (its scan results are chosen at first); scanList,
// scope: what is chosen at first instead (a scan result of the overview of a database, at the version shown)
const OrderPlan = observer(function OrderPlan({ database = '', scanList, scope = null, onClose }) {
  const [form, setForm] = useState({ scanList: scanList ?? [], scope, name: '' });
  const [orderList, setOrderList] = useState([]);
  const [holderList, setHolderList] = useState([]);
  useEffect(() => { orderListGet().then(setOrderList).catch(() => setOrderList([])); }, []);
  // the table scopes offered: those of the databases holding the scan results chosen
  const holderIdList = useMemo(() => [...new Set(form.scanList.filter((ref) => ref.resource.kind === 'database').map((ref) => ref.resource.id))], [form.scanList]);
  useEffect(() => {
    let isCurrent = true;
    Promise.all(holderIdList.map((holder) => store.call('scope/list', { holder }).then((out) => ({ holder, label: out.holder?.name ?? '', scopeList: out.scopeList })).catch(() => null)))
      .then((list) => { if (isCurrent) setHolderList(list.filter(Boolean)); });
    return () => { isCurrent = false; };
  }, [holderIdList.join('|')]); // eslint-disable-line react-hooks/exhaustive-deps
  const placeholder = nameDefault('Migration order', orderList);
  const busyKey = 'order-plan';
  const run = () => act(busyKey, () => orderPlan({ scanList: form.scanList, scope: form.scope, name: form.name.trim() || placeholder }), { go: (id) => (id ? orderPathOf(id) : undefined) });
  return (
    <FormDialog title={t('Plan the migration order of the tables')} busyKey={busyKey} actionLabel={t('Plan the order')} onClose={onClose} width="md"
      isDisabled={form.scanList.length === 0} actionWhy={t('Choose at least one table scan result.')}
      lead={t('Nothing is read from a database: the order is told from the lookups of the tables as they were read. A table comes after every table it looks up; tables looking each other up are a cycle, written together with some lookups deferred.')}
      onAction={run}>
      <NameField value={form.name} onChange={(name) => setForm({ ...form, name })} placeholder={placeholder} autoFocus={false} />
      <ItemPickField type={TYPE_SCAN} label="Planned from: table scan results" value={form.scanList} loadInto={pluginRef} firstOf={database && !scanList ? { kind: 'database', id: database } : undefined}
        empty="No table scan result yet: run a scan of tables on the page of a database, or load one from a file."
        onChange={(next) => setForm((old) => ({ ...old, scanList: next,
          // a scope of a database no scan result chosen is of any more is let go
          scope: old.scope && next.some((ref) => ref.resource.kind === 'database' && ref.resource.id === old.scope.holder) ? old.scope : null }))} />
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: -0.5 }}>{t('Several scan results are joined: a table more than one read is taken as it was read last.')}</Typography>
      <ScopeRefField label={t('Tables')} type="table" value={form.scope} onChange={(next) => setForm({ ...form, scope: next })} holderList={holderList} emptyLabel={t('every table read')}
        helperText={t('A table scope of the database, the whole of it or groups of it: made on its page, under Scopes.')} />
      <Typography variant="body2" color="text.secondary">{t('A lookup to a table left out orders nothing: that table is taken to be there already.')}</Typography>
    </FormDialog>
  );
});

function OrderRemove({ id, name, onClose }) {
  return (
    <FormDialog title={t('Remove the migration order {name}?', { name: name ?? id })} actionLabel={t('Remove')} actionColor="error" busyKey="order-remove" onClose={onClose}
      lead={t('Only this result goes: it is planned again at any time from what was read.')}
      onAction={() => act('order-remove', () => store.call('item/remove', { resource: pluginRef, item: id }), { go: store.path.endsWith(`/order/${id}`) ? orderHomePath() : undefined })} />
  );
}

const TITLE = 'Export: migration order as Excel';

const OrderWorkbook = observer(function OrderWorkbook({ id, name, onClose }) {
  const [locale, setLocale] = useState(language.code);
  // the name a file gets at first: the order's own
  const [fileName, setFileName] = useState(() => fileNameOf(name, 'migration-order'));
  const [error, setError] = useState('');
  const busyKey = `order-workbook:${id}`;
  const submit = () => store.run(busyKey, async () => {
    setError('');
    try {
      // the views as the app draws them, in the language of the file: drawn on its sheet Visualization
      const order = await itemRead(pluginRef, id);
      const pictureList = tableOrderPictureListBuild(order.result, { word: tOf(locale) });
      const full = fileName.trim().toLowerCase().endsWith('.xlsx') ? fileName.trim() : `${fileName.trim()}.xlsx`;
      const out = await exportRun(pluginRef, 'workbook', { resource: pluginRef, item: id, type: TYPE_ORDER }, { param: { language: locale, pictureList }, fileName: full, extension: '.xlsx',
        filterName: t('Excel workbook'), title: t('Export as Excel') });
      if (!out) return;
      await store.refresh();
      store.noticeSet('success', 'The Excel workbook was written.');
      onClose();
    } catch (problem) {
      setError(problem.message);
    }
  });
  return (
    <FormDialog title={t(TITLE)} onClose={onClose} isCloseDisabled={Boolean(store.busy[busyKey])} busyKey={busyKey} actionLabel={t('Export Excel')} actionIcon={<ExportIcon />}
      onAction={submit} isDisabled={Boolean(fileNameProblem(fileName))} actionWhy={t(fileNameProblem(fileName))}
      lead={t('The tables in the order they are migrated in, level by level, a row per lookup: the column, the table it looks up, where that table stands and whether the lookup is deferred; then the cycles and the tables looked up from outside. Tables and columns by both their names. A sheet Visualization draws the views of the order as shapes of Excel, and its lookups as a matrix.')}>
      {error && <Alert severity="error">{error}</Alert>}
      <ExcelLanguageField value={locale} onChange={setLocale} helperText={t('The words of the sheets; the names of tables and columns are as they were read.')} />
      {/* in the app the dialog of the system asks where it is written, and under which name */}
      {!isApp() && <ExportFileNameField value={fileName} onChange={setFileName} />}
      <Typography variant="body2" color="text.secondary">{t('A workbook is for people: it is written where you say and never loaded again. To take the order to another workspace, save it as a file.')}</Typography>
    </FormDialog>
  );
});

export const orderDialogs = { 'order-plan': OrderPlan, 'order-remove': OrderRemove, 'order-workbook': OrderWorkbook };
