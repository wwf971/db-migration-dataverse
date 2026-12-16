// A check plan read as a document (doc/chk_impl_ui.md#a-plan-read-as-a-document): what it is given,
// its actions one after another, its option set mappings, what was not found as expected, and, for the
// plan an execution froze, what was left out of the run. Read only: nothing on it is changed. It draws
// the plan as check/plan/get answers it (a version of it), or as an execution froze it (the view of the
// frozen plan): the same data, so the same document. Drawn on the general DocumentSheet.
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { DataTable, Empty, KeyValue, ResourceIcon, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { DocumentPart, DocumentSection, DocumentSheet } from '@wwf971/react-comp-misc/mui/DocumentSheet.jsx';
import { t } from '../i18n.js';
import {
  ACTION_KIND_LABEL, COMPARE_COLOR, COMPARE_LABEL, DEPEND_EFFECT_LABEL, DEPEND_EFFECT_STATUS, DEPEND_KIND_LABEL, RULE_FROM_LABEL, dependExpectedText, dependWhatOf, filterShownOf, sourceRowsShownOf, identifyText,
  planFromText, ruleText, sideOf, sideText, tableFromText, tableOf, versionText, paramShown } from './check-data.js';

// a way of comparing in a small outlined chip, with how many columns have it when count is given
export const CompareChip = ({ compare, count }) => (
  <Chip size="small" variant="outlined" color={COMPARE_COLOR[compare ?? 'same']}
    label={count === undefined ? t(COMPARE_LABEL[compare ?? 'same']) : `${t(COMPARE_LABEL[compare ?? 'same'])} ${count}`}
    sx={{ height: 19, maxWidth: '100%', fontSize: 11.5, '& .MuiChip-label': { px: 0.75 }, fontVariantNumeric: 'tabular-nums' }} />
);

const filterShown = (filter, text) => filterShownOf(filter, text, t);

// the name of a column people read, and its logical name under it
function ColumnName({ table, logical }) {
  if (!logical) return <Typography component="span" variant="body2" color="text.disabled">—</Typography>;
  const column = (table?.columnList ?? []).find((one) => one.logical === logical);
  return (
    <Box sx={{ minWidth: 0 }}>
      <Box sx={{ fontSize: 13 }}>{column?.name || logical}</Box>
      {column?.name && column.name !== logical && <Typography component="div" variant="caption" color="text.secondary">{logical}</Typography>}
      {!column && <Typography component="div" variant="caption" color="warning.main">{t('not found in its table')}</Typography>}
    </Box>
  );
}

// one parameter: what it is, what it is bound to, what its definitions are
function ParamPart({ param }) {
  const isDatabase = param.type === 'database';
  const bound = param.binding === 'none' ? t('nothing') : param.isMissing ? t('{name} (gone)', { name: param.name || param.database || param.plan }) : param.name;
  return (
    <DocumentPart title={paramShown(param.id, t)} sub={t(isDatabase ? 'A database' : 'A migration plan')} tone={param.binding === 'bound' ? undefined : 'warning'}>
      <KeyValue item={[
        ['Bound to', bound],
        ...(isDatabase ? [
          ['Reached through', param.throughName ?? ''],
          ['Tables', param.planTable ? t('{count} of the plan assumed to be in it; {read} as it was read {time}', { count: param.planTable.tableCount ?? 0, read: param.reading?.readTableCount ?? 0,
            time: param.reading?.time ? timeShort(param.reading.time) : t('never') })
            : t('{count} defined: {read} as read {time}, {local} local', { count: param.reading?.tableCount ?? 0, read: param.reading?.readTableCount ?? 0, local: param.local?.tableCount ?? 0,
              time: param.reading?.time ? timeShort(param.reading.time) : t('never') })],
          ['Of concern', param.concern?.tableScope ? t('{count} of {total} tables, by its scope', { count: param.concern.tableCount, total: param.concern.tableTotal }) : t('every table')],
        ] : [['Offers', t('{tables} table maps, {choices} option set mappings', { tables: param.tableMapCount ?? 0, choices: param.choiceMapCount ?? 0 })]]),
      ]} />
    </DocumentPart>
  );
}

// one action: its tables, its basic things, its rules (those left out said with why)
function ActionPart({ plan, action, number }) {
  const resolved = action.resolved;
  const source = tableOf(plan, action, 'source');
  const target = tableOf(plan, action, 'target');
  const name = resolved?.name || action.name || `${sideText(action, 'source')} → ${sideText(action, 'target')}`;
  const ruleList = resolved?.ruleList ?? action.column?.columnList ?? [];
  const leftOutByIndex = new Map((resolved?.leftOutList ?? []).map((one) => [one.index, one]));
  const choiceMapName = (ref) => (plan.choiceMapList ?? []).find((one) => one.key === ref?.key)?.name ?? ref?.key ?? '';
  const tone = action.isDisabled ? 'disabled' : action.isLeftOut ? 'warning' : (action.problemList ?? []).some((one) => one.level === 'error') ? 'error' : undefined;
  return (
    <DocumentPart number={number} title={name} tone={tone}
      sub={`${paramShown(sideOf(action, 'source').param, t)}.${sideOf(action, 'source').table} → ${paramShown(sideOf(action, 'target').param, t)}.${sideOf(action, 'target').table} · ${t(ACTION_KIND_LABEL[action.kind] ?? action.kind)}`}
      badge={action.isDisabled ? <StatusChip status="pending" label="switched off" /> : action.isLeftOut ? <StatusChip status="warning" label="left out" /> : null}>
      {action.isLeftOut && action.leftOutWhy && <Typography variant="body2" color="warning.main" sx={{ mb: 1 }}>{action.leftOutWhy}</Typography>}
      <KeyValue item={[
        ...(action.kind === 'row-count' ? [] : [['Rows found by', resolved ? identifyText(resolved.identify, t) : '']]),
        [action.kind === 'row-count' ? 'Rows of the source counted' : 'Rows of the source checked', sourceRowsShownOf(resolved?.rowSet ?? action.rowSet, resolved?.filter ?? action.filter, resolved?.filterText, t)],
        [action.kind === 'row-count' ? 'Rows of the target counted' : 'Rows of the target checked', filterShown(resolved?.targetFilter ?? action.targetFilter, resolved?.targetFilterText)],
        ...(action.kind === 'row-count' ? [] : [['Rules from', action.column?.from === 'table-map' ? t('the table map {table} of {plan}', { table: action.column.map ?? action.column.table, plan: action.column.param }) : t(RULE_FROM_LABEL.inline)]]),
        ...(action.batchSize ? [['Rows per batch', String(action.batchSize)]] : []),
        ...(action.note ? [['Note', action.note]] : []),
      ]} />
      {action.kind !== 'row-count' && (
        <Box sx={{ mt: 1.5 }}>
          <DataTable rowList={ruleList.map((rule, index) => ({ rule, index, leftOut: leftOutByIndex.get(index) }))} rowKey={(row) => row.index} empty="No column compared yet."
            columnList={[
              { key: 'source', title: 'Source column', render: (row) => <ColumnName table={source} logical={row.rule.source} /> },
              { key: 'compare', title: 'Compared as', isNoWrap: true, render: (row) => (
                <Stack direction="row" spacing={0.5} sx={{ alignItems: 'center' }}>
                  <CompareChip compare={row.rule.compare} />
                  {row.leftOut && <StatusChip status="warning" label="left out" />}
                </Stack>) },
              { key: 'target', title: 'Target column', render: (row) => <ColumnName table={target} logical={row.rule.target} /> },
              { key: 'text', title: 'How', render: (row) => (
                <Box>
                  <Typography variant="body2" sx={{ fontSize: 12.5 }}>{ruleText(row.rule, t, choiceMapName)}</Typography>
                  {row.leftOut && <Typography variant="caption" color="warning.main" component="div">{row.leftOut.why}</Typography>}
                </Box>) },
            ]} />
        </Box>
      )}
    </DocumentPart>
  );
}

// one option set mapping of the plan: its two option sets, each option with the one it is written as
function MappingPart({ plan, map, number }) {
  const source = plan.choiceByParam?.[map.source?.param]?.[map.source?.choice];
  const target = plan.choiceByParam?.[map.target?.param]?.[map.target?.choice];
  const labelOf = (choice, value) => (choice?.optionList ?? []).find((one) => one.value === value)?.label ?? '';
  return (
    <DocumentPart number={number} title={map.name || map.key} sub={`${paramShown(map.source?.param, t)}.${map.source?.choice} → ${paramShown(map.target?.param, t)}.${map.target?.choice}`}>
      <DataTable rowList={map.optionList ?? []} rowKey={(row) => String(row.source)} empty="No option paired."
        columnList={[
          { key: 'source', title: 'Option of the source', render: (row) => `${row.source} ${labelOf(source, row.source)}`.trim() },
          { key: 'target', title: 'Written as', render: (row) => (row.target === null || row.target === undefined ? t('No pair') : `${row.target} ${labelOf(target, row.target)}`.trim()) },
        ]} />
    </DocumentPart>
  );
}

export function DependTable({ dependList }) {
  return (
    <DataTable rowList={dependList ?? []} rowKey={(row) => row.id} empty="Everything it names is found as expected."
      columnList={[
        { key: 'kind', title: 'Kind', isNoWrap: true, render: (row) => <StatusChip status={DEPEND_EFFECT_STATUS[row.effect]} label={DEPEND_KIND_LABEL[row.kind] ?? row.kind} /> },
        { key: 'name', title: 'Named', render: (row) => (
          <Box>
            <Box sx={{ fontSize: 13 }}>{dependWhatOf(row)}</Box>
            {dependExpectedText(row, t) && <Typography variant="caption" color="text.secondary" component="div">{t('expected: {what}', { what: dependExpectedText(row, t) })}</Typography>}
          </Box>) },
        { key: 'effect', title: 'Left out', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{t(DEPEND_EFFECT_LABEL[row.effect])}</Typography> },
        { key: 'action', title: 'Met by', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{(row.actionList ?? []).map((one) => one.name).join(', ')}</Typography> },
      ]} />
  );
}

// the plan as a document: plan as check/plan/get answers it; frozen: the frozen plan (its from, the
// time it was frozen, what was left out of the run)
export function CheckPlanDocument({ plan, frozen }) {
  const version = plan.version ?? {};
  const meta = frozen
    ? [t('Frozen {time}', { time: timeShort(frozen.time) }), t('made from {what}', { what: planFromText(frozen.from, t) }), frozen.from?.timeSaved ? t('saved {time}', { time: timeShort(frozen.from.timeSaved) }) : '']
    : [versionText(version, t), version.time ? t('saved {time}', { time: timeShort(version.time) }) : '', version.note ? `“${version.note}”` : '', version.isDirty ? t('with changes not saved') : ''];
  const stamp = frozen ? <Chip color="info" label={t('Frozen: read only')} sx={{ fontWeight: 600 }} /> : version.isView ? <Chip label={t('Read only')} /> : null;
  const problemList = (plan.problemList ?? []).filter((one) => !one.abnormal).map((one, index) => ({ ...one, index }));
  const leftOutList = frozen?.leftOutList ?? [];
  let section = 0;
  return (
    <DocumentSheet title={plan.name} mark={<ResourceIcon kind="check-plan" size={32} />} meta={meta} stamp={stamp}
      lead={plan.description || t('What is checked between the databases it is given, action by action.')}>
      <DocumentSection number={++section} title={t('What it is given')} lead={t('Each parameter by its name and its type, and what it was bound to.')}>
        {(plan.paramList ?? []).length ? plan.paramList.map((param) => <ParamPart key={param.id} param={param} />) : <Empty>{t('No parameter.')}</Empty>}
      </DocumentSection>
      {(plan.tableList ?? []).length > 0 && (
        <DocumentSection number={++section} title={t('Tables')} lead={t('The tables of the plan\'s own its actions read: each copied into it once, assumed to be in one of its databases, kept in versions.')}>
          <DataTable rowList={plan.tableList} rowKey={(row) => row.id}
            columnList={[
              { key: 'name', title: 'Table', render: (row) => `${row.name || row.logical} (${row.logical})` },
              { key: 'param', title: 'Assumed to be in', render: (row) => `${row.databaseName || paramShown(row.param, t)} (${paramShown(row.param, t)})` },
              { key: 'version', title: 'Version', isNum: true, isNoWrap: true, render: (row) => (row.versionList.length > 1 ? t('{number} of {count}', { number: row.version, count: row.versionList.length }) : '1') },
              { key: 'from', title: 'Copied from', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{tableFromText(row.from, t)}</Typography> },
            ]} />
        </DocumentSection>
      )}
      <DocumentSection number={++section} title={t('Actions')} lead={t('In the order they run: for each pair of tables, how a row finds its row, which rows are checked, how each column is judged the same.')}>
        {(plan.actionList ?? []).length ? plan.actionList.map((action, index) => <ActionPart key={action.id} plan={plan} action={action} number={`${section}.${index + 1}`} />) : <Empty>{t('No action.')}</Empty>}
      </DocumentSection>
      {(plan.choiceMapList ?? []).length > 0 && (
        <DocumentSection number={++section} title={t('Option set mappings')}>
          {plan.choiceMapList.map((map, index) => <MappingPart key={map.key} plan={plan} map={map} number={`${section}.${index + 1}`} />)}
        </DocumentSection>
      )}
      {(plan.dependList ?? []).length > 0 && (
        <DocumentSection number={++section} title={t('Not found as expected')} lead={t('What its actions name and did not find as they expected it: what needs it is left out, the rest ran.')}>
          <DependTable dependList={plan.dependList} />
        </DocumentSection>
      )}
      {frozen && leftOutList.length > 0 && (
        <DocumentSection number={++section} title={t('Left out of the run')}>
          <DataTable rowList={leftOutList} rowKey={(row) => row.action}
            columnList={[{ key: 'name', title: 'Action', render: (row) => row.name }, { key: 'why', title: 'Why', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{t(row.why)}</Typography> }]} />
        </DocumentSection>
      )}
      {problemList.length > 0 && (
        <DocumentSection number={++section} title={t('Problems')}>
          <DataTable rowList={problemList} rowKey={(row) => row.index}
            columnList={[
              { key: 'level', title: 'Level', isNoWrap: true, render: (row) => <StatusChip status={row.level === 'error' ? 'error' : 'warning'} label={row.level} /> },
              { key: 'where', title: 'Where', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.where}</Typography> },
              { key: 'message', title: 'What', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{row.message}</Typography> },
            ]} />
        </DocumentSection>
      )}
    </DocumentSheet>
  );
}
