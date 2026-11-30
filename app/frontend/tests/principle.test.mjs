// The principles of leading a person, checked over the sources (doc/dmt_core_principle.md#leading-a-person):
// a button that can be greyed out says why, in both languages. A button is an ActionButton (its reason:
// disabledWhy) or a Button of Material UI (which says none: it is made an ActionButton when it can be
// greyed out), unless it stands in a tooltip of its own.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'src');
let server, ja;
before(async () => {
  globalThis.document = { documentElement: { lang: 'en' } };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  ja = await server.ssrLoadModule('/src/i18n-ja.js');
});
after(async () => { await server?.close(); delete globalThis.document; });

const sourceList = () => fs.readdirSync(SRC, { recursive: true }).filter((one) => one.endsWith('.jsx')).map((one) => ({ file: one, text: fs.readFileSync(path.join(SRC, one), 'utf8') }));

// the opening tag of every <ActionButton …> and <Button …>, its props as written (braces followed, so a >
// inside one is no end)
function actionButtonTagList(text) {
  const out = [];
  const tagStart = /<(ActionButton|Button)[\s>]/g;
  let found;
  while ((found = tagStart.exec(text))) {
    let at = found.index;
    let depth = 0;
    let end = at;
    for (let k = at + 1; k < text.length; k += 1) {
      if (text[k] === '{') depth += 1;
      else if (text[k] === '}') depth -= 1;
      else if (text[k] === '>' && depth === 0) { end = k; break; }
    }
    out.push({ tag: text.slice(at, end + 1), before: text.slice(Math.max(0, at - 6), at) });
    tagStart.lastIndex = end;
  }
  return out;
}

test('a button that can be greyed out says why (disabledWhy), unless it stands in a tooltip of its own', () => {
  const silentList = [];
  for (const { file, text } of sourceList()) {
    for (const { tag, before: prefix } of actionButtonTagList(text)) {
      const isDisableable = /\sdisabled=\{(?!false\})/.test(tag);
      // <Tooltip title={why}><span><ActionButton disabled …/></span></Tooltip>: said by the tooltip around it
      const isInTooltip = prefix.endsWith('<span>');
      if (isDisableable && !isInTooltip && !/\sdisabledWhy=/.test(tag)) silentList.push(`${file}: ${tag.slice(0, 120)}`);
    }
  }
  assert.deepEqual(silentList, []);
});

test('every reason a greyed-out button gives has its Japanese', () => {
  const missingList = new Set();
  for (const { file, text } of sourceList()) {
    for (const { tag } of actionButtonTagList(text)) {
      const found = /\sdisabledWhy=\{/.exec(tag);
      if (!found) continue;
      // the expression of the reason alone, its braces followed
      let depth = 0;
      let end = found.index;
      for (let k = tag.indexOf('{', found.index); k < tag.length; k += 1) {
        if (tag[k] === '{') depth += 1;
        else if (tag[k] === '}') { depth -= 1; if (depth === 0) { end = k; break; } }
      }
      for (const [, word] of tag.slice(found.index, end).matchAll(/'((?:[^'\\]|\\.)+)'/g)) if (!(word in ja.JA)) missingList.add(`${file}: ${word}`);
    }
  }
  assert.deepEqual([...missingList], []);
});

test('every reason a form gives on its greyed-out action has its Japanese', () => {
  const missingList = new Set();
  for (const { file, text } of sourceList()) {
    let at = 0;
    while ((at = text.indexOf('actionWhy={', at)) >= 0) {
      let depth = 0;
      let end = at;
      for (let k = text.indexOf('{', at); k < text.length; k += 1) {
        if (text[k] === '{') depth += 1;
        else if (text[k] === '}') { depth -= 1; if (depth === 0) { end = k; break; } }
      }
      for (const [, word] of text.slice(at, end).matchAll(/'((?:[^'\\]|\\.)+)'/g)) if (!(word in ja.JA)) missingList.add(`${file}: ${word}`);
      at = end;
    }
  }
  assert.deepEqual([...missingList], []);
});

// The principles of the app, checked over the sources (doc/dmt_core_principle.md#the-app): a scrollbar
// stays where the eye expects it. A box scrolled sideways (overflowX auto or scroll, a TableContainer of
// Material UI, which is one) has its scrollbar at its own bottom, out of sight when the box is taller
// than the view scrolling it up and down: it is scrolled sideways only through SidewaysScroll, whose bar
// sticks to the bottom of that view (DataTable holds its TableContainer with a SidewaysBar). A box
// scrolling both ways itself is bounded in the same sx (a height, a maxHeight, a flex it fills), so its
// bar is at the bottom of what is seen of it.
const sxBlockAt = (text, at) => {
  // the object literal of the sx around a place: from its { to its matching }
  let open = text.lastIndexOf('sx={{', at);
  if (open < 0) return '';
  open += 4;
  let depth = 0;
  for (let index = open; index < text.length; index += 1) {
    if (text[index] === '{') depth += 1;
    else if (text[index] === '}') { depth -= 1; if (depth === 0) return text.slice(open, index + 1); }
  }
  return '';
};

test('a box scrolled sideways keeps its scrollbar in sight: only through SidewaysScroll, and a box scrolling both ways is bounded', () => {
  const sidewaysList = [];
  const unboundedList = [];
  for (const { file, text } of sourceList()) {
    const isOwn = file.endsWith(`components${path.sep}SidewaysScroll.jsx`);
    for (const found of text.matchAll(/overflowX:\s*(?:'|")(auto|scroll)(?:'|")|overflow-x:\s*(auto|scroll)/g)) {
      if (!isOwn) sidewaysList.push(`${file}: ${found[0]}`);
    }
    if (/<TableContainer\b/.test(text) && !(file.endsWith(`components${path.sep}index.jsx`) && /<SidewaysBar\b/.test(text))) sidewaysList.push(`${file}: TableContainer without a SidewaysBar`);
    for (const found of text.matchAll(/\boverflow:\s*(?:'|")(auto|scroll)(?:'|")/g)) {
      if (!/\b(height|maxHeight|flex)\s*:/.test(sxBlockAt(text, found.index))) unboundedList.push(`${file}: ${found[0]}`);
    }
  }
  assert.deepEqual(sidewaysList, []);
  assert.deepEqual(unboundedList, []);
});

// What a reader finds again stays where it was (doc/dmt_core_principle.md#the-app): words that turn bold when
// chosen, current or shown keep their width. A weight following a state is written only in SteadyText, which
// lays the words over a hidden copy of them in bold; a fontWeight chosen by a condition anywhere else widens
// its words, and moves what stands after them, when the state changes.
test('a weight that follows a state is SteadyText\'s alone: words turning bold keep their width', () => {
  const foundList = [];
  for (const { file, text } of sourceList()) {
    if (file.endsWith(`components${path.sep}SteadyText.jsx`)) continue;
    for (const found of text.matchAll(/fontWeight:\s*[^,}\n]*\?[^,}\n]*:/g)) foundList.push(`${file}: ${found[0]}`);
  }
  assert.deepEqual(foundList, []);
});

// The head stays (doc/dmt_core_principle.md#the-app): the head of a page or a pane (what it is, what is done to
// it) stays in sight while what is under it scrolls. A page is Page, whose head is a StickyHead; a page of its
// own that heads itself (an h1) puts its head in a StickyHead too. A document's own title (DocumentSheet: a
// sheet read, its title part of what is read) is no head of a page.
test('the head of every page stays while it scrolls: an h1 stands in a StickyHead', () => {
  const HEAD_FREE = new Set([`components${path.sep}DocumentSheet.jsx`]);
  const foundList = [];
  for (const { file, text } of sourceList()) {
    if (HEAD_FREE.has(file) || !/component="h1"/.test(text)) continue;
    if (!/<StickyHead\b/.test(text)) foundList.push(file);
  }
  assert.deepEqual(foundList, []);
});

