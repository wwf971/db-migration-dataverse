// A check action of Migration check input (doc/chk_impl_input_ui.md#an-action): one check of one pair of
// tables, a resource of its own. Its page reads as the sheet of an action of the design document: its
// basics (its two tables, what it checks), the rows checked on each side, how a row finds its row, the
// column rules; each part changed in a form of its own and saved at once.
//
// The tables are found by words in a database of the input workspace and their columns copied in once
// (check-input/table/search, /take): an autocomplete, nothing kept of where a name came from but a line
// saying so. The forms of a filter, a key and a rule are those of the Migration check (CheckPlanDialog.jsx),
// given the action in the shape they read (check-input-data.js actionDetailOf).
//
// **The sections and the forms work on an action whoever holds it** (an action holder, below): a resource of
// the input tool here, an action a versioned plan holds (its page: CheckInputPlanActionDetail, below), or an
// action of the same format kept elsewhere (a comparison of the plugin Table comparison,
// plugins/table-compare/), which registers how its action is read and written
// (actionHolderRegister) and draws the same sections (ActionRowSection, ActionIdentifySection,
// ActionRuleSection, ActionColumnButtons) and opens the same forms. One way to say which rows are checked, how
// a row finds its row and how a column is compared, wherever it is said.
import { observer } from 'mobx-react-lite';
import { useEffect, useMemo, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import AutoFixHighOutlined from '@mui/icons-material/AutoFixHighOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import CompareArrowsOutlined from '@mui/icons-material/CompareArrowsOutlined';
import FilterAltOutlined from '@mui/icons-material/FilterAltOutlined';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import NumbersOutlined from '@mui/icons-material/NumbersOutlined';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import ViewColumnOutlined from '@mui/icons-material/ViewColumnOutlined';
import { ActionButton, ActionMenu, DataTable, FormDialog, Page, SearchField, Section, SelectField, StatusChip, TwoLine } from '@wwf971/react-comp-misc/mui';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import RemoveCircleOutline from '@mui/icons-material/RemoveCircleOutline';
import { FactTile, FactTileGrid } from '@wwf971/react-comp-misc/mui/FactTile.jsx';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { ChoiceCards } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { wordListOf } from '@wwf971/react-comp-misc/mui/name-match.js';
import { stepProblem } from '../etl/etl-op.js';
import { typeLabelOf } from '../graph/mig-map-scenes.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { uiState } from '../ui-state.js';
import { CompareChip } from './CheckPlanDocument.jsx';
import { FilterDialog, IdentifyFields, RuleEditor, identifyClean, identifyFormOf, identifyProblemOf, ruleRowList } from './CheckPlanDialog.jsx';
import { InputPageAction, InputPageState, ProblemLines, TableSearchField, UsedBySection, useInputDetail } from './CheckInputPiece.jsx';
import { INPUT_SAVE_KEY } from './check-input-act.js';
import { PlanActionVersionNote } from './CheckInputVersionedPlan.jsx';
import {
  CHECK_LABEL, CHECK_WHAT, SIDE_LIST, actionDetailOf, inputIdentifyText, inputNameOf, inputPath, inputRuleText, problemListOfPart, ruleToFormat, ruleToTool, tableLabel,
} from './check-input-data.js';
import { filterWords, rowSetText } from './check-data.js';
import { logicLeafList } from '@wwf971/react-comp-misc/mui/logic-expr.js';
import { pipelineTreeOf, stepKeyOf } from './check-pipeline.js';

const CHECK_ICON = { 'row-compare': <CompareArrowsOutlined />, 'row-count': <NumbersOutlined /> };
// no database: the table is written by hand
const BY_HAND = ':hand';

// ---------- who holds the action
//
// An action holder: what the sections and the forms of an action ask of whoever keeps it.
//
//   param                    what its forms are opened with (store.dialogOpen(name, { ...param, … })): it names the holder again
//   read()                   the action as it is kept now (a promise)
//   write(patch, more)       keys of the action written, everything read again; more.databaseBySide: the database a
//                            table of a side was found in (what the holder does with it is its own)
//   tableSearch(database, text, limit), tableTake(database, table, isLive), tableReferred(side, logical),
//   rulePropose(source, target), columnTypeList()      the conveniences of writing an action, each a promise
//   databaseStart(side)      the database a table of a side is looked for in to start with ('' when none)
//   isByHandOffered          a table may be written by hand, with no database
//   isRowSetOffered          the rows of the source may be a set given by their ids
//   mappingList()            the option set mappings a rule may go through, as resources ([{ id, name, choiceBySide }])
//   mappingNameOf(id)
//   word                     { tableTitle, tableLead, databaseLabel }: the words of the form of its tables
const INPUT_WORD = {
  tableTitle: 'The tables of the action', databaseLabel: 'Looked for in',
  tableLead: 'Type a part of a name to find a table in a database of this tool, and its columns are copied into the action, once. Nothing follows the database afterwards: it is only where the names came from.',
};

// the holder of a resource of the input tool: its file, through check-input/*
const inputHolderOf = ({ id }) => ({
  param: { id },
  read: () => store.call('check-input/resource/get', { kind: 'action', id }).then((out) => out.resource),
  write: async (patch, more = {}) => {
    const out = await store.call('check-input/resource/update', { kind: 'action', id, patch });
    if (more.databaseBySide) uiState.set('check-input.databaseBySide', { ...(uiState.get('check-input.databaseBySide') ?? {}), ...more.databaseBySide });
    await store.refresh();
    return out;
  },
  tableSearch: (database, text, limit) => store.call('check-input/table/search', { database, text, limit }),
  tableTake: (database, table, isLive) => store.call('check-input/table/take', { database, table, isLive }),
  // the table a lookup refers to, read from the database the side was last looked for in
  tableReferred: (side, logical) => {
    const database = (uiState.get('check-input.databaseBySide') ?? {})[side] || store.databaseList[0]?.id;
    if (!database) return Promise.reject(new Error(t('No database to read {table} from: import one on the landing page of this tool.', { table: logical })));
    return store.call('check-input/table/referred', { database, table: logical });
  },
  rulePropose: (source, target) => store.call('check-input/rule/propose', { source, target }, { isProjectless: true }),
  columnTypeList: () => store.call('check-input/format', {}, { isProjectless: true }).then((out) => out.columnTypeList),
  databaseStart: (side) => (uiState.get('check-input.databaseBySide') ?? {})[side] ?? '',
  isByHandOffered: true,
  isRowSetOffered: true,
  mappingList: () => store.inputResourceList.filter((one) => one.kind === 'choice-map'),
  mappingNameOf: (id) => { const found = store.inputResourceList.find((one) => one.kind === 'choice-map' && one.id === id); return found ? inputNameOf(found, t) : ''; },
  word: INPUT_WORD,
});

// the holders of another kind, by the name a form is opened with (param.holder): each a function of the param of the form
const ACTION_HOLDER_BY_KEY = {};
export const actionHolderRegister = (key, make) => { ACTION_HOLDER_BY_KEY[key] = make; };

// an action a versioned plan holds, in its latest version (check-input/versioned-plan/action/*): the conveniences
// of the input tool's own holder, its reading and writing the plan's. A change goes into the latest version of the
// plan (a new version when the latest is kept as it is)
const PLAN_HOLDER_KEY = 'versioned-plan';
actionHolderRegister(PLAN_HOLDER_KEY, ({ planId, id }) => ({
  ...inputHolderOf({ id }),
  param: { holder: PLAN_HOLDER_KEY, planId, id },
  read: () => store.call('check-input/versioned-plan/action/get', { id: planId, action: id }).then((out) => out.action),
  write: async (patch, more = {}) => {
    const out = await store.call('check-input/versioned-plan/action/update', { id: planId, action: id, patch });
    if (more.databaseBySide) uiState.set('check-input.databaseBySide', { ...(uiState.get('check-input.databaseBySide') ?? {}), ...more.databaseBySide });
    await store.refresh();
    return out;
  },
}));
export const actionHolderOf = (param) => (param?.holder ? ACTION_HOLDER_BY_KEY[param.holder](param) : inputHolderOf(param));
// the holder of a form, the same while the form is of the same action
const useHolder = (param) => useMemo(() => actionHolderOf(param), [param.holder, param.host, param.instance, param.id, param.planId]); // eslint-disable-line react-hooks/exhaustive-deps
// what a form saves, once: busy while it is written, the form closed, said
const holderUpdate = (holder, patch, { more = {}, success = 'Saved.' } = {}) => store.run(INPUT_SAVE_KEY, async () => {
  const out = await holder.write(patch, more);
  store.dialogClose();
  return out;
}, success);
// where a table of a side was copied from, in a line
export const actionFromText = (side) => (side?.from?.kind === 'database' ? t('copied from {database}', { database: side.from.databaseName ?? '' }) : side?.table ? t('written by hand') : '');

// ---------- the page

// which rows of each side are checked: a tile a side, each opening the form of its conditions
export function ActionRowSection({ action, problemList, holder, isCompare = true }) {
  const open = (name, param = {}) => store.dialogOpen(name, { ...holder.param, ...param });
  const rowTile = (side) => {
    const key = side === 'source' ? 'filter' : 'targetFilter';
    const words = filterWords(action[key], t);
    const setWords = side === 'source' && action.rowSet ? rowSetText({ count: action.rowSet.idList.length }, t) : '';
    return (
      <FactTile key={side} caption={t(side === 'source' ? 'Which rows of the source' : 'Which rows of the target')} icon={<FilterAltOutlined />}
        main={[setWords, words].filter(Boolean).join(' · ') || t('Every row')} sub={words ? t('conditions') : ''} title={words}
        onClick={() => open('check-input-action-filter', { side })} actionLabel={t('Change the rows checked')} />
    );
  };
  return (
    <Section title={t(isCompare ? 'Rows checked' : 'Rows counted')}
      lead={t(isCompare ? 'Which rows of the source are read, and which of them are checked; and which rows of the target they are checked against. A source row with no row in the target is missing, whatever the conditions.'
        : 'The rows of each side its conditions keep are counted, and the two counts held together.')}>
      <ProblemLines problemList={problemListOfPart(problemList, 'row')} />
      <FactTileGrid columnCount={2}>{SIDE_LIST.map(rowTile)}</FactTileGrid>
    </Section>
  );
}

// how a row of the source finds its row of the target
export function ActionIdentifySection({ action, problemList, holder }) {
  return (
    <Section title={t('How a row finds its row')} lead={t('For every row of the source checked, the row of the target it is compared with.')}>
      <ProblemLines problemList={problemListOfPart(problemList, 'identify')} />
      <FactTileGrid columnCount={1}>
        <FactTile caption={t('Rows found by')} icon={<KeyOutlined />} main={inputIdentifyText(action.identify, t)} sub={action.identify?.by === 'key' ? t('the same values in these columns') : t('the row of the target with the id of the source row')}
          onClick={() => store.dialogOpen('check-input-action-identify', { ...holder.param })} actionLabel={t('Change how rows are found')} />
      </FactTileGrid>
    </Section>
  );
}

// the columns of each table, written by hand: a button a side
export function ActionColumnButtons({ action, holder }) {
  return (
    <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
      {SIDE_LIST.map((side) => (
        <ActionButton key={side} size="small" icon={<ViewColumnOutlined />} disabled={!action[side]?.table} disabledWhy={t('Choose the table first.')} onClick={() => store.dialogOpen('check-input-action-column', { ...holder.param, side })}>
          {side === 'source' ? 'Columns of the source…' : 'Columns of the target…'}
        </ActionButton>
      ))}
    </Stack>
  );
}

// the column rules: every rule, then the columns of the source no rule names; found by words; a click opens the rule.
// tableId: the widths of its table are remembered under it
export function ActionRuleSection({ action, problemList, holder, tableId = 'check-input-rule' }) {
  const [find, setFind] = useState('');
  const open = (name, param = {}) => store.dialogOpen(name, { ...holder.param, ...param });
  const { mappingNameOf } = holder;
  // the rules, then the columns of the source no rule names; narrowed by the words typed
  const rowList = ruleRowList((action.columnList ?? []).map(ruleToTool), action.source?.table, action.target?.table);
  const wordList = wordListOf(find);
  const rowShownList = wordList.length ? rowList.filter((row) => {
    const hay = [row.rule.source, row.rule.target, row.sourceColumn?.name, row.targetColumn?.name, row.rule.note, row.rule.reason].filter(Boolean).join(' ').toLowerCase();
    return wordList.every((word) => hay.includes(word));
  }) : rowList;
  const hasBothTables = Boolean(action.source?.table && action.target?.table);
  const columnOf = (column, logical) => (column ? <TwoLine main={column.name || column.logical} sub={`${column.logical} · ${t(typeLabelOf(column.type))}`} /> : logical ? <TwoLine main={logical} sub={t('not in the table')} /> : <Typography component="span" color="text.disabled">—</Typography>);
  return (
    <Section title={t('Column rules')} lead={t('How each column of the pair is judged the same. A column of the source without a rule is not compared.')}
      action={<>
        <SearchField value={find} onChange={setFind} placeholder={t('Find a column')} fullWidth={false} sx={{ width: 200 }} />
        <ActionButton icon={<AutoFixHighOutlined />} disabled={!hasBothTables} disabledWhy={t('Choose the two tables first.')} onClick={() => open('check-input-action-propose')}>{t('Propose from the columns…')}</ActionButton>
        <ActionButton icon={<AddOutlined />} disabled={!action.target?.table} disabledWhy={t('Choose the target table first.')} onClick={() => open('check-input-action-rule', { isConstNew: true })}>{t('Constant column…')}</ActionButton>
      </>}>
      <ProblemLines problemList={problemListOfPart(problemList, 'rule').concat(problemListOfPart(problemList, 'reference'))} />
      {/* a table of many columns keeps one height: it scrolls inside, the page staying where it is */}
      <Box sx={{ maxHeight: 620, overflowY: 'auto', overscrollBehaviorY: 'contain', border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
        <DataTable tableId={tableId} rowList={rowShownList} rowKey={(row) => (row.index === null ? `implicit:${row.rule.source}` : `rule:${row.index}`)}
          onRowClick={(row) => open('check-input-action-rule', row.index === null ? { source: row.rule.source } : { index: row.index })}
          empty={hasBothTables ? 'No column of the source to compare, and no rule yet.' : 'Choose the two tables: their columns are listed here.'}
          columnList={[
            { key: 'no', title: 'No.', isNum: true, isTight: true, render: (row) => (row.index === null ? '' : row.index + 1) },
            { key: 'source', title: 'Column of the source', render: (row) => columnOf(row.sourceColumn, row.rule.source) },
            { key: 'target', title: 'Column of the target', render: (row) => (row.isImplicit ? <Typography component="span" color="text.disabled">—</Typography> : columnOf(row.targetColumn, row.rule.target)) },
            { key: 'compare', title: 'How compared', isNoWrap: true, render: (row) => (row.isImplicit ? <StatusChip label="No rule" /> : <CompareChip compare={row.rule.compare ?? 'same'} />) },
            { key: 'text', title: 'Setting', render: (row) => (row.isImplicit ? t('not compared: no rule yet') : inputRuleText(ruleToFormat(row.rule, mappingNameOf), t, mappingNameOf)) },
            { key: 'note', title: 'Note', render: (row) => row.rule.note ?? '' },
          ]} />
      </Box>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.75, fontVariantNumeric: 'tabular-nums' }}>
        {t('{compared} compared, {ignored} not compared, {none} without a rule', { compared: rowList.filter((row) => !row.isImplicit && row.rule.compare !== 'ignore').length,
          ignored: rowList.filter((row) => !row.isImplicit && row.rule.compare === 'ignore').length, none: rowList.filter((row) => row.isImplicit).length })}
      </Typography>
    </Section>
  );
}

export const CheckInputActionDetail = observer(function CheckInputActionDetail({ id }) {
  const detail = useInputDetail('action', id);
  const holder = useHolder({ id });
  if (!detail || detail.error) return <InputPageState kind="action" id={id} detail={detail} />;
  return <ActionPage action={detail.resource} detail={detail} holder={holder} path={inputPath('action', id)} pageAction={<InputPageAction detail={detail} />} />;
});

// an action a versioned plan holds, read from its latest version, again whenever everything is read again
function usePlanAction(planId, id) {
  const [detail, setDetail] = useState(null);
  useEffect(() => { setDetail(null); }, [planId, id]);
  useEffect(() => {
    let isCurrent = true;
    store.call('check-input/versioned-plan/action/get', { id: planId, action: id }).then((out) => { if (isCurrent) setDetail(out); }).catch((error) => { if (isCurrent) setDetail({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [planId, id, store.refreshCount]);
  return detail;
}

// the ⋯ of an action a plan holds: copied out as a check action of its own, taken out of the plan
function PlanActionMore({ planId, id, name }) {
  return (
    <ActionMenu label="More" icon={<MoreHoriz />} itemList={[
      { id: 'copy-out', label: 'Copy out as a check action of its own', icon: <ContentCopyOutlined fontSize="small" /> },
      { id: 'remove', label: 'Take it out of the plan', icon: <RemoveCircleOutline fontSize="small" /> },
    ]} onChoose={(item) => (item.id === 'copy-out'
      ? store.run('check-input-copy-out', async () => { const out = await store.call('check-input/versioned-plan/action/copy-out', { id: planId, action: id }); await store.refresh(); store.go(inputPath('action', out.resource.id)); return out; },
        t('Copied out as {name}', { name }))
      : store.run('check-input-remove', async () => { await store.call('check-input/versioned-plan/action/remove', { id: planId, action: id }); store.go(inputPath('versioned-plan', planId)); await store.refresh(); }, 'Taken out of the plan.'))} />
  );
}

// The page of an action a versioned plan holds (/check-input/versioned-plan/{plan}/action/{id}): the page of an
// action, its sections and forms through the plan's holder, saying which plan holds it and which version a change goes into
export const CheckInputPlanActionDetail = observer(function CheckInputPlanActionDetail({ planId, id }) {
  const detail = usePlanAction(planId, id);
  const holder = useHolder({ holder: PLAN_HOLDER_KEY, planId, id });
  const path = `${inputPath('versioned-plan', planId)}/action/${id}`;
  if (!detail || detail.error) {
    const node = store.graph.get(path);
    return <Page kind="input-plan-action" title={t(node?.label ?? 'Check action')} lead={detail?.error ?? t('Reading…')}
      action={detail?.error ? <ActionButton onClick={() => store.go(inputPath('versioned-plan', planId))}>{t('The plan')}</ActionButton> : null} />;
  }
  const name = inputNameOf({ ...detail.action, kind: 'action', nameShown: detail.nameShown }, t);
  const said = { ...detail, resource: detail.action, usedByList: [] };
  return (
    <ActionPage action={detail.action} detail={said} holder={holder} path={path} kind="input-plan-action"
      head={(
        <Stack spacing={0.75} sx={{ mb: 1 }}>
          <Typography variant="body2" color="text.secondary">
            {t('Action {number} of the plan {plan}, version {version}: the plan holds it, and keeps it in its versions.', { number: detail.index + 1, plan: detail.plan.name, version: detail.version.number })}
          </Typography>
          <PlanActionVersionNote version={detail.version} />
        </Stack>
      )}
      pageAction={<>
        <ActionButton onClick={() => store.go(inputPath('versioned-plan', planId))}>{t('The plan')}</ActionButton>
        <PlanActionMore planId={planId} id={id} name={name} />
      </>} />
  );
});

// the sections of an action, whoever holds it: its basics, the rows checked, how a row finds its row, its rules
const ActionPage = observer(function ActionPage({ action, detail, holder, path, pageAction, head = null, kind = 'input-action' }) {
  const { problemList } = detail;
  const isCompare = action.check === 'row-compare';
  const open = (name, param = {}) => store.dialogOpen(name, { ...holder.param, ...param });
  const tableTile = (side) => {
    const said = action[side] ?? {};
    return (
      <FactTile key={side} caption={t(side === 'source' ? 'Source table' : 'Target table')} icon={<TableChartOutlined />} tone={side === 'source' ? 'info.main' : 'success.main'}
        main={said.table ? tableLabel(said.table) : t('Not chosen yet')} sub={said.table ? [t('{count} columns', { count: said.table.columnList?.length ?? 0 }), actionFromText(said)].filter(Boolean).join(' · ') : t('Choose it, and read its columns')}
        onClick={() => open('check-input-action-table', { side })} actionLabel={t('Choose the table')} />
    );
  };
  return (
    <Page kind={kind} path={path} title={inputNameOf({ ...action, kind: 'action', nameShown: detail.nameShown }, t)} status={problemList.some((one) => one.level === 'error') ? 'failed' : ''}
      badge={<Stack direction="row" spacing={0.75}><StatusChip label={CHECK_LABEL[action.check]} />{action.isDisabled && <StatusChip status="warning" label="Switched off" />}</Stack>}
      lead={action.description || t(CHECK_WHAT[action.check])} action={pageAction}>
      {head}
      <Section title={t('Basics')} lead={t('The two tables it reads, and what it checks of them. A table is a description copied in once: found in a database by its name, or written by hand.')}
        action={<ActionButton icon={<TuneOutlined />} onClick={() => open('check-input-action-edit')}>{t('Kind, name, settings…')}</ActionButton>}>
        <ProblemLines problemList={problemListOfPart(problemList, 'table')} />
        <FactTileGrid columnCount={2}>
          {SIDE_LIST.map(tableTile)}
          <FactTile isWide caption={t('What it checks')} icon={CHECK_ICON[action.check]} main={t(CHECK_LABEL[action.check])}
            sub={[action.batchSize ? t('{count} rows per batch', { count: action.batchSize }) : '', action.note].filter(Boolean).join(' · ')}
            onClick={() => open('check-input-action-edit')} actionLabel={t('Change')} />
        </FactTileGrid>
        <ActionColumnButtons action={action} holder={holder} />
      </Section>
      <ActionRowSection action={action} problemList={problemList} holder={holder} isCompare={isCompare} />
      {isCompare && <ActionIdentifySection action={action} problemList={problemList} holder={holder} />}
      {isCompare && <ActionRuleSection action={action} problemList={problemList} holder={holder} />}
      <UsedBySection usedByList={detail.usedByList} />
    </Page>
  );
});

// ---------- forms

// the action a form is of, read once when the form opens: what it starts from
function useAction(holder) {
  const [action, setAction] = useState(null);
  useEffect(() => { holder.read().then(setAction).catch((error) => { store.errorNote(error, { action: 'check-input-action-read' }); store.dialogClose(); }); }, [holder]);
  return action;
}

// what it checks, its name, its settings
function ActionEdit({ onClose, ...param }) {
  const holder = useHolder(param);
  const action = useAction(holder);
  const [form, setForm] = useState(null);
  useEffect(() => { if (action && !form) setForm({ check: action.check, name: action.name ?? '', description: action.description ?? '', batchSize: action.batchSize ?? null, isDisabled: Boolean(action.isDisabled), note: action.note ?? '' }); }, [action, form]);
  if (!form) return null;
  const isRowSetLost = form.check === 'row-count' && Boolean(action.rowSet);
  return (
    <FormDialog title={t('Kind, name, settings')} width="md" actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} onClose={onClose}
      onAction={() => holderUpdate(holder, { check: form.check, name: form.name.trim(), description: form.description || null, note: form.note || null, isDisabled: form.isDisabled || null,
        batchSize: form.check === 'row-compare' && form.batchSize ? form.batchSize : null, ...(isRowSetLost ? { rowSet: null } : {}) })}>
      <ChoiceCards label={t('What it checks')} value={form.check} onChange={(check) => setForm({ ...form, check })}
        optionList={Object.keys(CHECK_LABEL).map((check) => ({ value: check, label: t(CHECK_LABEL[check]), description: t(CHECK_WHAT[check]), icon: CHECK_ICON[check] }))} />
      {form.check === 'row-count' && (action.columnList?.length > 0 || isRowSetLost) && <Alert severity="info" sx={{ py: 0 }}>{t('A row count compares no column: the column rules written are kept in the file only while it stays a row comparison.')}</Alert>}
      <TextField label={t('Name')} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder={inputNameOf({ ...action, name: '' }, t)} slotProps={{ inputLabel: { shrink: true } }}
        helperText={t('Left empty, it is shown by its two tables.')} />
      <TextField label={t('Description')} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} multiline minRows={2} />
      {form.check === 'row-compare' && <NumberField label={t('Rows per batch')} value={form.batchSize} onChange={(batchSize) => setForm({ ...form, batchSize })} min={1} max={100000} isEmptyAllowed placeholder={t('as the plan says')}
        helperText={t('Left empty, the batch size of the plan it runs in.')} />}
      <FormControlLabel control={<Checkbox size="small" checked={form.isDisabled} onChange={(event) => setForm({ ...form, isDisabled: event.target.checked })} />} label={<Typography sx={{ fontSize: 13.5 }}>{t('Switched off: left out when a plan runs')}</Typography>} />
      <TextField label={t('Note')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} multiline minRows={2} />
    </FormDialog>
  );
}

// A table of a side found by words: the databases of the input workspace to look in (or none: by hand), then
// the tables whose names hold what is typed. value: { database, table: { logical, name } | null, logical, name }
const TableSideFields = observer(function TableSideFields({ side, current, value, onChange, holder }) {
  const databaseList = store.listShown(store.databaseList);
  const isByHand = value.database === BY_HAND;
  return (
    <Stack spacing={1.25} sx={{ flex: 1, minWidth: 0 }}>
      <Typography variant="subtitle2">{t(side === 'source' ? 'Source table' : 'Target table')}</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ minHeight: 20, overflowWrap: 'anywhere' }}>{current?.table ? t('Now: {table}', { table: tableLabel(current.table) }) : t('Not chosen yet')}</Typography>
      <SelectField label={t(holder.word.databaseLabel)} value={value.database} onChange={(database) => onChange({ ...value, database, table: null })}
        optionList={[...databaseList.map((one) => ({ value: one.id, label: one.name })), ...(holder.isByHandOffered ? [{ value: BY_HAND, label: t('No database: written by hand') }] : [])]} />
      {isByHand ? (
        <>
          <TextField label={t('Logical name')} value={value.logical} onChange={(event) => onChange({ ...value, logical: event.target.value.trim() })} placeholder="new_member" slotProps={{ inputLabel: { shrink: true }, htmlInput: { spellCheck: false } }} />
          <TextField label={t('Display name')} value={value.name} onChange={(event) => onChange({ ...value, name: event.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
          <Typography variant="body2" color="text.secondary">{t('Its columns are written on the page of the action (Columns…).')}</Typography>
        </>
      ) : <TableSearchField database={value.database} value={value.table} onChange={(table) => onChange({ ...value, table })} search={holder.tableSearch} />}
    </Stack>
  );
});

const tableChoiceStart = (holder, side) => {
  const remembered = holder.databaseStart(side);
  const databaseList = store.listShown(store.databaseList);
  const database = databaseList.some((one) => one.id === remembered) ? remembered : databaseList[side === 'target' ? Math.min(1, databaseList.length - 1) : 0]?.id ?? (holder.isByHandOffered ? BY_HAND : '');
  return { database, table: null, logical: '', name: '' };
};

// The two tables of an action, chosen together: each found in a database by words (its columns and the option
// sets they use copied in once), or written by hand. With both there and no rule yet, the rules are proposed
// from the columns
function ActionTable({ onClose, ...param }) {
  const holder = useHolder(param);
  const action = useAction(holder);
  const [choice, setChoice] = useState(() => ({ source: tableChoiceStart(holder, 'source'), target: tableChoiceStart(holder, 'target') }));
  const [isLive, setIsLive] = useState(false);
  const [isProposed, setIsProposed] = useState(true);
  // The source table chosen, the target table of the same name is looked for in the database of the target
  // and offered (its logical name, else its display name): the usual pair, still a person's to change
  const sourceSet = (next) => {
    setChoice((before) => ({ ...before, source: next }));
    const table = next.database !== BY_HAND ? next.table : null;
    if (!table || action?.target?.table) return;
    setChoice((before) => {
      const database = before.target.database;
      if (!database || database === BY_HAND || before.target.table) return before;
      holder.tableSearch(database, table.logical, 20)
        .then(async (out) => out.tableList.find((one) => one.logical === table.logical)
          ?? (table.name ? (await holder.tableSearch(database, table.name, 20)).tableList.find((one) => one.name === table.name) : null))
        .then((same) => { if (same) setChoice((now) => (now.target.database === database && !now.target.table ? { ...now, target: { ...now.target, table: same } } : now)); })
        .catch(() => {});
      return before;
    });
  };
  if (!action) return null;
  const isChosen = (side) => (choice[side].database === BY_HAND ? Boolean(choice[side].logical) : Boolean(choice[side].table));
  const hasRule = (action.columnList ?? []).length > 0;
  const save = () => store.run(INPUT_SAVE_KEY, async () => {
    const patch = {};
    const databaseBySide = {};
    for (const side of SIDE_LIST) {
      const said = choice[side];
      if (!isChosen(side)) continue;
      if (said.database === BY_HAND) {
        // the columns written before are kept while it is the same table
        const before = action[side]?.table;
        patch[side] = { table: { logical: said.logical, name: said.name, columnList: before?.logical === said.logical ? before.columnList : [] }, ...(before?.logical === said.logical && action[side].choiceList ? { choiceList: action[side].choiceList } : {}), from: { kind: 'typed' } };
      } else {
        patch[side] = (await holder.tableTake(said.database, said.table.logical, isLive)).side;
        databaseBySide[side] = said.database;
      }
    }
    const source = patch.source?.table ?? action.source?.table;
    const target = patch.target?.table ?? action.target?.table;
    let proposed = null;
    if (isProposed && !hasRule && action.check === 'row-compare' && source?.columnList?.length && target?.columnList?.length) {
      proposed = await holder.rulePropose(source, target);
      patch.columnList = proposed.ruleList;
    }
    const out = await holder.write(patch, { databaseBySide });
    store.dialogClose();
    return { ...out, proposed };
  }, (out) => (out.proposed ? t('Saved. {compared} columns compared, {ignored} left out: change them under Column rules.', { compared: out.proposed.comparedCount, ignored: out.proposed.ignoredCount }) : t('Saved.')));
  return (
    <FormDialog title={t(holder.word.tableTitle)} width="md" actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} isDisabled={!SIDE_LIST.some(isChosen)} actionWhy={t('Choose a table of at least one side.')} onAction={save} onClose={onClose}
      lead={t(holder.word.tableLead)}>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={3}>
        {SIDE_LIST.map((side) => <TableSideFields key={side} side={side} holder={holder} current={action[side]} value={choice[side]} onChange={(next) => (side === 'source' ? sourceSet(next) : setChoice((before) => ({ ...before, target: next })))} />)}
      </Stack>
      <FormControlLabel control={<Checkbox size="small" checked={isLive} onChange={(event) => setIsLive(event.target.checked)} />}
        label={<Typography sx={{ fontSize: 13.5 }}>{t('Read the columns from the database again now, even when they were read before')}</Typography>} />
      {action.check === 'row-compare' && (
        <FormControlLabel control={<Checkbox size="small" checked={isProposed && !hasRule} disabled={hasRule} onChange={(event) => setIsProposed(event.target.checked)} />}
          label={<Typography sx={{ fontSize: 13.5 }}>{hasRule ? t('The column rules written are kept (propose them again under Column rules)') : t('Propose how the columns are compared, from their names and types')}</Typography>} />
      )}
    </FormDialog>
  );
}

// the columns of a table of a side, written by hand: what a table not found in a database is made of, and what is put right in one that was
function ActionColumn({ side, onClose, ...param }) {
  const holder = useHolder(param);
  const action = useAction(holder);
  const [columnList, setColumnList] = useState(null);
  const [typeList, setTypeList] = useState([]);
  useEffect(() => { if (action && !columnList) setColumnList((action[side]?.table?.columnList ?? []).map((one) => ({ ...one }))); }, [action, columnList, side]);
  useEffect(() => { holder.columnTypeList().then(setTypeList).catch(() => {}); }, [holder]);
  if (!columnList) return null;
  const set = (index, patch) => setColumnList(columnList.map((one, at) => (at === index ? { ...one, ...patch } : one)));
  const logicalList = columnList.map((one) => one.logical);
  const problem = columnList.some((one) => !/^[A-Za-z_][A-Za-z0-9_]*$/.test(one.logical ?? '')) ? t('Every column has a logical name: letters, digits and "_", starting with a letter.')
    : new Set(logicalList).size !== logicalList.length ? t('Two columns have the same logical name.') : '';
  return (
    <FormDialog title={t(side === 'source' ? 'Columns of the source table' : 'Columns of the target table')} width="md" actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} isDisabled={Boolean(problem)} actionWhy={problem} onClose={onClose}
      lead={`${tableLabel(action[side].table)} · ${t('{count} columns', { count: columnList.length })}`}
      onAction={() => holderUpdate(holder, { [side]: { ...action[side], table: { ...action[side].table, columnList: columnList.map((one) => ({ ...one, type: one.type || undefined, choice: one.choice || undefined })) } } })}>
      <Box sx={{ maxHeight: 440, overflowY: 'auto', overscrollBehaviorY: 'contain', pr: 0.5 }}>
        <Stack spacing={0.75} sx={{ pt: 0.75 }}>
          {columnList.length === 0 && <Typography variant="body2" color="text.secondary">{t('No column yet.')}</Typography>}
          {columnList.map((one, index) => (
            <Stack key={index} direction="row" spacing={1} sx={{ alignItems: 'center' }}>
              <TextField size="small" label={t('Logical name')} value={one.logical ?? ''} onChange={(event) => set(index, { logical: event.target.value.trim() })} sx={{ flex: 1.2, minWidth: 0 }} slotProps={{ htmlInput: { spellCheck: false } }} />
              <TextField size="small" label={t('Display name')} value={one.name ?? ''} onChange={(event) => set(index, { name: event.target.value })} sx={{ flex: 1.2, minWidth: 0 }} />
              <SelectField isCompact label={t('Type')} value={one.type ?? ''} onChange={(type) => set(index, { type })} emptyLabel={t('type')} sx={{ flex: 1, minWidth: 0 }}
                optionList={[...new Set([...typeList, one.type].filter(Boolean))].map((type) => ({ value: type, label: `${t(typeLabelOf(type))} · ${type}` }))} />
              <TextField size="small" label={t('Option set')} value={one.choice ?? ''} onChange={(event) => set(index, { choice: event.target.value.trim() })} sx={{ flex: 0.9, minWidth: 0 }} slotProps={{ htmlInput: { spellCheck: false } }} />
              <IconButton size="small" aria-label={t('Remove')} onClick={() => setColumnList(columnList.filter((_, at) => at !== index))}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton>
            </Stack>
          ))}
        </Stack>
      </Box>
      <Box><ActionButton size="small" icon={<AddOutlined />} onClick={() => setColumnList([...columnList, { logical: '', name: '', type: 'String' }])}>{t('Add a column')}</ActionButton></Box>
      <Typography variant="body2" color="warning.main" sx={{ minHeight: 20 }}>{problem}</Typography>
    </FormDialog>
  );
}

const SOURCE_FILTER_LEAD = 'Conditions on the columns of the table, joined by groups: all of, any of, not, nested as needed. With no condition, every row.';
const TARGET_FILTER_NOTE = 'A row of the source whose row in the target these conditions leave out is not checked. A row of the source with no row in the target at all is still missing.';

// the rows of a side that are checked: the form of the Migration check, given the table of the side
function ActionFilter({ side, onClose, ...param }) {
  const holder = useHolder(param);
  const action = useAction(holder);
  if (!action) return null;
  const key = side === 'source' ? 'filter' : 'targetFilter';
  const isCompare = action.check === 'row-compare';
  return (
    <FilterDialog title={t(side === 'source' ? 'Which rows of the source' : 'Which rows of the target')} lead={t(SOURCE_FILTER_LEAD)} note={side === 'target' && isCompare ? TARGET_FILTER_NOTE : ''}
      value={action[key]} table={action[side]?.table} choiceList={action[side]?.choiceList ?? []} rowSet={side === 'source' ? action.rowSet ?? null : null} isRowSetOffered={side === 'source' && isCompare && holder.isRowSetOffered}
      onSave={(filter, rowSet) => holderUpdate(holder, { [key]: filter ?? null, ...(side === 'source' && isCompare && holder.isRowSetOffered ? { rowSet: rowSet ? { idList: rowSet.idList } : null } : {}) })} onClose={onClose} />
  );
}

// how a row of the source finds its row of the target: the fields of the Migration check
function ActionIdentify({ onClose, ...param }) {
  const holder = useHolder(param);
  const action = useAction(holder);
  const [value, setValue] = useState(null);
  useEffect(() => { if (action && !value) setValue(identifyFormOf(action.identify)); }, [action, value]);
  if (!value) return null;
  const problem = identifyProblemOf(value);
  const why = t(problem);
  return (
    <FormDialog title={t('Rows found by')} width="md" actionLabel={t('Save')} busyKey={INPUT_SAVE_KEY} isDisabled={Boolean(problem)} actionWhy={why} onClose={onClose}
      lead={t('How a row is found is a query answering exactly one row of the target for each row of the source checked: by its id, by the values of one or several columns, or by an expression of pairs of columns.')}
      onAction={() => { const { from, ...identify } = identifyClean(value); return holderUpdate(holder, { identify }); }}>
      <IdentifyFields value={value} onChange={setValue} sourceTable={action.source?.table} targetTable={action.target?.table} />
      <Typography variant="body2" color="warning.main" sx={{ minHeight: 20 }}>{problem ? why : ''}</Typography>
    </FormDialog>
  );
}

// One column rule: the form of the Migration check, given the action in the shape it reads. index: the rule
// changed; source: a column of the source without a rule yet; isConstNew: a column of the target held against a constant
const ActionRule = observer(function ActionRule({ index = null, source = '', isConstNew = false, onClose, ...param }) {
  const holder = useHolder(param);
  const action = useAction(holder);
  const mappingList = holder.mappingList();
  const { mappingNameOf } = holder;
  // the table a lookup refers to, read where the holder reads the side from: what the form of a rule compared by
  // the records referred to asks (CheckPlanDialog.jsx LookupRecordFields)
  const recordTableRead = holder.tableReferred;
  const context = useMemo(() => (action ? actionDetailOf(action, mappingList, recordTableRead) : null), [action, mappingList.length]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!action) return null;
  const ruleList = action.columnList ?? [];
  const columnOf = (side, logical) => (action[side]?.table?.columnList ?? []).find((one) => one.logical === logical) ?? null;
  const said = index !== null ? ruleToTool(ruleList[index]) : isConstNew ? { compare: 'pipeline', target: '', stepList: [{ op: 'const', value: '' }] } : { source, compare: 'ignore' };
  if (!said) return null;
  const row = { index, rule: said, sourceColumn: said.source ? columnOf('source', said.source) : null, targetColumn: said.target ? columnOf('target', said.target) : null, isConst: isConstNew || (index !== null && !said.source), isImplicit: index === null && !isConstNew };
  const write = (next, more = {}) => holderUpdate(holder, { columnList: next, ...more });
  // A lookup compared by the records it refers to: the tables referred to go with the action (referredList of
  // each side, copied once like its own table), so whoever reads the action reads them with it
  const referredOf = async (rule) => {
    if (rule.compare === 'pipeline') {
      // the tables the steps read records of, one after another: which the second lookup refers to is known once the
      // first is there
      const out = {};
      for (const side of SIDE_LIST) {
        const held = [...(action[side]?.referredList ?? [])];
        const count = held.length;
        for (const leaf of logicLeafList(pipelineTreeOf(rule))) {
          let column = columnOf(side, leaf[side]);
          for (const step of leaf[stepKeyOf(side)] ?? []) {
            if (step.op !== 'lookup') continue;
            const logical = step.table || column?.targetList?.[0];
            if (!logical) break;
            let table = held.find((one) => one.logical === logical) ?? (action[side]?.table?.logical === logical ? action[side].table : null);
            if (!table) {
              table = (await recordTableRead(side, logical).catch(() => null))?.table ?? null;
              if (!table) break;
              held.push(table);
            }
            column = (table.columnList ?? []).find((one) => one.logical === step.column) ?? null;
          }
        }
        if (held.length > count) out[side] = { ...action[side], referredList: held };
      }
      return out;
    }
    if (rule.compare !== 'lookup' || rule.lookup?.by !== 'record') return {};
    const out = {};
    for (const side of SIDE_LIST) {
      const logical = rule.lookup.table?.[side] || columnOf(side, rule[side])?.targetList?.[0];
      const held = action[side]?.referredList ?? [];
      if (!logical || held.some((one) => one.logical === logical)) continue;
      const found = await recordTableRead(side, logical).catch(() => null);
      if (found?.table) out[side] = { ...action[side], referredList: [...held, found.table] };
    }
    return out;
  };
  const save = async (rule) => {
    const written = ruleToFormat(rule, mappingNameOf);
    return write(index !== null ? ruleList.map((one, at) => (at === index ? written : one)) : [...ruleList, written], await referredOf(written));
  };
  return <RuleEditor plan={context.plan} detail={context.detail} row={row} onClose={onClose} onSave={save} onRemove={index !== null ? () => write(ruleList.filter((_, at) => at !== index)) : undefined} />;
});

// the rules proposed from the columns of the two tables: what would be written, said before it replaces what is there
function ActionPropose({ onClose, ...param }) {
  const holder = useHolder(param);
  const action = useAction(holder);
  const [proposed, setProposed] = useState(null);
  useEffect(() => {
    if (!action) return;
    holder.rulePropose(action.source.table, action.target.table).then(setProposed).catch((error) => setProposed({ error: error.message }));
  }, [action, holder]);
  if (!action) return null;
  const count = (action.columnList ?? []).length;
  return (
    <FormDialog title={t('Propose the column rules')} actionLabel={t(count ? 'Replace the rules' : 'Write the rules')} actionIcon={<AutoFixHighOutlined />} busyKey={INPUT_SAVE_KEY} isDisabled={!proposed || Boolean(proposed.error)}
      actionWhy={proposed?.error ?? t('Reading…')} onAction={() => holderUpdate(holder, { columnList: proposed.ruleList })} onClose={onClose}
      lead={t('The columns of the two tables are matched by their names and types, and each pair compared the way its types call for: a lookup by its id, an option set by its value, anything else as the same value. What the platform writes itself is left out, with why.')}>
      <Typography variant="body2" sx={{ minHeight: 20, fontVariantNumeric: 'tabular-nums' }}>
        {proposed?.error ? proposed.error : !proposed ? t('Reading…') : t('{compared} columns would be compared, {ignored} left out.', { compared: proposed.comparedCount, ignored: proposed.ignoredCount })}
      </Typography>
      {count > 0 && <Alert severity="warning" sx={{ py: 0 }}>{t('The {count} rules written now are replaced.', { count })}</Alert>}
    </FormDialog>
  );
}

export const checkInputActionDialogs = {
  'check-input-action-edit': ActionEdit, 'check-input-action-table': ActionTable, 'check-input-action-column': ActionColumn, 'check-input-action-filter': ActionFilter,
  'check-input-action-identify': ActionIdentify, 'check-input-action-rule': ActionRule, 'check-input-action-propose': ActionPropose,
};
