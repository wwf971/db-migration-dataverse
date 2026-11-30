// The card of a line in the scenes of a plan (chk_impl_ui.md#the-card-of-a-line): how the column the
// line leaves from is compared, set with the fields of the form of the action (RuleFields). What is set
// goes into the draft of the scene, as the rule the line holds (its data, rule); the cell of the column
// follows it (actionDraftReact), and the label of the line says it. Save of the scene writes it.
//
//   the column of the target     the end of the line moves to it
//   Not compared                 the line ends at 廃棄 where the view draws it; elsewhere it is taken away
//   Take the line away           the column is compared no more (no rule), or, from 廃棄, has no rule
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { ThemeProvider } from '@mui/material/styles';
import LinkOffOutlined from '@mui/icons-material/LinkOffOutlined';
import { ABANDON_ID, SOURCE_ID, isAbandonId, TARGET_ID, WAY_IGNORE, WAY_NONE, columnHandleOf, lineColumnOf, ruleOfLine, ruleOfWay } from '../graph/check-plan-scene-edit.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { RuleFields, ruleClean } from './CheckPlanDialog.jsx';

// the edit card stands over the page (z-index 1500): what its fields open (a menu, a tooltip) stands over it
// (a theme of CSS variables reads its vars: both are raised)
const POPUP_Z_INDEX = { modal: 1600, tooltip: 1700 };
const popupAbove = (outer) => ({ ...outer, zIndex: { ...outer.zIndex, ...POPUP_Z_INDEX }, ...(outer.vars ? { vars: { ...outer.vars, zIndex: { ...outer.vars.zIndex, ...POPUP_Z_INDEX } } } : {}) });

// the tables and option sets of an action, read once per version of the plan
const detailByKey = new Map();
const detailRead = (plan, actionId) => {
  const key = `${plan.id}:${actionId}:${JSON.stringify(plan.versionByKey ?? null)}`;
  if (!detailByKey.has(key)) detailByKey.set(key, store.call('check/plan/action/get', { id: plan.id, action: actionId }).catch((error) => { detailByKey.delete(key); throw error; }));
  return detailByKey.get(key);
};

export const CheckRuleCard = observer(function CheckRuleCard({ plan, action, column: columnId, connectionId, editor }) {
  const [detail, setDetail] = useState(null);
  useEffect(() => {
    let isCurrent = true;
    detailRead(plan, action.id).then((out) => { if (isCurrent) setDetail(out); }).catch((error) => { if (isCurrent) setDetail({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [plan, action.id]);
  const editStore = editor.store;
  const line = editStore.connectionGet(connectionId);
  const cell = (editStore.nodeGet(SOURCE_ID)?.data?.columns ?? []).find((one) => one.id === columnId);
  const at = line ? lineColumnOf(line) : null;
  const [isTargetStepShown, setIsTargetStepShown] = useState(() => Boolean(line?.data?.rule?.targetStepList?.length));
  // a way of comparing chosen while the target has no column of the same name: held here until one is chosen
  const [pending, setPending] = useState(null);
  if (!detail) return <Typography variant="body2" color="text.secondary" sx={{ p: 1.5 }}>{t('Reading…')}</Typography>;
  if (detail.error) return <Alert severity="error" sx={{ m: 1.5 }}>{detail.error}</Alert>;
  if (!line || !cell || !at) return <Typography variant="body2" color="text.secondary" sx={{ p: 1.5 }}>{t('The line is not there any more.')}</Typography>;
  const way = cell.compare ?? WAY_NONE;
  const target = at.end === TARGET_ID ? String(at.handleId).slice(2) : undefined;
  // the rule as written in the action, which a way of its row keeps (the steps of a pipeline, a map)
  const isRuleOwn = action.column?.from !== 'table-map';
  const before = ((isRuleOwn ? detail.action?.column?.columnList : detail.resolved?.ruleList) ?? []).find((one) => one.source === columnId);
  const note = cell.note ? { note: cell.note } : {};
  // the rule the line holds while its cell says the same; else the one its cell says
  const ruleDrawn = { ...(ruleOfLine(line, cell, plan)
    ?? (way === WAY_IGNORE ? { source: columnId, compare: 'ignore', ...(cell.reason ? { reason: cell.reason } : {}) }
      : way === WAY_NONE ? { source: columnId, compare: '' }
        : ruleOfWay(way, columnId, target, before))), ...note, source: columnId, ...(target ? { target } : {}) };
  const rule = pending ?? ruleDrawn;
  const sourceColumn = (detail.table.source?.columnList ?? []).find((one) => one.logical === columnId) ?? null;
  const isAbandonDrawn = Boolean(editStore.nodeGet(ABANDON_ID));
  const ruleSet = (next, { isTyped = false } = {}) => {
    const written = ruleClean({ ...next, source: columnId }, { isTargetStepShown });
    if (written.compare && written.compare !== 'ignore' && !written.target) { setPending({ ...next, source: columnId }); return; }
    setPending(null);
    editor.change(() => {
      if (written.compare !== 'ignore' && written.target && written.target !== target) editStore.connectionEndpointSet(connectionId, 'target', { nodeId: TARGET_ID, handleId: columnHandleOf(written.target) });
      editStore.connectionDataSet(connectionId, 'rule', written, { groupKey: isTyped ? `rule:${connectionId}` : null });
    });
  };
  const lineRemove = () => editor.change(() => editStore.connectionRemove(connectionId));
  return (
    <ThemeProvider theme={popupAbove}>
    <Stack spacing={1.5} sx={{ pt: 1, pb: 0.5, fontSize: 14 }}>
      <Typography variant="caption" color="text.secondary">
        {`${detail.table.source?.logical ?? sideOf(action, 'source').table}.${columnId}`}{target ? ` → ${detail.table.target?.logical ?? sideOf(action, 'target').table}.${target}` : isAbandonId(at.end) ? ` → ${t('Not compared')}` : ''}
      </Typography>
      {pending && <Alert severity="info" sx={{ py: 0 }}>{t('Choose the column of the target it is held against: the line is drawn to it.')}</Alert>}
      <RuleFields plan={plan} detail={detail} row={{ rule, sourceColumn, isImplicit: way === WAY_NONE }} rule={rule} onRuleChange={ruleSet} isCompact
        isTargetStepShown={isTargetStepShown} onTargetStepShow={() => setIsTargetStepShown(true)} />
      {!isAbandonDrawn && rule.compare !== 'ignore' && <Typography variant="caption" color="text.secondary">{t('Not compared takes the line away here: the view And what is not draws it to 廃棄.')}</Typography>}
      <Box>
        <Button size="small" color="error" startIcon={<LinkOffOutlined />} onClick={lineRemove}>{t('Take the line away')}</Button>
      </Box>
    </Stack>
    </ThemeProvider>
  );
});

// the card as the scenes provider asks for it (act.ruleCard): one per line
export const ruleCardOf = (param) => <CheckRuleCard key={param.connectionId} {...param} />;
