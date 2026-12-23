// A migration check plan made of the actions of others, step by step (doc/chk_impl_ui.md#a-plan-made-of-other-plans;
// doc/chk_impl.md#a-plan-made-of-other-plans): which actions, from any of the plans, in an order and under names of one's
// own; which databases they check there; then what will be made and its name. What would be made is asked of the backend
// (check/plan/compose with isPreview) whenever the actions or the databases change.
//
//   check-plan-compose  { planList?: [id] }     the questionnaire; the actions of these plans chosen to start with
//   check-plan-action-look  { plan, action, name }   one action of a plan read whole, nothing changed: over the questionnaire
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import CompareArrowsOutlined from '@mui/icons-material/CompareArrowsOutlined';
import LibraryAddOutlined from '@mui/icons-material/LibraryAddOutlined';
import NumbersOutlined from '@mui/icons-material/NumbersOutlined';
import { DetailDialog, ExampleMark, KeyValue, ResourceIcon, SelectField } from '@wwf971/react-comp-misc/mui';
import { StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { TreePick } from '@wwf971/react-comp-misc/mui/TreePick.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { ActionPart } from './CheckPlanDocument.jsx';
import { composeActionListOf, composeFolderWhy, composeItemListOf, paramShown, versionText } from './check-data.js';

const REVIEW_MAX = 12;

// one action read whole, as a plan read as a document shows it: its tables, how its rows are found, which are
// checked, every column rule
const CheckPlanActionLook = observer(function CheckPlanActionLook({ plan: planId, action: actionId, name, onClose }) {
  const [plan, setPlan] = useState(null);
  useEffect(() => {
    let isLive = true;
    store.call('check/plan/get', { id: planId }).then((data) => isLive && setPlan(data)).catch((error) => isLive && setPlan({ error: error.message }));
    return () => { isLive = false; };
  }, [planId]);
  const action = plan?.actionList?.find((one) => one.id === actionId);
  return (
    <DetailDialog title={name} onClose={onClose} width="lg" lead={plan && !plan.error ? t('An action of {plan}, {version}. Read only: it is changed in its own plan.', { plan: plan.name, version: versionText(plan.version, t) }) : t('Reading…')}>
      {plan?.error && <Alert severity="error">{plan.error}</Alert>}
      {plan && !plan.error && !action && <Alert severity="warning">{t('The plan does not hold this action any more.')}</Alert>}
      {action && <Box sx={{ flex: 1, minHeight: 0, overflow: 'auto', px: 0.5 }}><ActionPart plan={plan} action={action} /></Box>}
    </DetailDialog>
  );
});

const iconOf = (item) => (item.isFolder ? <ResourceIcon kind="check-plan" size={18} />
  : item.kind === 'row-count' ? <NumbersOutlined sx={{ fontSize: 15 }} /> : <CompareArrowsOutlined sx={{ fontSize: 15 }} />);

const CheckPlanCompose = observer(function CheckPlanCompose({ planList: planIdList = [], onClose }) {
  const [source, setSource] = useState(null);
  const [chosenList, setChosenList] = useState([]);
  const [look, setLook] = useState(null);
  // what the actions read, pointed elsewhere: { slot: database ('' : none yet) }
  const [bindingBy, setBindingBy] = useState({});
  const [preview, setPreview] = useState(null);
  const [name, setName] = useState('');
  useEffect(() => {
    let isLive = true;
    store.call('check/plan/compose/source').then((out) => {
      if (!isLive) return;
      const planList = store.listShown(out.planList);
      setSource({ planList });
      const first = planList.filter((one) => planIdList.includes(one.id));
      setChosenList(composeItemListOf(first).filter((one) => !one.isFolder).map((one) => ({ id: one.id })));
    }).catch((error) => isLive && setSource({ error: error.message, planList: [] }));
    return () => { isLive = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const itemList = useMemo(() => composeItemListOf(source?.planList ?? []), [source]);
  const itemById = useMemo(() => new Map(itemList.map((one) => [one.id, one])), [itemList]);
  // the data folder of the first chosen: an example's actions are never joined with others
  const folder = itemById.get(chosenList[0]?.id)?.partition ?? '';
  // what would be made, asked again once the choosing rests; the names say nothing of it
  const asked = JSON.stringify([chosenList.map((one) => one.id), bindingBy]);
  const bindingList = Object.entries(bindingBy).map(([slot, database]) => ({ slot, database: database || null }));
  useEffect(() => {
    if (!chosenList.length) { setPreview(null); return undefined; }
    let isLive = true;
    const timer = setTimeout(() => {
      store.call('check/plan/compose', { actionList: composeActionListOf(chosenList), bindingList, isPreview: true })
        .then((out) => isLive && setPreview({ ...out, asked })).catch((error) => isLive && setPreview({ error: error.message, asked }));
    }, 200);
    return () => { isLive = false; clearTimeout(timer); };
  }, [asked]); // eslint-disable-line react-hooks/exhaustive-deps
  const isFresh = preview?.asked === asked;
  const isSound = isFresh && !preview.error;
  const readingWhy = isFresh && preview.error ? preview.error : t('Reading…');
  const databaseOptionList = [{ value: '', label: t('none yet: chosen on the page of the plan') },
    ...store.listOfFolder(store.databaseList, folder || 'real').map((one) => ({ value: one.id, label: one.name }))];
  const nameOf = (one) => one.name || itemById.get(one.id)?.name || one.id;
  const planCount = new Set(chosenList.map((one) => itemById.get(one.id)?.parentId)).size;
  const make = () => store.run('check-plan-compose', async () => {
    const out = await store.call('check/plan/compose', { actionList: composeActionListOf(chosenList), bindingList, name: name.trim() });
    await store.refresh();
    store.dialogClose();
    store.go(`/check/plan/${out.id}`);
    return out;
  }, (out) => t('Made {name}, with {count} actions', { name: out?.name ?? '', count: chosenList.length }));
  const stepList = [
    { id: 'actions', label: t('Check actions'), title: t('Which check actions, and in what order?'), isReady: chosenList.length > 0 && !(isFresh && preview.error),
      why: chosenList.length ? preview?.error : t('Tick one action at least.'),
      lead: t('Every action is copied into the new plan with all it needs; the plans they come from stay as they are. The ⓘ of an action shows what it checks. On the right they stand in the order they will run: drag them, and rename one with its pencil.'),
      body: (
        <Stack spacing={1.25}>
          {source?.error && <Alert severity="error">{source.error}</Alert>}
          <TreePick key={source ? 'read' : 'reading'} itemList={itemList} chosenList={chosenList} onChange={setChosenList} height={430} isRenamable titleSource="The plans and their actions" titleChosen="In the new plan"
            emptySource={source ? 'There is no migration check plan to take actions from yet.' : 'Reading…'} emptyChosen="No action yet: tick some on the left." searchPlaceholder="Find an action: a name, a table"
            foldedIdListStart={itemList.filter((one) => one.isFolder && itemList.length > 24 && !planIdList.includes(one.id.slice('plan:'.length))).map((one) => one.id)}
            iconOf={iconOf} badgeOf={(item) => (item.isFolder && item.isExample ? <ExampleMark /> : null)}
            textOf={(item) => (item.isFolder ? t('{count} check actions', { count: item.count }) : item.isDisabled ? t('switched off') : item.isNamed ? item.tableText : '')}
            chosenTextOf={(item) => itemById.get(item.parentId)?.name ?? ''}
            whyNotOf={(item) => (item.isFolder ? '' : composeFolderWhy(item.partition, folder, t))}
            onLook={(item) => setLook({ plan: item.plan, action: item.action, name: nameOf(chosenList.find((one) => one.id === item.id) ?? item) })} />
          {/* one line, there in every state, so nothing moves */}
          <Typography variant="body2" color={isFresh && preview.error ? 'error.main' : 'text.secondary'} sx={{ minHeight: 20 }}>
            {isFresh && preview.error ? preview.error : chosenList.length ? t('Actions: {count} · plans they come from: {plans}', { count: chosenList.length, plans: planCount }) : ''}
          </Typography>
        </Stack>
      ) },
    { id: 'databases', label: t('Databases'), title: t('Which databases does the new plan check?'), isReady: isSound, why: readingWhy,
      lead: t('As in the plans the actions come from, to start with. Point one at another database to check the same there; two pointed at one database become one.'),
      body: (
        <Stack spacing={2}>
          {isFresh && preview.error && <Alert severity="error">{preview.error}</Alert>}
          {(preview?.databaseList ?? []).map((one) => (
            <Box key={one.slot} sx={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 2, alignItems: 'center' }}>
              <Box sx={{ minWidth: 0 }}>
                <Typography variant="subtitle2" noWrap>{t(one.role === 'source' ? 'Source: {name}' : 'Target: {name}', { name: one.databaseName || t('bound to nothing') })}</Typography>
                <Typography variant="body2" color="text.secondary">{t('{count} actions, of {plans}', { count: one.actionCount, plans: one.planList.join(', ') })}</Typography>
              </Box>
              <SelectField label={t('In the new plan')} value={bindingBy[one.slot] ?? one.database ?? ''} optionList={databaseOptionList}
                onChange={(value) => setBindingBy((before) => ({ ...before, [one.slot]: value }))} />
            </Box>
          ))}
          {!preview && <Typography variant="body2" color="text.secondary">{t('Reading…')}</Typography>}
        </Stack>
      ) },
    { id: 'review', label: t('Review'), title: t('Make this plan?'), isReady: isSound, why: readingWhy,
      lead: t('A plan like any other, changed and run on its own page. It follows none of the plans its actions come from.'),
      body: (
        <Stack spacing={2}>
          <TextField label={t('Name')} value={name} onChange={(event) => setName(event.target.value)} placeholder={preview?.nameDefault ?? ''} slotProps={{ inputLabel: { shrink: true } }}
            helperText={preview?.nameDefault ? t('Left empty: {name}', { name: preview.nameDefault }) : ' '} />
          <KeyValue item={[
            ['Databases', [...new Map((preview?.databaseList ?? []).map((one) => [one.param, `${paramShown(one.param, t)}: ${one.boundName || t('bound to nothing')}`])).values()].join(' · ')],
            ['Actions, in this order', (
              <Box key="actions">
                {chosenList.slice(0, REVIEW_MAX).map((one, index) => (
                  <Typography key={one.id} variant="body2" noWrap>{index + 1}. {nameOf(one)} <Box component="span" sx={{ color: 'text.secondary' }}>· {itemById.get(itemById.get(one.id)?.parentId)?.name ?? ''}</Box></Typography>
                ))}
                {chosenList.length > REVIEW_MAX && <Typography variant="body2" color="text.secondary">{t('and {count} more', { count: chosenList.length - REVIEW_MAX })}</Typography>}
              </Box>)],
            ['Tables', isSound ? t('{count} tables, {maps} option set mappings', { count: preview.tableCount, maps: preview.choiceMapCount }) : ''],
          ]} />
          {(preview?.noteList ?? []).length > 0 && (
            <Alert severity="info">
              {t('To know before it is made:')}
              {preview.noteList.map((one) => <Box key={one} sx={{ fontSize: 12.5, mt: 0.5 }}>・{one}</Box>)}
            </Alert>
          )}
        </Stack>
      ) },
  ];
  return (
    <>
      <StepDialog title={t('New migration check plan from existing plans')} stepList={stepList} finishLabel={t('Make the plan')} finishIcon={<LibraryAddOutlined />} busyKey="check-plan-compose" onFinish={make} onClose={onClose} width="lg" />
      {look && <CheckPlanActionLook {...look} onClose={() => setLook(null)} />}
    </>
  );
});

export const checkPlanComposeDialogs = { 'check-plan-compose': CheckPlanCompose };
