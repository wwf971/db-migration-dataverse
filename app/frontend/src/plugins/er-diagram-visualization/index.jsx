// The plugin ER diagram visualization in the app (plugins/er-diagram-visualization/README.md of the repository):
// what plugins/plugin-host.jsx takes of it. Its page: what it holds (the diagrams drawn, the scan results loaded),
// what was done, what it wrote; its forms: ErDialogs.jsx; its acts: er-act.js; its Japanese: i18n-ja.js. What a
// page it writes shows is the diagram viewer (app/frontend/viewer).
import { observer } from 'mobx-react-lite';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import { ActionButton, ExportIcon } from '@wwf971/react-comp-misc/mui';
import { PluginHome } from '../../kind/KindParts.jsx';
import { store } from '../../store.js';
import { erDialogs } from './ErDialogs.jsx';
import { ER_KIND, PLUGIN, TYPE_DIAGRAM, TYPE_OPTION_SET_SCAN, TYPE_SCAN, pluginRef } from './er-act.js';

const drawIcon = <AccountTreeOutlined fontSize="small" />;

const ErView = observer(function ErView({ ctx }) {
  return (
    <PluginHome ctx={ctx} resource={pluginRef} kind={ER_KIND.plugin} title="ER diagram visualization"
      lead="The tables a scan read, their lookups and the option sets they use, drawn as scenes a person walks through. A diagram is drawn from a table scan result, one a database of the workspace holds, one loaded from a file or one copied here, and kept here; its page is one HTML file that opens anywhere. Nothing is read from a database."
      action={<ActionButton icon={<AccountTreeOutlined />} variant="contained" busyKey="er-draw" onClick={() => store.dialogOpen('er-draw', {})}>Export the ER diagram as HTML…</ActionButton>}
      sectionList={[
        { type: TYPE_DIAGRAM, title: 'ER diagrams', empty: 'No ER diagram drawn yet.',
          lead: 'Each diagram drawn here, with what it was drawn from under What was done, and those other resources hold. A page is written of any from its menu; saved as a file, a diagram is loaded in another workspace.',
          moreList: [{ id: 'page', label: 'Export as HTML…', icon: <ExportIcon fontSize="small" />, start: (row) => store.dialogOpen('er-page', { diagram: row.ref, name: row.name }) }] },
        { type: TYPE_SCAN, title: 'Table scan results', empty: 'No table scan result in the workspace yet.',
          lead: 'What a diagram is drawn from: those the databases of the workspace hold, used where they are, and those loaded here from a file or copied here, which stay when the original is removed. A diagram is drawn from one from its menu.',
          moreList: [{ id: 'draw', label: 'Draw the ER diagram…', icon: drawIcon, start: (row) => store.dialogOpen('er-draw', { scan: row.ref }) }] },
        { type: TYPE_OPTION_SET_SCAN, title: 'Option set scan results', empty: 'No option set scan result in the workspace yet.',
          lead: 'The option sets a scan read: what a diagram takes its option sets from. Those the databases hold are used where they are; one loaded from a file or copied here stays when the original is removed.',
          moreList: [{ id: 'draw', label: 'Draw the ER diagram…', icon: drawIcon, start: (row) => store.dialogOpen('er-draw', { optionSets: row.ref }) }] },
      ]}
      doneLead="Each run of Draw the ER diagram, with the scan results and the scope it took and the diagram it gave. What it took is named, never copied: one removed since is said gone."
      exportLead="The HTML pages written of diagrams: when, of which diagram, under which name. A page is for people and is never kept here: it is where you put it." />
  );
});

export const erDiagramVisualizationPlugin = {
  id: PLUGIN,
  label: 'ER diagram visualization',
  what: 'The tables a scan read, their lookups and the option sets they use, drawn as scenes a person walks through. Drawn from a table scan result, kept here, written as one HTML page.',
  kindBy: {
    [ER_KIND.plugin]: { icon: 'workflow', tone: 'teal', one: 'ER diagram visualization', what: 'The tables a scan read, their lookups and their option sets, drawn as scenes.' },
  },
  View: ErView,
  dialogs: erDialogs,
  // what it adds to the menus of the page of another resource: beside the scans of a database
  actions: [{ id: 'er-draw', resource: 'database', place: 'canvas', label: 'Export the ER diagram as HTML', dialog: 'er-draw', icon: <AccountTreeOutlined /> }],
};
