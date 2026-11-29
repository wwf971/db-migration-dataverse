// Migration schemas (doc/dmt_core_mig_schema.md#in-the-app): what should happen between a source
// and a target database, on frozen readings of both. The page of one says between which databases
// and on which readings (each side frozen when, from what, with Freeze again…), draws the scenes of its
// maps (cloud-dev-vis's migration views: graph/mig-schema-scenes.js), and lists its table maps, its
// option set mappings and its problems; every change is a form one level down (MigSchemaDialog.jsx).
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import AutoAwesomeOutlined from '@mui/icons-material/AutoAwesomeOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EastOutlined from '@mui/icons-material/EastOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import SyncOutlined from '@mui/icons-material/SyncOutlined';
import { ActionButton, ActionMenu, DataTable, Empty, NameCell, Page, ResourceLink, Section, StatusChip, TwoLine, timeShort } from '../components/index.jsx';
import { CardColumns } from '../components/CardColumns.jsx';
import { DiagramScenes } from '../diagram/DiagramHost.jsx';
import { migSchemaProviderBuild, migSchemaScoped } from '../graph/mig-schema-scenes.js';
import { store } from '../store.js';
import { language, t } from '../i18n.js';
import { DiagramAttachedSection } from './Diagram.jsx';
import { shownCountText, useSideTableScope } from './MigPlan.jsx';
import { ProcessChip, migSchemaDialogs as dialogs } from './MigSchemaDialog.jsx';
import { MATCH_LABEL, PROCESS_LIST, frozenTableOf, problemListOfTable, processCountOf } from './mig-schema-data.js';

export const migSchemaDialogs = dialogs;

// a count of columns of one process, with its chip
function ProcessCount({ count }) {
  return (
    <Stack direction="row" spacing={0.5} sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
      {PROCESS_LIST.filter((process) => count?.[process]).map((process) => (
        <ProcessChip key={process} process={process} count={count[process]} />
      ))}
    </Stack>
  );
}

const SourceTarget = ({ schema }) => (
  <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
    <ResourceLink path={`/database/${schema.source?.database}`} />
    <EastOutlined sx={{ fontSize: 15, color: 'text.secondary' }} />
    <ResourceLink path={`/database/${schema.target?.database}`} />
  </Stack>
);

export const MigSchemaList = observer(function MigSchemaList() {
  return (
    <Page kind="mig-schema" title={t('Migration schemas')}
      lead={t('What should happen between a source and a target database: the tables of concern, the table of the target each goes to, how every column is processed, how every option set mappings. Made from two databases, on what was read of both, frozen. Source and target are what a schema says of its databases.')}
      action={<ActionButton icon={<AddOutlined />} variant="contained" onClick={() => store.dialogOpen('mig-schema-create')}>{t('New migration schema')}</ActionButton>}>
      <Section>
        <DataTable rowList={store.listShown(store.schemaList)} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/mig-schema/${row.id}`)} empty="No migration schema yet: make one from two databases read by a scan."
          columnList={[
            { key: 'name', title: 'Migration schema', isNoWrap: true, render: (row) => <NameCell name={row.name} isExample={row.isExample} /> },
            { key: 'database', title: 'Source → target', render: (row) => <SourceTarget schema={row} /> },
            { key: 'tableMapCount', title: 'Tables', isNum: true, render: (row) => (row.tableSkippedCount ? t('{count} ({skipped} not migrated)', { count: row.tableMapCount, skipped: row.tableSkippedCount }) : row.tableMapCount) },
            { key: 'choiceMapCount', title: 'Option set mappings', isNum: true },
            { key: 'column', title: 'Columns', render: (row) => <ProcessCount count={row.columnCountByProcess} /> },
          ]} />
      </Section>
    </Page>
  );
});

// one side of a schema: its database, and the readings it was frozen from
const SideCard = observer(function SideCard({ schema, side }) {
  const one = schema[side] ?? {};
  const frozen = one.frozen ?? {};
  const readingName = (reading) => {
    if (reading.kind === 'choice-list') return reading.scan ? t('Option sets: {scope}', { scope: t(reading.scan.scope === 'all' ? 'global and local' : 'global only') }) : t('Option sets');
    const [database, , canvas] = reading.item.split('.');
    return store.graph.get(`/database/${database}/canvas/${canvas}`)?.label ?? reading.action ?? reading.item;
  };
  return (
    <Card><CardContent>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 0.75, minHeight: 32 }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', minWidth: 0 }}>
          <Typography variant="subtitle2" sx={{ flex: 'none' }}>{t(side === 'source' ? 'Source' : 'Target')}</Typography>
          <ResourceLink path={`/database/${one.database}`} />
        </Stack>
        <ActionButton icon={<SyncOutlined />} onClick={() => store.dialogOpen('mig-schema-freeze', { id: schema.id, side })}>{t('Freeze again…')}</ActionButton>
      </Stack>
      <Typography variant="body2" color="text.secondary">{t('Frozen {time}: {tables} tables, {choices} option sets', { time: timeShort(frozen.time), tables: frozen.tableCount ?? 0, choices: frozen.choiceCount ?? 0 })}</Typography>
      <Stack spacing={0.25} sx={{ mt: 1, maxHeight: 140, overflowY: 'auto' }}>
        {(frozen.readingList ?? []).map((reading) => (
          <Stack key={`${reading.item}:${reading.versionId}`} direction="row" spacing={1} sx={{ alignItems: 'baseline', fontSize: 12.5 }}>
            <Typography noWrap component="span" sx={{ fontSize: 'inherit', flex: 1, minWidth: 0 }}>{t(readingName(reading))}</Typography>
            <Typography component="span" color="text.secondary" sx={{ fontSize: 'inherit', flex: 'none' }}>{t('read {time}', { time: timeShort(reading.timeRead) })}</Typography>
            <Typography component="span" color="text.disabled" sx={{ fontSize: 11.5, flex: 'none' }} title={t('the version of the item frozen')}>{reading.versionId}</Typography>
          </Stack>
        ))}
      </Stack>
    </CardContent></Card>
  );
});

const LEVEL_COLOR = { error: 'error', warning: 'warning', note: 'default' };

// the words of the scenes of a schema, in the language of the app (system.labels of the migration model)
function sceneLabels() {
  return {
    mapping: t('Schema mapping'), columnMapping: t('Column mapping'), choice: t('Option set mappings'), abandon: t('Not migrated'), defaultValue: t('Constant'),
    sourceDatabase: t('Source database'), targetDatabase: t('Target database'), viewDiagram: t('ER diagram'), viewLookupMatrix: t('Lookup matrix'),
    lookupFrom: t('Looks up'), lookupTo: t('Is looked up'), columnUnit: t('columns'), tableUnit: t('tables'), choiceUnit: t('option sets'), columnValue: t('Value'), columnLabel: t('Label'),
  };
}

export const MigSchemaDetail = observer(function MigSchemaDetail({ id }) {
  const [data, setData] = useState(null);
  const path = `/mig-schema/${id}`;
  const load = useCallback(() => store.call('mig-schema/get', { id }).then(setData).catch((error) => setData({ error: error.message })), [id]);
  useEffect(() => { setData(null); }, [id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  // the scenes narrowed by a table scope of each side (doc/dmt_core_scope.md#narrowing-a-view), remembered as mig-schema:{id}
  const sideScope = useSideTableScope(`mig-schema:${id}`, { source: data?.source?.database, target: data?.target?.database });
  const scoped = useMemo(() => (data && !data.error ? migSchemaScoped(data, sideScope.setBySide) : null), [data, sideScope.signature]); // eslint-disable-line react-hooks/exhaustive-deps
  const provider = useMemo(() => {
    if (!scoped) return null;
    const signature = JSON.stringify([id, data.versionByKey, data.name, data.source?.name, data.target?.name, language.code, sideScope.signature]);
    return migSchemaProviderBuild(scoped.schema, { word: (key, text) => t(text), labels: sceneLabels(), signature });
  }, [scoped, id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return <Page kind="mig-schema" title={store.graph.get(path)?.label ?? id} lead={t('Reading…')} />;
  if (data.error) return <Page kind="mig-schema" title={id} lead={data.error} />;
  const problemCount = { error: 0, warning: 0, note: 0 };
  for (const one of data.problemList ?? []) problemCount[one.level] += 1;
  const tableRowList = (data.tableMapList ?? []).map((map) => ({ ...map, source: map.source ?? map.key, count: processCountOf(map), problem: problemListOfTable(data.problemList, map.source ?? map.key) }));
  return (
    <Page kind="mig-schema" path={path} title={data.name} isExample={data.isExample} isWide
      badge={problemCount.error ? <StatusChip status="error" label={t('{count} errors', { count: problemCount.error })} /> : problemCount.warning ? <StatusChip status="warning" label={t('{count} warnings', { count: problemCount.warning })} /> : <StatusChip status="done" label={t('checks clean')} />}
      lead={data.description || t('What should happen between its two databases, on what was read of both, frozen.')}
      action={<>
        <ActionButton icon={<PlaylistAddOutlined />} onClick={() => store.dialogOpen('mig-schema-table-add', { id })}>{t('Add tables…')}</ActionButton>
        <ActionButton icon={<AutoAwesomeOutlined />} variant="contained" onClick={() => store.dialogOpen('mig-plan-derive', { schema: id })}>{t('Derive a plan')}</ActionButton>
        <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]}
          onChoose={() => store.dialogOpen('mig-schema-remove', { id, name: data.name })} />
      </>}>
      <CardColumns minWidth={360} sx={{ mt: 3.5 }}>
        <SideCard schema={data} side="source" />
        <SideCard schema={data} side="target" />
      </CardColumns>
      <Section title={t('Schema mapping')}
        lead={t('Both sides as frozen, a line from each table of the source to its table of the target. A click on a line opens the pair, its columns and how each is processed; a table not migrated and a column not decided yet say so on their cards.')}>
        {/* the chips of its scopes in the bar of the viewport; narrowed to nothing, or while a scope is read, the place says so */}
        {(() => {
          const chips = scoped && sideScope.chipsOf({ source: shownCountText(scoped.count.source), target: shownCountText(scoped.count.target) });
          const isScoped = Boolean(sideScope.selected.source || sideScope.selected.target);
          if (sideScope.isLoading || (isScoped && scoped && scoped.count.source.shown + scoped.count.target.shown === 0)) {
            return (
              <Box sx={{ height: sideScope.isLoading ? 620 : 180, display: 'flex', flexDirection: 'column', gap: 1.5, alignItems: 'center', justifyContent: 'center', border: 1, borderStyle: 'dashed', borderColor: 'divider', borderRadius: 2 }}>
                {chips}
                <Typography variant="body2" color="text.secondary">{t(sideScope.isLoading ? 'Narrowing it to the scope…' : 'No table of the schema is in the scopes chosen.')}</Typography>
              </Box>
            );
          }
          return <Box sx={{ height: 620 }}>{provider && <DiagramScenes key={provider.signature} provider={provider} height={620} barTrailing={() => chips} />}</Box>;
        })()}
      </Section>
      <Section title={t('Table maps')} lead={t('One per table of concern of the source: its table of the target, how a record is found there, how each column is processed. A row opens it.')}
        action={<ActionButton icon={<PlaylistAddOutlined />} onClick={() => store.dialogOpen('mig-schema-table-add', { id })}>{t('Add tables…')}</ActionButton>}>
        <Box sx={{ maxHeight: 520, overflowY: 'auto' }}>
          <DataTable rowList={tableRowList} rowKey={(row) => row.source} onRowClick={(row) => store.dialogOpen('mig-schema-table', { id, source: row.source })} empty="No table of concern yet."
            columnList={[
              { key: 'source', title: 'Table of the source', render: (row) => <TwoLine main={frozenTableOf(data, 'source', row.source)?.name || row.source} sub={row.source} /> },
              { key: 'target', title: 'Table of the target', render: (row) => (row.isSkipped ? <Chip size="small" variant="outlined" label={t('Not migrated')} sx={{ height: 20 }} />
                : row.target ? <TwoLine main={frozenTableOf(data, 'target', row.target)?.name || row.target} sub={row.target} /> : <Chip size="small" color="warning" label={t('not decided')} sx={{ height: 20 }} />) },
              { key: 'match', title: 'Found by', isNoWrap: true, render: (row) => (row.isSkipped ? '' : t(MATCH_LABEL[row.match ?? 'guid'])) },
              { key: 'count', title: 'Columns', render: (row) => <ProcessCount count={row.count} /> },
              { key: 'problem', title: 'Problems', isNoWrap: true, render: (row) => {
                const error = row.problem.filter((one) => one.level === 'error').length;
                const warning = row.problem.filter((one) => one.level === 'warning').length;
                return error || warning ? <Stack direction="row" spacing={0.5}>{error > 0 && <StatusChip status="error" label={String(error)} />}{warning > 0 && <StatusChip status="warning" label={String(warning)} />}</Stack> : '';
              } },
            ]} />
        </Box>
      </Section>
      <Section title={t('Option set mappings')} lead={t('An option set of the source written as one of the target, value to value; a column of an option set names one of these, or has a map of its own.')}
        action={<ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('mig-schema-choice', { id })}>{t('New option set mapping')}</ActionButton>}>
        <DataTable rowList={data.choiceMapList ?? []} rowKey={(row) => row.key} onRowClick={(row) => store.dialogOpen('mig-schema-choice', { id, mapKey: row.key })} empty="No option set mapping yet."
          columnList={[
            { key: 'name', title: 'Map', isNoWrap: true },
            { key: 'pair', title: 'Source → target', render: (row) => `${row.source?.choice} → ${row.target?.choice}` },
            { key: 'option', title: 'Options written', isNum: true, render: (row) => t('{mapped} of {count} written', { mapped: (row.optionList ?? []).filter((one) => one.target !== null && one.target !== undefined).length, count: (row.optionList ?? []).length }) },
            { key: 'used', title: 'Columns using it', isNum: true, render: (row) => (data.tableMapList ?? []).reduce((sum, map) => sum + (map.columnList ?? []).filter((entry) => entry.choiceMap === row.key).length, 0) },
          ]} />
      </Section>
      <Section title={t('Problems')} lead={t('What does not fit what was frozen, and what is not decided yet. A plan derived from the schema carries them; an error makes it not executable.')}>
        {(data.problemList ?? []).length === 0 ? <Empty>{t('No problem: every map fits what was frozen.')}</Empty> : (
          <Box sx={{ maxHeight: 360, overflowY: 'auto' }}>
            <DataTable rowList={data.problemList}
              onRowClick={(row) => { const table = row.where.match(/^table ([^ ]+)/)?.[1]; if (table) store.dialogOpen('mig-schema-table', { id, source: table }); }}
              columnList={[
                { key: 'level', title: 'Level', isNoWrap: true, render: (row) => <Chip size="small" color={LEVEL_COLOR[row.level]} label={t(row.level)} sx={{ height: 20 }} /> },
                { key: 'where', title: 'Where', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.where}</Typography> },
                { key: 'message', title: 'What', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.message}</Typography> },
              ]} />
          </Box>
        )}
      </Section>
      <DiagramAttachedSection path={path} />
    </Page>
  );
});
