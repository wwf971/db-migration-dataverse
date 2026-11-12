// The migration schema: a frontend object of the project's doc page, drawn and edited by the doc page
// itself (react-doc, the components of cloud-dev-vis), and summed up here: what it holds, what does
// not fit, its tables written from what was read of a database.
import { useEffect, useMemo, useState } from 'react';
import { CardColumns } from '../components/CardColumns.jsx';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import MenuItem from '@mui/material/MenuItem';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import LinkOutlined from '@mui/icons-material/LinkOutlined';
import OpenInNewOutlined from '@mui/icons-material/OpenInNewOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import StopOutlined from '@mui/icons-material/StopOutlined';
import UploadOutlined from '@mui/icons-material/UploadOutlined';
import { migrationModelBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationData.js';
import { migrationProviderBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationScenes.js';
import { ActionButton, DataTable, Empty, KeyValue, Page, Section, StatusChip } from '../components/index.jsx';
import { DiagramScenes } from '../diagram/DiagramHost.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';

const DocFrame = observer(function DocFrame() {
  const server = store.docServer;
  const [doc, setDoc] = useState('');
  if (!server?.isRunning) {
    return (
      <Empty>
        <Stack spacing={1.25} sx={{ alignItems: 'center' }}>
          <span>{t('The doc page is served by react-doc on a port of its own.')}</span>
          <ActionButton icon={<PlayArrowOutlined />} busyKey="doc-start" onClick={() => store.run('doc-start', async () => { await store.call('doc/server/start'); await store.refresh(); }, 'react-doc serves the doc page.')}>{t('Serve the doc page')}</ActionButton>
        </Stack>
      </Empty>
    );
  }
  const url = `${server.url}/${doc}`;
  return (
    <Stack spacing={1.25}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
        <Typography variant="body2" color="text.secondary">{server.url}{server.isReady ? '' : ' (starting…)'}</Typography>
        <TextField select label={t('Document')} value={doc} onChange={(e) => setDoc(e.target.value)} sx={{ width: 220 }}>
          <MenuItem value="">{t('the home document')}</MenuItem>
          <MenuItem value="?doc=~migration/schema.md">{t('schema.md')}</MenuItem>
        </TextField>
        <ActionButton icon={<OpenInNewOutlined />} onClick={() => window.open(url, '_blank')}>{t('Open in a window')}</ActionButton>
        <ActionButton icon={<StopOutlined />} busyKey="doc-stop" onClick={() => store.run('doc-stop', async () => { await store.call('doc/server/stop'); await store.refresh(); })}>{t('Stop')}</ActionButton>
      </Stack>
      <Paper variant="outlined" sx={{ overflow: 'hidden', height: '78vh' }}>
        <Box component="iframe" title={t('doc page')} src={url} sx={{ width: '100%', height: '100%', border: 0, display: 'block', bgcolor: 'white' }} />
      </Paper>
    </Stack>
  );
});

// the scenes of the migration schema, drawn here from its items as the doc page draws them (the
// provider of cloud-dev-vis): the overview, each database, the mappings, the reports
const SchemaScenes = observer(function SchemaScenes({ category }) {
  const [itemList, setItemList] = useState(null);
  useEffect(() => { store.call('schema/item/list', { isData: true }).then((data) => setItemList(data.itemList)).catch(() => setItemList([])); }, [category, store.refreshCount]);
  const provider = useMemo(() => {
    if (!itemList?.length) return null;
    try {
      return migrationProviderBuild(migrationModelBuild(category, itemList), { signature: JSON.stringify(itemList) });
    } catch (error) {
      return { message: String(error?.message ?? error) };
    }
  }, [itemList, category]);
  if (!itemList) return <Empty>{t('Reading the items…')}</Empty>;
  if (!provider) return <Empty>{t('The category /{category} has no items yet: write tables into it from a database.', { category })}</Empty>;
  if (provider.message) return <Alert severity="error">{provider.message}</Alert>;
  return <Box sx={{ height: 640 }}><DiagramScenes provider={provider} /></Box>;
});

export const SchemaView = observer(function SchemaView() {
  const schema = store.schema || {};
  const [objectList, setObjectList] = useState([]);
  useEffect(() => { store.call('schema/object/list').then((data) => setObjectList(data.objectList)).catch(() => setObjectList([])); }, [schema.object?.id]);
  const model = schema.model;
  return (
    <Page isWide kind="schema" title={t('Migration schema')}
      badge={schema.isBound ? <StatusChip label={schema.object?.type} /> : <StatusChip color="warning" label={t('not bound')} />}
      lead={t('What should happen, as data: the tables of both databases, how tables, columns and option sets map, how a row is found in the target. It is a frontend object of the doc page of the project, drawn and edited there; a plan is derived from it.')}
      action={<>
        {schema.isBound && <ActionButton icon={<UploadOutlined />} onClick={() => store.dialogOpen('schema-import')}>{t('Tables from a database')}</ActionButton>}
        {schema.isBound && <ActionButton icon={<ContentCopyOutlined />} onClick={() => store.dialogOpen('schema-copy')}>{t('Items from another object')}</ActionButton>}
        <ActionButton icon={<AddOutlined />} variant={schema.isBound ? 'outlined' : 'contained'} onClick={() => store.dialogOpen('schema-create')}>{t('New schema')}</ActionButton>
      </>}>
      {!schema.isBound && schema.error && <Alert severity="error" sx={{ mt: 2 }}>{schema.error}</Alert>}
      {schema.isBound && model && (
        <Section>
          <SchemaScenes category={model.category} />
        </Section>
      )}
      {schema.isBound && model && (
        <Section title={t('What it holds')} lead={t('The category /{category} is what plans read. {count} items in all.', { category: model.category, count: schema.object.assetCount })}>
          <CardColumns minWidth={260}>
            <Card><CardContent>
              <KeyValue item={[['Object', `${schema.object.name} (${schema.object.ref})`], ['Type', schema.object.type], ['Source', `${model.system?.source?.name} (${model.system?.source?.id})`],
                ['Target', `${model.system?.target?.name} (${model.system?.target?.id})`]]} />
            </CardContent></Card>
            <Card><CardContent>
              <KeyValue item={[['Tables', Object.entries(model.tableCount).map(([db, n]) => `${db} ${n}`).join(', ')], ['Option sets', model.choiceCount],
                ['Table mappings', model.mappingTableCount], ['Column mappings', model.mappingColumnCount], ['Option set mappings', model.mappingChoiceCount]]} />
            </CardContent></Card>
            <Card><CardContent>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{t('Categories')}</Typography>
              <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
                {Object.entries(schema.categoryCount || {}).map(([category, count]) => (
                  <Chip key={category} label={`/${category} ${count}`} color={category === model.category ? 'primary' : 'default'} variant={category === model.category ? 'filled' : 'outlined'}
                    onClick={() => store.run('category', async () => { await store.call('schema/bind', { object: schema.object.ref, category }); await store.refresh(); })} />
                ))}
              </Stack>
              {model.problemList.length > 0 && <Typography variant="body2" color="error" sx={{ mt: 1 }}>{model.problemList.length} problems: {model.problemList.slice(0, 3).join(' ')}</Typography>}
              {model.unverifiedCount > 0 && <Box sx={{ mt: 1 }}><StatusChip color="warning" label={`${model.unverifiedCount} unverified`} /></Box>}
            </CardContent></Card>
          </CardColumns>
        </Section>
      )}
      <Section title={t('Which object')} lead={t('The frontend objects of the doc page; one is the migration schema of the project.')}>
        <DataTable rowList={objectList} rowKey={(row) => row.id} empty={t('The doc page has no frontend object yet.')}
          columnList={[{ key: 'name', title: 'Name' }, { key: 'type', title: 'Type' }, { key: 'id', title: 'Id' },
            { key: 'bind', title: '', render: (row) => schema.object?.id === row.id ? <StatusChip color="success" label={t('bound')} /> : (
              <ActionButton isCompact icon={<LinkOutlined />} onClick={() => store.run('bind', async () => { await store.call('schema/bind', { object: row.id, category: 'real' }); await store.refresh(); }, 'Bound.')}>{t('Bind')}</ActionButton>) }]} />
      </Section>
      <Section title={t('The doc page')} lead={t('Where the migration schema is edited: the doc page of the project, served by react-doc, with the editors of its items (cloud-dev-vis).')}>
        <DocFrame />
      </Section>
    </Page>
  );
});
