// The T-SQL texts kept on their own, and the runtimes (doc/s2f_impl_ui.md#the-t-sql-texts):
//
//   /sql2fetchxml/tsql                 the texts, with how many versions each has and how many queries use it
//   /sql2fetchxml/tsql/{id}            a text: its versions, each with the queries bound to it, and the text of its head,
//   /sql2fetchxml/tsql/{id}/v{number}  or of another version (read only). The head is saved in place while no query is
//                                      bound to it; once one is, it is frozen, and a save is a new version
//   /sql2fetchxml/runtime              what a conversion runs on
//   /sql2fetchxml/runtime/{id}         one runtime: its language, platform, API and packages with their versions, and the queries on it
//
// What is said of a text as a whole (its name, description, group) is typed in a dialog; a text is
// made at once (sqlStore.tsqlNew), like a query.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import ListItemText from '@mui/material/ListItemText';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CallSplitOutlined from '@mui/icons-material/CallSplitOutlined';
import DeleteOutlined from '@mui/icons-material/DeleteOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import NoteAddOutlined from '@mui/icons-material/NoteAddOutlined';
import RestoreOutlined from '@mui/icons-material/RestoreOutlined';
import SaveOutlined from '@mui/icons-material/SaveOutlined';
import TuneOutlined from '@mui/icons-material/TuneOutlined';
import UndoOutlined from '@mui/icons-material/UndoOutlined';
import { CodeEditor } from '@wwf971/react-comp-misc/mui/CodeEditor.jsx';
import { ReorderTable } from '@wwf971/react-comp-misc/mui/ReorderTable.jsx';
import { ActionButton, COMPACT_FIELD_SX, DataTable, Page, ResourceLink, Section, StatusChip, timeShort } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { RUNTIME_PATH, sqlStore } from '../sql2fetchxml-store.js';
import { store } from '../store.js';
import { NEW_WORD, QUERY_TEXT_COLUMN, WRITTEN_AS, WorkPage } from './Sql2FetchXmlPiece.jsx';

// the queries bound to a version, as links, each saying what it is written as
function UseList({ useList }) {
  if (!useList?.length) return <Typography component="span" color="text.disabled" sx={{ fontSize: 12.5 }}>{t('none')}</Typography>;
  return (
    <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.75, alignItems: 'center' }}>
      {useList.map((one) => (
        <Stack key={one.query} direction="row" sx={{ alignItems: 'center', gap: 0.5 }}>
          <ResourceLink path={one.path} size={18} />
          <Typography component="span" color="text.secondary" sx={{ fontSize: 11.5 }}>{t(WRITTEN_AS[one.target] ?? one.target)}</Typography>
        </Stack>
      ))}
    </Stack>
  );
}

// ---------- the texts

export const TsqlListPage = observer(function TsqlListPage() {
  const groupById = new Map(store.sqlGroupList.filter((one) => one.target === 'tsql').map((one) => [one.id, one]));
  return (
    <Page kind="tsql-list" title={t('T-SQL texts')}
      lead={t('T-SQL kept on its own, with versions, for queries to take their text from: a query bound to a version reads its text, frozen. A version is removed only when no query is bound to it, a text only when no query is bound to any of its versions.')}
      action={<>
        <ActionButton variant="contained" icon={<AddOutlined />} busyKey="tsql-create" onClick={() => sqlStore.tsqlNew()}>New T-SQL text</ActionButton>
        <ActionButton icon={<AddOutlined />} busyKey="sql-group-create" onClick={() => sqlStore.groupNew('tsql')}>New group</ActionButton>
      </>}>
      <Section title={t('T-SQL texts')}>
        {/* as their tree stands in the side panel, read top to bottom: put in order there, or here among those of their own group */}
        <ReorderTable tableId="sql-tsql" rowList={store.sqlTsqlList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)} empty="No T-SQL text is kept yet."
          onReorder={(next, { row, to }) => sqlStore.rowMove('tsql', { next, to, row })} disabledWhy={sqlStore.rowMoveWhy} labelOf={(row) => row.name}
          columnList={[{ key: 'name', title: 'Name', render: (row) => <ResourceLink path={row.path} /> },
            { key: 'group', title: 'Group', render: (row) => (groupById.get(row.group) ? <ResourceLink path={groupById.get(row.group).path} /> : '') },
            { key: 'description', title: 'Description' }, { key: 'headNumber', title: 'Current', isNoWrap: true, render: (row) => `v${row.headNumber}` },
            { key: 'versionCount', title: 'Versions', isNum: true }, { key: 'useCount', title: 'Uses', isNum: true },
            { key: 'time', title: 'Changed', isNoWrap: true, render: (row) => timeShort(row.time) }]} />
      </Section>
    </Page>
  );
});

// A text: at the top its versions and what is bound to each (the structure), under them the text of the
// version shown. The head is typed into; another version is read, made the head again, or removed.
// number: the version of the path (v{number}), 0 for the head
export const TsqlPage = observer(function TsqlPage({ id, number }) {
  useEffect(() => { sqlStore.tsqlOpen(id); }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const tsql = sqlStore.tsqlById[id];
  useEffect(() => { if (tsql) sqlStore.tsqlShow(id, number); }, [id, number, tsql?.versionHead]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!tsql) return <Page kind="tsql-text" title={t('T-SQL text')} lead={sqlStore.tsqlErrorById[id] || t('Reading…')} />;
  const draft = sqlStore.tsqlDraftById[id];
  const shown = sqlStore.tsqlShownById[id];
  const shownVersion = tsql.versionList.find((one) => one.number === (shown?.number ?? tsql.headNumber));
  const isHeadShown = !shown;
  const isDirty = sqlStore.tsqlIsDirty(id);
  const isFrozen = sqlStore.tsqlIsHeadFrozen(id);
  const head = tsql.versionList.find((one) => one.isHead);
  const numberNext = Math.max(0, ...tsql.versionList.map((one) => one.number)) + 1;
  const group = store.sqlGroupList.find((one) => one.id === tsql.group);
  const headUse = head?.useList ?? [];
  return (
    <WorkPage kind="tsql-text" title={tsql.name} path={tsql.path}
      badge={<>
        {group && <ResourceLink path={group.path} />}
        {isFrozen && <FrozenHeadChip count={headUse.length} number={tsql.headNumber} />}
        {isDirty && <StatusChip label="not saved" color="warning" />}
      </>}
      lead={tsql.description}
      action={<>
        <ConvertMenu tsql={tsql} version={shownVersion} />
        <ActionButton icon={<TuneOutlined />} onClick={() => store.dialogOpen('sql-tsql-edit', { id })}>Details…</ActionButton>
        <Tooltip title={tsql.useCount ? t('Queries are bound to its versions: a text is removed only when no query is bound to any of them') : ''} disableInteractive>
          <span><ActionButton color="error" icon={<DeleteOutlined />} disabled={tsql.useCount > 0} onClick={() => store.dialogOpen('sql-tsql-remove', { id, name: tsql.name })}>Remove</ActionButton></span>
        </Tooltip>
      </>}>
      <VersionTable tsql={tsql} shownNumber={shown?.number ?? tsql.headNumber} />
      {/* what is done with the version shown: the head is saved (in place, or as the next version), another is made the head or removed */}
      <Stack direction="row" sx={{ flex: 'none', alignItems: 'center', flexWrap: 'wrap', gap: 1, mt: 1.5, mb: 1.25 }}>
        {isHeadShown ? (
          <>
            <Tooltip title={isFrozen ? t('Version {number} is used by {count} queries: it is frozen, and the text is saved as version {next}', { number: tsql.headNumber, count: headUse.length, next: numberNext })
              : t('Saved in version {number}, where it is: no query is bound to it', { number: tsql.headNumber })} disableInteractive>
              <span><ActionButton variant={isFrozen ? 'outlined' : 'contained'} icon={isFrozen ? <LockOutlined /> : <SaveOutlined />} busyKey={`tsql-save:${id}`} disabled={!isDirty || isFrozen}
                onClick={() => sqlStore.tsqlSave(id, false)}>{t('Save in v{number}', { number: tsql.headNumber })}</ActionButton></span>
            </Tooltip>
            <Tooltip title={t('Saved as version {next}, the current one from then on: the queries bound to earlier versions keep theirs', { next: numberNext })} disableInteractive>
              <span><ActionButton variant={isFrozen ? 'contained' : 'outlined'} icon={<NoteAddOutlined />} busyKey={`tsql-save-version:${id}`} disabled={!isDirty}
                onClick={() => sqlStore.tsqlSave(id, true)}>{t('Save as v{number}', { number: numberNext })}</ActionButton></span>
            </Tooltip>
            <ActionButton icon={<UndoOutlined />} disabled={!isDirty} disabledWhy={t('Nothing changed yet.')} onClick={() => sqlStore.tsqlRevert(id)}>Revert</ActionButton>
            <TextField value={sqlStore.tsqlNoteById[id] ?? ''} disabled={!isDirty} onChange={(event) => sqlStore.tsqlNoteSet(id, event.target.value)} placeholder={t('What changed (a note of the version)')}
              slotProps={{ htmlInput: { 'aria-label': t('What changed (a note of the version)') } }} sx={{ ...COMPACT_FIELD_SX, width: 280 }} />
          </>
        ) : (
          <>
            <Typography variant="body2" color="text.secondary" sx={{ mr: 0.5 }}>{t('Version {number} is shown, read only.', { number: shown.number })}</Typography>
            <ActionButton variant="contained" icon={<RestoreOutlined />} busyKey="tsql-version-head" onClick={async () => { if (await sqlStore.tsqlVersionAct(id, 'sql2fetchxml/tsql/head/set', shown.version)) store.go(tsql.path); }}>
              {t('Make v{number} the current one', { number: shown.number })}
            </ActionButton>
            <Tooltip title={shownVersion?.isFrozen ? t('Queries are bound to it: a version is removed only when no query is bound to it') : ''} disableInteractive>
              <span><ActionButton color="error" icon={<DeleteOutlined />} disabled={Boolean(shownVersion?.isFrozen)}
                onClick={() => store.dialogOpen('sql-tsql-version-remove', { id, version: shown.version, number: shown.number, name: tsql.name })}>{t('Remove v{number}…', { number: shown.number })}</ActionButton></span>
            </Tooltip>
            <ActionButton onClick={() => store.go(tsql.path)}>{t('Back to v{number}', { number: tsql.headNumber })}</ActionButton>
          </>
        )}
      </Stack>
      <Paper variant="outlined" sx={{ flex: 1, minHeight: 220, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <Stack direction="row" spacing={1} sx={{ flex: 'none', alignItems: 'center', height: 34, pl: 1.5, pr: 0.75, borderBottom: 1, borderColor: 'divider' }}>
          <Typography variant="subtitle2" sx={{ fontSize: 12.5 }}>{t('T-SQL · v{number}', { number: shown?.number ?? tsql.headNumber })}</Typography>
          {isHeadShown ? <StatusChip label="current" color="primary" /> : <StatusChip label="read only" />}
          {shownVersion?.isFrozen && <Chip size="small" color="info" variant="outlined" icon={<LockOutlined sx={{ fontSize: '13px !important' }} />} label={t('frozen')} sx={{ height: 20, fontSize: 11.5 }} />}
        </Stack>
        <Box sx={{ flex: 1, minHeight: 0 }}>
          {isHeadShown ? <CodeEditor lang="sql" label={t('T-SQL text')} value={draft?.sql ?? ''} onChange={(sql) => sqlStore.tsqlSqlSet(id, sql)} onSave={() => sqlStore.tsqlSave(id, isFrozen)} />
            : <CodeEditor key={`v${shown.number}`} lang="sql" label={t('T-SQL text')} value={shown.sql} isReadOnly />}
        </Box>
      </Paper>
    </WorkPage>
  );
});

// the head is frozen: why, in a word beside the name
function FrozenHeadChip({ count, number }) {
  return (
    <Tooltip title={t('Version {number} is used by {count} queries: it is frozen. The text is saved as a new version.', { number, count })} disableInteractive>
      <Chip size="small" color="info" variant="outlined" icon={<LockOutlined sx={{ fontSize: '13px !important' }} />} label={t('v{number} frozen', { number })} sx={{ height: 22 }} />
    </Tooltip>
  );
}

// The versions of a text, the latest first, each with the queries bound to it: a click shows its text.
// Tight and of a height of its own, so a long history does not push the text away
const VersionTable = observer(function VersionTable({ tsql, shownNumber }) {
  return (
    <Box sx={{ flex: 'none', mt: 1.75, maxHeight: 190, overflowY: 'auto', border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
      <DataTable tableId="sql-tsql-version" rowList={tsql.versionList} rowKey={(row) => row.versionId} chosenKey={tsql.versionList.find((one) => one.number === shownNumber)?.versionId}
        onRowClick={(row) => store.go(row.isHead ? tsql.path : row.path)}
        columnList={[
          { key: 'number', title: 'Version', isNoWrap: true, render: (row) => <Typography component="span" variant="inherit" sx={{ fontWeight: 600 }}>{`v${row.number}`}</Typography> },
          { key: 'state', title: '', isNoWrap: true, render: (row) => (
            <Stack direction="row" sx={{ gap: 0.5 }}>
              {row.isHead && <StatusChip label="current" color="primary" />}
              {row.isFrozen && <Chip size="small" color="info" variant="outlined" icon={<LockOutlined sx={{ fontSize: '12px !important' }} />} label={t('frozen')} sx={{ height: 20, fontSize: 11.5 }} />}
            </Stack>
          ) },
          { key: 'time', title: 'Saved', isNoWrap: true, render: (row) => timeShort(row.time) },
          { key: 'note', title: 'Note', render: (row) => (row.note === 'made' ? t('made') : row.note) },
          { key: 'useList', title: 'Bound to it', render: (row) => <UseList useList={row.useList} /> },
        ]} />
    </Box>
  );
});

// A new conversion of the version shown, made at once and bound to it: a FetchXML query, a C# or a JavaScript program
function ConvertMenu({ tsql, version }) {
  const [anchor, setAnchor] = useState(null);
  if (!version) return null;
  return (
    <>
      <ActionButton icon={<CallSplitOutlined />} onClick={(event) => setAnchor(event.currentTarget)} aria-haspopup="menu">{t('Convert v{number}…', { number: version.number })}</ActionButton>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        <Typography color="text.secondary" sx={{ px: 2, pt: 0.5, pb: 1, fontSize: 12.5, maxWidth: 340 }}>{t('A new query bound to version {number}: its text is that version, frozen', { number: version.number })}</Typography>
        {['fetchxml', 'csharp', 'javascript'].map((target) => (
          <MenuItem key={target} dense onClick={() => { setAnchor(null); sqlStore.queryNew(target, null, { tsql: tsql.id, version: version.versionId }); }}>
            <ListItemText primary={t(NEW_WORD[target])} />
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}

// ---------- the runtimes

const ROLE_LABEL = { language: 'Language', platform: 'Runs on', api: 'API of Dataverse', package: 'Package', auth: 'Signs in with' };

export const RuntimeListPage = observer(function RuntimeListPage() {
  useEffect(() => { sqlStore.runtimeListLoad(); }, []);
  const useCountOf = (runtime) => store.sqlQueryList.filter((one) => one.runtime === runtime.id).length;
  return (
    <Page kind="runtime-list" title={t('Runtimes')} lead={t('What each conversion becomes runs with: its language, what runs it, the API it reads Dataverse through, and the versions of each, as the files written for it say them.')}>
      <Section title={t('Runtimes')}>
        <DataTable tableId="sql-runtime" rowList={sqlStore.runtimeList} rowKey={(row) => row.id} onRowClick={(row) => store.go(`${RUNTIME_PATH}/${row.id}`)}
          columnList={[{ key: 'label', title: 'Runtime', render: (row) => <ResourceLink path={`${RUNTIME_PATH}/${row.id}`} /> },
            { key: 'target', title: 'Conversion', isNoWrap: true, render: (row) => t(WRITTEN_AS[row.target] ?? row.target) },
            { key: 'text', title: 'What it holds', render: (row) => t(row.text) }, { key: 'use', title: 'Queries', isNum: true, render: (row) => useCountOf(row) }]} />
      </Section>
    </Page>
  );
});

export const RuntimePage = observer(function RuntimePage({ id }) {
  useEffect(() => { sqlStore.runtimeListLoad(); }, []);
  const runtime = sqlStore.runtimeOf(id);
  if (!runtime) return <Page kind="runtime" title={t('Runtime')} lead={sqlStore.runtimeList.length ? t('There is no such runtime.') : t('Reading…')} />;
  const queryList = store.sqlQueryList.filter((one) => one.runtime === id);
  return (
    <Page kind="runtime" title={t(runtime.label)} lead={t(runtime.what)} badge={<StatusChip label="built in" />}>
      <Section title={t('What it is made of')}>
        <DataTable tableId="sql-runtime-part" rowList={runtime.partList} rowKey={(row) => `${row.role}:${row.name}`}
          columnList={[{ key: 'role', title: 'Part', isNoWrap: true, render: (row) => t(ROLE_LABEL[row.role] ?? row.role) }, { key: 'name', title: 'Name', render: (row) => t(row.name) },
            { key: 'version', title: 'Version', isNoWrap: true, render: (row) => row.version || '–' }, { key: 'detail', title: 'How', render: (row) => t(row.detail) }]} />
      </Section>
      <Section title={t('Queries on it')} action={<ActionButton icon={<AddOutlined />} busyKey="sql-query-create" onClick={() => sqlStore.queryNew(runtime.target)}>{NEW_WORD[runtime.target]}</ActionButton>}>
        <DataTable tableId="sql-runtime-query" rowList={queryList} rowKey={(row) => row.id} onRowClick={(row) => store.go(row.path)} empty="No query kept runs on it."
          columnList={[{ key: 'name', title: 'Name', render: (row) => <ResourceLink path={row.path} /> }, QUERY_TEXT_COLUMN, { key: 'time', title: 'Changed', isNoWrap: true, render: (row) => timeShort(row.time) }]} />
      </Section>
    </Page>
  );
});

