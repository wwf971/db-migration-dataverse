// The tool SQL to FetchXML (doc/s2f_impl_ui.md): a SELECT statement written at
// the left, the FetchXML query asking for the same rows at the right, what could not be said under
// them. Its pages stand under /sql2fetchxml:
//
//   /sql2fetchxml              a text written with nothing kept; it can be kept as a query
//   /sql2fetchxml/query        the queries kept and their groups
//   /sql2fetchxml/query/{id}   a query: its text, saved as versions; its name, description, metadata, group
//   /sql2fetchxml/group/{id}   a group: the queries in it
//
// What is typed about a query (its name, its metadata) is typed in a dialog (Sql2FetchXmlDialog.jsx).
import { useEffect } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Chip from '@mui/material/Chip';
import IconButton from '@mui/material/IconButton';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import BookmarkAddOutlined from '@mui/icons-material/BookmarkAddOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutlined from '@mui/icons-material/DeleteOutlined';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import HistoryOutlined from '@mui/icons-material/HistoryOutlined';
import InfoOutlined from '@mui/icons-material/InfoOutlined';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import SaveOutlined from '@mui/icons-material/SaveOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import UndoOutlined from '@mui/icons-material/UndoOutlined';
import WarningAmberOutlined from '@mui/icons-material/WarningAmberOutlined';
import { CodeEditor } from '../components/CodeEditor.jsx';
import { PanelSplit } from '../components/PanelSplit.jsx';
import { ActionButton, COMPACT_FIELD_SX, DataTable, Page, RenameButton, ResourceIcon, ResourceLink, Section, SelectField, StatusChip, timeShort } from '../components/index.jsx';
import { t } from '../i18n.js';
import { pathSegmentList } from '../resource.js';
import { SCRATCH, sqlStore } from '../sql2fetchxml-store.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';

export const Sql2FetchXmlView = observer(function Sql2FetchXmlView() {
  const [, kind, id] = pathSegmentList(store.path);
  if (kind === 'query' && id) return <QueryPage key={id} id={id} />;
  if (kind === 'group' && id) return <GroupPage id={id} />;
  if (kind === 'query') return <QueryListPage />;
  return <ScratchPage />;
});

// ---------- the pages

// a text written with nothing kept: the tool as it opens
const ScratchPage = observer(function ScratchPage() {
  useEffect(() => { sqlStore.scratchOpen(); }, []);
  const draft = sqlStore.draftById[SCRATCH];
  return (
    <WorkPage kind="sql2fetchxml" title={t('SQL to FetchXML')} lead={t('Write a SELECT statement: the FetchXML query asking for the same rows is written beside it as you type. What FetchXML cannot say is listed under it, with the place.')}>
      <Toolbar draftKey={SCRATCH}>
        <ActionButton variant="contained" icon={<BookmarkAddOutlined />} disabled={!draft?.sql.trim()} onClick={() => store.dialogOpen('sql-query-create', { sql: draft.sql, database: draft.database })}>Keep as a query…</ActionButton>
        <ActionButton icon={<DeleteOutlined />} disabled={!draft?.sql} onClick={() => sqlStore.sqlSet(SCRATCH, '')}>Clear</ActionButton>
      </Toolbar>
      <Workbench draftKey={SCRATCH} />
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
        <TextField value={sqlStore.noteById[id] ?? ''} disabled={!isDirty} onChange={(event) => sqlStore.noteSet(id, event.target.value)} placeholder={t('What changed (a note of the version)')}
          slotProps={{ htmlInput: { 'aria-label': t('What changed (a note of the version)') } }} sx={{ ...COMPACT_FIELD_SX, width: 280 }} />
      </Toolbar>
      <Workbench draftKey={id} onSave={() => sqlStore.querySave(id)} />
    </WorkPage>
  );
});

const QUERY_COLUMN_LIST = [
  { key: 'name', title: 'Name', render: (row) => <ResourceLink path={row.path} /> },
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
      <Section title={t('Queries')} action={<ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('sql-query-create', { group: id })}>New query</ActionButton>}>
        <DataTable tableId="sql-group-query" rowList={queryList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)} columnList={QUERY_COLUMN_LIST} empty="No query is in this group yet." />
      </Section>
    </Page>
  );
});

// every query kept, and the groups
const QueryListPage = observer(function QueryListPage() {
  const groupName = new Map(store.sqlGroupList.map((one) => [one.id, one]));
  return (
    <Page kind="sql-query" title={t('Queries')} lead={t('The SELECT statements kept: each with a name, a description, metadata of its own, and every saved change of its text as a version. A query is in one group, or in none.')}
      action={<>
        <ActionButton variant="contained" icon={<AddOutlined />} onClick={() => store.dialogOpen('sql-query-create')}>New query</ActionButton>
        <ActionButton icon={<AddOutlined />} onClick={() => store.dialogOpen('sql-group-create')}>New group</ActionButton>
      </>}>
      <Section title={t('Groups')}>
        <DataTable tableId="sql-group" rowList={store.sqlGroupList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)} empty="No group yet."
          columnList={[{ key: 'name', title: 'Name', render: (row) => <ResourceLink path={row.path} /> }, { key: 'description', title: 'Description' }, { key: 'queryCount', title: 'Queries', isNum: true }]} />
      </Section>
      <Section title={t('Queries')}>
        <DataTable tableId="sql-query" rowList={store.sqlQueryList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)} empty="No query is kept yet: write one, and keep it."
          columnList={[QUERY_COLUMN_LIST[0], { key: 'group', title: 'Group', render: (row) => (groupName.get(row.group) ? <ResourceLink path={groupName.get(row.group).path} /> : '') }, ...QUERY_COLUMN_LIST.slice(1)]} />
      </Section>
    </Page>
  );
});

// ---------- the pieces of a page where a text is written

// a page as high as its place, so the two texts fill what the title and the controls leave
const WorkPage = observer(function WorkPage({ kind, title, path, badge, lead, action, children }) {
  return (
    <Box sx={{ height: '100%', minHeight: 600, boxSizing: 'border-box', display: 'flex', flexDirection: 'column', px: 3.5, pt: 2.5, pb: 2 }}>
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
  const optionList = [{ value: '', label: t('No database: names as written') }, ...store.databaseList.map((one) => ({ value: one.id, label: one.name }))];
  return (
    <Stack direction="row" sx={{ flex: 'none', alignItems: 'center', flexWrap: 'wrap', gap: 1, mt: 1.75, mb: 1.25 }}>
      {children}
      {/* when the statement is translated: the label says what the switch is about, each option when it acts
          (ai-skills frontend-design.md#label-what-a-control-is-about) */}
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1, ml: 1 }}>
        <Typography component="span" id={`translation-mode-${draftKey}`} variant="body2" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>{t('Translation')}</Typography>
        <ToggleButtonGroup size="small" exclusive value={sqlStore.translateMode} onChange={(event, mode) => { if (mode) sqlStore.translateModeSet(mode); }} aria-labelledby={`translation-mode-${draftKey}`} sx={{ height: 32 }}>
          <Tooltip describeChild title={t('Translated after every edit of the SQL')} disableInteractive placement="top"><ToggleButton value="auto" sx={MODE_BUTTON_SX}>{t('Automatic')}</ToggleButton></Tooltip>
          <Tooltip describeChild title={t('Translated when you press Translate (Ctrl/⌘+Enter)')} disableInteractive placement="top"><ToggleButton value="manual" sx={MODE_BUTTON_SX}>{t('Manual')}</ToggleButton></Tooltip>
        </ToggleButtonGroup>
        <Tooltip title={isAuto ? t('Translation is automatic: choose Manual to translate with this button') : t('Translate the statement now (Ctrl/⌘+Enter)')} disableInteractive placement="top">
          <span>
            <ActionButton variant={!isAuto && sqlStore.isStale(draftKey) ? 'contained' : 'outlined'} icon={<PlayArrowOutlined />} disabled={isAuto || !draft} onClick={() => sqlStore.translate(draftKey)}>Translate</ActionButton>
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
  const state = !result ? null : isStaleSaid ? <StatusChip label="out of date" color="warning" />
    : result.isOk ? <StatusChip label="translated" color="success" />
      : result.isSqlValid ? <StatusChip label="beyond FetchXML" color="warning" /> : <StatusChip label="SQL error" color="error" />;
  return (
    <Box sx={{ flex: 1, minHeight: 0, display: 'flex' }}>
      <PanelSplit direction="column" sizeOf="second" size={uiState.get('s2f.problemHeight')} sizeMin={44} otherMin={160} gap={10} sizeDefault={uiState.defaultOf('s2f.problemHeight')}
        onSizeChange={(height) => uiState.set('s2f.problemHeight', height)} label="Height of what the translation says" sx={{ flex: 1 }}
        first={(
          <PanelSplit direction={store.isNarrow ? 'column' : 'row'} sizeOf="first" isRatio size={uiState.get('s2f.textRatio')} sizeMin={store.isNarrow ? 90 : 200} otherMin={store.isNarrow ? 90 : 200} gap={12}
            sizeDefault={uiState.defaultOf('s2f.textRatio')} onSizeChange={(ratio) => uiState.set('s2f.textRatio', ratio)} label="Room of the SQL beside the FetchXML" sx={{ flex: 1 }}
            first={(
              <TextPanel title="SQL">
                <CodeEditor lang="sql" label="SQL" value={draft.sql} onChange={(sql) => sqlStore.sqlSet(draftKey, sql)} onSave={onSave} onRun={() => sqlStore.translate(draftKey)}
                  problemList={isStale ? undefined : problemList} selection={sqlStore.cursorById[draftKey]} placeholder={t('SELECT name FROM account WHERE statecode = 0')} />
              </TextPanel>
            )}
            second={(
              <TextPanel title="FetchXML" state={state}
                action={(
                  <Tooltip title={t('Copy the FetchXML')} disableInteractive>
                    <span><IconButton size="small" aria-label={t('Copy the FetchXML')} disabled={!result?.isOk} onClick={() => navigator.clipboard.writeText(result.fetchXml).then(() => store.noticeSet('success', 'Copied.'), () => store.noticeSet('error', 'The text could not be copied.'))}>
                      <ContentCopyOutlined sx={{ fontSize: 16 }} />
                    </IconButton></span>
                  </Tooltip>
                )}>
                {result?.isOk ? <Box sx={{ height: '100%', opacity: isStaleSaid ? 0.5 : 1 }}><CodeEditor lang="xml" label="FetchXML" value={result.fetchXml} isReadOnly /></Box>
                  : <TranslationHint result={result} error={translation?.error} isEmpty={!draft.sql.trim()} />}
              </TextPanel>
            )} />
        )}
        second={<ProblemPanel draftKey={draftKey} problemList={draft.sql.trim() ? problemList : []} isStale={isStaleSaid} />} />
    </Box>
  );
});

// In place of the FetchXML, when there is none: why. A statement that is valid SQL and says something
// FetchXML has no way to say (HAVING, a computed column) is told apart from one that is not SQL yet
function TranslationHint({ result, error, isEmpty }) {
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
    </Box>
  );
}

function TextPanel({ title, state, action, children }) {
  return (
    <Paper variant="outlined" sx={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      <Stack direction="row" spacing={1} sx={{ flex: 'none', alignItems: 'center', height: 34, pl: 1.5, pr: 0.75, borderBottom: 1, borderColor: 'divider' }}>
        <Typography variant="subtitle2" sx={{ fontSize: 12.5 }}>{title}</Typography>
        {state}
        <Box sx={{ flex: 1 }} />
        {action}
      </Stack>
      <Box sx={{ flex: 1, minHeight: 0 }}>{children}</Box>
    </Paper>
  );
}

const LEVEL_ICON = {
  error: <ErrorOutlineOutlined sx={{ fontSize: 16, color: 'error.main' }} />,
  warning: <WarningAmberOutlined sx={{ fontSize: 16, color: 'warning.main' }} />,
  note: <InfoOutlined sx={{ fontSize: 16, color: 'info.main' }} />,
};
// what an error is of: the SQL itself, or what FetchXML can say
const KIND_LABEL = { sql: 'SQL', fetchxml: 'not in FetchXML' };

// what the translation says of the text: what it could not say (error: of the SQL itself, or valid
// SQL that FetchXML cannot say), what it said with a reservation (warning), what it chose (note).
// It keeps its height while the text is typed, so typing moves nothing; a line goes to its place in
// the text
function ProblemPanel({ draftKey, problemList, isStale }) {
  return (
    <Box sx={{ flex: 1, minWidth: 0, border: 1, borderColor: 'divider', borderRadius: 1.5, overflowY: 'auto', bgcolor: 'background.paper', userSelect: 'text', opacity: isStale ? 0.5 : 1 }}>
      {problemList.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ px: 1.5, py: 1 }}>{t('Nothing to say of this statement.')}</Typography>}
      {problemList.map((problem, index) => (
        <ButtonBase key={`${problem.offset}:${index}`} onClick={() => sqlStore.cursorGo(draftKey, problem)} title={t('Go to its place in the text')}
          sx={{ width: '100%', justifyContent: 'flex-start', alignItems: 'flex-start', gap: 1, px: 1.5, py: 0.625, textAlign: 'left', fontSize: 13, userSelect: 'text', '&:hover': { bgcolor: 'action.hover' } }}>
          <Box sx={{ flex: 'none', display: 'flex', pt: '2px' }} aria-label={t(problem.level)}>{LEVEL_ICON[problem.level]}</Box>
          <Typography component="span" color="text.secondary" sx={{ flex: 'none', width: 44, fontSize: 12.5, fontVariantNumeric: 'tabular-nums' }}>{problem.line}:{problem.column}</Typography>
          <Box component="span" sx={{ flex: 'none', width: 104 }}>
            {KIND_LABEL[problem.kind] && (
              <Box component="span" sx={{ px: 0.75, border: 1, borderColor: 'divider', borderRadius: 1, color: 'text.secondary', fontSize: 11.5, lineHeight: '17px', whiteSpace: 'nowrap', display: 'inline-block' }}>{t(KIND_LABEL[problem.kind])}</Box>
            )}
          </Box>
          <Typography component="span" sx={{ fontSize: 13, minWidth: 0 }}>{problem.text}</Typography>
        </ButtonBase>
      ))}
    </Box>
  );
}
