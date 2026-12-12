// What Migration check input sends and receives (doc/chk_impl_input_ui.md#packs-and-excel): a pack, prepared and
// read in the panels every tool has (file/PackDialog.jsx, given INPUT_PACK: this tool's tree, what goes with a
// thing, its words), and a resource written as an Excel workbook.
import { useState } from 'react';
import Typography from '@mui/material/Typography';
import GridOnOutlined from '@mui/icons-material/GridOnOutlined';
import { FormDialog } from '@wwf971/react-comp-misc/mui';
import { ExcelLanguageField } from '../plugins/export-file.jsx';
import { PackExport as PackExportPanel, PackImport as PackImportPanel, PackImportNote } from '../file/PackDialog.jsx';
import { t } from '../i18n.js';
import { uiState } from '../ui-state.js';
import { INPUT_PACK, inputExcelExport } from './check-input-act.js';
import { inputNameOf } from './check-input-data.js';

// the panels of packs are every tool's (file/PackDialog.jsx), given what this tool asks of them (INPUT_PACK)
const PackExport = (props) => <PackExportPanel pack={INPUT_PACK} {...props} />;
const PackImport = (props) => <PackImportPanel pack={INPUT_PACK} {...props} />;

// ---------- a resource as an Excel workbook

function ExcelExport({ resource, onClose }) {
  const [language, setLanguage] = useState(() => uiState.get('check-input.excelLanguage'));
  return (
    <FormDialog title={t('Export as Excel')} actionLabel={t('Export')} actionIcon={<GridOnOutlined />} busyKey="check-input-excel" onClose={onClose}
      onAction={() => { uiState.set('check-input.excelLanguage', language); return inputExcelExport(resource, language); }}
      lead={t(resource.kind === 'versioned-plan' ? 'A workbook of the plan as its latest version holds it (its basics, its actions, a sheet an action, its option set mappings and its scopes), with a sheet of its versions after its basics, laid out as the design document of the migration check lays them out.'
        : resource.kind === 'plan' ? 'A workbook of the plan: its basics, its actions, a sheet an action, its option set mappings and its scopes, laid out as the design document of the migration check lays them out.'
          : 'A workbook of it, laid out as the design document of the migration check lays it out.')}>
      <Typography variant="body2">{inputNameOf(resource, t)}</Typography>
      <ExcelLanguageField value={language} onChange={setLanguage} helperText={t('The words of its sheets and headings. The names of tables and columns stay as they are.')} />
    </FormDialog>
  );
}

export const checkInputPackDialogs = { 'check-input-pack-export': PackExport, 'check-input-pack-import': PackImport, 'check-input-pack-note': PackImportNote, 'check-input-excel': ExcelExport };
