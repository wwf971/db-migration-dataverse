// API systems (doc/dmt_impl_ui.md#api-systems): the ways the tool speaks to a database. They are
// built in: nobody makes, renames or removes one. A database names one when it is made and keeps
// it; the page of one says what it is, whether a driver speaks it, and which databases do.
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardActionArea from '@mui/material/CardActionArea';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import { ActionButton, Empty, Page, PartCard, ResourceIcon, ResourceLinkList, Section, StatusChip } from '../components/index.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';

const databaseListOf = (id) => store.databaseList.filter((one) => one.api === id);
const connectionListOf = (id) => store.connectionList.filter((one) => one.method === id);

export const ApiList = observer(function ApiList() {
  return (
    <Page kind="api" title={t('API systems')} lead={t('How the tool speaks to a database. They are built in; a database names one when it is made, and keeps it. One without a driver yet is listed all the same, so what a database could be reached by is seen here.')}>
      <Section>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 1.5 }}>
          {store.apiList.map((api) => (
            <Card key={api.id} sx={{ opacity: api.isAvailable ? 1 : 0.72 }}>
              <CardActionArea onClick={() => store.go(`/api/${api.id}`)} sx={{ p: 2, height: '100%', display: 'flex', alignItems: 'flex-start', justifyContent: 'flex-start', gap: 1.5 }}>
                <ResourceIcon kind="api" size={34} />
                <Box sx={{ minWidth: 0 }}>
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 0.25 }}>
                    <Typography variant="subtitle2" noWrap sx={{ fontSize: 14.5 }}>{t(api.name)}</Typography>
                    <StatusChip label={api.isAvailable ? 'available' : 'not available yet'} color={api.isAvailable ? 'success' : 'default'} />
                  </Stack>
                  <Typography variant="caption" color="text.secondary" component="div">{t(api.description)}</Typography>
                  <Typography variant="caption" color="text.disabled" component="div" sx={{ mt: 0.75 }}>{t('{count} databases', { count: databaseListOf(api.id).length })}</Typography>
                </Box>
              </CardActionArea>
            </Card>
          ))}
        </Box>
      </Section>
    </Page>
  );
});

export const ApiDetail = observer(function ApiDetail({ id }) {
  const api = store.apiList.find((one) => one.id === id);
  if (!api) return <Page kind="api" title={id} lead={t('No such API system.')} />;
  const databaseList = databaseListOf(id);
  const connectionList = connectionListOf(id);
  return (
    <Page kind="api" title={t(api.name)} lead={t(api.description)}
      badge={<><StatusChip label="built in" /><StatusChip label={api.isAvailable ? 'available' : 'not available yet'} color={api.isAvailable ? 'success' : 'default'} /></>}
      action={api.isAvailable && <ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('database-create', { api: id })}>{t('New database speaking it')}</ActionButton>}>
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 1.5, mt: 3.5, alignItems: 'start' }}>
        <PartCard title="What the tool does through it">
          {api.capabilityList?.length
            ? <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.75 }}>{api.capabilityList.map((one) => <Chip key={one} label={t(one)} />)}</Stack>
            : <Typography variant="body2" color="text.secondary">{t('Nothing yet: no driver speaks it ({reason}). It is listed so a database can name it once one does.', { reason: t(api.reason || 'no driver yet') })}</Typography>}
        </PartCard>
        <PartCard title="Databases speaking it">
          {databaseList.length ? <ResourceLinkList pathList={databaseList.map((one) => `/database/${one.id}`)} /> : <Typography variant="body2" color="text.secondary">{t('No database yet.')}</Typography>}
        </PartCard>
        <PartCard title="Connections of this method">
          {connectionList.length ? <ResourceLinkList pathList={connectionList.map((one) => `/connection/${one.id}`)} /> : <Typography variant="body2" color="text.secondary">{t('No connection yet.')}</Typography>}
        </PartCard>
      </Box>
      {!api.isAvailable && <Section><Empty>{t('A database cannot be made with this API system until the tool has a driver for it.')}</Empty></Section>}
    </Page>
  );
});
