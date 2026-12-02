// The page of a scope (doc/dmt_core_scope.md#in-the-app): what it is a set of, under what it is kept,
// what uses it, its groups, and its items, each with what it finds in the database the scope is held
// against (found, several found, not found) and the groups it is in. Items are added from what was
// read (a tick list) or by names typed or pasted, taken out one by one or all those not found at
// once; an option set scope is derived from a table scope. A group is a subset of the items with a
// name: chosen in the row of the groups it narrows the items to its own, an item is put into groups
// from its row, and the items shown are put into a group together. Every form is one level down
// (ScopeDialog.jsx).
//
//   <ScopeDetail holder id />      holder: the id of the database or of the check plan it is kept under
import { useCallback, useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import IconButton from '@mui/material/IconButton';
import InputAdornment from '@mui/material/InputAdornment';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import EditNoteOutlined from '@mui/icons-material/EditNoteOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import LabelOutlined from '@mui/icons-material/LabelOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PlaylistAddOutlined from '@mui/icons-material/PlaylistAddOutlined';
import PlaylistRemoveOutlined from '@mui/icons-material/PlaylistRemoveOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import { ActionButton, ActionMenu, COMPACT_FIELD_SX, Empty, KeyValue, Page, PartCard, ResourceLink, Section, SelectField, StatusChip, TwoLine, timeShort } from '@wwf971/react-comp-misc/mui';
import { CardColumns } from '@wwf971/react-comp-misc/mui/CardColumns.jsx';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { Highlight, wordListOf } from '@wwf971/react-comp-misc/mui/NameTag.jsx';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { SteadyText } from '@wwf971/react-comp-misc/mui/SteadyText.jsx';
import { scopeDuplicate } from './scope-act.js';
import { CHOICE_KIND_LABEL, SCOPE_COUNT_TEXT, SCOPE_STATE_COLOR, SCOPE_STATE_LABEL, SCOPE_THING_LABEL, SCOPE_TYPE_LABEL, scopeFileOriginText, scopeGroupNameList, scopeRefText } from './scope-data.js';
import { fileKindList } from '../file/file-act.js';

const ROW_SHOWN_MAX = 400;
const STATE_FILTER_LIST = [['', 'All'], ['matched', 'Found'], ['missing', 'Not found'], ['ambiguous', 'Several found']];
// the row of the groups narrows the items to: every item (''), those in no group, or one group (its id)
const GROUP_NONE = ':none';

// what an item finds, in words: the names of what it found, with what is known of each
function FoundCell({ row, entryBy, type }) {
  if (row.state === 'missing') return <Typography component="span" variant="inherit" color="text.disabled">–</Typography>;
  return (
    <Stack spacing={0.25}>
      {row.matchList.slice(0, 6).map((logical) => {
        const entry = entryBy[logical] ?? { logical };
        const note = type === 'table' ? (entry.isRead ? t('{count} columns', { count: entry.columnCount ?? 0 }) : t('columns not read yet')) : t('{count} options', { count: entry.optionCount ?? 0 });
        return (
          <Box key={logical} sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75, minWidth: 0 }}>
            <Typography noWrap sx={{ fontSize: 13 }}>{entry.name || logical}</Typography>
            <Typography noWrap color="text.secondary" sx={{ fontSize: 12 }}>{logical}</Typography>
            <Typography noWrap color="text.secondary" sx={{ fontSize: 11.5, flex: 'none' }}>· {note}</Typography>
          </Box>
        );
      })}
      {row.matchList.length > 6 && <Typography variant="caption" color="text.secondary">{t('{count} more', { count: row.matchList.length - 6 })}</Typography>}
    </Stack>
  );
}

// a group of the row of groups: its name and how many items it holds, filled when it is the one chosen
function GroupChip({ label, count, isChosen, onClick }) {
  return (
    <Chip size="small" variant={isChosen ? 'filled' : 'outlined'} color={isChosen ? 'primary' : 'default'} onClick={onClick}
      label={<Box component="span" sx={{ display: 'inline-flex', gap: 0.75, alignItems: 'baseline' }}><SteadyText isBold={isChosen}>{label}</SteadyText><Box component="span" sx={{ fontSize: 11, opacity: 0.75, fontVariantNumeric: 'tabular-nums' }}>{count}</Box></Box>}
      sx={{ height: 24, fontSize: 12.5 }} />
  );
}

// the groups an item is in, and the menu putting it into groups or taking it out of them
function GroupCell({ row, groupList, onToggle, onNew }) {
  const [anchor, setAnchor] = useState(null);
  const mine = row.groupList ?? [];
  return (
    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, flexWrap: 'wrap', my: -0.25 }} onClick={(event) => event.stopPropagation()}>
      {groupList.filter((group) => mine.includes(group.id)).map((group) => <Chip key={group.id} size="small" variant="outlined" label={group.name} sx={{ height: 19, fontSize: 11.5, '& .MuiChip-label': { px: 0.75 } }} />)}
      <Tooltip title={t('Its groups')} disableInteractive>
        <IconButton size="small" aria-label={t('Its groups')} onClick={(event) => setAnchor(event.currentTarget)} sx={{ p: 0.25, color: 'text.disabled', '&:hover': { color: 'text.primary' } }}><LabelOutlined sx={{ fontSize: 16 }} /></IconButton>
      </Tooltip>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        {groupList.length === 0 && <MenuItem disabled sx={{ fontSize: 13 }}>{t('The scope has no group yet.')}</MenuItem>}
        {groupList.map((group) => (
          <MenuItem key={group.id} dense onClick={() => onToggle(row, group, !mine.includes(group.id))} sx={{ py: 0 }}>
            <Checkbox size="small" checked={mine.includes(group.id)} sx={{ p: 0.5, mr: 0.5 }} />{group.name}
          </MenuItem>
        ))}
        <Divider />
        <MenuItem dense onClick={() => { setAnchor(null); onNew(row); }}><AddOutlined sx={{ fontSize: 17, mr: 1 }} />{t('A new group holding it')}</MenuItem>
      </Menu>
    </Box>
  );
}

export const ScopeDetail = observer(function ScopeDetail({ holder, id }) {
  const [data, setData] = useState(null);
  const [database, setDatabase] = useState('');
  const [text, setText] = useState('');
  const [state, setState] = useState('');
  const [groupShown, setGroupShown] = useState('');
  const load = useCallback(() => store.call('scope/get', { holder, id, database }).then(setData).catch((error) => setData({ error: error.message })), [holder, id, database]);
  useEffect(() => { setData(null); setGroupShown(''); }, [holder, id]);
  useEffect(() => { load(); }, [load, store.refreshCount]);
  const scope = data?.scope;
  const wordList = useMemo(() => wordListOf(text), [text]);
  const rowList = useMemo(() => (scope?.itemList ?? []).map((item, index) => ({ ...item, index }))
    .filter((row) => (!state || row.state === state)
      && (!groupShown || (groupShown === GROUP_NONE ? !(row.groupList ?? []).length : (row.groupList ?? []).includes(groupShown)))
      && wordList.every((word) => `${row.logical ?? ''} ${row.name ?? ''} ${(row.matchList ?? []).join(' ')}`.toLowerCase().includes(word))), [scope, state, groupShown, wordList]);
  if (!data) return <Page kind="scope" title={store.graph.get(store.path)?.label ?? ''} lead={t('Reading…')} />;
  if (data.error) return <Page kind="scope" title={id} lead={data.error} />;
  const type = scope.type;
  const against = data.database;
  const groupList = scope.groupList ?? [];
  const groupChosen = groupList.find((one) => one.id === groupShown) ?? null;
  // a group chosen that is gone (removed in its form) narrows nothing any more
  if (groupShown && groupShown !== GROUP_NONE && !groupChosen) setGroupShown('');
  const param = { holder, id, database: against?.param ?? against?.id ?? '' };
  // the page is read again alone after a change of the scope; the rest of the app follows without being waited for
  const run = (key, api, more = {}, success) => store.run(key, async () => { const out = await store.call(api, { holder, id, ...more }); await load(); store.refresh().catch(() => {}); return out; }, success);
  const itemOf = (row) => ({ logical: row.logical, name: row.name });
  const itemRemove = (row) => run('scope-item-remove', 'scope/item/remove', { itemList: [itemOf(row)] });
  // an item moved among those shown is moved in the order of the scope, right beside the one it now stands
  // next to: the same place whichever group, search or state shows it. Shown moved at once, then read again
  const itemMove = (next, { row, to }) => {
    const beside = to + 1 < next.length ? { before: itemOf(next[to + 1]) } : { after: itemOf(next[to - 1]) };
    const besideRow = next[to + 1] ?? next[to - 1];
    const rest = scope.itemList.filter((one, index) => index !== row.index);
    const at = rest.indexOf(scope.itemList[besideRow.index]) + (beside.before ? 0 : 1);
    setData({ ...data, scope: { ...scope, itemList: [...rest.slice(0, at), scope.itemList[row.index], ...rest.slice(at)] } });
    run('scope-item-move', 'scope/item/move', { item: itemOf(row), ...beside });
  };
  const groupToggle = (row, group, isIn) => run('scope-group-item', 'scope/group/item/set', { group: group.id, itemList: [itemOf(row)], isIn });
  const groupNew = async (itemList) => {
    const out = await run('scope-group-create', 'scope/group/create', itemList ? { itemList } : {});
    if (out?.scope?.group) setGroupShown(out.scope.group.id);
  };
  const groupPut = (group, isIn) => run('scope-group-item', 'scope/group/item/set', { group: group.id, itemList: rowList.map(itemOf), isIn },
    (out) => t(isIn ? '{count} items put into {name}.' : '{count} items taken out of {name}.', { count: out.scope.changedCount, name: group.name }));
  const derive = scope.derive;
  const deriveScope = (data.scopeList ?? []).find((one) => one.id === derive?.scope);
  const menuList = [
    { id: 'type', label: 'Add by names…', icon: <EditNoteOutlined fontSize="small" /> },
    ...(type === 'table' ? [{ id: 'derive', label: 'Derive an option set scope…', icon: <AccountTreeOutlined fontSize="small" /> }] : []),
    ...(derive ? [{ id: 'derive-again', label: 'Derive it again', icon: <RefreshOutlined fontSize="small" /> }] : []),
    { id: 'missing', label: 'Take out what is not found', icon: <PlaylistRemoveOutlined fontSize="small" />, disabled: !scope.missingCount },
    { id: 'duplicate', label: 'Duplicate', icon: <ContentCopyOutlined fontSize="small" /> },
    // written as a file of its own, imported into any database or plan (doc/dmt_core_scope.md#a-scope-as-a-file)
    { id: 'export', label: 'Export…', icon: <SaveAltOutlined fontSize="small" /> },
    { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> },
  ];
  const menuChoose = (item) => {
    if (item.id === 'type') store.dialogOpen('scope-item-type', { ...param, type, group: groupChosen?.id ?? '' });
    if (item.id === 'derive') store.dialogOpen('scope-derive', { holder, id, name: scope.name, groupList: groupChosen ? [groupChosen.id] : [] });
    if (item.id === 'derive-again') run('scope-derive', 'scope/derive', { id: derive.scope, into: id, kind: derive.kind, database: param.database, groupList: derive.groupList ?? [] }, (out) => t(SCOPE_COUNT_TEXT.choice, { count: out.scope.itemCount }));
    if (item.id === 'missing') run('scope-missing', 'scope/missing/remove', { database: param.database }, (out) => t('{count} items taken out.', { count: out.scope.removedCount }));
    if (item.id === 'duplicate') scopeDuplicate(holder, id);
    if (item.id === 'export') store.dialogOpen('file-export', { resourceKey: `${holder}.scope.${id}`, name: scope.name, container: 'yaml', path: scope.path });
    if (item.id === 'remove') store.dialogOpen('scope-remove', { holder, id, name: scope.name, back: data.holder.path });
  };
  const isNarrowed = Boolean(text.trim() || state || groupShown);
  return (
    <Page kind="scope" path={scope.path} title={scope.name} isExample={scope.isExample} isWide
      badge={<>
        <Chip label={t(SCOPE_TYPE_LABEL[type] ?? type)} />
        {scope.itemCount === 0 ? <StatusChip status="pending" label={t('empty')} />
          : scope.missingCount ? <StatusChip status="warning" label={t('{count} not found', { count: scope.missingCount })} /> : against ? <StatusChip status="done" label={t('all found')} /> : null}
      </>}
      lead={scope.description || t(type === 'table'
        ? 'A set of tables: what is of concern. Each item names a table by its logical name, its display name, or both; held against what was read, it finds its table, or is said not found, and the rest goes on.'
        : 'A set of option sets: what is of concern. Each item names an option set by its name, its display name, or both; held against what was read, it finds its option set, or is said not found, and the rest goes on.')}
      action={<>
        <ActionButton icon={<PlaylistAddOutlined />} variant="contained" disabled={!against} disabledWhy={t('There is no database to take its names from yet.')} onClick={() => store.dialogOpen('scope-item-add', { ...param, type, group: groupChosen?.id ?? '' })}>{type === 'table' ? 'Add tables…' : 'Add option sets…'}</ActionButton>
        <ActionMenu label="More" icon={<MoreHoriz />} itemList={menuList} onChoose={menuChoose} />
      </>}>
      <CardColumns minWidth={340} sx={{ mt: 3.5 }}>
        <PartCard title="What it is">
          <KeyValue item={[
            ['Kept under', <ResourceLink key="holder" path={data.holder.path} />],
            ['A set of', t(SCOPE_THING_LABEL[type] ?? type)],
            ['Items', scope.itemCount],
            ['Groups', groupList.length ? groupList.map((one) => one.name).join(', ') : t('none')],
            derive ? ['Derived from', <Box key="derive" sx={{ minWidth: 0 }}>{deriveScope ? <ResourceLink path={`${data.holder.path}/scope/${derive.scope}`} /> : t('a table scope that is gone')}
              <Typography variant="caption" color="text.secondary" component="div">{[derive.groupList?.length && deriveScope ? scopeRefText(deriveScope.name, scopeGroupNameList(deriveScope, derive.groupList)) : '', t(CHOICE_KIND_LABEL[derive.kind] ?? derive.kind), timeShort(derive.time)].filter(Boolean).join(' · ')}</Typography></Box>] : null,
            scope.from?.file ? ['Imported from', scopeFileOriginText(scope.from, t, (kind) => fileKindList.list.find((one) => one.kind === kind)?.label ?? kind)] : null,
            scope.from && !scope.from.file ? ['Imported from', scope.fromInfo?.path || scope.fromInfo?.holderPath ? <ResourceLink key="from" path={scope.fromInfo.path || scope.fromInfo.holderPath} /> : t('a scope of a resource that is gone')] : null,
            ['Made', timeShort(scope.timeCreated)],
          ]} />
        </PartCard>
        <PartCard title="Held against"
          action={data.databaseList.length > 1 && (
            <SelectField isCompact label={t('Database')} value={param.database} onChange={setDatabase} fullWidth={false} sx={{ width: 220, flex: 'none' }}
              optionList={data.databaseList.map((one) => ({ value: one.param ?? one.id, label: one.param ? `${one.param} · ${one.name}` : one.name }))} />)}>
          {!against ? <Typography variant="body2" color="text.secondary">{t('Its holder has no database yet: nothing to hold it against.')}</Typography> : (
            <KeyValue item={[
              ['Database', <ResourceLink key="database" path={`/database/${against.id}`} />],
              ['Found', t(SCOPE_COUNT_TEXT[type], { count: scope.matchCount ?? 0 })],
              ['Not found', scope.missingCount ? t('{count} items', { count: scope.missingCount }) : t('none')],
              ['Read of the database', t(SCOPE_COUNT_TEXT[type], { count: data.entryCount })],
            ]} />
          )}
        </PartCard>
        <PartCard title="What uses it">
          {(data.useList ?? []).length === 0 ? <Typography variant="body2" color="text.secondary">{t('Nothing uses it yet. A migration check plan takes its tables or option sets of concern from a scope; a migration order is computed for one.')}</Typography> : (
            <Stack spacing={0.5} sx={{ maxHeight: 160, overflowY: 'auto' }}>
              {data.useList.map((one) => (
                <Box key={`${one.path}:${one.how}`} sx={{ minWidth: 0 }}>
                  <ResourceLink path={one.path} />
                  <Typography variant="caption" color="text.secondary" component="div" sx={{ pl: 3.5 }}>
                    {[t(one.how), one.groupList?.length ? scopeRefText(scope.name, scopeGroupNameList(scope, one.groupList)) : ''].filter(Boolean).join(' · ')}
                  </Typography>
                </Box>
              ))}
            </Stack>
          )}
        </PartCard>
      </CardColumns>
      <Section title={t('Items')}
        lead={against ? t('What the scope names, and what each finds in {database} as it was read. A name that finds nothing is kept: it may be there once the database is read again. A group is a subset of the items with a name: an item may be in several, and what names the scope may name its groups ({example}). The items stand in an order of the scope, one for all its groups: drag a row by its handle, or move it with its arrows.', { database: against.name, example: scopeRefText(scope.name, groupList.length ? groupList.slice(0, 2).map((one) => one.name) : [t('Group 1')]) })
          : t('What the scope names, in an order of its own: drag a row by its handle, or move it with its arrows.')}>
        {/* the groups: one chosen narrows the items to its own; its name and its removal stand beside it */}
        <Stack direction="row" spacing={0.75} useFlexGap sx={{ alignItems: 'center', flexWrap: 'wrap', mb: 1.25, minHeight: 30 }}>
          <Typography variant="caption" color="text.secondary" sx={{ mr: 0.5 }}>{t('Groups')}</Typography>
          <GroupChip label={t('All')} count={scope.itemCount} isChosen={!groupShown} onClick={() => setGroupShown('')} />
          {groupList.map((group) => <GroupChip key={group.id} label={group.name} count={group.itemCount} isChosen={groupShown === group.id} onClick={() => setGroupShown(groupShown === group.id ? '' : group.id)} />)}
          {groupList.length > 0 && <GroupChip label={t('In no group')} count={scope.ungroupedCount ?? 0} isChosen={groupShown === GROUP_NONE} onClick={() => setGroupShown(groupShown === GROUP_NONE ? '' : GROUP_NONE)} />}
          <Tooltip title={t('A new group, made at once: rename it then')} disableInteractive>
            <IconButton size="small" aria-label={t('New group')} onClick={() => groupNew()} sx={{ p: 0.375 }}><AddOutlined sx={{ fontSize: 18 }} /></IconButton>
          </Tooltip>
          {/* the places of the buttons of a group are kept while none is chosen: choosing one moves nothing */}
          <Box sx={{ display: 'inline-flex', gap: 0.25, visibility: groupChosen ? 'visible' : 'hidden' }}>
            <Tooltip title={t('Rename or describe the group…')} disableInteractive>
              <IconButton size="small" aria-label={t('Rename or describe the group…')} onClick={() => store.dialogOpen('scope-group', { holder, id, group: groupChosen.id })} sx={{ p: 0.375 }}><EditOutlined sx={{ fontSize: 16 }} /></IconButton>
            </Tooltip>
            <Tooltip title={t('Remove the group… (its items stay in the scope)')} disableInteractive>
              <IconButton size="small" aria-label={t('Remove the group…')} onClick={() => store.dialogOpen('scope-group-remove', { holder, id, group: groupChosen.id, name: groupChosen.name })} sx={{ p: 0.375 }}><DeleteOutline sx={{ fontSize: 17 }} /></IconButton>
            </Tooltip>
          </Box>
        </Stack>
        {scope.itemCount === 0 ? <Empty>{t(type === 'table' ? 'No item yet: add tables from those read, or by their names.' : 'No item yet: add option sets from those read, by their names, or derive them from a table scope.')}</Empty> : (
          <>
            <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 1.25 }}>
              <TextField value={text} onChange={(event) => setText(event.target.value)} placeholder={t('Find an item')} sx={{ width: 280, flex: 'none', ...COMPACT_FIELD_SX }}
                slotProps={{ input: { startAdornment: <InputAdornment position="start" sx={{ mr: 0.75 }}><SearchOutlined sx={{ fontSize: 17, color: 'text.secondary' }} /></InputAdornment> } }} />
              <ToggleButtonGroup exclusive size="small" value={state} onChange={(event, next) => setState(next ?? '')}>
                {STATE_FILTER_LIST.map(([value, label]) => <ToggleButton key={value} value={value} sx={{ textTransform: 'none', px: 1.25, py: 0.25, fontSize: 12.5 }}>{t(label)}</ToggleButton>)}
              </ToggleButtonGroup>
              <Typography variant="caption" color="text.secondary" noWrap sx={{ fontVariantNumeric: 'tabular-nums' }}>{t('{count} of {total}', { count: rowList.length, total: scope.itemCount })}</Typography>
              <Box sx={{ flex: 1 }} />
              {/* what is shown, put into a group together, or taken out of the one chosen */}
              {groupChosen && <ActionButton disabled={rowList.length === 0} disabledWhy={t('None is shown.')} busyKey="scope-group-item" onClick={() => groupPut(groupChosen, false)}>{t('Take those shown out of {name}', { name: groupChosen.name })}</ActionButton>}
              <ActionMenu label={isNarrowed ? 'Put those shown into a group' : 'Put every item into a group'} icon={<LabelOutlined sx={{ fontSize: 19 }} />} disabled={rowList.length === 0 || groupList.length === 0}
                itemList={groupList.filter((group) => group.id !== groupShown).map((group) => ({ id: group.id, label: group.name }))} onChoose={(item) => groupPut(groupList.find((one) => one.id === item.id), true)} />
            </Stack>
            <Box sx={{ height: 520, overflowY: 'auto', overscrollBehaviorY: 'contain' }}>
              <ReorderTable tableId="scope-item" rowList={rowList.slice(0, ROW_SHOWN_MAX)} rowKey={(row) => `${row.logical ?? ''}:${row.name ?? ''}`} empty="Nothing by these words."
                onReorder={itemMove} disabledWhy={store.busy['scope-item-move'] ? t('Wait until it is done.') : ''} labelOf={(row) => row.name || row.logical} orderTitle="Order"
                columnList={[
                  { key: 'place', title: '#', isNum: true, render: (row) => row.index + 1 },
                  { key: 'item', title: 'As written', render: (row) => <TwoLine main={<Highlight text={row.name || row.logical} wordList={wordList} />} sub={row.name && row.logical ? <Highlight text={row.logical} wordList={wordList} /> : t(row.logical ? 'a logical name' : 'a display name')} /> },
                  { key: 'state', title: 'State', isNoWrap: true, render: (row) => (row.state ? <StatusChip label={SCOPE_STATE_LABEL[row.state]} color={SCOPE_STATE_COLOR[row.state]} /> : '') },
                  { key: 'found', title: 'Finds', render: (row) => (row.matchList ? <FoundCell row={row} entryBy={data.entryByLogical ?? {}} type={type} /> : '') },
                  { key: 'group', title: 'Groups', render: (row) => <GroupCell row={row} groupList={groupList} onToggle={groupToggle} onNew={(one) => groupNew([itemOf(one)])} /> },
                  { key: 'do', title: '', isNoWrap: true, render: (row) => (
                    <Tooltip title={t('Take it out of the scope, and of its groups')} disableInteractive>
                      <IconButton size="small" sx={{ my: -0.5 }} onClick={() => itemRemove(row)}><CloseOutlined sx={{ fontSize: 17 }} /></IconButton>
                    </Tooltip>) },
                ]} />
              {rowList.length > ROW_SHOWN_MAX && <Typography variant="caption" color="text.secondary" component="div" sx={{ p: 1 }}>{t('{count} more: type to narrow', { count: rowList.length - ROW_SHOWN_MAX })}</Typography>}
            </Box>
          </>
        )}
      </Section>
    </Page>
  );
});
