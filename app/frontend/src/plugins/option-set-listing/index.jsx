// The plugin Option set listing in the app (plugins/option-set-listing/README.md of the repository): what
// plugins/plugin-host.jsx takes of it. Its page: the scan results loaded from files, what it wrote; its form:
// OptionDialogs.jsx; its acts: option-act.js; its Japanese: i18n-ja.js. It makes no item of its own: what it
// writes is a special export of an option set scan result a database holds, or of one loaded here.
import { observer } from 'mobx-react-lite';
import { ActionButton, ExportIcon } from '@wwf971/react-comp-misc/mui';
import { PluginHome } from '../../kind/KindParts.jsx';
import { store } from '../../store.js';
import { optionDialogs } from './OptionDialogs.jsx';
import { OPTION_KIND, PLUGIN, TYPE_OPTION_SET_SCAN, pluginRef } from './option-act.js';

const OptionView = observer(function OptionView({ ctx }) {
  return (
    <PluginHome ctx={ctx} resource={pluginRef} kind={OPTION_KIND.plugin} title="Option set listing"
      lead="The option sets a scan read of a database, listed for a person to read, filter and hand on: an Excel workbook, a row a set. It is written of an option set scan result a database of the workspace holds, or of one loaded here from a file or copied here. Nothing is read from a database."
      action={<ActionButton icon={<ExportIcon />} variant="contained" busyKey="option-workbook" onClick={() => store.dialogOpen('option-workbook', {})}>Export as Excel…</ActionButton>}
      sectionList={[
        { type: TYPE_OPTION_SET_SCAN, title: 'Option set scan results', empty: 'No option set scan result in the workspace yet.',
          lead: 'What a workbook is written of: those the databases of the workspace hold, used where they are, and those loaded here from a file or copied here, which stay when the original is removed. A workbook is written of one from its menu.',
          moreList: [{ id: 'workbook', label: 'Export as Excel…', icon: <ExportIcon fontSize="small" />, start: (row) => store.dialogOpen('option-workbook', { scan: row.ref }) }] },
      ]}
      exportLead="The Excel workbooks written: when, of which scan result, under which name. A workbook is for people and is never kept here: it is where you put it." />
  );
});

export const optionSetListingPlugin = {
  id: PLUGIN,
  label: 'Option set listing',
  what: 'The option sets a scan read of a database, listed for a person to read, filter and hand on: written as an Excel workbook.',
  kindBy: {
    [OPTION_KIND.plugin]: { icon: 'list-checks', tone: 'amber', one: 'Option set listing', what: 'The option sets a scan read, listed for people.' },
  },
  View: OptionView,
  dialogs: optionDialogs,
  // what it adds to the menus of the page of another resource: beside the option sets of a database
  actions: [{ id: 'option-workbook', resource: 'database', place: 'option-sets', label: 'Export as Excel', dialog: 'option-workbook', icon: <ExportIcon /> }],
};
