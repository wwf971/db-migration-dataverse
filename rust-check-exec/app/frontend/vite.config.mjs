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
const requireHere = createRequire(import.meta.url);
const { reactCompMiscLocate } = requireHere('../script-build/locate.js');

const here = fileURLToPath(new URL('.', import.meta.url));
const appDir = path.join(here, '..');
const reactCompMisc = reactCompMiscLocate();
const dmtShared = path.join(appDir, '..', '..', 'app', 'frontend', 'src', 'shared');
const { kitAliasList, kitDedupeList } = requireHere(path.join(reactCompMisc, 'mui', 'vite.cjs'));

export default defineConfig({
  root: here,
  base: './',
  plugins: [react()],
  resolve: {
    alias: [...kitAliasList(reactCompMisc), { find: '@dmt-shared', replacement: dmtShared }],
    dedupe: [...kitDedupeList(reactCompMisc), 'react', 'react-dom', '@emotion/react', '@emotion/styled', '@mui/material', '@mui/icons-material', '@mui/system', 'mobx', 'mobx-react-lite'],
  },
  // the window opens this address while the page is developed (src-tauri/tauri.conf.json: devUrl)
  server: { port: 45411, strictPort: true, host: 'localhost', fs: { allow: [appDir, reactCompMisc, dmtShared] } },
  clearScreen: false,
  build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 2000, target: ['es2021', 'chrome105', 'safari15'] },
});
