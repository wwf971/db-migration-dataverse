// Plans: derived from the migration schema and what was read of the databases, shown as what an execution will do: the
// tables in their order of loading, each column with its operators, the phases and their steps, what
// could not be resolved.
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemText from '@mui/material/ListItemText';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import AutoAwesomeOutlined from '@mui/icons-material/AutoAwesomeOutlined';
import ChevronRight from '@mui/icons-material/ChevronRight';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import { ActionButton, DataTable, KeyValue, Page, Section, StatusChip, TwoLine, timeShort } from '../components/index.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';

export const PlanList = observer(function PlanList() {
  return (
    <Page kind="plan" title={t('Plans')}
      lead={t('A plan is the migration schema joined with what the two databases really are (as they were read): every name resolved, every lookup with how its target id is found, the steps of an execution in phases. Derive one again whenever the schema or a database changes.')}
      action={<ActionButton icon={<AutoAwesomeOutlined />} variant="contained" onClick={() => store.dialogOpen('plan-derive')}>{t('Derive a plan')}</ActionButton>}>
      <Section>
        <DataTable tableId="plan" rowList={store.planList} rowKey={(row) => row.id} onRowClick={(row) => store.go(`/plan/${row.id}`)} empty={t('No plan yet.')}
          columnList={[{ key: 'name', title: 'Plan' }, { key: 'executable', title: '', render: (row) => <StatusChip color={row.isExecutable ? 'success' : 'error'} label={row.isExecutable ? 'executable' : 'not executable'} /> },
            { key: 'way', title: 'From, to', render: (row) => `${row.source?.name} → ${row.target?.name}` },
            { key: 'tableCount', title: 'Tables', isNum: true }, { key: 'stepCount', title: 'Steps', isNum: true },
            { key: 'problem', title: 'Problems', render: (row) => Object.entries(row.problemCount).filter(([, n]) => n).map(([level, n]) => `${n} ${level}`).join(', ') },
            { key: 'timeCreated', title: 'Derived', render: (row) => timeShort(row.timeCreated) }]} />
      </Section>
    </Page>
  );
});

// the tables in bands by rank, each one chosen to show its columns
function RankBand({ plan, onChoose, chosen }) {
  const rankList = [...new Set(plan.tableList.map((t) => t.rank))].sort((a, b) => a - b);
  return (
    <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start', overflowX: 'auto', pb: 0.5 }}>
      {rankList.map((rank, index) => (
        <Stack key={rank} direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
          {index > 0 && <ChevronRight color="action" sx={{ mt: 4 }} />}
          <Card sx={{ minWidth: 240 }}>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', px: 1.5, pt: 1 }}>{t('rank {rank}', { rank })}</Typography>
            <List dense sx={{ px: 0.75 }}>
              {plan.tableList.filter((t) => t.rank === rank).map((table) => (
                <ListItemButton key={table.key} selected={chosen === table.key} onClick={() => onChoose(table.key)} sx={{ gap: 1 }}>
                  <ListItemText primary={table.label} slotProps={{ primary: { sx: { fontSize: 13, lineHeight: 1.35 } } }} />
                  <Chip label={table.write} sx={{ height: 20, fontSize: 11 }} />
                </ListItemButton>
              ))}
            </List>
          </Card>
        </Stack>
      ))}
    </Stack>
  );
}

function stepText(step) {
  if (step.op === 'choice') return `choice: ${Object.entries(step.map || {}).map(([a, b]) => `${a}→${b}`).join(', ')}`;
  if (step.op === 'check-length') return `check-length ≤ ${step.max}`;
  if (step.op === 'upn') return `upn ${JSON.stringify(step.domainMap || step.domain)}`;
  if (step.op === 'mapping') return `mapping (${(step.rows || []).length} values)`;
  return [step.op, step.name].filter(Boolean).join(': ');
}

// executionId: the plan an execution owns (its copy, frozen when the execution was made), not a plan
// of the list
export const PlanDetail = observer(function PlanDetail({ id, executionId }) {
  const [data, setData] = useState(null);
  const [chosen, setChosen] = useState('');
  const [level, setLevel] = useState('');
  useEffect(() => {
    setData(null);
    const read = executionId
      ? store.call('execution/plan', { id: executionId }).then((frozen) => ({ plan: frozen, summary: { problemCount: Object.fromEntries(['error', 'warning', 'note'].map((one) => [one, frozen.problemList.filter((p) => p.level === one).length])) } }))
      : store.call('plan/get', { id });
    read.then(setData).catch((error) => setData({ error: error.message }));
  }, [id, executionId]);
  const plan = data?.plan;
  const table = useMemo(() => plan?.tableList.find((t) => t.key === chosen) || plan?.tableList[0], [plan, chosen]);
  if (!data) return <Page kind="plan" title={store.graph.get(executionId ? `/execution/${executionId}/plan` : `/plan/${id}`)?.label ?? id ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="plan" title={id} lead={data.error} />;
  const problemList = plan.problemList.filter((p) => !level || p.level === level);
  const count = data.summary.problemCount;
  const snapshotItem = (side) => [[side === 'source' ? 'Source' : 'Target', `${plan[side].database} (as ${plan[side].schemaDb})`],
    ['Schema read', plan[side].schemaRead?.time ? timeShort(plan[side].schemaRead.time) : 'never: planned from the migration schema'], ['Its hash', String(plan[side].schemaRead?.hash ?? '').slice(0, 12)],
    ['Table names kept', plan[side].schemaRead?.tableNameList?.itemList?.length ? t('{count}, as listed {time}', { count: plan[side].schemaRead.tableNameList.itemList.length, time: timeShort(plan[side].schemaRead.tableNameList.time) }) : 'none: never listed']];
  return (
    <Page kind="plan" path={executionId ? undefined : `/plan/${id}`} title={plan.name}
      badge={executionId ? <StatusChip label={t('frozen')} /> : <StatusChip color={plan.isExecutable ? 'success' : 'error'} label={plan.isExecutable ? 'executable' : 'not executable'} />}
      lead={`${executionId ? `${t('The plan this execution owns: its own copy, made when the execution was made, and never changed since.')} ` : ''}${t('{source} → {target}, from /{category} of {object}. Derived {time}.', { source: plan.source.name, target: plan.target.name, category: plan.schema.category, object: plan.schema.objectName, time: timeShort(plan.timeCreated) })}`}
      action={!executionId && <ActionButton icon={<PlayArrowOutlined />} variant="contained" disabled={!plan.isExecutable} onClick={() => store.dialogOpen('execution-create', { plan: id })}>{t('New execution')}</ActionButton>}>
      <Section title={t('What it was derived from')}>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 1.5 }}>
          <Card><CardContent><KeyValue item={snapshotItem('source')} /></CardContent></Card>
          <Card><CardContent><KeyValue item={snapshotItem('target')} /></CardContent></Card>
          <Card><CardContent><KeyValue item={Object.entries(plan.option).map(([key, value]) => [key, String(value)])} /></CardContent></Card>
        </Box>
      </Section>
      <Section title={t('Problems')} lead={t('Errors make a plan not executable; warnings are left out or guessed; notes say what is only described in the schema, or done another way.')}
        action={(
          <ToggleButtonGroup size="small" exclusive value={level} onChange={(event, value) => value !== null && setLevel(value)}>
            {['', 'error', 'warning', 'note'].map((one) => (
              <ToggleButton key={one || 'all'} value={one} sx={{ px: 1.25, py: 0.25, textTransform: 'none' }}>{one || 'all'} {one ? count[one] : plan.problemList.length}</ToggleButton>
            ))}
          </ToggleButtonGroup>
        )}>
        <DataTable rowList={problemList} empty={t('None.')} columnList={[{ key: 'level', title: 'Level', render: (row) => <StatusChip status={row.level} /> }, { key: 'where', title: 'Where' }, { key: 'message', title: 'What' }]} />
      </Section>
      <Section title={t('The order of loading')} lead={t('A table loads once what it looks up has loaded; the tables of one rank load side by side. A lookup closing a cycle is written after the loads (fixup).')}>
        <RankBand plan={plan} chosen={table?.key} onChoose={setChosen} />
      </Section>
      {table && (
        <Section title={table.label} lead={`${table.source.logical} → ${table.target.logical} (${table.target.entitySet}). Rows found by ${table.match === 'guid' ? 'the same GUID' : table.match === 'key' ? `the columns ${table.matchColumnList.map((m) => `${m.source}→${m.target}`).join(', ')}` : 'the ids of both sides'}; written by ${table.write}.`}>
          <DataTable rowList={table.columnList} rowKey={(row) => row.key} empty={table.write === 'none' ? 'Not written: only found in the target, to give the id map of its lookups.' : 'No column.'}
            columnList={[
              { key: 'source', title: 'Source' }, { key: 'target', title: 'Target', render: (row) => <TwoLine main={row.target} sub={row.note} /> },
              { key: 'kind', title: 'Kind' },
              { key: 'step', title: 'Operators', render: (row) => row.kind === 'default' ? `value ${JSON.stringify(row.value)}` : row.stepList.map(stepText).join(' → ') || <Typography component="span" variant="inherit" color="text.secondary">{t('as it is')}</Typography> },
              { key: 'lookup', title: 'Lookup', render: (row) => row.lookup ? `${row.lookup.targetTable}: ${row.lookup.strategy}${row.lookup.navigation ? ` (${row.lookup.navigation})` : ''}` : '' },
              { key: 'phase', title: 'Phase' },
            ]} />
          {table.abandonList.length > 0 && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>Abandoned: {table.abandonList.map((one) => one.source).join(', ')}</Typography>}
        </Section>
      )}
      <Section title={t('Phases and steps')} lead={t('An execution runs these; a step starts once what it depends on is done, so independent steps run side by side.')}>
        <Box sx={{ display: 'grid', gridTemplateColumns: `repeat(${plan.phaseList.length}, minmax(170px, 1fr))`, gap: 1.25, overflowX: 'auto' }}>
          {plan.phaseList.map((phase) => (
            <Card key={phase.id}>
              <CardContent sx={{ py: 1.25, '&:last-child': { pb: 1.25 } }}>
                <Typography variant="subtitle2" sx={{ mb: 0.5 }}>{phase.name}</Typography>
                {phase.stepList.length === 0 && <Typography variant="body2" color="text.secondary">{t('nothing')}</Typography>}
                {phase.stepList.map((step) => (
                  <Box key={step.id} title={`depends on: ${step.dependsOn.join(', ') || 'nothing'}`}>
                    <Divider />
                    <Typography variant="body2" sx={{ py: 0.4 }}>{step.id.replace(/^[a-z-]+\./, '')} <Typography component="span" variant="caption" color="text.secondary">{step.kind}</Typography></Typography>
                  </Box>
                ))}
              </CardContent>
            </Card>
          ))}
        </Box>
      </Section>
    </Page>
  );
});
