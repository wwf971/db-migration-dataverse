// The languages of the app (doc/dmt_impl_ui.md#languages): English, which the code is written in,
// and Japanese. A text is translated where it is drawn, by its English wording:
//
//   t('Read the schema')                          a text
//   t('{count} tables of {name}', { count, name }) a text with what it names; the places keep their
//                                                  braces in every language, in any order
//
// A language is a dictionary from the English wording (i18n-ja.js); a text it does not hold is
// drawn in English, so a new text never breaks a language, and tMissingList() says which are
// missing. English has a small dictionary too (i18n-en-check.js): the few texts a person reads in
// other words than the code's (a check action is shown as a check item). What the backend words
// itself (the texts of the resource graph, the labels of what a form asks) goes through the same
// dictionary, with patterns for the texts that carry a number.
import { makeAutoObservable } from 'mobx';
import { EN_CHECK, EN_CHECK_PATTERN_LIST } from './i18n-en-check.js';
import { JA, JA_PATTERN_LIST } from './i18n-ja.js';

export const LANGUAGE_LIST = [{ code: 'en', label: 'English', short: 'EN' }, { code: 'ja', label: '日本語', short: '日本語' }];
const DICTIONARY = { en: EN_CHECK, ja: JA };
const PATTERN_LIST = { en: EN_CHECK_PATTERN_LIST, ja: JA_PATTERN_LIST };

// the code's own language: its texts are the keys of every dictionary
const CODE_LANGUAGE = 'en';
// what the config key language.default may say besides a language: the language of the system
export const LANGUAGE_SYSTEM = 'system';
// the language shown when the system's is not one of the app's, or cannot be told: Japanese
const LANGUAGE_FALLBACK = 'ja';
const isLanguage = (code) => LANGUAGE_LIST.some((one) => one.code === code);

// The language of the system as the window says it (navigator.language: en-US, ja, zh-CN…), when the app
// has it; any other, and none said: Japanese
export function systemLanguageOf(said) {
  const head = String(said ?? '').toLowerCase().split(/[-_]/)[0];
  return isLanguage(head) ? head : LANGUAGE_FALLBACK;
}
const systemLanguage = () => systemLanguageOf(typeof navigator !== 'undefined' ? navigator.language : '');
// what the config says as its default, as a language: system is the system's
const languageOfDefault = (said) => (said === LANGUAGE_SYSTEM ? systemLanguage() : isLanguage(said) ? said : null);

function stored(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

// what a person chose in the header line, else the default the config said last (language.default,
// kept for the next start, which draws before the backend answers), else the language of the system
function codeInitial() {
  const chosen = stored('dmt.language');
  if (isLanguage(chosen)) return chosen;
  return languageOfDefault(stored('dmt.languageDefault')) ?? systemLanguage();
}

class Language {
  code = codeInitial();

  constructor() {
    makeAutoObservable(this, {}, { autoBind: true });
    document.documentElement.lang = this.code;
  }

  set(code) {
    if (!isLanguage(code)) return;
    this.code = code;
    document.documentElement.lang = code;
    try {
      window.localStorage.setItem('dmt.language', code);
    } catch {
      // for this run only
    }
  }

  // the default of the config of the workspace (language.default: a language, or system): shown while
  // nobody has chosen one
  defaultSet(said) {
    const code = languageOfDefault(said);
    if (!code) return;
    try {
      window.localStorage.setItem('dmt.languageDefault', said);
    } catch {
      // for this run only
    }
    if (isLanguage(stored('dmt.language')) || this.code === code) return;
    this.code = code;
    document.documentElement.lang = code;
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
  // English is what the code is written in: its dictionary only words a few texts otherwise (i18n-en-check.js)
  if (code !== CODE_LANGUAGE && /[A-Za-z]{2}/.test(text)) missing.add(text);
  return fill(text, param);
}

// t of a language other than the one shown: what a file made in a language a person chose says (an
// export in Japanese from an app shown in English)
export function tOf(code) {
  return (text, param) => {
    if (typeof text !== 'string' || text === '') return text;
    const found = DICTIONARY[code]?.[text];
    if (found !== undefined) return fill(found, param);
    for (const [pattern, template] of PATTERN_LIST[code] ?? []) {
      const match = text.match(pattern);
      if (match) return template.replace(/\$(\d)/g, (whole, index) => tOf(code)(match[Number(index)]));
    }
    return fill(text, param);
  };
}
