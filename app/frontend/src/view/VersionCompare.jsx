// Two versions of a plan compared (doc/dmt_core_plan.md#two-versions-compared), whatever plan it is: a
// versioned plan of Migration check input, a migration check plan, a migration plan. The backend compares
// (dmt/util/doc_diff.py, dmt/plan/plan_compare.py); this shows it, two ways, chosen by the reader and
// remembered (uiState version-compare.view):
//
//   By action    its actions (a migration plan: its table maps) matched one to one: the same id, else the same
//                two tables, else alike; each pair said the same, changed, of spacing alone, added or taken
//                out (moved, when it runs at another place); the plan itself (its name, sides, options,
//                scopes) a row of its own; a pair chosen shows what changed of it, key by key, each change
//                headed by where it is, the value before and after, the words of a text changed tinted
//                where they changed (ChangeColumns: DiffColumns of the kit, drawn as the lines are)
//   Lines        the texts of the two versions as git shows a change (TextDiff of the kit): around the
//                changes, or every line
//
// Both laid out one of two ways, chosen beside them and remembered (uiState version-compare.layout): side by
// side, the default (the version before at the left, the one after at the right, row by row), or in one
// column (what was taken out above what was put in, as git prints a change).
//
// A difference of spacing alone (a space more, an empty line more) is said apart and drawn grey, its spaces
// made visible: never counted as a change of what the plan says.
//
//   <VersionComparePane versionList load itemWord />
//     versionList   the versions to choose from, the first first: [{ value (what load is given), number, alias?, isLatest?, isUnsaved? }]
//     load(before, after, context)   the comparison the backend answers (…/version/compare)
//     start         { before, after }: chosen when it opens (none: the one before the latest, the latest)
//   <AliasCell alias onSave disabledWhy />   the alias of a version, typed in its place (Enter keeps it, Escape puts it back)
import { observer } from 'mobx-react-lite';
import { useEffect, useMemo, useState } from 'react';
import Box from '@mui/material/Box';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import ArrowForward from '@mui/icons-material/ArrowForward';
import CheckOutlined from '@mui/icons-material/CheckOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import FormatListBulletedOutlined from '@mui/icons-material/FormatListBulletedOutlined';
import HorizontalSplitOutlined from '@mui/icons-material/HorizontalSplitOutlined';
import NotesOutlined from '@mui/icons-material/NotesOutlined';
import VerticalSplitOutlined from '@mui/icons-material/VerticalSplitOutlined';
import { DataTable, Empty, SelectField, StatusChip, TwoLine } from '@wwf971/react-comp-misc/mui';
import { PageModeSwitch } from '@wwf971/react-comp-misc/mui/PageModeSwitch.jsx';
import { DiffColumns, DiffPieces, SpacingText, TextDiff } from '@wwf971/react-comp-misc/mui/TextDiff.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { uiState } from '../ui-state.js';
import { filterWords } from './check-data.js';

// ---------- words

// a version as a choice says it: Version 3 · its alias · the latest
export function versionLabel(version) {
  if (!version) return '';
  if (version.isUnsaved) return t('Version {number} with its changes not saved', { number: version.number ?? '' });
  return [t('Version {number}', { number: version.number }), version.alias ? `“${version.alias}”` : '', version.isLatest ? t('the latest') : ''].filter(Boolean).join(' · ');
}

// what a key of a plan is called where a change is said (the keys of the format of the input tool and of the plans of the tools)
const KEY_WORD = {
  name: 'name', description: 'description', note: 'note', source: 'source', target: 'target', option: 'options', scope: 'scopes', check: 'what it checks', kind: 'what it checks',
  table: 'table', columnList: 'columns', referredList: 'tables its lookups refer to', choiceList: 'option sets', from: 'where it was copied from', rowSet: 'rows given',
  filter: 'rows of the source', targetFilter: 'rows of the target', identify: 'how a row finds its row', compare: 'compared', stepList: 'steps', targetStepList: 'steps of the target value', test: 'tested as', as: 'read as',
  lookup: 'lookup', choice: 'option set', map: 'mapping', optionList: 'values', onMissing: 'a value the mapping lacks', reason: 'why it is not compared', batchSize: 'rows per batch',
  isDisabled: 'switched off', itemList: 'the conditions', op: 'condition', value: 'value', column: 'column', expression: 'expression', match: 'comparisons', logical: 'logical name',
  type: 'type', paramList: 'parameters', tableList: 'tables of the plan', versionList: 'versions', definition: 'definition', expect: 'what it expects', choiceMapList: 'option set mappings',
  manualList: 'steps done by hand', tableMapList: 'table maps', idList: 'ids', by: 'by', entitySet: 'entity set', primaryId: 'primary id', primaryName: 'primary name', groupList: 'groups',
  tableScope: 'tables of concern', choiceScope: 'option sets of concern', database: 'database', connection: 'connection', pool: 'pool', label: 'label', param: 'parameter',
};
const RULE_LIST_PARENT = new Set(['[]', 'column']);

// where in the plan a change is, in words: source › table › columns › new_name
export function changePathText(path) {
  const out = [];
  (path ?? []).forEach((one, index) => {
    if (one && typeof one === 'object') {
      out.push('item' in one ? String(one.item) : `#${(one.index ?? 0) + 1}`);
      return;
    }
    // the rules of an action are its column rules; the columns of a table are its columns
    const before = path[index - 1];
    if (one === 'columnList' && (index === 0 || RULE_LIST_PARENT.has(typeof before === 'object' ? '[]' : before))) {
      out.push(t('column rules'));
      return;
    }
    out.push(KEY_WORD[one] ? t(KEY_WORD[one]) : String(one));
  });
  return out.join(' › ') || t('the whole');
}

// a value in a line: a list its items one after another, a mapping its keys with their values (a step, a
// condition: what it is first, its parameters after it)
const compactText = (value) => {
  if (value === null || value === undefined) return '∅';
  if (Array.isArray(value)) return value.map(compactText).join(' · ');
  if (typeof value === 'object') {
    const head = value.op ?? value.logical ?? value.id ?? null;
    const rest = Object.entries(value).filter(([key]) => value[key] !== head || !['op', 'logical', 'id'].includes(key)).map(([key, one]) => `${key}: ${compactText(one)}`);
    return head !== null ? `${head}${rest.length ? ` (${rest.join(', ')})` : ''}` : `{ ${rest.join(', ')} }`;
  }
  return String(value);
};

// a value as a change shows it: a text as it is, anything else in a line of its own words
const valueText = (value) => {
  if (value === undefined) return '';
  if (value === null) return t('(nothing)');
  if (typeof value === 'string') return value;
  const text = compactText(value);
  return text.length > 400 ? `${text.slice(0, 400)}…` : text;
};

const STATUS = {
  same: { label: 'Unchanged', status: 'pending' },
  spacing: { label: 'Spacing alone', status: 'pending' },
  changed: { label: 'Modified', status: 'warning' },
  added: { label: 'Added', status: 'done' },
  removed: { label: 'Taken out', status: 'error' },
};
const HOW = { id: 'by its id', key: 'by its two tables (another id)', alike: 'by what it says ({score}% alike)' };

// the keys whose values are conditions joined by AND / OR / NOT: said as the check says its conditions
const FILTER_KEY_SET = new Set(['filter', 'targetFilter']);

// one value of a change: before or after, its words tinted where they changed, spacing made visible
function ChangeValue({ change, side }) {
  const value = change[side];
  if (change.kind === 'order') return <Typography variant="body2" sx={{ fontSize: 12.5 }}>{(value ?? []).join(' → ')}</Typography>;
  if (value === undefined) return <Typography component="span" color="text.disabled">—</Typography>;
  if (change.pieceList) return <DiffPieces pieceList={change.pieceList[side]} kind={side === 'before' ? 'removed' : 'added'} />;
  const last = change.path?.[change.path.length - 1];
  const text = FILTER_KEY_SET.has(last) && value && typeof value === 'object' ? filterWords(value, t) || valueText(value) : valueText(value);
  return <Box component="span" title={text.length > 120 ? text : undefined} sx={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: 12.5 }}>{change.isSpacing ? <SpacingText text={text} /> : text}</Box>;
}

const CHANGE_KIND = { added: 'Added', removed: 'Taken out', changed: 'Modified', order: 'Order changed' };

// where a change is and what it is, over its values: source › table › columns · Modified
function ChangeHead({ change }) {
  return (
    <Box component="span" sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'baseline', columnGap: 1 }}>
      <Box component="span" sx={{ color: 'text.primary', fontWeight: 500, overflowWrap: 'anywhere' }}>{changePathText(change.path)}</Box>
      <span>{t(CHANGE_KIND[change.kind] ?? change.kind)}</span>
      {change.isSpacing && <span>{`· ${t('Spacing alone')}`}</span>}
    </Box>
  );
}

// what changed of a pair, key by key, drawn as the lines of the two versions are (DiffColumns of the kit):
// each change headed by where it is, the value before at the left, after at the right (or above and under
// it, in one column); a key added has nothing at the left, one taken out nothing at the right
function ChangeColumns({ changeList, layout, beforeTitle, afterTitle }) {
  if (!changeList?.length) return <Empty>{t('Nothing of it changed.')}</Empty>;
  const sectionList = changeList.map((change, index) => {
    const sideOf = (which) => ({ kind: which === 'before' ? 'removed' : 'added', isSpacing: Boolean(change.isSpacing), body: <ChangeValue change={change} side={which} /> });
    return {
      key: index,
      head: <ChangeHead change={change} />,
      rowList: [{ before: change.kind === 'added' ? undefined : sideOf('before'), after: change.kind === 'removed' ? undefined : sideOf('after') }],
    };
  });
  return <DiffColumns sectionList={sectionList} layout={layout} beforeTitle={beforeTitle} afterTitle={afterTitle} />;
}

// a count of the comparison, as a chip: what it is about, and how many (nothing when none)
const CountChip = ({ count, label, status }) => (count ? <StatusChip status={status} label={t(label, { count })} /> : null);

// the words of what is matched: the actions of a check plan, the table maps of a migration plan
const ITEM_WORD = {
  action: {
    view: 'By action', viewTip: 'Its actions matched one to one, each pair with what changed of it', changed: 'Actions modified: {count}', added: 'Actions added: {count}',
    removed: 'Actions taken out: {count}', moved: 'Actions moved: {count}', spacing: 'Actions changed in spacing alone: {count}', same: 'Actions unchanged: {count}',
  },
  map: {
    view: 'By table map', viewTip: 'Its table maps matched one to one, each pair with what changed of it', changed: 'Table maps modified: {count}', added: 'Table maps added: {count}',
    removed: 'Table maps taken out: {count}', moved: 'Table maps moved: {count}', spacing: 'Table maps changed in spacing alone: {count}', same: 'Table maps unchanged: {count}',
  },
};
const viewListOf = (word) => [
  { value: 'item', label: word.view, icon: FormatListBulletedOutlined, tip: word.viewTip },
  { value: 'line', label: 'As lines', icon: NotesOutlined, tip: 'The lines of the two versions, as git shows a change' },
];
// how the two are laid out, in either view
const LAYOUT_LIST = [
  { value: 'split', label: 'Side by side', icon: VerticalSplitOutlined, tip: 'The version before at the left, the one after at the right, row by row' },
  { value: 'unified', label: 'Unified', icon: HorizontalSplitOutlined, tip: 'Both in one column, as git prints a change: what was taken out above what was put in' },
];

export const VersionComparePane = observer(function VersionComparePane({ versionList, load, start, itemWord = 'action', partWord = 'The plan itself (its name, sides, options, scopes)' }) {
  const last = versionList[versionList.length - 1];
  const [before, setBefore] = useState(start?.before ?? (versionList[versionList.length - 2] ?? last)?.value);
  const [after, setAfter] = useState(start?.after ?? last?.value);
  const [isEveryLine, setIsEveryLine] = useState(false);
  const [answer, setAnswer] = useState(null);
  const [chosen, setChosen] = useState(null);
  const view = uiState.get('version-compare.view');
  const layout = uiState.get('version-compare.layout');
  useEffect(() => {
    let isCurrent = true;
    setAnswer(null);
    load(before, after, isEveryLine ? null : 3).then((out) => { if (isCurrent) setAnswer(out); }).catch((error) => { if (isCurrent) setAnswer({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [before, after, isEveryLine]); // eslint-disable-line react-hooks/exhaustive-deps
  const optionList = versionList.map((one) => ({ value: one.value, label: versionLabel(one) }));
  // the rows of the pairs: the plan itself first (when anything of it changed), then each pair
  const rowList = useMemo(() => {
    if (!answer || answer.error) return [];
    const partStatus = !answer.part?.length ? 'same' : answer.part.every((one) => one.isSpacing) ? 'spacing' : 'changed';
    return [{ key: 'part', isPart: true, status: partStatus, changeList: answer.part ?? [] },
      ...answer.itemList.map((one, index) => ({ ...one, key: `item:${index}` }))];
  }, [answer]);
  useEffect(() => {
    // the first pair that changed is shown to start with (one changed in its spacing alone, else)
    setChosen((rowList.find((one) => one.status === 'changed') ?? rowList.find((one) => one.status === 'spacing') ?? rowList[0])?.key ?? null);
  }, [rowList]);
  const chosenRow = rowList.find((one) => one.key === chosen);
  const count = answer?.count ?? {};
  const word = ITEM_WORD[itemWord] ?? ITEM_WORD.action;
  return (
    <Stack spacing={1.25} sx={{ flex: 1, minHeight: 0 }}>
      {/* what is compared with what, and how it is shown */}
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <SelectField label={t('Compared from')} value={before} onChange={setBefore} optionList={optionList} size="small" fullWidth={false} sx={{ width: 320 }} />
        <ArrowForward fontSize="small" sx={{ color: 'text.secondary' }} />
        <SelectField label={t('Compared to')} value={after} onChange={setAfter} optionList={optionList} size="small" fullWidth={false} sx={{ width: 320 }} />
        <Box sx={{ flex: 1 }} />
        <PageModeSwitch value={view} onChange={(next) => uiState.set('version-compare.view', next)} label="How two versions are compared" modeList={viewListOf(word)} />
        <PageModeSwitch value={layout} onChange={(next) => uiState.set('version-compare.layout', next)} label="How the two versions are laid out" modeList={LAYOUT_LIST} />
      </Stack>
      {/* what was found, in counts */}
      <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5, minHeight: 26 }}>
        {!answer ? <Typography variant="body2" color="text.secondary">{t('Comparing…')}</Typography> : answer.error ? <Typography variant="body2" color="error">{answer.error}</Typography> : (
          <>
            <CountChip count={count.changed} status="warning" label={word.changed} />
            <CountChip count={count.added} status="done" label={word.added} />
            <CountChip count={count.removed} status="error" label={word.removed} />
            <CountChip count={count.moved} status="pending" label={word.moved} />
            <CountChip count={count.spacing} status="pending" label={word.spacing} />
            <CountChip count={count.same} status="pending" label={word.same} />
            <CountChip count={count.partChanged} status="warning" label="Changes of the plan itself: {count}" />
            <CountChip count={count.partSpacing} status="pending" label="Changes of spacing in the plan itself: {count}" />
            {answer.text?.isSame && <StatusChip status="done" label="The two versions are the same" />}
          </>
        )}
      </Stack>
      {answer && !answer.error && view === 'line' && (
        <Stack spacing={1} sx={{ flex: 1, minHeight: 0 }}>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
            <Typography variant="body2" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>
              {t('{added} lines put in, {removed} taken out, {spacing} of spacing alone', answer.text.count)}
            </Typography>
            <Box sx={{ flex: 1 }} />
            <SelectField label={t('Lines shown')} value={isEveryLine ? 'all' : 'around'} onChange={(next) => setIsEveryLine(next === 'all')} size="small" fullWidth={false} sx={{ width: 220 }}
              optionList={[{ value: 'around', label: t('Around the changes') }, { value: 'all', label: t('Every line') }]} />
          </Stack>
          <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
            <TextDiff hunkList={answer.text.hunkList} layout={layout} beforeTitle={versionLabel(answer.before)} afterTitle={versionLabel(answer.after)} />
          </Box>
        </Stack>
      )}
      {answer && !answer.error && view !== 'line' && (
        <Stack spacing={1.25} sx={{ flex: 1, minHeight: 0 }}>
          {/* the pairs: one table of one height, scrolled inside */}
          <Box sx={{ flex: '0 1 auto', maxHeight: '46%', minHeight: 120, overflowY: 'auto', overscrollBehaviorY: 'contain', border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
            <DataTable tableId="version-compare-item" rowList={rowList} rowKey={(row) => row.key} chosenKey={chosen} onRowClick={(row) => setChosen(row.key)}
              columnList={[
                { key: 'before', title: versionLabel(answer.before), render: (row) => (row.isPart ? <Typography variant="body2" sx={{ fontWeight: 500 }}>{t(partWord)}</Typography>
                  : row.before ? <TwoLine main={row.before.label || row.before.id} sub={t('No. {number}', { number: row.before.index + 1 })} /> : <Typography component="span" color="text.disabled">—</Typography>) },
                { key: 'status', title: '', isNoWrap: true, render: (row) => (
                  <Stack direction="row" spacing={0.5}>
                    <StatusChip status={STATUS[row.status].status} label={STATUS[row.status].label} />
                    {row.isMoved && <StatusChip status="pending" label="Moved" />}
                  </Stack>) },
                { key: 'after', title: versionLabel(answer.after), render: (row) => (row.isPart ? '' : row.after ? <TwoLine main={row.after.label || row.after.id} sub={t('No. {number}', { number: row.after.index + 1 })} />
                  : <Typography component="span" color="text.disabled">—</Typography>) },
                { key: 'how', title: 'How matched', render: (row) => (row.how ? <Typography variant="body2" color="text.secondary" sx={{ fontSize: 12.5 }}>{t(HOW[row.how], { score: Math.round((row.score ?? 0) * 100) })}</Typography> : '') },
              ]} />
          </Box>
          {/* what changed of the pair chosen: its title in sight, what changed scrolled under it */}
          {chosenRow && (
            <Stack spacing={1} sx={{ flex: 1, minHeight: 0 }}>
              <Typography variant="subtitle2">
                {chosenRow.isPart ? t(partWord) : chosenRow.status === 'added' ? t('Added in {version}: {name}', { version: versionLabel(answer.after), name: chosenRow.after?.label ?? '' })
                  : chosenRow.status === 'removed' ? t('Taken out in {version}: {name}', { version: versionLabel(answer.after), name: chosenRow.before?.label ?? '' })
                    : t('What changed of {name}', { name: chosenRow.after?.label || chosenRow.before?.label || '' })}
              </Typography>
              <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
                {chosenRow.status === 'added' || chosenRow.status === 'removed'
                  ? <Typography variant="body2" color="text.secondary">{t('The whole of it: read it in Lines, or on its page.')}</Typography>
                  : <ChangeColumns changeList={chosenRow.changeList} layout={layout} beforeTitle={versionLabel(answer.before)} afterTitle={versionLabel(answer.after)} />}
              </Box>
            </Stack>
          )}
        </Stack>
      )}
    </Stack>
  );
});

// ---------- the alias of a version, typed in its place

export function AliasCell({ alias, onSave, busyKey, disabledWhy = '' }) {
  const [text, setText] = useState(null);
  const isEditing = text !== null;
  const save = async () => {
    const said = text.trim();
    if (said === (alias ?? '')) { setText(null); return; }
    const out = await onSave(said);
    if (out !== undefined) setText(null);
  };
  if (!isEditing) {
    return (
      <Stack direction="row" spacing={0.25} sx={{ alignItems: 'center', minWidth: 0 }}>
        <Typography variant="body2" sx={{ minWidth: 0, overflowWrap: 'anywhere', color: alias ? 'text.primary' : 'text.disabled' }}>{alias || t('none')}</Typography>
        <Tooltip title={disabledWhy || t('Give it an alias, or change it')} disableInteractive>
          <span>
            <IconButton size="small" aria-label={t('Give it an alias, or change it')} disabled={Boolean(disabledWhy)} onClick={(event) => { event.stopPropagation(); setText(alias ?? ''); }}>
              <EditOutlined sx={{ fontSize: 15 }} />
            </IconButton>
          </span>
        </Tooltip>
      </Stack>
    );
  }
  return (
    <Stack direction="row" spacing={0.25} sx={{ alignItems: 'center' }} onClick={(event) => event.stopPropagation()}>
      <TextField size="small" autoFocus value={text} onChange={(event) => setText(event.target.value)} placeholder={t('An alias, as a tag names a commit')}
        onKeyDown={(event) => { if (event.key === 'Enter') save(); if (event.key === 'Escape') setText(null); }} slotProps={{ htmlInput: { maxLength: 64, 'aria-label': t('Alias') } }} sx={{ width: 180 }} />
      <Tooltip title={t('Keep it')} disableInteractive><IconButton size="small" aria-label={t('Keep it')} disabled={Boolean(busyKey && store.busy[busyKey])} onClick={save}><CheckOutlined sx={{ fontSize: 16 }} /></IconButton></Tooltip>
      <Tooltip title={t('Put it back')} disableInteractive><IconButton size="small" aria-label={t('Put it back')} onClick={() => setText(null)}><CloseOutlined sx={{ fontSize: 16 }} /></IconButton></Tooltip>
    </Stack>
  );
}
