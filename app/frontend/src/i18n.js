// The languages of the app (doc/dmt_impl_ui.md#languages): English, which the code is written in,
// and Japanese. A text is translated where it is drawn, by its English wording:
//
//   t('Read the schema')                          a text
//   t('{count} tables of {name}', { count, name }) a text with what it names; the places keep their
//                                                  braces in every language, in any order
//
// A language is a dictionary from the English wording (i18n-ja.js); a text it does not hold is
// drawn in English, so a new text never breaks a language, and tMissingList() says which are
// missing. What the backend words itself (the texts of the resource graph, the labels of what a
// form asks) goes through the same dictionary, with patterns for the texts that carry a number.
import { makeAutoObservable } from 'mobx';
import { JA, JA_PATTERN_LIST } from './i18n-ja.js';

export const LANGUAGE_LIST = [{ code: 'en', label: 'English', short: 'EN' }, { code: 'ja', label: '日本語', short: '日本語' }];
const DICTIONARY = { ja: JA };
const PATTERN_LIST = { ja: JA_PATTERN_LIST };

function codeInitial() {
  try {
    const kept = window.localStorage.getItem('dmt.language');
    if (LANGUAGE_LIST.some((one) => one.code === kept)) return kept;
  } catch {
    // not remembered: the language of the system
  }
  return String(navigator.language || '').toLowerCase().startsWith('ja') ? 'ja' : 'en';
}

class Language {
  code = codeInitial();

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true });
    document.documentElement.lang = this.code;
  }

  set(code) {
    if (!LANGUAGE_LIST.some((one) => one.code === code)) return;
    this.code = code;
    document.documentElement.lang = code;
    try {
      window.localStorage.setItem('dmt.language', code);
    } catch {
      // for this run only
    }
  }
}

export const language = new Language();

const missing = new Set();
export const tMissingList = () => [...missing].sort();

const fill = (text, param) => (param ? text.replace(/\{(\w+)\}/g, (whole, key) => (param[key] === undefined || param[key] === null ? whole : String(param[key]))) : text);

// A word that means two things in English (source: where a migration reads, or the text a
// translation is made from) is told apart by a context: the dictionary holds it as '{context}::{text}'.
// English shows the text; a language without that entry, its wording of the text alone
export function tc(text, context, param) {
  const found = DICTIONARY[language.code]?.[`${context}::${text}`];
  return found !== undefined ? fill(found, param) : t(text, param);
}

// anything but a text is given back as it is, so what a component is handed (a node, a number)
// can go through t without a test
export function t(text, param) {
  if (typeof text !== 'string' || text === '') return text;
  const code = language.code;
  const dictionary = DICTIONARY[code];
  if (!dictionary) return fill(text, param);
  const found = dictionary[text];
  if (found !== undefined) return fill(found, param);
  for (const [pattern, template] of PATTERN_LIST[code] ?? []) {
    const match = text.match(pattern);
    if (match) return template.replace(/\$(\d)/g, (whole, index) => t(match[Number(index)]));
  }
  if (/[A-Za-z]{2}/.test(text)) missing.add(text);
  return fill(text, param);
}
