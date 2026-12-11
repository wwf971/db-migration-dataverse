// What Migration check input sends and receives (doc/chk_impl_input_ui.md#packs-and-excel), each prepared in
// one panel of two panes (TreePick of the kit):
//
//   a pack written   on the left everything the workspace holds, as the tree of the side panel; on the right
//                    what goes into the pack, in the order the person puts it, each under the name it is given
//                    for the pack. Opened from the page of a resource, that resource is in it to start with
//                    and the pack named after it
//   a pack read      on the left what the pack holds, each said against the workspace (new, the same, here
//                    and different); on the right what is taken in, under the name it gets here. Only what
//                    is chosen is written
//
// and a resource written as an Excel workbook.
import { observer } from 'mobx-react-lite';
import { useEffect, useMemo, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import GridOnOutlined from '@mui/icons-material/GridOnOutlined';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { ActionButton, ExampleMark, FormDialog, ResourceIcon, timeShort } from '@wwf971/react-comp-misc/mui';
import { ChoiceCards } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { TreePick } from '@wwf971/react-comp-misc/mui/TreePick.jsx';
import { chosenAdd } from '@wwf971/react-comp-misc/mui/tree-pick-data.js';
import { ExcelLanguageField, fileNameOf } from '../plugins/export-file.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { uiState } from '../ui-state.js';
import { inputExcelExport, inputPackExport, inputPackImport } from './check-input-act.js';
import { CONFLICT_CHOICE_LIST, PACK_STATE_LABEL, inputNameOf } from './check-input-data.js';
import { entryIdOf, entryNameOf, entryRefOf, entryTextOf, entryTreeRead, goesWithOf, needMissingOf, packTreeOf } from './check-input-entry.js';

const PICK_HEIGHT = 372;
// a line under the panes that is there in every state, so nothing under it moves
const NOTE_SX = { minHeight: 34 };
const MARK_SX = { ml: 0.25 };

// the mark of a row, the same on both sides: its kind, and what it still lacks
const entryIcon = (item) => <ResourceIcon kind={item.nodeKind} status={item.errorCount || item.error ? 'failed' : item.warningCount || item.warning ? 'warning' : ''} size={15} isPlain />;
const entryBadge = (item) => (item.isExample ? <ExampleMark sx={MARK_SX} /> : null);

// what a thing given to the panel names: an entry by its id, or a resource of the tool ({ kind, id })
const givenIdOf = (one) => (typeof one === 'string' ? one : one.kind ? entryIdOf(one.type ?? 'input', one.kind, one.id) : one.id);

// ---------- a pack written

// chosenList: what is in the pack to start with ([entry id | { kind, id } | { type, kind, id }]: the resource
// of the page that asked, the resources of a list); name: the name of the pack to start with
const PackExport = observer(function PackExport({ chosenList: given = [], name: nameGiven = '', onClose }) {
  const [itemList, setItemList] = useState(null);
  const [error, setError] = useState('');
  const [chosenList, setChosenList] = useState([]);
  const [isNamedTaken, setIsNamedTaken] = useState(true);
  const [name, setName] = useState(nameGiven);
  const [description, setDescription] = useState('');
  const itemById = useMemo(() => new Map((itemList ?? []).map((item) => [item.id, item])), [itemList]);
  // what the workspace holds, read once; what the panel was given is in the pack to start with, with what it names
  useEffect(() => {
    let isCurrent = true;
    entryTreeRead().then((list) => {
      if (!isCurrent) return;
      const by = new Map(list.map((item) => [item.id, item]));
      const idList = given.map(givenIdOf).filter((id) => by.has(id) && !by.get(id).problem);
      setItemList(list);
      setChosenList(chosenAdd([], idList, (id) => goesWithOf(by.get(id)).filter((other) => by.has(other) && !by.get(other).problem)));
      // a pack of one thing is named after it, until a name is typed
      if (!nameGiven && idList.length === 1) setName(by.get(idList[0]).name || '');
    }).catch((failed) => { if (isCurrent) setError(failed.message); });
    return () => { isCurrent = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const shownList = useMemo(() => (itemList ?? []).map((item) => ({ ...item, name: entryNameOf(item, t) })), [itemList]);
  const missingList = useMemo(() => needMissingOf(itemById, chosenList), [itemById, chosenList]);
  const problemList = chosenList.map((one) => itemById.get(one.id)).filter((item) => item?.errorCount);
  const fileName = `${fileNameOf(name.trim(), 'migration-check-input')}.zip`;
  const why = error ? error : !itemList ? t('Reading…') : !chosenList.length ? t('Tick at least one thing on the left.') : '';
  return (
    <FormDialog title={t('Export a pack')} width="lg" actionLabel={chosenList.length ? t('Export {count}', { count: chosenList.length }) : t('Export')} actionIcon={<SaveAltOutlined />} busyKey="check-input-pack-export"
      isDisabled={Boolean(why)} actionWhy={why} onClose={onClose}
      onAction={() => inputPackExport({ entryList: chosenList.map((one) => ({ ...entryRefOf(one.id), ...(one.name ? { name: one.name } : {}) })), name: name.trim(), description, fileName })}
      lead={t('A pack is one zip file holding what you choose: plans, actions, scopes, option set mappings, the databases and connections tables are found through, the queries and comparisons of the plugins. Whoever receives it chooses what to take in.')}>
      <Stack direction="row" spacing={1.5}>
        <TextField label={t('Name of the pack')} value={name} onChange={(event) => setName(event.target.value)} placeholder={t('Migration check input')} slotProps={{ inputLabel: { shrink: true } }}
          helperText={t('The file: {file}', { file: fileName })} sx={{ flex: '1 1 0', minWidth: 0 }} />
        <TextField label={t('What it is for (said in the pack)')} value={description} onChange={(event) => setDescription(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: '1 1 0', minWidth: 0 }} />
      </Stack>
      {error && <Alert severity="error" sx={{ py: 0 }}>{error}</Alert>}
      <TreePick itemList={shownList} chosenList={chosenList} onChange={setChosenList} height={PICK_HEIGHT} titleSource="In this tool" titleChosen="In the pack" isRenamable
        emptySource={itemList ? 'Nothing is written yet.' : 'Reading…'} emptyChosen="Nothing is in the pack yet: tick things on the left."
        iconOf={entryIcon} badgeOf={entryBadge} textOf={(item) => entryTextOf(item, t)} goesWithOf={isNamedTaken ? goesWithOf : undefined}
        whyNotOf={(item) => (item.problem ? t('Its file is not read: put it right first.') : '')} />
      <FormControlLabel control={<Checkbox size="small" checked={isNamedTaken} onChange={(event) => setIsNamedTaken(event.target.checked)} />}
        label={<Typography sx={{ fontSize: 13.5 }}>{t('Ticking a thing ticks what it names too: the actions and scopes of a plan, the option set mappings of an action')}</Typography>} />
      <Stack spacing={0.75} sx={NOTE_SX}>
        {missingList.length > 0 && (
          <Alert severity="warning" sx={{ py: 0, alignItems: 'center' }}
            action={<ActionButton size="small" onClick={() => setChosenList(chosenAdd(chosenList, missingList.map((one) => one.id)))}>Add them</ActionButton>}>
            {t('Named by what is in the pack, and not in it: {names}. Whoever takes the pack in is told so, and it goes on without them.', { names: missingList.map((one) => one.name).join(', ') })}
          </Alert>
        )}
        {problemList.length > 0 && <Alert severity="warning" sx={{ py: 0 }}>{t('Not complete yet, and written as they are: {names}', { names: problemList.map((one) => entryNameOf(one, t)).join(', ') })}</Alert>}
      </Stack>
    </FormDialog>
  );
});

// ---------- a pack read

const STATE_NOTE = { same: 'The same as here: there is nothing to take.', earlier: 'Here already, with later versions of it: there is nothing to take.' };

// What a pack holds, before anything of it is written: on the left each thing with what it is to the
// workspace, on the right what is taken in. What is new, or here and different, is chosen to start with;
// what is the same is not, and cannot be. When something chosen is here already and differs, what becomes of
// it is asked (the safe answer chosen: keep both); leaving it is taking it out of the right
function PackImport({ seen, source, onClose }) {
  const itemList = useMemo(() => packTreeOf(seen.entryList, t).map((item) => ({ ...item, name: entryNameOf(item, t) })), [seen]);
  const itemById = useMemo(() => new Map(itemList.map((item) => [item.id, item])), [itemList]);
  const whyNotOf = (item) => (item.why ? t(item.why) : STATE_NOTE[item.state] ? t(STATE_NOTE[item.state]) : '');
  const [chosenList, setChosenList] = useState(() => itemList.filter((item) => !item.isFolder && !whyNotOf(item)).map((item) => ({ id: item.id })));
  const [onConflict, setOnConflict] = useState('copy');
  const chosenItemList = chosenList.map((one) => itemById.get(one.id)).filter(Boolean);
  const differList = chosenItemList.filter((item) => item.state === 'differs');
  const keptBesideList = differList.filter((item) => !item.canReplace);
  const replaceableList = differList.filter((item) => item.canReplace);
  const written = seen.manifest?.written ?? {};
  const missingName = [...new Set(seen.missingList.filter((one) => !one.isHere).map((one) => one.name))];
  const why = !itemList.length ? t('The pack holds nothing this version reads.') : !chosenList.length ? t('Tick what to take in on the left.') : '';
  return (
    <FormDialog title={t('Import a pack')} width="lg" actionLabel={chosenList.length ? t('Import {count}', { count: chosenList.length }) : t('Import')} actionIcon={<FileUploadOutlined />} busyKey="check-input-pack-import"
      isDisabled={Boolean(why)} actionWhy={why} onClose={onClose}
      onAction={() => inputPackImport(source, { onConflict, pickList: chosenList.map((one) => one.id), nameBy: Object.fromEntries(chosenList.filter((one) => one.name).map((one) => [one.id, one.name])) })}
      lead={[seen.manifest?.name || seen.fileName, written.time ? t('written {time}', { time: timeShort(written.time) }) : '', seen.manifest?.description].filter(Boolean).join(' · ')}>
      <TreePick itemList={itemList} chosenList={chosenList} onChange={setChosenList} height={PICK_HEIGHT} titleSource="In the pack" titleChosen="Taken in" isRenamable
        emptySource="It holds nothing this version reads." emptyChosen="Nothing is taken in yet: tick things on the left."
        iconOf={entryIcon} whyNotOf={whyNotOf} textOf={(item) => (item.isFolder ? '' : t(PACK_STATE_LABEL[item.state] ?? ''))}
        chosenTextOf={(item) => (item.state === 'differs' ? t(onConflict === 'replace' && item.canReplace ? 'replaces the one here' : 'kept beside the one here') : t(PACK_STATE_LABEL[item.state] ?? ''))} />
      <Stack spacing={0.75} sx={NOTE_SX}>
        {seen.refusedList.map((one) => <Alert key={one.file} severity="warning" sx={{ py: 0 }}>{t('{file} is not read: {why}', { file: one.file, why: one.why })}</Alert>)}
        {missingName.length > 0 && (
          <Alert severity="info" sx={{ py: 0 }}>{t('Named by what the pack holds, and neither in it nor here: {names}. What names them says so, and goes on.', { names: missingName.join(', ') })}</Alert>
        )}
        {seen.noteList.map((note, index) => <Typography key={index} variant="caption" color="text.secondary" component="div">{note}</Typography>)}
      </Stack>
      {differList.length > 0 && (
        <>
          <Typography variant="subtitle2">{t('Here already, and different: {names}. What becomes of the ones here?', { names: differList.map((item) => item.name).join(', ') })}</Typography>
          {/* asked only when one of them can be replaced: a base resource here never is */}
          {replaceableList.length > 0 && (
            <ChoiceCards label={t('A resource already here')} value={onConflict} onChange={setOnConflict} columnCount={2}
              optionList={CONFLICT_CHOICE_LIST.filter((one) => one.value !== 'skip').map((one) => ({ value: one.value, label: t(one.label), description: t(one.description) }))} />
          )}
          <Typography variant="caption" color="text.secondary" component="div">
            {keptBesideList.length > 0 && `${t('A database, a connection or a pool here is never replaced by a pack: {names} is taken in beside the one here, under an id of its own.', { names: keptBesideList.map((item) => item.name).join(', ') })} `}
            {t('To keep the one here alone, take the thing out of the right.')}
          </Typography>
        </>
      )}
    </FormDialog>
  );
}

// what an import said on its way (what was left out, what was kept beside), once it is done
function PackImportNote({ result, onClose }) {
  return (
    <FormDialog title={t('Imported, with notes')} width="md" onClose={onClose}
      lead={t('{added} added, {replaced} replaced, {copied} taken in beside, {same} left as they are', { added: result.count.added, replaced: result.count.replaced, copied: result.count.copied, same: result.count.same + result.count.skipped })}>
      <Box sx={{ maxHeight: 360, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        <Stack spacing={0.75}>{result.noteList.map((note, index) => <Typography key={index} variant="body2" sx={{ overflowWrap: 'anywhere' }}>· {note}</Typography>)}</Stack>
      </Box>
    </FormDialog>
  );
}

// ---------- a resource as an Excel workbook

function ExcelExport({ resource, onClose }) {
  const [language, setLanguage] = useState(() => uiState.get('check-input.excelLanguage'));
  return (
    <FormDialog title={t('Export as Excel')} actionLabel={t('Export')} actionIcon={<GridOnOutlined />} busyKey="check-input-excel" onClose={onClose}
      onAction={() => { uiState.set('check-input.excelLanguage', language); return inputExcelExport(resource, language); }}
      lead={t(resource.kind === 'versioned-plan' ? 'A workbook of the plan as its latest version holds it (its basics, its actions, a sheet an action, its option set mappings and its scopes), with a sheet of its versions after its basics, laid out as the design document of the migration check lays them out.'
        : resource.kind === 'plan' ? 'A workbook of the plan: its basics, its actions, a sheet an action, its option set mappings and its scopes, laid out as the design document of the migration check lays them out.'
          : 'A workbook of it, laid out as the design document of the migration check lays it out.')}>
      <Typography variant="body2">{inputNameOf(resource, t)}</Typography>
      <ExcelLanguageField value={language} onChange={setLanguage} helperText={t('The words of its sheets and headings. The names of tables and columns stay as they are.')} />
    </FormDialog>
  );
}

export const checkInputPackDialogs = { 'check-input-pack-export': PackExport, 'check-input-pack-import': PackImport, 'check-input-pack-note': PackImportNote, 'check-input-excel': ExcelExport };
