import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// The language shown (i18n.js): what a person chose in the header line, else the default of the
// config (language.default), kept for the next start, else the code's own
let server;
const kept = new Map();
before(async () => {
  globalThis.window = { localStorage: { getItem: (key) => kept.get(key) ?? null, setItem: (key, value) => kept.set(key, String(value)) } };
  globalThis.document = { documentElement: { lang: '' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
});
after(async () => { await server?.close(); delete globalThis.window; delete globalThis.document; });

// a fresh start of the app with what the last run kept
async function start(keptBefore) {
  kept.clear();
  for (const [key, value] of Object.entries(keptBefore)) kept.set(key, value);
  server.moduleGraph.invalidateAll();
  return (await server.ssrLoadModule('/src/i18n.js')).language;
}

test('the default of the config is shown until a person chooses a language, and kept for the next start', async () => {
  let language = await start({});
  assert.equal(language.code, 'en');
  language.defaultSet('ja');
  assert.equal(language.code, 'ja');
  assert.equal(document.documentElement.lang, 'ja');
  assert.equal(kept.get('dmt.language'), undefined);
  language = await start(Object.fromEntries(kept));
  assert.equal(language.code, 'ja');
  language.defaultSet('en');
  assert.equal(language.code, 'en');
});

test('a language chosen in the header line wins over the default of the config', async () => {
  const language = await start({ 'dmt.languageDefault': 'ja' });
  language.set('en');
  language.defaultSet('ja');
  assert.equal(language.code, 'en');
  assert.equal((await start(Object.fromEntries(kept))).code, 'en');
  assert.equal((await start({ 'dmt.language': 'xx', 'dmt.languageDefault': 'zz' })).code, 'en');
});
