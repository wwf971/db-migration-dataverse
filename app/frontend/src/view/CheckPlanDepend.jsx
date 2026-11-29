// What a check plan depends on (doc/chk_impl_ui.md#what-it-depends-on; doc/chk_impl.md#dependencies):
// everything it takes from outside is named, a parameter by its name and type and bound to an instance
// of that type, a table, a column, an option set by its name. What is not found as expected is listed
// here, each thing once with the actions meeting it, what is left out because of it and what can be done
// about it: another instance bound, the actions pointed at another table or column, the rules of a column
// that is gone dropped, what is found taken as expected, the definitions localized into the plan.
//
//   DependSection        the section of the details of a plan
//   CheckPlanLocalize    the dialog copying what the plan takes from a parameter into it (or no longer)
//   CheckPlanRebind      the dialog pointing the actions at another table or column
//   CheckPlanDependDrop  the dialog dropping the rules of a column that is gone
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { ActionButton, DataTable, Empty, FormDialog, KeyValue, Section, SelectField, StatusChip, timeShort } from '../components/index.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { DEPEND_EFFECT_LABEL, DEPEND_EFFECT_STATUS, DEPEND_KIND_LABEL, dependExpectedText, dependFixListOf, dependSideOf, dependWhatOf } from './check-data.js';

// a change of the plan made here, the plan read again (reload), the rest of the app after it
const dependRun = (key, work, success, reload) => store.run(key, async () => {
  const out = await work();
  store.dialogClose();
  await reload?.();
  store.refresh().catch(() => {});
  return out;
}, success);

const FIX_LABEL = {
  bind: 'Bind…', 'table-rebind': 'Another table…', 'column-rebind': 'Another column…', 'column-drop': 'Drop its rules…', accept: 'Take it as it is', localize: 'Localize…', action: 'The action…',
};

// the buttons of what can be done about one thing not found as expected
function DependFix({ plan, one, reload }) {
  const param = (plan.paramList ?? []).find((each) => each.id === one.param);
  const side = dependSideOf(one);
  const start = {
    bind: () => store.dialogOpen('check-plan-param', { id: plan.id, param }),
    'table-rebind': () => store.dialogOpen('check-plan-rebind', { id: plan.id, param: one.param, table: one.table, side, expected: one.expected, reload }),
    'column-rebind': () => store.dialogOpen('check-plan-rebind', { id: plan.id, param: one.param, table: one.table, column: one.column, side, expected: one.expected, reload }),
    'column-drop': () => store.dialogOpen('check-plan-depend-drop', { id: plan.id, param: one.param, table: one.table, column: one.column, side, count: one.actionList.length, reload }),
    accept: () => dependRun('check-plan-accept', () => store.call('check/plan/depend/accept', { id: plan.id, param: one.param, table: one.table }), 'What is found is taken as expected.', reload),
    localize: () => store.dialogOpen('check-plan-localize', { id: plan.id, param: one.param, reload }),
    action: () => store.dialogOpen('check-plan-action', { id: plan.id, action: one.actionList[0]?.id }),
  };
  const whyOf = (fix) => (fix === 'bind' && !param ? t('The plan has no parameter {param}.', { param: one.param }) : fix === 'localize' && param?.binding !== 'bound' ? t('It is bound to nothing that is there: there is nothing to copy.') : '');
  return (
    <Stack direction="row" spacing={0.5} sx={{ flexWrap: 'wrap', rowGap: 0.5 }}>
      {dependFixListOf(one).map((fix) => (
        <ActionButton key={fix} isCompact variant="outlined" busyKey={fix === 'accept' ? 'check-plan-accept' : undefined} disabled={Boolean(whyOf(fix))} disabledWhy={whyOf(fix)} onClick={start[fix]}>{FIX_LABEL[fix]}</ActionButton>
      ))}
    </Stack>
  );
}

// The section: what is not found as expected, each with what can be done about it
export const DependSection = observer(function DependSection({ plan, reload }) {
  const dependList = plan.dependList ?? [];
  return (
    <Section title={t('What it depends on')}
      lead={t('Everything the plan takes from outside is named: a parameter by its name and its type, bound to an instance of that type; a table, a column, an option set by its name, with what the actions expect of it. What is not found as expected is said here: what needs it is left out, and the rest runs.')}>
      {dependList.length === 0 ? <Empty>{t('Everything it names is found as expected.')}</Empty> : (
        <Box sx={{ maxHeight: 420, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
          <DataTable tableId="check-plan-depend" rowList={dependList} rowKey={(row) => row.id}
            columnList={[
              { key: 'kind', title: 'What', isNoWrap: true, render: (row) => <StatusChip status={DEPEND_EFFECT_STATUS[row.effect]} label={DEPEND_KIND_LABEL[row.kind] ?? row.kind} /> },
              { key: 'name', title: 'Named', render: (row) => (
                <Box sx={{ minWidth: 0 }}>
                  <Box sx={{ fontSize: 13 }}>{dependWhatOf(row)}</Box>
                  {dependExpectedText(row, t) && <Typography variant="caption" color="text.secondary" component="div">{t('expected: {what}', { what: dependExpectedText(row, t) })}</Typography>}
                </Box>) },
              { key: 'effect', title: 'Left out', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{t(DEPEND_EFFECT_LABEL[row.effect])}</Typography> },
              { key: 'action', title: 'Met by', render: (row) => <Typography variant="body2" sx={{ fontSize: 12.5 }}>{(row.actionList ?? []).map((one) => one.name).join(', ') || t('the plan')}</Typography> },
              { key: 'fix', title: 'What can be done', render: (row) => <DependFix plan={plan} one={row} reload={reload} /> },
            ]} />
        </Box>
      )}
    </Section>
  );
});

// What a plan takes from a parameter copied into it, so it depends on it no more; no action changes.
// A database: the tables and option sets the plan uses (and the scopes of the database it is narrowed
// by); a migration schema: its rules and mappings written into the actions. What is local already is
// taken from the database again with Delocalize
const CheckPlanLocalize = observer(function CheckPlanLocalize({ id, param: paramId, reload, onClose }) {
  const [plan, setPlan] = useState(null);
  const [isScopeTaken, setIsScopeTaken] = useState(true);
  useEffect(() => { store.call('check/plan/get', { id }).then(setPlan).catch((error) => setPlan({ error: error.message })); }, [id]);
  const param = plan?.paramList?.find((one) => one.id === paramId);
  const isDatabase = param?.type === 'database';
  const used = useMemo(() => {
    if (!plan || !param || !isDatabase) return { tableList: [], choiceList: [] };
    const tableSet = new Set((plan.actionList ?? []).flatMap((action) => ['source', 'target'].filter((side) => action[side]?.param === paramId).map((side) => action[side].table)));
    return { tableList: [...tableSet].sort(), choiceList: Object.keys(plan.choiceByParam?.[paramId] ?? {}).sort() };
  }, [plan, param, isDatabase, paramId]);
  const localCount = param?.local ?? { tableCount: 0, choiceCount: 0 };
  const scopeOfDatabase = isDatabase && [param.tableScope, param.choiceScope].some((ref) => ref?.scope && ref.holder === param.database);
  const why = !param ? t('Reading…') : param.binding !== 'bound' ? t('It is bound to nothing that is there: there is nothing to copy.') : '';
  const localize = () => dependRun('check-plan-localize', () => store.call('check/plan/localize', { id, param: paramId, isScopeTaken }), 'Localized: the plan holds what it took from there.', reload);
  const delocalize = () => dependRun('check-plan-delocalize', () => store.call('check/plan/delocalize', { id, param: paramId }), 'Taken from the database again.', reload);
  return (
    <FormDialog title={t('Localize what the plan takes from {param}', { param: paramId })} actionLabel={t('Localize')} busyKey="check-plan-localize" onClose={onClose} width="md"
      isDisabled={Boolean(why)} actionWhy={why} onAction={localize}
      lead={isDatabase
        ? t('The tables and option sets the plan uses are copied from the database the parameter is bound to into the plan, each saying where it came from. The plan reads them from itself from then on: the database read again, changed or gone changes nothing of them. No action changes: each names what it named.')
        : t('What the actions take from the migration schema is written into them: their rules and how their rows are found, and the option set mappings their rules go through, copied into the plan. The schema is then used by nothing, and the parameter can go.')}>
      {!plan ? <Empty>{t('Reading…')}</Empty> : plan.error ? <Empty>{plan.error}</Empty> : isDatabase ? (
        <>
          <KeyValue item={[
            ['Bound to', param.name || t('nothing')],
            ['Read', param.reading?.time ? t('{time}: {tables} tables, {choices} option sets', { time: timeShort(param.reading.time), tables: param.reading.readTableCount ?? 0, choices: param.reading.readChoiceCount ?? 0 }) : t('never')],
            ['Copied', t('{tables} tables, {choices} option sets: those the plan uses', { tables: used.tableList.length, choices: used.choiceList.length })],
            ['Local already', t('{tables} tables, {choices} option sets', { tables: localCount.tableCount, choices: localCount.choiceCount })],
          ]} />
          <Typography variant="body2" color="text.secondary">{used.tableList.join(', ')}</Typography>
          {scopeOfDatabase && (
            <FormControlLabel control={<Checkbox checked={isScopeTaken} onChange={(event) => setIsScopeTaken(event.target.checked)} />}
              label={t('Copy the scopes of the database it is narrowed by into the plan too')} />
          )}
          {localCount.tableCount + localCount.choiceCount > 0 && (
            <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
              <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{t('What is local is taken from the database the parameter is bound to again by Delocalize.')}</Typography>
              <ActionButton variant="outlined" busyKey="check-plan-delocalize" disabled={param.binding !== 'bound'} disabledWhy={t('It is bound to nothing that is there: what is local stays.')} onClick={delocalize}>Delocalize</ActionButton>
            </Stack>
          )}
        </>
      ) : (
        <KeyValue item={[
          ['Bound to', param?.name || t('nothing')],
          ['Actions taking their rules from it', String((plan.actionList ?? []).filter((action) => ['identify', 'column'].some((key) => action[key]?.from === 'table-map' && action[key]?.param === paramId)).length)],
        ]} />
      )}
    </FormDialog>
  );
});

// The actions pointed at another table of the parameter, or at another column of the table, wherever
// they name it: the one of the same name people read offered first
const CheckPlanRebind = observer(function CheckPlanRebind({ id, param, table, column, side, expected, reload, onClose }) {
  const isColumn = Boolean(column);
  const [optionList, setOptionList] = useState(null);
  const [to, setTo] = useState('');
  useEffect(() => {
    const load = isColumn
      ? store.call('check/plan/table/get', { id, param, table }).then((out) => (out.table?.columnList ?? []).map((one) => ({ value: one.logical, label: `${one.name || one.logical} (${one.logical}) · ${one.type ?? ''}`, name: one.name })))
      : store.call('check/plan/table/list', { id, param }).then((out) => (out.tableList ?? []).map((one) => ({ value: one.logical, label: `${one.name} (${one.logical})`, name: one.name })));
    load.then((list) => {
      // the one people read by the same name first: a thing renamed is one click away
      const sameName = list.find((one) => expected?.name && one.name === expected.name);
      setOptionList(sameName ? [sameName, ...list.filter((one) => one !== sameName)] : list);
      if (sameName) setTo(sameName.value);
    }).catch((error) => setOptionList({ error: error.message }));
  }, [id, param, table, isColumn, expected?.name]);
  const what = isColumn ? `${param}.${table}.${column}` : `${param}.${table}`;
  return (
    <FormDialog title={isColumn ? t('Another column for {what}', { what }) : t('Another table for {what}', { what })} actionLabel={t('Point the actions at it')} busyKey="check-plan-rebind" onClose={onClose}
      isDisabled={!to} actionWhy={t(isColumn ? 'Choose the column first.' : 'Choose the table first.')}
      lead={isColumn ? t('Every action on {table} naming {column} names the column chosen instead: its rules, its key, its conditions. What it expects is held against that column.', { table, column })
        : t('Every action reading {table} reads the table chosen instead; its columns are kept by their names and held against the new table.', { table })}
      onAction={() => dependRun('check-plan-rebind', () => store.call('check/plan/depend/rebind', { id, param, table, to, ...(isColumn ? { column } : {}), ...(side ? { side } : {}) }), 'Pointed at it.', reload)}>
      {expected && <KeyValue item={[['Expected', [expected.name, expected.type, expected.logical].filter(Boolean).join(' · ')]]} />}
      {!optionList ? <Empty>{t('Reading…')}</Empty> : optionList.error ? <Empty>{optionList.error}</Empty> : (
        <SelectField label={t(isColumn ? 'Column' : 'Table')} value={to} onChange={setTo} optionList={optionList} emptyLabel={t('choose one')} isSearchable />
      )}
    </FormDialog>
  );
});

function CheckPlanDependDrop({ id, param, table, column, side, count, reload, onClose }) {
  return (
    <FormDialog title={t('Drop the rules of {what}?', { what: `${param}.${table}.${column}` })} actionLabel={t('Drop them')} actionColor="error" busyKey="check-plan-depend-drop" onClose={onClose}
      lead={t('The rules naming the column in {count} actions are taken out: they were left out anyway, the column being gone. A key or a condition naming it is changed in its own form.', { count })}
      onAction={() => dependRun('check-plan-depend-drop', () => store.call('check/plan/depend/drop', { id, param, table, column, ...(side ? { side } : {}) }), 'Dropped.', reload)} />
  );
}

export const checkPlanDependDialogs = { 'check-plan-localize': CheckPlanLocalize, 'check-plan-rebind': CheckPlanRebind, 'check-plan-depend-drop': CheckPlanDependDrop };
