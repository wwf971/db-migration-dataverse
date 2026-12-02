import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

// commonjs, shared with the tests of the app: loaded by node, not bundled with this file
const requireHere = createRequire(import.meta.url);
const { reactCompMiscLocate, reactDocLocate } = requireHere('../script-build/app-config.js');
const { appTargetListRead, appTargetListPack } = requireHere('../script-build/app-target.js');

// The renderer of the app, also served alone for a browser (doc/dmt_impl_ui.md): relative paths, so
// the built page opens from file:// in Electron.
//
// The diagrams are those of react-doc's package cloud-dev-vis, bundled from its source
// (doc/dmt_impl_ui.md#the-diagrams): `@react-doc` is its checkout, found by the app's configuration
// (DMT_REACT_DOC, then reactDoc.pathCandidateList: doc/dmt_impl_config.md). What those modules import of a doc page's own libraries is answered here: the
// icons come from a small module of the app (the page's module also carries its layout), and
// every library is this app's copy (dedupe), so the app builds without react-doc's node_modules.
const here = fileURLToPath(new URL('.', import.meta.url));
const reactDoc = reactDocLocate();
// the components a doc page gives the diagrams (property editor, color picker, path bar): src/diagram/DiagramHost.jsx
const reactCompMisc = reactCompMiscLocate({ reactDoc });
// how this app takes react-comp-misc's entries and the libraries its Material UI kit draws with
const { kitAliasList, kitDedupeList } = requireHere(path.join(reactCompMisc, 'mui', 'vite.cjs'));
// The build targets (app-target.yaml, doc/dmt_impl_build.md#build-targets): one built renderer serves
// every target, so the pages are handed all of them and find theirs when they open
// (window.dmtTarget: the one the app names, else ?target=, else the first). Each carries its icon as
// drawn, which a page shows before anything else is (index.html, splash.html: icon/README.md).
const targetListDeclared = appTargetListRead();
const targetList = targetListDeclared.map((target) => ({
  id: target.id, name: target.name, toolList: target.toolList,
  iconSvg: fs.readFileSync(path.join(target.iconDir, 'icon.svg'), 'utf8').replace(/<!--[\s\S]*?-->\s*/g, '').replace(/\s+width="256" height="256"/, ''),
}));
const targetScript = `<script>(function () {
      var list = ${JSON.stringify(targetList).replace(/</g, '\\u003c')};
      var id = (window.dmtApp && window.dmtApp.target) || new URLSearchParams(location.search).get('target');
      var target = list.filter(function (one) { return one.id === id; })[0] || list[0];
      window.dmtTargetList = list;
      window.dmtTarget = target;
      document.title = target.name;
      document.querySelectorAll('[data-dmt-target]').forEach(function (el) { if (el.dataset.dmtTarget === 'icon') el.innerHTML = target.iconSvg; else el.textContent = target.name; });
    })();</script>`;

export default defineConfig({
  root: here,
  base: './',
  plugins: [
    react(),
    {
      name: 'dmt-target',
      transformIndexHtml: (html) => html.replaceAll('<!--dmt-target-->', targetScript),
      // beside the built renderer, for the main process of a packaged app (electron/main.js)
      generateBundle() { this.emitFile({ type: 'asset', fileName: 'app-target.json', source: JSON.stringify(appTargetListPack(targetListDeclared), null, 1) }); },
    },
  ],
  resolve: {
    alias: [
      { find: /^.*\/frontend\/UICommon\.js$/, replacement: path.join(here, 'src/diagram/diagram-ui-common.jsx') },
      { find: '@react-doc', replacement: reactDoc },
      { find: '@react-comp-misc', replacement: reactCompMisc },
      // react-comp-misc by its name: the index of its mobx part (what a module of react-doc imports) and
      // the Material UI kit (mui/), the same copy: never one found only through a workspace above the
      // checkouts (@react-comp-misc/mui/README.md#an-app-built-by-vite)
      ...kitAliasList(reactCompMisc),
    ],
    dedupe: [...kitDedupeList(reactCompMisc), 'react', 'react-dom', '@emotion/react', '@emotion/styled', 'mobx', 'mobx-react-lite', '@xyflow/react', 'lucide-react', 'yaml', 'html-to-image', 'unist-util-visit', '@codemirror/state', '@codemirror/view', '@codemirror/language', '@lezer/common', '@lezer/highlight',
      // the markdown and MDX libraries of react-doc's editing modules, which the create panel of a diagram reaches (EditSourceSurface, CardCompEntry)
      '@mdx-js/mdx', 'remark', 'remark-gfm', 'remark-math', 'rehype-katex', 'mdast-util-to-hast', 'hast-util-to-jsx-runtime', 'vfile', 'fumadocs-core'],
  },
  // the repository too: the renderer reads the declaration of the remembered shape from the backend (src/ui-state.js)
  server: { port: 45310, strictPort: true, host: 'localhost', fs: { allow: [path.join(here, '..', '..'), reactDoc, reactCompMisc] } },
  // two pages: the app, and the small window of the start (splash.html, no script of the app)
  build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 3000, rollupOptions: { input: { index: path.join(here, 'index.html'), splash: path.join(here, 'splash.html') } } },
});
