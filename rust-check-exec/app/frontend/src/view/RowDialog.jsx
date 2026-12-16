// One row that is not the same, whole (doc/chk_impl_exec_tool.md#the-window; doc/chk_impl_ui.md#a-row-whole):
// opened by a click on a row of the list, or on a group of the rows side by side. Which row of the source, what
// the run recorded of it and how it judges now (run/row: read again through the connections of the run;
// examine/row: as recorded, a folder reaching no database), why it could not be judged; then the row of the
// source and the row of the target it was held against, every column, drawn transposed with the app's
// PairedTables (a row of each table per column, a line per pair labelled by how it is compared: view/sides.js).
// Of an ambiguous row, the row of the target shown is chosen among those it found.
import { useEffect, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Typography from '@mui/material/Typography';
import { observer } from 'mobx-react-lite';
import { DetailDialog } from '@wwf971/react-comp-misc/mui';
import { PairedTables } from '@dmt-shared/PairedTables.jsx';
import { said, t } from '../i18n.js';
import { rowWholeRead, store } from '../store.js';
import { candidateSaidOf, rowNowColor, rowNowText, rowWholeTablesOf, rowWholeTarget } from './sides.js';
import { OUTCOME_BY_ID, notJudgedSaid } from './words.js';

// what the core says when a folder examined reaches no database (rust-common/check row.rs WHY_EXAMINED)
const WHY_EXAMINED = 'a folder examined reaches no database: what its run recorded of the row is shown';

const Line = observer(function Line({ label, children }) {
  if (children === undefined || children === null || children === '' || children === false) return null;
  return (
    <Box sx={{ display: 'contents' }}>
      <Typography color="text.secondary" sx={{ fontSize: 13 }}>{t(label)}</Typography>
      <Typography component="div" sx={{ fontSize: 13, overflowWrap: 'anywhere', userSelect: 'text' }}>{children}</Typography>
    </Box>
  );
});

// the rows of the target an ambiguous row found: one chosen to be shown at the right, each saying what it would be
const CandidateChoice = observer(function CandidateChoice({ whole, chosenId, onChoose }) {
  const list = whole.targetList ?? [];
  const shown = rowWholeTarget(whole, chosenId);
  const more = (whole.targetCount ?? list.length) - list.length;
  return (
    <Box sx={{ flex: 'none', display: 'flex', flexDirection: 'column', gap: 0.75 }}>
      <Typography color="text.secondary" sx={{ fontSize: 13 }}>{t('Its key found {count} rows of the target. The one shown at the right:', { count: whole.targetCount ?? list.length })}</Typography>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
        {list.map((one) => {
          const candidate = candidateSaidOf(one);
          const isChosen = shown?.id === one.id;
          return (
            <Chip key={one.id} size="small" clickable aria-pressed={isChosen} onClick={() => onChoose(one.id)} variant={isChosen ? 'filled' : 'outlined'}
              sx={{ height: 26, borderColor: isChosen ? 'text.primary' : 'divider', bgcolor: isChosen ? 'action.selected' : 'transparent' }}
              label={(
                <Box component="span" sx={{ display: 'inline-flex', gap: 0.75, alignItems: 'baseline' }}>
                  <span>{one.id.slice(0, 8)}</span>
                  <Box component="span" sx={{ color: candidate.tone ?? 'text.secondary' }}>{candidate.text}</Box>
                </Box>
              )} />
          );
        })}
        {more > 0 && <Typography color="text.secondary" sx={{ fontSize: 12, alignSelf: 'center' }}>{t('{count} more rows of the target have the values of its key', { count: more })}</Typography>}
      </Box>
    </Box>
  );
});

export const RowDialog = observer(function RowDialog({ row: asked, action }) {
  const [whole, setWhole] = useState(null);
  const [chosenId, setChosenId] = useState(null);
  useEffect(() => {
    let isLive = true;
    setWhole(null);
    rowWholeRead(action.order, asked.id).then((one) => { if (isLive) setWhole(one); }).catch((error) => { if (isLive) setWhole({ error: error.message }); });
    return () => { isLive = false; };
  }, [action.order, asked.id]);
  const row = whole?.row ?? asked;
  const outcome = OUTCOME_BY_ID[row.outcome];
  const isWhole = whole && !whole.error;
  const target = isWhole ? rowWholeTarget(whole, chosenId) : null;
  return (
    <DetailDialog isLarge onClose={() => store.dialogClose()}
      title={<Box component="span">{outcome ? <Box component="span" sx={{ color: outcome.color }}>{t(outcome.label)}</Box> : null}{outcome ? ' · ' : ''}{action.name}</Box>}>
      <Box sx={{ flex: 'none', display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', columnGap: 2, rowGap: 0.5 }}>
        <Line label="Source row id">{row.id}</Line>
        <Line label="Target row shown">{target?.id}</Line>
        <Line label="Key it was looked for with">{row.key}</Line>
        <Line label="Why it was not judged">{row.outcome === 'failed' ? notJudgedSaid(row, action) : ''}</Line>
        <Line label="Judged again now">{isWhole && whole.isRead ? <Box component="span" sx={{ color: rowNowColor(whole) }}>{rowNowText(whole)}</Box> : ''}</Line>
      </Box>
      {!whole && <Typography color="text.secondary" sx={{ fontSize: 13 }}>{t('Reading the row…')}</Typography>}
      {whole?.error && <Alert severity="error" sx={{ flex: 'none' }}>{said(whole.error)}</Alert>}
      {isWhole && (
        <>
          {whole.isChanged && <Alert severity="warning" sx={{ flex: 'none' }}>{t('The row judges otherwise now than when it was checked: the databases changed since.')}</Alert>}
          {!whole.isRead && (
            <Alert severity="info" sx={{ flex: 'none' }}>
              {whole.readWhy === WHY_EXAMINED ? t('A folder examined reaches no database: what its run recorded of the row is shown.') : t('The rows could not be read now: what the run recorded of the row is shown.')}
              {whole.readWhy && whole.readWhy !== WHY_EXAMINED && <Box sx={{ mt: 0.5, fontSize: 12.5, color: 'text.secondary' }}>{whole.readWhy}</Box>}
            </Alert>
          )}
          {whole.readNote && <Alert severity="info" sx={{ flex: 'none' }}>{t('Only the columns the action reads could be read now.')}<Box sx={{ mt: 0.5, fontSize: 12.5, color: 'text.secondary' }}>{whole.readNote}</Box></Alert>}
          {row.outcome === 'ambiguous' && <CandidateChoice whole={whole} chosenId={chosenId} onChoose={setChosenId} />}
          <Typography color="text.secondary" sx={{ flex: 'none', fontSize: 12.5 }}>
            {t('Each pair of columns joined by a line, labelled by how it is compared; the thick amber line is how the row is found. Red: not the same (what a value became after its steps under it). Amber: not judged. Dimmed: not compared.')}
          </Typography>
          <Box sx={{ flex: 'none' }}><PairedTables {...rowWholeTablesOf(whole, chosenId)} /></Box>
        </>
      )}
    </DetailDialog>
  );
});
