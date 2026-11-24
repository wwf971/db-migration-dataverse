// Names found by the words typed (components/NameTag.jsx, NameTickList.jsx): what a search of names
// computes, without drawing anything, so a test reads it without a browser.

// the words typed, as they are searched: lower case, set apart by spaces
export const wordListOf = (text) => String(text || '').toLowerCase().split(/\s+/).filter(Boolean);

// every word typed found in the name or in what stands under it
export function nameMatch(item, wordList) {
  if (wordList.length === 0) return true;
  const hay = `${item.name || ''} ${item.sub || ''}`.toLowerCase();
  return wordList.every((word) => hay.includes(word));
}

// the items a search and a filter leave: filter { test(item) } or none
export function nameTickShownList(itemList, text, filter) {
  const wordList = wordListOf(text);
  return itemList.filter((item) => (!filter || filter.test(item)) && nameMatch(item, wordList));
}

// ---------- the options of a select searched (components/index.jsx SelectField)

// a select lists its options under a search from this many up
export const SELECT_SEARCH_FROM = 8;

// what an option is searched by: what it says it is (searchText), else its label when that is a text, else its value
export const optionSearchText = (option) => String(option.searchText ?? (typeof option.label === 'string' ? option.label : option.value) ?? '');

// the options a search leaves: those holding every word typed, in their order
export function optionShownList(optionList, text) {
  const wordList = wordListOf(text);
  if (wordList.length === 0) return optionList;
  return optionList.filter((option) => { const hay = optionSearchText(option).toLowerCase(); return wordList.every((word) => hay.includes(word)); });
}

