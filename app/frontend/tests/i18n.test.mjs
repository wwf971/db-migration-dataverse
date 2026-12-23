import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// The language shown (i18n.js): what a person chose in the header line, else the default of the
// config (language.default: a language, or the system's), kept for the next start, else the language
// of the system; Japanese when the system's is not one the app has
let server;
const kept = new Map();
before(async () => {
  globalThis.window = { localStorage: { getItem: (key) => kept.get(key) ?? null, setItem: (key, value) => kept.set(key, String(value)) } };
  globalThis.document = { documentElement: { lang: '' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
});
after(async () => { await server?.close(); delete globalThis.window; delete globalThis.document; });

// a fresh start of the app with what the last run kept
async function start(keptBefore, system = '') {
  // the language of the system, as a window says it
  Object.defineProperty(globalThis, 'navigator', { value: { language: system }, configurable: true });
  kept.clear();
  for (const [key, value] of Object.entries(keptBefore)) kept.set(key, value);
  server.moduleGraph.invalidateAll();
  return (await server.ssrLoadModule('/src/i18n.js')).language;
}

test('the default of the config is shown until a person chooses a language, and kept for the next start', async () => {
  let language = await start({}, 'en-US');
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
  assert.equal((await start({ 'dmt.language': 'xx', 'dmt.languageDefault': 'zz' }, 'en-GB')).code, 'en');
});

test('with nothing chosen the language is the one of the system, and Japanese when the app has not got it', async () => {
  assert.equal((await start({}, 'en-US')).code, 'en');
  assert.equal((await start({}, 'ja')).code, 'ja');
  // a language the app has not got, and a system saying none: Japanese, never English
  assert.equal((await start({}, 'zh-CN')).code, 'ja');
  assert.equal((await start({}, '')).code, 'ja');
  // the default of the config saying system is the same, and is kept as said
  const language = await start({ 'dmt.languageDefault': 'en' }, 'fr-FR');
  assert.equal(language.code, 'en');
  language.defaultSet('system');
  assert.equal(language.code, 'ja');
  assert.equal(kept.get('dmt.languageDefault'), 'system');
  assert.equal((await start(Object.fromEntries(kept), 'en-AU')).code, 'en');
});
