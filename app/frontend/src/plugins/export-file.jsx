// What the file exports of the plugins share (doc/dmt_impl_export_file.md): a file the backend wrote into
// the export folder of the workspace, downloaded by the page; the name a person gives it, checked by the
// rules the backend checks it by (dmt/util/export_file.py), so a name is refused before anything runs;
// the fields of an export panel. An Excel export uses the Excel fields; another format, the same name
// field with its extension.
//
//   fileNameProblem(name, extension)    '' or why the name is refused (a text to translate)
//   fileNameOf(text, fallback)          a text made a file name: what a name cannot hold taken out
//   exportFileDownload(api, exportId)   the file of a download api ({ fileName, mimeType, base64 }) saved
//   ExportFileNameField, ExcelLanguageField
import InputAdornment from '@mui/material/InputAdornment';
import TextField from '@mui/material/TextField';
import { SelectField } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { store } from '../store.js';

export const FILE_NAME_MAX = 150;
const FILE_NAME_RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;
// eslint-disable-next-line no-control-regex
const FILE_NAME_FORBIDDEN = /[<>:"/\\|?*\u0000-\u001f]/;
export const EXCEL_LANGUAGE_LIST = [{ value: 'en', label: 'English' }, { value: 'ja', label: '\u65e5\u672c\u8a9e' }];

// extension: what the name ends with, added when it does not
export function fileNameProblem(name, extension = '.xlsx') {
  const text = name.trim();
  if (!text) return 'Enter a file name.';
  const full = text.toLowerCase().endsWith(extension) ? text : `${text}${extension}`;
  const stem = full.slice(0, -extension.length);
  if (FILE_NAME_FORBIDDEN.test(full)) return 'A file name cannot contain < > : " / \\ | ? * or control characters.';
  if (!stem || stem.replace(/[ .]+$/, '') !== stem) return 'A file name cannot end with a dot or space.';
  if (FILE_NAME_RESERVED.test(stem.split('.')[0].trim())) return 'This name is reserved by Windows.';
  if (full.length > FILE_NAME_MAX) return extension === '.xlsx' ? 'A file name can have at most 150 characters, including .xlsx.' : 'A file name can have at most 150 characters, including its extension.';
  return '';
}

// the name a file gets at first, from the name of what it is of
export function fileNameOf(text, fallback) {
  const out = String(text || '').replace(new RegExp(FILE_NAME_FORBIDDEN.source, 'g'), '-').replace(/[ .]+$/, '').slice(0, FILE_NAME_MAX - 10);
  return out && !FILE_NAME_RESERVED.test(out.split('.')[0].trim()) ? out : fallback;
}

// param: what the download api takes beside the id (the instance of a plugin)
export async function exportFileDownload(api, exportId, param = {}) {
  const file = await store.call(api, { ...param, exportId });
  const bytes = Uint8Array.from(atob(file.base64), (char) => char.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: file.mimeType }));
  const link = document.createElement('a');
  link.href = url;
  link.download = file.fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

// the name of the file, its extension said after it while the name does not end with it
export function ExportFileNameField({ value, onChange, disabled, extension = '.xlsx' }) {
  const problem = fileNameProblem(value, extension);
  return (
    <TextField label={t('File name')} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}
      error={Boolean(problem)} helperText={problem ? t(problem) : t('The name of the downloaded file.')}
      slotProps={{ input: { endAdornment: value.trim().toLowerCase().endsWith(extension) ? undefined : <InputAdornment position="end">{extension}</InputAdornment> } }} />
  );
}

// the language of the words of a workbook: its sheets, its headings
export function ExcelLanguageField({ value, onChange, disabled, helperText }) {
  return <SelectField label={t('Excel language')} value={value} onChange={onChange} disabled={disabled} optionList={EXCEL_LANGUAGE_LIST} helperText={helperText} />;
}
