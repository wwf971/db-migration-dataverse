// A check plan read as a document (doc/chk_impl_ui.md#a-plan-read-as-a-document): what it is given,
// its actions one after another, its option set mappings, and, for the plan an execution froze, what was
// left out of the run. **The plan itself, never how it stands today**: a database that is gone, what is not found
// as expected, an action that cannot run are said where the plan is changed (CheckPlan.jsx), not here.
// Read only: nothing on it is changed. It draws
// the plan as check/plan/get answers it (a version of it), or as an execution froze it (the view of the
// frozen plan): the same data, so the same document. Drawn on the general DocumentSheet.
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Typography from '@mui/material/Typography';
import { DataTable, Empty, KeyValue, ResourceIcon, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { DocumentPart, DocumentSection, DocumentSheet } from '@wwf971/react-comp-misc/mui/DocumentSheet.jsx';
import { t } from '../i18n.js';
import {
  ACTION_KIND_LABEL, COMPARE_COLOR, COMPARE_LABEL, RULE_FROM_LABEL, filterShownOf, sourceRowsShownOf, identifyText,
  planFromText, ruleText, sideOf, sideText, tableFromText, tableOf, tablePairListOf, versionText, paramShown } from './check-data.js';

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
    </Box>
  );
}

// one parameter: what it is, what it is bound to, what its definitions are
function ParamPart({ param }) {
  const isDatabase = param.type === 'database';
  const bound = param.binding === 'none' ? t('nothing') : param.name || param.database || param.plan;
  return (
    <DocumentPart foldId={`param:${param.id}`} title={paramShown(param.id, t)} sub={t(isDatabase ? 'A database' : 'A migration plan')}>
      <KeyValue item={[
        ['Bound to', bound],
        ...(isDatabase ? [
          ...(param.throughName ? [['Reached through', param.throughName]] : []),
          ...(param.planTable ? [['Tables', t('{count} of the plan', { count: param.planTable.tableCount ?? 0 })]] : []),
          ['Of concern', param.concern?.tableScope ? t('{count} of {total} tables, by its scope', { count: param.concern.tableCount, total: param.concern.tableTotal }) : t('every table')],
        ] : [['Offers', t('{tables} table maps, {choices} option set mappings', { tables: param.tableMapCount ?? 0, choices: param.choiceMapCount ?? 0 })]]),
      ]} />
    </DocumentPart>
  );
}

// one action: its tables, its basic things, its rules
export function ActionPart({ plan, action, number }) {
  const resolved = action.resolved;
  const source = tableOf(plan, action, 'source');
  const target = tableOf(plan, action, 'target');
  const name = resolved?.name || action.name || `${sideText(action, 'source')} → ${sideText(action, 'target')}`;
  const ruleList = resolved?.ruleList ?? action.column?.columnList ?? [];
  const choiceMapName = (ref) => (plan.choiceMapList ?? []).find((one) => one.key === ref?.key)?.name ?? ref?.key ?? '';
  return (
    <DocumentPart foldId={`action:${action.id}`} number={number} title={name} tone={action.isDisabled ? 'disabled' : undefined}
      sub={`${paramShown(sideOf(action, 'source').param, t)}.${sideOf(action, 'source').table} → ${paramShown(sideOf(action, 'target').param, t)}.${sideOf(action, 'target').table} · ${t(ACTION_KIND_LABEL[action.kind] ?? action.kind)}`}
      badge={action.isDisabled ? <StatusChip status="pending" label="switched off" /> : null}>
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
          <DataTable rowList={ruleList.map((rule, index) => ({ rule, index }))} rowKey={(row) => row.index} empty="No column compared yet."
            columnList={[
              { key: 'source', title: 'Source column', render: (row) => <ColumnName table={source} logical={row.rule.source} /> },
              { key: 'compare', title: 'Compared as', isNoWrap: true, render: (row) => <CompareChip compare={row.rule.compare} /> },
              { key: 'target', title: 'Target column', render: (row) => <ColumnName table={target} logical={row.rule.target} /> },
              { key: 'text', title: 'How', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{ruleText(row.rule, t, choiceMapName)}</Typography> },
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
    <DocumentPart foldId={`map:${map.key}`} number={number} title={map.name || map.key} sub={`${paramShown(map.source?.param, t)}.${map.source?.choice} → ${paramShown(map.target?.param, t)}.${map.target?.choice}`}>
      <DataTable rowList={map.optionList ?? []} rowKey={(row) => String(row.source)} empty="No option paired."
        columnList={[
          { key: 'source', title: 'Option of the source', render: (row) => `${row.source} ${labelOf(source, row.source)}`.trim() },
          { key: 'target', title: 'Written as', render: (row) => (row.target === null || row.target === undefined ? t('No pair') : `${row.target} ${labelOf(target, row.target)}`.trim()) },
        ]} />
    </DocumentPart>
  );
}

// a table of a pair: the name people read, then the database parameter and its logical name under it
const PairSide = ({ side }) => (
  <Box sx={{ minWidth: 0 }}>
    <Box sx={{ fontSize: 13 }}>{side.name}</Box>
    <Typography variant="caption" color="text.secondary" component="div">{paramShown(side.param, t)}.{side.table}</Typography>
  </Box>
);

// which table is checked against which, read off the actions: a pair a row, with the actions checking it by their
// numbers in the document (section: the number of the section Actions)
function TablePairTable({ pairList, section }) {
  return (
    <DataTable rowList={pairList} rowKey={(row) => row.key}
      columnList={[
        { key: 'source', title: 'Source table', render: (row) => <PairSide side={row.source} /> },
        { key: 'target', title: 'Target table', render: (row) => <PairSide side={row.target} /> },
        { key: 'action', title: 'Checked by', render: (row) => row.actionList.map((one) => (
          <Box key={one.id} sx={{ fontSize: 12.5, color: one.isDisabled ? 'text.disabled' : 'text.primary' }}>
            {[`${section}.${one.number}`, t(ACTION_KIND_LABEL[one.kind] ?? one.kind), one.name, one.isDisabled ? t('switched off') : ''].filter(Boolean).join(' · ')}
          </Box>)) },
      ]} />
  );
}

// the plan as a document: plan as check/plan/get answers it; frozen: the frozen plan (its from, the
// time it was frozen, what was left out of the run)
// fold, onFoldChange: which of its parts are folded, kept by the caller (else by the sheet, while it is shown)
export function CheckPlanDocument({ plan, frozen, fold, onFoldChange }) {
  const version = plan.version ?? {};
  const meta = frozen
    ? [t('Frozen {time}', { time: timeShort(frozen.time) }), t('made from {what}', { what: planFromText(frozen.from, t) }), frozen.from?.timeSaved ? t('saved {time}', { time: timeShort(frozen.from.timeSaved) }) : '']
    : [versionText(version, t), version.time ? t('saved {time}', { time: timeShort(version.time) }) : '', version.note ? `“${version.note}”` : '', version.isDirty ? t('with changes not saved') : ''];
  const stamp = frozen ? <Chip color="info" label={t('Frozen: read only')} sx={{ fontWeight: 600 }} /> : version.isView ? <Chip label={t('Read only')} /> : null;
  const leftOutList = frozen?.leftOutList ?? [];
  const pairList = tablePairListOf(plan);
  const hasTable = (plan.tableList ?? []).length > 0;
  // the number the section Actions will have: the pairs of tables, before it, name the actions by it
  const actionSection = 2 + (pairList.length ? 1 : 0) + (hasTable ? 1 : 0);
  let section = 0;
  const count = (list, one, many) => t(list.length === 1 ? one : many, { count: list.length });
  return (
    <DocumentSheet isFoldable fold={fold} onFoldChange={onFoldChange} title={plan.name} mark={<ResourceIcon kind="check-plan" size={32} />} meta={meta} stamp={stamp}
      lead={plan.description || t('What is checked between the databases it is given, action by action.')}>
      <DocumentSection foldId="given" foldedNote={count(plan.paramList ?? [], '{count} parameter', '{count} parameters')} number={++section} title={t('Parameters')} lead={t('Each parameter by its name and its type, and what it was bound to.')}>
        {(plan.paramList ?? []).length ? plan.paramList.map((param) => <ParamPart key={param.id} param={param} />) : <Empty>{t('No parameter.')}</Empty>}
      </DocumentSection>
      {pairList.length > 0 && (
        <DocumentSection foldId="pair" foldedNote={count(pairList, '{count} pair of tables', '{count} pairs of tables')} number={++section} title={t('Table mapping')} lead={t('Which source table is checked against which target table, as its actions say.')}>
          <TablePairTable pairList={pairList} section={actionSection} />
        </DocumentSection>
      )}
      {hasTable && (
        <DocumentSection foldId="table" foldedNote={count(plan.tableList, '{count} table', '{count} tables')} number={++section} title={t('Tables')} lead={t('The tables of the plan\'s own its actions read: each copied into it once, assumed to be in one of its databases, kept in versions.')}>
          <DataTable rowList={plan.tableList} rowKey={(row) => row.id}
            columnList={[
              { key: 'name', title: 'Table', render: (row) => `${row.name || row.logical} (${row.logical})` },
              { key: 'param', title: 'Assumed to be in', render: (row) => `${row.databaseName || paramShown(row.param, t)} (${paramShown(row.param, t)})` },
              { key: 'version', title: 'Version', isNum: true, isNoWrap: true, render: (row) => (row.versionList.length > 1 ? t('{number} of {count}', { number: row.version, count: row.versionList.length }) : '1') },
              { key: 'from', title: 'Copied from', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{tableFromText(row.from, t)}</Typography> },
            ]} />
        </DocumentSection>
      )}
      <DocumentSection foldId="action" foldedNote={count(plan.actionList ?? [], '{count} action', '{count} check actions')} number={++section} title={t('Check actions')} lead={t('In the order they run: for each pair of tables, how a row finds its row, which rows are checked, how each column is judged the same.')}>
        {(plan.actionList ?? []).length ? plan.actionList.map((action, index) => <ActionPart key={action.id} plan={plan} action={action} number={`${section}.${index + 1}`} />) : <Empty>{t('No check action.')}</Empty>}
      </DocumentSection>
      {(plan.choiceMapList ?? []).length > 0 && (
        <DocumentSection foldId="map" foldedNote={count(plan.choiceMapList, '{count} option set mapping', '{count} option set mappings')} number={++section} title={t('Option set mappings')}>
          {plan.choiceMapList.map((map, index) => <MappingPart key={map.key} plan={plan} map={map} number={`${section}.${index + 1}`} />)}
        </DocumentSection>
      )}
      {frozen && leftOutList.length > 0 && (
        <DocumentSection foldId="left-out" foldedNote={String(leftOutList.length)} number={++section} title={t('Left out of the run')}>
          <DataTable rowList={leftOutList} rowKey={(row) => row.action}
            columnList={[{ key: 'name', title: 'Check action', render: (row) => row.name }, { key: 'why', title: 'Why', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{t(row.why)}</Typography> }]} />
        </DocumentSection>
      )}
    </DocumentSheet>
  );
}
