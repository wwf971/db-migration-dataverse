// What is done in the plugin Table comparison (doc/dmt_impl_plugin_table_compare.md#in-the-app): every one an
// api of the plugin called for the instance shown (ctx: plugins/plugin-act.js), then everything read again.
// Nothing is drawn here.
import { nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { store } from '../../store.js';
import { t } from '../../i18n.js';
import { pluginExcelExport } from '../plugin-act.js';
import { fileNameOf } from '../export-file.jsx';

// a comparison made at once: a name of its own in the language shown, no form, its page shown. data: what it
// starts from ({ action }: a check action written elsewhere, taken in as it is)
export const comparisonNew = (ctx, comparisonList, data = {}, name = '') => store.run('plugin-compare-create', async () => {
  const out = await ctx.call('plugin/table-compare/create', { name: name || nameDefault('Table comparison', comparisonList), data });
  await store.refresh();
  store.dialogClose();
  ctx.go('comparison', out.id);
  return out;
});

// keys of a comparison written: what a form saves, once
export const comparisonSave = (ctx, id, patch, { isDialogKept = false } = {}) => store.run('plugin-compare-save', async () => {
  const out = await ctx.call('plugin/table-compare/update', { id, patch });
  await store.refresh();
  if (!isDialogKept) store.dialogClose();
  return out;
}, 'Saved.');

export const comparisonDuplicate = (ctx, id) => store.run('plugin-compare-duplicate', async () => {
  const out = await ctx.call('plugin/table-compare/duplicate', { id });
  await store.refresh();
  ctx.go('comparison', out.id);
  return out;
}, (out) => t('Copied as {name}', { name: out.name }));

export const comparisonRemove = (ctx, id) => store.run('plugin-compare-remove', async () => {
  const out = await ctx.call('plugin/table-compare/remove', { id });
  store.dialogClose();
  if (store.path.startsWith(ctx.pathOf('comparison', id))) ctx.go();
  await store.refresh();
  return out;
}, 'Removed.');

// a run begun: answers its result, running (the page reads it again until it is over)
export const comparisonRun = (ctx, id) => store.run('plugin-compare-run', () => ctx.call('plugin/table-compare/run', { id }));
export const resultCancel = (ctx, id) => store.run('plugin-compare-cancel', () => ctx.call('plugin/table-compare/result/cancel', { id }));

export const resultKeep = (ctx, id, name) => store.run('plugin-compare-keep', async () => {
  const out = await ctx.call('plugin/table-compare/result/keep', { id, name });
  store.dialogClose();
  await store.refresh();
  return out;
}, (out) => t('Kept as {name}', { name: out.name }));

export const resultRemove = (ctx, id) => store.run('plugin-compare-result-remove', async () => {
  const out = await ctx.call('plugin/table-compare/result/remove', { id });
  store.dialogClose();
  if (store.path.startsWith(ctx.pathOf('result', id))) ctx.go('result');
  await store.refresh();
  return out;
}, 'Removed.');

export const resultExcel = (ctx, result, language) => store.run('plugin-compare-excel', async () => {
  const out = await pluginExcelExport(ctx, { api: 'plugin/table-compare/result/excel', downloadApi: 'plugin/table-compare/result/excel/download', param: { id: result.id, language },
    fileName: `${fileNameOf(result.name, t('Table comparison'))}.xlsx` });
  if (out) store.dialogClose();
  return out;
}, (out) => (out ? t('Written to {file}', { file: out.path ?? out.fileName }) : t('Nothing was exported')));
