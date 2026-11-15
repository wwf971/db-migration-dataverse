// The diagram viewer (doc/dmt_impl_plugin_er_diagram_html.md#the-viewer): what an exported HTML file
// runs, with no app, no backend and no network around it. The file holds this bundle and the data
// of one diagram, <script type="application/json" id="dmt-diagram-data">, whose kind says how it is
// drawn: a kind is a function of the data answering a provider of scenes (VIEW_BY_KIND).
//
//   database-er   the ER diagram of a canvas made by a scan: the scenes the app draws of it
//                 (cloud-dev-vis migrationDbProviderBuild), a table or an option set clicked into
import '@xyflow/react/dist/style.css';
import '@fontsource-variable/geist';
import { createRoot } from 'react-dom/client';
import { configure } from 'mobx';
import { databaseErProviderBuild } from './database-er.js';
import { ViewerPage } from './ViewerPage.jsx';
import './viewer.css';

// the stores of the diagrams change their state outside actions, as a doc page lets them
configure({ enforceActions: 'never' });

// the styles of the diagrams read dark from a class of the document; here the system says it
const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
const darkApply = () => document.documentElement.classList.toggle('dark', darkQuery.matches);
darkApply();
darkQuery.addEventListener('change', darkApply);

const VIEW_BY_KIND = { 'database-er': databaseErProviderBuild };

function dataRead() {
  const element = document.getElementById('dmt-diagram-data');
  if (!element) throw new Error('This page holds no diagram (no element dmt-diagram-data).');
  return JSON.parse(element.textContent);
}

function start() {
  const root = createRoot(document.getElementById('dmt-viewer-root'));
  try {
    const data = dataRead();
    const build = VIEW_BY_KIND[data.kind];
    if (!build) throw new Error(`This viewer does not draw a diagram of the kind "${data.kind}".`);
    root.render(<ViewerPage data={data} provider={build(data)} />);
  } catch (error) {
    root.render(<ViewerPage error={error.message} />);
  }
}

start();
