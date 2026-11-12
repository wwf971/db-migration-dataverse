import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// The renderer of the app, also served alone for a browser (doc/dmt_impl_ui.md): relative paths, so
// the built page opens from file:// in Electron.
//
// The diagrams are those of react-doc's package cloud-dev-vis, bundled from its source
// (doc/dmt_impl_ui.md#the-diagrams): `@react-doc` is its checkout (beside this repository, or
// DMT_REACT_DOC). What those modules import of a doc page's own libraries is answered here: the
// icons come from a small module of the app (the page's module also carries its layout), and
// every library is this app's copy (dedupe), so the app builds without react-doc's node_modules.
const here = fileURLToPath(new URL('.', import.meta.url));
const reactDoc = path.resolve(process.env.DMT_REACT_DOC || path.join(here, '../../../../react-doc'));
if (!fs.existsSync(path.join(reactDoc, 'package/cloud-dev-vis'))) throw new Error(`react-doc is not at ${reactDoc}: set DMT_REACT_DOC to its checkout (the diagrams of the app are built from it)`);
// the icon of the app, shown by the page before anything else is (index.html): icon/README.md
const ICON_DIR = path.join(here, '../icon/20261111');
const iconSvg = fs.readFileSync(path.join(ICON_DIR, 'icon.svg'), 'utf8').replace(/<!--[\s\S]*?-->\s*/g, '').replace(/\s+width="256" height="256"/, '');

export default defineConfig({
  root: here,
  base: './',
  plugins: [
    react(),
    { name: 'dmt-icon', transformIndexHtml: (html) => html.replaceAll('<!--dmt-icon-->', iconSvg) },
  ],
  resolve: {
    alias: [
      { find: /^.*\/frontend\/UICommon\.js$/, replacement: path.join(here, 'src/diagram/diagram-ui-common.jsx') },
      { find: '@react-doc', replacement: reactDoc },
      { find: '@dmt-icon', replacement: ICON_DIR },
    ],
    dedupe: ['react', 'react-dom', '@emotion/react', '@emotion/styled', 'mobx', 'mobx-react-lite', '@xyflow/react', 'lucide-react', 'yaml', 'html-to-image', 'unist-util-visit'],
  },
  server: { port: 45310, strictPort: true, host: 'localhost', fs: { allow: [path.join(here, '..'), reactDoc] } },
  // two pages: the app, and the small window of the start (splash.html, no script of the app)
  build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 2500, rollupOptions: { input: { index: path.join(here, 'index.html'), splash: path.join(here, 'splash.html') } } },
});
