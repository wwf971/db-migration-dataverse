import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

// The page of the window (doc/chk_impl_exec_tool.md#the-window): relative paths, so the built page is
// served by the window itself. Drawn with react-comp-misc's Material UI kit
// (@wwf971/react-comp-misc/mui: its theme, its parts), given this app's words and store by src/kit-host.js,
// with this app's own copy of each library the kit draws with; and with the pieces db-migration-tool's pages
// share among themselves alone (@dmt-shared: app/frontend/src/shared/ of the app, built with this page's
// libraries too, as the kit is).
//
// **The plan read** (src/plan-read/) is drawn with the views of the Migration check themselves, never a copy
// of them: the plan as a document and as its scenes on the card diagram framework. What it is built from
// beside the page's own src/:
//   @dmt-app     the renderer of db-migration-tool (app/frontend/src): the modules of SHARED_LIST alone
//   @react-doc   the checkout of react-doc: the card diagram framework of cloud-dev-vis, from its source
//   @react-comp-misc   the components a doc page gives the diagrams (property editor, color picker, path
//                bar), which the host of the diagrams gives them here
// Those modules of the app import two modules of their own app (HOST_MODULE): here they are answered by
// this page's modules of the same names, which keep the exports asked of them (the diagram host's contract,
// @react-doc-apps/AGENTS.md). Any other module of that app is not shared: importing it is an error of the
// build, never a second copy of its store in this page.
const requireHere = createRequire(import.meta.url);
const { reactCompMiscLocate, reactDocLocate } = requireHere('../script-build/locate.js');

const here = fileURLToPath(new URL('.', import.meta.url));
const appDir = path.join(here, '..');
const repository = path.join(appDir, '..', '..');
const reactCompMisc = reactCompMiscLocate();
const reactDoc = reactDocLocate();
const dmtSrc = path.join(repository, 'app', 'frontend', 'src');
const dmtShared = path.join(dmtSrc, 'shared');
const { kitAliasList, kitDedupeList } = requireHere(path.join(reactCompMisc, 'mui', 'vite.cjs'));

const HOST_MODULE = {
  'i18n.js': 'src/i18n.js',
  'view/window-chrome.js': 'src/window-chrome.js',
};
// what the plan read takes of the app as it is: the host of the diagrams, the scenes of a check plan and
// what they are built of, the plan as a document, the operators and what the pages share, the kinds (their
// icons), and the words of all of them (the dictionaries: i18n-ja*.js, i18n-en-check.js)
const SHARED_LIST = ['diagram/', 'graph/', 'etl/', 'shared/', 'resource.js', 'view/CheckPlanDocument.jsx', 'view/check-data.js', 'view/check-pipeline.js'];
const isDictionary = (rel) => /^(?:[\w-]+\/)*i18n-(?:ja|en)[\w-]*\.js$/.test(rel);

function dmtComponentHost() {
  return {
    name: 'chk-dmt-component-host',
    enforce: 'pre',
    resolveId(source, importer) {
      if (!importer) return null;
      const from = importer.split('?')[0];
      const said = source.split('?')[0];
      // a module of the app named from inside it (a relative path), or from this page (@dmt-app, @dmt-shared: the alias, applied or not)
      const target = said.startsWith('.') ? (from.startsWith(dmtSrc + path.sep) ? path.resolve(path.dirname(from), said) : null)
        : said.startsWith('@dmt-app/') ? path.join(dmtSrc, said.slice('@dmt-app/'.length)) : path.isAbsolute(said) ? said : null;
      if (!target || !target.startsWith(dmtSrc + path.sep)) return null;
      const rel = path.relative(dmtSrc, target).split(path.sep).join('/');
      if (HOST_MODULE[rel]) return path.join(here, HOST_MODULE[rel]);
      if (isDictionary(rel) || SHARED_LIST.some((one) => (one.endsWith('/') ? rel.startsWith(one) : rel === one))) return null;
      this.error(`${from.startsWith(dmtSrc + path.sep) ? path.relative(dmtSrc, from) : path.relative(here, from)} imports ${source} (${rel}), a module of db-migration-tool's app that is not shared with the Migration check execution tool: answer it in HOST_MODULE with a module of this page, name it in SHARED_LIST when it imports nothing of the app's store, or keep the component free of it (@react-doc-apps/AGENTS.md)`);
      return null;
    },
  };
}

export default defineConfig({
  root: here,
  base: './',
  plugins: [react(), dmtComponentHost()],
  resolve: {
    alias: [
      // the icons a module of react-doc asks its page for: the small module of the diagram host (the page's own also carries its layout)
      { find: /^.*\/frontend\/UICommon\.js$/, replacement: path.join(dmtSrc, 'diagram/diagram-ui-common.jsx') },
      { find: '@react-doc', replacement: reactDoc },
      { find: '@react-comp-misc', replacement: reactCompMisc },
      ...kitAliasList(reactCompMisc),
      { find: '@dmt-shared', replacement: dmtShared },
      { find: '@dmt-app', replacement: dmtSrc },
    ],
    // one copy of each library, this page's: the modules of react-doc and of db-migration-tool resolve their
    // imports from where they lie, which would find their own node_modules
    dedupe: [...kitDedupeList(reactCompMisc), 'react', 'react-dom', '@emotion/react', '@emotion/styled', '@mui/material', '@mui/icons-material', '@mui/system', 'mobx', 'mobx-react-lite',
      '@xyflow/react', 'lucide-react', 'yaml', 'html-to-image', 'unist-util-visit', 'codemirror', '@codemirror/state', '@codemirror/view', '@codemirror/language', '@lezer/common', '@lezer/highlight',
      '@mdx-js/mdx', 'remark', 'remark-gfm', 'remark-math', 'rehype-katex', 'mdast-util-to-hast', 'hast-util-to-jsx-runtime', 'vfile', 'fumadocs-core'],
  },
  // the window opens this address while the page is developed (src-tauri/tauri.conf.json: devUrl); the
  // operators are declared once, in the backend (backend/dmt/etl/etl_op.yaml, read by etl/etl-op.js of the app)
  server: { port: 45411, strictPort: true, host: 'localhost', fs: { allow: [appDir, reactCompMisc, reactDoc, dmtSrc, path.join(repository, 'backend', 'dmt', 'etl')] } },
  clearScreen: false,
  build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 5000, target: ['es2021', 'chrome105', 'safari15'] },
});
