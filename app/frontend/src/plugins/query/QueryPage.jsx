// The pages of the plugin Query (doc/dmt_impl_plugin_query.md#in-the-app):
//
//   {plugin}                 its landing page: the queries kept, the results kept, New query
//   {plugin}/query/{id}      a query: the database it is asked of, what it is written in, its text, Run;
//                            what the last run answered under it; its results kept
//   {plugin}/result          the results kept
//   {plugin}/result/{id}     a result kept: the query as it was, its rows
//
// A query is made at once, with no form. What is typed of it is a draft until it is saved (Save, Discard);
// Run runs what is written, saved or not, and never saves.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import ToggleButton from '@mui/material/ToggleButton';
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup';
import Typography from '@mui/material/Typography';
import AddOutlined from '@mui/icons-material/AddOutlined';
import CodeOutlined from '@mui/icons-material/CodeOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import PlayArrowOutlined from '@mui/icons-material/PlayArrowOutlined';
import SaveOutlined from '@mui/icons-material/SaveOutlined';
import UndoOutlined from '@mui/icons-material/UndoOutlined';
import { ActionButton, ActionMenu, DataTable, Empty, FormDialog, NameCell, Page, ResourceIcon, RowActions, Section, SelectField, StatusChip, TimeText } from '@wwf971/react-comp-misc/mui';
import { CodeEditor } from '@wwf971/react-comp-misc/mui/CodeEditor.jsx';
import { SteadyText } from '@wwf971/react-comp-misc/mui/SteadyText.jsx';
import { store } from '../../store.js';
import { t } from '../../i18n.js';
import { uiState } from '../../ui-state.js';
import { pluginDatabaseOptionList } from '../plugin-act.js';
import { PluginItemExportButton, PluginItemImportButton } from '../plugin-item.jsx';
import { ResultView } from './QueryResult.jsx';
import { queryDuplicate, queryNew, queryRemove, queryRun, querySave } from './query-act.js';
import {
  LANGUAGE_CODE, LANGUAGE_LABEL, LANGUAGE_WHAT, PROBLEM_TONE, QUERY_KIND, ROW_MAX_LIST, STATE_LABEL, STATE_STATUS, draftAsPatch, draftAsQuery, problemListSorted, queryDraftOf, queryIsDirty, rowMaxLabel,
} from './query-data.js';

// what the instance holds, read again whenever everything is (after any write)
function useHome(ctx) {
  const [home, setHome] = useState(null);
  useEffect(() => {
    let isCurrent = true;
    ctx.call('plugin/query/home').then((out) => { if (isCurrent) setHome(out); }).catch((error) => { if (isCurrent) setHome({ error: error.message, queryList: [], resultList: [], databaseList: [] }); });
    return () => { isCurrent = false; };
  }, [ctx.host, ctx.instance, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  return home;
}

const rowsText = (count) => (count === undefined || count === null ? '' : Number(count).toLocaleString('en-US'));

// ---------- the lists

function QueryMore({ ctx, query }) {
  return (
    <ActionMenu label="More" icon={<MoreHoriz />} itemList={[
      { id: 'duplicate', label: 'Duplicate', icon: <ContentCopyOutlined fontSize="small" /> },
      { id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> },
    ]} onChoose={(item) => (item.id === 'duplicate' ? queryDuplicate(ctx, query.id) : store.dialogOpen('plugin-query-remove', { ctx, query }))} />
  );
}

function QueryTable({ ctx, queryList }) {
  return (
    <DataTable tableId="plugin-query" rowList={queryList} rowKey={(row) => row.id} onRowClick={(row) => ctx.go('query', row.id)}
      empty="No query yet. New query makes one and opens it."
      columnList={[
        { key: 'name', title: 'Query', render: (row) => <NameCell name={row.name} isWrapAllowed /> },
        { key: 'language', title: 'Written in', isNoWrap: true, render: (row) => LANGUAGE_LABEL[row.language] ?? row.language },
        { key: 'database', title: 'Database', render: (row) => (row.databaseFound ? (row.databaseFound.isFound ? row.databaseFound.name : t('{name} (not here any more)', { name: row.database?.name ?? '' })) : '') },
        { key: 'last', title: 'Last run', isNoWrap: true, render: (row) => (row.resultLatest ? <StatusChip status={STATE_STATUS[row.resultLatest.state] ?? 'pending'} label={STATE_LABEL[row.resultLatest.state] ?? row.resultLatest.state} /> : '') },
        { key: 'rows', title: 'Rows', isNum: true, render: (row) => rowsText(row.resultLatest?.rowCount) },
        { key: 'kept', title: 'Results kept', isNum: true, render: (row) => row.resultKeptList?.length || '' },
        { key: 'timeUpdated', title: 'Changed', isNoWrap: true, render: (row) => <TimeText value={row.timeUpdated} /> },
        { key: 'more', title: '', isTight: true, render: (row) => <RowActions slotList={[{ key: 'more', node: <QueryMore ctx={ctx} query={row} /> }]} /> },
      ]} />
  );
}

function ResultTable({ ctx, resultList, empty }) {
  return (
    <DataTable tableId="plugin-query-result" rowList={resultList} rowKey={(row) => row.id} onRowClick={(row) => ctx.go('result', row.id)} empty={empty}
      columnList={[
        { key: 'name', title: 'Result', render: (row) => <NameCell name={row.name} isWrapAllowed /> },
        { key: 'query', title: 'Query', render: (row) => row.queryName },
        { key: 'database', title: 'Database', render: (row) => row.databaseName },
        { key: 'rows', title: 'Rows', isNum: true, render: (row) => rowsText(row.rowCount) },
        { key: 'state', title: 'State', isNoWrap: true, render: (row) => <StatusChip status={STATE_STATUS[row.state] ?? 'pending'} label={STATE_LABEL[row.state] ?? row.state} /> },
        { key: 'timeStart', title: 'Run at', isNoWrap: true, render: (row) => <TimeText value={row.timeStart} /> },
        { key: 'more', title: '', isTight: true, render: (row) => <RowActions slotList={[{ key: 'more', node: (
          <ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]} onChoose={() => store.dialogOpen('plugin-query-result-remove', { ctx, result: row })} />
        ) }]} /> },
      ]} />
  );
}

const KEPT_EMPTY = 'No result kept yet. Under a query that was run, Keep this result… keeps what it answered.';

const QueryHome = observer(function QueryHome({ ctx }) {
  const home = useHome(ctx);
  const queryList = home?.queryList ?? [];
  const keptList = (home?.resultList ?? []).filter((one) => one.isKept);
  return (
    <Page kind={QUERY_KIND.plugin} title={t('Query')}
      lead={t('Ask a database directly, in SQL or in FetchXML, and read its rows. A query is kept to ask again; what one answered can be kept with the query as it was, to look at later and to hand on as an Excel workbook.')}
      action={<>
        <ActionButton icon={<AddOutlined />} variant="contained" busyKey="plugin-query-create" disabled={!home} disabledWhy={t('Reading…')} onClick={() => queryNew(ctx, queryList)}>New query</ActionButton>
        <PluginItemImportButton ctx={ctx} />
      </>}>
      {!home ? <LinearProgress sx={{ mt: 4 }} /> : (
        <>
          {home.error && <Typography color="error" variant="body2" sx={{ mt: 2 }}>{home.error}</Typography>}
          <Section title={t('Queries')}><QueryTable ctx={ctx} queryList={queryList} /></Section>
          <Section title={t('Results kept')} lead={t('What a query answered, kept with the query as it was: each stays until it is removed, whatever becomes of its query.')}>
            <ResultTable ctx={ctx} resultList={keptList} empty={KEPT_EMPTY} />
          </Section>
          <Section title={t('Where it is kept')} lead={t('Everything of this plugin lies in a folder of its own: its queries as files, its results with their rows.')}>
            <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{home.instance?.dir}</Typography>
          </Section>
        </>
      )}
    </Page>
  );
});

const ResultListPage = observer(function ResultListPage({ ctx }) {
  const home = useHome(ctx);
  return (
    <Page kind={QUERY_KIND.result} title={t('Results kept')} lead={t('What a query answered, kept with the query as it was: each stays until it is removed, whatever becomes of its query.')}>
      <Section>{!home ? <LinearProgress /> : <ResultTable ctx={ctx} resultList={home.resultList.filter((one) => one.isKept)} empty={KEPT_EMPTY} />}</Section>
    </Page>
  );
});

// ---------- a query

// what the translation says of the text, the errors and what is worth a look, each with its place
function ProblemLines({ problemList }) {
  const shown = problemListSorted(problemList).filter((one) => one.level !== 'note').slice(0, 8);
  if (shown.length === 0) return null;
  return (
    <Stack spacing={0.25} sx={{ mt: 1 }}>
      {shown.map((one, index) => (
        <Typography key={`${one.offset}-${index}`} variant="body2" sx={{ color: PROBLEM_TONE[one.level] ?? 'text.secondary', fontVariantNumeric: 'tabular-nums', overflowWrap: 'anywhere' }}>
          {t('Line {line}, column {column}: {text}', { line: one.line ?? 1, column: one.column ?? 1, text: t(one.text) })}
        </Typography>
      ))}
    </Stack>
  );
}

const TEXT_HEIGHT_MIN = 120;

const QueryDetail = observer(function QueryDetail({ ctx, id }) {
  const home = useHome(ctx);
  const [query, setQuery] = useState(null);
  const [draft, setDraft] = useState(null);
  const [said, setSaid] = useState(null);
  const [resultId, setResultId] = useState('');
  useEffect(() => {
    let isCurrent = true;
    ctx.call('plugin/query/get', { id }).then((out) => {
      if (!isCurrent) return;
      setQuery(out);
      // what was being written stays while the query is read again; another query starts from what is kept
      setDraft((before) => (before && before.id === id ? before : { id, ...queryDraftOf(out) }));
      setResultId((before) => before || out.resultLatest?.id || '');
    }).catch((error) => { if (isCurrent) setQuery({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setResultId(''); setSaid(null); }, [id]);
  // what the text is as a FetchXML query, asked a moment after the last change of it
  useEffect(() => {
    if (!draft) return undefined;
    let isCurrent = true;
    const timer = setTimeout(() => {
      ctx.call('plugin/query/translate', { id, query: draftAsQuery(draft) }).then((out) => { if (isCurrent) setSaid(out); }).catch(() => { if (isCurrent) setSaid(null); });
    }, 350);
    return () => { isCurrent = false; clearTimeout(timer); };
  }, [draft?.text, draft?.language, draft?.database]); // eslint-disable-line react-hooks/exhaustive-deps
  const node = store.graph.get(ctx.pathOf('query', id));
  if (!query || !draft) return <Page kind={QUERY_KIND.query} title={node?.label ?? '…'} lead={t('Reading…')} />;
  if (query.error) return <Page kind={QUERY_KIND.query} title={node?.label ?? t('Query')}><Section><Empty>{t('This query is not here any more.')}</Empty></Section></Page>;
  const isDirty = queryIsDirty(query, draft);
  const databaseList = home?.databaseList ?? [];
  const isDatabaseGone = Boolean(draft.database) && home && !databaseList.some((one) => one.id === draft.database);
  const errorList = (said?.problemList ?? []).filter((one) => one.level === 'error');
  const runWhy = !draft.text.trim() ? t('The query is empty.') : !draft.database ? t('Choose the database the query is asked of.')
    : isDatabaseGone ? t('Its database is not here any more: choose another.') : errorList.length ? t('The text cannot be run as it is: see what is said under it.') : '';
  const change = (patch) => setDraft((before) => ({ ...before, ...patch }));
  const run = () => { if (!runWhy) queryRun(ctx, id, draftAsQuery(draft, query.name)).then((out) => { if (out) setResultId(out.id); }); };
  const save = () => { if (isDirty) querySave(ctx, id, draftAsPatch(draft)); };
  const keptList = query.resultKeptList ?? [];
  return (
    <Page kind={QUERY_KIND.query} title={query.name} path={ctx.pathOf('query', id)} isWide
      badge={isDirty ? <StatusChip status="warning" label="Not saved" /> : null}
      action={<>
        <ActionButton icon={<PlayArrowOutlined />} variant="contained" busyKey="plugin-query-run" disabled={Boolean(runWhy)} disabledWhy={runWhy} onClick={run}>Run</ActionButton>
        <ActionButton icon={<SaveOutlined />} busyKey="plugin-query-save" disabled={!isDirty} disabledWhy={t('Nothing was changed since it was saved.')} onClick={save}>Save</ActionButton>
        <ActionButton icon={<UndoOutlined />} disabled={!isDirty} disabledWhy={t('Nothing was changed since it was saved.')} onClick={() => setDraft({ id, ...queryDraftOf(query) })}>Discard</ActionButton>
        <PluginItemExportButton ctx={ctx} what="query" id={id} name={query.name} />
        <QueryMore ctx={ctx} query={query} />
      </>}>
      <Section>
        {/* what the query is asked of and how: each said by its own label, side by side */}
        <Stack direction="row" spacing={2} sx={{ alignItems: 'flex-end', flexWrap: 'wrap', rowGap: 1.5 }}>
          <SelectField label={t('Database asked')} value={draft.database} isSearchable fullWidth={false} size="small" onChange={(value) => change({ database: value })} emptyLabel={t('Choose a database')}
            optionList={pluginDatabaseOptionList(databaseList, query.database?.id === draft.database ? query.database : null)} sx={{ width: 280 }} />
          <SelectField label={t('Rows a run reads at most')} value={draft.rowMax} fullWidth={false} size="small" onChange={(value) => change({ rowMax: Number(value) })}
            optionList={[...new Set([...ROW_MAX_LIST, draft.rowMax])].map((value) => ({ value, label: rowMaxLabel(value, t) }))} sx={{ width: 200 }} />
          <Stack spacing={0.25}>
            <Typography variant="caption" color="text.secondary" id="plugin-query-language">{t('Written in')}</Typography>
            <ToggleButtonGroup exclusive size="small" value={draft.language} aria-labelledby="plugin-query-language" onChange={(event, next) => { if (next) change({ language: next }); }}>
              {Object.keys(LANGUAGE_LABEL).map((language) => (
                <ToggleButton key={language} value={language} title={t(LANGUAGE_WHAT[language])} sx={{ px: 1.5, py: 0.5, textTransform: 'none' }}>
                  <SteadyText isBold={draft.language === language}>{LANGUAGE_LABEL[language]}</SteadyText>
                </ToggleButton>
              ))}
            </ToggleButtonGroup>
          </Stack>
          <Box sx={{ flex: 1 }} />
          {draft.language === 'sql' && (
            <ActionButton size="small" icon={<CodeOutlined />} disabled={!said?.isOk} disabledWhy={t('The text is not a FetchXML query yet: see what is said under it.')}
              onClick={() => store.dialogOpen('plugin-query-fetchxml', { fetchXml: said?.fetchXml ?? '' })}>The FetchXML sent…</ActionButton>
          )}
        </Stack>
        {isDatabaseGone && <Typography variant="body2" color="warning.main" sx={{ mt: 1 }}>{t('The database this query was asked of ({name}) is not here any more. The query is as it was: choose another database to run it.', { name: query.database?.name ?? draft.database })}</Typography>}
        {home && databaseList.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{t('This tool has no database yet: import a database or a connection first (the landing page of the tool).')}</Typography>}
        {/* the text, as high as the reader made it (its lower right corner is dragged), remembered */}
        <Box onPointerUp={(event) => { const height = Math.round(event.currentTarget.offsetHeight); if (height !== uiState.get('plugin.query.textHeight')) uiState.set('plugin.query.textHeight', Math.max(TEXT_HEIGHT_MIN, Math.min(900, height))); }}
          sx={{ mt: 2, height: uiState.get('plugin.query.textHeight'), minHeight: TEXT_HEIGHT_MIN, maxHeight: 900, resize: 'vertical', overflow: 'hidden', border: 1, borderColor: 'divider', borderRadius: 1, bgcolor: 'background.paper' }}>
          <CodeEditor lang={LANGUAGE_CODE[draft.language]} label={LANGUAGE_LABEL[draft.language]} value={draft.text} onChange={(text) => change({ text })} onSave={save} onRun={run}
            problemList={draft.language === 'sql' ? said?.problemList : undefined} placeholder={t('SELECT name FROM account WHERE statecode = 0')} />
        </Box>
        <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>{t('Ctrl/⌘+Enter runs what is written; Ctrl/⌘+S saves it. Run never saves.')}</Typography>
        <ProblemLines problemList={said?.problemList} />
      </Section>
      <Section title={t('What it answered')} lead={t('The rows of the last run. The next run replaces them, unless the result is kept.')}>
        <ResultView ctx={ctx} resultId={resultId} />
      </Section>
      {keptList.length > 0 && (
        <Section title={t('Results kept of this query')}>
          <ResultTable ctx={ctx} resultList={keptList.map((one) => ({ ...one, queryName: one.queryName || query.name }))} empty={KEPT_EMPTY} />
        </Section>
      )}
    </Page>
  );
});

// ---------- a result kept

const ResultDetail = observer(function ResultDetail({ ctx, id }) {
  const [result, setResult] = useState(null);
  useEffect(() => {
    let isCurrent = true;
    ctx.call('plugin/query/result/get', { id }).then((out) => { if (isCurrent) setResult(out); }).catch((error) => { if (isCurrent) setResult({ error: error.message }); });
    return () => { isCurrent = false; };
  }, [id, store.refreshCount]); // eslint-disable-line react-hooks/exhaustive-deps
  const node = store.graph.get(ctx.pathOf('result', id));
  if (!result) return <Page kind={QUERY_KIND.result} title={node?.label ?? '…'} lead={t('Reading…')} />;
  if (result.error) return <Page kind={QUERY_KIND.result} title={node?.label ?? t('Result')}><Section><Empty>{t('This result is not here any more.')}</Empty></Section></Page>;
  const query = result.query ?? {};
  return (
    <Page kind={QUERY_KIND.result} title={result.name} path={ctx.pathOf('result', id)} isWide
      lead={t('What the query {query} answered, kept with the query as it was then. Read only: nothing here follows the query any more.', { query: query.name ?? '' })}
      action={<ActionMenu label="More" icon={<MoreHoriz />} itemList={[{ id: 'remove', label: 'Remove…', icon: <DeleteOutline fontSize="small" /> }]} onChoose={() => store.dialogOpen('plugin-query-result-remove', { ctx, result })} />}>
      <Section title={t('The query as it was')} lead={query.description || undefined}
        action={query.language === 'sql' ? <ActionButton size="small" icon={<CodeOutlined />} onClick={() => store.dialogOpen('plugin-query-fetchxml', { fetchXml: result.fetchXml ?? '' })}>The FetchXML sent…</ActionButton> : null}>
        <Box sx={{ height: 220, border: 1, borderColor: 'divider', borderRadius: 1, overflow: 'hidden', bgcolor: 'background.paper' }}>
          <CodeEditor lang={LANGUAGE_CODE[query.language] ?? 'sql'} label={LANGUAGE_LABEL[query.language] ?? 'SQL'} value={query.text ?? ''} isReadOnly />
        </Box>
      </Section>
      <Section title={t('Its rows')}>
        <ResultView ctx={ctx} resultId={id} isKeptPage />
      </Section>
    </Page>
  );
});

// ---------- removing a query: asked first

function QueryRemove({ ctx, query, onClose }) {
  const kept = query.resultKeptList?.length ?? 0;
  return (
    <FormDialog title={t('Remove {name}?', { name: query.name })} actionLabel={t('Remove')} actionColor="error" actionIcon={<DeleteOutline />} busyKey="plugin-query-remove"
      onAction={() => queryRemove(ctx, query.id)} onClose={onClose} lead={t('Its file is taken away for good, with what its last run answered.')}>
      {kept > 0 && <Typography variant="body2">{t('Its {count} results kept stay: each holds the query as it was.', { count: kept })}</Typography>}
    </FormDialog>
  );
}

export const queryPageDialogs = { 'plugin-query-remove': QueryRemove };

export const QueryView = observer(function QueryView({ ctx, partList }) {
  const [what, id] = partList;
  if (what === 'query' && id) return <QueryDetail key={id} ctx={ctx} id={id} />;
  if (what === 'result') return id ? <ResultDetail key={id} ctx={ctx} id={id} /> : <ResultListPage ctx={ctx} />;
  return <QueryHome ctx={ctx} />;
});

// the mark of the plugin where a page names it (the tile of the plugins, the path)
export const QueryMark = ({ size = 26 }) => <ResourceIcon kind={QUERY_KIND.plugin} size={size} />;
