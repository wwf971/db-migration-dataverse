// How much a run asks of a connection's database at once (doc/chk_impl_exec_tool.md#workers; why:
// doc/dmt_core_connection.md#requests-at-once): its two settings, each auto (left empty) or a number,
// written once, when saved. They hold for as long as the window is open; a connection file may say them
// too (option.workerPerConnection, option.rowsPerRequest).
import { useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { FormDialog } from '@wwf971/react-comp-misc/mui';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { t } from '../i18n.js';
import { connectionOptionSet, store } from '../store.js';
import { workerFromSaid } from './words.js';

const said = (value) => (value === 'auto' || value === undefined || value === null ? '' : Number(value));

export const ConnectionOptionDialog = observer(function ConnectionOptionDialog({ id }) {
  const connection = (store.setup?.connectionList ?? []).find((one) => one.id === id);
  const [worker, setWorker] = useState(() => said(connection?.throughput?.workerPerConnection));
  const [rows, setRows] = useState(() => said(connection?.throughput?.rowsPerRequest));
  if (!connection) return null;
  const pageSize = store.setup?.plan?.chosen?.option?.pageSize;
  // what auto is now: the database's hint, else 4; the plan's pageSize, else a batch
  const workerAuto = connection.dopHint ? t('auto: {count}, as the database recommends', { count: connection.dopHint }) : t('auto: 4 (the database recommends none, or was not asked yet: Test)');
  const rowsAuto = pageSize ? t('auto: {count}, as the plan says', { count: pageSize }) : t('auto: a batch, in one request');
  const save = async () => {
    const isDone = await connectionOptionSet(id, { workerPerConnection: worker === '' ? 'auto' : worker, rowsPerRequest: rows === '' ? 'auto' : rows });
    if (isDone) store.dialogClose();
  };
  return (
    <FormDialog title={t('How much a run asks of {name}', { name: connection.name })} actionLabel="Save" busyKey={`connection-option-${id}`} onAction={save} onClose={() => store.dialogClose()}
      lead={t('Several requests at once are faster while the database has room for them: it works on them side by side. Empty: auto.')}>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 2, pt: 0.5 }}>
        <Box>
          <NumberField label={t('Batches at once as this account')} value={worker} min={1} max={64} isEmptyAllowed placeholder={t('auto')} onChange={setWorker} />
          <Typography color="text.secondary" sx={{ mt: 0.5, fontSize: 12 }}>{worker === '' ? workerAuto : t('as said here')}</Typography>
          {connection.workers && <Typography color="text.secondary" sx={{ fontSize: 12 }}>{t('Now: {count} ({from})', { count: connection.workers.workerCount, from: t(workerFromSaid(connection.workers.from)) })}</Typography>}
        </Box>
        <Box>
          <NumberField label={t('Rows per request')} value={rows} min={1} max={5000} isEmptyAllowed placeholder={t('auto')} onChange={setRows} />
          <Typography color="text.secondary" sx={{ mt: 0.5, fontSize: 12 }}>{rows === '' ? rowsAuto : t('as said here')}</Typography>
        </Box>
      </Box>
      <Typography color="text.secondary" sx={{ mt: 1.5, fontSize: 12.5 }}>
        {t('The batches going at once are as many as the side whose connections carry fewer allows. Rows asked by their ids (a set of rows, a lookup) stay 50 a request: a url holds no more.')}
      </Typography>
    </FormDialog>
  );
});
