// One row of an action whole, in a large dialog (doc/chk_impl_ui.md#a-row-whole): opened by a click on a group of
// the rows side by side, or on a row of the list. The row of the source and the row of the target it was held
// against, every column of each table, drawn transposed with the shared PairedTables (a row of each table per
// column, a line per pair of columns labelled by how it is compared: view/check-row.js); of an ambiguous row, the
// row of the target shown is chosen among those it found, each saying what it would be. What the run recorded is
// said beside how the row judges now; what could not be read now is said, the line shown as recorded.
//
//   <CheckRowDialog rowRead rowId outcome? onClose />
//     rowRead(rowId)   the row whole (check/exec/row, check/report/row)
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { DetailDialog, KeyValue } from '@wwf971/react-comp-misc/mui';
import { language, t } from '../i18n.js';
import { PairedTables } from '../shared/PairedTables.jsx';
import { NOT_JUDGED_CAUSE_LABEL, OUTCOME_COLOR, OUTCOME_LABEL } from './check-data.js';
import { SidewaysScroll } from '@wwf971/react-comp-misc/mui/SidewaysScroll.jsx';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
import { diffWhyText } from './check-pipeline.js';
import { candidateSaidOf, rowNowColor, rowNowText, rowReadWhyText, rowWholeTablesOf, rowWholeTarget, stepPairDiagram, stepPairListOf } from './check-row.js';

// the widest drawing of a column compared through steps still drawn whole
const STEP_FIT_WIDTH = 1700;
const STEP_PAIR_STATE = { differ: { mark: '≠', color: 'error.main', label: 'Not the same' }, 'not-judged': { mark: '?', color: 'warning.main', label: 'Not judged' },
  same: { mark: '＝', color: 'success.main', label: 'Same' }, unknown: { mark: '–', color: 'text.disabled', label: 'Not known: the run recorded nothing of it' } };

// the rows of the target an ambiguous row found: one chosen to be shown at the right, each saying what it would be
const CandidateChoice = observer(function CandidateChoice({ whole, chosenId, onChoose }) {
  const list = whole.targetList ?? [];
  const shown = rowWholeTarget(whole, chosenId);
  const more = (whole.targetCount ?? list.length) - list.length;
  return (
    <Stack spacing={0.75} sx={{ flex: 'none' }}>
      <Typography variant="body2" color="text.secondary">{t('Its key found {count} rows of the target. The one shown at the right:', { count: whole.targetCount ?? list.length })}</Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
        {list.map((one) => {
          const said = candidateSaidOf(one, t);
          const isChosen = shown?.id === one.id;
          return (
            <Chip key={one.id} size="small" clickable aria-pressed={isChosen} onClick={() => onChoose(one.id)} variant={isChosen ? 'filled' : 'outlined'}
              sx={{ height: 26, borderColor: isChosen ? 'text.primary' : 'divider', bgcolor: isChosen ? 'action.selected' : 'transparent' }}
              label={(
                <Box component="span" sx={{ display: 'inline-flex', gap: 0.75, alignItems: 'baseline' }}>
                  <span>{one.id.slice(0, 8)}</span>
                  <Box component="span" sx={{ color: said.tone ?? 'text.secondary' }}>{said.text}</Box>
                </Box>
              )} />
          );
        })}
        {more > 0 && <Typography variant="caption" color="text.secondary" sx={{ alignSelf: 'center' }}>{t('{count} more rows of the target have the values of its key', { count: more })}</Typography>}
      </Box>
    </Stack>
  );
});

// The columns compared through steps, as they were judged: one chosen among them (those that are not the same first), its
// comparisons drawn with every value of the row on its line, down to the answer
const StepPairs = observer(function StepPairs({ whole, chosenId, pairId, onChoose }) {
  const list = stepPairListOf(whole, chosenId);
  const shown = list.find((one) => one.pair.id === pairId) ?? list[0];
  const diagram = shown ? stepPairDiagram(whole, shown, t) : null;
  if (!shown) return null;
  const width = diagram ? diagram.nodes.reduce((right, node) => Math.max(right, node.position.x + (node.size?.width ?? 90)), 0) : 0;
  return (
    <Stack spacing={0.75} sx={{ flex: 'none' }}>
      <Typography variant="subtitle2">{t('Compared through steps: how each was judged')}</Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
        {list.map(({ pair, judge, name }) => {
          const said = STEP_PAIR_STATE[judge.state] ?? STEP_PAIR_STATE.unknown;
          const isChosen = pair.id === shown.pair.id;
          return <Chip key={pair.id} size="small" clickable aria-pressed={isChosen} onClick={() => onChoose(pair.id)} variant={isChosen ? 'filled' : 'outlined'} title={judge.state === 'differ' ? diffWhyText(judge, t) : judge.reason || t(said.label)}
            sx={{ height: 26, borderColor: isChosen ? 'text.primary' : 'divider', bgcolor: isChosen ? 'action.selected' : 'transparent' }}
            label={<Box component="span" sx={{ display: 'inline-flex', gap: 0.75 }}><Box component="span" sx={{ color: said.color, fontWeight: 700 }}>{said.mark}</Box>{name}</Box>} />;
        })}
      </Box>
      {diagram ? (
        <SidewaysScroll isOff={width <= STEP_FIT_WIDTH} sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, bgcolor: 'background.default' }} scrollSx={{ px: 1.5, py: 1.25, minHeight: 92 }}>
          <DiagramStill key={`${shown.pair.id}:${chosenId}:${language.code}`} diagram={diagram} padding={2} isFit={width <= STEP_FIT_WIDTH} />
        </SidewaysScroll>
      ) : <Typography variant="body2" color="text.secondary">{t('What the run recorded of the row does not say how each comparison went: the rows read again would.')}</Typography>}
    </Stack>
  );
});

export const CheckRowDialog = observer(function CheckRowDialog({ rowRead, rowId, title, onClose }) {
  const [whole, setWhole] = useState(null);
  const [chosenId, setChosenId] = useState(null);
  // the pair compared through steps that is drawn: chosen by its chip, or by its line in the tables
  const [pairId, setPairId] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let isCurrent = true;
    setWhole(null);
    const timer = setTimeout(() => {
      if (isCurrent) setWhole({ error: t('Reading the row timed out. Check your connection or proxy and try again.') });
    }, 12000);
    rowRead(rowId)
      .then((one) => { clearTimeout(timer); if (isCurrent) setWhole(one); })
      .catch((error) => { clearTimeout(timer); if (isCurrent) setWhole({ error: error.message }); });
    return () => { isCurrent = false; clearTimeout(timer); };
  }, [rowId, attempt]); // eslint-disable-line react-hooks/exhaustive-deps
  const row = whole?.row;
  const tables = whole && !whole.error ? rowWholeTablesOf(whole, chosenId, t) : null;
  const target = whole && !whole.error ? rowWholeTarget(whole, chosenId) : null;
  const cause = row?.outcome === 'failed' && row.cause ? t(NOT_JUDGED_CAUSE_LABEL[row.cause] ?? row.cause) : '';
  return (
    <DetailDialog isLarge title={title ? `${title}: ${t('a row whole')}` : t('A row whole')} onClose={onClose}>
      {!whole && <Typography variant="body2" color="text.secondary">{t('Reading the row…')}</Typography>}
      {whole?.error && <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => setAttempt((n) => n + 1)}>{t('Retry')}</Button>}>{whole.error}</Alert>}
      {row && (
        <>
          <Box sx={{ flex: 'none' }}>
            <KeyValue item={[
              ['Row of the source', row.id],
              ['When it was checked', <Box key="o" component="span" sx={{ color: OUTCOME_COLOR[row.outcome] }}>{t(OUTCOME_LABEL[row.outcome] ?? row.outcome)}{cause ? ` · ${cause}` : ''}</Box>],
              whole.isRead && ['Judged again now', <Box key="n" component="span" sx={{ color: rowNowColor(whole) }}>{rowNowText(whole, t)}</Box>],
              target && ['Row of the target shown', target.id],
              row.batch !== undefined && ['Batch', String(row.batch + 1)],
            ]} />
          </Box>
          {whole.isChanged && <Alert severity="warning" sx={{ flex: 'none' }}>{t('The row judges otherwise now than when it was checked: the databases changed since.')}</Alert>}
          {!whole.isRead && (
            <Alert severity="info" sx={{ flex: 'none' }}>
              {rowReadWhyText(whole, t)}
              {whole.readWhy && whole.readWhy !== 'a report read from a file reaches no database: what its run recorded of the row is shown' && <Box sx={{ mt: 0.5, fontSize: 12.5, color: 'text.secondary' }}>{whole.readWhy}</Box>}
            </Alert>
          )}
          {whole.readNote && <Alert severity="info" sx={{ flex: 'none' }}>{t('Only the columns the action reads could be read now.')}<Box sx={{ mt: 0.5, fontSize: 12.5, color: 'text.secondary' }}>{whole.readNote}</Box></Alert>}
          {row.outcome === 'ambiguous' && <CandidateChoice whole={whole} chosenId={chosenId} onChoose={setChosenId} />}
          <StepPairs whole={whole} chosenId={chosenId} pairId={pairId} onChoose={setPairId} />
          <Typography variant="caption" color="text.secondary" sx={{ flex: 'none' }}>
            {t('Each pair of columns joined by a line, labelled by how it is compared; the thick amber line is how the row is found. Red: not the same (what a value became after its steps under it). Amber: not judged. Dimmed: not compared.')}
          </Typography>
          <Box sx={{ flex: 'none' }}><PairedTables {...tables} chosenId={pairId ? `pair:${pairId}` : undefined} onGroupClick={(group) => { const id = String(group.id).replace(/^pair:/, ''); if (stepPairListOf(whole, chosenId).some((one) => one.pair.id === id)) setPairId(id); }} /></Box>
        </>
      )}
    </DetailDialog>
  );
});
