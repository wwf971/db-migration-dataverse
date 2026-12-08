// The pieces every page of Migration check input shares (doc/chk_impl_input_ui.md): the name of a resource
// (greyed while it has none), what it still lacks as a chip and as lines, its buttons (Excel, a pack, a
// copy, removing it), one resource read from the backend, what names it.
import { useEffect, useRef, useState } from 'react';
import Alert from '@mui/material/Alert';
import Autocomplete from '@mui/material/Autocomplete';
import Box from '@mui/material/Box';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import ButtonBase from '@mui/material/ButtonBase';
import Stack from '@mui/material/Stack';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import GridOnOutlined from '@mui/icons-material/GridOnOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { ActionButton, ActionMenu, Page, ResourceIcon, Section, StatusChip, TwoLine } from '@wwf971/react-comp-misc/mui';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { inputDuplicate } from './check-input-act.js';
import { INPUT_KIND_LABEL, INPUT_KIND_LABEL_MANY, INPUT_NODE_KIND, inputNameOf, inputPath, problemCountText, problemStatusOf, problemText } from './check-input-data.js';

// the name of a resource of the input tool, greyed while it has none of its own
export function InputName({ resource }) {
  const isNamed = Boolean(resource?.nameShown || resource?.name || resource?.tableBySide?.source?.logical || resource?.tableBySide?.target?.logical || resource?.source?.table || resource?.target?.table);
  return <Box component="span" sx={isNamed ? undefined : { color: 'text.disabled' }}>{inputNameOf(resource, t)}</Box>;
}

// what a resource still lacks, as a chip: nothing when it lacks nothing
export function ProblemChip({ one }) {
  const status = problemStatusOf(one);
  if (!status) return null;
  return <StatusChip status={status === 'failed' ? 'error' : 'warning'} label={problemCountText(one, t)} />;
}

// the ⋯ of a resource: a copy of it, it removed. Removing asks first, saying what names it
export function InputMoreMenu({ kind, id, name, usedByList = [] }) {
  return (
    <ActionMenu label="More" icon={<MoreHoriz />} itemList={[
      { id: 'duplicate', label: 'Duplicate', icon: <ContentCopyOutlined fontSize="small" /> },
      { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> },
    ]} onChoose={(item) => (item.id === 'duplicate' ? inputDuplicate(kind, id) : store.dialogOpen('check-input-remove', { kind, id, name, usedByList }))} />
  );
}

// the buttons every page of a resource has: written as Excel, exported (the panel preparing a pack, with it in
// the pack to start with and the pack named after it), the rest behind ⋯
export function InputPageAction({ detail }) {
  const { resource } = detail;
  const name = inputNameOf({ ...resource, nameShown: detail.nameShown }, t);
  return (
    <>
      <ActionButton icon={<GridOnOutlined />} onClick={() => store.dialogOpen('check-input-excel', { resource: { ...resource, nameShown: detail.nameShown } })}>Excel…</ActionButton>
      <ActionButton icon={<SaveAltOutlined />} onClick={() => store.dialogOpen('check-input-pack-export', { chosenList: [{ kind: resource.kind, id: resource.id }], name })}>Export…</ActionButton>
      <InputMoreMenu kind={resource.kind} id={resource.id} name={name} usedByList={detail.usedByList} />
    </>
  );
}

// one resource read from the backend, again whenever everything is read again: { resource, nameShown, problemList, usedByList, namedList } | { error }
export function useInputDetail(kind, id) {
  const [detail, setDetail] = useState(null);
  useEffect(() => { setDetail(null); }, [kind, id]);
  useEffect(() => {
    let isCurrent = true;
    store.call('check-input/resource/get', { kind, id }).then((out) => { if (isCurrent) setDetail(out); }).catch((error) => { if (isCurrent) setDetail({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [kind, id, store.refreshCount]);
  return detail;
}

// the page of a resource while it is read, or when it is not there
export function InputPageState({ kind, id, detail }) {
  const node = store.graph.get(inputPath(kind, id));
  if (!detail) return <Page kind={INPUT_NODE_KIND[kind]} title={t(node?.label ?? '…')} lead={t('Reading…')} />;
  return <Page kind={INPUT_NODE_KIND[kind]} title={t(INPUT_KIND_LABEL[kind])} lead={detail.error} action={<ActionButton onClick={() => store.go(inputPath(kind))}>{t(INPUT_KIND_LABEL_MANY[kind])}</ActionButton>} />;
}

// what names a resource: the plans running an action, the actions going through a mapping
export function UsedBySection({ usedByList }) {
  if (!usedByList?.length) return null;
  return (
    <Section title={t('Used by')}>
      <Stack spacing={0.25} sx={{ alignItems: 'flex-start' }}>
        {usedByList.map((one) => (
          <ButtonBase key={`${one.kind}:${one.id}`} onClick={() => store.go(inputPath(one.kind, one.id))} sx={{ gap: 1, px: 0.75, py: 0.5, borderRadius: 1, fontSize: 13.5, '&:hover': { bgcolor: 'action.hover' } }}>
            <ResourceIcon kind={INPUT_NODE_KIND[one.kind]} size={22} />{one.name}
          </ButtonBase>
        ))}
      </Stack>
    </Section>
  );
}

// what a part of a resource still lacks, as lines under the title of its section: an error in red, a thing to look at in amber
export function ProblemLines({ problemList }) {
  if (!problemList?.length) return null;
  return (
    <Stack spacing={0.5} sx={{ mb: 1.25 }}>
      {problemList.map((one, index) => <Alert key={index} severity={one.level === 'error' ? 'error' : 'warning'} sx={{ py: 0 }}>{problemText(one, t)}</Alert>)}
    </Stack>
  );
}

// ---------- a table found by words in a database of the input workspace (check-input/table/search)

const SEARCH_DELAY_MS = 220;

// A table of a database found by a part of its name: the field, and under it a line saying what the search
// found (there in every state, so nothing under it moves). value: { logical, name } | null. An autocomplete
// and nothing more: what is chosen is a name, the database is never kept with it
// search(database, text, limit): who is asked (none: the databases of the input workspace, check-input/table/search)
const inputTableSearch = (database, text, limit) => store.call('check-input/table/search', { database, text, limit });
export function TableSearchField({ database, value, onChange, label = 'Table: type a part of its name', search = inputTableSearch }) {
  // what the field shows (the name of the table chosen, or what is being typed) and the words searched by:
  // a table chosen shows its name, and the list under it stays the whole list until something is typed again
  const [shown, setShown] = useState('');
  const [text, setText] = useState('');
  const [found, setFound] = useState(null);
  const timer = useRef(null);
  useEffect(() => { setText(''); setFound(null); }, [database]);
  useEffect(() => {
    if (!database) return undefined;
    let isCurrent = true;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      search(database, text, 60).then((out) => { if (isCurrent) setFound(out); }).catch((error) => { if (isCurrent) setFound({ error: error.message, tableList: [] }); });
    }, SEARCH_DELAY_MS);
    return () => { isCurrent = false; clearTimeout(timer.current); };
  }, [database, text]);
  const optionList = found?.tableList ?? [];
  return (
    <Box>
      <Autocomplete options={optionList} value={value} inputValue={shown} filterOptions={(list) => list} isOptionEqualToValue={(one, other) => one.logical === other.logical}
        getOptionLabel={(one) => (one.name && one.name !== one.logical ? `${one.name} (${one.logical})` : one.logical)} noOptionsText={t(found ? 'No table by these words.' : 'Reading…')}
        onInputChange={(event, next, reason) => { setShown(next); setText(reason === 'input' ? next : ''); }} onChange={(event, table) => onChange(table)}
        renderOption={(props, one) => { const { key, ...rest } = props; return <Box component="li" key={key} {...rest}><TwoLine main={one.name || one.logical} sub={one.logical} /></Box>; }}
        renderInput={(params) => <TextField {...params} label={t(label)} slotProps={{ inputLabel: { shrink: true } }} />} />
      <Typography variant="caption" color={found?.error || (found && !found.isListed) ? 'warning.main' : 'text.secondary'} component="div" sx={{ mt: 0.5, minHeight: 34, fontVariantNumeric: 'tabular-nums' }}>
        {found?.error ? found.error : !found ? '' : !found.isListed ? t('The table names of this database are not listed yet: open the database and scan its table names, or write the table by hand.')
          : t('{match} of {count} tables by these words; the first {shown} listed', { match: found.matchCount, count: found.count, shown: optionList.length })}
      </Typography>
    </Box>
  );
}
