// What went wrong, in detail (doc/dmt_impl_ui.md#errors): opened by Details on the notice of an error.
// An error is kept by the store with where it came from (store.errorNote): what was being done, the
// api asked and with what (secrets masked), what the backend answered, the page shown, when; of an
// error of the app itself, the place in the app it was thrown at. The earlier errors are listed below
// it, each opened in its place. Copy puts all of it on the clipboard, to send it on as it is.
//
// It is a dialog of its own beside the dialog of the store, so it opens over the one an error came
// from (the settings) without closing it.
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import ButtonBase from '@mui/material/ButtonBase';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import { DetailDialog, KeyValue, timeShort } from '@wwf971/react-comp-misc/mui';
import { textCopy } from '@wwf971/react-comp-misc/mui/LogList.jsx';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { TOOL } from '../tool.js';

const jsonText = (value) => JSON.stringify(value, null, 1);
const doingText = (one) => (one.action ? t('the action {action}', { action: one.action }) : t('no action: an error no action of the app caught'));
const sourceText = (one) => t(one.kind === 'backend' ? 'the backend refused what was asked' : 'the app itself');

// all of it as text, as Copy gives it
export function errorText(one) {
  const line = [
    `${t('What went wrong')}: ${one.message}`,
    `${t('When')}: ${timeShort(one.time)}`,
    `${t('Page')}: ${t(TOOL[one.tool]?.label ?? one.tool ?? '')} ${one.path ?? ''}`,
    `${t('Doing')}: ${doingText(one)}${one.phase ? ` (${t(one.phase)})` : ''}`,
    `${t('Came from')}: ${sourceText(one)}`,
  ];
  if (one.api) line.push(`${t('Request')}: ${one.api}`, `${t('Answer code')}: ${one.code}`);
  if (one.param !== undefined) line.push(`${t('Asked with')}:`, jsonText(one.param));
  if (one.data !== undefined && one.data !== null) line.push(`${t('What the backend sent with it')}:`, jsonText(one.data));
  if (one.stack) line.push(`${t('Where in the app')}:`, one.stack);
  return line.join('\n');
}

function CodeBlock({ label, text }) {
  return (
    <Box>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>{t(label)}</Typography>
      <Box component="pre" sx={{ m: 0, p: 1.25, borderRadius: 1.5, bgcolor: 'action.hover', fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace', fontSize: 12,
        lineHeight: 1.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word', maxHeight: 220, overflow: 'auto' }}>{text}</Box>
    </Box>
  );
}

export const ErrorDetail = observer(function ErrorDetail() {
  if (!store.errorShown) return null;
  const one = store.errorList.find((item) => item.id === store.errorShown) ?? store.errorList[0];
  if (!one) return null;
  const earlier = store.errorList.filter((item) => item.id !== one.id);
  return (
    <DetailDialog title={t('What went wrong')} width="md" onClose={() => store.errorShow(null)}
      headerActions={<Button startIcon={<ContentCopyOutlined />} onClick={(event) => textCopy(errorText(one), event.currentTarget)}>{t('Copy')}</Button>}>
      <Stack spacing={2}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
          <ErrorOutline color="error" sx={{ mt: 0.25 }} />
          <Typography sx={{ fontWeight: 500, wordBreak: 'break-word' }}>{one.message}</Typography>
        </Stack>
        <KeyValue item={[
          ['When', timeShort(one.time)],
          ['Page', `${t(TOOL[one.tool]?.label ?? one.tool ?? '')} · ${one.path ?? ''}`],
          ['Doing', `${doingText(one)}${one.phase ? ` (${t(one.phase)})` : ''}`],
          ['Came from', sourceText(one)],
          one.api && ['Request', one.api],
          one.api && ['Answer code', String(one.code)],
        ]} />
        {one.param !== undefined && <CodeBlock label="Asked with" text={jsonText(one.param)} />}
        {one.data !== undefined && one.data !== null && <CodeBlock label="What the backend sent with it" text={jsonText(one.data)} />}
        {one.stack && <CodeBlock label="Where in the app" text={one.stack} />}
        {earlier.length > 0 && (
          <Box>
            <Typography variant="subtitle2" sx={{ mb: 0.5 }}>{t('Earlier errors')}</Typography>
            <Stack spacing={0.25} sx={{ mx: -0.75 }}>
              {earlier.map((item) => (
                <ButtonBase key={item.id} onClick={() => store.errorShow(item.id)}
                  sx={{ justifyContent: 'flex-start', gap: 1.5, px: 0.75, py: 0.5, borderRadius: 1, textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
                  <Typography variant="body2" color="text.secondary" sx={{ flex: 'none', fontVariantNumeric: 'tabular-nums' }}>{timeShort(item.time)}</Typography>
                  <Typography variant="body2" noWrap sx={{ minWidth: 0 }}>{item.message}</Typography>
                </ButtonBase>
              ))}
            </Stack>
          </Box>
        )}
      </Stack>
    </DetailDialog>
  );
});
