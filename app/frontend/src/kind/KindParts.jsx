// What the page of any resource shows the same way (doc/dmt_core_resource.md#in-the-app): what it holds (its
// items, each saying how it came to be), what was done (its executions, each with what it took and gave, held
// against what is there: found, changed, gone) and what it wrote for people (its special exports, never held).
//
//   useKindHome(resource)        { itemList, executionList, recordList, error } of a resource, read again whenever
//                                everything is; null while it is read
//   originTextOf(item)           how an item came to be, in a few words
//   RefText({ said })            what something took or gave ({ ref, state, why }): its name, a link where the app
//                                has a page for it, said gone or changed
//   ItemTable, ExecutionTable, ExportRecordTable     the three lists
//   KindLists                    what it holds and what was done, for the page of a resource of the core
//   PluginHome                   the landing page of a plugin, built of them
//   kindDialogs                  the forms they open (view/Dialog.jsx)
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import SaveAltOutlined from '@mui/icons-material/SaveAltOutlined';
import { ActionMenu, DataTable, FormDialog, NameCell, Page, ResourceLink, RowActions, Section, StatusChip, TimeText, TwoLine, sizeText } from '@wwf971/react-comp-misc/mui';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { act } from '../view/dialog-act.js';
import { executionList, exportRecordList, itemFileSave, itemList, kindListGet, kindOf, refPathOf, typeLabelOf } from './kind-act.js';

const TIME_SAMPLE = '0000-00-00 00:00:00 +00';
const STATE_STATUS = { running: 'running', done: 'done', failed: 'failed', cancelled: 'stopped', interrupted: 'interrupted' };
const STATE_LABEL = { running: 'running', done: 'done', failed: 'failed', cancelled: 'cancelled', interrupted: 'interrupted' };

export function useKindHome(resource) {
  const [home, setHome] = useState(null);
  useEffect(() => {
    let isCurrent = true;
    Promise.all([kindListGet(), itemList(resource), executionList(resource), exportRecordList(resource)])
      .then(([, items, executions, records]) => { if (isCurrent) setHome({ itemList: items, executionList: executions, recordList: records }); })
      .catch((error) => { if (isCurrent) setHome({ error: error.message, itemList: [], executionList: [], recordList: [] }); });
    return () => { isCurrent = false; };
  }, [resource.kind, resource.id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  return home;
}

export function originTextOf(item) {
  const origin = item?.origin ?? {};
  if (origin.by === 'execution') return item.isOriginThere === false ? t('made by a run removed since') : t('made by a run here');
  if (origin.by === 'file') return t('loaded from {file}', { file: origin.file?.name ?? t('a file') });
  if (origin.by === 'copy') return t('copied from {name}', { name: origin.from?.name ?? origin.from?.resource?.name ?? '' });
  if (origin.by === 'person') return t('made by a person');
  return '';
}

// a thing named by a reference, held against what is there: gone is said and never an error
export const RefText = observer(function RefText({ said, owner }) {
  const ref = said?.ref ?? said?.item ?? {};
  const name = ref.name || ref.item || '';
  // who holds it is said, unless it is the resource whose page this is (owner)
  const holder = owner && ref.resource?.kind === owner.kind && ref.resource?.id === owner.id ? '' : ref.resource?.name ?? '';
  const isGone = said?.state === 'gone' || said?.state === 'unreached';
  const path = isGone ? '' : refPathOf(ref);
  // a thing with a page of its own in the tool shown is named as every resource is: its mark and its name, a link
  const isLinked = Boolean(path) && Boolean(store.graph.get(path) ?? store.graphTool.get(path));
  const holderText = holder && holder !== name ? <Typography component="span" variant="inherit" color="text.secondary">{` · ${holder}`}</Typography> : null;
  const mark = isGone ? ` (${t('gone')})` : said?.state === 'changed' ? ` (${t('changed since')})` : '';
  return (
    <Tooltip title={said?.why ?? ''} disableInteractive>
      <Box component="span" sx={{ fontSize: 13, minWidth: 0 }}>
        {isLinked ? <ResourceLink path={path} />
          : <Box component="span" sx={{ color: isGone ? 'text.disabled' : 'inherit', textDecoration: isGone ? 'line-through' : 'none' }}>{name}</Box>}
        {holderText}
        {mark && <Typography component="span" variant="inherit" color={isGone ? 'text.disabled' : 'warning.main'}>{mark}</Typography>}
      </Box>
    </Tooltip>
  );
});

const RefList = ({ list, owner, empty = '' }) => (list.length === 0 ? <Typography component="span" variant="inherit" color="text.secondary">{empty}</Typography>
  : <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.25, minWidth: 0 }}>{list.map((one, index) => <RefText key={`${one.name ?? ''}:${index}`} said={one} owner={owner} />)}</Box>);

// moreList: what else the menu of an item offers, before what every item has: [{ id, label, icon, start(item) }];
// isRemovable false: what a resource of the core holds is removed on its own page, its own way
function ItemMore({ resource, item, moreList = [], isRemovable = true }) {
  return (
    <ActionMenu label="More" icon={<MoreHoriz />} itemList={[
      ...moreList.map(({ id, label, icon }) => ({ id, label, icon })),
      { id: 'file', label: 'Save as a file…', icon: <SaveAltOutlined fontSize="small" /> },
      ...(isRemovable ? [{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }] : []),
    ]} onChoose={(chosen) => {
      if (chosen.id === 'file') store.run(`kind-item-file:${item.id}`, () => itemFileSave(resource, item.id, item.name));
      else if (chosen.id === 'remove') store.dialogOpen('kind-item-remove', { resource, item: item.id, name: item.name, type: item.type });
      else moreList.find((one) => one.id === chosen.id)?.start(item);
    }} />
  );
}

// the items a resource holds; onOpen(item): what a click on one does (none: its row is no button)
export const ItemTable = observer(function ItemTable({ resource, itemList: rowList, tableId = 'kind-item', onOpen, isTypeShown = true, empty = 'It holds nothing yet.', moreList, isRemovable = true }) {
  return (
    <DataTable tableId={tableId} rowList={rowList} rowKey={(row) => row.id} onRowClick={onOpen ? (row) => onOpen(row) : undefined} empty={empty}
      columnList={[
        { key: 'name', title: 'Name', render: (row) => <NameCell name={row.name || row.id} /> },
        ...(isTypeShown ? [{ key: 'type', title: 'What it is', isNoWrap: true, render: (row) => t(typeLabelOf(row.type, resource.kind)) }] : []),
        { key: 'origin', title: 'How it came to be', render: (row) => <TwoLine main={originTextOf(row)} sub={row.text ? t(row.text) : ''} /> },
        { key: 'time', title: 'Since', isNoWrap: true, widthSample: TIME_SAMPLE, render: (row) => <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}><TimeText value={row.time} /></Box> },
        { key: 'do', title: '', isNoWrap: true, render: (row) => <RowActions slotList={[{ key: 'more', node: <ItemMore resource={resource} item={row} moreList={moreList} isRemovable={isRemovable} /> }]} /> },
      ]} />
  );
});

// the executions a resource keeps: each run of an action, with what it took and gave
export const ExecutionTable = observer(function ExecutionTable({ resource, executionList: rowList, tableId = 'kind-execution', empty = 'Nothing was done yet.' }) {
  const actionLabelOf = (id) => (kindOf(resource.kind)?.actionList ?? []).find((one) => one.id === id)?.label ?? id;
  return (
    <DataTable tableId={tableId} rowList={rowList} rowKey={(row) => row.id} empty={empty}
      columnList={[
        // what was done says its own name where it has one (a scan of a database: the scan), else its action's
        { key: 'action', title: 'What was done', render: (row) => <TwoLine main={t(row.label || actionLabelOf(row.action))} sub={row.state === 'failed' ? row.error ?? '' : ''} /> },
        { key: 'state', title: 'State', isNoWrap: true, render: (row) => <StatusChip status={STATE_STATUS[row.state] ?? row.state} label={STATE_LABEL[row.state] ?? row.state} /> },
        { key: 'took', title: 'What it took', render: (row) => <RefList list={row.inputList ?? []} owner={resource} empty={t('nothing')} /> },
        { key: 'gave', title: 'What it gave', render: (row) => <RefList list={row.outputList ?? []} owner={resource} empty={t('nothing')} /> },
        { key: 'time', title: 'When', isNoWrap: true, widthSample: TIME_SAMPLE, render: (row) => <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}><TimeText value={row.time} /></Box> },
        // one kept by Activity goes with its log, never alone: no menu
        { key: 'do', title: '', isNoWrap: true, render: (row) => (
          <RowActions slotList={[{ key: 'more', node: row.keptBy ? null : (
            <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]}
              onChoose={() => store.dialogOpen('kind-execution-remove', { resource, execution: row.id, name: t(row.label || actionLabelOf(row.action)) })} />) }]} />) },
      ]} />
  );
});

// what a resource wrote for people: a record of each special export, never the file
export const ExportRecordTable = observer(function ExportRecordTable({ resource, recordList: rowList, tableId = 'kind-export-record', empty = 'Nothing was exported yet.' }) {
  const exportLabelOf = (id) => (kindOf(resource.kind)?.exportList ?? []).find((one) => one.id === id)?.label ?? id;
  return (
    <DataTable tableId={tableId} rowList={rowList} rowKey={(row) => row.id} empty={empty}
      columnList={[
        { key: 'export', title: 'Written as', isNoWrap: true, render: (row) => t(exportLabelOf(row.export)) },
        { key: 'item', title: 'Of', render: (row) => <RefText said={row} owner={resource} /> },
        { key: 'file', title: 'File', render: (row) => <TwoLine main={row.fileName} sub={sizeText(row.size)} /> },
        { key: 'time', title: 'When', isNoWrap: true, widthSample: TIME_SAMPLE, render: (row) => <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}><TimeText value={row.time} /></Box> },
      ]} />
  );
});

// ---------- the two lists every resource has

// What it holds and what was done, the same on the page of every kind (doc/dmt_core_resource.md#in-the-app): under
// what the page of a resource of the core shows of its own. What it holds is listed when its kind holds anything;
// an item with a page of its own opens it.
export const KindLists = observer(function KindLists({ resource }) {
  const home = useKindHome(resource);
  const declared = kindOf(resource.kind);
  const boxSx = { maxHeight: 280, overflowY: 'auto', overscrollBehaviorY: 'contain' };
  const isKeptByActivity = !declared?.isPlugin;
  const open = (item) => { const path = refPathOf(item.ref); if (path) store.go(path); };
  return (
    <>
      {(declared?.holdList?.length ?? 0) > 0 && (
        <Section title={t('What it holds')} lead={t('Everything it holds, each saying what it is and how it came to be. One with a page of its own opens it.')}>
          <Box sx={boxSx}><ItemTable resource={resource} itemList={home?.itemList ?? []} onOpen={open} isRemovable={Boolean(declared?.isPlugin)} empty={home ? 'It holds nothing yet.' : 'Reading…'} /></Box>
        </Section>
      )}
      <Section title={t('What was done')} lead={t(isKeptByActivity
        ? 'Everything done on it, the latest first, with what each gave. Activity keeps it: it goes when the log of Activity is cleared.'
        : 'Everything done on it, the latest first, with what each took and gave.')}>
        <Box sx={boxSx}><ExecutionTable resource={resource} executionList={home?.executionList ?? []} empty={home ? 'Nothing was done yet.' : 'Reading…'} /></Box>
      </Section>
    </>
  );
});

// ---------- the page of a plugin: what every one shows the same way

// The landing page of a plugin: its own sections (the items it holds, by type: sectionList), then what was done
// and what it wrote for people, when its kind has actions and special exports.
//   sectionList   [{ type, title, lead, empty, tableId?, onOpen?, moreList?, isOriginShown? }]
export const PluginHome = observer(function PluginHome({ ctx, resource, kind, title, lead, action, sectionList = [], doneLead, exportLead }) {
  const home = useKindHome(resource);
  const declared = kindOf(resource.kind);
  const held = home?.itemList ?? [];
  const boxSx = { overflowY: 'auto', overscrollBehaviorY: 'contain' };
  return (
    <Page kind={kind} path={ctx.path} title={t(title)} lead={t(lead)} isWide action={action}>
      {home?.error && <Alert severity="error" sx={{ mt: 2 }}>{home.error}</Alert>}
      {sectionList.map((one) => (
        <Section key={one.type} title={t(one.title)} lead={t(one.lead)}>
          <Box sx={{ ...boxSx, maxHeight: 320 }}>
            <ItemTable resource={resource} itemList={held.filter((item) => item.type === one.type)} tableId={one.tableId ?? 'kind-item'} isTypeShown={false} onOpen={one.onOpen} moreList={one.moreList}
              empty={home ? one.empty : 'Reading…'} />
          </Box>
        </Section>
      ))}
      {(declared?.actionList?.length ?? 0) > 0 && (
        <Section title={t('What was done')} lead={t(doneLead)}>
          <Box sx={{ ...boxSx, maxHeight: 320 }}><ExecutionTable resource={resource} executionList={home?.executionList ?? []} empty={home ? 'Nothing was done yet.' : 'Reading…'} /></Box>
        </Section>
      )}
      {(declared?.exportList?.length ?? 0) > 0 && (
        <Section title={t('Exports written')} lead={t(exportLead)}>
          <Box sx={{ ...boxSx, maxHeight: 240 }}><ExportRecordTable resource={resource} recordList={home?.recordList ?? []} empty={home ? 'Nothing was exported yet.' : 'Reading…'} /></Box>
        </Section>
      )}
    </Page>
  );
});

// ---------- the forms

function ItemRemove({ resource, item, name, go, onClose }) {
  return (
    <FormDialog title={t('Remove {name}?', { name: name || item })} actionLabel={t('Remove')} actionColor="error" busyKey="kind-item-remove" onClose={onClose}
      lead={t('Only this goes. What was made from it stays, and says that what it took is gone.')}
      onAction={() => act('kind-item-remove', () => store.call('item/remove', { resource, item }), { go })} />
  );
}

function ExecutionRemove({ resource, execution, name, onClose }) {
  return (
    <FormDialog title={t('Remove this record of {name}?', { name })} actionLabel={t('Remove')} actionColor="error" busyKey="kind-execution-remove" onClose={onClose}
      lead={t('Only the record of the run goes. What it gave stays, and says that its run was removed.')}
      onAction={() => act('kind-execution-remove', () => store.call('execution/remove', { resource, execution }))} />
  );
}

export const kindDialogs = { 'kind-item-remove': ItemRemove, 'kind-execution-remove': ExecutionRemove };
