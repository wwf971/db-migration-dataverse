// The forms of the plugin ER diagram visualization: a diagram drawn from a table scan result and written at once
// as one HTML page (what it is drawn from chosen among what is found in the workspace, or loaded from a file; an
// option set scan result or none; a table scope narrowing it); the page of a diagram kept written again.
// Nothing is read from a database.
import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Typography from '@mui/material/Typography';
import { ExportIcon, FormDialog } from '@wwf971/react-comp-misc/mui';
import { isApp } from '../../api.js';
import { readingChosenRead } from '../../graph/database-scenes.js';
import { language, t } from '../../i18n.js';
import { ItemSelectField } from '../../kind/ItemSelectField.jsx';
import { choiceScanLabel } from '../../kind/core-word.js';
import { ScopeRefField } from '../../scope/ScopeRefField.jsx';
import { store } from '../../store.js';
import { uiState } from '../../ui-state.js';
import { ExportFileNameField, fileNameOf, fileNameProblem } from '../export-file.jsx';
import { TYPE_OPTION_SET_SCAN, TYPE_SCAN, erDraw, erPageWrite, pluginRef } from './er-act.js';

const TITLE = 'Export: ER diagram as HTML';
const EXTENSION = '.html';
const withExtension = (name) => (name.trim().toLowerCase().endsWith(EXTENSION) ? name.trim() : `${name.trim()}${EXTENSION}`);

function fileNameDefault(word) {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, '0');
  return fileNameOf(`er-${word}-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`, 'er-diagram');
}

// database: the database whose page the form was opened from (what it holds is chosen at first); scan, optionSets:
// what is chosen at first instead (a row of the page of the plugin it was drawn from)
const ErDraw = observer(function ErDraw({ database = '', scan: scanFirst = null, optionSets: optionSetsFirst = null, onClose }) {
  const [scan, setScan] = useState(scanFirst);
  const [optionSets, setOptionSets] = useState(optionSetsFirst);
  const [tableScope, setTableScope] = useState(null);
  const [holder, setHolder] = useState(null);
  const [fileName, setFileName] = useState(() => fileNameDefault(database || 'diagram'));
  const [error, setError] = useState('');
  const first = database && !scanFirst ? { kind: 'database', id: database } : undefined;
  // the table scopes offered: those of the database holding the scan result chosen
  const holderId = scan?.resource.kind === 'database' ? scan.resource.id : '';
  useEffect(() => {
    if (!holderId) { setHolder(null); return undefined; }
    let isCurrent = true;
    store.call('scope/list', { holder: holderId }).then((out) => { if (isCurrent) setHolder({ holder: holderId, label: out.holder?.name ?? '', scopeList: out.scopeList ?? [] }); }).catch(() => { if (isCurrent) setHolder(null); });
    return () => { isCurrent = false; };
  }, [holderId]);
  const scanChoose = (ref) => {
    setScan(ref);
    // the table scope it is narrowed by: the one the scan result is looked at through, to start with
    const canvas = ref?.resource.kind === 'database' && String(ref.item).startsWith('canvas.') ? ref.item.slice(7) : '';
    setTableScope(canvas ? readingChosenRead(uiState.get('database.readingChosen'), ref.resource.id, canvas).scope ?? null : null);
  };
  const fileNameError = isApp() ? '' : fileNameProblem(fileName, EXTENSION);
  const busyKey = 'er-draw';
  const busy = Boolean(store.busy[busyKey]);
  const submit = () => store.run(busyKey, async () => {
    setError('');
    try {
      const diagram = await erDraw({ scan, optionSets, scope: tableScope });
      await store.refresh();
      const out = diagram ? await erPageWrite(diagram, { fileName: withExtension(fileName), language: language.code, title: t(TITLE), filterName: t('HTML page') }) : null;
      await store.refresh();
      // the diagram is kept by the plugin whether its page was written or not
      store.noticeSet('success', out ? 'The ER diagram was drawn and its page written.' : 'The ER diagram was drawn and is kept: its page is written from the page of the plugin.');
      onClose();
    } catch (problem) {
      setError(problem.message);
    }
  });
  return (
    <FormDialog title={t(TITLE)} width="md" onClose={onClose} isCloseDisabled={busy}
      lead={t('A table scan result drawn as its scenes in one HTML file that opens without the app: a table or an option set is clicked into. The diagram is kept by the plugin ER diagram visualization; nothing is read from a database.')}
      busyKey={busyKey} actionLabel={t('Export HTML')} actionIcon={<ExportIcon />} onAction={submit}
      isDisabled={!scan || Boolean(fileNameError)} actionWhy={!scan ? t('Choose a table scan result first.') : t('The name of the file is not right yet.')}>
      {error && <Alert severity="error">{error}</Alert>}
      <ItemSelectField type={TYPE_SCAN} label="Table scan result" value={scan} onChange={scanChoose} loadInto={pluginRef} firstOf={first} disabled={busy}
        helperText={t('What a scan of tables read: of a database of the workspace, or loaded from a file. Each version of it is a choice.')} />
      <ItemSelectField type={TYPE_OPTION_SET_SCAN} label="Option sets" value={optionSets} onChange={setOptionSets} loadInto={pluginRef} firstOf={first} disabled={busy}
        emptyLabel={t('None: those the scan result holds')} noteOf={(found, version) => t(choiceScanLabel(version?.scan ?? found.summary?.scan))}
        helperText={t('A set of the list takes the place of the set of the same name of the scan result; global sets no column uses are scenes of their own, in the menu of the path bar.')} />
      <ScopeRefField label={t('Tables drawn')} type="table" value={tableScope} onChange={setTableScope} disabled={busy || !holder} emptyLabel={t('Every table of the scan result')}
        holderList={holder ? [holder] : []} helperText={t('A table scope of the database narrows the diagram to its tables, and the option sets they use.')} />
      {/* in the app the dialog of the system asks where it is written, and under which name */}
      {!isApp() && <ExportFileNameField value={fileName} onChange={setFileName} disabled={busy} extension={EXTENSION} />}
      <Typography variant="body2" color="text.secondary">{t('A page is for people: it is written where you say and never loaded again.')}</Typography>
    </FormDialog>
  );
});

// the page of a diagram written again: one the plugin keeps, or one another resource holds (diagram: its reference)
const ErPage = observer(function ErPage({ diagram, name, onClose }) {
  const id = diagram?.item ?? '';
  const [fileName, setFileName] = useState(() => fileNameOf(name, 'er-diagram'));
  const [error, setError] = useState('');
  const busyKey = `er-page:${id}`;
  const fileNameError = isApp() ? '' : fileNameProblem(fileName, EXTENSION);
  const submit = () => store.run(busyKey, async () => {
    setError('');
    try {
      const out = await erPageWrite(diagram, { fileName: withExtension(fileName), language: language.code, title: t(TITLE), filterName: t('HTML page') });
      if (!out) return;
      await store.refresh();
      store.noticeSet('success', 'The page of the ER diagram was written.');
      onClose();
    } catch (problem) {
      setError(problem.message);
    }
  });
  return (
    <FormDialog title={t(TITLE)} onClose={onClose} isCloseDisabled={Boolean(store.busy[busyKey])} busyKey={busyKey} actionLabel={t('Export HTML')} actionIcon={<ExportIcon />} onAction={submit}
      isDisabled={Boolean(fileNameError)} actionWhy={t('The name of the file is not right yet.')}
      lead={t('The diagram {name} as one HTML file that opens without the app, in the language of the app.', { name: name ?? id })}>
      {error && <Alert severity="error">{error}</Alert>}
      {!isApp() && <ExportFileNameField value={fileName} onChange={setFileName} extension={EXTENSION} />}
      <Typography variant="body2" color="text.secondary">{t('A page is for people: it is written where you say and never loaded again.')}</Typography>
    </FormDialog>
  );
});

export const erDialogs = { 'er-draw': ErDraw, 'er-page': ErPage };
