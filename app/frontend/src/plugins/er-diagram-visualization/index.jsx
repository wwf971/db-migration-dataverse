// The plugin ER diagram visualization in the app (plugins/er-diagram-visualization/README.md of the repository):
// what plugins/plugin-host.jsx takes of it. Its page: what it holds (the diagrams drawn, the scan results loaded),
// what was done, what it wrote; its forms: ErDialogs.jsx; its acts: er-act.js; its Japanese: i18n-ja.js. What a
// page it writes shows is the diagram viewer (app/frontend/viewer).
import { observer } from 'mobx-react-lite';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import FileOpenOutlined from '@mui/icons-material/FileOpenOutlined';
import { ActionButton, ExportIcon } from '@wwf971/react-comp-misc/mui';
import { PluginHome } from '../../kind/KindParts.jsx';
import { itemLoadPick } from '../../kind/kind-act.js';
import { store } from '../../store.js';
import { erDialogs } from './ErDialogs.jsx';
import { ER_KIND, PLUGIN, TYPE_DIAGRAM, TYPE_OPTION_SET_SCAN, TYPE_SCAN, pluginRef } from './er-act.js';

const load = () => store.run('er-load', async () => {
  const item = await itemLoadPick(pluginRef);
  if (item) await store.refresh();
  return item;
});

const ErView = observer(function ErView({ ctx }) {
  return (
    <PluginHome ctx={ctx} resource={pluginRef} kind={ER_KIND.plugin} title="ER diagram visualization"
      lead="The tables a scan read, their lookups and the option sets they use, drawn as scenes a person walks through. A diagram is drawn from a table scan result, one a database of the workspace holds or one loaded from a file, and kept here; its page is one HTML file that opens anywhere. Nothing is read from a database."
      action={<>
        <ActionButton icon={<FileOpenOutlined />} busyKey="er-load" onClick={load}>Load from a file…</ActionButton>
        <ActionButton icon={<AccountTreeOutlined />} variant="contained" busyKey="er-draw" onClick={() => store.dialogOpen('er-draw', {})}>Export the ER diagram as HTML…</ActionButton>
      </>}
      sectionList={[
        { type: TYPE_DIAGRAM, title: 'ER diagrams', tableId: 'kind-item', empty: 'No ER diagram drawn yet.',
          lead: 'Each diagram drawn, with what it was drawn from under What was done. Its page is written again from its menu; saved as a file, a diagram is loaded in another workspace.',
          moreList: [{ id: 'page', label: 'Export as HTML…', icon: <ExportIcon fontSize="small" />, start: (item) => store.dialogOpen('er-page', { id: item.id, name: item.name }) }] },
        { type: TYPE_SCAN, title: 'Table scan results loaded from files', tableId: 'kind-item-loaded', empty: 'No scan result loaded.',
          lead: 'A table scan result saved as a file elsewhere and loaded here, to draw from as from one a database holds. Removed whenever you like: a diagram drawn from it stays.' },
        { type: TYPE_OPTION_SET_SCAN, title: 'Option set scan results loaded from files', tableId: 'kind-item-loaded', empty: 'No scan result loaded.',
          lead: 'The option sets a scan read, saved as a file elsewhere and loaded here: what a diagram takes its option sets from.' },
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
