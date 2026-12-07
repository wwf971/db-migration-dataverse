// What is done in the plugin Query (doc/dmt_impl_plugin_query.md#in-the-app): every one an api of the plugin
// called for the instance shown (ctx: plugins/plugin-act.js), then everything read again. Nothing is drawn here.
import { nameDefault } from '@wwf971/react-comp-misc/mui/FormFields.jsx';
import { store } from '../../store.js';
import { t } from '../../i18n.js';
import { pluginExcelExport } from '../plugin-act.js';
import { fileNameOf } from '../export-file.jsx';

// a query made at once: a name of its own in the language shown, a text to start from, its page shown
export const queryNew = (ctx, queryList, data = {}) => store.run('plugin-query-create', async () => {
  const out = await ctx.call('plugin/query/create', { name: nameDefault('Query', queryList), data });
  await store.refresh();
  ctx.go('query', out.id);
  return out;
});

export const querySave = (ctx, id, patch) => store.run('plugin-query-save', async () => {
  const out = await ctx.call('plugin/query/update', { id, patch });
  await store.refresh();
  return out;
}, 'Saved.');

export const queryDuplicate = (ctx, id) => store.run('plugin-query-duplicate', async () => {
  const out = await ctx.call('plugin/query/duplicate', { id });
  await store.refresh();
  ctx.go('query', out.id);
  return out;
}, (out) => t('Copied as {name}', { name: out.name }));

export const queryRemove = (ctx, id) => store.run('plugin-query-remove', async () => {
  const out = await ctx.call('plugin/query/remove', { id });
  store.dialogClose();
  if (store.path.startsWith(ctx.pathOf('query', id))) ctx.go();
  await store.refresh();
  return out;
}, 'Removed.');

// a run begun: answers its result, running (the page reads it again until it is over)
export const queryRun = (ctx, id, query) => store.run('plugin-query-run', () => ctx.call('plugin/query/run', { id, query }));
export const resultCancel = (ctx, id) => store.run('plugin-query-cancel', () => ctx.call('plugin/query/result/cancel', { id }));

export const resultKeep = (ctx, id, name) => store.run('plugin-query-keep', async () => {
  const out = await ctx.call('plugin/query/result/keep', { id, name });
  store.dialogClose();
  await store.refresh();
  return out;
}, (out) => t('Kept as {name}', { name: out.name }));

export const resultRemove = (ctx, id) => store.run('plugin-query-result-remove', async () => {
  const out = await ctx.call('plugin/query/result/remove', { id });
  store.dialogClose();
  if (store.path.startsWith(ctx.pathOf('result', id))) ctx.go('result');
  await store.refresh();
  return out;
}, 'Removed.');

export const resultExcel = (ctx, result, language) => store.run('plugin-query-excel', async () => {
  const out = await pluginExcelExport(ctx, { api: 'plugin/query/result/excel', downloadApi: 'plugin/query/result/excel/download', param: { id: result.id, language },
    fileName: `${fileNameOf(result.name, t('Query'))}.xlsx` });
  if (out) store.dialogClose();
  return out;
}, (out) => (out ? t('Written to {file}', { file: out.path ?? out.fileName }) : t('Nothing was exported')));
