// The words of the page, in the language it is shown in (doc/chk_impl_exec_tool.md#the-window): written
// in English where they are drawn, t(text, values), and said in Japanese by i18n-ja.js, keyed by the
// English text (as the other tools of db-migration-tool do). The language follows the system (one it has
// no words for, or none said: Japanese), and is changed in the header for as long as the window is open:
// the tool remembers nothing.
import { observable } from 'mobx';
import { JA_COMPONENTS } from '@wwf971/react-comp-misc/mui/i18n-ja.js';
import { JA, patternSay } from './i18n-ja.js';
import { JA_PLAN } from './i18n-ja-plan.js';

// the language of the system when the page has it; any other, and none said: Japanese
export const systemLanguageOf = (said) => (String(said ?? '').toLowerCase().startsWith('en') ? 'en' : 'ja');
const systemLanguage = () => systemLanguageOf(typeof navigator !== 'undefined' ? navigator.language : '');
// the language a test asks for (?language=ja), before the system's
const asked = new URLSearchParams(typeof window !== 'undefined' ? window.location.search : '').get('language');

export const language = observable({ id: asked === 'ja' || asked === 'en' ? asked : systemLanguage() });
// in their own words; short: drawn on the button of the head (as every app of db-migration-tool has it)
export const LANGUAGE_LIST = [{ id: 'en', label: 'English', short: 'EN' }, { id: 'ja', label: '日本語', short: '日本語' }];

const DICTIONARY = { ja: { ...JA_COMPONENTS, ...JA, ...JA_PLAN } };
// The words of the views of another tool of db-migration-tool drawn here as they are (the plan read:
// plan-read/app-host.js joins the dictionaries of the Migration check when those views are loaded), looked up
// after the page's own: a text both have is said as the page says it. English has one too: the few texts a
// person reads in other words than the code's (a check action is shown as a check item)
const JOINED = { ja: {}, en: {} };
export const dictionaryJoin = (id, dictionary) => { Object.assign(JOINED[id], dictionary); };

const fill = (text, values) => (values ? String(text).replace(/\{(\w+)\}/g, (whole, name) => (values[name] === undefined ? whole : String(values[name]))) : text);

// a text in the language shown; what is no text (a number, an element) is answered as it is
export function t(text, values) {
  if (typeof text !== 'string') return text;
  const found = DICTIONARY[language.id]?.[text] ?? JOINED[language.id]?.[text];
  return fill(found ?? text, values);
}

// what the core says of something in English (how a column is compared, why something is left out), in the language shown
export function said(text) {
  if (typeof text !== 'string' || language.id !== 'ja') return text;
  return DICTIONARY.ja[text] ?? patternSay(text, DICTIONARY.ja) ?? text;
}

// the English texts of a list that have no Japanese (frontend/tests/i18n.test.mjs holds the words of the page against the dictionary)
export const missingList = (textList) => textList.filter((text) => DICTIONARY.ja[text] === undefined);
