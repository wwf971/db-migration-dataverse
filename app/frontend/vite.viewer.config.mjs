import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

// The diagram viewer (doc/dmt_impl_plugin_er_diagram_html.md#the-viewer): one script and one
// stylesheet, which the backend writes into an exported HTML file with the data of a diagram, so the
// file opens offline from file://. The same sources as the renderer (vite.config.mjs): react-doc's
// cloud-dev-vis by the alias @react-doc, its common ui answered by the app, every library the app's
// copy. Built after the renderer, whose build empties dist/: npm run build:viewer.
const requireHere = createRequire(import.meta.url);
const { reactCompMiscLocate, reactDocLocate } = requireHere('../script-build/app-config.js');

const here = fileURLToPath(new URL('.', import.meta.url));
const reactDoc = reactDocLocate();
// the components a doc page gives the diagrams (property editor, color picker, path bar): src/diagram/DiagramHost.jsx
const reactCompMisc = reactCompMiscLocate({ reactDoc });
// how this app takes react-comp-misc's entries and the libraries its Material UI kit draws with
const { kitAliasList, kitDedupeList } = requireHere(path.join(reactCompMisc, 'mui', 'vite.cjs'));

export default defineConfig({
  root: here,
  plugins: [react()],
  // a library build leaves these to whoever loads it; this one is loaded by nobody but its page
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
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
    dedupe: [...kitDedupeList(reactCompMisc), 'react', 'react-dom', '@emotion/react', '@emotion/styled', 'mobx', 'mobx-react-lite', '@xyflow/react', 'lucide-react', 'yaml', 'html-to-image', 'unist-util-visit',
      // the markdown and MDX libraries of react-doc's editing modules, as in vite.config.mjs
      '@mdx-js/mdx', 'remark', 'remark-gfm', 'remark-math', 'rehype-katex', 'mdast-util-to-hast', 'hast-util-to-jsx-runtime', 'vfile', 'fumadocs-core'],
  },
  build: {
    outDir: 'dist/viewer',
    emptyOutDir: true,
    chunkSizeWarningLimit: 4000,
    // the font goes into the stylesheet: the file has nothing beside it
    assetsInlineLimit: () => true,
    cssCodeSplit: false,
    lib: { entry: path.join(here, 'viewer/main.jsx'), formats: ['iife'], name: 'DmtDiagramViewer', fileName: () => 'diagram-viewer.js', cssFileName: 'diagram-viewer' },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
