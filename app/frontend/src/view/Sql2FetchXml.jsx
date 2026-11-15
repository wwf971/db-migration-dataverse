// The tool SQL to FetchXML (doc/s2f_impl_ui.md): a SELECT statement written at
// the left, the FetchXML query asking for the same rows at the right, what could not be said under
// them. Its pages stand under /sql2fetchxml:
//
//   /sql2fetchxml                       the root of the tool: the first playground is shown
//   /sql2fetchxml/playground            the overview of the playgrounds (it holds none: it points at each)
//   /sql2fetchxml/fetchxml              the conversion SQL to FetchXML: its playground, its queries
//   /sql2fetchxml/fetchxml/playground   SQL written with nothing kept, as a FetchXML query; saved as a query
//   /sql2fetchxml/csharp                the conversion T-SQL to C#
//   /sql2fetchxml/csharp/playground     T-SQL written with nothing kept, as a C# program (view/Tsql2Csharp.jsx)
//   /sql2fetchxml/query        the queries kept and their groups
//   /sql2fetchxml/query/{id}   a query: its text, saved as versions; its name, description, metadata, group
//   /sql2fetchxml/group/{id}   a group: the queries in it
//
// A text is written as one of two things, its target: a FetchXML query, or, when one query cannot say
// it (a T-SQL batch, a pivot, a computed column), a C# program running the queries it needs. The two
// stand in the same place beside the text, and a query kept says which it is.
//
// What is typed about a query (its name, its metadata) is typed in a dialog (Sql2FetchXmlDialog.jsx).
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import ArticleOutlined from '@mui/icons-material/ArticleOutlined';
import BookmarkAddOutlined from '@mui/icons-material/BookmarkAddOutlined';
import BugReportOutlined from '@mui/icons-material/BugReportOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutlined from '@mui/icons-material/DeleteOutlined';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import HistoryOutlined from '@mui/icons-material/HistoryOutlined';
import InfoOutlined from '@mui/icons-material/InfoOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import SaveOutlined from '@mui/icons-material/SaveOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import UndoOutlined from '@mui/icons-material/UndoOutlined';
import WarningAmberOutlined from '@mui/icons-material/WarningAmberOutlined';
import { CodeEditor } from '../components/CodeEditor.jsx';
import { LogList, textCopy } from '../components/LogList.jsx';
import { PanelSplit } from '../components/PanelSplit.jsx';
import { ActionButton, COMPACT_FIELD_SX, DataTable, Page, RenameButton, ResourceIcon, ResourceLink, Section, SelectField, StatusChip, timeShort } from '../components/index.jsx';
import { t, tc } from '../i18n.js';
import { pathSegmentList } from '../resource.js';
import { FEATURE_PATH, PLAYGROUND_PATH, SCRATCH, SCRATCH_CSHARP, sqlStore } from '../sql2fetchxml-store.js';
import { KIND_LABEL, contextFileName, problemTextOf, textFileSave } from '../sql2fetchxml-context.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { CsharpAction, CsharpBody, CsharpTakeButton, FlashLayer, TranslatedAt, csharpStateOf } from './Tsql2Csharp.jsx';

export const Sql2FetchXmlView = observer(function Sql2FetchXmlView() {
  const [, kind, id] = pathSegmentList(store.path);
  if (kind === 'query' && id) return <QueryPage key={id} id={id} />;
  if (kind === 'group' && id) return <GroupPage id={id} />;
  const feature = FEATURE_BY_ID[kind];
  if (feature && id === 'playground') return feature.target === 'csharp' ? <CsharpScratchPage /> : <ScratchPage />;
  if (feature && !id) return <FeaturePage target={feature.target} />;
  if (kind === 'playground' && !id) return <PlaygroundListPage />;
  // the queries of every conversion had a page of their own: they stand under their conversion now
  if (kind === 'query') return <PathReplace path={FEATURE_PATH.fetchxml} />;
  // the root of the tool opens the first playground; a path of an older design, the playground it was
  return <PathReplace path={kind === 'tsql2csharp' || id === 'csharp' ? PLAYGROUND_PATH.csharp : PLAYGROUND_PATH.fetchxml} />;
});

// the conversions, by the segment of their path
const FEATURE_BY_ID = { fetchxml: { target: 'fetchxml', kind: 'sql2fetchxml' }, csharp: { target: 'csharp', kind: 'tsql2csharp' } };

function PathReplace({ path }) {
  useEffect(() => { store.pathReplace(path); }, [path]);
  return null;
}

// A conversion: what it writes, its playground (first, as in the side panel), and the queries kept
// that are written as it, each made at once from here
const FeaturePage = observer(function FeaturePage({ target }) {
  const node = store.graph.get(FEATURE_PATH[target]);
  const queryList = store.sqlQueryList.filter((one) => (one.target ?? 'fetchxml') === target);
  const groupList = store.sqlGroupList.filter((one) => one.target === target);
  const groupById = new Map(groupList.map((one) => [one.id, one]));
  const isCsharp = target === 'csharp';
  return (
    <Page kind={FEATURE_BY_ID[target].kind} title={t(node?.label ?? '')}
      lead={t(isCsharp ? 'T-SQL that ran on the SQL Server of the database, a statement or a whole batch, written as a C# program that runs the FetchXML queries it needs and computes the rest.'
        : 'A SELECT statement written as the FetchXML query asking for the same rows.')}>
      <Section title={t('Playground')}>
        <DataTable tableId="sql-playground" rowList={[store.graph.get(PLAYGROUND_PATH[target])].filter(Boolean)} rowKey={(row) => row.path} onRowClick={(row) => store.go(row.path)}
          columnList={[{ key: 'label', title: 'Playground', render: (row) => <ResourceLink path={row.path} /> }, { key: 'text', title: 'Writes', render: (row) => t(row.text) }]} />
      </Section>
      {/* the queries kept and their groups, as they stand in the side panel under the playground: put in order there */}
      <Section title={t(isCsharp ? 'Queries written as a C# program' : 'Queries written as FetchXML')}
        action={<>
          <ActionButton icon={<AddOutlined />} busyKey="sql-query-create" onClick={() => sqlStore.queryNew(target)}>{isCsharp ? 'New C# program' : 'New FetchXML query'}</ActionButton>
          <ActionButton icon={<AddOutlined />} busyKey="sql-group-create" onClick={() => sqlStore.groupNew(target)}>New group</ActionButton>
        </>}>
        <DataTable tableId="sql-query" rowList={queryList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)} empty="No query is kept yet: write one in the playground, and save it."
          columnList={[QUERY_COLUMN_LIST[0], { key: 'group', title: 'Group', render: (row) => (groupById.get(row.group) ? <ResourceLink path={groupById.get(row.group).path} /> : '') }, ...QUERY_COLUMN_LIST.slice(2)]} />
      </Section>
      {groupList.length > 0 && (
        <Section title={t('Groups')}>
          <DataTable tableId="sql-group" rowList={groupList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)}
            columnList={[{ key: 'name', title: 'Name', render: (row) => <ResourceLink path={row.path} /> }, { key: 'description', title: 'Description' }, { key: 'queryCount', title: 'Queries', isNum: true }]} />
        </Section>
      )}
    </Page>
  );
});

// The overview of the playgrounds: each, with the conversion it stands under. It holds none of
// them: in the side panel it points at the one shown
const PlaygroundListPage = observer(function PlaygroundListPage() {
  const rowList = Object.values(PLAYGROUND_PATH).map((path) => store.graph.get(path)).filter(Boolean)
    .map((node) => ({ ...node, conversion: store.graph.get(node.parent) }));
  return (
    <Page kind="playground-list" title={t('Playgrounds')} lead={t('Where a text is written and tried. Nothing written there is kept until it is saved as a query; the playground then starts again from its example.')}>
      <Section title={t('Playgrounds')}>
        <DataTable tableId="sql-playground" rowList={rowList} rowKey={(row) => row.path} onRowClick={(row) => store.go(row.path)}
          columnList={[{ key: 'conversion', title: 'Conversion', render: (row) => <ResourceLink path={row.conversion.path} /> },
            { key: 'label', title: 'Playground', render: (row) => <ResourceLink path={row.path} /> }, { key: 'text', title: 'Writes', render: (row) => t(row.text) }]} />
      </Section>
    </Page>
  );
});

// ---------- the pages

// a text written with nothing kept: the tool as it opens
const ScratchPage = observer(function ScratchPage() {
  useEffect(() => { sqlStore.scratchOpen(); }, []);
  const draft = sqlStore.draftById[SCRATCH];
  return (
    <WorkPage kind="sql2fetchxml" title={t('SQL to FetchXML')} badge={<PlaygroundChip />} lead={t('Write a SELECT statement: the FetchXML query asking for the same rows is written beside it as you type. What FetchXML cannot say is listed under it, with the place.')}>
      <Toolbar draftKey={SCRATCH}>
        <ActionButton variant="contained" icon={<BookmarkAddOutlined />} busyKey="sql-query-create" disabled={!draft?.sql.trim()} onClick={() => sqlStore.queryKeep(SCRATCH)}>Save as a query</ActionButton>
        <ActionButton icon={<DeleteOutlined />} disabled={!draft?.sql} onClick={() => sqlStore.sqlSet(SCRATCH, '')}>Clear</ActionButton>
        <ExampleMenu draftKey={SCRATCH} />
      </Toolbar>
      <Workbench draftKey={SCRATCH} />
    </WorkPage>
  );
});

// T-SQL written with nothing kept, as a C# program: the page of T-SQL to C#
const CsharpScratchPage = observer(function CsharpScratchPage() {
  useEffect(() => { sqlStore.csharpScratchOpen(); }, []);
  const draft = sqlStore.draftById[SCRATCH_CSHARP];
  return (
    <WorkPage kind="tsql2csharp" title={t('T-SQL to C#')} badge={<PlaygroundChip />} lead={t('Write T-SQL that ran on the SQL Server of the database, a statement or a whole batch (variables, a text run by EXEC): it is written as a C# program that runs the FetchXML queries it needs and computes the rest. What has no rule is listed under it, with the place.')}>
      <Toolbar draftKey={SCRATCH_CSHARP}>
        <ActionButton variant="contained" icon={<BookmarkAddOutlined />} busyKey="sql-query-create" disabled={!draft?.sql.trim()} onClick={() => sqlStore.queryKeep(SCRATCH_CSHARP)}>Save as a query</ActionButton>
        <ActionButton icon={<DeleteOutlined />} disabled={!draft?.sql} onClick={() => sqlStore.sqlSet(SCRATCH_CSHARP, '')}>Clear</ActionButton>
        <ExampleMenu draftKey={SCRATCH_CSHARP} />
      </Toolbar>
      <Workbench draftKey={SCRATCH_CSHARP} />
    </WorkPage>
  );
});

// a query kept: its text is changed here and saved as a version
const QueryPage = observer(function QueryPage({ id }) {
  useEffect(() => { sqlStore.queryOpen(id); }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const query = sqlStore.queryById[id];
  const isDirty = sqlStore.isDirty(id);
  if (!query) return <Page kind="sql-query" title={t('Query')} lead={sqlStore.errorById[id] || t('Reading…')} />;
  const group = store.sqlGroupList.find((one) => one.id === query.group);
  const metadataList = Object.entries(query.metadata ?? {});
  return (
    <WorkPage kind="sql-query" title={query.name} path={query.path}
      badge={<>
        {group && <ResourceLink path={group.path} />}
        {isDirty && <StatusChip label="not saved" color="warning" />}
      </>}
      lead={query.description}
      action={<>
        <ActionButton icon={<HistoryOutlined />} onClick={() => store.dialogOpen('sql-query-version', { id })}>{t('Versions ({count})', { count: query.versionList.length })}</ActionButton>
        <ActionButton icon={<TuneOutlined />} onClick={() => store.dialogOpen('sql-query-edit', { id })}>Details…</ActionButton>
        <ActionButton color="error" icon={<DeleteOutlined />} onClick={() => store.dialogOpen('sql-query-remove', { id, name: query.name })}>Remove</ActionButton>
      </>}>
      {metadataList.length > 0 && (
        <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.75, mt: 1 }}>
          {metadataList.map(([key, value]) => <Chip key={key} variant="outlined" label={`${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`} sx={{ height: 22, maxWidth: 360 }} />)}
        </Stack>
      )}
      <Toolbar draftKey={id}>
        <ActionButton variant="contained" icon={<SaveOutlined />} busyKey={`sql-query-save:${id}`} disabled={!isDirty} onClick={() => sqlStore.querySave(id)}>Save</ActionButton>
        <ActionButton icon={<UndoOutlined />} disabled={!isDirty} onClick={() => sqlStore.queryRevert(id)}>Revert</ActionButton>
        <ExampleMenu draftKey={id} />
        <TextField value={sqlStore.noteById[id] ?? ''} disabled={!isDirty} onChange={(event) => sqlStore.noteSet(id, event.target.value)} placeholder={t('What changed (a note of the version)')}
          slotProps={{ htmlInput: { 'aria-label': t('What changed (a note of the version)') } }} sx={{ ...COMPACT_FIELD_SX, width: 280 }} />
        {/* what the query is written as: said of the query, so it opens the same way next time */}
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1, ml: 1 }}>
          <Typography component="span" id={`target-${id}`} variant="body2" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{t('Written as')}</Typography>
          <ToggleButtonGroup size="small" exclusive value={sqlStore.targetOf(id)} onChange={(event, target) => { if (target) sqlStore.targetSet(id, target); }} aria-labelledby={`target-${id}`} sx={{ height: 32 }}>
            <Tooltip describeChild title={t('One FetchXML query asking for the same rows')} disableInteractive placement="top"><ToggleButton value="fetchxml" sx={MODE_BUTTON_SX}>FetchXML</ToggleButton></Tooltip>
            <Tooltip describeChild title={t('A C# program running the FetchXML queries it needs and computing the rest: for a batch, or a statement beyond one query')} disableInteractive placement="top"><ToggleButton value="csharp" sx={MODE_BUTTON_SX}>{t('C# program')}</ToggleButton></Tooltip>
          </ToggleButtonGroup>
        </Stack>
      </Toolbar>
      <Workbench draftKey={id} onSave={() => sqlStore.querySave(id)} />
    </WorkPage>
  );
});

const QUERY_COLUMN_LIST = [
  { key: 'name', title: 'Name', render: (row) => <ResourceLink path={row.path} /> },
  { key: 'target', title: 'Written as', isNoWrap: true, render: (row) => (row.target === 'csharp' ? t('C# program') : 'FetchXML') },
  { key: 'description', title: 'Description' },
  { key: 'versionCount', title: 'Versions', isNum: true },
  { key: 'time', title: 'Changed', isNoWrap: true, render: (row) => timeShort(row.time) },
];

// a group: the queries in it
const GroupPage = observer(function GroupPage({ id }) {
  const group = store.sqlGroupList.find((one) => one.id === id);
  if (!group) return <Page kind="sql-group" title={t('Group')} lead={t('There is no such group.')} />;
  const queryList = store.sqlQueryList.filter((one) => one.group === id);
  return (
    <Page kind="sql-group" title={group.name} path={group.path} lead={group.description}
      action={<>
        <ActionButton icon={<TuneOutlined />} onClick={() => store.dialogOpen('sql-group-edit', { id })}>Details…</ActionButton>
        <ActionButton color="error" icon={<DeleteOutlined />} onClick={() => store.dialogOpen('sql-group-remove', { id, name: group.name })}>Remove</ActionButton>
      </>}>
      <Section title={t('Queries')} action={<ActionButton icon={<AddOutlined />} busyKey="sql-query-create" onClick={() => sqlStore.queryNew(group.target, id)}>{group.target === 'csharp' ? 'New C# program' : 'New FetchXML query'}</ActionButton>}>
        <DataTable tableId="sql-group-query" rowList={queryList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)} columnList={[QUERY_COLUMN_LIST[0], ...QUERY_COLUMN_LIST.slice(2)]} empty="No query is in this group yet." />
      </Section>
    </Page>
  );
});

// ---------- the pieces of a page where a text is written

// A playground: what is written there is tried, not kept. Saved, it becomes a query, and the
// playground starts again from its example
function PlaygroundChip() {
  return (
    <Tooltip title={t('A playground: write and try. Save as a query keeps what is here as a query, and the playground starts again from its example.')} disableInteractive>
      <span><StatusChip label="playground" color="info" /></span>
    </Tooltip>
  );
}

// The examples a text can be filled with, of what it is written as: each with what it shows. Of a
// query, filling is a change like typing (Revert gives the saved text back)
const ExampleMenu = observer(function ExampleMenu({ draftKey }) {
  const [anchor, setAnchor] = useState(null);
  useEffect(() => { sqlStore.exampleListLoad(); }, []);
  const exampleList = sqlStore.exampleListOf(sqlStore.targetOf(draftKey));
  return (
    <>
      <ActionButton icon={<ArticleOutlined />} disabled={exampleList.length === 0} onClick={(event) => setAnchor(event.currentTarget)} aria-haspopup="menu">Example…</ActionButton>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)} slotProps={{ paper: { sx: { maxWidth: 460 } } }}>
        <Typography color="text.secondary" sx={{ px: 2, pt: 0.5, pb: 1, fontSize: 12.5 }}>{t('Fill the text with an example')}</Typography>
        {exampleList.map((one) => (
          <MenuItem key={one.id} dense onClick={() => { setAnchor(null); sqlStore.exampleApply(draftKey, one.id); }}>
            <ListItemText primary={t(one.name)} secondary={t(one.description)} slotProps={{ secondary: { sx: { fontSize: 12, whiteSpace: 'normal' } } }} />
          </MenuItem>
        ))}
      </Menu>
    </>
  );
});

// a page as high as its place, so the two texts fill what the title and the controls leave
const WorkPage = observer(function WorkPage({ kind, title, path, badge, lead, action, children }) {
  return (
    // the texts take the width: the page keeps a narrow edge at each side of them
    <Box sx={{ height: '100%', minHeight: 600, boxSizing: 'border-box', display: 'flex', flexDirection: 'column', px: 2, pt: 2.5, pb: 2 }}>
      <Stack direction="row" spacing={2} sx={{ justifyContent: 'space-between', alignItems: 'flex-start', flex: 'none' }}>
        <Box sx={{ minWidth: 0 }}>
          <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center', flexWrap: 'wrap', rowGap: 0.5 }}>
            <ResourceIcon kind={kind} size={30} />
            <Typography variant="h5" component="h1">{title}</Typography>
            {path && <RenameButton path={path} name={title} />}
            {badge}
          </Stack>
          {lead && <Typography color="text.secondary" sx={{ mt: 0.75, maxWidth: 860, fontSize: 14 }}>{lead}</Typography>}
        </Box>
        {action && <Stack direction="row" spacing={1} sx={{ flexShrink: 0 }}>{action}</Stack>}
      </Stack>
      {children}
    </Box>
  );
});

// the controls of the text, in one row at the left: what the page does with it, then when it is
// translated, then the database whose names are looked up
const Toolbar = observer(function Toolbar({ draftKey, children }) {
  const draft = sqlStore.draftById[draftKey];
  const isAuto = sqlStore.translateMode === 'auto';
  // the same switch and button for both targets, each said in the words of its own: a statement is translated, a batch converted
  const word = sqlStore.targetOf(draftKey) === 'csharp'
    ? { label: 'Conversion', act: 'Convert', auto: 'Converted after every edit of the T-SQL', manual: 'Converted when you press Convert (Ctrl/⌘+Enter)', isAuto: 'Conversion is automatic: choose Manual to convert with this button', now: 'Convert the T-SQL now (Ctrl/⌘+Enter)' }
    : { label: 'Translation', act: 'Translate', auto: 'Translated after every edit of the SQL', manual: 'Translated when you press Translate (Ctrl/⌘+Enter)', isAuto: 'Translation is automatic: choose Manual to translate with this button', now: 'Translate the statement now (Ctrl/⌘+Enter)' };
  const optionList = [{ value: '', label: t('No database: names as written') }, ...store.databaseList.map((one) => ({ value: one.id, label: one.name }))];
  return (
    <Stack direction="row" sx={{ flex: 'none', alignItems: 'center', flexWrap: 'wrap', gap: 1, mt: 1.75, mb: 1.25 }}>
      {children}
      {/* when the statement is translated: the label says what the switch is about, each option when it acts
          (ai-skills frontend-design.md#label-what-a-control-is-about) */}
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1, ml: 1 }}>
        <Typography component="span" id={`translation-mode-${draftKey}`} variant="body2" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{t(word.label)}</Typography>
        <ToggleButtonGroup size="small" exclusive value={sqlStore.translateMode} onChange={(event, mode) => { if (mode) sqlStore.translateModeSet(mode); }} aria-labelledby={`translation-mode-${draftKey}`} sx={{ height: 32 }}>
          <Tooltip describeChild title={t(word.auto)} disableInteractive placement="top"><ToggleButton value="auto" sx={MODE_BUTTON_SX}>{t('Automatic')}</ToggleButton></Tooltip>
          <Tooltip describeChild title={t(word.manual)} disableInteractive placement="top"><ToggleButton value="manual" sx={MODE_BUTTON_SX}>{t('Manual')}</ToggleButton></Tooltip>
        </ToggleButtonGroup>
        <Tooltip title={t(isAuto ? word.isAuto : word.now)} disableInteractive placement="top">
          <span>
            <ActionButton variant={!isAuto && sqlStore.isStale(draftKey) ? 'contained' : 'outlined'} icon={<PlayArrowOutlined />} disabled={isAuto || !draft} onClick={() => sqlStore.translate(draftKey)}>{word.act}</ActionButton>
          </span>
        </Tooltip>
      </Stack>
      {store.databaseList.length > 0 && draft && (
        <Tooltip title={t('The names of the tables are looked up in what was read of this database: the column COUNT(*) counts, a table or a column it does not have. Nothing is read from the database now.')} disableInteractive placement="top">
          <Box sx={{ ml: 1 }}>
            <SelectField isCompact label={t('Names from…')} value={draft.database} onChange={(value) => sqlStore.databaseSet(draftKey, value)} optionList={optionList} sx={{ minWidth: 200 }} />
          </Box>
        </Tooltip>
      )}
    </Stack>
  );
});

const MODE_BUTTON_SX = { px: 1.25, fontSize: 12.5, textTransform: 'none', whiteSpace: 'nowrap' };

// The two texts side by side, and under them what the translation says. The edges between the three
// are dragged (PanelSplit): the SQL and the FetchXML share the width by a proportion, what the
// translation says has a height; both are the reader's, kept by the store
const Workbench = observer(function Workbench({ draftKey, onSave }) {
  const draft = sqlStore.draftById[draftKey];
  const translation = sqlStore.translationById[draftKey];
  const result = translation?.result;
  const problemList = result?.problemList ?? [];
  if (!draft) return null;
  // the problems are of the text that was translated: while another is written they are not drawn on it
  const isStale = sqlStore.isStale(draftKey);
  // out of date is said only where the reader decides when to translate: as typed, it lasts a moment
  const isStaleSaid = isStale && sqlStore.translateMode === 'manual';
  const isCsharp = sqlStore.targetOf(draftKey) === 'csharp';
  const state = !result ? null : isStaleSaid ? <StatusChip label="out of date" color="warning" />
    : result.isOk ? <StatusChip label="translated" color="success" />
      : result.isSqlValid ? <StatusChip label="beyond FetchXML" color="warning" /> : <StatusChip label="SQL error" color="error" />;
  // a program needs more room than a query: the two targets keep their own share of the width
  const ratioKey = isCsharp ? 's2f.csharp.textRatio' : 's2f.textRatio';
  // a new translation asked for by the reader: said where its result stands (Manual)
  const flash = sqlStore.isFlashed(draftKey) ? translation.time : 0;
  const sqlPanel = (
    // the tag of the text, as the mark of what it becomes stands beside the other title
    <TextPanel title={isCsharp ? 'T-SQL' : 'SQL'} state={<StatusChip label={tc('source', 'text')} />}>
      <CodeEditor lang="sql" label="SQL" value={draft.sql} onChange={(sql) => sqlStore.sqlSet(draftKey, sql)} onSave={onSave} onRun={() => sqlStore.translate(draftKey)}
        problemList={isStale ? undefined : problemList} selection={sqlStore.cursorById[draftKey]} placeholder={t('SELECT name FROM account WHERE statecode = 0')} />
    </TextPanel>
  );
  return (
    <Box sx={{ flex: 1, minHeight: 0, display: 'flex' }}>
      <PanelSplit direction="column" sizeOf="second" size={uiState.get('s2f.problemHeight')} sizeMin={44} otherMin={160} gap={10} sizeDefault={uiState.defaultOf('s2f.problemHeight')}
        onSizeChange={(height) => uiState.set('s2f.problemHeight', height)} label="Height of what the translation says" sx={{ flex: 1 }}
        first={(
          <PanelSplit direction={store.isNarrow ? 'column' : 'row'} sizeOf="first" isRatio size={uiState.get(ratioKey)} sizeMin={store.isNarrow ? 90 : 200} otherMin={store.isNarrow ? 90 : 200} gap={12}
            sizeDefault={uiState.defaultOf(ratioKey)} onSizeChange={(ratio) => uiState.set(ratioKey, ratio)} label={isCsharp ? 'Room of the T-SQL beside the C# program' : 'Room of the SQL beside the FetchXML'} sx={{ flex: 1 }}
            first={sqlPanel}
            second={isCsharp ? (
              <TextPanel title={t('C# program')} state={csharpStateOf(result, isStaleSaid)} flash={flash} action={<CsharpAction draftKey={draftKey} />}>
                <CsharpBody draftKey={draftKey} isStaleSaid={isStaleSaid} isEmpty={!draft.sql.trim()} />
              </TextPanel>
            ) : (
              <TextPanel title="FetchXML" state={state} flash={flash}
                action={(
                  <Tooltip title={t('Copy the FetchXML')} disableInteractive>
                    <span><IconButton size="small" aria-label={t('Copy the FetchXML')} disabled={!result?.isOk} onClick={() => navigator.clipboard.writeText(result.fetchXml).then(() => store.noticeSet('success', 'Copied.'), () => store.noticeSet('error', 'The text could not be copied.'))}>
                      <ContentCopyOutlined sx={{ fontSize: 16 }} />
                    </IconButton></span>
                  </Tooltip>
                )}>
                {result?.isOk ? <Box sx={{ height: '100%', opacity: isStaleSaid ? 0.5 : 1 }}><CodeEditor lang="xml" label="FetchXML" value={result.fetchXml} isReadOnly /></Box>
                  : <TranslationHint result={result} error={translation?.error} isEmpty={!draft.sql.trim()} sqlToTake={draftKey === SCRATCH && !isStale ? draft.sql : ''} />}
              </TextPanel>
            )} />
        )}
        second={<ProblemPanel draftKey={draftKey} problemList={draft.sql.trim() ? problemList : []} isStale={isStaleSaid} />} />
    </Box>
  );
});

// In place of the FetchXML, when there is none: why. A statement that is valid SQL and says something
// FetchXML has no way to say (HAVING, a computed column) is told apart from one that is not SQL yet
// sqlToTake: the text, where it can be written as a C# program instead (the text written with nothing kept)
function TranslationHint({ result, error, isEmpty, sqlToTake = '' }) {
  const errorList = (result?.problemList ?? []).filter((one) => one.level === 'error');
  const limitList = errorList.filter((one) => one.kind === 'fetchxml');
  let title = '';
  let text = error || '';
  if (!error && result && isEmpty) text = t('The FetchXML query is written here.');
  else if (!error && result && result.isSqlValid) {
    title = t('Valid SQL, beyond what FetchXML can say');
    text = t('The statement is fine as SQL, but FetchXML has no way to say {count} of its parts, so there is no query asking for the same rows. Each is listed below with its place and what to do instead.', { count: limitList.length });
  } else if (!error && result) {
    title = t('The SQL has an error');
    text = t('The statement cannot be read as SQL yet: {count} errors are listed below, each with its place.', { count: errorList.length - limitList.length });
  }
  return (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 0.75, p: 3, textAlign: 'center' }}>
      {title && <Typography variant="subtitle2">{title}</Typography>}
      <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 380 }}>{text}</Typography>
      {/* valid SQL that one query cannot say: several queries and what is computed after them can */}
      {!error && result && !isEmpty && result.isSqlValid && sqlToTake && (
        <>
          <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 380, mt: 1 }}>{t('A C# program can say it: it runs the FetchXML queries it needs and computes the rest.')}</Typography>
          <CsharpTakeButton sql={sqlToTake} />
        </>
      )}
    </Box>
  );
}

// flash: the time a translation the reader asked for came (0: none to say): said beside the state,
// and its result lit a moment (TranslatedAt, FlashLayer)
function TextPanel({ title, state, action, flash = 0, children }) {
  return (
    <Paper variant="outlined" sx={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      <Stack direction="row" spacing={1} sx={{ flex: 'none', alignItems: 'center', height: 34, pl: 1.5, pr: 0.75, borderBottom: 1, borderColor: 'divider' }}>
        <Typography variant="subtitle2" sx={{ fontSize: 12.5 }}>{title}</Typography>
        {state}
        {flash > 0 && <TranslatedAt time={flash} />}
        <Box sx={{ flex: 1 }} />
        {action}
      </Stack>
      <Box sx={{ flex: 1, minHeight: 0, position: 'relative' }}>
        {children}
        {flash > 0 && <FlashLayer key={flash} />}
      </Box>
    </Paper>
  );
}

const LEVEL_ICON = {
  error: <ErrorOutlineOutlined sx={{ fontSize: 16, color: 'error.main' }} />,
  warning: <WarningAmberOutlined sx={{ fontSize: 16, color: 'warning.main' }} />,
  note: <InfoOutlined sx={{ fontSize: 16, color: 'info.main' }} />,
};
// What the translation says of the text: what it could not say (error: of the SQL itself, or valid
// SQL that FetchXML cannot say), what it said with a reservation (warning), what it chose (note).
// It keeps its height while the text is typed, so typing moves nothing; a line goes to its place in
// the text. The lines are picked and copied as files are picked in a file manager (LogList), and the
// context of the conversion (the text, what it was converted with, everything said of it) is copied
// or saved from its head line, to be sent to whoever maintains the tool
const ProblemPanel = observer(function ProblemPanel({ draftKey, problemList, isStale }) {
  const translation = sqlStore.translationById[draftKey];
  const hasContext = Boolean(translation) && Boolean(sqlStore.draftById[draftKey]?.sql.trim());
  const isFailed = sqlStore.isFailed(draftKey);
  return (
    <LogList label="What the conversion says" rowList={problemList} rowKey={problemKeyOf} textOf={problemTextOf} onRowOpen={(problem) => sqlStore.cursorGo(draftKey, problem)}
      summary={problemCountSaid(problemList)} empty="Nothing to say of this statement." isDimmed={isStale}
      sx={{ flex: 1, minWidth: 0, border: 1, borderColor: 'divider', borderRadius: 1.5, overflow: 'hidden', bgcolor: 'background.paper' }}
      renderRow={(problem) => (
        <>
          <Box sx={{ flex: 'none', display: 'flex', pt: '2px' }} aria-label={t(problem.level)}>{LEVEL_ICON[problem.level]}</Box>
          <Typography component="span" color="text.secondary" sx={{ flex: 'none', width: 44, fontSize: 12.5, fontVariantNumeric: 'tabular-nums' }}>{problem.line}:{problem.column}</Typography>
          <Box component="span" sx={{ flex: 'none', width: 104 }}>
            {KIND_LABEL[problem.kind] && (
              <Box component="span" sx={{ px: 0.75, border: 1, borderColor: 'divider', borderRadius: 1, color: 'text.secondary', fontSize: 11.5, lineHeight: '17px', whiteSpace: 'nowrap', display: 'inline-block' }}>{t(KIND_LABEL[problem.kind])}</Box>
            )}
          </Box>
          <Typography component="span" sx={{ fontSize: 13, minWidth: 0 }}>{problem.text}</Typography>
        </>
      )}
      action={(
        <>
          <Tooltip title={t(isFailed ? 'Copy the context of the failed conversion: the text, what it was converted with, everything said of it' : 'Copy the context of the conversion: the text, what it was converted with, everything said of it')} disableInteractive>
            <span><Button size="small" color={isFailed ? 'error' : 'inherit'} disabled={!hasContext} startIcon={<BugReportOutlined sx={{ fontSize: '16px !important' }} />}
              onClick={(event) => textCopy(sqlStore.contextOf(draftKey), event.currentTarget, 'The context is copied.')} sx={{ minWidth: 0, px: 1, py: 0.125, fontSize: 12.5, textTransform: 'none', whiteSpace: 'nowrap' }}>{t('Copy context')}</Button></span>
          </Tooltip>
          <Tooltip title={t('Save the context as a file')} disableInteractive>
            <span><IconButton size="small" aria-label={t('Save the context as a file')} disabled={!hasContext} onClick={() => textFileSave(contextFileName(), sqlStore.contextOf(draftKey))}><FileDownloadOutlined sx={{ fontSize: 16 }} /></IconButton></span>
          </Tooltip>
        </>
      )} />
  );
});

// how many problems of each level, as the app says it: "1 error, 3 warnings"
const problemCountSaid = (problemList) => ['error', 'warning', 'note'].map((level) => [level, problemList.filter((one) => one.level === level).length]).filter(([, count]) => count > 0)
  .map(([level, count]) => t(count === 1 ? `{count} ${level}` : `{count} ${level}s`, { count })).join(', ');

// what tells a problem from another of one conversion
const problemKeyOf = (problem) => `${problem.level}:${problem.offset}:${problem.text}`;
