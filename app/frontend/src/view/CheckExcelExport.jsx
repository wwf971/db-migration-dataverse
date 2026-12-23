// What a migration check found, taken away as an Excel workbook (doc/chk_impl_ui.md#the-rows-as-an-excel-workbook):
// of an execution (id) or of a report read from a file (reportKey). A questionnaire of three steps: which
// check items, each a sheet, in what order (TreePick, as CheckPlanCompose); which outcomes of the rows of
// each (those that are a problem to begin with); the language of the workbook and whether it begins with a
// summary. The backend writes it (check/exec/excel/export, check/report/excel/export): where the system's
// dialog says in the app, downloaded in a browser. actionId: opened from one check item, which starts chosen alone.
import { useEffect, useMemo, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import FormControlLabel from '@mui/material/FormControlLabel';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import CompareArrowsOutlined from '@mui/icons-material/CompareArrowsOutlined';
import NumbersOutlined from '@mui/icons-material/NumbersOutlined';
import { ExportIcon, FilterChip, KeyValue } from '@wwf971/react-comp-misc/mui';
import { StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import { TreePick } from '@wwf971/react-comp-misc/mui/TreePick.jsx';
import { isApp } from '../api.js';
import { fileNameOf, ExcelLanguageField, exportFileDownload } from '../plugins/export-file.jsx';
import { language, t } from '../i18n.js';
import { store } from '../store.js';
import { OUTCOME_COLOR, OUTCOME_LIST, OUTCOME_PROBLEM_LIST, OUTCOME_SHORT } from './check-data.js';

const DEFAULT_OUTCOMES = [...OUTCOME_PROBLEM_LIST];

function defaultOutcomesFor(action) {
  const count = action?.count ?? {};
  const problemWithRows = OUTCOME_PROBLEM_LIST.filter((k) => Number(count[k] || 0) > 0);
  return problemWithRows.length ? problemWithRows : [...DEFAULT_OUTCOMES];
}

export const CheckExcelExportDialog = observer(function CheckExcelExportDialog({ id, reportKey, name: initialName, actionId, onClose }) {
  const isReport = Boolean(reportKey);
  const [source, setSource] = useState(null);
  const [chosenList, setChosenList] = useState([]);
  const [outcomesByAction, setOutcomesByAction] = useState({});
  const [excelLang, setExcelLang] = useState(language.code === 'ja' ? 'ja' : 'en');
  const [includeSummary, setIncludeSummary] = useState(true);
  // a cell with nothing wrong: what it holds (what the run kept of it), or ＝
  const [isSameValue, setSameValue] = useState(true);

  useEffect(() => {
    let isLive = true;
    const call = isReport ? store.call('check/report/get', { key: reportKey }) : store.call('check/exec/get', { id });
    call.then((data) => {
      if (!isLive) return;
      const rawList = (data.actionList ?? []).map((one) => ({
        id: one.id ?? one.action?.id,
        name: one.name ?? one.action?.name ?? one.id ?? one.action?.id,
        kind: one.kind ?? 'row-compare',
        sourceTable: one.source?.table ?? '',
        targetTable: one.target?.table ?? '',
        count: one.count ?? {},
      })).filter((one) => one.id && one.kind === 'row-compare');
      setSource({ name: data.name ?? data.exec?.name ?? initialName ?? (id || reportKey), actionList: rawList });
      const initialChosen = actionId
        ? rawList.filter((a) => a.id === actionId).map((a) => ({ id: a.id }))
        : rawList.map((a) => ({ id: a.id }));
      setChosenList(initialChosen);
      const map = {};
      for (const a of rawList) map[a.id] = defaultOutcomesFor(a);
      setOutcomesByAction(map);
    }).catch((error) => isLive && setSource({ error: error.message, actionList: [] }));
    return () => { isLive = false; };
  }, [id, reportKey, actionId]); // eslint-disable-line react-hooks/exhaustive-deps

  const actionById = useMemo(() => new Map((source?.actionList ?? []).map((a) => [a.id, a])), [source]);
  const treeItemList = useMemo(() => (source?.actionList ?? []).map((a) => ({
    id: a.id,
    parentId: null,
    name: a.name,
    kind: a.kind,
    tableText: `${a.sourceTable} → ${a.targetTable}`,
    countText: OUTCOME_PROBLEM_LIST.filter((k) => Number(a.count?.[k] || 0) > 0).map((k) => `${t(OUTCOME_SHORT[k])} ${a.count[k]}`).join(' · ') || t('clean'),
  })), [source]);

  const setActionOutcomes = (aid, list) => setOutcomesByAction((prev) => ({ ...prev, [aid]: list }));
  const toggleActionOutcome = (aid, key) => {
    const cur = outcomesByAction[aid] ?? DEFAULT_OUTCOMES;
    const next = cur.includes(key) ? cur.filter((k) => k !== key) : [...cur, key];
    setActionOutcomes(aid, next);
  };
  const applyAll = (list) => {
    const next = { ...outcomesByAction };
    for (const item of chosenList) next[item.id] = [...list];
    setOutcomesByAction(next);
  };

  const chosenValid = chosenList.length > 0 && chosenList.every((c) => (outcomesByAction[c.id] ?? []).length > 0);
  const totalEstimatedRows = chosenList.reduce((sum, item) => {
    const cnt = actionById.get(item.id)?.count ?? {};
    const outs = outcomesByAction[item.id] ?? [];
    return sum + outs.reduce((s, k) => s + Number(cnt[k] || 0), 0);
  }, 0);

  const subjectName = source?.name ?? initialName ?? '';
  const write = () => store.run('check-excel-export', async () => {
    const payload = {
      ...(isReport ? { key: reportKey } : { id }),
      actionList: chosenList.map((c) => ({ id: c.id, outcomeList: outcomesByAction[c.id] ?? DEFAULT_OUTCOMES })),
      language: excelLang,
      includeSummary,
      sameCell: isSameValue ? 'value' : 'equal',
    };
    const api = isReport ? 'check/report/excel/export' : 'check/exec/excel/export';
    const defaultStem = fileNameOf(t('{name} result', { name: subjectName }), 'check-result');
    if (isApp()) {
      const picked = (await window.dmtApp.fileSavePick({
        title: t('Export to Excel'),
        defaultPath: `${defaultStem}.xlsx`,
        filterList: [{ name: t('Excel workbook'), extensions: ['xlsx'] }],
      })).data?.path;
      if (!picked) return null;
      const out = await store.call(api, { ...payload, path: picked });
      store.dialogClose();
      return out;
    }
    const out = await store.call(api, { ...payload, fileName: `${defaultStem}.xlsx` });
    await exportFileDownload('check/excel/download', out.exportId);
    store.dialogClose();
    return out;
  }, (out) => (out ? t('Written to {file} ({rows} rows)', { file: out.path ?? out.fileName, rows: out.rowCount ?? 0 }) : t('Nothing was written')));

  const stepList = [
    {
      id: 'actions',
      label: t('Check items'),
      title: t('Which check items to export, and in what order?'),
      isReady: chosenList.length > 0,
      why: chosenList.length ? '' : t('Tick at least one check item.'),
      lead: t('Each check item becomes one sheet in the workbook, laid out side by side. Drag items on the right to set the sheet order.'),
      body: (
        <Stack spacing={1.25}>
          {source?.error && <Alert severity="error">{source.error}</Alert>}
          <TreePick
            key={source ? 'ready' : 'loading'}
            itemList={treeItemList}
            chosenList={chosenList}
            onChange={setChosenList}
            height={380}
            titleSource={t('Check items')}
            titleChosen={t('Sheets in workbook')}
            emptySource={source ? t('No data comparison check item to export.') : t('Reading…')}
            emptyChosen={t('No check item selected: tick some on the left.')}
            searchPlaceholder={t('Find a check item or table')}
            iconOf={(item) => (item.kind === 'row-count' ? <NumbersOutlined sx={{ fontSize: 15 }} /> : <CompareArrowsOutlined sx={{ fontSize: 15 }} />)}
            // the rows of each problem at the left (a name must not be pushed out by its words); its tables once chosen
            textOf={(item) => item.countText}
            chosenTextOf={(item) => item.tableText}
          />
          <Typography variant="body2" color="text.secondary">
            {t('Selected: {count} sheets', { count: chosenList.length })}
          </Typography>
        </Stack>
      ),
    },
    {
      id: 'outcomes',
      label: t('Outcomes'),
      title: t('Which row outcomes to export for each check item?'),
      isReady: chosenValid,
      why: chosenValid ? '' : t('Choose at least one outcome for every selected check item.'),
      lead: t('Choose which results to include on each sheet. By default, all non-matching results (Different, Missing, Ambiguous, Not judged) are selected.'),
      body: (
        <Stack spacing={1.25}>
          <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', alignItems: 'center' }}>
            <Typography variant="caption" color="text.secondary">{t('Apply to all:')}</Typography>
            <Button size="small" variant="outlined" onClick={() => applyAll(OUTCOME_PROBLEM_LIST)}>{t('All except Same')}</Button>
            <Button size="small" variant="outlined" onClick={() => applyAll(['different'])}>{t('Different only')}</Button>
            <Button size="small" variant="outlined" onClick={() => applyAll(OUTCOME_LIST)}>{t('All outcomes')}</Button>
          </Stack>
          <Stack spacing={1} sx={{ maxHeight: 360, overflowY: 'auto', pr: 0.5 }}>
            {chosenList.map((item, idx) => {
              const act = actionById.get(item.id);
              const selected = outcomesByAction[item.id] ?? DEFAULT_OUTCOMES;
              return (
                <Box key={item.id} sx={{ p: 1.25, border: 1, borderColor: selected.length ? 'divider' : 'error.main', borderRadius: 1.5, bgcolor: 'background.paper' }}>
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline', mb: 0.75, flexWrap: 'wrap' }}>
                    <Typography variant="subtitle2">{idx + 1}. {act?.name ?? item.id}</Typography>
                    <Typography variant="caption" color="text.secondary">{act?.sourceTable} → {act?.targetTable}</Typography>
                  </Stack>
                  <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
                    {OUTCOME_LIST.map((key) => (
                      <FilterChip key={key} label={OUTCOME_SHORT[key]} count={Number(act?.count?.[key] || 0)} color={OUTCOME_COLOR[key]} isChosen={selected.includes(key)}
                        onClick={() => toggleActionOutcome(item.id, key)} />
                    ))}
                  </Box>
                </Box>
              );
            })}
          </Stack>
        </Stack>
      ),
    },
    {
      id: 'format',
      label: t('Format & Review'),
      title: t('Export to Excel'),
      isReady: chosenValid,
      lead: t('Each sheet lays out the source and target columns side by side and highlights differing or problematic cells with background colors.'),
      body: (
        <Stack spacing={2}>
          <Stack direction="row" spacing={2} sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
            <Box sx={{ minWidth: 180 }}>
              <ExcelLanguageField value={excelLang} onChange={setExcelLang} />
            </Box>
            <FormControlLabel control={<Checkbox checked={includeSummary} onChange={(e) => setIncludeSummary(e.target.checked)} />} label={t('Include Summary sheet')} />
            <FormControlLabel control={<Checkbox checked={isSameValue} onChange={(e) => setSameValue(e.target.checked)} />} label={t('Write the values of cells with nothing wrong (unticked: ＝)')} />
          </Stack>
          <KeyValue item={[
            [isReport ? 'Report' : 'Execution', subjectName],
            ['Layout', t('Side by side (one sheet per check item)')],
            ['Sheets', `${includeSummary ? 1 + chosenList.length : chosenList.length} (${includeSummary ? `${t('Summary')}, ` : ''}${chosenList.slice(0, 5).map((c) => actionById.get(c.id)?.name ?? c.id).join(', ')}${chosenList.length > 5 ? '…' : ''})`],
            ['Estimated rows', String(totalEstimatedRows)],
            ['Cells with nothing wrong', isSameValue ? t('Their values, where the execution kept them (one run before this version kept none: ＝)') : t('＝, whatever they hold')],
            ['Where', isApp() ? t('Chosen next, in the dialog of the system') : t('Downloaded by the browser')],
          ]} />
        </Stack>
      ),
    },
  ];

  return (
    <StepDialog
      title={t('Export to Excel: {name}', { name: subjectName })}
      stepList={stepList}
      finishLabel={isApp() ? t('Choose where…') : t('Download')}
      finishIcon={<ExportIcon />}
      busyKey="check-excel-export"
      onFinish={write}
      onClose={onClose}
    />
  );
});

export const checkExcelExportDialogs = { 'check-excel-export': CheckExcelExportDialog };
