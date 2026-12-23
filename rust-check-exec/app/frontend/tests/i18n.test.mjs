// Every word the page draws has its Japanese (doc/chk_impl_exec_tool.md#the-window): the texts of the
// source are gathered where they are written (t('…'), what a button says, the title of a column, the
// label of a field, the words of words.js) and held against i18n-ja.js and the parts kept in files of
// their own beside it (i18n-ja-plan.js: the plan read). A text added without its Japanese fails here.
// The views of the Migration check the plan read draws (plan-read/) are held to their own dictionaries
// by the tests of that app.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const src = path.join(here, '..', 'src');

const fileList = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => (entry.isDirectory() ? fileList(path.join(dir, entry.name)) : /\.(jsx|js)$/.test(entry.name) ? [path.join(dir, entry.name)] : []));

const unquote = (text) => text.replace(/\\'/g, "'").replace(/\\"/g, '"').replace(/\\n/g, '\n').replace(/\\\\/g, '\\');

// the texts a file draws
export function textListOf(code) {
  const out = new Set();
  const take = (regex, group = 1) => { for (const found of code.matchAll(regex)) out.add(unquote(found[group])); };
  // t('…') and t("…")
  take(/\bt\(\s*'((?:[^'\\]|\\.)*)'/g);
  take(/\bt\(\s*"((?:[^"\\]|\\.)*)"/g);
  // a text chosen between others: t(a ? '…' : '…'): what stands after the first question mark
  const chosenTake = (said) => { for (const one of said.slice(said.indexOf('?') + 1).matchAll(/'((?:[^'\\]|\\.)*)'/g)) out.add(unquote(one[1])); };
  for (const found of code.matchAll(/\bt\(([^()]*\?[^()]*)[,)]/g)) chosenTake(found[1]);
  // what a component of the kit says through t itself: the words of a button (its children) …
  take(/[>}]\s*([A-Z][^<>{}]*?)\s*<\/ActionButton>/g);
  for (const found of code.matchAll(/\{([^{}]*\?[^{}]*)\}\s*<\/ActionButton>/g)) chosenTake(found[1]);
  // … a title, a label, a lead, the words of an empty table, and the words kept in a map (words.js)
  take(/\b(?:title|label|lead|empty|actionLabel|allLabel|said)[:=]\s*["']((?:[A-Z(])(?:[^"'\\]|\\.)*)["']/g);
  take(/[{,]\s*(?:'[^']+'|[\w-]+):\s*'([A-Z][^']*)'/g);
  take(/\[\s*'([A-Z][^']*)',\s/g);
  // a color of the theme, an id and a format are no words
  return [...out].filter((text) => /[A-Za-z]/.test(text) && !/^(JSON|English|EN|GET|POST)$/.test(text) && !/^[a-z]+\.[a-z]+$/.test(text));
}

test('every word of the page has its Japanese', async () => {
  const { JA, patternSay } = await import('../src/i18n-ja.js');
  const { JA_PLAN } = await import('../src/i18n-ja-plan.js');
  const kit = await import(path.join(process.env.CHK_REACT_COMP_MISC ?? path.join(here, '..', '..', '..', '..', '..', '..', '..', '2025', 'react-comp-misc'), 'mui', 'i18n-ja.js'));
  const known = { ...kit.JA_COMPONENTS, ...JA, ...JA_PLAN };
  const missing = [];
  for (const file of fileList(src)) {
    if (/i18n-ja[\w-]*\.js$/.test(file)) continue;
    for (const text of textListOf(fs.readFileSync(file, 'utf8'))) {
      // said by an entry of its own, or by its form (what the core says: the label of an operator)
      if (known[text] === undefined && patternSay(text, known) === undefined) missing.push(`${path.relative(src, file)}: ${JSON.stringify(text)}`);
    }
  }
  if (process.env.CHK_I18N_MISSING) fs.writeFileSync(process.env.CHK_I18N_MISSING, JSON.stringify([...new Set(missing.map((line) => JSON.parse(line.slice(line.indexOf(': ') + 2))))].sort(), null, 1));
  assert.deepEqual(missing, [], `texts without Japanese:\n${missing.join('\n')}`);
});

// The language is changed while the window is open, and a word follows it only where it is drawn by a
// component that observes (t reads the language shown): a plain function component under one that
// observes keeps its words in the language they were first drawn in. So every component of the page
// that draws a word is an observer.
test('every component drawing a word follows the language', () => {
  const plain = [];
  for (const file of fileList(src)) {
    if (!file.endsWith('.jsx')) continue;
    const code = fs.readFileSync(file, 'utf8');
    for (const found of code.matchAll(/^(?:export )?function ([A-Z]\w*)\(|^(?:export )?const ([A-Z]\w*) = \(/gm)) {
      const name = found[1] ?? found[2];
      const start = found.index;
      const end = code.indexOf('\n}', start) === -1 ? code.length : Math.min(...['\n}', '\n);'].map((mark) => code.indexOf(mark, start)).filter((at) => at !== -1));
      if (/\bt\(|\bsaid\(/.test(code.slice(start, end))) plain.push(`${path.relative(src, file)}: ${name}`);
    }
  }
  assert.deepEqual(plain, [], `components drawing words that are no observer:\n${plain.join('\n')}`);
});
