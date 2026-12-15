// The two panels every tool hands on and takes in files with (doc/dmt_impl_pack.md#the-panels): whatever leaves a
// workspace as a file is a pack, prepared and read here, in two panes (TreePick of the kit). The main mode and
// Migration check input draw the same panels; what each asks of its own workspace is its adapter (pack: MAIN_PACK
// of file/pack-act.js, INPUT_PACK of view/check-input-act.js):
//
//   a pack written   on the left everything the workspace holds, as the tree of the side panel; on the right what
//                    goes into the pack, in the order the person puts it, each under the name it is given for the
//                    pack; under them, the box locking the pack. Opened from the page of a thing, that thing is in it
//                    to start with and the pack named after it
//   a pack read      the pack said first (its name, when it was written, its lock, or the red warning of a locked pack
//                    changed since); on the left what it holds, each said against the workspace (new, the same, here
//                    and different); on the right what is taken in, under the name it gets here. Only what is chosen
//                    is written
//
//   packDialogs      the dialogs of the main mode: pack-export, pack-import, pack-note
//   PackExport, PackImport, PackImportNote   the panels, given an adapter (pack)
import { observer } from 'mobx-react-lite';
import { useEffect, useMemo, useState } from 'react';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LockOpenOutlined from '@mui/icons-material/LockOpenOutlined';
import { ActionButton, ExampleMark, ExportIcon, FormDialog, ImportIcon, ResourceIcon, timeShort } from '@wwf971/react-comp-misc/mui';
import { PackLock } from '@wwf971/react-comp-misc/mui/PackLock.jsx';
import { ChoiceCards } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { TreePick } from '@wwf971/react-comp-misc/mui/TreePick.jsx';
import { chosenAdd } from '@wwf971/react-comp-misc/mui/tree-pick-data.js';
import { fileNameOf } from '../plugins/export-file.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { CONFLICT_CHOICE_LIST, PACK_STATE_LABEL } from '../view/check-input-data.js';
import { entryNameOf, entryTextOf, needMissingOf, packTreeOf } from '../view/check-input-entry.js';
import { MAIN_PACK, packUnlockedCopy } from './pack-act.js';

const PICK_HEIGHT = 372;
// a line under the panes that is there in every state, so nothing under it moves
const NOTE_SX = { minHeight: 34 };
const MARK_SX = { ml: 0.25 };

// the mark of a row, the same on both sides: its kind, and what it still lacks
const entryIcon = (item) => <ResourceIcon kind={item.nodeKind} status={item.errorCount || item.error ? 'failed' : item.warningCount || item.warning ? 'warning' : ''} size={15} isPlain />;
const entryBadge = (item) => (item.isExample ? <ExampleMark sx={MARK_SX} /> : null);

// what a thing given to the panel names: an entry by its id, or { type, kind, id }
const givenIdOf = (one) => (typeof one === 'string' ? one : `${one.type ?? 'input'}:${one.kind}:${one.id}`);

// ---------- a pack written

// chosenList: what is in the pack to start with (entry ids, or { type, kind, id }: the thing of the page that asked, the
// things of a list); name: the name of the pack to start with
export const PackExport = observer(function PackExport({ pack = MAIN_PACK, chosenList: given = [], name: nameGiven = '', onClose }) {
  const [itemList, setItemList] = useState(null);
  const [error, setError] = useState('');
  const [chosenList, setChosenList] = useState([]);
  const [isNamedTaken, setIsNamedTaken] = useState(true);
  const [isLocked, setIsLocked] = useState(false);
  // the secrets of the connections go with them unless the box is cleared (the main mode's packs alone carry them)
  const [includeSecret, setIncludeSecret] = useState(true);
  const [name, setName] = useState(nameGiven);
  const [description, setDescription] = useState('');
  const itemById = useMemo(() => new Map((itemList ?? []).map((item) => [item.id, item])), [itemList]);
  // what the workspace holds, read once; what the panel was given is in the pack to start with, with what goes with it
  useEffect(() => {
    let isCurrent = true;
    pack.treeRead().then((list) => {
      if (!isCurrent) return;
      const by = new Map(list.map((item) => [item.id, item]));
      const idList = given.map(givenIdOf).filter((id) => by.has(id) && !by.get(id).problem);
      setItemList(list);
      setChosenList(chosenAdd([], idList, (id) => pack.goesWithOf(by.get(id)).filter((other) => by.has(other) && !by.get(other).problem)));
      // a pack of one thing is named after it, until a name is typed
      if (!nameGiven && idList.length === 1) setName(by.get(idList[0]).name || '');
    }).catch((failed) => { if (isCurrent) setError(failed.message); });
    return () => { isCurrent = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const shownList = useMemo(() => (itemList ?? []).map((item) => ({ ...item, name: entryNameOf(item, t) })), [itemList]);
  const missingList = useMemo(() => needMissingOf(itemById, chosenList), [itemById, chosenList]);
  const problemList = chosenList.map((one) => itemById.get(one.id)).filter((item) => item?.errorCount);
  const fileName = `${fileNameOf(name.trim(), pack.fileFallback)}.zip`;
  const why = error ? error : !itemList ? t('Reading…') : !chosenList.length ? t('Tick at least one thing on the left.') : '';
  return (
    <FormDialog title={t('Export a pack')} width="lg" actionLabel={chosenList.length ? t('Export {count}', { count: chosenList.length }) : t('Export')} actionIcon={<ExportIcon />}
      busyKey={pack.exportKey} isDisabled={Boolean(why)} actionWhy={why} onClose={onClose}
      onAction={() => pack.exportPack({ entryList: chosenList.map((one) => ({ id: one.id, ...(one.name ? { name: one.name } : {}) })), name: name.trim(), description, fileName, isLocked, includeSecret })}
      lead={t(pack.exportLead)}>
      <Stack direction="row" spacing={1.5}>
        <TextField label={t('Name of the pack')} value={name} onChange={(event) => setName(event.target.value)} placeholder={t(pack.namePlaceholder)} slotProps={{ inputLabel: { shrink: true } }}
          helperText={t('The file: {file}', { file: fileName })} sx={{ flex: '1 1 0', minWidth: 0 }} />
        <TextField label={t('What it is for (said in the pack)')} value={description} onChange={(event) => setDescription(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: '1 1 0', minWidth: 0 }} />
      </Stack>
      {error && <Alert severity="error" sx={{ py: 0 }}>{error}</Alert>}
      <TreePick itemList={shownList} chosenList={chosenList} onChange={setChosenList} height={PICK_HEIGHT} titleSource="In this tool" titleChosen="In the pack" isRenamable
        emptySource={itemList ? 'Nothing is written yet.' : 'Reading…'} emptyChosen="Nothing is in the pack yet: tick things on the left."
        iconOf={entryIcon} badgeOf={entryBadge} textOf={(item) => entryTextOf(item, t)} goesWithOf={isNamedTaken ? pack.goesWithOf : undefined}
        whyNotOf={(item) => (item.problem ? t('Its file is not read: put it right first.') : '')} />
      <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 3 }}>
        <FormControlLabel control={<Checkbox size="small" checked={isNamedTaken} onChange={(event) => setIsNamedTaken(event.target.checked)} />}
          label={<Typography sx={{ fontSize: 13.5 }}>{t(pack.goesWithText)}</Typography>} />
        <FormControlLabel control={<Checkbox size="small" checked={isLocked} onChange={(event) => setIsLocked(event.target.checked)} />}
          label={<Typography sx={{ fontSize: 13.5 }} title={t('The hash of every file is kept in the pack, and every tool reading it checks them: a locked pack is never changed again, and never unlocked; only an unlocked copy of it can be made.')}>
            {t('Lock the pack: it is never changed again, only copied unlocked')}</Typography>} />
        {pack.id === 'main' && (
          <FormControlLabel control={<Checkbox size="small" checked={includeSecret} onChange={(event) => setIncludeSecret(event.target.checked)} />}
            label={<Typography sx={{ fontSize: 13.5 }} title={t('The passwords, client secrets and tokens of the connections in the pack are written into it, so the connections work where it is imported. Whoever holds the file reads them: clear the box for a pack handed to others.')}>
              {t('Include connection secrets')}</Typography>} />
        )}
      </Box>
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

// What a pack holds, before anything of it is written: the pack said (and its lock), on the left each thing with what it
// is to the workspace, on the right what is taken in. What is new, or here and different, is chosen to start with; what
// is the same is not, and cannot be. When something chosen is here already and differs, what becomes of it is asked
// where the workspace replaces anything (the input tool's resources: keep both chosen to start with); the main mode
// never replaces: it is taken in beside
export function PackImport({ pack = MAIN_PACK, seen, source, holder = '', onClose }) {
  const itemList = useMemo(() => packTreeOf(seen.entryList, t).map((item) => ({ ...item, name: entryNameOf(item, t) })), [seen]);
  const itemById = useMemo(() => new Map(itemList.map((item) => [item.id, item])), [itemList]);
  const whyNotOf = (item) => (item.why ? t(item.why) : STATE_NOTE[item.state] ? t(STATE_NOTE[item.state]) : '');
  const [chosenList, setChosenList] = useState(() => itemList.filter((item) => !item.isFolder && !whyNotOf(item)).map((item) => ({ id: item.id })));
  const [onConflict, setOnConflict] = useState('copy');
  const chosenItemList = chosenList.map((one) => itemById.get(one.id)).filter(Boolean);
  const differList = chosenItemList.filter((item) => item.state === 'differs');
  const keptBesideList = differList.filter((item) => !pack.isReplaceable || !item.canReplace);
  const replaceableList = pack.isReplaceable ? differList.filter((item) => item.canReplace) : [];
  const written = seen.manifest?.written ?? {};
  const missingName = [...new Set((seen.missingList ?? []).filter((one) => !one.isHere).map((one) => one.name))];
  const integrity = seen.integrity ?? { isLocked: false };
  const why = !itemList.length ? t('The pack holds nothing this version reads.') : !chosenList.length ? t('Tick what to take in on the left.') : '';
  const copied = seen.manifest?.copiedFrom;
  return (
    <FormDialog title={t('Import a pack')} width="lg" actionLabel={chosenList.length ? t('Import {count}', { count: chosenList.length }) : t('Import')} actionIcon={<ImportIcon />}
      busyKey={pack.importKey} isDisabled={Boolean(why)} actionWhy={why} onClose={onClose}
      onAction={() => pack.importPack(source, { onConflict, holder, pickList: chosenList.map((one) => one.id), nameBy: Object.fromEntries(chosenList.filter((one) => one.name).map((one) => [one.id, one.name])) })}
      lead={[seen.manifest?.name || seen.fileName, written.time ? t('written {time}', { time: timeShort(written.time) }) : '', seen.manifest?.description].filter(Boolean).join(' · ')}>
      {/* a locked pack: its lock, quietly, or the red warning of one changed since it was locked, before anything else */}
      <PackLock integrity={integrity}
        action={integrity.isLocked ? <ActionButton size="small" variant="text" icon={<LockOpenOutlined />} busyKey="pack-unlocked-copy" onClick={() => packUnlockedCopy(source, seen.manifest?.name)}>{t('Make an unlocked copy…')}</ActionButton> : null} />
      {copied && <Typography variant="body2" color="text.secondary">{t('An unlocked copy of the locked pack {name} (hash {hash}).', { name: copied.name || '', hash: String(copied.packHash ?? '').slice(0, 12) })}</Typography>}
      {seen.isResourceFile && <Typography variant="body2" color="text.secondary">{t('A resource file of a version before packs: read as a pack of one.')}</Typography>}
      <TreePick itemList={itemList} chosenList={chosenList} onChange={setChosenList} height={PICK_HEIGHT} titleSource="In the pack" titleChosen="Taken in" isRenamable
        emptySource="It holds nothing this version reads." emptyChosen="Nothing is taken in yet: tick things on the left."
        iconOf={entryIcon} whyNotOf={whyNotOf} textOf={(item) => (item.isFolder ? '' : t(PACK_STATE_LABEL[item.state] ?? ''))}
        chosenTextOf={(item) => (item.state === 'differs' ? t(pack.isReplaceable && onConflict === 'replace' && item.canReplace ? 'replaces the one here' : 'kept beside the one here') : t(PACK_STATE_LABEL[item.state] ?? ''))} />
      <Stack spacing={0.75} sx={NOTE_SX}>
        {(seen.refusedList ?? []).map((one) => <Alert key={one.file} severity="warning" sx={{ py: 0 }}>{t('{file} is not read: {why}', { file: one.file, why: one.why })}</Alert>)}
        {missingName.length > 0 && (
          <Alert severity="info" sx={{ py: 0 }}>{t('Named by what the pack holds, and neither in it nor here: {names}. What names them says so, and goes on.', { names: missingName.join(', ') })}</Alert>
        )}
        {(seen.noteList ?? []).map((note, index) => <Typography key={index} variant="caption" color="text.secondary" component="div">{t(note)}</Typography>)}
      </Stack>
      {differList.length > 0 && (
        <>
          {/* asked only when one of them can be replaced: a resource of the main mode never is */}
          {replaceableList.length > 0 && <Typography variant="subtitle2">{t('Here already, and different: {names}. What becomes of the ones here?', { names: differList.map((item) => item.name).join(', ') })}</Typography>}
          {replaceableList.length > 0 && (
            <ChoiceCards label={t('A resource already here')} value={onConflict} onChange={setOnConflict} columnCount={2}
              optionList={CONFLICT_CHOICE_LIST.filter((one) => one.value !== 'skip').map((one) => ({ value: one.value, label: t(one.label), description: t(one.description) }))} />
          )}
          <Typography variant="caption" color="text.secondary" component="div">
            {keptBesideList.length > 0 && `${t('A resource here is never replaced by a pack: {names} is taken in beside the one here, under an id of its own.', { names: keptBesideList.map((item) => item.name).join(', ') })} `}
            {t('To keep the one here alone, take the thing out of the right.')}
          </Typography>
        </>
      )}
    </FormDialog>
  );
}

// what an import said on its way (what was left out, what was kept beside), once it is done
export function PackImportNote({ result, onClose }) {
  const count = result.count ?? {};
  return (
    <FormDialog title={t('Imported, with notes')} width="md" onClose={onClose}
      lead={t('{added} added, {replaced} replaced, {copied} taken in beside, {same} left as they are', { added: count.added ?? 0, replaced: count.replaced ?? 0, copied: count.copied ?? 0, same: (count.same ?? 0) + (count.skipped ?? 0) })}>
      <PackLock integrity={result.integrity} />
      <Box sx={{ maxHeight: 360, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
        <Stack spacing={0.75}>{(result.noteList ?? []).map((note, index) => <Typography key={index} variant="body2" sx={{ overflowWrap: 'anywhere' }}>· {t(note)}</Typography>)}</Stack>
      </Box>
    </FormDialog>
  );
}

export const packDialogs = {
  'pack-export': (props) => <PackExport pack={MAIN_PACK} {...props} />,
  'pack-import': (props) => <PackImport pack={MAIN_PACK} {...props} />,
  'pack-note': PackImportNote,
};
