// An execution derived from another, made step by step (doc/chk_impl_ui.md#an-execution-derived;
// doc/chk_impl.md#a-derived-execution): which rows are checked again (outcomes, several at once), by
// which actions, then what will be made and its name. Every answer asks what would be made
// (check/exec/derive with isPreview), so each step says what the execution will hold.
//
//   <CheckExecDerive id name onClose />     the dialog check-exec-derive, of an execution
import { useEffect, useMemo, useState } from 'react';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import CallSplitOutlined from '@mui/icons-material/CallSplitOutlined';
import { FilterChipSet, KeyValue } from '@wwf971/react-comp-misc/mui';
import { NameTickList } from '@wwf971/react-comp-misc/mui/NameTickList.jsx';
import { StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { OUTCOME_COLOR, OUTCOME_LABEL, OUTCOME_LIST, OUTCOME_PROBLEM_LIST, OUTCOME_SHORT, OUTCOME_WHAT, outcomeListText, planFromText } from './check-data.js';

// why an action has nothing to check again, from what the preview says of it
function nothingWhy(action, outcomeList) {
  if (action.kind === 'row-count') return action.state === 'done' ? t('its two tables held as many rows') : t('it counted nothing yet');
  return action.batchDone ? t('none of the rows it checked is {outcomes}', { outcomes: outcomeListText(outcomeList, t) }) : t('it checked nothing yet');
}

// the name a derived execution takes when none is given, as the backend gives it (a name is data, never
// translated): after the first it was derived from, numbered when the name is taken
export function derivedNameOf(name, takenList = []) {
  const base = `${String(name ?? '').replace(/ \(derived\)( \d+)?$/, '')} (derived)`;
  const taken = new Set(takenList);
  if (!taken.has(base)) return base;
  let count = 2;
  while (taken.has(`${base} ${count}`)) count += 1;
  return `${base} ${count}`;
}

export function CheckExecDerive({ id, name, onClose }) {
  const [exec, setExec] = useState(null);
  // the outcomes chosen ([]: every one); at first those that are a problem and were found
  const [outcomeList, setOutcomeList] = useState(null);
  const [preview, setPreview] = useState(null);
  const [actionIdList, setActionIdList] = useState([]);
  const [newName, setNewName] = useState('');
  useEffect(() => {
    store.call('check/exec/get', { id }).then((data) => {
      setExec(data);
      const found = OUTCOME_PROBLEM_LIST.filter((one) => data.count?.[one]);
      setOutcomeList(found.length ? found : [...OUTCOME_PROBLEM_LIST]);
    }).catch((error) => setExec({ error: error.message }));
  }, [id]);
  const outcomeAsked = useMemo(() => (outcomeList?.length ? outcomeList : OUTCOME_LIST), [outcomeList]);
  // each choice of rows: what would be made, asked again; every action that holds some starts ticked
  useEffect(() => {
    if (!outcomeList) return undefined;
    let isLive = true;
    store.call('check/exec/derive', { id, outcomeList: outcomeAsked, isPreview: true }).then((data) => {
      if (!isLive) return;
      setPreview(data);
      setActionIdList(data.actionList.filter((one) => one.isPossible).map((one) => one.id));
    }).catch((error) => isLive && setPreview({ error: error.message }));
    return () => { isLive = false; };
  }, [id, outcomeAsked]); // eslint-disable-line react-hooks/exhaustive-deps
  const actionList = preview?.actionList ?? [];
  const tickedList = actionList.filter((one) => actionIdList.includes(one.id));
  const rowCount = tickedList.reduce((sum, one) => sum + (one.rowCount ?? 0), 0);
  const countAgain = tickedList.filter((one) => one.kind === 'row-count').length;
  const make = () => store.run('check-exec-derive', async () => {
    const made = await store.call('check/exec/derive', { id, outcomeList: outcomeAsked, actionList: actionIdList, name: newName.trim() });
    store.dialogClose();
    await store.refresh();
    store.go(`/check/exec/${made.id}`);
    return made;
  }, (made) => t('Made {name}: the rows it checks again are those {parent} found', { name: made?.name ?? '', parent: name }));
  const count = exec?.count ?? {};
  const nameDefault = derivedNameOf(name, store.checkExecList.map((one) => one.name));
  const isReadable = preview && !preview.error;
  const stepList = [
    { id: 'rows', label: t('The rows'), title: t('Which rows should be checked again?'), isReady: Boolean(isReadable && preview.actionCount),
      why: preview?.error ? preview.error : t('None of its actions found a row of these outcomes, nor a count that differed.'),
      lead: t('The rows of the outcomes chosen, gathered across the batches of each action into a set of rows per action: the batches are gone, and the new execution cuts its own. Several outcomes may be chosen; none chosen is every row checked.'),
      body: (
        <Stack spacing={1.5}>
          {exec?.error && <Alert severity="error">{exec.error}</Alert>}
          {exec && !exec.error && exec.state !== 'complete' && <Alert severity="info" sx={{ py: 0 }}>{t('It is not complete: the rows of the batches it did so far.')}</Alert>}
          {exec && !exec.error && (
            <FilterChipSet label="Rows checked again" chosenList={outcomeList ?? []} onChange={setOutcomeList} allLabel="Every row checked" allCount={count.checked ?? 0}
              itemList={OUTCOME_LIST.map((one) => ({ id: one, label: OUTCOME_SHORT[one], count: count[one] ?? 0, color: OUTCOME_COLOR[one], hint: `${t(OUTCOME_LABEL[one])}: ${t(OUTCOME_WHAT[one])}` }))} />
          )}
          {/* what it gives: one line, there in every state */}
          <Typography variant="body2" color={isReadable && !preview.actionCount ? 'warning.main' : 'text.secondary'} sx={{ minHeight: 20 }}>
            {!isReadable ? t('Reading…') : t('{rows} rows to check again, in {count} actions', { rows: preview.rowCount, count: preview.actionCount })}
          </Typography>
        </Stack>
      ) },
    { id: 'actions', label: t('Check actions'), title: t('By which actions?'), isReady: tickedList.length > 0, why: t('Tick one action at least.'),
      lead: t('Every action holding such rows starts ticked, and reads the set of them. A row count whose counts differed counts its two tables again, as it is: it has no rows to narrow to. The others have nothing to check again.'),
      body: (
        <NameTickList height={340} valueList={actionIdList} onChange={setActionIdList} placeholder="Find an action" empty="It has no action."
          countText={(ticked, total) => t('{ticked} of {total} actions ticked: {rows} rows', { ticked, total, rows: rowCount })}
          itemList={actionList.map((one) => ({ id: one.id, name: one.name, sub: `${one.source?.table ?? ''} → ${one.target?.table ?? ''}`, isDisabled: !one.isPossible,
            note: !one.isPossible ? nothingWhy(one, outcomeAsked) : one.kind === 'row-count' ? t('counted again') : one.rowCount === 1 ? t('1 row') : t('{count} rows', { count: one.rowCount }) }))} />
      ) },
    { id: 'review', label: t('Review'), title: t('Make this execution?'), isReady: true,
      lead: t('An execution like any other, run when you choose. It runs the plan {name} froze, narrowed to these rows, says it was derived from {name}, and follows none of it.', { name }),
      body: (
        <Stack spacing={2}>
          <KeyValue item={[
            ['Derived from the execution', name],
            ['The plan', planFromText(preview?.from, t)],
            ['Rows checked again', outcomeList?.length ? t('the {outcomes} rows', { outcomes: outcomeListText(outcomeAsked, t) }) : t('every row checked')],
            ['Check actions', countAgain ? t('{count} actions: {rows} rows, {again} counted again', { count: tickedList.length, rows: rowCount, again: countAgain }) : t('{count} actions: {rows} rows', { count: tickedList.length, rows: rowCount })],
          ]} />
          <TextField label={t('Name')} value={newName} onChange={(event) => setNewName(event.target.value)} placeholder={nameDefault} slotProps={{ inputLabel: { shrink: true } }}
            helperText={t('Left empty: {name}', { name: nameDefault })} />
        </Stack>
      ) },
  ];
  return <StepDialog title={t('Derive an execution of {name}', { name })} stepList={stepList} finishLabel={t('Make the execution')} finishIcon={<CallSplitOutlined />} busyKey="check-exec-derive" onFinish={make} onClose={onClose} />;
}
