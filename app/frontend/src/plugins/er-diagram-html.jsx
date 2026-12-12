// The ER diagram as one HTML file (doc/dmt_impl_plugin_er_diagram_html.md): a built-in plugin, like
// the option-set Excel export. Its panel chooses one saved version of a canvas made by a scan and one
// saved version of the option-set list (or none), and a table scope narrowing what is drawn (none: every
// table of the canvas); nothing is read from the database. The export is
// a request sent to the database (database.er.export); its reply names exactly what it was made of
// and downloads the file again at any time.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import { ActionButton, ExportIcon, FormDialog, SelectField, timeShort } from '@wwf971/react-comp-misc/mui';
import { language, t } from '../i18n.js';
import { store } from '../store.js';
import { ExportFileNameField, exportFileDownload, fileNameProblem } from './export-file.jsx';
import { scanLabel } from './option-set-excel.jsx';
import { readingChosenRead } from '../graph/database-scenes.js';
import { ScopeRefField } from '../scope/ScopeRefField.jsx';
import { uiState } from '../ui-state.js';

const TITLE = 'Export: ER diagram as HTML';
const EXTENSION = '.html';
// the value of the option-set choice meaning: no list, the sets the canvas holds alone
const CHOICE_NONE = 'none';
const choiceKeyOf = (one) => `${one.itemKey}:${one.versionId}`;

function fileNameDefault(database) {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, '0');
  return `er-${database}-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
}

const downloadHtml = (exportId) => exportFileDownload('er-diagram-html/download', exportId);

const versionLabel = (one) => t(one.isHead ? '{time} · {version} · head' : '{time} · {version}', { time: timeShort(one.time), version: one.versionId });

// what the reply of an export says: what is drawn, and exactly what it was made of
const ErResult = observer(function ErResult({ data }) {
  const { source } = data;
  const choice = source.choiceList;
  return (
    <Stack spacing={0.75}>
      <Typography variant="body2">{t('{tables} tables · {choices} option sets', { tables: data.tableCount, choices: data.choiceCount })}
        {data.choiceAsideCount ? ` · ${t('{count} more global option sets no column uses', { count: data.choiceAsideCount })}` : ''}</Typography>
      <Typography variant="caption" color="text.secondary" component="div">
        {t('Canvas: {name} · version {version} · read {time}', { name: t(source.canvas.name || source.canvas.key), version: source.canvas.versionId, time: timeShort(source.canvas.time) })}
      </Typography>
      <Typography variant="caption" color="text.secondary" component="div">
        {choice ? `${t('Option sets: version {version} · read {time}', { version: choice.versionId, time: timeShort(choice.time) })} · ${t(scanLabel(choice.scan))}` : t('Option sets: none, those the canvas holds')}
      </Typography>
      {source.tableScope && <Typography variant="caption" color="text.secondary" component="div">{t('Narrowed to the scope {name}: {count} of {total} tables', { name: source.tableScope.text, count: source.tableScope.tableCount, total: source.tableScope.tableTotal })}</Typography>}
      <Typography variant="caption" color="text.secondary" component="div">{t('Object {object} · {file}', { object: source.object, file: data.fileName })}</Typography>
      <Stack direction="row">
        <ActionButton icon={<FileDownloadOutlined />} busyKey={`er-download:${data.exportId}`}
          onClick={() => store.run(`er-download:${data.exportId}`, () => downloadHtml(data.exportId))}>{t('Download HTML')}</ActionButton>
      </Stack>
    </Stack>
  );
});

const ErDialog = observer(function ErDialog({ database, onClose }) {
  const [input, setInput] = useState(null);
  const [error, setError] = useState('');
  const [canvasId, setCanvasId] = useState('');
  const [canvasVersion, setCanvasVersion] = useState('');
  const [choiceKey, setChoiceKey] = useState(CHOICE_NONE);
  const [fileName, setFileName] = useState(() => fileNameDefault(database));
  // the table scope it is narrowed by: the one the canvas is looked at through, to start with
  const [scopeList, setScopeList] = useState([]);
  const [tableScope, setTableScope] = useState(null);
  useEffect(() => { store.call('scope/list', { holder: database }).then((out) => setScopeList(out.scopeList ?? [])).catch(() => setScopeList([])); }, [database]);
  const fileNameError = fileNameProblem(fileName, EXTENSION);
  const busyKey = `er-export:${database}`;
  const busy = Boolean(store.busy[busyKey]);
  const canvas = input?.canvasList.find((one) => one.id === canvasId);
  const choice = input?.choiceVersionList.find((one) => choiceKeyOf(one) === choiceKey);
  const canvasChoose = (one) => {
    setCanvasId(one.id);
    setCanvasVersion((one.versionList.find((version) => version.isHead) ?? one.versionList[0])?.versionId ?? '');
    setTableScope(readingChosenRead(uiState.get('database.readingChosen'), database, one.id).scope);
  };
  useEffect(() => {
    let active = true;
    store.call('er-diagram-html/input', { id: database }).then((data) => {
      if (!active) return;
      setInput(data);
      const first = data.canvasList.find((one) => one.id === data.canvasDefault);
      if (first) canvasChoose(first);
      if (data.choiceDefault) setChoiceKey(choiceKeyOf(data.choiceDefault));
    }).catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [database]);
  const submit = () => store.run(busyKey, async () => {
    setError('');
    const reply = await store.messageSend('database.er.export', `/database/${database}`, {
      canvas: canvasId, canvasVersion, isChoiceList: Boolean(choice), ...(choice ? { choiceItemKey: choice.itemKey, choiceVersion: choice.versionId } : {}),
      fileName: fileName.trim(), language: language.code, ...(tableScope?.scope ? { tableScope } : {}),
    }, TITLE);
    await store.refresh();
    if (!reply || reply.status !== 'ok') {
      setError(t('Export failed. See Activity for details.'));
      return;
    }
    const result = reply.content.find((block) => block.name === 'er-diagram-html')?.data;
    if (!result) throw new Error(t('The export returned no file.'));
    await downloadHtml(result.exportId);
    onClose();
  });
  const canvasList = input?.canvasList ?? [];
  return (
    <FormDialog title={t(TITLE)} width="sm" onClose={onClose} isCloseDisabled={busy}
      lead={t('One saved version of a canvas made by a scan, drawn as its scenes in one HTML file that opens without the app: a table or an option set is clicked into. Nothing is read from the database.')}
      busyKey={busyKey} actionLabel={t('Export HTML')} actionIcon={<ExportIcon />} onAction={submit}
      isDisabled={!canvas || !canvasVersion || Boolean(fileNameError)}
      actionWhy={!canvas ? t('Choose a canvas made by a scan first.') : !canvasVersion ? t('Choose a version first.') : t('The name of the file is not right yet.')}>
      {error && <Alert severity="error">{error}</Alert>}
      {!input && !error && <Typography>{t('Reading…')}</Typography>}
      {input && <>
        {!canvasList.length && <Alert severity="info">{t('No canvas made by a scan yet. Run “Scan: every table” (or another scan of tables) from the page of the database.')}</Alert>}
        <SelectField label={t('Canvas made by a scan')} value={canvasId} disabled={busy || !canvasList.length}
          onChange={(id) => canvasChoose(canvasList.find((one) => one.id === id))}
          optionList={canvasList.map((one) => ({ value: one.id, label: t('{name} · {count} tables', { name: t(one.name), count: one.tableCount }) }))} />
        <SelectField label={t('Version of the canvas')} value={canvasVersion} disabled={busy || !canvas} onChange={setCanvasVersion}
          optionList={(canvas?.versionList ?? []).map((one) => ({ value: one.versionId, label: versionLabel(one) }))} />
        <SelectField label={t('Option sets')} value={choiceKey} disabled={busy} onChange={setChoiceKey}
          helperText={t('A set of the list takes the place of the set of the same name on the canvas; global sets no column uses are scenes of their own, in the menu of the path bar.')}
          optionList={[{ value: CHOICE_NONE, label: t('None: those the canvas holds') },
            ...input.choiceVersionList.map((one) => ({ value: choiceKeyOf(one), label: t(one.isHead ? '{time} · {version} · {scan} · head' : '{time} · {version} · {scan}', { time: timeShort(one.time), version: one.versionId, scan: t(scanLabel(one)) }) }))]} />
        <ScopeRefField label={t('Tables drawn')} type="table" value={tableScope} onChange={setTableScope} disabled={busy} emptyLabel={t('Every table of the canvas')}
          holderList={[{ holder: database, label: input.database.name, scopeList }]} helperText={t('A table scope of the database narrows the diagram to its tables, and the option sets they use.')} />
        <ExportFileNameField value={fileName} onChange={setFileName} disabled={busy} extension={EXTENSION} />
      </>}
    </FormDialog>
  );
});

export const erDiagramHtml = {
  id: 'er-diagram-html',
  actions: [{ id: 'database.er.export', resource: 'database', slot: 'canvas', label: 'Export the ER diagram as HTML', dialog: 'er-diagram-html', icon: <AccountTreeOutlined /> }],
  dialogs: { 'er-diagram-html': ErDialog },
  messageComponents: { 'er-diagram-html': ErResult },
};
